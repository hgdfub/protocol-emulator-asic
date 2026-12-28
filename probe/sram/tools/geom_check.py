#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Static floorplan / PDN check for the protoemu P0-2 SRAM probe (plan sections 3, 7.3-5).

Runs before a harden, in a fraction of a second, from first-hand inputs only:
src/config.json (MACROS, PDN_MACRO_CONNECTIONS, FP_PDN_V*, halos, FP_OBSTRUCTIONS), the macro
LEFs that MACROS points at, the 6x4 DEF template (rows, tracks), and the RTL instance names.

Checks (each PASS/FAIL):
  G0  every MACROS view file exists
  G1  stripe lattice: POWER centre = core xMin + VOFFSET + n*VPITCH, GROUND = POWER + VSPACING
      + VWIDTH (first-hand: P0 baseline final DEF), pairs while the GROUND stripe fits the core;
      VWIDTH >= 2.1 (precheck minimum power-port width); exactly 19 pairs for the probe
  G2  4 macros, orientation N or FS, inside the core, no two macro bodies overlap
  G3  every stripe over a macro lies inside same-net power columns (gaps <= 7 um only between
      two same-net columns), mirror of the pdngen wrapper's check; exactly 8 crossings per macro
      and 4 stripes on each VDD!/VDDARRAY!/VSS! pin (32 crossings, 12 pins)
  G4  PDN_MACRO_CONNECTIONS = exactly {VDD!, VDDARRAY!} -> VPWR and VSS! -> VGND per instance
  G5  MACROS instance keys = flattened RTL names (<core instance>.<macro instance>), same masters
  G6  no isolated row segment: rows cut like OpenROAD (FP_OBSTRUCTIONS at floorplan with no halo,
      then cut_rows around macros with FP_MACRO_*_HALO; site-snapped outward, rows < 2 sites
      dropped: odb cutRows @ dcf36133); a segment that no VPWR or no VGND stripe crosses fails
  G7  macro signal-pin access (TeslaCoilerOW rule): a pin needs a Metal2 X track (0.48 um grid)
      in its x span or a Y track in its y span, under both Y-track hypotheses 0.42 (DEF TRACKS)
      and 0.48 (PDK tracks.info)
  G8  FP_OBSTRUCTIONS inside the core

Usage: geom_check.py --proj <tt project dir>  |  --config <config.json> --def <DEF> [--src-dir D]
       add --negative-controls to also prove that each check fails on a known-bad config.
Exit 0 = all PASS (and, with --negative-controls, every control failed as required).
Python standard library only; all geometry in integer nanometres (DEF/LEF database units)."""
import argparse
import copy
import json
import os
import re
import sys

NM = 1000
MIN_VWIDTH = 2100            # tt-support-tools precheck/tech_data.py: min power-port width, cmos5l
MAX_PIN_GAP = 7000           # pdngen wrapper: longest same-net gap a stripe may cross (6.64 split)
X_TRACK = (480, 480)         # Metal2 X tracks: DEF TRACKS X 480 STEP 480; tracks.info X 0.0 0.48
Y_TRACKS = {"0.42": (420, 420), "0.48": (0, 480)}   # DEF TRACKS Y 420 STEP 420 / tracks.info
SUPPLY_PINS = ("VDD!", "VDDARRAY!", "VSS!")
EXPECT = {"macros": 4, "pairs": 19, "per_macro_crossings": 8, "per_pin": 4}
DEF_REL = os.path.join("tt", "tech", "ihp-sg13cmos5l", "def", "tt_block_6x4_pgvdd.def")


def nm(x):
    return int(round(float(x) * NM))


# ----------------------------------------------------------------------------- parsers
class Lef:
    def __init__(self, path):
        with open(path, encoding="utf-8") as f:
            t = f.read()
        m = re.search(r"\bMACRO\s+(\S+)(.*?)\bEND\s+\1\b", t, re.S)
        if not m:
            raise ValueError(f"{path}: no MACRO")
        self.name, body = m.group(1), m.group(2)
        w, h = re.search(r"\bSIZE\s+([\d.]+)\s+BY\s+([\d.]+)", body).groups()
        self.w, self.h = nm(w), nm(h)
        self.pins = {}
        for pm in re.finditer(r"\n\s*PIN\s+(\S+)(.*?)\n\s*END\s+\1(?=\s)", body, re.S):
            use = re.search(r"\bUSE\s+(\w+)", pm.group(2))
            self.pins[pm.group(1)] = (use.group(1) if use else "SIGNAL", _rects(pm.group(2)))

    def columns(self, pin, layer="Metal4"):
        return [r[1:] for r in self.pins[pin][1] if r[0] == layer]


def _rects(text):
    out, layer = [], None
    for line in text.split("\n"):
        lm = re.match(r"\s*LAYER\s+(\S+)", line)
        if lm:
            layer = lm.group(1)
        rm = re.match(r"\s*RECT\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)", line)
        if rm:
            out.append((layer,) + tuple(nm(v) for v in rm.groups()))
    return out


class Def:
    def __init__(self, path):
        with open(path, encoding="utf-8") as f:
            t = f.read()
        units = int(re.search(r"UNITS\s+DISTANCE\s+MICRONS\s+(\d+)", t).group(1))
        if units != NM:
            raise ValueError(f"{path}: DEF units {units}, expected {NM}")
        d = re.search(r"DIEAREA\s*\(\s*(-?\d+)\s+(-?\d+)\s*\)\s*\(\s*(-?\d+)\s+(-?\d+)\s*\)", t)
        self.die = tuple(int(v) for v in d.groups())
        self.rows = []
        for r in re.finditer(r"^ROW\s+(\S+)\s+(\S+)\s+(-?\d+)\s+(-?\d+)\s+(\S+)\s+DO\s+(\d+)\s+BY\s+1\s+STEP\s+(\d+)\s+0",
                             t, re.M):
            self.rows.append((int(r.group(3)), int(r.group(4)), int(r.group(6)), int(r.group(7))))
        if not self.rows:
            raise ValueError(f"{path}: no ROW statements")
        ys = sorted({y for _, y, _, _ in self.rows})
        self.row_h = ys[1] - ys[0] if len(ys) > 1 else 0
        self.site = self.rows[0][3]
        self.core = (min(x for x, _, _, _ in self.rows), ys[0],
                     max(x + n * s for x, _, n, s in self.rows), ys[-1] + self.row_h)


# ----------------------------------------------------------------------------- result
class Result:
    def __init__(self):
        self.checks = {}
        self.pairs = []
        self.crossings = 0
        self.pin_counts = {}
        self.islands = []
        self.pin_access = {}
        self.macro_area_um2 = 0.0
        self.info = []

    def add(self, cid, msg=None):
        ok, msgs = self.checks.setdefault(cid, [True, []])
        if msg is not None:
            self.checks[cid][0] = False
            msgs.append(msg)

    def failed(self):
        return sorted(c for c, (ok, _) in self.checks.items() if not ok)

    @property
    def ok(self):
        return not self.failed()

    def report(self):
        lines = list(self.info)
        for cid in sorted(self.checks):
            ok, msgs = self.checks[cid]
            lines.append(f"{cid} {'PASS' if ok else 'FAIL'}")
            lines += [f"    {m}" for m in msgs[:40]]
            if len(msgs) > 40:
                lines.append(f"    ... {len(msgs) - 40} more")
        lines.append("GEOM PASS" if self.ok else "GEOM FAIL: " + ",".join(self.failed()))
        return "\n".join(lines)


def resolve(p, src_dir):
    if p.startswith("dir::"):
        return os.path.normpath(os.path.join(src_dir, p[5:]))
    return os.path.normpath(os.path.join(src_dir, p))


def _views(spec):
    for key in ("gds", "lef", "nl", "spice"):
        for p in spec.get(key) or []:
            yield key, p
    for corner, paths in (spec.get("lib") or {}).items():
        for p in paths:
            yield f"lib[{corner}]", p


def stripes(cfg, core):
    """(POWER centre, GROUND centre) pairs in nm."""
    x0, x1 = core[0], core[2]
    w, sp, pitch, off = (nm(cfg[k]) for k in ("FP_PDN_VWIDTH", "FP_PDN_VSPACING", "FP_PDN_VPITCH", "FP_PDN_VOFFSET"))
    out, k = [], 0
    while True:
        p = x0 + off + k * pitch
        g = p + sp + w
        if g + w // 2 > x1:
            return out
        out.append((p, g))
        k += 1


def instances(cfg):
    """[(name, master, x, y, orient)] from MACROS."""
    out = []
    for master, spec in (cfg.get("MACROS") or {}).items():
        for name, i in (spec.get("instances") or {}).items():
            out.append((name, master, nm(i["location"][0]), nm(i["location"][1]), i.get("orientation", "N")))
    return out


def macro_box(lef, x, y):
    return (x, y, x + lef.w, y + lef.h)


def transform(lef, x, y, orient, r):
    """LEF rect -> die rect for N (R0) and FS (MX)."""
    rx0, ry0, rx1, ry1 = r
    if orient == "FS":
        return (x + rx0, y + lef.h - ry1, x + rx1, y + lef.h - ry0)
    return (x + rx0, y + ry0, x + rx1, y + ry1)


def rtl_macro_names(rtl_dir):
    with open(os.path.join(rtl_dir, "project.v"), encoding="utf-8") as f:
        top = f.read()
    m = re.search(r"\bprotoemu_probe_core\s*(?:#\s*\((?:[^()]|\([^()]*\))*\))?\s*(\w+)\s*\(", top)
    if not m:
        return None, set()
    core = m.group(1)
    with open(os.path.join(rtl_dir, "probe_core.v"), encoding="utf-8") as f:
        body = re.sub(r"//[^\n]*", "", f.read())
    names = {(f"{core}.{i}", master) for master, i in
             re.findall(r"\b(RM_IHPSG13_1P_\w+)\s+(\w+)\s*\(", body)}
    return core, names


# ----------------------------------------------------------------------------- row cutting (odb)
def _floor_site(x, site, origin):
    return origin + ((x - origin) // site) * site


def _ceil_site(x, site, origin):
    return origin + (-((origin - x) // site)) * site


def _cut(segments, blockages, hx, hy, row_h, site):
    """odb::cutRows/cutRow (OpenROAD dcf36133 src/odb/src/zutil/util.cpp): blockage boxes grown by
    (hx, hy); per row, blockages sorted by grown xMin; row end = floor-site(x0), next start =
    ceil-site(x1); a piece is kept if it has >0 sites and width >= 0 + 2 sites."""
    out = []
    min_w = 2 * site
    for (s0, s1, y) in segments:
        ry0, ry1 = y, y + row_h
        hits = []
        for (bx0, by0, bx1, by1) in blockages:
            if by0 - hy >= ry1 or ry0 >= by1 + hy:
                continue
            if bx0 - hx >= s1 or s0 >= bx1 + hx:
                continue
            hits.append((bx0 - hx, bx1 + hx))
        if not hits:
            out.append((s0, s1, y))
            continue
        start = s0
        for a, b in sorted(hits):
            end = _floor_site(a, site, start)
            n = int((end - start) / site) if end >= start else -1
            if n > 0 and n * site >= min_w:
                out.append((start, start + n * site, y))
            start = _ceil_site(b, site, start)
        n = int((s1 - start) / site) if s1 >= start else -1
        if n > 0 and n * site >= min_w:
            out.append((start, start + n * site, y))
    return out


# ----------------------------------------------------------------------------- analysis
def analyse(cfg, src_dir, def_path, rtl_dir):
    r = Result()
    d = Def(def_path)
    core = d.core
    r.info.append(f"def {def_path}: die {d.die}, core {core[0]/NM:.2f}..{core[2]/NM:.2f} x "
                  f"{core[1]/NM:.2f}..{core[3]/NM:.2f} um, {len(d.rows)} rows, site {d.site/NM:.2f}")

    # G0 views
    lefs = {}
    for master, spec in (cfg.get("MACROS") or {}).items():
        for key, p in _views(spec):
            if not os.path.isfile(resolve(p, src_dir)):
                r.add("G0", f"{master} {key} view missing: {p}")
        lp = [resolve(p, src_dir) for p in spec.get("lef") or []]
        if lp and os.path.isfile(lp[0]):
            lefs[master] = Lef(lp[0])
            if lefs[master].name != master:
                r.add("G0", f"{lp[0]} defines {lefs[master].name}, not {master}")
        else:
            r.add("G0", f"{master}: no readable LEF")
    r.add("G0")

    # G1 lattice
    w = nm(cfg["FP_PDN_VWIDTH"])
    pairs = stripes(cfg, core)
    r.pairs = pairs
    if w < MIN_VWIDTH:
        r.add("G1", f"FP_PDN_VWIDTH {w/NM} < {MIN_VWIDTH/NM} (precheck minimum power-port width)")
    if len(pairs) != EXPECT["pairs"]:
        r.add("G1", f"{len(pairs)} stripe pairs, expected {EXPECT['pairs']}")
    if pairs:
        r.info.append(f"lattice: {len(pairs)} pairs, POWER {pairs[0][0]/NM:.2f} + {nm(cfg['FP_PDN_VPITCH'])/NM:.2f}n, "
                      f"last GROUND right edge {(pairs[-1][1] + w // 2)/NM:.2f}")
    r.add("G1")

    # G2 placement
    inst = [i for i in instances(cfg) if i[1] in lefs]
    if len(instances(cfg)) != EXPECT["macros"]:
        r.add("G2", f"{len(instances(cfg))} macro instances, expected {EXPECT['macros']}")
    boxes = {}
    for name, master, x, y, o in inst:
        lef = lefs[master]
        if o not in ("N", "FS"):
            r.add("G2", f"{name}: orientation {o}; only N and FS keep the Metal4 power columns vertical")
        b = macro_box(lef, x, y)
        boxes[name] = b
        r.macro_area_um2 += lef.w * lef.h / (NM * NM)
        if b[0] < core[0] or b[1] < core[1] or b[2] > core[2] or b[3] > core[3]:
            r.add("G2", f"{name}: box {tuple(v/NM for v in b)} not inside the core")
        r.info.append(f"macro {name} {master} at ({x/NM:.2f}, {y/NM:.2f}) {o}, box "
                      f"{b[0]/NM:.2f}..{b[2]/NM:.2f} x {b[1]/NM:.2f}..{b[3]/NM:.2f}, "
                      f"x on site grid: {(x - core[0]) % d.site == 0}")
    names = sorted(boxes)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            A, B = boxes[a], boxes[b]
            if A[0] < B[2] and B[0] < A[2] and A[1] < B[3] and B[1] < A[3]:
                r.add("G2", f"{a} and {b} overlap")
    r.add("G2")

    # G4 connections
    conn = {}
    valid = {n for n, *_ in instances(cfg)}
    seen = set()
    for line in cfg.get("PDN_MACRO_CONNECTIONS") or []:
        parts = line.split()
        if len(parts) != 5:
            r.add("G4", f"malformed connection '{line}'")
            continue
        iname, vnet, gnet, vpin, gpin = parts
        if iname not in valid:
            r.add("G4", f"connection for unknown instance {iname}")
            continue
        if (vnet, gnet, gpin) != ("VPWR", "VGND", "VSS!") or vpin not in ("VDD!", "VDDARRAY!"):
            r.add("G4", f"unexpected connection '{line}'")
            continue
        if (iname, vpin) in seen:
            r.add("G4", f"duplicate connection '{line}'")
        seen.add((iname, vpin))
        conn[(iname, vpin)] = vnet
        conn[(iname, gpin)] = gnet
    for iname in sorted(valid):
        for vpin in ("VDD!", "VDDARRAY!"):
            if (iname, vpin) not in seen:
                r.add("G4", f"{iname}: no '{iname} VPWR VGND {vpin} VSS!' line")
    r.add("G4")

    # G3 stripes over macros
    shapes = [(p - w // 2, p + w // 2, "VPWR") for p, _ in pairs] + [(g - w // 2, g + w // 2, "VGND") for _, g in pairs]
    for name, master, x, y, o in inst:
        lef = lefs[master]
        bx0, by0, bx1, by1 = boxes[name]
        cols = []
        for pin in SUPPLY_PINS:
            if pin not in lef.pins:
                r.add("G3", f"{master} has no pin {pin}")
                continue
            key = f"{name}/{pin}"
            r.pin_counts[key] = 0
            net = conn.get((name, pin))
            if net is None:
                r.add("G3", f"{key} is not connected to any net (PDN_MACRO_CONNECTIONS)")
                continue
            for rect in lef.columns(pin):
                cols.append((net, key, transform(lef, x, y, o, rect)))
        ncross = 0
        for sx0, sx1, net in shapes:
            if sx1 <= bx0 or sx0 >= bx1:
                continue
            cover = sorted((c[2][1], c[2][3], c[1]) for c in cols
                           if c[0] == net and c[2][0] <= sx0 and c[2][2] >= sx1 and c[2][3] > by0 and c[2][1] < by1)
            cur, keys, why = by0, set(), ""
            for cy0, cy1, key in cover:
                if cy0 > cur:
                    if cur == by0:
                        why = f"no same-net pin under it from y {cur/NM:.3f} to {cy0/NM:.3f}"
                        break
                    if cy0 - cur > MAX_PIN_GAP:
                        why = f"crosses {(cy0-cur)/NM:.3f} um without a same-net pin"
                        break
                cur = max(cur, cy1)
                keys.add(key)
            if not why and cur < by1:
                why = f"no same-net pin under it from y {cur/NM:.3f} to {by1/NM:.3f}"
            desc = f"{net} x {sx0/NM:.3f}..{sx1/NM:.3f} over {name}"
            if why:
                r.add("G3", f"{desc}: {why}")
                continue
            ncross += 1
            for k in keys:
                r.pin_counts[k] += 1
        r.crossings += ncross
        if ncross != EXPECT["per_macro_crossings"]:
            r.add("G3", f"{name}: {ncross} good stripe crossings, expected {EXPECT['per_macro_crossings']}")
    for key, n in sorted(r.pin_counts.items()):
        if n != EXPECT["per_pin"]:
            r.add("G3", f"{key} carries {n} stripes, expected {EXPECT['per_pin']}")
    r.info.append(f"stripe/macro crossings {r.crossings}; supply pins {len(r.pin_counts)}, stripes per pin "
                  f"{sorted(set(r.pin_counts.values()))}")
    r.add("G3")

    # G5 RTL names
    core_inst, rtl = rtl_macro_names(rtl_dir)
    cfg_names = {(n, m) for n, m, *_ in instances(cfg)}
    if core_inst is None:
        r.add("G5", "no protoemu_probe_core instance in project.v")
    for n, m in sorted(cfg_names - rtl):
        r.add("G5", f"MACROS instance {n} ({m}) not in the RTL")
    for n, m in sorted(rtl - cfg_names):
        r.add("G5", f"RTL macro {n} ({m}) not in MACROS")
    r.info.append(f"RTL macro instances: {sorted(n for n, _ in rtl)}")
    r.add("G5")

    # G6 row islands
    segs = [(x, x + n * s, y) for x, y, n, s in d.rows]
    obs = [tuple(nm(v) for v in b) for b in cfg.get("FP_OBSTRUCTIONS") or []]
    segs = _cut(segs, obs, 0, 0, d.row_h, d.site)
    hx, hy = nm(cfg.get("FP_MACRO_HORIZONTAL_HALO", 10)), nm(cfg.get("FP_MACRO_VERTICAL_HALO", 10))
    segs = _cut(segs, list(boxes.values()), hx, hy, d.row_h, d.site)
    pw = [(a, b) for a, b, n in shapes if n == "VPWR"]
    gd = [(a, b) for a, b, n in shapes if n == "VGND"]
    for s0, s1, y in segs:
        hasp = any(a < s1 and b > s0 for a, b in pw)
        hasg = any(a < s1 and b > s0 for a, b in gd)
        if not (hasp and hasg):
            r.islands.append((y, s0, s1))
    r.info.append(f"rows after cutting: {len(segs)} segments; isolated (no VPWR or no VGND stripe): {len(r.islands)}")
    for y, s0, s1 in r.islands:
        r.add("G6", f"row y {y/NM:.2f} x {s0/NM:.2f}..{s1/NM:.2f}: no VPWR/VGND stripe pair crosses it")
    r.add("G6")

    # G7 pin access
    def holds(a, b, start, step):
        k = -((start - a) // step)
        return start + k * step <= b
    for hyp, (ys, ystep) in Y_TRACKS.items():
        n = 0
        for name, master, x, y, o in inst:
            lef = lefs[master]
            for pin, (use, rects) in lef.pins.items():
                if use in ("POWER", "GROUND"):
                    continue
                for rect in rects:
                    X0, Y0, X1, Y1 = transform(lef, x, y, o, rect[1:])
                    if not (holds(X0, X1, *X_TRACK) or holds(Y0, Y1, ys, ystep)):
                        n += 1
                        r.add("G7", f"{name}/{pin} at x {X0/NM:.3f}..{X1/NM:.3f} y {Y0/NM:.3f}..{Y1/NM:.3f}: "
                                    f"no Metal2 track (Y grid {hyp})")
        r.pin_access[hyp] = n
    r.info.append(f"inaccessible macro signal pins: {r.pin_access}")
    r.add("G7")

    # G8 obstructions
    for b in obs:
        if b[0] < core[0] or b[1] < core[1] or b[2] > core[2] or b[3] > core[3]:
            r.add("G8", f"FP_OBSTRUCTIONS box {tuple(v/NM for v in b)} not inside the core")
    r.add("G8")
    return r


# ----------------------------------------------------------------------------- negative controls
def _first(cfg, master_prefix):
    for master, spec in cfg["MACROS"].items():
        if master.startswith(master_prefix):
            name = sorted(spec["instances"])[0]
            return master, name
    raise KeyError(master_prefix)


def control_configs(cfg):
    """[(name, target check, mutated config)]; the input is not modified."""
    out = []
    c = copy.deepcopy(cfg)
    m, n = _first(c, "RM_IHPSG13_1P_512x16")
    c["MACROS"][m]["instances"][n]["location"][0] = round(c["MACROS"][m]["instances"][n]["location"][0] + 0.48, 3)
    out.append((f"NC1 {n} x + 0.48 (off the stripe lattice)", "G3", c))
    c = copy.deepcopy(cfg)
    if c.get("FP_OBSTRUCTIONS"):
        c["FP_OBSTRUCTIONS"] = c["FP_OBSTRUCTIONS"][1:]
        out.append(("NC2 first FP_OBSTRUCTIONS box removed", "G6", c))
    else:
        c["FP_MACRO_HORIZONTAL_HALO"] = 10
        out.append(("NC2 horizontal halo 10 without obstructions", "G6", c))
    c = copy.deepcopy(cfg)
    m, n = _first(c, "RM_IHPSG13_1P_256x16")
    c["MACROS"][m]["instances"][n]["orientation"] = "E"
    out.append((f"NC3 {n} orientation E", "G2", c))
    c = copy.deepcopy(cfg)
    drop = [x for x in c["PDN_MACRO_CONNECTIONS"] if "VDDARRAY!" in x][-1]
    c["PDN_MACRO_CONNECTIONS"].remove(drop)
    out.append((f"NC4 connection '{drop}' removed", "G4", c))
    c = copy.deepcopy(cfg)
    m, n = _first(c, "RM_IHPSG13_1P_256x16")
    bad = n + "x"
    c["MACROS"][m]["instances"][bad] = c["MACROS"][m]["instances"].pop(n)
    c["PDN_MACRO_CONNECTIONS"] = [x.replace(n + " ", bad + " ") for x in c["PDN_MACRO_CONNECTIONS"]]
    out.append((f"NC5 instance {n} renamed {bad} (not in RTL)", "G5", c))
    c = copy.deepcopy(cfg)
    m, n = _first(c, "RM_IHPSG13_1P_256x16")
    c["MACROS"][m]["instances"][n]["location"][1] = 3.78
    out.append((f"NC6 {n} y 3.78 (pin edge off the 0.42 Y tracks)", "G7", c))
    c = copy.deepcopy(cfg)
    m, n = _first(c, "RM_IHPSG13_1P_512x16")
    c["MACROS"][m]["gds"] = ["dir::../macros/does-not-exist.gds"]
    out.append(("NC7 gds view path wrong", "G0", c))
    return out


def negative_controls(cfg, src_dir, def_path, rtl_dir):
    """[(name, target, failed checks)] for every control."""
    return [(name, target, analyse(c, src_dir, def_path, rtl_dir).failed())
            for name, target, c in control_configs(cfg)]


# ----------------------------------------------------------------------------- CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--proj", help="TT project dir (src/config.json, src/*.v, tt/ checkout)")
    ap.add_argument("--config")
    ap.add_argument("--src-dir", help="directory 'dir::' paths are relative to (default: the config's)")
    ap.add_argument("--rtl-dir", help="directory with project.v and probe_core.v (default: src dir)")
    ap.add_argument("--def", dest="def_path")
    ap.add_argument("--negative-controls", action="store_true")
    a = ap.parse_args(argv)
    config = a.config or (os.path.join(a.proj, "src", "config.json") if a.proj else None)
    def_path = a.def_path or (os.path.join(a.proj, DEF_REL) if a.proj else None)
    if not config or not def_path:
        ap.error("need --proj or --config and --def")
    src_dir = a.src_dir or os.path.dirname(os.path.abspath(config))
    rtl_dir = a.rtl_dir or src_dir
    with open(config, encoding="utf-8") as f:
        cfg = json.load(f)
    r = analyse(cfg, src_dir, def_path, rtl_dir)
    print(f"config {config}")
    print(r.report())
    rc = 0 if r.ok else 1
    if a.negative_controls:
        bad = 0
        for name, target, failed in negative_controls(cfg, src_dir, def_path, rtl_dir):
            if target in failed:
                print(f"{name}: FAIL as required (target {target}; failed {','.join(failed)})")
            else:
                bad += 1
                print(f"{name}: target {target} did NOT fail (failed: {','.join(failed) or 'none'}) -> control broken")
        if not r.ok:
            print("NEGATIVE CONTROLS NOT MEANINGFUL: the unperturbed config already fails")
            rc = 1
        elif bad:
            print(f"NEGATIVE CONTROLS FAIL: {bad} control(s) not caught")
            rc = 1
        else:
            print("NEGATIVE CONTROLS PASS")
    return rc


if __name__ == "__main__":
    sys.exit(main())

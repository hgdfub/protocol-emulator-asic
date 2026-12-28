#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Classify the probe's named exceptions after a harden (plan section 8). Rules written before
the run; any unmatched item or a count over its bound = FAIL (stop and hand to the owner).

E1  ERROR_ON_ILLEGAL_OVERLAPS false. Every Magic feedback item must be "Illegal overlap between
    obsm4 and metal4"; every box must lie inside one macro, inside that macro's LEF Metal4 OBS
    band at the VDD!/VDDARRAY! split (local y 39.085..45.205, FS/N handled), inside one of the four
    POWER stripe positions (local centre 17.24 / 84.68 / 152.12 / 219.56, +-1.05) and inside a VPWR
    Metal4 stripe of the final DEF. Count <= --e1-max (default 64 = 16 POWER crossings x 4 boxes, TeslaCoilerOW docs/drc-triage.md @65cb65c6 "split into 2 or 4 boxes"; plan section 8 said 48, corrected 2026-09-28) and equal to
    magic__illegal_overlap__count. Coordinates = feedback units x cif_scale.txt, as LibreLane
    does (librelane/common/drc.py from_magic_feedback); every box must fall inside the die.
E2  MAGIC_EXT_ABSTRACT_CELLS ["RM_IHPSG13_.*"]. The extracted SPICE instantiates exactly the four
    MACROS instances (from the final DEF) as the two macro subcircuits, both subcircuits are
    empty black boxes, the extraction log shows both masters matched, and every design__lvs_*
    metric is 0.
E3  ERROR_ON_MAGIC_DRC false. Every Magic DRC marker (drc.magic.rpt) lies inside a macro box;
    0 outside; the parsed count equals magic__drc_error__count. The per-macro counts are recorded.

Usage: classify_exceptions.py --proj <tt project dir> [--macros <dir>] [--e1-max N]
       classify_exceptions.py --run-dir <runs/wokwi> --macros <dir>
       classify_exceptions.py --self-test   (runs tools/tests/test_classify_exceptions.py: known-good
                                             and known-bad fixtures must be judged correctly)
Exit 0 = all three PASS. Python standard library only."""
import argparse
import glob
import json
import os
import re
import shlex
import sys
import unittest
from decimal import Decimal

TOOLS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TOOLS)
from geom_check import Lef  # noqa: E402

BAND = (Decimal("39.085"), Decimal("45.205"))
POWER_LOCAL = (Decimal("17.24"), Decimal("84.68"), Decimal("152.12"), Decimal("219.56"))
HALF_W = Decimal("1.05")
TOL = Decimal("0.01")
OVERLAP_RULE = "Illegal overlap between obsm4 and metal4"
ABSTRACT_RX = "RM_IHPSG13_"


class Result:
    def __init__(self):
        self.checks = {"E1": [True, []], "E2": [True, []], "E3": [True, []]}
        self.info = []
        self.e1_count = 0
        self.e1_unclassified = []
        self.e1_per_crossing = {}
        self.e2_blackboxed = []
        self.e3_inside = 0
        self.e3_outside = []
        self.e3_per_macro = {}

    def bad(self, cid, msg):
        self.checks[cid][0] = False
        self.checks[cid][1].append(msg)

    def failed(self):
        return sorted(c for c, (ok, _) in self.checks.items() if not ok)

    @property
    def ok(self):
        return not self.failed()

    def report(self):
        out = list(self.info)
        for cid in sorted(self.checks):
            ok, msgs = self.checks[cid]
            out.append(f"{cid} {'PASS' if ok else 'FAIL'}")
            out += [f"    {m}" for m in msgs[:40]]
            if len(msgs) > 40:
                out.append(f"    ... {len(msgs) - 40} more")
        out.append("EXCEPTIONS PASS" if self.ok else "EXCEPTIONS FAIL: " + ",".join(self.failed()))
        return "\n".join(out)


# ----------------------------------------------------------------------------- inputs
def read_def(path):
    """-> (dbu, die, macros {name: (master, x, y, orient)}, vpwr stripes [(x0, x1, y0, y1)] um)."""
    with open(path, encoding="utf-8") as f:
        t = f.read()
    dbu = Decimal(re.search(r"UNITS\s+DISTANCE\s+MICRONS\s+(\d+)", t).group(1))
    d = re.search(r"DIEAREA\s*\(\s*(-?\d+)\s+(-?\d+)\s*\)\s*\(\s*(-?\d+)\s+(-?\d+)\s*\)", t)
    die = tuple(Decimal(v) / dbu for v in d.groups())
    comps = re.search(r"^COMPONENTS\b.*?^END COMPONENTS", t, re.M | re.S)
    macros = {}
    for m in re.finditer(r"^\s*-\s+(\S+)\s+(\S+)[^;]*?\+\s+(?:FIXED|PLACED|COVER)\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)\s+(\S+)",
                         comps.group(0) if comps else "", re.M):
        if m.group(2).startswith(ABSTRACT_RX):
            macros[m.group(1).replace("\\", "")] = (m.group(2), Decimal(m.group(3)) / dbu,
                                                    Decimal(m.group(4)) / dbu, m.group(5))
    sn = re.search(r"^SPECIALNETS\b.*?^END SPECIALNETS", t, re.M | re.S)
    stripes = []
    if sn:
        for net in re.finditer(r"^\s*-\s+(\S+)(.*?);\s*$", sn.group(0), re.M | re.S):
            if net.group(1) != "VPWR":
                continue
            for s in re.finditer(r"Metal4\s+(\d+)\s+\+\s+SHAPE\s+STRIPE\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)\s+\(\s*(\*|-?\d+)\s+(\*|-?\d+)\s*\)",
                                 net.group(2)):
                w, x0, y0 = (Decimal(v) for v in s.group(1, 2, 3))
                x1 = x0 if s.group(4) == "*" else Decimal(s.group(4))
                y1 = y0 if s.group(5) == "*" else Decimal(s.group(5))
                if x0 != x1:
                    continue                       # horizontal Metal4 piece: not a stripe
                stripes.append(((x0 - w / 2) / dbu, (x0 + w / 2) / dbu, min(y0, y1) / dbu, max(y0, y1) / dbu))
    return dbu, die, macros, stripes


def read_feedback(path, scale):
    """[(rule, (x0, y0, x1, y1) um)] exactly as librelane/common/drc.py from_magic_feedback."""
    with open(path, encoding="utf-8") as f:
        toks = shlex.split(f.read(), posix=True)
    items, last, i, unknown = [], None, 0, 0
    while i < len(toks):
        t = toks[i]
        if t == "box":
            last = tuple(Decimal(v) * scale for v in toks[i + 1:i + 5])
            if len(last) != 4:
                raise ValueError("box with fewer than 4 coordinates")
            i += 5
        elif t == "feedback":
            if toks[i + 1] != "add":
                raise ValueError(f"unsupported feedback subcommand {toks[i + 1]}")
            if last is None:
                raise ValueError("feedback without a box")
            items.append((toks[i + 2], last))
            i += 4
        else:
            unknown += 1
            i += 1
    return items, unknown


def read_magic_drc(path):
    """[(rule, (x0, y0, x1, y1) um)] from drc.magic.rpt (scripts/magic/drc.tcl format)."""
    out, rule, state = [], None, "header"
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or "[INFO]" in line:
                continue
            if "-" * 40 in line:
                state = "data" if state == "rule" else "rule"
                continue
            if state == "header":
                continue
            if state == "rule":
                rule = line
                continue
            v = [Decimal(c[:-2]) for c in line.split()]
            if len(v) != 4:
                raise ValueError(f"bad DRC box line: {line}")
            out.append((rule, tuple(v)))
    return out


def macro_boxes(macros, macros_dir):
    boxes = {}
    for name, (master, x, y, o) in macros.items():
        lef = Lef(os.path.join(macros_dir, master, master + ".lef"))
        w, h = Decimal(lef.w) / 1000, Decimal(lef.h) / 1000
        boxes[name] = (master, x, y, x + w, y + h, o, h)
    return boxes


def inside(b, box, tol=TOL):
    return b[0] >= box[0] - tol and b[1] >= box[1] - tol and b[2] <= box[2] + tol and b[3] <= box[3] + tol


# ----------------------------------------------------------------------------- classification
def classify(run_dir, macros_dir, e1_max=64):
    r = Result()
    defs = glob.glob(os.path.join(run_dir, "final", "def", "*.def"))
    if len(defs) != 1:
        for c in ("E1", "E2", "E3"):
            r.bad(c, f"expected one final DEF, found {defs}")
        return r
    _dbu, die, macros, vpwr = read_def(defs[0])
    boxes = macro_boxes(macros, macros_dir)
    r.info.append(f"final DEF {defs[0]}: {len(macros)} macros {sorted(macros)}, {len(vpwr)} VPWR Metal4 stripes")
    try:
        with open(os.path.join(run_dir, "final", "metrics.json"), encoding="utf-8") as f:
            metrics = json.load(f)
    except OSError as e:
        metrics = {}
        for c in ("E1", "E2", "E3"):
            r.bad(c, f"no final/metrics.json ({e})")

    # ---------------- E1
    se = glob.glob(os.path.join(run_dir, "*-magic-spiceextraction"))
    if len(se) != 1:
        r.bad("E1", f"expected one *-magic-spiceextraction step dir, found {se}")
        r.bad("E2", f"expected one *-magic-spiceextraction step dir, found {se}")
        se = None
    else:
        se = se[0]
        with open(os.path.join(se, "cif_scale.txt"), encoding="utf-8") as f:
            scale = Decimal(f.read().strip())
        items, unknown = read_feedback(os.path.join(se, "feedback.txt"), scale)
        r.info.append(f"feedback {os.path.join(se, 'feedback.txt')}: {len(items)} items, cif_scale {scale}")
        if unknown:
            r.bad("E1", f"{unknown} unknown tokens in feedback.txt")
        for rule, b in items:
            if "Illegal overlap" not in rule:
                r.bad("E1", f"feedback item that is not an illegal overlap: '{rule}' at {b}")
                continue
            r.e1_count += 1
            why, key = e1_reason(rule, b, die, boxes, vpwr)
            if why:
                r.e1_unclassified.append((b, why))
                r.bad("E1", f"unclassified overlap box {tuple(str(v) for v in b)}: {why}")
            else:
                r.e1_per_crossing[key] = r.e1_per_crossing.get(key, 0) + 1
        if r.e1_count > e1_max:
            r.bad("E1", f"{r.e1_count} illegal-overlap boxes > bound {e1_max}")
        m = metrics.get("magic__illegal_overlap__count")
        if m is None or int(m) != r.e1_count:
            r.bad("E1", f"metrics magic__illegal_overlap__count {m} != {r.e1_count} parsed from feedback.txt")
        hist = {}
        for n in r.e1_per_crossing.values():
            hist[n] = hist.get(n, 0) + 1
        r.info.append(f"E1: {r.e1_count} boxes (bound {e1_max}), {len(r.e1_unclassified)} unclassified, "
                      f"{len(r.e1_per_crossing)} stripe/macro crossings with boxes; boxes per crossing: {dict(sorted(hist.items()))}")
    # ---------------- E2
    if se:
        e2(r, se, macros, metrics)
    # ---------------- E3
    reps = glob.glob(os.path.join(run_dir, "*-magic-drc", "reports", "drc.magic.rpt"))
    if len(reps) != 1:
        r.bad("E3", f"expected one *-magic-drc/reports/drc.magic.rpt, found {reps} (Magic DRC not run?)")
    else:
        markers = read_magic_drc(reps[0])
        for rule, b in markers:
            hit = [n for n, bx in boxes.items() if inside(b, bx[1:5])]
            if hit:
                r.e3_inside += 1
                r.e3_per_macro[hit[0]] = r.e3_per_macro.get(hit[0], 0) + 1
            else:
                r.e3_outside.append((rule, b))
                r.bad("E3", f"Magic DRC marker outside every macro box: {rule} at {tuple(str(v) for v in b)}")
        m = metrics.get("magic__drc_error__count")
        if m is None or int(m) != len(markers):
            r.bad("E3", f"metrics magic__drc_error__count {m} != {len(markers)} parsed from {reps[0]}")
        r.info.append(f"E3: {len(markers)} Magic DRC markers, {r.e3_inside} inside macro boxes "
                      f"{dict(sorted(r.e3_per_macro.items()))}, {len(r.e3_outside)} outside")
    return r


def e1_reason(rule, b, die, boxes, vpwr):
    """('', (macro, stripe centre)) if the box matches the E1 signature, else (why not, None)."""
    if OVERLAP_RULE not in rule:
        return f"rule '{rule}' is not '{OVERLAP_RULE}'", None
    if not inside(b, die, Decimal(0)):
        return f"outside the die {tuple(str(v) for v in die)} (cif scale?)", None
    hit = [(n, bx) for n, bx in boxes.items() if inside(b, bx[1:5])]
    if len(hit) != 1:
        return "not inside exactly one macro box", None
    name, (master, x0, y0, x1, y1, orient, h) = hit[0]
    if orient == "FS":
        ly0, ly1 = y0 + h - b[3], y0 + h - b[1]
    else:
        ly0, ly1 = b[1] - y0, b[3] - y0
    if ly0 < BAND[0] - TOL or ly1 > BAND[1] + TOL:
        return f"{name}: local y {ly0}..{ly1} outside the OBS band {BAND[0]}..{BAND[1]}", None
    lx0, lx1 = b[0] - x0, b[2] - x0
    cs = [c for c in POWER_LOCAL if lx0 >= c - HALF_W - TOL and lx1 <= c + HALF_W + TOL]
    if not cs:
        return f"{name}: local x {lx0}..{lx1} not within a POWER stripe position", None
    if not any(inside(b, (s[0], s[2], s[1], s[3])) for s in vpwr):
        return "not inside a VPWR Metal4 stripe of the final DEF", None
    return "", (name, str(cs[0]))


def e2(r, se, macros, metrics):
    spice = glob.glob(os.path.join(se, "*.spice"))
    if len(spice) != 1:
        r.bad("E2", f"expected one extracted .spice, found {spice}")
        return
    with open(spice[0], encoding="utf-8") as f:
        text = f.read()
    masters = sorted({m for m, *_ in macros.values()})
    subckts = {}
    cur = None
    for line in text.splitlines():
        s = line.strip()
        if s.lower().startswith(".subckt"):
            cur = s.split()[1]
            subckts[cur] = 0
        elif s.lower().startswith(".ends"):
            cur = None
        elif cur and s and not s.startswith("*") and not s.startswith("+"):
            subckts[cur] += 1
    for m in masters:
        if m not in subckts:
            r.bad("E2", f"no .subckt {m} in {spice[0]}")
        elif subckts[m]:
            r.bad("E2", f".subckt {m} has {subckts[m]} element lines: not a black box")
    # SPICE continuation: a line starting with "+" continues the previous statement. Magic writes
    # each macro instance over several lines with the master name last (probe iter 1, 2026-09-28).
    stmts = []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("+") and stmts:
            stmts[-1] += " " + s[1:]
        else:
            stmts.append(s)
    inst = []
    for s in stmts:
        p = s.split()
        if p and p[0].startswith("X") and p[-1] in masters:
            inst.append((p[0][1:], p[-1]))
    norm = lambda n: re.sub(r"[^A-Za-z0-9]", "_", n.replace("\\", ""))
    want = {norm(n): (n, m) for n, (m, *_) in macros.items()}
    got = {norm(n): (n, m) for n, m in inst}
    r.e2_blackboxed = [want[k][0] for k in got if k in want]
    if len(inst) != len(macros):
        r.bad("E2", f"{len(inst)} black-boxed macro instances in the SPICE, expected {len(macros)}")
    for k in sorted(set(want) - set(got)):
        r.bad("E2", f"MACROS instance {want[k][0]} not black-boxed in the SPICE")
    for k in sorted(set(got) - set(want)):
        r.bad("E2", f"SPICE macro instance {got[k][0]} is not a MACROS instance")
    for k, (n, m) in got.items():
        if k in want and want[k][1] != m:
            r.bad("E2", f"{n}: SPICE master {m} != DEF master {want[k][1]}")
    logs = glob.glob(os.path.join(se, "*.log"))
    matched = set()
    for lg in logs:
        with open(lg, encoding="utf-8", errors="replace") as f:
            for line in f:
                mm = re.match(r"^(\S+) matched with the expression '([^']*)'", line)
                if mm:
                    matched.add(mm.group(1))
    for m in masters:
        if m not in matched:
            r.bad("E2", f"extraction log does not show {m} matched by MAGIC_EXT_ABSTRACT_CELLS")
    lvs = {k: v for k, v in metrics.items() if k.startswith("design__lvs_")}
    if not lvs:
        r.bad("E2", "no design__lvs_* metrics")
    for k, v in sorted(lvs.items()):
        if v != 0:
            r.bad("E2", f"{k} = {v}")
    r.info.append(f"E2: black-boxed instances {sorted(n for n, _ in inst)}; masters matched in log "
                  f"{sorted(matched)}; LVS metrics {lvs}")


def self_test():
    sys.path.insert(0, os.path.join(TOOLS, "tests"))
    import test_classify_exceptions  # noqa: F401
    suite = unittest.defaultTestLoader.loadTestsFromModule(test_classify_exceptions)
    res = unittest.TextTestRunner(stream=sys.stdout, verbosity=1).run(suite)
    ok = res.wasSuccessful() and res.testsRun > 0
    print(f"SELF-TEST {'PASS' if ok else 'FAIL'}: {res.testsRun} fixture checks "
          f"(known-good run judged PASS, each planted fault judged FAIL)")
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--proj")
    ap.add_argument("--run-dir")
    ap.add_argument("--macros", help="dir with <master>/<master>.lef (default <proj>/macros)")
    ap.add_argument("--e1-max", type=int, default=64)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    run_dir = a.run_dir or (os.path.join(a.proj, "runs", "wokwi") if a.proj else None)
    macros = a.macros or (os.path.join(a.proj, "macros") if a.proj else None)
    if not run_dir or not macros:
        ap.error("need --proj, or --run-dir and --macros")
    r = classify(run_dir, macros, a.e1_max)
    print(r.report())
    return 0 if r.ok else 1


if __name__ == "__main__":
    sys.exit(main())

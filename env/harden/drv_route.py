#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Routing report of one drv candidate's LibreLane run folder (W6-F3 round 2, role 辛, 2026-12-03).

The round-2 diagnosis (docs/plans/w6-f3/DISPATCH-r2.md step 2) judges each candidate on: global-routing overflow per
layer, detailed-routing violations per pass and where they lie, the antenna checks, LVS, slow/typ/fast timing (the drv
step's TIMING lines) and D (density.py on the last state's metrics, MAIN-NOTE-20261203 item 3). This tool prints the
routing part, one line per item, from the files LibreLane leaves in RUN (= <project>/runs/wokwi). It is a report, not a
verdict: it never decides "clean".

usage: drv_route.py RUN [--copy-to DIR --prefix P] [--metrics-out FILE]
Lines (every step folder is matched by its LibreLane name, the number in front is printed as found):
  ROUTE rsz step=S setup=none-found|<final row> hold_buffers=N|- [msgs=...]   (each *-openroad-resizertiming* step)
  ROUTE grt step=S allow_congestion=yes|no adjustment_pct=A overflow_total=N <Layer>=<usage>%/<overflow> ...
            wirelength_um=W runtime=T   (each step folder whose log has a global-routing "Final congestion report"; the
            last report of that log)
  ROUTE drt none | ROUTE drt pass=K start=N end=N last_iter=I | ROUTE drt antenna before_pass=K nets=N diodes=N
  ROUTE drt end passes=P violations=N antenna_nets_after=N runtime=T
  ROUTE drc file=F markers=N where=<macro instance>:n,...,outside:n types=<type>:n,... layers=<layer>:n,... nets=<net>:n,...
            (where and layers sorted by name, types by count, nets the 5 most frequent signal nets; every *.drc of the detailed-routing step; where = the marker centre inside a macro frame from resolved.json
            MACROS: location + the LEF SIZE, rotated sizes for R90/R270 orientations)
  ROUTE antenna step=S violating_pins=N   (each *-openroad-checkantennas* step: rows of reports/antenna_summary.rpt)
  ROUTE lvs none | ROUTE lvs step=S match=yes|no <the last "Final result" line>
  ROUTE state step=S metrics=N   (the last step folder with a state_out.json; --metrics-out writes its metrics)
--copy-to DIR: gzip copies of the global-routing logs, the detailed-routing log and .drc files, and the LVS report into
DIR, each named <prefix><step number>-<name>.gz.
Exit 0 when RUN was read (whatever the routing shows); 2 on usage or unreadable input (no RUN, broken resolved.json
while there are .drc files to place).
"""
import argparse
import glob
import gzip
import json
import os
import re
import shutil
import sys
from collections import Counter


class InputError(Exception):
    pass


def steps(run, pattern):
    """Step folders matching *-<pattern>, in flow order (by their number)."""
    out = []
    for d in glob.glob(os.path.join(run, "*-" + pattern)):
        m = re.match(r"(\d+)-", os.path.basename(d))
        if os.path.isdir(d) and m:
            out.append((int(m.group(1)), d))
    return [d for _, d in sorted(out)]


def step_log(d):
    name = re.sub(r"^\d+-", "", os.path.basename(d))
    p = os.path.join(d, name + ".log")
    return p if os.path.isfile(p) else None


def runtime(d):
    p = os.path.join(d, "runtime.txt")
    return open(p).read().strip() if os.path.isfile(p) else "-"


def read(p):
    with open(p, errors="replace") as f:
        return f.read()


# ------------------------------------------------------------------------------------------------ resizer
def report_rsz(run):
    for d in steps(run, "openroad-resizertiming*"):
        log = step_log(d)
        if not log:
            print(f"ROUTE rsz step={os.path.basename(d)} no-log")
            continue
        t = read(log)
        parts = re.split(r"^\+ repair_timing ", t, flags=re.M)
        setup = "-"
        for p in parts[1:]:
            head = p.splitlines()[0] if p else ""
            if "-setup" in head.split() and "-hold" not in head.split():
                if "RSZ-0098] No setup violations found" in p:
                    setup = "none-found"
                else:
                    rows = re.findall(r"^\s*final\s*\|(.*)$", p, re.M)
                    setup = "final|" + re.sub(r"\s+", "", rows[-1]) if rows else "no-final-row"
        hb = re.findall(r"RSZ-0032\] Inserted (\d+) hold buffers", t)
        msgs = sorted(set(re.findall(r"\[INFO RSZ-00(?:3[3-9]|4[0-5]|5[0-9])\] ([^\n]+)", t)))
        print(f"ROUTE rsz step={os.path.basename(d)} setup={setup} hold_buffers={hb[-1] if hb else '-'}"
              + (" msgs=" + "|".join(m.strip().replace(" ", "_") for m in msgs)[:500] if msgs else ""))


# ------------------------------------------------------------------------------------------------ global routing
def report_grt(run):
    n = 0
    for d in steps(run, "*"):
        log = step_log(d)
        if not log:
            continue
        t = read(log)
        reps = [m.end() for m in re.finditer(r"Final congestion report:", t)]
        if not reps:
            continue
        n += 1
        last = t[reps[-1]:]
        cmds = re.findall(r"^\+ global_route (.*)$", t, re.M)
        allow = "yes" if cmds and "-allow_congestion" in cmds[-1].split() else "no"
        adj = re.findall(r"GRT-0022\] Global adjustment: (\d+)%", t)
        layers, total = [], None
        for ln in last.splitlines()[:40]:
            m = re.match(r"^(\S+)\s+(\d+)\s+(\d+)\s+([\d.]+)%\s+(\d+)\s*/\s*(\d+)\s*/\s*(\d+)\s*$", ln)
            if m:
                name, res, dem, use, oh, ov, tot = m.groups()
                if name == "Total":
                    total = int(tot)
                elif int(res) > 0:
                    layers.append(f"{name}={use}%/{tot}")
        wl = re.findall(r"GRT-0018\] Total wirelength: (\d+) um", last)
        print(f"ROUTE grt step={os.path.basename(d)} allow_congestion={allow} adjustment_pct={adj[-1] if adj else '-'} "
              f"overflow_total={total if total is not None else '-'} {' '.join(layers)} "
              f"wirelength_um={wl[0] if wl else '-'} runtime={runtime(d)}")
    if n == 0:
        print("ROUTE grt none")


# ------------------------------------------------------------------------------------------------ detailed routing
def report_drt(run):
    ds = steps(run, "openroad-detailedrouting")
    if not ds or not step_log(ds[-1]):
        print("ROUTE drt none")
        return None
    d = ds[-1]
    t = read(step_log(d))
    chunks = re.split(r"^\+ detailed_route .*$", t, flags=re.M)
    pre, passes = chunks[0], chunks[1:]
    last_v = None
    for k, c in enumerate(passes):
        its, cur = [], None
        for ln in c.splitlines():
            m = re.search(r"DRT-0195\] Start (\d+)\w* [\w ]*iteration", ln)
            if m:
                cur = m.group(1)
                continue
            m = re.search(r"DRT-0199\]\s+Number of violations = (\d+)", ln)
            if m and cur is not None:
                its.append((cur, m.group(1)))
                cur = None
        if its:
            print(f"ROUTE drt pass={k} start={its[0][1]} end={its[-1][1]} last_iter={its[-1][0]}")
            last_v = int(its[-1][1])
        else:
            print(f"ROUTE drt pass={k} no-iterations")
        if k + 1 < len(passes):
            nets = re.findall(r"ANT-0002\] Found (\d+) net violations", c)
            dio = re.findall(r"GRT-0015\] Inserted (\d+) diodes", c)
            print(f"ROUTE drt antenna before_pass={k + 1} nets={nets[-1] if nets else '-'} diodes={dio[-1] if dio else '-'}")
    after = re.findall(r"ANT-0002\] Found (\d+) net violations", passes[-1]) if passes else []
    print(f"ROUTE drt end passes={len(passes)} violations={last_v if last_v is not None else '-'} "
          f"antenna_nets_after={after[-1] if after else '-'} runtime={runtime(d)}")
    return d


def macro_frames(run):
    p = os.path.join(run, "resolved.json")
    try:
        cfg = json.load(open(p))
    except (OSError, ValueError) as e:
        raise InputError(f"{p}: {e}")
    frames = []
    for mname, m in (cfg.get("MACROS") or {}).items():
        size = None
        for lef in m.get("lef") or []:
            try:
                s = re.search(r"^\s*SIZE\s+([\d.]+)\s+BY\s+([\d.]+)\s*;", read(lef), re.M)
            except OSError as e:
                raise InputError(f"macro LEF {lef}: {e}")
            if s:
                size = (float(s.group(1)), float(s.group(2)))
        if size is None:
            raise InputError(f"no SIZE for macro {mname}")
        for inst, v in (m.get("instances") or {}).items():
            x, y = (float(a) for a in v["location"])
            w, h = size if str(v.get("orientation", "N")).upper() in ("N", "S", "FN", "FS") else size[::-1]
            frames.append((inst, x, y, x + w, y + h))
    return frames


def classify(drc_path, frames):
    t = read(drc_path)
    types, layers, where, nets = Counter(), Counter(), Counter(), Counter()
    n = 0
    for blk in re.split(r"(?=^violation type:)", t, flags=re.M):
        m = re.match(r"violation type:\s*(.+)", blk)
        if not m:
            continue
        b = re.search(r"bbox = \(([-\d.]+),\s*([-\d.]+)\) - \(([-\d.]+),\s*([-\d.]+)\) on Layer (\S+)", blk)
        if not b:
            continue
        n += 1
        types[m.group(1).strip().replace(" ", "_")] += 1
        layers[b.group(5)] += 1
        cx, cy = (float(b.group(1)) + float(b.group(3))) / 2, (float(b.group(2)) + float(b.group(4))) / 2
        w = next((f[0] for f in frames if f[1] <= cx <= f[3] and f[2] <= cy <= f[4]), "outside")
        where[w] += 1
        s = re.search(r"srcs:\s*(.*)", blk)
        for src in (s.group(1).split() if s else []):
            if src.startswith("net:") and src not in ("net:VPWR", "net:VGND"):
                nets[src[4:]] += 1
    fmt = lambda c: ",".join(f"{k}:{v}" for k, v in sorted(c.items())) or "-"
    common = lambda c, k=None: ",".join(f"{a}:{b}" for a, b in c.most_common(k)) or "-"
    return f"markers={n} where={fmt(where)} types={common(types)} layers={fmt(layers)} nets={common(nets, 5)}"


def report_drc(d):
    if not d:
        return []
    files = sorted(glob.glob(os.path.join(d, "**", "*.drc"), recursive=True))
    if not files:
        print("ROUTE drc none")
        return []
    frames = macro_frames(os.path.dirname(d))
    for f in files:
        print(f"ROUTE drc file={os.path.relpath(f, d)} {classify(f, frames)}")
    return files


# ------------------------------------------------------------------------------------------------ antenna, LVS, state
def report_antenna(run):
    for d in steps(run, "openroad-checkantennas*"):
        p = os.path.join(d, "reports", "antenna_summary.rpt")
        if not os.path.isfile(p):
            print(f"ROUTE antenna step={os.path.basename(d)} no-summary")
            continue
        rows = [ln for ln in read(p).splitlines() if ln.startswith("│")]
        print(f"ROUTE antenna step={os.path.basename(d)} violating_pins={len(rows)}")


def report_lvs(run):
    ds = steps(run, "netgen-lvs")
    rpt = None
    for d in ds[::-1]:
        for p in (os.path.join(d, "lvs.netgen.rpt"), os.path.join(d, "reports", "lvs.netgen.rpt")):
            if os.path.isfile(p):
                rpt = (d, p)
                break
        if rpt:
            break
    if not rpt:
        print("ROUTE lvs none")
        return None
    t = read(rpt[1])
    fin = re.findall(r"^Final result:.*$", t, re.M)
    match = "no" if ("do not match" in t or not fin or "match uniquely" not in fin[-1]) else "yes"
    print(f"ROUTE lvs step={os.path.basename(rpt[0])} match={match} {fin[-1] if fin else 'no Final result line'}")
    return rpt


def report_state(run, out):
    best = None
    for d in glob.glob(os.path.join(run, "*-*")):
        m = re.match(r"(\d+)-", os.path.basename(d))
        if m and os.path.isfile(os.path.join(d, "state_out.json")) and (best is None or int(m.group(1)) > best[0]):
            best = (int(m.group(1)), d)
    if not best:
        print("ROUTE state none")
        return
    try:
        s = json.load(open(os.path.join(best[1], "state_out.json")))
    except (OSError, ValueError) as e:
        raise InputError(f"{best[1]}/state_out.json: {e}")
    m = s.get("metrics", {}) if isinstance(s, dict) else {}
    print(f"ROUTE state step={os.path.basename(best[1])} metrics={len(m)}")
    if out:
        json.dump(m, open(out, "w"), indent=1)


def copy(dst, prefix, items):
    os.makedirs(dst, exist_ok=True)
    for src, name in items:
        with open(src, "rb") as i, gzip.open(os.path.join(dst, prefix + name + ".gz"), "wb") as o:
            shutil.copyfileobj(i, o)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--copy-to")
    ap.add_argument("--prefix", default="")
    ap.add_argument("--metrics-out")
    a = ap.parse_args(argv)
    if not os.path.isdir(a.run):
        print(f"ROUTE ERROR no run folder {a.run}", file=sys.stderr)
        return 2
    try:
        report_rsz(a.run)
        report_grt(a.run)
        d = report_drt(a.run)
        drcs = report_drc(d)
        report_antenna(a.run)
        lvs = report_lvs(a.run)
        report_state(a.run, a.metrics_out)
    except InputError as e:
        print(f"ROUTE ERROR {e}", file=sys.stderr)
        return 2
    if a.copy_to:
        items = []
        for g in sorted(glob.glob(os.path.join(a.run, "*-*"))):
            log = step_log(g) if os.path.isdir(g) else None
            if log and "Final congestion report:" in read(log):
                items.append((log, os.path.basename(g) + ".log"))
        if d:
            num = os.path.basename(d).split("-")[0]
            items.append((step_log(d), os.path.basename(d) + ".log"))
            for f in drcs:
                rel = os.path.relpath(f, d)
                name = f"{num}-{os.path.dirname(rel)}.drc" if os.path.dirname(rel) else f"{num}-final.drc"
                items.append((f, name))
        if lvs:
            items.append((lvs[1], os.path.basename(lvs[0]).split("-")[0] + "-lvs.netgen.rpt"))
        copy(a.copy_to, a.prefix, items)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

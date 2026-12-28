#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""G-B layout and timing gate (design v1 section 3.11 and section 7 G-B). Python standard library only.

Usage:
  gate_b.py RUN_DIR [--precheck results.md] [--exceptions report.txt] [--recovery-removal rr.json]
            [--product [--harden-rc N] [--resolved resolved.json] [--gds-wall-s S] [--job-steps "STEP ..."]]

RUN_DIR is a LibreLane run directory (runs/wokwi); the gate reads RUN_DIR/final/metrics.json.
--product is the product G-B wrapper (A1T-16, W6-F1 N8, 2026-12-01): it adds the checks harden_exit, setup_corners and
job_steps (W6-F1d item 2, 2026-12-02, ruling W6-33 (2)) and the reported (not gated) gds wall clock and IR / power
lines; --harden-rc, --resolved, --gds-wall-s and --job-steps are refused without it. The product's G-B verdict is the
--product verdict. In product mode a check left UNVERIFIED (an input not given) makes the overall verdict FAIL, exit 1
(fail-closed; W6-F1c item 5, 2026-12-02, ruling W6-30, blind cases W6-E B05/B12); the check line itself stays
[UNVERIFIED]. Without --product the overall verdict with an UNVERIFIED check (and no FAIL) is UNVERIFIED, exit 2.

Checks (each PASS / FAIL / UNVERIFIED):
  metrics           final/metrics.json exists and parses as a JSON object.
  timing            for each of the three corners nom_fast_1p32V_m40C, nom_slow_1p08V_125C, nom_typ_1p20V_25C:
                    timing__setup_vio__count__corner:<c> == 0 and timing__hold_vio__count__corner:<c> == 0,
                    WNS keys timing__setup__ws__corner:<c> / timing__hold__ws__corner:<c> present and printed;
                    a negative WNS next to a zero count is FAIL (inconsistent metrics). Any further corner
                    found in the metrics must also have zero violations.
  drv               max_slew and max_cap violations == 0 at every corner:
                    design__max_slew_violation__count__corner:<c> and design__max_cap_violation__count__corner:<c>
                    for the three corners (owner-approved G-B change 2026-09-28, F2; v1 G-B). max_fanout is
                    reported only (info lines), not gated.
  route_drc         route__drc_errors == 0.
  antenna           at least one of route__antenna_violation__count / antenna__violating__nets present;
                    every one present (plus antenna__violating__pins) == 0.
  power_grid        design__power_grid_violation__count == 0.
  lvs               the seven design__lvs_* keys of LibreLane 3.1.0.dev3 present, every design__lvs_* == 0.
  precheck          (--precheck) the Tiny Tapeout precheck results.md: the nine checks present, every row ✅.
                    Not given: UNVERIFIED.
  exceptions        (--exceptions) the named-exception report of probe/sram/tools/classify_exceptions.py:
                    last line "EXCEPTIONS PASS", E1/E2/E3 PASS, no FAIL line, and its E1 box count / E3 marker
                    count equal this run's magic__illegal_overlap__count / magic__drc_error__count; the line
                    "E1: <n> boxes (bound <b>)" has n <= b, and the E3 line reports 0 markers outside the macro
                    boxes (W6-F1, 2026-12-01: the gate no longer relies on the report's own PASS lines for these);
                    in product mode b must also be <= 64, the frozen E1 bound (tt/harden/config.json).
                    Not given: PASS only if the run needs no named exception (no macros, Magic DRC 0,
                    illegal overlaps 0); otherwise UNVERIFIED.
  recovery_removal  (--recovery-removal) the report of tools/gates/rr_sta.py, format "protoemu-rr-v1":
                    {"format": "protoemu-rr-v1", "metrics_sha256": sha256 of RUN_DIR/final/metrics.json,
                     "inject": null, "corners": {<corner>: {"recovery_vio_count": int, "removal_vio_count": int,
                     "recovery_ws": num, "removal_ws": num, "checks_enabled": 1, "async_pins": int > 0,
                     "recovery_endpoints": int, "removal_endpoints": int, "untimed_async_pins": []}}}.
                    PASS needs all three corners with counts 0, WNS numbers, the checks on, every signal-driven
                    asynchronous pin an endpoint of both checks (endpoints == async_pins, no untimed pin), no
                    injection (a negative-control report never passes) and the report bound to this run's
                    metrics.json. v0 (no completeness fields) is rejected. LibreLane 3.1.0.dev3 does not
                    report recovery/removal separately (v1 G-B), so without the file the result is
                    UNVERIFIED, never PASS.
Product mode only (--product; A1T-16):
  harden_exit       (--harden-rc) the exit code of the pinned-version harden (v1 G-B "钉版本 harden 退出 0"): the
                    integer 0 is PASS, any other value FAIL (a failed harden still writes a complete metrics.json,
                    so the metrics alone cannot tell). Not given: UNVERIFIED.
  setup_corners     (--resolved) the run's resolved.json has SETUP_VIOLATION_CORNERS == ["*"] exactly (the product
                    configuration makes a setup violation at any corner fail the flow; spike receipt (b)). Not given:
                    UNVERIFIED; unreadable, not JSON, key missing or any other value: FAIL.
  job_steps         (--job-steps) the step list of the harden job (env/harden/harden-job.sh) the run comes from, as the
                    job got it: PASS only if every step is a name [a-z0-9]+, prep is the first step (it checks the
                    staged tree and the design ID as READ returns it), gds and gltest each occur exactly once and gltest
                    comes after gds (gltest compares the identity-walk copy of the design ID on that run's netlist;
                    docs/plans/w6-f1/README.md section 9: a job without it does not compare the walk copy; ruling
                    W6-31 (4)); any other list FAIL. Not given: UNVERIFIED. The gate does not see the steps' results:
                    the job's own HJ SUMMARY (exit 0 iff every step OK) carries them.
  Reported, not gated (v1 G-B): the gds wall clock (--gds-wall-s) against 6 h = 21600 s, and the IR drop and power
  metrics of metrics.json (ir__*, power__*).

Any required key missing, a non-numeric value, a missing corner, or a given file that cannot be read is FAIL.
max_fanout per corner is reported only (information lines). Without --product the gate does not look at the harden
exit code, resolved.json, the gds wall clock or IR / power.

Last line: "G-B PASS", "G-B FAIL" or (without --product only) "G-B UNVERIFIED".
Exit: 0 PASS, 1 FAIL (in product mode also a check left UNVERIFIED), 2 UNVERIFIED without --product (an optional
input missing) or an argparse usage error (no G-B line)."""
import argparse
import hashlib
import json
import math
import os
import re
import sys

CORNERS = ("nom_fast_1p32V_m40C", "nom_slow_1p08V_125C", "nom_typ_1p20V_25C")
LVS_KEYS = ("design__lvs_device_difference__count", "design__lvs_error__count",
            "design__lvs_net_difference__count", "design__lvs_property_fail__count",
            "design__lvs_unmatched_device__count", "design__lvs_unmatched_net__count",
            "design__lvs_unmatched_pin__count")
ANTENNA_KEYS = ("route__antenna_violation__count", "antenna__violating__nets")
PRECHECK_ITEMS = ("KLayout pin label overlapping drawing", "KLayout SG13CMOS5L DRC", "KLayout zero area",
                  "KLayout Checks", "Pin check", "Boundary check", "Layer check", "Cell name check",
                  "Analog pin check")
RR_FORMAT = "protoemu-rr-v1"
PASS, FAIL, UNVERIFIED = "PASS", "FAIL", "UNVERIFIED"
ORDER = ("metrics", "timing", "drv", "route_drc", "antenna", "power_grid", "lvs", "precheck", "exceptions",
         "recovery_removal")
PRODUCT_ORDER = ("harden_exit", "setup_corners", "job_steps")
FROZEN_E1_MAX = 64        # tt/harden/config.json "NAMED EXCEPTION E1 (frozen bound: <= 64 boxes ...)"
GDS_WALL_LIMIT_S = 6 * 3600


class Check:
    def __init__(self, name, status, detail=""):
        self.name, self.status, self.detail = name, status, detail


class Result:
    def __init__(self, run_dir, product=False):
        self.run_dir = run_dir
        self.product = product
        self.checks = []
        self.info = []

    def add(self, name, status, detail=""):
        self.checks.append(Check(name, status, detail))

    def _get(self, name):
        hit = [c for c in self.checks if c.name == name]
        if not hit:
            raise KeyError(name)
        return hit[0]

    def status(self, name):
        return self._get(name).status

    def detail(self, name):
        return self._get(name).detail

    @property
    def verdict(self):
        st = [c.status for c in self.checks]
        if not st or FAIL in st:
            return FAIL
        if UNVERIFIED in st:
            return FAIL if self.product else UNVERIFIED   # product mode: fail-closed (W6-F1c item 5)
        return PASS

    def report(self):
        out = [f"G-B gate  run dir: {self.run_dir}"]
        for c in self.checks:
            out.append(f"[{c.status:10s}] {c.name}")
            out += [f"    {line}" for line in c.detail.splitlines()]
        out += self.info
        unv = [c.name for c in self.checks if c.status == UNVERIFIED]
        if self.product and unv and FAIL not in [c.status for c in self.checks]:
            out.append(f"product mode: UNVERIFIED ({', '.join(unv)}) fails the product gate (input not given)")
        out.append(f"G-B {self.verdict}")
        return "\n".join(out)


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and not (isinstance(v, float) and math.isnan(v))


def read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class Metrics:
    """Wraps metrics.json; records every missing / non-numeric required key."""

    def __init__(self, m):
        self.m = m

    def num(self, key, problems):
        if key not in self.m:
            problems.append(f"missing key {key}")
            return None
        v = self.m[key]
        if not is_num(v):
            problems.append(f"{key} = {v!r} is not a number")
            return None
        return v


def zero_check(res, mx, name, keys):
    problems, lines = [], []
    for k in keys:
        v = mx.num(k, problems)
        if v is not None:
            lines.append(f"{k} = {v:g}")
            if v != 0:
                problems.append(f"{k} = {v:g} (must be 0)")
    res.add(name, FAIL if problems else PASS, "\n".join(problems + lines))


def check_timing(res, mx):
    problems, lines = [], []
    lines.append(f"{'corner':22s} {'setup vio':>9s} {'setup WNS ns':>13s} {'hold vio':>9s} {'hold WNS ns':>12s}")
    for c in CORNERS:
        row = {}
        for kind in ("setup", "hold"):
            n = mx.num(f"timing__{kind}_vio__count__corner:{c}", problems)
            ws = mx.num(f"timing__{kind}__ws__corner:{c}", problems)
            row[kind] = (n, ws)
            if n is not None and n != 0:
                problems.append(f"{c}: {kind} violations = {n:g}")
            if n == 0 and ws is not None and ws < 0:
                problems.append(f"{c}: {kind} WNS {ws:.3f} ns < 0 while {kind} violation count is 0 (inconsistent)")
        fmt = lambda v, w, p: (f"{v:{w}.{p}f}" if v is not None else f"{'MISSING':>{w}s}")  # noqa: E731
        lines.append(f"{c:22s} {fmt(row['setup'][0], 9, 0)} {fmt(row['setup'][1], 13, 3)} "
                     f"{fmt(row['hold'][0], 9, 0)} {fmt(row['hold'][1], 12, 3)}")
    rx = re.compile(r"^timing__(setup|hold)_vio__count__corner:(.+)$")
    extra = sorted({mt.group(2) for k in mx.m for mt in [rx.match(k)] if mt and mt.group(2) not in CORNERS})
    for c in extra:
        for kind in ("setup", "hold"):
            k = f"timing__{kind}_vio__count__corner:{c}"
            if k in mx.m:
                v = mx.num(k, problems)
                if v is not None and v != 0:
                    problems.append(f"extra corner {c}: {kind} violations = {v:g}")
        lines.append(f"extra corner {c} also checked")
    res.add("timing", FAIL if problems else PASS, "\n".join(problems + lines))


def check_drv(res, mx):
    """max_slew and max_cap violations == 0 at every corner (owner-approved G-B change, 2026-09-28, F2).
    max_fanout is reported only (info_lines), not gated."""
    problems, lines = [], []
    for c in CORNERS:
        row = []
        for k in ("slew", "cap"):
            v = mx.num(f"design__max_{k}_violation__count__corner:{c}", problems)
            row.append("MISSING" if v is None else f"{v:g}")
            if v is not None and v != 0:
                problems.append(f"{c}: max_{k} violations = {v:g}")
        lines.append(f"{c:22s} max_slew {row[0]}  max_cap {row[1]}")
    res.add("drv", FAIL if problems else PASS, "\n".join(problems + lines))


def check_antenna(res, mx):
    present = [k for k in ANTENNA_KEYS if k in mx.m]
    if not present:
        res.add("antenna", FAIL, "missing key: neither " + " nor ".join(ANTENNA_KEYS) + " is in metrics")
        return
    keys = present + (["antenna__violating__pins"] if "antenna__violating__pins" in mx.m else [])
    zero_check(res, mx, "antenna", keys)


def check_lvs(res, mx):
    keys = list(LVS_KEYS) + sorted(k for k in mx.m if k.startswith("design__lvs_") and k not in LVS_KEYS)
    zero_check(res, mx, "lvs", keys)


def check_precheck(res, path):
    if path is None:
        res.add("precheck", UNVERIFIED, "precheck results.md not given (input missing)")
        return
    try:
        text = read_text(path)
    except OSError as e:
        res.add("precheck", FAIL, f"cannot read {path}: {e}")
        return
    rows, problems = {}, []
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.strip().startswith("|") else None
        if not cells or len(cells) != 2 or cells[0] in ("Check", "") or set(cells[0]) <= set("-"):
            continue
        if cells[0] in rows:
            problems.append(f"duplicate row {cells[0]!r}")
        rows[cells[0]] = cells[1]
    for item in PRECHECK_ITEMS:
        if item not in rows:
            problems.append(f"missing row {item!r}")
    for item, r in rows.items():
        if r != "✅":
            problems.append(f"{item}: {r!r} (must be ✅)")
    extra = [i for i in rows if i not in PRECHECK_ITEMS]
    lines = [f"{path}: {sum(1 for r in rows.values() if r == '✅')}/{len(rows)} rows ✅"
             + (f"; extra rows {extra}" if extra else "")]
    res.add("precheck", FAIL if problems else PASS, "\n".join(problems + lines))


def check_exceptions(res, mx, path, product=False):
    if path is None:
        need = []
        for k in ("design__instance__area__macros", "magic__drc_error__count", "magic__illegal_overlap__count"):
            problems = []
            v = mx.num(k, problems)
            if problems:
                res.add("exceptions", FAIL, "\n".join(problems))
                return
            if v != 0:
                need.append(f"{k} = {v:g}")
        if need:
            res.add("exceptions", UNVERIFIED, "named-exception report not given (input missing) but the run "
                    "needs one: " + ", ".join(need))
        else:
            res.add("exceptions", PASS, "no named exception needed: no macros, Magic DRC 0, illegal overlaps 0")
        return
    try:
        text = read_text(path)
    except OSError as e:
        res.add("exceptions", FAIL, f"cannot read {path}: {e}")
        return
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    problems = []
    if not lines or lines[-1] != "EXCEPTIONS PASS":
        problems.append(f"last line is {lines[-1] if lines else '<empty>'!r}, not 'EXCEPTIONS PASS'")
    for ln in lines:
        if ln.startswith("EXCEPTIONS FAIL") or re.match(r"^E\d+ FAIL\b", ln):
            problems.append(f"report line {ln!r}")
    for e in ("E1", "E2", "E3"):
        if f"{e} PASS" not in lines:
            problems.append(f"no '{e} PASS' line")
    binds = ((r"^E1: (\d+) boxes", "magic__illegal_overlap__count"),
             (r"^E3: (\d+) Magic DRC markers", "magic__drc_error__count"))
    info = []
    for rx, key in binds:
        hit = [re.match(rx, ln) for ln in lines]
        hit = [h for h in hit if h]
        v = mx.num(key, problems)
        if len(hit) != 1:
            problems.append(f"report has {len(hit)} lines matching {rx!r} (need 1)")
        elif v is not None and int(hit[0].group(1)) != v:
            problems.append(f"report count {hit[0].group(1)} != this run's {key} = {v:g} (report from another run?)")
        else:
            info.append(f"{key} = {v:g} matches the report")
    e1 = [m for m in (re.match(r"^E1: (\d+) boxes \(bound (\d+)\)", ln) for ln in lines) if m]
    if len(e1) != 1:
        problems.append(f"report has {len(e1)} lines 'E1: <n> boxes (bound <b>)' (need 1)")
    else:
        n, b = int(e1[0].group(1)), int(e1[0].group(2))
        if n > b:
            problems.append(f"E1: {n} > bound {b} (overlap above its bound)")
        if product and b > FROZEN_E1_MAX:
            problems.append(f"E1 bound {b} > the frozen product bound {FROZEN_E1_MAX}")
        info.append(f"E1 {n} boxes <= bound {b}" if n <= b else "")
    e3 = [m for m in (re.match(r"^E3: \d+ Magic DRC markers, \d+ inside macro boxes .*, (\d+) outside$", ln)
                      for ln in lines) if m]
    if len(e3) != 1:
        problems.append(f"report has {len(e3)} lines 'E3: ... , <k> outside' (need 1)")
    elif int(e3[0].group(1)) != 0:
        problems.append(f"E3: {e3[0].group(1)} Magic DRC markers outside the macro boxes (frozen bound 0)")
    res.add("exceptions", FAIL if problems else PASS, "\n".join(problems + [f"{path}"] + [i for i in info if i]))


def check_rr(res, path, metrics_path):
    if path is None:
        res.add("recovery_removal", UNVERIFIED,
                "recovery/removal report not given: LibreLane 3.1.0.dev3 does not count recovery/removal "
                "separately (tools/gates/rr_sta.py writes this report), so recovery/removal is UNVERIFIED, not PASS")
        return
    try:
        d = json.loads(read_text(path))
    except (OSError, ValueError) as e:
        res.add("recovery_removal", FAIL, f"cannot read recovery/removal report {path}: {e}")
        return
    problems, lines = [], []
    if not isinstance(d, dict) or d.get("format") != RR_FORMAT:
        fmt = d.get("format") if isinstance(d, dict) else None
        res.add("recovery_removal", FAIL, f"{path}: format is {fmt!r}, not {RR_FORMAT!r}")
        return
    if d.get("inject") is not None:
        problems.append(f"negative-control report (inject = {d.get('inject')!r}): never accepted as a gate input")
    try:
        with open(metrics_path, "rb") as f:
            want = hashlib.sha256(f.read()).hexdigest()
    except OSError:
        want = None
    if d.get("metrics_sha256") != want:
        problems.append(f"metrics_sha256 {d.get('metrics_sha256')!r} != sha256 of {metrics_path} ({want}): "
                        "report from another run")
    corners = d.get("corners") if isinstance(d.get("corners"), dict) else {}
    for c in CORNERS:
        e = corners.get(c)
        if not isinstance(e, dict):
            problems.append(f"corner {c} missing")
            continue
        vals = {}
        for k in ("recovery_vio_count", "removal_vio_count", "recovery_ws", "removal_ws", "async_pins",
                  "recovery_endpoints", "removal_endpoints"):
            v = e.get(k)
            if not is_num(v):
                problems.append(f"{c}: {k} = {v!r} is not a number")
            vals[k] = v
        for k in ("recovery_vio_count", "removal_vio_count"):
            if is_num(vals[k]) and vals[k] != 0:
                problems.append(f"{c}: {k} = {vals[k]:g} (must be 0)")
        if e.get("checks_enabled") != 1:
            problems.append(f"{c}: checks_enabled = {e.get('checks_enabled')!r} (recovery/removal checks were off)")
        n = vals["async_pins"]
        if is_num(n) and n <= 0:
            problems.append(f"{c}: no asynchronous pins (async_pins = {n:g}): nothing was checked")
        for k in ("recovery_endpoints", "removal_endpoints"):
            if is_num(n) and is_num(vals[k]) and vals[k] != n:
                problems.append(f"{c}: {k} = {vals[k]:g} != async_pins = {n:g} (not every asynchronous pin timed)")
        untimed = e.get("untimed_async_pins")
        if not isinstance(untimed, list):
            problems.append(f"{c}: untimed_async_pins = {untimed!r} is not a list")
        elif untimed:
            problems.append(f"{c}: untimed asynchronous pins {untimed[:10]}")
        lines.append(f"{c}: recovery vio {vals['recovery_vio_count']} WNS {vals['recovery_ws']} ns, removal vio "
                     f"{vals['removal_vio_count']} WNS {vals['removal_ws']} ns, async pins {vals['async_pins']} "
                     f"(endpoints {vals['recovery_endpoints']}/{vals['removal_endpoints']})")
    for c in sorted(set(corners) - set(CORNERS)):
        e = corners[c] if isinstance(corners[c], dict) else {}
        for k in ("recovery_vio_count", "removal_vio_count"):
            if e.get(k, 0) != 0:
                problems.append(f"extra corner {c}: {k} = {e.get(k)!r}")
    res.add("recovery_removal", FAIL if problems else PASS, "\n".join(problems + lines))


def check_harden_rc(res, rc):
    if rc is None:
        res.add("harden_exit", UNVERIFIED, "harden exit code not given (input missing)")
    elif isinstance(rc, int) and not isinstance(rc, bool) and rc == 0:
        res.add("harden_exit", PASS, "harden exit code 0")
    else:
        res.add("harden_exit", FAIL, f"harden exit code {rc!r} (must be the integer 0)")


def check_resolved(res, path):
    if path is None:
        res.add("setup_corners", UNVERIFIED, "resolved.json not given (input missing)")
        return
    try:
        d = json.loads(read_text(path))
    except (OSError, ValueError) as e:
        res.add("setup_corners", FAIL, f"cannot read {path}: {e}")
        return
    if not isinstance(d, dict) or "SETUP_VIOLATION_CORNERS" not in d:
        res.add("setup_corners", FAIL, f"{path}: no SETUP_VIOLATION_CORNERS")
        return
    v = d["SETUP_VIOLATION_CORNERS"]
    res.add("setup_corners", PASS if v == ["*"] else FAIL,
            f"{path}: SETUP_VIOLATION_CORNERS = {json.dumps(v)}" + ("" if v == ["*"] else ' (must be ["*"])'))


def check_job_steps(res, text):
    """W6-F1d item 2 (ruling W6-33 (2)): the product verdict needs a job that ran prep first and gltest after gds."""
    if text is None:
        res.add("job_steps", UNVERIFIED, "the harden job's step list not given (input missing)")
        return
    steps = text.split()
    problems = []
    bad = [s for s in steps if not re.fullmatch(r"[a-z0-9]+", s)]
    if not steps:
        problems.append("empty step list")
    if bad:
        problems.append("not a step name: " + ", ".join(repr(s) for s in bad))
    if steps and steps[0] != "prep":
        problems.append(f"the first step is {steps[0]!r}, not prep (the staged tree and the design ID are checked first)")
    for name in ("prep", "gds", "gltest"):
        n = steps.count(name)
        if n != 1:
            problems.append(f"{name} occurs {n} times, want exactly once")
    if steps.count("gds") == 1 and steps.count("gltest") == 1 and steps.index("gltest") < steps.index("gds"):
        problems.append("gltest comes before gds (it must walk the netlist of this run)")
    detail = f"job steps: {' '.join(steps) or '(none)'}"
    res.add("job_steps", FAIL if problems else PASS, "\n".join([detail] + problems))


def info_lines(mx, product=False, gds_wall_s=None):
    out = ["info: max_fanout violations per corner are reported, not gated (max_slew / max_cap are gated in 'drv')"]
    for c in CORNERS:
        vals = [mx.m.get(f"design__max_{k}_violation__count__corner:{c}") for k in ("slew", "cap", "fanout")]
        out.append(f"    {c:22s} slew {vals[0]}  cap {vals[1]}  fanout {vals[2]}")
    if not product:
        out.append("without --product: the harden exit code, resolved.json, gds wall clock and IR / power are not "
                   "looked at (the product G-B wrapper --product judges the first two and reports the others)")
        return out
    if gds_wall_s is None:
        out.append("gds wall clock: not given (reported, not gated)")
    else:
        over = gds_wall_s > GDS_WALL_LIMIT_S
        out.append(f"gds wall clock {gds_wall_s:g} s vs 6 h ({GDS_WALL_LIMIT_S} s): "
                   + ("OVER (reported, not gated: v1 G-B compares it with 6 h)" if over else "within"))
    keys = sorted(k for k in mx.m if k.startswith("ir__") or k.startswith("power__"))
    out.append("IR / power (reported only): " + (", ".join(f"{k} = {mx.m[k]}" for k in keys) if keys else "no ir__/power__ keys"))
    return out


def evaluate(run_dir, precheck=None, exceptions=None, rr=None, product=False, harden_rc=None, resolved=None,
             gds_wall_s=None, job_steps=None):
    res = Result(run_dir, product)
    mpath = os.path.join(run_dir, "final", "metrics.json")
    try:
        m = json.loads(read_text(mpath))
        if not isinstance(m, dict):
            raise ValueError("top level is not a JSON object")
    except (OSError, ValueError) as e:
        res.add("metrics", FAIL, f"cannot read {mpath}: {e}")
        for name in ORDER[1:] + (PRODUCT_ORDER if product else ()):
            res.add(name, FAIL, "not evaluated: metrics.json unreadable")
        return res
    res.add("metrics", PASS, f"{mpath}: {len(m)} keys")
    mx = Metrics(m)
    check_timing(res, mx)
    check_drv(res, mx)
    zero_check(res, mx, "route_drc", ["route__drc_errors"])
    check_antenna(res, mx)
    zero_check(res, mx, "power_grid", ["design__power_grid_violation__count"])
    check_lvs(res, mx)
    check_precheck(res, precheck)
    check_exceptions(res, mx, exceptions, product)
    check_rr(res, rr, mpath)
    if product:
        check_harden_rc(res, harden_rc)
        check_resolved(res, resolved)
        check_job_steps(res, job_steps)
    res.info = info_lines(mx, product, gds_wall_s)
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dir", help="LibreLane run directory (runs/wokwi)")
    ap.add_argument("--precheck", help="Tiny Tapeout precheck results.md")
    ap.add_argument("--exceptions", help="named-exception report (classify_exceptions.py output)")
    ap.add_argument("--recovery-removal", dest="rr", help=f"recovery/removal report ({RR_FORMAT} JSON)")
    ap.add_argument("--product", action="store_true", help="product G-B wrapper (A1T-16)")
    ap.add_argument("--harden-rc", type=int, help="exit code of the harden (product mode)")
    ap.add_argument("--resolved", help="the run's resolved.json (product mode)")
    ap.add_argument("--gds-wall-s", type=float, help="gds wall clock in seconds (product mode, reported)")
    ap.add_argument("--job-steps", help="the harden job's step list, one string (product mode; W6-F1d)")
    a = ap.parse_args(argv)
    if not a.product and (a.harden_rc is not None or a.resolved is not None or a.gds_wall_s is not None
                          or a.job_steps is not None):
        ap.error("--harden-rc, --resolved, --gds-wall-s and --job-steps need --product")
    res = evaluate(a.run_dir, a.precheck, a.exceptions, a.rr, product=a.product, harden_rc=a.harden_rc,
                   resolved=a.resolved, gds_wall_s=a.gds_wall_s, job_steps=a.job_steps)
    print(res.report())
    return {PASS: 0, FAIL: 1, UNVERIFIED: 2}[res.verdict]


if __name__ == "__main__":
    sys.exit(main())

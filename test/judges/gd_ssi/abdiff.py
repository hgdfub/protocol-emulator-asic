#!/usr/bin/env python3
"""A/B stimulus diff of the SSI pair (receipt rule (2); docs/plans/w11/judge-ssi/PROFILE.md §3): the two runs'
r4 pin logs (tools/gd/tests/cal/calplan.read_pinlog form) differ in their inputs only by the declared change.
Standard library only.

declared_shift(row_a, row_b) -> B's first F1 minus A's (ns); ValueError unless the rows are equal except first_ns.
stimdiff(log_a, log_b, a_ch, b_ch, row_a, row_b) -> {"declared": bool, "lines": [...], "shift_ns", "react_ns"}:
  a_ch, b_ch = the CLOCK schedules (ssirows.clock_changes) of each run in ns after edge 0. Declared iff
  - each run's CLOCK (ui_in[0]) in its pin log is its own schedule, sample for sample (pin-log sample n is taken
    half a clock period after the rising edge of origin-relative cycle n + off, so a change at t ns shows at the
    first sample at or after t: n = ceil((t - P/2) / P) - off);
  - every other input is the same in A and B at every sample: ui_in[1-7] (ui_in[5-7] = the host pins), uio_in,
    rst_n; and both runs have the same start mark, offset and end.
  The outputs (uo_out, uio_out, uio_oe) are the chip's reaction and are only reported (first difference).
usage: abdiff.py --rows ROWS.json --a RUN_A_DIR --b RUN_B_DIR  (pins.txt, result.json of each; row ids from
result.json) -> prints the lines and 'SSI ABDIFF declared=yes|NO shift_ns=... react_ns=...'; exit 0 iff declared."""
import argparse
import json
import os
import sys

CLK_PS = 25000
FIELDS = ("ui", "uio", "uo", "uioo", "uioe", "rstn")
ROW_KEYS = ("positions", "pause_ns", "end_ns")


def declared_shift(row_a, row_b):
    for k in ROW_KEYS:
        if row_a[k] != row_b[k]:
            raise ValueError(f"rows differ in {k}: {row_a[k]!r} / {row_b[k]!r} (only first_ns may differ)")
    d = row_b["first_ns"] - row_a["first_ns"]
    if d == 0:
        raise ValueError("rows A and B have the same first_ns: no declared change")
    return d


def bit_changes(log, field, bit):
    j = FIELDS.index(field)
    out = []
    for n, vals in log["rows"]:
        v = vals[j]
        b = None if v is None else (v >> bit) & 1
        if not out or out[-1][1] != b:
            out.append((n, b))
    return out


def field_changes(log, field, mask=0xFF):
    j = FIELDS.index(field)
    out = []
    for n, vals in log["rows"]:
        v = None if vals[j] is None else vals[j] & mask
        if not out or out[-1][1] != v:
            out.append((n, v))
    return out


def sample_of(t_ns, off):
    num = t_ns * 1000 - CLK_PS // 2
    return -(-num // CLK_PS) - off


def expected_clock(ch, log):
    off = log["meta"].get("off", 0)
    out = [(0, ch[0][1])]
    for t, v in ch[1:]:
        n = sample_of(t, off)
        if n < log["end"]:
            out.append((n, v))
    return out


def first_diff(a, b):
    """first sample at which two change lists [(n, v)] differ, or None"""
    ns = sorted({n for n, _ in a} | {n for n, _ in b})
    ia = ib = 0
    va = vb = None
    for n in ns:
        while ia < len(a) and a[ia][0] <= n:
            va = a[ia][1]
            ia += 1
        while ib < len(b) and b[ib][0] <= n:
            vb = b[ib][1]
            ib += 1
        if va != vb:
            return n
    return None


def stimdiff(log_a, log_b, a_ch, b_ch, row_a, row_b):
    shift = declared_shift(row_a, row_b)
    lines, ok = [], True
    for tag, log, ch in (("A", log_a, a_ch), ("B", log_b, b_ch)):
        got, want = bit_changes(log, "ui", 0), expected_clock(ch, log)
        if got != want:
            n = first_diff(got, want)
            lines.append(f"run {tag}: CLOCK (ui_in[0]) differs from its schedule from sample {n} on "
                         f"({len(got) - 1} changes logged, {len(want) - 1} scheduled)")
            ok = False
        else:
            lines.append(f"run {tag}: CLOCK (ui_in[0]) = its schedule, {len(got) - 1} changes")
    for k in ("off", "s_r"):
        if log_a["meta"].get(k) != log_b["meta"].get(k):
            lines.append(f"pin-log {k} differs: A {log_a['meta'].get(k)}, B {log_b['meta'].get(k)}")
            ok = False
    if log_a["start"] != log_b["start"] or log_a["start"] is None:
        lines.append(f"start marks A {log_a['start']}, B {log_b['start']} (must be equal and present)")
        ok = False
    if log_a["end"] != log_b["end"]:
        lines.append(f"pin-log ends A {log_a['end']}, B {log_b['end']}")
    same = []
    for field, bits in (("ui", range(1, 8)), ("uio", range(8)), ("rstn", range(1))):
        for b in bits:
            n = first_diff(bit_changes(log_a, field, b), bit_changes(log_b, field, b))
            name = {"ui": f"ui_in[{b}]", "uio": f"uio_in[{b}]", "rstn": "rst_n"}[field]
            if n is not None:
                lines.append(f"input {name} differs between A and B from sample {n} on (undeclared)")
                ok = False
            else:
                same.append(name)
    lines.append(f"inputs equal in A and B: {', '.join(same)}")
    off = log_a["meta"].get("off", 0)
    react = None
    for field in ("uo", "uioo", "uioe"):
        n = first_diff(field_changes(log_a, field), field_changes(log_b, field))
        if n is not None:
            t = (n + off) * CLK_PS // 1000 + CLK_PS // 2000
            lines.append(f"output {field} first differs at sample {n} (about {t} ns after edge 0): the reaction")
            react = t if react is None else min(react, t)
    lines.append(f"declared change: frame 1 of B is {shift:+d} ns from A (row first_ns {row_a['first_ns']} -> "
                 f"{row_b['first_ns']}), every other row value equal")
    return {"declared": ok, "lines": lines, "shift_ns": shift, "react_ns": react}


def main(argv):
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, here)
    sys.path.insert(0, os.path.abspath(os.path.join(here, "..", "..", "..", "tools", "gd", "tests", "cal")))
    import calplan  # noqa: E402  (W9-GD, unchanged)
    import ssirows  # noqa: E402
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", required=True)
    ap.add_argument("--a", required=True)
    ap.add_argument("--b", required=True)
    a = ap.parse_args(argv)
    rows = ssirows.load(a.rows)
    logs, chs, rws = [], [], []
    for d in (a.a, a.b):
        res = json.load(open(os.path.join(d, "result.json")))
        row = rows[res["row"]]
        s_ns = res["s_r"] * CLK_PS // 1000
        logs.append(calplan.read_pinlog(os.path.join(d, "pins.txt")))
        chs.append(ssirows.clock_changes(row, s_ns))
        rws.append(row)
    try:
        r = stimdiff(logs[0], logs[1], chs[0], chs[1], rws[0], rws[1])
    except ValueError as e:
        print(f"SSI ABDIFF declared=NO error={e}")
        return 1
    for ln in r["lines"]:
        print(ln)
    print(f"SSI ABDIFF declared={'yes' if r['declared'] else 'NO'} shift_ns={r['shift_ns']} react_ns={r['react_ns']}")
    return 0 if r["declared"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

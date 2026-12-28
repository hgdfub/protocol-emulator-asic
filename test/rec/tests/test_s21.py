#!/usr/bin/env python3
"""W7-A3 offline tests of the S21 toggle exemption of the merged bench's G-C judge (test/rec/gcjudge_rec.py;
docs/plans/w7-a3/README.md §2, ruling W7-112 (3); v1:460, tape §10.1 :1271, §12.7 :1550). Synthetic pad views
(test/judges/vcd1.Wave, clock 20 ns, 400 cycles), the G-C toggle check test/judges/pads.toggle_violations:
  plain-trace-red     a trace pad (uo_out[1]) changing every cycle: c6 without the exemption is red (the reason the
                      exemption exists)
  s21-k0-trace        the same view through the wrapper at k_trace = 0: no violation
  s21-k0-each-pad     each of the five trace pads alone toggling every cycle at k = 0: no violation
  s21-k0-fw-pad-red   the trace pad plus a firmware pad (uio[3] driven, toggling every cycle, f/2) at k = 0: red, on
                      uio_3 only
  s21-k0-uo4-red      uo_out[4] (a G-C firmware pad, not a trace pad) toggling every cycle at k = 0: red
  s21-k1-trace-red    the trace pad toggling every cycle at k_trace = 1: red (no exemption at k >= 1)
  s21-installed       install(0) replaces pads.toggle_violations so that the k = 0 trace view passes and the firmware
                      pad stays red through the module attribute gc_judge.py calls
One PASS/FAIL line each, then 'RECS21 SUMMARY pass=N fail=M'; exit 1 on a failure. S21_IMPL=DIR imports
gcjudge_rec from DIR (default test/rec; tests/stubs_s21 is the stated bad implementation: no exemption). Bounded by the
400-cycle views. Local runs only through tools/hostguard/hostguard.sh."""
import importlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REC = os.path.dirname(HERE)
REPO = os.path.abspath(os.path.join(REC, "..", ".."))
sys.path.insert(0, os.path.join(REPO, "test", "judges"))
sys.path.insert(0, os.path.abspath(os.environ.get("S21_IMPL", REC)))
import pads  # noqa: E402
import vcd1  # noqa: E402
gj = importlib.import_module("gcjudge_rec")

CLK, N = 20, 400
RES = []


def toggling(every=1):
    return [(c * CLK, (c // every) & 1) for c in range(0, N)]


def view(toggle_pads=(), fw_uio=None):
    ch = {}
    for k in range(7):
        ch[f"uo_out_{k}"] = toggling() if f"uo_out_{k}" in toggle_pads else [(0, 0)]
    for j in range(8):
        ch[f"uio_out_{j}"] = toggling() if j == fw_uio else [(0, 0)]
        ch[f"uio_oe_{j}"] = [(0, 1 if j == fw_uio else 0)]
    return vcd1.Wave(ch, N * CLK)


def viol(w, k, wrapped=True):
    return pads.toggle_violations(gj.s21_wave(w, k) if wrapped else w, CLK, [], [])


def case(name, cond, detail):
    RES.append(bool(cond))
    print(f"{'PASS' if cond else 'FAIL'} s21 {name}: {detail}")


def main():
    v = viol(view(["uo_out_1"]), 0, wrapped=False)
    case("plain-trace-red", v and all(p == "uo_out_1" for p, _, _ in v), f"{len(v)} violations {v[:2]}")
    v = viol(view(["uo_out_1"]), 0)
    case("s21-k0-trace", v == [], f"{len(v)} violations {v[:2]}")
    bad = [p for p in gj.TRACE_PADS if viol(view([p]), 0)]
    case("s21-k0-each-pad", bad == [] and set(gj.TRACE_PADS) == {"uo_out_0", "uo_out_1", "uo_out_2", "uo_out_3",
                                                                  "uo_out_5"}, f"pads still red: {bad}")
    v = viol(view(["uo_out_1"], fw_uio=3), 0)
    case("s21-k0-fw-pad-red", v and {p for p, _, _ in v} == {"uio_3"}, f"{len(v)} violations {v[:2]}")
    v = viol(view(["uo_out_4"]), 0)
    case("s21-k0-uo4-red", v and {p for p, _, _ in v} == {"uo_out_4"}, f"{len(v)} violations {v[:2]}")
    v = viol(view(["uo_out_1"]), 1)
    case("s21-k1-trace-red", v and {p for p, _, _ in v} == {"uo_out_1"}, f"{len(v)} violations {v[:2]}")
    orig = gj.install(0)
    try:
        a = pads.toggle_violations(view(["uo_out_1"]), CLK, [], [])
        b = pads.toggle_violations(view(["uo_out_1"], fw_uio=3), CLK, [], [])
    finally:
        pads.toggle_violations = orig
    case("s21-installed", a == [] and b and {p for p, _, _ in b} == {"uio_3"}, f"trace view {len(a)}, fw view {b[:2]}")
    print(f"RECS21 SUMMARY pass={sum(RES)} fail={len(RES) - sum(RES)} impl={os.environ.get('S21_IMPL', 'test/rec')}")
    return 0 if all(RES) else 1


if __name__ == "__main__":
    sys.exit(main())

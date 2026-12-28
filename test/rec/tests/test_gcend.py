#!/usr/bin/env python3
"""W7-A3 offline tests of the judge-view end of a G-C row recorded on the merged bench (test/rec/gcjudge_rec.py;
docs/plans/w7-a3/README.md §2, §9 "judge view ends where the G-C case ends"; ruling W7-112 (4)). Batch 1
(w7a3-b1-20261212233028): W-02.9E1.3M.p25's N1 reason holds the judge view's end (the UART transmit segment ends at
view.end_time, docs/plans/w7-a2/gc/gc_judge.py:97); on the merged bench the pin dump goes on through the record
epilogue (RECCLOSE, the REC_STAT polls), so the end moved by more than the row's shift. The wrapper cuts RUNDIR/pins.vcd
at result.json gc_end_ps (the simulation time when gc_tests.run_case returned, the end of W7-N2's dump) before
gc_judge.py reads it. Synthetic VCD texts (timescale 1 ps or 1 ns):
  cut-at-stamp     cut at an existing time stamp: the changes at that time kept, later ones dropped, last stamp = cut
  cut-between      cut between two stamps: last stamp = the cut (written), later changes dropped
  cut-ns-scale     timescale 1 ns, cut 5000 ps: last stamp '#5'
  cut-off-grid     cut not a whole number of timescale units: refused (ValueError)
  cut-after-end    cut after the dump's last stamp: refused (the dump ends before the G-C case: not a W7-N2 view)
  cut-header       the header (up to $enddefinitions) and the $dumpvars block at time 0 kept byte for byte
  prepare-no-end   a run folder whose result.json has no gc_end_ps: refused, pins.vcd unchanged
  prepare-cut      a run folder with gc_end_ps: pins.vcd cut, the original kept as pins-full.vcd, one 'GCJUDGEREC cut'
                   line naming the cut and the dropped lines
One PASS/FAIL line each, then 'RECGCEND SUMMARY pass=N fail=M'; exit 1 on a failure. S21_IMPL=DIR imports
gcjudge_rec from DIR (default test/rec; tests/stubs_s21 is the stated bad implementation: no cut). Local runs only
through tools/hostguard/hostguard.sh."""
import importlib
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REC = os.path.dirname(HERE)
sys.path.insert(0, os.path.abspath(os.environ.get("S21_IMPL", REC)))
gj = importlib.import_module("gcjudge_rec")
RES = []

HEAD = """$date today $end
$timescale 1ps $end
$scope module tb_host $end
$var wire 1 ! clk $end
$var wire 8 " uo_out [7:0] $end
$upscope $end
$enddefinitions $end
#0
$dumpvars
0!
b0 "
$end
"""
BODY = "#1000\n1!\n#2000\n0!\nb1 \"\n#3000\n1!\n#4000\n0!\nb10 \"\n#5000\n1!\n"


def case(name, fn):
    try:
        ok, detail = fn()
    except Exception as e:  # noqa: BLE001  an exception is a failed case, reported
        ok, detail = False, f"{type(e).__name__}: {e}"
    RES.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} gcend {name}: {detail}")


def stamps(text):
    return [int(x[1:]) for x in text.split("$enddefinitions", 1)[1].splitlines() if x.startswith("#")]


def refused(fn, *a):
    try:
        fn(*a)
    except ValueError as e:
        return True, str(e)
    return False, "not refused"


def c_at():
    out, n = gj.cut_vcd(HEAD + BODY, 3000)
    tail = out.split("$enddefinitions", 1)[1]
    return stamps(out)[-1] == 3000 and "#4000" not in tail and tail.rstrip().endswith("1!") and n == 5, \
        f"stamps {stamps(out)} dropped {n}"


def c_between():
    out, n = gj.cut_vcd(HEAD + BODY, 3500)
    return stamps(out)[-2:] == [3000, 3500] and "#4000" not in out and n == 5, f"stamps {stamps(out)} dropped {n}"


def c_ns():
    out, n = gj.cut_vcd(HEAD.replace("1ps", "1ns") + BODY.replace("000", ""), 3000)
    return stamps(out)[-1] == 3, f"stamps {stamps(out)} dropped {n}"


def c_off():
    return refused(gj.cut_vcd, HEAD.replace("1ps", "1ns") + BODY.replace("000", ""), 3500)


def c_after():
    return refused(gj.cut_vcd, HEAD + BODY, 6000)


def c_head():
    out, _ = gj.cut_vcd(HEAD + BODY, 2000)
    return out.startswith(HEAD + "#1000\n1!\n#2000\n"), repr(out[len(HEAD) - 20:len(HEAD) + 30])


def prep(res):
    d = tempfile.mkdtemp(prefix="gcend-", dir=os.environ.get("TMPDIR"))
    with open(os.path.join(d, "pins.vcd"), "w") as f:
        f.write(HEAD + BODY)
    with open(os.path.join(d, "result.json"), "w") as f:
        json.dump(res, f)
    return d


def c_prep_no_end():
    d = prep({"s_r": 1})
    ok, msg = gj.prepare(d)
    same = open(os.path.join(d, "pins.vcd")).read() == HEAD + BODY
    return (not ok) and same and not os.path.exists(os.path.join(d, "pins-full.vcd")), msg


def c_prep_cut():
    d = prep({"s_r": 1, "gc_end_ps": 4000})
    ok, msg = gj.prepare(d)
    full = open(os.path.join(d, "pins-full.vcd")).read()
    cut = open(os.path.join(d, "pins.vcd")).read()
    return ok and full == HEAD + BODY and stamps(cut)[-1] == 4000 and "#5000" not in cut and \
        msg.startswith("GCJUDGEREC cut pins.vcd at 4000 ps") and "dropped 2" in msg, msg


def main():
    case("cut-at-stamp", c_at)
    case("cut-between", c_between)
    case("cut-ns-scale", c_ns)
    case("cut-off-grid", c_off)
    case("cut-after-end", c_after)
    case("cut-header", c_head)
    case("prepare-no-end", c_prep_no_end)
    case("prepare-cut", c_prep_cut)
    print(f"RECGCEND SUMMARY pass={sum(RES)} fail={len(RES) - sum(RES)} impl={os.environ.get('S21_IMPL', 'test/rec')}")
    return 0 if all(RES) else 1


if __name__ == "__main__":
    sys.exit(main())

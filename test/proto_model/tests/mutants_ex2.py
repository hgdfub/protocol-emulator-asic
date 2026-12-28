#!/usr/bin/env python3
"""Mutants of the EX2 pre-gate code (W4; contract docs/plans/w4-ex2/pregate/CONTRACT.md): one exact replacement each
in a scratch copy of ex2.py, n9.py, uartstim.py, uartcases.py and run_matrix.py, then tests/test_ex2.py with PM_IMPL
pointing at the copy. KILLED = the tests ran (SUMMARY), at least one FAIL line, and no import error (a mutant that
does not compile or import is reported as such, not as a kill; docs/lessons.md 2026-10-03). A run over 60 s counts
as killed (TIMEOUT), each run is limited to 1 GiB of address space (docs/lessons.md 2026-11-16). An edit that does
not apply exactly once is reported as NOT KILLED. m0 (no edit) must pass. Host only (python3, standard library); run
it through tools/hostguard/hostguard.sh.
usage: python3 -I test/proto_model/tests/mutants_ex2.py      exit 0 iff m0 passes and every mutant is killed
"""
import os
import pathlib
import resource
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
SRC = HERE.parent
MODS = ("ex2.py", "n9.py", "uartstim.py", "uartcases.py", "run_matrix.py")
TIMEOUT_S = 60
AS_BYTES = 1 << 30
MUTANTS = [
    # ex2.py: the predicate
    ("e1 m_c one cycle", "ex2.py", "M_C_CYCLES = 2 ", "M_C_CYCLES = 1 "),
    ("e2 floor for ceil in S_stop,max", "ex2.py", "return 3 + -(-(h + k * per) // 256)", "return 3 + (h + k * per) // 256"),
    ("e3 phase bound 2 cycles, not 3", "ex2.py", "return 3 + -(-(h + k * per) // 256)", "return 2 + -(-(h + k * per) // 256)"),
    ("e4 L without the stop bit", "ex2.py", "k = n + (0 if p == \"none\" else 1) + 1", "k = n + (0 if p == \"none\" else 1)"),
    ("e5 chip parity ignored in L", "ex2.py", "k = n + (0 if p == \"none\" else 1) + 1", "k = n + 0 + 1"),
    ("e6 lower bound not strict", "ex2.py", "if not lower < t0 + d:", "if not lower <= t0 + d:"),
    ("e7 upper bound not strict", "ex2.py", "if not ds < bmin:", "if not ds <= bmin:"),
    ("e8 stop_bits >= 1.0 not asserted", "ex2.py", "    if sb < 1.0:", "    if False:"),
    ("e9 no start-edge check", "ex2.py",
     "if not (0 < j < len(ch) and ch[j][0] == t0 and ch[j][1] == 0 and ch[j - 1][1] == 1):", "if not (0 < j < len(ch)):"),
    ("e10 D to the line's last change", "ex2.py", "d = ch[j + 1][0] - t0", "d = ch[-1][0] - t0"),
    ("e11 unselected short low not counted", "ex2.py", "        elif kind == \"short_low\":", "        elif False:"),
    ("e12 selected frames not marked for clause (b)", "ex2.py",
     "marked = [dict(f, ex2=s[\"selected\"]) for f, s in zip(frames, sels)]", "marked = [dict(f) for f in frames]"),
    ("e13 sigrok options of a bit time 1 ns longer", "ex2.py", "sig = n9.uart_options(1e9 / bit_ns, n, parity)",
     "sig = n9.uart_options(1e9 / (bit_ns + 1), n, parity)"),
    ("e14 expect ignored in the exit status", "ex2.py",
     "return 0 if n_agree == n_exp and unexpected_error == 0 else 1", "return 0 if unexpected_error == 0 else 1"),
    ("e15 next_t0 ignored", "ex2.py", "    if \"next_t0\" in c:", "    if False:"),
    # ex2.py: t0 a frame start under the runner's receiver rule (2026-11-19, calibration README 1.4 and 1.6)
    ("e16 t0 not checked against the receiver's frame starts", "ex2.py",
     "    if t0 not in _receiver_starts(tuple(ch), n, parity, rb, t_from, t_to):", "    if False:"),
    ("e17 receiver bit_ns ignored", "ex2.py", "rb = 1e9 / baud if bit_ns is None else bit_ns", "rb = 1e9 / baud"),
    ("e18 default receiver bit time not the call's", "ex2.py", "rb = 1e9 / baud if bit_ns is None else bit_ns",
     "rb = 1000 if bit_ns is None else bit_ns"),
    ("e19 receiver armed from 0 whatever t_from", "ex2.py", "_receiver_starts(tuple(ch), n, parity, rb, t_from, t_to)",
     "_receiver_starts(tuple(ch), n, parity, rb, 0, t_to)"),
    ("e20 judge_segment does not pass the segment start", "ex2.py", "bit_ns=bit_ns, t_from=start_ns, t_to=end_ns)",
     "bit_ns=bit_ns, t_from=0, t_to=end_ns)"),
    ("e21 receiver bit_ns not validated", "ex2.py",
     "or not math.isfinite(rb) or rb <= 0:", "or False:"),
    # n9.py: clause (b) and pd.py's formulas
    ("b1 data value not checked", "n9.py", "if len(data) != 1 or _hex_value(data[0][3]) != 0:", "if len(data) != 1:"),
    ("b2 at least one rx-data row", "n9.py", "if len(data) != 1 or _hex_value(data[0][3]) != 0:",
     "if not data or _hex_value(data[0][3]) != 0:"),
    ("b3 FE position not checked", "n9.py",
     "warn[0][3] == \"Frame error\" and (warn[0][0], warn[0][1]) == want):", "warn[0][3] == \"Frame error\"):"),
    ("b4 at least one FE row", "n9.py", "if not (len(warn) == 1 and", "if not (len(warn) >= 1 and"),
    ("b5 PE expected for even", "n9.py", "want_pe = 1 if sigrok[\"parity\"] == \"odd\" else 0",
     "want_pe = 1 if sigrok[\"parity\"] == \"even\" else 0"),
    ("b6 rx-break not checked", "n9.py", "    if brk:\n", "    if False:\n"),
    ("b7 stop sample without the parity bit", "n9.py", "bitnum = 1 + n + (0 if p == \"none\" else 1)", "bitnum = 1 + n"),
    ("b8 putg range floor and ceil swapped", "n9.py",
     "want = (s - math.floor(bw / 2.0), s + math.ceil(bw / 2.0))", "want = (s - math.ceil(bw / 2.0), s + math.floor(bw / 2.0))"),
    ("b9 rows before t0 kept", "n9.py", "if a >= t0 and c in N9_CLASSES:", "if c in N9_CLASSES:"),
    ("b10 baudrate truncated, not rounded", "n9.py", "{\"baudrate\": int(round(baud)),", "{\"baudrate\": int(baud),"),
    ("b11 break_min ignores stop_bits", "n9.py", "    frame_samples += sb\n", "    frame_samples += 1.0\n"),
    ("b12 selected frames judged by their kind", "n9.py", "        if f.get(\"ex2\"):", "        if False:"),
    # uartstim.py: the short low's length
    ("s1 low_ns ignored", "uartstim.py", "            low = low_ns\n", "            low = low\n"),
    ("s2 low_ns lower limit not checked", "uartstim.py",
     "or not (2 * (1 + n + np_) + 1) * bit_ns < 2 * low_ns < 2 * total):", "or not 2 * low_ns < 2 * total):"),
    ("s3 stream drops low_ns", "uartstim.py", "kind, *fr[6:8])", "kind, *fr[6:7])"),
    # uartcases.py: W-06 placement and the chip
    ("c1 moved frames at the lower edge", "uartcases.py", "    return (lo + hi) // 2\n", "    return lo + 1\n"),
    ("c2 every short low moved", "uartcases.py", "    if lo < default < hi:\n        return default\n",
     "    if False:\n        return default\n"),
    ("c3 the run's chip from the table", "uartcases.py", "    if build is None:\n        per, h = NCO",
     "    if True:\n        per, h = NCO"),
    ("c4 window from the nominal baud", "uartcases.py",
     "ex2.window(ex2_chip(case), n9.uart_options(1e9 / T, case.n, case.parity))",
     "ex2.window(ex2_chip(case), n9.uart_options(case.baud, case.n, case.parity))"),
    # run_matrix.py: the n9a column
    ("r1 n9a findings recorded only (as in W3)", "run_matrix.py", "        fa += f_\n", "        recorded += f_\n"),
    ("r2 rx_n9a does not pass the segment start", "run_matrix.py", "start_ns=s[\"start_ns\"],", "start_ns=0,"),
]


def limit():
    resource.setrlimit(resource.RLIMIT_AS, (AS_BYTES, AS_BYTES))


def run_tests(impl):
    # -B and a cleared __pycache__: -I ignores PYTHONDONTWRITEBYTECODE, and a cached .pyc of a same-size edit made in
    # the same second as the previous one would run stale code (first run of this script: e1 "survived" that way)
    shutil.rmtree(pathlib.Path(impl) / "__pycache__", ignore_errors=True)
    env = dict(os.environ, PM_IMPL=str(impl), PYTHONDONTWRITEBYTECODE="1")
    try:
        p = subprocess.run([sys.executable, "-I", "-B", str(HERE / "test_ex2.py")], capture_output=True, text=True,
                           env=env, timeout=TIMEOUT_S, preexec_fn=limit)
    except subprocess.TimeoutExpired:
        return None, [], [], ["TIMEOUT"]
    out = (p.stdout + p.stderr).splitlines()
    return p.returncode, [l for l in out if l.startswith("SUMMARY")], [l for l in out if l.startswith("FAIL")], out


def main():
    scratch = pathlib.Path(tempfile.mkdtemp(prefix="ex2-mut-"))
    ok = True
    try:
        for m in MODS:
            shutil.copy(SRC / m, scratch / m)
        rc, s, f, out = run_tests(scratch)
        good = rc == 0 and s and "0 failed" in s[-1]
        print(f"== m0 baseline: {s[-1] if s else 'no SUMMARY'} -> {'OK' if good else 'BAD'}", flush=True)
        if not good:
            print("\n".join(out[-20:]))
            return 1
        killed = 0
        for name, mod, old, new in MUTANTS:
            text = (SRC / mod).read_text()
            if text.count(old) != 1:
                print(f"== {name}: EDIT DID NOT APPLY ({text.count(old)} matches) -> NOT KILLED")
                ok = False
                continue
            mutated = text.replace(old, new)
            try:
                compile(mutated, mod, "exec")
            except SyntaxError as e:
                print(f"== {name}: DOES NOT COMPILE ({e}) -> not a kill")
                ok = False
                continue
            (scratch / mod).write_text(mutated)
            try:
                rc, s, f, out = run_tests(scratch)
            finally:
                shutil.copy(SRC / mod, scratch / mod)
            if out == ["TIMEOUT"]:
                print(f"== {name}: TIMEOUT after {TIMEOUT_S} s -> KILLED")
                killed += 1
                continue
            if any("import errors" in l for l in f):
                print(f"== {name}: IMPORT FAILED -> not a kill; {f[0][:200]}")
                ok = False
                continue
            if s and f:
                killed += 1
                print(f"== {name}: KILLED ({s[-1]}); first: {f[0][:160]}")
            else:
                ok = False
                print(f"== {name}: NOT KILLED ({s[-1] if s else 'no SUMMARY'}, rc {rc})")
        print(f"RESULT: {killed}/{len(MUTANTS)} mutants killed")
        return 0 if ok and killed == len(MUTANTS) else 1
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())

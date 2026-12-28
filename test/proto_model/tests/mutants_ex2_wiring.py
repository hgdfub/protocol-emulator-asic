#!/usr/bin/env python3
"""Mutants of the EX2 runner wiring (W4, EX2 calibration step 3, 2026-11-19; receipt docs/plans/w4-ex2/calibration/
README.md): one exact replacement each in a scratch copy of ex2.py and run_matrix.py (with n9.py, uartstim.py and
uartcases.py copied unchanged), then tests/test_ex2_wiring.py AND tests/test_ex2.py with PM_IMPL pointing at the copy.
KILLED = at least one of the two test files ran (SUMMARY) and has a FAIL line, and neither reports an import error. A
run over 60 s counts as killed (TIMEOUT); each run is limited to 1 GiB of address space. An edit that does not apply
exactly once is NOT KILLED. m0 (no edit) must pass both files. Host only; run it through tools/hostguard/hostguard.sh.
usage: python3 -I test/proto_model/tests/mutants_ex2_wiring.py      exit 0 iff m0 passes and every mutant is killed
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
TESTS = ("test_ex2_wiring.py", "test_ex2.py")
TIMEOUT_S = 60
AS_BYTES = 1 << 30
MUTANTS = [
    ("w1 exemption_off ignored", "ex2.py", "off = exemption_off or (", "off = None or ("),
    ("w2 clause (b) does not withhold the exemption", "ex2.py",
     "(\"clause (b) red for this frame\" if cb else None)", "(None)"),
    ("w3 missing Break recorded, not counted, when not applied", "ex2.py",
     "                findings.append(nap)\n", "                recorded.append(nap)\n"),
    ("w4 missing Break counted only when sigrok gives one", "ex2.py",
     "if \"rx-break\" not in got:", "if \"rx-break\" in got:"),
    ("w5 rx_n9a drops exemption_off", "run_matrix.py", "s[\"bit_ns\"], exemption_off=exemption_off)", "s[\"bit_ns\"])"),
    ("w6 N3 red does not withhold the exemption", "run_matrix.py", "    if n3_findings:\n", "    if False:\n"),
    ("w7 the waived line also when not applied", "ex2.py", "            if off is None:\n", "            if True:\n"),
]


def limit():
    resource.setrlimit(resource.RLIMIT_AS, (AS_BYTES, AS_BYTES))


def run_tests(impl):
    shutil.rmtree(pathlib.Path(impl) / "__pycache__", ignore_errors=True)
    env = dict(os.environ, PM_IMPL=str(impl), PYTHONDONTWRITEBYTECODE="1")
    summ, fails, outs = [], [], []
    for t in TESTS:
        try:
            p = subprocess.run([sys.executable, "-I", "-B", str(HERE / t)], capture_output=True, text=True, env=env,
                               timeout=TIMEOUT_S, preexec_fn=limit)
        except subprocess.TimeoutExpired:
            return None, [], [], ["TIMEOUT"]
        out = (p.stdout + p.stderr).splitlines()
        summ += [f"{t}: {l}" for l in out if l.startswith("SUMMARY")]
        fails += [f"{t}: {l}" for l in out if l.startswith("FAIL")]
        outs += out
    return 0, summ, fails, outs


def main():
    scratch = pathlib.Path(tempfile.mkdtemp(prefix="ex2w-mut-"))
    ok = True
    try:
        for m in MODS:
            shutil.copy(SRC / m, scratch / m)
        _, s, f, out = run_tests(scratch)
        good = len(s) == len(TESTS) and all("0 failed" in x for x in s) and not f
        print(f"== m0 baseline: {' | '.join(s) or 'no SUMMARY'} -> {'OK' if good else 'BAD'}", flush=True)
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
                _, s, f, out = run_tests(scratch)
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
                print(f"== {name}: KILLED ({' | '.join(s)}); first: {f[0][:160]}")
            else:
                ok = False
                print(f"== {name}: NOT KILLED ({' | '.join(s) or 'no SUMMARY'})")
        print(f"RESULT: {killed}/{len(MUTANTS)} mutants killed")
        return 0 if ok and killed == len(MUTANTS) else 1
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())

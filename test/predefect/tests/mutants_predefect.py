#!/usr/bin/env python3
"""One-point mutants of test/predefect/predefect.py; each must make tests/test_predefect.py fail.
usage: python3 -B test/predefect/tests/mutants_predefect.py     Exit 0 iff all are killed and the baseline passes."""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
SRC = (HERE.parent / "predefect.py").read_text()
MUTANTS = [
    ("m1 INIT after the START line", "lines[:i] + [INIT_LINE] + lines[i:]", "lines[:i + 1] + [INIT_LINE] + lines[i + 1:]"),
    ("m2 synchronizer delay left out", "    a = t_rise_ns // clk + 2\n", "    a = t_rise_ns // clk\n"),
    ("m3 err L instead of L + 1", '"LATCH.ERR": min(c["L"] + 1, 255)', '"LATCH.ERR": min(c["L"], 255)'),
    ("m4 PC of the predicting instruction", '"LATCH.PC": PC_BIT_WAIT', '"LATCH.PC": PC_INB_SS'),
    ("m5 START without the SCL-high test", "if v == 0 and sda[i - 1][1] == 1 and _level(scl, t) == 1:",
     "if v == 0 and sda[i - 1][1] == 1:"),
    ("m6 pad events not shifted", "int(t) + offset_ns, pad, int(v)", "int(t), pad, int(v)"),
    ("m7 DIVCNT not checked", '    if _val(export.get("DIVCNT", "0x0")) != 0:', '    if False:'),
    ("m8 first rise not after the START", "if t > t0 and v == 1 and scl[i - 1][1] == 0:", "if v == 1 and scl[i - 1][1] == 0:"),
    ("m9 window E at 40 MHz", '"E": 20, "L": 1, "tr": 37500', '"E": 21, "L": 1, "tr": 37500'),
    ("m10 lag without the INIT issue", "    return math.ceil(CONFIG[clk][\"H\"]) + 3", "    return math.ceil(CONFIG[clk][\"H\"]) + 2"),
]


def run(impl):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    if impl:
        env["PD_IMPL"] = impl
    p = subprocess.run([sys.executable, "-B", str(HERE / "test_predefect.py")], capture_output=True, text=True, env=env)
    return p.returncode, (p.stderr.strip().splitlines() or [""])[-1]


def main():
    killed = 0
    for name, old, new in MUTANTS:
        n = SRC.count(old)
        if n != 1:
            print(f"{name}: MUTANT-ERROR (pattern found {n} times)")
            continue
        d = tempfile.mkdtemp()
        try:
            (pathlib.Path(d) / "predefect.py").write_text(SRC.replace(old, new))
            rc, last = run(d)
        finally:
            shutil.rmtree(d)
        killed += rc != 0
        print(f"{name}: {'KILLED' if rc != 0 else 'SURVIVED'} ({last})")
    rc, last = run(None)
    print(f"baseline: {last}")
    print(f"RESULT: {killed} of {len(MUTANTS)} mutants killed")
    return 0 if killed == len(MUTANTS) and rc == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

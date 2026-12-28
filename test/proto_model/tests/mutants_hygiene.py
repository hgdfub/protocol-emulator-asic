#!/usr/bin/env python3
"""One-point mutants of the hygiene classification in run_matrix.py (ruling Q7); each must make
tests/test_hygiene.py fail. Pure Python. usage: python3 -B test/proto_model/tests/mutants_hygiene.py
Exit 0 iff every mutant is killed and the unmutated baseline passes."""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
SRC = (HERE.parent / "run_matrix.py").read_text()
MUTANTS = [
    ("h1 exemption removed", "mw = [n for n in notes if n not in rej and n not in od and per_use_kind(n) is None]",
     "mw = [n for n in notes if n not in rej and n not in od]"),
    ("h2 per-use text not anchored", "if rx.fullmatch(m.group(1)):", "if rx.search(m.group(1)):"),
    ("h3 every isa 5.10.6 note exempt", "and per_use_kind(n) is None]", "and \"isa 5.10.6\" not in n]"),
    ("h4 counts not kept", "            out[k] += 1", "            out[k] += 0"),
    ("h5 slot JMP: J not tied to the cycles paid", r'r"\(J = \1; isa 5\.10\.6\)"', r'r"\(J = \d+; isa 5\.10\.6\)"'),
    ("h6 model-note prefix not required", '_MODEL_NOTE.fullmatch(note)', '_MODEL_NOTE.search("cycle 0: model: core0: " + note.split(": ")[-1])'),
]


def run(impl):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    if impl:
        env["HYG_IMPL"] = impl
    p = subprocess.run([sys.executable, "-B", str(HERE / "test_hygiene.py")], capture_output=True, text=True, env=env)
    return p.returncode, (p.stdout.strip().splitlines() or [""])[-1]


def main():
    killed = 0
    for name, old, new in MUTANTS:
        n = SRC.count(old)
        if n != 1:
            print(f"{name}: MUTANT-ERROR (pattern found {n} times)")
            continue
        d = tempfile.mkdtemp()
        try:
            (pathlib.Path(d) / "run_matrix.py").write_text(SRC.replace(old, new))
            rc, last = run(d)
        finally:
            shutil.rmtree(d)
        ok = rc != 0
        killed += ok
        print(f"{name}: {'KILLED' if ok else 'SURVIVED'} ({last})")
    rc, last = run(None)
    print(f"m0 baseline: {last}")
    print(f"RESULT: {killed} of {len(MUTANTS)} mutants killed")
    return 0 if killed == len(MUTANTS) and rc == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

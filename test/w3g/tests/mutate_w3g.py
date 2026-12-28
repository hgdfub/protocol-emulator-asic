#!/usr/bin/env python3
"""Mutants of test/w3g/w3g.py: one textual change each in a scratch copy; tests/test_w3g.py (W3G_IMPL pointing at the
copy) must go red on every mutant. An edit that does not apply exactly once is NOT KILLED. Host only.
Run: PYTHONDONTWRITEBYTECODE=1 python3 test/w3g/tests/mutate_w3g.py   (exit 0 iff every mutant is killed)"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve()
SRC = HERE.parents[1] / "w3g.py"
TEST = HERE.parent / "test_w3g.py"
MUTANTS = [
    ("step rc not parsed", '            out[m.group(1)]["rc"] = int(m.group(2))\n', ""),
    ("step rc not checked", '    if seg["rc"] != 0:', "    if False:"),
    ("forbidden lines ignored", '    for rx in exp.get("forbid", []):', "    for rx in []:"),
    ("NOT CONFIGURED not reported", '    if any(l.startswith("NOT CONFIGURED") for l in lines):', "    if False:"),
    ("bm-run rc ignored", '    elif bm["rc"] != 0:', "    elif False:"),
    ("no bm-run line accepted", '        out.append("no bm-run line")', "        pass"),
    ("a missing step accepted", '            out.append(f"{name}: step missing from the output")\n', ""),
    ("RS-1 failure counters ignored", "        for k in RS1_ZERO:", "        for k in ():"),
    ("RS-1 quota ignored", '        if s.get("programs") != RS1_PROGRAMS:', "        if False:"),
    ("RS-1 seed ignored", '    if rep.get("seed") != RS1_SEED:', "    if False:"),
    ("RS-1 missing setting ignored", '            out.append(f"{sid}: not in the report")\n', ""),
    ("table: nothing run passes", "    ok = bool(rows) and all(", "    ok = all("),
    ("count only as a minimum", "        if got != n:", "        if got < n:"),
    ("unexpected judge files ignored", '                if k.startswith("judges-") and k not in EXPECT["judges"]]',
     '                if False]'),
]


def run(d):
    env = dict(os.environ, W3G_IMPL=str(d), PYTHONDONTWRITEBYTECODE="1")
    p = subprocess.run([sys.executable, "-B", str(TEST)], capture_output=True, text=True, env=env)
    return p.returncode, (p.stderr.strip().splitlines() or ["?"])[-1]


def main():
    src = SRC.read_text()
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="w3gmut-"))
    try:
        (tmp / "w3g.py").write_text(src)
        rc, last = run(tmp)
        print(f"m0 baseline: {last} -> {'OK' if rc == 0 else 'BAD'}")
        if rc != 0:
            sys.exit(1)
        killed = 0
        for name, old, new in MUTANTS:
            if src.count(old) != 1:
                print(f"{name}: EDIT DID NOT APPLY ({src.count(old)} matches) -> NOT KILLED")
                continue
            (tmp / "w3g.py").write_text(src.replace(old, new))
            rc, last = run(tmp)
            killed += rc != 0
            print(f"{name}: {'KILLED' if rc != 0 else 'NOT KILLED'} ({last})")
        (tmp / "w3g.py").write_text(src)
        rc, last = run(tmp)
        print(f"m0 baseline (last): {last} -> {'OK' if rc == 0 else 'BAD'}")
        print(f"RESULT: {killed} of {len(MUTANTS)} mutants killed")
        sys.exit(0 if killed == len(MUTANTS) and rc == 0 else 1)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Mutants of the helpers of test/wp8a2/ditto_protocols.py: one textual change each in a scratch copy; the tests
(DP_IMPL pointing at the copy) must go red on every mutant. Host only.
Run: PYTHONDONTWRITEBYTECODE=1 python3 test/wp8a2/tests/mutate.py   (exit 0 iff every mutant is killed)"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve()
SRC = HERE.parents[1] / "ditto_protocols.py"
TEST = HERE.parent / "test_ditto_protocols.py"
MUTANTS = [
    ("model.txt not preferred", '    if "model.txt" in names:', "    if False:"),
    ("the first pass taken", "            if best is None or key > best[0]:", "            if best is None or key < best[0]:"),
    ("rounds ignored", "            key = (int(m.group(1) or 0), int(m.group(2)))", "            key = (0, int(m.group(2)))"),
    ("rounds compared as text", "            key = (int(m.group(1) or 0), int(m.group(2)))",
     "            key = (m.group(1), int(m.group(2)))"),
    ("probe runs taken", '_FP = re.compile(r"^fp(\\d*)\\.p(\\d{2})\\.txt$")', '_FP = re.compile(r"^\\w*?(\\d*)\\.p(\\d{2})\\.txt$")'),
    ("mismatch count not read", "    return (int(m.group(1)), int(m.group(2))) if m else None",
     "    return (int(m.group(1)), 0) if m else None"),
    ("a mismatch counted as ok", "        good = r[\"check_ok\"] and r[\"replay_ok\"] and n_mm == 0",
     "        good = r[\"check_ok\"] and r[\"replay_ok\"]"),
    ("a failed check counted as ok", "        good = r[\"check_ok\"] and r[\"replay_ok\"] and n_mm == 0",
     "        good = r[\"replay_ok\"] and n_mm == 0"),
    ("errors not listed", '            s["bad"].append(r["name"])\n            continue', "            continue"),
    ("window always 4096", "        win = min(4096, r[\"cycles\"])", "        win = 4096"),
    ("rate over the sum", '        s["max_rate_mwps"] = max(s["max_rate_mwps"], r["words"] / (r["cycles"] * per) / 1e6)',
     '        s["max_rate_mwps"] = r["words"] / (r["cycles"] * per) / 1e6'),
    ("overflow not counted", '        s["overflow42"] += r.get("overflow42") is not None', '        pass'),
]


def run(d):
    env = dict(os.environ, DP_IMPL=str(d), PYTHONDONTWRITEBYTECODE="1")
    p = subprocess.run([sys.executable, "-B", str(TEST)], capture_output=True, text=True, env=env)
    return p.returncode, (p.stderr.strip().splitlines() or ["?"])[-1]


def main():
    src = SRC.read_text()
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="dpmut-"))
    try:
        (tmp / "ditto_protocols.py").write_text(src)
        rc, last = run(tmp)
        print(f"m0 baseline: {last} -> {'OK' if rc == 0 else 'BAD'}")
        if rc != 0:
            sys.exit(1)
        killed = 0
        for name, old, new in MUTANTS:
            if src.count(old) != 1:
                print(f"{name}: EDIT DID NOT APPLY ({src.count(old)} matches) -> NOT KILLED")
                continue
            (tmp / "ditto_protocols.py").write_text(src.replace(old, new))
            rc, last = run(tmp)
            killed += rc != 0
            print(f"{name}: {'KILLED' if rc != 0 else 'NOT KILLED'} ({last})")
        (tmp / "ditto_protocols.py").write_text(src)
        rc, last = run(tmp)
        print(f"m0 baseline (last): {last} -> {'OK' if rc == 0 else 'BAD'}")
        print(f"RESULT: {killed} of {len(MUTANTS)} mutants killed")
        sys.exit(0 if killed == len(MUTANTS) and rc == 0 else 1)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()

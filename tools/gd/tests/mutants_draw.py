"""Mutant run for tools/gd/draw.py (W9-GD item 1 calibration: "a wrong order, modulo or second-pick rule must
fail the tests"). Each mutant is a copy of draw.py with one substitution, placed at WORK/mNN/tools/gd/draw.py
next to a symlink WORK/mNN/tools/drand -> the repo's tools/drand, and the whole test_draw.py suite is run against
it (GD_DRAW_PY). m00 is the unmodified copy and must PASS; every other mutant must FAIL.
Usage: python3 -I mutants_draw.py WORK_DIR    (exit 0 iff m00 passes and every mutant is killed)
"""
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[2]
SRC = (HERE.parent / "draw.py").read_text(encoding="utf-8")

MUTANTS = [
    ("m00 control (unchanged)", None, None),
    ("m01 order: JTAG and SWD swapped", '    "JTAG",\n    "SWD",\n', '    "SWD",\n    "JTAG",\n'),
    ("m02 first modulus 9", "i1 = u0 % n", "i1 = u0 % (n - 1)"),
    ("m03 little-endian blocks", 'u0 = int.from_bytes(blocks[:32], "big")', 'u0 = int.from_bytes(blocks[:32], "little")'),
    ("m04 first pick from S, not B_0", 'u0 = int.from_bytes(blocks[:32], "big")', 'u0 = int.from_bytes(s, "big")'),
    ("m05 second: full list mod 10, skip a collision",
     "return Draw(s.hex(), u0, u1, i1, i2, rest[i2])",
     "return Draw(s.hex(), u0, u1, i1, i2, (u1 % n) if (u1 % n) != i1 else (i1 + 1) % n)"),
    ("m06 second: index i2 into the full list, skip a collision",
     "return Draw(s.hex(), u0, u1, i1, i2, rest[i2])",
     "return Draw(s.hex(), u0, u1, i1, i2, i2 if i2 != i1 else (i2 + 1) % n)"),
    ("m07 second: remaining list rotated to start after the first",
     "rest = [i for i in range(n) if i != i1]", "rest = [(i1 + 1 + k) % n for k in range(n - 1)]"),
    ("m08 same block for both picks", 'u1 = int.from_bytes(blocks[32:], "big")', "u1 = u0"),
    ("m09 seed over raw commit bytes",
     "s = ds.seed(commit_hex, randomness_hex)  # validates both input formats",
     "ds.seed(commit_hex, randomness_hex); s = hashlib.sha256(bytes.fromhex(commit_hex) + "
     "bytes.fromhex(randomness_hex)).digest()"),
    ("m10 second modulus 10 then 9", "i2 = u1 % (n - 1)", "i2 = u1 % n % (n - 1)"),
]


def main(argv):
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    work = pathlib.Path(argv[1]).resolve()
    ok = True
    for name, old, new in MUTANTS:
        tag = name.split()[0]
        if old is not None and SRC.count(old) != 1:
            print(f"ERROR {name}: pattern found {SRC.count(old)} times")
            ok = False
            continue
        text = SRC if old is None else SRC.replace(old, new)
        d = work / tag / "tools"
        (d / "gd").mkdir(parents=True, exist_ok=False)
        (d / "drand").symlink_to(REPO / "tools" / "drand")
        (d / "gd" / "draw.py").write_text(text, encoding="utf-8")
        env = dict(os.environ, GD_DRAW_PY=str(d / "gd" / "draw.py"), PYTHONDONTWRITEBYTECODE="1")
        p = subprocess.run([sys.executable, "-I", "-m", "unittest", "discover", "-s", str(HERE), "-p", "test_draw.py"],
                           capture_output=True, text=True, env=env, timeout=600)
        last = [ln for ln in p.stderr.splitlines() if ln.startswith(("OK", "FAILED"))]
        verdict = "PASS" if p.returncode == 0 else "FAIL"
        expect = "PASS" if old is None else "FAIL"
        good = verdict == expect
        ok &= good
        print(f"{tag}: {verdict} ({last[-1] if last else 'no summary'}) expected {expect} -> "
              f"{'ok' if good else 'NOT OK'}  [{name}]")
    print("ALL MUTANTS KILLED, CONTROL PASSES" if ok else "MUTANT RUN NOT OK")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))

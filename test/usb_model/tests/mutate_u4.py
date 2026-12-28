#!/usr/bin/env python3
"""Mutants of the pure functions of test/usb_model/u4.py: each one textual change in a scratch copy; the tests
(test_u4.py, run with U4_IMPL pointing at the copy) must go red on every mutant. An edit that does not apply exactly
once is NOT KILLED. m0 (no edit) must pass. Host only.
Run: PYTHONDONTWRITEBYTECODE=1 python3 test/usb_model/tests/mutate_u4.py   (exit 0 iff every mutant is killed)
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve()
SRC = HERE.parents[1] / "u4.py"
TEST = HERE.parent / "test_u4.py"

MUTANTS = [
    ("CLKREC_ADV written to [3:0]", "| (adv << 4):04X}", "| adv:04X}"),
    ("other NCO_CTL bits dropped", "(int(m.group(2), 16) & ~0xF0) | (adv << 4)", "(adv << 4)"),
    ("CLKREC_ADV 16 accepted", "0 <= adv <= 15", "0 <= adv <= 16"),
    ("NCO_CTL found twice accepted", "    if len(found) != 1:", "    if len(found) < 1:"),
    ("a direct transition given skew 1", "            out.append(0)", "            out.append(1)"),
    ("an EOP's SE0 taken as a transition", " \\\n                and tl[i + 1][0] - tl[i][0] < max_ns:", ":"),
    ("a skew past the next change accepted", "            if i + 1 < len(ch) and nt >= ch[i + 1][0]:",
     "            if False:"),
    ("only= ignored", "        times &= set(only)", "        pass"),
    ("SE0 width moves its start", "            if t == t_end:", "            if t == t_start:"),
    ("SE0 width without a closed SE0 accepted", "    if not iv or iv[0][1] is None:", "    if False:"),
    ("shift moves time 0", "(t + dt if t > 0 else t, v)", "(t + dt, v)"),
    ("truncate keeps a pad at n * period", "int(f[1]) >= n * period", "int(f[1]) > n * period"),
    ("truncate keeps an OP at cycle n", 'f[0] == "op" and int(f[1]) >= n:', 'f[0] == "op" and int(f[1]) > n:'),
    ("pads sorted by pad first", "for t, p, v in sorted((t, p, v) for p in ev for t, v in ev[p])",
     "for t, p, v in sorted(((t, p, v) for p in ev for t, v in ev[p]), key=lambda x: (x[1], x[0]))"),
    ("the first WAIT exit taken as d", "            d = n\n", "            d = n if d is None else d\n"),
    ("cycles without the WAIT", '"cycles": ctl - d + 1', '"cycles": ctl - d'),
    ("pass range not contiguous", "    while lo > 0 and passes[lo - 1]:", "    while lo > 0:"),
    ("runs merge a gap of one", "if out and v == out[-1][1] + 1:", "if out and v <= out[-1][1] + 2:"),
    ("sweep: mixed rows counted as changes", "sum(1 for a, b in zip(pure, pure[1:]) if a != b)",
     "sum(1 for a, b in zip(cls, cls[1:]) if a != b)"),
    ("nco: tick only above p", "        tick = acc + 256 >= p", "        tick = acc + 256 > p"),
    ("nco: re-phase value not clamped", "    reph = min(p // 2 + 256 * adv, p - 256)", "    reph = p // 2 + 256 * adv"),
    ("nco: a normal update equal to the re-phase value counted", '"rephase": nxt != normal and nxt == reph}',
     '"rephase": nxt == reph}'),
    ("nco: tick leaves ACC - p", "normal = acc + 256 - p if tick else acc + 256", "normal = acc - p if tick else acc + 256"),
    ("band: the boundary's mixed rows counted as failures", "    if j < len(cls):\n        while j > 0 and cls[j - 1] == \"mixed\":",
     "    if False:\n        while j > 0 and cls[j - 1] == \"mixed\":"),
    ("band: all_fail with any false phase", '"all_fail": [r["w"] for r in below if not any(r["nak"])]',
     '"all_fail": [r["w"] for r in below if not all(r["nak"])]'),
    ("band: failures only where every phase fails", 'fails = [r["w"] for r in below if not all(r["nak"])]',
     'fails = [r["w"] for r in below if not any(r["nak"])]'),
    ("search: fine steps start at the last pass", "for t in range(last + fine, s, fine):", "for t in range(last, s, fine):"),
    ("search: the cap not evaluated", "    if grid[-1] != hi:\n        grid.append(hi)", "    if False:\n        grid.append(hi)"),
    ("search: limit kept at the coarse pass", "                last = t\n            return last, s, pts",
     "            return last, s, pts"),
    ("search: a failure at 0 not handled", "            if last is None:\n                return None, s, pts",
     "            if False:\n                return None, s, pts"),
    ("ticks: V of the next cycle", '"V": v.get(r["N"]),', '"V": v.get(r["N"] + 1),'),
    ("ticks: decoder state of the tick cycle", 'after = nxt[r["N"] + 1]', 'after = nxt[r["N"]]'),
    ("divergence: a shorter list agrees", "    return None if len(a) == len(b) else min(len(a), len(b))", "    return None"),
    ("sweep: all_from from the first all-true row", '"all_from": tail("all")', '"all_from": ws[cls.index("all")] if "all" in cls else None'),
    ("sweep: mixed taken as all-true", 'cls = [("all" if all(r["nak"]) else "none" if not any(r["nak"]) else "mixed") for r in rows]\n    ws = [r["w"] for r in rows]\n    pure',
     'cls = [("all" if any(r["nak"]) else "none" if not any(r["nak"]) else "mixed") for r in rows]\n    ws = [r["w"] for r in rows]\n    pure'),
]


def run(d):
    env = dict(os.environ, U4_IMPL=str(d), PYTHONDONTWRITEBYTECODE="1")
    p = subprocess.run([sys.executable, "-B", str(TEST)], capture_output=True, text=True, env=env)
    return p.returncode, (p.stderr.strip().splitlines() or ["?"])[-1]


def main():
    src = SRC.read_text()
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="u4mut-"))
    try:
        (tmp / "u4.py").write_text(src)
        rc, last = run(tmp)
        print(f"m0 baseline: {last} -> {'OK' if rc == 0 else 'BAD'}")
        if rc != 0:
            sys.exit(1)
        killed = 0
        for name, old, new in MUTANTS:
            if src.count(old) != 1:
                print(f"{name}: EDIT DID NOT APPLY ({src.count(old)} matches) -> NOT KILLED")
                continue
            (tmp / "u4.py").write_text(src.replace(old, new))
            rc, last = run(tmp)
            killed += rc != 0
            print(f"{name}: {'KILLED' if rc != 0 else 'NOT KILLED'} ({last})")
        (tmp / "u4.py").write_text(src)
        rc, last = run(tmp)
        print(f"m0 baseline (last): {last} -> {'OK' if rc == 0 else 'BAD'}")
        print(f"RESULT: {killed} of {len(MUTANTS)} mutants killed")
        sys.exit(0 if killed == len(MUTANTS) and rc == 0 else 1)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()

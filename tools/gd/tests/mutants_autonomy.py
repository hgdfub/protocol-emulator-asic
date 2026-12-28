"""Mutant run for tools/gd/autonomy.py (W9-GD item 3): each mutant is a copy of autonomy.py with one rule broken,
placed at WORK/mNN/tools/gd/autonomy.py next to a symlink WORK/mNN/test -> the repo's test/ (for vcd1), and the
author suite test_autonomy.py is run against it (GD_AUTONOMY). m00 (unchanged) must PASS, every other mutant FAIL.
Usage: python3 -I mutants_autonomy.py WORK_DIR   (exit 0 iff the control passes and every mutant is killed)
"""
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[2]
SRC = (HERE.parent / "autonomy.py").read_text(encoding="utf-8")

MUTANTS = [
    ("m00 control (unchanged)", None, None),
    ("m01 A3 allows E == R", "if not e[0] < r[0]:", "if not e[0] <= r[0]:"),
    ("m02 A4 allows H == R", "if h and not h[0] > r[0]:", "if h and not h[0] >= r[0]:"),
    ("m03 A4 never checked", "if h and not h[0] > r[0]:", "if False:"),
    ("m04 A5 strict (L = k fails)", "if e[0] < r[0] and lat > k:", "if e[0] < r[0] and lat >= k:"),
    ("m05 k_auto 9", "K_AUTO = Fraction(8)", "K_AUTO = Fraction(9)"),
    ("m06 x_link 31 %", "X_LINK = Fraction(3, 10)", "X_LINK = Fraction(31, 100)"),
    ("m07 idle gaps not capped", "length = sum(min(t1 - t0, cap) for", "length = sum((t1 - t0) for"),
    ("m08 frames outside the window counted", "if s <= w1 and e > w0:", "if True:"),
    ("m09 uio drive ignores oe", "lambda e, o: Z if e == 0 else (X if e == X else o)", "lambda e, o: o"),
    ("m10 span end ignored", "        if t >= span_end:\n            return None\n", ""),
    ("m11 pin-log X read as 0", "v = None  # X/Z", "v = 0  # X/Z"),
    ("m12 G not charged per frame", "cost += (8 * d_spi * nbytes + g_cycles) * period",
     "cost += (8 * d_spi * nbytes) * period"),
    ("m13 partial-byte frames accepted", "            if n_rise % 8:\n                bad.append((s, n_rise))\n", ""),
    ("m14 MISO allowed as an output", 'OUT_NAMES = tuple(f"uo_out_{k}" for k in range(7))',
     'OUT_NAMES = tuple(f"uo_out_{k}" for k in range(8))'),
    ("m15 one-change window accepted", "    if len(times) < 2:\n        return None\n",
     "    if len(times) < 1:\n        return None\n"),
    # r2 rules (DRAFT §3 revision after the independent bad cases)
    ("m16 frames counted only if they start in W (r1 rule)", "if s <= w1 and e > w0:", "if w0 <= s <= w1:"),
    ("m17 undeclared inputs not checked (J)", "        if j and not j[0] > r[0]:", "        if False:"),
    ("m18 J allows J == R", "        if j and not j[0] > r[0]:", "        if j and not j[0] >= r[0]:"),
    ("m19 uio_in compared even while the chip drives it",
     "lambda e, v: v if e == 0 else (X if e == X else DRIVEN)", "lambda e, v: v"),
    ("m20 rst_n not read from pin logs", '    sigs["rst_n"] = Sig(', '    sigs["rst_n_unused"] = Sig('),
    ("m21 clock period not checked", "    if period != clock:", "    if False:"),
    # r3
    ("m22 uio_in compared while one run drives the pad", "(n, *mask_driven(sa[n], sb[n]))", "(n, sa[n], sb[n])"),
    ("m23 driven stretches masked only when both runs drive", "same if DRIVEN in (u, v) else",
     "same if u == v == DRIVEN else"),
    # r4 (Q10, main's draft choice 2026-12-17): window after the reset release, bench convention as A7
    ("m24 window opens at the first change (r3 rule)", "if t > after})", "if True})"),
    ("m25 a change at T_rel opens the window", "if t > after})", "if t >= after})"),
    ("m26 late declared changes not checked", "if t_rel < t < rec.start]", "if False]"),
    ("m27 a change at the start mark is late", "if t_rel < t < rec.start]", "if t_rel < t <= rec.start]"),
    ("m28 a change at T_rel is late", "if t_rel < t < rec.start]", "if t_rel <= t < rec.start]"),
    ("m29 missing start mark accepted", "    if rec.start is None:\n        return t_rel, [",
     "    if rec.start is None:\n        return t_rel, []\n        return t_rel, ["),
    ("m30 start mark before the release accepted", "    if rec.start < t_rel:", "    if False:"),
    ("m31 missing rst_n read as always 1", 'rst = rec.sigs.get("rst_n")', 'rst = rec.sigs.get("rst_n") or Sig([(0, 1)])'),
    ("m32 rst_n at the end not checked", "    if rst.ch[-1][1] != 1:", "    if False:"),
    ("m33 the first release counts, not the last", "t_rel = rst.ch[-1][0]",
     "t_rel = next((t for t, v in rst.ch if v == 1), rst.ch[-1][0])"),
    ("m34 only 0 -> 1 is a release (X -> 1 is not)", "t_rel = rst.ch[-1][0]",
     "t_rel = rst.ch[-1][0] if len(rst.ch) < 2 or rst.ch[-2][1] == 0 else Fraction(0)"),
    ("m35 a second start line accepted", "                    if n_start is not None:\n", "                    if False:\n"),
    ("m36 bench_start format not checked", "        if ch[0][1] != 0 or len(ch) > 2:", "        if False:"),
    ("m37 harness failures not reported", "        fails += harness\n", ""),
    ("m38 pin-log start line ignored", "None if n_start is None else n_start * period", "None"),
    ("m39 U computed from time 0 when there is no T_rel", "        if t_rel is None:\n            continue\n",
     "        if t_rel is None:\n            t_rel = Fraction(0)\n"),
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
        root = work / tag
        (root / "tools" / "gd").mkdir(parents=True, exist_ok=False)
        (root / "test").symlink_to(REPO / "test")
        target = root / "tools" / "gd" / "autonomy.py"
        target.write_text(text, encoding="utf-8")
        env = dict(os.environ, GD_AUTONOMY=str(target), PYTHONDONTWRITEBYTECODE="1")
        p = subprocess.run([sys.executable, "-I", "-m", "unittest", "discover", "-s", str(HERE), "-p",
                            "test_autonomy.py"], capture_output=True, text=True, env=env, timeout=900)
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

#!/usr/bin/env python3
"""One-point mutants of test/wp8c/phase.py (W3 WP8c). Each mutant is a copy of phase.py with one text replacement
(the old text must occur exactly once); test_phase.py runs against it (PHASE_IMPL = the copy's directory,
WP8C_REPO = this repository) and must FAIL (exit 1). The unmutated copy runs first as the control and must PASS.

usage: python3 test/wp8c/mutants.py [--image WORK]   (--image: test_phase.py with its image tests, in WORK/<id>)
Prints one KILLED/SURVIVED line per mutant (with the first failing check) and a SUMMARY line; exit 1 if the control
fails, a replacement is not found exactly once, or a mutant survives.
"""
import os
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent.parent

MUTANTS = [
    ("m01-time0-moved", "        if t == 0:\n            out.append((t, name, lv))",
     "        if t < 0:\n            out.append((t, name, lv))", "shift_events moves the level before the run"),
    ("m02-edge-convention", "    return (o - phi) // period", "    return (o - phi + 1) // period",
     "predicted shift with 'an event exactly at a sampling instant is taken by it'"),
    ("m03-reset-artefact", "def v_changes(vs, bit, first=3):", "def v_changes(vs, bit, first=2):",
     "the V change at cycle 2 (level before the run) counted as an edge"),
    ("m04-pad-mask-22", "PAD_MASK = (1 << 23) - 1", "PAD_MASK = (1 << 22) - 1", "uio_oe[7] not a pad output"),
    ("m05-pad-mask-inverted", "            if (qa ^ qb) & PAD_MASK:", "            if (qa ^ qb) & ~PAD_MASK:",
     "pad-output count takes the PC bits"),
    ("m06-shift-sign", "        shifts = [b - a for (a, _), (b, _) in zip(ec, el)]",
     "        shifts = [a - b for (a, _), (b, _) in zip(ec, el)]", "edge shift sign flipped"),
    ("m07-la-direction", "            s = o - f\n", "            s = o + f\n",
     "the analyzer's run moved by +phi instead of -phi"),
    ("m08-trace-m-for-v", "            rows.append((int(v, 16), int(q, 16)))", "            rows.append((int(_m, 16), int(q, 16)))",
     "read_trace takes M instead of V"),
    ("m09-replay-count", '"mismatches": int(m.group(2)) if m else None', '"mismatches": int(m.group(1)) if m else None',
     "parse_replay takes the cycle count as the mismatch count"),
    ("m10-no-vcycle-check", '    if cell["v_cycles"] != moved:', '    if False and cell["v_cycles"] != moved:',
     "cell_problems does not check V cycles = moved edges"),
    ("m11-bit-time", "BIT_NS = 1000 ", "BIT_NS = 980 ", "uart bit time off the clock grid"),
    ("m12-cycle0", "        if va != vb:", "        if c > 0 and va != vb:", "a V difference in cycle 0 not counted"),
    ("m13-jumps-first-row", "rows[i][1] != rows[i - 1][1]", "rows[i][1] != rows[0][1]",
     "jumps compares with the first row"),
    ("m14-two-pops", "pops = [c0 + k * POP_GAP for k in range(len(UART_CHARS))]",
     "pops = [c0 + k * POP_GAP for k in range(len(UART_CHARS) - 1)]", "one POP missing: a received word not read"),
    ("m15-slice-replays-chip-tape", '                rp = replay(b["tape"], registry, a["trace"], rlog)',
     '                rp = replay(a["tape"], registry, a["trace"], rlog)',
     "the slice replay replays the chip's tape instead of the analyzer's"),
]


def run(impl_dir, work):
    env = dict(os.environ, PHASE_IMPL=str(impl_dir), WP8C_REPO=str(REPO), PYTHONDONTWRITEBYTECODE="1")
    cmd = [sys.executable, str(HERE / "test_phase.py")] + (["--image", str(work)] if work else [])
    return subprocess.run(cmd, capture_output=True, text=True, env=env)


def main(argv):
    image = argv[argv.index("--image") + 1] if "--image" in argv else None
    src = (HERE / "phase.py").read_text()
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="wp8c_mut_"))
    ok = True
    ctrl = tmp / "control"
    ctrl.mkdir()
    (ctrl / "phase.py").write_text(src)
    r = run(ctrl, pathlib.Path(image) / "control" if image else None)
    last = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr.strip()[-300:]
    print(f"control (unmutated copy): exit {r.returncode}: {last}")
    ctrl_ok = r.returncode == 0
    if not ctrl_ok:
        ok = False
    killed = 0
    for mid, old, new, what in MUTANTS:
        n = src.count(old)
        if n != 1:
            print(f"BAD {mid}: the replaced text occurs {n} times")
            ok = False
            continue
        d = tmp / mid
        d.mkdir()
        (d / "phase.py").write_text(src.replace(old, new))
        r = run(d, pathlib.Path(image) / mid if image else None)
        first = next((l for l in r.stdout.splitlines() if l.startswith("FAIL")), r.stderr.strip()[-200:] or "-")
        if r.returncode != 0:
            killed += 1
            print(f"KILLED {mid} ({what}): {first[:230]}")
        else:
            ok = False
            print(f"SURVIVED {mid} ({what})")
    print(f"SUMMARY mutants {killed} of {len(MUTANTS)} killed; control {'PASS' if ctrl_ok else 'FAIL'}; "
          f"{'OK' if ok else 'NOT OK'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

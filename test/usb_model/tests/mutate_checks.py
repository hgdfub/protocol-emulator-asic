#!/usr/bin/env python3
"""Mutants of test/usb_model/checks.py: each one textual change; the tests (test_checks.py) must go red on every
mutant. Copies checks.py and the tests to a temporary directory, never edits the originals.
Run: PYTHONDONTWRITEBYTECODE=1 python3 test/usb_model/tests/mutate_checks.py   (exit 0 iff every mutant is killed)
"""
import pathlib
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve()
SRC = HERE.parents[1] / "checks.py"
JUDGES = HERE.parents[3] / "test" / "judges"

MUTANTS = [
    ("window 18 -> 16 bits", "t_to = t_from + bits * bit_ns", "t_to = t_from + (bits - 2) * bit_ns"),
    ("drive at the window start not checked", "if wave.value_at(line, t_from):", "if False:"),
    ("only D+ __oe looked at", 'for line in ("usb_dp__oe", "usb_dm__oe"):', 'for line in ("usb_dp__oe",):'),
    ("NONE replies ignored", 'out += [f"{tag}: device sent {_describe(d)}" for d in replies]', "pass"),
    ("further replies ignored", 'out += [f"{tag}: a further device packet {_describe(d)} after the reply" for d in replies[1:]]', "pass"),
    ("payload not compared", 'elif exp.startswith("DATA") and list(', 'elif False and list('),
    ("validity not checked", 'elif not first.get("valid", False):', "elif False:"),
    ("PID name not compared", 'if first["name"] != exp:', "if False:"),
    ("missing reply accepted", 'out.append(f"{tag}: no reply")', "pass"),
    ("packets before the first host packet accepted", 'out.append(f"device packet {_describe(d)} before the first host packet")', "pass"),
    # added after the channel-2 batch-2 calibration (main session)
    ("reply after the 18-bit limit accepted", 'if bit_ns is not None and first["t0"] >= h["eop_end"] + bits * bit_ns:', "if False:"),
    ("18-bit limit off by 2 bits", 'first["t0"] >= h["eop_end"] + bits * bit_ns:', 'first["t0"] >= h["eop_end"] + (bits + 2) * bit_ns:'),
    ("linedec: stuff bit before the EOP not required", "    if ones == 6:   # six 1s right before the EOP", "    if False:   # six 1s right before the EOP", "linedec.py"),
]


def main():
    srcs = {f: (HERE.parents[1] / f).read_text() for f in ("checks.py", "linedec.py")}
    killed = 0
    for m in MUTANTS:
        name, old, new = m[:3]
        target = m[3] if len(m) > 3 else "checks.py"
        text = srcs[target]
        if text.count(old) != 1:
            print(f"MUTANT-ERROR {name}: pattern found {text.count(old)} times")
            return 2
        with tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d)
            (d / "test" / "usb_model" / "tests").mkdir(parents=True)
            shutil.copytree(JUDGES, d / "test" / "judges")
            for f, t in srcs.items():
                (d / "test" / "usb_model" / f).write_text(text.replace(old, new) if f == target else t)
            shutil.copy(HERE.parent / "test_checks.py", d / "test" / "usb_model" / "tests" / "test_checks.py")
            r = subprocess.run([sys.executable, str(d / "test" / "usb_model" / "tests" / "test_checks.py")],
                               capture_output=True, text=True)
        summary = [l for l in r.stderr.splitlines() if l.startswith(("FAILED", "OK"))]
        verdict = "KILLED" if r.returncode != 0 else "SURVIVED"
        killed += r.returncode != 0
        print(f"{verdict:8} {name}: rc={r.returncode} {' '.join(summary)}")
    print(f"mutants: {killed}/{len(MUTANTS)} killed")
    return 0 if killed == len(MUTANTS) else 1


if __name__ == "__main__":
    sys.exit(main())

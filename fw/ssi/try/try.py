#!/usr/bin/env python3
"""Compare a changed SSI program with the original on the reference model, bit by bit.

usage: python3 fw/ssi/try/try.py CHANGED.s [--clocks N] [--build _build/default]
       (in the HDL image, at the root of a writable copy of the repository, after
        dune build tools/modelrun/modelrun_cli.exe tools/asm/pasm.exe)

Both programs are assembled and run with the same host operations and the same master clock (500 kHz, chip at 40 MHz). Two
positions are queued, 5A3C96 and EDCBA9; the master makes four reads of N clocks (26 unless given); a third position,
123456, is queued between reads 3 and 4. For each read the tool prints DATA as the master samples it, at every falling
clock edge: the idle level, the 24 position bits, then whatever the program sends after them. "^" marks each difference.

exit 0: the two programs differ in at least one sample; 1: no difference; 2: an error (assembler, model, arguments).
The script format of the model is in tools/modelrun/README.txt, the host configuration in the header of ssi_encoder.s."""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(ROOT, "test", "judges"))
import vcd1  # noqa: E402

CYCLE, CLOCK = 25, 2000                                    # ns: the chip's cycle, the master's clock period
QUEUED, LATER = (0x5A3C96, 0xEDCBA9), 0x123456             # positions before START, and between reads 3 and 4


def die(msg):
    print("TRY ERROR " + msg, file=sys.stderr)
    sys.exit(2)


def run(cmd):
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
    if r.returncode:
        die("%s ended with %d\n%s" % (os.path.basename(cmd[0]), r.returncode, r.stdout))
    return r.stdout


def push(cycle, p):
    """A 24-bit position is two transmit FIFO words: p[23:12], then p[11:0]."""
    return ["op %d push 0 0x%X" % (cycle, p >> 12), "op %d push 0 0x%X" % (cycle + 1, p & 0xFFF)]


def samples(src, clocks, build, work):
    """The DATA samples of the four reads, and the program's length in words."""
    base = os.path.join(work, "prog")
    shutil.copyfile(src, base + ".s")
    run([os.path.join(build, "tools/asm/pasm.exe"), "--tw", "8", "--prog-depth", "256", base + ".s"])
    words = len(open(base + ".hex").read().split())
    c = 256                                                # host operations are allowed from cycle 256, one per cycle
    s = ["period %d" % CYCLE, "load %d 0 %s.hex" % (c, base)]
    c += words
    for line in open(base + ".cfg"):
        f = line.split()
        if not f:
            continue
        if f[0] != "config":
            die("a record this tool does not load: " + line.strip())
        s.append("op %d wcfg 0 %s %s" % (c, f[2], f[3]))
        c += 1
    s.append("op %d wcfg 3 0x01 0x0040" % c)               # the crossbar: uo_out[4] <- core 0, pin vp1 (DATA)
    c += 1
    for p in QUEUED:
        s += push(c, p)
        c += 2
    s += ["op %d start 0" % c, "pad 0 ui_in_0 1"]
    fall, reads = (c + 1000) * CYCLE, []
    for r in range(4):
        reads.append([fall + k * CLOCK for k in range(clocks)])
        for t in reads[-1]:
            s += ["pad %d ui_in_0 0" % t, "pad %d ui_in_0 1" % (t + CLOCK // 2)]
        if r == 2:
            s += push((reads[-1][-1] + 30000) // CYCLE, LATER)
        fall = reads[-1][-1] + CLOCK // 2 + 40000          # the pause between two reads: 40 us
    s.append("run %d" % (fall // CYCLE))
    script, vcd = os.path.join(work, "script.txt"), os.path.join(work, "out.vcd")
    with open(script, "w") as f:
        f.write("\n".join(s) + "\n")
    notes = run([os.path.join(build, "tools/modelrun/modelrun_cli.exe"), script, vcd])
    notes = [x for x in notes.splitlines() if x.strip() and " cycles at " not in x]      # its one line of statistics is left out
    if notes:
        print("notes of the model on %s:\n%s" % (os.path.basename(src), "\n".join(notes)))
    w = vcd1.parse_file(vcd)
    return ["".join(str(w.value_at("uo_out_4", t)) for t in falls) for falls in reads], words


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("changed")
    a.add_argument("--clocks", type=int, default=26)
    a.add_argument("--build", default=os.path.join(ROOT, "_build/default"))
    a = a.parse_args()
    if a.clocks < 2 or a.clocks > 64:
        die("--clocks must be 2 to 64")
    got = []
    for src in (os.path.join(ROOT, "fw/ssi/ssi_encoder.s"), a.changed):
        if not os.path.isfile(src):
            die("no such file: " + src)
        with tempfile.TemporaryDirectory() as work:
            got.append(samples(src, a.clocks, a.build, work))
    (old, n0), (new, n1) = got
    print("original: ssi_encoder.s, %d words; changed: %s, %d words" % (n0, os.path.basename(a.changed), n1))
    total = 0
    for i, (x, y) in enumerate(zip(old, new)):
        mark = "".join(" " if p == q else "^" for p, q in zip(x, y))
        total += mark.count("^")
        print("read %d  original  %s\n        changed   %s" % (i + 1, x, y))
        if "^" in mark:
            print(" " * 18 + mark.rstrip())
    print("TRY SUMMARY reads=4 clocks=%d different_samples=%d" % (a.clocks, total))
    sys.exit(0 if total else 1)


main()

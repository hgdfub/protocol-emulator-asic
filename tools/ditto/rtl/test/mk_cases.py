#!/usr/bin/env python3
"""Inputs of the ditto_rtl tests (tools/ditto/rtl/test/run_tests.sh; author's minimum examples, not calibration
evidence, tape §1.4) made from one good STREAM tape of the RTL recorder and its pad reference:

  mk_cases.py TAPE REFPADS FRAMES OUTDIR MID      (MID: a cycle inside the tape, e.g. half the replayed cycles)

OUTDIR/ gets: trunc.words (forced CHECKPOINT and TAPE_END removed: no RECCLOSE), ovf.words (the closing
"forced CHECKPOINT, TAPE_END reason 00 interval I" replaced by "OVERFLOW interval I, the same forced CHECKPOINT,
TAPE_END reason 01 interval 0": a legal OVERFLOW tape whose MISRs all match, tape §5.7, C6), id.words (RESET design ID
0x12345678), two.words (the tape twice), pads-flip.txt (uio_out[3] of the reference inverted in cycle MID),
pads-short.txt (the reference cut to MID cycles), pads-bad.txt (an unreadable line), registry-dev.txt (the
placeholder ID 0x00000000 of the dev tapes), registry-dup.txt (that ID twice), registry-id.txt (0x12345678), and
cases.env (CFG0 of the recording's RECCFG frame, FLIPCYC, MID). Prints "MKCASES ok ..." or "MKCASES FAIL ..."."""
import json
import os
import sys


def words(path):
    out = []
    for line in open(path):
        line = line.split("#")[0].strip()
        if line:
            out.append(int(line, 16))
    return out


def wwords(path, ws):
    with open(path, "w") as f:
        for x in ws:
            f.write(f"{x:04X}\n")


def read_ref(path):
    hdr, ch, n = None, [], None
    for line in open(path):
        t = line.split()
        if not t:
            continue
        if t[0] == "refpads":
            hdr = line.rstrip("\n")
        elif t[0] == "end":
            n = int(t[1])
        else:
            ch.append((int(t[0]), int(t[1], 16)))
    return hdr, ch, n


def write_ref(path, hdr, ch, n):
    with open(path, "w") as f:
        f.write(hdr + "\n")
        for c, v in ch:
            f.write(f"{c} {v:06X}\n")
        f.write(f"end {n}\n")


def main(argv):
    if len(argv) != 5:
        print(__doc__)
        return 2
    tape, ref, frames, out, mid = argv
    mid = int(mid)
    os.makedirs(out, exist_ok=True)
    w = words(tape)
    if w[0] != 0xE001 or w[-2] != 0xF000:
        print(f"MKCASES FAIL {tape}: not a RESET ... TAPE_END(RECCLOSE) tape (word 0 0x{w[0]:04X}, "
              f"TAPE_END word 0x{w[-2]:04X})")
        return 1
    cp, interval = w[-5:-2], w[-1]
    wwords(os.path.join(out, "trunc.words"), w[:-5])
    wwords(os.path.join(out, "ovf.words"), w[:-5] + [0xEC00, interval] + cp + [0xF001, 0x0000])
    wwords(os.path.join(out, "id.words"), [w[0], 0x1234, 0x5678] + w[3:])
    wwords(os.path.join(out, "two.words"), w + w)
    hdr, ch, n = read_ref(ref)
    if not 0 < mid < n - 1:
        print(f"MKCASES FAIL: MID {mid} outside the reference (1..{n - 2})")
        return 1
    # the value in force at mid, uio_out[3] (Q bit 10) inverted for that one cycle
    v = [x for c, x in ch if c <= mid][-1]
    ch2 = [(c, x) for c, x in ch if c < mid] + [(mid, v ^ (1 << 10))]
    nxt = [(c, x) for c, x in ch if c > mid]
    if not nxt or nxt[0][0] != mid + 1:
        ch2.append((mid + 1, v))
    ch2 += nxt
    write_ref(os.path.join(out, "pads-flip.txt"), hdr, ch2, n)
    write_ref(os.path.join(out, "pads-short.txt"), hdr, [(c, x) for c, x in ch if c < mid], mid)
    with open(os.path.join(out, "pads-bad.txt"), "w") as f:
        f.write(hdr + "\n0 000000\nnot a line\nend 10\n")
    with open(os.path.join(out, "registry-dev.txt"), "w") as f:
        f.write("# dev registry of the ditto_rtl tests: the placeholder ID of the W6-C5 records (never in "
                "docs/plans/w6-c2/registry.txt)\n0x00000000 dev-only\n")
    with open(os.path.join(out, "registry-dup.txt"), "w") as f:
        f.write("0x00000000 a\n0x00000000 b\n")
    with open(os.path.join(out, "registry-id.txt"), "w") as f:
        f.write("0x12345678 test\n")
    fr = json.load(open(frames))
    rc = [x for x in fr if x["name"] == "RECCFG"]
    if len(rc) != 1:
        print(f"MKCASES FAIL {frames}: {len(rc)} RECCFG frames")
        return 1
    cfg0 = (rc[0]["mosi"][1] << 8) | rc[0]["mosi"][2]
    with open(os.path.join(out, "cases.env"), "w") as f:
        f.write(f"CFG0=0x{cfg0:04X}\nMID={mid}\nFLIPCYC={mid}\nNREF={n}\n")
    print(f"MKCASES ok {out}: tape {len(w)} words, reference {n} cycles, cfg0 0x{cfg0:04X}, mid {mid}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

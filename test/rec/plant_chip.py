#!/usr/bin/env python3
"""Planted chip copies for the W6-C5 red cases (docs/plans/w6-c5/README.md §8). Each plant is located structurally in
the generated tt/src/protoemu_chip.v (signal names of hw/README.md §22) and must match exactly once, else exit 2.

  plant_chip.py CHIP_V OUT_V PLANT
    frame   the trace port's FRAME leg stuck at 0: the wire 'trc_busy & (trc_left == last)' that the seven uo_out
            FRAME legs select becomes 1'b0 (tape §10.2 L1279: FRAME = 1 in beat 0)
    misr    the MISR register's update XORed with 1 (tape §6.3): a canonical tape with wrong checkpoint values,
            the silent wrong tape only a cross-check can see
    close4  RECCLOSE writes 4 closing words instead of 5 (tape §8.3: forced CHECKPOINT 3 + TAPE_END 2): the
            closing-count load value 3'b101 of the RECCLOSE branch becomes 3'b100 (one closing word dropped)"""
import re
import sys


def plant(src, which):
    lines = src.split("\n")
    consts = {}
    for ln in lines:
        m = re.match(r"\s*assign (_\d+) = (\d+'b[01]+);$", ln)
        if m:
            consts[m.group(1)] = m.group(2)
    hits = []
    if which == "frame":
        eqs = {}
        for ln in lines:
            m = re.match(r"\s*assign (_\d+) = u_trace\$trc_left == (_\d+);$", ln)
            if m:
                eqs[m.group(1)] = True
        for i, ln in enumerate(lines):
            m = re.match(r"(\s*)assign (_\d+) = u_trace\$trc_busy & (_\d+);$", ln)
            if m and m.group(3) in eqs:
                hits.append((i, f"{m.group(1)}assign {m.group(2)} = 1'b0;  // W6-C5 plant frame"))
    elif which == "misr":
        for i, ln in enumerate(lines):
            m = re.match(r"(\s*)u_recorder\$rec_misr <= (_\d+);$", ln)
            if m and m.group(2) not in consts:
                hits.append((i, f"{m.group(1)}u_recorder$rec_misr <= {m.group(2)} ^ 32'h00000001;  // W6-C5 plant misr"))
    elif which == "close4":
        feeds = set()
        for ln in lines:
            m = re.match(r"\s*assign _\d+ = _\d+ \? (_\d+) : u_recorder\$rec_close_left;$", ln)
            if m:
                feeds.add(m.group(1))
        for i, ln in enumerate(lines):
            m = re.match(r"(\s*)assign (_\d+) = (_\d+) \? (_\d+) : (_\d+);$", ln)
            if m and m.group(2) in feeds and consts.get(m.group(4)) == "3'b111" and consts.get(m.group(5)) == "3'b101":
                hits.append((i, f"{m.group(1)}assign {m.group(2)} = {m.group(3)} ? {m.group(4)} : 3'b100;  "
                                "// W6-C5 plant close4"))
    else:
        raise SystemExit(f"unknown plant {which}")
    if len(hits) != 1:
        print(f"plant_chip: {which}: {len(hits)} matches (exactly 1 needed)")
        sys.exit(2)
    i, new = hits[0]
    old = lines[i]
    lines[i] = new
    return "\n".join(lines), i + 1, old.strip(), new.strip()


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 2
    src = open(argv[0]).read()
    out, ln, old, new = plant(src, argv[2])
    open(argv[1], "w").write(out)
    print(f"plant_chip: {argv[2]}: line {ln}: '{old}' -> '{new}'")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

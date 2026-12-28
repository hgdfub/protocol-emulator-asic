#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""G-B negative control (d) (design v1 section 7 G-B calibration): copy a GDS and add ONE rectangle on a
layer that the Tiny Tapeout ihp-sg13cmos5l precheck forbids (default TopMetal1.drawing = 126/0,
tt-support-tools d66cf179 precheck/tech_data.py forbidden_layers; v1 3.10: TopMetal1 not used). The
precheck on the copy must then fail (its "Layer check"); nothing else in the layout changes.
Runs with the klayout Python module (pinned LibreLane image). The output is re-read and checked:
same single top cell, exactly one shape on the layer, every other layer's shape count unchanged.
usage: add_forbidden_shape.py IN.gds OUT.gds [--layer 126/0] [--size-um 5]
exit 0 = written and verified; 1 = refused (layer already used, not exactly one top cell) or
verification failed; 2 = usage."""
import argparse
import os
import sys

import klayout.db as db


def shape_counts(ly, top):
    out = {}
    for li in ly.layer_indexes():
        info = ly.get_info(li)
        out[(info.layer, info.datatype)] = sum(1 for _ in top.begin_shapes_rec(li))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("inp")
    ap.add_argument("out")
    ap.add_argument("--layer", default="126/0")
    ap.add_argument("--size-um", type=float, default=5.0)
    a = ap.parse_args(argv)
    try:
        layer, dtype = (int(x) for x in a.layer.split("/"))
    except ValueError:
        ap.error("--layer must be L/D")
    ly = db.Layout()
    ly.read(a.inp)
    tops = ly.top_cells()
    if len(tops) != 1:
        print(f"REFUSED: {a.inp} has {len(tops)} top cells, need exactly 1")
        return 1
    top = tops[0]
    before = shape_counts(ly, top)
    if before.get((layer, dtype), 0):
        print(f"REFUSED: {a.inp} already has {before[(layer, dtype)]} shapes on {layer}/{dtype}")
        return 1
    bb = top.bbox()
    half = int(round(a.size_um / ly.dbu / 2))
    c = bb.center()
    box = db.Box(c.x - half, c.y - half, c.x + half, c.y + half)
    if not (bb.contains(box.p1) and bb.contains(box.p2)):
        print(f"REFUSED: a {a.size_um} um square does not fit in the top cell bbox {bb}")
        return 1
    top.shapes(ly.layer(layer, dtype)).insert(box)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    ly.write(a.out)
    # verify the written file
    chk = db.Layout()
    chk.read(a.out)
    ctops = chk.top_cells()
    after = shape_counts(chk, ctops[0]) if len(ctops) == 1 else {}
    problems = []
    if [t.name for t in ctops] != [top.name]:
        problems.append(f"top cells {[t.name for t in ctops]} != [{top.name}]")
    if after.get((layer, dtype)) != 1:
        problems.append(f"{after.get((layer, dtype))} shapes on {layer}/{dtype}, expected 1")
    rest = {k: v for k, v in after.items() if k != (layer, dtype)}
    if rest != before:
        problems.append("shape counts on other layers changed")
    if problems:
        print("VERIFY FAILED: " + "; ".join(problems))
        return 1
    print(f"ADDED {layer}/{dtype} box {box.to_dtype(ly.dbu)} um in top cell {top.name}; {a.out}; "
          f"other layers unchanged ({len(rest)} layers)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

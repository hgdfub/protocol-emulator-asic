# SPDX-License-Identifier: Apache-2.0
"""Tests for tools/gates/add_forbidden_shape.py (G-B negative control (d): a GDS with a TopMetal1 shape).
Needs the klayout Python module: run inside the pinned LibreLane image, e.g.
  docker run --rm -v $PWD:/r -w /r ghcr.io/librelane/librelane:3.1.0.dev3 python3 -m unittest tools/gates/tests/test_add_forbidden_shape.py
The input GDS files are built here with klayout (two layers, a top cell and one child cell)."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import klayout.db as db

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(os.path.dirname(HERE), "add_forbidden_shape.py")


def make_gds(path, extra_layer=None, two_tops=False):
    ly = db.Layout()
    ly.dbu = 0.001
    top = ly.create_cell("tt_um_x")
    child = ly.create_cell("leaf")
    m1 = ly.layer(8, 0)
    m4 = ly.layer(50, 0)
    child.shapes(m1).insert(db.Box(0, 0, 1000, 1000))
    top.insert(db.CellInstArray(child.cell_index(), db.Trans(db.Point(5000, 5000))))
    top.shapes(m4).insert(db.Box(0, 0, 100000, 50000))
    top.shapes(m1).insert(db.Box(200, 200, 700, 700))
    if extra_layer:
        top.shapes(ly.layer(*extra_layer)).insert(db.Box(0, 0, 10, 10))
    if two_tops:
        ly.create_cell("other_top").shapes(m1).insert(db.Box(0, 0, 100000, 50000))   # large enough for the shape
    ly.write(path)


def counts(path):
    ly = db.Layout()
    ly.read(path)
    tops = ly.top_cells()
    out = {}
    for li in ly.layer_indexes():
        info = ly.get_info(li)
        n = sum(1 for _ in tops[0].begin_shapes_rec(li)) if len(tops) == 1 else -1
        out[(info.layer, info.datatype)] = n
    return [c.name for c in tops], out


class AddShape(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="afs_")
        self.inp = os.path.join(self.tmp, "in.gds")
        self.out = os.path.join(self.tmp, "out", "tt_um_x.gds")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def run_tool(self, *extra):
        return subprocess.run([sys.executable, TOOL, self.inp, self.out, *extra], capture_output=True, text=True)

    def test_adds_exactly_one_topmetal1_shape_and_nothing_else(self):
        make_gds(self.inp)
        r = self.run_tool()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        tops_in, c_in = counts(self.inp)
        tops_out, c_out = counts(self.out)
        self.assertEqual(tops_out, tops_in)
        self.assertEqual(c_out.get((126, 0)), 1)
        self.assertNotIn((126, 0), c_in)
        del c_out[(126, 0)]
        self.assertEqual(c_out, c_in)
        self.assertIn("ADDED 126/0", r.stdout)

    def test_shape_lies_inside_the_top_cell_bbox(self):
        make_gds(self.inp)
        self.assertEqual(self.run_tool().returncode, 0)
        ly = db.Layout()
        ly.read(self.out)
        top = ly.top_cells()[0]
        li = ly.find_layer(126, 0)
        boxes = [s.bbox() for s in top.shapes(li).each()]
        self.assertEqual(len(boxes), 1)
        bb = db.Layout()
        bb.read(self.inp)
        self.assertTrue(bb.top_cells()[0].bbox().contains(boxes[0].p1) and bb.top_cells()[0].bbox().contains(boxes[0].p2))

    def test_refuses_when_the_layer_is_already_used(self):
        make_gds(self.inp, extra_layer=(126, 0))
        r = self.run_tool()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertFalse(os.path.exists(self.out))

    def test_refuses_two_top_cells(self):
        make_gds(self.inp, two_tops=True)
        r = self.run_tool()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertFalse(os.path.exists(self.out))   # added after mutation run 1: refused before writing

    def test_other_layer_by_option(self):
        make_gds(self.inp)
        r = self.run_tool("--layer", "134/0")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(counts(self.out)[1].get((134, 0)), 1)


if __name__ == "__main__":
    unittest.main()

# SPDX-License-Identifier: Apache-2.0
"""Tests for tools/synth/check_reset_tree.py, the product reset-tree check (W4-K step K2, 2026-11-21; contract:
tools/synth/check_reset_tree.md). Ported from the spike's probe/hardcaml-spike/tools/tests/test_check_reset_tree.py
(review M4, v1 3.9 / 3.5 T6), whose cases are kept unchanged: on a synthesised gate netlist (yosys write_json), every
flip-flop other than the two synchroniser stages must have its asynchronous clear driven by the synchroniser output
(rst_sync, buffers allowed); the two stages must be cleared by the rst_n port only, the first taking a constant 1, the
second the first's Q; rst_n must reach nothing else. New for the product (class TestProduct): R5 (not vacuous;
--expect-flops) and the default top tt_um_hgdfub_protoemu. Small hand-built netlists over a tiny liberty; the real
product netlists and their one-connection mutants are checked by docs/plans/w4-k/route-a-job.sh.
Run: python3 -m unittest discover -s tools/synth -p test_check_reset_tree.py
CHECK_RESET_TREE_IMPL=<path> points the tests at another implementation (TDD red run, mutants)."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
IMPL = os.environ.get("CHECK_RESET_TREE_IMPL", os.path.join(HERE, "check_reset_tree.py"))
spec = importlib.util.spec_from_file_location("check_reset_tree", IMPL)
crt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(crt)

# a tiny liberty in the IHP style (quoted and unquoted attribute values, a nested test_cell whose
# pins must not be taken as the cell's own, comments, line continuations)
LIB = r"""
/* tiny test library */
library (tiny) {
  time_unit : "1ns";
  cell (dff_r) {
    area : 50.0;
    pin (Q) { direction : "output"; function : "IQ"; }
    pin (CLK) { direction : "input"; clock : true; }
    pin (D) { direction : "input"; }
    pin (RESET_B) { direction : "input"; }
    ff (IQ,IQN) {
      clear : "!RESET_B";
      clocked_on : "CLK";
      next_state : "D";
    }
  }
  cell (sdff_r) {
    pin (Q) { direction : output; function : "IQ"; }
    pin (CLK) { direction : input; }
    pin (D) { direction : input; }
    pin (SCD) { direction : input; }
    pin (SCE) { direction : input; }
    pin (RESET_B) { direction : input; }
    ff (IQ,IQN) { clear : "!RESET_B"; clocked_on : "CLK"; next_state : "(SCE*SCD)+(!SCE*D)"; }
    test_cell () {
      pin (Q) { direction : output; function : "IQ"; }
      pin (TESTONLY) { direction : input; }
      ff (IQ,IQN) { clear : "!RESET_B"; clocked_on : "CLK"; next_state : "D"; }
    }
  }
  cell (dff_nr) {
    pin (Q) { direction : "output"; function : "IQ"; }
    pin (CLK) { direction : "input"; }
    pin (D) { direction : "input"; }
    ff (IQ,IQN) { clocked_on : "CLK"; next_state : "D"; }
  }
  cell (dff_rs) {
    pin (Q) { direction : "output"; function : "IQ"; }
    pin (CLK) { direction : "input"; }
    pin (D) { direction : "input"; }
    pin (RESET_B) { direction : "input"; }
    pin (SET_B) { direction : "input"; }
    ff (IQ,IQN) { clear : "!RESET_B"; preset : "!SET_B"; clocked_on : "CLK"; next_state : "D"; }
  }
  cell (lat_r) {
    pin (Q) { direction : "output"; function : "IQ"; }
    pin (GATE) { direction : "input"; }
    pin (D) { direction : "input"; }
    pin (RESET_B) { direction : "input"; }
    latch (IQ,IQN) { clear : "!RESET_B"; enable : "GATE"; data_in : "D"; }
  }
  cell (buf_1) {
    pin (X) { direction : "output"; function : "A"; timing () { related_pin : "A"; values ( \
      "0.1, 0.2", \
      "0.3, 0.4"); } }
    pin (A) { direction : "input"; }
  }
  cell (dly_1) {
    pin (X) { direction : "output"; function : "A"; }
    pin (A) { direction : "input"; }
  }
  cell (inv_1) {
    pin (Y) { direction : "output"; function : "!A"; }
    pin (A) { direction : "input"; }
  }
  cell (nand2_1) {
    pin (Y) { direction : "output"; function : "!(A&B)"; }
    pin (A) { direction : "input"; }
    pin (B) { direction : "input"; }
  }
  cell (tiehi) {
    pin (L_HI) { direction : "output"; function : "1"; }
  }
}
"""


# K3 (2026-11-22): a nested group without an argument list (role 丁's RT10 form), then another top-level cell
LIB_NOARGS = LIB.replace("""  cell (tiehi) {""", """  cell (scanbuf) {
    pin (A) { direction : input; }
    pin (X) { direction : output; function : "A"; }
    test_cell {
      ff (IQ, IQN) { next_state : "A"; clocked_on : "A"; clear : "A"; }
      pin (A) { direction : input; }
      pin (X) { direction : output; function : "IQ"; }
      pin (TESTONLY) { direction : input; }
    }
  }
  cell (dff_r2) {
    pin (Q) { direction : output; function : "IQ"; }
    pin (CLK) { direction : input; }
    pin (D) { direction : input; }
    pin (RESET_B) { direction : input; }
    ff (IQ,IQN) { clear : "!RESET_B"; clocked_on : "CLK"; next_state : "D"; }
  }
  cell (tiehi) {""")
assert LIB_NOARGS != LIB


class Net:
    """Builder for a yosys-write_json-shaped netlist (one top module 'top')."""

    def __init__(self):
        self.n = 1
        self.ports = {}
        self.cells = {}
        self.modules = {}

    def new(self):
        self.n += 1
        return self.n

    def port(self, name, direction):
        b = self.new()
        self.ports[name] = {"direction": direction, "bits": [b]}
        return b

    def cell(self, name, typ, **conns):
        self.cells[name] = {"type": typ, "connections": {k: [v] for k, v in conns.items()}}

    def json(self):
        mods = dict(self.modules)
        mods["top"] = {"attributes": {"top": "00000000000000000000000000000001"}, "ports": self.ports,
                       "cells": self.cells, "netnames": {}}
        return {"creator": "test", "modules": mods}


def good(buffered=False):
    """rst_n -> rs_meta (D = 1) -> rs_sync; two flops cleared by rs_sync (one through a buffer);
    the synchronised reset also feeds logic (the R+C synchronous clear), which is allowed."""
    n = Net()
    clk, rst, ui = n.port("clk", "input"), n.port("rst_n", "input"), n.port("ui", "input")
    out = n.port("out", "output")
    r = rst
    if buffered:
        r = n.new()
        n.cell("rbuf", "buf_1", A=rst, X=r)
    meta, sync, sb, clr, q1, q2 = (n.new() for _ in range(6))
    n.cell("rs_meta", "dff_r", CLK=clk, D="1", RESET_B=r, Q=meta)
    n.cell("rs_sync", "dff_r", CLK=clk, D=meta, RESET_B=r, Q=sync)
    n.cell("sbuf", "buf_1", A=sync, X=sb)
    n.cell("sclr", "nand2_1", A=sync, B=ui, Y=clr)
    n.cell("f1", "dff_r", CLK=clk, D=clr, RESET_B=sb, Q=q1)
    n.cell("f2", "sdff_r", CLK=clk, D=q1, SCD="0", SCE="0", RESET_B=sync, Q=q2)
    n.cell("ob", "buf_1", A=q2, X=out)
    n.modules["MACRO"] = {"attributes": {"blackbox": "00000000000000000000000000000001"},
                          "ports": {"CLK": {"direction": "input", "bits": [2]},
                                    "DIN": {"direction": "input", "bits": [3]},
                                    "DOUT": {"direction": "output", "bits": [4]}},
                          "cells": {}, "netnames": {}}
    dout = n.new()
    n.cell("sram", "MACRO", CLK=clk, DIN=q1, DOUT=dout)
    return n


def run(n, **kw):
    kw.setdefault("blackboxes", ("MACRO",))
    return crt.check(n.json(), crt.load_liberty(LIB), top="top", rst_port="rst_n", **kw)


class TestLiberty(unittest.TestCase):
    def test_parse(self):
        lib = crt.load_liberty(LIB)
        self.assertEqual(sorted(lib.cells), sorted(["dff_r", "sdff_r", "dff_nr", "dff_rs", "lat_r", "buf_1", "dly_1",
                                                    "inv_1", "nand2_1", "tiehi"]))
        ff = lib.cells["dff_r"]
        self.assertEqual(ff.seq, "ff")
        self.assertEqual(ff.clear, ("RESET_B", True))
        self.assertEqual(ff.pins["Q"], "output")
        self.assertEqual(lib.cells["dff_nr"].clear, None)
        self.assertEqual(lib.cells["lat_r"].seq, "latch")
        self.assertEqual(lib.cells["dff_rs"].preset, ("SET_B", True))
        self.assertTrue(lib.cells["buf_1"].is_buffer)
        self.assertTrue(lib.cells["dly_1"].is_buffer)
        self.assertFalse(lib.cells["inv_1"].is_buffer)
        self.assertEqual(lib.cells["tiehi"].const, "1")
        self.assertNotIn("TESTONLY", lib.cells["sdff_r"].pins)   # nested test_cell ignored
        self.assertEqual(lib.cells["buf_1"].pins, {"X": "output", "A": "input"})


class TestResetTree(unittest.TestCase):
    def assertRejected(self, n, *words, **kw):
        problems, _ = run(n, **kw)
        self.assertTrue(problems, "accepted")
        text = " ".join(problems)
        for w in words:
            self.assertIn(w, text, problems)

    def test_good(self):
        problems, report = run(good())
        self.assertEqual(problems, [])
        self.assertIn("rs_meta", " ".join(report))
        self.assertIn("rs_sync", " ".join(report))

    def test_good_with_buffered_rst_n(self):
        self.assertEqual(run(good(buffered=True))[0], [])

    def test_flop_reset_bypasses_synchroniser(self):   # the reviewer's #4 at netlist level
        n = good()
        n.cells["f1"]["connections"]["RESET_B"] = n.ports["rst_n"]["bits"]
        self.assertRejected(n, "f1", "bypass")

    def test_flop_reset_tied_constant(self):
        n = good()
        n.cells["f1"]["connections"]["RESET_B"] = ["1"]
        self.assertRejected(n, "f1", "constant")

    def test_flop_reset_from_tie_cell(self):
        n = good()
        t = n.new()
        n.cell("tie", "tiehi", L_HI=t)
        n.cells["f2"]["connections"]["RESET_B"] = [t]
        self.assertRejected(n, "f2", "constant")

    def test_flop_reset_through_inverter(self):
        n = good()
        y = n.new()
        n.cell("i1", "inv_1", A=n.cells["rs_sync"]["connections"]["Q"][0], Y=y)
        n.cells["f1"]["connections"]["RESET_B"] = [y]
        self.assertRejected(n, "f1", "inv_1")

    def test_flop_reset_from_other_flop(self):
        n = good()
        n.cells["f2"]["connections"]["RESET_B"] = n.cells["f1"]["connections"]["Q"]
        self.assertRejected(n, "f2", "f1")

    def test_flop_without_clear(self):
        n = good()
        q = n.new()
        n.cell("f3", "dff_nr", CLK=n.ports["clk"]["bits"][0], D="0", Q=q)
        self.assertRejected(n, "f3", "no asynchronous clear")

    def test_latch(self):
        n = good()
        q = n.new()
        n.cell("l1", "lat_r", GATE=n.ports["clk"]["bits"][0], D="0", RESET_B=n.cells["rs_sync"]["connections"]["Q"][0], Q=q)
        self.assertRejected(n, "l1", "latch")

    def test_one_stage_synchroniser(self):
        n = good()
        meta = n.cells["rs_meta"]["connections"]["Q"][0]
        del n.cells["rs_sync"]
        n.cells["sbuf"]["connections"]["A"] = [meta]
        n.cells["sclr"]["connections"]["A"] = [meta]
        n.cells["f2"]["connections"]["RESET_B"] = [meta]
        self.assertRejected(n, "synchroniser")

    def test_first_stage_input_not_constant(self):
        n = good()
        n.cells["rs_meta"]["connections"]["D"] = n.ports["ui"]["bits"]
        self.assertRejected(n, "first stage")

    def test_second_stage_not_from_first(self):
        n = good()
        n.cells["rs_sync"]["connections"]["D"] = ["1"]
        self.assertRejected(n, "second stage")

    def test_synchroniser_clocked_by_data(self):
        n = good()
        n.cells["rs_meta"]["connections"]["CLK"] = n.ports["ui"]["bits"]
        self.assertRejected(n, "rs_meta", "clocked")

    def test_rst_n_into_stage_d(self):
        n = good()
        n.cells["rs_sync"]["connections"]["D"] = n.ports["rst_n"]["bits"]
        self.assertRejected(n, "rs_sync.D")

    def test_rst_n_into_logic(self):
        n = good()
        y = n.new()
        n.cell("g", "nand2_1", A=n.ports["rst_n"]["bits"][0], B=n.ports["ui"]["bits"][0], Y=y)
        self.assertRejected(n, "rst_n", "g.A")

    def test_unmapped_yosys_cell(self):
        n = good()
        q = n.new()
        n.cell("$auto$ff", "$_DFF_P_", C=n.ports["clk"]["bits"][0], D="0", Q=q)
        self.assertRejected(n, "$_DFF_P_")

    def test_scopeinfo_annotation(self):
        # yosys flatten leaves $scopeinfo cells (hierarchy annotations, no connections): allowed;
        # a $scopeinfo with connections is not an annotation any more
        n = good()
        n.cells["u_fifo"] = {"type": "$scopeinfo", "connections": {}}
        self.assertEqual(run(n)[0], [])
        n.cells["u_fifo"]["connections"] = {"A": n.ports["rst_n"]["bits"]}
        self.assertRejected(n, "$scopeinfo")

    def test_unknown_cell_type(self):
        n = good()
        self.assertRejected(n, "MACRO", blackboxes=())

    def test_preset_driven(self):
        n = good()
        q = n.new()
        n.cell("f4", "dff_rs", CLK=n.ports["clk"]["bits"][0], D="0",
               RESET_B=n.cells["rs_sync"]["connections"]["Q"][0], SET_B=n.ports["ui"]["bits"][0], Q=q)
        self.assertRejected(n, "f4", "preset")

    def test_preset_tied_inactive_is_fine(self):
        n = good()
        q = n.new()
        n.cell("f4", "dff_rs", CLK=n.ports["clk"]["bits"][0], D="0",
               RESET_B=n.cells["rs_sync"]["connections"]["Q"][0], SET_B="1", Q=q)
        self.assertEqual(run(n)[0], [])

    def test_no_flops_at_all(self):
        n = Net()
        n.port("rst_n", "input")
        self.assertRejected(n, "synchroniser")

    def test_cli(self):
        with tempfile.TemporaryDirectory() as d:
            lib = os.path.join(d, "t.lib")
            with open(lib, "w") as fh:
                fh.write(LIB)
            ok = os.path.join(d, "ok.json")
            with open(ok, "w") as fh:
                json.dump(good().json(), fh)
            n = good()
            n.cells["f1"]["connections"]["RESET_B"] = ["1"]
            bad = os.path.join(d, "bad.json")
            with open(bad, "w") as fh:
                json.dump(n.json(), fh)
            args = [sys.executable, IMPL, "--liberty", lib, "--top", "top", "--blackbox", "MACRO"]
            r = subprocess.run(args + [ok], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("RESET TREE OK", r.stdout)
            r = subprocess.run(args + [bad], capture_output=True, text=True)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("RESET TREE FAIL", r.stdout)


class TestProduct(unittest.TestCase):
    """New for the product (tools/synth/check_reset_tree.md: R5, default top, exit statuses, every problem listed)."""

    def only_synchroniser(self):
        n = Net()
        clk, rst = n.port("clk", "input"), n.port("rst_n", "input")
        meta, sync = n.new(), n.new()
        n.cell("rs_meta", "dff_r", CLK=clk, D="1", RESET_B=rst, Q=meta)
        n.cell("rs_sync", "dff_r", CLK=clk, D=meta, RESET_B=rst, Q=sync)
        return n

    def cli(self, n, *extra, top_name="top", text=None):
        with tempfile.TemporaryDirectory() as d:
            lib = os.path.join(d, "t.lib")
            with open(lib, "w") as fh:
                fh.write(LIB)
            nl = os.path.join(d, "n.json")
            with open(nl, "w") as fh:
                if text is not None:
                    fh.write(text)
                else:
                    j = n.json()
                    j["modules"][top_name] = j["modules"].pop("top")
                    json.dump(j, fh)
            r = subprocess.run([sys.executable, IMPL, "--liberty", lib, "--blackbox", "MACRO", *extra, nl],
                               capture_output=True, text=True, timeout=60)
            return r.returncode, r.stdout + r.stderr

    def test_r5_only_the_synchroniser(self):   # vacuous: no flop is cleared by rst_sync
        problems, _ = run(self.only_synchroniser())
        self.assertTrue(any(p.startswith("R5") for p in problems), problems)

    def test_r5_expect_flops_matches(self):
        self.assertEqual(run(good(), expect_flops=4)[0], [])

    def test_r5_expect_flops_differs(self):
        for n_exp in (3, 5):
            problems, _ = run(good(), expect_flops=n_exp)
            r5 = [p for p in problems if p.startswith("R5")]
            self.assertEqual(len(r5), 1, problems)
            self.assertIn("4", r5[0])
            self.assertIn(str(n_exp), r5[0])

    def test_report_counts(self):
        _, report = run(good())
        self.assertIn("flops cleared by rst_sync: 2 of 2", " ".join(report))

    def test_every_problem_listed(self):
        n = good()
        n.cells["f1"]["connections"]["RESET_B"] = ["1"]
        n.cells["f2"]["connections"]["RESET_B"] = n.cells["rs_meta"]["connections"]["RESET_B"]
        # a third flop on rst_sync keeps R5 satisfied (first green run 2026-11-21: without it R5 fired as well,
        # which the contract requires; the expectation, not the checker, was wrong)
        n.cell("f3", "dff_r", CLK=n.ports["clk"]["bits"][0], D="0", RESET_B=n.cells["rs_sync"]["connections"]["Q"][0],
               Q=n.new())
        problems, _ = run(n)
        self.assertEqual(sorted(p.split(":")[0].split(" (")[0] for p in problems), ["R3 f1", "R3 f2"], problems)

    def test_rst_sync_into_macro_is_fine(self):   # R+C: the synchronised reset feeds the SRAM's A_MEN gating
        n = good()
        n.cells["sram"]["connections"]["DIN"] = n.cells["rs_sync"]["connections"]["Q"]
        self.assertEqual(run(n)[0], [])

    def test_rst_n_into_macro(self):
        n = good()
        n.cells["sram"]["connections"]["DIN"] = n.cells["rs_meta"]["connections"]["RESET_B"]
        self.assertTrue(any(p.startswith("R4") and "sram.DIN" in p for p in run(n)[0]), run(n)[0])

    def test_cli_default_top(self):
        rc, out = self.cli(good(), top_name="tt_um_hgdfub_protoemu")
        self.assertEqual(rc, 0, out)
        self.assertIn("RESET TREE OK", out)
        rc, out = self.cli(good(), top_name="protoemu_spike_core")   # the spike's default top is not the product's
        self.assertEqual(rc, 1, out)
        self.assertIn("RESET TREE FAIL", out)

    def test_cli_expect_flops(self):
        rc, out = self.cli(good(), "--top", "top", "--expect-flops", "4")
        self.assertEqual(rc, 0, out)
        rc, out = self.cli(good(), "--top", "top", "--expect-flops", "7")
        self.assertEqual(rc, 1, out)
        self.assertIn("RESET TREE FAIL", out)
        self.assertIn("  - R5", out)

    def test_nested_group_without_arguments(self):
        # K3 (2026-11-22, role 丁's RT10, written before the fix): a nested group written without an argument list
        # (`test_cell {`) is still a nested group: its ff, clear and pins are not the cell's; the cell is a buffer
        lib = crt.load_liberty(LIB_NOARGS)
        sb = lib.cells["scanbuf"]
        self.assertIsNone(sb.seq)
        self.assertIsNone(sb.clear)
        self.assertEqual(sb.pins, {"A": "input", "X": "output"})
        self.assertTrue(sb.is_buffer)
        self.assertEqual(lib.cells["dff_r2"].clear, ("RESET_B", True))   # a later top-level cell is still read
        n = good()
        q1 = n.cells["f1"]["connections"]["RESET_B"]
        mid = n.new()
        n.cell("scb", "scanbuf", A=n.cells["rs_sync"]["connections"]["Q"][0], X=mid)
        n.cells["f1"]["connections"]["RESET_B"] = [mid]
        problems, _ = crt.check(n.json(), lib, top="top", rst_port="rst_n", blackboxes=("MACRO",), expect_flops=4)
        self.assertEqual(problems, [], (problems, q1))

    def test_cli_unreadable(self):
        rc, out = self.cli(None, "--top", "top", text="{ not json")
        self.assertEqual(rc, 2, out)
        self.assertTrue(out.startswith("check_reset_tree:"), out)


if __name__ == "__main__":
    unittest.main()

# SPDX-License-Identifier: Apache-2.0
"""Tests for tools/mutate_netlist.py (plan section 7.3-3). The sample netlist follows the format
of OpenSTA's VerilogWriter at the commit OpenROAD dcf36133 pins (857316ff): instances
" <cell> <name> (.P(net),\\n    .B({n1,\\n    n2}));", escaped names "\\core.rec_sram ",
bus-bit nets "\\core.a3 [8]", unconnected bus bits "_NCn"."""
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import mutate_netlist as mn  # noqa: E402


def bus(name, width, fmt):
    return "{" + ",\n    ".join(fmt(name, b) for b in range(width - 1, -1, -1)) + "}"


def esc_bit(name, b):
    return f"\\{name} [{b}]"


def macro(cell, inst, awidth, addr, dout, extra=""):
    return (f" {cell} \\{inst}  (.A_BIST_CLK(net10),\n"
            f"    .A_BIST_EN(net11),\n"
            f"    .A_CLK(clknet_0_clk),\n"
            f"    .A_DLY(net12),\n"
            f"    .A_MEN(\\core.men [1]),\n"
            f"    .A_ADDR({addr}),\n"
            f"    .A_DIN({bus('core.wd', 16, esc_bit)}),\n"
            f"    .A_DOUT({dout}){extra});\n")


def sample(prog1_dout=None, rec_addr=None, extra_rec=""):
    prog1_dout = prog1_dout or bus("core.q1", 16, esc_bit)
    rec_addr = rec_addr or bus("core.a3", 9, lambda n, b: f"_0{b}{b}_")
    return (
        "module tt_um_hgdfub_protoemu (clk,\n    ena,\n    uo_out);\n"
        " input clk;\n input ena;\n output [7:0] uo_out;\n\n"
        " wire [15:0] \\core.q1 ;\n wire [15:0] \\core.q3 ;\n wire _000_;\n wire _NC1;\n\n"
        + macro("RM_IHPSG13_1P_256x16_c2_bm_bist", "core.prog_sram_1", 8,
                bus("core.a1", 8, esc_bit), prog1_dout)
        + " sg13cmos5l_dfrbpq_1 _123_ (.CLK(clknet_1_clk),\n    .D(_000_),\n    .Q(\\core.q1x [0]));\n"
        + macro("RM_IHPSG13_1P_512x16_c2_bm_bist", "core.rec_sram", 9, rec_addr,
                bus("core.q3", 16, esc_bit), extra_rec)
        + "endmodule\n")


class Parse(unittest.TestCase):
    def test_finds_instances_and_bus_elements(self):
        text = sample()
        inst = mn.find_instance(text, "core.rec_sram")
        self.assertEqual(inst.cell, "RM_IHPSG13_1P_512x16_c2_bm_bist")
        conn = mn.port_connection(text, inst, "A_ADDR")
        self.assertEqual(len(conn.elements), 9)
        self.assertEqual(conn.bit(0), "_000_")
        self.assertEqual(conn.bit(8), "_088_")
        conn = mn.port_connection(text, mn.find_instance(text, "core.prog_sram_1"), "A_DOUT")
        self.assertEqual(conn.bit(0), "\\core.q1 [0]")
        self.assertEqual(conn.bit(15), "\\core.q1 [15]")

    def test_escaped_name_with_comma_and_brace(self):
        odd = bus("core.a3", 9, lambda n, b: f"\\odd,{b}}}name " if b == 4 else f"_0{b}{b}_")
        conn = mn.port_connection(sample(rec_addr=odd), mn.find_instance(sample(rec_addr=odd), "core.rec_sram"), "A_ADDR")
        self.assertEqual(len(conn.elements), 9)
        self.assertEqual(conn.bit(4), "\\odd,4}name ")

    def test_duplicate_instance_is_an_error(self):
        text = sample()
        k = text.index(" RM_IHPSG13_1P_512x16_c2_bm_bist")
        dup = text[:k] + text[k:].replace("endmodule", "") + text[k:]
        with self.assertRaises(mn.MutationError):
            mn.find_instance(dup, "core.rec_sram")

    def test_missing_instance_or_port(self):
        with self.assertRaises(mn.MutationError):
            mn.find_instance(sample(), "core.prog_sram_7")
        with self.assertRaises(mn.MutationError):
            mn.port_connection(sample(), mn.find_instance(sample(), "core.rec_sram"), "A_BM")


class Bridge(unittest.TestCase):
    def test_addr1_takes_addr0_net(self):
        src = sample()
        out, desc = mn.apply(src, mn.MUTATIONS[0])
        conn = mn.port_connection(out, mn.find_instance(out, "core.rec_sram"), "A_ADDR")
        self.assertEqual(conn.bit(1), "_000_")
        self.assertEqual(conn.bit(0), "_000_")
        self.assertEqual(conn.bit(2), "_022_")
        changed = mn.changed_lines(src, out)
        self.assertEqual(changed, (1, 1), "exactly one line replaced")
        self.assertIn("A_ADDR[1]", desc)

    def test_width_mismatch_is_an_error(self):
        short = bus("core.a3", 8, lambda n, b: f"_0{b}{b}_")
        with self.assertRaises(mn.MutationError):
            mn.apply(sample(rec_addr=short), mn.MUTATIONS[0])


class Stuck(unittest.TestCase):
    def test_dout0_disconnected_and_net_tied_low(self):
        src = sample()
        out, desc = mn.apply(src, mn.MUTATIONS[1])
        conn = mn.port_connection(out, mn.find_instance(out, "core.prog_sram_1"), "A_DOUT")
        self.assertEqual(conn.bit(0), mn.MUTATIONS[1].open_wire)
        self.assertEqual(conn.bit(1), "\\core.q1 [1]")
        self.assertIn(f" wire {mn.MUTATIONS[1].open_wire};\n", out)
        self.assertIn(" assign \\core.q1 [0] = 1'b0;\n", out)
        self.assertLess(out.index(f"wire {mn.MUTATIONS[1].open_wire};"), out.index("RM_IHPSG13_1P_256x16"))
        self.assertTrue(out.rstrip().endswith("endmodule"))
        self.assertEqual(mn.changed_lines(src, out), (1, 3))

    def test_unconnected_bit_is_an_error(self):
        nc = bus("core.q1", 16, lambda n, b: "_NC1" if b == 0 else f"\\{n} [{b}]")
        with self.assertRaises(mn.MutationError):
            mn.apply(sample(prog1_dout=nc), mn.MUTATIONS[1])


class Cli(unittest.TestCase):
    def test_writes_mutants_and_report(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "net.v")
            with open(src, "w", encoding="utf-8") as f:
                f.write(sample())
            out = os.path.join(d, "out")
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = mn.main(["--in", src, "--out-dir", out])
            self.assertEqual(rc, 0, buf.getvalue())
            self.assertTrue(os.path.isdir(out), "output directory not created")
            names = sorted(os.listdir(out))
            self.assertEqual(names, sorted([m.name + ".v" for m in mn.MUTATIONS] + ["mutations.txt"]))
            with open(os.path.join(out, "mutations.txt"), encoding="utf-8") as f:
                rep = f.read()
            self.assertIn("--- ", rep)
            for m in mn.MUTATIONS:
                self.assertIn(m.name, rep)
            self.assertIn("-    _011_,", rep)
            self.assertIn("+    _000_,", rep)
            self.assertIn("+ assign \\core.q1 [0] = 1'b0;", rep)
            with open(src, encoding="utf-8") as f:
                self.assertEqual(f.read(), sample(), "input must not change")

    def test_fails_when_instance_absent(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "net.v")
            with open(src, "w", encoding="utf-8") as f:
                f.write("module x (a);\n input a;\nendmodule\n")
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = mn.main(["--in", src, "--out-dir", os.path.join(d, "out")])
            self.assertEqual(rc, 1)
            self.assertIn("NOT APPLIED", buf.getvalue())


if __name__ == "__main__":
    unittest.main()

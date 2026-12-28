# SPDX-License-Identifier: Apache-2.0
"""Tests for test/tt/gl/mutate_netlist.py (W6-F1c item 1, 2026-12-02; written before the change they test).

Contract (docs/plans/w6-f1/README.md section 10): `miso-inv IN OUT` turns the one sg13cmos5l_buf_* driving uo_out[7]
into sg13cmos5l_inv_*; exit 0 applied, 1 when not exactly one such buffer (nothing written), 2 usage. Ruling W6-30 (blind
case W6-E M07: a missing input gave exit 1 and a Python traceback): an input that cannot be read or an output that
cannot be written is exit 2 with one line `mutate_netlist: ...`, no traceback, nothing written.
usage: tools/hostguard/hostguard.sh python3 test/tt/test_mutate_netlist.py
       MUTATE_UNDER_TEST=<path> runs the cases against another copy."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SUT = os.environ.get("MUTATE_UNDER_TEST", os.path.join(HERE, "gl", "mutate_netlist.py"))

ONE = """module tt_um_hgdfub_protoemu (uo_out);
 output [7:0] uo_out;
 sg13cmos5l_buf_8 output7 (.A(net7),
    .X(uo_out[7]));
 sg13cmos5l_buf_8 output6 (.A(net6),
    .X(uo_out[6]));
endmodule
"""


def run(*args):
    return subprocess.run([sys.executable, SUT, *args], capture_output=True, text=True, timeout=60)


class MutateNetlist(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()
        self.one = os.path.join(self.t, "one.v")
        with open(self.one, "w") as f:
            f.write(ONE)

    def tearDown(self):
        shutil.rmtree(self.t)

    def assertIoError(self, r, path, out):
        text = r.stdout + r.stderr
        self.assertEqual(r.returncode, 2, text)
        self.assertNotIn("Traceback", text)
        lines = [l for l in text.splitlines() if l.strip()]
        self.assertEqual(len(lines), 1, text)
        self.assertTrue(lines[0].startswith("mutate_netlist: "), text)
        self.assertIn(path, lines[0])
        self.assertFalse(os.path.exists(out))

    # controls: what the contract already says (must stay as they are)
    def test_applied(self):
        out = os.path.join(self.t, "m.v")
        r = run("miso-inv", self.one, out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        text = open(out).read()
        self.assertIn("sg13cmos5l_inv_8 output7 (.A(net7),\n    .Y(uo_out[7]));", text)
        self.assertIn("sg13cmos5l_buf_8 output6", text)

    def test_not_exactly_one_is_exit_1(self):
        none = os.path.join(self.t, "none.v")
        with open(none, "w") as f:
            f.write(ONE.replace(".X(uo_out[7])", ".X(uo_out[5])"))
        out = os.path.join(self.t, "m.v")
        r = run("miso-inv", none, out)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("NOT applied", r.stdout)
        self.assertFalse(os.path.exists(out))

    def test_usage_is_exit_2(self):
        r = run("miso-inv", self.one)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    # W6-F1c item 1: IO errors
    def test_missing_input(self):
        src, out = os.path.join(self.t, "missing.v"), os.path.join(self.t, "m.v")
        self.assertIoError(run("miso-inv", src, out), src, out)

    def test_output_in_missing_directory(self):
        out = os.path.join(self.t, "no", "such", "m.v")
        self.assertIoError(run("miso-inv", self.one, out), out, out)


if __name__ == "__main__":
    unittest.main()

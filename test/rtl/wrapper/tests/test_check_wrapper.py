# SPDX-License-Identifier: Apache-2.0
"""Unit tests of test/rtl/wrapper/check_wrapper.py (product wrapper checker, hw/README.md section 6).
The real wrapper with the real generated core and the accepted variants must pass; every bad fixture must
be rejected for the stated reason (a word that must appear in the rejection). Fixtures are made by
make_fixtures.py from tt/src/tt_um_hgdfub_protoemu.v, one edit each.
Run (no unittest discovery: `python3 -m unittest test/...` imports the standard-library package `test`):
  python3 test/rtl/wrapper/tests/test_check_wrapper.py
CHECK_WRAPPER_IMPL=<path> points the tests at another implementation (used for the TDD red run against the
spike's checker)."""
import importlib.util
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", "..", "..", ".."))
IMPL = os.environ.get("CHECK_WRAPPER_IMPL", os.path.join(HERE, "..", "check_wrapper.py"))
FIX = os.path.join(HERE, "fixtures")
FIX_CORE = os.path.join(FIX, "core", "protoemu_chip.v")
WRAPPER = os.path.join(REPO, "tt", "src", "tt_um_hgdfub_protoemu.v")
CORE_V = os.path.join(REPO, "tt", "src", "protoemu_chip.v")


def read(path):
    with open(path) as fh:
        return fh.read()


spec = importlib.util.spec_from_file_location("check_wrapper", IMPL)
cw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cw)

# fixture -> words that must all appear in the rejection reasons
BAD = {
    "bad_always.v": ["reg"],
    "bad_always_only.v": ["always"],
    "bad_reg.v": ["reg"],
    "bad_initial.v": ["initial"],
    "bad_operator.v": ["&"],
    "bad_ternary.v": ["?"],
    "bad_prefix_not.v": ["~"],
    "bad_prefix_lnot.v": ["!"],
    "bad_define.v": ["`define"],
    "bad_ifdef.v": ["`ifdef"],
    "bad_two_modules.v": ["more than one module"],
    "bad_gate.v": ["and"],
    "bad_second_instance.v": ["some_logic"],
    "bad_extra_port.v": ["extra"],
    "bad_inout_port.v": ["inout"],
    "bad_wire_init.v": ["="],
    "bad_generate.v": ["genvar"],
    "bad_positional.v": ["'.'"],
    "bad_param_override.v": ["#"],
    "bad_unsized_const.v": ["unsized"],
    "bad_core_name.v": ["protoemu_spike_core"],
    "bad_top_name.v": ["tt_um_protoemu"],
    "bad_ena_reset.v": ["ena", "rst_n"],
    "bad_ena_alias_reset.v": ["ena", "rst_n"],
    "bad_ena_via_unused.v": ["ena", "rst_n"],
    "bad_ena_concat.v": ["ena", "ui_in"],
    "bad_const_oe.v": ["uio_oe", "constant", "not connected"],
    "bad_rotated_data.v": ["ui_in"],
    "bad_uio_slice.v": ["uio_in", "constant"],
    "bad_spike_contract.v": ["uio_in_hi", "uio_in", "not connected"],
    "bad_output_from_input.v": ["uo_out"],
    "bad_double_driver.v": ["uo_out[0]", "more than one driver"],
    "bad_missing_core_port.v": ["uio_oe", "not connected"],
    "bad_undeclared_net.v": ["undeclared", "nosuch"],
    "bad_drive_input.v": ["ui_in[0]", "input port"],
    "bad_width.v": ["width", "ui_in"],
    "bad_unknown_core_port.v": ["spare"],
    "bad_output_undriven.v": ["uio_out"],
    "bad_clk_from_data.v": ["clk"],
    # W4-A fix (2026-11-19): hw/README.md 6.2 (ID is not a keyword, the instance is named core, a second
    # instance is rejected at its line) and 6.4 (an output port is never read)
    "bad_output_read.v": ["uo_out[0]", "read"],
    "bad_output_read_conn.v": ["uio_oe[0]", "read"],
    "bad_instance_name.v": ["u_core", "core"],
    "bad_output_reg.v": ["reg", "keyword"],
    "bad_signed_wire.v": ["signed", "keyword"],
    "bad_keyword_name.v": ["logic", "keyword"],
    "bad_second_core_instance.v": ["core2", "second instance"],
}
GOOD = ["good_comments.v", "good_timescale.v", "good_alias.v", "good_ena_unconnected.v"]
# W4-A fix: fixture -> (offending token, text on the offending line). One reason must name the token and
# "line N:" with N the fixture line holding that text (hw/README.md 6.2: "with the offending token and line").
LINES = {
    "bad_output_read.v": ("uo_out[0]", "assign _unused = uo_out[0];"),
    "bad_output_read_conn.v": ("uio_oe[0]", "uio_oe[0]}"),
    "bad_instance_name.v": ("u_core", "protoemu_chip u_core ("),
    "bad_output_reg.v": ("'reg'", "output reg"),
    "bad_signed_wire.v": ("'signed'", "wire signed"),
    "bad_keyword_name.v": ("'logic'", "wire logic;"),
    "bad_second_core_instance.v": ("core2", "protoemu_chip core2 ("),
    "bad_reg.v": ("'reg'", "reg r;"),
    "bad_initial.v": ("'initial'", "initial begin end"),
}


def cli(*args):
    return subprocess.run([sys.executable, IMPL, *args], capture_output=True, text=True, timeout=60)


class TestCheckWrapper(unittest.TestCase):
    def test_real_wrapper_passes(self):
        self.assertEqual(cw.check(read(WRAPPER)), [])

    def test_good_variants_pass(self):
        for f in GOOD:
            with self.subTest(f):
                self.assertEqual(cw.check(read(os.path.join(FIX, f))), [])

    def test_bad_fixtures_rejected_for_the_right_reason(self):
        for f, words in BAD.items():
            with self.subTest(f):
                reasons = cw.check(read(os.path.join(FIX, f)))
                self.assertTrue(reasons, f"{f} was accepted")
                text = " ".join(reasons)
                for w in words:
                    self.assertIn(w, text, f"{f} rejected without {w!r}: {reasons}")

    def test_rejections_name_token_and_line(self):
        for f, (token, text) in LINES.items():
            with self.subTest(f):
                body = read(os.path.join(FIX, f))
                lines = [k for k, l in enumerate(body.splitlines(), 1) if text in l]
                self.assertEqual(len(lines), 1, f"{f}: {text!r} must be on exactly one line")
                reasons = cw.check(body)
                want = f"line {lines[0]}:"
                self.assertTrue(any(want in r and token in r for r in reasons),
                                f"{f}: no reason names {token} and {want!r}: {reasons}")

    def test_every_fixture_is_listed(self):
        on_disk = {f for f in os.listdir(FIX) if f.endswith(".v")}
        self.assertEqual(on_disk, set(BAD) | set(GOOD))

    def test_core_port_check_on_the_fixture_core(self):
        text = read(FIX_CORE)
        self.assertEqual(cw.check_core_ports(text), [])
        # an extra port, declared only
        decl = text.replace("    input rst_n;\n", "    input rst_n;\n    input spare;\n", 1)
        self.assertNotEqual(decl, text)
        self.assertIn("spare", " ".join(cw.check_core_ports(decl)))
        # an extra port in the list and declared (a changed Hardcaml interface)
        listed = text.replace("    rst_n,\n", "    rst_n,\n    spare,\n", 1).replace(
            "    input rst_n;\n", "    input rst_n;\n    input spare;\n", 1)
        self.assertEqual(listed.count("spare"), 2)
        self.assertIn("spare", " ".join(cw.check_core_ports(listed)))
        # a narrower uio_in (the spike's 5-bit contract)
        narrow = text.replace("    input [7:0] uio_in;\n", "    input [4:0] uio_in;\n", 1)
        self.assertNotEqual(narrow, text)
        self.assertIn("uio_in", " ".join(cw.check_core_ports(narrow)))
        # a missing port
        missing = text.replace("    uio_oe,\n", "", 1).replace("    output [7:0] uio_oe;\n", "", 1)
        self.assertNotEqual(missing, text)
        self.assertIn("uio_oe", " ".join(cw.check_core_ports(missing)))
        # a direction change
        flipped = text.replace("    output [7:0] uo_out;\n", "    input [7:0] uo_out;\n", 1)
        self.assertNotEqual(flipped, text)
        self.assertIn("uo_out", " ".join(cw.check_core_ports(flipped)))
        # another module name
        self.assertIn("protoemu_chip", " ".join(cw.check_core_ports(text.replace("module protoemu_chip", "module other_core", 1))))

    def test_real_generated_core_ports(self):
        self.assertTrue(os.path.exists(CORE_V), f"{CORE_V} missing (generate it with hw/gen)")
        self.assertEqual(cw.check_core_ports(read(CORE_V)), [])

    def test_cli_exit_codes(self):
        ok = cli(WRAPPER, "--core-v", FIX_CORE)
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
        self.assertIn("WRAPPER OK", ok.stdout)
        for f in ["bad_always_only.v", "bad_double_driver.v", "bad_extra_port.v"]:
            with self.subTest(f):
                bad = cli(os.path.join(FIX, f), "--core-v", FIX_CORE)
                self.assertEqual(bad.returncode, 1, bad.stdout + bad.stderr)
                self.assertIn("WRAPPER FAIL", bad.stdout)
        # a bad core file makes a good wrapper fail
        bad_core = os.path.join(FIX, "core", "..", "bad_two_modules.v")
        self.assertEqual(cli(WRAPPER, "--core-v", bad_core).returncode, 1)

    def test_cli_default_core_is_the_sibling_file(self):
        # the default core is protoemu_chip.v next to the wrapper; a fixture has none -> usage error 2
        nocore = cli(os.path.join(FIX, "good_alias.v"))
        self.assertEqual(nocore.returncode, 2, nocore.stdout + nocore.stderr)
        real = cli(WRAPPER)
        self.assertEqual(real.returncode, 0, real.stdout + real.stderr)
        self.assertIn("protoemu_chip.v", real.stdout)

    def test_cli_usage_error(self):
        self.assertEqual(cli().returncode, 2)


if __name__ == "__main__":
    unittest.main()

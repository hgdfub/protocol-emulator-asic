# SPDX-License-Identifier: Apache-2.0
"""Tests for tools/gates/checks_rpt.py (W6-F1 item N7, 2026-12-01; written before the tool).

checks_rpt.py summarises the OpenSTA `report_check_types -max_slew -max_cap -max_fanout -violators` part of a LibreLane
checks.rpt (one per STA step and corner): the three "max <kind> violation count N" totals and the VIOLATED rows of each
section by pin class: DOUT (A_DOUT[*] of a macro instance), DIN (A_DIN[*] of a macro instance), MACRO (any other pin of
a macro instance), OTHER. Fixture fixtures/checks/i0-slow-checks.rpt: a trimmed copy of the pre-layout STA of I0
(docs/plans/w4-k/raw/redo-synB-20261122104145/out/I0/12-openroad-staprepnr/nom_slow_1p08V_125C/checks.rpt; rows kept
per section, the three count lines set to the rows kept: slew 6, fanout 7, cap 7).
usage: tools/hostguard/hostguard.sh python3 tools/gates/tests/test_checks_rpt.py
       CHECKS_RPT_UNDER_TEST=<path> runs the cases against another copy."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SUT = os.environ.get("CHECKS_RPT_UNDER_TEST", os.path.join(os.path.dirname(HERE), "checks_rpt.py"))
FIX = os.path.join(HERE, "fixtures", "checks", "i0-slow-checks.rpt")
MACROS = ["core.prog_sram_0", "core.prog_sram_1", "core.prog_sram_2", "core.rec_sram"]


def cli(*args):
    return subprocess.run([sys.executable, SUT, *args], capture_output=True, text=True, timeout=60)


class Summary(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.t)

    def write(self, rel, text):
        p = os.path.join(self.t, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "w").write(text)
        return p

    def test_fixture_counts_and_classes(self):
        r = cli("--macro-inst", *MACROS, "--", FIX)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"(?m)^CHECKS \S+ corner=nom_slow_1p08V_125C slew=6 \(DOUT 0 DIN 0 MACRO 3 OTHER 3\) "
                                   r"cap=7 \(DOUT 4 DIN 0 MACRO 0 OTHER 3\) fanout=7 \(DOUT 3 DIN 0 MACRO 0 OTHER 4\)")

    def test_worst_dout_cap_reported(self):
        r = cli("--macro-inst", *MACROS, "--", FIX)
        self.assertIn("worst DOUT cap core.prog_sram_2/A_DOUT[6] 0.226688 pF (limit 0.064)", r.stdout)

    def test_label_from_path(self):
        p = self.write("36-openroad-stamidpnr-1/nom_slow_1p08V_125C/checks.rpt", open(FIX).read())
        r = cli("--macro-inst", *MACROS, "--label-from-path", "--", p)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"(?m)^CHECKS 36-openroad-stamidpnr-1/nom_slow_1p08V_125C corner=nom_slow_1p08V_125C ")

    def test_din_pin_class(self):
        text = open(FIX).read().replace("core.prog_sram_2/A_MEN   ", "core.prog_sram_2/A_DIN[3]")
        p = self.write("x/checks.rpt", text)
        r = cli("--macro-inst", *MACROS, "--", p)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"slew=6 \(DOUT 0 DIN 1 MACRO 2 OTHER 3\)")

    def test_macro_list_respected(self):
        r = cli("--macro-inst", "core.prog_sram_0", "--", FIX)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"cap=7 \(DOUT 1 DIN 0 MACRO 0 OTHER 6\)")

    def test_row_with_blank_slack(self):
        # the full I0 report (redo-synB-20261122104145, slow corner) lists fanout rows whose slack column is blank,
        # e.g. "_22263_/Y   8   9   (VIOLATED)" (fanout 9 against limit 8); 1212 rows = its count line only with them
        row = "_22263_/Y                                 8      9        (VIOLATED)\n"
        text = open(FIX).read().replace("_46510_/Q                                 8     91    -83 (VIOLATED)\n",
                                        "_46510_/Q                                 8     91    -83 (VIOLATED)\n" + row)
        text = text.replace("max fanout violation count 7", "max fanout violation count 8")
        p = self.write("b/checks.rpt", text)
        r = cli("--macro-inst", *MACROS, "--", p)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"fanout=8 \(DOUT 3 DIN 0 MACRO 0 OTHER 5\)")

    def test_count_line_disagrees_with_rows(self):
        p = self.write("y/checks.rpt", open(FIX).read().replace("max cap violation count 7", "max cap violation count 9"))
        r = cli("--macro-inst", *MACROS, "--", p)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("INCONSISTENT", r.stdout)
        self.assertIn("cap", r.stdout)

    def test_missing_count_line(self):
        p = self.write("z/checks.rpt", open(FIX).read().replace("max fanout violation count 7\n", ""))
        r = cli("--macro-inst", *MACROS, "--", p)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"(?m)^checks_rpt: ")   # the tool's own message, not python's missing-file exit 2

    def test_no_check_types_block(self):
        p = self.write("w/checks.rpt", "report_checks -unconstrained\nnothing\n")
        r = cli("--macro-inst", *MACROS, "--", p)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"(?m)^checks_rpt: ")   # the tool's own message, not python's missing-file exit 2

    def test_unreadable_file(self):
        r = cli("--macro-inst", *MACROS, "--", os.path.join(self.t, "none.rpt"))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"(?m)^checks_rpt: ")   # the tool's own message, not python's missing-file exit 2

    def test_no_files(self):
        r = cli("--macro-inst", *MACROS)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"(?m)^checks_rpt: ")   # the tool's own message, not python's missing-file exit 2

    def test_clean_report_zero(self):
        text = ("===========================================================================\n"
                " report_check_types -max_slew -max_cap -max_fanout -violators\n"
                "============================================================================\n"
                "======================= nom_fast_1p32V_m40C Corner ===================================\n\n\n"
                "===========================================================================\n"
                "max slew violation count 0\nmax fanout violation count 0\nmax cap violation count 0\n"
                "============================================================================\n")
        p = self.write("v/checks.rpt", text)
        r = cli("--macro-inst", *MACROS, "--", p)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"corner=nom_fast_1p32V_m40C slew=0 \(DOUT 0 DIN 0 MACRO 0 OTHER 0\) cap=0 .* fanout=0 ")
        self.assertIn("worst DOUT cap none", r.stdout)

    def test_several_files_one_line_each(self):
        p = self.write("a/checks.rpt", open(FIX).read())
        r = cli("--macro-inst", *MACROS, "--", FIX, p)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len([l for l in r.stdout.splitlines() if l.startswith("CHECKS ")]), 2)


if __name__ == "__main__":
    unittest.main()

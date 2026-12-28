# SPDX-License-Identifier: Apache-2.0
"""Tests for tools/assemble_pdn.py (plan section 5): the assembled PDN script must contain
LibreLane pdn_cfg.tcl L19-185 verbatim and TeslaCoilerOW sram_pdn_cfg.tcl L279-550 changed
only by the documented renames and edits. Run: python3 -m unittest discover -s tools/tests"""
import hashlib
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
PROBE = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)

import assemble_pdn  # noqa: E402

LL = os.path.join(TOOLS, "upstream", "librelane-ca6adb1e-pdn_cfg.tcl")
TC = os.path.join(TOOLS, "upstream", "teslacoilerow-65cb65c6-sram_pdn_cfg.tcl")


def lines(path, a, b):
    with open(path, encoding="utf-8") as f:
        return f.read().splitlines(keepends=True)[a - 1:b]


def between(text, begin, end):
    i = text.index(begin)
    i = text.index("\n", i) + 1
    j = text.index(end, i)
    j = text.rindex("\n", 0, j) + 1
    return text[i:j]


class AssemblePdn(unittest.TestCase):
    def setUp(self):
        self.out = assemble_pdn.build(LL, TC)

    def test_header_keeps_librelane_copyright_block(self):
        self.assertTrue(self.out.startswith("".join(lines(LL, 1, 17))),
                        "output must start with LibreLane pdn_cfg.tcl L1-17 verbatim")
        self.assertIn("SPDX-License-Identifier: Apache-2.0", self.out)
        self.assertIn("65cb65c6", self.out)
        self.assertIn("ca6adb1e", self.out)

    def test_librelane_section_is_verbatim(self):
        sec = between(self.out, assemble_pdn.LL_BEGIN, assemble_pdn.LL_END)
        self.assertEqual(sec, "".join(lines(LL, 19, 185)))
        self.assertNotIn("define_pdn_grid \\\n    -macro", self.out,
                         "the default macro grid (LibreLane L186-195) must not be present")

    def test_tesla_section_differs_only_by_documented_changes(self):
        sec = between(self.out, assemble_pdn.TC_BEGIN, assemble_pdn.TC_END)
        # undo, in reverse order: the addition, the edits, the renames
        self.assertEqual(sec.count(assemble_pdn.ADDITION), 1, "addition must appear exactly once")
        undone = sec.replace(assemble_pdn.ADDITION, "")
        for _desc, old, new in reversed(assemble_pdn.EDITS):
            self.assertEqual(undone.count(new), 1, _desc)
            undone = undone.replace(new, old)
        for old, new in reversed(assemble_pdn.RENAMES):
            undone = undone.replace(new, old)
        self.assertEqual(undone, "".join(lines(TC, 279, 550)))

    def test_no_old_names_left(self):
        self.assertNotIn("pe_sram_", self.out)
        self.assertNotIn("SRAMPDN", self.out)
        for proc in ("pp_sram_check_macro_stripes", "pp_sram_check_power_ports",
                     "pp_sram_check_expected", "pp_sram_pdngen_unwrapped"):
            self.assertIn(proc, self.out)

    def test_expected_counts_for_probe_floorplan(self):
        for line in ("set ::pp_expect_macros     4", "set ::pp_expect_crossings  32",
                     "set ::pp_expect_per_pin    4", "set ::pp_expect_tall_pairs 19"):
            self.assertIn(line, self.out)

    def test_checked_in_file_is_up_to_date(self):
        with open(os.path.join(PROBE, "src", "protoemu_sram_pdn.tcl"), encoding="utf-8") as f:
            self.assertEqual(f.read(), self.out, "run tools/assemble_pdn.py to regenerate")

    def test_rejects_modified_source(self):
        # negative control for the sha256 pin: one changed byte must stop the assembly
        with tempfile.TemporaryDirectory() as d:
            bad = os.path.join(d, "pdn_cfg.tcl")
            shutil.copy(LL, bad)
            with open(bad, "a", encoding="utf-8") as f:
                f.write("#\n")
            with self.assertRaises(assemble_pdn.SourceMismatch):
                assemble_pdn.build(bad, TC)

    def test_source_hashes_pinned(self):
        for path, sha in ((LL, assemble_pdn.LL_SHA256), (TC, assemble_pdn.TC_SHA256)):
            with open(path, "rb") as f:
                self.assertEqual(hashlib.sha256(f.read()).hexdigest(), sha)


if __name__ == "__main__":
    unittest.main()

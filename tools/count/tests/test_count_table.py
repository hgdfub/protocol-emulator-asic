"""Tests for tools/count/count_table.py: the W2 instruction-count table and the mechanical application of
the decision rules R1-R4 of docs/specs/2026-09-29-count-decision-rules.md (fixed before the drafts, ca802d8).

Each test writes synthetic pasm JSON rows to a temporary file and runs the tool as a subprocess.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tools/count/tests/test_count_table.py
"""
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

TOOL = pathlib.Path(__file__).resolve().parents[1] / "count_table.py"


def row(program, words, reserved=0, tw=8, depth=256, r=0.8):
    return {"program": program, "tw": tw, "prog_depth": depth, "r": r, "total_words": words,
            "words_per_class": {"JMP": words}, "macro_expansions": 0, "reserved_rows_used": reserved,
            "budget": int(depth * r), "headroom": int(depth * r) - words}


def base(**over):
    """A complete small table: every row present, all far below every threshold."""
    words = {"c1_usb_one": 90, "c2_usb_rx": 30, "c2_usb_tx": 80, "c3_i2c_master": 60, "c4_i2c_slave": 50,
             "c5_uart_tx": 20, "c6_uart_rx": 40, "c7_spi_master": 25}
    words.update(over)
    return [row(p, w) for p, w in words.items() if w is not None]


def run(rows):
    with tempfile.TemporaryDirectory() as d:
        f = pathlib.Path(d) / "rows.jsonl"
        f.write_text("".join(json.dumps(x) + "\n" for x in rows))
        p = subprocess.run([sys.executable, str(TOOL), str(f)], capture_output=True, text=True)
        return p.returncode, p.stdout, p.stderr


class Verdicts(unittest.TestCase):
    def verdicts(self, rows):
        rc, out, err = run(rows)
        self.assertEqual(rc, 0, out + err)
        return out

    def test_small_table_keeps_everything_reserved_and_64x16_feasible(self):
        out = self.verdicts(base())
        self.assertIn("R1 CALL/RET: KEEP RESERVED", out)
        self.assertIn("R2 DJNZ.Y/TR2: KEEP RESERVED", out)
        self.assertIn("R3 USB split: NOT REQUIRED", out)
        self.assertIn("R4 2x64x16: FEASIBLE", out)

    def test_c1_at_budget_fits(self):
        out = self.verdicts(base(c1_usb_one=204))
        self.assertIn("R1 CALL/RET: KEEP RESERVED", out)

    def test_c1_over_budget_without_variant_enables_callret_and_leaves_split_undecided(self):
        out = self.verdicts(base(c1_usb_one=205))
        self.assertIn("R1 CALL/RET: ENABLE", out)
        self.assertIn("R3 USB split: UNDECIDED", out)
        self.assertIn("R2 DJNZ.Y/TR2: CONSIDER", out)

    def test_c1_over_budget_with_fitting_callret_variant(self):
        rows = base(c1_usb_one=205) + [row("c1_usb_one_callret", 200, reserved=6)]
        out = self.verdicts(rows)
        self.assertIn("R1 CALL/RET: ENABLE", out)
        self.assertIn("R3 USB split: NOT REQUIRED", out)

    def test_c1_over_budget_even_with_callret_requires_split(self):
        rows = base(c1_usb_one=230) + [row("c1_usb_one_callret", 205, reserved=6)]
        out = self.verdicts(rows)
        self.assertIn("R3 USB split: REQUIRED", out)

    def test_other_program_over_budget_enables_callret(self):
        out = self.verdicts(base(c3_i2c_master=205))
        self.assertIn("R1 CALL/RET: ENABLE", out)
        self.assertIn("R3 USB split: NOT REQUIRED", out)

    def test_64x16_screen_boundary(self):
        out = self.verdicts(base(c2_usb_tx=102, c3_i2c_master=102))
        self.assertIn("R4 2x64x16: FEASIBLE", out)
        out = self.verdicts(base(c2_usb_rx=103))
        self.assertIn("R4 2x64x16: EXCLUDED", out)
        self.assertIn("c2_usb_rx", out.split("R4 2x64x16: EXCLUDED", 1)[1].splitlines()[0])

    def test_c1_is_not_in_the_64x16_screen(self):
        out = self.verdicts(base(c1_usb_one=150))
        self.assertIn("R4 2x64x16: FEASIBLE", out)

    def test_largest_variant_decides_a_row(self):
        rows = base(c5_uart_tx=None) + [row("c5_uart_tx_a", 50), row("c5_uart_tx_b", 110)]
        out = self.verdicts(rows)
        self.assertIn("R4 2x64x16: EXCLUDED", out)

    def test_table_lists_every_row_with_words_and_headroom(self):
        out = self.verdicts(base())
        for rid, words in [("C1", 90), ("C3", 60), ("C7", 25)]:
            line = [ln for ln in out.splitlines() if ln.startswith(f"| {rid} ")]
            self.assertEqual(len(line), 1, out)
            self.assertIn(f"| {words} |", line[0])
        c2 = [ln for ln in out.splitlines() if ln.startswith("| C2 ")]
        self.assertEqual(len(c2), 2, out)


class BadInput(unittest.TestCase):
    def test_missing_row_is_an_error(self):
        rc, out, err = run(base(c6_uart_rx=None))
        self.assertEqual(rc, 2, out + err)
        self.assertIn("C6", err)

    def test_split_needs_both_cores(self):
        rc, out, err = run(base(c2_usb_tx=None))
        self.assertEqual(rc, 2, out + err)

    def test_reserved_rows_in_a_base_draft_are_an_error(self):
        rows = base()
        rows[0]["reserved_rows_used"] = 1
        rc, out, err = run(rows)
        self.assertEqual(rc, 2, out + err)
        self.assertIn("reserved", err)

    def test_wrong_assembler_options_are_an_error(self):
        rows = base()
        rows[3] = row("c3_i2c_master", 60, r=0.9)
        rc, out, err = run(rows)
        self.assertEqual(rc, 2, out + err)

    def test_unknown_program_is_an_error(self):
        rc, out, err = run(base() + [row("c9_mystery", 10)])
        self.assertEqual(rc, 2, out + err)


if __name__ == "__main__":
    unittest.main()

# SPDX-License-Identifier: Apache-2.0
"""Tests for tools/apply_variant.py and the variant overlays in variants/ (main-session choices
for plan section 13: the halo-16.48 alternative and the P2-C density-load run)."""
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
PROBE = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)

import apply_variant as av  # noqa: E402
import geom_check  # noqa: E402

CONFIG = os.path.join(PROBE, "src", "config.json")
HALO16 = os.path.join(PROBE, "variants", "halo16.json")
P2C = os.path.join(PROBE, "variants", "p2c-fill.json")
DEF = os.path.join(HERE, "fixtures", "tt_block_6x4_pgvdd.def")


def comments(text):
    return json.loads(text, object_pairs_hook=lambda p: [v for k, v in p if k == "//"])


def load(text):
    return json.loads(text)


class Variants(unittest.TestCase):
    def setUp(self):
        with open(CONFIG, encoding="utf-8") as f:
            self.base = f.read()

    def test_halo16(self):
        out = av.apply_text(self.base, av.load_overlay(HALO16))
        a, b = load(self.base), load(out)
        self.assertNotIn("FP_OBSTRUCTIONS", b)
        self.assertEqual(b["FP_MACRO_HORIZONTAL_HALO"], 16.48)
        self.assertEqual(b["FP_MACRO_VERTICAL_HALO"], 10)
        for k in set(a) - {"FP_OBSTRUCTIONS", "FP_MACRO_HORIZONTAL_HALO", "//"}:
            self.assertEqual(a[k], b[k], k)
        self.assertEqual(len(comments(out)), len(comments(self.base)) + 1)
        self.assertIn("VARIANT halo16", out)

    def test_halo16_passes_geom_check(self):
        cfg = load(av.apply_text(self.base, av.load_overlay(HALO16)))
        self.assertNotIn("FP_OBSTRUCTIONS", cfg)
        r = geom_check.analyse(cfg, os.path.join(PROBE, "src"), DEF, os.path.join(PROBE, "src"))
        self.assertTrue(r.ok, r.failed())

    def test_p2c_sets_fill_define(self):
        out = av.apply_text(self.base, av.load_overlay(P2C))
        b = load(out)
        self.assertIn("VERILOG_DEFINES", b)
        self.assertEqual(b["VERILOG_DEFINES"], ["PROBE_FILL_W=93"])
        self.assertEqual(av.rtl_defines(b), "-DPROBE_FILL_W=93")

    def test_both_in_sequence(self):
        out = av.apply_text(av.apply_text(self.base, av.load_overlay(HALO16)), av.load_overlay(P2C))
        b = load(out)
        self.assertEqual(b["FP_MACRO_HORIZONTAL_HALO"], 16.48)
        self.assertEqual(b["VERILOG_DEFINES"], ["PROBE_FILL_W=93"])
        self.assertIn("VARIANT halo16", out)
        self.assertIn("VARIANT p2c-fill", out)

    def test_twice_is_an_error(self):
        once = av.apply_text(self.base, av.load_overlay(HALO16))
        with self.assertRaises(av.VariantError):
            av.apply_text(once, av.load_overlay(HALO16))

    def test_deleting_a_missing_key_is_an_error(self):
        with self.assertRaises(av.VariantError):
            av.apply_text(self.base, {"variant": "x", "set": {}, "delete": ["NOT_THERE"]})

    def test_no_variant_no_defines(self):
        self.assertEqual(av.rtl_defines(load(self.base)), "")

    def test_cli_in_place(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "config.json")
            shutil.copy(CONFIG, p)
            with redirect_stdout(io.StringIO()):
                rc = av.main(["--config", p, "--overlay", HALO16, "--overlay", P2C])
            self.assertEqual(rc, 0)
            with open(p, encoding="utf-8") as f:
                b = json.load(f)
            self.assertNotIn("FP_OBSTRUCTIONS", b)
            self.assertEqual(b["VERILOG_DEFINES"], ["PROBE_FILL_W=93"])
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = av.main(["--config", p, "--print-rtl-defines"])
            self.assertEqual(rc, 0)
            self.assertEqual(buf.getvalue().strip(), "-DPROBE_FILL_W=93")


if __name__ == "__main__":
    unittest.main()

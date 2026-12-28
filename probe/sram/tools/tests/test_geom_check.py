# SPDX-License-Identifier: Apache-2.0
"""Tests for tools/geom_check.py (plan sections 3 and 7.3-5). Expected numbers come from the
plan (first-hand LEF/DEF arithmetic): 19 stripe pairs, POWER 28.28 + 67.44n, last GROUND edge
1248.87; 32 stripe/macro crossings, 4 stripes per supply pin; 105 isolated row segments with
halo 10 and no obstructions, 0 with the three obstructions, 0 with halo 16.48; 47 inaccessible
256x16 pins at y 3.78 under the 0.42 um Y-track hypothesis, 0 at y 4.32."""
import copy
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
PROBE = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)

import geom_check  # noqa: E402

DEF = os.path.join(HERE, "fixtures", "tt_block_6x4_pgvdd.def")
SRC = os.path.join(PROBE, "src")
S256 = "RM_IHPSG13_1P_256x16_c2_bm_bist"
R512 = "RM_IHPSG13_1P_512x16_c2_bm_bist"


def base_cfg():
    with open(os.path.join(SRC, "config.json"), encoding="utf-8") as f:
        return json.load(f)


def run(cfg, rtl_dir=SRC):
    return geom_check.analyse(cfg, SRC, DEF, rtl_dir)


class Baseline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = run(base_cfg())

    def test_overall_pass(self):
        self.assertTrue(self.r.ok, self.r.failed())
        self.assertEqual(self.r.failed(), [])

    def test_stripe_lattice(self):
        pairs = self.r.pairs
        self.assertEqual(len(pairs), 19)
        self.assertEqual(pairs[0], (28280, 33900))
        self.assertEqual(pairs[-1], (1242200, 1247820))
        self.assertEqual(pairs[-1][1] + 1050, 1248870)

    def test_crossings_and_pin_counts(self):
        self.assertEqual(self.r.crossings, 32)
        self.assertEqual(len(self.r.pin_counts), 12)
        self.assertEqual(set(self.r.pin_counts.values()), {4})
        self.assertIn("core.rec_sram/VDDARRAY!", self.r.pin_counts)

    def test_no_islands(self):
        self.assertEqual(self.r.islands, [])

    def test_pin_access_both_track_hypotheses(self):
        self.assertEqual(self.r.pin_access, {"0.42": 0, "0.48": 0})

    def test_macro_area(self):
        # 3 x 236.8 x 118.78 + 236.8 x 191.34 (plan section 3.3: 129,690.6 um2)
        self.assertAlmostEqual(self.r.macro_area_um2, 129690.624, places=2)


class Islands(unittest.TestCase):
    def test_halo10_without_obstructions_gives_105(self):
        cfg = base_cfg()
        del cfg["FP_OBSTRUCTIONS"]
        r = run(cfg)
        self.assertEqual(len(r.islands), 105)
        self.assertFalse(r.ok)
        self.assertIn("G6", r.failed())

    def test_halo_16_48_without_obstructions_gives_0(self):
        cfg = base_cfg()
        del cfg["FP_OBSTRUCTIONS"]
        cfg["FP_MACRO_HORIZONTAL_HALO"] = 16.48
        r = run(cfg)
        self.assertEqual(r.islands, [])
        self.assertTrue(r.ok, r.failed())

    def test_one_obstruction_missing_gives_35(self):
        cfg = base_cfg()
        cfg["FP_OBSTRUCTIONS"] = cfg["FP_OBSTRUCTIONS"][1:]
        r = run(cfg)
        self.assertEqual(len(r.islands), 35)


class PinAccess(unittest.TestCase):
    def test_256x16_at_3_78_has_47_blocked_pins_on_0_42_tracks(self):
        cfg = base_cfg()
        cfg["MACROS"][S256]["instances"]["core.prog_sram_0"]["location"] = [11.04, 3.78]
        r = run(cfg)
        self.assertEqual(r.pin_access, {"0.42": 47, "0.48": 0})
        self.assertIn("G7", r.failed())


class Faults(unittest.TestCase):
    def assertFails(self, cfg, check, rtl_dir=SRC):
        r = run(cfg, rtl_dir)
        self.assertFalse(r.ok)
        self.assertIn(check, r.failed())
        return r

    def test_x_off_lattice(self):
        cfg = base_cfg()
        cfg["MACROS"][R512]["instances"]["core.rec_sram"]["location"] = [820.80, 3.78]
        r = self.assertFails(cfg, "G3")
        self.assertLess(r.crossings, 32)

    def test_orientation_E(self):
        cfg = base_cfg()
        cfg["MACROS"][S256]["instances"]["core.prog_sram_1"]["orientation"] = "E"
        self.assertFails(cfg, "G2")

    def test_overlapping_macros(self):
        cfg = base_cfg()
        cfg["MACROS"][S256]["instances"]["core.prog_sram_1"]["location"] = [145.92, 4.32]
        self.assertFails(cfg, "G2")

    def test_macro_outside_core(self):
        cfg = base_cfg()
        cfg["MACROS"][R512]["instances"]["core.rec_sram"]["location"] = [1089.36, 3.78]
        self.assertFails(cfg, "G2")

    def test_missing_vddarray_connection(self):
        cfg = base_cfg()
        cfg["PDN_MACRO_CONNECTIONS"].remove("core.prog_sram_2 VPWR VGND VDDARRAY! VSS!")
        self.assertFails(cfg, "G4")

    def test_connection_for_unknown_instance(self):
        cfg = base_cfg()
        cfg["PDN_MACRO_CONNECTIONS"].append("core.prog_sram_9 VPWR VGND VDD! VSS!")
        self.assertFails(cfg, "G4")

    def test_instance_name_not_in_rtl(self):
        cfg = base_cfg()
        inst = cfg["MACROS"][S256]["instances"]
        inst["core.prog_sram0"] = inst.pop("core.prog_sram_0")
        cfg["PDN_MACRO_CONNECTIONS"] = [c.replace("core.prog_sram_0 ", "core.prog_sram0 ")
                                        for c in cfg["PDN_MACRO_CONNECTIONS"]]
        self.assertFails(cfg, "G5")

    def test_missing_view_file(self):
        cfg = base_cfg()
        cfg["MACROS"][R512]["gds"] = ["dir::../macros/nope.gds"]
        self.assertFails(cfg, "G0")

    def test_narrow_stripes(self):
        cfg = base_cfg()
        cfg["FP_PDN_VWIDTH"] = 2.0
        self.assertFails(cfg, "G1")

    def test_obstruction_outside_core(self):
        cfg = base_cfg()
        cfg["FP_OBSTRUCTIONS"][0] = [247.84, 0.0, 280.80, 133.10]
        self.assertFails(cfg, "G8")


class MutationKillers(unittest.TestCase):
    """Added after the T1 mutation check (docs/plans/p0-sram-probe-tdd/python-mutants.txt)."""

    def test_cut_rows_matches_odb_by_hand(self):
        # odb cutRow: row end = floor-site(x0), next start = ceil-site(x1), keep pieces >= 2 sites
        row = [(0, 4800, 0)]
        self.assertEqual(geom_check._cut(row, [(1000, 0, 2000, 3780)], 0, 0, 3780, 480),
                         [(0, 960, 0), (2400, 4800, 0)])
        self.assertEqual(geom_check._cut(row, [(500, 0, 4800, 3780)], 0, 0, 3780, 480), [])
        # halo 400: blockage grows to 600..2400; the 0..480 piece is 1 site, dropped
        self.assertEqual(geom_check._cut(row, [(1000, 0, 2000, 3780)], 400, 0, 3780, 480),
                         [(2400, 4800, 0)])
        self.assertEqual(geom_check._cut(row, [(1000, 3780, 2000, 7560)], 0, 0, 3780, 480), row)

    def test_segment_with_power_but_no_ground_stripe_is_an_island(self):
        cfg = base_cfg()
        cfg["FP_OBSTRUCTIONS"].append([30.0, 703.08, 1286.40, 706.86])
        r = run(cfg)
        self.assertEqual(len(r.islands), 1)
        self.assertEqual(r.islands[0][1:], (2880, 29760))
        self.assertIn("G6", r.failed())

    def test_same_net_gap_over_7um_fails(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(PROBE, "macros", S256, S256 + ".lef")
            with open(src, encoding="utf-8") as f:
                lef = f.read()
            # move the lower edge of every VDDARRAY! column up by 2 um: split gap 6.64 -> 8.64
            body = lef.split("PIN VDDARRAY!")[1].split("END VDDARRAY!")[0]
            new_body = body.replace(" 45.465 ", " 47.465 ")
            self.assertNotEqual(body, new_body)
            lef = lef.replace(body, new_body)
            path = os.path.join(d, S256 + ".lef")
            with open(path, "w", encoding="utf-8") as f:
                f.write(lef)
            cfg = base_cfg()
            cfg["MACROS"][S256]["lef"] = [path]
            r = run(cfg)
            self.assertIn("G3", r.failed())

    def test_swapped_supply_nets(self):
        cfg = base_cfg()
        cfg["PDN_MACRO_CONNECTIONS"] = [c.replace("core.prog_sram_0 VPWR VGND VDD! VSS!",
                                                  "core.prog_sram_0 VGND VPWR VDD! VSS!")
                                        for c in cfg["PDN_MACRO_CONNECTIONS"]]
        self.assertIn("G4", run(cfg).failed())


class NegativeControls(unittest.TestCase):
    def test_all_controls_fail_as_required(self):
        results = geom_check.negative_controls(base_cfg(), SRC, DEF, SRC)
        self.assertGreaterEqual(len(results), 6)
        for name, target, failed_checks in results:
            self.assertIn(target, failed_checks, name)

    def test_controls_adapt_to_halo_variant(self):
        cfg = base_cfg()
        del cfg["FP_OBSTRUCTIONS"]
        cfg["FP_MACRO_HORIZONTAL_HALO"] = 16.48
        results = geom_check.negative_controls(cfg, SRC, DEF, SRC)
        targets = [t for _, t, f in results if t in f]
        self.assertIn("G6", targets)
        self.assertEqual(len(targets), len(results))

    def test_does_not_mutate_input(self):
        cfg = base_cfg()
        before = copy.deepcopy(cfg)
        geom_check.negative_controls(cfg, SRC, DEF, SRC)
        self.assertEqual(cfg, before)


class Cli(unittest.TestCase):
    def test_cli_pass_and_negative_controls(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = geom_check.main(["--config", os.path.join(SRC, "config.json"), "--def", DEF])
        self.assertEqual(rc, 0, buf.getvalue())
        self.assertIn("GEOM PASS", buf.getvalue())
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = geom_check.main(["--config", os.path.join(SRC, "config.json"), "--def", DEF,
                                  "--negative-controls"])
        self.assertEqual(rc, 0, buf.getvalue())
        self.assertIn("NEGATIVE CONTROLS PASS", buf.getvalue())

    def test_cli_fails_on_bad_config(self):
        import tempfile
        cfg = base_cfg()
        cfg["MACROS"][R512]["instances"]["core.rec_sram"]["location"] = [820.80, 3.78]
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "config.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump(cfg, f)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = geom_check.main(["--config", p, "--src-dir", SRC, "--def", DEF])
        self.assertEqual(rc, 1)
        self.assertIn("GEOM FAIL", buf.getvalue())


if __name__ == "__main__":
    unittest.main()

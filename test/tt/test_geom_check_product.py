# SPDX-License-Identifier: Apache-2.0
"""Tests for test/tt/geom_check_product.py, the 8x4 product geometry check (W6-F1 item N3, 2026-12-01; written
before the check). The check is probe/sram/tools/geom_check.py (G0-G8, negative controls NC1-NC7) run on the
product: tt/harden/config.json, the 8x4 DEF of tt-support-tools d66cf179 (fixture), the RTL names of tt/src
(wrapper instance 'protoemu_chip core (' in tt_um_hgdfub_protoemu.v, macro instances in protoemu_chip.v), 26 stripe
pairs. Expected numbers, derived by hand from the DEF and the frozen lattice: core x 2.88..1721.28; POWER centres
28.28 + 67.44n, GROUND + 5.62, n = 0..25; last POWER 1714.28, last GROUND 1719.90, its right edge 1720.95; 32
crossings, 12 supply pins with 4 stripes each (the probe's macro placement is unchanged); no isolated row segment;
every macro signal pin on a Metal2 track under both Y hypotheses.
usage: tools/hostguard/hostguard.sh python3 test/tt/test_geom_check_product.py
       GEOM_PRODUCT_UNDER_TEST=<path> runs the cases against another copy of the check."""
import copy
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SUT = os.environ.get("GEOM_PRODUCT_UNDER_TEST", os.path.join(HERE, "geom_check_product.py"))
CFG = os.path.join(REPO, "tt", "harden", "config.json")
VIEWS = os.path.join(REPO, "probe", "sram", "src")          # 'dir::' base with ../macros and ./RM_*.v (vendored)
RTL = os.path.join(REPO, "tt", "src")
DEF8 = os.path.join(HERE, "fixtures", "tt_block_8x4_pgvdd.def")
DEF6 = os.path.join(REPO, "probe", "sram", "tools", "tests", "fixtures", "tt_block_6x4_pgvdd.def")
S256 = "RM_IHPSG13_1P_256x16_c2_bm_bist"
R512 = "RM_IHPSG13_1P_512x16_c2_bm_bist"


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


gp = load(SUT, "geom_check_product")


def cfg():
    return json.load(open(CFG))


def run(c=None, def_path=DEF8, rtl=RTL):
    return gp.analyse(c if c is not None else cfg(), VIEWS, def_path, rtl)


def cli(*args):
    return subprocess.run([sys.executable, SUT, *args], capture_output=True, text=True, timeout=120)


class Baseline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = run()

    def test_pass(self):
        self.assertEqual(self.r.failed(), [])
        self.assertTrue(self.r.ok)

    def test_lattice_26(self):
        p = self.r.pairs
        self.assertEqual(len(p), 26)
        self.assertEqual(p[0], (28280, 33900))
        self.assertEqual(p[-1], (1714280, 1719900))
        self.assertEqual(p[-1][1] + 1050, 1720950)

    def test_crossings_and_pins(self):
        self.assertEqual(self.r.crossings, 32)
        self.assertEqual(len(self.r.pin_counts), 12)
        self.assertEqual(set(self.r.pin_counts.values()), {4})

    def test_islands_and_pin_access(self):
        self.assertEqual(self.r.islands, [])
        self.assertEqual(self.r.pin_access, {"0.42": 0, "0.48": 0})

    def test_expectations(self):
        self.assertEqual(gp.EXPECT, {"macros": 4, "pairs": 26, "per_macro_crossings": 8, "per_pin": 4})


class Faults(unittest.TestCase):
    def assertFails(self, r, check):
        self.assertFalse(r.ok)
        self.assertIn(check, r.failed())

    def test_6x4_def_has_19_pairs(self):
        r = run(def_path=DEF6)
        self.assertEqual(len(r.pairs), 19)
        self.assertFails(r, "G1")

    def test_rec_sram_off_lattice(self):
        c = cfg()
        c["MACROS"][R512]["instances"]["core.rec_sram"]["location"][0] = 820.80
        r = run(c)
        self.assertFails(r, "G3")
        self.assertLess(r.crossings, 32)

    def test_wrapper_instance_renamed(self):
        with tempfile.TemporaryDirectory() as d:
            for f in os.listdir(RTL):
                shutil.copy(os.path.join(RTL, f), d)
            p = os.path.join(d, "tt_um_hgdfub_protoemu.v")
            t = open(p).read()
            self.assertIn("protoemu_chip core (", t)
            open(p, "w").write(t.replace("protoemu_chip core (", "protoemu_chip u_core ("))
            self.assertFails(run(rtl=d), "G5")

    def test_chip_macro_instance_renamed(self):
        c = cfg()
        inst = c["MACROS"][S256]["instances"]
        inst["core.prog_sram_9"] = inst.pop("core.prog_sram_2")
        c["PDN_MACRO_CONNECTIONS"] = [x.replace("core.prog_sram_2 ", "core.prog_sram_9 ") for x in c["PDN_MACRO_CONNECTIONS"]]
        self.assertFails(run(c), "G5")

    def test_rtl_names_are_the_products(self):
        core, names = gp.rtl_macro_names(RTL)
        self.assertEqual(core, "core")
        self.assertEqual(names, {("core.prog_sram_0", S256), ("core.prog_sram_1", S256),
                                 ("core.prog_sram_2", S256), ("core.rec_sram", R512)})

    def test_negative_controls_each_fail_their_target(self):
        res = gp.negative_controls(cfg(), VIEWS, DEF8, RTL)
        self.assertEqual(len(res), 7)
        for name, target, failed in res:
            self.assertIn(target, failed, name)


class Cli(unittest.TestCase):
    def test_repo_defaults_pass_with_controls(self):
        r = cli("--negative-controls")
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr)
        self.assertIn("GEOM PASS", r.stdout)
        self.assertIn("NEGATIVE CONTROLS PASS", r.stdout)
        self.assertRegex(r.stdout, r"(?m)^GEOM8X4 RESULT PASS \(26 pairs, 32 crossings, 12 pins, 0 islands, controls 7/7\)$")

    def test_bad_config_fails(self):
        with tempfile.TemporaryDirectory() as d:
            c = cfg()
            c["FP_PDN_VOFFSET"] = 25.88
            p = os.path.join(d, "config.json")
            json.dump(c, open(p, "w"))
            r = cli("--config", p, "--src-dir", VIEWS)
            self.assertEqual(r.returncode, 1, r.stdout[-2000:])
            self.assertRegex(r.stdout, r"(?m)^GEOM8X4 RESULT FAIL ")

    def test_6x4_def_fails(self):
        r = cli("--def", DEF6)
        self.assertEqual(r.returncode, 1, r.stdout[-2000:])
        self.assertIn("19 stripe pairs, expected 26", r.stdout)
        self.assertRegex(r.stdout, r"(?m)^GEOM8X4 RESULT FAIL ")


if __name__ == "__main__":
    unittest.main()

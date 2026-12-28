# SPDX-License-Identifier: Apache-2.0
"""Tests for tools/classify_exceptions.py (plan section 8: named exceptions E1-E3).

The fixtures imitate a LibreLane 3.1.0.dev3 run directory in the formats read first-hand:
  final/def/<top>.def         COMPONENTS "- name master + FIXED ( x y ) FS ;", SPECIALNETS
                              "NEW Metal4 2100 + SHAPE STRIPE ( x y0 ) ( x y1 )" (P0 final DEF)
  *-magic-spiceextraction/    feedback.txt "box lx ly ux uy" + 'feedback add "rule" style',
                              coordinates x cif_scale.txt (librelane/common/drc.py
                              from_magic_feedback; P0 cif_scale 0.005), <top>.spice, the log line
                              "<cell> matched with the expression '<rx>'" (extract_spice.tcl)
  *-magic-drc/reports/drc.magic.rpt  module / dashes / rule / dashes / " x0um y0um x1um y1um"
                              (scripts/magic/drc.tcl, drc.py from_magic)
  final/metrics.json          magic__illegal_overlap__count, magic__drc_error__count, design__lvs_*
Geometry is the probe floorplan: macros at x 11.04 + 67.44k, FS; POWER stripes 28.28 + 67.44n."""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
PROBE = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)

import classify_exceptions as ce  # noqa: E402

TOP = "tt_um_hgdfub_protoemu"
S256, R512 = "RM_IHPSG13_1P_256x16_c2_bm_bist", "RM_IHPSG13_1P_512x16_c2_bm_bist"
MACROS = [("core.prog_sram_0", S256, 11.04, 4.32, 118.78), ("core.prog_sram_1", S256, 280.80, 4.32, 118.78),
          ("core.prog_sram_2", S256, 550.56, 4.32, 118.78), ("core.rec_sram", R512, 820.32, 3.78, 191.34)]
POWER_LOCAL = (17.24, 84.68, 152.12, 219.56)
BAND = (39.085, 45.205)
SCALE = 0.005


def die_band(y0, h):
    return (y0 + h - BAND[1], y0 + h - BAND[0])


def good_overlaps(per_crossing=2):
    """Boxes like TeslaCoilerOW's: a POWER stripe (2.1 wide) over the OBS band, split in pieces."""
    boxes = []
    for _name, _m, x, y, h in MACROS:
        b0, b1 = die_band(y, h)
        for c in POWER_LOCAL:
            sx0, sx1 = x + c - 1.05, x + c + 1.05
            step = (b1 - b0) / per_crossing
            for k in range(per_crossing):
                boxes.append((round(sx0, 3), round(b0 + k * step, 3), round(sx1, 3), round(b0 + (k + 1) * step, 3)))
    return boxes


def drc_inside(n_per_macro=3):
    out = []
    for _name, _m, x, y, h in MACROS:
        for k in range(n_per_macro):
            out.append((x + 10 + k, y + 20, x + 10.5 + k, y + 20.5))
    return out


def make_run(d, overlaps=None, other_feedback=(), drc=None, drc_missing=False, metrics_delta=None,
             spice_instances=None, subckt_body=False, lvs=0, scale=SCALE, spice_multiline=False):
    overlaps = good_overlaps() if overlaps is None else overlaps
    drc = drc_inside() if drc is None else drc
    run = os.path.join(d, "runs", "wokwi")
    os.makedirs(os.path.join(run, "final", "def"))
    comps = "".join(f"    - {n} {m} + FIXED ( {round(x*1000)} {round(y*1000)} ) FS ;\n" for n, m, x, y, _ in MACROS)
    comps += "    - _123_ sg13cmos5l_dfrbpq_1 + PLACED ( 400000 300000 ) N ;\n"
    vp = "".join(f"      NEW Metal4 2100 + SHAPE STRIPE ( {28280 + 67440*n} 3560 ) ( * 707080 )\n" for n in range(1, 19))
    vg = "".join(f"      NEW Metal4 2100 + SHAPE STRIPE ( {33900 + 67440*n} 3560 ) ( {33900 + 67440*n} 707080 )\n" for n in range(1, 19))
    with open(os.path.join(run, "final", "def", TOP + ".def"), "w") as f:
        f.write("VERSION 5.8 ;\nDIVIDERCHAR \"/\" ;\nBUSBITCHARS \"[]\" ;\nDESIGN " + TOP + " ;\n"
                "UNITS DISTANCE MICRONS 1000 ;\nDIEAREA ( 0 0 ) ( 1289280 710640 ) ;\n"
                f"COMPONENTS {len(MACROS) + 1} ;\n{comps}END COMPONENTS\n"
                "SPECIALNETS 2 ;\n"
                "    - VGND ( PIN VGND ) ( * VSS ) + USE GROUND\n"
                "      + ROUTED Metal1 440 + SHAPE FOLLOWPIN ( 2880 706860 ) ( 1286400 706860 )\n"
                "      NEW Metal4 2100 + SHAPE STRIPE ( 33900 3560 ) ( 33900 707080 )\n" + vg + "      ;\n"
                "    - VPWR ( PIN VPWR ) ( * VDD ) + USE POWER\n"
                "      + ROUTED Metal4 2100 + SHAPE STRIPE ( 28280 3560 ) ( 28280 707080 )\n" + vp +
                "      NEW Metal3 0 + SHAPE STRIPE ( 28280 3560 ) Via3_stripe\n      ;\n"
                "END SPECIALNETS\nEND DESIGN\n")
    se = os.path.join(run, "64-magic-spiceextraction")
    os.makedirs(se)
    with open(os.path.join(se, "cif_scale.txt"), "w") as f:
        f.write(f"{scale}\n")
    with open(os.path.join(se, "feedback.txt"), "w") as f:
        for (x0, y0, x1, y1) in overlaps:
            f.write(f"box {round(x0/SCALE)} {round(y0/SCALE)} {round(x1/SCALE)} {round(y1/SCALE)}\n")
            f.write('feedback add "Illegal overlap between obsm4 and metal4 (types do not connect)" medium\n')
        for (x0, y0, x1, y1), rule in other_feedback:
            f.write(f"box {round(x0/SCALE)} {round(y0/SCALE)} {round(x1/SCALE)} {round(y1/SCALE)}\n")
            f.write(f'feedback add "{rule}" medium\n')
    with open(os.path.join(se, "magic-spiceextraction.log"), "w") as f:
        f.write(f"{S256} matched with the expression 'RM_IHPSG13_.*'\n{R512} matched with the expression 'RM_IHPSG13_.*'\n")
    inst = spice_instances if spice_instances is not None else [(n, m) for n, m, *_ in MACROS]
    with open(os.path.join(se, TOP + ".spice"), "w") as f:
        f.write(f"* NGSPICE file created from {TOP}.ext - technology: ihp-sg13cmos5l\n\n")
        for m in (S256, R512):
            f.write(f"* Black-box entry subcircuit for {m} abstract view\n.subckt {m} A_CLK A_MEN VDD! VSS!\n")
            if subckt_body:
                f.write("M1 a b c d sg13_lv_nmos\n")
            f.write(".ends\n\n")
        f.write(f".subckt {TOP} clk VPWR VGND\n")
        for n, m in inst:
            if spice_multiline:   # Magic ext2spice form seen in probe iter 1: master on the last "+" line
                f.write(f"X{n} hold1/X hold2/X {n}_1/L_LO\n+ {n}/A_BM[8] VPWR\n+ VGND {n}_2/L_LO {m}\n")
            else:
                f.write(f"X{n} clk net1 VPWR VGND {m}\n")
        f.write("X_123_ clk net2 VPWR VGND sg13cmos5l_dfrbpq_1\n.ends\n")
    if not drc_missing:
        rep = os.path.join(run, "62-magic-drc", "reports")
        os.makedirs(rep)
        with open(os.path.join(rep, "drc.magic.rpt"), "w") as f:
            f.write(f"{TOP}\n" + "-" * 40 + "\n")
            f.write("Metal1 spacing < 0.18um (M1.b)\n" + "-" * 40 + "\n")
            for b in drc:
                f.write(" %.3fum %.3fum %.3fum %.3fum\n" % b)
            f.write("-" * 40 + f"\n[INFO] COUNT: {len(drc)}\n[INFO] Should be divided by 3 or 4\n\n")
    metrics = {"magic__illegal_overlap__count": len(overlaps) + 0,
               "magic__drc_error__count": len(drc) if not drc_missing else 0,
               "design__lvs_error__count": lvs, "design__lvs_unmatched_device__count": 0,
               "design__lvs_net_difference__count": 0}
    metrics.update(metrics_delta or {})
    with open(os.path.join(run, "final", "metrics.json"), "w") as f:
        json.dump(metrics, f)
    return d


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.lefs = os.path.join(PROBE, "macros")

    def tearDown(self):
        self.tmp.cleanup()

    def run_ce(self, **kw):
        proj = make_run(self.tmp.name, **kw)
        return ce.classify(os.path.join(proj, "runs", "wokwi"), self.lefs)  # exercises the default E1 bound


class Good(Base):
    def test_all_pass(self):
        r = self.run_ce()
        self.assertTrue(r.ok, r.report())
        self.assertEqual(r.e1_count, 32)
        self.assertEqual(r.e1_unclassified, [])
        self.assertEqual(r.e3_outside, [])
        self.assertEqual(r.e3_inside, 12)
        self.assertEqual(sorted(r.e2_blackboxed), sorted(n for n, *_ in MACROS))

    def test_report_mentions_each_exception(self):
        rep = self.run_ce().report()
        for k in ("E1 PASS", "E2 PASS", "E3 PASS", "EXCEPTIONS PASS"):
            self.assertIn(k, rep)


class E1(Base):
    def test_out_of_band_box_is_unclassified(self):
        b = good_overlaps()
        x = 11.04 + 17.24
        b.append((x - 1.05, 90.0, x + 1.05, 91.0))
        r = self.run_ce(overlaps=b)
        self.assertFalse(r.ok)
        self.assertEqual(len(r.e1_unclassified), 1)
        self.assertIn("E1", r.failed())

    def test_box_under_ground_stripe_is_unclassified(self):
        b = good_overlaps()
        x = 11.04 + 22.86
        b0, b1 = die_band(4.32, 118.78)
        b.append((x - 1.05, b0 + 0.5, x + 1.05, b1 - 0.5))
        r = self.run_ce(overlaps=b)
        self.assertEqual(len(r.e1_unclassified), 1)
        self.assertFalse(r.ok)

    def test_box_outside_any_macro(self):
        b = good_overlaps() + [(1107.32 - 1.05, 80.0, 1107.32 + 1.05, 82.0)]
        r = self.run_ce(overlaps=b)
        self.assertEqual(len(r.e1_unclassified), 1)

    def test_at_bound_64_passes(self):
        # E1 bound = 16 POWER-stripe crossings x 4 boxes (TeslaCoilerOW docs/drc-triage.md @65cb65c6:
        # "split by Magic into 2 or 4 boxes"); 2026-09-28 correction of the plan's 3-per-crossing figure.
        r = self.run_ce(overlaps=good_overlaps(per_crossing=4))
        self.assertEqual(r.e1_count, 64)
        self.assertEqual(r.e1_unclassified, [])
        self.assertTrue(r.ok, r.report())

    def test_over_bound_even_if_classified(self):
        b = good_overlaps(per_crossing=4)
        x = 11.04 + 17.24
        b0, b1 = die_band(4.32, 118.78)
        b.append((x - 1.05, b0 + 0.5, x + 1.05, b1 - 0.5))
        r = self.run_ce(overlaps=b)
        self.assertEqual(r.e1_count, 65)
        self.assertEqual(r.e1_unclassified, [])
        self.assertFalse(r.ok)
        self.assertIn("E1", r.failed())

    def test_metric_disagrees_with_feedback(self):
        r = self.run_ce(metrics_delta={"magic__illegal_overlap__count": 31})
        self.assertIn("E1", r.failed())

    def test_other_feedback_is_a_failure(self):
        r = self.run_ce(other_feedback=[((100, 100, 101, 101), "Cell foo has no port")])
        self.assertIn("E1", r.failed())
        self.assertEqual(r.e1_count, 32, "a non-overlap feedback item must not count as an overlap")

    def test_wrong_cif_scale_puts_boxes_outside_the_die(self):
        r = self.run_ce(scale=0.05)
        self.assertIn("E1", r.failed())


class E2(Base):
    def test_multiline_instance_statements_pass(self):
        # 2026-09-28 probe iter 1: Magic writes "Xcore.rec_sram ..." with the master on a "+" continuation line
        proj = make_run(self.tmp.name, spice_multiline=True)
        r = ce.classify(os.path.join(proj, "runs", "wokwi"), self.lefs)
        self.assertEqual(sorted(r.e2_blackboxed), sorted(n for n, *_ in MACROS), r.report())
        self.assertNotIn("E2", r.failed(), r.report())

    def test_three_blackboxes(self):
        r = self.run_ce(spice_instances=[(n, m) for n, m, *_ in MACROS[:3]])
        self.assertIn("E2", r.failed())

    def test_lvs_error(self):
        r = self.run_ce(lvs=2)
        self.assertIn("E2", r.failed())

    def test_macro_subckt_not_abstract(self):
        r = self.run_ce(subckt_body=True)
        self.assertIn("E2", r.failed())

    def test_wrong_instance_name(self):
        inst = [(n, m) for n, m, *_ in MACROS]
        inst[0] = ("core.prog_sram_9", S256)
        r = self.run_ce(spice_instances=inst)
        self.assertIn("E2", r.failed())


class E3(Base):
    def test_marker_outside_macros(self):
        r = self.run_ce(drc=drc_inside() + [(400.0, 300.0, 400.5, 300.5)])
        self.assertEqual(len(r.e3_outside), 1)
        self.assertIn("E3", r.failed())

    def test_marker_straddling_macro_edge(self):
        r = self.run_ce(drc=drc_inside() + [(247.5, 50.0, 248.5, 51.0)])
        self.assertEqual(len(r.e3_outside), 1)

    def test_missing_report(self):
        r = self.run_ce(drc_missing=True)
        self.assertIn("E3", r.failed())

    def test_metric_disagrees_with_report(self):
        r = self.run_ce(metrics_delta={"magic__drc_error__count": 5})
        self.assertIn("E3", r.failed())


class Cli(Base):
    def test_cli_pass_and_fail(self):
        make_run(self.tmp.name)
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = ce.main(["--run-dir", os.path.join(self.tmp.name, "runs", "wokwi"), "--macros", self.lefs])
        self.assertEqual(rc, 0, buf.getvalue())
        self.assertIn("EXCEPTIONS PASS", buf.getvalue())
        with tempfile.TemporaryDirectory() as d2:
            b = good_overlaps(per_crossing=4)
            x = 11.04 + 17.24
            b0, b1 = die_band(4.32, 118.78)
            b.append((x - 1.05, b0 + 0.5, x + 1.05, b1 - 0.5))      # 65 classified boxes > default 64
            make_run(d2, overlaps=b)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = ce.main(["--proj", d2, "--macros", self.lefs])
            self.assertEqual(rc, 1)
            self.assertIn("EXCEPTIONS FAIL", buf.getvalue())
            with redirect_stdout(io.StringIO()):
                rc = ce.main(["--proj", d2, "--macros", self.lefs, "--e1-max", "65"])
            self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()

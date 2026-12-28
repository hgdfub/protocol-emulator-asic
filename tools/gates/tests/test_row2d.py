# SPDX-License-Identifier: Apache-2.0
"""Tests for tools/gates/row2d.py (W6-F1 item N12, 2026-12-01; written before the tool).

W6 plan §3 row 2d (approved by the owner 2026-12-01), the three numbers R0 sets for the A3 round:
  IR hint threshold     = R0 worst static IR drop x 3                      (A3 above it: hint only, reported)
  gds wall-clock budget = R0 gds wall clock x 1.5, at most 6 h = 21600 s   (A3 above it: not a gate failure; it
                                                                            re-prices the machine-time account)
  pull-back size limit  = max(2 x R0 pull-back pack, 20 MB), at most 100 MB (MB = 10^6 bytes; above it only the
                                                                            row-8 small files are pulled back)
"Worst static IR drop" = the largest 'Worstcase IR drop' over every supply net of the run's irdrop.rpt
(runs/wokwi/<n>-openroad-irdropreport/irdrop.rpt; LibreLane 3.1.0.dev3 IRDropReport writes one block per VDD and
GND net, and its metric ir__drop__worst is the first block only, VPWR).
Numbers used (first-hand):
  - spike h1 positive control (docs/plans/p0-3-spike-campaign-20260928/pos/final/flow.log:186-211, copied to
    fixtures/ir/spike-pos-irdrop.rpt): VPWR 2.10e-04 V, VGND 2.07e-04 V; metrics.json ir__drop__worst 0.00021;
  - P0-2 probe iter 2: metrics.json ir__drop__worst 0.000322 V (fixtures/iter2/final/metrics.json); gds wall 4410 s
    (pack-iter2 logs/probe-steps.txt "iter 2 gds: exit 0, wall 4410 s"); pack-iter2.tgz 9,213,662 bytes.
usage: tools/hostguard/hostguard.sh python3 tools/gates/tests/test_row2d.py
       ROW2D_UNDER_TEST=<path> runs the cases against another copy."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
GATES = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(GATES))
SUT = os.environ.get("ROW2D_UNDER_TEST", os.path.join(GATES, "row2d.py"))
RPT = os.path.join(HERE, "fixtures", "ir", "spike-pos-irdrop.rpt")
SPIKE_METRICS = os.path.join(REPO, "docs", "plans", "p0-3-spike-campaign-20260928", "pos", "final", "metrics.json")
ITER2_METRICS = os.path.join(HERE, "fixtures", "iter2", "final", "metrics.json")

_spec = importlib.util.spec_from_file_location("row2d", SUT)
row2d = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(row2d)


def cli(*args):
    return subprocess.run([sys.executable, SUT, *args], capture_output=True, text=True, timeout=60)


class IrParse(unittest.TestCase):
    def test_spike_report_per_net(self):
        nets = row2d.parse_irdrop(open(RPT).read())
        self.assertEqual(nets, {"VPWR": 2.10e-04, "VGND": 2.07e-04})

    def test_worst_is_max_over_nets(self):
        text = open(RPT).read().replace("Worstcase IR drop: 2.07e-04 V", "Worstcase IR drop: 3.00e-04 V")
        self.assertEqual(row2d.worst_ir(row2d.parse_irdrop(text)), 3.00e-04)

    def test_no_block_is_an_error(self):
        with self.assertRaises(row2d.Row2dError):
            row2d.parse_irdrop("nothing here\n")

    def test_block_without_worst_line_is_an_error(self):
        text = open(RPT).read().replace("Worstcase IR drop: 2.07e-04 V\n", "")
        with self.assertRaises(row2d.Row2dError):
            row2d.parse_irdrop(text)

    def test_duplicate_net_is_an_error(self):
        text = open(RPT).read()
        with self.assertRaises(row2d.Row2dError):
            row2d.parse_irdrop(text + text)


class Formulas(unittest.TestCase):
    def test_ir_threshold_probe_iter2(self):
        self.assertAlmostEqual(row2d.ir_threshold(0.000322), 0.000966, places=12)

    def test_ir_threshold_spike(self):
        self.assertAlmostEqual(row2d.ir_threshold(2.10e-04), 6.30e-04, places=12)

    def test_gds_budget_probe_iter2(self):
        self.assertEqual(row2d.gds_budget_s(4410), 6615)

    def test_gds_budget_cap(self):
        self.assertEqual(row2d.gds_budget_s(14400), 21600)   # exactly at the cap
        self.assertEqual(row2d.gds_budget_s(15000), 21600)   # 22500 capped

    def test_gds_budget_rounds_up(self):
        self.assertEqual(row2d.gds_budget_s(4411), 6617)     # 6616.5 -> 6617 (never below 1.5 x)

    def test_pull_limit_probe_iter2(self):
        self.assertEqual(row2d.pull_limit_bytes(9213662), 20000000)   # 2 x 9.2 MB < 20 MB

    def test_pull_limit_doubles(self):
        self.assertEqual(row2d.pull_limit_bytes(30000000), 60000000)

    def test_pull_limit_cap(self):
        self.assertEqual(row2d.pull_limit_bytes(50000000), 100000000)
        self.assertEqual(row2d.pull_limit_bytes(80000000), 100000000)

    def test_bad_inputs(self):
        for f, v in ((row2d.ir_threshold, -1e-4), (row2d.gds_budget_s, 0), (row2d.pull_limit_bytes, -5)):
            with self.assertRaises(row2d.Row2dError):
                f(v)


class Cli(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.t)

    def test_set_from_report_and_metrics(self):
        out = os.path.join(self.t, "limits.json")
        r = cli("set", "--ir-rpt", RPT, "--metrics", SPIKE_METRICS, "--gds-wall-s", "4410", "--pack-bytes", "9213662",
                "--out", out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"(?m)^ROW2D SET ir_worst_V=0\.00021 \(VPWR\) ir_threshold_V=0\.00063 "
                                   r"gds_budget_s=6615 pull_limit_bytes=20000000$")
        lim = json.load(open(out))
        self.assertEqual(lim["format"], "protoemu-row2d-v1")
        self.assertAlmostEqual(lim["ir_threshold_V"], 0.00063, places=12)
        self.assertEqual(lim["gds_budget_s"], 6615)
        self.assertEqual(lim["pull_limit_bytes"], 20000000)
        self.assertEqual(lim["r0"]["ir_per_net_V"], {"VPWR": 0.00021, "VGND": 0.000207})

    def test_set_report_metrics_disagree(self):
        r = cli("set", "--ir-rpt", RPT, "--metrics", ITER2_METRICS, "--gds-wall-s", "4410", "--pack-bytes", "9213662",
                "--out", os.path.join(self.t, "x.json"))
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("disagree", r.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.t, "x.json")))

    def test_set_from_metrics_only_says_vpwr_only(self):
        r = cli("set", "--metrics", ITER2_METRICS, "--gds-wall-s", "4410", "--pack-bytes", "9213662",
                "--out", os.path.join(self.t, "y.json"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("ir_threshold_V=0.000966", r.stdout)
        self.assertIn("VPWR only", r.stdout)

    def test_judge(self):
        out = os.path.join(self.t, "limits.json")
        self.assertEqual(cli("set", "--ir-rpt", RPT, "--gds-wall-s", "4410", "--pack-bytes", "9213662",
                             "--out", out).returncode, 0)
        ok = cli("judge", "--limits", out, "--ir-rpt", RPT, "--gds-wall-s", "6000", "--pack-bytes", "15000000")
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
        self.assertRegex(ok.stdout, r"(?m)^ROW2D JUDGE ir=within gds_wall=within pack=within$")
        big = open(RPT).read().replace("Worstcase IR drop: 2.07e-04 V", "Worstcase IR drop: 7.00e-04 V")
        p = os.path.join(self.t, "big.rpt")
        open(p, "w").write(big)
        hi = cli("judge", "--limits", out, "--ir-rpt", p, "--gds-wall-s", "7000", "--pack-bytes", "25000000")
        self.assertEqual(hi.returncode, 0, hi.stdout + hi.stderr)   # hints, not gate failures (row 2d)
        self.assertRegex(hi.stdout, r"(?m)^ROW2D JUDGE ir=HINT gds_wall=OVER pack=OVER$")
        self.assertIn("IR HINT", hi.stdout)
        self.assertIn("pull back only the small files", hi.stdout)

    def test_judge_unreadable_limits(self):
        r = cli("judge", "--limits", os.path.join(self.t, "none.json"), "--ir-rpt", RPT, "--gds-wall-s", "1",
                "--pack-bytes", "1")
        self.assertEqual(r.returncode, 2, r.stdout)

    def test_ir_capture_command(self):
        r = cli("ir", "--ir-rpt", RPT)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"(?m)^ROW2D IR worst_V=0\.00021 net=VPWR nets=VGND:0\.000207,VPWR:0\.00021$")


if __name__ == "__main__":
    unittest.main()

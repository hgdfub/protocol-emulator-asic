#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Tests of env/harden/drv_route.py (W6-F3 round 2, role 辛, 2026-12-03; written before the tool).

drv_route.py reports, for one LibreLane run folder of a drv candidate, what the round-2 routing diagnosis is judged on
(docs/plans/w6-f3/DISPATCH-r2.md step 2): global-routing overflow per layer, detailed-routing violations per pass and
where their markers lie, the antenna checks, LVS, the resizer outcome, and the last state's metrics for density.py.

Fixtures are A3 round 1's own files (docs/plans/w6-f3/a3/: the post job's routing copies, the pack's reports, resolved.json,
the LVS report, the metrics after 62-magic-drc) laid out as LibreLane laid them out; the expected numbers are the ones
round 1's README section 2 states from them (GRT overflow 15 / 803 / 13 = 831, detailed routing 31941 -> 39, 1257 -> 97,
191 -> 175, every marker over core.rec_sram). Each subprocess call is bounded (timeout 60 s): a hang FAILs the test.
usage: tools/hostguard/hostguard.sh python3 env/harden/test_drv_route.py   (DRV_ROUTE_UNDER_TEST=<path> for red runs)
"""
import gzip
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
SUT = os.environ.get("DRV_ROUTE_UNDER_TEST", os.path.join(REPO, "env", "harden", "drv_route.py"))
A3 = os.path.join(REPO, "docs", "plans", "w6-f3", "a3")
ROUTING = os.path.join(A3, "post", "routing")
PACK = os.path.join(A3, "pack-w6f3-a3-20261203T033047Z.tgz")
TOP = "tt_um_hgdfub_protoemu"


def gunzip(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with gzip.open(src, "rb") as i, open(dst, "wb") as o:
        o.write(i.read())


def make_run(root, with_lvs=True, with_drt=True):
    """Round 1's run folder, reduced to the files drv_route.py reads."""
    run = os.path.join(root, "runs", "wokwi")
    g = os.path.join(run, "39-openroad-globalrouting")
    gunzip(os.path.join(ROUTING, "39-openroad-globalrouting__openroad-globalrouting.log.gz"),
           os.path.join(g, "openroad-globalrouting.log"))
    open(os.path.join(g, "runtime.txt"), "w").write("00:24:20.126")
    # the resizer step after CTS: its repair_timing lines as round 1's gds.log shows them
    r = os.path.join(run, "37-openroad-resizertimingpostcts")
    os.makedirs(r)
    open(os.path.join(r, "openroad-resizertimingpostcts.log"), "w").write(
        "+ repair_timing -verbose -setup -setup_margin 0.05 -max_buffer_percent 50.0\n"
        "[INFO RSZ-0100] Repair move sequence: UnbufferMove SizeUpMove SwapPinsMove BufferMove CloneMove SplitLoadMove\n"
        "[INFO RSZ-0098] No setup violations found\n"
        "+ repair_timing -verbose -hold -setup_margin 0.05 -hold_margin 0.1 -max_buffer_percent 50.0\n"
        "[INFO RSZ-0046] Found 3098 endpoints with hold violations.\n"
        "    final |       0 |    3640 |            0 |   +10.0% |   0.100 |   0.000 | _56842_/D\n"
        "[INFO RSZ-0032] Inserted 3640 hold buffers.\n")
    if with_drt:
        d = os.path.join(run, "44-openroad-detailedrouting")
        gunzip(os.path.join(ROUTING, "44-openroad-detailedrouting__openroad-detailedrouting.log.gz"),
               os.path.join(d, "openroad-detailedrouting.log"))
        for k in range(3):
            gunzip(os.path.join(ROUTING, f"44-openroad-detailedrouting__drt-run-{k}__{TOP}.drc.gz"),
                   os.path.join(d, f"drt-run-{k}", f"{TOP}.drc"))
        gunzip(os.path.join(ROUTING, f"44-openroad-detailedrouting__{TOP}.drc.gz"), os.path.join(d, f"{TOP}.drc"))
        open(os.path.join(d, "runtime.txt"), "w").write("02:16:18.743")
    # the pack's antenna summaries (40: after global routing, 83 pins; 46: after detailed routing, none) and LVS
    tmp = os.path.join(root, "pack")
    subprocess.run(["tar", "-xzf", PACK, "-C", root, "--wildcards", "*/run/reports/40-openroad-checkantennas/*",
                    "*/run/reports/46-openroad-checkantennas-1/*", "*/run/reports/66-netgen-lvs/lvs.netgen.rpt"],
                   check=True, timeout=60)
    rep = os.path.join(root, "pack-w6f3-a3-20261203T033047Z", "run", "reports")
    for s in ("40-openroad-checkantennas", "46-openroad-checkantennas-1"):
        shutil.copytree(os.path.join(rep, s), os.path.join(run, s, "reports"))
    if with_lvs:
        os.makedirs(os.path.join(run, "66-netgen-lvs"))
        shutil.copy(os.path.join(rep, "66-netgen-lvs", "lvs.netgen.rpt"), os.path.join(run, "66-netgen-lvs"))
    # resolved.json with the macro LEF paths of this repository (the job's are /work/... paths)
    cfg = json.load(open(os.path.join(A3, "key", "resolved.json")))
    for mname, m in cfg["MACROS"].items():
        m["lef"] = [os.path.join(REPO, "probe", "sram", "macros", mname, mname + ".lef")]
    json.dump(cfg, open(os.path.join(run, "resolved.json"), "w"))
    # the last state: round 1's metrics after 62-magic-drc as 62's state_out.json
    m = json.load(open(os.path.join(A3, "key", "metrics-after-62-magic-drc.json")))
    s = os.path.join(run, "62-magic-drc")
    os.makedirs(s)
    json.dump({"metrics": m}, open(os.path.join(s, "state_out.json"), "w"))
    return run


def call(*args):
    p = subprocess.run([sys.executable, SUT, *args], capture_output=True, text=True, timeout=60)
    return p.returncode, p.stdout, p.stderr


class Round1(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.run_dir = make_run(cls.tmp)
        cls.copy = os.path.join(cls.tmp, "copies")
        os.makedirs(cls.copy)
        cls.metrics_out = os.path.join(cls.tmp, "last-metrics.json")
        cls.rc, cls.out, cls.err = call(cls.run_dir, "--copy-to", cls.copy, "--prefix", "drv-c1-",
                                        "--metrics-out", cls.metrics_out)
        cls.lines = cls.out.splitlines()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def line(self, rx):
        hits = [ln for ln in self.lines if re.search(rx, ln)]
        self.assertEqual(len(hits), 1, f"want exactly one line matching {rx!r}; output:\n{self.out}\n{self.err}")
        return hits[0]

    def test_exit_zero(self):
        self.assertEqual(self.rc, 0, self.out + self.err)

    def test_grt_overflow_per_layer(self):
        ln = self.line(r"^ROUTE grt step=39-openroad-globalrouting ")
        for want in ("allow_congestion=yes", "adjustment_pct=30", "overflow_total=831", "Metal2=70.06%/15",
                     "Metal3=80.13%/803", "Metal4=21.49%/13", "wirelength_um=3604968", "runtime=00:24:20.126"):
            self.assertIn(want, ln.split(), ln)

    def test_drt_passes(self):
        self.line(r"^ROUTE drt pass=0 start=31941 end=39 last_iter=64$")
        self.line(r"^ROUTE drt pass=1 start=1257 end=97 last_iter=62$")
        self.line(r"^ROUTE drt pass=2 start=191 end=175 last_iter=64$")
        self.line(r"^ROUTE drt antenna before_pass=1 nets=30 diodes=30$")
        self.line(r"^ROUTE drt antenna before_pass=2 nets=3 diodes=3$")
        self.line(r"^ROUTE drt end passes=3 violations=175 antenna_nets_after=0 runtime=02:16:18\.743$")

    def test_drc_markers_where(self):
        ln = self.line(r"^ROUTE drc file=tt_um_hgdfub_protoemu\.drc ")
        f = ln.split()
        self.assertIn("markers=175", f, ln)
        self.assertIn("where=core.rec_sram:175", f, ln)
        self.assertIn("types=Short:172,Metal_Spacing:3", f, ln)
        self.assertIn("layers=Metal2:20,Metal3:75,Metal4:80", f, ln)
        ln0 = self.line(r"^ROUTE drc file=drt-run-0/tt_um_hgdfub_protoemu\.drc ")
        self.assertIn("markers=39", ln0.split(), ln0)
        self.assertIn("where=core.rec_sram:39", ln0.split(), ln0)
        self.assertIn("layers=Metal3:35,Metal4:4", ln0.split(), ln0)
        ln1 = self.line(r"^ROUTE drc file=drt-run-1/tt_um_hgdfub_protoemu\.drc ")
        self.assertIn("markers=97", ln1.split(), ln1)

    def test_drc_top_nets(self):
        ln = self.line(r"^ROUTE drc file=tt_um_hgdfub_protoemu\.drc ")
        m = re.search(r"nets=(\S+)", ln)
        self.assertIsNotNone(m, ln)
        self.assertTrue(m.group(1).startswith("_11709_:"), ln)

    def test_antenna_checks(self):
        self.line(r"^ROUTE antenna step=40-openroad-checkantennas violating_pins=83$")
        self.line(r"^ROUTE antenna step=46-openroad-checkantennas-1 violating_pins=0$")

    def test_lvs(self):
        ln = self.line(r"^ROUTE lvs step=66-netgen-lvs ")
        self.assertIn("match=no", ln.split(), ln)
        self.assertIn("Final result: Top level cell failed pin matching.", ln)

    def test_rsz(self):
        ln = self.line(r"^ROUTE rsz step=37-openroad-resizertimingpostcts ")
        self.assertIn("setup=none-found", ln.split(), ln)
        self.assertIn("hold_buffers=3640", ln.split(), ln)

    def test_last_metrics_for_density(self):
        self.line(r"^ROUTE state step=62-magic-drc metrics=\d+$")
        m = json.load(open(self.metrics_out))
        self.assertAlmostEqual(m["design__instance__utilization__stdcell"], 0.487366, places=5)

    def test_copies(self):
        have = sorted(os.listdir(self.copy))
        for want in ("drv-c1-39-openroad-globalrouting.log.gz", "drv-c1-44-openroad-detailedrouting.log.gz",
                     "drv-c1-44-drt-run-0.drc.gz", "drv-c1-44-drt-run-2.drc.gz", "drv-c1-44-final.drc.gz",
                     "drv-c1-66-lvs.netgen.rpt.gz"):
            self.assertIn(want, have, have)
        with gzip.open(os.path.join(self.copy, "drv-c1-44-final.drc.gz"), "rt") as f:
            self.assertEqual(f.read().count("violation type"), 175)


class TwoReports(unittest.TestCase):
    """A step that re-runs global routing (antenna repair, post-GRT resizer) logs two congestion reports: the LAST one
    is the state the step leaves. Fixture: round 1's report, then the same table with every overflow 0 (constructed)."""

    def test_last_report_of_a_log(self):
        tmp = tempfile.mkdtemp()
        try:
            run = make_run(tmp, with_lvs=False, with_drt=False)
            src = open(os.path.join(run, "39-openroad-globalrouting", "openroad-globalrouting.log")).read()
            i = src.index("[INFO GRT-0096] Final congestion report:")
            j = src.index("[INFO GRT-0014] Routed nets:")
            second = re.sub(r"(\d+) /\s+(\d+) /\s*(\d+)$", "0 /  0 /  0", src[i:j], flags=re.M)
            second = second.replace("Total wirelength: 3604968 um", "Total wirelength: 3500000 um")
            d = os.path.join(run, "42-openroad-repairantennas")
            os.makedirs(d)
            open(os.path.join(d, "openroad-repairantennas.log"), "w").write(src[:j] + second + src[j:])
            rc, out, err = call(run)
            self.assertEqual(rc, 0, out + err)
            hits = [ln for ln in out.splitlines() if ln.startswith("ROUTE grt step=42-openroad-repairantennas ")]
            self.assertEqual(len(hits), 1, out)
            self.assertIn("overflow_total=0", hits[0].split(), hits[0])
            self.assertIn("Metal3=80.13%/0", hits[0].split(), hits[0])
            self.assertIn("wirelength_um=3500000", hits[0].split(), hits[0])
        finally:
            shutil.rmtree(tmp)


class Partial(unittest.TestCase):
    """A candidate stopped at global routing: GRT reported, no drt/drc/lvs lines, exit 0."""

    def test_to_grt_only(self):
        tmp = tempfile.mkdtemp()
        try:
            run = make_run(tmp, with_lvs=False, with_drt=False)
            rc, out, err = call(run)
            self.assertEqual(rc, 0, out + err)
            self.assertEqual(len([ln for ln in out.splitlines() if ln.startswith("ROUTE grt ")]), 1, out)
            self.assertIn("ROUTE drt none", out.splitlines(), out)
            self.assertIn("ROUTE lvs none", out.splitlines(), out)
            self.assertFalse([ln for ln in out.splitlines() if ln.startswith("ROUTE drc ")], out)
        finally:
            shutil.rmtree(tmp)

    def test_missing_run_dir_is_an_error(self):
        rc, out, err = call("/nonexistent/runs/wokwi")
        self.assertEqual(rc, 2, out + err)


if __name__ == "__main__":
    unittest.main()

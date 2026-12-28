# SPDX-License-Identifier: Apache-2.0
"""Tests for tools/gates/gate_b.py (v1 section 3.11 and section 7 G-B).

Known-good inputs are verbatim copies of real run outputs (fixtures/README); every known-bad input is a
temporary copy with exactly one field edited, named in the test. A bad input must never come out PASS."""
import hashlib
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
FIX = os.path.join(HERE, "fixtures")
sys.path.insert(0, GATES)
import gate_b  # noqa: E402

CORNERS = ("nom_fast_1p32V_m40C", "nom_slow_1p08V_125C", "nom_typ_1p20V_25C")
RR_CLEAN = os.path.join(FIX, "rr-clean.json")          # hand-written protoemu-rr-v1 template (README)
RR_PROBE_ITER2 = os.path.join(FIX, "rr-probe-iter2.json")  # real: rr_sta.py on the P0-2 probe iter2 run


def sha256_file(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def write_text(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


DRV_KEYS = [f"design__max_{k}_violation__count__corner:{c}" for k in ("slew", "cap") for c in CORNERS]


class Case(unittest.TestCase):
    """Each test gets a private copy of the three fixture runs under self.tmp."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="gate_b_test_")
        for name in ("p0-baseline", "iter1", "iter2"):
            shutil.copytree(os.path.join(FIX, name), os.path.join(self.tmp, name))
        self.n_rr = 0

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def run_dir(self, name):
        return os.path.join(self.tmp, name)

    def metrics_path(self, name):
        return os.path.join(self.tmp, name, "final", "metrics.json")

    def edit_metrics(self, name, set_=None, delete=()):
        p = self.metrics_path(name)
        with open(p) as f:
            m = json.load(f)
        for k in delete:
            del m[k]
        for k, v in (set_ or {}).items():
            m[k] = v
        with open(p, "w") as f:
            json.dump(m, f)

    def rr_for(self, name, fn=None, template=RR_CLEAN):
        """A clean recovery/removal report bound to this run's current metrics.json (metrics_sha256),
        optionally edited by fn(dict); written to a new file each call."""
        with open(template) as f:
            d = json.load(f)
        mp = self.metrics_path(name)
        d["metrics_sha256"] = sha256_file(mp) if os.path.exists(mp) else "no-metrics-file"
        if fn:
            fn(d)
        self.n_rr += 1
        p = os.path.join(self.tmp, f"rr-{self.n_rr}.json")
        with open(p, "w") as f:
            json.dump(d, f)
        return p

    def full(self, name, **over):
        """Evaluate with every input a fixture run can supply."""
        kw = dict(precheck=os.path.join(self.tmp, name, "precheck-results.md"),
                  exceptions=(os.path.join(self.tmp, name, "exceptions.txt") if name != "p0-baseline" else None))
        kw.update(over)
        if "rr" not in kw:
            kw["rr"] = self.rr_for(name)
        return gate_b.evaluate(self.run_dir(name), **kw)

    def zero_drv(self, name):
        """Zero max_slew/max_cap at every corner so a real run can serve as a clean baseline for other checks."""
        self.edit_metrics(name, {k: 0 for k in DRV_KEYS})

    def assertVerdict(self, res, verdict, check=None):
        self.assertEqual(res.verdict, verdict, res.report())
        if check is not None:
            self.assertEqual(res.status(check), verdict, res.report())


class Provenance(unittest.TestCase):
    def test_fixtures_are_verbatim_copies(self):
        src = {
            "p0-baseline/final/metrics.json": "docs/plans/p0-baseline-20260928/p0-metrics.json",
            "p0-baseline/precheck-results.md": "docs/plans/p0-baseline-20260928/p0-precheck-results.md",
            "iter1/final/metrics.json": "docs/plans/p0-sram-probe-20260928/iter1/final/metrics.json",
            "iter1/precheck-results.md": "docs/plans/p0-sram-probe-20260928/iter1/logs/probe-iter1-precheck-results.md",
            "iter1/exceptions.txt": "docs/plans/p0-sram-probe-20260928/iter1/logs/probe-iter1-exceptions.txt",
            "iter2/final/metrics.json": "docs/plans/p0-sram-probe-20260928/iter2/final/metrics.json",
            "iter2/precheck-results.md": "docs/plans/p0-sram-probe-20260928/iter2/logs/probe-iter2-precheck-results.md",
            "iter2/exceptions.txt": "docs/plans/p0-sram-probe-20260928/iter2/logs/probe-iter2-exceptions.txt",
        }
        for fx, s in src.items():
            with open(os.path.join(FIX, fx), "rb") as a, open(os.path.join(REPO, s), "rb") as b:
                self.assertEqual(hashlib.sha256(a.read()).hexdigest(), hashlib.sha256(b.read()).hexdigest(), fx)


class KnownGood(Case):
    # 2026-09-28 owner-approved G-B change (F2): max_slew and max_cap must be 0 at every corner.
    # The real probe runs have max_cap 10-17 (and iter2 max_slew 9 at slow), so they are known-bad for
    # that check; their DRV-zeroed copies stand in as known-good for everything else.
    def test_iter1_pass(self):
        self.zero_drv("iter1")
        res = self.full("iter1")
        self.assertVerdict(res, "PASS")
        self.assertEqual([c for c in res.checks if c.status != "PASS"], [])

    def test_iter2_pass(self):
        self.zero_drv("iter2")
        self.assertVerdict(self.full("iter2"), "PASS")

    def test_p0_baseline_pass_without_exceptions_report(self):
        # empty template: no macros, Magic DRC 0, illegal overlap 0 -> no named exception is needed
        res = self.full("p0-baseline")
        self.assertVerdict(res, "PASS")
        self.assertEqual(res.status("exceptions"), "PASS")

    def test_report_prints_wns_for_every_corner(self):
        rep = self.full("iter1").report()
        for c in CORNERS:
            self.assertIn(c, rep)
        self.assertIn("10.822", rep)   # slow setup WNS (ns), iter1 metrics
        self.assertIn("0.102", rep)    # fast hold WNS (ns)
        self.assertIn("14.350", rep)   # typ setup WNS

    def test_real_runs_without_rr_report_are_unverified_not_pass(self):
        for name in ("iter1", "iter2", "p0-baseline"):
            self.zero_drv(name)
            res = self.full(name, rr=None)
            self.assertVerdict(res, "UNVERIFIED", "recovery_removal")
            others = [c for c in res.checks if c.name != "recovery_removal"]
            self.assertTrue(others and all(c.status == "PASS" for c in others), res.report())
            self.assertIn("recovery/removal", res.report())


class Drv(Case):
    """Electrical design-rule violations: max_slew and max_cap == 0 at every corner (owner, 2026-09-28)."""

    def test_real_iter1_fails_on_max_cap(self):
        res = self.full("iter1")
        self.assertVerdict(res, "FAIL", "drv")
        self.assertIn("max_cap", res.detail("drv"))

    def test_real_iter2_fails_on_slow_slew(self):
        res = self.full("iter2")
        self.assertVerdict(res, "FAIL", "drv")
        self.assertIn("nom_slow_1p08V_125C: max_slew violations = 9", res.detail("drv"))

    def test_p0_baseline_drv_pass(self):
        self.assertEqual(self.full("p0-baseline").status("drv"), "PASS")

    def test_single_corner_cap(self):
        self.edit_metrics("p0-baseline", {"design__max_cap_violation__count__corner:nom_typ_1p20V_25C": 1})
        self.assertVerdict(self.full("p0-baseline"), "FAIL", "drv")

    def test_single_corner_slew_fast(self):
        self.edit_metrics("p0-baseline", {"design__max_slew_violation__count__corner:nom_fast_1p32V_m40C": 2})
        self.assertVerdict(self.full("p0-baseline"), "FAIL", "drv")

    def test_missing_slew_key_is_fail(self):
        self.edit_metrics("p0-baseline", delete=["design__max_slew_violation__count__corner:nom_slow_1p08V_125C"])
        self.assertVerdict(self.full("p0-baseline"), "FAIL", "drv")

    def test_fanout_is_reported_not_gated(self):
        self.edit_metrics("p0-baseline", {f"design__max_fanout_violation__count__corner:{c}": 50 for c in CORNERS})
        res = self.full("p0-baseline")
        self.assertEqual(res.status("drv"), "PASS", res.report())
        self.assertVerdict(res, "PASS")
        self.assertIn("fanout", res.report())


class Timing(Case):
    def test_single_slow_setup_violation(self):
        # only the per-corner key changes; the aggregate timing__setup_vio__count stays 0
        self.edit_metrics("iter1", {"timing__setup_vio__count__corner:nom_slow_1p08V_125C": 1})
        res = self.full("iter1")
        self.assertVerdict(res, "FAIL", "timing")
        self.assertIn("nom_slow_1p08V_125C", res.detail("timing"))

    def test_hold_violation_fast(self):
        self.edit_metrics("iter2", {"timing__hold_vio__count__corner:nom_fast_1p32V_m40C": 3})
        self.assertVerdict(self.full("iter2"), "FAIL", "timing")

    def test_hold_violation_typ(self):
        self.edit_metrics("iter2", {"timing__hold_vio__count__corner:nom_typ_1p20V_25C": 1})
        self.assertVerdict(self.full("iter2"), "FAIL", "timing")

    def test_missing_one_corner_key(self):
        k = "timing__hold_vio__count__corner:nom_typ_1p20V_25C"
        self.edit_metrics("iter1", delete=[k])
        res = self.full("iter1")
        self.assertVerdict(res, "FAIL")
        self.assertIn(k, res.report())

    def test_whole_corner_missing(self):
        m = json.loads(read_text(self.metrics_path("iter1")))
        self.edit_metrics("iter1", delete=[k for k in m if k.endswith("__corner:nom_slow_1p08V_125C")])
        res = self.full("iter1")
        self.assertVerdict(res, "FAIL")
        self.assertIn("nom_slow_1p08V_125C", res.report())

    def test_missing_wns_key(self):
        self.edit_metrics("iter1", delete=["timing__setup__ws__corner:nom_slow_1p08V_125C"])
        self.assertVerdict(self.full("iter1"), "FAIL")

    def test_negative_wns_with_zero_count_is_inconsistent(self):
        self.edit_metrics("iter1", {"timing__setup__ws__corner:nom_slow_1p08V_125C": -0.05})
        self.assertVerdict(self.full("iter1"), "FAIL", "timing")

    def test_extra_corner_with_violation(self):
        self.edit_metrics("iter1", {"timing__setup_vio__count__corner:max_ss_100C": 1,
                                    "timing__hold_vio__count__corner:max_ss_100C": 0})
        self.assertVerdict(self.full("iter1"), "FAIL", "timing")

    def test_string_count_is_not_zero(self):
        self.edit_metrics("iter1", {"timing__setup_vio__count__corner:nom_typ_1p20V_25C": "0"})
        self.assertVerdict(self.full("iter1"), "FAIL")

    def test_bool_count_is_not_a_number(self):
        self.edit_metrics("iter1", {"timing__setup_vio__count__corner:nom_typ_1p20V_25C": False})
        self.assertVerdict(self.full("iter1"), "FAIL")


class Physical(Case):
    def test_route_drc_1(self):
        self.edit_metrics("iter1", {"route__drc_errors": 1})
        self.assertVerdict(self.full("iter1"), "FAIL", "route_drc")

    def test_route_drc_missing(self):
        self.edit_metrics("iter1", delete=["route__drc_errors"])
        self.assertVerdict(self.full("iter1"), "FAIL")

    def test_lvs_error_1(self):
        self.edit_metrics("iter1", {"design__lvs_error__count": 1})
        self.assertVerdict(self.full("iter1"), "FAIL", "lvs")

    def test_lvs_unmatched_pin_1(self):
        self.edit_metrics("iter2", {"design__lvs_unmatched_pin__count": 1})
        self.assertVerdict(self.full("iter2"), "FAIL", "lvs")

    def test_lvs_key_missing(self):
        self.edit_metrics("iter2", delete=["design__lvs_unmatched_net__count"])
        self.assertVerdict(self.full("iter2"), "FAIL")

    def test_antenna_route_count(self):
        self.edit_metrics("iter1", {"route__antenna_violation__count": 1})
        self.assertVerdict(self.full("iter1"), "FAIL", "antenna")

    def test_antenna_violating_nets(self):
        self.edit_metrics("iter1", {"antenna__violating__nets": 2})
        self.assertVerdict(self.full("iter1"), "FAIL", "antenna")

    def test_antenna_both_keys_missing(self):
        self.edit_metrics("iter1", delete=["route__antenna_violation__count", "antenna__violating__nets"])
        self.assertVerdict(self.full("iter1"), "FAIL")

    def test_power_grid(self):
        self.edit_metrics("p0-baseline", {"design__power_grid_violation__count": 1})
        self.assertVerdict(self.full("p0-baseline"), "FAIL", "power_grid")


class Precheck(Case):
    def edit_precheck(self, name, old, new):
        p = os.path.join(self.tmp, name, "precheck-results.md")
        t = read_text(p)
        self.assertEqual(t.count(old), 1)
        write_text(p, t.replace(old, new))

    def test_one_cross(self):
        self.edit_precheck("iter1", "| Pin check | ✅ |", "| Pin check | ❌ |")
        res = self.full("iter1")
        self.assertVerdict(res, "FAIL", "precheck")
        self.assertIn("Pin check", res.detail("precheck"))

    def test_missing_row(self):
        self.edit_precheck("iter1", "| Layer check | ✅ |\n", "")
        self.assertVerdict(self.full("iter1"), "FAIL", "precheck")

    def test_empty_result_cell(self):
        self.edit_precheck("iter2", "| KLayout SG13CMOS5L DRC | ✅ |", "| KLayout SG13CMOS5L DRC |  |")
        self.assertVerdict(self.full("iter2"), "FAIL", "precheck")

    def test_given_but_unreadable(self):
        res = self.full("iter1", precheck=os.path.join(self.tmp, "nope.md"))
        self.assertVerdict(res, "FAIL", "precheck")

    def test_not_given_is_unverified(self):
        self.zero_drv("iter1")
        self.assertVerdict(self.full("iter1", precheck=None), "UNVERIFIED", "precheck")


class Exceptions(Case):
    def write_exc(self, name, text):
        write_text(os.path.join(self.tmp, name, "exceptions.txt"), text)

    def test_exceptions_fail(self):
        t = read_text(os.path.join(FIX, "iter1", "exceptions.txt"))
        t = t.replace("E1 PASS", "E1 FAIL").replace("EXCEPTIONS PASS", "EXCEPTIONS FAIL: E1")
        self.write_exc("iter1", t)
        self.assertVerdict(self.full("iter1"), "FAIL", "exceptions")

    def test_truncated_report(self):
        t = read_text(os.path.join(FIX, "iter1", "exceptions.txt"))
        self.write_exc("iter1", t.replace("EXCEPTIONS PASS\n", ""))
        self.assertVerdict(self.full("iter1"), "FAIL", "exceptions")

    def test_contradictory_fail_line(self):
        # added after mutation run 1 (the FAIL-line scan survived): a report that says both "E2 FAIL" and
        # "E2 PASS" is not a clean report even though its last line is "EXCEPTIONS PASS"
        t = read_text(os.path.join(FIX, "iter1", "exceptions.txt"))
        self.write_exc("iter1", t.replace("E2 PASS\n", "E2 FAIL\nE2 PASS\n"))
        self.assertVerdict(self.full("iter1"), "FAIL", "exceptions")

    def test_report_from_another_run(self):
        # E1/E3 counts in the report must equal this run's magic__illegal_overlap__count / magic__drc_error__count
        self.edit_metrics("iter1", {"magic__illegal_overlap__count": 43})
        self.assertVerdict(self.full("iter1"), "FAIL", "exceptions")

    def test_given_but_unreadable(self):
        self.assertVerdict(self.full("iter1", exceptions=os.path.join(self.tmp, "nope.txt")), "FAIL", "exceptions")

    def test_macros_without_report_is_unverified(self):
        self.zero_drv("iter1")
        self.assertVerdict(self.full("iter1", exceptions=None), "UNVERIFIED", "exceptions")

    def test_magic_drc_without_report_is_not_pass(self):
        self.edit_metrics("p0-baseline", {"magic__drc_error__count": 1})
        res = self.full("p0-baseline")
        self.assertNotEqual(res.verdict, "PASS", res.report())
        self.assertNotEqual(res.status("exceptions"), "PASS")


class RecoveryRemoval(Case):
    """protoemu-rr-v1 (tools/gates/rr_sta.py): counts 0 at every corner, every asynchronous pin timed,
    checks enabled, not a negative-control report, and bound to this run's metrics.json."""

    def rr(self, fn, name="iter1"):
        return self.full(name, rr=self.rr_for(name, fn))

    def assertRrFail(self, res, why):
        """FAIL on recovery_removal, for the stated reason (a substring of the check's detail)."""
        self.assertVerdict(res, "FAIL", "recovery_removal")
        self.assertIn(why, res.detail("recovery_removal"))

    def test_recovery_violation_slow(self):
        self.assertVerdict(self.rr(lambda d: d["corners"]["nom_slow_1p08V_125C"].__setitem__("recovery_vio_count", 1)),
                           "FAIL", "recovery_removal")

    def test_removal_violation_fast(self):
        self.assertVerdict(self.rr(lambda d: d["corners"]["nom_fast_1p32V_m40C"].__setitem__("removal_vio_count", 2)),
                           "FAIL", "recovery_removal")

    def test_corner_missing(self):
        self.assertVerdict(self.rr(lambda d: d["corners"].pop("nom_typ_1p20V_25C")), "FAIL", "recovery_removal")

    def test_wrong_format(self):
        self.assertVerdict(self.rr(lambda d: d.__setitem__("format", "something-else")), "FAIL", "recovery_removal")

    def test_v0_format_is_no_longer_accepted(self):
        # v0 had no completeness fields: a report without them cannot show that every reset pin was timed
        self.assertRrFail(self.rr(lambda d: d.__setitem__("format", "protoemu-rr-v0")), "protoemu-rr-v1")

    def test_given_but_unreadable(self):
        self.assertVerdict(self.full("iter1", rr=os.path.join(self.tmp, "nope.json")), "FAIL", "recovery_removal")

    def test_negative_control_report_is_never_accepted(self):
        res = self.rr(lambda d: d.__setitem__("inject", {"mode": "recovery", "ns": 40.0}))
        self.assertVerdict(res, "FAIL", "recovery_removal")
        self.assertIn("negative-control", res.detail("recovery_removal"))

    def test_checks_disabled(self):
        self.assertRrFail(self.rr(lambda d: d["corners"]["nom_typ_1p20V_25C"].__setitem__("checks_enabled", 0)),
                          "checks_enabled")

    def test_untimed_async_pin(self):
        def f(d):
            e = d["corners"]["nom_slow_1p08V_125C"]
            e["recovery_endpoints"] -= 1
            e["untimed_async_pins"] = ["_14460_/RESET_B"]
        self.assertRrFail(self.rr(f), "_14460_/RESET_B")

    def test_endpoint_count_below_async_pins(self):
        self.assertRrFail(self.rr(lambda d: d["corners"]["nom_fast_1p32V_m40C"].__setitem__("removal_endpoints", 3264)),
                          "removal_endpoints")

    def test_no_async_pins_is_not_clean(self):
        def f(d):
            for k in ("async_pins", "recovery_endpoints", "removal_endpoints"):
                d["corners"]["nom_slow_1p08V_125C"][k] = 0
        self.assertRrFail(self.rr(f), "no asynchronous pins")

    def test_report_from_another_run(self):
        self.assertRrFail(self.rr(lambda d: d.__setitem__("metrics_sha256", "0" * 64)), "another run")

    def test_missing_ws_is_fail(self):
        self.assertRrFail(self.rr(lambda d: d["corners"]["nom_slow_1p08V_125C"].__setitem__("removal_ws", None)),
                          "removal_ws")

    def test_real_probe_iter2_report_passes(self):
        # real rr_sta.py output on the probe iter2 run, whose metrics.json is the iter2 fixture byte for byte
        res = self.full("iter2", rr=RR_PROBE_ITER2)
        self.assertEqual(res.status("recovery_removal"), "PASS", res.report())
        self.assertIn("3265", res.detail("recovery_removal"))


class MetricsFile(Case):
    def test_missing_metrics_file(self):
        os.remove(self.metrics_path("iter1"))
        res = self.full("iter1")
        self.assertVerdict(res, "FAIL", "metrics")
        self.assertIn("metrics.json", res.report())

    def test_corrupt_metrics_file(self):
        write_text(self.metrics_path("iter2"), '{"route__drc_errors": 0,')
        self.assertVerdict(self.full("iter2"), "FAIL", "metrics")

    def test_missing_run_dir(self):
        res = gate_b.evaluate(os.path.join(self.tmp, "no-such-run"), rr=self.rr_for("iter1"))
        self.assertEqual(res.verdict, "FAIL", res.report())


class Cli(Case):
    def cli(self, *args):
        return subprocess.run([sys.executable, os.path.join(GATES, "gate_b.py"), *args],
                              capture_output=True, text=True)

    def test_exit_codes(self):
        self.zero_drv("iter1")
        d = self.run_dir("iter1")
        full = ["--precheck", os.path.join(d, "precheck-results.md"),
                "--exceptions", os.path.join(d, "exceptions.txt")]
        r = self.cli(d, *full, "--recovery-removal", self.rr_for("iter1"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("G-B PASS", r.stdout)
        r = self.cli(d, *full)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("G-B UNVERIFIED", r.stdout)
        self.edit_metrics("iter1", {"route__drc_errors": 1})
        r = self.cli(d, *full, "--recovery-removal", self.rr_for("iter1"))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("G-B FAIL", r.stdout)


if __name__ == "__main__":
    unittest.main()

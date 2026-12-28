# SPDX-License-Identifier: Apache-2.0
"""Tests for the W6-F1 item N8 changes to tools/gates/gate_b.py (2026-12-01; written before the changes). The existing
tests (test_gate_b.py) are not touched and must stay green: nothing here loosens a G-B check.

A1T-14  the module docstring lists every check the gate judges (drv included) and no longer says max_slew / max_cap
        are "printed for information only" (only max_fanout is information).
A1T-16  product mode (--product): the product G-B wrapper also judges
          harden_exit    the harden exit code (--harden-rc): 0 PASS, anything else FAIL, not given UNVERIFIED
                         (a failed harden still writes a complete metrics.json: spike receipt (b), flow exit 1);
          setup_corners  resolved.json (--resolved) has SETUP_VIOLATION_CORNERS == ["*"] exactly; not given
                         UNVERIFIED; unreadable, missing key or any other value FAIL;
        and reports, not gates, the gds wall clock against 6 h (--gds-wall-s; v1 G-B "gds 墙钟与 6 h 比较") and the IR
        drop and power metrics (v1 G-B "IR、功耗只报告"). Real resolved files: the spike h1 positive run
        (SETUP_VIOLATION_CORNERS null, flow exit 0) and its negative control (b) (["*"], flow exit 1), committed in
        docs/plans/p0-3-spike-campaign-20260928/{pos,gbneg-b}/final/resolved.json.
Named exceptions (both modes, a tightening): the E1 line's box count must not exceed the bound it states, and the E3
        line must report 0 markers outside the macro boxes (frozen E3 bound); in product mode the E1 bound itself must
        be at most the frozen 64 (tt/harden/config.json, NAMED EXCEPTION E1).
A1T-18  judge-level negative controls on the h1 artifacts (docs/plans/p0-3-spike-campaign-20260928): the unedited
        positive run passes; a single-corner violation in its metrics.json fails 'timing' (setup, slow) or 'drv'
        (max_cap, fast); an overlap count above the bound fails 'exceptions', both with the real report (count binding)
        and with a report that states the larger count against bound 16 yet claims PASS. Each control edits exactly one
        thing; the recovery/removal report is re-bound to the edited metrics (metrics_sha256) so only the target check
        can fail.
usage: tools/hostguard/hostguard.sh python3 tools/gates/tests/test_gate_b_product.py
       GATE_B_UNDER_TEST=<path> runs the cases against another copy of gate_b.py."""
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
GATES = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(GATES))
FIX = os.path.join(HERE, "fixtures")
SUT = os.environ.get("GATE_B_UNDER_TEST", os.path.join(GATES, "gate_b.py"))
H1 = os.path.join(REPO, "docs", "plans", "p0-3-spike-campaign-20260928")
RES_NULL = os.path.join(H1, "pos", "final", "resolved.json")       # SETUP_VIOLATION_CORNERS null
RES_STAR = os.path.join(H1, "gbneg-b", "final", "resolved.json")   # SETUP_VIOLATION_CORNERS ["*"]
CORNERS = ("nom_fast_1p32V_m40C", "nom_slow_1p08V_125C", "nom_typ_1p20V_25C")
DRV_KEYS = [f"design__max_{k}_violation__count__corner:{c}" for k in ("slew", "cap") for c in CORNERS]
# The step list of the product job as R0 ran it (docs/plans/w6-f2/raw/r0-20261201T060429Z.txt, HJ SUMMARY steps=[...]). Since
# W6-F1d item 2 (2026-12-02, ruling W6-33 (2)) product mode needs the job's step list (--job-steps); the cases that expect a
# product PASS get this list as one more input, their expectations unchanged.
R0_STEPS = "prep pdnpos pdnneg gds pdnlog gltest precheck overlap rr rtree gate density ir pack row2d summary"

_spec = importlib.util.spec_from_file_location("gate_b_under_test", SUT)
gate_b = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gate_b)


def sha256_file(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="gate_b_product_test_")
        for name in ("iter1",):
            shutil.copytree(os.path.join(FIX, name), os.path.join(self.tmp, name))
        self.n = 0

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def path(self, *p):
        return os.path.join(self.tmp, *p)

    def new(self, suffix, text):
        self.n += 1
        p = self.path(f"f{self.n}{suffix}")
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        return p

    def edit_metrics(self, run, set_=None):
        p = self.path(run, "final", "metrics.json")
        with open(p) as f:
            m = json.load(f)
        m.update(set_ or {})
        with open(p, "w") as f:
            json.dump(m, f)

    def rr_bound(self, run, template):
        with open(template) as f:
            d = json.load(f)
        d["metrics_sha256"] = sha256_file(self.path(run, "final", "metrics.json"))
        return self.new(".json", json.dumps(d))

    def iter1_full(self, **kw):
        """iter1 with max_slew/max_cap zeroed (as test_gate_b.KnownGood) and every P0 input."""
        self.edit_metrics("iter1", {k: 0 for k in DRV_KEYS})
        args = dict(precheck=self.path("iter1", "precheck-results.md"), exceptions=self.path("iter1", "exceptions.txt"),
                    rr=self.rr_bound("iter1", os.path.join(FIX, "rr-clean.json")))
        if kw.get("product") and "job_steps" not in kw:
            args["job_steps"] = R0_STEPS      # W6-F1d item 2: product mode needs the job's step list (input only)
        args.update(kw)
        return gate_b.evaluate(self.path("iter1"), **args)

    def assertVerdict(self, res, verdict, check=None, check_status=None):
        self.assertEqual(res.verdict, verdict, res.report())
        if check is not None:
            self.assertEqual(res.status(check), check_status or verdict, res.report())


class Docstring(unittest.TestCase):
    """A1T-14."""

    def checks_section(self):
        doc = gate_b.__doc__
        a = doc.index("Checks")
        return doc[a:]

    def test_every_judged_check_is_listed(self):
        sec = self.checks_section()
        for name in tuple(gate_b.ORDER) + tuple(gate_b.PRODUCT_ORDER):
            self.assertRegex(sec, r"(?m)^  " + re.escape(name) + r"\s", name)

    def test_drv_described_as_gated(self):
        sec = self.checks_section()
        m = re.search(r"(?m)^  drv\s+(.*(?:\n {4,}.*)*)", sec)
        self.assertIsNotNone(m)
        self.assertIn("max_slew", m.group(1))
        self.assertIn("max_cap", m.group(1))
        self.assertIn("== 0", m.group(1))

    def test_no_information_only_claim_for_slew_and_cap(self):
        doc = gate_b.__doc__
        self.assertNotRegex(doc, r"max_slew\s*/\s*max_cap\s*/\s*max_fanout per corner are printed for information only")
        self.assertRegex(doc, r"max_fanout[^.]*(reported|information)")

    def test_info_line_matches(self):
        mx = gate_b.Metrics({})
        text = "\n".join(gate_b.info_lines(mx))
        self.assertNotIn("not checked by this script: harden exit code", text)


class ProductMode(Base):
    """A1T-16."""

    def test_product_good(self):
        res = self.iter1_full(product=True, harden_rc=0, resolved=RES_STAR, gds_wall_s=4410)
        self.assertVerdict(res, "PASS")
        self.assertEqual(res.status("harden_exit"), "PASS")
        self.assertEqual(res.status("setup_corners"), "PASS")

    def test_product_without_inputs_is_unverified(self):
        # expectation corrected 2026-12-02 (W6-F1c item 5, ruling W6-30; blind cases W6-E B05/B12 measured `G-B
        # UNVERIFIED`, exit 2, which README section 6 does not have): the checks stay UNVERIFIED, the product verdict
        # with an UNVERIFIED check is FAIL (fail-closed); was assertVerdict(res, "UNVERIFIED", "harden_exit")
        res = self.iter1_full(product=True)
        self.assertVerdict(res, "FAIL", "harden_exit", "UNVERIFIED")
        self.assertEqual(res.status("setup_corners"), "UNVERIFIED")

    def test_harden_rc_1_fails(self):
        self.assertVerdict(self.iter1_full(product=True, harden_rc=1, resolved=RES_STAR), "FAIL", "harden_exit")

    def test_harden_rc_124_fails(self):
        self.assertVerdict(self.iter1_full(product=True, harden_rc=124, resolved=RES_STAR), "FAIL", "harden_exit")

    def test_harden_rc_not_int_fails(self):
        for v in ("0", 0.0, True, -0.5):
            self.assertVerdict(self.iter1_full(product=True, harden_rc=v, resolved=RES_STAR), "FAIL", "harden_exit")

    def test_resolved_null_fails(self):
        res = self.iter1_full(product=True, harden_rc=0, resolved=RES_NULL)
        self.assertVerdict(res, "FAIL", "setup_corners")
        self.assertIn("SETUP_VIOLATION_CORNERS", res.detail("setup_corners"))

    def test_resolved_typ_only_fails(self):
        d = json.load(open(RES_STAR))
        d["SETUP_VIOLATION_CORNERS"] = ["*typ*"]
        self.assertVerdict(self.iter1_full(product=True, harden_rc=0, resolved=self.new(".json", json.dumps(d))),
                           "FAIL", "setup_corners")

    def test_resolved_star_plus_more_fails(self):
        d = json.load(open(RES_STAR))
        d["SETUP_VIOLATION_CORNERS"] = ["*", "*typ*"]
        self.assertVerdict(self.iter1_full(product=True, harden_rc=0, resolved=self.new(".json", json.dumps(d))),
                           "FAIL", "setup_corners")

    def test_resolved_string_star_fails(self):
        d = json.load(open(RES_STAR))
        d["SETUP_VIOLATION_CORNERS"] = "*"
        self.assertVerdict(self.iter1_full(product=True, harden_rc=0, resolved=self.new(".json", json.dumps(d))),
                           "FAIL", "setup_corners")

    def test_resolved_key_missing_fails(self):
        d = json.load(open(RES_STAR))
        del d["SETUP_VIOLATION_CORNERS"]
        self.assertVerdict(self.iter1_full(product=True, harden_rc=0, resolved=self.new(".json", json.dumps(d))),
                           "FAIL", "setup_corners")

    def test_resolved_unreadable_or_corrupt_fails(self):
        self.assertVerdict(self.iter1_full(product=True, harden_rc=0, resolved=self.path("nope.json")),
                           "FAIL", "setup_corners")
        self.assertVerdict(self.iter1_full(product=True, harden_rc=0, resolved=self.new(".json", "{")),
                           "FAIL", "setup_corners")

    def test_gds_wall_and_ir_are_reported_not_gated(self):
        res = self.iter1_full(product=True, harden_rc=0, resolved=RES_STAR, gds_wall_s=30000)
        self.assertVerdict(res, "PASS")
        rep = res.report()
        self.assertRegex(rep, r"gds wall clock 30000 s vs 6 h \(21600 s\): OVER \(reported, not gated")
        self.assertIn("ir__drop__worst", rep)
        res = self.iter1_full(product=True, harden_rc=0, resolved=RES_STAR, gds_wall_s=4410)
        self.assertRegex(res.report(), r"gds wall clock 4410 s vs 6 h \(21600 s\): within")
        res = self.iter1_full(product=True, harden_rc=0, resolved=RES_STAR)
        self.assertRegex(res.report(), r"gds wall clock: not given")

    def test_product_e1_bound_above_frozen_64_fails(self):
        t = open(self.path("iter1", "exceptions.txt")).read().replace("(bound 64)", "(bound 65)")
        self.assertIn("(bound 65)", t)
        res = self.iter1_full(product=True, harden_rc=0, resolved=RES_STAR, exceptions=self.new(".txt", t))
        self.assertVerdict(res, "FAIL", "exceptions")
        # the same report outside product mode: the stated bound is not the product's, only N <= bound is judged
        self.assertEqual(self.iter1_full(exceptions=self.new(".txt", t)).status("exceptions"), "PASS")

    def test_non_product_mode_unchanged(self):
        res = self.iter1_full()
        self.assertVerdict(res, "PASS")
        self.assertEqual([c.name for c in res.checks], list(gate_b.ORDER))

    def test_metrics_unreadable_product_checks_fail(self):
        os.remove(self.path("iter1", "final", "metrics.json"))
        res = gate_b.evaluate(self.path("iter1"), product=True, harden_rc=0, resolved=RES_STAR)
        self.assertEqual(res.verdict, "FAIL")
        self.assertEqual(res.status("harden_exit"), "FAIL")


class ExceptionsBounds(Base):
    def test_e1_count_above_stated_bound_fails(self):
        t = open(self.path("iter1", "exceptions.txt")).read().replace("(bound 64)", "(bound 41)")
        res = self.iter1_full(exceptions=self.new(".txt", t))
        self.assertVerdict(res, "FAIL", "exceptions")
        self.assertIn("42 > bound 41", res.detail("exceptions"))

    def test_e1_line_without_bound_fails(self):
        t = open(self.path("iter1", "exceptions.txt")).read().replace(" (bound 64)", "")
        self.assertVerdict(self.iter1_full(exceptions=self.new(".txt", t)), "FAIL", "exceptions")

    def test_e3_markers_outside_fail(self):
        t = open(self.path("iter1", "exceptions.txt")).read()
        t2 = re.sub(r"\}, 0 outside", "}, 3 outside", t)
        self.assertNotEqual(t, t2)
        res = self.iter1_full(exceptions=self.new(".txt", t2))
        self.assertVerdict(res, "FAIL", "exceptions")
        self.assertIn("outside", res.detail("exceptions"))


class Cli(Base):
    def cli(self, *args):
        return subprocess.run([sys.executable, SUT, *args], capture_output=True, text=True, timeout=120)

    def test_product_cli(self):
        self.edit_metrics("iter1", {k: 0 for k in DRV_KEYS})
        d = self.path("iter1")
        base = [d, "--precheck", os.path.join(d, "precheck-results.md"), "--exceptions", os.path.join(d, "exceptions.txt"),
                "--recovery-removal", self.rr_bound("iter1", os.path.join(FIX, "rr-clean.json"))]
        r = self.cli(*base, "--product", "--harden-rc", "0", "--resolved", RES_STAR, "--gds-wall-s", "4410",
                     "--job-steps", R0_STEPS)      # W6-F1d item 2: one more product input, expectation unchanged
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("G-B PASS", r.stdout)
        r = self.cli(*base, "--product")      # corrected 2026-12-02 (W6-F1c item 5, ruling W6-30): was exit 2, G-B UNVERIFIED
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(r.stdout.strip().splitlines()[-1], "G-B FAIL", r.stdout)
        r = self.cli(*base, "--product", "--harden-rc", "1", "--resolved", RES_STAR)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("G-B FAIL", r.stdout)
        r = self.cli(*base, "--harden-rc", "0")      # product inputs without --product: refused (usage)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)


class ProductUnverifiedFails(Base):
    """W6-F1c item 5 (2026-12-02, ruling W6-30; written before the change; blind cases W6-E B05, B12): in product mode
    a check left UNVERIFIED (an input not given) makes the overall verdict FAIL, exit 1, last line `G-B FAIL` (fail-closed;
    README section 6 has only `G-B PASS|FAIL` and gives exit 2 to usage); the check itself stays `[UNVERIFIED]`. Outside
    product mode the overall verdict with an UNVERIFIED check stays `G-B UNVERIFIED`, exit 2 (test_gate_b.py)."""

    def cli(self, *args):
        return subprocess.run([sys.executable, SUT, *args], capture_output=True, text=True, timeout=120)

    def test_no_harden_rc(self):
        res = self.iter1_full(product=True, resolved=RES_STAR, gds_wall_s=4410)
        self.assertVerdict(res, "FAIL", "harden_exit", "UNVERIFIED")
        self.assertEqual(res.report().splitlines()[-1], "G-B FAIL")

    def test_no_resolved(self):
        res = self.iter1_full(product=True, harden_rc=0, gds_wall_s=4410)
        self.assertVerdict(res, "FAIL", "setup_corners", "UNVERIFIED")

    def test_no_precheck(self):
        res = self.iter1_full(product=True, harden_rc=0, resolved=RES_STAR, precheck=None)
        self.assertVerdict(res, "FAIL", "precheck", "UNVERIFIED")

    def test_no_recovery_removal(self):
        res = self.iter1_full(product=True, harden_rc=0, resolved=RES_STAR, rr=None)
        self.assertVerdict(res, "FAIL", "recovery_removal", "UNVERIFIED")

    def test_without_product_unverified_unchanged(self):
        res = self.iter1_full(precheck=None)
        self.assertVerdict(res, "UNVERIFIED", "precheck")

    def cli_case(self, *product_args):
        self.edit_metrics("iter1", {k: 0 for k in DRV_KEYS})
        d = self.path("iter1")
        r = self.cli(d, "--precheck", os.path.join(d, "precheck-results.md"), "--exceptions",
                     os.path.join(d, "exceptions.txt"), "--recovery-removal",
                     self.rr_bound("iter1", os.path.join(FIX, "rr-clean.json")), "--product", *product_args)
        lines = [l for l in r.stdout.splitlines() if l.strip()]
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(lines[-1], "G-B FAIL", r.stdout)
        self.assertEqual([l for l in lines if re.match(r"^G-B (PASS|FAIL|UNVERIFIED)$", l)], ["G-B FAIL"], r.stdout)
        return lines

    def test_cli_b05_no_harden_rc(self):
        lines = self.cli_case("--resolved", RES_STAR, "--gds-wall-s", "4410")
        self.assertTrue(any(re.match(r"^\[UNVERIFIED *\] harden_exit$", l) for l in lines), lines)

    def test_cli_b12_no_resolved(self):
        lines = self.cli_case("--harden-rc", "0", "--gds-wall-s", "4410")
        self.assertTrue(any(re.match(r"^\[UNVERIFIED *\] setup_corners$", l) for l in lines), lines)


class JobSteps(Base):
    """W6-F1d item 2 (2026-12-02, ruling W6-33 (2); written before the change; blind cases W6-E part 3 K02-K04 and its
    note on bm1): the product G-B verdict comes from one job that checked its staged tree (prep, which re-checks the
    design ID by the READ rule) and compared the identity-walk copy of the ID on the run's netlist (gltest; README
    section 9: "A job run without gltest (or glself) does not compare the walk copy"; ruling W6-31 (4): the A3 step list
    carries gltest). Product mode therefore judges the job's step list (--job-steps "STEP ...", as harden-job.sh got
    it): check job_steps PASS only if prep is the first step, gds and gltest each occur exactly once and gltest comes
    after gds, every step a name [a-z0-9]+; otherwise FAIL; not given: UNVERIFIED (so the product verdict FAILs)."""

    def cli(self, *args):
        return subprocess.run([sys.executable, SUT, *args], capture_output=True, text=True, timeout=120)

    def steps(self, text):
        return self.iter1_full(product=True, harden_rc=0, resolved=RES_STAR, gds_wall_s=4410, job_steps=text)

    def test_r0_step_list_passes(self):
        res = self.steps(R0_STEPS)
        self.assertVerdict(res, "PASS", "job_steps")
        self.assertIn("job_steps", gate_b.PRODUCT_ORDER)

    def test_without_gltest_fails(self):
        self.assertVerdict(self.steps(R0_STEPS.replace(" gltest", "")), "FAIL", "job_steps")

    def test_without_prep_fails(self):
        self.assertVerdict(self.steps(R0_STEPS.replace("prep ", "")), "FAIL", "job_steps")

    def test_without_gds_fails(self):
        self.assertVerdict(self.steps("prep gltest precheck gate"), "FAIL", "job_steps")

    def test_prep_not_first_fails(self):
        self.assertVerdict(self.steps("pdnpos prep pdnneg gds gltest gate"), "FAIL", "job_steps")

    def test_gltest_before_gds_fails(self):
        self.assertVerdict(self.steps("prep pdnpos pdnneg gltest gds gate"), "FAIL", "job_steps")

    def test_gds_twice_fails(self):
        self.assertVerdict(self.steps("prep gds gltest gds gate"), "FAIL", "job_steps")

    def test_gltest_twice_fails(self):
        self.assertVerdict(self.steps("prep gds gltest gate gltest"), "FAIL", "job_steps")

    def test_prep_twice_fails(self):
        self.assertVerdict(self.steps("prep gds gltest prep gate"), "FAIL", "job_steps")

    def test_bad_step_name_fails(self):
        for text in ("prep gds gltest Gate", "prep gds gltest gate;rm", "prep,gds,gltest"):
            self.assertVerdict(self.steps(text), "FAIL", "job_steps")

    def test_empty_fails(self):
        self.assertVerdict(self.steps(""), "FAIL", "job_steps")
        self.assertVerdict(self.steps("   "), "FAIL", "job_steps")

    def test_not_given_is_unverified_and_fails(self):
        self.edit_metrics("iter1", {k: 0 for k in DRV_KEYS})   # as iter1_full: only job_steps may be left
        res = gate_b.evaluate(self.path("iter1"), precheck=self.path("iter1", "precheck-results.md"),
                              exceptions=self.path("iter1", "exceptions.txt"),
                              rr=self.rr_bound("iter1", os.path.join(FIX, "rr-clean.json")), product=True, harden_rc=0,
                              resolved=RES_STAR)
        self.assertVerdict(res, "FAIL", "job_steps", "UNVERIFIED")
        self.assertEqual([c.name for c in res.checks if c.status != "PASS"], ["job_steps"], res.report())

    def test_glself_does_not_replace_gltest(self):
        self.assertVerdict(self.steps("prep pdnpos pdnneg gds glself gate"), "FAIL", "job_steps")

    def cli_base(self):
        self.edit_metrics("iter1", {k: 0 for k in DRV_KEYS})
        d = self.path("iter1")
        return [d, "--precheck", os.path.join(d, "precheck-results.md"), "--exceptions", os.path.join(d, "exceptions.txt"),
                "--recovery-removal", self.rr_bound("iter1", os.path.join(FIX, "rr-clean.json")), "--harden-rc", "0",
                "--resolved", RES_STAR]

    def test_cli_without_gltest(self):
        r = self.cli(*self.cli_base(), "--product", "--job-steps", R0_STEPS.replace(" gltest", ""))
        lines = [l for l in r.stdout.splitlines() if l.strip()]
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(lines[-1], "G-B FAIL", r.stdout)
        self.assertTrue(any(re.match(r"^\[FAIL *\] job_steps$", l) for l in lines), lines)

    def test_cli_r0_list_passes(self):
        r = self.cli(*self.cli_base(), "--product", "--job-steps", R0_STEPS)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.strip().splitlines()[-1], "G-B PASS", r.stdout)
        self.assertTrue(any(re.match(r"^\[PASS *\] job_steps$", l) for l in r.stdout.splitlines()), r.stdout)

    def test_cli_not_given(self):
        r = self.cli(*self.cli_base(), "--product")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertTrue(any(re.match(r"^\[UNVERIFIED *\] job_steps$", l) for l in r.stdout.splitlines()), r.stdout)
        self.assertEqual(r.stdout.strip().splitlines()[-1], "G-B FAIL", r.stdout)

    def test_cli_job_steps_needs_product(self):
        d = self.path("iter1")
        r = self.cli(d, "--job-steps", R0_STEPS)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("usage:", r.stderr)
        self.assertNotRegex(r.stdout, r"(?m)^G-B ")


class H1Controls(unittest.TestCase):
    """A1T-18: judge-level negative controls on the spike h1 artifacts."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="gate_b_h1_")
        self.run = os.path.join(self.tmp, "pos")
        os.makedirs(os.path.join(self.run, "final"))
        shutil.copy(os.path.join(H1, "pos", "final", "metrics.json"), os.path.join(self.run, "final", "metrics.json"))
        self.exc = os.path.join(H1, "logs", "h1-exceptions.txt")
        self.pre = os.path.join(H1, "logs", "h1-precheck-results.md")
        self.n = 0

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def rr(self):
        """the real h1 rr report, re-bound to the (possibly edited) metrics.json"""
        d = json.load(open(os.path.join(H1, "logs", "h1-rr.json")))
        d["metrics_sha256"] = sha256_file(os.path.join(self.run, "final", "metrics.json"))
        self.n += 1
        p = os.path.join(self.tmp, f"rr{self.n}.json")
        json.dump(d, open(p, "w"))
        return p

    def edit(self, **kv):
        p = os.path.join(self.run, "final", "metrics.json")
        m = json.load(open(p))
        for k, v in kv.items():
            self.assertIn(k.replace("__C_", ":"), m)
            m[k.replace("__C_", ":")] = v
        json.dump(m, open(p, "w"))

    def gate(self, exceptions=None):
        return gate_b.evaluate(self.run, precheck=self.pre, exceptions=exceptions or self.exc, rr=self.rr())

    def only_failed(self, res):
        return sorted(c.name for c in res.checks if c.status != "PASS")

    def test_h1_unedited_passes(self):
        self.assertEqual(sha256_file(os.path.join(self.run, "final", "metrics.json")),
                         json.load(open(os.path.join(H1, "logs", "h1-rr.json")))["metrics_sha256"])
        res = self.gate()
        self.assertEqual(res.verdict, "PASS", res.report())

    def test_single_corner_setup_violation_fails_timing(self):
        self.edit(**{"timing__setup_vio__count__corner__C_nom_slow_1p08V_125C": 1,
                     "timing__setup__ws__corner__C_nom_slow_1p08V_125C": -0.05})
        res = self.gate()
        self.assertEqual(res.verdict, "FAIL", res.report())
        self.assertEqual(self.only_failed(res), ["timing"], res.report())

    def test_single_corner_max_cap_fails_drv(self):
        self.edit(**{"design__max_cap_violation__count__corner__C_nom_fast_1p32V_m40C": 1})
        res = self.gate()
        self.assertEqual(res.verdict, "FAIL", res.report())
        self.assertEqual(self.only_failed(res), ["drv"], res.report())

    def test_overlap_above_bound_with_real_report_fails_exceptions(self):
        self.edit(magic__illegal_overlap__count=17)
        res = self.gate()
        self.assertEqual(res.verdict, "FAIL", res.report())
        self.assertEqual(self.only_failed(res), ["exceptions"], res.report())

    def test_overlap_above_bound_with_consistent_report_fails_exceptions(self):
        self.edit(magic__illegal_overlap__count=17)
        t = open(self.exc).read().replace("E1: 10 boxes (bound 16)", "E1: 17 boxes (bound 16)")
        self.assertIn("E1: 17 boxes (bound 16)", t)
        p = os.path.join(self.tmp, "exc17.txt")
        open(p, "w").write(t)
        res = self.gate(exceptions=p)
        self.assertEqual(res.verdict, "FAIL", res.report())
        self.assertEqual(self.only_failed(res), ["exceptions"], res.report())
        self.assertIn("17 > bound 16", res.detail("exceptions"))


if __name__ == "__main__":
    unittest.main()

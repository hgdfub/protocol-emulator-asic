#!/usr/bin/env python3
"""Tests of test/w3g/w3g.py, the W3-G summary helper (W3 plan row W3-G, decision 19): the step segments the
in-container script parts.sh prints, the bm-run line, each part's verdict against the expected results of the
accepted receipts, the RS-1 report check and the final table. Expected values are derived in the comments from the
formats of the receipts named in w3g.py, not from running the helper.
Run: PYTHONDONTWRITEBYTECODE=1 python3 test/w3g/tests/test_w3g.py
     W3G_IMPL=test/w3g/tests/stubs python3 ... runs the same tests against the stub (the red run).
"""
import json
import os
import pathlib
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
if os.environ.get("W3G_IMPL"):
    sys.path.insert(0, os.environ["W3G_IMPL"])
import w3g  # noqa: E402

BM = "bm-run: container rc=0 lock_wait_s=12 wall_s=345 image=sha256:abc name=w3g-model-x"


def step(name, body, rc=0):
    return f"=== W3G STEP {name} utc 2026-11-15 20:00:00\n{body}\n=== W3G END {name} rc={rc}\n"


MODEL_OK = step("model-build", "dune exit=0") + step("model-tests", "PASS a\nPASS b\nSUMMARY: 497 tests, 497 passed, 0 failed")


class Parse(unittest.TestCase):
    def test_segments(self):
        seg = w3g.segments("noise\n" + MODEL_OK + "tail\n")
        self.assertEqual(sorted(seg), ["model-build", "model-tests"])
        self.assertEqual(seg["model-tests"]["rc"], 0)
        self.assertEqual(seg["model-tests"]["lines"], ["PASS a", "PASS b", "SUMMARY: 497 tests, 497 passed, 0 failed"])

    def test_segment_without_end_has_no_rc(self):
        seg = w3g.segments("=== W3G STEP x utc t\nhalf\n")
        self.assertEqual(seg.get("x"), {"lines": ["half"], "rc": None})

    def test_bm_line(self):
        self.assertEqual(w3g.bm_line("a\n" + BM + "\n"), {"rc": 0, "lock_wait_s": 12, "wall_s": 345,
                                                          "image": "sha256:abc", "name": "w3g-model-x"})
        self.assertIsNone(w3g.bm_line("no line here"))


class Judge(unittest.TestCase):
    def test_model_pass(self):
        self.assertEqual(w3g.judge("model", MODEL_OK + BM, None), [])

    def test_model_wrong_count(self):
        t = MODEL_OK.replace("497 passed, 0 failed", "496 passed, 1 failed") + BM
        self.assertTrue(any("model-tests" in f for f in w3g.judge("model", t, None)))

    def test_model_older_suite_rejected(self):
        # the model suite has 497 tests: 485 of delivery 9 (model/delivery9.txt, model/ = 763ce688, merged in eabc666)
        # + 12 in model/test/t_d10.ml (W6-M1 delivery 10, commit 02744004d), 497 passed in W3-G run
        # docs/plans/w9/qd/raw/w3g-20261218060711 (W9-QD-Q1 (a)); a passing run of an older suite (delivery 6: 457,
        # delivery 7: 459, delivery 8: 470, delivery 9: 485) must not pass (2026-11-23, ruling 90; 457 and 459 since
        # 2026-11-19, ruling 8; 485 since W9-QD-Q1 (a))
        for n in (457, 459, 470, 485):
            t = MODEL_OK.replace("497 tests, 497 passed", f"{n} tests, {n} passed") + BM
            self.assertTrue(any("model-tests" in f for f in w3g.judge("model", t, None)), n)

    def test_ditto_python_count(self):
        # ditto Python tests (tools/ditto/test/test_encode.py): 52 since the W7-R4M encoder chain tests (commit
        # 4c715790f, "SUMMARY 52 tests"); 52 passed in docs/plans/w9/qd/raw/w3g-20261218060711 (W9-QD-Q1 (a)); the
        # older 36-test suite must not pass; the OCaml count (100) is unchanged
        exp = w3g.EXPECT["tools"]["ditto-tests"]
        good = ["SUMMARY: 100 tests, 100 passed, 0 failed", "SUMMARY: 52 tests, 52 passed, 0 failed"]
        self.assertEqual(w3g.step_findings("ditto-tests", {"lines": good, "rc": 0}, exp), [])
        for n in (36, 51, 53):
            bad = [good[0], f"SUMMARY: {n} tests, {n} passed, 0 failed"]
            self.assertTrue(w3g.step_findings("ditto-tests", {"lines": bad, "rc": 0}, exp), n)

    def test_wp8b_runs(self):
        # the WP8b G-C list runs 119: 114 of the WP8b receipt + 5 rows of W9-Q28R (commit eafd45022:
        # W-04.9E1.{1M.p20,1M.p25,3M.p20}.d8p, W-06.8N1.9k6.p20.ex2in/ex2out); 119/119 in
        # docs/plans/w9/qd/raw/w3g-20261218060711 (W9-QD-Q1 (a)); 114 must not pass; 40 and 62 unchanged
        exp = w3g.EXPECT["wp8b"]["wp8b"]
        good = ["ca rc=0", "test_hygiene rc=0", "mutants_hygiene rc=0", "runs: 119, PASS 119, FAIL 0; wall 1 s",
                "runs: 40, PASS 40, FAIL 0; wall 1 s", "runs: 62, PASS 62, FAIL 0; wall 1 s", "count_table rc=0"]
        self.assertEqual(w3g.step_findings("wp8b", {"lines": good, "rc": 0}, exp), [])
        for n in (114, 118, 120):
            bad = [l.replace("119", str(n)) for l in good]
            self.assertTrue(w3g.step_findings("wp8b", {"lines": bad, "rc": 0}, exp), n)

    def test_step_rc_and_missing_step(self):
        t = MODEL_OK.replace("END model-tests rc=0", "END model-tests rc=1") + BM
        self.assertTrue(any("rc=1" in f for f in w3g.judge("model", t, None)))
        t = step("model-build", "dune exit=0") + BM
        self.assertTrue(any("model-tests" in f and "missing" in f for f in w3g.judge("model", t, None)))

    def test_bm_run_rc_and_missing_line(self):
        self.assertTrue(any("bm-run" in f for f in w3g.judge("model", MODEL_OK + BM.replace("rc=0", "rc=1"), None)))
        self.assertTrue(any("bm-run" in f for f in w3g.judge("model", MODEL_OK, None)))

    def test_forbidden_line(self):
        # ledger_check: every entry OK; a MISMATCH line is a failure even with the step's rc 0
        body = "OK a: spec-derived\nSUMMARY {}"
        self.assertEqual(w3g.step_findings("ledger", {"lines": body.splitlines(), "rc": 0},
                                           {"must": [r"^SUMMARY "], "forbid": [r"^MISMATCH "]}), [])
        bad = {"lines": (body + "\nMISMATCH b: declared x").splitlines(), "rc": 0}
        self.assertTrue(w3g.step_findings("ledger", bad, {"must": [r"^SUMMARY "], "forbid": [r"^MISMATCH "]}))

    def test_unexpected_judge_file(self):
        # a test file of test/judges/tests that the expectation does not list is a finding (its count must be added
        # from a receipt), not silently skipped
        t = "".join(step(f"judges-{k}", f"Ran {n} tests in 0.1s\nOK") for k, n in w3g.JUDGE_FILES.items())
        t += step("judges-test_new", "Ran 3 tests in 0.1s\nOK")
        f = w3g.judge("judges", t + BM, None)
        self.assertTrue(any("test_new" in x and "expectation" in x for x in f), f)
        self.assertFalse(any(x.startswith("judges-test_vcd1") for x in f), f)

    def test_count(self):
        # the BLS tests: exactly 26 PASS lines (22 of green-final-and-mutants.txt plus e0, e1, e2a, e2 of the
        # canonical-encoding fix, docs/plans/w3-cal-ch2/bls/fix-green.txt), ALL PASS, no FAIL line
        exp = w3g.EXPECT.get("drand", {}).get("verify-bls-tests", {})
        good = {"lines": [f"PASS t{k}" for k in range(26)] + ["ALL PASS"], "rc": 0}
        self.assertEqual(w3g.step_findings("verify-bls-tests", good, exp), [])
        fewer = {"lines": good["lines"][1:], "rc": 0}
        self.assertTrue(w3g.step_findings("verify-bls-tests", fewer, exp))
        more = {"lines": ["PASS extra"] + good["lines"], "rc": 0}
        self.assertTrue(w3g.step_findings("verify-bls-tests", more, exp))

    def test_not_configured(self):
        f = w3g.step_findings("cal-batch1", {"lines": ["NOT CONFIGURED: W3G_CAL1_CASES"], "rc": 2},
                              {"must": [r"^summary: 150 agree, 0 disagree$"]})
        self.assertTrue(any("NOT CONFIGURED" in x for x in f))

    def test_every_part_has_expectations(self):
        self.assertEqual(list(w3g.PARTS), ["model", "tools", "drand", "judges", "usb", "wp8b", "w3p", "wp8a", "rs1"])
        for p in w3g.PARTS:
            self.assertTrue(w3g.EXPECT[p], p)


SEED1 = "87436e0e9b1485229c7ca364a8a49e4546e70fade54152f8131857c3f84facfe"   # SHA-256 of the development text 1


def report(**over):
    s = {"setting": "G00", "programs": 50, "rejected": 0, "selffed_divergences": 0, "selffed_not_ok": 0,
         "out_missed": 0, "out_report_set_differs": 0, "in_false_reports": 0, "errors": 0, "vcheck_failed": 0,
         "latch_inconsistent": 0, "oracle_disagrees": 0, "od_false_reports": 0, "od_errors": 0, "unjudged": 2}
    sets = [dict(s, setting=x) for x in w3g.RS1_SETTINGS]
    r = {"seed": SEED1, "settings": sets, "settings_run": list(w3g.RS1_SETTINGS)}
    for k, v in over.items():
        r[k] = v
    return r


class Rs1(unittest.TestCase):
    def test_all_zero(self):
        self.assertEqual(len(w3g.RS1_SETTINGS), 19)
        self.assertEqual(w3g.rs1_findings(report()), [])

    def test_a_failure_counter(self):
        self.assertEqual(len(w3g.RS1_SETTINGS), 19)
        r = report()
        r["settings"][3]["out_missed"] = 1
        self.assertTrue(any("U3M50" in f and "out_missed" in f for f in w3g.rs1_findings(r)))

    def test_quota_seed_and_settings(self):
        self.assertEqual(len(w3g.RS1_SETTINGS), 19)
        r = report()
        r["settings"][0]["programs"] = 49
        self.assertTrue(any("programs" in f for f in w3g.rs1_findings(r)))
        self.assertTrue(w3g.rs1_findings(report(seed="00" * 32)))
        r = report()
        del r["settings"][-1]
        self.assertTrue(any("SPIs40" in f for f in w3g.rs1_findings(r)))

    def test_judge_reads_the_report(self):
        self.assertEqual(len(w3g.RS1_SETTINGS), 19)
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / "out" / "rs1"
            p.mkdir(parents=True)
            (p / "report.json").write_text(json.dumps(report()))
            t = step("rs1-build", "dune exit=0") + step("rs1-run", "elapsed 1000 s") + BM
            self.assertEqual(w3g.judge("rs1", t, pathlib.Path(d)), [])
            r = report()
            r["settings"][0]["in_false_reports"] = 2
            (p / "report.json").write_text(json.dumps(r))
            self.assertTrue(w3g.judge("rs1", t, pathlib.Path(d)))
            (p / "report.json").unlink()
            self.assertTrue(any("report.json" in f for f in w3g.judge("rs1", t, pathlib.Path(d))))


class CommittedRun(unittest.TestCase):
    # the W3-G run on 168d3518f (docs/plans/w9/qd/raw/w3g-20261218060711; every suite 0 failed): model, tools and wp8b
    # were FAIL only on the counts above, and pass with them
    RAW = HERE.parents[2] / "docs" / "plans" / "w9" / "qd" / "raw" / "w3g-20261218060711"

    def test_raw_parts_pass(self):
        for part in ("model", "tools", "wp8b"):
            text = (self.RAW / part / "output.txt").read_text(errors="replace")
            self.assertEqual(w3g.judge(part, text, None), [], part)


class Table(unittest.TestCase):
    def test_table_and_overall(self):
        rows = [{"part": "model", "result": "PASS", "wall_s": 120, "lock_wait_s": 3, "findings": []},
                {"part": "rs1", "result": "FAIL", "wall_s": 1000, "lock_wait_s": 0, "findings": ["G00: out_missed = 1"]}]
        text, ok = w3g.table(rows)
        self.assertFalse(ok)
        self.assertIn("model", text)
        self.assertIn("G00: out_missed = 1", text)
        self.assertTrue(any(l.split()[:3] == ["rs1", "FAIL", "1000"] for l in text.splitlines()))
        text, ok = w3g.table(rows[:1])
        self.assertTrue(ok)
        self.assertFalse(w3g.table([])[1])                 # nothing run is not a pass


if __name__ == "__main__":
    unittest.main()

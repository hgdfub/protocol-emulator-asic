# SPDX-License-Identifier: Apache-2.0
"""Tests for tools/gates/rr_sta.py (recovery/removal STA step, design v1 section 7 G-B).

Known-good inputs are real OpenSTA 2.7.0 output of tools/gates/rr_sta.tcl on the P0-2 probe iter2 run
(build host 2026-09-28, fixtures/rr/README); every known-bad input is a copy of a real log with exactly
one thing edited, named in the test. A bad input must never come out clean."""
import gzip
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
FIX = os.path.join(HERE, "fixtures", "rr", "probe-iter2")
sys.path.insert(0, GATES)
import rr_sta  # noqa: E402

CORNERS = ("nom_fast_1p32V_m40C", "nom_slow_1p08V_125C", "nom_typ_1p20V_25C")
SLOW, FAST, TYP = "nom_slow_1p08V_125C", "nom_fast_1p32V_m40C", "nom_typ_1p20V_25C"
TOP = "tt_um_hgdfub_protoemu"
N_ASYNC = 3265   # sg13cmos5l_dfrbpq_1 instances in the probe netlist (every one has RESET_B)


def log_text(name):
    with gzip.open(os.path.join(FIX, name + ".log.gz"), "rt", encoding="utf-8") as f:
        return f.read()


def metrics():
    with open(os.path.join(FIX, "metrics.json")) as f:
        return json.load(f)


def edit_once(text, old, new):
    assert text.count(old) == 1, (old, text.count(old))
    return text.replace(old, new)


class FakeRun:
    """A LibreLane run directory with the probe's real resolved.json, STAPostPNR state_in.json and
    metrics.json; the netlist / SDC / SPEF are empty placeholders (only their paths matter here)."""

    def __init__(self, tmp, libs_to_excerpt=False):
        self.dir = os.path.join(tmp, "runs", "wokwi")
        os.makedirs(os.path.join(self.dir, "55-openroad-stapostpnr"))
        for sub in ("nl", "sdc", "spef/nom"):
            os.makedirs(os.path.join(self.dir, "final", sub))
        with open(os.path.join(FIX, "resolved.json")) as f:
            cfg = json.load(f)
        if libs_to_excerpt:
            exc = os.path.join(FIX, "lib-excerpt.lib")
            cfg["CELL_LIBS"] = {c: [exc] for c in cfg["CELL_LIBS"]}
            for m in cfg["MACROS"].values():
                m["lib"] = {k: [exc] for k in m["lib"]}
        with open(os.path.join(self.dir, "resolved.json"), "w") as f:
            json.dump(cfg, f)
        shutil.copy(os.path.join(FIX, "stapostpnr-state_in.json"),
                    os.path.join(self.dir, "55-openroad-stapostpnr", "state_in.json"))
        shutil.copy(os.path.join(FIX, "metrics.json"), os.path.join(self.dir, "final", "metrics.json"))
        for rel in (f"final/nl/{TOP}.nl.v", f"final/sdc/{TOP}.sdc", f"final/spef/nom/{TOP}.nom.spef"):
            open(os.path.join(self.dir, rel), "w").close()


class Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="rr_sta_test_")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def logdir(self, names, edits=None):
        """names: {corner: fixture log name}; edits: {corner: fn(text) -> text}."""
        d = os.path.join(self.tmp, "rr")
        os.makedirs(d, exist_ok=True)
        for c, n in names.items():
            t = log_text(n)
            if edits and c in edits:
                t = edits[c](t)
            with open(os.path.join(d, c + ".log"), "w") as f:
                f.write(t)
        return d


# ------------------------------------------------------------------------------------------ liberty

class Liberty(unittest.TestCase):
    def test_excerpt_async_pins(self):
        with open(os.path.join(FIX, "lib-excerpt.lib")) as f:
            got = rr_sta.scan_liberty(f.read())
        self.assertEqual(sorted(got), [
            ("sg13cmos5l_dfrbpq_1", "RESET_B", "CLK"),
            ("sg13cmos5l_dlhr_1", "RESET_B", "GATE"),
            ("sg13cmos5l_sdfbbp_1", "RESET_B", "CLK"),
            ("sg13cmos5l_sdfbbp_1", "SET_B", "CLK"),
        ])

    def test_agrees_with_the_independent_capture_list(self):
        # nom_slow_1p08V_125C.async.txt was made on the build host by a separate awk scan of the full
        # slow liberty; restricted to the cells in the excerpt, the two must agree
        with open(os.path.join(FIX, "lib-excerpt.lib")) as f:
            got = set(rr_sta.scan_liberty(f.read()))
        with open(os.path.join(FIX, "nom_slow_1p08V_125C.async.txt")) as f:
            ref = {tuple(l.split()) for l in f if l.strip()}
        cells = {"sg13cmos5l_dfrbpq_1", "sg13cmos5l_dlhr_1", "sg13cmos5l_sdfbbp_1", "sg13cmos5l_buf_1", "sg13cmos5l_tiehi"}
        self.assertEqual(got, {r for r in ref if r[0] in cells})

    def test_removal_only_or_setup_is_not_async(self):
        text = ('library (x) { cell (a) { pin (R) { direction : input; timing () { related_pin : "CLK"; '
                'timing_type : setup_rising; } } } cell (b) { pin (R) { direction : input; timing () { '
                'timing_type : recovery_falling; related_pin : "CK"; } } } }')
        self.assertEqual(rr_sta.scan_liberty(text), [("b", "R", "CK")])


# ------------------------------------------------------------------------------------------ inputs

class Resolve(Tmp):
    def test_probe_run(self):
        run = FakeRun(self.tmp)
        r = rr_sta.resolve(run.dir)
        self.assertEqual(r["top"], TOP)
        self.assertEqual(r["corners"], list(CORNERS))
        self.assertEqual(r["nl"], os.path.join(run.dir, "final", "nl", f"{TOP}.nl.v"))
        self.assertEqual(r["sdc"], os.path.join(run.dir, "final", "sdc", f"{TOP}.sdc"))
        self.assertEqual(r["spef"][SLOW], os.path.join(run.dir, "final", "spef", "nom", f"{TOP}.nom.spef"))
        libs = [os.path.basename(p) for p in r["libs"][SLOW]]
        self.assertEqual(libs, ["sg13cmos5l_stdcell_slow_1p08V_125C.lib", "sg13cmos5l_io_slow_1p08V_3p0V_125C.lib",
                                "RM_IHPSG13_1P_256x16_c2_bm_bist_slow_1p08V_125C.lib",
                                "RM_IHPSG13_1P_512x16_c2_bm_bist_slow_1p08V_125C.lib"])
        self.assertEqual(os.path.basename(r["libs"][FAST][2]), "RM_IHPSG13_1P_256x16_c2_bm_bist_fast_1p32V_m55C.lib")
        self.assertEqual(r["tie_cells"], ["sg13cmos5l_tiehi", "sg13cmos5l_tielo"])
        self.assertEqual(r["clock_period"], 20)

    def test_missing_final_spef_is_an_error(self):
        run = FakeRun(self.tmp)
        os.remove(os.path.join(run.dir, "final", "spef", "nom", f"{TOP}.nom.spef"))
        with self.assertRaises(rr_sta.InputError):
            rr_sta.resolve(run.dir)

    def test_two_spef_patterns_for_one_corner_is_an_error(self):
        # added after mutation run 1 (a "none match" check survived an "exactly one" requirement)
        run = FakeRun(self.tmp)
        p = os.path.join(run.dir, "55-openroad-stapostpnr", "state_in.json")
        with open(p) as f:
            st = json.load(f)
        st["spef"]["*_slow_*"] = st["spef"]["nom_*"]
        with open(p, "w") as f:
            json.dump(st, f)
        with self.assertRaises(rr_sta.InputError):
            rr_sta.resolve(run.dir)

    def test_corner_without_macro_lib_is_an_error(self):
        run = FakeRun(self.tmp)
        p = os.path.join(run.dir, "resolved.json")
        cfg = json.load(open(p))
        del cfg["MACROS"]["RM_IHPSG13_1P_512x16_c2_bm_bist"]["lib"]["*_fast_*"]
        json.dump(cfg, open(p, "w"))
        with self.assertRaises(rr_sta.InputError):
            rr_sta.resolve(run.dir)

    def test_prepare_writes_vars_and_async_lists(self):
        run = FakeRun(self.tmp, libs_to_excerpt=True)
        out = os.path.join(self.tmp, "rr")
        rr_sta.prepare(run.dir, out, inject=("recovery", 40.0))
        for c in CORNERS:
            v = open(os.path.join(out, c + ".vars.tcl")).read()
            self.assertIn(f"set ::rr(corner) {{{c}}}", v)
            self.assertIn("set ::rr(inject_mode) {recovery}", v)
            self.assertIn("set ::rr(inject_ns) {40.0}", v)
            self.assertIn(f"set ::rr(top) {{{TOP}}}", v)
            a = open(os.path.join(out, c + ".async.txt")).read().split("\n")
            self.assertIn("sg13cmos5l_dfrbpq_1 RESET_B CLK", a)

    def test_prepare_clean_has_empty_inject(self):
        run = FakeRun(self.tmp, libs_to_excerpt=True)
        out = os.path.join(self.tmp, "rr")
        rr_sta.prepare(run.dir, out)
        self.assertIn("set ::rr(inject_mode) {}", open(os.path.join(out, SLOW + ".vars.tcl")).read())


# ------------------------------------------------------------------------------------------ parsing

class Parse(unittest.TestCase):
    def test_clean_slow(self):
        p = rr_sta.parse_log(log_text(SLOW))
        self.assertEqual(p["corner"], SLOW)
        self.assertEqual(p["sta_version"], "2.7.0")
        self.assertEqual(p["checks_enabled"], 1)
        self.assertTrue(p["complete"])
        self.assertEqual(len(p["async_pins"]), N_ASYNC)
        self.assertEqual(set(p["async_pins"].values()), {"signal"})
        self.assertEqual(len(p["recovery"]), N_ASYNC)
        self.assertEqual(len(p["removal"]), N_ASYNC)
        self.assertAlmostEqual(p["recovery"]["_14461_/RESET_B"], 14.8763)
        self.assertAlmostEqual(p["removal"]["_17317_/RESET_B"], 1.6670)
        self.assertAlmostEqual(p["ws_setup"], 10.421555)
        self.assertAlmostEqual(p["ws_hold"], 0.608878)
        self.assertIsNone(p["inject"])
        self.assertEqual(p["problems"], [])

    def test_inject_recovery_slow(self):
        p = rr_sta.parse_log(log_text(SLOW + "-inject-recovery"))
        self.assertEqual(p["inject"]["mode"], "recovery")
        self.assertEqual(p["inject"]["to"], "_14461_/RESET_B")
        self.assertAlmostEqual(p["inject"]["ns"], 40.0)
        self.assertLess(p["recovery"]["_14461_/RESET_B"], 0)

    def test_checks_disabled_has_no_async_paths(self):
        p = rr_sta.parse_log(log_text(TYP + "-checks-disabled"))
        self.assertEqual(p["checks_enabled"], 0)
        self.assertEqual(p["recovery"], {})
        self.assertEqual(p["removal"], {})
        self.assertEqual(len(p["async_pins"]), N_ASYNC)

    def test_violated_flag_must_match_the_slack_sign(self):
        t = edit_once(log_text(SLOW), "_14461_/RESET_B (sg13cmos5l_dfrbpq_1)   20.5542    5.6779   14.8763 (MET)",
                      "_14461_/RESET_B (sg13cmos5l_dfrbpq_1)   20.5542    5.6779   14.8763 (VIOLATED)")
        self.assertTrue(any("VIOLATED" in x for x in rr_sta.parse_log(t)["problems"]))

    def test_truncated_log(self):
        t = edit_once(log_text(SLOW), "RR-END\n", "")
        p = rr_sta.parse_log(t)
        self.assertIs(p["complete"], False)
        self.assertIs(rr_sta.parse_log(log_text(SLOW))["complete"], True)


# ------------------------------------------------------------------------------------------ per corner

class Corner(unittest.TestCase):
    def entry(self, text, corner=SLOW, m=None):
        return rr_sta.corner_entry(rr_sta.parse_log(text), corner, metrics() if m is None else m)

    def test_clean_slow_entry(self):
        e, problems = self.entry(log_text(SLOW))
        self.assertEqual(problems, [])
        self.assertEqual(e["recovery_vio_count"], 0)
        self.assertEqual(e["removal_vio_count"], 0)
        self.assertAlmostEqual(e["recovery_ws"], 14.8763)
        self.assertEqual(e["async_pins"], N_ASYNC)
        self.assertEqual(e["async_pins_const"], 0)
        self.assertEqual(e["recovery_endpoints"], N_ASYNC)
        self.assertEqual(e["removal_endpoints"], N_ASYNC)
        self.assertEqual(e["untimed_async_pins"], [])
        self.assertEqual(e["checks_enabled"], 1)

    def test_every_clean_corner_matches_librelane_ws(self):
        for c in CORNERS:
            e, problems = self.entry(log_text(c), c)
            self.assertEqual(problems, [], c)
            m = metrics()
            self.assertAlmostEqual(e["setup_ws_sta"], m[f"timing__setup__ws__corner:{c}"], places=4)
            self.assertAlmostEqual(e["hold_ws_sta"], m[f"timing__hold__ws__corner:{c}"], places=4)

    def test_inject_recovery_counts_one_violation(self):
        e, _ = self.entry(log_text(SLOW + "-inject-recovery"))
        self.assertEqual(e["recovery_vio_count"], 1)
        self.assertLess(e["recovery_ws"], 0)
        self.assertEqual(e["removal_vio_count"], 0)

    def test_inject_removal_counts_one_violation(self):
        e, _ = self.entry(log_text(SLOW + "-inject-removal"))
        self.assertEqual(e["removal_vio_count"], 1)
        self.assertLess(e["removal_ws"], 0)

    def test_checks_disabled_is_a_problem(self):
        _, problems = self.entry(log_text(TYP + "-checks-disabled"), TYP)
        text = "\n".join(problems)
        self.assertIn("checks_enabled", text)
        self.assertIn("untimed", text)

    # the next two were added after mutation run 1 (count threshold and duplicate rows survived)
    def test_small_negative_slack_counts(self):
        t = edit_once(log_text(SLOW), "_14460_/RESET_B (sg13cmos5l_dfrbpq_1)   20.5533    5.6767   14.8766 (MET)",
                      "_14460_/RESET_B (sg13cmos5l_dfrbpq_1)   20.5533   20.5543   -0.0010 (VIOLATED)")
        e, _ = self.entry(t)
        self.assertEqual(e["recovery_vio_count"], 1)
        self.assertAlmostEqual(e["recovery_ws"], -0.0010)

    def test_duplicate_endpoint_row_keeps_the_worst_slack(self):
        row = "_14460_/RESET_B (sg13cmos5l_dfrbpq_1)   20.5533    5.6767   14.8766 (MET)"
        t = edit_once(log_text(SLOW), row, row + "\n_14460_/RESET_B (sg13cmos5l_dfrbpq_1)   20.5533   21.5533   -1.0000 (VIOLATED)")
        e, _ = self.entry(t)
        self.assertEqual(e["recovery_vio_count"], 1)
        self.assertEqual(e["recovery_endpoints"], N_ASYNC)
        self.assertAlmostEqual(e["recovery_ws"], -1.0)

    def test_removed_recovery_row_is_an_untimed_pin(self):
        t = edit_once(log_text(SLOW), "_14460_/RESET_B (sg13cmos5l_dfrbpq_1)   20.5533    5.6767   14.8766 (MET)\n", "")
        e, problems = self.entry(t)
        self.assertEqual(e["untimed_async_pins"], ["_14460_/RESET_B"])
        self.assertTrue(problems)

    def test_undriven_async_pin_is_a_problem(self):
        t = edit_once(log_text(SLOW), "RR-ASYNC-PIN _17653_/RESET_B signal\n", "RR-ASYNC-PIN _17653_/RESET_B undriven\n")
        _, problems = self.entry(t)
        self.assertTrue(any("_17653_/RESET_B" in x and "undriven" in x for x in problems), problems)

    def test_const_async_pin_needs_no_check(self):
        # a RESET_B tied to a tie cell has no recovery/removal check; it is counted, not required
        t = edit_once(log_text(SLOW), "RR-ASYNC-PIN _17653_/RESET_B signal\n", "RR-ASYNC-PIN _17653_/RESET_B const\n")
        for sec in ("recovery", "removal"):
            lines = t.split("\n")
            start = lines.index(f"RR-SECTION {sec}")
            idx = next(i for i in range(start, len(lines)) if lines[i].startswith("_17653_/RESET_B "))
            del lines[idx]
            t = "\n".join(lines)
        e, problems = self.entry(t)
        self.assertEqual(problems, [])
        self.assertEqual(e["async_pins"], N_ASYNC - 1)
        self.assertEqual(e["async_pins_const"], 1)

    def test_endpoint_that_is_not_an_async_pin(self):
        t = edit_once(log_text(SLOW), "RR-ASYNC-PIN _17653_/RESET_B signal\n", "")
        _, problems = self.entry(t)
        self.assertTrue(any("_17653_/RESET_B" in x for x in problems), problems)

    def test_ws_that_does_not_reproduce_librelane(self):
        m = metrics()
        m[f"timing__setup__ws__corner:{SLOW}"] = 10.3
        _, problems = self.entry(log_text(SLOW), m=m)
        self.assertTrue(any("setup" in x and "LibreLane" in x for x in problems), problems)

    def test_log_of_another_corner(self):
        _, problems = self.entry(log_text(TYP), corner=SLOW)
        self.assertTrue(any("log is for corner" in x for x in problems), problems)

    def test_truncated_log_is_a_problem(self):
        _, problems = self.entry(edit_once(log_text(SLOW), "RR-END\n", ""))
        self.assertTrue(any("RR-END" in x for x in problems), problems)


# ------------------------------------------------------------------------------------------ collect / CLI

class Collect(Tmp):
    def clean_dir(self, edits=None):
        return self.logdir({c: c for c in CORNERS}, edits)

    def test_clean_probe_report(self):
        run = FakeRun(self.tmp)
        rep, problems = rr_sta.collect(run.dir, self.clean_dir())
        self.assertEqual(problems, [])
        self.assertEqual(rep["format"], "protoemu-rr-v1")
        self.assertIsNone(rep["inject"])
        with open(os.path.join(run.dir, "final", "metrics.json"), "rb") as f:
            self.assertEqual(rep["metrics_sha256"], hashlib.sha256(f.read()).hexdigest())
        self.assertEqual(sorted(rep["corners"]), list(CORNERS))
        for c in CORNERS:
            self.assertEqual(rep["corners"][c]["recovery_vio_count"], 0)
            self.assertEqual(rep["corners"][c]["removal_vio_count"], 0)

    def test_missing_corner_log(self):
        run = FakeRun(self.tmp)
        d = self.logdir({FAST: FAST, SLOW: SLOW})
        _, problems = rr_sta.collect(run.dir, d)
        self.assertTrue(any(TYP in x for x in problems), problems)

    def test_mixed_injection_is_a_problem(self):
        run = FakeRun(self.tmp)
        d = self.logdir({FAST: FAST, SLOW: SLOW + "-inject-recovery", TYP: TYP})
        rep, problems = rr_sta.collect(run.dir, d)
        self.assertTrue(any("inject" in x for x in problems), problems)

    def cli(self, *args):
        return subprocess.run([sys.executable, os.path.join(GATES, "rr_sta.py"), *args], capture_output=True, text=True)

    def test_cli_clean(self):
        run = FakeRun(self.tmp)
        out = os.path.join(self.tmp, "rr.json")
        r = self.cli("collect", "--run-dir", run.dir, "--dir", self.clean_dir(), "--out", out, "--expect", "clean")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("RR PASS", r.stdout)
        self.assertEqual(json.load(open(out))["format"], "protoemu-rr-v1")

    def test_cli_problem_without_violation_is_not_clean(self):
        # added after mutation run 1: an untimed pin with zero violations must still fail a clean report
        run = FakeRun(self.tmp)
        drop = lambda t: edit_once(t, "_14460_/RESET_B (sg13cmos5l_dfrbpq_1)   20.5533    5.6767   14.8766 (MET)\n", "")  # noqa: E731
        r = self.cli("collect", "--run-dir", run.dir, "--dir", self.clean_dir({SLOW: drop}), "--out",
                     os.path.join(self.tmp, "u.json"), "--expect", "clean")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("untimed", r.stdout)

    def test_cli_clean_logs_are_not_a_red_negative_control(self):
        run = FakeRun(self.tmp)
        r = self.cli("collect", "--run-dir", run.dir, "--dir", self.clean_dir(), "--out", os.path.join(self.tmp, "x.json"),
                     "--expect", "recovery")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)

    def test_cli_injected_recovery_is_red(self):
        run = FakeRun(self.tmp)
        d = self.logdir({c: c + "-inject-recovery" for c in CORNERS})
        out = os.path.join(self.tmp, "neg.json")
        r = self.cli("collect", "--run-dir", run.dir, "--dir", d, "--out", out, "--expect", "recovery")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("RR NEGATIVE CONTROL RED", r.stdout)
        rep = json.load(open(out))
        self.assertEqual(rep["inject"]["mode"], "recovery")
        for c in CORNERS:
            self.assertGreaterEqual(rep["corners"][c]["recovery_vio_count"], 1)

    def test_cli_injected_removal_is_red(self):
        run = FakeRun(self.tmp)
        d = self.logdir({FAST: FAST + "-inject-removal", SLOW: SLOW + "-inject-removal", TYP: TYP + "-inject-removal"})
        r = self.cli("collect", "--run-dir", run.dir, "--dir", d, "--out", os.path.join(self.tmp, "n.json"), "--expect", "removal")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_cli_injected_logs_never_pass_as_clean(self):
        run = FakeRun(self.tmp)
        d = self.logdir({c: c + "-inject-recovery" for c in CORNERS})
        r = self.cli("collect", "--run-dir", run.dir, "--dir", d, "--out", os.path.join(self.tmp, "n.json"), "--expect", "clean")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("RR FAIL", r.stdout)

    def test_cli_failed_injection_is_not_red(self):
        run = FakeRun(self.tmp)
        bad = lambda t: t.replace(  # noqa: E731
            "RR-INJECT recovery fanout210/X -> _14461_/RESET_B 40.0 endpoint _14461_/RESET_B",
            "RR-INJECT recovery FAILED no endpoint with a driven net")
        d = self.logdir({c: c + "-inject-recovery" for c in CORNERS}, {SLOW: bad})
        r = self.cli("collect", "--run-dir", run.dir, "--dir", d, "--out", os.path.join(self.tmp, "n.json"), "--expect", "recovery")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()

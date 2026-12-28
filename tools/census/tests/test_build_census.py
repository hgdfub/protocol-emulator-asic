"""Tests for tools/census/build_census.py: CENSUS.tsv from the parsed universe and the hand-written decisions.

Contract under test (docs/plans/w11/tierd/DISPATCH-census.md "Deliverables"; PLAN.md TD-2 rule C1):
  one row per decoder of the universe, in byte order of the decoder id;
  columns id, name, verdict, reason, source, role, lines, nominal_rate, specification, decoder_judges;
  a decoder whose inputs are not exactly "logic" is OUT:C1 from the metadata and must have no hand-written decision;
  every other decoder must have exactly one decision (IN, OUT:C2..C7 or UNDECIDED);
  an IN row names role, lines (1 to 4, not below the decoder's required channels), rate and specification;
  an UNDECIDED row says what is MISSING; --check compares a committed file with a fresh build.
Run: tools/hostguard/hostguard.sh /usr/bin/python3 -I -m unittest discover -s tools/census/tests -p 'test_build_census.py'
"""
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
BUILD_PY = pathlib.Path(os.environ.get("CENSUS_BUILD_PY", HERE.parent / "build_census.py"))
UNI_HEADER = ("id", "dir", "name", "longname", "desc", "inputs", "outputs", "tags", "n_req", "req_channels", "n_opt",
              "opt_channels", "pd_sha256", "init_sha256", "init_doc")
OUT_HEADER = ["id", "name", "verdict", "reason", "source", "role", "lines", "nominal_rate", "specification",
              "decoder_judges"]


def uni_row(dec_id, inputs="logic", n_req="1", name=None):
    return (dec_id, dec_id, name or dec_id.upper(), "long", "desc", inputs, "", "Util", n_req, "a:A", "0", "", "0" * 64,
            "1" * 64, "doc")


def universe(*rows):
    return "".join("\t".join(r) + "\n" for r in (UNI_HEADER,) + rows)


IN_FIELDS = (("verdict", "IN"), ("reason", "passes all seven"), ("source", "spec.pdf:1-2"), ("role", "device"),
             ("lines", "2 (CLK, DATA)"), ("rate", "10 kbit/s"), ("spec", "Some Spec 1.0"), ("judged", "yes"))


def in_block(drop=None):
    return "## bb\n" + "".join(f"{k}: {v}\n" for k, v in IN_FIELDS if k != drop)


IN_B = in_block()
OUT_A = """## aa
verdict: OUT:C4
reason: 6 required channels
source: pd.py channels
"""
UND_D = """## dd
verdict: UNDECIDED
reason: C1 to C5 pass. MISSING: the data sheet
source: pd.py channels
"""
GOOD_UNI = universe(uni_row("dd"), uni_row("aa", n_req="6"), uni_row("cc", inputs="spi"), uni_row("bb", n_req="2"))
GOOD_DEC = "# comment line\n\n" + IN_B + "\n" + OUT_A + "\n" + UND_D


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def run_build(self, uni, dec, *extra):
        (self.dir / "universe.tsv").write_text(uni, encoding="utf-8")
        (self.dir / "DECISIONS.txt").write_text(dec, encoding="utf-8")
        return subprocess.run(
            [sys.executable, "-I", str(BUILD_PY), "--universe", str(self.dir / "universe.tsv"), "--decisions",
             str(self.dir / "DECISIONS.txt"), *extra], capture_output=True, text=True, timeout=120)

    def assert_fail(self, p, needle):
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertEqual(p.stdout, "")
        self.assertIn("FAIL:", p.stderr)
        self.assertIn(needle, p.stderr)


class Build(Base):
    def test_rows_columns_and_byte_order(self):
        p = self.run_build(GOOD_UNI, GOOD_DEC)
        self.assertEqual(p.returncode, 0, p.stderr)
        rows = [line.split("\t") for line in p.stdout.split("\n")[:-1]]
        self.assertEqual(p.stdout[-1], "\n")
        self.assertEqual(rows[0], OUT_HEADER)
        self.assertEqual([r[0] for r in rows[1:]], ["aa", "bb", "cc", "dd"])
        self.assertTrue(all(len(r) == len(OUT_HEADER) for r in rows))
        self.assertEqual(rows[1], ["aa", "AA", "OUT:C4", "6 required channels", "pd.py channels", "-", "-", "-", "-", "-"])
        self.assertEqual(rows[2], ["bb", "BB", "IN", "passes all seven", "spec.pdf:1-2", "device", "2 (CLK, DATA)",
                                   "10 kbit/s", "Some Spec 1.0", "yes"])
        self.assertEqual(rows[3][:3], ["cc", "CC", "OUT:C1"])
        self.assertIn("spi", rows[3][3])
        self.assertEqual(rows[3][5:], ["-"] * 5)
        self.assertEqual(rows[4][:3], ["dd", "DD", "UNDECIDED"])

    def test_counts_on_stderr(self):
        p = self.run_build(GOOD_UNI, GOOD_DEC)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("decoders=4 IN=1 OUT:C1=1 OUT:C2=0 OUT:C3=0 OUT:C4=1 OUT:C5=0 OUT:C6=0 OUT:C7=0 UNDECIDED=1",
                      p.stderr)

    def test_inputs_other_than_exactly_logic_are_c1(self):
        p = self.run_build(universe(uni_row("aa", inputs="logic,spi"), uni_row("bb", inputs="")), "")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual([line.split("\t")[2] for line in p.stdout.split("\n")[1:-1]], ["OUT:C1", "OUT:C1"])

    def test_byte_order_not_locale_order(self):
        p = self.run_build(universe(uni_row("b_c", inputs="x"), uni_row("b1", inputs="x"), uni_row("bZ", inputs="x"),
                                    uni_row("ba", inputs="x")), "")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual([line.split("\t")[0] for line in p.stdout.split("\n")[1:-1]], ["b1", "bZ", "b_c", "ba"])


class Refusals(Base):
    def test_logic_decoder_without_decision(self):
        self.assert_fail(self.run_build(GOOD_UNI, IN_B + UND_D), "aa")

    def test_decision_for_stacked_decoder(self):
        self.assert_fail(self.run_build(GOOD_UNI, GOOD_DEC + "\n## cc\nverdict: OUT:C2\nreason: r\nsource: s\n"), "cc")

    def test_decision_for_unknown_decoder(self):
        self.assert_fail(self.run_build(GOOD_UNI, GOOD_DEC + "\n## zz\nverdict: OUT:C2\nreason: r\nsource: s\n"), "zz")

    def test_duplicate_decision(self):
        self.assert_fail(self.run_build(GOOD_UNI, GOOD_DEC + "\n" + OUT_A), "aa")

    def test_duplicate_universe_id(self):
        self.assert_fail(self.run_build(GOOD_UNI + "\t".join(uni_row("aa")) + "\n", GOOD_DEC), "aa")

    def test_hand_written_c1_refused(self):
        self.assert_fail(self.run_build(GOOD_UNI, GOOD_DEC.replace("OUT:C4", "OUT:C1")), "aa")

    def test_bad_verdict(self):
        for bad in ("OUT", "OUT:C8", "in", "MAYBE", ""):
            with self.subTest(bad=bad):
                self.assert_fail(self.run_build(GOOD_UNI, GOOD_DEC.replace("OUT:C4", bad)), "aa")

    def test_in_row_needs_every_field(self):
        for key in ("role", "lines", "rate", "spec", "judged", "reason", "source", "verdict"):
            with self.subTest(key=key):
                self.assert_fail(self.run_build(GOOD_UNI, in_block(drop=key) + "\n" + OUT_A + "\n" + UND_D), "bb")

    def test_in_row_lines_above_four(self):
        self.assert_fail(self.run_build(GOOD_UNI, GOOD_DEC.replace("lines: 2 (CLK, DATA)", "lines: 5 (A, B, C, D, E)")),
                         "bb")

    def test_in_row_lines_below_required_channels(self):
        self.assert_fail(self.run_build(GOOD_UNI, GOOD_DEC.replace("lines: 2 (CLK, DATA)", "lines: 1 (DATA)")), "bb")

    def test_in_row_lines_not_a_number(self):
        self.assert_fail(self.run_build(GOOD_UNI, GOOD_DEC.replace("lines: 2 (CLK, DATA)", "lines: two")), "bb")

    def test_out_row_with_role_refused(self):
        self.assert_fail(self.run_build(GOOD_UNI, GOOD_DEC.replace("source: pd.py channels\n\n## dd",
                                                                   "source: pd.py channels\nrole: host\n\n## dd")), "aa")

    def test_undecided_must_say_what_is_missing(self):
        self.assert_fail(self.run_build(GOOD_UNI, GOOD_DEC.replace("MISSING: the data sheet", "no data sheet")), "dd")

    def test_unknown_key_and_stray_text(self):
        self.assert_fail(self.run_build(GOOD_UNI, GOOD_DEC.replace("judged: yes", "judge: yes")), "judge")
        self.assert_fail(self.run_build(GOOD_UNI, GOOD_DEC.replace("judged: yes", "a line without a key")), "bb")
        self.assert_fail(self.run_build(GOOD_UNI, "verdict: IN\n" + GOOD_DEC), "before")

    def test_repeated_key(self):
        self.assert_fail(self.run_build(GOOD_UNI, GOOD_DEC.replace("judged: yes", "judged: yes\njudged: no")), "bb")

    def test_tab_in_value(self):
        self.assert_fail(self.run_build(GOOD_UNI, GOOD_DEC.replace("passes all seven", "passes\tall seven")), "bb")

    def test_wrong_universe_header(self):
        self.assert_fail(self.run_build(GOOD_UNI.replace("inputs", "input", 1), GOOD_DEC), "header")


class Check(Base):
    def test_check_passes_on_fresh_build_and_fails_on_drift(self):
        p = self.run_build(GOOD_UNI, GOOD_DEC)
        self.assertEqual(p.returncode, 0, p.stderr)
        census = self.dir / "CENSUS.tsv"
        census.write_text(p.stdout, encoding="utf-8")
        q = self.run_build(GOOD_UNI, GOOD_DEC, "--check", str(census))
        self.assertEqual(q.returncode, 0, q.stderr)
        self.assertIn("check OK", q.stdout)
        census.write_text(p.stdout.replace("10 kbit/s", "11 kbit/s"), encoding="utf-8")
        r = self.run_build(GOOD_UNI, GOOD_DEC, "--check", str(census))
        self.assert_fail(r, "bb")
        census.write_text(p.stdout + "zz\tZZ\tIN\tr\ts\t-\t-\t-\t-\t-\n", encoding="utf-8")
        self.assert_fail(self.run_build(GOOD_UNI, GOOD_DEC, "--check", str(census)), "differ")

    def test_check_missing_file(self):
        self.assert_fail(self.run_build(GOOD_UNI, GOOD_DEC, "--check", str(self.dir / "nope.tsv")), "nope.tsv")


if __name__ == "__main__":
    unittest.main()

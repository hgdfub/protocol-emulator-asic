"""Tests for tools/gd/draw.py: the G-D lottery of design v1:279 (W9-GD item 1).

Rule under test (docs/plans/w9/gd/DRAFT.md §1; design v1:279 "抽签公式写成可执行脚本 ... 附固定输入的测试向量
（输入格式、取模、第二个从剩余中抽）", O2 = drand quicknet):
  S   = SHA-256(freeze commit id as 40 lowercase ASCII hex || the round's randomness as 32 raw bytes)
  B_j = SHA-256(S || j as 4-byte big-endian), U_j = B_j as unsigned big-endian integer, j = 0, 1
  L   = the 10 candidates in the order of design v1:279
  i1  = U_0 mod 10 -> first = L[i1];  L' = L without L[i1] (order kept);  i2 = U_1 mod 9 -> second = L'[i2]
Round selection and beacon checks are those of tools/drand/drand_seed.py (RS-1 procedure, isa.md §8.16.2 item 6).

Expected values: tools/gd/tests/vectors.tsv, produced by tools/gd/tests/gen_vectors.sh (bash, sha256sum, bc; it
does not use draw.py or drand_seed.py). The candidate order is checked against the design text itself.
Run: tools/hostguard/hostguard.sh python3 -I -m unittest discover -s tools/gd/tests -p 'test_draw.py'
"""
import csv
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[2]
DRAW_PY = pathlib.Path(os.environ.get("GD_DRAW_PY", HERE.parent / "draw.py"))
sys.path.insert(0, str(DRAW_PY.parent))
sys.path.insert(0, str(REPO / "tools" / "drand"))
import draw  # noqa: E402

DESIGN = REPO / "docs" / "specs" / "2026-09-28-protoemu-design-v1.md"
FIX = REPO / "docs" / "plans" / "2026-09-29-drand"
RS1_COMMIT = "84b3b25a83fdcb347aedbc059b0c59c1e1ff43eb"
RS1_RAND = "edd639aa2fe857674ccbd05a1e8f49e6ba2e69e143f53869ba8159e4ab97d1c5"
RS1_ROUND, RS1_REPORT_T = 32591601, 1790578104  # T + 60 = time of round 32591600, so r* = 32591601 (drand tests)
# printf '%s\n' <the 10 names of design v1:279> | sha256sum
LIST_SHA256 = "eba9ca8f8530b047ddb3966041afb254c770812339ff78c349dd1f93f3652d67"


def vectors():
    with open(HERE / "vectors.tsv", newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh, delimiter="\t"))


def spec_candidates():
    for line in DESIGN.read_text(encoding="utf-8").splitlines():
        if "冻结时公布候选（" in line:
            return line.split("冻结时公布候选（", 1)[1].split("）", 1)[0].split("、")
    raise AssertionError("candidate list not found in design v1")


def run_cli(*args):
    return subprocess.run([sys.executable, "-I", str(DRAW_PY), *args], capture_output=True, text=True, timeout=60)


class CandidateList(unittest.TestCase):
    def test_order_is_the_design_text(self):
        self.assertEqual(list(draw.CANDIDATES), spec_candidates())

    def test_ten_distinct(self):
        self.assertEqual(len(set(draw.CANDIDATES)), 10)

    def test_list_digest(self):
        self.assertEqual(draw.candidates_sha256(), LIST_SHA256)


class Vectors(unittest.TestCase):
    def test_vector_file_covers_every_first_index_and_both_sides(self):
        vs = vectors()
        self.assertGreaterEqual(len(vs), 60)
        self.assertEqual({int(v["i1"]) for v in vs}, set(range(10)))
        self.assertTrue(any(int(v["i2"]) < int(v["i1"]) for v in vs))
        self.assertTrue(any(int(v["i2"]) >= int(v["i1"]) for v in vs))

    def test_vector_file_matches_its_generator(self):
        # the committed file is the generator's output, not edited to fit an implementation
        p = subprocess.run(["bash", str(HERE / "gen_vectors.sh"), str(REPO), "6"], capture_output=True, text=True,
                           timeout=120, check=True)
        head = (HERE / "vectors.tsv").read_text(encoding="utf-8").splitlines()[:7]
        self.assertEqual(p.stdout.splitlines(), head)

    def test_all_vectors(self):
        for v in vectors():
            with self.subTest(k=v["k"]):
                d = draw.draw(v["commit"], v["randomness"])
                self.assertEqual(d.seed_hex, v["S"])
                self.assertEqual(d.i1, int(v["i1"]))
                self.assertEqual(d.first, v["first"])
                self.assertEqual(d.i2, int(v["i2"]))
                self.assertEqual(d.second_index, int(v["second_index"]))
                self.assertEqual(d.second, v["second"])

    def test_rs1_vector_seed_is_the_drand_seed(self):
        # vector 0 is the RS-1 vector of isa.md §8.16.2: same S as tools/drand
        self.assertEqual(draw.draw(RS1_COMMIT, RS1_RAND).seed_hex,
                         "6734935963eb111f83dda48fcda1e8b1808085e591b8cd7f50a9f9f7b55552dc")

    def test_first_and_second_differ(self):
        for v in vectors():
            d = draw.draw(v["commit"], v["randomness"])
            self.assertNotEqual(d.first, d.second)


class InputFormat(unittest.TestCase):
    def test_bad_commit_forms_rejected(self):
        for bad in (RS1_COMMIT.upper(), RS1_COMMIT[:39], RS1_COMMIT + "0", " " + RS1_COMMIT[1:]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                draw.draw(bad, RS1_RAND)

    def test_bad_randomness_forms_rejected(self):
        for bad in (RS1_RAND.upper(), RS1_RAND[:62], RS1_RAND + "00"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                draw.draw(RS1_COMMIT, bad)


class Cli(unittest.TestCase):
    def test_draw_prints_receipt_lines(self):
        v = vectors()[0]
        p = run_cli("draw", "--commit", v["commit"], "--round", str(RS1_ROUND), "--randomness", v["randomness"])
        self.assertEqual(p.returncode, 0, p.stderr)
        out = p.stdout.splitlines()
        self.assertIn(f"candidates_sha256={LIST_SHA256}", out)
        self.assertIn(f"commit={v['commit']} round={RS1_ROUND} randomness={v['randomness']}", out)
        self.assertIn(f"S={v['S']}", out)
        self.assertIn(f"first={v['i1']}:{v['first']}", out)
        self.assertIn(f"second={v['second_index']}:{v['second']}", out)

    def test_draw_bad_input_exits_1(self):
        p = run_cli("draw", "--commit", RS1_COMMIT.upper(), "--round", "1", "--randomness", RS1_RAND)
        self.assertEqual(p.returncode, 1)
        self.assertIn("FAIL", p.stderr)

    def beacon_args(self, names):
        return [str(FIX / n) for n in names]

    def test_derive_with_four_endpoints(self):
        names = ("r32591601_api.drand.sh.json", "r32591601_api2.drand.sh.json",
                 "r32591601_api3.drand.sh.json", "r32591601_drand.cloudflare.com.json")
        p = run_cli("derive", "--repo", str(REPO), "--commit", RS1_COMMIT, "--report-time", str(RS1_REPORT_T),
                    *self.beacon_args(names))
        self.assertEqual(p.returncode, 0, p.stderr)
        v = vectors()[0]
        self.assertIn(f"commit={RS1_COMMIT} round={RS1_ROUND} randomness={RS1_RAND}", p.stdout.splitlines())
        self.assertIn(f"first={v['i1']}:{v['first']}", p.stdout.splitlines())
        self.assertIn(f"second={v['second_index']}:{v['second']}", p.stdout.splitlines())

    def test_derive_one_endpoint_refused(self):
        p = run_cli("derive", "--repo", str(REPO), "--commit", RS1_COMMIT, "--report-time", str(RS1_REPORT_T),
                    *self.beacon_args(("r32591601_api.drand.sh.json",)))
        self.assertEqual(p.returncode, 1)

    def test_derive_wrong_round_refused(self):
        # report 3 s later -> r* = 32591602, but the beacons are round 32591601
        names = ("r32591601_api.drand.sh.json", "r32591601_api2.drand.sh.json")
        p = run_cli("derive", "--repo", str(REPO), "--commit", RS1_COMMIT, "--report-time", str(RS1_REPORT_T + 3),
                    *self.beacon_args(names))
        self.assertEqual(p.returncode, 1)


@unittest.skipIf(shutil.which("git") is None, "git missing")
class FreezeTag(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = self.repo = self.tmp.name
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
                   GIT_COMMITTER_EMAIL="t@t", GIT_AUTHOR_DATE="2026-01-01T00:00:00Z",
                   GIT_COMMITTER_DATE="2026-01-01T00:00:00Z", GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1")
        self.env = env

        def g(*a):
            return subprocess.run(["git", "-C", r, *a], env=env, capture_output=True, text=True, check=True,
                                  timeout=30).stdout.strip()
        self.g = g
        g("init", "-q")
        pathlib.Path(r, "a").write_text("a\n")
        g("add", "a")
        g("commit", "-q", "-m", "one")
        self.c1 = g("rev-parse", "HEAD")
        pathlib.Path(r, "a").write_text("b\n")
        g("commit", "-q", "-am", "two")
        self.c2 = g("rev-parse", "HEAD")
        g("tag", "-a", "-m", "freeze", "rtl-freeze", self.c1)
        self.tag_obj = g("rev-parse", "rtl-freeze")

    def tearDown(self):
        self.tmp.cleanup()

    def test_tag_peels_to_commit(self):
        self.assertEqual(draw.check_freeze_tag(self.repo, "rtl-freeze", self.c1), self.c1)

    def test_tag_points_elsewhere_refused(self):
        with self.assertRaises(ValueError):
            draw.check_freeze_tag(self.repo, "rtl-freeze", self.c2)

    def test_tag_object_id_is_not_a_commit_id(self):
        with self.assertRaises(ValueError):
            draw.check_freeze_tag(self.repo, "rtl-freeze", self.tag_obj)

    def test_missing_tag_refused(self):
        with self.assertRaises(ValueError):
            draw.check_freeze_tag(self.repo, "no-such-tag", self.c1)


if __name__ == "__main__":
    unittest.main()

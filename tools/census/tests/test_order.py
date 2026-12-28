"""Tests for tools/census/order.py: the order of the tier-D attempts (W11-TIERD-CENSUS item 5).

Rule under test (docs/plans/w11/tierd/PLAN.md "Order"; DISPATCH-census.md item 5):
  S   = SHA-256(commit id as 40 lowercase ASCII hex || the round's randomness as 32 raw bytes)   (drand_seed.seed)
  B_i = SHA-256(S || i as 4-byte big-endian), U_i = B_i as unsigned 256-bit big-endian integer    (drand_seed.stream)
  L   = the IN rows of CENSUS.tsv in the order of the file (byte order of the decoder id), n entries
  for i = 0 .. n-2:  swap L[i] with L[i + (U_i mod (n - i))]
  list digest = SHA-256 of the ids, each followed by one line feed, in the order of the file

Expected values: tools/census/tests/vectors.tsv, produced by tools/census/tests/gen_vectors.sh (bash, sha256sum, bc; it
does not use order.py or drand_seed.py). Vector 0 has the RS-1 commit and randomness, whose S is on record in
docs/plans/w9/gd/GD-FROZEN.md section 4.3.
Run: tools/hostguard/hostguard.sh /usr/bin/python3 -I -m unittest discover -s tools/census/tests -p 'test_order.py'
"""
import csv
import hashlib
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[2]
ORDER_PY = pathlib.Path(os.environ.get("CENSUS_ORDER_PY", HERE.parent / "order.py"))
sys.path.insert(0, str(ORDER_PY.parent))
import order  # noqa: E402

RS1_COMMIT = "84b3b25a83fdcb347aedbc059b0c59c1e1ff43eb"
RS1_RAND = "edd639aa2fe857674ccbd05a1e8f49e6ba2e69e143f53869ba8159e4ab97d1c5"
RS1_S = "6734935963eb111f83dda48fcda1e8b1808085e591b8cd7f50a9f9f7b55552dc"  # GD-FROZEN section 4.3
HEADER = ("id", "name", "verdict", "reason", "source", "role", "lines", "nominal_rate", "specification")


def vectors():
    with open(HERE / "vectors.tsv", newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh, delimiter="\t"))


def census_text(rows, header=HEADER):
    """rows: (id, verdict) pairs -> the text of a census file with the other columns filled in."""
    out = ["\t".join(header)]
    for dec_id, verdict in rows:
        out.append("\t".join((dec_id, dec_id.upper(), verdict, "reason", "source", "role", "1", "rate", "spec")))
    return "".join(line + "\n" for line in out)


def with_out_rows(ids):
    """The ids as IN rows, with OUT rows woven in so that the file stays in byte order of the id."""
    rows = []
    for k, dec_id in enumerate(ids):
        rows.append((dec_id, "IN"))
        rows.append((dec_id + "~x", "OUT:C%d" % (1 + k % 7)))
    return rows


class Tmp(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = pathlib.Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def census(self, rows, name="CENSUS.tsv", header=HEADER):
        p = self.tmp / name
        p.write_text(census_text(rows, header), encoding="utf-8")
        return p

    def cli(self, *args):
        return subprocess.run([sys.executable, "-I", str(ORDER_PY), *args], capture_output=True, text=True, timeout=120)


class VectorFile(unittest.TestCase):
    def test_at_least_20_vectors_and_the_edge_sizes(self):
        vs = vectors()
        self.assertGreaterEqual(len(vs), 20)
        sizes = [int(v["n"]) for v in vs]
        self.assertIn(1, sizes)
        self.assertIn(2, sizes)
        self.assertGreaterEqual(max(sizes), 27)
        # n = 2: both outcomes (kept, swapped) occur among the vectors
        two = [v for v in vs if v["n"] == "2"]
        self.assertTrue(any(v["order"] == v["list"] for v in two))
        self.assertTrue(any(v["order"] != v["list"] for v in two))

    def test_vector_0_is_the_rs1_input_and_its_recorded_seed(self):
        v = vectors()[0]
        self.assertEqual((v["commit"], v["randomness"], v["S"]), (RS1_COMMIT, RS1_RAND, RS1_S))

    def test_vector_file_matches_its_generator(self):
        # the committed file is the generator's output, not edited to fit an implementation
        p = subprocess.run(["bash", str(HERE / "gen_vectors.sh"), "8"], capture_output=True, text=True,
                           timeout=300, check=True)
        want = (HERE / "vectors.tsv").read_text(encoding="utf-8").splitlines()[:9]
        self.assertEqual(p.stdout.splitlines(), want)

    def test_each_expected_order_is_a_permutation_of_its_list(self):
        for v in vectors():
            self.assertEqual(sorted(v["order"].split(",")), sorted(v["list"].split(",")), v["k"])


class Shuffle(unittest.TestCase):
    def test_vectors(self):
        for v in vectors():
            ids = v["list"].split(",")
            self.assertEqual(len(ids), int(v["n"]))
            res = order.shuffle(v["commit"], v["randomness"], ids)
            self.assertEqual(res.seed_hex, v["S"], v["k"])
            self.assertEqual(res.order, v["order"].split(","), v["k"])
            self.assertEqual(order.list_sha256(ids), v["list_sha256"], v["k"])

    def test_input_list_is_not_modified(self):
        v = vectors()[0]
        ids = v["list"].split(",")
        before = list(ids)
        order.shuffle(v["commit"], v["randomness"], ids)
        self.assertEqual(ids, before)

    def test_n_1_uses_no_block_and_keeps_the_entry(self):
        res = order.shuffle(RS1_COMMIT, RS1_RAND, ["only"])
        self.assertEqual(res.order, ["only"])
        self.assertEqual(res.seed_hex, RS1_S)
        self.assertEqual(res.steps, [])

    def test_n_2_is_one_decision_of_block_0(self):
        s = bytes.fromhex(RS1_S)
        u0 = int.from_bytes(hashlib.sha256(s + (0).to_bytes(4, "big")).digest(), "big")
        res = order.shuffle(RS1_COMMIT, RS1_RAND, ["p", "q"])
        self.assertEqual(res.steps, [(0, u0 % 2)])
        self.assertEqual(res.order, ["q", "p"] if u0 % 2 else ["p", "q"])

    def test_steps_are_position_and_offset(self):
        v = vectors()[0]
        ids = v["list"].split(",")
        res = order.shuffle(v["commit"], v["randomness"], ids)
        n = len(ids)
        self.assertEqual([i for i, _ in res.steps], list(range(n - 1)))
        s = bytes.fromhex(v["S"])
        for i, r in res.steps:
            u = int.from_bytes(hashlib.sha256(s + i.to_bytes(4, "big")).digest(), "big")
            self.assertEqual(r, u % (n - i))

    def test_empty_list_is_refused(self):
        with self.assertRaises(ValueError):
            order.shuffle(RS1_COMMIT, RS1_RAND, [])

    def test_duplicate_entries_are_refused(self):
        with self.assertRaises(ValueError):
            order.shuffle(RS1_COMMIT, RS1_RAND, ["a", "b", "a"])

    def test_bad_commit_or_randomness_is_refused(self):
        ids = ["a", "b", "c"]
        for commit in (RS1_COMMIT[:39], RS1_COMMIT.upper(), RS1_COMMIT + "0", "g" * 40, ""):
            with self.assertRaises(ValueError, msg=commit):
                order.shuffle(commit, RS1_RAND, ids)
        for rand in (RS1_RAND[:63], RS1_RAND.upper(), RS1_RAND + "00", "z" * 64, ""):
            with self.assertRaises(ValueError, msg=rand):
                order.shuffle(RS1_COMMIT, rand, ids)


class Sensitivity(unittest.TestCase):
    """A changed list, commit or randomness must change the output."""

    def setUp(self):
        self.v = next(v for v in vectors() if int(v["n"]) >= 20)
        self.ids = self.v["list"].split(",")
        self.base = order.shuffle(self.v["commit"], self.v["randomness"], self.ids)

    def test_changed_commit(self):
        c = self.v["commit"]
        other = c[:-1] + ("0" if c[-1] != "0" else "1")
        res = order.shuffle(other, self.v["randomness"], self.ids)
        self.assertNotEqual(res.seed_hex, self.base.seed_hex)
        self.assertNotEqual(res.order, self.base.order)

    def test_changed_randomness(self):
        x = self.v["randomness"]
        other = ("0" if x[0] != "0" else "1") + x[1:]
        res = order.shuffle(self.v["commit"], other, self.ids)
        self.assertNotEqual(res.seed_hex, self.base.seed_hex)
        self.assertNotEqual(res.order, self.base.order)

    def test_changed_list_one_entry_removed(self):
        ids = self.ids[:5] + self.ids[6:]
        res = order.shuffle(self.v["commit"], self.v["randomness"], ids)
        self.assertEqual(res.seed_hex, self.base.seed_hex)  # the seed does not depend on the list
        self.assertNotEqual(order.list_sha256(ids), order.list_sha256(self.ids))
        self.assertNotEqual(res.order, [x for x in self.base.order if x != self.ids[5]])

    def test_changed_list_one_entry_renamed(self):
        ids = list(self.ids)
        ids[3] = ids[3] + "x"
        res = order.shuffle(self.v["commit"], self.v["randomness"], ids)
        self.assertNotEqual(order.list_sha256(ids), order.list_sha256(self.ids))
        self.assertNotEqual(res.order, self.base.order)
        # same positions drawn: the renamed entry sits where the old name sat
        self.assertEqual([x if x != ids[3] else self.ids[3] for x in res.order], self.base.order)

    def test_changed_list_order(self):
        ids = [self.ids[1], self.ids[0]] + self.ids[2:]
        res = order.shuffle(self.v["commit"], self.v["randomness"], ids)
        self.assertNotEqual(order.list_sha256(ids), order.list_sha256(self.ids))
        self.assertNotEqual(res.order, self.base.order)


class Census(Tmp):
    def test_in_rows_only_in_file_order(self):
        v = vectors()[0]
        ids = v["list"].split(",")
        rows = with_out_rows(ids)
        self.assertEqual(order.read_in_list(self.census(rows)), ids)

    def test_file_must_be_in_byte_order_of_the_id(self):
        p = self.census([("b", "IN"), ("a", "IN")])
        with self.assertRaises(ValueError):
            order.read_in_list(p)

    def test_duplicate_id_is_refused(self):
        p = self.census([("a", "IN"), ("a", "OUT:C1")])
        with self.assertRaises(ValueError):
            order.read_in_list(p)

    def test_undecided_rows_block_the_order(self):
        p = self.census([("a", "IN"), ("b", "UNDECIDED"), ("c", "IN")])
        with self.assertRaises(ValueError) as cm:
            order.read_in_list(p)
        self.assertIn("UNDECIDED", str(cm.exception))

    def test_unknown_verdict_is_refused(self):
        for verdict in ("in", "OUT", "OUT:C8", "OUT:C0", "IN ", "", "MAYBE"):
            p = self.census([("a", "IN"), ("b", verdict)])
            with self.assertRaises(ValueError, msg=repr(verdict)):
                order.read_in_list(p)

    def test_every_out_rule_is_accepted(self):
        rows = [("a", "IN")] + [("b%d" % k, "OUT:C%d" % k) for k in range(1, 8)]
        self.assertEqual(order.read_in_list(self.census(rows)), ["a"])

    def test_header_must_start_with_id_name_verdict(self):
        p = self.census([("a", "IN")], header=("name", "id", "verdict") + HEADER[3:])
        with self.assertRaises(ValueError):
            order.read_in_list(p)

    def test_short_row_is_refused(self):
        p = self.tmp / "CENSUS.tsv"
        p.write_text("\t".join(HEADER) + "\na\tA\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            order.read_in_list(p)

    def test_no_in_row_is_refused(self):
        p = self.census([("a", "OUT:C1")])
        with self.assertRaises(ValueError):
            order.read_in_list(p)


class Cli(Tmp):
    def test_vectors_through_the_command_line(self):
        for v in vectors()[:6] + vectors()[-2:]:
            ids = v["list"].split(",")
            p = self.census(with_out_rows(ids), name="c%s.tsv" % v["k"])
            r = self.cli("order", "--commit", v["commit"], "--round", "123", "--randomness", v["randomness"], "--census", str(p))
            self.assertEqual(r.returncode, 0, r.stderr)
            lines = r.stdout.splitlines()
            self.assertEqual(lines[0], "census_sha256=" + hashlib.sha256(p.read_bytes()).hexdigest())
            self.assertEqual(lines[1], "in_list_sha256=%s n=%d" % (v["list_sha256"], len(ids)))
            self.assertEqual(lines[2], "commit=%s round=123 randomness=%s" % (v["commit"], v["randomness"]))
            self.assertEqual(lines[3], "S=" + v["S"])
            want = ["%d\t%s" % (k + 1, x) for k, x in enumerate(v["order"].split(","))]
            self.assertEqual(lines[4:], want)

    def test_failures_exit_1_with_a_reason_and_no_order(self):
        good = self.census([("a", "IN"), ("b", "IN")], name="good.tsv")
        undecided = self.census([("a", "IN"), ("b", "UNDECIDED")], name="und.tsv")
        cases = [
            ("order", "--commit", RS1_COMMIT[:39], "--round", "1", "--randomness", RS1_RAND, "--census", str(good)),
            ("order", "--commit", RS1_COMMIT, "--round", "1", "--randomness", RS1_RAND[:62], "--census", str(good)),
            ("order", "--commit", RS1_COMMIT, "--round", "1", "--randomness", RS1_RAND, "--census", str(undecided)),
            ("order", "--commit", RS1_COMMIT, "--round", "1", "--randomness", RS1_RAND, "--census", str(self.tmp / "none.tsv")),
        ]
        for args in cases:
            r = self.cli(*args)
            self.assertEqual(r.returncode, 1, args)
            self.assertTrue(r.stderr.startswith("FAIL: "), r.stderr)
            self.assertEqual(r.stdout, "")

    def test_list_command_prints_the_in_list_and_its_digest_without_a_draw(self):
        ids = ["a", "b", "c"]
        p = self.census(with_out_rows(ids))
        r = self.cli("list", "--census", str(p))
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = r.stdout.splitlines()
        self.assertEqual(lines[0], "census_sha256=" + hashlib.sha256(p.read_bytes()).hexdigest())
        self.assertEqual(lines[1], "in_list_sha256=%s n=3" % hashlib.sha256(b"a\nb\nc\n").hexdigest())
        self.assertEqual(lines[2:], ["0\ta", "1\tb", "2\tc"])


if __name__ == "__main__":
    unittest.main()

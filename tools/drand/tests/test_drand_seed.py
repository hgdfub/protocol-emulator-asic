"""Tests for tools/drand/drand_seed.py: the RS-1 seed procedure of design v1 §6.2 as frozen at A1
(v1:471; isa.md §8.16.2 item 6), offline parts.

Rule under test (isa.md §8.16.2 item 6): S = SHA-256(the gate commit id as 40 lowercase ASCII hex characters ||
the 32 raw bytes of the randomness of the first drand quicknet round after the report time + 60 s); yosys
`mutate -seed` = first 4 bytes of S big-endian AND 0x7FFFFFFF; generator byte stream = SHA-256(S || i), i a
4-byte big-endian counter from 0. Test vector (isa.md §8.16.2): commit 84b3b25a…, round 32591601, randomness
edd639aa… -> S = 6734…52dc, stream starts 024beade01d7bf98.
Data-source checks (drand receipt §5, §6, §8): every fetched beacon must have the
requested round, randomness = sha256(signature), identical fields across endpoints, and the chain info must
recompute to the pinned chain hash; a tag object id must not be taken for the commit id.

Fixtures are the beacon and chain-info JSON saved on 2026-09-29 in docs/plans/2026-09-29-drand/.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tools/drand/tests/test_drand_seed.py
"""
import copy
import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import drand_seed as ds  # noqa: E402

REPO = HERE.parents[2]
FIX = REPO / "docs" / "plans" / "2026-09-29-drand"
COMMIT = "84b3b25a83fdcb347aedbc059b0c59c1e1ff43eb"
RAND = "edd639aa2fe857674ccbd05a1e8f49e6ba2e69e143f53869ba8159e4ab97d1c5"
S_HEX = "6734935963eb111f83dda48fcda1e8b1808085e591b8cd7f50a9f9f7b55552dc"
GENESIS, PERIOD = 1692803367, 3


def load(name):
    return json.loads((FIX / name).read_text())


class RoundSelection(unittest.TestCase):
    def test_boundary_is_not_after(self):
        # T + 60 = 1790578164 is exactly the time of round 32591600; "after" is strict -> 32591601
        self.assertEqual(ds.first_round_after(1790578104, GENESIS, PERIOD), 32591601)

    def test_one_second_past_boundary(self):
        self.assertEqual(ds.first_round_after(1790578105, GENESIS, PERIOD), 32591601)
        self.assertEqual(ds.first_round_after(1790578107, GENESIS, PERIOD), 32591602)

    def test_delay_is_60_seconds_by_default(self):
        t = 1790578000
        self.assertEqual(ds.first_round_after(t, GENESIS, PERIOD),
                         ds.first_round_after(t + 60, GENESIS, PERIOD, delay=0))

    def test_round_time_strictly_after_report_plus_delay(self):
        for t in range(1790578100, 1790578112):
            r = ds.first_round_after(t, GENESIS, PERIOD)
            self.assertGreater(ds.round_time(r, GENESIS, PERIOD), t + 60)
            self.assertLessEqual(ds.round_time(r - 1, GENESIS, PERIOD), t + 60)

    def test_report_before_genesis_rejected(self):
        # negative control "r* = 0": a report time before the chain existed is an error, not round 1
        with self.assertRaises(ValueError):
            ds.first_round_after(GENESIS - 1000, GENESIS, PERIOD)


class SeedDerivation(unittest.TestCase):
    def test_vector_S(self):
        self.assertEqual(ds.seed(COMMIT, RAND).hex(), S_HEX)

    def test_vector_stream_prefix(self):
        self.assertEqual(ds.stream(bytes.fromhex(S_HEX), 8).hex(), "024beade01d7bf98")

    def test_stream_blocks_concatenate(self):
        s = bytes.fromhex(S_HEX)
        expect = hashlib.sha256(s + (0).to_bytes(4, "big")).digest() + hashlib.sha256(s + (1).to_bytes(4, "big")).digest()
        self.assertEqual(ds.stream(s, 64), expect)
        self.assertEqual(ds.stream(s, 40), expect[:40])

    def test_vector_mutate_seed(self):
        self.assertEqual(ds.mutate_seed(bytes.fromhex(S_HEX)), 1731498841)

    def test_mutate_seed_masks_bit_31(self):
        self.assertEqual(ds.mutate_seed(bytes.fromhex("ff" * 32)), 0x7FFFFFFF)

    def test_bad_commit_forms_rejected(self):
        for bad in (COMMIT.upper(), COMMIT[:39], COMMIT + "0", "g" + COMMIT[1:], "e26ba30d" * 8):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ds.seed(bad, RAND)

    def test_bad_randomness_forms_rejected(self):
        for bad in (RAND[:62], RAND + "00", "zz" + RAND[2:]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ds.seed(COMMIT, bad)


class BeaconChecks(unittest.TestCase):
    def setUp(self):
        self.b = load("r32591601_api.drand.sh.json")

    def test_good_beacon_returns_randomness(self):
        self.assertEqual(ds.check_beacon(self.b, 32591601), RAND)

    def test_wrong_round_rejected(self):
        with self.assertRaises(ValueError):
            ds.check_beacon(self.b, 32591602)

    def test_tampered_randomness_rejected(self):
        b = copy.deepcopy(self.b)
        b["randomness"] = ("0" if b["randomness"][0] != "0" else "1") + b["randomness"][1:]
        with self.assertRaises(ValueError):
            ds.check_beacon(b, 32591601)

    def test_tampered_signature_rejected(self):
        b = copy.deepcopy(self.b)
        b["signature"] = ("0" if b["signature"][0] != "0" else "1") + b["signature"][1:]
        with self.assertRaises(ValueError):
            ds.check_beacon(b, 32591601)

    def test_missing_field_rejected(self):
        b = copy.deepcopy(self.b)
        del b["signature"]
        with self.assertRaises(ValueError):
            ds.check_beacon(b, 32591601)


class Agreement(unittest.TestCase):
    NAMES = ("r32591601_api.drand.sh.json", "r32591601_api2.drand.sh.json",
             "r32591601_api3.drand.sh.json", "r32591601_drand.cloudflare.com.json")

    def beacons(self):
        return [(n, load(n)) for n in self.NAMES]

    def test_four_endpoints_agree(self):
        self.assertEqual(ds.agree(self.beacons(), min_endpoints=2), RAND)

    def test_one_endpoint_is_not_enough(self):
        with self.assertRaises(ValueError):
            ds.agree(self.beacons()[:1], min_endpoints=2)

    def test_disagreement_rejected(self):
        bs = self.beacons()
        other = copy.deepcopy(bs[3][1])
        other["signature"] = load("r32591600_api.drand.sh.json")["signature"]
        bs[3] = (bs[3][0], other)
        with self.assertRaises(ValueError):
            ds.agree(bs, min_endpoints=2)


class ChainInfo(unittest.TestCase):
    def test_quicknet_info_matches_pin(self):
        info = load("info_api_52db9ba7.json")
        ds.check_info(info, ds.QUICKNET)  # must not raise

    def test_default_chain_rejected(self):
        with self.assertRaises(ValueError):
            ds.check_info(load("info_api_8990e7a9.json"), ds.QUICKNET)

    def test_tampered_public_key_rejected(self):
        info = load("info_api_52db9ba7.json")
        info["public_key"] = "00" + info["public_key"][2:]
        with self.assertRaises(ValueError):
            ds.check_info(info, ds.QUICKNET)

    def test_hash_field_alone_is_not_trusted(self):
        # a forged info that copies the pinned hash string but carries another period must still be red
        info = load("info_api_52db9ba7.json")
        info["period"] = 30
        with self.assertRaises(ValueError):
            ds.check_info(info, ds.QUICKNET)

    def test_scheme_id_differs_rejected(self):
        # schemeID is not part of the chain hash preimage, so it needs its own check
        info = load("info_api_52db9ba7.json")
        info["schemeID"] = "pedersen-bls-chained"
        with self.assertRaises(ValueError):
            ds.check_info(info, ds.QUICKNET)

    def test_beacon_id_differs_rejected(self):
        # beaconID enters the chain hash preimage but is not a top-level field: only the recomputation sees it
        # (added after mutant m13 survived)
        info = load("info_api_52db9ba7.json")
        info["metadata"] = {"beaconID": "evmnet"}
        with self.assertRaises(ValueError):
            ds.check_info(info, ds.QUICKNET)

    def test_hash_field_differs_rejected(self):
        info = load("info_api_52db9ba7.json")
        info["hash"] = "8990e7a9aaed2ffed73dbd7092123d6f289930540d7651336225dc172e51b2ce"
        with self.assertRaises(ValueError):
            ds.check_info(info, ds.QUICKNET)


class CommitResolution(unittest.TestCase):
    """A tag object id must not be used in place of the commit id (drand receipt §6; alt C)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        r = cls.tmp.name
        env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
               "GIT_COMMITTER_EMAIL": "t@example.invalid", "PATH": "/usr/bin:/bin", "HOME": r}
        def git(*a):
            return subprocess.run(["git", "-C", r, *a], check=True, capture_output=True, text=True, env=env).stdout.strip()
        git("init", "-q")
        pathlib.Path(r, "f").write_text("x\n")
        git("add", "f")
        git("commit", "-q", "-m", "c")
        git("tag", "-a", "gate", "-m", "annotated")
        cls.commit = git("rev-parse", "HEAD")
        cls.tagobj = git("rev-parse", "gate")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_ref_resolves_to_commit(self):
        self.assertEqual(ds.resolve_commit(self.tmp.name, "gate"), self.commit)

    def test_commit_id_accepted(self):
        self.assertEqual(ds.assert_commit_id(self.tmp.name, self.commit), self.commit)

    def test_tag_object_id_rejected(self):
        self.assertNotEqual(self.tagobj, self.commit)
        with self.assertRaises(ValueError):
            ds.assert_commit_id(self.tmp.name, self.tagobj)


class Fetch(unittest.TestCase):
    """fetch() reads one URL with a self-reported User-Agent and a timeout; file:// URLs keep the test offline."""

    def test_reads_json(self):
        url = (FIX / "r32591601_api.drand.sh.json").as_uri()
        self.assertEqual(ds.fetch_json(url, user_agent="protoemu-drand-test", timeout=5)["round"], 32591601)

    def test_missing_resource_raises(self):
        url = (FIX / "no-such-file.json").as_uri()
        with self.assertRaises(OSError):
            ds.fetch_json(url, user_agent="protoemu-drand-test", timeout=5)

    def test_non_json_raises(self):
        url = (FIX / "01_chains.txt").as_uri()
        with self.assertRaises(ValueError):
            ds.fetch_json(url, user_agent="protoemu-drand-test", timeout=5)

    def test_user_agent_required(self):
        url = (FIX / "r32591601_api.drand.sh.json").as_uri()
        with self.assertRaises(ValueError):
            ds.fetch_json(url, user_agent="", timeout=5)


if __name__ == "__main__":
    unittest.main()

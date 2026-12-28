#!/usr/bin/env python3
"""drand quicknet seed procedure for RS-1 (design v1 §6.2 as frozen at A1, v1:471; isa.md §8.16.2 item 6).

Standard library only. Offline functions derive the round and the seed; fetch_json reads one beacon or chain
info document. BLS signature verification is not here: it runs offline in the drand client image on the
build machine (W3 plan W3-6b); the checks here (round, randomness = sha256(signature), endpoint agreement,
chain hash) are consistency checks, not authenticity (drand receipt §4, file 15).

  S        = SHA-256(commit id as 40 lowercase ASCII hex || 32 raw bytes of the round's randomness)
  round r* = first quicknet round whose time is strictly after the report time T + 60 s
  mutate   = first 4 bytes of S, big-endian, AND 0x7FFFFFFF (yosys `mutate -seed`)
  stream   = SHA-256(S || i) for i = 0, 1, ..., i a 4-byte big-endian counter, concatenated

Usage:
  drand_seed.py round --report-time T          print r* and its round time (T = UNIX seconds)
  drand_seed.py derive --repo DIR --commit ID --report-time T BEACON.json [BEACON.json ...]
                                               check the beacons (>= 2 endpoints) and print S, mutate seed and
                                               the first 8 stream bytes; exit 1 on any failed check
  drand_seed.py fetch --url URL --user-agent UA --out FILE
                                               save one JSON document (timeout 10 s, no retry)
"""
import argparse
import hashlib
import json
import re
import struct
import subprocess
import sys
import urllib.request

# quicknet chain info as pinned on 2026-09-29 (drand receipt §1; docs/plans/2026-09-29-drand/info_api_52db9ba7.json)
QUICKNET = {
    "hash": "52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971",
    "public_key": "83cf0f2896adee7eb8b5f01fcad3912212c437e0073e911fb90022d3e760183c8c4b450b6a0a6c3ac6a5776a2d1064510d1fec758c921cc22b0e17e63aaf4bcb5ed66304de9cf809bd274ca73bab4af5a6e9c76a4bc09e76eae8991ef5ece45a",
    "period": 3,
    "genesis_time": 1692803367,
    "groupHash": "f477d5c89f21a17c863a7f937c6a6d15859414d2be09cd448d4279af331c5d3e",
    "schemeID": "bls-unchained-g1-rfc9380",
    "beaconID": "quicknet",
}
DELAY_S = 60
_COMMIT = re.compile(r"[0-9a-f]{40}")
_HEX = re.compile(r"[0-9a-f]+")


def round_time(r, genesis, period):
    return genesis + (r - 1) * period


def first_round_after(t_report, genesis, period, delay=DELAY_S):
    t = t_report + delay
    if t < genesis:
        raise ValueError(f"report time + {delay} s = {t} is before the chain genesis {genesis}")
    r = (t - genesis) // period + 2
    assert round_time(r, genesis, period) > t >= round_time(r - 1, genesis, period)
    return r


def seed(commit_hex, randomness_hex):
    if not isinstance(commit_hex, str) or not _COMMIT.fullmatch(commit_hex):
        raise ValueError(f"commit id must be 40 lowercase hex characters: {commit_hex!r}")
    if not isinstance(randomness_hex, str) or len(randomness_hex) != 64 or not _HEX.fullmatch(randomness_hex):
        raise ValueError(f"randomness must be 64 lowercase hex characters: {randomness_hex!r}")
    return hashlib.sha256(commit_hex.encode("ascii") + bytes.fromhex(randomness_hex)).digest()


def mutate_seed(s):
    return int.from_bytes(s[:4], "big") & 0x7FFFFFFF


def stream(s, n):
    out = bytearray()
    i = 0
    while len(out) < n:
        out += hashlib.sha256(s + i.to_bytes(4, "big")).digest()
        i += 1
    return bytes(out[:n])


def check_beacon(beacon, r_star):
    try:
        rnd, randomness, signature = beacon["round"], beacon["randomness"], beacon["signature"]
    except (KeyError, TypeError) as e:
        raise ValueError(f"beacon lacks a field: {e}") from None
    if rnd != r_star:
        raise ValueError(f"beacon round {rnd} != requested round {r_star}")
    try:
        sig = bytes.fromhex(signature)
    except ValueError:
        raise ValueError("signature is not hex") from None
    if hashlib.sha256(sig).hexdigest() != randomness:
        raise ValueError("randomness != sha256(signature)")
    return randomness


def agree(named_beacons, min_endpoints=2):
    if len(named_beacons) < min_endpoints:
        raise ValueError(f"{len(named_beacons)} endpoint(s), need at least {min_endpoints}")
    fields = {(b.get("round"), b.get("randomness"), b.get("signature")) for _, b in named_beacons}
    if len(fields) != 1:
        raise ValueError("endpoints disagree: " + ", ".join(n for n, _ in named_beacons))
    return next(iter(fields))[1]


def chain_hash(info):
    # sha256(uint32be(period) || int64be(genesis) || public_key || groupHash || beaconID unless "default")
    h = hashlib.sha256()
    h.update(struct.pack(">I", info["period"]))
    h.update(struct.pack(">q", info["genesis_time"]))
    h.update(bytes.fromhex(info["public_key"]))
    h.update(bytes.fromhex(info["groupHash"]))
    beacon_id = info.get("metadata", {}).get("beaconID", "")
    if beacon_id and beacon_id != "default":
        h.update(beacon_id.encode())
    return h.hexdigest()


def check_info(info, pinned):
    try:
        recomputed = chain_hash(info)
    except (KeyError, ValueError, TypeError, struct.error) as e:
        raise ValueError(f"chain info malformed: {e}") from None
    if recomputed != pinned["hash"]:
        raise ValueError(f"recomputed chain hash {recomputed} != pinned {pinned['hash']}")
    for k in ("public_key", "period", "genesis_time", "groupHash", "schemeID"):
        if info.get(k) != pinned[k]:
            raise ValueError(f"chain info field {k} differs from the pin")
    if info.get("hash") != pinned["hash"]:
        raise ValueError("chain info hash field differs from the pin")


def _git(repo, *args):
    p = subprocess.run(["git", "-C", repo, "--no-optional-locks", *args], capture_output=True, text=True)
    if p.returncode != 0:
        raise ValueError(f"git {' '.join(args)} failed: {p.stderr.strip()}")
    return p.stdout.strip()


def resolve_commit(repo, ref):
    return _git(repo, "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}")


def assert_commit_id(repo, commit_id):
    if not _COMMIT.fullmatch(commit_id or ""):
        raise ValueError(f"not a full lowercase commit id: {commit_id!r}")
    if _git(repo, "cat-file", "-t", commit_id) != "commit":
        raise ValueError(f"{commit_id} is not a commit object (a tag object id is not allowed)")
    return commit_id


def fetch_json(url, user_agent, timeout):
    if not user_agent:
        raise ValueError("a self-reported User-Agent is required (the default one is refused by some operators)")
    req = urllib.request.Request(url, headers={"User-Agent": user_agent})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        status = getattr(resp, "status", None)
        if status not in (None, 200):
            raise OSError(f"HTTP {status} for {url}")
        body = resp.read()
    try:
        return json.loads(body)
    except ValueError:
        raise ValueError(f"not JSON: {url}") from None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("round")
    a.add_argument("--report-time", type=int, required=True)
    d = sub.add_parser("derive")
    d.add_argument("--repo", required=True)
    d.add_argument("--commit", required=True)
    d.add_argument("--report-time", type=int, required=True)
    d.add_argument("beacons", nargs="+")
    f = sub.add_parser("fetch")
    f.add_argument("--url", required=True)
    f.add_argument("--user-agent", required=True)
    f.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "round":
            r = first_round_after(args.report_time, QUICKNET["genesis_time"], QUICKNET["period"])
            print(f"r*={r} round_time={round_time(r, QUICKNET['genesis_time'], QUICKNET['period'])}")
        elif args.cmd == "derive":
            commit = assert_commit_id(args.repo, args.commit)
            r = first_round_after(args.report_time, QUICKNET["genesis_time"], QUICKNET["period"])
            named = []
            for path in args.beacons:
                with open(path) as fh:
                    b = json.load(fh)
                check_beacon(b, r)
                named.append((path, b))
            randomness = agree(named, min_endpoints=2)
            s = seed(commit, randomness)
            print(f"commit={commit} r*={r} randomness={randomness}")
            print(f"S={s.hex()} mutate_seed={mutate_seed(s)} stream8={stream(s, 8).hex()}")
        else:
            doc = fetch_json(args.url, args.user_agent, timeout=10)
            with open(args.out, "w") as fh:
                json.dump(doc, fh, sort_keys=True)
                fh.write("\n")
            print(f"saved {args.out}")
    except (ValueError, OSError) as e:
        print(f"FAIL: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

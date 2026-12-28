#!/usr/bin/env python3
"""G-D lottery: draw 2 of the 10 published candidates (design v1:279; W9-GD item 1). Standard library only.

  S   = SHA-256(freeze commit id as 40 lowercase ASCII hex || the round's randomness as 32 raw bytes)
        (tools/drand/drand_seed.py seed(), the RS-1 seed rule of isa.md §8.16.2 item 6)
  B_j = SHA-256(S || j as 4-byte big-endian), j = 0, 1 (drand_seed.stream(S, 64), blocks 0 and 1)
  U_j = B_j read as an unsigned 256-bit big-endian integer
  L   = CANDIDATES below, the order of design v1:279 (index 0..9)
  i1  = U_0 mod 10;  first  = L[i1]
  L'  = L without L[i1], the other nine in their order;  i2 = U_1 mod 9;  second = L'[i2]
  (bias of "mod" on 2^256: below 10 / 2^256 per outcome, negligible)

Randomness (design v1 O2, owner 2026-09-28: drand public beacon): quicknet round r* = the first round whose time is
strictly after T + 60 s, T = the time the freeze commit id was reported (drand_seed.first_round_after); the
beacon must come from >= 2 endpoints that agree, with randomness = sha256(signature) (drand_seed checks). BLS
verification runs separately (tools/drand/verify_bls.mjs), as for RS-1.

Usage:
  draw.py draw --commit C --round R --randomness X
        draw from given inputs (R is recorded only; X decides)
  draw.py derive --repo DIR --commit C [--tag rtl-freeze] --report-time T BEACON.json [BEACON.json ...]
        check C is a commit object (and that the tag peels to it), select r*, check the beacons, then draw
Output lines (stable, for the receipt): candidates_sha256=..., commit=... round=... randomness=..., S=...,
U0_mod_10=..., U1_mod_9=..., first=INDEX:NAME, second=INDEX:NAME (INDEX = position in L). Exit 1 on any failed
check, with "FAIL: reason" on stderr.
"""
import argparse
import hashlib
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "drand"))
import drand_seed as ds  # noqa: E402

# design v1:279, in its order: 1-Wire、PS/2、JTAG、SWD、单主无仲裁 CAN 帧、WS2812、LIN 从机、Manchester、MDIO C22、SMBus+PEC
CANDIDATES = (
    "1-Wire",
    "PS/2",
    "JTAG",
    "SWD",
    "单主无仲裁 CAN 帧",  # CAN frame, single master, no arbitration
    "WS2812",
    "LIN 从机",  # LIN slave
    "Manchester",
    "MDIO C22",
    "SMBus+PEC",
)


def candidates_sha256(cands=CANDIDATES):
    return hashlib.sha256("".join(c + "\n" for c in cands).encode("utf-8")).hexdigest()


class Draw:
    def __init__(self, seed_hex, u0, u1, i1, i2, second_index):
        self.seed_hex, self.u0, self.u1 = seed_hex, u0, u1
        self.i1, self.i2, self.second_index = i1, i2, second_index
        self.first, self.second = CANDIDATES[i1], CANDIDATES[second_index]


def draw(commit_hex, randomness_hex):
    s = ds.seed(commit_hex, randomness_hex)  # validates both input formats
    blocks = ds.stream(s, 64)
    u0 = int.from_bytes(blocks[:32], "big")
    u1 = int.from_bytes(blocks[32:], "big")
    n = len(CANDIDATES)
    i1 = u0 % n
    rest = [i for i in range(n) if i != i1]
    i2 = u1 % (n - 1)
    return Draw(s.hex(), u0, u1, i1, i2, rest[i2])


def check_freeze_tag(repo, tag, commit_id):
    """The tag must exist and peel to commit_id, which must be a commit object id (not the tag object's id)."""
    ds.assert_commit_id(repo, commit_id)
    try:
        peeled = ds.resolve_commit(repo, f"refs/tags/{tag}")
    except ValueError as e:
        raise ValueError(f"tag {tag!r}: {e}") from None
    if peeled != commit_id:
        raise ValueError(f"tag {tag!r} peels to {peeled}, not {commit_id}")
    return commit_id


def receipt_lines(commit, rnd, randomness, d):
    return [
        f"candidates_sha256={candidates_sha256()}",
        f"commit={commit} round={rnd} randomness={randomness}",
        f"S={d.seed_hex}",
        f"U0_mod_10={d.i1} U1_mod_9={d.i2}",
        f"first={d.i1}:{d.first}",
        f"second={d.second_index}:{d.second}",
    ]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("draw")
    a.add_argument("--commit", required=True)
    a.add_argument("--round", type=int, required=True)
    a.add_argument("--randomness", required=True)
    d = sub.add_parser("derive")
    d.add_argument("--repo", required=True)
    d.add_argument("--commit", required=True)
    d.add_argument("--tag")
    d.add_argument("--report-time", type=int, required=True)
    d.add_argument("beacons", nargs="+")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "draw":
            res = draw(args.commit, args.randomness)
            lines = receipt_lines(args.commit, args.round, args.randomness, res)
        else:
            commit = ds.assert_commit_id(args.repo, args.commit)
            if args.tag is not None:
                check_freeze_tag(args.repo, args.tag, commit)
            r = ds.first_round_after(args.report_time, ds.QUICKNET["genesis_time"], ds.QUICKNET["period"])
            named = []
            for path in args.beacons:
                with open(path) as fh:
                    b = json.load(fh)
                ds.check_beacon(b, r)
                named.append((path, b))
            randomness = ds.agree(named, min_endpoints=2)
            res = draw(commit, randomness)
            lines = receipt_lines(commit, r, randomness, res)
    except (ValueError, OSError) as e:
        print(f"FAIL: {e}", file=sys.stderr)
        return 1
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())

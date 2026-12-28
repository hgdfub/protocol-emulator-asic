#!/usr/bin/env python3
"""Tier-D order of attempts: a commit id and a drand round's randomness order the census list
(docs/plans/w11/tierd/PLAN.md "Order"; W11-TIERD-CENSUS item 5). Standard library only.

  L   = the rows of CENSUS.tsv whose verdict is IN, in the order of the file (byte order of the decoder id); n entries
  S   = SHA-256(commit id as 40 lowercase ASCII hex || the round's randomness as 32 raw bytes)
        (tools/drand/drand_seed.py seed(), the seed rule of the G-D draw, tools/gd/draw.py)
  B_i = SHA-256(S || i as 4-byte big-endian), i = 0 .. n-2   (drand_seed.stream(S, 32 * (n - 1)), block i)
  U_i = B_i read as an unsigned 256-bit big-endian integer
  Fisher-Yates, for i = 0 .. n-2 in this order:  swap L[i] with L[i + (U_i mod (n - i))]
  The result is the order of the attempts, first to last.
  (bias of "mod" on 2^256: below n / 2^256 per outcome, negligible)

This script fetches nothing and selects no round: the round and its randomness are checked and supplied by the
caller (tools/drand/drand_seed.py and verify_bls.mjs, as for the G-D draw). --round is recorded only.

Usage:
  order.py list  --census CENSUS.tsv
        print the IN list (index from 0) and its digest; no draw
  order.py order --commit C --round R --randomness X --census CENSUS.tsv
        print the order of the attempts (position from 1)
Output lines (stable, for the receipt):
  census_sha256=<sha256 of the file's bytes>
  in_list_sha256=<sha256 of the IN ids, each followed by one line feed, in file order> n=<count>
  commit=... round=... randomness=...          (order only)
  S=...                                        (order only)
  <position or index><TAB><decoder id>         one line per entry
Exit 1 on any failed check, with "FAIL: reason" on stderr and nothing on stdout.

The census file: TSV, first line a header whose first three columns are id, name, verdict; rows in strictly
increasing byte order of id; verdict is IN, OUT:C1 .. OUT:C7 or UNDECIDED. A file with an UNDECIDED row is refused:
the list is not fixed until every row is settled.
"""
import argparse
import hashlib
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "drand"))
import drand_seed as ds  # noqa: E402

_VERDICT = re.compile(r"IN|OUT:C[1-7]|UNDECIDED")


def list_sha256(ids):
    return hashlib.sha256("".join(i + "\n" for i in ids).encode("utf-8")).hexdigest()


def read_in_list(path):
    """The ids of the IN rows in file order; ValueError if the file is not a settled census."""
    text = pathlib.Path(path).read_bytes().decode("utf-8")
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    if not lines:
        raise ValueError(f"{path}: empty file")
    if lines[0].split("\t")[:3] != ["id", "name", "verdict"]:
        raise ValueError(f"{path}: the header must start with id, name, verdict")
    ids, in_ids, undecided = [], [], []
    for n, line in enumerate(lines[1:], start=2):
        f = line.split("\t")
        if len(f) < 3:
            raise ValueError(f"{path}:{n}: fewer than 3 columns")
        dec_id, verdict = f[0], f[2]
        if not dec_id:
            raise ValueError(f"{path}:{n}: empty id")
        if not _VERDICT.fullmatch(verdict):
            raise ValueError(f"{path}:{n}: verdict {verdict!r} is not IN, OUT:C1..OUT:C7 or UNDECIDED")
        if ids and not ids[-1].encode("utf-8") < dec_id.encode("utf-8"):
            raise ValueError(f"{path}:{n}: id {dec_id!r} is not after {ids[-1]!r} in byte order (or is a duplicate)")
        ids.append(dec_id)
        if verdict == "IN":
            in_ids.append(dec_id)
        elif verdict == "UNDECIDED":
            undecided.append(dec_id)
    if undecided:
        raise ValueError(f"{path}: {len(undecided)} UNDECIDED row(s), the list is not fixed: {', '.join(undecided)}")
    if not in_ids:
        raise ValueError(f"{path}: no IN row")
    return in_ids


class Order:
    def __init__(self, seed_hex, order, steps):
        self.seed_hex, self.order, self.steps = seed_hex, order, steps  # steps: (i, U_i mod (n - i)) per swap


def shuffle(commit_hex, randomness_hex, ids):
    s = ds.seed(commit_hex, randomness_hex)  # validates both input formats
    lst = list(ids)
    n = len(lst)
    if n == 0:
        raise ValueError("empty list")
    if len(set(lst)) != n:
        raise ValueError("duplicate entries in the list")
    blocks = ds.stream(s, 32 * (n - 1))
    steps = []
    for i in range(n - 1):
        u = int.from_bytes(blocks[32 * i:32 * i + 32], "big")
        r = u % (n - i)
        lst[i], lst[i + r] = lst[i + r], lst[i]
        steps.append((i, r))
    return Order(s.hex(), lst, steps)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("list")
    a.add_argument("--census", required=True)
    b = sub.add_parser("order")
    b.add_argument("--commit", required=True)
    b.add_argument("--round", type=int, required=True)
    b.add_argument("--randomness", required=True)
    b.add_argument("--census", required=True)
    args = ap.parse_args(argv)
    try:
        ids = read_in_list(args.census)
        lines = [
            "census_sha256=" + hashlib.sha256(pathlib.Path(args.census).read_bytes()).hexdigest(),
            f"in_list_sha256={list_sha256(ids)} n={len(ids)}",
        ]
        if args.cmd == "list":
            lines += [f"{k}\t{x}" for k, x in enumerate(ids)]
        else:
            res = shuffle(args.commit, args.randomness, ids)
            lines += [
                f"commit={args.commit} round={args.round} randomness={args.randomness}",
                f"S={res.seed_hex}",
            ]
            lines += [f"{k}\t{x}" for k, x in enumerate(res.order, start=1)]
    except (ValueError, OSError) as e:
        print(f"FAIL: {e}", file=sys.stderr)
        return 1
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())

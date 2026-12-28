#!/usr/bin/env python3
"""W11-R4 site selection: from a 32-byte seed, 20 upset sites and 5 reserves per row, uniform over the row's
candidate set. Deterministic; integers and SHA-256 only (no floating point, no random module, no clock).

  select.py --seed HEX64 --candidates DIR [--sites 20] [--reserves 5] [--label TEXT] [--out FILE]

Inputs (DIR, each file at the sha256 DIR/SHA256SUMS gives; a file that differs is refused):
  flops.tsv        the flip-flops, index 0..F-1 in byte order of the instance name (tools/r4/r4flops.py)
  rows.tsv         the rows in their fixed order: 'ID <tab> KEY <tab> cycles file'
  cycles-ID.tsv    the row's recorded span: first_cycle, n_cycles = C (bench cycles first .. first + C - 1)
Candidate set of a row: every (flip-flop f, cycle c), F x C of them; candidate number k = f * C + (c - first),
0 <= k < N = F * C.

The rule (PLAN.md section 4):
  S    = the 32-byte seed (64 lowercase hex digits on the command line)
  B_i  = SHA-256(S || i), i = 0, 1, 2, ... as a 4-byte big-endian counter     (the stream of tools/drand/drand_seed.py)
  U_i  = B_i read as an unsigned 256-bit big-endian integer
  One counter runs through the whole selection. Rows in the order of rows.tsv; for each row first its sites
  1..20, then its reserves 1..5. To draw one candidate of a row with N candidates: take the next U_i; if
  U_i >= floor(2^256 / N) * N the block is rejected (so that k is exactly uniform); else k = U_i mod N; if k was
  already drawn for this row the block is rejected (no site twice); else k is the draw. A rejected block is used up.
  f = k div C, c = first + (k mod C).
Reserves are used in their order, only when a site cannot be injected for a mechanical reason.

Output (stdout or --out), tab separated, one line per draw:
  row_id  role(site|reserve)  ordinal  counter_i  k  flop_index  instance  region  cycle  tape_cycle  key [label]
preceded by '#' header lines: the seed, the sha256 of every input file, F, and per row C and N.
Exit 0; 1 on a refusal (reason on stderr); 2 on a usage error."""
import argparse
import hashlib
import os
import re
import sys

TWO256 = 1 << 256


class Refuse(Exception):
    pass


def block(seed, i):
    """B_i = SHA-256(S || i as 4-byte big-endian)"""
    return hashlib.sha256(seed + i.to_bytes(4, "big")).digest()


def draw(u, n):
    """the candidate a 256-bit value u gives for n candidates, or None if u is rejected"""
    limit = (TWO256 // n) * n
    if u >= limit:
        return None
    return u % n


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def read_sums(d):
    p = os.path.join(d, "SHA256SUMS")
    if not os.path.isfile(p):
        raise Refuse(f"no {p}")
    out = {}
    for l in open(p):
        m = re.fullmatch(r"([0-9a-f]{64})  (\S+)\n?", l)
        if not m:
            raise Refuse(f"{p}: cannot read line {l!r}")
        out[m.group(2)] = m.group(1)
    return out


def pinned(d, name, sums):
    p = os.path.join(d, name)
    if name not in sums:
        raise Refuse(f"{name} is not in SHA256SUMS")
    if not os.path.isfile(p):
        raise Refuse(f"no {p}")
    got = sha256_file(p)
    if got != sums[name]:
        raise Refuse(f"{name}: sha256 {got} is not the {sums[name]} of SHA256SUMS")
    return p, got


def data_lines(path):
    return [l.rstrip("\n").split("\t") for l in open(path) if l.strip() and not l.startswith("#")]


def read_candidates(d):
    sums = read_sums(d)
    fp, fsha = pinned(d, "flops.tsv", sums)
    flops = data_lines(fp)
    if not flops or any(len(r) != 7 for r in flops) or [r[0] for r in flops] != [str(i) for i in range(len(flops))]:
        raise Refuse("flops.tsv: 7 columns and indices 0..F-1 in order wanted")
    names = [r[1].encode() for r in flops]
    if names != sorted(names) or len(set(names)) != len(names):
        raise Refuse("flops.tsv: instances are not in strict byte order")
    rp, rsha = pinned(d, "rows.tsv", sums)
    rows = []
    for r in data_lines(rp):
        if len(r) != 3:
            raise Refuse("rows.tsv: 3 columns wanted")
        cp, csha = pinned(d, r[2], sums)
        c = data_lines(cp)
        if len(c) != 1 or len(c[0]) != 7 or c[0][0] != r[1]:
            raise Refuse(f"{r[2]}: one line of 7 columns for key {r[1]} wanted")
        R, e, first, last, n = (int(x) for x in c[0][1:6])
        if first != R or n != e or last != first + n - 1 or n < 1:
            raise Refuse(f"{r[2]}: inconsistent span")
        rows.append({"id": r[0], "key": r[1], "file": r[2], "sha": csha, "R": R, "first": first, "n": n})
    if not rows or len(set(r["id"] for r in rows)) != len(rows):
        raise Refuse("rows.tsv: no rows, or a row id twice")
    return flops, fsha, rows, rsha


def select(seed, n_flops, rows, n_sites, n_reserves):
    """-> [(row, role, ordinal, counter, k, flop index, cycle)] by the rule of the header"""
    out, i = [], 0
    for row in rows:
        c = row["n"]
        n = n_flops * c
        if n < n_sites + n_reserves:
            raise Refuse(f"row {row['id']}: {n} candidates, fewer than the {n_sites + n_reserves} draws")
        seen, got = set(), []
        while len(got) < n_sites + n_reserves:
            if i >= 1 << 32:
                raise Refuse("the 4-byte counter ran out")
            k = draw(int.from_bytes(block(seed, i), "big"), n)
            i += 1
            if k is None or k in seen:
                continue
            seen.add(k)
            got.append((i - 1, k))
        for j, (ctr, k) in enumerate(got):
            role, o = ("site", j + 1) if j < n_sites else ("reserve", j - n_sites + 1)
            out.append((row, role, o, ctr, k, k // c, row["first"] + k % c))
    return out


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", required=True)
    ap.add_argument("--candidates", required=True)
    ap.add_argument("--sites", type=int, default=20)
    ap.add_argument("--reserves", type=int, default=5)
    ap.add_argument("--label", default="")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    if not re.fullmatch(r"[0-9a-f]{64}", a.seed) or a.sites < 1 or a.reserves < 0 or "\t" in a.label or "\n" in a.label:
        print("select.py: --seed must be 64 lowercase hex digits (32 bytes)", file=sys.stderr)
        return 2
    try:
        flops, fsha, rows, rsha = read_candidates(a.candidates)
        sel = select(bytes.fromhex(a.seed), len(flops), rows, a.sites, a.reserves)
    except Refuse as e:
        print(f"select.py: REFUSE {e}", file=sys.stderr)
        return 1
    lines = []
    if a.label:
        lines.append(f"# LABEL {a.label}")
    lines.append(f"# W11-R4 selected sites; seed={a.seed} sites_per_row={a.sites} reserves_per_row={a.reserves}")
    lines.append(f"# flops_sha256={fsha} n_flops={len(flops)} rows_sha256={rsha}")
    for r in rows:
        lines.append(f"# row {r['id']} key={r['key']} cycles_sha256={r['sha']} first_cycle={r['first']} "
                     f"n_cycles={r['n']} n_candidates={len(flops) * r['n']}")
    lines.append("# row_id\trole\tordinal\tcounter_i\tk\tflop_index\tinstance\tregion\tcycle\ttape_cycle\tkey"
                 + ("\tlabel" if a.label else ""))
    for row, role, o, ctr, k, f, cyc in sel:
        p = [row["id"], role, o, ctr, k, f, flops[f][1], flops[f][4], cyc, cyc - row["R"], row["key"]]
        if a.label:
            p.append(a.label)
        lines.append("\t".join(str(x) for x in p))
    text = "\n".join(lines) + "\n"
    if a.out:
        with open(a.out, "w") as f:
            f.write(text)
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

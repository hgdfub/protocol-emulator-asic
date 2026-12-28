#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Verdict of the harden job's pctest step (W6-F1b item N5a, 2026-12-01; env/harden/harden-job.sh step_pctest).

The pctest step proves the product precheck path: the Tiny Tapeout precheck (tt-support-tools d66cf179,
precheck/precheck.py --tech ihp-sg13cmos5l, image protoemu-precheck:p0) run under the job on a known-good GDS (the
P0-3 spike h1 GDS, 9 rows ✅ on 2026-09-28) staged as a TT submission (GDS and LEF in tt_submission/, info.yaml above),
and on its copy with one TopMetal1 (126/0) rectangle (tools/gates/add_forbidden_shape.py). This tool reads the two
results.md tables and the two precheck exit codes.

PASS only when
  good: exit 0; the table's rows are exactly ROWS below, in that order; every result cell is exactly "✅";
  bad:  exit != 0; the same rows; "KLayout Checks" is "❌ Fail: Forbidden layer TopMetal1.drawing found in <gds>";
        "Layer check" is exactly "❌ Fail: Invalid layers in GDS: {(126, 0)}"; every other result cell is exactly "✅"
        (as gbneg-d of 2026-09-28; any other ❌ means the copy is red for a reason other than the planted shape).
ROWS are the checks precheck.py at d66cf179 runs for ihp-sg13cmos5l (its checks list, techs filter); a re-pin of
tt-support-tools must re-derive them.

usage: pctest_judge.py --good-md RESULTS.md --good-rc N --bad-md RESULTS.md --bad-rc N
Summary (stdout): "PCTEST RESULT PASS (good: exit 0, 9 rows ✅; bad: exit E, ❌ exactly KLayout Checks + Layer check
{(126, 0)}, 7 rows ✅)" or "PCTEST RESULT FAIL (n problems): <problem>; ...", or "pctest_judge: <file>: <reason>" for an
unreadable or malformed table. Exit 0 PASS, 1 FAIL, 2 malformed table or usage."""
import argparse
import re
import sys

ROWS = [
    "KLayout pin label overlapping drawing",
    "KLayout SG13CMOS5L DRC",
    "KLayout zero area",
    "KLayout Checks",
    "Pin check",
    "Boundary check",
    "Layer check",
    "Cell name check",
    "Analog pin check",
]
OK = "✅"
LAYER_BAD = "❌ Fail: Invalid layers in GDS: {(126, 0)}"
KLAYOUT_BAD_PREFIX = "❌ Fail: Forbidden layer TopMetal1.drawing found in "
HEADER = "| Check | Result |"
SEP = re.compile(r"^\|-+\|-+\|$")
ROW = re.compile(r"^\| (.+?) \| (.*) \|$")


class Malformed(Exception):
    pass


def read_table(path):
    """[(name, result), ...] of the results table; Malformed on no table, no rows or a repeated row."""
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except (OSError, UnicodeDecodeError) as e:
        raise Malformed(f"{path}: unreadable ({e})")
    try:
        i = lines.index(HEADER)
    except ValueError:
        raise Malformed(f"{path}: no results table (no line '{HEADER}')")
    if i + 1 >= len(lines) or not SEP.match(lines[i + 1]):
        raise Malformed(f"{path}: no results table (no separator line after the header)")
    rows, seen = [], set()
    for line in lines[i + 2:]:
        m = ROW.match(line)
        if not m:
            break
        name, result = m.group(1), m.group(2)
        if name in seen:
            raise Malformed(f"{path}: row '{name}' twice")
        seen.add(name)
        rows.append((name, result))
    if not rows:
        raise Malformed(f"{path}: no rows in the results table")
    return rows


def row_problems(side, rows):
    names = [n for n, _ in rows]
    if names == ROWS:
        return []
    missing = [n for n in ROWS if n not in names]
    extra = [n for n in names if n not in ROWS]
    parts = [f"missing {n}" for n in missing] + [f"unexpected {n}" for n in extra]
    if not parts:
        parts = ["out of order"]
    return [f"{side}: rows differ from the pinned precheck's {len(ROWS)} ({', '.join(parts)})"]


def short(text, n=160):
    return text if len(text) <= n else text[:n] + "..."


def judge(good, good_rc, bad, bad_rc):
    problems = []
    if good_rc != 0:
        problems.append(f"good: exit {good_rc}")
    problems += row_problems("good", good)
    for name, result in good:
        if result != OK:
            if result.startswith("❌"):
                problems.append(f"good: {name} {short(result)}")
            else:
                problems.append(f"good: {name} '{short(result)}' is not exactly {OK}")
    if bad_rc == 0:
        problems.append("bad: exit 0")
    problems += row_problems("bad", bad)
    res = dict(bad)
    for name in ("Layer check", "KLayout Checks"):
        got = res.get(name)
        if got is None:
            continue
        if not got.startswith("❌"):
            problems.append(f"bad: {name} not ❌ ('{short(got)}')")
        elif name == "Layer check" and got != LAYER_BAD:
            problems.append(f"bad: Layer check is '{short(got)}', want '{LAYER_BAD}'")
        elif name == "KLayout Checks" and not (got.startswith(KLAYOUT_BAD_PREFIX) and got.endswith(".gds")):
            problems.append(f"bad: KLayout Checks is '{short(got)}', want '{KLAYOUT_BAD_PREFIX}<gds>'")
    for name, result in bad:
        if name in ("Layer check", "KLayout Checks") or result == OK:
            continue
        if result.startswith("❌"):
            problems.append(f"bad: unexpected ❌ {name}: {short(result)}")
        else:
            problems.append(f"bad: {name} '{short(result)}' is not exactly {OK}")
    return problems


def main(argv=None):
    ap = argparse.ArgumentParser(prog="pctest_judge.py")
    ap.add_argument("--good-md", required=True)
    ap.add_argument("--good-rc", required=True, type=int)
    ap.add_argument("--bad-md", required=True)
    ap.add_argument("--bad-rc", required=True, type=int)
    a = ap.parse_args(argv)
    try:
        good = read_table(a.good_md)
        bad = read_table(a.bad_md)
    except Malformed as e:
        print(f"pctest_judge: {e}")
        return 2
    problems = judge(good, a.good_rc, bad, a.bad_rc)
    if problems:
        print(f"PCTEST RESULT FAIL ({len(problems)} problems): " + "; ".join(problems))
        return 1
    n_ok = sum(1 for _, r in bad if r == OK)
    print(f"PCTEST RESULT PASS (good: exit 0, {len(good)} rows {OK}; bad: exit {a.bad_rc}, ❌ exactly KLayout Checks + "
          f"Layer check {{(126, 0)}}, {n_ok} rows {OK})")
    return 0


if __name__ == "__main__":
    sys.exit(main())

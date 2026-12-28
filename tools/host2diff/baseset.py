#!/usr/bin/env python3
"""W9-QD item 2 (role 乙, 2026-12-17): the pin of the expected two-host comparison result. Owner ruling W7-313 item 2
(2026-12-16): QD1 (a), RA 0x33 DIV_CYC_L stays in the comparison list (no exemption); main tightened it: the expected
set of listed differences is pinned exactly (10 listed, 3 timing, for s20 only RA 0x33).

    baseset.py FILE

FILE is the stdout of tools/host2diff/host2diff.py in frame mode for host 1 (SCENARIOS.md) against host 3
(SCENARIOS-min.md) on one chip, every scenario. Exit 0 and one line
    BASESET OK orient=<ab|ba> listed=10 timing=3 s20=[final RA 0x33]
iff the output is exactly the baseline adjudicated in docs/plans/w7-d8/VERDICTS.md section 1 (rows 1.1-1.10; the
lines of section (2) of docs/plans/w7-d/raw/host3-diff-20261215093646.txt):
  - exactly one SUMMARY line, with scenarios=20 green=13 red=0 diff_red=0 oracle_red=0 listed=10 timing=3
    verdict=LISTED (bytes= is not pinned: an H2DIFF-BYTES line is not a difference, host2diff.py contract);
  - no H2DIFF-ITEM line;
  - the H2DIFF-LIST lines, as a multiset, are the ten of LIST below: rows 1.1-1.9 with their values (report-form
    differences, verdict (b): another value is another difference), row 1.10 by its register only (s20, check regs,
    final RA 0x33, two different hex values: the latched cycle number is a timing value, verdict (c));
  - the H2DIFF-TIMING lines, as a multiset, are the three of TIMING below (rule, check and step; values free);
  - every value-pinned line in one orientation: A = host 1 and B = host 3 ("ab"), or all swapped ("ba": the same
    two runs given in the other order, docs/plans/w7-d/e4 case 27 tp4-swapped).
Otherwise one "BASESET-PROBLEM <text>" line per problem, then "BASESET DIFF problems=<n>", exit 1. An unreadable FILE
or a bad command line: "BASESET USAGE <text>", exit 2. Tests: tools/host2diff/tests/test_baseset.py.
"""
import re
import sys
from collections import Counter

# (scenario, check, what, A value, B value) in orientation ab (A = host 1, full form; B = host 3, min form);
# A value None = the register line of row 1.10, values not pinned.
LIST = [
    ("s01_status_busy", "steps", "step 0 (frame) result", '"short"', '"accepted"'),                       # 1.1
    ("s04_refused_busy", "steps", "step 42 (frame) data", "null", '{"eff_rx": 0, "eff_tx": 0, "rx": []}'),  # 1.2
    ("s05_busy_others", "steps", "step 19 (frame) data", "null", '{"eff_rx": 0, "eff_tx": 0, "rx": []}'),   # 1.3
    ("s15_stream_mark_close", "steps", "step 7 (frame) data", "null", '{"words": [0]}'),                     # 1.4
    ("s15_stream_mark_close", "steps", "step 15 (frame) data", "null", '{"words": [0]}'),                    # 1.5
    ("s16_boot_capture", "steps", "step 13 (frame) data", "null", '{"words": [0]}'),                         # 1.6
    ("s16_boot_capture", "steps", "step 20 (rdboot_tape) result", '"accepted"', '"done"'),                  # 1.7
    ("s17_boot_rearm", "steps", "step 14 (rdboot_tape) result", '"accepted"', '"done"'),                    # 1.8
    ("s17_boot_rearm", "steps", "step 20 (rdboot_tape) result", '"accepted"', '"done"'),                    # 1.9
    ("s20_status_bits", "regs", "final RA 0x33", None, None),                                               # 1.10
]
# (scenario, rule, check, what): the E3 lines of the BOOT tapes (tape words and REC_WCNT carry cycle fields)
TIMING = [
    ("s16_boot_capture", "E3", "steps", "step 20 (rdboot_tape) data"),
    ("s17_boot_rearm", "E3", "steps", "step 14 (rdboot_tape) data"),
    ("s17_boot_rearm", "E3", "steps", "step 20 (rdboot_tape) data"),
]
SUMMARY = {"scenarios": "20", "green": "13", "red": "0", "diff_red": "0", "oracle_red": "0", "listed": "10",
           "timing": "3", "verdict": "LISTED"}

RE_LIST = re.compile(r"^H2DIFF-LIST scenario=(\S+) check=(\S+) (.*?): A=(.*) B=(.*)$")
RE_TIMING = re.compile(r"^H2DIFF-TIMING scenario=(\S+) rule=(\S+) check=(\S+) (.*?): A=(.*) B=(.*)$")
RE_HEX = re.compile(r"^0x[0-9A-Fa-f]+$")


def _list_key(scen, check, what, a, b, orient):
    """the key a LIST line is matched by: the register line without values, every other line with its values in
    orientation ab"""
    if (scen, check, what) == ("s20_status_bits", "regs", "final RA 0x33"):
        return (scen, check, what, None, None)
    return (scen, check, what, a, b) if orient == "ab" else (scen, check, what, b, a)


def check(text):
    """-> (ok, problems, orient) for one comparator output (see the module docstring)"""
    problems = []
    lines = text.split("\n")
    sums = [x for x in lines if x.startswith("H2DIFF SUMMARY ")]
    if len(sums) != 1:
        problems.append(f"{len(sums)} SUMMARY lines, want 1")
    else:
        kv = dict(t.split("=", 1) for t in sums[0][len("H2DIFF SUMMARY "):].split() if "=" in t)
        for k, v in SUMMARY.items():
            if kv.get(k) != v:
                problems.append(f"SUMMARY {k}={kv.get(k)}, want {k}={v}")
    for x in lines:
        if x.startswith("H2DIFF-ITEM "):
            problems.append(f"red item: {x[:200]}")
    got_list, got_timing = [], []
    for x in lines:
        if x.startswith("H2DIFF-LIST "):
            m = RE_LIST.match(x)
            if not m:
                problems.append(f"LIST line not of the form '<what>: A=<a> B=<b>': {x[:200]}")
                continue
            scen, chk, what, a, b = m.groups()
            if (scen, chk, what) == ("s20_status_bits", "regs", "final RA 0x33") \
                    and not (RE_HEX.match(a) and RE_HEX.match(b) and int(a, 16) != int(b, 16)):
                problems.append(f"s20 RA 0x33 line without two different hex values: {x[:200]}")
            got_list.append((scen, chk, what, a, b))
        elif x.startswith("H2DIFF-TIMING "):
            m = RE_TIMING.match(x)
            if not m:
                problems.append(f"TIMING line not of the form '<what>: A=<a> B=<b>': {x[:200]}")
                continue
            got_timing.append(m.groups()[:4])
    want_list = Counter((s, c, w, a, b) for s, c, w, a, b in LIST)
    best = None
    for orient in ("ab", "ba"):
        got = Counter(_list_key(*g, orient) for g in got_list)
        missing, extra = want_list - got, got - want_list
        if best is None or len(missing) + len(extra) < len(best[1]) + len(best[2]):
            best = (orient, missing, extra)
        if not missing and not extra:
            break
    orient, missing, extra = best
    for k in sorted(missing.elements(), key=str):
        problems.append(f"missing LIST (orient {orient}): {_show(k)}")
    for k in sorted(extra.elements(), key=str):
        problems.append(f"extra LIST (orient {orient}): {_show(k)}")
    want_t, got_t = Counter(TIMING), Counter(got_timing)
    for k in sorted((want_t - got_t).elements()):
        problems.append(f"missing TIMING: scenario={k[0]} rule={k[1]} check={k[2]} {k[3]}")
    for k in sorted((got_t - want_t).elements()):
        problems.append(f"extra TIMING: scenario={k[0]} rule={k[1]} check={k[2]} {k[3]}")
    return (not problems, problems, None if problems else orient)


def _show(k):
    s, c, w, a, b = k
    return f"scenario={s} check={c} {w}" + ("" if a is None and b is None else f": A={a} B={b}")


def main(argv):
    if len(argv) != 2:
        print("BASESET USAGE baseset.py FILE (the stdout of host2diff.py, frame mode)")
        return 2
    try:
        with open(argv[1], encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as e:
        print(f"BASESET USAGE cannot read {argv[1]}: {type(e).__name__}: {e}")
        return 2
    ok, problems, orient = check(text)
    if ok:
        print(f"BASESET OK orient={orient} listed=10 timing=3 s20=[final RA 0x33]")
        return 0
    for p in problems:
        print(f"BASESET-PROBLEM {p}")
    print(f"BASESET DIFF problems={len(problems)}")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))

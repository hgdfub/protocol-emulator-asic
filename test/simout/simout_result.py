#!/usr/bin/env python3
"""The SIMOUT RESULT line of one cut C run (W9-S12, role 乙; docs/plans/w9/s12/G-CHECKS.md §1, §11).

  simout_result.py --spec SPEC [--verdict FILE] [--replay FILE] [--gcheck FILE] [--reach FILE] [--variant FILE]
FILEs hold the outputs of test/rec/verdict.py (RECVERDICT line), the replay tool (R1REPLAY RESULT, last line counts),
gcheck.py all (GCHK lines), reach.py (REACH lines) and vvariant.py (G5's RECVERDICT line). Prints
  SIMOUT RESULT PASS|FAIL <tag> base=<word> replay=<word> gchk=<G>:<P|F|N>,... reach=<n_yes>/<n>[ why=...]
PASS needs: base PASS (the variant line for a spec with variant true, test/rec's verdict otherwise; for a spec with
variant false a given --variant FILE must hold a G5 PASS line as well: vvariant's b and e are exact); replay PASS or a
FAIL whose fail= items are all in the spec's replay_expect_fail with checkpoints ok = n (MISMATCH, REFUSED: FAIL); a
GCHK line PASS or NA for every check the spec's gchecks names (G5 excepted: it is the variant base); at least one
reach `must` line and every one YES. A missing input is FAIL. Exit 0 PASS, 1 FAIL, 2 usage."""
import argparse
import json
import re
import sys


def lines(path):
    if not path:
        return []
    try:
        with open(path, errors="replace") as f:
            return [ln.rstrip("\n") for ln in f]
    except OSError:
        return []


def first_word(ls, prefix):
    for ln in ls:
        if ln.startswith(prefix):
            t = ln[len(prefix):].split()
            return t[0] if t else "NONE"
    return "NONE"


def replay_word(ls, expect):
    rs = [ln for ln in ls if ln.startswith("R1REPLAY RESULT ")]
    if not rs:
        return "NONE", "no R1REPLAY RESULT line"
    ln = rs[-1]
    w = ln.split()[2]
    if w == "PASS":
        return "PASS", None
    if w != "FAIL":
        return w, f"replay {w}"
    m = re.search(r" fail=(\S+)", ln)
    items = m.group(1).split(",") if m else []
    cp = re.search(r" checkpoints=(\d+)/(\d+)", ln)
    if not items:
        return "FAIL", "replay FAIL without fail= items"
    extra = [i for i in items if i not in expect]
    if extra:
        return "FAIL", f"replay fail items {extra} not expected"
    if not cp or cp.group(1) != cp.group(2):
        return "FAIL", f"replay checkpoints {cp.group(0).strip() if cp else 'absent'}"
    return "PASS", None


def main(argv):
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("--spec", required=True)
    for k in ("verdict", "replay", "gcheck", "reach", "variant"):
        ap.add_argument(f"--{k}")
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        return 2
    try:
        with open(a.spec) as f:
            spec = json.load(f)
    except (OSError, ValueError) as e:
        print(f"SIMOUT USAGE: spec {a.spec}: {e}", file=sys.stderr)
        return 2
    tag = spec.get("name", "?")
    why = []
    if spec.get("variant"):
        base = first_word(lines(a.variant), "RECVERDICT ") if a.variant else "NONE"
        if base == "NONE":
            why.append("variant base: no G5 line")
    else:
        base = first_word(lines(a.verdict), "RECVERDICT ")
        if a.variant:
            # vvariant on a non-variant run: b and e exact at the action points (F2), where test/rec's verdict.py
            # takes a frame window; a given G5 line must PASS too
            g5 = first_word(lines(a.variant), "RECVERDICT ")
            if g5 != "PASS":
                why.append(f"G5 {g5}")
    if base != "PASS":
        why.append(f"base {base}")
    rep, rw = replay_word(lines(a.replay), spec.get("replay_expect_fail", []))
    if rw:
        why.append(rw)
    names = [g for g in spec.get("gchecks", []) if g != "G5"]
    got = {}
    for ln in lines(a.gcheck):
        t = ln.split()
        if len(t) >= 3 and t[0] == "GCHK" and t[1] in names and t[1] not in got:
            got[t[1]] = {"PASS": "P", "FAIL": "F", "NA": "N"}.get(t[2], "F")
    gk = []
    for g in names:
        v = got.get(g, "-")
        gk.append(f"{g}:{v}")
        if v not in ("P", "N"):
            why.append(f"{g} {'missing' if v == '-' else 'FAIL'}")
    must = [ln for ln in lines(a.reach) if re.match(r"^REACH \S+ (YES|NO|NONE) must:", ln)]
    yes = sum(1 for ln in must if ln.split()[2] == "YES")
    if not must:
        why.append("no reach must line")
    elif yes < len(must):
        why.append(f"not reached ({len(must) - yes} must line(s))")
    ok = not why
    tail = "" if ok else " why=" + "; ".join(why)
    print(f"SIMOUT RESULT {'PASS' if ok else 'FAIL'} {tag} base={base} replay={rep} gchk={','.join(gk) or '-'} "
          f"reach={yes}/{len(must)}{tail}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

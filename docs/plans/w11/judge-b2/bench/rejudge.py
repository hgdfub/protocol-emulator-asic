#!/usr/bin/env python3
"""W11-JUDGE-B2 fix 1: judge again, exactly as they are, run directories that were made elsewhere (the case
directories of a blind round), with the judge of this commit and sigrok. In the image (run-b2.sh step `rejudge`).

usage: rejudge.py --cases DIR --rows ROWS.json --out OUT
DIR/expect.tsv: one 'ID<TAB>EXPECT' per line (# = comment); DIR/ID is a run directory (plan.json, result.json,
pins.vcd.gz, pins.txt). EXPECT = pass | red | red:COLUMN. Each case is judged by test/judges/tb_b2/b2judge.py
--want pass in its own process (timeout 900 s) and is as expected iff
  pass        the verdict is PASS
  red         the verdict is FAIL
  red:COLUMN  the verdict is FAIL and COLUMN is among the failing columns
A missing directory, a missing judge line or a timeout is never as expected.
Prints 'REJUDGE id=ID expect=E verdict=V fail=COLUMNS as_expected=yes|NO reason=...' per case, then
'B2REJUDGE SUMMARY cases=N as_expected=K wrong=M pass=A/B red=C/D' (A of the B cases expected pass are PASS, C of the
D cases expected red are red as expected); exit 0 iff N > 0 and M = 0. OUT/ID.log and OUT/ID.verdict.json are kept."""
import argparse
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.environ.get("HOST_REPO", os.path.join(HERE, "..", "..", "..", "..", "..")))
JUDGE = os.path.join(REPO, "test", "judges", "tb_b2", "b2judge.py")
LINE = re.compile(r"^GC run=(\S+) key=(\S+) proto=(\S+) verdict=(PASS|FAIL) want=pass as_wanted=(yes|NO) fail=(\S+)(.*)$")


def expectations(path):
    out = []
    with open(path) as f:
        for n, line in enumerate(f, 1):
            line = line.rstrip("\n")
            if not line.strip() or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) != 2 or not re.fullmatch(r"pass|red|red:[a-z]+", parts[1]):
                raise ValueError(f"{path}:{n}: expected 'ID<TAB>pass|red|red:COLUMN', got {line!r}")
            out.append((parts[0], parts[1]))
    if len({i for i, _ in out}) != len(out):
        raise ValueError(f"{path}: an ID is listed twice")
    return out


def as_expected(expect, verdict, fails):
    if expect == "pass":
        return verdict == "PASS"
    if expect == "red":
        return verdict == "FAIL"
    return verdict == "FAIL" and expect[4:] in fails


def one(cases, cid, rows, out):
    rd = os.path.join(cases, cid)
    if not os.path.isdir(rd):
        return None, [], "no such run directory"
    for stale in ("verdict.json", "judge.vcd", "sigrok.tsv"):      # nothing of an earlier judgment may stay
        p = os.path.join(rd, stale)
        if os.path.exists(p):
            os.remove(p)
    try:
        r = subprocess.run([sys.executable, JUDGE, "--dir", rd, "--rows", rows, "--want", "pass"], stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=900)
    except subprocess.TimeoutExpired:
        return None, [], "judge timeout after 900 s"
    with open(os.path.join(out, cid + ".log"), "w") as f:
        f.write(r.stdout + f"\njudge_rc={r.returncode}\n")
    if os.path.exists(os.path.join(rd, "verdict.json")):
        shutil.copyfile(os.path.join(rd, "verdict.json"), os.path.join(out, cid + ".verdict.json"))
    lines = [m for m in (LINE.match(x) for x in r.stdout.splitlines()) if m]
    if len(lines) != 1:
        return None, [], f"{len(lines)} judge lines, rc {r.returncode}: {r.stdout.strip().splitlines()[-1:]!r}"
    m = lines[0]
    verdict = m.group(4)
    if (r.returncode == 0) != (verdict == "PASS"):
        return None, [], f"judge rc {r.returncode} with verdict {verdict}"
    fails = [] if m.group(6) == "-" else m.group(6).split(",")
    return verdict, fails, m.group(7).strip()


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", required=True)
    ap.add_argument("--rows", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    exp = expectations(os.path.join(a.cases, "expect.tsv"))
    ok = wrong = 0
    tally = {"pass": [0, 0], "red": [0, 0]}
    for cid, e in exp:
        verdict, fails, why = one(a.cases, cid, a.rows, a.out)
        good = verdict is not None and as_expected(e, verdict, fails)
        ok, wrong = (ok + 1, wrong) if good else (ok, wrong + 1)
        t = tally["pass" if e == "pass" else "red"]
        t[0] += 1 if good else 0
        t[1] += 1
        print(f"REJUDGE id={cid} expect={e} verdict={verdict or '-'} fail={','.join(fails) or '-'} "
              f"as_expected={'yes' if good else 'NO'}" + (f" {why[:260]}" if why else ""), flush=True)
    print(f"B2REJUDGE SUMMARY cases={ok + wrong} as_expected={ok} wrong={wrong} pass={tally['pass'][0]}/{tally['pass'][1]} "
          f"red={tally['red'][0]}/{tally['red'][1]}")
    return 0 if ok + wrong > 0 and wrong == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

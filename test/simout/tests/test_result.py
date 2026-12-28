#!/usr/bin/env python3
"""Cases for test/simout/simout_result.py (W9-S12 cut C, role 乙; G-CHECKS.md §1 'SIMOUT RESULT', §11 J5 reading).
Each case writes the inputs of one run into a temporary folder and runs the CLI:
  IMPL --spec SPEC --verdict V --replay R --gcheck G --reach H [--variant VV]
and compares the first word after 'SIMOUT RESULT' (PASS/FAIL) and the exit status (0 PASS, 1 FAIL) with the want.
SIMRES_IMPL selects the implementation (default test/simout/simout_result.py). Last line:
  TEST_RESULT pass=N fail=M impl=..."""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
IMPL = os.environ.get("SIMRES_IMPL", "test/simout/simout_result.py")

VP = "RECVERDICT PASS r: all checks"
VF = "RECVERDICT FAIL r: J3 MISR"
RP = ("R1REPLAY RESULT PASS tape=t standin=v id=0x443C9DAA cycles=9000 checkpoints=3/3 padcycles=9000 padmismatch=0 "
      "ovf=0 close=RECCLOSE wk=4,1 family=default judge=self-model")


def rf(items, ok="3/3", ovf=0, close="RECCLOSE"):
    return (f"R1REPLAY RESULT FAIL tape=t standin=v id=0x443C9DAA cycles=9000 checkpoints={ok} padcycles=9000 "
            f"padmismatch=0 ovf={ovf} close={close} wk=4,1 family=default fail={','.join(items)} judge=self-model")


RM = ("R1REPLAY RESULT MISMATCH tape=t standin=v id=0x443C9DAA cycles=9000 checkpoints=2/3 padcycles=9000 padmismatch=0 "
      "ovf=0 close=RECCLOSE wk=4,1 family=default judge=self-model")
RR = 'R1REPLAY RESULT REFUSED tape=t why="decode: word 7: C5" judge=self-model'
G_OK = "GCHK G1 PASS r: 3 RECCFG\nGCHK G6 PASS r: open"
G_BAD = "GCHK G1 PASS r: 3 RECCFG\nGCHK G6 FAIL r: word 2 closed"
H_OK = "REACH 1 YES must: distinct(PIN[...].dbit) >= 13\nREACH 15 YES must: count(X) >= 1"
H_NO = "REACH 1 YES must: a\nREACH 15 NO must: b first unmet: b (actual 0)"
H_INFO_NO = "REACH 5 YES must: a\nREACH 5 NO info: b first unmet: b (actual 0)"
H_NONE = "REACH 23 NONE must: none"
H_EMPTY = ""


def spec(**kw):
    s = {"name": "r", "row": 1, "gchecks": ["G1", "G6"], "end": "RECCLOSE", "variant": False, "replay_expect_fail": []}
    s.update(kw)
    return s


cases = []


def case(name, want, sp, v=VP, r=RP, g=G_OK, h=H_OK, vv=None):
    cases.append((name, want, sp, v, r, g, h, vv))


case("all-pass", "PASS", spec())
case("base-fail", "FAIL", spec(), v=VF)
case("base-missing", "FAIL", spec(), v="")
case("replay-mismatch", "FAIL", spec(), r=RM)
case("replay-refused", "FAIL", spec(), r=RR)
case("replay-missing", "FAIL", spec(), r="")
case("replay-fail-unexpected", "FAIL", spec(), r=rf(["WK"]))
case("replay-fail-expected-wk", "PASS", spec(replay_expect_fail=["WK"]), r=rf(["WK"]))
case("replay-fail-expected-but-cp-short", "FAIL", spec(replay_expect_fail=["WK"]), r=rf(["WK"], ok="2/3"))
case("replay-fail-extra-item", "FAIL", spec(replay_expect_fail=["WK"]), r=rf(["WK", "PADS"]))
case("replay-pass-while-expected-fail", "PASS", spec(replay_expect_fail=["WK"]), r=RP)
case("replay-last-line-counts", "FAIL", spec(), r=RP + "\n" + RM)
case("gchk-fail", "FAIL", spec(), g=G_BAD)
case("gchk-none", "FAIL", spec(), g="")
case("gchk-na-line", "PASS", spec(gchecks=["G1"]), g="GCHK G1 NA r: nothing")
case("gchk-missing-named", "FAIL", spec(gchecks=["G1", "G6", "G9"]), g=G_OK)
case("reach-no", "FAIL", spec(), h=H_NO)
case("reach-info-no", "PASS", spec(row=5), h=H_INFO_NO)
case("reach-none-must", "FAIL", spec(row=23), h=H_NONE)
case("reach-empty", "FAIL", spec(), h=H_EMPTY)
case("variant-without-vv", "FAIL", spec(end="OVERFLOW", variant=True, replay_expect_fail=["OVF", "CLOSE"]),
     v=VF, r=rf(["OVF", "CLOSE"], ovf=1, close="OVERFLOW"))
case("variant-vv-pass", "PASS", spec(end="OVERFLOW", variant=True, replay_expect_fail=["OVF", "CLOSE"]),
     v=VF, r=rf(["OVF", "CLOSE"], ovf=1, close="OVERFLOW"), vv="RECVERDICT PASS r: ending=OVERFLOW c_o=5000")
case("variant-vv-fail", "FAIL", spec(end="OVERFLOW", variant=True, replay_expect_fail=["OVF", "CLOSE"]),
     v=VP, r=rf(["OVF", "CLOSE"], ovf=1, close="OVERFLOW"), vv="RECVERDICT FAIL r: X1chain first difference")
case("nonvariant-vv-ignored", "FAIL", spec(), v=VF, vv="RECVERDICT PASS r: x")
# F2 follow-up (2026-12-18): vvariant also runs on non-variant runs (exact b and e at the action points; test/rec's
# verdict.py takes a frame window); a given G5 line must then PASS as well
case("nonvariant-vv-pass", "PASS", spec(), v=VP, vv="RECVERDICT PASS r: G5 variant; ending=RECCLOSE")
case("nonvariant-vv-fail", "FAIL", spec(), v=VP,
     vv="RECVERDICT FAIL r: e: TAPE_END cycle e = sim 3000 is not the action point of an accepted RECCLOSE frame")
case("nonvariant-vv-no-line", "FAIL", spec(), v=VP, vv="Traceback (most recent call last):")

ok = bad = 0
with tempfile.TemporaryDirectory() as td:
    for name, want, sp, v, r, g, h, vv in cases:
        d = os.path.join(td, name)
        os.makedirs(d)
        paths = {}
        for k, txt in (("verdict", v), ("replay", r), ("gcheck", g), ("reach", h), ("variant", vv)):
            if txt is None:
                continue
            paths[k] = os.path.join(d, k + ".txt")
            with open(paths[k], "w") as f:
                f.write(txt + ("\n" if txt else ""))
        sp_path = os.path.join(d, "spec.json")
        with open(sp_path, "w") as f:
            json.dump(sp, f)
        cmd = [sys.executable, "-I", os.path.join(ROOT, IMPL), "--spec", sp_path]
        for k in ("verdict", "replay", "gcheck", "reach", "variant"):
            if k in paths:
                cmd += [f"--{k}", paths[k]]
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        out = [ln for ln in p.stdout.splitlines() if ln.startswith("SIMOUT RESULT ")]
        got = out[-1].split()[2] if out else f"none(rc={p.returncode})"
        rc_ok = p.returncode == (0 if got == "PASS" else 1)
        good = got == want and rc_ok
        ok += good
        bad += not good
        print(f"CASE {name} want={want} got={got} rc={p.returncode} {'ok' if good else 'WRONG'} | "
              f"{out[-1] if out else p.stderr.strip()[:200]}")
print(f"TEST_RESULT pass={ok} fail={bad} impl={IMPL}")
sys.exit(0 if bad == 0 else 1)

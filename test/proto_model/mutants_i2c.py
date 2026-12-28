#!/usr/bin/env python3
"""The "应红" mutants of the I2C rows W-11..W-21 (sub-plan docs/plans/2026-11-15-w3-wp8b-subplan.md section 3,
column 应红: the author's minimum examples, v1:213). Each mutant runs only on its target runs and is KILLED when
every target run is red (verdict FAIL) with its target judge (or every one of its target judges) among the red
ones. Firmware mutants are textual edits
of fw/i2c/i2c_master.s or i2c_slave.s, each pattern found exactly once; host/configuration mutants change
i2ccases / run_i2c only through --mut.

usage: mutants_i2c.py --out DIR [--master-fw F] [--slave-fw F] [--only M1,M2]
Exit 0 iff every mutant is killed.
"""
import argparse
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE))
import i2ccases as ic  # noqa: E402
import run_i2c  # noqa: E402

M, S = "master", "slave"
NACK_LINE = "        JMP  !YZ, nack              ; 1 = NACK"
BIT_TOP = ("bit:    WAIT TICK                   ; P after the SCL fall: data hold = P, data valid by P + tr\n"
           "        OUTB vp1                    ; SDA <- next bit (1 = release)\n")
SAMPLE = "        INB  vp1, ss vp0.OUT=0      ; sample SDA (edge c-1), then SCL low (edge c+1)\n"
SCLHI_WAIT = "        WAIT P0, TR, ANC\n        JMP  tmo\n"
# (id, row, what, firmware file or None, [(old, new)] or configuration key, target predicate, target judge)
MUTANTS = [
    ("W11-ack", "W-11", "the sampled ACK bit's meaning reversed (an ACK taken as NACK)", M,
     [(NACK_LINE, "        JMP  YZ, nack               ; MUTANT W11-ack")], lambda c: c.cid == "W-11", "rx"),
    ("W11-hold", "W-11", "SDA changed before SCL falls (the bit's OUTB moved to the end of the SCL high phase)", M,
     [(BIT_TOP, "bit:    WAIT TICK\n        NOP                         ; MUTANT W11-hold: OUTB moved\n"),
      (SAMPLE, "        OUTB vp1                    ; MUTANT W11-hold: SDA changes while SCL is high\n" + SAMPLE)],
     lambda c: c.cid == "W-11", "c8"),
    ("W12-early", "W-12", "SDA sampled before SCL rises (the INB moved to the start of the SCL low phase)", M,
     [(BIT_TOP, "bit:    INB  vp1                    ; MUTANT W12-early: sampled in the low phase\n        " + BIT_TOP[8:]),
      (SAMPLE, "        SETV vp0=0                  ; MUTANT W12-early: SCL low, the INB moved\n")],
     lambda c: c.cid == "W-12", "rx"),
    ("W13-sr", "W-13", "the repeated START replaced by STOP + START (host: STOP on the write byte)", None, "sr_as_stop",
     lambda c: c.cid == "W-13", "n6"),
    ("W14-nonack", "W-14", "NACK not checked (no 0x401, the transfer goes on)", M,
     [(NACK_LINE, "        NOP                         ; MUTANT W14-nonack")], lambda c: c.cid == "W-14", "rx"),
    # ruling Q14 rows (B11 closure): the author's minimum examples of the defect classes the new rows target
    ("W13b-rdstop", "W-13b", "the read's last byte followed by STOP + START instead of Sr (host: STOP on the last read "
     "byte)", None, "rd_stop", lambda c: c.cid == "W-13b", "n6"),
    ("W14c-stopnack", "W-14c", "a NACKed byte whose command carries STOP ends without the error exit (no 0x401, no "
     "resync wait); NACKs of other bytes as before", M,
     [("nack:   PUSH ISR                    ; result of the NACKed byte\n",
       "nack:   PUSH ISR                    ; result of the NACKed byte\n        TESTF F_STOP\n"
       "        JMP  !YZ, stop              ; MUTANT W14c-stopnack: a NACKed STOP byte: STOP, back to cmd\n")],
     lambda c: c.cid == "W-14c", "rx"),
    ("W15-nowait", "W-15", "SCL rise not waited for (WAIT P0 replaced by WAIT TICK in SCLHI); target judges N6, RX words "
     "and the peer's bytes, all three (ruling Q11; check 8 in addition only at Sm)", M,
     [(SCLHI_WAIT, "        WAIT TICK                   ; MUTANT W15-nowait\n        NOP\n")],
     lambda c: c.cid == "W-15", ("n6", "rx", "pr")),
    ("W16-noslot", "W-16", "no stretch timeout (WAIT P0 without TR and slot)", M,
     [(SCLHI_WAIT, "        WAIT P0, ANC                ; MUTANT W16-noslot\n        NOP\n")],
     lambda c: c.cid == "W-16" and c.plan.get("expect") == "abort", "n7"),
    ("W16-tr1", "W-16", "TR one quantum more (configuration)", None, "tr_plus1", lambda c: c.cid == "W-16", "n7"),
    ("W18-setup", "W-19", "SCL released without the setup delay D after the first read bit; target cells W-19 (ruling Q12: "
     "in W-18 the early release ends inside the external master's own low phase, an equivalent mutant)", S,
     [("        HOLDSET vp0, 1              ; setup (D + 1 cycles after the SDA change), release SCL",
       "        SETV vp0=1                  ; MUTANT W18-setup: no setup delay")],
     lambda c: c.cid == "W-19", "c8"),
    ("W20-anyaddr", "W-20 (W-17's mutant)", "address compare removed (every address ACKed)", S,
     [("        JMP  XNEY, idle             ; not ours: leave SDA released (NACK), wait for the next START",
       "        NOP                         ; MUTANT W20-anyaddr")], lambda c: c.cid == "W-20", "rx"),
    ("W21-scl", "W-21", "START/Sr qualification without the SCL-high checks (rx and cond)", S,
     [("        JMP  P0, cond               ; SCL still high: START or STOP candidate",
       "        JMP  cond                   ; MUTANT W21-scl"),
      ("        JMP  !P0, bitend            ; slot: SCL fell within D: the SDA move was a data change",
       "        NOP                         ; MUTANT W21-scl")], lambda c: c.cid == "W-21", "rx"),
]


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--master-fw", default=str(REPO / "fw" / "i2c" / "i2c_master.s"))
    ap.add_argument("--slave-fw", default=str(REPO / "fw" / "i2c" / "i2c_slave.s"))
    ap.add_argument("--only", default="")
    a = ap.parse_args(argv)
    out = pathlib.Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    src = {M: pathlib.Path(a.master_fw).read_text(), S: pathlib.Path(a.slave_fw).read_text()}
    only = set(a.only.split(",")) if a.only else None
    cases = ic.all_cases()
    lines, killed, total = [], 0, 0
    for mid, row, desc, fwk, edit, pred, judge in MUTANTS:
        if only and mid not in only:
            continue
        total += 1
        d = out / mid
        d.mkdir(parents=True, exist_ok=True)
        fw, mut = {M: pathlib.Path(a.master_fw), S: pathlib.Path(a.slave_fw)}, ""
        if fwk:
            text, bad = src[fwk], None
            for old, new in edit:
                n = text.count(old)
                if n != 1:
                    bad = f"{mid} MUTANT-ERROR: edit pattern found {n} times: {old[:60]!r}"
                    break
                text = text.replace(old, new)
            if bad:
                lines.append(bad)
                continue
            fw[fwk] = d / f"i2c_{fwk}.s"
            fw[fwk].write_text(text)
        else:
            mut = edit
        targets = [c.run for c in cases if pred(c)]
        sel = "^(" + "|".join(re.escape(t) for t in targets) + ")$"
        args = ["--master-fw", str(fw[M]), "--slave-fw", str(fw[S]), "--out", str(d / "matrix"), "--select", sel]
        if mut:
            args += ["--mut", mut]
        print(f"== {mid}: {desc}; {len(targets)} target runs", flush=True)
        run_i2c.main(args)
        got = {r["run"]: r for r in json.loads((d / "matrix" / "results.json").read_text())}
        judges = judge if isinstance(judge, tuple) else (judge,)
        bad = [t for t in targets if t not in got or got[t]["pass"] != "FAIL"
               or any(got[t]["judges"].get(j, ("", []))[0] != "FAIL" for j in judges)]
        judge = "+".join(judges)
        ok = bool(targets) and not bad
        killed += ok
        lines.append(f"{mid} {'KILLED' if ok else 'SURVIVED'} ({row}: {desc}); target judge {judge}; "
                     f"{len(targets) - len(bad)}/{len(targets)} target runs red in {judge}")
        for t in targets:
            r = got.get(t)
            fails = sorted(j for j, v in r["judges"].items() if v[0] == "FAIL") if r else ["no result"]
            first = r["judges"].get(judges[0], ("", []))[1][:1] if r else []
            lines.append(f"    {t}: {r['pass'] if r else '?'} red={','.join(fails) or '-'}"
                         + (f"; {judge}: {first[0][:160]}" if first else ""))
    lines.append(f"I2C mutants: {killed}/{total} killed")
    text = "\n".join(lines) + "\n"
    print(text, end="")
    (out / "mutants.txt").write_text(text)
    return 0 if killed == total else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

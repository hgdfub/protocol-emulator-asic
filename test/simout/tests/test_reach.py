#!/usr/bin/env python3
"""Cases for test/simout/reach.py (W9-S12 cut C, role 乙): the grammar and fields of role 丁's REACH.txt header
(docs/plans/w9/s12d/reach/REACH.txt §1-§4) on synthetic facts (G-CHECKS §12). Each case writes a REACH file and a
facts file and runs `IMPL REACH FACTS`; it compares the exit status (0 all must YES, 1 not, 2 usage) and, where given,
the YES/NO word of each printed REACH line with the want. REACH_IMPL selects the implementation. Last line:
  TEST_REACH pass=N fail=M impl=..."""
import copy
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
IMPL = os.environ.get("REACH_IMPL", "test/simout/reach.py")
ACK = {0x05: 0xFA, 0x07: 0xF8}


def rec(name, cycle, origin=2, **fields):
    return {"rec": name, "cycle": cycle, "sim": None if cycle is None else origin + cycle, "word": 0,
            "fields": fields}


def frame(i, mosi, first, ap):
    return {"i": i, "cmd": mosi[0], "name": "X", "mosi": mosi, "miso": [0x80, ACK.get(mosi[0], 0xFD)] + [0] * 4,
            "first": first, "last": first + 8 * len(mosi) + 8, "ap": ap, "accepted": True}


def base(row=1):
    recs = [rec("RESET", 0, design_id=0x443C9DAA), rec("LONG_PIN", 0, m=0, interval=0),
            rec("SHORT_PIN", 10, code=0, interval=10), rec("SHORT_PIN", 20, code=1, interval=10),
            rec("PAIR", 30, pen=1, a=2, b=3, interval=10), rec("SHORT_PIN", 40, code=13, interval=10),
            rec("LONG_PIN", 3000, m=0x1F, interval=2960), rec("CHECKPOINT", 4096, misr=1, p_this=12, p_next=12, seq=0),
            rec("FORCED_CP", None, misr=2), rec("TAPE_END", 5000, reason=0, interval=904)]
    frames = [frame(0, [0x05, 0x01, 0x0D, 0x00, 0x00], 100, 422),
              frame(1, [0x05, 0x01, 0xCD, 0x00, 0x00], 600, 922),
              frame(2, [0x07, 0x12, 0x34], 1200, 1394)]
    return {"spec": {"name": "t", "row": row, "W": 4, "k_trace": 1, "cfg0": 0x010D, "end": "RECCLOSE", "nmin": 3},
            "n": 10000, "segments": [[0, 2, 10000]], "R": 2, "frames": frames,
            "tapes": [{"kind": "STREAM", "method": "trace", "segment": 0, "origin": 2, "end": "RECCLOSE", "e": 5000,
                       "c_o": None, "words": [0] * 20, "records": recs, "error": None, "frame": None}],
            "q": [[0, 0], [12, 3], [50, 0]], "fifo": [[0, 0]], "state": [[0, 0], [430, 1], [5002, 2]],
            "m": [[0, 0]], "nwv": [[0, 0]], "wcnt": [[0, 0]], "cfg0": [[0, 0x0F14]],
            "osel": [[0, [15, 16, 17, 18, 19, 0, 0]]], "trace_words": [], "ena_changes": [[100, 0], [9000, 1]],
            "uo": [], "marks": {}, "reads": {}, "cycle_marks": {}, "bg": []}


cases = []


def case(name, want_rc, reach, facts, words=None):
    cases.append((name, want_rc, reach, facts, words))


T = "\t"
L = lambda row, need, guard: f"{row}{T}{need}{T}BIN-1{T}{guard}\n"  # noqa: E731
f0 = base()
case("pin-distinct-yes", 0, L(1, "must", "distinct(PIN[kind=STREAM,dbits=1,gap<=2047].dbit) >= 2"), f0, ["YES"])
case("pin-distinct-no", 1, L(1, "must", "distinct(PIN[kind=STREAM,dbits=1,gap<=2047].dbit) >= 3"), f0, ["NO"])
case("pin-long-dbit", 0, L(1, "must", "count(PIN[dbits=1,dbit=4,gap>=2048]) = 1"), f0, ["YES"])
case("pin-pair13", 0, L(1, "must", "count(PIN[pen=1,dpair=2,dbits=2]) = 1 && count(PIN[pen=1]) = 2"), f0, ["YES"])
case("pin-pair-before-pair-record", 1, L(1, "must", "count(PIN[pen=1,cycle<30]) >= 1"), f0, ["NO"])
case("pin-excludes-origin", 0, L(1, "must", "count(PIN) = 4 && count(LONG_PIN) = 2"), f0, ["YES"])
case("conj-second-term-no", 1, L(1, "must", "count(PIN) >= 1 && count(MARK) >= 1"), f0, ["NO"])
case("max-empty-no", 1, L(1, "must", "max(MARK.tag) >= 0"), f0, ["NO"])
case("min-yes", 0, L(1, "must", "min(SHORT_PIN.interval) = 10 && max(SHORT_PIN.cycle) = 40"), f0, ["YES"])
case("string-compare", 0, L(1, "must", "count(TAPE[kind=STREAM,end=RECCLOSE]) = 1 && count(TAPE[kind=BOOT]) = 0"),
     f0, ["YES"])
case("spec-value", 0, L(1, "must", "count(PIN) >= $spec.nmin"), f0, ["YES"])
case("spec-key-missing", 2, L(1, "must", "count(PIN) >= $spec.nosuch"), f0)
case("unknown-source", 2, L(1, "must", "count(NOSUCH) >= 1"), f0)
case("unknown-field", 2, L(1, "must", "count(PIN[nosuch=1]) >= 1"), f0)
case("unknown-agg-field", 2, L(1, "must", "max(TAPE.nosuch) >= 1"), f0)
case("bad-term", 2, L(1, "must", "count PIN >= 1"), f0)
case("bad-need", 2, L(1, "maybe", "count(PIN) >= 1"), f0)
case("row15-applies-to-1", 1, L(1, "must", "count(PIN) >= 1") + L(15, "must", "count(MARK) >= 1"), f0, ["YES", "NO"])
case("row15-not-for-16", 0, L(16, "must", "count(PIN) >= 1") + L(15, "must", "count(MARK) >= 1"), base(16), ["YES"])
case("other-row-ignored", 0, L(1, "must", "count(PIN) >= 1") + L(2, "must", "count(MARK) >= 1"), f0, ["YES"])
case("info-no-exit0", 0, L(1, "must", "count(PIN) >= 1") + L(1, "info", "count(MARK) >= 1"), f0, ["YES", "NO"])
case("no-must-line", 1, L(2, "must", "count(PIN) >= 1"), f0, [])
case("none-guard", 1, L(1, "must", "none"), f0, ["NONE"])
case("frame-reccfg-fields", 0, L(1, "must", "count(FRAME[cmd=5,p_stream=15,chg_p_stream=1,chg_W=0,legal=1]) = 1"),
     f0, ["YES"])
case("frame-first-reccfg-chg", 0, L(1, "must", "count(FRAME[cmd=5,chg_en=1]) = 1"), f0, ["YES"])
case("frame-mark-tag", 0, L(1, "must", "count(FRAME[cmd=7,tag=0x1234,in_tape=1,trace_en=1]) = 1"), f0, ["YES"])
case("frame-state-at-d0", 0, L(1, "must", "count(FRAME[cmd=5,state=1]) = 1"), f0, ["YES"])
case("ena-in-tape", 0, L(1, "must", "count(ENA[in_tape=1,v=0]) = 1 && count(ENA[in_tape=1]) = 1"), f0, ["YES"])
case("series-q", 0, L(1, "must", "max(Q.v) = 3 && count(Q[in_tape=1]) = 2"), f0, ["YES"])
case("tape-counts", 0, L(1, "must", "count(TAPE[n_pin=4,n_cp=1]) = 1"), f0, ["YES"])
case("bundle-words", 0, L(1, "must", "max(BUNDLE.words) = 5 && count(BUNDLE[cycle=0,words=5]) = 1 && "
     "count(BUNDLE[cycle=30,words=2]) = 1 && count(BUNDLE[cycle=4096,words=3]) = 1"), f0, ["YES"])
case("gap-of-checkpoint", 0, L(1, "must", "count(CHECKPOINT[gap=1096]) = 1"), f0, ["YES"])
f1 = copy.deepcopy(f0)
f1["tapes"][0]["records"][4]["fields"]["pen"] = 0
case("pair-off-record", 1, L(1, "must", "count(PIN[pen=1]) >= 1"), f1, ["NO"])

ok = bad = 0
with tempfile.TemporaryDirectory() as td:
    for name, want_rc, reach, facts, words in cases:
        rp, fp = os.path.join(td, name + ".reach"), os.path.join(td, name + ".json")
        with open(rp, "w") as f:
            f.write("# test\n" + reach)
        with open(fp, "w") as f:
            json.dump(facts, f)
        p = subprocess.run([sys.executable, "-I", os.path.join(ROOT, IMPL), rp, fp], capture_output=True, text=True,
                           timeout=60)
        got = [ln.split()[2] for ln in p.stdout.splitlines() if ln.startswith("REACH ") and len(ln.split()) > 2
               and ln.split()[2] in ("YES", "NO", "NONE")]
        good = p.returncode == want_rc and (words is None or got == words)
        ok += good
        bad += not good
        print(f"CASE {name} want rc={want_rc} {words} got rc={p.returncode} {got} {'ok' if good else 'WRONG'} | "
              f"{(p.stdout.strip().splitlines() or [''])[-1][:160]} {p.stderr.strip()[:160]}")
print(f"TEST_REACH pass={ok} fail={bad} impl={IMPL}")
sys.exit(0 if bad == 0 else 1)

#!/usr/bin/env python3
"""Tests of test/simout/gcheck.py (W9-S12 cut C, role 乙; written before gcheck.py, docs/plans/w9/s12/G-CHECKS.md).

Each case is a synthetic facts.json (G-CHECKS §12) with the verdict the check must give, derived from the spec lines
G-CHECKS cites. The check runs as a command (`python3 -I GCHECK G FACTS`), as role 丁's blind cases run it.
GCHECK_IMPL selects the implementation (default test/simout/gcheck.py; tests/stub_gcheck.py must fail most cases).
Prints 'CASE <name> want=<verdict> got=<verdict> ok|WRONG' per case and last 'TEST_GCHECK pass=N fail=M'."""
import copy
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
IMPL = os.environ.get("GCHECK_IMPL", os.path.join(HERE, "..", "gcheck.py"))
R = 10
ACK = {0x02: 0xFD, 0x03: 0xFC, 0x05: 0xFA, 0x06: 0xF9, 0x07: 0xF8, 0x08: 0xF7}
HL = {0x05: 5, 0x07: 3, 0x08: 1, 0x06: 1, 0x03: 3}
NAMES = {0x02: "READ", 0x03: "RDBOOT", 0x05: "RECCFG", 0x06: "ARM", 0x07: "MARK", 0x08: "RECCLOSE"}


def frame(first, mosi, ok=True, miso=None):
    c = mosi[0]
    nb = len(mosi)
    if miso is None:
        miso = [0x80, ACK[c] if ok else 0x00] + [0x5A] * (nb - 2) if ok else [0x80] + [0] * (nb - 1)
    ap = first + 8 + 8 * (8 * HL[c] - 1) + 2 if c in HL else None
    last = first + 8 + 8 * (8 * nb - 1) + 5 - 1
    return {"cmd": c, "name": NAMES[c], "mosi": list(mosi), "miso": list(miso), "first": first, "last": last,
            "ap": ap, "accepted": len(miso) > 1 and miso[1] == ACK[c]}


def reccfg(first, cfg0, cfg1=0):
    return frame(first, [5, cfg0 >> 8, cfg0 & 255, cfg1 >> 8, cfg1 & 255])


def mark(first, tag, ok=True):
    return frame(first, [7, tag >> 8, tag & 255], ok)


def read(first, ra, words):
    mosi = [2, ra, 0] + [0] * (2 * len(words))
    miso = [0x80, 0xFD, 0x5A]
    for w in words:
        miso += [w >> 8, w & 255]
    return frame(first, mosi, miso=miso)


def rdboot(first, addr, words, ok=True, miso=None):
    mosi = [3, addr >> 8, addr & 255, 0] + [0] * (2 * len(words))
    if miso is None:
        if ok:
            miso = [0x80, 0xFC, 0x5A, 0x5A]
            for w in words:
                miso += [w >> 8, w & 255]
        else:
            miso = [0x80] + [0] * (len(mosi) - 1)
    return frame(first, mosi, miso=miso)


def rec(name, sim, origin, **fields):
    return {"rec": name, "cycle": None if sim is None else sim - origin, "sim": sim, "word": 0, "fields": fields}


def stream_tape(recs, e_sim, origin=R, end="RECCLOSE", c_o=None):
    rs = [rec("RESET", origin, origin, design_id=0x443C9DAA), rec("LONG_PIN", origin, origin, m=0, interval=0)]
    rs += sorted(recs, key=lambda x: (x["sim"] if x["sim"] is not None else 1 << 40))
    if end == "OVERFLOW":
        rs.append(rec("OVERFLOW", origin + c_o, origin, interval=1))
    if end != "TRUNCATED":
        rs.append(rec("FORCED_CP", None, origin, misr=0))
        rs.append(rec("TAPE_END", e_sim, origin, reason=1 if end == "OVERFLOW" else 0, interval=1))
    return {"kind": "STREAM", "method": "trace", "segment": 0, "origin": origin, "end": end,
            "e": None if end == "TRUNCATED" else e_sim - origin, "c_o": c_o, "words": [], "records": rs,
            "error": None, "frame": None}


def boot_tape(recs, b, e_sim, pen=0, a=0, bb=0, cnt_b=None, end="RECCLOSE", frame_i=None, words=None):
    cnt_b = b - R if cnt_b is None else cnt_b
    rs = [rec("ARM", b, b, pen=pen, a=a, b=bb, cnt_b=cnt_b)]
    rs += [rec("LONG_PIN", b, b, m=0, interval=0) for _ in range(3)]
    rs += sorted(recs, key=lambda x: x["sim"])
    rs.append(rec("FORCED_CP", None, b, misr=0))
    rs.append(rec("TAPE_END", e_sim, b, reason=0, interval=1))
    return {"kind": "BOOT", "method": "rdboot", "segment": 0, "origin": b, "end": end, "e": e_sim - b, "c_o": None,
            "words": words or [], "records": rs, "error": None, "frame": frame_i}


def base(gchecks=(), mode="STREAM", **spec):
    sp = {"name": "t", "mode": mode, "W": 4, "k_trace": 1, "cfg0": 0x010D, "cfg1": 0, "frame_pads": [0],
          "trace_pads": {"0": [1], "1": [2], "2": [3], "3": [4]}, "period_ns": 20, "steps": [], "row": 1,
          "gchecks": list(gchecks), "end": "RECCLOSE"}
    sp.update(spec)
    return {"spec": sp, "n": 200000, "segments": [[R - 2, R, 200000]], "R": R, "tapes": [], "frames": [], "marks": {},
            "cycle_marks": {}, "reads": {}, "uo": [[0, 0]], "osel": [[0, [0] * 7]], "q": [[0, 0]], "fifo": [[0, 0]],
            "state": [[0, 0]], "m": [[0, 0]], "nwv": [[0, 0]], "wcnt": [[0, 0]], "cfg0": [[0, 0xF14]],
            "trace_words": [], "deframe_errors": [], "bg": [], "ena_changes": []}


def with_frames(f, frames):
    f["frames"] = frames
    for i, x in enumerate(frames):
        x["i"] = i
    return f


CASES = []


def case(name, check, want, facts):
    CASES.append((name, check, want, facts))


# ---------------------------------------------------------------- G1: PAIR records (tape §8.6 :1040, §5.4 :610-616)
fr = [reccfg(500, 0x010D, 0), reccfg(1000, 0x010D, 0x0021)]            # AP 822, AP 1322: pair (1, 0, 1)
ap1 = fr[1]["ap"]
g1 = with_frames(base(), fr)
g1["tapes"] = [stream_tape([rec("PAIR", ap1, R, pen=1, a=0, b=1, interval=5)], 5000)]
case("g1-good", "G1", "PASS", g1)
x = copy.deepcopy(g1); x["tapes"][0]["records"] = [r for r in x["tapes"][0]["records"] if r["rec"] != "PAIR"]
case("g1-missing", "G1", "FAIL", x)
x = copy.deepcopy(g1); [r.update(sim=ap1 + 1, cycle=ap1 + 1 - R) for r in x["tapes"][0]["records"] if r["rec"] == "PAIR"]
case("g1-late", "G1", "FAIL", x)
x = copy.deepcopy(g1); [r["fields"].update(a=1, b=0) for r in x["tapes"][0]["records"] if r["rec"] == "PAIR"]
case("g1-value", "G1", "FAIL", x)
# a RECCFG that leaves the effective setting unchanged writes no PAIR (C9)
fr2 = [reccfg(500, 0x010D, 0), reccfg(1000, 0x010D, 0x0021), reccfg(2000, 0x010D, 0x0021)]
g1b = with_frames(base(), fr2)
g1b["tapes"] = [stream_tape([rec("PAIR", fr2[1]["ap"], R, pen=1, a=0, b=1, interval=5)], 5000)]
case("g1-unchanged-good", "G1", "PASS", g1b)
x = copy.deepcopy(g1b)
x["tapes"][0]["records"].insert(3, rec("PAIR", fr2[2]["ap"], R, pen=1, a=0, b=1, interval=5))
case("g1-unchanged-extra", "G1", "FAIL", x)
# PAIR_A changed while PAIR_EN = 0: no record
fr3 = [reccfg(500, 0x010D, 0), reccfg(1000, 0x010D, 0x0006)]
x = with_frames(base(), fr3); x["tapes"] = [stream_tape([], 5000)]
case("g1-pen0-good", "G1", "PASS", x)
x = copy.deepcopy(x); x["tapes"][0]["records"].insert(2, rec("PAIR", fr3[1]["ap"], R, pen=0, a=0, b=0, interval=5))
case("g1-pen0-extra", "G1", "FAIL", x)
# illegal RECCFG (PAIR_A = PAIR_B) writes nothing
fr4 = [reccfg(500, 0x010D, 0), reccfg(1000, 0x010D, 0x0023)]
x = with_frames(base(), fr4); x["tapes"] = [stream_tape([], 5000)]
case("g1-illegal-good", "G1", "PASS", x)
x = copy.deepcopy(x); x["tapes"][0]["records"].insert(2, rec("PAIR", fr4[1]["ap"], R, pen=1, a=1, b=1, interval=5))
case("g1-illegal-extra", "G1", "FAIL", x)
# turned off again: record (0, 0, 0)
fr5 = [reccfg(500, 0x010D, 0), reccfg(1000, 0x010D, 0x0021), reccfg(2000, 0x010D, 0)]
x = with_frames(base(), fr5)
x["tapes"] = [stream_tape([rec("PAIR", fr5[1]["ap"], R, pen=1, a=0, b=1, interval=5),
                           rec("PAIR", fr5[2]["ap"], R, pen=0, a=0, b=0, interval=5)], 5000)]
case("g1-off-good", "G1", "PASS", x)
# AP after the tape's end: no record expected; none of the run applies -> NA
fr6 = [reccfg(6000, 0x010D, 0x0021)]
x = with_frames(base(), fr6); x["tapes"] = [stream_tape([], 5000)]
case("g1-outside-na", "G1", "NA", x)
x = copy.deepcopy(x); x["spec"]["gchecks"] = ["G1"]
case("g1-named-na-all", "all", "FAIL", x)

# ---------------------------------------------------------------- G2: MARK cycles (isa A.6.12 :10565-10578)
fm = [reccfg(500, 0x010D, 0), mark(2000, 0x1234)]
apm = fm[1]["ap"]
g2 = with_frames(base(), fm); g2["tapes"] = [stream_tape([rec("MARK", apm, R, tag=0x1234, interval=9)], 5000)]
case("g2-good", "G2", "PASS", g2)
x = copy.deepcopy(g2); [r.update(sim=apm + 1, cycle=apm + 1 - R) for r in x["tapes"][0]["records"] if r["rec"] == "MARK"]
case("g2-late", "G2", "FAIL", x)
x = copy.deepcopy(g2); [r["fields"].update(tag=0x1235) for r in x["tapes"][0]["records"] if r["rec"] == "MARK"]
case("g2-tag", "G2", "FAIL", x)
x = copy.deepcopy(g2); x["tapes"][0]["records"] = [r for r in x["tapes"][0]["records"] if r["rec"] != "MARK"]
case("g2-missing", "G2", "FAIL", x)
fmr = [reccfg(500, 0x010D, 0), mark(2000, 0x1234, ok=False)]
x = with_frames(base(), fmr); x["tapes"] = [stream_tape([rec("MARK", apm, R, tag=0x1234, interval=9)], 5000)]
case("g2-refused-recorded", "G2", "FAIL", x)
x = with_frames(base(), copy.deepcopy(fmr)); x["tapes"] = [stream_tape([], 5000)]
case("g2-refused-good", "G2", "NA", x)
# overflow before the action point: no MARK record (isa A.6.12 exception)
x = with_frames(base(), copy.deepcopy(fm)); x["tapes"] = [stream_tape([], 2100, end="OVERFLOW", c_o=2100 - R)]
case("g2-after-overflow-good", "G2", "PASS", x)
x = copy.deepcopy(x); x["tapes"][0]["records"].insert(2, rec("MARK", apm, R, tag=0x1234, interval=9))
case("g2-after-overflow-recorded", "G2", "FAIL", x)

# ---------------------------------------------------------------- G3: P sampled at checkpoints (tape §6.1 :777-781)
f3 = [reccfg(500, 0x010D, 0), reccfg(1000, 0x00CD, 0)]                   # P_STREAM 12 -> 11 at AP 1322
cp = lambda c, pt, pn: rec("CHECKPOINT", R + c, R, misr=0, p_this=pt, p_next=pn, seq=(c >> pt) & 63)  # noqa: E731
g3 = with_frames(base(), f3); g3["tapes"] = [stream_tape([cp(4096, 12, 11), cp(6144, 11, 11)], 7000)]
case("g3-good", "G3", "PASS", g3)
x = copy.deepcopy(g3); x["tapes"][0]["records"][2]["fields"]["p_next"] = 12
case("g3-ignored", "G3", "FAIL", x)
x = copy.deepcopy(g3); x["tapes"][0]["records"][2]["fields"]["p_this"] = 11
case("g3-first-pthis", "G3", "FAIL", x)
x = copy.deepcopy(g3); x["tapes"][0]["records"][3]["fields"]["p_this"] = 12
case("g3-chain", "G3", "FAIL", x)
f3b = [reccfg(500, 0x010D, 0), reccfg(4500, 0x00CD, 0)]                  # AP 4822 after the first checkpoint
x = with_frames(base(), f3b); x["tapes"] = [stream_tape([cp(4096, 12, 11), cp(6144, 11, 11)], 7000)]
case("g3-early", "G3", "FAIL", x)
x = with_frames(base(), copy.deepcopy(f3b)); x["tapes"] = [stream_tape([cp(4096, 12, 12), cp(8192, 12, 11)], 9000)]
case("g3-late-write-good", "G3", "PASS", x)
f3c = [reccfg(500, 0x010D, 0), reccfg(R + 4096 - 322, 0x00CD, 0)]       # AP = the checkpoint cycle
x = with_frames(base(), f3c); x["tapes"] = [stream_tape([cp(4096, 12, 12), cp(8192, 12, 11)], 9000)]
case("g3-ambiguous", "G3", "FAIL", x)
# BOOT: P_BOOT 8 at b, changed to 10 after the first checkpoint
b0 = 3000
f3d = [reccfg(500, 0x010D, 0), reccfg(3500, 0x050D, 0)]                  # P_BOOT 8 -> 10 at AP 3822
bcp = lambda c, pt, pn: rec("CHECKPOINT", R + c, b0, misr=0, p_this=pt, p_next=pn, seq=(c >> pt) & 63)  # noqa: E731
x = with_frames(base(mode="BOOT"), f3d)
x["tapes"] = [stream_tape([], 2000), boot_tape([bcp(3072, 8, 8), bcp(3328, 8, 8), bcp(3584, 8, 8), bcp(3840, 8, 10),
                                               bcp(4864, 10, 10)], b0, 5000)]
case("g3-boot-good", "G3", "PASS", x)
x = copy.deepcopy(x); x["tapes"][1]["records"][7]["fields"]["p_next"] = 8
case("g3-boot-ignored", "G3", "FAIL", x)

# ---------------------------------------------------------------- G4: deframing with a (W, k) schedule (§8.6 :1046)
f4 = [reccfg(500, 0x010D, 0), reccfg(1000, 0x010B, 0)]                   # W 4 -> 2 at AP 1322
ap4 = f4[1]["ap"]
tw = lambda s, W, k=1: {"s": s, "w": 0x1234, "W": W, "k": k, "amb": False}  # noqa: E731
g4 = with_frames(base(), f4)
# fixture fixed 2026-12-17 after the first green attempt: words of 8 cycles (W 4, k 1) must not overlap
g4["trace_words"] = [tw(1300, 4), tw(ap4 - 8, 4), tw(ap4 + 2, 2), tw(ap4 + 40, 2)]
case("g4-good", "G4", "PASS", g4)
x = copy.deepcopy(g4); x["trace_words"].append(tw(ap4 + 100, 4))
case("g4-old-late", "G4", "FAIL", x)
x = copy.deepcopy(g4); x["trace_words"] = [tw(1300, 4), tw(ap4, 2)]
case("g4-new-early", "G4", "FAIL", x)
x = copy.deepcopy(g4); x["trace_words"] = [tw(1300, 4), tw(1304, 4)]
case("g4-overlap", "G4", "FAIL", x)
x = copy.deepcopy(g4); x["trace_words"][2] = tw(ap4 + 3, 4)
case("g4-old-at-ap3", "G4", "FAIL", x)
x = copy.deepcopy(g4); x["trace_words"][2] = tw(ap4 + 1, 4)
case("g4-old-in-window-good", "G4", "PASS", x)
x = copy.deepcopy(g4); x["deframe_errors"] = ["cycle 1500: FRAME 1 in beat 2 of the word whose FRAME started in cycle 1490"]
case("g4-errors", "G4", "FAIL", x)
x = copy.deepcopy(g4); x["trace_words"][3] = tw(ap4 + 40, 2, k=2)
case("g4-k-wrong", "G4", "FAIL", x)
x = with_frames(base(), copy.deepcopy(f4))
case("g4-no-words-na", "G4", "NA", x)
# 2026-12-17, role 丁's finding F1: no word may start at s >= AP + 3 while TRACE_EN = 0 is in effect (G-CHECKS §4)
f4e = [reccfg(500, 0x010D, 0), reccfg(1000, 0x010C, 0)]                  # TRACE_EN 0 from AP 1322 + 1
x = with_frames(base(), f4e); x["trace_words"] = [tw(1300, 4), tw(1400, 4)]
case("g4-trace-en-0-words", "G4", "FAIL", x)
x = with_frames(base(), copy.deepcopy(f4e)); x["trace_words"] = [tw(1300, 4), tw(f4e[1]["ap"] + 2, 4)]
case("g4-trace-en-0-window-good", "G4", "PASS", x)
x = base(); x["trace_words"] = [tw(1000, 4, k=2)]                         # no RECCFG: TRACE_EN 0 from reset
case("g4-trace-en-0-reset", "G4", "FAIL", x)

# ---------------------------------------------------------------- G6: mapping interlock (tape §10.4 :1301-1306)
MAP = [15, 16, 17, 18, 19, 0, 0]
f6 = [reccfg(500, 0x010D, 0)]                                            # TRACE_EN 1 from 823
g6 = with_frames(base(), f6)
g6["osel"] = [[0, [0] * 7], [900, MAP], [2000, [15, 16, 17, 0, 0, 0, 0]]]  # mapped 900-1999, TRACE[2:3] off from 2000
g6["trace_words"] = [tw(900, 4), tw(1000, 4), tw(2001, 4)]
case("g6-good", "G6", "PASS", g6)
x = copy.deepcopy(g6); x["trace_words"].insert(0, tw(880, 4))
case("g6-before-map", "G6", "FAIL", x)
x = copy.deepcopy(g6); x["trace_words"].append(tw(2002, 4))
case("g6-after-unmap", "G6", "FAIL", x)
x = copy.deepcopy(g6); x["osel"] = [[0, [0] * 7], [600, MAP]]; x["trace_words"] = [tw(700, 4)]
case("g6-trace-en-0", "G6", "FAIL", x)
x = with_frames(base(), [reccfg(500, 0x010D, 0), reccfg(1000, 0x010B, 0)])  # W 2 from 1323: TRACE[2:3] not needed
x["osel"] = copy.deepcopy(g6["osel"]); x["trace_words"] = [tw(900, 4), tw(2100, 2)]
case("g6-w2-good", "G6", "PASS", x)
x = with_frames(base(), [reccfg(500, 0x010D, 0), reccfg(1500, 0x010C, 0)])  # TRACE_EN 0 from AP 1822 + 1
x["osel"] = [[0, [0] * 7], [900, MAP]]; x["trace_words"] = [tw(900, 4), tw(1823, 4)]
case("g6-en-off-window-good", "G6", "PASS", x)
x = copy.deepcopy(x); x["trace_words"].append(tw(1825, 4))
case("g6-en-off-late", "G6", "FAIL", x)
x = copy.deepcopy(g6); x["osel"] = [[0, [0] * 7], [900, [15, 16, 17, 18, -1, 0, 0]]]; x["trace_words"] = [tw(1000, 4)]
case("g6-x-select", "G6", "FAIL", x)

# ---------------------------------------------------------------- G7: FF-queue peak under (CL) (tape §9.2 :1111-1131)
pins7 = [rec("SHORT_PIN", R + c, R, code=0, interval=5) for c in range(100, 400, 8)]
g7 = with_frames(base(cl=True), [reccfg(500, 0x010D, 0)])
g7["tapes"] = [stream_tape(pins7 + [rec("HOST_OP", R + 1000, R, type=0, addr=0, data=0, interval=5)], 5000)]
g7["q"] = [[0, 0], [R + 200, 11], [R + 201, 3]]
case("g7-good", "G7", "PASS", g7)
x = copy.deepcopy(g7); x["q"] = [[0, 0], [R + 200, 12], [R + 201, 3]]
case("g7-peak12", "G7", "FAIL", x)
x = copy.deepcopy(g7)
x["tapes"][0]["records"] += [rec("HOST_OP", R + 2000, R, type=0, addr=0, data=0, interval=5),
                             rec("MARK", R + 2002, R, tag=1, interval=2)]
x["tapes"][0]["records"].sort(key=lambda r: (r["sim"] is None, r["sim"] or 0, r["rec"] == "TAPE_END"))
case("g7-not-cl-host", "G7", "FAIL", x)
x = copy.deepcopy(g7)
x["tapes"][0]["records"] += [rec("LONG_PIN", R + 3000 + i, R, m=7 * i + 3, interval=1) for i in range(3)]
x["tapes"][0]["records"].sort(key=lambda r: (r["sim"] is None, r["sim"] or 0, r["rec"] == "TAPE_END"))
case("g7-not-cl-pins", "G7", "FAIL", x)
x = copy.deepcopy(g7); x["spec"]["cl"] = False
case("g7-no-cl-na", "G7", "NA", x)
x = copy.deepcopy(g7); x["q"] = [[0, 0], [R + 200, 11], [R + 201, 3], [6000, 13]]   # after e: not in the interval
case("g7-after-e-good", "G7", "PASS", x)

# ---------------------------------------------------------------- G8: ena schedule (isa 9.2 :8425-8467)
ev = [[0, "ena", 0, 0], [37, "ena", 0, 1], [74, "ena", 0, 0], [111, "ena", 0, 1]]
g8 = base(bg={"e": ev}, steps=[{"op": "mark_cycle", "name": "bg:e"}])
g8["cycle_marks"] = {"bg:e": 5000}
g8["ena_changes"] = [[5000, 0], [5037, 1], [5074, 0], [5111, 1]]
case("g8-good", "G8", "PASS", g8)
x = copy.deepcopy(g8); x["ena_changes"].pop()
case("g8-missing", "G8", "FAIL", x)
x = copy.deepcopy(g8); x["ena_changes"][2][0] = 5075
case("g8-cycle", "G8", "FAIL", x)
x = copy.deepcopy(g8); x["ena_changes"][1][1] = 0
case("g8-level", "G8", "FAIL", x)
case("g8-none-na", "G8", "NA", base())

# ---------------------------------------------------------------- G9: exact-timing intents
f9 = [reccfg(500, 0x010D, 0), mark(2000, 0x1234)]
ap9 = f9[1]["ap"]
g9 = with_frames(base(intents=[{"what": "pin at MARK AP", "kind": "pin_at", "at": "ap:mk"},
                               {"what": "CNT residue", "kind": "residue", "at": "ap:mk", "mod": 256,
                                "r": (ap9 - R) % 256},
                               {"what": "gap", "kind": "gap", "from": "ap:rc", "to": "ap:mk", "n": ap9 - 822},
                               {"what": "checkpoint", "kind": "cp_at", "at": "cyc:c1"},
                               {"what": "beat", "kind": "beat", "at": "ap:mk", "j": 1}]), f9)
g9["marks"] = {"rc": 0, "mk": 1}
g9["cycle_marks"] = {"c1": R + 4096}
g9["tapes"] = [stream_tape([rec("SHORT_PIN", ap9, R, code=0, interval=9), rec("MARK", ap9, R, tag=0x1234, interval=0),
                            cp(4096, 12, 12)], 5000)]
g9["trace_words"] = [tw(ap9 - 3, 4)]                                     # k 1: beat j covers s + 2j .. s + 2j + 1
case("g9-good", "G9", "PASS", g9)
x = copy.deepcopy(g9); x["tapes"][0]["records"][2].update(sim=ap9 + 1, cycle=ap9 + 1 - R)
case("g9-pin-miss", "G9", "FAIL", x)
x = copy.deepcopy(g9); x["spec"]["intents"][1]["r"] += 1
case("g9-residue-miss", "G9", "FAIL", x)
x = copy.deepcopy(g9); x["spec"]["intents"][4]["j"] = 2
case("g9-beat-miss", "G9", "FAIL", x)
x = copy.deepcopy(g9); x["cycle_marks"]["c1"] += 1
case("g9-cp-miss", "G9", "FAIL", x)
x = copy.deepcopy(g9); x["spec"]["intents"][0]["kind"] = "whatever"
case("g9-unknown-kind", "G9", "USAGE", x)
case("g9-none-na", "G9", "NA", base())

# ---------------------------------------------------------------- G10: BOOT additions
# (a) the ARM record's pair = the effective setting in effect at b (tape §5.7, §5.4)
fa = [reccfg(500, 0x010D, 0x0021), frame(2989 - 2 - 8, [6, 0])]
b0 = fa[1]["ap"]
g10a = with_frames(base(mode="BOOT"), fa)
g10a["tapes"] = [stream_tape([], 2000), boot_tape([], b0, b0 + 500, pen=1, a=0, bb=1)]
case("g10a-good", "G10a", "PASS", g10a)
x = copy.deepcopy(g10a); x["tapes"][1]["records"][0]["fields"].update(pen=0, b=0)
case("g10a-wrong", "G10a", "FAIL", x)
case("g10a-none-na", "G10a", "NA", base())
# (b) RDBOOT at a start address (isa A.6.14 :10592-10609)
W20 = [0xE400 + i for i in range(20)]
fb = [reccfg(500, 0x010D, 0), read(6000, 0x43, [20]), rdboot(7000, 0, W20 + [0, 0]),
      rdboot(9000, 16, W20[16:] + [0, 0]), rdboot(11000, 0xFFFE, [0, 0, 0, 0])]
g10b = with_frames(base(mode="BOOT"), fb)
g10b["tapes"] = [stream_tape([], 2000), boot_tape([], 3000, 4000, frame_i=2, words=W20)]
case("g10b-good", "G10b", "PASS", g10b)
x = copy.deepcopy(g10b); x["frames"][3] = dict(rdboot(9000, 16, W20[16:] + [0, 0x5A5A]), i=3)
case("g10b-beyond", "G10b", "FAIL", x)
x = copy.deepcopy(g10b); x["frames"][3] = dict(rdboot(9000, 16, [W20[17]] + W20[17:] + [0, 0]), i=3)
case("g10b-shifted", "G10b", "FAIL", x)
x = copy.deepcopy(g10b); x["frames"][4] = dict(rdboot(11000, 0xFFFE, [0, 0, W20[0], W20[1]]), i=4)
case("g10b-wrap", "G10b", "FAIL", x)
case("g10b-none-na", "G10b", "NA", base())
# (c) refused RDBOOT: MISO 0 to the end; HIF_ERR unchanged
fc = [reccfg(500, 0x010D, 0), read(5000, 0x40, [0]), rdboot(6000, 0, [0, 0], ok=False), read(7000, 0x40, [0])]
g10c = with_frames(base(), fc)
g10c["state"] = [[0, 0]]
case("g10c-good", "G10c", "PASS", g10c)
x = copy.deepcopy(g10c); x["frames"][2]["miso"][5] = 0x12
case("g10c-miso", "G10c", "FAIL", x)
x = copy.deepcopy(g10c); x["frames"][3] = dict(read(7000, 0x40, [0x0100]), i=3)
case("g10c-hif-err", "G10c", "FAIL", x)
x = copy.deepcopy(g10c); x["frames"][2] = dict(rdboot(6000, 0, [0, 0]), i=2)
case("g10c-accepted-in-state0", "G10c", "FAIL", x)
case("g10c-none-na", "G10c", "NA", base())

# ---------------------------------------------------------------- usage
x = copy.deepcopy(g1); del x["frames"]
case("usage-missing-key", "G1", "USAGE", x)


def run_case(name, check, facts, tmp):
    p = os.path.join(tmp, name + ".json")
    with open(p, "w") as f:
        json.dump(facts, f)
    r = subprocess.run([sys.executable, "-I", IMPL, check, p], capture_output=True, text=True, timeout=60)
    out = (r.stdout + r.stderr).strip()
    if r.returncode == 2:
        return "USAGE", out
    lines = [ln for ln in r.stdout.splitlines() if ln.startswith("GCHK ")]
    if check == "all":
        if not lines:
            return "NOLINE", out
        return ("FAIL" if r.returncode == 1 else "PASS"), out
    if len(lines) != 1:
        return "NOLINE", out
    v = lines[0].split()[2]
    if (v == "FAIL") != (r.returncode == 1):
        return f"EXIT{r.returncode}-{v}", out
    return v, out


def main():
    ok = bad = 0
    with tempfile.TemporaryDirectory() as tmp:
        for name, check, want, facts in CASES:
            got, out = run_case(name, check, facts, tmp)
            good = got == want
            ok += good
            bad += not good
            print(f"CASE {name} want={want} got={got} {'ok' if good else 'WRONG'}"
                  + ("" if good else f" | {out[:300]}"))
    print(f"TEST_GCHECK pass={ok} fail={bad} impl={os.path.relpath(IMPL, os.path.join(HERE, '..', '..', '..'))}")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

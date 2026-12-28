#!/usr/bin/env python3
"""Stimulus specs of W9-S12 cut C (role 乙; docs/plans/w9/s12/CUTC.md §1, G-CHECKS.md §0-§12): spec.json files in the
record bench's form (test/rec/specs.py, rec_driver.py steps) plus the cut C keys `row`, `gchecks`, `end`, `variant`,
`family`, `replay_expect_fail`, `cl`, `bg`, `intents`.

  cutc_specs.py OUTDIR [ROWSPEC ...]     ROWSPEC: a spec name or a row number (all its specs); default: all
Writes OUTDIR/<name>.json and OUTDIR/registry-lines.txt ('<name> <sha256> w9-s12:cut-c', the line test/rec's registry
needs so its verdict runs; appended only to the bench copy in the container, never to test/rec).

Set a1 = T1-a and T2-a of CUTC §3: rows 1-14 and 16, 17, 22; set a2 = T2-b rows 18-20; set b1 = T3-a BOOT rows 24-31; set c1 =
the MISR rows 32-34 (main 2026-12-18); set d1 = row 21. Cycle arithmetic used below (isa A.2.2, the driver's
schedule, test/rec/hostframes.py): a frame step that follows a mark_cycle step at cycle m starts at m + 1; its bit b
rises at first + 8 + 8b; the action point of a header ending at bit b is that rise + 2 (G-CHECKS §0); a pad change
applied in cycle x shows in M(x + 2) (two-flop synchronizer, tape §2.3). RECCFG: AP = first + 322; MARK: first + 194."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "rec"))
import provenance  # noqa: E402
import specs as S  # noqa: E402

OSEL_A, OSEL_B = S.OSEL_A, S.OSEL_B
AP_RECCFG, AP_MARK = 322, 194                  # AP - first


def cfg0_of(en=1, W=4, k=1, ps=12, pb=8):
    return en | ({1: 0, 2: 1, 4: 2}[W] << 1) | (k << 3) | ((ps - 8) << 6) | ((pb - 8) << 9)


def close(max_poll=400, gap=64, value=0x0A):
    return [{"op": "frame", "kind": "recclose", "label": "RECCLOSE", "mark": "recclose"},
            {"op": "poll", "ra": 0x42, "mask": 0x0F, "value": value, "max": max_poll, "gap": gap,
             "save": "rec_stat_end", "label": "REC_STAT until STATE 2 and CHAIN_EMPTY"},
            {"op": "idle", "cycles": 20}]


def reccfg(c0, c1=0, mark=None, label="RECCFG"):
    s = {"op": "frame", "kind": "reccfg", "args": [c0, c1], "label": label}
    if mark:
        s["mark"] = mark
    return s


def mk(name, row, steps, cfg0=0x010D, W=4, k=1, max_cycles=20000, gchecks=("G1", "G6"), end="RECCLOSE",
       variant=False, **extra):
    fam = "spi-fast" if (W, k) == (4, 0) else "default"
    exp = [] if (W, k) in ((4, 1), (4, 0)) else ["WK"]
    if end == "OVERFLOW":
        exp += ["OVF", "CLOSE"]
    sp = {"name": name, "mode": "STREAM", "period_ns": 20, "W": W, "k_trace": k, "cfg0": cfg0, "cfg1": 0, **S.PADS,
          "max_cycles": max_cycles, "source": f"w9-s12 cut C row {row}", "row": row, "gchecks": list(gchecks),
          "end": end, "variant": bool(variant or end != "RECCLOSE"), "family": fam, "replay_expect_fail": exp,
          "steps": steps}
    sp.update(extra)
    return sp


def set_a1():
    out = []
    P = S.prologue
    # row 1: each M bit alone (pin codes 0-12)
    st = P(0x010D) + [{"op": "frame", "kind": "wcfg", "args": [3, 0x05, [0x0000]], "label": "LISTEN_EN = 0"}]
    for i in range(13):
        on = {"op": "pins", "ui": (1 << i) if i < 5 else 0, "uio": (1 << (i - 5)) if i >= 5 else 0}
        st += [on, {"op": "idle", "cycles": 40}, {"op": "pins", "ui": 0, "uio": 0}, {"op": "idle", "cycles": 40}]
    out.append(mk("r01-codes", 1, st + close()))
    # row 2: pair code 13 and its neighbours; P_STREAM 15 and the events after the first checkpoint (CNT 4096,
    # P_this 12 from reset) so that no checkpoint falls inside the 2300-cycle gap
    ev = [[10, "ui", 0, 1], [10, "ui", 1, 1], [50, "ui", 0, 0], [60, "ui", 1, 0], [100, "ui", 0, 1], [100, "ui", 1, 1],
          [100, "ui", 2, 1], [150, "ui", 2, 0], [2300, "ui", 0, 0], [2300, "ui", 1, 0]]
    st = P(0x01CD) + [reccfg(0x01CD, 0x0021, "pairon", "RECCFG pair (0, 1)"), {"op": "idle", "cycles": 3500},
                      {"op": "events", "anchor": "now", "list": ev}, {"op": "idle", "cycles": 50}]
    out.append(mk("r02-pair13", 2, st + close(), cfg0=0x01CD, max_cycles=20000))
    # row 3: PAIR records on a change only; both pair pins flip in the cycle of the RECCFG that turns the pair on
    # (its pin record uses the old setting: LONG_PIN, tape §5.4)
    dt = 1 + AP_RECCFG - 2
    st = P(0x010D) + [{"op": "mark_cycle", "name": "bg:p1"}, reccfg(0x010D, 0x0021, "on1", "pair on (0, 1)"),
                      {"op": "idle", "cycles": 100}, reccfg(0x010D, 0x0000, "off", "pair off"),
                      {"op": "idle", "cycles": 100}, reccfg(0x010D, 0x0006, "aonly", "PAIR_A 3 with PAIR_EN 0"),
                      {"op": "idle", "cycles": 100}, reccfg(0x010D, 0x0021, "on2", "pair on (0, 1)"),
                      {"op": "idle", "cycles": 100}, reccfg(0x010D, 0x0041, "b2", "pair (0, 2)"),
                      {"op": "idle", "cycles": 100}]
    out.append(mk("r03-pair", 3, st + close(), gchecks=("G1", "G6", "G9"),
                  bg={"p1": [[dt, "ui", 0, 1], [dt, "ui", 1, 1]]},
                  intents=[{"what": "pair pins flip in the cycle of the pair-on RECCFG", "kind": "pin_at",
                            "at": "ap:on1"}]))
    # row 4: MARK records; a MARK after the tape is refused and sets MARK_REF (HIF_ERR bit 3, isa A.10.1)
    st = P(0x010D) + [{"op": "frame", "kind": "mark", "args": [0x1234], "mark": "mk1", "label": "MARK 1234"},
                      {"op": "idle", "cycles": 50},
                      {"op": "frame", "kind": "mark", "args": [0xFFFE], "mark": "mk2", "label": "MARK FFFE"},
                      {"op": "idle", "cycles": 50}] + close() + [
        {"op": "frame", "kind": "mark", "args": [0x0001], "mark": "mk3", "check_ack": False,
         "label": "MARK after the tape (refused)"},
        {"op": "read", "ra": 0x40, "n": 1, "expect": [0x0008], "save": "hif_err", "label": "HIF_ERR = MARK_REF"},
        {"op": "idle", "cycles": 20}]
    out.append(mk("r04-mark", 4, st, gchecks=("G1", "G2", "G6")))
    # row 5: (a) a MARK whose action point is a pin-change cycle (MARK with interval 0); (b) a RECCFG pair change whose
    # AP is the first scheduled checkpoint (CNT 4096, P_this 12) with a 2-bit pin flip in it: LONG_PIN + PAIR +
    # CHECKPOINT = 7 words, PAIR interval 0 (tape §4.4); (c) a WCFG OP (LISTEN_EN = 1, its reset value) in the next
    # checkpoint cycle (CNT 8192) with a 2-bit flip: LONG_PIN + HOST_OP + CHECKPOINT = 8 words. Exact cycles through
    # simout_drv's at:<X> marks (frame first = R + X): RECCFG AP = first + 322, WCFG OP = first + 258 (rise 31 + 2).
    # G3 is not named: a RECCFG AP on a checkpoint cycle is its ambiguous case (P unchanged here).
    st = P(0x010D) + [{"op": "mark_cycle", "name": "bg:m1"},
                      {"op": "frame", "kind": "mark", "args": [0x5A5A], "mark": "mk", "label": "MARK 5A5A"},
                      {"op": "idle", "cycles": 50},
                      {"op": "mark_cycle", "name": f"at:{4096 - AP_RECCFG}"}, {"op": "mark_cycle", "name": "bg:p1"},
                      reccfg(0x010D, 0x0021, "pc", "pair (0, 1) at the checkpoint of CNT 4096"),
                      {"op": "idle", "cycles": 50},
                      {"op": "mark_cycle", "name": f"at:{8192 - 258}"}, {"op": "mark_cycle", "name": "bg:o1"},
                      {"op": "frame", "kind": "wcfg", "args": [3, 0x05, [0x0001]], "label": "WCFG LISTEN_EN = 1 at CNT 8192"},
                      {"op": "idle", "cycles": 50}]
    out.append(mk("r05-mark0", 5, st + close(), gchecks=("G1", "G2", "G6", "G9"), max_cycles=20000,
                  bg={"m1": [[1 + AP_MARK - 2, "ui", 0, 1]],
                      "p1": [[AP_RECCFG - 1, "ui", 2, 1], [AP_RECCFG - 1, "ui", 3, 1]],
                      "o1": [[258 - 1, "ui", 2, 0], [258 - 1, "ui", 3, 0]]},
                  intents=[{"what": "pin change in the MARK action point", "kind": "pin_at", "at": "ap:mk"},
                           {"what": "pair RECCFG AP on the CNT 4096 checkpoint", "kind": "cp_at", "at": "ap:pc"},
                           {"what": "2-bit pin change in that cycle", "kind": "pin_at", "at": "ap:pc"},
                           {"what": "the pair RECCFG AP is CNT 4096", "kind": "residue", "at": "ap:pc", "mod": 8192,
                            "r": 4096}]))
    # row 6: intervals 2047 and 2048 (P_STREAM 15, after the first checkpoint), then two bits in one cycle
    ev = [[10, "ui", 0, 1], [2057, "ui", 0, 0], [4105, "ui", 0, 1], [4205, "ui", 0, 0], [4205, "ui", 1, 1]]
    st = P(0x01CD) + [{"op": "idle", "cycles": 3500}, {"op": "events", "anchor": "now", "list": ev},
                      {"op": "idle", "cycles": 50}]
    out.append(mk("r06-gaps", 6, st + close(), cfg0=0x01CD, max_cycles=20000))
    # row 7: P_STREAM 12 -> 11 before the first checkpoint (CNT 4096), 11 -> 15 between 4096 and 6144
    st = P(0x010D) + [reccfg(0x00CD, 0, "p11", "P_STREAM 11"), {"op": "idle", "cycles": 3000},
                      reccfg(0x01CD, 0, "p15", "P_STREAM 15"), {"op": "idle", "cycles": 2500}]
    out.append(mk("r07-pchange", 7, st + close(), gchecks=("G1", "G3", "G6"), max_cycles=20000))
    # row 8: P_STREAM 15 over 75,000 cycles, a pin flip every 5,000
    st = P(0x01CD) + [{"op": "toggle", "bit": 0, "every": 5000, "n": 15}, {"op": "idle", "cycles": 100}]
    out.append(mk("r08-p15", 8, st + close(), cfg0=0x01CD, gchecks=("G1", "G3", "G6"), max_cycles=95000))
    # row 9: P_STREAM 8, >= 64 checkpoints at P 8 after the first (CNT 4096): to CNT >= 20480 + margin
    st = P(0x000D) + [{"op": "idle", "cycles": 23000}]
    out.append(mk("r09-p8", 9, st + close(), cfg0=0x000D, gchecks=("G1", "G3", "G6"), max_cycles=35000))
    # row 10: every (W, k_trace)
    for W in (1, 2, 4):
        for k in range(8):
            c0 = cfg0_of(1, W, k, 12, 8)
            L = (16 // W) << k
            st = P(c0) + [{"op": "toggle", "bit": 0, "every": 40, "n": 30}, {"op": "idle", "cycles": 50}]
            out.append(mk(f"r10-w{W}k{k}", 10, st + close(400, max(64, 2 * L)), cfg0=c0, W=W, k=k,
                          gchecks=("G1", "G4", "G6"), max_cycles=30000 + 60 * L))
    # row 11: RECCFG with its action point in beat 1 of a word (W, then k_trace, then TRACE_EN), from a backlog
    # (rd118's pattern: 2 words per 15 cycles); phase offsets (>= 2, the phase step's minimum): (offset + 322) mod L
    # in beat 1: W4 k2 and W2 k2 (beat 4 cycles): offset 3 (325 mod 16 = 5, mod 32 = 5); W2 k1 (L 16, beat 2
    # cycles): offset 16 (338 mod 16 = 2)
    pat = {"op": "pattern", "values": [[0x0F, 0x7F], [0x0E, 0xF7]], "every": 15, "n": 160}
    ph = lambda off: {"op": "phase", "pad": 0, "offset": off, "max": 3000}  # noqa: E731
    st = P(0x0F15) + [pat,
                      ph(3), reccfg(0x0F13, 0, "w2", "W 4 -> 2 (k 2)"),
                      ph(3), reccfg(0x0F0B, 0, "k1", "k 2 -> 1 (W 2)"),
                      ph(16), reccfg(0x0F0A, 0, "en0", "TRACE_EN 0"), {"op": "idle", "cycles": 200},
                      reccfg(0x0F0B, 0, "en1", "TRACE_EN 1"),
                      ph(16), reccfg(0x0F15, 0, "back", "W 4, k 2"),
                      {"op": "poll", "ra": 0x42, "mask": 0x08, "value": 0x08, "max": 200, "gap": 64, "label": "drain"}]
    out.append(mk("r11-midword", 11, st + close(), cfg0=0x0F15, W=4, k=2, variant=True, max_cycles=40000,
                  gchecks=("G1", "G4", "G6", "G9"),
                  intents=[{"what": "W change in beat 1", "kind": "beat", "at": "ap:w2", "j": 1},
                           {"what": "k change in beat 1", "kind": "beat", "at": "ap:k1", "j": 1},
                           {"what": "TRACE_EN 0 in beat 1", "kind": "beat", "at": "ap:en0", "j": 1},
                           {"what": "back to W 4 k 2 in beat 1", "kind": "beat", "at": "ap:back", "j": 1}]))
    # row 12: mapping interlock: TRACE[2], TRACE[3] unmapped (OSEL_UO_B 0) during 200 pin words, then mapped
    st = [{"op": "reset", "cycles": 8, "ui": 0x40}, {"op": "nop_until_ready", "max": 40, "gap": 32},
          reccfg(0x010D, 0, "reccfg"),
          {"op": "frame", "kind": "wcfg", "args": [3, 0x00, [OSEL_A, 0x0000]], "label": "partial map", "mark": "map"},
          {"op": "read", "ra": 0x38, "n": 2, "save": "id"},
          {"op": "frame", "kind": "hifclr", "args": [0x9F], "label": "HIFCLR"},
          {"op": "toggle", "bit": 0, "every": 4, "n": 200}, {"op": "idle", "cycles": 50},
          {"op": "frame", "kind": "wcfg", "args": [3, 0x00, [OSEL_A, OSEL_B]], "label": "full map", "mark": "map2"}]
    out.append(mk("r12-interlock", 12, st + close(), max_cycles=20000))
    # row 13: WCFG and CTRL after the STREAM tape; REC_STAT stays STATE 2 with CHAIN_EMPTY
    st = P(0x010D) + [{"op": "toggle", "bit": 0, "every": 40, "n": 20}, {"op": "idle", "cycles": 50}] + close() + [
        {"op": "frame", "kind": "wcfg", "args": [3, 0x05, [0x0000]], "label": "WCFG after the tape"},
        {"op": "frame", "kind": "ctrl", "args": [0, 2], "label": "CTRL STOP core0 after the tape"},
        {"op": "poll", "ra": 0x42, "mask": 0x0F, "value": 0x0A, "max": 20, "gap": 64, "save": "rec_stat_after",
         "label": "REC_STAT after the OPs"},
        {"op": "idle", "cycles": 300}]
    out.append(mk("r13-after", 13, st, max_cycles=20000))
    # row 14: ena toggled every 37 cycles (40 changes, ending at 1) through a frame-free and a frame-carrying stretch
    ena = [[1 + 37 * i, "ena", 0, i % 2] for i in range(40)]
    st = P(0x010D) + [{"op": "mark_cycle", "name": "bg:e"}, {"op": "idle", "cycles": 700},
                      {"op": "read", "ra": 0x38, "n": 2, "save": "id2"},
                      {"op": "read", "ra": 0x38, "n": 2, "save": "id3"},
                      {"op": "read", "ra": 0x38, "n": 2, "save": "id4"},
                      {"op": "toggle", "bit": 0, "every": 10, "n": 40}, {"op": "idle", "cycles": 50}]
    out.append(mk("r14-ena", 14, st + close(), gchecks=("G1", "G6", "G8"), bg={"e": ena}, max_cycles=20000))
    # row 16: overflow with the port off (TRACE_EN 0, mapped), then the port on; REC_STAT 0x0E (STATE 2, OVF,
    # CHAIN_EMPTY; isa A.9 0x42)
    st = P(0x010C) + [{"op": "toggle", "bit": 0, "every": 2, "n": 1200}, {"op": "idle", "cycles": 100},
                      reccfg(0x010D, 0, "enable", "TRACE_EN 1"),
                      {"op": "poll", "ra": 0x42, "mask": 0x0F, "value": 0x0E, "max": 400, "gap": 64,
                       "save": "rec_stat_end", "label": "REC_STAT until STATE 2, OVF, CHAIN_EMPTY"},
                      {"op": "idle", "cycles": 20}]
    out.append(mk("r16-ovf-off", 16, st, cfg0=0x010C, end="OVERFLOW", max_cycles=40000))
    # row 17: overflow while the port drains (W 4, k 1: 1 word per 8 cycles against 1 per 2)
    st = P(0x010D) + [{"op": "toggle", "bit": 0, "every": 2, "n": 2000},
                      {"op": "poll", "ra": 0x42, "mask": 0x0F, "value": 0x0E, "max": 400, "gap": 64,
                       "save": "rec_stat_end", "label": "REC_STAT until STATE 2, OVF, CHAIN_EMPTY"},
                      {"op": "idle", "cycles": 20}]
    out.append(mk("r17-ovf-drain", 17, st, end="OVERFLOW", max_cycles=40000))
    # row 22: a chip reset truncates the first tape (backlog in the chain); a second tape closes normally
    st = P(0x010D) + [{"op": "toggle", "bit": 0, "every": 4, "n": 300}, {"op": "idle", "cycles": 200}] + \
        P(0x010D) + [{"op": "toggle", "bit": 0, "every": 40, "n": 10}, {"op": "idle", "cycles": 50}] + close()
    out.append(mk("r22-trunc", 22, st, end="TRUNCATED", max_cycles=30000))
    return out


def set_a2():
    """T2-b: the exact overflow corners (CUTC rows 18-20). Cycles from run w9s12-t1a-t2a-20261217233935's r17-ovf-drain
    (deterministic simulation): R = sim 11, the toggle step starts in sim 1828 (first pin record in tape cycle 1820),
    the first refused bundle (c_o) is a 1-word pin bundle in tape cycle 3202, with slack 0 in 3198 (r = 0) and in
    3200 (r = 1)."""
    out = []
    P = S.prologue
    tog = {"op": "toggle", "bit": 0, "every": 2, "n": 2000}
    ovf_end = [{"op": "poll", "ra": 0x42, "mask": 0x0F, "value": 0x0E, "max": 400, "gap": 64, "save": "rec_stat_end",
                "label": "REC_STAT until STATE 2, OVF, CHAIN_EMPTY"}, {"op": "idle", "cycles": 20}]
    # row 18: r17's stimulus already holds a bundle with o - r + n = CAP - 7 and r = 1 (tape cycle 3200)
    out.append(mk("r18-accept", 18, P(0x010D) + [tog] + ovf_end, end="OVERFLOW", max_cycles=40000))
    # row 19: the same toggles 894 cycles later: c_o = 3202 + 894 = 4096, the first scheduled checkpoint cycle (the
    # serializer's beat grid has period 2 at k 1, so an even shift keeps its phase)
    out.append(mk("r19-ovf-cp", 19, P(0x010D) + [{"op": "idle", "cycles": 894}, tog] + ovf_end, end="OVERFLOW",
                  max_cycles=40000, gchecks=("G1", "G6", "G9"),
                  intents=[{"what": "c_o on CNT 4096", "kind": "residue", "at": "co", "mod": 4096, "r": 0}]))
    # row 20: r17's toggles as a background schedule (same cycles), and RECCLOSE with its action point in tape cycle
    # 3202, where the 1-word pin bundle is refused in r17: the tape closes with TAPE_END reason 0 (tape §8.3)
    tg = [[1 + 2 * i, "ui", 0, (i + 1) % 2] for i in range(2000)]
    st = P(0x010D) + [{"op": "mark_cycle", "name": "bg:t"}, {"op": "mark_cycle", "name": f"at:{3202 - 66}"},
                      {"op": "frame", "kind": "recclose", "label": "RECCLOSE at a refusing cycle", "mark": "recclose"},
                      {"op": "poll", "ra": 0x42, "mask": 0x0F, "value": 0x0A, "max": 400, "gap": 64,
                       "save": "rec_stat_end", "label": "REC_STAT until STATE 2 and CHAIN_EMPTY"},
                      {"op": "idle", "cycles": 20}]
    out.append(mk("r20-close-refuse", 20, st, max_cycles=40000, gchecks=("G1", "G6", "G9"), bg={"t": tg},
                  intents=[{"what": "RECCLOSE AP = tape cycle 3202", "kind": "residue", "at": "ap:recclose",
                            "mod": 65536, "r": 3202}]))   # the pin change in e is not a record (the tape ends);
    # reach row 20 (would_refuse, from the probe's m) checks it
    return out


AP_ARM = 66                                    # ARM and RECCLOSE: AP - first (1-byte frame)
# core0 program for the MISR rows: SETX vp0=1 (0xCA11), SETX vp0=0 (0xCA10), JMP ALWAYS 0 (0x0500; isa §4.2, NOP =
# 0x2500 = JMP !ALWAYS); the encodings of tools/modelrun/test/fixtures/setx_pulse.hex. uo_out[5] = core0 vp0 (select
# code 1, OSEL_UO_B bits [14:10]); TRACE/FRAME stay on uo_out[0..4]. Q changes every cycle (PC, uo_out[5]).
LOOP = [0xCA11, 0xCA10, 0x0500]
OSEL_B_CORE = OSEL_B | (1 << 10)


def core_load():
    return [{"op": "frame", "kind": "wprog", "args": [0, 0, LOOP], "label": "load core0 SETX loop"},
            {"op": "frame", "kind": "wcfg", "args": [3, 0x01, [OSEL_B_CORE]], "label": "OSEL uo_out[5] = core0 vp0"}]


def core_start(mark="start"):
    return {"op": "frame", "kind": "ctrl", "args": [0, 1], "label": "START core0", "mark": mark}


def tog(n, every=40, bit=0):
    return {"op": "toggle", "bit": bit, "every": every, "n": n}


def pre(c0, extra=()):
    """STREAM part of a BOOT run: prologue, extra steps, 10 pin flips, RECCLOSE, CHAIN_EMPTY; the trace map stays on
    (RDBOOT then sees the port open)."""
    return S.prologue(c0) + list(extra) + [
        tog(10), {"op": "idle", "cycles": 50},
        {"op": "frame", "kind": "recclose", "label": "RECCLOSE STREAM", "mark": "recclose_stream"},
        {"op": "poll", "ra": 0x42, "mask": 0x0F, "value": 0x0A, "max": 100, "gap": 64, "save": "rec_stat_stream",
         "label": "REC_STAT until STATE 2 and CHAIN_EMPTY"}]


def arm(mark="arm"):
    return {"op": "frame", "kind": "arm", "label": "ARM", "mark": mark}


def bclose(mark="recclose", read=True):
    st = [{"op": "frame", "kind": "recclose", "label": "RECCLOSE BOOT", "mark": mark},
          {"op": "poll", "ra": 0x42, "mask": 0x0F, "value": 0x0B, "max": 50, "gap": 32, "save": "rec_stat_end",
           "label": "REC_STAT until STATE 3 and CHAIN_EMPTY"}]
    return st + ([{"op": "rdboot"}, {"op": "idle", "cycles": 20}] if read else [])


def bmk(name, row, steps, cfg0=0x010D, boot_ends=("RECCLOSE",), variant=False,
        gchecks=("G1", "G6", "G10a", "G10b"), **kw):
    sp = mk(name, row, steps, cfg0=cfg0, gchecks=gchecks, variant=variant, **kw)
    sp["mode"] = "BOOT"
    sp["boot_ends"] = list(boot_ends)
    return sp


OVF_POLL = {"op": "poll", "ra": 0x42, "mask": 0x0F, "value": 0x0F, "max": 400, "gap": 64, "save": "rec_stat_ovf",
            "label": "REC_STAT until STATE 3, OVF, CHAIN_EMPTY"}


def set_b1():
    """T3-a: BOOT rows 24-31 (CUTC §1 T3). Every run first records a short STREAM tape (pre), then ARMs: b = AP =
    first + 66; at:<X> puts a frame's first cycle at R + X, so CNT(b) = X + 66. A RDBOOT of the whole tape is
    the last read of each ARM epoch (vvariant.py's BOOT mode and facts.py take it)."""
    out = []
    # row 24: BOOT start (9-word origin bundle), close, RDBOOT with the port mapped
    st = pre(0x010D) + [{"op": "read", "ra": 0x44, "n": 1, "save": "rec_cfg0_at_arm"}, arm(), tog(20),
                        {"op": "idle", "cycles": 50}] + bclose()
    out.append(bmk("r24-boot", 24, st, max_cycles=30000))
    # row 25: five BOOT tapes, CNT(b + k) = 0 mod 256 for k = 0..4 (the window of tape §6.1), ARMs 8192 cycles apart
    st = pre(0x010D)
    intents = []
    for k in range(5):
        m = "arm" if k == 4 else f"arm{k}"
        st += [{"op": "mark_cycle", "name": f"at:{256 * (20 + 32 * k) - k - AP_ARM}"}, arm(m), tog(10),
               {"op": "idle", "cycles": 50}] + bclose("recclose" if k == 4 else f"recclose{k}")
        intents.append({"what": f"CNT(b + {k}) = 0 mod 256", "kind": "residue", "at": f"ap:{m}", "mod": 256,
                        "r": (256 - k) % 256})
    out.append(bmk("r25-window", 25, st, boot_ends=("RECCLOSE",) * 5, variant=True, max_cycles=60000,
                   gchecks=("G1", "G3", "G6", "G9", "G10a", "G10b"), intents=intents))
    # row 26: P_BOOT 8 -> 10 during the BOOT tape
    st = pre(0x010D) + [arm(), tog(10), reccfg(0x050D, 0, "pb10", "P_BOOT 10"), tog(60),
                        {"op": "idle", "cycles": 50}] + bclose()
    out.append(bmk("r26-pboot", 26, st, max_cycles=30000, gchecks=("G1", "G3", "G6", "G10a", "G10b")))
    # row 27: RDBOOT refused in state 0 (STREAM recording), 2 (STREAM closed) and 3 with CHAIN_EMPTY 0 (the BOOT
    # tape just closed by an overflow, its closing words still entering the SRAM), HIF_ERR read before and after each;
    # accepted in state 3 from 500 past REC_WCNT 512 and from 0xFFF0 past 0xFFFF (no wrap, isa A.6.14); the full read
    # last. Timing (bdb624a9b runs: a bg schedule's dt 0 is the cycle before the next frame's first, r31; r28: STATE
    # 3 from c_o + 1, q 7 -> 0 by c_o + 8, so CHAIN_EMPTY 0 in c_o + 1 .. c_o + 7): ARM first R + 6000, b = R + 6066
    # (CNT(b) 6066, checkpoints at tape cycles 78, 334, 590, 846); single-bit changes in M(b + 5 + 2j); o = 9 + pins
    # + 3 per checkpoint reaches 505 with the pin of tape cycle 971, so c_o = 973 (the rule of r28: c_o 1039 from
    # its pins at 77 + 2j and checkpoints at 8 + 256i). The refused RDBOOT's byte 0 (first + 66) in c_o + 4.
    hif = lambda nm: {"op": "read", "ra": 0x40, "n": 1, "save": nm, "label": "HIF_ERR"}  # noqa: E731

    def rdb(a, n, nm, ack):
        s_ = {"op": "frame", "kind": "rdboot", "args": [a, n], "label": f"RDBOOT 0x{a:04X} {n}", "mark": nm}
        if not ack:
            s_["check_ack"] = False
        return s_
    XA, CO = 6000, 973
    st = S.prologue(0x010D) + [
        hif("hif_a"), rdb(0, 4, "rd_s0", False), hif("hif_b"), tog(10), {"op": "idle", "cycles": 50},
        {"op": "frame", "kind": "recclose", "label": "RECCLOSE STREAM", "mark": "recclose_stream"},
        {"op": "poll", "ra": 0x42, "mask": 0x0F, "value": 0x0A, "max": 100, "gap": 64, "save": "rec_stat_stream",
         "label": "REC_STAT until STATE 2 and CHAIN_EMPTY"},
        hif("hif_c"), rdb(0, 4, "rd_s2", False), hif("hif_d"),
        {"op": "mark_cycle", "name": f"at:{XA}"}, {"op": "mark_cycle", "name": "bg:t"}, arm(), hif("hif_e"),
        {"op": "mark_cycle", "name": f"at:{XA + AP_ARM + CO + 4 - 66}"}, rdb(0, 4, "rd_s3", False), hif("hif_f"),
        OVF_POLL, {"op": "read", "ra": 0x43, "n": 1, "save": "wcnt_p"}, rdb(500, 20, "rd_beyond", True),
        rdb(0xFFF0, 20, "rd_fff0", True), {"op": "rdboot"}, {"op": "idle", "cycles": 20}]
    out.append(bmk("r27-rdboot", 27, st, boot_ends=("OVERFLOW",), variant=True, max_cycles=100000,
                   gchecks=("G1", "G6", "G9", "G10a", "G10b", "G10c"),
                   bg={"t": [[70 + 2 * i, "ui", 0, (i + 1) % 2] for i in range(600)]},
                   intents=[{"what": "refused RDBOOT byte 0 in c_o + 4 (facts' RDBOOT AP is its 3-byte header's "
                                     "end, byte 0 + 128)", "kind": "gap", "from": "co", "to": "ap:rd_s3",
                             "n": 4 + 128}]))
    # row 28: SRAM-full BOOT overflow (1 pin word per 2 cycles), READs of 0x42/0x43 in state 3, read back, re-ARM,
    # READs again, a short second BOOT tape
    st = pre(0x010D) + [arm("arm1"), tog(1000, 2), OVF_POLL, {"op": "read", "ra": 0x42, "n": 1, "save": "stat_a"},
                        {"op": "read", "ra": 0x43, "n": 1, "save": "wcnt_a"}, {"op": "rdboot"}, arm(),
                        {"op": "read", "ra": 0x42, "n": 1, "save": "stat_b"},
                        {"op": "read", "ra": 0x43, "n": 1, "save": "wcnt_b"}, tog(10),
                        {"op": "idle", "cycles": 50}] + bclose()
    out.append(bmk("r28-rearm", 28, st, boot_ends=("OVERFLOW", "RECCLOSE"), variant=True, max_cycles=120000))
    # row 29: P_BOOT 15, CNT(b) = 2^15 - 4: the first checkpoint in b + 32772 (window k 4), idle 33,000
    st = pre(0x0F0D) + [{"op": "mark_cycle", "name": f"at:{32768 - 4 - AP_ARM}"}, arm(),
                        {"op": "idle", "cycles": 33000}] + bclose()
    out.append(bmk("r29-longcp", 29, st, cfg0=0x0F0D, max_cycles=90000,
                   gchecks=("G1", "G3", "G6", "G9", "G10a", "G10b"),
                   intents=[{"what": "CNT(b) = 2^15 - 4", "kind": "residue", "at": "ap:arm", "mod": 32768,
                             "r": 32764}]))
    # row 30: idle BOOT at P_BOOT 8 until the SRAM is full (checkpoints only: 9 + 3k <= 505 gives 165, the 166th
    # refused near b + 42,500), then read back (W9-103 Q6: LONG-005 only at P_BOOT 8, on Icarus, a recorded deviation)
    st = pre(0x010D) + [arm(), {"op": "idle", "cycles": 46000}, OVF_POLL, {"op": "rdboot"},
                        {"op": "idle", "cycles": 20}]
    out.append(bmk("r30-idleboot", 30, st, boot_ends=("OVERFLOW",), variant=True, max_cycles=130000,
                   gchecks=("G1", "G3", "G6", "G10a", "G10b")))
    # row 31: 2-bit pin changes in M(b + 1) and M(b + 2) (2-word pin records; applied in b - 1 and b) after the 9
    # origin words: FF-queue peak 11 (tape §9.2 (CL), §16 item 14). ui_in[4] (LISTEN) is not used. The first host
    # action after b is the RECCLOSE, far after b + 12. A bg schedule's dt 0 is the cycle before the ARM frame's first
    # (run w9s12-t3a-20261218001013: dt 65/66 applied in b - 2/b - 1), so dt = 66/67 applies in b - 1 and b.
    st = pre(0x010D) + [{"op": "mark_cycle", "name": "at:6000"}, {"op": "mark_cycle", "name": "bg:b"}, arm(),
                        {"op": "idle", "cycles": 200}, tog(10), {"op": "idle", "cycles": 50}] + bclose()
    out.append(bmk("r31-ffq-b", 31, st, max_cycles=30000, cl=True,
                   gchecks=("G1", "G6", "G7", "G9", "G10a", "G10b"),
                   bg={"b": [[AP_ARM, "ui", 1, 1], [AP_ARM, "ui", 2, 1], [AP_ARM + 1, "ui", 3, 1],
                             [AP_ARM + 1, "uio", 0, 1]]},
                   intents=[{"what": "b is the ARM AP", "kind": "gap", "from": "b0", "to": "ap:arm", "n": 0}]))
    return out


def set_c1():
    """MISR rows (main 2026-12-18, an addendum to CUTC's rows 1-31; reach rows 32-34 by 丁, 46c749075): a core drives
    the pads, so Q changes every cycle and the MISRs of the OVERFLOW, truncated and BOOT tapes are not 0."""
    out = []
    P = S.prologue
    # row 32: row 17 with core0 running: the forced checkpoint at c_o carries m(c_o) of a changing Q
    st = P(0x010D) + core_load() + [core_start(), tog(2000, 2),
                                    {"op": "poll", "ra": 0x42, "mask": 0x0F, "value": 0x0E, "max": 400, "gap": 64,
                                     "save": "rec_stat_end", "label": "REC_STAT until STATE 2, OVF, CHAIN_EMPTY"},
                                    {"op": "idle", "cycles": 20}]
    out.append(mk("r32-ovf-core", 32, st, end="OVERFLOW", max_cycles=40000))
    # row 33: row 22 with core0 running; the first tape passes CNT 4096 (a scheduled checkpoint) before the backlog
    # and the reset; the second tape runs the core again
    st = P(0x010D) + core_load() + [core_start(), {"op": "mark_cycle", "name": "at:4300"}, tog(300, 4),
                                    {"op": "idle", "cycles": 200}] + \
        P(0x010D) + core_load() + [core_start("start2"), tog(10), {"op": "idle", "cycles": 50}] + close()
    out.append(mk("r33-trunc-core", 33, st, end="TRUNCATED", max_cycles=30000))
    # row 34: row 24 with core0 loaded in the STREAM part and started after the ARM (ARM is refused while a core
    # runs, isa A.6.11). The STREAM tape's m(e) is made non-zero without a core (reach row 34, REC-019 "MISR
    # restarted"; main's choice (a)): uio[0]'s select = ATTN (code 13; uio_oe = NOT LISTEN = 1, isa §9.6) while the
    # STREAM tape records, no START before the ARM, the select back to 0 (const 0) after CHAIN_EMPTY and before the
    # ARM, so the BOOT tape's non-zero MISR comes from the core.
    st = pre(0x010D, core_load() + [{"op": "frame", "kind": "wcfg", "args": [3, 0x03, [13]],
                                     "label": "OSEL uio[0] = ATTN", "mark": "attn_on"}]) + [
        {"op": "frame", "kind": "wcfg", "args": [3, 0x03, [0]], "label": "OSEL uio[0] = const 0", "mark": "attn_off"},
        {"op": "read", "ra": 0x44, "n": 1, "save": "rec_cfg0_at_arm"}, arm(), core_start(), tog(20),
        {"op": "idle", "cycles": 50}] + bclose()
    out.append(bmk("r34-boot-core", 34, st, max_cycles=30000))
    return out


# row 21 program: PUSH ISR twice (0xC680: misc op 0x06, d = 1, r = 00; isa §4.11) puts 2 words in core0's RX FIFO,
# then PARK (0x6500, isa §4 alias WAIT !ALWAYS, :2737). One WPROG frame per word: (CL) (i) allows <= 2 host actions in
# any 64 cycles, and a 3-word WPROG issues 3 OPs 16 cycles apart.
PUSH2 = [0xC680, 0xC680, 0x6500]


def set_d1():
    """CUTC row 21 (REC-012): FF-queue peak 11 in STREAM under (CL), after tape §9.2's first example (W 4, k_trace 0:
    a back-to-back serializer reads every 4 cycles). The XFER (TX core0 1 word, RX core0 2 words) issues RX 0 in
    first + 134, TX 0 in first + 258 = c (CNT 8192, a checkpoint cycle) and RX 1 in first + 262 = c + 4
    (hostframes.expected_ops). A bg schedule's dt 0 is the cycle before the XFER frame's first, so dt x changes M in
    first + x + 1: 2-bit changes (LONG_PIN) in M(c - 1), M(c), M(c + 7), M(c + 8). The SRAM backlog that keeps the
    serializer back-to-back comes from 100 single-bit changes; the read phase follows the backlog's start. Tuning run
    w9s12-r21tune-20261218001349 (commit 23ff1d0f7, variants d0-d3 shifting the toggles by d): d1 reached q 11 in
    c + 9 (reads in c, c + 4, c + 8, LONG_PIN + HOST_OP + CHECKPOINT in c), d0, d2, d3 reached 10; all four broke
    (CL) (iii) with 5 pin words in 8 cycles at the first toggle, a 2-word LONG_PIN after the long gap followed by 3
    single words. This spec is d1 with that first change 4 cycles earlier (the read phase keeps its value mod 4)."""
    c0 = cfg0_of(1, 4, 0, 12, 8)
    X = 8192 - 258                                   # XFER first = R + X: TX 0 OP in R + 8192 (CNT 8192, P_STREAM 12)
    load = [{"op": "frame", "kind": "wprog", "args": [0, j, [w]], "label": f"load core0 pc {j}"}
            for j, w in enumerate(PUSH2)] + [core_start()]
    ev = [[258 - 212 - 1 + 2 * i - (4 if i == 0 else 0), "ui", 0, (i + 1) % 2] for i in range(100)]
    for dt, lv in ((256, 1), (257, 0), (264, 1), (265, 0)):
        ev += [[dt, "ui", 1, lv], [dt, "ui", 2, lv]]
    st = S.prologue(c0) + load + [{"op": "mark_cycle", "name": f"at:{X}"}, {"op": "mark_cycle", "name": "bg:p"},
                                  {"op": "frame", "kind": "xfer", "args": [0, 0, 2, 1, [0x5A5A]],
                                   "label": "XFER TX core0 1, RX core0 2", "mark": "xfer"},
                                  {"op": "idle", "cycles": 400}] + close()
    return [mk("r21-ffq", 21, st, cfg0=c0, W=4, k=0, max_cycles=20000, cl=True, gchecks=("G1", "G6", "G7"),
               bg={"p": ev})]


def main(argv):
    if not argv:
        print(__doc__.strip())
        return 2
    od, sel = argv[0], argv[1:]
    allspecs = set_a1() + set_a2() + set_b1() + set_c1() + set_d1()
    if sel:
        pick = [s for s in allspecs if s["name"] in sel or str(s["row"]) in sel]
        miss = [x for x in sel if not any(s["name"] == x or str(s["row"]) == x for s in allspecs)]
        if miss:
            print(f"cutc_specs: unknown {miss}", file=sys.stderr)
            return 2
    else:
        pick = allspecs
    os.makedirs(od, exist_ok=True)
    with open(os.path.join(od, "registry-lines.txt"), "w") as rf:
        for s in pick:
            with open(os.path.join(od, s["name"] + ".json"), "w") as f:
                json.dump(s, f, indent=1)
            rf.write(f"{s['name']} {provenance.sha256_json(s)} w9-s12:cut-c\n")
    print(f"cutc_specs: {len(pick)} specs written to {od}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

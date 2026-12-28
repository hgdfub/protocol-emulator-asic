#!/usr/bin/env python3
"""W11-DITTO-D1: the expectation of the "time travel" demonstration, written BEFORE the replay query tool exists.

Every value below comes from sources that are not the replay tool:
  probe   the RTL probe log of the recorded Verilog run (probe.txt.gz of the row; test/rec/tb_rec.v writes it from
          the chip's own registers: p0 = core0_pc, m = chip_m, K lines = chip_cycle),
  result  result.json of the row (pops: the words the host read back in the recorded run),
  tape    the tape decoded by the independent Python decoder test/rec/tapedec.py (pin records, host operations),
  a5b     docs/plans/w7-a5b/README.md: 1.3 (the tick x_k, WAIT TICK retiring in x_k + 1, the next instruction in
          x_k + 2; checked there on 18/18 frames of both runs) and 0/1.1 (the engine's parity sample of frames 14 and
          15 reads data bit 8, PE = 1 in exactly those two frames),
  listing docs/specs/isa.md 10.6.6 (the reference receive firmware: address -> instruction).
Tape cycle = sim cycle - R; R is the sim cycle whose chip_cycle is 0 (checked on every K line of the probe log).

usage (repo root): tools/hostguard/hostguard.sh python3 -I docs/plans/w11/ditto/d1/mk_expect.py [--check FILE]
  without --check: prints the expectation (the committed file is docs/plans/w11/ditto/d1/EXPECT.txt)
  --check FILE:    exit 0 iff FILE equals what this script prints now
Line format: "E <kind> <tape> <key> <value>  # source"; tapes: TA (R3 recording of 2026-12-15), T0 (the same pads
through the specified synchronizer); kinds:
  origin  TAPE R N            R (sim cycle of tape cycle 0)
  word    TAPE k HEX          the k-th word the host read (k from 0)
  push    TAPE k CYCLE        tape cycle of the k-th PUSH ISR (core0_pc = 0x10)
  pc      TAPE CYCLE HEX      core0_pc in that tape cycle (windows around words 14 and 15)
  rx      TAPE CYCLE BIT      bit 3 of M (the receive input as the chip resolved it) in that tape cycle
  tick    TAPE CYCLE 1        the bit engine's tick: 2 cycles before every instruction that follows a WAIT TICK
  walk    TAPE k NAME VALUE   the walk-back of word k: push_cycle, flag_insn_cycle (INBC !CRCOK at 0x0D), parity_inb_cycle
                              (INB vp1 at 0x08 of the parity bit), engine_sample_cycle (= parity_inb_cycle - 2),
                              rx_at_engine_sample, rx_at_parity_inb, rx_rise_cycle (pin record of the edge into the
                              parity bit), crc_ok_after_sample (the engine's verdict register in the cycle after
                              its sample), pe (bit 0 of the word)
  cmp     T0 TA NAME VALUE    the comparison of the two tapes
  line    ADDR WORD TEXT      address -> instruction word and text of the listing (blanks written as _)
"""
import gzip
import json
import re
import sys

sys.dont_write_bytecode = True     # no cache under the tree a tool is started from (after B9, ruling Q4)

sys.path.insert(0, "test/rec")
import tapedec  # noqa: E402

ROW = "W-04.r19.9O2.3M.p25"
DIRS = {"TA": "docs/plans/w7-a5/r3/set", "T0": "docs/plans/w7-a3/set"}
WAIT_TICK_NEXT = {0x02: 0x03, 0x07: 0x08, 0x0E: 0x0F}   # address of a WAIT TICK -> the instruction after it
FLAGGED = (14, 15)


def load_probe(path):
    ch, ks, end = {}, [], None
    with gzip.open(path, "rt") as f:
        for line in f:
            if line.startswith("#"):
                continue
            t = line.split()
            if t[0] == "K":
                ks.append((int(t[1]), t[2]))
            elif t[0] == "end":
                end = int(t[1])
            else:
                n = int(t[0])
                for kv in t[1:]:
                    k, v = kv.split("=")
                    ch.setdefault(k, []).append((n, v))
    return ch, ks, end


def per_cycle(changes, end):
    """change-only (n, hex) -> list of int per sim cycle (None while x)"""
    out, cur, j = [], None, 0
    for n in range(end):
        while j < len(changes) and changes[j][0] == n:
            v = changes[j][1]
            cur = None if "x" in v.lower() else int(v, 16)
            j += 1
        out.append(cur)
    return out


def listing():
    lines = open("docs/specs/isa.md", encoding="utf-8").read().split("\n")
    i = next(k for k, s in enumerate(lines) if s.startswith("#### 10.6.6 "))
    out = {}
    for s in lines[i:i + 80]:
        m = re.match(r"^([0-9A-F]{2})  ([0-9A-F]{4})\s+(?:[a-z]+:)?\s*([^;]*?)\s*(?:;.*)?$", s)
        if m:
            out[int(m.group(1), 16)] = (m.group(2), " ".join(m.group(3).split()))
    return out


def main():
    out = []
    E = lambda *a, src: out.append("E " + " ".join(str(x) for x in a) + "  # " + src)  # noqa: E731
    lst = listing()
    assert len(lst) == 31 and lst[0x08][1] == "INB vp1" and lst[0x10][1] == "PUSH ISR", lst
    tapes, info = {}, {}
    for name, d in DIRS.items():
        ch, ks, end = load_probe(f"{d}/{ROW}/probe.txt.gz")
        rs = [int(v, 16) - n for n, v in ks if "x" not in v.lower()]
        assert rs and len(set(rs)) == 1, "chip_cycle - sim cycle is not constant"
        R = -rs[0]
        E("origin", name, "R", R, src="probe K lines (chip_cycle = sim cycle - R on every K line)")
        pc = per_cycle(ch["p0"], end)
        m = per_cycle(ch["m"], end)
        res = json.load(open(f"{d}/{ROW}/result.json"))
        assert res["origin_tb_cyc"] == R
        words = [int(l, 16) for l in open(f"{d}/{ROW}/tape.words").read().split()]
        (t,) = tapedec.decode(words)
        tapes[name] = t
        for c in range(max(0, t.e - 2000), t.e):       # the probe's chip_m is the tape's M (spot check, last 2000 cycles)
            assert m[c + R] == tapedec.m_at(t, c)
        for k, w in enumerate(res["pops"]):
            E("word", name, k, "0x%04X" % w, src="result.json pops")
        pushes = [n - R for n in range(R, end) if pc[n] == 0x10]
        assert len(pushes) == len(res["pops"]) == 18
        for k, c in enumerate(pushes):
            E("push", name, k, c, src="probe p0 = 10 (PUSH ISR at 0x10)")
        ticks = [n - R - 2 for n in range(R + 1, end)
                 if pc[n - 1] in WAIT_TICK_NEXT and pc[n] == WAIT_TICK_NEXT[pc[n - 1]]]
        assert len(ticks) == 18 * 12, len(ticks)
        for c in ticks:
            E("tick", name, c, 1, src="probe p0 (instruction after a WAIT TICK) - 2 cycles, a5b 1.3")
        info[name] = (R, pc, m, pushes, res["pops"])
        for k in FLAGGED:
            for c in range(pushes[k] - 33, pushes[k] + 5):
                E("pc", name, c, "0x%02X" % pc[c + R], src="probe p0")
                E("rx", name, c, (m[c + R] >> 3) & 1, src="probe m bit 3")
    for name in DIRS:
        R, pc, m, pushes, pops = info[name]
        t = tapes[name]
        for k in FLAGGED:
            P = pushes[k]
            inbc = max(c for c in range(P) if pc[c + R] == 0x0D)
            inb = max(c for c in range(P) if pc[c + R] == 0x08)
            assert pc[inb - 1 + R] == 0x07 and P - 40 < inb < inbc < P
            smp = inb - 2
            rise = max(c for c, _ in t.pins if c <= inb)            # the last pin record at or before the parity INB
            prev = max(c for c, _ in t.pins if c < rise)
            assert (tapedec.m_at(t, rise) >> 3) & 1 == 1 and (tapedec.m_at(t, prev) >> 3) & 1 == 0
            pe = pops[k] & 1
            E("walk", name, k, "push_cycle", P, src="probe p0 = 10")
            E("walk", name, k, "flag_insn_cycle", inbc, src="probe p0 = 0d (INBC !CRCOK), the last before the push")
            E("walk", name, k, "parity_inb_cycle", inb, src="probe p0 = 08 (INB vp1), the last before the push")
            E("walk", name, k, "engine_sample_cycle", smp, src="a5b 1.3: the tick is 2 cycles before the INB")
            E("walk", name, k, "rx_at_engine_sample", (m[smp + R] >> 3) & 1, src="probe m bit 3 in that cycle")
            E("walk", name, k, "rx_at_parity_inb", (m[inb + R] >> 3) & 1, src="probe m bit 3 in that cycle")
            E("walk", name, k, "rx_rise_cycle", rise, src="tape (tapedec.py): pin record of the edge into the parity bit")
            E("walk", name, k, "crc_ok_after_sample", 1 - pe, src="a5b 0: PE = not CRCOK of the parity tick; result.json pops")
            E("walk", name, k, "pe", pe, src="result.json pops bit 0")
    t0, ta = tapes["T0"], tapes["TA"]
    assert [m for _, m in t0.pins] == [m for _, m in ta.pins]
    sh = [ca - c0 for (c0, _), (ca, _) in zip(t0.pins, ta.pins)]
    E("cmp", "T0", "TA", "pin_records", "%d/%d" % (len(t0.pins), len(ta.pins)), src="tape (tapedec.py)")
    E("cmp", "T0", "TA", "same_value_sequence", 1, src="tape (tapedec.py)")
    E("cmp", "T0", "TA", "one_cycle_later_in_TA", sum(1 for x in sh if x == 1), src="tape (tapedec.py)")
    E("cmp", "T0", "TA", "same_cycle", sum(1 for x in sh if x == 0), src="tape (tapedec.py)")
    E("cmp", "T0", "TA", "host_ops_equal", int(t0.ops == ta.ops), src="tape (tapedec.py)")
    E("cmp", "T0", "TA", "host_ops", len(ta.ops), src="tape (tapedec.py)")
    diff = [k for k, (a, b) in enumerate(zip(info["T0"][4], info["TA"][4])) if a != b]
    E("cmp", "T0", "TA", "words_differ", ",".join(str(k) for k in diff), src="result.json pops of both rows")
    for a in sorted(lst):
        E("line", "0x%02X" % a, lst[a][0], lst[a][1].replace(" ", "_"), src="isa.md 10.6.6 listing")
    text = "\n".join(
        ["# W11-DITTO-D1 expectation, written by docs/plans/w11/ditto/d1/mk_expect.py before the replay query tool",
         "# existed; sources: the RTL probe log and result.json of the two recorded runs, the tapes through the",
         "# independent Python decoder, docs/plans/w7-a5b/README.md and the listing of isa.md 10.6.6. Not from a replay."]
        + out) + "\n"
    if len(sys.argv) == 3 and sys.argv[1] == "--check":
        same = open(sys.argv[2]).read() == text
        print("EXPECT CHECK %s %s (%d lines)" % ("same" if same else "DIFFERENT", sys.argv[2], len(out)))
        sys.exit(0 if same else 1)
    sys.stdout.write(text)


main()

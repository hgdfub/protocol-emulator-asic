#!/usr/bin/env python3
"""Offline tests of the W6-C5 record bench (test/rec): host frames, capture readers, the deframer, the tape decoder,
the provenance check and the cross-check helpers, on synthetic inputs (tests/synth.py). One PASS/FAIL line per test,
then "RECOFFLINE SUMMARY pass=N fail=M"; exit 1 on any failure.
  REC_IMPL=DIR   import the modules from DIR (default test/rec); tests/stubs gives the red run.
Every loop here is bounded by its input size. Run locally only through tools/hostguard/hostguard.sh."""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
REC = os.path.dirname(HERE)
IMPL = os.environ.get("REC_IMPL", REC)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.abspath(IMPL))
import synth  # noqa: E402
import capture  # noqa: E402
import deframe  # noqa: E402
import hostframes as hf  # noqa: E402
import provenance  # noqa: E402
import tapedec  # noqa: E402
import xcheck  # noqa: E402

enc = synth.enc
RESULTS = []


def test(fn):
    RESULTS.append(fn)
    return fn


def eq(got, want, what=""):
    if got != want:
        raise AssertionError(f"{what}: got {got!r}, expected {want!r}")


def ok(cond, what):
    if not cond:
        raise AssertionError(what)


def raises(exc, fn, what):
    try:
        fn()
    except exc as e:
        return e
    raise AssertionError(f"{what}: no {exc.__name__} raised")


# ----------------------------------------------------------------------------------------------- host frames (isa A.5)

@test
def hf_bytes():
    eq(hf.reccfg(0x0F0D, 0).mosi, [0x05, 0x0F, 0x0D, 0x00, 0x00], "RECCFG")
    eq(hf.reccfg(0x0F0D, 0).ack, 0xFA, "RECCFG ACK")
    eq(hf.wprog(0, 0, [0x4900, 0xCA11]).mosi, [0x10, 0x00, 0x49, 0x00, 0xCA, 0x11], "WPROG")
    eq(hf.wprog(2, 5, [1]).ack, 0xED, "WPROG core 2 ACK")
    eq(hf.wcfg(3, 0, [0x460F, 0x0272]).mosi, [0x23, 0x00, 0x46, 0x0F, 0x02, 0x72], "WCFG")
    eq(hf.ctrl(0, 1).mosi, [0x30, 0x01], "CTRL START core0")
    eq(hf.ctrl(0, 1).ack, 0xCF, "CTRL ACK")
    eq(hf.wreg(0, 1, 0x1000).mosi, [0x50, 0x01, 0x10, 0x00], "WREG")
    eq(hf.xfer(3, 0, 3, 0, []).mosi[:2], [0xB0, 0x30], "XFER tt 3 rr 0")
    eq(len(hf.xfer(3, 0, 3, 0, []).mosi), 2 + 6, "XFER clocks max(n_rx, n_tx) words")
    eq(hf.arm().mosi, [0x06, 0x00], "ARM")
    eq(hf.recclose().ack, 0xF7, "RECCLOSE ACK")
    eq(hf.read(0x42, 1).mosi, [0x02, 0x42, 0x00, 0x00, 0x00], "READ 1 word")
    eq(hf.rdboot(0, 3).mosi, [0x03, 0x00, 0x00, 0x00] + [0] * 6, "RDBOOT 3 words")
    eq(hf.mark(0xBEEF).mosi, [0x07, 0xBE, 0xEF], "MARK")
    eq(hf.hifclr(0x9F).mosi, [0x04, 0x9F], "HIFCLR")


@test
def hf_schedule():
    rises, cs_up, n = hf.schedule(16)
    eq(rises[:3], [8, 16, 24], "rises at 8 + 8r")
    eq(cs_up, rises[-1] + 5, "CS_n up 5 cycles after the last rise")
    eq(n, cs_up + 8, "t_CSW 8")


@test
def hf_expected_ops():
    f = hf.wprog(1, 0x10, [0xC600, 0x4510])
    miso = [0x80, 0xEE, 0x5A, 0x5A, 0x5A, 0x5A]
    ops = hf.expected_ops(f, miso)
    rises, _, _ = hf.schedule(8 * len(f.mosi))
    eq([o[1] for o in ops], [(0, 0x110, 0xC600), (0, 0x111, 0x4510)], "WPROG OPs")
    # isa A.6.3: MOSI 1n PC WH WL ...: the header is 2 bytes (bits 0-15), word j's last bit is frame bit 31 + 16j
    eq([o[0] for o in ops], [rises[31] + 2, rises[47] + 2], "WPROG OP cycles: 2 after the last rise of the word")
    eq(hf.expected_ops(f, [0x80, 0x00, 0, 0, 0, 0]), [], "refused WPROG: no OP")
    c = hf.ctrl(0, 1)
    eq([o[1] for o in hf.expected_ops(c, [0x80, 0xCF])], [(2, 0x001, 0)], "CTRL OP")
    r = hf.reccfg(0x0F0D, 0)
    eq(hf.expected_ops(r, [0x80, 0xFA, 0x5A, 0x5A, 0x5A]), [], "RECCFG issues no OP")


@test
def hf_xfer_ops():
    f = hf.xfer(0, 1, 2, 2, [0x1111, 0x2222])        # tt core0 push, rr core1 pop
    rises, _, _ = hf.schedule(8 * len(f.mosi))
    miso = [0x80, 0x18] + [0] * (len(f.mosi) - 2)   # CNT: rx_avail 1, tx_free 8 -> eff_rx 1, eff_tx 2
    ops = hf.expected_ops(f, miso)
    want = [(rises[15] + 2 + 4, (4, 0x100, 0)), (rises[31] + 2, (3, 0x000, 0x1111)), (rises[47] + 2, (3, 0x000, 0x2222))]
    eq(ops, want, "XFER: pop of word 0 at launch + 4, pushes at each word's last bit")


# ----------------------------------------------------------------------------------------------- capture readers

@test
def cap_roundtrip():
    d = tempfile.mkdtemp()
    try:
        n = 50
        cols = {"ui": [0x40] * n, "uio": [0] * n, "uo": [(c // 7) & 0x7F for c in range(n)], "uioo": [0] * n,
                "uioe": [0] * n, "rstn": [0] * 3 + [1] * (n - 3)}
        p = os.path.join(d, "pins.txt")
        capture.write_pins(p, cols)
        lines = [x for x in open(p).read().splitlines() if x and not x.startswith("#")]
        ok(len(lines) < n, "the pin log is change-only")
        got = capture.read_pins(p)
        eq(got.n, n, "cycles")
        for k in cols:
            eq(getattr(got, k), cols[k], k)
    finally:
        shutil.rmtree(d)


@test
def cap_spi_frames():
    f = hf.reccfg(0x0F0D, 0x0000)
    miso_bytes = [0x80, 0xFA, 0x5A, 0x5A, 0x5A]
    ui1, mi1 = synth.spi_pins(f.mosi, miso_bytes)
    g = hf.read(0x43, 1)
    ui2, mi2 = synth.spi_pins(g.mosi, [0x88, 0xFD, 0x5A, 0x01, 0x23])
    idle = 20
    ui = [0x40] * idle + ui1 + [0x40] * idle + ui2 + [0x40] * idle
    uo = [0] * idle + [b << 7 for b in mi1] + [0] * idle + [b << 7 for b in mi2] + [0] * idle
    fr = capture.spi_frames(ui, uo)
    eq(len(fr), 2, "two frames")
    eq(fr[0]["mosi"], f.mosi, "frame 0 MOSI")
    eq(fr[0]["miso"], miso_bytes, "frame 0 MISO")
    eq(fr[1]["miso"], [0x88, 0xFD, 0x5A, 0x01, 0x23], "frame 1 MISO")
    eq(fr[0]["first"], idle, "frame 0 first cycle (CS_n low)")


# ----------------------------------------------------------------------------------------------- tape decoder (tape §5)

def trace_rows(n, pins, ops, qseed=1):
    """Row(v, m, op, q) for cycles 0..n-1; pins: {cycle: M}; ops {cycle: (t, a, d)}."""
    rows, m = [], 0
    x = qseed
    for c in range(n):
        if c in pins:
            m = pins[c]
        x = (x * 1103515245 + 12345) & 0x7FFFFFFFFFFF
        rows.append(enc.Row(m, m, ops.get(c), x))
    return rows


def stream_case(n=9000, extra_pairs=(), marks=()):
    pins = {0: 0, 300: 0x8, 302: 0x9, 2700: 0x1FFF, 2800: 0x1FFE, 5000: 0x0060, 5003: 0x0000, 6000: 0x0001}
    ops = {500: (1, 0x305, 0), 504: (0, 0x010, 0x4900), 4096: (6, 0x001, 0x1000), 8192: (2, 0x001, 0)}
    rows = trace_rows(n, pins, ops)
    r = enc.encode(rows, 0x1234ABCD, pairs=extra_pairs, marks=marks)
    return rows, r.words


@test
def dec_stream():
    rows, words = stream_case()
    tapes = tapedec.decode(words)
    eq(len(tapes), 1, "one tape")
    t = tapes[0]
    eq(t.kind, "STREAM", "kind")
    eq(t.design_id, 0x1234ABCD, "design ID")
    eq(t.e, len(rows), "e")
    eq(t.reason, 0, "reason RECCLOSE")
    for c in range(len(rows)):
        if tapedec.m_at(t, c) != rows[c].m:
            raise AssertionError(f"M({c}) = {tapedec.m_at(t, c):#x}, expected {rows[c].m:#x}")
    eq([(c, op) for c, op in t.ops], [(c, rows[c].op) for c in range(len(rows)) if rows[c].op], "OPs")
    eq([cp[0] for cp in t.cps], [4096, 8192], "scheduled checkpoint cycles")
    m = 0
    for c in range(len(rows)):
        m = enc.misr_step(m, rows[c].q)
        if c in (4096, 8192):
            eq([cp[4] for cp in t.cps if cp[0] == c], [m], f"checkpoint MISR at {c}")
    eq(t.forced, m, "forced checkpoint MISR (through e - 1)")


@test
def dec_stream_mark_pair():
    rows, words = stream_case(extra_pairs=[(1000, (5, 6))], marks=[(1200, 0xBEEF)])
    t = tapedec.decode(words)[0]
    eq(t.marks, [(1200, 0xBEEF)], "MARK")
    eq(t.pairs, [(1000, 0x256)], "PAIR setting payload")
    for c in (5000, 5003):
        eq(tapedec.m_at(t, c), rows[c].m, f"M({c}) through code 13")


@test
def dec_boot():
    cnt0 = 0x0001_00F0                 # CNT(b); P_BOOT 8: CNT = 0 mod 256 at b + 16, b + 272, ...
    recs = {7: [("pin", 0x10)], 20: [("op", (0, 0x000, 0x6500))], 300: [("pin", 0x11), ("op", (2, 0x001, 0))]}
    w = synth.boot_tape(cnt0, (0x3, 0x7, 0xF), recs, 8, 600)
    t = tapedec.decode(w, p_boot=8)[0]
    eq(t.kind, "BOOT", "kind")
    eq(t.cnt0, cnt0, "CNT(b)")
    eq(t.hist, (0x3, 0x7), "M(b-2), M(b-1)")
    eq(tapedec.m_at(t, 0), 0xF, "M(b)")
    eq(tapedec.m_at(t, 299), 0x10, "M(299)")
    eq(tapedec.m_at(t, 300), 0x11, "M(300)")
    eq(t.ops, [(20, (0, 0x000, 0x6500)), (300, (2, 0x001, 0))], "OPs")
    eq([c[0] for c in t.cps], [16, 272, 528], "scheduled checkpoints (window b..b+4 not reached)")
    eq(t.e, 600, "e")
    w2 = synth.boot_tape(0x0000_FFFE, (0, 0, 0), {}, 8, 300)   # CNT = 0 mod 256 at b + 2: in the window, skipped
    t2 = tapedec.decode(w2, p_boot=8)[0]
    eq([c[0] for c in t2.cps], [258], "the checkpoint in b..b+4 is skipped (tape §6.1)")


def bad_index(words, p_boot=None):
    e = raises(tapedec.TapeError, lambda: tapedec.decode(words, p_boot=p_boot), "non-canonical")
    return e.index


@test
def dec_illegal():
    _, w = stream_case(n=5000)
    # layout of stream_case(5000), from enc.encode's record rules: [0-2] RESET, [3-4] LONG_PIN M(R), [5] SHORT_PIN
    # pin 3 @300, [6] SHORT_PIN pin 0 @302, [7-9] HOST_OP @500, [10-12] HOST_OP @504, [13-14] LONG_PIN @2700,
    # [15] SHORT_PIN @2800, [16-18] HOST_OP @4096, [19-21] CHECKPOINT @4096, then forced CHECKPOINT + TAPE_END
    eq((w[5], w[6]), (0x1800 | 300, 0x0002), "fixture: the two SHORT_PINs")
    eq((w[7], w[10], w[13] >> 13, w[16] >> 13, w[19] >> 12), (0xA705, 0xA010, 0b100, 0b101, 0xC), "fixture layout")
    eq((len(w), w[-5], w[-2] & 0xFFFC), (27, 0xD000, 0xF000), "fixture: closing words")
    eq(bad_index(w[:5] + [0x0000] + w[5:]), 5, "0x0000 is illegal (C2)")
    eq(bad_index(w[:5] + [0xFFFF] + w[5:]), 5, "0xFFFF is illegal (C2)")
    eq(bad_index(w[:5] + [0x6801] + w[5:]), 5, "SHORT_PIN code 13 while no pair is configured (C2)")
    eq(bad_index(w[:5] + [0x8008, 300] + w[6:]), 5, "LONG_PIN where SHORT_PIN applies (C3)")
    eq(bad_index(w[:6] + [0x8009, 0] + w[7:]), 6, "LONG_PIN with interval 0 outside the origin (C4)")
    eq(bad_index(w[:19] + [w[19] ^ 1] + w[20:]), 19, "checkpoint sequence field (C5)")
    eq(bad_index(w[:19] + [w[19] ^ (1 << 9)] + w[20:]), 19, "checkpoint P_this not the scheduling exponent (C5)")
    eq(bad_index(w[:19] + w[22:]), len(w) - 2 - 3, "a scheduled checkpoint missing: TAPE_END beyond it (C5)")
    eq(bad_index(w[:-5] + w[-2:]), len(w) - 5, "TAPE_END without the forced checkpoint (C6)")
    eq(bad_index(w + [0x2001]), len(w), "a record after TAPE_END (C7)")
    eq(bad_index(w[:12] + [0] + w[13:]), 10, "HOST_OP with interval 0 not directly after a pin record (C4)")
    eq(bad_index(w[:12] + [3] + w[13:]), 10, "host records less than 4 cycles apart (C4)")
    eq(bad_index(w[:7] + [0xF400, 1] + w[7:]), 7, "PAIR that does not change the setting (C9)")
    eq(bad_index(w[:7] + [0xF400 | 0x255 | 0x100, 1] + w[7:]), 7, "pair payload with bit 8 set (C2)")
    eq(bad_index(w[:10] + [0xE800, 0xBEEF, 0] + w[10:]), 10, "MARK with interval 0 directly after a HOST_OP (C4)")


@test
def dec_truncated():
    _, w = stream_case(n=5000)
    t = tapedec.decode(w[:-2])[0]
    ok(t.e is None and t.truncated, "a tape without TAPE_END is truncated")
    t2 = tapedec.decode(w[:-1])[0]
    ok(t2.truncated and t2.partial == 1, "an incomplete last record is counted")


# ----------------------------------------------------------------------------------------------- deframer (tape §10.2)

FR, TP = [0], {0: [1], 1: [2], 2: [3], 3: [4]}
WORDS = [0xE001, 0x1234, 0xABCD, 0x8000, 0x0000, 0x192C, 0xA705, 0x0000, 0x03E8]


@test
def def_back_to_back():
    takes = synth.back_to_back(WORDS, 4, 1, first_take=20, gap_after={3: 13})
    uo = synth.serialize(takes, 4, 1, FR, TP, takes[-1][0] + 40)
    r = deframe.deframe(uo, 4, 1, FR, TP)
    eq(r.errors, [], "errors")
    eq(r.words, WORDS, "words")
    eq(r.cycles, [t + 1 for t, _ in takes], "FRAME cycles")


@test
def def_all_w_k():
    for w in (1, 2, 4):
        for k in range(4):
            takes = synth.back_to_back(WORDS, w, k, first_take=5, gap_after={2: 7, 5: 1})
            uo = synth.serialize(takes, w, k, FR, TP, takes[-1][0] + (16 // w << k) + 10)
            r = deframe.deframe(uo, w, k, FR, {m: p for m, p in TP.items() if m < w})
            eq((r.errors, r.words), ([], WORDS), f"W {w} k {k}")


@test
def def_two_frame_pads():
    takes = synth.back_to_back(WORDS, 4, 0)
    uo = synth.serialize(takes, 4, 0, [0, 6], TP, takes[-1][0] + 20)
    eq(deframe.deframe(uo, 4, 0, [0, 6], TP).words, WORDS, "FRAME on two pads")
    uo[takes[2][0] + 1] &= ~(1 << 6)
    ok(deframe.deframe(uo, 4, 0, [0, 6], TP).errors, "FRAME pads that differ are an error")


def base_uo(w=4, k=1):
    takes = synth.back_to_back(WORDS, w, k, first_take=20, gap_after={4: 9})
    return takes, synth.serialize(takes, w, k, FR, TP, takes[-1][0] + 40)


@test
def def_flip_frame():
    takes, uo = base_uo()
    for i in (0, 4, 8):
        u = list(uo)
        u[takes[i][0] + 1] ^= 1            # FRAME of word i lost in its first cycle
        ok(deframe.deframe(u, 4, 1, FR, TP).errors, f"FRAME bit flipped in word {i}: error")
        u = list(uo)
        u[takes[i][0] + 3] ^= 1            # FRAME = 1 in beat 1
        ok(deframe.deframe(u, 4, 1, FR, TP).errors, f"FRAME in beat 1 of word {i}: error")


@test
def def_flip_trace():
    takes, uo = base_uo()
    for i in (0, 3, 7):
        u = list(uo)
        for c in (takes[i][0] + 3, takes[i][0] + 4):   # beat 1, both cycles: TRACE[2]
            u[c] ^= 1 << 3
        r = deframe.deframe(u, 4, 1, FR, TP)
        diff = [j for j in range(len(WORDS)) if j >= len(r.words) or r.words[j] != WORDS[j]]
        eq(diff, [i], f"one word differs after a TRACE flip in word {i}")
        u = list(uo)
        u[takes[i][0] + 3] ^= 1 << 3       # one cycle only: TRACE changes inside a beat
        ok(deframe.deframe(u, 4, 1, FR, TP).errors, "TRACE changed inside a beat: error")


@test
def def_missing_frame():
    takes, uo = base_uo()
    u = list(uo)
    for c in range(takes[5][0] + 1, takes[5][0] + 9):
        u[c] = 0
    r = deframe.deframe(u, 4, 1, FR, TP)
    eq(r.words, WORDS[:5] + WORDS[6:], "a removed word is missing")


@test
def def_wrong_w_k():
    _, uo = base_uo()
    ok(deframe.deframe(uo, 2, 1, FR, TP).errors, "W 4 capture deframed with W = 2: error")
    ok(deframe.deframe(uo, 4, 2, FR, TP).errors, "k 1 capture deframed with k = 2: error")
    ok(deframe.deframe(uo, 4, 0, FR, TP).errors, "k 1 capture deframed with k = 0: error")


@test
def def_cut_and_high_lines():
    takes, uo = base_uo()
    ok(deframe.deframe(uo[:takes[-1][0] + 5], 4, 1, FR, TP).errors, "a word cut by the end: error")
    takes2 = synth.back_to_back(WORDS, 2, 1)
    uo2 = synth.serialize(takes2, 2, 1, FR, {0: [1], 1: [2]}, takes2[-1][0] + 30)
    uo2[takes2[1][0] + 2] |= 1 << 4
    ok(deframe.deframe(uo2, 2, 1, FR, TP).errors, "a mapped TRACE[3] not 0 at W = 2 (RD-38): error")
    u = list(uo)
    u[takes[4][0] + 12] |= 1 << 2           # TRACE[1] high in the idle gap after word 4
    ok(deframe.deframe(u, 4, 1, FR, TP).errors, "TRACE high outside a word: error")


# ----------------------------------------------------------------------------------------------- provenance
# Round 2 (2026-12-02): the five tests below keep their round-1 assertions; their record is no longer a synthetic one
# (it has no host frames, no READ of the design ID, no spec steps and no manifest, so the round-2 check refuses it
# before any of these assertions: docs/plans/w6-c5r2/raw/local-offline-1-old-prov-tests-on-round2.txt) but a real
# record of verdict run 4 built by tests/test_prov2.py's setup (fixture-stream; fixture-boot for the RDBOOT test).

def prov_setup(d, which="fixture-stream"):
    import test_prov2
    return test_prov2.setup(d, which)


def pcheck(s, **kw):
    import test_prov2
    return test_prov2.check(s, **kw)


@test
def prov_good_and_missing():
    d = tempfile.mkdtemp()
    try:
        s = prov_setup(d)
        r = pcheck(s)
        ok(r[0], f"good record accepted: {r[1]}")
        os.remove(s.prov)
        ok(not pcheck(s)[0], "no record: refused")
    finally:
        shutil.rmtree(d)


@test
def prov_encode_py_tape():
    d = tempfile.mkdtemp()
    try:
        import test_prov2
        s = prov_setup(d)
        s.rec["capture_method"] = "encode.py"
        test_prov2.resign(s)
        r = pcheck(s)
        ok(not r[0] and "capture" in r[1], f"capture method encode.py refused: {r}")
    finally:
        shutil.rmtree(d)


@test
def prov_tape_swapped():
    d = tempfile.mkdtemp()
    try:
        import test_prov2
        s = prov_setup(d)
        w = test_prov2.words(s)
        ix = len(w) - 5                        # forced checkpoint (then TAPE_END, 2 words)
        eq(w[ix], 0xD000, "fixture: forced checkpoint")
        w[ix + 2] ^= 1                         # forced checkpoint MISR bit
        open(s.tape, "w").write("".join(f"{x:04X}\n" for x in w))
        r = pcheck(s)
        ok(not r[0] and "sha256" in r[1], f"other tape, old record: refused on the hash: {r}")
        test_prov2.resign(s)                   # record and manifest updated
        r = pcheck(s)
        ok(not r[0] and "capture" in r[1], f"other tape, hash updated: refused, the capture does not give it: {r}")
    finally:
        shutil.rmtree(d)


@test
def prov_chip_and_bench():
    d = tempfile.mkdtemp()
    try:
        s = prov_setup(d)
        other = os.path.join(d, "chip2.v")
        open(other, "w").write("module protoemu_chip; wire x; endmodule\n")
        r = pcheck(s, chip=other)
        ok(not r[0] and "chip" in r[1], f"chip.v hash differs: refused: {r}")
        open(os.path.join(s.bench, "a.py"), "w").write("x = 2\n")
        r = pcheck(s)
        ok(not r[0] and "bench" in r[1], f"bench version differs: refused: {r}")
    finally:
        shutil.rmtree(d)


@test
def prov_rdboot():
    d = tempfile.mkdtemp()
    try:
        import test_prov2
        s = prov_setup(d, "fixture-boot")
        r = pcheck(s)
        ok(r[0], f"BOOT tape read back from the RDBOOT frame of the pins: {r}")
        w = test_prov2.words(s)
        w[5] ^= 1
        test_prov2.put_words(s, w)
        test_prov2.resign(s)
        ok(not pcheck(s)[0], "a BOOT tape the RDBOOT frame does not give")
    finally:
        shutil.rmtree(d)


# ----------------------------------------------------------------------------------------------- S82 (W7-R2M)

def rdboot_wait_errors(steps):
    """Each 'rdboot' step must follow a REC_STAT (0x42) poll that ends only with STATE = 3 and CHAIN_EMPTY = 1
    (mask and value both cover 0x0B with value bits 0x0B set), with no frame or reset step in between: design v1 §13
    S82 L735, isa A.6.14 L10555-10557 (RDBOOT accepted only with STATE = 3 and CHAIN_EMPTY = 1) and A.13.1 L10948
    ("Wait until REC_STAT.STATE = 3, or issue RECCLOSE; then READ REC_STAT until CHAIN_EMPTY = 1"). The driver and
    content.match_spec expect the RDBOOT ACK at that step, which holds only after such a wait."""
    errs, waited = [], False
    for k, s in enumerate(steps):
        op = s.get("op")
        if op == "poll" and s.get("ra") == 0x42:
            waited = (s.get("mask", 0) & 0x0B) == 0x0B and (s.get("value", 0) & 0x0B) == 0x0B
        elif op in ("frame", "reset", "nop_until_ready"):
            waited = False
        elif op == "rdboot" and not waited:
            errs.append(f"step {k}: rdboot without a REC_STAT wait for STATE 3 and CHAIN_EMPTY 1 since the last frame")
    return errs


@test
def spec_rdboot_after_chain_empty():
    """S82: the bench's BOOT read-back (specs.py and the committed fixture-boot spec) waits for STATE 3 and CHAIN_EMPTY
    1 before RDBOOT, so it never sends RDBOOT in the window STATE 3, CHAIN_EMPTY 0, where the chip refuses it."""
    import specs
    d = tempfile.mkdtemp()
    try:
        hexf, cfgf = os.path.join(d, "w.hex"), os.path.join(d, "u.cfg")
        with open(hexf, "w") as f:
            f.write("0000\n0000\n")
        with open(cfgf, "w") as f:
            f.write("config 0 03 0001\n")
        all_specs = specs.specs(hexf, hexf, cfgf)
    finally:
        shutil.rmtree(d)
    n = 0
    for name in sorted(all_specs):
        errs = rdboot_wait_errors(all_specs[name]["steps"])
        ok(not errs, f"specs.py {name}: {errs}")
        n += sum(1 for s in all_specs[name]["steps"] if s.get("op") == "rdboot")
    ok(n >= 1, "specs.py has no rdboot step")
    with open(os.path.join(HERE, "fixtures", "fixture-boot", "spec.json")) as f:
        fx = json.load(f)
    ok(not rdboot_wait_errors(fx["steps"]), f"fixture-boot: {rdboot_wait_errors(fx['steps'])}")
    # the check is red on the pre-S82 wait (STATE 3 alone), on a CHAIN_EMPTY-only wait and on a missing wait
    for what, change in (("STATE 3 alone", {"mask": 0x03, "value": 0x03}), ("CHAIN_EMPTY alone", {"mask": 0x08, "value": 0x08})):
        bad = [dict(s, **change) if s.get("op") == "poll" and s.get("value") == 0x0B else s for s in fx["steps"]]
        ok(rdboot_wait_errors(bad), f"a wait for {what} passes the check")
    ok(rdboot_wait_errors([s for s in fx["steps"] if not (s.get("op") == "poll" and s.get("value") == 0x0B)]),
       "a missing wait passes the check")


# ----------------------------------------------------------------------------------------------- cross-check helpers

@test
def x_compare():
    rows, w = stream_case(n=5000)
    t = tapedec.decode(w)[0]
    eq(xcheck.compare(w, list(w), t)[0], True, "equal")
    w2 = list(w)
    ix = 7                                 # HOST_OP of cycle 500 (dec_illegal's layout)
    eq(w[ix], 0xA705, "fixture: HOST_OP")
    w2[ix + 1] ^= 4
    eqv, msg = xcheck.compare(w, w2, t)
    ok(not eqv and f"word {ix + 1}" in msg and "HOST_OP" in msg and "cycle 500" in msg, f"first difference: {msg}")
    eqv, msg = xcheck.compare(w, w[:-1], t)
    ok(not eqv and "length" in msg, f"length difference: {msg}")


@test
def x_x2_script():
    n = 12
    ui = [0x40] * n
    uio = [0] * n
    uio[5] = 0x01                     # pad uio_in[0] in sim cycle 5
    ui[7] = 0x48                      # ui_in[3] in sim cycle 7
    pins = capture.Pins(n, ui, uio, [0] * n, [0] * n, [0] * n, [1] * n)
    class T:
        ops = [(6, (1, 0x305, 0x0000))]
    s = xcheck.x2_script(pins, 2, T, 10, 20)
    ok("period 20" in s and "run 10" in s, "header")
    ok("op 6 raw 1 0x305 0x0000" in s, f"OP line: {s}")
    # modelrun README L47-51: a pad change inside model cycle p (p*period <= T < (p+1)*period) is V from p+2, as a
    # pin change in sim cycle R + p is V(p+2) on the chip (2-stage synchronizer): T = p * period
    ok("pad 60 uio_in_0 1" in s, f"uio_in_0 changes in sim cycle 5 = tape cycle 3: T = 3*20: {s}")
    ok("pad 100 ui_in_3 1" in s, f"ui_in_3 changes in sim cycle 7 = tape cycle 5: T = 5*20: {s}")
    ok("pad 120 ui_in_3 0" in s and "pad 120 uio_in_0 0" not in s, f"ui_in_3 back to 0 in sim 8: {s}")


def main():
    npass = nfail = 0
    for fn in RESULTS:
        try:
            fn()
            print(f"PASS {fn.__name__}")
            npass += 1
        except Exception as e:                     # noqa: BLE001  (any exception is a FAIL of that test)
            msg = str(e).splitlines()[0] if str(e) else type(e).__name__
            print(f"FAIL {fn.__name__}: {type(e).__name__}: {msg[:300]}")
            if os.environ.get("REC_TB"):
                traceback.print_exc()
            nfail += 1
    print(f"RECOFFLINE SUMMARY pass={npass} fail={nfail} impl={os.path.relpath(IMPL, REC)}")
    return 1 if nfail else 0


if __name__ == "__main__":
    sys.exit(main())

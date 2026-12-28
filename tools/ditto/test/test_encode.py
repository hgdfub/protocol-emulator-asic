#!/usr/bin/env python3
"""Tests of tools/ditto/encode.py (record encoder, tape.md 4-6, 8.2-8.4, 9.2-9.3) and design_id.py (tape.md 7),
W3 WP8a. One PASS/FAIL line per test, SUMMARY, exit 1 on any failure.
Run from the repository root: python3 tools/ditto/test/test_encode.py"""
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
DITTO = HERE.parent
sys.path.insert(0, str(DITTO))
import design_id as D  # noqa: E402
import encode as E  # noqa: E402

RESULTS = []
ID = 0x1234ABCD


class Check(Exception):
    pass


def _fmt(x):
    if isinstance(x, list) and all(isinstance(v, int) for v in x):
        return "[" + " ".join(f"{v:04X}" for v in x) + "]"
    if isinstance(x, int):
        return f"{x} (0x{x:X})"
    return repr(x)


def check(what, cond):
    if not cond:
        raise Check(what)


def eq(what, got, want):
    if got != want:
        raise Check(f"{what}: got {_fmt(got)}, want {_fmt(want)}")


def test(name):
    def deco(f):
        try:
            f()
            RESULTS.append((name, None))
        except Check as e:
            RESULTS.append((name, str(e)))
        except Exception as e:  # noqa: BLE001
            RESULTS.append((name, f"exception {type(e).__name__}: {e}"))
        return f
    return deco


def raises(what, exc, f):
    try:
        f()
    except exc:
        return
    raise Check(f"{what}: no {exc.__name__} raised")


def rows(n, m=lambda c: 0, ops=None, q=lambda c: 0):
    ops = ops or {}
    return [E.Row(m(c), m(c), ops.get(c), q(c)) for c in range(n)]


ORIGIN = [0xE001, 0x1234, 0xABCD, 0x8000, 0x0000]


# ------------------------------------------------------------------------------------------- worked example 5.10

@test("enc.worked_example_5_10_words")
def _():
    r = E.encode(rows(5000, m=lambda c: 8 if c >= 300 else 0, ops={1300: (1, 0x305, 0)}), ID)
    eq("words", r.words, ORIGIN + [0x192C, 0xA705, 0x0000, 0x03E8, 0xC901, 0, 0, 0xD000, 0, 0, 0xF000, 0x0388])


@test("enc.worked_example_listen_variant")
def _():
    r = E.encode(rows(5000, m=lambda c: (0x10 if c >= 2 else 0) | (8 if c >= 300 else 0), ops={1300: (1, 0x305, 0)}), ID)
    eq("words", r.words[5:10], [0x2002, 0x192A, 0xA705, 0x0000, 0x03E8])


# ------------------------------------------------------------------------------------------- pin records (5.4)

@test("enc.pin_rule_short_at_2047_long_at_2048")
def _():
    r = E.encode(rows(4000, m=lambda c: 1 if c >= 2047 else 0), ID)
    eq("I = 2047", r.words, ORIGIN + [0x07FF, 0xD000, 0, 0, 0xF000, 4000 - 2047])
    r = E.encode(rows(4000, m=lambda c: 1 if c >= 2048 else 0), ID)
    eq("I = 2048", r.words, ORIGIN + [0x8001, 0x0800, 0xD000, 0, 0, 0xF000, 4000 - 2048])


@test("enc.pin_rule_two_bits_same_cycle_long_pin")
def _():
    r = E.encode(rows(200, m=lambda c: 3 if c >= 100 else 0), ID)
    eq("words", r.words[5:7], [0x8003, 100])


@test("enc.pin_rule_two_bits_other_cycles_two_short")
def _():
    r = E.encode(rows(200, m=lambda c: (1 if c >= 100 else 0) | (2 if c >= 110 else 0)), ID)
    eq("words", r.words[5:7], [0x0064, 0x080A])


@test("enc.pin_rule_pair_code_13_from_the_next_cycle")
def _():
    def m(c):
        if c < 500:
            return 0
        if c < 510:
            return 0x60
        if c < 520:
            return 0
        if c < 530:
            return 0x20
        return 0x41
    r = E.encode(rows(600, m=m), ID, pairs=[(500, (5, 6))])
    eq("words", r.words, ORIGIN + [0x8060, 500, 0xF656, 0, 0x680A, 0x280A, 0x8041, 10, 0xD000, 0, 0, 0xF000, 70])


@test("enc.pin_record_function")
def _():
    eq("one bit", E.pin_record(1 << 12, 0x1000, 5, None), [(12 << 11) | 5])
    eq("pair", E.pin_record(0x60, 0x60, 7, (5, 6)), [(13 << 11) | 7])
    eq("pair + another bit", E.pin_record(0x61, 0x61, 7, (5, 6)), [0x8061, 7])
    eq("one bit of the pair", E.pin_record(0x20, 0x20, 7, (5, 6)), [(5 << 11) | 7])
    eq("pair after 2048", E.pin_record(0x60, 0x60, 2048, (5, 6)), [0x8060, 2048])
    eq("no change", E.pin_record(0, 5, 7, None), [])


# ------------------------------------------------------------------------------------------- host records (4.4, 5.5)

@test("enc.host_interval_0_after_pin_same_cycle")
def _():
    r = E.encode(rows(400, m=lambda c: 4 if c >= 300 else 0, ops={300: (6, 0x001, 0x1234)}), ID)
    eq("words", r.words[5:9], [0x112C, 0xB801, 0x1234, 0x0000])


@test("enc.host_records_closer_than_4_refused")
def _():
    raises("ops 3 apart", E.EncodeError, lambda: E.encode(rows(400, ops={300: (5, 0, 1), 303: (5, 0, 2)}), ID))


@test("enc.host_records_4_apart")
def _():
    r = E.encode(rows(400, ops={300: (5, 0, 1), 304: (5, 0, 2)}), ID)
    eq("words", r.words[5:11], [0xB400, 1, 300, 0xB400, 2, 4])


@test("enc.no_op_in_r")
def _():
    raises("an OP in R", E.EncodeError, lambda: E.encode(rows(400, ops={0: (5, 0, 1)}), ID))


@test("enc.mark_record")
def _():
    r = E.encode(rows(600), ID, marks=[(400, 0xBEEF)])
    eq("words", r.words[5:8], [0xE800, 0xBEEF, 400])


@test("enc.pair_unchanged_writes_no_record")
def _():
    r = E.encode(rows(600), ID, pairs=[(400, None)])
    eq("words", r.words, ORIGIN + [0xD000, 0, 0, 0xF000, 600])


@test("enc.host_record_collision_refused")
def _():
    raises("OP and MARK in one cycle", E.EncodeError, lambda: E.encode(rows(600, ops={400: (5, 0, 1)}), ID, marks=[(400, 1)]))


# ------------------------------------------------------------------------------------------- checkpoints (5.6, 6.1)

@test("enc.checkpoint_schedule_and_headers")
def _():
    r = E.encode(rows(9000), ID)
    eq("words", r.words, ORIGIN + [0xC901, 0, 0, 0xC902, 0, 0, 0xD000, 0, 0, 0xF000, 9000 - 8192])
    eq("checkpoints", r.stats.get("checkpoints"), 3)


@test("enc.pstream_change_reported_as_p_next")
def _():
    r = E.encode(rows(5000), ID, pstream=[(100, 8)])
    eq("words", r.words, ORIGIN + [0xC801, 0, 0, 0xC011, 0, 0, 0xC012, 0, 0, 0xC013, 0, 0, 0xD000, 0, 0, 0xF000, 136])


@test("enc.pstream_written_in_the_checkpoint_cycle_applies_after_it")
def _():
    r = E.encode(rows(5000), ID, pstream=[(4096, 8)])
    check(f"more than 5 words ({len(r.words)})", len(r.words) > 5)
    eq("first header", r.words[5], 0xC901)


# ------------------------------------------------------------------------------------------- MISR (6.3)

@test("enc.misr_known_answer")
def _():
    m = E.misr_step(0, 1)
    eq("after u = 1", m, 1)
    for _ in range(32):
        m = E.misr_step(m, 0)
    eq("after 32 zero steps", m, 0x04C11DB7)
    eq("all ones", E.misr_step(0xFFFFFFFF, 0), 0xFB3EE249)


@test("enc.misr_fold")
def _():
    eq("2^32", E.fold(1 << 32), 1)
    eq("2^46 | 1", E.fold((1 << 46) | 1), (1 << 14) ^ 1)
    eq("step folds Q[46:32]", E.misr_step(0, 1 << 40), 1 << 8)


@test("enc.snapshot_rule_checkpoint_carries_m_c_plus_1")
def _():
    r = E.encode(rows(4116, q=lambda c: 1 if c == 4096 else 0), ID)
    eq("scheduled checkpoint", r.words[5:8], [0xC901, 0x0000, 0x0001])
    eq("forced checkpoint: m(4116) = 1 shifted 19 times", r.words[8:11], [0xD000, 0x0008, 0x0000])


@test("enc.forced_checkpoint_carries_m_e")
def _():
    r = E.encode(rows(100, q=lambda c: 1 if c == 49 else 0), ID, close=50)
    eq("q in e-1 is covered", r.words[5:8], [0xD000, 0, 1])
    r = E.encode(rows(100, q=lambda c: 1 if c == 50 else 0), ID, close=50)
    eq("q in e is not", r.words[5:8], [0xD000, 0, 0])


# ------------------------------------------------------------------------------------------- closing (8.3, 8.4)

@test("enc.recclose_at_close_cycle")
def _():
    r = E.encode(rows(300, m=lambda c: 1 if c >= 250 else 0), ID, close=200)
    eq("words", r.words, ORIGIN + [0xD000, 0, 0, 0xF000, 200])


@test("enc.m_r_must_be_0")
def _():
    raises("M(R) = 1", E.EncodeError, lambda: E.encode(rows(100, m=lambda c: 1), ID))


@test("enc.overflow_closing_sequence")
def _():
    ch = E.Chain(4, 0, s_rec=8, trace_on=None)
    r = E.encode(rows(40, m=lambda c: ((c - 1) & 1) if c >= 2 else 0), ID, chain=ch)
    eq("words", r.words, ORIGIN + [0x0002] + [0x0001] * 7 + [0xEC00, 0x0001, 0xD000, 0, 0, 0xF001, 0x0000])
    eq("overflow cycle", r.stats.get("overflow"), 10)


# ------------------------------------------------------------------------------------------- chain model (9.2, 9.3)

def run_chain(ch, bundles, n):
    acc = []
    for c in range(n):
        ch.begin(c)
        k = bundles.get(c, 0)
        a = ch.accept(k)
        acc.append(a)
        ch.end(k if a else 0)
    return acc


@test("enc.chain_hand_trace_w4_k0")
def _():
    ch = E.Chain(4, 0, s_rec=512, trace_on=0)
    run_chain(ch, {0: 5}, 25)
    eq("takes", ch.takes, [3, 7, 11, 15, 19])
    eq("peak FF queue", ch.peak_q, 5)
    eq("final q, sram", (ch.q, ch.sram), (0, 0))


@test("enc.chain_ff_term_accept_8_refuse_9")
def _():
    ch = E.Chain(4, 0, s_rec=512, trace_on=0)
    ch.begin(0)
    check("origin accepted", ch.accept(5))
    ch.end(5)
    ch.begin(1)
    check("8 words: 8 <= 12 - 5 + 1", ch.accept(8))
    check("9 words refused", not ch.accept(9))


@test("enc.chain_no_write_in_a_read_cycle (added after mutant e13 survived)")
def _():
    ch = E.Chain(4, 0, s_rec=512, trace_on=0)
    traj = []
    for c, n in enumerate([5, 0, 0, 0, 0]):
        ch.begin(c)
        if c == 2:
            check("cycle 2 is a read cycle (h = 0): 9 > 12 - 4 + 0 refused", not ch.accept(9))
            check("8 accepted", ch.accept(8))
        ch.end(n)
        traj.append((ch.q, ch.sram))
    eq("(q, FIFO count) after each edge", traj, [(5, 0), (4, 1), (4, 0), (3, 1), (3, 0)])


@test("enc.pstream_back_to_12_next_multiple (added after mutant d6 survived)")
def _():
    r = E.encode(rows(8500), ID, pstream=[(100, 8), (4200, 12)])
    eq("words", r.words, ORIGIN + [0xC801, 0, 0, 0xC111, 0, 0, 0xC902, 0, 0, 0xD000, 0, 0, 0xF000, 8500 - 8192])


@test("enc.chain_cap_term")
def _():
    ch = E.Chain(4, 0, s_rec=8, trace_on=None)
    acc = run_chain(ch, {c: 3 for c in range(10)}, 5)
    eq("accepted per cycle", acc, [True, True, True, True, False])


# ------------------------------------------------------------------------------------------- take timing (9.3, Q22)
# tape.md §9.3 L1181-1184 and §10.2 L1283 at f9c5265b (owner ruling Q22 (a), 2026-12-13; W7-R4M): the serializer takes
# the word in DOUT in cycle t iff STREAM, the port may consume in t, and t is the last cycle of a beat: of the last beat
# of the word being sent or, when idle, of an idle beat. Idle beats continue the beat grid of the last take (2^k cycles);
# before the first take after reset each idle cycle ends a beat. L1177: read in r, take in r + 1 at the earliest.
# The expected cycles below are written from that text: a word taken in t0 at (W, k) has beats ending in
# t0 + m * 2^k (m = 1 .. 16/W) and idle beats ending in t0 + m * 2^k (m > 16/W).

def run_chain_log(ch, bundles, n):
    """per cycle after begin: the read and take decisions; every bundle must be accepted"""
    takes, reads, traj = [], [], []
    for c in range(n):
        ch.begin(c)
        k = bundles.get(c, 0)
        check(f"cycle {c}: bundle of {k} accepted", ch.accept(k))
        if ch.r:
            reads.append(c)
        if ch.take:
            takes.append(c)
        ch.end(k)
        traj.append((ch.q, ch.sram, int(ch.nwv)))
    return takes, reads, traj


def grid_take(t0, length, beat, a):
    """the first cycle >= a that ends a beat of the grid of a take in t0 and is not inside the word (>= t0 + length)"""
    t = t0 + length
    while t < a:
        t += beat
    return t


def idle_phase_case(w, k):
    """one word taken in cycle 3 (bundle in 0: FF queue -> SRAM write in 1 -> read in 2 -> NWV = 1 in 3); then a
    bundle of 2 words whose first is in DOUT (NWV = 1) from cycle a, for a at every phase of the first three idle
    beats (and a = the last cycle of the word, the back-to-back case); the second word is read in the cycle after
    the take and taken back to back. Returns the failing phases."""
    beat, length = 1 << k, (16 // w) << k
    t0 = 3
    bad = []
    for a in range(t0 + length, t0 + length + 3 * beat + 1):
        ch = E.Chain(w, k, s_rec=512, trace_on=0)
        b = a - 3
        want_t = grid_take(t0, length, beat, a)
        takes, reads, _ = run_chain_log(ch, {0: 1, b: 2}, want_t + length + 4)
        want = ([t0, want_t, want_t + length], [2, b + 2, want_t + 1])
        if (takes, reads) != want:
            bad.append(f"ready {a} (idle cycle {a - t0 - length}): takes {takes} reads {reads}, want takes {want[0]} "
                       f"reads {want[1]}")
    return bad


for _w in (1, 2, 4):
    for _k in (0, 1, 2, 3):
        @test(f"enc.chain_idle_take_on_beat_grid_w{_w}_k{_k}{' (guard: k = 0, every cycle ends a beat)' if _k == 0 else ''}")
        def _(w=_w, k=_k):
            bad = idle_phase_case(w, k)
            check(f"{len(bad)} idle phases wrong; first: {bad[:2]}", not bad)


@test("enc.chain_reset_word_ready_in_3_k1_taken_in_3 (guard; tape §9.3: before the first take each idle cycle ends a beat)")
def _():
    ch = E.Chain(4, 1, s_rec=512, trace_on=0)
    takes, reads, _ = run_chain_log(ch, {0: 1}, 20)
    eq("takes (FRAME rises in the next cycle, 4)", takes, [3])
    eq("reads", reads, [2])


@test("enc.chain_reset_first_take_any_cycle_k1_k2_k3 (guard; separates the rule from a free-running beat counter)")
def _():
    for k in (1, 2, 3):
        for a in range(3, 3 + (1 << k) + 1):
            ch = E.Chain(4, k, s_rec=512, trace_on=0)
            takes, _, _ = run_chain_log(ch, {a - 3: 1}, a + 4)
            eq(f"k {k}: word ready in {a}: takes", takes, [a])


@test("enc.chain_first_take_when_trace_on_rises (guard; idle cycles before the first take each end a beat)")
def _():
    for k in (1, 2, 3):
        for on in (5, 6, 7):
            ch = E.Chain(4, k, s_rec=512, trace_on=on)
            takes, reads, _ = run_chain_log(ch, {0: 1}, on + 4)
            eq(f"k {k}, port on from {on}: reads", reads, [on])
            eq(f"k {k}, port on from {on}: takes", takes, [on + 1])


@test("enc.chain_idle_take_occupancy_w4_k1")
def _():
    # W = 4, k = 1: word 1 taken in 3, beats end in 5, 7, 9, 11; idle beats end in 13, 15, ...
    # bundle of 2 in 9: write 10, read 11 (NWV = 1 from 12), write 12; 12 is not a beat end -> take in 13; the second
    # word is read in 14 and taken in 21 (13 + 8, back to back)
    ch = E.Chain(4, 1, s_rec=512, trace_on=0)
    takes, reads, traj = run_chain_log(ch, {0: 1, 9: 2}, 24)
    eq("takes", takes, [3, 13, 21])
    eq("reads", reads, [2, 11, 14])
    eq("(q, FIFO count, NWV) after the edges of cycles 9-22", traj[9:23],
       [(2, 0, 0), (1, 1, 0), (1, 0, 1), (0, 1, 1), (0, 1, 0), (0, 0, 1), (0, 0, 1), (0, 0, 1), (0, 0, 1), (0, 0, 1),
        (0, 0, 1), (0, 0, 1), (0, 0, 0), (0, 0, 0)])


# ------------------------------------------------------------------------------------------- CLI and trace file

TRACE = """# a hand-written trace
period 20
cycles 6
0 0000 0000 - 000000000000
1 0000 0000 - 000000000000
2 0001 0001 - 000000000000
3 0001 0001 5.000.0001 000000000001
4 0001 0001 - 000000000000
5 0001 0001 - 000000000000
"""


@test("enc.read_trace")
def _():
    with tempfile.TemporaryDirectory() as d:
        p = pathlib.Path(d) / "t.trace"
        p.write_text(TRACE)
        period, rs = E.read_trace(str(p))
        eq("period", period, 20)
        eq("rows", len(rs), 6)
        eq("row 3", tuple(rs[3]), (1, 1, (5, 0, 1), 1))


@test("enc.cli_trace_to_words")
def _():
    with tempfile.TemporaryDirectory() as d:
        p = pathlib.Path(d)
        (p / "t.trace").write_text(TRACE)
        r = subprocess.run([sys.executable, str(DITTO / "encode.py"), str(p / "t.trace"), str(p / "t.words"),
                            "--design-id", "0x1234ABCD", "--stats", str(p / "s.json")], capture_output=True, text=True)
        eq("exit", r.returncode, 0)
        check("words file written", (p / "t.words").exists())
        words = [int(l, 16) for l in (p / "t.words").read_text().split()]
        m4 = E.misr_step(E.misr_step(E.misr_step(E.misr_step(0, 0), 0), 0), 1)
        m6 = E.misr_step(E.misr_step(m4, 0), 0)
        eq("words", words, ORIGIN + [0x0002, 0xB400, 0x0001, 0x0001, 0xD000, m6 >> 16, m6 & 0xFFFF, 0xF000, 3])
        st = json.loads((p / "s.json").read_text())
        eq("stats words", st.get("words"), 14)


# ------------------------------------------------------------------------------------------- design ID (7)

def tree(d, files):
    for rel, data in files.items():
        f = pathlib.Path(d) / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)


@test("id.formula")
def _():
    with tempfile.TemporaryDirectory() as d:
        tree(d, {"b.ml": b"let x = 1\n", "a/c.ml": b""})
        ents = sorted([(b"a/c.ml", b""), (b"b.ml", b"let x = 1\n")])
        text = b"".join(hashlib.sha256(c).hexdigest().encode() + b"  " + p + b"\n" for p, c in ents)
        want = int.from_bytes(hashlib.sha256(text).digest()[:4], "big")
        eq("ID", D.design_id(d), want)


@test("id.one_byte_changes_the_id")
def _():
    with tempfile.TemporaryDirectory() as d:
        tree(d, {"b.ml": b"let x = 1\n"})
        a = D.design_id(d)
        tree(d, {"b.ml": b"let x = 2\n"})
        check("ID changed", D.design_id(d) != a)


@test("id.id_file_excluded")
def _():
    with tempfile.TemporaryDirectory() as d:
        tree(d, {"b.ml": b"let x = 1\n", "id.ml": b"let id = 0\n"})
        a = D.design_id(d, id_file="id.ml")
        tree(d, {"id.ml": b"let id = 0x1234\n"})
        eq("ID unchanged", D.design_id(d, id_file="id.ml"), a)
        check("ID is not 0", a != 0)


@test("id.empty_file_changes_the_id")
def _():
    with tempfile.TemporaryDirectory() as d:
        tree(d, {"b.ml": b"let x = 1\n"})
        a = D.design_id(d)
        tree(d, {"e.ml": b""})
        check("ID changed", D.design_id(d) != a)


@test("id.symlink_refused")
def _():
    with tempfile.TemporaryDirectory() as d:
        tree(d, {"b.ml": b"let x = 1\n"})
        os.symlink("b.ml", os.path.join(d, "l.ml"))
        raises("symlink", D.IdError, lambda: D.design_id(d))


def main():
    for name, err in RESULTS:
        print(f"PASS {name}" if err is None else f"FAIL {name}: {err}")
    f = sum(1 for _, e in RESULTS if e is not None)
    print(f"SUMMARY: {len(RESULTS)} tests, {len(RESULTS) - f} passed, {f} failed")
    return 1 if f else 0


if __name__ == "__main__":
    sys.exit(main())

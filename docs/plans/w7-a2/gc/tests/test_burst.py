#!/usr/bin/env python3
"""W7-A1d items 2-4 offline tests (role 乙; docs/plans/w7-a1d/README.md §2-§4): the burst check of the burst-only
G-C UART rows (gcburst.py) and the gate over it (gcsum.py --burst). Expected values come from the spec text
(isa.md at w7 4ae87513): the RX word layout of §7.9 (isa:6862-6871), the RX FIFO that is never overwritten
(isa:771-776, A.6.8 isa:10396-10407), the transmit packing of §7.9 (isa:6900-6925), the burst-only rule of
isa 10.7.3 (isa:9562-9568).

Bad inputs (item 3) are stated per test: each is a real W7-A1c run (tests/fixtures/, copied from
docs/plans/w7-a1c/raw/w7a1c-gcu-20261207T203319Z/runs/) or a synthetic run, changed in one stated way; every one must
be red, and the unchanged real runs green.
One PASS/FAIL line per test, then "BURST-OFFLINE SUMMARY pass=N fail=M"; exit 1 on any failure.
  BURST_IMPL=DIR  import gcburst, gcsum, burstset from DIR (default: the gc directory)
Run locally only through tools/hostguard/hostguard.sh; every loop here is bounded by its data."""
import copy
import gzip
import json
import os
import shutil
import subprocess
import sys
import tempfile
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
GC = os.path.dirname(HERE)
FIX = os.path.join(HERE, "fixtures")
IMPL = os.path.abspath(os.environ.get("BURST_IMPL", GC))
sys.path.insert(0, IMPL)
RESULTS = []


def test(fn):
    RESULTS.append(fn)
    return fn


def eq(got, want, what=""):
    if got != want:
        raise AssertionError(f"{what}: got {got!r}, expected {want!r}")


def red(findings, what, must=""):
    if not findings:
        raise AssertionError(f"{what}: no finding (green), expected red")
    if must and not any(must in f for f in findings):
        raise AssertionError(f"{what}: red, but no finding mentions {must!r}: {findings[:4]}")


def green(findings, what):
    if findings:
        raise AssertionError(f"{what}: expected green, findings {findings[:4]}")


def fixture(key):
    import gcburst
    return gcburst.load_run(os.path.join(FIX, key), key)


# ------------------------------------------------------------------ the RX word (§7.9, isa:6862-6871)
@test
def rx_word_layout_isa_6862():
    """[0] PE, [n:1] data, [n+1] received parity bit, [14] FE, [15] BRK (= FE and every data and parity bit 0)"""
    import gcburst as g
    eq(g.rx_word(0x55, None, 1, 8, "none"), 0x00AA, "8N1 0x55")
    eq(g.rx_word(0xFF, None, 1, 8, "none"), 0x01FE, "8N1 0xFF")
    eq(g.rx_word(0x15, None, 1, 5, "none"), 0x002A, "5N2 0x15")
    eq(g.rx_word(0x55, 0, 1, 8, "odd"), 0x00AB, "8O1 0x55 parity bit 0: PE")
    eq(g.rx_word(0xAA, 1, 1, 8, "odd"), 0x0354, "8O1 0xAA parity 1: no PE")
    eq(g.rx_word(0x55, 1, 0, 8, "odd"), 0x42AA, "8O1 frame error")
    eq(g.rx_word(0x00, 0, 0, 8, "odd"), 0xC001, "8O1 break: PE (odd parity of 0 ones), FE, BRK")
    eq(g.rx_word(0x00, None, 0, 8, "none"), 0xC000, "8N1 break")
    eq(g.rx_word(0x00, 1, 0, 8, "even"), 0x4201, "8E1 low frame with parity bit 1: FE, no BRK; PE (one 1)")
    eq(g.rx_word(0x155, 1, 1, 9, "even"), 0x06AA, "9E1 0x155 (5 ones) parity 1: even, no PE; parity bit at [10]")
    eq(g.rx_word(0x0F, 0, 1, 9, "even"), 0x001E, "9E1 0x00F")


# ------------------------------------------------------------------ receive: real runs green
@test
def rx_real_runs_green():
    """W-04.r03 (OVERRUN = 1, 15 of 18 popped, segment 2 characters 2-4 dropped while the FIFO was full), W-06.r7
    (error frames, 16 of 16), W-07 (host not reading: frames 9-12 dropped, OVERRUN = 1), W-08.5N1.p25 (8 of 8)"""
    import gcburst as g
    for key in ("W-04.r03.5N2.3M.p25", "W-06.r7.8O1.3M.p25", "W-07.8N1.3M.p25", "W-08.5N1.3M.p25"):
        green(g.rx_check(fixture(key)), key)


# ------------------------------------------------------------------ receive: stated bad inputs (item 3)
def popped(run, words):
    """the run with its popped words replaced; the pop log's eff counts follow (one frame per 8 words), so only the
    stated change differs"""
    r = copy.deepcopy(run)
    r["pops"] = list(words)
    left = len(words)
    log = []
    for c, avail, eff in r["poplog"]:
        e = min(eff, left) if eff else 0
        left -= e
        log.append([c, max(avail, e), e])
    if left:
        log[-1][2] += left
        log[-1][1] = max(log[-1][1], log[-1][2])
    r["poplog"] = log
    return r


@test
def rx_bad_overwritten_word():
    """W-04.r03: the word in the last FIFO slot of the first fill (word 7, character 0x1F of segment 1) replaced by
    a later character's word (segment 2 character 2, 0x0A -> 0x0014): a later character in an earlier one's slot"""
    import gcburst as g
    run = fixture("W-04.r03.5N2.3M.p25")
    w = list(run["pops"])
    eq(w[7], 0x003E, "fixture word 7")
    w[7] = 0x0014
    red(g.rx_check(popped(run, w)), "overwritten word")


@test
def rx_bad_overwritten_tail_keeps_count():
    """W-07 (host not reading): the FIFO's last slot overwritten by the newest character instead of the push being
    dropped: words 0-6, then frame 12's word (0xFF -> 0x01FE) in slot 7, then frames 13-16 (same count, OVERRUN 1)"""
    import gcburst as g
    run = fixture("W-07.8N1.3M.p25")
    w = list(run["pops"])
    eq(w[7], 0x01FE, "fixture word 7 is frame 8's 0xFF")
    w[7] = 0x0000             # frame 11's 0x00 overwrote slot 7 (frame 8's 0xFF)
    red(g.rx_check(popped(run, w)), "overwritten tail")


@test
def rx_bad_reordered_pair():
    """W-06.r7: words 1 and 2 swapped (0x0354, 0x42AA -> 0x42AA, 0x0354)"""
    import gcburst as g
    run = fixture("W-06.r7.8O1.3M.p25")
    w = list(run["pops"])
    w[1], w[2] = w[2], w[1]
    red(g.rx_check(popped(run, w)), "reordered pair")


@test
def rx_bad_lost_word_overrun_0():
    """W-06.r7: word 9 removed, OVERRUN stays 0; and W-04.r03 as it ran but with OVERRUN read as 0"""
    import gcburst as g
    run = fixture("W-06.r7.8O1.3M.p25")
    w = list(run["pops"])
    del w[9]
    red(g.rx_check(popped(run, w)), "lost word, OVERRUN 0", "OVERRUN")
    run = fixture("W-04.r03.5N2.3M.p25")
    run["overrun"] = 0
    red(g.rx_check(run), "W-04.r03 with OVERRUN 0", "OVERRUN")


@test
def rx_bad_lost_word_while_fifo_had_room():
    """W-06.r7: word 9 removed and OVERRUN = 1: the host popped every frame (at most 7 words waiting), so the FIFO was
    never full; the spec drops a word only into a full FIFO"""
    import gcburst as g
    run = fixture("W-06.r7.8O1.3M.p25")
    w = list(run["pops"])
    del w[9]
    r = popped(run, w)
    r["overrun"] = 1
    red(g.rx_check(r), "lost word with room")


@test
def rx_bad_first_depth_characters():
    """W-08.5N1.p25 (8 characters, FIFO empty at the start): word 3 removed, OVERRUN = 1: one of the first
    FIFO_DEPTH characters missing"""
    import gcburst as g
    run = fixture("W-08.5N1.3M.p25")
    w = list(run["pops"])
    del w[3]
    r = popped(run, w)
    r["overrun"] = 1
    red(g.rx_check(r), "first FIFO_DEPTH characters")


@test
def rx_bad_corrupted_flags():
    """W-06.r7: PE flipped in word 0 (0x00AB -> 0x00AA); FE flipped in word 2 (0x42AA -> 0x02AA); BRK cleared in
    word 4 (0xC001 -> 0x4001); the received parity bit flipped in word 1 (0x0354 -> 0x0154)"""
    import gcburst as g
    run = fixture("W-06.r7.8O1.3M.p25")
    for i, bit, what in ((0, 0, "PE"), (2, 14, "FE"), (4, 15, "BRK"), (1, 9, "parity bit")):
        w = list(run["pops"])
        w[i] ^= 1 << bit
        red(g.rx_check(popped(run, w)), f"{what} flipped in word {i}")


@test
def rx_bad_data_bit_and_extra_word():
    """W-04.r03: data bit 1 of word 0 flipped; an extra word 0x1234 (not sent) after word 3"""
    import gcburst as g
    run = fixture("W-04.r03.5N2.3M.p25")
    w = list(run["pops"])
    w[0] ^= 1 << 1
    red(g.rx_check(popped(run, w)), "data bit")
    w = list(run["pops"])
    w.insert(4, 0x1234)
    red(g.rx_check(popped(run, w)), "extra word")


@test
def rx_bad_overrun_without_loss():
    """W-06.r7 (16 of 16) with OVERRUN = 1: OVERRUN = 1 iff a character is missing"""
    import gcburst as g
    run = fixture("W-06.r7.8O1.3M.p25")
    run["overrun"] = 1
    red(g.rx_check(run), "OVERRUN without loss", "OVERRUN")


@test
def rx_bad_not_drained_or_count_mismatch():
    """the RX FIFO not drained at the end; the pop log's moved words not equal to the words popped"""
    import gcburst as g
    run = fixture("W-06.r7.8O1.3M.p25")
    run["drained"] = False
    red(g.rx_check(run), "not drained")
    run = fixture("W-06.r7.8O1.3M.p25")
    run["poplog"][1][2] -= 1
    red(g.rx_check(run), "pop log count")


# ------------------------------------------------------------------ transmit
def wave(frames, n, parity, stop, T, t_high=1000, end_pad=5000):
    """synthetic line: idle high from t_high, then each (start_ns, char[, parity_override, stop_override])"""
    ch = [(0, 0), (t_high, 1)]
    for f in frames:
        t0, c = f[0], f[1]
        bits = [0] + [(c >> i) & 1 for i in range(n)]
        if parity != "none":
            p = bin(c).count("1") & 1
            pb = p if parity == "even" else p ^ 1
            if len(f) > 2 and f[2] is not None:
                pb = f[2]
            bits.append(pb)
        sb = f[3] if len(f) > 3 else 1
        bits += [sb] + [1] * (stop - 1)
        for i, b in enumerate(bits):
            ch.append((t0 + round(i * T), b))
        ch.append((t0 + round(len(bits) * T), 1))
    out = []
    for t, v in sorted(ch, key=lambda x: x[0]):
        if out and out[-1][0] == t:
            out[-1] = (t, v)
        elif not out or out[-1][1] != v:
            out.append((t, v))
    end = (frames[-1][0] if frames else t_high) + end_pad
    return out, end


def tx_run(n, parity, stop, words, push_ns, starts, ops_y, chars_on_line=None, clk=20, baud=3_000_000):
    """a synthetic transmit run: pushes at push_ns (ns), Y writes ops_y [(ns, y)], frames on the line at starts"""
    import gcburst as g
    T = 1e9 / baud
    if chars_on_line is None:
        chars_on_line = g.tx_expected_chars([(p // clk, w) for p, w in zip(push_ns, words)],
                                            [[t // clk, "wreg", ["0", "1", f"0x{y:04X}"]] for t, y in ops_y], n)[0]
        chars_on_line = [c for c, _, _, _ in chars_on_line]
    fr = [(s, c) if not isinstance(c, tuple) else (s,) + c for s, c in zip(starts, chars_on_line)]
    ch, end = wave(fr, n, parity, stop, T)
    return {"key": "synthetic", "direction": "tx", "n": n, "parity": parity, "stop": stop, "baud": baud, "clk": clk,
            "pushes": [[p // clk, w] for p, w in zip(push_ns, words)],
            "ops": [[t // clk, "wreg", ["0", "1", f"0x{y:04X}"]] for t, y in ops_y], "line": ch, "end_ns": end}


@test
def tx_real_run_green_and_its_gap_is_legal():
    """W-02.9E1.3M.p25 (88 words, q = 1): every word sent in order, bit-exact; the line idles once (after character
    8, 329,975 ns) while word 9 had not been pushed (13,382 cycles = 334,550 ns): legal"""
    import gcburst as g
    run = fixture("W-02.9E1.3M.p25")
    f, info = g.tx_check(run, with_info=True)
    green(f, "W-02.9E1.3M.p25")
    eq(info["frames"], 88, "frames on the line")
    if not info["gaps"] or info["gaps"][0]["after_char"] != 8:
        raise AssertionError(f"gaps {info['gaps'][:3]}")


@test
def tx_bad_gap_while_fifo_holds_word():
    """W-02.9E1.3M.p25 with word 9's push moved to 12,300 cycles (307,500 ns), before character 8 starts
    (329,975 ns): the FIFO held word 9 for the whole of character 8, yet the line idled"""
    import gcburst as g
    run = fixture("W-02.9E1.3M.p25")
    eq(run["pushes"][9][0], 13382, "fixture push 9")
    run["pushes"][9][0] = 12300
    red(g.tx_check(run), "gap with a word in the FIFO", "idle")


@test
def tx_bad_gap_planted_in_the_line():
    """W-02.9E1.3M.p25 with the line from character 5 on moved 3 bit times later (1,000 ns): word 5 was pushed
    at 287,250 ns (a prefill word), long before character 4 started (313,975 ns); the real run's five idles (after
    characters 8, 15, 44, 51, 80) all follow a word pushed after the previous character started"""
    import gcburst as g
    run = fixture("W-02.9E1.3M.p25")
    _, info = g.tx_check(run, with_info=True)
    t5 = info["starts"][5]
    eq(run["pushes"][5][0] * 25 < info["starts"][4], True, "word 5 pushed before character 4")
    run["line"] = [(t if t < t5 - 1 else t + 1000, v) for t, v in run["line"]]
    run["end_ns"] += 1000
    red(g.tx_check(run), "planted gap", "idle")


@test
def tx_bad_frame_bits():
    """W-02.9E1.3M.p25: data bit 3 of character 20 inverted on the line; the parity bit of character 21 inverted;
    the stop bit of character 22 low"""
    import gcburst as g
    T = 1e9 / 3e6
    base = fixture("W-02.9E1.3M.p25")
    _, info = g.tx_check(base, with_info=True)
    for idx, bit, what in ((20, 1 + 3, "data bit"), (21, 10, "parity bit"), (22, 11, "stop bit")):
        run = copy.deepcopy(base)
        t0 = info["starts"][idx] + bit * T
        val = g.level_at(run["line"], t0 + T / 2)
        ch = [(t, v) for t, v in run["line"] if not (t0 - 1 < t < t0 + T - 1)]
        ch += [(round(t0), 1 - val), (round(t0 + T), g.level_at(run["line"], t0 + T + T / 2))]
        ch.sort()
        run["line"] = g.normalize(ch)
        red(g.tx_check(run), what)


@test
def tx_bad_dropped_reordered_extra():
    """W-02.9E1.3M.p25: word 30 pushed but never sent (its push kept, its frame removed: later frames shifted
    earlier by one frame); words 30 and 31 swapped in the push log; one extra pushed word that never appears"""
    import gcburst as g
    T = 1e9 / 3e6
    base = fixture("W-02.9E1.3M.p25")
    _, info = g.tx_check(base, with_info=True)
    s30, s31 = info["starts"][30], info["starts"][31]
    run = copy.deepcopy(base)
    run["line"] = g.normalize([(t, v) for t, v in run["line"] if t < s30 - 1] +
                              [(t - (s31 - s30), v) for t, v in run["line"] if t >= s31 - 1])
    red(g.tx_check(run), "dropped word")
    run = copy.deepcopy(base)
    p = run["pushes"]
    p[30][1], p[31][1] = p[31][1], p[30][1]
    red(g.tx_check(run), "reordered")
    run = copy.deepcopy(base)
    run["pushes"].append([run["pushes"][-1][0] + 50, 0x0055])
    red(g.tx_check(run), "pushed word never sent")
    eq(T > 0, True)


@test
def tx_synthetic_pairs():
    """5N1 pairs (q = 2, low byte first, §7.9): green back to back; red with a gap between the two characters of a
    word; legal gap before a word pushed after the previous character started; the odd tail with Y[2] = 1"""
    import gcburst as g
    T = 1e9 / 3e6
    b = 7
    # words: (0x15, 0x0A), (0x00, 0x1F), tail 0x0F alone with Y[2]
    words = [0x0A15, 0x1F00, 0x000F]
    starts = [10_000 + i * b * T for i in range(4)]
    starts.append(starts[-1] + b * T + 2_000)            # the tail after an idle line
    push = [2_000, 2_100, round(starts[3] + 500)]          # tail pushed while character 3 is on the line
    ops = [(500, 0), (round(starts[3] + 300), 4), (round(starts[4] + b * T + 500), 0)]
    run = tx_run(5, "none", 1, words, push, [round(s) for s in starts], ops)
    green(g.tx_check(run), "pairs + tail")
    eq([c for c, _, _, _ in g.tx_expected_chars(run["pushes"], run["ops"], 5)[0]], [0x15, 0x0A, 0x00, 0x1F, 0x0F],
       "unpacked characters")
    st = [round(s) for s in starts]
    st2 = st[:3] + [st[3] + 1000, st[4] + 1000]           # idle inside word 1 (between 0x00 and 0x1F)
    run2 = tx_run(5, "none", 1, words, push, st2, ops)
    red(g.tx_check(run2), "gap inside a word", "idle")
    st3 = st[:2] + [s + 1000 for s in st[2:]]            # idle before word 1, pushed at 2,100 ns: long before
    red(g.tx_check(tx_run(5, "none", 1, words, push, st3, ops)), "gap before an early word", "idle")


@test
def tx_n9_needs_one_per_word():
    """§7.9: one character per word is required for n = 9; a 9-bit run with Y[2] = 0 is red"""
    import gcburst as g
    T = 1e9 / 3e6
    words = [0x155, 0x0AA]
    starts = [10_000, round(10_000 + 12 * T)]
    run = tx_run(9, "even", 1, words, [2_000, 2_100], starts, [(500, 5)])
    green(g.tx_check(run), "9E1 Y[2] = 1")
    run = tx_run(9, "even", 1, words, [2_000, 2_100], starts, [(500, 5)])
    run["ops"] = [[25, "wreg", ["0", "1", "0x0001"]]]
    red(g.tx_check(run), "9E1 with Y[2] = 0")


# ------------------------------------------------------------------ the row verdict and the gate (item 4)
def mkruns(td, keys_from_fix, mutate=None):
    rd = os.path.join(td, "runs")
    os.makedirs(rd, exist_ok=True)
    for k in keys_from_fix:
        shutil.copytree(os.path.join(FIX, k), os.path.join(rd, k))
    if mutate:
        mutate(rd)
    return rd


def gate(td, rows, burst_rows, runs, extra=()):
    lp = os.path.join(td, "list.txt")
    with open(lp, "w") as f:
        f.write("# test list\n" + "".join(f"{k} {k}\n" for k in rows))
    bp = os.path.join(td, "burst.txt")
    with open(bp, "w") as f:
        f.write("# test burst list\n" + "".join(f"{k} | x | burst only: test, isa 10.7.3\n" for k in burst_rows))
    r = subprocess.run([sys.executable, "-I", os.path.join(IMPL, "gcsum.py"), "--list", lp, "--runs", runs,
                        "--burst", bp, "--no-derive-check", *extra], capture_output=True, text=True, timeout=300)
    line = [l for l in r.stdout.splitlines() if l.startswith("GC SUMMARY")]
    return r.returncode, (line[0] if line else r.stdout[-500:] + r.stderr[-500:])


ROWS = ["W-04.r03.5N2.3M.p25", "W-06.r7.8O1.3M.p25", "W-07.8N1.3M.p25", "W-02.9E1.3M.p25", "W-08.5N1.3M.p25"]


@test
def gate_green_on_the_real_burst_rows():
    """the five real burst rows (two of them red as sustained in W7-A1c) pass as bursts; the line names burst=5"""
    with tempfile.TemporaryDirectory() as td:
        rc, line = gate(td, ROWS, ROWS, mkruns(td, ROWS))
        eq(rc, 0, line)
        for s in ("listed=5", "pass=5", "fail=0", "skip=0", "extra=0", "burst=5", "verdict=OK"):
            if s not in line:
                raise AssertionError(f"{s} not in {line}")


@test
def gate_without_burst_rows_keeps_the_sustained_verdict():
    """the same verdicts with an empty burst list: W-04.r03 and W-02.9E1 fail (W7-A1c's 254/256 behaviour)"""
    with tempfile.TemporaryDirectory() as td:
        rc, line = gate(td, ROWS, [], mkruns(td, ROWS))
        eq(rc, 1, line)
        if "fail=2" not in line or "burst=0" not in line:
            raise AssertionError(line)


def set_col(key, col, status, msg="planted"):
    def m(rd):
        p = os.path.join(rd, key, "verdict.json")
        v = json.load(open(p))
        v["judges"][col] = [status, [msg] if status == "FAIL" else []]
        fails = sorted(j for j, x in v["judges"].items() if x[0] == "FAIL")
        v["fails"] = fails
        v["verdict"] = "PASS" if set(fails) == set(v["expect_fail"]) else "FAIL"
        v["as_wanted"] = v["verdict"] == "PASS"
        json.dump(v, open(p, "w"))
    return m


@test
def gate_red_on_a_burst_row_with_hygiene_or_bit_level_failure():
    """a burst row whose rc, ill or rej column fails, or whose bit-level judge fails (W-02: s0; W-04: c7), is red"""
    for key, col in (("W-04.r03.5N2.3M.p25", "rc"), ("W-06.r7.8O1.3M.p25", "ill"), ("W-07.8N1.3M.p25", "rej"),
                     ("W-02.9E1.3M.p25", "s0"), ("W-04.r03.5N2.3M.p25", "c7"), ("W-07.8N1.3M.p25", "ov")):
        with tempfile.TemporaryDirectory() as td:
            rc, line = gate(td, ROWS, ROWS, mkruns(td, ROWS, set_col(key, col, "FAIL")))
            if rc != 1 or "verdict=FAIL" not in line or key not in line:
                raise AssertionError(f"{key} {col}: rc={rc} {line}")


@test
def gate_red_on_a_burst_row_planted_red():
    """a burst row whose burst check is red (W-06.r7 with OVERRUN = 1 in result.json) turns the summary red even
    though its W3 verdict is PASS"""
    def m(rd):
        p = os.path.join(rd, "W-06.r7.8O1.3M.p25", "result.json")
        r = json.load(open(p))
        r["info"]["finish"]["overrun"] = 1
        json.dump(r, open(p, "w"))
    with tempfile.TemporaryDirectory() as td:
        rc, line = gate(td, ROWS, ROWS, mkruns(td, ROWS, m))
        if rc != 1 or "W-06.r7.8O1.3M.p25" not in line or "verdict=FAIL" not in line:
            raise AssertionError(line)


@test
def gate_red_on_planted_skip_and_missing_line_dump():
    """--plant-skip on a burst row: skip=1, red; a transmit burst row without its judge.vcd(.gz): red, not a skip"""
    with tempfile.TemporaryDirectory() as td:
        rc, line = gate(td, ROWS, ROWS, mkruns(td, ROWS), extra=("--plant-skip", "W-02.9E1.3M.p25"))
        if rc != 1 or "skip=1" not in line or "planted_skip=W-02.9E1.3M.p25" not in line:
            raise AssertionError(line)
    with tempfile.TemporaryDirectory() as td:
        rc, line = gate(td, ROWS, ROWS, mkruns(td, ROWS, lambda rd: os.remove(
            os.path.join(rd, "W-02.9E1.3M.p25", "judge.vcd.gz"))))
        if rc != 1 or "fail=1" not in line or "W-02.9E1.3M.p25" not in line:
            raise AssertionError(line)


@test
def gate_planted_burst_red_calibration():
    """--plant-burst-red KEY (run-gc.sh's gate calibration): a receive row (an extra popped word 0xFFFF) and a
    transmit row (one more pushed word never sent) each turn the summary red naming the row; an unlisted or
    sustained key is refused (red)"""
    for key in ("W-04.r03.5N2.3M.p25", "W-02.9E1.3M.p25"):
        with tempfile.TemporaryDirectory() as td:
            rc, line = gate(td, ROWS, ROWS, mkruns(td, ROWS), extra=("--plant-burst-red", key))
            if rc != 1 or "fail=1" not in line or f"fails={key}" not in line or f"planted_burst_red={key}" not in line:
                raise AssertionError(f"{key}: rc={rc} {line}")
    with tempfile.TemporaryDirectory() as td:
        rc, line = gate(td, ROWS, ROWS[1:], mkruns(td, ROWS), extra=("--plant-burst-red", ROWS[0]))
        if rc != 1 or "verdict=FAIL" not in line:
            raise AssertionError(line)


@test
def gate_sustained_judgement_recorded_not_gating():
    """a burst row whose W3 sustained judgement (n3 here) is red but whose burst check is green passes, and the
    receipt records n3 FAIL with the reason 'burst only'; a burst row with n3 PASS is still labelled burst only"""
    with tempfile.TemporaryDirectory() as td:
        rcpt = os.path.join(td, "receipt.tsv")
        rc, line = gate(td, ROWS, ROWS, mkruns(td, ROWS), extra=("--receipt", rcpt))
        eq(rc, 0, line)
        rows = {l.split("\t")[0]: l.rstrip("\n").split("\t") for l in open(rcpt) if not l.startswith("#")}
        hdr = [l for l in open(rcpt) if l.startswith("# key")][0].lstrip("# ").rstrip("\n").split("\t")
        r = dict(zip(hdr, rows["W-04.r03.5N2.3M.p25"]))
        eq((r["class"], r["gate"], r["burst_check"]), ("burst-only", "PASS", "PASS"), "W-04.r03")
        if "n3=FAIL" not in r["sustained_recorded"] or "burst only" not in r["reason"]:
            raise AssertionError(r)
        r = dict(zip(hdr, rows["W-06.r7.8O1.3M.p25"]))
        eq(r["class"], "burst-only", "W-06.r7 class")
        if "n3=PASS" not in r["sustained_recorded"]:
            raise AssertionError(r)


@test
def gate_red_when_burst_list_disagrees_with_the_derivation():
    """the gate derives the burst set from the listed UART rows (burstset.py) and is red when --burst lacks one"""
    with tempfile.TemporaryDirectory() as td:
        runs = mkruns(td, ROWS)
        lp = os.path.join(td, "list.txt")
        open(lp, "w").write("".join(f"{k} {k}\n" for k in ROWS))
        bp = os.path.join(td, "burst.txt")
        open(bp, "w").write("".join(f"{k} | x | burst only: test, isa 10.7.3\n" for k in ROWS[1:]))
        r = subprocess.run([sys.executable, "-I", os.path.join(IMPL, "gcsum.py"), "--list", lp, "--runs", runs,
                            "--burst", bp], capture_output=True, text=True, timeout=300)
        if r.returncode != 1 or "verdict=FAIL" not in r.stdout or "burst list" not in r.stdout:
            raise AssertionError(r.stdout[-400:])


# ------------------------------------------------------------------ W7-A1d rework (ruling W7-45, role 丁's W7-E4 cases)
GCLISTS = os.path.join(GC, "lists")


def committed_burst_lines(rows):
    """the committed lists/burst.txt lines of rows (the real reasons)"""
    out = []
    with open(os.path.join(GCLISTS, "burst.txt")) as f:
        for line in f:
            if line.split("|")[0].strip() in rows:
                out.append(line)
    return out


def gate_strict(td, rows, burst_lines, runs, impl=None, extra=()):
    """the gate as run-gc.sh runs it (derivation check on), with the given burst-list lines"""
    lp = os.path.join(td, "list.txt")
    with open(lp, "w") as f:
        f.write("".join(f"{k} {k}\n" for k in rows))
    bp = os.path.join(td, "burst.txt")
    with open(bp, "w") as f:
        f.write("# test burst list\n" + "".join(burst_lines))
    r = subprocess.run([sys.executable, "-I", os.path.join(impl or IMPL, "gcsum.py"), "--list", lp, "--runs", runs,
                        "--burst", bp, *extra], capture_output=True, text=True, timeout=300)
    return r.returncode, r.stdout + r.stderr


def edit_result(key, fn):
    def m(rd):
        p = os.path.join(rd, key, "result.json")
        r = json.load(open(p))
        fn(r["info"]["finish"])
        json.dump(r, open(p, "w"))
    return m


@test
def f1_overrun_is_flags_bit3():
    """W7-E4 R11 (FLAGS layout isa:10670, [3] OVERRUN): W-08.5N1.p25 (8 of 8) with FLAGS 32 -> 40 (FLAGS[3] = 1) and
    finish.overrun left 0, nothing missing: red. With finish.overrun 1 and FLAGS[3] 0: red (the two disagree).
    The unchanged runs (W-04.r03 FLAGS 40, overrun 1; W-08.5N1 FLAGS 32, overrun 0): green"""
    import gcburst as g
    key = "W-08.5N1.3M.p25"
    for what, fn in (("FLAGS[3] = 1, overrun field 0", lambda f: f.update(flags=f["flags"] | 8)),
                     ("FLAGS[3] = 0, overrun field 1", lambda f: f.update(overrun=1))):
        with tempfile.TemporaryDirectory() as td:
            rd = mkruns(td, [key], edit_result(key, fn))
            st, fnd, _ = g.burst_check(os.path.join(rd, key), key)
            if st != "FAIL" or not any("OVERRUN" in x or "FLAGS" in x for x in fnd):
                raise AssertionError(f"{what}: {st} {fnd[:3]}")
    for k in ("W-04.r03.5N2.3M.p25", "W-08.5N1.3M.p25", "W-07.8N1.3M.p25", "W-06.r7.8O1.3M.p25"):
        st, fnd, _ = g.burst_check(os.path.join(FIX, k), k)
        eq((st, fnd), ("PASS", []), k)
    with tempfile.TemporaryDirectory() as td:
        rd = mkruns(td, [key], edit_result(key, lambda f: f.pop("flags")))
        st, fnd, _ = g.burst_check(os.path.join(rd, key), key)
        eq(st, "FAIL", "FLAGS not read")


@test
def f2_reason_compared_with_the_derivation():
    """W7-E4 S13: the committed list with the U of W-06.r7.8O1.3M.p25 edited 99.2 -> 89.2 %: the gate is red; with the
    committed lines it is green and every receipt reason equals burstset's derivation"""
    with tempfile.TemporaryDirectory() as td:
        runs = mkruns(td, ROWS)
        lines = committed_burst_lines(ROWS)
        eq(len(lines), 5, "committed lines")
        rcpt = os.path.join(td, "r.tsv")
        rc, out = gate_strict(td, ROWS, lines, runs, extra=("--receipt", rcpt))
        eq(rc, 0, out[-300:])
        import burstset
        for l in open(rcpt):
            if l.startswith("#"):
                continue
            k, cls, reason = l.split("\t")[:3]
            eq(reason, burstset.reason(burstset.classify(k)), f"receipt reason of {k}")
        bad = [l.replace("99.2 %", "89.2 %") if l.startswith("W-06.r7.8O1.3M.p25") else l for l in lines]
        if bad == lines:
            raise AssertionError("edit did not apply")
        rc, out = gate_strict(td, ROWS, bad, runs)
        if rc != 1 or "verdict=FAIL" not in out or "W-06.r7.8O1.3M.p25" not in out:
            raise AssertionError(out[-400:])


@test
def f2_planted_derivation_g14_is_red():
    """W7-E4 S3: the gate run with a burstset whose G is 14 (keys unchanged, reasons 90.9 -> 91.1 % etc.) against the
    committed list: red"""
    with tempfile.TemporaryDirectory() as td:
        cp = os.path.join(td, "impl")
        os.makedirs(cp)
        for f in ("gcsum.py", "gcburst.py", "burstset.py", "gcplan.py"):
            shutil.copy(os.path.join(IMPL, f), cp)
        src = open(os.path.join(cp, "burstset.py")).read()
        new = src.replace("D_SPI, C_BYTES, G_GAP, FIFO_DEPTH = 8, 2, 12, 8", "D_SPI, C_BYTES, G_GAP, FIFO_DEPTH = 8, 2, 14, 8")
        if new == src:
            raise AssertionError("plant did not apply")
        open(os.path.join(cp, "burstset.py"), "w").write(new)
        runs = mkruns(td, ROWS)
        rc, out = gate_strict(td, ROWS, committed_burst_lines(ROWS), runs, impl=cp)
        if rc != 1 or "verdict=FAIL" not in out:
            raise AssertionError(out[-400:])


@test
def g6_kept_line_and_receipt_verified():
    """W7-E4 G6: a kept GC SUMMARY line and receipt are recomputed from the runs (--verify-line, --verify-receipt): the
    unedited pair verifies; the line with burst=5 edited to burst=0, or pass=5 to pass=4, and a receipt row edited
    (its gate PASS -> FAIL) are red"""
    with tempfile.TemporaryDirectory() as td:
        runs = mkruns(td, ROWS)
        lines = committed_burst_lines(ROWS)
        rcpt = os.path.join(td, "r.tsv")
        rc, out = gate_strict(td, ROWS, lines, runs, extra=("--receipt", rcpt))
        eq(rc, 0, out[-300:])
        kept = os.path.join(td, "gate.txt")
        open(kept, "w").write(out)
        rc, out2 = gate_strict(td, ROWS, lines, runs, extra=("--verify-line", kept, "--verify-receipt", rcpt))
        if rc != 0 or "GC VERIFY" not in out2:
            raise AssertionError(out2[-400:])
        for a, b in (("burst=5", "burst=0"), ("pass=5", "pass=4")):
            edited = os.path.join(td, "edited.txt")
            if a not in out:
                raise AssertionError(f"{a} not in {out}")
            open(edited, "w").write(out.replace(a, b))
            rc, out3 = gate_strict(td, ROWS, lines, runs, extra=("--verify-line", edited))
            if rc != 1 or "GC VERIFY" not in out3 or "verdict=FAIL" not in out3.split("GC VERIFY")[1]:
                raise AssertionError(f"{b}: rc={rc} {out3[-400:]}")
        er = os.path.join(td, "r-edited.tsv")
        txt = open(rcpt).read()
        e = txt.replace("\tPASS\tPASS\t", "\tPASS\tFAIL\t", 1)
        if e == txt:
            raise AssertionError("receipt edit did not apply")
        open(er, "w").write(e)
        rc, out4 = gate_strict(td, ROWS, lines, runs, extra=("--verify-receipt", er))
        if rc != 1 or "verdict=FAIL" not in out4.split("GC VERIFY")[-1]:
            raise AssertionError(out4[-400:])
        nol = os.path.join(td, "empty.txt")
        open(nol, "w").write("no summary here\n")
        rc, out5 = gate_strict(td, ROWS, lines, runs, extra=("--verify-line", nol))
        eq(rc, 1, "a kept file without a GC SUMMARY line")


def main():
    p = f = 0
    for fn in RESULTS:
        try:
            fn()
            print(f"PASS {fn.__name__}")
            p += 1
        except Exception as e:  # noqa: BLE001 - every failure is reported, none swallowed
            print(f"FAIL {fn.__name__}: {type(e).__name__}: {e}")
            traceback.print_exc(limit=2, file=sys.stdout)
            f += 1
    print(f"BURST-OFFLINE SUMMARY pass={p} fail={f} impl={IMPL}")
    return 0 if f == 0 and p > 0 else 1


if __name__ == "__main__":
    sys.exit(main())

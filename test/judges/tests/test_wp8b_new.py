"""Tests of the WP8b checks N1-N8 (W3 WP8b step B5; rules: docs/plans/w3-cal-ch2/BRIEF-CH2-WP8B-A.txt "The new
checks" with docs/plans/w3-cal-ch2/wp8b-a-rulings.txt; inputs: contract C1-C3 of BRIEF-CH2.txt and C6-C11).
These are the author's minimum examples, derived in the comments from the rules; the formal calibration inputs
come from channel 2 (B6). Every bad case asserts the finding's rule tag, so a check that reports nothing fails.
Run: PYTHONDONTWRITEBYTECODE=1 python3 test/judges/tests/test_wp8b_new.py
"""
import math
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import n1_uart_tx_period as n1  # noqa: E402
import n2_uart_stop2 as n2  # noqa: E402
import n3_uart_rx_words as n3  # noqa: E402
import n4_spi_cpol as n4  # noqa: E402
import n5_spi_sck as n5  # noqa: E402
import n6_i2c_sequence as n6  # noqa: E402
import n7_i2c_timeout as n7  # noqa: E402
import n8_uart_rate as n8  # noqa: E402
import vcd1  # noqa: E402


def wave(end, **ch):
    return vcd1.Wave({k: list(v) for k, v in ch.items()}, end)


def clean(ch):
    out = []
    for t, v in sorted(ch, key=lambda x: x[0]):
        if out and out[-1][0] == t:
            out[-1] = (t, v)
            if len(out) > 1 and out[-2][1] == v:
                out.pop()
        elif not out or out[-1][1] != v:
            out.append((t, v))
    return out


def has(findings, tag):
    return any(f.startswith(tag) for f in findings)


# ---------------------------------------------------------------- UART line generators

def nco_tx(code, clk, nframes, byte=0x55, n=8, parity="none", stop=1, t0_cyc=300, gaps=None):
    """A chip-like transmit line: bit boundary k at cycle ceil(t0 + k * code/256) (each edge within [0, 1) cycle
    after the ideal line, isa 7.3.2), back-to-back frames; gaps = {frame index: extra idle bits before it}
    (the firmware re-anchors there: the boundary counter restarts on the next whole cycle)."""
    P = code / 256
    cells = [0] + [(byte >> i) & 1 for i in range(n)]
    if parity != "none":
        ones = bin(byte & ((1 << n) - 1)).count("1")
        cells.append(ones & 1 if parity == "even" else 1 - (ones & 1))
    cells += [1] * stop
    ch = [(0, 1)]
    base, k = float(t0_cyc), 0
    starts = []
    for f in range(nframes):
        if gaps and f in gaps:
            base = math.ceil(base + k * P + gaps[f] * P)
            k = 0
        for i, c in enumerate(cells):
            t = clk * math.ceil(base + (k + i) * P)
            if i == 0:
                starts.append(t)
            if c != ch[-1][1]:
                ch.append((t, c))
        k += len(cells)
    end = clk * math.ceil(base + k * P) + 10 * clk
    return clean(ch), starts, end


def exact_tx(bit_ns, frames, t0=1000, n=8, parity="none", stop=1, gap_ns=None):
    """frames: [byte]; exact bit times (bit_ns may be fractional; edges rounded to whole ns); gap_ns[i] = idle ns
    after frame i."""
    ch = [(0, 1)]
    t = float(t0)
    starts = []
    for i, byte in enumerate(frames):
        cells = [0] + [(byte >> b) & 1 for b in range(n)]
        if parity != "none":
            ones = bin(byte & ((1 << n) - 1)).count("1")
            cells.append(ones & 1 if parity == "even" else 1 - (ones & 1))
        cells += [1] * stop
        starts.append(round(t))
        for c in cells:
            if c != ch[-1][1]:
                ch.append((round(t), c))
            t += bit_ns
        if gap_ns and i in gap_ns:
            t += gap_ns[i]
    return clean(ch), starts, round(t) + 5000


def uart_cfg(clk, baud=3000000, n=8, parity="none", stop=1, **kw):
    u = {"baud": baud, "data_bits": n, "parity": parity, "stop_bits": stop, "declared_tolerance_pct": 2.0}
    u.update(kw)
    return {"view": "judge", "clk_ns": clk, "protocol": "uart", "open_drain": [], "events": [], "rst_n_low": [],
            "uart": u}


X_TX = {20: 0.0234375, 25: 0.029296875}


def n1_case(code, clk, nframes=110, **kw):
    ch, starts, end = nco_tx(code, clk, nframes, **kw)
    seg = {"line": "uart_tx", "kind": "continuous", "start_ns": starts[0], "end_ns": end, "sign": "0", "bit_ns": 333.333}
    w = wave(end, uart_tx=ch, uart_tx__oe=[(0, 1)], uart_tx__out=ch)
    return w, uart_cfg(clk, direction="tx", x_tx_pct=X_TX[clk], segments=[seg])


class N1(unittest.TestCase):
    # isa 10.4.2 table: 50 MHz 0x10AB (+78 ppm) and 0x10AA (-156 ppm) green, 0x10AD (+547 ppm) and 0x10A8 red;
    # 40 MHz 0x0D55 and 0x0D56 green, 0x0D53 and 0x0D58 red; x_tx = 234.4 / 293.0 ppm
    def test_isa_calibration_pairs(self):
        for code, clk, ok in ((0x10AB, 20, True), (0x10AA, 20, True), (0x10AD, 20, False), (0x10A8, 20, False),
                              (0x0D55, 25, True), (0x0D56, 25, True), (0x0D53, 25, False), (0x0D58, 25, False)):
            w, c = n1_case(code, clk)
            f = n1.findings(w, c)
            if ok:
                self.assertEqual(f, [], f"0x{code:04X} at {clk} ns")
            else:
                self.assertTrue(has(f, "N1 period"), f"0x{code:04X} at {clk} ns: {f}")

    def test_codes_between_x_tx_and_one_lsb_more_are_red(self):
        # isa 10.4.2: "Codes between x_tx and x_tx + 1 LSB are also red, for example 0x10AC at +1.333 LSB"
        # (+312.5 ppm > 234.4); at 40 MHz 0x0D57 is +1.667 LSB = +488 ppm > 293
        for code, clk in ((0x10AC, 20), (0x0D57, 25)):
            w, c = n1_case(code, clk)
            self.assertTrue(has(n1.findings(w, c), "N1 period"), f"0x{code:04X}")

    def test_length_below_1024_bits_at_3M(self):
        w, c = n1_case(0x10AB, 20, nframes=102)          # m = 10*102 - 1 = 1019 bit periods < 1024 (ruling N1-2)
        self.assertTrue(has(n1.findings(w, c), "N1 length"))
        w, c = n1_case(0x10AB, 20, nframes=103)          # m = 1029 >= 1024
        self.assertEqual(n1.findings(w, c), [])

    def test_length_at_a_lower_rate_counts_cycles(self):
        # 1 Mbaud at 50 MHz: N = 50, N_3M = 16.67: m >= 1024 * 16.67 / 50 = 341.3 bit periods
        ch, starts, end = nco_tx(12800, 20, 34)          # P = 50.0 exactly, m = 339 bit periods: red
        seg = {"line": "uart_tx", "kind": "continuous", "start_ns": starts[0], "end_ns": end, "sign": "0", "bit_ns": 1000}
        c = uart_cfg(20, baud=1000000, direction="tx", x_tx_pct=X_TX[20], segments=[seg])
        self.assertTrue(has(n1.findings(wave(end, uart_tx=ch), c), "N1 length"))
        ch, starts, end = nco_tx(12800, 20, 35)          # m = 349 >= 341.3: green
        seg = dict(seg, start_ns=starts[0], end_ns=end)
        c["uart"]["segments"] = [seg]
        self.assertEqual(n1.findings(wave(end, uart_tx=ch), c), [])

    def test_idle_gap_inside_the_segment(self):
        # one idle bit inside the claimed segment; the mean period of the frames still fits, but the segment is not
        # continuous-phase (frames not back to back) -> red
        w, c = n1_case(0x10AB, 20, gaps={50: 1})
        self.assertTrue(has(n1.findings(w, c), "N1 continuity"))

    def test_jitter_one_edge_two_cycles_late(self):
        w, c = n1_case(0x10AB, 20)
        ch = list(w.changes("uart_tx"))
        t, v = ch[400]
        ch[400] = (t + 40, v)                            # 2 cycles late: |residual| > 1 cycle
        w2 = wave(w.end_time, uart_tx=ch)
        self.assertTrue(has(n1.findings(w2, c), "N1 jitter"))

    def test_quantized_edges_within_the_band(self):
        # every edge of an NCO line is within [0, 1) cycle after the ideal line; about the fitted line the
        # residuals stay within +-1 cycle (ruling N1-1): 0x10AB over 1100 bits
        w, c = n1_case(0x10AB, 20)
        self.assertEqual(n1.findings(w, c), [])

    def test_no_continuous_segment(self):
        w, c = n1_case(0x10AB, 20)
        c["uart"]["segments"][0]["kind"] = "sustained"
        self.assertTrue(has(n1.findings(w, c), "N1 segment"))

    def test_8e1_frames(self):
        ch, starts, end = nco_tx(0x10AB, 20, 100, byte=0x35, parity="even")   # 11-bit frames, 1100 bits
        seg = {"line": "uart_tx", "kind": "continuous", "start_ns": starts[0], "end_ns": end, "sign": "0", "bit_ns": 333.333}
        c = uart_cfg(20, parity="even", direction="tx", x_tx_pct=X_TX[20], segments=[seg])
        self.assertEqual(n1.findings(wave(end, uart_tx=ch), c), [])


class N2(unittest.TestCase):
    T = 1000                                            # 1 Mbaud, 50 cycles at 20 ns

    def frames2(self, next_offsets, n=8, parity="none", byte=0x00):
        """Frames of `byte` (last data bit 0, so the stop interval starts with a rise); frame i+1 starts
        next_offsets[i] ns after frame i."""
        T = self.T
        npar = 0 if parity == "none" else 1
        ch, t = [(0, 1)], 2000
        for off in list(next_offsets) + [None]:
            ch.append((t, 0))
            ch.append((t + (1 + n + npar) * T, 1))
            if off is None:
                break
            t += off
        return clean(ch), t + 20 * T

    def test_two_stop_bits_exact(self):
        self.assertEqual(self.check([11 * self.T]), [])

    def test_next_start_one_cycle_early_is_inside_the_allowance(self):
        # ruling N2-1: the line must be high over [s + 9T + 1 cycle, s + 11T - 1 cycle]; a fall at exactly
        # s + 11T - 1 cycle ends the high level at the end of that interval: green
        self.assertEqual(self.check([11 * self.T - 20]), [])

    def test_next_start_one_cycle_and_1_ns_early(self):
        self.assertTrue(has(self.check([11 * self.T - 21]), "N2"))

    def test_only_one_stop_bit(self):
        self.assertTrue(has(self.check([10 * self.T]), "N2"))

    def test_stop_rise_late(self):
        # the last data bit held 2 cycles into the stop interval: low at s + 9T + 1 cycle
        ch, end = self.frames2([11 * self.T])
        ch = [(t + 40 if (t, v) == (2000 + 9 * self.T, 1) else t, v) for t, v in ch]
        self.assertTrue(has(n2.findings(wave(end, uart_tx=ch), _n2cfg({})), "N2"))

    def test_stop_rise_one_cycle_late_is_inside_the_allowance(self):
        # ruling N2-1: a rise exactly at s + 9T + 1 cycle is inside the allowance at the start: green
        ch, end = self.frames2([11 * self.T])
        ch = [(t + 20 if (t, v) == (2000 + 9 * self.T, 1) else t, v) for t, v in ch]
        self.assertEqual(n2.findings(wave(end, uart_tx=ch), _n2cfg({})), [])

    def test_with_parity_bit(self):
        # 7E2: the stop interval starts after 1 + 7 + 1 bits
        self.assertEqual(self.check([11 * self.T], n=7, parity="even"), [])
        self.assertTrue(has(self.check([10 * self.T], n=7, parity="even"), "N2"))

    def test_one_stop_bit_format_not_judged(self):
        ch, end = self.frames2([10 * self.T])
        c = _n2cfg({})
        c["uart"]["stop_bits"] = 1
        self.assertEqual(n2.findings(wave(end, uart_tx=ch), c), [])

    def check(self, offs, n=8, parity="none"):
        ch, end = self.frames2(offs, n=n, parity=parity)
        return n2.findings(wave(end, uart_tx=ch), _n2cfg({"n": n, "parity": parity}))


def _n2cfg(kw):
    return uart_cfg(20, baud=1000000, n=kw.get("n", 8), parity=kw.get("parity", "none"), stop=2, direction="tx")


class N3(unittest.TestCase):
    def cfg(self, n, parity, frames, words):
        c = uart_cfg(25, baud=115200, n=n, parity=parity, direction="rx", overrun=0, frames=frames)
        c["rx_words"] = words
        return c

    def test_brief_example_e2(self):
        # 7O1 0x55 parity 1: four 1s + 1 = odd, PE 0 -> 0x55 << 1 | 1 << 8 = 0x1AA; the break: data 0, parity 0
        # (odd needs 1: PE 1), stop 0 (FE 1), all zero (BRK 1) -> 0xC001
        f = [{"start_ns": 5000, "data": "0x55", "parity_bit": 1, "stop_bit": 1},
             {"start_ns": 90100, "data": "0x00", "parity_bit": 0, "stop_bit": 0}]
        self.assertEqual(n3.findings(self.cfg(7, "odd", f, ["0x01AA", "0xC001"])), [])

    def test_fe_without_brk(self):
        # odd parity, data 0, parity bit 1 (correct, PE 0), stop 0: FE, not BRK (the parity bit is 1):
        # 0 | 0 | 1 << 9 | 1 << 14 = 0x4200
        f = [{"start_ns": 0, "data": "0x00", "parity_bit": 1, "stop_bit": 0}]
        self.assertEqual(n3.findings(self.cfg(8, "odd", f, ["0x4200"])), [])
        self.assertTrue(has(n3.findings(self.cfg(8, "odd", f, ["0xC200"])), "N3"))

    def test_nine_bit_positions(self):
        # 9E1 0x1FF: nine 1s, even parity bit 1, PE 0 -> 0x1FF << 1 | 1 << 10 = 0x7FE
        f = [{"start_ns": 0, "data": "0x1FF", "parity_bit": 1, "stop_bit": 1}]
        self.assertEqual(n3.findings(self.cfg(9, "even", f, ["0x07FE"])), [])
        self.assertTrue(has(n3.findings(self.cfg(9, "even", f, ["0x03FE"])), "N3"))

    def test_parity_none_and_pe(self):
        f = [{"start_ns": 0, "data": "0x15", "parity_bit": None, "stop_bit": 1}]
        self.assertEqual(n3.findings(self.cfg(5, "none", f, ["0x002A"])), [])
        # even parity, data 0x03 (two 1s) with parity bit 1: PE -> 1 | 0x03 << 1 | 1 << 9 = 0x207
        f = [{"start_ns": 0, "data": "0x03", "parity_bit": 1, "stop_bit": 1}]
        self.assertEqual(n3.findings(self.cfg(8, "even", f, ["0x0207"])), [])

    def test_count_and_order(self):
        f = [{"start_ns": 0, "data": "0x01", "parity_bit": None, "stop_bit": 1},
             {"start_ns": 100, "data": "0x02", "parity_bit": None, "stop_bit": 1}]
        self.assertTrue(has(n3.findings(self.cfg(8, "none", f, ["0x0002"])), "N3"))
        self.assertTrue(has(n3.findings(self.cfg(8, "none", f, ["0x0004", "0x0002"])), "N3"))
        self.assertTrue(has(n3.findings(self.cfg(8, "none", f, ["0x0002", "0x0004", "0x0000"])), "N3"))
        self.assertEqual(n3.findings(self.cfg(8, "none", f, ["0x0002", "0x0004"])), [])

    def test_missing_brk_expectation(self):
        # negative control of the sub-plan: a break word without BRK is red
        f = [{"start_ns": 0, "data": "0x00", "parity_bit": None, "stop_bit": 0}]
        self.assertEqual(n3.findings(self.cfg(8, "none", f, ["0xC000"])), [])
        self.assertTrue(has(n3.findings(self.cfg(8, "none", f, ["0x4000"])), "N3"))


# ---------------------------------------------------------------- SPI

def spi_lines(cpol, words_edges, clk=20, h=4, t_cs=1000, gaps=None, tail=None):
    """SCK and CS_n: CS falls at t_cs; then for every word w (edges[w] edges) edges every h cycles; between
    words a gap of gaps[w] cycles (default 2h + 5) measured from the last edge; CS rises tail cycles after the
    last edge (default h)."""
    sck, cs = [(0, cpol)], [(0, 1), (t_cs, 0)]
    t = t_cs + h * clk
    lvl = cpol
    for w, ne in enumerate(words_edges):
        for k in range(ne):
            lvl = 1 - lvl
            sck.append((t, lvl))
            if k + 1 < ne:
                t += h * clk
        t += (gaps[w] if gaps and w in gaps else 2 * h + 5) * clk
    t_last = sck[-1][0]
    cs.append((t_last + (tail if tail is not None else h) * clk, 1))
    return clean(sck), clean(cs), t_last + 50 * clk


def spi_cfg(cpol, clk=20, h=4, word_bits=8, cpha=0):
    return {"view": "judge", "clk_ns": clk, "protocol": "spi", "open_drain": [], "events": [], "rst_n_low": [],
            "spi": {"cpol": cpol, "cpha": cpha, "bit_order": "msb-first", "word_bits": word_bits,
                    "half_period_cycles": h}}


def spi_wave(sck, cs, end):
    return wave(end, spi_sck=sck, spi_cs_n=cs, spi_sck__oe=[(0, 1)], spi_sck__out=sck, spi_cs_n__oe=[(0, 1)],
                spi_cs_n__out=cs)


class N4(unittest.TestCase):
    def test_two_words_both_polarities(self):
        for cpol in (0, 1):
            sck, cs, end = spi_lines(cpol, [16, 16])
            self.assertEqual(n4.findings(spi_wave(sck, cs, end), spi_cfg(cpol)), [], f"cpol {cpol}")

    def test_inverted_cpol(self):
        sck, cs, end = spi_lines(1, [16])
        self.assertTrue(has(n4.findings(spi_wave(sck, cs, end), spi_cfg(0)), "N4"))

    def test_sck_wrong_while_cs_high(self):
        sck, cs, end = spi_lines(0, [16])
        sck = clean(sck + [(200, 1), (400, 0)])                 # CS high, SCK at 1 for a while
        self.assertTrue(has(n4.findings(spi_wave(sck, cs, end), spi_cfg(0)), "N4"))

    def test_wrong_level_only_between_two_words(self):
        # inside one CS-low interval, SCK leaves CPOL in the gap between word 1 and word 2 and returns: an odd edge
        # count at a gap (ruling N4-1: a gap must fall at a word boundary with SCK = CPOL)
        sck, cs, end = spi_lines(0, [16, 16])
        t16 = sck[16][0]
        sck = clean(sck + [(t16 + 6 * 20, 1), (t16 + 12 * 20, 0)])
        self.assertTrue(has(n4.findings(spi_wave(sck, cs, end), spi_cfg(0)), "N4"))

    def test_gap_inside_a_word(self):
        sck, cs, end = spi_lines(0, [8, 8])                     # the gap after 8 edges: not a word boundary (16)
        self.assertTrue(has(n4.findings(spi_wave(sck, cs, end), spi_cfg(0)), "N4"))

    def test_first_edge_at_the_cs_fall(self):
        # ruling N4-2: an SCK edge in the same ns as the CS fall is the first edge after the fall; it leaves CPOL
        sck = [(0, 0)] + [(1000 + 80 * k, (k + 1) % 2) for k in range(16)]
        cs = [(0, 1), (1000, 0), (1000 + 80 * 16, 1)]
        self.assertEqual(n4.findings(spi_wave(sck, cs, 3000), spi_cfg(0)), [])

    def test_cs_low_from_time_0(self):
        # no CS-high period before the first word: only the first-edge rule sees SCK starting at the wrong level
        sck = [(0, 1)] + [(1000 + 80 * k, k % 2) for k in range(16)]
        cs = [(0, 0), (1000 + 80 * 16, 1)]
        self.assertTrue(has(n4.findings(spi_wave(sck, cs, 3000), spi_cfg(0)), "N4 first edge"))
        sck = [(0, 0)] + [(1000 + 80 * k, (k + 1) % 2) for k in range(16)]
        self.assertEqual(n4.findings(spi_wave(sck, cs, 3000), spi_cfg(0)), [])

    def test_half_period_4_5(self):
        # P = 4.5: NCO half periods of 4 and 5 cycles inside a word are not word gaps (reading: a gap is longer
        # than ceil(h) cycles; see README-B5)
        sck, cs = [(0, 0)], [(0, 1), (1000, 0)]
        t, lvl = 1000 + 100, 0
        for k in range(16):
            lvl = 1 - lvl
            sck.append((t, lvl))
            t += (4 if k % 2 else 5) * 20
        cs.append((sck[-1][0] + 100, 1))
        self.assertEqual(n4.findings(spi_wave(clean(sck), cs, t + 1000), spi_cfg(0, h=4.5)), [])


class N5(unittest.TestCase):
    def test_four_cycles_green_three_red(self):
        for clk in (20, 25):
            sck, cs, end = spi_lines(0, [16, 16], clk=clk, h=4)
            f, rec = n5.findings(spi_wave(sck, cs, end), spi_cfg(0, clk=clk, h=4))
            self.assertEqual(f, [], f"clk {clk}")
            self.assertTrue(any("word gap" in r for r in rec), rec)
            sck, cs, end = spi_lines(0, [16], clk=clk, h=3)
            f, _ = n5.findings(spi_wave(sck, cs, end), spi_cfg(0, clk=clk, h=3))
            self.assertTrue(has(f, "N5 spacing"), f"clk {clk}: {f}")

    def test_partial_word(self):
        sck, cs, end = spi_lines(0, [15])
        f, _ = n5.findings(spi_wave(sck, cs, end), spi_cfg(0))
        self.assertTrue(has(f, "N5 partial"))

    def test_short_gap_between_words_is_green(self):
        sck, cs, end = spi_lines(0, [16, 16], gaps={0: 2})      # 2 cycles between word 1 and 2: reported only
        f, rec = n5.findings(spi_wave(sck, cs, end), spi_cfg(0))
        self.assertEqual(f, [])

    def test_sixteen_bit_words(self):
        sck, cs, end = spi_lines(1, [32])
        f, _ = n5.findings(spi_wave(sck, cs, end), spi_cfg(1, word_bits=16))
        self.assertEqual(f, [])
        f, _ = n5.findings(spi_wave(sck, cs, end), spi_cfg(1, word_bits=8))
        self.assertEqual(f, [])                                  # 32 edges = 2 words of 8 bits too
        sck, cs, end = spi_lines(1, [16])
        f, _ = n5.findings(spi_wave(sck, cs, end), spi_cfg(1, word_bits=16))
        self.assertTrue(has(f, "N5 partial"))

    def test_edge_at_cs_rise_counts(self):
        # ruling N5-1: an SCK edge in the same ns as the CS rise belongs to the interval
        sck, cs, end = spi_lines(0, [16], tail=0)
        f, _ = n5.findings(spi_wave(sck, cs, end), spi_cfg(0))
        self.assertEqual(f, [])


# ---------------------------------------------------------------- I2C sequence

HEAD = "start_ns\tend_ns\tdecoder\tclass\ttext\n"


def tsv(*rows):
    return HEAD + "".join("\t".join(map(str, r)) + "\n" for r in rows)


E4_ROWS = [(2000, 2000, "i2c", "start", "S"), (2600, 22600, "i2c", "address-write", "0x2A"),
           (22600, 25100, "i2c", "ack", "A"), (25100, 45100, "i2c", "data-write", "0x55"),
           (45100, 47600, "i2c", "ack", "A"), (49000, 49000, "i2c", "stop", "P")]
E4_SEQ = ["S", "AW:2A", "A", "DW:55", "A", "P"]


def i2c_cfg(seq, **kw):
    c = {"view": "judge", "clk_ns": 20, "protocol": "i2c", "open_drain": ["i2c_scl", "i2c_sda"], "events": [],
         "rst_n_low": [], "i2c": {"mode": "Fm", "role": "master", "configured_tlow_ns": 1500, "speed_hz": 400000,
                                  "expected_sequence": seq}}
    c["i2c"].update(kw)
    return c


class N6(unittest.TestCase):
    def test_brief_example_e4(self):
        self.assertEqual(n6.findings(tsv(*E4_ROWS), i2c_cfg(E4_SEQ)), [])

    def test_hex_text_as_number(self):
        rows = [r if r[3] != "address-write" else r[:4] + ("2a",) for r in E4_ROWS]
        self.assertEqual(n6.findings(tsv(*rows), i2c_cfg(E4_SEQ)), [])

    def test_rows_out_of_order_in_the_file(self):
        self.assertEqual(n6.findings(tsv(*reversed(E4_ROWS)), i2c_cfg(E4_SEQ)), [])

    def test_extra_start(self):
        rows = E4_ROWS[:1] + [(2100, 2100, "i2c", "start", "S")] + E4_ROWS[1:]
        self.assertTrue(has(n6.findings(tsv(*rows), i2c_cfg(E4_SEQ)), "N6"))

    def test_missing_sr(self):
        seq = ["S", "AW:2A", "A", "Sr", "AR:2A", "A", "DR:A5", "N", "P"]
        rows = [(0, 0, "i2c", "start", "S"), (10, 20, "i2c", "address-write", "0x2A"), (20, 30, "i2c", "ack", "A"),
                (50, 60, "i2c", "address-read", "0x2A"), (60, 70, "i2c", "ack", "A"), (70, 80, "i2c", "data-read", "0xA5"),
                (80, 90, "i2c", "nack", "N"), (95, 95, "i2c", "stop", "P")]
        self.assertTrue(has(n6.findings(tsv(*rows), i2c_cfg(seq)), "N6"))
        rows.insert(3, (40, 40, "i2c", "repeat-start", "Sr"))
        self.assertEqual(n6.findings(tsv(*rows), i2c_cfg(seq)), [])

    def test_ack_nack_swapped_and_rw_wrong(self):
        rows = [r if r[3] != "ack" or r[0] != 45100 else r[:3] + ("nack", "N") for r in E4_ROWS]
        self.assertTrue(has(n6.findings(tsv(*rows), i2c_cfg(E4_SEQ)), "N6"))
        rows = [r if r[3] != "address-write" else r[:3] + ("address-read", "0x2A") for r in E4_ROWS]
        self.assertTrue(has(n6.findings(tsv(*rows), i2c_cfg(E4_SEQ)), "N6"))

    def test_extra_stop_and_warning(self):
        rows = E4_ROWS + [(50000, 50000, "i2c", "stop", "P")]
        self.assertTrue(has(n6.findings(tsv(*rows), i2c_cfg(E4_SEQ)), "N6"))
        rows = E4_ROWS + [(30000, 30000, "i2c", "warnings", "Unknown")]
        self.assertTrue(has(n6.findings(tsv(*rows), i2c_cfg(E4_SEQ)), "N6 warning"))

    def test_other_classes_ignored(self):
        rows = E4_ROWS + [(3000, 3100, "i2c", "bit", "1")]
        self.assertEqual(n6.findings(tsv(*rows), i2c_cfg(E4_SEQ)), [])


# ---------------------------------------------------------------- I2C stretch timeout (clk 20, Fm, k_T 5)

Q = 46875 * 32                         # TR * 2^k_T cycles = 30 ms at 20 ns


def n7_case(stretch_cycles, abort_after=None, stop_after=False, drive_after=False, tr=46875, hold_before_ns=1500,
            continue_after=True):
    """The chip (master) pulls SCL at t_f = 10 us, releases it hold_before_ns later (the release edge t_r) while
    holding SDA low; the peer keeps the bus SCL low for stretch_cycles cycles after t_r. abort_after = cycles after
    t_r at which the chip releases SDA (the abort), or None. Without an abort the chip continues: it pulls SCL
    again 1 us after the bus SCL rise."""
    clk, t_f = 20, 10000
    t_r = t_f + hold_before_ns
    t_up = t_r + stretch_cycles * clk
    scl_pull = [(0, 0), (t_f, 1), (t_r, 0)]
    sda_pull = [(0, 0), (t_f - 1000, 1)]
    if abort_after is not None:
        sda_pull.append((t_r + abort_after * clk, 0))
        if drive_after:
            scl_pull.append((t_up + 2000, 1))
    elif continue_after:
        scl_pull.append((t_up + 1000, 1))
        scl_pull.append((t_up + 3000, 0))
        sda_pull.append((t_up + 4000, 0))
    bus_scl = [(0, 1), (t_f, 0), (t_up, 1)]
    bus_sda = [(0, 1), (t_f - 1000, 0)]
    if abort_after is not None:
        bus_sda.append((t_r + abort_after * clk, 1))
        if stop_after:
            bus_sda = bus_sda[:-1]
            bus_sda.append((t_up + 500, 1))                     # SDA rises after SCL is high: a STOP
    if drive_after:
        bus_scl.append((t_up + 2000, 0))
    end = max(t_up, t_r + (abort_after or 0) * clk) + 100000
    w = wave(end, i2c_scl=clean(bus_scl), i2c_sda=clean(bus_sda),
             i2c_scl__oe=clean(scl_pull), i2c_scl__out=[(0, 0)], i2c_sda__oe=clean(sda_pull), i2c_sda__out=[(0, 0)])
    return w, tr


def n7_cfg(expect, tr=46875, words=("0x402",)):
    c = i2c_cfg(["S"], timeout={"tr": tr, "k_t": 5, "c_f": 4, "expect": expect})
    c["rx_words"] = list(words)
    return c


class N7(unittest.TestCase):
    def test_abort_inside_window(self):
        for a in (0, 2, 4):                                    # [q, q + c_f]
            w, _ = n7_case(Q + 64, abort_after=Q + a)
            self.assertEqual(n7.findings(w, n7_cfg("abort")), [], f"abort at q + {a}")

    def test_abort_one_cycle_late_or_early(self):
        w, _ = n7_case(Q + 64, abort_after=Q + 5)
        self.assertTrue(has(n7.findings(w, n7_cfg("abort")), "N7 abort"))
        w, _ = n7_case(Q + 64, abort_after=Q - 1)
        self.assertTrue(has(n7.findings(w, n7_cfg("abort")), "N7"))

    def test_no_abort_after_a_long_stretch(self):
        w, _ = n7_case(Q + 64, abort_after=None, continue_after=False)
        self.assertTrue(has(n7.findings(w, n7_cfg("abort", words=())), "N7 abort"))

    def test_stop_after_abort_or_drive_after(self):
        w, _ = n7_case(Q + 64, abort_after=Q + 2, stop_after=True)
        self.assertTrue(has(n7.findings(w, n7_cfg("abort")), "N7 after"))
        w, _ = n7_case(Q + 64, abort_after=Q + 2, drive_after=True)
        self.assertTrue(has(n7.findings(w, n7_cfg("abort")), "N7 after"))

    def test_error_word(self):
        w, _ = n7_case(Q + 64, abort_after=Q + 2)
        self.assertTrue(has(n7.findings(w, n7_cfg("abort", words=("0x0A8",))), "N7 rx_words"))

    def test_short_stretch_completes(self):
        w, _ = n7_case(Q - 64)
        self.assertEqual(n7.findings(w, n7_cfg("complete", words=("0x0A8",))), [])
        self.assertTrue(has(n7.findings(w, n7_cfg("complete", words=("0x0A8", "0x402"))), "N7 rx_words"))
        self.assertTrue(has(n7.findings(w, n7_cfg("abort", words=("0x0A8",))), "N7 expect"))

    def test_undecidable_zone(self):
        # ruling N7-1/2: a bus SCL rise within 3 cycles of q, or between q and q + c_f: [q - 3, q + 4] -> red
        for s in (Q - 3, Q, Q + 2, Q + 4):
            w, _ = n7_case(s, abort_after=None)
            self.assertTrue(has(n7.findings(w, n7_cfg("complete", words=())), "N7 undecidable"), f"rise at q {s - Q:+d}")
        w, _ = n7_case(Q - 4)                                   # decidable: completes
        self.assertEqual(n7.findings(w, n7_cfg("complete", words=())), [])
        w, _ = n7_case(Q + 5, abort_after=None, continue_after=False)   # decidable: the abort is missing
        f = n7.findings(w, n7_cfg("abort", words=()))
        self.assertTrue(has(f, "N7 abort") and not has(f, "N7 undecidable"), f)

    def test_configured_tr(self):
        # ruling N7-3: TR = floor(t_TO f_clk / 2^k_T) = floor(30 ms * 50 MHz / 32) = 46875
        w, _ = n7_case(Q + 64, abort_after=Q + 2)
        self.assertTrue(has(n7.findings(w, n7_cfg("abort", tr=46876)), "N7 TR"))

    def test_smbus_window_from_the_scl_fall(self):
        # the chip holds SCL low 6 ms before releasing it: the abort comes 36 ms after the SCL fall -> red
        w, _ = n7_case(Q + 64, abort_after=Q + 2, hold_before_ns=6_000_000)
        self.assertTrue(has(n7.findings(w, n7_cfg("abort")), "N7 window"))

    def test_no_stretch_at_all(self):
        w = wave(100000, i2c_scl=[(0, 1), (10000, 0), (11500, 1)], i2c_sda=[(0, 1)],
                 i2c_scl__oe=[(0, 0), (10000, 1), (11500, 0)], i2c_scl__out=[(0, 0)], i2c_sda__oe=[(0, 0)],
                 i2c_sda__out=[(0, 0)])
        self.assertEqual(n7.findings(w, n7_cfg("complete", words=())), [])
        self.assertTrue(has(n7.findings(w, n7_cfg("abort", words=())), "N7 expect"))


# ---------------------------------------------------------------- N8

class N8(unittest.TestCase):
    def tx_case(self, nframes, clk=20, n=8, parity="none", claimed="sustained", kind="sustained", gap_at=None):
        code = 4267 if clk == 20 else 3413
        ch, starts, end = nco_tx(code, clk, nframes, n=n, parity=parity, gaps={gap_at: 1} if gap_at else None)
        seg = {"line": "uart_tx", "kind": kind, "start_ns": starts[0], "end_ns": end, "sign": "0", "bit_ns": 333.333}
        c = uart_cfg(clk, n=n, parity=parity, direction="tx", claimed_class=claimed, fifo_depth=8, segments=[seg])
        return wave(end, uart_tx=ch), c

    def test_load_formula(self):
        # isa 10.7.3: 8N1 tx at 50 MHz 43.7 %, rx 87.3 %; 9E1 at 40 MHz 90.9 % (burst)
        self.assertAlmostEqual(n8.load(3000000, 10, 2, 8, 20), 0.4365, places=4)
        self.assertAlmostEqual(n8.load(3000000, 10, 1, 8, 20), 0.873, places=3)
        self.assertAlmostEqual(n8.load(3000000, 12, 1, 8, 25), 0.909375, places=5)

    def test_tx_sustained_64_back_to_back(self):
        w, c = self.tx_case(64)
        self.assertEqual(n8.findings(w, c), [])

    def test_tx_sustained_63_frames(self):
        w, c = self.tx_case(63)
        self.assertTrue(has(n8.findings(w, c), "N8 sustained"))            # ruling N8-1

    def test_tx_sustained_one_frame_gap(self):
        w, c = self.tx_case(70, gap_at=30)
        self.assertTrue(has(n8.findings(w, c), "N8 sustained"))

    def test_class_claim(self):
        w, c = self.tx_case(64, claimed="burst")
        self.assertTrue(has(n8.findings(w, c), "N8 class"))
        # 9E1 at 40 MHz: U = 90.9 % > 0.9 -> burst; claimed sustained -> red
        w, c = self.tx_case(64, clk=25, n=9, parity="even")
        self.assertTrue(has(n8.findings(w, c), "N8 class"))

    def test_q2_packing_decides_the_class(self):
        # 8N1 tx at 40 MHz: q = 2 gives U = 54.6 % (sustained, isa 10.7.3); with q = 1 it would be 109 % (burst)
        w, c = self.tx_case(64, clk=25)
        self.assertEqual(n8.findings(w, c), [])

    def test_tx_burst_with_q2(self):
        # 5N1 tx at 40 MHz with a FIFO of 2: U = (3e6/7) * (64 * 6 + 12) / (2 * 2 * 40e6) = 106 % -> burst;
        # fifo_depth * q = 4 characters back to back
        for k, red in ((4, False), (3, True)):
            w, c = self.tx_case(k, clk=25, n=5, claimed="burst", kind="burst")
            c["uart"]["fifo_depth"] = 2
            self.assertEqual(has(n8.findings(w, c), "N8 burst"), red, k)

    def test_tx_start_two_cycles_late(self):
        # one frame start 2 cycles (40 ns) late: not b*T +- 1 cycle -> red
        w, c = self.tx_case(70)
        ch = w.changes("uart_tx")
        cut = [t for t, v in ch if v == 0][35 * 5]       # 0x55 8N1: 5 falls per frame -> the start of frame 35
        ch2 = [(t + 40 if t >= cut else t, v) for t, v in ch]
        self.assertTrue(has(n8.findings(wave(w.end_time + 40, uart_tx=ch2), c), "N8 sustained"))

    def test_tx_burst(self):
        # 9E1 at 40 MHz is burst: q = 1 for 9 data bits, fifo_depth * q = 8 characters back to back
        w, c = self.tx_case(8, clk=25, n=9, parity="even", claimed="burst", kind="burst")
        self.assertEqual(n8.findings(w, c), [])
        w, c = self.tx_case(7, clk=25, n=9, parity="even", claimed="burst", kind="burst")
        self.assertTrue(has(n8.findings(w, c), "N8 burst"))

    def rx_case(self, nframes, overrun, claimed, kind, n=8, clk=20):
        ch, starts, end = exact_tx(326, [0x55] * nframes, n=n)
        seg = {"line": "uart_rx", "kind": kind, "start_ns": starts[0], "end_ns": end, "sign": "+", "bit_ns": 326}
        c = uart_cfg(clk, n=n, direction="rx", claimed_class=claimed, fifo_depth=8, overrun=overrun, segments=[seg])
        return wave(end, uart_rx=ch), c

    def test_rx_sustained_and_overrun(self):
        w, c = self.rx_case(64, 0, "sustained", "sustained")           # 8N1 rx at 50 MHz: 87.3 % sustained
        self.assertEqual(n8.findings(w, c), [])
        w, c = self.rx_case(64, 1, "sustained", "sustained")
        self.assertTrue(has(n8.findings(w, c), "N8 sustained"))
        w, c = self.rx_case(60, 0, "sustained", "sustained")
        self.assertTrue(has(n8.findings(w, c), "N8 sustained"))

    def test_rx_burst(self):
        w, c = self.rx_case(8, 0, "burst", "burst", n=5)               # 5N1 rx at 50 MHz: 124.7 % burst
        self.assertEqual(n8.findings(w, c), [])
        w, c = self.rx_case(7, 0, "burst", "burst", n=5)
        self.assertTrue(has(n8.findings(w, c), "N8 burst"))
        w, c = self.rx_case(8, 1, "burst", "burst", n=5)
        self.assertTrue(has(n8.findings(w, c), "N8 burst"))

    def test_no_segment_of_the_claimed_kind(self):
        w, c = self.tx_case(64, kind="continuous")
        self.assertTrue(has(n8.findings(w, c), "N8 segment"))


if __name__ == "__main__":
    unittest.main()

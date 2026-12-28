"""Tests of the WP8b extensions of batch-1 checks (W3 WP8b step B5): check 1 (SPI lines, spi_miso__oe = 0), check 6
(script-derived events; ruling 6w-2: a CHIP_RESET is judged through rst_n_low only; every exemption reported),
check 7 (5 and 6 data bits, 2 stop bits with parity, segments with break and short-low frames per ruling 7w-1,
rule 7c on decode_bit_ns), check 8 (a stretch of tens of ms; the Sm design point 5.0/5.0 us; rulings 8w-1/2),
check 9 (SPI classes, UART error classes, break rows are warning rows per ruling 9w; 9w-2 order; C11 file).
Rules: docs/plans/w3-cal-ch2/BRIEF-CH2-WP8B-A.txt (1s, 6w, 7w, 7c, 8w, 9w) and wp8b-a-rulings.txt. Author's minimum
examples only. Run: PYTHONDONTWRITEBYTECODE=1 python3 test/judges/tests/test_wp8b_ext.py
"""
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "proto_model"))
import annot  # noqa: E402
import i2c_timing  # noqa: E402
import pads  # noqa: E402
import uart_dev  # noqa: E402
import vcd1  # noqa: E402
import views  # noqa: E402  (test/proto_model: the script-derived events of step B4)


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


# ---------------------------------------------------------------- check 1

def spi_view(miso_oe=None, drop=None, mosi_line=None):
    sck = [(0, 0), (1000, 1), (1080, 0)]
    cs = [(0, 1), (900, 0), (1200, 1)]
    mosi = [(0, 0), (950, 1)]
    ch = dict(spi_sck=sck, spi_sck__oe=[(0, 1)], spi_sck__out=sck, spi_cs_n=cs, spi_cs_n__oe=[(0, 1)], spi_cs_n__out=cs,
              spi_mosi=mosi_line or mosi, spi_mosi__oe=[(0, 1)], spi_mosi__out=mosi, spi_miso=[(0, 1), (1010, 0)],
              spi_miso__oe=miso_oe or [(0, 0)], spi_miso__out=[(0, 0)])
    if drop:
        ch.pop(drop)
    return wave(2000, **ch)


CFG1 = {"view": "judge", "clk_ns": 20, "protocol": "spi", "open_drain": []}


class Check1(unittest.TestCase):
    def test_complete_spi_view(self):
        vcd1.validate_view(spi_view(), CFG1)
        vcd1.validate_view(spi_view(), dict(CFG1, clk_ns=25))

    def test_miso_oe_set(self):
        with self.assertRaisesRegex(vcd1.VcdError, "spi_miso__oe"):
            vcd1.validate_view(spi_view(miso_oe=[(0, 0), (1500, 1)]), CFG1)

    def test_missing_pair(self):
        for d in ("spi_sck__out", "spi_cs_n__oe", "spi_miso__oe"):
            with self.assertRaises(vcd1.VcdError, msg=d):
                vcd1.validate_view(spi_view(drop=d), CFG1)

    def test_foreign_line_in_a_judge_view(self):
        # contract C6: "A judge view holds only the lines of its protocol and their pairs" (main session, B6: the
        # channel-2 case 1s/s1_r07 found that check 1 did not enforce it)
        w = spi_view()
        for extra in ({"uart_tx": [(0, 1)], "uart_tx__oe": [(0, 1)], "uart_tx__out": [(0, 1)]},
                      {"i2c_sda": [(0, 1)]}, {"clk": [(0, 0)]}):
            ch = {n: list(w.changes(n)) for n in w.names()}
            ch.update(extra)
            with self.assertRaisesRegex(vcd1.VcdError, "not a line of protocol spi", msg=str(sorted(extra))):
                vcd1.validate_view(wave(2000, **ch), CFG1)
        vcd1.validate_view(w, CFG1)
        # without a "protocol" (callers that build their own views: usb_model, test_b3) the line set is not judged
        ch = {n: list(w.changes(n)) for n in w.names()}
        ch["clk"] = [(0, 0)]
        vcd1.validate_view(wave(2000, **ch), {"view": "judge", "clk_ns": 20})

    def test_line_disagrees_with_the_chip(self):
        with self.assertRaisesRegex(vcd1.VcdError, "spi_mosi"):
            vcd1.validate_view(spi_view(mosi_line=[(0, 0), (960, 1)]), CFG1)

    def test_x_on_an_spi_line(self):
        text = ("$timescale 1ns $end\n$scope module j $end\n$var wire 1 ! spi_sck $end\n$upscope $end\n"
                "$enddefinitions $end\n#0\n$dumpvars\n0!\n$end\n#100\nx!\n")
        with self.assertRaises(vcd1.VcdError):
            vcd1.parse_text(text)


# ---------------------------------------------------------------- check 6

def toggling_pad(clk, cycles):
    """uio_0 driven, value changing at the given cycles."""
    out, v = [(0, 0)], 0
    for c in cycles:
        v = 1 - v
        out.append((c * clk, v))
    return wave(400 * clk, uio_oe_0=[(0, 1)], uio_out_0=out)


class Check6(unittest.TestCase):
    def test_chip_reset_event_is_not_an_op_window(self):
        # ruling 6w-2: CHIP_RESET is judged through rst_n_low; as an event it exempts nothing
        w = toggling_pad(20, [100, 101])
        self.assertNotEqual(pads.toggle_violations(w, 20, [{"cycle": 100, "op": "CHIP_RESET", "pads": []}], []), [])
        self.assertEqual(pads.toggle_violations(w, 20, [], [[99, 100]]), [])

    def test_exemptions_reported(self):
        self.assertTrue(hasattr(pads, "toggle_report"), "pads.toggle_report missing")
        w = toggling_pad(20, [100, 101])
        v, ex = pads.toggle_report(w, 20, [{"cycle": 100, "op": "XBAR", "pads": ["uio_0"]}], [])
        self.assertEqual(v, [])
        self.assertEqual(ex, [("uio_0", 101, "XBAR at cycle 100")])

    def test_cli_prints_the_exemption(self):
        w = toggling_pad(20, [100, 101])
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d)
            (p / "c.vcd").write_text(vcd1.to_vcd_text(w, module="pads"))
            (p / "c.cfg.json").write_text(json.dumps({"view": "pad", "clk_ns": 20, "rst_n_low": [],
                                                      "events": [{"cycle": 100, "op": "XBAR", "pads": ["uio_0"]}]}))
            r = subprocess.run([sys.executable, str(HERE.parent / "pads.py"), "toggle", str(p / "c.vcd"),
                                str(p / "c.cfg.json")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("exempt: uio_0 edge at cycle 101 (XBAR at cycle 100)", r.stdout)

    def test_script_derived_events(self):
        # the events of test/proto_model views.events from an OSEL write in cycle 100: a crossbar edge in 101 one
        # cycle after a firmware edge in 100 is exempt; the same pair one cycle outside the window (an edge in 103
        # after one in 102) is red
        text = "period 20\nop 100 wcfg 3 0x03 0x0002\nrun 400\n"
        ev = views.events(text, 20)
        self.assertEqual([e["op"] for e in ev], ["XBAR"])
        self.assertEqual(pads.toggle_violations(toggling_pad(20, [100, 101]), 20, ev, []), [])
        self.assertNotEqual(pads.toggle_violations(toggling_pad(20, [102, 103]), 20, ev, []), [])
        ev = views.events("period 20\nop 100 wcfg 3 0x03 0x00D0\nop 120 clear_latch\nrun 400\n", 20)
        self.assertEqual(ev[-1], {"cycle": 120, "op": "CLEAR_LATCH", "pads": ["uio_1"]})
        self.assertNotEqual(pads.toggle_violations(toggling_pad(20, [120, 121]), 20, ev, []), [])


# ---------------------------------------------------------------- check 7

def uart_line(bit_ns, frames, n=8, parity="none", stop=1, t0=1000, gap_bits=1):
    """frames: [(byte, kind)] with kind good | break | short_low; idle gap_bits between frames."""
    ch, t = [(0, 1)], float(t0)
    npar = 0 if parity == "none" else 1
    cells_n = 1 + n + npar + stop
    for byte, kind in frames:
        if kind == "good":
            cells = [0] + [(byte >> i) & 1 for i in range(n)]
            if npar:
                ones = bin(byte).count("1")
                cells.append(ones & 1 if parity == "even" else 1 - (ones & 1))
            cells += [1] * stop
            for c in cells:
                ch.append((round(t), c))
                t += bit_ns
        elif kind == "break":
            ch.append((round(t), 0))
            t += (cells_n + 1) * bit_ns
            ch.append((round(t), 1))
        elif kind == "short_low":
            ch.append((round(t), 0))
            ch.append((round(t + (1 + n + npar + 0.75) * bit_ns), 1))
            t += cells_n * bit_ns
        t += gap_bits * bit_ns
    return clean(ch), round(t)


def seg(t0, t1, bit_ns, sign):
    return {"line": "uart_rx", "kind": "stimulus", "start_ns": t0, "end_ns": t1, "sign": sign, "bit_ns": bit_ns}


def ucfg(baud, n=8, parity="none", stop=1, **kw):
    u = {"baud": baud, "data_bits": n, "parity": parity, "stop_bits": stop, "declared_tolerance_pct": 2.0}
    u.update(kw)
    return u


class Check7(unittest.TestCase):
    def setUp(self):
        for fn in ("segment_findings", "decode_bit_findings"):
            self.assertTrue(hasattr(uart_dev, fn), f"uart_dev.{fn} missing")

    def two_segments(self, b1, b2, frames1=None, frames2=None, **fmt):
        f1 = frames1 or [(0x55, "good"), (0xA3, "good")]
        f2 = frames2 or [(0x0F, "good"), (0xF0, "good")]
        l1, e1 = uart_line(b1, f1, t0=1000, **fmt)
        l2, e2 = uart_line(b2, f2, t0=e1 + 5000, **fmt)
        ch = clean(l1 + l2[1:])
        return ch, ucfg(3000000, direction="rx", segments=[seg(1000, e1, b1, "+"), seg(e1 + 5000, e2, b2, "-")], **fmt)

    def test_plus_and_minus_segments(self):
        ch, u = self.two_segments(326, 341)
        self.assertEqual(uart_dev.segment_findings(ch, u), [])

    def test_just_outside_in_one_segment(self):
        ch, u = self.two_segments(326, 340)                    # 340 ns = -1.96 %: red
        f = uart_dev.segment_findings(ch, u)
        self.assertTrue(f and all("segment" in x for x in f), f)

    def test_break_and_short_low_frames_are_skipped(self):
        # ruling 7w-1: frames without an internal edge are not judged; each segment keeps a good frame
        ch, u = self.two_segments(326, 341, frames1=[(0x55, "good"), (0, "break"), (0x3C, "good")],
                                  frames2=[(0, "short_low"), (0x81, "good")], parity="even")
        self.assertEqual(uart_dev.segment_findings(ch, u), [])

    def test_segment_without_a_good_frame(self):
        ch, u = self.two_segments(326, 341, frames2=[(0, "break"), (0, "short_low")])
        f = uart_dev.segment_findings(ch, u)
        self.assertTrue(any("no frame" in x for x in f), f)

    def test_five_and_six_data_bits(self):
        for n in (5, 6):
            ch, u = self.two_segments(326, 341, frames1=[(0x15, "good"), (0x0A, "good")], frames2=[(0x1F, "good")], n=n)
            self.assertEqual(uart_dev.segment_findings(ch, u), [], f"n {n}")
            ch, u = self.two_segments(326, 340, frames1=[(0x15, "good")], frames2=[(0x1F, "good")], n=n)
            self.assertNotEqual(uart_dev.segment_findings(ch, u), [], f"n {n}")

    def test_two_stop_bits_with_parity(self):
        ch, u = self.two_segments(326, 341, parity="odd", stop=2)
        self.assertEqual(uart_dev.segment_findings(ch, u), [])

    def test_lower_rates_table_values(self):
        # isa 10.5 table (isa:8873-8878): inside 1021/980, 8858/8510, 106293/102124; outside 1020, 8857, 106292
        for baud, plus, minus, out in ((1000000, 980, 1021, 1020), (115200, 8510, 8858, 8857), (9600, 102124, 106293, 106292)):
            l1, e1 = uart_line(plus, [(0x55, "good")])
            l2, e2 = uart_line(minus, [(0xAA, "good")], t0=e1 + 10 * plus)
            u = ucfg(baud, direction="rx", segments=[seg(1000, e1, plus, "+"), seg(e1 + 10 * plus, e2, minus, "-")])
            self.assertEqual(uart_dev.segment_findings(clean(l1 + l2[1:]), u), [], baud)
            l3, e3 = uart_line(out, [(0xAA, "good")], t0=e1 + 10 * plus)
            u["segments"][1]["end_ns"] = e3
            self.assertNotEqual(uart_dev.segment_findings(clean(l1 + l3[1:]), u), [], baud)

    def test_7c_decode_bit_ns(self):
        ok = ucfg(3000000, direction="tx", decode_bit_ns={"plus": 326, "minus": 341})
        self.assertEqual(uart_dev.decode_bit_findings(ok), [])
        for bad in ({"plus": 327, "minus": 341}, {"plus": 326, "minus": 340}, {"plus": 341, "minus": 326},
                    {"plus": 326}, {"minus": 341}):
            self.assertNotEqual(uart_dev.decode_bit_findings(dict(ok, decode_bit_ns=bad)), [], bad)
        self.assertNotEqual(uart_dev.decode_bit_findings({k: v for k, v in ok.items() if k != "decode_bit_ns"}), [])
        for baud, plus, minus in ((1000000, 980, 1021), (115200, 8510, 8858), (9600, 102124, 106293)):
            self.assertEqual(uart_dev.decode_bit_findings(ucfg(baud, direction="tx",
                                                               decode_bit_ns={"plus": plus, "minus": minus})), [])


# ---------------------------------------------------------------- check 8

def i2c_master_write(bytes_, tlow, thigh, clk, ack=True, stretch=None, t0=10000, hd=300):
    """Chip = master: START, bytes MSB first with the peer's ACK, STOP. stretch = (clock index, ns): the peer
    holds SCL low that long after the fall ending that clock (the master released SCL at tLOW). Times are put on
    the clk grid for the chip's own edges."""
    g = lambda x: clk * round(x / clk)  # noqa: E731
    scl_pull, sda_pull = [(0, 0)], [(0, 0)]
    bus_scl_low = []          # (from, to) intervals the peer holds SCL low
    peer_sda = []             # (from, to) intervals the peer pulls SDA (ACK)
    t = t0
    sda_pull.append((g(t), 1))                     # START
    t += 5000 if tlow >= 4000 else 700
    scl_pull.append((g(t), 1))
    nclk = 0
    for b in bytes_:
        for k in range(9):
            if k < 8:
                sda_pull.append((g(t + hd), 1 - ((b >> (7 - k)) & 1)))
            else:
                sda_pull.append((g(t + hd), 0))
            rel = t + tlow
            if stretch and stretch[0] == nclk:
                bus_scl_low.append((t, t + stretch[1]))
                up = t + stretch[1]
            else:
                up = rel
            if k == 8 and ack:
                peer_sda.append((t + hd, up + thigh + hd))      # the peer's ACK, until hd after the next fall
            scl_pull.append((g(rel), 0))
            scl_pull.append((g(up + thigh), 1))
            t = up + thigh
            nclk += 1
    sda_pull.append((g(t + hd), 1))
    scl_pull.append((g(t + tlow), 0))
    sda_pull.append((g(t + tlow + 5000), 0))
    end = t + tlow + 20000
    scl_pull, sda_pull = clean(scl_pull), clean(sda_pull)

    def bus(pull, extra):
        times = sorted({x for x, _ in pull} | {x for iv in extra for x in iv} | {0})
        out = []
        for x in times:
            low = any(a <= x < b for a, b in extra) or pull_at(pull, x)
            v = 0 if low else 1
            if not out or out[-1][1] != v:
                out.append((x, v))
        return out
    return wave(end, i2c_scl=bus(scl_pull, bus_scl_low), i2c_sda=bus(sda_pull, peer_sda),
                i2c_scl__oe=scl_pull, i2c_scl__out=[(0, 0)], i2c_sda__oe=sda_pull, i2c_sda__out=[(0, 0)])


def pull_at(pull, x):
    v = pull[0][1]
    for t, p in pull:
        if t <= x:
            v = p
    return v == 1


class Check8(unittest.TestCase):
    def test_fm_master_with_a_20_ms_peer_stretch(self):
        # ruling 8w-1: a stretched low is never a tLOW or tVD violation; 8w-2: setup after the stretch met
        w = i2c_master_write([0x54, 0x55], 1500, 1000, 20, stretch=(8, 20_000_000))
        f, _ = i2c_timing.check(w, "Fm", "master", 1500)
        self.assertEqual(f, [])

    def test_sm_design_point_both_clocks(self):
        # isa:9433: tLOW / tHIGH = 5.0 / 5.0 us (100 kHz example)
        for clk in (20, 25):
            w = i2c_master_write([0x54, 0x55], 5000, 5000, clk)
            f, _ = i2c_timing.check(w, "Sm", "master", 5000)
            self.assertEqual(f, [], f"clk {clk}")

    def test_slave_setup_after_its_own_stretch(self):
        # chip = slave (Sm). The master's SCL falls at fall_k = 10000 + k * (tLOW + tHIGH); in the ACK clock (k = 8)
        # the chip stretches: it holds SCL from fall_8 to rel = fall_8 + 30 us and pulls SDA (its ACK) `before` ns
        # before it releases SCL. Bound after a stretch: tr(max) + tSU;DAT = 1250 ns (isa 10.9.1; ruling 8w-2):
        # 1000 ns before -> red, 1300 ns before -> green.
        tlow, thigh = 5000, 5000
        fall = [10000 + k * (tlow + thigh) for k in range(9)]
        rel = fall[8] + 30000
        for before, red in ((1000, True), (1300, False)):
            scl = [(0, 1), (fall[0], 0)]
            for k in range(9):
                rise = fall[k] + tlow if k < 8 else rel
                scl += [(rise, 1), (rise + thigh, 0)]
            sda = [(0, 1), (9000, 0)]                              # START at 9000 (SCL high)
            for k in range(8):
                sda.append((fall[k] + 300, (0x54 >> (7 - k)) & 1))  # the master's address bits
            sda += [(fall[8] + 300, 1), (rel - before, 0), (rel + thigh + 300, 1)]
            chip_sda = [(0, 0), (rel - before, 1), (rel + thigh + 300, 0)]
            w = wave(rel + 50000, i2c_scl=clean(scl), i2c_sda=clean(sda), i2c_scl__oe=[(0, 0), (fall[8], 1), (rel, 0)],
                     i2c_scl__out=[(0, 0)], i2c_sda__oe=chip_sda, i2c_sda__out=[(0, 0)])
            f, _ = i2c_timing.check(w, "Sm", "slave", 5000)
            self.assertEqual(any(x.startswith("tSU;DAT") for x in f), red, f"{before} ns: {f}")


# ---------------------------------------------------------------- check 9

HEAD = "start_ns\tend_ns\tdecoder\tclass\ttext\n"


def tsv(*rows):
    return HEAD + "".join("\t".join(map(str, r)) + "\n" for r in rows)


class Check9(unittest.TestCase):
    def test_break_rows_are_warning_rows(self):
        for cls in ("rx-break", "tx-break"):
            t = tsv((10, 90, "uart", "rx-data", "55"), (100, 300, "uart", cls, "Break condition"))
            self.assertEqual(annot.compare_text(t, [0x55], ["rx-data"]),
                             [f"warning row at 100 ns: uart {cls} Break condition"])

    def test_uart_error_classes(self):
        t = tsv((10, 90, "uart", "rx-data", "55"), (95, 99, "uart", "rx-warnings", "Frame error"),
                (91, 92, "uart", "rx-parity-err", "Parity error"))
        self.assertEqual(len(annot.compare_text(t, [0x55], ["rx-data"])), 2)

    def test_spi_classes(self):
        t = tsv((10, 90, "spi", "mosi-data", "55"), (10, 90, "spi", "miso-data", "AA"), (100, 190, "spi", "mosi-data", "0x0F"))
        self.assertEqual(annot.compare_text(t, [0x55, 0x0F], ["mosi-data"]), [])
        self.assertEqual(annot.compare_text(t, [0xAA], ["miso-data"]), [])
        t2 = t + "120\t121\tspi\twarning\tsomething\n"
        self.assertEqual(annot.compare_text(t2, [0x55, 0x0F], ["mosi-data"]), ["warning row at 120 ns: spi warning something"])

    def test_equal_start_rows_order_by_class(self):
        # ruling 9w-2: rows with equal start_ns order by (start_ns, class): miso-data before mosi-data
        t = tsv((100, 190, "spi", "mosi-data", "55"), (100, 190, "spi", "miso-data", "AA"))
        self.assertEqual(annot.compare_text(t, [0xAA, 0x55], ["miso-data", "mosi-data"]), [])

    def test_c11_expected_payload_file(self):
        self.assertTrue(hasattr(annot, "compare_case"), "annot.compare_case missing")
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d)
            (p / "w9.tsv").write_text(tsv((10, 90, "spi", "mosi-data", "55")))
            (p / "w9.expected.txt").write_text("0x55\n")
            (p / "other.expected.txt").write_text("0x56\n")
            cfg = {"payload_classes": ["mosi-data"], "expected_payload_file": "w9.expected.txt"}
            self.assertEqual(annot.compare_case(p / "w9", cfg), [])
            cfg["expected_payload_file"] = "other.expected.txt"
            self.assertEqual(annot.compare_case(p / "w9", cfg), ["payload 0: got 0x55, expected 0x56"])


if __name__ == "__main__":
    unittest.main()

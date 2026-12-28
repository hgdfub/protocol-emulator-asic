"""Tests of check N12, SPI CS held under KEEP (W3 WP8b ruling Q14; rule: docs/plans/w3-cal-ch2/BRIEF-CH2-WP8B-A2.txt
"N12" with the rulings N12-1 and N12-2 of docs/plans/w3-cal-ch2/wp8b-a-rulings.txt; input: contract C12
"spi.transfers" of the same addendum, C1-C3 of BRIEF-CH2.txt).
These are the author's minimum examples, derived in the comments from the rule; the formal calibration inputs come
from channel 2 (cases/N12). Every bad case asserts the finding's rule tag, so a check that reports nothing fails.
Run: PYTHONDONTWRITEBYTECODE=1 python3 test/judges/tests/test_n12_spi_keep.py
"""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import n12_spi_keep as n12  # noqa: E402
import vcd1  # noqa: E402


def has(findings, tag):
    return any(f.startswith(tag) for f in findings)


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


class Bus:
    """SCK and CS_n of a sequence of SPI transfers, CPOL 0, h cycles per half period.
    add(n_edges, keep): the transfer's first edge comes h cycles after its CS fall, or, after a KEEP transfer,
    `pause` cycles after the previous transfer's last edge (CS not touched); a keep = 0 transfer releases CS h cycles
    after its last edge, and the next one falls `idle` cycles after that release."""

    def __init__(self, clk=20, h=4, t0=1000, pause=40, idle=10):
        self.clk, self.h, self.pause, self.idle = clk, h, pause, idle
        self.sck, self.cs = [(0, 0)], [(0, 1)]
        self.t = t0                       # time of the next CS fall (or of the request after a KEEP transfer)
        self.held = False
        self.lvl = 0
        self.transfers = []

    def add(self, n_edges, keep):
        c, h = self.clk, self.h
        if self.held:
            start = self.t                                 # request time: the first edge is due
            first = self.t
        else:
            start = self.t
            self.cs.append((start, 0))
            first = start + h * c
        t = first
        for k in range(n_edges):
            self.lvl = 1 - self.lvl
            self.sck.append((t, self.lvl))
            if k + 1 < n_edges:
                t += h * c
        end = t
        self.transfers.append({"start_ns": start, "end_ns": end, "keep": keep})
        if keep:
            self.held = True
            self.t = end + self.pause * c
        else:
            self.held = False
            self.cs.append((end + h * c, 1))
            self.t = end + (h + self.idle) * c
        return self

    def wave(self, extra_cs=(), tail=50):
        end = max(t for t, _ in self.sck + self.cs + list(extra_cs)) + tail * self.clk
        sck, cs = clean(self.sck), clean(self.cs + list(extra_cs))
        return vcd1.Wave({"spi_sck": sck, "spi_cs_n": cs, "spi_sck__oe": [(0, 1)], "spi_sck__out": sck,
                          "spi_cs_n__oe": [(0, 1)], "spi_cs_n__out": cs}, end)

    def cfg(self, transfers=None):
        return {"view": "judge", "clk_ns": self.clk, "protocol": "spi", "open_drain": [], "events": [],
                "rst_n_low": [],
                "spi": {"cpol": 0, "cpha": 0, "bit_order": "msb-first", "word_bits": 8, "half_period_cycles": self.h,
                        "transfers": self.transfers if transfers is None else transfers}}


W = 16      # edges of one 8-bit word


class Good(unittest.TestCase):
    def test_keep_then_release_both_clocks(self):
        # the W-09 / W-10 shape: a KEEP transfer of 4 words, then a transfer without KEEP; one CS-low interval
        for clk in (20, 25):
            b = Bus(clk=clk).add(4 * W, 1).add(4 * W, 0)
            self.assertEqual(n12.findings(b.wave(), b.cfg()), [], f"clk {clk}")

    def test_two_transfers_without_keep(self):
        b = Bus().add(W, 0).add(W, 0)
        self.assertEqual(n12.findings(b.wave(), b.cfg()), [])

    def test_three_transfers_keep_keep_release(self):
        b = Bus().add(W, 1).add(2 * W, 1).add(W, 0)
        self.assertEqual(n12.findings(b.wave(), b.cfg()), [])

    def test_final_keep_transfer_open_at_the_end(self):
        # ruling N12-1: the last transfer has keep = 1 and no successor: no release rule; its CS-low interval is still
        # open at the end of the waveform and counts as one interval (2 transfers - 1 kept with a successor... here
        # the first is keep = 0: 2 intervals, the second open)
        b = Bus().add(W, 0).add(W, 1)
        self.assertEqual(n12.findings(b.wave(), b.cfg()), [])

    def test_release_in_the_same_ns_as_the_last_edge(self):
        # keep = 0: "CS_n is 1 at some time between its end_ns and ..." - a closed interval, CS may rise at end_ns
        b = Bus(h=4).add(W, 0)
        b.cs[-1] = (b.transfers[0]["end_ns"], 1)
        self.assertEqual(n12.findings(b.wave(), b.cfg()), [])

    def test_request_before_the_previous_end(self):
        # C12: a transfer after a KEEP transfer starts at the host's request time; when the host asked early (the
        # words were already in the FIFO) start_ns lies before the previous end_ns. The rule reads end_ns and the
        # waveform, not start_ns
        b = Bus().add(W, 1).add(W, 0)
        tr = [dict(x) for x in b.transfers]
        tr[1]["start_ns"] = tr[0]["start_ns"] + 100
        self.assertEqual(n12.findings(b.wave(), b.cfg(tr)), [])

    def test_no_transfer_no_cs(self):
        b = Bus()
        self.assertEqual(n12.findings(b.wave(tail=100), b.cfg([])), [])


class Bad(unittest.TestCase):
    def test_keep_but_released_between(self):
        # keep = 1, but CS rises 2 cycles after the last edge and falls again before the next transfer
        for clk in (20, 25):
            b = Bus(clk=clk).add(4 * W, 1).add(4 * W, 0)
            e = b.transfers[0]["end_ns"]
            f = n12.findings(b.wave(extra_cs=[(e + 2 * clk, 1), (e + 20 * clk, 0)]), b.cfg())
            self.assertTrue(has(f, "N12 keep"), f"clk {clk}: {f}")
            self.assertTrue(has(f, "N12 count"), f"clk {clk}: {f}")

    def test_keep_with_a_one_clock_pulse(self):
        # the naive miss: CS rises and falls again within one clock between two KEEP transfers; CS is 0 at end_ns and
        # at the next first edge, and only the pulse in between breaks the rule
        b = Bus().add(W, 1).add(W, 1).add(W, 0)
        e = b.transfers[0]["end_ns"]
        f = n12.findings(b.wave(extra_cs=[(e + 200, 1), (e + 220, 0)]), b.cfg())
        self.assertTrue(has(f, "N12 keep"), f)

    def test_keep_released_at_the_next_first_edge(self):
        # "stays 0 ... through the first SCK edge of the next transfer": a rise in that very ns is a violation
        b = Bus().add(W, 1).add(W, 0)
        nxt = b.transfers[1]["start_ns"]                   # the first edge of transfer 2 (request = due time)
        f = n12.findings(b.wave(extra_cs=[(nxt, 1)]), b.cfg())
        self.assertTrue(has(f, "N12 keep"), f)

    def test_keep_released_at_its_own_last_edge(self):
        b = Bus().add(W, 1).add(W, 0)
        e = b.transfers[0]["end_ns"]
        f = n12.findings(b.wave(extra_cs=[(e, 1), (e + 400, 0)]), b.cfg())
        self.assertTrue(has(f, "N12 keep"), f)

    def test_no_release_without_keep(self):
        # keep = 0 but CS stays low into the next transfer (the inverted KEEP of B11's spi-keepinv, in one half)
        b = Bus().add(W, 0).add(W, 0)
        cs = [(0, 1), (b.transfers[0]["start_ns"], 0), (b.transfers[1]["end_ns"] + 80, 1)]
        b.cs = cs
        f = n12.findings(b.wave(), b.cfg())
        self.assertTrue(has(f, "N12 release"), f)
        self.assertTrue(has(f, "N12 count"), f)

    def test_last_transfer_never_released(self):
        # keep = 0 and no successor: CS must be 1 at some time up to the end of the waveform
        b = Bus().add(W, 0)
        b.cs = [(0, 1), (b.transfers[0]["start_ns"], 0)]
        f = n12.findings(b.wave(), b.cfg())
        self.assertTrue(has(f, "N12 release"), f)

    def test_extra_cs_interval_only_the_count(self):
        # an extra CS-low pulse after the last transfer's release: the per-transfer rules hold (CS was 1 after the end),
        # only the interval count sees it
        b = Bus().add(W, 1).add(W, 0)
        e = b.transfers[1]["end_ns"]
        f = n12.findings(b.wave(extra_cs=[(e + 1000, 0), (e + 1200, 1)]), b.cfg())
        self.assertTrue(has(f, "N12 count"), f)
        self.assertFalse(has(f, "N12 keep") or has(f, "N12 release"), f)

    def test_next_transfer_missing(self):
        # the contract names a successor, the waveform has no SCK edge after the first transfer
        b = Bus().add(W, 1)
        tr = b.transfers + [{"start_ns": b.transfers[0]["end_ns"] + 800, "end_ns": b.transfers[0]["end_ns"] + 2000,
                             "keep": 0}]
        f = n12.findings(b.wave(), b.cfg(tr))
        self.assertTrue(has(f, "N12 transfer"), f)

    def test_contract_errors(self):
        b = Bus().add(W, 1).add(W, 0)
        good = b.transfers
        for bad in ([{**good[0], "keep": 2}, good[1]],
                    [{**good[0], "keep": True}, good[1]],
                    [good[1], good[0]],                                       # end_ns not increasing
                    [{**good[0], "start_ns": good[0]["end_ns"] + 1}, good[1]],  # start after its own end
                    [{"start_ns": 0, "end_ns": 10}],                           # keep missing
                    [{**good[0], "extra": 1}, good[1]]):
            f = n12.findings(b.wave(), b.cfg(bad))
            self.assertTrue(has(f, "N12 contract"), f"{bad}: {f}")
        c = b.cfg()
        del c["spi"]["transfers"]
        self.assertTrue(has(n12.findings(b.wave(), c), "N12 contract"))


if __name__ == "__main__":
    unittest.main()

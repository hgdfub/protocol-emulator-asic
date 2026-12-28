#!/usr/bin/env python3
"""Tests of the pure functions of test/usb_model/u4.py, the U4 sweep driver (W3-U step U4: CLKREC_ADV, SE0_MIN and
the post-EOP path on the model; docs/plans/2026-11-14-w3u-subplan.md row U4). The expected values are derived in
the comments from the rules (isa 2.15.3 NCO_CTL layout, 6.10.1 line states, 6.11, 6.13.2; tools/modelrun README
script format), not from running the module.
Run: PYTHONDONTWRITEBYTECODE=1 python3 test/usb_model/tests/test_u4.py
     U4_IMPL=test/usb_model/tests/stubs python3 ... runs the same tests against the stub (the red run).
"""
import os
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
if os.environ.get("U4_IMPL"):
    sys.path.insert(0, os.environ["U4_IMPL"])
import u4  # noqa: E402

SRC = """; header
.config NCO_PER_L, 0x2155
.config NCO_CTL,   0x0070             ; CLKREC_ADV 7
.config PKT_CFG,   22
"""
# J = (D+ 0, D- 1), K = (D+ 1, D- 0), SE0 = (0, 0) (isa 6.10.1). A token-like line: J idle, K at 1000, J at 1667,
# K at 2333, SE0 from 3000 (D+ falls; D- already 0), J at 4333 (D- rises), then idle
EV = {"uio_in_0": [(0, 0), (1000, 1), (1667, 0), (2333, 1), (3000, 0)],
      "uio_in_1": [(0, 1), (1000, 0), (1667, 1), (2333, 0), (4333, 1)]}


class Config(unittest.TestCase):
    def test_clkrec_adv_field(self):
        # NCO_CTL [7:4] = CLKREC_ADV (isa 2.15.3); the other bits are kept
        out = u4.with_clkrec_adv(SRC, 3)
        self.assertIn(".config NCO_CTL,   0x0030", out)
        self.assertEqual(out.replace("0x0030", "0x0070"), SRC)
        self.assertIn("0x00F1", u4.with_clkrec_adv(SRC.replace("0x0070", "0x0071"), 15))
        self.assertIn("0x0000", u4.with_clkrec_adv(SRC, 0))

    def test_clkrec_adv_refusals(self):
        for bad in (lambda: u4.with_clkrec_adv(SRC, 16), lambda: u4.with_clkrec_adv(SRC, -1),
                    lambda: u4.with_clkrec_adv(SRC.replace("NCO_CTL", "NCO_CTX"), 1),
                    lambda: u4.with_clkrec_adv(SRC + ".config NCO_CTL, 0x0060\n", 1)):
            with self.assertRaises(ValueError):
                bad()


class DeliveredConfig(unittest.TestCase):
    """The delivered firmware's clock-recovery advance (owner's A2 approval 2026-11-15, decisions
    docs/plans/2026-11-15-a2-decisions.md item C1): CLKREC_ADV = NCO_CTL [7:4] (isa 2.15.3) is 1 at both clocks,
    read from fw/usb/usb_device.s as the harness assembles it for each clock (cases.source_for_clock)."""

    def test_clkrec_adv_is_1_at_both_clocks(self):
        import re
        import cases
        text = (HERE.parent.parent.parent / "fw" / "usb" / "usb_device.s").read_text()
        for period in (20, 25):
            src = cases.source_for_clock(text, period)
            vals = re.findall(r"^\s*\.config\s+NCO_CTL\s*,\s*0x([0-9A-Fa-f]+)", src, re.M)
            self.assertEqual(len(vals), 1, f"clk {period} ns: .config NCO_CTL lines {vals}")
            self.assertEqual((int(vals[0], 16) >> 4) & 0xF, 1, f"clk {period} ns: NCO_CTL 0x{vals[0]}")


class Line(unittest.TestCase):
    def test_transitions_and_se0(self):
        self.assertEqual(u4.jk_transitions(EV), [(1000, "JK"), (1667, "KJ"), (2333, "JK")])
        self.assertEqual(u4.se0_intervals(EV), [(3000, 4333)])

    def test_skew_of_the_judge_stimulus_is_zero(self):
        self.assertEqual(u4.pair_skews(EV), [0, 0, 0])

    def test_skew_measured_on_split_transitions(self):
        # D- 30 ns after D+ on every J<->K transition: J->K passes SE1 (1, 1), K->J passes SE0 (0, 0) for 30 ns; the
        # EOP's SE0 (1333 ns) is not a transition (an intermediate state of half a bit or more never is)
        ev = u4.skew_events(EV, 30)
        self.assertEqual(ev["uio_in_0"], EV["uio_in_0"])
        self.assertEqual(ev["uio_in_1"], [(0, 1), (1030, 0), (1697, 1), (2363, 0), (4333, 1)])
        self.assertEqual(u4.pair_skews(ev), [30, 30, 30])
        self.assertEqual(u4.jk_transitions(ev), [])
        self.assertEqual(u4.se0_intervals(ev), [(1667, 1697), (3000, 4333)])

    def test_skew_late_d_plus(self):
        ev = u4.skew_events(EV, 30, late="uio_in_0")
        self.assertEqual(ev["uio_in_0"], [(0, 0), (1030, 1), (1697, 0), (2363, 1), (3000, 0)])
        self.assertEqual(u4.pair_skews(ev), [30, 30, 30])

    def test_skew_on_one_transition_only(self):
        # an SE0 glitch of w ns inside a packet: D- rises w ns after D+ falls at one K->J transition
        ev = u4.skew_events(EV, 200, only=[1667])
        self.assertEqual(ev["uio_in_1"], [(0, 1), (1000, 0), (1867, 1), (2333, 0), (4333, 1)])
        self.assertEqual(u4.se0_intervals(ev), [(1667, 1867), (3000, 4333)])

    def test_skew_that_crosses_the_next_change_is_refused(self):
        with self.assertRaises(ValueError):
            u4.skew_events(EV, 700)

    def test_se0_width(self):
        # the EOP's SE0 from 3000 ns shortened to 450 ns: D- rises at 3450
        ev = u4.set_se0_width(EV, 3000, 450)
        self.assertEqual(ev["uio_in_1"][-1], (3450, 1))
        self.assertEqual(ev["uio_in_0"], EV["uio_in_0"])
        self.assertEqual(u4.se0_intervals(ev), [(3000, 3450)])
        with self.assertRaises(ValueError):
            u4.set_se0_width(EV, 2999, 450)              # no SE0 starts there

    def test_shift(self):
        ev = u4.shift_events(EV, 7)
        self.assertEqual(ev["uio_in_0"][:2], [(0, 0), (1007, 1)])
        self.assertEqual(ev["uio_in_1"][-1], (4340, 1))


class Script(unittest.TestCase):
    TEXT = ("# c\nperiod 20\nload 256 0 x.hex\nop 300 wcfg 0 0x06 0x0070\nop 400 start 0\npad 0 uio_in_0 0\n"
            "pad 0 uio_in_1 1\npad 1000 uio_in_0 1\npad 1000 uio_in_1 0\npad 1667 uio_in_0 0\npad 1667 uio_in_1 1\n"
            "run 500\n")

    def test_round_trip(self):
        ev = u4.script_events(self.TEXT)
        self.assertEqual(ev, {"uio_in_0": [(0, 0), (1000, 1), (1667, 0)], "uio_in_1": [(0, 1), (1000, 0), (1667, 1)]})
        self.assertEqual(u4.with_events(self.TEXT, ev), self.TEXT)

    def test_with_events_replaces_the_pads(self):
        ev = u4.skew_events(u4.script_events(self.TEXT), 20)
        t = u4.with_events(self.TEXT, ev)
        self.assertIn("pad 1020 uio_in_1 0\n", t)
        self.assertNotIn("pad 1000 uio_in_1 0\n", t)
        self.assertTrue(t.endswith("run 500\n"))

    def test_truncate(self):
        # run N: cycles 0..N-1; pad events at or after N * period and OPs at or after N cannot be in the script
        t = u4.truncate(self.TEXT, 70, 20)
        self.assertIn("run 70\n", t)
        self.assertIn("pad 1000 uio_in_0 1\n", t)
        self.assertNotIn("pad 1667", t)
        t = u4.truncate(self.TEXT, 50, 20)
        self.assertNotIn("pad 1000", t)
        self.assertNotIn("run 500", t)
        t = u4.truncate(self.TEXT, 350, 20)
        self.assertIn("op 300 wcfg", t)
        self.assertNotIn("op 400", t)
        t = u4.truncate(self.TEXT, 300, 20)               # an OP in cycle n itself is outside cycles 0..n-1
        self.assertNotIn("op 300", t)
        self.assertIn("pad 1667 uio_in_0 0\n", t)


class Trace(unittest.TestCase):
    # state at cycle counter N: the word in DOUT in cycle N and its PC (isa 8.9.2 "address of the word in DOUT");
    # the WAIT (0x5330 at 0x0F) waits, retires in 103 (met), then 4 one-cycle words, the CTL PKT_TX_START (0xD1C0
    # at 0x15) in 108
    STATES = ([(n, {"core0.PC": 0x0F, "core0.DOUT": 0x5330}) for n in range(100, 104)]
              + [(104, {"core0.PC": 0x11, "core0.DOUT": 0x1111}), (105, {"core0.PC": 0x12, "core0.DOUT": 0x2222}),
                 (106, {"core0.PC": 0x13, "core0.DOUT": 0x3333}), (107, {"core0.PC": 0x14, "core0.DOUT": 0x4444}),
                 (108, {"core0.PC": 0x15, "core0.DOUT": 0xD1C0}), (109, {"core0.PC": 0x16, "core0.DOUT": 0x5555})])

    def test_path(self):
        p = u4.post_eop_path(self.STATES, 0x5330, {0xD1C0})
        self.assertEqual((p["d"], p["ctl"], p["cycles"]), (103, 108, 6))
        self.assertEqual(p["pcs"], [0x0F, 0x11, 0x12, 0x13, 0x14, 0x15])

    def test_path_with_a_stall_and_a_second_wait(self):
        # a one-cycle stall of the word at 0x12 (two states with the same PC and DOUT) counts as a cycle; a WAIT
        # word seen earlier in the window and left before is not the anchor: the last WAIT retire before the CTL is
        st = ([(98, {"core0.PC": 0x0F, "core0.DOUT": 0x5330}), (99, {"core0.PC": 0x09, "core0.DOUT": 0x0909})]
              + self.STATES[:6] + [(106, {"core0.PC": 0x12, "core0.DOUT": 0x2222})]
              + [(n + 1, s) for n, s in self.STATES[6:]])
        p = u4.post_eop_path(st, 0x5330, {0xD1C0})
        self.assertEqual((p["d"], p["ctl"], p["cycles"]), (103, 109, 7))
        self.assertEqual(p["pcs"], [0x0F, 0x11, 0x12, 0x12, 0x13, 0x14, 0x15])

    def test_no_ctl(self):
        self.assertIsNone(u4.post_eop_path(self.STATES[:5], 0x5330, {0xD1C0}))


class Nco(unittest.TestCase):
    # isa 6.11 with the NCO rule of 2.6: sum = ACC + 256, a tick iff sum >= p, then ACC <- sum - p; a re-phase in
    # cycle d sets ACC(d+1) <- min(p // 2 + 256 * ADV, p - 256) and does not suppress a tick in d itself.
    # p = 0x2155 (8533), ADV 7: re-phase value 4266 + 1792 = 6058
    def test_ticks_and_rephase(self):
        p = 0x2155
        st = [(10, {"core0.ACC": 8200}), (11, {"core0.ACC": 8456}), (12, {"core0.ACC": 179}),
              (13, {"core0.ACC": 6058}), (14, {"core0.ACC": 6314}), (15, {"core0.ACC": 6058}), (16, {"core0.ACC": 6314})]
        rows = u4.nco_trace(st, p, 7)
        self.assertEqual([(r["N"], r["tick"], r["rephase"]) for r in rows],
                         [(10, False, False), (11, True, False), (12, False, True), (13, False, False),
                          (14, False, True), (15, False, False)])
        # 11: 8456 + 256 = 8712 >= 8533: a tick, ACC(12) = 179 (normal); 12: normal would be 435, got 6058: a
        # re-phase; 14: normal 6570, got 6058: a re-phase; the last state has no successor and no row
        self.assertEqual(rows[1]["next_normal"], 179)

    def test_rephase_with_a_tick_in_the_same_cycle(self):
        # a tick in cycle d is not suppressed by the re-phase in d: tick True and rephase True in one row
        p = 0x2155
        rows = u4.nco_trace([(5, {"core0.ACC": 8400}), (6, {"core0.ACC": 6058})], p, 7)
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["tick"], rows[0]["rephase"], rows[0]["next_normal"]), (True, True, 123))

    def test_tick_at_equality_and_rephase_equal_to_normal(self):
        # 8277 + 256 = 8533 = p: a tick (sum >= p), ACC(N+1) = 0; 5802 + 256 = 6058 = the re-phase value: the next
        # ACC is what the normal update gives, so it is not counted as a re-phase
        rows = u4.nco_trace([(1, {"core0.ACC": 8277}), (2, {"core0.ACC": 0}), (3, {"core0.ACC": 5802}),
                             (4, {"core0.ACC": 6058})], 0x2155, 7)
        self.assertEqual([(r["tick"], r["next_normal"], r["rephase"]) for r in rows],
                         [(True, 0, False), (False, 256, False), (False, 6058, False)])

    def test_rephase_value_clamped(self):
        # ADV 15 at p = 0x1AAB (6827): 3413 + 3840 = 7253 > p - 256 = 6571: ACC(d+1) = 6571
        rows = u4.nco_trace([(1, {"core0.ACC": 100}), (2, {"core0.ACC": 6571})], 0x1AAB, 15)
        self.assertEqual([r["rephase"] for r in rows], [True])
        rows = u4.nco_trace([(1, {"core0.ACC": 100}), (2, {"core0.ACC": 7253})], 0x1AAB, 15)
        self.assertEqual([r["rephase"] for r in rows], [False])


class Search(unittest.TestCase):
    # limit_search(f, hi, coarse, fine): f(s) True = no loss at skew s. Coarse steps from 0 up to the first failing
    # coarse point, then fine steps up from the last passing coarse point: (limit = the last s before the first
    # failure, first failure, the points evaluated in order); every coarse point must pass for the limit to count
    def test_coarse_then_fine(self):
        calls = []

        def f(s):
            calls.append(s)
            return s < 106
        lim, first, pts = u4.limit_search(f, 460, 8, 2)
        self.assertEqual((lim, first), (104, 106))
        self.assertEqual(pts, calls)
        self.assertEqual(pts[:15], [0, 8, 16, 24, 32, 40, 48, 56, 64, 72, 80, 88, 96, 104, 112])
        self.assertEqual(pts[15:], [106])                 # 104 passed at the coarse step: the fine search starts at 106

    def test_fine_from_the_last_pass(self):
        lim, first, pts = u4.limit_search(lambda s: s < 101, 460, 8, 2)
        self.assertEqual((lim, first), (100, 102))
        self.assertEqual(pts[-3:], [98, 100, 102])

    def test_no_failure_up_to_the_cap(self):
        lim, first, pts = u4.limit_search(lambda s: True, 40, 8, 2)
        self.assertEqual((lim, first, pts), (40, None, [0, 8, 16, 24, 32, 40]))

    def test_cap_not_on_the_coarse_grid(self):
        lim, first, pts = u4.limit_search(lambda s: True, 30, 8, 2)
        self.assertEqual((lim, first), (30, None))
        self.assertEqual(pts, [0, 8, 16, 24, 30])

    def test_failure_at_zero(self):
        self.assertEqual(u4.limit_search(lambda s: False, 460, 8, 2), (None, 0, [0]))


class Ticks(unittest.TestCase):
    P = 0x2155

    def st(self, acc, rxb, rb, stf):
        return {"core0.ACC": acc, "core0.RXBIT": rxb, "core0.RX_BITS": rb, "core0.STUFF_CNT": stf, "core0.PIDREG": 0}

    def test_tick_rows(self):
        # ticks at 11 (8456 + 256 >= 8533) and 13 (8300 + 256), a re-phase in 13 as well (ACC(14) = 6058); the row
        # carries the line state V of its cycle and the decoder state after it (N + 1)
        states = [(10, self.st(8200, 0, 3, 0)), (11, self.st(8456, 0, 3, 0)), (12, self.st(179, 1, 4, 1)),
                  (13, self.st(8300, 1, 4, 1)), (14, self.st(6058, 0, 5, 0))]
        rows = u4.tick_rows(states, self.P, 7, {10: "K", 11: "K", 12: "J", 13: "J", 14: "J"})
        self.assertEqual(rows, [{"N": 11, "rephase": False, "V": "K", "RXBIT": 1, "RX_BITS": 4, "STUFF_CNT": 1},
                                {"N": 13, "rephase": True, "V": "J", "RXBIT": 0, "RX_BITS": 5, "STUFF_CNT": 0}])

    def test_first_divergence(self):
        a = [{"N": 1, "V": "K", "RX_BITS": 4}, {"N": 30, "V": "J", "RX_BITS": 5}, {"N": 60, "V": "J", "RX_BITS": 6}]
        b = [{"N": 2, "V": "K", "RX_BITS": 4}, {"N": 31, "V": "J", "RX_BITS": 5}, {"N": 40, "V": "J", "RX_BITS": 6}]
        self.assertIsNone(u4.first_divergence(a, b, ("V", "RX_BITS")))
        b[2] = {"N": 40, "V": "SE0", "RX_BITS": 5}
        self.assertEqual(u4.first_divergence(a, b, ("V", "RX_BITS")), 2)
        self.assertEqual(u4.first_divergence(a, b[:2], ("V", "RX_BITS")), 2)   # one list ends: diverges there


class Ranges(unittest.TestCase):
    def test_contiguous_range_around_a_reference(self):
        vals = [-3, -2, -1, 0, 1, 2, 3]
        self.assertEqual(u4.pass_range(vals, [False, True, True, True, True, False, True], 0), (-2, 1))
        self.assertEqual(u4.pass_range(vals, [True] * 7, 0), (-3, 3))
        self.assertIsNone(u4.pass_range(vals, [True, True, True, False, True, True, True], 0))

    def test_sweep_summary(self):
        # rows of (width, verdict per phase): a single change from all-no to all-yes with one mixed width between
        rows = [{"w": 10, "nak": [False] * 4}, {"w": 12, "nak": [False] * 4}, {"w": 14, "nak": [True, False, True, False]},
                {"w": 16, "nak": [True] * 4}, {"w": 18, "nak": [True] * 4}]
        self.assertEqual(u4.sweep_summary(rows), {"all_from": 16, "none_upto": 12, "all_upto": None, "none_from": None,
                                                  "mixed": [14], "changes": 1})
        rows2 = [dict(r, nak=[not x for x in r["nak"]]) for r in rows]
        self.assertEqual(u4.sweep_summary(rows2), {"all_from": None, "none_upto": None, "all_upto": 12,
                                                   "none_from": 16, "mixed": [14], "changes": 1})
        # all-yes, all-no, all-yes: two changes (reported, not smoothed)
        rows3 = [{"w": 1, "nak": [True]}, {"w": 2, "nak": [False]}, {"w": 3, "nak": [True]}]
        self.assertEqual(u4.sweep_summary(rows3), {"all_from": 3, "none_upto": None, "all_upto": 1, "none_from": None,
                                                   "mixed": [], "changes": 2})
        self.assertEqual(u4.sweep_summary([]), {"all_from": None, "none_upto": None, "all_upto": None,
                                                "none_from": None, "mixed": [], "changes": 0})

    def test_fail_band(self):
        # the band = the widths below the final all-false region (the EOP) with at least one false phase
        rows = [{"w": w, "nak": n} for w, n in ((0, [True] * 4), (2, [True, False, True, True]), (4, [False] * 4),
                                                (6, [True] * 4), (8, [True] * 4), (10, [False, True, True, True]),
                                                (12, [False] * 4), (14, [False] * 4))]
        self.assertEqual(u4.fail_band(rows), {"first_fail": 2, "last_fail": 4, "all_fail": [4], "eop_from": 10,
                                              "n_fail": 2})
        clean = [{"w": w, "nak": [True] * 4} for w in (0, 2)] + [{"w": 4, "nak": [False] * 4}]
        self.assertEqual(u4.fail_band(clean), {"first_fail": None, "last_fail": None, "all_fail": [], "eop_from": 4,
                                               "n_fail": 0})

    def test_runs(self):
        self.assertEqual(u4.runs([0, 1, 2, 3, 5, 6, 9]), [(0, 3), (5, 6), (9, 9)])
        self.assertEqual(u4.runs([]), [])


if __name__ == "__main__":
    unittest.main()

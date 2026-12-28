"""Tests for test/judges/pads.py: the open-drain check (W3 plan WP5b-0 item 5; design v1 Appendix B "开漏推高":
`!(od && oe && out)` every cycle) and the pin toggle-rate check (item 6; isa.md §10.10, frozen at A1 with the
closed exemption list of S21). Pad view, one sample per cycle (contract C2a, C3).
Author's minimum examples only; the formal calibration inputs come from channel 2.
Run: PYTHONDONTWRITEBYTECODE=1 python3 test/judges/tests/test_pads.py
"""
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import pads  # noqa: E402
import vcd1  # noqa: E402

CLK = 20


def wave(end_cycle, **sig):
    """sig: name -> list of (cycle, value), first at cycle 0."""
    return vcd1.Wave({n: [(c * CLK, v) for c, v in ch] for n, ch in sig.items()}, end_cycle * CLK)


def quiet_uio(j):
    return {f"uio_in_{j}": [(0, 1)], f"uio_out_{j}": [(0, 0)], f"uio_oe_{j}": [(0, 0)]}


class OpenDrain(unittest.TestCase):
    def test_pull_low_and_release_ok(self):
        w = wave(10, uio_in_2=[(0, 1)], uio_out_2=[(0, 0)], uio_oe_2=[(0, 0), (3, 1), (6, 0)])
        self.assertEqual(pads.open_drain_violations(w, CLK, ["uio_2"]), [])

    def test_driven_high_one_cycle(self):
        w = wave(10, uio_in_2=[(0, 1)], uio_out_2=[(0, 0), (4, 1), (5, 0)], uio_oe_2=[(0, 0), (3, 1), (6, 0)])
        self.assertEqual(pads.open_drain_violations(w, CLK, ["uio_2"]), [("uio_2", 4)])

    def test_push_pull_pad_not_checked(self):
        w = wave(10, uio_in_2=[(0, 1)], uio_out_2=[(0, 1)], uio_oe_2=[(0, 1)])
        self.assertEqual(pads.open_drain_violations(w, CLK, []), [])
        self.assertEqual(pads.open_drain_violations(w, CLK, ["uio_2"]), [("uio_2", 0)])

    def test_every_cycle_of_a_long_violation_reported_once_per_interval(self):
        w = wave(10, uio_in_2=[(0, 1)], uio_out_2=[(0, 1)], uio_oe_2=[(0, 0), (2, 1), (7, 0), (8, 1)])
        self.assertEqual(pads.open_drain_violations(w, CLK, ["uio_2"]), [("uio_2", 2), ("uio_2", 8)])


class Toggle(unittest.TestCase):
    def base(self, **extra):
        sig = {f"uo_out_{k}": [(0, 0)] for k in range(7)}
        for j in range(8):
            sig.update(quiet_uio(j))
        sig.update(extra)
        return wave(40, **sig)

    def test_two_cycle_spacing_ok(self):
        w = self.base(uo_out_3=[(0, 0), (4, 1), (6, 0), (8, 1)])
        self.assertEqual(pads.toggle_violations(w, CLK, events=[], rst_low=[]), [])

    def test_one_cycle_spacing_red(self):
        w = self.base(uo_out_3=[(0, 0), (4, 1), (5, 0)])
        self.assertEqual(pads.toggle_violations(w, CLK, events=[], rst_low=[]), [("uo_out_3", 5, 1)])

    def test_uio_pair_edge_through_oe(self):
        # an open-drain pad toggles through OE: (oe, out) pair changes count as edges
        w = self.base(uio_oe_5=[(0, 0), (10, 1), (11, 0)])
        self.assertEqual(pads.toggle_violations(w, CLK, events=[], rst_low=[]), [("uio_5", 11, 1)])

    def test_uio_in_is_not_a_chip_edge(self):
        w = self.base(uio_in_5=[(0, 1), (10, 0), (11, 1)])
        self.assertEqual(pads.toggle_violations(w, CLK, events=[], rst_low=[]), [])

    def test_op_exempts_h_plus_1_and_2_only(self):
        # firmware edge at 9; OP in cycle 9 takes effect at 10: edges at 10 and 11 are not counted
        w = self.base(uo_out_1=[(0, 0), (9, 1), (10, 0), (11, 1)])
        ev = [{"cycle": 9, "op": "XBAR", "pads": []}]
        self.assertEqual(pads.toggle_violations(w, CLK, events=ev, rst_low=[]), [])

    def test_edge_in_op_cycle_counted(self):
        # the OP's own cycle h holds no edge the OP causes: an edge at h, 1 after a firmware edge, is red
        w = self.base(uo_out_1=[(0, 0), (8, 1), (9, 0)])
        ev = [{"cycle": 9, "op": "MODE", "pads": []}]
        self.assertEqual(pads.toggle_violations(w, CLK, events=ev, rst_low=[]), [("uo_out_1", 9, 1)])

    def test_edge_at_h_plus_3_counted(self):
        w = self.base(uo_out_1=[(0, 0), (12, 1), (13, 0)])
        ev = [{"cycle": 9, "op": "VPIN_OD", "pads": []}]
        self.assertEqual(pads.toggle_violations(w, CLK, events=ev, rst_low=[]), [("uo_out_1", 13, 1)])

    def test_listen_port_window_is_p_plus_2_and_3(self):
        ev = [{"cycle": 9, "op": "LISTEN_PORT", "pads": []}]
        ok = self.base(uo_out_1=[(0, 0), (11, 1), (12, 0)])
        self.assertEqual(pads.toggle_violations(ok, CLK, events=ev, rst_low=[]), [])
        red = self.base(uo_out_1=[(0, 0), (9, 1), (10, 0)])
        self.assertEqual(pads.toggle_violations(red, CLK, events=ev, rst_low=[]), [("uo_out_1", 10, 1)])

    def test_chip_reset_exempts_low_cycles_and_two_after(self):
        # rst_n low in cycles 5-6: edges at 5..8 are not counted; 10 and 11 are, and are 1 apart
        w = self.base(uo_out_2=[(0, 0), (5, 1), (6, 0), (7, 1), (8, 0), (10, 1), (11, 0)])
        self.assertEqual(pads.toggle_violations(w, CLK, events=[], rst_low=[[5, 6]]), [("uo_out_2", 11, 1)])

    def test_exempt_edge_is_still_the_previous_edge(self):
        # reading of isa.md §10.10 adopted after channel-2 case 6/r10 ("Every pad value is held for at least 2
        # cycles", :9440): an exempt edge is not judged itself, but the next edge is judged against it.
        # (The first version of this test expected the opposite reading, "dropped before spacing".)
        w = self.base(uo_out_2=[(0, 0), (10, 1), (11, 0)])
        ev = [{"cycle": 9, "op": "XBAR", "pads": []}]
        self.assertEqual(pads.toggle_violations(w, CLK, events=ev, rst_low=[]), [])
        w = self.base(uo_out_2=[(0, 0), (11, 1), (12, 0), (14, 1)])
        self.assertEqual(pads.toggle_violations(w, CLK, events=ev, rst_low=[]), [("uo_out_2", 12, 1)])

    def test_clear_latch_exempts_only_listed_pads(self):
        w = self.base(uo_out_4=[(0, 0), (9, 1), (10, 0)], uo_out_5=[(0, 0), (9, 1), (10, 0)])
        ev = [{"cycle": 9, "op": "CLEAR_LATCH", "pads": ["uo_out_4"]}]
        self.assertEqual(pads.toggle_violations(w, CLK, events=ev, rst_low=[]), [("uo_out_5", 10, 1)])

    def test_unknown_op_rejected(self):
        w = self.base()
        with self.assertRaises(ValueError):
            pads.toggle_violations(w, CLK, events=[{"cycle": 1, "op": "NOPE", "pads": []}], rst_low=[])

    def test_change_off_cycle_boundary_rejected(self):
        sig = {f"uo_out_{k}": [(0, 0)] for k in range(7)}
        for j in range(8):
            sig.update(quiet_uio(j))
        ch = {n: [(c * CLK, v) for c, v in v_] for n, v_ in sig.items()}
        ch["uo_out_0"] = [(0, 0), (30, 1)]
        with self.assertRaises(ValueError):
            pads.toggle_violations(vcd1.Wave(ch, 800), CLK, events=[], rst_low=[])


class Cli(unittest.TestCase):
    def run_cli(self, check, w, cfg):
        with tempfile.TemporaryDirectory() as d:
            v, c = pathlib.Path(d) / "c.vcd", pathlib.Path(d) / "c.cfg.json"
            v.write_text(vcd1.to_vcd_text(w))
            c.write_text(json.dumps(cfg))
            p = subprocess.run([sys.executable, str(HERE.parent / "pads.py"), check, str(v), str(c)],
                               capture_output=True, text=True, env={"PYTHONDONTWRITEBYTECODE": "1"})
            return p.returncode, p.stdout + p.stderr

    def test_toggle_cli_red_and_green(self):
        sig = {f"uo_out_{k}": [(0, 0)] for k in range(7)}
        for j in range(8):
            sig.update(quiet_uio(j))
        cfg = {"view": "pad", "clk_ns": CLK, "events": [], "rst_n_low": [], "open_drain": []}
        rc, out = self.run_cli("toggle", wave(20, **sig), cfg)
        self.assertEqual(rc, 0, out)
        self.assertIn("negative control red", out)
        sig["uo_out_6"] = [(0, 0), (3, 1), (4, 0)]
        rc, out = self.run_cli("toggle", wave(20, **sig), cfg)
        self.assertEqual(rc, 1, out)
        self.assertIn("uo_out_6", out)

    def test_open_drain_cli_red(self):
        sig = quiet_uio(3)
        sig["uio_out_3"] = [(0, 1)]
        sig["uio_oe_3"] = [(0, 0), (2, 1)]
        cfg = {"view": "pad", "clk_ns": CLK, "open_drain": ["uio_3"], "events": [], "rst_n_low": []}
        rc, out = self.run_cli("open-drain", wave(5, **sig), cfg)
        self.assertEqual(rc, 1, out)
        self.assertIn("uio_3", out)

    def test_broken_check_stopped_by_negative_control(self):
        # added after mutant p13 survived: a check that reports nothing must not get to judge the input
        orig = pads.toggle_violations
        pads.toggle_violations = lambda *a, **k: []
        try:
            with tempfile.TemporaryDirectory() as d:
                v, c = pathlib.Path(d) / "c.vcd", pathlib.Path(d) / "c.cfg.json"
                v.write_text(vcd1.to_vcd_text(wave(5, uo_out_0=[(0, 0)])))
                c.write_text(json.dumps({"view": "pad", "clk_ns": CLK}))
                self.assertEqual(pads.main(["pads.py", "toggle", str(v), str(c)]), 3)
        finally:
            pads.toggle_violations = orig

    def test_bad_cfg_is_usage_error(self):
        rc, out = self.run_cli("toggle", wave(5, **quiet_uio(0)), {"view": "judge", "clk_ns": CLK})
        self.assertEqual(rc, 2, out)


if __name__ == "__main__":
    unittest.main()

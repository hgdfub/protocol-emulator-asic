"""Tests of check N13, the I2C SDA output hold (owner's A2 approval 2026-11-15, decision D2 / A2 report item 7:
"every SDA change the chip drives comes >= 300 ns after the SCL fall seen at the chip pins", master and slave; source
UM10204 Rev. 6 Table 10 note [3], read on the driving side as a design rule of this chip; decisions
docs/plans/2026-11-15-a2-decisions.md; the rule as given to channel 2: docs/plans/w3-cal-ch2/BRIEF-CH2-WP8B-A3.txt).
Input: a judge view (contract C1-C3, C6 of the channel-2 briefs): i2c_scl = the bus level after the wired-AND,
i2c_sda__oe = the chip's own SDA drive (1 = pulling low, open drain).
These are the author's minimum examples, derived in the comments from the rule; the formal calibration inputs come
from channel 2 (cases/N13, not opened by the author). Every bad case asserts the finding's rule tag, so a check that
reports nothing fails.
Run: PYTHONDONTWRITEBYTECODE=1 python3 test/judges/tests/test_n13_i2c_sda_hold.py
"""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import n13_i2c_sda_hold as n13  # noqa: E402
import vcd1  # noqa: E402


def has(findings, tag):
    return any(f.startswith(tag) for f in findings)


def ch(*pts):
    """[(t, v)] from alternating times starting at value v0: ch(v0, t1, t2, ...) toggles at each t."""
    v0, ts = pts[0], pts[1:]
    out, v = [(0, v0)], v0
    for t in ts:
        v = 1 - v
        out.append((t, v))
    return out


def wave(scl, sda_oe, sda_bus=None, end=None, drop=()):
    """A judge view: SCL bus level `scl`, the chip's SDA drive `sda_oe`; the bus SDA is the chip's drive inverted
    (released = 1) unless given; the chip does not drive SCL here (its pair stays released)."""
    sda_bus = sda_bus if sda_bus is not None else [(t, 1 - v) for t, v in sda_oe]
    end = end if end is not None else max(t for t, _ in scl + sda_oe + sda_bus) + 2000
    lines = {"i2c_scl": scl, "i2c_sda": sda_bus, "i2c_scl__oe": [(0, 0)], "i2c_scl__out": [(0, 0)],
             "i2c_sda__oe": sda_oe, "i2c_sda__out": [(0, 0)]}
    for name in drop:
        del lines[name]
    return vcd1.Wave(lines, end)


def cfg(clk=20, role="master", mode="Fm"):
    return {"view": "judge", "clk_ns": clk, "protocol": "i2c", "open_drain": ["i2c_scl", "i2c_sda"], "events": [],
            "rst_n_low": [], "i2c": {"mode": mode, "role": role, "configured_tlow_ns": 1500, "speed_hz": 400000}}


class Good(unittest.TestCase):
    def test_exactly_300_ns_passes(self):
        # SCL falls at 1000; the chip pulls SDA low at 1300: t - f = 300 >= 300
        for clk in (20, 25):
            w = wave(ch(1, 1000, 3000), ch(0, 1300))
            self.assertEqual(n13.findings(w, cfg(clk)), [], f"clk {clk}")

    def test_change_before_the_first_scl_fall_is_not_judged(self):
        # a drive change at 200 ns, before any SCL fall (SCL high from time 0, first fall at 1000): not judged; the
        # later change at 1500 is 500 ns after the fall
        w = wave(ch(1, 1000, 3000), ch(0, 200, 1500))
        self.assertEqual(n13.findings(w, cfg()), [])

    def test_change_while_scl_high_measured_from_the_last_fall(self):
        # STOP shape: SDA pulled low 400 ns after the fall at 1000, SCL rises at 2000, SDA released at 2600 (STOP while
        # SCL is high): 1600 ns after the latest fall
        w = wave(ch(1, 1000, 2000), ch(0, 1400, 2600))
        self.assertEqual(n13.findings(w, cfg()), [])

    def test_slave_off_grid_peer_fall(self):
        # slave role at 40 MHz: the master's SCL fall at 1013 ns (any whole ns); the chip's ACK pull-low on its grid at
        # 1325 (312 ns) and its release after the next fall at 3507 + 300 = 3807 -> 3825 (318 ns)
        w = wave(ch(1, 1013, 2263, 3507, 4757), ch(0, 1325, 3825))
        self.assertEqual(n13.findings(w, cfg(25, "slave")), [])

    def test_ack_handover_both_changes_late_enough(self):
        # one SCL low phase (fall at 1000, rise at 2500): release at 1300, pull low at 1500; both >= 300 after 1000
        w = wave(ch(1, 1000, 2500), ch(1, 1300, 1500))
        self.assertEqual(n13.findings(w, cfg()), [])


class Bad(unittest.TestCase):
    def test_299_ns(self):
        # the peer's fall at 1001 (slave role), the chip's change at 1300: 299 ns
        w = wave(ch(1, 1001, 3000), ch(0, 1300))
        f = n13.findings(w, cfg(role="slave"))
        self.assertTrue(has(f, "N13 hold"), f)
        self.assertIn("1300", f[0])
        self.assertIn("299", f[0])

    def test_change_in_the_same_ns_as_the_fall(self):
        # "the latest fall at or before t": a change at the fall's own time is 0 ns after it
        for clk in (20, 25):
            w = wave(ch(1, 1000, 3000), ch(0, 1000))
            self.assertTrue(has(n13.findings(w, cfg(clk)), "N13 hold"), f"clk {clk}")

    def test_release_while_the_peer_holds_sda_low(self):
        # the chip releases SDA 100 ns after the fall while the peer still pulls SDA low: the bus SDA does not change
        # (0 throughout the window), the chip's drive does; the rule is about the drive
        oe = ch(0, 500, 1100)                      # chip pulls at 500, releases at 1100
        bus = [(0, 1), (500, 0), (2000, 1)]        # the peer keeps SDA low until 2000
        w = wave(ch(1, 1000, 3000), oe, sda_bus=bus)
        f = n13.findings(w, cfg())
        self.assertTrue(has(f, "N13 hold"), f)
        self.assertIn("1100", f[0])

    def test_latest_fall_is_the_reference(self):
        # SCL falls at 1000, rises at 1100, falls again at 1200; the change at 1450 is 450 ns after the first fall but
        # 250 ns after the latest one
        for clk in (20, 25):
            w = wave(ch(1, 1000, 1100, 1200, 3000), ch(0, 1450))
            f = n13.findings(w, cfg(clk))
            self.assertTrue(has(f, "N13 hold"), f"clk {clk}: {f}")
            self.assertIn("1200", f[0])

    def test_ack_handover_early_release(self):
        # release 100 ns after the fall (bad), pull low 400 ns after it (fine): red, the first finding names 1100
        w = wave(ch(1, 1000, 2500), ch(1, 1100, 1400))
        f = n13.findings(w, cfg())
        self.assertTrue(has(f, "N13 hold"), f)
        self.assertIn("1100", f[0])
        self.assertEqual(len(f), 1, f)

    def test_pull_low_early_after_good_bits(self):
        # three good changes, then a pull-low 120 ns after the fourth fall
        w = wave(ch(1, 1000, 2000, 3000, 4000, 5000, 6000, 7000, 8000),
                 ch(0, 1400, 3400, 5400, 7120))
        f = n13.findings(w, cfg(25))
        self.assertTrue(has(f, "N13 hold"), f)
        self.assertIn("7120", f[0])
        self.assertEqual(len(f), 1, f)

    def test_missing_drive_line_is_a_contract_finding(self):
        w = wave(ch(1, 1000, 3000), ch(0, 1300), drop=("i2c_sda__oe",))
        self.assertTrue(has(n13.findings(w, cfg()), "N13 contract"))

    def test_unknown_drive_value_is_a_contract_finding(self):
        # x on the chip's drive (the model writes x while outputs are invalid): not a 0/1 drive, not judged as a change
        w = wave(ch(1, 1000, 3000), [(0, 0), (1300, "x")], sda_bus=[(0, 1)])
        self.assertTrue(has(n13.findings(w, cfg()), "N13 contract"))


if __name__ == "__main__":
    unittest.main(verbosity=1)

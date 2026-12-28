"""Tests for test/usb_model/checks.py, the two USB checks added in W3-U (U3):
 no_response_findings  the device does not drive the bus (usb_dp__oe or usb_dm__oe = 1) in [t, t + 18 bit times)
                       after a host EOP (SE0->J) that must get no reply, or after the end of the device's own packet
                       (isa.md 6.14.3: bus-turnaround timeout < 18 bits, USB 2.0 7.1.19.1; matrix U-05..U-10);
 transcript_findings   per host packet the expected reply in the window from its EOP to the next host packet:
                       NONE, or exactly one ACK / NAK / STALL / DATA0 / DATA1 (with payload), valid; nothing else
                       (no own ACK after the device's DATA, nothing after a keep-alive).
Author's minimum examples only; the formal calibration is done later with independent cases.
Run: PYTHONDONTWRITEBYTECODE=1 python3 test/usb_model/tests/test_checks.py
"""
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE.parents[3] / "test" / "judges"))
import checks  # noqa: E402
import vcd1  # noqa: E402

BIT = 1e9 / 1.5e6


def oe_wave(dp_oe, dm_oe=None, end=200000):
    """A judge view whose only activity is the chip's drive: dp_oe / dm_oe = [(t, v), ...] after (0, 0)."""
    dm_oe = dp_oe if dm_oe is None else dm_oe
    z = [(0, 0)]
    return vcd1.Wave({"usb_dp": [(0, 0)], "usb_dm": [(0, 1)], "usb_dp__oe": z + dp_oe, "usb_dm__oe": z + dm_oe,
                      "usb_dp__out": list(z), "usb_dm__out": [(0, 1)]}, end)


T = 50000  # the host EOP's SE0->J in the no-response examples


class NoResponse(unittest.TestCase):
    def test_negative_control_reply_3_bits_after(self):
        w = oe_wave([(round(T + 3 * BIT), 1), (round(T + 22 * BIT), 0)])
        self.assertEqual(len(checks.no_response_findings(w, [(T, "IN")], BIT)), 1)

    def test_reply_just_inside_the_window(self):
        w = oe_wave([(round(T + 17.9 * BIT), 1), (round(T + 30 * BIT), 0)])
        self.assertEqual(len(checks.no_response_findings(w, [(T, "IN")], BIT)), 1)

    def test_drive_from_18_bits_on_is_outside(self):
        w = oe_wave([(round(T + 18 * BIT) + 1, 1), (round(T + 30 * BIT), 0)])
        self.assertEqual(checks.no_response_findings(w, [(T, "IN")], BIT), [])

    def test_drive_that_ended_before_the_window(self):
        w = oe_wave([(T - 3000, 1), (T - 100, 0)])
        self.assertEqual(checks.no_response_findings(w, [(T, "IN")], BIT), [])

    def test_still_driving_at_the_window_start(self):
        w = oe_wave([(T - 3000, 1), (T + 100, 0)])
        self.assertEqual(len(checks.no_response_findings(w, [(T, "IN")], BIT)), 1)

    def test_one_pin_is_enough(self):
        w = oe_wave([], [(round(T + 5 * BIT), 1), (round(T + 6 * BIT), 0)])
        self.assertEqual(len(checks.no_response_findings(w, [(T, "IN")], BIT)), 1)

    def test_second_window_only(self):
        w = oe_wave([(T + 100000 + 2000, 1), (T + 100000 + 9000, 0)])
        f = checks.no_response_findings(w, [(T, "first"), (T + 100000, "second")], BIT)
        self.assertEqual(len(f), 1)
        self.assertIn("second", f[0])

    def test_no_windows(self):
        self.assertEqual(checks.no_response_findings(oe_wave([(1000, 1), (2000, 0)]), [], BIT), [])


def host(name, t0, eop, expect, payload=()):
    return {"name": name, "t0": t0, "eop_end": eop, "expect": expect, "payload": list(payload)}


def dev(name, t0, payload=(), valid=True):
    return {"name": name, "t0": t0, "end": t0 + 20000, "payload": list(payload), "valid": valid}


IN = host("IN", 10000, 33000, "DATA1", [1, 2, 3])


class Transcript(unittest.TestCase):
    def test_good_in_data(self):
        self.assertEqual(checks.transcript_findings([IN], [dev("DATA1", 35000, [1, 2, 3])]), [])

    def test_negative_control_payload_differs(self):
        self.assertEqual(len(checks.transcript_findings([IN], [dev("DATA1", 35000, [1, 2, 4])])), 1)

    def test_payload_one_byte_short(self):
        self.assertEqual(len(checks.transcript_findings([IN], [dev("DATA1", 35000, [1, 2])])), 1)

    def test_wrong_data_pid(self):
        self.assertEqual(len(checks.transcript_findings([IN], [dev("DATA0", 35000, [1, 2, 3])])), 1)

    def test_own_ack_after_data(self):
        f = checks.transcript_findings([IN], [dev("DATA1", 35000, [1, 2, 3]), dev("ACK", 120000)])
        self.assertEqual(len(f), 1)

    def test_reply_expected_none_came(self):
        self.assertEqual(len(checks.transcript_findings([host("IN/addr6", 0, 23000, "NONE")], [dev("NAK", 25000)])), 1)

    def test_nothing_after_a_keepalive(self):
        ka = host("keep-alive", 10000, 11333, "NONE")
        self.assertEqual(len(checks.transcript_findings([ka], [dev("NAK", 13000)])), 1)

    def test_expected_ack_none_came(self):
        self.assertEqual(len(checks.transcript_findings([host("DATA0", 0, 60000, "ACK")], [])), 1)

    def test_nak_instead_of_ack(self):
        self.assertEqual(len(checks.transcript_findings([host("DATA0", 0, 60000, "ACK")], [dev("NAK", 62000)])), 1)

    def test_invalid_reply(self):
        f = checks.transcript_findings([host("DATA0", 0, 60000, "ACK")], [dev("ACK", 62000, valid=False)])
        self.assertEqual(len(f), 1)

    def test_device_packet_before_the_first_host_packet(self):
        self.assertEqual(len(checks.transcript_findings([IN], [dev("ACK", 1000), dev("DATA1", 35000, [1, 2, 3])])), 1)

    def test_device_packet_inside_a_host_packet(self):
        self.assertEqual(len(checks.transcript_findings([IN], [dev("DATA1", 32000, [1, 2, 3])])), 1)

    def test_two_transactions_good(self):
        hs = [host("SETUP", 0, 23000, "NONE"), host("DATA0", 24400, 90000, "ACK"),
              host("SETUP", 110000, 133000, "NONE"), host("DATA0", 134400, 200000, "ACK")]
        self.assertEqual(checks.transcript_findings(hs, [dev("ACK", 92000), dev("ACK", 202000)]), [])

    def test_reply_in_the_wrong_window(self):
        hs = [host("SETUP", 0, 23000, "NONE"), host("DATA0", 24400, 90000, "ACK"),
              host("SETUP", 110000, 133000, "NONE"), host("DATA0", 134400, 200000, "ACK")]
        f = checks.transcript_findings(hs, [dev("ACK", 135000 - 200), dev("ACK", 202000)])
        self.assertGreaterEqual(len(f), 2)   # the first DATA0 got nothing; the ACK overlaps the second token


class CalibrationFindings(unittest.TestCase):
    """Added by the main session after the channel-2 batch-2 calibration (docs/plans/w3-cal-ch2/batch2-usb/):
    two independent cases the checks judged green although they are red by the specification."""

    def test_reply_after_the_18_bit_limit(self):
        # channel 2, 12/r07_reply_just_after_18_bits_50: an expected reply must start before host EOP + 18 bits
        # (isa.md 6.14.3 bus-turnaround timeout; brief BRIEF-CH2-B2-USB check 12); a reply just after is too late
        late = IN["eop_end"] + round(18.03 * BIT)
        self.assertEqual(len(checks.transcript_findings([IN], [dev("DATA1", late, [1, 2, 3])], BIT)), 1)

    def test_reply_just_inside_the_18_bit_limit(self):
        ok = IN["eop_end"] + round(17.94 * BIT)
        self.assertEqual(checks.transcript_findings([IN], [dev("DATA1", ok, [1, 2, 3])], BIT), [])

    def test_stuff_bit_due_before_the_eop(self):
        # channel 2, 11/r12_missing_stuff_before_eop_50: six 1s right before the EOP need their stuff bit
        # (USB 2.0 7.1.9: stuffing applies up to the EOP); linedec.destuff must flag the missing one
        import linedec
        self.assertEqual(linedec.destuff("0000000111111")[1], True)        # ends with six 1s, no stuff bit
        self.assertEqual(linedec.destuff("00000001111110")[1], False)      # six 1s, then the stuff bit
        self.assertEqual(linedec.destuff("000000011111")[1], False)        # five 1s at the end: nothing due


if __name__ == "__main__":
    unittest.main(verbosity=2)

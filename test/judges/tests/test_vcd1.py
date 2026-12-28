"""Tests for test/judges/vcd1.py: the 1-bit scalar VCD reader and the judge-view builder (W3 plan WP5b-0 item 1;
calibration design docs/plans/2026-11-14-w3-judge-calibration.md §2, contract C1-C3 in
docs/plans/w3-cal-ch2/BRIEF-CH2.txt; design v1 Appendix B "sigrok 通用": scalar 1-bit lines only, no x/z).
These are the author's minimum examples; the formal calibration inputs come from channel 2.
Run: PYTHONDONTWRITEBYTECODE=1 python3 test/judges/tests/test_vcd1.py   (not "-m unittest test/...": "test" is a stdlib package name)
"""
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import vcd1  # noqa: E402

GOOD = """$timescale 1ns $end
$scope module m $end
$var wire 1 ! a $end
$var wire 1 " b $end
$upscope $end
$enddefinitions $end
#0
$dumpvars
0!
1"
$end
#20
1!
#60
0!
0"
"""


def parse(text):
    return vcd1.parse_text(text)


class Reader(unittest.TestCase):
    def test_good_file(self):
        w = parse(GOOD)
        self.assertEqual(sorted(w.names()), ["a", "b"])
        self.assertEqual(w.changes("a"), [(0, 0), (20, 1), (60, 0)])
        self.assertEqual(w.changes("b"), [(0, 1), (60, 0)])
        self.assertEqual(w.end_time, 60)

    def test_value_at(self):
        w = parse(GOOD)
        self.assertEqual([w.value_at("a", t) for t in (0, 19, 20, 59, 60, 100)], [0, 0, 1, 1, 0, 0])

    def test_timescale_scaled_to_ns(self):
        w = parse(GOOD.replace("1ns", "10 ps").replace("#20\n", "#2000\n").replace("#60\n", "#6000\n"))
        self.assertEqual(w.changes("a"), [(0, 0), (20, 1), (60, 0)])

    def test_repeated_value_is_not_a_change(self):
        w = parse(GOOD.replace("#60\n0!\n", "#40\n1!\n#60\n0!\n"))
        self.assertEqual(w.changes("a"), [(0, 0), (20, 1), (60, 0)])

    def test_from_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / "x.vcd"
            p.write_text(GOOD)
            self.assertEqual(vcd1.parse_file(p).changes("b"), [(0, 1), (60, 0)])

    def rejects(self, text, why):
        with self.assertRaises(vcd1.VcdError, msg=why):
            parse(text)

    def test_vector_rejected(self):
        self.rejects(GOOD.replace('$var wire 1 " b $end', '$var wire 2 " b $end').replace('1"', 'b01 "'), "vector")

    def test_vector_declaration_rejected(self):
        # width 2 declared but scalar-form values: only the declaration check can catch it
        self.rejects(GOOD.replace('$var wire 1 " b $end', '$var wire 2 " b $end'), "vector declaration")

    def test_x_rejected(self):
        self.rejects(GOOD.replace("#60\n0!", "#60\nx!"), "x value")

    def test_z_rejected(self):
        self.rejects(GOOD.replace("#60\n0!", "#60\nz!"), "z value")

    def test_time_going_back_rejected(self):
        self.rejects(GOOD.replace("#60", "#10"), "time going back")

    def test_missing_enddefinitions_rejected(self):
        self.rejects(GOOD.replace("$enddefinitions $end\n", ""), "no $enddefinitions")

    def test_undeclared_id_rejected(self):
        self.rejects(GOOD.replace("#60\n0!", "#60\n0#"), "undeclared id")

    def test_duplicate_name_rejected(self):
        # both wires agree at every time stamp, so only the name check can catch it (the same-step check added
        # in calibration would otherwise catch the conflicting values first)
        self.rejects(GOOD.replace('$var wire 1 " b $end', '$var wire 1 " a $end').replace('1"\n$end', '0"\n$end'),
                     "duplicate name")

    def test_duplicate_id_rejected(self):
        # added after mutant v16 survived
        # (the first version reused GOOD, where the then-undeclared id '"' raised first; this text has no other fault)
        dup = ("$timescale 1ns $end\n$scope module m $end\n$var wire 1 ! a $end\n$var wire 1 ! b $end\n"
               "$upscope $end\n$enddefinitions $end\n#0\n$dumpvars\n0!\n$end\n")
        self.rejects(dup, "duplicate id")

    def test_missing_initial_value_rejected(self):
        self.rejects(GOOD.replace('1"\n$end', "$end"), "wire without a value at #0")

    def test_missing_timescale_rejected(self):
        self.rejects(GOOD.replace("$timescale 1ns $end\n", ""), "no timescale")

    def test_fractional_ns_rejected(self):
        self.rejects(GOOD.replace("1ns", "1ps").replace("#20\n", "#20001\n").replace("#60\n", "#60000\n"), "time not a whole ns")


PAD = """$timescale 1ns $end
$scope module protoemu $end
$var wire 1 ! uio_in_0 $end
$var wire 1 " uio_out_0 $end
$var wire 1 # uio_oe_0 $end
$var wire 1 $ uio_in_1 $end
$var wire 1 % uio_out_1 $end
$var wire 1 & uio_oe_1 $end
$upscope $end
$enddefinitions $end
#0
$dumpvars
1!
0"
0#
1$
1%
0&
$end
#20
1#
#40
0!
#60
0#
#80
1&
0%
"""


class JudgeView(unittest.TestCase):
    def test_push_pull_line(self):
        # line = chip out when oe = 1, else what the outside drives
        w = vcd1.judge_view(parse(PAD), {"usb_dp": "uio_0"}, open_drain=[])
        self.assertEqual(w.changes("usb_dp"), [(0, 1), (20, 0)])  # outside 1, then the chip drives 0
        self.assertEqual(w.changes("usb_dp__oe"), [(0, 0), (20, 1), (60, 0)])
        self.assertEqual(w.changes("usb_dp__out"), [(0, 0)])

    def test_released_line_follows_outside(self):
        w = vcd1.judge_view(parse(PAD), {"usb_dp": "uio_0"}, open_drain=[])
        self.assertEqual(w.value_at("usb_dp", 60), 0)  # outside drove 0 from #40
        self.assertEqual(w.value_at("usb_dp", 19), 1)

    def test_open_drain_wired_and(self):
        # open-drain: the chip only pulls low (oe = 1, out = 0); otherwise the line is the outside level
        w = vcd1.judge_view(parse(PAD), {"i2c_sda": "uio_1"}, open_drain=["i2c_sda"])
        self.assertEqual(w.changes("i2c_sda"), [(0, 1), (80, 0)])

    def test_open_drain_released_with_out_latch_low(self):
        # uio_0 as open-drain: out latch is 0 throughout; released (oe = 0) the line is the outside level
        w = vcd1.judge_view(parse(PAD), {"i2c_scl": "uio_0"}, open_drain=["i2c_scl"])
        self.assertEqual(w.changes("i2c_scl"), [(0, 1), (20, 0)])

    def test_open_drain_never_drives_high(self):
        # added after mutant v10 survived: oe = 1 and out = 1 on an open-drain pad does not drive the line;
        # with the outside pulling low the line is 0 (a push-pull reading would give 1)
        pad = PAD.replace("1$\n1%\n0&", "0$\n1%\n1&").replace("#80\n1&\n0%\n", "")
        w = vcd1.judge_view(parse(pad), {"i2c_sda": "uio_1"}, open_drain=["i2c_sda"])
        self.assertEqual(w.changes("i2c_sda"), [(0, 0)])
        self.assertEqual(w.changes("i2c_sda__oe"), [(0, 1)])
        self.assertEqual(w.changes("i2c_sda__out"), [(0, 1)])

    def test_only_judge_lines_kept(self):
        w = vcd1.judge_view(parse(PAD), {"usb_dp": "uio_0"}, open_drain=[])
        self.assertEqual(sorted(w.names()), ["usb_dp", "usb_dp__oe", "usb_dp__out"])

    def test_unknown_pad_rejected(self):
        with self.assertRaises(vcd1.VcdError):
            vcd1.judge_view(parse(PAD), {"usb_dp": "uio_7"}, open_drain=[])

    def test_round_trip_through_vcd_text(self):
        w = vcd1.judge_view(parse(PAD), {"usb_dp": "uio_0"}, open_drain=[])
        again = parse(vcd1.to_vcd_text(w))
        self.assertEqual(sorted(again.names()), ["usb_dp", "usb_dp__oe", "usb_dp__out"])
        for n in w.names():
            self.assertEqual(again.changes(n), w.changes(n))


if __name__ == "__main__":
    unittest.main()

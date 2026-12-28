"""tools/coverage/tests/test_rawform.py (W6-C3 round 2, role 乙, 2026-12-02): C.16's raw-output binding on the raw form
lockstep.exe really prints. Written before the fix, after the build-machine run r2job-20261202102129 (docs/plans/w6-c3/
raw/): run-set.sh's real cyclesim log of dir1-d1-run-start-timing has the H.7 header line
`LOCKSTEP run=... md5=... rtl=cyclesim(standin good) seed=1 build=fifo_depth=8 pkt_hw=0b111 ...` and four more lines
starting `LOCKSTEP source ...` (the stimulus's source comments), and the manifest writer refused it ("5 LOCKSTEP lines
before the RESULT line, not 1"); the closure tool has the same rule (C.16 "exactly one header line", "its rtl= is not
SIDE"). tools/lockstep/bin/lockstep.ml side_note: rtl=<side> for the model, rtl=cyclesim(standin S[, core-variant V]
[, boundary-variant B]) for Cyclesim, rtl=verilator(design D, x-initial zero|seed N) for Verilator.
Run with the other suites:
  PYTHONDONTWRITEBYTECODE=1 tools/hostguard/hostguard.sh python3 -m unittest -v tools/coverage/tests/test_rawform.py
"""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_round2 import MD5, R2Base  # noqa: E402
from test_tighten import S1  # noqa: E402

NOTE = {"cyclesim": "(standin good)", "verilator": "(design hw@0123abc, x-initial zero)"}


def real_raw(run, md5, rtl):
    """the lines lockstep.exe run prints for a passing run (H.7), with two stimulus source lines"""
    return "\n".join([
        "LOCKSTEP run=%s stim=/w/d/%s.stim md5=%s rtl=%s seed=1 build=fifo_depth=8 pkt_hw=0b111 latch_present=1 "
        "shd_present=0b001 init_rtl=1 follow_rtl=0 rec_depth_log2=9 rows=1000 faults=none" % (run, run, md5, rtl),
        "LOCKSTEP source dv2 D-dir run-start-timing on core 0: run.start_timing (model/test/t_core.ml:62)",
        "LOCKSTEP source features: START, refetch h+1, first issue h+2, RAN, PC advance",
        "COUNTS compared_cycles=1000 model_only_cycles=0 items_total=100000 items_per_cycle_min=100 "
        "items_per_cycle_max=100 dout_compares=10 mismatch_cycles=0",
        "RESULT 0 mismatches (1000 cycles, 100..100 fields per cycle, 10 DOUT compares)"]) + "\n"


class T60RawForm(R2Base):
    def real_rows(self, run="a1", rtl=None, edit=None):
        """the run on both sides (R2Base.both) with the raw outputs in lockstep.exe's real form"""
        rows = self.both(run, declares=[(S1, "none")], hits=[(S1, "-", "cmp", 1, 1)])
        for r in rows:
            text = real_raw(r["id"], MD5, (rtl or {}).get(r["side"], r["side"] + NOTE[r["side"]]))
            if edit is not None:
                text = edit(r, text)
            pathlib.Path(r["raw"]).write_text(text)
            r["line"] = text.split("\n").index(next(x for x in text.split("\n") if x.startswith("RESULT "))) + 1
        return rows

    def test_real_form_official(self):
        """Control: the real raw form on both sides binds (official, valid, S1 CLOSED)."""
        rows = self.real_rows()
        r = self.run_rows(rows, self.official(rows))
        self.assertValid(r)
        self.assertEqual(self.line(r, "OFFICIAL"), ["OFFICIAL", "yes"])
        self.assertEqual(self.status(r, S1), "CLOSED")

    def test_two_header_lines(self):
        rows = self.real_rows(edit=lambda r, t: t.split("\n", 1)[0] + "\n" + t)
        r = self.run_rows(rows, self.official(rows))
        self.assertInvalid(r, "manifest")

    def test_other_side_word(self):
        """rtl=cyclesim-g1(...) on a cyclesim row: the side word is not SIDE"""
        rows = self.real_rows(rtl={"cyclesim": "cyclesim-g1(standin good)"})
        r = self.run_rows(rows, self.official(rows))
        self.assertInvalid(r, "manifest")

    def test_sides_swapped(self):
        rows = self.real_rows(rtl={"cyclesim": "verilator" + NOTE["verilator"], "verilator": "cyclesim" + NOTE["cyclesim"]})
        r = self.run_rows(rows, self.official(rows))
        self.assertInvalid(r, "manifest")

    def test_note_not_closed(self):
        rows = self.real_rows(rtl={"cyclesim": "cyclesim(standin good"})
        r = self.run_rows(rows, self.official(rows))
        self.assertInvalid(r, "manifest")

    def test_header_md5_differs(self):
        rows = self.real_rows(edit=lambda r, t: t.replace("md5=%s" % MD5, "md5=" + "f" * 32, 1))
        r = self.run_rows(rows, self.official(rows))
        self.assertInvalid(r, "manifest")

    def test_source_line_names_other_rtl(self):
        """Control: a source line's text is not a header (only `LOCKSTEP run=` is)."""
        rows = self.real_rows(edit=lambda r, t: t.replace("LOCKSTEP source features:", "LOCKSTEP source rtl=verilator md5=%s"
                                                          % ("e" * 32), 1))
        r = self.run_rows(rows, self.official(rows))
        self.assertValid(r)


if __name__ == "__main__":
    unittest.main()

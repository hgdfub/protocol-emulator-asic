#!/usr/bin/env python3
"""Offline tests of the Python side of tools/ditto/dx (W11-DITTO B1): predict_tape.py and movepin.py.
Standard library only; no simulator. From the repository root:
    python3 tools/ditto/dx/test/test_dxpy.py        (locally: tools/hostguard/hostguard.sh python3 -I ...)
Expected values come from tape.md through the record encoder tools/ditto/encode.py (called directly here as the
reference), from the independent decoder test/rec/tapedec.py, and from the archival recordings of G-C row
W-04.r19.9O2.3M.p25. Last line: 'DXPY SUMMARY tests=N pass=P fail=F'."""
import hashlib
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools", "ditto"))
sys.path.insert(0, os.path.join(ROOT, "test", "rec"))
import encode as enc      # noqa: E402
import tapedec            # noqa: E402

PREDICT = os.path.join(ROOT, "tools", "ditto", "dx", "predict_tape.py")
MOVEPIN = os.path.join(ROOT, "tools", "ditto", "dx", "movepin.py")
ROW = "W-04.r19.9O2.3M.p25"
TA = os.path.join(ROOT, "docs", "plans", "w7-a5", "r3", "set", ROW, "tape.words")
T0 = os.path.join(ROOT, "docs", "plans", "w7-a3", "set", ROW, "tape.words")
ID = 0x443C9DAA


def run(script, *args):
    p = subprocess.run([sys.executable, "-I", script, *args], capture_output=True, text=True, timeout=300)
    return p.returncode, p.stdout + p.stderr


def words_of(path):
    return [int(line, 16) for line in open(path) if line.strip() and not line.startswith("#")]


def write_words(path, words):
    with open(path, "w") as f:
        f.write("".join("%04X\n" % w for w in words))


def write_trace(path, rows, period=25):
    with open(path, "w") as f:
        f.write("# ditto trace 1: C V M OP Q per cycle (test)\nperiod %d\ncycles %d\n" % (period, len(rows)))
        for c, r in enumerate(rows):
            op = "-" if r.op is None else "%d.%03X.%04X" % r.op
            f.write("%d %04X %04X %s %012X\n" % (c, r.v, r.m, op, r.q))


def synthetic(n=9000):
    """a run of n cycles: M(0) = 0, single-bit and multi-bit input changes, OPs at least 4 cycles apart"""
    rows, m = [], 0
    ops = {100: (1, 0x004, 0x035A), 2000: (0, 0x001, 0x6A10), 4096: (4, 0x000, 0), 6000: (2, 0x001, 0), 8200: (4, 0x000, 0)}
    for c in range(n):
        if c in (7, 900, 4100, 5003):
            m ^= 1 << (c % 13)
        if c == 3000:
            m ^= 0x0A0A
        q = ((c * 2654435761) ^ (c << 20)) & ((1 << 47) - 1)
        rows.append(enc.Row(m, m, ops.get(c), q))
    return rows


class Predict(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="dxpy-")
        self.rows = synthetic()
        self.e = 8500
        self.kw = dict(close=self.e, marks=[(5000, 0x1234)], pstream=[(300, 13)])
        self.ref = enc.encode(self.rows, ID, **self.kw).words
        self.like = os.path.join(self.tmp, "like.words")
        write_words(self.like, self.ref)
        self.trace = os.path.join(self.tmp, "t.trace")
        self.out = os.path.join(self.tmp, "pred.words")

    def test_same_trace_predicts_the_tape_with_its_marks_and_pstream(self):
        write_trace(self.trace, self.rows[:self.e])
        rc, out = run(PREDICT, self.trace, "--like", self.like, "--out", self.out, "--expect", self.like)
        self.assertEqual(rc, 0, out)
        self.assertEqual(words_of(self.out), self.ref)
        sha = hashlib.sha256(open(self.like, "rb").read()).hexdigest()
        self.assertIn("PREDICT RESULT words=%d sha256=%s" % (len(self.ref), sha), out)
        self.assertIn("equal=yes", out)
        # the like-tape really has a MARK and a P_STREAM change, so both were carried over
        t = tapedec.decode(self.ref)[0]
        self.assertEqual(t.marks, [(5000, 0x1234)])
        self.assertEqual([(c, pt, pn) for c, pt, pn, *_ in t.cps], [(4096, 12, 13), (8192, 13, 13)])

    def test_changed_q_is_first_seen_in_the_next_checkpoint(self):
        rows = list(self.rows[:self.e])
        rows[5000] = rows[5000]._replace(q=rows[5000].q ^ 1)
        write_trace(self.trace, rows)
        rc, out = run(PREDICT, self.trace, "--like", self.like, "--out", self.out, "--expect", self.like)
        self.assertEqual(rc, 1, out)
        t = tapedec.decode(self.ref)[0]
        cpw = [i for i, c, name in t.recs if name == "CHECKPOINT" and c == 8192][0]
        self.assertIn("equal=no", out)
        self.assertRegex(out, r"first_diff=word:(%d|%d) " % (cpw + 1, cpw + 2))
        self.assertIn("record=CHECKPOINT cycle=8192", out)

    def test_changed_op_data_is_named_with_its_record_and_cycle(self):
        rows = list(self.rows[:self.e])
        rows[100] = rows[100]._replace(op=(1, 0x004, 0x0404))
        write_trace(self.trace, rows)
        rc, out = run(PREDICT, self.trace, "--like", self.like, "--out", self.out, "--expect", self.like)
        self.assertEqual(rc, 1, out)
        t = tapedec.decode(self.ref)[0]
        opw = [i for i, c, name in t.recs if name == "HOST_OP" and c == 100][0]
        self.assertIn("first_diff=word:%d predicted=0404 expected=035A record=HOST_OP cycle=100" % (opw + 1), out)

    def test_without_expect_writes_the_tape_and_exits_0(self):
        write_trace(self.trace, self.rows[:self.e])
        rc, out = run(PREDICT, self.trace, "--like", self.like, "--out", self.out)
        self.assertEqual(rc, 0, out)
        self.assertEqual(words_of(self.out), self.ref)
        self.assertNotIn("equal=", out)

    def test_trace_shorter_than_the_closing_cycle_is_refused(self):
        write_trace(self.trace, self.rows[:self.e - 1])
        rc, out = run(PREDICT, self.trace, "--like", self.like, "--out", self.out, "--expect", self.like)
        self.assertEqual(rc, 2, out)
        self.assertIn("PREDICT REFUSED", out)
        self.assertFalse(os.path.exists(self.out))

    def test_like_tape_that_is_not_one_closed_stream_tape_is_refused(self):
        write_trace(self.trace, self.rows[:self.e])
        bad = os.path.join(self.tmp, "trunc.words")
        write_words(bad, self.ref[:-2])                       # no TAPE_END
        rc, out = run(PREDICT, self.trace, "--like", bad, "--out", self.out)
        self.assertEqual(rc, 2, out)
        self.assertIn("PREDICT REFUSED", out)


class MovePin(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="dxpy-")
        self.out = os.path.join(self.tmp, "moved.words")
        self.ta = words_of(TA)
        self.t = tapedec.decode(self.ta)[0]

    def test_archival_tape_is_as_stage_1_measured(self):
        self.assertEqual(len(self.ta), 359)
        self.assertEqual(self.t.design_id, ID)
        self.assertIn((13497, 0x0008), self.t.pins)

    def test_move_one_edge_one_cycle_earlier(self):
        rc, out = run(MOVEPIN, TA, self.out, "--cycle", "13497", "--by", "-1")
        self.assertEqual(rc, 0, out)
        got = words_of(self.out)
        t2 = tapedec.decode(got)[0]
        want_pins = [(13496, m) if c == 13497 else (c, m) for c, m in self.t.pins]
        self.assertEqual(t2.pins, want_pins)
        self.assertEqual(t2.ops, self.t.ops)
        self.assertEqual(t2.cps, self.t.cps)
        self.assertEqual((t2.e, t2.forced), (self.t.e, self.t.forced))
        diff = [i for i, (a, b) in enumerate(zip(self.ta, got)) if a != b]
        w = [i for i, c, name in self.t.recs if c == 13497 and name == "SHORT_PIN"][0]
        self.assertEqual(diff, [w, w + 1])
        self.assertEqual(len(got), len(self.ta))
        self.assertIn("MOVEPIN RESULT", out)
        # the edge is then where the recording without the R3 hook has it (stage 1: T0 has it in 13496)
        t0 = tapedec.decode(words_of(T0))[0]
        self.assertIn((13496, 0x0008), t0.pins)

    def test_there_and_back_gives_the_original_words(self):
        mid = os.path.join(self.tmp, "mid.words")
        self.assertEqual(run(MOVEPIN, TA, mid, "--cycle", "13497", "--by", "1")[0], 0)
        rc, out = run(MOVEPIN, mid, self.out, "--cycle", "13498", "--by", "-1")
        self.assertEqual(rc, 0, out)
        self.assertEqual(words_of(self.out), self.ta)

    def test_last_pin_record_before_host_records(self):
        c_last = self.t.pins[-1][0]
        rc, out = run(MOVEPIN, TA, self.out, "--cycle", str(c_last), "--by", "1")
        self.assertEqual(rc, 0, out)
        t2 = tapedec.decode(words_of(self.out))[0]
        self.assertEqual(t2.pins, self.t.pins[:-1] + [(c_last + 1, self.t.pins[-1][1])])
        self.assertEqual((t2.ops, t2.cps, t2.e), (self.t.ops, self.t.cps, self.t.e))

    def test_refusals(self):
        for args in (["--cycle", "13498", "--by", "-1"],        # no pin record in that cycle
                     ["--cycle", "13497", "--by", "-14"],       # onto the previous record's cycle
                     ["--cycle", "13497", "--by", "39"],        # onto the next record's cycle
                     ["--cycle", "13497", "--by", "0"],
                     ["--cycle", "0", "--by", "1"]):            # the origin is not a pin record that can move
            rc, out = run(MOVEPIN, TA, self.out, *args)
            self.assertEqual(rc, 2, "%s: %s" % (args, out))
            self.assertIn("MOVEPIN REFUSED", out)
            self.assertFalse(os.path.exists(self.out), args)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    res = unittest.TextTestRunner(verbosity=2, stream=sys.stdout).run(suite)
    bad = len(res.failures) + len(res.errors)
    print("DXPY SUMMARY tests=%d pass=%d fail=%d" % (res.testsRun, res.testsRun - bad, bad))
    sys.exit(1 if bad else 0)

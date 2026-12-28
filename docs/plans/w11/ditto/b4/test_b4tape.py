#!/usr/bin/env python3
"""Tests of b4tape.py (W11-DITTO B4) on archival recordings; no simulator. From the repository root:
    python3 -I docs/plans/w11/ditto/b4/test_b4tape.py
Last line: 'B4TAPETEST SUMMARY tests=N pass=P fail=F'.
Expected values: the tape, the words and the frames of TA as the record bench's own verdict left them
(tape.words, result.json 'pops', frames.json); TB (the second R3 recording, another sample point) as the tape that
must not pass for TA."""
import gzip
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "test", "rec"))
import tapedec            # noqa: E402

ROW = "W-04.r19.9O2.3M.p25"
TA = os.path.join(ROOT, "docs", "plans", "w7-a5", "r3", "set", ROW)
TB = os.path.join(ROOT, "docs", "plans", "w9", "q28r", "r3set", ROW)
TOOL = os.path.join(HERE, "b4tape.py")
TMP = tempfile.mkdtemp(prefix="b4tape-")
_c = {}


def rd(p):
    with open(p) as f:
        return f.read()


def run(*args):
    p = subprocess.run([sys.executable, "-I", TOOL, *args], capture_output=True, text=True, cwd=ROOT)
    return p.returncode, p.stdout + p.stderr


def extract(src, tag):
    if tag not in _c:
        out = os.path.join(TMP, tag)
        _c[tag] = (run("extract", src, "--spec", os.path.join(TA, "spec.json"), "--out", out), out)
    return _c[tag]


def pops_file(path, tape_path, words):
    (t,) = tapedec.decode([int(x, 16) for x in rd(tape_path).split()])
    cyc = [c for c, o in t.ops if o[0] == 4]
    with open(path, "w") as f:
        f.write("# ditto_dx pops 1\n")
        for k, (c, w) in enumerate(zip(cyc, words)):
            f.write("%d %d 0 1 %04X ok\n" % (k, c, w))


def summary(out):
    last = [x for x in out.splitlines() if x.startswith("B4CMP SUMMARY")]
    return dict(kv.split("=", 1) for kv in last[-1].split()[2:]) if last else {}


class Tape(unittest.TestCase):
    def test_01_extract_gives_the_recorded_tape(self):
        (rc, out), d = extract(TA, "ta")
        self.assertEqual(rc, 0, out)
        self.assertEqual(rd(os.path.join(d, "tape.words")).split(), rd(os.path.join(TA, "tape.words")).split())
        h = json.loads(rd(os.path.join(d, "host.json")))
        self.assertEqual(h["rx_words"], json.loads(rd(os.path.join(TA, "result.json")))["pops"])
        self.assertEqual(h["R_sim"], 17)
        self.assertEqual([(f["first"], f["mosi"]) for f in h["frames"]],
                         [(f["first"], f["mosi"]) for f in json.loads(rd(os.path.join(TA, "frames.json")))])
        self.assertEqual(h["acks"], "ok")
        self.assertIn("B4TAPE ", out)

    def test_02_extract_refuses_a_cut_log(self):
        d = os.path.join(TMP, "cut")
        os.makedirs(d, exist_ok=True)
        with gzip.open(os.path.join(TA, "pins.txt.gz"), "rt") as f:
            lines = f.read().splitlines()
        cut = [x for x in lines if x.startswith("#") or (x.split()[0].isdigit() and int(x.split()[0]) < 20000)] + ["end 20000"]
        with open(os.path.join(d, "pins.txt"), "w") as f:
            f.write("\n".join(cut) + "\n")
        rc, out = run("extract", d, "--spec", os.path.join(TA, "spec.json"), "--out", os.path.join(TMP, "cut-out"))
        self.assertEqual(rc, 2, out)
        self.assertIn("B4TAPE REFUSED", out)

    def cmp(self, tape_dir, pred, listen, words, r1=None, tag="x"):
        pf = os.path.join(TMP, "pops-%s.txt" % tag)
        pops_file(pf, pred, words)
        (rc, out), d = extract(tape_dir, "ex-" + os.path.basename(os.path.dirname(tape_dir)) + os.path.basename(tape_dir)[:4] + tag[:1])
        self.assertEqual(rc, 0, out)
        args = ["compare", "--name", tag, "--pred", pred, "--pred-pops", pf, "--run", d, "--ta", os.path.join(TA, "tape.words"),
                "--listen", str(listen), "--row", os.path.join(TMP, "row-%s.json" % tag)]
        if r1:
            args += ["--r1", r1]
        return run(*args)

    def test_03_compare_passes_on_the_recording_itself(self):
        words = json.loads(rd(os.path.join(TA, "result.json")))["pops"]
        r1 = os.path.join(TMP, "r1-good.txt")
        with open(r1, "w") as f:
            f.write("R1REPLAY RESULT PASS tape=x standin=good id=0x443C9DAA cycles=34259 checkpoints=9/9 padcycles=34259 padmismatch=0 ovf=0\n")
        rc, out = self.cmp(TA, os.path.join(TA, "tape.words"), 0, words, r1, "self")
        s = summary(out)
        self.assertEqual((rc, s.get("verdict"), s.get("tape_equal"), s.get("words_equal"), s.get("wrong")), (0, "PASS", "yes", "yes", "0"), out)
        row = json.loads(rd(os.path.join(TMP, "row-self.json")))
        self.assertEqual((row["tape_words"], row["rx_words"], row["tape_equal"]), (359, 18, True))

    def test_04_compare_is_red_for_another_tape(self):
        """TB (the chip run with another sample point) offered as the run that TA's tape predicts"""
        words = json.loads(rd(os.path.join(TA, "result.json")))["pops"]
        rc, out = self.cmp(TB, os.path.join(TA, "tape.words"), 0, words, None, "tb")
        s = summary(out)
        self.assertEqual((rc, s.get("verdict"), s.get("tape_equal")), (1, "FAIL", "no"), out)
        self.assertIn("B4CMP wrong tape", out)
        self.assertRegex(out, r"first differing word \d+")

    def test_05_compare_is_red_for_wrong_words_a_missing_listen_bit_and_a_failed_replay(self):
        words = json.loads(rd(os.path.join(TA, "result.json")))["pops"]
        w2 = list(words)
        w2[7] ^= 1
        rc, out = self.cmp(TA, os.path.join(TA, "tape.words"), 0, w2, None, "words")
        self.assertEqual((rc, summary(out).get("words_equal"), summary(out).get("verdict")), (1, "no", "FAIL"), out)
        rc, out = self.cmp(TA, os.path.join(TA, "tape.words"), 1, words, None, "listen")
        self.assertEqual((rc, summary(out).get("verdict")), (1, "FAIL"), out)
        self.assertIn("B4CMP wrong pins", out)
        r1 = os.path.join(TMP, "r1-bad.txt")
        with open(r1, "w") as f:
            f.write("R1REPLAY RESULT FAIL tape=x standin=good id=0x443C9DAA cycles=34259 checkpoints=3/9 padcycles=34259 padmismatch=7 ovf=0\n")
        rc, out = self.cmp(TA, os.path.join(TA, "tape.words"), 0, words, r1, "r1")
        self.assertEqual((rc, summary(out).get("verdict")), (1, "FAIL"), out)
        self.assertIn("B4CMP wrong r1", out)


    def test_06_samepins(self):
        """the chip's pins of a run against the recording's pin log, cycle by cycle"""
        rc, out = run("samepins", TA, TA)
        self.assertEqual(rc, 0, out)
        self.assertRegex(out, r"B4PINS equal=yes cycles=34706 ")
        rc, out = run("samepins", TB, TA)
        self.assertEqual(rc, 1, out)
        self.assertRegex(out, r"B4PINS equal=no cycles=\d+ first_diff=cycle:\d+ column:(uo|uioo|uioe|ui|uio|rstn)")

    def test_07_table(self):
        words = json.loads(rd(os.path.join(TA, "result.json")))["pops"]
        rc, out = self.cmp(TA, os.path.join(TA, "tape.words"), 0, words, None, "n0")
        self.assertEqual(rc, 0, out)
        rc, out = self.cmp(TB, os.path.join(TA, "tape.words"), 0, words, None, "n1")
        self.assertEqual(rc, 1, out)
        notes = os.path.join(TMP, "notes.json")
        with open(notes, "w") as f:
            json.dump({"n0": "nothing", "n1": "the LISTEN pin high"}, f)
        md = os.path.join(TMP, "table.md")
        rc, out = run("table", "--notes", notes, "--out", md, os.path.join(TMP, "row-n0.json"), os.path.join(TMP, "row-n1.json"))
        self.assertEqual(rc, 1, out)                       # one row is not PASS
        self.assertIn("B4TABLE rows=2 pass=1 fail=1", out)
        t = rd(md).splitlines()
        self.assertEqual(len(t), 4)
        self.assertTrue(t[0].startswith("| Run | Changed against the recording |"))
        self.assertIn("| n0 | nothing | 359 words, `", t[2])
        self.assertIn("| yes | 18 of 18 |", t[2])
        self.assertIn("| n1 | the LISTEN pin high |", t[3])
        self.assertIn("| **no** (word ", t[3])
        rc, out = run("table", "--notes", notes, "--out", md, os.path.join(TMP, "row-n0.json"))
        self.assertEqual(rc, 0, out)
        self.assertIn("B4TABLE rows=1 pass=1 fail=0", out)


if __name__ == "__main__":
    res = unittest.main(exit=False, verbosity=1).result
    n = res.testsRun
    f = len(res.failures) + len(res.errors)
    shutil.rmtree(TMP, ignore_errors=True)
    print("B4TAPETEST SUMMARY tests=%d pass=%d fail=%d" % (n, n - f, f))
    sys.exit(1 if f else 0)

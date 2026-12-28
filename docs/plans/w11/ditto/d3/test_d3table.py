#!/usr/bin/env python3
"""Tests of the D3 judge docs/plans/w11/ditto/d3/d3table.py (W11-DITTO B3): on an output directory as a correct run
of run-d3.sh would leave it (built here from the archival recordings, no simulator) the verdict is PASS; each bad
case changes one thing and must turn its claim, and the verdict, red. Standard library only. From the repository root:
    python3 docs/plans/w11/ditto/d3/test_d3table.py     (locally through tools/hostguard/hostguard.sh python3 -I)
Last line: 'D3TABLETEST SUMMARY tests=N pass=P fail=F'."""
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

JUDGE = os.path.join(HERE, "d3table.py")
ROW = "W-04.r19.9O2.3M.p25"
TA = os.path.join(ROOT, "docs", "plans", "w7-a5", "r3", "set", ROW)
TB = os.path.join(ROOT, "docs", "plans", "w9", "q28r", "r3set", ROW)


def words_of(path):
    return [int(line, 16) for line in open(path) if line.strip() and not line.startswith("#")]


def write_words(path, words):
    with open(path, "w") as f:
        f.write("".join("%04X\n" % w for w in words))


def write(path, text):
    with open(path, "w") as f:
        f.write(text)


def pops_text(words, cycles):
    return "# ditto_dx pops 1\n" + "".join("%d %d 0 1 %04X ok\n" % (k, c, w) for k, (w, c) in enumerate(zip(words, cycles)))


def ok_line(tape, **kw):
    f = dict(id="0x443C9DAA", cycles="34259", baseline_checkpoints="9/9", ops="68", changed_ops="0", pops="18",
             pops_rejected="0", pop_mode="recorded", horizon="none", first_q_diff="none")
    f.update(kw)
    return "WHATIF RESULT OK tape=%s %s\n" % (tape, " ".join("%s=%s" % kv for kv in f.items()))


def make_good(out):
    """the files a correct run leaves (see run-d3.sh), with the archival chip data as the tool's results"""
    ta, tb = words_of(os.path.join(TA, "tape.words")), words_of(os.path.join(TB, "tape.words"))
    t = tapedec.decode(ta)[0]
    popc = [c for c, o in t.ops if o[0] == 4]
    pa = json.load(open(os.path.join(TA, "result.json")))["pops"]
    pb = json.load(open(os.path.join(TB, "result.json")))["pops"]
    write(os.path.join(out, "p1.log"), "whatif: x\n" + ok_line("TA"))
    write(os.path.join(out, "p1.pops"), pops_text(pa, popc))
    write_words(os.path.join(out, "p1.words"), ta)
    write(os.path.join(out, "p1-tape.log"), "PREDICT RESULT words=359 sha256=x equal=yes\n")
    write(os.path.join(out, "p2.log"), "whatif: edit: cycle 8737: OP 1.004.035A -> 1.004.0404\n"
          + ok_line("TA", changed_ops="1", first_q_diff="10300:PC0[0]"))
    write(os.path.join(out, "p2.pops"), pops_text(pb, popc))
    write_words(os.path.join(out, "p2.words"), tb)
    write(os.path.join(out, "p2-tape.log"), "PREDICT RESULT words=359 sha256=x equal=yes\n")
    write(os.path.join(out, "p1f.log"), ok_line("TA", pop_mode="fast", changed_ops="36"))
    write(os.path.join(out, "p1f.pops"), pops_text(pa, [c - 100 for c in popc]))
    write(os.path.join(out, "a.log"), ok_line("TA", cycles="18168", ops="74", changed_ops="140", pops="0",
                                              horizon="13076:uo_out[4]", first_q_diff="12000:PC0[0]"))
    write(os.path.join(out, "a.pops"), "# ditto_dx pops 1\n")
    moved = list(ta)
    w = [i for i, c, name in t.recs if c == 13497 and name == "SHORT_PIN"][0]
    moved[w] -= 1
    moved[w + 1] += 1
    write_words(os.path.join(out, "ta-moved.words"), moved)
    write(os.path.join(out, "r-move.log"), "MOVEPIN RESULT in=TA out=x cycle=13497 by=-1 word=%d changed_words=2 sha256=x\n" % w)
    r1 = list(pa)
    r1[14] = 0x554
    write(os.path.join(out, "r1.log"), ok_line("moved"))
    write(os.path.join(out, "r1.pops"), pops_text(r1, popc))
    r2 = list(tb)
    r2[w] -= 1
    r2[w + 1] += 1
    write(os.path.join(out, "r2.log"), "whatif: edit: cycle 8737: OP 1.004.035A -> 1.004.0404\n" + ok_line("moved", changed_ops="1"))
    write(os.path.join(out, "r2.pops"), pops_text(pb, popc))
    write_words(os.path.join(out, "r2.words"), r2)
    write(os.path.join(out, "r2-tape.log"), "PREDICT RESULT words=359 sha256=x equal=no first_diff=word:%d predicted=x expected=y record=SHORT_PIN cycle=13497\n" % w)
    flip = list(ta)
    cp = [i for i, c, name in t.recs if name == "CHECKPOINT" and c == 4096][0]
    flip[cp + 2] ^= 1
    write_words(os.path.join(out, "ta-cpflip.words"), flip)
    write(os.path.join(out, "r-flip.log"), "FLIPCP RESULT\n")
    write(os.path.join(out, "r3.log"), 'WHATIF RESULT REFUSED tape=x why="the input tape does not replay on this RTL: scheduled checkpoint of cycle 4096: tape MISR 0x1, replay MISR 0x0; nothing is predicted from it"\n')
    write(os.path.join(out, "rc.txt"), "p1 0\np1-tape 0\np2 0\np2-tape 0\np1f 0\na 0\nr-move 0\nr1 0\nr2 0\nr2-tape 1\nr-flip 0\nr3 2\n")


def judge(out):
    p = subprocess.run([sys.executable, "-I", JUDGE, out], capture_output=True, text=True, timeout=300)
    return p.returncode, p.stdout + p.stderr


def edit(path, old, new):
    s = open(path).read()
    assert old in s, (path, old)
    write(path, s.replace(old, new, 1))


class Judge(unittest.TestCase):
    def setUp(self):
        self.out = tempfile.mkdtemp(prefix="d3t-")
        make_good(self.out)

    def red(self, claim):
        rc, out = judge(self.out)
        self.assertEqual(rc, 1, out)
        self.assertIn("verdict=FAIL", out.strip().splitlines()[-1])
        self.assertIn("D3CLAIM wrong %s:" % claim, out)
        return out

    def test_good_run_passes_and_prints_the_table(self):
        rc, out = judge(self.out)
        self.assertEqual(rc, 0, out)
        last = out.strip().splitlines()[-1]
        self.assertRegex(last, r"^D3 SUMMARY claims=\d+ ok=\d+ wrong=0 verdict=PASS$")
        self.assertNotIn("D3CLAIM wrong", out)
        self.assertIn("| P1 |", out)
        self.assertIn("| P2 |", out)
        self.assertIn("| R1 |", out)
        self.assertIn("5541f7ff55553e847eec1f42e439293f34e29bc618b0188c511ca0035f8d7638", out)   # stage 1: TB's file
        self.assertTrue(os.path.exists(os.path.join(self.out, "table.md")))
        self.assertIn("| P2 |", open(os.path.join(self.out, "table.md")).read())

    def test_predicted_tape_one_word_off(self):
        w = words_of(os.path.join(self.out, "p2.words"))
        w[200] ^= 1
        write_words(os.path.join(self.out, "p2.words"), w)
        self.assertIn("word 200", self.red("p2.tape"))

    def test_predicted_tape_not_byte_identical(self):
        edit(os.path.join(self.out, "p2.words"), "\n", "\n\n")           # same words, another file
        self.red("p2.tape")

    def test_decoded_word_differs_from_the_chips(self):
        lines = open(os.path.join(self.out, "p2.pops")).read().splitlines()
        f = lines[4].split()
        f[4] = "%04X" % (int(f[4], 16) ^ 2)
        lines[4] = " ".join(f)
        write(os.path.join(self.out, "p2.pops"), "\n".join(lines) + "\n")
        self.red("p2.words")

    def test_p1_does_not_reproduce_the_flags(self):
        shutil.copy(os.path.join(self.out, "p2.pops"), os.path.join(self.out, "p1.pops"))
        self.red("p1.words")

    def test_missing_pops_file(self):
        os.remove(os.path.join(self.out, "p1.pops"))
        self.red("p1.words")

    def test_checkpoints_not_all_matching(self):
        edit(os.path.join(self.out, "p1.log"), "baseline_checkpoints=9/9", "baseline_checkpoints=8/9")
        self.red("p1.checkpoints")

    def test_more_than_the_one_operation_changed(self):
        edit(os.path.join(self.out, "p2.log"), "changed_ops=1", "changed_ops=2")
        self.red("p2.edit")

    def test_step_failed(self):
        edit(os.path.join(self.out, "rc.txt"), "p2 0", "p2 1")
        self.red("p2.run")

    def test_a_decoder_that_drives_a_pad_without_a_horizon(self):
        edit(os.path.join(self.out, "p2.log"), "horizon=none", "horizon=12000:uo_out[4]")
        self.red("p2.horizon")

    def test_fast_host_words_differ(self):
        edit(os.path.join(self.out, "p1f.pops"), "0555", "0554")
        self.red("p1f.words")

    def test_transmitter_without_the_expected_horizon(self):
        edit(os.path.join(self.out, "a.log"), "horizon=13076:uo_out[4]", "horizon=none")
        self.red("a.horizon")
        edit(os.path.join(self.out, "a.log"), "horizon=none", "horizon=13077:uo_out[4]")
        self.red("a.horizon")

    def test_red_check_r1_not_red(self):
        shutil.copy(os.path.join(self.out, "p1.pops"), os.path.join(self.out, "r1.pops"))
        self.red("r1.red")

    def test_red_check_r1_on_an_unmoved_tape(self):
        shutil.copy(os.path.join(TA, "tape.words"), os.path.join(self.out, "ta-moved.words"))
        self.red("r1.tape")

    def test_red_check_r2_not_red(self):
        shutil.copy(os.path.join(TB, "tape.words"), os.path.join(self.out, "r2.words"))
        self.red("r2.red")

    def test_red_check_r3_not_refused(self):
        write(os.path.join(self.out, "r3.log"), ok_line("flip"))
        edit(os.path.join(self.out, "rc.txt"), "r3 2", "r3 0")
        self.red("r3.refused")

    def test_red_check_r3_on_an_unflipped_tape(self):
        shutil.copy(os.path.join(TA, "tape.words"), os.path.join(self.out, "ta-cpflip.words"))
        self.red("r3.tape")


class FlipCp(unittest.TestCase):
    def test_flipcp_changes_one_bit_of_the_first_checkpoint(self):
        out = os.path.join(tempfile.mkdtemp(prefix="d3t-"), "f.words")
        p = subprocess.run([sys.executable, "-I", JUDGE, "flipcp", os.path.join(TA, "tape.words"), out],
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        a, b = words_of(os.path.join(TA, "tape.words")), words_of(out)
        t = tapedec.decode(a)[0]
        cp = [i for i, c, name in t.recs if name == "CHECKPOINT" and c == 4096][0]
        self.assertEqual([i for i in range(len(a)) if a[i] != b[i]], [cp + 2])
        self.assertEqual(a[cp + 2] ^ b[cp + 2], 1)


class Passive(unittest.TestCase):
    """claim pair.passive ("the chip drove no pad", LISTEN off) rests on `d3table.py passive DIR`: rc 0 only for a
    recording whose Verilog run kept every driven pad at 0 and held the LISTEN pin at 0"""

    def run_passive(self, d):
        p = subprocess.run([sys.executable, "-I", JUDGE, "passive", d], capture_output=True, text=True, timeout=120)
        return p.returncode, p.stdout + p.stderr

    def test_the_receive_recording_is_passive(self):
        rc, out = self.run_passive(TA)
        self.assertEqual(rc, 0, out)
        self.assertRegex(out.strip().splitlines()[-1], r"^PASSIVE .* pad_values=000000 listen_held_0=yes verdict=passive$")

    def test_a_transmit_recording_is_not(self):
        tx = os.path.join(ROOT, "docs", "plans", "w7-a3", "set4", "W-01.r19.9O2.3M.p25")
        self.assertTrue(os.path.isdir(tx), tx)
        rc, out = self.run_passive(tx)
        self.assertEqual(rc, 1, out)
        self.assertRegex(out.strip().splitlines()[-1], r"^PASSIVE .* pad_values=000000,000010 listen_held_0=yes verdict=NOT-passive$")

    def test_a_recording_with_listen_active_is_reported(self):
        d = tempfile.mkdtemp(prefix="d3t-")
        shutil.copy(os.path.join(TA, "refpads.txt.gz"), d)
        with open(os.path.join(d, "provenance.json"), "w") as f:
            f.write(open(os.path.join(TA, "provenance.json")).read().replace('"ui_in[4] held 0"', '"ui_in[4] held 1"'))
        rc, out = self.run_passive(d)
        self.assertEqual(rc, 1, out)
        self.assertIn("listen_held_0=no", out.strip().splitlines()[-1])


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    res = unittest.TextTestRunner(verbosity=1, stream=sys.stdout).run(suite)
    bad = len(res.failures) + len(res.errors)
    print("D3TABLETEST SUMMARY tests=%d pass=%d fail=%d" % (res.testsRun, res.testsRun - bad, bad))
    sys.exit(1 if bad else 0)

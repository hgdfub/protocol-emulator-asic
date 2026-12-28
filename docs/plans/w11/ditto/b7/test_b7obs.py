#!/usr/bin/env python3
"""Tests of b7obs.py (W11-DITTO B7 stage 2): what one shadow run showed, as the key=value file that b7cmp.py reads.
No simulator. From the repository root:  python3 -I docs/plans/w11/ditto/b7/test_b7obs.py
Last line: 'B7OBSTEST SUMMARY tests=N pass=P fail=F'.
Inputs: the committed passive tapes (rec/, stage 1; the cycles of START, of the first SCL rise and of the end of
the ninth clock are those of REC.md section 4); an archived listing of the SHADOW build (the model receipt's run,
docs/plans/w4-ev9); constructed outputs of the three ways of running (a what-if report and trace, a model export,
a record directory with the host's latch read and the bench's probe log). The latch values in them are made up
for the test and differ from each other on purpose."""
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
TOOL = os.path.join(HERE, "b7obs.py")
DEFECT = os.path.join(HERE, "rec", "b7-defect-passive")
CONTROL = os.path.join(HERE, "rec", "b7-control-passive")
LST = os.path.join(ROOT, "docs", "plans", "w4-ev9", "raw", "w4ev9-g-20261123072214", "res", "w3p", "fetched", "out", "w3p",
                   "w3p", "build", "i2c_master_shadow", "i2c_master_shadow.lst")
TMP = tempfile.mkdtemp(prefix="b7obs-")


def run(*args):
    p = subprocess.run([sys.executable, "-I", TOOL, *args], capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def obs(path):
    with open(path) as f:
        return dict(line.rstrip("\n").split("=", 1) for line in f if line.strip() and not line.startswith("#"))


def wr(name, text):
    p = os.path.join(TMP, name)
    with open(p, "w") as f:
        f.write(text)
    return p


WHATIF = """WHATIF LATCH run=recorded kind=0 cycle=0 core=0 pc=0x00 vpin=0 expected=0 observed=0 err=0 code=0x00 divcnt=0 attn_first=none
WHATIF LATCH run=whatif kind=2 cycle=21400 core=0 pc=0x15 vpin=1 expected=1 observed=0 err=-3 code=0x00 divcnt=4 attn_first=21401
WHATIF RESULT OK tape=x id=0x443C9DAA cycles=25856 baseline_checkpoints=7/7 ops=85 changed_ops=83 pops=0 pops_rejected=0 pop_mode=recorded horizon=none first_q_diff=1500
"""


def trace(pcs, n=21400):
    """a trace in which core0's PC is 0x01 except in the cycles of pcs"""
    out = ["# ditto trace 1", "period 25", "cycles %d" % n]
    for c in range(n):
        out.append("%d 0190 0190 - %012X" % (c, (pcs.get(c, 1) << 23) | 0x7F))
    return wr("t.trace", "\n".join(out) + "\n")


class Obs(unittest.TestCase):
    def test_01_cyclesim(self):
        tr = trace({21379: 0x1C, 21380: 0x1D, 21381: 0x14, 21382: 0x14, 21383: 0x14})
        o = os.path.join(TMP, "c.obs")
        rc, out = run("cyclesim", "--session", "defect", "--whatif", wr("w.txt", WHATIF), "--trace", tr,
                      "--tape", os.path.join(DEFECT, "tape.words"), "--listing", LST, "--out", o)
        self.assertEqual(rc, 0, out)
        d = obs(o)
        self.assertEqual((d["way"], d["session"]), ("cyclesim", "defect"))
        self.assertEqual([d["latch." + k] for k in ("kind", "cycle", "core", "pc", "vpin", "expected", "observed", "err", "code")],
                         ["2", "21400", "0", "0x15", "1", "1", "0", "-3", "0x00"])        # the whatif line, not the recorded one
        self.assertEqual((d["divcnt"], d["attn_first"]), ("4", "21401"))
        self.assertEqual((d["tape.start_cycle"], d["tape.scl_rise1_cycle"], d["tape.ninth_clock_end"]), ("21191", "21341", "23041"))
        self.assertEqual((d["pc0.c21379"], d["pc0.c21380"], d["pc0.c21381"], d["pc0.c21383"], d["pc0.c21378"]),
                         ("0x1C", "0x1D", "0x14", "0x14", "0x01"))
        self.assertEqual(d["listing.0x14"], "4000 bit: WAIT TICK")
        self.assertEqual(d["listing.0x1C"], "C530 INB vp1, ss vp0.OUT=0")
        self.assertEqual(d["listing.0x0E"], "D301 INIT vp1, LOW")
        self.assertIn("B7OBS way=cyclesim session=defect", out)

    def test_02_model(self):
        st = wr("m.state", "# protoemu tools/modelrun: Model.export of the final state (cycle counter 24173)\n"
                           "PC0 0x2\nLATCH.KIND 0x1\nLATCH.CYCLE 0x5387\nLATCH.CORE 0x0\nLATCH.PC 0x14\nLATCH.VPIN 0x0\n"
                           "LATCH.EXPECTED 0x0\nLATCH.OBSERVED 0x1\nLATCH.ERR 0x1FE\nLATCH.CODE 0x0\nDIVCNT 0x7\nOP_REJ 0\n")
        o = os.path.join(TMP, "m.obs")
        rc, out = run("model", "--session", "control", "--export", st, "--tape", os.path.join(CONTROL, "tape.words"), "--out", o)
        self.assertEqual(rc, 0, out)
        d = obs(o)
        self.assertEqual((d["way"], d["session"]), ("model", "control"))
        self.assertEqual([d["latch." + k] for k in ("kind", "cycle", "core", "pc", "vpin", "expected", "observed", "err", "code")],
                         ["1", "21383", "0", "0x14", "0", "0", "1", "-2", "0x00"])
        self.assertEqual((d["divcnt"], d["op_rej"]), ("7", "0"))
        self.assertEqual((d["tape.start_cycle"], d["tape.scl_rise1_cycle"], d["tape.ninth_clock_end"]), ("21249", "21369", "22218"))
        self.assertNotIn("attn_first", d)
        self.assertFalse([k for k in d if k.startswith(("pc0.", "listing."))])

    def test_06_model_with_states_per_cycle(self):
        """--probe DIR: the model's exported state after 'run N' for some N (the receipt's locate probe): core0's PC
        in cycle N, and the first N whose state holds a latch entry"""
        d = os.path.join(TMP, "probe")
        os.makedirs(d, exist_ok=True)
        pcs = {21379: 0x1C, 21380: 0x1D, 21381: 0x14, 21382: 0x14, 21383: 0x14, 21384: 0x14, 21385: 0x14}
        for n, pc in pcs.items():
            with open(os.path.join(d, "%d.state" % n), "w") as f:
                f.write("# export (cycle counter %d)\nCYCLE 0x%X\nLATCH.KIND 0x%d\ncore0.PC 0x%X\ncore1.PC 0x0\n" % (n, n, 1 if n >= 21384 else 0, pc))
        st = wr("m2.state", "LATCH.KIND 0x1\nLATCH.CYCLE 0x5387\nLATCH.CORE 0x0\nLATCH.PC 0x14\nLATCH.VPIN 0x0\nLATCH.EXPECTED 0x0\n"
                            "LATCH.OBSERVED 0x1\nLATCH.ERR 0x2\nLATCH.CODE 0x0\nDIVCNT 0x10\nOP_REJ 0x0\n")
        o = os.path.join(TMP, "m2.obs")
        rc, out = run("model", "--session", "defect", "--export", st, "--tape", os.path.join(DEFECT, "tape.words"), "--probe", d, "--out", o)
        self.assertEqual(rc, 0, out)
        x = obs(o)
        self.assertEqual((x["pc0.c21379"], x["pc0.c21380"], x["pc0.c21381"], x["pc0.c21383"]), ("0x1C", "0x1D", "0x14", "0x14"))
        self.assertEqual(x["attn_first"], "21384")
        self.assertEqual((x["divcnt"], x["op_rej"]), ("16", "0"))
        # a state whose own cycle counter is not its file's N is refused
        with open(os.path.join(d, "21380.state"), "w") as f:
            f.write("CYCLE 0x%X\nLATCH.KIND 0x0\ncore0.PC 0x1D\n" % 21381)
        rc, out = run("model", "--session", "defect", "--export", st, "--tape", os.path.join(DEFECT, "tape.words"), "--probe", d, "--out", o)
        self.assertEqual(rc, 2, out)
        # no latch entry in any probed state: none
        for n in pcs:
            with open(os.path.join(d, "%d.state" % n), "w") as f:
                f.write("CYCLE 0x%X\nLATCH.KIND 0x0\ncore0.PC 0x02\n" % n)
        rc, out = run("model", "--session", "control", "--export", st, "--tape", os.path.join(CONTROL, "tape.words"), "--probe", d, "--out", o)
        self.assertEqual(rc, 0, out)
        self.assertEqual(obs(o)["attn_first"], "none")

    def test_03_rtl(self):
        rec = os.path.join(TMP, "rec")
        os.makedirs(rec, exist_ok=True)
        shutil.copy(os.path.join(DEFECT, "tape.words"), rec)
        R = 11
        with open(os.path.join(rec, "result.json"), "w") as f:
            json.dump({"saved": {"latch": [0x0000, 0x000C, 0x0000, 0x5387, (1 << 14) | (1 << 8) | 0x14, 0x0002, 0x0300]}}, f)
        with gzip.open(os.path.join(rec, "probe.txt.gz"), "wt") as f:
            f.write("# W6-C5 probe log\n0 p0=xx p1=xx p2=xx\n12 p0=00 p1=00 p2=00\nK 1024 %x\n" % (1024 - R))
            f.write("%d p0=1c p1=00 p2=00\n%d p0=1d p1=00 p2=00\n%d p0=14 p1=00 p2=00\nK 22528 %x\nend 26000\n"
                    % (21379 + R, 21380 + R, 21381 + R, 22528 - R))
        o = os.path.join(TMP, "r.obs")
        rc, out = run("rtl", "--session", "defect", "--record", rec, "--listing", LST, "--out", o)
        self.assertEqual(rc, 0, out)
        d = obs(o)
        self.assertEqual((d["way"], d["session"]), ("rtl", "defect"))
        self.assertEqual([d["latch." + k] for k in ("kind", "cycle", "core", "pc", "vpin", "expected", "observed", "err", "code")],
                         ["1", "21383", "0", "0x14", "0", "0", "1", "2", "0x00"])
        self.assertEqual((d["divcnt"], d["attn"], d["listen"], d["op_rej"]), ("3", "1", "1", "0"))
        self.assertEqual((d["pc0.c21378"], d["pc0.c21379"], d["pc0.c21380"], d["pc0.c21381"], d["pc0.c21383"]),
                         ("0x00", "0x1C", "0x1D", "0x14", "0x14"))
        self.assertNotIn("attn_first", d)
        self.assertEqual(d["tape.start_cycle"], "21191")

    def test_04_tape_cycles_follow_the_tape(self):
        """the control's tape gives the control's cycles whatever the session is called"""
        o = os.path.join(TMP, "x.obs")
        rc, out = run("cyclesim", "--session", "defect", "--whatif", wr("w.txt", WHATIF),
                      "--tape", os.path.join(CONTROL, "tape.words"), "--out", o)
        self.assertEqual(rc, 0, out)
        self.assertEqual(obs(o)["tape.start_cycle"], "21249")

    def test_05_refusals(self):
        o = os.path.join(TMP, "no.obs")
        bad = WHATIF.replace("WHATIF RESULT OK", "WHATIF RESULT REFUSED")
        for args in (("cyclesim", "--session", "defect", "--whatif", wr("bad.txt", bad), "--tape", os.path.join(DEFECT, "tape.words")),
                     ("cyclesim", "--session", "defect", "--whatif", wr("bad2.txt", WHATIF.splitlines()[0] + "\n" + WHATIF.splitlines()[2] + "\n"),
                      "--tape", os.path.join(DEFECT, "tape.words")),
                     ("cyclesim", "--session", "defect", "--whatif", wr("bad3.txt", WHATIF.replace("LATCH run=whatif", "LATCH-UNAVAILABLE run=whatif")),
                      "--tape", os.path.join(DEFECT, "tape.words")),
                     ("model", "--session", "defect", "--export", wr("bad.state", "PC0 0x2\n"), "--tape", os.path.join(DEFECT, "tape.words")),
                     ("rtl", "--session", "defect", "--record", os.path.join(TMP, "no-such-record")),
                     ("model", "--session", "other", "--export", wr("ok.state", "LATCH.KIND 0x0\n"), "--tape", os.path.join(DEFECT, "tape.words"))):
            if os.path.exists(o):
                os.remove(o)
            rc, out = run(*args, "--out", o)
            self.assertEqual(rc, 2, "%s: %s" % (args[:4], out))
            self.assertIn("B7OBS REFUSED", out)
            self.assertFalse(os.path.exists(o))


if __name__ == "__main__":
    res = unittest.main(exit=False, verbosity=1).result
    n = res.testsRun
    f = len(res.failures) + len(res.errors)
    print("B7OBSTEST SUMMARY tests=%d pass=%d fail=%d" % (n, n - f, f))
    sys.exit(1 if f else 0)

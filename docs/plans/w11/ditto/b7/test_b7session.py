#!/usr/bin/env python3
"""Tests of b7session.py (W11-DITTO B7 stage 2): the host session that puts core0 in SHADOW, as frames for the
on-chip run, as an operations script for the offline replay and as lines for the reference model. No simulator and
no SHADOW run. From the repository root:  python3 -I docs/plans/w11/ditto/b7/test_b7session.py
Last line: 'B7SESSIONTEST SUMMARY tests=N pass=P fail=F'.
Expected values: the configuration and its order from the model receipt's own code (test/predefect/
run_predefect.py config_lines, 40 MHz); frame layout and operation cycles from the bench's test/rec/hostframes.py
(isa Appendix A); where the recorder set-up ends and the two map operations from the stage-1 record
(rec/b7-defect-passive: frames.json, tape.words); a stand-in program of 65 words (the real one is assembled on the
build machine)."""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "test", "rec"))
sys.path.insert(0, HERE)
import hostframes as hf   # noqa: E402
import tapedec            # noqa: E402

try:
    import b7session
    import b7rec
except Exception as e:      # the red run
    b7session = None
    IMPORT_ERROR = repr(e)

REC = os.path.join(HERE, "rec", "b7-defect-passive")
STIM = os.path.join(HERE, "rec", "stim", "defect.json")
WORDS = [(0x4000 + 7 * j) & 0xFFFF for j in range(65)]
WRAP = (0x02, 0x40)
R = 11


def rd(p):
    with open(p) as f:
        return f.read()


def sess():
    return b7session.session(REC, WORDS, WRAP)


class Session(unittest.TestCase):
    def setUp(self):
        if b7session is None:
            self.fail("b7session.py does not import: " + IMPORT_ERROR)

    def test_01_frames_follow_the_receipt(self):
        s = sess()
        fr = [hf.Frame("x", m) for m in s["mosi"]]
        want = [hf.wprog(0, 0, WORDS)]
        for a, d in ((0x12, 0x0003), (0x11, 0x0087), (0x00, 0x0390), (0x01, 0x0005), (0x02, 0x1400), (0x03, 0x0000),
                     (0x04, 0x2400), (0x05, 0x0000), (0x06, 0x0000), (0x10, 0x4002), (0x18, 0x0003), (0x19, 0x0114)):
            want.append(hf.wcfg(0, a, [d]))
        want += [hf.wcfg(3, 0x03, [0x2100]), hf.wreg(0, 2, 37500), hf.xfer(0, 3, 0, 2, [0xA081, 0x5582]),
                 hf.ctrl(0, 0x06), hf.ctrl(0, 0x01)]
        self.assertEqual([f.mosi for f in fr], [f.mosi for f in want])

    def test_02_schedule_starts_where_the_recorder_setup_ends(self):
        s = sess()
        fj = json.loads(rd(os.path.join(REC, "frames.json")))
        hifclr = [e for e in fj if e["name"] == "HIFCLR"][0]
        self.assertEqual(s["first"][0], hifclr["end"] + 1)
        self.assertEqual(s["first"][0], 1829)
        for k in range(1, len(s["first"])):
            self.assertEqual(s["first"][k], s["first"][k - 1] + hf.schedule(8 * len(s["mosi"][k - 1]))[2])
        self.assertLess(s["end"], 20000 - 1000)
        # the bench's driver did run its frames back to back in the stage-1 record (the assumption of this schedule)
        for a, b in zip(fj[3:7], fj[4:7]):
            self.assertEqual(b["first"], a["end"] + 1)

    def test_03_ops_script(self):
        s = sess()
        ops = []
        for line in s["ops_lines"]:
            t = line.split("#")[0].split()
            if t:
                self.assertEqual(t[0], "op")
                ops.append((int(t[1], 0), (int(t[2], 0), int(t[3], 0), int(t[4], 0))))
        (tape,) = tapedec.decode([int(x, 16) for x in rd(os.path.join(REC, "tape.words")).split()])
        self.assertEqual(ops[:2], [(c, tuple(o)) for c, o in tape.ops])
        self.assertEqual(len(ops), 2 + 65 + 13 + 1 + 2 + 2)
        self.assertEqual(ops[2], (1829 + 8 + 8 * 31 + 2 - R, (0, 0, WORDS[0])))
        self.assertEqual(ops[2 + 64], (1829 + 8 + 8 * (16 + 16 * 64 + 15) + 2 - R, (0, 64, WORDS[64])))
        self.assertEqual([o for c, o in ops[67:80]],
                         [(1, 0x012, 3), (1, 0x011, 0x87), (1, 0x000, 0x390), (1, 0x001, 5), (1, 0x002, 0x1400), (1, 0x003, 0),
                          (1, 0x004, 0x2400), (1, 0x005, 0), (1, 0x006, 0), (1, 0x010, 0x4002), (1, 0x018, 3), (1, 0x019, 0x114),
                          (1, 0x303, 0x2100)])
        self.assertEqual([o for c, o in ops[80:]], [(6, 0x002, 37500), (3, 0x000, 0xA081), (3, 0x000, 0x5582), (2, 0x006, 0), (2, 0x001, 0)])
        cyc = [c for c, o in ops]
        self.assertEqual(cyc, sorted(cyc))
        self.assertTrue(all(b - a >= 4 for a, b in zip(cyc, cyc[1:])))
        self.assertLess(cyc[-1], 19000)
        self.assertEqual(s["start_cycle"], cyc[-1])

    def test_04_spec_for_the_on_chip_run(self):
        s = sess()
        stim = json.loads(rd(STIM))
        sp = b7rec.spec("b7-defect-shadow", stim, 123, session=s)
        st = sp["steps"]
        kinds = [(x["op"], x.get("kind")) for x in st]
        i = kinds.index(("frame", "hifclr"))
        self.assertEqual(kinds[i + 1:i + 1 + 18], [("frame", "wprog")] + [("frame", "wcfg")] * 13 + [("frame", "wreg"), ("frame", "xfer"), ("frame", "ctrl"), ("frame", "ctrl")])
        self.assertEqual(st[i + 1]["args"], [0, 0, WORDS])
        self.assertEqual(st[i + 16]["args"], [0, 3, 0, 2, [0xA081, 0x5582]])
        self.assertEqual((st[i + 17]["args"], st[i + 18]["args"]), ([0, 6], [0, 1]))
        self.assertEqual(kinds[i + 19:i + 23], [("idle", None), ("mark_cycle", None), ("events", None), ("idle", None)])
        self.assertEqual(st[i + 19]["cycles"], 123)
        # the recorder is closed where the passive recording closed it (same steps up to RECCLOSE, so the tape of the
        # on-chip run has the cycles of the passive tape); the two reads of the result come after it
        self.assertEqual(kinds[i + 23:i + 25], [("frame", "recclose"), ("poll", None)])
        self.assertEqual(st[i + 25], {"op": "read", "ra": 0x30, "n": 7, "save": "latch", "label": "READ the divergence latch"})
        self.assertEqual(st[i + 26], {"op": "read", "ra": 0x00, "n": 2, "save": "core0", "label": "READ CORE_STAT and PC of core0"})
        self.assertEqual(kinds[i + 27:], [("idle", None)])
        passive = b7rec.spec("b7-defect-passive", stim, 18171)["steps"]
        self.assertEqual(st[i + 20:i + 25], passive[7:12])
        # the idle that puts stimulus time 0 where the passive recording had it: the driver is in bench cycle
        # 19999 (the mark bus_base of the stage-1 record) after the session's last frame and the idle
        res = json.loads(rd(os.path.join(REC, "result.json")))
        self.assertEqual(b7session.idle_for(s, res["marks"]["bus_base"]), 19999 - s["end"])
        self.assertEqual(json.loads(rd(os.path.join(REC, "spec.json")))["steps"][6], {"op": "idle", "cycles": 19999 - 1828})
        self.assertEqual(sp["kind"], "b7-shadow")
        self.assertEqual(st[0], {"op": "reset", "cycles": 8, "ui": 0x50, "uio": 0x0C})
        # the passive spec is unchanged
        self.assertEqual(b7rec.spec("b7-defect-passive", stim, 18171)["kind"], "b7-passive")
        self.assertEqual(len(b7rec.spec("b7-defect-passive", stim, 18171)["steps"]), 13)

    def test_05_model_script(self):
        s = sess()
        base = [x for x in rd(os.path.join(REC, "x2-model.script")).splitlines()]
        lines = b7session.model_script(REC, s)
        self.assertEqual([x for x in lines if not (x.startswith("op ") and x not in base) and not x.startswith("# W11")], base)
        new = [x.split() for x in lines if x.startswith("op ") and x not in base]
        self.assertEqual(len(new), 65 + 13 + 1 + 2 + 2)
        self.assertTrue(all(t[2] == "raw" for t in new))
        got = [(int(t[1]), (int(t[3], 0), int(t[4], 0), int(t[5], 0))) for t in new]
        ops = []
        for line in s["ops_lines"]:
            t = line.split("#")[0].split()
            if t:
                ops.append((int(t[1], 0), (int(t[2], 0), int(t[3], 0), int(t[4], 0))))
        self.assertEqual(got, ops[2:])

    def test_06_latch_words(self):
        """the READ of 0x30..0x36 decoded as hw/rtl/boundary.ml packs it (isa A.9): 0x31 [3] ATTN; 0x32:0x33 cycle;
        0x34 kind [15:14], core [13:12], vpin [11:10], expected [9], observed [8], PC [7:0]; 0x35 err; 0x36 divergence
        counter [15:8], code [7:0]. Checked on a constructed example"""
        w = [0x0000, 0x000C, 0x0000, 0x5367, (1 << 14) | (0 << 12) | (0 << 10) | (0 << 9) | (1 << 8) | 0x14, 0x0002, 0x0100]
        d = b7session.latch_of_words(w)
        self.assertEqual(d, {"attn": 1, "listen": 1, "busy": 0, "op_rej": 0, "kind": 1, "cycle": 0x5367, "core": 0, "vpin": 0,
                             "expected": 0, "observed": 1, "pc": 0x14, "err": 2, "divcnt": 1, "code": 0})
        self.assertEqual(b7session.latch_of_words([0, 3, 0, 0, 0, 0, 0])["op_rej"], 1)       # CHIP_STAT [0] OP_REJ, [1] BUSY
        self.assertEqual(b7session.latch_of_words([0, 2, 0, 0, 0, 0, 0])["busy"], 1)
        self.assertEqual(b7session.latch_of_words([0, 4, 0, 0, 0, 0, 0])["kind"], 0)
        self.assertEqual(b7session.latch_of_words([0, 0, 0, 0, 0, 0xFFFE, 0])["err"], -2)

    def cond(self, name, lines, *extra):
        import subprocess
        import tempfile
        d = tempfile.mkdtemp(prefix="b7s-")
        ops = os.path.join(d, name + ".ops")
        with open(ops, "w") as f:
            f.write("\n".join(lines) + "\n")
        hexf = os.path.join(d, "w.hex")
        with open(hexf, "w") as f:
            f.write("".join("%04X\n" % w for w in WORDS))
        p = subprocess.run([sys.executable, "-I", os.path.join(HERE, "b7session.py"), "cond", ops, "--words", hexf, "--wrap", "0x02,0x40",
                            "--start-max", "21068", *extra], capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr

    def test_08_conditions_of_the_expectation(self):
        """EXPECT-derivation.md section 7 and main's message of 2026-12-22: what the session must keep"""
        s = sess()
        rc, out = self.cond("good", s["ops_lines"])
        self.assertEqual(rc, 0, out)
        self.assertNotIn("B7COND wrong", out)
        self.assertRegex(out.strip().splitlines()[-1], r"^B7COND SUMMARY name=good checks=7 ok=7 wrong=0 verdict=PASS$")
        L = s["ops_lines"]
        idx = lambda pat: [i for i, x in enumerate(L) if x.startswith("op ") and pat in x]      # noqa: E731

        def moved(i, cyc):
            t = L[i].split()
            return L[:i] + L[i + 1:] + ["op %d %s" % (cyc, " ".join(t[2:]))]

        start = s["start_cycle"]
        (i_el,) = idx(" 1 0x019 ")
        (i_tr,) = idx(" 6 0x002 ")
        (i_p2,) = idx(" 3 0x000 0x5582")
        (i_ms,) = idx(" 2 0x006 ")
        (i_st,) = idx(" 2 0x001 ")
        (i_per,) = idx(" 1 0x002 ")
        i_w = idx(" 0 0x007 ")[0]
        for name, lines, want in (
                ("start-late", moved(i_st, 21069), "start-cycle"),
                ("op-after-start", L + ["op %d 1 0x019 0x0114" % (start + 500)], "nothing-after-start"),
                ("push-after-start", moved(i_p2, start + 300), "nothing-after-start"),
                ("push-missing", L[:i_p2] + L[i_p2 + 1:], "tx-words"),
                ("window", L[:i_el] + [L[i_el].replace("0x0114", "0x0214")] + L[i_el + 1:], "configuration"),
                ("nco", L[:i_per] + [L[i_per].replace("0x1400", "0x1900")] + L[i_per + 1:], "configuration"),
                ("config-missing", L[:i_el] + L[i_el + 1:], "configuration"),
                ("tr-missing", L[:i_tr] + L[i_tr + 1:], "tr"),
                ("tr-value", L[:i_tr] + [L[i_tr].replace("0x927C", "0x0000")] + L[i_tr + 1:], "tr"),
                ("core-reset", L[:i_ms] + ["op %d 2 0x003 0x0000" % (int(L[i_ms].split()[1]) - 4)] + L[i_ms:], "core-control"),
                ("no-shadow", L[:i_ms] + L[i_ms + 1:], "core-control"),
                ("program-word", L[:i_w] + [L[i_w][:-4] + "FFFF"] + L[i_w + 1:], "program")):
            rc, out = self.cond(name, lines)
            self.assertEqual(rc, 1, "%s: %s" % (name, out))
            self.assertIn("B7COND wrong %s:" % want, out, name)
            self.assertIn("verdict=FAIL", out.strip().splitlines()[-1])

    def test_09_probe_scripts_of_the_model(self):
        """the model's state in a given cycle: the script cut at 'run N' (as the receipt's locate probe did): the
        operations before cycle N and the pad changes before N periods, nothing else changed"""
        s = sess()
        full = b7session.model_script(REC, s)
        cut = b7session.probe_script(full, 21379)
        self.assertEqual([x for x in cut if x.startswith("run ")], ["run 21379"])
        self.assertEqual([x for x in cut if x.startswith("period ")], ["period 25"])
        self.assertEqual([x for x in cut if x.startswith("op ")], [x for x in full if x.startswith("op ")])       # all before START < 21379
        pads = [x for x in cut if x.startswith("pad ")]
        self.assertEqual(pads, [x for x in full if x.startswith("pad ") and int(x.split()[1]) < 21379 * 25])
        self.assertIn("pad 533475 uio_in_2 1", pads)             # SCL rise 1: M cycle 21341, pad time (21341 - 2) * 25
        self.assertLess(len(pads), len([x for x in full if x.startswith("pad ")]))
        early = b7session.probe_script(full, 14000)
        self.assertEqual(len([x for x in early if x.startswith("op ")]), len([x for x in full if x.startswith("op ") and int(x.split()[1]) < 14000]))
        self.assertLess(len([x for x in early if x.startswith("op ")]), 85)
        with self.assertRaises(b7session.Refused):
            b7session.probe_script(full, 0)
        with self.assertRaises(b7session.Refused):
            b7session.probe_script(full, 25857)                  # beyond the recording

    def test_10_the_state_kept_per_cycle_holds_the_latch(self):
        """the lines kept of a model export for the per-cycle states. The first shadow job (w11b7s2-a1) kept them
        with a shell filter that dropped every LATCH line, and the model's comparison was refused. The export's
        format: tools/modelrun --export, as in that job's out/b7s2/model/defect.state"""
        export = ["# protoemu tools/modelrun: Model.export of the final state (cycle counter 21384)", "EVT 0x0", "CYCLE 0x5388",
                  "VIS_PREV 0x190", "LATCH.KIND 0x1", "LATCH.CYCLE 0x5387", "LATCH.CORE 0x0", "LATCH.PC 0x14", "LATCH.VPIN 0x0",
                  "LATCH.EXPECTED 0x0", "LATCH.OBSERVED 0x1", "LATCH.ERR 0x2", "LATCH.CODE 0x0", "DIVCNT 0x1", "TP0 0x0",
                  "OP_REJ 0x0", "LISTEN_EN 0x1", "core0.PC 0x14", "core0.RUN 0x2", "core0.DOUT 0x4000", "core0.X 0x5582",
                  "core0.MODE 0x1", "core1.PC 0x0", "core1.DOUT 0x0", "core1.MODE 0x0"]
        self.assertTrue(hasattr(b7session, "keep_state"), "b7session.keep_state is missing")
        kept = b7session.keep_state(export)
        self.assertEqual(kept, ["CYCLE 0x5388", "LATCH.KIND 0x1", "LATCH.CYCLE 0x5387", "LATCH.CORE 0x0", "LATCH.PC 0x14",
                                "LATCH.VPIN 0x0", "LATCH.EXPECTED 0x0", "LATCH.OBSERVED 0x1", "LATCH.ERR 0x2", "LATCH.CODE 0x0",
                                "DIVCNT 0x1", "OP_REJ 0x0", "core0.PC 0x14", "core0.DOUT 0x4000", "core0.MODE 0x1"])
        for gone in ("LATCH.KIND 0x1", "CYCLE 0x5388", "core0.PC 0x14", "DIVCNT 0x1"):
            with self.assertRaises(b7session.Refused, msg=gone):
                b7session.keep_state([x for x in export if x != gone])
        # and through the command line, as the job calls it
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            src, dst = os.path.join(d, "full.state"), os.path.join(d, "kept.state")
            with open(src, "w") as f:
                f.write("\n".join(export) + "\n")
            p = subprocess.run([sys.executable, "-I", os.path.join(HERE, "b7session.py"), "keep", src, dst], capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertEqual(rd(dst).splitlines(), kept)
            with open(src, "w") as f:
                f.write("\n".join(x for x in export if not x.startswith("LATCH.")) + "\n")
            p = subprocess.run([sys.executable, "-I", os.path.join(HERE, "b7session.py"), "keep", src, dst], capture_output=True, text=True)
            self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
            self.assertIn("B7SESSION REFUSED", p.stdout)

    def test_07_refusals(self):
        with self.assertRaises(b7session.Refused):
            b7session.session(REC, [], WRAP)
        with self.assertRaises(b7session.Refused):
            b7session.session(REC, [0] * 257, WRAP)
        with self.assertRaises(b7session.Refused):
            b7session.session(os.path.join(HERE, "rec", "no-such"), WORDS, WRAP)


if __name__ == "__main__":
    res = unittest.main(exit=False, verbosity=1).result
    n = res.testsRun
    f = len(res.failures) + len(res.errors)
    print("B7SESSIONTEST SUMMARY tests=%d pass=%d fail=%d" % (n, n - f, f))
    sys.exit(1 if f else 0)

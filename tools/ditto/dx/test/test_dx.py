#!/usr/bin/env python3
"""Tests of the what-if replay ditto_dx_cli.exe (W11-DITTO B1), through its command line, on archival recordings of
the frozen RTL. Needs the built tool (Hardcaml; build machine or the HDL image), from the root of a tree whose
hw/rtl/design_id.ml holds the design ID (tools/design-id/set_design_id.py hw):
    dune build ./tools/ditto/dx/ditto_dx_cli.exe && python3 tools/ditto/dx/test/test_dx.py
DX_EXE overrides the path of the tool. Last line: 'DXTEST SUMMARY tests=N pass=P fail=F'.

Where the expected values come from (none is taken from this tool's own output):
  - the words the chip delivered: result.json 'pops' of each recording (read by the bench's host over SPI in the
    Verilog simulation of the RTL);
  - the tape the chip recorded with the other sample point: tape.words of the second R3 recording (TB), made two
    days after the first (TA) with the same R3 seed;
  - the cycle in which the transmit program first drives a pad: refpads.txt.gz of that row's own Verilog run;
  - cycles of records and host operations: the independent decoder test/rec/tapedec.py;
  - the word a moved input edge must give: docs/plans/w7-a5b/README.md 1.1 (frame 14: the engine's parity sample
    read data bit 8 = 0, the parity bit is 1; with the edge one cycle earlier it reads the parity bit, so PE = 0
    and the word is the 0x554 that the recordings without the fault deliver);
  - W11-DITTO B4/B7 (--ops-script, --hold-m, the latch lines): the host frames of each recording, frames.json as
    the bench's host wrote it, turned into operations by the bench's own test/rec/hostframes.py (isa Appendix A;
    an XFER frame pops min(n_rx, rx_avail) words, rx_avail taken in the cycle byte 0 completes, A.6.8); the tape
    and the words of the chip run; the synchronizer rule of tape 2.3/5.10 for a strapped pin; isa 8.9: a session
    without a shadow core and without a firmware divergence instruction leaves the latch empty."""
import gzip
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "test", "rec"))
import tapedec            # noqa: E402
import hostframes as hf   # noqa: E402

EXE = os.environ.get("DX_EXE", os.path.join(ROOT, "_build", "default", "tools", "ditto", "dx", "ditto_dx_cli.exe"))
DX = os.path.join(ROOT, "tools", "ditto", "dx")
REG = os.path.join(ROOT, "docs", "plans", "w7-a3", "registry.txt")
ROW = "W-04.r19.9O2.3M.p25"
TA = os.path.join(ROOT, "docs", "plans", "w7-a5", "r3", "set", ROW)
TB = os.path.join(ROOT, "docs", "plans", "w9", "q28r", "r3set", ROW)
TX = os.path.join(ROOT, "docs", "plans", "w7-a3", "set4", "W-01.r19.9O2.3M.p25")
ID = 0x443C9DAA
TMP = tempfile.mkdtemp(prefix="dxtest-")
_cache = {}


def words_of(path):
    return [int(line, 16) for line in open(path) if line.strip() and not line.startswith("#")]


def write_words(path, words):
    with open(path, "w") as f:
        f.write("".join("%04X\n" % w for w in words))


def chip_pops(rec):
    return json.load(open(os.path.join(rec, "result.json")))["pops"]


def ops_script_of(rec, tag):
    """the operations script of a recording's own host frames (frames.json: sim cycles; R from provenance.json)"""
    R = json.load(open(os.path.join(rec, "provenance.json")))["cycles"]["R_sim"]
    lines = ["# from %s/frames.json" % os.path.basename(rec)]
    for e in json.load(open(os.path.join(rec, "frames.json"))):
        f = hf.Frame(e["name"], e["mosi"])
        if f.cmd & 0xC3 == 0x80:
            snap = e["first"] + hf.T_CSS + hf.D_SPI * 7 + hf.DET - R
            for j in range(f.mosi[1] >> 4):
                lines.append("xpop %d %d %d %d" % (e["first"] + hf.T_CSS + hf.D_SPI * (15 + 16 * j) + hf.DET + 4 - R,
                                                    (f.cmd >> 2) & 3, j, snap))
        else:
            for c, (typ, addr, data) in hf.expected_ops(f, [0x80, f.ack]):
                lines.append("op %d %d 0x%X 0x%X" % (e["first"] + c - R, typ, addr, data))
    path = os.path.join(TMP, "ops-%s.txt" % tag)
    with open(path, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    return path


def trace_m(path):
    """M per cycle from a ditto trace (the column the tool's trace.ml writes after V)"""
    out = []
    for line in open(path):
        t = line.split()
        if not t or t[0].startswith("#") or not t[0].isdigit():
            continue
        out.append(int(t[2], 16))
    return out


def whatif(tape, *args):
    """one run of the tool (kept: several tests look at the same run); returns a dict with rc, out, the fields of
    the last 'WHATIF RESULT' line, the pops [(k, cycle, core, count, word or None, status)] and the trace path"""
    key = (tape,) + args
    if key in _cache:
        return _cache[key]
    n = len(_cache)
    trace, pops = os.path.join(TMP, "w%d.trace" % n), os.path.join(TMP, "w%d.pops" % n)
    p = subprocess.run([EXE, "whatif", tape, "--registry", REG, "--trace", trace, "--pops-out", pops, *args],
                       capture_output=True, text=True, timeout=1500)
    out = p.stdout + p.stderr
    last = [line for line in out.splitlines() if line.startswith("WHATIF RESULT")]
    r = {"rc": p.returncode, "out": out, "verdict": None, "trace": trace, "pops_path": pops, "pops": None, "latch": {}}
    for line in out.splitlines():
        if line.startswith("WHATIF LATCH "):
            d = dict(kv.split("=", 1) for kv in line.split()[2:])
            r["latch"][d["run"]] = d
    if last:
        t = last[-1].split()
        r["verdict"] = t[2]
        for kv in t[3:]:
            if "=" in kv:
                k, v = kv.split("=", 1)
                r[k] = v
    if os.path.exists(pops):
        r["pops"] = []
        for line in open(pops):
            if line.startswith("#") or not line.strip():
                continue
            k, cyc, core, count, word, status = line.split()
            r["pops"].append((int(k), int(cyc), int(core), int(count), None if word == "-" else int(word, 16), status))
    _cache[key] = r
    return r


def predict(trace, like, expect):
    out = os.path.join(TMP, "pred%d.words" % len(os.listdir(TMP)))
    p = subprocess.run([sys.executable, os.path.join(DX, "predict_tape.py"), trace, "--like", like, "--out", out,
                        "--expect", expect], capture_output=True, text=True, timeout=600)
    return p.returncode, p.stdout + p.stderr, out


def moved_tape():
    path = os.path.join(TMP, "ta-moved.words")
    if not os.path.exists(path):
        p = subprocess.run([sys.executable, os.path.join(DX, "movepin.py"), os.path.join(TA, "tape.words"), path,
                            "--cycle", "13497", "--by", "-1"], capture_output=True, text=True, timeout=120)
        assert p.returncode == 0, p.stdout + p.stderr
    return path


class WhatIf(unittest.TestCase):
    def ok(self, r):
        self.assertEqual((r["rc"], r["verdict"]), (0, "OK"), r["out"][-2000:])

    def test_id_is_the_registered_one(self):
        p = subprocess.run([EXE, "id"], capture_output=True, text=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("0x%08X" % ID, p.stdout)

    def test_as_recorded_gives_the_chips_words_and_its_own_tape(self):
        tape = os.path.join(TA, "tape.words")
        r = whatif(tape)
        self.ok(r)
        t = tapedec.decode(words_of(tape))[0]
        self.assertEqual(r["cycles"], str(t.e))
        self.assertEqual(r["baseline_checkpoints"], "9/9")
        self.assertEqual((r["changed_ops"], r["horizon"], r["first_q_diff"]), ("0", "none", "none"))
        chip = chip_pops(TA)
        self.assertEqual(len(chip), 18)
        self.assertEqual((chip[14], chip[15]), (0x555, 0x401))          # the two flagged words (stage 1)
        self.assertEqual([w for *_x, w, _s in r["pops"]], chip)
        self.assertEqual([s for *_x, s in r["pops"]], ["ok"] * 18)
        self.assertEqual([c for _k, c, *_x in r["pops"]], [c for c, o in t.ops if o[0] == 4])
        self.assertEqual((r["pops"], r["pops_rejected"]), (r["pops"], "0"))
        rc, out, pred = predict(r["trace"], tape, tape)
        self.assertEqual(rc, 0, out)
        self.assertIn("equal=yes", out)
        self.assertEqual(words_of(pred), words_of(tape))

    def test_changed_sample_point_predicts_the_later_chip_run(self):
        tape, tb = os.path.join(TA, "tape.words"), os.path.join(TB, "tape.words")
        r = whatif(tape, "--set-op", "8737:0x0404")
        self.ok(r)
        self.assertEqual((r["changed_ops"], r["horizon"], r["baseline_checkpoints"]), ("1", "none", "9/9"))
        chip = chip_pops(TB)
        self.assertEqual(len(chip), 18)
        self.assertNotEqual(chip, chip_pops(TA))
        self.assertEqual([w for *_x, w, _s in r["pops"]], chip)
        rc, out, pred = predict(r["trace"], tape, tb)
        self.assertEqual(rc, 0, out)
        self.assertIn("equal=yes", out)
        self.assertEqual(words_of(pred), words_of(tb))
        # the two recordings agree in the checkpoint of cycle 8192 and differ in that of 12288 (stage 1), and the
        # changed operation is in cycle 8737: the two runs first differ in a cycle of (8737, 12288]
        c = int(r["first_q_diff"].split(":")[0])
        self.assertTrue(8737 < c <= 12288, r["first_q_diff"])

    def test_moved_edge_is_not_the_chips_record(self):
        r = whatif(moved_tape())
        self.ok(r)
        chip = chip_pops(TA)
        want = list(chip)
        want[14] = 0x554
        self.assertEqual([w for *_x, w, _s in r["pops"]], want)
        self.assertNotEqual([w for *_x, w, _s in r["pops"]], chip)

    def test_moved_edge_does_not_predict_the_later_chip_run(self):
        tape, tb = moved_tape(), os.path.join(TB, "tape.words")
        r = whatif(tape, "--set-op", "8737:0x0404")
        self.ok(r)
        rc, out, _pred = predict(r["trace"], tape, tb)
        self.assertEqual(rc, 1, out)
        t = tapedec.decode(words_of(tb))[0]
        w = [i for i, c, name in t.recs if c == 13497 and name == "SHORT_PIN"][0]
        self.assertIn("equal=no first_diff=word:%d " % w, out)
        self.assertIn("record=SHORT_PIN cycle=13497", out)

    def test_tape_that_does_not_replay_is_refused(self):
        words = words_of(os.path.join(TA, "tape.words"))
        t = tapedec.decode(words)[0]
        cp = [i for i, c, name in t.recs if name == "CHECKPOINT" and c == 4096][0]
        words[cp + 2] ^= 1
        bad = os.path.join(TMP, "ta-cpflip.words")
        write_words(bad, words)
        r = whatif(bad)
        self.assertEqual((r["rc"], r["verdict"]), (2, "REFUSED"), r["out"][-2000:])
        self.assertIn("4096", r["out"])
        self.assertFalse(os.path.exists(r["trace"]))
        self.assertFalse(os.path.exists(r["pops_path"]))

    def test_refused_edits_and_inputs(self):
        tape = os.path.join(TA, "tape.words")
        empty_reg = os.path.join(TMP, "other-registry.txt")
        with open(empty_reg, "w") as f:
            f.write("0x12345678 not this design\n")
        for args in (["--set-op", "8738:0x0404"],            # no host operation in that cycle
                     ["--set-op", "8737:0x10000"],           # more than 16 bits
                     ["--set-op", "8737"],
                     ["--pops", "sometimes"],
                     ["--ops-from", os.path.join(TMP, "no-such.words")]):
            r = whatif(tape, *args)
            self.assertEqual((r["rc"], r["verdict"]), (2, "REFUSED"), "%s: %s" % (args, r["out"][-1500:]))
            self.assertFalse(os.path.exists(r["trace"]), args)
        p = subprocess.run([EXE, "whatif", tape, "--registry", empty_reg], capture_output=True, text=True, timeout=300)
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("WHATIF RESULT REFUSED", p.stdout)

    def test_fast_host_reads_the_same_words(self):
        tape = os.path.join(TA, "tape.words")
        r = whatif(tape, "--pops", "fast")
        self.ok(r)
        self.assertEqual(r["pop_mode"], "fast")
        self.assertEqual([w for *_x, w, _s in r["pops"]], chip_pops(TA))
        t = tapedec.decode(words_of(tape))[0]
        rec = [c for c, o in t.ops if o[0] == 4]
        # an infinitely fast host takes each word no later than the recorded host did
        self.assertTrue(all(c <= c0 for (_k, c, *_x), c0 in zip(r["pops"], rec)), (r["pops"], rec))
        self.assertEqual(r["horizon"], "none")

    def test_transmit_program_gives_a_horizon(self):
        tape, tx = os.path.join(TA, "tape.words"), os.path.join(TX, "tape.words")
        want = None
        for line in gzip.open(os.path.join(TX, "refpads.txt.gz"), "rt"):
            f = line.split("#")[0].split()
            if len(f) == 2 and f[0].isdigit() and int(f[1], 16) != 0:
                want = (int(f[0]), int(f[1], 16))
                break
        self.assertEqual(want, (13076, 0x10))                           # uo_out[4] (Q bit 4) rises in cycle 13076
        r = whatif(tape, "--ops-from", tx)
        self.ok(r)
        self.assertEqual(r["horizon"], "13076:uo_out[4]")
        e_tx = tapedec.decode(words_of(tx))[0].e
        self.assertEqual(r["cycles"], str(min(e_tx, tapedec.decode(words_of(tape))[0].e)))


class Session(unittest.TestCase):
    """W11-DITTO B4/B7: host operations from a script, a strapped pin, the latch lines"""

    def ok(self, r):
        self.assertEqual((r["rc"], r["verdict"]), (0, "OK"), r["out"][-2000:])

    def test_script_of_the_recorded_frames_is_the_recorded_run(self):
        """the XFER rule (isa A.6.8) on the frames the bench's host sent gives the chip's own pops, for both
        recordings: no operation differs from the tape, the words are the chip's, the tape is predicted"""
        for rec, tag in ((TA, "ta"), (TB, "tb")):
            tape = os.path.join(rec, "tape.words")
            r = whatif(tape, "--ops-script", ops_script_of(rec, tag))
            self.ok(r)
            t = tapedec.decode(words_of(tape))[0]
            self.assertEqual((r["changed_ops"], r["first_q_diff"], r["ops"]), ("0", "none", str(len(t.ops))), tag)
            self.assertEqual([w for *_x, w, _s in r["pops"]], chip_pops(rec), tag)
            self.assertEqual([c for _k, c, *_x in r["pops"]], [c for c, o in t.ops if o[0] == 4], tag)
            rc, out, pred = predict(r["trace"], tape, tape)
            self.assertEqual(rc, 0, out)
            self.assertEqual(words_of(pred), words_of(tape), tag)

    def test_strapped_listen_pin(self):
        """ui_in[4] (M index 4) held at 1: M shows it from cycle 2 on and nothing else changes in M; the chip
        was not driving any pad in this session, so the words and every driven pad stay as recorded"""
        tape = os.path.join(TA, "tape.words")
        r = whatif(tape, "--hold-m", "4:1")
        self.ok(r)
        t = tapedec.decode(words_of(tape))[0]
        m = trace_m(r["trace"])
        self.assertEqual(len(m), t.e)
        self.assertEqual(m[:2], [0, 0])
        want, k, cur = [], 0, 0
        pins = list(t.pins)
        for c in range(t.e):
            while k < len(pins) and pins[k][0] <= c:
                cur = pins[k][1]
                k += 1
            want.append(cur | (0x10 if c >= 2 else 0))
        self.assertEqual(m, want)
        self.assertEqual([w for *_x, w, _s in r["pops"]], chip_pops(TA))
        self.assertEqual((r["changed_ops"], r["horizon"]), ("0", "none"))
        rc, out, pred = predict(r["trace"], tape, tape)
        self.assertEqual(rc, 1, out)                                    # not TA's tape: one pin record differs
        tp = tapedec.decode(words_of(pred))[0]
        self.assertEqual(tp.pins[:2], [(0, 0), (2, 0x0018)])
        self.assertEqual(len(tp.pins), len(t.pins))
        self.assertEqual(tp.pins[2:], [(c, v | 0x10) for c, v in t.pins[2:]])
        self.assertEqual(tp.ops, t.ops)
        self.assertEqual(tp.e, t.e)

    def test_latch_is_empty_without_a_shadow_core(self):
        r = whatif(os.path.join(TA, "tape.words"))
        self.ok(r)
        for run in ("recorded", "whatif"):
            d = r["latch"].get(run)
            self.assertIsNotNone(d, r["out"][-1500:])
            self.assertEqual((d["kind"], d["divcnt"], d["attn_first"]), ("0", "0", "none"), d)
            self.assertEqual(sorted(d), sorted(["run", "kind", "cycle", "core", "pc", "vpin", "expected", "observed",
                                                "err", "code", "divcnt", "attn_first"]))

    def test_refused_scripts_and_pins(self):
        tape = os.path.join(TA, "tape.words")
        good = ops_script_of(TA, "ta")

        def script(name, text):
            path = os.path.join(TMP, name)
            with open(path, "w") as f:
                f.write(text)
            return path

        for args in (["--ops-script", script("two.txt", "op 100 1 0x300 0x460F\nop 100 1 0x301 0x4C12\n")],
                     ["--ops-script", script("late.txt", "xpop 200 0 0 200\n")],        # snapshot not before the pop
                     ["--ops-script", script("far.txt", "op 99999999 1 0 0\n")],
                     ["--ops-script", script("word.txt", "push 100 0 0x1234\n")],
                     ["--ops-script", good, "--ops-from", os.path.join(TB, "tape.words")],
                     ["--ops-script", os.path.join(TMP, "no-such.txt")],
                     ["--hold-m", "13:1"],
                     ["--hold-m", "4:2"],
                     ["--hold-m", "4"]):
            r = whatif(tape, *args)
            self.assertEqual((r["rc"], r["verdict"]), (2, "REFUSED"), "%s: %s" % (args, r["out"][-1500:]))
            self.assertFalse(os.path.exists(r["trace"]), args)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    res = unittest.TextTestRunner(verbosity=2, stream=sys.stdout).run(suite)
    bad = len(res.failures) + len(res.errors)
    print("DXTEST SUMMARY tests=%d pass=%d fail=%d" % (res.testsRun, res.testsRun - bad, bad))
    sys.exit(1 if bad else 0)

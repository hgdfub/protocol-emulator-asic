#!/usr/bin/env python3
"""Tests of b4plan.py (W11-DITTO B4), on the archival recording TA of row W-04.r19.9O2.3M.p25 (R3, seed 0x9bdc3d7c).
No simulator. Run from the repository root:
    python3 -I docs/plans/w11/ditto/b4/test_b4plan.py
Last line: 'B4PLANTEST SUMMARY tests=N pass=P fail=F'.

Where the expected values come from (none from b4plan.py itself):
  - the host frames of TA and their cycles: frames.json of the recording (written by the bench's host driver);
  - the host operations and pin records of TA: its tape through the independent decoder test/rec/tapedec.py;
  - how many words each XFER frame of TA popped: the CNT byte the chip sent in that frame (frames.json 'miso');
  - the pin waveform of TA: pins.txt.gz of the recording (the chip's ports in every simulated cycle);
  - frame layout and operation cycles: isa Appendix A as coded in the bench's test/rec/hostframes.py;
  - pulse_capture: fw/pulse_capture/pulse_capture.hex and .cfg as committed; WRAP = (end << 8) | start, isa 2.15."""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "test", "rec"))
sys.path.insert(0, HERE)
import capture            # noqa: E402
import tapedec            # noqa: E402

try:
    import b4plan
except Exception as e:      # the red run: no tool yet
    b4plan = None
    IMPORT_ERROR = repr(e)

ROW = "W-04.r19.9O2.3M.p25"
TA = os.path.join(ROOT, "docs", "plans", "w7-a5", "r3", "set", ROW)
PC_HEX = os.path.join(ROOT, "fw", "pulse_capture", "pulse_capture.hex")
PC_CFG = os.path.join(ROOT, "fw", "pulse_capture", "pulse_capture.cfg")
R = 17
_c = {}


def ta():
    if "ta" not in _c:
        _c["ta"] = b4plan.load(TA)
    return _c["ta"]


def rd(path):
    with open(path) as f:
        return f.read()


def ta_tape():
    words = [int(x, 16) for x in rd(os.path.join(TA, "tape.words")).split()]
    (t,) = tapedec.decode(words)
    return t


def ta_frames_json():
    return json.loads(rd(os.path.join(TA, "frames.json")))


def ta_words():
    return [int(x, 16) for x in rd(PC_HEX).split()]


def uart_words():
    f = [e for e in ta_frames_json() if e["name"] == "WPROG0"][0]["mosi"]
    return [(f[2 + 2 * j] << 8) | f[3 + 2 * j] for j in range((len(f) - 2) // 2)]


def variant(name, **kw):
    key = (name, json.dumps(kw, sort_keys=True))
    if key not in _c:
        _c[key] = b4plan.variant(ta(), name, **kw)
    return _c[key]


def planted():
    w = uart_words()
    w[0x0D] ^= 0x2000
    return w


def script_ops(lines):
    ops, xp = [], []
    for line in lines:
        t = line.split("#")[0].split()
        if not t:
            continue
        if t[0] == "op":
            ops.append((int(t[1], 0), (int(t[2], 0), int(t[3], 0), int(t[4], 0))))
        elif t[0] == "xpop":
            xp.append(tuple(int(x, 0) for x in t[1:]))
        else:
            raise AssertionError("unknown script line " + line)
    return ops, xp


class Plan(unittest.TestCase):
    def setUp(self):
        if b4plan is None:
            self.fail("b4plan.py does not import: " + IMPORT_ERROR)

    def test_01_frames_are_the_bench_log(self):
        want = [(e["first"], e["mosi"]) for e in ta_frames_json()]
        got = [(f["first"], f["mosi"]) for f in ta()["frames"]]
        self.assertEqual(len(want), 46)
        self.assertEqual(got, want)
        self.assertEqual(ta()["R"], R)

    def test_02_synthesis_equals_the_recorded_host_pins(self):
        """every frame of TA, laid out again by the tool, gives TA's SCK and CS_n in every cycle and TA's MOSI in
        every cycle with CS_n = 0 (between frames TA's host leaves MOSI at the last bit; the chip ignores it)"""
        p = capture.read_pins(os.path.join(TA, "pins.txt.gz"))
        host = [0x40] * p.n
        for f in ta()["frames"]:
            b4plan.put_frame(host, f["first"], f["mosi"])
        bad = [c for c in range(p.n) if p.ui[c] >= 0 and (p.ui[c] & 0xC0) != (host[c] & 0xC0)]
        self.assertEqual(bad[:5], [])
        bad = [c for c in range(p.n) if p.ui[c] >= 0 and not p.ui[c] & 0x40 and (p.ui[c] & 0x20) != (host[c] & 0x20)]
        self.assertEqual(bad[:5], [])
        self.assertEqual(sum(1 for c in range(p.n) if not host[c] & 0x40), sum(f["last"] - f["first"] + 1 for f in ta()["frames"]))

    def test_03_n0_is_the_recorded_waveform(self):
        p = capture.read_pins(os.path.join(TA, "pins.txt.gz"))
        v = variant("n0")
        self.assertEqual(len(v["ui"]), p.n)
        self.assertEqual(v["ui"], [x if x >= 0 else 0 for x in p.ui])
        self.assertEqual(v["uio"], [x if x >= 0 else 0 for x in p.uio])
        self.assertEqual(v["rstn"], [x if x >= 0 else 0 for x in p.rstn])
        self.assertFalse(v["listen"])

    def test_04_n1_changes_the_listen_pin_only(self):
        a, b = variant("n0"), variant("n1")
        self.assertTrue(b["listen"])
        self.assertTrue(all(y == x | 0x10 for x, y in zip(a["ui"], b["ui"])))
        self.assertEqual(a["uio"], b["uio"])
        self.assertEqual(a["rstn"], b["rstn"])
        self.assertEqual([(f["first"], f["mosi"]) for f in a["frames"]], [(f["first"], f["mosi"]) for f in b["frames"]])

    def test_05_ops_of_the_recorded_frames_are_the_tape(self):
        """the operations script of TA's own frames: the unconditional operations are the tape's, and the tape's
        pops are, frame by frame, the first CNT >> 4 conditional pops"""
        t = ta_tape()
        ops, xp = script_ops(b4plan.ops_script(ta()["frames"], R))
        self.assertEqual(ops, [(c, o) for c, o in t.ops if o[0] != 4])
        pops = [c for c, o in t.ops if o[0] == 4]
        self.assertEqual(len(pops), 18)
        want = []
        for e in ta_frames_json():
            if e["name"] == "XFER":
                snap = e["first"] + 8 + 8 * 7 + 2 - R
                for j in range(8):
                    cyc = e["first"] + 8 + 8 * (15 + 16 * j) + 2 + 4 - R
                    want.append((cyc, 0, j, snap, j < (e["miso"][1] >> 4)))
        self.assertEqual(sorted(xp), sorted(w[:4] for w in want))
        self.assertEqual(sorted(w[0] for w in want if w[4]), pops)

    def test_06_n4_one_word(self):
        v = variant("n4", words=planted())
        f0 = [f for f in v["frames"] if f["mosi"][0] == 0x10]
        self.assertEqual(len(f0), 1)
        self.assertEqual(f0[0]["first"], 1860)
        got = [(f0[0]["mosi"][2 + 2 * j] << 8) | f0[0]["mosi"][3 + 2 * j] for j in range(31)]
        self.assertEqual(got, planted())
        base = variant("n1")
        diff = [c for c in range(len(base["ui"])) if base["ui"][c] != v["ui"][c]]
        self.assertTrue(diff and min(diff) >= 1860 and max(diff) <= 5967, (diff[:3], diff[-3:]))
        self.assertTrue(all((base["ui"][c] ^ v["ui"][c]) == 0x20 for c in diff))      # MOSI only
        ops, _ = script_ops(b4plan.ops_script(v["frames"], R))
        t = ta_tape()
        want = [(c, o) for c, o in t.ops if o[0] != 4]
        chg = [(a, b) for a, b in zip(ops, want) if a != b]
        self.assertEqual(len(ops), len(want))
        self.assertEqual(chg, [((2101 + 128 * 0x0D, (0, 0x0D, planted()[0x0D])), (2101 + 128 * 0x0D, (0, 0x0D, uart_words()[0x0D])))])

    def test_07_n4_refuses_other_programs(self):
        w = planted()
        w[3] ^= 1
        with self.assertRaises(b4plan.Refused):
            b4plan.variant(ta(), "n4", words=w)
        with self.assertRaises(b4plan.Refused):
            b4plan.variant(ta(), "n4", words=uart_words())
        with self.assertRaises(b4plan.Refused):
            b4plan.variant(ta(), "n4", words=planted()[:-1])

    def test_08_n3_program_and_configuration(self):
        cfg = b4plan.read_cfg(PC_CFG, {"VPIN_IN": 0x0003})
        self.assertEqual(cfg, [(0x11, 0x0003), (0x00, 0x1000), (0x10, 0x0902)])
        v = variant("n3", words=ta_words(), cfg=cfg)
        names = [b4plan.frame_name(f["mosi"]) for f in v["frames"]]
        self.assertEqual(names.count("WPROG0"), 1)
        self.assertEqual(names.count("WCFG0"), 3)
        self.assertEqual(names.count("WREG0"), 0)
        self.assertEqual(names.count("XFER"), sum(1 for e in ta_frames_json() if e["name"] == "XFER"))
        self.assertEqual(names.count("XFER"), 19)
        ops, xp = script_ops(b4plan.ops_script(v["frames"], R))
        prog = [o for c, o in ops if o[0] == 0]
        self.assertEqual(prog, [(0, j, w) for j, w in enumerate(ta_words())])
        self.assertEqual([o for c, o in ops if o[0] == 1 and o[1] < 0x100], [(1, a, d) for a, d in cfg])
        self.assertEqual([o for c, o in ops if o[0] == 6], [])
        t = ta_tape()
        self.assertEqual([(c, o) for c, o in ops if o[0] == 2], [(c, o) for c, o in t.ops if o[0] == 2])
        self.assertEqual([(c, o) for c, o in ops if o[0] == 1 and o[1] >= 0x300], [(c, o) for c, o in t.ops if o[0] == 1 and o[1] >= 0x300])
        self.assertEqual(len(xp), 8 * 19)

    def test_09_variants_keep_the_recorded_line(self):
        """in every variant the pins that are not the host's are TA's (the LISTEN pin apart), frames do not
        overlap, t_CSW >= 8, and the frames read back from the table are the planned ones"""
        base = variant("n0")
        for name, kw in (("n1", {}), ("n4", {"words": planted()}),
                         ("n3", {"words": ta_words(), "cfg": b4plan.read_cfg(PC_CFG, {"VPIN_IN": 3})})):
            v = variant(name, **kw)
            self.assertEqual([x & 0x0F for x in v["ui"]], [x & 0x0F for x in base["ui"]], name)
            self.assertTrue(all(x & 0x10 for x in v["ui"]), name)
            self.assertEqual(v["uio"], base["uio"], name)
            self.assertEqual(v["rstn"], base["rstn"], name)
            back = capture.spi_frames(v["ui"], [0] * len(v["ui"]))
            self.assertEqual([(f["first"], f["mosi"]) for f in back], [(f["first"], f["mosi"]) for f in v["frames"]], name)
            for a, b in zip(back, back[1:]):
                self.assertGreaterEqual(b["first"] - a["last"] - 1, 8, (name, a["first"], b["first"]))

    def test_10_table_file_round_trip(self):
        v = variant("n4", words=planted())
        d = tempfile.mkdtemp(prefix="b4plan-")
        p = os.path.join(d, "t.table.gz")
        sha = b4plan.write_table(p, v)
        ui, uio, rstn = b4plan.read_table(p)
        self.assertEqual((ui, uio, rstn), (v["ui"], v["uio"], v["rstn"]))
        self.assertEqual(len(sha), 64)

    def test_11_expected_pins_with_listen(self):
        """the pin records a run with the LISTEN pin strapped high must show: TA's, with bit 4 set from cycle 2
        (two synchronizer flops, reset to 0: tape 2.3 and 5.10)"""
        t = ta_tape()
        want = [(c, m | (0x10 if c >= 2 else 0)) for c, m in t.pins]
        self.assertEqual(b4plan.expected_pins(t.pins, True), want)
        self.assertEqual(b4plan.expected_pins(t.pins, False), list(t.pins))
        self.assertEqual(want[1], (2, 0x0018))


    def test_12_plant(self):
        rec = uart_words()
        k, was, new, out, same = b4plan.plant(ta(), rec, planted())
        self.assertEqual((k, was, new, same), (0x0D, rec[0x0D], rec[0x0D] ^ 0x2000, True))
        self.assertEqual(out, planted())
        cur = list(rec)
        cur[0x1E] ^= 1                    # an image that is no longer the recorded program elsewhere
        pl = list(cur)
        pl[0x0D] ^= 0x2000
        k, was, new, out, same = b4plan.plant(ta(), cur, pl)
        self.assertEqual((k, same, out), (0x0D, False, planted()))
        two = planted()
        two[2] ^= 1
        with self.assertRaises(b4plan.Refused):
            b4plan.plant(ta(), rec, two)
        with self.assertRaises(b4plan.Refused):
            b4plan.plant(ta(), rec, rec)
        moved = list(rec)
        moved[0x0D] ^= 4
        pl = list(moved)
        pl[0x0D] ^= 0x2000
        with self.assertRaises(b4plan.Refused):
            b4plan.plant(ta(), moved, pl)


if __name__ == "__main__":
    res = unittest.main(exit=False, verbosity=1).result
    n = res.testsRun
    f = len(res.failures) + len(res.errors)
    print("B4PLANTEST SUMMARY tests=%d pass=%d fail=%d" % (n, n - f, f))
    sys.exit(1 if f else 0)

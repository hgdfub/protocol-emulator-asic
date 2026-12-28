#!/usr/bin/env python3
"""Tests of docs/plans/w11/ditto/b7/b7rec.py (W11-DITTO B7 stage 1: the passive recordings of the pre-registered
defect session and its control). Written before b7rec.py; local, standard library only:
    tools/hostguard/hostguard.sh /usr/bin/python3 -I docs/plans/w11/ditto/b7/test_b7rec.py
Expected values come from the specifications, not from the tool: a pad change at stimulus time t is applied by the
record driver in bench cycle B + floor((t + offset) / period) (test/rec/rec_driver.py 'events'); the chip's two-flop
synchronizer shows it in M two cycles later (tape 2.3, 5.7); tape cycle = bench cycle - R; M index of ui_in[4] is 4,
of uio_in[j] is 5 + j (tape 2.3, 12); with the pads held from reset the first live values are change records in R+2
(tape 5.10). The fabricated tapes are written by the record encoder tools/ditto/encode.py and decoded by the
independent decoder test/rec/tapedec.py.
Last line: 'B7RECTEST SUMMARY tests=N pass=P fail=F'."""
import gzip
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools", "ditto"))
sys.path.insert(0, os.path.join(ROOT, "test", "rec"))
import encode as enc      # noqa: E402

TOOL = os.path.join(HERE, "b7rec.py")
ID = 0x443C9DAA           # docs/plans/w7-a3/registry.txt
R, B, P = 17, 20000, 25
LISTEN, SCL, SDA = 1 << 4, 1 << 7, 1 << 8

# a short I2C-like exchange: START (SDA falls while SCL is high), two clocks, STOP; times in ns, not on cycle edges
STIM = {"kind": "defect", "period_ns": P, "offset_ns": 0,
        "scl": [[0, 1], [32510, 0], [35010, 1], [37510, 0], [40010, 1], [42510, 0], [45010, 1]],
        "sda": [[0, 1], [30010, 0], [33760, 1], [38760, 0], [46260, 1]]}


def run(*args):
    p = subprocess.run([sys.executable, "-I", TOOL] + [str(a) for a in args], capture_output=True, text=True, timeout=300)
    return p.returncode, p.stdout + p.stderr


def write(path, text):
    with open(path, "w") as f:
        f.write(text)


def expected_pins(stim, base=B, r=R):
    """(tape cycle, M) records the tape must hold: M(R) = 0, the held pads in R+2, then every bus change"""
    off, per = stim["offset_ns"], stim["period_ns"]
    ch = sorted([((t + off) // per, SCL, v) for t, v in stim["scl"][1:]] + [((t + off) // per, SDA, v) for t, v in stim["sda"][1:]])
    pins, m = [(0, 0), (2, LISTEN | SCL | SDA)], LISTEN | SCL | SDA
    for dt, bit, v in ch:
        m = (m | bit) if v else (m & ~bit)
        c = base + dt + 2 - r
        if pins[-1][0] == c:
            pins[-1] = (c, m)
        else:
            pins.append((c, m))
    return pins


def fake_record(d, stim, pins=None, ops=None, listen="ui_in[4] held 1", pads=("000000",), mark=B - 1, e=None,
                r1="PASS", verdict="RECVERDICT PASS x: STREAM tape", design_id=ID):
    """a record directory as test/rec/verdict.py leaves it, with a tape of the expected content (or the given one)"""
    os.makedirs(d, exist_ok=True)
    pins = expected_pins(stim) if pins is None else pins
    ops = {1041: (1, 0x300, 0x460F), 1169: (1, 0x301, 0x0272)} if ops is None else ops
    e = pins[-1][0] + 2000 if e is None else e
    at = dict(pins)
    rows, m = [], 0
    for c in range(e):
        m = at.get(c, m)
        rows.append(enc.Row(m, m, ops.get(c), 0))
    words = enc.encode(rows, design_id, close=e).words
    write(os.path.join(d, "tape.words"), "".join("%04X\n" % w for w in words))
    write(os.path.join(d, "provenance.json"), json.dumps({
        "test": os.path.basename(d), "mode": "STREAM", "design_id": design_id, "verdict": verdict,
        "cycles": {"R_sim": R, "e": e, "words": len(words)}, "config": {"listen_pin": listen, "period_ns": P}}))
    write(os.path.join(d, "result.json"), json.dumps({"marks": {"rst_release": R - 1, "bus_base": mark}, "end_cycle": e + R + 400}))
    with gzip.open(os.path.join(d, "refpads.txt.gz"), "wt") as f:
        f.write("refpads 1 R=%d\n" % R + "".join("%d %s\n" % (i * 100, v) for i, v in enumerate(pads)) + "end %d\n" % (e + 400))
    n_cp = e // 4096 + 1
    write(os.path.join(d, "r1.txt"), "detail\nR1REPLAY RESULT %s tape=%s/tape.words standin=good id=0x%08X cycles=%d checkpoints=%d/%d "
          "padcycles=%d padmismatch=%d ovf=0 close=RECCLOSE wk=4,1 family=default judge=self-model\n"
          % ("PASS" if r1 in ("PASS", "mismatch") else r1, d, design_id, e, n_cp, n_cp, e, 1 if r1 == "mismatch" else 0))
    return d


class Events(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="b7t-")
        self.stim = os.path.join(self.tmp, "stim.json")
        write(self.stim, json.dumps(STIM))

    def spec(self, stim=None, idle=B - 1 - 1863, name="b7-defect-passive"):   # the idle a probe pass ending in cycle 1863 gives
        if stim is not None:
            write(self.stim, json.dumps(stim))
        out = os.path.join(self.tmp, name + ".json")
        rc, o = run("spec", self.stim, "--name", name, "--idle", idle, "--out", out)
        return rc, o, out

    def test_spec_holds_the_stimulus_at_floor_cycles_and_no_core_operation(self):
        rc, o, out = self.spec()
        self.assertEqual(rc, 0, o)
        s = json.load(open(out))
        self.assertEqual((s["name"], s["mode"], s["period_ns"], s["cfg0"], s["k_trace"], s["W"]), ("b7-defect-passive", "STREAM", 25, 0x010D, 1, 4))
        st = s["steps"]
        self.assertEqual(st[0]["op"], "reset")
        self.assertEqual((st[0]["ui"], st[0]["uio"]), (0x50, 0x0C))          # CS_n idle, LISTEN pin 1; SCL and SDA released
        kinds = [x.get("kind") for x in st if x["op"] == "frame"]
        self.assertEqual(kinds, ["reccfg", "wcfg", "hifclr", "recclose"])     # recorder set-up and close only
        wc = [x for x in st if x.get("kind") == "wcfg"][0]
        self.assertEqual(wc["args"], [3, 0x00, [0x460F, 0x0272]])             # the trace-port map (test/rec/specs.py)
        i = [k for k, x in enumerate(st) if x["op"] == "events"]
        self.assertEqual(len(i), 1)
        self.assertEqual(st[i[0] - 1], {"op": "mark_cycle", "name": "bus_base"})
        self.assertEqual(st[i[0] - 2], {"op": "idle", "cycles": B - 1 - 1863})
        ev = st[i[0]]
        self.assertEqual(ev["anchor"], "now")
        want = sorted([[t // P, "uio", 2, v] for t, v in STIM["scl"][1:]] + [[t // P, "uio", 3, v] for t, v in STIM["sda"][1:]])
        self.assertEqual(sorted(ev["list"]), want)
        self.assertIn([1200, "uio", 3, 0], ev["list"])                        # 30010 ns: cycle 1200, not 1201
        self.assertGreater(s["max_cycles"], B + 46260 // P)

    def test_offset_is_added_before_the_division(self):
        stim = dict(STIM, kind="control", offset_ns=20010)
        rc, o, out = self.spec(stim, name="b7-control-passive")
        self.assertEqual(rc, 0, o)
        ev = [x for x in json.load(open(out))["steps"] if x["op"] == "events"][0]["list"]
        self.assertIn([(30010 + 20010) // P, "uio", 3, 0], ev)                # 50020 ns: cycle 2000
        self.assertIn([(32510 + 20010) // P, "uio", 2, 0], ev)

    def test_registry_line_is_the_sha256_of_the_spec(self):
        rc, o, out = self.spec()
        self.assertEqual(rc, 0, o)
        s = json.load(open(out))
        h = hashlib.sha256(json.dumps(s, sort_keys=True).encode()).hexdigest()   # test/rec/provenance.py sha256_json
        self.assertEqual(open(out + ".reg").read().split(), ["b7-defect-passive", h, "w11-ditto-b7"])

    def test_refuses_a_stimulus_that_the_cycle_grid_cannot_hold(self):
        for bad, why in ((dict(STIM, scl=[[0, 0]] + STIM["scl"][1:]), "bus not idle high at the start"),
                         (dict(STIM, scl=STIM["scl"] + [[45020, 0]]), "two changes of one line in one cycle"),
                         (dict(STIM, sda=[[0, 1], [30010, 0], [33760, 0]]), "a change that changes nothing"),
                         (dict(STIM, sda=[[0, 1], [33760, 0], [30010, 1]]), "times not increasing"),
                         (dict(STIM, period_ns=20), "not the 40 MHz clock of this stage")):
            rc, o, out = self.spec(bad)
            self.assertEqual(rc, 2, why + ": " + o)
            self.assertIn("B7REC REFUSED", o, why)
            self.assertFalse(os.path.exists(out), why)

    def test_idle_from_the_probe_pass(self):
        res = os.path.join(self.tmp, "result.json")
        write(res, json.dumps({"marks": {"bus_base": 1863}}))
        rc, o = run("idle", res, "--base", B, "--probe-idle", 0)
        self.assertEqual((rc, o.strip().splitlines()[-1]), (0, "B7REC IDLE %d" % (B - 1 - 1863)))
        write(res, json.dumps({"marks": {"bus_base": B + 5}}))
        rc, o = run("idle", res, "--base", B, "--probe-idle", 0)
        self.assertEqual(rc, 2, o)                                              # the set-up ends after the base


class Check(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="b7t-")
        self.stim = os.path.join(self.tmp, "stim.json")
        write(self.stim, json.dumps(STIM))
        self.d = os.path.join(self.tmp, "b7-defect-passive")

    def check(self, **kw):
        fake_record(self.d, STIM, **kw)
        return run("check", self.d, self.stim, "--base", B, "--r1", os.path.join(self.d, "r1.txt"))

    def red(self, name, **kw):
        rc, o = self.check(**kw)
        self.assertEqual(rc, 1, o)
        self.assertIn("B7REC wrong %s:" % name, o)
        self.assertIn("verdict=FAIL", o.strip().splitlines()[-1])

    def test_a_record_that_holds_the_stimulus_passes(self):
        rc, o = self.check()
        self.assertEqual(rc, 0, o)
        self.assertNotIn("B7REC wrong", o)
        self.assertRegex(o.strip().splitlines()[-1], r"^B7REC SUMMARY record=b7-defect-passive checks=\d+ ok=\d+ wrong=0 verdict=PASS$")

    def test_one_bus_change_a_cycle_late(self):
        pins = expected_pins(STIM)
        pins[4] = (pins[4][0] + 1, pins[4][1])
        self.red("pins", pins=pins)

    def test_one_bus_change_missing(self):
        pins = expected_pins(STIM)
        del pins[5]
        self.red("pins", pins=pins)

    def test_scl_and_sda_swapped(self):
        swap = lambda m: (m & ~(SCL | SDA)) | (SDA if m & SCL else 0) | (SCL if m & SDA else 0)   # noqa: E731
        self.red("pins", pins=[(c, swap(m)) for c, m in expected_pins(STIM)])

    def test_listen_pin_not_held_active(self):
        self.red("listen", listen="ui_in[4] held 0", pins=[(c, m & ~LISTEN) for c, m in expected_pins(STIM)][:1]
                 + [(c, m & ~LISTEN) for c, m in expected_pins(STIM)][1:])

    def test_a_core_was_started(self):
        self.red("ops", ops={1041: (1, 0x300, 0x460F), 1169: (1, 0x301, 0x0272), 1500: (2, 0x001, 0)})

    def test_a_program_was_loaded(self):
        self.red("ops", ops={1041: (1, 0x300, 0x460F), 1169: (1, 0x301, 0x0272), 1500: (0, 0x000, 0xC530)})

    def test_the_chip_drove_a_pad(self):
        self.red("passive", pads=("000000", "000400"))

    def test_bus_base_not_where_the_spec_says(self):
        self.red("base", mark=B)

    def test_replay_with_a_pad_mismatch(self):
        self.red("r1", r1="mismatch")

    def test_replay_failed(self):
        self.red("r1", r1="FAIL")

    def test_record_verdict_not_pass(self):
        self.red("record", verdict="RECVERDICT FAIL x: capture")

    def test_another_design_id(self):
        self.red("design-id", design_id=0x25F40EC8)

    def test_tape_closed_before_the_exchange_ended(self):
        pins = expected_pins(STIM)
        self.red("pins", pins=pins[:-2], e=pins[-3][0] + 50)


SESSION_OPS = {1041: (1, 0x300, 0x460F), 1169: (1, 0x301, 0x0272), 2100: (0, 0x000, 0xCA33), 2228: (0, 0x001, 0xC620),
               2500: (1, 0x018, 0x0003), 2760: (1, 0x019, 0x0114), 3000: (6, 0x002, 37500), 3200: (3, 0x000, 0xA081),
               3328: (3, 0x000, 0x5582), 3500: (2, 0x006, 0), 3640: (2, 0x001, 0)}


class CheckSession(unittest.TestCase):
    """stage 2: the record of an on-chip SHADOW run, checked with --ops (the session's operations script)"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="b7t-")
        self.stim = os.path.join(self.tmp, "stim.json")
        write(self.stim, json.dumps(STIM))
        self.d = os.path.join(self.tmp, "b7-defect-shadow")
        self.ops = os.path.join(self.tmp, "defect.ops")
        write(self.ops, "# ditto_dx ops 1\n" + "".join("op %d %d 0x%03X 0x%04X   # x\n" % ((c,) + o) for c, o in sorted(SESSION_OPS.items())))

    def check(self, with_ops=True, **kw):
        kw.setdefault("ops", SESSION_OPS)
        fake_record(self.d, STIM, **kw)
        return run("check", self.d, self.stim, "--base", B, "--r1", os.path.join(self.d, "r1.txt"), *(["--ops", self.ops] if with_ops else []))

    def red(self, name, **kw):
        rc, o = self.check(**kw)
        self.assertEqual(rc, 1, o)
        self.assertIn("B7REC wrong %s:" % name, o)
        self.assertIn("verdict=FAIL", o.strip().splitlines()[-1])

    def test_the_session_record_passes(self):
        rc, o = self.check()
        self.assertEqual(rc, 0, o)
        self.assertNotIn("B7REC wrong", o)
        self.assertIn("B7REC ok ops:", o)
        self.assertIn("B7REC ok no-drive:", o)

    def test_without_the_script_the_session_is_not_a_passive_record(self):
        rc, o = self.check(with_ops=False)
        self.assertEqual(rc, 1, o)
        self.assertIn("B7REC wrong ops:", o)

    def test_one_operation_a_cycle_late(self):
        ops = dict(SESSION_OPS)
        ops[3641] = ops.pop(3640)
        self.red("ops", ops=ops)

    def test_one_operation_missing(self):
        ops = dict(SESSION_OPS)
        del ops[3328]
        self.red("ops", ops=ops)

    def test_one_operation_with_another_value(self):
        self.red("ops", ops={**SESSION_OPS, 2760: (1, 0x019, 0x0214)})

    def test_an_operation_after_start(self):
        self.red("ops", ops={**SESSION_OPS, 9000: (1, 0x019, 0x0114)})

    def test_the_bus_moved(self):
        pins = expected_pins(STIM)
        pins[4] = (pins[4][0] + 1, pins[4][1])
        self.red("pins", pins=pins)

    def test_the_chip_enabled_a_pad_driver(self):
        self.red("no-drive", pads=("000000", "020000"))          # uio_oe[2]

    def test_the_chip_drove_an_output_pin(self):
        self.red("no-drive", pads=("000000", "000020"))          # uo_out[5]

    def test_a_level_behind_a_disabled_driver_is_not_a_drive(self):
        rc, o = self.check(pads=("000000", "000400", "000600"))  # uio_out[3], uio_out[2]: output enable 0
        self.assertEqual(rc, 0, o)
        self.assertIn("B7REC ok no-drive:", o)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    res = unittest.TextTestRunner(verbosity=1, stream=sys.stdout).run(suite)
    bad = len(res.failures) + len(res.errors)
    print("B7RECTEST SUMMARY tests=%d pass=%d fail=%d" % (res.testsRun, res.testsRun - bad, bad))
    sys.exit(1 if bad else 0)

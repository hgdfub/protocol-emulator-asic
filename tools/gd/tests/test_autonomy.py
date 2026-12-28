"""Author tests for tools/gd/autonomy.py, the G-D autonomy check (design v1:279; rules in docs/plans/w9/gd/DRAFT.md §3,
committed before the implementation). Synthetic recording pairs; every item A1-A7 has an at-threshold green and red.

Expected values come from the DRAFT §3 rules, computed by hand in the comments (bit time 1000 ns, clock 25 ns,
d_spi 8, g_cycles 12: a frame of b bytes costs (64 b + 12) * 25 ns).
r4 (DRAFT §3.1-§3.3, main's draft choice 2026-12-17): every recording carries rst_n and the bench start mark. The fixture
Run releases rst_n at 400 ns and raises bench_start at 600 ns unless a case says otherwise (the declared lines first
change at 1000 ns or later in every older case, so their expected results stay as they were); pin logs get a
'start 20' line (RSTN 1 from cycle 0: T_rel = 0; the declared lines first change at cycle 40). Older cases whose
expected result r4 changes say 'r4'.
Run: tools/hostguard/hostguard.sh python3 -I -m unittest discover -s tools/gd/tests -p 'test_autonomy.py'
"""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
SCRIPT = pathlib.Path(os.environ.get("GD_AUTONOMY", HERE.parent / "autonomy.py"))

HOST = ("ui_in_5", "ui_in_6", "ui_in_7")
BASE_SIGNALS = (["ui_in_0", "ui_in_4"] + list(HOST) + ["uio_in_3", "uio_out_3", "uio_oe_3", "uio_in_2", "uio_out_2",
                "uio_oe_2", "uo_out_0", "uo_out_4", "uo_out_7", "rst_n", "bench_start"])
INIT = {"ui_in_6": 1}  # CS_n idle high; everything else (rst_n, bench_start included) starts at 0


class Run:
    def __init__(self, rel=400, start=600, drop=()):
        """r4: rst_n rises at rel (None: stays 0), bench_start rises at start (None: stays 0); drop: wires left out
        of the VCD."""
        self.ch = {n: [(0, INIT.get(n, 0))] for n in BASE_SIGNALS}
        self.drop = set(drop)
        if rel is not None:
            self.set("rst_n", rel, 1)
        if start is not None:
            self.set("bench_start", start, 1)

    def set(self, name, t, v):
        lst = self.ch[name]
        assert t >= lst[-1][0], (name, t)
        if t == lst[-1][0]:
            lst[-1] = (t, v)
        elif lst[-1][1] != v:
            lst.append((t, v))
        return self

    def toggles(self, name, times):
        for t in times:
            self.set(name, t, 1 - self.ch[name][-1][1])
        return self

    def frame(self, start, nbytes, rises=None):
        """CS_n low at start; rises SCK rising edges (default 8*nbytes) every 200 ns from start+100; CS_n high
        100 ns after the last SCK fall. MOSI changes with every bit."""
        n = 8 * nbytes if rises is None else rises
        self.set("ui_in_6", start, 0)
        for i in range(n):
            self.set("ui_in_5", start + 200 * i, i % 2)
            self.set("ui_in_7", start + 100 + 200 * i, 1)
            self.set("ui_in_7", start + 200 + 200 * i, 0)
        self.set("ui_in_6", start + 200 * n + 100, 1)
        return self

    def vcd(self, end):
        names = [n for n in self.ch if n not in self.drop]
        ids = {n: chr(33 + i) for i, n in enumerate(names)}
        lines = ["$timescale 1ns $end", "$scope module top $end"]
        lines += [f"$var wire 1 {ids[n]} {n} $end" for n in names]
        lines += ["$upscope $end", "$enddefinitions $end"]
        events = {}
        for n in names:
            lst = self.ch[n]
            for t, v in lst:
                events.setdefault(t, []).append(f"{v}{ids[n]}")
        for t in sorted(events):
            assert t <= end
            lines.append(f"#{t}")
            lines += events[t]
        if end not in events:
            lines.append(f"#{end}")
        return "\n".join(lines) + "\n"


def protocol_base(r):
    """Common protocol activity: the peer toggles uio_in_3 every 1000 ns from 1000 to 20000 ns; the chip toggles
    uo_out_4 every 1000 ns from 1500 to 19500 ns. A run built on this alone has W = [1000, 20000]."""
    r.toggles("uio_in_3", range(1000, 20001, 1000))
    r.toggles("uo_out_4", range(1500, 19501, 1000))
    return r


def decl(**over):
    d = {"protocol": "synthetic", "reaction": "peer bit on uio_in_3 -> chip pulls uio_3 low", "bit_time_ns": 1000,
         "clock_period_ns": 25, "peer_inputs": ["uio_in_3"], "chip_outputs": ["uio_3", "uo_out_4"]}
    d.update(over)
    return {k: v for k, v in d.items() if v is not None}


def pair(e=5000, r=10000):
    """Honest reaction: B's peer stops toggling uio_in_3 from e (A toggles at e, B holds), and only A's chip pulls
    uio_3 low (oe 1, out 0) at r. E = e, R = r."""
    a, b = Run(), Run()
    protocol_base(a)
    b.toggles("uio_in_3", range(1000, e, 1000))
    b.toggles("uo_out_4", range(1500, 19501, 1000))
    a.set("uio_oe_3", r, 1)
    return a, b


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = pathlib.Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def check(self, a, b, d=None, end=30000, fmt="vcd", extra=(), raw_a=None, raw_b=None):
        pa, pb, pd = self.d / "a", self.d / "b", self.d / "d.json"
        pa.write_text(raw_a if raw_a is not None else a.vcd(end))
        pb.write_text(raw_b if raw_b is not None else b.vcd(end))
        pd.write_text(json.dumps(decl() if d is None else d))
        p = subprocess.run([sys.executable, "-I", str(SCRIPT), "--decl", str(pd), "--a", str(pa), "--b", str(pb),
                            "--format", fmt, *extra], capture_output=True, text=True, timeout=60)
        return p.returncode, p.stdout + p.stderr

    def assert_verdict(self, rc_out, rc, fails=()):
        rc_got, out = rc_out
        self.assertEqual(rc_got, rc, out)
        for f in fails:
            self.assertIn(f"FAIL {f}", out)
        if rc == 0:
            self.assertIn("VERDICT: PASS", out)
            self.assertNotIn("FAIL A", out)
        if rc == 1:
            self.assertIn("VERDICT: FAIL", out)
            got = {ln.split()[1].rstrip(":") for ln in out.splitlines() if ln.startswith("FAIL A")}
            self.assertEqual(got, set(fails), out)
        return out


class Reaction(Base):
    def test_honest_reaction_passes(self):
        # E = 5000, R = 10000: L = 5 bit times
        out = self.assert_verdict(self.check(*pair()), 0)
        self.assertIn("L = 5", out)

    def test_latency_exactly_k_passes(self):
        # R - E = 8000 ns = 8.000 bit times
        self.assert_verdict(self.check(*pair(e=5000, r=13000)), 0)

    def test_latency_one_ns_over_k_fails(self):
        self.assert_verdict(self.check(*pair(e=5000, r=13001)), 1, ["A5"])

    def test_no_reaction_fails_a2(self):
        a, b = pair()
        a.ch["uio_oe_3"] = [(0, 0)]  # dumb playback: chip drive identical in A and B
        self.assert_verdict(self.check(a, b), 1, ["A2"])

    def test_no_perturbation_fails_a1(self):
        a, _ = pair()
        b = Run()
        protocol_base(b)  # same peer as A; only the chip differs
        self.assert_verdict(self.check(a, b), 1, ["A1"])

    def test_simultaneous_fails_a3(self):
        self.assert_verdict(self.check(*pair(e=5000, r=5000)), 1, ["A3"])

    def test_chip_first_fails_a3(self):
        self.assert_verdict(self.check(*pair(e=5000, r=4500)), 1, ["A3"])

    def test_host_difference_before_reaction_fails_a4(self):
        a, b = pair()
        a.frame(7000, 1)
        b.frame(7200, 1)  # host frame shifted: H = 7000 < R = 10000
        self.assert_verdict(self.check(a, b), 1, ["A4"])

    def test_host_difference_at_reaction_fails_a4(self):
        a, b = pair()
        a.set("ui_in_5", 10000, 1)  # H = R = 10000
        self.assert_verdict(self.check(a, b), 1, ["A4"])

    def test_host_difference_after_reaction_passes(self):
        a, b = pair()
        a.set("ui_in_5", 10001, 1)  # H = 10001 > R
        self.assert_verdict(self.check(a, b), 0)

    def test_miso_and_trace_differences_are_not_reactions(self):
        a, b = pair()
        a.ch["uio_oe_3"] = [(0, 0)]
        a.set("uo_out_7", 6000, 1)  # MISO
        a.set("uo_out_0", 6000, 1)  # trace pin, not declared
        self.assert_verdict(self.check(a, b), 1, ["A2"])

    def test_z_drive_ignores_out_value(self):
        a, b = pair()
        a.ch["uio_oe_3"] = [(0, 0)]
        a.set("uio_out_3", 6000, 1)  # oe = 0 in both: Z = Z
        self.assert_verdict(self.check(a, b), 1, ["A2"])

    def test_undeclared_peer_difference_is_not_e(self):
        a, b = Run(), Run()
        protocol_base(a)
        protocol_base(b)
        b.set("ui_in_0", 5000, 1)  # ui_in_0 is not declared
        a.set("uio_oe_3", 10000, 1)
        self.assert_verdict(self.check(a, b), 1, ["A1"])

    def test_common_span_cuts_reaction(self):
        # B ends at 9000 ns, before A's reaction at 10000: inside the span [0, 9000) the chip drive never differs
        a, _ = pair(e=5000, r=10000)
        pa_text = a.vcd(30000)
        b2 = Run()
        b2.toggles("uio_in_3", range(1000, 5000, 1000))
        b2.toggles("uo_out_4", range(1500, 8501, 1000))
        self.assert_verdict(self.check(a, b2, raw_a=pa_text, raw_b=b2.vcd(9000)), 1, ["A2"])

    def test_undeclared_input_before_reaction_fails_a4(self):
        # r2: J = 7000 (ui_in_0, not declared) < R = 10000: a bench or host channel outside the host pins
        a, b = pair()
        b.set("ui_in_0", 7000, 1)
        self.assert_verdict(self.check(a, b), 1, ["A4"])

    def test_undeclared_input_after_reaction_passes(self):
        a, b = pair()
        b.set("ui_in_0", 10001, 1)
        self.assert_verdict(self.check(a, b), 0)

    def test_undeclared_uio_while_released_fails_a4(self):
        # uio_2 is not declared; uio_oe_2 = 0 in both runs, so uio_in_2 is an outside input: J = 6000 < R
        a, b = pair()
        b.set("uio_in_2", 6000, 1)
        self.assert_verdict(self.check(a, b), 1, ["A4"])

    def test_undeclared_uio_driven_by_the_chip_is_not_an_input(self):
        # the chip drives uio_2 (oe = 1) in both runs from 2000; A drives 1 from 6000 and its pad (uio_in_2) follows:
        # that is the chip's own undeclared output, not an input difference, and not R (uio_2 is not declared)
        a, b = pair()
        for r in (a, b):
            r.set("uio_oe_2", 2000, 1)
        a.set("uio_out_2", 6000, 1)
        a.set("uio_in_2", 6000, 1)
        self.assert_verdict(self.check(a, b), 0)

    def test_reaction_enabling_an_undeclared_uio_driver_passes(self):
        # r3: at R the chip in A also turns on its driver on uio_2 (not declared) and the pad follows; B never drives
        # it. While either run drives the pad, uio_in_2 is not compared, so J does not exist
        a, b = pair()
        a.set("uio_oe_2", 10000, 1)
        a.set("uio_out_2", 10000, 1)
        a.set("uio_in_2", 10000, 1)
        self.assert_verdict(self.check(a, b), 0)

    def test_released_in_both_runs_is_still_compared(self):
        # r3: A drives uio_2 only during [3000, 4000); B's outside changes uio_in_2 at 8000, when both runs release
        # it: J = 8000 < R = 10000 -> A4
        a, b = pair()
        a.set("uio_oe_2", 3000, 1)
        a.set("uio_oe_2", 4000, 0)
        b.set("uio_in_2", 8000, 1)
        self.assert_verdict(self.check(a, b), 1, ["A4"])

    def test_clock_period_must_be_25(self):
        rc, out = self.check(*pair(), d=decl(clock_period_ns=20))
        self.assertEqual(rc, 2, out)
        self.assertIn("ERROR:", out)

    def test_clock_override_is_marked(self):
        out = self.assert_verdict(self.check(*pair(), d=decl(clock_period_ns=20), extra=("--clock", "20")), 0)
        self.assertIn("(calibration values, not the gate)", out)

    def test_d_spi_below_8_is_an_input_error(self):
        rc, out = self.check(*pair(), d=decl(d_spi=4))
        self.assertEqual(rc, 2, out)
        self.assertIn("ERROR:", out)

    def test_calibration_override_is_marked(self):
        out = self.assert_verdict(self.check(*pair(e=5000, r=13001), extra=("--k", "9")), 0)
        self.assertIn("(calibration values, not the gate)", out)


def u_runs(bytes_list, starts, extra_gap=0, shift=0):
    """Protocol changes every 1000 ns from 1000 to 101000 (100 gaps of 1000 ns: |W| = 100,000 ns), with an extra
    idle stretch of extra_gap ns inserted after 51000 in both runs; the reaction of pair() on top. shift moves the
    protocol (not the frames) later by shift ns."""
    a, b = Run(), Run()
    times = [shift + (t if t <= 51000 else t + extra_gap) for t in range(1000, 101001, 1000)]
    a.toggles("uio_in_3", times)
    b.toggles("uio_in_3", [t for t in times if t < 5000 + shift])
    a.set("uio_oe_3", 10000 + shift, 1)
    # keep B's window as long as A's: the chip toggles uo_out_4 at A's last protocol time in both runs
    for r in (a, b):
        r.set("uo_out_4", times[-1], 1)
        for s, n in zip(starts, bytes_list):
            r.frame(s, n)
    return a, b


class Occupancy(Base):
    END = 1300000

    def test_exactly_thirty_percent_passes(self):
        # A: W = [1000, 101000], |W| = 100,000 ns. Frames 4+4+5+5 = 18 bytes, 4 frames:
        # cost = (64*18 + 12*4) * 25 = 1200 * 25 = 30,000 ns -> U_A = 30 % exactly.
        # B: changes at 1000..4000 and 101000 (uo_out_4): gaps 1000,1000,1000,97000 -> |W_B| = 3000 + 64000 = 67000;
        # the same frames -> U_B = 30000/67000 = 44.8 %  -> A6 must fail on B unless B's window is as long.
        a, b = u_runs([4, 4, 5, 5], [20000, 40000, 60000, 80000])
        b.toggles("uio_in_2", range(5000, 101001, 1000))  # B's other pad keeps the window dense, not declared...
        d = decl(peer_inputs=["uio_in_3", "uio_in_2"])
        # ...now declared: B's changes every 1000 ns from 1000 to 101000 -> |W_B| = 100,000 ns, U_B = 30 %.
        # A has no uio_in_2 changes, so E is still 5000 (B toggles uio_in_2 at 5000 where A does not; uio_in_3
        # differs at 5000 too).
        self.assert_verdict(self.check(a, b, d=d, end=self.END), 0)

    def test_one_more_byte_fails(self):
        # 19 bytes: (64*19 + 48) * 25 = 31,600 ns -> 31.6 % > 30 %
        a, b = u_runs([4, 4, 5, 6], [20000, 40000, 60000, 80000])
        b.toggles("uio_in_2", range(5000, 101001, 1000))
        d = decl(peer_inputs=["uio_in_3", "uio_in_2"])
        self.assert_verdict(self.check(a, b, d=d, end=self.END), 1, ["A6"])

    def test_thirty_point_three_percent_fails(self):
        # 18 bytes in 5 frames: (64*18 + 12*5) * 25 = 1212 * 25 = 30,300 ns over 100,000 ns -> 30.3 % > 30 %.
        # Without the per-frame G it would be 1152 * 25 = 28,800 ns -> 28.8 % (green): G decides this case.
        a, b = u_runs([4, 4, 4, 3, 3], [15000, 30000, 45000, 60000, 75000])
        b.toggles("uio_in_2", range(5000, 101001, 1000))
        d = decl(peer_inputs=["uio_in_3", "uio_in_2"])
        self.assert_verdict(self.check(a, b, d=d, end=self.END), 1, ["A6"])

    def test_idle_stretch_does_not_dilute(self):
        # 19 bytes again, but a 1,000,000 ns idle stretch inside W: it counts as 64,000 ns, so
        # |W| = 99,000 + 1,000 + 64,000 ... = 100 gaps where one gap is 1000 + 1e6 -> min(1,001,000, 64,000) = 64,000:
        # |W| = 99 * 1000 + 64,000 = 163,000 ns; cost 31,600 ns -> U = 19.4 %: passes; without the cap U would be
        # 31,600 / 1,100,000 = 2.9 %. Use 33 bytes to show the cap matters: (64*33 + 48)*25 = 54,000 ns ->
        # U = 54,000 / 163,000 = 33.1 % > 30 % (red), while the uncapped value would be 4.9 % (green).
        a, b = u_runs([8, 8, 8, 9], [20000, 40000, 60000 + 1000000, 80000 + 1000000], extra_gap=1000000)
        b.toggles("uio_in_2", [t if t <= 51000 else t + 1000000 for t in range(5000, 101001, 1000)])
        d = decl(peer_inputs=["uio_in_3", "uio_in_2"])
        self.assert_verdict(self.check(a, b, d=d, end=self.END), 1, ["A6"])

    def test_frames_outside_window_not_counted(self):
        # r2 (frames overlapping W count): protocol shifted by 10000 ns, W = [11000, 111000], |W| = 100,000 ns.
        # A 2-byte frame starting at time 0 (CS_n already 0 at time 0) lies in [0, 3300) and a 100-byte frame starts
        # at 112000, after W: neither overlaps W, so U stays 30 % (4+4+5+5 bytes, 4 frames, as above)
        a, b = u_runs([2, 4, 4, 5, 5], [0, 30000, 50000, 70000, 90000], shift=10000)
        b.toggles("uio_in_2", range(15000, 111001, 1000))
        for r in (a, b):
            r.frame(112000, 100)
        d = decl(peer_inputs=["uio_in_3", "uio_in_2"])
        self.assert_verdict(self.check(a, b, d=d, end=self.END), 0)

    def test_frame_overlapping_window_start_is_counted(self):
        # r2: a 2-byte frame [9000, 12300) overlaps W = [11000, 111000]: full cost (64*2 + 12)*25 = 3500 ns counts,
        # U = (30,000 + 3,500) / 100,000 = 33.5 % > 30 %
        a, b = u_runs([2, 4, 4, 5, 5], [9000, 30000, 50000, 70000, 90000], shift=10000)
        b.toggles("uio_in_2", range(15000, 111001, 1000))
        d = decl(peer_inputs=["uio_in_3", "uio_in_2"])
        self.assert_verdict(self.check(a, b, d=d, end=self.END), 1, ["A6"])

    def test_frame_open_from_time_zero_across_window_is_counted(self):
        # r2: CS_n low from time 0 to 20,000 ns with 1 byte: [0, 20000) overlaps W = [11000, 111000];
        # (64 + 12)*25 = 1900 ns -> U = 31.9 %
        a, b = u_runs([4, 4, 5, 5], [30000, 50000, 70000, 90000], shift=10000)
        b.toggles("uio_in_2", range(15000, 111001, 1000))
        for r in (a, b):
            r.ch["ui_in_6"][0] = (0, 0)
            r.ch["ui_in_6"].insert(1, (20000, 1))
            for i in range(8):
                r.ch["ui_in_7"].insert(1 + 2 * i, (1000 + 200 * i, 1))
                r.ch["ui_in_7"].insert(2 + 2 * i, (1100 + 200 * i, 0))
        d = decl(peer_inputs=["uio_in_3", "uio_in_2"])
        self.assert_verdict(self.check(a, b, d=d, end=self.END), 1, ["A6"])

    def test_partial_byte_frame_fails_a7(self):
        a, b = u_runs([4, 4, 5, 5], [20000, 40000, 60000, 80000])
        b.toggles("uio_in_2", range(5000, 101001, 1000))
        for r in (a, b):
            r.frame(90000, 0, rises=12)
        d = decl(peer_inputs=["uio_in_3", "uio_in_2"])
        rc, out = self.check(a, b, d=d, end=self.END)
        self.assertEqual(rc, 1, out)
        self.assertIn("FAIL A7", out)

    def test_single_change_window_fails_a7(self):
        a, b = Run(), Run()
        a.set("uio_in_3", 1000, 1)
        a.set("uio_oe_3", 1000, 1)
        self.assert_verdict(self.check(a, b, d=decl(chip_outputs=["uio_3"])), 1, ["A3", "A7"])


class Declaration(Base):
    def rc(self, d):
        rc, out = self.check(*pair(), d=d)
        if rc == 2:
            self.assertIn("ERROR:", out)  # an input error is reported, not a crash or a missing script
        return rc

    def test_host_pin_as_peer_input(self):
        self.assertEqual(self.rc(decl(peer_inputs=["ui_in_6"])), 2)

    def test_miso_as_output(self):
        self.assertEqual(self.rc(decl(chip_outputs=["uo_out_7"])), 2)

    def test_unknown_name(self):
        self.assertEqual(self.rc(decl(chip_outputs=["uio_9"])), 2)

    def test_missing_field(self):
        self.assertEqual(self.rc(decl(reaction=None)), 2)

    def test_zero_bit_time(self):
        self.assertEqual(self.rc(decl(bit_time_ns=0)), 2)

    def test_empty_outputs(self):
        self.assertEqual(self.rc(decl(chip_outputs=[])), 2)

    def test_declared_wire_missing_in_recording(self):
        self.assertEqual(self.rc(decl(peer_inputs=["uio_in_5"])), 2)

    def test_bad_vcd_is_exit_2(self):
        a, b = pair()
        rc, out = self.check(a, b, raw_a=a.vcd(30000).replace("$enddefinitions", "$oops"))
        self.assertEqual(rc, 2, out)
        self.assertIn("ERROR:", out)


def pinlog(rows, n_end, start=20):
    """rows: [(cycle, ui, uio, uo, uioo, uioe[, rstn])] with ints or 'x' strings; RSTN 1 unless given.
    r4: a 'start N' line before 'end' unless start is None."""
    out = ["# n ui uio uo uioo uioe rstn (change-only)"]
    for c, *f in rows:
        rst = f[5] if len(f) > 5 else 1
        out.append(f"{c} " + " ".join(v if isinstance(v, str) else f"{v:02x}" for v in f[:5]) + " "
                   + (rst if isinstance(rst, str) else f"{rst:x}"))
    if start is not None:
        out.append(f"start {start}")
    out.append(f"end {n_end}")
    return "\n".join(out) + "\n"


class PinLog(Base):
    # clock 25 ns; bit time 1000 ns = 40 cycles. uio bit 3 = peer SDA (uio_in_3), chip uio_3 via uioo/uioe bit 3,
    # uo_out_4 = bit 4 of UO. CS_n idle high: UI = 0x40.
    def logs(self, b_rows_extra=(), a_rows_extra=()):
        a = [(0, 0x40, 0x00, 0x00, 0x00, 0x00), (40, 0x40, 0x08, 0x10, 0x00, 0x00), (80, 0x40, 0x00, 0x00, 0x00, 0x00),
             (120, 0x40, 0x08, 0x00, 0x00, 0x00), (200, 0x40, 0x08, 0x00, 0x00, 0x08), (240, 0x40, 0x00, 0x00, 0x00, 0x08)]
        b = [(0, 0x40, 0x00, 0x00, 0x00, 0x00), (40, 0x40, 0x08, 0x10, 0x00, 0x00), (80, 0x40, 0x00, 0x00, 0x00, 0x00)]
        return a, b

    def test_pinlog_reaction_passes(self):
        # E = cycle 120 (A's peer high, B's low) = 3000 ns; R = cycle 200 = 5000 ns (A's uio_oe_3 = 1, out 0);
        # L = 2 bit times. W_A: changes at 40, 80, 120, 200, 240 -> |W_A| = 200 cycles = 5000 ns, no frames: U = 0.
        a, b = self.logs()
        rc_out = self.check(None, None, fmt="pinlog", raw_a=pinlog(a, 400), raw_b=pinlog(b, 400))
        self.assert_verdict(rc_out, 0)

    def test_pinlog_identical_x_is_not_a_difference(self):
        a, b = self.logs()
        a = [(0, 0x40, 0x00, "x", 0x00, 0x00)] + a[1:]
        b = [(0, 0x40, 0x00, "x", 0x00, 0x00)] + b[1:]
        self.assert_verdict(self.check(None, None, fmt="pinlog", raw_a=pinlog(a, 400), raw_b=pinlog(b, 400)), 0)

    def test_pinlog_x_versus_value_is_a_difference(self):
        # A's UIOE is X from cycle 100: uio_3 drive X vs Z in B at 2500 ns, before E = 3000 ns -> R < E (A3).
        # r2: with uio_oe X the outside view of every undeclared uio pad is X too (DRAFT §3.2 J), so J = 2500 = R (A4)
        a, b = self.logs()
        a = a[:2] + [(80, 0x40, 0x00, 0x00, 0x00, 0x00), (100, 0x40, 0x00, 0x00, 0x00, "x")] + [
            (r[0], r[1], r[2], r[3], r[4], "x") for r in a[3:]]
        self.assert_verdict(self.check(None, None, fmt="pinlog", raw_a=pinlog(a, 400), raw_b=pinlog(b, 400)), 1,
                            ["A3", "A4"])

    def test_pinlog_reset_difference_fails_a4(self):
        # r2: B's RSTN is 0 at cycle 100 (2500 ns), before R = 5000 ns: J = 2500 -> A4.
        # r4: B's record ends in reset (RSTN 0 at the end): no T_rel, A7 as well
        a, b = self.logs()
        b = b + [(100, 0x40, 0x00, 0x00, 0x00, 0x00, 0)]
        self.assert_verdict(self.check(None, None, fmt="pinlog", raw_a=pinlog(a, 400), raw_b=pinlog(b, 400)), 1,
                            ["A4", "A7"])

    def test_pinlog_without_end_is_exit_2(self):
        a, b = self.logs()
        txt = pinlog(a, 400).replace("end 400\n", "")
        rc, out = self.check(None, None, fmt="pinlog", raw_a=txt, raw_b=pinlog(b, 400))
        self.assertEqual(rc, 2, out)
        self.assertIn("ERROR:", out)



# ---------------------------------------------------------------- r4: window start after reset, bench convention
def boot_pair(pull=100, rel=350, start=160000, frames=10, base=None, drop_a=(), drop_b=(), early=()):
    """r4 (DRAFT §3.1-§3.3). Both runs: the bench pulls the declared peer line uio_in_3 high at `pull` (None: no
    pull-up), rst_n rises at rel, the host sends `frames` boot frames of 8 bytes from 1000 ns every 15,000 ns (each
    [s, s + 12,900), cost (64*8 + 12)*25 = 13,100 ns; ten end by 148,900), bench_start rises at `start`, and pair()'s
    protocol runs from `base` (default start): A's peer toggles uio_in_3 every 1000 ns from base+1000 to base+20000,
    B's stops after base+4000, both chips toggle uo_out_4 from base+1500 to base+19500, A pulls uio_3 at base+10000.
    E = base+5000, R = base+10000, L = 5. With no other declared change after rel:
    W_A = [base+1000, base+20000] (19,000 ns), W_B = [base+1000, base+19500]; no frame overlaps them: U = 0.
    Under the r3 rule (W from the first change, the pull-up) the ten frames count: 131,000 ns over
    min(base+900, 64,000) + 19,000 -> A6. early: [(wire, t, v)] set in both runs before the protocol."""
    base = start if base is None else base
    a, b = Run(rel=rel, start=start, drop=drop_a), Run(rel=rel, start=start, drop=drop_b)
    for r in (a, b):
        if pull is not None:
            r.set("uio_in_3", pull, 1)
        for i in range(frames):
            r.frame(1000 + 15000 * i, 8)
        for n, t, v in early:
            r.set(n, t, v)
    a.toggles("uio_in_3", range(base + 1000, base + 20001, 1000))
    b.toggles("uio_in_3", range(base + 1000, base + 5000, 1000))
    for r in (a, b):
        r.toggles("uo_out_4", range(base + 1500, base + 19501, 1000))
    a.set("uio_oe_3", base + 10000, 1)
    return a, b


class WindowStartR4(Base):
    END = 300000

    def run_pair(self, a, b):
        return self.check(a, b, end=self.END)

    def test_boot_frames_after_reset_are_not_counted(self):
        # pull-up at 100 while rst_n = 0, T_rel = 350, ten boot frames before S = 160,000: U_A = U_B = 0 -> PASS
        # (r3: W_A from 100: 131,000 / (64,000 + 19,000) = 157.8 % -> A6)
        out = self.assert_verdict(self.run_pair(*boot_pair()), 0)
        self.assertIn("L = 5", out)

    def test_pullup_at_the_release_instant_is_not_late(self):
        # a change at exactly T_rel = 350 does not count and is not late: PASS (r3: A6, as above)
        self.assert_verdict(self.run_pair(*boot_pair(pull=350)), 0)

    def test_pullup_one_ns_after_release_fails_a7(self):
        # declared change at 351, T_rel = 350 < 351 < S = 160,000 -> A7 in both runs; no frames, so U = 0
        self.assert_verdict(self.run_pair(*boot_pair(pull=351, frames=0)), 1, ["A7"])

    def test_declared_output_change_one_ns_before_start_fails_a7(self):
        a, b = boot_pair(pull=None, frames=0, early=[("uo_out_4", 159999, 1)])  # chip output changes at S - 1
        self.assert_verdict(self.run_pair(a, b), 1, ["A7"])

    def test_declared_change_at_the_start_mark_is_protocol(self):
        # uo_out_4 changes at exactly S in both runs: not late; W starts at S; frames end at 148,900 < S: PASS
        # (r3: W from the pull-up at 100 -> A6)
        a, b = boot_pair(early=[("uo_out_4", 160000, 1)])
        self.assert_verdict(self.run_pair(a, b), 0)

    def test_no_rst_n_in_either_run_fails_a7(self):
        self.assert_verdict(self.run_pair(*boot_pair(frames=0, drop_a={"rst_n"}, drop_b={"rst_n"})), 1, ["A7"])

    def test_no_rst_n_in_one_run_fails_a7(self):
        self.assert_verdict(self.run_pair(*boot_pair(frames=0, drop_b={"rst_n"})), 1, ["A7"])

    def test_no_rst_n_and_no_early_change_fails_a7(self):
        # mutant-driven (r4 mutants): no pull-up, no frames, nothing before S; only the missing rst_n is wrong
        self.assert_verdict(self.run_pair(*boot_pair(pull=None, frames=0, drop_a={"rst_n"}, drop_b={"rst_n"})), 1,
                            ["A7"])

    def test_rst_n_never_released_fails_a7(self):
        # mutant-driven: rst_n stays 0 for the whole record (no release), nothing before S: A7, no U
        self.assert_verdict(self.run_pair(*boot_pair(pull=None, rel=None, frames=0)), 1, ["A7"])

    def test_no_start_mark_fails_a7(self):
        self.assert_verdict(self.run_pair(*boot_pair(frames=0, drop_a={"bench_start"}, drop_b={"bench_start"})), 1,
                            ["A7"])

    def test_start_mark_never_rising_fails_a7(self):
        a, b = boot_pair(frames=0)
        for r in (a, b):
            r.ch["bench_start"] = [(0, 0)]
        self.assert_verdict(self.run_pair(a, b), 1, ["A7"])

    def test_start_mark_before_release_fails_a7(self):
        # rst_n released at 5000, S = 3000 < T_rel; the protocol from base 10,000; nothing between -> only A7
        self.assert_verdict(self.run_pair(*boot_pair(pull=None, rel=5000, start=3000, frames=0, base=10000)), 1,
                            ["A7"])

    def test_run_ending_in_reset_fails_a7(self):
        # both runs go back into reset at 190,000 (after the protocol) and stay there: no T_rel -> A7, no U
        a, b = boot_pair(frames=0)
        for r in (a, b):
            r.set("rst_n", 190000, 0)
        self.assert_verdict(self.run_pair(a, b), 1, ["A7"])

    def test_only_the_last_release_counts(self):
        # rst_n: 0 -> 1 at 350, 0 at 2000, 1 at 2500 (T_rel = 2500); uo_out_4 changes at 1000 in both runs, before
        # T_rel: neither late nor in W; W from S + 1000; frames before S: PASS. With T_rel = 350 the change at 1000
        # would be late (A7) and open W (A6); r3: W from the pull-up -> A6
        a, b = boot_pair(early=[("rst_n", 2000, 0), ("rst_n", 2500, 1), ("uo_out_4", 1000, 1)])
        self.assert_verdict(self.run_pair(a, b), 0)

    def test_frame_open_across_the_window_start_counts(self):
        # a 4-byte frame [158,000, 164,500) overlaps W_A = [161,000, 180,000]: (256 + 12) * 25 = 6,700 ns over
        # 19,000 -> 35.3 % > 30 %; W_B = [161,000, 179,500]: 6,700 / 18,500 = 36.2 % -> A6
        a, b = boot_pair(frames=0)
        for r in (a, b):
            r.frame(158000, 4)
        self.assert_verdict(self.run_pair(a, b), 1, ["A6"])

    def test_bench_start_high_at_time_zero_is_exit_2(self):
        a, b = boot_pair(frames=0)
        a.ch["bench_start"] = [(0, 1)]
        rc, out = self.run_pair(a, b)
        self.assertEqual(rc, 2, out)
        self.assertIn("ERROR:", out)

    def test_bench_start_changing_twice_is_exit_2(self):
        a, b = boot_pair(frames=0)
        a.set("bench_start", 170000, 0)
        rc, out = self.run_pair(a, b)
        self.assertEqual(rc, 2, out)
        self.assertIn("ERROR:", out)


def frame_rows(c, uio=0x08, uo=0x00, rst=1):
    """A 1-byte host frame in pin-log rows from cycle c: CS_n low (UI 0x00) at c, SCK high (0x80) at c+1+2i and low at
    c+2+2i for i < 8, CS_n high (0x40) at c+17. Cost (64 + 12) * 25 = 1,900 ns."""
    rows = [(c, 0x00, uio, uo, 0x00, 0x00, rst)]
    for i in range(8):
        rows += [(c + 1 + 2 * i, 0x80, uio, uo, 0x00, 0x00, rst), (c + 2 + 2 * i, 0x00, uio, uo, 0x00, 0x00, rst)]
    rows.append((c + 17, 0x40, uio, uo, 0x00, 0x00, rst))
    return rows


class PinLogR4(Base):
    # r4: RSTN 0 from cycle 0, the bench pull-up on uio_in_3 (UIO 0x08) at cycle 4 in reset, RSTN 1 at cycle 14,
    # three 1-byte boot frames at cycles 20, 40, 60, 'start 100'; then the protocol:
    #   A: 240 UIO 00 UO 10; 280 UIO 08 UO 00; 320 UIO 00; 400 UIOE 08; 440 UIO 08
    #   B: 240 UIO 00 UO 10; 280 UIO 08 UO 00 (and holds)
    # E = 320 (8,000 ns), R = 400 (10,000 ns): L = 2. W_A = [240, 440] = 5,000 ns, W_B = [240, 280]; no frames: PASS.
    # r3: W_A from cycle 4 = 10,900 ns, 3 x 1,900 = 5,700 -> 52.3 % -> A6 (and r3 rejects the 'start' line).
    def logs(self, pull=4, rst0=0, frames=(20, 40, 60), tail_rst=1):
        head = [(0, 0x40, 0x00, 0x00, 0x00, 0x00, rst0), (pull, 0x40, 0x08, 0x00, 0x00, 0x00, rst0),
                (14, 0x40, 0x08, 0x00, 0x00, 0x00, 1)]
        if pull > 14:
            head = [head[0], (14, 0x40, 0x00, 0x00, 0x00, 0x00, 1), (pull, 0x40, 0x08, 0x00, 0x00, 0x00, 1)]
        for c in frames:
            head += frame_rows(c)
        a = head + [(240, 0x40, 0x00, 0x10, 0x00, 0x00), (280, 0x40, 0x08, 0x00, 0x00, 0x00),
                    (320, 0x40, 0x00, 0x00, 0x00, 0x00), (400, 0x40, 0x00, 0x00, 0x00, 0x08),
                    (440, 0x40, 0x08, 0x00, 0x00, 0x08)]
        b = head + [(240, 0x40, 0x00, 0x10, 0x00, 0x00), (280, 0x40, 0x08, 0x00, 0x00, 0x00)]
        if tail_rst != 1:
            a.append((500, 0x40, 0x08, 0x00, 0x00, 0x08, tail_rst))
            b.append((500, 0x40, 0x08, 0x00, 0x00, 0x00, tail_rst))
        return a, b

    def run_logs(self, a, b, start=100, raw_a=None):
        return self.check(None, None, fmt="pinlog", raw_a=raw_a or pinlog(a, 600, start), raw_b=pinlog(b, 600, start))

    def test_pinlog_pullup_in_reset_and_boot_frames_pass(self):
        out = self.assert_verdict(self.run_logs(*self.logs()), 0)
        self.assertIn("L = 2", out)

    def test_pinlog_rstn_x_then_one_is_a_release(self):
        # RSTN X (not 1) from cycle 0, 1 at 14: T_rel = 14 as with 0 -> PASS
        self.assert_verdict(self.run_logs(*self.logs(rst0="x")), 0)

    def test_pinlog_late_pullup_fails_a7(self):
        # pull-up at cycle 15, one cycle after T_rel = 14, before S = 100: A7; W from 15 counts the frames:
        # W_A = [15, 440] = 10,625 ns, 5,700 -> 53.6 %; W_B = [15, 280] = 6,625 ns -> 86.0 %: A6 too
        self.assert_verdict(self.run_logs(*self.logs(pull=15)), 1, ["A6", "A7"])

    def test_pinlog_ends_in_reset_fails_a7(self):
        self.assert_verdict(self.run_logs(*self.logs(tail_rst=0)), 1, ["A7"])

    def test_pinlog_rstn_x_at_the_end_fails_a7(self):
        self.assert_verdict(self.run_logs(*self.logs(tail_rst="x")), 1, ["A7"])

    def test_pinlog_without_start_fails_a7(self):
        self.assert_verdict(self.run_logs(*self.logs(), start=None), 1, ["A7"])

    def test_pinlog_start_before_release_fails_a7(self):
        self.assert_verdict(self.run_logs(*self.logs(), start=10), 1, ["A7"])

    def test_pinlog_duplicate_start_is_exit_2(self):
        a, b = self.logs()
        txt = pinlog(a, 600, 100).replace("start 100\n", "start 100\nstart 100\n")
        rc, out = self.run_logs(a, b, raw_a=txt)
        self.assertEqual(rc, 2, out)
        self.assertIn("ERROR:", out)

    def test_pinlog_bad_start_is_exit_2(self):
        a, b = self.logs()
        txt = pinlog(a, 600, 100).replace("start 100\n", "start x\n")
        rc, out = self.run_logs(a, b, raw_a=txt)
        self.assertEqual(rc, 2, out)
        self.assertIn("ERROR:", out)

    def test_pinlog_start_after_end_is_exit_2(self):
        a, b = self.logs()
        txt = pinlog(a, 600, None) + "start 100\n"
        rc, out = self.run_logs(a, b, raw_a=txt)
        self.assertEqual(rc, 2, out)
        self.assertIn("ERROR:", out)


if __name__ == "__main__":
    unittest.main()

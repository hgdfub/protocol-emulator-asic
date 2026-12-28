#!/usr/bin/env python3
"""Pure-Python tests of test/proto_model (W3 WP8b step B4): fp, peers, views, hostops, uartstim, n9. No OCaml, no
cocotb, no sigrok: these run on the host (sub-plan B4 gate: "纯 Python 部分本机先红后绿再变异"). The model runs
are replaced by a fake runner whose "chip" is a small Python function of the stimulus; the image tests
(test_image.py) run the same code against tools/modelrun, cocotb and sigrok.
usage: python3 test/proto_model/tests/test_pure.py      One PASS/FAIL line per check, SUMMARY, exit 1 on a failure.
       PM_IMPL=test/proto_model/tests/stubs python3 ... runs the same tests against the stubs (the red run).
Expected values are derived in the comments from the rules the modules implement (their docstrings cite isa.md
and the WP8b-A brief), not from running the modules.
"""
import json
import os
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
# PM_IMPL: a directory whose fp, hostops, n9, peers, uartstim, views are used instead (the red stubs in
# tests/stubs, or a mutant copy); pm and vcd1 always come from test/proto_model and test/judges
if os.environ.get("PM_IMPL"):
    sys.path.insert(0, os.environ["PM_IMPL"])
import fp  # noqa: E402
import hostops  # noqa: E402
import n9  # noqa: E402
import peers  # noqa: E402
import pm  # noqa: E402
import uartstim  # noqa: E402
import views  # noqa: E402
import vcd1  # noqa: E402

RESULTS = []


class Check(Exception):
    pass


def fail(m):
    raise Check(m)


def eq(what, got, want):
    if got != want:
        fail(f"{what}: got {got!r}, want {want!r}")


def test(name, f):
    try:
        f()
        RESULTS.append((name, None))
    except Check as e:
        RESULTS.append((name, str(e)))
    except Exception as e:  # noqa: BLE001
        RESULTS.append((name, f"exception {e!r}"))


# ---------------------------------------------------------------- fakes

def wave_of(ch, end):
    """A vcd1.Wave with every pad-view name; ch overrides some (change lists from 0)."""
    names = pm.PAD_INPUTS + pm.CHIP_OUTPUTS + ["v_" + p for p in pm.PAD_INPUTS]
    return vcd1.Wave({n: list(ch.get(n, [(0, 0)])) for n in names}, end)


class FakeRun:
    def __init__(self, wave, rc=0, stderr=""):
        self.wave, self.rc, self.stderr, self.notes = wave, rc, stderr, []


def level_list(events, pad):
    ch = [(t, lv) for t, p, lv in sorted(events) if p == pad]
    out = []
    for t, v in ch:
        if out and out[-1][0] == t:
            out[-1] = (t, v)
        elif not out or out[-1][1] != v:
            out.append((t, v))
    return out or [(0, 0)]


class ToyChip:
    """A 'chip' for the fp tests: it raises uo_out_0 (a request) at 1000 ns, waits until the external level on
    uio_in_0 is 1 (an acknowledge; seen 40 ns later, like a 2-cycle synchronizer at 20 ns), drops the request 20 ns
    after that, raises the next one 100 ns later, for `n` requests. The closed loop with AckPeer has the solution:
    request k rises at r_k, the peer acks at r_k + 30, the chip sees it at r_k + 70, drops at r_k + 90, and
    r_{k+1} = r_k + 190, so r_k = 1000 + 190 k."""

    def __init__(self, n=3, fail_pass=None):
        self.n, self.calls, self.fail_pass = n, 0, fail_pass

    def __call__(self, script, out_dir, tag):
        self.calls += 1
        if self.fail_pass == self.calls:
            return FakeRun(None, rc=1, stderr="modelrun: run error: fake")
        ack = level_list(script.extra, "uio_in_0")
        req, t = [(0, 0)], 1000
        for _ in range(self.n):
            req.append((t, 1))
            if pm.value_at(ack, t - 40) == 1:          # the ack is already seen when the request rises
                tau = t
            else:
                rises = [a for a, v in ack[1:] if v == 1 and a + 40 >= t]
                if not rises:
                    break
                tau = rises[0] + 40
            req.append((tau + 20, 0))
            t = tau + 20 + 100
        return FakeRun(wave_of({"uo_out_0": req}, 20000))


class AckPeer:
    """Acks every request rise of the previous pass 30 ns later, drops the ack with the request."""

    def stimulus(self, prev):
        if prev is None:
            return [(0, "uio_in_0", 0)]
        ev = [(0, "uio_in_0", 0)]
        for t, v in prev.wave.changes("uo_out_0")[1:]:
            ev.append((t + 30 if v else t, "uio_in_0", v))
        return ev


class FlipPeer:
    """Never settles: acks only on odd passes (a peer that is not a function of the chip outputs)."""

    def __init__(self):
        self.k = 0

    def stimulus(self, prev):
        self.k += 1
        return [(0, "uio_in_0", self.k % 2)]


BASE = pm.Script(["period 20", "run 1000"])


def t_fp_converges():
    chip = ToyChip(n=3)
    r = fp.fixed_point(BASE, AckPeer(), chip, "/nonexistent", "t", K=64)
    if not r.converged:
        fail(r.summary())
    # pass 1 no ack: one request; pass 2: request 1 acked, request 2 raised; pass 3: 2 acked; pass 4: all 3
    # acked; pass 5 equals pass 4
    eq("passes", r.passes, 5)
    eq("final request rises", [t for t, v in r.final.wave.changes("uo_out_0") if v == 1], [1000, 1190, 1380])
    eq("digests per pass", len(r.digests), 5)
    if r.digests[-1] != r.digests[-2] or len(set(r.digests)) != 4:
        fail(f"digests {r.digests}")
    if r.wall_s <= 0:
        fail("no wall clock")


def t_fp_not_converged_is_a_failure():
    r = fp.fixed_point(BASE, FlipPeer(), ToyChip(n=3), "/nonexistent", "t", K=64)
    eq("converged", r.converged, False)
    eq("passes", r.passes, 64)
    if "K = 64" not in r.reason or r.final is not None:
        fail(f"reason {r.reason!r}, final {r.final!r}")


def t_fp_k_too_small():
    r = fp.fixed_point(BASE, AckPeer(), ToyChip(n=3), "/nonexistent", "t", K=4)
    eq("converged within 4 (needs 5)", r.converged, False)
    eq("passes", r.passes, 4)


def t_fp_run_failure():
    r = fp.fixed_point(BASE, AckPeer(), ToyChip(n=3, fail_pass=2), "/nonexistent", "t", K=64)
    eq("converged", r.converged, False)
    eq("passes", r.passes, 2)
    if "model run failed" not in r.reason:
        fail(r.reason)


def t_fp_stimulus_from_previous_pass():
    seen = []

    class Spy(AckPeer):
        def stimulus(self, prev):
            seen.append(None if prev is None else prev.wave.changes("uo_out_0"))
            return super().stimulus(prev)

    chip = ToyChip(n=2)
    r = fp.fixed_point(BASE, Spy(), chip, "/nonexistent", "t")
    eq("the peer is asked once per pass, at least twice", (len(seen), len(seen) >= 2), (r.passes, True))
    eq("first pass sees nothing", seen[0], None)
    for k in range(1, r.passes):
        eq(f"pass {k + 1} reacts to pass {k}", seen[k], r.runs[k - 1].wave.changes("uo_out_0"))


# ---------------------------------------------------------------- I2C slave peer

FM = dict(low=1500, high=1000, hd=300)


def master_trace(t0, bytes_, ack_by_chip, stop=True, tm=FM):
    """Chip pulls (SCL, SDA) of a master: START at t0 (SDA, then SCL 700 ns later); per byte 8 bits MSB first
    (SDA set hd after the SCL fall), then a 9th clock on which the chip pulls SDA iff ack_by_chip[i] (else
    releases it); then STOP. Times on the 20 ns grid."""
    scl, sda = [(0, 0)], [(0, 0)]
    sda.append((t0, 1))
    t = t0 + 700
    scl.append((t, 1))
    for i, b in enumerate(bytes_):
        for k in range(9):
            if k < 8:
                pull = 1 - ((b >> (7 - k)) & 1) if b is not None else 0
            else:
                pull = 1 if ack_by_chip[i] else 0
            sda.append((t + tm["hd"], pull))
            scl.append((t + tm["low"], 0))
            scl.append((t + tm["low"] + tm["high"], 1))
            t += tm["low"] + tm["high"]
    if stop:
        sda.append((t + tm["hd"], 1))
        scl.append((t + tm["low"], 0))
        sda.append((t + tm["low"] + 700, 0))
    return _clean(scl), _clean(sda), t + tm["low"] + 2000


def _clean(ch):
    out = []
    for t, v in sorted(ch, key=lambda x: x[0]):
        if out and out[-1][0] == t:
            out[-1] = (t, v)
        elif not out or out[-1][1] != v:
            out.append((t, v))
    return out


def chip_wave(scl_pull, sda_pull, end, ext=()):
    ch = {"uio_oe_2": scl_pull, "uio_oe_3": sda_pull, "uio_out_2": [(0, 0)], "uio_out_3": [(0, 0)]}
    for pad in ("uio_in_2", "uio_in_3"):
        ch[pad] = level_list(ext, pad) if ext else [(0, 1)]
    return wave_of(ch, end)


def i2c_view(scl_pull, sda_pull, end, ext):
    return views.judge_view(chip_wave(scl_pull, sda_pull, end, ext), "i2c", {"i2c_scl": "uio_2", "i2c_sda": "uio_3"})


def t_i2c_write():
    scl, sda, end = master_trace(1000, [0x2A << 1, 0x55], [False, False])
    peer = peers.I2cSlavePeer(2, 3, "Fm", 0x2A)
    ev = peer.stimulus(FakeRun(chip_wave(scl, sda, end)))
    eq("tokens", peer.tokens, ["S", "AW:2A", "A", "DW:55", "A", "P"])
    eq("received", peer.received, [0x55])
    # SCL falls at 1700 + 2500 j (j = 0 after the START); the fall ending bit 7 of byte m is j = 9m + 8, the fall
    # ending its ACK clock j = 9m + 9; the peer pulls SDA 300 ns after the first and releases 300 ns after the
    # second: byte 0 -> 22000 / 24500, byte 1 -> 44500 / 47000
    eq("peer SDA", level_list(ev, "uio_in_3"), [(0, 1), (22000, 0), (24500, 1), (44500, 0), (47000, 1)])
    eq("peer SCL", level_list(ev, "uio_in_2"), [(0, 1)])
    v = i2c_view(scl, sda, end, ev)
    eq("N9 (c) peer-i2c on the result", n9.peer_i2c_findings(v, "Fm"), [])


def t_i2c_nack_and_address():
    scl, sda, end = master_trace(1000, [0x2A << 1, 0x55], [False, False])
    peer = peers.I2cSlavePeer(2, 3, "Fm", 0x2A, ack=lambda n: n != 1)
    ev = peer.stimulus(FakeRun(chip_wave(scl, sda, end)))
    eq("tokens (data NACKed)", peer.tokens, ["S", "AW:2A", "A", "DW:55", "N", "P"])
    eq("peer SDA (only the address ACK)", level_list(ev, "uio_in_3"), [(0, 1), (22000, 0), (24500, 1)])
    peer = peers.I2cSlavePeer(2, 3, "Fm", 0x51)
    ev = peer.stimulus(FakeRun(chip_wave(scl, sda, end)))
    eq("other address: no drive", level_list(ev, "uio_in_3"), [(0, 1)])
    eq("other address tokens", peer.tokens[:3], ["S", "AW:2A", "N"])


def t_i2c_read():
    # address byte with R/W = 1, chip releases SDA during the data byte (None) and NACKs it (releases on clock 9)
    scl, sda, end = master_trace(1000, [(0x2A << 1) | 1, None], [False, False])
    peer = peers.I2cSlavePeer(2, 3, "Fm", 0x2A, read_data=b"\xa6")     # 1010 0110: not a bit palindrome
    ev = peer.stimulus(FakeRun(chip_wave(scl, sda, end)))
    eq("tokens", peer.tokens, ["S", "AR:2A", "A", "DR:A6", "N", "P"])
    # data bits after the address ACK: the fall ending clock k (k = 9..16) is at 1700 + (k) * 2500; bit k-9 of
    # 0xA5 = 1 0 1 0 0 1 0 1 is set 300 ns after the fall ending the previous clock (the ACK clock for bit 0)
    lv = level_list(ev, "uio_in_3")
    falls = [1700 + 2500 * k for k in range(1, 19)]          # falls ending clocks 0..17 (bits of byte 0, ACK, ...)
    got_at = [pm.value_at(lv, falls[8 + i] + 400) for i in range(8)]
    eq("data bits on SDA, MSB first (sampled 100 ns after each set)", got_at, [1, 0, 1, 0, 0, 1, 1, 0])
    eq("released for the master's ACK bit", pm.value_at(lv, falls[16] + 400), 1)
    v = i2c_view(scl, sda, end, ev)
    eq("N9 (c)", n9.peer_i2c_findings(v, "Fm"), [])


def t_i2c_stretch():
    scl, sda, end = master_trace(1000, [0x2A << 1, 0x55], [False, False])
    peer = peers.I2cSlavePeer(2, 3, "Fm", 0x2A, stretch={9: 3000})
    ev = peer.stimulus(FakeRun(chip_wave(scl, sda, end)))
    # fall 9 ends the ACK bit of the address byte: at 1700 + 9 * 2500 = 24200; SCL held until 27200
    eq("peer SCL", level_list(ev, "uio_in_2"), [(0, 1), (24200, 0), (27200, 1)])
    v = i2c_view(scl, sda, end, ev)
    eq("N9 (c)", n9.peer_i2c_findings(v, "Fm"), [])
    try:
        peers.I2cSlavePeer(2, 3, "Fm", 0x2A, stretch={9: 690})
    except ValueError:
        pass
    else:
        fail("a stretch with 390 ns of setup before the release (Fm needs 400) was accepted")
    peers.I2cSlavePeer(2, 3, "Fm", 0x2A, stretch={9: 700})      # 400 ns: just inside


def t_i2c_first_pass():
    peer = peers.I2cSlavePeer(2, 3, "Sm", 0x2A)
    eq("pass 1: released", sorted(peer.stimulus(None)), [(0, "uio_in_2", 1), (0, "uio_in_3", 1)])


# ---------------------------------------------------------------- SPI MISO peer

def spi_chip(cpol, cpha, nbits, h, clk, t_cs=1000, gap_after=None):
    """Chip SCK and CS_n (push-pull, oe = 1 from 0) for one CS-low interval of nbits bits, half period h
    cycles, first SCK edge h cycles after the CS fall."""
    hp = h * clk
    cs = [(0, 1), (t_cs, 0)]
    sck = [(0, cpol)]
    t = t_cs + hp
    lvl = cpol
    for _ in range(2 * nbits):
        lvl = 1 - lvl
        sck.append((t, lvl))
        t += hp
    cs.append((t, 1))
    return sck, cs, t + 1000


def spi_pad_wave(sck, cs, end, miso_ev=()):
    ch = {"uio_oe_0": [(0, 1)], "uio_out_0": sck, "uio_oe_1": [(0, 1)], "uio_out_1": cs,
          "uio_oe_2": [(0, 1)], "uio_out_2": [(0, 0)], "uio_oe_3": [(0, 0)], "uio_out_3": [(0, 0)],
          "uio_in_3": level_list(miso_ev, "uio_in_3") if miso_ev else [(0, 1)]}
    return wave_of(ch, end)


SPI_PINS = {"spi_sck": "uio_0", "spi_cs_n": "uio_1", "spi_mosi": "uio_2", "spi_miso": "uio_3"}


def t_spi_window(cpha):
    def f():
        sck, cs, end = spi_chip(0, cpha, 8, 4, 20)
        peer = peers.SpiMisoPeer(0, 1, 3, 0, cpha, 8, "msb-first", 4, 20, [0xA5])
        ev = peer.stimulus(FakeRun(spi_pad_wave(sck, cs, end)))
        edges = [t for t, _ in sck[1:]]
        # CPHA 0: bit b launched at the CS fall (b = 0) or trailing edge 2b-1; CPHA 1: leading edge 2b; the bit
        # is on MISO 2 cycles = 40 ns later
        launch = [(1000 if b == 0 else edges[2 * b - 1]) if cpha == 0 else edges[2 * b] for b in range(8)]
        eq("windows", [w[2] for w in peer.windows], [tl + 40 for tl in launch])
        lv = level_list(ev, "uio_in_3")
        bits = [(0xA5 >> (7 - b)) & 1 for b in range(8)]
        eq("bit values in the windows", [pm.value_at(lv, tl + 40) for tl in launch], bits)
        eq("complement right after each launch", [pm.value_at(lv, tl) for tl in launch], [1 - b for b in bits])
        v = views.judge_view(spi_pad_wave(sck, cs, end, ev), "spi", SPI_PINS)
        eq("N9 (c) peer-spi", n9.peer_spi_findings(v, {"half_period_cycles": 4, "cpha": cpha}, 20), [])
    return f


def t_spi_lsb_two_words():
    sck, cs, end = spi_chip(1, 0, 16, 4, 25)
    peer = peers.SpiMisoPeer(0, 1, 3, 1, 0, 8, "lsb-first", 4, 25, [0x01, 0x80])
    ev = peer.stimulus(FakeRun(spi_pad_wave(sck, cs, end)))
    eq("bits (LSB first, two words)", [w[1] for w in peer.windows], [1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1])
    v = views.judge_view(spi_pad_wave(sck, cs, end, ev), "spi", SPI_PINS)
    eq("N9 (c)", n9.peer_spi_findings(v, {"half_period_cycles": 4, "cpha": 0}, 25), [])


# ---------------------------------------------------------------- views

def t_views_lines():
    w = wave_of({"uio_in_2": [(0, 1), (500, 0), (700, 1)], "uio_oe_2": [(0, 0), (100, 1), (300, 0)],
                 "uio_out_2": [(0, 0)], "uio_in_3": [(0, 1), (800, 0), (900, 1)], "uio_oe_3": [(0, 0), (800, 1), (900, 0)],
                 "uio_out_3": [(0, 0), (800, 1), (900, 0)], "uo_out_4": [(0, 1), (200, 0)],
                 "ui_in_3": [(0, 1), (50, 0), (90, 1)]}, 1000)
    v = views.judge_view(w, "i2c", {"i2c_scl": "uio_2", "i2c_sda": "uio_3"})
    eq("od line = pull or test-bench level", v.changes("i2c_scl"), [(0, 1), (100, 0), (300, 1), (500, 0), (700, 1)])
    # the chip drives 1 (oe = out = 1) on the open-drain SDA pad while the outside pulls low: the wired-AND
    # line is the outside's 0 (isa 9.7; a push-pull reading would give 1)
    eq("od line with the chip driving 1 against an external low", v.changes("i2c_sda"), [(0, 1), (800, 0), (900, 1)])
    eq("names", sorted(v.names()), sorted(["i2c_scl", "i2c_scl__oe", "i2c_scl__out", "i2c_sda", "i2c_sda__oe",
                                           "i2c_sda__out"]))
    u = views.judge_view(w, "uart", {"uart_tx": "uo_4", "uart_rx": "ui_3"})
    eq("uart_tx on uo", (u.changes("uart_tx"), u.changes("uart_tx__oe")), ([(0, 1), (200, 0)], [(0, 1)]))
    eq("uart_rx = ui_in, no pair", (u.changes("uart_rx"), "uart_rx__oe" in u.names()), ([(0, 1), (50, 0), (90, 1)], False))
    eq("N9 (d) outer side", n9.outer_side_findings(w, v, {"i2c_scl": "uio_2", "i2c_sda": "uio_3"}), [])
    bad = vcd1.Wave(dict(v._ch, i2c_scl=[(0, 1), (100, 0), (340, 1)]), 1000)
    if not n9.outer_side_findings(w, bad, {"i2c_scl": "uio_2", "i2c_sda": "uio_3"}):
        fail("N9 (d) did not see a line that follows V (2 cycles late) instead of the test bench")
    try:
        views.judge_view(w, "spi", {"spi_sck": "uio_0"})
    except ValueError:
        pass
    else:
        fail("incomplete pins accepted")
    text = views.view_text(v)
    eq("round trip through vcd1", vcd1.parse_text(text).changes("i2c_scl"), v.changes("i2c_scl"))


E1 = {"view": "judge", "clk_ns": 20, "protocol": "uart", "open_drain": [], "events": [], "rst_n_low": [],
      "uart": {"baud": 3000000, "data_bits": 8, "parity": "none", "stop_bits": 1, "declared_tolerance_pct": 2.0,
               "direction": "tx", "x_tx_pct": 0.0234375, "decode_bit_ns": {"plus": 326, "minus": 341},
               "claimed_class": "sustained", "fifo_depth": 8,
               "segments": [{"line": "uart_tx", "kind": "continuous", "start_ns": 6000, "end_ns": 400000, "sign": "0",
                             "bit_ns": 333.333}]}, "rx_words": []}
E2 = {"view": "judge", "clk_ns": 25, "protocol": "uart", "open_drain": [], "events": [], "rst_n_low": [],
      "uart": {"baud": 115200, "data_bits": 7, "parity": "odd", "stop_bits": 1, "declared_tolerance_pct": 2.0,
               "direction": "rx", "overrun": 0,
               "segments": [{"line": "uart_rx", "kind": "stimulus", "start_ns": 5000, "end_ns": 200000, "sign": "+",
                             "bit_ns": 8510}],
               "frames": [{"start_ns": 5000, "data": "0x55", "parity_bit": 1, "stop_bit": 1},
                          {"start_ns": 90100, "data": "0x00", "parity_bit": 0, "stop_bit": 0}]},
      "rx_words": ["0x01AA", "0xC001"]}
E3 = {"view": "judge", "clk_ns": 20, "protocol": "spi", "open_drain": [], "events": [], "rst_n_low": [],
      "spi": {"cpol": 1, "cpha": 0, "bit_order": "msb-first", "word_bits": 16, "half_period_cycles": 4}, "rx_words": []}
E4 = {"view": "judge", "clk_ns": 20, "protocol": "i2c", "open_drain": ["i2c_scl", "i2c_sda"], "events": [], "rst_n_low": [],
      "i2c": {"mode": "Fm", "role": "master", "configured_tlow_ns": 1500, "speed_hz": 400000,
              "timeout": {"tr": 46875, "k_t": 5, "c_f": 4, "expect": "complete"},
              "expected_sequence": ["S", "AW:2A", "A", "DW:55", "A", "P"]}, "rx_words": ["0x0A8", "0x0AA"]}


def t_cfg_examples():
    for name, e in (("E1", E1), ("E2", E2), ("E3", E3), ("E4", E4)):
        views.check_cfg(json.loads(json.dumps(e)))
    c = views.cfg(20, "i2c", open_drain=["i2c_scl", "i2c_sda"], i2c=E4["i2c"], rx_words=[0xA8, 0xAA],
                  expected_payload_file="w11.expected.txt", payload_classes=["data-write"])
    eq("rx_words as hex strings", c["rx_words"], ["0x00A8", "0x00AA"])
    views.check_cfg(json.loads(views.dump(c)))


def t_cfg_refusals():
    def bad(mut, what):
        e = json.loads(json.dumps(E1))
        mut(e)
        try:
            views.check_cfg(e)
        except views.ContractError:
            return
        fail(f"accepted: {what}")
    bad(lambda e: e.update(extra=1), "an unknown top-level key")
    bad(lambda e: e.pop("events"), "no events")
    bad(lambda e: e["uart"].update(x_tx_pct=0.03), "x_tx_pct not a C7 value")
    bad(lambda e: e["uart"]["segments"][0].update(kind="steady"), "segment kind")
    bad(lambda e: e.update(clk_ns=10), "clk_ns 10")
    bad(lambda e: e.update(protocol="spi"), "protocol spi without spi object")
    bad(lambda e: e.update(expected_payload_file="w.txt"), "C11 file name")
    bad(lambda e: e["uart"].update(data_bits=10), "10 data bits")
    e4 = json.loads(json.dumps(E4))
    e4["i2c"]["expected_sequence"] = ["S", "AW:2a"]
    try:
        views.check_cfg(e4)
    except views.ContractError:
        pass
    else:
        fail("lower-case token accepted")



def t_spi_transfers():
    # Q14 contract C12 (BRIEF-CH2-WP8B-A2.txt): one entry per requested transfer; end_ns = its last SCK edge (2 *
    # word_bits * words edges per transfer, counted in order); start_ns = the CS fall that begins it, or, after a KEEP
    # transfer, the host's request time
    sck = [(0, 0)] + [(1080 + 80 * k, (k + 1) % 2) for k in range(16)] + [(3100 + 80 * k, (k + 1) % 2) for k in range(16)]
    cs = [(0, 1), (1000, 0), (4380, 1)]
    req = [{"keep": 1, "words": 1, "request_ns": 500}, {"keep": 0, "words": 1, "request_ns": 3000}]
    eq("KEEP then release", views.spi_transfers(sck, cs, req, 8),
       [{"start_ns": 1000, "end_ns": 2280, "keep": 1}, {"start_ns": 3000, "end_ns": 4300, "keep": 0}])
    cs2 = [(0, 1), (1000, 0), (2360, 1), (2900, 0), (4380, 1)]
    req2 = [{"keep": 0, "words": 1, "request_ns": 500}, {"keep": 0, "words": 1, "request_ns": 600}]
    eq("no KEEP: the second starts at its own CS fall", views.spi_transfers(sck, cs2, req2, 8),
       [{"start_ns": 1000, "end_ns": 2280, "keep": 0}, {"start_ns": 2900, "end_ns": 4300, "keep": 0}])
    eq("16-bit words: one transfer of one word", views.spi_transfers(sck, cs, [{"keep": 0, "words": 1, "request_ns": 0}], 16),
       [{"start_ns": 1000, "end_ns": 4300, "keep": 0}])
    eq("CS low from time 0", views.spi_transfers(sck, [(0, 0), (4380, 1)], [{"keep": 0, "words": 2, "request_ns": 0}], 8),
       [{"start_ns": 0, "end_ns": 4300, "keep": 0}])
    try:
        views.spi_transfers(sck, cs, req + [{"keep": 0, "words": 1, "request_ns": 5000}], 8)
    except ValueError:
        pass
    else:
        fail("a transfer without SCK edges was given a C12 entry")


def t_cfg_c12():
    e = json.loads(json.dumps(E3))
    e["spi"]["transfers"] = [{"start_ns": 1000, "end_ns": 2280, "keep": 1}, {"start_ns": 3000, "end_ns": 4300, "keep": 0}]
    views.check_cfg(e)
    for mut, what in ((lambda t: t[0].update(keep=2), "keep 2"), (lambda t: t[0].pop("end_ns"), "end_ns missing"),
                      (lambda t: t[1].update(start_ns=3000.5), "start_ns not whole ns"),
                      (lambda t: t[0].update(extra=1), "an unknown transfer key")):
        f = json.loads(json.dumps(e))
        mut(f["spi"]["transfers"])
        try:
            views.check_cfg(f)
        except views.ContractError:
            continue
        fail(f"accepted: {what}")


def t_events():
    text = "\n".join([
        "period 20",
        "op 260 wcfg 3 0x03 0x0D21    # uio0 <- core0 vp0, uio1 <- core0 vp1, uio2 <- ATTN (13)",
        "op 261 wcfg 0 0x12 0x0003    # VPIN_OD core0",
        "op 262 mode_drive 0",
        "op 263 reset 1",
        "op 264 clear_latch",
        "op 265 wcfg 3 0x05 1         # LISTEN_EN = 1",
        "op 266 raw 1 0x300 0x0003    # WCFG chip 0x00: uo_out0 <- code 3",
        "op 267 raw 2 0x301 0         # CTRL chip sub 1: clear latch",
        "op 270 wcfg 3 0x04 0x0001    # rejected below",
        "pad 0 ui_in_4 0",
        "pad 5410 ui_in_4 1",
        "pad 5800 ui_in_4 1",
        "run 400"])
    ev = views.events(text, 20, notes=["cycle 270: OP wcfg 3 0x04 0x0001 rejected by the boundary (OP_REJ, isa A.8)"])
    eq("events", [(e["cycle"], e["op"]) for e in ev],
       [(260, "XBAR"), (261, "VPIN_OD"), (262, "MODE"), (263, "CORE_RESET"), (264, "CLEAR_LATCH"), (265, "LISTEN_CTL"),
        (266, "XBAR"), (267, "CLEAR_LATCH"), (270, "LISTEN_PORT")])
    eq("XBAR pads", ev[0]["pads"], ["uio_0", "uio_1", "uio_2", "uio_3"])
    eq("VPIN_OD pads = core0's", ev[1]["pads"], ["uio_0", "uio_1"])
    eq("CORE_RESET core1: none selected", ev[3]["pads"], [])
    eq("CLEAR_LATCH: the ATTN pad", ev[4]["pads"], ["uio_2"])
    eq("raw WCFG", ev[6]["pads"], ["uo_out_0", "uo_out_1", "uo_out_2"])
    eq("CLEAR_LATCH after uo_out0 took core0 vp2: still only ATTN pads", ev[7]["pads"], ["uio_2"])
    eq("LISTEN_PORT: the cycle of the change, only real changes", ev[8]["cycle"], 270)
    views.check_cfg(views.cfg(20, "none", view="pad", events=ev))


# ---------------------------------------------------------------- hostops

def t_frame_slots():
    s = hostops.frame_slots(1000, 8)
    eq("snapshot (byte 0 last bit r_7 + 2)", s["snapshot"], 1000 + 8 + 7 * 8 + 2)
    eq("push 0 (bit 31)", s["push"][0], 1000 + 8 + 31 * 8 + 2)
    eq("pop 0 (bit 15 + 2 + 4)", s["pop"][0], 1000 + 8 + 15 * 8 + 6)
    eq("pop j+1 = push j + 4", [s["pop"][j + 1] - s["push"][j] for j in range(7)], [4] * 7)
    eq("period n = 8 (isa 10.7.3: 1,164)", s["period"], 1164)
    eq("period n = 1: 8*8*(2+2)+12", hostops.frame_slots(0, 1)["period"], 268)
    eq("last SCK edge = t_CSS + (8k - 1) D", s["last_sck"], 1000 + 8 + (8 * 18 - 1) * 8)


class FifoSim:
    """count_at for schedule(): the core pushes RX words at the given cycles; host pops come from the ops."""

    def __init__(self, rx_push, tx_pull=()):
        self.rx_push, self.tx_pull, self.calls = list(rx_push), list(tx_pull), []

    def __call__(self, cycle, core, fifo, ops):
        self.calls.append((cycle, fifo, len(ops)))
        if fifo == "RXF":
            pushed = sum(1 for c in self.rx_push if c < cycle)
            popped = sum(1 for o in ops if o[1] == "pop" and o[0] < cycle)
            return pushed - popped
        pushed = sum(1 for o in ops if o[1] == "push" and o[0] < cycle)
        pulled = sum(1 for c in self.tx_pull if c < cycle)
        return pushed - pulled


def t_schedule_rx():
    sim = FifoSim(rx_push=[300 + 200 * k for k in range(12)])
    frames = [{"t0": 1000 + 1164 * f, "n": 8, "tt": None, "rr": 1} for f in range(3)]
    ops, log = hostops.schedule(frames, sim)
    eq("frames logged", len(log), 3)
    # frame 0 snapshot 1066: pushes before it at 300..900 -> 4 words; frame 1 snapshot 2230: 10 pushed, 4 popped
    # -> 6; frame 2 snapshot 3394: 12 pushed, 10 popped -> 2
    eq("eff_rx", [f["eff_rx"] for f in log], [4, 6, 2])
    eq("pops", sum(1 for o in ops if o[1] == "pop"), 12)
    snaps = [f["snapshot"] for f in log]
    eq("counts asked at the snapshots, with the OPs of earlier frames only", [(c, n) for c, _, n in sim.calls],
       [(snaps[0], 0), (snaps[1], 4), (snaps[2], 10)])
    cyc = sorted(o[0] for o in ops)
    if any(b - a < 4 for a, b in zip(cyc, cyc[1:])):
        fail("host actions closer than 4 cycles (A.3.3)")


def t_schedule_tx():
    sim = FifoSim(rx_push=[], tx_pull=[1500, 1600, 1700])
    frames = [{"t0": 1000, "n": 8, "tt": 0, "rr": None, "words": list(range(0x100, 0x10A))},
              {"t0": 2164, "n": 8, "tt": 0, "rr": None, "words": list(range(0x108, 0x10A))}]
    ops, log = hostops.schedule(frames, sim)
    eq("frames logged", len(log), 2)
    eq("frame 0: 8 of 10 words (n = 8, tx_free 8)", log[0]["eff_tx"], 8)
    # frame 1 snapshot 2230: 8 pushed, 3 pulled -> 5 in the FIFO, tx_free 3; 2 words left
    eq("frame 1", (log[1]["tx_free"], log[1]["eff_tx"]), (3, 2))
    eq("pushed words", [o[3] for o in ops if o[1] == "push"], list(range(0x100, 0x108)) + [0x108, 0x109])
    try:
        hostops.schedule([{"t0": 1000, "n": 8, "tt": 0, "words": []}, {"t0": 2000, "n": 8, "tt": 0, "words": []}], sim)
    except ValueError:
        pass
    else:
        fail("overlapping frames accepted")
    eq("op lines", hostops.op_lines([(10, "push", 0, 0xAB), (14, "pop", 1)]), ["op 10 push 0 0x00AB", "op 14 pop 1"])


def t_truncate():
    s = pm.Script(["period 20", "op 300 start 0", "op 900 pop 0", "pad 5000 uio_in_0 1", "pad 15000 uio_in_0 0",
                   "run 2000"])
    s.extra = [(100, "ui_in_3", 1), (12000, "ui_in_3", 0)]
    s2 = pm.Script(hostops._with_run(s.lines, 600), None)
    s2.extra = list(s.extra)
    t = hostops._truncate(s2, 600)
    eq("truncated text", t.text().splitlines(),
       ["period 20", "op 300 start 0", "pad 5000 uio_in_0 1", "run 600", "# --- stimulus added by test/proto_model",
        "pad 100 ui_in_3 1"])


# ---------------------------------------------------------------- uartstim

def t_uart_cells():
    eq("8N1 0x55", uartstim.frame_cells(0x55, 8, "none", 1), [0, 1, 0, 1, 0, 1, 0, 1, 0, 1])
    eq("7O1 0x55: four 1s -> parity 1", uartstim.frame_cells(0x55, 7, "odd", 1), [0, 1, 0, 1, 0, 1, 0, 1, 1, 1])
    eq("8E2 0x01: one 1 -> parity 1", uartstim.frame_cells(0x01, 8, "even", 2)[-3:], [1, 1, 1])
    eq("odd parity of 0", uartstim.parity_of(0, 8, "odd"), 1)


def t_uart_stream_and_c7():
    T = 1000
    fr = [(0x55, 8, "even", 1, "good", 0), (0x0F, 8, "even", 1, "parity_error", 0), (0x0F, 8, "even", 1, "frame_error", 2000),
          (0x00, 8, "even", 1, "break", 3000), (0x33, 8, "even", 1, "short_low", 3000), (0xA3, 8, "even", 1, "good", 0)]
    ch, starts = uartstim.stream(fr, T, t0=5000)
    eq("starts (11-cell frames back to back, gaps after the error frames, the break 1 cell longer)", starts,
       [5000, 16000, 27000, 40000, 55000, 69000])
    c7 = uartstim.c7_frames(ch, 8, "even", T)
    eq("frame starts found", [f["start_ns"] for f in c7], starts)
    eq("C7 data", [f["data"] for f in c7], ["0x55", "0x0F", "0x0F", "0x00", "0x00", "0xA3"])
    eq("C7 parity bits (0x0F even: 0; inverted: 1)", [f["parity_bit"] for f in c7], [0, 1, 0, 0, 0, 0])
    eq("C7 stop bits", [f["stop_bit"] for f in c7], [1, 1, 0, 0, 0, 1])
    # the break is low for the whole frame plus one bit: 40000 .. 52000
    eq("break low until the frame plus the margin", (pm.value_at(ch, 51999), pm.value_at(ch, 52000)), (0, 1))
    # the short low ends 0.75 T into the stop cell: 55000 + 10750
    eq("short low rise", pm.value_at(ch, 55000 + 10749), 0)
    eq("short low high again", pm.value_at(ch, 55000 + 10750), 1)
    ev = uartstim.pad_events(ch, "ui_in_3", offset_ns=100)
    eq("pad events", (ev[0], ev[1]), ((0, "ui_in_3", 1), (5100, "ui_in_3", 0)))
    # B7: a seventh tuple element sets the break margin in bits (W-06 uses 4; default 1 as above)
    ch4, st4 = uartstim.stream([(0x00, 8, "even", 1, "break", 3000, 4), (0x55, 8, "even", 1, "good", 0)], T, t0=5000)
    eq("break with a 4-bit margin: low for 11 + 4 cells, then idle 3000 ns", st4, [5000, 23000])
    eq("break with a 4-bit margin: low until 20000", (pm.value_at(ch4, 19999), pm.value_at(ch4, 20000)), (0, 1))
    for bad in (lambda: uartstim.author_frame(0, 8, "none", 1, T, "frame_error"),
                lambda: uartstim.author_frame(1, 8, "none", 1, T, "parity_error"),
                lambda: uartstim.author_frame(1, 8, "none", 1, 333.3)):
        try:
            bad()
        except ValueError:
            continue
        fail("an impossible author frame was accepted")


def t_cocotb_baud_values():
    for T in (326, 333, 341, 353, 389, 403, 980, 1000, 1021, 8510, 8858, 102124, 106293):
        eq(f"int(1e9/baud) for {T}", int(1e9 / uartstim.cocotb_baud(T)), T)
    eq("8E1: parity as data bit 8", uartstim.cocotb_values([0x01, 0x03], 8, "even"), ([0x101, 0x003], 9))
    # 0x1FF has nine 1s: odd already, so the odd parity bit is 0; 0x0FF (eight 1s) gets 1
    eq("9 bits, odd parity -> 10 bits", uartstim.cocotb_values([0x1FF, 0x0FF], 9, "odd"), ([0x1FF, 0x2FF], 10))



def t_uart_glitch():
    # Q14 W-06b: an author-written glitch, a low pulse of round(0.3 T) ns on the idle line (uartstim.GLITCH_FRAC,
    # half up in whole ns); its "frame length" is the pulse, the gap after it is the idle before the next frame
    T = 1000
    eq("glitch cells: low 0.3 T, length 0.3 T", uartstim.author_frame(0, 8, "none", 1, T, "glitch"), ([(0, 300)], 300))
    eq("glitch width at 341 ns: 102.3 -> 102", uartstim.author_frame(0, 8, "none", 1, 341, "glitch"), ([(0, 102)], 102))
    eq("glitch width at 105 ns: 31.5 -> 32 (half up)", uartstim.author_frame(0, 8, "none", 1, 105, "glitch")[1], 32)
    ch, starts = uartstim.stream([(0, 8, "none", 1, "glitch", 12000), (0x55, 8, "none", 1, "good", 0)], T, t0=5000)
    eq("glitch then good frame 12 T after the glitch's rise", (starts, ch[:4]),
       ([5000, 17300], [(0, 1), (5000, 0), (5300, 1), (17300, 0)]))


def t_c7_false_start():
    # a receiver that checks the start bit at its centre (isa 10.6.6 `JMP P1, start`: "false start") re-arms after a
    # glitch, so the C7 frames list (the frames as a receiver finds them) holds only the good frame after it
    T = 1000
    good, _ = uartstim.stream([(0x55, 8, "none", 1, "good", 0)], T, t0=17300)
    ch = uartstim.merge([(5000, 0), (5300, 1)], good[1:])
    eq("C7: a 0.3 T low is no frame", [(f["start_ns"], f["data"], f["stop_bit"]) for f in uartstim.c7_frames(ch, 8, "none", T)],
       [(17300, "0x55", 1)])
    # a false start does not hold the receiver for a frame time: a good frame 2 T after the glitch is found
    good2, _ = uartstim.stream([(0xA3, 8, "none", 1, "good", 0)], T, t0=7300)
    ch2 = uartstim.merge([(5000, 0), (5300, 1)], good2[1:])
    eq("C7 after a short idle", [(f["start_ns"], f["data"]) for f in uartstim.c7_frames(ch2, 8, "none", T)],
       [(7300, "0xA3")])
    # the start bit's centre decides: a 0.6 T low is a start bit as a receiver finds it (data all 1s, stop 1)
    ch3 = uartstim.merge([(5000, 0), (5600, 1)], good[1:])
    eq("C7 with a 0.6 T low", [(f["start_ns"], f["data"]) for f in uartstim.c7_frames(ch3, 8, "none", T)],
       [(5000, "0xFF"), (17300, "0x55")])

# ---------------------------------------------------------------- n9 (a), (c) negative controls

def t_n9_stim():
    fr = [{"start_ns": 1000, "data": "0x55", "kind": "good"}, {"start_ns": 12000, "data": "0x0F", "kind": "parity_error"},
          {"start_ns": 23000, "data": "0x0F", "kind": "frame_error"}, {"start_ns": 36000, "data": "0x00", "kind": "break"},
          {"start_ns": 51000, "data": "0x00", "kind": "short_low"}]
    good = [(2000, 10000, "rx-data", "55"), (13000, 21000, "rx-data", "0F"), (21000, 22000, "rx-parity-err", "Parity error"),
            (24000, 32000, "rx-data", "0F"), (33000, 34000, "rx-warnings", "Frame error"), (37000, 45000, "rx-data", "00"),
            (46000, 47000, "rx-warnings", "Frame error"), (36000, 48000, "rx-break", "Break condition"),
            (52000, 60000, "rx-data", "00"), (61000, 62000, "rx-warnings", "Frame error")]
    eq("all as sent", n9.stim_uart_findings(good, fr, 8, "even", 1000), [])
    for drop, what in ((0, "good data missing"), (2, "parity error missing"), (4, "frame error missing"),
                       (7, "break missing")):
        rows = [r for i, r in enumerate(good) if i != drop]
        if not n9.stim_uart_findings(rows, fr, 8, "even", 1000):
            fail(f"not seen: {what}")
    rows = good + [(51000, 62000, "rx-break", "Break condition")]
    if not n9.stim_uart_findings(rows, fr, 8, "even", 1000):
        fail("a short low decoded as a break was not seen")
    rows = [(2000, 10000, "rx-data", "54")] + good[1:]
    if not n9.stim_uart_findings(rows, fr, 8, "even", 1000):
        fail("wrong data not seen")



def t_n9_glitch_rows():
    # Q14 W-06b: sigrok's annotations of an author-written glitch are recorded, not judged: a row belongs to a glitch
    # when it starts at or after the glitch and before the next C7 frame's start
    rows = [(4000, 4500, "rx-data", "AA"), (5100, 5200, "rx-warnings", "Frame error"), (6000, 14000, "rx-data", "FF"),
            (17300, 17300, "rx-start", "S"), (18300, 26300, "rx-data", "55")]
    kept, gl = n9.split_glitch_rows(rows, [5000], [1000, 17300])
    eq("kept rows", kept, [rows[0], rows[3], rows[4]])
    eq("glitch rows", gl, [rows[1], rows[2]])
    kept, gl = n9.split_glitch_rows(rows, [5000], [1000])
    eq("no frame after the glitch: every later row is the glitch's", (kept, gl), ([rows[0]], rows[1:]))
    eq("no glitch", n9.split_glitch_rows(rows, [], [1000, 17300]), (rows, []))


def t_n9_peer_i2c_negative():
    scl, sda, end = master_trace(1000, [0x2A << 1, 0x55], [False, False])
    peer = peers.I2cSlavePeer(2, 3, "Fm", 0x2A)
    ev = peer.stimulus(FakeRun(chip_wave(scl, sda, end)))
    base = [e for e in ev if e[1] == "uio_in_2"]
    sda_ev = level_list(ev, "uio_in_3")

    def view_with(sda_levels):
        evs = base + [(t, "uio_in_3", v) for t, v in sda_levels]
        return i2c_view(scl, sda, end, evs)

    # byte 0's ACK clock: SCL rises at 1700 + 8 * 2500 + 1500 = 23200 and falls at 24200 (tSU;DAT Fm = 100 ns)
    inside = [(0, 1), (23100, 0), (24500, 1)] + sda_ev[3:]
    eq("a peer change exactly tSU;DAT before the rise is green", n9.peer_i2c_findings(view_with(inside), "Fm"), [])
    outside = [(0, 1), (23101, 0), (24500, 1)] + sda_ev[3:]
    if not any("tSU;DAT" in f for f in n9.peer_i2c_findings(view_with(outside), "Fm")):
        fail("99 ns of setup was not seen")
    high = [(0, 1), (22000, 0), (24000, 1)] + sda_ev[3:]           # release while SCL is high (23200-24200)
    if not any("SCL is high" in f for f in n9.peer_i2c_findings(view_with(high), "Fm")):
        fail("a peer change while SCL is high was not seen")


def t_n9_peer_spi_negative():
    sck, cs, end = spi_chip(0, 0, 8, 4, 20)
    peer = peers.SpiMisoPeer(0, 1, 3, 0, 0, 8, "msb-first", 4, 20, [0xA5])
    ev = peer.stimulus(FakeRun(spi_pad_wave(sck, cs, end)))
    lv = level_list(ev, "uio_in_3")
    eq("windows of the peer", len(peer.windows), 8)
    w0 = peer.windows[1][2]                       # bit 1 window start (launch + 40)
    late = [(t + 1 if t == w0 else t, v) for t, v in lv]
    v = views.judge_view(spi_pad_wave(sck, cs, end, [(t, "uio_in_3", x) for t, x in late]), "spi", SPI_PINS)
    if not n9.peer_spi_findings(v, {"half_period_cycles": 4, "cpha": 0}, 20):
        fail("MISO 1 ns late (41 ns after the launch, window 40) not seen")
    glitch = sorted(lv + [(w0 + 5, 1 - pm.value_at(lv, w0)), (w0 + 10, pm.value_at(lv, w0))])
    v = views.judge_view(spi_pad_wave(sck, cs, end, [(t, "uio_in_3", x) for t, x in glitch]), "spi", SPI_PINS)
    if not n9.peer_spi_findings(v, {"half_period_cycles": 4, "cpha": 0}, 20):
        fail("a MISO glitch inside the window not seen")


def main():
    test("fp.converges_to_the_closed_loop_solution (5 passes, requests at 1000/1190/1380)", t_fp_converges)
    test("fp.no_convergence_within_K_is_a_failure", t_fp_not_converged_is_a_failure)
    test("fp.K_smaller_than_needed_fails", t_fp_k_too_small)
    test("fp.model_run_failure_stops_the_replay", t_fp_run_failure)
    test("fp.pass_k_stimulus_comes_from_pass_k-1", t_fp_stimulus_from_previous_pass)
    test("peer_i2c.write_acks_address_and_data", t_i2c_write)
    test("peer_i2c.nack_policy_and_other_address", t_i2c_nack_and_address)
    test("peer_i2c.read_puts_data_bits_after_scl_falls", t_i2c_read)
    test("peer_i2c.stretch_and_its_setup_bound", t_i2c_stretch)
    test("peer_i2c.first_pass_released", t_i2c_first_pass)
    test("peer_spi.window_cpha0", t_spi_window(0))
    test("peer_spi.window_cpha1", t_spi_window(1))
    test("peer_spi.lsb_first_two_words_cpol1_clk25", t_spi_lsb_two_words)
    test("views.judge_view_lines_pairs_and_outer_side", t_views_lines)
    test("views.cfg_brief_examples_E1_E4_pass_the_contract", t_cfg_examples)
    test("views.cfg_contract_refusals", t_cfg_refusals)
    test("views.events_from_script_ops", t_events)
    test("views.spi_transfers_C12", t_spi_transfers)
    test("views.cfg_C12_shape", t_cfg_c12)
    test("hostops.frame_slots_A68_10_7_1", t_frame_slots)
    test("hostops.schedule_rx_snapshot_rule", t_schedule_rx)
    test("hostops.schedule_tx_free_and_word_order", t_schedule_tx)
    test("hostops.truncate_for_count_runs", t_truncate)
    test("uartstim.frame_cells_and_parity", t_uart_cells)
    test("uartstim.author_stream_and_c7_frames", t_uart_stream_and_c7)
    test("uartstim.cocotb_baud_and_parity_as_data_bit", t_cocotb_baud_values)
    test("uartstim.glitch", t_uart_glitch)
    test("uartstim.c7_false_start", t_c7_false_start)
    test("n9.a_stimulus_decoded_as_sent", t_n9_stim)
    test("n9.a_glitch_rows_recorded", t_n9_glitch_rows)
    test("n9.c_peer_i2c_negative_controls", t_n9_peer_i2c_negative)
    test("n9.c_peer_spi_negative_controls", t_n9_peer_spi_negative)
    nf = 0
    for name, r in RESULTS:
        print(f"PASS {name}" if r is None else f"FAIL {name}: {r}")
        nf += r is not None
    print(f"SUMMARY: {len(RESULTS)} tests, {len(RESULTS) - nf} passed, {nf} failed")
    sys.exit(1 if nf else 0)


if __name__ == "__main__":
    main()

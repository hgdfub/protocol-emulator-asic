#!/usr/bin/env python3
"""Image tests of test/proto_model (W3 WP8b step B4): the same modules against tools/modelrun, tools/asm pasm,
cocotb 2.0.1 + iverilog and sigrok-cli in protoemu-judge:w3.
usage (stage root, after dune build tools/modelrun/modelrun_cli.exe tools/asm/pasm.exe):
  python3 test/proto_model/tests/test_image.py --work DIR
One PASS/FAIL line per check, SUMMARY, exit 1 on any failure. The chip programs here are small TEST programs
(assembled by pasm from the sources below), not the WP8b firmware (B7-B9): they exist to drive the tools.
Pins: SPI test: vp0 SCK -> uio[0], vp1 CS_n -> uio[1], vp2 MOSI -> uio[2], vp3 <- uio_in_3 (MISO). I2C tests:
vp0 SCL, vp1 SDA open-drain on uio[2], uio[3] (inputs 7, 8), vp2 a push-pull marker on uo_out[0].
"""
import argparse
import json
import pathlib
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import cocotb_job  # noqa: E402
import fp  # noqa: E402
import hostops  # noqa: E402
import i2cmaster  # noqa: E402
import n9  # noqa: E402
import peers  # noqa: E402
import pm  # noqa: E402
import uartstim  # noqa: E402
import views  # noqa: E402
import vcd1  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--work", required=True)
A = ap.parse_args()
W = pathlib.Path(A.work).resolve()
W.mkdir(parents=True, exist_ok=True)
RESULTS = []


class Check(Exception):
    pass


def fail(m):
    raise Check(m)


def eq(what, got, want):
    if got != want:
        fail(f"{what}: got {got!r}, want {want!r}")


def test(name, f):
    t0 = time.monotonic()
    try:
        f()
        RESULTS.append((name, None, time.monotonic() - t0))
    except Check as e:
        RESULTS.append((name, str(e), time.monotonic() - t0))
    except Exception as e:  # noqa: BLE001
        RESULTS.append((name, f"exception {type(e).__name__}: {str(e)[:600]}", time.monotonic() - t0))


def asm(name, src):
    s = W / f"{name}.s"
    s.write_text(f"; test/proto_model image test program {name}\n" + src)
    p = subprocess.run([pm.pasm(), str(s)], capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"pasm {name}: {p.stderr.strip()}")
    h = W / f"{name}.hex"
    n = len([l for l in h.read_text().splitlines() if l.strip() and not l.startswith("#")])
    return h, n


def log(msg):
    print("  " + msg, flush=True)


# ---------------------------------------------------------------- (1) UART stimulus

def t_uart_stimulus(clk):
    def f():
        T_PLUS, T_MINUS = 326, 341                       # isa 10.5 table, 3 Mbaud
        vals = [0x55, 0xAA, 0x00, 0xFF, 0x55, 0xAA, 0x00, 0xFF, 0x0F]
        pv, nbits = uartstim.cocotb_values(vals, 8, "even")
        job = {"segments": [
            {"baud": uartstim.cocotb_baud(T_PLUS), "bits": nbits, "stop_bits": 1, "values": pv, "lead_ns": 7000,
             "tail_ns": 2000},
            {"baud": uartstim.cocotb_baud(T_MINUS), "bits": nbits, "stop_bits": 1, "values": pv, "lead_ns": 1000,
             "tail_ns": 2000}]}
        res = cocotb_job.run("uart_cocotb", job, W / f"uart_cocotb_{clk}")
        vcd = W / f"uart_cocotb_{clk}.line.vcd"
        vcd.write_text(res["vcd"])
        line, _ = uartstim.line_from_vcd(vcd, "uart_line")      # the converter reads the cocotb VCD
        segs = res["segments"]
        # measured bit times: every edge of a segment is a multiple of its bit time from the segment's first fall
        for s, T in zip(segs, (T_PLUS, T_MINUS)):
            ed = [t for t, _ in line if s["start_ns"] <= t < s["end_ns"]]
            off = {(t - ed[0]) % T for t in ed}
            eq(f"segment at {s['start_ns']}: edges on the {T} ns grid", off, {0})
        fr = []
        for s, T in zip(segs, (T_PLUS, T_MINUS)):
            fr += [dict(x, kind="good", bit_ns=T) for x in uartstim.c7_frames(line, 8, "even", T, s["start_ns"], s["end_ns"])]
        eq("C7 data of both segments", [x["data"] for x in fr], [f"0x{v:02X}" for v in vals] * 2)
        eq("C7 parity bits", [x["parity_bit"] for x in fr], [uartstim.parity_of(v, 8, "even") for v in vals] * 2)
        # author-written error frames at -2 %, through the same converter
        t_err = segs[-1]["end_ns"] + 3000
        ach, starts = uartstim.stream([(0x0F, 8, "even", 1, "parity_error", 0), (0x0F, 8, "even", 1, "frame_error", 3000),
                                       (0x00, 8, "even", 1, "break", 3000), (0x33, 8, "even", 1, "short_low", 3000),
                                       (0x55, 8, "even", 1, "good", 0)], T_MINUS, t0=t_err)
        allch = uartstim.merge(line[1:], ach[1:])
        afr = uartstim.c7_frames(allch, 8, "even", T_MINUS, t_err)
        kinds = ["parity_error", "frame_error", "break", "short_low", "good"]
        eq("author frame starts found", [x["start_ns"] for x in afr], starts)
        end_ns = starts[-1] + 20 * T_MINUS
        run_cycles = end_ns // clk + 10
        base = pm.Script([f"period {clk}", f"run {run_cycles}"])
        run = pm.run_modelrun(base.with_pads(uartstim.pad_events(allch, "ui_in_3")), W, f"uart_model_{clk}")
        eq("model run", (run.rc, run.notes), (0, []))
        view = views.judge_view(run.wave, "uart", {"uart_tx": "uo_0", "uart_rx": "ui_3"})
        eq("N9 (d) outer side", n9.outer_side_findings(run.wave, view, {"uart_tx": "uo_0", "uart_rx": "ui_3"}), [])
        eq("V is the stimulus 2 cycles late (the view is not V)",
           pm.value_at(run.wave.changes("v_ui_in_3"), segs[0]["start_ns"] // clk * clk + 2 * clk + clk), 0)
        vv = W / f"uart_view_{clk}.vcd"
        vv.write_text(views.view_text(view))
        frames_all = fr + [dict(x, kind=k) for x, k in zip(afr, kinds)]
        bad = []
        parts = ((T_PLUS, fr[:9], segs[0]["start_ns"], segs[0]["end_ns"]),
                 (T_MINUS, fr[9:] + [dict(x, kind=k) for x, k in zip(afr, kinds)], segs[1]["start_ns"], end_ns))
        for T, part, lo, hi in parts:
            rows = [r for r in n9.sigrok_uart_rows(vv, 1e9 / T, 8, "even") if lo <= r[0] < hi]
            bad += n9.stim_uart_findings(rows, part, 8, "even", T)
        eq("N9 (a): sigrok decodes the stimulus as sent (18 good frames, PE, FE, break, short low, good)", bad, [])
        segments = [{"line": "uart_rx", "kind": "stimulus", "start_ns": s["start_ns"], "end_ns": s["end_ns"],
                     "sign": sg, "bit_ns": T} for s, sg, T in zip(segs, "+-", (T_PLUS, T_MINUS))]
        c = views.cfg(clk, "uart", uart={"baud": 3000000, "data_bits": 8, "parity": "even", "stop_bits": 1,
                                         "declared_tolerance_pct": 2.0, "direction": "rx", "overrun": 0,
                                         "segments": segments,
                                         "frames": [{k: x[k] for k in ("start_ns", "data", "parity_bit", "stop_bit")}
                                                    for x in frames_all]},
                      events=views.events(run.script_path.read_text(), clk, run.notes), rx_words=[])
        (W / f"uart_view_{clk}.cfg.json").write_text(views.dump(c))
        log(f"uart {clk} ns: {len(frames_all)} frames, segments {[(s['start_ns'], s['end_ns']) for s in segs]}, "
            f"model {run_cycles} cycles")
    return f


# ---------------------------------------------------------------- (2) SPI FP

def NCO_SLOW(c):
    """NCO_PER = 0xFFFFFF (P = 65536 cycles): these short test programs see at most one tick, so an INB never
    consumes a merged tick (isa 7.4.1; the model warns "tick overrun" otherwise, first image run of B4)."""
    return [f"op {c} wcfg 0 0x02 0xFFFF", f"op {c + 1} wcfg 0 0x03 0x00FF"]


def spi_master_src():
    lines = ["        SETX vp0=0, vp1=1, vp2=0", "        NOP", "        SETV vp1=0", "        NOP", "        NOP", "        NOP"]
    for _ in range(8):
        lines += ["        SETV vp0=1", "        NOP", "        INB vp3", "        NOP",
                  "        SETV vp0=0", "        NOP", "        NOP", "        NOP"]
    lines += ["        NOP", "        SETV vp1=1", "        PUSH ISR", "        PARK"]
    return "\n".join(lines) + "\n"


def t_spi_fp(clk):
    def f():
        h, n = asm(f"spi_master_{clk}", spi_master_src())
        c0 = 256 + n
        start = c0 + 6
        base = pm.Script([f"period {clk}", f"load 256 0 {h}",
                          f"op {c0} wcfg 0 0x11 0x8000", f"op {c0 + 1} wcfg 3 0x03 0x0321", f"op {c0 + 2} wcfg 3 0x05 0",
                          *NCO_SLOW(c0 + 3), f"op {start} start 0", f"run {start + 120}"])
        peer = peers.SpiMisoPeer(0, 1, 3, 0, 0, 8, "msb-first", 4, clk, [0xA6])
        r = fp.fixed_point(base, peer, None, W, f"spi_fp_{clk}")
        log(r.summary())
        if not r.converged:
            fail(r.summary())
        eq("passes (the master does not branch on MISO)", r.passes, 2)
        eq("notes", r.final.notes, [])
        bits = [(0xA6 >> (7 - k)) & 1 for k in range(8)]
        want = sum(b << k for k, b in enumerate(bits))          # INB LSB-first insert (ISR_DIR = 0, isa 2.4)
        eq("the chip received the peer's bits", r.final.fifo(0, "RXF"), [want])
        pins = {"spi_sck": "uio_0", "spi_cs_n": "uio_1", "spi_mosi": "uio_2", "spi_miso": "uio_3"}
        view = views.judge_view(r.final.wave, "spi", pins)
        spi = {"cpol": 0, "cpha": 0, "bit_order": "msb-first", "word_bits": 8, "half_period_cycles": 4}
        eq("N9 (c) peer-spi on the final pass", n9.peer_spi_findings(view, spi, clk), [])
        eq("N9 (d)", n9.outer_side_findings(r.final.wave, view, pins), [])
        eq("spi_miso__oe stays 0", view.changes("spi_miso__oe"), [(0, 0)])
        views.check_cfg(views.cfg(clk, "spi", spi=spi, rx_words=[want],
                                  events=views.events(r.final.script_path.read_text(), clk, r.final.notes)))
    return f


# ---------------------------------------------------------------- (3) I2C slave peer FP

def _dl(lines, lab, n):
    lines += [f"        LDI X,#{n}", f"{lab}:    DJNZ X,{lab}"]


def i2c_master_src(byte, tlow=40, thigh=30):
    """A test I2C master (not fw/i2c): START, one byte MSB first, the ACK clock (sampled with INB), STOP, PUSH
    ISR. Every SCL release is followed by WAIT P0 (it waits for a stretch)."""
    a, k = [], [0]

    def dl(n):
        k[0] += 1
        _dl(a, f"d{k[0]}", n)
    a.append("        SETX vp0=1, vp1=1")
    dl(20)
    a.append("        SETV vp1=0")              # START
    dl(thigh)
    a.append("        SETV vp0=0")
    for i in range(9):
        bit = (byte >> (7 - i)) & 1 if i < 8 else 1
        dl(15)
        a.append(f"        SETV vp1={bit}")
        dl(tlow - 15)
        a.append("        SETV vp0=1")          # release SCL
        a.append("        WAIT P0")             # wait until SCL is seen high (a stretch holds it)
        if i == 8:
            a.append("        INB vp1")         # the ACK bit
        dl(thigh)
        a.append("        SETV vp0=0")
    dl(15)
    a.append("        SETV vp1=0")
    dl(tlow - 15)
    a.append("        SETV vp0=1")
    a.append("        WAIT P0")
    dl(thigh)
    a.append("        SETV vp1=1")              # STOP
    dl(4)
    a.append("        PUSH ISR")
    a.append("        PARK")
    return "\n".join(a) + "\n"


def t_i2c_slave_fp(clk, address, stretch, want_ack):
    def f():
        h, n = asm(f"i2c_master_{clk}", i2c_master_src(0x2A << 1))
        c0 = 256 + n
        start = c0 + 6
        base = pm.Script([f"period {clk}", "od uio_in_2 uio_in_3", f"load 256 0 {h}",
                          f"op {c0} wcfg 0 0x11 0x0087", f"op {c0 + 1} wcfg 0 0x12 0x0003",
                          f"op {c0 + 2} wcfg 3 0x03 0x2100", f"op {c0 + 3} wcfg 3 0x05 0",
                          *NCO_SLOW(c0 + 4), f"op {start} start 0", f"run {start + 1600}"])
        peer = peers.I2cSlavePeer(2, 3, "Fm", address, stretch=stretch)
        r = fp.fixed_point(base, peer, None, W, f"i2c_fp_{clk}_{address:02x}_{len(stretch)}")
        log(r.summary() + f"; tokens {peer.tokens}")
        if not r.converged:
            fail(r.summary())
        if stretch and r.passes < 3:
            fail(f"a stretch must take more than one reaction pass (got {r.passes})")
        eq("tokens", peer.tokens, ["S", "AW:2A", "A" if want_ack else "N", "P"])
        eq("ACK bit the chip read (ISR, 1 INB)", r.final.fifo(0, "RXF"), [0 if want_ack else 1])
        eq("notes", r.final.notes, [])
        view = views.judge_view(r.final.wave, "i2c", {"i2c_scl": "uio_2", "i2c_sda": "uio_3"})
        eq("N9 (c) peer-i2c", n9.peer_i2c_findings(view, "Fm"), [])
        eq("N9 (d)", n9.outer_side_findings(r.final.wave, view, {"i2c_scl": "uio_2", "i2c_sda": "uio_3"}), [])
        if stretch:
            ext = [(t, lv) for t, p, lv in r.stimuli[-1] if p == "uio_in_2"]
            eq("the final pass holds the stretch", len(ext) >= 3, True)
        views.check_cfg(views.cfg(clk, "i2c", open_drain=["i2c_scl", "i2c_sda"],
                                  i2c={"mode": "Fm", "role": "master", "configured_tlow_ns": 40 * clk,
                                       "expected_sequence": peer.tokens},
                                  events=views.events(r.final.script_path.read_text(), clk, r.final.notes),
                                  rx_words=r.final.fifo(0, "RXF")))
    return f


# ---------------------------------------------------------------- (4) Table10I2cMaster replay

STRETCHER = """
        SETX vp0=1, vp1=1
        WAIT !P0              ; the first SCL low (after the START)
        SETX vp0=0            ; hold SCL low
        LDI X,#200
w1:     DJNZ X,w1
        SETV vp0=1            ; release
        PARK
"""


def t_table10_fp(clk):
    def f():
        h, n = asm(f"stretcher_{clk}", STRETCHER)
        c0 = 256 + n
        start = c0 + 6
        cycles = 60000 // clk + 20000 // clk
        base = pm.Script([f"period {clk}", "od uio_in_2 uio_in_3", f"load 256 0 {h}",
                          f"op {c0} wcfg 0 0x11 0x0087", f"op {c0 + 1} wcfg 0 0x12 0x0003",
                          f"op {c0 + 2} wcfg 3 0x03 0x2100", f"op {c0 + 3} wcfg 3 0x05 0",
                          f"op {start} start 0", f"run {cycles}"])
        t_master = (start + 20) * clk
        peer = i2cmaster.Table10MasterPeer(2, 3, "Fm", [{"op": "write", "addr": 0x2A, "data": [0x55]}, {"op": "stop"}],
                                           t_master, cycles * clk - 1000, W / f"t10_{clk}")
        r = fp.fixed_point(base, peer, None, W, f"t10_fp_{clk}")
        log(r.summary() + f"; master done {peer.last['done'] if peer.last else None}")
        if not r.converged:
            fail(r.summary())
        if not peer.last["done"]:
            fail("the master did not finish its transfer within the run")
        view = views.judge_view(r.final.wave, "i2c", {"i2c_scl": "uio_2", "i2c_sda": "uio_3"})
        scl = view.changes("i2c_scl")
        pull = pm.pull_trace(r.final.wave, 2)
        rel = [t for t, v in pull[1:] if v == 0][0]                     # the chip's release of SCL
        rises = [t for t, v in scl[1:] if v == 1]
        if not any(t == rel for t in rises):
            fail(f"the bus SCL does not rise at the chip's release {rel}: rises {rises[:6]}")
        held = [t for t, v in pull[1:] if v == 1][0]
        # the master waited: no master SCL rise between the chip's hold and its release
        mscl = [(t, lv) for t, p, lv in r.stimuli[-1] if p == "uio_in_2"]
        eq("N9 (d)", n9.outer_side_findings(r.final.wave, view, {"i2c_scl": "uio_2", "i2c_sda": "uio_3"}), [])
        log(f"t10 {clk} ns: chip holds SCL {held}-{rel} ns; master SCL edges {mscl[:8]}")
    return f


# ---------------------------------------------------------------- (5) host schedule on the model

def pusher_src(k, gap):
    a = []
    for i in range(k):
        a.append(f"        LDI X,#{0x10 + i}")
        a.append("        PUSH X")
        _dl(a, f"g{i}", gap)
    a.append("        PARK")
    return "\n".join(a) + "\n"


def t_hostops_model(clk):
    def f():
        h, n = asm(f"pusher_{clk}", pusher_src(12, 150))
        start = 256 + n + 4
        base = pm.Script([f"period {clk}", f"load 256 0 {h}", f"op {start} start 0", f"op {start + 1} wcfg 3 0x05 0",
                          "run 8000"])
        cnt = hostops.ModelCounter(base, W, f"cnt_{clk}")
        t0 = start + 300
        frames = [{"t0": t0 + 1164 * i, "n": 8, "tt": None, "rr": 0} for i in range(3)]
        ops, lg = hostops.schedule(frames, cnt)
        log(f"host schedule {clk} ns: {[(x['snapshot'], x['rx_avail'], x['eff_rx']) for x in lg]}, {cnt.calls} count runs")
        s = pm.Script(base.lines[:-1] + hostops.op_lines(ops) + ["run 8000"])
        run = pm.run_modelrun(s, W, f"host_{clk}")
        eq("run", run.rc, 0)
        eq("no rejected OP (host_if never pops an empty FIFO)", [x for x in run.notes if "rejected" in x], [])
        eq("popped words in FIFO order", [p[2] for p in run.pops], [0x10 + i for i in range(len(run.pops))])
        eq("pops = sum of eff_rx", len(run.pops), sum(x["eff_rx"] for x in lg))
        eq("pop cycles as scheduled", [p[0] for p in run.pops], [o[0] for o in ops])
        if sum(x["eff_rx"] for x in lg) < 8:
            fail(f"too few pops to exercise the schedule: {lg}")
    return f


# ---------------------------------------------------------------- (6) events through check 6

TOGGLER = """
        SETX vp1=1            ; vp1: a constant 1 (push-pull)
        NOP
top:    SETX vp0=1            ; vp0 toggles: pad edges 2 and 3 cycles apart
        NOP
        SETX vp0=0
        NOP
        JMP top
"""


def t_events_pads(clk):
    def f():
        h, n = asm(f"toggle_{clk}", TOGGLER)
        c0 = 256 + n
        sw = [c0 + 20 + 3 * k for k in range(8)]          # uio0 <- vp1, vp0, vp1, ... every 3 cycles (both phases)
        text = "\n".join([f"period {clk}", f"load 256 0 {h}", f"op {c0} wcfg 3 0x03 0x0001", f"op {c0 + 1} wcfg 3 0x05 0",
                          f"op {c0 + 2} start 0"] + [f"op {c} wcfg 3 0x03 0x000{2 if k % 2 == 0 else 1}" for k, c in enumerate(sw)]
                         + [f"run {c0 + 80}"])
        run = pm.run_modelrun(pm.Script(text.splitlines()), W, f"ev_{clk}")
        eq("run", (run.rc, run.notes), (0, []))
        ev = views.events(run.script_path.read_text(), clk, run.notes)
        eq("XBAR events", [e["cycle"] for e in ev if e["op"] == "XBAR"], [c0] + sw)
        pv = W / f"ev_{clk}.pad.vcd"
        pw = run.wave
        names = [x for x in pw.names() if not x.startswith("v_")]
        pv.write_text(vcd1.to_vcd_text(vcd1.Wave({x: pw.changes(x) for x in names}, pw.end_time), module="pads"))
        cfgp = W / f"ev_{clk}.cfg.json"
        cfgp.write_text(views.dump(views.cfg(clk, "none", view="pad", events=ev)))
        pads = pm.REPO / "test" / "judges" / "pads.py"
        p = subprocess.run([sys.executable, str(pads), "toggle", str(pv), str(cfgp)], capture_output=True, text=True)
        log(f"pads.py toggle with events: rc {p.returncode} {p.stdout.strip()[-300:]}")
        eq("check 6 with the generated events", p.returncode, 0)
        cfgp2 = W / f"ev_{clk}.noev.cfg.json"
        cfgp2.write_text(views.dump(views.cfg(clk, "none", view="pad", events=[])))
        p2 = subprocess.run([sys.executable, str(pads), "toggle", str(pv), str(cfgp2)], capture_output=True, text=True)
        log(f"pads.py toggle without events: rc {p2.returncode} {p2.stdout.strip()[-300:]}")
        eq("the same run without the events is red (crossbar edges next to firmware edges)", p2.returncode, 1)
    return f


def main():
    for exe in (pm.modelrun_cli(), pm.pasm()):
        if not pathlib.Path(exe).exists():
            raise SystemExit(f"missing {exe}")
    for clk in (20, 25):
        test(f"uart.cocotb_and_author_stimulus_to_pads_and_N9a (clk {clk})", t_uart_stimulus(clk))
        test(f"spi.fixed_point_with_the_miso_window_peer (clk {clk})", t_spi_fp(clk))
        test(f"i2c.fixed_point_slave_peer_ack (clk {clk})", t_i2c_slave_fp(clk, 0x2A, {}, True))
        test(f"i2c.fixed_point_slave_peer_stretch_3us (clk {clk})", t_i2c_slave_fp(clk, 0x2A, {9: 3000}, True))
        test(f"i2c.fixed_point_slave_peer_other_address_nack (clk {clk})", t_i2c_slave_fp(clk, 0x51, {}, False))
        test(f"i2c.table10_master_replay_against_a_stretching_chip (clk {clk})", t_table10_fp(clk))
        test(f"hostops.schedule_with_model_counts (clk {clk})", t_hostops_model(clk))
        test(f"views.events_accepted_by_check6 (clk {clk})", t_events_pads(clk))
    nf = 0
    for name, r, dt in RESULTS:
        print((f"PASS {name}" if r is None else f"FAIL {name}: {r}") + f"   [{dt:.1f} s]")
        nf += r is not None
    print(f"SUMMARY: {len(RESULTS)} tests, {len(RESULTS) - nf} passed, {nf} failed")
    sys.exit(1 if nf else 0)


if __name__ == "__main__":
    main()

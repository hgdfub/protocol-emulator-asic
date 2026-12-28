"""W7-P1 cocotb test module of tb_host.v (docs/plans/w7-p1/README.md). One cocotb test, `host_run`; the environment
chooses what it does:
  HOST_MODE     h0 | probe | speed | a1
  HOST_SETTING  good | bad_setup | bad_early (isa A.2.4 table; probe and speed use good)
                | tio_in | tio_out | early_in | early_out (W7-A1 marginal rows, docs/plans/w7-a1/README.md §5.4)
  HOST_LAYER    on | off   (off: the host before the delay layer; the red record of the calibration, README §4)
  HOST_SEED     the seed of the per-run delays (delays.draw)
  HOST_OUT      output directory: result.json (+ frames.json for h0)
  HOST_H0       the H0 list (default test/host/H0.txt next to this file)
  HOST_DESIGN_ID  the design ID of the chip view (h0 tests design_id, cs_abort)
  HOST_SPEED_CYCLES  speed: run until this cycle count (default 1000000)
Every run first measures the chip clock and runs the host at T = that period (W7-A1c, hostdrv.use_clock), then logs
its HOSTDELAY line (the delays and the setting in use).
h0: every test of the list runs (a failing test does not stop the others), each from a chip reset with a cycle budget;
    'H0 setting=S test=N PASS|FAIL ...' per test; result.json is written with complete = true only after the last one.
probe: measures, in the simulation, every host -> pad delay, the pad -> host MISO delay and the sampler's times against
    the pad SCK edges, and compares them with the A.2.4 values of the seed (layer on); HOSTPROBE line; fails on any
    difference (the red run is layer off).
speed: bring-up, the 10-word loop on core 0, START, then NOP frames every 2000 cycles until HOST_SPEED_CYCLES.
a1 (W7-A1, docs/plans/w7-a1/README.md): the one test HOST_A1_TEST of a1.py (HOST_FW_DIR: assembler output), from a
    chip reset with a budget of HOST_A1_BUDGET cycles (default 400000); 'A1 test=N PASS|FAIL ...' and
    'A1 VERDICT ok|wrong test=N want=pass|red ...': a test of a1.EXPECT_RED is ok only if it fails with an
    AssertionError marked '(expected red)' (any other failure, a budget overrun included, is wrong)."""
import json
import os
import time

import cocotb
from cocotb.triggers import Edge, FallingEdge, First, RisingEdge, Timer  # noqa: F401

import delays
import h0
import hostdrv
import marginal
from hostdrv import Host, now_ps, timer_ps

HERE = os.path.dirname(os.path.abspath(__file__))


def env_params():
    setting = os.environ.get("HOST_SETTING", "good")
    layer = os.environ.get("HOST_LAYER", "on")
    seed = int(os.environ["HOST_SEED"])
    d = delays.draw(seed)
    if setting in marginal.NAMES:                # W7-A1 marginal rows (docs/plans/w7-a1/README.md §5.4), layer on only
        if layer != "on":
            raise AssertionError(f"marginal row {setting} runs with layer on only")
        return setting, layer, seed, d, marginal.params(setting, d)
    return setting, layer, seed, d, delays.params(setting, d, layer)


def write_json(name, obj):
    out = os.environ["HOST_OUT"]
    with open(os.path.join(out, name), "w") as f:
        json.dump(obj, f, indent=1)


def chip_field():
    """the chip view this run simulated (run-host.sh passes them after checking the view's sha256; the H0 test
    design_id reads the ID from the chip and compares it with HOST_DESIGN_ID)"""
    return {"design_id": os.environ.get("HOST_DESIGN_ID"), "view": os.environ.get("HOST_VIEW"),
            "view_sha256": os.environ.get("HOST_VIEW_SHA")}


async def run_h0(dut, host, setting, layer, seed):
    names = h0.read_list(os.environ.get("HOST_H0", os.path.join(HERE, "H0.txt")))
    applied, _, _ = await measure_applied(dut, host)    # W7-A1: the delays this run applies (MAIN-NOTE finding 4)
    print("HOSTAPPLIED " + json.dumps(applied, separators=(",", ":")), flush=True)
    results = {}
    log = {}
    for name in names:
        fn = h0.TESTS.get(name)
        c_start = host.cyc()
        host.cycle_limit = c_start + h0.BUDGET
        if fn is None:
            ok, why = False, "no such test in h0.py"
        else:
            try:
                await hostdrv.bridge(fn)(host)
                ok, why = True, ""
            except Exception as e:  # noqa: BLE001 - every failure is the test's result, reported below
                ok, why = False, f"{type(e).__name__}: {e}"
        host.cycle_limit = None
        results[name] = {"pass": ok, "reason": why, "cycles": host.cyc() - c_start}
        log[name] = list(host.frames)
        line = (f"H0 setting={setting} layer={layer} seed={seed} test={name} {'PASS' if ok else 'FAIL'} "
                f"cycles={host.cyc() - c_start}" + ("" if ok else f" reason={why[:300]}"))
        print(line, flush=True)
        dut._log.info(line)
    write_json("frames.json", log)
    write_json("result.json", {"setting": setting, "layer": layer, "seed": seed, "params": host.p,
                               "complete": True, "chip": chip_field(), "applied": applied, "tests": results})
    nf = sum(1 for r in results.values() if not r["pass"])
    print(f"H0 SUMMARY setting={setting} layer={layer} seed={seed} pass={len(results) - nf} fail={nf}", flush=True)


async def watch(sig, out, n):
    """append the sim times (ps) of the first n rising edges of sig"""
    for _ in range(n):
        await RisingEdge(sig)
        out.append(now_ps())


async def watch_fall(sig, out, n):
    """append the sim times (ps) of the first n falling edges of sig after the first rising edge"""
    await RisingEdge(sig)
    for _ in range(n):
        await FallingEdge(sig)
        out.append(now_ps())


async def edge_delay(dut, h_name, p_name, value):
    """write the host pin, return the ps until the pad follows (bounded by 1 us)"""
    t0 = now_ps()
    getattr(dut, h_name).value = value
    r = await First(Edge(getattr(dut, p_name)), timer_ps(1000000))
    t1 = now_ps()
    if isinstance(r, Timer) or t1 - t0 >= 1000000:
        return None
    return t1 - t0


async def measure_applied(dut, host):
    """the delays this bench applies, measured in the simulation (W7-A1, MAIN-NOTE-20261206 finding 4; P1's probe
    body): every host -> pad delay (rise and fall), t_io (pad MISO -> host MISO, first rise of a NOP frame) and, for that
    frame's 16 samples, the sample time minus the pad SCK rise of the same bit; W7-A1c: the chip clock period
    (hostdrv.use_clock), the SCK period (pad rise to pad rise, all 15 intervals equal, else None) and the frame gap
    G (host side: the NOP frame's last SCK rise to the CS_n fall of a second NOP frame sent right after it). Leaves
    the chip in reset afterwards released (BUSY over). The gap is measured at the pads (p_sck, p_cs_n) and taken back
    to the host side with the measured d_sck_rise and d_cs_fall. -> (meas, pad SCK rises, NOP MISO bytes)"""
    meas = {}
    dut.rst_n.value = 0
    await FallingEdge(dut.clk)
    await host.wait_until(host.grid_after(now_ps()))
    # in reset: CS_n falls, SCK pulses, MOSI pulses, CS_n rises (SCK low at every CS_n change)
    meas["d_cs_fall"] = await edge_delay(dut, "h_cs_n", "p_cs_n", 0)
    await timer_ps(5 * delays.T_PS)
    meas["d_sck_rise"] = await edge_delay(dut, "h_sck", "p_sck", 1)
    await timer_ps(5 * delays.T_PS)
    meas["d_sck_fall"] = await edge_delay(dut, "h_sck", "p_sck", 0)
    await timer_ps(5 * delays.T_PS)
    meas["d_mosi_rise"] = await edge_delay(dut, "h_mosi", "p_mosi", 1)
    await timer_ps(5 * delays.T_PS)
    meas["d_mosi_fall"] = await edge_delay(dut, "h_mosi", "p_mosi", 0)
    await timer_ps(5 * delays.T_PS)
    meas["d_cs_rise"] = await edge_delay(dut, "h_cs_n", "p_cs_n", 1)
    await host.reset(10)
    await timer_ps(400 * delays.T_PS)            # BUSY (256 cycles) over
    pm, hm, ps = [], [], []
    tasks = [cocotb.start_soon(watch(dut.p_miso, pm, 1)), cocotb.start_soon(watch(dut.h_miso, hm, 1)),
             cocotb.start_soon(watch(dut.p_sck, ps, 16))]
    m = await host.aframe([0x01, 0x00])
    for t in tasks:
        try:
            t.cancel()
        except Exception:  # noqa: BLE001 - a finished task cannot be cancelled; nothing else to do
            pass
    meas["t_io"] = (hm[0] - pm[0]) if (pm and hm) else None
    smp = sorted(host.samples, key=lambda x: x[1])
    meas["sample_minus_pad_rise_ps"] = ([t - ps[r] for r, (t, _) in enumerate(smp)]
                                        if len(smp) == 16 and len(ps) == 16 else None)
    meas["clk_ps"] = hostdrv.CLK_PS
    iv = {b - a for a, b in zip(ps, ps[1:])}
    meas["sck_period_ps"] = iv.pop() if len(ps) == 16 and len(iv) == 1 else None
    hs, hc = [], []                       # W7-A1c: G frame to frame, from the pads minus the measured pin delays
    tasks = [cocotb.start_soon(watch(dut.p_sck, hs, 16)), cocotb.start_soon(watch_fall(dut.p_cs_n, hc, 1))]
    t_end = now_ps()
    await host.aframe([0x01, 0x00])
    await host.aframe([0x01, 0x00])
    for t in tasks:
        try:
            t.cancel()
        except Exception:  # noqa: BLE001 - a finished task cannot be cancelled; nothing else to do
            pass
    ok = len(hs) == 16 and hc and hc[0] > hs[15] > t_end and None not in (meas["d_cs_fall"], meas["d_sck_rise"])
    meas["gap_ps"] = ((hc[0] - meas["d_cs_fall"]) - (hs[15] - meas["d_sck_rise"])) if ok else None
    return meas, ps, m


async def run_probe(dut, host, setting, layer, seed, d):
    want = delays.params("good", d, "on")
    meas, ps, m = await measure_applied(dut, host)
    exp = {"d_cs_fall": want["d_cs_ps"], "d_cs_rise": want["d_cs_ps"], "d_sck_rise": want["d_sck_ps"],
           "d_sck_fall": want["d_sck_ps"], "d_mosi_rise": want["d_mosi_ps"], "d_mosi_fall": want["d_mosi_ps"],
           "t_io": want["t_io_ps"], "sck_period_ps": 8 * want["t_ps"], "gap_ps": 12 * want["t_ps"]}
    bad = [k for k in exp if meas.get(k) != exp[k]]
    # the good sampler takes bit r at its own host rising edge = the pad rise r - d_sck. W7-A1c: from the measured
    # NOP frame's offsets (measure_applied), not host.samples, which after the two gap frames holds the last frame's
    # samples (run w7a1c-cal1: 'sampler=wrong' on the unplanted bench at both clocks)
    if meas.get("sample_minus_pad_rise_ps") != [-want["d_sck_ps"]] * 16:
        bad.append("sampler")
    if len(m) != 2 or m[1] != 0xFE or not m[0] & 0x80:
        bad.append(f"nop={m.hex()}")
    ns = lambda x: "none" if x is None else f"{x / 1000:.1f}"  # noqa: E731
    line = ("HOSTPROBE " + " ".join(f"{k}={ns(meas.get(k))}/{ns(exp[k])}ns" for k in exp)
            + f" sampler={'ok' if 'sampler' not in bad else 'wrong'} nop={m.hex()} layer={layer} seed={seed} "
            + f"verdict={'PASS' if not bad else 'FAIL'}" + ("" if not bad else f" wrong={','.join(bad)}"))
    print(line, flush=True)
    dut._log.info(line)
    write_json("result.json", {"mode": "probe", "layer": layer, "seed": seed, "measured_ps": meas,
                               "expected_ps": exp, "pad_sck_rises_ps": ps,
                               "sample_minus_pad_rise_ps": meas.get("sample_minus_pad_rise_ps"), "pass": not bad})
    if bad:
        raise AssertionError(line)


def speed_body(target, gap):
    def body(h):
        hif = h0.bringup(h)
        hif.hifclr(0x80)
        hif.wprog(0, 0, h0.LOOP10)
        hif.ctrl(0, 0x01)                         # START (A.6.5)
        n = 0
        c = h.s_cyc()
        c0 = c
        while c < target and n < target // gap + 10:
            hif.nop()
            h.s_idle(gap)
            n += 1
            c = h.s_cyc()
        return {"frames": n + 1, "cycles_in_loop": c - c0}
    return body


@cocotb.test(timeout_time=int(os.environ.get("HOST_TIMEOUT_S", "3000")) * 1000, timeout_unit="ms")
async def host_run(dut):
    mode = os.environ.get("HOST_MODE", "h0")
    clk = await hostdrv.use_clock(dut)          # W7-A1c: the host's T = this run's chip clock period
    print(f"HOSTCLOCK clk_ps={clk} T_ns={clk / 1000:.1f} D_spi={delays.D_SPI} G_cycles={delays.T_CSH + delays.T_CSW}",
          flush=True)
    setting, layer, seed, d, p = env_params()
    if mode in ("probe", "speed") and setting != "good":
        raise AssertionError(f"mode {mode} runs the good host only (got {setting})")
    line = marginal.describe(p, seed) if setting in marginal.NAMES else delays.describe(p, seed)
    print(line, flush=True)
    dut._log.info(line)
    host = Host(dut, p, seed)
    host.apply_params()
    if mode == "h0":
        await run_h0(dut, host, setting, layer, seed)
    elif mode == "probe":
        await run_probe(dut, host, setting, layer, seed, d)
    elif mode == "speed":
        target = int(os.environ.get("HOST_SPEED_CYCLES", "1000000"))
        host.cycle_limit = target + 200000
        w0 = time.time()
        c0 = host.cyc()
        info = await hostdrv.bridge(speed_body(target, 2000))(host)
        w = time.time() - w0
        cyc = host.cyc() - c0
        line = (f"RTLSPEED-INTEST cycles={cyc} wall_s={w:.1f} cycles_per_s={cyc / max(w, 1e-9):.0f} "
                f"frames={info['frames']}")
        print(line, flush=True)
        write_json("result.json", {"mode": "speed", "cycles": cyc, "end_cycle": host.cyc(), "wall_s_in_test": w,
                                   "frames": info["frames"], "layer": layer, "seed": seed})
    elif mode == "a1":
        await run_a1(dut, host, setting, layer, seed)
    elif mode == "speedfw":                          # W7-A1 README §8
        import a1
        proto = os.environ["HOST_FW_PROTO"]
        target = int(os.environ.get("HOST_SPEED_CYCLES", "1000000"))
        os.makedirs(os.environ["HOST_FW_DIR"], exist_ok=True)
        host.cycle_limit = target + 400000
        w0 = time.time()
        c0 = host.cyc()
        info = await hostdrv.bridge(a1.speedfw_body(proto, target))(host)
        w = time.time() - w0
        cyc = host.cyc() - c0
        line = (f"RTLSPEED-FW proto={proto} cycles={cyc} from_release={info['cycles_from_release']} wall_s={w:.1f} "
                f"cycles_per_s={cyc / max(w, 1e-9):.0f} frames={info['frames']}")
        print(line, flush=True)
        write_json("result.json", {"mode": "speedfw", "proto": proto, "cycles": cyc, "wall_s_in_test": w,
                                   "from_release": info["cycles_from_release"], "frames": info["frames"]})
    else:
        raise AssertionError(f"unknown HOST_MODE {mode}")


async def run_a1(dut, host, setting, layer, seed):
    import a1
    name = os.environ["HOST_A1_TEST"]
    budget = int(os.environ.get("HOST_A1_BUDGET", "400000"))
    os.makedirs(os.environ["HOST_FW_DIR"], exist_ok=True)
    fn = a1.TESTS.get(name)
    if os.environ.get("HOST_RECORD") == "1":         # README §6: the pin record for the adapter check
        await a1.start_recorder(dut)
    c_start = host.cyc()
    host.cycle_limit = c_start + budget
    w0 = time.time()
    if fn is None:
        ok, why = False, "no such test in a1.py"
    else:
        try:
            await hostdrv.bridge(fn)(host)
            ok, why = True, ""
        except Exception as e:  # noqa: BLE001 - every failure is the test's result, reported below
            ok, why = False, f"{type(e).__name__}: {e}"
    host.cycle_limit = None
    cyc = host.cyc() - c_start
    line = (f"A1 test={name} {'PASS' if ok else 'FAIL'} cycles={cyc} wall_s={time.time() - w0:.1f}"
            + ("" if ok else f" reason={why[:400]}"))
    print(line, flush=True)
    want = "red" if name in a1.EXPECT_RED else "pass"
    good = ok if want == "pass" else (not ok and why.startswith("AssertionError") and "(expected red)" in why)
    v = f"A1 VERDICT {'ok' if good else 'wrong'} test={name} want={want} got={'PASS' if ok else 'FAIL'}"
    print(v, flush=True)
    dut._log.info(v)
    write_json("frames.json", {name: list(host.frames)})
    if a1.RECORDER:
        write_json("record.json", a1.RECORDER[0].rec)
    write_json("result.json", {"mode": "a1", "test": name, "pass": ok, "reason": why, "cycles": cyc, "want": want,
                               "verdict_ok": good, "notes": a1.LOG, "seed": seed, "params": host.p})

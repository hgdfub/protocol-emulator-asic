"""W9-GD Q4 cocotb test module of test/host/tb_host.v (CALIBRATION FIXTURE, NOT A PROTOCOL). One test, cal_run:
one calibration run from CAL_PLAN (cal_prep.py's plan.json) into CAL_OUT (result.json, pins.txt).

pins.txt is the whole pad record the autonomy check reads (tools/gd/autonomy.py --format pinlog): every cycle's
ui_in (host pins ui_in[7:5] included), uio_in, uo_out, uio_out, uio_oe and rst_n, sampled in ReadOnly after each
falling clock edge, change-only, then 'end N'; '# cal: off=K s_r=S' gives the origin-relative cycle of sample 0
(cycle = sample + K; origin = edge 0 of gcrtl.Origin) and START. r4 (DRAFT §3.1, Q10): the line 'start N' before
'end' is the bench start mark, N = S - K (the sample at which the host started the run, after loading).

The runs reuse the W7-A2 I2C bench (gci2c.bench / gci2c.host, the Table10 master) and the W9-U USB host (the
functions host and line_task below are copies of docs/plans/w9/u/usbgc/usb_tests.py's, not imported, so that no
second cocotb test is collected), with the good A.2.4 host of seed gcplan.GC_SEED at T = the clock period, as
gc_tests.py and usb_tests.py. The player and relay hosts are this module's (cal kinds player, relay)."""
import json
import os
import sys
import time

import cocotb

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("HOST_REPO", os.path.abspath(os.path.join(HERE, "..", "..", "..", "..")))
for _d in (HERE, os.path.join(REPO, "docs", "plans", "w9", "u", "usbgc"), os.path.join(REPO, "docs", "plans", "w7-a2", "gc")):
    if _d not in sys.path:
        sys.path.insert(0, _d)
import calplan as cp  # noqa: E402
import gcplan  # noqa: E402
import gcrtl  # noqa: E402  (puts fw/host, test/host, test/proto_model on sys.path)
import delays  # noqa: E402
import hostdrv  # noqa: E402
from hostdrv import Host  # noqa: E402

J_LEVEL = 0b10                       # usb_tests.J_LEVEL


class PinLog:
    def __init__(self, dut):
        self.dut, self.lines, self.n, self.prev, self.t0_ps = dut, [], 0, None, None

    @staticmethod
    def _v(h):
        s = str(h.value)
        return int(s, 2) if s and set(s) <= {"0", "1"} else None

    async def run(self):
        from cocotb.triggers import FallingEdge, ReadOnly
        from hostdrv import now_ps
        d = self.dut
        while True:
            await FallingEdge(d.clk)
            await ReadOnly()
            if self.t0_ps is None:
                self.t0_ps = now_ps()
            v = (self._v(d.ui_in), self._v(d.uio_in), self._v(d.uo_out), self._v(d.uio_out), self._v(d.uio_oe),
                 self._v(d.rst_n))
            if v != self.prev:
                self.lines.append(cp.pin_line(self.n, *v))
                self.prev = v
            self.n += 1

    def write(self, path, origin_ps, period_ps, s_r):
        off = None
        if origin_ps is not None and self.t0_ps is not None:
            num = self.t0_ps - period_ps // 2 - origin_ps
            if num % period_ps:
                raise ValueError(f"sample 0 at {self.t0_ps} ps is not half a period after a rising edge")
            off = num // period_ps
        text = cp.pinlog_text(self.lines, self.n, off, s_r)
        with open(path, "w") as f:
            f.write(text)
        return off


# ---------------------------------------------------------------- USB (copies of usb_tests.py's line_task, host)
def line_task(dut, origin, events, state):
    async def run():
        from hostdrv import now_ps, timer_ps
        try:
            for t, dp, dm in events:
                dt = origin.t_ps + t * 1000 - now_ps()
                if dt < 0:
                    raise gcrtl.GcError(f"stimulus change at {t} ns is in the past")
                if dt:
                    await timer_ps(dt)
                dut.ext_val_r.value = (dm << 1) | dp
                state["n"] += 1
            state["done"] = True
        except Exception as e:  # noqa: BLE001 - reported by the host thread
            state["error"] = f"{type(e).__name__}: {e}"
    return run()


def usb_host(r, dut):
    import usbplan
    p = r.plan
    s_r = r.load([])
    c_last = s_r
    for act in p["actions"]:
        if act[0] == "push":
            n = r.push(act[1])
            if n != len(act[1]):
                raise gcrtl.GcError(f"push of {len(act[1])} words: {n} accepted")
        else:
            r.hif.wevt(act[1], act[2])
        c_last = r.now_cycle()
    d = usbplan.shift_cycles(s_r, c_last, p["s_m"], p["c_last_m"])
    d_ns = d * r.clk
    ev = [[t + d_ns, dp, dm] for t, dp, dm in p["events"][1:]]
    if ev and ev[0][0] * 1000 + r.o.t_ps <= r.now_ps():
        raise gcrtl.GcError("the shifted stimulus starts before now")
    state = {"n": 0, "done": False, "error": None}
    r.h.s_run(gcrtl.start_task, line_task(dut, r.o, ev, state))
    end = p["n_cycles"] + d
    r.wait_cycle(end)
    if state["error"] or not state["done"]:
        raise gcrtl.GcError(f"stimulus: {state['error'] or 'not finished by the run end'} ({state['n']}/{len(ev)})")
    fin = r.finish()
    return {"shift_cycles": d, "s_r": s_r, "end": end, "finish": fin, "stim_events": state["n"]}


# ---------------------------------------------------------------- player and relay hosts
def _start_master(run, peer, s_r, delay):
    steps = run.plan["t10_steps"]
    if steps:
        run.h.s_run(gcrtl.start_task, peer.steps(run.o.t_ps, (s_r + delay) * run.clk * 1000, steps))


def player_host(run, dut, peer):
    c = run.plan["cal"]
    lv = c["levels"]
    s_r = run.load(lv[:c["prefill"]])
    _start_master(run, peer, s_r, c["delay"])
    k = c["prefill"]
    info = {"s_r": s_r, "pushed": [], "late": []}
    if c["mode"] == "scheduled":
        for at in c["push_at"]:
            chunk = lv[k:k + 4]
            if not chunk:
                break
            now = run.now_cycle()
            if now > s_r + at:
                info["late"].append([at, now - s_r])
            run.wait_cycle(s_r + at)
            n = run.push(chunk)
            if n != len(chunk):
                raise gcrtl.GcError(f"push at {at}: {n} of {len(chunk)} words accepted")
            info["pushed"].append([run.now_cycle() - s_r, n])
            k += n
    elif c["mode"] == "stream":
        for _ in range(20 * len(lv) + 100):
            if k >= len(lv):
                break
            n = run.push(lv[k:k + 8])
            k += n
        if k < len(lv):
            raise gcrtl.GcError(f"stream: {k} of {len(lv)} words pushed")
        info["pushed"] = [run.now_cycle() - s_r, k]
    elif c["mode"] != "prefill-only":
        raise gcrtl.GcError(f"mode {c['mode']}")
    end = max(s_r + run.plan["end_rel"], run.now_cycle() + 40 * c["tick"])
    run.wait_cycle(end)
    info["end"] = end
    info["finish"] = run.finish()
    return info


def relay_host(run, dut, peer):
    c = run.plan["cal"]
    if cp.host_mode(c) == "prefill":
        return player_host(run, dut, peer)   # the probe: prefill the levels and run, as player_host (W9-GD r4 fix)
    rel = 0xFFFF
    s_r = run.load([rel] * c["prefill"])
    _start_master(run, peer, s_r, c["delay"])
    samples, decided, pending = [], None, [rel, rel]
    info = {"s_r": s_r, "steps": [], "late": []}
    for m, at in enumerate(c["step_at"]):
        now = run.now_cycle()
        if now > s_r + at:
            info["late"].append([m, at, now - s_r])
        run.wait_cycle(s_r + at)
        tx = pending
        r = run.hif.xfer(0, 0, 2, tx)
        run.budget()
        run.pops += r["rx"]
        if r["eff_tx"] != len(tx):
            raise gcrtl.GcError(f"relay step {m}: {r['eff_tx']} of {len(tx)} words accepted")
        samples += cp.unpack_nibbles(r["rx"])
        info["steps"].append([run.now_cycle() - s_r, r["eff_rx"], [f"{w:04X}" for w in tx]])
        pending = [rel, rel]
        if decided is None:
            bits = cp.relay_bits(samples)
            if len(bits) >= 8:
                a = cp.address_byte(bits)
                decided = {"step": m, "address_byte": a, "ack": (a >> 1) == c["own"]}
                if decided["ack"]:
                    pending = [c["ack_word"], rel]
    info["decided"] = decided
    end = max(s_r + run.plan["end_rel"], run.now_cycle() + 40 * c["tick"])
    run.wait_cycle(end)
    info["end"] = end
    info["finish"] = run.finish()
    return info


@cocotb.test(timeout_time=int(os.environ.get("GC_TIMEOUT_S", "20000")) * 1000, timeout_unit="ms")
async def cal_run(dut):
    rec = PinLog(dut)
    cocotb.start_soon(rec.run())
    seed = int(os.environ.get("HOST_SEED", str(gcplan.GC_SEED)))
    clk = await hostdrv.use_clock(dut)
    print(f"HOSTCLOCK clk_ps={clk} T_ns={clk / 1000:.1f} D_spi={delays.D_SPI}", flush=True)
    d = delays.draw(seed)
    hp = delays.params("good", d, "on")
    print(delays.describe(hp, seed), flush=True)
    h = Host(dut, hp, seed)
    h.apply_params()
    plan = json.load(open(os.environ["CAL_PLAN"]))
    kind = plan["cal"]["kind"]
    o = gcrtl.Origin(dut)
    cocotb.start_soon(o.run())
    peer = None
    if kind == "usb":
        dut.pad_mode.value = 0
        dut.od_mask.value = 0
        dut.dflt.value = 0
        dut.ext_val_r.value = J_LEVEL
        dut.ext_en.value = 0b11
    else:
        dut.ui3_use.value = 1                    # as gc_tests.run_case: the UART RX pad idles high
        dut.ui3_peer.value = 1
        import gci2c
        peer, _mon = gci2c.bench(dut, plan, o)
    run = gcrtl.Run(h, plan, o)
    res = {"cal": plan["cal"], "seed": seed, "complete": False, "error": None}
    w0 = time.time()

    def body(hh):
        if kind == "usb":
            return usb_host(run, dut)
        if kind == "i2c":
            import gci2c
            info = gci2c.host(run, dut, peer)
            info["finish"] = run.finish()
            return info
        if kind == "player":
            return player_host(run, dut, peer)
        if kind == "relay":
            return relay_host(run, dut, peer)
        raise gcrtl.GcError(f"cal kind {kind}")
    try:
        res["info"] = await hostdrv.bridge(body)(h)
        res["complete"] = True
    except Exception as e:  # noqa: BLE001 - every failure is the run's result, never a pass
        import traceback
        res["error"] = f"{type(e).__name__}: {e}"
        res["traceback"] = traceback.format_exc()[-3000:]
    if peer is not None and hasattr(peer, "report"):
        res["peer"] = peer.report()
    s_r = getattr(run, "s_r", None)
    res.update({"origin_ps": o.t_ps, "s_r": s_r, "pushes": len(run.pushes), "pops": run.pops, "frames": len(h.frames),
                "wall_s": round(time.time() - w0, 1)})
    out = os.environ["CAL_OUT"]
    try:
        res["pins_off"] = rec.write(os.path.join(out, "pins.txt"), o.t_ps, clk, s_r)
    except Exception as e:  # noqa: BLE001
        res["error"] = res["error"] or f"pins: {type(e).__name__}: {e}"
    with open(os.path.join(out, "result.json"), "w") as f:
        json.dump(res, f, indent=1, default=str)
    line = (f"CALSIM kind={kind} variant={plan['cal']['variant']} complete={res['complete']} s_r={s_r} "
            f"frames={res['frames']} samples={rec.n} wall_s={res['wall_s']}"
            + (f" error={res['error'][:300]}" if res["error"] else ""))
    print(line, flush=True)
    dut._log.info(line)
    if res["error"]:
        raise AssertionError(res["error"])

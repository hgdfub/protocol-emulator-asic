"""W11-JUDGE-D1 bench: cocotb test module of test/host/tb_host.v (unchanged; PROFILE.md 1.5, 1.6, section 4). One
test, d1_run: one row (D1_ROW, a line of lists/*.txt) of protocol D1_PROTO (em4305 | t55xx) with its plan (D1_PLAN,
the firmware author's JSON) into D1_OUT: result.json, pins.txt (the r4 pin log with the start mark), and the pin dump
pins.vcd (+dumpvcd). Copied from docs/plans/w11/judge-c3/bench/c3_tests.py (W11-JUDGE-C3), peers replaced.

The host is the good A.2.4 host of seed gcplan.GC_SEED at T = the run's clock period, through gcrtl.Run of the W7-A2
G-C bench (unchanged): bring-up, WPROG, WCFG unit 0 (cfg_bursts), WCFG unit 3 (chip_cfg), WREG (regs), HIF_CRC check,
prefill, START. Then, in time order, the plan's timed actions (push / pop at START + at cycles) and the row's
commands: the TX FIFO words of command k, built here from the row through the plan's tx_format (the spec module's
tx_words; the plan carries no command), offered at its push time (d1util.timeline; a queued command right behind its
predecessor's words) in XFER frames of up to 8 words, the words not yet taken again every RETRY periods until all
are in, d1util.PUSH_PATIENCE periods have passed or the run is over (then the rest is dropped and recorded in
'short'). The host never reads what the chip says to decide what to send. One rule ends a run early: if the bench
monitor has seen no rise of COIL when the first command's words are due, nothing is pushed and the run ends there
(result 'ended_early'; the judge's seq column is then red). Then the end of the run (RunEnd),
end_after cycles, the final reads and gcrtl.Run.finish (FLAGS, RX drain, CHIP_STAT, HIF_ERR) and one count snapshot.

Pads (tb_host pad_mode 0, set at time 0, before the reset release): nothing drives the chip; COIL = uo_out[4] is
sampled once per clock cycle by the bench monitor (d1mon.Live, in the pin log's loop). With D1_REF=1 (bench step
hostcal, silent stub chip) the reference reader (d1_refreader.RefReader) drives ui_in[0] (h_lo[0]), the monitor
listens there, and the bench pushes no command. The pad monitor (padmon, unchanged) from edge 0 on. Peer time 0 is
2,000 cycles after START (PROFILE 1.1). The pin log (cal_tests.PinLog's rule, copied) is what autonomy.py reads."""
import json
import os
import sys
import time

import cocotb

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("HOST_REPO", os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", "..")))
for _d in (os.path.join(REPO, "docs", "plans", "w7-a2", "gc"), os.path.join(REPO, "test", "judges", "td_d1"),
           os.path.join(REPO, "tools", "gd", "tests", "cal")):
    if _d not in sys.path:
        sys.path.insert(0, _d)
import gcplan  # noqa: E402
import gcrtl  # noqa: E402  (puts fw/host, test/host, test/proto_model, test/judges on sys.path)
import calplan  # noqa: E402
import delays  # noqa: E402
import hostdrv  # noqa: E402
import padmon  # noqa: E402
from hostdrv import Host  # noqa: E402
import d1util as du  # noqa: E402
import d1mon  # noqa: E402
import d1_refreader  # noqa: E402

RETRY = 8                          # periods between two offers of the words the TX FIFO has not taken (PROFILE 1.5)
PLAN_KEYS = {"plan", "clk", "words", "cfg_bursts", "chip_cfg", "regs", "prefill", "actions", "end_after",
             "final_reads", "tx_format"}


class PinLog:
    """tools/gd/tests/cal/cal_tests.PinLog (copied, not imported, so that no second cocotb test is collected); each
    sample is also handed to the bench monitor (live: d1mon.Live; bit: which pin it listens to)"""

    def __init__(self, dut, live, pin):
        self.dut, self.lines, self.n, self.prev, self.t0_ps = dut, [], 0, None, None
        self.live, self.pin = live, pin

    @staticmethod
    def _v(h):
        s = str(h.value)
        return int(s, 2) if s and set(s) <= {"0", "1"} else None

    async def run(self):
        from cocotb.triggers import FallingEdge, ReadOnly
        from hostdrv import now_ps
        d = self.dut
        src, bit = self.pin
        while True:
            await FallingEdge(d.clk)
            await ReadOnly()
            if self.t0_ps is None:
                self.t0_ps = now_ps()
            v = (self._v(d.ui_in), self._v(d.uio_in), self._v(d.uo_out), self._v(d.uio_out), self._v(d.uio_oe),
                 self._v(d.rst_n))
            if v != self.prev:
                self.lines.append(calplan.pin_line(self.n, *v))
                self.prev = v
            x = v[0] if src == "ui_in" else v[2]
            self.live.sample(self.n, None if x is None else x >> bit & 1)
            self.n += 1

    def offset(self, origin_ps, period_ps):
        if origin_ps is None or self.t0_ps is None:
            return None
        num = self.t0_ps - period_ps // 2 - origin_ps
        if num % period_ps:
            raise ValueError(f"sample 0 at {self.t0_ps} ps is not half a period after a rising edge")
        return num // period_ps

    def write(self, path, origin_ps, period_ps, s_r):
        off = self.offset(origin_ps, period_ps)
        with open(path, "w") as f:
            f.write(calplan.pinlog_text(self.lines, self.n, off, s_r))
        return off


async def mon_from_edge0(dut, mon, origin):
    """docs/plans/w7-a2/gc/gci2c._mon_from_edge0 (copied): the pad monitor from edge 0 on"""
    from cocotb.triggers import RisingEdge
    from hostdrv import now_ps
    while origin.t_ps is None:
        await RisingEdge(dut.clk)
    await mon.run(now_ps)


def check_plan(plan):
    miss = PLAN_KEYS - set(plan)
    if miss:
        raise gcrtl.GcError(f"plan lacks {sorted(miss)}")
    if plan["clk"] != du.CLK_NS:
        raise gcrtl.GcError(f"plan clk {plan['clk']}: the D1 rows run at 25 ns")
    for a in plan["actions"]:
        if a.get("op") not in ("push", "pop") or not isinstance(a.get("at"), int) or a["at"] < 0:
            raise gcrtl.GcError(f"plan action {a}")


def host(run, peer, plan, st, ref):
    p = plan
    s_r = run.load(p["prefill"])
    clk = run.clk
    per = st["per"]
    start_ps = (s_r + du.FIRST_START_CYCLES) * clk * 1000
    run.h.s_run(gcrtl.start_task, peer.run(run.o.t_ps, start_ps))
    if ref is not None:
        run.h.s_run(gcrtl.start_task, ref.run(run.o.t_ps, start_ps))
    ev = [(a["at"], 0, i, a) for i, a in enumerate(p["actions"])]
    for k, at in enumerate(st["push_periods"]):
        if at is not None and st["tx_words"]:
            ev.append((du.FIRST_START_CYCLES + at * per, 1, k, {"op": "cmd", "k": k}))
    c_end = s_r + du.FIRST_START_CYCLES + st["run_end"] * per
    late, acts = [], []

    def offer(k):
        """the words of command k, in frames of up to 8, until taken, the patience is over or the run is"""
        left, frames = list(st["tx_words"][k]), 0
        c0 = run.now_cycle()
        while left:
            left = left[run.push(left):]
            frames += 1
            if left:
                now = run.now_cycle()
                if now > c0 + du.PUSH_PATIENCE * per or now > c_end or peer.done:
                    st["short"].append([k, len(left)])
                    break
                run.wait_cycle(now + RETRY * per)
        acts.append(["cmd", k, c0 - s_r, run.now_cycle() - s_r, frames, len(st["tx_words"][k]) - len(left)])

    for at, _, _, a in sorted(ev, key=lambda e: e[:3]):
        now = run.now_cycle()
        if now > s_r + at:
            late.append([at, now - s_r])
        run.wait_cycle(s_r + at)
        if a["op"] == "push":
            n = run.push(list(a["words"]))
            acts.append(["push", run.now_cycle() - s_r, n, len(a["words"])])
            if n != len(a["words"]):
                run.notes.append(f"push at {a['at']}: {n} of {len(a['words'])} words accepted")
        elif a["op"] == "pop":
            r = run.pop(int(a.get("n", 8)))
            acts.append(["pop", run.now_cycle() - s_r, r["eff_rx"]])
        else:
            k = a["k"]
            if k == 0 and ref is None and st["live"].first_rise is None:
                peer.end(du.NO_FIELD)                # no field at the first push time: the row is red, end it here
                break
            offer(k)
            while k + 1 < len(st["push_periods"]) and st["push_periods"][k + 1] is None:
                k += 1                               # queued: right behind its predecessor's words
                offer(k)
    bound = int(os.environ.get("D1_MAXCYC", "3000000")) - int(p["end_after"]) - 60000
    while not ((peer.done or peer.err) and (ref is None or ref.done or ref.err)):
        if run.now_cycle() > bound:
            raise gcrtl.GcError(f"the run did not end by cycle {bound} (bound +maxcyc - end_after - 60000)")
        run.wait_cycle(run.now_cycle() + 400)
    c_done = run.now_cycle()
    run.wait_cycle(c_done + int(p["end_after"]))
    reads = [[ra, run.hif.read(ra, 1)[0]] for ra in p["final_reads"]]
    fin = run.finish()
    rx_avail, tx_free = run.counts()
    return {"s_r": s_r, "late": late, "actions": acts, "peer_done_cycle": c_done, "final_reads": reads,
            "finish": fin, "counts": {"rx_avail": rx_avail, "tx_free": tx_free}}


@cocotb.test(timeout_time=int(os.environ.get("GC_TIMEOUT_S", "20000")) * 1000, timeout_unit="ms")
async def d1_run(dut):
    proto = os.environ["D1_PROTO"]
    use_ref = os.environ.get("D1_REF") == "1"
    plan = json.load(open(os.environ["D1_PLAN"]))
    if proto == "em4305":
        import em_spec as sp
    elif proto == "t55xx":
        import t55_spec as sp
    else:
        raise ValueError(f"D1_PROTO={proto!r}")
    row = sp.parse_row(os.environ["D1_ROW"])
    tl = sp.timeline(row)
    st = {"tx_words": [], "short": [], "push_periods": tl["push"], "run_end": tl["run_end"], "per": row["per"],
          "live": None}
    setup_error = None
    dut.pad_mode.value = 0                       # pads first: before the reset release (r4)
    dut.od_mask.value = 0
    dut.dflt.value = 0
    dut.ext_en.value = 0
    dut.ext_val_r.value = 0
    dut.peer_pull_r.value = 0
    dut.h_lo.value = 0
    peer = d1_refreader.RunEnd(sp, row)
    ref = None
    if use_ref:                                  # bench step hostcal: the monitor's own calibration (silent stub chip)
        ref = d1_refreader.RefReader(dut, proto, row)
    else:
        try:
            check_plan(plan)
            st["tx_words"] = [sp.tx_words(plan["tx_format"], row, c) for c in row["cmds"]]
        except Exception as e:  # noqa: BLE001 - a plan the bench cannot use is the run's result (rc)
            setup_error = f"plan: {type(e).__name__}: {e}"
    live = d1mon.Live(row["per"])
    st["live"] = live
    pad = ("ui_in", 0) if use_ref else ("uo_out", 4)
    rec = PinLog(dut, live, pad)
    cocotb.start_soon(rec.run())
    seed = int(os.environ.get("HOST_SEED", str(gcplan.GC_SEED)))
    clk = await hostdrv.use_clock(dut)
    print(f"HOSTCLOCK clk_ps={clk} T_ns={clk / 1000:.1f} D_spi={delays.D_SPI}", flush=True)
    d = delays.draw(seed)
    hp = delays.params("good", d, "on")
    print(delays.describe(hp, seed), flush=True)
    h = Host(dut, hp, seed)
    h.apply_params()
    o = gcrtl.Origin(dut)
    cocotb.start_soon(o.run())
    mon = padmon.PadMonitor(dut, 0, 0, proto)
    cocotb.start_soon(mon_from_edge0(dut, mon, o))
    run = gcrtl.Run(h, plan, o)
    res = {"run": row["key"], "proto": proto, "row": row["line"], "plan_name": plan.get("plan"), "seed": seed,
           "complete": False, "error": None}
    w0 = time.time()

    def body(hh):
        if setup_error:
            raise gcrtl.GcError(setup_error)
        check_plan(plan)
        return host(run, peer, plan, st, ref)
    try:
        res["info"] = await hostdrv.bridge(body)(h)
        res["finish"] = res["info"]["finish"]
        res["counts"] = res["info"]["counts"]
        res["complete"] = True
    except Exception as e:  # noqa: BLE001 - every failure is the run's result (rc), never a pass
        import traceback
        res["error"] = f"{type(e).__name__}: {e}"
        res["traceback"] = traceback.format_exc()[-3000:]
    s_r = getattr(run, "s_r", None)
    pr = peer.report()
    try:
        pr["mon"] = live.report(rec.offset(o.t_ps, clk), "ui_in_0" if use_ref else d1mon.COIL)
    except Exception as e:  # noqa: BLE001
        pr["error"] = pr["error"] or f"monitor: {type(e).__name__}: {e}"
    res.update({"origin_ps": o.t_ps, "origin_tb_cyc": o.cyc, "s_r": s_r, "pushes": run.pushes, "pops": run.pops,
                "poplog": run.poplog, "notes": run.notes, "frames": len(h.frames), "peer": pr,
                "padmon": {"checks": mon.checks, "errors": mon.errors}, "wall_s": round(time.time() - w0, 1),
                "tx_words": st["tx_words"], "short": st["short"], "timeline": tl, "ended_early": pr.get("ended_early"),
                "refdev": ref.report() if ref is not None else None})
    out = os.environ["D1_OUT"]
    try:
        res["pins_off"] = rec.write(os.path.join(out, "pins.txt"), o.t_ps, clk, s_r)
    except Exception as e:  # noqa: BLE001
        res["error"] = res["error"] or f"pins: {type(e).__name__}: {e}"
        res["complete"] = False
    with open(os.path.join(out, "result.json"), "w") as f:
        json.dump(res, f, indent=1, default=str)
    line = (f"D1SIM run={row['key']} proto={proto} complete={res['complete']} s_r={s_r} frames={res['frames']} "
            f"pops={len(run.pops)} peer_done={pr['done']} edges={(pr.get('mon') or {}).get('edges')} "
            f"short={len(st['short'])} ended_early={'yes' if pr.get('ended_early') else 'no'} wall_s={res['wall_s']}"
            + (f" error={res['error'][:300]}" if res["error"] else "")
            + (f" peer_error={pr['error'][:300]}" if pr.get("error") else ""))
    print(line, flush=True)
    dut._log.info(line)

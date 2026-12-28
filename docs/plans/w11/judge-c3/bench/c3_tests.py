"""W11-JUDGE-C3 bench: cocotb test module of test/host/tb_host.v (unchanged; PROFILE.md 2.6-2.8, 3.6-3.7). One test,
c3_run: one row (C3_ROW, a line of lists/*.txt) of protocol C3_PROTO (can | ws2812) with its plan (C3_PLAN, the
firmware author's JSON) into C3_OUT: result.json, pins.txt (the r4 pin log with the start mark), and the pin dump
pins.vcd (+dumpvcd). Copied from docs/plans/w11/judge-c2/bench/c2_tests.py (W11-JUDGE-C2), peers replaced.

The host is the good A.2.4 host of seed gcplan.GC_SEED at T = the run's clock period, through gcrtl.Run of the W7-A2
G-C bench (unchanged): bring-up, WPROG, WCFG unit 0 (cfg_bursts), WCFG unit 3 (chip_cfg), WREG (regs), HIF_CRC check,
prefill, START. Then, in time order, the plan's timed actions (push / pop at START + at cycles) and, for CAN, the
row's frames: the TX FIFO words of frame k, built here from the row through the plan's tx_format (can_spec.tx_words;
the plan carries no frame), pushed at peer time 0 + can_spec.push_bits bit times and repeated until the FIFO took
every word or cs.PATIENCE_BITS bit times passed (then the rest is dropped and recorded in 'short'). The host never
reads what the chip says to decide what to send. Then the wait for the peer's end, end_after cycles, the final reads
and gcrtl.Run.finish (FLAGS, RX drain, CHIP_STAT, HIF_ERR) and one count snapshot.

Pads (tb_host pad_mode 0, set at time 0, before the reset release):
  can     uio[0] the bus, open drain with a pull-up (od_mask 0x01); the receiver (can_peer.CanRx) pulls through
          peer_pull_r[0]; with C3_REFTX=1 (bench step hostcal, silent stub chip) the reference transmitter
          (can_peer.RefTx) pulls there too and the bench pushes no frame
  ws2812  DIN = ui_in[0] (h_lo[0], 0 at time 0), driven by the controller (ws_ctrl.WsCtrl); DOUT = uo_out[4] is read
          by the judge only
The pad monitor (padmon, unchanged) from edge 0 on. The peer starts 2,000 cycles after START (PROFILE 1). The pin log
(cal_tests.PinLog's rule, copied) is what autonomy.py reads."""
import json
import os
import sys
import time

import cocotb

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("HOST_REPO", os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", "..")))
for _d in (os.path.join(REPO, "docs", "plans", "w7-a2", "gc"), os.path.join(REPO, "test", "judges", "tc_c3"),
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

FIRST_START_CYCLES = 2000          # PROFILE 1
PLAN_KEYS = {"plan", "clk", "words", "cfg_bursts", "chip_cfg", "regs", "prefill", "actions", "end_after",
             "final_reads", "rx_format"}


class PinLog:
    """tools/gd/tests/cal/cal_tests.PinLog (copied, not imported, so that no second cocotb test is collected)"""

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
                self.lines.append(calplan.pin_line(self.n, *v))
                self.prev = v
            self.n += 1

    def write(self, path, origin_ps, period_ps, s_r):
        off = None
        if origin_ps is not None and self.t0_ps is not None:
            num = self.t0_ps - period_ps // 2 - origin_ps
            if num % period_ps:
                raise ValueError(f"sample 0 at {self.t0_ps} ps is not half a period after a rising edge")
            off = num // period_ps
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


def check_plan(plan, need_tx):
    miss = (PLAN_KEYS | ({"tx_format"} if need_tx else set())) - set(plan)
    if miss:
        raise gcrtl.GcError(f"plan lacks {sorted(miss)}")
    if plan["clk"] != 25:
        raise gcrtl.GcError(f"plan clk {plan['clk']}: the C3 rows run at 25 ns")
    for a in plan["actions"]:
        if a.get("op") not in ("push", "pop") or not isinstance(a.get("at"), int) or a["at"] < 0:
            raise gcrtl.GcError(f"plan action {a}")


def host(run, peer, plan, st, reftx):
    p = plan
    s_r = run.load(p["prefill"])
    clk = run.clk
    start_ps = (s_r + FIRST_START_CYCLES) * clk * 1000
    run.h.s_run(gcrtl.start_task, peer.run(run.o.t_ps, start_ps))
    if reftx is not None:
        run.h.s_run(gcrtl.start_task, reftx.run(run.o.t_ps, start_ps))
    ev = [(a["at"], 0, i, a) for i, a in enumerate(p["actions"])]
    for k, (at, words) in enumerate(st["frame_pushes"]):
        ev.append((FIRST_START_CYCLES + at, 1, k, {"op": "frame", "k": k, "words": words}))
    late, acts = [], []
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
            left, frames = list(a["words"]), 0
            if peer.done:                         # the row ended at a patience of the peer: nothing more is sent
                acts.append(["frame", a["k"], "not pushed: the peer is done"])
                continue
            while left:
                left = left[run.push(left):]
                frames += 1
                if left and (run.now_cycle() > s_r + at + st["patience_cyc"] or peer.done):
                    st["short"].append([a["k"], len(left)])
                    break
            acts.append(["frame", a["k"], run.now_cycle() - s_r, frames, len(a["words"]) - len(left)])
    bound = int(os.environ.get("C3_MAXCYC", "3000000")) - int(p["end_after"]) - 60000
    while not ((peer.done or peer.err) and (reftx is None or reftx.done or reftx.err)):
        if run.now_cycle() > bound:
            raise gcrtl.GcError(f"the peer did not finish by cycle {bound} (bound +maxcyc - end_after - 60000)")
        run.wait_cycle(run.now_cycle() + 400)
    c_done = run.now_cycle()
    run.wait_cycle(c_done + int(p["end_after"]))
    reads = [[ra, run.hif.read(ra, 1)[0]] for ra in p["final_reads"]]
    fin = run.finish()
    rx_avail, tx_free = run.counts()
    return {"s_r": s_r, "late": late, "actions": acts, "peer_done_cycle": c_done, "final_reads": reads,
            "finish": fin, "counts": {"rx_avail": rx_avail, "tx_free": tx_free}}


@cocotb.test(timeout_time=int(os.environ.get("GC_TIMEOUT_S", "20000")) * 1000, timeout_unit="ms")
async def c3_run(dut):
    proto = os.environ["C3_PROTO"]
    use_ref = os.environ.get("C3_REFTX") == "1"
    plan = json.load(open(os.environ["C3_PLAN"]))
    st = {"tx_words": [], "short": [], "frame_pushes": [], "patience_cyc": 0}
    setup_error = None
    if proto == "can":
        import can_peer
        import can_spec as sp
        od = can_peer.OD_MASK
    elif proto == "ws2812":
        import ws_ctrl
        import ws_spec as sp
        od = 0
    else:
        raise ValueError(f"C3_PROTO={proto!r}")
    row = sp.parse_row(os.environ["C3_ROW"])
    dut.pad_mode.value = 0                       # pads first: before the reset release (r4)
    dut.od_mask.value = od
    dut.dflt.value = 0
    dut.ext_en.value = 0
    dut.ext_val_r.value = 0
    dut.peer_pull_r.value = 0
    dut.h_lo.value = 0
    reftx = None
    if proto == "can":
        shim = can_peer.PadShim(dut)
        peer = can_peer.CanRx(dut, shim, row)
        cocotb.start_soon(peer.monitor())
        if use_ref:                              # bench step hostcal: the receiver's own calibration (silent stub chip)
            reftx = can_peer.RefTx(dut, shim, row)
        else:
            try:
                check_plan(plan, True)
                st["tx_words"] = [sp.tx_words(plan["tx_format"], f["id"], f["data"]) for f in row["frames"]]
                cyc_bit = row["bit"] // plan["clk"]
                st["frame_pushes"] = [(b * cyc_bit, w) for b, w in zip(sp.push_bits(row), st["tx_words"])]
                st["patience_cyc"] = sp.PATIENCE_BITS * cyc_bit
            except Exception as e:  # noqa: BLE001 - a plan the bench cannot use is the run's result (rc)
                setup_error = f"plan: {type(e).__name__}: {e}"
    else:
        peer = ws_ctrl.WsCtrl(dut, row)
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
    o = gcrtl.Origin(dut)
    cocotb.start_soon(o.run())
    mon = padmon.PadMonitor(dut, od, 0, proto)
    cocotb.start_soon(mon_from_edge0(dut, mon, o))
    run = gcrtl.Run(h, plan, o)
    res = {"run": row["key"], "proto": proto, "row": row["line"], "plan_name": plan.get("plan"), "seed": seed,
           "complete": False, "error": None}
    w0 = time.time()

    def body(hh):
        if setup_error:
            raise gcrtl.GcError(setup_error)
        check_plan(plan, False)
        return host(run, peer, plan, st, reftx)
    try:
        res["info"] = await hostdrv.bridge(body)(h)
        res["finish"] = res["info"]["finish"]
        res["complete"] = True
    except Exception as e:  # noqa: BLE001 - every failure is the run's result (rc), never a pass
        import traceback
        res["error"] = f"{type(e).__name__}: {e}"
        res["traceback"] = traceback.format_exc()[-3000:]
    s_r = getattr(run, "s_r", None)
    res.update({"origin_ps": o.t_ps, "origin_tb_cyc": o.cyc, "s_r": s_r, "pushes": run.pushes, "pops": run.pops,
                "poplog": run.poplog, "notes": run.notes, "frames": len(h.frames), "peer": peer.report(),
                "padmon": {"checks": mon.checks, "errors": mon.errors}, "wall_s": round(time.time() - w0, 1),
                "tx_words": st["tx_words"], "short": st["short"],
                "refdev": reftx.report() if reftx is not None else None})
    out = os.environ["C3_OUT"]
    try:
        res["pins_off"] = rec.write(os.path.join(out, "pins.txt"), o.t_ps, clk, s_r)
    except Exception as e:  # noqa: BLE001
        res["error"] = res["error"] or f"pins: {type(e).__name__}: {e}"
        res["complete"] = False
    with open(os.path.join(out, "result.json"), "w") as f:
        json.dump(res, f, indent=1, default=str)
    pr = res["peer"]
    line = (f"C3SIM run={row['key']} proto={proto} complete={res['complete']} s_r={s_r} frames={res['frames']} "
            f"pops={len(run.pops)} peer_done={pr['done']} stopped={pr.get('stopped')} wall_s={res['wall_s']}"
            + (f" error={res['error'][:300]}" if res["error"] else "")
            + (f" peer_error={pr['error'][:300]}" if pr.get("error") else ""))
    print(line, flush=True)
    dut._log.info(line)

"""W11-JUDGE-C2 bench: cocotb test module of test/host/tb_host.v (unchanged; role 壬; PROFILE.md §2.6-§2.7,
§3.6-§3.7). One test, c2_run: one row (C2_ROW, a line of lists/*.txt) of protocol C2_PROTO (ps2 | mdio) with its plan
(C2_PLAN, the firmware author's JSON) into C2_OUT: result.json, pins.txt (the r4 pin log with the start mark), and the
pin dump pins.vcd (+dumpvcd). Copied from docs/plans/w11/judge-smbus/bench/smbus_tests.py (W11-J), peer replaced.

The host is the good A.2.4 host of seed gcplan.GC_SEED at T = the run's clock period, through gcrtl.Run of the W7-A2
G-C bench (unchanged): bring-up, WPROG, WCFG unit 0 (cfg_bursts), WCFG unit 3 (chip_cfg), WREG (regs), HIF_CRC check,
prefill, START. Then the plan's timed actions (push / pop at START + at cycles; the host never reads what the chip
says to decide what to send), the wait for the peer's end, end_after cycles, the final reads and gcrtl.Run.finish
(FLAGS, RX drain, CHIP_STAT, HIF_ERR) and one count snapshot.

Pads (tb_host pad_mode 0, set at time 0, before the reset release):
  ps2   uio[0] PS2_CLK and uio[1] PS2_DATA open drain with pull-ups (od_mask 0x03); the host (ps2_host.Ps2Host) pulls
        through peer_pull_r; with --inh0 it holds CLK low from time 0
  mdio  MDC = ui_in[0] (h_lo[0], 0 at time 0); MDIO = uio[2] push-pull pad model, dflt bit 2 = 1 (the pull-up level);
        the STA (mdio_sta.MdioSta) drives through ext_en[2] / ext_val_r[2]
The pad monitor (padmon, unchanged) from edge 0 on. The peer starts 2,000 cycles after START (PROFILE §1). The pin log
(cal_tests.PinLog's rule, copied) is what autonomy.py reads."""
import json
import os
import sys
import time

import cocotb

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("HOST_REPO", os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", "..")))
for _d in (os.path.join(REPO, "docs", "plans", "w7-a2", "gc"), os.path.join(REPO, "test", "judges", "tc_c2"),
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

FIRST_START_CYCLES = 2000          # PROFILE §1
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


def check_plan(plan):
    miss = PLAN_KEYS - set(plan)
    if miss:
        raise gcrtl.GcError(f"plan lacks {sorted(miss)}")
    if plan["clk"] != 25:
        raise gcrtl.GcError(f"plan clk {plan['clk']}: the C2 rows run at 25 ns")
    for a in plan["actions"]:
        if a.get("op") not in ("push", "pop") or not isinstance(a.get("at"), int) or a["at"] < 0:
            raise gcrtl.GcError(f"plan action {a}")


def host(run, peer, plan):
    p = plan
    check_plan(p)
    s_r = run.load(p["prefill"])
    clk = run.clk
    run.h.s_run(gcrtl.start_task, peer.run(run.o.t_ps, (s_r + FIRST_START_CYCLES) * clk * 1000))
    late, acts = [], []
    for a in sorted(p["actions"], key=lambda x: x["at"]):
        now = run.now_cycle()
        if now > s_r + a["at"]:
            late.append([a["at"], now - s_r])
        run.wait_cycle(s_r + a["at"])
        if a["op"] == "push":
            n = run.push(list(a["words"]))
            acts.append(["push", run.now_cycle() - s_r, n, len(a["words"])])
            if n != len(a["words"]):
                run.notes.append(f"push at {a['at']}: {n} of {len(a['words'])} words accepted")
        else:
            r = run.pop(int(a.get("n", 8)))
            acts.append(["pop", run.now_cycle() - s_r, r["eff_rx"]])
    bound = int(os.environ.get("C2_MAXCYC", "3000000")) - int(p["end_after"]) - 60000
    while not (peer.done or peer.err):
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
async def c2_run(dut):
    proto = os.environ["C2_PROTO"]
    if proto == "ps2":
        import ps2_host
        import ps2_spec as sp
        od, dflt = ps2_host.OD_MASK, 0
    elif proto == "mdio":
        import mdio_sta
        import mdio_spec as sp
        od, dflt = 0, 1 << mdio_sta.MDIO_J
    else:
        raise ValueError(f"C2_PROTO={proto!r}")
    row = sp.parse_row(os.environ["C2_ROW"])
    dut.pad_mode.value = 0                       # pads first: before the reset release (r4)
    dut.od_mask.value = od
    dut.dflt.value = dflt
    dut.ext_en.value = 0
    dut.ext_val_r.value = 0
    dut.peer_pull_r.value = 0
    dut.h_lo.value = 0
    if proto == "ps2":
        shim = ps2_host.PadShim(dut)
        peer = ps2_host.Ps2Host(dut, shim, row)
        if row["inh0_us"]:
            peer.pull_clk(True)                  # --inh0: CLK held low from time 0
        refdev = ps2_host.RefDevice(dut, shim) if os.environ.get("C2_REFDEV") == "1" else None
        if refdev is not None:                   # bench step hostcal: the host's own calibration (silent stub chip)
            cocotb.start_soon(refdev.run())
    else:
        peer = mdio_sta.MdioSta(dut, row)
        refdev = None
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
    plan = json.load(open(os.environ["C2_PLAN"]))
    o = gcrtl.Origin(dut)
    cocotb.start_soon(o.run())
    mon = padmon.PadMonitor(dut, od, 0, proto)
    cocotb.start_soon(mon_from_edge0(dut, mon, o))
    run = gcrtl.Run(h, plan, o)
    res = {"run": row["key"], "proto": proto, "row": row["line"], "plan_name": plan.get("plan"), "seed": seed,
           "complete": False, "error": None}
    w0 = time.time()

    def body(hh):
        return host(run, peer, plan)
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
                "refdev": refdev.report() if refdev is not None else None})
    out = os.environ["C2_OUT"]
    try:
        res["pins_off"] = rec.write(os.path.join(out, "pins.txt"), o.t_ps, clk, s_r)
    except Exception as e:  # noqa: BLE001
        res["error"] = res["error"] or f"pins: {type(e).__name__}: {e}"
        res["complete"] = False
    with open(os.path.join(out, "result.json"), "w") as f:
        json.dump(res, f, indent=1, default=str)
    pr = res["peer"]
    line = (f"C2SIM run={row['key']} proto={proto} complete={res['complete']} s_r={s_r} frames={res['frames']} "
            f"pops={len(run.pops)} peer_done={pr['done']} stopped={pr.get('stopped')} wall_s={res['wall_s']}"
            + (f" error={res['error'][:300]}" if res["error"] else "")
            + (f" peer_error={pr['error'][:300]}" if pr.get("error") else ""))
    print(line, flush=True)
    dut._log.info(line)

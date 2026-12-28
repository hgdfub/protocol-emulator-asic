"""W11-JUDGE-C4 bench: cocotb test module of test/host/tb_host.v (unchanged; PROFILE.md §1.1, §2.6, §3.6, §4). One
test, c4_run: one row (C4_ROW, a line of lists/*.txt) of protocol C4_PROTO (jtag | swd) with its plan (C4_PLAN, the
firmware author's JSON) into C4_OUT: result.json, pins.txt (the r4 pin log with the start mark), and the pin dump
pins.vcd (+dumpvcd). Copied from docs/plans/w11/judge-c2/bench/c2_tests.py (W11-JUDGE-C2), peers replaced and the
optional further cores of the plan added.

The host is the good A.2.4 host of seed gcplan.GC_SEED at T = the run's clock period, through gcrtl.Run of the W7-A2
G-C bench (unchanged): bring-up, WPROG, WCFG unit 0 (cfg_bursts), WCFG unit 3 (chip_cfg), WREG (regs), HIF_CRC check,
prefill, START. A plan with "cores" (PROFILE §1.1) is loaded by load_cores below: the same steps, then WPROG / WCFG /
WREG of each further core in list order, one HIF_CRC check over every program word written, the prefill, START of
the further cores in list order and START of core 0 last (the start mark s_r). Then the plan's timed actions (pop;
a push is executed too and failed by the judge's column hyg, PROFILE §1.2), the wait for the peer's end, end_after
cycles, the final reads and gcrtl.Run.finish (FLAGS, RX drain, CHIP_STAT, HIF_ERR), the FLAGS of the further cores
and one count snapshot. The host never reads what the chip says to decide what to send.

Pads (tb_host pad_mode 0, set at time 0, before the reset release; od_mask 0: push-pull pad models):
  jtag  TCK, TMS, TDI = ui_in[0..2] (h_lo[2:0], 0 at time 0); TDO = uio[0], dflt bit 0 = 1 (the pull level); the
        probe (jtag_probe.JtagProbe) never drives it
  swd   SWCLK = ui_in[3] (h_lo[3], 0 at time 0); SWDIO = uio[1], dflt bit 1 = 1 (the pull-up level); the host
        (swd_host.SwdHost) drives through ext_en[1] / ext_val_r[1]
C4_REFDEV=1 (bench step hostcal, with the silent stub plan): the bench-side reference device (jtag_probe.RefTap /
swd_host.RefTarget) answers on the pad in the chip's place; its record goes into result.json ("refdev").
The pad monitor (padmon, unchanged) from edge 0 on. The peer starts 2,000 cycles after START (PROFILE §1). The pin
log (cal_tests.PinLog's rule, copied) is what autonomy.py reads."""
import json
import os
import sys
import time

import cocotb

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("HOST_REPO", os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", "..")))
for _d in (os.path.join(REPO, "docs", "plans", "w7-a2", "gc"), os.path.join(REPO, "test", "judges", "tc_c4"),
           os.path.join(REPO, "tools", "gd", "tests", "cal")):
    if _d not in sys.path:
        sys.path.insert(0, _d)
import gcplan  # noqa: E402
import gcrtl  # noqa: E402  (puts fw/host, test/host, test/proto_model, test/judges on sys.path)
import calplan  # noqa: E402
import delays  # noqa: E402
import hostdrv  # noqa: E402
import hostif  # noqa: E402
import h0  # noqa: E402
import padmon  # noqa: E402
import c4bench  # noqa: E402
from hostdrv import Host  # noqa: E402

FIRST_START_CYCLES = 2000          # PROFILE §1
PLAN_KEYS = {"plan", "clk", "words", "cfg_bursts", "chip_cfg", "regs", "prefill", "actions", "final_reads",
             "rx_format"}
END_AFTER = 4000                   # PROFILE §1.1: the default of the plan's end_after
CORE_KEYS = {"core", "words", "cfg_bursts", "regs"}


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


async def ref_from_edge0(dut, refdev, origin):
    """the reference device from edge 0 on (its record is timed from edge 0)"""
    from cocotb.triggers import RisingEdge
    while origin.t_ps is None:
        await RisingEdge(dut.clk)
    await refdev.run()


def check_plan(plan):
    miss = PLAN_KEYS - set(plan)
    if miss:
        raise gcrtl.GcError(f"plan lacks {sorted(miss)}")
    if plan["clk"] != 25:
        raise gcrtl.GcError(f"plan clk {plan['clk']}: the C4 rows run at 25 ns")
    for a in plan["actions"]:
        if a.get("op") not in ("push", "pop") or not isinstance(a.get("at"), int) or a["at"] < 0:
            raise gcrtl.GcError(f"plan action {a}")
    ea = plan.setdefault("end_after", END_AFTER)
    if not isinstance(ea, int) or isinstance(ea, bool) or not 0 <= ea <= 200000:
        raise gcrtl.GcError(f"plan end_after {ea!r} (cycles, 0 to 200,000; default {END_AFTER})")
    seen = {0}
    for c in plan.get("cores") or []:
        if not isinstance(c, dict) or CORE_KEYS - set(c):
            raise gcrtl.GcError(f"plan cores entry needs {sorted(CORE_KEYS)}: {str(c)[:120]}")
        if c["core"] not in (1, 2) or c["core"] in seen:
            raise gcrtl.GcError(f"plan cores entry: core {c['core']} (1 or 2, each once)")
        seen.add(c["core"])


def load_cores(run, plan):
    """gcrtl.Run.load (copied) with the further cores of PROFILE §1.1; -> s_r, the START cycle of core 0"""
    p, h = plan, run.h
    extra = p.get("cores") or []
    h0.bringup(h)                                # A.13.1 steps 2-3: reset, NOP until S.BUSY = 0
    hif = run.hif = gcrtl.LogIf(h)
    if run.o.t_ps is None:
        raise gcrtl.GcError("no reset-synchronizer release seen")
    hif.hifclr(0x9F)
    crc = 0xFFFF
    for core, c in [(0, p)] + [(c["core"], c) for c in extra]:
        hif.wprog(core, 0, c["words"])
        for j, w in enumerate(c["words"]):
            crc = hostif.crc16([core, j, w >> 8, w & 0xFF], crc)
        for a, vs in c["cfg_bursts"]:
            hif.wcfg(core, a, vs)
        if core == 0:
            for a, vs in p["chip_cfg"]:
                hif.wcfg(3, a, vs)
        for idx, v in c["regs"]:
            hif.wreg(core, idx, v)
    got = hif.read(gcrtl.RA_HIF_CRC, 1)[0]
    if got != crc:
        raise gcrtl.GcError(f"HIF_CRC 0x{got:04X} after loading {1 + len(extra)} cores, 0x{crc:04X} expected (A.10.2)")
    left = list(p["prefill"])
    for _ in range(4):
        if not left:
            break
        left = left[run.push(left, 0):]
    if left:
        raise gcrtl.GcError(f"prefill: {len(left)} words not accepted")
    for c in extra:
        hif.ctrl(c["core"], hostif.START)
    hif.ctrl(0, hostif.START)
    run.s_r = run.frame_action(len(h.frames) - 1, 24)
    return run.s_r


def host(run, peer, plan):
    p = plan
    check_plan(p)
    extra = [c["core"] for c in p.get("cores") or []]
    s_r = load_cores(run, p) if extra else run.load(p["prefill"])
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
    bound = int(os.environ.get("C4_MAXCYC", "3000000")) - int(p["end_after"]) - 60000
    while not (peer.done or peer.err):
        if run.now_cycle() > bound:
            raise gcrtl.GcError(f"the peer did not finish by cycle {bound} (bound +maxcyc - end_after - 60000)")
        run.wait_cycle(run.now_cycle() + 400)
    c_done = run.now_cycle()
    run.wait_cycle(c_done + int(p["end_after"]))
    reads = [[ra, run.hif.read(ra, 1)[0]] for ra in p["final_reads"]]
    fin = run.finish()
    fin["cores"] = {str(c): run.hif.read(gcrtl.RA_FLAGS0 + 0x10 * c, 1)[0] for c in extra}
    rx_avail, tx_free = run.counts()
    return {"s_r": s_r, "late": late, "actions": acts, "peer_done_cycle": c_done, "final_reads": reads,
            "finish": fin, "counts": {"rx_avail": rx_avail, "tx_free": tx_free}, "cores": [0] + extra}


@cocotb.test(timeout_time=int(os.environ.get("GC_TIMEOUT_S", "20000")) * 1000, timeout_unit="ms")
async def c4_run(dut):
    proto = os.environ["C4_PROTO"]
    if proto == "jtag":
        import jtag_probe
        import jtag_spec as sp
        dflt = 1 << jtag_probe.TDO_J
    elif proto == "swd":
        import swd_host
        import swd_spec as sp
        dflt = 1 << swd_host.SWDIO_J
    else:
        raise ValueError(f"C4_PROTO={proto!r}")
    row = sp.parse_row(os.environ["C4_ROW"])
    dut.pad_mode.value = 0                       # pads first: before the reset release (r4)
    dut.od_mask.value = 0
    dut.dflt.value = dflt
    dut.ext_en.value = 0
    dut.ext_val_r.value = 0
    dut.peer_pull_r.value = 0
    dut.h_lo.value = 0
    o = gcrtl.Origin(dut)
    shim = c4bench.PadShim(dut)
    want_ref = os.environ.get("C4_REFDEV") == "1"
    if proto == "jtag":
        peer = jtag_probe.JtagProbe(dut, row)
        refdev = jtag_probe.RefTap(dut, shim, o) if want_ref else None
    else:
        peer = swd_host.SwdHost(dut, shim, row)
        refdev = swd_host.RefTarget(dut, shim, o) if want_ref else None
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
    plan = json.load(open(os.environ["C4_PLAN"]))
    cocotb.start_soon(o.run())
    mon = padmon.PadMonitor(dut, 0, 0, proto)
    cocotb.start_soon(mon_from_edge0(dut, mon, o))
    if refdev is not None:                       # bench step hostcal: the peer's own calibration (silent stub chip)
        cocotb.start_soon(ref_from_edge0(dut, refdev, o))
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
    out = os.environ["C4_OUT"]
    try:
        res["pins_off"] = rec.write(os.path.join(out, "pins.txt"), o.t_ps, clk, s_r)
    except Exception as e:  # noqa: BLE001
        res["error"] = res["error"] or f"pins: {type(e).__name__}: {e}"
        res["complete"] = False
    with open(os.path.join(out, "result.json"), "w") as f:
        json.dump(res, f, indent=1, default=str)
    pr = res["peer"]
    line = (f"C4SIM run={row['key']} proto={proto} complete={res['complete']} s_r={s_r} frames={res['frames']} "
            f"pops={len(run.pops)} peer_done={pr['done']} cycles={pr.get('cycles')} refdev={int(refdev is not None)} "
            f"wall_s={res['wall_s']}"
            + (f" error={res['error'][:300]}" if res["error"] else "")
            + (f" peer_error={pr['error'][:300]}" if pr.get("error") else ""))
    print(line, flush=True)
    dut._log.info(line)

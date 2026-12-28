"""W11-J SSI cocotb test module of test/host/tb_host.v (role 卯; docs/plans/w11/judge-ssi/PROFILE.md §3, §5, §7).
One test, ssi_run: one SSI row on the chip from a firmware plan (SSI_PLAN = the provider's plan.json, schema
gd-ssi-plan/1, checked by test/judges/gd_ssi/ssiplan.py before anything runs) and the row (SSI_ROW of
SSI_ROWS = lists/rows.json); writes SSI_OUT/result.json, SSI_OUT/pins.txt (the r4 pin log with the start mark) and
the pin dump (+dumpvcd, run-ssi.sh).

Bench (tb_host unchanged): pad_mode 0, od_mask 0, dflt 0, ext_en 0 (no uio pad is driven from outside); h_lo = 1
from time 0 (CLOCK idles high, ui_in[4:1] = 0). The host's reset (test/host/hostdrv.Host.reset, A.13.1 step 2) writes
h_lo = 0 with rst_n = 0; clock_idle_high puts CLOCK back to 1 at the next falling clock edge, still in reset, so the
master's clock idles high before rst_n rises (r4, GD-FROZEN §3.1) and from edge 0 on. The host is the good A.2.4 host of seed
gcplan.GC_SEED at T = the clock period, through gcrtl.Run of the W7-A2 G-C bench (unchanged): bring-up, HIFCLR,
WPROG core 0, cfg_bursts, chip_cfg, regs, HIF_CRC check, prefill, START (= s_r, the start mark S). Then the master
(test/judges/gd_ssi/ssipeer.SsiMaster: cocotbext-spi SpiMaster) runs the row's schedule from S; the host makes the
plan's pushes at S + at cycles (every word must be accepted); at S + end_ns the plan's reads, then gcrtl.Run.finish
(FLAGS, drain of the RX FIFO, CHIP_STAT, HIF_ERR). The pin log is calplan's (tools/gd/tests/cal), sampled in
ReadOnly after every falling clock edge as tools/gd/tests/cal/cal_tests.PinLog (copied, so that no second cocotb
test is collected)."""
import json
import os
import sys
import time

import cocotb

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("HOST_REPO", os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", "..")))
for _d in (os.path.join(REPO, "test", "judges", "gd_ssi"), os.path.join(REPO, "tools", "gd", "tests", "cal"),
           os.path.join(REPO, "docs", "plans", "w7-a2", "gc")):
    if _d not in sys.path:
        sys.path.insert(0, _d)
import calplan as cp  # noqa: E402  (W9-GD, unchanged)
import gcplan  # noqa: E402
import gcrtl  # noqa: E402  (puts fw/host, test/host, test/proto_model on sys.path)
import delays  # noqa: E402
import hostdrv  # noqa: E402
from hostdrv import Host  # noqa: E402
import ssiplan  # noqa: E402
import ssirows  # noqa: E402
import ssipeer  # noqa: E402


class PinLog:
    """tools/gd/tests/cal/cal_tests.PinLog (W9-GD), copied"""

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


async def clock_idle_high(dut, state):
    """once: after the host's reset writes h_lo = 0, put CLOCK (h_lo[0]) back to 1 at the next falling clock edge while
    rst_n is still 0 (state: raised_ps, or error)"""
    from cocotb.triggers import FallingEdge
    from hostdrv import now_ps
    try:
        while True:
            await dut.h_lo.value_change
            if int(dut.h_lo.value) & 1 == 0:
                break
        await FallingEdge(dut.clk)
        if str(dut.rst_n.value) != "0":
            raise RuntimeError(f"h_lo went low at {now_ps()} ps outside the reset")
        dut.h_lo.value = 1
        state["raised_ps"] = now_ps()
    except Exception as e:  # noqa: BLE001 - reported as the run's error
        state["error"] = f"{type(e).__name__}: {e}"


def host(run, dut, row, peer, idle):
    p = run.plan
    s_r = run.load(p["prefill"])
    if idle.get("error") or idle.get("raised_ps") is None:
        raise gcrtl.GcError(f"CLOCK idle level: {idle.get('error') or 'not put back to 1 after the reset'}")
    s_ns = s_r * run.clk
    f1 = [fr["F"][0] for fr in ssirows.frames(row, s_ns)]
    if run.now_ps() - run.o.t_ps >= (f1[0] - ssipeer.T_NS) * 1000:
        raise gcrtl.GcError(f"START at cycle {s_r}: the host returned at {run.now_ps() - run.o.t_ps} ps, after the "
                            f"master's first write time {(f1[0] - ssipeer.T_NS) * 1000} ps")
    run.h.s_run(gcrtl.start_task, peer.run(run.o.t_ps, f1))
    info = {"s_r": s_r, "s_ns": s_ns, "f1_ns": f1, "pushed": [], "late": []}
    for at, ws in p["pushes"]:
        now = run.now_cycle()
        if now > s_r + at:
            info["late"].append([at, now - s_r])
        run.wait_cycle(s_r + at)
        n = run.push(ws)
        if n != len(ws):
            raise gcrtl.GcError(f"push at S + {at}: {n} of {len(ws)} words accepted")
        info["pushed"].append([run.now_cycle() - s_r, n])
    end = s_r + row["end_ns"] // run.clk
    if run.now_cycle() > end:
        raise gcrtl.GcError(f"the pushes ran past the run end (cycle {run.now_cycle()} > {end})")
    run.wait_cycle(end)
    info["end"] = end
    info["reads"] = [[ra, n, run.hif.read(ra, n)] for ra, n in p["reads"]]
    info["finish"] = run.finish()
    if peer.error or not peer.done:
        raise gcrtl.GcError(f"master: {peer.error or 'not finished by the run end'} ({len(peer.rx)}/{len(f1)} frames)")
    info["peer_rx"] = list(peer.rx)
    info["peer_writes_ps"] = list(peer.writes_ps)
    return info


@cocotb.test(timeout_time=int(os.environ.get("GC_TIMEOUT_S", "20000")) * 1000, timeout_unit="ms")
async def ssi_run(dut):
    dut.h_lo.value = 1                             # CLOCK idles high from time 0, before rst_n rises (r4)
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
    rid = os.environ["SSI_ROW"]
    row = ssirows.load(os.environ["SSI_ROWS"])[rid]
    plan = json.load(open(os.environ["SSI_PLAN"]))
    res = {"row": rid, "proto": "ssi", "seed": seed, "complete": False, "error": None}
    bad = ssiplan.validate(plan, rid)
    o = gcrtl.Origin(dut)
    cocotb.start_soon(o.run())
    dut.pad_mode.value = 0
    dut.od_mask.value = 0
    dut.dflt.value = 0
    dut.ext_en.value = 0
    dut.ext_val_r.value = 0
    peer = ssipeer.SsiMaster(dut)
    idle = {"raised_ps": None, "error": None}
    cocotb.start_soon(clock_idle_high(dut, idle))
    run = gcrtl.Run(h, plan, o) if not bad else None
    w0 = time.time()
    if bad:
        res["error"] = "plan: " + "; ".join(bad)
    else:
        try:
            res["info"] = await hostdrv.bridge(lambda hh: host(run, dut, row, peer, idle))(h)
            res["complete"] = True
        except Exception as e:  # noqa: BLE001 - every failure is the run's result (rc), never a pass
            import traceback
            res["error"] = f"{type(e).__name__}: {e}"
            res["traceback"] = traceback.format_exc()[-3000:]
    s_r = getattr(run, "s_r", None)
    res.update({"origin_ps": o.t_ps, "origin_tb_cyc": o.cyc, "s_r": s_r, "clock_idle": idle,
                "pushes": run.pushes if run else [], "pops": run.pops if run else [],
                "frames": len(h.frames), "wall_s": round(time.time() - w0, 1)})
    out = os.environ["SSI_OUT"]
    try:
        res["pins_off"] = rec.write(os.path.join(out, "pins.txt"), o.t_ps, clk, s_r)
    except Exception as e:  # noqa: BLE001
        res["error"] = res["error"] or f"pins: {type(e).__name__}: {e}"
        res["complete"] = False
    with open(os.path.join(out, "result.json"), "w") as f:
        json.dump(res, f, indent=1, default=str)
    line = (f"SSISIM row={rid} complete={res['complete']} s_r={s_r} frames={res['frames']} "
            f"peer_rx={','.join(f'{x:07X}' for x in peer.rx) or '-'} samples={rec.n} wall_s={res['wall_s']}"
            + (f" error={res['error'][:300]}" if res["error"] else ""))
    print(line, flush=True)
    dut._log.info(line)

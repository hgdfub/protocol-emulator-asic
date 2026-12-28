"""W11-JUDGE-B1 cocotb test module of test/host/tb_host.v (role 戊; docs/plans/w11/judge-b1/PROFILE.md 1.2, 2.3).
One test, b1_run: one tier-B row (B1_ROW of B1_ROWS = lists/rows.json) on the chip from a firmware plan (B1_PLAN =
the provider's plan.json, schema tb-b1-plan/1, checked by test/judges/tb_b1/b1plan.py before anything runs); writes
B1_OUT/result.json, B1_OUT/pins.txt (the r4 pin log with the start mark) and the pin dump (+dumpvcd, run-b1.sh).

Bench (tb_host unchanged): pad_mode 0, od_mask 0, dflt 0, ext_en 0 (no uio pad is driven from outside; an undriven
uio pad reads 0). h_lo (ui_in[4:0]): SPI rows: the master's idle levels (b1peer: SCK = CPOL, MOSI = 1, CS_n = 1),
put back after the host's reset as the SSI bench; I2S, DMX rows: 0. The host is the good A.2.4 host of seed
gcplan.GC_SEED through gcrtl.Run (W7-A2, unchanged) and runs host policy H (PROFILE 1.2): load (plan words,
cfg_bursts, the row's NCO_PER for I2S, chip_cfg, regs), prefill = plan prefill + the row's first words (at most 8),
START (= s_r, the start mark S); then, one frame at a time: the row's timed chunks (XFER top-up until accepted,
10 us idle after a frame that took none), SPI chunks once the previous transfer's marker has been popped, the
plan's pushes (accepted whole, else rc), 8-word pops every 10 us while idle in SPI rows with poll; at S + end_ns the
plan's reads, READ PARAM (0x3A), gcrtl finish. Row words not accepted by then are listed in info.unaccepted
(column host). The pin log is calplan's (tools/gd/tests/cal), copied from the SSI bench (cal_tests.PinLog)."""
import json
import os
import sys
import time

import cocotb

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("HOST_REPO", os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", "..")))
for _d in (os.path.join(REPO, "test", "judges", "tb_b1"), os.path.join(REPO, "tools", "gd", "tests", "cal"),
           os.path.join(REPO, "docs", "plans", "w7-a2", "gc")):
    if _d not in sys.path:
        sys.path.insert(0, _d)
import calplan as cp  # noqa: E402  (W9-GD, unchanged)
import gcplan  # noqa: E402
import gcrtl  # noqa: E402  (puts fw/host, test/host, test/proto_model on sys.path)
import delays  # noqa: E402
import hostdrv  # noqa: E402
from hostdrv import Host  # noqa: E402
import b1plan  # noqa: E402
import b1prof as P  # noqa: E402
import b1rows  # noqa: E402

RA_PARAM = 0x3A
IDLE_CYC = 400          # 10 us at 40 MHz
LATE_NS = 5000          # an SPI chunk must be in 5 us before its transfer's write time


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


def host(run, row, peer, idle):
    p = run.plan
    clk = run.clk
    ch = b1rows.host_chunks(row, 8 - len(p["prefill"]))
    if row["proto"] == "i2s":
        nco = row["nco_per"]
        run.plan = p = dict(p, cfg_bursts=list(p["cfg_bursts"]) + [[0x02, [nco & 0xFFFF, nco >> 16]]])
    s_r = run.load(list(p["prefill"]) + ch["pre"])
    s_ns = s_r * clk
    info = {"s_r": s_r, "s_ns": s_ns, "pre": ch["pre"], "chunks": [], "late": [], "unaccepted": [], "pushed": []}
    if peer is not None:
        if idle.get("error") or idle.get("raised_ps") is None:
            raise gcrtl.GcError(f"SPI idle levels: {idle.get('error') or 'not put back after the reset'}")
        trs = [(s_ns + x["at_ns"], x["mosi"]) for x in row["transfers"]]
        if run.now_ps() - run.o.t_ps >= trs[0][0] * 1000:
            raise gcrtl.GcError(f"START at cycle {s_r}: the host returned after the first write time {trs[0][0]} ns")
        run.h.s_run(gcrtl.start_task, peer.run(run.o.t_ps, trs))
    end = s_r + row["end_ns"] // clk
    timed = sorted([[s_r + at // clk, list(ws), "row", None] for at, ws in ch["timed"]]
                   + [[s_r + at, list(ws), "plan", None] for at, ws in p["pushes"]], key=lambda c: c[0])
    markers = [[k, list(ws)] for k, ws in ch["marker"]]
    poll = row["proto"] == "spi" and row["poll"]
    cur = None
    while run.now_cycle() < end:
        now = run.now_cycle()
        if cur is None:
            if timed and timed[0][0] <= now:
                cur = timed.pop(0)
            elif markers and run.pops.count(P.FIFO_MARKER) >= markers[0][0]:
                k, ws = markers.pop(0)
                cur = [now, ws, "row", k]
        if cur is not None:
            n = run.push(cur[1])
            if cur[2] == "plan" and n != len(cur[1]):
                raise gcrtl.GcError(f"plan push at S + {cur[0] - s_r}: {n} of {len(cur[1])} words accepted")
            cur[1] = cur[1][n:]
            if not cur[1]:
                done = run.now_cycle()
                info["chunks"].append([cur[0] - s_r, done - s_r, cur[2], cur[3]])
                if cur[3] is not None:
                    w = s_ns + row["transfers"][cur[3]]["at_ns"]
                    if done * clk > w - LATE_NS:
                        info["late"].append([cur[3], done * clk - s_ns, w - s_ns])
                cur = None
            elif n == 0:
                run.wait_cycle(min(end, run.now_cycle() + IDLE_CYC))
            continue
        nxt = min([timed[0][0]] if timed else [end])
        if poll:
            run.pop(8)
            run.wait_cycle(min(nxt, end, run.now_cycle() + IDLE_CYC))
        elif markers:
            run.wait_cycle(min(nxt, end, run.now_cycle() + IDLE_CYC))
        else:
            run.wait_cycle(min(nxt, end))
    left = ([cur] if cur else []) + timed + [[None, ws, "row", k] for k, ws in markers]
    for c in left:
        if c[2] == "plan":
            raise gcrtl.GcError(f"plan push at S + {c[0] - s_r} not made by the run end")
        info["unaccepted"].append(list(c[1]))
    info["end"] = end
    info["end_seen"] = run.now_cycle()
    info["reads"] = [[ra, n, run.hif.read(ra, n)] for ra, n in p["reads"]]
    info["param"] = run.hif.read(RA_PARAM, 1)[0]
    info["depth"] = info["param"] & 0xF
    info["finish"] = run.finish()
    if peer is not None:
        if peer.error or not peer.done:
            raise gcrtl.GcError(f"master: {peer.error or 'not finished by the run end'} ({len(peer.rx)} transfers)")
        info["peer_rx"] = [list(x) for x in peer.rx]
        info["peer_writes_ps"] = list(peer.writes_ps)
    return info


@cocotb.test(timeout_time=int(os.environ.get("GC_TIMEOUT_S", "20000")) * 1000, timeout_unit="ms")
async def b1_run(dut):
    rid = os.environ["B1_ROW"]
    row = b1rows.load(os.environ["B1_ROWS"])[rid]
    dut.h_lo.value = 0
    peer, idle = None, {"raised_ps": None, "error": None}
    if row["proto"] == "spi":
        import b1peer
        peer = b1peer.SpiPeer(dut, row["mode"], row["sck_hz"])
        cocotb.start_soon(peer.restore_idle(dut, idle))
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
    plan = json.load(open(os.environ["B1_PLAN"]))
    res = {"row": rid, "proto": row["proto"], "seed": seed, "complete": False, "error": None}
    bad = b1plan.validate(plan, rid, row["proto"])
    o = gcrtl.Origin(dut)
    cocotb.start_soon(o.run())
    dut.pad_mode.value = 0
    dut.od_mask.value = 0
    dut.dflt.value = 0
    dut.ext_en.value = 0
    dut.ext_val_r.value = 0
    run = gcrtl.Run(h, plan, o) if not bad else None
    w0 = time.time()
    if bad:
        res["error"] = "plan: " + "; ".join(bad)
    else:
        try:
            res["info"] = await hostdrv.bridge(lambda hh: host(run, row, peer, idle))(h)
            res["complete"] = True
        except Exception as e:  # noqa: BLE001 - every failure is the run's result (rc), never a pass
            import traceback
            res["error"] = f"{type(e).__name__}: {e}"
            res["traceback"] = traceback.format_exc()[-3000:]
    s_r = getattr(run, "s_r", None)
    res.update({"origin_ps": o.t_ps, "origin_tb_cyc": o.cyc, "s_r": s_r, "idle": idle,
                "pushes": run.pushes if run else [], "pops": run.pops if run else [],
                "poplog": run.poplog if run else [], "frames": len(h.frames), "wall_s": round(time.time() - w0, 1)})
    out = os.environ["B1_OUT"]
    try:
        res["pins_off"] = rec.write(os.path.join(out, "pins.txt"), o.t_ps, clk, s_r)
    except Exception as e:  # noqa: BLE001
        res["error"] = res["error"] or f"pins: {type(e).__name__}: {e}"
        res["complete"] = False
    with open(os.path.join(out, "result.json"), "w") as f:
        json.dump(res, f, indent=1, default=str)
    inf = res.get("info") or {}
    line = (f"B1SIM row={rid} proto={row['proto']} complete={res['complete']} s_r={s_r} frames={res['frames']} "
            f"pops={len(res['pops'])} unaccepted={sum(len(x) for x in inf.get('unaccepted', []))} "
            f"late={len(inf.get('late', []))} samples={rec.n} wall_s={res['wall_s']}"
            + (f" error={res['error'][:300]}" if res["error"] else ""))
    print(line, flush=True)
    dut._log.info(line)

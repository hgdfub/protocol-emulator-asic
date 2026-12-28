"""W11-J Manchester bench: cocotb test module of test/host/tb_host.v (role 辰; PROFILE.md r1). One test, man_run: one
row from MAN_PLAN (mprep.py's plan.json) into MAN_OUT (result.json, pins.txt; the runner adds +dumpvcd for pins.vcd).

Host: the good A.2.4 host of seed gcplan.GC_SEED at T = the clock period, through gcrtl.Run of the W7-A2 G-C bench
(unchanged): bring-up, WPROG, the core configuration records, the chip configuration, the register writes, the HIF_CRC
check, the prefill, START. Then no host action until the run's end (PROFILE P4), then gcrtl.Run.finish (READ FLAGS,
drain the RX FIFO by XFER pops, CHIP_STAT, HIF_ERR).
Pads (tb_host pad model, no tb change): pad_mode 0, every uio pad undriven by the bench (ext_en 0, bench level 0,
push-pull model); ui_in[4:0] = h_lo, all 0 except RX = ui_in[1] = h_lo[1], driven by the peer.
Peer (the sender is test/judges/gd_manchester/mcode.py; PROFILE P5-P7): the row's frames on RX at whole ns after
edge 0, the first LEAD_T after the START action cycle, the next ones by mcode.next_start; for a "min" frame it waits
for the previous frame's reply window and takes the first TX change in it as e1. Its receiver records every TX
change (sampled after each falling clock edge; the change time is the rising edge before, where the chip's
registered outputs change) and reads them with mcode.peer_decode.
Pin log (r4, GD-FROZEN §3.1): PinLog below, a copy of tools/gd/tests/cal/cal_tests.py's (not imported: that module's
cocotb test would be collected too), written with tools/gd/tests/cal/calplan.pinlog_text and the start mark at the
START action cycle."""
import json
import os
import sys
import time

import cocotb

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("HOST_REPO", os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", "..")))
for _d in (os.path.join(REPO, "test", "judges", "gd_manchester"), os.path.join(REPO, "tools", "gd", "tests", "cal"),
           os.path.join(REPO, "docs", "plans", "w7-a2", "gc")):
    if _d not in sys.path:
        sys.path.insert(0, _d)
import calplan as cp  # noqa: E402
import mcode  # noqa: E402
import gcplan  # noqa: E402
import gcrtl  # noqa: E402  (puts fw/host, test/host, test/proto_model on sys.path)
import delays  # noqa: E402
import hostdrv  # noqa: E402
from hostdrv import Host  # noqa: E402

RX_BIT = 1                      # h_lo[1] drives ui_in[1] (tb_host.v ui_lo)
TX_BIT = 6                      # uo_out[6]


class PinLog:
    """cal_tests.PinLog plus the peer's TX receiver: every change of uo_out[6] with the ps of its sample"""

    def __init__(self, dut):
        self.dut, self.lines, self.n, self.prev, self.t0_ps = dut, [], 0, None, None
        self.half_ps = None
        self.tx = []            # [(ps of the sample after the change, level)]
        self.tx_prev = None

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
            t = now_ps()
            if self.t0_ps is None:
                self.t0_ps = t
            v = (self._v(d.ui_in), self._v(d.uio_in), self._v(d.uo_out), self._v(d.uio_out), self._v(d.uio_oe),
                 self._v(d.rst_n))
            if v != self.prev:
                self.lines.append(cp.pin_line(self.n, *v))
                self.prev = v
            tx = None if v[2] is None else (v[2] >> TX_BIT) & 1
            if tx != self.tx_prev:
                self.tx.append((t, tx))
                self.tx_prev = tx
            self.n += 1

    def tx_ns(self, origin_ps):
        """TX changes after edge 0 in ns after edge 0, preceded by the level at edge 0"""
        out = [(0, None)]
        for sps, v in self.tx:
            ps = sps - self.half_ps          # the rising edge before the sample
            if ps <= origin_ps:
                out[0] = (0, v)
            else:
                out.append(((ps - origin_ps) // 1000, v))
        return out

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


class Peer:
    def __init__(self, dut, origin, rec, frames):
        self.dut, self.o, self.rec, self.specs = dut, origin, rec, frames
        self.sent, self.frames, self.e1s = [], [], {}
        self.done, self.error = False, None

    def now_ns(self):
        from hostdrv import now_ps
        return (now_ps() - self.o.t_ps) / 1000

    def first_tx_in(self, lo, hi):
        for t, v in self.rec.tx_ns(self.o.t_ps)[1:]:
            if lo < t <= hi:
                return t
        return None

    async def run(self, base):
        from hostdrv import now_ps, timer_ps
        try:
            prev = None
            for i, spec in enumerate(self.specs):
                if i == 0:
                    start = base
                else:
                    e1 = None
                    if spec["gap"] == "min" and prev["f_end"] is not None:
                        lo, hi = mcode.reply_window(prev)
                        while self.first_tx_in(lo, hi) is None and self.now_ns() <= hi:
                            await timer_ps(mcode.HALF_NS * 1000)
                        e1 = self.first_tx_in(lo, hi)
                        self.e1s[i] = e1
                    start = mcode.next_start(prev, spec, e1)
                f = mcode.frame_facts(spec, start)
                for t, v in f["edges"]:
                    dt = self.o.t_ps + t * 1000 - now_ps()
                    if dt < 0:
                        raise gcrtl.GcError(f"frame {i + 1}: edge at {t} ns is in the past")
                    if dt:
                        await timer_ps(dt)
                    self.dut.h_lo.value = (v & 1) << RX_BIT
                    self.sent.append([t, v])
                self.frames.append({k: f[k] for k in ("start", "end", "f_end", "parity_start", "parity_mid", "kind",
                                                       "data", "rate")})
                prev = f
            self.done = True
        except Exception as e:  # noqa: BLE001 - reported by the host thread
            self.error = f"{type(e).__name__}: {e}"


def host(run, dut, peer, plan):
    s_r = run.load(plan["prefill"])
    base = mcode.first_start(s_r, run.clk)
    if base * 1000 + run.o.t_ps <= run.now_ps():
        raise gcrtl.GcError(f"the first frame at {base} ns is not after the START frame")
    end_ns = mcode.end_bound(plan["run"], base)
    run.h.s_run(gcrtl.start_task, peer.run(base))
    end = -(-end_ns // run.clk)
    run.wait_cycle(end)
    if peer.error or not peer.done:
        raise gcrtl.GcError(f"peer: {peer.error or 'not finished by the run end'} ({len(peer.frames)} frames sent)")
    fin = run.finish()
    return {"s_r": s_r, "base": base, "end_ns": end_ns, "end": end, "finish": fin}


@cocotb.test(timeout_time=int(os.environ.get("GC_TIMEOUT_S", "20000")) * 1000, timeout_unit="ms")
async def man_run(dut):
    rec = PinLog(dut)
    cocotb.start_soon(rec.run())
    seed = int(os.environ.get("HOST_SEED", str(gcplan.GC_SEED)))
    clk = await hostdrv.use_clock(dut)
    rec.half_ps = clk // 2
    print(f"HOSTCLOCK clk_ps={clk} T_ns={clk / 1000:.1f} D_spi={delays.D_SPI}", flush=True)
    d = delays.draw(seed)
    hp = delays.params("good", d, "on")
    print(delays.describe(hp, seed), flush=True)
    h = Host(dut, hp, seed)
    h.apply_params()
    plan = json.load(open(os.environ["MAN_PLAN"]))
    o = gcrtl.Origin(dut)
    cocotb.start_soon(o.run())
    dut.pad_mode.value = 0
    dut.od_mask.value = 0
    dut.dflt.value = 0
    dut.ext_en.value = 0
    dut.ext_val_r.value = 0
    dut.peer_pull_r.value = 0
    dut.ui3_use.value = 0
    dut.h_lo.value = 0
    run = gcrtl.Run(h, plan, o)
    peer = Peer(dut, o, rec, plan["frames"])
    res = {"run": plan["run"], "proto": "manchester", "seed": seed, "complete": False, "error": None}
    w0 = time.time()
    try:
        res["info"] = await hostdrv.bridge(lambda hh: host(run, dut, peer, plan))(h)
        res["complete"] = True
    except Exception as e:  # noqa: BLE001 - every failure is the run's result (rc), never a pass
        import traceback
        res["error"] = f"{type(e).__name__}: {e}"
        res["traceback"] = traceback.format_exc()[-3000:]
    s_r = getattr(run, "s_r", None)
    tx = rec.tx_ns(o.t_ps) if o.t_ps is not None else [(0, None)]
    res.update({"origin_ps": o.t_ps, "s_r": s_r, "pushes": len(run.pushes), "pops": run.pops, "poplog": run.poplog,
                "frames": len(h.frames), "wall_s": round(time.time() - w0, 1),
                "peer": {"sent": peer.sent, "frames": peer.frames, "e1s": {str(k): v for k, v in peer.e1s.items()},
                         "tx": tx, "rx": mcode.peer_decode(tx) if tx[0][1] is not None else [],
                         "error": peer.error}})
    out = os.environ["MAN_OUT"]
    try:
        res["pins_off"] = rec.write(os.path.join(out, "pins.txt"), o.t_ps, clk, s_r)
    except Exception as e:  # noqa: BLE001
        res["error"] = res["error"] or f"pins: {type(e).__name__}: {e}"
        res["complete"] = False
    with open(os.path.join(out, "result.json"), "w") as f:
        json.dump(res, f, indent=1, default=str)
    line = (f"MANSIM run={plan['run']} complete={res['complete']} s_r={s_r} frames={res['frames']} "
            f"sent={len(peer.sent)} tx_changes={len(tx) - 1} pops={len(run.pops)} samples={rec.n} "
            f"wall_s={res['wall_s']}" + (f" error={res['error'][:300]}" if res["error"] else ""))
    print(line, flush=True)
    dut._log.info(line)

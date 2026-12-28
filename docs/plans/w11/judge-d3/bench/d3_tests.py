"""W11-JUDGE-D3 bench: cocotb test module of test/host/tb_host.v (unchanged; PROFILE.md §1, §1.1-§1.3, §2.2, §2.6,
§2.7, §3.2, §3.5, §3.6, §4.3). One test, d3_run: one row (D3_ROW, a line of lists/*.txt) of protocol D3_PROTO (swim |
am230x) with its plan (D3_PLAN, the firmware author's JSON) into D3_OUT: result.json, pins.txt (the r4 pin log with
the start mark), and the pin dump pins.vcd (+dumpvcd). Copied from docs/plans/w11/judge-d2/bench/d2_tests.py
(W11-JUDGE-D2); PinLog, check_plan and load_cores are its text. What differs (the chip is the device here):

The host is the good A.2.4 host of seed gcplan.GC_SEED through gcrtl.Run of the W7-A2 G-C bench (unchanged):
bring-up, WPROG, WCFG, WREG, HIF_CRC check, the TX words (the plan's prefill; AM2302: then two words per read of the
row, d3am_spec.tx_words; SWIM: none), START. The peer (d3swim_host / d3am_host, an agent of d3bench.BenchSim) starts
PEER_T0 = 2,000 cycles after START. After START the host polls: an XFER frame that pops up to 8 RX words of core 0,
then, for SWIM, the memory service (d3swim_spec.Service on the plan's formats and the row's initial memory): every
popped word goes through it in order and each `need` it answers is pushed as one TX word in the next XFER frame;
then POLL_GAP = 1,000 idle cycles. An answer that could not be pushed (TX FIFO full, or the word came with the
final drain) is recorded in info.svc_unpushed. The service is a table look-up fixed here; the plan cannot change it, and the
host decides nothing else from what the chip says. The run ends END_AFTER = 20,000 cycles after the peer has ended
its script (result info.end_cycle = the peer's end, in cycles after START), or when the row's budget B = 2 x D +
20,000 cycles after START is passed with the peer still at work (D: the row's duration with the reference device,
computed here by d3swim_synth / d3am_synth; a row with --budget N is cut at min(B, N)); then the final reads,
gcrtl.Run.finish (FLAGS, RX drain, CHIP_STAT, HIF_ERR), the FLAGS of the further cores and one count snapshot, from
which finish.tx_left = 8 - tx_free.

Pads (tb_host pad_mode 0, set at time 0, before the reset release): SWIM = uio[3] (od_mask 0x08), SDA = uio[4]
(od_mask 0x10): open-drain pad models; the peer pulls through peer_pull_r. D3_HOSTCAL=1 (bench step hostcal, with
the silent stub plan): the reference device (d3swim_ref with its own link and memory service / d3am_ref with the row's
words) pulls the chip's pad from outside as the bench source 'ref', from edge 0 on; no row word is pushed. The pad
monitor (padmon, unchanged) from edge 0 on. The pin log (cal_tests.PinLog's rule, copied) is what autonomy.py
reads."""
import json
import os
import sys
import time

import cocotb

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("HOST_REPO", os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", "..")))
for _d in (os.path.join(REPO, "docs", "plans", "w7-a2", "gc"), os.path.join(REPO, "test", "judges", "td_d3"),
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
import d3bench  # noqa: E402
import d3util  # noqa: E402
from hostdrv import Host  # noqa: E402

PLAN_KEYS = {"plan", "clk", "words", "cfg_bursts", "chip_cfg", "regs"}
POLL_GAP, END_AFTER = 1000, 20000  # the plan schema's defaults (check_plan); the run uses d3util.PLAN_FIXED (§1.3)
CORE_KEYS = {"core", "words", "cfg_bursts", "regs"}
PEER_T0_CYCLES = 2000              # the peer's first action: this long after START (PROFILE §1)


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
        raise gcrtl.GcError(f"plan clk {plan['clk']}: the D3 rows run at 25 ns")
    plan.setdefault("prefill", [])
    plan.setdefault("final_reads", [])
    for k, dflt, hi in (("poll_gap", POLL_GAP, 100000), ("end_after", END_AFTER, 200000)):
        v = plan.setdefault(k, dflt)
        if not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= hi:
            raise gcrtl.GcError(f"plan {k} {v!r} (cycles, 0 to {hi}; default {dflt})")
    seen = {0}
    for c in plan.get("cores") or []:
        if not isinstance(c, dict) or CORE_KEYS - set(c):
            raise gcrtl.GcError(f"plan cores entry needs {sorted(CORE_KEYS)}: {str(c)[:120]}")
        if c["core"] not in (1, 2) or c["core"] in seen:
            raise gcrtl.GcError(f"plan cores entry: core {c['core']} (1 or 2, each once)")
        seen.add(c["core"])


def load_cores(run, plan, prefill):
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
    left = list(prefill)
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


def host(run, sim, plan, row, tx, dur, peer, svc):
    """tx: the row's TX words before START; dur: D; peer: {"gen", "io", "rep"}; svc: the memory service or None"""
    p = plan
    fixed, odd = d3util.plan_values(p)
    extra = [c["core"] for c in p.get("cores") or []]
    pre = list(p["prefill"]) + list(tx)
    if len(pre) > 8:
        raise gcrtl.GcError(f"prefill plus the row's words: {len(pre)} words, the TX FIFO holds 8 (PROFILE §1.1)")
    s_r = load_cores(run, p, pre) if extra else run.load(pre)
    budget = 2 * dur + 20000
    if row.get("budget"):
        budget = min(budget, row["budget"])
    t0 = run.h.s_run(sim.add_at, "peer", peer["gen"], peer["io"], (s_r + PEER_T0_CYCLES) * run.clk)
    over, fed, pend, pushed = False, 0, [], []
    while True:
        run.pop(8)
        while fed < len(run.pops):               # the memory service: the popped words in order
            if svc is not None:
                pend += svc.word(run.pops[fed])
            fed += 1
        if pend:
            n = run.push(pend[:8], 0)
            pushed += pend[:n]
            pend = pend[n:]
        now = run.now_cycle()
        te = peer["rep"].get("t_end")
        if te is not None:
            c_end = te // run.clk
            if now >= c_end + fixed["end_after"]:
                break
        elif now - s_r > budget:
            over, c_end = True, now
            break
        if d3bench.errors_of(sim):
            c_end = now
            break
        run.wait_cycle(now + fixed["poll_gap"])
    reads = [[ra, run.hif.read(ra, 1)[0]] for ra in p["final_reads"]]
    fin = run.finish()
    while fed < len(run.pops):                   # words of the final drain: answered, but nothing can be pushed
        if svc is not None:
            pend += svc.word(run.pops[fed])
        fed += 1
    fin["cores"] = {str(c): run.hif.read(gcrtl.RA_FLAGS0 + 0x10 * c, 1)[0] for c in extra}
    rx_avail, tx_free = run.counts()
    fin["tx_left"] = 8 - tx_free
    return {"s_r": s_r, "end_cycle": c_end - s_r, "over_budget": over, "budget": budget, "D": dur, "tx": pre,
            "peer_start_ns": t0, "final_reads": reads, "finish": fin,
            "counts": {"rx_avail": rx_avail, "tx_free": tx_free}, "cores": [0] + extra, "fixed": fixed,
            "plan_ignored": odd, "svc_pushes": pushed, "svc_unpushed": pend,
            "svc_errors": list(svc.errors) if svc is not None else []}


@cocotb.test(timeout_time=int(os.environ.get("GC_TIMEOUT_S", "20000")) * 1000, timeout_unit="ms")
async def d3_run(dut):
    proto = os.environ["D3_PROTO"]
    hostcal = os.environ.get("D3_HOSTCAL") == "1"
    if proto == "swim":
        import d3swim_host as peermod
        import d3swim_ref as refmod
        import d3swim_spec as sp
        import d3swim_synth as syn
        od = 0x08
    elif proto == "am230x":
        import d3am_host as peermod
        import d3am_ref as refmod
        import d3am_spec as sp
        import d3am_synth as syn
        od = 0x10
    else:
        raise ValueError(f"D3_PROTO={proto!r}")
    lines = syn.LINES
    row = sp.parse_row(os.environ["D3_ROW"])
    dut.pad_mode.value = 0                       # pads first: before the reset release (r4)
    dut.od_mask.value = od
    dut.dflt.value = 0
    dut.ext_en.value = 0
    dut.ext_val_r.value = 0
    dut.peer_pull_r.value = 0
    dut.h_lo.value = 0
    o = gcrtl.Origin(dut)
    sim = d3bench.BenchSim(dut, lines, o)
    prep = {}
    pio = sim.io("peer")
    peer = {"gen": peermod.run(pio, row, prep), "io": pio, "rep": prep}
    rrep, link = None, None
    if hostcal:
        rio, rrep = sim.io("ref"), {}
        if proto == "swim":
            link = refmod.Link(row["mem"])
            sim.add("ref", refmod.run(rio, link, rrep), rio, 1)
        else:
            sim.add("ref", refmod.run(rio, sp.tx_words(row), rrep), rio, 1)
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
    plan = json.load(open(os.environ["D3_PLAN"]))
    cocotb.start_soon(o.run())
    mon = padmon.PadMonitor(dut, od, 0, proto)
    cocotb.start_soon(mon_from_edge0(dut, mon, o))
    cocotb.start_soon(sim.run())
    res = {"run": row["key"], "proto": proto, "row": row["line"], "plan_name": plan.get("plan"), "seed": seed,
           "complete": False, "error": None, "hostcal": hostcal}
    w0 = time.time()
    run = None
    try:
        check_plan(plan)
        dur = syn.duration_cycles(row)
        svc, tx = None, []
        if proto == "swim":
            f = sp.check_rx_format(plan.get("rx_format")) + sp.check_tx_format(plan.get("tx_format"))
            if f:
                raise gcrtl.GcError(f[0])
            if not hostcal:
                svc = sp.Service(plan["rx_format"], plan["tx_format"], row["mem"])
        elif not hostcal:
            tx = sp.tx_words(row)
        res["D"] = dur
        run = gcrtl.Run(h, plan, o)

        def body(hh):
            return host(run, sim, plan, row, tx, dur, peer, svc)
        res["info"] = await hostdrv.bridge(body)(h)
        res["finish"] = res["info"]["finish"]
        res["over_budget"], res["budget"] = res["info"]["over_budget"], res["info"]["budget"]
        res["complete"] = True
    except Exception as e:  # noqa: BLE001 - every failure is the run's result (rc), never a pass
        import traceback
        res["error"] = f"{type(e).__name__}: {e}"
        res["traceback"] = traceback.format_exc()[-3000:]
    s_r = getattr(run, "s_r", None)
    errs = d3bench.errors_of(sim)
    pr = dict(prep)
    pr["error"] = errs[0] if errs else pr.get("error")
    pr["errors"] = errs
    info = res.get("info") or {}
    ref = None
    if rrep is not None and link is not None:
        ref = {"words": list(link.words), "answers": [a[1] for a in link.answers],
               "left": len(link.answers) - rrep.get("used", 0), "active": rrep.get("active"), "sent": rrep.get("sent")}
    elif rrep is not None:
        ref = dict(rrep)
    res.update({"origin_ps": o.t_ps, "origin_tb_cyc": o.cyc, "s_r": s_r, "pushes": info.get("svc_pushes", []),
                "tx_log": run.pushes if run else [], "pops": run.pops if run else [],
                "poplog": run.poplog if run else [], "notes": run.notes if run else [], "frames": len(h.frames),
                "peer": pr, "drives": sim.bus.log, "bench_passes": sim.passes,
                "padmon": {"checks": mon.checks, "errors": mon.errors}, "wall_s": round(time.time() - w0, 1),
                "ref": ref})
    out = os.environ["D3_OUT"]
    try:
        res["pins_off"] = rec.write(os.path.join(out, "pins.txt"), o.t_ps, clk, s_r)
    except Exception as e:  # noqa: BLE001
        res["error"] = res["error"] or f"pins: {type(e).__name__}: {e}"
        res["complete"] = False
    with open(os.path.join(out, "result.json"), "w") as f:
        json.dump(res, f, indent=1, default=str)
    line = (f"D3SIM run={row['key']} proto={proto} complete={res['complete']} s_r={s_r} frames={res['frames']} "
            f"pops={len(res['pops'])} pushes={len(res['pushes'])} D={res.get('D')} budget={info.get('budget')} "
            f"end_cycle={info.get('end_cycle')} over_budget={info.get('over_budget')} peer_done={pr.get('done')} "
            f"gave_up={str(pr.get('gave_up'))[:120]!r} hostcal={int(hostcal)} wall_s={res['wall_s']}"
            + (f" error={res['error'][:300]}" if res["error"] else "")
            + (f" peer_error={str(pr['error'])[:300]}" if pr.get("error") else ""))
    print(line, flush=True)
    dut._log.info(line)

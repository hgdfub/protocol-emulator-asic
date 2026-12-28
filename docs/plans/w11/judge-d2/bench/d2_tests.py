"""W11-JUDGE-D2 bench: cocotb test module of test/host/tb_host.v (unchanged; PROFILE.md §1, §1.1, §2.2, §3.2, §4).
One test, d2_run: one row (D2_ROW, a line of lists/*.txt) of protocol D2_PROTO (sdhost | iec) with its plan
(D2_PLAN, the firmware author's JSON) into D2_OUT: result.json, pins.txt (the r4 pin log with the start mark), and
the pin dump pins.vcd (+dumpvcd). Copied from docs/plans/w11/judge-c4/bench/c4_tests.py (W11-JUDGE-C4): the peers
replaced, the timed actions replaced by RX polling.

The host is the good A.2.4 host of seed gcplan.GC_SEED at T = the run's clock period, through gcrtl.Run of the W7-A2
G-C bench (unchanged): bring-up, WPROG, WCFG unit 0 (cfg_bursts), WCFG unit 3 (chip_cfg), WREG (regs), HIF_CRC check,
the TX words (the plan's prefill, then the row's words: SD one word 0x01PP; serial bus one word per step through
the plan's tx_format), START. A plan with "cores" is loaded by load_cores (the copy of c4_tests.py): the further
cores are started in list order, core 0 last (the start mark s_r). After START the host only pops: XFER frames of up
to 8 RX words of core 0 with POLL_GAP idle cycles between two frames, until it has popped as many words as the row's
expected stream has (the stream ends with the row's end record) or until the row's budget B = 2 x D + 20,000 cycles
after START is passed (D: the row's duration with the reference master, computed here by sd_synth / iec_synth; a
row with --budget N is cut at min(B, N)); then END_AFTER cycles (r3: END_AFTER = 20,000 and POLL_GAP = 1,000
always; a plan's poll_gap and end_after are recorded and not used, PROFILE §1.4), the final reads and
gcrtl.Run.finish (FLAGS, RX
drain, CHIP_STAT, HIF_ERR), the FLAGS of the further cores and one count snapshot. The host pushes nothing after
START and never reads what the chip says to decide what to send.

Pads (tb_host pad_mode 0, set at time 0, before the reset release):
  sdhost  CLK = uio[0], CMD = uio[1], DAT0 = uio[2]: push-pull pad models (od_mask 0), pull levels dflt = 0b110;
          the card model (sd_card) drives CMD through ext_en[1] / ext_val_r[1]
  iec     ATN = uio[4], CLK = uio[5], DATA = uio[6]: open-drain pad models (od_mask 0x70); the device model
          (iec_dev) pulls through peer_pull_r
The peers are agents of d2bench.BenchSim, from edge 0 on. D2_HOSTCAL=1 (bench step hostcal, with the silent stub
plan): the reference master (sd_ref / iec_ref) drives the chip's pads from outside as the bench source 'ref',
starting 100 cycles after START; no row word is pushed and nothing is popped before the end; the run ends 2,000
cycles after the reference master. The pad monitor (padmon, unchanged) from edge 0 on. The pin log (cal_tests.PinLog's
rule, copied) is what autonomy.py reads."""
import json
import os
import sys
import time

import cocotb

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("HOST_REPO", os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", "..")))
for _d in (os.path.join(REPO, "docs", "plans", "w7-a2", "gc"), os.path.join(REPO, "test", "judges", "td_d2"),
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
import d2bench  # noqa: E402
import d2util  # noqa: E402
from hostdrv import Host  # noqa: E402

PLAN_KEYS = {"plan", "clk", "words", "cfg_bursts", "chip_cfg", "regs", "rx_format"}
POLL_GAP, END_AFTER = 1000, 20000  # the plan schema's defaults (check_plan); the run uses d2util.PLAN_FIXED (§1.4)
CORE_KEYS = {"core", "words", "cfg_bursts", "regs"}
REF_START_CYCLES = 100             # peer calibration: the reference master starts this long after START
HOSTCAL_TAIL = 2000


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
        raise gcrtl.GcError(f"plan clk {plan['clk']}: the D2 rows run at 25 ns")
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


def host(run, sim, plan, row, tx, n_want, dur, ref):
    """tx: the row's TX words; n_want: the number of RX words of the row's expected stream; dur: D; ref: None or
    {"gen", "io", "rep"} of the reference master (peer calibration)"""
    p = plan
    # PROFILE r3 §1.4: the poll gap and the quiet time after the end record are the profile's; what the plan says
    # about them is recorded (plan_ignored) and has no effect
    fixed, odd = d2util.plan_values(p)
    extra = [c["core"] for c in p.get("cores") or []]
    pre = list(p["prefill"]) + list(tx)
    if len(pre) > 8:
        raise gcrtl.GcError(f"prefill plus the row's words: {len(pre)} words, the TX FIFO holds 8 (PROFILE §1.1)")
    s_r = load_cores(run, p, pre) if extra else run.load(pre)
    budget = 2 * dur + 20000
    if row.get("budget"):
        budget = min(budget, row["budget"])
    over = False
    if ref is not None:
        t0 = run.h.s_run(sim.add_at, "ref", ref["gen"], ref["io"], (s_r + REF_START_CYCLES) * run.clk)
        while not ref["rep"].get("done") and not d2bench.errors_of(sim):
            if run.now_cycle() - s_r > budget:
                over = True
                break
            run.wait_cycle(run.now_cycle() + 1000)
        c_end = run.now_cycle()
        run.wait_cycle(c_end + HOSTCAL_TAIL)
    else:
        t0 = None
        while True:
            run.pop(8)
            c_end = run.now_cycle()
            if len(run.pops) >= n_want:
                break
            if c_end - s_r > budget:
                over = True
                break
            run.wait_cycle(c_end + fixed["poll_gap"])
        if not over:
            run.wait_cycle(c_end + fixed["end_after"])
    reads = [[ra, run.hif.read(ra, 1)[0]] for ra in p["final_reads"]]
    fin = run.finish()
    fin["cores"] = {str(c): run.hif.read(gcrtl.RA_FLAGS0 + 0x10 * c, 1)[0] for c in extra}
    rx_avail, tx_free = run.counts()
    return {"s_r": s_r, "end_cycle": c_end - s_r, "over_budget": over, "budget": budget, "D": dur, "tx": pre,
            "ref_start_ns": t0, "final_reads": reads, "finish": fin, "counts": {"rx_avail": rx_avail, "tx_free": tx_free},
            "cores": [0] + extra, "fixed": fixed, "plan_ignored": odd}


@cocotb.test(timeout_time=int(os.environ.get("GC_TIMEOUT_S", "20000")) * 1000, timeout_unit="ms")
async def d2_run(dut):
    proto = os.environ["D2_PROTO"]
    hostcal = os.environ.get("D2_HOSTCAL") == "1"
    if proto == "sdhost":
        import sd_card
        import sd_ref as refmod
        import sd_spec as sp
        import sd_synth as syn
        lines, od, dflt = syn.LINES, 0x00, 0x06
    elif proto == "iec":
        import iec_dev
        import iec_ref as refmod
        import iec_spec as sp
        import iec_synth as syn
        lines, od, dflt = syn.LINES, 0x70, 0x00
    else:
        raise ValueError(f"D2_PROTO={proto!r}")
    row = sp.parse_row(os.environ["D2_ROW"])
    dut.pad_mode.value = 0                       # pads first: before the reset release (r4)
    dut.od_mask.value = od
    dut.dflt.value = dflt
    dut.ext_en.value = 0
    dut.ext_val_r.value = 0
    dut.peer_pull_r.value = 0
    dut.h_lo.value = 0
    o = gcrtl.Origin(dut)
    sim = d2bench.BenchSim(dut, lines, o)
    prep = {}
    if proto == "sdhost":
        io = sim.io("peer")
        sim.add("card", sd_card.run(io, row, prep), io, 1)
    else:
        for name, gen, io in iec_dev.agents(lambda: sim.io("peer"), row, prep):
            sim.add(name, gen, io, 1)
    ref = None
    if hostcal:
        rio, rrep = sim.io("ref"), {}
        ref = {"gen": refmod.run(rio, row, rrep), "io": rio, "rep": rrep}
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
    plan = json.load(open(os.environ["D2_PLAN"]))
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
        exp = sp.expect(row)
        if proto == "sdhost":
            tx = [0x0100 | row["pat"]]
            n_want = len(sp.rx_words(exp, sp.REF_FORMAT))
        else:
            f = sp.check_tx_format(plan.get("tx_format"))
            if f:
                raise gcrtl.GcError(f[0])
            tx = sp.tx_words(row, plan["tx_format"])
            n_want = len(sp.rx_expect(exp, sp.REF_RX))
        if hostcal:
            tx = []
        res.update({"D": dur, "n_want": n_want})
        run = gcrtl.Run(h, plan, o)

        def body(hh):
            return host(run, sim, plan, row, tx, n_want, dur, ref)
        res["info"] = await hostdrv.bridge(body)(h)
        res["finish"] = res["info"]["finish"]
        res["over_budget"], res["budget"] = res["info"]["over_budget"], res["info"]["budget"]
        res["complete"] = True
    except Exception as e:  # noqa: BLE001 - every failure is the run's result (rc), never a pass
        import traceback
        res["error"] = f"{type(e).__name__}: {e}"
        res["traceback"] = traceback.format_exc()[-3000:]
    s_r = getattr(run, "s_r", None)
    errs = d2bench.errors_of(sim)
    peer = dict(prep)
    peer["error"] = errs[0] if errs else peer.get("error")
    peer["errors"] = errs
    res.update({"origin_ps": o.t_ps, "origin_tb_cyc": o.cyc, "s_r": s_r, "pushes": run.pushes if run else [],
                "pops": run.pops if run else [], "poplog": run.poplog if run else [], "notes": run.notes if run else [],
                "frames": len(h.frames), "peer": peer, "drives": sim.bus.log, "bench_passes": sim.passes,
                "padmon": {"checks": mon.checks, "errors": mon.errors}, "wall_s": round(time.time() - w0, 1),
                "ref": ref["rep"] if ref is not None else None})
    out = os.environ["D2_OUT"]
    try:
        res["pins_off"] = rec.write(os.path.join(out, "pins.txt"), o.t_ps, clk, s_r)
    except Exception as e:  # noqa: BLE001
        res["error"] = res["error"] or f"pins: {type(e).__name__}: {e}"
        res["complete"] = False
    with open(os.path.join(out, "result.json"), "w") as f:
        json.dump(res, f, indent=1, default=str)
    info = res.get("info") or {}
    line = (f"D2SIM run={row['key']} proto={proto} complete={res['complete']} s_r={s_r} frames={res['frames']} "
            f"pops={len(res['pops'])} want_words={res.get('n_want')} D={res.get('D')} budget={info.get('budget')} "
            f"end_cycle={info.get('end_cycle')} over_budget={info.get('over_budget')} peer_done={peer.get('done')} "
            f"hostcal={int(hostcal)} ref_done={(ref['rep'].get('done') if ref else None)} wall_s={res['wall_s']}"
            + (f" error={res['error'][:300]}" if res["error"] else "")
            + (f" peer_error={str(peer['error'])[:300]}" if peer.get("error") else ""))
    print(line, flush=True)
    dut._log.info(line)

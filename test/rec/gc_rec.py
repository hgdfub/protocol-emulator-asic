"""W7-A3 G-C module of the merged bench (role 乙; docs/plans/w7-a3/README.md §2, W定11): one G-C row on the merged top
tb_host (test/rec/tb_rec.v), driven by the W7-A2 case path and recorded in the same simulation.

The case path is docs/plans/w7-a2/gc/gc_tests.run_case unchanged (the frozen W7-A2 files are imported, not copied):
the cocotb host of test/host (hostdrv.Host, the good A.2.4 host of seed gcplan.GC_SEED at T = the measured clock),
the live peers, gcrtl's host policies. Only the class gcrtl.Run is replaced, inside this process, by RecRun (a
subclass) whose
  load()    adds the record prologue after h0.bringup (reset, NOP until S.BUSY = 0) and before HIFCLR: RECCFG (REC_CFG0
            of the spec, REC_CFG1 0; 5 bytes, ACK 0xFA), the trace map (WCFG chip a = 0: OSEL_UO_A 0x460F, OSEL_UO_B
            0x4C12 - FRAME uo_out[0], TRACE[0-2] uo_out[1-3], TRACE[3] uo_out[5]) and READ 0x38 (2 words), sent
            through a plain hostif.HostIf (not gcrtl's LogIf, so they are not configuration events of the G-C judge);
            the plan's chip WCFG words of OSEL_UO_B (address 0x01) are written ORed with 0x4C12 (uo_out[4] keeps the
            plan's select, the trace selects stay); a plan word at address 0x00 (OSEL_UO_A) or an OSEL_UO_B word with
            a trace field set is refused (GcError: not in the contract's table)
  epilogue() (not finish: W7-A2's finish is unchanged, and the G-C case ends where W7-N2's did) after run_case has
            returned, through its own hostdrv.bridge: RECCLOSE (ACK 0xF7), READ REC_STAT (0x42) until STATE 2 and
            CHAIN_EMPTY (value & 0x0F = 0x0A; at most 400 frames, 64 host steps apart), 20 idle steps. The simulation
            time when run_case returned (W7-N2's dump ended there) is result.json gc_end_ps; gcjudge_rec.py cuts the
            judge's pin dump there (batch 1: the epilogue in finish moved the judge view's end, W-02.9E1.3M.p25).
The steps of the spec (REC_SPEC, a kind gc spec) give REC_CFG0, the map words and the epilogue bounds; the module
checks that the spec's prologue and epilogue steps are the ones it sends.
After run_case (which writes GC_OUT/result.json as W7-A2) and the epilogue the module adds to result.json the keys
RECVERDICT reads (driver_version, marks {reccfg, map, recclose: frame index}, saved {id, host_frames, rec_stat_end},
end_cycle), gc_end_ps and
plan_sha256 (the sha256 of GC_PLAN), writes host-frames.json (the host's own write log: per frame c0, mosi, miso) and
ends the logs (fin = 1). frames.json is made after the simulation from the pin log by test/rec/gcframes.py, which
compares it with host-frames.json.
Environment: REC_SPEC, GC_PLAN, GC_OUT (= the run folder: pins, probe, pins.vcd, result.json), HOST_SEED (default
gcplan.GC_SEED), GC_TIMEOUT_S. The tb's +maxcyc bounds the run; every host loop is bounded."""
import copy
import hashlib
import json
import os
import sys

import cocotb
from cocotb.triggers import FallingEdge
from cocotb.utils import get_sim_time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("HOST_REPO", os.path.abspath(os.path.join(HERE, "..", "..")))
for _d in ("docs/plans/w7-a2/gc", "test/host", "fw/host"):
    _p = os.path.join(REPO, _d)
    if _p not in sys.path:
        sys.path.insert(0, _p)
import gcplan  # noqa: E402
import gcrtl  # noqa: E402
import gc_tests  # noqa: E402  (module object only: its cocotb test is not one of this module's tests)
import delays  # noqa: E402
import hostdrv  # noqa: E402
import hostif  # noqa: E402
from hostdrv import Host  # noqa: E402

DRIVER_VERSION = "w7a3-gc-2"
OSEL_A, OSEL_B = 0x460F, 0x4C12
TRACE_B_FIELDS = 0x1F | (0x1F << 10)          # OSEL_UO_B fields of uo_out[3] and uo_out[5] (isa §9.5)
ACK_RECCFG, ACK_RECCLOSE = 0xFA, 0xF7


class RecError(gcrtl.GcError):
    """a record-bench condition the run could not meet (the run's failure, never a pass)"""


def spec_parts(spec):
    """(cfg0, map words, poll step) from a kind gc spec, after checking its prologue/epilogue steps."""
    st = spec["steps"]
    ops = [s["op"] for s in st]
    want = ["reset", "nop_until_ready", "frame", "frame", "read", "host_frames", "frame", "poll", "idle"]
    if ops != want:
        raise RecError(f"spec steps {ops} are not the kind gc steps {want}")
    if st[2]["kind"] != "reccfg" or st[2]["args"][1] != 0 or st[2]["args"][0] != spec["cfg0"]:
        raise RecError(f"spec step 2 {st[2]} is not RECCFG cfg0 {spec['cfg0']:#06x}, 0")
    if st[3]["kind"] != "wcfg" or st[3]["args"] != [3, 0, [OSEL_A, OSEL_B]]:
        raise RecError(f"spec step 3 {st[3]} is not the trace map WCFG chip 0 [{OSEL_A:#06x}, {OSEL_B:#06x}]")
    if st[4]["ra"] != 0x38 or st[4]["n"] != 2 or st[6]["kind"] != "recclose":
        raise RecError("spec steps 4/6 are not READ 0x38 (2 words) / RECCLOSE")
    p = st[7]
    if p["ra"] != 0x42 or p["mask"] != 0x0F or p["value"] != 0x0A:
        raise RecError(f"spec step 7 {p} is not the REC_STAT poll (0x42, mask 0x0F, value 0x0A)")
    return spec["cfg0"], [OSEL_A, OSEL_B], p


def merge_chip_cfg(chip_cfg):
    """the plan's chip WCFG bursts with OSEL_UO_B words ORed with the trace selects (contract §2)."""
    out = []
    for a, vs in chip_cfg:
        nv = []
        for i, v in enumerate(vs):
            addr = a + i
            if addr == 0x00:
                raise RecError(f"the plan writes OSEL_UO_A (0x{v:04X}): the trace map owns it (contract §2)")
            if addr == 0x01:
                if v & TRACE_B_FIELDS:
                    raise RecError(f"the plan's OSEL_UO_B 0x{v:04X} sets uo_out[3] or uo_out[5]: trace pads")
                v |= OSEL_B
            nv.append(v)
        out.append([a, nv])
    return out


class RecRun(gcrtl.Run):
    SPEC = None                         # set by the test before run_case

    def __init__(self, h, plan, origin):
        plan = copy.deepcopy(plan)
        self.plan_chip_cfg = plan.get("chip_cfg", [])
        plan["chip_cfg"] = merge_chip_cfg(self.plan_chip_cfg)
        super().__init__(h, plan, origin)
        self.cfg0, self.map_words, self.poll = spec_parts(self.SPEC)
        self.rec = {"marks": {}, "saved": {}}

    def prologue(self):
        h = self.h
        raw = hostif.HostIf(h.xfer)
        r0, r1 = self.cfg0, 0
        miso = raw.exchange([0x05, r0 >> 8, r0 & 0xFF, r1 >> 8, r1 & 0xFF])
        if len(miso) < 2 or miso[1] != ACK_RECCFG:
            raise RecError(f"RECCFG 0x{r0:04X}: MISO byte 1 {miso[1:2].hex()}, ACK 0x{ACK_RECCFG:02X} expected")
        self.rec["marks"]["reccfg"] = len(h.frames) - 1
        raw.wcfg(3, 0x00, self.map_words)
        self.rec["marks"]["map"] = len(h.frames) - 1
        self.rec["saved"]["id"] = raw.read(0x38, 2)
        self.host_first = len(h.frames)

    def load(self, prefill, core=0):
        orig = gcrtl.h0.bringup

        def bringup_then_prologue(h):
            r = orig(h)
            self.prologue()
            return r
        gcrtl.h0.bringup = bringup_then_prologue
        try:
            return super().load(prefill, core)
        finally:
            gcrtl.h0.bringup = orig

    def epilogue(self):
        h = self.h
        self.rec["saved"]["host_frames"] = [self.host_first, len(h.frames) - self.host_first]
        raw = hostif.HostIf(h.xfer)
        raw.recclose()
        self.rec["marks"]["recclose"] = len(h.frames) - 1
        p = self.poll
        for _ in range(int(p["max"])):
            w = raw.read(0x42, 1)[0]
            if w & p["mask"] == p["value"]:
                self.rec["saved"][p.get("save", "poll")] = w
                break
            h.s_idle(int(p.get("gap", 64)))
        else:
            raise RecError(f"REC_STAT & 0x{p['mask']:X} != 0x{p['value']:X} after {p['max']} READs")
        h.s_idle(20)


@cocotb.test(timeout_time=int(os.environ.get("GC_TIMEOUT_S", "20000")) * 1000, timeout_unit="ms")
async def gc_rec_run(dut):
    with open(os.environ["REC_SPEC"]) as f:
        spec = json.load(f)
    if spec.get("kind") != "gc":
        raise AssertionError(f"REC_SPEC {spec.get('name')} is not a kind gc spec")
    dut.drv_direct.value = 0
    seed = int(os.environ.get("HOST_SEED", str(gcplan.GC_SEED)))
    if seed != spec.get("host_seed"):
        raise AssertionError(f"HOST_SEED {seed} is not the spec's host_seed {spec.get('host_seed')}")
    clk = await hostdrv.use_clock(dut)
    print(f"HOSTCLOCK clk_ps={clk} T_ns={clk / 1000:.1f} D_spi={delays.D_SPI} G_cycles={delays.T_CSH + delays.T_CSW}",
          flush=True)
    if clk != spec["period_ns"] * 1000:
        raise AssertionError(f"clock {clk} ps is not the spec's period {spec['period_ns']} ns")
    d = delays.draw(seed)
    p = delays.params("good", d, "on")
    print(delays.describe(p, seed), flush=True)
    host = Host(dut, p, seed)
    host.apply_params()
    RecRun.SPEC = spec
    made = []
    orig_run = gcrtl.Run

    class Made(RecRun):
        def __init__(self, *a):
            super().__init__(*a)
            made.append(self)
    gcrtl.Run = Made
    try:
        await gc_tests.run_case(dut, host, seed)
    finally:
        gcrtl.Run = orig_run
    try:
        gc_end_ps = int(get_sim_time(unit="ps"))
    except TypeError:
        gc_end_ps = int(get_sim_time(units="ps"))
    run = made[0] if made else None
    rec_error = None
    if run is not None and getattr(run, "h", None) is not None:
        try:
            await hostdrv.bridge(lambda h: run.epilogue())(host)
        except Exception as e:  # noqa: BLE001  reported in result.json and the GCREC line; the test fails below
            rec_error = f"epilogue: {type(e).__name__}: {e}"
    else:
        rec_error = "no RecRun made (the case never loaded)"
    out = os.environ["GC_OUT"]
    for _ in range(4):
        await FallingEdge(dut.clk)
    dut.fin.value = 1
    await FallingEdge(dut.clk)
    await FallingEdge(dut.clk)
    rp = os.path.join(out, "result.json")
    res = json.load(open(rp))
    res.update({"gc_end_ps": gc_end_ps, "rec_error": rec_error, "driver_version": DRIVER_VERSION,
                "marks": run.rec["marks"] if run else {},
                "saved": run.rec["saved"] if run else {}, "end_cycle": hostdrv.ival(dut.cyc.value),
                "plan_sha256": hashlib.sha256(open(os.environ["GC_PLAN"], "rb").read()).hexdigest(),
                "rec_chip_cfg": run.plan["chip_cfg"] if run else None})
    with open(rp, "w") as f:
        json.dump(res, f, indent=1, default=str)
    with open(os.path.join(out, "host-frames.json"), "w") as f:
        json.dump(host.frames, f)
    line = (f"GCREC run={spec['name']} complete={res.get('complete')} frames={len(host.frames)} "
            f"marks={res['marks']} end_cycle={res['end_cycle']} gc_end_ps={gc_end_ps}"
            + (f" error={res['error'][:300]}" if res.get("error") else "") + (f" rec_error={rec_error[:300]}" if rec_error
                                                                               else ""))
    print(line, flush=True)
    if not res.get("complete") or rec_error:
        raise AssertionError("GCREC FAIL " + str(res.get("error") or rec_error)[:500])

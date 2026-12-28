"""W7-D part 1 (role 乙): cocotb test module of the two-host differential bench (tb_diff.v; interface
docs/plans/w7-d/HOST-API.md). One simulation runs ONE host over the scenario list; the comparator
(tools/host2diff/host2diff.py) compares two such runs.

For every scenario, in the order of SCENARIOS.md: the bench resets the chip (rst_n low 11 clock cycles with CS_n high,
SCK low, MOSI low; hostdrv.Host.reset), calls the host's run(scenario, link) in a cocotb.bridge thread, then (whatever
the host did) drives CS_n high and SCK low, waits 16 host steps and reads the final register values with one READ
frame of its own (RA 0x00, 70 words: 0x00-0x45) through hostdrv's frame (the cocotb host's pin code, identical in
every run). The probe of tb_diff.v writes the pin and OP-bus events to probe.txt; the bench writes run.json after
every scenario (complete = true only after the last one):
  {"meta": {...}, "complete": bool,
   "scenarios": [{"id", "sha", "status": done|abort|host-error|no-host|bad-report, "why", "start_cyc", "release_cyc",
                  "host_end_cyc", "dump_cyc", "end_cyc", "ticks", "wall_s", "report": <the host's return value>,
                  "dump": {"mosi", "miso", "regs": [70 words] | null}}]}
Environment:
  DIFF_HOST        path of the host module (a file defining run(scenario, link))
  DIFF_SCENARIOS   path of SCENARIOS.md, or of docs/plans/w7-d/min/SCENARIOS-min.md (W7-D part 5: the host then
                   gets the min objects, meta.scenario_list = "min"; HOST-API-min);  DIFF_ONLY  comma-separated
                   scenario ids (default all)
  DIFF_OUT         output directory (run.json; the runner passes +probe=DIFF_OUT/probe.txt)
  HOST_SEED        seed of the A.2.4 delays and the host step phase (test/host/delays.py), default 20261215
  DIFF_NATIVE      1: the link also offers native_frame/native_idle (hostdrv's own aframe; host 1 calibration)
  DIFF_BUDGET      cycles per scenario from its reset release (default 400000); past it link.tick raises Abort, and
                   the scenario's status is "abort" whatever the host does after it (W7-D part 5, blind case
                   hb-catch-abort: a host that catches link.Abort and returns is still recorded "abort")
  DIFF_LABEL, DIFF_CHIP, DIFF_CHIP_SHA   recorded in meta
The test itself fails only on a bench error (the host's failures are recorded, not raised)."""
import hashlib
import importlib.util
import json
import os
import sys
import time
import traceback

import cocotb
from cocotb.triggers import ReadOnly

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.environ.get("DIFF_REPO", os.path.join(HERE, "..", "..")))
sys.path.insert(0, os.path.join(REPO, "test", "host"))
sys.path.insert(0, HERE)
import delays  # noqa: E402
import hostdrv  # noqa: E402
import scen  # noqa: E402

RESET_CYCLES = 10           # hostdrv.Host.reset(10): rst_n low for 11 falling clock edges
DUMP_RA, DUMP_N = 0x00, 0x46
SETTLE_STEPS = 16


class BenchAbort(Exception):
    """raised into the host by link.tick / link.reset when the scenario cannot go on (cycle budget passed, MISO X/Z,
    a pin value that is not 0 or 1). An Exception (the cocotb bridge carries exceptions of that class, as hostdrv's
    MisoX and Bound in the H0 tests); HOST-API section 2 requires the host to let it propagate. After it, every
    later tick or reset raises it again at once."""


class Link:
    Abort = BenchAbort

    def __init__(self, host, limit, native):
        self.h = host
        self.t_ps = host.T
        self.d_spi = delays.D_SPI
        self.limit = limit
        self.t_next = None
        self.dead = None
        self.ticks = 0
        self.tick = hostdrv._resume(self._atick)
        self.reset = hostdrv._resume(self._areset)
        if native:
            self.native_frame = hostdrv._resume(self._anative)
            self.native_idle = hostdrv._resume(self._anidle)

    def _die(self, why):
        self.dead = why
        raise BenchAbort(why)

    def _bound(self):
        if self.h.cyc() > self.limit:
            self._die(f"cycle budget passed at cycle {self.h.cyc()} (limit {self.limit})")

    async def _atick(self, cs_n, sck, mosi):
        if self.dead:
            raise BenchAbort(self.dead)
        for name, v in (("cs_n", cs_n), ("sck", sck), ("mosi", mosi)):
            if type(v) is not int or v not in (0, 1):
                self._die(f"tick: {name} = {v!r} is not 0 or 1")
        t = self.t_next
        if t < hostdrv.now_ps():
            self._die(f"tick at {t} ps is in the past")
        await self.h.wait_until(t)
        self.h._pins(cs=cs_n, sck=sck, mosi=mosi)
        await ReadOnly()
        ch = str(self.h.dut.h_miso.value).lower()
        self.t_next = t + self.t_ps
        self.ticks += 1
        if ch not in ("0", "1"):
            self._die(f"MISO at the host is {ch!r} at cycle {self.h.cyc()}")
        self._bound()
        return int(ch)

    async def _areset(self):
        if self.dead:
            raise BenchAbort(self.dead)
        await self.h.wait_until(self.t_next)
        await self.h.reset(RESET_CYCLES)
        self.t_next = self.h.grid_after(hostdrv.now_ps())
        self._bound()

    async def _anative(self, out, cut=None):
        if self.dead:
            raise BenchAbort(self.dead)
        try:
            m = await self.h.aframe(out, cut)
        except hostdrv.MisoX as e:
            self._die(str(e))
        self.t_next = self.h.grid_after(hostdrv.now_ps())
        self._bound()
        return bytes(m), self.h.frames[-1]["miso_bits"]

    async def _anidle(self, n):
        if self.dead:
            raise BenchAbort(self.dead)
        await self.h.idle(n)
        self.t_next = self.h.grid_after(hostdrv.now_ps())
        self._bound()


def _sha_file(p):
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _load_host(path):
    spec = importlib.util.spec_from_file_location("diff_host_under_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if not callable(getattr(mod, "run", None)):
        raise RuntimeError(f"{path} defines no run(scenario, link)")
    return mod


def _write(out, rec):
    tmp = os.path.join(out, "run.json.tmp")
    with open(tmp, "w") as f:
        json.dump(rec, f, indent=1)
    os.replace(tmp, os.path.join(out, "run.json"))


@cocotb.test()
async def diff_run(dut):
    tb = dut.tb
    clk = await hostdrv.use_clock(tb)
    seed = int(os.environ.get("HOST_SEED", "20261215"))
    p = delays.params("good", delays.draw(seed), "on")
    host = hostdrv.Host(tb, p, seed)
    host.apply_params()
    out = os.environ["DIFF_OUT"]
    native = os.environ.get("DIFF_NATIVE", "0") == "1"
    budget = int(os.environ.get("DIFF_BUDGET", "400000"))
    md = os.environ["DIFF_SCENARIOS"]
    scens, lst = scen.load_any(md)
    only = [x for x in os.environ.get("DIFF_ONLY", "").split(",") if x]
    if only:
        unknown = set(only) - {s["id"] for s in scens}
        if unknown:
            raise AssertionError(f"DIFF_ONLY names unknown scenarios {sorted(unknown)}")
        scens = [s for s in scens if s["id"] in only]
    hpath = os.path.abspath(os.environ["DIFF_HOST"])
    hdir = os.path.dirname(hpath)
    meta = {"label": os.environ.get("DIFF_LABEL", ""), "host": hpath,
            "host_files": {f: _sha_file(os.path.join(hdir, f)) for f in sorted(os.listdir(hdir)) if f.endswith(".py")},
            "native": native, "seed": seed, "params": p, "clk_ps": clk, "budget": budget,
            "chip": os.environ.get("DIFF_CHIP", ""), "chip_sha256": os.environ.get("DIFF_CHIP_SHA", ""),
            "scenarios_md_sha256": _sha_file(md), "scenario_list": lst, "dump": [DUMP_RA, DUMP_N], "reset_cycles": RESET_CYCLES,
            "settle_steps": SETTLE_STEPS}
    print("DIFFBENCH " + delays.describe(p, seed) + f" native={int(native)} host={hpath}", flush=True)
    rec = {"meta": meta, "complete": False, "scenarios": []}
    _write(out, rec)
    mod, load_err = None, None
    try:
        mod = _load_host(hpath)
    except Exception as e:  # noqa: BLE001 - a host that does not load is recorded (status no-host), not raised
        load_err = f"{type(e).__name__}: {e}"
    for sc in scens:
        w0 = time.time()
        r = {"id": sc["id"], "sha": scen.sha(sc), "status": None, "why": None}
        r["start_cyc"] = host.cyc()
        await host.wait_until(host.grid_after(hostdrv.now_ps()))
        await host.reset(RESET_CYCLES)
        r["release_cyc"] = host.rst_release
        link = Link(host, host.rst_release + budget, native)
        link.t_next = host.grid_after(hostdrv.now_ps())
        report = None
        if mod is None:
            r["status"], r["why"] = "no-host", load_err
        else:
            arg = json.loads(json.dumps(sc))
            try:
                report = await hostdrv.bridge(mod.run)(arg, link)
                r["status"] = "done"
            except BenchAbort as e:
                r["status"], r["why"] = "abort", str(e)
            except Exception as e:  # noqa: BLE001 - the host's own failure is its result
                r["status"] = "host-error"
                r["why"] = f"{type(e).__name__}: {e} | " + traceback.format_exc(limit=6).replace("\n", " | ")[-1500:]
            if link.dead and r["status"] != "abort":
                r["status"], r["why"] = "abort", f"{link.dead}; the host returned anyway (status was {r['status']})"
        r["host_end_cyc"] = host.cyc()
        r["ticks"] = link.ticks
        try:
            json.dumps(report)
            r["report"] = report
        except (TypeError, ValueError) as e:
            r["status"], r["why"], r["report"] = "bad-report", f"report is not JSON: {e}", None
        t = link.t_next if link.t_next is not None and link.t_next >= hostdrv.now_ps() else host.grid_after(
            hostdrv.now_ps())
        await host.wait_until(t)
        host._pins(cs=1, sck=0, mosi=0)
        await host.idle(SETTLE_STEPS)
        r["dump_cyc"] = host.cyc()
        out_b = bytes([0x02, DUMP_RA, 0x00] + [0x00] * (2 * DUMP_N))
        try:
            m = await host.aframe(out_b)
            regs = None
            if len(m) == len(out_b) and m[1] == 0xFD and m[2] == 0x5A:
                regs = [(m[3 + 2 * j] << 8) | m[4 + 2 * j] for j in range(DUMP_N)]
            r["dump"] = {"mosi": out_b.hex(), "miso": m.hex(), "regs": regs}
        except hostdrv.MisoX as e:
            r["dump"] = {"mosi": out_b.hex(), "miso": None, "regs": None, "why": str(e)}
        r["end_cyc"] = host.cyc()
        r["wall_s"] = round(time.time() - w0, 1)
        rec["scenarios"].append(r)
        _write(out, rec)
        print(f"DIFFSCEN id={sc['id']} status={r['status']} cycles={r['end_cyc'] - r['start_cyc']} "
              f"ticks={r['ticks']} wall_s={r['wall_s']}" + (f" why={str(r['why'])[:200]}" if r["why"] else ""),
              flush=True)
    rec["complete"] = True
    _write(out, rec)
    print(f"DIFFBENCH DONE scenarios={len(rec['scenarios'])}", flush=True)

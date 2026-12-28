"""W7-A2 cocotb test module of test/host/tb_host.v (role 乙; docs/plans/w7-a2/README.md §2). One test, gc_run:
  GC_MODE=case  one W3 case on the chip from its plan (GC_PLAN = gc_prep.py's plan.json); writes GC_OUT/result.json
                (complete = true only when the host finished; error = the exception otherwise)
  GC_MODE=marg  H0 (test/host/H0.txt) with one marginal host row of README §6 (GC_ROW: tio_in, tio_out, early_in,
                early_out = test/host/marginal.py unchanged; late_in, late_out = marglate.py); writes result.json as
                test/host/host_tests.run_h0
The good A.2.4 host of seed HOST_SEED (default gcplan.GC_SEED), at T = the run's chip clock period (W7-A1c: measured
first, hostdrv.use_clock). The tb's +maxcyc bounds every run."""
import json
import os
import sys
import time

import cocotb

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gcplan  # noqa: E402
import gcrtl  # noqa: E402  (puts fw/host, test/host, test/proto_model on sys.path)
import delays  # noqa: E402
import hostdrv  # noqa: E402
from hostdrv import Host  # noqa: E402


def write_json(name, obj):
    with open(os.path.join(os.environ["GC_OUT"], name), "w") as f:
        json.dump(obj, f, indent=1, default=str)


async def run_case(dut, host, seed):
    plan = json.load(open(os.environ["GC_PLAN"]))
    proto = plan["proto"]
    o = gcrtl.Origin(dut)
    cocotb.start_soon(o.run())
    dut.ui3_use.value = 1                    # the UART RX pad idles high from time 0 (W3: pad 0 ui_in_3 1)
    dut.ui3_peer.value = 1
    peer = mon = None
    if proto == "spi":
        pp = plan["peer"]
        cpol, cpha = plan["spi"]["cpol"], plan["spi"]["cpha"]
        dut.pad_mode.value = 1
        dut.od_mask.value = 0
        dut.dflt.value = (1 << pp["cs_j"]) | (cpol << pp["sck_j"])          # CS_n pull-up, SCK at CPOL, MOSI down
        dut.ext_en.value = 1 << pp["miso_j"]
        peer = gcrtl.SpiMisoLive(dut, pp["sck_j"], pp["cs_j"], cpol, cpha, plan["spi"]["word_bits"],
                                 plan["spi"]["bit_order"], pp["h"], plan["clk"], pp["words"])
        cocotb.start_soon(peer.run())
    elif proto == "i2c":
        import gci2c
        peer, mon = gci2c.bench(dut, plan, o)
    run = gcrtl.Run(host, plan, o)
    res = {"run": plan["run"], "proto": proto, "seed": seed, "params": host.p, "complete": False, "error": None}
    w0 = time.time()

    def body(h):
        if proto == "uart" and plan["direction"] == "tx":
            info = {"end": gcrtl.uart_tx(run)}
        elif proto == "uart":
            info = gcrtl.uart_rx(run, dut)
        elif proto == "spi":
            info = gcrtl.spi(run, dut)
        else:
            import gci2c
            info = gci2c.host(run, dut, peer)
        info["finish"] = run.finish()
        return info
    try:
        info = await hostdrv.bridge(body)(host)
        res["complete"] = True
        res["info"] = info
    except Exception as e:  # noqa: BLE001 - every failure is the run's result (rc), never a pass
        import traceback
        res["error"] = f"{type(e).__name__}: {e}"
        res["traceback"] = traceback.format_exc()[-3000:]
    res.update({"origin_ps": o.t_ps, "origin_tb_cyc": o.cyc, "s_r": getattr(run, "s_r", None),
                "pushes": run.pushes, "pops": run.pops, "poplog": run.poplog, "notes": run.notes, "frames": len(host.frames),
                "wall_s": round(time.time() - w0, 1)})
    try:
        res["ops"] = run.ops_for_events() if run.hif is not None else []
    except Exception as e:  # noqa: BLE001
        res["ops"] = []
        res["error"] = res["error"] or f"ops: {type(e).__name__}: {e}"
    if peer is not None and hasattr(peer, "report"):
        res["peer"] = peer.report()
    if mon is not None:
        res["padmon"] = {"errors": mon.errors[:20], "verdict": mon.verdict()}
    write_json("result.json", res)
    line = (f"GCSIM run={plan['run']} complete={res['complete']} s_r={res['s_r']} frames={res['frames']} "
            f"pops={len(run.pops)} wall_s={res['wall_s']}" + (f" error={res['error'][:300]}" if res["error"] else ""))
    print(line, flush=True)
    dut._log.info(line)


async def run_marg(dut, seed, d):
    import host_tests
    import marginal
    import marglate
    row = os.environ["GC_ROW"]
    p = marginal.params(row, d) if row in marginal.NAMES else marglate.params(row, d)
    line = marginal.describe(p, seed) if row in marginal.NAMES else marglate.describe(p, seed)
    print(line, flush=True)
    host = Host(dut, p, seed)
    host.apply_params()
    os.environ["HOST_OUT"] = os.environ["GC_OUT"]
    await host_tests.run_h0(dut, host, row, "on", seed)


@cocotb.test(timeout_time=int(os.environ.get("GC_TIMEOUT_S", "20000")) * 1000, timeout_unit="ms")
async def gc_run(dut):
    seed = int(os.environ.get("HOST_SEED", str(gcplan.GC_SEED)))
    clk = await hostdrv.use_clock(dut)          # W7-A1c: the host's T = this run's chip clock period
    print(f"HOSTCLOCK clk_ps={clk} T_ns={clk / 1000:.1f} D_spi={delays.D_SPI} G_cycles={delays.T_CSH + delays.T_CSW}",
          flush=True)
    d = delays.draw(seed)
    mode = os.environ.get("GC_MODE", "case")
    if mode == "marg":
        await run_marg(dut, seed, d)
        return
    p = delays.params("good", d, "on")
    line = delays.describe(p, seed)
    print(line, flush=True)
    host = Host(dut, p, seed)
    host.apply_params()
    await run_case(dut, host, seed)

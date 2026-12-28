"""W11-JUDGE-B2 cocotb test module of test/host/tb_host.v (role 己; docs/plans/w11/judge-b2/PROFILE.md §0). One test,
b2_run: one row (B2_ROW of B2_ROWS = lists/rows.json) on the chip from a firmware plan (B2_PLAN, schema tb-b2-plan/1,
checked by test/judges/tb_b2/b2plan.py before anything runs); writes B2_OUT/result.json and B2_OUT/pins.txt (the r4
pin log with the start mark); the pin dump is tb_host's +dumpvcd (run-b2.sh).

Bench (tb_host unchanged): pad_mode 0, od_mask 0, dflt 0, ext_en 0; h_lo = the row's idle input levels from time 0,
put back after the host's reset writes 0 (b2peer.restore_idle). The host is the good A.2.4 host of seed
gcplan.GC_SEED at T = the clock period, through gcrtl.Run of the W7-A2 G-C bench (unchanged; origin = b2peer.EdgeOrigin):
bring-up, HIFCLR, WPROG core 0, cfg_bursts, chip_cfg, regs, HIF_CRC check, prefill, START (= s_r, the start mark S).
Then the peer (b2peer.Driver) plays the row's stimulus from S, and the host makes the row's own actions (PROFILE §0.3:
nec_tx pushes, timed pops, X reads) at S + at; at S + end_ns the plan's reads, gcrtl.Run.finish (FLAGS, drain,
CHIP_STAT, HIF_ERR) and a READ of PARAM. The pin log comes from b2peer.PinRec's value-change events (b2pins)."""
import json
import os
import sys
import time

import cocotb

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("HOST_REPO", os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", "..")))
for _d in (os.path.join(REPO, "test", "judges", "tb_b2"), os.path.join(REPO, "tools", "gd", "tests", "cal"),
           os.path.join(REPO, "docs", "plans", "w7-a2", "gc")):
    if _d not in sys.path:
        sys.path.insert(0, _d)
import calplan as cp  # noqa: E402  (W9-GD, unchanged)
import gcplan  # noqa: E402
import gcrtl  # noqa: E402  (puts fw/host, test/host, test/proto_model on sys.path)
import delays  # noqa: E402
import hostdrv  # noqa: E402
from hostdrv import Host  # noqa: E402
import b2prof as P  # noqa: E402
import b2plan  # noqa: E402
import b2rows  # noqa: E402
import b2pins  # noqa: E402
import b2peer  # noqa: E402


def actions(row):
    """[(at_ns, kind, payload)] of the bench's own host actions (PROFILE §0.3), in time order"""
    p = row["proto"]
    if p == "nec_tx":
        out = [(at, "push", ws) for at, ws in b2rows.nec_tx_pushes(row)]
    elif p == "quad":
        out = [(r["t"], "x", None) for r in b2rows.quad_plan(row)["reads"]]
    else:
        out = [(at, "pop", None) for at in b2rows.pops(row)]
    return sorted(out, key=lambda a: a[0])


def host(run, row, peer, idle, info):
    p = run.plan
    s_r = run.load(p["prefill"])
    if idle.get("error") or idle.get("raised_ps") is None:
        raise gcrtl.GcError(f"input idle levels: {idle.get('error') or 'not put back after the reset'}")
    s_ns = s_r * run.clk
    info.update({"s_r": s_r, "s_ns": s_ns, "pushes": [], "pops": [], "xreads": [], "late": []})
    _, ch = b2rows.stimulus(row)
    back = run.now_ps() - run.o.t_ps
    info["host_back_ns"] = back // 1000 - s_ns
    if ch:
        if back >= (s_ns + ch[0][0]) * 1000:
            raise gcrtl.GcError(f"START at cycle {s_r}: the host returned {back} ps after edge 0, after the first "
                                f"stimulus change at S + {ch[0][0]} ns")
        run.h.s_run(gcrtl.start_task, peer.run(run.o.t_ps, s_ns, ch))
    for at, kind, pl in actions(row):
        due = s_r + -(-at // run.clk)
        c0 = run.wait_cycle(due)
        if c0 > due + 80:
            info["late"].append([kind, at, c0 - s_r])
        if kind == "push":
            n = run.push(pl)
            info["pushes"].append([at, c0, run.now_cycle(), len(pl), n])
            if n != len(pl):
                raise gcrtl.GcError(f"push at S + {at} ns: {n} of {len(pl)} words accepted")
        elif kind == "pop":
            k = len(run.pops)
            run.pop(8)
            info["pops"].append([at, c0, run.now_cycle(), len(run.pops) - k])
        else:
            x = run.hif.read(P.RA_X, 1)[0]
            info["xreads"].append([at, c0, run.now_cycle(), x])
    end = s_r + row["end_ns"] // run.clk
    if run.now_cycle() > end:
        raise gcrtl.GcError(f"the host actions ran past the run end (cycle {run.now_cycle()} > {end})")
    run.wait_cycle(end)
    info["end"] = end
    info["reads"] = [[ra, n, run.hif.read(ra, n)] for ra, n in p["reads"]]
    info["finish"] = run.finish()
    info["param"] = run.hif.read(P.RA_PARAM, 1)[0]
    info["records"] = list(run.pops)
    if ch and (peer.error or not peer.done):
        raise gcrtl.GcError(f"peer: {peer.error or 'not finished by the run end'} ({peer.n}/{len(ch)} changes)")
    info["peer_changes"] = peer.n


@cocotb.test(timeout_time=int(os.environ.get("GC_TIMEOUT_S", "20000")) * 1000, timeout_unit="ms")
async def b2_run(dut):
    rid = os.environ["B2_ROW"]
    row = b2rows.load(os.environ["B2_ROWS"])[rid]
    init, _ = b2rows.stimulus(row)
    idle_lvl = sum(v << b2peer.PAD_BIT[pad] for pad, v in init.items())
    dut.h_lo.value = idle_lvl
    rec = b2peer.PinRec(dut)
    cocotb.start_soon(rec.run())
    seed = int(os.environ.get("HOST_SEED", str(gcplan.GC_SEED)))
    clk = await hostdrv.use_clock(dut)
    print(f"HOSTCLOCK clk_ps={clk} T_ns={clk / 1000:.1f} D_spi={delays.D_SPI}", flush=True)
    d = delays.draw(seed)
    hp = delays.params("good", d, "on")
    print(delays.describe(hp, seed), flush=True)
    h = Host(dut, hp, seed)
    h.apply_params()
    plan = json.load(open(os.environ["B2_PLAN"]))
    res = {"row": rid, "proto": row["proto"], "seed": seed, "complete": False, "error": None}
    bad = b2plan.validate(plan, rid, row)
    o = b2peer.EdgeOrigin(dut)
    cocotb.start_soon(o.run())
    dut.pad_mode.value = 0
    dut.od_mask.value = 0
    dut.dflt.value = 0
    dut.ext_en.value = 0
    dut.ext_val_r.value = 0
    peer = b2peer.Driver(dut, idle_lvl)
    idle = {"raised_ps": None, "error": None}
    cocotb.start_soon(b2peer.restore_idle(dut, idle_lvl, idle))
    run = gcrtl.Run(h, plan, o) if not bad else None
    info = {}
    w0 = time.time()
    if bad:
        res["error"] = "plan: " + "; ".join(bad)
    else:
        try:
            await hostdrv.bridge(lambda hh: host(run, row, peer, idle, info))(h)
            res["complete"] = True
        except Exception as e:  # noqa: BLE001 - every failure is the run's result (rc), never a pass
            import traceback
            res["error"] = f"{type(e).__name__}: {e}"
            res["traceback"] = traceback.format_exc()[-3000:]
    s_r = getattr(run, "s_r", None)
    res.update({"info": info, "origin_ps": o.t_ps, "origin_tb_cyc": o.cyc, "s_r": s_r, "idle": idle,
                "pushes": run.pushes if run else [], "frames": len(h.frames), "wall_s": round(time.time() - w0, 1)})
    out = os.environ["B2_OUT"]
    t_end = hostdrv.now_ps()
    n_end = t_end // clk
    try:
        off = b2pins.offset(clk, o.t_ps, clk)
        text = cp.pinlog_text(b2pins.lines(rec.events, clk, n_end), n_end, off, s_r)
        with open(os.path.join(out, "pins.txt"), "w") as f:
            f.write(text)
        res["pins_off"] = off
    except Exception as e:  # noqa: BLE001
        res["error"] = res["error"] or f"pins: {type(e).__name__}: {e}"
        res["complete"] = False
    res["pin_events"] = len(rec.events)
    with open(os.path.join(out, "result.json"), "w") as f:
        json.dump(res, f, indent=1, default=str)
    cyc = (t_end - (o.t_ps or 0)) // clk
    line = (f"B2SIM row={rid} complete={res['complete']} s_r={s_r} frames={res['frames']} "
            f"records={','.join(f'{x:04X}' for x in info.get('records', [])) or '-'} events={len(rec.events)} "
            f"cycles={cyc} wall_s={res['wall_s']} cyc_per_s={round(cyc / max(res['wall_s'], 0.1))}"
            + (f" error={res['error'][:300]}" if res["error"] else ""))
    print(line, flush=True)
    dut._log.info(line)

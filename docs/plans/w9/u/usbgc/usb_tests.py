"""W9-U cocotb test module of test/host/tb_host.v (role 乙; README.md here). One test, usb_run: one USB run of the
W3 matrix on the chip from its plan (USB_PLAN = usb_prep.py's plan.json); writes USB_OUT/result.json (complete =
true only when the host finished; error = the exception otherwise) and the pin dump (+dumpvcd, run-usb.sh).

The host is the good A.2.4 host of seed gcplan.GC_SEED at T = the run's clock period (as docs/plans/w7-a2/gc/
gc_tests.py), through gcrtl.Run of the W7-A2 G-C bench (unchanged): bring-up, WPROG, the firmware's .config
records, chip OSEL_UIO_A, Y, HIF_CRC check, START. Then the W3 host OPs after START as host_if frames
(usbplan.rtl_actions: XFER pushes, WEVT), then the shift (usbplan.shift_cycles) and the ValentyUSB stimulus on the
D+/D- pads at the shifted ns after edge 0 (tb_host pad model, pad_mode 0, push-pull: ext_en[1:0] = 1, ext_val_r[0]
= D+, ext_val_r[1] = D-; idle J from time 0). After the run's end (the model's run length + shift): READ EVT (0x30)
and PC (0x01), then gcrtl.Run.finish (READ FLAGS, drain the RX FIFO by XFER pops, CHIP_STAT, HIF_ERR)."""
import json
import os
import sys
import time

import cocotb

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("HOST_REPO", os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", "..")))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, "docs", "plans", "w7-a2", "gc"))
import usbplan  # noqa: E402
import gcplan  # noqa: E402
import gcrtl  # noqa: E402  (puts fw/host, test/host, test/proto_model on sys.path)
import delays  # noqa: E402
import hostdrv  # noqa: E402
from hostdrv import Host  # noqa: E402

RA_PC0, RA_EVT = 0x01, 0x30          # isa A.9
J_LEVEL = 0b10                       # ext_val_r[1:0] = (D-, D+): J = D+ 0, D- 1 (low speed)


def line_task(dut, origin, events, state):
    """the shifted stimulus: events [[t_ns, dp, dm]] after edge 0 on ext_val_r[1:0]; errors kept in state"""
    async def run():
        from hostdrv import now_ps, timer_ps
        try:
            for t, dp, dm in events:
                dt = origin.t_ps + t * 1000 - now_ps()
                if dt < 0:
                    raise gcrtl.GcError(f"stimulus change at {t} ns is in the past")
                if dt:
                    await timer_ps(dt)
                dut.ext_val_r.value = (dm << 1) | dp
                state["n"] += 1
            state["done"] = True
        except Exception as e:  # noqa: BLE001 - reported by the host thread
            state["error"] = f"{type(e).__name__}: {e}"
    return run()


def host(r, dut):
    p = r.plan
    s_r = r.load([])
    c_last = s_r
    for act in p["actions"]:
        if act[0] == "push":
            n = r.push(act[1])
            if n != len(act[1]):
                raise gcrtl.GcError(f"push of {len(act[1])} words: {n} accepted")
        else:
            r.hif.wevt(act[1], act[2])
        c_last = r.now_cycle()
    d = usbplan.shift_cycles(s_r, c_last, p["s_m"], p["c_last_m"])
    if p.get("expect_shift") is not None and d != p["expect_shift"]:
        raise gcrtl.GcError(f"shift {d} cycles, the first run had {p['expect_shift']}: the host ACK would be misplaced")
    d_ns = d * r.clk
    ev = [[t + d_ns, dp, dm] for t, dp, dm in p["events"][1:]]
    if ev and ev[0][0] * 1000 + r.o.t_ps <= r.now_ps():
        raise gcrtl.GcError("the shifted stimulus starts before now")
    state = {"n": 0, "done": False, "error": None}
    r.h.s_run(gcrtl.start_task, line_task(dut, r.o, ev, state))
    end = p["n_cycles"] + d
    r.wait_cycle(end)
    if state["error"] or not state["done"]:
        raise gcrtl.GcError(f"stimulus: {state['error'] or 'not finished by the run end'} ({state['n']}/{len(ev)})")
    evt = r.hif.read(RA_EVT, 1)[0]
    pc = r.hif.read(RA_PC0, 1)[0]
    fin = r.finish()
    return {"shift_cycles": d, "shift_ns": d_ns, "s_r": s_r, "c_last_r": c_last, "end": end, "evt": evt, "pc": pc,
            "finish": fin, "stim_events": state["n"]}


@cocotb.test(timeout_time=int(os.environ.get("GC_TIMEOUT_S", "20000")) * 1000, timeout_unit="ms")
async def usb_run(dut):
    seed = int(os.environ.get("HOST_SEED", str(gcplan.GC_SEED)))
    clk = await hostdrv.use_clock(dut)          # W7-A1c: the host's T = this run's chip clock period
    print(f"HOSTCLOCK clk_ps={clk} T_ns={clk / 1000:.1f} D_spi={delays.D_SPI}", flush=True)
    d = delays.draw(seed)
    hp = delays.params("good", d, "on")
    print(delays.describe(hp, seed), flush=True)
    h = Host(dut, hp, seed)
    h.apply_params()
    plan = json.load(open(os.environ["USB_PLAN"]))
    o = gcrtl.Origin(dut)
    cocotb.start_soon(o.run())
    dut.pad_mode.value = 0
    dut.od_mask.value = 0                        # push-pull pads (VPIN_OD reset value 0, cases.script)
    dut.dflt.value = 0
    dut.ext_val_r.value = J_LEVEL                # the host side idles J from time 0 (cases.pad_events: J at 0)
    dut.ext_en.value = 0b11                      # uio[0] = D+, uio[1] = D- (firmware header)
    run = gcrtl.Run(h, plan, o)
    res = {"run": plan["run"], "proto": "usb", "seed": seed, "params": h.p, "complete": False, "error": None}
    w0 = time.time()

    def body(hh):
        info = host(run, dut)
        return info
    try:
        res["info"] = await hostdrv.bridge(body)(h)
        res["complete"] = True
    except Exception as e:  # noqa: BLE001 - every failure is the run's result (rc), never a pass
        import traceback
        res["error"] = f"{type(e).__name__}: {e}"
        res["traceback"] = traceback.format_exc()[-3000:]
    res.update({"origin_ps": o.t_ps, "origin_tb_cyc": o.cyc, "s_r": getattr(run, "s_r", None), "pushes": run.pushes,
                "pops": run.pops, "poplog": run.poplog, "notes": run.notes, "frames": len(h.frames),
                "wall_s": round(time.time() - w0, 1)})
    with open(os.path.join(os.environ["USB_OUT"], "result.json"), "w") as f:
        json.dump(res, f, indent=1, default=str)
    line = (f"USBSIM run={plan['run']} complete={res['complete']} s_r={res['s_r']} frames={res['frames']} "
            f"pops={len(run.pops)} shift={(res.get('info') or {}).get('shift_cycles')} wall_s={res['wall_s']}"
            + (f" error={res['error'][:300]}" if res["error"] else ""))
    print(line, flush=True)
    dut._log.info(line)

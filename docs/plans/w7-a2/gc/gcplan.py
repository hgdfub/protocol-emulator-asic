"""W7-A2 G-C on the RTL (role 乙): the pure planning part (no cocotb, no simulator). Docs: docs/plans/w7-a2/README.md.

The W3 matrix (UART 114, SPI 40, I2C 62; docs/plans/2026-11-16-w3-closeout.md, the cases of
test/proto_model/{uartcases,spicases,i2ccases}.py) is run on the P view through the cocotb host (test/host) with the
cases' own host configuration, stimulus and expectations, and judged by the W3 judges unchanged (gc_judge.py).

What changes against W3 is only the carrier: on the model a host OP took one cycle at a chosen cycle; on the RTL every
host action is a real host_if frame (fw/host/hostif.py over test/host/hostdrv.py, isa A.2-A.6), so

  - time base: the judge view's time 0 is edge 0 of the RTL run (test/host/adapter.py); the model's START cycle s_m
    (the cycle of `op start` in W3's script) and the RTL's START cycle s_r (the last host SCK edge of the START frame
    reaching the pad, plus the synchronizer, see start_cycle) differ, so every W3 time that is relative to the run
    (the receive stimulus, its segments and C7 frames, the host's pop times) is moved by shift = s_r - s_m + MARGIN
    whole cycles (shift_ns = shift * clk): the stimulus keeps its distance to START and its phase to the clock
    (W-05 phase cases);
  - host policies: the W3 host's decisions taken from model FIFO counts (uartcases.Counter, hostops.ModelCounter)
    are taken by the RTL host from the chip itself (XFER count snapshots, A.6.8); the W3 one-cycle pushes and pops
    become XFER frames (pushes and pops at the frame's action points). Each policy is in gcrtl.py with the W3 rule
    it carries.
Everything here is plain Python 3 (tests: tests/test_gcplan.py, run through tools/hostguard locally).
"""
import math

MARGIN = 8                 # cycles added to the shift: the stimulus starts no closer to START than on the model
GC_SEED = 20261206         # the good host's A.2.4 draw (seed of the A1 marginal rows, W7-16)


def ceil_div(a, b):
    return -((-a) // b)


def shift_cycles(s_r, s_m, margin=MARGIN):
    """whole cycles to add to a W3 model time so that it keeps its distance to START on the RTL"""
    d = s_r - s_m + margin
    if d < 0:
        raise ValueError(f"RTL START at cycle {s_r} before the model's {s_m}: shift {d} < 0")
    return d


def shift_stim(stim, dns):
    """a W3 receive stimulus (uartcases.stimulus) moved by dns ns: line, segments, frames, glitches"""
    if dns != int(dns) or dns < 0:
        raise ValueError(f"shift {dns} ns must be a whole, non-negative number of ns")
    dns = int(dns)
    line = [(0, stim["line"][0][1])] + [(t + dns, v) for t, v in stim["line"][1:]]
    segs = [dict(s, start_ns=s["start_ns"] + dns, end_ns=s["end_ns"] + dns) for s in stim["segments"]]
    frames = [dict(f, start_ns=f["start_ns"] + dns) for f in stim["frames"]]
    return {**stim, "line": line, "segments": segs, "frames": frames,
            "glitches": [g + dns for g in stim.get("glitches", [])], "shift_ns": dns}


def host_steps(n_cycles, clk_ps, t_host_ps):
    """host steps (of t_host_ps) that cover n_cycles chip cycles of clk_ps (W7-A1c: the host's T is the chip clock,
    so this is n_cycles; gcrtl.Run.wait_cycle)"""
    return ceil_div(n_cycles * clk_ps, t_host_ps)


def start_cycle(c0_rel, nbits, d_sck_ps, clk_ps, t_css=8, d_spi=8, t_host_ps=25000):
    """the cycle (after edge 0) in which a frame's last bit is detected (its action point, isa A.6, A.2.2): the
    frame's CS_n falls in cycle c0_rel (host), its last rising SCK edge is t_CSS + (nbits - 1) D host periods later
    plus d_sck at the pad, and the 2-flop synchronizer sees it 2 cycles after the next clock edge (the convention
    of hostops.py). An estimate within +-1 cycle (the host's phase is not on the chip clock)."""
    t_ps = c0_rel * clk_ps + (t_css + (nbits - 1) * d_spi) * t_host_ps + d_sck_ps
    return ceil_div(t_ps, clk_ps) + 2


# ---------------------------------------------------------------- UART: W3 timing constants of a case
def uart_timing(case, nco, frame_bits):
    """(N, H, bN) in cycles: bit period, anchor offset, frame period (uartcases.tx_plan)"""
    per, h = nco
    per = case.nco_per or per
    N, H = per / 256, h / 256
    return N, H, frame_bits * N


def uart_rx_pops(case, stim, clk, n_par):
    """W3 rx_plan's pop rules in model cycles (pure): per_frame -> [cycles]; w07 -> [t0]; link -> (t0, until).
    stim: the unshifted W3 stimulus."""
    pops = case.rx["pops"]
    if pops == "per_frame":
        out = []
        for f in stim["frames"]:
            T = next(s["bit_ns"] for s in stim["segments"] if s["start_ns"] <= f["start_ns"] < s["end_ns"])
            t_stop = f["start_ns"] + (1 + case.n + n_par + 0.5) * T
            out.append(math.ceil(t_stop / clk) + 2 + max(math.ceil(T / clk), 64))
        return {"kind": "per_frame", "cycles": out}
    if pops == "w07":
        seg1 = stim["segments"][0]
        last12 = [f for f in stim["frames"] if f["start_ns"] < seg1["end_ns"]][-1]
        t_after = last12["start_ns"] + (1 + case.n + n_par + 2.5) * seg1["bit_ns"]
        return {"kind": "w07", "cycles": [math.ceil(t_after / clk) + 64]}
    if pops == "link":
        f0 = stim["frames"][0]
        T = stim["segments"][0]["bit_ns"]
        t0 = math.ceil((f0["start_ns"] + (1 + case.n + n_par + 0.5) * T) / clk)
        period = 8 * 8 * (2 + 2 * 8) + 12          # hostops.frame_slots(0, 8)["period"]
        until = math.ceil(stim["segments"][-1]["end_ns"] / clk) + 2 * period
        return {"kind": "link", "cycles": [t0, until]}
    raise ValueError(f"pops {pops!r}")


def uart_rx_end(stim, clk, pops):
    """W3 rx_plan's run end in model cycles"""
    end = math.ceil(stim["segments"][-1]["end_ns"] / clk) + 400
    if pops["kind"] == "per_frame" and pops["cycles"]:
        end = max(end, pops["cycles"][-1] + 50)
    if pops["kind"] == "link":
        end = max(end, pops["cycles"][1] + 2 * (8 * 8 * 18 + 12))
    return end


# ---------------------------------------------------------------- events (check 6 exemptions) from RTL host OPs
def event_script(clk, ops):
    """a tools/modelrun-form script text holding the RTL host's configuration OPs at their RTL action cycles, for
    test/proto_model/views.events (the W3 event rules, unchanged). ops: [(cycle, kind, args)] with kind wcfg, wreg,
    start, reset, mode_drive, mode_shadow, clear_latch; args as strings."""
    lines = [f"period {clk}"]
    last = -1
    for c, kind, args in sorted(ops, key=lambda o: o[0]):
        c = max(c, last + 1)                         # one OP per cycle in the script form
        lines.append(f"op {c} {kind} {' '.join(args)}")
        last = c
    lines.append(f"run {max(last + 2, 1)}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- the gate (README §G-C summary line)
def gate(listed, verdicts):
    """listed: run names of the segment lists (the matrix plus the calibration rows); verdicts: {run: {"verdict":
    "PASS"|"FAIL", ...}} as gc_judge wrote them. A listed run without a verdict is a skip; a verdict for a run not
    listed is an extra (also a failure: the list is the matrix, v1:276). -> (counts dict, ok)"""
    seen = set()
    p = f = 0
    fails, skips = [], []
    for r in listed:
        if r in seen:
            raise ValueError(f"run {r} listed twice")
        seen.add(r)
        v = verdicts.get(r)
        if v is None:
            skips.append(r)
        elif v.get("verdict") == "PASS":
            p += 1
        else:
            f += 1
            fails.append(r)
    extra = sorted(set(verdicts) - seen)
    ok = f == 0 and not skips and not extra and len(listed) > 0
    return {"listed": len(listed), "pass": p, "fail": f, "skip": len(skips), "extra": len(extra),
            "fails": fails, "skips": skips, "extras": extra}, ok

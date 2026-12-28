#!/usr/bin/env python3
"""W3 WP8c: the synchronizer-phase demonstration on the reference model.

Source: design v1 line 289 (G-G, "quantify once, on the model, how the off-chip sampling phase against the
on-chip synchronizer's +-1-cycle resolution produces per-cycle mismatches"); docs/specs/tape.md section 14
(answers "how is this different from a logic analyzer"); W2 plan line 172; W3 plan row WP8c. Receipt:
docs/plans/2026-11-15-w3-wp8c-receipt.md; outputs docs/plans/w3-wp8c-tdd/.

The chip and the two ways of reproducing it (tools/modelrun time convention, isa 1.5 P3):
  - The chip: the reference model run on a script whose input edges lie at sub-cycle offset o (ns) after a clock
    edge, o = 0 .. P-1 (o = 0: exactly on the edge). Its first synchronizer stage samples at edge e the level just
    before e*P (an event exactly at an edge is sampled at the next one), so an edge at T = k*P + o is V from cycle
    k + 2. `ditto record` writes its per-cycle V, M, OP and Q (Q = pad outputs + the 3 PCs, tape.md 6.2).
  - Ditto: the chip's record (M = V masked, OPs, checkpoints) encoded and replayed (`ditto replay --ref` with the
    chip's own trace): the replay is driven by what the synchronizer resolved.
  - A logic analyzer plus a model: an analyzer probes the same pad and takes sample k at k*P + phi (phi = sampling
    phase offset against the chip's first-stage sampling instant, -P < phi < P; + = the analyzer samples later) and
    its sample k is fed to the model as the level the first stage takes at edge k (the best case: an analyzer at
    the chip clock, its phase off by phi, no metastability, no other error). The level the analyzer sees just
    before k*P + phi is the level of the pad waveform moved by -phi just before k*P, so the model input it builds is
    exactly the V of a model run of the same script with every input pad event moved by -phi. That run is recorded
    and encoded like the chip's ("LA tape"), and replayed with `ditto replay --ref <the chip's trace>`: the replay
    is the model driven by the analyzer's view, and ditto's per-cycle compare counts the cycles whose Q differs from
    the chip's record. tools/ditto cannot take an analyzer capture directly; this run is what it would hold.
Per (o, phi) the cell holds: the cycle shift of every input edge in V (LA run minus chip run), the cycles whose V
differs, whose Q differs, whose pad outputs Q[22:0] differ, and (uart_rx) whether the received words are equal.
Predicted shift of each edge: floor((o - phi) / P) in {-1, 0, +1} (cell_problems checks it in every cell).

Programs: uart_rx = fw/uart/uart_rx.s (the reference receiver, isa 10.6.6), 8N1 at 1 Mbaud (1000 ns = 50 cycles at
50 MHz, 40 at 40 MHz, so every bit boundary is on the clock grid), host configuration as the WP8b harness writes it
(test/proto_model/uartcases.py), frames 0x55, 0xAA, 0x0F back to back on ui_in[3] (22 edges), three POPs after the
stimulus (modelrun --pop-log). turnaround = tools/modelrun/test/fixtures/turnaround.txt (WAIT P0; SETX vp0=1: the
fastest pin-in to pin-out, isa 1.6), one rising edge on ui_in[0] at edge 300; its output is a pad (uio[0]).

usage (stage root, after dune build tools/ditto/ditto_cli.exe tools/asm/pasm.exe tools/modelrun/modelrun_cli.exe):
  python3 test/wp8c/phase.py --out DIR [--clocks 20,25] [--programs uart_rx,turnaround]
Writes DIR/table.txt (also printed), DIR/grid_<program>_p<clk>.txt, DIR/results.json and the run trees. Exit 0 iff
every cell has its predicted edge shifts, every Ditto replay of a chip record is clean with an equal M/OP round
trip, ditto's per-cycle count equals the trace compare wherever both are taken, and every uart_rx run received the
three words as sent.
"""
import argparse
import json
import math
import os
import pathlib
import re
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
REPO = pathlib.Path(os.environ.get("WP8C_REPO") or HERE.parent.parent)   # WP8C_REPO: a copy of this file elsewhere (mutants)
sys.path.insert(0, str(REPO / "test" / "judges"))
sys.path.insert(0, str(REPO / "test" / "proto_model"))
sys.path.insert(0, str(REPO / "fw" / "host"))

PAD_MASK = (1 << 23) - 1          # Q[22:0] = uo_out[6:0], uio_out[7:0], uio_oe[7:0] (tools/ditto/q.ml)
V_BIT = {**{f"ui_in_{i}": i for i in range(5)}, **{f"uio_in_{j}": 5 + j for j in range(8)}}   # isa 1.5
BIT_NS = 1000                     # uart_rx: 1 Mbaud
UART_CHARS = (0x55, 0xAA, 0x0F)
STIM_CYCLE = 1000                 # uart_rx: the line is idle until this cycle, then IDLE_BITS more bit times
IDLE_BITS = 2
POP_GAP = 72                      # host actions >= 72 cycles apart (tape.md 9.5), so the driver moves no POP
TURN_EDGE_CYCLE = 300
FIX = REPO / "tools" / "modelrun" / "test" / "fixtures"
ENC = REPO / "tools" / "ditto" / "encode.py"


def _tool(env, rel):
    return os.environ.get(env, str(REPO / "_build" / "default" / rel))


def ditto_cli():
    return _tool("DITTO", "tools/ditto/ditto_cli.exe")


def modelrun_cli():
    return _tool("MODELRUN", "tools/modelrun/modelrun_cli.exe")


# ------------------------------------------------------------------------------------------------ pure parts

def shift_events(pads, delta_ns):
    """pads [(t_ns, name, level)]: events at t = 0 (the level before the run) stay, every other moves by delta_ns.
    An event moved to t <= 0 is refused (it would become the level before the run)."""
    out = []
    for t, name, lv in pads:
        if t == 0:
            out.append((t, name, lv))
            continue
        if t + delta_ns <= 0:
            raise ValueError(f"pad event {name} at {t} ns moved by {delta_ns} ns lands at or before time 0")
        out.append((t + delta_ns, name, lv))
    return out


def predicted_shift(o, phi, period):
    """Cycle shift of the V change of an input edge at sub-cycle offset o when the analyzer samples phi ns after the
    chip's first stage: the model sees the edge at k*P + o - phi, i.e. floor((o - phi) / P) cycles from the chip."""
    if not 0 <= o < period:
        raise ValueError(f"o = {o} outside [0, {period})")
    if not -period < phi < period:
        raise ValueError(f"phi = {phi} outside ({-period}, {period})")
    return (o - phi) // period


def v_changes(vs, bit, first=3):
    """[(cycle, new level)] of V bit `bit`, for cycles >= first. In a ditto trace V(0) = V(1) = 0 (both stages
    reset, drive.ml) and V(2) is the level before the run, so a change at cycle 2 is no edge (first = 3)."""
    return [(c, (vs[c] >> bit) & 1) for c in range(max(first, 1), len(vs)) if ((vs[c] ^ vs[c - 1]) >> bit) & 1]


def compare(chip_rows, la_rows, bit):
    """chip_rows, la_rows: [(V, Q)] per cycle of the two runs (equal length). -> dict
    shifts      per input edge, LA cycle - chip cycle of its V change (None if the two edge sequences differ)
    edges       edges in the chip run
    v_cycles    cycles whose V differs;  q_cycles: whose Q differs;  pad_cycles: whose Q[22:0] differs
    first_q     the first cycle whose Q differs (None)"""
    if len(chip_rows) != len(la_rows):
        raise ValueError(f"runs of different length: {len(chip_rows)} and {len(la_rows)} cycles")
    v_cycles = q_cycles = pad_cycles = 0
    first_q = None
    for c, ((va, qa), (vb, qb)) in enumerate(zip(chip_rows, la_rows)):
        if va != vb:
            v_cycles += 1
        if qa != qb:
            q_cycles += 1
            if first_q is None:
                first_q = c
            if (qa ^ qb) & PAD_MASK:
                pad_cycles += 1
    ec = v_changes([r[0] for r in chip_rows], bit)
    el = v_changes([r[0] for r in la_rows], bit)
    if [lv for _, lv in ec] != [lv for _, lv in el]:
        shifts = None
    else:
        shifts = [b - a for (a, _), (b, _) in zip(ec, el)]
    return {"shifts": shifts, "edges": len(ec), "v_cycles": v_cycles, "q_cycles": q_cycles, "pad_cycles": pad_cycles,
            "first_q": first_q}


def trace_shift(meta):
    """The driver's OP-respacing shift (cycles) from a trace's meta lines, None if there is no driver line."""
    for m in meta:
        x = re.search(r"driver: .*shift (-?\d+) cycles", m)
        if x:
            return int(x.group(1))
    return None


def read_trace(path):
    """A tools/ditto trace (trace.ml) -> {period, rows [(V, Q)], meta, shift}."""
    period, n, rows, meta = None, None, [], []
    for line in pathlib.Path(path).read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("#"):
            meta.append(line[1:].strip())
            continue
        tok = line.split()
        if tok[0] == "period":
            period = int(tok[1])
        elif tok[0] == "cycles":
            n = int(tok[1])
        elif len(tok) == 5:
            c, v, _m, _op, q = tok
            if int(c) != len(rows):
                raise ValueError(f"{path}: cycle line {line!r} out of order")
            rows.append((int(v, 16), int(q, 16)))
        else:
            raise ValueError(f"{path}: cannot read {line!r}")
    if period is None or n != len(rows):
        raise ValueError(f"{path}: no period line, or 'cycles' unequal to the {len(rows)} cycle lines")
    return {"period": period, "rows": rows, "meta": meta, "shift": trace_shift(meta)}


def parse_replay(text):
    """`ditto replay` output -> {cycles, mismatches (per-cycle compare with --ref; None without that line),
    clean (the RESULT 0 mismatches line), checkpoints (in the tape, matching) or None}."""
    m = re.search(r"per-cycle compare with the reference trace: (\d+) cycles, (\d+) mismatches", text)
    cp = re.search(r"checkpoints in the tape: (\d+); compared and matching: (\d+)", text)
    return {"cycles": int(m.group(1)) if m else None, "mismatches": int(m.group(2)) if m else None,
            "clean": "replay: RESULT 0 mismatches" in text,
            "checkpoints": (int(cp.group(1)), int(cp.group(2))) if cp else None}


def uart_stimulus(clk):
    """The uart_rx input: frames UART_CHARS (8N1, 1 Mbaud) back to back on ui_in_3, idle high from time 0 until
    STIM_CYCLE + IDLE_BITS bit times; every edge on the clock grid (offset 0). -> (pads, info)."""
    import uartstim
    import words as hw
    frames = [(c, 8, "none", 1, "good", 0) for c in UART_CHARS]
    ch, starts = uartstim.stream(frames, BIT_NS, t0=STIM_CYCLE * clk, idle_before_ns=IDLE_BITS * BIT_NS)
    pads = [(t, "ui_in_3", lv) for t, lv in ch]
    info = {"bit_ns": BIT_NS, "edges": len(pads) - 1, "last_ns": pads[-1][0], "starts": starts,
            "expected_words": [hw.uart_rx_word(c, 8, 0, 0, 0, 0) for c in UART_CHARS]}
    return pads, info


def turnaround_stimulus(clk):
    """The turnaround input: ui_in_0 rises exactly at edge TURN_EDGE_CYCLE (low before the run). -> (pads, info)."""
    t = TURN_EDGE_CYCLE * clk
    return [(t, "ui_in_0", 1)], {"bit_ns": None, "edges": 1, "last_ns": t, "starts": [t], "expected_words": None}


def cell_problems(cell):
    """Everything in a cell that is not as predicted: the edge shifts (floor((o - phi) / P) for every edge), the
    edge count, V differing in exactly one cycle per moved edge, the driver's respacing shift equal in both runs."""
    sh = cell.get("shifts")
    if sh is None:
        return ["the V edge sequences of the two runs differ"]
    probs = []
    if len(sh) != cell["n_edges"]:
        probs.append(f"{len(sh)} V edges, {cell['n_edges']} input edges")
    want = predicted_shift(cell["o"], cell["phi"], cell["period"])
    if any(x != want for x in sh):
        probs.append(f"edge shifts {sorted(set(sh))}, predicted {want}")
    moved = sum(1 for x in sh if x != 0)
    if cell["v_cycles"] != moved:
        probs.append(f"V differs in {cell['v_cycles']} cycles, {moved} edges moved")
    if not cell.get("shift_equal", False):
        probs.append("the driver's OP-respacing shift differs between the two runs")
    return probs


def jumps(rows):
    """rows [(phi, value)] in phi order -> the phis whose value differs from the previous row's."""
    return [rows[i][0] for i in range(1, len(rows)) if rows[i][1] != rows[i - 1][1]]


# ------------------------------------------------------------------------------------------------ runs

def _sh(cmd, log):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    with open(log, "a") as f:
        f.write("$ " + " ".join(str(c) for c in cmd) + "\n" + r.stdout + r.stderr + f"[exit {r.returncode}]\n")
    return r


def design_id():
    r = subprocess.run([sys.executable, str(REPO / "tools" / "ditto" / "design_id.py"), str(REPO / "model" / "src")],
                       capture_output=True, text=True, check=True)
    return r.stdout.strip()


def family(program, clk, work):
    """The base script of a program at a clock: {program, clk, lines (no pad events), base_dir, pads, bit (V bit of
    the input pin), n_edges, expected_words (uart_rx) or None, info}. WORK is made absolute: the script's 'load'
    path is built from it, and tools/modelrun reads a relative path against the script's own directory."""
    work = pathlib.Path(work).resolve()
    if program == "turnaround":
        pads, info = turnaround_stimulus(clk)
        lines = [f"# WP8c turnaround (tools/modelrun/test/fixtures/turnaround.txt at period {clk}): WAIT P0; SETX vp0=1",
                 f"period {clk}",
                 f"load 256 0 {FIX / 'wait_setx.hex'}    # 4900 WAIT P0, CA11 SETX vp0=1, 6500 PARK",
                 "op 259 wcfg 3 0x03 0x0001    # OSEL uio[0] = core0 vp0",
                 "op 260 wcfg 3 0x05 0         # LISTEN_EN = 0",
                 "op 261 start 0",
                 "run 320"]
        return {"program": program, "clk": clk, "lines": lines, "base_dir": None, "pads": pads, "bit": V_BIT["ui_in_0"],
                "n_edges": info["edges"], "expected_words": None, "info": info}
    if program == "uart_rx":
        import uartcases as uc
        work.mkdir(parents=True, exist_ok=True)
        build = uc.assemble(REPO / "fw" / "uart" / "uart_rx.s", work, "uart_rx")
        case = uc.Case("WP8c", f"wp8c.uart_rx.8N1.1M.p{clk}", "rx", 8, "none", 1, 1000000, clk)
        lines, start, _y = uc._setup(case, build, [], build["hex"].name)
        if start >= STIM_CYCLE:
            raise RuntimeError(f"START in cycle {start} is not before the stimulus (cycle {STIM_CYCLE})")
        pads, info = uart_stimulus(clk)
        c0 = math.ceil(info["last_ns"] / clk) + 2 * (BIT_NS // clk) + POP_GAP
        pops = [c0 + k * POP_GAP for k in range(len(UART_CHARS))]
        lines = lines + [f"op {c} pop 0" for c in pops] + [f"run {pops[-1] + 100}"]
        return {"program": program, "clk": clk, "lines": lines, "base_dir": str(build["dir"]), "pads": pads,
                "bit": V_BIT["ui_in_3"], "n_edges": info["edges"], "expected_words": info["expected_words"],
                "info": info, "fw_words": build["n"]}
    raise ValueError(f"program {program!r}")


def write_script(fam, s, path):
    import pm
    sc = pm.Script(fam["lines"], fam["base_dir"])
    sc.extra = sorted(shift_events(fam["pads"], s), key=lambda e: (e[0], e[1]))
    return sc.write(path)


def run_shift(fam, s, work, did):
    """The script with every input edge moved by s ns: ditto record, encode (--chain 4,1 as WP8a), ditto check, and
    for uart_rx a modelrun --pop-log run for the received words."""
    d = pathlib.Path(work) / f"s{s:+03d}"
    d.mkdir(parents=True, exist_ok=True)
    log = d / "log.txt"
    log.write_text("")
    script = write_script(fam, s, d / "script.txt")
    res = {"s": s, "dir": d, "trace": d / "trace", "tape": d / "tape.words"}
    r = _sh([ditto_cli(), "record", script, d / "trace"], log)
    if r.returncode != 0:
        res["error"] = "record: " + (r.stderr.strip() or r.stdout.strip())[-300:]
        return res
    r = _sh([sys.executable, ENC, d / "trace", d / "tape.words", "--design-id", did, "--chain", "4,1",
             "--stats", d / "stats.json"], log)
    if r.returncode != 0:
        res["error"] = "encode: " + r.stderr.strip()[-300:]
        return res
    r = _sh([ditto_cli(), "check", d / "tape.words", d / "trace"], log)
    res["check_ok"] = r.returncode == 0
    res["check"] = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr.strip()
    t = read_trace(d / "trace")
    res.update(rows=t["rows"], shift=t["shift"], cycles=len(t["rows"]))
    st = json.loads((d / "stats.json").read_text())
    res.update(tape_words=st.get("words"), checkpoints=st.get("checkpoints"))
    if fam["expected_words"] is not None:
        r = _sh([modelrun_cli(), script, d / "m.vcd", "--pop-log", d / "pops.txt"], log)
        res["pops_rc"] = r.returncode
        res["model_notes"] = sum(1 for l in r.stderr.splitlines() if l.startswith("modelrun: note: "))
        res["rx_words"] = ([int(l.split()[2], 16) for l in (d / "pops.txt").read_text().splitlines() if l.strip()]
                           if r.returncode == 0 else None)
    return res


def replay(tape, registry, ref, log):
    r = _sh([ditto_cli(), "replay", tape, "--registry", registry, "--ref", ref], log)
    out = parse_replay(r.stdout)
    out["rc"] = r.returncode
    return out


def sweep(fam, work, did, registry, os_=None, phis=None, slices=None):
    """All cells (o, phi) of a family. os_: edge offsets (default 0 .. P-1); phis: sampling phase offsets (default
    -(P-1) .. P-1); slices: the o for which every cell is also replayed through ditto (LA tape against the chip's
    trace; default 0 and P/2). -> {cells, chip_replays {o: ...}, problems, words {s: RX words}, runs {s: summary}}"""
    P = fam["clk"]
    os_ = list(range(P)) if os_ is None else list(os_)
    phis = list(range(-(P - 1), P)) if phis is None else list(phis)
    slices = [0, P // 2] if slices is None else list(slices)
    work = pathlib.Path(work)
    work.mkdir(parents=True, exist_ok=True)
    rlog = work / "replays.txt"
    rlog.write_text("")
    need = sorted(set(os_) | {o - f for o in os_ for f in phis})
    runs = {s: run_shift(fam, s, work, did) for s in need}
    problems = [f"s={s}: {r['error']}" for s, r in runs.items() if "error" in r]
    for s, r in runs.items():
        if "error" in r:
            continue
        if not r["check_ok"]:
            problems.append(f"s={s}: ditto check: {r['check']}")
        if fam["expected_words"] is not None and r.get("rx_words") != fam["expected_words"]:
            problems.append(f"s={s}: received words {r.get('rx_words')}, sent {fam['expected_words']}")
    chip_replays = {}
    for o in os_:
        r = runs[o]
        if "error" in r:
            continue
        rp = replay(r["tape"], registry, r["trace"], rlog)
        rp["check_ok"] = r["check_ok"]
        chip_replays[o] = rp
        if not (rp["clean"] and rp["mismatches"] == 0 and rp["rc"] == 0 and r["check_ok"]):
            problems.append(f"o={o}: the Ditto replay of the chip's record is not clean: {rp}")
    cells = []
    for o in os_:
        for f in phis:
            s = o - f
            a, b = runs[o], runs[s]
            if "error" in a or "error" in b:
                continue
            cell = {"o": o, "phi": f, "s": s, "period": P, "n_edges": fam["n_edges"],
                    "predicted": predicted_shift(o, f, P), "shift_equal": a["shift"] is not None and a["shift"] == b["shift"]}
            cell.update(compare(a["rows"], b["rows"], fam["bit"]))
            if fam["expected_words"] is not None:
                cell["words_equal"] = a.get("rx_words") == b.get("rx_words")
            if o in slices:
                rp = replay(b["tape"], registry, a["trace"], rlog)
                cell["ditto_mismatches"] = rp["mismatches"]
                cell["ditto_cycles"] = rp["cycles"]
                if rp["mismatches"] != cell["q_cycles"] or rp["cycles"] != len(a["rows"]):
                    problems.append(f"o={o} phi={f}: ditto replay counts {rp['mismatches']} of {rp['cycles']} cycles, "
                                    f"the trace compare {cell['q_cycles']} of {len(a['rows'])}")
            problems += [f"o={o} phi={f}: {p}" for p in cell_problems(cell)]
            cells.append(cell)
    summary = {s: {k: (str(v) if isinstance(v, pathlib.Path) else v) for k, v in r.items() if k != "rows"}
               for s, r in runs.items()}
    return {"cells": cells, "chip_replays": chip_replays, "problems": problems,
            "words": {s: r.get("rx_words") for s, r in runs.items()}, "runs": summary}


# ------------------------------------------------------------------------------------------------ tables

def _fmt(hdr, rows):
    w = [max(len(str(x[i])) for x in [hdr] + rows) for i in range(len(hdr))]
    return "\n".join("  ".join(str(x[i]).rjust(w[i]) for i in range(len(hdr))).rstrip() for x in [hdr] + rows)


def _moved(c):
    sh = c["shifts"] or []
    n = sum(1 for x in sh if x)
    return "0" if n == 0 else f"{n}x{'+1' if any(x > 0 for x in sh) else '-1'}"


def family_text(fam, sw):
    P = fam["clk"]
    uart = fam["expected_words"] is not None
    cells = {(c["o"], c["phi"]): c for c in sw["cells"]}
    os_ = sorted({c["o"] for c in sw["cells"]})
    phis = sorted({c["phi"] for c in sw["cells"]})
    mid = P // 2
    lines = [f"=== {fam['program']} at {1000 // P} MHz (P = {P} ns): {fam['n_edges']} input edge(s), "
             f"input V bit {fam['bit']}" + (f", firmware {fam.get('fw_words')} words" if uart else "")]
    r0 = sw["runs"].get(0, {})
    lines.append(f"chip run (o = 0): {r0.get('cycles')} cycles (driver OP-respacing shift {r0.get('shift')} cycles), "
                 f"tape {r0.get('tape_words')} words, {r0.get('checkpoints')} checkpoints"
                 + (f"; received words {['0x%04X' % w for w in (r0.get('rx_words') or [])]}" if uart else ""))
    hdr = ["phi"]
    for o in (0, mid):
        hdr += [f"o={o}:edges", "V", "Q", "pads"] + (["words"] if uart else [])
    hdr += ["all o: positions moved", "max V", "max Q", "max pads"]
    rows = []
    for f in phis:
        row = [f"{f:+d}"]
        for o in (0, mid):
            c = cells.get((o, f))
            if c is None:
                row += ["-"] * (5 if uart else 4)
                continue
            q = c.get("ditto_mismatches", c["q_cycles"])
            row += [_moved(c), c["v_cycles"], q, c["pad_cycles"]] + (["eq" if c["words_equal"] else "DIFF"] if uart else [])
        col = [cells[(o, f)] for o in os_ if (o, f) in cells]
        npos = sum(1 for c in col if any(c["shifts"] or []))
        row += [f"{npos} of {len(col)} (pred. {sum(1 for c in col if c['predicted'] != 0)})",
                max(c["v_cycles"] for c in col), max(c["q_cycles"] for c in col), max(c["pad_cycles"] for c in col)]
        rows.append(row)
    lines.append(_fmt(hdr, rows))
    for o in (0, mid):
        sl = [(f, cells[(o, f)]) for f in phis if (o, f) in cells]
        lines.append(f"jumps at o = {o}: moved edges change at phi = {jumps([(f, _moved(c)) for f, c in sl])}, "
                     f"Q count changes at phi = {jumps([(f, c['q_cycles']) for f, c in sl])}")
    allc = sw["cells"]
    ok = [c for c in allc if not cell_problems(c)]
    shifts = [x for c in allc for x in (c["shifts"] or [])]
    moved_cells = [c for c in allc if any(c["shifts"] or [])]
    lines.append(f"cells (o, phi): {len(allc)}; edge shifts as predicted (floor((o - phi)/P)) in {len(ok)} of {len(allc)}; "
                 f"max |edge shift| {max((abs(x) for x in shifts), default=0)} cycle; V cycles = moved edges in "
                 f"{sum(1 for c in allc if c['v_cycles'] == sum(1 for x in (c['shifts'] or []) if x))} of {len(allc)}")
    if moved_cells:
        qs = sorted({c["q_cycles"] for c in moved_cells})
        ps = sorted({c["pad_cycles"] for c in moved_cells})
        lines.append(f"cells with moved edges: {len(moved_cells)}; their Q mismatch counts {qs}; pad-output mismatch "
                     f"counts {ps}; cells without moved edges with any mismatch: "
                     f"{sum(1 for c in allc if not any(c['shifts'] or []) and (c['q_cycles'] or c['v_cycles']))}")
    sl = [c for c in allc if "ditto_mismatches" in c]
    lines.append(f"ditto replay of the LA tape against the chip's trace: {len(sl)} cells (o in "
                 f"{sorted({c['o'] for c in sl})}); its per-cycle count equals the trace compare in "
                 f"{sum(1 for c in sl if c['ditto_mismatches'] == c['q_cycles'])} of {len(sl)}")
    cr = sw["chip_replays"]
    lines.append(f"Ditto (the chip's own record replayed, --ref its trace): {sum(1 for r in cr.values() if r['clean'] and r['mismatches'] == 0)} "
                 f"of {len(cr)} records clean (0 per-cycle mismatches, every checkpoint equal, M/OP round trip equal "
                 f"{sum(1 for r in cr.values() if r['check_ok'])} of {len(cr)}); cycles compared per record "
                 f"{sorted({r['cycles'] for r in cr.values()})}")
    if uart:
        lines.append(f"received words as sent in {sum(1 for w in sw['words'].values() if w == fam['expected_words'])} of "
                     f"{len(sw['words'])} runs")
    lines.append(f"problems: {len(sw['problems'])}" + "".join(f"\n  {p}" for p in sw["problems"][:40]))
    return "\n".join(lines)


def grid_text(fam, sw):
    """o rows x phi columns: '-' every edge one cycle earlier in V, '+' one cycle later, '.' no move, '?' otherwise;
    then the Q mismatch counts of the same cells."""
    cells = {(c["o"], c["phi"]): c for c in sw["cells"]}
    os_ = sorted({c["o"] for c in sw["cells"]})
    phis = sorted({c["phi"] for c in sw["cells"]})

    def mark(c):
        sh = c["shifts"]
        if sh is None:
            return "?"
        st = set(sh)
        return "." if st == {0} else "-" if st == {-1} else "+" if st == {1} else "?"
    out = [f"{fam['program']} at P = {fam['clk']} ns: per cell (o row, phi column) the V shift of the input edges "
           "('-' one cycle earlier, '+' later, '.' none); phi read downwards: sign, tens, units",
           "phi   " + " ".join("+" if f > 0 else "-" if f < 0 else "0" for f in phis),
           "      " + " ".join(str(abs(f) // 10) for f in phis),
           "      " + " ".join(str(abs(f) % 10) for f in phis)]
    for o in os_:
        out.append(f"o={o:2d} " + " ".join(mark(cells[(o, f)]) if (o, f) in cells else " " for f in phis))
    out.append("")
    out.append("Q mismatch counts (cycles) per cell, phi from " + str(phis[0]) + " to " + str(phis[-1]))
    for o in os_:
        out.append(f"o={o:2d} " + " ".join(str(cells[(o, f)]["q_cycles"]) if (o, f) in cells else "-" for f in phis))
    return "\n".join(out)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--clocks", default="20,25")
    ap.add_argument("--programs", default="uart_rx,turnaround")
    a = ap.parse_args(argv)
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    did = design_id()
    registry = out / "registry.txt"
    registry.write_text(f"{did} 0x001 model/src stand-in for the Hardcaml tree (WP8c), commit "
                        f"{os.environ.get('WP8C_COMMIT', 'unknown')}\n")
    texts, res, bad = [f"design ID (tape.md 7 algorithm over model/src): {did}"], {}, 0
    for program in a.programs.split(","):
        for clk in (int(x) for x in a.clocks.split(",")):
            t0 = time.time()
            fam = family(program, clk, out / f"{program}_p{clk}" / "fw")
            sw = sweep(fam, out / f"{program}_p{clk}", did, registry)
            txt = family_text(fam, sw) + f"\nwall {time.time() - t0:.1f} s"
            print(txt, flush=True)
            texts.append(txt)
            (out / f"grid_{program}_p{clk}.txt").write_text(grid_text(fam, sw) + "\n")
            bad += len(sw["problems"])
            keep = ("cycles", "shift", "tape_words", "checkpoints", "check_ok", "check", "pops_rc", "model_notes", "rx_words")
            res[f"{program}_p{clk}"] = {
                "n_edges": fam["n_edges"], "bit": fam["bit"], "problems": sw["problems"],
                "chip_replays": {str(o): r for o, r in sw["chip_replays"].items()},
                "runs": {str(s): {k: r.get(k) for k in keep} for s, r in sw["runs"].items()},
                "cell_columns": ["o", "phi", "predicted shift", "edges moved", "shift values", "V cycles", "Q cycles",
                                 "pad cycles", "first Q cycle", "words equal", "ditto replay mismatches"],
                "cells": [[c["o"], c["phi"], c["predicted"], sum(1 for x in (c["shifts"] or []) if x),
                           sorted(set(c["shifts"])) if c["shifts"] is not None else None, c["v_cycles"], c["q_cycles"],
                           c["pad_cycles"], c["first_q"], c.get("words_equal"), c.get("ditto_mismatches")]
                          for c in sw["cells"]]}
    texts.append(f"RESULT: {'every check as predicted' if bad == 0 else f'{bad} problems'}")
    (out / "table.txt").write_text("\n\n".join(texts) + "\n")
    (out / "results.json").write_text(json.dumps(res, separators=(",", ":"), default=str) + "\n")
    print(texts[-1])
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

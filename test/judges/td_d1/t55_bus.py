#!/usr/bin/env python3
"""W11-JUDGE-D1 T55xx reader: the spec-derived decode and timing checks on the monitor's measurement of COIL
(docs/plans/w11/judge-d1/PROFILE.md 3.2, 3.3, 3.7). Independent of sigrok: a tag-side parser written from the
ATA5577C data sheet (raw/ata5577c-excerpt.txt, 'ATA Lnnn'). Standard library, d1util, d1mon, t55_spec.

parse(): in idle a gap is a start gap (ATA L904-L908). Then every field-on time d that a gap follows is a bit: 0 for
16 to 32 periods, 1 for 48 to 64 (ATA L1072-L1073), anything else up to 64 no bit (None). A field-on time of more
than 64 periods ends the command (ATA L909-L911); the next gap is a start gap again.
check(): columns seq, tim, set (PROFILE 3.7)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import d1util as du  # noqa: E402
import d1mon as mon  # noqa: E402
import t55_spec as sp  # noqa: E402

MAXF = 8
TIGHT = 65                      # periods: first rise to last fall under this -> the decoder's late close (t55_spec)


def parse(m, T):
    """-> the commands found: bits (0, 1 or None), sgap (index of the start gap), items [(d in ns, index of the
    write gap)], complete (closed by more than 64 periods of field), pause_ns (the field-on time behind the last
    write gap when another start gap follows, else None), tight (that field-on time is under 65.5 periods)"""
    bursts, stops = m["bursts"], m["stops"]
    cmds = []
    i = 0
    while i < len(stops):
        c = {"bits": [], "sgap": i, "items": [], "complete": False, "pause_ns": None, "tight": False}
        cmds.append(c)
        i += 1
        while True:
            d = mon.D(bursts[i], T)
            has_stop = i < len(stops)
            if d > sp.NOGAP * T + du.TOL:
                c["complete"] = True
                if has_stop:
                    c["pause_ns"] = d
                    c["tight"] = bursts[i][1] - bursts[i][0] < TIGHT * T
                break
            if not has_stop:
                break                                  # the run ends 64 periods or less behind the last gap
            b = 0 if du.within(d, sp.D0[0] * T, sp.D0[1] * T) else 1 if du.within(d, sp.D1[0] * T, sp.D1[1] * T) else None
            c["bits"].append(b)
            c["items"].append((d, i))
            i += 1
    return cmds


def _s(bits):
    return "".join("x" if b is None else str(b) for b in bits)


def _cap(f):
    return f if len(f) <= MAXF else f[:MAXF] + [f"... {len(f) - MAXF} more"]


def check(m, row):
    """-> seq, tim, set findings and info (PROFILE 3.7); info['tight'] = the commands the decoder closes late"""
    T = row["per"] * du.CLK_NS
    p = lambda ns: du.per_str(ns, T)  # noqa: E731
    seq, tim, st = [], [], []
    want = [sp.wire_bits(c) for c in row["cmds"]]
    info = {"cmds": 0, "expected": len(want), "tight": []}
    if m["on_at"] is None:
        return {"seq": ["COIL never rises: no field, no command"], "tim": [], "set": [], "info": info}
    cmds = parse(m, T)
    info["cmds"] = len(cmds)
    info["tight"] = [k for k, c in enumerate(cmds) if c["tight"]]
    if m["open_low"]:
        seq.append(f"the field is off from {m['open_low'][0]} ns to the end of the run")
    if len(cmds) != len(want):
        seq.append(f"{len(cmds)} commands found (gaps outside a command included), the row has {len(want)}")
    for k, c in enumerate(cmds[:len(want)]):
        w, g = want[k], c["bits"]
        if not c["complete"]:
            seq.append(f"command {k + 1}: not closed at the end of the run (no field-on time of more than "
                       f"{sp.NOGAP} periods behind its last gap)")
        if len(g) not in sp.COUNTS:
            seq.append(f"command {k + 1}: {len(g)} bits are no command (2, 6, 34, 38 or 70)")
        if g != w:
            j = next((x for x in range(min(len(g), len(w))) if g[x] != w[x]), min(len(g), len(w)))
            seq.append(f"command {k + 1}: {len(g)} bits {_s(g)}, expected {len(w)} bits {_s(w)}; first difference "
                       f"at bit {j}")
    for k, c in enumerate(cmds[len(want):]):
        seq.append(f"extra command {len(want) + k + 1}: start gap at {m['stops'][c['sgap']][0]} ns, "
                   f"{len(c['bits'])} bits")
    pu = mon.D(m["bursts"][0], T)
    info["pu"] = p(pu)
    if m["stops"] and not du.within(pu, sp.pu(row["per"]) * T, None):
        tim.append(f"T1: the field is on for {p(pu)} periods before the first start gap (at least {sp.pu(row['per'])})")
    sg, wg, d0, d1, pauses = [], [], [], [], []
    for k, c in enumerate(cmds):
        s = mon.S(m["stops"][c["sgap"]], T)
        sg.append(s)
        if not du.within(s, sp.SGAP[0] * T, sp.SGAP[1] * T):
            tim.append(f"T2: command {k + 1}: start gap of {p(s)} periods ({sp.SGAP[0]} to {sp.SGAP[1]})")
        if not du.within(s, row["sgap"] * T - T // 2, row["sgap"] * T + T // 2):
            st.append(f"command {k + 1}: start gap of {p(s)} periods, the row says {row['sgap']} +- 0.5")
        for bi, (d, si) in enumerate(c["items"]):
            b = c["bits"][bi]
            s = mon.S(m["stops"][si], T)
            wg.append(s)
            if b is None:
                tim.append(f"T3: command {k + 1} bit {bi}: field on for {p(d)} periods (a 0 is {sp.D0[0]} to "
                           f"{sp.D0[1]}, a 1 {sp.D1[0]} to {sp.D1[1]})")
            else:
                (d1 if b else d0).append(d)
                nom = row["d1"] if b else row["d0"]
                if not du.within(d, nom * T - T // 2, nom * T + T // 2):
                    st.append(f"command {k + 1} bit {bi}: field on for {p(d)} periods, the row says {nom} +- 0.5 "
                              f"for a {b}")
            if not du.within(s, sp.WGAP[0] * T, sp.WGAP[1] * T):
                tim.append(f"T4: command {k + 1} bit {bi}: write gap of {p(s)} periods ({sp.WGAP[0]} to {sp.WGAP[1]})")
            if not du.within(s, row["wgap"] * T - T // 2, row["wgap"] * T + T // 2):
                st.append(f"command {k + 1} bit {bi}: write gap of {p(s)} periods, the row says {row['wgap']} +- 0.5")
        if c["pause_ns"] is not None:
            pauses.append(p(c["pause_ns"]))
            if k < len(row["cmds"]):
                need = sp.pause(row["cmds"][k], row["per"])
                if not du.within(c["pause_ns"], need * T, None):
                    tim.append(f"T5: {p(c['pause_ns'])} periods of field between the last write gap of command "
                               f"{k + 1} ({row['cmds'][k]['name']}) and the next start gap (at least {need})")
    rng = lambda v: [p(min(v)), p(max(v))] if v else None  # noqa: E731
    info.update({"sgap": rng(sg), "wgap": rng(wg), "d0": rng(d0), "d1": rng(d1), "pause": pauses})
    return {"seq": _cap(seq), "tim": _cap(tim), "set": _cap(st), "info": info}

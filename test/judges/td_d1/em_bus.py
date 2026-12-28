#!/usr/bin/env python3
"""W11-JUDGE-D1 EM4305 reader: the spec-derived decode and timing checks on the monitor's measurement of COIL
(docs/plans/w11/judge-d1/PROFILE.md 2.2, 2.3, 2.7). Independent of sigrok: a tag-side parser written from the
EM4205/EM4305 data sheet (raw/em4305-excerpt.txt, 'EM Lnnn'). Standard library, d1util, d1mon, em_spec.

parse(): in idle every field stop is a first field stop (EM L535-L538). The tag's bit clock then runs on the field:
a bit is 32 periods from the end of the previous stop (EM L488-L490, L220-L223); a field-on time of d periods before
a stop is k = floor((d - 16) / 32) ones and a zero whose stop begins r = d - 32 k periods into its bit (PROFILE 2.3
E5: r from 16 to under 48; under 32 is inside MOD_ON, EM L506-L513). After the start 0 and the four command bits the
length is known (EM L606-L615: 12, 50 or 57 bits); ones at the end of a command have no stop and are counted as 32
periods of field each. An unknown command code ends at the next field-on time of more than 300 periods.
check(): columns seq, tim, set (PROFILE 2.7)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import d1util as du  # noqa: E402
import d1mon as mon  # noqa: E402
import em_spec as sp  # noqa: E402

CODES = {v[0]: k for k, v in sp.CMDS.items()}
IDLE = 300                      # periods of field that end a command whose code is unknown
MAXF = 8


def _decode(c):
    """fields and errors of a complete command's bits (EM L585-L603)"""
    b, e = c["bits"], c["errors"]
    name = c["name"]
    if b[4] != sum(b[1:4]) & 1:
        e.append("command parity bit wrong")
    i = 5
    if sp.CMDS[name][1]:
        c["addr"] = b[5] | b[6] << 1 | b[7] << 2 | b[8] << 3
        if b[9] or b[10]:
            e.append("the two bits behind the address are not 0")
        if b[11] != sum(b[5:11]) & 1:
            e.append("address parity bit wrong")
        i = 12
    if sp.CMDS[name][2]:
        word = 0
        for k in range(4):
            byte = b[i + 9 * k:i + 9 * k + 8]
            for j, x in enumerate(byte):
                word |= x << (8 * k + j)
            if b[i + 9 * k + 8] != sum(byte) & 1:
                e.append(f"row parity bit P{k} wrong")
        for j in range(8):
            if b[i + 36 + j] != (b[i + j] + b[i + 9 + j] + b[i + 18 + j] + b[i + 27 + j]) & 1:
                e.append(f"column parity bit PC{j} wrong")
        if b[i + 44] != 0:
            e.append("the last bit is not 0")
        c["data"] = word
        if name == "disable" and word != 0xFFFFFFFF:
            e.append(f"Disable with data {word:08X} (EM L667-L671: all ones)")


def parse(m, T):
    """-> the commands found: bits, name / addr / data (None if not decodable), errors, complete, ffs (index of the
    first field stop), zeros [(bit index, r in ns, stop index)], trail (ones at the end without a stop), pause_ns
    (field-on time from the end of the last bit to the next first field stop; None behind the last command)"""
    bursts, stops = m["bursts"], m["stops"]
    cmds = []
    i = 0
    while i < len(stops):
        c = {"bits": [], "n": None, "name": None, "addr": None, "data": None, "errors": [], "complete": False,
             "ffs": i, "zeros": [], "trail": 0, "pause_ns": None, "bad_code": False}
        cmds.append(c)
        i += 1                                             # burst i now follows the first field stop
        while not c["complete"]:
            d = mon.D(bursts[i], T)
            has_stop = i < len(stops)
            if c["bad_code"] and d > IDLE * T:
                c["pause_ns"] = d if has_stop else None
                break
            k = max(0, (d - 16 * T + du.TOL) // (32 * T)) if has_stop else (d + du.TOL) // (32 * T)
            ones = 0
            for _ in range(k):
                if c["n"] is not None and len(c["bits"]) == c["n"]:
                    break
                c["bits"].append(1)
                ones += 1
                _code(c)
            if c["n"] is not None and len(c["bits"]) == c["n"]:      # the command ends in ones, inside this burst
                c["complete"], c["trail"] = True, sp.trail(c["bits"])
                c["pause_ns"] = d - 32 * T * ones if has_stop else None
                break
            if not has_stop:
                break                                      # the run ends inside the command
            c["bits"].append(0)
            c["zeros"].append((len(c["bits"]) - 1, d - 32 * T * k, i))
            _code(c)
            i += 1
            if c["n"] is not None and len(c["bits"]) == c["n"]:
                c["complete"] = True
                c["pause_ns"] = mon.D(bursts[i], T) if i < len(stops) else None
        if c["bits"] and c["bits"][0] != 0:
            c["errors"].append("the first bit behind the first field stop is 1 (EM L500-L502: a 0)")
        if c["complete"] and c["name"]:
            _decode(c)
        elif c["bad_code"]:
            c["errors"].append("no command code: " + "".join(str(x) for x in c["bits"][1:5]))
    return cmds


def _code(c):
    if len(c["bits"]) == 5:
        name = CODES.get(tuple(c["bits"][1:4]))
        if name is None:
            c["bad_code"] = True
        else:
            c["name"] = name
            c["n"] = 5 + (7 if sp.CMDS[name][1] else 0) + (45 if sp.CMDS[name][2] else 0)


def _bitname(n, i):
    if i == 0:
        return "the start 0"
    if i < 5:
        return ("cc0", "cc1", "cc2", "command parity")[i - 1]
    if n in (12, 57):
        if i < 12:
            return ("A0", "A1", "A2", "A3", "reserved 0", "reserved 0", "address parity")[i - 5]
        i -= 7
    j = i - 5
    if j < 36:
        return f"P{j // 9}" if j % 9 == 8 else f"D{8 * (j // 9) + j % 9}"
    return f"PC{j - 36}" if j < 44 else "the final 0"


def _cap(f):
    return f if len(f) <= MAXF else f[:MAXF] + [f"... {len(f) - MAXF} more"]


def check(m, row):
    """-> seq, tim, set findings and info (PROFILE 2.7)"""
    T = row["per"] * du.CLK_NS
    p = lambda ns: du.per_str(ns, T)  # noqa: E731
    seq, tim, st = [], [], []
    want = [sp.wire_bits(c) for c in row["cmds"]]
    info = {"cmds": 0, "expected": len(want)}
    if m["on_at"] is None:
        return {"seq": ["COIL never rises: no field, no command"], "tim": [], "set": [], "info": info}
    cmds = parse(m, T)
    info["cmds"] = len(cmds)
    if m["open_low"]:
        seq.append(f"the field is off from {m['open_low'][0]} ns to the end of the run")
    if len(cmds) != len(want):
        seq.append(f"{len(cmds)} commands found (first field stops outside a command included), the row has {len(want)}")
    for k, c in enumerate(cmds[:len(want)]):
        w, g = want[k], c["bits"]
        rc = row["cmds"][k]
        if not c["complete"]:
            seq.append(f"command {k + 1}: not complete at the end of the run ({len(g)} of {len(w)} bits)")
        if g != w:
            j = next((x for x in range(min(len(g), len(w))) if g[x] != w[x]), min(len(g), len(w)))
            seq.append(f"command {k + 1}: {len(g)} bits {''.join(str(x) for x in g)}, expected {len(w)} bits "
                       f"{''.join(str(x) for x in w)}; first difference at bit {j} ({_bitname(len(w), j)})")
        elif c["errors"] or (c["name"], c["addr"], c["data"]) != (rc["name"], rc["addr"], rc["data"]):
            seq.append(f"command {k + 1}: the monitor reads {c['name']} address {c['addr']} data {c['data']} "
                       f"{c['errors']}, the row says {rc['name']} {rc['addr']} {rc['data']}")
    for k, c in enumerate(cmds[len(want):]):
        seq.append(f"extra command {len(want) + k + 1}: first field stop at {m['stops'][c['ffs']][0]} ns, "
                   f"{len(c['bits'])} bits")
    # timing
    pu = mon.D(m["bursts"][0], T)
    info["pu"] = p(pu)
    if m["stops"] and not du.within(pu, sp.pu(row["per"]) * T, None):
        tim.append(f"E1: the field is on for {p(pu)} periods before the first field stop (at least {sp.pu(row['per'])})")
    ffs, rs, ss, pauses = [], [], [], []
    for k, c in enumerate(cmds):
        s = mon.S(m["stops"][c["ffs"]], T)
        ffs.append(s)
        if not du.within(s, sp.FFS_MIN * T, None):
            tim.append(f"E2: command {k + 1}: first field stop of {p(s)} periods (at least {sp.FFS_MIN})")
        if not du.within(s, row["ffs"] * T - T // 2, row["ffs"] * T + T // 2):
            st.append(f"command {k + 1}: first field stop of {p(s)} periods, the row says {row['ffs']} +- 0.5")
        for bi, r, si in c["zeros"]:
            s = mon.S(m["stops"][si], T)
            rs.append(r)
            ss.append(s)
            if not (r >= sp.R_MIN * T - du.TOL and r < sp.R_END * T - du.TOL):
                tim.append(f"E3: command {k + 1} bit {bi}: the stop begins {p(r)} periods into the bit "
                           f"({sp.R_MIN} to under {sp.R_END}: MOD_ON)")
            if not du.within(s, sp.STOP_MIN * T, sp.STOP_MAX * T):
                tim.append(f"E4: command {k + 1} bit {bi}: stop of {p(s)} periods ({sp.STOP_MIN} to {sp.STOP_MAX})")
            if not du.within(r, row["on0"] * T - T // 2, row["on0"] * T + T // 2):
                st.append(f"command {k + 1} bit {bi}: the stop begins {p(r)} periods into the bit, the row says "
                          f"{row['on0']} +- 0.5")
            if not du.within(s, row["stop"] * T - T // 2, row["stop"] * T + T // 2):
                st.append(f"command {k + 1} bit {bi}: stop of {p(s)} periods, the row says {row['stop']} +- 0.5")
        if c["pause_ns"] is not None:
            pauses.append(p(c["pause_ns"]))
            if k < len(row["cmds"]):
                need = sp.pause(row["cmds"][k], row["per"])
                if not du.within(c["pause_ns"], need * T, None):
                    tim.append(f"E6: {p(c['pause_ns'])} periods of field between the end of command {k + 1} "
                               f"({row['cmds'][k]['name']}) and the next first field stop (at least {need})")
    rng = lambda v: [p(min(v)), p(max(v))] if v else None  # noqa: E731
    info.update({"ffs": rng(ffs), "r": rng(rs), "stop": rng(ss), "pause": pauses})
    return {"seq": _cap(seq), "tim": _cap(tim), "set": _cap(st), "info": info}

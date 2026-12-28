"""Rows of the tier-B B2 judges (docs/plans/w11/judge-b2/lists/rows.json, PROFILE.md §1-§5): load and validate, the
peer's stimulus, the bench's host actions and the expected outcomes, all from the row fields and the profile values
(b2prof). Times are ns after the start mark S; peer edges are snapped to S + 25 k + 10 (PROFILE 0.1).
Standard library only."""
import json
import math

import b2prof as P

COMMON = {"proto", "label", "gl", "what", "overrun", "end_ns"}
KEYS = {"nec_tx": COMMON | {"cmds", "period_ns"}, "nec_rx": COMMON | {"events", "pops_ns"},
        "wiegand": COMMON | {"frames", "tr_ns", "bitwidth_ms", "pops_ns"}, "quad": COMMON | {"init", "first_ns", "script"},
        "pulse": COMMON | {"init", "first_ns", "levels_ns", "pops_ns"}}


def snap(t):
    """the peer grid: 25 * floor(t / 25) + 10 (t in ns after S)"""
    return P.CLK_NS * math.floor(t / P.CLK_NS) + P.GRID_OFF_NS


def _int(x, what, lo=0):
    if isinstance(x, bool) or not isinstance(x, int) or x < lo:
        raise ValueError(f"{what}: {x!r} is not an integer >= {lo}")
    return x


def _hex8(x, what):
    if not isinstance(x, str):
        raise ValueError(f"{what}: {x!r} is not a hex string")
    v = int(x, 16)
    if not 0 <= v <= 0xFF:
        raise ValueError(f"{what}: {x} is not 8 bits")
    return v


# ---------------------------------------------------------------- NEC
def nec_words(addr, cmd):
    """standard NEC (PROFILE N6): word 0 = addr + (~addr << 8), word 1 = cmd + (~cmd << 8)"""
    return [addr | ((~addr & 0xFF) << 8), cmd | ((~cmd & 0xFF) << 8)]


def _cmd_words(c, what):
    if "words" in c:
        ws = c["words"]
        if not (isinstance(ws, list) and len(ws) == 2):
            raise ValueError(f"{what}: words must be two hex strings")
        out = [int(w, 16) for w in ws]
        if not all(0 <= w <= 0xFFFF for w in out):
            raise ValueError(f"{what}: words must be 16 bits")
        return out
    return nec_words(_hex8(c.get("addr"), f"{what} addr"), _hex8(c.get("cmd"), f"{what} cmd"))


def nec_bits(words):
    """the 32 frame bits, LSB first (bits 0-15 = word 0, 16-31 = word 1; PROFILE N5, N6)"""
    return [(words[i // 16] >> (i % 16)) & 1 for i in range(32)]


def nec_bursts(ev):
    """nominal bursts [(start, end)] (ns after S, not snapped) of one NEC transmission (PROFILE §2 stimulus)"""
    k = ev.get("scale", 1.0)

    def d(x):                                   # a scaled duration, whole ns
        return int(round(x * k))
    t0 = ev["at_ns"]
    out = [(t0, t0 + d(P.NEC_LEADER_NS))]
    if ev["kind"] == "repeat":
        b = t0 + d(P.NEC_REPEAT_DIST_NS)
        return out + [(b, b + d(P.NEC_BURST_NS))]
    bits = nec_bits(_cmd_words(ev, "event"))
    b = t0 + d(P.NEC_LEADER_DIST_NS)
    nb = ev["bad_bit"] if ev["kind"] == "bad" else 32
    for i in range(nb):
        out.append((b, b + d(P.NEC_BURST_NS)))
        b += d(P.NEC_D1_NS if bits[i] else P.NEC_D0_NS)
    out.append((b, b + d(P.NEC_BURST_NS)))
    if ev["kind"] == "bad":
        b += d(P.NEC_BURST_NS) + ev["space_ns"]
        out.append((b, b + d(P.NEC_BURST_NS)))
    return out


def nec_rx_expected(row):
    out = []
    for ev in row["events"]:
        if ev["kind"] == "frame":
            out += [P.NEC_REC_FRAME] + _cmd_words(ev, "event")
        elif ev["kind"] == "repeat":
            out.append(P.NEC_REC_REPEAT)
        else:
            out.append(P.NEC_REC_ERR)
    return out


def nec_tx_pushes(row):
    """[(at_ns, [words])]: one XFER per distinct push time, in order (PROFILE 0.3)"""
    out = []
    for c in row["cmds"]:
        ws = [P.NEC_H_FRAME] + _cmd_words(c, "cmd") if c["kind"] == "frame" else [P.NEC_H_REPEAT]
        if out and out[-1][0] == c["at_ns"]:
            out[-1][1].extend(ws)
        else:
            out.append((c["at_ns"], list(ws)))
    return out


def nec_tx_expected(row):
    """[("F", w0, w1) | ("R",)] in order"""
    return [("F",) + tuple(_cmd_words(c, "cmd")) if c["kind"] == "frame" else ("R",) for c in row["cmds"]]


# ---------------------------------------------------------------- Wiegand
def wiegand26(fc, ident, flip=()):
    """26-bit format (PROFILE W4, [F] F6): b1 even parity over b2-b13, b2-b9 facility MSB first, b10-b25 ID MSB first,
    b26 odd parity over b14-b25; flip = 1-based bit numbers to invert after the parity is set"""
    if not (0 <= fc <= 0xFF and 0 <= ident <= 0xFFFF):
        raise ValueError(f"facility {fc} or ID {ident} out of range")
    mid = [int(c) for c in f"{fc:08b}{ident:016b}"]          # b2 .. b25
    b1 = sum(mid[0:12]) % 2                                    # b2 .. b13
    b26 = 1 - sum(mid[12:24]) % 2                              # b14 .. b25
    bits = [b1] + mid + [b26]
    for n in flip:
        bits[n - 1] ^= 1
    return "".join(map(str, bits))


def wg_bits(fr):
    if "bits" in fr:
        b = fr["bits"]
        if not (isinstance(b, str) and b and set(b) <= {"0", "1"}):
            raise ValueError(f"frame bits {b!r}")
        return b
    return wiegand26(fr["fc"], fr["id"], fr.get("flip", ()))


def wg_words(bits):
    """PROFILE W5: full 16-bit groups (first bit at [15]), the rest right-aligned (0 if none), the count"""
    n = len(bits)
    full = n // 16
    out = [int(bits[16 * i:16 * i + 16], 2) for i in range(full)]
    out.append(int(bits[16 * full:], 2) if n % 16 else 0)
    out.append(n)
    return out


def wg_expected(row):
    return [w for fr in row["frames"] for w in wg_words(wg_bits(fr))]


def wg_pulses(row):
    """[(start, end, pad)] nominal, per frame in order"""
    out = []
    for fr in row["frames"]:
        for k, b in enumerate(wg_bits(fr)):
            s = fr["at_ns"] + k * (fr["tpw_ns"] + fr["tpi_ns"])
            out.append((s, s + fr["tpw_ns"], "ui_in_1" if b == "1" else "ui_in_0"))
    return out


def wg_last(fr):
    """the start of a frame's last pulse"""
    return fr["at_ns"] + (len(wg_bits(fr)) - 1) * (fr["tpw_ns"] + fr["tpi_ns"])


def wg_window(row):
    """the TR window (PROFILE W6): (longest start-to-start interval, shortest gap to the next frame or the run end
    minus 1 ms)"""
    lo = max(fr["tpw_ns"] + fr["tpi_ns"] for fr in row["frames"])
    hi = []
    frs = row["frames"]
    for j, fr in enumerate(frs):
        last = wg_last(fr)
        nxt = frs[j + 1]["at_ns"] if j + 1 < len(frs) else row["end_ns"]
        hi.append(nxt - last - P.WG_MARGIN_NS)
    return lo, min(hi)


def wg_bitwidth(row):
    lo, _ = wg_window(row)
    return next(o for o in P.WG_BITWIDTH_OPTIONS if o * 1000000 > lo)


# ---------------------------------------------------------------- quadrature
def quad_plan(row):
    """-> {"changes": [(t, pad, v)], "reads": [{"t", "count", "cmp"}], "steps": n, "doubles": [t]}; t snapped.
    cmp = the read is compared with the one before (no double step between them, PROFILE Q3)"""
    a, b = row["init"]
    st = (a, b)
    if st not in P.QD_UP:
        raise ValueError(f"init {row['init']}")
    t = row["first_ns"]
    c = 0
    ch, reads, doubles = [], [], []
    since_double = True
    nsteps = 0

    def move(tt, d):
        nonlocal st, c, nsteps
        i = P.QD_UP.index(st)
        new = P.QD_UP[(i + d) % 4]
        for k, pad in ((0, "ui_in_0"), (1, "ui_in_1")):
            if new[k] != st[k]:
                ch.append((snap(tt), pad, new[k]))
        st, c = new, c + d
        nsteps += 1
    for item in row["script"]:
        kind = item[0]
        if kind == "pause":
            t += _int(item[1], "pause")
        elif kind == "read":
            reads.append({"t": snap(t) - P.GRID_OFF_NS, "count": c, "cmp": bool(reads) and since_double})
            since_double = True
            t += P.QD_READ_WIN_NS
        elif kind == "steps":
            n, d, step = _int(item[1], "steps n", 1), item[2], _int(item[3], "step", P.QD_MIN_STEP_NS)
            if d not in (1, -1):
                raise ValueError(f"direction {d}")
            for j in range(n):
                move(t + j * step, d)
            t += n * step
        elif kind == "dither":
            n, step = _int(item[1], "dither n", 1), _int(item[2], "step", P.QD_MIN_STEP_NS)
            for j in range(2 * n):
                move(t + j * step, 1 if j % 2 == 0 else -1)
            t += 2 * n * step
        elif kind == "double":
            new = (1 - st[0], 1 - st[1])
            ch += [(snap(t), "ui_in_0", new[0]), (snap(t), "ui_in_1", new[1])]
            st = new
            doubles.append(snap(t))
            since_double = False
        else:
            raise ValueError(f"script item {item!r}")
    return {"changes": ch, "reads": reads, "steps": nsteps, "doubles": doubles, "cursor": t}


def quad_expected(row):
    """[(i, expected (C_i - C_{i-1}) mod 2**16) for every compared read i]"""
    rd = quad_plan(row)["reads"]
    return [(i, (rd[i]["count"] - rd[i - 1]["count"]) % 65536) for i in range(1, len(rd)) if rd[i]["cmp"]]


# ---------------------------------------------------------------- pulse capture
def pulse_edges(row):
    """snapped edge times e_0 .. e_m"""
    e = [row["first_ns"]]
    for w in row["levels_ns"]:
        e.append(e[-1] + w)
    return [snap(x) for x in e]


def pulse_levels(row):
    """[(value, width_ns)] of the completed levels L_1 .. L_m (L_1 = the opposite of init)"""
    e = pulse_edges(row)
    v = 1 - row["init"]
    out = []
    for a, b in zip(e, e[1:]):
        out.append((v, b - a))
        v = 1 - v
    return out


def pops(row):
    return list(row.get("pops_ns", []))


def pulse_expected(row, depth=None):
    """expected word centres W/2 (W = width in cycles; C1-C4), in order; the first FIFO_DEPTH when the row overruns"""
    lv = pulse_levels(row)
    first = next((i for i, (v, _) in enumerate(lv) if v == 0), len(lv))
    out = [(w / P.CLK_NS / P.PC_UNIT_CYCLES) % 65536 for _, w in lv[first:]]      # C3: wraps
    if row["overrun"]:
        if depth is None:
            raise ValueError("FIFO depth unknown")
        out = out[:depth]
    return out


# ---------------------------------------------------------------- stimulus
def stimulus(row):
    """(init {pad: level}, [(t, pad, v)] sorted) of the peer (PROFILE 0.1); nec_tx has none"""
    p = row["proto"]
    if p == "nec_tx":
        return {}, []
    if p == "nec_rx":
        ch = []
        for ev in row["events"]:
            for s, e in nec_bursts(ev):
                ch += [(snap(s), "ui_in_0", 0), (snap(e), "ui_in_0", 1)]
        return dict(P.IDLE["nec_rx"]), sorted(ch)
    if p == "wiegand":
        ch = []
        for s, e, pad in wg_pulses(row):
            ch += [(snap(s), pad, 0), (snap(e), pad, 1)]
        return dict(P.IDLE["wiegand"]), sorted(ch)
    if p == "quad":
        return {"ui_in_0": row["init"][0], "ui_in_1": row["init"][1]}, sorted(quad_plan(row)["changes"])
    v = row["init"]
    ch = []
    for t in pulse_edges(row):
        v = 1 - v
        ch.append((t, "ui_in_0", v))
    return {"ui_in_0": row["init"]}, ch


def pad_changes(row, s_ns):
    """{pad: [(t after edge 0, v)]} of the stimulus pads, first entry at 0 (the idle level)"""
    init, ch = stimulus(row)
    out = {pad: [(0, v)] for pad, v in init.items()}
    for t, pad, v in ch:
        lst = out[pad]
        if lst[-1][1] != v:
            lst.append((s_ns + t, v))
    return out


# ---------------------------------------------------------------- load / validate
def _last_event(row):
    p = row["proto"]
    if p == "nec_tx":
        return max(c["at_ns"] for c in row["cmds"])
    _, ch = stimulus(row)
    t = max((x[0] for x in ch), default=0)
    if p == "quad":
        t = max(t, quad_plan(row)["cursor"])
    if p in ("pulse", "wiegand", "nec_rx") and row["pops_ns"]:
        t = max(t, max(row["pops_ns"]))
    return t


def validate_row(rid, row):
    if not isinstance(row, dict) or row.get("proto") not in P.PROTOS:
        raise ValueError(f"row {rid}: no known proto")
    p = row["proto"]
    if set(row) != KEYS[p]:
        raise ValueError(f"row {rid}: keys {sorted(row)}, expected {sorted(KEYS[p])}")
    if not isinstance(row["gl"], bool) or not isinstance(row["overrun"], bool):
        raise ValueError(f"row {rid}: gl and overrun must be booleans")
    _int(row["end_ns"], f"row {rid} end_ns", 1)
    if p == "nec_tx":
        cs = row["cmds"]
        if not cs or any(c.get("kind") not in ("frame", "repeat") for c in cs):
            raise ValueError(f"row {rid}: cmds")
        ats = [_int(c["at_ns"], f"row {rid} at_ns") for c in cs]
        if ats != sorted(ats):
            raise ValueError(f"row {rid}: push times must ascend")
        if sum(len(w) for _, w in nec_tx_pushes(row)) and max(len(w) for _, w in nec_tx_pushes(row)) > 8:
            raise ValueError(f"row {rid}: more than 8 words in one push")
        nec_tx_expected(row)
        if row["period_ns"] is not None:
            _int(row["period_ns"], f"row {rid} period_ns", 1)
    elif p == "nec_rx":
        if row["pops_ns"]:
            raise ValueError(f"row {rid}: no timed pops on nec_rx rows")
        evs = row["events"]
        if not evs or any(e.get("kind") not in ("frame", "repeat", "bad") for e in evs):
            raise ValueError(f"row {rid}: events")
        prev_end = -1
        for e in evs:
            _int(e["at_ns"], f"row {rid} at_ns")
            if not isinstance(e.get("scale"), (int, float)) or not 0.5 < e["scale"] < 1.5:
                raise ValueError(f"row {rid}: scale")
            if e["kind"] == "bad":
                _int(e["bad_bit"], f"row {rid} bad_bit")
                _int(e["space_ns"], f"row {rid} space_ns", 1)
            bs = nec_bursts(e)
            if bs[0][0] <= prev_end:
                raise ValueError(f"row {rid}: transmissions overlap")
            prev_end = bs[-1][1]
    elif p == "wiegand":
        for fr in row["frames"]:
            wg_bits(fr)
            _int(fr["at_ns"], f"row {rid} at_ns")
            if not P.WG_TPW_NS[0] <= fr["tpw_ns"] <= P.WG_TPW_NS[1] or not P.WG_TPI_NS[0] <= fr["tpi_ns"] <= P.WG_TPI_NS[1]:
                raise ValueError(f"row {rid}: Tpw {fr['tpw_ns']} or Tpi {fr['tpi_ns']} outside SIA (PROFILE W2, W3)")
        lo, hi = wg_window(row)
        if row["tr_ns"] != [lo, hi] or lo >= hi:
            raise ValueError(f"row {rid}: tr_ns {row['tr_ns']}, computed window [{lo}, {hi}]")
        if row["bitwidth_ms"] != wg_bitwidth(row):
            raise ValueError(f"row {rid}: bitwidth_ms {row['bitwidth_ms']}, computed {wg_bitwidth(row)}")
        gaps = [b["at_ns"] - wg_last(a) for a, b in zip(row["frames"], row["frames"][1:])]
        if any(g <= row["bitwidth_ms"] * 1000000 for g in gaps):
            raise ValueError(f"row {rid}: a frame gap is not longer than the sigrok bit width")
        for t in row["pops_ns"]:
            if not any(wg_last(a) + hi < t < b["at_ns"] - P.POP_MARGIN_NS for a, b in zip(row["frames"], row["frames"][1:])):
                raise ValueError(f"row {rid}: pop at {t} is not between a frame's end window and the next frame")
    elif p == "quad":
        quad_plan(row)
    else:
        if row["init"] not in (0, 1) or not row["levels_ns"]:
            raise ValueError(f"row {rid}: init or levels")
        for w in row["levels_ns"]:
            _int(w, f"row {rid} level", 1)
        if row["pops_ns"] != sorted(row["pops_ns"]):
            raise ValueError(f"row {rid}: pops must ascend")
        if row["overrun"]:
            # fix 1 (C4): the kept widths must be told from the dropped ones, so every two reported widths differ by
            # more than their two tolerance bands (2 x PC_TOL counts), also around the 16-bit wrap (C3)
            cs = sorted(pulse_expected(dict(row, overrun=False)))
            if any(b - a <= 2 * P.PC_TOL for a, b in zip(cs, cs[1:] + [cs[0] + 65536])):
                raise ValueError(f"row {rid}: an overrun row needs widths that all differ by more than "
                                 f"{2 * P.PC_TOL} counts, got {cs}")
    if row["end_ns"] < _last_event(row) + P.END_MIN_NS:
        raise ValueError(f"row {rid}: end_ns {row['end_ns']} is not 20 us after the last event {_last_event(row)}")


def load(path):
    with open(path) as f:
        d = json.load(f)
    if d.get("format") != "tb-b2-rows/1" or not isinstance(d.get("rows"), dict):
        raise ValueError(f"{path}: not a tb-b2-rows/1 file")
    for rid, row in d["rows"].items():
        validate_row(rid, row)
    return d["rows"]

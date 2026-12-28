"""DMX512 transmitter checks of the tier-B judge-b1 (column `spec`; docs/plans/w11/judge-b1/PROFILE.md 4.2, 4.4).
Spec-derived: ANSI E1.11-2008 (R2018) 8.1-8.10, tables 5 and 6.

parse(view, end) -> {"pre_low": [...], "packets": [{"brk": t, "brk_ns", "mab_ns", "slots": [{"t0", "value",
"findings"}], "after": t}]}: every low run >= 88 us (E1.11 3.3) is a BREAK; after it each falling edge is a slot's
start bit, the slot's edges are those in [t0, t0 + 40 us) (the stop bits end at >= 11 * 3.92 us = 43.12 us).
check(lines, row, end) -> {"findings", "packets", "bit_ns", "breaks_ns"}; lines: change lists "out", "oe"
(uio_out_0, uio_oe_0); view = out while oe = 1, else MARK (1). Standard library only."""
import b1prof as P
import b1rows
import b1wave as W


def _slot(view, t0):
    """decode the slot starting at t0 (a fall): (value, [findings], tb estimate)"""
    f = []
    ed = [(t, v) for t, v in view[1:] if t0 < t < t0 + P.DMX_SLOT_WINDOW]
    for t, v in ed:
        d = t - t0
        k = round(d / P.DMX_TB_NOM)
        if not 1 <= k <= 9 or not k * P.DMX_TB_MIN <= d <= k * P.DMX_TB_MAX:
            f.append(f"slot at {t0} ns: edge at +{d} ns is not at k * 3.92..4.08 us for k = 1..9 (bit time, D2)")
    bits = [W.value_at(view, round(t0 + (k + 0.5) * P.DMX_TB_NOM)) for k in range(11)]
    if bits[0] != 0:
        f.append(f"slot at {t0} ns: start bit not low")
    if bits[9] != 1 or bits[10] != 1:
        f.append(f"slot at {t0} ns: stop bits {bits[9]}{bits[10]}, expected 11 (table 5)")
    rises = [t for t, v in ed if v == 1]
    tb = None
    if rises:
        k = round((rises[-1] - t0) / P.DMX_TB_NOM)
        tb = (rises[-1] - t0) / k if k else None
    return sum(bits[1 + i] << i for i in range(8)), f, tb


def parse(view, end):
    lows = W.low_intervals(view, end)
    out = {"pre_low": [], "packets": []}
    cur = None
    nxt = 0
    for a, b in lows:
        if b - a >= P.DMX_BREAK_DETECT:
            cur = {"brk": a, "brk_ns": b - a, "brk_end": b, "mab_ns": None, "slots": [], "open": b >= end}
            out["packets"].append(cur)
            nxt = b
            continue
        if a < nxt:
            continue                                   # a data-bit low inside the current slot
        if cur is None:
            out["pre_low"].append((a, b))
            continue
        if cur["mab_ns"] is None:
            cur["mab_ns"] = a - cur["brk_end"]
        v, f, tb = _slot(view, a)
        cur["slots"].append({"t0": a, "value": v, "findings": f, "tb": tb})
        nxt = a + P.DMX_SLOT_WINDOW
    return out


def check(lines, row, end):
    f = []
    out, oe = W.norm(lines["out"]), W.norm(lines["oe"])
    if not (len(oe) == 2 and oe[1][1] == 1):
        f.append(f"uio_oe_0 {oe[:4]}: expected one rise and on to the run end")
    elif W.value_at(out, oe[1][0]) != 1:
        f.append(f"uio_out_0 is 0 when the output is enabled at {oe[1][0]} ns (the line must mark)")
    view = W.gate(out, oe, 1)
    p = parse(view, end)
    for a, b in p["pre_low"]:
        f.append(f"low over [{a}, {b}] ns before the first BREAK")
    exp = b1rows.dmx_packets(row)
    got = p["packets"]
    if len(got) != len(exp):
        f.append(f"{len(got)} BREAKs, expected {len(exp)} packets")
    tbs = []
    for j, pk in enumerate(got):
        if pk["open"]:
            f.append(f"packet {j}: the BREAK at {pk['brk']} ns lasts to the run end")
            continue
        if pk["brk_ns"] < P.DMX_BREAK_MIN:
            f.append(f"packet {j}: BREAK {pk['brk_ns']} ns, below {P.DMX_BREAK_MIN} ns (D3)")
        if pk["mab_ns"] is None:
            f.append(f"packet {j}: no slot after the BREAK at {pk['brk']} ns")
            continue
        if not P.DMX_MAB_MIN <= pk["mab_ns"] < P.DMX_MAX_1S:
            f.append(f"packet {j}: MAB {pk['mab_ns']} ns, outside [12 us, 1 s) (D4)")
        sl = pk["slots"]
        for i, s in enumerate(sl):
            f += [f"packet {j} slot {i}: {x}" for x in s["findings"]]
            if s["tb"] is not None:
                tbs.append(s["tb"])
            if i + 1 < len(sl):
                gap = sl[i + 1]["t0"] - s["t0"]
                if gap < 11 * P.DMX_TB_MIN:
                    f.append(f"packet {j} slot {i}: next slot {gap} ns after its start, below 11 bit times (D1, D2)")
                if gap >= P.DMX_MAX_1S + 11 * P.DMX_TB_MAX:
                    f.append(f"packet {j} slot {i}: MARK between slots of 1 s or more (D5)")
        if j + 1 < len(got):
            b2b = got[j + 1]["brk"] - pk["brk"]
            if not P.DMX_B2B_MIN <= b2b <= P.DMX_MAX_1S:
                f.append(f"packets {j}, {j + 1}: BREAK to BREAK {b2b} ns, outside [1204 us, 1 s] (D7)")
            if sl and got[j + 1]["brk"] - sl[-1]["t0"] < 11 * P.DMX_TB_MIN:
                f.append(f"packet {j + 1}: BREAK at {got[j + 1]['brk']} ns inside the last slot of packet {j}")
        if j < len(exp):
            vals = [s["value"] for s in sl]
            if vals != exp[j]:
                d = next((i for i, (x, y) in enumerate(zip(vals, exp[j])) if x != y), min(len(vals), len(exp[j])))
                f.append(f"packet {j}: {len(vals)} slots, expected {len(exp[j])}; first difference at slot {d}: "
                         f"{vals[d] if d < len(vals) else None}, expected {exp[j][d] if d < len(exp[j]) else None}")
    return {"findings": f, "packets": got, "bit_ns": round(sum(tbs) / len(tbs), 1) if tbs else None,
            "breaks_ns": [pk["brk"] for pk in got]}

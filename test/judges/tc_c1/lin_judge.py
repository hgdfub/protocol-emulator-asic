#!/usr/bin/env python3
"""W11 tier-C judge c1 (role 辛): the LIN slave publisher judge (PROFILE.md Part L, §L7 columns). Blind to the
firmware. Pipeline per run directory: pin dump (pins.vcd) -> pad view (test/host/adapter.pad_wave) -> the line view
of uio[0] (common.line_view) -> judge VCD (the bus, 1 ns) -> sigrok uart + lin (third party) -> spec checks ->
verdict.json and one 'GC run=' line.

Columns: rc (harness), sig (third party), bits, tim, csum, rx (spec-derived), kauto (project rule), hyg.

  lin_judge.py RUNDIR ROW_LINE PLAN_JSON     judge one run (writes RUNDIR/verdict.json, judge.vcd, sigrok.tsv)
Standard library plus test/judges/vcd1.py and test/host/adapter.py; sigrok-cli only in the judge image."""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import c1_common as cm  # noqa: E402
import lin_spec as ls  # noqa: E402

COLS = ("rc", "sig", "bits", "tim", "csum", "kauto", "rx", "hyg")
LINE_J = 0
RANK = {"error": 1}
_ID = re.compile(r"ID: ([0-9A-F]{2}) Parity: (\d) \((ok|bad)\)")


# ---------------------------------------------------------------- third-party decoder output
def sigrok_texts(vcd_path, baud):
    """one sigrok-cli run: uart (rx = the bus, nominal baud, 8N1, LSB first) stacked with lin (version 2), all lin
    annotation classes"""
    args = ["-P", f"uart:rx=lin:baudrate={baud}:data_bits=8:parity=none:stop_bits=1.0:bit_order=lsb-first,"
            "lin:version=2"]
    return cm.run_ann(vcd_path, args, "lin")


def _lin_cls(dec, text, start, rows):
    """the annotation class of a lin text (lin/pd.py: control 1, data 0, error 2, inline_error 3)"""
    if dec != "lin":
        return None
    if text == "Break condition":
        return "control"
    if text in ("Sync is not 0x55", "Checksum invalid") or re.fullmatch(r"P != \d", text):
        return "error"
    if text == "Error":
        return "inline_error"
    m = _ID.fullmatch(text)
    if m:
        return "data" if m.group(3) == "ok" else "inline_error"
    if text == "Sync" or re.fullmatch(r"Data: 0x[0-9A-F]{2}", text):
        return "data"
    if re.fullmatch(r"Checksum: 0x[0-9A-F]{2}", text):
        bad = any(r[0] == start and r[4] == "Checksum invalid" for r in rows)
        return "inline_error" if bad else "data"
    return None


def sigrok_parse(lines):
    return cm.parse_lines(lines, _lin_cls)


def _token(cls, text):
    if cls == "control":
        return "BRK" if text == "Break condition" else f"?{text}"
    if cls == "error":
        if text == "Sync is not 0x55":
            return "E:SYNC"
        if text.startswith("P != "):
            return "E:PAR"
        if text == "Checksum invalid":
            return "E:CSUM"
        return f"E?{text}"
    if text == "Sync":
        return "SYNC"
    if text == "Error":
        return "ERR"
    m = _ID.fullmatch(text)
    if m:
        return f"ID:{m.group(1)}:{m.group(3)}"
    m = re.fullmatch(r"Data: 0x([0-9A-F]{2})", text)
    if m:
        return f"D:{m.group(1)}"
    m = re.fullmatch(r"Checksum: 0x([0-9A-F]{2})", text)
    if m:
        return (f"C:{m.group(1)}" if cls == "data" else f"C!:{m.group(1)}")
    return f"?{text}"


def tokens(rows):
    """rows (start, end, dec, cls, text) -> [(token, start, text)] ordered by start, error class after the others"""
    out = [(_token(c, x), a, x, RANK.get(c, 0)) for a, b, d, c, x in rows if d == "lin"]
    out.sort(key=lambda r: (r[1], r[3]))
    return [(t, a, x) for t, a, x, _ in out]


def _slot_of(slots, t):
    k = None
    for i, s in enumerate(slots):
        if t >= s["t_brk"]:
            k = i
    return k


# ---------------------------------------------------------------- the chip's bytes
def chip_bytes(chip, s0, end, T):
    """the chip's bytes from its pull signal: start falls (a pull start; the next one at least 9.5 T after the
    previous); per byte its start time and the pull level in each cell's sample window (7/16..10/16 of T)"""
    out = []
    starts = [a for a, _ in cm.pulls(chip, end) if s0 <= a < end]
    nxt = s0
    for a in starts:
        if a < nxt:
            continue
        cells = []
        for c in range(10):
            lv = cm.level_over(chip, a + c * T + 7 * T / 16, a + c * T + 10 * T / 16)
            cells.append(lv.pop() if len(lv) == 1 else None)
        out.append({"start": a, "cells": cells})
        nxt = a + 9.5 * T
    return out


def _want_cells(b):
    return [1 - lv for lv in ls.byte_cells(b)]          # chip pull = 1 for a 0 cell


def _byte_tim(chip, by, b, T, end, nb):
    """edges of the chip inside one byte on the bit-rate grid (PROFILE §L4)"""
    f = []
    s = by["start"]
    want = _want_cells(b)
    trans = [k for k in range(1, 10) if want[k] != want[k - 1]]
    lim = s + 10 * T * (1 + ls.SLAVE_TOL)
    edges = [t for t, _ in chip if s < t <= min(lim, end)]
    if nb is not None:
        edges = [t for t in edges if t < nb]
    if len(edges) != len(trans):
        f.append(f"byte 0x{b:02X} at {s} ns: {len(edges)} chip edges, {len(trans)} expected (glitch or wrong rate)")
    for k, e in zip(trans, edges):
        tol = ls.SLAVE_TOL * k * T + ls.QUANT_NS
        if abs(e - s - k * T) > tol:
            f.append(f"byte 0x{b:02X} at {s} ns: edge {e - s} ns after the start, {k} T = {k * T:.0f} +- {tol:.0f}")
    return f


def check_chip(pw, row, slots, exp, result):
    lv = cm.line_view(pw, LINE_J)
    chip, end = lv.changes("chip"), pw.end_time
    T = ls.T_ns(row["baud"])
    bits, tim, kauto, info = [], [], [], {"starts_ns": []}
    cp = cm.pulls(chip, end)
    if slots:
        for a, b in cp:
            if a < slots[0]["t_brk"]:
                bits.append(f"chip pull {a}-{b} ns before the first header")
    for i, s in enumerate(slots):
        for a, b in cp:
            if s["t_brk"] <= a <= s["t_pid"]:
                bits.append(f"slot {i} ({s['tok']}): chip pull {a}-{b} ns inside the header")
        w0, w1 = s["t_pid"] + 1, s["next"]
        want = exp["chip"][i]
        got = chip_bytes(chip, w0, w1, T)
        info["starts_ns"] += [g["start"] for g in got]
        if want is None:
            for a, b in cp:
                if w0 <= a < w1:
                    bits.append(f"slot {i} ({s['tok']}): chip pull {a}-{b} ns where it must stay silent")
            continue
        colp = exp["col"][i]
        nfull = colp[0] if colp else len(want)
        if not got:
            bits.append(f"slot {i} ({s['tok']}): no response from the chip")
            continue
        s0 = got[0]["start"]
        if s0 < s["pid_end"]:
            tim.append(f"slot {i}: first start {s0} ns before the end of the PID stop bit {s['pid_end']} ns "
                       f"(response space negative, LIN L1156-1159)")
        if s0 > s["kauto_end"]:
            kauto.append(f"slot {i}: first start {s0} ns, later than PID start + {ls.KAUTO_T} T_m = {s['kauto_end']} "
                         f"ns (response space {(s0 - s['pid_end']) / s['Tm']:.2f} T_m > 6)")
        for k in range(min(nfull, len(got))):
            g, b = got[k], want[k]
            wc = _want_cells(b)
            bad = [c for c in range(10) if g["cells"][c] != wc[c]]
            if bad:
                bits.append(f"slot {i} byte {k} (0x{b:02X}) at {g['start']} ns: cells {bad} wrong "
                            f"(pulled {g['cells']}, want {wc})")
            nb = got[k + 1]["start"] if k + 1 < len(got) else None
            tim += [f"slot {i}: " + x for x in _byte_tim(chip, g, b, T, w1, nb)]
            if nb is not None and nb < g["start"] + 10 * T * (1 - ls.SLAVE_TOL) - ls.QUANT_NS:
                tim.append(f"slot {i} byte {k}: next start {nb - g['start']:.0f} ns after this one, "
                           f"< 10 T (1 - 1.5 %) - 50 ns")
        if colp is None:
            if len(got) < len(want):
                bits.append(f"slot {i} ({s['tok']}): {len(got)} bytes, {len(want)} expected")
            elif len(got) > len(want):
                bits.append(f"slot {i} ({s['tok']}): {len(got) - len(want)} chip bytes after the checksum")
            if len(got) >= len(want):
                last = got[len(want) - 1]["start"]
                lenr = last + 10 * T - s["pid_end"]
                if lenr > s["resp_max_ns"]:
                    tim.append(f"slot {i}: response {lenr:.0f} ns > TResponse_Maximum {s['resp_max_ns']:.0f} ns "
                               f"(LIN L1310, L1330)")
        else:
            j, kk = colp
            bits += [f"slot {i} ({s['tok']}): " + x for x in _col_bits(chip, got, want, j, kk, T, w1)]
    if slots:
        for a, b in cp:
            if a >= slots[-1]["next"]:
                bits.append(f"chip pull {a}-{b} ns after the last frame slot")
    for a, b in cm.pulls(lv.changes("drive1"), end):
        info.setdefault("drive1", []).append([a, b])
    return bits, tim, kauto, info


def _col_bits(chip, got, want, j, k, T, w1):
    """the collision byte J: cells before bit K as sent; no chip pull in bit K's cell (1/16..15/16) nor in the sample
    window of any later 1 cell (data or stop); no chip byte after J (LIN L1812-1814)"""
    f = []
    if len(got) <= j:
        return [f"only {len(got)} bytes before the collision byte {j}"]
    g = got[j]
    s, wc = g["start"], _want_cells(want[j])
    for c in range(0, k + 1):
        if g["cells"][c] != wc[c]:
            f.append(f"byte {j} cell {c} (before the collision bit) pulled={g['cells'][c]}, want {wc[c]}")
    lvk = cm.level_over(chip, s + (k + 1) * T + T / 16, s + (k + 1) * T + 15 * T / 16)
    if 1 in lvk:
        f.append(f"byte {j}: the chip pulls inside the collision bit {k} (it sends 1 there)")
    for c in range(k + 2, 10):
        if wc[c] == 0 and g["cells"][c] != 0:
            f.append(f"byte {j} cell {c}: the chip pulls a cell where it sends 1")
    if len(got) > j + 1:
        f.append(f"{len(got) - j - 1} chip bytes after the collision byte {j}: no abort")
    else:
        late = [a for a, _ in cm.pulls(chip, w1) if s + 10 * T * (1 + ls.SLAVE_TOL) < a < w1]
        if late:
            f.append(f"chip pull at {late[0]} ns after the collision byte")
    return f


def check_master(pw, row, slots, result):
    """rc: the master's pulls on the line = the schedule (+ the reported collision pulls), integer ns"""
    f = []
    ext = cm.line_view(pw, LINE_J).changes("ext")
    want = []
    for s in slots:
        want += s["edges"]
    for c in (result.get("peer") or {}).get("col") or []:
        want += [(int(c[1]), 1), (int(c[2]), 0)]
    want.sort()
    got = [(t, 1 - v) for t, v in ext[1:]]
    if ext[0][1] != 1:
        f.append("the bench line is low at edge 0")
    if got != want:
        n = next((k for k in range(min(len(got), len(want))) if got[k] != want[k]), min(len(got), len(want)))
        f.append(f"master edges differ from the schedule at #{n}: got {got[n:n + 2]}, want {want[n:n + 2]} "
                 f"({len(got)} vs {len(want)} edges)")
    return f


def check_col_peer(pw, row, slots, exp, result, T):
    """rc: each collision pull of the peer covers 1/16..15/16 of bit K's cell of byte J, timed from the chip's start"""
    f = []
    chip = cm.line_view(pw, LINE_J).changes("chip")
    rep = {int(c[0]): c for c in (result.get("peer") or {}).get("col") or []}
    for i, s in enumerate(slots):
        cp = exp["col"][i]
        if cp is None:
            if i in rep:
                f.append(f"slot {i}: a collision pull where the row has none")
            continue
        got = chip_bytes(chip, s["t_pid"] + 1, s["next"], T)
        if len(got) <= cp[0]:
            if i in rep:
                f.append(f"slot {i}: a collision pull without the chip's byte {cp[0]}")
            continue
        if i not in rep:
            f.append(f"slot {i}: no collision pull reported")
            continue
        sj = got[cp[0]]["start"]
        a = sj + (cp[1] + 1) * T + T / 16
        b = sj + (cp[1] + 1) * T + 15 * T / 16
        if abs(rep[i][1] - a) > 1 or abs(rep[i][2] - b) > 1:
            f.append(f"slot {i}: collision pull {rep[i][1]}-{rep[i][2]} ns, want {a:.0f}-{b:.0f}")
    return f


def rc_findings(result, row, pw, slots, exp):
    f = []
    if not result.get("complete"):
        f.append(f"run not complete: {result.get('error')}")
    peer = result.get("peer") or {}
    if peer.get("error"):
        f.append(f"peer error: {peer['error']}")
    if not peer.get("done"):
        f.append("the peer master did not finish")
    want = [fr["tok"] for fr in row["frames"]]
    if peer.get("plan") != want:
        f.append(f"the peer's plan {peer.get('plan')} is not the row's {want}")
    if pw is None:
        return f + ["no pad view"]
    f += check_master(pw, row, slots, result)
    f += check_col_peer(pw, row, slots, exp, result, ls.T_ns(row["baud"]))
    return f


def sig_findings(srows, slots, exp):
    if srows is None:
        return ["no sigrok output"]
    f = []
    toks = tokens(srows)
    if slots:
        pre = [t for t, a, _ in toks if a < slots[0]["t_brk"]]
        if pre:
            f.append(f"decoder output before the first header: {pre[:4]}")
    for i, s in enumerate(slots):
        got = [t for t, a, _ in toks if _slot_of(slots, a) == i]
        alts = exp["tokens"][i]
        if got not in alts:
            f.append(f"slot {i} ({s['tok']}): decoder {got}, want {alts[0] if len(alts) == 1 else alts}")
    return f


def csum_findings(srows, slots, exp):
    """on the decoded bytes of each complete chip response: checksum = LIN rule over the decoded PID and data"""
    if srows is None:
        return []
    f = []
    toks = tokens(srows)
    for i, s in enumerate(slots):
        if exp["chip"][i] is None or exp["col"][i] is not None:
            continue
        mine = [(t, x) for t, a, x in toks if _slot_of(slots, a) == i]
        idt = [x for t, x in mine if t.startswith("ID:")]
        data = [int(t[2:], 16) for t, _ in mine if t.startswith("D:")]
        cs = [int(t.split(":")[1], 16) for t, _ in mine if t.startswith("C")]
        if not idt or not cs:
            continue                                    # nothing decoded: column sig
        m = _ID.fullmatch(idt[0])
        p = int(m.group(1), 16) | int(m.group(2)) << 6
        want = ls.frame_checksum(p, data)
        if cs[0] != want:
            f.append(f"slot {i}: decoded checksum 0x{cs[0]:02X}, LIN rule over PID 0x{p:02X} and data "
                     f"{' '.join(f'{b:02X}' for b in data)} gives 0x{want:02X}")
    return f


def rx_findings(result, plan, exp):
    try:
        recs, f = cm.rx_classify(list(result.get("pops") or []), (plan or {}).get("rx_format") or {},
                                 {"ok": True, "err": True})
    except ValueError as e:
        return [f"plan: {e}"]
    if recs != exp["rx"]:
        f.append(f"RX records {[(k, f'{v:02X}') for k, v in recs]}, want {[(k, f'{v:02X}') for k, v in exp['rx']]}")
    return f


def t0_of(result):
    s_r = result.get("s_r")
    return None if s_r is None else (int(s_r) + ls.FIRST_BREAK_CYCLES) * ls.CLK_NS


def judge(pw, row, result, plan, srows):
    exp = ls.expect(row)
    t0 = t0_of(result)
    cols = {c: [] for c in COLS}
    info = {"nominal_bit_ns": round(ls.T_ns(row["baud"]), 1)}
    if t0 is None or pw is None:
        cols["rc"].append("no START cycle (s_r) or no pin dump")
        slots = []
    else:
        slots, _ = ls.schedule(row, t0)
        cols["rc"] += rc_findings(result, row, pw, slots, exp)
        b, t, k, inf = check_chip(pw, row, slots, exp, result)
        cols["bits"], cols["tim"], cols["kauto"] = b, t, k
        info.update(inf)
        lv = cm.line_view(pw, LINE_J)
        info["first_change_ns"] = next((x for x, _ in lv.changes("bus")[1:]), None)
        for a, b2 in inf.get("drive1", []):
            cols["hyg"].append(f"the chip drives 1 on the open-drain line {a}-{b2} ns")
    if t0 is not None and pw is not None:
        cols["sig"] = sig_findings(srows, slots, exp)
        cols["csum"] = csum_findings(srows, slots, exp)
    else:
        cols["sig"] = ["no run to decode"]
    cols["rx"] = rx_findings(result, plan, exp)
    cols["hyg"] += cm.hyg_findings(result)
    return {c: ("FAIL" if cols[c] else "PASS", cols[c]) for c in COLS}, info


def verdict(cols, want):
    return cm.verdict(cols, want)


# ---------------------------------------------------------------- one run directory
def bus_vcd(pw, path):
    lv = cm.line_view(pw, LINE_J)
    with open(path, "w") as f:
        f.write(cm.judge_vcd_text({"lin": lv.changes("bus")}, pw.end_time))


def judge_dir(d, row_line, plan_path):
    import adapter
    row = ls.parse_row(row_line)
    result = json.load(open(os.path.join(d, "result.json")))
    plan = json.load(open(plan_path)) if plan_path and os.path.exists(plan_path) else None
    pw, srows, notes = None, None, []
    try:
        pw, _ = adapter.pad_wave(cm.read_dump(d))
    except Exception as e:  # noqa: BLE001 - a dump that cannot be read is the rc column's finding
        notes.append(f"pin dump: {type(e).__name__}: {e}")
    if pw is not None:
        try:
            vp = os.path.join(d, "judge.vcd")
            bus_vcd(pw, vp)
            srows = sigrok_parse(sigrok_texts(vp, row["baud"]))
            with open(os.path.join(d, "sigrok.tsv"), "w") as f:
                f.write(cm.tsv(srows))
        except Exception as e:  # noqa: BLE001 - recorded; the sig column is FAIL without output
            notes.append(f"sigrok: {type(e).__name__}: {e}")
    cols, info = judge(pw, row, result, plan, srows)
    for n in notes:
        c = "rc" if n.startswith("pin dump") else "sig"
        cols[c] = ("FAIL", cols[c][1] + [n])
    v, ok, fails = verdict(cols, row["want"])
    out = {"run": row["key"], "proto": "lin", "row": row["line"], "verdict": v, "want": row["want"],
           "as_wanted": ok, "fails": fails, "columns": {c: {"result": r, "findings": x[:20]} for c, (r, x) in
                                                       cols.items()}, "info": info}
    with open(os.path.join(d, "verdict.json"), "w") as f:
        json.dump(out, f, indent=1)
    line = cm.gc_line(row["key"], "lin", v, row["want"], ok, fails, cols, info)
    print(line, flush=True)
    return out


if __name__ == "__main__":
    if len(sys.argv) != 4:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    judge_dir(sys.argv[1], sys.argv[2], sys.argv[3])

#!/usr/bin/env python3
"""W11 tier-C judge c1 (role 辛): synthetic runs for the offline tests and the calibration (PROFILE.md §L4, §W5
thresholds). A synthetic run is what a bench run gives the judge: the pad view (vcd1.Wave with uio_in_j, uio_oe_j,
uio_out_j), result.json content, the plan's rx_format, and decoder-like rows (what sigrok would show for the bus the
synth made; the calibration replaces them with real sigrok output on the same bus).

Knobs bend one property at a time (the names are those of tests/test_tc_c1.py). Standard library only."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import c1_common as cm  # noqa: E402
import lin_spec as ls  # noqa: E402
import ow_spec as osp  # noqa: E402

S_R = 4000                 # START cycle of the synthetic runs
END_AFTER_NS = 100000
LIN_FMT = {"ok": {"mask": 0xFF00, "match": 0x0100, "shift": 0}, "err": {"mask": 0xFF00, "match": 0x0200, "shift": 0}}
OW_FMT = {"byte": {"mask": 0xFF00, "match": 0x0100, "shift": 0}, "reset": {"mask": 0xFF00, "match": 0x0200}}


def to_changes(ivs, active=1):
    """intervals [(a, b)] -> change list of a signal that is `active` inside them, 1 - active elsewhere"""
    ivs = sorted((int(round(a)), int(round(b))) for a, b in ivs if b > a)
    merged = []
    for a, b in ivs:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    out = [(0, 1 - active)]
    for a, b in merged:
        if a == 0:
            out = [(0, active)]
        else:
            out.append((a, active))
        out.append((b, 1 - active))
    return out


def pad_wave(j, ext_pulls, chip_pulls, drive1, end):
    oe = to_changes(list(chip_pulls) + list(drive1), 1)
    out = to_changes(drive1, 1)
    return cm.vcd1.Wave({f"uio_in_{j}": to_changes(ext_pulls, 0), f"uio_oe_{j}": oe, f"uio_out_{j}": out}, end)


def base_result(knobs, plan_toks, words, col=None):
    fin = {"flags": 0, "chip_stat": 0, "hif_err": 0, "ill": 0, "overrun": 0, "op_rej": 0, "drained": True}
    fin.update(knobs.get("finish", {}))
    ok = knobs.get("complete", True)
    return {"complete": ok, "error": None if ok else "synthetic: not complete", "s_r": S_R, "pops": words,
            "finish": fin, "padmon": {"checks": 1, "errors": []},
            "peer": {"done": True, "error": knobs.get("peer_error"), "plan": knobs.get("peer_plan", plan_toks),
                     "col": col or []}}


# ================================================================ LIN
def _cells_pulls(start, b, Tc, upto=10):
    """pull intervals of a byte sent from `start` with cell time Tc, cells 0..upto-1"""
    cells = ls.byte_cells(b)
    out = []
    for c in range(upto):
        if cells[c] == 0:
            out.append((start + c * Tc, start + (c + 1) * Tc))
    return out


def lin_rows(s, bus_bytes, starts, after_fb, row):
    """decoder-like rows (lin/pd.py texts and classes) for one slot"""
    T = ls.T_ns(row["baud"])
    Tm = s["Tm"]
    r = []

    def put(t, cls, text):
        r.append((int(round(t)), int(round(t + T)), "lin", cls, text))
    if s["kind"] == "fb":
        put(s["t_brk"] + 10 * Tm, "inline_error", "Error")
        put(s["t_pid"], "inline_error", "Error")
        return r
    put(s["t_brk"], "control", "Break condition")
    if after_fb:
        put(s["t_brk"] + T, "inline_error", "Error")
    put(s["t_brk"] + (row["brk"] + row["del"]) * Tm, "data", "Sync")
    if s["sync"] != 0x55:
        put(s["t_brk"] + (row["brk"] + row["del"]) * Tm, "error", "Sync is not 0x55")
    p = s["pid"]
    i, par = p & 0x3F, p >> 6
    if ls.parity_ok(p):
        put(s["t_pid"], "data", f"ID: {i:02X} Parity: {par} (ok)")
    else:
        put(s["t_pid"], "error", f"P != {ls.pid(i) >> 6}")
        put(s["t_pid"], "inline_error", f"ID: {i:02X} Parity: {par} (bad)")
    if len(bus_bytes) >= 2:
        for b, t in zip(bus_bytes[:-1], starts[:-1]):
            put(t + T, "data", f"Data: 0x{b:02X}")
        c = bus_bytes[-1]
        ok = ls.decoder_csum_ok(p, bus_bytes[:-1], c)
        put(starts[-1] + T, "data" if ok else "inline_error", f"Checksum: 0x{c:02X}")
        if not ok:
            put(starts[-1] + T, "error", "Checksum invalid")
    return r


def lin_synth(row, knobs):
    T = ls.T_ns(row["baud"])
    t0 = (S_R + ls.FIRST_BREAK_CYCLES) * ls.CLK_NS
    slots, end_s = ls.schedule(row, t0)
    exp = ls.expect(row)
    Tc = T * knobs.get("scale", 1.0)
    ext = []
    medges = []
    for s in slots:
        medges += s["edges"]
    if "ext_shift" in knobs:
        k, d = knobs["ext_shift"]
        medges[k] = (medges[k][0] + d, medges[k][1])
    cur = None
    for t, p in medges:
        if p:
            cur = t
        else:
            ext.append((cur, t))
    chip, col, rows, recs = [], [], [], []
    after_fb = False
    last_end0 = None
    for i, s in enumerate(slots):
        want = exp["chip"][i]
        send = list(want) if want is not None else None
        if send is None and i in knobs.get("answer", set()):
            send = [0x12, 0x34, ls.frame_checksum(s["pid"], [0x12, 0x34])]
        if knobs.get("silent"):
            send = None
        bus_bytes, starts = list(s["mbytes"]), [s["t_pid"] + 10 * s["Tm"] * (k + 1) for k in range(len(s["mbytes"]))]
        if send is not None:
            if i in knobs.get("drop_last", set()):
                send = send[:-1]
            for si, bi, bit in knobs.get("flip", set()):
                if si == i:
                    send[bi] ^= 1 << bit
            st = s["pid_end"] + knobs.get("space", {}).get(i, round(T))
            starts = []
            for k in range(len(send)):
                if k:
                    st = starts[-1] + 10 * Tc + knobs.get("gap", {}).get((i, k), 0)
                starts.append(int(round(st)))
            colp = exp["col"][i]
            n_send, cut = len(send), None
            bus_bytes = list(send)
            if colp:
                j, kk = colp
                mode = knobs.get("abort", "bit")
                n_send = {"bit": j + 1, "byte": j + 1, "none": len(send), "late": j + 2}[mode]
                cut = (j, kk + 1) if mode == "bit" else None
                sj = starts[j]
                on, off = int(round(sj + (kk + 1) * T + T / 16)), int(round(sj + (kk + 1) * T + 15 * T / 16))
                ext.append((on, off))
                col.append([i, on, off])
                v = send[j] & ~(1 << kk)
                if mode == "bit":
                    v |= 0xFF & ~((1 << (kk + 1)) - 1)
                bus_bytes = send[:j] + [v] + (send[j + 1:n_send] if n_send > j + 1 else [])
            for k in range(n_send):
                upto = cut[1] if (cut and k == cut[0]) else 10
                chip += _cells_pulls(starts[k], send[k], Tc, upto)
            starts = starts[:n_send]
            bus_bytes = bus_bytes[:n_send]
            if i == 0 and starts:
                last_end0 = starts[-1] + 10 * Tc
        rows += lin_rows(s, bus_bytes, starts, after_fb, row)
        after_fb = s["kind"] == "fb"
    for x in knobs.get("extra_pull", []):
        if x[0] == "pid":
            a = slots[0]["t_pid"] + x[1]
        elif x[0] == "end":
            a = last_end0 + x[1]
        else:
            a = x[0]
        chip.append((a, a + x[-1]))
    recs = list(exp["rx"])
    if knobs.get("rx_err_as_ok"):
        recs = [("ok", v) for _, v in recs]
    recs = knobs.get("rx", recs)
    words = [(0x0100 if k == "ok" else 0x0200) | v for k, v in recs] + list(knobs.get("rx_words", []))
    d1 = []
    if "drive1" in knobs:
        a, dur = knobs["drive1"]
        d1 = [(a, a + dur)]
    end = end_s + END_AFTER_NS
    pw = pad_wave(0, ext, chip, d1, end)
    rows = _edit_rows(rows, knobs, slots, "lin")
    plan = {"rx_format": LIN_FMT}
    return {"pw": pw, "result": base_result(knobs, [f["tok"] for f in row["frames"]], words, col), "plan": plan,
            "sigrows": sorted(rows)}


def _edit_rows(rows, knobs, slots, dec):
    if "sig_drop" in knobs:
        import lin_judge as lj
        drop = knobs["sig_drop"]
        rows = [r for r in rows if lj._token(r[3], r[4]) != drop]
    if "sig_csum" in knobs:
        out, done = [], False
        for r in rows:
            if not done and r[4].startswith("Checksum: "):
                r = (r[0], r[1], r[2], r[3], f"Checksum: 0x{knobs['sig_csum']:02X}")
                done = True
            out.append(r)
        rows = out
    if "sig_add" in knobs:
        d, c, x = knobs["sig_add"]
        t = slots[0]["t_pid"] + 1 if dec == "lin" else slots[0]["t_rise"] + 1
        rows = rows + [(t, t + 1000, d, c, x)]
    if "sig_text" in knobs:
        net = [k for k, r in enumerate(rows) if r[3] == "text"]
        for idx, x in knobs["sig_text"].items():
            k = net[idx]
            rows[k] = rows[k][:4] + (x,)
    return rows


# ================================================================ 1-Wire
def _ow_model(row, slots, fault):
    """(sends, cuts). sends: chip-sent bit per read slot {i: bit} with the expected model (fault None) or a faulty
    one: 'lenient' answers 0xBE after a mismatching Match ROM or without a ROM command; 'resume' continues an
    interrupted scratchpad after the next reset. cuts: {reset slot index: the bit the slave would send next} for the
    resets that come while it is sending (fix 1; this function's own state machine, strict unless a fault is named,
    not ow_spec.expect's)"""
    e_sends = None
    if fault is None:
        e = osp.expect(row)
        e_sends = {i: x["bit"] for i, x in enumerate(e["slots"]) if x["send"]}
    st, buf, src, pos, sends, rest, cuts = "wait", [], [], 0, {}, None, {}
    for i, s in enumerate(slots):
        if s["kind"] == "rst":
            if st in ("sendrom", "sendsp"):
                cuts[i] = src[pos]
            if st == "sendsp" and fault == "resume":
                rest = src[pos:]
            st, buf = "rom", []
            continue
        if st in ("sendrom", "sendsp") and s["kind"] == "r":
            sends[i] = src[pos]
            pos += 1
            if pos == len(src):
                st = "fn" if st == "sendrom" else "wait"
            continue
        if st == "wait":
            continue
        buf.append(0 if s["kind"] == "w0" else 1)
        if st in ("rom", "fn") and len(buf) == 8:
            v = sum(b << k for k, b in enumerate(buf))
            buf = []
            if st == "rom" and v == 0x33:
                st, src, pos = "sendrom", osp.bits_of(row["rom"]), 0
                if rest:
                    st, src, rest = "sendsp", rest, None
            elif st == "rom" and v == 0xCC:
                st = "fn"
            elif st == "rom" and v == 0x55:
                st = "match"
            elif v == 0xBE and (st == "fn" or fault == "lenient"):
                st, src, pos = "sendsp", osp.bits_of(row["sp"]), 0
            else:
                st = "wait"
        elif st == "match" and len(buf) == 64:
            st = "fn" if (buf == osp.bits_of(row["rom"]) or fault == "lenient") else "wait"
            buf = []
    return (sends if e_sends is None else e_sends), cuts


def ow_synth(row, knobs):
    t0 = (S_R + osp.FIRST_RESET_CYCLES) * osp.CLK_NS
    slots, end_s = osp.schedule(row, t0)
    exp = osp.expect(row)
    medges = []
    for s in slots:
        medges += [[s["t_fall"], 1], [s["t_rise"], 0]]
    if "ext_shift" in knobs:
        k, d = knobs["ext_shift"]
        medges[k][0] += d
    ext = [(medges[k][0], medges[k + 1][0]) for k in range(0, len(medges), 2)]
    fault = "lenient" if knobs.get("answer_after_mismatch") else ("resume" if knobs.get("resume_after_reset")
                                                                     else None)
    sends, cuts = _ow_model(row, slots, fault)
    chip, presence = [], {}
    pdh, pdl = knobs.get("pd_high", 30000), knobs.get("pd_low", 120000)
    r0s, r0e = knobs.get("r0_start", 500), knobs.get("r0_end", 30000)
    nsent = 0
    for i, s in enumerate(slots):
        if knobs.get("silent"):
            continue
        if s["kind"] == "rst":
            if i not in knobs.get("no_presence", set()):
                chip.append((s["t_rise"] + pdh, s["t_rise"] + pdh + pdl))
            # fix 1 (PROFILE §W5 "Read cut by a reset"): a slave that is sending answers the reset's fall as it
            # answers a read slot's; with a 0 due it pulls (knob no_cut_pull: it does not). Knob rst_pulls {reset
            # slot index: [(start, end) ns after that reset's fall]} gives the pulls under a reset low instead.
            rp = knobs.get("rst_pulls", {}).get(i)
            if rp is None:
                rp = [(r0s, r0e)] if (cuts.get(i) == 0 and not knobs.get("no_cut_pull")) else []
            chip += [(s["t_fall"] + a, s["t_fall"] + b) for a, b in rp]
            continue
        if i in knobs.get("write_pull", set()):
            chip.append((s["t_fall"] + 1000, s["t_fall"] + 30000))
        if i in sends:
            bit = sends[i] ^ (1 if nsent in knobs.get("flip_bit", set()) else 0)
            nsent += 1
            if bit == 0:
                chip.append((s["t_fall"] + r0s, s["t_fall"] + r0e))
    for a, dur in knobs.get("extra_pull", []):
        chip.append((a, a + dur))
    # the bus bits the decoder sees (low < 15 us after the fall = 1) and the presence (a pull within 60 us)
    bus = []
    for i, s in enumerate(slots):
        if s["kind"] == "rst":
            presence[i] = any(s["t_rise"] <= a < s["t_rise"] + 60000 for a, _ in chip)
            bus.append(None)
            continue
        lowend = s["t_rise"]
        for a, b in sorted(chip):
            if a <= lowend and b > lowend:
                lowend = b
        bus.append(1 if lowend - s["t_fall"] < 15000 else 0)
    rows = [(slots[k]["t_fall"], slots[k]["t_fall"] + 1000, "onewire_network", "text", x)
            for x, k in osp.network_texts(slots, bus, presence)]
    recs = knobs.get("rx", exp["rx"])
    words = [(0x0200 if k == "reset" else 0x0100 | v) for k, v in recs] + list(knobs.get("rx_words", []))
    d1 = []
    if "drive1" in knobs:
        a, dur = knobs["drive1"]
        d1 = [(a, a + dur)]
    pw = pad_wave(1, ext, chip, d1, end_s + END_AFTER_NS)
    rows = _edit_rows(rows, knobs, slots, "ow")
    return {"pw": pw, "result": base_result(knobs, list(row["toks"]), words), "plan": {"rx_format": OW_FMT},
            "sigrows": sorted(rows)}

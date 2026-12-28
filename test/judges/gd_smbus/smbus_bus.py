#!/usr/bin/env python3
"""W11-J SMBus+PEC judge: the bus part (role 寅; PROFILE.md §3, §6). Standard library plus test/judges/vcd1.py.

spec_ref: SMBus 3.3.1 Table 2 (L819-846, Notes 2 and 5), §5.2 (L1522-1556), §5.3.3 (L1725-1749); UM10204 Rev. 6
Table 10 note [4] (data valid by the set-up time before a stretching device releases SCL).

view(pw) -> vcd1.Wave of the bus from the pad view (adapter.pad_wave or smbus_synth): scl, sda = the wired-AND lines
  (0 if the chip pulls, else the bench level uio_in_j); scl_chip, sda_chip = the chip's pull (uio_oe_j and not
  uio_out_j); scl_ext, sda_ext = the bench level (the peer's drive with the pull-up).
check(bw, exp_msgs) -> {"tim": [...], "bits": [...], "harness": [...], "info": {...}}:
  Events are taken in time order; at one time the SCL change counts first, so an SDA change at an SCL rise is an SDA
  change while SCL is high. START / repeated START / STOP = an SDA line change while SCL is high.
  tim (the chip's own drives, PROFILE §6):
    - an SMBDAT drive change while SMBCLK is high;
    - an SMBDAT drive change less than HOLD_MIN = 300 ns after the SCL fall of its low period;
    - the last SMBDAT drive change of a low period later than VALID_MAX = 4450 ns after its fall, unless the chip
      itself held SMBCLK low until the rise (it stretched that low period);
    - the last SMBDAT drive change less than tSU:DAT = 250 ns before the rise (the rise is the chip's release when
      it stretched);
    - an SMBCLK pull that starts while SMBCLK is high (or at its fall instant), or later than VALID_MAX after the
      fall; outside a message any chip drive is a bits finding (below);
    - the time the chip alone holds SMBCLK low (chip pulls, bench level released), summed per message, > tLOW:TEXT.
  bits (PROFILE §3): the messages on the bus are compared with exp_msgs (smbus_spec.expect): their number, and per
    segment the chip's SMBDAT pull at the rise of every clock against chip_bits; any chip drive (either line) while
    no message is open; r2 release rule: a chip SMBDAT pull that starts from the fall of a segment's last clock up to
    its Sr or STOP (L1552-1553 "The target-transmitter must release the data line to allow the controller to generate
    a STOP condition"; PROFILE r2 §3).
  harness (the peer master, Table 2; a red here is a bench fault): tLOW (fall to the bench level's release),
    tHIGH min/max, fall-to-fall period >= 10,000 ns within a segment (fSMB max 100 kHz), tHD:STA, tSU:STA,
    tSU:STO, tBUF, the peer's data set-up (250 ns) and hold (300 ns) on the bench level.
  info: nominal_bit_ns (most common rise-to-rise period between consecutive clocks of a segment; receipt rule (3)),
    bit_periods (count), starts_ns, srs_ns, stops_ns (receipt rule (5)), first_change_ns (the first change of either
    line after time 0), n_messages, extend_ns (per message: the time the chip alone held SMBCLK low)."""
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(HERE, ".."))
import smbus_spec as sp  # noqa: E402
import vcd1  # noqa: E402

T2 = sp.T2
NAMES = ("scl", "sda", "scl_chip", "sda_chip", "scl_ext", "sda_ext")


def _combine(srcs, fn):
    times = sorted({t for s in srcs for t, _ in s})
    out = []
    idx = [0] * len(srcs)
    cur = [s[0][1] for s in srcs]
    for t in times:
        for k, s in enumerate(srcs):
            while idx[k] < len(s) and s[idx[k]][0] <= t:
                cur[k] = s[idx[k]][1]
                idx[k] += 1
        v = fn(*cur)
        if not out or out[-1][1] != v:
            out.append((t, v))
    return out


def view(pw):
    ch = {}
    for name, j in (("scl", 2), ("sda", 3)):
        ext, oe, out = (pw.changes(f"uio_{x}_{j}") for x in ("in", "oe", "out"))
        ch[name + "_chip"] = _combine([oe, out], lambda e, o: 1 if (e and not o) else 0)
        ch[name + "_ext"] = ext
        ch[name] = _combine([ext, oe, out], lambda i, e, o: 0 if (e and not o) else i)
    return vcd1.Wave(ch, pw.end_time)


def _before(chs, t):
    """value just before t (the last change at a time < t)"""
    v = chs[0][1]
    for tc, vc in chs:
        if tc < t:
            v = vc
        else:
            break
    return v


def _intervals(chs, end):
    """[(t0, t1)] where the signal is 1"""
    out, s = [], None
    for t, v in chs:
        if v and s is None:
            s = t
        elif not v and s is not None:
            out.append((s, t))
            s = None
    if s is not None:
        out.append((s, end))
    return out


def _overlap(a, b):
    out = []
    for a0, a1 in a:
        for b0, b1 in b:
            lo, hi = max(a0, b0), min(a1, b1)
            if hi > lo:
                out.append((lo, hi))
    return sorted(out)


def check(bw, exp_msgs):
    ch = {n: bw.changes(n) for n in NAMES}
    end = bw.end_time
    times = sorted({t for n in NAMES for t, _ in ch[n] if t > 0})
    cur = {n: ch[n][0][1] for n in NAMES}
    pos = {n: 1 for n in NAMES}
    tim, bits, harness = [], [], []
    msgs = []
    msg = seg = None
    t_fall = None          # last SCL fall (start of the current low period)
    t_rise = None          # last SCL rise
    t_stop = None
    low_changes = []       # chip SDA changes in the current low period
    ext_changes = []       # bench SDA changes in the current low period
    first_change = None
    for t in times:
        prev = dict(cur)
        for n in NAMES:
            c = ch[n]
            while pos[n] < len(c) and c[pos[n]][0] <= t:
                cur[n] = c[pos[n]][1]
                pos[n] += 1
        if first_change is None and (cur["scl"] != prev["scl"] or cur["sda"] != prev["sda"]):
            first_change = t
        # --- SCL line first
        if cur["scl"] != prev["scl"]:
            if cur["scl"] == 0:                                   # fall
                if seg is not None and seg["clocks"] and seg["clocks"][-1]["t_fall"] is None:
                    seg["clocks"][-1]["t_fall"] = t
                t_fall, low_changes, ext_changes = t, [], []
            else:                                                 # rise
                if t_fall is not None and msg is not None:
                    stretched = _before(ch["scl_chip"], t) == 1
                    for tc in low_changes:
                        if tc - t_fall < sp.HOLD_MIN:
                            tim.append(f"hold: the chip changes SMBDAT {tc - t_fall} ns after the SCL fall at "
                                       f"{t_fall} ns (min {sp.HOLD_MIN} ns)")
                    if low_changes:
                        tc = low_changes[-1]
                        if not stretched and tc - t_fall > sp.VALID_MAX:
                            tim.append(f"valid: the chip's SMBDAT settles {tc - t_fall} ns after the SCL fall at "
                                       f"{t_fall} ns (max {sp.VALID_MAX} ns without stretching)")
                        if t - tc < T2["su_dat"]:
                            tim.append(f"setup: the chip's SMBDAT settles {t - tc} ns before the SCL rise at {t} ns"
                                       f"{' (its own release)' if stretched else ''} (min {T2['su_dat']} ns)")
                    if ext_changes:
                        if t - ext_changes[-1] < T2["su_dat"]:
                            harness.append(f"tSU:DAT (peer): {t - ext_changes[-1]} ns before the rise at {t} ns "
                                           f"(min {T2['su_dat']} ns)")
                        for te in ext_changes:
                            if te - t_fall < sp.HOLD_MIN:
                                harness.append(f"hold (peer): {te - t_fall} ns after the fall at {t_fall} ns "
                                               f"(min {sp.HOLD_MIN} ns)")
                if seg is not None:
                    seg["clocks"].append({"t_rise": t, "chip": cur["sda_chip"], "sda": cur["sda"], "t_fall": None})
                t_rise = t
        # --- chip SCL pull start
        if cur["scl_chip"] == 1 and prev["scl_chip"] == 0:
            if msg is None:
                pass                                              # reported below as a drive outside a message
            elif prev["scl"] == 1:
                tim.append(f"stretch: the chip pulls SMBCLK at {t} ns while SMBCLK is high")
            elif t_fall is not None and t - t_fall > sp.VALID_MAX:
                tim.append(f"stretch: the chip pulls SMBCLK {t - t_fall} ns after the SCL fall at {t_fall} ns "
                           f"(max {sp.VALID_MAX} ns)")
        # --- chip SDA drive changes
        if cur["sda_chip"] != prev["sda_chip"]:
            if cur["scl"] == 1:
                tim.append(f"the chip changes SMBDAT at {t} ns while SMBCLK is high")
            else:
                low_changes.append(t)
        if cur["sda_ext"] != prev["sda_ext"] and cur["scl"] == 0:
            ext_changes.append(t)
        # --- SDA line: START / repeated START / STOP
        if cur["sda"] != prev["sda"] and cur["scl"] == 1:
            if seg is not None and seg["clocks"] and seg["clocks"][-1]["t_fall"] is None:
                seg["setup_rise"] = seg["clocks"].pop()["t_rise"]   # the rise before Sr / STOP is not a clock
            if cur["sda"] == 0:
                if msg is None:
                    if t_stop is not None and t - t_stop < T2["buf"]:
                        harness.append(f"tBUF: {t - t_stop} ns at {t} ns (min {T2['buf']} ns)")
                    msg = {"t_start": t, "segs": [], "t_stop": None}
                    msgs.append(msg)
                elif t_rise is not None and t - t_rise < T2["su_sta"]:
                    harness.append(f"tSU:STA: {t - t_rise} ns at {t} ns (min {T2['su_sta']} ns)")
                seg = {"t_start": t, "clocks": [], "sr": msg["segs"] != []}
                msg["segs"].append(seg)
            else:
                if msg is not None:
                    if t_rise is not None and t - t_rise < T2["su_sto"]:
                        harness.append(f"tSU:STO: {t - t_rise} ns at {t} ns (min {T2['su_sto']} ns)")
                    msg["t_stop"] = t
                t_stop, msg, seg, t_fall = t, None, None, None
    # the peer's own SMBCLK times on the bench level (harness), per segment
    ext_scl = ch["scl_ext"]
    rises_bus = [t for t, v in ch["scl"] if v == 1 and t > 0]
    for m in msgs:
        t1 = m["t_stop"] if m["t_stop"] is not None else end
        for j, s in enumerate(m["segs"]):
            s1 = m["segs"][j + 1]["t_start"] if j + 1 < len(m["segs"]) else t1
            falls = [t for t, v in ext_scl if v == 0 and s["t_start"] < t < s1]
            rels = [t for t, v in ext_scl if v == 1 and s["t_start"] < t <= s1]
            if falls and falls[0] - s["t_start"] < T2["hd_sta"]:
                harness.append(f"tHD:STA: {falls[0] - s['t_start']} ns at {falls[0]} ns (min {T2['hd_sta']} ns)")
            for f in falls:
                r = next((x for x in rels if x > f), None)
                if r is not None and r - f < T2["low"]:
                    harness.append(f"tLOW (peer): {r - f} ns at {f} ns (min {T2['low']} ns)")
                br = [x for x in rises_bus if s["t_start"] < x < f]
                if br and f != falls[0]:
                    hi = f - br[-1]
                    if hi < T2["high"] or hi > T2["high_max"]:
                        harness.append(f"tHIGH (peer): {hi} ns at {f} ns ({T2['high']}..{T2['high_max']} ns)")
            for a, b in zip(falls, falls[1:]):
                if b - a < T2["period_min"]:
                    harness.append(f"fSMB (peer): fall-to-fall {b - a} ns at {b} ns (min {T2['period_min']} ns)")
    # chip drives while no message is open
    open_iv, s0 = [], 0
    for m in msgs:
        open_iv.append((s0, m["t_start"]))
        s0 = m["t_stop"] if m["t_stop"] is not None else end
    open_iv.append((s0, end))
    for n in ("sda_chip", "scl_chip"):
        for a, b in _overlap(_intervals(ch[n], end), open_iv):
            bits.append(f"the chip pulls {'SMBDAT' if n == 'sda_chip' else 'SMBCLK'} {a}..{b} ns while no message "
                        f"is open")
    # tLOW:TEXT per message: the chip holds SMBCLK low while the bench level is released
    ext_hi = _intervals(ext_scl, end)
    chip_lo = _intervals(ch["scl_chip"], end)
    for i, m in enumerate(msgs):
        t1 = m["t_stop"] if m["t_stop"] is not None else end
        tot = sum(min(b, t1) - max(a, m["t_start"]) for a, b in _overlap(chip_lo, ext_hi)
                  if a < t1 and b > m["t_start"])
        m["extend_ns"] = tot
        if tot > T2["text"]:
            tim.append(f"tLOW:TEXT: the chip extends SMBCLK {tot} ns in message {i} (max {T2['text']} ns)")
    # r2 release rule: no chip SMBDAT pull starts between a segment's last clock and its Sr / STOP
    pull_starts = [t for (t, v), (_, pv) in zip(ch["sda_chip"][1:], ch["sda_chip"]) if v == 1 and pv == 0]
    for i, m in enumerate(msgs):
        t1 = m["t_stop"] if m["t_stop"] is not None else end
        for j, s in enumerate(m["segs"]):
            if not s["clocks"] or s["clocks"][-1]["t_fall"] is None:
                continue
            f0 = s["clocks"][-1]["t_fall"]
            s1 = m["segs"][j + 1]["t_start"] if j + 1 < len(m["segs"]) else t1
            for t in pull_starts:
                if f0 <= t < s1:
                    bits.append(f"message {i} segment {j}: the chip starts pulling SMBDAT at {t} ns, {t - f0} ns after "
                                f"the fall of the last clock, before the {'Sr' if j + 1 < len(m['segs']) else 'STOP'}"
                                f" (release required)")
    # expected chip pulls per clock
    if len(msgs) != len(exp_msgs):
        bits.append(f"{len(msgs)} messages on the bus, {len(exp_msgs)} expected")
    for i, (m, e) in enumerate(zip(msgs, exp_msgs)):
        got = [[c["chip"] for c in s["clocks"]] for s in m["segs"]]
        want = e["chip_bits"]
        if len(got) != len(want):
            bits.append(f"message {i} at {m['t_start']} ns: {len(got)} segments, {len(want)} expected")
        for j, (g, w) in enumerate(zip(got, want)):
            if g != w:
                k = next((x for x in range(min(len(g), len(w))) if g[x] != w[x]), min(len(g), len(w)))
                where = f"byte {k // 9} {'ACK clock' if k % 9 == 8 else f'bit {7 - k % 9}'}"
                bits.append(f"message {i} segment {j}: chip SMBDAT pulls {''.join(map(str, g))}, expected "
                            f"{''.join(map(str, w))}; first difference at clock {k} ({where})")
    periods = [b["t_rise"] - a["t_rise"] for m in msgs for s in m["segs"] for a, b in zip(s["clocks"], s["clocks"][1:])]
    cnt = Counter(periods)
    info = {"nominal_bit_ns": cnt.most_common(1)[0][0] if cnt else None, "bit_periods": len(periods),
            "starts_ns": [m["t_start"] for m in msgs],
            "srs_ns": [s["t_start"] for m in msgs for s in m["segs"] if s["sr"]],
            "stops_ns": [m["t_stop"] for m in msgs], "first_change_ns": first_change, "n_messages": len(msgs),
            "extend_ns": [m.get("extend_ns", 0) for m in msgs]}
    return {"tim": tim, "bits": bits, "harness": harness, "info": info}

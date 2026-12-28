#!/usr/bin/env python3
"""W11-JUDGE-C2 PS/2 device: the bus part of the judge (role 壬; PROFILE.md §2.4, §2.9). Spec-derived.

spec_ref: IBM PS/2 Hardware Interface Technical Reference (May 1988) Type 1 pp. 12-14 Fig. 7-9 (T1-T5, T7, T8,
steps of the device-to-host and host-to-device sequences), Keyboards pp. 38-40 (10 ms RTS check, 20 ms response,
framing error); readings of PROFILE §9 Q-C2-2..6 (r1).

view(pw) -> vcd1.Wave: clk, data = the wired lines (0 if the chip pulls, else the bench level uio_in_j);
  clk_chip, data_chip = the chip's pulls (uio_oe_j and not uio_out_j); clk_ext, data_ext = the bench levels
  (0 = the host pulls).
decode(bw) -> {"segments", "frames", "host_pulls"}: the run is cut at the host's CLK pulls; in a segment that starts
  with the host's DATA low (request-to-send) the chip's clocks belong to a host frame, otherwise to device frames
  (11 clocks each; fewer when the segment ends with a host pull = aborted, or with the run = truncated).
  Device bits = the wired DATA just before each CLK fall; host bits = the bench DATA level 1 us after each CLK rise
  (IBM L82-L83: stable within 1 us after the rising edge); bit 1 = D0 ... bit 10 = stop; a host frame's line-control
  clock is the clock after the first clock that took DATA high from the 10th on.
check(bw, pw, row) -> {"seq", "tim", "drv", "harness", "info"} (lists of findings; info dict)."""
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(HERE, ".."))
import c2util as cu  # noqa: E402
import ps2_spec as sp  # noqa: E402
import vcd1  # noqa: E402

US = sp.US
CLK_J, DATA_J = 0, 1


def view(pw):
    ch = {}
    for name, j in (("clk", CLK_J), ("data", DATA_J)):
        ext, oe, out = (pw.changes(f"uio_{x}_{j}") for x in ("in", "oe", "out"))
        ch[name + "_chip"] = cu.combine([oe, out], lambda e, o: 1 if (e and not o) else 0)
        ch[name + "_ext"] = ext
        ch[name] = cu.combine([ext, oe, out], lambda i, e, o: 0 if (e and not o) else i)
    return vcd1.Wave(ch, pw.end_time)


def _frame_from_pulses(dirn, pulses, bw, seg, start_t):
    data, de = bw.changes("data"), bw.changes("data_ext")
    f = {"dir": dirn, "pulses": pulses, "seg": seg, "start_t": start_t, "n": len(pulses)}
    if dirn == "D":
        bits = [cu.before(data, fa) for fa, _ in pulses]
        f["bits"] = bits
        f["complete"] = len(pulses) >= 11
    else:
        bits = [cu.at(de, r + US) for _, r in pulses]
        f["bits"] = bits
        # line-control clock: the clock after the first clock k >= 10 (1-based) that took DATA high
        lc = None
        for k in range(10, len(bits) + 1):
            if bits[k - 1] == 1:
                lc = k + 1
                break
        f["lc_clock"] = lc
        f["complete"] = lc is not None and len(pulses) >= lc
    b = bits + [None] * 11
    if dirn == "D":
        byte_bits, par, stop = b[1:9], b[9], b[10]
    else:
        byte_bits, par, stop = b[0:8], b[8], b[9]
    f["byte"] = sum((x or 0) << i for i, x in enumerate(byte_bits)) if None not in byte_bits else None
    f["par"], f["stop"] = par, stop
    f["par_ok"] = f["byte"] is not None and par is not None and par == sp.parity(f["byte"])
    return f


def decode(bw):
    end = bw.end_time
    cc, de, dc = bw.changes("clk_chip"), bw.changes("data_ext"), bw.changes("data_chip")
    host_pulls = cu.intervals(bw.changes("clk_ext"), end, 0)
    starts = [0] + [t1 for _, t1 in host_pulls]
    ends = [t0 for t0, _ in host_pulls] + [end]
    chip_clk = cu.intervals(cc, end, 1)
    chip_data = cu.intervals(dc, end, 1)
    segments, frames = [], []
    for a, b in zip(starts, ends):
        if b <= a:
            continue
        pulses = [(f, r) for f, r in chip_clk if a <= f < b]
        rts = a > 0 and cu.at(de, a) == 0
        seg = {"a": a, "b": b, "rts": rts, "pulses": pulses, "frames": [], "closed": b < end}
        segments.append(seg)
        if rts:
            fr = _frame_from_pulses("H", pulses, bw, (a, b), a)
            fr["extra"] = max(0, len(pulses) - (fr["lc_clock"] or len(pulses)))
            seg["frames"].append(len(frames))
            frames.append(fr)
            continue
        # device frames: groups of 11 clocks, each opened by the chip's start-bit DATA pull
        k = 0
        while k < len(pulses):
            grp = pulses[k:k + 11]
            f1 = grp[0][0]
            sb = [p0 for p0, _ in chip_data if a <= p0 <= f1]
            start_t = sb[-1] if sb else None
            fr = _frame_from_pulses("D", grp, bw, (a, b), start_t)
            fr["aborted"] = len(grp) < 11 and seg["closed"]
            fr["truncated"] = len(grp) < 11 and not seg["closed"]
            seg["frames"].append(len(frames))
            frames.append(fr)
            k += 11
    return {"segments": segments, "frames": frames, "host_pulls": host_pulls}


def kind_of(f):
    if f["dir"] == "D":
        if f.get("aborted"):
            return "abort"
        if f.get("truncated"):
            return "truncated"
        return "ok"
    if f["stop"] == 0 or f.get("lc_clock") not in (None, 11):
        return "frm"
    return "ok" if f["par_ok"] else "par"


def ftext(f):
    k = kind_of(f)
    if k == "abort":
        return f"D:abort{f['n']}"            # the byte of an interrupted frame is checked by its first bits
    b = "??" if f["byte"] is None else f"{f['byte']:02X}"
    s = f"{f['dir']}:{b}"
    if k == "frm":
        s += f":frm{(f.get('lc_clock') or 12) - 11}"
    elif k != "ok":
        s += f":{k}"
    return s


def _etext(e):
    if e["kind"] == "abort":
        return f"D:abort{e['abort_k']}"
    s = f"{e['dir']}:{e['byte']:02X}"
    if e["kind"] == "frm":
        s += f":frm{e['frm']}"
    elif e["kind"] == "par":
        s += ":par"
    return s


def seq_findings(dec, exp):
    f = []
    got = [ftext(x) for x in dec["frames"]]
    want = [_etext(e) for e in exp["frames"]]
    if got != want:
        k = next((i for i in range(min(len(got), len(want))) if got[i] != want[i]), min(len(got), len(want)))
        at = f" (frame at {dec['frames'][k]['pulses'][0][0] if dec['frames'][k]['pulses'] else dec['frames'][k]['seg'][0]} ns)" \
            if k < len(dec["frames"]) else ""
        f.append(f"frames differ at {k}{at}: got {' '.join(got[k:k + 4]) or '(end)'}, expected "
                 f"{' '.join(want[k:k + 4]) or '(end)'} ({len(got)} frames, {len(want)} expected)")
    for i, x in enumerate(dec["frames"]):
        t0 = x["pulses"][0][0] if x["pulses"] else x["seg"][0]
        if x["dir"] == "D" and not x.get("aborted") and not x.get("truncated"):
            if x["bits"][0] != 0:
                f.append(f"device frame {i} at {t0} ns: start bit {x['bits'][0]}")
            if not x["par_ok"]:
                f.append(f"device frame {i} at {t0} ns: parity bit {x['par']} wrong for 0x{x['byte']:02X}")
            if x["stop"] != 1:
                f.append(f"device frame {i} at {t0} ns: stop bit 0")
        if x["dir"] == "D" and x.get("aborted") and i < len(exp["frames"]) and exp["frames"][i]["kind"] == "abort":
            e = exp["frames"][i]
            want_bits = sp.frame_bits(e["byte"])[:len(x["bits"])]
            if x["bits"] != want_bits:
                f.append(f"aborted device frame {i} at {t0} ns: bits {x['bits']} are not the first bits of "
                         f"0x{e['byte']:02X} {want_bits}")
            if x["n"] != e["abort_k"]:
                f.append(f"aborted device frame {i}: {x['n']} clocks before the host's pull, {e['abort_k']} planned")
        if x["dir"] == "H":
            if x.get("lc_clock") is None:
                f.append(f"host frame {i} at {t0} ns: the device stopped clocking before DATA went high "
                         f"({x['n']} clocks)")
            elif x["n"] < x["lc_clock"]:
                f.append(f"host frame {i} at {t0} ns: no line-control clock ({x['n']} clocks, "
                         f"{x['lc_clock']} expected)")
            if x.get("extra"):
                f.append(f"host frame {i} at {t0} ns: {x['extra']} clock(s) after the line-control clock")
    return f


def _phase_findings(fr, i, half_ns, out):
    p = fr["pulses"]
    lo_hi = []
    for k, (fa, r) in enumerate(p):
        lo_hi.append(("low", k + 1, r - fa, fa))
        if k + 1 < len(p):
            lo_hi.append(("high", k + 1, p[k + 1][0] - r, r))
    for kind, k, d, t in lo_hi:
        if not sp.PHASE[0] <= d <= sp.PHASE[1]:
            out.append(f"{'device' if fr['dir'] == 'D' else 'host'} frame {i}: clock {k} {kind} phase {d} ns at "
                       f"{t} ns outside {sp.PHASE[0]}-{sp.PHASE[1]} ns (T3/T4, T7/T8)")
        elif abs(d - half_ns) > sp.TARGET_TOL:
            out.append(f"frame {i}: clock {k} {kind} phase {d} ns at {t} ns: row target {half_ns} +- "
                       f"{sp.TARGET_TOL} ns (project rule)")


def check(bw, pw, row):
    exp = sp.expect(row)
    dec = decode(bw)
    end = bw.end_time
    half = row["half_us"] * US
    seq = seq_findings(dec, exp)
    tim, drv, har = [], [], []
    dc = bw.changes("data_chip")
    chip_data = cu.intervals(dc, end, 1)
    chip_clk = cu.intervals(bw.changes("clk_chip"), end, 1)
    clk_w, data_w = bw.changes("clk"), bw.changes("data")
    de = bw.changes("data_ext")
    frames = dec["frames"]
    allowed_data = []          # chip DATA pull intervals that belong to a frame
    last_rise = None
    for i, fr in enumerate(frames):
        p = fr["pulses"]
        if not p:
            continue
        _phase_findings(fr, i, half, tim)
        if fr["dir"] == "D":
            st = fr["start_t"]
            f1 = p[0][0]
            if st is None:
                tim.append(f"device frame {i}: clocks without a start-bit DATA pull before the 1st fall {f1} ns")
            else:
                if not sp.T1[0] <= f1 - st <= sp.T1[1]:
                    tim.append(f"device frame {i}: start bit {f1 - st} ns before the 1st CLK fall (T1 "
                               f"{sp.T1[0]}-{sp.T1[1]} ns)")
                if cu.at(clk_w, st) == 0 or cu.at(de, st) == 0:
                    drv.append(f"device frame {i}: start bit at {st} ns while CLK or DATA is low (D1)")
                if last_rise is not None and st - last_rise < sp.T5:
                    tim.append(f"device frame {i}: start bit {st - last_rise} ns after the previous frame's last "
                               f"CLK rise (>= {sp.T5} ns, T5)")
                fend = p[-1][1] if fr["complete"] else fr["seg"][1]
                ivs = [(a, b) for a, b in chip_data if st <= a < fend]
                allowed_data += ivs
                edges = sorted({x for a, b in ivs for x in (a, b)} - {st})
                highs = [(p[k][1], p[k + 1][0]) for k in range(len(p) - 1)]
                for t in edges:
                    if fr.get("aborted") and t > fr["seg"][1]:
                        continue
                    if not any(r + sp.T2_MIN <= t <= fa - sp.T2_MIN for r, fa in highs):
                        tim.append(f"device frame {i}: DATA change at {t} ns not inside a CLK high phase with "
                                   f">= {sp.T2_MIN} ns to both edges (T2)")
            if fr["complete"]:
                last_rise = p[10][1]
        else:
            a = fr["seg"][0]
            if p[0][0] - a > sp.RTS_MAX:
                tim.append(f"host frame {i}: first device clock {p[0][0] - a} ns after the request-to-send "
                           f"(<= {sp.RTS_MAX} ns)")
            lc = fr.get("lc_clock")
            if lc is not None and len(p) >= lc:
                fl, rl = p[lc - 1]
                rprev = p[lc - 2][1]
                cov = [(x, y) for x, y in chip_data if x <= fl and y >= rl]
                if not cov:
                    seq.append(f"host frame {i}: DATA not pulled by the chip through line-control clock {lc} "
                               f"({fl}-{rl} ns)")
                else:
                    x, y = cov[0]
                    allowed_data.append((x, y))
                    if not (rprev + sp.T2_MIN <= x <= fl - sp.T2_MIN):
                        tim.append(f"host frame {i}: line-control pull starts at {x} ns, outside [{rprev}+5 us, "
                                   f"{fl}-5 us] (Q-C2-3)")
                    if not (rl + sp.T2_MIN <= y <= rl + sp.LC_REL_MAX):
                        tim.append(f"host frame {i}: line-control release at {y} ns, {y - rl} ns after the clock "
                                   f"rise (5-50 us, Q-C2-3)")
                last_rise = p[lc - 1][1]
            # harness: the host's own levels
            hp = [h for h in dec["host_pulls"] if h[1] == a]
            if hp and hp[0][1] - hp[0][0] < 100 * US:
                har.append(f"host frame {i}: the host held CLK low {hp[0][1] - hp[0][0]} ns before the "
                           f"request-to-send (>= 100 us)")
            fend = p[(lc or len(p)) - 1][1] if p else a
            for t in cu.edges(de, 0) + cu.edges(de, 1):
                if a < t <= fend and cu.at(clk_w, t) != 0:
                    har.append(f"host frame {i}: the host changed DATA at {t} ns while CLK was high")
    # Resend timing (H7)
    ef = exp["frames"]
    for i, fr in enumerate(frames):
        if fr["dir"] != "H" or kind_of(fr) == "ok" or fr.get("lc_clock") is None or len(fr["pulses"]) < fr["lc_clock"]:
            continue
        rl = fr["pulses"][fr["lc_clock"] - 1][1]
        nxt = next((x for x in frames[i + 1:] if x["dir"] == "D" and x.get("start_t") is not None), None)
        if nxt is None:
            continue
        held = sum(max(0, min(t1, nxt["start_t"]) - max(t0, rl)) for t0, t1 in dec["host_pulls"])
        if nxt["start_t"] - rl - held > sp.RESEND_MAX:
            tim.append(f"host frame {i}: the next device frame starts {nxt['start_t'] - rl - held} ns after the "
                       f"line-control clock, host hold excluded (Resend <= {sp.RESEND_MAX} ns, H7)")
    # host CLK pulls: a pull that interrupts a device frame gets the 100-us window (D6), every other none
    seg_by_end = {s["b"]: s for s in dec["segments"]}
    for t0, t1 in dec["host_pulls"]:
        s = seg_by_end.get(t0)
        abort = False
        if s is not None and not s["rts"]:
            if s["frames"]:
                lf = frames[s["frames"][-1]]
                abort = lf["dir"] == "D" and bool(lf.get("aborted"))
            else:
                abort = any(a <= t0 < b for a, b in chip_data if a >= s["a"])   # start bit pulled, no clock yet
        lo = t0 + (sp.ABORT if abort else 0)
        for a, b in chip_clk + chip_data:
            if b > lo and a < t1:
                drv.append(f"chip pull {a}-{b} ns while the host holds CLK low {t0}-{t1} ns"
                           + (f" (after a contention only up to {lo} ns, D6)" if abort else ""))
                break
        if abort:          # pulls ending inside the D6 window are part of the interrupted frame (later ones: above)
            allowed_data += [(a, b) for a, b in chip_data if a < lo and b > t0]
    # chip DATA pulls outside frames
    for a, b in chip_data:
        if (a, b) not in allowed_data:
            drv.append(f"chip DATA pull {a}-{b} ns outside a device frame or a line-control bit")
            break
    # clocks in segments with neither a start bit nor a request-to-send
    for s in dec["segments"]:
        for k in s["frames"]:
            if frames[k]["dir"] == "D" and frames[k]["start_t"] is None:
                drv.append(f"chip clock(s) from {frames[k]['pulses'][0][0]} ns without a frame")
    drv += cu.quiet_findings(pw, range(2, 8))
    per = [p[k + 1][0] - p[k][0] for fr in frames for p in [fr["pulses"]] for k in range(len(p) - 1)]
    nominal = Counter(round(x / 1000) * 1000 for x in per).most_common(1)[0][0] if per else None
    firsts = [t for n in ("clk", "data") for t, _ in bw.changes(n)[1:2]]
    info = {"nominal_bit_ns": nominal, "frames": [ftext(x) for x in frames],
            "starts_ns": [x["start_t"] if x["dir"] == "D" else x["seg"][0] for x in frames],
            "first_change_ns": min(firsts) if firsts else None, "n_segments": len(dec["segments"])}
    return {"seq": seq, "tim": tim, "drv": drv, "harness": har, "info": info, "decode": dec}


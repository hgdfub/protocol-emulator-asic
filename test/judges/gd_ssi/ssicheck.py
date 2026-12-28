"""SSI checks of the G-D judge (column `ssi`; docs/plans/w11/judge-ssi/PROFILE.md §1, §6). Standard library only.

check(clk, data, end, positions, s_ns) -> {"findings": [...], "frames": [...], "T": nominal clock period}
  clk, data: change lists [(t_ns, 0|1)] of CLOCK and DATA, first entry at 0, no repeated values; end: the run end;
  positions: the host-supplied positions p_j in frame order; s_ns: the bench start mark S.
The frames are found from CLOCK alone: a fall after CLOCK was high for at least GAP_NS (or the first fall) starts a
frame; the frame holds every edge up to the next such fall. T = the median fall-to-fall interval inside frames
(receipt rule (3): the decoded nominal clock). Per frame j with falls F1..F25 and rises R1..R25 (P6):
  P7   DATA is 1 at F1;
  P8   every DATA change in [F1, R25 + T/2) lies in a bit window W_k = [R_k, min(R_k + T/2, F_{k+1})) (k = 1..24) or
       in the drop window D = (F25, R25 + T/2), at most one change per window (so none in [F1, R1) and none at a
       sample edge);
  P3/P9 DATA at F_{k+1}, k = 1..24, MSB first, equals p_j;
  P10  the change in D, if any, is to 0, and DATA is 0 entering [R25 + T/2, ...);
  P11/P12 from R25 + T/2 to the next frame's F1 (or the run end) exactly one change, 0 -> 1, at F25 + tm with
       TM_MIN_NS <= tm <= TM_MAX_NS;
  P15  before the first frame (from edge 0): at most one DATA change, and that one 0 -> 1 (PROFILE r2: the start
       mark S = gcrtl s_r lies after the chip's START, so the rise may come before S; s_ns is not used);
  the number of frames equals the number of positions; a frame without 25 falls and 25 rises is a finding (its
  bits are not read)."""
import bisect

import ssiprofile as P


def value_at(ch, t):
    """the value at t, changes at t included"""
    i = bisect.bisect_right([c[0] for c in ch], t) - 1
    if i < 0:
        raise ValueError(f"no value at {t} ns")
    return ch[i][1]


def value_before(ch, t):
    i = bisect.bisect_left([c[0] for c in ch], t) - 1
    if i < 0:
        raise ValueError(f"no value before {t} ns")
    return ch[i][1]


def split_frames(clk):
    """([{"F": [...], "R": [...]}], [findings])"""
    frames, f = [], []
    if clk[0][1] != 1:
        f.append("CLOCK is low at time 0 (idle level high, P5)")
    last_rise = None
    cur = None
    for t, v in clk[1:]:
        if v == 0:
            if cur is None or (last_rise is not None and t - last_rise >= P.GAP_NS):
                cur = {"F": [], "R": []}
                frames.append(cur)
            cur["F"].append(t)
        else:
            if cur is None:
                f.append(f"CLOCK rises at {t} ns before any fall")
                continue
            cur["R"].append(t)
            last_rise = t
    return frames, f


def nominal_period(frames):
    iv = sorted(b - a for fr in frames for a, b in zip(fr["F"], fr["F"][1:]))
    return iv[len(iv) // 2] if iv else None


def check(clk, data, end, positions, s_ns):
    frames, findings = split_frames(clk)
    data = [c for c in data if c[0] < end]
    out = []
    if len(frames) != len(positions):
        findings.append(f"{len(frames)} clock sequences, {len(positions)} positions (one frame per position)")
    # P15: before the first frame
    first_f1 = frames[0]["F"][0] if frames and frames[0]["F"] else end
    pre = [c for c in data[1:] if c[0] < first_f1]
    if len(pre) > 1 or (pre and pre[0][1] != 1):
        findings.append(f"DATA changes {[(t, v) for t, v in pre]} before the first F1; at most one rise 0 -> 1 "
                        "allowed (P15)")
    for j, fr in enumerate(frames):
        F, R = fr["F"], fr["R"]
        rec = {"F1": F[0] if F else None, "falls": len(F), "rises": len(R), "value": None, "tm": None}
        out.append(rec)
        tag = f"frame {j + 1} (F1 {rec['F1']} ns)"
        if len(F) != P.EDGES or len(R) != P.EDGES:
            findings.append(f"{tag}: {len(F)} falling and {len(R)} rising CLOCK edges, expected {P.EDGES} each (P6)")
            continue
        nxt = frames[j + 1]["F"][0] if j + 1 < len(frames) and frames[j + 1]["F"] else end
        if value_at(data, F[0]) != 1:
            findings.append(f"{tag}: DATA is 0 at the first falling edge (idle level 1 expected, P7)")
        wins = [(R[k], min(R[k] + P.HALF_NS, F[k + 1]), f"bit {k + 1}") for k in range(P.N_BITS)]
        d_lo, d_hi = F[-1], R[-1] + P.HALF_NS
        count = {}
        for t, v in data:
            if not F[0] <= t < d_hi:
                continue
            hit = next((w for w in wins if w[0] <= t < w[1]), None)
            if hit is None and d_lo < t < d_hi:
                hit = (d_lo, d_hi, "after the LSB")
                if v != 0:
                    findings.append(f"{tag}: DATA rises at {t} ns after the LSB (must go low, P10)")
            if hit is None:
                findings.append(f"{tag}: DATA changes to {v} at {t} ns, outside every bit window [R_k, R_k + T/2) "
                                "and the drop window (P7, P8)")
                continue
            count[hit[2]] = count.get(hit[2], 0) + 1
            if count[hit[2]] == 2:
                findings.append(f"{tag}: DATA changes more than once in the window of {hit[2]} (P8)")
        val = 0
        for k in range(1, P.N_BITS + 1):
            val = (val << 1) | value_at(data, F[k])
        rec["value"] = val
        if j < len(positions) and val != positions[j]:
            diff = val ^ positions[j]
            first_bad = P.N_BITS - diff.bit_length() + 1
            findings.append(f"{tag}: DATA at the falling edges F2..F25 reads 0x{val:06X}, expected 0x{positions[j]:06X}"
                            f" (first wrong bit {first_bad}, MSB = bit 1; P3, P9)")
        # tail: DATA low after the LSB, then one rise at F25 + tm, then idle until the next F1 or the run end
        if d_hi >= nxt:
            findings.append(f"{tag}: the next clock sequence starts at {nxt} ns, inside the frame")
            continue
        if value_before(data, d_hi) != 0:
            findings.append(f"{tag}: DATA is not low after the LSB (P10, P11)")
        tail = [c for c in data if d_hi <= c[0] < nxt]
        if not tail:
            findings.append(f"{tag}: DATA does not return high before {nxt} ns (tm, P11)")
            continue
        t_up, v_up = tail[0]
        if v_up == 1:
            tm = t_up - F[-1]
            rec["tm"] = tm
            if not P.TM_MIN_NS <= tm <= P.TM_MAX_NS:
                findings.append(f"{tag}: tm = {tm} ns (DATA rises at {t_up} ns), outside "
                                f"[{P.TM_MIN_NS}, {P.TM_MAX_NS}] ns (P11)")
        else:
            findings.append(f"{tag}: DATA falls at {t_up} ns after the drop window (P10)")
        if len(tail) > 1:
            findings.append(f"{tag}: DATA changes at {[t for t, _ in tail[1:]]} ns while idle (one rise allowed, "
                            "P12)")
    return {"findings": findings, "frames": out, "T": nominal_period(frames)}

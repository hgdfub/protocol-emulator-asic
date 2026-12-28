"""Independent Manchester decoder of the house protocol (W11-J, role 辰; spec-derived, test/ledger.yaml).

Written from the public definition of Manchester code in the IEEE 802.3 convention (first-hand source read:
Microchip AN2371 §2.2, docs/plans/w11/judge-manchester/raw/convention-source.txt: "a bit value of "1" is a
transition from "0" to "1" and a bit value of "0" is a transition from "1" to "0"") and the frame of
docs/plans/w11/manchester/PROTOCOL.md r1 §2 (preamble 1 0 1 0 1 0 1 1, data LSB first, even parity, idle low). It
shares no code with the peer model (mcode.py) or the chip.

How it reads a line (a list of changes [(t_ns, level)], the first at time 0 = the initial level):
- groups(): the changes after time 0 are cut into groups wherever two changes are more than GROUP_GAP_NS apart (a
  frame never has more than T without an edge; frames are 4T or more apart in every row of PROFILE §5).
- decode(group, t_bit): the first change of a frame from idle low must be the rising mid-bit edge of bit 1 (every
  frame starts with the preamble's 1). Then edge by edge, timed from the last mid-bit edge m (the clock is
  re-anchored on every mid-bit edge, as a receiver does): an edge at m + t_bit/2 +- WIN is a boundary edge (between
  two equal bits; at most one per bit), at m + t_bit +- WIN the next bit's mid-bit edge (rising = 1, falling = 0),
  anything else a code violation (decoding stops there). The frame's bits are the mid-bit edges' values; it ends
  with the group: after the last mid-bit edge only the return to idle at m + t_bit/2 (after a 1) may follow, and the
  line must be low at the end. Start = first edge - t_bit/2, end = last mid-bit edge + t_bit/2.
  WIN = t_bit/8: an edge between an eighth and three eighths of a bit away from every expected time is not a
  Manchester edge. Timing against the protocol's tolerance is the judge's rtime check (mcheck.py), not this.
- classify(): valid (17 bits, no violation, preamble right, even parity), parity (the same with odd parity),
  preamble (17 bits, wrong preamble), cut (fewer than 17 bits, no violation, the line back to idle), violation.
- est_bit(group): the bit time of a received frame from its leading run of equally spaced edges (the preamble's
  alternating bits give one edge per bit at the mid-bit points).
"""
from fractions import Fraction

T_NS = 10000
NBITS = 17
PREAMBLE = [1, 0, 1, 0, 1, 0, 1, 1]
GROUP_GAP_NS = 3 * T_NS
WIN_FRAC = Fraction(1, 8)


def groups(changes, gap_ns=GROUP_GAP_NS):
    """changes [(t, v)] (first = the initial value at 0) -> [[(t, v), ...]] of the changes after 0"""
    ev = [(t, v) for t, v in changes[1:]]
    out = []
    for t, v in ev:
        if out and t - out[-1][-1][0] <= gap_ns:
            out[-1].append((t, v))
        else:
            out.append([(t, v)])
    return out


def est_bit(group):
    """bit time from the leading run of gaps equal to the first gap within 25 %"""
    ts = [t for t, _ in group]
    if len(ts) < 2:
        return Fraction(T_NS)
    g0 = ts[1] - ts[0]
    run = [g0]
    for a, b in zip(ts[1:], ts[2:]):
        g = b - a
        if abs(g - g0) * 4 > g0:
            break
        run.append(g)
        if len(run) == 5:
            break
    return Fraction(sum(run), len(run))


def decode(group, t_bit, level_before=0):
    """one group of changes -> {"start", "end", "bits", "n", "mids", "roles", "viol", "final"}; roles = [(t, v,
    role, k)] with role "mid" (bit k, 0-based), "bnd" (boundary after bit k) or "end" (return to idle after bit k)"""
    t_bit = Fraction(t_bit)
    win = t_bit * WIN_FRAC
    viol, bits, mids, roles = [], [], [], []
    if not group:
        return {"start": None, "end": None, "bits": [], "n": 0, "mids": [], "roles": [], "viol": ["empty group"],
                "final": level_before}
    final = group[-1][1]
    t0, v0 = group[0]
    if level_before != 0:
        viol.append(f"line not idle low before the frame (level {level_before})")
    if v0 != 1:
        viol.append(f"first edge at {t0} ns falls: not the rising mid-bit edge of a leading 1")
        return {"start": None, "end": None, "bits": [], "n": 0, "mids": [], "roles": [], "viol": viol, "final": final}
    bits.append(1)
    mids.append(t0)
    roles.append((t0, 1, "mid", 0))
    m, bnd = t0, False
    for t, v in group[1:]:
        dt = t - m
        k = len(bits) - 1
        if abs(dt - t_bit / 2) <= win and not bnd:
            bnd = True
            roles.append((t, v, "bnd", k))
        elif abs(dt - t_bit) <= win:
            bits.append(v)
            mids.append(t)
            roles.append((t, v, "mid", k + 1))
            m, bnd = t, False
        else:
            if dt > t_bit + win:
                viol.append(f"bit {k + 2}: no mid-bit edge (next edge {t} ns is {float(dt / t_bit):.3f} bit after "
                            f"the mid-bit edge of bit {k + 1})")
            elif abs(dt - t_bit / 2) <= win:
                viol.append(f"second edge at {t} ns between bit {k + 1} and bit {k + 2}")
            else:
                viol.append(f"edge at {t} ns off the half-bit grid ({float(dt / t_bit):.3f} bit after the mid-bit edge "
                            f"of bit {k + 1})")
            break
    n = len(bits)
    if not viol:
        last = roles[-1]
        if last[2] == "bnd":
            if bits[-1] != 1 or last[1] != 0:
                viol.append(f"boundary edge at {last[0]} ns after the last bit {n} is not a return to idle low")
            else:
                roles[-1] = (last[0], last[1], "end", last[3])
        if final != 0:
            viol.append(f"line high after the frame (last change at {group[-1][0]} ns)")
        if n > NBITS:
            viol.append(f"frame of {n} bits, longer than {NBITS}")
    start = t0 - t_bit / 2
    end = mids[-1] + t_bit / 2
    return {"start": start, "end": end, "bits": bits, "n": n, "mids": mids, "roles": roles, "viol": viol,
            "final": final}


def data_of(bits):
    return sum(b << k for k, b in enumerate(bits[8:16]))


def classify(dec):
    """-> (kind, detail): ("valid", data), ("parity", data), ("preamble", None), ("cut", n), ("violation", text)"""
    if dec["viol"]:
        return "violation", dec["viol"][0]
    if dec["n"] < NBITS:
        return "cut", dec["n"]
    b = dec["bits"]
    if b[:8] != PREAMBLE:
        return "preamble", None
    if sum(b[8:17]) % 2:
        return "parity", data_of(b)
    return "valid", data_of(b)

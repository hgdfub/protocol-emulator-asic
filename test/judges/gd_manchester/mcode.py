"""House Manchester protocol: the peer's frames, the row table and the peer timing (W11-J, role 辰).

Pure Python, no simulator. Written from docs/plans/w11/manchester/PROTOCOL.md r1 (binding) and the judge profile
docs/plans/w11/judge-manchester/PROFILE.md r1 (d1183f29e); the project's own protocol on a standard line code, not
DALI. Used by the bench (the peer model's sender, docs/plans/w11/judge-manchester/bench/mtests.py), by the judge
(the row table and its expected outcomes, mcheck.py) and by the synthetic calibration waves (synth.py).

- Line code (PROTOCOL §1, IEEE 802.3 convention; PROFILE §1): a 1 is low in the first half and high in the second,
  a 0 high then low. Idle low.
- Frame (PROTOCOL §2): preamble 1 0 1 0 1 0 1 1, the data byte LSB first, the even parity bit (= XOR of the data
  bits); after the last bit the line returns to idle low at the end of that bit (no edge if already low).
- Timing: T = 10,000 ns; F_end = parity mid-bit edge + T/2 (nominal T, PROTOCOL §3); peer spacing PROFILE P5; rate
  rows PROFILE P6 (edges rounded to whole ns toward the inside of the +-2 % range); cut frames PROFILE P7.
Times are whole ns after edge 0 of the run (test/host/adapter.py).
"""
import math
from fractions import Fraction

T_NS = 10000
HALF_NS = 5000
TOL_NS = 200
CLK_NS = 25
NBITS = 17
PREAMBLE = (1, 0, 1, 0, 1, 0, 1, 1)
LEAD_T = 10                       # P5: the first frame starts 10T after the START action cycle
SLOT_T = 21                       # P5: after a complete frame the next starts at F_end + 21T + TOL
CUT_GAP_T = 4                     # P5: after a cut frame the next starts 4T after its end
MIN_GAP_T = 2                     # PROTOCOL §4: the peer starts no earlier than 2T after the reply's last bit
REPLY_SPAN = Fraction(33, 2)      # first reply edge (mid of bit 1) to the reply's end: 16.5T
REPLY_WAIT_T = Fraction(9, 2)     # P5: no reply edge by F_end + 4.5T -> the slot time
REPLY_EARLY_T = 2                 # a reply edge counts from F_end - 2T (an early reply still sets e1)
TAIL_T = 40                       # P4: the run ends >= 30T after the last frame's reply; 40T after the latest one
RATES = (-2, 0, 2)                # percent


def parity(data):
    return bin(data & 0xFF).count("1") & 1


def frame_bits(data, flip_parity=False):
    """the 17 bits of a frame in sending order (PROTOCOL §2)"""
    if not 0 <= data <= 0xFF:
        raise ValueError(f"data {data!r} is not a byte")
    return list(PREAMBLE) + [(data >> k) & 1 for k in range(8)] + [parity(data) ^ int(bool(flip_parity))]


def reply_bits(data):
    """the reply to a valid frame with data byte `data`: the frame of the bitwise inverse (PROTOCOL §4)"""
    return frame_bits(~data & 0xFF)


def halves(bits):
    """two levels per bit, IEEE 802.3 convention: 1 -> (0, 1), 0 -> (1, 0)"""
    out = []
    for b in bits:
        if b not in (0, 1):
            raise ValueError(f"bit {b!r}")
        out += [0, 1] if b else [1, 0]
    return out


def bit_ns(rate_pct=0):
    """the peer's bit time for a bit rate of 100 kbit/s x (1 + rate_pct/100), exact (PROFILE P6)"""
    if rate_pct not in RATES:
        raise ValueError(f"rate {rate_pct!r} % is not one of {RATES}")
    return Fraction(10 ** 6, 100 + rate_pct)


def half_times(n_halves, start, rate_pct=0):
    """the n_halves + 1 half-bit boundary times of a frame starting at `start` (whole ns): exact at the nominal rate,
    else rounded toward the inside of the +-2 % range (up for +2 %, down for -2 %; PROFILE P6)"""
    if start != int(start):
        raise ValueError(f"start {start!r} is not a whole ns")
    h = bit_ns(rate_pct) / 2
    out = []
    for j in range(n_halves + 1):
        x = start + j * h
        if rate_pct > 0:
            t = math.ceil(x)
        elif rate_pct < 0:
            t = math.floor(x)
        else:
            if x.denominator != 1:
                raise ValueError("nominal half-bit time not whole")
            t = int(x)
        out.append(int(t))
    return out


def frame_edges(bits, start, rate_pct=0):
    """the line changes [(t, level)] of a frame (or a cut prefix) sent from idle low at `start`"""
    lv = halves(bits)
    ht = half_times(len(lv), start, rate_pct)
    out, prev = [], 0
    for j, v in enumerate(lv):
        if v != prev:
            out.append((ht[j], v))
            prev = v
    if prev == 1:
        out.append((ht[len(lv)], 0))
    return out


def _spec(data, flip=False, cut=None, rate=0, gap="slot"):
    return {"data": data, "flip": bool(flip), "cut": cut, "rate": rate, "gap": gap}


# PROFILE §5: the rows and their frames, in sending order ("gap" of a frame says how its start follows the previous
# frame: "slot" = F_end + 21T + TOL or cut end + 4T, "min" = 2T after the observed reply end; the first frame's gap
# is "first": 10T after START).
ROWS = {
    "M-V00": {"desc": "valid 0x00", "frames": [_spec(0x00, gap="first")]},
    "M-VFF": {"desc": "valid 0xFF", "frames": [_spec(0xFF, gap="first")]},
    "M-VA5": {"desc": "valid 0xA5", "frames": [_spec(0xA5, gap="first")]},
    "M-V3C": {"desc": "valid 0x3C", "frames": [_spec(0x3C, gap="first")]},
    "M-PAR": {"desc": "0x96 parity bit flipped, then valid 0x81",
              "frames": [_spec(0x96, flip=True, gap="first"), _spec(0x81)]},
    "M-CUT5": {"desc": "0x5A cut after 5 bits, then valid 0x42",
               "frames": [_spec(0x5A, cut=5, gap="first"), _spec(0x42)]},
    "M-CUT12": {"desc": "0x33 cut after 12 bits (last bit 0), then valid 0x24",
                "frames": [_spec(0x33, cut=12, gap="first"), _spec(0x24)]},
    "M-RM2": {"desc": "valid 0x3A at -2 % rate", "frames": [_spec(0x3A, rate=-2, gap="first")]},
    "M-RP2": {"desc": "valid 0xC5 at +2 % rate", "frames": [_spec(0xC5, rate=2, gap="first")]},
    "M-B2B": {"desc": "valid 0x12, 0xED, 0x7F, each 2T after the previous reply's end",
              "frames": [_spec(0x12, gap="first"), _spec(0xED, gap="min"), _spec(0x7F, gap="min")]},
    "M-ABA": {"desc": "A/B pair A: valid 0xA5, then valid 0x0F at the slot time",
              "frames": [_spec(0xA5, gap="first"), _spec(0x0F)]},
    "M-ABB": {"desc": "A/B pair B: 0xA5 with the parity bit flipped, then valid 0x0F at the same time as in A",
              "frames": [_spec(0xA5, flip=True, gap="first"), _spec(0x0F)]},
}


def row_frames(key):
    if key not in ROWS:
        raise KeyError(f"no Manchester row {key!r}")
    return [dict(s) for s in ROWS[key]["frames"]]


def expect(spec):
    """the protocol's outcome for one frame (PROTOCOL §3, §4; PROFILE P3): kind, reply byte or None, host word or
    None"""
    if spec["cut"] is not None:
        if not 1 <= spec["cut"] < NBITS:
            raise ValueError(f"cut {spec['cut']!r}")
        return {"kind": "cut", "reply": None, "word": None}
    if spec["flip"]:
        return {"kind": "parity", "reply": None, "word": None}
    return {"kind": "valid", "reply": ~spec["data"] & 0xFF, "word": spec["data"]}


def frame_facts(spec, start):
    """the frame of `spec` sent at `start`: edges and the times the judge and the schedule use"""
    bits = frame_bits(spec["data"], spec["flip"])
    n = NBITS if spec["cut"] is None else spec["cut"]
    sent = bits[:n]
    ht = half_times(2 * n, start, spec["rate"])
    f = {"start": int(start), "end": ht[2 * n], "bits": sent, "data": spec["data"], "rate": spec["rate"],
         "kind": expect(spec)["kind"], "edges": frame_edges(sent, start, spec["rate"]),
         "parity_start": None, "parity_mid": None, "f_end": None}
    if n == NBITS:
        f["parity_start"], f["parity_mid"] = ht[32], ht[33]
        f["f_end"] = ht[33] + HALF_NS             # PROTOCOL §3: parity mid-bit edge + T/2 (nominal T)
    return f


def first_start(s_r_cycle, clk_ns=CLK_NS):
    """the first frame's start: LEAD_T after the START action cycle (P5)"""
    return int(s_r_cycle) * clk_ns + LEAD_T * T_NS


def slot_after(prev):
    if prev["f_end"] is None:
        return prev["end"] + CUT_GAP_T * T_NS
    return prev["f_end"] + SLOT_T * T_NS + TOL_NS


def reply_window(prev):
    """(lo, hi]: a TX edge in it is the start of the reply to prev (the peer's e1, P5)"""
    return prev["f_end"] - REPLY_EARLY_T * T_NS, prev["f_end"] + REPLY_WAIT_T * T_NS


def next_start(prev, spec, e1=None):
    """the start of frame `spec` after frame `prev` (P5); e1 = the first reply edge the peer saw (gap "min" only)"""
    if spec["gap"] == "slot" or prev["f_end"] is None:
        return int(slot_after(prev))
    if spec["gap"] == "min":
        if e1 is None:
            return int(slot_after(prev))
        return int(e1 + (REPLY_SPAN + MIN_GAP_T) * T_NS)
    raise ValueError(f"gap {spec['gap']!r} after the first frame")


def schedule(key, base, e1s=None):
    """the frames of row `key` with the first at `base`; e1s = {i: the first reply edge after frame i-1 seen by the
    peer} (missing: no reply seen)"""
    out = []
    for i, spec in enumerate(row_frames(key)):
        if i == 0:
            start = base
        else:
            start = next_start(out[-1], spec, (e1s or {}).get(i))
        out.append(frame_facts(spec, start))
    return out


def end_bound(key, base):
    """the run's end (ns after edge 0): the latest possible end of the last reply, every reactive frame taken at its
    latest start (e1 at the end of the reply window), plus TAIL_T"""
    out = []
    for i, spec in enumerate(row_frames(key)):
        if i == 0:
            start = base
        else:
            prev = out[-1]
            late = None if prev["f_end"] is None else reply_window(prev)[1]
            start = max(next_start(prev, spec, None), next_start(prev, spec, late) if late is not None else 0)
        out.append(frame_facts(spec, start))
    last = out[-1]
    t = last["end"] if last["f_end"] is None else last["f_end"] + REPLY_WAIT_T * T_NS + REPLY_SPAN * T_NS + T_NS
    return int(math.ceil(t + TAIL_T * T_NS))


# ---------------------------------------------------------------- the peer's receiver
def level_at(changes, t):
    """value of a change list [(t, v)] (first at 0) at time t (changes at t included)"""
    v = changes[0][1]
    for tc, vc in changes:
        if tc > t:
            break
        v = vc
    return v


def peer_decode(changes):
    """the peer's own record of the TX line (a sampling receiver, not the judge's decoder): changes after 0 are cut
    where two are more than 3T apart; each group is read from its first change e1 as frame start e1 - T/2, every bit
    sampled at a quarter and three quarters of nominal T: (0, 1) -> '1', (1, 0) -> '0', else 'X'; 17 bits"""
    ev = list(changes[1:])
    grp = []
    for t, v in ev:
        if grp and t - grp[-1][-1][0] <= 3 * T_NS:
            grp[-1].append((t, v))
        else:
            grp.append([(t, v)])
    out = []
    for g in grp:
        s = Fraction(g[0][0]) - HALF_NS
        bits = ""
        for k in range(NBITS):
            a = level_at(changes, s + k * T_NS + Fraction(T_NS, 4))
            b = level_at(changes, s + k * T_NS + Fraction(3 * T_NS, 4))
            bits += "1" if (a, b) == (0, 1) else "0" if (a, b) == (1, 0) else "X"
        out.append({"t0": g[0][0], "bits": bits, "changes": len(g)})
    return out

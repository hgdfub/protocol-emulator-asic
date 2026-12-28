"""Synthetic pad views of the house Manchester protocol for the judge's calibration (W11-J, role 辰).

An ideal chip written from PROTOCOL.md r1 §4 and PROFILE.md r1 P1 (not a firmware, not a model of one): to every
valid frame it replies with the frame of the inverted byte, reply start G = F_end + 2T, nominal T, edges moved up
to the chip's 25 ns clock grid (the chip's outputs change only at rising clock edges). The peer side is the bench's
own sender (mcode.py), with the same schedule rules as the bench (P5). Everything else is idle 0.

wave(key, base, tweak) -> (vcd1.Wave pad view with every pad of test/host/adapter.py's PAD_MAP, sent RX edges).
tweak keys (each a stated bad input or a threshold case):
  shift N       every reply edge at its exact nominal time + N ns (no clock-grid rounding)
  drop [i]      no reply to frame i;           reply_invalid [i]  a well-formed reply to (invalid) frame i
  flip [k]      reply bits k (0-based) flipped; nomid K  reply bit K (1-based) without its mid-bit transition
  invert        the reply in the inverted convention (1 = high then low)
  drift_ns D    the reply's bit time D ns instead of T (exact times)
  glitch t      a 100 ns TX pulse at t;        pad NAME  a 100 ns pulse on pad NAME
  rx_move N     the first RX change moved by N ns on the pad (the sent list unchanged)
CASES: the calibration cases (name, row, tweak, must_red, may_red); cal.py runs them with and without sigrok.
"""
import math
import os
import sys
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.dirname(HERE))          # test/judges: vcd1
import mcode  # noqa: E402
import vcd1  # noqa: E402

T = mcode.T_NS
PADS = ([f"ui_in_{k}" for k in range(5)] + [f"uio_in_{j}" for j in range(8)] + [f"uo_out_{k}" for k in range(7)]
        + [f"uio_out_{j}" for j in range(8)] + [f"uio_oe_{j}" for j in range(8)])


def _q(t):
    return int(math.ceil(Fraction(t) / mcode.CLK_NS)) * mcode.CLK_NS


def reply_changes(g, data, tw):
    bits = mcode.reply_bits(data)
    for k in tw.get("flip", []):
        bits[k] ^= 1
    lv = []
    for b in bits:
        lv += [1, 0] if (b if tw.get("invert") else not b) else [0, 1]
    if tw.get("nomid"):
        k = tw["nomid"] - 1
        lv[2 * k + 1] = lv[2 * k]
    half = Fraction(tw.get("drift_ns", T), 2)
    exact = "shift" in tw or "drift_ns" in tw
    out, prev = [], 0
    for j, v in enumerate(lv + [0]):
        if v != prev:
            t = g + j * half + tw.get("shift", 0)
            t = Fraction(t)
            if not exact:
                t = _q(t)
            if Fraction(t).denominator != 1:
                raise ValueError(f"reply edge {t} not a whole ns")
            out.append((int(t), v))
            prev = v
    return out


def _merge(changes, end):
    ch = sorted(changes)
    out = [(0, 0)]
    for t, v in ch:
        if t <= 0:
            raise ValueError(f"change at {t}")
        if out[-1][0] == t:
            raise ValueError(f"two changes at {t} ns")
        if v != out[-1][1]:
            out.append((t, v))
    if out[-1][0] >= end:
        raise ValueError("change after the end")
    return out


def wave(key, base=400000, tweak=None):
    tw = dict(tweak or {})
    rx, tx, facts = [], [], []
    e1 = None
    for i, spec in enumerate(mcode.row_frames(key)):
        start = base if i == 0 else mcode.next_start(facts[-1], spec, e1)
        f = mcode.frame_facts(spec, start)
        facts.append(f)
        rx += f["edges"]
        e1 = None
        ex = mcode.expect(spec)
        want = (ex["reply"] is not None and i not in tw.get("drop", [])) or i in tw.get("reply_invalid", [])
        if want:
            ref = f["f_end"] if f["f_end"] is not None else f["end"]
            r = reply_changes(ref + 2 * T, f["data"], tw)
            tx += r
            e1 = r[0][0]
    sent = [[t, v] for t, v in rx]
    rxp = list(rx)
    if tw.get("rx_move"):
        t, v = rxp[0]
        rxp[0] = (t + tw["rx_move"], v)
    if "glitch" in tw:
        tx += [(tw["glitch"], 1), (tw["glitch"] + 100, 0)]
    end = max(t for t, _ in rx + tx) + mcode.TAIL_T * T
    ch = {n: [(0, 0)] for n in PADS}
    ch["ui_in_1"] = _merge(rxp, end)
    ch["uo_out_6"] = _merge(tx, end)
    if tw.get("pad"):
        ch[tw["pad"]] = [(0, 0), (base // 2, 1), (base // 2 + 100, 0)]
    return vcd1.Wave(ch, end), sent


# (name, row, tweak, must_red, may_red): as wanted iff must_red <= red <= must_red | may_red
CASES = [(f"good-{k}", k, {}, set(), set()) for k in mcode.ROWS] + [
    ("late-200", "M-VA5", {"shift": 200}, set(), set()),
    ("early-200", "M-VA5", {"shift": -200}, set(), set()),
    ("late-201", "M-VA5", {"shift": 201}, {"rtime"}, set()),
    ("early-201", "M-VA5", {"shift": -201}, {"rtime"}, set()),
    ("late-225", "M-VA5", {"shift": 225}, {"rtime"}, set()),
    ("early-225", "M-VA5", {"shift": -225}, {"rtime"}, set()),
    ("b2b-late-200", "M-B2B", {"shift": 200}, set(), set()),
    ("b2b-late-201", "M-B2B", {"shift": 201}, {"rtime"}, set()),
    ("rm2-early-201", "M-RM2", {"shift": -201}, {"rtime"}, set()),
    ("rp2-late-201", "M-RP2", {"shift": 201}, {"rtime"}, set()),
    ("nomid-1", "M-VA5", {"nomid": 1}, {"rdata"}, {"ook", "rtime", "reply"}),
    ("nomid-9", "M-VA5", {"nomid": 9}, {"rdata"}, {"ook", "rtime"}),
    ("nomid-17", "M-VA5", {"nomid": 17}, {"rdata"}, {"ook", "rtime"}),
    ("inverted", "M-VA5", {"invert": True}, {"rdata"}, {"ook", "rtime"}),
    ("inverted-v00", "M-V00", {"invert": True}, {"rdata"}, {"ook", "rtime"}),
    ("reply-to-parity", "M-PAR", {"reply_invalid": [0]}, {"reply"}, set()),
    # the planted reply to a cut frame ends about 4.5T before the next frame's reply starts (the next frame is sent
    # 4T after the cut): sigrok ook's end-of-packet timeout (ook/pd.py:447, 5 x sample_first) is longer, so ook joins
    # both replies into one packet and its frame count differs (seen in the first sigrok run, 2026-12-21); ook may be red
    ("reply-to-cut5", "M-CUT5", {"reply_invalid": [0]}, {"reply"}, {"ook"}),
    ("reply-to-cut12", "M-CUT12", {"reply_invalid": [0]}, {"reply"}, {"ook"}),
    ("reply-to-abb", "M-ABB", {"reply_invalid": [0]}, {"reply"}, set()),
    ("flip-data", "M-VA5", {"flip": [10]}, {"rdata"}, {"ook"}),
    ("flip-preamble", "M-V3C", {"flip": [3]}, {"rdata"}, {"ook"}),
    ("flip-parity", "M-VFF", {"flip": [16]}, {"rdata"}, {"ook"}),
    ("no-reply", "M-VA5", {"drop": [0]}, {"reply"}, set()),
    ("no-reply-b2b-2", "M-B2B", {"drop": [1]}, {"reply"}, set()),
    ("drift-1pct", "M-V00", {"drift_ns": 10100}, {"rtime"}, set()),
    ("drift-0.1pct", "M-V00", {"drift_ns": 10010}, set(), set()),
    ("tx-glitch", "M-VA5", {"glitch": 300000}, {"reply"}, {"ook"}),
    ("pad-uo3", "M-VA5", {"pad": "uo_out_3"}, {"pads"}, set()),
    ("pad-oe2", "M-VA5", {"pad": "uio_oe_2"}, {"pads"}, set()),
    ("rx-moved", "M-VA5", {"rx_move": 1}, {"stim"}, set()),
]

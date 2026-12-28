"""House Manchester judge: the checks on the pad view of one run (W11-J, role 辰; spec-derived, test/ledger.yaml).

Rules: docs/plans/w11/manchester/PROTOCOL.md r1 §3, §4 (binding) and docs/plans/w11/judge-manchester/PROFILE.md r1
§3, §6 (P1-P8, the columns). The lines are decoded by mdecode.py (independent decoder); the row's frames and their
expected kinds come from mcode.py's row table (PROFILE §5). Times are ns after edge 0.

judge_lines(wave, key, sent, ook_rows) -> (cols, info); cols {name: [PASS|FAIL|n/a, [findings]]}:
  stim   RX (ui_in_1) idles low at 0 and its changes equal the peer's sent edges exactly; the independent RX decode
         gives each frame the row's kind (valid / parity / cut n) and data (PROFILE P8)
  pads   uo_out_0..5 and uio_oe_0..7 stay 0 from 0 to the end (PROFILE §2: two lines only)
  reply  every TX group of changes starts inside the reply window [ref - T, ref + 6T] of an RX frame (ref = F_end of
         a complete frame, else the frame's end), one per valid frame, none for any other frame; TX low at 0 (P2)
  rtime  replies to valid frames: first edge at F_end + 2.5T +- 200 ns (PROTOCOL §4); every decoded edge on the grid
         G + (k + 1/2)T (mid-bit of reply bit k, 0-based), G + (k + 1)T (boundary or return to idle after bit k),
         G = F_end + 2T, +- 200 ns (P1)
  rdata  replies to valid frames: 17 bits, no code violation, preamble, data = inverse of the received byte, even
         parity, line low after the frame (PROTOCOL §2, §4)
  ook    sigrok ook rows on TX against the independent decode (ook_findings); "n/a" when not run
info["bench"]: findings for the rc column (ui_in_0, 2, 3, 4 held at 0 by the bench).
host_check: PROFILE P3; peer_check: the peer's own TX record against the decode; verdict: PASS iff no FAIL column.
"""
import os
import sys
from fractions import Fraction

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mcode  # noqa: E402
import mdecode  # noqa: E402

T = mcode.T_NS
HALF = mcode.HALF_NS
TOL = mcode.TOL_NS
RX, TX = "ui_in_1", "uo_out_6"
QUIET = [f"uo_out_{k}" for k in range(6)] + [f"uio_oe_{j}" for j in range(8)]
BENCH_LOW = ["ui_in_0", "ui_in_2", "ui_in_3", "ui_in_4"]
WIN_LO, WIN_HI = 1 * T, 6 * T
FLAG_OVERRUN, FLAG_ILL = 1 << 3, 1 << 4          # isa A.9 FLAGS [3], [4] (gcrtl.py)


def col(findings, na=False):
    if na:
        return ["n/a", list(findings)]
    return ["FAIL" if findings else "PASS", list(findings)]


def _num(x):
    x = Fraction(x)
    return int(x) if x.denominator == 1 else float(x)


def rx_frames(changes):
    out = []
    for g in mdecode.groups(changes):
        tb = mdecode.est_bit(g)
        d = mdecode.decode(g, tb)
        kind, det = mdecode.classify(d)
        f_end = None
        if not d["viol"] and d["n"] == mcode.NBITS:
            f_end = d["mids"][16] + HALF               # PROTOCOL §3: parity mid-bit edge + T/2 (nominal T)
        ref = f_end if f_end is not None else (d["end"] if not d["viol"] else g[-1][0])
        out.append({"start": d["start"], "first_edge": g[0][0], "last_change": g[-1][0], "kind": kind,
                    "detail": det, "data": det if kind in ("valid", "parity") else None, "n": d["n"],
                    "bits": d["bits"], "bit_ns": tb, "f_end": f_end, "ref": ref, "viol": d["viol"],
                    "parity_start": (d["mids"][16] - HALF) if f_end is not None else None})
    return out


def tx_frames(changes):
    out = []
    for g in mdecode.groups(changes):
        d = mdecode.decode(g, T)
        n = d["n"]
        bit_ns = Fraction(d["mids"][-1] - d["mids"][0], n - 1) if n > 1 else None
        out.append({"start": d["start"], "first_edge": g[0][0], "last_change": g[-1][0], "bits": d["bits"], "n": n,
                    "viol": d["viol"], "roles": d["roles"], "changes": list(g), "bit_ns": bit_ns, "reply_to": None})
    return out


def _fmt_bits(b):
    return "".join(str(x) for x in b)


def stim_findings(wave, key, sent, rxf):
    f = []
    ch = wave.changes(RX)
    if ch[0] != (0, 0):
        f.append(f"RX at 0 is {ch[0][1]}, not idle low")
    got = [(t, v) for t, v in ch[1:]]
    want = [(int(t), int(v)) for t, v in sent]
    if got != want:
        k = next((i for i in range(max(len(got), len(want)))
                  if (got[i] if i < len(got) else None) != (want[i] if i < len(want) else None)), None)
        f.append(f"RX changes differ from the peer's sent edges at change {k}: pad "
                 f"{got[k] if k is not None and k < len(got) else None}, sent "
                 f"{want[k] if k is not None and k < len(want) else None} ({len(got)} vs {len(want)} changes)")
    specs = mcode.row_frames(key)
    if len(rxf) != len(specs):
        f.append(f"RX decodes to {len(rxf)} frames, row {key} sends {len(specs)}")
    for i, (fr, sp) in enumerate(zip(rxf, specs)):
        ex = mcode.expect(sp)
        if ex["kind"] == "cut":
            if (fr["kind"], fr["detail"]) != ("cut", sp["cut"]):
                f.append(f"RX frame {i + 1}: decoded {fr['kind']} {fr['detail']!r}, sent cut after {sp['cut']} bits")
            elif fr["bits"] != mcode.frame_bits(sp["data"])[:sp["cut"]]:
                f.append(f"RX frame {i + 1}: bits {_fmt_bits(fr['bits'])}, sent the prefix of {sp['data']:#04x}")
        elif fr["kind"] != ex["kind"] or fr["data"] != sp["data"]:
            f.append(f"RX frame {i + 1}: decoded {fr['kind']} {fr['detail']!r}, sent {ex['kind']} {sp['data']:#04x}")
    return f


def pads_findings(wave):
    f = []
    for n in QUIET:
        ch = wave.changes(n)
        if ch != [(0, 0)]:
            f.append(f"{n} not 0 all run: {ch[:4]}")
    return f


def bench_findings(wave):
    return [f"{n} not 0 all run (bench): {wave.changes(n)[:4]}" for n in BENCH_LOW if wave.changes(n) != [(0, 0)]]


def assign(rxf, txf):
    """TX frame -> the RX frame whose reply window holds its first edge (index) or None"""
    for t in txf:
        for i, r in enumerate(rxf):
            if r["ref"] - WIN_LO <= t["first_edge"] <= r["ref"] + WIN_HI:
                t["reply_to"] = i
                break


def reply_findings(wave, rxf, txf):
    f = []
    ch = wave.changes(TX)
    if ch[0] != (0, 0):
        f.append(f"TX at 0 is {ch[0][1]}, not idle low (P2)")
    for t in txf:
        if t["reply_to"] is None:
            f.append(f"TX activity at {t['first_edge']} ns outside every reply window (P2)")
    for i, r in enumerate(rxf):
        got = [t for t in txf if t["reply_to"] == i]
        what = f"RX frame {i + 1} ({r['kind']}" + (f" {r['data']:#04x}" if r["data"] is not None else "") + ")"
        if r["kind"] == "valid" and not got:
            f.append(f"no reply to {what}, F_end {_num(r['f_end'])} ns")
        elif r["kind"] == "valid" and len(got) > 1:
            f.append(f"{len(got)} TX frames after {what}")
        elif r["kind"] != "valid" and got:
            f.append(f"reply to the invalid {what} at {got[0]['first_edge']} ns")
    return f


def rtime_findings(rxf, txf):
    f = []
    for t in txf:
        i = t["reply_to"]
        if i is None or rxf[i]["kind"] != "valid":
            continue
        g = rxf[i]["f_end"] + 2 * T
        d0 = t["first_edge"] - (g + HALF)
        t["dev_first"] = d0
        if abs(d0) > TOL:
            f.append(f"reply to RX frame {i + 1}: first edge at {t['first_edge']} ns, F_end + 2.5T = {_num(g + HALF)} "
                     f"ns, off by {_num(d0)} ns (tolerance {TOL})")
        worst, bad, devs = None, 0, []
        for tt, _, role, k in t["roles"]:
            nom = g + (k + Fraction(1, 2)) * T if role == "mid" else g + (k + 1) * T
            dev = tt - nom
            devs.append(abs(dev))
            if abs(dev) > TOL:
                bad += 1
                if worst is None or abs(dev) > abs(worst[1]):
                    worst = (tt, dev, role, k)
        t["max_dev"] = max(devs, default=None)
        if bad:
            tt, dev, role, k = worst
            f.append(f"reply to RX frame {i + 1}: {bad} edge(s) off the P1 grid by more than {TOL} ns, worst {role} of "
                     f"bit {k + 1} at {tt} ns off by {_num(dev)} ns")
    return f


def rdata_findings(rxf, txf):
    f = []
    for t in txf:
        i = t["reply_to"]
        if i is None or rxf[i]["kind"] != "valid":
            continue
        w = f"reply to RX frame {i + 1}"
        if t["viol"]:
            f.append(f"{w}: code violation: {t['viol'][0]}")
            continue
        b = t["bits"]
        if t["n"] != mcode.NBITS:
            f.append(f"{w}: {t['n']} bits, a frame has {mcode.NBITS}")
            continue
        want = mcode.reply_bits(rxf[i]["data"])
        if b[:8] != want[:8]:
            f.append(f"{w}: preamble {_fmt_bits(b[:8])}, expected {_fmt_bits(want[:8])}")
        if mdecode.data_of(b) != (~rxf[i]["data"] & 0xFF):
            f.append(f"{w}: data {mdecode.data_of(b):#04x}, expected the inverse of {rxf[i]['data']:#04x} = "
                     f"{~rxf[i]['data'] & 0xFF:#04x}")
        if sum(b[8:17]) % 2:
            f.append(f"{w}: parity bit {b[16]} is not the even parity of the data")
    return f


def ook_expect(bits):
    """the bits sigrok ook (0.5.3, decodeas=Manchester, preamble=1010, preamlen=6, invert=yes) reports for one frame
    of `bits` (reading of ook/pd.py, to be confirmed by calibration): the first bit is not reported (the first pulse
    is skipped, pd.py:329); when the line ends high (last bit 1), the timeout after the frame is taken as one more
    half bit and one more bit is reported, labelled by the last pulse (high, inverted: 0; pd.py:343-350)"""
    return list(bits[1:]) + ([0] if bits and bits[-1] == 1 else [])


def ook_findings(txf, rows):
    """rows [(start_ns, end_ns, decoder, class, text)] of ook classes 1010, frame, info"""
    f = []
    for s, e, dec, cls, text in rows:
        if cls == "info":
            f.append(f"ook info at {s} ns: {text}")
        elif cls == "frame" and text != "T":
            f.append(f"ook frame mark {text!r} at {s} ns (preamble filter reset)")
    nt = sum(1 for r in rows if r[3] == "frame" and r[4] == "T")
    if nt != len(txf):
        f.append(f"ook ended {nt} frames (T marks), the TX line has {len(txf)}")
    bits = [r for r in rows if r[3] == "1010"]
    per = {k: [] for k in range(len(txf))}
    for s, e, dec, cls, text in bits:
        if text == "E":
            f.append(f"ook E (invalid bit) at {s} ns")
            continue
        k = next((k for k, t in enumerate(txf) if t["start"] <= s <= t["start"] + (mcode.NBITS + 3) * T), None)
        if k is None:
            f.append(f"ook bit at {s} ns outside every TX frame")
            continue
        if text not in ("0", "1"):
            f.append(f"ook bit text {text!r} at {s} ns")
            continue
        per[k].append(int(text))
    for k, t in enumerate(txf):
        if t["viol"]:
            continue
        want = ook_expect(t["bits"])
        if per[k] != want:
            f.append(f"TX frame {k + 1} at {t['first_edge']} ns: ook bits {_fmt_bits(per[k])}, independent decoder "
                     f"{_fmt_bits(t['bits'])} -> expected ook {_fmt_bits(want)}")
    return f


def judge_lines(wave, key, sent, ook_rows=None):
    rxf = rx_frames(wave.changes(RX))
    txf = tx_frames(wave.changes(TX))
    assign(rxf, txf)
    cols = {"stim": col(stim_findings(wave, key, sent, rxf)), "pads": col(pads_findings(wave)),
            "reply": col(reply_findings(wave, rxf, txf)), "rtime": col(rtime_findings(rxf, txf)),
            "rdata": col(rdata_findings(rxf, txf))}
    cols["ook"] = col([], na=True) if ook_rows is None else col(ook_findings(txf, ook_rows))
    info = {"rx": rxf, "tx": txf, "bench": bench_findings(wave)}
    return cols, info


def host_check(rxf, pops, fin):
    """PROFILE P3: one RX FIFO word per valid frame ([7:0] data, [15:8] 0) in order, nothing else; FLAGS ILL and
    OVERRUN 0, CHIP_STAT OP_REJ 0, HIF_ERR 0"""
    f = []
    want = [r["data"] for r in rxf if r["kind"] == "valid"]
    got = list(pops)
    if got != want:
        f.append("RX FIFO words " + (" ".join(f"{w:04X}" for w in got) or "none") + ", expected "
                 + (" ".join(f"{w:04X}" for w in want) or "none"))
    fl, cs, he = fin.get("flags"), fin.get("chip_stat"), fin.get("hif_err")
    if not all(isinstance(x, int) for x in (fl, cs, he)):
        f.append(f"FLAGS {fl!r}, CHIP_STAT {cs!r} or HIF_ERR {he!r} not read")
    else:
        if fl & FLAG_ILL:
            f.append(f"FLAGS 0x{fl:04X}: ILL")
        if fl & FLAG_OVERRUN:
            f.append(f"FLAGS 0x{fl:04X}: OVERRUN")
        if cs & 1:
            f.append(f"CHIP_STAT 0x{cs:04X}: OP_REJ")
        if he:
            f.append(f"HIF_ERR 0x{he:04X}")
    return col(f)


def peer_check(txf, peer_rx):
    """the peer's receiver record [{"t0", "bits"}] against the independent TX decode (frames without violation)"""
    f = []
    if len(peer_rx) != len(txf):
        f.append(f"the peer recorded {len(peer_rx)} TX frames, the judge decodes {len(txf)}")
    for k, (t, p) in enumerate(zip(txf, peer_rx)):
        if t["viol"]:
            continue
        if p.get("t0") != t["first_edge"] or p.get("bits") != _fmt_bits(t["bits"]):
            f.append(f"TX frame {k + 1}: peer {p.get('t0')} {p.get('bits')}, judge {t['first_edge']} "
                     f"{_fmt_bits(t['bits'])}")
    return col(f)


def verdict(cols, want):
    """(verdict, as_wanted, sorted FAIL columns); want 'pass' or 'red:COL' (FAIL with COL red and rc PASS)"""
    if "rc" not in cols:
        raise ValueError("no rc column")
    fails = sorted(k for k, v in cols.items() if v[0] == "FAIL")
    v = "PASS" if not fails else "FAIL"
    if want == "pass":
        return v, v == "PASS", fails
    if want.startswith("red:") and len(want) > 4:
        return v, v == "FAIL" and want[4:] in fails and cols["rc"][0] == "PASS", fails
    raise ValueError(f"want {want!r}")

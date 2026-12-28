#!/usr/bin/env python3
"""W11-JUDGE-C3 CAN: synthetic pad views written from PROFILE.md section 2 (an ideal transmitter of 2.3-2.5 and the
receiver of 2.7) for the judge's calibration and offline tests. Not a model of the chip. Standard library plus vcd1.
The receiver's verdict on a frame is taken here by its own small destuffer and a polynomial long division (not by
can_bus.Rx and not by can_spec.crc15), on the bit sequence the transmitter sends.

synth(row, fault=None) -> (pw, result, plan). fault keys (one departure from the ideal each):
  flip (k, i)        wire bit i of frame k inverted          crc_xor (k, mask)   frame k's CRC wrong, stuffed as is
  drop_stuff (k, n)  frame k's n-th stuff bit not sent       add_stuff (k, i)    a complement bit inserted behind wire bit i
  drop_frame k       frame k not sent                        extra_frame True    one more frame (111:22) at the end
  edge (k, i, ns)    the edge at the start of wire bit i of frame k moved by ns (not the frame's last falling edge)
  bit_ns N           the transmitter's bit time
  sample X           the transmitter's ACK sample point as a fraction of its bit (ideal 0.75)
  no_flag k          no error flag after frame k             flag_after_ack k    an error flag although acknowledged
  flag_start NS, flag_len NS   the error flag's start moved / its length changed by NS
  gap (k, ns)        queued frame k starts ns away from 11 bit times after its reference (ACK slot end / bus recessive)
  ack_pull k         the transmitter pulls from 20 % to 50 % of frame k's ACK slot
  peer_shift (k, ns), peer_no_ack k    the receiver's pull for frame k misplaced / missing (harness)
  drive1 True        the pad driven 1 (uio_oe = uio_out = 1) for 10 us before peer time 0
  quiet NAME         pad NAME driven 1 at 1 us               silent True         the chip does nothing (the stub)
  rx_words [...]     replace the popped RX words             tx_format {...}     the plan's tx_format
  result {...}       keys of result.json replaced"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(HERE, ".."))
import can_spec as cs  # noqa: E402
import vcd1  # noqa: E402

PEER0 = 60000
LAT = 6400                    # push -> START OF FRAME of the ideal transmitter
RX_FORMAT = {"ok": {"mask": 0xFF00, "match": 0x0100}, "nak": {"mask": 0xFF00, "match": 0x0200}}
TX_FORMAT = {"head": [[{"f": "id", "w": 11, "shl": 4}, {"f": "dlc", "w": 4}]],
             "data": {"per_word": 2, "word": [{"f": "d0", "w": 8, "shl": 8}, {"f": "d1", "w": 8}]}, "tail": []}
OK_WORD, NAK_WORD = 0x0100, 0x0200
NEG = -10**18


def _crc_div(bits):
    """remainder of bits * x^15 by x^15+x^14+x^10+x^8+x^7+x^4+x^3+1 (CAN L117-L130), long division"""
    v = 0
    for b in bits:
        v = (v << 1) | b
    v <<= 15
    for sh in range(v.bit_length() - 16, -1, -1):
        if v >> (sh + 15) & 1:
            v ^= 0xC599 << sh
    return v


def _rx_view(seq):
    """what a receiver makes of the bit sequence seq (the transmitter's bits, then recessive): (valid, index of its
    ACK slot or None if it gave up)"""
    raw, run_v, run_n, i, need = [], None, 0, 0, None
    while True:
        if i >= len(seq):
            return False, None
        v = seq[i]
        i += 1
        if run_n == 5:
            if v == run_v:
                return False, None
            run_v, run_n = v, 1
        else:
            raw.append(v)
            run_n = run_n + 1 if v == run_v else 1
            run_v = v
            if len(raw) == 19:
                dlc = raw[15] * 8 + raw[16] * 4 + raw[17] * 2 + raw[18]
                if raw[12] or raw[13] or dlc > 8:
                    return False, None
                need = 34 + 8 * dlc
        if need is not None and len(raw) == need and run_n < 5:
            break
    if i >= len(seq) or seq[i] != 1:
        return False, i + 1
    got = 0
    for b in raw[-15:]:
        got = (got << 1) | b
    return got == _crc_div(raw[:-15]), i + 1


def _ch(ev, init):
    out = [(0, init)]
    for t, v in sorted(ev, key=lambda x: x[0]):
        if v == out[-1][1]:
            continue
        if out[-1][0] == t:
            out[-1] = (t, v)
            if len(out) > 1 and out[-2][1] == v:
                out.pop()
        else:
            out.append((t, v))
    return out


def _lvl(pulls, val_in, val_out):
    ev = []
    for a, b in sorted(pulls):
        ev += [(a, val_in), (b, val_out)]
    return ev


def synth(row, fault=None):
    fz = dict(fault or {})
    bit = row["bit"]
    cbit = fz.get("bit_ns", bit)
    push = cs.push_bits(row)
    extra = len(row["frames"])        # the index of the extra frame (no fault names it)
    specs = [(k, f) for k, f in enumerate(row["frames"]) if fz.get("drop_frame") != k]
    if fz.get("extra_frame"):
        specs.append((extra, {"id": 0x111, "data": [0x22], "ack": "ack", "eflag": False, "q": True}))
    cp, pp, pops = [], [], []
    ref, bus_rec, n_rx = None, NEG, 0

    def pick(name, k):
        v = fz.get(name)
        return v[1:] if isinstance(v, tuple) and v[0] == k else None

    for k, f in ([] if fz.get("silent") else specs):
        cx = pick("crc_xor", k)
        fr = cs.frame(f["id"], f["data"], cx[0] if cx else 0)
        wire, marks = list(fr["wire"]), list(fr["is_stuff"])
        if pick("flip", k):
            wire[pick("flip", k)[0]] ^= 1
        if pick("drop_stuff", k):
            idx = [i for i, m in enumerate(marks) if m][pick("drop_stuff", k)[0]]
            del wire[idx]
        if pick("add_stuff", k):
            i = pick("add_stuff", k)[0]
            wire.insert(i + 1, 1 - wire[i])
        if k == extra:
            start = ref + 100 * bit
        elif f["q"] and ref is not None:
            start = ref + 11 * cbit + (pick("gap", k)[0] if pick("gap", k) else 0)
        else:
            start = PEER0 + push[k] * bit + LAT
        ed = pick("edge", k)

        def tb(i, shifted=True):
            return start + i * cbit + (ed[1] if shifted and ed and ed[0] == i else 0)
        if ed and wire[ed[0]] == wire[ed[0] - 1]:
            raise ValueError(f"fault edge: no edge at wire bit {ed[0]}")
        i = 0
        while i < len(wire):
            if wire[i] == 0:
                j = i
                while j < len(wire) and wire[j] == 0:
                    j += 1
                cp.append((tb(i), tb(j)))
                i = j
            else:
                i += 1
        chip_slot = start + (len(wire) + 1) * cbit
        valid, slot_idx = _rx_view(wire + [1] * 14)
        received = start - bus_rec >= cs.IDLE_BITS * bit
        mine = []
        if received:
            opt = row["frames"][n_rx] if n_rx < len(row["frames"]) else {"ack": "ack", "eflag": False}
            n_rx += 1
            if valid and fz.get("peer_no_ack") != k:
                j_last = max(i for i in range(len(wire)) if wire[i] == 0 and (i == 0 or wire[i - 1] == 1))
                if ed and ed[0] == j_last:
                    raise ValueError("fault edge: the frame's last falling edge anchors the receiver")
                slot_rx = tb(j_last, False) + (slot_idx - j_last) * bit
                sh = pick("peer_shift", k)[0] if pick("peer_shift", k) else 0
                p = cs.ACK_PULL[opt["ack"]]
                if p:
                    mine.append((slot_rx + p[0] * bit // 100 + sh, slot_rx + p[1] * bit // 100 + sh))
                if opt["eflag"]:
                    mine.append((slot_rx + cs.EFLAG_PULL[0] * bit // 100, slot_rx + cs.EFLAG_PULL[1] * bit // 100))
        pp += mine
        ts = chip_slot + int(fz.get("sample", 0.75) * cbit)
        acked = any(a <= ts < b for a, b in mine)
        if fz.get("ack_pull") == k:
            cp.append((chip_slot + cbit // 5, chip_slot + cbit // 2))
        ends = [b for _, b in mine]
        if acked and fz.get("flag_after_ack") != k:
            pops.append(OK_WORD)
            ref = chip_slot + cbit
        elif acked or fz.get("no_flag") != k:
            pops.append(OK_WORD if acked else NAK_WORD)
            a = chip_slot + cbit + fz.get("flag_start", 0)
            b = a + cs.FLAG_BITS * cbit + fz.get("flag_len", 0)
            cp.append((a, b))
            ends.append(b)
            ref = max(ends)
        else:
            pops.append(NAK_WORD)
            ref = chip_slot + cbit
        bus_rec = max([b for _, b in cp] + [b for _, b in pp])
    last = max([PEER0] + [b for _, b in cp] + [b for _, b in pp])
    end = last + 60 * bit + 100000
    oe = _lvl(cp, 1, 0)
    out = []
    if fz.get("drive1"):
        oe += [(PEER0 - 20000, 1), (PEER0 - 10000, 0)]
        out += [(PEER0 - 20000, 1), (PEER0 - 10000, 0)]
    ch = {"uio_in_0": _ch(_lvl(pp, 0, 1), 1), "uio_oe_0": _ch(oe, 0), "uio_out_0": _ch(out, 0)}
    for i in range(5):
        ch[f"ui_in_{i}"] = [(0, 0)]
    for j in range(1, 8):
        ch[f"uio_in_{j}"] = [(0, 0)]
        ch[f"uio_oe_{j}"] = [(0, 0)]
        ch[f"uio_out_{j}"] = [(0, 0)]
    for i in range(7):
        ch[f"uo_out_{i}"] = [(0, 0)]
    if fz.get("quiet"):
        ch[fz["quiet"]] = [(0, 0), (1000, 1)]
    pw = vcd1.Wave(ch, end)
    fmt = fz.get("tx_format", TX_FORMAT)
    try:
        words = [cs.tx_words(fmt, f["id"], f["data"]) for f in row["frames"]]
    except ValueError:
        words = []
    result = {"complete": True, "error": None, "peer": {"done": True, "error": None}, "pops": fz.get("rx_words", pops),
              "finish": {"flags": 0, "chip_stat": 0, "hif_err": 0}, "padmon": {"errors": []}, "tx_words": words,
              "short": [], "s_r": PEER0 // 25 - 2000}
    result.update(fz.get("result") or {})
    return pw, result, {"plan": "synth", "tx_format": fmt, "rx_format": RX_FORMAT}

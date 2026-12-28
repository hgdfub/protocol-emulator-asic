#!/usr/bin/env python3
"""ditto record encoder (W3 WP8a): the per-cycle M, OP and Q of a model run (tools/ditto/drive.ml trace) ->
the words of a STREAM tape, as the recorder of tape.md writes them (4 tape model, 5 record layouts, 6 checkpoints
and MISR, 8.2-8.4 STREAM, closing and overflow; 9.2-9.3 the acceptance rule and the chain when --chain is given).

Why Python (standard library only): the decoder and the replay are OCaml; an encoder in another language shares no
code with them, so a field width, prefix, interval or MISR misread cannot cancel between the two sides. The workspace
script of tape.md 12.2 is Python too.

usage: encode.py TRACE OUT.words --design-id 0xID [--close C] [--chain W,K[,S_REC[,TRACE_ON]]]
                 [--pair C:A,B | --pair C:off]... [--mark C:TAG]... [--pstream C:P]... [--stats OUT.json]
                 [--window CYCLES]
  TRACE      trace file of trace.ml (C V M OP Q per cycle; cycle 0 = R)
  --close C  RECCLOSE in cycle C (the end cycle e = C); default: the cycle after the trace (e = number of cycles)
  --chain    run the recorder transport of 9.2-9.3 alongside: trace width W (1, 2, 4), divider exponent K
             (0-7), record SRAM S_REC words (default 512), trace port enabled and mapped from cycle TRACE_ON
             (default 0 = R; 'off' = never); a refused bundle is the overflow of 8.4. Without --chain the
             chain never refuses (no OVERFLOW possible).
  --pair     RECCFG pair setting in cycle C (record control, not an OP): a PAIR record when the setting changes
  --mark     MARK with host tag TAG in cycle C
  --pstream  RECCFG P_STREAM = P (8-15) in cycle C; sampled at each scheduled checkpoint after C as P_next
  The host actions (OPs, MARK, PAIR) must be at least 4 cycles apart and none in R (L1, L2); else EncodeError.

Encoder rules (all tape.md):
  cycle c bundle = origin (R: RESET + LONG_PIN(M(R), 0)) or the pin record of c (5.4 canonical rule),
                   then the host record of c (HOST_OP / MARK / PAIR; interval 0 iff after the pin record of c),
                   then the scheduled CHECKPOINT of c (CNT(c) = c = multiple of 2^P_this, c != R; header P_this,
                   P_next = P_STREAM in effect during c, sequence CNT[P+5:P]; MISR m(c+1))
  MISR: m(R) = 0; m(c+1) = ((m << 1) mod 2^32) ^ (m[31] ? 0x04C11DB7 : 0) ^ (Q[31:0] ^ Q[46:32]) (6.3)
  RECCLOSE in cycle e: CHECKPOINT F=1 with m(e) + TAPE_END(00, e - last timed) (8.3)
  overflow in cycle c_o (bundle refused): OVERFLOW(c_o - last timed) + CHECKPOINT F=1 m(c_o) + TAPE_END(01, 0)
"""
import argparse
import collections
import json
import sys

Row = collections.namedtuple("Row", "v m op q")
Result = collections.namedtuple("Result", "words stats")
TAPE_FORMAT = 0x001
MISR_POLY = 0x04C11DB7
P_STREAM_RESET = 12
FF_DEPTH = 12
CLOSE_RESERVE = 7
M32 = 0xFFFFFFFF


class EncodeError(Exception):
    pass


# ------------------------------------------------------------------------------------------- MISR (6.3)

def fold(q):
    return (q & M32) ^ ((q >> 32) & M32)


def misr_step(m, q):
    return (((m << 1) & M32) ^ (MISR_POLY if (m >> 31) & 1 else 0)) ^ fold(q)


# ------------------------------------------------------------------------------------------- records (5)

def _check(cond, what):
    if not cond:
        raise EncodeError(what)


def short_pin(code, interval):
    _check(0 <= code <= 13 and 1 <= interval <= 2047, f"SHORT_PIN code {code} interval {interval}")
    return [(code << 11) | interval]


def long_pin(m, interval):
    _check(0 <= m < (1 << 13) and 0 <= interval <= 0xFFFF, f"LONG_PIN M {m} interval {interval}")
    return [0x8000 | m, interval]


def host_op(typ, addr, data, interval):
    _check(0 <= typ <= 7 and 0 <= addr <= 0x3FF and 0 <= data <= 0xFFFF and 0 <= interval <= 0xFFFF,
           f"HOST_OP {typ} {addr} {data} {interval}")
    return [0xA000 | (typ << 10) | addr, data, interval]


def checkpoint(p_this, p_next, seq, misr):
    _check(8 <= p_this <= 15 and 8 <= p_next <= 15 and 0 <= seq <= 63, f"CHECKPOINT {p_this} {p_next} {seq}")
    return [0xC000 | ((p_this - 8) << 9) | ((p_next - 8) << 6) | seq, (misr >> 16) & 0xFFFF, misr & 0xFFFF]


def forced_checkpoint(misr):
    return [0xD000, (misr >> 16) & 0xFFFF, misr & 0xFFFF]


def control(sub, payload):
    return 0xE000 | (sub << 10) | payload


def reset_record(design_id):
    return [control(0, TAPE_FORMAT), (design_id >> 16) & 0xFFFF, design_id & 0xFFFF]


def mark_record(tag, interval):
    _check(0 <= tag <= 0xFFFF and 0 <= interval <= 0xFFFF, f"MARK {tag} {interval}")
    return [control(2, 0), tag, interval]


def overflow_record(interval):
    _check(1 <= interval <= 0xFFFF, f"OVERFLOW interval {interval}")
    return [control(3, 0), interval]


def tape_end_record(reason, interval):
    _check(reason in (0, 1) and 0 <= interval <= 0xFFFF, f"TAPE_END {reason} {interval}")
    return [control(4, reason), interval]


def pair_payload(setting):
    if setting is None:
        return 0
    a, b = setting
    _check(a != b and 0 <= a <= 12 and 0 <= b <= 12, f"pair {setting}")
    return 0x200 | (a << 4) | b


def pair_record(setting, interval):
    _check(0 <= interval <= 0xFFFF, f"PAIR interval {interval}")
    return [control(5, pair_payload(setting)), interval]


def pin_record(delta, m_new, interval, pair):
    """5.4: delta = M(c) ^ M(c-1), interval = c - previous timed record, pair = (a, b) in effect or None."""
    if delta == 0:
        return []
    if bin(delta).count("1") == 1 and interval <= 2047:
        return short_pin(delta.bit_length() - 1, interval)
    if pair is not None and delta == (1 << pair[0]) | (1 << pair[1]) and interval <= 2047:
        return short_pin(13, interval)
    return long_pin(m_new, interval)


# ------------------------------------------------------------------------------------------- chain (9.2, 9.3)

class Chain:
    """The STREAM recorder transport, cycle by cycle: FF queue (12 words), record-SRAM FIFO (S_REC words), the
    next-word register DOUT with its flag NWV, and the trace serializer (one word per 16/W * 2^K cycles).
    Per cycle c: begin(c) decides the SRAM access (read has priority: STREAM, trace port enabled, NWV = 0, FIFO
    not empty; else write of the FF-queue head if the queue is not empty and the SRAM not full) and the take
    (NWV = 1 and the cycle ends a beat: the last beat of the word being sent or, when idle, an idle beat; idle beats
    continue the 2^K-cycle grid of the last take, and before the first take each idle cycle ends a beat: tape 9.3
    L1181-1184, L1283 after the Q22 erratum, f9c5265b); accept(n) is the acceptance rule
    n <= 12 - q + h and o - r + n <= CAP - 7 (CAP = 12 + S_REC, o = q + FIFO count); end(n_in) is the clock edge.
    Peak occupancies are taken after each edge (q, and o = q + FIFO count)."""

    def __init__(self, w, k, s_rec=512, trace_on=0):
        _check(w in (1, 2, 4) and 0 <= k <= 7 and s_rec > 0, f"chain W {w} k {k} S_rec {s_rec}")
        self.L = (16 // w) << k
        self.beat = 1 << k
        self.s_rec = s_rec
        self.cap = FF_DEPTH + s_rec
        self.trace_on = trace_on
        self.q = self.sram = 0
        self.nwv = False
        self.ser_last = None          # the last cycle of the last beat of the word being sent
        self.last_take = None         # the cycle of the last take (its beat grid continues while idle)
        self.takes = []
        self.peak_q = self.peak_o = 0
        self.h = self.r = 0
        self.take = False
        self.c = -1

    def begin(self, c):
        self.c = c
        on = self.trace_on is not None and c >= self.trace_on
        self.r = 1 if (on and not self.nwv and self.sram > 0) else 0
        self.take = on and self.nwv and (self.last_take is None
                                         or (c >= self.ser_last and (c - self.last_take) % self.beat == 0))
        self.h = 1 if (not self.r and self.q > 0 and self.sram < self.s_rec) else 0

    def accept(self, n):
        if n == 0:
            return True
        o = self.q + self.sram
        return n <= FF_DEPTH - self.q + self.h and o - self.r + n <= self.cap - CLOSE_RESERVE

    def end(self, n_in):
        self.q = self.q - self.h + n_in
        self.sram = self.sram + self.h - self.r
        if self.take:
            self.takes.append(self.c)
            self.last_take = self.c
            self.ser_last = self.c + self.L
        self.nwv = (self.nwv and not self.take) or bool(self.r)
        self.peak_q = max(self.peak_q, self.q)
        self.peak_o = max(self.peak_o, self.q + self.sram)

    def room(self):
        """FF-queue room for closing words in the current cycle (after begin)."""
        return FF_DEPTH - self.q + self.h


# ------------------------------------------------------------------------------------------- the encoder

def encode(rows, design_id, close=None, chain=None, pairs=(), marks=(), pstream=(), window=4096):
    n = len(rows)
    e = n if close is None else close
    _check(1 <= e <= n, f"close cycle {e} outside 1..{n}")
    _check(0 <= design_id <= M32, "design ID")
    if rows[0].m != 0:
        raise EncodeError("M(R) must be 0 (synchronizers reset, tape.md 5.7)")
    host = {}
    for c, r in enumerate(rows[:e]):
        if r.op is not None:
            host[c] = ("op", r.op)
    cur = None
    for c, s in sorted(pairs, key=lambda x: x[0]):
        s = None if s is None else tuple(s)
        if s != cur and c < e:
            if c in host:
                raise EncodeError(f"cycle {c}: two host actions (PAIR and {host[c][0]})")
            host[c] = ("pair", s)
        cur = s
    for c, tag in marks:
        if c < e:
            if c in host:
                raise EncodeError(f"cycle {c}: two host actions (MARK and {host[c][0]})")
            host[c] = ("mark", tag)
    hc = sorted(host)
    if hc and hc[0] == 0:
        raise EncodeError("a host action in R (the scrub ignores OPs, L2; no host record in the origin cycle)")
    for a, b in zip(hc, hc[1:]):
        if b - a < 4:
            raise EncodeError(f"host actions in cycles {a} and {b}: less than 4 cycles apart (L1)")
    pst = {}
    for c, p in pstream:
        _check(8 <= p <= 15, f"P_STREAM {p}")
        pst[c] = p

    words, bundles = [], []
    counts = collections.Counter()
    m_prev, last_timed, misr = 0, 0, 0
    pair = None
    p_stream = P_STREAM_RESET          # the register, in effect during the current cycle
    p_this = P_STREAM_RESET            # the exponent that schedules the next checkpoint
    next_cp = 1 << P_STREAM_RESET
    c_o = None
    for c in range(e):
        row = rows[c]
        m_next = misr_step(misr, row.q)
        b, kinds = [], []
        if c == 0:
            b += reset_record(design_id) + long_pin(row.m, 0)
            kinds.append("RESET")
        else:
            pr = pin_record(row.m ^ m_prev, row.m, c - last_timed, pair)
            if pr:
                b += pr
                kinds.append("SHORT_PIN" if len(pr) == 1 else "LONG_PIN")
        ev = host.get(c)
        new_pair = pair
        if ev is not None:
            iv = 0 if (b and c > 0) else c - last_timed
            if ev[0] == "op":
                t, a, d = ev[1]
                b += host_op(t, a, d, iv)
                kinds.append("HOST_OP")
            elif ev[0] == "mark":
                b += mark_record(ev[1], iv)
                kinds.append("MARK")
            else:
                b += pair_record(ev[1], iv)
                kinds.append("PAIR")
                new_pair = ev[1]
        cp_here = c == next_cp
        if cp_here:
            b += checkpoint(p_this, p_stream, ((c & M32) >> p_this) & 63, m_next)
            kinds.append("CHECKPOINT")
        if chain is not None:
            chain.begin(c)
            if not chain.accept(len(b)):
                c_o = c            # the closing words enter the FF queue from this cycle on (below)
                break
            chain.end(len(b))
        words += b
        for k in kinds:
            counts[k] += 1
        if b:
            bundles.append((c, len(b), len(pr) if c > 0 else 0))
            last_timed = c
        if cp_here:
            p_this = p_stream
            next_cp = ((c >> p_this) + 1) << p_this
        m_prev = row.m
        pair = new_pair
        if c in pst:
            p_stream = pst[c]
        misr = m_next
    if c_o is not None:
        closing = overflow_record(c_o - last_timed) + forced_checkpoint(misr) + tape_end_record(1, 0)
        counts["OVERFLOW"] += 1
        end_cycle = c_o
    else:
        _check(e - last_timed >= 1, "TAPE_END interval")
        closing = forced_checkpoint(misr) + tape_end_record(0, e - last_timed)
        end_cycle = e
    counts["FORCED_CP"] += 1
    counts["TAPE_END"] += 1
    words += closing
    peak_q_rec = chain.peak_q if chain is not None else None   # peaks while recording, before the closing words
    peak_o_rec = chain.peak_o if chain is not None else None
    if chain is not None:
        # the closing words enter the FF queue as soon as it has room (8.3); no bundle is offered from e on
        pending, c = len(closing), end_cycle
        while pending > 0:
            _check(c < end_cycle + 100000, "closing words never fit the FF queue")
            chain.begin(c)
            k = min(pending, chain.room())
            chain.end(k)
            pending -= k
            c += 1
    # exploration: the densest window of [window] cycles, of all bundle words and of pin-record words only
    # (closing words excluded)
    def densest(k):
        peak, j, acc = 0, 0, 0
        for i in range(len(bundles)):
            acc += bundles[i][k]
            while bundles[i][0] - bundles[j][0] >= window:
                acc -= bundles[j][k]
                j += 1
            peak = max(peak, acc)
        return peak
    peak_win, peak_win_pin = densest(1), densest(2)
    pin_words = counts["SHORT_PIN"] + 2 * counts["LONG_PIN"]
    stats = {
        "words": len(words), "end_cycle": end_cycle, "overflow": c_o,
        "records": dict(counts), "checkpoints": counts["CHECKPOINT"] + counts["FORCED_CP"],
        "scheduled_checkpoints": counts["CHECKPOINT"], "pin_words": pin_words,
        "host_words": 3 * (counts["HOST_OP"] + counts["MARK"]) + 2 * counts["PAIR"],
        "checkpoint_words": 3 * (counts["CHECKPOINT"] + counts["FORCED_CP"]),
        "bundle_max": max((x for _, x, _ in bundles), default=0), "window": window, "peak_window_words": peak_win,
        "peak_window_pin_words": peak_win_pin,
        "peak_ff_queue": chain.peak_q if chain is not None else None,
        "peak_chain": chain.peak_o if chain is not None else None,
        "peak_ff_queue_recording": peak_q_rec, "peak_chain_recording": peak_o_rec,
        "trace_words_sent": len(chain.takes) if chain is not None else None,
    }
    return Result(words, stats)


# ------------------------------------------------------------------------------------------- files and CLI

def read_trace(path):
    period, n, rows = None, None, []
    with open(path) as f:
        for line in f:
            t = line.split()
            if not t or t[0].startswith("#"):
                continue
            if t[0] == "period":
                period = int(t[1])
            elif t[0] == "cycles":
                n = int(t[1])
            else:
                if len(t) != 5 or int(t[0]) != len(rows):
                    raise EncodeError(f"trace line {line.strip()!r}")
                op = None
                if t[3] != "-":
                    ty, a, d = t[3].split(".")
                    op = (int(ty), int(a, 16), int(d, 16))
                rows.append(Row(int(t[1], 16), int(t[2], 16), op, int(t[4], 16)))
    if period is None or n != len(rows):
        raise EncodeError(f"{path}: no period line, or cycles {n} != {len(rows)} cycle lines")
    return period, rows


def _cycle_pair(s, conv):
    c, v = s.split(":", 1)
    return int(c, 0), conv(v)


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("trace")
    ap.add_argument("out")
    ap.add_argument("--design-id", required=True)
    ap.add_argument("--close", type=int)
    ap.add_argument("--chain")
    ap.add_argument("--pair", action="append", default=[])
    ap.add_argument("--mark", action="append", default=[])
    ap.add_argument("--pstream", action="append", default=[])
    ap.add_argument("--stats")
    ap.add_argument("--window", type=int, default=4096)
    a = ap.parse_args(argv)
    try:
        period, rows = read_trace(a.trace)
        chain = None
        if a.chain:
            f = a.chain.split(",")
            tr_on = 0 if len(f) < 4 else (None if f[3] == "off" else int(f[3]))
            chain = Chain(int(f[0]), int(f[1]), int(f[2]) if len(f) > 2 else 512, tr_on)
        pairs = [_cycle_pair(s, lambda v: None if v == "off" else tuple(int(x) for x in v.split(","))) for s in a.pair]
        marks = [_cycle_pair(s, lambda v: int(v, 0)) for s in a.mark]
        pst = [_cycle_pair(s, int) for s in a.pstream]
        r = encode(rows, int(a.design_id, 0), close=a.close, chain=chain, pairs=pairs, marks=marks, pstream=pst,
                   window=a.window)
    except (EncodeError, OSError, ValueError) as ex:
        print(f"encode.py: {ex}", file=sys.stderr)
        return 1
    with open(a.out, "w") as f:
        f.write("".join(f"{w:04X}\n" for w in r.words))
    st = dict(r.stats)
    st["period_ns"] = period
    st["chain"] = a.chain
    st["cycles_in_trace"] = len(rows)
    if a.stats:
        with open(a.stats, "w") as f:
            json.dump(st, f, indent=1, sort_keys=True)
    print(f"encode.py: {a.trace} -> {a.out}: {len(r.words)} words, {st['checkpoints']} checkpoints, "
          f"end cycle {st['end_cycle']}, overflow {st['overflow']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

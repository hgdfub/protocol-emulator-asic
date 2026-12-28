#!/usr/bin/env python3
"""W11-JUDGE-C3 CAN transmit node: the bus view, the bench's bit-level receiver and the spec-derived checks
(docs/plans/w11/judge-c3/PROFILE.md 2.3-2.5, 2.7, 2.10). Written from Bosch CAN Specification 2.0 Part A
(raw/can20-excerpt.txt, 'CAN Lnn'); no firmware was read. Standard library plus test/judges/vcd1.py.

View (pad uio[0], open drain, PROFILE 2.2): chip = 0 while the chip pulls (uio_oe_0 = 1 and uio_out_0 = 0), ext = the
outer level (0 while the bench's receiver pulls), bus = chip AND ext (the wired line), drive1 = 1 while the chip
drives 1 (uio_oe_0 = 1 and uio_out_0 = 1: never allowed on the wired-AND line).

Rx is the receiver of PROFILE 2.4, one frame at a time: hard synchronisation at the START OF FRAME edge (CAN L489),
one sample per bit at 75 %, resynchronisation of at most 1 tq at the first recessive-to-dominant edge after a
recessive sample (CAN L457, L491-L496), destuffing (CAN L261-L266), the CRC of CAN L131-L142. The cocotb peer
(can_peer.CanRx) steps the same class in simulation time; scan() steps it over the dump. A falling edge counts as a
START OF FRAME only after cs.IDLE_BITS recessive bit times (the receiver is otherwise still in the frame end).

check(): columns seq, tim, drv (PROFILE 2.10), the harness findings (the receiver's own pulls at their places), info.
Every bound carries the 1-ns measuring tolerance of PROFILE 1 (cu.TOL)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(HERE, ".."))
import c3util as cu  # noqa: E402
import can_spec as cs  # noqa: E402
import vcd1  # noqa: E402

PAD = 0
NEG = -10**18


def view(pw):
    oe, out, ext = pw.changes(f"uio_oe_{PAD}"), pw.changes(f"uio_out_{PAD}"), pw.changes(f"uio_in_{PAD}")
    chip = cu.combine([oe, out], lambda o, v: 0 if (o and not v) else 1)
    bus = cu.combine([chip, ext], lambda c, e: c & e)
    drive1 = cu.combine([oe, out], lambda o, v: 1 if (o and v) else 0)
    return vcd1.Wave({"bus": bus, "chip": chip, "ext": ext, "drive1": drive1}, pw.end_time)


class Rx:
    """one frame from its START OF FRAME edge at t_sof; times in ns"""

    def __init__(self, bit, tq, t_sof):
        self.bit, self.tq, self.t_sof = bit, tq, t_sof
        self.b = t_sof                 # start of the bit that is sampled next
        self.i = 0                     # its index in the stuffed stream
        self.wire, self.marks, self.raw, self.bounds = [], [], [], []
        self.run_v, self.run_n = None, 0
        self.need = None               # destuffed bits SOF .. CRC, known after the DLC
        self.state = "body"            # body -> [tailstuff] -> crcdel -> done | error
        self.err = None
        self.last, self.resynced = None, False
        self.falls = []                # (bit index, time, deviation from the boundary) of the edges used
        self.crc_del = None

    def t_sample(self):
        return self.b + self.bit * cs.SAMPLE[0] // cs.SAMPLE[1]

    def fall(self, t):
        """a recessive-to-dominant edge of the bus that is not the receiver's own pull; returns the deviation from the
        boundary if the edge is used for resynchronisation (the first one after a recessive sample), else None"""
        if self.state in ("done", "error") or self.last != 1 or self.resynced:
            return None
        d = t - self.b
        self.b += max(-self.tq, min(self.tq, d))
        self.resynced = True
        self.falls.append((self.i, t, d))
        return d

    def sample(self, v):
        """the bus value at t_sample(); returns the state"""
        if self.state in ("done", "error"):
            return self.state
        self.bounds.append(self.b)
        i = self.i
        self.b += self.bit
        self.i += 1
        self.last, self.resynced = v, False
        if self.state == "crcdel":
            self.crc_del = v
            self.state = "done"
            return self.state
        if self.run_n == 5:                       # a stuff bit is due
            if v == self.run_v:
                self.err = f"stuff error: six equal bits at wire bit {i}"
                self.state = "error"
                return self.state
            self.wire.append(v)
            self.marks.append(True)
            self.run_v, self.run_n = v, 1
            if self.state == "tailstuff":
                self.state = "crcdel"
            return self.state
        self.wire.append(v)
        self.marks.append(False)
        self.raw.append(v)
        self.run_n = self.run_n + 1 if v == self.run_v else 1
        self.run_v = v
        n = len(self.raw)
        if n == 1 and v != 0:
            self.err = "START OF FRAME not dominant at the sample point"
            self.state = "error"
        elif n == 19:
            if self.raw[13]:
                self.err = "r1 (IDE) recessive: not a standard frame"
                self.state = "error"
            else:
                self.need = 19 + (0 if self.raw[12] else 8 * min(self.dlc(), 8)) + 15
        elif self.need is not None and n == self.need:
            self.state = "tailstuff" if self.run_n == 5 else "crcdel"
        return self.state

    # fields (valid once 19 destuffed bits are in)
    def _int(self, a, b):
        v = 0
        for x in self.raw[a:b]:
            v = (v << 1) | x
        return v

    def ident(self):
        return self._int(1, 12)

    def dlc(self):
        return self._int(15, 19)

    def data(self):
        n = (self.need - 34) // 8 if self.need else 0
        return [self._int(19 + 8 * k, 27 + 8 * k) for k in range(n)]

    def crc_rx(self):
        return self._int(self.need - 15, self.need)

    def crc_calc(self):
        return cs.crc15(self.raw[:self.need - 15])

    def slot(self):
        """start of the ACK slot (after state done)"""
        return self.b

    def why_invalid(self):
        """None if a receiver acknowledges this frame, else the reason (PROFILE 2.7)"""
        if self.state != "done":
            return self.err or "frame not complete"
        if self.raw[12]:
            return "RTR recessive: not a data frame"
        if self.dlc() > 8:
            return f"DLC {self.dlc()}"
        if self.crc_rx() != self.crc_calc():
            return f"CRC error: 0x{self.crc_rx():04X} on the bus, 0x{self.crc_calc():04X} computed"
        if self.crc_del != 1:
            return "CRC DELIMITER dominant"
        return None

    def text(self):
        if len(self.raw) < 19 or self.need is None or len(self.raw) < self.need:
            return f"{len(self.wire)} wire bits {''.join(map(str, self.wire[:40]))}"
        return (f"ID 0x{self.ident():03X} DLC {self.dlc()} data {''.join(f'{b:02X}' for b in self.data()) or '-'} "
                f"CRC 0x{self.crc_rx():04X}")


def _rise_before(ch, t):
    """time of the last change to 1 before t, NEG if the signal is 1 since the start"""
    r = NEG
    for i, (tc, v) in enumerate(ch):
        if tc >= t:
            break
        if v == 1 and i > 0:
            r = tc
    return r


def scan(bw, bit, tq, t_listen=0):
    """the frames the bench receiver takes from the dump: [{'t_sof', 'rx' (Rx), 'end' (the ACK slot start, or the
    sample time at which it gave up)}]; the receiver listens from t_listen (peer time 0) on"""
    bus, ext, end = bw.changes("bus"), bw.changes("ext"), bw.end_time
    falls = cu.edges(bus, 0)
    frames, t_skip = [], t_listen
    for e in falls:
        if e < t_skip:
            continue
        if e - _rise_before(bus, e) < cs.IDLE_BITS * bit:
            continue
        rx = Rx(bit, tq, e)
        t_prev = e
        while rx.state not in ("done", "error"):
            ts = rx.t_sample()
            for f in falls:
                if f <= t_prev:
                    continue
                if f >= ts:
                    break
                if cu.at(ext, f) == 1 and rx.fall(f) is not None:
                    ts = rx.t_sample()
            if ts > end:
                rx.err, rx.state = "the dump ends inside the frame", "error"
                break
            rx.sample(cu.at(bus, ts))
            t_prev = ts
        frames.append({"t_sof": e, "rx": rx, "end": rx.slot() if rx.state == "done" else t_prev})
        t_skip = frames[-1]["end"]
    return frames


def peer_pulls(row, frames):
    """the receiver's pulls PROFILE 2.7 asks for: per received frame, by its number, the row's option if the frame is
    valid, nothing if not; [(t0, t1, what)]"""
    out, bit = [], row["bit"]
    for k, fr in enumerate(frames):
        rx = fr["rx"]
        if rx.state != "done" or rx.why_invalid():
            continue
        opt = row["frames"][k] if k < len(row["frames"]) else {"ack": "ack", "eflag": False}
        s = rx.slot()
        p = cs.ACK_PULL[opt["ack"]]
        if p:
            out.append((s + p[0] * bit // 100, s + p[1] * bit // 100, f"frame {k} {opt['ack']}"))
        if opt["eflag"]:
            out.append((s + cs.EFLAG_PULL[0] * bit // 100, s + cs.EFLAG_PULL[1] * bit // 100, f"frame {k} eflag"))
    return out


def _first_diff(a, b):
    return next((i for i in range(min(len(a), len(b))) if a[i] != b[i]), min(len(a), len(b)))


def _where(e, i):
    """name of wire bit i of the expected frame e"""
    if i >= len(e["wire"]):
        return "behind the CRC sequence"
    if e["is_stuff"][i]:
        return "a stuff bit"
    n = sum(1 for x in e["is_stuff"][:i] if not x)
    last = 18 + 8 * e["dlc"]
    if n == 0:
        return "START OF FRAME"
    if n <= 11:
        return f"identifier bit ID-{11 - n}"
    if n <= 14:
        return ("RTR", "r1", "r0")[n - 12]
    if n <= 18:
        return f"DLC{18 - n}"
    if n <= last:
        return f"data byte {(n - 19) // 8} bit {7 - (n - 19) % 8}"
    return f"CRC bit {14 - (n - last - 1)}"


def check(bw, pw, row, t_listen=0):
    bit, tq, tol = row["bit"], row["tq"], cu.TOL
    exp = cs.expect(row)["frames"]
    bus, chip, ext, end = bw.changes("bus"), bw.changes("chip"), bw.changes("ext"), bw.end_time
    seq, tim, drv, har = [], [], [], []
    frames = scan(bw, bit, tq, t_listen)
    cpull = cu.intervals(chip, end, 0)
    min_gap = (1 + cs.EOF_BITS + cs.IFS_BITS) * bit - tq          # 11 bit times - 1 tq (T6, T8)
    info = {"frames": len(frames), "expected": len(exp), "gap_bits": [], "bit_ns": [], "dev_max_ns": 0, "acks": ""}

    # ---- the receiver's own drive (harness)
    want = sorted(peer_pulls(row, frames))
    got = cu.intervals(ext, end, 0)
    if len(want) != len(got):
        har.append(f"the receiver pulled {len(got)} times {got[:6]}, PROFILE 2.7 asks for {len(want)}: {want[:6]}")
    else:
        for (a, b, w), (g0, g1) in zip(want, got):
            if abs(g0 - a) > tq + tol or abs(g1 - b) > tq + tol:
                har.append(f"the receiver's pull for {w} is at {g0}..{g1} ns, its place is {a}..{b} ns (1 tq = {tq} ns)")

    # ---- frame by frame
    ref_prev = None
    for k, fr in enumerate(frames):
        rx, t0 = fr["rx"], fr["t_sof"]
        e = exp[k] if k < len(exp) else None
        name = f"frame {k}" + (f" ({e['id']:03X})" if e else "")
        if k:
            info["gap_bits"].append(round((t0 - ref_prev[0]) / bit, 3) if ref_prev else None)
        if ref_prev is not None:
            gap = t0 - ref_prev[0]
            if gap < min_gap - tol:
                tim.append(f"{name}: START OF FRAME {gap} ns ({gap / bit:.2f} bit times) after {ref_prev[1]}; "
                           f"11 bit times - 1 tq = {min_gap} ns is the minimum (T6/T8)")
        ref_prev = None
        if e is None:
            seq.append(f"frame {k} on the bus ({rx.text()}): the row has {len(exp)} frames")
        # body: the bit grid (T4)
        body_end = fr["end"] - bit if rx.state == "done" else fr["end"]
        for i, t, d in rx.falls:
            info["dev_max_ns"] = max(info["dev_max_ns"], abs(d))
            if abs(d) > tq + tol:
                tim.append(f"{name}: falling edge at {t} ns is {d:+d} ns off the bit grid at wire bit {i} (1 tq = {tq} ns)")
        used = {t for _, t, _ in rx.falls} | {t0}
        for j, (t, v) in enumerate(chip):
            if j == 0 or t <= t0 or t > body_end + tq + tol or t in used:
                continue
            d = min((t - b for b in rx.bounds + [rx.b]), key=abs)
            info["dev_max_ns"] = max(info["dev_max_ns"], abs(d))
            if abs(d) > tq + tol:
                tim.append(f"{name}: {'rising' if v else 'falling'} edge at {t} ns is {d:+d} ns off the bit grid "
                           f"(1 tq = {tq} ns)")
        if rx.falls:
            i, t, _ = rx.falls[-1]
            info["bit_ns"].append(round((t - t0) / i, 2))
            if abs(t - t0 - i * bit) * 1000 > 5 * i * bit + 1000 * tol:
                tim.append(f"{name}: mean bit time {(t - t0) / i:.2f} ns over {i} bits, nominal {bit} ns +-0.5 % (T4)")
        if rx.state != "done":
            seq.append(f"{name}: {rx.err}; received {rx.text()}")
            info["acks"] += "x"
            continue
        # content
        if e is not None and rx.wire != e["wire"]:
            i = _first_diff(rx.wire, e["wire"])
            bad = rx.why_invalid()
            seq.append(f"{name}: on the bus {rx.text()}" + (f" ({bad})" if bad else "")
                       + f"; expected ID 0x{e['id']:03X} DLC {e['dlc']} data "
                       f"{''.join(f'{b:02X}' for b in e['data']) or '-'} CRC 0x{e['crc']:04X}; first difference at wire "
                       f"bit {i} ({_where(e, i)})")
        elif rx.why_invalid():
            seq.append(f"{name}: {rx.why_invalid()}")
        # CRC delimiter and ACK slot: the chip sends recessive (T5)
        slot = fr["end"]
        slot_end = slot + bit
        for a, b in cpull:
            lo, hi = max(a, slot - bit + tq + tol), min(b, slot_end - tq - tol)
            if hi > lo and a < slot_end - bit // 2:
                drv.append(f"{name}: the chip pulls from {a} to {b} ns, inside the CRC DELIMITER / ACK SLOT "
                           f"({slot - bit}..{slot_end} ns) (T5)")
                if b > slot_end + tq + tol:
                    seq.append(f"{name}: the chip pulls from {a} to {b} ns, through the ACK SLOT and beyond: an error "
                               f"flag before the bit after the ACK SLOT (a frame one bit short, for instance without "
                               f"the stuff bit behind the last CRC bit)")
        lo = slot + -(-bit * cs.SP_LO[0] // cs.SP_LO[1])
        hi = slot + bit * cs.SP_HI[0] // cs.SP_HI[1]
        lv = {cu.at(ext, lo)} | {v for t, v in ext if lo < t <= hi}     # the receiver's drive: only it can acknowledge
        acked = True if lv == {0} else False if lv == {1} else None
        if acked is None:
            seq.append(f"{name}: the receiver's ACK is neither dominant nor recessive over the sample-point range "
                       f"{lo}..{hi} ns")
            acked = cu.at(ext, slot + bit * cs.SAMPLE[0] // cs.SAMPLE[1]) == 0
        info["acks"] += "A" if acked else "N"
        # the frame end: chip pulls from the middle of the ACK slot until the next frame the receiver takes
        t_next = frames[k + 1]["t_sof"] if k + 1 < len(frames) else end + 1
        tail = [(a, b) for a, b in cpull if slot_end - bit // 2 <= a < t_next]
        if acked:
            ref_prev = (slot_end, "the ACK SLOT")
            for a, b in tail:
                g = a - slot_end
                seq.append(f"{name}: acknowledged, but the chip pulls from {a} to {b} ns ({g / bit:.2f} bit times after "
                           f"the ACK SLOT, for {(b - a) / bit:.2f}): an error flag, or a frame inside END OF FRAME / "
                           f"INTERMISSION that no receiver takes")
                tim.append(f"{name}: chip pull {g} ns after the ACK SLOT; no pull for 11 bit times - 1 tq = "
                           f"{min_gap} ns (T6)")
                drv.append(f"{name}: the chip pulls from {a} to {b} ns in ACK DELIMITER / END OF FRAME / INTERMISSION (T5)")
        else:
            if not tail:
                seq.append(f"{name}: no ACK, but no error flag follows (T7)")
                continue
            a, b = tail[0]
            if abs(a - slot_end) > tq + tol:
                tim.append(f"{name}: the error flag starts at {a} ns, {a - slot_end:+d} ns from the start of the bit "
                           f"after the ACK SLOT (1 tq = {tq} ns) (T7)")
            if abs(b - a - cs.FLAG_BITS * bit) > tq + tol:
                tim.append(f"{name}: the error flag lasts {b - a} ns ({(b - a) / bit:.2f} bit times); 6 bit times "
                           f"+-1 tq (T7)")
            r = b if cu.at(bus, b) == 1 else next((t for t, v in bus if t > b and v == 1), end)
            ref_prev = (r, "the bus went recessive behind the error flag")
            for a2, b2 in tail[1:]:
                tim.append(f"{name}: chip pull at {a2} ns, {(a2 - r) / bit:.2f} bit times after the bus went recessive "
                           f"behind the error flag; 11 bit times - 1 tq required (T8)")
                drv.append(f"{name}: the chip pulls from {a2} to {b2} ns in the error delimiter / INTERMISSION (T5)")
    if len(frames) < len(exp):
        miss = ", ".join(f"{e['id']:03X}" for e in exp[len(frames):])
        seq.append(f"{len(frames)} of {len(exp)} frames on the bus; missing: {miss}")
    # chip pulls before the first frame the receiver takes (it was not in bus idle, or never saw a frame)
    first = frames[0]["t_sof"] if frames else end + 1
    for a, b in cpull:
        if a < first:
            seq.append(f"the chip pulls from {a} to {b} ns outside any frame (T9)")
            drv.append(f"the chip pulls from {a} to {b} ns outside any frame (T9)")
    # ---- pads
    d1 = cu.intervals(bw.changes("drive1"), end, 1)
    if d1:
        drv.append(f"the chip drives 1 on the open-drain bus from {d1[0][0]} to {d1[0][1]} ns ({len(d1)} times)")
    drv += cu.quiet_findings(pw, [j for j in range(8) if j != PAD])
    for lst in (seq, tim, drv, har):
        del lst[12:]
    return {"seq": seq, "tim": tim, "drv": drv, "harness": har, "info": info}

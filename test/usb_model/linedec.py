#!/usr/bin/env python3
"""Packets on a low-speed USB judge view (author code, standard library). Used by the transcript check and as
the bit source of the independent CRC check; sigrok decodes the same view separately (sigrokrun.py).

Judge view as test/judges/usb_line.py: usb_dp, usb_dm (bus level at the pins), usb_dp__oe, usb_dm__oe (the chip's
drive). Low speed: J = (0, 1), K = (1, 0), SE0 = (0, 0).

packets(wave, bit_ns) -> list of dicts, in time order, one per packet on the bus:
  t0       time of the first non-J state (SOP: the first K; for a keep-alive, the SE0)
  se0      time of the first SE0 at the packet's end (None if there is none)
  eop      time of the SE0 -> J at the packet's end (None if the run ends first)
  end      end of the packet: the device's release (both __oe back to 0) for a device packet, else eop
  driver   'd' if the chip drives the first state (either __oe = 1), else 'h'
  kind     'packet' (has a K) or 'keepalive' (SE0 then J, no K)
  bits     NRZI-decoded bits from the SOP to the SE0, each J/K run of length L counted as round(L / bit_ns)
           bits (unambiguous for runs <= 7 bits at +/-1.5 %); stuff bits included
  data     the bits with stuff bits removed (a 0 after six 1s; the run count starts in SYNC, USB 2.0 7.1.9)
  stuff_err  a 1 where a stuff bit was due
  sync_ok  data[0:8] == '00000001'
  pid      the PID byte (data[8:16], LSB first) or None; pid_ok: check field = complement of the type field
  name     PID name (OUT IN SOF SETUP DATA0 DATA1 DATA2 MDATA ACK NAK STALL NYET PRE SPLIT PING RESERVED)
  payload  data class: the bytes between the PID and the last 16 bits; crc_bits: the last 16 (data class) or
           5 (token class) bits; field_bits: the token's 11 bits
  mixed    True if the driver changes inside the packet
"""

STATES = {(0, 1): "J", (1, 0): "K", (0, 0): "0", (1, 1): "SE1"}
PID_NAMES = {0xE1: "OUT", 0x69: "IN", 0xA5: "SOF", 0x2D: "SETUP", 0xC3: "DATA0", 0x4B: "DATA1", 0x87: "DATA2",
             0x0F: "MDATA", 0xD2: "ACK", 0x5A: "NAK", 0x1E: "STALL", 0x96: "NYET", 0x3C: "PRE", 0x78: "SPLIT",
             0xB4: "PING", 0xF0: "RESERVED"}


def segments(wave):
    names = ("usb_dp", "usb_dm", "usb_dp__oe", "usb_dm__oe")
    times = sorted({t for n in names for t, _ in wave.changes(n)})
    segs = []
    for t in times:
        st = STATES[(wave.value_at("usb_dp", t), wave.value_at("usb_dm", t))]
        drv = "d" if (wave.value_at("usb_dp__oe", t) or wave.value_at("usb_dm__oe", t)) else "h"
        if segs and segs[-1][2] == st and segs[-1][3] == drv:
            continue
        if segs:
            segs[-1][1] = t
        segs.append([t, None, st, drv])
    if segs:
        segs[-1][1] = max(wave.end_time, segs[-1][0])
    return [tuple(s) for s in segs]


def destuff(bits):
    out, ones, err, i = [], 0, False, 0
    while i < len(bits):
        b = bits[i]
        if ones == 6:
            if b == "1":
                err = True
            ones = 0
            i += 1
            continue
        out.append(b)
        ones = ones + 1 if b == "1" else 0
        i += 1
    if ones == 6:   # six 1s right before the EOP: their stuff bit is still due (USB 2.0 7.1.9)
        err = True
    return "".join(out), err


def _lsb(bits):
    return int(bits[::-1], 2)


def _fields(p):
    d = p["data"]
    p["sync_ok"] = d[:8] == "00000001"
    p["pid"] = p["name"] = None
    p["pid_ok"] = False
    p["payload"], p["crc_bits"], p["field_bits"] = [], "", ""
    if len(d) < 16:
        return
    pid = _lsb(d[8:16])
    p["pid"], p["pid_ok"] = pid, (pid & 0xF) == (~pid >> 4) & 0xF
    p["name"] = PID_NAMES.get(pid, f"PID 0x{pid:02X}")
    rest = d[16:]
    cls = pid & 3
    if cls == 3 and len(rest) >= 16 and (len(rest) - 16) % 8 == 0:
        body = rest[:-16]
        p["payload"] = [_lsb(body[k:k + 8]) for k in range(0, len(body), 8)]
        p["crc_bits"] = rest[-16:]
    elif cls == 1 and len(rest) == 16:
        p["field_bits"], p["crc_bits"] = rest[:11], rest[11:]
    p["rest"] = rest


def packets(wave, bit_ns):
    segs = segments(wave)
    out, i = [], 0
    while i < len(segs):
        t0, t1, st, drv = segs[i]
        if st == "J":
            i += 1
            continue
        p = {"t0": t0, "eop": None, "end": None, "driver": drv, "kind": "packet" if st == "K" else "keepalive",
             "mixed": False}
        syms, prev, j = [], "J", i
        while j < len(segs) and segs[j][2] in ("J", "K") and not (segs[j][2] == "J" and j > i and
                                                                   segs[j][1] - segs[j][0] > 8 * bit_ns):
            # a J longer than 7 bits ends the packet without an EOP (idle); the stuffing rule forbids it inside
            a, b, s, dv = segs[j]
            syms.append(s * max(1, round((b - a) / bit_ns)))
            p["mixed"] |= dv != drv
            j += 1
        bits = []
        for s in "".join(syms):
            bits.append("1" if s == prev else "0")   # NRZI: 0 = transition (USB 2.0 7.1.8)
            prev = s
        bits = "".join(bits)
        k = j
        while k < len(segs) and segs[k][2] not in ("J", "K"):
            p["mixed"] |= segs[k][3] != drv
            k += 1
        p["se0"] = segs[j][0] if k > j else None
        if k > j and k < len(segs) and segs[k][2] == "J":
            p["eop"] = segs[k][0]
            if drv == "d":
                m = k
                while m < len(segs) and segs[m][3] == "d":
                    m += 1
                p["end"] = segs[m][0] if m < len(segs) else segs[-1][1]
            else:
                p["end"] = p["eop"]
        p["se0_states"] = "".join(s[2] for s in segs[j:k])
        p["bits"] = bits
        p["data"], p["stuff_err"] = destuff(bits)
        if p["kind"] == "packet":
            _fields(p)
        out.append(p)
        i = k
    return out

#!/usr/bin/env python3
"""W11-J SMBus+PEC judge: the spec part (role 寅; docs/plans/w11/judge-smbus/PROFILE.md). Standard library only.

spec_ref: SMBus Specification 3.3.1 (20 Oct 2024; sha256 9049e11b...09c2): Table 2 (L819-846), §5.2 (L1390-1393,
L1522-1556), §5.3.3 (L1689-1749), §6.4 (L2010-2097), §6.5.4 Fig. 25-28, §6.5.5 Fig. 29-32 (L2183-2283); r2: §2.4
REPEATED START (L414-418), §6.5.3 Fig. 23/24 (L2163-2182), §6.4.1 L2026-2027 (with or without PEC); line numbers of
docs/plans/w11/judge-smbus/raw/smbus-3.3.1-excerpt-judge.txt. CRC catalogue CRC-8/SMBUS (raw/crc-catalogue.txt).

  T2                 the 100 kHz class values of Table 2 the judge uses (ns)
  crc8(data)         the PEC: CRC-8, C(x) = x^8 + x^2 + x + 1, MSB first, init 0, no final XOR (PROFILE §4, Q-J2)
  is_word(cmd)       the project's command rule: c[7] = 1 is a word command (PROFILE §1)
  parse_row(line)    'KEY PLAN TXN... [--addr HH] [--ab A|B] [--want pass|red:COL] [--ref-target]' -> dict
  messages(row)      the peer's messages: kind, address, command, data, has_pec, the master bytes it sends (PEC
                     included, with the row's XOR and the B flip), the correct PEC, the bytes a read returns, segs
                     (per START / Sr: the bytes the peer sends, then how many it reads)
  expect(row)        the expected outcome from PROFILE §3/§5: per message the decoded token sequence, the chip's
                     SMBDAT pull at every clock (1 = pulls), the RX records; all messages' tokens and RX records;
                     rx_gap: None, or the index in rx at which the records of a write after Sr (srw, PROFILE §3.2,
                     not judged) would stand
Transactions (PROFILE §9): wb, ww, rb, rw (r1; with PEC, a write may add :pec^XX), the same with :nopec (r2), rcv
(Receive Byte, :nopec optional), srw (S addr+W cmd Sr addr+W P; at most one per row), idle.
"""
import re

# Table 2, 100 kHz class (L823-846): ns
T2 = {
    "period_min": 10_000,     # fSMB max 100 kHz (L823)
    "buf": 4_700,             # tBUF min (L824)
    "hd_sta": 4_000,          # tHD:STA min (L825)
    "su_sta": 4_700,          # tSU:STA min (L827)
    "su_sto": 4_000,          # tSU:STO min (L828)
    "hd_dat": 0,              # tHD:DAT min (L829)
    "su_dat": 250,            # tSU:DAT min (L830)
    "low": 4_700,             # tLOW min (L832)
    "high": 4_000,            # tHIGH min (L833)
    "high_max": 50_000,       # tHIGH max (L833)
    "text": 25_000_000,       # tLOW:TEXT max (L843, Note 5 L877-880)
    "tf": 300,                # tF max (L845)
}
# derived bounds (PROFILE §6)
VALID_MAX = T2["low"] - T2["su_dat"]      # 4450 ns: data valid / stretch start after an SCL fall (§5.3.3 L1725-1726)
HOLD_MIN = T2["tf"]                       # 300 ns: Note 2 (L858-860) with tF max; UM10204 Table 10 note [3]

KINDS = ("wb", "ww", "rb", "rw", "rcv", "srw")


def crc8(data):
    c = 0
    for b in data:
        c ^= b & 0xFF
        for _ in range(8):
            c = ((c << 1) ^ 0x07) & 0xFF if c & 0x80 else (c << 1) & 0xFF
    return c


def is_word(cmd):
    return bool(cmd & 0x80)


def _hex(s, what, hi=0xFF):
    if not re.fullmatch(r"[0-9A-Fa-f]{1,2}", s or ""):
        raise ValueError(f"{what}: not a hex byte: {s!r}")
    v = int(s, 16)
    if v > hi:
        raise ValueError(f"{what}: 0x{v:02X} > 0x{hi:02X}")
    return v


def parse_txn(s):
    """one transaction token -> dict (kind, addr, cmd, data, pec_xor, has_pec) or {'kind': 'idle', 'ns': N}"""
    if s.startswith("idle:"):
        if not re.fullmatch(r"idle:\d+", s):
            raise ValueError(f"bad idle {s!r}")
        return {"kind": "idle", "ns": int(s[5:])}
    kind, _, rest = s.partition(":")
    if kind not in KINDS:
        raise ValueError(f"unknown transaction {s!r}")
    has_pec = True
    if rest.endswith(":nopec") and kind != "srw":
        rest, has_pec = rest[:-len(":nopec")], False
    if kind == "srw":
        f = rest.split(":")
        if len(f) != 2:
            raise ValueError(f"srw {s!r}: srw:ADDR:CMD expected")
        return {"kind": kind, "addr": _hex(f[0], s, 0x7F), "cmd": _hex(f[1], s), "data": [], "pec_xor": 0,
                "has_pec": None}
    if kind == "rcv":
        a, eqs, tail = rest.partition("=")
        if not eqs or ":" in a or ":" in tail or "," in tail:
            raise ValueError(f"rcv {s!r}: rcv:ADDR=DATA[:nopec] expected")
        return {"kind": kind, "addr": _hex(a, s, 0x7F), "cmd": None, "data": [_hex(tail, s)], "pec_xor": 0,
                "has_pec": has_pec}
    if kind in ("rb", "rw"):
        head, eqs, tail = rest.partition("=")
        f = head.split(":")
        if not eqs or len(f) != 2:
            raise ValueError(f"read {s!r}: ADDR:CMD=DATA expected")
        data = [_hex(x, s) for x in tail.split(",")]
        pec_xor = 0
    else:
        f = rest.split(":")
        pec_xor = 0
        if f and f[-1].startswith("pec^"):
            if not has_pec:
                raise ValueError(f"{s!r}: a PEC XOR on a write without PEC")
            pec_xor = _hex(f.pop()[4:], s)
        data = [_hex(x, s) for x in f[2:]]
        f = f[:2]
        if len(f) != 2:
            raise ValueError(f"write {s!r}: ADDR:CMD:DATA expected")
    addr, cmd = _hex(f[0], s, 0x7F), _hex(f[1], s)
    n = 2 if kind in ("ww", "rw") else 1
    if is_word(cmd) != (n == 2):
        raise ValueError(f"{s!r}: command 0x{cmd:02X} is a {'word' if is_word(cmd) else 'byte'} command (c[7])")
    if len(data) != n:
        raise ValueError(f"{s!r}: {len(data)} data bytes, {n} expected")
    return {"kind": kind, "addr": addr, "cmd": cmd, "data": data, "pec_xor": pec_xor, "has_pec": has_pec}


def parse_row(line):
    t = line.split("#", 1)[0].split()
    if len(t) < 3:
        raise ValueError(f"row {line!r}: KEY PLAN TXN... expected")
    r = {"key": t[0], "plan": t[1], "txns": [], "addr": 0x2A, "ab": None, "want": "pass", "ref_target": False,
         "line": " ".join(t)}
    i = 2
    while i < len(t):
        a = t[i]
        if a == "--addr":
            r["addr"] = _hex(t[i + 1], "--addr", 0x7F)
            i += 2
        elif a == "--ab":
            if t[i + 1] not in ("A", "B"):
                raise ValueError(f"--ab {t[i + 1]!r}")
            r["ab"] = t[i + 1]
            i += 2
        elif a == "--want":
            w = t[i + 1]
            if w != "pass" and not re.fullmatch(r"red:[a-z]+", w):
                raise ValueError(f"--want {w!r}")
            r["want"] = w
            i += 2
        elif a == "--ref-target":
            r["ref_target"] = True
            i += 1
        elif a.startswith("--"):
            raise ValueError(f"unknown option {a!r}")
        else:
            r["txns"].append(parse_txn(a))
            i += 1
    msgs = [x for x in r["txns"] if x["kind"] != "idle"]
    if not msgs:
        raise ValueError(f"row {t[0]}: no message")
    if r["ab"] is not None:
        writes = [x for x in msgs if x["kind"] in ("wb", "ww") and x["has_pec"]]
        if len(writes) != 1 or len(msgs) != 1:
            raise ValueError(f"row {t[0]}: an A/B row has exactly one message, a write with PEC")
    if sum(1 for x in msgs if x["kind"] == "srw") > 1:
        raise ValueError(f"row {t[0]}: at most one srw per row")
    return r


def messages(row):
    out = []
    for x in row["txns"]:
        if x["kind"] == "idle":
            continue
        a = x["addr"]
        aw, ar = a << 1, (a << 1) | 1
        m = dict(x, to_chip=(a == row["addr"]))
        if x["kind"] in ("wb", "ww"):
            body = [aw, x["cmd"]] + list(x["data"])
            m["pec"] = crc8(body)
            if x["has_pec"]:
                xor = x["pec_xor"] ^ (0x01 if row.get("ab") == "B" else 0)
                m["master"] = body + [m["pec"] ^ xor]
                m["pec_ok"] = xor == 0
            else:
                m["master"] = body
                m["pec_ok"] = None
            m["segs"] = [{"send": list(m["master"]), "read": 0}]
        elif x["kind"] in ("rb", "rw"):
            m["pec"] = crc8([aw, x["cmd"], ar] + list(x["data"]))
            m["master"] = [aw, x["cmd"], ar]
            m["read"] = list(x["data"]) + ([m["pec"]] if x["has_pec"] else [])
            m["pec_ok"] = None
            m["segs"] = [{"send": [aw, x["cmd"]], "read": 0}, {"send": [ar], "read": len(m["read"])}]
        elif x["kind"] == "rcv":
            m["pec"] = crc8([ar] + list(x["data"]))
            m["master"] = [ar]
            m["read"] = list(x["data"]) + ([m["pec"]] if x["has_pec"] else [])
            m["pec_ok"] = None
            m["segs"] = [{"send": [ar], "read": len(m["read"])}]
        else:                                                   # srw (PROFILE §3.2)
            m["pec"] = None
            m["master"] = [aw, x["cmd"], aw]
            m["pec_ok"] = None
            m["segs"] = [{"send": [aw, x["cmd"]], "read": 0}, {"send": [aw], "read": 0}]
        out.append(m)
    return out


def _bits(b):
    return [(b >> (7 - i)) & 1 for i in range(8)]


def expect(row):
    """PROFILE §3/§5 for each message. chip_bits: one list per segment (START..Sr, Sr..STOP), one entry per clock
    (8 data clocks then the ACK clock per byte): 1 = the chip pulls SMBDAT through that clock's high phase. The chip
    ACKs every byte the peer sends to it except a wrong PEC (NACK, Q-SV2 (a)); it sends the read bytes, the peer
    ACKs all but the last of the message and NACKs that one; a message to another address: NACK, then STOP."""
    msgs, toks, rx, gap = [], [], [], None
    for m in messages(row):
        a = m["addr"]
        if not m["to_chip"]:
            first = m["segs"][0]["send"][0]
            at = f"{'AR' if first & 1 else 'AW'}:{a:02X}"
            e = {"tokens": ["S", at, "N", "P"], "chip_bits": [[0] * 9], "rx": [], "read": []}
        else:
            t, segbits = [], []
            pec_wrong = m["kind"] in ("wb", "ww") and m["has_pec"] and not m["pec_ok"]
            reads = list(m.get("read", []))
            for j, sg in enumerate(m["segs"]):
                t.append("S" if j == 0 else "Sr")
                bits = []
                for kb, b in enumerate(sg["send"]):
                    ack = 0 if (pec_wrong and j == len(m["segs"]) - 1 and kb == len(sg["send"]) - 1) else 1
                    tok = (f"{'AR' if b & 1 else 'AW'}:{b >> 1:02X}") if kb == 0 else f"DW:{b:02X}"
                    t += [tok, "A" if ack else "N"]
                    bits += [0] * 8 + [ack]
                for kr in range(sg["read"]):
                    b = reads.pop(0)
                    last = not reads
                    t += [f"DR:{b:02X}", "N" if last else "A"]
                    bits += [1 - x for x in _bits(b)] + [0]
                segbits.append(bits)
            t.append("P")
            if m["kind"] in ("wb", "ww"):
                r = [("B", b) for b in [m["cmd"]] + m["data"]] + [("BAD",) if pec_wrong else ("OK",)]
            elif m["kind"] in ("rb", "rw"):
                r = [("B", m["cmd"]), ("OK",)]
            elif m["kind"] == "rcv":
                r = [("OK",)]
            else:                                               # srw: not judged (PROFILE §3.2, §5)
                r = []
                gap = len(rx)
            e = {"tokens": t, "chip_bits": segbits, "rx": r, "read": list(m.get("read", []))}
        e["msg"] = m
        msgs.append(e)
        toks += e["tokens"]
        rx += e["rx"]
    return {"msgs": msgs, "tokens": toks, "rx": rx, "rx_gap": gap}

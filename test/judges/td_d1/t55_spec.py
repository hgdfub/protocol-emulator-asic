#!/usr/bin/env python3
"""W11-JUDGE-D1 T55xx reader: rows and expected outcomes (docs/plans/w11/judge-d1/PROFILE.md section 3). Written
from the Microchip ATA5577C data sheet (docs/plans/w11/judge-d1/raw/ata5577c-excerpt.txt, 'ATA Lnnn') and the sigrok
0.5.3 t55xx decoder source (raw/sigrok-em4305-t55xx-0.5.3.txt, 'SRD t55 Lnnn'); no firmware was read. Standard
library and d1util.

Row: KEY PLAN CMD... [--tim SGAP,WGAP,D0,D1] [--per CYCLES] [--bad NAME] [--want W]
CMD = write:P:L:HEX8:A | pwrite:P:PWD8:L:HEX8:A | aor:P:PWD8 | read:P:A | pread:P:PWD8:A | page:P | reset, each with
an optional last ':q' (queued, PROFILE 1.5). P = page 0|1, L = lock bit 0|1, A = block 0-7, HEX8 / PWD8 = 32 bits
as 8 hex digits, the most significant bit sent first. --tim in RF periods (default 15,10,24,56: the typical column,
ATA L1058-L1073); --per as em_spec."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import d1util as du  # noqa: E402

PROTO = "t55xx"
TIM_DEFAULT = (15, 10, 24, 56)
PER_DEFAULT = 320
TAIL = 100                       # periods of field the bench waits behind the last command (PROFILE 1.5)
NOGAP = 64                       # no gap for more than 64 periods ends the downlink (ATA L909-L911)
# command -> its values behind the name (PROFILE 3.2)
CMDS = {"write": ("P", "L", "D", "A"), "pwrite": ("P", "W", "L", "D", "A"), "aor": ("P", "W"), "read": ("P", "A"),
        "pread": ("P", "W", "A"), "page": ("P",), "reset": ()}
COUNTS = (2, 6, 34, 38, 70)      # ATA L1391-L1403
T_INIT, T_PROG = 3000000, 6000000        # ns: ATA L929 (3 ms), ATA L2124-L2126 (programming time, max)
# data-sheet windows, RF periods (ATA L1058-L1073)
SGAP, WGAP, D0, D1 = (8, 50), (8, 20), (16, 32), (48, 64)
FIELDS = ("n", "nw", "per", "pause", "sgap", "wgap", "d0", "d1")
SRCS = ("wire",)
SIG_OPTS = "start_gap=8:w_gap=8:w_one_min=47:w_one_max=64:w_zero_min=15:w_zero_max=32:em4100_decode=off"
# what the decoder prints for the configuration block (SRD t55 L78-L83)
BR = ("RF/8", "RF/16", "RF/32", "RF/40", "RF/50", "RF/64", "RF/100", "RF/128")
MOD1 = ("Direct", "Manchester", "Biphase", "Reserved")
MOD2 = ("Direct", "PSK1", "PSK2", "PSK3", "FSK1", "FSK2", "FSK1a", "FSK2a")
PSKCF = ("RF/2", "RF/4", "RF/8", "Reserved")


def _ceil(a, b):
    return -(-a // b)


def tick(per):
    return min(per * du.CLK_NS, 8000)


def pu(per):
    return _ceil(T_INIT, tick(per))


def pause(cmd, per):
    """PROFILE 3.3 T5"""
    if cmd["name"] in ("write", "pwrite"):
        return _ceil(T_PROG, tick(per))
    if cmd["name"] == "reset":
        return _ceil(T_INIT, tick(per))
    return NOGAP + 1


def _hex8(tok, h):
    if len(h) != 8 or any(x not in "0123456789abcdefABCDEF" for x in h):
        raise ValueError(f"command {tok!r}: 8 hex digits")
    return int(h, 16)


def parse_cmd(tok, first):
    p = tok.split(":")
    q = False
    if p[-1] == "q":
        q, p = True, p[:-1]
    if not p or p[0] not in CMDS:
        raise ValueError(f"command {tok!r}: write, pwrite, aor, read, pread, page or reset")
    if q and first:
        raise ValueError(f"command {tok!r}: the first command cannot be queued")
    kinds = CMDS[p[0]]
    if len(p) != 1 + len(kinds):
        raise ValueError(f"command {tok!r}: {len(kinds)} value(s) behind {p[0]}")
    c = {"name": p[0], "page": None, "pwd": None, "lock": None, "data": None, "addr": None, "q": q}
    for kind, v in zip(kinds, p[1:]):
        if kind == "P":
            if v not in ("0", "1"):
                raise ValueError(f"command {tok!r}: page 0 or 1")
            c["page"] = int(v)
        elif kind == "L":
            if v not in ("0", "1"):
                raise ValueError(f"command {tok!r}: lock bit 0 or 1")
            c["lock"] = int(v)
        elif kind == "A":
            if not v.isdigit() or not 0 <= int(v) <= 7:
                raise ValueError(f"command {tok!r}: block 0-7")
            c["addr"] = int(v)
        elif kind == "W":
            c["pwd"] = _hex8(tok, v)
        else:
            c["data"] = _hex8(tok, v)
    return c


def parse_row(line):
    t = line.split()
    if len(t) < 3:
        raise ValueError(f"row {line!r}: KEY PLAN CMD...")
    r = {"key": t[0], "plan": t[1], "line": " ".join(t), "proto": PROTO, "cmds": [], "sgap": TIM_DEFAULT[0],
         "wgap": TIM_DEFAULT[1], "d0": TIM_DEFAULT[2], "d1": TIM_DEFAULT[3], "per": PER_DEFAULT, "sig": True,
         "bad": None, "want": "pass"}
    i = 2
    while i < len(t):
        a = t[i]
        if a.startswith("--"):
            if i + 1 >= len(t):
                raise ValueError(f"row {t[0]}: {a} needs a value")
            v = t[i + 1]
            if a == "--tim":
                p = v.split(",")
                if len(p) != 4 or not all(x.isdigit() and int(x) > 0 for x in p):
                    raise ValueError(f"row {t[0]}: --tim SGAP,WGAP,D0,D1 in RF periods")
                r["sgap"], r["wgap"], r["d0"], r["d1"] = (int(x) for x in p)
            elif a == "--per":
                if not v.isdigit() or int(v) % 2 or not 268 <= int(v) <= 400:
                    raise ValueError(f"row {t[0]}: --per {v} (even, 268..400 clock cycles: 149.25 to 100 kHz)")
                r["per"] = int(v)
            elif a == "--bad":
                r["bad"] = v
            elif a == "--want":
                if not du.want_ok(v):
                    raise ValueError(f"row {t[0]}: --want {v}")
                r["want"] = v
            else:
                raise ValueError(f"row {t[0]}: option {a}")
            i += 2
        else:
            r["cmds"].append(parse_cmd(a, not r["cmds"]))
            i += 1
    if not r["cmds"]:
        raise ValueError(f"row {t[0]}: no command")
    return r


def _b32(v):
    return [v >> k & 1 for k in range(31, -1, -1)]


def wire_bits(cmd):
    """the command's bits on the air, first bit first (PROFILE 3.2; ATA L1000-L1021)"""
    if cmd["name"] == "reset":
        return [0, 0]
    out = [1, cmd["page"]]
    if cmd["pwd"] is not None:
        out += _b32(cmd["pwd"])
    if cmd["name"] in ("write", "pwrite"):
        out += [cmd["lock"]] + _b32(cmd["data"])
    elif cmd["name"] in ("read", "pread"):
        out += [0]
    if cmd["addr"] is not None:
        out += [cmd["addr"] >> 2 & 1, cmd["addr"] >> 1 & 1, cmd["addr"] & 1]
    return out


def length(cmd, row):
    """RF periods from the start of the start gap to the end of the last write gap"""
    return row["sgap"] + sum((row["d1"] if b else row["d0"]) + row["wgap"] for b in wire_bits(cmd))


def timeline(row):
    per = row["per"]
    return du.timeline(pu(per), [length(c, row) for c in row["cmds"]], [pause(c, per) for c in row["cmds"]],
                       [c["q"] for c in row["cmds"]], TAIL)


def env(row, cmd):
    return {"per": row["per"], "pause": pause(cmd, row["per"]), "sgap": row["sgap"], "wgap": row["wgap"],
            "d0": row["d0"], "d1": row["d1"]}


def tx_words(fmt, row, cmd):
    """the TX FIFO words of one command (PROFILE 1.6, 3.4); ValueError if the format is not well formed"""
    return du.tx_words(fmt, env(row, cmd), wire_bits(cmd), FIELDS, SRCS)


# ---------------------------------------------------------------- the third-party decoder (PROFILE 3.5)
def sig_pd(row):
    """the sigrok-cli decoder spec; coilfreq as em_spec.sig_pd"""
    return f"t55xx:data=coil:coilfreq={10**9 // (row['per'] * du.CLK_NS)}:{SIG_OPTS}"


def _num(bits):
    v = 0
    for b in bits:
        v = v << 1 | b
    return v


def _config_texts(b, i):
    """SRD t55 L101-L140"""
    m1, m2 = _num(b[i + 15:i + 17]), _num(b[i + 17:i + 20])
    return ["Safer Key: %X" % _num(b[i:i + 4]), "Data Bit Rate: " + BR[_num(b[i + 11:i + 14])],
            "Modulation: " + (MOD2[m2] if m1 == 0 else MOD1[m1]), "PSK-CF: " + PSKCF[_num(b[i + 20:i + 22])],
            "AOR: %d" % b[i + 22], "Max-Block: %d" % _num(b[i + 24:i + 27]), "PWD: %d" % b[i + 27],
            "ST-sequence terminator: %d" % b[i + 28], "POR delay: %d" % b[i + 31]]


def field_texts(b):
    """the texts the decoder prints behind 'Write mode exit' for the bits it collected (SRD t55 L190-L251)"""
    if len(b) == 2:
        return ["Opcode: %d%d" % (b[0], b[1])]
    if len(b) == 70:
        out = ["Opcode: %d%d" % (b[0], b[1]), "Password: %X" % _num(b[2:34]), "Lock: %X" % b[34]]
        i = 35
    elif len(b) == 38:
        out = ["Opcode: %d%d" % (b[0], b[1]), "Lock: %X" % b[2]]
        i = 3
    else:
        return []
    data, addr = _num(b[i:i + 32]), _num(b[i + 32:i + 35])
    out += ["Data: %X" % data, "Addr: %X" % addr]
    if addr == 0:
        out += _config_texts(b, i)
    if addr == 7:
        out.append("Password: %X" % data)
    return out


def sig_texts_bits(cmds_bits, tight=()):
    """the decoder's annotation texts, in its order, for commands given as bit lists (SRD t55 L276-L321): per command
    'Start gap', per bit 'Write gap', the bit, 'Bit', then 'Write mode exit' and the fields. tight: the indexes of
    commands behind which the field is on for less than 65.5 periods before the next start gap: the decoder then
    closes the command only at that gap and prints its 'Write gap' first (SRD t55 L283-L293)"""
    out = []
    for k, bits in enumerate(cmds_bits):
        out.append("Start gap")
        for b in bits:
            out += ["Write gap", str(b), "Bit"]
        if k in tight:
            out.append("Write gap")
        out += ["Write mode exit"] + field_texts(bits)
    return out


def sig_texts(row, tight=()):
    return sig_texts_bits([wire_bits(c) for c in row["cmds"]], tight)

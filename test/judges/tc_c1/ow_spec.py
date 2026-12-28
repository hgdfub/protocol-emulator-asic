#!/usr/bin/env python3
"""W11 tier-C judge c1 (role 辛): what the DS18B20 data sheet (REV 042208, raw/ds18b20-excerpt.txt, 'DS L<n>') and
AN126 (raw/an126-excerpt.txt, 'AN L<n>') say for the 1-Wire slave rows (PROFILE.md Part W). Standard library only;
blind to the firmware.

- crc8: x^8 + x^5 + x^4 + 1, LSB first, register initialised to 0 (DS L425-447).
- PROFILES: the master's timing profiles in us (PROFILE §W3, inside the AC table DS L1164-1184).
- parse_row: the row grammar (PROFILE §W9).
- schedule: the master's slots (reset, write 1, write 0, read), integer ns.
- expect: the slave model of PROFILE §W4 over the slots: presence per reset, the chip's bit per read slot, the bit
  pending at a reset that cuts a transmission (§W5, fix 1), the RX records (§W6), and the texts sigrok
  onewire_network shows for the expected bus bits (onewire_network/pd.py)."""

FIRST_RESET_CYCLES = 2000           # PROFILE §W3
CLK_NS = 25
US = 1000

# us: reset low, presence sample (informative), first slot after the release, write-1 low, write-0 low, read low,
# read sample (informative), slot (fall to fall)
PROFILES = {
    "nom": {"rstl": 480, "pds": 70, "rsth": 481, "low1": 6, "low0": 60, "rlow": 6, "rsample": 15, "slot": 70},
    "fast": {"rstl": 480, "pds": 70, "rsth": 481, "low1": 1, "low0": 60, "rlow": 1, "rsample": 15, "slot": 61},
    "slow": {"rstl": 960, "pds": 70, "rsth": 600, "low1": 14, "low0": 119, "rlow": 10, "rsample": 14, "slot": 150},
}
# chip bounds (PROFILE §W5), ns
PD_HIGH = (15 * US, 60 * US)         # tPDHIGH, DS L874-876, L1181
PD_LOW = (60 * US, 240 * US)         # tPDLOW, DS L875-876, L1182
RDV = 15 * US                        # tRDV: the bus low until 15 us after the fall, DS L967-986, L1178
R0_RELEASE = 60 * US                 # released by the end of a minimum slot (tSLOT 60), DS L1174
DEFAULT_ROM = "28A53C960F01007F"
DEFAULT_SP = "50054B467FFF0C101C"
ROM_CMDS = {0x33: ("Read ROM", "GET ROM"), 0x0F: ("Conditional read ROM", "GET ROM"),
            0xCC: ("Skip ROM", "TRANSPORT"), 0x55: ("Match ROM", "GET ROM"), 0xF0: ("Search ROM", "SEARCH ROM"),
            0xEC: ("Conditional search ROM", "SEARCH ROM"), 0x3C: ("Overdrive skip ROM", "TRANSPORT"),
            0x69: ("Overdrive match ROM", "GET ROM"), 0xA5: ("Resume", "TRANSPORT"),
            0x96: ("DS2408: Disable Test Mode", "GET ROM")}      # onewire_network/pd.py 'command'


def crc8(bs):
    if isinstance(bs, (bytes, str)):
        bs = list(bs.encode() if isinstance(bs, str) else bs)
    c = 0
    for b in bs:
        for k in range(8):
            mix = (c ^ (b >> k)) & 1
            c >>= 1
            if mix:
                c ^= 0x8C
    return c


def _hexbytes(s, n, what):
    if len(s) != 2 * n:
        raise ValueError(f"{what}: {n} bytes of hex expected, got {s!r}")
    try:
        return [int(s[2 * k:2 * k + 2], 16) for k in range(n)]
    except ValueError:
        raise ValueError(f"{what}: {s!r} is not hex") from None


def bits_of(bs):
    return [(b >> k) & 1 for b in bs for k in range(8)]


def parse_row(line):
    t = line.split("#", 1)[0].split()
    if len(t) < 3:
        raise ValueError(f"row {line!r}: KEY PLAN ... expected")
    r = {"key": t[0], "plan": t[1], "line": " ".join(t), "tim": "nom", "rom": None, "sp": None, "toks": [],
         "want": "pass", "gl": False}
    rom, sp = DEFAULT_ROM, DEFAULT_SP
    i = 2
    while i < len(t):
        a = t[i]
        if a in ("--tim", "--rom", "--sp", "--want"):
            if i + 1 >= len(t):
                raise ValueError(f"{a} needs a value")
            v = t[i + 1]
            if a == "--tim":
                r["tim"] = v
            elif a == "--rom":
                rom = v
            elif a == "--sp":
                sp = v
            else:
                r["want"] = v
            i += 2
        elif a == "--gl":
            r["gl"] = True
            i += 1
        elif a.startswith("--"):
            raise ValueError(f"unknown option {a}")
        else:
            r["toks"].append(a)
            i += 1
    if r["tim"] not in PROFILES:
        raise ValueError(f"--tim {r['tim']}: one of {sorted(PROFILES)}")
    r["rom"], r["sp"] = _hexbytes(rom, 8, "--rom"), _hexbytes(sp, 9, "--sp")
    if crc8(r["rom"][:7]) != r["rom"][7]:
        raise ValueError(f"--rom {rom}: CRC byte 0x{r['rom'][7]:02X}, CRC-8 of the first 7 bytes is "
                         f"0x{crc8(r['rom'][:7]):02X}")
    if crc8(r["sp"][:8]) != r["sp"][8]:
        raise ValueError(f"--sp {sp}: CRC byte, CRC-8 of bytes 0-7 is 0x{crc8(r['sp'][:8]):02X}")
    if r["want"] != "pass" and not (r["want"].startswith("red:") and len(r["want"]) > 4):
        raise ValueError(f"--want {r['want']}")
    r["ops"] = [_op(x, r) for x in r["toks"]]
    if not r["ops"] or r["ops"][0][0] != "rst":
        raise ValueError("a row starts with rst")
    return r


def _op(x, r):
    if x == "rst":
        return ("rst",)
    if x.startswith("idle:"):
        return ("idle", int(x[5:]))
    if x.startswith("r:"):
        n = int(x[2:])
        if n < 1:
            raise ValueError(x)
        return ("r", n)
    if x == "w:ROM":
        return ("w", bits_of(r["rom"]))
    if x == "w:ROM'":
        b = bits_of(r["rom"])
        b[63] ^= 1
        return ("w", b)
    if x.startswith("w:"):
        try:
            bs = [int(v, 16) for v in x[2:].split(",")]
        except ValueError:
            raise ValueError(f"token {x!r}") from None
        if any(not 0 <= v <= 0xFF for v in bs):
            raise ValueError(f"token {x!r}")
        return ("w", bits_of(bs))
    raise ValueError(f"unknown token {x!r}")


def schedule(row, t0):
    """([slot], end_ns): slot {kind rst|w1|w0|r, t_fall, t_rise, next}, integer ns; t0 = the first reset's fall"""
    p = PROFILES[row["tim"]]
    t = int(t0)
    out = []
    for op in row["ops"]:
        if op[0] == "idle":
            t += op[1] * US
            continue
        if op[0] == "rst":
            s = {"kind": "rst", "t_fall": t, "t_rise": t + p["rstl"] * US, "next": t + (p["rstl"] + p["rsth"]) * US}
            out.append(s)
            t = s["next"]
            continue
        seq = [("w1" if b else "w0") for b in op[1]] if op[0] == "w" else ["r"] * op[1]
        for k in seq:
            low = {"w1": p["low1"], "w0": p["low0"], "r": p["rlow"]}[k]
            out.append({"kind": k, "t_fall": t, "t_rise": t + low * US, "next": t + p["slot"] * US})
            t += p["slot"] * US
    return out, t


def expect(row):
    """{slots: [{kind, send, bit, mbit}], rx: [(kind, value)], texts: [network texts], blocks: [(kind, first slot
    index, n slots)] of the chip's complete ROM / scratchpad sends}; a reset slot also has cut: None, or the bit (0 /
    1) the chip would send next when the reset comes while it is sending ROM code or scratchpad"""
    slots, _ = schedule(row, 0)
    st, buf, src, pos = "wait", [], [], 0
    rx, out, blocks = [], [], []
    blk = None
    for i, s in enumerate(slots):
        e = {"kind": s["kind"], "send": False, "bit": None, "mbit": None}
        out.append(e)
        if s["kind"] == "rst":
            # fix 1 (PROFILE §W5 "Read cut by a reset"): a reset that comes while the chip is sending looks, at its
            # fall, like the next read slot (DS L600-604, L663, L974-979): cut = the bit the chip would send in it
            e["cut"] = src[pos] if st in ("sendrom", "sendsp") else None
            rx.append(("reset", None))
            st, buf = "rom", []
            blk = None
            continue
        if st in ("sendrom", "sendsp"):
            if s["kind"] != "r":
                raise ValueError(f"slot {i}: a write slot while the chip sends (row {row['key']})")
            e["send"], e["bit"] = True, src[pos]
            pos += 1
            if pos == len(src):
                if blk is not None:
                    blocks.append((blk[0], blk[1], len(src)))
                blk = None
                st = "fn" if st == "sendrom" else "wait"
                buf = []
            continue
        bit = 0 if s["kind"] == "w0" else 1
        e["mbit"] = bit
        if st == "wait":
            continue
        buf.append(bit)
        if st in ("rom", "fn") and len(buf) == 8:
            v = sum(b << k for k, b in enumerate(buf))
            buf = []
            rx.append(("byte", v))
            if st == "rom":
                if v == 0x33:
                    st, src, pos = "sendrom", bits_of(row["rom"]), 0
                    blk = ("rom", i + 1)
                elif v == 0xCC:
                    st = "fn"
                elif v == 0x55:
                    st = "match"
                else:
                    st = "wait"
            else:
                if v == 0xBE:
                    st, src, pos = "sendsp", bits_of(row["sp"]), 0
                    blk = ("sp", i + 1)
                else:
                    st = "wait"
        elif st == "match" and len(buf) == 64:
            st = "fn" if buf == bits_of(row["rom"]) else "wait"
            buf = []
    bus = []
    for e in out:
        if e["kind"] == "rst":
            bus.append(None)
        elif e["send"]:
            bus.append(e["bit"])
        else:
            bus.append(e["mbit"] if e["mbit"] is not None else 1)
    return {"slots": out, "rx": rx, "texts": [x for x, _ in network_texts(out, bus)], "blocks": blocks}


def network_texts(slots, bus, presence=None):
    """[(text, slot index of its first bit)] as onewire_network/pd.py shows them for the bus bit of each slot (None
    for a reset); presence[i] = False for a reset without presence"""
    out = []
    st, cnt, data, first = "COMMAND", 0, 0, None
    for i, (s, b) in enumerate(zip(slots, bus)):
        if s["kind"] == "rst":
            ok = True if presence is None else presence.get(i, True)
            out.append((f"Reset/presence: {'true' if ok else 'false'}", i))
            st, cnt = "COMMAND", 0
            continue
        if cnt == 0:
            first = i
        data = data & ~(1 << cnt) | (b << cnt)
        cnt += 1
        need = 64 if st == "GET ROM" else 8
        if st == "SEARCH ROM":
            raise ValueError("Search ROM is not in scope")
        if cnt < need:
            continue
        v, cnt = data & ((1 << need) - 1), 0
        data = v
        if st == "COMMAND":
            if v in ROM_CMDS:
                out.append((f"ROM command: 0x{v:02x} '{ROM_CMDS[v][0]}'", first))
                st = ROM_CMDS[v][1]
            else:
                out.append((f"ROM command: 0x{v:02x} 'unrecognized'", first))
                st = "COMMAND ERROR"
        elif st == "GET ROM":
            out.append((f"ROM: 0x{v:016x}", first))
            st = "TRANSPORT"
        elif st == "TRANSPORT":
            out.append((f"Data: 0x{v:02x}", first))
        else:
            out.append((f"ROM error data: 0x{v:02x}", first))
    return out

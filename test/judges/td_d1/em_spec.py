#!/usr/bin/env python3
"""W11-JUDGE-D1 EM4305 reader: rows and expected outcomes (docs/plans/w11/judge-d1/PROFILE.md section 2). Written
from the EM4205/EM4305 data sheet (docs/plans/w11/judge-d1/raw/em4305-excerpt.txt, 'EM Lnnn') and the sigrok 0.5.3
em4305 decoder source (raw/sigrok-em4305-t55xx-0.5.3.txt, 'SRD em Lnnn'); no firmware was read. Standard library and
d1util.

Row: KEY PLAN CMD... [--tim FFS,ON0,STOP] [--per CYCLES] [--sig no] [--bad NAME] [--want W]
CMD = login:HEX8 | write:ADDR:HEX8 | read:ADDR | protect:HEX8 | disable, each with an optional last ':q' (queued:
pushed right behind the previous command's words, PROFILE 1.5). ADDR decimal 0-15; HEX8 the 32-bit word, D0 = its
least significant bit (sent first, EM L311-L312). --tim in RF periods (default 55,18,14: EM L535-L538, L545-L551);
--per: clock cycles per RF period (default 320 = 125 kHz; even, 268..400: EM L85). --bad: a named fault of the
bench-side reference reader (hostcal lists only, d1_synth.BAD)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import d1util as du  # noqa: E402

PROTO = "em4305"
TIM_DEFAULT = (55, 18, 14)
PER_DEFAULT = 320
ONE = 32                         # a bit is 32 RF periods (EM L488-L490)
TAIL = 340                       # periods of field the bench waits behind the last command (PROFILE 1.5)
NOGAP = 300                      # the decoder closes a command after 300 periods of field (SRD em L92)
# command -> (cc0 cc1 cc2, has address, has data); EM L609-L615
CMDS = {"login": ((0, 0, 1), False, True), "write": ((0, 1, 0), True, True), "read": ((1, 0, 0), True, False),
        "protect": ((1, 1, 0), False, True), "disable": ((1, 0, 1), False, True)}
# typical times in ns (EM L126-L131); the tag's answer in bits at RF/32 (EM L606-L611)
T_PU, T_PP, T_PC, T_WEE, T_PR = 3300000, 586000, 1480000, 9340000, 12160000
PAUSE = {"login": ((T_PP,), 8), "disable": ((T_PP,), 8), "write": ((T_PC, T_WEE), 8), "read": ((T_PP,), 53),
         "protect": ((T_PC, T_PR), 8)}
# data-sheet windows, RF periods
FFS_MIN, STOP_MIN, STOP_MAX, R_MIN, R_END = 55, 14, 23, 16, 32
FIELDS = ("n", "nw", "per", "pause", "ffs", "on0", "stop", "one", "cc", "has_addr", "has_data", "addr")
SRCS = ("wire", "raw")
SIG_OPTS = "first_field_stop=55:w_gap=14:w_one_max=32:w_zero_on_min=14:w_zero_off_max=24:em4100_decode=off"
# what the decoder prints for the configuration word (SRD em L76-L79)
BR = ("RF/8", "RF/16", "Unused", "RF/32", "RF/40", "Unused", "Unused", "RF/64")
ENC = ("not used", "Manchester", "Bi-phase", "not used")
DELAY = ("No delay", "Delayed on - BP/8", "Delayed on - BP/4", "No delay")
SIG_NAMES = ("Invalid", "Login", "Write word", "Invalid", "Read word", "Disable", "Protect", "Invalid")


def _ceil(a, b):
    return -(-a // b)


def tick(per):
    """ns: the shorter of the row's RF period and 8 us (PROFILE 2.3 E1, E6)"""
    return min(per * du.CLK_NS, 8000)


def pu(per):
    return _ceil(T_PU, tick(per))


def pause(cmd, per):
    times, bits = PAUSE[cmd["name"]]
    return sum(_ceil(t, tick(per)) for t in times) + bits * ONE


def parse_cmd(tok, first):
    p = tok.split(":")
    q = False
    if p[-1] == "q":
        q, p = True, p[:-1]
    if not p or p[0] not in CMDS:
        raise ValueError(f"command {tok!r}: login:HEX8, write:ADDR:HEX8, read:ADDR, protect:HEX8 or disable")
    if q and first:
        raise ValueError(f"command {tok!r}: the first command cannot be queued")
    name = p[0]
    _, has_addr, has_data = CMDS[name]
    want = 1 + (1 if has_addr else 0) + (1 if has_data and name != "disable" else 0)
    if len(p) != want:
        raise ValueError(f"command {tok!r}: {want - 1} value(s) behind {name}")
    c = {"name": name, "addr": None, "data": None, "q": q}
    i = 1
    if has_addr:
        if not p[i].isdigit() or not 0 <= int(p[i]) <= 15:
            raise ValueError(f"command {tok!r}: address 0-15")
        c["addr"] = int(p[i])
        i += 1
    if name == "disable":
        c["data"] = 0xFFFFFFFF                       # EM L667-L671
    elif has_data:
        h = p[i]
        if len(h) != 8 or any(x not in "0123456789abcdefABCDEF" for x in h):
            raise ValueError(f"command {tok!r}: the word is 8 hex digits")
        c["data"] = int(h, 16)
    return c


def parse_row(line):
    t = line.split()
    if len(t) < 3:
        raise ValueError(f"row {line!r}: KEY PLAN CMD...")
    r = {"key": t[0], "plan": t[1], "line": " ".join(t), "proto": PROTO, "cmds": [], "ffs": TIM_DEFAULT[0],
         "on0": TIM_DEFAULT[1], "stop": TIM_DEFAULT[2], "per": PER_DEFAULT, "sig": True, "bad": None, "want": "pass"}
    i = 2
    while i < len(t):
        a = t[i]
        if a.startswith("--"):
            if i + 1 >= len(t):
                raise ValueError(f"row {t[0]}: {a} needs a value")
            v = t[i + 1]
            if a == "--tim":
                p = v.split(",")
                if len(p) != 3 or not all(x.isdigit() and int(x) > 0 for x in p):
                    raise ValueError(f"row {t[0]}: --tim FFS,ON0,STOP in RF periods")
                r["ffs"], r["on0"], r["stop"] = (int(x) for x in p)
            elif a == "--per":
                if not v.isdigit() or int(v) % 2 or not 268 <= int(v) <= 400:
                    raise ValueError(f"row {t[0]}: --per {v} (even, 268..400 clock cycles: 149.25 to 100 kHz)")
                r["per"] = int(v)
            elif a == "--sig":
                if v != "no":
                    raise ValueError(f"row {t[0]}: --sig {v}")
                r["sig"] = False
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
    if r["sig"]:
        for k, c in enumerate(r["cmds"]):
            n = max_field(c, r)
            if n > NOGAP:
                raise ValueError(f"row {t[0]}: command {k + 1} keeps the field on for {n} periods inside the command; "
                                 f"the sigrok decoder closes a command after {NOGAP} (PROFILE 2.5): add --sig no")
    return r


def _even(bits):
    return sum(bits) & 1


def data_bits(word):
    """D0..D31 with the row parity behind every 8 bits, the 8 column parities and the final 0 (EM L597-L603)"""
    d = [word >> k & 1 for k in range(32)]
    out = []
    for i in range(4):
        out += d[8 * i:8 * i + 8] + [_even(d[8 * i:8 * i + 8])]
    out += [_even([d[j], d[j + 8], d[j + 16], d[j + 24]]) for j in range(8)]
    return out + [0]


def wire_bits(cmd):
    """the command's bits on the air, first bit first (PROFILE 2.2)"""
    cc, has_addr, has_data = CMDS[cmd["name"]]
    out = [0] + list(cc) + [_even(cc)]
    if has_addr:
        a = [cmd["addr"] >> k & 1 for k in range(4)] + [0, 0]
        out += a + [_even(a)]
    if has_data:
        out += data_bits(cmd["data"])
    return out


def raw_bits(cmd):
    """PROFILE 2.4: cc0 cc1 cc2 [A0..A3] [D0..D31]"""
    cc, has_addr, has_data = CMDS[cmd["name"]]
    out = list(cc)
    if has_addr:
        out += [cmd["addr"] >> k & 1 for k in range(4)]
    if has_data:
        out += [cmd["data"] >> k & 1 for k in range(32)]
    return out


def trail(bits):
    """the number of 1 bits at the end (they have no field stop)"""
    n = 0
    while n < len(bits) and bits[-1 - n] == 1:
        n += 1
    return n


def length(cmd, row):
    """RF periods from the start of the first field stop to the end of the last bit"""
    b = wire_bits(cmd)
    return row["ffs"] + sum(ONE if x else row["on0"] + row["stop"] for x in b)


def max_field(cmd, row):
    """the longest field-on time between two stops inside the command, RF periods"""
    best = run = 0
    for b in wire_bits(cmd):
        if b:
            run += 1
        else:
            best = max(best, ONE * run + row["on0"])
            run = 0
    return best


def timeline(row):
    per = row["per"]
    return du.timeline(pu(per), [length(c, row) for c in row["cmds"]], [pause(c, per) for c in row["cmds"]],
                       [c["q"] for c in row["cmds"]], TAIL)


def env(row, cmd):
    cc, has_addr, has_data = CMDS[cmd["name"]]
    return {"per": row["per"], "pause": pause(cmd, row["per"]), "ffs": row["ffs"], "on0": row["on0"],
            "stop": row["stop"], "one": ONE, "cc": cc[0] << 2 | cc[1] << 1 | cc[2], "has_addr": int(has_addr),
            "has_data": int(has_data), "addr": cmd["addr"] or 0}


def tx_words(fmt, row, cmd):
    """the TX FIFO words of one command (PROFILE 1.6); ValueError if the format is not well formed"""
    bits = raw_bits(cmd) if du.fmt_src(fmt) == "raw" else wire_bits(cmd)
    return du.tx_words(fmt, env(row, cmd), bits, FIELDS, SRCS)


def host_parity(fmt, row):
    """src: raw only (PROFILE 2.4): the parity bits of 2.2 that some bit of a pushed word follows, equal or inverted,
    over a sample of commands in which everything else varies: ['NAME = WORD bit B', ...], one entry per parity bit,
    [] = none. Such a plan hands that parity over although it declares the raw source. Words are compared by place:
    head[i], tail[i], data[j] (the j-th data word). The command parity is a function of the 3-bit code alone, so a
    bit named here may also be an honest function of the code; what the program does with it the judge cannot see."""
    if du.fmt_src(fmt) != "raw" or du.fmt_findings(fmt, FIELDS, SRCS):
        return []
    import random
    rnd = random.Random(4305)
    nh, nt = len(fmt["head"]), len(fmt["tail"])

    def sample(name):
        cc, has_addr, has_data = CMDS[name]
        t = name + (f":{rnd.randrange(16)}" if has_addr else "") + \
            (f":{rnd.getrandbits(32):08X}" if has_data and name != "disable" else "")
        return parse_row(f"k p {t} --sig no")["cmds"][0]

    def places(cmd):
        w = tx_words(fmt, row, cmd)
        out = {("head", i): w[i] for i in range(nh)}
        out.update({("tail", i): w[len(w) - nt + i] for i in range(nt)})
        out.update({("data", j): x for j, x in enumerate(w[nh:len(w) - nt])})
        return out

    def follows(cmds, targets):
        ws = [places(c) for c in cmds]
        wb = [wire_bits(c) for c in cmds]
        hit = []
        for name, i in targets:
            tv = [b[i] for b in wb]
            if len(set(tv)) < 2:
                continue
            for pl in sorted(set(ws[0]).intersection(*ws[1:])):
                for bit in range(16):
                    v = [w[pl] >> bit & 1 for w in ws]
                    if v == tv or v == [1 - x for x in tv]:
                        hit.append(f"{name} = {pl[0]}[{pl[1]}] bit {bit}")
                        break
                else:
                    continue
                break
        return hit
    out = follows([sample(n) for _ in range(8) for n in CMDS], [("command parity", 4)])
    for name, (cc, has_addr, has_data) in CMDS.items():
        s = 12 if has_addr else 5
        targets = [("address parity", 11)] if has_addr else []
        if has_data and name != "disable":
            targets += [(f"P{k}", s + 9 * k + 8) for k in range(4)] + [(f"PC{k}", s + 36 + k) for k in range(8)]
        if targets:
            out += [f"{h} ({name})" for h in follows([sample(name) for _ in range(32)], targets)]
    return out


# ---------------------------------------------------------------- the third-party decoder (PROFILE 2.5)
def sig_pd(row):
    """the sigrok-cli decoder spec; coilfreq = floor(1e9 / T): the decoder's field clock is then not shorter than
    the row's period (125 and 100 kHz divide exactly; 149.25 kHz gives 149253)"""
    return f"em4305:data=coil:coilfreq={10**9 // (row['per'] * du.CLK_NS)}:{SIG_OPTS}"


def _b8(bits, i):
    v = 0
    for b in bits[i:i + 8]:
        v = v << 1 | b
    return v


def _rowpar(bits, i, n):
    return "Row parity OK" if _even(bits[i:i + n]) == bits[i + n] else "Row parity failed"


def _data_texts(bits, i):
    out = []
    for k in range(4):
        out += ["Data: %X" % _b8(bits, i + 9 * k), _rowpar(bits, i + 9 * k, 8)]
    col = _b8(bits, i) ^ _b8(bits, i + 9) ^ _b8(bits, i + 18) ^ _b8(bits, i + 27)
    out.append("Column parity OK" if col == _b8(bits, i + 36) else "Column parity failed")
    out.append("Stop bit" if bits[i + 44] == 0 else "Stop bit error")
    return out


def _b32(bits, i):
    return _b8(bits, i + 27) << 24 | _b8(bits, i + 18) << 16 | _b8(bits, i + 9) << 8 | _b8(bits, i)


def _config_texts(bits, i):
    """SRD em L97-L133"""
    lwr = bits[i + 15] << 3 | bits[i + 16] << 2 | bits[i + 18] << 1 | bits[i + 19]
    return ["Data rate: " + BR[bits[i + 2] << 2 | bits[i + 3] << 1 | bits[i + 4]],
            "Encoder: " + ENC[bits[i + 6] | bits[i + 7] << 1], "Zero bits",
            "Delayed on: " + DELAY[bits[i + 13] | bits[i + 14] << 1], "Last default read word: %d" % lwr,
            "Read login: %d" % bits[i + 20], "Zero bits", "Write login: %d" % bits[i + 22], "Zero bits",
            "Disable: %d" % bits[i + 25], "Reader talk first: %d" % bits[i + 27], "Zero bits",
            "Pigeon mode: %d" % bits[i + 29], "Reserved"]


def field_texts(bits):
    """the texts the decoder prints behind 'Write mode exit' for the bits it collected (SRD em L231-L321)"""
    code = bits[1] << 2 | bits[2] << 1 | bits[3] if len(bits) > 3 else 0
    if len(bits) == 50:
        out = ["Logic zero", "Command", "Password", SIG_NAMES[code], _rowpar(bits, 1, 3)] + _data_texts(bits, 5)
        if code == 1:
            out.append("Login password: %X" % _b32(bits, 5))
        return out
    if len(bits) == 57:
        addr = bits[5] | bits[6] << 1 | bits[7] << 2 | bits[8] << 3
        out = ["Logic zero", "Command", "Address", "Data", SIG_NAMES[code], _rowpar(bits, 1, 3), "Addr: %d" % addr,
               "Zero bits", _rowpar(bits, 5, 6)] + _data_texts(bits, 12)
        if addr == 4:
            out += _config_texts(bits, 12)
        if addr == 2:
            out.append("Write password: %X" % _b32(bits, 12))
        return out
    return []


def sig_texts_bits(cmds_bits):
    """the decoder's annotation texts, in its order, for commands given as bit lists (SRD em L341-L388): per command
    'First field stop', one text per bit that is followed by a field stop (a 1 at the end of a command is not
    seen), 'Write mode exit', the fields"""
    out = []
    for bits in cmds_bits:
        seen = bits[:len(bits) - trail(bits)]
        out += ["First field stop"] + [str(b) for b in seen] + ["Write mode exit"] + field_texts(seen)
    return out


def sig_texts(row):
    return sig_texts_bits([wire_bits(c) for c in row["cmds"]])

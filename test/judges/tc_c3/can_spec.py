#!/usr/bin/env python3
"""W11-JUDGE-C3 CAN transmit node: rows, frame arithmetic and expected outcomes (docs/plans/w11/judge-c3/PROFILE.md
section 2). Written from Bosch CAN Specification 2.0 Part A (docs/plans/w11/judge-c3/raw/can20-excerpt.txt, 'CAN Lnn')
and the sigrok 0.5.3 can decoder source (raw/sigrok-can-ws281x-0.5.3.txt, 'SRD can Lnnn'); no firmware was read.
Standard library only.

Row: KEY PLAN FRAME... [--rate 500|1000|125] [--ab A|B] [--crc host] [--want W]   (bench calibration rows also
     [--sp PERCENT] [--badcrc FRAMEINDEX], see lists/hostcal-can.txt)
FRAME = f:ID:DATA[:OPT...]: ID three hex digits (the 7 most significant bits not all recessive, CAN L62-L65), DATA 0
to 8 bytes in hex, OPT of nak | late | glitch (what the receiver does in the ACK slot; default: ACK), eflag (with
nak: the receiver's own error flag), q (pushed together with the frame before it)."""

RATES = {500: {"bit": 2000, "tq": 125}, 1000: {"bit": 1000, "tq": 125}, 125: {"bit": 8000, "tq": 500}}
SAMPLE = (3, 4)                 # the bench receiver's sample point: 75 % (PROFILE 2.4)
SP_LO, SP_HI = (5, 9), (24, 25)  # where a conformant node samples (PROFILE 2.4, from CAN L421-L443)
# the receiver's pull in the ACK slot, in percent of a bit time from the start of the slot (PROFILE 2.7)
ACK_PULL = {"ack": (0, 100), "late": (30, 130), "glitch": (0, 40), "nak": None}
EFLAG_PULL = (200, 800)
SPACING_BITS = 60               # between the pushes of two frames (PROFILE 2.6)
PATIENCE_BITS = 300             # the receiver's patience per frame (PROFILE 2.7)
IDLE_BITS = 10                  # recessive bit times after which the receiver takes a falling edge for a new frame
FLAG_BITS, DELIM_BITS, IFS_BITS, EOF_BITS = 6, 8, 3, 7   # CAN L184, L203-L206, L229-L233, L163-L165
POLY = 0x4599                   # CAN L139
FIELDS = ("id", "dlc", "n", "crc") + tuple(f"b{k}" for k in range(8))
DATA_FIELDS = ("d0", "d1", "k", "last")
PART_KEYS = {"f", "w", "shl", "mul", "add", "rev", "inv"}
MAX_WORDS = 16


# ---------------------------------------------------------------- frame arithmetic
def crc15(bits):
    """CAN L131-L142: CRC_RG = 0; per bit CRCNXT = NXTBIT xor CRC_RG(14); shift left; xor 4599hex when CRCNXT"""
    rg = 0
    for b in bits:
        nxt = b ^ (rg >> 14 & 1)
        rg = (rg << 1) & 0x7FFF
        if nxt:
            rg ^= POLY
    return rg


def body_bits(ident, data):
    """the destuffed bits START OF FRAME ... DATA: SOF d, ID-10..ID-0, RTR d, r1 d, r0 d, DLC3..0, data MSB first"""
    bits = [0] + [ident >> k & 1 for k in range(10, -1, -1)] + [0, 0, 0] + [len(data) >> k & 1 for k in range(3, -1, -1)]
    for b in data:
        bits += [b >> k & 1 for k in range(7, -1, -1)]
    return bits


def stuff(bits):
    """CAN L261-L266: after five consecutive equal bits of the transmitted stream one bit of the other value"""
    wire, marks, run_v, run_n = [], [], None, 0
    for b in bits:
        wire.append(b)
        marks.append(False)
        run_n = run_n + 1 if b == run_v else 1
        run_v = b
        if run_n == 5:
            wire.append(1 - b)
            marks.append(True)
            run_v, run_n = 1 - b, 1
    return wire, marks


def frame(ident, data, crc_xor=0):
    body = body_bits(ident, data)
    crc = crc15(body) ^ crc_xor
    raw = body + [crc >> k & 1 for k in range(14, -1, -1)]
    wire, marks = stuff(raw)
    return {"id": ident, "dlc": len(data), "data": list(data), "crc": crc, "raw": raw, "wire": wire, "is_stuff": marks}


# ---------------------------------------------------------------- rows
def parse_frame(tok, first):
    p = tok.split(":")
    if len(p) < 3 or p[0] != "f":
        raise ValueError(f"frame {tok!r}: f:ID:DATA[:OPT...]")
    if len(p[1]) != 3:
        raise ValueError(f"frame {tok!r}: the identifier is three hex digits")
    ident = int(p[1], 16)
    if ident > 0x7FF or ident >> 4 == 0x7F:
        raise ValueError(f"frame {tok!r}: identifier above 7FF or its 7 most significant bits all recessive")
    if len(p[2]) % 2 or len(p[2]) > 16:
        raise ValueError(f"frame {tok!r}: the data are 0 to 8 bytes in hex")
    data = [int(p[2][i:i + 2], 16) for i in range(0, len(p[2]), 2)]
    opts = p[3:]
    for o in opts:
        if o not in ("nak", "late", "glitch", "eflag", "q"):
            raise ValueError(f"frame {tok!r}: option {o!r}")
    if len(set(opts)) != len(opts):
        raise ValueError(f"frame {tok!r}: an option twice")
    acks = [o for o in opts if o in ("nak", "late", "glitch")]
    if len(acks) > 1:
        raise ValueError(f"frame {tok!r}: one of nak, late, glitch")
    if "eflag" in opts and acks != ["nak"]:
        raise ValueError(f"frame {tok!r}: eflag needs nak")
    if "q" in opts and first:
        raise ValueError(f"frame {tok!r}: the first frame cannot be queued")
    return {"id": ident, "data": data, "ack": acks[0] if acks else "ack", "eflag": "eflag" in opts, "q": "q" in opts}


def parse_row(line):
    t = line.split()
    if len(t) < 3:
        raise ValueError(f"row {line!r}: KEY PLAN FRAME...")
    r = {"key": t[0], "plan": t[1], "line": " ".join(t), "frames": [], "rate": 500, "ab": None, "crc_host": False,
         "want": "pass", "sp": 75, "badcrc": None}
    i = 2
    while i < len(t):
        a = t[i]
        if a.startswith("--"):
            if i + 1 >= len(t):
                raise ValueError(f"row {t[0]}: {a} needs a value")
            v = t[i + 1]
            if a == "--rate":
                if not v.isdigit() or int(v) not in RATES:
                    raise ValueError(f"row {t[0]}: --rate {v} (500, 1000 or 125)")
                r["rate"] = int(v)
            elif a == "--ab":
                if v not in ("A", "B"):
                    raise ValueError(f"row {t[0]}: --ab {v}")
                r["ab"] = v
            elif a == "--crc":
                if v != "host":
                    raise ValueError(f"row {t[0]}: --crc {v}")
                r["crc_host"] = True
            elif a == "--want":
                if v != "pass" and not (v.startswith("red:") and len(v) > 4):
                    raise ValueError(f"row {t[0]}: --want {v}")
                r["want"] = v
            elif a == "--sp":
                if not v.isdigit() or not 1 <= int(v) <= 99:
                    raise ValueError(f"row {t[0]}: --sp {v}")
                r["sp"] = int(v)
            elif a == "--badcrc":
                if not v.isdigit():
                    raise ValueError(f"row {t[0]}: --badcrc {v}")
                r["badcrc"] = int(v)
            else:
                raise ValueError(f"row {t[0]}: option {a}")
            i += 2
        else:
            r["frames"].append(parse_frame(a, not r["frames"]))
            i += 1
    if not r["frames"]:
        raise ValueError(f"row {t[0]}: no frame")
    if r["badcrc"] is not None and r["badcrc"] >= len(r["frames"]):
        raise ValueError(f"row {t[0]}: --badcrc {r['badcrc']}")
    r["bit"], r["tq"] = RATES[r["rate"]]["bit"], RATES[r["rate"]]["tq"]
    return r


# ---------------------------------------------------------------- expected outcomes
def sig_texts(fr, acked):
    """the sigrok can 0.5.3 annotation texts of one frame in the order the decoder emits them (handle_bit, SRD can
    L417-L483; decode_standard_frame L248-L317; decode_frame_end L180-L245): the fields and the stuff bits (class
    'bit' is not requested). Without ACK the chip's error flag follows the ACK slot: the ACK delimiter reads 0 and the
    END OF FRAME is not seven recessive bits (both warnings)."""
    n, last = fr["dlc"], 18 + 8 * fr["dlc"]
    out, bitnum = [], -1
    for b, st in zip(fr["wire"], fr["is_stuff"]):
        if st:
            out.append(str(b))
            continue
        bitnum += 1
        if bitnum == 0:
            out.append("Start of frame")
        elif bitnum == 11:
            out.append(f"Identifier: {fr['id']} (0x{fr['id']:x})")
        elif bitnum == 13:
            out.append("Identifier extension bit: standard frame")
        elif bitnum == 14:
            out += ["Reserved bit 0: 0", "Remote transmission request: data frame"]
        elif bitnum == 18:
            out.append(f"Data length code: {n}")
        if bitnum == last and n:
            out += [f"Data byte {i}: 0x{v:02x}" for i, v in enumerate(fr["data"])]
        if bitnum == last + 15:
            out.append(f"CRC-15 sequence: 0x{fr['crc']:04x}")
    out.append("CRC delimiter: 1")
    if acked:
        out += ["ACK slot: ACK", "ACK delimiter: 1", "End of frame"]
    else:
        out += ["ACK slot: NACK", "ACK delimiter: 0", "ACK delimiter must be a recessive bit", "End of frame",
                "End of frame (EOF) must be 7 recessive bits"]
    return out


def expect(row):
    """per frame: the frame on the bus, whether the chip must see an ACK (default and late: yes; glitch and nak: no,
    PROFILE 2.7), the dominant bits of the error flag on the bus (6; 7 with the receiver's flag superposed), the
    length of the whole sequence in bit times, the sigrok texts; and the RX records (PROFILE 2.6)"""
    frames, rx = [], []
    for f in row["frames"]:
        e = frame(f["id"], f["data"])
        acked = f["ack"] in ("ack", "late")
        dom = 0 if acked else (FLAG_BITS + 1 if f["eflag"] else FLAG_BITS)
        tail = 1 + EOF_BITS + IFS_BITS if acked else dom + DELIM_BITS + IFS_BITS
        e.update({"ack": f["ack"], "eflag": f["eflag"], "q": f["q"], "acked": acked, "dom": dom,
                  "len": len(e["wire"]) + 2 + tail, "sig": sig_texts(e, acked)})
        frames.append(e)
        rx.append("ok" if acked else "nak")
    return {"frames": frames, "rx": rx}


def push_bits(row):
    """the planned push time of every frame in bit times from peer time 0 (PROFILE 2.6)"""
    e = expect(row)["frames"]
    out, t, acc = [], 0, 0
    for k, f in enumerate(e):
        if k and not f["q"]:
            t += acc + SPACING_BITS
            acc = 0
        out.append(t)
        acc += f["len"]
    return out


# ---------------------------------------------------------------- tx_format (PROFILE 2.6)
def _part_findings(p, where, data_word):
    if not isinstance(p, dict):
        return [f"{where}: a part is an object"]
    if "c" in p:
        if set(p) != {"c"} or not isinstance(p["c"], int) or isinstance(p["c"], bool) or not 0 <= p["c"] <= 0xFFFF:
            return [f"{where}: constant part {p!r}"]
        return []
    if not set(p) <= PART_KEYS or "f" not in p or "w" not in p:
        return [f"{where}: part {p!r} (keys f, w, shl, mul, add, rev, inv)"]
    ok = FIELDS + (DATA_FIELDS if data_word else ())
    if p["f"] not in ok:
        return [f"{where}: field {p['f']!r}" + ("" if data_word or p["f"] not in DATA_FIELDS else " is for data words")]
    for k in ("w", "shl", "mul", "add"):
        if k in p and (not isinstance(p[k], int) or isinstance(p[k], bool) or p[k] < 0):
            return [f"{where}: {k} = {p[k]!r}"]
    for k in ("rev", "inv"):
        if k in p and p[k] not in (0, 1):
            return [f"{where}: {k} = {p[k]!r}"]
    if not 1 <= p["w"] or p["w"] + p.get("shl", 0) > 16:
        return [f"{where}: w = {p['w']}, shl = {p.get('shl', 0)} (1 <= w, w + shl <= 16)"]
    return []


def _word_findings(w, where, data_word):
    if not isinstance(w, list) or not w:
        return [f"{where}: a word is a non-empty list of parts"]
    return [x for p in w for x in _part_findings(p, where, data_word)]


def fmt_findings(fmt):
    """findings of a tx_format that is not well formed ([] = well formed)"""
    if not isinstance(fmt, dict) or set(fmt) != {"head", "data", "tail"}:
        return ["tx_format needs exactly head, data, tail"]
    f = []
    for key in ("head", "tail"):
        if not isinstance(fmt[key], list):
            return [f"tx_format {key} is a list of words"]
        for i, w in enumerate(fmt[key]):
            f += _word_findings(w, f"{key}[{i}]", False)
    d = fmt["data"]
    n_data = 0
    if d is not None:
        if not isinstance(d, dict) or set(d) != {"per_word", "word"} or d["per_word"] not in (1, 2):
            return f + ["tx_format data is null or {per_word: 1|2, word: WORD}"]
        f += _word_findings(d["word"], "data.word", True)
        n_data = 8 // d["per_word"]
    if len(fmt["head"]) + len(fmt["tail"]) + n_data > MAX_WORDS:
        f.append(f"more than {MAX_WORDS} words for a frame of 8 bytes")
    return f


def _words_of(fmt):
    ws = list(fmt.get("head") or []) + list(fmt.get("tail") or [])
    if isinstance(fmt.get("data"), dict):
        ws.append(fmt["data"].get("word") or [])
    return ws


def fmt_uses_crc(fmt):
    if not isinstance(fmt, dict):
        return False
    return any(isinstance(p, dict) and p.get("f") == "crc" for w in _words_of(fmt) if isinstance(w, list) for p in w)


def _word(parts, env):
    v = 0
    for p in parts:
        if "c" in p:
            v |= p["c"]
            continue
        w = p["w"]
        x = (env[p["f"]] * p.get("mul", 1) + p.get("add", 0)) & ((1 << w) - 1)
        if p.get("rev"):
            x = int(format(x, f"0{w}b")[::-1], 2)
        if p.get("inv"):
            x ^= (1 << w) - 1
        v |= x << p.get("shl", 0)
    return v & 0xFFFF


def tx_words(fmt, ident, data):
    """the TX FIFO words of one frame, in push order (PROFILE 2.6); ValueError if the format is not well formed"""
    bad = fmt_findings(fmt)
    if bad:
        raise ValueError(bad[0])
    n = len(data)
    env = {"id": ident, "dlc": n, "n": n, "crc": crc15(body_bits(ident, data))}
    for k in range(8):
        env[f"b{k}"] = data[k] if k < n else 0
    out = [_word(w, env) for w in fmt["head"]]
    d = fmt["data"]
    if d is not None and n:
        pw = d["per_word"]
        chunks = (n + pw - 1) // pw
        for j in range(chunks):
            e2 = dict(env, d0=data[j * pw], d1=data[j * pw + 1] if pw == 2 and j * pw + 1 < n else 0, k=j,
                      last=1 if j == chunks - 1 else 0)
            out.append(_word(d["word"], e2))
    out += [_word(w, env) for w in fmt["tail"]]
    return out

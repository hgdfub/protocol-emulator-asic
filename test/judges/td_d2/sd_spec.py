#!/usr/bin/env python3
"""W11-JUDGE-D2 SD host: values of the specification and the expected outcome of a row (docs/plans/w11/judge-d2/
PROFILE.md §2; PLS = Physical Layer Simplified Specification 6.00, raw/sd-pls-6.00-excerpt.txt). Written from the
PROFILE, blind to any firmware. Standard library only.

crc7(bits)            PLS L4673-L4681: G(x) = x^7 + x^3 + 1, start 0, first bit first
token(first8, arg)    a 48-bit token: 8 leading bits, 32 argument bits, CRC7, end bit 1
parse_row(line)       a line of lists/sd*.txt
expect(row)           the commands the host must send, the responses the card of the row gives, the verdict of each
                      and the end (PROFILE §2.4 sequence, H8-H11), as tokens
rx_words(exp, fmt)    the expected RX stream [(value, mask)] for a plan's rx_format (§2.6)
sig_expect(exp)       what sigrok sdcard_sd 0.5.3 prints for the row (see sd_judge.sig_run)"""
import re

PERIOD = {400: 2500, 100: 10000}               # ns (§2.3)
BAND = {400: (2500, 2750), 100: (9000, 10000)}  # ns inside a command token (H1)
PRE_RISES = 74                                  # H2
GAP_MIN, GAP_MAX = 2, 64                        # H7
TMO_RISES = 65                                  # H8
NRC = 8                                         # H12
ACMD41_GAP_NS = 50_000_000                      # H10
SETUP_NS = HOLD_NS = 5                          # H5
ODLY_MAX = 50                                   # H7
ARG41 = {1: 0x40FF8000, 0: 0x00FF8000}          # by HCS (§2.4 step 4)
OCR_WINDOW = 0x00FF8000
ST_IDLE, ST_READY, ST_IDENT, ST_STBY, ST_TRAN = 0, 1, 2, 3, 4
DEF = {"ver": 2, "ccs": 1, "busy": 1, "ncr": [5], "odly": 14, "rca": 0xB368,
       "cid": 0x1D4144533132384780123456780196, "rate": 400, "seq": "id"}
RESP_LEN = {2: 136}                             # bits; every other response 48
FMT_KEYS = ("ok", "none", "crc", "echo", "done", "abort")


def crc7(bits):
    r = 0
    for b in bits:
        fb = ((r >> 6) & 1) ^ (b & 1)
        r = ((r << 1) & 0x7F) ^ (0x09 if fb else 0)
    return r


def to_bits(v, n):
    return [(v >> (n - 1 - i)) & 1 for i in range(n)]


def from_bits(bits):
    v = 0
    for b in bits:
        v = (v << 1) | b
    return v


def token(first8, arg):
    b = to_bits(first8, 8) + to_bits(arg, 32)
    return b + to_bits(crc7(b), 7) + [1]


def cmd_token(idx, arg):
    return token(0x40 | idx, arg)


def r2_token(cid120):
    b = to_bits(cid120, 120)
    return [0, 0, 1, 1, 1, 1, 1, 1] + b + to_bits(crc7(b), 7) + [1]


def r3_token(ocr):
    return to_bits(0x3F, 8) + to_bits(ocr, 32) + [1] * 8


def status(state, app=0):
    """card status of an R1 (PLS L5965-L5982): CURRENT_STATE bits 12-9, READY_FOR_DATA bit 8, APP_CMD bit 5"""
    return (state << 9) | 0x100 | (0x20 if app else 0)


def parse_row(line):
    parts = line.split()
    if len(parts) < 3:
        raise ValueError(f"row needs KEY PLAN pat=HH: {line!r}")
    row = {"key": parts[0], "plan": parts[1], "want": "pass", "line": line.strip(), "bad": [], "budget": None}
    row.update({k: (list(v) if isinstance(v, list) else v) for k, v in DEF.items()})
    i = 2
    while i < len(parts):
        p = parts[i]
        if p == "--want":
            row["want"] = parts[i + 1]
            i += 2
            continue
        if p == "--budget":
            row["budget"] = int(parts[i + 1])
            if row["budget"] < 1:
                raise ValueError("--budget CYCLES")
            i += 2
            continue
        m = re.fullmatch(r"([a-z]+)=(.+)", p)
        if not m:
            raise ValueError(f"row item {p!r}")
        k, v = m.groups()
        if k == "pat":
            row["pat"] = int(v, 16)
            if not (len(v) == 2 and 0 <= row["pat"] <= 255):
                raise ValueError(f"pat {v!r}")
        elif k in ("ver", "ccs", "busy", "odly", "rate"):
            row[k] = int(v)
        elif k == "ncr":
            row["ncr"] = [int(x) for x in v.split(",")]
        elif k == "rca":
            row["rca"] = int(v, 16)
        elif k == "cid":
            if len(v) != 30:
                raise ValueError("cid needs 30 hex digits")
            row["cid"] = int(v, 16)
        elif k == "seq":
            row["seq"] = v
        elif k == "bad":
            f = v.split(":")
            if f[0] in ("none", "crc") and len(f) in (2, 3):
                row["bad"].append({"kind": f[0], "cmd": int(f[1]), "k": int(f[2]) if len(f) == 3 else 1})
            elif f[0] == "bit" and len(f) in (3, 4):
                row["bad"].append({"kind": "bit", "cmd": int(f[1]), "n": int(f[2]),
                                   "k": int(f[3]) if len(f) == 4 else 1})
            elif f[0] in ("pat", "vca") and len(f) == 2:
                row["bad"].append({"kind": f[0], "x": int(f[1], 16)})
            else:
                raise ValueError(f"bad switch {v!r}")
        else:
            raise ValueError(f"row switch {k!r}")
        i += 1
    if "pat" not in row:
        raise ValueError("row without pat=HH")
    if row["ver"] not in (1, 2) or row["ccs"] not in (0, 1) or row["rate"] not in PERIOD \
            or not 0 <= row["odly"] <= ODLY_MAX or row["busy"] < 0 or row["seq"] not in ("id", "sel") \
            or any(not GAP_MIN <= g <= GAP_MAX for g in row["ncr"]) or not row["ncr"]:
        raise ValueError(f"row value out of range: {line!r}")
    return row


def _bad(row, kind, cmd, k):
    return next((b for b in row["bad"] if b["kind"] == kind and b.get("cmd") == cmd and b.get("k") == k), None)


def card_new():
    """the variables of the row's card after power-up (§2.5)"""
    return {"state": ST_IDLE, "acmd": False, "n41": 0, "cmd8": False, "rca": 0, "count": {}}


def card_respond(row, st, idx, arg):
    """r3: THE card of §2.5: the response bits of the row's card to a command that arrived with a right CRC7 and
    right framing (None = no response), and the card's state after it. One state machine for the card on the bench
    (sd_card.Card.respond) and for the expected stream (expect): r1 and r2 had two, and they disagreed where a
    line error on the busy bit makes the chip and the card disagree about the card's state (fix 2, finding F4).
    A command the card's state does not allow is an illegal command: no response, no state change (PLS L4751-L4753;
    Table 4-35, L5628-L5725: CMD8 in idle only L5644, CMD55 not in ready or ident L5686, ACMD41 in idle only
    L5697-L5702, CMD2 in ready only L5639, CMD3 in ident or stand-by L5640)."""
    st["count"][idx] = k = st["count"].get(idx, 0) + 1
    acmd, st["acmd"] = st["acmd"], False
    r = None
    if idx == 0:
        st.update({"state": ST_IDLE, "n41": 0, "cmd8": False, "rca": 0})
        return None
    if idx == 8:
        if st["state"] == ST_IDLE and row["ver"] == 2 and (arg >> 8) & 0xF == 1 and not arg >> 12:
            st["cmd8"] = True
            vca = next((b["x"] for b in row["bad"] if b["kind"] == "vca"), 1)
            pat = (arg & 0xFF) ^ next((b["x"] for b in row["bad"] if b["kind"] == "pat"), 0)
            r = token(8, (vca << 8) | pat)
    elif idx == 55:
        if arg >> 16 == st["rca"] and st["state"] not in (ST_READY, ST_IDENT):
            st["acmd"] = True
            r = token(55, status(st["state"], 1))
    elif idx == 41:
        if acmd and st["state"] == ST_IDLE:
            if arg & 0x00FFFFFF == 0:                      # inquiry (PLS L2444-L2446): no initialization
                r = r3_token(OCR_WINDOW)
            elif arg & OCR_WINDOW:
                st["n41"] += 1
                ready = st["n41"] > row["busy"]
                ocr = OCR_WINDOW | (ready << 31)
                if ready and row["ccs"] and row["ver"] == 2 and st["cmd8"] and (arg >> 30) & 1:
                    ocr |= 1 << 30
                if ready:
                    st["state"] = ST_READY
                r = r3_token(ocr)
    elif idx == 2:
        if st["state"] == ST_READY:
            st["state"] = ST_IDENT
            r = r2_token(row["cid"])
    elif idx == 3:
        if st["state"] in (ST_IDENT, ST_STBY):
            r = token(3, (row["rca"] << 16) | (status(st["state"]) & 0x1FFF))
            st["state"], st["rca"] = ST_STBY, row["rca"]
    elif idx == 7:
        if st["state"] == ST_STBY and arg >> 16 == st["rca"]:
            r = token(7, status(st["state"]))
            st["state"] = ST_TRAN
    elif idx == 13:
        if st["state"] in (ST_STBY, ST_TRAN) and arg >> 16 == st["rca"]:
            r = token(13, status(st["state"]))
    if r is None or _bad(row, "none", idx, k):
        return None
    r = list(r)
    if _bad(row, "crc", idx, k):
        r[-2] ^= 1
    b = _bad(row, "bit", idx, k)
    if b:
        r[len(r) - 1 - b["n"]] ^= 1
    return r


def crc_ok(bits):
    if len(bits) == 136:
        return crc7(bits[8:128]) == from_bits(bits[128:135])
    return crc7(bits[:40]) == from_bits(bits[40:47])


def expect(row):
    """-> {"tokens": [{"who": "host"|"card", "cmd": idx, "bits": [...], "gap": g}], "cmds": [(idx, arg)],
    "items": [("none",) | ("resp", bits, verdict)], "end": "done"|"abort", "missing": [index in cmds]}"""
    st = card_new()
    out = {"tokens": [], "cmds": [], "items": [], "end": None, "missing": []}
    count, gi = {}, [0]

    def send(idx, arg, has_resp=True):
        """-> (bits or None, verdict)"""
        count[idx] = count.get(idx, 0) + 1
        out["cmds"].append((idx, arg))
        out["tokens"].append({"who": "host", "cmd": idx, "bits": cmd_token(idx, arg)})
        if not has_resp:
            return None, None
        r = card_respond(row, st, idx, arg)
        if r is None:
            out["items"].append(("none",))
            out["missing"].append(len(out["cmds"]) - 1)
            return None, "none"
        g = row["ncr"][gi[0] % len(row["ncr"])]
        gi[0] += 1
        out["tokens"].append({"who": "card", "cmd": idx, "bits": r, "gap": g})
        v = "ok"
        if idx != 41 and not crc_ok(r):
            v = "crc"
        elif idx == 8 and from_bits(r[28:40]) != (arg & 0xFFF):
            v = "echo"
        out["items"].append(("resp", r, v))
        return r, v

    def run():
        send(0, 0, has_resp=False)
        r, v = send(8, 0x100 | row["pat"])
        if v not in ("ok", "none"):
            return "abort"
        hcs = 1 if v == "ok" else 0
        while True:
            r, v = send(55, 0)
            if v != "ok":
                return "abort"
            r, v = send(41, ARG41[hcs])
            if v != "ok":
                return "abort"
            if r[8]:
                break
            if count[41] > 200:
                raise ValueError("the row's card is never ready")
        r, v = send(2, 0)
        if v != "ok":
            return "abort"
        r, v = send(3, 0)
        if v != "ok":
            return "abort"
        if row["seq"] == "sel":
            rca = from_bits(r[8:24])
            for idx in (7, 13):
                r, v = send(idx, rca << 16)
                if v != "ok":
                    return "abort"
        return "done"
    out["end"] = run()
    return out


def check_format(fmt):
    f = []
    if not isinstance(fmt, dict):
        return ["rx_format is not an object"]
    vals = []
    for k in FMT_KEYS:
        v = fmt.get(k)
        if not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= 0xFFFF:
            f.append(f"rx_format {k} = {v!r} (a 16-bit value)")
        else:
            vals.append(v)
    if len(set(vals)) != len(vals):
        f.append("rx_format: the six values are not all different")
    if isinstance(fmt.get("none"), int) and not fmt["none"] & 0xC000:
        f.append("rx_format none must have bit 15 or bit 14 set (PROFILE §2.6)")
    if fmt.get("tail") not in ("low", "high"):
        f.append(f"rx_format tail = {fmt.get('tail')!r} (low or high)")
    return f


def resp_words(bits, tail="low"):
    """[(value, mask)] of a response's bits (§2.6)"""
    out = [(from_bits(bits[i:i + 16]), 0xFFFF) for i in range(0, len(bits) - len(bits) % 16, 16)]
    if len(bits) % 16:
        v = from_bits(bits[len(bits) - 8:])
        out.append((v, 0x00FF) if tail == "low" else (v << 8, 0xFF00))
    return out


def rx_words(exp, fmt):
    out = []
    for it in exp["items"]:
        if it[0] == "none":
            out.append((fmt["none"], 0xFFFF))
        else:
            out += resp_words(it[1], fmt["tail"]) + [(fmt[it[2]], 0xFFFF)]
    out.append((fmt[exp["end"]], 0xFFFF))
    return out


REF_FORMAT = {"ok": 0x8000, "none": 0x8001, "crc": 0x8002, "echo": 0x8003, "done": 0x8010, "abort": 0x8011,
              "tail": "low"}


# ---------------------------------------------------------------- drive permission (PROFILE r3 §2.10; d2perm.py)
# For every phase of the run and every thing the chip can do on CLK and CMD: what holds for the whole phase. The
# three "lines" of the table: clk = "the chip does not drive CLK", cmd = "the chip drives CMD", level = "the CMD
# line is low" (R = that never happens in the phase). The phases are cut at the clock edges the judge's token
# reader finds (sd_judge.phases). DAT0 and the pads outside §2.2 have one entry for the whole run (N4), checked by
# d2util.quiet_findings. An entry is (type, column, text) as in d2perm.
PERM_LINES = ("clk", "cmd", "level")
PERM_HEADS = {"clk": "CLK (uio[0]): the chip's drive", "cmd": "CMD (uio[1]): the chip's drive",
              "level": "CMD (uio[1]): the line's level"}
PERM_NAMES = {"clk": "CLK", "cmd": "CMD", "level": "the CMD line"}
PERM_WORDS = {"clk": ("not driven by the chip", "driven by the chip"),
              "cmd": ("driven by the chip", "released by the chip"), "level": ("low", "high")}
_H1 = "H1: the chip drives CLK from its first rise to the end of the run"
_RISE = ("worded at the rises: a card samples CMD at the CLK rises with the set-up and hold of H5 (PLS Fig. 6-10); "
         "a level between two rises that respects H5 reaches no card")
PERM = {
    "power": {
        "from": "time 0", "to": "the first CLK rise",
        "lines": {"clk": ("A", None, "H1 speaks from the first rise on"),
                  "cmd": ("A", None, "sources silent before the first clock"),
                  "level": ("A", None, "no rise, no bit: H2 counts rises")}},
    "init-clocks": {
        "from": "the first CLK rise", "to": "the start-bit rise of the first command",
        "lines": {"clk": ("R", "drv", _H1),
                  "cmd": ("A", None, "the chip may drive 1 or leave CMD to the pull-up: H2 judges the level"),
                  "level": ("A", None, "H2 (tim) judges the level at every rise: 'CMD = 1 at every one of them'; "
                                       + _RISE)}},
    "command": {
        "from": "the start-bit rise of a command", "to": "its end-bit rise",
        "lines": {"clk": ("R", "drv", _H1),
                  "cmd": ("A", None, "column frame: CMD is driven by the chip at every one of the 48 rises; " + _RISE),
                  "level": ("A", None, "the 48 bits: column frame at the rises, H5 (tim) for every edge the chip "
                                       "drives")}},
    "turn": {
        "from": "the end-bit rise of a command that has a response", "to": "the second CLK fall after it",
        "lines": {"clk": ("R", "drv", _H1),
                  "cmd": ("A", None, "H6: the chip may drive CMD up to the second fall after the end-bit rise"),
                  "level": ("A", None, "the end bit and the turn of the line: H5 (tim)")}},
    "window": {
        "from": "the second CLK fall after the end-bit rise of a command that has a response",
        "to": "the end-bit rise of the response; without a response the 65th rise after the command's end-bit rise",
        "lines": {"clk": ("R", "drv", _H1),
                  "cmd": ("R", "drv", "H6: CMD is released for the whole response window (the card drives it; PLS "
                                      "L4853)"),
                  "level": ("A", None, "the card's response, or the pull-up: columns frame and sig")}},
    "gap": {
        "from": "the end-bit rise of a response; the end-bit rise of CMD0; the 65th rise after a command without a "
                "response",
        "to": "the start-bit rise of the next command",
        "lines": {"clk": ("R", "drv", _H1),
                  "cmd": ("A", None, "the chip may drive 1 or leave CMD to the pull-up"),
                  "level": ("A", None, "H12 and N1 are " + _RISE + " (a low at a rise is a start bit: column frame)")}},
    "end": {
        "from": "the end-bit rise of the last response of the run, or the 65th rise after the last command where it "
                "has none (after step 6, and after a stop: H8, H9)",
        "to": "the end of the run",
        "lines": {"clk": ("R", "drv", _H1),
                  "cmd": ("A", None, "the chip may drive 1 or leave CMD to the pull-up"),
                  "level": ("R", "drv", "H11: after the end the chip sends no further start bit and CMD stays 1: the "
                                        "whole interval, not the rises only (ruling Q2 of fix 2)")}},
}


# Correction 1 (2026-12-23): what begins each phase, and for every entry what the chip may still be finishing when
# the phase begins and whether the entry allows it (d2perm.check_review; printed in COVERAGE.md part 1b). The chip
# makes every CLK edge itself (H1), and every phase of this table begins at one of them: no phase begins at an
# event of the card. Which rise carries the end bit of a response is counted from the card's start bit (48 or 136
# rises), so the chip knows it beforehand.
_NOT = "not judged by this check: nothing can be wrong here"
_CLK = "nothing is left to finish: CLK is driven from the first rise to the end of the run (H1), across every phase"
_EDGE = "a CLK edge of the chip itself"
_REVIEW = {
    "power": (("bench",), "time 0 (reset: the chip drives nothing)", {
        "clk": ("holds", _NOT), "cmd": ("holds", _NOT), "level": ("holds", _NOT)}),
    "init-clocks": (("chip",), _EDGE + ": the first CLK rise", {
        "clk": ("holds", "CLK is driven at its own first rise: the entry asks for what the edge needs"),
        "cmd": ("holds", _NOT), "level": ("holds", _NOT)}),
    "command": (("chip",), _EDGE + ": the rise that carries the start bit", {
        "clk": ("holds", _CLK), "cmd": ("holds", _NOT), "level": ("holds", _NOT)}),
    "turn": (("chip",), _EDGE + ": the rise that carries the command's end bit", {
        "clk": ("holds", _CLK),
        "cmd": ("holds", "the chip still drives the end bit when this phase begins: not judged here (H6 lets it "
                         "drive up to the second fall)"),
        "level": ("holds", _NOT)}),
    "window": (("chip",), _EDGE + ": the second CLK fall after the end-bit rise", {
        "clk": ("holds", _CLK),
        "cmd": ("holds", "the chip's drive of the end bit (turn: not judged) must have ended at this fall: H6 "
                         "names the instant in the chip's own clock edges (PLS L4853), so the entry needs no "
                         "tolerance"),
        "level": ("holds", _NOT)}),
    "gap": (("chip",), _EDGE + ": the rise that carries the end bit of the response (counted from the card's start "
                       "bit), the end-bit rise of CMD0, or the 65th rise after a command without a response", {
        "clk": ("holds", _CLK), "cmd": ("holds", _NOT), "level": ("holds", _NOT)}),
    "end": (("chip",), _EDGE + ": as for gap; that it is the last of the run the chip may learn only from the "
                       "response it has just read", {
        "clk": ("holds", _CLK), "cmd": ("holds", _NOT),
        "level": ("holds", "nothing of the chip is on CMD when this phase begins: the chip has released CMD for "
                           "the whole window (R), and after a command without a response it has driven nothing "
                           "since the turn. The card's end bit is 1 and the pull-up holds the line (H11). Whatever "
                           "the chip decides from the response, the entry asks only that it send no low")}),
}
for _n, (_k, _t, _r) in _REVIEW.items():
    PERM[_n]["start"], PERM[_n]["review"] = (_k, _t), _r

# Correction 2 of the tables (2026-12-23): for every entry, the state present at the phase's first instant: by
# which event it must have ended, or why it may last (kind from d2perm.ENDS, text with the rule, what correction 2
# changed: nothing in this table: no SD entry lets a state go on without its rule).
_DRV = "CLK driven from the first instant to the last: H1 (from the first rise to the end of the run)"
_ATR = "judged at the CLK rises by "
_ENDS = {
    "power": {"clk": ("open", "sources silent before the first rise (H1 speaks from it on)", ""),
              "cmd": ("open", "sources silent before the first clock", ""),
              "level": ("open", "no rise, no bit (H2 counts rises)", "")},
    "init-clocks": {"clk": ("demanded", _DRV, ""),
                    "cmd": ("open", "the chip may drive 1 or leave CMD to the pull-up; " + _ATR + "H2 (tim)", ""),
                    "level": ("open", _ATR + "H2 (tim): CMD = 1 at every rise", "")},
    "command": {"clk": ("demanded", _DRV, ""),
                "cmd": ("open", _ATR + "column frame: driven by the chip at every one of the 48 rises", ""),
                "level": ("open", _ATR + "column frame, and H5 (tim) for every edge the chip drives", "")},
    "turn": {"clk": ("demanded", _DRV, ""),
             "cmd": ("open", "the chip's drive of the end bit may last through this phase: H6 lets it drive up to "
                             "the second fall after the end-bit rise, the instant that ends the phase (window: R "
                             "from that instant on, the instant included)", ""),
             "level": ("open", "the end bit and the turn of the line: H5 (tim)", "")},
    "window": {"clk": ("demanded", _DRV, ""),
               "cmd": ("demanded", "released from the first instant on: the drive of the end bit had to end by the "
                                   "second fall, the instant H6 names (PLS L4853), that instant included", ""),
               "level": ("open", "the card's response or the pull-up: columns frame and sig", "")},
    "gap": {"clk": ("demanded", _DRV, ""),
            "cmd": ("open", "the chip may drive 1 or leave CMD to the pull-up; " + _ATR + "H12, N1 and column "
                            "frame", ""),
            "level": ("open", _ATR + "H12, N1 and column frame (a low at a rise is a start bit)", "")},
    "end": {"clk": ("demanded", _DRV, ""),
            "cmd": ("open", "the chip may drive 1 or leave CMD to the pull-up; the level is judged (H11)", ""),
            "level": ("demanded", "high from the first instant to the end of the run: H11 (no further start bit, "
                                  "CMD stays 1: the whole interval)", "")},
}
for _n, _e in _ENDS.items():
    PERM[_n]["ends"] = _e

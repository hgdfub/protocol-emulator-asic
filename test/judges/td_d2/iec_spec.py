#!/usr/bin/env python3
"""W11-JUDGE-D2 Commodore serial bus controller: values of the specification and the expected outcome of a row
(docs/plans/w11/judge-d2/PROFILE.md §3; PRG = C64 Programmer's Reference Guide, raw/c64-prg-figure-6-4.txt).
Written from the PROFILE, blind to any firmware. Standard library only. Times in ns.

parse_row(line)       a line of lists/iec*.txt (the switch ref=KNOB:US,... sets knobs of the reference controller
                      iec_ref and has no effect on a run with a chip: peer calibration rows only)
expect(row)           the bytes on the bus (value, under ATN, EOI), the bytes the device receives and sends, the RX
                      items and the end record
tx_words(row, fmt)    the TX words the bench pushes (§3.7)
rx_items(words, fmt)  popped words -> items; rx_expect(exp, fmt) the expected items
gpib_label(b, atn)    the text sigrok iec 0.5.3 prints for a byte (SRD iec L83-L115)"""
import re

US = 1000
TAT_MAX, TNE_MAX, TS_MIN, TV_MIN, TF_MAX = 1000 * US, 200 * US, 20 * US, 20 * US, 1000 * US
TR_MIN, TBB_MIN, TYE_MIN, TEI_MIN, TRY_MAX = 20 * US, 100 * US, 200 * US, 60 * US, 60 * US
TTK_MIN, TTK_MAX, TFR_MIN = 20 * US, 100 * US, 60 * US
NODEV_MIN, NODEV_MAX, IDLE_MAX = 1000 * US, 2000 * US, 1000 * US      # C2, C10 (the upper bounds are the profile's)
BAND = {"nom": {"ts": (60 * US, 80 * US), "tv": (20 * US, 30 * US)},
        "fast": {"ts": (20 * US, 25 * US), "tv": (20 * US, 25 * US)}}
MARK_OK, MARK_EOI, MARK_NODEV, MARK_FRAME, MARK_RTMO = 0x00, 0x40, 0x80, 0x03, 0x02
DEV_T = {"tat": 100, "th": 80, "tf": 20, "tye": 250, "tei": 80, "tdc": 30, "tda": 80, "tne": 40, "try": 30,
         "ts": 70, "tv": 60, "tbb": 150, "tfr": 60}                  # us (§3.6)
TAGS = ("atn", "eoi", "rel", "turn", "idle")
REF_SW = ("go_low", "go_fall", "idle", "idle_hold")                # ref=KNOB:US,...: knobs of the reference controller
TAGSETS = {"": {"atn"}, "r": {"atn", "rel"}, "t": {"atn", "rel", "turn"}, "i": {"atn", "rel", "idle"}}
REF_TX = {"byte_shift": 0, "atn": 8, "eoi": 9, "rel": 10, "turn": 11, "idle": 12}
REF_RX = {"data": {"mask": 0xFF00, "match": 0x0000, "shift": 0}, "mark": {"mask": 0xFF00, "match": 0x8000, "shift": 0},
          "eoi_mark": "after"}


def parse_row(line):
    parts = line.split()
    if len(parts) < 3:
        raise ValueError(f"row needs KEY PLAN STEP...: {line!r}")
    row = {"key": parts[0], "plan": parts[1], "want": "pass", "line": line.strip(), "steps": [], "dev": 8,
           "say": [], "t": dict(DEV_T), "noack": None, "mute": False, "rate": "nom", "budget": None, "ref": {}}
    i = 2
    while i < len(parts):
        p = parts[i]
        i += 1
        if p == "--want":
            row["want"] = parts[i]
            i += 1
            continue
        if p == "--budget":
            row["budget"] = int(parts[i])
            if row["budget"] < 1:
                raise ValueError("--budget CYCLES")
            i += 1
            continue
        m = re.fullmatch(r"([ad]):([0-9A-Fa-f]{2})(?:/([rtie]))?", p)
        if m:
            kind, byte, tag = m.group(1), int(m.group(2), 16), m.group(3) or ""
            if kind == "a":
                if tag not in TAGSETS:
                    raise ValueError(f"step {p!r}")
                tags = set(TAGSETS[tag])
            else:
                if tag not in ("", "e"):
                    raise ValueError(f"step {p!r}")
                tags = {"eoi"} if tag else set()
            row["steps"].append({"byte": byte, "tags": tags})
            continue
        if p == "mute":
            row["mute"] = True
            continue
        m = re.fullmatch(r"([a-z]+)=(.+)", p)
        if not m:
            raise ValueError(f"row item {p!r}")
        k, v = m.groups()
        if k == "dev":
            row["dev"] = None if v == "none" else int(v)
        elif k == "say":
            row["say"] = [int(x, 16) for x in v.split(",")]
        elif k in DEV_T:
            row["t"][k] = int(v)
        elif k == "noack":
            row["noack"] = int(v)
        elif k == "rate":
            if v not in BAND:
                raise ValueError(f"rate {v!r}")
            row["rate"] = v
        elif k == "ref":
            for item in v.split(","):
                m = re.fullmatch(r"([a-z_]+):(\d+)", item)
                if not m or m.group(1) not in REF_SW or int(m.group(2)) < 1:
                    raise ValueError(f"ref switch {item!r} (one of {', '.join(REF_SW)}; KNOB:MICROSECONDS)")
                row["ref"][m.group(1)] = int(m.group(2))
        else:
            raise ValueError(f"row switch {k!r}")
    if not row["steps"] or "atn" not in row["steps"][0]["tags"] or len(row["steps"]) > 8:
        raise ValueError(f"row steps (1 to 8, the first under ATN): {line!r}")
    if row["dev"] is not None and not 4 <= row["dev"] <= 30:
        raise ValueError("dev 4 to 30 or none")
    return row


def expect(row):
    """-> {"bus": [(byte, atn, eoi)], "by": ["chip"|"dev"], "recv": [(byte, atn, eoi)] the device receives,
    "sent": [(byte, eoi)] the device sends, "items": [("data", byte, eoi) | ("mark", code)], "groups": number of
    ATN falls, "nodev": bool, "stuck": None | "frame"}"""
    out = {"bus": [], "by": [], "recv": [], "sent": [], "items": [], "groups": 0, "nodev": False, "stuck": None,
           "steps": []}
    if row["dev"] is None:
        out.update({"groups": 1, "nodev": True, "items": [("mark", MARK_NODEV)]})
        return out
    listening = armed = atn_low = False
    n_recv = 0
    for si, s in enumerate(row["steps"]):
        b, tags = s["byte"], s["tags"]
        atn, eoi = "atn" in tags, "eoi" in tags
        if atn and not atn_low:
            out["groups"] += 1
            atn_low = True
        n_recv += 1
        out["bus"].append((b, atn, eoi))
        out["by"].append("chip")
        out["steps"].append(si)
        acked = atn or listening
        if row["noack"] == n_recv or not acked:
            out["items"].append(("mark", MARK_FRAME))
            out["stuck"] = "frame"
            return out
        out["recv"].append((b, atn, eoi))
        if atn:
            if b == 0x20 | row["dev"]:
                listening = True
            elif b == 0x3F:
                listening = False
            elif b == 0x40 | row["dev"]:
                armed = True
            elif b == 0x5F or 0x40 <= b < 0x5F:
                armed = False
        if "rel" in tags:
            atn_low = False
        if "turn" in tags:
            if not armed:
                raise ValueError(f"row {row['key']}: a turnaround without TALK to the device never ends")
            if row["mute"]:
                out["items"].append(("mark", MARK_RTMO))
            else:
                for j, v in enumerate(row["say"]):
                    last = j == len(row["say"]) - 1
                    out["bus"].append((v, False, last))
                    out["by"].append("dev")
                    out["steps"].append(si)
                    out["sent"].append((v, last))
                    out["items"].append(("data", v, last))
                if not row["say"]:
                    raise ValueError("a talking device needs say=")
        if "idle" in tags:
            out["items"].append(("mark", MARK_OK))
    return out


def gpib_label(b, atn):
    s = " "
    if atn:
        s = {0x01: "GTL", 0x04: "SDC", 0x05: "PPC", 0x08: "GET", 0x09: "TCT", 0x11: "LLO", 0x14: "DCL", 0x15: "PPU",
             0x18: "SPE", 0x19: "SPD"}.get(b, s)
        if b == 0x3F:
            s = "UNL"
        if b == 0x5F:
            s = "UNT"
        if 0x1F < b < 0x3F:
            s = "L" + chr(b + 0x10)
        if 0x3F < b < 0x5F:
            s = "T" + chr(b - 0x10)
        if 0x5F < b < 0x70:
            s = "R" + chr(b - 0x30)
        if 0xDF < b < 0xF0:
            s = "C" + chr(b - 0xB0)
        if b > 0xEF:
            s = "O" + chr(b - 0xC0)
    else:
        if 0x1F < b < 0x7F:
            s = chr(b)
        if b == 0x0A:
            s = "LF"
        if b == 0x0D:
            s = "CR"
    return s


def check_tx_format(fmt):
    if not isinstance(fmt, dict):
        return ["tx_format is not an object"]
    f, used = [], set()
    bs = fmt.get("byte_shift")
    if not isinstance(bs, int) or isinstance(bs, bool) or not 0 <= bs <= 8:
        return [f"tx_format byte_shift = {bs!r} (0 to 8)"]
    used |= set(range(bs, bs + 8))
    for k in TAGS:
        v = fmt.get(k)
        if not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= 15 or v in used:
            f.append(f"tx_format {k} = {v!r} (a free bit, 0 to 15)")
        else:
            used.add(v)
    return f


def tx_words(row, fmt):
    return [(s["byte"] << fmt["byte_shift"]) | sum(1 << fmt[t] for t in s["tags"]) for s in row["steps"]]


def check_rx_format(fmt):
    if not isinstance(fmt, dict):
        return ["rx_format is not an object"]
    f = []
    for k in ("data", "mark"):
        d = fmt.get(k)
        if not isinstance(d, dict) or any(not isinstance(d.get(x), int) or isinstance(d.get(x), bool)
                                          for x in ("mask", "match", "shift")):
            return [f"rx_format {k} needs mask, match, shift"]
        if not 0 <= d["shift"] <= 8 or d["match"] & ~d["mask"] or (d["mask"] >> d["shift"]) & 0xFF:
            f.append(f"rx_format {k}: the byte's 8 bits at shift {d['shift']} must lie outside the mask, the match "
                     f"inside it")
    if not f:
        both = fmt["data"]["mask"] & fmt["mark"]["mask"]
        if not (fmt["data"]["match"] ^ fmt["mark"]["match"]) & both:
            f.append("rx_format: a word could be both a data record and a mark (§3.7)")
    if fmt.get("eoi_mark") not in ("before", "after"):
        f.append(f"rx_format eoi_mark = {fmt.get('eoi_mark')!r} (before or after)")
    return f


def rx_items(words, fmt):
    """-> ([("data", byte) | ("mark", code)], findings)"""
    out, f = [], []
    for i, w in enumerate(words):
        isd = w & fmt["data"]["mask"] == fmt["data"]["match"]
        ism = w & fmt["mark"]["mask"] == fmt["mark"]["match"]
        if isd == ism:
            f.append(f"RX word {i} = 0x{w:04X} is {'both a data record and a mark' if isd else 'neither'}")
            break
        k = "data" if isd else "mark"
        out.append((k, (w >> fmt[k]["shift"]) & 0xFF))
    return out, f


def rx_expect(exp, fmt):
    out = []
    for it in exp["items"]:
        if it[0] == "mark":
            out.append(("mark", it[1]))
        elif it[2]:
            pair = [("data", it[1]), ("mark", MARK_EOI)]
            out += pair if fmt["eoi_mark"] == "after" else pair[::-1]
        else:
            out.append(("data", it[1]))
    return out


def ref_rx_words(items):
    """the reference controller's RX stream in REF_RX"""
    return [(0x8000 | it[1]) if it[0] == "mark" else it[1] for it in items]


# ---------------------------------------------------------------- drive permission (PROFILE r3 §3.11; d2perm.py)
# For every phase of an exchange and each of the three lines: what the chip may do on the line for the whole phase.
# The phases are cut at the events the judge's walk finds (iec_judge.Walk); the times between the events are the
# business of the timing rules (column tim), what a line does between two events is the business of this table.
# An entry is (type, column, text); the types are d2perm's (P pulled throughout, R never pulled, U one pull at
# most, F a pull left from the phase before may end once and nothing else, "!" = and so at the end of the phase,
# "<" = and ended before the event that ends the phase, G = P under ATN and R without, A = not judged here, with
# the reason). Correction 2 (2026-12-23): what the table is derived from is PROFILE §1.3 (D1 to D5); every entry
# says in _ENDS by which event the state present at the phase's first instant must have ended, or why it may last. "by construction" = the event that ends the phase is this line's next change, so the
# entry cannot fail; it is listed so that no line of any phase is without an entry.
PERM_LINES = ("atn", "clk", "data")
PERM_HEADS = {"atn": "ATN (uio[4])", "clk": "CLK (uio[5])", "data": "DATA (uio[6])"}
PERM_NAMES = {"atn": "the chip's ATN pull", "clk": "the chip's CLK pull", "data": "the chip's DATA pull"}
_C1D = "C1: DATA is released for a byte under ATN (KRN L43 releases it after the CLK pull): no new DATA pull"
_C7D = "C7: after bit 7 DATA is released; C8: the chip waits for the listener's DATA fall: no new DATA pull"
_C8B = ("; C8: the chip waits for the listener's data accepted, which is on DATA ('the DATA line falls after the "
        "chip has released DATA'): the pull of a 0 in bit 7 has ended before ")
_LSN = ("C11: the chip releases CLK and is the listener; C12: the device, the talker, owns CLK (PRG fig F19-F22): "
        "no rule has the chip pull CLK before the next byte under ATN (C1)")
_LSA = "the chip is the listener: ATN stays released until the next byte under ATN (C9, C1)"
PERM = {
    "bus-free": {
        "from": "time 0; an idle instant (C10); the chip's DATA release that ends the listener role (C17)",
        "to": "the chip's next ATN pull (or its next ready to send, where the next byte is not under ATN)",
        "lines": {"atn": ("R", "drv", "by construction: the ATN pull ends the phase"),
                  "clk": ("A", None, "sources silent: C1 names the CLK pull with the ATN pull and gives no order "
                                     "(KRN L161-L165 pulls CLK before ATN); C10: what the chip pulls after the idle "
                                     "instant belongs to the next byte"),
                  "data": ("A", None, "sources silent before the ATN pull (C1 speaks from the ATN pull on; C10 as "
                                      "for CLK)")}},
    "atn-lead": {
        "from": "the chip's ATN pull", "to": "the chip's CLK pull (empty where CLK is pulled already)",
        "lines": {"atn": ("P", "drv", "C1, C9: ATN stays pulled until the byte tagged REL is accepted"),
                  "clk": ("R", "drv", "by construction: the CLK pull ends the phase"),
                  "data": ("F", "drv", _C1D + "; a pull left from before the ATN pull may last to the CLK "
                                         "pull (KRN L42-L43) and ends in atn-wait")}},
    "atn-wait": {
        "from": "the chip's CLK pull after an ATN pull", "to": "ready to send (the chip's CLK release, C3)",
        "lines": {"atn": ("P", "drv", "C1, C9"),
                  "clk": ("P", "drv", "by construction: the CLK release ends the phase"),
                  "data": ("F<", "drv", _C1D + "; C2, C3: the device's answer to ATN is on DATA, and at ready to "
                                          "send the chip has acted on it: a DATA pull left from before the ATN pull "
                                          "has ended before ready to send")}},
    "nodev-wait": {
        "from": "the chip's ATN pull, in a row without a device",
        "to": "1000 us after it (C2: the earliest release)",
        "lines": {"atn": ("A", None, "C2's T_nodev (tim) judges the ATN release: 1000 to 2000 us after the ATN fall"),
                  "clk": ("U!", "tim", "C1: CLK is pulled for a byte under ATN; C2: released no earlier than 1000 us "
                                       "after the ATN fall (KRN L42-L46: CLK is low through the wait)"),
                  "data": ("F", "drv", _C1D + "; C2: DATA high at 1000 us is how the chip knows no device is there")}},
    "nodev-rel": {
        "from": "1000 us after the ATN fall, in a row without a device",
        "to": "2000 us after the ATN fall, or the chip's ATN release where that is later (a bench run ends before "
              "that: about 500 us after the record `nodev` is popped)",
        "lines": {"atn": ("F!", "tim", "C2: ATN released no later than 2000 us after the ATN fall (T_nodev), and not "
                                       "pulled again (X4)"),
                  "clk": ("F!", "tim", "C2: CLK released no later than 2000 us after the ATN fall, and not pulled "
                                       "again (X4)"),
                  "data": ("R", "drv", "X4: nothing more on the bus after device not present; C1")}},
    "rts-wait": {
        "from": "ready to send (the chip's CLK release, C3)",
        "to": "the chip's CLK pull that starts the byte (C5, C6)",
        "lines": {"atn": ("G", "drv", "C1, C9"),
                  "clk": ("R", "drv", "by construction: the CLK pull ends the phase"),
                  "data": ("R", "tim", "X2: no DATA change with CLK released; C1, C7: DATA is released before ready "
                                       "to send (C4: the chip waits here for the DATA line to rise)")}},
    "byte": {
        "from": "the chip's CLK pull that starts the byte", "to": "the chip's CLK pull after bit 7",
        "lines": {"atn": ("G", "drv", "C1, C9"),
                  "clk": ("A", None, "the eight bit cells: T_S and T_V of C7 (tim) judge every CLK change here"),
                  "data": ("A", None, "C7 and X2 (tim) judge every DATA change here: the whole of each CLK-high time "
                                      "and the last 20 us of each CLK-low time; in the rest of a CLK-low time DATA "
                                      "is set (C7)")}},
    "ack-wait": {
        "from": "the chip's CLK pull after bit 7", "to": "the device's data accepted (its DATA pull, C8)",
        "lines": {"atn": ("G", "drv", "C9: ATN is released at least 20 us after data accepted, not before"),
                  "clk": ("P", "drv", "C7: after bit 7 CLK low; C3: ready to send at least 100 us after data accepted"),
                  "data": ("F", "drv", _C7D)}},
    "ack-hold": {
        "from": "the device's data accepted",
        "to": "the chip's next ready to send, its ATN release (tag REL), or its ATN pull where the next byte opens "
              "an ATN group while the chip is the talker (C1)",
        "lines": {"atn": ("G", "drv", "by construction where the ATN release ends the phase; C1, C9 otherwise"),
                  "clk": ("P", "drv", "C3: CLK stays low until ready to send (T_BB); C9: the talker keeps CLK low"),
                  "data": ("F<", "drv", _C7D + _C8B + "the chip acts on the data accepted: its next ready to send "
                                                     "(C3), its ATN release (C9) or its next ATN pull (C1)")}},
    "turn-ack": {
        "from": "the device's data accepted of the byte tagged TURN", "to": "the chip's ATN release (C9)",
        "lines": {"atn": ("P", "drv", "by construction: the ATN release ends the phase"),
                  "clk": ("P", "drv", "C11: CLK is released T_TK after the ATN rise, not before"),
                  "data": ("F<U!", "tim", "C11: the chip pulls DATA no later than it releases ATN (KRN L133-L137; "
                                          "the same instant is no later). C7: after bit 7 DATA is released, and no "
                                          "rule gives that release a time: where the device accepts the byte before "
                                          "it, the pull of a 0 in bit 7 ends inside this phase (KRN L86-L89 release "
                                          "DATA with the CLK pull, L135 pulls it again). C8: it must end: the chip "
                                          "waits for the data accepted on a DATA line it has released, and the "
                                          "pull of the turnaround is a new one")}},
    "talk-hold": {
        "from": "the chip's ATN release after a byte tagged REL without TURN and IDLE",
        "to": "the chip's next ready to send",
        "lines": {"atn": ("R", "drv", "C9: ATN released; the next byte is not under ATN"),
                  "clk": ("P", "drv", "C9: the chip stays the talker with CLK low"),
                  "data": ("R", "drv", "C9: the chip releases ATN after it has seen the data accepted (C8: on a DATA "
                                       "line it has released), so nothing is left of bit 7; C7: the talker sets DATA "
                                       "inside a byte only: no DATA pull before its next byte")}},
    "turn-clk": {
        "from": "the chip's ATN release of the turnaround", "to": "the chip's CLK release (C11, T_TK)",
        "lines": {"atn": ("R", "drv", _LSA),
                  "clk": ("P", "drv", "by construction: the CLK release ends the phase (T_TK: tim)"),
                  "data": ("P", "tim", "C11: the chip holds DATA from before its ATN release until ready for data "
                                       "(C13)")}},
    "listen-wait": {
        "from": "the chip's CLK release of the turnaround", "to": "ready for data (the chip's DATA release, C13)",
        "lines": {"atn": ("R", "drv", _LSA), "clk": ("R", "drv", _LSN),
                  "data": ("P", "tim", "by construction after C11's pull: the DATA release ends the phase")}},
    "listen-byte": {
        "from": "ready for data (the chip's DATA release)", "to": "data accepted (the chip's DATA pull, C16)",
        "lines": {"atn": ("R", "drv", _LSA), "clk": ("R", "drv", _LSN),
                  "data": ("A", None, "X3 and C14 (the EOI response and its times) and C16 (no DATA pull inside a "
                                      "byte) judge every DATA pull of the chip here, over the whole interval (tim)")}},
    "listen-ack": {
        "from": "data accepted (the chip's DATA pull)",
        "to": "the chip's next DATA release: ready for data, or after the EOI byte the end of the listener role",
        "lines": {"atn": ("R", "drv", _LSA), "clk": ("R", "drv", _LSN),
                  "data": ("P", "drv", "by construction: the DATA release ends the phase (C17, T_FR: tim)")}},
    "idle-release": {
        "from": "the chip's ATN release after a byte tagged IDLE", "to": "the idle instant (C10)",
        "lines": {"atn": ("R", "drv", "C10: the idle instant is before the next ATN pull"),
                  "clk": ("A", None, "C10 (r2) asks for an instant at which nothing is pulled, inside 1000 us (tim); "
                                     "how CLK gets there is not laid down"),
                  "data": ("A", None, "C10 (r2), as for CLK (a DATA pull held from the ATN release to the idle "
                                      "instant is green in r2: case iec-idle-data-1000)")}},
    "frame-wait": {
        "from": "the chip's CLK pull after bit 7 of a byte nobody accepts (optional rows)",
        "to": "the chip's CLK release after the frame error (C8)",
        "lines": {"atn": ("A", None, "r2 lays down nothing for ATN after a frame error (optional rows)"),
                  "clk": ("P", "drv", "by construction: the CLK release ends the phase (T_F wait: tim)"),
                  "data": ("F<", "drv", _C7D + _C8B + "the chip gives up on the frame (its CLK release)")}},
    "frame-end": {
        "from": "the chip's CLK release after a frame error (optional rows)", "to": "the end of the run",
        "lines": {"atn": ("F!", "drv", "nothing is pulled after a frame error, and the bus is released at the end "
                                       "(r2: column tim for the pull, drv for the end of the run)"),
                  "clk": ("R", "drv", "as ATN"), "data": ("R", "drv", "as ATN")}},
    "end": {
        "from": "the last idle instant; in a row without a device 2000 us after the ATN fall, or the chip's ATN "
                "release where that is later",
        "to": "the end of the run",
        "lines": {"atn": ("R", "drv", "the row has no further byte: C1 is the only rule that has the chip pull ATN; "
                                      "X4 after device not present"),
                  "clk": ("R", "drv", "C10: CLK released; no further byte (C1, C3-C7 are the only rules that have "
                                      "the chip pull CLK); X4"),
                  "data": ("R", "drv", "C10: DATA released; no further byte; X4")}},
    "tail": {
        "from": "the last event of a row that does not end with a byte tagged IDLE (optional rows)",
        "to": "the end of the run",
        "lines": {"atn": ("A", None, "no rule: the row's last byte leaves the chip the talker or the listener; r2's "
                                     "look at the end of the run (drv) stays"),
                  "clk": ("A", None, "as ATN"), "data": ("A", None, "as ATN")}},
    "lost": {
        "from": "the last event the walk found, where the next one is missing (column tim names it)",
        "to": "the end of the run",
        "lines": {"atn": ("A", None, "the run is red in tim; what follows a missing event has no phase"),
                  "clk": ("A", None, "as ATN"), "data": ("A", None, "as ATN")}},
}


# Correction 1 (2026-12-23): what begins each phase, and for every entry what the chip may still be finishing when
# the phase begins and whether the entry allows it (d2perm.check_review; printed in COVERAGE.md part 1b).
_NOT = "not judged by this check: nothing can be wrong here"
_OWN = "nothing is left to finish: the chip makes this edge itself, and "
_B7 = "the pull of a 0 in bit 7 (C7 changes DATA only while CLK is low, and gives the release after bit 7 no time)"
_REVIEW = {
    "bus-free": (("bench", "chip"), "time 0 (reset: the chip drives nothing); later the chip's own release that makes "
                                    "the idle instant, or its DATA release that ends the listener role", {
        "atn": ("holds", _OWN + "ATN was released before the idle instant (idle-release: R) and all through the "
                                "listener role (R)"),
        "clk": ("holds", _NOT), "data": ("holds", _NOT)}),
    "atn-lead": (("chip",), "the chip's ATN pull", {
        "atn": ("holds", _OWN + "the entry asks for what the edge does"),
        "clk": ("holds", "a CLK pull older than the ATN pull (the talker after a byte tagged REL): the judge then "
                         "begins atn-wait at the ATN pull and this phase is empty"),
        "data": ("holds", "a DATA pull from before the ATN pull (bus-free does not judge DATA): F lets it end once")}),
    "atn-wait": (("chip",), "the chip's CLK pull, or its ATN pull where CLK is pulled already", {
        "atn": ("holds", _OWN + "ATN is pulled from atn-lead on (P)"),
        "clk": ("holds", _OWN + "the entry asks for what the edge does"),
        "data": ("holds", "a DATA pull left from atn-lead (F) or from before the ATN pull: the entry lets it end "
                          "once (correction 2: F<, before ready to send)")}),
    "nodev-wait": (("chip",), "the chip's ATN pull", {
        "atn": ("holds", _NOT),
        "clk": ("holds", "CLK pulled already, or not yet: U! lets it become pulled once"),
        "data": ("holds", "a DATA pull from before the ATN pull: F lets it end once")}),
    "nodev-rel": (("time",), "1000 us after the chip's own ATN pull: C2 names this instant, and the chip counts to it", {
        "atn": ("holds", "ATN is still pulled (nodev-wait does not judge it): F! lets it end once"),
        "clk": ("holds", "CLK is still pulled (nodev-wait: U!): F! lets it end once"),
        "data": ("holds", "a DATA pull left from nodev-wait (F) must have ended by this instant, and the time is the "
                          "rule's: C2 has the chip find DATA high 1000 us after the ATN fall. The entry needs no "
                          "tolerance")}),
    "rts-wait": (("chip",), "the chip's CLK release (ready to send)", {
        "atn": ("holds", _OWN + "ATN does not change at ready to send (G before and after)"),
        "clk": ("holds", _OWN + "the entry asks for what the edge does"),
        "data": ("holds", _B7 + " of the byte before must have ended before this edge. That is the order of two "
                          "edges of the chip, and the rules give it: X2 (no DATA change with CLK released), C4 (the "
                          "chip waits here for the DATA line to rise). No time is needed")}),
    "byte": (("chip",), "the chip's CLK pull that starts the byte", {
        "atn": ("holds", _OWN + "ATN does not change inside a byte (G before and after)"),
        "clk": ("holds", _NOT), "data": ("holds", _NOT)}),
    "ack-wait": (("chip",), "the chip's CLK pull after bit 7", {
        "atn": ("holds", _OWN + "ATN is as in the byte (G)"),
        "clk": ("holds", _OWN + "the entry asks for what the edge does"),
        "data": ("holds", _B7 + " is still on at this edge: F lets it end once")}),
    "ack-hold": (("peer",), "the device's DATA pull (data accepted). A device may give it in no time: the model's "
                            "device with tf=0 pulls 1 ns after the CLK pull, before the chip has done anything more", {
        "atn": ("holds", "nothing: ATN is not changed between bit 7 and data accepted (ack-wait: G, the same state "
                         "here)"),
        "clk": ("holds", "nothing: CLK was pulled when ack-wait began and stays pulled (P, then P)"),
        "data": ("holds", _B7 + " may still be on (ack-wait: F, the release not yet made): the entry lets it end "
                          "once here (correction 2: F<, before the event that ends the phase)")}),
    "turn-ack": (("peer",), "the device's DATA pull (data accepted) of the byte tagged TURN; in no time with tf=0, as "
                            "for ack-hold", {
        "atn": ("holds", "nothing: a byte tagged TURN is under ATN (ack-wait: G = P, then P)"),
        "clk": ("holds", "nothing: CLK was pulled when ack-wait began and stays pulled (P, then P)"),
        "data": ("corrected", _B7 + " may still be on (ack-wait: F, the release not yet made). The entry was U! "
                              "(becomes pulled at most once, stays pulled, pulled at the end): it forbade the release "
                              "of that pull, which C11 does not (C11 gives the latest instant for the pull of the "
                              "turnaround and speaks of the DATA line, which the device holds low; the computer "
                              "itself releases and pulls again, KRN L86-L89 and L135). Now FU!: a pull left from "
                              "bit 7 may end once; from then on as U!. In the same entry: U! called a pull at the "
                              "very instant of the ATN release late; C11 says 'no later than', so it is in time. "
                              "Still red: no pull by the ATN release; any release after the chip has pulled; a pull "
                              "that begins with the phase or in it and is released (it is not left from bit 7). "
                              "Correction 2: FU! also let the pull left go on as the turnaround's own; F<U! asks "
                              "that it end")}),
    "talk-hold": (("chip",), "the chip's ATN release", {
        "atn": ("holds", _OWN + "the entry asks for what the edge does"),
        "clk": ("holds", _OWN + "CLK stays pulled from ack-hold (P)"),
        "data": ("holds", "nothing since correction 2: " + _B7 + " had to end before this edge (ack-hold: F<), and "
                          "the entry is R. (Correction 1 read: it may still be on, F lets it end once)")}),
    "turn-clk": (("chip",), "the chip's ATN release of the turnaround", {
        "atn": ("holds", _OWN + "the entry asks for what the edge does"),
        "clk": ("holds", _OWN + "CLK stays pulled from turn-ack (P)"),
        "data": ("holds", "DATA must be pulled at this edge: the order of two edges of the chip, given by C11 (the "
                          "DATA pull no later than the ATN release); turn-ack ends pulled, and a pull at this very "
                          "instant is this phase's first state. No time is needed")}),
    "listen-wait": (("chip",), "the chip's CLK release of the turnaround", {
        "atn": ("holds", _OWN + "ATN stays released (R)"),
        "clk": ("holds", _OWN + "the entry asks for what the edge does"),
        "data": ("holds", _OWN + "DATA stays pulled from turn-clk (P)")}),
    "listen-byte": (("chip",), "the chip's DATA release (ready for data)", {
        "atn": ("holds", _OWN + "ATN stays released (R)"), "clk": ("holds", _OWN + "CLK stays released (R)"),
        "data": ("holds", _NOT)}),
    "listen-ack": (("chip",), "the chip's DATA pull (data accepted)", {
        "atn": ("holds", _OWN + "ATN stays released (R)"), "clk": ("holds", _OWN + "CLK stays released (R)"),
        "data": ("holds", _OWN + "the entry asks for what the edge does")}),
    "idle-release": (("chip",), "the chip's ATN release", {
        "atn": ("holds", _OWN + "the entry asks for what the edge does"),
        "clk": ("holds", _NOT), "data": ("holds", _NOT)}),
    "frame-wait": (("chip",), "the chip's CLK pull after bit 7", {
        "atn": ("holds", _NOT),
        "clk": ("holds", _OWN + "the entry asks for what the edge does"),
        "data": ("holds", _B7 + " is still on at this edge: the entry lets it end once (correction 2: F<, "
                          "before the chip gives up)")}),
    "frame-end": (("chip",), "the chip's CLK release after the frame error", {
        "atn": ("holds", "ATN may still be pulled (frame-wait does not judge it): F! lets it end once. The phase "
                         "ends with the run, an instant of the bench: r2's look at the end of the run, in the "
                         "optional rows only; left as it was"),
        "clk": ("holds", _OWN + "the entry asks for what the edge does"),
        "data": ("holds", "a DATA pull left from frame-wait (F) must have ended before this edge: the order of two "
                          "edges of the chip, given by C8 (the chip waits for the DATA line to fall after it has "
                          "released DATA, and gives up only then). No time is needed")}),
    "end": (("chip", "time"), "the chip's own release that makes the last idle instant or ends the listener role; in "
                              "a row without a device 2000 us after the chip's ATN pull (C2 names this instant), or "
                              "the chip's ATN release where that is later", {
        "atn": ("holds", "without a device: ATN must have been released by this instant, and the time is the "
                         "rule's (C2: no later than 2000 us; nodev-rel: F!). Otherwise nothing: released before the "
                         "idle instant"),
        "clk": ("holds", "as ATN (C2 names CLK too); otherwise nothing: the idle instant is where the chip pulls "
                         "none of the three lines"),
        "data": ("holds", "without a device DATA is released from 1000 us on (nodev-rel: R); otherwise nothing: "
                          "the idle instant, or the DATA release that makes this edge")}),
    "tail": (("any",), "the last event of the row, the chip's or the device's", {
        "atn": ("holds", _NOT), "clk": ("holds", _NOT), "data": ("holds", _NOT)}),
    "lost": (("any",), "the last event the walk found", {
        "atn": ("holds", _NOT), "clk": ("holds", _NOT), "data": ("holds", _NOT)}),
}
for _n, (_k, _t, _r) in _REVIEW.items():
    PERM[_n]["start"], PERM[_n]["review"] = (_k, _t), _r

# Correction 2 (2026-12-23): for every entry, the state present at the phase's first instant: by which event it
# must have ended, or why it may last (kind from d2perm.ENDS, text with the rule, what correction 2 changed).
_P = "pulled from the first instant to the event that ends the phase: "
_R = ("released from the first instant on (a pull left from the phase before had to end by this instant, the "
      "instant included): ")
_NOJ = "every change of the line in this phase is judged by "
_TAIL = "no rule: the row's last byte leaves the chip the talker or the listener (optional rows)"
_LOST = "the run is red in tim; what follows a missing event has no phase"
_ENDS = {
    "bus-free": {
        "atn": ("demanded", _R + "the phase ends, by construction, at the chip's next ATN pull", ""),
        "clk": ("open", "sources silent: C1 gives no order of the CLK and ATN pulls. A CLK pull that begins here "
                        "goes on as the pull C1 demands in atn-wait (limit, PROFILE §5)", ""),
        "data": ("open", "sources silent before the ATN pull. A DATA pull that begins here is left to atn-lead and "
                         "atn-wait, whose entries give its end: before ready to send", "")},
    "atn-lead": {
        "atn": ("demanded", _P + "C1, C9: to the end of the ATN group", ""),
        "clk": ("demanded", _R + "by construction until the CLK pull that ends the phase; no source gives the time "
                            "from the ATN pull to the CLK pull (limit, PROFILE §5)", ""),
        "data": ("later", "a DATA pull left from bus-free may last through this phase (KRN L42-L43: the computer "
                          "releases DATA after its CLK pull); its end is atn-wait's: before ready to send. A pull "
                          "that begins at the ATN pull is a pull under ATN (C1): red", "F tightened")},
    "atn-wait": {
        "atn": ("demanded", _P + "C1, C9", ""),
        "clk": ("demanded", _P + "ready to send, by construction", ""),
        "data": ("before", "a DATA pull left from before the ATN pull must have ended before ready to send (the "
                           "chip's CLK release, C3): the device's answer to ATN is on DATA (C2), and at ready to "
                           "send the chip has acted on it. No source gives a time between that release and ready "
                           "to send, and none is used. A pull that begins with the phase: red (C1)", "F -> F<")},
    "nodev-wait": {
        "atn": ("open", _NOJ + "C2's T_nodev (tim): the ATN release 1000 to 2000 us after the ATN fall", ""),
        "clk": ("before", "CLK not yet pulled at the ATN pull must be pulled before the instant 1000 us after the "
                          "ATN fall (C2: released no earlier than that; KRN L42-L46: low through the wait). No "
                          "source gives the time from the ATN pull to the CLK pull (limit, PROFILE §5)", ""),
        "data": ("instant", "a DATA pull left from before the ATN pull must have ended by the instant 1000 us after "
                            "the ATN fall (C2 names it: the chip finds DATA high there; nodev-rel: R). A pull that "
                            "begins at the ATN pull: red (C1)", "F tightened")},
    "nodev-rel": {
        "atn": ("instant", "ATN, still pulled, must be released by the instant 2000 us after the ATN fall (C2 names "
                           "it: T_nodev). A pull that begins at 1000 us: red (X4)", "F! tightened"),
        "clk": ("instant", "CLK, still pulled, must be released by the instant 2000 us after the ATN fall (C2). A "
                           "pull that begins at 1000 us: red (X4)", "F! tightened"),
        "data": ("demanded", _R + "X4, C1; C2 names the instant 1000 us", "")},
    "rts-wait": {
        "atn": ("demanded", "the state of the ATN group (G), from the first instant to the last: C1, C9", ""),
        "clk": ("demanded", _R + "by construction until the CLK pull that starts the byte", ""),
        "data": ("demanded", _R + "X2, C4 (the chip waits here for the DATA line to rise). The pull of a 0 in bit 7 "
                             "of the byte before had to end BEFORE ready to send (atn-wait, ack-hold: F<)", "")},
    "byte": {
        "atn": ("demanded", "the state of the ATN group (G): C1, C9", ""),
        "clk": ("open", _NOJ + "T_S and T_V of C7 (tim)", ""),
        "data": ("open", _NOJ + "C7 and X2 (tim). The pull of a 0 in bit 7 is on when the phase ends and is left to "
                         "ack-wait", "")},
    "ack-wait": {
        "atn": ("demanded", "the state of the ATN group (G): C9", ""),
        "clk": ("demanded", _P + "C7 (after bit 7 CLK low), C3", ""),
        "data": ("later", "the pull of a 0 in bit 7 may last through this phase: the phase ends at the device's data "
                          "accepted, which a device may give in no time, and C7 gives the release none (correction "
                          "1). Its end is in the entry of the phase that follows: ack-hold, turn-ack or frame-wait. "
                          "A pull that begins with the CLK pull after a 1 in bit 7: red (C7: after bit 7 DATA "
                          "released)", "F tightened")},
    "ack-hold": {
        "atn": ("demanded", "the state of the ATN group (G): C1, C9", ""),
        "clk": ("demanded", _P + "C3 (T_BB), C9", ""),
        "data": ("before", "the pull of a 0 in bit 7 must have ended before the event that ends the phase: the "
                           "chip's next ready to send (C3), its ATN release (C9) or its next ATN pull (C1). Each is "
                           "the chip acting on the data accepted, which is on DATA (C8: 'the DATA line falls after "
                           "the chip has released DATA'). The release may come at any time before (C7 gives it "
                           "none; T_BB and T_R stay measured from the device's pull). A pull that begins at the "
                           "device's data accepted: red", "F -> F<")},
    "turn-ack": {
        "atn": ("demanded", _P + "the ATN release, by construction", ""),
        "clk": ("demanded", _P + "C11: released T_TK after the ATN rise", ""),
        "data": ("before", "the pull of a 0 in bit 7 must have ended before the chip pulls DATA for the turnaround "
                           "(C8: the chip has seen the data accepted on a DATA line it has released; C11's pull is "
                           "a new one: KRN L86-L89 release, L135 pulls again). Kept on as the turnaround's pull: "
                           "red. The turnaround's pull may begin at any instant of the phase and at the ATN release "
                           "itself (C11: no later than)", "FU! -> F<U!")},
    "talk-hold": {
        "atn": ("demanded", _R + "C9", ""),
        "clk": ("demanded", _P + "C9: the chip stays the talker", ""),
        "data": ("demanded", _R + "the phase begins at the chip's ATN release, the event before which the pull of "
                             "bit 7 had to end (ack-hold: F<; C8, C9); C7: the talker sets DATA inside a byte only",
                 "F -> R")},
    "turn-clk": {
        "atn": ("demanded", _R + "C9, C1", ""),
        "clk": ("demanded", _P + "the CLK release, by construction (T_TK: tim)", ""),
        "data": ("demanded", _P + "C11 (pulled no later than the ATN release, which is this first instant) to ready "
                             "for data (C13)", "")},
    "listen-wait": {
        "atn": ("demanded", _R + "C9, C1", ""), "clk": ("demanded", _R + "C11, C12", ""),
        "data": ("demanded", _P + "ready for data, by construction", "")},
    "listen-byte": {
        "atn": ("demanded", _R + "C9, C1", ""), "clk": ("demanded", _R + "C11, C12", ""),
        "data": ("open", _NOJ + "X3, C14 and C16 (tim)", "")},
    "listen-ack": {
        "atn": ("demanded", _R + "C9, C1", ""), "clk": ("demanded", _R + "C11, C12", ""),
        "data": ("demanded", _P + "the chip's next DATA release, by construction (C17, T_FR: tim)", "")},
    "idle-release": {
        "atn": ("demanded", _R + "C10", ""),
        "clk": ("open", _NOJ + "C10 (tim): the CLK pull left from the byte must have ended by the idle instant, "
                        "inside 1000 us", ""),
        "data": ("open", _NOJ + "C10 (tim): a DATA pull must have ended by the idle instant, inside 1000 us", "")},
    "frame-wait": {
        "atn": ("open", "no rule for ATN after a frame error (optional rows; limit, PROFILE §5)", ""),
        "clk": ("demanded", _P + "the CLK release after the frame error, by construction", ""),
        "data": ("before", "the pull of a 0 in bit 7 must have ended before the chip gives up on the frame (its CLK "
                           "release): C8 has it wait 1000 us for the DATA line to fall after it has released DATA",
                 "F -> F<")},
    "frame-end": {
        "atn": ("instant", "ATN, still pulled, must be released by the end of the run; no rule gives an earlier "
                           "event (optional rows; limit, PROFILE §5). A pull that begins with the phase: red",
                "F! tightened"),
        "clk": ("demanded", _R + "nothing is pulled after a frame error", ""),
        "data": ("demanded", _R + "the pull of bit 7 had to end before the chip gave up (frame-wait: F<)", "")},
    "end": {
        "atn": ("demanded", _R + "C1, X4; without a device C2's instant 2000 us", ""),
        "clk": ("demanded", _R + "C10, X4; without a device C2's instant 2000 us", ""),
        "data": ("demanded", _R + "C10, X4", "")},
    "tail": {
        "atn": ("open", _TAIL, ""), "clk": ("open", _TAIL, ""), "data": ("open", _TAIL, "")},
    "lost": {
        "atn": ("open", _LOST, ""), "clk": ("open", _LOST, ""), "data": ("open", _LOST, "")},
}
for _n, _e in _ENDS.items():
    PERM[_n]["ends"] = _e

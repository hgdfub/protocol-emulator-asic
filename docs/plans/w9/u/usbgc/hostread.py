"""W9-U-HR: the host-read column hr of usb_judge.py, default-deny (role 乙; owner ruling W9-Q16 (a), 2026-12-17;
docs/plans/w9/u/DISPATCH-HR.md, design docs/plans/w9/u/DESIGN-REVIEW-20261217.md §2).

Every read the host makes after a USB run (usb_tests.py: READ EVT 0x30 and PC 0x01, then gcrtl.Run.finish: READ
FLAGS 0x09, XFER pops of the core-0 RX FIFO until rx_avail = 0, READ CHIP_STAT 0x31, READ HIF_ERR 0x40) has a
machine-readable layout below, transcribed from isa A.9 (docs/specs/isa.md L10698-10745) and A.10.1 (L10760-10771).
Each field is EXPECT (a value: a constant, or a key of usbplan.expected_host_reads, written per case kind from the
spec) or OPEN; every field carries cites: (isa.md line, a phrase quoted from that line), and for OPEN fields also
non-spec references (repository path, line, phrase) that must exist; tests check both. Bits outside
the named fields are fields of their own, EXPECT 0 (A.9 L10700 "Unused addresses and bits read 0"). A read passes
iff (got ^ expected) & ~open == 0 over the whole word.
OPEN is only what the rulings allow (review §2; owner W9-Q18 (a), 2026-12-17): FLAGS [0] TOUT, [1] BITC, [5] CRC_OK,
[6] STUFF_ERR, [7] PKT_EOP, [8] BARE_EOP and PC[PCW-1:0] (PCW = 8). The spec does not leave them open: it defines
them by the firmware path (§2.9.2 rows; PC: the state table row L628). They stay OPEN here because the host protocol
does not use them (§6.14.4 L5848: the device reports through EVT, the RX FIFO and the status byte) and because the
lockstep S11 pk-u compares them in every cycle against the independent reference model (tools/lockstep/src/names.ml:9
lists them in the export; docs/plans/w7-s11/raw/l3-20261216035536.txt:41, 0 mismatches on pin 4d5de8f5). Known limit:
a fault only in the host read path of these bits (the A.9 read multiplexer) is caught neither here nor by S11, which
reads the registers inside the RTL.

judge_reads walks every key of result.json: a read this module knows is compared; a key used by the judge or on the
reasoned ignore lists below passes the walk; any other key is an unknown read (FAIL), and a missing read is a FAIL.
The bench-derived fields (finish.ill, overrun, op_rej, drained) never decide. premise_findings checks, from the pin
dump, the two premises the CHIP_STAT expectations rest on (BUSY, LISTEN); a failed premise is a harness FAIL (rc).
Not judged (not in result.json): the status byte S of each frame (host_if's framing checks only), the XFER tx_free
nibble of the pop frames (gcrtl.Run.pop keeps rx_avail and eff_rx). Chip-wide pin rules (P3, P7, P8) are Gate E's
(docs/plans/w7-f8/gate_e.py:49-58), not this judge's."""
import os
import pathlib
import re

EXPECT, OPEN = "EXPECT", "OPEN"
SCRUB_CYCLES = 256      # isa L545 / L1615
N_RX = 8                # gcrtl.Run.pop: every pop frame asks for n_rx = 8 words
UNUSED = (10700, "Unused addresses and bits read 0")
HOSTC = (5848, "The host learns of packets, handshake outcomes and bus reset by polling")
LS_NAMES = "tools/lockstep/src/names.ml"                    # non-spec references (W9-Q18 (a)): the lockstep export
LS_S11 = "docs/plans/w7-s11/raw/l3-20261216035536.txt"      # and the last S11 run on pin 4d5de8f5
S11 = [(LS_S11, 41, "S11-RUN stim=pk-u"), (LS_S11, 41, "verdict=PASS RESULT 0 mismatches")]


def F(name, lo, hi, kind, value, cites, why="", note=""):
    return {"name": name, "lo": lo, "hi": hi, "kind": kind, "value": value, "cites": list(cites), "why": why,
            "note": note}


def U(reg, lo, hi):
    return F(f"{reg}[{hi}:{lo}]", lo, hi, EXPECT, 0, [UNUSED], "unused bits", "; unused bits read 0, isa L10700")


WHY_OPEN = ("defined by the spec through the firmware path (the definition line cited), not open; OPEN here because "
            "the host protocol does not use it (§6.14.4 L5848) and the lockstep S11 pk-u compares it every cycle "
            "against the independent reference model (tools/lockstep/src/names.ml:9; "
            "docs/plans/w7-s11/raw/l3-20261216035536.txt:41, 0 mismatches on 4d5de8f5); owner W9-Q18 (a), 2026-12-17")


def OPENF(name, lo, hi, isa, export_phrase):
    return F(name, lo, hi, OPEN, None, isa + [HOSTC, (LS_NAMES, 9, export_phrase)] + S11, WHY_OPEN)


WHY_NOREF = ("no OP of the run is refused: bring-up (WPROG to HALTED cores, the firmware's .config records, chip "
             "OSEL, Y, START) and the plan's XFER pushes and WEVT; no ARM, MARK, RECCLOSE; no frame while BUSY "
             "(bring-up polls until S.BUSY = 0, L10960)")
REGS = {
    "EVT": {"width": 16, "src": ("info", "evt"), "fields": [
        F("EVT", 0, 7, EXPECT, "evt", [(10723, "| 0x30 | EVT | [7:0] event flags |"), (5873, "| EV0 | packet ready")],
          "per case kind, usbplan.expected_host_reads (its cite)"),
        U("EVT", 8, 15)]},
    "PC": {"width": 16, "src": ("info", "pc"), "fields": [
        OPENF("PC", 0, 7, [(628, "| PC | PCW | 0 | sequencing and jumps"), (10707, "| B+1 | PC | [PCW−1:0] |"),
                           (543, "| PCW | PC width = log2(PROG_DEPTH) | 8 |")], '[ "PC";'),
        F("PC[15:8]", 8, 15, EXPECT, 0, [UNUSED, (543, "| PCW | PC width = log2(PROG_DEPTH) | 8 |")],
          "PCW = 8", "; PC is [PCW-1:0], PCW = 8, isa L543, L10700")]},
    "FLAGS": {"width": 16, "src": ("info", "finish", "flags"), "fields": [
        F("ILL", 4, 4, EXPECT, "ill", [(10715, "[4] ILL"), (1119, "sets the core's sticky ILL flag")],
          "the firmware has no ILLEGAL word (only an executed one sets ILL, L1119, L1808)"),
        F("UNDERRUN", 2, 2, EXPECT, "underrun",
          [(10715, "[2] UNDERRUN"), (1017, "NOSTALL pull from an empty TX FIFO, or a packet-mode underrun abort")],
          "the firmware pulls after WAIT TXNE or with EV5 set (the host queued a complete IN packet)"),
        F("OVERRUN", 3, 3, EXPECT, "overrun",
          [(10715, "[3] OVERRUN"), (1018, "NOSTALL or hardware push into a full RX FIFO")],
          "1 only where the case pushes more than FIFO_DEPTH words (U-04)"),
        OPENF("TOUT", 0, 0, [(10715, "[0] TOUT"), (1019, "the last WAIT with timeout or POLL took its timeout path")],
              '"TOUT"'),
        OPENF("BITC", 1, 1, [(10715, "[1] BITC"), (1011, "the most recent ISR insert triggered")], '"BITC"'),
        OPENF("CRC_OK", 5, 5, [(10715, "[5] CRC_OK"), (1013, "| 17 | CRCOK | all | CRC check passed |")], '"CRC_OK"'),
        OPENF("STUFF_ERR", 6, 6, [(10715, "[6] STUFF_ERR"), (1014, "stuffing rule violated on receive")], '"STUFF_ERR"'),
        OPENF("PKT_EOP", 7, 7, [(10715, "[7] PKT_EOP"), (1015, "EOP received after a SYNC")], '"PKT_EOP"'),
        OPENF("BARE_EOP", 8, 8, [(10715, "[8] BARE_EOP"), (1016, "EOP with no SYNC before it")], '"BARE_EOP"'),
        U("FLAGS", 9, 15)]},
    "CHIP_STAT": {"width": 16, "src": ("info", "finish", "chip_stat"), "fields": [
        F("OP_REJ", 0, 0, EXPECT, 0, [(10724, "[0] OP_REJ"), (659, "| OP_REJ | 1 | 0 | rejected OP | host |"),
                                      (10967, "READ CHIP_STAT (OP_REJ = 0)")],
          WHY_NOREF, "; no OP of the run is rejected, isa L659"),
        F("BUSY", 1, 1, EXPECT, 0, [(10724, "[1] BUSY"), (10277, "the post-reset scrub is running"),
                                    (1649, "| Scrub | SCRUB_CYCLES cycles, R … R+SCRUB_CYCLES−1 |")],
          "the reads come after R + SCRUB_CYCLES (premise from the pin dump)",
          "; BUSY only during the post-reset scrub, isa L10277, L1649"),
        F("LISTEN", 2, 2, EXPECT, 0, [(10724, "[2] LISTEN (current value of LISTEN_EN ∧ V[4])"),
                                      (1312, "LISTEN is active when LISTEN_EN = 1 and the synchronized `ui_in[4]` (V[4])")],
          "ui_in[4] = 0 for the whole run (premise from the pin dump)",
          "; LISTEN = LISTEN_EN and V[4], ui_in[4] high, isa L1312, L10724"),
        F("ATTN", 3, 3, EXPECT, "attn", [(10724, "[3] ATTN"), (1528, "ATTN has no source other than the divergence latch"),
                                         (5850, "ATTN stays divergence-only"), (7548, "**ATTN** = (latch kind ≠ empty)")],
          "nothing latches in a USB run (DRIVE, no ASSERT/FAIL, ILL = 0)",
          "; ATTN is divergence-only, isa L1528, L5850, L7548"),
        U("CHIP_STAT", 4, 15)]},
    "HIF_ERR": {"width": 16, "src": ("info", "finish", "hif_err"), "fields": [
        F("PROG_REF", 0, 0, EXPECT, 0, [(10739, "| 0x40 | HIF_ERR | A.10.1 |"), (10764, "| 0 | PROG_REF |")], WHY_NOREF),
        F("BUSY_REF", 1, 1, EXPECT, 0, [(10765, "| 1 | BUSY_REF |")], WHY_NOREF),
        F("ARM_REF", 2, 2, EXPECT, 0, [(10766, "| 2 | ARM_REF |")], WHY_NOREF),
        F("MARK_REF", 3, 3, EXPECT, 0, [(10767, "| 3 | MARK_REF |")], WHY_NOREF),
        F("BOOT_REF", 4, 4, EXPECT, 0, [(10768, "| 4 | BOOT_REF |")], WHY_NOREF),
        F("HIF_ERR[7:5]", 5, 7, EXPECT, 0, [(10769, "| 7:5 | — | reserved (0) |")], "reserved",
          "; reserved (0), isa L10769"),
        U("HIF_ERR", 8, 15)]},
    "RXW": {"width": 16, "src": ("pops",), "fields": [   # each popped word, in order: the whole word
        F("word", 0, 15, EXPECT, "rxf", [(5591, "**Status word**"), (5604, "followed by its status word"),
                                         (10448, "MISO word j (j < eff_rx) is the head of core rr's RX FIFO")],
          "usbplan.expected_host_reads rxf: marker, payload words, status word per case kind (its cite)")]},
    "XCNT": {"width": 4, "src": ("poplog",), "fields": [   # rx_avail of each XFER pop frame
        F("rx_avail", 0, 3, EXPECT, "frames", [(10436, "CNT = {rx_avail[3:0] in [7:4], tx_free[3:0] in [3:0]}"),
                                               (10441, "host_if takes rx_avail = the RX FIFO count of core rr")],
          "frame 1: the expected FIFO length n; then 0 if n > 0 (gcrtl.Run.drain pops until rx_avail = 0)")]},
}

# result.json keys (usb_tests.py) that are not reads, with the reason each needs no comparison here
TOP_READS = {"pops", "poplog"}
TOP_USED = {"run": "compared with the plan's run (rc)", "proto": "must be 'usb' (rc)",
            "complete": "column rc", "error": "column rc", "info": "walked below", "notes": "must be empty (rc)",
            "origin_ps": "edge 0 of the run, for the BUSY premise"}
TOP_IGNORE = {"seed": "host parameter seed (bench input)", "params": "host delay parameters (bench input)",
              "traceback": "only on an incomplete run (rc)", "origin_tb_cyc": "bench cycle of edge 0",
              "s_r": "copy of info.s_r", "pushes": "host writes into the TX FIFO, not chip reads; a short push "
              "raises in usb_tests.host (complete = false)", "frames": "host_if frame count (bench statistic)",
              "wall_s": "bench wall time"}
INFO_READS = {"evt": "EVT", "pc": "PC"}
INFO_USED = {"finish": "walked below", "end": "BUSY premise", "shift_cycles": "meta shift (usb_judge)",
             "shift_ns": "meta shift (usb_judge)"}
INFO_IGNORE = {"s_r": "bench cycle of START", "c_last_r": "bench cycle of the last host OP",
               "stim_events": "stimulus changes applied; an unfinished stimulus raises in usb_tests.host"}
FINISH_READS = {"flags": "FLAGS", "chip_stat": "CHIP_STAT", "hif_err": "HIF_ERR"}
FINISH_USED = {}
FINISH_IGNORE = {"ill": "derived from FLAGS by gcrtl.Run.finish (the raw word decides)",
                 "overrun": "derived from FLAGS (the raw word decides)",
                 "op_rej": "derived from CHIP_STAT (the raw word decides)",
                 "drained": "derived by gcrtl.Run.drain (the pop frames decide)"}


def _mask(f):
    return ((1 << (f["hi"] - f["lo"] + 1)) - 1) << f["lo"]


def _repo_line(root, path, ln):
    """line ln (1-based) of the repository file path, or None when the file or the line does not exist"""
    f = pathlib.Path(root) / path
    if pathlib.Path(path).is_absolute() or not f.is_file():
        return None
    lines = f.read_text(encoding="utf-8", errors="replace").split("\n")
    return lines[ln - 1] if isinstance(ln, int) and 1 <= ln <= len(lines) else None


def layout_problems(regs, isa_lines, root=None):
    """[] iff every bit of every register is disposed exactly once (EXPECT or OPEN, disjoint, covering the width),
    every EXPECT has a value and every field an isa cite; a cite (line, phrase) has the quoted phrase on that line of
    isa.md (isa_lines: the file split at newlines, line n at index n-1); a non-spec reference (path, line, phrase)
    names an existing repository file other than isa.md (root: HOST_REPO, else the repository of this file) with the
    phrase on that line"""
    root = root or os.environ.get("HOST_REPO") or pathlib.Path(__file__).resolve().parents[5]
    p = []
    for name, reg in regs.items():
        w = reg.get("width")
        if not isinstance(w, int) or not 1 <= w <= 16:
            p.append(f"{name}: width {w!r}")
            continue
        if not reg.get("src"):
            p.append(f"{name}: no src in result.json")
        count = [0] * w
        for f in reg.get("fields", []):
            fn = f"{name}.{f.get('name')}"
            if not (isinstance(f.get("lo"), int) and isinstance(f.get("hi"), int) and 0 <= f["lo"] <= f["hi"] < w):
                p.append(f"{fn}: bits [{f.get('hi')}:{f.get('lo')}] outside [{w - 1}:0]")
                continue
            for b in range(f["lo"], f["hi"] + 1):
                count[b] += 1
            if f.get("kind") not in (EXPECT, OPEN):
                p.append(f"{fn}: kind {f.get('kind')!r} is neither EXPECT nor OPEN")
            if f.get("kind") == EXPECT and not isinstance(f.get("value"), (int, str)):
                p.append(f"{fn}: EXPECT without a value")
            if not any(len(c) == 2 for c in f.get("cites", [])):
                p.append(f"{fn} ({f.get('kind')}): no isa cite")
            for c in f.get("cites", []):
                if len(c) == 2:
                    ln, phrase = c
                    if not (isinstance(ln, int) and 1 <= ln <= len(isa_lines)) or not phrase or phrase not in isa_lines[ln - 1]:
                        p.append(f"{fn}: cite L{ln} {phrase!r} is not on that line of isa.md")
                elif len(c) == 3:
                    path, ln, phrase = c
                    got = None if path == "docs/specs/isa.md" else _repo_line(root, path, ln)
                    if got is None or not phrase or phrase not in got:
                        p.append(f"{fn}: reference {path}:{ln} {phrase!r} is not an existing non-spec file line "
                                 f"holding the phrase")
                else:
                    p.append(f"{fn}: cite {c!r} is neither (line, phrase) nor (path, line, phrase)")
        for b, c in enumerate(count):
            if c == 0:
                p.append(f"{name} bit {b} undisposed")
            elif c > 1:
                p.append(f"{name} bit {b} disposed {c} times")
    return p


def expected_frames(n):
    """the XFER pop frames (rx_avail, eff_rx) of draining n words (n <= FIFO depth 8; A.6.8 eff_rx = min(n_rx, it))"""
    return [(n, min(N_RX, n))] + ([(0, 0)] if n else [])


def _word(v, width=16):
    return isinstance(v, int) and not isinstance(v, bool) and 0 <= v < (1 << width)


def _reg_findings(name, got, x):
    from usbplan import EV_NAMES
    reg = REGS[name]
    exp = openm = 0
    for f in reg["fields"]:
        if f["kind"] == OPEN:
            openm |= _mask(f)
        else:
            v = x[f["value"]] if isinstance(f["value"], str) else f["value"]
            exp |= (v << f["lo"]) & _mask(f)
    full = (1 << reg["width"]) - 1
    if not (got ^ exp) & ~openm & full:
        return []
    out = []
    for f in reg["fields"]:
        if f["kind"] == OPEN:
            continue
        g, e = (got & _mask(f)) >> f["lo"], (exp & _mask(f)) >> f["lo"]
        if g == e:
            continue
        if name == "EVT" and f["name"] == "EVT":
            diff = [EV_NAMES[b] + (" set" if g >> b & 1 else " clear") for b in range(8) if (g ^ e) >> b & 1]
            out.append(f"EVT 0x{g:02X}, expected 0x{e:02X} ({', '.join(diff)})")
        elif f["hi"] == f["lo"]:
            out.append(f"{f['name']} {g}, expected {e} ({name} 0x{got:04X}{f['note']})")
        else:
            out.append(f"{f['name']} 0x{g:02X}, expected 0x{e:02X} ({name} 0x{got:04X}{f['note']})")
    return out


def judge_reads(res, cid, ack, run=None):
    """result.json of a complete run of case cid (ack: U-09's second run) -> {"hr": findings, "rc": findings}"""
    import usbplan
    x = usbplan.expected_host_reads(cid, ack)
    hr, rc = [], []
    info = res.get("info") if isinstance(res.get("info"), dict) else {}
    fin = info.get("finish") if isinstance(info.get("finish"), dict) else {}
    for where, d, reads, used, ign in (("", res, TOP_READS, TOP_USED, TOP_IGNORE),
                                       ("info.", info, INFO_READS, INFO_USED, INFO_IGNORE),
                                       ("info.finish.", fin, FINISH_READS, FINISH_USED, FINISH_IGNORE)):
        for k in d:
            if k not in reads and k not in used and k not in ign:
                hr.append(f"result.json: unknown key {where}{k} (not a read this judge knows, not on its ignore list)")
        for k in reads:
            if k not in d:
                hr.append(f"result.json: read {where}{k} missing")
        for k in used:
            if k not in d and k not in ("error",):
                rc.append(f"result.json: {where}{k} missing")
    if "proto" in res and res["proto"] != "usb":
        rc.append(f"result.json proto {res['proto']!r}, expected 'usb'")
    if run is not None and "run" in res and res["run"] != run:
        rc.append(f"result.json run {res['run']!r}, the plan's {run!r}")
    if "notes" in res and res["notes"] != []:
        rc.append(f"bench notes: {res['notes']!r}"[:300])
    got = {}
    for name in ("EVT", "FLAGS", "CHIP_STAT", "HIF_ERR", "PC"):
        path = REGS[name]["src"]
        d = info if len(path) == 2 else fin
        if path[-1] in d:
            if _word(d[path[-1]]):
                got[name] = d[path[-1]]
            else:
                hr.append(f"result.json: read {'.'.join(path)} = {d[path[-1]]!r} is not a 16-bit word")
    for name in ("EVT", "FLAGS"):
        if name in got:
            hr += _reg_findings(name, got[name], x)
    pops = res.get("pops")
    if "pops" in res:
        if not isinstance(pops, list):
            hr.append(f"result.json: read pops = {pops!r} is not a list")
            pops = None
        else:
            for k, w in enumerate(pops):
                if not _word(w):
                    hr.append(f"result.json: read pops[{k}] = {w!r} is not a 16-bit word")
                    pops = None
                    break
    if pops is not None and pops != list(x["rxf"]):
        fmt = lambda ws: " ".join(f"{w:04X}" for w in ws) or "empty"  # noqa: E731
        hr.append(f"RX FIFO {fmt(pops)}, expected {fmt(x['rxf'])}")
    log = res.get("poplog")
    if "poplog" in res:
        ok = isinstance(log, list) and all(isinstance(e, list) and len(e) == 3 and _word(e[1], 4) and _word(e[2], 4)
                                           for e in log)
        if not ok:
            hr.append(f"result.json: read poplog = {str(log)[:120]} is not a list of [cycle, rx_avail, eff_rx]")
        else:
            fr = [(e[1], e[2]) for e in log]
            want = expected_frames(len(x["rxf"]))
            if fr != want:
                fmt = lambda fs: " ".join(f"{a}/{b}" for a, b in fs) or "none"  # noqa: E731
                hr.append(f"XFER pop frames (rx_avail/eff_rx) {fmt(fr)}, expected {fmt(want)}")
            for k, (a, b) in enumerate(fr):
                if b != min(N_RX, a):
                    hr.append(f"XFER pop frame {k}: eff_rx {b}, but min(n_rx = {N_RX}, rx_avail = {a}) = "
                              f"{min(N_RX, a)} (isa A.6.8)")
            if pops is not None and sum(b for _, b in fr) != len(pops):
                hr.append(f"XFER pops: {len(pops)} words, the pop frames' eff_rx sum to {sum(b for _, b in fr)}")
    for name in ("CHIP_STAT", "HIF_ERR", "PC"):
        if name in got:
            hr += _reg_findings(name, got[name], x)
    return {"hr": hr, "rc": rc}



def _vcd(text, names):
    """value changes of the named signals in a VCD text -> ({name: [(t_ps, value string)]}, ps per time unit)"""
    hdr, _, body = text.partition("$enddefinitions")
    m = re.search(r"\$timescale\s+(\d+)\s*(s|ms|us|ns|ps|fs)\s+\$end", hdr)
    scale = int(m.group(1)) * {"s": 10**12, "ms": 10**9, "us": 10**6, "ns": 1000, "ps": 1, "fs": 0.001}[m.group(2)] if m else None
    ids = {}
    for v in re.finditer(r"\$var\s+\S+\s+\d+\s+(\S+)\s+(\S+)", hdr):
        if v.group(2) in names:
            ids[v.group(1)] = v.group(2)
    ch = {n: [] for n in names if n in ids.values()}
    t = 0
    for line in body.split("\n")[1:]:
        s = line.strip()
        if not s or s[0] == "$":
            continue
        if s[0] == "#" and s[1:].isdigit():
            t = int(s[1:])
            continue
        if s[0] in "bB":
            parts = s[1:].split()
            if len(parts) == 2 and parts[1] in ids:
                ch[ids[parts[1]]].append((t * (scale or 1), parts[0].lower()))
        elif s[0] in "01xXzZ" and s[1:] in ids:
            ch[ids[s[1:]]].append((t * (scale or 1), s[0].lower()))
    return ch, scale


def premise_findings(text, res, clk_ns):
    """the premises of CHIP_STAT BUSY = 0 and LISTEN = 0 from the pin dump (tb_host: rst_n, ui_lo = ui_in[4:0]):
    BUSY: rst_n rises exactly once and never falls again, and the run end (edge 0 + info.end cycles; the reads come
    after it, usb_tests.host) is at least SCRUB_CYCLES + 3 cycles after that rise (R is at most 3 edges after it:
    rst_sync deasserts at the 2nd edge that samples rst_n = 1, isa L1647; the scrub is R ... R+SCRUB_CYCLES-1, L1649).
    LISTEN: ui_in[4] (ui_lo[4]) is 0 at every value change of the dump (LISTEN needs V[4] high, L1312)."""
    f = []
    ch, scale = _vcd(text, ("rst_n", "ui_lo"))
    if scale is None:
        f.append("premise: no $timescale in the pin dump")
    rst = ch.get("rst_n")
    if not rst:
        f.append("premise BUSY: no rst_n in the pin dump")
    else:
        prev, rises, after = None, [], []
        for t, v in rst:
            if v == "1" and prev != "1":
                rises.append(t)
            elif rises and v != "1":
                after.append(t)
            prev = v
        if len(rises) != 1 or after:
            f.append(f"premise BUSY: rst_n rises {len(rises)} times and leaves 1 after its release {len(after)} times "
                     f"(one release, no second reset needed)")
        if rises:
            try:
                end_ns = res["origin_ps"] / 1000 + res["info"]["end"] * clk_ns
            except (KeyError, TypeError) as e:
                f.append(f"premise BUSY: run end unknown ({type(e).__name__}: {e})")
            else:
                need = rises[0] / 1000 + (SCRUB_CYCLES + 3) * clk_ns
                if end_ns < need:
                    f.append(f"premise BUSY: the run ends at {end_ns:.0f} ns, before the scrub is over "
                             f"({need:.0f} ns = rst_n rise + {SCRUB_CYCLES + 3} cycles)")
    ui = ch.get("ui_lo")
    if not ui:
        f.append("premise LISTEN: no ui_lo (ui_in[4:0]) in the pin dump")
    else:
        for t, v in ui:
            v = (v[0] if v[0] in "xz" else "0") * max(0, 5 - len(v)) + v
            if v[-5] != "0":
                f.append(f"premise LISTEN: ui_in[4] = {v[-5]} at {t / 1000:.0f} ns (must be 0 for the whole run)")
                break
    return f

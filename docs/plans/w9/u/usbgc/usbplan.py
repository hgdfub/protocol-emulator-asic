"""W9-U: the pure planning part of the USB family of the RTL G-C bench (role 乙; README.md in this directory).
Plain Python 3, no cocotb, no simulator; tests: tests/test_usbplan.py (local, through tools/hostguard).

The W3 USB matrix (test/usb_model/cases.py and run_matrix.py, 90 runs: 14 cases x 2 clocks x 3 host rates + the
second U-09 run with the host ACK) is carried onto the RTL. The W3 run of a case is a tools/modelrun script
(cases.script, unchanged): configuration OPs, START, the host OPs after START (TX FIFO pushes, WEVT) and the pad
events of the ValentyUSB stimulus. Here that script is read back (translate) and turned into host_if actions
(rtl_actions) and line events on the D+/D- pads (line_events). Only the carrier changes:

  - time base: the judge view's time 0 is edge 0 of the RTL run (test/host/adapter.py). On the model the host OPs
    take one cycle each; on the RTL they are host_if frames, so START and the last host OP come later. Every model
    time of the stimulus is moved by d = shift_cycles(...) whole cycles: the later of (RTL START - model START) and
    (RTL end of the last host OP - model cycle of the last host OP), plus MARGIN. The stimulus keeps at least its
    model distance to START and to the last host OP, and its phase to the clock (whole cycles).
  - the host packets' times in the W3 metadata (meta["host"]: t0, eop_end, end) move by the same d * clk ns.
  - U-09's second run: the host ACK is placed HOST_ACK_AFTER bits (at the host's rate) after the device DATA's
    EOP (SE0->J) seen in the first run, as run_matrix.main does (ack_t0_model).
  - the model's final state export (core0 ILL, PC, RX FIFO words, EVT) becomes host_if reads after the run
    (READ FLAGS, PC, EVT; XFER pops of the RX FIFO): state_text writes them in the form run_matrix.parse_state reads.
"""
import math
import re

BIT_NS = 1e9 / 1.5e6           # low-speed bit (cases.BIT_NS = usb_resample.NOMINAL_NS)
F_BIT = 1.5e6
MARGIN = 8                     # cycles added to the shift (as w7-a2 gcplan.MARGIN)
PERIODS = (20, 25)
RATES = (-0.015, 0.0, 0.015)   # cases.RATES
HOST_ACK_AFTER = 4.0           # cases.HOST_ACK_AFTER (bits after the device EOP's SE0->J)
CASE_IDS = ("U-01", "U-02", "U-03", "U-04", "U-05a", "U-05b", "U-06a", "U-06b", "U-07a", "U-07b", "U-08a", "U-08b",
            "U-09", "U-10")
ACK_CASES = ("U-09",)          # cases.Case.host_ack
NCO_NAMES = ("NCO_PER_L", "NCO_PER_H", "NCO_H_L", "NCO_H_H")

_RUN = re.compile(r"^(U-\d\d[ab]?)_p(20|25)_r([+-]\d\.\d)(_ack)?$")


def tag(cid, period, rate):
    """the W3 run tag (run_matrix.main)"""
    return f"{cid}_p{period}_r{rate * 100:+.1f}"


def parse_run(run):
    m = _RUN.match(run)
    if not m:
        raise ValueError(f"not a USB run name: {run!r}")
    rate = float(m.group(3)) / 100
    if not any(abs(rate - r) < 1e-12 for r in RATES):
        raise ValueError(f"{run}: host rate {m.group(3)} % is not one of the W3 rates")
    rate = next(r for r in RATES if abs(rate - r) < 1e-12)
    if m.group(1) not in CASE_IDS:
        raise ValueError(f"{run}: no W3 case {m.group(1)}")
    return {"cid": m.group(1), "period": int(m.group(2)), "rate": rate, "ack": bool(m.group(4))}


def matrix_rows():
    """the 90 W3 matrix rows in W3's order: [(key, run, options)]; a second U-09 run right after its first"""
    out = []
    for cid in CASE_IDS:
        for p in PERIODS:
            for r in RATES:
                t = tag(cid, p, r)
                out.append((t, t, []))
                if cid in ACK_CASES:
                    out.append((t + "_ack", t + "_ack", ["--ack-of", t]))
    return out


# ---------------------------------------------------------------- the W3 script read back
def _int(s):
    return int(s, 0)


def translate(text):
    """a cases.script text -> {"period", "cfg": [[unit, a, v]] (before START, in order), "regs": [[unit, idx, v]],
    "s_m": START cycle, "ops": [[cycle, "push", [core, word]] | [cycle, "wevt", [set, clr]]] (after START),
    "pads": {pad: [[t, v]]}, "n_cycles"}; anything else raises ValueError"""
    out = {"period": None, "cfg": [], "regs": [], "s_m": None, "ops": [], "pads": {}, "n_cycles": None}
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].split()
        if not line:
            continue
        k = line[0]
        if k == "period":
            out["period"] = int(line[1])
            if out["period"] not in PERIODS:
                raise ValueError(f"period {line[1]}")
        elif k == "load":
            continue
        elif k == "run":
            out["n_cycles"] = int(line[1])
        elif k == "pad":
            t, pad, v = int(line[1]), line[2], int(line[3])
            if pad not in ("uio_in_0", "uio_in_1") or v not in (0, 1):
                raise ValueError(f"pad line {raw!r}")
            out["pads"].setdefault(pad, []).append([t, v])
        elif k == "op":
            c, kind, args = int(line[1]), line[2], line[3:]
            if kind == "start":
                if args != ["0"] or out["s_m"] is not None:
                    raise ValueError(f"start line {raw!r}")
                out["s_m"] = c
            elif out["s_m"] is None and kind == "wcfg":
                out["cfg"].append([_int(args[0]), _int(args[1]), _int(args[2])])
            elif out["s_m"] is None and kind == "wreg":
                out["regs"].append([_int(args[0]), _int(args[1]), _int(args[2])])
            elif out["s_m"] is not None and kind == "push":
                out["ops"].append([c, "push", [_int(args[0]), _int(args[1])]])
            elif out["s_m"] is not None and kind == "wevt":
                out["ops"].append([c, "wevt", [_int(args[0]), _int(args[1])]])
            else:
                raise ValueError(f"OP not carried: {raw!r}")
        else:
            raise ValueError(f"script line not carried: {raw!r}")
    if out["period"] is None or out["s_m"] is None or out["n_cycles"] is None:
        raise ValueError("script without period, start or run")
    for pad in ("uio_in_0", "uio_in_1"):
        ev = out["pads"].get(pad)
        if not ev or ev[0][0] != 0:
            raise ValueError(f"{pad}: no level at time 0")
        if any(b[0] <= a[0] for a, b in zip(ev, ev[1:])):
            raise ValueError(f"{pad}: events not in time order")
    return out


def rtl_actions(ops):
    """host OPs after START -> host_if actions in order: ["push", [words]] (one XFER, at most 8 words, consecutive
    pushes grouped) or ["wevt", set, clr]"""
    out = []
    for _, kind, args in ops:
        if kind == "push":
            core, w = args
            if core != 0:
                raise ValueError(f"push to core {core}: the USB firmware runs on core 0")
            if out and out[-1][0] == "push" and len(out[-1][1]) < 8:
                out[-1][1].append(w)
            else:
                out.append(["push", [w]])
        elif kind == "wevt":
            out.append(["wevt", args[0], args[1]])
        else:
            raise ValueError(f"op {kind}")
    return out


def line_events(pads):
    """the two pads' events -> [[t, dp, dm]], one per change time, levels after the change; the first at 0"""
    times = sorted({t for pad in ("uio_in_0", "uio_in_1") for t, _ in pads[pad]})
    out = []
    lv = {}
    idx = {"uio_in_0": 0, "uio_in_1": 0}
    for t in times:
        for pad in ("uio_in_0", "uio_in_1"):
            ev = pads[pad]
            while idx[pad] < len(ev) and ev[idx[pad]][0] <= t:
                lv[pad] = ev[idx[pad]][1]
                idx[pad] += 1
        out.append([t, lv["uio_in_0"], lv["uio_in_1"]])
    if not out or out[0][0] != 0:
        raise ValueError("no level at time 0")
    return out


def shift_cycles(s_r, c_last_r, s_m, c_last_m, margin=MARGIN):
    """whole cycles added to every model time (module doc)"""
    if s_r < s_m or c_last_r < c_last_m:
        raise ValueError(f"RTL START {s_r} / last OP {c_last_r} before the model's {s_m} / {c_last_m}")
    return max(s_r - s_m, c_last_r - c_last_m) + margin


def _whole(d_ns):
    if isinstance(d_ns, bool) or d_ns != int(d_ns) or d_ns < 0:
        raise ValueError(f"shift {d_ns} ns must be a whole, non-negative number of ns")
    return int(d_ns)


def shift_meta(meta, d_ns):
    """the W3 run metadata (cases.script) with the host packets' times moved by d_ns (a new dict)"""
    d = _whole(d_ns)
    out = dict(meta)
    out["host"] = [dict(h, t0=h["t0"] + d, eop_end=h["eop_end"] + d, end=h["end"] + d) for h in meta["host"]]
    out["shift_ns"] = d
    return out


# ---------------------------------------------------------------- the v1:214 rate edge: the device's NCO
def nco_codes(clk_ns, dev):
    """(NCO_PER, H) for a device bit rate of 1.5 Mbit/s x (1 + dev): NCO_PER = round(256 f_clk / f_bit) (isa §10.3
    form), H = 3 NCO_PER - 4 * 256 (isa §6.14.2)"""
    per = int(round(256 * (1e9 / clk_ns) / (F_BIT * (1 + dev))))
    return per, 3 * per - 4 * 256


def with_nco(recs, per, h):
    """the firmware's .config records [(name, addr, value)] with NCO_PER and H replaced (24-bit, L = [15:0],
    H = [23:16]); each NCO record must be there exactly once"""
    vals = {"NCO_PER_L": per & 0xFFFF, "NCO_PER_H": (per >> 16) & 0xFF, "NCO_H_L": h & 0xFFFF,
            "NCO_H_H": (h >> 16) & 0xFF}
    names = [n for n, _, _ in recs]
    for n in NCO_NAMES:
        if names.count(n) != 1:
            raise ValueError(f"{n} found {names.count(n)} times in the .config records")
    return [(n, a, vals.get(n, v)) for n, a, v in recs]


# ---------------------------------------------------------------- U-09 second run, state, verdict
def ack_t0_model(eop_judge_ns, d_ns, factor):
    """model-frame start of the host ACK: the first run's device-DATA EOP (judge time) moved back by the shift, plus
    HOST_ACK_AFTER host bits (run_matrix.main: t_ack = eop + HOST_ACK_AFTER * BIT_NS / factor)"""
    return eop_judge_ns - _whole(d_ns) + HOST_ACK_AFTER * BIT_NS / factor


def state_text(reads, pops):
    """host_if reads after the run -> the model's state export lines that run_matrix.parse_state reads (every value
    0x-hex, so it parses as an int). reads: flags (READ 0x09, isa A.9: [2] UNDERRUN, [3] OVERRUN, [4] ILL), pc
    (READ 0x01), evt (READ 0x30); pops: the RX FIFO words the host popped after the run, in order"""
    f = reads["flags"]
    lines = ["# W9-U RTL run: host_if reads after the run (isa A.9) and the XFER pops of the core-0 RX FIFO",
             f"core0.ILL 0x{(f >> 4) & 1:X}", f"core0.UNDERRUN 0x{(f >> 2) & 1:X}",
             f"core0.OVERRUN 0x{(f >> 3) & 1:X}", f"core0.FLAGS 0x{f:04X}", f"core0.PC 0x{reads['pc']:X}",
             f"EVT 0x{reads['evt']:02X}", f"core0.RXF.COUNT 0x{len(pops):X}"]
    lines += [f"core0.RXF.{k} 0x{w:04X}" for k, w in enumerate(pops)]
    return "\n".join(lines) + "\n"


def verdict(cols, want):
    """W3's USB cell rule (run_matrix: PASS iff no judge FAIL) with the RTL hygiene column rc -> (verdict,
    as_wanted, sorted FAIL columns). want 'pass', or 'red:J': FAIL with J red and rc PASS."""
    if "rc" not in cols:
        raise ValueError("no rc column")
    fails = sorted(j for j, v in cols.items() if v[0] == "FAIL")
    v = "PASS" if not fails else "FAIL"
    if want == "pass":
        return v, v == "PASS", fails
    if want.startswith("red:") and len(want) > 4:
        return v, v == "FAIL" and want[4:] in fails and cols["rc"][0] == "PASS", fails
    raise ValueError(f"want {want!r}")


def bound_cycles(n_cycles):
    """+maxcyc of a run: the model run length plus room for bring-up and loading (about 18,000 cycles at 50 MHz,
    measured in the first smoke run; README) and the reads after the run"""
    return int(math.ceil(n_cycles)) + 120000


# ---------------------------------------------------------------- host reads after the run (rework 2, W9-UD F1-F3)
# W9-U-HR (W9-Q16 (a)): column hr is hostread.judge_reads now, default-deny over whole words; this section supplies
# only the per-case values (expected_host_reads: evt, ill, underrun, overrun, attn, rxf). The comparison functions
# below (host_read_findings, attn_findings) are kept for their offline tests; usb_judge.py no longer calls them, and
# the 'Not compared' list below is superseded by hostread.REGS (OPEN only FLAGS 0, 1, 5-8 and PC[7:0]).
# What a host reads after each case's run (usb_tests.py: READ EVT 0x30, FLAGS B+9, then XFER pops until the RX FIFO is
# empty), derived from isa.md (line numbers of docs/specs/isa.md as of 2026-12-17) and the case's host traffic
# (test/usb_model/cases.py, unchanged); never from a run. Compared: EVT[7:0] (A.9 L10723); FLAGS [2] UNDERRUN,
# [3] OVERRUN, [4] ILL (A.9 L10715); the popped RX FIFO words in order; CHIP_STAT [3] ATTN (A.9 L10724; rework 3,
# W9-UD F4), always 0: ATTN has no source other than the divergence latch (§2.19 L1528, §8.9.5 L7548 ATTN = latch
# kind != empty, §6.14.4 L5850 "ATTN stays divergence-only"), and a USB run (DRIVE, firmware without ASSERT or FAIL,
# ILL = 0) latches nothing. CHIP_STAT [0] OP_REJ is column rej's. Not compared (the spec leaves them open for
# these flows or they are not host results): PC; FLAGS [0] TOUT, [1] BITC, [5]-[8] packet flags (they hold whatever
# the firmware's last WAIT or packet left); the TX FIFO (not read).
FIFO_DEPTH = 8            # isa L551 FIFO_DEPTH 8 (6 only under area-ladder step 4), L1046 one TX and one RX per core
MARKER = {"OUT": 0x00E1, "SETUP": 0x002D}   # isa L5810 marker "PUSH PIDREG = the token PID zero-extended" (fw/usb
#                                             usb_device.s host protocol: marker = token PID 0x00E1 / 0x002D)
EV_NAMES = ("EV0 packet ready", "EV1 IN acknowledged", "EV2 IN failed", "EV3 bus reset", "EV4 host ready for OUT",
            "EV5 IN ready", "EV6 store request", "EV7 endpoint 0 halted")   # isa §6.14.4 table L5873-5880
CITE = {
    "in-data": "IN with data, EV5 set: firmware pulls the header and clears EV5 (L5792, L5878), sends DATA, waits for "
               "the handshake: ACK -> EV1, none before the timeout -> EV2 (L5798, L5874-5875); no RX FIFO word "
               "(no data packet received, L5591); autopull only on demand, all words present (L814, L1086)",
    "in-nak": "IN, EV5 clear: NAK (L5787); no flag, no RX FIFO word",
    "in-ignored": "IN with a CRC5 error or to another address: no handshake, not accepted (L5840, L5773); EV5 stays "
                  "set, it is cleared only at a header pull, a SETUP or a bus reset (L5878)",
    "out": "OUT accepted (EV4 = 1, EV0 = 0, L5810, L5877): marker (L5810), the payload words and the engine's status "
           "word (L5536, L5591-5605); EV0 set after the status word (L5873); EV4 is the host's (L5877)",
    "setup": "SETUP always accepted (L5818): TX flush, EV5 and EV7 cleared (L5827), marker (L5810), payload words "
             "and status word (L5536, L5591-5605), EV0 after the status word (L5873)",
    "setup-twice": "two SETUPs, the first not collected: 6 words + marker + 1 word fill the 8-word FIFO (L551); every "
                   "later push is dropped and sets OVERRUN (L5614, L5820); EV0 set (L5873)",
    "data-bad": "data packet with a CRC16 error: CRC never enters the FIFO, so the 8 payload bytes are 4 words "
                "(L5536); status word CRC_OK = 0, n = 8 (L5591-5605); EV0 still set after the status word (L5873; "
                "the host discards back to the marker, L5861)",
    "data-stuff": "data packet with a stuff error in payload byte 1: inserts stop once STF_STK is set at that byte's "
                  "completion, before HB has pushed a bit (L5536, L5542), so no payload word; status word "
                  "STUFF_ERR = 1, CRC_OK = 0, n = 4 (L5591-5605); EV0 after the status word (L5873)",
    "token-rejected": "SETUP with a CRC5 error or to another address: not accepted, RX_ACCEPT stays 0, the data "
                      "packet is not stored (L5625, L5840, L5773); no flag",
    "keep-alive": "keep-alive EOP: 2 bits of SE0 is below the 2.5 us reset threshold (L5672): no EV3, nothing stored",
}


def status_word(n, data1, crc_ok, stuff, last=0):
    """isa §6.13.5 status word (L5591-5605): [7:0] the last payload byte if the packet is valid and n odd, else 0;
    [11:8] n; [13:12] PID[3:2] (00 DATA0, 10 DATA1); [14] CRC_OK; [15] STUFF_ERR"""
    return (((last & 0xFF) if crc_ok and n % 2 else 0) | ((n & 0xF) << 8) | (0x2000 if data1 else 0)
            | (0x4000 if crc_ok else 0) | (0x8000 if stuff else 0))


def payload_words(payload):
    """isa §6.13.5: floor(n/2) payload words, bytes 2k in [7:0], 2k+1 in [15:8]"""
    return [payload[k] | (payload[k + 1] << 8) for k in range(0, len(payload) - 1, 2)]


def expected_host_reads(cid, ack=False):
    """the host reads after the run of case cid (ack: U-09's second run) -> {evt, ill, underrun, overrun, rxf,
    cite}; KeyError for an unknown case or an ack run of a case without one. Module comment above for the scope."""
    import cases   # test/usb_model (W3, unchanged): the host payloads of the cases
    E = lambda *b: sum(1 << x for x in b)  # noqa: E731
    ok8, bad8 = status_word(8, False, True, False), status_word(8, False, False, False)
    stf4 = status_word(4, False, False, True)
    out_ok = [MARKER["OUT"]] + payload_words(cases.P_OUT) + [ok8]
    set_ok = [MARKER["SETUP"]] + payload_words(cases.P_SETUP) + [ok8]
    set2_ok = [MARKER["SETUP"]] + payload_words(cases.P_SETUP2) + [ok8]
    table = {   # (cid, ack): (EVT, RX FIFO pushes in order, cite keys)
        ("U-01", False): (E(2), [], "in-data"),
        ("U-02", False): (E(), [], "in-nak"),
        ("U-03", False): (E(0, 4), out_ok, "out"),
        ("U-04", False): (E(0), set_ok + set2_ok, "setup setup-twice"),
        ("U-05a", False): (E(0, 4), [MARKER["OUT"]] + payload_words(cases.P_OUT) + [bad8], "out data-bad"),
        ("U-05b", False): (E(0), [MARKER["SETUP"]] + payload_words(cases.P_SETUP) + [bad8], "setup data-bad"),
        ("U-06a", False): (E(5), [], "in-ignored"),
        ("U-06b", False): (E(), [], "token-rejected"),
        ("U-07a", False): (E(0, 4), [MARKER["OUT"], stf4], "out data-stuff"),
        ("U-07b", False): (E(0), [MARKER["SETUP"], stf4], "setup data-stuff"),
        ("U-08a", False): (E(5), [], "in-ignored"),
        ("U-08b", False): (E(), [], "token-rejected"),
        ("U-09", False): (E(2), [], "in-data"),
        ("U-09", True): (E(1), [], "in-data"),
        ("U-10", False): (E(), [], "keep-alive"),
    }
    evt, pushes, keys = table[(cid, bool(ack))]
    return {"evt": evt, "ill": 0, "underrun": 0, "overrun": int(len(pushes) > FIFO_DEPTH), "attn": 0,
            "rxf": pushes[:FIFO_DEPTH], "cite": "; ".join(CITE[k] for k in keys.split()) + "; " + CITE_ATTN}


CITE_ATTN = ("ATTN 0: no source other than the divergence latch (L1528, L7548, L5850), nothing latches in a USB "
             "run in DRIVE (no ASSERT/FAIL in the firmware, ILL = 0)")


def attn_findings(exp, chip_stat):
    """CHIP_STAT [3] ATTN (isa A.9 L10724) against expected_host_reads' attn -> findings (empty = PASS)"""
    got = chip_stat >> 3 & 1
    return [] if got == exp["attn"] else [f"ATTN {got}, expected {exp['attn']} (CHIP_STAT 0x{chip_stat:04X}; ATTN "
                                          f"is divergence-only, isa L1528, L5850, L7548)"]


def host_read_findings(exp, flags, evt, pops):
    """compare the host reads after the run with expected_host_reads -> findings (empty = PASS)"""
    f = []
    if evt != exp["evt"]:
        diff = [EV_NAMES[b] + (" set" if evt >> b & 1 else " clear") for b in range(8) if (evt ^ exp["evt"]) >> b & 1]
        f.append(f"EVT 0x{evt:02X}, expected 0x{exp['evt']:02X} ({', '.join(diff)})")
    for name, bit in (("ILL", 4), ("UNDERRUN", 2), ("OVERRUN", 3)):
        got = flags >> bit & 1
        if got != exp[name.lower()]:
            f.append(f"{name} {got}, expected {exp[name.lower()]} (FLAGS 0x{flags:04X})")
    if list(pops) != list(exp["rxf"]):
        fmt = lambda ws: " ".join(f"{w:04X}" for w in ws) or "empty"  # noqa: E731
        f.append(f"RX FIFO {fmt(pops)}, expected {fmt(exp['rxf'])}")
    return f

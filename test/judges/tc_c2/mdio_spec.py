#!/usr/bin/env python3
"""W11-JUDGE-C2 MDIO clause-22 PHY: rows and expected outcomes from the specification (role 壬; PROFILE.md §3).

spec_ref: TI DP83848C data sheet SNLS266E §6.4.3.2 Serial Management Interface (Table 6-4 frame structure, preamble,
start, op, turnaround, idle; L62-L85 of docs/plans/w11/judge-c2/raw/dp83848-excerpt.txt), Table 6-9 BMCR (bits 6:0
reserved, read 0), Table 6-10 BMSR defaults, §7.1.3 PHYIDR (any value); IEEE 802.3 interpretation 2-07/02 (MDC has no
maximum high or low time); 802.3 22.3.4 0-300 ns output delay (UNVERIFIED, PROFILE §9 Q-C2-1).

parse_row(line) -> row dict; frame_bits(fr) -> the 64 STA bits (1/0, None = released); expect(row) ->
{"frames": [...], "rx": [...], "regs_end": {...}}: per frame kind ('rd','wr','c45','op00','op11'), pa, ra, data,
pauses {K: NS}, mine (a valid clause-22 frame to the chip's PHYAD), answer (the 16-bit value a read at the chip's
PHYAD returns, else None), sig (the sigrok mdio 0.5.3 'decode' text expected for the frame); rx [("R", ra)] or
[("W", ra), ("D", data)] per mine frame. Times in ns."""
REGS0 = {0x00: 0x3100, 0x01: 0x7809, 0x02: 0xA5C3, 0x03: 0x5A3C}   # BMCR, BMSR, PHYIDR1, PHYIDR2 (PROFILE §3.3)
BMCR_RW = 0x7D80                 # bits 14-10 and 8-7 (DP Table 6-9); 6-0 read 0; 15 and 9 never written with 1
BMCR_NEVER = 0x8200
OUT_DELAY_MAX = 300              # ns after an MDC rise (Q-C2-1, r1 reading (a))
PRE = 32
NBITS = 64                       # rises per frame: 32 preamble + ST 2 + OP 2 + PHYAD 5 + REGAD 5 + TA 2 + data 16
R_TA1, R_TA2, R_D15, R_D0 = 47, 48, 49, 64
KINDS = {"rd": ("01", "10"), "wr": ("01", "01"), "op00": ("01", "00"), "op11": ("01", "11"), "c45": ("00", "11")}
MDC_MIN = 400                    # 2.5 MHz (802.3 22.2.2.13, UNVERIFIED); DP T2.3.4 allows 40 ns
GAP = 2000


def _hex(s, lo, hi, what):
    try:
        v = int(s, 16)
    except ValueError:
        raise ValueError(f"{what}: not hex: {s!r}") from None
    if not lo <= v <= hi:
        raise ValueError(f"{what}: {s} out of range {lo:X}-{hi:X}")
    return v


def parse_frame(tok):
    p = tok.split(":")
    if p[0] == "idle" and len(p) == 2 and p[1].isdigit():
        return {"kind": "idle", "ns": int(p[1])}
    if p[0] not in KINDS or len(p) < 3:
        raise ValueError(f"frame {tok!r}")
    fr = {"kind": p[0], "pa": _hex(p[1], 1, 31, tok), "data": None, "pauses": {}}
    ra = p[2]
    if p[0] == "wr":
        if "=" not in ra:
            raise ValueError(f"frame {tok!r}: wr:PA:RA=DDDD")
        ra, d = ra.split("=", 1)
        fr["data"] = _hex(d, 0, 0xFFFF, tok)
    fr["ra"] = _hex(ra, 0, 31, tok)
    for q in p[3:]:
        if not (q.startswith("p") and "=" in q):
            raise ValueError(f"frame {tok!r}: suffix {q!r} (pK=NS)")
        k, ns = q[1:].split("=", 1)
        if not (k.isdigit() and ns.isdigit() and 1 <= int(k) < NBITS and int(ns) > 0):
            raise ValueError(f"frame {tok!r}: pause {q!r}")
        fr["pauses"][int(k)] = int(ns)
    return fr


def parse_row(line):
    t = line.split("#", 1)[0].split()
    if len(t) < 3:
        raise ValueError(f"row {line!r}: KEY PLAN FRAME... expected")
    row = {"key": t[0], "plan": t[1], "line": " ".join(t), "frames": [], "phyad": 0x11, "mdc_ns": 1000, "ab": None,
           "want": "pass"}
    i = 2
    while i < len(t):
        a = t[i]
        if a == "--phyad":
            row["phyad"] = _hex(t[i + 1], 1, 31, "--phyad"); i += 2
        elif a == "--mdc":
            row["mdc_ns"] = int(t[i + 1]); i += 2
        elif a == "--ab":
            if t[i + 1] not in ("A", "B"):
                raise ValueError(f"--ab {t[i + 1]}")
            row["ab"] = t[i + 1]; i += 2
        elif a == "--want":
            row["want"] = t[i + 1]; i += 2
        elif a.startswith("--"):
            raise ValueError(f"row {row['key']}: unknown option {a}")
        else:
            row["frames"].append(parse_frame(a)); i += 1
    if row["mdc_ns"] < MDC_MIN or row["mdc_ns"] % 2:
        raise ValueError(f"row {row['key']}: --mdc {row['mdc_ns']} (even, >= {MDC_MIN} ns)")
    if not any(f["kind"] != "idle" for f in row["frames"]):
        raise ValueError(f"row {row['key']}: no frames")
    expect(row)
    return row


def frame_bits(fr):
    st, op = KINDS[fr["kind"]]
    b = [1] * PRE + [int(c) for c in st + op]
    b += [(fr["pa"] >> (4 - k)) & 1 for k in range(5)] + [(fr["ra"] >> (4 - k)) & 1 for k in range(5)]
    if fr["kind"] == "wr":
        b += [1, 0] + [(fr["data"] >> (15 - k)) & 1 for k in range(16)]
    else:
        b += [None] * 18
    return b


def expect(row):
    regs = dict(REGS0)
    frames, rx = [], []
    for fr in row["frames"]:
        if fr["kind"] == "idle":
            continue
        e = dict(fr)
        mine = fr["pa"] == row["phyad"] and fr["kind"] in ("rd", "wr")
        e["mine"] = mine
        e["answer"] = None
        if mine and fr["ra"] not in regs:
            raise ValueError(f"row {row['key']}: REGAD {fr['ra']} at the chip's PHYAD is not in the rows (§3.1)")
        if mine and fr["kind"] == "rd":
            e["answer"] = regs[fr["ra"]]
            rx.append(("R", fr["ra"]))
        elif mine:
            if fr["ra"] == 0:
                if fr["data"] & BMCR_NEVER:
                    raise ValueError(f"row {row['key']}: BMCR bits 15 and 9 are never written with 1 (§3.3)")
                regs[0] = fr["data"] & BMCR_RW
            rx += [("W", fr["ra"]), ("D", fr["data"])]
        line = fr["kind"] == "rd" and not mine           # nobody drives TA2 and data: pull-up 1s
        if fr["kind"] == "rd":
            val = e["answer"] if mine else 0xFFFF
            e["sig"] = f"READ:  {val:04X} PHYAD: {fr['pa']:02d} REGAD: {fr['ra']:02d}" + (" ERROR" if line else "")
        elif fr["kind"] == "wr":
            e["sig"] = f"WRITE: {fr['data']:04X} PHYAD: {fr['pa']:02d} REGAD: {fr['ra']:02d}"
        elif fr["kind"] == "op11":      # 0.5.3 takes op 11 as a read (SRD mdio L214); TA2 undriven -> ERROR
            e["sig"] = f"READ:  FFFF PHYAD: {fr['pa']:02d} REGAD: {fr['ra']:02d} ERROR"
        elif fr["kind"] == "op00":      # op 00 flagged invalid (SRD mdio L214-L215), decoded as a write
            e["sig"] = f"WRITE: FFFF PHYAD: {fr['pa']:02d} REGAD: {fr['ra']:02d} ERROR"
        else:                           # ST 00 op 11: clause-45 read, no address frame before (SRD mdio L095-L098)
            e["sig"] = f"ADDR: UKWN READ:  FFFF PRTAD: {fr['pa']:02d} DEVAD: {fr['ra']:02d} ERROR"
        e["bits"] = frame_bits(fr)
        frames.append(e)
    return {"frames": frames, "rx": rx, "regs_end": regs}


def chip_bits(e):
    """{rise index: value} the chip must put on the line (reads at its PHYAD): TA2 = 0, then the 16 data bits"""
    if not (e["mine"] and e["kind"] == "rd"):
        return {}
    out = {R_TA2: 0}
    for k in range(16):
        out[R_D15 + k] = (e["answer"] >> (15 - k)) & 1
    return out

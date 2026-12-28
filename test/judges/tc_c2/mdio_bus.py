#!/usr/bin/env python3
"""W11-JUDGE-C2 MDIO clause-22 PHY: the bus part of the judge (role 壬; PROFILE.md §3.4, §3.9). Spec-derived.

spec_ref: DP83848C SNLS266E §6.4.3.2 Table 6-4 (frame, turnaround: no device drives MDIO in the first TA bit, the
PHY drives 0 in the second), T2.3.1 (output delay; r1 uses 802.3 22.3.4 0-300 ns, UNVERIFIED, PROFILE §9 Q-C2-1).

view(pw) -> vcd1.Wave: mdc (ui_in_0), mdio (the line: uio_out_2 where uio_oe_2 = 1, else the bench level uio_in_2),
  oe (uio_oe_2), drv (the chip's drive state: 2 = released, else the driven value), ext (the bench level).
decode(bw, n_frames) -> the MDC rises cut into frames of 64 rises (the STA gives exactly 64 per frame, PROFILE §3.6),
  with the line sampled just before each rise.
check(bw, pw, row) -> {"bits", "tim", "drv", "harness", "info"} (lists of findings; info dict)."""
import bisect
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(HERE, ".."))
import c2util as cu  # noqa: E402
import mdio_spec as sp  # noqa: E402
import vcd1  # noqa: E402

MDC_PAD, MDIO_J = "ui_in_0", 2
STA_TOL = 1          # ns: the STA's own MDC phases and MDIO changes (harness)


def view(pw):
    oe, out, ext = pw.changes(f"uio_oe_{MDIO_J}"), pw.changes(f"uio_out_{MDIO_J}"), pw.changes(f"uio_in_{MDIO_J}")
    ch = {"mdc": pw.changes(MDC_PAD), "ext": ext, "oe": oe,
          "mdio": cu.combine([oe, out, ext], lambda e, o, x: o if e else x),
          "drv": cu.combine([oe, out], lambda e, o: o if e else 2)}
    return vcd1.Wave(ch, pw.end_time)


def decode(bw, n_frames):
    rises = cu.edges(bw.changes("mdc"), 1)
    falls = cu.edges(bw.changes("mdc"), 0)
    line = bw.changes("mdio")
    frames = []
    for k in range(n_frames):
        r = rises[k * sp.NBITS:(k + 1) * sp.NBITS]
        frames.append({"rises": r, "bits": [cu.before(line, t) for t in r]})
    return {"rises": rises, "falls": falls, "frames": frames, "extra_rises": rises[n_frames * sp.NBITS:]}


def check(bw, pw, row):
    exp = sp.expect(row)
    ef = exp["frames"]
    dec = decode(bw, len(ef))
    end = bw.end_time
    bits, tim, drv, har = [], [], [], []
    rises = dec["rises"]
    if len(rises) != sp.NBITS * len(ef):
        har.append(f"{len(rises)} MDC rises, {sp.NBITS * len(ef)} expected ({len(ef)} frames of {sp.NBITS})")
    half = row["mdc_ns"] // 2
    ext = bw.changes("ext")
    windows = []                     # (lo, hi): the chip may drive (oe = 1) inside
    for i, (e, f) in enumerate(zip(ef, dec["frames"])):
        r = f["rises"]
        if len(r) < sp.NBITS:
            continue
        # harness: the STA's bits on the bench level, its MDC phases, its MDIO changes at falls only
        sta = [cu.before(ext, t) for t in r]
        want = [1 if b is None else b for b in e["bits"]]
        if e["kind"] == "rd" and e["mine"]:
            want = want[:sp.R_TA1]           # after TA1 the bench level is not the line (the chip drives)
            sta = sta[:sp.R_TA1]
        if sta != want:
            k = next(j for j in range(len(want)) if sta[j] != want[j])
            har.append(f"frame {i}: the STA's bit {k + 1} (rise at {r[k]} ns) is {sta[k]}, the row says {want[k]}")
        falls = dec["falls"]
        for k in range(sp.NBITS):
            j = bisect.bisect_right(falls, r[k])
            fa = falls[j] if j < len(falls) else None
            if fa is None or abs(fa - r[k] - half) > STA_TOL:
                har.append(f"frame {i}: MDC high phase at rise {k + 1} ({r[k]} ns) ends at {fa}, {half} ns planned")
                break
            if k + 1 < sp.NBITS:
                want_lo = e["pauses"].get(k + 1, half)
                if abs(r[k + 1] - fa - want_lo) > STA_TOL:
                    har.append(f"frame {i}: MDC low phase after rise {k + 1} is {r[k + 1] - fa} ns, {want_lo} planned")
                    break
        # chip: the bits it must put on the line
        for k, v in sp.chip_bits(e).items():
            got = f["bits"][k - 1]
            if got != v:
                what = "TA bit 2" if k == sp.R_TA2 else f"data bit {15 - (k - sp.R_D15)}"
                bits.append(f"frame {i} ({e['kind']} {e['pa']:02X}:{e['ra']:02X}): {what} at rise {k} "
                            f"({r[k - 1]} ns) is {got}, expected {v} (register 0x{e['answer']:04X})")
        if e["kind"] == "rd" and e["mine"]:
            windows.append((r[sp.R_TA1 - 1], r[sp.R_D0 - 1] + sp.OUT_DELAY_MAX))
            if f["bits"][sp.R_TA1 - 1] != 1:
                bits.append(f"frame {i}: the line is {f['bits'][sp.R_TA1 - 1]} at the TA-1 rise (nobody drives)")
    for t, v in ext[1:]:
        if not any(abs(t - fa) <= STA_TOL for fa in dec["falls"]):
            har.append(f"the STA changed MDIO at {t} ns, not at an MDC fall")
            break
    # drive windows (drv) and output delay (tim)
    for a, b in cu.intervals(bw.changes("oe"), end, 1):
        if not any(lo <= a and b <= hi for lo, hi in windows):
            w = next(((lo, hi) for lo, hi in windows if lo <= a < hi or lo < b <= hi), None)
            drv.append(f"chip drives MDIO {a}-{b} ns" + (f", outside its window {w[0]}-{w[1]} ns" if w else
                                                         " outside every read of its PHYAD (§3.4)"))
    for t, v in bw.changes("drv")[1:]:
        prev = [x for x in rises if x <= t]
        if not prev or t - prev[-1] > sp.OUT_DELAY_MAX:
            tim.append(f"chip MDIO drive change at {t} ns, {t - prev[-1] if prev else 'no'} ns after the last MDC "
                       f"rise (0-{sp.OUT_DELAY_MAX} ns, 802.3 22.3.4 UNVERIFIED / Q-C2-1)")
    drv += cu.quiet_findings(pw, [j for j in range(8) if j != MDIO_J])
    firsts = [bw.changes(n)[1][0] for n in ("mdc", "mdio") if len(bw.changes(n)) > 1]
    info = {"mdc_ns": (rises[1] - rises[0]) if len(rises) > 1 else None, "n_rises": len(rises),
            "first_change_ns": min(firsts) if firsts else None, "drive_windows": len(windows)}
    return {"bits": bits, "tim": tim, "drv": drv, "harness": har, "info": info, "decode": dec}

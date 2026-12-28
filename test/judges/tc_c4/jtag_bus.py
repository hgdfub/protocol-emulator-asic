#!/usr/bin/env python3
"""W11-JUDGE-C4 JTAG TAP: the bus part of the judge (docs/plans/w11/judge-c4/PROFILE.md §2.4, §2.9). Spec-derived.

spec_ref: TI SSYA002C p. 3-5 (TMS, TDI sampled on the rising TCK edge; TDO changes on the falling edge, SSYA
L11-L14); TI SN74LVTH18502A SCBS668C (TDO enabled from the first fall in Shift, released from the first fall after
Exit1, LVTH L74-L84, L97-L107; TDI setup 3.5 ns, L258 -> T7's 4 ns).

view(pw) -> vcd1.Wave: tck, tms, tdi (ui_in_0..2); oe, out (uio_oe_0, uio_out_0); ext (the bench level of the TDO
  pad, uio_in_0); tdo (the line: out where oe = 1, else ext); drv (the chip's drive: 2 = released, else the value).
check(bw, pw, row, t0=None) -> {"bits", "tim", "drv", "harness", "info"}: lists of findings and an info dict.
  t0 = peer time 0 in ns from edge 0 when known (the probe's first cycle is checked against it)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(HERE, ".."))
import c4util as cu  # noqa: E402
import jtag_spec as sp  # noqa: E402
import vcd1  # noqa: E402

TDO_J = 0
PROBE_TOL = 1        # ns: the probe's own TCK phases and TMS/TDI changes (harness)
MAXF = 6             # findings kept per kind


def view(pw):
    oe, out, ext = pw.changes(f"uio_oe_{TDO_J}"), pw.changes(f"uio_out_{TDO_J}"), pw.changes(f"uio_in_{TDO_J}")
    ch = {"tck": pw.changes("ui_in_0"), "tms": pw.changes("ui_in_1"), "tdi": pw.changes("ui_in_2"),
          "oe": oe, "out": out, "ext": ext,
          "tdo": cu.combine([oe, out, ext], lambda e, o, x: o if e else x),
          "drv": cu.combine([oe, out], lambda e, o: o if e else 2)}
    return vcd1.Wave(ch, pw.end_time)


def _cap(lst):
    return lst[:MAXF] + ([f"... and {len(lst) - MAXF} more"] if len(lst) > MAXF else [])


def check(bw, pw, row, t0=None):
    exp = sp.expect(row)
    tl = sp.timeline(row)
    n = len(row["cyc"])
    tck = bw.changes("tck")
    rises, falls = cu.edges(tck, 1), cu.edges(tck, 0)
    bits, tim, drv, har = [], [], [], []
    # ---- harness: the probe
    if tck[0][1] != 0:
        har.append("TCK is high at time 0")
    if len(rises) != n or len(falls) != n:
        har.append(f"{len(rises)} TCK rises and {len(falls)} falls, the row has {n} cycles")
    m = min(len(rises), len(falls), n)
    if t0 is not None and m and abs(rises[0] - (t0 + tl[0][1])) > PROBE_TOL:
        har.append(f"the first TCK rise is at {rises[0]} ns, peer time 0 + {tl[0][1]} = {t0 + tl[0][1]} ns planned")
    for i in range(m):
        if abs((rises[i] - rises[0]) - (tl[i][1] - tl[0][1])) > PROBE_TOL:
            har.append(f"cycle {i}: TCK rise {rises[i] - rises[0]} ns after the first, {tl[i][1] - tl[0][1]} planned")
            break
        if abs((falls[i] - rises[i]) - (tl[i][2] - tl[i][1])) > PROBE_TOL:
            har.append(f"cycle {i}: TCK high for {falls[i] - rises[i]} ns, {tl[i][2] - tl[i][1]} planned")
            break
    tms, tdi = bw.changes("tms"), bw.changes("tdi")
    for i in range(m):
        got = (cu.before(tms, rises[i]), cu.before(tdi, rises[i]))
        want = (row["cyc"][i]["tms"], row["cyc"][i]["tdi"])
        if got != want:
            har.append(f"cycle {i} (rise at {rises[i]} ns): the probe's TMS, TDI = {got}, the row says {want}")
            break
    set0 = rises[0] - (tl[0][1] - tl[0][0]) if rises else None
    for name, ch in (("TMS", tms), ("TDI", tdi)):
        for t, _ in ch[1:]:
            f = cu.last_le(falls, t + PROBE_TOL)
            if not ((f is not None and abs(t - f) <= PROBE_TOL) or (set0 is not None and abs(t - set0) <= PROBE_TOL)):
                har.append(f"the probe changed {name} at {t} ns, not at a TCK fall")
                break
    if bw.changes("ext") != [(0, sp.PULL)]:
        har.append(f"the bench level of the TDO pad is not the constant pull level {sp.PULL}: "
                   f"{bw.changes('ext')[:3]} (the bench never drives TDO)")
    # ---- the chip: bits and output enable at the rises
    line, oe = bw.changes("tdo"), bw.changes("oe")
    for i in range(m):
        e = exp["cyc"][i]
        if e["shift"]:
            got = cu.before(line, rises[i])
            if got != e["tdo"]:
                bits.append(f"cycle {i} ({row['steps'][e['step']]}, {e['before']}, rise at {rises[i]} ns): TDO is "
                            f"{got}, expected {e['tdo']}")
        got = cu.before(oe, rises[i])
        if got != e["oe"]:
            drv.append(f"cycle {i} ({e['before']}, rise at {rises[i]} ns): uio_oe[0] is {got}, expected {e['oe']} "
                       f"(T4: TDO is enabled only for the rises that shift)")
    # ---- T7: every change of the chip's drive while TCK is low, at least SETUP_MIN before the next rise
    dmax = None
    for t, _ in bw.changes("drv")[1:]:
        f, r = cu.last_le(falls, t), cu.first_gt(rises, t - 1)      # the first rise at or after t
        if cu.at(tck, t) != 0:
            tim.append(f"TDO drive change at {t} ns while TCK is high (T7: at or after a TCK fall)")
            continue
        if f is not None:
            dmax = max(dmax or 0, t - f)
        if r is not None and r - t < sp.SETUP_MIN:
            tim.append(f"TDO drive change at {t} ns, {r - t} ns before the TCK rise at {r} ns "
                       f"(T7: at least {sp.SETUP_MIN} ns)")
    # ---- T4 over the whole dump (fix 1): one drive interval per stay in Shift-IR / Shift-DR, from the TCK-low
    # phase after the entry into Shift to the TCK-low phase after the entry into Exit1; released at every other time
    end = bw.end_time
    want, a = [], None
    for i in range(m):
        e = exp["cyc"][i]
        sh_before, sh_after = e["before"].startswith("SHIFT-"), e["after"].startswith("SHIFT-")
        if sh_after and not sh_before:
            a = i
        elif sh_before and not sh_after and a is not None:
            want.append((falls[a], rises[a + 1], falls[i], rises[i + 1] if i + 1 < m else end,
                         f"the stay in {e['before']} entered at cycle {a} ({row['steps'][e['step']]})"))
            a = None
    if a is not None:                    # the row ends in a Shift state: driven to the end of the dump
        want.append((falls[a], rises[a + 1] if a + 1 < m else end + 1, end, end + 1,
                     f"the stay in {exp['cyc'][a]['after']} entered at cycle {a}"))

    def where(t):
        k = sum(1 for r_ in rises[:m] if r_ <= t)
        return (f"in {exp['cyc'][k - 1]['after']} (after the TCK rise of cycle {k - 1})" if k
                else f"in {sp.TLR} (before the first TCK rise)")
    drv_iv = cu.drive_interval_findings(cu.intervals(oe, end, 1), want, "uio_oe[0]",
                                        "T4: TDO is enabled from the TCK-low phase after the entry into Shift to "
                                        "the TCK-low phase after the entry into Exit1 and stays released at every "
                                        "other time", where)
    drv_q = cu.quiet_findings(pw, [j for j in range(8) if j != TDO_J])
    info = {"tck_ns": row["tck_ns"], "n_rises": len(rises), "first_rise_ns": rises[0] if rises else None,
            "tdo_delay_max_ns": dmax, "shift_rises": sum(1 for e in exp["cyc"] if e["shift"])}
    return {"bits": _cap(bits), "tim": _cap(tim), "drv": _cap(drv) + _cap(drv_iv) + drv_q, "harness": har,
            "info": info}

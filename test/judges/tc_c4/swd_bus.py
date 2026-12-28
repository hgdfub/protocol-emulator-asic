#!/usr/bin/env python3
"""W11-JUDGE-C4 SWD target: the bus part of the judge (docs/plans/w11/judge-c4/PROFILE.md §3.4, §3.10). Spec-derived.

spec_ref (docs/plans/w11/judge-c4/raw/arm-ihi0031g-excerpt.txt): Arm IHI 0031G B4.2 (request, ACK, data and parity
phases, turnaround of one cycle, ARM L255-L311, L352-L390); B4.2.5 (no answer and no drive on a protocol error,
L531-L548); B4.3.1 (signal changes on the rising edge, L754-L755; the line driven high and low or released, L758).

view(pw) -> vcd1.Wave: swclk (ui_in_3); oe, out (uio_oe_1, uio_out_1); ext (the bench level of the SWDIO pad,
  uio_in_1: the host's drive, or the pull-up level 1); swdio (the line: out where oe = 1, else ext); drv (the
  chip's drive: 2 = released, else the value).
host_drive(result) -> the host's drive record [(t_ns, value or None)] (swd_host's log; times from edge 0).
level(*records) -> the bench level change list such records give (the first record that drives wins; else 1).
check(bw, pw, row, result) -> {"bits", "tim", "drv", "harness", "info"}: lists of findings and an info dict.
  The dump cannot tell a host that drives 1 from one that has released (PROFILE §5): when the host drives is taken
  from its drive record, and the record is checked against the dump's bench level."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(HERE, ".."))
import c4util as cu  # noqa: E402
import swd_spec as sp  # noqa: E402
import vcd1  # noqa: E402

SWDIO_J = 1
HOST_TOL = 1         # ns: the host's own SWCLK phases and SWDIO changes (harness)
MAXF = 6
FIRST_START_CYCLES, CLK_NS = 2000, 25


def view(pw):
    oe, out, ext = (pw.changes(f"uio_oe_{SWDIO_J}"), pw.changes(f"uio_out_{SWDIO_J}"),
                    pw.changes(f"uio_in_{SWDIO_J}"))
    ch = {"swclk": pw.changes("ui_in_3"), "oe": oe, "out": out, "ext": ext,
          "swdio": cu.combine([oe, out, ext], lambda e, o, x: o if e else x),
          "drv": cu.combine([oe, out], lambda e, o: o if e else 2)}
    return vcd1.Wave(ch, pw.end_time)


def host_drive(result):
    rec = (result.get("peer") or {}).get("drive")
    if not isinstance(rec, list) or any(not isinstance(x, (list, tuple)) or len(x) != 2 for x in rec):
        return None
    return [(int(t), v) for t, v in rec]


def state_list(rec):
    """a drive record -> change list of the drive state (None = released), first entry at time 0"""
    out = [(0, None)]
    for t, v in rec:
        if v != out[-1][1]:
            if out[-1][0] == t and len(out) > 1:
                out.pop()
            if v != out[-1][1]:
                out.append((t, v))
    return out


def level(*recs):
    def pick(*vals):
        return next((v for v in vals if v is not None), sp.PULL)
    return cu.combine([state_list(r) for r in recs], pick)


def peer_t0(result):
    s_r = result.get("s_r")
    return (s_r + FIRST_START_CYCLES) * CLK_NS if isinstance(s_r, int) else None


def _cap(lst):
    return lst[:MAXF] + ([f"... and {len(lst) - MAXF} more"] if len(lst) > MAXF else [])


def check(bw, pw, row, result):
    exp = sp.expect(row)
    cyc = exp["cyc"]
    n, per = len(cyc), row["swclk_ns"]
    half = per // 2
    clk = bw.changes("swclk")
    rises, falls = cu.edges(clk, 1), cu.edges(clk, 0)
    end = bw.end_time
    bits, tim, drv, har = [], [], [], []
    # ---- harness: the host
    if clk[0][1] != 0:
        har.append("SWCLK is high at time 0")
    if len(rises) != n or len(falls) != n:
        har.append(f"{len(rises)} SWCLK rises and {len(falls)} falls, the row has {n} cycles")
    m = min(len(rises), len(falls), n)
    t0 = peer_t0(result)
    base = t0 if t0 is not None else (rises[0] - half if rises else 0)
    if t0 is not None and m and abs(rises[0] - (t0 + half)) > HOST_TOL:
        har.append(f"the first SWCLK rise is at {rises[0]} ns, peer time 0 + {half} = {t0 + half} ns planned")
    for i in range(m):
        if abs(rises[i] - (base + i * per + half)) > HOST_TOL or abs(falls[i] - (base + (i + 1) * per)) > HOST_TOL:
            har.append(f"cycle {i + 1}: SWCLK rises at {rises[i]} and falls at {falls[i]} ns, "
                       f"{base + i * per + half} and {base + (i + 1) * per} planned")
            break
    ext = bw.changes("ext")
    for i in range(m):
        want = sp.PULL if cyc[i]["host"] is None else cyc[i]["host"]
        got = cu.before(ext, rises[i])
        if got != want:
            har.append(f"cycle {i + 1} ({cyc[i]['what']}, rise at {rises[i]} ns): the bench level of SWDIO is {got}, "
                       f"the row says {'released (1)' if cyc[i]['host'] is None else want}")
            break

    def at_fall(t):
        f = cu.last_le(falls, t + HOST_TOL)
        return (f is not None and abs(t - f) <= HOST_TOL) or abs(t - base) <= HOST_TOL
    for t, _ in ext[1:]:
        if not at_fall(t):
            har.append(f"the bench level of SWDIO changed at {t} ns, not at an SWCLK fall")
            break
    hd = host_drive(result)
    host_iv = []
    if hd is None:
        har.append("the host left no drive record")
    else:
        st = state_list(hd)
        if level(hd) != ext:
            har.append(f"the host's drive record and the dump's bench level disagree: record {level(hd)[:4]}... "
                       f"({len(level(hd))} changes), dump {ext[:4]}... ({len(ext)} changes)")
        for t, _ in st[1:]:
            if not at_fall(t):
                har.append(f"the host changed its SWDIO drive at {t} ns, not at an SWCLK fall")
                break
        for i in range(m):
            got = cu.before(st, rises[i])
            if got != cyc[i]["host"]:
                har.append(f"cycle {i + 1} ({cyc[i]['what']}): the host's drive record says "
                           f"{'released' if got is None else got}, the row says "
                           f"{'released' if cyc[i]['host'] is None else cyc[i]['host']}")
                break
        if st[-1][1] is not None:
            har.append("the host's drive record ends with the line still driven")
        host_iv = [(a, b) for a, b in cu.intervals([(t, 0 if v is None else 1) for t, v in st], end, 1)]
    # ---- the chip: its bits and its output enable at the falls
    line, oe = bw.changes("swdio"), bw.changes("oe")
    for i in range(m):
        c = cyc[i]
        got = cu.before(line, falls[i])
        if c["chip"] is not None and got != c["chip"]:
            bits.append(f"cycle {i + 1} ({c['what']}, fall at {falls[i]} ns): SWDIO is {got}, expected {c['chip']}")
        elif c["what"].endswith("no answer") and got != sp.PULL:
            bits.append(f"cycle {i + 1} ({c['what']}, fall at {falls[i]} ns): SWDIO is {got}, expected the released "
                        f"line ({sp.PULL})")
        got = cu.before(oe, falls[i])
        want = 0 if c["chip"] is None else 1
        if got != want:
            drv.append(f"cycle {i + 1} ({c['what']}, fall at {falls[i]} ns): uio_oe[1] is {got}, expected {want}")
    drv = _cap(drv)
    # ---- §3.4 over the whole dump (fix 1): one drive interval per answer, from the SWCLK-high phase of its first
    # cycle to the SWCLK-high phase of the cycle after its last; nothing driven at any other time
    want, i = [], 0
    while i < m:
        if cyc[i]["chip"] is None:
            i += 1
            continue
        j = i
        while j + 1 < n and cyc[j + 1]["chip"] is not None:
            j += 1
        if j + 1 < m:
            want.append((rises[i], falls[i], rises[j + 1], falls[j + 1],
                         f"cycles {i + 1}-{j + 1} ({cyc[i]['what'].rsplit(' ', 1)[0]} answer)"))
        i = j + 1

    def where(t):
        k = sum(1 for r_ in rises[:m] if r_ <= t)
        return f"in cycle {k} ({cyc[k - 1]['what']})" if k else "before the first SWCLK rise"
    for a, b in cu.overlap(cu.intervals(oe, end, 1), host_iv)[:MAXF]:
        drv.append(f"the chip drives SWDIO {a}-{b} ns while the host drives it")
    drv += _cap(cu.drive_interval_findings(cu.intervals(oe, end, 1), want, "uio_oe[1]",
                                           "§3.4: the target drives from rise(s+8) to the rise at which it "
                                           "releases and drives nothing at any other time", where))
    # ---- §3.4 timing: every change of the chip's drive while SWCLK is high
    dmax = None
    for t, _ in bw.changes("drv")[1:]:
        r = cu.last_le(rises, t)
        if cu.at(clk, t) != 1:
            f = cu.last_le(falls, t)
            tim.append(f"SWDIO drive change at {t} ns while SWCLK is low"
                       + (f" ({t - r} ns after the rise at {r} ns, {t - f} ns after the fall)" if r is not None
                          and f is not None else "") + " (§3.4: at or after a rise, before the next fall)")
            continue
        dmax = max(dmax or 0, t - r)
    drv += cu.quiet_findings(pw, [j for j in range(8) if j != SWDIO_J])
    info = {"swclk_ns": per, "n_rises": len(rises), "first_rise_ns": rises[0] if rises else None,
            "swdio_delay_max_ns": dmax, "chip_cycles": sum(1 for c in cyc if c["chip"] is not None)}
    return {"bits": _cap(bits), "tim": _cap(tim), "drv": drv, "harness": har, "info": info}

"""Spec-derived checks of the tier-B B2 judges (docs/plans/w11/judge-b2/PROFILE.md §0.2, §1-§5) on the pad view
(test/host/adapter.pad_wave: ns after edge 0). Every function returns findings (empty = PASS) or a dict holding them.
Standard library only."""
import math

import b2prof as P
import b2rows


def _within(x, nominal, tol):
    return abs(x - nominal) <= tol * nominal


def _merge_and(a, b):
    """changes of (a AND b) from two change lists [(t, v)] (first entry at 0)"""
    times = sorted({t for t, _ in a} | {t for t, _ in b})
    ia = ib = 0
    va = vb = 0
    out = []
    for t in times:
        while ia < len(a) and a[ia][0] <= t:
            va = a[ia][1]
            ia += 1
        while ib < len(b) and b[ib][0] <= t:
            vb = b[ib][1]
            ib += 1
        v = va & vb
        if not out or out[-1][1] != v:
            out.append((t, v))
    return out


def led(w):
    """the LED line (PROFILE §0.1): uio_out[0] while uio_oe[0] = 1, else the bench's 0"""
    return _merge_and(w.changes(P.LED_PAD), w.changes(P.LED_OE))


def pulses(ch, end):
    """[(rise, fall)] of a 0/1 change list; a pulse still high at the end has fall None"""
    out, r = [], None
    for t, v in ch:
        if v == 1 and r is None:
            r = t
        elif v == 0 and r is not None:
            out.append((r, t))
            r = None
    if r is not None:
        out.append((r, None))
    return out


def bursts(ps):
    """group carrier pulses into bursts (N3): a gap shorter than 2 carrier periods stays inside a burst"""
    out = []
    for r, f in ps:
        if out and out[-1][-1][1] is not None and r - out[-1][-1][1] < P.NEC_GAP_PERIODS * P.NEC_CARRIER_NS:
            out[-1].append((r, f))
        else:
            out.append([(r, f)])
    return out


def cycle_bounds(length):
    """N12: (fewest, most) carrier pulses of a burst `length` ns long (first rise to last fall, N3). n pulses span
    n - 1 carrier periods and the last pulse's high, a period being 26.316 us +- 2 % (N1, burst mean):
    length / (1.02 T) <= n <= length / (0.98 T) + 1"""
    lo = math.ceil(length / (P.NEC_CARRIER_NS * (1 + P.NEC_CARRIER_TOL_MEAN)))
    hi = math.floor(length / (P.NEC_CARRIER_NS * (1 - P.NEC_CARRIER_TOL_MEAN)) + 1)
    return lo, hi


def _carrier(b, fs):
    """N1, N2, N12, N13 on one burst. N12 and N13 hold for every burst, also one of a single pulse (which has no
    rise-to-rise interval for N1 and N2: an LED that is simply on for the burst time)"""
    length = b[-1][1] - b[0][0]
    lo, hi = cycle_bounds(length)
    if not lo <= len(b) <= hi:
        fs.append(f"burst at {b[0][0]} ns of {length} ns: {len(b)} carrier pulse(s), {lo} to {hi} expected for its "
                  f"length at 38 kHz (N12)")
    long = [(r, f - r) for r, f in b if f - r > P.NEC_HIGH_MAX_NS]
    if long:
        fs.append(f"burst at {b[0][0]} ns: {len(long)} pulse(s) high for more than {P.NEC_HIGH_MAX_NS:.0f} ns, the "
                  f"first for {long[0][1]} ns from {long[0][0]} ns: longer than a carrier high time (N13)")
    if len(b) < 2:
        return
    rises = [r for r, _ in b]
    per = [y - x for x, y in zip(rises, rises[1:])]
    bad = [p for p in per if not _within(p, P.NEC_CARRIER_NS, P.NEC_CARRIER_TOL_EACH)]
    if bad:
        fs.append(f"burst at {b[0][0]} ns: carrier period {bad[0]} ns outside 26316 ns +- 5 % (N1; {len(bad)} periods)")
    mean = (rises[-1] - rises[0]) / (len(b) - 1)
    if not _within(mean, P.NEC_CARRIER_NS, P.NEC_CARRIER_TOL_MEAN):
        fs.append(f"burst at {b[0][0]} ns: mean carrier period {mean:.0f} ns outside 26316 ns +- 2 % (N1)")
    high = sum(f - r for r, f in b) / len(b)
    duty = high / mean
    if not P.NEC_DUTY[0] <= duty <= P.NEC_DUTY[1]:
        fs.append(f"burst at {b[0][0]} ns: duty {duty:.3f} outside [{P.NEC_DUTY[0]:.3f}, {P.NEC_DUTY[1]:.3f}] (N2)")


def nec_tx(w, row):
    """PROFILE §1 N1-N13 on the LED line of the pad wave -> {"findings", "tx", "starts", "bursts"}"""
    fs = []
    oe = w.changes(P.LED_OE)
    if [v for _, v in oe] not in ([0], [0, 1], [1]):
        fs.append(f"uio_oe[0] changes {oe[:6]} (N10: rises at most once)")
    ch = led(w)
    ps = pulses(ch, w.end_time)
    if ps and ps[-1][1] is None:
        fs.append(f"LED on at the run end (from {ps[-1][0]} ns; N10)")
        ps = ps[:-1]
    if ps and len(oe) == 2 and oe[1][0] > ps[0][0]:
        fs.append(f"uio_oe[0] rises at {oe[1][0]} ns, after the first LED pulse at {ps[0][0]} ns (N10)")
    bs = bursts(ps)
    info = []
    for b in bs:
        _carrier(b, fs)
        info.append((b[0][0], b[-1][1] - b[0][0]))
    tol = P.NEC_TOL
    tx, starts, ends = [], [], []
    i = 0

    def is_data(k):
        return _within(info[k][1], P.NEC_BURST_NS, tol)
    while i < len(info):
        s, ln = info[i]
        if not _within(ln, P.NEC_LEADER_NS, tol):
            fs.append(f"burst at {s} ns of {ln} ns: expected a leader of 9 ms +- 5 % (N4, N10)")
            i += 1
            continue
        if i + 1 >= len(info):
            fs.append(f"leader at {s} ns: nothing after it (N4, N7)")
            break
        d = info[i + 1][0] - s
        if _within(d, P.NEC_REPEAT_DIST_NS, tol):
            if not is_data(i + 1):
                fs.append(f"repeat at {s} ns: its burst lasts {info[i + 1][1]} ns, expected 560 us +- 5 % (N7)")
            tx.append(("R",))
            starts.append(s)
            ends.append(info[i + 1][0] + info[i + 1][1])
            i += 2
        elif _within(d, P.NEC_LEADER_DIST_NS, tol):
            if i + 33 >= len(info):
                fs.append(f"frame at {s} ns: {len(info) - i - 1} bursts after the leader, 33 expected (N5)")
                break
            bits = []
            for k in range(i + 1, i + 34):
                if not is_data(k):
                    fs.append(f"frame at {s} ns: burst at {info[k][0]} ns lasts {info[k][1]} ns, expected 560 us "
                              f"+- 5 % (N5)")
            for k in range(i + 1, i + 33):
                dd = info[k + 1][0] - info[k][0]
                if _within(dd, P.NEC_D0_NS, tol):
                    bits.append(0)
                elif _within(dd, P.NEC_D1_NS, tol):
                    bits.append(1)
                else:
                    fs.append(f"frame at {s} ns: bit {k - i - 1} spans {dd} ns, neither 1.125 nor 2.25 ms +- 5 % (N5)")
                    bits.append(None)
            if None not in bits:
                w0 = sum(b << j for j, b in enumerate(bits[:16]))
                w1 = sum(b << j for j, b in enumerate(bits[16:]))
                tx.append(("F", w0, w1))
            else:
                tx.append(("F?",))
            starts.append(s)
            ends.append(info[i + 33][0] + info[i + 33][1])
            i += 34
        else:
            fs.append(f"leader at {s} ns: next burst {d} ns later, neither 13.5 ms nor 11.25 ms +- 5 % (N4, N7)")
            i += 1
    for j in range(1, len(starts)):
        if starts[j] - ends[j - 1] < P.NEC_MIN_SPACE_NS:
            fs.append(f"transmission at {starts[j]} ns: {starts[j] - ends[j - 1]} ns after the previous one ended, "
                      f"expected >= {P.NEC_MIN_SPACE_NS} ns (N11)")
    exp = b2rows.nec_tx_expected(row)
    if tx != exp:
        fs.append(f"transmissions {_fmt_tx(tx)}, expected {_fmt_tx(exp)} (N6, N7)")
    if row.get("period_ns") and len(starts) == len(exp):
        for j in range(1, len(starts)):
            if exp[j][0] == "R":
                d = starts[j] - starts[j - 1]
                if not _within(d, row["period_ns"], tol):
                    fs.append(f"repeat at {starts[j]} ns: {d} ns after the previous leader, expected "
                              f"{row['period_ns']} ns +- 5 % (N8)")
    return {"findings": fs, "tx": tx, "starts": starts, "bursts": len(bs)}


def _fmt_tx(tx):
    return ",".join("R" if t[0] == "R" else t[0] + ":" + "/".join(f"{x:04X}" for x in t[1:]) for t in tx) or "-"


def records(got, want):
    if list(got) == list(want):
        return []
    return [f"records {','.join(f'{x:04X}' for x in got) or '-'}, expected {','.join(f'{x:04X}' for x in want) or '-'}"]


def drained(fin, proto):
    """PROFILE §0.3 (fix 1): the chip's RX records of a row are every word popped, the bench's final drain included;
    finish.drained is true iff that drain (gcrtl.Run.drain: up to 12 XFER pops of 8 words) met an empty RX FIFO. Where
    the records are judged (nec_rx, wiegand, pulse) anything but true is a finding: the chip still had RX words, so
    the judged list is not all of them. nec_tx and quad have no record contract (PROFILE §7.1): not judged"""
    if proto not in P.RECORD_PROTOS or fin.get("drained") is True:
        return []
    return [f"the RX FIFO was not empty at the end of the bench's final drain (finish.drained = {fin.get('drained')!r}): "
            f"the chip has more RX words than the records judged (PROFILE 0.3)"]


def pulse(words, row, depth):
    """PROFILE §5 C1-C4: one word per level from the first full low level, |word - W/2| <= 1 modulo 2**16"""
    try:
        exp = b2rows.pulse_expected(row, depth)
    except ValueError as e:
        return [f"expected widths: {e}"]
    fs = []
    if row["overrun"] and depth is not None and depth >= len(b2rows.pulse_expected(dict(row, overrun=False))):
        fs.append(f"the row cannot overrun a FIFO of depth {depth}")
    if len(words) != len(exp):
        fs.append(f"{len(words)} widths, {len(exp)} expected: {','.join(map(str, words)) or '-'} vs "
                  f"{','.join(f'{c:g}' for c in exp)} (C1, C4)")
    for j, (wd, c) in enumerate(zip(words, exp)):
        d = (wd - c) % 65536
        if min(d, 65536 - d) > P.PC_TOL:
            fs.append(f"width {j}: {wd}, expected {c:g} mod 65536 +- 1 (C2, C3)")
    return fs


def quad(reads, w, row, s_ns):
    """PROFILE §4: every X read inside its quiet window, X differences = the x4 count differences mod 2**16"""
    fs = []
    plan = b2rows.quad_plan(row)["reads"]
    if len(reads) != len(plan):
        return [f"{len(reads)} X reads, {len(plan)} planned"]
    tr = sorted(t for pad in P.IN_PADS["quad"] for t, _ in w.changes(pad)[1:])
    for i, (r, p) in enumerate(zip(reads, plan)):
        lo, hi = s_ns + p["t"], s_ns + p["t"] + P.QD_READ_WIN_NS
        if not (lo <= r["t0_ns"] and r["t1_ns"] <= hi):
            fs.append(f"read {i}: frame {r['t0_ns']}-{r['t1_ns']} ns outside its window {lo}-{hi} ns")
        near = [t for t in tr if r["t0_ns"] - P.QD_QUIET_BEFORE_NS <= t <= r["t1_ns"]]
        if near:
            fs.append(f"read {i}: input transition at {near[0]} ns within 20 us before or during the read frame")
    for i, e in b2rows.quad_expected(row):
        got = (reads[i]["x"] - reads[i - 1]["x"]) % 65536
        if got != e:
            fs.append(f"X read {i - 1} -> {i}: {reads[i - 1]['x']:#06x} -> {reads[i]['x']:#06x} = {got} mod 2**16, "
                      f"expected {e} (Q1-Q4)")
    return fs


def stim(w, row, s_ns):
    """harness self-check: the input pads equal the row's snapped stimulus; the other inputs constant 0"""
    exp = b2rows.pad_changes(row, s_ns)
    fs = []
    for pad in [f"ui_in_{k}" for k in range(5)] + [f"uio_in_{j}" for j in range(8)]:
        got = w.changes(pad)
        want = exp.get(pad, [(0, 0)])
        if got != want:
            k = next((j for j, (a, b) in enumerate(zip(got, want)) if a != b), min(len(got), len(want)))
            fs.append(f"{pad}: {len(got)} changes, {len(want)} expected; first difference at index {k}: "
                      f"{got[k] if k < len(got) else '-'} vs {want[k] if k < len(want) else '-'}")
    return fs


def pads(w, proto):
    """PROFILE §0.1: uo_out[0-6] constant; every uio_oe 0, except uio_oe[0] 0 -> 1 once on nec_tx"""
    fs = []
    for pad in P.QUIET_UO:
        ch = w.changes(pad)
        if len(ch) > 1:
            fs.append(f"{pad} changes at {ch[1][0]} ns")
    for j in range(8):
        vs = [v for _, v in w.changes(f"uio_oe_{j}")]
        ok = vs in ([0], [0, 1], [1]) if (proto == "nec_tx" and j == 0) else vs == [0]
        if not ok:
            fs.append(f"uio_oe_{j}: {w.changes(f'uio_oe_{j}')[:4]}")
    return fs

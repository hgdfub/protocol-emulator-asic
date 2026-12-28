#!/usr/bin/env python3
"""N7: I2C clock-stretch timeout, chip = master (W3 WP8b step B5; new check N7 of the sub-plan 4.1).
spec_ref: isa.md §10.9.3 clock-stretch timeout (isa:9451-9502, frozen at A1); design v1:273
Rule (BRIEF-CH2-WP8B-A.txt N7 with rulings N7-1, N7-2, N7-3; cfg.i2c.timeout = {tr, k_t, c_f, expect}):
  - TR (N7-3): tr must equal floor(t_TO * f_clk / 2^k_T), t_TO = 30 ms, f_clk = 1e9 / clk_ns (isa l.9485,
    l.9494-9495); a different TR is red.
  - A stretch: an interval in which the chip has released SCL (its pull-down i2c_scl__oe AND NOT __out falls to
    0: the release edge t_r) while bus i2c_scl stays low. q = TR * 2^k_T cycles; the stretch ends at the next bus
    SCL rise t_up (or the end of the waveform).
  - Undecidable (N7-1, N7-2): (t_up - t_r) / clk within 3 cycles of q (either side), or between q and q + c_f,
    is red ("not decidable"; never a silent pass).
  - If the stretch lasts at least q cycles: the chip aborts within [q, q + c_f] cycles of t_r: its first drive
    change on either line after t_r is its release of SDA (the cases have the chip holding SDA low when the
    stretch begins); counted from the bus SCL fall that began the low period the abort lies in [25, 35] ms;
    after the abort the chip drives neither line (both __oe stay 0) and no STOP appears (no bus SDA rise while
    bus SCL is high); rx_words ends that transfer with 0x402 (read here: the count of 0x402 words equals the count
    of aborts, and the last word is 0x402 when the last stretch aborted).
  - If the stretch ends earlier: no abort (the chip does not release SDA during the stretch), no 0x402, and the
    transfer goes on (the chip changes its drive again after t_up).
  - expect: "abort" iff the waveform holds an abort, else "complete".
findings(wave, cfg) -> list of strings starting with "N7 <aspect>:"; empty = green.
Standard library only; ledger class spec-derived (test/ledger.yaml id wp8b-n7-i2c-timeout).
"""
T_TO_S = 30e-3
WINDOW_NS = (25_000_000, 35_000_000)


def _pull(wave, line):
    oe, out = wave.changes(line + "__oe"), wave.changes(line + "__out")
    times = sorted({t for t, _ in oe} | {t for t, _ in out})
    res = []
    for t in times:
        e = [v for tc, v in oe if tc <= t][-1]
        o = [v for tc, v in out if tc <= t][-1]
        p = 1 if (e and not o) else 0
        if not res or res[-1][1] != p:
            res.append((t, p))
    return res


def _drive_changes(wave, line):
    return [t for nm in (line + "__oe", line + "__out") for i, (t, v) in enumerate(wave.changes(nm))
            if i > 0 and v != wave.changes(nm)[i - 1][1]]


def findings(wave, cfg):
    clk = cfg["clk_ns"]
    to = cfg["i2c"]["timeout"]
    tr, k_t, c_f, expect = to["tr"], to["k_t"], to["c_f"], to["expect"]
    out = []
    tr_want = int(T_TO_S * (1e9 / clk) // (2 ** k_t))
    if tr != tr_want:
        out.append(f"N7 TR: configured TR {tr}, required floor(30 ms * f_clk / 2^{k_t}) = {tr_want}")
    q = tr * 2 ** k_t
    scl, sda = wave.changes("i2c_scl"), wave.changes("i2c_sda")
    scl_pull, sda_pull = _pull(wave, "i2c_scl"), _pull(wave, "i2c_sda")
    drive = sorted(set(_drive_changes(wave, "i2c_scl") + _drive_changes(wave, "i2c_sda")))
    words = [int(w, 16) for w in cfg.get("rx_words", [])]
    aborts = 0
    last_aborted = False
    for i in range(1, len(scl_pull)):
        t_r, p = scl_pull[i]
        if p != 0 or scl_pull[i - 1][1] != 1:
            continue
        if [v for t, v in scl if t <= t_r][-1] != 0:
            continue                                        # the bus follows the release: no stretch
        ups = [t for t, v in scl if t > t_r and v == 1]
        t_up = ups[0] if ups else wave.end_time
        falls = [t for t, v in scl[1:] if v == 0 and t <= t_r]
        t_fall = falls[-1] if falls else 0
        dur = (t_up - t_r) / clk
        where = f"stretch from the release at {t_r} ns to {t_up} ns ({dur:.0f} cycles, q = {q})"
        if q - 3 <= dur <= q + max(3, c_f):
            out.append(f"N7 undecidable: {where}: the end lies within 3 cycles of q or in [q, q + c_f]")
            last_aborted = False
            continue
        after = [t for t in drive if t > t_r]
        first = after[0] if after else None
        sda_rel = [t for t, v in sda_pull if t > t_r and v == 0]
        if dur >= q:
            ok = first is not None and sda_rel and sda_rel[0] == first
            if not ok:
                out.append(f"N7 abort: {where}: no SDA release as the chip's first drive change after the release "
                           f"(first change at {first} ns)")
                last_aborted = False
                continue
            ta = first
            c = (ta - t_r) / clk
            if not (q <= c <= q + c_f):
                out.append(f"N7 abort: {where}: the abort at {ta} ns is {c:.0f} cycles after the release, "
                           f"outside [{q}, {q + c_f}]")
            if not (WINDOW_NS[0] <= ta - t_fall <= WINDOW_NS[1]):
                out.append(f"N7 window: the abort at {ta} ns is {(ta - t_fall) / 1e6:.4f} ms after the SCL fall at "
                           f"{t_fall} ns, outside [25, 35] ms")
            later = [t for t in drive if t > ta]
            if later:
                out.append(f"N7 after: the chip changes its drive again at {later[0]} ns after the abort")
            stops = [t for t, v in sda[1:] if v == 1 and t > ta and [x for tt, x in scl if tt <= t][-1] == 1]
            if stops:
                out.append(f"N7 after: a STOP at {stops[0]} ns after the abort")
            aborts += 1
            last_aborted = True
        else:
            if sda_rel and sda_rel[0] < t_up and (first is None or sda_rel[0] == first):
                out.append(f"N7 abort: {where}: the chip released SDA at {sda_rel[0]} ns before the stretch ended")
            if not [t for t in drive if t > t_up]:
                out.append(f"N7 complete: {where}: the transfer does not go on after the stretch")
            last_aborted = False
    n402 = words.count(0x402)
    if n402 != aborts:
        out.append(f"N7 rx_words: {n402} word(s) 0x402 for {aborts} abort(s)")
    elif aborts and last_aborted and (not words or words[-1] != 0x402):
        out.append("N7 rx_words: the last word is not 0x402 after the abort")
    shows = "abort" if aborts else "complete"
    if expect != shows:
        out.append(f"N7 expect: cfg expect {expect!r}, the waveform shows {shows!r}")
    return out

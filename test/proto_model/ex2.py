#!/usr/bin/env python3
"""EX2: judge exemption EX2-sigrok-uart-break-needs-whole-frame-low (sigrok 0.5.3 classifies a break by the length of a
low run only; the chip, isa 7.9, by "data and parity bits 0 and the first stop bit sampled 0"). Adopted by the owner
on 2026-11-19 with the selection predicate in form (ii) (batch docs/plans/2026-11-19-s13-batch-w4-1.md item 2). Entry
text: docs/plans/w4-ex2/README.md section 6; review: docs/plans/w4-ex2/review/README.md section 5. Contract (inputs,
pass/fail, command line): docs/plans/w4-ex2/pregate/CONTRACT.md.

select(line, t0_ns, chip, sigrok, samplerate, bit_ns, t_from, t_to)   the selection predicate, form (ii), for the
    frame starting at t0: t0 must be a frame start (the entry: "a frame with start edge t0 (a falling edge from idle
    high)") under the receiver rule the runner uses, uartstim.c7_frames(line, n, parity, bit_ns, t_from, t_to) with
    the chip's n and parity (default bit_ns: the sigrok call's bit time 1e9 / baudrate, armed from 0; calibration
    docs/plans/w4-ex2/calibration/README.md 1.4 and 1.6); the low run from t0 ends at its next rising edge t0 + D
    with S_stop,max + m_c < t0 + D and D x samplerate < break_min_sample_count. S_stop,max = t0 + (3 + ceil(H +
    (L - 1) P)) core-clock cycles (isa 10.6.1: S_k = ceil(t_e) + 2 + ceil(H + k P), bounded over the clock phase),
    L = 1 + n + p + 1, P = NCO_PER / 256 and H = NCO_H / 256 cycles of the configuration the case runs; m_c = 2
    cycles; break_min_sample_count as pd.py L515-520 for the options of the sigrok call (n9.pd_break_min);
    stop_bits >= 1.0 asserted.
window(chip, sigrok, samplerate)   (lower, break_min): D must satisfy lower < D (ns) and D (samples) < break_min.
judge_segment(line, frames, rows, chip, n, parity, bit_ns, ..., start_ns, end_ns)   P for every frame of one stimulus
    segment (the receiver rule of that segment: bit_ns, armed at start_ns), then N9 (a) with clause (b) for the
    selected frames (n9.stim_uart_findings) and a counted finding for every short_low frame P does not select; the
    run_matrix.py receive runs use it per segment (run_matrix.rx_n9a).
main(argv)   command line for the calibration:  python3 -I test/proto_model/ex2.py predicate|clause-b|segment FILE
Standard library only (test/judges/vcd1.py for VCD input; sigrok-cli only in mode segment without given rows).
"""
import bisect
import fractions
import functools
import json
import math
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
for _p in (HERE, HERE.parent / "judges"):
    if str(_p) not in sys.path:
        sys.path.append(str(_p))
import n9  # noqa: E402
import uartstim  # noqa: E402

M_C_CYCLES = 2                   # entry: m_c = 2 cycles (form (ii))
CHIP_PARITIES = ("none", "odd", "even")


def _whole(x, what):
    if isinstance(x, bool) or not isinstance(x, (int, float)) or (isinstance(x, float) and not x.is_integer()):
        raise ValueError(f"{what} {x!r}: want a whole number")
    return int(x)


def check_line(line):
    """A change list [(t_ns, level)]: first at 0, whole ns, strictly increasing, levels 0/1 alternating."""
    out = []
    for e in line:
        if not isinstance(e, (list, tuple)) or len(e) != 2:
            raise ValueError(f"line entry {e!r}: want (t_ns, level)")
        t, v = _whole(e[0], "line time"), e[1]
        if isinstance(v, bool) or v not in (0, 1):
            raise ValueError(f"line level {v!r} at {t} ns: want 0 or 1")
        if not out and t != 0:
            raise ValueError(f"the line's first entry is at {t} ns, not 0")
        if out and t <= out[-1][0]:
            raise ValueError(f"line times not increasing at {t} ns")
        if out and v == out[-1][1]:
            raise ValueError(f"line level {v} repeated at {t} ns")
        out.append((t, v))
    if not out:
        raise ValueError("empty line")
    return out


def check_chip(chip):
    if not isinstance(chip, dict):
        raise ValueError(f"chip {chip!r}: want a dict")
    for k in ("clk_ns", "nco_per", "nco_h", "data_bits", "parity"):
        if k not in chip:
            raise ValueError(f"chip: no {k}")
    clk, per, h, n, p = (chip[k] for k in ("clk_ns", "nco_per", "nco_h", "data_bits", "parity"))
    for what, x, lo in (("clk_ns", clk, 1), ("nco_per", per, 1), ("nco_h", h, 0)):
        if not n9._is_int(x) or x < lo:
            raise ValueError(f"chip {what} {x!r}: want a whole number >= {lo}")
    if not n9._is_int(n) or not 5 <= n <= 9:
        raise ValueError(f"chip data_bits {n!r}: want 5..9")
    if p not in CHIP_PARITIES:
        raise ValueError(f"chip parity {p!r}: want one of {CHIP_PARITIES}")
    return clk, per, h, n, p


def stop_max_cycles(chip):
    """3 + ceil(H + (L - 1) P) with H = nco_h / 256, P = nco_per / 256, L = 1 + n + p + 1; exact in integers."""
    clk, per, h, n, p = check_chip(chip)
    k = n + (0 if p == "none" else 1) + 1                   # L - 1: start, n data, parity, first stop
    return 3 + -(-(h + k * per) // 256)


def _check_sigrok(sigrok):
    b, n, p, sb = n9.check_sigrok_options(sigrok)
    if sb < 1.0:
        raise ValueError(f"EX2 needs the sigrok call's stop_bits >= 1.0, got {sb} (review F7: with 0.0 or 0.5 the "
                         f"window vanishes or reverses)")
    return b, n, p, sb


def window(chip, sigrok, samplerate=10**9):
    """-> (lower, break_min): with D in ns from the start edge, P holds iff lower < D and D x samplerate / 1e9 <
    break_min. lower = (stop_max_cycles + m_c) x clk_ns."""
    _check_sigrok(sigrok)
    return (stop_max_cycles(chip) + M_C_CYCLES) * chip["clk_ns"], n9.pd_break_min(sigrok, samplerate)


@functools.lru_cache(maxsize=8)
def _receiver_starts(ch, n, parity, bit_ns, t_from, t_to):
    """The frame starts uartstim.c7_frames finds on the line ch (a tuple of (t_ns, level)): the receiver rule the
    runner uses (uartcases.stimulus, per segment). Cached: judge_segment asks once per frame of a segment."""
    return frozenset(f["start_ns"] for f in uartstim.c7_frames(ch, n, parity, bit_ns, t_from, t_to))


def select(line, t0_ns, chip, sigrok, samplerate=10**9, bit_ns=None, t_from=0, t_to=None):
    """The selection predicate, form (ii), for the frame with start edge t0_ns. -> dict (contract "P").
    t0 must be a frame start under the receiver rule uartstim.c7_frames(line, chip data_bits, chip parity, bit_ns,
    t_from, t_to), else NOT selected with the reason "... not a frame start ..." (calibration README 1.4: decoy edges
    inside a frame or after a glitch in the start bit were selected when the caller passed them as t0). bit_ns: the
    receiver's bit time in ns, default the sigrok call's 1e9 / baudrate; t_from, t_to: the segment the receiver is
    armed in (judge_segment passes the runner's segment), default the whole line from 0."""
    ch = check_line(line)
    clk, _, _, n, parity = check_chip(chip)
    baud = _check_sigrok(sigrok)[0]
    sr = _whole(samplerate, "samplerate")
    if sr <= 0:
        raise ValueError(f"samplerate {sr}: want > 0")
    t0 = _whole(t0_ns, "t0_ns")
    rb = 1e9 / baud if bit_ns is None else bit_ns
    if isinstance(rb, bool) or not isinstance(rb, (int, float)) or not math.isfinite(rb) or rb <= 0:
        raise ValueError(f"receiver bit_ns {rb!r}: want a number > 0")
    t_from = _whole(t_from, "t_from")
    t_to = None if t_to is None else _whole(t_to, "t_to")
    cyc = stop_max_cycles(chip)
    s_max = t0 + cyc * clk
    lower = s_max + M_C_CYCLES * clk
    bmin = n9.pd_break_min(sigrok, sr)
    res = {"selected": False, "reasons": [], "t0_ns": t0, "D_ns": None, "s_stop_max_ns": s_max, "lower_ns": lower,
           "margin_lower_ns": None, "break_min": bmin, "D_samples": None, "margin_upper_samples": None}
    times = [t for t, _ in ch]
    j = bisect.bisect_left(times, t0)
    if not (0 < j < len(ch) and ch[j][0] == t0 and ch[j][1] == 0 and ch[j - 1][1] == 1):
        res["reasons"].append(f"no falling edge from high at t0 = {t0} ns")
        return res
    if t0 not in _receiver_starts(tuple(ch), n, parity, rb, t_from, t_to):
        res["reasons"].append(f"t0 = {t0} ns is not a frame start under the receiver rule (uartstim.c7_frames, bit "
                              f"time {rb:g} ns, armed from {t_from} ns): inside a frame, before the previous frame's "
                              f"first stop-bit centre or before the line is high again after a stop bit sampled 0, "
                              f"or a false start (the line high at the start bit's centre)")
        return res
    if j + 1 >= len(ch):
        res["reasons"].append(f"the line does not return high after t0 = {t0} ns")
        return res
    d = ch[j + 1][0] - t0                                   # levels alternate: the next change is the rise
    ds = fractions.Fraction(d * sr, 10**9)
    ds = int(ds) if ds.denominator == 1 else ds
    res.update({"D_ns": d, "D_samples": ds, "margin_lower_ns": t0 + d - lower, "margin_upper_samples": bmin - ds})
    if not lower < t0 + d:
        res["reasons"].append(f"low run D = {d} ns ends at or before S_stop,max + m_c = t0 + {lower - t0} ns "
                              f"(S_stop,max = t0 + {cyc} cycles of {clk} ns, m_c = {M_C_CYCLES} cycles)")
    if not ds < bmin:
        res["reasons"].append(f"low run of {ds} samples is not below break_min_sample_count = {bmin} "
                              f"(sigrok reports Break)")
    res["selected"] = not res["reasons"]
    return res


def judge_segment(line, frames, rows, chip, n, parity, bit_ns, samplerate=10**9, exemption_off=None, start_ns=0,
                  end_ns=None):
    """One stimulus segment as the W3 matrix runner judges it (contract "Use in the W3 matrix"). frames: the C7
    frames with "kind"; rows: sigrok's rows of the segment (call n9.sigrok_uart_rows(vcd, 1e9 / bit_ns, n,
    parity)). -> (counted findings, recorded lines, P's result per frame).
    exemption_off (EX2 calibration step 3, docs/plans/w4-ex2/calibration/README.md): None while the exemption is in
    force for the run, else the reason it is not (run_matrix.ex2_exemption_state: N3 red for the run, replacement rule
    (a)). The entry: "The override applies only when this predicate holds AND the replacement rule passes". So a
    selected frame's missing Break is waived (recorded, not counted) only when exemption_off is None AND clause (b)
    passes for that frame; otherwise, unless sigrok gave an rx-break row for the frame, the missing Break is counted
    (isa 7.9: FE + BRK), next to clause (b)'s own findings. The default None is the contract's P + B behaviour (the
    calibration CLI); run_matrix.run_case passes the run's state.
    start_ns, end_ns: the segment's bounds as the runner cuts it (uartcases.stimulus finds its frames with
    uartstim.c7_frames(line, n, parity, bit_ns, start_ns, end_ns)); select() checks every t0 against that receiver
    rule (calibration README 1.6). Default: the receiver armed from 0 over the whole line."""
    sig = n9.uart_options(1e9 / bit_ns, n, parity)
    sels = [select(line, f["start_ns"], chip, sig, samplerate, bit_ns=bit_ns, t_from=start_ns, t_to=end_ns)
            for f in frames]
    marked = [dict(f, ex2=s["selected"]) for f, s in zip(frames, sels)]
    findings = list(n9.stim_uart_findings(rows, marked, n, parity, bit_ns))
    recorded = []
    clk = chip["clk_ns"]
    for i, (f, s, mine) in enumerate(zip(frames, sels, n9.frame_rows(rows, frames))):
        kind = f.get("kind", "good")
        got = sorted({r[2] for r in mine})
        if s["selected"]:
            cb = n9.ex2_clause_b_findings(mine, f["start_ns"], sig)        # as n9.stim_uart_findings judges it
            off = exemption_off or ("clause (b) red for this frame" if cb else None)
            head = (f"EX2 frame {i} at {f['start_ns']} ns ({kind}): selected (D = {s['D_ns']} ns; S_stop,max + m_c = "
                    f"t0 + {s['lower_ns'] - f['start_ns']} ns, margin {s['margin_lower_ns']} ns = "
                    f"{s['margin_lower_ns'] / clk:.2f} cycles; break_min_sample_count {s['break_min']}, margin "
                    f"{s['margin_upper_samples']} samples); sigrok classes {got}; ")
            if off is None:
                recorded.append(head + "isa 7.9 FE + BRK, sigrok's Break class waived: recorded, not counted (EX2); "
                                       "judged by clause (b)")
            else:
                recorded.append(head + f"judged by clause (b); EX2 not applied ({off})")
                nap = (f"frame {i} at {f['start_ns']} ns ({kind}): EX2 not applied ({off}): isa 7.9 FE + BRK, sigrok "
                       f"gives no rx-break for this frame - counted")
                if "rx-break" not in got:
                    findings.append(nap)
        elif kind == "short_low":
            findings.append(f"frame {i} at {f['start_ns']} ns (short_low): not selected by the EX2 predicate "
                            f"({'; '.join(s['reasons'])}): no exemption, isa 7.9 FE + BRK needs sigrok's Break; "
                            f"sigrok classes {got}")
    return findings, recorded, sels


# ---------------------------------------------------------------- command line (contract "Command line")

def _details_p(r):
    t0 = r["t0_ns"]
    out = (f"D={r['D_ns']} ns; S_stop,max=t0+{r['s_stop_max_ns'] - t0} ns; lower=t0+{r['lower_ns'] - t0} ns; "
           f"margin_lower={r['margin_lower_ns']} ns; break_min={r['break_min']}; D_samples={r['D_samples']}; "
           f"margin_upper={r['margin_upper_samples']}")
    return out + (f"; reasons: {' | '.join(r['reasons'])}" if r["reasons"] else "")


def _mode_predicate(c, base):
    if ("line" in c) == ("vcd" in c):
        raise ValueError("give exactly one of line and vcd")
    if "vcd" in c:
        import vcd1
        w = vcd1.parse_file(str(base / c["vcd"]))
        line, sr = w.changes(c.get("signal", "uart_rx")), 10**12 // w.timescale_ps
    else:
        line, sr = c["line"], 10**9
    r = select(line, c["t0_ns"], c["chip"], c["sigrok"], c.get("samplerate", sr))
    return ("SELECTED" if r["selected"] else "NOT_SELECTED"), _details_p(r)


def _mode_clause_b(c, base):
    rows = c["rows"]
    if "next_t0" in c:
        rows = [r for r in rows if r[0] < c["next_t0"]]
    f = n9.ex2_clause_b_findings(rows, c["t0"], c["sigrok"], c.get("samplerate", 10**9))
    return ("FAIL" if f else "PASS"), " | ".join(f) or "no finding"


def _mode_segment(c, base):
    import uartstim
    import vcd1
    path = base / c["vcd"]
    line = vcd1.parse_file(str(path)).changes("uart_rx")
    chip, T = c["chip"], c["bit_ns"]
    n, parity = check_chip(chip)[3:]
    lo, hi = c.get("start_ns", 0), c.get("end_ns")
    frames = uartstim.c7_frames(line, n, parity, T, lo, hi)
    if len(c["kinds"]) != len(frames):
        raise ValueError(f"{len(frames)} C7 frames on the line, {len(c['kinds'])} kinds given")
    for f, k in zip(frames, c["kinds"]):
        f["kind"] = k
    rows = c["rows"] if "rows" in c else n9.sigrok_uart_rows(path, 1e9 / T, n, parity)
    rows = sorted(tuple(r) for r in rows if lo <= r[0] and (hi is None or r[0] < hi))
    findings, _, sels = judge_segment(line, frames, rows, chip, n, parity, T, start_ns=lo, end_ns=hi)
    sel = [f["start_ns"] for f, s in zip(frames, sels) if s["selected"]]
    return ("FAIL" if findings else "PASS"), f"selected {sel}; " + (" | ".join(findings) or "no finding")


MODES = {"predicate": _mode_predicate, "clause-b": _mode_clause_b, "segment": _mode_segment}
INPUT_ERRORS = (ValueError, KeyError, TypeError, IndexError, OSError, RuntimeError)


def main(argv):
    if len(argv) != 2 or argv[0] not in MODES:
        print(f"usage: ex2.py {'|'.join(MODES)} CASES.json", file=sys.stderr)
        return 2
    mode, path = argv
    try:
        cases = json.loads(pathlib.Path(path).read_text())
    except (OSError, ValueError) as e:
        print(f"ex2: cannot read {path}: {e}", file=sys.stderr)
        return 2
    if not isinstance(cases, list):
        print(f"ex2: {path} is not a JSON list", file=sys.stderr)
        return 2
    base = pathlib.Path(path).resolve().parent
    counts, n_exp, n_agree, unexpected_error = {}, 0, 0, 0
    import vcd1
    for k, c in enumerate(cases):
        cid = c.get("id") if isinstance(c, dict) else None
        expect = c.get("expect") if isinstance(c, dict) else None
        try:
            if not isinstance(cid, str):
                raise ValueError("a case must be an object with a string id")
            verdict, details = MODES[mode](c, base)
        except INPUT_ERRORS + (vcd1.VcdError,) as e:
            verdict, details = "ERROR", f"{type(e).__name__}: {e}"
        counts[verdict] = counts.get(verdict, 0) + 1
        parts = [cid if isinstance(cid, str) else f"case{k}", verdict]
        if expect is not None:
            n_exp += 1
            n_agree += expect == verdict
            parts += [f"expect={expect}", "AGREE" if expect == verdict else "DISAGREE"]
        elif verdict == "ERROR":
            unexpected_error += 1
        print("\t".join(parts + [details]))
    print(f"SUMMARY: {mode} {len(cases)} cases: " + ", ".join(f"{v} {counts[v]}" for v in sorted(counts))
          + f"; expect given for {n_exp}: {n_agree} AGREE, {n_exp - n_agree} DISAGREE")
    return 0 if n_agree == n_exp and unexpected_error == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

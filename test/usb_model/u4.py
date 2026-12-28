#!/usr/bin/env python3
"""U4 sweep driver (W3-U step U4; docs/plans/2026-11-14-w3u-subplan.md row U4): the margins of fw/usb on the reference
model with the judge stimuli of this directory (ValentyUSB packets resampled by test/judges/usb_resample.py, both
clocks), for s13 batch 1f (isa 6.11 CLKREC_ADV, 6.13.2 / 6.15 SE0_MIN, 6.14.2 post-EOP budget, 6.20 item 6; model
questions.txt Q65).

Parts (each writes DIR/<part>.json and prints a summary):
  skew   the D+/D- skew of the judge stimulus itself (pair_skews over every matrix run's pad events)
  adv    CLKREC_ADV 0..15 (NCO_CTL [7:4], isa 2.15.3; with_clkrec_adv on the source as assembled for the clock) x
         the matrix (cases.all_cases, U-09 with its host-ACK run) x rates -1.5 %, 0, +1.5 % x both clocks, judged by
         run_matrix.judge_run without sigrok (run, crc, tx, ta, ka, nr, tr, rb; sigrok and the stimulus self-check
         are about the stimulus and the device's transmit, which CLKREC_ADV does not change, and are in the matrix)
  rate   per CLKREC_ADV and clock, the host rate window of U-03 (OUT + 8-byte DATA0 with stuffing, read-back): rates
         RATE_SWEEP, the contiguous passing range around 0 (same judges)
  pskew  per CLKREC_ADV, clock and rate (-1.5 %, 0, +1.5 %), U-03 with D- moved SKEW_CYCLES later than D+ on every
         J<->K transition of the stimulus (skew_events): the largest skew from 0 that still passes. Verdict on the
         device side only (device_verdict: run, the transcript with the SCRIPTED host packet times, read-back): run 1
         showed that the judge view's host-packet decoder (linedec, author code) ends a host packet at the 1-cycle
         SE0 / SE1 transients of a skewed pair, so judge_run's tr went red at 1 cycle with the read-back correct
  se0    SE0_MIN against the stimulus, U-02 (IN -> NAK), both clocks, 4 sub-cycle phases (shift_events): (accept)
         the token's EOP SE0 set to w ns; (reject) an SE0 of w ns inside the token (D- rises w ns after D+ falls at
         one K->J transition, the one followed by the longest J). The verdict is the device's reply: one valid NAK
  path   the post-EOP path: for each reply of U-01, U-02, U-03, U-04, U-09 at rate 0, the model state at every cycle
         counter N around the host EOP (truncate + export): the WAIT PKTEOP retire d, the CTL PKT_TX_START retire,
         cycles = CTL - d + 1 (the hand count's convention, docs/plans/w2-count-drafts/usb.features.md "C1 static
         worst-case cycle counts"); and, at every rate, pin to pin from the host's SE0->J to the device's first J->K

usage: u4.py --fw fw/usb/usb_device.s --out DIR [--parts skew,adv,rate,pskew,se0,path]
Needs the image (pasm, modelrun_cli; no sigrok). Pure functions are tested by tests/test_u4.py on the host.
"""
import argparse
import json
import math
import os
import pathlib
import re
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent.parent
NOMINAL_NS = 1e9 / 1.5e6
PADS = ("uio_in_0", "uio_in_1")            # D+, D- (cases.py)
J, K, SE0, SE1 = (0, 1), (1, 0), (0, 0), (1, 1)


# ------------------------------------------------------------------------------------------- pure functions

def with_clkrec_adv(text, adv):
    """The source with NCO_CTL [7:4] = adv (isa 2.15.3), other bits kept; the .config line must be there once."""
    if not (isinstance(adv, int) and 0 <= adv <= 15):
        raise ValueError(f"CLKREC_ADV {adv!r}: 0..15")
    pat = re.compile(r"^(\s*\.config\s+NCO_CTL\s*,\s*)0x([0-9A-Fa-f]+)", re.M)
    found = pat.findall(text)
    if len(found) != 1:
        raise ValueError(f".config NCO_CTL found {len(found)} times, expected once")
    return pat.sub(lambda m: m.group(1) + f"0x{(int(m.group(2), 16) & ~0xF0) | (adv << 4):04X}", text)


def _timeline(ev):
    """[(t, state)] of the pair: the state from each change time on (state = (D+, D-))."""
    times = sorted({t for p in PADS for t, _ in ev[p]})
    out = []
    for t in times:
        st = tuple(_level(ev[p], t) for p in PADS)
        if not out or out[-1][1] != st:
            out.append((t, st))
    return out


def _level(ch, t):
    v = ch[0][1]
    for tc, vc in ch:
        if tc <= t:
            v = vc
        else:
            break
    return v


def jk_transitions(ev):
    """Direct J<->K transitions (both pins change in the same ns): [(t, "JK" | "KJ")]."""
    tl = _timeline(ev)
    return [(t, ("JK" if s == K else "KJ")) for (_, p), (t, s) in zip(tl, tl[1:]) if {p, s} == {J, K}]


def pair_skews(ev, max_ns=NOMINAL_NS / 2):
    """The skew of every J<->K transition in ns: 0 when both pins change in the same ns, else the time between the
    two pins' changes when the pair passes one intermediate state (SE0 or SE1) shorter than max_ns. A longer
    intermediate state (an EOP's SE0) is no transition."""
    tl = _timeline(ev)
    out = []
    for i in range(1, len(tl)):
        p, s = tl[i - 1][1], tl[i][1]
        if {p, s} == {J, K}:
            out.append(0)
        elif p in (J, K) and s in (SE0, SE1) and i + 1 < len(tl) and {p, tl[i + 1][1]} == {J, K} \
                and tl[i + 1][0] - tl[i][0] < max_ns:
            out.append(tl[i + 1][0] - tl[i][0])
    return out


def skew_events(ev, skew_ns, late="uio_in_1", only=None):
    """ev with the `late` pin's change moved skew_ns later on every direct J<->K transition (or on those at the
    times in `only`). ValueError if a moved change would reach that pin's next change."""
    times = {t for t, _ in jk_transitions(ev)}
    if only is not None:
        times &= set(only)
    out = {p: list(ev[p]) for p in PADS}
    ch = out[late]
    for i, (t, v) in enumerate(ch):
        if t in times and t > 0:
            nt = t + skew_ns
            if i + 1 < len(ch) and nt >= ch[i + 1][0]:
                raise ValueError(f"skew {skew_ns} ns at {t} ns reaches the next change of {late} at {ch[i + 1][0]} ns")
            ch[i] = (nt, v)
    return out


def se0_intervals(ev):
    tl = _timeline(ev)
    return [(t, tl[i + 1][0] if i + 1 < len(tl) else None) for i, (t, s) in enumerate(tl) if s == SE0]


def set_se0_width(ev, t_start, width_ns):
    """The SE0 that starts at t_start made width_ns long: the change(s) that end it move to t_start + width_ns."""
    iv = [x for x in se0_intervals(ev) if x[0] == t_start]
    if not iv or iv[0][1] is None:
        raise ValueError(f"no closed SE0 starts at {t_start} ns")
    t_end, nt = iv[0][1], t_start + width_ns
    out = {}
    for p in PADS:
        ch = list(ev[p])
        for i, (t, v) in enumerate(ch):
            if t == t_end:
                if (i + 1 < len(ch) and nt >= ch[i + 1][0]) or nt <= ch[i - 1][0]:
                    raise ValueError(f"SE0 width {width_ns} ns crosses another change of {p}")
                ch[i] = (nt, v)
        out[p] = ch
    return out


def shift_events(ev, dt):
    return {p: [(t + dt if t > 0 else t, v) for t, v in ev[p]] for p in PADS}


_PAD = re.compile(r"^pad (\d+) (\S+) ([01])\s*$")


def script_events(text):
    ev = {}
    for line in text.splitlines():
        m = _PAD.match(line)
        if m:
            ev.setdefault(m.group(2), []).append((int(m.group(1)), int(m.group(3))))
    return ev


def with_events(text, ev):
    """The script with its pad lines replaced by ev (at the place of the first pad line, sorted by time, pad)."""
    lines = text.splitlines()
    idx = [i for i, l in enumerate(lines) if _PAD.match(l)]
    pads = [f"pad {t} {p} {v}" for t, p, v in sorted((t, p, v) for p in ev for t, v in ev[p])]
    body = [l for l in lines if not _PAD.match(l)]
    at = idx[0] if idx else len(body) - 1
    return "\n".join(body[:at] + pads + body[at:]) + "\n"


def truncate(text, n, period):
    """The script cut to cycles 0..n-1: run n; pad events at or after n * period and OPs at or after cycle n
    left out (the script format requires them inside the run)."""
    out = []
    for line in text.splitlines():
        f = line.split()
        if f and f[0] == "run":
            out.append(f"run {n}")
        elif f and f[0] == "pad" and int(f[1]) >= n * period:
            continue
        elif f and f[0] == "op" and int(f[1]) >= n:
            continue
        else:
            out.append(line)
    return "\n".join(out) + "\n"


def post_eop_path(states, wait_word, ctl_words):
    """states [(N, export dict)] for consecutive N (the word in DOUT in cycle N and its PC): the first CTL
    PKT_TX_START in DOUT (ctl), the last cycle before it in which the WAIT PKTEOP word left DOUT (d: the WAIT
    retired), cycles = ctl - d + 1 and the PCs of d..ctl. None without both."""
    ctl = next((n for n, s in states if s.get("core0.DOUT") in ctl_words), None)
    if ctl is None:
        return None
    d = None
    for (n, s), (_, s2) in zip(states, states[1:]):
        if n >= ctl:
            break
        if s.get("core0.DOUT") == wait_word and (s2.get("core0.PC"), s2.get("core0.DOUT")) != \
                (s.get("core0.PC"), s.get("core0.DOUT")):
            d = n
    if d is None:
        return None
    return {"d": d, "ctl": ctl, "cycles": ctl - d + 1, "pcs": [s.get("core0.PC") for n, s in states if d <= n <= ctl]}


def pass_range(values, passes, ref):
    """The contiguous range of values around ref (values sorted) in which every one passes; None if ref fails."""
    i = values.index(ref)
    if not passes[i]:
        return None
    lo = hi = i
    while lo > 0 and passes[lo - 1]:
        lo -= 1
    while hi + 1 < len(values) and passes[hi + 1]:
        hi += 1
    return values[lo], values[hi]


def sweep_summary(rows):
    """rows [{"w", "nak": [verdict per phase]}] in increasing w: all_from = the least w from which every row is
    all-true, none_upto = the greatest w up to which every row is all-false, all_upto / none_from the same the other
    way round (None where the end row does not qualify); mixed = the widths with phase-dependent verdicts; changes =
    how often the verdict changes between all-true and all-false along w, the mixed rows left out (1 = one boundary)."""
    cls = [("all" if all(r["nak"]) else "none" if not any(r["nak"]) else "mixed") for r in rows]
    ws = [r["w"] for r in rows]
    pure = [c for c in cls if c != "mixed"]

    def tail(c):
        k = len(cls)
        while k > 0 and cls[k - 1] == c:
            k -= 1
        return ws[k] if k < len(cls) else None

    def head(c):
        k = 0
        while k < len(cls) and cls[k] == c:
            k += 1
        return ws[k - 1] if k > 0 else None

    return {"all_from": tail("all"), "none_upto": head("none"), "all_upto": head("all"), "none_from": tail("none"),
            "mixed": [w for w, c in zip(ws, cls) if c == "mixed"],
            "changes": sum(1 for a, b in zip(pure, pure[1:]) if a != b)}


def fail_band(rows):
    """The reception-failure band of an SE0 sweep (rows as sweep_summary): eop_from = the start of the trailing
    all-loss region (the final all-false rows and the phase-dependent rows just before them: the SE0 taken as an
    EOP, or, at a small CLKREC_ADV, the bit after a long SE0 dropped; the name is kept from the first use);
    below it, the widths with at least one false phase (first_fail, last_fail, n_fail) and those false at every
    phase (all_fail)."""
    cls = [("all" if all(r["nak"]) else "none" if not any(r["nak"]) else "mixed") for r in rows]
    ws = [r["w"] for r in rows]
    j = len(cls)
    while j > 0 and cls[j - 1] == "none":
        j -= 1
    if j < len(cls):
        while j > 0 and cls[j - 1] == "mixed":
            j -= 1
    eop = ws[j] if j < len(cls) else None
    below = [r for r in rows if eop is None or r["w"] < eop]
    fails = [r["w"] for r in below if not all(r["nak"])]
    return {"first_fail": min(fails) if fails else None, "last_fail": max(fails) if fails else None,
            "all_fail": [r["w"] for r in below if not any(r["nak"])], "eop_from": eop, "n_fail": len(fails)}


def nco_trace(states, p, adv):
    """Per cycle N of consecutive states [(N, export)]: the tick (isa 2.6: ACC + 256 >= p), the ACC a cycle without
    a re-phase would leave (next_normal), and whether ACC(N+1) is the re-phase value of isa 6.11 instead,
    min(p // 2 + 256 * adv, p - 256). A re-phase does not suppress a tick in its own cycle."""
    reph = min(p // 2 + 256 * adv, p - 256)
    out = []
    for (n, st), (_, st2) in zip(states, states[1:]):
        acc, nxt = st["core0.ACC"], st2["core0.ACC"]
        tick = acc + 256 >= p
        normal = acc + 256 - p if tick else acc + 256
        out.append({"N": n, "acc": acc, "tick": tick, "next_normal": normal, "next": nxt,
                    "rephase": nxt != normal and nxt == reph})
    return out


def limit_search(f, hi, coarse, fine):
    """The largest s with f(s) True for every s evaluated from 0: coarse steps 0, coarse, ... (and hi itself) up to
    the first coarse failure, then fine steps up from the last passing coarse point. -> (limit or None, the first
    failing s or None, the points evaluated in order). A failure narrower than a coarse step between two passing
    coarse points is not seen (the bands measured so far are >= 34 ns wide at some phase)."""
    pts, last, grid = [], None, list(range(0, hi + 1, coarse))
    if grid[-1] != hi:
        grid.append(hi)
    for s in grid:
        pts.append(s)
        if not f(s):
            if last is None:
                return None, s, pts
            for t in range(last + fine, s, fine):
                pts.append(t)
                if not f(t):
                    return last, t, pts
                last = t
            return last, s, pts
        last = s
    return last, None, pts


def tick_rows(states, p, adv, v):
    """One row per tick of nco_trace over states: N, whether the cycle also re-phased, the line state v[N] in that
    cycle, and the decoder state after it (state N + 1): RXBIT, RX_BITS, STUFF_CNT."""
    nxt = {n: st for n, st in states}
    out = []
    for r in nco_trace(states, p, adv):
        if r["tick"]:
            after = nxt[r["N"] + 1]
            out.append({"N": r["N"], "rephase": r["rephase"], "V": v.get(r["N"]), "RXBIT": after.get("core0.RXBIT"),
                        "RX_BITS": after.get("core0.RX_BITS"), "STUFF_CNT": after.get("core0.STUFF_CNT")})
    return out


def first_divergence(a, b, keys):
    """The first index at which the rows of a and b differ in keys (or one list ends); None if they agree."""
    for i, (x, y) in enumerate(zip(a, b)):
        if tuple(x.get(k) for k in keys) != tuple(y.get(k) for k in keys):
            return i
    return None if len(a) == len(b) else min(len(a), len(b))


def runs(values):
    out = []
    for v in values:
        if out and v == out[-1][1] + 1:
            out[-1] = (out[-1][0], v)
        else:
            out.append((v, v))
    return out


# ------------------------------------------------------------------------------------------- model runs (image)

RATES = (-0.015, 0.0, 0.015)
RATE_SWEEP = [round(-0.12 + 0.005 * k, 4) for k in range(49)]
SKEW_CYCLES = list(range(0, 25))
SE0_WIDTHS = {"accept": list(range(200, 902, 2)), "reject": list(range(0, 902, 2))}
BAND_WIDTHS = list(range(0, 462, 2))
DSKEW_NS = list(range(0, 462, 2))
PHASES = (0, 0.25, 0.5, 0.75)             # fractions of a clock period, the stimulus shifted by round(f * period) ns
SETS = {"A": {20: 7, 25: 6}, "B": {20: 6, 25: 5}}   # isa 6.11 pair rows: 2/7/6 and 1/6/5


def _mods():
    sys.path.insert(0, str(HERE))
    sys.path.insert(0, str(REPO / "test" / "judges"))
    import cases  # noqa: E402
    import linedec  # noqa: E402
    import run_matrix as rm  # noqa: E402
    import vcd1  # noqa: E402
    return cases, linedec, rm, vcd1


def assemble_text(text, out, tag):
    cases, linedec, rm, vcd1 = _mods()
    d = out / "build" / tag
    d.mkdir(parents=True, exist_ok=True)
    (d / "usb_device.s").write_text(text)
    r = subprocess.run([rm.PASM, "--tw", "8", "--prog-depth", "256", "--r", "0.8", "usb_device.s"], cwd=d,
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"pasm {tag}: {r.stdout}{r.stderr}")
    words = [l for l in (d / "usb_device.hex").read_text().splitlines() if l.strip() and not l.startswith("#")]
    return {"dir": d, "hex": d / "usb_device.hex", "recs": cases.parse_cfg((d / "usb_device.cfg").read_text()),
            "n": len(words), "count": json.loads(r.stdout.strip().splitlines()[-1]),
            "lst": (d / "usb_device.lst").read_text() if (d / "usb_device.lst").exists() else ""}


def run_text(rd, text, build):
    cases, linedec, rm, vcd1 = _mods()
    rd.mkdir(parents=True, exist_ok=True)
    (rd / build["hex"].name).write_bytes(build["hex"].read_bytes())
    (rd / "script.txt").write_text(text)
    return subprocess.run([rm.MODELRUN, "script.txt", "pad.vcd", "--export", "state.txt"], cwd=rd,
                          capture_output=True, text=True)


def judged(rd, case, meta, period, r):
    cases, linedec, rm, vcd1 = _mods()
    res, extra = rm.judge_run(rd, case, meta, period, r, False)
    res = {k: v for k, v in res.items() if k not in ("sig", "stim")}
    fails = sorted(k for k, v in res.items() if v[0] == "FAIL")
    return not fails, fails, res, extra


def device_packets(rd, period):
    cases, linedec, rm, vcd1 = _mods()
    pad = vcd1.parse_file(rd / "pad.vcd")
    view = vcd1.judge_view(pad, {"usb_dp": "uio_0", "usb_dm": "uio_1"}, [])
    return [p for p in linedec.packets(view, cases.BIT_NS) if p["driver"] == "d"]


def nak_ok(rd, period, r):
    if r.returncode != 0:
        return False, "modelrun failed"
    dev = device_packets(rd, period)
    ok = (len(dev) == 1 and dev[0].get("name") == "NAK" and dev[0].get("sync_ok") and dev[0].get("pid_ok")
          and not dev[0]["stuff_err"] and dev[0]["eop"] is not None)
    return ok, " ".join(f"{p.get('name')}@{p['t0']}" for p in dev) or "no reply"


def device_verdict(rd, case, meta, period, r):
    """(ok, failing judges, findings): run (exit 0, no trap), tr (checks.transcript_findings on the device packets
    with the scripted host times of meta, not the judge view's decode of the host side), rb (as run_matrix)."""
    cases, linedec, rm, vcd1 = _mods()
    import checks  # noqa: E402
    if r.returncode != 0:
        return False, ["run"], {"run": [f"modelrun rc={r.returncode}: {r.stderr.strip()[-300:]}"]}
    st = rm.parse_state(rd / "state.txt")
    res = {"run": [f"core0 trapped (ILL = 1, PC 0x{st['core0.PC']:02X})"] if st.get("core0.ILL") else []}
    devl = [{"name": p.get("name") or "?", "t0": p["t0"], "payload": p.get("payload", []),
             "valid": bool(p.get("sync_ok") and p.get("pid_ok") and not p["stuff_err"] and p["eop"] is not None
                           and not p["mixed"])} for p in device_packets(rd, period)]
    host = [{k: h[k] for k in ("name", "t0", "eop_end", "expect", "payload")} for h in meta["host"]]
    res["tr"] = checks.transcript_findings(host, devl, cases.BIT_NS, cases.NO_RESPONSE_BITS)
    if case.readback is not None:
        got = [st.get(f"core0.RXF.{k}") for k in range(st.get("core0.RXF.COUNT", 0))]
        res["rb"] = ([] if got == list(case.readback) else
                     ["RX FIFO " + " ".join(f"{w:04X}" if isinstance(w, int) else str(w) for w in got)])
        if not (st.get("EVT", 0) & 1):
            res["rb"].append("EV0 not set")
    fails = sorted(k for k, v in res.items() if v)
    return not fails, fails, {k: v[:2] for k, v in res.items() if v}


def run_case_all(case, period, factor, build, rd, transform=None, light=False):
    """One case at one rate (U-09 with its host-ACK run); transform(text) -> text applied to each script.
    -> [(run tag, ok, fails, findings)]"""
    cases, linedec, rm, vcd1 = _mods()
    text, meta = cases.script(case, period, factor, build["hex"].name, build["recs"], build["n"])
    if transform:
        text = transform(text)
    r = run_text(rd, text, build)
    if light:
        if case.host_ack:
            raise ValueError("light verdict without the host-ACK run")
        return [("",) + device_verdict(rd, case, meta, period, r)]
    ok, fails, res, extra = judged(rd, case, meta, period, r)
    out = [("", ok, fails, {k: v[1][:2] for k, v in res.items() if v[0] == "FAIL"})]
    if case.host_ack:
        dev = extra[0] if extra else []
        data = [x for x in dev if (x.get("name") or "").startswith("DATA")]
        if not data or data[0]["eop"] is None:
            out.append(("_ack", False, ["run"], {"run": ["no device DATA: host ACK not placed"]}))
        else:
            ack = cases.Pkt("ACK", cases.handshake(cases.PID.ACK), "NONE")
            t_ack = data[0]["eop"] + cases.HOST_ACK_AFTER * cases.BIT_NS / factor
            text2, meta2 = cases.script(case, period, factor, build["hex"].name, build["recs"], build["n"],
                                        extra=(ack, t_ack))
            if transform:
                text2 = transform(text2)
            r2 = run_text(rd, text2, build)
            ok2, fails2, res2, _ = judged(rd, case, meta2, period, r2)
            out.append(("_ack", ok2, fails2, {k: v[1][:2] for k, v in res2.items() if v[0] == "FAIL"}))
    return out


def part_skew(src, out):
    cases, linedec, rm, vcd1 = _mods()
    sk, n = {}, 0
    for p in (20, 25):
        b = assemble_text(cases.source_for_clock(src, p), out, f"p{p}")
        for case in cases.all_cases():
            for rate in RATES:
                text, _ = cases.script(case, p, 1 + rate, b["hex"].name, b["recs"], b["n"])
                for s in pair_skews(script_events(text)):
                    sk[s] = sk.get(s, 0) + 1
                    n += 1
    res = {"transitions": n, "skew_ns_histogram": sk}
    print(f"skew: {n} J<->K transitions in the stimuli of 14 cases x 2 clocks x 3 rates; skew histogram (ns: count) {sk}")
    return res


def part_adv(src, out):
    cases, linedec, rm, vcd1 = _mods()
    res = []
    for p in (20, 25):
        for adv in range(16):
            b = assemble_text(with_clkrec_adv(cases.source_for_clock(src, p), adv), out, f"p{p}_adv{adv}")
            n_ok, fails = 0, []
            for case in cases.all_cases():
                for rate in RATES:
                    for tag, ok, f, why in run_case_all(case, p, 1 + rate, b, out / "work" / "adv"):
                        n_ok += ok
                        if not ok:
                            fails.append({"run": f"{case.cid}{tag}_r{rate * 100:+.1f}", "judges": f, "why": why})
            total = n_ok + len(fails)
            res.append({"period": p, "adv": adv, "pass": n_ok, "total": total, "fails": fails})
            print(f"adv: clk {p} ns CLKREC_ADV {adv:2d}: {n_ok}/{total} runs pass"
                  + (f"; first fails {[x['run'] + ':' + ','.join(x['judges']) for x in fails[:4]]}" if fails else ""),
                  flush=True)
    return res


def _u(cid):
    cases, linedec, rm, vcd1 = _mods()
    return next(c for c in cases.all_cases() if c.cid == cid)


def part_rate(src, out):
    cases, linedec, rm, vcd1 = _mods()
    case, res = _u("U-03"), []
    for p in (20, 25):
        for adv in range(16):
            b = assemble_text(with_clkrec_adv(cases.source_for_clock(src, p), adv), out, f"p{p}_adv{adv}")
            passes, first_fail = [], {}
            for rate in RATE_SWEEP:
                (tag, ok, f, why), = run_case_all(case, p, 1 + rate, b, out / "work" / "rate")
                passes.append(ok)
                if not ok:
                    first_fail[rate] = f
            rr = pass_range(RATE_SWEEP, passes, 0.0)
            lo_f = first_fail.get(round(rr[0] - 0.005, 4)) if rr else None
            hi_f = first_fail.get(round(rr[1] + 0.005, 4)) if rr else None
            res.append({"period": p, "adv": adv, "window": rr, "fail_below": lo_f, "fail_above": hi_f,
                        "passes": passes})
            print(f"rate: clk {p} ns CLKREC_ADV {adv:2d}: U-03 passes for host rate "
                  + (f"{rr[0] * 100:+.1f} % .. {rr[1] * 100:+.1f} %" if rr else "none around 0")
                  + f" (judges red just outside: {lo_f} / {hi_f})", flush=True)
    return res


def part_pskew(src, out):
    cases, linedec, rm, vcd1 = _mods()
    case, res = _u("U-03"), []
    for p in (20, 25):
        for adv in range(16):
            b = assemble_text(with_clkrec_adv(cases.source_for_clock(src, p), adv), out, f"p{p}_adv{adv}")
            row = {"period": p, "adv": adv, "max_skew_cycles": {}}
            for rate in RATES:
                best, why = None, None
                for s in SKEW_CYCLES:
                    def tf(text, s=s):
                        return with_events(text, skew_events(script_events(text), s * p))
                    (tag, ok, f, w), = run_case_all(case, p, 1 + rate, b, out / "work" / "pskew", transform=tf,
                                                    light=True)
                    if not ok:
                        why = f"{s} cycles: {','.join(f)}: {w}"
                        break
                    best = s
                row["max_skew_cycles"][f"{rate * 100:+.1f}"] = best
                row.setdefault("first_fail", {})[f"{rate * 100:+.1f}"] = why
            res.append(row)
            print(f"pskew: clk {p} ns CLKREC_ADV {adv:2d}: U-03 passes with D- late by 0..n cycles, n per rate "
                  f"{row['max_skew_cycles']} (first red: {row['first_fail']})", flush=True)
    return res


def part_se0(src, out):
    cases, linedec, rm, vcd1 = _mods()
    case, res = _u("U-02"), {}
    for p in (20, 25):
        b = assemble_text(cases.source_for_clock(src, p), out, f"p{p}")
        text, meta = cases.script(case, p, 1.0, b["hex"].name, b["recs"], b["n"])
        ev0 = script_events(text)
        t_se0, t_j = se0_intervals(ev0)[-1]
        kj = [t for t, k in jk_transitions(ev0) if k == "KJ"]
        d_next = {t: min(tc for tc, _ in ev0["uio_in_1"] if tc > t) - t for t in kj}
        t_g = max(kj, key=lambda t: (d_next[t], -t))
        for kind in ("accept", "reject"):
            rows = []
            for w in SE0_WIDTHS[kind]:
                oks = []
                for ph in PHASES:
                    try:
                        ev = (set_se0_width(ev0, t_se0, w) if kind == "accept"
                              else skew_events(ev0, w, only=[t_g]))
                    except ValueError:
                        oks = None
                        break
                    ev = shift_events(ev, round(ph * p))
                    r = run_text(out / "work" / "se0", with_events(text, ev), b)
                    oks.append(nak_ok(out / "work" / "se0", p, r)[0])
                if oks is None:
                    continue
                rows.append({"w": w, "nak": oks})
            sm = sweep_summary(rows)
            res[f"{kind}_p{p}"] = {"t_se0": t_se0, "eop_se0_ns": t_j - t_se0, "glitch_at": t_g,
                                   "glitch_room_ns": d_next[t_g], "summary": sm, "rows": rows}
            (out / "se0.partial.json").write_text(json.dumps(res, indent=1, default=str))
            if kind == "accept":
                print(f"se0 accept: clk {p} ns: the token's EOP SE0 of w ns is answered (NAK) at every phase from "
                      f"{sm['all_from']} ns on, never up to {sm['none_upto']} ns; phase-dependent {sm['mixed']}; "
                      f"class changes {sm['changes']}", flush=True)
            else:
                print(f"se0 reject: clk {p} ns: an SE0 of w ns at the K->J transition at {t_g} ns inside the token "
                      f"(room {d_next[t_g]} ns) is answered at every phase up to {sm['all_upto']} ns, never from "
                      f"{sm['none_from']} ns on; phase-dependent {sm['mixed']}; class changes {sm['changes']}",
                      flush=True)
    return res


def _words(lst, needle):
    out = set()
    for line in lst.splitlines():
        if "|" in line and needle in line.split("|", 1)[1].split(";")[0]:
            f = line.split()
            out.add(int(f[1], 16))
    return out


def part_path(src, out):
    cases, linedec, rm, vcd1 = _mods()
    res = []
    for p in (20, 25):
        b = assemble_text(cases.source_for_clock(src, p), out, f"p{p}")
        wait_w = _words(b["lst"], "WAIT PKTEOP")
        ctl_w = _words(b["lst"], "PKT_TX_START")
        if len(wait_w) != 1 or not ctl_w:
            raise RuntimeError(f"listing: WAIT PKTEOP words {wait_w}, CTL PKT_TX_START words {ctl_w}")
        wait_w = wait_w.pop()
        for cid in ("U-01", "U-02", "U-03", "U-04", "U-09"):
            case = _u(cid)
            for rate in RATES:
                text, meta = cases.script(case, p, 1 + rate, b["hex"].name, b["recs"], b["n"])
                rd = out / "work" / "path"
                r = run_text(rd, text, b)
                dev = device_packets(rd, p) if r.returncode == 0 else []
                for h in meta["host"]:
                    if h["expect"] == "NONE":
                        continue
                    t_j = h["eop_end"]
                    reply = next((x for x in dev if x["t0"] > t_j), None)
                    row = {"case": cid, "period": p, "rate": rate, "host": h["name"], "expect": h["expect"],
                           "t_J_ns": t_j, "reply": reply.get("name") if reply else None,
                           "t_K_ns": reply["t0"] if reply else None}
                    if reply:
                        row["pin_cycles"] = round((reply["t0"] - t_j) / p, 2)
                        row["pin_bits"] = round((reply["t0"] - t_j) / NOMINAL_NS, 3)
                    if rate == 0.0:
                        c_j = t_j // p
                        e = c_j + 2                      # the J is V from floor(t / period) + 2 (modelrun README)
                        states = []
                        for n in range(c_j - 3, c_j + (110 if p == 20 else 90)):
                            rr = run_text(out / "work" / "trace", truncate(text, n, p), b)
                            if rr.returncode != 0:
                                raise RuntimeError(f"trace run to {n}: {rr.stderr[-300:]}")
                            st = rm.parse_state(out / "work" / "trace" / "state.txt")
                            states.append((n, {k: st.get(k) for k in ("core0.PC", "core0.DOUT",
                                                                       "core0.REQ.PKT_TX_START", "core0.PKT_EOP")}))
                        path = post_eop_path(states, wait_w, ctl_w)
                        row["e_expected"], row["d_expected"] = e, e + 1
                        row["path"] = path
                        if path:
                            row["ctl_after_d"] = path["ctl"] - path["d"]
                            row["pkt_eop_first"] = next((n for n, s in states if s.get("core0.PKT_EOP")), None)
                    res.append(row)
                    print(f"path: clk {p} ns {cid} rate {rate * 100:+.1f} %: host {h['name']} -> {row['reply']} "
                          f"(expected {h['expect']}); pin to pin {row.get('pin_cycles')} cycles = {row.get('pin_bits')} "
                          f"bits" + (f"; d {row['path']['d']} (expected {row['d_expected']}), CTL d+"
                                     f"{row['ctl_after_d']}, {row['path']['cycles']} cycles from the WAIT through the "
                                     f"CTL" if row.get("path") else ""), flush=True)
    return res


W_TRACE = {20: (0, 206, 300), 25: (0, 190, 300)}       # no SE0; in the all-phase band of run 2; past the band
TRACE_FIELDS = ("core0.ACC", "core0.NRZI_ST", "core0.STUFF_CNT", "core0.RXBIT", "core0.RX_BITS", "core0.RX_PH",
                "core0.PIDREG", "core0.SYNC_Z", "core0.SE0_CNT", "core0.EOPQ", "core0.LAST_JK", "core0.TICKP")
ADV0 = {20: 7, 25: 6}                                     # the firmware's NCO_CTL (header 0x0070 [0x0060])
STATE = {(0, 1): "J", (1, 0): "K", (0, 0): "SE0", (1, 1): "SE1"}


def _glitch_site(ev0):
    """The K->J transition with the longest J after it (as part_se0): (t, room ns)."""
    kj = [t for t, k in jk_transitions(ev0) if k == "KJ"]
    room = {t: min(tc for tc, _ in ev0["uio_in_1"] if tc > t) - t for t in kj}
    t = max(kj, key=lambda x: (room[x], -x))
    return t, room[t]


def part_trace(src, out):
    """Item 1: per-cycle state around one SE0 at the K->J transition of part se0 (U-02, phase 0), w in W_TRACE."""
    cases, linedec, rm, vcd1 = _mods()
    case, res = _u("U-02"), []
    for p in (20, 25):
        b = assemble_text(cases.source_for_clock(src, p), out, f"p{p}")
        text, meta = cases.script(case, p, 1.0, b["hex"].name, b["recs"], b["n"])
        ev0 = script_events(text)
        t_g, room = _glitch_site(ev0)
        per = next(v for nm, a, v in b["recs"] if nm == "NCO_PER_L") | (next(v for nm, a, v in b["recs"]
                                                                          if nm == "NCO_PER_H") << 16)
        c_g = t_g // p
        lo, hi = c_g - (40 if p == 20 else 32), c_g + (75 if p == 20 else 60)
        for w in W_TRACE[p]:
            tw = with_events(text, skew_events(ev0, w, only=[t_g]))
            rd = out / "work" / "trace"
            r = run_text(rd, tw, b)
            ok, replies = nak_ok(rd, p, r)
            pad = vcd1.parse_file(rd / "pad.vcd")
            v0, v1 = pad.changes("v_uio_in_0"), pad.changes("v_uio_in_1")
            states = []
            for n in range(lo, hi):
                rr = run_text(out / "work" / "trace_n", truncate(tw, n, p), b)
                if rr.returncode != 0:
                    raise RuntimeError(f"trace run to {n}: {rr.stderr[-300:]}")
                st = rm.parse_state(out / "work" / "trace_n" / "state.txt")
                states.append((n, {k: st.get(k) for k in TRACE_FIELDS}))
            nt = {x["N"]: x for x in nco_trace(states, per, ADV0[p])}
            rows = []
            for n, st in states:
                vv = (_level(v0, n * p), _level(v1, n * p))
                x = nt.get(n, {})
                rows.append({"N": n, "V": STATE[vv], "tick": x.get("tick"), "rephase": x.get("rephase"),
                             **{k.split(".", 1)[1]: v for k, v in st.items()}})
            res.append({"period": p, "w": w, "t_glitch": t_g, "c_glitch": c_g, "room": room, "nak": ok,
                        "replies": replies, "rows": rows})
            print(f"trace: clk {p} ns, SE0 of {w} ns at the K->J transition at {t_g} ns (cycle {c_g}), phase 0: "
                  f"device {'answers NAK' if ok else 'does not answer: ' + replies}", flush=True)
            for row in rows:
                print(f"  {row['N']:6d} V={row['V']:3} ACC={row['ACC']:5d}{' TICK' if row['tick'] else '     '}"
                      f"{' REPH' if row['rephase'] else '     '} LAST_JK={row['LAST_JK']} NRZI={row['NRZI_ST']} "
                      f"RXBIT={row['RXBIT']} RX_BITS=0x{row['RX_BITS']:02X} PIDREG=0x{row['PIDREG']:02X} "
                      f"STUFF={row['STUFF_CNT']} RX_PH={row['RX_PH']} SE0_CNT={row['SE0_CNT']}", flush=True)
    return res


def part_band(src, out):
    """Item 2: the failing band of an SE0 at one K->J transition (U-02), CLKREC_ADV 0..15, both clocks, 4 phases."""
    cases, linedec, rm, vcd1 = _mods()
    case, res = _u("U-02"), []
    for p in (20, 25):
        for adv in range(16):
            b = assemble_text(with_clkrec_adv(cases.source_for_clock(src, p), adv), out, f"p{p}_adv{adv}")
            text, meta = cases.script(case, p, 1.0, b["hex"].name, b["recs"], b["n"])
            ev0 = script_events(text)
            t_g, room = _glitch_site(ev0)
            rows = []
            for w in BAND_WIDTHS:
                if w >= room:
                    break
                oks = []
                for ph in PHASES:
                    ev = shift_events(skew_events(ev0, w, only=[t_g]), round(ph * p))
                    r = run_text(out / "work" / "band", with_events(text, ev), b)
                    oks.append(nak_ok(out / "work" / "band", p, r)[0])
                rows.append({"w": w, "nak": oks})
            fb = fail_band(rows)
            res.append({"period": p, "adv": adv, "band": fb, "summary": sweep_summary(rows), "rows": rows})
            print(f"band: clk {p} ns CLKREC_ADV {adv:2d}: packet lost at some phase for SE0 widths "
                  f"{fb['first_fail']} .. {fb['last_fail']} ns ({fb['n_fail']} widths), at every phase {fb['all_fail']};"
                  f" trailing all-phase loss (an EOP, or at small CLKREC_ADV a dropped bit) from {fb['eop_from']} ns; no loss at"
                  f" any phase up to {sweep_summary(rows)['all_upto']} ns", flush=True)
    return res


def part_dskew(src, out):
    """Item 3: skew on one direction of transition only, at the firmware's CLKREC_ADV: U-03, both clocks, rates
    -1.5 / 0 / +1.5 %, 4 phases; variants (direction, late pin)."""
    cases, linedec, rm, vcd1 = _mods()
    case, res = _u("U-03"), []
    variants = (("KJ", "uio_in_1", "SE0"), ("KJ", "uio_in_0", "SE1"), ("JK", "uio_in_1", "SE1"),
                ("JK", "uio_in_0", "SE0"))
    for p in (20, 25):
        b = assemble_text(cases.source_for_clock(src, p), out, f"p{p}")
        for direction, pin, transient in variants:
            rows = []
            for s in DSKEW_NS:
                oks = []
                for rate in RATES:
                    for ph in PHASES:
                        def tf(text, s=s, ph=ph):
                            ev0 = script_events(text)
                            only = [t for t, k in jk_transitions(ev0) if k == direction]
                            return with_events(text, shift_events(skew_events(ev0, s, late=pin, only=only),
                                                                  round(ph * p)))
                        (tag, ok, f, why), = run_case_all(case, p, 1 + rate, b, out / "work" / "dskew", transform=tf,
                                                          light=True)
                        oks.append(ok)
                rows.append({"w": s, "nak": oks})
            sm, fb = sweep_summary(rows), fail_band(rows)
            res.append({"period": p, "direction": direction, "late": pin, "transient": transient, "summary": sm,
                        "band": fb, "rows": rows})
            print(f"dskew: clk {p} ns, only {direction} transitions, {'D-' if pin == 'uio_in_1' else 'D+'} late "
                  f"({transient} transient): U-03 passes at every rate and phase for skew 0 .. {sm['all_upto']} ns; "
                  f"first loss at {fb['first_fail']} ns; lost at every rate and phase {fb['all_fail'][:6]}"
                  f"{'...' if len(fb['all_fail']) > 6 else ''}; trailing all-loss region from {fb['eop_from']} ns", flush=True)
    return res


DVARIANTS = (("KJ", "uio_in_1", "SE0"), ("KJ", "uio_in_0", "SE1"), ("JK", "uio_in_1", "SE1"), ("JK", "uio_in_0", "SE0"))


def _dskew_text(text, s, direction, pin, ph, p):
    ev0 = script_events(text)
    only = [t for t, k in jk_transitions(ev0) if k == direction]
    return with_events(text, shift_events(skew_events(ev0, s, late=pin, only=only), round(ph * p)))


def part_dskewadv(src, out):
    """Follow-up 2, item 1: the one-direction skew limit of U-03 (all three rates, four phases, no loss) for every
    CLKREC_ADV 0..15, both clocks, the four variants (limit_search, 8 ns then 2 ns), and the verdict at 200 ns."""
    cases, linedec, rm, vcd1 = _mods()
    case, res = _u("U-03"), []
    for p in (20, 25):
        for adv in range(16):
            b = assemble_text(with_clkrec_adv(cases.source_for_clock(src, p), adv), out, f"p{p}_adv{adv}")
            for direction, pin, transient in DVARIANTS:
                memo = {}

                def f(s):
                    if s not in memo:
                        ok = True
                        for rate in (-0.015, 0.0, 0.015):          # -1.5 % first: the limiting rate at ADV 7 / 6
                            for ph in PHASES:
                                (tag, good, fl, why), = run_case_all(
                                    case, p, 1 + rate, b, out / "work" / "dskewadv",
                                    transform=lambda t, s=s, ph=ph: _dskew_text(t, s, direction, pin, ph, p), light=True)
                                if not good:
                                    ok = False
                                    memo.setdefault("why", {})[s] = f"{rate * 100:+.1f} % phase {ph}: {why}"
                                    break
                            if not ok:
                                break
                        memo[s] = ok
                    return memo[s]
                lim, first, pts = limit_search(f, 460, 8, 2)
                at200 = f(200)
                row = {"period": p, "adv": adv, "direction": direction, "late": pin, "transient": transient,
                       "limit_ns": lim, "first_fail_ns": first, "no_loss_at_200": at200,
                       "first_fail_why": (memo.get("why") or {}).get(first), "points": pts}
                res.append(row)
                print(f"dskewadv: clk {p} ns CLKREC_ADV {adv:2d} only {direction} {'D-' if pin == 'uio_in_1' else 'D+'} "
                      f"late ({transient}): no loss for skew 0 .. {lim} ns (8/2 ns search), first loss {first} ns; "
                      f"200 ns {'never loses' if at200 else 'loses'}", flush=True)
            (out / "dskewadv.partial.json").write_text(json.dumps(res, indent=1, default=str))
    return res


DTRACE = {"period": 20, "rate": -0.015, "phase": 0.5, "direction": "KJ", "late": "uio_in_1", "fail": 106, "pass": 104}
DTRACE_FIELDS = ("core0.ACC", "core0.RXBIT", "core0.RX_BITS", "core0.STUFF_CNT", "core0.PIDREG", "core0.RX_PH",
                 "core0.SYNC_Z", "core0.SE0_CNT", "core0.LAST_JK", "core0.NRZI_ST")


def part_dtrace(src, out):
    """Follow-up 2, item 2: per-cycle state of the smallest failing one-direction skew at the firmware's CLKREC_ADV
    (U-03, 50 MHz, -1.5 %, only K->J late with D- late, phase 1/2: 106 ns, from dskew) against 104 ns; the first
    tick at which the decoded samples differ, and the rows around it."""
    cases, linedec, rm, vcd1 = _mods()
    case, c = _u("U-03"), DTRACE
    p = c["period"]
    b = assemble_text(cases.source_for_clock(src, p), out, f"p{p}")
    per = next(v for nm, a, v in b["recs"] if nm == "NCO_PER_L") | (next(v for nm, a, v in b["recs"]
                                                                      if nm == "NCO_PER_H") << 16)
    text, meta = cases.script(case, p, 1 + c["rate"], b["hex"].name, b["recs"], b["n"])
    lo = meta["host"][0]["t0"] // p - 5
    hi = meta["host"][-1]["end"] // p + 5
    res = {"config": c, "window": [lo, hi], "runs": {}}
    for tag in ("pass", "fail"):
        tw = _dskew_text(text, c[tag], c["direction"], c["late"], c["phase"], p)
        rd = out / "work" / f"dtrace_{tag}"
        r = run_text(rd, tw, b)
        ok, fails, why = device_verdict(rd, case, meta, p, r)
        pad = vcd1.parse_file(rd / "pad.vcd")
        v0, v1 = pad.changes("v_uio_in_0"), pad.changes("v_uio_in_1")
        vline = {n: STATE[(_level(v0, n * p), _level(v1, n * p))] for n in range(lo, hi + 1)}
        states = []
        for n in range(lo, hi + 1):
            rr = run_text(out / "work" / "dtrace_n", truncate(tw, n, p), b)
            if rr.returncode != 0:
                raise RuntimeError(f"trace run to {n}: {rr.stderr[-300:]}")
            st = rm.parse_state(out / "work" / "dtrace_n" / "state.txt")
            states.append((n, {k: st.get(k) for k in DTRACE_FIELDS}))
        ticks = tick_rows(states, per, ADV0[p], vline)
        nt = {x["N"]: x for x in nco_trace(states, per, ADV0[p])}
        rows = [{"N": n, "V": vline[n], "tick": nt.get(n, {}).get("tick"), "rephase": nt.get(n, {}).get("rephase"),
                 **{k.split(".", 1)[1]: v for k, v in st.items()}} for n, st in states]
        res["runs"][tag] = {"skew_ns": c[tag], "ok": ok, "fails": fails, "why": why, "ticks": ticks, "rows": rows}
        print(f"dtrace: {tag}: skew {c[tag]} ns -> device verdict {'PASS' if ok else 'FAIL ' + str(why)[:200]}", flush=True)
    sa = [t for t in res["runs"]["pass"]["ticks"] if t["V"] in ("J", "K")]
    sb = [t for t in res["runs"]["fail"]["ticks"] if t["V"] in ("J", "K")]
    i = first_divergence(sa, sb, ("V", "RXBIT", "RX_BITS", "STUFF_CNT"))
    res["divergence_index"] = i
    if i is not None:
        na = sa[i]["N"] if i < len(sa) else None
        nb = sb[i]["N"] if i < len(sb) else None
        res["divergence"] = {"pass_tick": sa[max(0, i - 2):i + 2], "fail_tick": sb[max(0, i - 2):i + 2]}
        print(f"dtrace: the sampled bits first differ at sample {i}: pass run cycle {na}, fail run cycle {nb}", flush=True)
        for tag, n0 in (("pass", na), ("fail", nb)):
            if n0 is None:
                continue
            print(f"  -- {tag} run, cycles {n0 - 60} .. {n0 + 40}:")
            for row in res["runs"][tag]["rows"]:
                if n0 - 60 <= row["N"] <= n0 + 40:
                    print(f"  {row['N']:6d} V={row['V']:3} ACC={row['ACC']:5d}{' TICK' if row['tick'] else '     '}"
                          f"{' REPH' if row['rephase'] else '     '} LAST_JK={row['LAST_JK']} NRZI={row['NRZI_ST']} "
                          f"RXBIT={row['RXBIT']} RX_BITS=0x{row['RX_BITS']:02X} STUFF={row['STUFF_CNT']} "
                          f"RX_PH={row['RX_PH']} SE0_CNT={row['SE0_CNT']}", flush=True)
        for tag, n0 in (("pass", na), ("fail", nb)):          # keep the rows around the divergence only
            res["runs"][tag]["rows"] = [r for r in res["runs"][tag]["rows"]
                                        if n0 is not None and n0 - 150 <= r["N"] <= n0 + 100]
    else:
        for tag in ("pass", "fail"):
            res["runs"][tag]["rows"] = []
    return res


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--fw", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--parts", default="skew,adv,rate,pskew,se0,path")
    a = ap.parse_args(argv)
    out = pathlib.Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    src = pathlib.Path(a.fw).read_text()
    fns = {"skew": part_skew, "adv": part_adv, "rate": part_rate, "pskew": part_pskew, "se0": part_se0,
           "path": part_path, "trace": part_trace, "band": part_band, "dskew": part_dskew,
           "dskewadv": part_dskewadv, "dtrace": part_dtrace}
    for part in a.parts.split(","):
        t = time.time()
        print(f"== {part} (utc {time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime())})", flush=True)
        res = fns[part](src, out)
        (out / f"{part}.json").write_text(json.dumps(res, indent=1, default=str))
        print(f"== {part} done, wall {time.time() - t:.1f} s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""W7-A1d item 2 (role 乙; docs/plans/w7-a1d/README.md §2): the burst check of a burst-only G-C UART row, a judge
written from the spec (isa.md at w7 4ae87513; the file last changed in da886fa2), not from an implementation.

A burst-only row (isa 10.7.3, isa:9562-9568: U > 0.9; lists/burst.txt from burstset.py) makes no sustained claim:
its W3 sustained judgements (n1: one continuous-phase segment over the whole stream; n3: every character delivered)
are recorded, not gated. It passes iff (row_verdict)
  - its W3 verdict rule holds on every other column (run hygiene rc, ill, rej; the bit-level and stimulus judges
    v1, c6, n9d, s0, sp, sm, 7c, n2, c7, n9a; n8, ov, pre where they apply), and
  - this burst check is green.

Receive (rx_check). Spec: the RX word layout of §7.9 (isa:6862-6871: one character per word, [0] PE, [n:1] data,
[n+1] received parity bit, [14] FE = first stop bit sampled 0, [15] BRK = FE and every data and parity bit 0);
a push into a full RX FIFO is dropped and sets OVERRUN, the FIFO is never overwritten (isa:771-776; FIFO_DEPTH 8,
isa:551; full = count = FIFO_DEPTH, isa:1050); the host pops: XFER word j is popped 4 cycles after its first bit
is launched, the word starting at byte 2 + 2j of the frame (A.6.8, isa:10403-10407). Checked:
  R1 every popped word is the §7.9 word of one sent character (data, received parity bit, PE, FE, BRK as sent), and
     the popped words are those characters in sending order (an order-preserving matching of the popped words onto
     the sent characters); no word that was not sent;
  R2 a sent character may be missing only if the RX FIFO can have been full when it was pushed: with k characters
     accepted before it and p words certainly popped before its push, k - p >= FIFO_DEPTH (so the first FIFO_DEPTH
     characters of the run always arrive, the FIFO being empty at START);
  R3 characters are missing iff OVERRUN = 1 is read: FLAGS[3] (isa:10670) of the FLAGS word the host read through
     host_if after the run (result.json finish.flags); the host's finish.overrun must equal it, else red;
  R4 the host's own log is consistent: the words moved per pop frame add up to the words popped, the RX FIFO was
     drained at the end, and a word is popped no earlier than its character's stop-bit sample.
  Timing bounds (conservative both ways; units: ns after edge 0, the judge view's origin): a character's push is no
  earlier than its start edge + (L - 1) bit times (its first stop bit, L = 1 + n + p + 1, sampled at L - 1/2 bit
  times, isa 7.9 "Not a long timeout"); pop word j of a frame whose CS_n falls at cycle c is done by
  c + T_CSS + 8 D (2 + 2 j + 1) + 4 + SLACK cycles (A.6.8; SLACK = 32 cycles for pad delays and synchronizers)
  and before the next logged frame (t_CSW >= 8 T, A.6.8).

Transmit (tx_check). Spec: the transmit packing of §7.9 (isa:6900-6925: two characters per word for n <= 8, low byte
first, first in [n-1:0], second in [n+7:8]; one character in [n-1:0] while Y[2] = 1, required for n = 9; every word is
read with the Y[2] in effect when it was pushed, the host changing Y[2] only while the TX FIFO is empty); the frame:
start bit 0, n data bits LSB first, the parity bit (even/odd over the data), the stop bits 1. Checked:
  T1 the frames on uart_tx, sampled at their bit centres, are exactly the pushed characters in push order, each
     bit-exact (start, data, parity, every stop bit); no frame that was not pushed, no pushed character missing;
  T2 the line idles between two characters only while the TX FIFO is empty: an idle (next start later than the
     previous start + b bit times + one clock + 2 ns) is red if the next character is the second of its word (the
     word was already pulled), or if its word had been pushed no later than the start edge of the character before
     the idle (the FIFO then held it for that whole character). A word pushed during that character makes the idle
     undecidable from the outside (when the firmware looked is not observable) and it is not counted.
  The odd-count tail of §7.9 ("the line may idle between the last pair and the last character") is a word pushed
  after the TX FIFO emptied, so T2 allows its idle.

usage: gcburst.py --dir RUNDIR --key KEY        prints 'GCBURST run=KEY check=PASS|FAIL ...'; exit 0 iff PASS
"""
import argparse
import gzip
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import burstset  # noqa: E402

FIFO_DEPTH = burstset.FIFO_DEPTH
D_SPI, T_CSS, POP_AFTER_LAUNCH, SLACK = 8, 8, 4, 32
SUSTAINED_COLS = ("n1", "n3")


class BurstInputError(Exception):
    """an input the burst check needs is missing or malformed (a FAIL, never a skip or a pass)"""


# ------------------------------------------------------------------ receive
def rx_word(data, pbit, stop_bit, n, parity):
    """the §7.9 RX word of a character as sent"""
    if parity == "none":
        pb, pe = 0, 0
    else:
        if pbit not in (0, 1):
            raise BurstInputError(f"parity {parity} with parity bit {pbit!r}")
        ones = bin(data).count("1") + pbit
        pb = pbit
        pe = int(ones % 2 != (0 if parity == "even" else 1))
    fe = int(stop_bit == 0)
    brk = int(fe and data == 0 and pb == 0)
    return pe | (data << 1) | (pb << (n + 1)) | (fe << 14) | (brk << 15)


def pop_times(poplog, clk_ns):
    """[(done_ns of each popped word)] in pop order, from the host's pop log [(cycle of CS_n fall, rx_avail, eff)]"""
    out = []
    for i, (c, _avail, eff) in enumerate(poplog):
        nxt = poplog[i + 1][0] if i + 1 < len(poplog) else None
        for j in range(eff):
            t = c + T_CSS + 8 * D_SPI * (2 + 2 * j + 1) + POP_AFTER_LAUNCH + SLACK
            if nxt is not None:
                t = min(t, nxt)
            out.append(t * clk_ns)
    return out


def rx_check(run, with_info=False):
    """run: n, parity, stop, clk, frames [{start_ns, data, parity_bit, stop_bit, bit_ns}], pops, poplog, overrun,
    drained -> findings (empty = green)"""
    f = []
    n, parity, clk = run["n"], run["parity"], run["clk"]
    frames, pops = run["frames"], list(run["pops"])
    if not frames:
        f.append("RX no sent characters")
    try:
        exp = [rx_word(int(str(x["data"]), 0) if isinstance(x["data"], str) else x["data"], x["parity_bit"],
                       x["stop_bit"], n, parity) for x in frames]
    except (BurstInputError, ValueError, KeyError) as e:
        return f + [f"RX input: {e}"]
    L = 1 + n + (0 if parity == "none" else 1) + 1
    push_lb = [x["start_ns"] + (L - 1) * x["bit_ns"] for x in frames]
    moved = sum(e for _, _, e in run["poplog"])
    if moved != len(pops):
        f.append(f"RX host log: pop frames moved {moved} words, {len(pops)} words popped")
    if not run.get("drained"):
        f.append("RX FIFO not drained at the end")
    pt = pop_times(run["poplog"], clk)
    if len(pt) != len(pops):
        pt = (pt + [float("inf")] * len(pops))[:len(pops)]
    m, k = len(frames), len(pops)

    def popped_before(t):
        return sum(1 for x in pt if x <= t)

    # DP over (i sent characters considered, j popped words matched): reachable states
    reach = [[False] * (k + 1) for _ in range(m + 1)]
    back = {}
    reach[0][0] = True
    for i in range(m):
        pb = popped_before(push_lb[i])
        for j in range(k + 1):
            if not reach[i][j]:
                continue
            if j < k and pops[j] == exp[i] and push_lb[i] <= pt[j] and not reach[i + 1][j + 1]:
                reach[i + 1][j + 1] = True
                back[(i + 1, j + 1)] = (i, j, "take")
            if j - min(j, pb) >= FIFO_DEPTH and not reach[i + 1][j]:
                reach[i + 1][j] = True
                back[(i + 1, j)] = (i, j, "drop")
    missing = m - k
    if not reach[m][k]:
        f.append(rx_diagnose(frames, exp, pops, push_lb, pt))
        dropped = None
    else:
        dropped = []
        i, j = m, k
        while (i, j) != (0, 0):
            pi, pj, how = back[(i, j)]
            if how == "drop":
                dropped.append(pi)
            i, j = pi, pj
        dropped.reverse()
    ov = run.get("overrun")
    if "overrun_field" in run and run["overrun_field"] != ov:
        f.append(f"RX FLAGS[3] (OVERRUN as read) = {ov!r} but the host's finish.overrun = {run['overrun_field']!r} "
                 f"(FLAGS {run.get('flags')!r})")
    if ov not in (0, 1):
        f.append(f"RX OVERRUN not read ({ov!r}; FLAGS {run.get('flags')!r})")
    elif missing > 0 and ov == 0:
        f.append(f"RX {missing} character(s) missing with OVERRUN = 0")
    elif missing <= 0 and ov == 1:
        f.append(f"RX OVERRUN = 1 with no character missing ({k} words for {m} characters)")
    if missing < 0:
        f.append(f"RX {k} words popped for {m} characters sent")
    if with_info:
        return f, {"sent": m, "popped": k, "dropped": dropped, "overrun": ov}
    return f


def rx_diagnose(frames, exp, pops, push_lb, pt):
    """the first place where the greedy reading (each word on the earliest possible character) breaks"""
    i = 0
    for j, w in enumerate(pops):
        start = i
        while i < len(exp) and not (exp[i] == w and push_lb[i] <= pt[j]):
            i += 1
        if i == len(exp):
            if w in exp:
                return (f"RX word {j} 0x{w:04X} out of order: no sent character at or after character {start} "
                        f"has it (expected 0x{exp[start]:04X} next)" if start < len(exp) else
                        f"RX word {j} 0x{w:04X}: more words than characters")
            return f"RX word {j} 0x{w:04X} is not the §7.9 word of any sent character"
        i += 1
    return ("RX characters missing while the RX FIFO had room (fewer than FIFO_DEPTH words waiting): "
            f"{len(exp) - len(pops)} missing of {len(exp)}; a dropped push needs a full FIFO (isa:771-776)")


# ------------------------------------------------------------------ transmit
def normalize(ch):
    out = []
    for t, v in sorted(ch, key=lambda x: x[0]):
        if out and out[-1][0] == t:
            out[-1] = (t, v)
            if len(out) > 1 and out[-2][1] == v:
                out.pop()
        elif not out or out[-1][1] != v:
            out.append((t, v))
    return out


def level_at(ch, t):
    v = None
    for tt, vv in ch:
        if tt > t:
            break
        v = vv
    return v


def read_vcd_line(path, name="uart_tx"):
    """[(t_ns, 0|1)] of the scalar `name` in a judge-view VCD (timescale 1 ns), and the last timestamp"""
    op = gzip.open if path.endswith(".gz") else open
    with op(path, "rt") as fh:
        text = fh.read()
    ident = None
    ts = None
    for line in text.splitlines():
        t = line.split()
        if t[:1] == ["$timescale"] and "1ns" not in "".join(t) and "1 ns" not in line:
            ts = line
        if len(t) >= 5 and t[0] == "$var" and t[4] == name:
            ident = t[3]
    if ts is not None:
        raise BurstInputError(f"{path}: timescale {ts!r}, 1 ns expected")
    if ident is None:
        raise BurstInputError(f"{path}: no variable {name}")
    ch = []
    now = 0
    for line in text.split("$enddefinitions", 1)[1].splitlines():
        line = line.strip()
        if not line:
            continue
        if line[0] == "#":
            now = int(line[1:])
        elif line[0] in "01xzXZ" and line[1:] == ident:
            ch.append((now, 1 if line[0] == "1" else 0 if line[0] == "0" else None))
    return normalize(ch), now


def tx_decode(ch, n, parity, stop, T, end_ns):
    """frames on the line: [{start, bits}] sampled at bit centres; the search starts where the line first idles
    high for at least one bit time"""
    t_idle = None
    for idx, (t, v) in enumerate(ch):
        if v == 1:
            nxt = ch[idx + 1][0] if idx + 1 < len(ch) else end_ns
            if nxt - t >= T:
                t_idle = t
                break
    if t_idle is None:
        return [], "the line never idles high for one bit time"
    b = 1 + n + (0 if parity == "none" else 1) + stop
    frames = []
    after = t_idle
    falls = [t for (t, v), (_, pv) in zip(ch[1:], ch[:-1]) if v == 0 and pv == 1]
    fi = 0
    for _ in range(len(falls) + 1):
        while fi < len(falls) and falls[fi] <= after:
            fi += 1
        if fi >= len(falls):
            break
        s = falls[fi]
        if s + b * T > end_ns + T:
            frames.append({"start": s, "bits": None})
            break
        frames.append({"start": s, "bits": [level_at(ch, s + (i + 0.5) * T) for i in range(b)]})
        after = s + (b - 0.5) * T
    return frames, None


def tx_expected_chars(pushes, ops, n):
    """[(char, word index, first in its word, push cycle)], findings - Y[2] from the host's write-register log"""
    ys = sorted((c, int(a[2], 16)) for c, kind, a in ops if kind == "wreg" and a[0] == "0" and a[1] == "1")
    out, f = [], []
    mask = (1 << n) - 1
    for wi, (c, w) in enumerate(pushes):
        y = None
        for yc, yv in ys:
            if yc <= c:
                y = yv
        if y is None:
            f.append(f"TX word {wi} pushed at cycle {c} before any write of Y (packing unknown)")
            continue
        one = bool(y & 4)
        if n == 9 and not one:
            f.append(f"TX word {wi}: n = 9 with Y[2] = 0 (one character per word is required for n = 9, §7.9)")
            continue
        out.append((w & mask, wi, True, c))
        if not one:
            out.append(((w >> 8) & mask, wi, False, c))
    return out, f


def tx_check(run, with_info=False):
    """run: n, parity, stop, baud, clk, pushes [(cycle, word)], ops, line [(t_ns, v)], end_ns -> findings"""
    f = []
    n, parity, stop, clk = run["n"], run["parity"], run["stop"], run["clk"]
    T = 1e9 / run["baud"]
    b = 1 + n + (0 if parity == "none" else 1) + stop
    exp, ef = tx_expected_chars(run["pushes"], run["ops"], n)
    f += ef
    frames, err = tx_decode(run["line"], n, parity, stop, T, run["end_ns"])
    if err:
        f.append(f"TX line: {err}")
    got = []
    for i, fr in enumerate(frames):
        if fr["bits"] is None:
            f.append(f"TX frame {i} at {fr['start']} ns runs past the end of the dump")
            continue
        bits = fr["bits"]
        data = sum((bits[1 + k] or 0) << k for k in range(n))
        bad = []
        if bits[0] != 0:
            bad.append("start bit not 0")
        if any(x is None for x in bits):
            bad.append("X on the line")
        if parity != "none":
            p = bin(data).count("1") & 1
            want = p if parity == "even" else p ^ 1
            if bits[1 + n] != want:
                bad.append(f"parity bit {bits[1 + n]} (want {want})")
        if any(x != 1 for x in bits[b - stop:]):
            bad.append("stop bit(s) " + "".join(str(x) for x in bits[b - stop:]))
        if bad:
            f.append(f"TX frame {i} at {fr['start']} ns (data 0x{data:X}): " + ", ".join(bad))
        got.append(data)
    want_chars = [c for c, _, _, _ in exp]
    if got != want_chars:
        for i in range(max(len(got), len(want_chars))):
            g = got[i] if i < len(got) else None
            w = want_chars[i] if i < len(want_chars) else None
            if g != w:
                f.append(f"TX character {i}: line {('0x%X' % g) if g is not None else 'none'}, pushed "
                         f"{('0x%X' % w) if w is not None else 'none'} ({len(got)} frames, {len(want_chars)} "
                         f"characters pushed)")
                break
    starts = [fr["start"] for fr in frames]
    gaps = []
    tol = clk + 2
    for i in range(1, min(len(starts), len(exp))):
        d = starts[i] - starts[i - 1]
        if d < b * T - tol:
            f.append(f"TX frame {i} at {starts[i]} ns starts {d:.0f} ns after frame {i - 1} (< b T = {b * T:.0f} ns)")
            continue
        if d <= b * T + tol:
            continue
        _, wi, first, push_c = exp[i]
        idle = d - b * T
        g = {"after_char": i - 1, "idle_ns": round(idle, 1), "word": wi, "push_ns": push_c * clk,
             "prev_start_ns": starts[i - 1]}
        gaps.append(g)
        if not first:
            f.append(f"TX idle {idle:.0f} ns between characters {i - 1} and {i}, the two characters of word {wi}")
        elif push_c * clk <= starts[i - 1]:
            f.append(f"TX idle {idle:.0f} ns before character {i} (word {wi}) while the TX FIFO held that word: "
                     f"pushed at {push_c * clk} ns, character {i - 1} started at {starts[i - 1]} ns")
    if with_info:
        return f, {"frames": len(frames), "pushed_chars": len(exp), "gaps": gaps, "starts": starts}
    return f


# ------------------------------------------------------------------ run files
def load_run(rundir, key):
    p = burstset.parse_key(key)
    try:
        with open(os.path.join(rundir, "plan.json")) as fh:
            plan = json.load(fh)
        with open(os.path.join(rundir, "result.json")) as fh:
            res = json.load(fh)
    except (OSError, ValueError) as e:
        raise BurstInputError(f"plan.json / result.json: {e}")
    if plan.get("run") != key or res.get("run") != key:
        raise BurstInputError(f"run names {plan.get('run')!r} / {res.get('run')!r}, expected {key}")
    if plan.get("clk") != p["clk"] or plan.get("direction") not in (None, p["direction"]):
        raise BurstInputError(f"plan clk {plan.get('clk')} / direction {plan.get('direction')} differ from the key")
    run = dict(p)
    run["key"] = key
    fin = (res.get("info") or {}).get("finish") or {}
    if p["direction"] == "rx":
        dns = (res.get("info") or {}).get("shift_ns")
        stim = plan.get("stim") or {}
        if dns is None or not stim.get("frames"):
            raise BurstInputError("receive run without shift_ns or stimulus frames")
        segs = stim.get("segments") or []
        frames = []
        for x in stim["frames"]:
            s = [g for g in segs if g["start_ns"] <= x["start_ns"] <= g["end_ns"]]
            if len(s) != 1:
                raise BurstInputError(f"frame at {x['start_ns']} ns in {len(s)} stimulus segments")
            frames.append({"start_ns": x["start_ns"] + dns, "data": x["data"], "parity_bit": x["parity_bit"],
                           "stop_bit": x["stop_bit"], "bit_ns": s[0]["bit_ns"], "kind": x.get("kind")})
        # OVERRUN is FLAGS[3] as the chip reported it (READ of FLAGS through host_if, isa:10670); the host's own
        # finish.overrun must agree with it (W7-A1d rework F1, ruling W7-45)
        flags = fin.get("flags")
        ov = (flags >> 3) & 1 if isinstance(flags, int) and not isinstance(flags, bool) and flags >= 0 else None
        run.update(frames=frames, pops=res.get("pops") or [], poplog=res.get("poplog") or [],
                   overrun=ov, overrun_field=fin.get("overrun"), flags=flags, drained=fin.get("drained"))
    else:
        for name in ("judge.vcd", "judge.vcd.gz"):
            vp = os.path.join(rundir, name)
            if os.path.isfile(vp):
                break
        else:
            raise BurstInputError("transmit run without judge.vcd(.gz)")
        line, end = read_vcd_line(vp)
        run.update(pushes=[list(x) for x in res.get("pushes") or []], ops=res.get("ops") or [], line=line,
                   end_ns=end)
    return run


def burst_check(rundir, key, plant=False):
    """-> ("PASS"|"FAIL", findings, info). plant=True (the gate's planted-red calibration, gcsum --plant-burst-red):
    the run as read plus one stated bad input - receive: an extra popped word 0xFFFF that no character gives (§7.9
    keeps bits [13:n+2] 0); transmit: one more pushed word whose character never appears on the line"""
    try:
        run = load_run(rundir, key)
        if plant and run["direction"] == "rx":
            run["pops"] = list(run["pops"]) + [0xFFFF]
            run["poplog"] = [list(x) for x in run["poplog"]] + [[run["poplog"][-1][0] + 2000, 1, 1]]
        elif plant:
            run["pushes"] = run["pushes"] + [[run["pushes"][-1][0] + 1, 0x0155]]
        if run["direction"] == "rx":
            f, info = rx_check(run, with_info=True)
        else:
            f, info = tx_check(run, with_info=True)
            info = {k: v for k, v in info.items() if k != "starts"}
    except (BurstInputError, ValueError, KeyError, TypeError, IndexError) as e:
        return "FAIL", [f"burst check input: {type(e).__name__}: {e}"], {}
    return ("FAIL" if f else "PASS"), f, info


def row_verdict(rundir, key, reason, plant=False):
    """the gate's verdict of a burst-only row -> dict (verdict PASS|FAIL, why, the recorded sustained columns)"""
    out = {"key": key, "class": "burst-only", "reason": reason, "why": [], "sustained_recorded": "",
           "burst_check": "FAIL", "burst_findings": [], "w3_verdict": "", "verdict": "FAIL"}
    try:
        with open(os.path.join(rundir, "verdict.json")) as fh:
            v = json.load(fh)
    except (OSError, ValueError) as e:
        out["why"].append(f"verdict.json: {e}")
        return out
    out["w3_verdict"] = v.get("verdict", "")
    judges = v.get("judges") or {}
    expect = set(v.get("expect_fail") or [])
    if v.get("want", "pass") != "pass":
        out["why"].append(f"a burst-only row with want={v.get('want')}")
    if expect & set(SUSTAINED_COLS):
        out["why"].append(f"expected red set {sorted(expect)} names a sustained column")
    out["sustained_recorded"] = ",".join(f"{c}={judges.get(c, ['missing'])[0]}" for c in SUSTAINED_COLS)
    if not judges or "rc" not in judges:
        out["why"].append("no judge columns")
    fails = {j for j, x in judges.items() if x and x[0] == "FAIL"}
    gating_fails = fails - set(SUSTAINED_COLS)
    if gating_fails != expect:
        out["why"].append(f"W3 columns red: {sorted(gating_fails)} (expected {sorted(expect)})")
    for col in ("rc", "ill", "rej"):
        if (judges.get(col) or ["missing"])[0] != "PASS":
            out["why"].append(f"run hygiene {col} = {(judges.get(col) or ['missing'])[0]}")
    st, fnd, info = burst_check(rundir, key, plant)
    out.update(burst_check=st, burst_findings=fnd, burst_info=info)
    if st != "PASS":
        out["why"].append(f"burst check: {fnd[0] if fnd else 'FAIL'}")
    out["verdict"] = "PASS" if not out["why"] else "FAIL"
    return out


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--key", required=True)
    a = ap.parse_args(argv)
    st, f, info = burst_check(a.dir, a.key)
    print(f"GCBURST run={a.key} check={st} findings={len(f)} info={json.dumps(info, default=str)[:300]}"
          + (f" first={f[0][:300]}" if f else ""))
    return 0 if st == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

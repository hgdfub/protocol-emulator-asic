#!/usr/bin/env python3
"""W11-JUDGE-D2 SD host judge (docs/plans/w11/judge-d2/PROFILE.md §2.9). One bench run -> verdict.json and one
'GC run=...' line. Standard library plus test/judges/vcd1.py, test/host/adapter.py and the third-party decoder
sigrok-cli 0.7.2 / libsigrokdecode 0.5.3 `sdcard_sd`. Written from the PROFILE, blind to any firmware.

Columns (PASS or FAIL with findings; verdict PASS iff none FAIL):
  rc     harness: run complete, the card model without an error, its own record of its drive = the dump
  sig    third party: sigrok sdcard_sd 0.5.3 tokens (direction, index, argument, CRC field, raw bits) = the row's
  frame  spec-derived: every host token (start, transmission, end bit, CRC7 computed from its 40 bits), the
         command sequence, and every token on the line = the row's (H3, H4, H10, H11, N1-N3)
  tim    spec-derived: H1, H2, H5, H8, H10, H12
  drv    spec-derived: H6, N4, CLK driven
  rx     the popped RX words = §2.6
  hyg    FLAGS ILL / OVERRUN, CHIP_STAT OP_REJ, HIF_ERR, pad monitor, no timed action (§1.2)
usage: sd_judge.py --dir RUNDIR --row 'ROW LINE' [--want W] [--no-sigrok] [--hostcal]"""
import argparse
import bisect
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, HERE)
for _d in ("test/judges", "test/host", "test/proto_model"):
    sys.path.insert(1, os.path.join(REPO, _d))
import d2perm as dp  # noqa: E402
import d2util as cu  # noqa: E402
import sd_spec as sp  # noqa: E402
import vcd1  # noqa: E402

PROTO = "sdhost"
COLS = ("rc", "sig", "frame", "tim", "drv", "rx", "hyg")
CLK_J, CMD_J = 0, 1
LINE = re.compile(r"(\d+)-(\d+) sdcard_sd-1: (.*)")
PD = "sdcard_sd:cmd=cmd:clk=clk"
ANN = "sdcard_sd=bits:field-start:field-transmission:field-cmd:field-arg:field-crc:field-end"


def view(pw):
    def line(j):
        oe, out, ext = (cu.norm(pw.changes(f"uio_{k}_{j}")) for k in ("oe", "out", "in"))
        return cu.combine([oe, out, ext], lambda a, b, c: b if a else c), oe, out, ext
    clk, clk_oe, _, _ = line(CLK_J)
    cmd, oe, out, ext = line(CMD_J)
    return {"clk": clk, "cmd": cmd, "oe": oe, "out": out, "ext": ext, "clk_oe": clk_oe, "end": pw.end_time}


def sample_before(ch, times):
    """the values of the change list just before each of the (sorted) times"""
    out, i, v = [], 0, ch[0][1]
    for t in times:
        while i < len(ch) and ch[i][0] < t:
            v = ch[i][1]
            i += 1
        out.append(v)
    return out


def tokenize(v):
    """the tokens on the CMD line (§2.2): bits at rises; who = who drives at the start-bit rise"""
    rises = cu.edges(v["clk"], 1)
    bits, drv = sample_before(v["cmd"], rises), sample_before(v["oe"], rises)
    toks, i, last, prev_idx = [], 0, 1, None
    while i < len(rises):
        if bits[i] == 0 and last == 1:
            who = "host" if drv[i] else "card"
            ln = 48 if who == "host" else sp.RESP_LEN.get(prev_idx, 48)
            tb = bits[i:i + ln]
            t = {"who": who, "i0": i, "bits": tb, "t0": rises[i], "complete": len(tb) == ln,
                 "driven": all(drv[i:i + ln]) if who == "host" else None}
            if who == "host" and t["complete"]:
                prev_idx = sp.from_bits(tb[2:8])
                t["idx"], t["arg"] = prev_idx, sp.from_bits(tb[8:40])
            toks.append(t)
            i += ln
            last = tb[-1]
        else:
            last = bits[i]
            i += 1
    return rises, bits, toks


def bitstr(b):
    return "".join(str(x) for x in b)


def frame_findings(toks, exp):
    f = []
    host = [t for t in toks if t["who"] == "host"]
    for k, t in enumerate(host):
        nm = f"host token {k}" + (f" (CMD{t['idx']})" if t["complete"] else "")
        if not t["complete"]:
            f.append(f"{nm}: only {len(t['bits'])} of 48 bits before the clock ends")
            continue
        b = t["bits"]
        if b[1] != 1:
            f.append(f"{nm}: transmission bit 0")
        if b[47] != 1:
            f.append(f"{nm}: end bit 0")
        c, w = sp.from_bits(b[40:47]), sp.crc7(b[:40])
        if c != w:
            f.append(f"{nm}: CRC7 field 0x{c:02X}, computed from the 40 bits 0x{w:02X}")
        if not t["driven"]:
            f.append(f"{nm}: CMD is not driven by the chip at every bit")
    got = [(t["idx"], t["arg"]) for t in host if t["complete"]]
    if got != exp["cmds"]:
        k = next((i for i, (a, b) in enumerate(zip(got, exp["cmds"])) if a != b), min(len(got), len(exp["cmds"])))
        def show(lst):
            return f"CMD{lst[k][0]} argument 0x{lst[k][1]:08X}" if k < len(lst) else "nothing"
        f.append(f"command {k} of the run: expected {show(exp['cmds'])}, the line has {show(got)} "
                 f"({len(got)} commands, {len(exp['cmds'])} expected)")
    a = [(t["who"], bitstr(t["bits"])) for t in toks]
    e = [(t["who"], bitstr(t["bits"])) for t in exp["tokens"]]
    if a != e and not f:
        k = next((i for i, (x, y) in enumerate(zip(a, e)) if x != y), min(len(a), len(e)))
        f.append(f"token {k} on the line: expected {e[k] if k < len(e) else 'nothing'}, "
                 f"the line has {a[k] if k < len(a) else 'nothing'}")
    return f


def tim_findings(v, rises, bits, toks, exp, row):
    f, info = [], {}
    host = [t for t in toks if t["who"] == "host"]
    per = [b - a for a, b in zip(rises, rises[1:])]
    info["n_rises"], info["period_min_ns"] = len(rises), min(per) if per else None
    if per and min(per) < sp.PERIOD[400]:
        k = per.index(min(per))
        f.append(f"H1: clock period {min(per)} ns at {rises[k]} ns (at least {sp.PERIOD[400]})")
    for val, nm in ((1, "high"), (0, "low")):
        d, s = cu.pulse_min(v["clk"], v["end"], val)
        if d is not None and d < 10:
            f.append(f"H1: clock {nm} time {d} ns at {s} ns (at least 10)")
    lo, hi = sp.BAND[row["rate"]]
    for k, t in enumerate(host):
        if not t["complete"]:
            continue
        pp = per[t["i0"]:t["i0"] + 47]
        bad = [x for x in pp if not lo <= x <= hi]
        if bad:
            f.append(f"H1: inside host token {k} a clock period of {bad[0]} ns (the plan's band {lo}-{hi})")
            break
    if host:
        i0 = host[0]["i0"]
        info["pre_rises"] = i0
        if i0 < sp.PRE_RISES or not all(bits[:i0]):
            f.append(f"H2: {i0} rises before the first start bit, CMD = 1 at {sum(bits[:i0])} of them (at least "
                     f"{sp.PRE_RISES}, all 1)")
    else:
        f.append("H2: no command token on the line")
    # H5: set-up and hold of what the chip drives
    oe_iv = cu.intervals(v["oe"], v["end"], 1)
    for i, (c, _) in enumerate(v["cmd"]):
        if i == 0 or not rises:
            continue
        if not any(a <= c <= b for a, b in oe_iv):
            continue
        j = bisect.bisect_left(rises, c)
        for r in rises[max(0, j - 1):j + 1]:
            if abs(c - r) < sp.SETUP_NS:
                f.append(f"H5: CMD driven by the chip changes at {c} ns, {abs(c - r)} ns "
                         f"{'before' if c < r else 'after'} the rise at {r} ns (at least {sp.SETUP_NS})")
                break
        if f and f[-1].startswith("H5"):
            break
    # H8, H12: distances in rises
    def next_host(i):
        return next((t for t in host if t["i0"] > i), None)
    hk = [t for t in host if t["complete"]]
    for k in exp["missing"]:
        if k >= len(hk):
            continue
        e = hk[k]["i0"] + 47
        nx = next_host(e)
        n = (nx["i0"] - e - 1) if nx else len(rises) - 1 - e
        if n < sp.TMO_RISES:
            f.append(f"H8: after command {k} (CMD{hk[k]['idx']}, no response) only {n} rises before "
                     f"{'the next start bit' if nx else 'the clock ends'} (at least {sp.TMO_RISES})")
    gaps = []
    for j, t in enumerate(toks):
        if not t["complete"]:
            continue
        e = t["i0"] + len(t["bits"]) - 1
        if t["who"] == "card":
            prev = next((x for x in reversed(toks[:j]) if x["who"] == "host"), None)
            if prev is not None:
                gaps.append(t["i0"] - (prev["i0"] + 47) - 1)
        elif t.get("idx") != 0:
            continue
        nx = next_host(e)
        n = (nx["i0"] - e - 1) if nx else len(rises) - 1 - e
        if n < sp.NRC:
            what = "the response" if t["who"] == "card" else "CMD0"
            f.append(f"H12: {n} rises between the end bit of {what} at {rises[e]} ns and "
                     f"{'the next start bit' if nx else 'the end of the clock'} (at least {sp.NRC})")
    info["gaps"] = gaps
    t41 = [t["t0"] for t in hk if t["idx"] == 41]
    for a, b in zip(t41, t41[1:]):
        if b - a >= sp.ACMD41_GAP_NS:
            f.append(f"H10: CMD41 start bits {b - a} ns apart (less than {sp.ACMD41_GAP_NS})")
            break
    return f, info


def card_drive(result):
    """[(t0, t1, value)] of the card model's drive of CMD, from the bench's drive record; and the outer level"""
    segs, cur, lvl = [], None, [(0, 1)]
    for t, src, ln, val in result.get("drives") or []:
        if src != "peer" or ln != "cmd":
            continue
        if cur is not None:
            segs.append((cur[0], t, cur[1]))
        cur = (t, val) if val is not None else None
        lvl.append((t, 1 if val is None else val))
    if cur is not None:
        segs.append((cur[0], None, cur[1]))
    return segs, cu.norm(lvl)


def drv_findings(pw, v, rises, toks, exp, result):
    f = []
    if not rises:
        f.append("CLK never rises")
    else:
        off = [iv for iv in cu.intervals(v["clk_oe"], v["end"], 0) if iv[1] > rises[0]]
        if off:
            f.append(f"H1: CLK is not driven by the chip from {max(off[0][0], rises[0])} ns")
    falls = cu.edges(v["clk"], 0)
    oe_iv = cu.intervals(v["oe"], v["end"], 1)
    host = [t for t in toks if t["who"] == "host" and t["complete"]]
    for k, t in enumerate(host):
        if t["idx"] == 0:
            continue
        e = t["i0"] + 47
        j = bisect.bisect_right(falls, rises[e])
        if j + 1 >= len(falls):
            continue
        t0 = falls[j + 1]
        resp = next((x for x in toks if x["who"] == "card" and x["i0"] > e), None)
        nxh = next((x for x in toks if x["who"] == "host" and x["i0"] > e), None)
        if resp is not None and (nxh is None or resp["i0"] < nxh["i0"]):
            ie = resp["i0"] + len(resp["bits"]) - 1
        else:
            ie = e + sp.TMO_RISES
        t1 = rises[ie] if ie < len(rises) else v["end"]
        ov = cu.overlap(oe_iv, [(t0, t1)])
        if ov:
            f.append(f"H6: the chip drives CMD at {ov[0][0]} ns, inside the response window of command {k} "
                     f"(CMD{t['idx']}): released from {t0} ns (the second fall after the end bit) to {t1} ns")
            break
    segs, _ = card_drive(result)
    for a, b, val in segs:
        b = v["end"] if b is None else b
        for x0, x1 in cu.overlap(oe_iv, [(a, b)]):
            diff = cu.overlap(cu.intervals(v["out"], v["end"], 1 - val), [(x0, x1)])
            if diff:
                f.append(f"H6: the chip drives CMD {1 - val} against the card's {val} at {diff[0][0]} ns")
                break
        if f and f[-1].startswith("H6: the chip drives CMD") and "against" in f[-1]:
            break
    f += cu.quiet_findings(pw, range(2, 8))
    return f


def phases(v, rises, toks):
    """r3 §2.10: the phases of the run for the drive-permission check, cut at the same edges as the checks of H6
    above -> d2perm.Marks"""
    m = dp.Marks()
    m.mark(0, "power")
    if rises:
        m.mark(rises[0], "init-clocks")
    falls = cu.edges(v["clk"], 0)
    for t in toks:
        if t["who"] != "host":
            continue
        m.mark(t["t0"], "command")
        if not t["complete"]:
            continue
        e = t["i0"] + 47
        if t["idx"] == 0:
            m.mark(rises[e], "gap")
            continue
        m.mark(rises[e], "turn")
        j = bisect.bisect_right(falls, rises[e])
        if j + 1 >= len(falls):
            continue
        m.mark(falls[j + 1], "window")
        resp = next((x for x in toks if x["who"] == "card" and x["i0"] > e), None)
        nxh = next((x for x in toks if x["who"] == "host" and x["i0"] > e), None)
        if resp is not None and (nxh is None or resp["i0"] < nxh["i0"]):
            ie = resp["i0"] + len(resp["bits"]) - 1
        else:
            ie = e + sp.TMO_RISES
        if ie < len(rises):
            m.mark(rises[ie], "gap")
    if m.m[-1][1] == "gap":                              # nothing follows the last gap: the end of the run
        m.m[-1] = (m.m[-1][0], "end", {})
    return m


def perm_findings(v, marks):
    """r3 §2.10: the drive-permission check over CLK and CMD and the whole run -> {column: findings}"""
    waves = {"clk": cu.combine([v["clk_oe"]], lambda a: 1 - a), "cmd": cu.norm(v["oe"]),
             "level": cu.combine([v["cmd"]], lambda a: 1 - a)}
    return dp.check(waves, v["end"], marks.phases(v["end"]), sp.PERM, sp.PERM_NAMES, sp.PERM_WORDS)


def rx_findings(result, exp, plan):
    fmt = plan.get("rx_format")
    f = sp.check_format(fmt)
    if f:
        return f
    want, got = sp.rx_words(exp, fmt), list(result.get("pops") or [])
    for i, (val, mask) in enumerate(want):
        if i >= len(got):
            f.append(f"RX word {i} missing: {len(got)} words popped, {len(want)} expected (the row's end record "
                     f"is 0x{want[-1][0]:04X})")
            break
        if (got[i] ^ val) & mask:
            f.append(f"RX word {i} = 0x{got[i]:04X}, expected 0x{val:04X} (mask 0x{mask:04X})")
            break
    if not f and len(got) > len(want):
        f.append(f"{len(got) - len(want)} RX words after the end record (first 0x{got[len(want)]:04X})")
    return f


def rc_findings(v, result):
    f = cu.run_findings(result) + list(result.get("anchor") or [])
    _, lvl = card_drive(result)
    if lvl != cu.norm(v["ext"]):
        a, b = lvl, cu.norm(v["ext"])
        k = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
        f.append(f"the card model's record of its drive differs from the outer level of the dump at change {k}: "
                 f"record {a[k] if k < len(a) else None}, dump {b[k] if k < len(b) else None}")
    return f


# ---------------------------------------------------------------- third party
def sig_expect(exp):
    out = []
    for t in exp["tokens"]:
        b = t["bits"]
        plain = t["who"] == "host" or t["cmd"] not in (2, 41)
        out.append({"who": t["who"], "bits": bitstr(b), "idx": sp.from_bits(b[2:8]) if plain else None,
                    "arg": sp.from_bits(b[8:40]) if plain else None,
                    "crc": sp.from_bits(b[40:47]) if plain else None})
    return out


def sig_parse(lines):
    """sigrok-cli lines of sdcard_sd (classes of ANN) -> tokens as sig_expect gives them"""
    toks, cur, closed = [], None, True
    for line in lines:
        m = LINE.fullmatch(line.strip())
        if not m:
            raise RuntimeError(f"unexpected sigrok line: {line!r}")
        txt = m.group(3)
        if txt in ("0", "1"):
            if closed:
                cur = {"who": None, "bits": "", "idx": None, "arg": None, "crc": None}
                toks.append(cur)
                closed = False
            cur["bits"] += txt
            continue
        closed = True
        if cur is None:
            raise RuntimeError(f"sigrok field before any bit: {line!r}")
        m1 = re.fullmatch(r"Transmission: (host|card)", txt)
        m2 = re.fullmatch(r"Command: .*\((\d+)\)", txt)
        m3 = re.fullmatch(r"Argument: 0x([0-9a-f]{8})", txt)
        m4 = re.fullmatch(r"CRC: 0x([0-9a-f]+)", txt)
        if m1:
            cur["who"] = m1.group(1)
        elif m2:
            cur["idx"] = int(m2.group(1))
        elif m3:
            cur["arg"] = int(m3.group(1), 16)
        elif m4:
            cur["crc"] = int(m4.group(1), 16)
        elif txt not in ("Start bit", "End bit", "Reserved", "Argument"):
            raise RuntimeError(f"unexpected sigrok text: {txt!r}")
    return toks


def sig_cuts(rises, toks, exp):
    """the times at which the view is cut for the decoder: 1 ns after the 65th rise after the end bit of every
    command whose response the row expects to be missing (PROFILE §2.9; the decoder cannot time out)"""
    host = [t for t in toks if t["who"] == "host" and t["complete"]]
    cuts = []
    for k in exp["missing"]:
        if k < len(host):
            i = host[k]["i0"] + 47 + sp.TMO_RISES
            if i < len(rises):
                cuts.append(rises[i] + 1)
    return cuts


def sig_run(v, cuts, d, runner=None):
    """sigrok on each piece of the view; -> the tokens of all pieces in order"""
    runner = runner or (lambda p: cu.sigrok_lines(p, PD, ANN))
    out, t0 = [], 0
    for n, t1 in enumerate(sorted(cuts) + [v["end"]]):
        if t1 <= t0:
            continue
        p = os.path.join(d, f"sig-sd-{n}.vcd")
        with open(p, "w") as f:
            f.write(cu.vcd_text({"clk": v["clk"], "cmd": v["cmd"]}, t1, t0))
        try:
            out += sig_parse(runner(p))
        finally:
            os.remove(p)
        t0 = t1
    return out


def sig_findings(got, exp):
    want = sig_expect(exp)
    if got == want:
        return []
    k = next((i for i, (a, b) in enumerate(zip(got, want)) if a != b), min(len(got), len(want)))
    return [f"sigrok sdcard_sd token {k}: expected {want[k] if k < len(want) else 'nothing'}, decoded "
            f"{got[k] if k < len(got) else 'nothing'} ({len(got)} tokens, {len(want)} expected)"]


# ---------------------------------------------------------------- the judge
def judge(pw, row, result, plan, sig):
    """sig: the decoded tokens, or a callable (view, cuts) -> tokens, or None (not run)"""
    exp = sp.expect(row)
    v = view(pw)
    rises, bits, toks = tokenize(v)
    cols = {c: [] for c in COLS}
    cols["rc"] = rc_findings(v, result)
    cols["frame"] = frame_findings(toks, exp)
    cols["tim"], info = tim_findings(v, rises, bits, toks, exp, row)
    ph = phases(v, rises, toks)
    pf = perm_findings(v, ph)
    cols["drv"] = drv_findings(pw, v, rises, toks, exp, result) + pf.get("drv", [])
    cols["rx"] = rx_findings(result, exp, plan)
    if result.get("over_budget"):
        cols["rx"].append(f"not finished inside the row's budget ({result.get('budget')} cycles after START)")
    cols["hyg"] = cu.hyg_findings(result, plan)
    if callable(sig):
        try:
            sig = sig(v, sig_cuts(rises, toks, exp))
        except Exception as e:  # noqa: BLE001 - a decoder that cannot run is a FAIL of its column
            cols["sig"] = [f"sigrok sdcard_sd did not run: {type(e).__name__}: {str(e)[:300]}"]
            sig = None
    if sig is not None:
        cols["sig"] = sig_findings(sig, exp)
        info["sig_tokens"] = len(sig)
    info.update({"tokens": len(toks), "commands": len([t for t in toks if t["who"] == "host"]),
                 "end": exp["end"], "rate": row["rate"],
                 "phases": [[a, b, n] for a, b, n, _ in ph.phases(v["end"])]})
    return cu.cols_out(cols, COLS), info


def hostcal_view(pw, result):
    """the peer calibration (PROFILE §4): the reference host's recorded drive in the chip's place"""
    ch = {n: pw.changes(n) for n in pw.names()}
    oe = {"clk": [(0, 0)], "cmd": [(0, 0)]}
    out = {"clk": [(0, 0)], "cmd": [(0, 0)]}
    for t, src, ln, val in result.get("drives") or []:
        if src == "ref":
            oe[ln].append((t, 0 if val is None else 1))
            if val is not None:
                out[ln].append((t, val))
    _, lvl = card_drive(result)
    for ln, j in (("clk", CLK_J), ("cmd", CMD_J)):
        ch[f"uio_oe_{j}"], ch[f"uio_out_{j}"] = cu.norm(oe[ln]), cu.norm(out[ln])
    ch[f"uio_in_{CLK_J}"], ch[f"uio_in_{CMD_J}"] = [(0, 0)], lvl
    res2 = dict(result)
    res2["chip_pops"] = list(result.get("pops") or [])
    res2["pops"] = list((result.get("ref") or {}).get("rx") or [])
    res2["anchor"] = cu.anchor_findings(pw, result.get("drives") or [], {"clk": ("pp", CLK_J, 0),
                                                                           "cmd": ("pp", CMD_J, 1)})
    if (result.get("ref") or {}).get("done") is not True:
        res2["anchor"].append("the reference host did not end")
    return vcd1.Wave(ch, pw.end_time), res2, {"plan": "hostcal", "rx_format": sp.REF_FORMAT}


def main_findings(d, row, result, plan, end_ns, hostcal):
    """what the run directory adds to judge(), for a run with a chip -> findings of column hyg: a limit-rate plan
    has the nominal plan's program (§1.2); the quiet time after the end record and the fixed plan values (§1.4)"""
    if hostcal:
        return []
    f = []
    if row["rate"] != 400:
        pn = os.path.join(d, "plan-nominal.json")
        f += cu.same_program(plan, json.load(open(pn)) if os.path.exists(pn) else None)
    return f + cu.tail_findings(result, plan, end_ns)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--row", required=True)
    ap.add_argument("--want", default=None)
    ap.add_argument("--no-sigrok", action="store_true", help="offline only: column sig is reported as not run (FAIL)")
    ap.add_argument("--hostcal", action="store_true")
    a = ap.parse_args(argv)
    row = sp.parse_row(a.row)
    want = a.want or row["want"]
    d = a.dir
    info, cols = {}, None
    try:
        result = json.load(open(os.path.join(d, "result.json")))
    except Exception as e:  # noqa: BLE001 - the run left no result: rc FAIL
        result = None
        cols = {c: ("PASS", []) for c in COLS}
        cols["rc"] = ("FAIL", [f"result.json: {type(e).__name__}: {e}"])
    if result is not None:
        try:
            import adapter
            plan = json.load(open(os.path.join(d, "plan.json")))
            pw, pinfo = adapter.pad_wave(cu.read_dump(d))
            same = main_findings(d, row, result, plan, pw.end_time, a.hostcal)
            if a.hostcal:
                pw, result, plan = hostcal_view(pw, result)
            vv = view(pw)
            with open(os.path.join(d, "judge.vcd"), "w") as f:
                f.write(cu.vcd_text({n: vv[n] for n in ("clk", "cmd", "oe", "ext")}, vv["end"]))
            got = {}

            def sig(v, cuts):
                got["t"] = sig_run(v, cuts, d)
                cu.write_json(os.path.join(d, "sigrok.json"), got["t"])
                return got["t"]
            cols, info = judge(pw, row, result, plan, None if a.no_sigrok else sig)
            if a.no_sigrok:
                cols["sig"] = ("FAIL", ["sigrok not run (--no-sigrok)"])
            if same:
                cols["hyg"] = ("FAIL", list(cols["hyg"][1]) + same)
            info["origin_ps"] = pinfo.get("origin_ps")
        except Exception as e:  # noqa: BLE001 - a judge that cannot run is a FAIL of the run, never a pass
            import traceback
            cols = {c: ("PASS", []) for c in COLS}
            cols["rc"] = ("FAIL", [f"judge: {type(e).__name__}: {e}", traceback.format_exc()[-1500:]])
    v, ok, fails = cu.verdict(cols, want)
    out = {"run": row["key"], "proto": PROTO, "row": row["line"], "verdict": v, "want": want, "as_wanted": ok,
           "fails": fails, "judges": cols, "info": info, "hostcal": bool(a.hostcal)}
    cu.write_json(os.path.join(d, "verdict.json"), out)
    first = next((cols[c][1][0] for c in fails), "")
    print(f"GC run={row['key']} proto={PROTO} verdict={v} want={want} as_wanted={'yes' if ok else 'NO'} "
          f"fails={','.join(fails) or '-'} rises={info.get('n_rises')} commands={info.get('commands')} "
          f"period_min_ns={info.get('period_min_ns')}" + (" hostcal=1" if a.hostcal else "")
          + (f" first={first[:200]}" if first else ""))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

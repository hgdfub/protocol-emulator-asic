#!/usr/bin/env python3
"""W11-JUDGE-D3 shared helpers (docs/plans/w11/judge-d3/PROFILE.md; copied from test/judges/td_d2/d2util.py): change-list
arithmetic on vcd1 waves, the hygiene and verdict rules shared with the tier-C judges, the sigrok-cli call, the
run-directory readers. Standard library plus test/judges/vcd1.py."""
import bisect
import gzip
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import vcd1  # noqa: E402

SIGROK_TIMEOUT_S = 600
QUIET_UO = [f"uo_out_{k}" for k in range(7)]


def combine(srcs, fn):
    """change list of fn(values...) evaluated at every change time of the sources (no repeated values)"""
    times = sorted({t for s in srcs for t, _ in s})
    out, idx, cur = [], [0] * len(srcs), [s[0][1] for s in srcs]
    for t in times:
        for k, s in enumerate(srcs):
            while idx[k] < len(s) and s[idx[k]][0] <= t:
                cur[k] = s[idx[k]][1]
                idx[k] += 1
        v = fn(*cur)
        if not out or out[-1][1] != v:
            out.append((t, v))
    return out


def at(ch, t):
    """value at time t (changes at t included)"""
    v = ch[0][1]
    for tc, vc in ch:
        if tc <= t:
            v = vc
        else:
            break
    return v


def before(ch, t):
    """value just before t (the last change strictly before t)"""
    v = ch[0][1]
    for tc, vc in ch:
        if tc < t:
            v = vc
        else:
            break
    return v


def edges(ch, to):
    """times at which the signal changes to value `to` (after time 0)"""
    return [t for i, (t, v) in enumerate(ch) if i > 0 and v == to]


def intervals(ch, end, val=1):
    """[(t0, t1)] where the signal equals val"""
    out, s = [], None
    for t, v in ch:
        if v == val and s is None:
            s = t
        elif v != val and s is not None:
            out.append((s, t))
            s = None
    if s is not None:
        out.append((s, end))
    return out


def overlap(a, b):
    out = []
    for a0, a1 in a:
        for b0, b1 in b:
            lo, hi = max(a0, b0), min(a1, b1)
            if hi > lo:
                out.append((lo, hi))
    return sorted(out)


def quiet_findings(pw, oe_pads):
    """PROFILE §1: uo_out[0..6] stay 0 and the named uio_oe pads stay 0 from edge 0 to the end"""
    oe_pads = list(oe_pads)
    f = []
    for name in QUIET_UO + [f"uio_oe_{j}" for j in oe_pads]:
        ch = pw.changes(name)
        bad = [t for t, v in ch if v != 0]
        if bad:
            f.append(f"{name} is 1 at {bad[0]} ns (must stay 0)")
    return f


# ---------------------------------------------------------------- RX, hygiene, verdict (gd_smbus pattern)
def hyg_findings(result, plan=None):
    """FLAGS ILL / OVERRUN of every loaded core, CHIP_STAT OP_REJ, HIF_ERR, the pad monitor; and the plan rule of
    PROFILE §1.3: no timed action at all"""
    f = []
    for a in (plan or {}).get("actions") or []:
        if True:
            f.append(f"plan action {a.get('op')!r} at {a.get('at')}: a plan has no timed actions (PROFILE §1.3)")
            break
    fin = result.get("finish")
    if not isinstance(fin, dict):
        return ["no final reads (finish)"]
    fl, cs, he = fin.get("flags"), fin.get("chip_stat"), fin.get("hif_err")
    if fl is None or cs is None or he is None:
        return [f"final reads incomplete: {fin}"]
    if fl >> 4 & 1:
        f.append(f"FLAGS ILL = 1 (FLAGS 0x{fl:04X})")
    if fl >> 3 & 1:
        f.append(f"FLAGS OVERRUN = 1 (FLAGS 0x{fl:04X})")
    if cs & 1:
        f.append(f"CHIP_STAT OP_REJ = 1 (0x{cs:04X})")
    if he:
        f.append(f"HIF_ERR = 0x{he:04X}")
    for core, cf in sorted((fin.get("cores") or {}).items()):
        if int(cf) >> 4 & 1:
            f.append(f"core {core} FLAGS ILL = 1 (FLAGS 0x{int(cf):04X})")
        if int(cf) >> 3 & 1:
            f.append(f"core {core} FLAGS OVERRUN = 1 (FLAGS 0x{int(cf):04X})")
    for e in (result.get("padmon") or {}).get("errors", []):
        f.append(f"pad monitor: {e}")
    return f


# PROFILE §1.3: values of a run that the plan (the side under test) does not set. The bench polls with POLL_GAP
# idle cycles between two pop frames and keeps the run going END_AFTER cycles after the end of the peer's script,
# whatever the plan file says.
POLL_GAP, END_AFTER, CLK_NS = 1000, 20000, 25
PLAN_FIXED = {"poll_gap": POLL_GAP, "end_after": END_AFTER}


def plan_values(plan):
    """the bench's side of §1.4 -> ({"poll_gap", "end_after"} as the bench must use them, {key: the plan's value}
    for every one of them the plan tries to set to something else: recorded in result.json, without effect)"""
    return dict(PLAN_FIXED), {k: plan[k] for k, v in PLAN_FIXED.items() if k in plan and plan[k] != v}


def tail_findings(result, plan, end_ns):
    """the judge's side of PROFILE §1.3, for a run with a chip -> findings (column hyg): the dump must reach at
    least END_AFTER cycles past the end of the peer's script (measured: the dump's end against s_r +
    info.end_cycle of the bench's own record), unless the row ran into its budget; and the result must say that
    the bench used the fixed values"""
    if result.get("complete") is not True or result.get("over_budget"):
        return []
    f = []
    info = result.get("info") if isinstance(result.get("info"), dict) else {}
    s_r, ec = result.get("s_r"), info.get("end_cycle")
    if not all(isinstance(x, int) and not isinstance(x, bool) for x in (s_r, ec)):
        return ["the result has no record of the run's end (s_r, info.end_cycle): the quiet time after the peer's "
                "end cannot be measured (PROFILE §1.3)"]
    tail = end_ns // CLK_NS - (s_r + ec)
    if tail < END_AFTER:
        f.append(f"the dump ends {tail} cycles after the end of the peer's script; the profile fixes {END_AFTER} "
                 f"(PROFILE §1.3; the plan's end_after = {plan.get('end_after')!r} cannot shorten it): what the "
                 f"chip does after the exchange was not watched for the whole quiet time")
    if info.get("fixed") != PLAN_FIXED:
        f.append(f"the result does not say that the bench used the profile's values {PLAN_FIXED} (PROFILE §1.3)")
    return f


def run_findings(result):
    f = []
    if result.get("complete") is not True or result.get("error"):
        f.append(f"host run not complete: {result.get('error')}")
    peer = result.get("peer") or {}
    if peer.get("done") is not True or peer.get("error"):
        f.append(f"peer not done: {peer.get('error')}")
    return f


def verdict(cols, want):
    """(verdict, as_wanted, sorted FAIL columns); want 'pass' or 'red:J' (FAIL with J red and rc PASS)"""
    if "rc" not in cols:
        raise ValueError("no rc column")
    fails = sorted(c for c, v in cols.items() if v[0] == "FAIL")
    v = "PASS" if not fails else "FAIL"
    if want == "pass":
        return v, v == "PASS", fails
    if want.startswith("red:") and len(want) > 4:
        return v, v == "FAIL" and want[4:] in fails and cols["rc"][0] == "PASS", fails
    raise ValueError(f"want {want!r}")


def cols_out(cols, order):
    return {c: ("FAIL" if cols[c] else "PASS", cols[c]) for c in order}


# ---------------------------------------------------------------- files
def read_dump(d):
    p = os.path.join(d, "pins.vcd")
    if os.path.exists(p):
        return open(p).read()
    if os.path.exists(p + ".gz"):
        with gzip.open(p + ".gz", "rt") as f:
            return f.read()
    raise FileNotFoundError(f"no pins.vcd(.gz) in {d}")


def vcd_text(ch, end, start=0):
    """vcd1.to_vcd_text of the change lists ch {name: [(t, v)]} cut to [start, end] and shifted by -start, closed by
    a timestamp at end (sigrok's VCD input makes samples only up to the file's last timestamp)"""
    cut = {}
    for n, c in ch.items():
        v0 = at(c, start)
        lst = [(0, v0)] + [(t - start, v) for t, v in c if start < t <= end]
        out = []
        for t, v in lst:
            if not out or out[-1][1] != v:
                out.append((t, v))
        cut[n] = out
    text = vcd1.to_vcd_text(vcd1.Wave(cut, end - start), module="judge")
    last = max([int(x[1:]) for x in text.splitlines() if x.startswith("#")] or [0])
    if end - start > last:
        text += f"#{end - start}\n"
    return text


SR_CHUNK = 4 * 1024 * 1024
SR_META = ("[global]\nsigrok version=0.5.2\n\n[device 1]\ncapturefile=logic-1\ntotal probes=1\n"
           "samplerate=1 GHz\ntotal analog=0\nprobe1={name}\nunitsize=1\n")


def write_sr(path, name, changes, end):
    """a sigrok session file (srzip, version 2, as libsigrok 0.5.2 writes it) of one logic channel `name` at 1 GHz:
    sample k is the level of the change list in [k, k + 1) ns, k = 0 .. end - 1. A decoder that needs the sample
    rate when it starts (swim) gets it from a session file; from a VCD file sigrok-cli learns it only later."""
    import zipfile
    lst = [(0, at(changes, 0))] + [(t, v) for t, v in changes if 0 < t < end]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        z.writestr("version", "2")
        z.writestr("metadata", SR_META.format(name=name))
        buf, k = bytearray(), 0
        for i, (t, v) in enumerate(lst):
            n = (lst[i + 1][0] if i + 1 < len(lst) else end) - t
            one = b"\x01" if v else b"\x00"
            while n > 0:
                m = min(n, SR_CHUNK - len(buf))
                buf += one * m
                n -= m
                if len(buf) == SR_CHUNK:
                    k += 1
                    z.writestr(f"logic-1-{k}", bytes(buf))
                    buf = bytearray()
        if buf:
            z.writestr(f"logic-1-{k + 1}", bytes(buf))


def sigrok_lines(path, pd, ann=None):
    """sigrok-cli output lines '<ss>-<es> <decoder>-1: <text>' for one decoder spec on one file: a judge VCD (its
    sample rate of 1 GHz checked with --show) or a session file of write_sr (name ending in .sr; 1 GHz by its
    metadata)"""
    def cli(args):
        r = subprocess.run(["sigrok-cli"] + args, capture_output=True, text=True, timeout=SIGROK_TIMEOUT_S)
        if r.returncode != 0 or r.stderr.strip():
            raise RuntimeError(f"sigrok-cli {' '.join(args)}: rc={r.returncode} {r.stderr.strip()[:300]}")
        return r.stdout
    if str(path).endswith(".sr"):
        args = ["-i", str(path), "-P", pd, "--protocol-decoder-samplenum"]
    else:
        m = re.search(r"^Samplerate: (\d+)$", cli(["-I", "vcd", "-i", str(path), "--show"]), re.M)
        if not m or int(m.group(1)) != 10**9:
            raise RuntimeError(f"samplerate of {path}: {m.group(1) if m else 'none'} (1 GHz expected)")
        args = ["-I", "vcd", "-i", str(path), "-P", pd, "--protocol-decoder-samplenum"]
    if ann:
        args += ["-A", ann]
    return [x for x in cli(args).splitlines() if x.strip()]


def last_le(sorted_times, t):
    """the last element <= t of a sorted list, or None"""
    i = bisect.bisect_right(sorted_times, t)
    return sorted_times[i - 1] if i else None


def first_gt(sorted_times, t):
    """the first element > t of a sorted list, or None"""
    i = bisect.bisect_right(sorted_times, t)
    return sorted_times[i] if i < len(sorted_times) else None


def record_findings(rec, line, times, what):
    """a peer's own record of a line (one sample per clock edge it gave, taken at the edge) against the dump:
    rec[i] must be the line's value just before times[i]; where the line changes exactly at times[i] either
    value is accepted (the peer samples at the edge itself)"""
    if not isinstance(rec, list):
        return [f"the peer left no record of {what}"]
    if len(rec) != len(times):
        return [f"the peer recorded {what} {len(rec)} times, the dump has {len(times)} such clock edges"]
    change = {t for t, _ in line[1:]}
    for i, t in enumerate(times):
        if rec[i] != before(line, t) and not (t in change and rec[i] == at(line, t)):
            return [f"the peer's record of {what} differs from the dump at edge {i} ({t} ns): recorded {rec[i]}, "
                    f"the dump has {before(line, t)}"]
    return []


def write_json(path, obj):
    with open(path, "w") as f:
        json.dump(obj, f, indent=1, default=str)


def pulse_min(ch, end, val):
    """(shortest duration, its start) of the intervals in which the signal equals val, or (None, None)"""
    iv = intervals(ch, end, val)
    if not iv:
        return None, None
    d, s = min((b - a, a) for a, b in iv)
    return d, s


def changes_in(ch, t0, t1):
    """change times t with t0 < t < t1 (changes of value only)"""
    return [t for i, (t, v) in enumerate(ch) if i > 0 and t0 < t < t1]


def norm(ch):
    """a change list without repeated values"""
    out = []
    for t, v in ch:
        if not out or out[-1][1] != v:
            out.append((t, v))
    return out


def same_program(plan, nominal):
    """PROFILE §1.2: a limit-rate plan has the same program words (all cores) as the nominal plan -> findings"""
    if not isinstance(nominal, dict):
        return ["limit-rate row: the nominal plan is missing (PROFILE §1.2)"]
    def prog(p):
        return [list(p.get("words") or [])] + [[c.get("core"), list(c.get("words") or [])]
                                               for c in p.get("cores") or []]
    if prog(plan) != prog(nominal):
        return [f"limit-rate plan {plan.get('plan')!r}: its program words differ from the nominal plan "
                f"{nominal.get('plan')!r} (PROFILE §1.2: the same program at another rate)"]
    return []


def bench_level(drives, line, kind, pull=1):
    """the outer level of a pad in the peer calibration, from the bench's drive record: push-pull (kind 'pp'):
    the reference master's value while it drives, else the peer's, else the pull level; open drain ('od'): 0 while
    either pulls"""
    ev = sorted({d[0] for d in drives if d[2] == line})
    cur, out = {"ref": None, "peer": None}, [(0, pull)]
    i = 0
    ds = [d for d in drives if d[2] == line]
    for t in ev:
        while i < len(ds) and ds[i][0] <= t:
            if ds[i][1] in cur:
                cur[ds[i][1]] = ds[i][3]
            i += 1
        if kind == "od":
            v = 0 if (cur["ref"] or cur["peer"]) else 1
        else:
            v = cur["ref"] if cur["ref"] is not None else (cur["peer"] if cur["peer"] is not None else pull)
        out.append((t, v))
    return norm(out)


def anchor_findings(pw, drives, lines):
    """peer calibration: the drive record of the two bench sources, resolved, = the outer level of the dump.
    lines: {name: (kind, pad, pull)}"""
    f = []
    for n, (kind, j, pull) in sorted(lines.items()):
        a, b = bench_level(drives, n, kind, pull), norm(pw.changes(f"uio_in_{j}"))
        if a != b:
            k = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
            f.append(f"peer calibration: the bench's drive record of {n} differs from the outer level of the dump "
                     f"at change {k}: record {a[k] if k < len(a) else None}, dump {b[k] if k < len(b) else None}")
    return f

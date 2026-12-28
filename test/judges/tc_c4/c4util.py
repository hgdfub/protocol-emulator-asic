#!/usr/bin/env python3
"""W11-JUDGE-C4 shared helpers (docs/plans/w11/judge-c4/PROFILE.md; copied from test/judges/tc_c2/c2util.py): change-list arithmetic on vcd1 waves,
the RX hygiene and verdict rules shared with the G-D judges (pattern of test/judges/gd_smbus/smbus_judge.py), the
sigrok-cli call, the run-directory readers. Standard library plus test/judges/vcd1.py."""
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


def drive_interval_findings(iv, want, name, rule, where):
    """The drv columns over the whole dump (PROFILE §2.9, §3.10; fix 1 of 2026-12-22, blind round H5): the rule
    texts say when the chip drives and that it drives at no other time, so the output enable is judged as a
    function of time, not at the clock edges only.
    iv: the intervals [(t0, t1)] in which the output enable is 1 (cu.intervals), in time order.
    want: [(a_lo, a_hi, b_lo, b_hi, what)] in time order: one entry per stay in a Shift state (JTAG) or per answer
      (SWD); the enable must be 1 in exactly one interval per entry, which starts in [a_lo, a_hi) and ends in
      [b_lo, b_hi), and 0 at every other time.
    where(t) -> text naming the clock cycle or state at t. -> findings"""
    f, used = [], set()
    for a_lo, a_hi, b_lo, b_hi, what in want:
        mine = [k for k, (t0, t1) in enumerate(iv) if t0 < b_hi and t1 > a_lo]
        used.update(mine)
        if not mine:
            f.append(f"{what}: {name} is never 1 between {a_lo} and {b_hi} ns ({rule})")
            continue
        t0, t1 = iv[mine[0]][0], iv[mine[-1]][1]
        if not a_lo <= t0 < a_hi:
            f.append(f"{what}: {name} becomes 1 at {t0} ns; the drive may start from {a_lo} ns and before {a_hi} ns "
                     f"({rule})")
        if not b_lo <= t1 < b_hi:
            f.append(f"{what}: {name} becomes 0 at {t1} ns; the drive may end from {b_lo} ns and before {b_hi} ns "
                     f"({rule})")
        for k1, k2 in zip(mine, mine[1:]):
            f.append(f"{what}: {name} is 0 from {iv[k1][1]} to {iv[k2][0]} ns ({iv[k2][0] - iv[k1][1]} ns) inside "
                     f"the interval in which the chip drives ({rule})")
    for k, (t0, t1) in enumerate(iv):
        if k not in used:
            f.append(f"{name} is 1 from {t0} to {t1} ns ({t1 - t0} ns) {where(t0)}, where the chip does not drive "
                     f"({rule})")
    return f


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
    PROFILE §1.2: no push action (the host sends nothing during a row)"""
    f = []
    for a in (plan or {}).get("actions") or []:
        if a.get("op") != "pop":
            f.append(f"plan action {a.get('op')!r} at {a.get('at')}: only pop is allowed (PROFILE §1.2)")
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


def sigrok_lines(vcd_path, pd, ann=None):
    """sigrok-cli output lines '<ss>-<es> <decoder>-1: <text>' for one decoder spec on one judge VCD (1 GHz checked)"""
    def cli(args):
        r = subprocess.run(["sigrok-cli"] + args, capture_output=True, text=True, timeout=SIGROK_TIMEOUT_S)
        if r.returncode != 0 or r.stderr.strip():
            raise RuntimeError(f"sigrok-cli {' '.join(args)}: rc={r.returncode} {r.stderr.strip()[:300]}")
        return r.stdout
    m = re.search(r"^Samplerate: (\d+)$", cli(["-I", "vcd", "-i", str(vcd_path), "--show"]), re.M)
    if not m or int(m.group(1)) != 10**9:
        raise RuntimeError(f"samplerate of {vcd_path}: {m.group(1) if m else 'none'} (1 GHz expected)")
    args = ["-I", "vcd", "-i", str(vcd_path), "-P", pd, "--protocol-decoder-samplenum"]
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

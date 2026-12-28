#!/usr/bin/env python3
"""W11-JUDGE-C3 shared helpers (docs/plans/w11/judge-c3/PROFILE.md): change-list arithmetic on vcd1 waves, the RX
hygiene and verdict rules shared with the G-D and first-wave tier-C judges, the sigrok-cli call, the run-directory
readers. Copied from test/judges/tc_c2/c2util.py (W11-JUDGE-C2); quiet_findings takes the pads that may move, and
within() carries the 1-ns measuring tolerance of PROFILE section 1. Standard library plus test/judges/vcd1.py."""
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


def quiet_findings(pw, oe_pads, uo_pads=range(7)):
    """PROFILE section 1: the named uo_out pads stay 0 and the named uio_oe pads stay 0 from edge 0 to the end"""
    f = []
    for name in [f"uo_out_{k}" for k in uo_pads] + [f"uio_oe_{j}" for j in oe_pads]:
        ch = pw.changes(name)
        bad = [t for t, v in ch if v != 0]
        if bad:
            f.append(f"{name} is 1 at {bad[0]} ns (must stay 0)")
    return f


TOL = 1          # ns: measuring tolerance on every bound (PROFILE section 1)


def within(v, lo, hi):
    """lo <= v <= hi with the measuring tolerance on both bounds (None = no bound)"""
    return (lo is None or v >= lo - TOL) and (hi is None or v <= hi + TOL)


# ---------------------------------------------------------------- RX, hygiene, verdict (gd_smbus pattern)
def hyg_findings(result):
    f = []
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


def write_json(path, obj):
    with open(path, "w") as f:
        json.dump(obj, f, indent=1, default=str)

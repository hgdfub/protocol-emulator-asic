#!/usr/bin/env python3
"""W7-A5 K3-15: the synchronizer phase table on the RTL (docs/plans/w7-a5/DESIGN.md §7; contract and the table in
docs/plans/w7-a5/README.md §5 and §8). Reads what docs/plans/w7-a5/phase-incont.sh wrote:

  PH/rec/<fam>-p<P>/o<o'>/<spec>/{pins.txt.gz, probe.txt.gz, refpads.txt.gz}   one run per o' = -(P-1) .. 2P-2
                                                     (tape.words beside them is read too when present, see 'Runs')
  PH/replay/<fam>-p<P>/self-o<o>.out                 o = 0 .. P-1: the chip run's tape against its own refpads
  PH/replay/<fam>-p<P>/slice-o<o>-phi<phi>.out       o in {0, P//2}: the analyser's tape against the chip's refpads

usage: phase.py --ph PH --out TABLE

Cell (o, phi), o = 0..P-1, phi = -(P-1)..P-1: chip = run o' = o, analyser = run o' = o - phi. Per cell:
  edges   per vpin (ui[4:0], uio[7:0] of the pin log, the chip's sampled view) the k-th edge of the analyser run minus
          the k-th edge of the chip run, in cycles; predicted floor((o - phi) / P); as predicted iff every edge shift
          equals it and both runs have the same edges per vpin
  V       cycles where probe v differs;  Q  cycles where uo[6:0], uio_out, uio_oe or p0, p1, p2 differ;
  pads    tape cycles where the refpads differ (R1's boundary-driven pads)
  replay  padmismatch of the slice replay (o in {0, P//2} only)
Runs: two runs whose pin, probe and refpads logs and tape.words (decompressed contents; a missing tape.words counts as
its own value) are all identical are measured once (the offsets inside one sampling bin give the same run). So every
cell compares its own two runs' refpads (changed 2026-12-15, W7-A5F: before, the key was pins and probe only and the
refpads of a run equal in those two were never read; blind cases P15, F01-F05).
Replay lines (the last line of the .out file) as ditto_rtl_cli prints them: 'R1REPLAY RESULT <PASS|MISMATCH>
tape=<path> ... padmismatch=<n> ovf=<n> ...'. The tape path must end in '/rec/<fam>-p<P>/o<o'>/<spec>/tape.words' of
the right run (self: o' = o; slice: the analyser, o' = o - phi) (W7-A5F, blind case B08).
  self replay good   PASS, padmismatch=0, ovf=0, tape of run o
  slice replay good  ovf=0, PASS iff padmismatch=0, tape of run o - phi, and padmismatch > 0 iff the cell's pads > 0
                     (the replay sees a pad mismatch exactly where the two runs' refpads differ) (W7-A5F, blind P16)
Input errors: a run file or replay file that is not readable or malformed (truncated gzip, a bad line, no 'end')
gives the line '<fam> p<P> INPUT o'=<o'>: <file>: <why>' (the run then counts as missing) or a bad replay; never a
traceback (W7-A5F, blind P19); exit 1 like every other failure (exit 2 only for a usage error).
Writes TABLE: per family the line '<fam> p<P> phi=<+-phi> o=0: edges=.. V=.. Q=.. pads=.. replay=.. | o=<P//2>: ... |
moved=<k>/<P>' (edges '0' or '<n>x<+-s>' or a list when mixed; moved = offsets o with any edge moved), the
self-replay count and a per-family summary; prints the table and last
'PHASE SUMMARY families=F cells=C as_predicted=A maxshift=M nomove_diff=D self_replay=S/T slice_replay=K/L
 missing=X runs_distinct=..' (S, K: good replays; X: runs absent or with an input error, and failed families).
Exit 0 iff F >= 1, X = 0, A = C, M <= 1, D = 0 (no difference, V, Q, pads or a slice replay's padmismatch, in a
cell without a moved edge), S = T and K = L."""
import argparse
import gzip
import hashlib
import os
import re
import sys
import zlib


class Bad(Exception):
    pass


class Input(Bad):
    """a file there but not readable or malformed"""


READ_ERRORS = (OSError, EOFError, ValueError, IndexError, UnicodeDecodeError, zlib.error)


def opener(p):
    return gzip.open(p, "rt") if p.endswith(".gz") else open(p)


def contents(p):
    """the decompressed bytes of a run file"""
    with (gzip.open(p, "rb") if p.endswith(".gz") else open(p, "rb")) as f:
        return f.read()


def hexv(tok):
    """value of a hex token, None when it has any x/z digit"""
    return None if re.search(r"[xXzZ]", tok) else int(tok, 16)


def expand(changes, n):
    out, cur, j = [], None, 0
    for c in range(n):
        while j < len(changes) and changes[j][0] == c:
            cur = changes[j][1]
            j += 1
        out.append(cur)
    return out


def read_pins(p):
    rows, end = [], None
    with opener(p) as f:
        for ln in f:
            t = ln.split()
            if not t or t[0].startswith("#"):
                continue
            if t[0] == "end":
                end = int(t[1])
                continue
            if len(t) != 7:
                raise Input(f"bad pin log line {ln.strip()[:80]!r}")
            rows.append((int(t[0]), tuple(t[1:])))
    if end is None:
        raise Input("no 'end N' line")
    return expand(rows, end), end


def read_probe(p, n, names):
    ch = {k: [] for k in names}
    with opener(p) as f:
        for ln in f:
            t = ln.split()
            if not t or t[0].startswith("#") or t[0] in ("K", "end"):
                continue
            c = int(t[0])
            for tok in t[1:]:
                k, _, v = tok.partition("=")
                if k in ch:
                    ch[k].append((c, v))
    return {k: expand(v, n) for k, v in ch.items()}


def read_refpads(p):
    rows, end = [], None
    with opener(p) as f:
        for ln in f:
            t = ln.split()
            if not t or t[0] == "refpads":
                continue
            if t[0] == "end":
                end = int(t[1])
                continue
            rows.append((int(t[0]), t[1]))
    if end is None:
        raise Input("no 'end N' line")
    return expand(rows, end)


def guarded(p, fn, *a):
    """fn(p, *a), any read or parse error of p as Input naming p"""
    try:
        return fn(p, *a)
    except Input as e:
        raise Input(f"{p}: {e}") from None
    except READ_ERRORS as e:
        raise Input(f"{p}: {type(e).__name__}: {e}") from None


class Run:
    def __init__(self, d):
        self.dir = d
        self.spec = os.path.basename(d)
        pp, pr, rp = (os.path.join(d, x) for x in ("pins.txt.gz", "probe.txt.gz", "refpads.txt.gz"))
        for x in (pp, pr, rp):
            if not os.path.exists(x):
                raise Bad(f"missing {x}")
        h = hashlib.sha256()
        for x in (pp, pr, rp, os.path.join(d, "tape.words")):
            if os.path.exists(x):
                b = guarded(x, contents)
                h.update(f"{os.path.basename(x)} {len(b)}\n".encode())
                h.update(b)
            else:
                h.update(f"{os.path.basename(x)} absent\n".encode())
        self.key = h.hexdigest()
        pins, n = guarded(pp, read_pins)
        self.n = n
        pb = guarded(pr, read_probe, n, ("v", "p0", "p1", "p2"))
        self.v = pb["v"]
        self.q = []
        self.edges = {j: [] for j in range(13)}
        prev = None
        try:
            for c in range(n):
                ui, uio, uo, uioo, uioe, _ = pins[c] if pins[c] else ("x",) * 6
                uov = hexv(uo)
                self.q.append(((uov & 0x7F) if uov is not None else None, uioo, uioe, pb["p0"][c], pb["p1"][c],
                               pb["p2"][c]))
                a, b = hexv(ui), hexv(uio)
                vp = None if a is None or b is None else (a & 0x1F) | (b << 5)
                if vp is not None and prev is not None:
                    dd = vp ^ prev
                    for j in range(13):
                        if (dd >> j) & 1:
                            self.edges[j].append(c)
                prev = vp
        except ValueError as e:
            raise Input(f"{pp}: {type(e).__name__}: {e}") from None
        self.pads = guarded(rp, read_refpads)


def ndiff(a, b):
    m = max(len(a), len(b))
    return sum(1 for i in range(m) if (a[i] if i < len(a) else "END") != (b[i] if i < len(b) else "END"))


def cell(chip, ana):
    shifts, paired = [], True
    for j in range(13):
        ec, ea = chip.edges[j], ana.edges[j]
        if len(ec) != len(ea):
            paired = False
        shifts += [y - x for x, y in zip(ec, ea)]
    return {"shifts": shifts, "paired": paired, "V": ndiff(chip.v, ana.v), "Q": ndiff(chip.q, ana.q),
            "pads": ndiff(chip.pads, ana.pads)}


def fmt_edges(sh):
    mv = [s for s in sh if s != 0]
    if not mv:
        return "0"
    vals = sorted(set(mv))
    return ",".join(f"{sum(1 for s in mv if s == v)}x{v:+d}" for v in vals)


def replay_of(p):
    """the last line of a replay output; None when the file is absent; Input when it is not readable"""
    if not os.path.exists(p):
        return None
    try:
        with open(p, encoding="utf-8") as f:
            ln = f.read().strip().splitlines()
    except (OSError, UnicodeDecodeError) as e:
        raise Input(f"{p}: {type(e).__name__}: {e}") from None
    return ln[-1] if ln else ""


def padmm(line):
    m = re.search(r"padmismatch=(\d+)", line or "")
    return m.group(1) if m else "?"


def replay_check(line, fd, op, spec):
    """(padmismatch or None, why or '') of a replay result line for the tape of run o' = op"""
    t = (line or "").split()
    if len(t) < 3 or t[:2] != ["R1REPLAY", "RESULT"] or t[2] not in ("PASS", "MISMATCH"):
        return None, "not an 'R1REPLAY RESULT PASS|MISMATCH' line"
    kv = dict(x.split("=", 1) for x in t[3:] if "=" in x)
    mm, ovf, tape = kv.get("padmismatch", ""), kv.get("ovf", ""), kv.get("tape", "")
    if not mm.isdigit() or not ovf.isdigit():
        return None, "no padmismatch=<n> ovf=<n>"
    mm = int(mm)
    if int(ovf) != 0:
        return mm, f"ovf={ovf}"
    if (t[2] == "PASS") != (mm == 0):
        return mm, f"{t[2]} with padmismatch={mm}"
    want = f"/rec/{fd}/o{op}/{spec or ''}"
    tail = "/" + tape
    if not (tail.endswith(f"{want}/tape.words") if spec else re.search(rf"{re.escape(want)}[^/]+/tape\.words$", tail)):
        return mm, f"tape {tape} is not run o'={op}'s ({want.lstrip('/')}{'' if spec else '<spec>'}/tape.words)"
    return mm, ""


def family(ph, fd, out, tot):
    m = re.match(r"(.+)-p(\d+)$", fd)
    if not m:
        raise Bad(f"family directory {fd!r} is not <fam>-p<P>")
    fam, P = m.group(1), int(m.group(2))
    base = os.path.join(ph, "rec", fd)
    runs, cache, specs = {}, {}, {}
    for op in range(-(P - 1), 2 * P - 1):
        od = os.path.join(base, f"o{op}")
        subs = sorted(os.listdir(od)) if os.path.isdir(od) else []
        if len(subs) != 1:
            tot["missing"] += 1
            out.append(f"{fam} p{P} MISSING run o'={op} ({len(subs)} record directories)")
            continue
        specs[op] = subs[0]
        try:
            r = Run(os.path.join(od, subs[0]))
        except Input as e:
            tot["missing"] += 1
            out.append(f"{fam} p{P} INPUT o'={op}: {e}")
            continue
        except Bad as e:
            tot["missing"] += 1
            out.append(f"{fam} p{P} MISSING run o'={op}: {e}")
            continue
        runs[op] = cache.setdefault(r.key, r)
    distinct = len(cache)
    tot["distinct"].append(f"{fam}-p{P}:{distinct}")
    out.append(f"## {fam} p{P}: runs {len(runs)}/{3 * P - 2} (o' = {-(P - 1)} .. {2 * P - 2}), distinct runs {distinct}")
    sl = (0, P // 2)
    pair = {}
    fam_cells = fam_pred = fam_nomove = 0
    fam_q, fam_pads, fam_v = set(), set(), set()
    moved = {}
    rows = {}
    for phi in range(-(P - 1), P):
        moved[phi] = 0
        rows[phi] = {}
        for o in range(P):
            oa = o - phi
            if o not in runs or oa not in runs:
                if o in sl:
                    tot["slice_n"] += 1
                continue
            c, a = runs[o], runs[oa]
            k = (id(c), id(a))
            if k not in pair:
                pair[k] = cell(c, a)
            x = pair[k]
            pred = (o - phi) // P
            fam_cells += 1
            tot["cells"] += 1
            okc = x["paired"] and all(s == pred for s in x["shifts"])
            fam_pred += okc
            tot["pred"] += okc
            if x["shifts"]:
                tot["maxshift"] = max(tot["maxshift"], max(abs(s) for s in x["shifts"]))
            rmm = None
            if o in sl:
                p = os.path.join(ph, "replay", fd, f"slice-o{o}-phi{phi}.out")
                tot["slice_n"] += 1
                try:
                    rp = replay_of(p)
                except Input as e:
                    rp, why = "", f"INPUT {e}"
                else:
                    rmm, why = (None, "missing") if rp is None else replay_check(rp, fd, oa, specs.get(oa))
                if not why and (rmm > 0) != (x["pads"] > 0):
                    why = f"padmismatch={rmm} but pads={x['pads']}"
                if why:
                    out.append(f"{fam} p{P} SLICE-REPLAY o={o} phi={phi:+d}: {why}: {(rp or '')[:200]!r}")
                else:
                    tot["slice_good"] += 1
                rows[phi][o] = (f"o={o}: edges={fmt_edges(x['shifts'])} V={x['V']} Q={x['Q']} pads={x['pads']} "
                                f"replay={padmm(rp)}")
            nm = sum(1 for s in x["shifts"] if s != 0)
            if nm:
                moved[phi] += 1
                fam_q.add(x["Q"]); fam_pads.add(x["pads"]); fam_v.add((x["V"], nm))
            elif x["V"] or x["Q"] or x["pads"] or not x["paired"] or rmm:
                fam_nomove += 1
                tot["nomove"] += 1
            if not okc:
                out.append(f"{fam} p{P} NOT-PREDICTED o={o} phi={phi:+d}: shifts {fmt_edges(x['shifts'])} "
                           f"(paired={x['paired']}), predicted {pred:+d}")
    for phi in range(-(P - 1), P):
        parts = [rows[phi].get(o, f"o={o}: MISSING") for o in sl]
        out.append(f"{fam} p{P} phi={phi:+d} ".replace("phi=+0 ", "phi=0 ") + " | ".join(parts) + f" | moved={moved[phi]}/{P}")
    sp = 0
    for o in range(P):
        try:
            rp = replay_of(os.path.join(ph, "replay", fd, f"self-o{o}.out"))
        except Input as e:
            rp, why = "", f"INPUT {e}"
        else:
            mm, why = (None, "missing") if rp is None else replay_check(rp, fd, o, specs.get(o))
            if not why and mm != 0:
                why = f"padmismatch={mm}"
        sp += not why
        if why:
            out.append(f"{fam} p{P} SELF-REPLAY o={o}: {why}: {rp!r}")
    tot["self"] += sp
    tot["self_n"] += P
    out.append(f"{fam} p{P} self replays (chip tape against its own refpads): {sp}/{P} PASS padmismatch=0 ovf=0")
    out.append(f"{fam} p{P} SUMMARY cells={fam_cells} as_predicted={fam_pred} nomove_diff={fam_nomove} "
               f"V_vs_moved_edges={sorted(fam_v)} Q_when_moved={sorted(fam_q)} pads_when_moved={sorted(fam_pads)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ph", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    tot = {"cells": 0, "pred": 0, "maxshift": 0, "nomove": 0, "self": 0, "self_n": 0, "slice_n": 0,
           "slice_good": 0, "missing": 0, "distinct": []}
    out = ["# W7-A5 K3-15 phase table on the RTL (tools/r3/phase.py; DESIGN.md §7)"]
    rec = os.path.join(a.ph, "rec")
    try:
        fams = sorted(os.listdir(rec)) if os.path.isdir(rec) else []
    except OSError as e:
        out.append(f"INPUT {rec}: {type(e).__name__}: {e}")
        fams = []
        tot["missing"] += 1
    nf = 0
    for fd in fams:
        try:
            family(a.ph, fd, out, tot)
            nf += 1
        except Exception as e:  # noqa: BLE001  never a traceback
            out.append(f"FAMILY {fd} FAILED: {type(e).__name__}: {e}")
            tot["missing"] += 1
    s = (f"PHASE SUMMARY families={nf} cells={tot['cells']} as_predicted={tot['pred']} maxshift={tot['maxshift']} "
         f"nomove_diff={tot['nomove']} self_replay={tot['self']}/{tot['self_n']} "
         f"slice_replay={tot['slice_good']}/{tot['slice_n']} missing={tot['missing']} "
         f"runs_distinct={','.join(tot['distinct']) or '-'}")
    out.append(s)
    try:
        with open(a.out, "w") as f:
            f.write("\n".join(out) + "\n")
    except OSError as e:
        print("\n".join(out[:-1] + [f"PHASE OUTPUT {a.out} not written: {type(e).__name__}: {e}", s]))
        return 1
    print("\n".join(out))
    good = (nf >= 1 and tot["missing"] == 0 and tot["cells"] > 0 and tot["pred"] == tot["cells"] and tot["maxshift"] <= 1
            and tot["nomove"] == 0 and tot["self"] == tot["self_n"] and tot["slice_good"] == tot["slice_n"])
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())

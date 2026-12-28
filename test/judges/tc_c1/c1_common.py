#!/usr/bin/env python3
"""W11 tier-C judge c1 (role 辛): helpers shared by the LIN and the 1-Wire judges. Standard library plus
test/judges/vcd1.py. docs/plans/w11/judge-c1/PROFILE.md.

- line_view(pw, j): the open-drain line on pad uio[j] from the pad view (adapter.pad_wave or synth): 'bus' (the
  wired-AND level: 0 while the chip pulls, else the bench level uio_in_j), 'chip' (1 while the chip pulls: uio_oe_j and
  not uio_out_j), 'ext' (the bench level: 0 while the peer pulls).
- pulls(changes, end): [(start, end)] of the intervals where a 0/1 signal is 1.
- sigrok helpers (sigrok-cli 0.7.2 / libsigrokdecode 0.5.3, ledger sigrok-decoders), rx classification, hygiene,
  verdict and the 'GC run=' line."""
import gzip
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
for _d in ("test/judges", "test/host", "test/proto_model"):
    _p = os.path.join(REPO, _d)
    if _p not in sys.path:
        sys.path.append(_p)
import vcd1  # noqa: E402

SIGROK_TIMEOUT_S = 900
LINE = re.compile(r"(\d+)-(\d+) ([a-z0-9_]+)-1: (.*)")


def combine(srcs, fn):
    """change list of fn(*values) over the change lists srcs (each starts at time 0)"""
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


def line_view(pw, j):
    ext, oe, out = (pw.changes(f"uio_{x}_{j}") for x in ("in", "oe", "out"))
    ch = {"chip": combine([oe, out], lambda e, o: 1 if (e and not o) else 0), "ext": ext,
          "bus": combine([ext, oe, out], lambda i, e, o: 0 if (e and not o) else i),
          "drive1": combine([oe, out], lambda e, o: 1 if (e and o) else 0)}
    return vcd1.Wave(ch, pw.end_time)


def pulls(changes, end, level=1):
    """[(start, stop)] where the signal equals level (stop = end if it still does at the end)"""
    out, cur = [], None
    for t, v in changes:
        if v == level and cur is None:
            cur = t
        elif v != level and cur is not None:
            out.append((cur, t))
            cur = None
    if cur is not None:
        out.append((cur, end))
    return out


def value_at(changes, t):
    """value at time t (the last change at a time <= t)"""
    v = changes[0][1]
    for tc, vc in changes:
        if tc <= t:
            v = vc
        else:
            break
    return v


def level_over(changes, a, b):
    """the set of values a signal takes in [a, b]"""
    vals = {value_at(changes, a)}
    for tc, vc in changes:
        if a < tc <= b:
            vals.add(vc)
    return vals


# ---------------------------------------------------------------- sigrok (third party)
def cli(args):
    r = subprocess.run(["sigrok-cli"] + args, capture_output=True, text=True, timeout=SIGROK_TIMEOUT_S)
    if r.returncode != 0 or r.stderr.strip():
        raise RuntimeError(f"sigrok-cli {' '.join(args)}: rc={r.returncode} {r.stderr.strip()[:300]}")
    return r.stdout


def check_samplerate(vcd_path):
    m = re.search(r"^Samplerate: (\d+)$", cli(["-I", "vcd", "-i", str(vcd_path), "--show"]), re.M)
    if not m or int(m.group(1)) != 10**9:
        raise RuntimeError(f"samplerate of {vcd_path}: {m.group(1) if m else 'none'} (1 GHz expected)")


def run_ann(vcd_path, pd_args, ann):
    """the output lines of one sigrok-cli run (-A ann, sample numbers = ns at 1 GHz); sigrok-cli prints the decoder
    instance but no annotation class: the callers choose classes whose texts tell them apart"""
    check_samplerate(vcd_path)
    return cli(["-I", "vcd", "-i", str(vcd_path)] + pd_args + ["-A", ann, "--protocol-decoder-samplenum"]).splitlines()


def parse_lines(lines, cls_of):
    """lines -> rows (start_ns, end_ns, decoder, class, text) sorted by start; cls_of(decoder, text, lines) gives the
    class (None: an unexpected line, an error)"""
    rows = []
    for line in lines:
        if not line.strip():
            continue
        m = LINE.fullmatch(line.strip())
        if not m:
            raise RuntimeError(f"unexpected sigrok line: {line!r}")
        a, b, dec, x = int(m.group(1)), int(m.group(2)), m.group(3), m.group(4)
        rows.append([a, b, dec, None, x])
    for r in rows:
        r[3] = cls_of(r[2], r[4], r[0], rows)
        if r[3] is None:
            raise RuntimeError(f"sigrok line of no known class: {r}")
    return sorted((tuple(r) for r in rows), key=lambda r: (r[0], r[2], r[3]))


def tsv(rows):
    return "start_ns\tend_ns\tdecoder\tclass\ttext\n" + "".join(f"{a}\t{b}\t{d}\t{c}\t{t}\n" for a, b, d, c, t in rows)


def judge_vcd_text(waves, end):
    """the VCD sigrok reads (vcd1.to_vcd_text of {name: changes}), closed by the run's end time: sigrok's VCD input
    makes samples only up to the last timestamp (G-D SMBus, 2026-12-21)"""
    text = vcd1.to_vcd_text(vcd1.Wave(waves, end), module="judge")
    last = max([int(x[1:]) for x in text.splitlines() if x.startswith("#")] or [0])
    if end > last:
        text += f"#{end}\n"
    return text


# ---------------------------------------------------------------- host side
def rx_classify(words, fmt, classes):
    """classes: {name: needs_shift}; -> ([(name, value or None)], findings); exactly one class must match a word"""
    for k, sh in classes.items():
        if k not in fmt or not {"mask", "match"} <= set(fmt[k]) or (sh and "shift" not in fmt[k]):
            raise ValueError(f"rx_format needs {k} with mask, match{' and shift' if sh else ''}")
    recs, f = [], []
    for i, w in enumerate(words):
        hit = [k for k in classes if (w & fmt[k]["mask"]) == fmt[k]["match"]]
        if len(hit) != 1:
            f.append(f"RX word {i} 0x{w:04X} matches {hit or 'no class'} of rx_format")
            continue
        k = hit[0]
        recs.append((k, (w >> fmt[k]["shift"]) & 0xFF if classes[k] else None))
    return recs, f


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


def read_dump(d):
    p = os.path.join(d, "pins.vcd")
    if os.path.exists(p):
        return open(p).read()
    if os.path.exists(p + ".gz"):
        with gzip.open(p + ".gz", "rt") as f:
            return f.read()
    raise FileNotFoundError(f"no pins.vcd(.gz) in {d}")


def gc_line(key, proto, v, want, ok, fails, cols, info):
    first = next((cols[c][1][0] for c in fails if cols[c][1]), "")
    return (f"GC run={key} proto={proto} verdict={v} want={want} as_wanted={'yes' if ok else 'NO'} "
            f"fails={','.join(fails) or '-'} nominal_bit_ns={info.get('nominal_bit_ns')} "
            f"starts_ns={','.join(str(x) for x in info.get('starts_ns', [])) or '-'} "
            f"first_change_ns={info.get('first_change_ns')}" + (f" first={str(first)[:200]}" if first else ""))

#!/usr/bin/env python3
"""W11-JUDGE-D1 shared helpers (docs/plans/w11/judge-d1/PROFILE.md): change-list arithmetic on vcd1 waves, the
hygiene and verdict rules shared with the tier-C judges, the sigrok-cli call, the run-directory readers (copied from
test/judges/tc_c3/c3util.py, W11-JUDGE-C3), and the plan's tx_format (PROFILE 1.6): the bench builds a command's TX
FIFO words from the row through it. Standard library plus test/judges/vcd1.py."""
import gzip
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import vcd1  # noqa: E402

SIGROK_TIMEOUT_S = 900
CLK_NS = 25
FIRST_START_CYCLES = 2000      # peer time 0 = START + 2,000 cycles (PROFILE 1.1)
TOL = 1                        # ns: measuring tolerance on every bound (PROFILE 1.1)
MAX_WORDS = 80                 # TX FIFO words per command (PROFILE 1.6)
LAT = 100                      # the bench's patience per command, periods (PROFILE 1.5)
SPACE = 150                    # a spaced command is pushed this many periods after the previous pause (PROFILE 1.5)
FIRST_PUSH = 40                # the first command is pushed PU + 40 periods after peer time 0 (PROFILE 1.5)
NO_FIELD = "no field when the first command's words were due: nothing pushed, the run ended there (PROFILE 1.5)"
PUSH_PATIENCE = 4000           # periods the bench keeps offering a command's words (PROFILE 1.5)


def at(ch, t):
    """value at time t (changes at t included)"""
    v = ch[0][1]
    for tc, vc in ch:
        if tc <= t:
            v = vc
        else:
            break
    return v


def edges(ch, to):
    """times at which the signal changes to value `to` (after time 0)"""
    return [t for i, (t, v) in enumerate(ch) if i > 0 and v == to]


def quiet_findings(pw, oe_pads, uo_pads):
    """PROFILE 1.1: the named uo_out pads stay 0 and the named uio_oe pads stay 0 from edge 0 to the end"""
    f = []
    for name in [f"uo_out_{k}" for k in uo_pads] + [f"uio_oe_{j}" for j in oe_pads]:
        ch = pw.changes(name)
        bad = [t for t, v in ch if v != 0]
        if bad:
            f.append(f"{name} is 1 at {bad[0]} ns (must stay 0)")
    return f


def within(v, lo, hi):
    """lo <= v <= hi with the measuring tolerance on both bounds (None = no bound)"""
    return (lo is None or v >= lo - TOL) and (hi is None or v <= hi + TOL)


def per_str(ns, T):
    """a time in RF periods of T, for messages"""
    return f"{ns / T:.3f}".rstrip("0").rstrip(".")


# ---------------------------------------------------------------- hygiene, verdict (gd_smbus pattern)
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
        f.append(f"bench monitor not done: {peer.get('error')}")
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


def want_ok(v):
    return v == "pass" or (v.startswith("red:") and len(v) > 4)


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


# ---------------------------------------------------------------- the plan's tx_format (PROFILE 1.6)
PART_KEYS = {"f", "w", "shl", "mul", "add", "rev", "inv"}
DATA_FIELDS = ("d", "cnt", "k", "last", "left")


def _part_findings(p, where, fields):
    if not isinstance(p, dict):
        return [f"{where}: a part is an object"]
    if "c" in p:
        if set(p) != {"c"} or not isinstance(p["c"], int) or isinstance(p["c"], bool) or not 0 <= p["c"] <= 0xFFFF:
            return [f"{where}: constant part {p!r}"]
        return []
    if not set(p) <= PART_KEYS or "f" not in p or "w" not in p:
        return [f"{where}: part {p!r} (keys f, w, shl, mul, add, rev, inv)"]
    if p["f"] not in fields:
        return [f"{where}: field {p['f']!r}" + (" is for data words" if p["f"] in DATA_FIELDS else "")]
    for k in ("w", "shl", "mul", "add"):
        if k in p and (not isinstance(p[k], int) or isinstance(p[k], bool) or p[k] < 0):
            return [f"{where}: {k} = {p[k]!r}"]
    for k in ("rev", "inv"):
        if k in p and p[k] not in (0, 1):
            return [f"{where}: {k} = {p[k]!r}"]
    if not 1 <= p["w"] or p["w"] + p.get("shl", 0) > 16:
        return [f"{where}: w = {p['w']}, shl = {p.get('shl', 0)} (1 <= w, w + shl <= 16)"]
    return []


def _word_findings(w, where, fields):
    if not isinstance(w, list) or not w:
        return [f"{where}: a word is a non-empty list of parts"]
    return [x for p in w for x in _part_findings(p, where, fields)]


def fmt_findings(fmt, fields, srcs):
    """findings of a tx_format that is not well formed ([] = well formed); fields = the FIELD names of every word,
    srcs = the data sources the protocol has ('wire', and 'raw' for EM4305)"""
    if not isinstance(fmt, dict) or set(fmt) != {"head", "data", "tail"}:
        return ["tx_format needs exactly head, data, tail"]
    f = []
    for key in ("head", "tail"):
        if not isinstance(fmt[key], list):
            return [f"tx_format {key} is a list of words"]
        for i, w in enumerate(fmt[key]):
            f += _word_findings(w, f"{key}[{i}]", fields)
    d = fmt["data"]
    if d is not None:
        if (not isinstance(d, dict) or set(d) != {"src", "per_word", "word"} or d["src"] not in srcs
                or not isinstance(d["per_word"], int) or isinstance(d["per_word"], bool) or not 1 <= d["per_word"] <= 16):
            return f + [f"tx_format data is null or {{src: {'|'.join(srcs)}, per_word: 1..16, word: WORD}}"]
        f += _word_findings(d["word"], "data.word", tuple(fields) + DATA_FIELDS)
        for p in d["word"] if isinstance(d["word"], list) else []:
            if isinstance(p, dict) and p.get("f") == "d" and isinstance(p.get("w"), int) and p["w"] < d["per_word"]:
                f.append(f"data.word: field d has w = {p['w']}, per_word is {d['per_word']}")
    return f


def fmt_src(fmt):
    """'raw', 'wire' or None (no data words)"""
    d = fmt.get("data") if isinstance(fmt, dict) else None
    return d.get("src") if isinstance(d, dict) else None


def _word(parts, env):
    v = 0
    for p in parts:
        if "c" in p:
            v |= p["c"]
            continue
        w = p["w"]
        x = (env[p["f"]] * p.get("mul", 1) + p.get("add", 0)) & ((1 << w) - 1)
        if p.get("rev"):
            x = int(format(x, f"0{w}b")[::-1], 2)
        if p.get("inv"):
            x ^= (1 << w) - 1
        v |= x << p.get("shl", 0)
    return v & 0xFFFF


def tx_words(fmt, env, bits, fields, srcs):
    """the TX FIFO words of one command, in push order: head words, one data word per chunk of per_word bits of
    `bits` (the string of the format's src; the caller picks it), tail words. env: the FIELD values of every word
    (n and nw are set here). ValueError if the format is not well formed or gives more than MAX_WORDS words."""
    bad = fmt_findings(fmt, fields, srcs)
    if bad:
        raise ValueError(bad[0])
    d = fmt["data"]
    n = len(bits)
    pw = d["per_word"] if d is not None else 1
    chunks = (n + pw - 1) // pw if d is not None else 0
    env = dict(env, n=n, nw=chunks)
    out = [_word(w, env) for w in fmt["head"]]
    for j in range(chunks):
        c = bits[j * pw:(j + 1) * pw]
        v = 0
        for b in c:
            v = (v << 1) | b
        v <<= pw - len(c)
        out.append(_word(d["word"], dict(env, d=v, cnt=len(c), k=j, last=1 if j == chunks - 1 else 0,
                                         left=n - j * pw - len(c))))
    out += [_word(w, env) for w in fmt["tail"]]
    if len(out) > MAX_WORDS:
        raise ValueError(f"{len(out)} words for one command (at most {MAX_WORDS})")
    return out


# ---------------------------------------------------------------- the bench's time line (PROFILE 1.5)
def timeline(pu, lens, pauses, queued, tail):
    """periods from peer time 0: per command its push time (None = queued: right behind the previous command's
    words), planned start and planned end; the end of the run"""
    push, start, end = [], [], []
    for k, n in enumerate(lens):
        if k == 0:
            p, s = pu + FIRST_PUSH, pu + FIRST_PUSH + LAT
        elif queued[k]:
            p, s = None, end[k - 1] + pauses[k - 1] + LAT
        else:
            p = end[k - 1] + pauses[k - 1] + SPACE
            s = p + LAT
        push.append(p)
        start.append(s)
        end.append(s + n)
    return {"push": push, "start": start, "end": end, "run_end": end[-1] + tail, "pu": pu}

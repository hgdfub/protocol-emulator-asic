"""Rows of the SSI G-D list (docs/plans/w11/judge-ssi/lists/rows.json, PROFILE.md §3-§4): load, validate, the
master's schedule. Times in ns after edge 0 once the start mark S (s_ns) is added. Standard library only."""
import json

import ssiprofile as P

KEYS = {"what", "positions", "first_ns", "pause_ns", "end_ns"}


def _int(x, what):
    if isinstance(x, bool) or not isinstance(x, int):
        raise ValueError(f"{what}: {x!r} is not an integer")
    return x


def validate_row(rid, row):
    """raise ValueError unless the raw row (positions as hex strings) is one PROFILE §4 allows"""
    if not isinstance(row, dict) or set(row) != KEYS:
        raise ValueError(f"row {rid}: keys {sorted(row) if isinstance(row, dict) else row!r}, expected {sorted(KEYS)}")
    pos = row["positions"]
    if not isinstance(pos, list) or not pos:
        raise ValueError(f"row {rid}: positions must be a non-empty list")
    for p in pos:
        if not isinstance(p, str):
            raise ValueError(f"row {rid}: position {p!r} is not a hex string")
        v = int(p, 16)
        if not 0 <= v < (1 << P.N_BITS):
            raise ValueError(f"row {rid}: position {p} is not {P.N_BITS} bits")
    first = _int(row["first_ns"], f"row {rid} first_ns")
    if first < P.FIRST_MIN_NS or first % P.CLK_NS:
        raise ValueError(f"row {rid}: first_ns {first} must be >= {P.FIRST_MIN_NS} and a multiple of {P.CLK_NS}")
    pause = row["pause_ns"]
    if len(pos) == 1:
        if pause is not None:
            raise ValueError(f"row {rid}: one frame, pause_ns must be null")
    else:
        pause = _int(pause, f"row {rid} pause_ns")
        if pause < P.TP_MIN_NS or pause % P.CLK_NS:
            raise ValueError(f"row {rid}: pause_ns {pause} must be >= {P.TP_MIN_NS} and a multiple of {P.CLK_NS}")
    end = _int(row["end_ns"], f"row {rid} end_ns")
    last_r = _frames_raw(first, len(pos), pause or 0)[-1][1][-1]
    if end < last_r + P.END_MIN_NS:
        raise ValueError(f"row {rid}: end_ns {end} is before the last R25 ({last_r}) + {P.END_MIN_NS}")


def load(path):
    with open(path) as f:
        d = json.load(f)
    if d.get("format") != "gd-ssi-rows/1" or not isinstance(d.get("rows"), dict):
        raise ValueError(f"{path}: not a gd-ssi-rows/1 file")
    out = {}
    for rid, row in d["rows"].items():
        validate_row(rid, row)
        r = dict(row)
        r["positions"] = [int(p, 16) for p in row["positions"]]
        out[rid] = r
    return out


def _frames_raw(first, n, pause):
    out, f1 = [], first
    for _ in range(n):
        F = [f1 + k * P.T_NS for k in range(P.EDGES)]
        R = [f + P.HALF_NS for f in F]
        out.append((F, R))
        f1 = R[-1] + pause
    return out


def frames(row, s_ns):
    """[{"F": [F1..F25], "R": [R1..R25], "pos": p}] in ns after edge 0"""
    raw = _frames_raw(s_ns + row["first_ns"], len(row["positions"]), row["pause_ns"] or 0)
    return [{"F": F, "R": R, "pos": p} for (F, R), p in zip(raw, row["positions"])]


def clock_changes(row, s_ns):
    """the CLOCK line the master drives: high from 0, then every frame's 25 falls and rises"""
    ch = [(0, 1)]
    for fr in frames(row, s_ns):
        for f, r in zip(fr["F"], fr["R"]):
            ch += [(f, 0), (r, 1)]
    return ch


def expected_words(row):
    return [P.word(p) for p in row["positions"]]

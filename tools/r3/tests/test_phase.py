#!/usr/bin/env python3
"""W7-A5 tests of tools/r3/phase.py (K3-15 table on the RTL; DESIGN.md §7, contract in docs/plans/w7-a5/README.md).
Written before phase.py. Synthetic run directories for one family at P = 4 (offsets o' = -3 .. 6): one vpin edge
train sampled as the RTL bench samples it (an edge at time t is seen from cycle floor(t / P) + 1), V = the pins two
cycles later, the pad uo[0] = V one cycle later, PCs constant; replay lines as ditto_rtl_cli prints them.

usage: python3 -I tools/r3/tests/test_phase.py     (PHASE_IMPL=<path> tests another implementation)
Last line 'PHASETEST SUMMARY ok=N fail=M'; exit 0 iff M = 0."""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
IMPL = os.environ.get("PHASE_IMPL", os.path.join(HERE, "..", "phase.py"))
P = 4
EDGES = [(100 + 10 * i) * P for i in range(6)]          # edge times (ns) at o' = 0; values alternate 1, 0, 1, ...
N = 200
R = 5
ok = fail = 0


def case(name, cond, info=""):
    global ok, fail
    if cond:
        ok += 1
        print(f"PHASETEST ok {name}")
    else:
        fail += 1
        print(f"PHASETEST FAIL {name}: {info}")


def series(op, extra=0, glitch=None):
    """per-cycle vpin 0 value of the run at offset op (extra: added cycles on the last edge only)"""
    seen = [(t + op) // P + 1 + (extra if i == len(EDGES) - 1 else 0) for i, t in enumerate(EDGES)]
    vals = []
    for n in range(N):
        k = sum(1 for c in seen if c <= n)
        vals.append(k % 2)
    if glitch is not None:
        vals[glitch] ^= 1
    return vals


def write_run(root, fam, op, extra=0, qglitch=None):
    d = os.path.join(root, "rec", f"{fam}-p{P}", f"o{op}", spec_of(fam))
    os.makedirs(d, exist_ok=True)
    vp = series(op, extra)
    v = [0, 0] + vp[:-2]
    uo = [0] + v[:-1]
    if qglitch is not None:
        uo[qglitch] ^= 1
    import gzip
    with gzip.open(os.path.join(d, "pins.txt.gz"), "wt") as f:
        f.write(f"# W6-C5 pin log: n ui uio uo uioo uioe rstn (hex), change-only; period {P} ns\n")
        prev = None
        for n in range(N):
            row = (0x40 | vp[n], 0, uo[n], 0, 0, 1 if n >= 3 else 0)
            if row != prev:
                f.write(f"{n} {row[0]:02x} {row[1]:02x} {row[2]:02x} {row[3]:02x} {row[4]:02x} {row[5]:x}\n")
            prev = row
        f.write(f"end {N}\n")
    with gzip.open(os.path.join(d, "probe.txt.gz"), "wt") as f:
        f.write("# W6-C5 probe log: n name=value (hex) change-only; K n chip_cycle every 1024 cycles\n")
        f.write("0 v=xxxx\n0 p0=xx p1=xx p2=xx\nK 0 xxxxxxxx\n1 p0=00 p1=00 p2=00\n")
        prev = None
        for n in range(1, N):
            if v[n] != prev:
                f.write(f"{n} v={v[n]:04x}\n")
            prev = v[n]
        f.write(f"K {N - 1} {N - 1 - R:08x}\nend {N}\n")      # as the bench's probe log ends (phase job w7a5-phase-20261215073119)
    with gzip.open(os.path.join(d, "refpads.txt.gz"), "wt") as f:
        f.write(f"refpads 1 R={R}\n")
        prev = None
        for n in range(R, N):
            if uo[n] != prev:
                f.write(f"{n - R} {uo[n]:06x}\n")
            prev = uo[n]
        f.write(f"end {N - R}\n")


def spec_of(fam):
    return fam + ("" if P == 20 else f"-p{P}")


def replay_line(mm, op, fam="fx"):
    """a ditto_rtl_cli replay line for the tape of run o' = op (the tape path as the phase runner gives it; W7-A5F)"""
    st = "PASS" if mm == 0 else "MISMATCH"
    tape = f"/work/phasetest/src/out/a3/ph/rec/{fam}-p{P}/o{op}/{spec_of(fam)}/tape.words"
    return (f"R1REPLAY RESULT {st} tape={tape} standin=good id=0x443C9DAA cycles={N - R} checkpoints=2/2 "
            f"padcycles={N - R} padmismatch={mm} ovf=0 close=RECCLOSE wk=4,1 family=default judge=self-model\n")


def build(root, fam="fx", bad=None):
    bad = bad or {}
    for op in range(-(P - 1), 2 * P - 1):
        if bad.get("missing") == op:
            continue
        write_run(root, fam, op, extra=bad.get("extra", {}).get(op, 0), qglitch=bad.get("qglitch", {}).get(op))
    rd = os.path.join(root, "replay", f"{fam}-p{P}")
    os.makedirs(rd, exist_ok=True)
    for o in range(P):
        with open(os.path.join(rd, f"self-o{o}.out"), "w") as f:
            f.write(replay_line(bad.get("selfmm", {}).get(o, 0), o, fam))
    for o in (0, P // 2):
        for phi in range(-(P - 1), P):
            sh = (o - phi) // P
            with open(os.path.join(rd, f"slice-o{o}-phi{phi}.out"), "w") as f:
                f.write(replay_line(0 if sh == 0 else 7, o - phi, fam))


def run(root):
    out = os.path.join(root, "table.txt")
    p = subprocess.run([sys.executable, "-I", IMPL, "--ph", root, "--out", out], capture_output=True, text=True,
                       timeout=600)
    last = p.stdout.strip().splitlines()[-1] if p.stdout.strip() else ""
    tab = open(out).read() if os.path.exists(out) else ""
    return p.returncode, last, tab, p.stdout + p.stderr


def kv(line):
    return dict(t.split("=", 1) for t in line.split() if "=" in t)


def regz(path, fn):
    """rewrite the gzip text file at path through fn(text) -> text"""
    import gzip
    with gzip.open(path, "rt") as f:
        t = f.read()
    with gzip.open(path, "wt") as f:
        f.write(fn(t))


def edit_line(k, fn):
    """text -> text with the k-th data line (not a header, not 'end') replaced by fn(fields) (None: line deleted)"""
    def go(t):
        out, i = [], 0
        for ln in t.splitlines():
            f = ln.split()
            if f and f[0].isdigit():
                if i == k:
                    i += 1
                    r = fn(f)
                    if r is not None:
                        out.append(r)
                    continue
                i += 1
            out.append(ln)
        return "\n".join(out) + "\n"
    return go


def a5f(tmp, cells):
    """W7-A5F cases (added 2026-12-15, committed red before the fix): the blind cases of docs/plans/w7-a5e/ that found
    a gap, rebuilt on the synthetic family. Runs o' = 0..3 are one sampling bin here: identical pin and probe logs."""
    rp1 = lambda root: os.path.join(root, "rec", f"fx-p{P}", "o1", spec_of("fx"), "refpads.txt.gz")
    # P15, F01, F02, F05: a value-only change of run o'=1's refpads; F03: a change line deleted; F04: moved 2 cycles
    for nm, fn in (("value", edit_line(1, lambda f: f"{f[0]} {int(f[1], 16) ^ 0x100:06x}")),
                   ("value-c0", edit_line(0, lambda f: f"{f[0]} {int(f[1], 16) ^ 0x10000:06x}")),
                   ("deleted", edit_line(1, lambda f: None)),
                   ("moved", edit_line(1, lambda f: f"{int(f[0]) + 2} {f[1]}"))):
        b = os.path.join(tmp, f"dup-refpads-{nm}")
        build(b)
        regz(rp1(b), fn)
        rc, last, tab, raw = run(b)
        k = kv(last)
        case(f"dup-refpads-{nm}-red", rc == 1 and k.get("nomove_diff", "0") != "0"
             and k.get("runs_distinct") == f"fx-p{P}:4" and "Traceback" not in raw, f"rc={rc} {last!r}")
    # P16: a slice replay MISMATCH padmismatch=1 in a cell where no edge moved (o=0, phi=-1: analyser o'=1)
    b = os.path.join(tmp, "slice-nomove-mm")
    build(b)
    with open(os.path.join(b, "replay", f"fx-p{P}", "slice-o0-phi-1.out"), "w") as f:
        f.write(replay_line(1, 1))
    rc, last, tab, raw = run(b)
    k = kv(last)
    case("slice-nomove-mismatch-red", rc == 1 and k.get("nomove_diff", "0") != "0"
         and k.get("slice_replay") == f"{2 * (2 * P - 1) - 1}/{2 * (2 * P - 1)}", f"rc={rc} {last!r}")
    # a slice replay that sees no pad mismatch in a cell whose refpads differ (o=0, phi=+1: analyser o'=-1, pads=6)
    b = os.path.join(tmp, "slice-moved-pass")
    build(b)
    with open(os.path.join(b, "replay", f"fx-p{P}", "slice-o0-phi1.out"), "w") as f:
        f.write(replay_line(0, -1))
    rc, last, tab, raw = run(b)
    k = kv(last)
    case("slice-moved-nomismatch-red", rc == 1 and k.get("slice_replay") == f"{2 * (2 * P - 1) - 1}/{2 * (2 * P - 1)}",
         f"rc={rc} {last!r}")
    # P19: a truncated pins.txt.gz is a clean input error (no traceback), the run counted missing
    b = os.path.join(tmp, "trunc-pins")
    build(b)
    pp = os.path.join(b, "rec", f"fx-p{P}", "o6", spec_of("fx"), "pins.txt.gz")
    data = open(pp, "rb").read()
    with open(pp, "wb") as f:
        f.write(data[:len(data) // 2])
    rc, last, tab, raw = run(b)
    k = kv(last)
    case("truncated-pins-input", rc == 1 and "Traceback" not in raw and last.startswith("PHASE SUMMARY ")
         and k.get("missing") == "1" and any(" INPUT o'=6: " in ln for ln in tab.splitlines()), f"rc={rc} {last!r} {raw[-300:]!r}")
    # a malformed probe line (cycle not a number): the same input error, not a whole-family failure
    b = os.path.join(tmp, "bad-probe")
    build(b)
    regz(os.path.join(b, "rec", f"fx-p{P}", "o5", spec_of("fx"), "probe.txt.gz"), lambda t: t.replace("\n1 p0=", "\n1x p0=", 1))
    rc, last, tab, raw = run(b)
    k = kv(last)
    case("malformed-probe-input", rc == 1 and "Traceback" not in raw and k.get("families") == "1"
         and k.get("missing") == "1" and any(" INPUT o'=5: " in ln for ln in tab.splitlines()), f"rc={rc} {last!r}")
    # B08: self-o3.out holding self-o2.out's text (another run's tape); a slice file holding another cell's text
    b = os.path.join(tmp, "self-swapped")
    build(b)
    rd = os.path.join(b, "replay", f"fx-p{P}")
    with open(os.path.join(rd, "self-o3.out"), "w") as f:
        f.write(open(os.path.join(rd, "self-o2.out")).read())
    rc, last, tab, raw = run(b)
    k = kv(last)
    case("self-replay-other-run-red", rc == 1 and k.get("self_replay") == f"{P - 1}/{P}", f"rc={rc} {last!r}")
    b = os.path.join(tmp, "slice-swapped")
    build(b)
    rd = os.path.join(b, "replay", f"fx-p{P}")
    with open(os.path.join(rd, "slice-o0-phi0.out"), "w") as f:
        f.write(open(os.path.join(rd, "slice-o0-phi-1.out")).read())
    rc, last, tab, raw = run(b)
    k = kv(last)
    case("slice-replay-other-run-red", rc == 1 and k.get("slice_replay") == f"{2 * (2 * P - 1) - 1}/{2 * (2 * P - 1)}",
         f"rc={rc} {last!r}")
    # control: a tape.words in every run, equal within a bin, changes nothing; one differing tape makes its run distinct
    b = os.path.join(tmp, "tapes")
    build(b)
    for op in range(-(P - 1), 2 * P - 1):
        with open(os.path.join(b, "rec", f"fx-p{P}", f"o{op}", spec_of("fx"), "tape.words"), "w") as f:
            f.write(f"tape of bin {op // P}\n" if op != 2 else "a tape of its own\n")
    rc, last, tab, raw = run(b)
    k = kv(last)
    case("tape-in-key", rc == 0 and k.get("cells") == str(cells) and k.get("runs_distinct") == f"fx-p{P}:4",
         f"rc={rc} {last!r}")


def main():
    cells = P * (2 * P - 1)
    with tempfile.TemporaryDirectory(prefix="phasetest-") as tmp:
        g = os.path.join(tmp, "good")
        build(g)
        rc, last, tab, raw = run(g)
        k = kv(last)
        case("good-green", rc == 0 and last.startswith("PHASE SUMMARY ") and k.get("families") == "1"
             and k.get("cells") == str(cells) and k.get("as_predicted") == str(cells) and k.get("maxshift") == "1"
             and k.get("nomove_diff") == "0" and k.get("self_replay") == f"{P}/{P}",
             f"rc={rc} {last!r} {raw[-300:]!r}")
        # o = 0, phi = +1: every edge one cycle early in the analyser (6 edges -1); V 6 cycles, pads 6 cycles
        row = [ln for ln in tab.splitlines() if ln.startswith("fx p4 phi=+1 ")]
        case("cell-o0-phi+1", len(row) == 1 and "o=0: edges=6x-1 V=6 Q=6 pads=6 replay=7" in row[0],
             f"{row!r}")
        row = [ln for ln in tab.splitlines() if ln.startswith("fx p4 phi=0 ")]
        case("cell-phi0", len(row) == 1 and "o=0: edges=0 V=0 Q=0 pads=0 replay=0" in row[0]
             and f"o={P // 2}: edges=0 V=0 Q=0 pads=0 replay=0" in row[0] and "moved=0/4" in row[0], f"{row!r}")
        # o = P/2 = 2, phi = -2: o' = 4 -> +1; phi = -1: o' = 3 -> 0
        row = [ln for ln in tab.splitlines() if ln.startswith("fx p4 phi=-2 ")]
        case("cell-o2-phi-2", len(row) == 1 and "o=2: edges=6x+1 V=6" in row[0] and "moved=2/4" in row[0], f"{row!r}")
        row = [ln for ln in tab.splitlines() if ln.startswith("fx p4 phi=-1 ")]
        case("cell-o2-phi-1", len(row) == 1 and "o=2: edges=0 V=0" in row[0] and "moved=1/4" in row[0], f"{row!r}")
        b = os.path.join(tmp, "shift2")
        build(b, bad={"extra": {6: 1}})               # o' = 6: last edge two cycles late
        rc, last, tab, raw = run(b)
        k = kv(last)
        case("shift2-red", rc == 1 and k.get("maxshift") == "2" and int(k.get("as_predicted", cells)) < cells,
             f"rc={rc} {last!r}")
        b = os.path.join(tmp, "missing")
        build(b, bad={"missing": -2})
        rc, last, tab, raw = run(b)
        case("missing-red", rc == 1, f"rc={rc} {last!r}")
        b = os.path.join(tmp, "qglitch")
        build(b, bad={"qglitch": {1: 150}})          # o' = 1 (same bin as o' = 0): a pad differs without an edge move
        rc, last, tab, raw = run(b)
        k = kv(last)
        case("nomove-diff-red", rc == 1 and k.get("nomove_diff", "0") != "0", f"rc={rc} {last!r}")
        b = os.path.join(tmp, "selfmm")
        build(b, bad={"selfmm": {3: 2}})
        rc, last, tab, raw = run(b)
        k = kv(last)
        case("self-replay-red", rc == 1 and k.get("self_replay") == f"{P - 1}/{P}", f"rc={rc} {last!r}")
        e = os.path.join(tmp, "empty")
        os.makedirs(os.path.join(e, "rec"))
        rc, last, tab, raw = run(e)
        case("empty-red", rc == 1, f"rc={rc} {last!r}")
        a5f(tmp, cells)
    print(f"PHASETEST SUMMARY ok={ok} fail={fail}")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

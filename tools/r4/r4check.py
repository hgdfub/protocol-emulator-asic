#!/usr/bin/env python3
"""W11-R4 checks on run directories (identity with the frozen result, identity of null controls, the expectations
of the named controls, the table of a run list). Reads files only.

  r4check.py frozen  NEWDIR OLDDIR            the frozen flow's rerun against the frozen fault-free result of the row
  r4check.py same    RUNDIR REFDIR            a run that must be identical to the reference (reference against the
                                              rerun of the frozen flow; a null control against the reference)
  r4check.py controls --runs FILE --dir DIR   every line of the control list against its 'expect' column
  r4check.py table   --runs FILE --dir DIR [--flops flops.tsv]    one line per run, counts per class and region
  r4check.py runlist --selected FILE --out FILE   the selection of tools/r4/select.py as a run list: per row the
                                              reference run, sites <row>-s01.. (expect '-'), reserves <row>-r1..

Run list (TSV, '#' comments): name row mode site cycle expect note
  mode   off | null | flip;  site = flip-flop index of candidates/flops.tsv or '-';  cycle = bench cycle or '-'
  expect (controls)  reference      identical to the rerun of the frozen flow (checked by the runner with 'same')
                     identical      a null control: identical to the reference in every compared output, class MASKED
                     caught         a positive control: class CAUGHT-TAPE, CAUGHT-PADS or CAUGHT-JUDGE
                     hold:NULLRUN   persistence, hold register: against the null run NULLRUN of the same flip-flop and
                                    cycle, the Q net is inverted in cycle N and the STATE is inverted in every cycle
                                    N+1..N+12
                     pipe:NULLRUN   persistence, pipeline register: the Q net is inverted in cycle N and the state
                                    equals the null run's in every cycle N+1..N+12
                     -              no expectation (a seeded run)
                     reserve        a seeded reserve: run only in place of a seeded run of its row without a result
DIR/<name>/ holds the run's files (r4/class.json, r4/facts.json, r4inj.txt, pins.txt.gz, ...).
Lines 'R4CHECK ok|RED <name> <expect>: ...', last 'R4CHECK SUMMARY ok=N red=M'; exit 0 only when red = 0."""
import argparse
import gzip
import hashlib
import json
import os
import re
import sys

CAUGHT = ("CAUGHT-TAPE", "CAUGHT-PADS", "CAUGHT-JUDGE")
CLASSES = ("MASKED", "LATENT", "CAUGHT-TAPE", "CAUGHT-PADS", "CAUGHT-JUDGE", "SILENT")
RESULT_SKIP = ("wall_s",)                 # result.json: the host driver's wall-clock seconds


def find(d, name):
    for p in (os.path.join(d, name), os.path.join(d, name + ".gz")):
        if os.path.isfile(p):
            return p
    return None


def data(d, name):
    p = find(d, name)
    if p is None:
        return None
    with (gzip.open(p, "rb") if p.endswith(".gz") else open(p, "rb")) as f:
        return f.read()


def sha(b):
    return "none" if b is None else hashlib.sha256(b).hexdigest()[:16]


def jload(d, name):
    b = data(d, name)
    try:
        return None if b is None else json.loads(b)
    except ValueError:
        return None


def gc_line(d):
    b = data(d, "judge.log")
    g = [l for l in (b or b"").decode(errors="replace").splitlines() if l.startswith("GC run=")]
    return g[-1] if g else None


def r1_line(text):
    g = [l for l in (text or b"").decode(errors="replace").splitlines() if l.startswith("R1REPLAY RESULT")]
    return re.sub(r" tape=\S+", "", g[-1]) if g else None


def result_cmp(a, b):
    """keys of result.json that differ, the wall-clock key apart"""
    if a is None or b is None:
        return ["missing"]
    return sorted(k for k in set(a) | set(b) if k not in RESULT_SKIP and a.get(k) != b.get(k))


def read_runs(path):
    out = []
    for l in open(path):
        if l.startswith("#") or not l.strip():
            continue
        p = l.rstrip("\n").split("\t")
        if len(p) < 6:
            raise SystemExit(f"{path}: a line with {len(p)} columns: {l!r}")
        out.append({"name": p[0], "row": p[1], "mode": p[2], "site": p[3], "cyc": p[4], "expect": p[5],
                    "note": p[6] if len(p) > 6 else ""})
    if len({r["name"] for r in out}) != len(out):
        raise SystemExit(f"{path}: run names are not unique")
    return out


def cmp_frozen(new, old):
    """-> (same, text)"""
    parts = []
    for name, what in (("pins.txt", "pads-per-cycle"), ("glrec/tape.words", "tape-words"), ("host-frames.json", "host-frames"),
                       ("glrec/refpads.txt", "pad-reference")):
        a, b = data(new, name), data(old, name)
        parts.append((what, a is not None and a == b, f"{sha(a)}/{sha(b)}"))
    d = result_cmp(jload(new, "result.json"), jload(old, "result.json"))
    parts.append(("result.json", not d, "differing keys " + ",".join(d) if d else f"all keys but {','.join(RESULT_SKIP)}"))
    a, b = gc_line(new), gc_line(old)
    parts.append(("judge", a is not None and a == b, (a or "none")[:120]))
    a, b = r1_line(data(new, "glrec/replay.out")), r1_line(data(old, "glrec/replay.out"))
    parts.append(("replay", a is not None and a == b and a.startswith("R1REPLAY RESULT PASS"), (a or "none")[:200]))
    same = all(p[1] for p in parts)
    return same, " ".join(f"{w}={'same' if ok else 'DIFFERS'}({t})" for w, ok, t in parts)


def cmp_same(run, ref, state=True):
    """a run that must be identical to the reference -> (same, text)"""
    parts = []
    for name, what in (("pins.txt", "pads-per-cycle"), ("host-frames.json", "host-frames")) + \
            ((("r4state.txt", "end-state"),) if state else ()):
        a, b = data(run, name), data(ref, name)
        parts.append((what, a is not None and a == b, f"{sha(a)}"))
    a, b = data(run, "r4/tape.words"), data(ref, "r4/tape.words") or data(ref, "glrec/tape.words")
    parts.append(("tape-words", a is not None and a == b, sha(a)))
    d = result_cmp(jload(run, "result.json"), jload(ref, "result.json"))
    parts.append(("result.json", not d, "differing keys " + ",".join(d) if d else "same"))
    a, b = gc_line(run), gc_line(ref)
    parts.append(("judge", a is not None and a == b, (a or "none")[-60:]))
    same = all(p[1] for p in parts)
    return same, " ".join(f"{w}={'same' if ok else 'DIFFERS'}({t})" for w, ok, t in parts)


def trace(d):
    """{cycle: (q, iq)} of the injector's R4TR lines"""
    out = {}
    for l in (data(d, "r4inj.txt") or b"").decode(errors="replace").splitlines():
        if l.startswith("R4TR "):
            kv = dict(x.split("=", 1) for x in l.split()[1:])
            out[int(kv["c"])] = (kv["q"], kv["iq"])
    return out


INV = {"0": "1", "1": "0"}


def persistence(kind, run, null, n):
    a, b = trace(run), trace(null)
    need = range(n - 2, n + 13)
    if any(c not in a or c not in b for c in need):
        return False, f"trace lines missing (run {len(a)}, null {len(b)}, cycles {n - 2}..{n + 12} wanted)"
    pre = all(a[c] == b[c] for c in (n - 2, n - 1))
    at = a[n][0] == INV.get(b[n][0]) and a[n][1] == b[n][1]
    if kind == "hold":
        after = all(a[c][1] == INV.get(b[c][1]) and a[c][0] == a[c][1] for c in range(n + 1, n + 13))
    else:
        after = all(a[c] == b[c] for c in range(n + 1, n + 13))
    text = (f"before={'same' if pre else 'DIFFERS'} cycle {n}: q {a[n][0]} (null {b[n][0]}) state {a[n][1]} (null {b[n][1]}); "
            f"cycles {n + 1}..{n + 12}: state " + "".join(a[c][1] for c in range(n + 1, n + 13)) + " (null "
            + "".join(b[c][1] for c in range(n + 1, n + 13)) + ")")
    return pre and at and after, text


def controls(runs, d):
    ok = red = 0
    by = {r["name"]: r for r in runs}

    def say(good, r, text):
        nonlocal ok, red
        ok, red = ok + (1 if good else 0), red + (0 if good else 1)
        print(f"R4CHECK {'ok ' if good else 'RED'} {r['name']} {r['expect']}: {text}")

    refs = {r["row"]: r["name"] for r in runs if r["expect"] == "reference"}
    for r in runs:
        rd = os.path.join(d, r["name"])
        c = jload(rd, "r4/class.json")
        cls = (c or {}).get("class")
        e = r["expect"]
        if e == "reference":
            say(c is not None and cls == "MASKED", r, f"class {cls} against itself")
        elif e == "identical":
            ref = refs.get(r["row"])
            same, text = cmp_same(rd, os.path.join(d, ref)) if ref else (False, "no reference run of the row in the list")
            good = same and cls == "MASKED" and bool(c) and c.get("inj_ok") and not any(
                (c["truth"].get(k) for k in ("pads", "host_read", "tape", "state")))
            say(good, r, f"class {cls} inj {(c or {}).get('inj')} | {text}")
        elif e == "caught":
            good = cls in CAUGHT and bool(c.get("inj_ok"))
            say(good, r, f"class {cls}{'(' + c['sub'] + ')' if c and c.get('sub') else ''} "
                         f"a={(c or {}).get('a', {}).get('why')} b={(c or {}).get('b', {}).get('why')} "
                         f"latency={(c or {}).get('latency')}"[:600])
        elif e.startswith(("hold:", "pipe:")):
            kind, nul = e.split(":", 1)
            if nul not in by or by[nul]["site"] != r["site"] or by[nul]["cyc"] != r["cyc"] or by[nul]["mode"] != "null":
                say(False, r, f"{nul} is not a null run of the same flip-flop and cycle")
                continue
            good, text = persistence(kind, rd, os.path.join(d, nul), int(r["cyc"]))
            say(good and bool(c) and bool(c.get("inj_ok")), r, f"class {cls} | {text}")
        elif e in ("-", "reserve"):
            continue
        else:
            say(False, r, "unknown expectation")
    print(f"R4CHECK SUMMARY ok={ok} red={red}")
    return 0 if red == 0 else 1


def table(runs, d, flops_path):
    region = {}
    if flops_path:
        for l in open(flops_path):
            if not l.startswith("#"):
                p = l.rstrip("\n").split("\t")
                region[p[0]] = (p[1], p[4], p[6])
    counts, per_region, n = {}, {}, 0
    print("# name\trow\tmode\tsite\tinstance\tregion\tsource\tcycle\tclass\tsub\ttruth pads/host/tape/state\ta\tb\tc\td flag/read\t"
          "latency tape\tlatency pads\tfirst pad diff\tX")
    for r in runs:
        c = jload(os.path.join(d, r["name"]), "r4/class.json")
        inst, reg, src = region.get(r["site"], ("-", "-", "-"))
        if c is None:
            what = "RESERVE-NOT-RUN" if r["expect"] == "reserve" else "NO-RESULT"
            print(f"{r['name']}\t{r['row']}\t{r['mode']}\t{r['site']}\t{inst}\t{reg}\t{src}\t{r['cyc']}\t{what}")
            counts[what] = counts.get(what, 0) + 1
            continue
        t, lat = c["truth"], c["latency"]
        g = lambda x: "na" if x is None else ("red" if x else "green")  # noqa: E731
        print("\t".join(str(x) for x in (
            r["name"], r["row"], r["mode"], r["site"], inst, reg, src, r["cyc"], c["class"], c.get("sub") or "-",
            f"{int(bool(t['pads']))}/{int(bool(t['host_read']))}/{int(bool(t['tape']))}/"
            f"{'na' if t['state'] is None else int(t['state'])}", g(c["a"]["red"]), g(c["b"]["red"]), g(c["c"]["red"]),
            f"{g(c['d']['flag_red'])}/{g(c['d']['read_red'])}", lat.get("tape", "-"), lat.get("pads", "-"),
            lat.get("truth_pads", "-"), c.get("x", "-"))))
        counts[c["class"]] = counts.get(c["class"], 0) + 1
        per_region.setdefault(reg, {}).setdefault(c["class"], 0)
        per_region[reg][c["class"]] += 1
        n += 1
    order = list(CLASSES) + sorted(k for k in counts if k not in CLASSES)
    print("R4TABLE runs=" + str(len(runs)) + " " + " ".join(f"{k}={counts.get(k, 0)}" for k in order))
    for reg in sorted(per_region):
        print(f"R4TABLE region {reg}: " + " ".join(f"{k}={per_region[reg].get(k, 0)}" for k in order if per_region[reg].get(k)))
    return 0


def runlist(selected, out):
    """the selection (tools/r4/select.py output) as a run list: per row its reference, its sites, its reserves"""
    head, rows = [], []
    for l in open(selected):
        if l.startswith("#"):
            head.append(l.rstrip("\n"))
        elif l.strip():
            rows.append(l.rstrip("\n").split("\t"))
    order = []
    for r in rows:
        if r[0] not in order:
            order.append(r[0])
    with open(out, "w") as f:
        f.write(f"# W11-R4 run list made by tools/r4/r4check.py runlist from {os.path.basename(selected)} "
                f"(sha256 {hashlib.sha256(open(selected, 'rb').read()).hexdigest()})\n")
        for h in head:
            f.write("# | " + h.lstrip("# ") + "\n")
        f.write("# name\trow\tmode\tsite\tcycle\texpect\tnote\n")
        for row in order:
            f.write(f"{row}-ref\t{row}\toff\t-\t-\treference\tthe reference of row {row}\n")
            for r in rows:
                if r[0] != row:
                    continue
                role, n = r[1], int(r[2])
                if role not in ("site", "reserve"):
                    raise SystemExit(f"{selected}: role {role!r}")
                name = f"{row}-s{n:02d}" if role == "site" else f"{row}-r{n}"
                f.write(f"{name}\t{row}\tflip\t{r[5]}\t{r[8]}\t{'-' if role == 'site' else 'reserve'}\t"
                        f"{role} {n}: {r[6]} ({r[7]}), tape cycle {r[9]}, draw {r[3]}\n")
    print(f"R4RUNLIST rows={len(order)} sites={sum(1 for r in rows if r[1] == 'site')} "
          f"reserves={sum(1 for r in rows if r[1] == 'reserve')} out={out}")
    return 0


def main(argv):
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("frozen"); p.add_argument("new"); p.add_argument("old")
    p = sp.add_parser("same"); p.add_argument("run"); p.add_argument("ref"); p.add_argument("--no-state", action="store_true")
    p = sp.add_parser("controls"); p.add_argument("--runs", required=True); p.add_argument("--dir", required=True)
    p = sp.add_parser("table"); p.add_argument("--runs", required=True); p.add_argument("--dir", required=True)
    p.add_argument("--flops")
    p = sp.add_parser("runlist"); p.add_argument("--selected", required=True); p.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "runlist":
        return runlist(a.selected, a.out)
    if a.cmd == "frozen":
        same, text = cmp_frozen(a.new, a.old)
        print(f"R4FROZEN {os.path.basename(os.path.normpath(a.new))} same={'yes' if same else 'NO'} {text}")
        return 0 if same else 1
    if a.cmd == "same":
        same, text = cmp_same(a.run, a.ref, state=not a.no_state)
        print(f"R4SAME {os.path.basename(os.path.normpath(a.run))} same={'yes' if same else 'NO'} {text}")
        return 0 if same else 1
    if a.cmd == "controls":
        return controls(read_runs(a.runs), a.dir)
    return table(read_runs(a.runs), a.dir, a.flops)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

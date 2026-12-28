#!/usr/bin/env python3
"""Tests of tools/r4/select.py (W11-R4). Standard library only; run under tools/hostguard:
  tools/hostguard/hostguard.sh /usr/bin/python3 -I tools/r4/tests/test_select.py
Last line 'R4SELTEST SUMMARY pass=N fail=M'; exit 0 only when fail = 0. The expected values are computed here from
the written rule (PLAN.md section 4) with hashlib alone, not by calling the tool's own functions."""
import ast
import hashlib
import importlib.util
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "..", "select.py")
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
PY = [sys.executable, "-I"]
res = []


def check(name, ok, why=""):
    res.append(ok)
    print(f"R4SELTEST {'ok ' if ok else 'BAD'} {name}" + (f": {why}" if why and not ok else ""))


def load():
    spec = importlib.util.spec_from_file_location("r4select", TOOL)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def mkcand(d, nflops, rows):
    """a candidate directory: nflops flip-flops, rows = [(id, key, R, e)]"""
    with open(os.path.join(d, "flops.tsv"), "w") as f:
        f.write("# test\n# index\tinstance\tcell\tq_net\tregion\thow\tsource\n")
        for i in range(nflops):
            f.write(f"{i}\t_{i:05d}_\tsg13cmos5l_dfrbpq_1\t\\core.r[{i}]\t{'core0' if i % 2 else 'pads'}\tdirect\tr[{i}]\n")
    with open(os.path.join(d, "rows.tsv"), "w") as f:
        f.write("# id\tkey\tcycles_file\n")
        for rid, key, R, e in rows:
            f.write(f"{rid}\t{key}\tcycles-{rid}.tsv\n")
            with open(os.path.join(d, f"cycles-{rid}.tsv"), "w") as g:
                g.write("# key\tR\te\tfirst_cycle\tlast_cycle\tn_cycles\tsim_cycles\n")
                g.write(f"{key}\t{R}\t{e}\t{R}\t{R + e - 1}\t{e}\t{R + e + 400}\n")
    names = sorted(n for n in os.listdir(d) if n.endswith(".tsv"))
    with open(os.path.join(d, "SHA256SUMS"), "w") as f:
        for n in names:
            f.write(hashlib.sha256(open(os.path.join(d, n), "rb").read()).hexdigest() + "  " + n + "\n")


def expect(seed_hex, nflops, rows, nsites=20, nres=5):
    """the rule, written out again: -> [(rid, role, ordinal, counter, k, flop, cycle)]"""
    S = bytes.fromhex(seed_hex)
    i = 0
    out = []
    for rid, key, R, e in rows:
        N = nflops * e
        limit = ((1 << 256) // N) * N
        got = []
        while len(got) < nsites + nres:
            U = int.from_bytes(hashlib.sha256(S + i.to_bytes(4, "big")).digest(), "big")
            i += 1
            if U >= limit:
                continue
            k = U % N
            if k in [g[1] for g in got]:
                continue
            got.append((i - 1, k))
        for j, (c, k) in enumerate(got):
            role, o = ("site", j + 1) if j < nsites else ("reserve", j - nsites + 1)
            out.append((rid, role, o, c, k, k // e, R + k % e))
    return out


def run(args):
    return subprocess.run(PY + [TOOL] + args, capture_output=True, text=True, timeout=120)


def parse(text):
    out = []
    for l in text.splitlines():
        if l.startswith("#") or not l.strip():
            continue
        p = l.split("\t")
        out.append((p[0], p[1], int(p[2]), int(p[3]), int(p[4]), int(p[5]), int(p[8])))
    return out


def main():
    if not os.path.exists(TOOL):
        check("tool exists", False, "tools/r4/select.py is missing")
        print(f"R4SELTEST SUMMARY pass={sum(res)} fail={len(res) - sum(res)}")
        return 1
    seed = hashlib.sha256(b"test seed 1").hexdigest()
    seed2 = hashlib.sha256(b"test seed 2").hexdigest()
    rows = [("A", "ROW-A", 17, 15769), ("B", "ROW-B", 17, 21233)]
    with tempfile.TemporaryDirectory() as d:
        mkcand(d, 3129, rows)
        r = run(["--seed", seed, "--candidates", d])
        check("T1 exit 0", r.returncode == 0, r.stdout[-300:] + r.stderr[-300:])
        got = parse(r.stdout)
        want = expect(seed, 3129, rows)
        check("T2 sites equal the written rule (50 lines)", got == want and len(got) == 50,
              f"got {got[:2]} want {want[:2]} n={len(got)}")
        check("T3 20 sites and 5 reserves per row, in order",
              [(g[0], g[1], g[2]) for g in got] == [(rid, role, o) for rid in "AB" for role, n in (("site", 20), ("reserve", 5))
                                                    for o in range(1, n + 1)])
        check("T4 cycles inside the span, flops inside the list",
              all(17 <= g[6] <= 17 + (15769 if g[0] == "A" else 21233) - 1 and 0 <= g[5] < 3129 for g in got))
        r2 = run(["--seed", seed, "--candidates", d])
        check("T5 deterministic (same bytes)", r2.stdout == r.stdout and r.stdout != "")
        r3 = run(["--seed", seed2, "--candidates", d])
        check("T6 another seed gives other sites", r3.returncode == 0 and parse(r3.stdout) != got
              and parse(r3.stdout) == expect(seed2, 3129, rows))
        check("T7 header names the seed, the candidate files' sha256 and the counts",
              f"seed={seed}" in r.stdout and "flops_sha256=" + hashlib.sha256(open(os.path.join(d, "flops.tsv"), "rb").read()).hexdigest() in r.stdout
              and "n_flops=3129" in r.stdout and "n_cycles=15769" in r.stdout and "n_candidates=" + str(3129 * 15769) in r.stdout)
        r4 = run(["--seed", seed, "--candidates", d, "--label", "DRY-RUN not the experiment's seed"])
        check("T8 a label is printed on the first line and on every site line's last column",
              r4.returncode == 0 and r4.stdout.splitlines()[0].startswith("# LABEL DRY-RUN")
              and all(l.endswith("\tDRY-RUN not the experiment's seed") for l in r4.stdout.splitlines() if not l.startswith("#")))
        for bad in ("12", seed[:-1] + "g", seed.upper(), seed + "00"):
            rb = run(["--seed", bad, "--candidates", d])
            check(f"T9 seed {bad[:8]}..({len(bad)}) refused", rb.returncode == 2 and not parse(rb.stdout))
        with open(os.path.join(d, "flops.tsv"), "a") as f:
            f.write("\n")
        rb = run(["--seed", seed, "--candidates", d])
        check("T10 a candidate file that is not the one of SHA256SUMS is refused", rb.returncode == 1 and not parse(rb.stdout)
              and "sha256" in (rb.stdout + rb.stderr))
    with tempfile.TemporaryDirectory() as d:          # a tiny set: duplicates must be rejected, counters must skip
        rows_s = [("A", "ROW-A", 5, 6), ("B", "ROW-B", 9, 7)]
        mkcand(d, 5, rows_s)                           # 30 and 35 candidates, 25 draws each
        r = run(["--seed", seed, "--candidates", d])
        got, want = parse(r.stdout), expect(seed, 5, rows_s)
        ks = {rid: [g[4] for g in got if g[0] == rid] for rid in "AB"}
        cs = [g[3] for g in got]
        check("T11 small set: equal to the rule, no site twice in a row, counters increase and skip",
              r.returncode == 0 and got == want and all(len(set(v)) == 25 for v in ks.values())
              and cs == sorted(cs) and len(set(cs)) == 50 and cs[-1] > 49, f"rc={r.returncode} {r.stderr[-200:]}")
    with tempfile.TemporaryDirectory() as d:
        mkcand(d, 4, [("A", "ROW-A", 5, 6)])           # 24 candidates < 25 draws
        r = run(["--seed", seed, "--candidates", d])
        check("T12 fewer candidates than draws is refused", r.returncode == 1 and not parse(r.stdout))
    try:
        m = load()
        N = 3129 * 15769
        limit = ((1 << 256) // N) * N
        check("T13 draw(): U = limit - 1 accepted, U = limit and 2^256 - 1 rejected, 0 -> 0",
              m.draw(limit - 1, N) == N - 1 and m.draw(limit, N) is None and m.draw((1 << 256) - 1, N) is None
              and m.draw(0, N) == 0 and m.draw(N, N) == 0)
        sys.path.insert(0, os.path.join(REPO, "tools", "drand"))
        import drand_seed
        S = bytes.fromhex(seed)
        check("T14 the stream is tools/drand's stream (SHA-256(S || 4-byte big-endian counter))",
              b"".join(m.block(S, i) for i in range(3)) == drand_seed.stream(S, 96))
    except Exception as e:  # noqa: BLE001
        check("T13/T14 tool functions", False, f"{type(e).__name__}: {e}")
    tree = ast.parse(open(TOOL).read())
    bad = [type(n).__name__ for n in ast.walk(tree) if isinstance(n, ast.Div)
           or (isinstance(n, ast.Constant) and isinstance(n.value, float))
           or (isinstance(n, ast.Name) and n.id in ("float", "random"))
           or (isinstance(n, (ast.Import, ast.ImportFrom)) and any(a.name.split(".")[0] in ("random", "math", "secrets", "time")
                                                                 for a in n.names))]
    check("T15 no floating point, no true division, no random/time module in the tool", not bad, str(bad))
    print(f"R4SELTEST SUMMARY pass={sum(res)} fail={len(res) - sum(res)}")
    return 0 if all(res) else 1


if __name__ == "__main__":
    sys.exit(main())

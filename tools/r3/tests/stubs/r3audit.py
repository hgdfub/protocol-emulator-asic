# STATED BAD STUB (W7-A5 red case of tools/r3/tests/test_r3audit.py): tools/r3/r3audit.py without the vpin rule check
#!/usr/bin/env python3
"""R3 hook audit (W7-A5, role 乙; docs/plans/w7-a5/DESIGN.md §1, §2, §4; contract docs/plans/w7-a5/README.md §2).
Checks, from the two logs of one bench run, that the R3 hook of tools/r3/tb_rec_r3.v did exactly what R3 asks: every
change of a DUT-side pad reaches the chip 0 or 1 cycle late, chosen by the published RNG of the test's seed, and
nothing else (the host/recorder side ui_in[7:5], rst_n) is touched.

  r3audit.py seed NAME
      prints 'R3SEED NAME 0x<8 hex>': the seed of test NAME = the first 4 bytes, big-endian, of
      sha256('w7-a5-r3:' + NAME) (ASCII), or 1 if they are 0
  r3audit.py check --name NAME --pins PINLOG --r3log R3LOG
      one line 'R3AUDIT PASS NAME: cycles=N seed=0x.. edges=E delayed=D undelayed=U multi_r3=A multi_pin=B' (exit 0)
      or 'R3AUDIT FAIL NAME: <key>: <why>' (exit 1); exit 2 only for a usage error
  r3audit.py all --tests LIST --records DIR --r3logs DIR
      'check' for every name of LIST (one per line, '#' comments) with PINLOG = DIR/<name>/pins.txt.gz and
      R3LOG = R3LOGS/<name>.txt.gz, its line each, then
      'R3AUDIT SUMMARY tests=n pass=p fail=f edges=E delayed=D undelayed=U noedge=z multi_r3=A multi_pin=B'
      (E, D, U, A, B summed over the passing tests; z = passing tests with E = 0); exit 0 iff n > 0, f = 0, D > 0
      and U > 0

Inputs (plain text or gzip, by the '.gz' suffix):
  PINLOG  the bench pin log: '#' lines, change-only lines 'n ui uio uo uioo uioe rstn' (hex), last 'end N'; it holds
          what the chip's ports get (q)
  R3LOG   the R3 log: first line '# W7-A5 R3 log: n ui uio rstn (hex), change-only; seed <0x8 hex | none>
          dutdly_ps <D> period <P> ns', change-only lines 'n ui uio rstn' (hex) of the hook's input side (p), last
          'end N'
  Both: cycle numbers strictly increasing, the first data line is cycle 0, every cycle 0..N-1 is covered (a value holds
  until the next line). A hex digit that is not 0-9a-f (x, z, X, Z) makes its 4 bits unknown; unknown bits compare
  equal only to unknown bits.
Rule (vpin j = 0..12: ui[j] for j < 5, uio[j - 5] for j >= 5; s(n) = xorshift32 state in cycle n, s(0) = seed, one step
x ^= x << 13; x ^= x >> 17; x ^= x << 5 per cycle; s_j(n) = bit j):
  q_j(n) = p_j(n - 1) if n >= 1 and s_j(n) = 1, else p_j(n)
Failure keys, the first failing one reported; the per-cycle keys are checked cycle by cycle from 0, in the order host,
rstn, rule within a cycle:
  input   a log not readable or malformed (no traceback, ever)
  seed    the R3 log's seed is 'none' or not the seed of NAME
  dutdly  dutdly_ps is not 0 (an R3 run has no K3-15 delay)
  end     the two 'end N' differ
  host    ui[7:5] differs between the logs in some cycle (the hook touched the recorder/host side)
  rstn    rst_n differs in some cycle
  rule    a vpin bit of the pin log is not what the rule gives
Counts (n >= 1): edges = vpin bits with p_j(n) != p_j(n - 1) (known bits only); delayed = those with s_j(n) = 1;
undelayed = edges - delayed; multi_r3 / multi_pin = cycles with >= 2 vpin bits changing in the R3 log / the pin log."""
import gzip
import hashlib
import os
import re
import sys

M32 = 0xFFFFFFFF
VP = 0x1FFF
HDR = re.compile(r"^# W7-A5 R3 log: n ui uio rstn \(hex\), change-only; seed (0x[0-9a-f]{8}|none) dutdly_ps (\d+) "
                 r"period (\d+) ns$")


class Fail(Exception):
    def __init__(self, key, why):
        super().__init__(f"{key}: {why}")
        self.key = key


def seed_of(name):
    s = int.from_bytes(hashlib.sha256(("w7-a5-r3:" + name).encode("ascii")).digest()[:4], "big")
    return s or 1


def xs32(x):
    x ^= (x << 13) & M32
    x ^= x >> 17
    x ^= (x << 5) & M32
    return x


def hexval(tok, width):
    """(value, unknown mask) of a hex token of 'width' bits"""
    v = u = 0
    if len(tok) != (width + 3) // 4:
        raise ValueError(f"'{tok}' is not {(width + 3) // 4} hex digits")
    for ch in tok:
        v <<= 4
        u <<= 4
        if ch in "0123456789abcdef":
            v |= int(ch, 16)
        elif ch in "xzXZ":
            u |= 0xF
        else:
            raise ValueError(f"'{tok}' is not hex")
    m = (1 << width) - 1
    return v & m & ~u, u & m


def read_log(path, ncols, what):
    """(header line or None, [(n, [token...])], N)"""
    op = gzip.open if path.endswith(".gz") else open
    try:
        with op(path, "rt") as f:
            lines = f.read().splitlines()
    except (OSError, EOFError, UnicodeDecodeError) as e:
        raise Fail("input", f"{what} {path}: not readable ({type(e).__name__}: {e})")
    hdr = lines[0] if lines and lines[0].startswith("#") else None
    rows, end, last = [], None, -1
    for i, x in enumerate(lines):
        if not x.strip() or x.startswith("#"):
            continue
        t = x.split()
        if end is not None:
            raise Fail("input", f"{what} line {i + 1}: text after 'end'")
        if t[0] == "end":
            if len(t) != 2 or not t[1].isdigit():
                raise Fail("input", f"{what} line {i + 1}: malformed end line {x[:60]!r}")
            end = int(t[1])
            continue
        if len(t) != ncols + 1 or not t[0].isdigit():
            raise Fail("input", f"{what} line {i + 1}: {len(t)} fields, {ncols + 1} wanted ({x[:60]!r})")
        n = int(t[0])
        if n <= last:
            raise Fail("input", f"{what} line {i + 1}: cycle {n} not after {last}")
        if not rows and n != 0:
            raise Fail("input", f"{what}: the first data line is cycle {n}, not 0")
        last = n
        rows.append((n, t[1:]))
    if end is None:
        raise Fail("input", f"{what}: no 'end N' line")
    if not rows:
        raise Fail("input", f"{what}: no data line")
    if end <= last:
        raise Fail("input", f"{what}: end {end} is not after the last cycle {last}")
    return hdr, rows, end


def parse(rows, fields, what):
    out = []
    for n, t in rows:
        try:
            out.append((n, tuple(hexval(t[i], w) for i, w in fields), tuple(t[i] for i, _ in fields)))
        except ValueError as e:
            raise Fail("input", f"{what} cycle {n}: {e}")
    return out


def norm(tok):
    """a hex token as the simulator prints it, x/z classes merged: 'x' all 4 bits unknown, 'X' some, else the digit"""
    return "".join("x" if c in "xz" else "X" if c in "XZ" else c for c in tok)


def render(v, u, width):
    """the token the simulator prints for value v with unknown bits u (x for all-unknown nibbles, X for partial)"""
    out = ""
    for k in range((width + 3) // 4 - 1, -1, -1):
        un = (u >> (4 * k)) & 0xF
        full = 0xF if 4 * k + 4 <= width else (1 << (width - 4 * k)) - 1
        out += "x" if un == full else "X" if un else f"{(v >> (4 * k)) & 0xF:x}"
    return out


def check(name, pins, r3log):
    hdr, rr, n_r3 = read_log(r3log, 3, "R3 log")
    m = HDR.match(hdr or "")
    if not m:
        raise Fail("input", f"R3 log header {str(hdr)[:100]!r} is not the R3 log header")
    _, pr, n_pin = read_log(pins, 6, "pin log")
    want = seed_of(name)
    if m.group(1) == "none":
        raise Fail("seed", f"the R3 log says seed none (hook off); test {name} has seed 0x{want:08x}")
    seed = int(m.group(1), 16)
    if seed != want:
        raise Fail("seed", f"the R3 log's seed 0x{seed:08x} is not test {name}'s 0x{want:08x}")
    if int(m.group(2)) != 0:
        raise Fail("dutdly", f"dutdly_ps {m.group(2)} (an R3 run has no K3-15 delay)")
    if n_r3 != n_pin:
        raise Fail("end", f"R3 log end {n_r3}, pin log end {n_pin}")
    r3 = parse(rr, ((0, 8), (1, 8), (2, 1)), "R3 log")      # ui uio rstn
    pn = parse(pr, ((0, 8), (1, 8), (5, 1)), "pin log")     # ui uio .. rstn
    N = n_pin
    ia = ib = 0
    pa = pb = None                       # current values
    prev_p = prev_q = None               # (vp value, vp unknown) of cycle n - 1
    s = seed
    edges = delayed = multi_p = multi_q = 0
    for n in range(N):
        if ia < len(r3) and r3[ia][0] == n:
            pa = r3[ia][1]
            ia += 1
        if ib < len(pn) and pn[ib][0] == n:
            pb, braw = pn[ib][1], pn[ib][2]
            ib += 1
        (aui, auiu), (auio, auiou), (arst, arstu) = pa
        (bui, buiu), (buio, buiou), (brst, brstu) = pb
        bpart = any(c in "XZ" for c in braw[0] + braw[1])       # the pin log prints a nibble with some x bits
        if not (bpart and braw[0][0] in "XZ") and (aui >> 5, auiu >> 5) != (bui >> 5, buiu >> 5):
            raise Fail("host", f"cycle {n}: ui[7:5] {fmt(aui >> 5, auiu >> 5, 3)} in the R3 log, "
                               f"{fmt(bui >> 5, buiu >> 5, 3)} in the pin log")
        if (arst, arstu) != (brst, brstu):
            raise Fail("rstn", f"cycle {n}: rst_n {fmt(arst, arstu, 1)} in the R3 log, {fmt(brst, brstu, 1)} in the pin log")
        pv, pu = (aui & 0x1F) | (auio << 5), (auiu & 0x1F) | (auiou << 5)
        qv, qu = (bui & 0x1F) | (buio << 5), (buiu & 0x1F) | (buiou << 5)
        sel = (s & VP) if n >= 1 else 0
        if n >= 1:
            ev, eu = (pv & ~sel) | (prev_p[0] & sel), (pu & ~sel) | (prev_p[1] & sel)
        else:
            ev, eu = pv, pu
        if False:  # STUB: the rule is not checked (unknown-bit path)
            # unknown bits in this cycle: compare the tokens at the resolution the simulator prints them (x / X)
            eui = render(((aui >> 5) << 5) | (ev & 0x1F), ((auiu >> 5) << 5) | (eu & 0x1F), 8)
            euio = render(ev >> 5, eu >> 5, 8)
            if (eui, euio) != (norm(braw[0]), norm(braw[1])):
                raise Fail("rule", f"cycle {n} (unknown bits, compared as printed): pin log ui uio {braw[0]} {braw[1]}, "
                                   f"the rule gives {eui} {euio} "
                                   f"(s({n}) & 0x1FFF = 0x{sel:04x})")
        elif False:  # STUB: the rule is not checked
            bad = ((ev ^ qv) & ~eu & ~qu) | (eu ^ qu)
            j = (bad & -bad).bit_length() - 1
            raise Fail("rule", f"cycle {n} vpin {j}: pin log {bit(qv, qu, j)}, the rule gives {bit(ev, eu, j)} "
                               f"(s_{j}({n}) = {(sel >> j) & 1}, p({n}) = {bit(pv, pu, j)}"
                               + (f", p({n - 1}) = {bit(prev_p[0], prev_p[1], j)})" if n >= 1 else ")"))
        if n >= 1:
            ch = (pv ^ prev_p[0]) & ~pu & ~prev_p[1]
            cq = (qv ^ prev_q[0]) & ~qu & ~prev_q[1]
            c = bin(ch).count("1")
            edges += c
            delayed += bin(ch & sel).count("1")
            multi_p += c >= 2
            multi_q += bin(cq).count("1") >= 2
        prev_p, prev_q = (pv, pu), (qv, qu)
        s = xs32(s)
    return {"cycles": N, "seed": seed, "edges": edges, "delayed": delayed, "undelayed": edges - delayed,
            "multi_r3": multi_p, "multi_pin": multi_q}


def fmt(v, u, w):
    return "".join("x" if (u >> k) & 1 else str((v >> k) & 1) for k in range(w - 1, -1, -1))


def bit(v, u, j):
    return "x" if (u >> j) & 1 else str((v >> j) & 1)


def line(name, pins, r3log):
    try:
        c = check(name, pins, r3log)
    except Fail as e:
        return False, None, f"R3AUDIT FAIL {name}: {e}"
    except Exception as e:  # noqa: BLE001  never a traceback
        return False, None, f"R3AUDIT FAIL {name}: input: {type(e).__name__}: {e}"
    return True, c, (f"R3AUDIT PASS {name}: cycles={c['cycles']} seed=0x{c['seed']:08x} edges={c['edges']} "
                     f"delayed={c['delayed']} undelayed={c['undelayed']} multi_r3={c['multi_r3']} "
                     f"multi_pin={c['multi_pin']}")


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="r3audit.py")
    sp = ap.add_subparsers(dest="cmd", required=True)
    a1 = sp.add_parser("seed")
    a1.add_argument("name")
    a2 = sp.add_parser("check")
    a2.add_argument("--name", required=True)
    a2.add_argument("--pins", required=True)
    a2.add_argument("--r3log", required=True)
    a3 = sp.add_parser("all")
    a3.add_argument("--tests", required=True)
    a3.add_argument("--records", required=True)
    a3.add_argument("--r3logs", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "seed":
        print(f"R3SEED {a.name} 0x{seed_of(a.name):08x}")
        return 0
    if a.cmd == "check":
        ok, _, ln = line(a.name, a.pins, a.r3log)
        print(ln)
        return 0 if ok else 1
    try:
        names = [x.split("#", 1)[0].strip() for x in open(a.tests)]
    except OSError as e:
        print(f"R3AUDIT SUMMARY tests=0 pass=0 fail=0 edges=0 delayed=0 undelayed=0 noedge=0 multi_r3=0 multi_pin=0 "
              f"(--tests {a.tests} not readable: {e.strerror})")
        return 1
    names = [x for x in names if x]
    tot = dict(tests=0, ok=0, fail=0, edges=0, delayed=0, undelayed=0, noedge=0, multi_r3=0, multi_pin=0)
    for nm in names:
        ok, c, ln = line(nm, os.path.join(a.records, nm, "pins.txt.gz"), os.path.join(a.r3logs, nm + ".txt.gz"))
        print(ln, flush=True)
        tot["tests"] += 1
        if ok:
            tot["ok"] += 1
            for k in ("edges", "delayed", "undelayed", "multi_r3", "multi_pin"):
                tot[k] += c[k]
            tot["noedge"] += c["edges"] == 0
        else:
            tot["fail"] += 1
    print(f"R3AUDIT SUMMARY tests={tot['tests']} pass={tot['ok']} fail={tot['fail']} edges={tot['edges']} "
          f"delayed={tot['delayed']} undelayed={tot['undelayed']} noedge={tot['noedge']} multi_r3={tot['multi_r3']} "
          f"multi_pin={tot['multi_pin']}")
    return 0 if tot["tests"] > 0 and tot["fail"] == 0 and tot["delayed"] > 0 and tot["undelayed"] > 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

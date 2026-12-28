#!/usr/bin/env python3
"""Tests of tools/r3/r3audit.py (W7-A5, role 乙; contract docs/plans/w7-a5/README.md §2), written before the tool.
Synthetic pin logs and R3 logs; the expected values are computed here, independently of the tool (own xorshift32,
own seed hash, own rule). The implementation under test is R3AUDIT_IMPL (default tools/r3/r3audit.py), run as
'python3 -I IMPL ...'. Prints one line per case 'R3AUDITTEST ok|FAIL <case>: ...' and last
'R3AUDITTEST SUMMARY ok=N fail=M'; exit 0 iff M = 0."""
import gzip
import hashlib
import os
import random
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
IMPL = os.environ.get("R3AUDIT_IMPL", os.path.join(HERE, "..", "r3audit.py"))
M32 = 0xFFFFFFFF
PIN_HDR = "# W6-C5 pin log: n ui uio uo uioo uioe rstn (hex), change-only; period 20 ns"


def seed_of(name):
    s = int.from_bytes(hashlib.sha256(("w7-a5-r3:" + name).encode("ascii")).digest()[:4], "big")
    return s or 1


def xs(x):
    x ^= (x << 13) & M32
    x ^= x >> 17
    x ^= (x << 5) & M32
    return x & M32


def sels(seed, n):
    out, s = [], seed
    for _ in range(n):
        out.append(s)
        s = xs(s)
    return out


def vp(ui, uio):
    return (ui & 0x1F) | (uio << 5)


def unvp(v, host):
    return (host & 0xE0) | (v & 0x1F), (v >> 5) & 0xFF


def hook(pre, seed, mode="good"):
    """pre: [(ui, uio, rstn)] per cycle -> post [(ui, uio, rstn)] by the rule (mode: good, off, d2, host)"""
    sl = sels(seed, len(pre))
    post = []
    for n, (ui, uio, r) in enumerate(pre):
        s = sl[n] if n >= 1 else 0
        cur = vp(ui, uio)
        if mode == "off":
            src = cur
        else:
            back = pre[n - 2] if (mode == "d2" and n >= 2) else pre[n - 1] if n >= 1 else pre[n]
            src = (cur & ~s) | (vp(back[0], back[1]) & s)
        h = ui
        if mode == "host" and n >= 1:
            hs = (sl[n] >> 13) & 7                                   # s bits 15:13 on ui_in[7:5]
            h = (ui & 0x1F) | ((((ui >> 5) & ~hs) | ((pre[n - 1][0] >> 5) & hs)) << 5)
        nui, nuio = unvp(src, h)
        post.append((nui, nuio, r))
    return post


def counts(pre, seed):
    sl = sels(seed, len(pre))
    e = d = mp = mq = 0
    post = hook(pre, seed)
    for n in range(1, len(pre)):
        ch = vp(*pre[n][:2]) ^ vp(*pre[n - 1][:2])
        cq = vp(*post[n][:2]) ^ vp(*post[n - 1][:2])
        e += bin(ch).count("1")
        d += bin(ch & sl[n]).count("1")
        mp += bin(ch).count("1") >= 2
        mq += bin(cq).count("1") >= 2
    return e, d, e - d, mp, mq


def write_pins(path, post, end=None, extra=None):
    lines = [PIN_HDR]
    prev = None
    for n, (ui, uio, r) in enumerate(post):
        row = f"{ui:02x} {uio:02x} 00 00 00 {r:x}"
        if extra and n in extra:
            row = extra[n]
        if row != prev:
            lines.append(f"{n} {row}")
        prev = row
    lines.append(f"end {len(post) if end is None else end}")
    data = "\n".join(lines) + "\n"
    if path.endswith(".gz"):
        with gzip.open(path, "wt") as f:
            f.write(data)
    else:
        with open(path, "w") as f:
            f.write(data)


def write_r3(path, pre, seed, end=None, dutdly=0, hdr=None, extra=None):
    sd = "none" if seed is None else f"0x{seed:08x}"
    lines = [hdr or f"# W7-A5 R3 log: n ui uio rstn (hex), change-only; seed {sd} dutdly_ps {dutdly} period 20 ns"]
    prev = None
    for n, (ui, uio, r) in enumerate(pre):
        row = f"{ui:02x} {uio:02x} {r:x}"
        if extra and n in extra:
            row = extra[n]
        if row != prev:
            lines.append(f"{n} {row}")
        prev = row
    lines.append(f"end {len(pre) if end is None else end}")
    data = "\n".join(lines) + "\n"
    if path.endswith(".gz"):
        with gzip.open(path, "wt") as f:
            f.write(data)
    else:
        with open(path, "w") as f:
            f.write(data)


def stim(n=400, rnd=7, every=3, bits=0x1FFF, host_toggle=True):
    """pads per cycle: random vpin changes every 'every' cycles on 'bits', host SCK toggling, rst_n 0 then 1"""
    r = random.Random(rnd)
    cur, out = 0, []
    for c in range(n):
        if c % every == 0 and c > 4:
            cur ^= r.getrandbits(13) & bits
        host = 0x40 | ((c // 2) % 2 << 7 if host_toggle else 0)
        ui, uio = unvp(cur, host)
        out.append((ui, uio, 0 if c < 3 else 1))
    return out


def run(*args):
    try:
        r = subprocess.run([sys.executable, "-I", IMPL] + list(args), capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 99, f"<{type(e).__name__}: {e}>", ""
    return r.returncode, r.stdout, r.stderr


RESULTS = []


def case(name, cond, info):
    RESULTS.append(cond)
    print(f"R3AUDITTEST {'ok' if cond else 'FAIL'} {name}: {info[:300]}")


def one_line(out):
    ls = [x for x in out.splitlines() if x.startswith("R3AUDIT ")]
    return ls[0] if len(ls) == 1 else None


def chk(tmp, name, pre, post, seed_hdr="auto", **kw):
    pp = os.path.join(tmp, f"{name}.pins.txt")
    rp = os.path.join(tmp, f"{name}.r3.txt")
    write_pins(pp, post, end=kw.get("pend"), extra=kw.get("pextra"))
    write_r3(rp, pre, seed_of(name) if seed_hdr == "auto" else seed_hdr, end=kw.get("rend"),
             dutdly=kw.get("dutdly", 0), hdr=kw.get("hdr"), extra=kw.get("rextra"))
    rc, out, err = run("check", "--name", name, "--pins", pp, "--r3log", rp)
    return rc, one_line(out), out + err


def content_sha(path):
    op = gzip.open if path.endswith(".gz") else open
    with op(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def vanish(pre, seed):
    """pre with one legal vanishing pulse added (blind case G04): a vpin j flipped in one cycle n only, where
    s_j(n) = 1 and s_j(n + 1) = 0 and p_j is steady over n - 1 .. n + 1; the rule gives the same q"""
    sl = sels(seed, len(pre))
    for n in range(5, len(pre) - 2):
        a, b, c = (vp(*pre[k][:2]) for k in (n - 1, n, n + 1))
        for j in range(13):
            m = 1 << j
            if (sl[n] & m) and not (sl[n + 1] & m) and not ((a ^ b) & m) and not ((b ^ c) & m):
                out = list(pre)
                ui, uio = unvp(b ^ m, pre[n][0])
                out[n] = (ui, uio, pre[n][2])
                return out
    raise AssertionError("no cycle for a vanishing pulse")


def a5f(tmp):
    """W7-A5F cases (added 2026-12-15, committed red before the fix; blind cases of docs/plans/w7-a5e/)."""
    d = os.path.join(tmp, "a5f")
    os.makedirs(d)
    pre = stim()
    # the R3 log binding (blind G04, B04-B06: an edited R3 log the rule cannot see, counts raised): --r3sums
    nm = "bind1"
    sd = seed_of(nm)
    pp, rp, rv = (os.path.join(d, x) for x in ("bind1.pins.txt.gz", "bind1.r3.txt.gz", "bind1.r3v.txt.gz"))
    write_pins(pp, hook(pre, sd))
    write_r3(rp, pre, sd)
    pv = vanish(pre, sd)
    write_r3(rv, pv, sd)
    case("bind-selfcheck", hook(pv, sd) == hook(pre, sd) and pv != pre, "the vanishing pulse leaves q unchanged")
    sums = os.path.join(d, "sums.txt")
    with open(sums, "w") as f:
        f.write(f"# test sums\nR3LOG {nm} {content_sha(rp)}\nR3LOG other {'0' * 64}\n")
    e, dl, u, mp, mq = counts(pre, sd)
    want = (f"R3AUDIT PASS {nm}: cycles={len(pre)} seed=0x{sd:08x} edges={e} delayed={dl} undelayed={u} "
            f"multi_r3={mp} multi_pin={mq} r3log_sha256={content_sha(rp)}")
    rc, out, err = run("check", "--name", nm, "--pins", pp, "--r3log", rp, "--r3sums", sums)
    case("bind-pass", rc == 0 and one_line(out) == want, f"rc={rc} {one_line(out)!r} want {want!r} {err.strip()[-160:]}")
    rc, out, err = run("check", "--name", nm, "--pins", pp, "--r3log", rv)
    case("bind-vanish-unbound-pass", rc == 0 and (one_line(out) or "").startswith(f"R3AUDIT PASS {nm}: "),
         f"rc={rc} {out.strip()[:200]} (without --r3sums the edit is legal: the limit)")
    rc, out, err = run("check", "--name", nm, "--pins", pp, "--r3log", rv, "--r3sums", sums)
    l1 = one_line(out)
    case("bind-vanish-fail", rc == 1 and l1 is not None and l1.startswith(f"R3AUDIT FAIL {nm}: bind:"), f"rc={rc} {l1!r} {err.strip()[-160:]}")
    pg = os.path.join(d, "bind2.pins.txt.gz")
    rg = os.path.join(d, "bind2.r3.txt.gz")
    write_pins(pg, hook(pre, seed_of("bind2")))
    write_r3(rg, pre, seed_of("bind2"))
    rc, out, err = run("check", "--name", "bind2", "--pins", pg, "--r3log", rg, "--r3sums", sums)
    l1 = one_line(out)
    case("bind-unlisted-name-fail", rc == 1 and l1 is not None and l1.startswith("R3AUDIT FAIL bind2: bind:"), f"rc={rc} {l1!r}")
    bad = os.path.join(d, "badsums.txt")
    with open(bad, "w") as f:
        f.write(f"R3LOG {nm} {content_sha(rp)[:60]}\n")
    rc, out, err = run("check", "--name", nm, "--pins", pp, "--r3log", rp, "--r3sums", bad)
    l1 = one_line(out)
    case("bind-sums-malformed-input", rc == 1 and l1 is not None and l1.startswith(f"R3AUDIT FAIL {nm}: input:")
         and "Traceback" not in err, f"rc={rc} {l1!r}")
    # 'all' with --r3sums
    ad = os.path.join(d, "all")
    for t in ("u1", "u2"):
        os.makedirs(os.path.join(ad, "rec", t))
        write_pins(os.path.join(ad, "rec", t, "pins.txt.gz"), hook(pre, seed_of(t)))
    os.makedirs(os.path.join(ad, "r3"))
    for t in ("u1", "u2"):
        write_r3(os.path.join(ad, "r3", t + ".txt.gz"), pre, seed_of(t))
    lst = os.path.join(ad, "tests.txt")
    with open(lst, "w") as f:
        f.write("u1\nu2\n")
    asums = os.path.join(ad, "sums.txt")
    body = "".join(f"R3LOG {t} {content_sha(os.path.join(ad, 'r3', t + '.txt.gz'))}\n" for t in ("u1", "u2"))
    with open(asums, "w") as f:
        f.write(body)
    ssha = hashlib.sha256(body.encode()).hexdigest()
    args = ("all", "--tests", lst, "--records", os.path.join(ad, "rec"), "--r3logs", os.path.join(ad, "r3"))
    rc, out, err = run(*args, "--r3sums", asums)
    last = (out.strip().splitlines() or [""])[-1]
    case("bind-all-green", rc == 0 and last.startswith("R3AUDIT SUMMARY tests=2 pass=2 fail=0 ")
         and last.endswith(f" bound=2 unlisted=0 r3sums_sha256={ssha}"), f"rc={rc} {last!r} {err.strip()[-160:]}")
    write_r3(os.path.join(ad, "r3", "u2.txt.gz"), vanish(pre, seed_of("u2")), seed_of("u2"))
    rc, out, err = run(*args)
    last = (out.strip().splitlines() or [""])[-1]
    case("bind-all-vanish-unbound-green", rc == 0 and last.startswith("R3AUDIT SUMMARY tests=2 pass=2 fail=0 "),
         f"rc={rc} {last!r} (the limit without --r3sums)")
    rc, out, err = run(*args, "--r3sums", asums)
    last = (out.strip().splitlines() or [""])[-1]
    case("bind-all-vanish-fail", rc == 1 and last.startswith("R3AUDIT SUMMARY tests=2 pass=1 fail=1 ")
         and " bound=1 " in last and any(x.startswith("R3AUDIT FAIL u2: bind:") for x in out.splitlines()),
         f"rc={rc} {last!r}")
    write_r3(os.path.join(ad, "r3", "u2.txt.gz"), pre, seed_of("u2"))
    with open(asums, "w") as f:
        f.write(body + f"R3LOG u3 {'1' * 64}\n")
    rc, out, err = run(*args, "--r3sums", asums)
    last = (out.strip().splitlines() or [""])[-1]
    case("bind-all-unlisted-fail", rc == 1 and last.startswith("R3AUDIT SUMMARY tests=2 pass=2 fail=0 ")
         and " bound=2 unlisted=1 " in last, f"rc={rc} {last!r} (a bound test left out of the list)")
    rc, out, err = run(*args, "--r3sums", os.path.join(ad, "nope.txt"))
    last = (out.strip().splitlines() or [""])[-1]
    case("bind-all-sums-missing-fail", rc == 1 and last.startswith("R3AUDIT SUMMARY ") and "Traceback" not in err,
         f"rc={rc} {last!r}")
    # B01: the seed in upper case -> key seed (the bench prints lower case)
    nm = "upseed"
    hdr = f"# W7-A5 R3 log: n ui uio rstn (hex), change-only; seed 0x{seed_of(nm):08X} dutdly_ps 0 period 20 ns"
    rc, l1, raw = chk(tmp, nm, pre, hook(pre, seed_of(nm)), hdr=hdr)
    case("seed-upper-case-fail-seed", rc == 1 and l1 is not None and l1.startswith(f"R3AUDIT FAIL {nm}: seed:"),
         f"rc={rc} {l1!r} (seed 0x{seed_of(nm):08X})")
    # B03 (contract made explicit, behaviour kept): a known digit in upper case is malformed -> input
    nm = "updigit"
    post = hook(pre, seed_of(nm))
    n0 = next(n for n in range(1, len(post)) if post[n] != post[n - 1] and any(c in "abcdef" for c in f"{post[n][0]:02x}{post[n][1]:02x}"))
    row = f"{post[n0][0]:02x} {post[n0][1]:02x} 00 00 00 {post[n0][2]:x}".upper()
    rc, l1, raw = chk(tmp, nm, pre, post, pextra={n0: row})
    case("upper-digit-input", rc == 1 and l1 is not None and l1.startswith(f"R3AUDIT FAIL {nm}: input:"), f"rc={rc} {l1!r}")
    # B02 (contract made explicit, behaviour kept): a line repeating the previous value is accepted, same counts
    nm = "repeat"
    sd = seed_of(nm)
    pp, rp = os.path.join(d, "repeat.pins.txt"), os.path.join(d, "repeat.r3.txt")
    write_pins(pp, hook(pre, sd))
    write_r3(rp, pre, sd)
    lines = open(pp).read().splitlines()
    k = next(i for i in range(2, len(lines) - 2) if int(lines[i + 1].split()[0]) > int(lines[i].split()[0]) + 1)
    f0 = lines[k].split()
    lines.insert(k + 1, " ".join([str(int(f0[0]) + 1)] + f0[1:]))
    with open(pp, "w") as f:
        f.write("\n".join(lines) + "\n")
    e, dl, u, mp, mq = counts(pre, sd)
    rc, out, err = run("check", "--name", nm, "--pins", pp, "--r3log", rp)
    want = (f"R3AUDIT PASS {nm}: cycles={len(pre)} seed=0x{sd:08x} edges={e} delayed={dl} undelayed={u} "
            f"multi_r3={mp} multi_pin={mq}")
    case("repeated-line-pass", rc == 0 and one_line(out) == want, f"rc={rc} {one_line(out)!r} want {want!r}")


def main():
    tmp = tempfile.mkdtemp(prefix="r3audit-")
    # seed subcommand
    rc, out, err = run("seed", "W-09.m0.msb.w8.p25")
    want = f"R3SEED W-09.m0.msb.w8.p25 0x{seed_of('W-09.m0.msb.w8.p25'):08x}"
    case("seed", rc == 0 and out.strip() == want, f"rc={rc} out={out.strip()!r} want {want!r} {err.strip()[-120:]}")
    # good
    nm = "good"
    pre = stim()
    e, d, u, mp, mq = counts(pre, seed_of(nm))
    rc, l1, raw = chk(tmp, nm, pre, hook(pre, seed_of(nm)))
    want = (f"R3AUDIT PASS {nm}: cycles={len(pre)} seed=0x{seed_of(nm):08x} edges={e} delayed={d} undelayed={u} "
            f"multi_r3={mp} multi_pin={mq}")
    case("good-pass", rc == 0 and l1 == want, f"rc={rc} got {l1!r} want {want!r}")
    case("good-exercised", d > 0 and u > 0 and mp != mq, f"edges={e} delayed={d} undelayed={u} multi {mp}/{mq} (self-check of the stimulus)")
    # gz inputs
    pp, rp = os.path.join(tmp, "gz.pins.txt.gz"), os.path.join(tmp, "gz.r3.txt.gz")
    write_pins(pp, hook(pre, seed_of("gz")))
    write_r3(rp, pre, seed_of("gz"))
    rc, out, err = run("check", "--name", "gz", "--pins", pp, "--r3log", rp)
    case("gz-pass", rc == 0 and (one_line(out) or "").startswith("R3AUDIT PASS gz: "), f"rc={rc} {out.strip()[:200]} {err.strip()[-200:]}")
    # broken hooks
    for mode, key in (("off", "rule"), ("d2", "rule"), ("host", "host")):
        nm = f"bad-{mode}"
        rc, l1, raw = chk(tmp, nm, pre, hook(pre, seed_of(nm), mode))
        case(f"{nm}-fail", rc == 1 and l1 is not None and l1.startswith(f"R3AUDIT FAIL {nm}: {key}:"),
             f"rc={rc} {l1!r} {raw.strip()[-160:]}")
    # wrong seed in the header (q made with that wrong seed, so the rule would hold for it)
    nm = "wrongseed"
    ws = seed_of("other")
    rc, l1, raw = chk(tmp, nm, pre, hook(pre, ws), seed_hdr=ws)
    case("seed-fail", rc == 1 and l1 is not None and l1.startswith(f"R3AUDIT FAIL {nm}: seed:"), f"rc={rc} {l1!r}")
    nm = "noseed"
    rc, l1, raw = chk(tmp, nm, pre, pre, seed_hdr=None)
    case("seed-none-fail", rc == 1 and l1 is not None and l1.startswith(f"R3AUDIT FAIL {nm}: seed:"), f"rc={rc} {l1!r}")
    # end lines
    nm = "endd"
    rc, l1, raw = chk(tmp, nm, pre, hook(pre, seed_of(nm)), rend=len(pre) + 1)
    case("end-fail", rc == 1 and l1 is not None and l1.startswith(f"R3AUDIT FAIL {nm}: end:"), f"rc={rc} {l1!r}")
    # rst_n differs in one cycle
    nm = "rst"
    post = hook(pre, seed_of(nm))
    post[200] = (post[200][0], post[200][1], 0)
    rc, l1, raw = chk(tmp, nm, pre, post)
    case("rstn-fail", rc == 1 and l1 is not None and l1.startswith(f"R3AUDIT FAIL {nm}: rstn:"), f"rc={rc} {l1!r}")
    # cycle 0: the hook is off in cycle 0 even if s(0) has bits set
    nm = "c0"
    pre0 = [(0x40 | 0x1F, 0xFF, 0)] + stim()[1:]
    post0 = hook(pre0, seed_of(nm))
    post0[0] = (0x40, 0x00, 0)
    rc, l1, raw = chk(tmp, nm, pre0, post0)
    case("cycle0-fail", rc == 1 and l1 is not None and l1.startswith(f"R3AUDIT FAIL {nm}: rule:") and " cycle 0" in l1,
         f"rc={rc} {l1!r} (s(0) low bits 0x{seed_of(nm) & 0x1FFF:04x})")
    # dutdly must be 0
    nm = "dly"
    rc, l1, raw = chk(tmp, nm, pre, hook(pre, seed_of(nm)), dutdly=1000)
    case("dutdly-fail", rc == 1 and l1 is not None and l1.startswith(f"R3AUDIT FAIL {nm}: dutdly:"), f"rc={rc} {l1!r}")
    # malformed input: no traceback, FAIL input
    nm = "bad-input"
    pp, rp = os.path.join(tmp, "bi.pins.txt"), os.path.join(tmp, "bi.r3.txt")
    write_pins(pp, hook(pre, seed_of(nm)))
    with open(rp, "w") as f:
        f.write(f"# W7-A5 R3 log: n ui uio rstn (hex), change-only; seed 0x{seed_of(nm):08x} dutdly_ps 0 period 20 ns\n0 40 00\nend 400\n")
    rc, out, err = run("check", "--name", nm, "--pins", pp, "--r3log", rp)
    l1 = one_line(out)
    case("input-fail", rc == 1 and l1 is not None and l1.startswith(f"R3AUDIT FAIL {nm}: input:") and "Traceback" not in err,
         f"rc={rc} {l1!r} {err.strip()[-120:]}")
    rc, out, err = run("check", "--name", nm, "--pins", os.path.join(tmp, "nope.txt"), "--r3log", rp)
    l1 = one_line(out)
    case("missing-file-fail", rc == 1 and l1 is not None and l1.startswith(f"R3AUDIT FAIL {nm}: input:"), f"rc={rc} {l1!r}")
    rp2 = os.path.join(tmp, "good.r3.txt")
    rc, out, err = run("check", "--name", "good", "--pins", os.path.join(tmp, "nope.txt"), "--r3log", rp2)
    l1 = one_line(out)
    case("missing-pins-fail", rc == 1 and l1 is not None and l1.startswith("R3AUDIT FAIL good: input: pin log"), f"rc={rc} {l1!r}")
    # X values: an x byte on both sides where the rule picks it -> PASS; an x only in the pin log -> FAIL rule
    nm = next(f"xok{i}" for i in range(100000) if xs(seed_of(f"xok{i}")) & 0x1FE0 == 0)   # s(1) leaves uio alone
    prex = stim(every=5)
    postx = hook(prex, seed_of(nm))
    rext = {0: "40 xx 0"}
    pext = {0: "40 xx 00 00 00 0"}
    rc, l1, raw = chk(tmp, nm, prex, postx, rextra=rext, pextra=pext)
    case("x-same-pass", rc == 0 and l1 is not None and l1.startswith(f"R3AUDIT PASS {nm}: "), f"rc={rc} {l1!r} {raw.strip()[-200:]}")
    nm = "xbad"
    postx = hook(prex, seed_of(nm))
    pext = {300: f"{postx[300][0]:02x} xx 00 00 00 1"}
    rc, l1, raw = chk(tmp, nm, prex, postx, pextra=pext)
    case("x-only-pins-fail", rc == 1 and l1 is not None and l1.startswith(f"R3AUDIT FAIL {nm}: rule:"), f"rc={rc} {l1!r}")
    # added after the red job w7a5-red-20261215055254 (G-C control W-09.m0.msb.w8.p25): uio is xx in cycle 0 on both
    # sides; in cycle 1 the hook gives p(0) = x on the selected uio bits only, and the simulator prints a nibble with
    # some x bits as 'X' (all x: 'x'); the audit must compare at that resolution -> PASS; '00' there -> FAIL rule
    def render(val, unk, width):
        out = ""
        for k in range(width // 4 - 1, -1, -1):
            u = (unk >> (4 * k)) & 0xF
            out += "x" if u == 0xF else "X" if u else f"{(val >> (4 * k)) & 0xF:x}"
        return out
    nm = "W-09.m0.msb.w8.p25"
    s1 = xs(seed_of(nm))
    selu = (s1 >> 5) & 0xFF
    prex = stim(every=5)
    postx = hook(prex, seed_of(nm))
    tok = render(postx[1][1] & ~selu, selu, 8)
    rext = {0: "40 xx 0"}
    pext = {0: "40 xx 00 00 00 0", 1: f"{postx[1][0]:02x} {tok} 00 00 00 {postx[1][2]:x}"}
    rc, l1, raw = chk(tmp, nm, prex, postx, rextra=rext, pextra=pext)
    case("x-partial-pass", rc == 0 and l1 is not None and l1.startswith(f"R3AUDIT PASS {nm}: "),
         f"rc={rc} {l1!r} (cycle 1 uio {tok}, s(1) uio bits 0x{selu:02x}) {raw.strip()[-200:]}")
    pext = {0: "40 xx 00 00 00 0", 1: f"{postx[1][0]:02x} 00 00 00 00 {postx[1][2]:x}"}
    rc, l1, raw = chk(tmp, nm, prex, postx, rextra=rext, pextra=pext)
    case("x-partial-wrong-fail", rc == 1 and l1 is not None and l1.startswith(f"R3AUDIT FAIL {nm}: rule: cycle 1 "),
         f"rc={rc} {l1!r}")
    # 'all' mode: three tests (two good, one bad), one of them without any vpin edge
    d = os.path.join(tmp, "all")
    os.makedirs(os.path.join(d, "rec"))
    os.makedirs(os.path.join(d, "r3"))
    flat = [(0x40 | ((c // 2) % 2 << 7), 0, 0 if c < 3 else 1) for c in range(100)]
    tests = [("t1", pre, hook(pre, seed_of("t1"))), ("t2", flat, hook(flat, seed_of("t2"))),
             ("t3", pre, hook(pre, seed_of("t3"), "d2"))]
    for t, a, b in tests:
        os.makedirs(os.path.join(d, "rec", t))
        write_pins(os.path.join(d, "rec", t, "pins.txt.gz"), b)
        write_r3(os.path.join(d, "r3", t + ".txt.gz"), a, seed_of(t))
    with open(os.path.join(d, "tests.txt"), "w") as f:
        f.write("# list\nt1\nt2\nt3\n")
    rc, out, err = run("all", "--tests", os.path.join(d, "tests.txt"), "--records", os.path.join(d, "rec"),
                       "--r3logs", os.path.join(d, "r3"))
    last = (out.strip().splitlines() or [""])[-1]
    e1, d1, u1, mp1, mq1 = counts(pre, seed_of("t1"))
    want = (f"R3AUDIT SUMMARY tests=3 pass=2 fail=1 edges={e1} delayed={d1} undelayed={u1} noedge=1 "
            f"multi_r3={mp1} multi_pin={mq1}")
    nl = sum(1 for x in out.splitlines() if x.startswith("R3AUDIT ") and not x.startswith("R3AUDIT SUMMARY"))
    case("all-summary", rc == 1 and last == want and nl == 3, f"rc={rc} last={last!r} want {want!r} lines={nl}")
    with open(os.path.join(d, "tests.txt"), "w") as f:
        f.write("t1\nt2\n")
    rc, out, err = run("all", "--tests", os.path.join(d, "tests.txt"), "--records", os.path.join(d, "rec"),
                       "--r3logs", os.path.join(d, "r3"))
    last = (out.strip().splitlines() or [""])[-1]
    case("all-green", rc == 0 and last.startswith("R3AUDIT SUMMARY tests=2 pass=2 fail=0 "), f"rc={rc} {last!r}")
    with open(os.path.join(d, "tests.txt"), "w") as f:
        f.write("t2\n")
    rc, out, err = run("all", "--tests", os.path.join(d, "tests.txt"), "--records", os.path.join(d, "rec"),
                       "--r3logs", os.path.join(d, "r3"))
    last = (out.strip().splitlines() or [""])[-1]
    case("all-not-exercised", rc == 1 and last.startswith("R3AUDIT SUMMARY tests=1 pass=1 fail=0 edges=0 "),
         f"rc={rc} {last!r} (no delayed edge in the whole list: not green)")
    with open(os.path.join(d, "tests.txt"), "w") as f:
        f.write("t1\nt9\n")
    rc, out, err = run("all", "--tests", os.path.join(d, "tests.txt"), "--records", os.path.join(d, "rec"),
                       "--r3logs", os.path.join(d, "r3"))
    last = (out.strip().splitlines() or [""])[-1]
    case("all-missing", rc == 1 and last.startswith("R3AUDIT SUMMARY tests=2 pass=1 fail=1 ")
         and any(x.startswith("R3AUDIT FAIL t9: input:") for x in out.splitlines()), f"rc={rc} {last!r}")
    a5f(tmp)
    nf = sum(1 for x in RESULTS if not x)
    print(f"R3AUDITTEST SUMMARY ok={len(RESULTS) - nf} fail={nf}")
    return 0 if nf == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

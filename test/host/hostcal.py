#!/usr/bin/env python3
"""W7-P1 calibration verdict of the cocotb host (isa A.2.4 table, isa:10131-10137 at w6 373eea05; design v1 §6.2 rule
"known-bad must fail, known-good must pass"). Contract: docs/plans/w7-p1/README.md §contract.

  python3 test/host/hostcal.py --h0 test/host/H0.txt good=RES bad_setup=RES bad_early=RES

RES is the result.json of one H0 run (host_tests.py): {"setting", "layer", "seed", "params", "complete", "chip",
"applied", "tests": {name: {"pass": bool, "reason": str}}}. Prints one line
  HOSTCAL SUMMARY layer=L seed=S T_ns=T N=n good=pass(k/n) bad_setup=fail(k/n:names) bad_early=fail(k/n:names) verdict=OK|FAIL
(with " why=..." on FAIL); exit 0 only on verdict=OK, 1 on FAIL (every malformed input included: unreadable or
non-JSON file, duplicate JSON keys, wrong shapes, a duplicate or empty H0 list; never a crash without this line),
2 only on a usage error (the command line itself).
verdict=OK only if: the three settings are all there, each run is complete and ran exactly the H0 list, with layer on,
the same integer seed, the run's chip clock measured in the simulation ("applied" clk_ps: 20 or 25 ns, the A.2.2
columns, the same in all three files; W7-A1c, ruling W7-28) with the host's T equal to it and D_spi = 8, the measured
SCK period 8 T and frame gap 12 T (isa 10.7.1: G = t_CSH + t_CSW = 12 cycles at D = 8), parameters that are the
A.2.4 parameters of its setting at that T (checked against the table here and
against delays.params of the seed; an extra params key is a difference), the delays the bench APPLIED in that run
("applied", measured in the simulation by host_tests.measure_applied: every pin delay rise and fall, t_io, and the
16 sample times against the pad SCK rises) equal to the reported parameters and to the A.2.4 table here (W7-A1,
MAIN-NOTE-20261206 finding 4), and the chip field naming the P view of the pin and its design ID, the same in all
three files; the good host passes every H0 test; each bad host fails at least one H0 test. Extra top-level keys and
extra keys inside a test entry are ignored; an extra key inside "params", "applied" or "chip" is FAIL. Usage error
(exit 2, no SUMMARY line) = no slot argument at all (fewer than three words), no --h0 first, or a word without '=';
a missing slot with at least one slot given is FAIL exit 1 (W7-A1 README §contract-hostcal, MAIN-NOTE-20261207)."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import delays  # noqa: E402

PERIODS = (20000, 25000)        # A.2.2 columns (50 MHz, 40 MHz), written here


def read_h0(path):
    names = []
    with open(path) as f:
        for line in f:
            s = line.split("#", 1)[0].strip()
            if s:
                names.append(s.split()[0])
    if len(set(names)) != len(names):
        raise ValueError(f"{path}: duplicate test names")
    return names


def a24_errors(st, p, T):
    """the A.2.4 table at the run's clock period T, written out here (not taken from delays.py)."""
    e = []
    for k in ("d_sck_ps", "d_cs_ps", "d_mosi_ps"):
        if not (isinstance(p.get(k), int) and 10000 <= p[k] <= 20000):
            e.append(f"{st}:{k}={p.get(k)} not 10-20ns")
    if isinstance(p.get("d_sck_ps"), int) and isinstance(p.get("d_mosi_ps"), int) and \
            abs(p["d_sck_ps"] - p["d_mosi_ps"]) > 5000:
        e.append(f"{st}:skew {p['d_sck_ps'] - p['d_mosi_ps']}ps > 5ns")
    want = {"good": (20000, "edge", 0), "bad_setup": ((8 - 2) * T + 10000, "edge", 0),
            "bad_early": (20000, "early", 2 * T - 10000)}[st]
    got = (p.get("t_io_ps"), p.get("sample"), p.get("sample_offset_ps"))
    if got != want:
        e.append(f"{st}:(t_io,sampler,offset)={got} not {want}")
    if p.get("t_ps") != T:
        e.append(f"{st}:t_ps={p.get('t_ps')} is not the run's clock {T} ps")
    if p.get("d_spi") != 8:
        e.append(f"{st}:D_spi={p.get('d_spi')} not 8")
    return e


CHIP = {"design_id": "0x25F40EC8", "view": "docs/plans/w6-f3pre/P/protoemu_chip.v",
        "view_sha256": "748143bac9a76057481cc7e4c78d000dc291d865780a8805a327e05bba135622"}   # RTL pin 73915844
APPLIED_KEYS = ("d_cs_fall", "d_cs_rise", "d_sck_rise", "d_sck_fall", "d_mosi_rise", "d_mosi_fall", "t_io",
                "sample_minus_pad_rise_ps", "clk_ps", "sck_period_ps", "gap_ps")
SCALARS = ("d_cs_fall", "d_cs_rise", "d_sck_rise", "d_sck_fall", "d_mosi_rise", "d_mosi_fall", "t_io",
           "clk_ps", "sck_period_ps", "gap_ps")


def _no_dup(pairs):
    keys = [k for k, _ in pairs]
    dup = sorted({k for k in keys if keys.count(k) > 1})
    if dup:
        raise ValueError(f"duplicate JSON keys {dup}")
    return dict(pairs)


def _is_int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def run_clock(res):
    """(T, errors): the chip clock period measured in the run (applied clk_ps), the same in every file"""
    clks, e = {}, []
    for st, r in res.items():
        a = r.get("applied")
        c = a.get("clk_ps") if isinstance(a, dict) else None
        if not _is_int(c) or c not in PERIODS:
            e.append(f"{st}:measured clock {c!r} ps is not one of {PERIODS}")
        else:
            clks[st] = c
    if len(set(clks.values())) > 1:
        e.append(f"measured clocks differ between the files {clks}")
    return (next(iter(clks.values())) if len(set(clks.values())) == 1 and not e else None), e


def applied_errors(st, a, p, T):
    """the measured delays of a run against its reported parameters and the A.2.4 table at T (written out here)"""
    if not isinstance(a, dict) or any(k not in a for k in APPLIED_KEYS):
        return [f"{st}:applied delays missing or incomplete"]
    extra = sorted(k for k in a if k not in APPLIED_KEYS)
    if extra:                                   # MAIN-NOTE-20261207 item 3: as "chip" and "params", no extra key
        return [f"{st}:applied has extra keys {extra[:4]}"]
    e = []
    for k in SCALARS:
        if not _is_int(a[k]):
            e.append(f"{st}:applied {k}={a[k]!r} not measured")
    smp = a["sample_minus_pad_rise_ps"]
    if not (isinstance(smp, list) and len(smp) == 16 and all(_is_int(x) for x in smp)):
        e.append(f"{st}:applied sample times: {len(smp) if isinstance(smp, list) else smp!r} of 16")
    if e:
        return e
    for pin in ("cs", "sck", "mosi"):
        for edge in ("rise", "fall"):
            k = f"d_{pin}_{edge}"
            if a[k] != p.get(f"d_{pin}_ps"):
                e.append(f"{st}:applied {k}={a[k]}ps, reported {p.get(f'd_{pin}_ps')}ps")
            if not 10000 <= a[k] <= 20000:
                e.append(f"{st}:applied {k}={a[k]}ps not 10-20ns")
    if a["sck_period_ps"] != 8 * T:
        e.append(f"{st}:applied sck_period={a['sck_period_ps']}ps, D_spi T = {8 * T}ps")
    if a["gap_ps"] != 12 * T:
        e.append(f"{st}:applied gap={a['gap_ps']}ps (last SCK rise to the next CS_n fall), G = 12 T = {12 * T}ps")
    if abs(a["d_sck_rise"] - a["d_mosi_rise"]) > 5000:
        e.append(f"{st}:applied SCK-MOSI skew {a['d_sck_rise'] - a['d_mosi_rise']}ps > 5ns")
    want_tio = {"good": 20000, "bad_setup": (8 - 2) * T + 10000, "bad_early": 20000}[st]
    if a["t_io"] != want_tio or a["t_io"] != p.get("t_io_ps"):
        e.append(f"{st}:applied t_io={a['t_io']}ps, A.2.4 {want_tio}ps, reported {p.get('t_io_ps')}ps")
    d_sck = a["d_sck_rise"]
    want_off = (2 * T - 10000) - 8 * T - d_sck if st == "bad_early" else -d_sck
    bad = [r for r, x in enumerate(smp) if x != want_off]
    if bad:
        e.append(f"{st}:applied sampler: bits {bad[:4]} sampled {smp[bad[0]]}ps from their pad rise, A.2.4 {want_off}ps")
    return e


def verdict(h0_path, paths):
    """(ok, line) for the result files paths {setting: path}."""
    why = []
    try:
        h0 = read_h0(h0_path)
        if not h0:
            raise ValueError("empty H0 list")
    except (OSError, ValueError) as ex:
        h0 = []
        why.append(f"H0 list: {ex}")
    n = len(h0)
    res = {}
    for st in delays.SETTINGS:
        if st not in paths:
            why.append(f"{st}:missing")
            continue
        try:
            with open(paths[st]) as f:
                r = json.load(f, object_pairs_hook=_no_dup)
        except (OSError, ValueError) as ex:
            why.append(f"{st}:unreadable({ex.__class__.__name__}: {str(ex)[:80]})")
            continue
        shape = [] if isinstance(r, dict) else ["not an object"]
        if not shape:
            for k, typ in (("params", dict), ("tests", dict)):
                if not isinstance(r.get(k), typ):
                    shape.append(f"{k} is not an object")
            if isinstance(r.get("tests"), dict):
                shape += [f"test {t} is not an object" for t, v in r["tests"].items() if not isinstance(v, dict)]
        if shape:
            why.append(f"{st}:shape: {', '.join(shape[:3])}")
            continue
        res[st] = r
    for st in paths:
        if st not in delays.SETTINGS:
            why.append(f"{st}:unknown setting")
    layers = sorted({str(r.get("layer")) for r in res.values()})
    seeds = sorted({str(r.get("seed")) for r in res.values()})
    if len(seeds) > 1:
        why.append(f"seeds differ {seeds}")
    if res and layers != ["on"]:
        why.append(f"layer {','.join(layers)}")
    T, cerr = run_clock(res)
    why += cerr
    chips = {json.dumps(r.get("chip"), sort_keys=True) for r in res.values()}
    if len(chips) > 1:
        why.append("chip fields differ between the files")
    parts = {}
    for st in delays.SETTINGS:
        r = res.get(st)
        if r is None:
            parts[st] = "missing"
            continue
        if r.get("setting") != st:
            why.append(f"{st}:file says setting {r.get('setting')}")
        if r.get("complete") is not True:
            why.append(f"{st}:incomplete")
        if r.get("chip") != CHIP:
            why.append(f"{st}:chip {r.get('chip')!r} is not the P view of the pin {CHIP}")
        if not _is_int(r.get("seed")):
            why.append(f"{st}:seed {r.get('seed')!r} is not an integer")
        tests = r["tests"]
        if sorted(tests) != sorted(h0):
            miss = [t for t in h0 if t not in tests]
            extra = [t for t in tests if t not in h0]
            why.append(f"{st}:tests differ from H0 (missing {miss}, extra {extra})")
        p = r["params"]
        if r.get("layer") == "on" and T is not None:
            why += a24_errors(st, p, T)
            if _is_int(r.get("seed")):
                try:
                    delays.use_period(T)
                    if p != delays.params(st, delays.draw(r["seed"]), "on"):
                        why.append(f"{st}:params are not those of seed {r.get('seed')} at T = {T} ps")
                except (ValueError, TypeError) as ex:
                    why.append(f"{st}:seed {r.get('seed')!r}: {ex}")
            why += applied_errors(st, r.get("applied"), p, T)
        fails = [t for t in h0 if not tests.get(t, {}).get("pass") is True]
        passes = [t for t in h0 if t not in fails]
        if st == "good":
            parts[st] = f"pass({len(passes)}/{n})"
            if fails:
                why.append(f"good fails {','.join(fails)}")
        else:
            parts[st] = f"fail({len(fails)}/{n}:{','.join(fails) or 'none'})"
            if not fails:
                why.append(f"{st} passes every H0 test")
    ok = not why
    tns = f"{T / 1000:.1f}" if T else "-"
    line = (f"HOSTCAL SUMMARY layer={','.join(layers) or '-'} seed={','.join(seeds) or '-'} T_ns={tns} N={n} "
            + " ".join(f"{st}={parts[st]}" for st in delays.SETTINGS)
            + f" verdict={'OK' if ok else 'FAIL'}" + ("" if ok else " why=" + "; ".join(why)))
    return ok, line


def main(argv):
    if len(argv) < 3 or argv[0] != "--h0":
        print(__doc__)
        return 2
    paths = {}
    for a in argv[2:]:
        if "=" not in a:
            print(f"hostcal: bad argument {a!r}")
            return 2
        k, v = a.split("=", 1)
        paths[k] = v
    ok, line = verdict(argv[1], paths)
    print(line)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

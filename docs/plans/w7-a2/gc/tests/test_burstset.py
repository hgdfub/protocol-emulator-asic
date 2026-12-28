#!/usr/bin/env python3
"""W7-A1d item 1 offline tests (role 乙; docs/plans/w7-a1d/README.md §1): the burst-only set of the G-C UART rows,
derived from each row's own parameters with the link load of isa 10.7.3 (frozen at A1; isa.md at w7 4ae87513, the
file last changed in da886fa2). Expected values are written here from the spec text, not from the script:
  - isa:9547-9554, the 3 Mbaud table: characters/s, U receive and transmit at 50 / 40 MHz (0.1 %), the sustained
    columns and every G bound in brackets (120 q b - 1,152 at 50 MHz, 96 q b - 1,152 at 40 MHz, isa:9543-9545);
  - isa:9564-9568 (and decision row 6, isa:11594): the burst-only rows at 3 Mbaud;
  - isa:9541: U = 8.73 / (q b) at 50 MHz, 10.9125 / (q b) at 40 MHz.
One PASS/FAIL line per test, then "BURSTSET-OFFLINE SUMMARY pass=N fail=M"; exit 1 on any failure.
  BURST_IMPL=DIR  import burstset from DIR (default: the gc directory) - the planted wrong formulas of
                  docs/plans/w7-a1d/plants/ are run this way and must make this suite red.
Run locally only through tools/hostguard/hostguard.sh."""
import os
import subprocess
import sys
import tempfile
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
GC = os.path.dirname(HERE)
REPO = os.path.abspath(os.path.join(GC, "..", "..", "..", ".."))
IMPL = os.path.abspath(os.environ.get("BURST_IMPL", GC))
sys.path.insert(0, IMPL)
RESULTS = []


def test(fn):
    RESULTS.append(fn)
    return fn


def eq(got, want, what=""):
    if got != want:
        raise AssertionError(f"{what}: got {got!r}, expected {want!r}")


def pct(u):
    """U as the table prints it: per cent, one decimal (round half up on the exact value)"""
    return float(f"{u * 100 + 1e-9:.1f}")


# isa:9549-9554: format, b, characters/s, U rx 50/40, U tx 50/40, q_tx
TABLE = [
    ("5N1", 7, 428571, 124.7, 155.9, 62.4, 77.9, 2),
    ("7N1", 9, 333333, 97.0, 121.3, 48.5, 60.6, 2),
    ("8N1", 10, 300000, 87.3, 109.1, 43.7, 54.6, 2),
    ("8E1", 11, 272727, 79.4, 99.2, 39.7, 49.6, 2),
    ("8N2", 11, 272727, 79.4, 99.2, 39.7, 49.6, 2),
    ("9E1", 12, 250000, 72.8, 90.9, 72.8, 90.9, 1),
    ("9E2", 13, 230769, 67.2, 83.9, 67.2, 83.9, 1),
]
# isa:9549-9554 sustained columns: (format, clock MHz) -> set of sustained directions
SUSTAINED = {
    ("5N1", 50): {"tx"}, ("5N1", 40): {"tx"},
    ("7N1", 50): {"tx"}, ("7N1", 40): {"tx"},
    ("8N1", 50): {"tx", "rx"}, ("8N1", 40): {"tx"},
    ("8E1", 50): {"tx", "rx"}, ("8E1", 40): {"tx"},
    ("8N2", 50): {"tx", "rx"}, ("8N2", 40): {"tx"},
    ("9E1", 50): {"tx", "rx"}, ("9E1", 40): set(),
    ("9E2", 50): {"tx", "rx"}, ("9E2", 40): {"tx", "rx"},
}
# G bounds in brackets (cycles), isa:9549-9554; None where the table gives none (burst only)
GBOUND = {
    ("5N1", 50, "tx"): 528, ("5N1", 40, "tx"): 192,
    ("7N1", 50, "tx"): 1008, ("7N1", 40, "tx"): 576,
    ("8N1", 50, "rx"): 48, ("8N1", 50, "tx"): 1248, ("8N1", 40, "tx"): 768,
    ("8E1", 50, "rx"): 168, ("8E1", 50, "tx"): 1488, ("8E1", 40, "tx"): 960,
    ("9E1", 50, "rx"): 288, ("9E1", 50, "tx"): 288, ("9E1", 40, "rx"): 0, ("9E1", 40, "tx"): 0,
    ("9E2", 50, "rx"): 408, ("9E2", 50, "tx"): 408, ("9E2", 40, "rx"): 96, ("9E2", 40, "tx"): 96,
}
GBOUND.update({("8N2",) + k[1:]: v for k, v in GBOUND.items() if k[0] == "8E1"})     # one table row "8E1, 8N2"
FMT = {"5N1": (5, "none", 1), "7N1": (7, "none", 1), "8N1": (8, "none", 1), "8E1": (8, "even", 1),
       "8N2": (8, "none", 2), "9E1": (9, "even", 1), "9E2": (9, "even", 2)}
CLK = {50: 20, 40: 25}


@test
def table_cells_isa_9547_9554():
    import burstset as bs
    for fmt, b, cps, rx50, rx40, tx50, tx40, qtx in TABLE:
        n, par, st = FMT[fmt]
        eq(bs.frame_bits(n, par, st), b, f"{fmt} b")
        eq(bs.q_of("tx", n), qtx, f"{fmt} q transmit")
        eq(bs.q_of("rx", n), 1, f"{fmt} q receive")
        eq(int(3_000_000 / b), cps, f"{fmt} characters/s")
        for mhz, want_rx, want_tx in ((50, rx50, tx50), (40, rx40, tx40)):
            clk = CLK[mhz]
            eq(pct(bs.load(3_000_000, b, 1, clk)), want_rx, f"{fmt} U receive {mhz} MHz")
            eq(pct(bs.load(3_000_000, b, qtx, clk)), want_tx, f"{fmt} U transmit {mhz} MHz")
            got = {d for d in ("tx", "rx")
                   if bs.classify_params(d, n, par, st, 3_000_000, clk)["cls"] == "sustained"}
            eq(got, SUSTAINED[(fmt, mhz)], f"{fmt} sustained directions at {mhz} MHz")
            for d in ("tx", "rx"):
                gb = bs.g_bound(3_000_000, b, bs.q_of(d, n), clk)
                want = GBOUND.get((fmt, mhz, d))
                if want is None:
                    if gb >= 0:
                        raise AssertionError(f"{fmt} {d} {mhz} MHz: G bound {gb} >= 0 but the table has none")
                else:
                    eq(round(gb), want, f"{fmt} {d} {mhz} MHz G bound")


@test
def closed_forms_isa_9541():
    """U = 8.73/(q b) at 50 MHz and 10.9125/(q b) at 40 MHz, for every b in 7..13 and q in 1, 2"""
    import burstset as bs
    for b in range(7, 14):
        for q in (1, 2):
            for clk, k in ((20, 8.73), (25, 10.9125)):
                u = bs.load(3_000_000, b, q, clk)
                if abs(u - k / (q * b)) > 1e-12:
                    raise AssertionError(f"b={b} q={q} clk={clk}: U {u} vs {k}/(q b) = {k / (q * b)}")


@test
def burst_only_rows_named_in_isa_9566_9568():
    """'Burst-only are receive 5N1 and 7N1 at 50 MHz, and receive 5N1 to 9E1 and transmit 9E1 at 40 MHz'"""
    import burstset as bs
    burst = set()
    for fmt in FMT:
        n, par, st = FMT[fmt]
        for mhz in (50, 40):
            for d in ("tx", "rx"):
                if bs.classify_params(d, n, par, st, 3_000_000, CLK[mhz])["cls"] == "burst":
                    burst.add((fmt, mhz, d))
    want = {("5N1", 50, "rx"), ("7N1", 50, "rx"), ("5N1", 40, "rx"), ("7N1", 40, "rx"), ("8N1", 40, "rx"),
            ("8E1", 40, "rx"), ("8N2", 40, "rx"), ("9E1", 40, "rx"), ("9E1", 40, "tx")}
    eq(burst, want, "burst-only rows")


@test
def boundary_is_at_most_0_9():
    """'at most 0.9' is sustained: U = 0.9 exactly is sustained, 0.9 + 1e-9 is burst (isa:9562-9564)"""
    import burstset as bs
    eq(bs.cls_of(0.9), "sustained", "U = 0.9")
    eq(bs.cls_of(0.9 + 1e-9), "burst", "U > 0.9")


@test
def keys_parsed_from_the_row():
    import burstset as bs
    eq(bs.parse_key("W-04.r03.5N2.3M.p25"),
       {"cid": "W-04", "direction": "rx", "n": 5, "parity": "none", "stop": 2, "baud": 3_000_000, "clk": 25}, "W-04")
    eq(bs.parse_key("W-02.9E1.3M.p25"),
       {"cid": "W-02", "direction": "tx", "n": 9, "parity": "even", "stop": 1, "baud": 3_000_000, "clk": 25}, "W-02")
    eq(bs.parse_key("W-02c.8N1.3M.p20.0x10AB")["baud"], 3_000_000, "W-02c")
    eq(bs.parse_key("W-05.9E1.3M.p20.ph3of4")["direction"], "rx", "W-05")
    eq(bs.parse_key("W-01.r16.9O1.9k6.p20")["baud"], 9600, "9k6")
    eq(bs.parse_key("W-06b.8N1.115k2.p25")["baud"], 115200, "115k2")
    for bad in ("W-09.8N1.3M.p20", "W-04.r03.5X2.3M.p25", "W-04.r03.5N2.2M.p25", "W-04.r03.5N2.3M.p33"):
        try:
            bs.parse_key(bad)
        except ValueError:
            continue
        raise AssertionError(f"{bad}: accepted")


@test
def the_two_a1c_rows_and_two_passing_burst_rows():
    """W7-A1c README §5, §6 item 2: W-02.9E1.3M.p25 (90.9 %), W-04.r03.5N2.3M.p25 (b = 8: 136.4 %),
    W-04.r07.6O1.3M.p20 (b = 9 at 50 MHz: 97.0 %), W-04.r11.7E2.3M.p25 (b = 11 at 40 MHz: 99.2 %) are burst only;
    W-02.9E1.3M.p20 (72.8 %) and W-08.9E2.3M.p25 (83.9 %) are sustained"""
    import burstset as bs
    for key, cls, u in (("W-02.9E1.3M.p25", "burst", 90.9), ("W-04.r03.5N2.3M.p25", "burst", 136.4),
                        ("W-04.r07.6O1.3M.p20", "burst", 97.0), ("W-04.r11.7E2.3M.p25", "burst", 99.2),
                        ("W-02.9E1.3M.p20", "sustained", 72.8), ("W-08.9E2.3M.p25", "sustained", 83.9)):
        r = bs.classify(key)
        eq((r["cls"], pct(r["U"])), (cls, u), key)


@test
def every_listed_row_and_the_list_file():
    """every row of lists/uart.txt is classified (none skipped, none picked by hand); lists/burst.txt holds exactly the
    burst-only rows with their reason; the rows not at 3 Mbaud are all sustained (U <= 0.3 at 1 Mbaud)"""
    import burstset as bs
    rows = bs.derive(os.path.join(GC, "lists", "uart.txt"))
    keys = [k.split()[0] for k in open(os.path.join(GC, "lists", "uart.txt")) if k.split() and not k.startswith("#")]
    eq([r["key"] for r in rows], keys, "rows in list order")
    for r in rows:
        if r["baud"] != 3_000_000 and r["cls"] != "sustained":
            raise AssertionError(f"{r['key']}: {r['cls']} below 3 Mbaud")
    want = [r["key"] for r in rows if r["cls"] == "burst"]
    got = bs.read_burst_list(os.path.join(GC, "lists", "burst.txt"))
    eq(list(got), want, "lists/burst.txt keys")
    for k in want:
        r = [x for x in rows if x["key"] == k][0]
        eq(got[k], bs.reason(r), f"{k} reason")
        if "isa 10.7.3" not in got[k] or "burst only: U = " not in got[k]:
            raise AssertionError(f"{k}: reason {got[k]!r}")


@test
def check_mode_red_on_an_edited_list():
    """burstset.py --check exits 1 when the burst list differs from the derivation (one row removed)"""
    src = open(os.path.join(GC, "lists", "burst.txt")).read().splitlines(True)
    body = [i for i, l in enumerate(src) if l.strip() and not l.startswith("#")]
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "burst.txt")
        with open(p, "w") as f:
            f.writelines(l for i, l in enumerate(src) if i != body[0])
        r = subprocess.run([sys.executable, "-I", os.path.join(IMPL, "burstset.py"), "--list",
                            os.path.join(GC, "lists", "uart.txt"), "--check", p], capture_output=True, text=True,
                           timeout=120)
        eq(r.returncode, 1, "rc on an edited list: " + r.stdout[-300:])
        r = subprocess.run([sys.executable, "-I", os.path.join(IMPL, "burstset.py"), "--list",
                            os.path.join(GC, "lists", "uart.txt"), "--check", os.path.join(GC, "lists", "burst.txt")],
                           capture_output=True, text=True, timeout=120)
        eq(r.returncode, 0, "rc on the committed list: " + r.stdout[-300:])


@test
def parameters_agree_with_the_case_module():
    """the key's parameters equal the case's (test/proto_model/uartcases.all_cases(), the list's generator):
    direction, data bits, parity, stop bits, baud, clock"""
    import burstset as bs
    sys.path.insert(0, os.path.join(REPO, "test", "proto_model"))
    import uartcases
    cases = {c.run: c for c in uartcases.all_cases()}
    for key in [k.split()[0] for k in open(os.path.join(GC, "lists", "uart.txt")) if k.split() and not k.startswith("#")]:
        c = cases[key]
        p = bs.parse_key(key)
        eq((p["direction"], p["n"], p["parity"], p["stop"], p["baud"], p["clk"]),
           (c.direction, c.n, c.parity, c.stop, c.baud, c.clk), key)


def main():
    p = f = 0
    for fn in RESULTS:
        try:
            fn()
            print(f"PASS {fn.__name__}")
            p += 1
        except Exception as e:  # noqa: BLE001 - every failure is reported, none swallowed
            print(f"FAIL {fn.__name__}: {type(e).__name__}: {e}")
            traceback.print_exc(limit=2, file=sys.stdout)
            f += 1
    print(f"BURSTSET-OFFLINE SUMMARY pass={p} fail={f} impl={IMPL}")
    return 0 if f == 0 and p > 0 else 1


if __name__ == "__main__":
    sys.exit(main())

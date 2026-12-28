#!/usr/bin/env python3
"""W7-A1 tests of the tightened calibration check (test/host/hostcal.py) for the findings of role 丁 in
docs/plans/w7-a1/MAIN-NOTE-20261206.txt (300325e2): 1 duplicate keys, 2 malformed inputs never crash without a FAIL
line, 3 the seed must be an integer, 4 the delays the bench APPLIED (measured in the simulation, result field
"applied") are checked for every setting, 5 extra keys and the chip-view field ("chip"). Written from the note, not
from 丁's inputs. One PASS/FAIL line per test, then "HOSTCAL-A1 SUMMARY pass=N fail=M"; exit 1 on any failure.
  HOST_IMPL=DIR   import delays and hostcal from DIR (default test/host)
Run locally only through tools/hostguard/hostguard.sh."""
import contextlib
import io
import json
import os
import sys
import tempfile
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.environ.get("HOST_IMPL", os.path.dirname(HERE))))
import delays  # noqa: E402
import hostcal  # noqa: E402

T = 25000
SEED = 20261206
H0 = ["status_byte", "refused_busy", "design_id"]
CHIP = {"design_id": "0x25F40EC8", "view": "docs/plans/w6-f3pre/P/protoemu_chip.v",
        "view_sha256": "748143bac9a76057481cc7e4c78d000dc291d865780a8805a327e05bba135622"}
TIO = {"good": 20000, "bad_setup": (8 - 2) * T + 10000, "bad_early": 20000}
RESULTS = []


def test(fn):
    RESULTS.append(fn)
    return fn


def applied(st, p, t_io=None, sampler=None):
    """what the in-simulation measurement reports when the bench applies exactly A.2.4 (written here from the A.2.4
    table: edge sampler = own host rise = pad rise - d_sck; early sampler = preceding rise + 2T - 10 ns =
    pad rise - 8 T + 40 ns - d_sck)"""
    smp = sampler or ("early" if st == "bad_early" else "edge")
    off = -p["d_sck_ps"] if smp == "edge" else (2 * T - 10000) - 8 * T - p["d_sck_ps"]
    return {"d_cs_fall": p["d_cs_ps"], "d_cs_rise": p["d_cs_ps"], "d_sck_rise": p["d_sck_ps"],
            "d_sck_fall": p["d_sck_ps"], "d_mosi_rise": p["d_mosi_ps"], "d_mosi_fall": p["d_mosi_ps"],
            "t_io": TIO[st] if t_io is None else t_io, "sample_minus_pad_rise_ps": [off] * 16,
            "clk_ps": T, "sck_period_ps": 8 * T, "gap_ps": 12 * T}      # W7-A1c: the measured clock, SCK period, gap


def res(st, outcomes):
    p = delays.params(st, delays.draw(SEED), "on")
    return {"setting": st, "layer": "on", "seed": SEED, "params": p, "complete": True, "chip": dict(CHIP),
            "applied": applied(st, p), "tests": {t: {"pass": outcomes.get(t, True), "reason": ""} for t in H0}}


def good_set():
    return {"good": res("good", {}), "bad_setup": res("bad_setup", {"status_byte": False}),
            "bad_early": res("bad_early", {"design_id": False})}


def run(files, h0_text=None, raw=None):
    """hostcal.main on files {slot: obj} (raw: {slot: text} written as is); -> (rc, stdout, crashed)"""
    with tempfile.TemporaryDirectory() as td:
        h0 = os.path.join(td, "H0.txt")
        with open(h0, "w") as f:
            f.write(h0_text if h0_text is not None else "\n".join(H0) + "\n")
        args = ["--h0", h0]
        for st, obj in files.items():
            pth = os.path.join(td, st + ".json")
            with open(pth, "w") as f:
                f.write(raw[st] if raw and st in raw else json.dumps(obj))
            args.append(f"{st}={pth}")
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                rc = hostcal.main(args)
            return rc, out.getvalue(), None
        except Exception as e:  # noqa: BLE001 - a crash is what some tests look for
            return None, out.getvalue(), f"{type(e).__name__}: {e}"


def must_fail(what, rc, out, crash):
    if crash:
        raise AssertionError(f"{what}: crashed ({crash}) without a FAIL line")
    lines = [l for l in out.splitlines() if l.startswith("HOSTCAL SUMMARY")]
    if rc != 1 or len(lines) != 1 or "verdict=FAIL" not in lines[0]:
        raise AssertionError(f"{what}: rc={rc} out={out.strip()[:300]!r}")


def must_pass(what, rc, out, crash):
    if crash or rc != 0 or "verdict=OK" not in out:
        raise AssertionError(f"{what}: rc={rc} crash={crash} out={out.strip()[:300]!r}")


@test
def baseline_ok():
    must_pass("the A.2.4 set with applied delays and chip field", *run(good_set()))


@test
def f1_duplicate_test_keys():
    """finding 1: duplicate keys in 'tests' (the last one would win)"""
    f = good_set()
    txt = json.dumps(f["good"]).replace('"tests": {', '"tests": {"status_byte": {"pass": false, "reason": "x"}, ', 1)
    must_fail("good with a failed then a passed status_byte", *run(f, raw={"good": txt}))
    txt = json.dumps(f["bad_setup"]).replace('"tests": {', '"tests": {"status_byte": {"pass": false, "reason": "x"}, ',
                                             1)
    must_fail("bad_setup with a duplicate failed entry", *run(f, raw={"bad_setup": txt}))
    txt = json.dumps(f["good"]).replace('"seed": %d' % SEED, '"seed": %d, "seed": %d' % (SEED, SEED), 1)
    must_fail("a duplicate top-level key", *run(f, raw={"good": txt}))


@test
def f2_malformed_never_crash():
    f = good_set()
    must_fail("top-level []", *run(f, raw={"good": "[]"}))
    g = good_set()
    g["bad_early"]["tests"] = [{"name": t, "pass": False} for t in H0]
    must_fail("tests as a list", *run(g))
    g = good_set()
    g["good"]["params"] = [1, 2]
    must_fail("params as a list", *run(g))
    g = good_set()
    g["good"]["tests"]["status_byte"] = "yes"
    must_fail("a test entry that is not an object", *run(g))
    must_fail("a duplicate name in the H0 list", *run(good_set(), h0_text="status_byte\nrefused_busy\nstatus_byte\n"))
    must_fail("not JSON", *run(f, raw={"good": "{"}))


@test
def f3_seed_integer():
    for bad in ('"20261206"', "true", "20261206.0"):
        f = good_set()
        txt = {st: json.dumps(f[st]).replace('"seed": %d' % SEED, '"seed": ' + bad, 1) for st in f}
        must_fail(f"seed {bad}", *run(f, raw=txt))


@test
def f4_applied_delays_checked():
    """finding 4: the measured (applied) delays, for every setting, not only the reported parameters"""
    for st, t in (("bad_setup", 155000), ("bad_setup", 300000), ("good", 25000), ("bad_early", 20100)):
        f = good_set()
        f[st]["applied"]["t_io"] = t
        must_fail(f"{st} applies t_io {t} ps", *run(f))
    f = good_set()
    f["bad_early"]["applied"] = applied("bad_early", f["bad_early"]["params"], sampler="edge")
    must_fail("bad_early applies the edge sampler", *run(f))
    f = good_set()
    f["good"]["applied"]["sample_minus_pad_rise_ps"][7] += 1000
    must_fail("good samples one bit 1 ns late", *run(f))
    f = good_set()
    f["bad_setup"]["applied"]["d_mosi_rise"] += 300
    must_fail("bad_setup applies d_mosi 0.3 ns off", *run(f))
    f = good_set()
    f["bad_setup"]["applied"]["sample_minus_pad_rise_ps"] = f["bad_setup"]["applied"]["sample_minus_pad_rise_ps"][:15]
    must_fail("15 samples measured", *run(f))
    f = good_set()
    del f["bad_early"]["applied"]
    must_fail("no applied field", *run(f))
    f = good_set()
    f["good"]["applied"]["t_io"] = None
    must_fail("t_io not measured", *run(f))


@test
def f5_extra_keys_and_chip():
    f = good_set()
    f["good"]["note"] = "extra"
    f["good"]["tests"]["status_byte"]["cycles"] = 123
    must_pass("extra top-level and per-test keys", *run(f))
    f = good_set()
    f["good"]["params"]["extra"] = 1
    must_fail("an extra params key", *run(f))
    f = good_set()
    del f["bad_setup"]["chip"]
    must_fail("no chip field", *run(f))
    f = good_set()
    f["bad_early"]["chip"]["design_id"] = "0x25F40EC9"
    must_fail("chip fields differ between slots", *run(f))
    f = good_set()
    for st in f:
        f[st]["chip"]["view_sha256"] = "0" * 64
    must_fail("a chip view other than the P view of the pin", *run(f))


@test
def f6_extra_key_in_applied_fails():
    """MAIN-NOTE-20261207 item 3 (丁 N18/N19): an extra key inside "applied" is FAIL, as one inside "chip" is
    (W7-A1 README §contract-hostcal)"""
    f = good_set()
    f["good"]["applied"]["d_miso_rise"] = 12000
    must_fail("an extra applied key", *run(f))
    f = good_set()
    f["bad_early"]["chip"]["note"] = "x"
    must_fail("an extra chip key", *run(f))


@test
def f7_usage_error_vs_missing_slot():
    """MAIN-NOTE-20261207 item 2 (丁 C15/C16): exit 2 only when the command line has no slot argument at all (fewer
    than three words: '--h0 H0.txt' or less) or a word without '='; a missing slot argument with at least one slot
    given is a malformed input: exit 1 with one HOSTCAL SUMMARY ... verdict=FAIL line naming the missing slot"""
    with tempfile.TemporaryDirectory() as td:
        h0 = os.path.join(td, "H0.txt")
        with open(h0, "w") as fh:
            fh.write("\n".join(H0) + "\n")
        for args in (["--h0", h0], ["--h0"], [], ["--h0", h0, "good"]):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = hostcal.main(args)
            if rc != 2 or any(l.startswith("HOSTCAL SUMMARY") for l in out.getvalue().splitlines()):
                raise AssertionError(f"usage {args[2:]!r}: rc={rc} out={out.getvalue().strip()[:200]!r}")
    f = good_set()
    rc, out, crash = run({"good": f["good"]})
    must_fail("only the good slot", rc, out, crash)
    if "bad_setup:missing" not in out or "bad_early:missing" not in out:
        raise AssertionError(f"the missing slots are not named: {out.strip()[:300]!r}")
    rc, out, crash = run({"good": f["good"], "bad_setup": f["bad_setup"]})
    must_fail("two of three slots", rc, out, crash)


def main():
    npass = nfail = 0
    for fn in RESULTS:
        try:
            fn()
            print(f"PASS {fn.__name__}")
            npass += 1
        except Exception:  # noqa: BLE001 - every failure is reported
            print(f"FAIL {fn.__name__}\n{traceback.format_exc(limit=2)}")
            nfail += 1
    print(f"HOSTCAL-A1 SUMMARY pass={npass} fail={nfail}")
    return 1 if nfail else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Offline tests of the W7-P1 cocotb host (test/host; docs/plans/w7-p1/README.md): the per-run delay draw and the
host settings of isa A.2.4 (isa:10121-10137 at w6 373eea05), the frame event schedule of A.2.2 (isa:10069-10077), and
the calibration verdict (hostcal.py). One PASS/FAIL line per test, then "HOSTOFFLINE SUMMARY pass=N fail=M";
exit 1 on any failure. Every loop is bounded by its input size or a fixed count.
  HOST_IMPL=DIR   import delays and hostcal from DIR (default test/host); tests/stubs (stated bad) gives the red run.
Run locally only through tools/hostguard/hostguard.sh:
  tools/hostguard/hostguard.sh python3 test/host/tests/test_offline.py"""
import json
import os
import sys
import tempfile
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.environ.get("HOST_IMPL", os.path.dirname(HERE))))
import delays  # noqa: E402
import hostcal  # noqa: E402

T = 25000          # ps, 40 MHz (A3 product clock)
RESULTS = []


def test(fn):
    RESULTS.append(fn)
    return fn


def eq(got, want, what=""):
    if got != want:
        raise AssertionError(f"{what}: got {got!r}, expected {want!r}")


@test
def draw_ranges_and_skew():
    """A.2.4: SCK, CS_n, MOSI each 10-20 ns; |SCK - MOSI| <= 5 ns; one draw per seed, reproducible."""
    for seed in range(400):
        d = delays.draw(seed)
        for k in ("d_sck_ps", "d_cs_ps", "d_mosi_ps"):
            if not 10000 <= d[k] <= 20000:
                raise AssertionError(f"seed {seed}: {k} = {d[k]} outside 10-20 ns")
        if abs(d["d_sck_ps"] - d["d_mosi_ps"]) > 5000:
            raise AssertionError(f"seed {seed}: SCK-MOSI skew {d['d_sck_ps'] - d['d_mosi_ps']} ps > 5 ns")
        if not 0 <= d["phase_ps"] < T:
            raise AssertionError(f"seed {seed}: phase {d['phase_ps']}")
        eq(delays.draw(seed), d, f"seed {seed} reproducible")


@test
def draw_covers_the_range():
    """the draws are not a constant: over 400 seeds the SCK delay spans most of 10-20 ns and the skew both signs."""
    ds = [delays.draw(s) for s in range(400)]
    sck = [d["d_sck_ps"] for d in ds]
    sk = [d["d_sck_ps"] - d["d_mosi_ps"] for d in ds]
    if max(sck) - min(sck) < 8000:
        raise AssertionError(f"SCK delay spans only {min(sck)}-{max(sck)} ps")
    if not (min(sk) < -2000 and max(sk) > 2000):
        raise AssertionError(f"skew spans only {min(sk)}..{max(sk)} ps")


@test
def draw_avoids_clock_edge_collisions():
    """no pad edge lands within 200 ps of a rising clock edge (posedge at 12.5 ns mod 25 ns) and no host sample within
    200 ps of a MISO change at the host (posedge + t_io), for every setting: the simulation has no same-time races."""
    for seed in range(400):
        d = delays.draw(seed)
        for k in ("d_sck_ps", "d_cs_ps", "d_mosi_ps"):
            r = (d["phase_ps"] + d[k] - T // 2) % T
            if min(r, T - r) < 200:
                raise AssertionError(f"seed {seed}: {k} edge {r} ps from a posedge")
        for st in delays.SETTINGS:
            p = delays.params(st, d, layer="on")
            off = p["sample_offset_ps"] if p["sample"] == "early" else 0
            r = (d["phase_ps"] + off - (T // 2 + p["t_io_ps"])) % T
            if min(r, T - r) < 200:
                raise AssertionError(f"seed {seed} {st}: sample {r} ps from a MISO change")


@test
def settings_of_a24():
    """A.2.4 table: good t_io = 20 ns, sampler at the bit's own rising edge; bad (setup) t_io = (D_spi - 2) T + 10 ns =
    160 ns; bad (early sampler) samples 2 T - 10 ns = 40 ns after the preceding rising SCK edge; D_spi = 8, T = 25 ns."""
    d = delays.draw(7)
    g = delays.params("good", d, layer="on")
    eq((g["t_io_ps"], g["sample"], g["d_sck_ps"], g["d_cs_ps"], g["d_mosi_ps"]),
       (20000, "edge", d["d_sck_ps"], d["d_cs_ps"], d["d_mosi_ps"]), "good")
    b = delays.params("bad_setup", d, layer="on")
    eq((b["t_io_ps"], b["sample"]), ((8 - 2) * T + 10000, "edge"), "bad_setup")
    e = delays.params("bad_early", d, layer="on")
    eq((e["t_io_ps"], e["sample"], e["sample_offset_ps"]), (20000, "early", 2 * T - 10000), "bad_early")
    eq((delays.D_SPI, delays.T_PS), (8, T), "D_spi, T")


@test
def layer_off_is_zero_delay_edge_sampler():
    """layer off (the red record of the calibration): every delay 0, sampler at the host's own rising edge, for
    every setting (the bad settings have nothing left that makes them bad)."""
    d = delays.draw(3)
    for st in delays.SETTINGS:
        p = delays.params(st, d, layer="off")
        eq((p["d_sck_ps"], p["d_cs_ps"], p["d_mosi_ps"], p["t_io_ps"], p["sample"]), (0, 0, 0, 0, "edge"), st)


@test
def unknown_setting_refused():
    for bad in ("", "Good", "bad", "bad_late"):
        try:
            delays.params(bad, delays.draw(1), layer="on")
        except ValueError:
            continue
        raise AssertionError(f"setting {bad!r} accepted")
    try:
        delays.params("good", delays.draw(1), layer="maybe")
    except ValueError:
        return
    raise AssertionError("layer 'maybe' accepted")


@test
def frame_schedule_a22():
    """A.2.2 at D_spi = 8 (host steps of T): CS_n falls at step 0; rising SCK at 8 + 8 r, high 4 steps; MOSI bit r set
    4 steps before its rise (bit 0 with CS_n); CS_n rises 4 steps after the last rise (t_CSH = 4 T, the minimum; the
    last SCK high 3 steps so SCK is low at the CS_n edge); the frame ends 8 steps later (t_CSW): G = 12 T (isa 10.7.1;
    W7-A1c corrected expectation, was 5 steps: W7-A2 measured 1,166-cycle XFER frames, G = 14, not isa's 1,164). Samples: edge -> at each rise; early -> 40 ns after the preceding rise (bit 0:
    after the CS_n fall)."""
    ev = delays.frame_events(16, "edge", 0)
    sets = [(t, k, v) for t, k, v, _ in ev if k != "sample"]
    rises = [t for t, k, v in sets if k == "sck" and v == 1]
    falls = [t for t, k, v in sets if k == "sck" and v == 0]
    eq(rises, [(8 + 8 * r) * T for r in range(16)], "rises")
    eq(falls, [(12 + 8 * r) * T for r in range(15)] + [(8 + 8 * 15 + 3) * T], "falls")
    cs = [(t, v) for t, k, v in sets if k == "cs"]
    eq(cs, [(0, 0), ((8 + 8 * 15 + 4) * T, 1)], "CS_n")
    eq(ev[-1][1], "end", "last event")
    eq(ev[-1][0], (8 + 8 * 15 + 4 + 8) * T, "frame end")
    mosi = [(t, b) for t, k, v, b in ev if k == "mosi"]
    eq([b for _, b in mosi], list(range(16)), "one MOSI set per bit")
    eq([t for t, _ in mosi], [0] + [(4 + 8 * r) * T for r in range(1, 16)], "MOSI times")
    smp = [(t, b) for t, k, v, b in ev if k == "sample"]
    eq(smp, [((8 + 8 * r) * T, r) for r in range(16)], "edge samples")
    ev2 = delays.frame_events(16, "early", 40000)
    smp2 = [(t, b) for t, k, v, b in ev2 if k == "sample"]
    eq(smp2, [(40000, 0)] + [((8 + 8 * (r - 1)) * T + 40000, r) for r in range(1, 16)], "early samples")
    for t, k, v, b in ev2:
        if k == "sample":
            continue
    eq([e for e in ev2 if e[1] != "sample"], [e for e in ev if e[1] != "sample"], "pins do not depend on the sampler")


@test
def frame_schedule_events_sorted_and_mosi_changes_while_sck_low():
    ev = delays.frame_events(24, "early", 40000)
    eq([e[0] for e in ev], sorted(e[0] for e in ev), "time order")
    sck, last = 0, None
    for t, k, v, b in ev:
        if k == "sck":
            sck = v
        if k == "mosi" and sck != 0:
            raise AssertionError(f"MOSI changes at {t} while SCK is high")
        if k == "cs" and sck != 0:
            raise AssertionError(f"CS_n changes at {t} while SCK is high")
        last = t
    eq(last, (8 + 8 * 23 + 4 + 8) * T, "end")


@test
def frame_schedule_cut():
    """CS_n released mid-frame after k bits: k rises, CS_n up 4 steps after the k-th rise, k samples."""
    ev = delays.frame_events(40, "edge", 0, cut_bits=13)
    rises = [t for t, k, v, _ in ev if k == "sck" and v == 1]
    eq(len(rises), 13, "rises")
    eq([(t, v) for t, k, v, _ in ev if k == "cs"], [(0, 0), ((8 + 8 * 12 + 4) * T, 1)], "CS_n")
    eq(len([e for e in ev if e[1] == "sample"]), 13, "samples")


# ---- hostcal ----

H0 = ["status_byte", "design_id", "prog_load_crc"]


CHIP = {"design_id": "0x25F40EC8", "view": "docs/plans/w6-f3pre/P/protoemu_chip.v",
        "view_sha256": "748143bac9a76057481cc7e4c78d000dc291d865780a8805a327e05bba135622"}


def applied(setting, p):
    """W7-A1 (MAIN-NOTE-20261206 finding 4): the delays the bench measures in the run, as A.2.4 gives them: pin
    delays as reported, t_io of the table, the edge sampler at pad rise - d_sck, the early one 2 T - 10 ns after the
    preceding host rise (pad rise - 8 T + 40 ns - d_sck)"""
    off = -p["d_sck_ps"] if setting != "bad_early" else (2 * T - 10000) - 8 * T - p["d_sck_ps"]
    return {"d_cs_fall": p["d_cs_ps"], "d_cs_rise": p["d_cs_ps"], "d_sck_rise": p["d_sck_ps"], "d_sck_fall": p["d_sck_ps"],
            "d_mosi_rise": p["d_mosi_ps"], "d_mosi_fall": p["d_mosi_ps"], "t_io": p["t_io_ps"],
            "sample_minus_pad_rise_ps": [off] * 16,
            "clk_ps": T, "sck_period_ps": 8 * T, "gap_ps": 12 * T}      # W7-A1c: the measured clock, SCK period, gap


def res(setting, outcomes, layer="on", seed=5, complete=True):
    d = delays.draw(seed)
    p = delays.params(setting, d, layer=layer)
    return {"setting": setting, "layer": layer, "seed": seed, "params": p,
            "complete": complete, "chip": dict(CHIP), "applied": applied(setting, p),
            "tests": {n: {"pass": ok, "reason": "" if ok else "boom"} for n, ok in outcomes.items()}}


def cal(rs, h0=H0):
    with tempfile.TemporaryDirectory() as td:
        paths = {}
        for st, r in rs.items():
            p = os.path.join(td, f"{st}.json")
            with open(p, "w") as f:
                json.dump(r, f)
            paths[st] = p
        hp = os.path.join(td, "H0.txt")
        with open(hp, "w") as f:
            f.write("# comment\n" + "\n".join(h0) + "\n")
        return hostcal.verdict(hp, paths)


ALLP = {n: True for n in H0}


def oneF(i):
    return {n: (k != i) for k, n in enumerate(H0)}


@test
def hostcal_ok():
    v, line = cal({"good": res("good", ALLP), "bad_setup": res("bad_setup", oneF(0)),
                   "bad_early": res("bad_early", {n: False for n in H0})})
    eq(v, True, line)
    for w in ("HOSTCAL SUMMARY", "good=pass(3/3)", "bad_setup=fail(1/3:status_byte)",
              "bad_early=fail(3/3:status_byte,design_id,prog_load_crc)", "verdict=OK"):
        if w not in line:
            raise AssertionError(f"{w!r} not in {line!r}")


@test
def hostcal_red_cases():
    good, bs, be = res("good", ALLP), res("bad_setup", oneF(1)), res("bad_early", oneF(2))
    cases = {
        "good fails one": {"good": res("good", oneF(0)), "bad_setup": bs, "bad_early": be},
        "bad_setup passes all": {"good": good, "bad_setup": res("bad_setup", ALLP), "bad_early": be},
        "bad_early passes all": {"good": good, "bad_setup": bs, "bad_early": res("bad_early", ALLP)},
        "good misses a test": {"good": res("good", {"status_byte": True, "design_id": True}), "bad_setup": bs,
                               "bad_early": be},
        "good incomplete": {"good": res("good", ALLP, complete=False), "bad_setup": bs, "bad_early": be},
        "bad_setup fails only an extra test": {"good": good, "bad_early": be,
                                               "bad_setup": res("bad_setup", dict(ALLP, extra=False))},
        "labels swapped": {"good": res("bad_setup", ALLP), "bad_setup": res("good", oneF(0)), "bad_early": be},
        "bad_setup with the good t_io": {"good": good, "bad_early": be,
                                         "bad_setup": dict(bs, params=delays.params("good", delays.draw(5), "on"))},
        "bad_early with the edge sampler": {"good": good, "bad_setup": bs,
                                            "bad_early": dict(be, params=delays.params("good", delays.draw(5), "on"))},
        "layer off": {"good": res("good", ALLP, layer="off"), "bad_setup": res("bad_setup", oneF(0), layer="off"),
                      "bad_early": res("bad_early", oneF(0), layer="off")},
        "seeds differ": {"good": good, "bad_setup": res("bad_setup", oneF(0), seed=6), "bad_early": be},
        "a setting missing": {"good": good, "bad_setup": bs},
    }
    for name, rs in cases.items():
        try:
            v, line = cal(rs)
        except Exception as e:  # a refusal is red too, but it must say so in the verdict line: not here
            raise AssertionError(f"{name}: hostcal raised {e!r} instead of a FAIL line")
        if v or "verdict=FAIL" not in line:
            raise AssertionError(f"{name}: not red: {line}")


@test
def hostcal_good_delays_out_of_range_red():
    g = res("good", ALLP)
    g["params"] = dict(g["params"], d_mosi_ps=g["params"]["d_sck_ps"] + 6000)
    v, line = cal({"good": g, "bad_setup": res("bad_setup", oneF(0)), "bad_early": res("bad_early", oneF(0))})
    if v or "verdict=FAIL" not in line:
        raise AssertionError(f"skew 6 ns accepted: {line}")


def main():
    npass = nfail = 0
    for fn in RESULTS:
        try:
            fn()
            print(f"PASS {fn.__name__}")
            npass += 1
        except Exception as e:  # noqa: BLE001 - every failure is reported, none swallowed
            print(f"FAIL {fn.__name__}: {e}")
            traceback.print_exc(limit=2)
            nfail += 1
    print(f"HOSTOFFLINE SUMMARY pass={npass} fail={nfail}")
    return 1 if nfail else 0


if __name__ == "__main__":
    sys.exit(main())

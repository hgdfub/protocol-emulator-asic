#!/usr/bin/env python3
"""Offline tests of the W7-A2 G-C tools (role 乙; docs/plans/w7-a2/README.md): the gate and its summary line (README
§G-C summary line), the time shift of the W3 receive stimulus, the action-cycle estimate, the late-sampler rows of
README §6 (expected values written here from README §6.2, not from marglate.py) and their verdict.
One PASS/FAIL line per test, then "GC-OFFLINE SUMMARY pass=N fail=M"; exit 1 on any failure. Every loop is bounded.
  GC_IMPL=DIR   import gcplan, gcsum and marglate from DIR (default: the gc directory); tests/stubs = the red run
Run locally only through tools/hostguard/hostguard.sh."""
import json
import os
import subprocess
import sys
import tempfile
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
GC = os.path.dirname(HERE)
REPO = os.path.abspath(os.path.join(GC, "..", "..", "..", ".."))
IMPL = os.path.abspath(os.environ.get("GC_IMPL", GC))
sys.path.insert(0, IMPL)
sys.path.insert(1, os.path.join(REPO, "test", "host"))
RESULTS = []
T, EPS = 25000, 1000
SEED_D = {"d_sck_ps": 17500, "d_cs_ps": 10600, "d_mosi_ps": 14700, "phase_ps": 18500}    # seed 20261206 (P1 §4.2)


def test(fn):
    RESULTS.append(fn)
    return fn


def eq(got, want, what=""):
    if got != want:
        raise AssertionError(f"{what}: got {got!r}, expected {want!r}")


# ---------------------------------------------------------------- the gate
@test
def gate_all_pass():
    import gcplan
    c, ok = gcplan.gate(["a", "b"], {"a": {"verdict": "PASS"}, "b": {"verdict": "PASS"}})
    eq((ok, c["pass"], c["fail"], c["skip"]), (True, 2, 0, 0))


@test
def gate_one_fail_is_red():
    import gcplan
    c, ok = gcplan.gate(["a", "b"], {"a": {"verdict": "PASS"}, "b": {"verdict": "FAIL"}})
    eq((ok, c["fail"], c["fails"]), (False, 1, ["b"]))


@test
def gate_one_skip_is_red():
    import gcplan
    c, ok = gcplan.gate(["a", "b"], {"a": {"verdict": "PASS"}})
    eq((ok, c["skip"], c["skips"]), (False, 1, ["b"]))


@test
def gate_extra_is_red():
    import gcplan
    c, ok = gcplan.gate(["a"], {"a": {"verdict": "PASS"}, "z": {"verdict": "PASS"}})
    eq((ok, c["extra"]), (False, 1))


@test
def gate_empty_list_is_red():
    import gcplan
    eq(gcplan.gate([], {})[1], False, "an empty list")


@test
def gate_duplicate_listed_refused():
    import gcplan
    try:
        gcplan.gate(["a", "a"], {"a": {"verdict": "PASS"}})
    except ValueError:
        return
    raise AssertionError("a run listed twice was accepted")


def _sum_dir(rows, verdicts, extra_args=()):
    d = tempfile.mkdtemp(prefix="gcsum.")
    lst = os.path.join(d, "list.txt")
    with open(lst, "w") as f:
        f.write("# comment\n\n" + "".join(f"{k} {r}\n" for k, r in rows))
    for k, v in verdicts.items():
        os.makedirs(os.path.join(d, "runs", k), exist_ok=True)
        with open(os.path.join(d, "runs", k, "verdict.json"), "w") as f:
            json.dump({"run": k, "as_wanted": v}, f)
    p = subprocess.run([sys.executable, os.path.join(IMPL, "gcsum.py"), "--list", lst, "--runs",
                        os.path.join(d, "runs"), *extra_args], capture_output=True, text=True, timeout=60)
    line = [x for x in p.stdout.splitlines() if x.startswith("GC SUMMARY")]
    return p.returncode, (line[0] if len(line) == 1 else f"{len(line)} summary lines: {p.stdout[-300:]}")


@test
def gcsum_green():
    rc, line = _sum_dir([("k1", "W-01.r00"), ("k2", "W-09.m0")], {"k1": True, "k2": True})
    eq(rc, 0, line)
    for s in ("listed=2", "pass=2", "fail=0", "skip=0", "verdict=OK"):
        if s not in line:
            raise AssertionError(f"{s} not in {line}")


@test
def gcsum_fail_exit1():
    rc, line = _sum_dir([("k1", "W-01.r00"), ("k2", "W-09.m0")], {"k1": True, "k2": False})
    eq(rc, 1, line)
    if "fail=1" not in line or "verdict=FAIL" not in line:
        raise AssertionError(line)


@test
def gcsum_skip_exit1():
    rc, line = _sum_dir([("k1", "W-01.r00"), ("k2", "W-09.m0")], {"k1": True})
    eq(rc, 1, line)
    if "skip=1" not in line or "verdict=FAIL" not in line:
        raise AssertionError(line)


@test
def gcsum_planted_skip_is_red():
    """v1:277: one artificial skip added to a green run makes the gate red"""
    rc, line = _sum_dir([("k1", "W-01.r00"), ("k2", "W-09.m0")], {"k1": True, "k2": True}, ("--plant-skip", "k2"))
    eq(rc, 1, line)
    if "skip=1" not in line or "verdict=FAIL" not in line or "planted" not in line:
        raise AssertionError(line)


@test
def gcsum_plant_unknown_key_refused():
    rc, line = _sum_dir([("k1", "W-01.r00")], {"k1": True}, ("--plant-skip", "nope"))
    if rc == 0:
        raise AssertionError(f"a planted skip of an unlisted key passed: {line}")


# ---------------------------------------------------------------- time shift
@test
def shift_cycles_margin():
    import gcplan
    eq(gcplan.shift_cycles(30000, 400), 30000 - 400 + 8)
    try:
        gcplan.shift_cycles(100, 400)
    except ValueError:
        return
    raise AssertionError("a negative shift was accepted")


@test
def shift_stim_moves_everything():
    import gcplan
    st = {"line": [(0, 1), (20000, 0), (20326, 1)], "segments": [{"start_ns": 20000, "end_ns": 30000, "sign": "+",
                                                                   "bit_ns": 326}],
          "frames": [{"start_ns": 20000, "data": "0x55", "parity_bit": None, "stop_bit": 1}], "glitches": [25000],
          "key": "k"}
    s = gcplan.shift_stim(st, 1000)
    eq(s["line"], [(0, 1), (21000, 0), (21326, 1)], "line")
    eq((s["segments"][0]["start_ns"], s["segments"][0]["end_ns"]), (21000, 31000), "segment")
    eq(s["frames"][0]["start_ns"], 21000, "frame")
    eq(s["glitches"], [26000], "glitch")
    eq(st["line"][1], (20000, 0), "the input is not changed")
    try:
        gcplan.shift_stim(st, 12.5)
    except ValueError:
        return
    raise AssertionError("a half-ns shift was accepted")


@test
def start_cycle_estimate():
    """A START frame (24 bits) whose CS_n falls in cycle 100 at 40 MHz, d_sck 17.5 ns: last rise (8 + 23 * 8) * 25 ns
    = 4800 ns after the fall, at the pad 4817.5 ns -> 2500 + 4817.5 = 7317.5 ns: cycle 293 (ceil) + 2 = 295"""
    import gcplan
    eq(gcplan.start_cycle(100, 24, 17500, 25000), 295)
    eq(gcplan.start_cycle(100, 24, 17500, 20000), 343)     # 2000 + 4817.5 = 6817.5 ns / 20 -> 341 (ceil) + 2


@test
def event_script_one_op_per_cycle():
    import gcplan
    s = gcplan.event_script(25, [(300, "wcfg", ["3", "0x01", "0x0020"]), (300, "wreg", ["0", "1", "0x0001"])])
    eq([l for l in s.splitlines() if l.startswith("op")], ["op 300 wcfg 3 0x01 0x0020", "op 301 wreg 0 1 0x0001"])


# ---------------------------------------------------------------- late sampler rows (README §6.2)
@test
def late_rows_values():
    """late_in: sample d_sck + 2T + t_io - eps after the own rise (17.5 + 50 + 20 - 1 = 86.5 ns); late_out: d_sck + 3T +
    t_io + eps (113.5 ns); expressed as the 'early' sampler of delays.frame_events with offset D T + L"""
    import marglate
    p = marglate.params("late_in", SEED_D)
    eq((p["sample"], p["sample_offset_ps"], p["t_io_ps"]), ("early", 8 * T + 86500, 20000), "late_in")
    p = marglate.params("late_out", SEED_D)
    eq((p["sample"], p["sample_offset_ps"], p["t_io_ps"]), ("early", 8 * T + 113500, 20000), "late_out")
    eq(p["setting"], "late_out")


@test
def late_rows_sample_times():
    """bit r is sampled L after its own rise (bit 0 too: own rise = t_CSS T after the CS_n fall)"""
    import delays
    import marglate
    p = marglate.params("late_in", SEED_D)
    ev = delays.frame_events(16, p["sample"], p["sample_offset_ps"])
    smp = [t for t, k, _, _ in ev if k == "sample"]
    rises = [t for t, k, v, _ in ev if k == "sck" and v == 1]
    eq([s - r for s, r in zip(smp, rises)], [86500] * 16)


@test
def late_rows_guard_and_order():
    import marglate
    try:
        marglate.params("late_mid", SEED_D)
    except ValueError:
        pass
    else:
        raise AssertionError("an unknown row was accepted")
    bad = dict(SEED_D, phase_ps=(12500 + 20000 - 86500) % T + 100)    # host sample 0.1 ns after a MISO change
    try:
        marglate.params("late_in", bad)
    except ValueError:
        return
    raise AssertionError("a sample 0.1 ns from a MISO change was accepted")


def _res(setting, passes, seed=20261206, names=("a", "b")):
    import delays
    import marglate
    return {"setting": setting, "layer": "on", "seed": seed, "complete": True,
            "params": marglate.params(setting, delays.draw(seed)),
            "tests": {n: {"pass": ok, "reason": ""} for n, ok in zip(names, passes)}}


def _late(rin, rout):
    import marglate
    d = tempfile.mkdtemp(prefix="gclate.")
    h0 = os.path.join(d, "H0.txt")
    with open(h0, "w") as f:
        f.write("a\nb\n")
    paths = {}
    for k, r in (("late_in", rin), ("late_out", rout)):
        paths[k] = os.path.join(d, k + ".json")
        with open(paths[k], "w") as f:
            json.dump(r, f)
    return marglate.verdict(h0, paths)


@test
def late_verdict_ok():
    ok, line = _late(_res("late_in", [True, True]), _res("late_out", [False, False]))
    eq(ok, True, line)


@test
def late_verdict_in_failing_is_red():
    ok, line = _late(_res("late_in", [True, False]), _res("late_out", [False, False]))
    eq(ok, False, line)


@test
def late_verdict_out_passing_is_red():
    ok, line = _late(_res("late_in", [True, True]), _res("late_out", [True, True]))
    eq(ok, False, line)


@test
def late_verdict_wrong_params_is_red():
    r = _res("late_out", [False, False])
    r["params"] = dict(r["params"], sample_offset_ps=r["params"]["sample_offset_ps"] - 30000)
    ok, line = _late(_res("late_in", [True, True]), r)
    eq(ok, False, line)


def main():
    p = f = 0
    for fn in RESULTS:
        try:
            fn()
            print(f"PASS {fn.__name__}")
            p += 1
        except Exception as e:  # noqa: BLE001
            print(f"FAIL {fn.__name__}: {type(e).__name__}: {e}")
            if os.environ.get("GC_TRACE"):
                traceback.print_exc()
            f += 1
    print(f"GC-OFFLINE SUMMARY pass={p} fail={f} impl={IMPL}")
    return 1 if f else 0


if __name__ == "__main__":
    sys.exit(main())

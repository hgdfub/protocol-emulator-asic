#!/usr/bin/env python3
"""Offline tests of the W7-A1 RTL-waveform -> judge-view adapter (test/host/adapter.py; docs/plans/w7-a1/README.md
§6 and §contract-adapter). The input is the bench's Icarus VCD (tb_host.v +dumpvcd: clk, rst_n, ui_lo[4:0],
uio_ext[7:0], uio_in[7:0], uo_out[7:0], uio_out[7:0], uio_oe[7:0], and dut.core.u_reset_sync$rs_sync); the output is
the W3 model's pad view (test/judges/vcd1.py contract C1-C2: whole ns, 0/1 only, every wire at 0; outputs of cycle c
from edge c at time c P, inputs = the test-bench stimulus) and, through test/proto_model/views.judge_view, the judge
view the W3 judges read. The synthetic dumps here are written from that contract, not from adapter.py.
One PASS/FAIL line per test, then "ADAPTER-OFFLINE SUMMARY pass=N fail=M"; exit 1 on any failure. Every loop is over
a fixed-size synthetic dump.
  HOST_IMPL=DIR   import adapter from DIR (default test/host)
Run locally only through tools/hostguard/hostguard.sh."""
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, os.path.abspath(os.environ.get("HOST_IMPL", os.path.dirname(HERE))))
sys.path.insert(0, os.path.join(REPO, "test", "judges"))
sys.path.insert(0, os.path.join(REPO, "test", "proto_model"))
RESULTS = []
P = 25000                      # ps
EDGE0 = 12500                  # first rising clock edge (tb_host.v: clk toggles every P/2 from 0)


def test(fn):
    RESULTS.append(fn)
    return fn


def eq(got, want, what=""):
    if got != want:
        raise AssertionError(f"{what}: got {got!r}, expected {want!r}")


def raises(fn, what):
    try:
        fn()
    except Exception as e:  # noqa: BLE001 - the test wants any refusal, and says which
        return f"{type(e).__name__}: {e}"
    raise AssertionError(f"{what}: accepted")


SIGS = [("clk", 1, "tb_host"), ("rst_n", 1, "tb_host"), ("ui_lo", 5, "tb_host"), ("uio_ext", 8, "tb_host"),
        ("uio_in", 8, "tb_host"), ("uo_out", 8, "tb_host"), ("uio_out", 8, "tb_host"), ("uio_oe", 8, "tb_host"),
        ("u_reset_sync$rs_sync", 1, "core")]


class Scn:
    """a synthetic run: reset released at a falling edge; the 2-stage synchronizer releases rs_sync at the second
    rising edge after it (edge 0); then output and input events by cycle / by ns after edge 0."""

    def __init__(self, ncyc=100, rel_fall=2, sync_lag=2):
        self.ncyc = ncyc
        self.rst_rise = (rel_fall) * P                       # a falling edge: k P
        self.edge0 = EDGE0 + (rel_fall + sync_lag - 1) * P   # the sync_lag-th rising edge after rst_n rises
        self.out = {"uo_out": {3: 0x01, 7: 0x00, 9: 0x81}, "uio_out": {4: 0x04, 6: 0x00, 8: 0x04, 12: 0x0C},
                    "uio_oe": {3: 0x04, 11: 0x0C}}            # value from edge c on
        self.inp = {"ui_lo": [(1000, 0x08), (2000, 0x00)], "uio_ext": [(0, 0x09), (275, 0x01), (500, 0x09)]}
        self.x = []                                           # (t_ps, name, bits) extra raw changes

    def vcd(self):
        ids = {n: chr(33 + i) for i, (n, _, _) in enumerate(SIGS)}
        lines = ["$date synthetic $end", "$timescale 1ps $end", "$scope module tb_host $end"]
        for n, w, sc in SIGS:
            if sc == "tb_host":
                lines.append(f"$var wire {w} {ids[n]} {n}" + (f" [{w - 1}:0]" if w > 1 else "") + " $end")
        lines += ["$scope module dut $end", "$scope module core $end"]
        lines.append(f"$var reg 1 {ids['u_reset_sync$rs_sync']} u_reset_sync$rs_sync $end")
        lines += ["$upscope $end", "$upscope $end", "$upscope $end", "$enddefinitions $end"]
        ev = {}

        def put(t, n, v):
            w = dict((a, b) for a, b, _ in SIGS)[n]
            s = v if isinstance(v, str) else format(v, f"0{w}b")
            ev.setdefault(t, []).append((ids[n], s, w))
        end = self.edge0 + self.ncyc * P
        for k in range(2 * (end // P) + 2):
            t = k * P // 2
            if t <= end:
                put(t, "clk", k & 1)
        put(0, "rst_n", 0)
        put(self.rst_rise, "rst_n", 1)
        put(0, "u_reset_sync$rs_sync", 0)
        put(self.edge0, "u_reset_sync$rs_sync", 1)
        for n in ("uo_out", "uio_out", "uio_oe"):
            put(0, n, "x" * 8 if n != "uio_oe" else 0)
            put(self.edge0 - P, n, 0)
            for c, v in self.out[n].items():
                put(self.edge0 + c * P, n, v)
        put(0, "ui_lo", 0)
        put(0, "uio_ext", 0)
        for n, evs in self.inp.items():
            for tn, v in evs:
                put(self.edge0 + tn * 1000, n, v)
        put(0, "uio_in", 0)
        for t, n, s in self.x:
            put(t, n, s)
        out = list(lines)
        for t in sorted(ev):
            out.append(f"#{t}")
            for i, s, w in ev[t]:
                out.append(f"{s}{i}" if w == 1 else f"b{s} {i}")
        out.append(f"#{end}")
        return "\n".join(out) + "\n"

    def value(self, n, c):
        v = 0
        for cc in sorted(self.out[n]):
            if cc <= c:
                v = self.out[n][cc]
        return v

    def record(self):
        """what the cocotb recorder of the bench writes (README §6.2): per cycle the outputs after edge c; the input
        changes after edge 0 (ps from edge 0)"""
        return {"period_ps": P, "origin_ps": self.edge0,
                "cycles": [[c] + [self.value(n, c) for n in ("uo_out", "uio_out", "uio_oe")] for c in range(self.ncyc)],
                "inputs": [[tn * 1000, n, v] for n, evs in self.inp.items() for tn, v in evs if tn > 0]}


def ad():
    import adapter
    return adapter


@test
def pad_view_values():
    """origin = edge 0; outputs of cycle c at c P; inputs at their ns after edge 0; all 36 pad wires from 0"""
    a = ad()
    s = Scn()
    w, info = a.pad_wave(s.vcd())
    eq(info["origin_ps"], s.edge0, "origin")
    import vcd1
    eq(sorted(w.names()), sorted(vcd1.PAD_NAMES), "pad wires")
    eq(w.changes("uio_oe_2"), [(0, 0), (75, 1)], "uio_oe_2")
    eq(w.changes("uio_out_2"), [(0, 0), (100, 1), (150, 0), (200, 1)], "uio_out_2")
    eq(w.changes("uio_out_3"), [(0, 0), (300, 1)], "uio_out_3")
    eq(w.changes("uo_out_0"), [(0, 0), (75, 1), (175, 0), (225, 1)], "uo_out_0")
    eq(w.changes("uo_out_6"), [(0, 0)], "uo_out_6 (uo_out[7] is MISO, not a pad of the view)")
    eq(w.changes("ui_in_3"), [(0, 0), (1000, 1), (2000, 0)], "ui_in_3")
    eq(w.changes("uio_in_3"), [(0, 1), (275, 0), (500, 1)], "uio_in_3 = the outer level uio_ext")
    eq(w.changes("uio_in_0"), [(0, 1)], "uio_in_0")


@test
def judge_view_reads_back():
    """the judge view text parses with vcd1 (the W3 judges' reader) and passes validate_view"""
    a = ad()
    import vcd1
    s = Scn()
    txt = a.judge_vcd(s.vcd(), "i2c", {"i2c_scl": "uio_2", "i2c_sda": "uio_3"})
    w = vcd1.parse_text(txt)
    vcd1.validate_view(w, {"view": "judge", "clk_ns": 25, "protocol": "i2c", "open_drain": ["i2c_scl", "i2c_sda"]})
    eq(w.changes("i2c_sda"), [(0, 1), (275, 0), (500, 1)], "i2c_sda: outer level AND NOT the chip's pull")
    eq(w.changes("i2c_scl__oe"), [(0, 0), (75, 1)], "i2c_scl__oe")
    eq(w.changes("i2c_scl"), [(0, 0)], "i2c_scl: outer level 0 (uio_ext bit 2 = 0) and the chip's pulls")


@test
def refuses_half_ns_input():
    a = ad()
    s = Scn()
    s.x.append((s.edge0 + 1000500, "ui_lo", "00001"))
    raises(lambda: a.pad_wave(s.vcd()), "an input change 0.5 ns off the ns grid")


@test
def refuses_x_after_origin_only():
    a = ad()
    s = Scn()
    a.pad_wave(s.vcd())                                  # uo_out is x before edge -1: accepted
    s.x.append((s.edge0 + 5 * P, "uio_out", "00000x00"))
    raises(lambda: a.pad_wave(s.vcd()), "x on uio_out after edge 0")
    s = Scn()
    s.x.append((s.edge0 + 7 * P, "uio_ext", "0000z000"))
    raises(lambda: a.pad_wave(s.vcd()), "z on the outer level after edge 0")


@test
def refuses_origin_mismatch():
    """edge 0 from the reset synchronizer must be the second rising edge after the last rst_n rise (isa §2.17)"""
    a = ad()
    raises(lambda: a.pad_wave(Scn(sync_lag=3).vcd()), "rs_sync released at the third edge")
    raises(lambda: a.pad_wave(Scn(sync_lag=1).vcd()), "rs_sync released at the first edge")


@test
def check_accepts_good_adapter():
    a = ad()
    s = Scn()
    w, info = a.pad_wave(s.vcd())
    eq(a.check(w, info, s.record()), [], "check on the adapter's own view")


@test
def check_red_on_stated_bad_adapters():
    """README §contract-adapter: one cycle late, one bit wrong, a missing edge, inverted, wrong pin"""
    a = ad()
    s = Scn()
    w, info = a.pad_wave(s.vcd())
    eq(sorted(a.BAD), sorted(["late", "bit", "missing_edge", "inverted", "wrong_pin"]), "bad adapters")
    for name, fn in a.BAD.items():
        bad = fn(w)
        errs = a.check(bad, info, s.record())
        if not errs:
            raise AssertionError(f"bad adapter {name}: check found nothing")


@test
def check_red_without_output_activity():
    """run w7a1-adapter2: in rx_uart the chip drives no output pad after the origin (only the peer's RX pad moves);
    the stated bad adapters must still be red, planted on the moving input pad, and never raise"""
    a = ad()
    s = Scn()
    s.out = {"uo_out": {}, "uio_out": {}, "uio_oe": {}}
    w, info = a.pad_wave(s.vcd())
    eq(a.check(w, info, s.record()), [], "the faithful view")
    for name, fn in a.BAD.items():
        try:
            bad = fn(w)
        except a.AdapterError as e:
            raise AssertionError(f"bad adapter {name}: {e}")
        if not a.check(bad, info, s.record()):
            raise AssertionError(f"bad adapter {name}: check found nothing")


@test
def check_red_on_wrong_record():
    """the check is not vacuous: a record that differs from the run in one cycle or one input change is caught"""
    a = ad()
    s = Scn()
    w, info = a.pad_wave(s.vcd())
    r = s.record()
    r["cycles"][10][2] ^= 0x04
    if not a.check(w, info, r):
        raise AssertionError("record with uio_out flipped in cycle 10 passed")
    r = s.record()
    r["inputs"][0][0] += 1000
    if not a.check(w, info, r):
        raise AssertionError("record with an input change 1 ns later passed")
    r = s.record()
    r["cycles"] = r["cycles"][:5]
    if not a.check(w, info, r):
        raise AssertionError("record with 5 of 100 cycles passed")


@test
def icarus_dump_forms():
    """forms Icarus 13 writes (run w7a1-adapter1, pins-header-*.txt): one $scope per variable, the escaped name
    \\u_reset_sync$rs_sync, '$' as an identifier code, a $comment block after $enddefinitions; plus tb_host's copy
    rs_sync_mon alone"""
    a = ad()
    s = Scn()
    txt = s.vcd()
    ids = {n: chr(33 + i) for i, (n, _, _) in enumerate(SIGS)}
    txt = txt.replace(f"$var reg 1 {ids['u_reset_sync$rs_sync']} u_reset_sync$rs_sync $end",
                      f"$var reg 1 {ids['u_reset_sync$rs_sync']} \\u_reset_sync$rs_sync $end")
    txt = txt.replace("$enddefinitions $end", "$enddefinitions $end\n$comment\n\tShow the parameter values.\n$end")
    w, info = a.pad_wave(txt)
    eq(info["origin_ps"], s.edge0, "origin (escaped name, comment block)")
    # '$' as the identifier of uio_ext (chr(36)): rename every id by one so that uio_ext gets '$'
    k = [n for n, _, _ in SIGS].index("uio_ext")
    t2 = s.vcd().replace(f" {ids['uio_ext']} uio_ext", " $ uio_ext").replace(f" {ids['uio_ext']}\n", " $\n")
    w2, _ = a.pad_wave(t2)
    eq(w2.changes("uio_in_3"), w.changes("uio_in_3"), f"uio_ext with id '$' (signal {k})")
    t3 = s.vcd().replace(f"$var reg 1 {ids['u_reset_sync$rs_sync']} u_reset_sync$rs_sync $end", "").replace(
        "$scope module tb_host $end", f"$scope module tb_host $end\n$var wire 1 {ids['u_reset_sync$rs_sync']} rs_sync_mon $end", 1)
    w3, info3 = a.pad_wave(t3)
    eq(info3["origin_ps"], s.edge0, "origin from rs_sync_mon alone")


def _x_scn(bits):
    s = Scn()
    s.x.append((s.edge0 + 5 * P, "uio_out", bits))        # cycle 5: uio_out = 0x04 in the run (bit 3 = 0)
    return s


@test
def check_refuses_x_read_as_0():
    """MAIN-NOTE-20261207 item 1 (role 丁 A9b): an adapter that reads X as 0 must be red even where the X hides a
    real 0: the check itself refuses a dump whose compared pads carry X or Z at or after edge 0 (README
    §contract-adapter), not only pad_wave"""
    a = ad()
    s0, sx = _x_scn("00000100"), _x_scn("0000x100")       # same levels; in sx bit 3 is X where the run has 0
    w0, info = a.pad_wave(s0.vcd())
    eq(a.check(w0, info, s0.record(), s0.vcd()), [], "the faithful dump")
    errs = a.check(w0, info, sx.record(), sx.vcd())          # the view an 'X read as 0' adapter makes of sx
    if not errs or not any("X" in e or "x" in e for e in errs):
        raise AssertionError(f"X hidden as 0 not refused: {errs[:3]}")
    s = Scn()
    s.x.append((s.edge0 + 7 * P, "uio_ext", "0000z000"))
    s.inp["uio_ext"] = s.inp["uio_ext"][:1]                # (the z sits between recorded input changes)
    if not a.check(w0, info, s.record(), s.vcd()):
        raise AssertionError("Z on the outer level after edge 0 not refused by the check")
    s = Scn()
    s.x.append((s.edge0 + 9 * P, "uo_out", "x0000001"))    # uo_out[7] = MISO: not a pad of the view
    w, info = a.pad_wave(s.vcd())
    eq(a.check(w, info, s.record(), s.vcd()), [], "X on uo_out[7] (not compared)")


@test
def cli_x_read_as_0_adapter_is_wrong():
    """the blind bad adapter of A9b, made here: a copy of adapter.py whose pad_wave reads X as 0, run with the CLI
    and --check on a dump with X hiding a 0 -> ADAPTER wrong (exit 1)"""
    import importlib.util
    import json as _json
    import tempfile
    import contextlib
    import io
    src = os.path.join(os.path.abspath(os.environ.get("HOST_IMPL", os.path.dirname(HERE))), "adapter.py")
    text = open(src).read()
    old = """            if b not in "01":
                raise AdapterError(f"{pad} ({src}[{bit}]) is {b!r} at {t * ts} ps (at or after edge 0)")"""
    if text.count(old) != 1:
        raise AssertionError("the X refusal of pad_wave not found once in adapter.py")
    bad = text.replace(old, "            if b not in \"01\":\n                b = \"0\"")
    sx = _x_scn("0000x100")
    with tempfile.TemporaryDirectory() as td:
        with open(os.path.join(td, "adapter.py"), "w") as f:
            f.write(bad)
        with open(os.path.join(td, "pins.vcd"), "w") as f:
            f.write(sx.vcd())
        with open(os.path.join(td, "record.json"), "w") as f:
            _json.dump(sx.record(), f)
        os.environ.setdefault("HOST_REPO", REPO)
        spec = importlib.util.spec_from_file_location("adapter_x_as_0", os.path.join(td, "adapter.py"))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = m.main([os.path.join(td, "pins.vcd"), "--pad", os.path.join(td, "pad.vcd"), "--check",
                         os.path.join(td, "record.json")])
    line = out.getvalue().strip().splitlines()[-1]
    if rc != 1 or not line.startswith("ADAPTER wrong"):
        raise AssertionError(f"X-read-as-0 adapter: rc={rc} {line[:200]}")


def main():
    npass = nfail = 0
    for fn in RESULTS:
        try:
            fn()
            print(f"PASS {fn.__name__}")
            npass += 1
        except Exception:  # noqa: BLE001 - every failure is reported
            print(f"FAIL {fn.__name__}\n{traceback.format_exc(limit=3)}")
            nfail += 1
    print(f"ADAPTER-OFFLINE SUMMARY pass={npass} fail={nfail}")
    return 1 if nfail else 0


if __name__ == "__main__":
    sys.exit(main())

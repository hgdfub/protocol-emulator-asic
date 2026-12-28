#!/usr/bin/env python3
"""Tests of tools/ditto/rtl/w3set.py (the W3 run -> W6-C5 bench spec translator; docs/plans/w6-c2/README.md §5).
Local (through tools/hostguard/hostguard.sh) or in the HDL image, from the repository root:
    python3 -B tools/ditto/rtl/test/test_w3set.py
W3SET_IMPL=DIR imports w3set from DIR instead (the red run: DIR = tools/ditto/rtl/test/stubs, whose w3set raises
NotImplementedError everywhere). Prints "W3SETTEST ok|wrong <name>: ..." per test and last
"W3SETTEST SUMMARY pass=N fail=M"; exit 1 if M > 0. Every loop over steps is bounded by the steps' count.

The body checker [walk] replays the driver's position arithmetic (test/rec/rec_driver.py: a frame occupies
A.2.2's 8 * nbits + 13 cycles from the cycle after the last one; events wait for their cycle and fail when it is
already past; idle n advances n cycles) and returns the OP cycles, the event cycles and the failures; it is
written from rec_driver.py and hostframes.py, not from w3set.py."""
import importlib
import json
import os
import random
import sys
import tempfile
import traceback

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", ".."))
IMPL = os.environ.get("W3SET_IMPL", os.path.join(ROOT, "tools", "ditto", "rtl"))
sys.path.insert(0, IMPL)
sys.path.insert(1, os.path.join(ROOT, "test", "rec"))
w3set = importlib.import_module("w3set")
import hostframes as hf  # noqa: E402

FIX = os.path.join(ROOT, "tools", "modelrun", "test", "fixtures")
SCEN = os.path.join(ROOT, "tools", "ditto", "scenarios")
TABLE = os.path.join(ROOT, "docs", "plans", "w3-wp8a-tdd", "runs-table.txt")

results = []


def check(name, fn):
    try:
        fn()
        results.append((name, True, ""))
    except Exception as e:  # noqa: BLE001  a test fails on any exception, never stops the others
        results.append((name, False, f"{type(e).__name__}: {e} | {traceback.format_exc().splitlines()[-2].strip()}"))


def tr_file(path, name=None, **kw):
    with open(path) as f:
        text = f.read()
    return w3set.translate(text, name or os.path.basename(path)[:-4], os.path.dirname(path), **kw)


def tr_text(text, sdir=FIX, **kw):
    return w3set.translate(text, "t", sdir, **kw)


def body(spec):
    """the steps between the prologue (ends with the HIFCLR frame) and the RECCLOSE frame"""
    st = spec["steps"]
    i = next(k for k, s in enumerate(st) if s.get("kind") == "hifclr")
    j = next(k for k, s in enumerate(st) if s.get("kind") == "recclose")
    return st[i + 1:j]


def frame_ops(s):
    f = getattr(hf, s["kind"])(*s["args"])
    miso = [0x80, 0x11 if s["kind"] == "xfer" else f.ack] + [0x5A] * (len(f.mosi) - 2)
    nb = 8 * len(f.mosi)
    return [c for c, _ in hf.expected_ops(f, miso)], hf.schedule(nb)[2]


def walk(steps):
    """(ops [(rel cycle, step index)], events [(rel cycle, port, bit, level, step index)], failures)"""
    pos, ops, evs, fails, last_op = -1, [], [], [], {}
    for k, s in enumerate(steps):
        op = s["op"]
        if op == "idle":
            pos += s["cycles"]
        elif op == "frame":
            o, n = frame_ops(s)
            first = pos + 1
            for c in o:
                ops.append((first + c, k))
            last_op[s.get("mark")] = first + o[-1] if o else first + n - 1
            pos = first + n - 1
        elif op == "events":
            a = s["anchor"]
            base = pos + 1 if a == "now" else last_op[a.split(":", 1)[1]]
            for dt, port, bit, v in sorted(s["list"]):
                c = base + dt
                if c > pos:
                    pos = c
                if pos != c:
                    fails.append(f"step {k}: event for cycle {c} while the driver is in cycle {pos}")
                evs.append((c, port, bit, v, k))
        else:
            fails.append(f"step {k}: unexpected step {op} in the body")
    return ops, evs, fails


def ok_spec(spec):
    assert spec["mode"] == "STREAM" and spec["W"] == 4 and spec["k_trace"] == 1 and spec["cfg0"] == 0x010D
    assert spec["frame_pads"] == [2] and spec["trace_pads"] == {"0": [3], "1": [4], "2": [5], "3": [6]}
    st = spec["steps"]
    m = [s for s in st if s.get("mark") == "map"]
    assert len(m) == 1 and m[0]["args"] == [3, 0, [0x3C00, 0x4A30, 0x0013]], m
    assert st[0]["op"] == "reset" and st[-3]["kind"] == "recclose" and st[-2]["op"] == "poll"
    ops, evs, fails = walk(body(spec))
    assert not fails, fails
    return ops, evs


# ---------------------------------------------------------------------------------------------------- tests

def t_drive20():
    sp = tr_file(os.path.join(FIX, "drive20.txt"))
    ops, _ = ok_spec(sp)
    fr = [s for s in body(sp) if s["op"] == "frame"]
    assert [s["kind"] for s in fr] == ["wprog", "wcfg", "wcfg", "wcfg", "ctrl"], fr
    assert fr[0]["args"] == [0, 0, [0xCA11, 0xCA10, 0x6500]]
    assert fr[2]["args"] == [3, 0, [0x3C01]], fr[2]              # OSEL_UO_A 0x0001 with select 15 on uo_out[2]
    assert fr[4]["args"] == [0, 1]
    assert any("OSEL_UO_A 0x0001 written as 0x3C01" in x for x in sp["translation"]["notes"])
    assert sp["steps"][0]["ui"] == 0x40 and sp["steps"][0]["uio"] == 0
    assert len(ops) == 7


def t_turnaround_event_offset():
    sp = tr_file(os.path.join(FIX, "turnaround.txt"))
    ops, evs = ok_spec(sp)
    ev = [s for s in body(sp) if s["op"] == "events"]
    assert len(ev) == 1 and ev[0]["anchor"] == "op:u3" and ev[0]["list"] == [[39, "ui", 0, 1]], ev
    assert evs[0][0] - ops[-1][0] == 39                          # 39 cycles after START's OP, as the script


def t_pulse20_collapse_and_anchor_now():
    sp = tr_file(os.path.join(FIX, "pulse20.txt"))
    _, evs = ok_spec(sp)
    assert sp["steps"][0]["ui"] == 0x48                          # ui_in_3 = 1 at time 0
    ev = [s for s in body(sp) if s["op"] == "events"]
    assert len(ev) == 1 and ev[0]["anchor"] == "now"
    got = sorted(ev[0]["list"])
    # uio_in_0: 6000 ns -> cycle 300, 6100 -> 305; uio_in_1: 6010 -> 300, 6110 -> 305; uio_in_2: 6005 and 6015 in
    # cycle 300 collapse to 0 (no change: dropped). Offsets from script cycle 256.
    assert got == [[44, "uio", 0, 1], [44, "uio", 1, 1], [49, "uio", 0, 0], [49, "uio", 1, 0]], got
    assert any("collapsed" in x for x in sp["translation"]["notes"])


def t_pulse25_period():
    sp = tr_file(os.path.join(FIX, "pulse25.txt"))
    ok_spec(sp)
    ev = [s for s in body(sp) if s["op"] == "events"][0]["list"]
    assert sorted(ev) == [[44, "ui", 1, 1], [44, "uio", 0, 1], [49, "uio", 0, 0]], ev   # 7500 // 25 = 300
    assert sp["period_ns"] == 20 and sp["translation"]["script_period_ns"] == 25
    assert any("period 25" in x for x in sp["translation"]["notes"])


def t_ops_never_earlier():
    # opcycles: OPs at 256-257 (load), 258, 270, 290, 300-302 (load), 310: every OP's (RTL - script) offset grows
    sp = tr_file(os.path.join(FIX, "opcycles.txt"))
    ops, _ = ok_spec(sp)
    script = [256, 257, 258, 270, 290, 300, 301, 302, 310]
    assert len(ops) == len(script), ops
    offs = [r - s for (r, _), s in zip(ops, script)]
    assert all(b >= a for a, b in zip(offs, offs[1:])), offs
    # an idle step keeps a long script gap: OP gap at least the script's
    assert all((ops[i + 1][0] - ops[i][0]) >= script[i + 1] - script[i] for i in range(len(script) - 1))


def t_long_gap_kept():
    text = ("load 256 0 park.hex\nop 300 wcfg 3 0x05 0\nop 5000 start 0\nrun 5100\n")
    sp = tr_text(text)
    ops, _ = ok_spec(sp)
    assert ops[-1][0] - ops[-2][0] >= 4700, ops                  # START not earlier than 4700 cycles after the WCFG
    assert any(s["op"] == "idle" for s in body(sp))


def t_shift_noted():
    text = ("load 256 0 park.hex\nop 300 start 0\npad 6040 ui_in_1 1\npad 6200 ui_in_1 0\nrun 400\n")
    sp = tr_text(text)
    ops, evs = ok_spec(sp)
    # 2 cycles after the OP: inside the frame (end = OP + 10) -> the segment moves to OP + 11, the second event
    # keeps its distance (8 cycles later in the script: 6200 // 20 = 310)
    assert evs[0][0] - ops[-1][0] == 11 and evs[1][0] - evs[0][0] == 8, (ops, evs)
    assert any("shifted by 9 cycles" in x for x in sp["translation"]["notes"]), sp["translation"]["notes"]


def t_tail_idle():
    sp = tr_file(os.path.join(FIX, "turnaround.txt"))
    st = body(sp)
    assert st[-1]["op"] == "idle" and st[-1]["cycles"] == 319 - 300, st[-1]   # run 320: last cycle 319, event in 300


def t_refusals():
    cases = [
        ("op 300 raw 7 0x3FF 0xFFFF\nrun 400\n", "raw OP type 7"),
        ("od uio_in_0\nrun 400\n", "od line"),
        ("op 300 wcfg 3 0x01 0x0001\nrun 400\n", "OSEL_UO_B"),
        ("op 300 wcfg 3 0x02 0x0001\nrun 400\n", "OSEL_UO_C"),
        ("op 300 wcfg 3 0x00 0x0400\nrun 400\n", "bits [14:10]"),
        ("op 300 wcfg 0 0x40 0x0001\nrun 400\n", "> 0x3F"),
        ("op 300 wevt 0 0\nrun 400\n", "both masks 0"),
        ("load 256 0 three.hex\npad 5130 uio_in_0 1\nrun 400\n", "inside the OPs"),
        ("pad 100 uio_in_0 1\nrun 400\n", "inside the scrub"),
    ]
    for text, why in cases:
        try:
            tr_text(text)
        except w3set.Refuse as e:
            assert why in str(e), (text, str(e))
            continue
        raise AssertionError(f"not refused: {text!r}")


def t_drop_raw7_variant():
    text = "load 256 0 park.hex\nop 300 start 0\nop 400 raw 7 0x3FF 0xFFFF\nop 500 stop 0\nrun 600\n"
    sp = tr_text(text, drop_raw7=True)
    ops, _ = ok_spec(sp)
    assert len(ops) == 3 and any("type 7" in x for x in sp["translation"]["notes"])


def t_wprog_running_no_ack():
    text = "load 256 0 park.hex\nop 300 start 0\nop 400 wprog 0 0 0xCA11\nop 500 stop 0\nop 600 wprog 0 0 0xCA11\nrun 700\n"
    sp = tr_text(text)
    ok_spec(sp)
    fr = [s for s in body(sp) if s["op"] == "frame" and s["kind"] == "wprog"]
    assert "check_ack" not in fr[0] and fr[1].get("check_ack") is False and "check_ack" not in fr[2], fr
    assert any("A.6.3 P5" in x for x in sp["translation"]["notes"])


def t_ctrl_push_pop_wevt_wreg():
    text = ("op 300 wreg 0 0 0x1234\nop 301 push 1 0x00AB\nop 302 wevt 0x05 0\nop 303 pop 2\nop 304 clear_latch\n"
            "op 305 mode_shadow 1\nop 306 reset 2\nop 307 step 0\nrun 320\n")
    sp = tr_text(text)
    ok_spec(sp)
    fr = [(s["kind"], s["args"]) for s in body(sp) if s["op"] == "frame"]
    assert fr == [("wreg", [0, 0, 0x1234]), ("xfer", [1, 3, 0, 1, [0x00AB]]), ("wevt", [5, 0]),
                  ("xfer", [3, 2, 1, 0, []]), ("ctrl", [3, 1]), ("ctrl", [1, 6]), ("ctrl", [2, 4]),
                  ("ctrl", [0, 3])], fr
    # the OPs these frames issue are the ones modelrun.ml parse_op makes (type, addr, data)
    want = [(6, 0x000, 0x1234), (3, 0x100, 0x00AB), (5, 0, 0x0005), (4, 0x200, 0), (2, 0x301, 0), (2, 0x106, 0),
            (2, 0x204, 0), (2, 0x003, 0)]
    got = []
    for kind, args in fr:
        f = getattr(hf, kind)(*args)
        miso = [0x80, 0x11 if kind == "xfer" else f.ack] + [0x5A] * (len(f.mosi) - 2)
        got += [tuple(op) for _, op in hf.expected_ops(f, miso)]
    assert got == want, got


def t_all_fixtures_and_scenarios():
    for f in ["drive20", "drive25", "opcycles", "pulse20", "pulse25", "turnaround", "turnaround_mid", "export",
              "reject", "notmodelled"]:
        ok_spec(tr_file(os.path.join(FIX, f + ".txt")))
    for s in ["pin_setx", "pin_listen", "pin_readback", "pin_open_drain", "pin_uo_attn", "pin_shadow_mute", "oe_fall"]:
        sp = tr_file(os.path.join(SCEN, s + ".txt"))
        ops, evs = ok_spec(sp)
    sp = tr_file(os.path.join(SCEN, "pin_setx.txt"))
    assert sp["steps"][0]["uio"] == 1                            # uio_in_0 = 1 from time 0


def t_pin_listen_events():
    sp = tr_file(os.path.join(SCEN, "pin_listen.txt"))
    ops, evs = ok_spec(sp)
    # ui_in_4 1 at script cycle 290, 0 at 310; START (last OP) at 259: offsets 31 and 51 from START's OP
    assert [(c - ops[-1][0], p, b, v) for c, p, b, v, _ in evs] == [(31, "ui", 4, 1), (51, "ui", 4, 0)], evs


def t_stress():
    sys.path.insert(0, SCEN)
    gs = importlib.import_module("gen_stress")
    text = gs.script(seed=8, cycles=20000, hexdir=SCEN)
    try:
        w3set.translate(text, "stress_seed8", SCEN)
        raise AssertionError("stress_seed8 as written was not refused")
    except w3set.Refuse as e:
        assert "type 7" in str(e), str(e)
    sp = w3set.translate(text, "stress_seed8-noop7", SCEN, source="stress_seed8:variant-noop7", drop_raw7=True)
    ops, evs = ok_spec(sp)
    assert sp["source"] == "stress_seed8:variant-noop7"
    assert any("type 7" in x for x in sp["translation"]["notes"])
    assert any("A.6.3 P5" in x for x in sp["translation"]["notes"])   # the WPROG to running core0
    assert len(evs) > 1000, len(evs)


def t_usb_like():
    # the USB scripts of test/usb_model/cases.py (built in the batch with pasm); here one case with a stand-in
    # firmware of 150 words and 12 config records, the same event and OP structure
    sys.path.insert(0, os.path.join(ROOT, "test", "usb_model"))
    cases = importlib.import_module("cases")
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, "usb_device.hex"), "w") as f:
            f.write("".join("6500\n" for _ in range(150)))
        recs = [(f"R{k}", k, 0x100 + k) for k in range(12)]
        for cid, per, fac in (("U-01", 20, 0.985), ("U-03", 25, 1.015)):
            case = next(c for c in cases.all_cases() if c.cid == cid)
            text, _ = cases.script(case, per, fac, "usb_device.hex", recs, 150)
            sp = w3set.translate(text, f"{cid}_x", d)
            ops, evs = ok_spec(sp)
            assert sp["steps"][0]["uio"] == 0x02, sp["steps"][0]  # idle J: D+ 0, D- 1 at time 0
            n_pad = sum(1 for x in text.splitlines() if x.startswith("pad ") and int(x.split()[1]) > 0)
            assert len(evs) == n_pad, (len(evs), n_pad)   # every packet edge is one event (33 cycles a bit)


def t_runs_table():
    ids = w3set.w3runs(TABLE)
    assert len(ids) == 102, len(ids)
    assert "hosterr" not in ids and ids[0] == "drive20" and "stress_seed8" in ids
    assert sum(1 for x in ids if x.startswith("U-")) == 84
    assert len(set(ids)) == 102


def t_cli_spec_and_exclude():
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "x.json")
        rc = w3set.main(["spec", os.path.join(FIX, "turnaround.txt"), "turnaround", out])
        assert rc == 0 and json.load(open(out))["name"] == "turnaround"
        p = os.path.join(d, "bad.txt")
        open(p, "w").write("op 300 raw 7 0 0\nrun 400\n")
        rc = w3set.main(["spec", p, "bad", os.path.join(d, "bad.json")])
        assert rc == 3 and not os.path.exists(os.path.join(d, "bad.json"))


def t_random_scripts_walk():
    # bounded random scripts (OPs and events in arbitrary order): the body never makes the driver fail and keeps
    # the OP order; 40 scripts
    rnd = random.Random(5)
    for it in range(40):
        lines, c = [], 256
        for _ in range(rnd.randint(1, 8)):
            c += rnd.randint(1, 400)
            lines.append(f"op {c} wcfg 0 0x{rnd.randint(0, 0x3F):02X} 0x{rnd.randint(0, 0xFFFF):04X}")
        end = c + rnd.randint(1, 500)
        for _ in range(rnd.randint(0, 30)):
            t = rnd.randint(256 * 20, end * 20 - 1)
            lines.append(f"pad {t} {rnd.choice(w3set.PAD_NAMES)} {rnd.randint(0, 1)}")
        lines.append(f"run {end}")
        sp = tr_text("\n".join(lines) + "\n")
        ops, evs = ok_spec(sp)
        assert len(ops) == len([x for x in lines if x.startswith("op")])
        assert [k for _, k in ops] == sorted(k for _, k in ops)


TESTS = [t_drive20, t_turnaround_event_offset, t_pulse20_collapse_and_anchor_now, t_pulse25_period,
         t_ops_never_earlier, t_long_gap_kept, t_shift_noted, t_tail_idle, t_refusals, t_drop_raw7_variant,
         t_wprog_running_no_ack, t_ctrl_push_pop_wevt_wreg, t_all_fixtures_and_scenarios, t_pin_listen_events,
         t_stress, t_usb_like, t_runs_table, t_cli_spec_and_exclude, t_random_scripts_walk]


def main():
    for t in TESTS:
        check(t.__name__, t)
    for n, ok, why in results:
        print(f"W3SETTEST {'ok' if ok else 'wrong'} {n}{': ' + why[:300] if why else ''}")
    p = sum(1 for _, ok, _ in results if ok)
    print(f"W3SETTEST SUMMARY pass={p} fail={len(results) - p} impl={IMPL}")
    return 0 if p == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Tests of tools/modelrun step B3 (W3 WP8b, docs/plans/2026-11-15-w3-wp8b-subplan.md row B3): the open-drain
loop (script directive `od`) and the POP log (CLI option --pop-log). Receipts: docs/plans/w3-modelrun-tdd/b3-*.

usage, from the stage root after
    dune build tools/modelrun/modelrun_cli.exe tools/asm/pasm.exe [tools/rs1/rs1sim.exe]
  python3 tools/modelrun/test_b3/test_b3.py --build _build/default [--rs1sim] [--work DIR]
One PASS/FAIL line per check, a SUMMARY line, exit 1 on any failure. --rs1sim adds the cross-check against
tools/rs1/rs1sim (job ... vpad=I and job ... pads xcheck) on scripts whose pad events all lie on edges.
The programs are assembled by tools/asm (pasm) from the sources below; scripts and outputs go to a temporary
directory (or --work). Standard library and test/judges/vcd1.py only.

Expected values are derived from isa.md and from the loop definition of tools/rs1/rs1sim.ml lines 13-21, not
from the runner:
- isa 3.14.2 (and test_modelrun op.start_lands_in_the_named_cycle): START in cycle h, the first instruction
  issues in h+2; isa 3.4: every instruction used here takes 1 cycle (a WAIT until it is met).
- isa 4.13, 1.6, 9.6: a SET executed in cycle c is on the pad at edge c+1. An open-drain vpin with oe = 1 and
  out = 0 pulls its pad (uio_oe = 1, uio_out = 0); out = 1 releases it (uio_oe = 0). A push-pull vpin drives
  uio_out = out with uio_oe = oe.
- the loop: V(c) = (external level just before edge c-1) AND NOT pull(c-2), pull(k) = uio_oe AND NOT uio_out in
  cycle k; an edge-aligned external change at k*P is sampled at edge k+1 and is V from k+2 (as for any pad).
- isa 4.3: WAIT P0 retires in the first cycle t >= its issue with VIS(vp0)(t) = 1; the next instruction
  executes in t+1.
- isa 2.11: a pop is accepted iff the RX FIFO is not empty at the start of the cycle (no fall-through: a word
  pushed in cycle t can be popped from t+1); FIFO order. A rejected OP is an OP_REJ note (test_modelrun).
Pins of the open-drain scripts (core0): vp0 = SCL on uio[2] (input uio_in_2 = index 7), vp1 = SDA on uio[3]
(uio_in_3 = index 8), both open-drain; vp2 push-pull on uo_out[0] (a marker); LISTEN_EN = 0.
"""
import argparse
import hashlib
import pathlib
import random
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "test" / "judges"))
import vcd1  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--build", default="_build/default")
ap.add_argument("--rs1sim", action="store_true")
ap.add_argument("--work")
A = ap.parse_args()
BUILD = pathlib.Path(A.build).resolve()
CLI = BUILD / "tools" / "modelrun" / "modelrun_cli.exe"
PASM = BUILD / "tools" / "asm" / "pasm.exe"
RS1 = BUILD / "tools" / "rs1" / "rs1sim.exe"
W = pathlib.Path(A.work).resolve() if A.work else pathlib.Path(tempfile.mkdtemp(prefix="b3-"))
W.mkdir(parents=True, exist_ok=True)

PADS = [f"ui_in_{i}" for i in range(5)] + [f"uio_in_{j}" for j in range(8)]
VEES = ["v_" + p for p in PADS]
OUTS = [f"uo_out_{i}" for i in range(7)] + [f"uio_out_{j}" for j in range(8)] + [f"uio_oe_{j}" for j in range(8)]


class Check(Exception):
    pass


def fail(msg):
    raise Check(msg)


RESULTS = []


def test(name, f):
    try:
        f()
        RESULTS.append((name, None))
    except Check as e:
        RESULTS.append((name, str(e)))
    except Exception as e:  # noqa: BLE001 - an unexpected exception is a failure with its text
        RESULTS.append((name, f"exception {e!r}"))


# ---------------------------------------------------------------- programs (pasm sources)

PROGS = {
    # pull SCL (vp0, uio[2]) low: SETX in 272 -> pad pulled from edge 273; SETV vp0=1 in 277 -> released at 278
    "pull0": """
        SETX vp0=0
        NOP
        NOP
        NOP
        NOP
        SETV vp0=1
        PARK
""",
    # the same on SDA (vp1, uio[3])
    "pull1": """
        SETX vp1=0
        NOP
        NOP
        NOP
        NOP
        SETV vp1=1
        PARK
""",
    # pull SCL in 273-274, release from edge 275, WAIT P0 (issues 275), then the marker vp2 = uo_out[0]
    "wait0": """
        SETX vp0=0
        NOP
        SETV vp0=1
        WAIT P0
        SETX vp2=1
        PARK
""",
    # vp1 push-pull on uio[3] (VPIN_OD = vp0 only): drive 1 from edge 273, 0 from 275 (a pull-down), oe 0 from 277
    "pp1": """
        SETX vp1=1
        NOP
        SETV vp1=0
        NOP
        SETD vp1=0
        PARK
""",
    # an I2C-like master loop: clock SCL and SDA in turn, each time waiting until the line is seen high
    "loop": """
top:    SETX vp0=0
        NOP
        SETV vp0=1
        WAIT P0
        SETX vp1=0
        NOP
        SETV vp1=1
        WAIT P1
        SETX vp2=1
        NOP
        SETX vp2=0
        JMP top
""",
    # POP log: core0 pushes X (0xBEEF from the host) in 272, 0x123 in 274, 0x7FF in 276
    "push0": """
        PUSH X
        LDI X,#0x123
        PUSH X
        LDI X,#0x7FF
        PUSH X
        PARK
""",
    # core1 pushes X (0x5A5A from the host) in its first cycle
    "push1": """
        PUSH X
        PARK
""",
}
HEX = {}


def assemble():
    for name, src in PROGS.items():
        s = W / f"{name}.s"
        s.write_text(f"; tools/modelrun test_b3 program {name}\n" + src)
        p = subprocess.run([str(PASM), str(s)], capture_output=True, text=True)
        if p.returncode != 0 or p.stderr.strip():
            raise SystemExit(f"pasm {s}: rc={p.returncode} {p.stderr.strip()}")
        HEX[name] = W / f"{name}.hex"
        HEX[name + ".words"] = len([l for l in HEX[name].read_text().splitlines() if l.strip() and not l.startswith("#")])


def od_cfg(c0=263, vpin_od=0x0003, osel_uio=0x2100, start=270):
    return [f"op {c0} wcfg 0 0x11 0x0087      # VPIN_IN core0: vp0 <- 7 (uio_in_2), vp1 <- 8 (uio_in_3)",
            f"op {c0 + 1} wcfg 0 0x12 0x{vpin_od:04X}      # VPIN_OD core0",
            f"op {c0 + 2} wcfg 3 0x03 0x{osel_uio:04X}      # OSEL_UIO_A: uio[2] <- core0 vp0, uio[3] <- core0 vp1",
            f"op {c0 + 3} wcfg 3 0x00 0x0003      # OSEL_UO_A: uo_out[0] <- core0 vp2 (push-pull marker)",
            f"op {c0 + 4} wcfg 3 0x05 0           # LISTEN_EN = 0",
            f"op {start} start 0                 # h = {start}: first instruction in {start + 2}"]


def script(name, prog, P=20, od=("uio_in_2", "uio_in_3"), ext=(), run=300, cfg=None, extra=()):
    """ext: [(t_ns, pad, level)] beyond the pull-ups (uio_in_2 = uio_in_3 = 1 at time 0)."""
    lines = [f"# tools/modelrun test_b3: {name}", f"period {P}"]
    if od:
        lines.append("od " + " ".join(od))
    lines.append(f"load 256 0 {HEX[prog].name}")
    lines += cfg if cfg is not None else od_cfg()
    lines += list(extra)
    for t, pad, lv in [(0, "uio_in_2", 1), (0, "uio_in_3", 1)] + list(ext):
        lines.append(f"pad {t} {pad} {lv}")
    lines.append(f"run {run}")
    path = W / f"{name}.txt"
    path.write_text("\n".join(lines) + "\n")
    return path


def cli(*args):
    p = subprocess.run([str(CLI)] + [str(a) for a in args], capture_output=True, text=True)
    return p.returncode, p.stdout, p.stderr


def run(path, *opts, tag=None):
    vcd = W / f"{tag or path.stem}.vcd"
    if vcd.exists():
        vcd.unlink()
    rc, _, err = cli(path, vcd, *opts)
    if rc != 0:
        fail(f"CLI on {path.name}: exit {rc}: {err.strip()}")
    if not vcd.exists():
        fail(f"the CLI wrote no {vcd.name}")
    return vcd1.parse_file(str(vcd)), notes(err), vcd


def notes(err):
    return [l[len("modelrun: note: "):] for l in err.splitlines() if l.startswith("modelrun: note: ")]


def show(l):
    return "[" + "; ".join(f"{t}:{v}" for t, v in l) + "]"


def expect(w, name, want):
    got = w.changes(name)
    if got != want:
        fail(f"{name}: got {show(got)}, want {show(want)}")


def quiet(w, names, want0=None):
    for n in names:
        want = [(0, want0.get(n, 0) if want0 else 0)]
        if w.changes(n) != want:
            fail(f"{n}: got {show(w.changes(n))}, want {show(want)}")


def rise(w, name):
    for t, v in w.changes(name)[1:]:
        if v == 1:
            return t
    fail(f"{name} never rises")


def no_notes(ns):
    if ns:
        fail(f"unexpected notes: {ns}")


def per_cycle(changes, n, P):
    out, k, cur = [0] * n, 0, changes[0][1]
    for c in range(n):
        while k < len(changes) and changes[k][0] <= c * P:
            cur = changes[k][1]
            k += 1
        out[c] = cur
    return out


# ---------------------------------------------------------------- tests

def t_pull(P):
    def f():
        w, ns, _ = run(script(f"pull0_{P}", "pull0", P=P))
        expect(w, "uio_in_2", [(0, 1)])                                    # the external level is kept
        expect(w, "uio_oe_2", [(0, 0), (273 * P, 1), (278 * P, 0)])         # the chip pulls 273..277
        expect(w, "uio_out_2", [(0, 0)])
        expect(w, "v_uio_in_2", [(0, 1), (275 * P, 0), (280 * P, 1)])       # seen 2 cycles later
        if rise(w, "v_uio_in_2") - w.changes("uio_oe_2")[2][0] != 2 * P:
            fail("release -> V not 2 cycles")
        no_notes(ns)
    return f


def t_other_pads():
    w, _, _ = run(script("pull0_20b", "pull0"))
    expect(w, "v_uio_in_3", [(0, 1)])
    expect(w, "uio_in_3", [(0, 1)])
    quiet(w, [v for v in VEES if v not in ("v_uio_in_2", "v_uio_in_3")])
    quiet(w, [o for o in OUTS if o != "uio_oe_2"])


def t_pull1():
    w, ns, _ = run(script("pull1_20", "pull1"))
    expect(w, "uio_oe_3", [(0, 0), (273 * 20, 1), (278 * 20, 0)])
    expect(w, "v_uio_in_3", [(0, 1), (275 * 20, 0), (280 * 20, 1)])
    expect(w, "v_uio_in_2", [(0, 1)])
    expect(w, "uio_oe_2", [(0, 0)])
    no_notes(ns)


P2_EXT = [(271 * 20, "uio_in_2", 0), (275 * 20, "uio_in_2", 1), (285 * 20 + 7, "uio_in_2", 0),
          (290 * 20 + 3, "uio_in_2", 1)]


def t_truth_table():
    # external low, chip released (273-274); both low (275-276); external high, chip low (277-279); both high
    # (280-286); external low mid-cycle 5707 ns -> edge 286 -> V 287; high at 5803 ns -> edge 291 -> V 292
    w, ns, _ = run(script("wand_20", "pull0", ext=P2_EXT))
    expect(w, "uio_in_2", [(0, 1), (5420, 0), (5500, 1), (5707, 0), (5803, 1)])
    expect(w, "uio_oe_2", [(0, 0), (273 * 20, 1), (278 * 20, 0)])
    expect(w, "v_uio_in_2", [(0, 1), (273 * 20, 0), (280 * 20, 1), (287 * 20, 0), (292 * 20, 1)])
    no_notes(ns)


def t_wait_release():
    # V(275) = V(276) = 0 (pulled in 273, 274), V(277) = 1: WAIT P0 issued in 275 retires in 277, SETX vp2 in 278,
    # uo_out_0 at edge 279 (open loop: 277; the loop one cycle late: 277, one cycle early: 278)
    w, ns, _ = run(script("wait0_20", "wait0"))
    expect(w, "uio_oe_2", [(0, 0), (273 * 20, 1), (275 * 20, 0)])
    expect(w, "v_uio_in_2", [(0, 1), (275 * 20, 0), (277 * 20, 1)])
    expect(w, "uo_out_0", [(0, 0), (279 * 20, 1)])
    no_notes(ns)


def t_wait_stretch():
    # the external device holds SCL low from 274*P to 300*P: V = 1 from 302, WAIT retires 302, uo_out_0 at 304
    w, ns, _ = run(script("stretch_20", "wait0", ext=[(274 * 20, "uio_in_2", 0), (300 * 20, "uio_in_2", 1)], run=320))
    expect(w, "uio_in_2", [(0, 1), (274 * 20, 0), (300 * 20, 1)])
    expect(w, "v_uio_in_2", [(0, 1), (275 * 20, 0), (302 * 20, 1)])
    expect(w, "uo_out_0", [(0, 0), (304 * 20, 1)])
    no_notes(ns)


def t_only_named():
    w, ns, vcd = run(script("pull0_not_od", "pull0", od=("uio_in_3",)))
    expect(w, "uio_oe_2", [(0, 0), (273 * 20, 1), (278 * 20, 0)])
    expect(w, "v_uio_in_2", [(0, 1)])                                       # uio_in_2 is not od: open loop
    w2, ns2, vcd2 = run(script("pull0_no_od", "pull0", od=()))
    expect(w2, "v_uio_in_2", [(0, 1)])
    if b"open-drain pads" in vcd2.read_bytes():
        fail("a script without od lines has the open-drain header line")
    no_notes(ns + ns2)


def t_push_pull():
    w, ns, _ = run(script("pp1_20", "pp1", cfg=od_cfg(vpin_od=0x0001)))
    expect(w, "uio_oe_3", [(0, 0), (273 * 20, 1), (277 * 20, 0)])
    expect(w, "uio_out_3", [(0, 0), (273 * 20, 1), (275 * 20, 0)])
    expect(w, "v_uio_in_3", [(0, 1), (277 * 20, 0), (279 * 20, 1)])         # the push-pull 0 is a pull-down
    if len(ns) != 1 or not ns[0].startswith("cycle 273:") or "uio_in_3" not in ns[0] or "push-pull" not in ns[0]:
        fail(f"notes {ns}: want one note for cycle 273 naming uio_in_3 and push-pull")


def t_contention():
    # the external device pulls uio_in_3 low from 268*P to 276*P while the chip drives 1 push-pull (273-274):
    # wired-AND -> V = 0 from 270 to 278, then 1 (rs1sim, which takes uio_out, would give V(275) = V(276) = 1)
    w, ns, _ = run(script("pp1_cont_20", "pp1", cfg=od_cfg(vpin_od=0x0001),
                          ext=[(268 * 20, "uio_in_3", 0), (276 * 20, "uio_in_3", 1)]))
    expect(w, "v_uio_in_3", [(0, 1), (270 * 20, 0), (279 * 20, 1)])
    if len(ns) != 1 or not ns[0].startswith("cycle 273:"):
        fail(f"notes {ns}: want one note for cycle 273")


def t_judge_view():
    for name, prog, ext, n in (("wand_20", "pull0", P2_EXT, 300),
                               ("stretch_20", "wait0", [(274 * 20, "uio_in_2", 0), (300 * 20, "uio_in_2", 1)], 320)):
        w, _, _ = run(script(name, prog, ext=ext, run=n), tag=name + "_jv")
        jv = vcd1.judge_view(w, {"i2c_scl": "uio_2", "i2c_sda": "uio_3"}, {"i2c_scl", "i2c_sda"})
        vcd1.validate_view(jv, {"view": "judge", "clk_ns": 20, "open_drain": ["i2c_scl", "i2c_sda"]})
        for line, vn in (("i2c_scl", "v_uio_in_2"), ("i2c_sda", "v_uio_in_3")):
            ch = jv.changes(line)
            bad = [c for c in range(n)
                   if w.value_at(vn, c * 20) != jv.value_at(line, max((c - 1) * 20 - 1, 0))]
            if bad:
                fail(f"{name}: {vn} differs from {line} sampled just before edge c-1 in cycles {bad[:8]}")
            if line == "i2c_scl" and len(ch) < 3:
                fail(f"{name}: the judge line {line} never moves: {show(ch)}")


def t_header():
    _, _, vcd = run(script("pull0_hdr", "pull0"))
    text = vcd.read_text()
    if "$comment open-drain pads (wired-AND loop): uio_in_2 uio_in_3;" not in text:
        fail("the VCD header does not name the od pads")
    w = vcd1.parse_file(str(vcd))
    if sorted(w.names()) != sorted(PADS + OUTS + VEES):
        fail(f"wires {w.names()}")


def t_det():
    s = script("stretch_det", "wait0", ext=[(274 * 20, "uio_in_2", 0), (300 * 20, "uio_in_2", 1)], run=320)
    q = script_pop("pop_det")
    out = []
    for k in (1, 2):
        for p in (s, q):
            vcd, log = W / f"{p.stem}.{k}.vcd", W / f"{p.stem}.{k}.pops"
            rc, _, err = cli(p, vcd, "--pop-log", log)
            if rc != 0:
                fail(f"run {k} of {p.name}: exit {rc} {err.strip()}")
            out.append((p.stem, k, vcd.read_bytes(), log.read_bytes()))
        if k == 1:
            time.sleep(1.1)
    for name in (s.stem, q.stem):
        a = [o for o in out if o[0] == name]
        if a[0][2] != a[1][2] or a[0][3] != a[1][3]:
            fail(f"{name}: two runs differ")
        if b"$enddefinitions" not in a[0][2]:
            fail(f"{name}: no VCD")
    if not [o for o in out if o[0] == q.stem][0][3]:
        fail("the POP run logged nothing")


def script_pop(name):
    lines = [f"# tools/modelrun test_b3: {name}", "period 20",
             f"load 256 0 {HEX['push0'].name}              # cycles 256-261",
             f"load 262 1 {HEX['push1'].name}              # cycles 262-263",
             "op 264 wreg 0 0 0xBEEF      # core0 X",
             "op 265 wreg 1 0 0x5A5A      # core1 X",
             "op 270 start 0              # PUSH X in 272 (0xBEEF), 274 (0x0123), 276 (0x07FF)",
             "op 272 pop 0                # the FIFO is empty at the start of 272: rejected",
             "op 273 pop 0                # 0xBEEF",
             "op 275 start 1              # core1: PUSH X in 277 (0x5A5A)",
             "op 280 pop 0                # 0x0123",
             "op 281 pop 0                # 0x07FF",
             "op 282 pop 0                # empty: rejected",
             "op 285 pop 1                # 0x5A5A",
             "run 300"]
    path = W / f"{name}.txt"
    path.write_text("\n".join(lines) + "\n")
    return path


POP_WANT = "273 0 0xBEEF\n280 0 0x0123\n281 0 0x07FF\n285 1 0x5A5A\n"


def t_pop_log():
    log, st = W / "pop.pops", W / "pop.state"
    for f in (log, st):
        if f.exists():
            f.unlink()
    w, ns, _ = run(script_pop("pop"), "--pop-log", log, "--export", st)
    if not log.exists():
        fail("no POP log written")
    got = log.read_text()
    if got != POP_WANT:
        fail(f"POP log {got!r}, want {POP_WANT!r}")
    lines = st.read_text().splitlines()
    for want in ("core0.RXF.COUNT 0x0", "core1.RXF.COUNT 0x0"):
        if want not in lines:
            fail(f"export lacks {want!r}")


def t_pop_rejected():
    _, ns, _ = run(script_pop("pop_r"), "--pop-log", W / "pop_r.pops")
    cyc = [n.split(":")[0] for n in ns]
    if cyc != ["cycle 272", "cycle 282"] or not all("rejected" in n and "pop 0" in n for n in ns):
        fail(f"notes {ns}: want OP_REJ notes for the pops of cycles 272 and 282 only")


def t_pop_empty():
    s = script("pull0_pop", "pull0")
    log = W / "pull0_pop.pops"
    log.write_text("stale\n")
    _, _, vcd_a = run(s, "--pop-log", log, tag="pull0_pop_a")
    if not log.exists() or log.read_bytes() != b"":
        fail(f"POP log of a run without POPs: {log.read_bytes() if log.exists() else 'missing'!r}, want an empty file")
    _, _, vcd_b = run(s, tag="pull0_pop_b")
    if vcd_a.read_bytes() != vcd_b.read_bytes():
        fail("--pop-log changes the VCD")


def t_pop_stale_removed():
    vcd, log = W / "err.vcd", W / "err.pops"
    vcd.write_text("stale\n")
    log.write_text("stale\n")
    rc, _, err = cli(ROOT / "tools" / "modelrun" / "test" / "fixtures" / "hosterr.txt", vcd, "--pop-log", log)
    if rc != 1:
        fail(f"exit {rc}, want 1")
    if vcd.exists() or log.exists():
        fail("a stale VCD or POP log was left after a run error")


def t_usage():
    s = script("pull0_use", "pull0")
    for args in ([s, W / "u.vcd", "--pop-log"], [s, W / "u.vcd", "--pop-log", W / "a", "--pop-log", W / "b"],
                 [s, W / "u.vcd", "--pops", W / "a"], [s]):
        rc, _, _ = cli(*args)
        if rc != 2:
            fail(f"{[str(a) for a in args[2:]]}: exit {rc}, want 2 (usage)")
    rc, _, _ = cli(s, W / "u.vcd", "--pop-log", W / "u.pops", "--export", W / "u.state")
    if rc != 0 or not (W / "u.pops").exists() or not (W / "u.state").exists():
        fail(f"both options in the other order: exit {rc}")


def bad(name, text, wants):
    def f():
        p = W / f"bad_{name}.txt"
        p.write_text(text)
        rc, _, err = cli(p, W / f"bad_{name}.vcd")
        if rc != 1:
            fail(f"exit {rc}, want 1 (script error)")
        for s in ["script error"] + wants:
            if s not in err:
                fail(f"message {err.strip()!r} lacks {s!r}")
    return f


# ---------------------------------------------------------------- cross-check against tools/rs1/rs1sim

def rand_script(name, P, seed):
    rng = random.Random(seed)
    n = 3000
    ext = []
    for pad, first in (("uio_in_2", 300), ("uio_in_3", 305), ("ui_in_0", 290), ("uio_in_5", 295)):
        t = first
        while True:
            t += rng.randint(1, 40)
            lo = rng.randint(1, 25)
            if t + lo >= n - 10:
                break
            ext += [(t * P, pad, 0), ((t + lo) * P, pad, 1)]
            t += lo
    cfg = od_cfg(c0=256 + HEX["loop.words"], start=280)
    return script(name, "loop", P=P, ext=ext, run=n, cfg=cfg), n


def rs1_v(path, n):
    jobs = W / f"{path.stem}.jobs"
    jobs.write_text("".join(f"job v{i} {path.name} vpad={i}\n" for i in range(13)) + f"job p {path.name} pads xcheck\n")
    out = W / f"{path.stem}.rs1.txt"
    p = subprocess.run([str(RS1), "run", str(jobs), str(out)], capture_output=True, text=True)
    if p.returncode != 0:
        fail(f"rs1sim run: exit {p.returncode} {p.stderr.strip()}")
    sec, cur = {}, None
    for l in out.read_text().splitlines():
        if l.startswith("@error"):
            fail(f"rs1sim: {l}")
        if l.startswith("@job "):
            cur = l.split()[1]
            sec[cur] = []
        elif l.startswith("@end "):
            cur = None
        elif cur is not None:
            sec[cur].append(l.split())
    vr = []
    for i in range(13):
        ch = [(int(f[1]), int(f[2])) for f in sec[f"v{i}"] if f[0] == "v"]
        vr.append(per_cycle(ch, n, 1))
        if ["warns", "0"] not in sec[f"v{i}"]:
            fail(f"rs1sim job v{i}: model warnings")
    pads = [(int(f[1]), int(f[2])) for f in sec["p"] if f[0] == "pad"]
    ps = per_cycle(pads, n, 1)
    xc = [" ".join(f) for f in sec["p"] if f[0] == "xcheck"]
    return vr, ps, xc


def t_xcheck(path, n, P, want_moves, allow_notes=False):
    def f():
        w, ns, _ = run(path, tag=path.stem + "_x")
        if not allow_notes:
            no_notes(ns)
        vm = [per_cycle(w.changes(v), n, P) for v in VEES]
        vr, ps, xc = rs1_v(path, n)
        d_v = [(c, i) for i in range(13) for c in range(n) if vm[i][c] != vr[i][c]]
        d_p = [(c, i) for i in range(13) for c in range(2, n) if vm[i][c] != (ps[c - 2] >> i) & 1]
        moves = sum(1 for c in range(1, n) if vm[7][c] != vm[7][c - 1])
        pulls = sum(per_cycle(w.changes("uio_oe_2"), n, P))
        print(f"  xcheck {path.stem}: {n} cycles x 13 pads; V differences modelrun vs rs1sim vpad: {len(d_v)}; "
              f"vs rs1sim pads (padS(c-2)): {len(d_p)}; {xc[0] if xc else 'no xcheck line'}; "
              f"v_uio_in_2 changes {moves}, cycles SCL pulled by the chip {pulls}; modelrun notes {len(ns)}")
        if d_v or d_p:
            fail(f"differences: vpad {d_v[:6]}, pads {d_p[:6]}")
        if xc != ["xcheck ok"]:
            fail(f"rs1sim xcheck: {xc}")
        if moves < want_moves:
            fail(f"v_uio_in_2 changes {moves} times, want >= {want_moves} (the run must exercise the loop)")
    return f


# ---------------------------------------------------------------- main

def main():
    for exe in [CLI, PASM] + ([RS1] if A.rs1sim else []):
        if not exe.exists():
            raise SystemExit(f"missing {exe}: build it first")
    assemble()
    print(f"# work directory {W}; programs: " + ", ".join(f"{k} {HEX[k + '.words']} words" for k in PROGS))
    test("od.pull_low_seen_2_cycles_later_while_the_script_holds_1 (P 20: oe 273-277, V 0 in 275-279)", t_pull(20))
    test("od.pull_low_seen_2_cycles_later_while_the_script_holds_1 (P 25)", t_pull(25))
    test("od.other_pads_and_wires_unaffected_by_a_pull_on_uio2", t_other_pads)
    test("od.pull_on_vp1_reaches_only_v_uio_in_3", t_pull1)
    test("od.wired_and_truth_table_with_mid_cycle_external_events", t_truth_table)
    test("od.wait_p0_sees_the_chips_own_release_2_cycles_later (marker at edge 279)", t_wait_release)
    test("od.wait_p0_waits_for_the_external_release_of_a_stretched_scl (marker at edge 304)", t_wait_stretch)
    test("od.pads_not_named_by_od_stay_open_loop", t_only_named)
    test("od.push_pull_on_an_od_pad: 0 pulls, 1 is a note", t_push_pull)
    test("od.push_pull_1_against_an_external_low_gives_the_external_level", t_contention)
    test("od.v_equals_vcd1_judge_view_line_sampled_before_edge_c_minus_1", t_judge_view)
    test("od.vcd_header_names_the_od_pads_and_vcd1_parses_49_wires", t_header)
    test("det.same_scripts_twice_identical_vcd_and_pop_log_bytes", t_det)
    test("pop.log_lists_every_accepted_pop_in_order (cycle core word)", t_pop_log)
    test("pop.rejected_pops_are_op_rej_notes_not_log_entries", t_pop_rejected)
    test("pop.no_pop_gives_an_empty_file_and_the_option_does_not_change_the_vcd", t_pop_empty)
    test("pop.run_error_removes_a_stale_pop_log_and_vcd", t_pop_stale_removed)
    test("cli.usage_errors_exit_2_and_options_in_any_order", t_usage)
    test("script.od_on_an_input_only_pad", bad("ui", "od ui_in_0\nrun 300\n", ["line 1", "uio"]))
    test("script.od_pad_twice_on_one_line", bad("twice1", "od uio_in_2 uio_in_2\nrun 300\n", ["line 1", "twice"]))
    test("script.od_pad_twice_on_two_lines",
         bad("twice2", "period 20\nod uio_in_2\nod uio_in_3 uio_in_2\nrun 300\n", ["line 3", "twice", "line 2"]))
    test("script.od_without_a_pad", bad("empty", "od\nrun 300\n", ["line 1", "od"]))
    test("script.od_unknown_name", bad("unknown", "od uio_in_8\nrun 300\n", ["line 1", "uio_in_8"]))
    if A.rs1sim:
        p2e = script("wand_edge_20", "pull0", ext=[(271 * 20, "uio_in_2", 0), (275 * 20, "uio_in_2", 1),
                                                    (285 * 20, "uio_in_2", 0), (290 * 20, "uio_in_2", 1)])
        st = [(274 * 20, "uio_in_2", 0), (300 * 20, "uio_in_2", 1)]
        for path, n, P, moves, allow in [
                (script("x_pull0_20", "pull0"), 300, 20, 2, False),   # the gate case: SCL pulled, script holds 1
                (script("x_pull0_25", "pull0", P=25), 300, 25, 2, False),
                (script("x_pull1_20", "pull1"), 300, 20, 0, False),
                (p2e, 300, 20, 4, False),
                (script("x_wait0_20", "wait0"), 300, 20, 2, False),
                (script("x_stretch_20", "wait0", ext=st, run=320), 320, 20, 2, False),
                # push-pull 1 on an od pad while the external level is 1: the same V as rs1sim (and one note)
                (script("x_pp1_20", "pp1", cfg=od_cfg(vpin_od=0x0001)), 300, 20, 0, True)] + \
                [rand_script(f"x_loop_{P}", P, 20261115 + P) + (P, 100, False) for P in (20, 25)]:
            test(f"xcheck.rs1sim_sees_the_same_v ({path.stem})", t_xcheck(path, n, P, moves, allow))
    fails = 0
    for name, r in RESULTS:
        print(f"PASS {name}" if r is None else f"FAIL {name}: {r}")
        fails += r is not None
    print(f"SUMMARY: {len(RESULTS)} tests, {len(RESULTS) - fails} passed, {fails} failed")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()

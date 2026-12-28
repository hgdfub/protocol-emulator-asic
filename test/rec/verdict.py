#!/usr/bin/env python3
"""Verdict of one W6-C5 bench run (docs/plans/w6-c5/README.md §7-§10, §11.7): capture -> tape -> checks -> records.

  verdict.py --run RUNDIR [--spec S.json] [--tag NAME] [--pins FILE] [--W N] [--k N] [--ditto EXE]
             [--records DIR --chip CHIP_V --wrap WRAP_V --bench test/rec --commit SHA [--tools JSON]]
RUNDIR holds pins.txt(.gz), probe.txt(.gz), frames.json, result.json of rec_driver.py and spec.json (or --spec); a
round-2 record directory is such a folder. --pins, --W, --k override the capture or the deframer's setting
(corrupted-capture red cases); with --records the tapes, provenance records and reports are written there. Prints
RECVERDICT PASS|FAIL <tag>: ... (exactly one line, for every input; never a traceback), RECXMODEL lines, RECRD118
lines; exit 0 on PASS, 1 on FAIL, 2 on a usage error. The host frames, marks, saved READ values, R and the design ID
are taken from the pin log (result.json and frames.json are compared with it). The probe log is bench-internal: it is
compared with the tape, never a tape source."""
import argparse
import gzip
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import capture  # noqa: E402
import content  # noqa: E402
import deframe  # noqa: E402
import hostframes as hf  # noqa: E402
import provenance  # noqa: E402
import tapedec  # noqa: E402
import xcheck  # noqa: E402

enc = xcheck.enc
OSEL_NAMES = [f"o{j}" for j in range(7)]
PC_NAMES = ["p0", "p1", "p2"]


class Run:
    def __init__(self):
        self.fails, self.info, self.lines = [], [], []

    def fail(self, key, msg):
        self.fails.append(f"{key}: {msg}")

    def note(self, msg):
        self.info.append(msg)


def vpins(pins, n):
    ui, uio = pins.ui[n], pins.uio[n]
    if ui < 0 or uio < 0:
        return -1
    return (ui & 0x1F) | ((uio & 0xFF) << 5)


def gz_copy(src, dst):
    """dst = src gzip-compressed with mtime 0 (src already .gz: copied as it is)."""
    if src.endswith(".gz"):
        shutil.copyfile(src, dst)
        return
    with open(src, "rb") as f, open(dst, "wb") as g:
        with gzip.GzipFile(filename=os.path.basename(src), mode="wb", fileobj=g, mtime=0) as z:
            shutil.copyfileobj(f, z)


def write_words(path, words):
    with open(path, "w") as f:
        f.write("".join(f"{x:04X}\n" for x in words))


def frame_by_mark(frames, marks, mark):
    i = marks.get(mark)
    return frames[i] if i is not None and i < len(frames) else None


class Stop(Exception):
    """the verdict cannot go on; the failure is already in the Run"""


SPEC_KEYS = ("name", "mode", "W", "k_trace", "cfg0", "cfg1", "frame_pads", "trace_pads", "period_ns", "steps")
PROBE_CHANNELS = ("rs", "m", "v") + tuple(OSEL_NAMES) + tuple(PC_NAMES)


def find(d, name):
    """d/name or d/name.gz, whichever exists (None if neither)."""
    for p in (os.path.join(d, name), os.path.join(d, name + ".gz")):
        if os.path.isfile(p):
            return p
    return None


def norm(x):
    return json.loads(json.dumps(x))


def load(run, a):
    """spec, result, frames.json, pins and probe of the run folder; FAIL input / driver / capture (README §11.7)."""
    tag = a.tag or os.path.basename(os.path.normpath(a.run))
    spec_path = a.spec or os.path.join(a.run, "spec.json")
    try:
        with open(spec_path) as f:
            spec = json.load(f)
        if not isinstance(spec, dict):
            raise ValueError("not a JSON object")
        miss = [k for k in SPEC_KEYS if k not in spec]
        if miss:
            raise ValueError(f"lacks {miss}")
        if not isinstance(spec["name"], str) or spec["mode"] not in ("STREAM", "BOOT"):
            raise ValueError("name is not a string or mode is not STREAM or BOOT")
        _, err = content.host_rule(spec)              # W7-A3: the host frame rule (docs/plans/w7-a3/README.md §2)
        if err:
            raise ValueError(err)
    except (OSError, ValueError) as e:
        run.fail("input", f"spec {os.path.basename(spec_path)}: {type(e).__name__}: {e}")
        raise Stop(tag)
    if a.tag and a.tag != spec["name"]:              # W7-A3 round 4 item 2 (S18): the tag is the spec's name
        run.fail("input", f"--tag {a.tag!r} is not the spec's name {spec['name']!r}")
        raise Stop(a.tag)
    tag = spec["name"]
    # the test name bound to its registered spec (round 3, V34; README §12.2): recorded, the verdict goes on
    err = provenance.registry_error(spec)
    if err:
        run.fail("registry", err)
    res_path = os.path.join(a.run, "result.json")
    if not os.path.exists(res_path):
        err = os.path.join(a.run, "driver-error.txt")
        why = open(err).read().strip() if os.path.exists(err) else "no result.json (the run hit a bound or crashed)"
        run.fail("driver", why)
        raise Stop(tag)
    try:
        with open(res_path) as f:
            result = json.load(f)
        if not isinstance(result, dict) or not isinstance(result.get("marks", {}), dict) \
                or not isinstance(result.get("saved", {}), dict):
            raise ValueError("not an object with marks and saved objects")
    except (OSError, ValueError) as e:
        run.fail("input", f"result.json: {type(e).__name__}: {e}")
        raise Stop(tag)
    try:
        with open(os.path.join(a.run, "frames.json")) as f:
            fj = json.load(f)
    except (OSError, ValueError) as e:
        run.fail("input", f"frames.json: {type(e).__name__}: {e}")
        raise Stop(tag)
    pins_path = a.pins or find(a.run, "pins.txt")
    if not pins_path or not os.path.isfile(pins_path):
        run.fail("input", f"no pin log ({a.pins or 'pins.txt or pins.txt.gz'})")
        raise Stop(tag)
    try:
        pins = capture.read_pins(pins_path)
    except (OSError, ValueError, EOFError, UnicodeDecodeError) as e:
        run.fail("capture", f"{type(e).__name__}: {e}")
        raise Stop(tag)
    probe_path = find(a.run, "probe.txt")
    if not probe_path:
        run.fail("input", "no probe.txt or probe.txt.gz")
        raise Stop(tag)
    try:
        ch, ks, p_end = capture.read_probe(probe_path)
        miss = [k for k in PROBE_CHANNELS if k not in ch]
        if miss:
            raise ValueError(f"no channel {miss}")
    except (OSError, ValueError, EOFError, UnicodeDecodeError, IndexError, KeyError) as e:
        run.fail("input", f"probe {os.path.basename(probe_path)}: {type(e).__name__}: {e}")
        raise Stop(tag)
    if p_end != pins.n:                              # W7-A3 round 4 item 3 (U02): the probe spans the pin log
        run.fail("R", f"the probe ends at sim cycle {p_end}, the pin log at {pins.n} (end lines): the rs_sync rule must "
                      "cover every logged cycle")
    return tag, spec, result, fj, pins_path, pins, ch, ks


def host_side(run, spec, result, fj, pins):
    """the pin log's host frames, the spec's marks and saved READ values from them, R and r of the pin log, and the
    design ID of the pin log's READ 0x38/0x39; frames.json and result.json compared with them (FAIL frames, spec)."""
    frames, err = content.pin_frames(pins, content.host_rule(spec)[0])
    if err:
        run.fail("frames", err)
        raise Stop()
    err = content.frames_json_error(fj, frames)
    if err:
        run.fail("frames", err)
    marks, saved, err = content.match_spec(spec, frames)
    if err:
        run.fail("spec", err)
        raise Stop()
    rm = result.get("marks", {})
    for k in sorted(marks):
        if rm.get(k) != marks[k]:
            run.fail("spec", f"result.json mark {k!r} is frame {rm.get(k)}, the pin log's is frame {marks[k]}")
            break
    rs, ps = norm(result.get("saved", {})), norm(saved)
    for k in sorted(set(rs) | set(ps)):
        if rs.get(k) != ps.get(k):
            run.fail("spec", f"result.json saved {k!r} is {str(rs.get(k))[:60]}, the pin log's READ gives "
                             f"{str(ps.get(k))[:60]}")
            break
    Rp, r, err = content.reset_R(pins)
    ids, _ = content.read_answer(frames, 0x38, 2)
    did = (ids[0] << 16) | ids[1] if ids else None
    return frames, marks, saved, Rp, r, err, did


def tape_checks(run, t, origin, probe, frames, pins, lo):
    """content checks of one decoded tape whose origin is sim cycle 'origin' (R or b); False when its cycles cannot
    be compared with the capture (truncated, or e beyond the capture's last cycle)."""
    if t.e is None:
        run.fail("tape", f"truncated ({t.partial} words of an incomplete record)")
        return False
    if t.overflow is not None or t.reason != 0:
        run.fail("tape", f"OVERFLOW in cycle {t.overflow} / TAPE_END reason {t.reason}")
    if origin + t.e > pins.n:
        run.fail("e", f"TAPE_END cycle e = {t.e} is sim {origin + t.e}, beyond the capture's {pins.n} cycles")
        return False
    m = probe["m"]
    for c in range(lo, t.e):
        n = origin + c
        mt = tapedec.m_at(t, c)
        if m[n] != mt:
            run.fail("M", f"tape M({c}) = 0x{mt:04X}, chip_m in sim cycle {n} = 0x{m[n]:04X}")
            break
    exp = [(c - origin, op) for f in frames for c, op in f["ops"] if origin <= c < origin + t.e]
    exp.sort(key=lambda x: x[0])
    got = [(c, tuple(op)) for c, op in t.ops]
    exp = [(c, tuple(op)) for c, op in exp]
    if got != exp:
        k = next((i for i in range(min(len(got), len(exp))) if got[i] != exp[i]), min(len(got), len(exp)))
        g = got[k] if k < len(got) else None
        x = exp[k] if k < len(exp) else None
        fmt = lambda o: None if o is None else f"cycle {o[0]} ({o[1][0]}, 0x{o[1][1]:03X}, 0x{o[1][2]:04X})"  # noqa
        offs = sorted({gc - xc for (gc, gv), (xc, xv) in zip(got, exp) if gv == xv}) \
            if [v for _, v in got] == [v for _, v in exp] else None
        run.fail("OP", f"{len(got)} HOST_OPs on the tape, {len(exp)} issued by the pin log's host frames; first "
                       f"difference #{k}: tape {fmt(g)}, host frames {fmt(x)} (tape cycles); "
                       + (f"same OPs in the same order, cycle offsets tape - frames {offs}" if offs is not None
                          else "the OP values differ"))
    se = origin + t.e
    if not any(content.accepted(f, 0x08) and f["first"] <= se <= f["end"] for f in frames):
        run.fail("e", f"TAPE_END cycle e = sim {se} is not inside an accepted RECCLOSE frame")
    # MISR from the chip's own Q (tape §6.2-§6.3; m from 0 in the origin cycle)
    mm, cps = 0, {cp[0]: cp[4] for cp in t.cps}
    for c in range(t.e):
        n = origin + c
        q = xcheck.q_of(pins.uo[n], pins.uioo[n], pins.uioe[n], [probe[o][n] for o in OSEL_NAMES],
                        [probe[p][n] for p in PC_NAMES])
        mm = enc.misr_step(mm, q)
        if c in cps and cps[c] != mm:
            run.fail("MISR", f"checkpoint of cycle {c}: tape 0x{cps[c]:08X}, chip Q gives 0x{mm:08X}")
            break
    else:
        if t.forced != mm:
            run.fail("MISR", f"forced checkpoint: tape 0x{t.forced:08X}, chip Q gives m(e) 0x{mm:08X}")
    return True


def analyse(a):
    """(Run, tag, spec, ctx); ctx None when the verdict stopped before the tapes."""
    run = Run()
    try:
        tag, spec, result, fj, pins_path, pins, ch, ks = load(run, a)
    except Stop as e:
        return run, e.args[0], None, None
    try:
        frames, marks, saved, Rp, r_rel, r_err, did = host_side(run, spec, result, fj, pins)
    except Stop:
        return run, tag, spec, None
    return analyse_run(run, a, tag, spec, result, pins_path, pins, ch, ks, frames, marks, saved, Rp, r_rel, r_err,
                       did)


def analyse_run(run, a, tag, spec, result, pins_path, pins, ch, ks, frames, marks, saved, Rp, r_rel, r_err, did):
    W = a.W if a.W is not None else spec["W"]
    K = a.k if a.k is not None else spec["k_trace"]
    n = pins.n
    probe = {k: capture.expand(v, n) for k, v in ch.items()}
    # R: CNT(R) = 0 (tape §4.2 L486-489), from the K lines; every K line after R must agree
    ks_ok = [(c, x) for c, x in ks if x >= 0]
    if not ks_ok:
        run.fail("R", "no resolvable chip_cycle in the probe")
        return run, tag, spec, None
    R = ks_ok[-1][0] - ks_ok[-1][1]
    bad = [(c, x) for c, x in ks_ok if c > R and x != c - R]
    if bad:
        run.fail("R", f"chip_cycle {bad[0][1]} in sim cycle {bad[0][0]}, R = {R}")
    rs1 = next((c for c, v in ch.get("rs", []) if v == 1), None)
    if r_err:
        run.fail("R", f"pin log: {r_err}")
    elif Rp != R:
        run.fail("R", f"the probe's R = sim cycle {R}, the pin log's rst_n release in sim cycle {r_rel} gives "
                      f"R = r + 2 = {Rp} (v1 L144, tape §4.2 L486)")
    # the reset anchor (round 3, V11; tape L207 and TA11 L1803: R is the first cycle with rst_sync deasserted):
    # the probe's rs_sync is not 1 before R and 1 in every cycle from R to the end of the run
    rsx = probe["rs"]
    first1 = next((c for c in range(n) if rsx[c] == 1), None)
    if first1 != R:
        where = "rs_sync never reads 1" if first1 is None else f"the probe's first rs_sync = 1 is in sim cycle {first1}"
        run.fail("R", f"{where}, R = sim cycle {R} (CNT(R) = 0); "
                      "R is the first cycle with rst_sync deasserted (tape L207, TA11 L1803)")
    else:
        off = next((c for c in range(R, n) if rsx[c] != 1), None)
        if off is not None:
            run.fail("R", f"the probe's rs_sync leaves 1 in sim cycle {off}, after R = sim cycle {R} (a chip reset "
                          "inside the run; tape §4.1 L481: a tape runs to its TAPE_END or the next chip reset)")
    run.note(f"R = sim cycle {R} (first rs_sync = 1 in sim cycle {rs1})")
    # V and M at the boundary edge (tape §2.3): V(n) = pins of n - 2; M subset of V
    for c in range(R + 2, n):
        vp = vpins(pins, c - 2)
        if probe["v"][c] != vp:
            run.fail("V", f"chip_sync2 0x{probe['v'][c]:04X} in sim cycle {c}, pins of cycle {c - 2} give 0x{vp:04X}")
            break
        if probe["m"][c] < 0 or probe["m"][c] & ~vp:
            run.fail("M", f"chip_m 0x{probe['m'][c]:04X} not a subset of V 0x{vp:04X} in sim cycle {c}")
            break
    ctx = {"R": R, "r": r_rel, "pins": pins, "probe": probe, "frames": frames, "result": result, "saved": saved,
           "marks": marks, "did": did, "W": W, "K": K, "pins_path": pins_path, "spec": spec, "tapes": []}
    if spec["name"] == "rd118":
        rd118(run, ctx, spec)
        return run, tag, spec, ctx
    # the STREAM tape from the trace-port pads
    mapf = frame_by_mark(frames, marks, "map")
    unmap = frame_by_mark(frames, marks, "unmap")
    win = [mapf["first"] if mapf else 0, unmap["first"] if unmap else None]
    tp = {int(m): p for m, p in spec["trace_pads"].items()}
    r = deframe.deframe(pins.uo, W, K, spec["frame_pads"], tp, start=win[0], end=win[1])
    if r.errors:
        run.fail("deframe", f"{len(r.errors)} errors, first: {r.errors[0]}")
        return run, tag, spec, ctx
    try:
        st = tapedec.decode(r.words)
    except tapedec.TapeError as e:
        run.fail("decode", f"STREAM tape: {e}")
        return run, tag, spec, ctx
    if len(st) != 1:
        run.fail("decode", f"{len(st)} STREAM tapes on the pads, 1 expected")
        return run, tag, spec, ctx
    t = st[0]
    if t.kind != "STREAM":
        run.fail("decode", "the trace-port tape does not start with RESET")
        return run, tag, spec, ctx
    cyc_ok = tape_checks(run, t, R, probe, frames, pins, 0)
    if did is None or t.design_id != did:
        run.fail("ID", f"RESET design ID 0x{t.design_id:08X}, the pin log's READ 0x38/0x39 gave "
                       + ("none" if did is None else f"0x{did:08X}"))
    ncp = len(t.cps)
    run.note(f"STREAM tape: {len(r.words)} words, e = {t.e}, {ncp} scheduled checkpoints, {len(t.ops)} HOST_OPs")
    x1 = None
    if cyc_ok and not any(f.startswith("tape") for f in run.fails):
        try:
            xw = xcheck.x1_words(t, R, probe["m"], pins, [probe[o] for o in OSEL_NAMES], [probe[p] for p in PC_NAMES])
            eqv, msg = xcheck.compare(r.words, xw, t)
            x1 = (eqv, msg, xw)
            if not eqv:
                run.fail("X1", f"encode.py on the chip's M, Q and OPs: {msg}")
        except enc.EncodeError as e:
            run.fail("X1", f"encode.py refused the chip's trace: {e}")
    ctx["tapes"].append({"suffix": "-stream" if spec["mode"] == "BOOT" else "", "tape": t, "words": r.words,
                         "mode": "STREAM", "method": "trace-port", "window": win, "x1": x1, "origin": R})
    # test-specific content
    start = frame_by_mark(frames, marks, "start")
    if "expect_rx" in spec:
        got = []
        for x in saved.get("rx", []):
            got += x["words"][:min(x["cnt"] >> 4, len(x["words"]))]
        if got != spec["expect_rx"]:
            run.fail("UART", f"RX words {[hex(v) for v in got]}, expected {[hex(v) for v in spec['expect_rx']]}")
        else:
            run.note(f"UART RX words {[hex(v) for v in got]} as fset f-fw-uart-rx")
    if "min_cps_after_start" in spec and spec["mode"] == "STREAM":
        h = start["ops"][-1][0] - R if start and start["ops"] else 0
        k = sum(1 for cp in t.cps if cp[0] > h)
        run.note(f"{k} scheduled checkpoints after START (tape cycle {h})")
        if k < spec["min_cps_after_start"]:
            run.fail("long", f"{k} scheduled checkpoints after START, {spec['min_cps_after_start']} needed")
    if "min_peak_chain" in spec:
        q, fc = probe.get("q"), probe.get("fc")
        peak = max(((q[c] + fc[c]), c) for c in range(R, n) if q[c] >= 0 and fc[c] >= 0)
        peak_fc = max(fc[c] for c in range(R, n))
        run.note(f"peak chain occupancy q + FIFO = {peak[0]} words (sim cycle {peak[1]}), peak FIFO {peak_fc} of 512")
        ctx["peak"] = peak
        if peak[0] < spec["min_peak_chain"]:
            run.fail("full", f"peak chain occupancy {peak[0]} < {spec['min_peak_chain']}")
    # BOOT tape read back through host_if
    if spec["mode"] == "BOOT":
        bw = saved.get("rdboot")
        if bw is None:
            run.fail("BOOT", "no RDBOOT words in the pin log")
            return run, tag, spec, ctx
        got, err = provenance.rdboot_words(pins)
        if err or got != bw:
            run.fail("BOOT", f"the RDBOOT frame of the capture does not give the spec's RDBOOT words ({err})")
        p_boot = ((spec["cfg0"] >> 9) & 7) + 8
        try:
            bt = tapedec.decode(bw, p_boot=p_boot)
        except tapedec.TapeError as e:
            run.fail("decode", f"BOOT tape: {e}")
            return run, tag, spec, ctx
        if len(bt) != 1 or bt[0].kind != "BOOT":
            run.fail("decode", f"{len(bt)} tapes read back, 1 BOOT tape expected")
            return run, tag, spec, ctx
        b = bt[0]
        bsim = R + b.cnt0
        armf = frame_by_mark(frames, marks, "arm")
        if not armf or not armf["first"] <= bsim <= armf["end"]:
            run.fail("BOOT", f"b = sim cycle {bsim} (CNT(b) {b.cnt0}) is not inside the ARM frame")
        if b.pair0 != 0:
            run.fail("BOOT", f"ARM pair setting 0x{b.pair0:03X}, REC_CFG1 0 written")
        tape_checks(run, b, bsim, probe, frames, pins, -2)
        cfg_arm = saved.get("rec_cfg0_at_arm", [None])[0]
        run.note(f"BOOT tape: {len(bw)} words, b = sim {bsim}, e = {b.e}, {len(b.cps)} scheduled checkpoints "
                 f"(P_BOOT {p_boot}), REC_CFG0 at ARM 0x{cfg_arm:03X}" if cfg_arm is not None else "")
        ctx["tapes"].append({"suffix": "", "tape": b, "words": bw, "mode": "BOOT", "method": "rdboot",
                             "window": None, "x1": None, "origin": bsim, "p_boot": p_boot, "cfg0_arm": cfg_arm})
    return run, tag, spec, ctx


def rd118(run, ctx, spec):
    """RD-118 at the pins: per beat of the word in flight when the unmapping WCFG takes effect, the value of each
    trace pad; the cycles after it with words waiting and no FRAME (the stalled take)."""
    pins, probe, frames, marks, R = ctx["pins"], ctx["probe"], ctx["frames"], ctx["marks"], ctx["R"]
    unmap = frame_by_mark(frames, marks, "unmap")
    remap = frame_by_mark(frames, marks, "remap")
    if not unmap or not unmap["ops"] or not remap or not remap["ops"]:
        run.fail("rd118", "the unmap/remap frames did not issue their OPs")
        return
    h = unmap["ops"][0][0]
    h2 = remap["ops"][0][0]
    o2 = probe["o2"]
    eff = next((c for c in range(h, h + 10) if o2[c] == 0), None)
    eff2 = next((c for c in range(h2, h2 + 10) if o2[c] == 17), None)
    L = 1 << spec["k_trace"]
    wl = 4 * L
    # the word in flight: the last FRAME rise (uo_out[0]) at or before the select change
    uo = pins.uo
    f0 = max((c for c in range(h - 4 * wl, (eff or h) + 1) if (uo[c] & 1) and not (uo[c - 1] & 1)), default=None)
    lines = [f"RECRD118 unmapping WCFG OP in sim cycle {h} (tape cycle {h - R}); uo_out[2] select reads 0 from "
             f"sim {eff}; remap OP in sim {h2}, select 17 from sim {eff2}"]
    if f0 is None or eff is None:
        run.fail("rd118", "no word on the pads around the unmapping WCFG")
        ctx["rd118"] = lines
        return
    word = probe["tw"][f0]
    beat_at = (eff - f0) // L
    lines.append(f"RECRD118 word in flight: FRAME rise sim {f0}, trc_word 0x{word:04X}; the new select is in effect "
                 f"from beat {beat_at} (word cycle {eff - f0} of 0-{wl - 1}, 0 = the FRAME rise)")
    for j in range(4):
        c0 = f0 + j * L
        vals = [[(uo[c] >> p) & 1 for c in range(c0, c0 + L)] for p in range(5)]
        nib = (word >> (12 - 4 * j)) & 15
        want = [1 if j == 0 else 0] + [(nib >> m) & 1 for m in range(4)]
        shown = " ".join(f"uo{p}={''.join(map(str, vals[p]))}" for p in range(5))
        lines.append(f"RECRD118 beat {j} (sim {c0}-{c0 + L - 1}) word bits [{15 - 4 * j}:{12 - 4 * j}] = "
                     f"{nib:04b}: pads FRAME,T0..T3 should carry {want}; {shown}")
    after = f0 + wl
    rises = [c for c in range(after, min(n_end(pins), eff2 + 6 * wl)) if (uo[c] & 1) and not (uo[c - 1] & 1)]
    nxt = rises[0] if rises else None
    waiting = [c for c in range(after, nxt or after) if probe["nwv"][c] == 1]
    lines.append(f"RECRD118 next FRAME rise after the word: sim {nxt} ({(nxt - after) if nxt else None} cycles after "
                 f"its last beat; remap effective sim {eff2}); a word waits (NWV = 1) in {len(waiting)} of those cycles")
    idle_pads = all((uo[c] & 0x1F) == 0 for c in range(after, nxt or after))
    lines.append(f"RECRD118 pads FRAME and TRACE idle (0) during the stall: {idle_pads}")
    # reading per beats after eff: TRACE[1] on no pad (uo_out[2] shows select 0 = const 0) while the others carry
    # the word's beats -> "taken word finishes its beats"; every pad idle from the next beat -> "aborted"
    fin = True
    abort = True
    for j in range(beat_at, 4):
        c0 = f0 + j * L
        nib = (word >> (12 - 4 * j)) & 15
        for c in range(max(c0, eff), c0 + L):
            for m, p in ((0, 1), (2, 3), (3, 4)):
                if ((uo[c] >> p) & 1) != ((nib >> m) & 1):
                    fin = False
                if (uo[c] >> p) & 1:
                    abort = False
            if (uo[c] >> 2) & 1:
                fin = False
                abort = False
    reading = "finishes" if fin and not abort else ("aborted" if abort and not fin else ("both" if fin else "neither"))
    lines.append(f"RECRD118 reading: taken word finishes its beats with TRACE[1] on no pad = {fin}; word aborted "
                 f"(pads idle from the select change) = {abort} -> {reading}")
    lines.append(f"RECRD118 stalled take: {'yes' if nxt and eff2 and nxt > eff2 else 'no'} (next take after the "
                 f"remap: {nxt} > {eff2})")
    ctx["rd118"] = lines
    if eff - f0 < L or eff - f0 >= wl:
        run.fail("rd118", f"the select change (word cycle {eff - f0}, 0 = the FRAME rise) is not inside beats 1-3")


def n_end(pins):
    return pins.n


def write_records(a, run, tag, spec, ctx, verdict_line):
    os.makedirs(a.records, exist_ok=True)
    tools = json.loads(a.tools) if a.tools else {}
    out = []
    for tt in ctx["tapes"]:
        name = tag + tt["suffix"]
        d = os.path.join(a.records, name)
        os.makedirs(d, exist_ok=True)
        t = tt["tape"]
        write_words(os.path.join(d, "tape.words"), tt["words"])
        gz_copy(ctx["pins_path"], os.path.join(d, "pins.txt.gz"))
        shutil.copyfile(os.path.join(a.run, "frames.json"), os.path.join(d, "frames.json"))
        shutil.copyfile(os.path.join(a.run, "result.json"), os.path.join(d, "result.json"))
        with open(os.path.join(d, "spec.json"), "w") as f:
            json.dump(spec, f, indent=1, sort_keys=True)
        gz_copy(find(a.run, "probe.txt"), os.path.join(d, "probe.txt.gz"))
        cfg = {"cfg0": spec["cfg0"], "cfg1": spec["cfg1"], "W": ctx["W"], "k_trace": ctx["K"], "P_STREAM": 12,
               "P_BOOT": ((spec["cfg0"] >> 9) & 7) + 8, "frame_pads": spec["frame_pads"],
               "trace_pads": spec["trace_pads"], "listen_pin": provenance.listen_text(ctx["pins"]),
               "period_ns": spec["period_ns"], "deframe_window": tt["window"],
               "pins_mapping": provenance.mapping_text(spec["frame_pads"], spec["trace_pads"])}
        cycles = {"sim_cycles": ctx["pins"].n, "R_sim": ctx["R"], "origin_sim": tt["origin"], "e": t.e,
                  "cnt0": t.cnt0, "words": len(tt["words"]), "scheduled_checkpoints": len(t.cps),
                  "host_ops": len(t.ops)}
        extra = {}
        if tt["mode"] == "BOOT":
            cont = {"design_id": ctx["did"], "tape_format": 1, "rec_cfg0_at_arm": tt["cfg0_arm"],
                    "write_log": [{"mosi": f["mosi"], "miso01": f["miso"][:2]} for f in ctx["frames"]
                                  if f["first"] >= ctx["r"]],
                    "words": tt["words"]}
            with open(os.path.join(d, "boot-container.json"), "w") as f:
                json.dump(cont, f)
            extra["boot_container"] = "boot-container.json"
        files = {k: os.path.join(d, n) for k, n in (("pins", "pins.txt.gz"), ("tape", "tape.words"),
                                                     ("frames", "frames.json"), ("result", "result.json"),
                                                     ("spec", "spec.json"), ("probe", "probe.txt.gz"))}
        if tt["mode"] == "BOOT":
            files["boot_container"] = os.path.join(d, "boot-container.json")
        rec = provenance.make_record(
            test=name, mode=tt["mode"], capture_method=tt["method"], chip_v=a.chip, wrap_v=a.wrap,
            w6_commit=a.commit, bench_dir=a.bench, driver_version=ctx["result"].get("driver_version"),
            spec=spec, config=cfg, cycles=cycles, design_id=ctx["did"], files=files, tools=tools,
            verdict=verdict_line, extra=extra)
        with open(os.path.join(d, "provenance.json"), "w") as f:
            json.dump(rec, f, indent=1)
        with open(os.path.join(d, "verdict.txt"), "w") as f:
            f.write(verdict_line + "\n" + "\n".join(run.info) + "\n")
        if tt["x1"] is not None:
            write_words(os.path.join(d, "x1-encode.words"), tt["x1"][2])
        out.append(d)
    return out


def verdict_line(run, tag):
    if not run.fails:
        return f"RECVERDICT PASS {tag}: " + "; ".join(i for i in run.info if i)
    return f"RECVERDICT FAIL {tag}: " + " | ".join(run.fails)


def main(argv):
    ap = argparse.ArgumentParser(description="W6-C5 verdict of one bench run (README §11.7)")
    ap.add_argument("--run", required=True, help="run folder: pins, probe, frames.json, result.json, spec.json")
    ap.add_argument("--spec", help="spec file (default RUN/spec.json)")
    ap.add_argument("--chip")
    ap.add_argument("--wrap")
    ap.add_argument("--bench")
    ap.add_argument("--commit")
    ap.add_argument("--ditto")
    ap.add_argument("--records")
    ap.add_argument("--pins")
    ap.add_argument("--W", type=int)
    ap.add_argument("--k", type=int)
    ap.add_argument("--tag")
    ap.add_argument("--tools")
    a = ap.parse_args(argv)
    if a.records and not (a.chip and a.wrap and a.bench and a.commit and provenance.HEX40.match(a.commit)):
        ap.error("--records needs --chip, --wrap, --bench and --commit (40 hex digits)")
    try:
        run, tag, spec, ctx = analyse(a)
    except Exception as e:                       # noqa: BLE001  fail closed: an unforeseen error is a FAIL
        run, spec, ctx = Run(), None, None
        tag = a.tag or os.path.basename(os.path.normpath(a.run))
        run.fail("internal", f"{type(e).__name__}: {e}")
    for x in run.info:
        print(f"  {tag}: {x}")
    if ctx and "rd118" in ctx:
        for x in ctx["rd118"]:
            print(x)
    vl = verdict_line(run, tag)
    xm = []
    # X2: the model's tape of the same run (reported; a difference is an RTL or model reading)
    if not run.fails and a.ditto and ctx:
        for tt in ctx["tapes"]:
            name = tag + tt["suffix"]
            if tt["mode"] != "STREAM":
                xm.append(f"RECXMODEL NONE {name}: BOOT tape, the model-side Ditto has no BOOT encoder "
                          "(docs/plans/w3-wp8a-tdd/README.md 'Not covered')")
                continue
            try:
                d = os.path.join(a.records or a.run, name)
                os.makedirs(d, exist_ok=True)
                sp = os.path.join(d, "x2-model.script")
                with open(sp, "w") as f:
                    f.write(xcheck.x2_script(ctx["pins"], ctx["R"], tt["tape"], tt["tape"].e, spec["period_ns"]))
                words, log = xcheck.x2_words(sp, os.path.join(a.run, f"x2{tt['suffix']}.trace"), a.ditto, tt["tape"])
                if words is None:
                    xm.append(f"RECXMODEL ERROR {name}: {log}")
                    continue
                write_words(os.path.join(d, "x2-model.words"), words)
                eqv, msg = xcheck.compare(tt["words"], words, tt["tape"])
                xm.append(f"RECXMODEL {'EQUAL' if eqv else 'DIFF'} {name}: {msg}")
            except Exception as e:               # noqa: BLE001  reported as an X2 error, never a traceback
                xm.append(f"RECXMODEL ERROR {name}: {type(e).__name__}: {e}")
    recs = []
    if a.records and ctx and not run.fails:
        try:
            recs = write_records(a, run, tag, spec, ctx, vl)
        except Exception as e:                   # noqa: BLE001  records not written: the run is not a PASS
            run.fail("internal", f"writing the records: {type(e).__name__}: {e}")
            vl = verdict_line(run, tag)
    print(vl)
    for x in xm:
        print(x)
    for d in recs:
        print(f"  record: {d}")
    return 0 if not run.fails else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

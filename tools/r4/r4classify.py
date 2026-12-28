#!/usr/bin/env python3
"""W11-R4 classifier: what one gate-level run shows, layer by layer, and its class against the fault-free
reference run. Everything is read from files; no waveform is looked at.

  r4classify.py extract  RUNDIR --spec SPEC.json --replay EXE --registry REG     -> RUNDIR/r4/facts.json
  r4classify.py classify RUNDIR --ref REFDIR [--name NAME] [--meta K=V ...]     -> RUNDIR/r4/class.json, one line

RUNDIR holds what the frozen bench's row step leaves (docs/plans/w9/gl/gl-incont.sh): pins.txt[.gz] (the per-cycle
pin log), result.json and host-frames.json (the host driver's own record), judge.log (the row's protocol judge),
sim.log, plus the injector's r4inj.txt and r4state.txt (tools/r4/r4gen.py).

extract: the layers a user has, each evaluated on its own, as far as the files allow (PLAN.md section 5):
  (a) the tape alone   the trace-port words are deframed from the uo_out pads of the pin log (test/rec/deframe.py)
                       from the cycle of the host's trace-map frame on, decoded (test/rec/tapedec.py): red if the
                       stream is malformed (deframe or decode error, not exactly one STREAM tape), the tape has no
                       end mark, has OVERFLOW or a TAPE_END reason other than 0, or no forced checkpoint; then the
                       replay tool runs on the words with an EMPTY pad reference (0 cycles): red if it refuses the
                       tape or reports a checkpoint mismatch (kind, tape cycle, window).
  (b) tape + pad capture   test/rec/content.tape_content (the tape's recorded inputs M against the captured input
                       pads, its HOST_OPs and MARKs against the captured host frames) and the replay with the
                       per-cycle pad reference built from the capture (docs/plans/w9/gl/glcap.py): first
                       differing cycle and pad.
  (c) the judge        the 'GC run=' line of judge.log: green only for verdict as wanted.
  (d) the host         result.json (complete, error, rec_error, the end-of-run flags info.finish, pops, saved),
                       host-frames.json (every byte the host read), the cocotb result and the bench bound.
classify: ground truth against REFDIR (pads per cycle, host read bytes, tape words, end state), the layers'
verdicts, one class. Rules in PLAN.md section 5; the same text is the docstring of classify_facts().
A run is MECHANICAL (no class; rerun once unchanged, PLAN.md section 6) when the simulation neither ended its pin
log nor stopped at the bench's cycle bound, or when the injector's self-check line is missing or not ok.
Exit 0 when the tool did its work (whatever the class); 1 on a usage or input error."""
import argparse
import gzip
import hashlib
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("HOST_REPO", os.path.abspath(os.path.join(HERE, "..", "..")))
for _d in ("test/rec", "docs/plans/w9/gl"):
    _p = os.path.join(REPO, _d)
    if _p not in sys.path:
        sys.path.insert(0, _p)

CLASSES = ("MASKED", "LATENT", "CAUGHT-TAPE", "CAUGHT-PADS", "CAUGHT-JUDGE", "SILENT")
FINISH_KEYS = ("flags", "ill", "overrun", "chip_stat", "op_rej", "hif_err", "drained")


def find(d, name):
    for p in (os.path.join(d, name), os.path.join(d, name + ".gz")):
        if os.path.isfile(p):
            return p
    return None


def read_text(p):
    with (gzip.open(p, "rt") if p.endswith(".gz") else open(p, errors="replace")) as f:
        return f.read()


def load_json(p):
    try:
        with open(p) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------- injector log, state file

def read_inj(rundir):
    p = find(rundir, "r4inj.txt")
    out = {"present": p is not None, "start": None, "done": None, "trace": [], "snapshot": None}
    if not p:
        return out
    for l in read_text(p).splitlines():
        kv = dict(x.split("=", 1) for x in l.split()[2:] if "=" in x)
        if l.startswith("R4INJ start"):
            out["start"] = kv
        elif l.startswith("R4INJ done"):
            out["done"] = kv
        elif l.startswith("R4INJ snapshot"):
            out["snapshot"] = int(kv["cyc"])
        elif l.startswith("R4TR "):
            kv = dict(x.split("=", 1) for x in l.split()[1:])
            out["trace"].append([int(kv["c"]), kv["q"], kv["iq"]])
    return out


def read_state(rundir):
    """-> {'cyc': S, 'flops': bitstring, 'mem': {name: [words]}} or None"""
    p = find(rundir, "r4state.txt")
    if not p:
        return None
    lines = read_text(p).splitlines()
    if not lines or not lines[0].startswith("R4STATE cyc=") or lines[-1] != "R4STATE end":
        return None
    st = {"cyc": int(lines[0].split()[1].split("=")[1]), "flops": None, "mem": {}}
    for l in lines[1:-1]:
        t = l.split()
        if t[0] == "flops":
            st["flops"] = t[1]
        else:
            st["mem"].setdefault(t[0], []).append((t[1], t[2]))
    return st


# ---------------------------------------------------------------- extract

REPLAY_CP = re.compile(r"replay: FIRST MISMATCH: (forced|scheduled) checkpoint of cycle (\d+) \(word (\d+)\): tape MISR "
                       r"0x([0-9A-F]+), replay MISR 0x([0-9A-F]+); window \((\S+), (\d+)\]")
REPLAY_PAD = re.compile(r"replay: first differing cycle (\d+), (\S+): reference pads 0x([0-9A-F]+), replay pads 0x([0-9A-F]+)")
REPLAY_CPN = re.compile(r"replay: checkpoints in the tape: (\d+); compared and matching: (\d+)")
REPLAY_PADN = re.compile(r"replay: per-cycle pad compare with the Verilog run: (\d+) cycles, (\d+) mismatches")


def run_replay(exe, registry, tape, ref, cfg0, family, out, limit_s=1800):
    """the replay tool on TAPE with pad reference REF -> dict (rc, verdict, summary, cp, pad, ...)"""
    cmd = [exe, "replay", tape, "--registry", registry, "--ref", ref, "--cfg0", f"0x{cfg0:04X}", "--family", family]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=limit_s)
    except subprocess.TimeoutExpired:
        return {"ran": False, "why": f"no end within {limit_s} s"}
    except OSError as e:
        return {"ran": False, "why": f"{type(e).__name__}: {e}"}
    text = r.stdout + r.stderr
    with open(out, "w") as f:
        f.write(text)
    return parse_replay(text, r.returncode)


def parse_replay(text, rc):
    d = {"ran": True, "rc": rc, "verdict": None, "summary": None, "cp": None, "pad": None, "cp_total": None,
         "cp_ok": None, "pad_cycles": None, "pad_bad": None, "fails": [], "why": None}
    for l in text.splitlines():
        m = REPLAY_CP.search(l)
        if m:
            d["cp"] = {"kind": m.group(1), "cycle": int(m.group(2)), "word": int(m.group(3)), "tape_misr": m.group(4),
                       "replay_misr": m.group(5), "window_lo": m.group(6)}
        m = REPLAY_PAD.search(l)
        if m:
            d["pad"] = {"cycle": int(m.group(1)), "pad": m.group(2), "want": m.group(3), "got": m.group(4)}
        m = REPLAY_CPN.search(l)
        if m:
            d["cp_total"], d["cp_ok"] = int(m.group(1)), int(m.group(2))
        m = REPLAY_PADN.search(l)
        if m:
            d["pad_cycles"], d["pad_bad"] = int(m.group(1)), int(m.group(2))
        if l.startswith("R1REPLAY RESULT"):
            t = l.split()
            d["verdict"], d["summary"] = (t[2] if len(t) > 2 else None), l[:600]
            for x in t[3:]:
                if x.startswith("fail="):
                    d["fails"] = x[5:].split(",")
                if x.startswith("why="):
                    d["why"] = l[l.index("why="):][:300]
    return d


def extract(rundir, spec_path, replay, registry):
    import capture
    import content
    import deframe
    import tapedec
    import verdict as rv
    import glcap
    out = os.path.join(rundir, "r4")
    os.makedirs(out, exist_ok=True)
    spec = load_json(spec_path) or {}
    F = {"name": os.path.basename(os.path.normpath(rundir)), "inj": read_inj(rundir)}
    # ---- the simulation
    sim = {"ended": False, "end": None, "bound": False, "xcheck": None, "cocotb": None, "error": None}
    sl = find(rundir, "sim.log")
    st = read_text(sl) if sl else ""
    m = re.search(r"^GLXCHECK xchanges=(\d+)", st, re.M)
    sim["xcheck"] = int(m.group(1)) if m else None
    sim["bound"] = "RECTB BOUND" in st
    m = re.search(r"TESTS=(\d+) PASS=(\d+) FAIL=(\d+)", st)
    sim["cocotb"] = {"tests": int(m.group(1)), "pass": int(m.group(2)), "fail": int(m.group(3))} if m else None
    pp = find(rundir, "pins.txt")
    pins = None
    sim["bound_cut"] = None
    if pp:
        try:
            pins = capture.read_pins(pp)
            sim["ended"], sim["end"] = True, pins.n
        except Exception as e:  # noqa: BLE001  a cut pin log is a fact about the run
            sim["error"] = f"pin log: {type(e).__name__}: {e}"[:300]
            # the bench's own bound ($fatal RECTB BOUND) closes the log with a comment in place of 'end N': the
            # chip never let the host finish. The pads captured up to the bound are analysed as a capture of N cycles.
            m = re.search(r"^# RECTB BOUND cycle (\d+) reached", read_text(pp), re.M)
            if m:
                cut = os.path.join(out, "pins-bound.txt")
                with open(cut, "w") as f:
                    f.write(read_text(pp) + f"end {int(m.group(1))}\n")
                try:
                    pins = capture.read_pins(cut)
                    sim["bound_cut"], sim["end"], sim["bound"] = int(m.group(1)), pins.n, True
                except Exception as e2:  # noqa: BLE001
                    sim["error"] += f"; bound copy: {type(e2).__name__}: {e2}"[:200]
                os.remove(cut)
    else:
        sim["error"] = "no pin log"
    # a run is mechanically failed (not a result) when the simulation neither ended its log nor hit the bench bound
    sim["mech"] = None if (sim["ended"] or sim["bound_cut"] is not None) else (sim["error"] or "the simulation did not end")
    F["sim"] = sim
    # ---- the host's own record (d)
    res = load_json(os.path.join(rundir, "result.json"))
    hf = load_json(os.path.join(rundir, "host-frames.json"))
    host = {"result": res is not None, "frames": hf is not None}
    if res is not None:
        info = res.get("info") if isinstance(res.get("info"), dict) else {}
        fin = info.get("finish") if isinstance(info.get("finish"), dict) else None
        host.update(complete=res.get("complete"), error=res.get("error"), rec_error=res.get("rec_error"),
                    finish=fin, pops=res.get("pops"), pushes=res.get("pushes"), saved=res.get("saved"),
                    marks=res.get("marks"), n_frames=res.get("frames"), end_cycle=res.get("end_cycle"),
                    notes=res.get("notes"))
    if hf is not None:
        host["miso"] = [x.get("miso") for x in hf]
        host["mosi"] = [x.get("mosi") for x in hf]
        host["c0"] = [x.get("c0") for x in hf]
        host["cut"] = [i for i, x in enumerate(hf) if x.get("cut") is not None]
    F["host"] = host
    # ---- the judge (c)
    jl = find(rundir, "judge.log")
    jt = read_text(jl) if jl else ""
    g = [l for l in jt.splitlines() if l.startswith("GC run=")]
    judge = {"line": g[-1][:500] if g else None, "verdict": None, "as_wanted": None, "tail": jt[-300:] if not g else None}
    if g:
        kv = dict(x.split("=", 1) for x in g[-1].split()[1:] if "=" in x)
        judge["verdict"], judge["as_wanted"], judge["fail"] = kv.get("verdict"), kv.get("as_wanted"), kv.get("fail")
    F["judge"] = judge
    # ---- the tape (a) and the tape with the pad capture (b)
    T = {"have": False, "why": None, "R": None, "frames_error": None, "window": None, "deframe_errors": None,
         "deframe_first": None, "words": None, "words_sha256": None, "decode_error": None, "n_tapes": None,
         "kind": None, "complete": None, "e": None, "overflow": None, "reason": None, "forced": None,
         "scheduled": None, "cp_cycles": None, "design_id": None, "content_error": None, "refpads_error": None,
         "replay_tape": None, "replay_pads": None}
    F["tape"] = T
    if pins is None:
        T["why"] = "no complete pin log"
        return F
    try:
        R, _r, err = content.reset_R(pins)
        T["R"] = R
        if err:
            T["why"] = f"R: {err}"
        rule = content.host_rule(spec)[0] if spec else "a24"
        frames, ferr = content.pin_frames(pins, rule)
        T["frames_error"] = ferr
        win0 = 0
        if frames is not None:
            marks, _saved, merr = content.match_spec(spec, frames)
            mf = rv.frame_by_mark(frames, marks or {}, "map") if not merr else None
            if mf is None and res is not None and isinstance(res.get("marks"), dict):
                mf = rv.frame_by_mark(frames, res["marks"], "map")
            if mf is not None:
                win0 = mf["first"]
            T["spec_error"] = merr
        T["window"] = win0
        tp = {int(k): v for k, v in spec["trace_pads"].items()}
        d = deframe.deframe(pins.uo, spec["W"], spec["k_trace"], spec["frame_pads"], tp, start=win0)
        T["deframe_errors"] = len(d.errors)
        T["deframe_first"] = d.errors[0][:200] if d.errors else None
        T["words"] = len(d.words)
        T["words_sha256"] = hashlib.sha256("".join(f"{x:04X}\n" for x in d.words).encode()).hexdigest()
        T["word_cycles_last"] = d.cycles[-1] if d.cycles else None
        tape_path = os.path.join(out, "tape.words")
        rv.write_words(tape_path, d.words)
        T["have"] = len(d.words) > 0
        t = None
        try:
            st_ = tapedec.decode(d.words)
            T["n_tapes"] = len(st_)
            if len(st_) == 1:
                t = st_[0]
                T["kind"] = t.kind
        except tapedec.TapeError as e:
            T["decode_error"] = str(e)[:300]
            idx = getattr(e, "index", None)
            T["decode_cycle"] = d.cycles[idx] if isinstance(idx, int) and 0 <= idx < len(d.cycles) else None
        if t is not None:
            T.update(complete=t.e is not None, e=t.e, overflow=t.overflow, reason=t.reason,
                     forced=t.forced is not None, scheduled=len(t.cps), cp_cycles=[c[0] for c in t.cps],
                     design_id=f"0x{t.design_id:08X}" if t.design_id is not None else None, truncated=t.truncated)
            if t.e is not None and t.kind == "STREAM" and frames is not None and R is not None:
                try:
                    T["content_error"] = content.tape_content(t, R, pins, frames, 2)
                except Exception as e:  # noqa: BLE001
                    T["content_error"] = f"internal: {type(e).__name__}: {e}"[:300]
            elif t.e is not None:
                T["content_error"] = "not evaluated: no host frames or no R from the pin log"
        if T["have"] and replay:
            cfg0, fam = int(spec["cfg0"]), spec.get("family", "default")
            empty = os.path.join(out, "refpads-empty.txt")
            with open(empty, "w") as f:
                f.write(f"refpads 1 R={R}\n0 000000\nend 0\n")
            T["replay_tape"] = run_replay(replay, registry, tape_path, empty, cfg0, fam, os.path.join(out, "replay-tape.out"))
            if frames is not None:
                try:
                    Rq, qs = glcap.refpads_from(pins, frames)
                    ref = os.path.join(out, "refpads.txt")
                    glcap.write(ref, Rq, qs)
                    T["replay_pads"] = run_replay(replay, registry, tape_path, ref, cfg0, fam,
                                                  os.path.join(out, "replay-pads.out"))
                    os.remove(ref)
                except glcap.CapError as e:
                    T["refpads_error"] = str(e)[:300]
            else:
                T["refpads_error"] = "no host frames from the pin log"
    except Exception as e:  # noqa: BLE001  fail closed: the layer is then 'not evaluable', which counts as red
        T["why"] = f"internal: {type(e).__name__}: {e}"[:300]
    return F


# ---------------------------------------------------------------- layers and class

def layer_a(F):
    """(red, [reasons], detect) for the tape alone; detect = (what, tape cycle or None)"""
    T = F["tape"]
    why, det = [], None
    if not T.get("have"):
        return True, ["no-tape: " + str(T.get("why") or T.get("frames_error") or "no words on the trace port")], None
    if T.get("why"):
        why.append("not-evaluable: " + T["why"])
    if T.get("deframe_errors"):
        why.append(f"malformed: {T['deframe_errors']} deframe errors, first: {T['deframe_first']}")
        m = re.match(r"cycle (\d+):", T["deframe_first"] or "")
        if m and T.get("R") is not None:
            det = ("deframe", int(m.group(1)) - T["R"])
    if T.get("decode_error"):
        why.append("malformed: decode: " + T["decode_error"])
        if det is None and T.get("decode_cycle") is not None and T.get("R") is not None:
            det = ("decode", T["decode_cycle"] - T["R"])
    elif T.get("n_tapes") != 1 or T.get("kind") != "STREAM":
        why.append(f"malformed: {T.get('n_tapes')} tapes of kind {T.get('kind')}, one STREAM tape wanted")
    else:
        if not T.get("complete"):
            why.append("no-end-mark: the tape is truncated")
        elif T.get("overflow") is not None or T.get("reason") != 0:
            why.append(f"overflow: OVERFLOW in cycle {T.get('overflow')} / TAPE_END reason {T.get('reason')}")
            if det is None and T.get("overflow") is not None:
                det = ("overflow", T["overflow"])
        elif not T.get("forced"):
            why.append("no forced checkpoint before TAPE_END")
    rp = T.get("replay_tape")
    if rp is None or not rp.get("ran"):
        why.append("not-evaluable: the replay did not run" + (f" ({rp.get('why')})" if rp else ""))
    else:
        if rp["cp"]:
            c = rp["cp"]
            why.append(f"checkpoint: {c['kind']} checkpoint of tape cycle {c['cycle']} mismatches (window ({c['window_lo']}, "
                       f"{c['cycle']}])")
            if det is None or det[1] is None or c["cycle"] < det[1]:
                det = ("checkpoint:" + c["kind"], c["cycle"])
        if rp["verdict"] == "REFUSED" or rp["verdict"] is None:
            why.append(f"replay-refused: {rp.get('why') or rp.get('summary') or 'no result line'}")
        bad = [x for x in rp["fails"] if x not in ("PADS-REF-SHORT",)]
        if bad and not rp["cp"]:
            why.append("replay-fail: " + ",".join(bad))
        if rp["cp_total"] is not None and rp["cp_ok"] != rp["cp_total"] and not rp["cp"]:
            why.append(f"replay: {rp['cp_ok']} of {rp['cp_total']} checkpoints compared and matching")
    return bool(why), why, det


def layer_b(F):
    """(red or None when there is no tape to hold against the pads, [reasons], detect tape cycle or None)"""
    T = F["tape"]
    if not T.get("have") or T.get("decode_error") or T.get("n_tapes") != 1:
        return None, ["not evaluated: no decodable tape"], None
    why, det = [], None
    ce = T.get("content_error")
    if ce:
        why.append("content: " + ce[:260])
        m = re.match(r"M\((\d+)\)", ce)
        if m:
            det = ("content:M", int(m.group(1)))
    if T.get("refpads_error"):
        why.append("pad-reference: " + T["refpads_error"])
    rp = T.get("replay_pads")
    if rp is not None and rp.get("ran"):
        if rp["pad"]:
            why.append(f"pads: first differing tape cycle {rp['pad']['cycle']}, {rp['pad']['pad']} ({rp['pad_bad']} cycles differ"
                       + (" before the replay stopped at the checkpoint mismatch)" if rp["cp"] else ")"))
            if det is None or rp["pad"]["cycle"] < det[1]:
                det = ("pad:" + rp["pad"]["pad"], rp["pad"]["cycle"])
        if "PADS-REF-SHORT" in rp["fails"]:
            why.append("pads: the capture ends before the tape does")
    elif not T.get("refpads_error"):
        why.append("not-evaluable: the replay with the pad reference did not run")
    return bool(why), why, det


def layer_c(F):
    j = F["judge"]
    if j.get("line") is None:
        return True, ["no judge line: " + str(j.get("tail"))[-160:]]
    if j.get("as_wanted") not in ("yes", "True"):
        return True, [f"judge verdict={j.get('verdict')} fail={j.get('fail')}"]
    return False, []


def layer_d(F, REF):
    """the host's own view -> (flag_red, [reasons], read_red, [reasons])"""
    h, hr, s = F["host"], REF["host"], F["sim"]
    fl, rd = [], []
    if s.get("bound"):
        fl.append("the run hit the bench's cycle bound")
    if not h.get("result"):
        fl.append("no result.json: the host driver did not end")
    else:
        if h.get("complete") is not True:
            fl.append("driver: complete is not true")
        if h.get("error"):
            fl.append("driver error: " + str(h["error"])[:160])
        if h.get("rec_error"):
            fl.append("driver record error: " + str(h["rec_error"])[:160])
        a, b = h.get("finish") or {}, hr.get("finish") or {}
        diff = [f"{k}={a.get(k)} (fault-free {b.get(k)})" for k in FINISH_KEYS if a.get(k) != b.get(k)]
        if diff:
            fl.append("end-of-run flags: " + ", ".join(diff))
    c = s.get("cocotb")
    if c is None or c.get("fail") or not c.get("pass"):
        fl.append("the bench test did not pass")
    if not h.get("frames"):
        rd.append("no host-frames.json")
    else:
        a, b = h.get("miso") or [], hr.get("miso") or []
        if len(a) != len(b):
            rd.append(f"{len(a)} host frames (fault-free {len(b)})")
        k = next((i for i in range(min(len(a), len(b))) if a[i] != b[i]), None)
        if k is not None:
            rd.append(f"frame {k}: read {a[k]} (fault-free {b[k]})")
        for key in ("pops", "saved"):
            if h.get(key) != hr.get(key):
                rd.append(f"{key} {json.dumps(h.get(key))[:80]} (fault-free {json.dumps(hr.get(key))[:80]})")
    return bool(fl), fl, bool(rd), rd


def read_pins_any(p):
    """the pin log, or its bound-cut form (see extract)"""
    import capture
    try:
        return capture.read_pins(p)
    except ValueError:
        t = read_text(p)
        m = re.search(r"^# RECTB BOUND cycle (\d+) reached", t, re.M)
        if not m:
            raise
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
            f.write(t + f"end {int(m.group(1))}\n")
        try:
            return capture.read_pins(f.name)
        finally:
            os.remove(f.name)


def truth(rundir, refdir, F, REF):
    """ground truth against the reference run -> dict"""
    t = {"pads": None, "pads_first": None, "pads_out_first": None, "end": [F["sim"].get("end"), REF["sim"].get("end")],
         "host_read": None, "host_first": None, "host_sent": None, "tape": None, "state": None, "state_flops": None,
         "state_mem": None, "state_why": None}
    a, b = find(rundir, "pins.txt"), find(refdir, "pins.txt")
    try:
        pa, pb = read_pins_any(a), read_pins_any(b)
        n = min(pa.n, pb.n)
        cols = ("ui", "uio", "uo", "uioo", "uioe", "rstn")
        outs = ("uo", "uioo", "uioe")
        fa = next((c for c in range(n) if any(getattr(pa, k)[c] != getattr(pb, k)[c] for k in cols)), None)
        fo = next((c for c in range(n) if any(getattr(pa, k)[c] != getattr(pb, k)[c] for k in outs)), None)
        t["pads"] = fa is not None or pa.n != pb.n
        t["pads_first"], t["pads_out_first"] = fa, fo
        if fa is None and pa.n != pb.n:
            t["pads_first"] = n
    except Exception as e:  # noqa: BLE001  a run without a complete pin log differs from one with it
        t["pads"], t["pads_why"] = True, f"{type(e).__name__}: {e}"[:200]
    h, hr = F["host"], REF["host"]
    ma, mb = h.get("miso"), hr.get("miso")
    t["host_read"] = ma != mb
    if ma is not None and mb is not None and ma != mb:
        t["host_first"] = next((i for i in range(min(len(ma), len(mb))) if ma[i] != mb[i]), min(len(ma), len(mb)))
    t["host_sent"] = (h.get("mosi"), h.get("c0")) != (hr.get("mosi"), hr.get("c0"))
    wa, wb = find(os.path.join(rundir, "r4"), "tape.words"), find(os.path.join(refdir, "r4"), "tape.words")
    t["tape"] = (read_text(wa) if wa else None) != (read_text(wb) if wb else None)
    sa, sb = read_state(rundir), read_state(refdir)
    t["x_flops"] = None if sa is None or sa["flops"] is None else sum(1 for x in sa["flops"] if x not in "01")
    t["x_flops_ref"] = None if sb is None or sb["flops"] is None else sum(1 for x in sb["flops"] if x not in "01")
    if sb is None:
        t["state"], t["state_why"] = None, "the reference has no end-state file"
    elif sa is None:
        t["state"], t["state_why"] = True, "no end-state file: the run did not reach the reference's snapshot cycle"
    elif sa["cyc"] != sb["cyc"] or len(sa["flops"] or "") != len(sb["flops"] or ""):
        t["state"], t["state_why"] = True, "end-state files of different cycles or sizes"
    else:
        t["state_flops"] = sum(1 for x, y in zip(sa["flops"], sb["flops"]) if x != y)
        # the injector prints the vector with flip-flop NF-1 first: character j is flip-flop index NF-1-j
        nf = len(sb["flops"])
        t["state_flop_list"] = [nf - 1 - j for j, (x, y) in enumerate(zip(sa["flops"], sb["flops"])) if x != y][::-1][:60]
        t["state_mem_list"] = [f"{k}[{w[0]}]" for k in sb["mem"] for v, w in zip(sa["mem"].get(k, []), sb["mem"][k]) if v != w][:60]
        t["state_mem"] = sum(1 for k in sb["mem"] for x, y in zip(sa["mem"].get(k, []), sb["mem"][k]) if x != y) \
            + sum(1 for k in sb["mem"] if len(sa["mem"].get(k, [])) != len(sb["mem"][k]))
        t["state"] = bool(t["state_flops"] or t["state_mem"])
    return t


def inj_check(F, meta):
    """the injector's self-check -> (ok, why). meta: mode (off|null|flip), site, cyc as strings"""
    i = F["inj"]
    mode = meta.get("mode", "off")
    if not i.get("present") or i.get("start") is None:
        return False, "no injector log"
    want = {"off": "0", "flip": "1", "null": "2"}.get(mode)
    if i["start"].get("mode") != want:
        return False, f"injector mode {i['start'].get('mode')}, wanted {want} ({mode})"
    if mode == "off":
        return (i.get("done") is None), ("an upset was made in an 'off' run" if i.get("done") else "")
    if i["start"].get("site") != str(meta.get("site")) or i["start"].get("cyc") != str(meta.get("cyc")):
        return False, f"injector site/cycle {i['start'].get('site')}/{i['start'].get('cyc')} are not the run's {meta.get('site')}/{meta.get('cyc')}"
    d = i.get("done")
    if d is None:
        return False, "the run ended before the upset cycle (no 'done' line)"
    if d.get("ok") != "1":
        return False, f"self-check failed: {d}"
    if mode == "flip" and d.get("forced") == d.get("v"):
        return False, "forced value equals the state"
    if mode == "null" and d.get("forced") != d.get("v"):
        return False, "null control forced another value"
    return True, ""


def classify_facts(F, REF, tr, meta):
    """One class per run (PLAN.md section 5):
      observable = pads differ in any cycle, or the host's read bytes differ, or the tape words differ (truth)
      (a) red                                -> CAUGHT-TAPE   (with or without (b)-(d))
      else (b) red                           -> CAUGHT-PADS   (only with the pad capture)
      else (c) red or (d) red                -> CAUGHT-JUDGE  (only the judge or the host view;
                                                (d) = an error flag or driver error, or a host read value that differs
                                                from the fault-free run's; the sub-label says which)
      else observable                        -> SILENT
      else end state differs or is unknown   -> LATENT
      else                                   -> MASKED
    """
    a, awhy, adet = layer_a(F)
    b, bwhy, bdet = layer_b(F)
    c, cwhy = layer_c(F)
    dfl, dflwhy, drd, drdwhy = layer_d(F, REF)
    obs = bool(tr["pads"] or tr["host_read"] or tr["tape"])
    if a:
        cls = "CAUGHT-TAPE"
    elif b:
        cls = "CAUGHT-PADS"
    elif c or dfl or drd:
        cls = "CAUGHT-JUDGE"
    elif obs:
        cls = "SILENT"
    elif tr["state"] is not False:
        cls = "LATENT"
    else:
        cls = "MASKED"
    sub = ""
    if cls == "CAUGHT-JUDGE":
        sub = "+".join(x for x, y in (("judge", c), ("host-flag", dfl), ("host-read", drd)) if y)
    R = F["tape"].get("R")
    n = int(meta["cyc"]) if str(meta.get("cyc", "")).lstrip("-").isdigit() else None
    lat = {}
    if n is not None and R is not None:
        if adet and adet[1] is not None:
            lat["tape"] = R + adet[1] - n
        if bdet and bdet[1] is not None:
            lat["pads"] = R + bdet[1] - n
        if tr.get("pads_first") is not None:
            lat["truth_pads"] = tr["pads_first"] - n
    return {"class": cls, "sub": sub, "observable": obs,
            "a": {"red": a, "why": awhy, "detect": adet}, "b": {"red": b, "why": bwhy, "detect": bdet},
            "c": {"red": c, "why": cwhy}, "d": {"flag_red": dfl, "flag_why": dflwhy, "read_red": drd, "read_why": drdwhy},
            "latency": lat}


def g(x):
    return "na" if x is None else ("red" if x else "green")


def classify(rundir, refdir, name, meta):
    F = load_json(os.path.join(rundir, "r4", "facts.json"))
    REF = load_json(os.path.join(refdir, "r4", "facts.json"))
    if F is None or REF is None:
        print(f"R4RUN {name} ERROR no facts.json in {'the run' if F is None else 'the reference'}")
        return 1
    ok, why = inj_check(F, meta)
    tr = truth(rundir, refdir, F, REF)
    res = classify_facts(F, REF, tr, meta)
    res.update(name=name, meta=meta, truth=tr, inj_ok=ok, inj_why=why, inj=F["inj"].get("done"),
               xcheck=F["sim"].get("xcheck"))
    # X in the simulation (a memory word never written, read after the upset): marked, never reclassified
    res["x"] = f"pads:{res['xcheck']},flops:{tr.get('x_flops')}(ref {tr.get('x_flops_ref')})"
    if F["sim"].get("mech"):
        res["class"], res["sub"] = "MECHANICAL", "simulation: " + str(F["sim"]["mech"])[:200]
    elif not ok:
        res["class"], res["sub"] = "MECHANICAL", why
    with open(os.path.join(rundir, "r4", "class.json"), "w") as f:
        json.dump(res, f, indent=1)
    lat = res["latency"]
    ad, bd = res["a"]["detect"], res["b"]["detect"]
    print(f"R4RUN {name} row={meta.get('row', '-')} mode={meta.get('mode', '-')} site={meta.get('site', '-')} "
          f"inst={meta.get('inst', '-')} region={meta.get('region', '-')} cyc={meta.get('cyc', '-')} inj_ok={int(ok)} "
          f"truth=pads:{int(bool(tr['pads']))},host:{int(bool(tr['host_read']))},tape:{int(bool(tr['tape']))},"
          f"state:{'na' if tr['state'] is None else int(tr['state'])}"
          f"(flops:{tr['state_flops']},mem:{tr['state_mem']}) "
          f"a={g(res['a']['red'])}{'[' + ad[0] + '@' + str(ad[1]) + ']' if ad else ''} "
          f"b={g(res['b']['red'])}{'[' + bd[0] + '@' + str(bd[1]) + ']' if bd else ''} "
          f"c={g(res['c']['red'])} d={g(res['d']['flag_red'])}/{g(res['d']['read_red'])} "
          f"class={res['class']}{'(' + res['sub'] + ')' if res['sub'] else ''} "
          f"latency_tape={lat.get('tape', '-')} latency_pads={lat.get('pads', '-')} first_pad_diff={lat.get('truth_pads', '-')} "
          f"x={res['x']}")
    return 0


def main(argv):
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("extract")
    p.add_argument("rundir"); p.add_argument("--spec", required=True); p.add_argument("--replay"); p.add_argument("--registry")
    p = sp.add_parser("classify")
    p.add_argument("rundir"); p.add_argument("--ref", required=True); p.add_argument("--name")
    p.add_argument("--meta", nargs="*", default=[])
    a = ap.parse_args(argv)
    if a.cmd == "extract":
        F = extract(a.rundir, a.spec, a.replay, a.registry)
        with open(os.path.join(a.rundir, "r4", "facts.json"), "w") as f:
            json.dump(F, f, indent=1, default=str)
        T = F["tape"]
        print(f"R4FACTS {F['name']} end={F['sim'].get('end')} words={T.get('words')} deframe_errors={T.get('deframe_errors')} "
              f"decode_error={'yes' if T.get('decode_error') else 'no'} e={T.get('e')} "
              f"replay_tape={(T.get('replay_tape') or {}).get('verdict')} replay_pads={(T.get('replay_pads') or {}).get('verdict')} "
              f"judge={F['judge'].get('verdict')} host_complete={F['host'].get('complete')}")
        return 0
    meta = dict(x.split("=", 1) for x in a.meta)
    return classify(a.rundir, a.ref, a.name or os.path.basename(os.path.normpath(a.rundir)), meta)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

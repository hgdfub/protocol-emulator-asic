#!/usr/bin/env python3
"""facts.json of one record-bench run (W9-S12 cut C, role 乙; docs/plans/w9/s12/G-CHECKS.md §12).

  facts.py RUNDIR [--words-out DIR] > FACTS.json
RUNDIR: spec.json, pins.txt(.gz), probe.txt(.gz), frames.json, result.json (rec_driver.py / simout_drv.py), bg.txt
(optional). Reads test/rec (capture.py, content.py, hostframes.py, tapedec.py) without changing it. The STREAM words
are deframed from the pads with the G4 schedule (§4): a word starting at pad cycle s uses the (W, k_trace) in effect
in s - 2 or in s (tried in that order; `amb` when they differ); a word cut by a chip reset is dropped (counted in
`cut_words`). --words-out writes the words of each tape as DIR/tape-<i>.words (one hex word per line).
Exit 0; 1 with one line on stderr when the run cannot be read."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "rec"))
sys.path.insert(0, HERE)
import capture  # noqa: E402
import content  # noqa: E402
import gcheck  # noqa: E402
import hostframes as hf  # noqa: E402
import tapedec  # noqa: E402

NAMES = {0x01: "NOP", 0x02: "READ", 0x03: "RDBOOT", 0x04: "HIFCLR", 0x05: "RECCFG", 0x06: "ARM", 0x07: "MARK",
         0x08: "RECCLOSE", 0x40: "WEVT"}
HDR = {0x05: 5, 0x07: 3, 0x08: 1, 0x06: 1, 0x03: 3}          # header bytes of the host-only commands (isa A.6)
ACK = {0x02: 0xFD, 0x03: 0xFC, 0x05: 0xFA, 0x06: 0xF9, 0x07: 0xF8, 0x08: 0xF7}
MAX_ERR = 50


def find(d, name):
    for p in (os.path.join(d, name), os.path.join(d, name + ".gz")):
        if os.path.isfile(p):
            return p
    return None


def name_of(c):
    if c in NAMES:
        return NAMES[c]
    if 0x10 <= c <= 0x12:
        return "WPROG"
    if 0x20 <= c <= 0x23:
        return "WCFG"
    if 0x30 <= c <= 0x33:
        return "CTRL"
    if 0x50 <= c <= 0x53:
        return "WREG"
    if c & 0xC3 == 0x80:
        return "XFER"
    return f"0x{c:02X}"


def changes(col):
    out, prev = [], None
    for c, v in enumerate(col):
        if v != prev:
            out.append([c, v])
            prev = v
    return out


def frames_of(pins):
    out = []
    for i, f in enumerate(capture.spi_frames(pins.ui, pins.uo)):
        m, s = f["mosi"], f["miso"]
        c = m[0] if m else None
        ap = None
        if c in HDR and len(f["rises"]) >= 8 * HDR[c]:
            ap = f["rises"][8 * HDR[c] - 1] + hf.DET
        if c is None:
            acc = False
        elif c & 0xC3 == 0x80:
            acc = len(s) > 1 and s[1] != 0xFF
        else:
            acc = len(s) > 1 and s[1] == ACK.get(c, (~c) & 0xFF)
        out.append({"i": i, "cmd": c, "name": name_of(c) if c is not None else None, "mosi": m, "miso": s,
                    "first": f["first"], "last": f["last"], "ap": ap, "accepted": acc, "_rises": f["rises"]})
    return out


def segments_of(pins):
    rs, n = pins.rstn, pins.n
    rel = [c for c in range(1, n) if rs[c] == 1 and rs[c - 1] == 0]
    segs = []
    for r in rel:
        end = next((c for c in range(r, n) if rs[c] != 1), n)
        segs.append([r, r + 2, end])
    return segs


def deframe(uo, segs, ctx, frame_pads, trace_pads, n):
    """the G4 schedule deframer: (words [{s, w, W, k, amb}], errors, cut count)."""
    tp = sorted((int(m), list(p)) for m, p in trace_pads.items())
    words, errs, cut = [], [], 0

    def err(c, msg):
        if len(errs) < MAX_ERR:
            errs.append(f"cycle {c}: {msg}")

    def parse(s, W, k, end):
        L = (16 // W) << k
        if s + L > end:
            return None, "cut"
        acc, bv = 0, None
        for c in range(s, s + L):
            u = uo[c]
            if u < 0:
                return None, f"uo_out X in cycle {c} (word from {s}, W {W} k {k})"
            fv = [(u >> p) & 1 for p in frame_pads]
            if any(v != fv[0] for v in fv):
                return None, f"FRAME pads differ in cycle {c}"
            j = (c - s) >> k
            if fv[0] != (1 if j == 0 else 0):
                return None, f"FRAME {fv[0]} in beat {j} (cycle {c}) of the word from {s} at W {W} k {k}"
            tr = 0
            for m, pads in tp:
                vs = [(u >> p) & 1 for p in pads]
                if any(v != vs[0] for v in vs):
                    return None, f"the pads of TRACE[{m}] differ in cycle {c}"
                if vs[0]:
                    if m >= W:
                        return None, f"TRACE[{m}] = 1 in cycle {c} at W {W} (word from {s})"
                    tr |= 1 << m
            if (c - s) & ((1 << k) - 1) == 0:
                bv = tr
                acc = (acc << W) | tr
            elif tr != bv:
                return None, f"TRACE changed inside beat {j} in cycle {c} (word from {s}, W {W} k {k})"
        return acc & 0xFFFF, None

    for si, (r, R, end) in enumerate(segs):
        c = r
        last_end = end < n                     # a later reset cuts this segment's last word
        while c < end:
            u = uo[c]
            if u < 0:
                c += 1
                continue
            f = (u >> frame_pads[0]) & 1
            if not f:
                if any((u >> p) & 1 for _, pads in tp for p in pads):
                    err(c, "TRACE on the pads while no word is on them")
                c += 1
                continue
            s = c
            cands = []
            for t in (s - 2, s):
                f0 = gcheck.fields0(ctx.cfg_at(t)[0])
                if (f0["W"], f0["k"]) not in cands and f0["W"]:
                    cands.append((f0["W"], f0["k"]))
            got, why = None, []
            for W, k in cands:
                w, e = parse(s, W, k, end)
                if e is None:
                    got = (w, W, k)
                    break
                why.append(e)
            if got:
                words.append({"s": s, "w": got[0], "W": got[1], "k": got[2], "amb": len(cands) > 1, "seg": si})
                c = s + ((16 // got[1]) << got[2])
                continue
            if not cands:
                err(s, "FRAME = 1 while no (W, k_trace) is in effect (TRACE_W 3 in s - 2 and s)")
                c = s + 1
                continue
            if all(e == "cut" for e in why) and last_end:
                cut += 1
                break
            err(s, "; ".join(e if e != "cut" else "cut by the end of the capture" for e in why))
            c = s + 1
            while c < end and uo[c] >= 0 and (uo[c] >> frame_pads[0]) & 1:
                c += 1
    return words, errs, cut


def records_of(t, words, origin):
    out = []
    w = words
    for j, c, name in t.recs:
        sim = None if c is None else origin + c
        f = {}
        if name == "RESET":
            f = {"design_id": (w[j + 1] << 16) | w[j + 2]}
            out.append({"rec": "RESET", "cycle": 0, "sim": origin, "word": j, "fields": f})
            out.append({"rec": "LONG_PIN", "cycle": 0, "sim": origin, "word": j + 3,
                        "fields": {"m": w[j + 3] & 0x1FFF, "interval": w[j + 4]}})
            continue
        if name == "ARM":
            p = w[j] & 0x3FF
            out.append({"rec": "ARM", "cycle": 0, "sim": origin, "word": j,
                        "fields": {"pen": (p >> 9) & 1, "a": (p >> 4) & 15, "b": p & 15,
                                   "cnt_b": (w[j + 1] << 16) | w[j + 2]}})
            for q in range(3):
                a = j + 3 + 2 * q
                out.append({"rec": "LONG_PIN", "cycle": 0, "sim": origin, "word": a,
                            "fields": {"m": w[a] & 0x1FFF, "interval": w[a + 1]}})
            continue
        if name == "SHORT_PIN":
            f = {"code": (w[j] >> 11) & 15, "interval": w[j] & 0x7FF}
        elif name == "LONG_PIN":
            f = {"m": w[j] & 0x1FFF, "interval": w[j + 1]}
        elif name == "HOST_OP":
            f = {"type": (w[j] >> 10) & 7, "addr": w[j] & 0x3FF, "data": w[j + 1], "interval": w[j + 2]}
        elif name == "MARK":
            f = {"tag": w[j + 1], "interval": w[j + 2]}
        elif name == "PAIR":
            p = w[j] & 0x3FF
            f = {"pen": (p >> 9) & 1, "a": (p >> 4) & 15, "b": p & 15, "interval": w[j + 1]}
        elif name == "CHECKPOINT":
            f = {"misr": (w[j + 1] << 16) | w[j + 2], "p_this": ((w[j] >> 9) & 7) + 8, "p_next": ((w[j] >> 6) & 7) + 8,
                 "seq": w[j] & 63}
        elif name == "FORCED_CP":
            f = {"misr": (w[j + 1] << 16) | w[j + 2]}
        elif name == "OVERFLOW":
            f = {"interval": w[j + 1]}
        elif name == "TAPE_END":
            f = {"reason": w[j] & 3, "interval": w[j + 1]}
        out.append({"rec": name, "cycle": c, "sim": sim, "word": j, "fields": f})
    return out


def tape_entry(t, words, origin, method, seg, frame=None):
    end = "TRUNCATED" if t.e is None else ("OVERFLOW" if t.overflow is not None else "RECCLOSE")
    return {"kind": t.kind, "method": method, "segment": seg, "origin": origin, "end": end, "e": t.e,
            "c_o": t.overflow, "words": words[t.start:(t.end if t.end is not None else len(words))],
            "records": records_of(t, words, origin), "error": None, "frame": frame, "partial": t.partial}


def bad_tape(words, msg, method, seg, origin, frame=None):
    kind = "BOOT" if words and words[0] >> 10 == 0b111001 else "STREAM"
    return {"kind": kind, "method": method, "segment": seg, "origin": origin, "end": None, "e": None, "c_o": None,
            "words": words, "records": [], "error": msg, "frame": frame, "partial": 0}


def build(rundir):
    with open(os.path.join(rundir, "spec.json")) as f:
        spec = json.load(f)
    rp = os.path.join(rundir, "result.json")
    result = json.load(open(rp)) if os.path.exists(rp) else {}
    pins = capture.read_pins(find(rundir, "pins.txt"))
    ch, ks, _ = capture.read_probe(find(rundir, "probe.txt"))
    n = pins.n
    frames = frames_of(pins)
    segs = segments_of(pins)
    facts = {"spec": spec, "n": n, "segments": segs, "R": segs[-1][1] if segs else None, "frames": frames}
    ctx = gcheck.Ctx(facts)
    # marks and saved READ values with the driver's step semantics (content.match_spec)
    cf = [{"mosi": f["mosi"], "miso": f["miso"], "first": f["first"]} for f in frames]
    marks, saved, err = content.match_spec(spec, cf)
    facts["spec_match_error"] = err
    facts["marks"] = marks or {}
    facts["reads"] = saved or {}
    rm = result.get("marks", {})
    facts["cycle_marks"] = {k: v for k, v in rm.items() if k not in facts["marks"]}
    facts["driver_error"] = None
    de = os.path.join(rundir, "driver-error.txt")
    if os.path.exists(de):
        facts["driver_error"] = open(de).read().strip()
    # series
    facts["uo"] = changes(pins.uo)
    for key, name in (("q", "q"), ("fifo", "fc"), ("state", "st"), ("m", "m"), ("nwv", "nwv"), ("wcnt", "wc"),
                      ("cfg0", "cfg0")):
        facts[key] = [[c, v] for c, v in ch.get(name, [])]
    osel_cols = [capture.expand(ch.get(f"o{j}", []), n) for j in range(7)]
    facts["osel"] = changes([tuple(col[c] for col in osel_cols) for c in range(n)])
    facts["osel"] = [[c, list(v)] for c, v in facts["osel"]]
    # the trace port words and the STREAM tapes, per reset segment
    tw, errs, cut = deframe(pins.uo, segs, ctx, spec["frame_pads"], spec["trace_pads"], n)
    facts["trace_words"] = [{k: w[k] for k in ("s", "w", "W", "k", "amb")} for w in tw]
    facts["deframe_errors"] = errs
    facts["cut_words"] = cut
    tapes = []
    for si, (r, R, end) in enumerate(segs):
        ws = [w["w"] for w in tw if w["seg"] == si]
        if not ws:
            continue
        try:
            for t in tapedec.decode(ws):
                tapes.append(tape_entry(t, ws, R, "trace", si))
        except tapedec.TapeError as e:
            tapes.append(bad_tape(ws, f"STREAM decode: {e}", "trace", si, R))
    # BOOT tapes: the last full RDBOOT from address 0 of each ARM epoch (REC_WCNT from the READ 0x43 before it)
    epochs = {}
    for i, f in enumerate(frames):
        if f["cmd"] == 0x03 and f["accepted"] and len(f["mosi"]) >= 4 and f["mosi"][1] == 0 and f["mosi"][2] == 0:
            wc = None
            for g in frames[:i]:
                if g["mosi"][:2] == [0x02, 0x43] and g["accepted"] and len(g["miso"]) >= 5:
                    wc = hf.words_from(g["miso"], 3, 1)[0]
            nw = (len(f["miso"]) - 4) // 2
            if wc is not None and nw >= wc:
                ep = sum(1 for g in frames[:i] if g["cmd"] == 0x06 and g["accepted"])
                epochs[ep] = (i, hf.words_from(f["miso"], 4, wc))
    for ep in sorted(epochs):
        i, ws = epochs[ep]
        si = ctx.seg_of(frames[i]["first"])
        R = segs[si][1] if si is not None else 0
        if len(ws) < 3 or ws[0] >> 10 != 0b111001:
            tapes.append(bad_tape(ws, "BOOT read-back does not start with ARM", "rdboot", si, None, i))
            continue
        b = R + ((ws[1] << 16) | ws[2])
        p_boot = gcheck.fields0(ctx.cfg_at(b)[0])["pb"]
        try:
            bt = tapedec.decode(ws, p_boot=p_boot)
            for t in bt:
                tapes.append(tape_entry(t, ws, R + t.cnt0, "rdboot", si, i))
        except tapedec.TapeError as e:
            tapes.append(bad_tape(ws, f"BOOT decode: {e}", "rdboot", si, b, i))
    tapes.sort(key=lambda t: (t["origin"] if t["origin"] is not None else 1 << 40))
    facts["tapes"] = tapes
    # background events (simout_drv.py)
    bg = []
    bp = os.path.join(rundir, "bg.txt")
    if os.path.exists(bp):
        for ln in open(bp):
            p = ln.split()
            if len(p) >= 4:
                bg.append([int(p[0]), p[1], int(p[2]), int(p[3])])
    facts["bg"] = bg
    facts["ena_changes"] = [[c, lv] for c, port, _, lv in bg if port == "ena"]
    for f in frames:
        f.pop("_rises", None)
    return facts


def main(argv):
    if not argv or argv[0].startswith("-"):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    rundir = argv[0]
    out = None
    if len(argv) == 3 and argv[1] == "--words-out":
        out = argv[2]
    elif len(argv) != 1:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    try:
        facts = build(rundir)
    except (OSError, ValueError, KeyError, IndexError, TypeError, EOFError) as e:
        print(f"FACTS FAIL {rundir}: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    if out:
        os.makedirs(out, exist_ok=True)
        for i, t in enumerate(facts["tapes"]):
            with open(os.path.join(out, f"tape-{i}.words"), "w") as f:
                f.write("".join(f"{x:04X}\n" for x in t["words"]))
    json.dump(facts, sys.stdout, separators=(",", ":"))
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

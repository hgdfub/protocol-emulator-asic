#!/usr/bin/env python3
"""W6-C2 (role 乙): the W3 model runs (docs/plans/w3-wp8a-tdd/README.md:10, the 102 runs recorded and replayed on the
reference model) as W6-C5 bench specs for the RTL closed-loop set (docs/plans/w6-c2/README.md §5; W定6 (d)).
Reads tools/modelrun scripts (format: tools/modelrun/README.txt, parsed as tools/modelrun/modelrun.ml does) and writes
one spec of test/rec/rec_driver.py steps per run. Reads test/rec/hostframes.py for the frame timing; writes nothing
under test/rec.

  w3set.py runs RUNS_TABLE OUT
      the W3 run ids: every row of the W3 receipt's per-run table (docs/plans/w3-wp8a-tdd/runs-table.txt) that was
      recorded and replayed ("0 mismatches"), one per line, in table order; prints "W3RUNS <n> ..."
  w3set.py spec SCRIPT NAME OUT.json [--source S] [--drop-raw7]
      one script -> one spec; prints "TRANSLATE <name> ..." (exit 0) or "EXCLUDE <name> reason=<why>" (exit 3)
  w3set.py all --runs W3RUNS --fixtures DIR --scenarios DIR --stress FILE --usb DIR --out DIR
      every run id of W3RUNS -> OUT/<id>.json or an EXCLUDE line; stress_seed8 also as the labelled variant
      stress_seed8-noop7 (ruling W6-50 (4)); OUT/translate.txt holds every TRANSLATE / EXCLUDE line; exit 0 unless a
      run id has no script (exit 1)

Translation (README §5; a spec carries its notes in spec["translation"]):
- Prologue and end are the W6-C5 bench's (test/rec/specs.py prologue/stream_end) with one change: the trace port is
  on uo_out[2] (FRAME) and uo_out[3-6] (TRACE[0-3]) so that uo_out[0-1], which the scripts use, stay visible
  (isa §9.5 L8547-8549: OSEL_UO_A [14:10] = 15, OSEL_UO_B = 16, 17, 18, OSEL_UO_C = 19; one WCFG chip burst at
  a = 0). REC_CFG0 0x010D (W = 4, k_trace = 1: tape §12.7 L1542-1549, R1's setting).
- Every script OP becomes one host frame (a `load` one WPROG frame of all its words): wprog/load WPROG, wcfg WCFG,
  wreg WREG, start/stop/step/reset/mode_drive/mode_shadow CTRL core SUB 1-6, clear_latch CTRL 3 SUB 1, push XFER
  (TX core, one word), pop XFER (RX core, one word), wevt WEVT (isa A.6.3-A.6.8; the OP each issues is the one
  modelrun.ml parse_op makes). A script write of OSEL_UO_A keeps select 15 in bits [14:10] (ORed in, noted).
- Refused (the run is excluded with the reason): an OP that no host frame issues (raw, e.g. OP type 7), an `od`
  line, a write of OSEL_UO_B or OSEL_UO_C (the trace pads), OSEL_UO_A with bits [14:10] set, a WCFG address
  above 0x3F (illegal, A.6.4), a WEVT with both masks 0 (illegal, A.5), a pad event inside a load's cycles or
  after time 0 but before cycle 256 (the scrub).
- Timing: the frame timing decides the OP cycles (W3 itself replayed respaced OPs, tools/ditto/drive.ml gap 72).
  An OP never comes earlier, relative to the items before it, than in the script (an idle step before its frame
  when needed). A pad event keeps its cycle offset (time // period) from the last OP at or before it (drive.ml's
  rule) - the bench's `events` step anchored at that frame's last OP; a segment whose first event would fall inside
  the frame (offset < 11 = frame end - last OP + 1) is shifted as a whole and the shift is noted. Events of one pad
  in one cycle collapse to the level the next edge samples; an event that does not change the level is dropped.
  Events before the first OP are anchored at the body's first cycle, which stands for script cycle 256. Levels at
  time 0 are the pin levels during reset. After the last item, idle to the script's last cycle, then RECCLOSE.
- Period 25 scripts are recorded with the 20 ns bench clock (period_ns 20): the chip is cycle-synchronous; only the
  ns-to-cycle conversion of the script uses the script's period (noted).
- A WPROG to a core that the script has started (and not stopped or reset) is refused by host_if (A.6.3 P5: ACK
  0x00, no OP), where the model issued an OP that the boundary rejected: its frame is sent without the ACK check and
  noted."""
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "test", "rec"))
import hostframes as hf  # noqa: E402

CFG0_R1 = 0x010D
# trace port on uo_out[2] (FRAME) and uo_out[3-6] (TRACE[0-3])
OSEL_A_FRAME = 15 << 10                       # OSEL_UO_A [14:10] = 15 (FRAME); uo_out[0-1] select 0 (const 0)
OSEL_B_TRACE = 16 | (17 << 5) | (18 << 10)    # OSEL_UO_B: uo_out[3] TRACE[0], [4] TRACE[1], [5] TRACE[2]
OSEL_C_TRACE = 19                             # OSEL_UO_C: uo_out[6] TRACE[3]
MAP_WORDS = [OSEL_A_FRAME, OSEL_B_TRACE, OSEL_C_TRACE]
PADS = {"frame_pads": [2], "trace_pads": {"0": [3], "1": [4], "2": [5], "3": [6]}}
SCRUB = 256
CTRL_SUB = {"start": 1, "stop": 2, "step": 3, "reset": 4, "mode_drive": 5, "mode_shadow": 6}
PAD_NAMES = [f"ui_in_{i}" for i in range(5)] + [f"uio_in_{i}" for i in range(8)]
PROG_DEPTH = 256


class Refuse(Exception):
    """the run cannot be recorded on the RTL bench as written (README §5): EXCLUDE with this reason"""


class ScriptError(Exception):
    """the script itself is malformed (a tool error, never an exclusion)"""


def num(s, what):
    t = s.lower()
    try:
        if t.startswith("0x") and len(t) > 2:
            return int(t, 16)
        if t.isdigit():
            return int(t)
    except ValueError:
        pass
    raise ScriptError(f"{what}: {s!r} is not a decimal or 0x number")


def strip(line):
    return line.split("#", 1)[0].replace("\t", " ").replace("\r", " ").split()


def read_hex(path):
    out = []
    with open(path) as f:
        for k, line in enumerate(f):
            t = strip(line)
            if not t:
                continue
            if len(t) != 1:
                raise ScriptError(f"{path} line {k + 1}: one 16-bit hex word per line")
            w = t[0][2:] if t[0].lower().startswith("0x") else t[0]
            if not w or len(w) > 4 or any(c not in "0123456789abcdefABCDEF" for c in w):
                raise ScriptError(f"{path} line {k + 1}: {t[0]!r} is not a 16-bit hex word")
            out.append(int(w, 16))
    return out


def parse(text, sdir):
    """the script as modelrun.ml reads it: period, run, units (one per load, one per op), pad events, od lines."""
    sc = {"period": None, "run": None, "units": [], "pads": [], "od": []}
    for ln, raw in enumerate(text.split("\n"), 1):
        t = strip(raw)
        if not t:
            continue
        if t[0] == "period" and len(t) == 2:
            sc["period"] = num(t[1], "period")
            if sc["period"] not in (20, 25):
                raise ScriptError(f"line {ln}: period {sc['period']}")
        elif t[0] == "run" and len(t) == 2:
            sc["run"] = num(t[1], "run")
        elif t[0] == "load" and len(t) in (4, 5):
            c, u = num(t[1], "cycle"), num(t[2], "unit")
            pc0 = num(t[4], "pc") if len(t) == 5 else 0
            path = t[3] if os.path.isabs(t[3]) else os.path.join(sdir, t[3])
            ws = read_hex(path)
            if not ws or not 0 <= u <= 3 or pc0 + len(ws) > PROG_DEPTH:
                raise ScriptError(f"line {ln}: load of {len(ws)} words to unit {u} pc {pc0}")
            sc["units"].append({"line": ln, "what": "load", "s": c, "l": c + len(ws) - 1, "core": u, "pc": pc0,
                                "words": ws, "text": f"load {t[1]} {t[2]} {os.path.basename(t[3])}"
                                + (f" {t[4]}" if len(t) == 5 else "") + f" ({len(ws)} words)"})
        elif t[0] == "op" and len(t) >= 3:
            c = num(t[1], "cycle")
            sc["units"].append({"line": ln, "what": t[2], "args": t[3:], "s": c, "l": c,
                                "text": " ".join(t[2:])})
        elif t[0] == "pad" and len(t) == 4:
            if t[2] not in PAD_NAMES:
                raise Refuse(f"line {ln}: pad {t[2]} is not one of the 13 recorded inputs (M)")
            lv = num(t[3], "level")
            if lv not in (0, 1):
                raise ScriptError(f"line {ln}: level {lv}")
            sc["pads"].append((num(t[1], "time"), len(sc["pads"]), t[2], lv))
        elif t[0] == "od":
            sc["od"].append(ln)
        else:
            raise ScriptError(f"line {ln}: cannot read {' '.join(t)!r}")
    if sc["run"] is None:
        raise ScriptError("no 'run N' line")
    if sc["period"] is None:
        sc["period"] = 20
    sc["units"].sort(key=lambda u: u["s"])
    for a, b in zip(sc["units"], sc["units"][1:]):
        if b["s"] <= a["l"]:
            raise ScriptError(f"OPs of lines {a['line']} and {b['line']} overlap (cycle {b['s']})")
    return sc


def frame_of(u, running, notes, drop_raw7):
    """(bench frame step without mark, or None when the OP is dropped) for one unit; Refuse when no frame issues it."""
    w, a = u["what"], u.get("args", [])

    def need(n):
        if len(a) != n:
            raise ScriptError(f"line {u['line']}: op {w} takes {n} arguments")
        return [num(x, w) for x in a]

    ack = True
    if w == "load":
        kind, args = "wprog", [u["core"], u["pc"], u["words"]]
    elif w == "wprog":
        c, pc, d = need(3)
        kind, args = "wprog", [c, pc, [d]]
    elif w == "wcfg":
        un, ad, d = need(3)
        if ad > 0x3F:
            raise Refuse(f"line {u['line']}: wcfg address 0x{ad:02X} > 0x3F (illegal for WCFG, isa A.6.4)")
        if un == 3 and ad in (1, 2):
            raise Refuse(f"line {u['line']}: a write of OSEL_UO_{'BC'[ad - 1]} would unmap the trace pads")
        if un == 3 and ad == 0:
            if d & (0x1F << 10):
                raise Refuse(f"line {u['line']}: OSEL_UO_A 0x{d:04X} sets bits [14:10] (uo_out[2], the FRAME pad)")
            notes.append(f"script line {u['line']}: OSEL_UO_A 0x{d:04X} written as 0x{d | OSEL_A_FRAME:04X} "
                         f"(select 15 kept on uo_out[2], the FRAME pad)")
            d |= OSEL_A_FRAME
        kind, args = "wcfg", [un, ad, [d]]
    elif w == "wreg":
        un, idx, d = need(3)
        kind, args = "wreg", [un, idx, d]
    elif w in CTRL_SUB:
        (c,) = need(1)
        kind, args = "ctrl", [c, CTRL_SUB[w]]
    elif w == "clear_latch":
        need(0)
        kind, args = "ctrl", [3, 1]
    elif w == "push":
        c, d = need(2)
        kind, args = "xfer", [c, 3, 0, 1, [d]]
    elif w == "pop":
        (c,) = need(1)
        kind, args = "xfer", [3, c, 1, 0, []]
        notes.append(f"script line {u['line']}: pop as XFER: with an empty RX FIFO host_if issues no OP "
                     f"(A.6.8 effective count), the model issued one that the boundary rejected")
    elif w == "wevt":
        st, cl = need(2)
        if st == 0 and cl == 0:
            raise Refuse(f"line {u['line']}: WEVT with both masks 0 is illegal (isa A.5)")
        kind, args = "wevt", [st, cl]
    elif w == "raw":
        ty, ad, d = need(3)
        if ty == 7 and drop_raw7:
            notes.append(f"script line {u['line']}: the OP of reserved type 7 (raw 7 0x{ad:03X} 0x{d:04X}) is "
                         f"left out (labelled variant)")
            return None
        raise Refuse(f"line {u['line']}: raw OP type {ty}: no host frame issues it"
                     + (" (reserved type 7)" if ty == 7 else ""))
    else:
        raise ScriptError(f"line {u['line']}: unknown OP {w}")
    if kind == "wprog" and running.get(args[0]):
        ack = False
        notes.append(f"script line {u['line']}: WPROG to core {args[0]}, which the script started: host_if "
                     f"refuses it (A.6.3 P5, no OP), the model issued an OP that the boundary rejected; sent "
                     f"without the ACK check")
    if kind == "ctrl" and args[0] < 3:
        if args[1] == 1:
            running[args[0]] = True
        elif args[1] in (2, 4):
            running[args[0]] = False
    step = {"op": "frame", "kind": kind, "args": args,
            "label": f"w3 line {u['line']}: {u['text']} (script cycle {u['s']})"}
    if not ack:
        step["check_ack"] = False
    return step


def timing(step):
    """(first OP, last OP, frame length) in frame cycles of an accepted frame (hostframes: A.2.2 schedule, A.8)."""
    f = getattr(hf, step["kind"])(*step["args"])
    nb = 8 * len(f.mosi)
    _, _, n = hf.schedule(nb)
    if step["kind"] == "xfer":
        miso = [0x80, 0x11] + [0x5A] * (len(f.mosi) - 2)
    else:
        miso = [0x80, f.ack] + [0x5A] * (len(f.mosi) - 2)
    ops = hf.expected_ops(f, miso)
    if not ops:
        raise ScriptError(f"{step['label']}: the frame issues no OP")
    return ops[0][0], ops[-1][0], n


def prologue(ui0, uio0):
    return [
        {"op": "reset", "cycles": 8, "ui": 0x40 | ui0, "uio": uio0},
        {"op": "nop_until_ready", "max": 40, "gap": 32},
        {"op": "frame", "kind": "reccfg", "args": [CFG0_R1, 0], "label": "RECCFG", "mark": "reccfg"},
        {"op": "frame", "kind": "wcfg", "args": [3, 0x00, list(MAP_WORDS)], "label": "map", "mark": "map"},
        {"op": "read", "ra": 0x38, "n": 2, "save": "id"},
        {"op": "frame", "kind": "hifclr", "args": [0x9F], "label": "HIFCLR"},
    ]


def stream_end():
    return [
        {"op": "frame", "kind": "recclose", "label": "RECCLOSE", "mark": "recclose"},
        {"op": "poll", "ra": 0x42, "mask": 0x0F, "value": 0x0A, "max": 400, "gap": 64, "save": "rec_stat_end",
         "label": "REC_STAT until STATE 2 and CHAIN_EMPTY"},
        {"op": "idle", "cycles": 20},
    ]


def pad_port(name):
    return ("ui", int(name[6:])) if name.startswith("ui_in_") else ("uio", int(name[7:]))


def translate(text, name, sdir=".", source=None, drop_raw7=False):
    """the bench spec of one script; raises Refuse (exclude) or ScriptError (tool error)."""
    sc = parse(text, sdir)
    if sc["od"]:
        raise Refuse(f"line {sc['od'][0]}: an od line (open-drain loop of the script; the bench drives uio_in open "
                     f"loop)")
    per = sc["period"]
    notes = []
    if per != 20:
        notes.append(f"script period {per} ns: event cycles are time // {per}; recorded with the 20 ns bench clock "
                     f"(the chip is cycle-synchronous)")
    # levels at time 0 = the pin levels during reset
    lv = {p: 0 for p in PAD_NAMES}
    for t, _, p, v in sorted(e for e in sc["pads"] if e[0] == 0):
        lv[p] = v
    ui0 = sum(lv[f"ui_in_{i}"] << i for i in range(5))
    uio0 = sum(lv[f"uio_in_{i}"] << i for i in range(8))
    # events after time 0: per (cycle, pad) the last level; dropped when it does not change the level
    last = {}
    for t, k, p, v in sorted(e for e in sc["pads"] if e[0] > 0):
        last[(t // per, p)] = v
    evs = []
    n_collapsed = sum(1 for e in sc["pads"] if e[0] > 0) - len(last)
    n_dropped = 0
    for (c, p) in sorted(last, key=lambda x: (x[0], PAD_NAMES.index(x[1]))):
        if last[(c, p)] == lv[p]:
            n_dropped += 1
            continue
        lv[p] = last[(c, p)]
        evs.append((c, p, lv[p]))
    if n_collapsed or n_dropped:
        notes.append(f"pad events: {n_collapsed} collapsed into the level of their cycle, {n_dropped} that do not "
                     f"change the level dropped")
    # units -> frames (dropped OPs removed)
    running = {}
    units = []
    for u in sc["units"]:
        st = frame_of(u, running, notes, drop_raw7)
        if st is not None:
            units.append((u, st))
    # events -> segments: -1 before the first unit, k after unit k's last OP
    segs = {}
    for c, p, v in evs:
        k = -1
        for j, (u, _) in enumerate(units):
            if u["s"] <= c:
                k = j
        if k >= 0 and c < units[k][0]["l"]:
            raise Refuse(f"a pad event in script cycle {c} falls inside the OPs of line {units[k][0]['line']}")
        if k < 0 and c < SCRUB:
            raise Refuse(f"a pad event in script cycle {c}, after time 0 but inside the scrub (cycles 0-255)")
        segs.setdefault(k, []).append((c, p, v))
    # schedule, relative to B (the body's first cycle): pos = the driver's last cycle; D = RTL cycle - script cycle
    steps = []
    pos, D = -1, -SCRUB
    if -1 in segs:
        seg = segs[-1]
        steps.append({"op": "events", "anchor": "now",
                      "list": [[c - SCRUB, *pad_port(p), v] for c, p, v in seg]})
        pos = seg[-1][0] + D
    for k, (u, st) in enumerate(units):
        d0, d1, n = timing(st)
        first = max(pos + 1, u["s"] + D - d0)
        if first > pos + 1:
            steps.append({"op": "idle", "cycles": first - pos - 1})
        st["mark"] = f"u{k}"
        steps.append(st)
        L = first + d1
        D = L - u["l"]
        pos = first + n - 1
        seg = segs.get(k)
        if seg:
            if seg[0][0] + D <= pos:
                sh = pos + 1 - (seg[0][0] + D)
                notes.append(f"events after line {u['line']} (script cycles {seg[0][0]}-{seg[-1][0]}) shifted by "
                             f"{sh} cycles: the first is {seg[0][0] - u['l']} cycles after the OP, inside its frame "
                             f"(frame end + 1 = {pos + 1 - L})")
                D += sh
            steps.append({"op": "events", "anchor": f"op:u{k}",
                          "list": [[c + D - L, *pad_port(p), v] for c, p, v in seg]})
            pos = seg[-1][0] + D
    end_rel = sc["run"] - 1 + D
    if end_rel > pos:
        steps.append({"op": "idle", "cycles": end_rel - pos})
        pos = end_rel
    body = pos + 1
    spec = {"name": name, "mode": "STREAM", "period_ns": 20, "W": 4, "k_trace": 1, "cfg0": CFG0_R1, "cfg1": 0,
            **PADS, "max_cycles": 8000 + body + 8000 + 20000, "source": source or name,
            "translation": {"tool": "tools/ditto/rtl/w3set.py", "script_sha256": hashlib.sha256(text.encode()).hexdigest(),
                            "script_period_ns": per, "script_cycles": sc["run"], "body_cycles": body,
                            "ops": sum(1 for _ in units), "events": len(evs), "notes": notes},
            "steps": prologue(ui0, uio0) + steps + stream_end()}
    return spec


def w3runs(table):
    """the run ids of the W3 per-run table that were recorded and replayed with 0 mismatches"""
    out = []
    with open(table) as f:
        for line in f:
            if line.startswith("#") or not line.strip() or line.startswith("program "):
                continue
            t = line.split()
            if line.startswith("runs:") or line.startswith("red cases") or line.startswith(" "):
                break
            if "0 mismatches" in line and "NOT RUN" not in line:
                out.append(t[0])
    return out


def scripts_of(rid, a):
    """(script path, script directory) of a W3 run id, as tools/ditto/runs.py finds it"""
    fx = os.path.join(a["fixtures"], rid + ".txt")
    sn = os.path.join(a["scenarios"], rid + ".txt")
    if rid == "stress_seed8":
        return a["stress"], a["scenarios"]
    if rid.startswith("U-"):
        p = os.path.join(a["usb"], rid, "script.txt")
        return p, os.path.dirname(p)
    if os.path.exists(fx):
        return fx, a["fixtures"]
    return sn, a["scenarios"]


def one(path, sdir, name, out, source, drop_raw7=False):
    try:
        with open(path) as f:
            text = f.read()
        spec = translate(text, name, sdir, source, drop_raw7)
    except Refuse as e:
        return f"EXCLUDE {name} reason={e}", False
    except (ScriptError, OSError) as e:
        return f"ERROR {name}: {type(e).__name__}: {e}", None
    with open(out, "w") as f:
        json.dump(spec, f, indent=1)
    tr = spec["translation"]
    return (f"TRANSLATE {name} source={source} script_sha256={tr['script_sha256'][:16]} ops={tr['ops']} "
            f"events={tr['events']} body_cycles={tr['body_cycles']} notes={len(tr['notes'])}"), True


def main(argv):
    if len(argv) == 3 and argv[0] == "runs":
        ids = w3runs(argv[1])
        with open(argv[2], "w") as f:
            f.write(f"# W3 runs recorded and replayed on the model (from {argv[1]}, sha256 "
                    f"{hashlib.sha256(open(argv[1], 'rb').read()).hexdigest()}): {len(ids)}\n")
            f.write("".join(x + "\n" for x in ids))
        print(f"W3RUNS {len(ids)} written to {argv[2]}")
        return 0 if ids else 1
    if len(argv) >= 4 and argv[0] == "spec":
        src = argv[argv.index("--source") + 1] if "--source" in argv else argv[2]
        line, ok = one(argv[1], os.path.dirname(os.path.abspath(argv[1])), argv[2], argv[3], src,
                       "--drop-raw7" in argv)
        print(line)
        return 0 if ok else (3 if ok is False else 1)
    if argv and argv[0] == "all":
        a = {}
        it = iter(argv[1:])
        for k in it:
            a[k.lstrip("-")] = next(it)
        if set(a) != {"runs", "fixtures", "scenarios", "stress", "usb", "out"}:
            print(__doc__)
            return 2
        os.makedirs(a["out"], exist_ok=True)
        ids = [x.strip() for x in open(a["runs"]) if x.strip() and not x.startswith("#")]
        lines, bad = [], 0
        for rid in ids:
            p, d = scripts_of(rid, a)
            line, ok = one(p, d, rid, os.path.join(a["out"], rid + ".json"), rid)
            lines.append(line)
            bad += ok is None
            if rid == "stress_seed8":
                v = rid + "-noop7"
                line, ok = one(p, d, v, os.path.join(a["out"], v + ".json"),
                               "stress_seed8:variant-noop7",
                               drop_raw7=True)
                lines.append(line)
                bad += ok is None
        with open(os.path.join(a["out"], "translate.txt"), "w") as f:
            f.write("".join(x + "\n" for x in lines))
        for x in lines:
            print(x)
        n_t = sum(x.startswith("TRANSLATE") for x in lines)
        n_x = sum(x.startswith("EXCLUDE") for x in lines)
        print(f"W3SET SUMMARY runs={len(ids)} translated={n_t} excluded={n_x} errors={bad}")
        return 1 if bad else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

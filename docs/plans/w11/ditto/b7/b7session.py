#!/usr/bin/env python3
"""b7session.py (W11-DITTO B7 stage 2): the host session that loads the SHADOW build of fw/i2c/i2c_master.s,
writes the configuration of the model receipt (docs/plans/2026-11-15-predefect-model-receipt.md section 1, 40 MHz),
switches core0 to SHADOW and starts it. One session, three forms, the same operations in the same tape cycles:
  - frames for the on-chip run in the RTL simulation (steps of the frozen record driver test/rec/rec_driver.py,
    inserted by b7rec.py spec --session after the recorder set-up of the stage-1 recordings);
  - an operations script for the offline replay of the passive tape (tools/ditto/dx: whatif TAPE --ops-script);
  - 'op CYCLE raw TYPE ADDR DATA' lines added to the X2 script of the passive record, for the reference model.
The configuration and its order are taken from the receipt's own code (test/predefect/run_predefect.py
config_lines(build, 25, shadow=True)), not retyped: VPIN_OD, VPIN_IN, SHIFT_CTL, T_CFG, NCO_PER, NCO_H, NCO_CTL,
WRAP, SHADOW_A, SHADOW_EL (E = 20, L = 1), OSEL_UIO_A, TR, the two TX words of i2c_write(0x50, [0x55]),
MODE <- SHADOW while HALTED, START. One WCFG frame per register, one XFER frame for the TX words.
Schedule: the record driver runs its frames back to back, so the first session frame starts in the bench cycle
after the HIFCLR frame of the stage-1 record ends; operation cycles by isa Appendix A as coded in the bench's
test/rec/hostframes.py; tape cycle = bench cycle - R (R from the stage-1 record). The bus is idle until bench cycle
20000 + offset (b7rec.py), long after START.

  b7session.py make --record RECDIR --words SHADOW.hex --wrap START,END --name NAME --out DIR
      writes DIR/NAME.session.json, DIR/NAME.ops, DIR/NAME.model.script; prints 'B7SESSION name=... frames=N ops=K
      first_frame_cycle=... start_cycle=... (tape) end_cycle=... (bench) idle=... (the idle before the stimulus
      that puts the bus in the bench cycles of the passive recording)'
  b7session.py latch RESULT.json
      the divergence latch read by the host at the end of an on-chip run (READ 0x30, 7 words), as key=value
  b7session.py probe NAME.model.script --from A --to B --out DIR
      DIR/N.script for N = A..B: the model script cut at cycle counter N (run N, the operations and pad changes
      before it), as the receipt's locate probe did; the model's export of such a run is its state in cycle N
  b7session.py keep FULL.state KEPT.state
      the lines of a model export kept for a per-cycle state: CYCLE, LATCH.*, DIVCNT, OP_REJ, core0.PC, core0.DOUT,
      core0.MODE; refused if the cycle counter, the latch, the counter or core0's PC is missing
  b7session.py cond NAME.ops --words SHADOW.hex --wrap START,END --start-max CYCLE
      the conditions under which the expectation holds (EXPECT-derivation.md section 7), checked on the operations
      script before any run: the planned configuration unchanged, both command words in the TX FIFO and TR written
      before START, MODE <- SHADOW then START and no other core control, START no later than CYCLE, nothing after
      START. Lines 'B7COND ok|wrong <name>: ...', last 'B7COND SUMMARY name=... checks=7 ok=K wrong=M verdict=...';
      exit 0 iff PASS
Refusals: 'B7SESSION REFUSED why="..."', exit 2. Standard library, test/rec, test/predefect, fw/host; no simulator."""
import argparse
import json
import os
import sys

sys.dont_write_bytecode = True     # no cache under the tree a tool is started from (after B9, ruling Q4)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "test", "rec"))
sys.path.insert(0, os.path.join(ROOT, "test", "predefect"))
import hostframes as hf   # noqa: E402

CLK = 25
LATCH_READ = {"op": "read", "ra": 0x30, "n": 7, "save": "latch", "label": "READ the divergence latch"}
CORE_READ = {"op": "read", "ra": 0x00, "n": 2, "save": "core0", "label": "READ CORE_STAT and PC of core0"}
# what the expectation names (EXPECT.txt head, EXPECT-derivation.md section 7); the receipt's code must give these
NAMED = {0x018: 0x0003, 0x019: 0x0114, 0x002: 0x1400, 0x003: 0x0000, 0x004: 0x2400, 0x005: 0x0000}
TX_WORDS = [0xA081, 0x5582]
TR = 37500


class Refused(Exception):
    pass


def rd(path):
    with open(path) as f:
        return f.read()


def receipt_lines(wrap):
    import run_predefect as rp          # the receipt's code (imports the model harness; no simulator is started)
    return rp.config_lines({"wrap": tuple(wrap)}, CLK, True, 0)


def session(record, words, wrap):
    """{steps (rec_driver), mosi, first (bench cycles), end, R, ops_lines (tape cycles), start_cycle}"""
    if not words or len(words) > 256:
        raise Refused("a program of %d words" % len(words))
    try:
        fj = json.loads(rd(os.path.join(record, "frames.json")))
        prov = json.loads(rd(os.path.join(record, "provenance.json")))
        base_script = rd(os.path.join(record, "x2-model.script")).splitlines()
    except OSError as e:
        raise Refused(str(e))
    R = prov["cycles"]["R_sim"]
    hc = [e for e in fj if e["name"] == "HIFCLR"]
    if len(hc) != 1:
        raise Refused("%s: %d HIFCLR frames" % (record, len(hc)))
    steps = [{"op": "frame", "kind": "wprog", "args": [0, 0, list(words)], "label": "SHADOW build of i2c_master"}]
    push = []
    for line in receipt_lines(wrap):
        body, _, note = line.partition("#")
        t = body.split()
        label = note.strip().split(":")[0][:60] or " ".join(t[2:])
        if t[2] == "wcfg":
            steps.append({"op": "frame", "kind": "wcfg", "args": [int(t[3]), int(t[4], 16), [int(t[5], 16)]], "label": label})
        elif t[2] == "wreg":
            steps.append({"op": "frame", "kind": "wreg", "args": [int(t[3]), int(t[4]), int(t[5], 16)], "label": label})
        elif t[2] == "push":
            if int(t[3]) != 0:
                raise Refused("a TX word for core %s" % t[3])
            push.append(int(t[4], 16))
        elif t[2] in ("mode_shadow", "start"):
            if push:
                steps.append({"op": "frame", "kind": "xfer", "args": [0, 3, 0, len(push), push], "label": "TX FIFO: i2c_write(0x50, [0x55])",
                              "save": "tx"})
                push = []
            steps.append({"op": "frame", "kind": "ctrl", "args": [int(t[3]), 0x06 if t[2] == "mode_shadow" else 0x01],
                          "label": "MODE <- SHADOW" if t[2] == "mode_shadow" else "START"})
        else:
            raise Refused("receipt line not handled: %s" % line)
    if push or steps[-1]["args"] != [0, 1]:
        raise Refused("the receipt's lines do not end with START")
    frames = [getattr(hf, s["kind"])(*s["args"]) for s in steps]
    first, at = [], hc[0]["end"] + 1
    lines = ["# ditto_dx ops 1 (b7session.py): the recorder's two map writes as recorded, then the SHADOW session; tape cycles, R = bench cycle %d" % R]
    for e in fj:
        for c, op in e["ops"]:
            lines.append("op %d %d 0x%03X 0x%04X" % (c - R, op[0], op[1], op[2]))
    n_base = len(lines)
    for s, f in zip(steps, frames):
        first.append(at)
        is_xfer = f.cmd & 0xC3 == 0x80
        ops = hf.expected_ops(f, [0x80, 0x08] if is_xfer else [0x80, f.ack])
        lines.append("# %s (%s), bench cycle %d" % (f.name, s["label"], at))
        for c, (typ, addr, data) in ops:
            lines.append("op %d %d 0x%03X 0x%04X" % (at + c - R, typ, addr, data))
        at += hf.schedule(8 * len(f.mosi))[2]
    start = int(lines[-1].split()[1])
    return {"steps": steps, "after": [dict(LATCH_READ), dict(CORE_READ)], "mosi": [f.mosi for f in frames], "first": first, "end": at - 1,
            "R": R, "ops_lines": lines, "n_base_lines": n_base, "start_cycle": start, "wrap": list(wrap), "words": len(words),
            "x2_base": base_script}


def idle_for(s, bus_base_mark):
    """the idle after the session's last frame that leaves the record driver in bench cycle bus_base_mark when it
    takes the stimulus (the mark of the passive recording: there it was the end of HIFCLR plus that run's idle)"""
    n = bus_base_mark - s["end"]
    if n < 1000:
        raise Refused("the session ends in bench cycle %d, %d cycles before the stimulus" % (s["end"], n))
    return n


def conditions(lines, words, wrap, start_max):
    """[(name, ok, text)]: what the expectation's derivation says the session must keep (section 7), on the
    operations of one script (tape cycles)"""
    ops = []
    for line in lines:
        t = line.split("#")[0].split()
        if t and t[0] == "op":
            ops.append((int(t[1], 0), int(t[2], 0), int(t[3], 0), int(t[4], 0)))
    ops.sort(key=lambda o: o[0])
    of = lambda typ: [o for o in ops if o[1] == typ]          # noqa: E731
    starts = [o[0] for o in ops if (o[1], o[2]) == (2, 0x001)]
    start = starts[0] if len(starts) == 1 else None
    res = []
    prog = [(o[2], o[3]) for o in of(0)]
    res.append(("program", prog == [(j, w) for j, w in enumerate(words)],
                "%d program words written to core0 from address 0, the %d words of the SHADOW build in order" % (len(prog), len(words))))
    plan = []
    for line in receipt_lines(wrap):
        t = line.split("#")[0].split()
        if t[2] == "wcfg":
            plan.append(((int(t[3]) << 8) | int(t[4], 16), int(t[5], 16)))
    cfg = [(o[2], o[3]) for o in of(1) if o[2] not in (0x300, 0x301)]
    named = all(dict(cfg).get(a) == v for a, v in NAMED.items())
    res.append(("configuration", cfg == plan and named,
                "%d configuration writes after the recorder's map, the receipt's %d in its order: %s; CHECK vp0 and vp1 (0x018 = 0x0003), "
                "E = 20 and L = 1 (0x019 = 0x0114), NCO_PER 0x001400, NCO_H 0x002400: %s"
                % (len(cfg), len(plan), "yes" if cfg == plan else "NO", "yes" if named else "NO")))
    tr = [(o[0], o[2], o[3]) for o in of(6)]
    res.append(("tr", len(tr) == 1 and tr[0][1:] == (0x002, TR) and start is not None and tr[0][0] < start,
                "register writes: %s (wanted one: TR of core0 = %d, before START)" % (", ".join("cycle %d: 0x%03X = %d" % x for x in tr) or "none", TR)))
    tx = [(o[0], o[2], o[3]) for o in of(3)]
    res.append(("tx-words", [x[1:] for x in tx] == [(0x000, w) for w in TX_WORDS] and start is not None and all(x[0] < start for x in tx),
                "TX FIFO pushes: %s (wanted 0xA081 then 0x5582 to core0, both before START)"
                % (", ".join("cycle %d: 0x%04X" % (x[0], x[2]) for x in tx) or "none")))
    cc = [(o[0], o[2]) for o in of(2)]
    res.append(("core-control", [x[1] for x in cc] == [0x006, 0x001],
                "core control operations: %s (wanted MODE <- SHADOW of core0 while HALTED, then START; no reset, stop or step)"
                % (", ".join("cycle %d: 0x%03X" % x for x in cc) or "none")))
    res.append(("start-cycle", start is not None and start <= start_max,
                "START in tape cycle %s (wanted: one START, no later than %d, so that INIT holds before the peer's START)" % (start, start_max)))
    late = [o for o in ops if start is not None and o[0] > start]
    other = [o for o in ops if o[1] not in (0, 1, 2, 3, 6)]
    res.append(("nothing-after-start", start is not None and not late and not other,
                "%d operations after START, %d of another type (pop, events, clear): wanted none" % (len(late), len(other))))
    return res


def model_script(record, s):
    """the X2 script of the passive record with the session's operations added (the same tape cycles)"""
    base = rd(os.path.join(record, "x2-model.script")).splitlines()
    add = ["# W11-DITTO B7 stage 2: the SHADOW session (b7session.py), the operations of the offline replay"]
    for line in s["ops_lines"][s["n_base_lines"]:]:
        t = line.split("#")[0].split()
        if t:
            add.append("op %s raw %s %s %s" % (t[1], t[2], t[3], t[4]))
    k = max(i for i, x in enumerate(base) if x.startswith("op ")) + 1
    return base[:k] + add + base[k:]


def probe_script(lines, n):
    """the model script cut at cycle counter n (the receipt's locate probe): 'run n', the operations before cycle n
    and the pad changes before n periods; the exported state is then the state in which cycle n starts"""
    run = [x for x in lines if x.startswith("run ")]
    per = [x for x in lines if x.startswith("period ")]
    if len(run) != 1 or len(per) != 1:
        raise Refused("the model script has %d run lines and %d period lines" % (len(run), len(per)))
    total, period = int(run[0].split()[1]), int(per[0].split()[1])
    if not 1 <= n <= total:
        raise Refused("cycle %d is outside the recording's [1, %d]" % (n, total))
    out = []
    for x in lines:
        t = x.split()
        if x.startswith("run "):
            out.append("run %d" % n)
        elif x.startswith("op ") and int(t[1]) >= n:
            continue
        elif x.startswith("pad ") and int(t[1]) >= n * period:
            continue
        else:
            out.append(x)
    return out


KEEP = ("CYCLE", "DIVCNT", "OP_REJ", "core0.PC", "core0.DOUT", "core0.MODE")
KEEP_NEEDED = ("CYCLE", "LATCH.KIND", "DIVCNT", "core0.PC")


def keep_state(lines):
    """the lines of a model export (tools/modelrun --export: 'NAME 0xHEX') kept for a per-cycle state: the cycle
    counter, the whole divergence latch, the divergence counter, OP_REJ and core0's PC, instruction and mode"""
    out = [x for x in lines if not x.startswith("#") and len(x.split()) == 2
           and (x.split()[0] in KEEP or x.split()[0].startswith("LATCH."))]
    names = [x.split()[0] for x in out]
    for n in KEEP_NEEDED:
        if n not in names:
            raise Refused("the export has no %s line" % n)
    return out


def latch_of_words(w):
    """READ 0x30, 7 words (isa A.9): EVT, CHIP_STAT, DIV_CYC_H, DIV_CYC_L, DIV_A, DIV_B, DIV_C"""
    if len(w) != 7:
        raise Refused("%d words read, 7 expected" % len(w))
    err = w[5] & 0x1FF
    return {"attn": (w[1] >> 3) & 1, "listen": (w[1] >> 2) & 1, "busy": (w[1] >> 1) & 1, "op_rej": w[1] & 1,
            "kind": w[4] >> 14, "cycle": (w[2] << 16) | w[3],
            "core": (w[4] >> 12) & 3, "vpin": (w[4] >> 10) & 3, "expected": (w[4] >> 9) & 1, "observed": (w[4] >> 8) & 1,
            "pc": w[4] & 0xFF, "err": err - 512 if err & 0x100 else err, "divcnt": w[6] >> 8, "code": w[6] & 0xFF}


def main(argv):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make")
    m.add_argument("--record", required=True)
    m.add_argument("--words", required=True)
    m.add_argument("--wrap", required=True)
    m.add_argument("--name", required=True)
    m.add_argument("--out", required=True)
    la = sub.add_parser("latch")
    la.add_argument("result")
    pr = sub.add_parser("probe")
    pr.add_argument("script")
    pr.add_argument("--from", dest="lo", type=int, required=True)
    pr.add_argument("--to", dest="hi", type=int, required=True)
    pr.add_argument("--out", required=True)
    ke = sub.add_parser("keep")
    ke.add_argument("state")
    ke.add_argument("out")
    c = sub.add_parser("cond")
    c.add_argument("ops")
    c.add_argument("--words", required=True)
    c.add_argument("--wrap", required=True)
    c.add_argument("--start-max", type=int, required=True)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "latch":
            saved = json.loads(rd(a.result))["saved"]
            d = latch_of_words(saved["latch"])
            core = saved.get("core0")
            print("B7LATCH " + " ".join("%s=%s" % (k, ("0x%02X" % v) if k in ("pc", "code") else v) for k, v in d.items())
                  + ("" if not core else " core0_run_state=%d core0_ran=%d core0_mode=%s core0_pc_at_read=0x%02X"
                     % (core[0] & 3, (core[0] >> 3) & 1, "SHADOW" if (core[0] >> 4) & 1 else "DRIVE", core[1] & 0xFF)))
            return 0
        if a.cmd == "keep":
            kept = keep_state(rd(a.state).splitlines())
            with open(a.out, "w") as f:
                f.write("\n".join(kept) + "\n")
            return 0
        if a.cmd == "probe":
            lines = rd(a.script).splitlines()
            os.makedirs(a.out, exist_ok=True)
            for n in range(a.lo, a.hi + 1):
                with open(os.path.join(a.out, "%d.script" % n), "w") as f:
                    f.write("\n".join(probe_script(lines, n)) + "\n")
            print("B7PROBE scripts=%d from=%d to=%d" % (a.hi - a.lo + 1, a.lo, a.hi))
            return 0
        words = [int(l.split("#")[0], 16) for l in rd(a.words).splitlines() if l.split("#")[0].strip()]
        ws, we = (int(x, 0) for x in a.wrap.split(","))
        if a.cmd == "cond":
            name = os.path.basename(a.ops).rsplit(".", 1)[0]
            res = conditions(rd(a.ops).splitlines(), words, (ws, we), a.start_max)
            for n, ok, text in res:
                print("B7COND %s %s: %s" % ("ok" if ok else "wrong", n, text))
            wrong = sum(1 for r in res if not r[1])
            print("B7COND SUMMARY name=%s checks=%d ok=%d wrong=%d verdict=%s" % (name, len(res), len(res) - wrong, wrong, "PASS" if wrong == 0 else "FAIL"))
            return 0 if wrong == 0 else 1
        s = session(a.record, words, (ws, we))
        idle = idle_for(s, json.loads(rd(os.path.join(a.record, "result.json")))["marks"]["bus_base"])
        os.makedirs(a.out, exist_ok=True)
        with open(os.path.join(a.out, a.name + ".session.json"), "w") as f:
            json.dump(dict({k: s[k] for k in ("steps", "after", "first", "end", "R", "start_cycle", "wrap", "words")}, idle=idle), f, indent=1,
                      sort_keys=True)
            f.write("\n")
        with open(os.path.join(a.out, a.name + ".ops"), "w") as f:
            f.write("\n".join(s["ops_lines"]) + "\n")
        with open(os.path.join(a.out, a.name + ".model.script"), "w") as f:
            f.write("\n".join(model_script(a.record, s)) + "\n")
        print("B7SESSION name=%s frames=%d ops=%d first_frame_cycle=%d start_cycle=%d end_cycle=%d idle=%d program_words=%d"
              % (a.name, len(s["steps"]), sum(1 for x in s["ops_lines"] if x.startswith("op ")), s["first"][0], s["start_cycle"],
                 s["end"], idle, len(words)))
        return 0
    except Refused as e:
        print('B7SESSION REFUSED why="%s"' % e)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

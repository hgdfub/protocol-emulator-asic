#!/usr/bin/env python3
"""b7rec.py (W11-DITTO B7 stage 1): the passive recordings of the pre-registered defect session and its control.

  b7rec.py spec STIM.json --name NAME --idle N --out SPEC.json [--session NAME.session.json]
      the test spec of the record bench (test/rec/rec_driver.py, frozen) for one passive recording, and SPEC.json.reg,
      its spec-registry line. The chip is passive: LISTEN pin ui_in[4] held 1 from reset, no program, no core
      started; the only host frames set up the recorder (RECCFG, the trace-port map, HIFCLR) and close it.
  b7rec.py idle RESULT.json --base B --probe-idle K
      from the result.json of a probe pass made with --idle K: the --idle that puts stimulus time 0 in bench cycle B
      (last line 'B7REC IDLE N')
  b7rec.py check RECORD STIM.json --base B [--r1 LOG] [--ops SESSION.ops]
      the record directory (as test/rec/verdict.py leaves it) against the stimulus: one line 'B7REC ok|wrong <name>:
      ...' per check, last line 'B7REC SUMMARY record=NAME checks=N ok=K wrong=M verdict=PASS|FAIL'; exit 0 iff PASS.
      With --ops (stage 2, the on-chip SHADOW run): the tape must hold exactly the operations of the session script
      in its cycles (in place of "only the two map writes"), and the chip must have enabled no pad driver and driven
      no uo_out pin outside the trace port (in place of "every pad value 0": a level behind a disabled driver is
      listed, not judged). The bus must be in the same tape cycles as without the session.

The stimulus file (b7stim.py): {"kind", "period_ns": 25, "offset_ns", "scl": [[t_ns, level], ...], "sda": [...]}: the
levels of the open-drain bus, first entry [0, 1]. Timing rule (one rule for every session of B7, so that the bus has
the same tape cycles in all of them): the change at stimulus time t is applied in bench cycle
    B + floor((t + offset_ns) / period_ns)
by the record driver, which writes the pad register at the falling clock edge of that cycle; the chip's first
synchronizer flop samples it at the next rising edge and M shows it two cycles after the bench cycle (tape 2.3, 5.7).
SCL is uio_in[2] (M index 7), SDA is uio_in[3] (M index 8), as in the model run of this demonstration
(test/predefect/predefect.py SCL_PAD, SDA_PAD); the LISTEN pin is ui_in[4] (M index 4).
Refusals: 'B7REC REFUSED why="..."', exit 2, nothing written."""
import argparse
import gzip
import hashlib
import json
import os
import re
import sys

sys.dont_write_bytecode = True     # no cache under the tree a tool is started from (after B9, ruling Q4)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
REGISTRY = os.path.join(ROOT, "docs", "plans", "w7-a3", "registry.txt")
PERIOD = 25                       # ns: 40 MHz, the one clock of this stage
CFG0 = 0x010D                     # TRACE_EN, W = 4, k_trace 1, P_STREAM 12 (test/rec/specs.py CFG0_R1)
OSEL_A, OSEL_B = 0x460F, 0x0272   # uo_out[0] FRAME, uo_out[1..4] TRACE[0..3] (test/rec/specs.py)
PADS = {"frame_pads": [0], "trace_pads": {"0": [1], "1": [2], "2": [3], "3": [4]}}
UI_RESET, UIO_RESET = 0x50, 0x0C  # CS_n idle and LISTEN pin 1 (host_if appendix A.13.1 step 2); SCL, SDA released
SCL_BIT, SDA_BIT = 2, 3           # uio_in
M_LISTEN, M_SCL, M_SDA = 1 << 4, 1 << 7, 1 << 8
TAIL = 800                        # cycles recorded after the last bus change
SOURCE = "w11-ditto-b7"


class Refuse(Exception):
    pass


def events(stim):
    """[[dt, 'uio', bit, level], ...] sorted: the bus changes on the cycle grid (dt from stimulus time 0)"""
    if stim.get("period_ns") != PERIOD:
        raise Refuse("period_ns %r: this stage records at %d ns only" % (stim.get("period_ns"), PERIOD))
    off = stim.get("offset_ns")
    if not isinstance(off, int) or off < 0:
        raise Refuse("offset_ns %r is not a non-negative whole number of ns" % (off,))
    ev = []
    for line, bit in (("scl", SCL_BIT), ("sda", SDA_BIT)):
        ch = stim.get(line)
        if not ch or list(ch[0]) != [0, 1]:
            raise Refuse("%s does not start released ([0, 1]): %r" % (line, ch[:1] if ch else ch))
        last_t, last_v, last_c = 0, 1, None
        for t, v in ch[1:]:
            if not isinstance(t, int) or v not in (0, 1):
                raise Refuse("%s: entry [%r, %r] is not [whole ns, 0|1]" % (line, t, v))
            if t <= last_t:
                raise Refuse("%s: times do not increase at %d ns" % (line, t))
            if v == last_v:
                raise Refuse("%s: the entry at %d ns changes nothing" % (line, t))
            c = (t + off) // PERIOD
            if c == last_c:
                raise Refuse("%s: two changes in one clock cycle (%d ns): the cycle grid cannot hold this stimulus" % (line, t))
            ev.append([c, "uio", bit, v])
            last_t, last_v, last_c = t, v, c
    return sorted(ev)


def spec(name, stim, idle, session=None):
    """session (stage 2, b7session.py): the frames that load the SHADOW build, configure and start core0, sent
    after the recorder set-up, and the latch read after the transfer; None: the passive recording of stage 1"""
    ev = events(stim)
    steps = [
        {"op": "reset", "cycles": 8, "ui": UI_RESET, "uio": UIO_RESET},
        {"op": "nop_until_ready", "max": 40, "gap": 32},
        {"op": "frame", "kind": "reccfg", "args": [CFG0, 0], "label": "RECCFG", "mark": "reccfg"},
        {"op": "frame", "kind": "wcfg", "args": [3, 0x00, [OSEL_A, OSEL_B]], "label": "map", "mark": "map"},
        {"op": "read", "ra": 0x38, "n": 2, "save": "id"},
        {"op": "frame", "kind": "hifclr", "args": [0x9F], "label": "HIFCLR"}]
    steps += [dict(x) for x in session["steps"]] if session else []
    steps += [
        {"op": "idle", "cycles": idle},
        {"op": "mark_cycle", "name": "bus_base"},
        {"op": "events", "anchor": "now", "list": ev},
        {"op": "idle", "cycles": TAIL},
        {"op": "frame", "kind": "recclose", "label": "RECCLOSE", "mark": "recclose"},
        {"op": "poll", "ra": 0x42, "mask": 0x0F, "value": 0x0A, "max": 400, "gap": 64, "save": "rec_stat_end",
         "label": "REC_STAT until STATE 2 and CHAIN_EMPTY"}]
    steps += [dict(x) for x in session["after"]] if session else []       # the reads of the result, after the tape is closed
    steps += [{"op": "idle", "cycles": 20}]
    last = ev[-1][0] if ev else 0
    return dict(PADS, name=name, mode="STREAM", period_ns=PERIOD, W=4, k_trace=1, cfg0=CFG0, cfg1=0, source=SOURCE,
                kind="b7-shadow" if session else "b7-passive", stimulus={"kind": stim.get("kind"), "offset_ns": stim["offset_ns"],
                                             "changes": len(ev), "last_change_cycle": last},
                max_cycles=2400 + idle + last + TAIL + 6000 + (session["end"] + 2000 if session else 0), steps=steps)


def sha256_json(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()     # test/rec/provenance.py sha256_json


def cmd_spec(a):
    stim = json.load(open(a.stim))
    s = spec(a.name, stim, a.idle, session=json.load(open(a.session)) if a.session else None)
    with open(a.out, "w") as f:
        json.dump(s, f, indent=1, sort_keys=True)
    with open(a.out + ".reg", "w") as f:
        f.write("%s %s %s\n" % (a.name, sha256_json(s), SOURCE))
    print("B7REC SPEC name=%s idle=%d changes=%d last_change_cycle=%d max_cycles=%d sha256=%s"
          % (a.name, a.idle, s["stimulus"]["changes"], s["stimulus"]["last_change_cycle"], s["max_cycles"], sha256_json(s)))
    return 0


def cmd_idle(a):
    mark = json.load(open(a.result))["marks"]["bus_base"]
    n = a.base - 1 - (mark - a.probe_idle)
    if n < 0:
        raise Refuse("the recorder set-up ends in bench cycle %d, after the base %d" % (mark - a.probe_idle, a.base))
    print("B7REC IDLE %d" % n)
    return 0


def registry_ids():
    return [int(l.split()[0], 16) for l in open(REGISTRY) if l.strip() and not l.startswith("#")]


def expected_pins(stim, base, r):
    """the (tape cycle, M) records the tape must hold: M(R) = 0; the pads held from reset show in R+2 (tape 5.10);
    then every bus change two cycles after its bench cycle"""
    m = M_LISTEN | M_SCL | M_SDA
    pins = [(0, 0), (2, m)]
    for dt, _port, bit, v in events(stim):
        mb = M_SCL if bit == SCL_BIT else M_SDA
        m = (m | mb) if v else (m & ~mb)
        c = base + dt + 2 - r
        if pins[-1][0] == c:
            pins[-1] = (c, m)
        else:
            pins.append((c, m))
    return pins


def cmd_check(a):
    sys.path.insert(0, os.path.join(ROOT, "test", "rec"))
    import tapedec
    res = []

    def chk(name, ok, text):
        res.append(bool(ok))
        print("B7REC %s %s: %s" % ("ok" if ok else "wrong", name, text))
        return bool(ok)

    d = a.record.rstrip("/")
    stim = json.load(open(a.stim))
    prov = json.load(open(os.path.join(d, "provenance.json")))
    words = [int(x, 16) for x in open(os.path.join(d, "tape.words")).read().split()]
    tapes = tapedec.decode(words)
    t = tapes[0]
    r = prov["cycles"]["R_sim"]
    chk("record", str(prov.get("verdict", "")).startswith("RECVERDICT PASS"), "the bench's own verdict: %s" % str(prov.get("verdict"))[:150])
    chk("tape", len(tapes) == 1 and t.kind == "STREAM" and t.e is not None and not t.overflow and not t.truncated and t.partial == 0,
        "one STREAM tape, closed by RECCLOSE, no OVERFLOW: %d words, cycles [0, %s), %d scheduled checkpoints and the forced one"
        % (len(words), t.e, len(t.cps)))
    ids = registry_ids()
    chk("design-id", t.design_id in ids and prov.get("design_id") == t.design_id,
        "design ID of the tape 0x%08X; registry %s" % (t.design_id or 0, ", ".join("0x%08X" % i for i in ids)))
    lt = prov.get("config", {}).get("listen_pin")
    chk("listen", lt == "ui_in[4] held 1", "LISTEN pin in the bench's pin log: %r (wanted: held 1 in every cycle)" % (lt,))
    want = expected_pins(stim, a.base, r)
    got = [(c, m) for c, m in t.pins]
    diff = next((i for i in range(max(len(want), len(got))) if i >= len(want) or i >= len(got) or want[i] != got[i]), None)
    fmt = lambda p: "none" if p is None else "cycle %d M 0x%04X" % p      # noqa: E731
    chk("pins", diff is None,
        "pin records: %d in the tape, %d expected from the stimulus (R = bench cycle %d, base %d)%s"
        % (len(got), len(want), r, a.base, "" if diff is None else "; first difference at record %d: tape %s, expected %s"
           % (diff, fmt(got[diff] if diff < len(got) else None), fmt(want[diff] if diff < len(want) else None))))
    vals = set()
    for line in gzip.open(os.path.join(d, "refpads.txt.gz"), "rt"):
        f = line.split("#")[0].split()
        if len(f) == 2 and f[0].isdigit():
            vals.add("%06X" % int(f[1], 16))
    if a.ops:
        # stage 2: the on-chip SHADOW session. The tape holds the operations of the script in its cycles and no other
        ops_want = []
        for line in open(a.ops):
            f = line.split("#")[0].split()
            if f and f[0] == "op":
                ops_want.append((int(f[1], 0), (int(f[2], 0), int(f[3], 0), int(f[4], 0))))
        ops = [(c, tuple(o)) for c, o in t.ops]
        k = next((i for i in range(max(len(ops), len(ops_want))) if i >= len(ops) or i >= len(ops_want) or ops[i] != ops_want[i]), None)
        fo = lambda x: "none" if x is None else "cycle %d: %d.%03X.%04X" % ((x[0],) + x[1])      # noqa: E731
        chk("ops", k is None,
            "host operations: %d in the tape, %d in the session script %s%s"
            % (len(ops), len(ops_want), os.path.basename(a.ops), "" if k is None else "; first difference at operation %d: tape %s, script %s"
               % (k, fo(ops[k] if k < len(ops) else None), fo(ops_want[k] if k < len(ops_want) else None))))
        drv = sorted(v for v in vals if int(v, 16) >> 15 or int(v, 16) & 0x7F)
        chk("no-drive", not drv,
            "the chip drove no pad in the Verilog run: uio_oe 0 and uo_out[6:0] (without the trace port) 0 in every cycle%s; pad values seen "
            "(uio_oe, uio_out, uo_out): %s" % ("" if not drv else " EXCEPT in the values " + ",".join(drv), ",".join(sorted(vals))))
    else:
        ops_want = [(1, 0x300, OSEL_A), (1, 0x301, OSEL_B)]
        ops = [tuple(o) for _c, o in t.ops]
        chk("ops", ops == ops_want,
            "host operations in the tape: %s (wanted only the two trace-port map writes: no program, no core control)"
            % ", ".join("cycle %d: %d.%03X.%04X" % ((c,) + tuple(o)) for c, o in t.ops))
        chk("passive", vals == {"000000"},
            "pads the chip drives (uo_out[6:0] without the trace port, uio_out, uio_oe) in the Verilog run: values seen %s" % ",".join(sorted(vals)))
    mark = json.load(open(os.path.join(d, "result.json")))["marks"].get("bus_base")
    chk("base", mark == a.base - 1, "the driver was in bench cycle %s when it took the stimulus (wanted %d: time 0 in cycle %d)" % (mark, a.base - 1, a.base))
    last = want[-1][0]
    chk("end", t.e is not None and t.e > last + 100, "the tape ends in cycle %s, the last bus change is in cycle %d" % (t.e, last))
    if a.r1:
        lines = [l for l in open(a.r1).read().splitlines() if l.startswith("R1REPLAY RESULT")]
        line = lines[-1] if lines else ""
        m = re.search(r" cycles=(\d+) checkpoints=(\d+)/(\d+) padcycles=(\d+) padmismatch=(\d+) ", line)
        ok = (line.startswith("R1REPLAY RESULT PASS ") and m is not None and m.group(2) == m.group(3) and int(m.group(3)) == len(t.cps) + 1
              and m.group(5) == "0" and int(m.group(1)) == t.e and int(m.group(4)) == t.e)
        chk("r1", ok, "replay on the Hardcaml source: %s" % (line[:260] or "no R1REPLAY RESULT line"))
    wrong = res.count(False)
    print("B7REC SUMMARY record=%s checks=%d ok=%d wrong=%d verdict=%s"
          % (os.path.basename(d), len(res), len(res) - wrong, wrong, "PASS" if wrong == 0 else "FAIL"))
    return 0 if wrong == 0 else 1


def main(argv):
    ap = argparse.ArgumentParser(prog="b7rec.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("spec")
    p.add_argument("stim")
    p.add_argument("--name", required=True)
    p.add_argument("--idle", type=int, required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--session", help="stage 2: NAME.session.json of b7session.py")
    p = sub.add_parser("idle")
    p.add_argument("result")
    p.add_argument("--base", type=int, required=True)
    p.add_argument("--probe-idle", type=int, required=True)
    p = sub.add_parser("check")
    p.add_argument("record")
    p.add_argument("stim")
    p.add_argument("--base", type=int, required=True)
    p.add_argument("--r1")
    p.add_argument("--ops", help="stage 2: the session's operations script (b7session.py); the record is an on-chip SHADOW run")
    a = ap.parse_args(argv)
    try:
        return {"spec": cmd_spec, "idle": cmd_idle, "check": cmd_check}[a.cmd](a)
    except Refuse as e:
        print('B7REC REFUSED why="%s"' % e)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

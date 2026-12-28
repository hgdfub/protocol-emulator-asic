#!/usr/bin/env python3
"""W11-JUDGE-D1 judge of both protocols (docs/plans/w11/judge-d1/PROFILE.md 2.7, 3.7): one bench run -> verdict.json
and one 'GC run=...' line. Called through em_judge.py and t55_judge.py. Standard library plus test/judges/vcd1.py,
test/host/adapter.py and the third-party decoders sigrok-cli 0.7.2 / libsigrokdecode 0.5.3 `em4305` and `t55xx`
(test/ledger.yaml id td-d1-sigrok-em4305-t55xx).

Columns (PASS or FAIL with findings; verdict PASS iff none FAIL):
  rc    harness: run complete, the bench monitor done and its record of COIL (edges, first rise, stops, taken from
        the pad during the simulation) equal to the dump's within one clock cycle, the dump readable, the plan's
        tx_format well formed and the pushed words = the row's commands through it
  sig   third party: sigrok em4305 / t55xx with the options of PROFILE 2.5 / 3.5 on COIL (cut at its first rise):
        the annotation texts in the decoder's order = the spec module's sig_texts for the row. Not run for a row
        with --sig no (PASS, reported as sig=na)
  seq   spec-derived: the monitor's own decode = the row's commands, bit for bit; no stop outside a command; the
        field on at the end; every command's words taken by the TX FIFO
  tim   spec-derived: the data-sheet windows (em_bus E1-E6, t55_bus T1-T5)
  set   project rule: the row's timing values +- 0.5 period
  car   C1, C2 (d1mon) and C3: COIL 0 at edge 0, the field on after START and before the first command's push
  drv   every other output pad quiet (uo_out[0-3,5,6] = 0, every uio_oe = 0)
  rx    no RX word (the role has no reply path)
  hyg   FLAGS ILL / OVERRUN, CHIP_STAT OP_REJ, HIF_ERR, pad monitor
usage: em_judge.py | t55_judge.py --dir RUNDIR --row 'ROW LINE' [--want W] [--no-sigrok]"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, HERE)
for _d in ("test/judges", "test/host", "test/proto_model"):
    sys.path.insert(1, os.path.join(REPO, _d))
import d1util as du  # noqa: E402
import d1mon as mon  # noqa: E402
import em_spec  # noqa: E402
import em_bus  # noqa: E402
import t55_spec  # noqa: E402
import t55_bus  # noqa: E402

COLS = ("rc", "sig", "seq", "tim", "set", "car", "drv", "rx", "hyg")
SPEC = {"em4305": em_spec, "t55xx": t55_spec}
BUS = {"em4305": em_bus, "t55xx": t55_bus}
QUIET_UO = (0, 1, 2, 3, 5, 6)
LINE = re.compile(r"(\d+)-(\d+) (?:em4305|t55xx)-1: (.*)")


def sig_start(ch):
    """the judge VCD for sigrok starts at COIL's first rise (both decoders take the first edge of a file that comes
    later than a gap for a gap: SRD em L359-L364, SRD t55 L295-L300); 0 if COIL never rises"""
    return next((t for t, v in ch[1:] if v == 1), 0)


def sig_parse(lines):
    out = []
    for line in lines:
        m = LINE.fullmatch(line.strip())
        if not m:
            raise RuntimeError(f"unexpected sigrok line: {line!r}")
        out.append(m.group(3))
    return out


def sig_run(proto, pw, d, row):
    """the decoder's annotation texts on COIL, in its order"""
    ch = pw.changes(mon.COIL)
    p = os.path.join(d, f"sig-{proto}.vcd")
    with open(p, "w") as f:
        f.write(du.vcd_text({"coil": ch}, pw.end_time, sig_start(ch)))
    try:
        return sig_parse(du.sigrok_lines(p, SPEC[proto].sig_pd(row)))
    finally:
        os.remove(p)


def sig_texts_or_error(proto, pw, d, row, run=None):
    """the decoder's texts, or, when its run fails (sigrok-cli error, a line that is no annotation), one text that
    says so: column sig is then red with the reason and the other columns are still judged"""
    try:
        return (run or sig_run)(proto, pw, d, row)
    except Exception as e:  # noqa: BLE001 - a decoder that cannot run is a red sig column, never a pass
        return [f"sigrok failed: {type(e).__name__}: {e}"[:400]]


def sig_expected(proto, row, pw):
    """what the decoder prints for the row (the spec module's sig_texts). T55xx: one position depends on a measured
    time (t55_spec.sig_texts_bits, 'tight'), taken from the monitor's measurement of the wave"""
    if proto == "em4305":
        return em_spec.sig_texts(row)
    T = row["per"] * du.CLK_NS
    cmds = t55_bus.parse(mon.measure(pw.changes(mon.COIL), pw.end_time, T), T)
    return t55_spec.sig_texts(row, tuple(k for k, c in enumerate(cmds) if c["tight"]))


def _diff(name, texts, want):
    if texts == want:
        return []
    k = next((i for i in range(min(len(texts), len(want))) if texts[i] != want[i]), min(len(texts), len(want)))
    return [f"sigrok {name} on COIL differs at text {k}: got {texts[k] if k < len(texts) else '(end)'!r}, "
            f"expected {want[k] if k < len(want) else '(end)'!r} ({len(texts)} texts, {len(want)} expected)"]


def judge(proto, pw, row, result, plan, texts):
    """texts: the decoder's texts (sig_run), or None when sigrok was not run"""
    sp, bus = SPEC[proto], BUS[proto]
    T = row["per"] * du.CLK_NS
    ch = pw.changes(mon.COIL)
    m = mon.measure(ch, pw.end_time, T)
    bc = bus.check(m, row)
    info = bc["info"]
    cols = {"seq": list(bc["seq"]), "tim": bc["tim"], "set": bc["set"]}
    # rc
    rc = du.run_findings(result)
    rc += mon.live_findings((result.get("peer") or {}).get("mon"), m, ch)
    fmt = (plan or {}).get("tx_format")
    bad = du.fmt_findings(fmt, sp.FIELDS, sp.SRCS)
    if bad:
        rc.append(f"plan: tx_format: {bad[0]}")
    else:
        want = [sp.tx_words(fmt, row, c) for c in row["cmds"]]
        if result.get("tx_words") != want:
            rc.append(f"the bench pushed {result.get('tx_words')}, the row's commands through tx_format are {want}")
        info["words"] = [len(w) for w in want]
    hint = sp.host_parity(fmt, row) if proto == "em4305" and not bad else []
    info["par"] = "host" if du.fmt_src(fmt) != "raw" else "chip?" if hint else "chip"
    if hint:
        info["par_hint"] = hint            # the label only: no column reads it (PROFILE 2.4, 5)
    cols["rc"] = rc
    # seq: a run the bench ended early (no field at the first push time) is never a pass
    if result.get("ended_early"):
        cols["seq"].append(f"the run was ended early by the bench: {result['ended_early']}")
    # seq: words the TX FIFO did not take
    for k, n in result.get("short") or []:
        cols["seq"].append(f"command {k + 1}: {n} of its TX FIFO words were not taken within "
                           f"{du.PUSH_PATIENCE} periods")
    # sig
    if not row["sig"]:
        cols["sig"], info["sig"] = [], "na"
    elif texts is None:
        cols["sig"], info["sig"] = ["sigrok not run"], "not run"
    else:
        cols["sig"] = _diff(proto, texts, sig_expected(proto, row, pw))
        info["sig"] = "FAIL" if cols["sig"] else "ok"
        info["sig_texts"] = len(texts)
    # car
    car = list(m["car"])
    s_r = result.get("s_r")
    if m["level0"] != 0:
        car.append("C3: COIL is 1 at edge 0")
    if m["on_at"] is not None and isinstance(s_r, int):
        t_push = (s_r + du.FIRST_START_CYCLES + (sp.pu(row["per"]) + du.FIRST_PUSH) * row["per"]) * du.CLK_NS
        if m["on_at"] < s_r * du.CLK_NS:
            car.append(f"C3: COIL is 1 at {m['on_at']} ns, before START ({s_r * du.CLK_NS} ns)")
        elif m["on_at"] >= t_push:
            car.append(f"C3: the field comes on at {m['on_at']} ns, not before the first command's words are "
                       f"pushed ({t_push} ns)")
    cols["car"] = car
    info["half_ns"], info["rr_ns"], info["on_at"] = m["half_ns"], m["rr_ns"], m["on_at"]
    cols["drv"] = du.quiet_findings(pw, range(8), QUIET_UO)
    rx = []
    if result.get("pops"):
        rx.append(f"{len(result['pops'])} RX words popped ({[hex(w) for w in result['pops'][:4]]}): the role has none")
    if (result.get("counts") or {}).get("rx_avail"):
        rx.append(f"rx_avail = {result['counts']['rx_avail']} at the end")
    cols["rx"] = rx
    cols["hyg"] = du.hyg_findings(result)
    return du.cols_out(cols, COLS), info


def main(proto, argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--row", required=True)
    ap.add_argument("--want", default=None)
    ap.add_argument("--no-sigrok", action="store_true", help="offline only: column sig is reported as not run (FAIL)")
    a = ap.parse_args(argv)
    row = SPEC[proto].parse_row(a.row)
    want = a.want or row["want"]
    d = a.dir
    info, cols = {}, None
    try:
        result = json.load(open(os.path.join(d, "result.json")))
    except Exception as e:  # noqa: BLE001 - the run left no result: rc FAIL
        result = None
        cols = {c: ("PASS", []) for c in COLS}
        cols["rc"] = ("FAIL", [f"result.json: {type(e).__name__}: {e}"])
    if result is not None:
        try:
            import adapter
            plan = json.load(open(os.path.join(d, "plan.json")))
            pw, pinfo = adapter.pad_wave(du.read_dump(d))
            with open(os.path.join(d, "judge.vcd"), "w") as f:
                f.write(du.vcd_text({"coil": pw.changes(mon.COIL)}, pw.end_time))
            texts = None if a.no_sigrok or not row["sig"] else sig_texts_or_error(proto, pw, d, row)
            if texts is not None:
                du.write_json(os.path.join(d, "sigrok.json"), {"pd": SPEC[proto].sig_pd(row), "texts": texts})
            cols, info = judge(proto, pw, row, result, plan, texts)
            info["origin_ps"] = pinfo.get("origin_ps")
        except Exception as e:  # noqa: BLE001 - a judge that cannot run is a FAIL of the run, never a pass
            import traceback
            cols = {c: ("PASS", []) for c in COLS}
            cols["rc"] = ("FAIL", [f"judge: {type(e).__name__}: {e}", traceback.format_exc()[-1500:]])
    v, ok, fails = du.verdict(cols, want)
    out = {"run": row["key"], "proto": proto, "row": row["line"], "verdict": v, "want": want, "as_wanted": ok,
           "fails": fails, "judges": cols, "info": info}
    du.write_json(os.path.join(d, "verdict.json"), out)
    first = next((cols[c][1][0] for c in fails), "")

    def rng(k):
        x = info.get(k)
        return f"{x[0]}..{x[1]}" if x else "-"
    if proto == "em4305":
        meas = f"par={info.get('par')} ffs={rng('ffs')} r={rng('r')} stop={rng('stop')}"
    else:
        meas = f"sgap={rng('sgap')} wgap={rng('wgap')} d0={rng('d0')} d1={rng('d1')}"
    print(f"GC run={row['key']} proto={proto} verdict={v} want={want} as_wanted={'yes' if ok else 'NO'} "
          f"fails={','.join(fails) or '-'} cmds={info.get('cmds')}/{info.get('expected')} sig={info.get('sig')} "
          f"{meas} pause={','.join(info.get('pause') or []) or '-'} pu={info.get('pu', '-')} "
          f"half_ns={rng('half_ns')}" + (f" first={first[:200]}" if first else ""))
    return 0 if ok else 1

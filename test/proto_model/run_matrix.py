#!/usr/bin/env python3
"""Run the UART cases W-01..W-08 of the WP8b matrix on the reference model and judge every run (W3 WP8b step B7;
sub-plan docs/plans/2026-11-15-w3-wp8b-subplan.md section 3 and the section 7 rulings; template
test/usb_model/run_matrix.py). Cases, host configuration and scripts: uartcases.py.

usage: run_matrix.py --tx-fw FILE.s --rx-fw FILE.s --out DIR [--cases W-01,W-04] [--select REGEX]
                     [--mut KEY[,KEY]] [--stim-cache DIR]
Needs (from the repository root, image protoemu-judge:w3): _build/default/tools/asm/pasm.exe and
_build/default/tools/modelrun/modelrun_cli.exe (or $PASM, $MODELRUN), sigrok-cli, cocotb + iverilog (receive
stimulus; cached in --stim-cache, default DIR/stim), python3. Prints the table; writes DIR/summary.txt,
DIR/findings.txt, DIR/results.json and per run DIR/runs/<run>/ (script, pad VCD, judge view, cfg, sigrok TSVs,
state, POP log). Exit 0 iff every run's verdict is PASS. --mut applies configuration mutants of uartcases.host_config
to every selected run (mutants_uart.py).

Verdict of a run: PASS iff the set of FAIL judges equals the case's expected set (empty, except the red codes of
W-02c, where exactly N1 must be red). Table: P = PASS, FAIL, - = n/a, x = not judged (the model run failed).

Judges (columns):
  run hygiene (sub-plan section 3 "运行卫生", every run):
    rc   modelrun exit 0
    ill  core 0 not trapped (export ILL = 0)
    rej  no OP_REJ note (no OP of these runs may be rejected)
    mw   no model warning note, except exactly the two per-use reports of isa 5.10.6 ("every INBC", "a JMP in a
         timeout slot (informational)"; ruling Q7, matched on the exact text of model.ml:632 / :628); their
         counts are printed per run and kept in results.json (info.per_use)
    od   no open-drain push-pull note
  every run:
    v1   check 1: the judge view (views.judge_view, uart_tx = uo_out[4], uart_rx = ui_in[3]) is valid input
         (vcd1.validate_view with the run's cfg: contract C2/C6)
    c6   check 6: pin toggle rate on the pad view (pads.toggle_violations; events from the script, views.events)
    n9d  N9 (d): the judge view's outer side is the test-bench stimulus, no v_* wire
  transmit runs (R1):
    s0   sigrok uart 0.5.3 on uart_tx at the nominal baud (data_bits = n, parity, stop_bits 1.0 (default),
         lsb-first) + check 9 (annot.compare_text, payload class tx-data): the characters as pushed, zero warnings
    sp   the same at the +2 % judge, sm at the -2 % judge (ruling Q2): sigrok baudrate =
         uartcases.decoder_baud(baud, +-1), the integer rate nearest the isa 10.5 integer-ns bit time that keeps
         2.00 % <= |delta| <= 2.25 %
    7c   check 7's rule on the cfg's decode_bit_ns (uart_dev.decode_bit_findings): the asserted judge deviation
    n1   N1 (W-02, W-02c): the continuous segment from the first start edge to the run end
    n2   N2 on every 2-stop-bit run (n/a with 1 stop bit)
    n8   N8 (W-03): the segment from the first start edge to the run end, claimed class from isa 10.7.3
  receive runs (R2):
    c7   check 7 per stimulus segment (uart_dev.segment_findings; ruling 7w-1: break and short-low frames skipped)
    n9a  N9 (a): sigrok decodes the stimulus as sent, per segment at its bit time; error frames carry their isa 7.9
         annotations. EX2 (W4; owner ruling 2026-11-19, form (ii); docs/plans/w4-ex2/pregate/CONTRACT.md; rx_n9a):
         ex2.select is evaluated for every frame on the judge view's uart_rx with the run's NCO (uartcases.ex2_chip);
         a selected frame is judged by the entry's clause (b) (n9.ex2_clause_b_findings) and sigrok's missing Break
         is recorded in info.n9a_recorded, not counted; a short_low frame that is not selected is a counted finding;
         per frame the selection and its margins are in info.ex2
    n3   N3: the RX words (POP log, then the words left in the RX FIFO) against the C7 frames of the stimulus
    n8   N8 (W-08)
    ov   W-07: OVERRUN = 1 at the end (the "host never reads" case)
  ruling Q14 rows:
    pre  W-03b: the case's own precondition on the line it made: two idle gaps of >= 4 bit times on uart_tx
         between bursts (uartline.frame_starts; idle = next start - (start + frame bits * T)); n/a elsewhere
    n9a  W-06b: sigrok's rows of the author-written glitch (from the glitch to the next C7 frame,
         n9.split_glitch_rows) are recorded in info.n9a_recorded, not judged; the good frames are judged as above
"""
import argparse
import json
import pathlib
import re
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "test" / "judges"))
import annot  # noqa: E402
import ex2  # noqa: E402
import n1_uart_tx_period as n1  # noqa: E402
import n2_uart_stop2 as n2  # noqa: E402
import n3_uart_rx_words as n3  # noqa: E402
import n8_uart_rate as n8  # noqa: E402
import n9  # noqa: E402
import pads  # noqa: E402
import pm  # noqa: E402
import uart_dev  # noqa: E402
import uartcases as uc  # noqa: E402
import uartline  # noqa: E402
import vcd1  # noqa: E402
import views  # noqa: E402

JUDGES = ["rc", "ill", "rej", "mw", "od", "v1", "c6", "n9d", "s0", "sp", "sm", "7c", "n1", "n2", "n8", "c7", "n9a",
          "n3", "ov", "pre"]
IDLE_MIN_BITS = 4                # W-03b: "the TX FIFO empty for at least 4 bit times" (ruling Q14)
SIG_CLASSES = ("data", "parity-err", "warnings", "break")


def verdict(f, applicable=True):
    if not applicable:
        return ("n/a", [])
    return ("FAIL" if f else "PASS", list(f))


def sigrok_rows(vcd_path, side, baud_int, n, parity):
    """sigrok-cli uart 0.5.3 on line uart_<side> (tx or rx) of a judge view: [(start_ns, end_ns, class, text)]."""
    chan = "uart_tx" if side == "tx" else "uart_rx"
    pd = f"uart:{side}={chan}:baudrate={int(baud_int)}:data_bits={n}:parity={parity}"
    rows = []
    for c in SIG_CLASSES:
        cls = f"{side}-{c}"
        p = subprocess.run(["sigrok-cli", "-I", "vcd", "-i", str(vcd_path), "-P", pd, "-A", f"uart={cls}",
                            "--protocol-decoder-samplenum"], capture_output=True, text=True)
        if p.returncode != 0 or p.stderr.strip():
            raise RuntimeError(f"sigrok-cli {cls}: rc={p.returncode} {p.stderr.strip()}")
        for line in p.stdout.splitlines():
            m = re.fullmatch(r"(\d+)-(\d+) uart-1: (.*)", line.strip())
            if not m:
                raise RuntimeError(f"unexpected sigrok line {line!r}")
            rows.append((int(m.group(1)), int(m.group(2)), cls, m.group(3)))
    return sorted(rows)


def tsv(rows):
    return "start_ns\tend_ns\tdecoder\tclass\ttext\n" + "".join(f"{a}\t{b}\tuart\t{c}\t{t}\n" for a, b, c, t in rows)


# Ruling Q7 (sub-plan section 7): the two per-use reports of isa 5.10.6 (isa:4235, :4248) are not hygiene failures;
# matched on the model's exact text (model/src/model.ml:632, :628), after "cycle C: model: coreK: ".
PER_USE = {"every INBC": re.compile(r"every INBC is reported: it consumes a pending tick \(isa 5\.10\.6\)"),
           "JMP in a timeout slot": re.compile(r"JMP in a timeout slot: the timeout path pays (\d+) cycle "
                                               r"\(J = \1; isa 5\.10\.6\)")}
_MODEL_NOTE = re.compile(r"cycle \d+: model: core[0-2]: (.*)")


def per_use_kind(note):
    m = _MODEL_NOTE.fullmatch(note)
    if not m:
        return None
    for k, rx in PER_USE.items():
        if rx.fullmatch(m.group(1)):
            return k
    return None


def per_use_counts(notes):
    out = {k: 0 for k in PER_USE}
    for n in notes:
        k = per_use_kind(n)
        if k:
            out[k] += 1
    return out


def notes_split(notes):
    """-> (OP_REJ notes, model notes that fail hygiene, od push-pull notes); the isa 5.10.6 per-use reports are in
    none of them (per_use_counts reports them)."""
    rej = [n for n in notes if "OP_REJ" in n]
    od = [n for n in notes if "open-drain pad" in n]
    mw = [n for n in notes if n not in rej and n not in od and per_use_kind(n) is None]
    return rej, mw, od


def first_start(changes):
    """The first falling edge after the line has been high (the first start bit)."""
    seen_high = changes[0][1] == 1
    for t, v in changes[1:]:
        if v == 1:
            seen_high = True
        elif seen_high:
            return t
    return None


def write_view(view, path):
    text = views.view_text(view)
    if f"\n#{view.end_time}\n" not in text and not text.rstrip().endswith(f"#{view.end_time}"):
        text += f"#{view.end_time}\n"
    path.write_text(text)
    if vcd1.parse_file(str(path)).end_time != view.end_time:
        raise RuntimeError(f"{path} does not end at {view.end_time} ns")


EX2_KEYS = ("D_ns", "lower_ns", "margin_lower_ns", "break_min", "D_samples", "margin_upper_samples", "reasons")


def ex2_exemption_state(n3_findings):
    """EX2 replacement rule (a) (test/judge-exemptions.yaml EX2, calibration step 3 2026-11-19): the override needs
    N3 green for the whole run. -> None (in force) or the reason it is not, for ex2.judge_segment's exemption_off."""
    if n3_findings:
        return f"N3 red for this run ({len(n3_findings)} finding(s); first: {n3_findings[0]})"
    return None


def rx_n9a(case, stim, line, chip, sigrok_rows, jpath, exemption_off=None):
    """N9 (a) on a receive stimulus, segment by segment, with EX2 (ex2.judge_segment). line: the judge view's uart_rx;
    chip: uartcases.ex2_chip(case, build); sigrok_rows(jpath, baud, n, parity): n9.sigrok_uart_rows in a run;
    exemption_off: ex2_exemption_state(N3's findings), passed to ex2.judge_segment.
    -> (counted findings, recorded lines, sigrok's rows, EX2 info per short_low or selected frame)."""
    fa, recorded, allrows, info = [], [], [], []
    for s in stim["segments"]:
        rows = [r for r in sigrok_rows(jpath, 1e9 / s["bit_ns"], case.n, case.parity)
                if s["start_ns"] <= r[0] < s["end_ns"]]
        allrows += rows
        fr = [f for f in stim["frames"] if s["start_ns"] <= f["start_ns"] < s["end_ns"]]
        gl = [g for g in stim.get("glitches", []) if s["start_ns"] <= g < s["end_ns"]]
        rows, grows = n9.split_glitch_rows(rows, gl, [f["start_ns"] for f in fr])
        for g in gl:
            mine = [r for r in grows if r[0] >= g and not any(g < g2 <= r[0] for g2 in gl)]
            recorded.append(f"glitch at {g} ns: sigrok rows {[(r[0], r[2], r[3]) for r in mine]} (recorded only; "
                            f"ruling Q14: the glitch is not judged by sigrok)")
        # the segment's receiver rule (as uartcases.stimulus found fr): t0 must be one of its frame starts
        f_, rec, sels = ex2.judge_segment(line, fr, rows, chip, case.n, case.parity, start_ns=s["start_ns"],
                                          end_ns=s["end_ns"], bit_ns=s["bit_ns"], exemption_off=exemption_off)
        fa += f_
        recorded += rec
        for f, x in zip(fr, sels):
            if x["selected"] or f.get("kind") == "short_low":
                info.append({"start_ns": f["start_ns"], "kind": f.get("kind"), "sign": s["sign"],
                             "selected": x["selected"], **{k: x[k] for k in EX2_KEYS}})
    return fa, recorded, allrows, info


def run_case(case, builds, out, stim_cache):
    rd = out / "runs" / case.run
    rd.mkdir(parents=True, exist_ok=True)
    work = rd / "work"
    build = builds[case.direction]
    info = {"note": case.note}
    t_wall = time.time()
    if case.direction == "tx":
        lines, meta = uc.tx_plan(case, build, work)
        script = pm.Script(lines, build["dir"])
        stim = None
    else:
        stim = uc.stimulus(case, stim_cache, work)
        lines, pad_ev, meta = uc.rx_plan(case, build, stim, work)
        script = pm.Script(lines, build["dir"]).with_pads(pad_ev)
        if script.dropped:
            raise RuntimeError(f"{case.run}: {script.dropped} stimulus events after the run end")
        info["stim_key"] = stim["key"]
    info.update({k: v for k, v in meta.items()})
    t = time.time()
    run = pm.run_modelrun(script, rd, "model")
    info["model_s"] = round(time.time() - t, 3)
    res = {}
    res["rc"] = verdict([f"modelrun rc={run.rc}: {run.stderr.strip()[-400:]}"] if run.rc != 0 else [])
    if run.rc != 0:
        info["wall_s"] = round(time.time() - t_wall, 3)
        return res, info
    ill = int(run.export.get(f"core{uc.CORE}.ILL", "0x0"), 16)
    res["ill"] = verdict([f"core 0 trapped: ILL = 1, PC {run.export.get(f'core{uc.CORE}.PC')}"] if ill else [])
    rej, mw, od = notes_split(run.notes)
    res["rej"], res["mw"], res["od"] = verdict(rej[:5]), verdict(mw[:5]), verdict(od[:5])
    info["notes"] = run.notes[:20]
    kinds = {}
    for n_ in run.notes:
        k = re.sub(r"^cycle \d+: ", "", n_)
        kinds[k] = kinds.get(k, 0) + 1
    info["note_kinds"] = kinds
    info["per_use"] = per_use_counts(run.notes)
    clk = case.clk
    view = views.judge_view(run.wave, "uart", uc.PINS)
    jpath = rd / "judge.vcd"
    write_view(view, jpath)
    u = {"baud": case.baud, "data_bits": case.n, "parity": case.parity, "stop_bits": case.stop,
         "declared_tolerance_pct": 2.0, "direction": case.direction}
    rx_words = None
    if case.direction == "tx":
        bp, bm = uc.decoder_baud(case.baud, +1), uc.decoder_baud(case.baud, -1)
        u.update({"x_tx_pct": uc.X_TX_PCT[clk], "decode_bit_ns": {"plus": 1e9 / bp, "minus": 1e9 / bm},
                  "fifo_depth": uc.FIFO_DEPTH})
        segs = []
        t0 = first_start(view.changes("uart_tx"))
        if case.seg_kind and t0 is not None:
            segs.append({"line": "uart_tx", "kind": case.seg_kind, "start_ns": int(t0), "end_ns": int(view.end_time),
                         "sign": "0", "bit_ns": 1e9 / case.baud})
        u["segments"] = segs
        if case.n8:
            u["claimed_class"] = case.seg_kind
        info["decoder_baud"] = {"nominal": case.baud, "plus": bp, "minus": bm}
        starts = uartline.frame_starts(view.changes("uart_tx"), case.n, case.parity, 1e9 / case.baud)
        info["frames_on_line"] = len(starts)
        info["first_start_ns"] = t0
        T = 1e9 / case.baud
        fb = uc.frame_bits(case.n, case.parity, case.stop)
        idle = [round((b - a - fb * T) / T, 2) for a, b in zip(starts, starts[1:])]
        info["idle_bits_between_frames"] = [x for x in idle if x > 0.5]
    else:
        kind = case.rx.get("kind", "stimulus")
        u["segments"] = [{"line": "uart_rx", "kind": kind, "start_ns": int(s["start_ns"]), "end_ns": int(s["end_ns"]),
                          "sign": s["sign"], "bit_ns": s["bit_ns"]} for s in stim["segments"]]
        frames = [{k: f[k] for k in ("start_ns", "data", "parity_bit", "stop_bit")} for f in stim["frames"]]
        if case.ov:
            frames = frames[:8] + frames[12:]     # frames 9-12 meet a full RX FIFO (NOSTALL: dropped, isa 2.12)
        u["frames"] = frames
        ov = int(run.export.get(f"core{uc.CORE}.OVERRUN", "0x0"), 16)
        u["overrun"] = ov
        if case.n8:
            u["claimed_class"] = kind
            u["fifo_depth"] = uc.FIFO_DEPTH
        rx_words = [w for _, k, w in run.pops if k == uc.CORE] + run.fifo(uc.CORE, "RXF")
        dec = []
        for w in rx_words:                       # the driver's decoding (fw/host/words.py), recorded
            try:
                d = uc.hw.uart_rx_decode(w, case.n, case.parity)
                dec.append(f"{d['data']:02X}" + "".join(f"/{k}" for k in ("pe", "fe", "brk") if d[k]))
            except ValueError as e:
                dec.append(f"invalid({e})")
        info["rx_decoded"] = dec
        info["pops"] = len(run.pops)
        info["rx_left"] = len(run.fifo(uc.CORE, "RXF"))
        info["overrun"] = ov
        info["frames_sent"] = len(stim["frames"])
    c = views.cfg(clk, "uart", events=views.events(script.text(), clk, run.notes), uart=u, rx_words=rx_words)
    (rd / "cfg.json").write_text(views.dump(c))
    try:
        vcd1.validate_view(vcd1.parse_file(str(jpath)), c)
        res["v1"] = verdict([])
    except vcd1.VcdError as e:
        res["v1"] = verdict([str(e)])
    res["c6"] = verdict([f"{p} cycle {cy}: {g} cycles after the previous edge"
                         for p, cy, g in pads.toggle_violations(run.wave, clk, c["events"], [])][:5])
    res["n9d"] = verdict(n9.outer_side_findings(run.wave, view, uc.PINS))
    if case.direction == "tx":
        exp = list(case.chars)
        for col, b in (("s0", case.baud), ("sp", info["decoder_baud"]["plus"]), ("sm", info["decoder_baud"]["minus"])):
            rows = sigrok_rows(jpath, "tx", b, case.n, case.parity)
            (rd / f"sigrok_{col}.tsv").write_text(tsv(rows))
            res[col] = verdict(annot.compare_text(tsv(rows), exp, ["tx-data"])[:8])
        (rd / "expected.txt").write_text("".join(f"0x{x:03X}\n" for x in exp))
        res["7c"] = verdict(uart_dev.decode_bit_findings(c["uart"]))
        res["n1"] = verdict(n1.findings(view, c) if case.n1 else [], case.n1)
        res["n2"] = verdict(n2.findings(view, c) if case.stop == 2 else [], case.stop == 2)
        res["n8"] = verdict(n8.findings(view, c) if case.n8 else [], case.n8)
        for j in ("c7", "n9a", "n3", "ov"):
            res[j] = verdict([], False)
        if case.cid == "W-03b":
            long_ = [x for x in info["idle_bits_between_frames"] if x >= IDLE_MIN_BITS]
            res["pre"] = verdict([] if len(long_) == 2 else
                                 [f"idle gaps on uart_tx (bits): {info['idle_bits_between_frames']}; the case needs two "
                                  f">= {IDLE_MIN_BITS}"])
        else:
            res["pre"] = verdict([], False)
    else:
        res["c7"] = verdict(uart_dev.segment_findings(view.changes("uart_rx"), c["uart"]))
        n3_f = n3.findings(c)
        info["ex2_exemption"] = ex2_exemption_state(n3_f)          # EX2 rule (a): N3 green for the run
        fa, recorded, allrows, info["ex2"] = rx_n9a(case, stim, view.changes("uart_rx"), uc.ex2_chip(case, build),
                                                    n9.sigrok_uart_rows, jpath, exemption_off=info["ex2_exemption"])
        (rd / "sigrok_stim.tsv").write_text(tsv(allrows))
        res["n9a"] = verdict(fa[:8])
        info["n9a_recorded"] = recorded
        res["n3"] = verdict(n3_f[:8])
        res["n8"] = verdict(n8.findings(view, c) if case.n8 else [], case.n8)
        res["ov"] = verdict([] if u["overrun"] == 1 else ["OVERRUN = 0 at the end; W-07 expects 1"], case.ov)
        for j in ("s0", "sp", "sm", "7c", "n1", "n2", "pre"):
            res[j] = verdict([], False)
    info["wall_s"] = round(time.time() - t_wall, 3)
    return res, info


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--tx-fw", required=True)
    ap.add_argument("--rx-fw", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--cases", default="")
    ap.add_argument("--select", default="")
    ap.add_argument("--mut", default="")
    ap.add_argument("--stim-cache", default="")
    ap.add_argument("--expect-all-red", action="store_true",
                    help="red firmware (stub): exit 0 iff every selected run's verdict is FAIL")
    a = ap.parse_args(argv)
    out = pathlib.Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    stim_cache = pathlib.Path(a.stim_cache).resolve() if a.stim_cache else out / "stim"
    bad = uc.nco_selfcheck()
    if bad:
        print("NCO table self-check FAILED:\n" + "\n".join(bad))
        return 2
    builds = {"tx": uc.assemble(a.tx_fw, out, "uart_tx"), "rx": uc.assemble(a.rx_fw, out, "uart_rx")}
    for d, b in builds.items():
        print(f"firmware {d}: {b['fw']}: {b['count']['total_words']} words (pasm count row: "
              f"{json.dumps(b['count'], separators=(',', ':'))})" + (f"; pasm warnings: {b['warnings']}" if b["warnings"] else ""))
    want = set(a.cases.split(",")) if a.cases else None
    sel = re.compile(a.select) if a.select else None
    mut = {k: True for k in a.mut.split(",") if k}
    results, t_all = [], time.time()
    for case in uc.all_cases():
        if (want and case.cid not in want) or (sel and not sel.search(case.run)):
            continue
        case.mut = dict(mut)
        try:
            res, info = run_case(case, builds, out, stim_cache)
        except Exception as e:      # a harness failure is reported as such, never as a pass
            import traceback
            res, info = {"rc": ("FAIL", [f"harness error: {type(e).__name__}: {e}"])}, {"traceback": traceback.format_exc()}
            print(f"  HARNESS ERROR in {case.run}:\n" + info["traceback"], flush=True)
        results.append({"run": case.run, "case": case.cid, "direction": case.direction, "judges": res, "info": info,
                        "expect_fail": sorted(case.expect_fail)})
        fails = sorted(j for j, v in res.items() if v[0] == "FAIL")
        ok = set(fails) == set(case.expect_fail) and "rc" in res and (res["rc"][0] == "PASS")
        results[-1]["pass"] = "PASS" if ok else "FAIL"
        pu = info.get("per_use") or {}
        print(f"  {case.run:34} {results[-1]['pass']}  fail={','.join(fails) or '-'}  "
              f"isa 5.10.6 per-use reports: INBC {pu.get('every INBC', '-')}, slot JMP "
              f"{pu.get('JMP in a timeout slot', '-')}  wall {info.get('wall_s', '?')} s", flush=True)
    lines, flines = [], []
    lines.append(f"{'run':36} " + " ".join(f"{j:4}" for j in JUDGES) + "  cell")
    counts = {j: {"PASS": 0, "FAIL": 0, "n/a": 0} for j in JUDGES}
    n_fail = 0
    for row in results:
        js = row["judges"]
        cells = []
        for j in JUDGES:
            if j in js:
                counts[j][js[j][0]] += 1
                cells.append({"PASS": "P", "FAIL": "FAIL", "n/a": "-"}[js[j][0]])
            else:
                cells.append("x")
        n_fail += row["pass"] == "FAIL"
        exp = f" (expected red: {','.join(row['expect_fail'])})" if row["expect_fail"] else ""
        lines.append(f"{row['run']:36} " + " ".join(f"{c:4}" for c in cells) + f"  {row['pass']}{exp}")
        for j in JUDGES:
            if j in js and js[j][0] == "FAIL":
                for f in js[j][1]:
                    flines.append(f"{row['run']} {j}: {f}")
    lines.append("")
    lines.append("judge totals: " + "; ".join(f"{j} {c['PASS']}/{c['FAIL']}/{c['n/a']}" for j, c in counts.items())
                 + "  (PASS/FAIL/n-a)")
    by_case = {}
    for row in results:
        by_case.setdefault(row["case"], []).append(row["pass"])
    lines.append("per case: " + "; ".join(f"{k} {v.count('PASS')}/{len(v)} PASS" for k, v in by_case.items()))
    agg = {}
    for row in results:
        for k, v in (row["info"] or {}).get("note_kinds", {}).items():
            a_ = agg.setdefault(k, [0, 0])
            a_[0] += v
            a_[1] += 1
    for k, (v, nr) in sorted(agg.items()):
        tag = " [isa 5.10.6 per-use report: not a hygiene failure, ruling Q7]" if per_use_kind("cycle 0: " + k) else ""
        lines.append(f"model note in {nr} runs ({v} times): {k}{tag}")
    lines.append(f"runs: {len(results)}, PASS {len(results) - n_fail}, FAIL {n_fail}; wall {time.time() - t_all:.1f} s"
                 + (f"; configuration mutant {sorted(mut)}" if mut else ""))
    text = "\n".join(lines) + "\n"
    print(text, end="")
    (out / "summary.txt").write_text(text)
    (out / "findings.txt").write_text("\n".join(flines) + ("\n" if flines else ""))
    (out / "results.json").write_text(json.dumps(results, indent=1, default=str))
    harness = [r["run"] for r in results if any("harness error" in f for f in r["judges"].get("rc", ("", []))[1])]
    if harness:
        print(f"HARNESS ERRORS in {len(harness)} runs (not a firmware verdict): {harness[:10]}")
    if a.expect_all_red:
        red = n_fail == len(results) and results and not harness
        print(f"expect-all-red: {n_fail}/{len(results)} runs red, harness errors {len(harness)} -> "
              f"{'OK' if red else 'NOT ALL RED'}")
        return 0 if red else 1
    return 0 if n_fail == 0 and not harness else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

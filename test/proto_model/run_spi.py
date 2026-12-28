#!/usr/bin/env python3
"""Run the SPI master cases W-09 and W-10 of the WP8b matrix on the reference model and judge every run (W3 WP8b
step B8; sub-plan docs/plans/2026-11-15-w3-wp8b-subplan.md section 3 rows W-09, W-10, section 2 rows R3, R4).
Cases, host configuration, bench and pushes: spicases.py. Shared helpers (hygiene with ruling Q7, views):
run_matrix.py.

usage: run_spi.py --fw FILE.s --out DIR [--cases W-09,W-10] [--select REGEX] [--mut KEY[,KEY]] [--expect-all-red]
Image protoemu-judge:w3 (pasm, modelrun_cli, sigrok-cli). Prints the table; writes DIR/summary.txt, findings.txt,
results.json and per run DIR/runs/<run>/. Exit 0 iff every run is PASS (with --expect-all-red: iff every run is
red and no harness error).

Each run is a fixed-point replay (fp.py) of the MISO peer against the model; the judges read the final pass.
Judges (columns): rc ill rej mw od = run hygiene as in run_matrix.py (ruling Q7);
  fp   N9 (b): the replay converged within K = 64 passes (passes recorded)
  v1   check 1: the judge view (spi_sck uio_3, spi_mosi uio_1, spi_miso uio_2, spi_cs_n uio_0) is valid (C2, C6)
  c6   check 6 on the pad view; n9d N9 (d): outer side = bench / peer stimulus, no v_* wire
  smo  sigrok spi 0.5.3 (clk, mosi, miso, cs; cpol, cpha, bitorder, wordsize; cs_polarity active-low) + check 9:
       MOSI payload = the pushed data words in order, zero warnings (sigrok class "warnings" -> contract "warning")
  smi  the same decode, MISO payload = the peer's words
  n4   N4 CPOL; n5 N5 SCK <= clk/8 within a word (word gaps recorded in info, not judged)
  n9c  N9 (c) peer-spi on the final pass
  n12  N12 SPI CS held under KEEP (ruling Q14) on the cfg's contract C12 spi.transfers (views.spi_transfers from the
       judge view and the host's requests, spicases.requests); a request the line cannot serve (too few SCK edges)
       is a FAIL of this column with the C12 message
  rx   RX words (POP log, then the RX FIFO at the end) = the peer's words
"""
import argparse
import json
import math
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
import fp  # noqa: E402
import n4_spi_cpol as n4  # noqa: E402
import n5_spi_sck as n5  # noqa: E402
import n12_spi_keep as n12  # noqa: E402
import n9  # noqa: E402
import pads  # noqa: E402
import peers  # noqa: E402
import pm  # noqa: E402
import run_matrix as rm  # noqa: E402
import spicases as sc  # noqa: E402
import uartcases as uc  # noqa: E402
import vcd1  # noqa: E402
import views  # noqa: E402

JUDGES = ["rc", "ill", "rej", "mw", "od", "fp", "v1", "c6", "n9d", "smo", "smi", "n4", "n5", "n9c", "rx", "n12"]
SIG = (("mosi-data", "mosi-data"), ("miso-data", "miso-data"), ("warnings", "warning"))


def sigrok_spi_rows(vcd_path, s):
    pd = (f"spi:clk=spi_sck:mosi=spi_mosi:miso=spi_miso:cs=spi_cs_n:cpol={s['cpol']}:cpha={s['cpha']}"
          f":bitorder={s['bit_order']}:wordsize={s['word_bits']}:cs_polarity=active-low")
    rows = []
    for cls, name in SIG:
        p = subprocess.run(["sigrok-cli", "-I", "vcd", "-i", str(vcd_path), "-P", pd, "-A", f"spi={cls}",
                            "--protocol-decoder-samplenum"], capture_output=True, text=True)
        if p.returncode != 0 or p.stderr.strip():
            raise RuntimeError(f"sigrok-cli spi {cls}: rc={p.returncode} {p.stderr.strip()}")
        for line in p.stdout.splitlines():
            m = re.fullmatch(r"(\d+)-(\d+) spi-1: (.*)", line.strip())
            if not m:
                raise RuntimeError(f"unexpected sigrok line {line!r}")
            rows.append((int(m.group(1)), int(m.group(2)), name, m.group(3)))
    return sorted(rows)


def tsv(rows):
    return "start_ns\tend_ns\tdecoder\tclass\ttext\n" + "".join(f"{a}\t{b}\tspi\t{c}\t{t}\n" for a, b, c, t in rows)


def run_case(case, build, out):
    rd = out / "runs" / case.run
    rd.mkdir(parents=True, exist_ok=True)
    info = {"note": case.note}
    t_wall = time.time()
    lines, meta = sc.plan(case, build, rd / "work")
    info.update(meta)
    base = pm.Script(lines, build["dir"])
    peer = peers.SpiMisoPeer(sc.SCK_J, sc.CS_J, sc.MISO_J, case.cpol, case.cpha, case.w, case.order,
                             int(math.floor(case.P)), case.clk, sc.peer_words(case.w))
    r = fp.fixed_point(base, peer, None, rd, "fp")
    info["fp"] = r.summary()
    res = {"fp": rm.verdict([] if r.converged else [r.summary()])}
    run = r.final if r.converged else (r.runs[-1] if r.runs else None)
    if run is None or run.rc != 0:
        res["rc"] = rm.verdict([f"modelrun rc={run.rc if run else '?'}: {(run.stderr if run else r.reason).strip()[-400:]}"])
        info["wall_s"] = round(time.time() - t_wall, 3)
        return res, info
    res["rc"] = rm.verdict([])
    ill = int(run.export.get(f"core{sc.CORE}.ILL", "0x0"), 16)
    res["ill"] = rm.verdict([f"core 0 trapped: ILL = 1, PC {run.export.get(f'core{sc.CORE}.PC')}"] if ill else [])
    rej, mw, od = rm.notes_split(run.notes)
    res["rej"], res["mw"], res["od"] = rm.verdict(rej[:5]), rm.verdict(mw[:5]), rm.verdict(od[:5])
    info["notes"] = run.notes[:20]
    info["per_use"] = rm.per_use_counts(run.notes)
    clk = case.clk
    view = views.judge_view(run.wave, "spi", sc.PINS)
    jpath = rd / "judge.vcd"
    rm.write_view(view, jpath)
    rx_words = [w for _, k, w in run.pops if k == sc.CORE] + run.fifo(sc.CORE, "RXF")
    spi = dict(case.spi)
    c12_err = None
    try:
        spi["transfers"] = views.spi_transfers(view.changes("spi_sck"), view.changes("spi_cs_n"), meta["requests"],
                                               case.w)
    except ValueError as e:
        c12_err = str(e)
        spi["transfers"] = []
    info["c12"] = spi["transfers"] if c12_err is None else c12_err
    c = views.cfg(clk, "spi", events=views.events(run.script_path.read_text(), clk, run.notes), spi=spi,
                  rx_words=rx_words)
    (rd / "cfg.json").write_text(views.dump(c))
    try:
        vcd1.validate_view(vcd1.parse_file(str(jpath)), c)
        res["v1"] = rm.verdict([])
    except vcd1.VcdError as e:
        res["v1"] = rm.verdict([str(e)])
    res["c6"] = rm.verdict([f"{p} cycle {cy}: {g} cycles after the previous edge"
                            for p, cy, g in pads.toggle_violations(run.wave, clk, c["events"], [])][:5])
    res["n9d"] = rm.verdict(n9.outer_side_findings(run.wave, view, sc.PINS))
    rows = sigrok_spi_rows(jpath, case.spi)
    text = tsv(rows)
    (rd / "sigrok.tsv").write_text(text)
    mosi = sc.data_words(case.w) * 2
    peerw = sc.peer_words(case.w)
    res["smo"] = rm.verdict(annot.compare_text(text, mosi, ["mosi-data"])[:8])
    res["smi"] = rm.verdict(annot.compare_text(text, peerw, ["miso-data"])[:8])
    res["n4"] = rm.verdict(n4.findings(view, c)[:8])
    f5, rec5 = n5.findings(view, c)
    res["n5"] = rm.verdict(f5[:8])
    info["word_gaps"] = rec5[:20]
    res["n9c"] = rm.verdict(n9.peer_spi_findings(view, case.spi, clk)[:8])
    res["n12"] = rm.verdict([c12_err] if c12_err else n12.findings(view, c)[:8])
    rx = []
    try:                                         # through the driver's decoding (fw/host/words.py)
        rx_values = [sc.hw.spi_rx_decode(w, case.w) for w in rx_words]
    except ValueError as e:
        rx_values = None
        rx.append(f"RX word not a {case.w}-bit value: {e}")
    if rx_values is not None and rx_values != peerw:
        rx.append("RX words " + " ".join(f"{x:04X}" for x in rx_words) + ", expected the peer's "
                  + " ".join(f"{x:04X}" for x in peerw))
    res["rx"] = rm.verdict(rx)
    info["rx_words"] = [f"0x{x:04X}" for x in rx_words]
    info["wall_s"] = round(time.time() - t_wall, 3)
    return res, info


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--fw", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--cases", default="")
    ap.add_argument("--select", default="")
    ap.add_argument("--mut", default="")
    ap.add_argument("--expect-all-red", action="store_true")
    a = ap.parse_args(argv)
    out = pathlib.Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    build = uc.assemble(a.fw, out, "spi_master")
    print(f"firmware: {build['fw']}: {build['count']['total_words']} words (pasm count row: "
          f"{json.dumps(build['count'], separators=(',', ':'))})" + (f"; pasm warnings: {build['warnings']}" if build["warnings"] else ""))
    want = set(a.cases.split(",")) if a.cases else None
    sel = re.compile(a.select) if a.select else None
    mut = {k: True for k in a.mut.split(",") if k}
    results, t_all = [], time.time()
    for case in sc.all_cases():
        if (want and case.cid not in want) or (sel and not sel.search(case.run)):
            continue
        case.mut = dict(mut)
        try:
            res, info = run_case(case, build, out)
        except Exception as e:  # a harness failure is reported as such, never as a pass
            import traceback
            res, info = {"rc": ("FAIL", [f"harness error: {type(e).__name__}: {e}"])}, {"traceback": traceback.format_exc()}
            print(f"  HARNESS ERROR in {case.run}:\n" + info["traceback"], flush=True)
        fails = sorted(j for j, v in res.items() if v[0] == "FAIL")
        ok = not fails and res.get("rc", ("",))[0] == "PASS"
        results.append({"run": case.run, "case": case.cid, "judges": res, "info": info, "pass": "PASS" if ok else "FAIL",
                        "expect_fail": []})
        pu = info.get("per_use") or {}
        print(f"  {case.run:30} {results[-1]['pass']}  fail={','.join(fails) or '-'}  isa 5.10.6 per-use reports: INBC "
              f"{pu.get('every INBC', '-')}, slot JMP {pu.get('JMP in a timeout slot', '-')}  "
              f"{info.get('fp', '')[:40]}  wall {info.get('wall_s', '?')} s", flush=True)
    lines, flines = [f"{'run':30} " + " ".join(f"{j:4}" for j in JUDGES) + "  cell"], []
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
        lines.append(f"{row['run']:30} " + " ".join(f"{c:4}" for c in cells) + f"  {row['pass']}")
        for j in JUDGES:
            if j in js and js[j][0] == "FAIL":
                flines += [f"{row['run']} {j}: {f}" for f in js[j][1]]
    lines.append("")
    lines.append("judge totals: " + "; ".join(f"{j} {c['PASS']}/{c['FAIL']}/{c['n/a']}" for j, c in counts.items())
                 + "  (PASS/FAIL/n-a)")
    by_case = {}
    for row in results:
        by_case.setdefault(row["case"], []).append(row["pass"])
    lines.append("per case: " + "; ".join(f"{k} {v.count('PASS')}/{len(v)} PASS" for k, v in by_case.items()))
    agg = {}
    for row in results:
        for n in (row["info"] or {}).get("notes", []):
            k = re.sub(r"^cycle \d+: ", "", n)
            agg[k] = agg.get(k, 0) + 1
    for k, v in sorted(agg.items()):
        tag = " [isa 5.10.6 per-use report: not a hygiene failure, ruling Q7]" if rm.per_use_kind("cycle 0: " + k) else ""
        lines.append(f"model note (first 20 per run) {v} times: {k}{tag}")
    passes = [int(re.search(r"after (\d+) passes", (r["info"] or {}).get("fp", "after 0 passes")).group(1)) for r in results
              if (r["info"] or {}).get("fp")]
    lines.append(f"fixed-point passes per run: {sorted(set(passes))}")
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
        red = n_fail == len(results) and bool(results) and not harness
        print(f"expect-all-red: {n_fail}/{len(results)} runs red, harness errors {len(harness)} -> "
              f"{'OK' if red else 'NOT ALL RED'}")
        return 0 if red else 1
    return 0 if n_fail == 0 and not harness else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

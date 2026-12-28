#!/usr/bin/env python3
"""WP8a protocol rows (W3 plan row WP8a; docs/plans/w3-wp8a-tdd/): the WP8b matrix runs of fw/uart, fw/spi and fw/i2c
through tools/ditto record and replay, exactly as tools/ditto/runs.py does for its runs (its function one(): record
with OP respacing gap 72, encode --chain 4,1, check, replay --ref with the per-cycle compare, encode --chain 4,2 for
the exploration statistics), with the same design ID and registry. Nothing of tools/ditto is changed; its runs.py is
imported and one() and fmt_table() are called as they are.

The runs: every run directory of the three matrix harnesses of test/proto_model (run_matrix.py, run_spi.py,
run_i2c.py) after a full matrix run. The script of a run is the one its model run used: run_matrix.py's model.txt;
for the fixed-point replays (SPI, I2C) the converged pass, fp.pNN.txt with the largest NN (fp<round>.pNN.txt for
the reactive I2C hosts: the last round). The scripts carry the converged peer stimulus as pad events and the open-
drain directive od for I2C; their load paths are absolute (test/proto_model/pm.py Script.write), so the matrix
output must still be in place.

usage: ditto_protocols.py --runs UART_DIR SPI_DIR I2C_DIR --out OUT [--keep-traces]
  (from the stage root after `dune build tools/ditto/ditto_cli.exe tools/asm/pasm.exe`)
Writes OUT/table.txt (runs.fmt_table plus the per-protocol summary), OUT/runs.json, OUT/<protocol>/<run>/ (ditto's
logs and stats; the trace and tape words are deleted after a run with 0 mismatches unless --keep-traces).
Exit 0 iff every run was recorded and replays with 0 mismatches.
"""
import argparse
import json
import pathlib
import re
import subprocess
import sys
import time

REPO = pathlib.Path(__file__).resolve().parent.parent.parent
_FP = re.compile(r"^fp(\d*)\.p(\d{2})\.txt$")
_MM = re.compile(r"per-cycle compare with the reference trace: (\d+) cycles, (\d+) mismatches")


def final_script(names):
    """The file name of a run's final model script in its run directory, or None."""
    names = list(names)
    if "model.txt" in names:
        return "model.txt"
    best = None
    for n in names:
        m = _FP.match(n)
        if m:
            key = (int(m.group(1) or 0), int(m.group(2)))
            if best is None or key > best[0]:
                best = (key, n)
    return best[1] if best else None


def mismatches(line):
    m = _MM.search(line or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


def protocol_summary(rows):
    out = {}
    for r in rows:
        s = out.setdefault(r["group"], {"runs": 0, "ok": 0, "not_run": 0, "cycles": 0, "words": 0, "checkpoints": 0,
                                        "mismatches": 0, "max_rate_mwps": 0.0, "max_window_mwps": 0.0,
                                        "max_window_pin_mwps": 0.0, "peak_ff41": 0, "peak_ff42": 0,
                                        "peak_chain41": 0, "peak_chain42": 0, "overflow42": 0, "bad": []})
        s["runs"] += 1
        if "error" in r:
            s["not_run"] += 1
            s["bad"].append(r["name"])
            continue
        mm = mismatches(r.get("replay_cyc"))
        n_mm = mm[1] if mm else None
        good = r["check_ok"] and r["replay_ok"] and n_mm == 0
        s["ok"] += good
        if not good:
            s["bad"].append(r["name"])
        s["mismatches"] += n_mm or 0
        per = r["period"] * 1e-9
        win = min(4096, r["cycles"])
        s["cycles"] += r["cycles"]
        s["words"] += r["words"]
        s["checkpoints"] += r["checkpoints"]
        s["max_rate_mwps"] = max(s["max_rate_mwps"], r["words"] / (r["cycles"] * per) / 1e6)
        s["max_window_mwps"] = max(s["max_window_mwps"], r["peak_win"] / (win * per) / 1e6)
        s["max_window_pin_mwps"] = max(s["max_window_pin_mwps"], r["peak_win_pin"] / (win * per) / 1e6)
        for k in ("peak_ff41", "peak_ff42", "peak_chain41", "peak_chain42"):
            s[k] = max(s[k], r.get(k) or 0)
        s["overflow42"] += r.get("overflow42") is not None
    return out


def collect(dirs):
    """[(name, protocol, script path)] from the runs/ of each matrix output directory."""
    progs = []
    for proto, d in dirs:
        for rd in sorted((pathlib.Path(d) / "runs").iterdir()):
            if not rd.is_dir():
                continue
            f = final_script(p.name for p in rd.iterdir())
            progs.append((rd.name, proto, rd / f if f else None))
    return progs


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs=3, required=True, metavar=("UART", "SPI", "I2C"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--keep-traces", action="store_true")
    a = ap.parse_args(argv)
    sys.path.insert(0, str(REPO / "tools" / "ditto"))
    import runs  # noqa: E402  (tools/ditto/runs.py, unchanged)
    out = pathlib.Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    did = subprocess.run([sys.executable, str(REPO / "tools/ditto/design_id.py"), str(REPO / "model/src")],
                         capture_output=True, text=True, check=True).stdout.strip()
    registry = out / "registry.txt"
    registry.write_text(f"{did} 0x001 model/src stand-in for the Hardcaml tree (WP8a protocol rows)\n")
    print(f"design ID (tape.md 7 algorithm over model/src): {did}", flush=True)
    progs = collect(zip(("UART", "SPI", "I2C"), a.runs))
    rows, t_all = [], time.time()
    for name, proto, script in progs:
        if script is None:
            r = {"name": name, "group": proto, "error": "no final model script in the run directory"}
        else:
            r = runs.one(name, proto, script, out, did, registry)
            r["script"] = str(script)
            rd = out / proto / name
            meta = next((l for l in (rd / "trace").read_text().splitlines()[:40] if "driver:" in l), "") \
                if (rd / "trace").exists() else ""
            r["driver"] = meta.split("driver:", 1)[-1].strip() if meta else ""
            mm = mismatches(r.get("replay_cyc"))
            if "error" not in r and r["check_ok"] and r["replay_ok"] and mm and mm[1] == 0 and not a.keep_traces:
                for f in ("trace", "tape.words", "tape42.words"):
                    (rd / f).unlink(missing_ok=True)
        rows.append(r)
        print(f"{proto} {name}: " + (r.get("error") or f"{r['cycles']} cycles, {r['words']} words, {r['checkpoints']} "
                                     f"checkpoints, check {'equal' if r['check_ok'] else 'DIFFER'}, "
                                     f"{r['replay_result']}; {r['replay_cyc']}; {r.get('driver', '')}"), flush=True)
    summ = protocol_summary(rows)
    lines = [runs.fmt_table(rows), ""]
    for proto in ("UART", "SPI", "I2C"):
        s = summ.get(proto)
        if not s:
            continue
        lines.append(f"{proto}: runs {s['runs']}, recorded and replayed with 0 mismatches {s['ok']}, not run "
                     f"{s['not_run']}; cycles {s['cycles']}, words {s['words']}, checkpoints {s['checkpoints']}, "
                     f"per-cycle mismatches {s['mismatches']}" + (f"; NOT OK: {s['bad'][:10]}" if s["bad"] else ""))
        lines.append(f"  exploratory (tape.md 12.2): max words/s over a run {s['max_rate_mwps']:.3f} M, densest "
                     f"4096-cycle window {s['max_window_mwps']:.3f} M (pin words {s['max_window_pin_mwps']:.3f} M); "
                     f"peak FF queue while recording (4,1) {s['peak_ff41']}, (4,2) {s['peak_ff42']}; peak chain (4,1) "
                     f"{s['peak_chain41']}, (4,2) {s['peak_chain42']}; OVERFLOW at (4,2): {s['overflow42']} runs")
    bad = [n for s in summ.values() for n in s["bad"]]
    lines.append("")
    lines.append(f"protocol runs: {len(rows)}; recorded and replayed with 0 mismatches: {len(rows) - len(bad)}; "
                 f"not OK: {len(bad)}{' ' + str(bad[:20]) if bad else ''}; wall {time.time() - t_all:.1f} s")
    text = "\n".join(lines) + "\n"
    (out / "table.txt").write_text(text)
    (out / "runs.json").write_text(json.dumps({"design_id": did, "rows": rows, "summary": summ}, indent=1,
                                              default=str))
    print(text)
    return 0 if rows and not bad else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""W11-JUDGE-D3: calibration of the checks on synthetic waves (docs/plans/w11/judge-d3/PROFILE.md §4.3), run in the
image (sigrok-cli with the pinned decoders). The waves come from the reference devices d3swim_ref / d3am_ref with one
knob (written from the PROFILE, no chip, no firmware).
  1. the case table d3cases.CASES: every bound green at the bound and red one step beyond it, in each direction,
     in the named column (sigrok not run for these);
  2. d3cases.SIG_CASES: the third-party decoder on a good wave (column sig PASS, and the decoder's content is what
     the row says, d3cases.SIG_CONTENT), on a wave at the limits (PASS), and on a wave with one bit or one edge wrong
     (sig red);
  3. the reference device's wire of every mandatory row through the judge with sigrok: every column PASS.
One 'D3CAL ok|wrong NAME: ...' line per check, then 'D3CAL SUMMARY ok=N wrong=M ...'; exit 1 when wrong > 0.
usage: run_cal.py --out DIR [--no-sigrok]   (--no-sigrok: parts 2 and 3 are skipped and counted as wrong)"""
import argparse
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
REPO = os.path.abspath(os.path.join(PKG, "..", "..", ".."))
sys.path.insert(0, PKG)
for _d in ("test/judges", "test/host", "test/proto_model"):
    sys.path.insert(1, os.path.join(REPO, _d))
import d3am_judge  # noqa: E402
import d3am_spec  # noqa: E402
import d3am_synth  # noqa: E402
import d3cases as dc  # noqa: E402
import d3swim_judge  # noqa: E402
import d3swim_spec  # noqa: E402
import d3swim_synth  # noqa: E402

MODS = {"swim": (d3swim_spec, d3swim_synth, d3swim_judge, "swim.txt"), "am230x": (d3am_spec, d3am_synth, d3am_judge, "am230x.txt")}
LISTS = os.path.join(REPO, "docs", "plans", "w11", "judge-d3", "lists")
N = {"ok": 0, "wrong": 0}


def say(ok, name, text):
    N["ok" if ok else "wrong"] += 1
    print(f"D3CAL {'ok' if ok else 'wrong'} {name}: {text}"[:600], flush=True)


def fails(cols):
    return sorted(c for c, v in cols.items() if v[0] != "PASS")


def run(proto, line, knobs, sig):
    spec, synth, jm, _ = MODS[proto]
    row = spec.parse_row(line)
    pw, res, plan, _ = synth.run(row, knobs)
    cols, info = jm.judge(pw, row, res, plan, sig)
    return cols, info, res


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--no-sigrok", action="store_true")
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="d3cal-")
    n_thr = n_sig = n_rows = 0
    for proto in ("swim", "am230x"):
        for name, _, line, knobs, red, meas in dc.CASES[proto]:
            n_thr += 1
            cols, info, res = run(proto, line, knobs, None)
            f = fails(cols)
            if red is None:
                m = (info.get("times_ns") or {}).get(meas[0]) if meas and meas[0] else None
                ok = not f and res["peer"]["done"] is True and (not (meas and meas[0]) or meas[1] in (m or []))
                say(ok, name, f"green wanted: red columns {f or '-'}" + (f" {meas[0]}={m} ns" if m else ""))
            else:
                ok = red in f and "rc" not in f
                say(ok, name, f"red:{red} wanted: red columns {f or '-'}: {str(cols[red][1][:1])[:300]}")
    if a.no_sigrok:
        say(False, "sigrok", "not run (--no-sigrok)")
    else:
        for name, proto, line, knobs, red in dc.SIG_CASES:
            n_sig += 1
            jm = MODS[proto][2]
            cols, info, _ = run(proto, line, knobs, lambda ln, end, tag, jm=jm, name=name:
                                jm.sig_decode(ln, end, tmp, f"{name}-{tag}"))
            f, got = fails(cols), info.get("sig") or {}
            with open(os.path.join(a.out, f"{name}.json"), "w") as fh:
                json.dump({"fails": f, "sig": cols["sig"], "decoded": got}, fh, indent=1)
            if red:
                say("sig" in f and "rc" not in f, name, f"sig red wanted: red columns {f}: {str(cols['sig'][1][:1])[:300]}")
            else:
                say(not f, name, f"all columns PASS wanted: red {f or '-'}; {len(got.get('all') or [])} annotations")
            want = dc.SIG_CONTENT.get(name)
            if want and proto == "swim":
                al = got.get("all") or []
                prot = [t for t in al if t.startswith(("enter", "write on", "read on", "system", "byte count",
                                                       "address"))]
                ok = (prot == want["protocol"] and got.get("target") == want["target"]
                      and al.count(want["count"][0]) == want["count"][1])
                say(ok, name + "-content", f"protocol {prot}; target classes {got.get('target')}; "
                                           f"{want['count'][0]} x{al.count(want['count'][0])}")
            elif want:
                al = got.get("all") or []
                resu = [t for t in al if t.startswith(("Humidity", "Temperature", "Checksum"))]
                nb = sum(1 for t in al if t.startswith("Bit: "))
                ok = resu == want["results"] and nb == want["bits"] and all(x in al for x in ("Start", "Response", "End"))
                say(ok, name + "-content", f"results {resu}; {nb} bits; "
                                           f"{[t for t in al if not t.startswith(('Bit', 'Byte'))]}")
        for proto in ("swim", "am230x"):
            spec, synth, jm, lst = MODS[proto]
            for ln in open(os.path.join(LISTS, lst)):
                ln = ln.split("#")[0].strip()
                if not ln:
                    continue
                n_rows += 1
                key = ln.split()[0]
                cols, info, _ = run(proto, ln, None, lambda line, end, tag, jm=jm, key=key:
                                    jm.sig_decode(line, end, tmp, f"{key}-{tag}"))
                f, got = fails(cols), info.get("sig") or {}
                say(not f and len(got.get("all") or []) > 0, "row-" + key,
                    f"reference device, sigrok run: red columns {f or '-'}; {len(got.get('all') or [])} annotations"
                    + (f"; {str(cols[f[0]][1][:1])[:300]}" if f else ""))
    print(f"D3CAL SUMMARY ok={N['ok']} wrong={N['wrong']} thresholds={n_thr} sig_cases={n_sig} rows={n_rows}")
    return 0 if N["wrong"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

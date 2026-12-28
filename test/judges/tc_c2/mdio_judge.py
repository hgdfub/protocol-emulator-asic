#!/usr/bin/env python3
"""W11-JUDGE-C2 MDIO clause-22 PHY judge (role 壬; docs/plans/w11/judge-c2/PROFILE.md §3). One bench run ->
verdict.json and one 'GC run=...' line. Standard library plus test/judges/vcd1.py, test/host/adapter.py and the
third-party decoder sigrok-cli 0.7.2 / libsigrokdecode 0.5.3 `mdio` (test/ledger.yaml id sigrok-decoders).

Columns (PASS or FAIL with findings; verdict PASS iff none FAIL):
  rc    harness: run complete, the STA done without error and its frames as the row says (record and bench level),
        the STA's MDC phases and MDIO changes at MDC falls only (mdio_bus harness), the dump readable
  sig   sigrok mdio 0.5.3 'decode' annotations of the whole run, in order, = mdio_spec.expect's per-frame text
  bits, tim, drv  mdio_bus (spec-derived)
  rx    the popped RX words through the plan's rx_format = PROFILE §3.5
  hyg   FLAGS ILL / OVERRUN, CHIP_STAT OP_REJ, HIF_ERR, pad monitor
usage: mdio_judge.py --dir RUNDIR --row 'ROW LINE' [--want W] [--no-sigrok]"""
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
import c2util as cu  # noqa: E402
import mdio_bus as mb  # noqa: E402
import mdio_spec as sp  # noqa: E402

COLS = ("rc", "sig", "bits", "tim", "drv", "rx", "hyg")
LINE = re.compile(r"(\d+)-(\d+) mdio-1: (.*)")


def sig_parse(lines):
    out = []
    for line in lines:
        m = LINE.fullmatch(line.strip())
        if not m:
            raise RuntimeError(f"unexpected sigrok line: {line!r}")
        out.append((int(m.group(1)), m.group(3)))
    return [t for _, t in sorted(out)]


def sig_run(bw, d):
    p = os.path.join(d, "sig-mdio.vcd")
    with open(p, "w") as f:
        f.write(cu.vcd_text({"mdc": bw.changes("mdc"), "mdio": bw.changes("mdio")}, bw.end_time))
    texts = sig_parse(cu.sigrok_lines(p, "mdio:mdc=mdc:mdio=mdio", "mdio=decode"))
    os.remove(p)
    return texts


def sig_findings(texts, exp):
    want = [e["sig"] for e in exp["frames"]]
    if texts == want:
        return []
    k = next((i for i in range(min(len(texts), len(want))) if texts[i] != want[i]), min(len(texts), len(want)))
    return [f"sigrok mdio decode differs at frame {k}: got {texts[k] if k < len(texts) else '(end)'!r}, expected "
            f"{want[k] if k < len(want) else '(end)'!r} ({len(texts)} decoded, {len(want)} expected)"]


def rx_decode(words, fmt):
    h = fmt.get("hdr") if isinstance(fmt, dict) else None
    if not h or not {"mask", "match", "op_shift", "reg_shift"} <= set(h):
        raise ValueError("rx_format needs hdr with mask, match, op_shift, reg_shift")
    recs, f = [], []
    i = 0
    while i < len(words):
        w = words[i]
        if (w & h["mask"]) != h["match"]:
            f.append(f"RX word {i} 0x{w:04X} is not a header")
            i += 1
            continue
        op, reg = (w >> h["op_shift"]) & 3, (w >> h["reg_shift"]) & 31
        if op == 2:
            recs.append(("R", reg))
        elif op == 1:
            recs.append(("W", reg))
            if i + 1 < len(words):
                recs.append(("D", words[i + 1]))
                i += 1
            else:
                f.append(f"RX word {i}: a write header without its data word")
        else:
            f.append(f"RX word {i} 0x{w:04X}: header op {op} (2 = read, 1 = write)")
        i += 1
    return recs, f


def rx_text(recs):
    return " ".join(f"{k}{v:02X}" if k != "D" else f"{v:04X}" for k, v in recs) or "(none)"


def rc_findings(result, row):
    f = cu.run_findings(result)
    peer = result.get("peer") or {}
    want = [[x["kind"], x["pa"], x["ra"], x["data"]] for x in row["frames"] if x["kind"] != "idle"]
    sent = [[x.get("kind"), x.get("pa"), x.get("ra"), x.get("data")] for x in peer.get("sent", [])]
    if sent != want:
        f.append(f"the STA sent {sent}, the row says {want}")
    return f


def judge(pw, row, result, plan, texts):
    exp = sp.expect(row)
    bw = mb.view(pw)
    bc = mb.check(bw, pw, row)
    cols = {"rc": rc_findings(result, row) + bc["harness"],
            "sig": sig_findings(texts, exp) if texts is not None else [],
            "bits": bc["bits"], "tim": bc["tim"], "drv": bc["drv"]}
    try:
        recs, rf = rx_decode(list(result.get("pops") or []), (plan or {}).get("rx_format") or {})
        cols["rx"] = rf + ([] if recs == exp["rx"] else [f"RX content {rx_text(recs)}, expected {rx_text(exp['rx'])}"])
    except ValueError as e:
        cols["rx"] = [f"plan: {e}"]
    cols["hyg"] = cu.hyg_findings(result)
    return cu.cols_out(cols, COLS), bc["info"]


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--row", required=True)
    ap.add_argument("--want", default=None)
    ap.add_argument("--no-sigrok", action="store_true", help="offline only: column sig is reported as not run (FAIL)")
    a = ap.parse_args(argv)
    row = sp.parse_row(a.row)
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
            pw, pinfo = adapter.pad_wave(cu.read_dump(d))
            bw = mb.view(pw)
            with open(os.path.join(d, "judge.vcd"), "w") as f:
                f.write(cu.vcd_text({n: bw.changes(n) for n in ("mdc", "mdio", "oe", "ext")}, bw.end_time))
            texts = None if a.no_sigrok else sig_run(bw, d)
            if texts is not None:
                cu.write_json(os.path.join(d, "sigrok.json"), texts)
            cols, info = judge(pw, row, result, plan, texts)
            if texts is None:
                cols["sig"] = ("FAIL", ["sigrok not run (--no-sigrok)"])
            info["origin_ps"] = pinfo.get("origin_ps")
        except Exception as e:  # noqa: BLE001 - a judge that cannot run is a FAIL of the run, never a pass
            import traceback
            cols = {c: ("PASS", []) for c in COLS}
            cols["rc"] = ("FAIL", [f"judge: {type(e).__name__}: {e}", traceback.format_exc()[-1500:]])
    v, ok, fails = cu.verdict(cols, want)
    out = {"run": row["key"], "proto": "mdio", "row": row["line"], "verdict": v, "want": want, "as_wanted": ok,
           "fails": fails, "judges": cols, "info": info}
    cu.write_json(os.path.join(d, "verdict.json"), out)
    first = next((cols[c][1][0] for c in fails), "")
    print(f"GC run={row['key']} proto=mdio verdict={v} want={want} as_wanted={'yes' if ok else 'NO'} "
          f"fails={','.join(fails) or '-'} mdc_ns={info.get('mdc_ns')} rises={info.get('n_rises')} "
          f"first_change_ns={info.get('first_change_ns')}" + (f" first={first[:200]}" if first else ""))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

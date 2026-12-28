#!/usr/bin/env python3
"""W11-JUDGE-C2 calibration on synthetic runs written from PROFILE.md (ps2_synth, mdio_synth), through the whole judge
including the third-party decoders (sigrok-cli 0.7.2, libsigrokdecode 0.5.3 ps2 / mdio; needs the judge image).
  good     every row of lists/ps2.txt and lists/mdio.txt (MDIO also open drain): verdict PASS, sigrok content =
           expected (column sig PASS)
  sigrok   one bit wrong (a device / PHY bit inverted) and one edge wrong (one clock pulse missing): column sig FAIL
  pairs    each threshold of PROFILE §2.4 / §3.4 at the bound (every column PASS; T5 only its column, see below) and
           one ns past it (the column named FAIL)
Prints 'C2CAL ok|wrong NAME: ...' per case and 'C2CAL SUMMARY ok=N wrong=M'; exit 1 if wrong > 0.
T5 pair: the synthetic frames follow each other without the host's inhibit (the only way to come within 50 us of the
last rise without also pulling during the inhibit); sigrok ps2 0.5.3 cannot split such frames (it emits a frame only
at the 12th fall, SRD ps2 L085-L093), so the green case is judged on column tim alone.
usage: run_cal.py --out DIR"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
REPO = os.path.abspath(os.path.join(PKG, "..", "..", ".."))
sys.path[:0] = [PKG, os.path.join(REPO, "test", "judges"), os.path.join(REPO, "test", "host")]
import mdio_bus as mb  # noqa: E402
import mdio_judge as mj  # noqa: E402
import mdio_spec as ms  # noqa: E402
import mdio_synth as msy  # noqa: E402
import ps2_bus as pb  # noqa: E402
import ps2_judge as pj  # noqa: E402
import ps2_spec as ps  # noqa: E402
import ps2_synth as psy  # noqa: E402

LISTS = os.path.join(REPO, "docs", "plans", "w11", "judge-c2", "lists")
N = {"ok": 0, "wrong": 0}


def say(ok, name, detail):
    N["ok" if ok else "wrong"] += 1
    print(f"C2CAL {'ok' if ok else 'wrong'} {name}: {detail}"[:600], flush=True)


def rows(name, spec):
    out = {}
    for line in open(os.path.join(LISTS, name)):
        t = line.split("#", 1)[0].strip()
        if t:
            r = spec.parse_row(t)
            out[r["key"]] = r
    return out


def run_ps2(row, fault, d):
    pw, res, plan = psy.synth(row, fault)
    sf = pj.sig_run(pb.view(pw), d)
    cols, _ = pj.judge(pw, row, res, plan, sf)
    return cols, sf


def run_mdio(row, fault, d):
    pw, res, plan = msy.synth(row, fault)
    tx = mj.sig_run(mb.view(pw), d)
    cols, _ = mj.judge(pw, row, res, plan, tx)
    return cols, tx


def sf_text(sf):
    return " ".join("%02X/%s/%s" % (x["byte"], x["par"], x["bits"][10]) for x in sf)


def fails(cols):
    return sorted(c for c, v in cols.items() if v[0] == "FAIL")


def first(cols):
    return next((f"{c}: {v[1][0]}" for c, v in cols.items() if v[0] == "FAIL"), "-")


def pair(name, runner, row, good, bad, col, d, only_col=False):
    cg, _ = runner(row, good, d)
    fg = fails(cg)
    okg = (cg[col][0] == "PASS") if only_col else not fg
    say(okg, f"{name}-green", f"{good} fails={','.join(fg) or '-'}" + ("" if okg else f" {first(cg)}"))
    cb, _ = runner(row, bad, d)
    fb = fails(cb)
    say(col in fb and cb["rc"][0] == "PASS", f"{name}-red", f"{bad} fails={','.join(fb) or '-'} {first(cb)}")


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    d = a.out
    os.makedirs(d, exist_ok=True)
    rec = {}
    # ------------------------------------------------ PS/2
    pr = rows("ps2.txt", ps)
    for k, row in pr.items():
        cols, sf = run_ps2(row, None, d)
        want = [e for e in ps.expect(row)["frames"] if e["kind"] != "abort"]
        rec[f"ps2-{k}"] = {"sigrok": sf, "fails": fails(cols)}
        say(not fails(cols) and len(sf) == len(want), f"ps2-good-{k}",
            f"sigrok frames {sf_text(sf)} fails={','.join(fails(cols)) or '-'}")
    for name, row, fz in (("bit", pr["P01-tx"], {"flip": (1, 3)}), ("edge", pr["P01-tx"], {"drop_clock": (1, 5)}),
                          ("bit-P02", pr["P02-cmd"], {"flip": (0, 1)})):
        cols, sf = run_ps2(row, fz, d)
        say(cols["sig"][0] == "FAIL", f"ps2-sigrok-{name}", f"{fz} sig {cols['sig'][1][:1]}")
    p01, p10 = pr["P01-tx"], pr["P10-gl"]
    r50 = ps.parse_row("cal50 p rx:AA tx:12 rx:FA --half 50")
    pair("ps2-T3T4-50us", run_ps2, r50, {"half_ns": 50000}, {"half_ns": 50001}, "tim", d)
    pair("ps2-T3T4-30us", run_ps2, pr["P08-fast"], {"half_ns": 30000}, {"half_ns": 29999}, "tim", d)
    pair("ps2-target", run_ps2, p01, {"half_ns": 42000}, {"half_ns": 42001}, "tim", d)
    pair("ps2-T1-min", run_ps2, p01, {"t1_ns": 5000}, {"t1_ns": 4999}, "tim", d)
    pair("ps2-T1-max", run_ps2, p01, {"t1_ns": 25000}, {"t1_ns": 25001}, "tim", d)
    pair("ps2-T2-min", run_ps2, p01, {"t2_ns": 5000}, {"t2_ns": 4999}, "tim", d)
    pair("ps2-T2-max", run_ps2, p01, {"t2_ns": 35000}, {"t2_ns": 35001}, "tim", d)
    pair("ps2-T5", run_ps2, ps.parse_row("calT5 p rx:AA rx:55"), {"gap_ns": 50000}, {"gap_ns": 49999}, "tim", d,
         only_col=True)
    pair("ps2-LC-start-min", run_ps2, p10, {"lc_start_ns": 5000}, {"lc_start_ns": 4999}, "tim", d)
    pair("ps2-LC-start-max", run_ps2, p10, {"lc_start_ns": 35000}, {"lc_start_ns": 35001}, "tim", d)
    pair("ps2-LC-rel-min", run_ps2, p10, {"lc_rel_ns": 5000}, {"lc_rel_ns": 4999}, "tim", d)
    pair("ps2-LC-rel-max", run_ps2, p10, {"lc_rel_ns": 50000}, {"lc_rel_ns": 50001}, "tim", d)
    pair("ps2-RTS-10ms", run_ps2, p10, {"rts_ns": 10_000_000}, {"rts_ns": 10_000_001}, "tim", d)
    pair("ps2-Resend-20ms", run_ps2, pr["P03-par"], {"resend_ns": 20_000_000 - 60_000},
         {"resend_ns": 20_000_000 - 60_000 + 1}, "tim", d)
    pair("ps2-abort-100us", run_ps2, pr["P07-abort"], {"abort_rel_ns": 100_000}, {"abort_rel_ns": 100_001}, "drv", d)
    # ------------------------------------------------ MDIO
    mr = rows("mdio.txt", ms)
    for k, row in mr.items():
        for od in (False, True):
            cols, tx = run_mdio(row, {"od": od}, d)
            rec[f"mdio-{k}{'-od' if od else ''}"] = {"sigrok": tx, "fails": fails(cols)}
            say(not fails(cols) and len(tx) == len(ms.expect(row)["frames"]),
                f"mdio-good-{k}{'-od' if od else ''}", f"sigrok {' | '.join(tx)} fails={','.join(fails(cols)) or '-'}")
    for name, fz in (("bit", {"flip": (1, 60)}), ("edge", {"drop_rise": (1, 55)}), ("ta", {"flip": (0, 48)})):
        cols, tx = run_mdio(mr["M01-id"], fz, d)
        say(cols["sig"][0] == "FAIL", f"mdio-sigrok-{name}", f"{fz} sig {cols['sig'][1][:1]}")
    for k in ("M01-id", "M06-fast"):
        pair(f"mdio-delay-{k}", run_mdio, mr[k], {"delay_ns": 300}, {"delay_ns": 301, "release_ns": 300}, "tim", d)
    pair("mdio-release", run_mdio, mr["M01-id"], {"release_ns": 300}, {"release_ns": 301}, "drv", d)
    pair("mdio-other-phyad", run_mdio, mr["M05-addr"], {}, {"answer_all": True}, "drv", d)
    with open(os.path.join(d, "cal-sigrok.json"), "w") as f:
        json.dump(rec, f, indent=1)
    print(f"C2CAL SUMMARY ok={N['ok']} wrong={N['wrong']}")
    return 0 if N["wrong"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""W11-JUDGE-D2 calibration on synthetic runs written from PROFILE.md (the reference masters sd_ref / iec_ref with
their knobs against the peer models sd_card / iec_dev in the offline simulator d2sim), through the whole judge
including the third-party decoders (sigrok-cli 0.7.2, libsigrokdecode 0.5.3 sdcard_sd / iec; needs the judge image).
  good     every row of lists/sd.txt, sd-opt.txt, iec.txt, iec-opt.txt: every column PASS, so sigrok's content =
           the expected one (kept in cal-sigrok.json)
  case     every case of d2cases.py: the threshold pairs of PROFILE §2.4 and §3.4 (green at the bound, red one step
           past, in the column named) and one departure from the profile each (the columns named FAIL, the others
           PASS)
  sigrok   one bit wrong and one edge wrong (one clock pulse missing): the decoder's content is not the good
           file's and column sig is FAIL
  stub     every row of the two mandatory lists with a chip that never drives: column rx FAIL with rc PASS
  hostcal  the bench step hostcal's view (the reference master's drive record in the chip's place): every column PASS
Prints 'D2CAL ok|wrong NAME: ...' per case and 'D2CAL SUMMARY ok=N wrong=M'; exit 1 if wrong > 0.
usage: run_cal.py --out DIR [--runner MODULE:FUNC]   (--runner: a stand-in for sigrok-cli, development only; the
summary line then says sigrok=stand-in and the exit code is 1)"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
REPO = os.path.abspath(os.path.join(PKG, "..", "..", ".."))
sys.path[:0] = [PKG, os.path.join(REPO, "test", "judges"), os.path.join(REPO, "test", "host")]
import d2cases as dc  # noqa: E402
import d2util as cu  # noqa: E402
import iec_judge as cj  # noqa: E402
import iec_spec as cs  # noqa: E402
import iec_synth as csy  # noqa: E402
import sd_judge as sj  # noqa: E402
import sd_spec as ss  # noqa: E402
import sd_synth as ssy  # noqa: E402
import vcd1  # noqa: E402

LISTS = os.path.join(REPO, "docs", "plans", "w11", "judge-d2", "lists")
N = {"ok": 0, "wrong": 0}
MOD = {"sd": (ss, sj, ssy), "iec": (cs, cj, csy)}
RUNNER = {"sd": None, "iec": None}


def say(ok, name, detail):
    N["ok" if ok else "wrong"] += 1
    print(f"D2CAL {'ok' if ok else 'wrong'} {name}: {detail}"[:600], flush=True)


def rows(name, spec):
    out = {}
    for line in open(os.path.join(LISTS, name)):
        t = line.split("#", 1)[0].strip()
        if t:
            r = spec.parse_row(t)
            out[r["key"]] = r
    return out


def judge(proto, row, pw, res, plan, d):
    """-> (cols, info, the decoder's content or None)"""
    got = {}
    if proto == "sd":
        def sig(v, cuts):
            got["t"] = sj.sig_run(v, cuts, d, RUNNER["sd"])
            return got["t"]
    else:
        def sig(v):
            got["t"] = cj.sig_run(v, d, RUNNER["iec"])
            return got["t"]
    cols, info = MOD[proto][1].judge(pw, row, res, plan, sig)
    return cols, info, got.get("t")


def fails(cols):
    return sorted(c for c, v in cols.items() if v[0] == "FAIL")


def first(cols):
    return {c: v[1][0][:110] for c, v in cols.items() if v[1]}


def hostcal_run(proto, row, d):
    spec, mod, syn = MOD[proto]
    pw, res, plan, info = syn.run(row)
    pads = {"clk": 0, "cmd": 1} if proto == "sd" else {"atn": 4, "clk": 5, "data": 6}
    ch = {n: list(pw.changes(n)) for n in pw.names()}
    for n, j in pads.items():
        ch[f"uio_oe_{j}"], ch[f"uio_out_{j}"], ch[f"uio_in_{j}"] = [(0, 0)], [(0, 0)], list(info["lines"][n])
    res = json.loads(json.dumps(res))
    for x in res["drives"]:
        if x[1] == "chip":
            x[1] = "ref"
    res["pops"] = []
    return judge(proto, row, *mod.hostcal_view(vcd1.Wave(ch, pw.end_time), res), d)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--runner", default=None)
    a = ap.parse_args(argv)
    d = a.out
    os.makedirs(d, exist_ok=True)
    if a.runner:
        m, f = a.runner.split(":")
        RUNNER.update(getattr(__import__(m), f)())
    rec = {}
    for proto, lists in (("sd", ("sd.txt", "sd-opt.txt")), ("iec", ("iec.txt", "iec-opt.txt"))):
        spec, mod, syn = MOD[proto]
        main_rows = rows(lists[0], spec)
        allrows = dict(main_rows)
        allrows.update(rows(lists[1], spec))
        for key, row in allrows.items():
            pw, res, plan, _ = syn.run(row)
            cols, info, got = judge(proto, row, pw, res, plan, d)
            rec[key] = got
            n = len(got) if got is not None else None
            say(not fails(cols) and got is not None, f"{proto}-good-{key}", f"red {fails(cols) or '-'} decoded={n} "
                f"{'tokens' if proto == 'sd' else 'bytes'} {first(cols) or ''}")
        good = {}
        for case in dc.CASES[proto]:
            name = case[0]
            try:
                row, pw, res, plan = dc.build(proto, case)
                cols, info, got = judge(proto, row, pw, res, plan, d)
                bad = dc.check(proto, case, cols, True)
                good[name] = got
                say(not bad, f"case-{name}", f"red {fails(cols) or '-'} wanted {sorted(case[4]) or '-'}"
                    + (f" WRONG: {'; '.join(bad)}" if bad else "") + (f" {first(cols)}" if case[4] else ""))
            except Exception as e:  # noqa: BLE001 - a case that cannot run is wrong
                say(False, f"case-{name}", f"{type(e).__name__}: {e}")
        ref = good.get(f"{proto}-good")
        pairs = (("sd-bit-flip-line", "bit"), ("sd-clock-pulse-missing", "edge")) if proto == "sd" else \
            (("iec-bit-flip", "bit"), ("iec-clk-pulse-missing", "edge"), ("iec-early-data", "edge-eoi"))
        for name, what in pairs:
            got = good.get(name)
            say(ref is not None and got != ref, f"{proto}-sigrok-{what}",
                f"one {what} wrong ({name}): the decoder's content "
                f"{'differs from' if got != ref else 'EQUALS'} the good file's "
                f"({len(ref) if ref is not None else None} items good, {len(got) if got is not None else 'error'})")
        for key, row in main_rows.items():
            pw, res, plan = syn.silent(row)
            cols, info, got = judge(proto, row, pw, res, plan, d)
            say(cols["rx"][0] == "FAIL" and cols["rc"][0] == "PASS", f"{proto}-stub-{key}", f"red {fails(cols)}")
        for key in (("D01-nom", "D06-mix", "D07-v1", "D13-none55", "D17-rate100") if proto == "sd" else
                    ("C03-both", "C09-slow-t", "C10-nodev-l", "C13-fast")):
            cols, info, got = hostcal_run(proto, main_rows[key], d)
            say(not fails(cols), f"{proto}-hostcal-{key}", f"red {fails(cols) or '-'} {first(cols) or ''}")
    with open(os.path.join(d, "cal-sigrok.json"), "w") as f:
        json.dump(rec, f, indent=1)
    extra = " sigrok=stand-in (development only, not evidence)" if a.runner else ""
    print(f"D2CAL SUMMARY ok={N['ok']} wrong={N['wrong']}{extra}")
    return 0 if N["wrong"] == 0 and not a.runner else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""W11-JUDGE-C4 calibration on synthetic runs written from PROFILE.md (jtag_synth, swd_synth), through the whole
judge including the third-party decoders (sigrok-cli 0.7.2, libsigrokdecode 0.5.3 jtag / swd; needs the judge
image).
  good     every row of lists/jtag.txt, jtag-opt.txt, swd.txt, swd-opt.txt with the ideal device: every column
           PASS, so sigrok's content = the expected one (its text is kept in cal-sigrok.json)
  stub     every row of the two mandatory lists with a device that never drives: column bits FAIL with rc PASS
           (S14-ab-b, whose one request is wrong: every column PASS)
  sigrok   one bit wrong (a device bit inverted) and one edge wrong (one clock pulse missing; for SWD inside the
           request: a pulse missing while the target shifts its data out moves the target and the decoder alike and
           leaves the content as it was): the decoder's content differs (column sig FAIL; for the JTAG probe's own
           lines column rc)
  pairs    each threshold of PROFILE §2.4 T7 / §3.4 and of the harness at the bound (every column PASS) and one ns
           past it (the column named FAIL; rc PASS unless rc is the column)
  red      one departure from the profile each: the column named FAIL (rc PASS unless rc is the column)
  hostcal  the bench step hostcal's view (the reference device's record put in the chip's place): every column PASS
  drv      (fix 1) the chip's drive over the whole dump: a drive pulse or a release between two clock edges, where
           the level and the enable at every edge are right: column drv FAIL; the drive start and release at the
           edge itself: every column PASS, one ns before it: drv FAIL
  cov      (fix 1) every wrong chip of the coverage table (c4cov.classes(), COVERAGE.md) on the row the table names:
           FAIL in a column of the chip (bits, drv, tim, rx) with rc and hyg PASS
  pts      (fix 2) the generated chips of c4pts.py: every 97th chip of the list that the offline classification
           calls red, and each of the second blind round's 17 chips, on its red row at each rate, with sigrok: the
           columns of the offline run FAIL, rc and hyg PASS (that no chip is uncovered is the offline tests')
  repair 3 (2026-12-23, after the third blind round; column sig of SWD = the decoder on the run against the
  decoder on the correct wire of the row, swd_judge.ref_wire):
  k3       the 44 rows of the round's set d (testers/k3-swd.txt) with the ideal device: every column PASS; the
           decoder does not read the plain request list on exactly the nine rows the round found red; on those
           nine and two others a target bit inverted and a silent target: sig and bits FAIL, rc PASS
  testers  the testers' four rows (testers/rows-*.txt) with the ideal device: every column PASS
  gen      the generator's rows (randrows.py: ten seeds x 20 rows, and four seeds x 20 rows of --ext 1 at the
           lists' longest row length, per protocol) with the ideal device: every column PASS, so on JTAG sigrok's
           content = jtag_spec.expect's on every generator row (the round did not measure it); on SWD also one
           target bit inverted in the middle of the target's bits: bits FAIL, and sig FAIL wherever the decoder
           reads that bit (counted; a bit the decoder does not read is named)
           ; the rows whose correct wire the decoder does not read as the plain request list are named
           (gen-swd-plain: the four the round found red are among them)
  timing   every SWD row of the lists, of set d and of the generator with the target's delay at the first and at
           the last instant of its window (0 ns and half a period less 1 ns): every column PASS
  kept     the kept SWD verdicts of job r4 (raw/bm/r4-*/out/c4/{hostcal,runs,opt}: the decoder's texts of each
           run are kept, most dumps are not): the new column from the kept texts and the correct wire of the row
           = the kept column
  srd      the test tool tests/srd_local.py (the kept decoder source run without sigrok-cli; the offline tests
           use it) gives sigrok-cli's content on every wire decoded in this calibration
Prints 'C4CAL ok|wrong NAME: ...' per case and 'C4CAL SUMMARY ok=N wrong=M'; exit 1 if wrong > 0.
usage: run_cal.py --out DIR"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
REPO = os.path.abspath(os.path.join(PKG, "..", "..", ".."))
sys.path[:0] = [PKG, os.path.join(REPO, "test", "judges"), os.path.join(REPO, "test", "host"),
                os.path.join(PKG, "tests")]
import c4cov  # noqa: E402
import jtag_bus as jb  # noqa: E402
import jtag_judge as jj  # noqa: E402
import jtag_spec as js  # noqa: E402
import jtag_synth as jsy  # noqa: E402
import swd_bus as sb  # noqa: E402
import swd_judge as sj  # noqa: E402
import swd_spec as ss  # noqa: E402
import swd_synth as ssy  # noqa: E402
import srd_local as srd  # noqa: E402

JS = os.path.join(REPO, "docs", "plans", "w11", "judge-c4")
LISTS = os.path.join(JS, "lists")
N = {"ok": 0, "wrong": 0}
SRD = {"n": 0, "differ": []}         # wires decoded by sigrok-cli and by the test tool
REF = {}                             # row line -> the decoder's texts of the correct wire
K3_RED = ("D-R1-s012", "D-v-i8", "D-v-i10", "D-v-i0", "D-v-more", "D-v-fast", "D-R2a-s011", "D-R99-s020",
          "D-Rbeef-s004")            # docs/plans/w11/blind-c4r3/raw/d-console.txt: fails=sig on the right chip


def say(ok, name, detail):
    N["ok" if ok else "wrong"] += 1
    print(f"C4CAL {'ok' if ok else 'wrong'} {name}: {detail}"[:600], flush=True)


def rows(name, spec, base=LISTS):
    out = {}
    for line in open(os.path.join(base, name)):
        t = line.split("#", 1)[0].strip()
        if t:
            r = spec.parse_row(t)
            out[r["key"]] = r
    return out


def run_jtag(row, fault, d):
    pw, res, plan = jsy.synth(row, fault)
    if fault and fault.get("as_refdev"):
        pw, res, plan = jj.hostcal_view(pw, res)
    if fault and fault.get("result"):
        res.update(fault["result"])
    if fault and fault.get("plan"):
        plan.update(fault["plan"])
    bw = jb.view(pw)
    sig = jj.sig_run(bw, d)
    loc = jj.sig_parse([f"0-1 jtag-1: {t}" for t in srd.jtag_lines(*(bw.changes(n) for n in ("tdi", "tdo", "tck",
                                                                                           "tms")))])
    srd_note(f"jtag {row['key']} {fault}", loc == sig)
    cols, _ = jj.judge(pw, row, res, plan, sig)
    return cols, sig["tdo"]


def srd_note(what, same):
    SRD["n"] += 1
    if not same:
        SRD["differ"].append(what)


def swd_ref(row, d):
    """the decoder's texts of the correct wire of the row (once per row)"""
    if row["line"] not in REF:
        REF[row["line"]] = sj.sig_ref(row, d)
        ch, _ = sj.ref_wire(row)
        srd_note(f"swd reference wire of {row['key']}", srd.swd_texts(ch["swclk"], ch["swdio"]) == REF[row["line"]])
    return REF[row["line"]]


def run_swd(row, fault, d):
    pw, res, plan = ssy.synth(row, fault)
    if fault and fault.get("as_refdev"):
        pw, res, plan = sj.hostcal_view(pw, res)
    if fault and fault.get("result"):
        res.update(fault["result"])
    if fault and fault.get("plan"):
        plan.update(fault["plan"])
    bw = sb.view(pw)
    tx = sj.sig_run(bw, d)
    srd_note(f"swd {row['key']} {fault}", srd.swd_texts(bw.changes("swclk"), bw.changes("swdio")) == tx)
    cols, _ = sj.judge(pw, row, res, plan, tx, swd_ref(row, d))
    return cols, tx


def fails(cols):
    return sorted(c for c, v in cols.items() if v[0] == "FAIL")


def first(cols):
    return next((f"{c}: {v[1][0]}" for c, v in cols.items() if v[0] == "FAIL"), "-")


def green(name, runner, row, fault, d):
    c, _ = runner(row, fault, d)
    say(not fails(c), f"{name}-green", f"{fault} fails={','.join(fails(c)) or '-'}"
        + ("" if not fails(c) else f" {first(c)}"))


def red(name, runner, row, fault, col, d):
    c, _ = runner(row, fault, d)
    f = fails(c)
    say(col in f and (col == "rc" or c["rc"][0] == "PASS"), f"{name}-red", f"{fault} want {col} fails="
        f"{','.join(f) or '-'} {c[col][1][0] if c[col][1] else first(c)}")


def pair(name, runner, row, good, bad, col, d):
    green(name, runner, row, good, d)
    red(name, runner, row, bad, col, d)


def pts_cases(ls, d):
    """fix 2: generated chips of c4pts.py and the second blind round's chips through the judge with sigrok"""
    import c4pts
    by = {p: {r["key"]: r for r in ls[p]} for p in ls}
    todo = []
    for proto in ("jtag", "swd"):
        ck = c4pts.Check(proto, ls[proto])
        for i, m in enumerate(c4pts.chips(proto)):
            if i % 97 == 0:
                st, rr, _ = ck.classify(m)
                if st == "red":
                    todo.append((f"pts-{proto}-{i}", proto, m, rr))
    say(len(todo) >= 50, "pts-sample", f"{len(todo)} generated chips, every 97th of the list that the offline "
        "classification calls red")
    muts = {name: m for name, _, _, m in c4pts.T_CHIPS}
    todo += [(f"pts-tester-{name}", proto, muts[name], rr) for name, _, proto, _, rr in c4pts.testers(REPO, ls)]
    for name, proto, m, rr in todo:
        runner, model = (run_jtag, c4pts.PTap) if proto == "jtag" else (run_swd, c4pts.PWire)
        say(len(rr) == 2, name, f"{c4pts.text(m)}: red at {len(rr)} of the 2 rates")
        for rate, (rk, want) in rr.items():
            cols, _ = runner(by[proto][rk], {"model": model, "mut": (rate, m), "row": by[proto][rk]}, d)
            f = fails(cols)
            say(set(want.split(",")) <= set(f) and "rc" not in f and "hyg" not in f, f"{name}-{rate}",
                f"wrong chip {c4pts.text(m)} on {rk}: fails={','.join(f) or '-'} (offline: {want})")


def gen_rows(proto, spec):
    """the generator's rows of the calibration: ten seeds x 20 rows, four seeds x 20 rows of --ext 1"""
    import randrows
    out = []
    for seed in ("1", "1234", "2a", "3c4", "5eed", "7", "99", "abcdef", "beef", "c0de"):
        out += [spec.parse_row(x) for x in randrows.rows(proto, seed, 20)]
    for seed in ("1", "beef", "2a", "c0de"):
        out += [spec.parse_row(x) for x in randrows.rows(proto, seed, 20, 625 if proto == "jtag" else 980, 1)]
    return out


def repair3_cases(jr, sr, d):
    """repair 3: column sig of SWD against the decoder on the correct wire; the generator's rows; the kept texts"""
    tst = os.path.join(JS, "testers")
    k3 = rows("k3-swd.txt", ss, tst)
    plain = []
    for k, row in k3.items():
        cols, tx = run_swd(row, None, d)
        if tx != ss.expect(row)["sig"]:
            plain.append(k)
        say(not fails(cols) and len(tx) > 0, f"k3-{k}", f"sigrok {' | '.join(tx[-4:])} fails="
            f"{','.join(fails(cols)) or '-'}" + ("" if not fails(cols) else f" {first(cols)}"))
    say(sorted(plain) == sorted(K3_RED) and len(k3) == 44, "k3-plain", f"of the {len(k3)} rows the decoder does not "
        f"read the plain request list on {len(plain)}: {' '.join(sorted(plain))}")
    for k in K3_RED + ("D-v-dpidr", "D-R7-s012"):
        row = k3[k]
        chip = [i for i, c in enumerate(ss.expect(row)["cyc"]) if c["chip"] is not None]
        for name, fz in (("bit", {"flip": chip[5]}), ("last-bit", {"flip": chip[-2]}), ("silent", {"silent": "all"})):
            cols, _ = run_swd(row, fz, d)
            f = fails(cols)
            say("sig" in f and "bits" in f and "rc" not in f, f"k3-red-{name}-{k}", f"{fz} fails={','.join(f) or '-'}")
    for name, spec, runner in (("rows-jtag.txt", js, run_jtag), ("rows-swd.txt", ss, run_swd)):
        for k, row in rows(name, spec, tst).items():
            green(f"testers-{k}", runner, row, None, d)
    gj, gs = gen_rows("jtag", js), gen_rows("swd", ss)
    for row in gj:
        cols, tdo = run_jtag(row, None, d)
        say(not fails(cols) and tdo == js.expect(row)["sig_tdo"], f"gen-jtag-{row['key']}",
            f"{len(row['cyc'])} cycles, {len(tdo)} scans fails={','.join(fails(cols)) or '-'}"
            + ("" if not fails(cols) else f" {first(cols)}"))
    unread = []
    for row in gs:
        cols, tx = run_swd(row, None, d)
        say(not fails(cols) and len(tx) > 0, f"gen-swd-{row['key']}", f"{len(tx)} texts fails="
            f"{','.join(fails(cols)) or '-'}" + ("" if not fails(cols) else f" {first(cols)}"))
        chip = [i for i, c in enumerate(ss.expect(row)["cyc"]) if c["chip"] is not None]
        cols, _ = run_swd(row, {"flip": chip[len(chip) // 2]}, d)
        f = fails(cols)
        say("bits" in f and "rc" not in f, f"gen-swd-bit-{row['key']}", f"cycle {chip[len(chip) // 2]} inverted: "
            f"fails={','.join(f) or '-'}")
        if "sig" not in f:
            unread.append(row["key"])
    odd = sorted(r["key"] for r in gs if REF[r["line"]] != ss.expect(r)["sig"])
    say({"R1-s012", "R2a-s011", "R99-s020", "Rbeef-s004"} <= set(odd), "gen-swd-plain", f"of the {len(gs)} generator "
        f"rows the decoder does not read the correct wire as the plain request list on {len(odd)} (the round's "
        f"four among them; each PASS above): {' '.join(odd)}")
    say(len(unread) <= len(gs) // 20, "gen-swd-bit-sig", f"one target bit inverted on {len(gs)} generator rows: "
        f"column sig FAIL on {len(gs) - len(unread)}; not read by the decoder on: {' '.join(unread) or '(none)'}")
    n = bad = 0
    for row in list(sr.values()) + list(k3.values()) + gs:
        for dl in (0, row["swclk_ns"] // 2 - 1):
            cols, _ = run_swd(row, {"delay_ns": dl}, d)
            n += 1
            if fails(cols):
                bad += 1
                say(False, f"timing-{row['key']}-{dl}", f"fails={','.join(fails(cols))} {first(cols)}")
    say(bad == 0 and n > 700, "timing", f"{n} runs (every SWD row of the lists, of set d and of the generator, the "
        f"target's delay 0 ns and half a period less 1 ns): {n - bad} with every column PASS")
    # the kept verdicts of job r4: the run's texts are kept; the new column from them = the kept column
    n = same = 0
    base = os.path.join(JS, "raw", "bm")
    for job in sorted(x for x in os.listdir(base) if x.startswith("r4-")):
        for sub in ("hostcal", "runs", "opt"):
            top = os.path.join(base, job, "out", "c4", sub)
            for key in sorted(os.listdir(top)) if os.path.isdir(top) else []:
                try:
                    v = json.load(open(os.path.join(top, key, "verdict.json")))
                    tx = json.load(open(os.path.join(top, key, "sigrok.json")))
                except (OSError, ValueError):
                    continue
                if v.get("proto") != "swd" or not isinstance(tx, list):
                    continue
                n += 1
                now = bool(sj.sig_findings(tx, swd_ref(ss.parse_row(v["row"]), d)))
                if now == ("sig" in (v.get("fails") or [])):
                    same += 1
                else:
                    say(False, f"kept-{sub}-{key}", f"kept fails={v.get('fails')}, column sig now "
                        f"{'FAIL' if now else 'PASS'}")
    say(n == same and n > 100, "kept", f"{n} kept SWD verdicts of job r4 (hostcal, stub rows, optional rows): column "
        f"sig from the kept texts and the correct wire = the kept column in {same}")


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    d = a.out
    os.makedirs(d, exist_ok=True)
    rec = {}
    # ------------------------------------------------ JTAG
    jr = dict(rows("jtag.txt", js), **rows("jtag-opt.txt", js))
    for k, row in jr.items():
        cols, tdo = run_jtag(row, None, d)
        rec[f"jtag-{k}"] = {"sigrok_tdo": tdo, "fails": fails(cols)}
        say(not fails(cols) and tdo == js.expect(row)["sig_tdo"] and len(tdo) > 0, f"jtag-good-{k}",
            f"sigrok {' | '.join(t.split(': ', 1)[1].split(' ', 1)[1] for t in tdo)} "
            f"fails={','.join(fails(cols)) or '-'}" + ("" if not fails(cols) else f" {first(cols)}"))
    for k, row in rows("jtag.txt", js).items():
        cols, _ = run_jtag(row, {"silent": True}, d)
        say("bits" in fails(cols) and cols["rc"][0] == "PASS", f"jtag-stub-{k}", f"fails={','.join(fails(cols))}")
    j01, j03, j09, j16 = jr["J01-id"], jr["J03-ir"], jr["J09-fast"], jr["J16-opt-3m3"]
    good = run_jtag(j03, None, d)[1]
    for name, fz, col in (("bit", {"flip": 20}, "sig"), ("bit-ir", {"flip": 11}, "sig"),
                          ("edge", {"drop_rise": 21}, "sig"), ("edge-probe", {"drop_rise": 21}, "rc")):
        cols, tdo = run_jtag(j03, fz, d)
        say(cols[col][0] == "FAIL" and tdo != good, f"jtag-sigrok-{name}", f"{fz} {col} {cols[col][1][:1]}")
    for k, row, half in (("1000", j01, 500), ("500", j09, 250), ("400", jr["J15-opt-2m5"], 200), ("300", j16, 150)):
        pair(f"jtag-T7-setup-{k}", run_jtag, row, {"delay_ns": half - js.SETUP_MIN},
             {"delay_ns": half - js.SETUP_MIN + 1}, "tim", d)
    pair("jtag-T7-after-fall", run_jtag, j01, {"delay_ns": 0}, {"delay_ns": -1}, "tim", d)
    pair("jtag-T7-one-change", run_jtag, j01, {"delay_cycle": 20, "delay_ns_at": 496},
         {"delay_cycle": 20, "delay_ns_at": 497}, "tim", d)
    pair("jtag-T4-release", run_jtag, j03, {"release_late": 0}, {"release_late": 1}, "drv", d)
    pair("jtag-T4-enable", run_jtag, j03, {"enable_early": 0}, {"enable_early": 1}, "drv", d)
    pair("jtag-probe-set", run_jtag, j03, {"probe_late": (10, 1)}, {"probe_late": (10, 2)}, "rc", d)
    for name, fz, col in (("never-released", {"oe_always": True}, "drv"), ("other-pad", {"quiet": "uo_out_3"}, "drv"),
                          ("other-oe", {"quiet": "uio_oe_1"}, "drv"), ("bypass-captures-1", {"bypass_one": True}, "bits"),
                          ("ir-not-updated", {"no_ir_update": True}, "bits"), ("tms", {"tms_flip": 7}, "rc"),
                          ("tdi", {"tdi_flip": 12}, "rc"), ("rx-missing", {"rx_words": [0x800F]}, "rx"),
                          ("rx-extra", {"rx_words": [0x800F, 0x800E, 0x800E]}, "rx"),
                          ("rx-not-a-record", {"rx_words": [0x800F, 0x000E]}, "rx"),
                          ("rx-wrong-value", {"rx_words": [0x800F, 0x800C]}, "rx"),
                          ("flags-ill", {"result": {"finish": {"flags": 0x10, "chip_stat": 0, "hif_err": 0}}}, "hyg"),
                          ("core1-overrun", {"result": {"finish": {"flags": 0, "chip_stat": 0, "hif_err": 0,
                                                                   "cores": {"1": 8}}}}, "hyg"),
                          ("push-action", {"plan": {"actions": [{"at": 100, "op": "push", "words": [1]}]}}, "hyg"),
                          ("not-complete", {"result": {"complete": False, "error": "x"}}, "rc")):
        red(f"jtag-{name}", run_jtag, j03, fz, col, d)
    for k in ("J03-ir", "J05-pause", "J09-fast", "J14-opt-irrst"):
        green(f"jtag-hostcal-{k}", run_jtag, jr[k], {"as_refdev": True}, d)
    # ------------------------------------------------ SWD
    sr = dict(rows("swd.txt", ss), **rows("swd-opt.txt", ss))
    for k, row in sr.items():
        cols, tx = run_swd(row, None, d)
        rec[f"swd-{k}"] = {"sigrok": tx, "fails": fails(cols)}
        say(not fails(cols) and tx == ss.expect(row)["sig"] and len(tx) > 0, f"swd-good-{k}",
            f"sigrok {' | '.join(tx)} fails={','.join(fails(cols)) or '-'}" + ("" if not fails(cols)
                                                                              else f" {first(cols)}"))
    for k, row in rows("swd.txt", ss).items():
        cols, _ = run_swd(row, {"silent": "all"}, d)
        if k == "S14-ab-b":
            say(not fails(cols), f"swd-stub-{k}", f"fails={','.join(fails(cols)) or '-'} (silence is right here)")
        else:
            say("bits" in fails(cols) and cols["rc"][0] == "PASS", f"swd-stub-{k}", f"fails={','.join(fails(cols))}")
    s01, s02, s04, s06, s08, s12 = (sr[k] for k in ("S01-id", "S02-ctrl", "S04-wderr", "S06-par", "S08-park",
                                                     "S12-fast"))
    good = run_swd(s02, None, d)[1]
    for name, fz in (("bit", {"flip": 80}), ("bit-ack", {"flip": 72}), ("bit-parity", {"flip": 107}),
                     ("edge", {"drop_cycle": 70})):
        cols, tx = run_swd(s02, fz, d)
        say(cols["sig"][0] == "FAIL" and tx != good, f"swd-sigrok-{name}", f"{fz} sig {cols['sig'][1][:1]}")
    for k, row, half in (("1000", s01, 500), ("500", s12, 250), ("400", sr["S15-opt-2m5"], 200),
                         ("300", sr["S16-opt-3m3"], 150)):
        pair(f"swd-tim-before-fall-{k}", run_swd, row, {"delay_ns": half - 1}, {"delay_ns": half}, "tim", d)
    pair("swd-tim-after-rise", run_swd, s01, {"delay_ns": 0}, {"delay_ns": -1}, "tim", d)
    pair("swd-tim-one-change", run_swd, s01, {"delay_cycle": 87, "delay_ns_at": 499},
         {"delay_cycle": 87, "delay_ns_at": 500}, "tim", d)
    pair("swd-release", run_swd, s02, {"release_late": 0}, {"release_late": 1}, "drv", d)
    pair("swd-start", run_swd, s02, {"start_early": 0}, {"start_early": 1}, "drv", d)
    pair("swd-host-set", run_swd, s02, {"host_late": (70, 1)}, {"host_late": (70, 2)}, "rc", d)
    for name, row, fz, col in (("other-pad", s02, {"quiet": "uo_out_0"}, "drv"),
                               ("other-oe", s02, {"quiet": "uio_oe_0"}, "drv"),
                               ("answers-wrong-parity", s06, {"answer_errors": True}, "drv"),
                               ("answers-park-0", s08, {"answer_errors": True}, "drv"),
                               ("ctrlstat-not-stored", s02, {"no_store": True}, "bits"),
                               ("wdataerr-not-kept", s04, {"no_sticky": True}, "bits"),
                               ("no-answer-after-line-reset", s08, {"no_recover": True}, "bits"),
                               ("no-answer", s02, {"silent": 1}, "bits"),
                               ("host-bit", s02, {"host_flip": 66}, "rc"),
                               ("host-holds", s02, {"host_holds": 75}, "rc"),
                               ("rx-missing", s02, {"rx_words": []}, "rx"),
                               ("rx-header-alone", s02, {"rx_words": [0x8001, 0, 0x5000, 0x8001, 0, 0x1000,
                                                                      0x8001]}, "rx"),
                               ("rx-halves-swapped", s02, {"rx_words": [0x8001, 0x5000, 0, 0x8001, 0x1000, 0]}, "rx"),
                               ("rx-wrong-register", s02, {"rx_words": [0x8002, 0, 0x5000, 0x8001, 0, 0x1000]}, "rx"),
                               ("hif-err", s02, {"result": {"finish": {"flags": 0, "chip_stat": 0, "hif_err": 2}}},
                                "hyg"),
                               ("push-action", s02, {"plan": {"actions": [{"at": 5, "op": "push", "words": [0]}]}},
                                "hyg"),
                               ("peer-not-done", s02, {"result": {"peer": {"done": False, "error": "x"}}}, "rc")):
        red(f"swd-{name}", run_swd, row, fz, col, d)
    for k in ("S02-ctrl", "S04-wderr", "S09-min", "S12-fast", "S16-opt-3m3"):
        green(f"swd-hostcal-{k}", run_swd, sr[k], {"as_refdev": True}, d)
    # ------------------------------------------------ fix 1: the drive over the whole dump (PROFILE §2.9, §3.10)
    for name, fz in (("pulse-idle", {"pulse": (5, 100, 200, 1)}), ("pulse-idle-0", {"pulse": (5, 100, 200, 0)}),
                     ("pulse-1ns", {"pulse": (5, 495, 1, 1)}), ("pulse-before-run", {"pulse": (-1, -20000, 25, 1)}),
                     ("pulse-after-run", {"pulse": (75, 3000, 25, 1)}), ("gap-in-scan", {"gap": (20, 200, 100)}),
                     ("gap-1ns", {"gap": (10, 150, 1)}), ("second-enable", {"gap": (9, 150, 100)})):
        red(f"jtag-drv-{name}", run_jtag, j03, fz, "drv", d)
    pair("jtag-drv-enable-at-fall", run_jtag, j03, {"delay_cycle": 9, "delay_ns_at": 0},
         {"delay_cycle": 9, "delay_ns_at": -1}, "drv", d)
    pair("jtag-drv-release-at-fall", run_jtag, j03, {"delay_cycle": 13, "delay_ns_at": 0},
         {"delay_cycle": 13, "delay_ns_at": -1}, "drv", d)
    for name, fz in (("pulse-no-answer", {"pulse": (126, 100, 125, 1)}), ("pulse-no-answer-0", {"pulse": (126, 100, 125, 0)}),
                     ("pulse-1ns", {"pulse": (126, 0, 1, 1)}), ("pulse-turnaround", {"pulse": (109, 100, 100, 1)}),
                     ("pulse-before-run", {"pulse": (-1, -20000, 25, 1)}), ("gap-in-data", {"gap": (80, 200, 100)}),
                     ("gap-1ns", {"gap": (73, 150, 1)}), ("second-start", {"gap": (72, 150, 100)})):
        red(f"swd-drv-{name}", run_swd, s06, fz, "drv", d)
    pair("swd-drv-start-at-rise", run_swd, s06, {"delay_cycle": 72, "delay_ns_at": 0},
         {"delay_cycle": 72, "delay_ns_at": -1}, "drv", d)
    pair("swd-drv-release-at-rise", run_swd, s06, {"delay_cycle": 108, "delay_ns_at": 0},
         {"delay_cycle": 108, "delay_ns_at": -1}, "drv", d)
    # ------------------------------------------------ fix 1: the wrong chips of the coverage table
    ls = c4cov.lists(REPO)
    for c in c4cov.classes():
        runner, model = (run_jtag, c4cov.MTap) if c["proto"] == "jtag" else (run_swd, c4cov.MWire)
        by = {r["key"]: r for r in ls[c["proto"]]}
        for k in c["rows"]:
            for m in c["muts"]:
                cols, _ = runner(by[k], {"model": model, "mut": m, "row": by[k]}, d)
                f = fails(cols)
                say(bool(set(f) & {"bits", "drv", "tim", "rx"}) and "rc" not in f and "hyg" not in f,
                    f"cov-{c['id']}", f"wrong chip {c4cov.mut_text(m)} on {k}: fails={','.join(f) or '-'}")
    pts_cases(ls, d)
    repair3_cases(jr, sr, d)
    say(not SRD["differ"] and SRD["n"] > 2000, "srd", f"{SRD['n']} wires decoded by sigrok-cli and by the test tool "
        f"tests/srd_local.py: {SRD['n'] - len(SRD['differ'])} with the same content"
        + ("" if not SRD["differ"] else f"; differ: {'; '.join(SRD['differ'][:5])}"))
    rec["sig-ref"] = REF
    with open(os.path.join(d, "cal-sigrok.json"), "w") as f:
        json.dump(rec, f, indent=1)
    print(f"C4CAL SUMMARY ok={N['ok']} wrong={N['wrong']}")
    return 0 if N["wrong"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

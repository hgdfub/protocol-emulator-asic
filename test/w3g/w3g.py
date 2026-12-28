#!/usr/bin/env python3
"""W3-G summary helper (W3 plan row W3-G, decision 19): reads one part's bm-run output (the step segments that
test/w3g/parts.sh prints, and the bm-run line) and the files it fetched, judges it against the expected results of
the accepted receipts, and prints the final table. run_all.sh calls it; tests: tests/test_w3g.py.

usage: w3g.py judge PART PARTDIR      PARTDIR/output.txt (bm-run stdout), PARTDIR/fetched/ -> PARTDIR/result.json
       w3g.py table OUTDIR PART...    the table of OUTDIR/<part>/result.json; exit 0 iff every part is PASS

Expected results and where they come from (each step must also end with rc=0, and the bm-run line with rc=0):
  model   SUMMARY: 497 tests, 497 passed, 0 failed: 485 of model delivery 9 (model/delivery9.txt, model/ = 763ce688,
          merged in eabc666; docs/plans/w4-model9/raw/run-b.txt) + 12 in model/test/t_d10.ml (W6-M1 delivery 10, commit
          02744004d); 497/497 in docs/plans/w9/qd/raw/w3g-20261218060711 (W9-QD-Q1 (a), 2026-12-18). Was 485 until
          2026-12-18; 470, delivery 8, until 2026-11-23: W4 ruling 90; 457, delivery 6, until 2026-11-19: W4 ruling 8
  tools   modelrun U1 docs/plans/w3-modelrun-tdd/u1-repair.txt (37/37); B3 b3-green.txt and u1-repair.txt (32/32,
          --rs1sim); rs1 docs/plans/w3-rs1-tdd/green-draft2.txt (26/26); ditto docs/plans/w3-wp8a-tdd/
          main-session-after-q14.txt (OCaml 100/100; Python 52/52 since the W7-R4M encoder chain tests, commit
          4c715790f, W9-QD-Q1 (a); was 36/36); drand seed tool docs/plans/w3-drand-tdd/green.txt
          (34 tests OK); fw/host docs/plans/w3-host-tdd/b10-green.txt (30, 18, 18 tests OK)
  drand   docs/plans/w3-drand-bls/green-final-and-mutants.txt (22 PASS lines, ALL PASS; image protoemu-drand:w3)
  judges  test/judges/tests counts of docs/plans/w3-wp8b-tdd/q14-run-1.txt step judges (19, 16, 21, 24, 21, 8, 25,
          26, 66); batch-1 calibration 150/150 and USB batch-2 44/44 (docs/plans/2026-11-15-w3-wp8b-receipt.md B6,
          docs/plans/2026-11-14-g1-usb-receipt.md section 2); the WP8b batch-A runner 221/221 (WP8b receipt; its
          command line and summary line are configuration, see README); ledger_check 0 MISMATCH
          (docs/plans/w3-judges-tdd/n12-ledger.txt)
  usb     docs/plans/2026-11-14-g1-usb-receipt.md section 1 (90/90; 106 words <= 204)
  wp8b    docs/plans/2026-11-15-w3-wp8b-receipt.md, docs/plans/w3-wp8b-tdd/q14-run-1.txt (114/114, 40/40, 62/62);
          the first list 119/119 since the 5 G-C rows of W9-Q28R (commit eafd45022), W9-QD-Q1 (a)
  w3p     docs/plans/2026-11-15-predefect-model-receipt.md (4/4 match the pre-registration)
  wp8a    docs/plans/w3-wp8a-tdd/final-run.txt (runs: 103; recorded and replayed: 102; not run: 1 (hosterr);
          with a mismatch: 0)
  rs1     docs/plans/w3-rs1-tdd/README.md: the development seed text 1, all 19 settings, rs1-counts official counts
          (rs1run defaults): every failure counter 0 and 50 programs per setting (unjudged instances are reported,
          not failures: QR6)
"""
import json
import pathlib
import re
import sys

PARTS = ("model", "tools", "drand", "judges", "usb", "wp8b", "w3p", "wp8a", "rs1")
# test_usb_line 21 -> 26: five tests added with the W9-Q8 (a) jitter reading (owner 2026-12-17; commit 961e7b158)
JUDGE_FILES = {"test_i2c_timing": 19, "test_n12_spi_keep": 16, "test_n13_i2c_sda_hold": 13, "test_pads": 21,
               "test_uart_annot": 24,
               "test_usb_line": 26, "test_usb_resample": 8, "test_vcd1": 25, "test_wp8b_ext": 26, "test_wp8b_new": 66}


def _ran(n):
    return {"must": [rf"^Ran {n} tests? in ", r"^OK$"]}


EXPECT = {
    # model 497 = 485 (delivery 9) + 12 of model/test/t_d10.ml, commit 02744004d (W9-QD-Q1 (a); was 485)
    "model": {"model-build": {}, "model-tests": {"must": [r"^SUMMARY: 497 tests, 497 passed, 0 failed$"]}},
    "tools": {"tools-build": {},
              "modelrun-u1": {"must": [r"^SUMMARY: 37 tests, 37 passed, 0 failed$"]},
              "modelrun-b3": {"must": [r"^SUMMARY: 32 tests, 32 passed, 0 failed$"]},
              "rs1-tests": {"must": [r"^SUMMARY: 26 tests, 26 passed, 0 failed$"]},
              # ditto Python 52: encoder chain tests of commit 4c715790f (W9-QD-Q1 (a); was 36)
              "ditto-tests": {"must": [r"^SUMMARY: 100 tests, 100 passed, 0 failed$",
                                       r"^SUMMARY: 52 tests, 52 passed, 0 failed$"]},
              "drand-seed-tests": _ran(34), "host-words": _ran(30), "host-hostif-b10": _ran(18),
              "host-hostif": _ran(18)},
    "drand": {"verify-bls-tests": {"must": [r"^ALL PASS$"], "forbid": [r"^FAIL"], "count": (r"^PASS ", 26)}},
    "judges": dict({f"judges-{k}": _ran(v) for k, v in JUDGE_FILES.items()},
                   **{"cal-batch1": {"must": [r"^summary: 150 agree, 0 disagree$"]},
                      "cal-usb-batch2": {"must": [r"^summary: 44 agree, 0 disagree$"]},
                      "cal-wp8b-a": {"dynamic": True},
                      "ledger": {"must": [r"^SUMMARY \{"], "forbid": [r"^MISMATCH "]}}),
    "usb": {"usb-matrix": {"must": [r"^runs: 90, cells PASS 90, FAIL 0;"]},
            "usb-count": {"must": [r'"program":"c1_usb_device".*"total_words":106\b', r"^count_table rc=0$"]}},
    # wp8b first list 119 = 114 + 5 G-C rows of commit eafd45022 (W9-QD-Q1 (a); was 114)
    "wp8b": {"wp8b": {"must": [r"^runs: 119, PASS 119, FAIL 0;", r"^runs: 40, PASS 40, FAIL 0;",
                               r"^runs: 62, PASS 62, FAIL 0;", r"^ca rc=0$", r"^test_hygiene rc=0$",
                               r"^mutants_hygiene rc=0$", r"^count_table rc=0$"]}},
    "w3p": {"w3p": {"must": [r"^W3-P: 4/4 runs match the pre-registration$", r"^test_predefect rc=0$",
                             r"^mutants_predefect rc=0$"]}},
    "wp8a": {"wp8a-runs": {"must": [r"^runs: 103; recorded and replayed: 102; not run: 1; with a mismatch: 0$",
                                    r"^runs rc=0 "]}},
    "rs1": {"rs1-build": {}, "rs1-run": {}},
}
RS1_SETTINGS = ("G00", "G14", "G52", "U3M50", "U3M40", "U1M50", "U1M40", "U115k50", "U115k40", "I2CmS50", "I2CmS40",
                "I2CmF50", "I2CmF40", "I2CsS50", "I2CsS40", "I2CsF50", "I2CsF40", "SPIs50", "SPIs40")
RS1_SEED = "87436e0e9b1485229c7ca364a8a49e4546e70fade54152f8131857c3f84facfe"   # SHA-256("protoemu W3-R RS-1 development run 1")
RS1_ZERO = ("rejected", "selffed_divergences", "selffed_not_ok", "out_missed", "out_report_set_differs",
            "in_false_reports", "errors", "vcheck_failed", "latch_inconsistent", "oracle_disagrees", "od_false_reports",
            "od_errors")
RS1_PROGRAMS = 50
_STEP = re.compile(r"^=== W3G STEP (\S+)")
_END = re.compile(r"^=== W3G END (\S+) rc=(-?\d+)")
_BM = re.compile(r"^bm-run: container rc=(\d+) lock_wait_s=(\d+) wall_s=(\d+) image=(\S+) name=(\S+)")


def segments(text):
    """{step: {"lines": [...], "rc": int or None}} from the markers of parts.sh."""
    out, cur = {}, None
    for line in text.splitlines():
        m = _STEP.match(line)
        if m:
            cur = m.group(1)
            out[cur] = {"lines": [], "rc": None}
            continue
        m = _END.match(line)
        if m and m.group(1) in out:
            out[m.group(1)]["rc"] = int(m.group(2))
            cur = None
            continue
        if cur is not None:
            out[cur]["lines"].append(line)
    return out


def bm_line(text):
    for line in text.splitlines():
        m = _BM.match(line)
        if m:
            return {"rc": int(m.group(1)), "lock_wait_s": int(m.group(2)), "wall_s": int(m.group(3)),
                    "image": m.group(4), "name": m.group(5)}
    return None


def step_findings(name, seg, exp):
    out = []
    lines = seg["lines"]
    if any(l.startswith("NOT CONFIGURED") for l in lines):
        return [f"{name}: NOT CONFIGURED ({next(l for l in lines if l.startswith('NOT CONFIGURED'))})"]
    if seg["rc"] != 0:
        out.append(f"{name}: rc={seg['rc']}")
    must = list(exp.get("must", []))
    if exp.get("dynamic"):
        dyn = [l[len("W3G-EXPECT: "):] for l in lines if l.startswith("W3G-EXPECT: ")]
        if not dyn:
            out.append(f"{name}: no W3G-EXPECT line (the expected summary of this step is configuration)")
        must += dyn
        lines = [l for l in lines if not l.startswith("W3G-EXPECT: ")]
    for rx in must:
        if not any(re.search(rx, l) for l in lines):
            out.append(f"{name}: no line matches {rx}")
    for rx in exp.get("forbid", []):
        bad = [l for l in lines if re.search(rx, l)]
        if bad:
            out.append(f"{name}: {len(bad)} line(s) match {rx}, first: {bad[0][:160]}")
    if "count" in exp:
        rx, n = exp["count"]
        got = sum(1 for l in lines if re.search(rx, l))
        if got != n:
            out.append(f"{name}: {got} lines match {rx}, expected {n}")
    return out


def rs1_findings(rep):
    out = []
    if rep.get("seed") != RS1_SEED:
        out.append(f"seed {rep.get('seed')}, expected {RS1_SEED} (the development text 1)")
    got = {s.get("setting"): s for s in rep.get("settings", [])}
    for sid in RS1_SETTINGS:
        s = got.get(sid)
        if s is None:
            out.append(f"{sid}: not in the report")
            continue
        if s.get("programs") != RS1_PROGRAMS:
            out.append(f"{sid}: programs = {s.get('programs')}, expected {RS1_PROGRAMS}")
        for k in RS1_ZERO:
            if s.get(k) != 0:
                out.append(f"{sid}: {k} = {s.get(k)}")
    extra = sorted(set(got) - set(RS1_SETTINGS))
    if extra:
        out.append(f"settings not expected: {extra}")
    return out


def judge(part, text, fetched):
    out = []
    bm = bm_line(text)
    if bm is None:
        out.append("no bm-run line")
    elif bm["rc"] != 0:
        out.append(f"bm-run: container rc={bm['rc']}")
    seg = segments(text)
    for name, exp in EXPECT[part].items():
        if name not in seg:
            out.append(f"{name}: step missing from the output")
            continue
        out += step_findings(name, seg[name], exp)
    if part == "judges":
        out += [f"{k}: a test file without an expectation (add its count from a receipt)" for k in seg
                if k.startswith("judges-") and k not in EXPECT["judges"]]
    if part == "rs1":
        p = pathlib.Path(fetched) / "out" / "rs1" / "report.json" if fetched is not None else None
        if p is None or not p.exists():
            out.append(f"rs1: no report.json at {p}")
        else:
            out += [f"rs1: {f}" for f in rs1_findings(json.loads(p.read_text()))]
    return out


def table(rows):
    lines = [f"{'part':8} {'result':6} {'wall_s':>7} {'lock_wait_s':>11}  first finding"]
    for r in rows:
        f = r.get("findings") or []
        lines.append(f"{r['part']:8} {r['result']:6} {str(r.get('wall_s')):>7} {str(r.get('lock_wait_s')):>11}  "
                     + (f[0] if f else "-") + (f" (+{len(f) - 1} more)" if len(f) > 1 else ""))
    ok = bool(rows) and all(r["result"] == "PASS" for r in rows)
    lines.append(f"W3-G: {'PASS' if ok else 'FAIL'} ({sum(r['result'] == 'PASS' for r in rows)} of {len(rows)} parts pass)")
    return "\n".join(lines) + "\n", ok


def main(argv):
    if len(argv) == 3 and argv[0] == "judge":
        part, d = argv[1], pathlib.Path(argv[2])
        text = (d / "output.txt").read_text(errors="replace") if (d / "output.txt").exists() else ""
        f = judge(part, text, d / "fetched")
        bm = bm_line(text) or {}
        res = {"part": part, "result": "FAIL" if f else "PASS", "wall_s": bm.get("wall_s"),
               "lock_wait_s": bm.get("lock_wait_s"), "bm_run": bm, "findings": f}
        (d / "result.json").write_text(json.dumps(res, indent=1))
        print(f"PART {part}: {res['result']}" + "".join(f"\n  {x}" for x in f))
        return 0 if not f else 1
    if len(argv) >= 2 and argv[0] == "table":
        d = pathlib.Path(argv[1])
        rows = []
        for part in argv[2:]:
            p = d / part / "result.json"
            rows.append(json.loads(p.read_text()) if p.exists() else
                        {"part": part, "result": "FAIL", "findings": ["no result.json (part not run)"]})
        text, ok = table(rows)
        print(text, end="")
        return 0 if ok else 1
    print(__doc__.splitlines()[3:6], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

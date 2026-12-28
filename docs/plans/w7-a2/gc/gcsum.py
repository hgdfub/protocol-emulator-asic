#!/usr/bin/env python3
"""W7-A2 G-C gate (role 乙; docs/plans/w7-a2/README.md §G-C summary line); W7-A1d: burst-only rows (isa 10.7.3).

usage: gcsum.py --list LIST --runs RUNSDIR [--plant-skip KEY] [--burst BURSTLIST] [--receipt FILE]
                [--plant-burst-red KEY] [--no-derive-check] [--verify-line FILE] [--verify-receipt FILE]
LIST: one row per line, 'KEY RUN [options of run-gc.sh]' ('#' comments); RUNSDIR/KEY/verdict.json is the row's
verdict (gc_judge.py; as_wanted = the row's outcome is the wanted one: pass for a matrix test, red with its target
judge for a calibration row). A listed row without a readable verdict is a skip; a verdict directory not listed is
an extra. --plant-skip KEY (the v1:277 calibration): KEY's verdict is ignored, as if the run had been skipped.

W7-A1d (docs/plans/w7-a1d/README.md §4): BURSTLIST (default lists/burst.txt, written by burstset.py) names the
burst-only UART rows with their reason. A listed row named there is judged by gcburst.row_verdict (its W3 sustained
columns n1, n3 recorded, not gated; every other W3 column, the run hygiene rc/ill/rej and the burst check gate),
never by its sustained verdict, and is labelled burst-only even when that verdict passes. The gate first derives the
burst set of the listed UART rows itself (burstset.classify) and is red if BURSTLIST disagrees with it on any listed
row, in a key or in a reason (U, clock, citation; W7-A1d rework F2, ruling W7-45); --no-derive-check turns this
off (offline tests only; the summary then says derive_check=off).
--plant-burst-red KEY (calibration, run-gc.sh gate): the burst check of burst-only row KEY reads its run plus one
stated bad input (gcburst.burst_check plant=True); the summary must then be red naming KEY.
--receipt FILE: one TSV row per listed row (key, class, reason - from the derivation, never copied from BURSTLIST -,
W3 verdict, sustained columns recorded, burst check, gate verdict, first finding).
--verify-line FILE, --verify-receipt FILE (rework G6): recompute the summary line and the receipt from the same inputs
and compare them with a kept line (the first GC SUMMARY line of FILE) and a kept receipt; prints
'GC VERIFY line=match|differ|missing receipt=match|differ verdict=OK|FAIL' and exits 1 on any difference.
Prints one line
  GC SUMMARY listed=N pass=P fail=F skip=S extra=E burst=K verdict=OK|FAIL [planted_skip=KEY] [fails=..] [skips=..]
and exits 0 only on verdict=OK (every listed row as wanted, no skip, no extra); 2 on a usage error."""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gcplan  # noqa: E402
import burstset  # noqa: E402
import gcburst  # noqa: E402

UART_ROW = re.compile(r"^W-0[1-8][a-z]?\.")


def read_list(path):
    keys = []
    with open(path) as f:
        for line in f:
            t = line.split("#", 1)[0].split()
            if t:
                keys.append(t[0])
    return keys


def derived_reasons(keys):
    """{listed UART row: its derived class and reason} (burstset.classify, burstset.reason); unparsable rows -> problems"""
    out, prob = {}, []
    for k in keys:
        if not UART_ROW.match(k):
            continue
        try:
            r = burstset.classify(k)
        except ValueError as e:
            prob.append(str(e))
            continue
        out[k] = (r["cls"], burstset.reason(r) if r["cls"] == "burst" else "-")
    return out, prob


def derive_check(keys, burst):
    """the listed UART rows' burst set and reasons (burstset) against BURSTLIST restricted to the listed rows ->
    problems (W7-A1d rework F2, ruling W7-45: keys and the reason text, i.e. U, clock and the isa citation)"""
    der, out = derived_reasons(keys)
    derived = {k for k, (cls, _) in der.items() if cls == "burst"}
    named = set(burst) & set(keys)
    if derived - named:
        out.append(f"burst list lacks {','.join(sorted(derived - named))}")
    if named - derived:
        out.append(f"burst list names sustained rows {','.join(sorted(named - derived))}")
    for k in sorted(derived & named):
        if burst[k] != der[k][1]:
            out.append(f"reason of {k}: list {burst[k]!r}, derivation {der[k][1]!r}")
    return out


def verify(line, receipt_text, a):
    """--verify-line / --verify-receipt (W7-A1d rework G6): the kept GC SUMMARY line (the first in the file) and the kept
    receipt must equal what this gate computes now from the same inputs -> (ok, text)"""
    parts, ok = [], True
    if a.verify_line:
        try:
            kept = [x.rstrip("\n") for x in open(a.verify_line) if x.startswith("GC SUMMARY")]
        except OSError as e:
            kept, ok = [], False
            parts.append(f"line=unreadable({e})")
        if not kept:
            if ok:
                parts.append("line=missing")
            ok = False
        elif kept[0] != line:
            ok = False
            parts.append("line=differ")
            parts.append(f"kept={kept[0]!r}")
        else:
            parts.append("line=match")
    if a.verify_receipt:
        try:
            kept_r = open(a.verify_receipt).read()
        except OSError as e:
            kept_r = None
            parts.append(f"receipt=unreadable({e})")
            ok = False
        if kept_r is not None:
            if kept_r != receipt_text:
                ok = False
                kl, nl = kept_r.splitlines(), receipt_text.splitlines()
                first = next((i for i in range(max(len(kl), len(nl)))
                              if (kl[i] if i < len(kl) else None) != (nl[i] if i < len(nl) else None)), None)
                parts.append(f"receipt=differ first_line={first}")
            else:
                parts.append("receipt=match")
    return ok, "GC VERIFY " + " ".join(parts) + f" verdict={'OK' if ok else 'FAIL'}"


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", required=True)
    ap.add_argument("--runs", required=True)
    ap.add_argument("--plant-skip", default="")
    ap.add_argument("--burst", default=os.path.join(HERE, "lists", "burst.txt"))
    ap.add_argument("--receipt", default="")
    ap.add_argument("--no-derive-check", action="store_true")
    ap.add_argument("--plant-burst-red", default="")
    ap.add_argument("--verify-line", default="")
    ap.add_argument("--verify-receipt", default="")
    a = ap.parse_args(argv)

    def finish(line, ok, receipt_text=""):
        print(line)
        if a.verify_line or a.verify_receipt:
            vok, vtext = verify(line, receipt_text, a)
            print(vtext)
            ok = ok and vok
        return 0 if ok else 1
    try:
        keys = read_list(a.list)
    except OSError as e:
        return finish(f"GC SUMMARY listed=0 pass=0 fail=0 skip=0 extra=0 burst=0 verdict=FAIL why=list unreadable: {e}",
                      False)
    try:
        burst = burstset.read_burst_list(a.burst)
    except (OSError, ValueError) as e:
        return finish(f"GC SUMMARY listed={len(keys)} pass=0 fail=0 skip=0 extra=0 burst=0 verdict=FAIL "
                      f"why=burst list unreadable: {e}", False)
    nburst = sum(1 for k in keys if k in burst)
    if not a.no_derive_check:
        prob = derive_check(keys, burst)
        if prob:
            return finish(f"GC SUMMARY listed={len(keys)} pass=0 fail=0 skip=0 extra=0 burst={nburst} verdict=FAIL "
                          f"why=burst list differs from the isa 10.7.3 derivation: {'; '.join(prob)[:600]}", False)
    verdicts = {}
    rows = {}
    if os.path.isdir(a.runs):
        for k in sorted(os.listdir(a.runs)):
            p = os.path.join(a.runs, k, "verdict.json")
            if not os.path.isfile(p):
                continue
            try:
                with open(p) as f:
                    v = json.load(f)
                verdicts[k] = {"verdict": "PASS" if v.get("as_wanted") is True else "FAIL"}
                rows[k] = {"key": k, "class": "-", "reason": "-", "w3_verdict": v.get("verdict", ""),
                           "sustained_recorded": "-", "burst_check": "-", "verdict": verdicts[k]["verdict"],
                           "why": [] if verdicts[k]["verdict"] == "PASS" else
                           [f"W3 verdict {v.get('verdict')} (want {v.get('want')}), red {v.get('fails')}"]}
            except (OSError, ValueError):
                verdicts[k] = {"verdict": "FAIL"}
                rows[k] = {"key": k, "verdict": "FAIL", "why": ["verdict.json unreadable"]}
    why = ""
    if a.plant_skip:
        if a.plant_skip not in keys:
            return finish(f"GC SUMMARY listed={len(keys)} pass=0 fail=0 skip=0 extra=0 burst={nburst} verdict=FAIL "
                          f"why=planted skip {a.plant_skip} is not a listed row", False)
        verdicts.pop(a.plant_skip, None)
        rows.pop(a.plant_skip, None)
        why = f" planted_skip={a.plant_skip}"
    if a.plant_burst_red:
        if a.plant_burst_red not in keys or a.plant_burst_red not in burst:
            return finish(f"GC SUMMARY listed={len(keys)} pass=0 fail=0 skip=0 extra=0 burst={nburst} verdict=FAIL "
                          f"why=planted burst-red row {a.plant_burst_red} is not a listed burst-only row", False)
        why += f" planted_burst_red={a.plant_burst_red}"
    for k in keys:
        if k in burst and k in verdicts:
            rv = gcburst.row_verdict(os.path.join(a.runs, k), k, burst[k], plant=(k == a.plant_burst_red))
            verdicts[k] = {"verdict": rv["verdict"]}
            rows[k] = rv
    try:
        c, ok = gcplan.gate(keys, verdicts)
    except ValueError as e:
        return finish(f"GC SUMMARY listed={len(keys)} pass=0 fail=0 skip=0 extra=0 burst={nburst} verdict=FAIL why={e}",
                      False)
    der, _ = derived_reasons(keys)

    def reason_of(k):
        """the receipt's reason: burstset's derivation for a UART row (rework F2), never the list's text"""
        if k in der:
            return der[k][1]
        return burst.get(k, "-")
    rl = ["# W7-A1d G-C receipt: one row per listed row; burst-only rows judged by the burst check "
          "(isa 10.7.3; docs/plans/w7-a1d/README.md)",
          "# key\tclass\treason\tw3_verdict\tsustained_recorded\tburst_check\tgate\tfirst_finding"]
    for k in keys:
        r = rows.get(k)
        if r is None:
            rl.append(f"{k}\t{'burst-only' if k in burst else 'sustained-or-other'}\t{reason_of(k)}\t-\t-\t-\tSKIP\t"
                      "no verdict")
            continue
        cls = "burst-only" if k in burst else ("sustained" if UART_ROW.match(k) else "-")
        first = (r.get("why") or [""])[0].replace("\t", " ")[:300]
        rl.append(f"{k}\t{cls}\t{reason_of(k)}\t{r.get('w3_verdict', '')}\t"
                  f"{r.get('sustained_recorded', '-') or '-'}\t{r.get('burst_check', '-')}\t"
                  f"{verdicts[k]['verdict']}\t{first}")
    receipt_text = "\n".join(rl) + "\n"
    if a.receipt:
        with open(a.receipt, "w") as f:
            f.write(receipt_text)
    line = (f"GC SUMMARY listed={c['listed']} pass={c['pass']} fail={c['fail']} skip={c['skip']} extra={c['extra']} "
            f"burst={nburst} verdict={'OK' if ok else 'FAIL'}{why}"
            + (" derive_check=off" if a.no_derive_check else "")
            + (f" fails={','.join(c['fails'][:40])}" if c["fails"] else "")
            + (f" skips={','.join(c['skips'][:40])}" if c["skips"] else "")
            + (f" extras={','.join(c['extras'][:40])}" if c["extras"] else ""))
    return finish(line, ok, receipt_text)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""W11-JUDGE-D2: judge kept run directories again with the present judge, without writing into them.
usage: rejudge.py [--expect FILE] [--first DIR]... RUNDIR...
A run directory holds pins.vcd(.gz), result.json, plan.json and the verdict.json of its first judging (the row
line, the protocol and the first verdict are read from it; --first DIR: where a run directory has no verdict.json,
DIR/<name of the run directory>/verdict.json is read instead). Column sig: the kept sigrok.json (the decoder's output
on the same wire levels) is given to the judge where the directory has one; without it the column is "not run" and
is left out of the comparison. A limit-rate row has its plan-nominal.json next to it, as in a bench run.
One line per run: key, first verdict and red columns, new verdict and red columns, "same" or "CHANGED"; with
--expect FILE (lines "KEY green|red", '#' comments) also "as expected" or "NOT as expected". Last line:
"REJUDGE runs=N same=A changed=B unexpected=C errors=D"; exit 1 if C or D is not 0.

Recount: the bench ends a run when it has popped as many words as the row's expected stream has. Where the
specification model of the present judge gives the row another number of words than the bench used (result.json
n_want; fix 2, F4), the kept result's "over_budget" and "end_cycle" speak of the old number. The bench's end rule
is then applied again to the kept pop log (result.json poplog: per pop frame the cycle of its CS_n fall and the
words it took): the run ends with the first frame after which the present number of words was popped; over_budget
is true if that frame began later than the budget, or never came. Such a run is marked "recount=OLD>NEW"."""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, HERE)
for _d in ("test/judges", "test/host", "test/proto_model"):
    sys.path.insert(1, os.path.join(REPO, _d))
import d2util as cu  # noqa: E402


def recount(result, n_new):
    """the bench's end rule on the kept pop log with the present number of expected words -> note or ''"""
    n_old = result.get("n_want")
    if result.get("hostcal") or n_old is None or n_old == n_new or not result.get("poplog"):
        return ""
    s_r, budget, got = result["s_r"], result.get("budget"), 0
    info = dict(result.get("info") or {})
    over, end = True, None
    for c0, _, eff in result["poplog"]:
        got += eff
        if got >= n_new:
            over, end = c0 - s_r > budget, c0 - s_r
            break
    result["over_budget"] = over
    if end is not None:
        info["end_cycle"] = end
    result["info"] = info
    return f" recount={n_old}>{n_new}"


def one(d, firsts=()):
    """-> (key, first (verdict, fails), new (verdict, fails), findings {col: first finding}, sig used, note)"""
    import adapter
    pv = os.path.join(d, "verdict.json")
    for fd in firsts:
        if not os.path.exists(pv):
            pv = os.path.join(fd, os.path.basename(os.path.normpath(d)), "verdict.json")
    first = json.load(open(pv))
    proto = first["proto"]
    if proto == "sdhost":
        import sd_judge as mod
        import sd_spec as sp
    else:
        import iec_judge as mod
        import iec_spec as sp
    row = sp.parse_row(first["row"])
    result = json.load(open(os.path.join(d, "result.json")))
    plan = json.load(open(os.path.join(d, "plan.json")))
    pw, _ = adapter.pad_wave(cu.read_dump(d))
    hostcal = bool(first.get("hostcal"))
    exp = sp.expect(row)
    note = recount(result, len(sp.rx_words(exp, sp.REF_FORMAT) if proto == "sdhost" else sp.rx_expect(exp, sp.REF_RX)))
    extra = {"hyg": mod.main_findings(d, row, result, plan, pw.end_time, hostcal)}
    if hostcal:
        pw, result, plan = mod.hostcal_view(pw, result)
    sig, ps = None, os.path.join(d, "sigrok.json")
    if os.path.exists(ps):
        sig = json.load(open(ps))
        if proto == "iec":
            sig = [tuple(x) for x in sig]
    cols, _ = mod.judge(pw, row, result, plan, sig)
    cols = dict(cols)
    for c, f in extra.items():
        if f:
            cols[c] = ("FAIL", list(cols[c][1]) + f)
    drop = set() if sig is not None else {"sig"}
    new_f = sorted(c for c, v in cols.items() if v[0] == "FAIL" and c not in drop)
    old_f = sorted(c for c in first.get("fails") or [] if c not in drop)
    return (first["run"], ("PASS" if not old_f else "FAIL", old_f), ("PASS" if not new_f else "FAIL", new_f),
            {c: cols[c][1][0] for c in new_f}, sig is not None, note)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--expect", default=None)
    ap.add_argument("--first", action="append", default=[])
    ap.add_argument("dirs", nargs="+")
    a = ap.parse_args(argv)
    expect = {}
    if a.expect:
        for line in open(a.expect):
            t = line.split("#", 1)[0].split()
            if len(t) == 2 and t[1] in ("green", "red"):
                expect[t[0]] = t[1]
    n = same = changed = unexp = errs = 0
    for d in a.dirs:
        n += 1
        try:
            key, old, new, first, sig, note = one(d, a.first)
            base = os.path.basename(os.path.normpath(d))
            key = base if base in expect else key        # an edit case is named by its directory
        except Exception as e:  # noqa: BLE001 - a run that cannot be judged again is counted and shown
            errs += 1
            print(f"REJUDGE dir={d} ERROR {type(e).__name__}: {str(e)[:300]}")
            continue
        st = "same" if old == new else "CHANGED"
        same += old == new
        changed += old != new
        ex = ""
        if key in expect:
            ok = (expect[key] == "green") == (new[0] == "PASS")
            unexp += not ok
            ex = f" expected={expect[key]} " + ("as-expected" if ok else "NOT-as-expected")
        print(f"REJUDGE run={key} first={old[0]}[{','.join(old[1]) or '-'}] new={new[0]}[{','.join(new[1]) or '-'}] "
              f"{st}{ex} sig={'kept' if sig else 'not-run'}{note}"
              + "".join(f" | {c}: {t[:230]}" for c, t in first.items() if old != new))
    print(f"REJUDGE runs={n} same={same} changed={changed} unexpected={unexp} errors={errs}")
    return 1 if (unexp or errs) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

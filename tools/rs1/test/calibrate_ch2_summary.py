#!/usr/bin/env python3
"""Summarize the part-A runs of the channel-2 RS-1 calibration (tools/rs1/test/calibrate_ch2_bm.sh output).

A run is RED when any failure counter of the RS-1 report is non-zero in any setting: self-fed divergences or
not-ok programs, out-of-window misses or report-set differences, admissible false reports, open-drain false
reports or errors, V-check failures, latch/counter inconsistencies, oracle disagreements, errors, rejected
programs. 'unjudged' and 'branched' are not failures (they are counted and reported separately by the harness).
The control (unmodified model) must be GREEN; every broken model must be RED (design v1 6.2).

usage: calibrate_ch2_summary.py RESDIR LABELS_TSV      (RESDIR = WORKDIR/res of the driver)
"""
import json
import os
import sys

FAIL_KEYS = ['selffed_divergences', 'selffed_not_ok', 'out_missed', 'out_report_set_differs', 'in_false_reports',
             'vcheck_failed', 'latch_inconsistent', 'oracle_disagrees', 'errors', 'rejected', 'od_false_reports',
             'od_errors']
KIND = {'selffed_divergences': 'SELF_FED_DIVERGENCE', 'selffed_not_ok': 'SELF_FED_DIVERGENCE',
        'out_missed': 'OUT_MISSED', 'out_report_set_differs': 'OUT_KINDS', 'in_false_reports': 'IN_FALSE',
        'od_false_reports': 'IN_FALSE'}


def summarize(path):
    r = json.load(open(path))
    per = {}
    for s in r['settings']:
        hits = {k: s.get(k) for k in FAIL_KEYS if s.get(k)}
        if hits:
            per[s['setting']] = hits
    return per, r


def main(argv):
    resdir, labels = argv[1], argv[2]
    lab = {}
    for line in open(labels):
        f = line.rstrip('\n').split('\t')
        if f[0] != 'id':
            lab[f[0]] = (f[3], f[4][:90])
    ids = sorted(d for d in os.listdir(resdir) if d == 'control' or d.startswith('m'))
    bad = 0
    for cid in ids:
        rep = os.path.join(resdir, cid, 'out', 'run', 'report.json')
        summ = os.path.join(resdir, cid, 'out', 'summary.txt')
        if not os.path.exists(rep):
            txt = open(summ).read() if os.path.exists(summ) else ''
            br = [l for l in txt.splitlines() if l.startswith('build_rc=')]
            print('%-34s NO REPORT (%s)' % (cid, br[0] if br else 'no summary'))
            bad += 1
            continue
        per, r = summarize(rep)
        red = bool(per)
        kinds = sorted(set(KIND.get(k, k) for h in per.values() for k in h))
        want = 'GREEN' if cid == 'control' else 'RED'
        ok = (red and want == 'RED') or (not red and want == 'GREEN')
        bad += not ok
        print('%-34s %-5s want %-5s %s | kinds %s | settings %s' % (
            cid, 'RED' if red else 'GREEN', want, 'OK' if ok else 'WRONG', ','.join(kinds) or '-',
            ','.join(per) or '-'))
        if cid in lab:
            print('    label: expected %s; where: %s' % lab[cid])
        for sid, h in per.items():
            print('    %-8s %s' % (sid, h))
    print('SUMMARY: %d runs, %d not as required' % (len(ids), bad))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))

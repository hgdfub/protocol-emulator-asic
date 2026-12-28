#!/usr/bin/env python3
"""Summarize the channel-2 WP8b batch B runs (calibrate_ch2_wp8b_b.sh) against the labels (main session, 2026-11-15).

For every broken copy: which matrix cells went red and in which judge columns (from the copy's summary.txt table:
a run line has one PASS/FAIL/- per judge column and a final cell verdict), and the copy's label (target cells and
expected result) printed beside it. The comparison of the red cells with the labelled target cells is made by the
main session from this listing; a copy is CAUGHT when at least one cell is red, MISSED when none is.

usage: calibrate_ch2_wp8b_b_summary.py RESDIR LABELS_TSV
"""
import os
import sys


def table(path):
    head, rows = None, []
    for line in open(path):
        f = line.split()
        if not f:
            continue
        if f[0] == 'run' and f[-1] == 'cell':
            head = f[1:-1]
            continue
        if head and len(f) == len(head) + 2 and f[0].startswith(('W-', 'Q')):
            rows.append((f[0], dict(zip(head, f[1:-1])), f[-1]))
    return rows


def main(argv):
    resdir, labels = argv[1], argv[2]
    lab = {}
    for line in open(labels):
        f = line.rstrip('\n').split('\t')
        if f[0] != 'id':
            lab[f[0]] = f
    caught = missed = absent = 0
    for cid in sorted(lab):
        fam = lab[cid][1]
        p = os.path.join(resdir, fam, 'out', cid, 'summary.txt')
        print('== %s (%s)' % (cid, fam))
        print('   label target: %s' % lab[cid][4][:200])
        print('   label expected: %s' % lab[cid][5][:200])
        if not os.path.exists(p):
            print('   NO RESULT')
            absent += 1
            continue
        rows = table(p)
        red = [(r, sorted(k for k, v in j.items() if v == 'FAIL')) for r, j, c in rows if c == 'FAIL']
        byjudge = {}
        for r, js in red:
            for k in js:
                byjudge[k] = byjudge.get(k, 0) + 1
        print('   runs %d, red cells %d; red judge columns %s' % (len(rows), len(red), byjudge))
        cases = {}
        for r, js in red:
            cases.setdefault(r.split('.')[0], []).append(r)
        for c, rs in sorted(cases.items()):
            print('   %-6s %d red: %s' % (c, len(rs), ' '.join(x.split('.', 1)[1] for x in rs[:6]) + (' ...' if len(rs) > 6 else '')))
        if red:
            caught += 1
        else:
            missed += 1
            print('   MISSED: no red cell')
    print('SUMMARY: %d copies, %d caught (some cell red), %d missed, %d without result' % (len(lab), caught, missed, absent))


if __name__ == '__main__':
    main(sys.argv)

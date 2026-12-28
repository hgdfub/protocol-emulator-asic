#!/usr/bin/env python3
"""Explain one perturbed RS-1 instance saved by rs1run (a findings/<id>/ directory): rerun DRIVE and the perturbed
SHADOW copy, compare their CHECK-pin model events pin by pin, run the admissible-set oracle on SHADOW's own events
and list the reports around the first difference.

  rs1why.py FINDING_DIR [--build DIR] [--context N]
"""
import argparse
import json
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rs1lib as L  # noqa: E402
import rs1run  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('finding')
    ap.add_argument('--build')
    ap.add_argument('--context', type=int, default=4)
    a = ap.parse_args()
    site = json.load(open(os.path.join(a.finding, 'site.json')))
    st = L.SETTING[site['setting']]
    rerun = open(os.path.join(a.finding, 'rerun.txt')).read().split()
    pert = [x for x in rerun if x.startswith('perturb=')][0].split('=', 1)[1]
    pad = int(pert.split(':')[0])
    work = tempfile.mkdtemp(prefix='rs1why_')
    for f in os.listdir(a.finding):
        shutil.copy(os.path.join(a.finding, f), work)
    dname = [f for f in os.listdir(work) if f.endswith('_d.txt')][0]
    sname = [f for f in os.listdir(work) if f.endswith('_s.txt') and not f.startswith('perturbed')][0]
    text = open(os.path.join(work, dname)).read()
    check = int(re.search(r'op \d+ wcfg 0 0x18 (0x[0-9A-F]+)', text).group(1), 16) & 0xF
    insel = int(re.search(r'op \d+ wcfg 0 0x11 (0x[0-9A-F]+)', text).group(1), 16)
    N = int(re.search(r'^run (\d+)', text, re.M).group(1))
    tools = L.Tools(a.build, work)
    jp = os.path.join(work, 'jobs.txt')
    with open(jp, 'w') as f:
        f.write('job D %s pads\n' % dname)
        f.write('job S %s perturb=%s vpad=%d dump=perturbed_s.txt\n' % (sname, pert, pad))
    res = tools.run_jobs(jp, os.path.join(work, 'out.txt'))
    rD, rS = res['D'], res['S']
    u0, u1 = rD.runs[0][0], rD.runs[-1][1]
    padS = L.pad_levels(rD.pads, N)
    dev = L.model_events(rD.lat, rD.runs)
    sev = L.model_events(rS.lat, rS.runs)
    print('site', site)
    print('setting %s E=%d L=%d S=%d; CHECK=0x%X INSEL=0x%04X; processed %d..%d; S runs %s' % (
        st.sid, st.E, st.L, st.S, check, insel, u0, u1, rS.runs))
    for w in range(4):
        if not (check >> w) & 1:
            continue
        pw = (insel >> (4 * w)) & 0xF
        V = L.v_of_pad(padS, pw)
        if pw == pad:
            V = L.apply_v(V, site['a'], site['b'], site['op'])
        dw = [e for e in dev if e.v == w]
        sw = [e for e in sev if e.v == w]
        k = next((i for i, (x, y) in enumerate(zip(dw, sw)) if x.key() != y.key()), min(len(dw), len(sw)))
        print('vp%d (pad %d%s): DRIVE %d events, SHADOW %d events, first difference at index %d' % (
            w, pw, ', perturbed' if pw == pad else '', len(dw), len(sw), k))
        print('   DRIVE  ', dw[max(0, k - a.context):k + a.context])
        print('   SHADOW ', sw[max(0, k - a.context):k + a.context])
        adm, why = L.oracle_pin(sw, V, u0, u1, st)
        print('   oracle on SHADOW events:', adm, why[:6])
        tail = [e for e in sw if e.t > u1 - 2 * st.S]
        print('   SHADOW events in the last 2(E+L+3) cycles:', tail)
        chg = [c for c in range(u1 - 2 * st.S, u1 + 1) if V[c] != V[c - 1]]
        print('   V changes in the last 2(E+L+3) cycles:', chg)
        print('   reports:', [d for d in rS.divs if d[2] == w][:12])
    shutil.rmtree(work, ignore_errors=True)


if __name__ == '__main__':
    main()

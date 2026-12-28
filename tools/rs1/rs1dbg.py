#!/usr/bin/env python3
"""Diagnostics for the RS-1 generator (W3-R): generate programs for one setting from a fixed text seed, run each in
DRIVE, and print per program the words, the CHECK mask, the model events per vpin, the item-3 truncation, the
final PC and run state and the instruction at that PC (to see where a program stops making events).

  rs1dbg.py --setting G00 --seed-text TEXT --n 10 [--build DIR] [--work DIR]
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rs1lib as L  # noqa: E402
import rs1run  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--setting', default='G00')
    ap.add_argument('--seed-text', default='rs1dbg')
    ap.add_argument('--n', type=int, default=10)
    ap.add_argument('--build')
    ap.add_argument('--work', default='/tmp/rs1dbg')
    ap.add_argument('--show', type=int, default=-1, help='print program K (asm, host) and its PC trace')
    a = ap.parse_args()
    st = L.SETTING[a.setting]
    ctx = rs1run.Ctx(L.Tools(a.build, os.path.join(a.work, 'work')), a.work)
    stream = L.Stream(L.dev_seed(a.seed_text))
    nchk = []
    for i in range(a.n):
        sub = stream.take(32)
        p = L.gen_program(sub, st)
        base, hexname, cl = rs1run.prepare(ctx, st, 'dbg%03d' % i, p.asm)
        N = L.run_length(len(cl), len(p.host))
        text, h = L.script_text(hexname, len(cl), p.host, 'drive', st.period, N, p.ext)
        rs1run.write(base + '_d.txt', text)
        r = ctx.run(['job D %s fullexport%s' % (base + '_d.txt', ' pctrace=400' if i == a.show else '')], 'dbg')['D']
        if i == a.show:
            print(p.asm)
            print('host', p.host)
            print('pc trace (cycle pc):', ' '.join('%d:%d' % x for x in r.pcs))
        if r.error:
            print('p%d ERROR %s' % (i, r.error))
            continue
        evs = L.model_events(r.lat, r.runs)
        per = [sum(1 for e in evs if e.v == v) for v in range(4)]
        last = max([e.t for e in evs], default=None)
        tv = L.first_violation(evs, p.check, st.S)
        pc = int(r.export.get('core0.PC', '0'))
        lines = [ln for ln in open(base + '.s').read().splitlines()]
        words = [ln for ln in lines if ln.startswith('        ')]
        instr = words[pc].strip() if pc < len(words) else '?'
        nchk.append(sum(per[v] for v in range(4) if (p.check >> v) & 1))
        print('p%d words=%d check=0x%X od=0x%X events/vpin=%s last_event=%s start=%d end=%d tv=%s PC=%d RUN=%s '
              'X=%s TXF=%s instr=%r cfgviol=%d warns=%d' % (
                  i, len(cl), p.check, p.od, per, last, h, N, tv, pc, r.export.get('core0.RUN'),
                  r.export.get('core0.X'), r.export.get('core0.TXF.COUNT'), instr, len(r.cfgviol), r.warns))
    print('%s: CHECK events per program (no truncation applied) %s; < %d in %d of %d' % (
        st.sid, nchk, L.MIN_CHECK_EVENTS, sum(x < L.MIN_CHECK_EVENTS for x in nchk), len(nchk)))


if __name__ == '__main__':
    main()

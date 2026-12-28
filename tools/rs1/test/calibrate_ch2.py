#!/usr/bin/env python3
"""Channel-2 calibration of the RS-1 harness, part B (programs that break isa 8.16.2 items 1-3).

Written by the main W3 session (not by the harness author). Each case of the channel-2 package
(cases/gen/<id>.s, <id>.hex.txt, <id>.script.txt, labels.tsv) is put through the harness's own checks, the
same functions rs1run.eval_program uses:
  1. the words are classified by hw/isa (Tools.classify, i.e. rs1sim classify);
  2. the static check of items 1-2 (rs1lib.check_items_1_2) with the case's host OPs before the first START
     as `host`, the OPs issued in a cycle in which core0 runs (the DRIVE run's own `runs` intervals from
     rs1sim) as `after_start`, and the case's pad events as `ext`;
  3. the DRIVE run of the case's own script through rs1sim (job D ... pads fullexport): its error, its
     dynamic item-2 violations (cfgviol) and the item-3 check (rs1lib.model_events, rs1lib.first_violation
     with S = E + L + 3 from the SHADOW_EL the case writes before its first START, CHECK from SHADOW_A).
Verdict: REJECT if any of static / dynamic / error; else TRUNCATE_AT t if item 3 finds a violation (t = the
violating event's reference cycle, as rs1run.drive truncates); else ACCEPT.
Not the production path in one respect, said here and in the receipt: rs1run passes after_start = [] because
its generator emits no OP after the START; the static after-start branch is only reached through this
calibration. The dynamic check is reached in production.

Also a parser self-check first (--selfcheck-settings): programs from the harness's own generator are written
with rs1lib.script_text and read back by this parser; host, ext and the START cycle must come back exactly.

usage: calibrate_ch2.py --cases DIR --build BUILD --out DIR [--selfcheck N]
       calibrate_ch2.py --trigger DIR [--trigger DIR ...] --cases X --build BUILD --out DIR   (part A triggers)
exit 0 when every case's verdict equals its label (TRUNCATE_AT also needs the same cycle), 1 otherwise.
"""
import argparse
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import rs1lib as L          # noqa: E402
import rs1run as R          # noqa: E402

PADS = {n: i for i, n in enumerate(L.PAD_NAMES)}


def parse_op(f):
    k = f[0]
    if k == 'wcfg':
        return ('wcfg', int(f[1], 0), int(f[2], 0), int(f[3], 0))
    if k == 'wreg':
        return ('wreg', int(f[1], 0), int(f[2], 0), int(f[3], 0))
    if k == 'push':
        return ('push', int(f[1], 0), int(f[2], 0))
    if k == 'wevt':
        return ('wevt', int(f[1], 0), int(f[2], 0))
    if k.startswith('mode_'):
        return ('mode', int(f[1], 0), k[5:])
    if k in ('start', 'stop'):
        return (k, int(f[1], 0))
    raise ValueError('unknown op %r' % (f,))


def parse_script(text):
    """A tools/modelrun script -> dict(period, run, load=(cycle, core, hexname), ops=[(cycle, op)],
    pads=[(cycle, pad, level)]). Pad times must be edge-aligned (a multiple of the period)."""
    period, run, load, ops, pads = 20, None, None, [], []
    for line in text.splitlines():
        line = line.split('#', 1)[0].strip()
        if not line:
            continue
        f = line.split()
        if f[0] == 'period':
            period = int(f[1])
        elif f[0] == 'run':
            run = int(f[1])
        elif f[0] == 'load':
            load = (int(f[1]), int(f[2]), f[3])
        elif f[0] == 'op':
            ops.append((int(f[1]), parse_op(f[2:])))
        elif f[0] == 'pad':
            t = int(f[1])
            if t % period:
                raise ValueError('pad event at %d ns is not on an edge (period %d)' % (t, period))
            pads.append((t // period, PADS[f[2]], int(f[3])))
        else:
            raise ValueError('unknown script line %r' % line)
    return {'period': period, 'run': run, 'load': load, 'ops': ops, 'pads': pads}


def split_host(sc):
    """host OPs before the first START (in order), the first START cycle."""
    starts = [c for c, op in sc['ops'] if op[0] == 'start']
    h = starts[0] if starts else None
    host = [op for c, op in sc['ops'] if h is not None and c < h and op[0] != 'mode']
    return host, h


def selfcheck(n):
    """Round trip through the harness's own script writer for n programs of each base setting."""
    bad = 0
    for sid in ('G00', 'G14', 'G52', 'U3M50', 'SPIs50'):
        st = L.SETTINGS[sid] if isinstance(L.SETTINGS, dict) else [s for s in L.SETTINGS if s.sid == sid][0]
        for i in range(n):
            sub = bytes([i, len(sid)]) * 16
            p = L.gen_program(sub, st)
            text, h = L.script_text('x.hex', 37, p.host, 'drive', st.period, 100000, p.ext)
            sc = parse_script(text)
            host, h2 = split_host(sc)
            ext = [(c, pad, lvl) for c, pad, lvl in sc['pads']]
            want_ext = [(c, pad, lvl) for c, pad, lvl in p.ext if c < 100000]
            if host != list(p.host) or h2 != h or ext != want_ext or sc['period'] != st.period:
                bad += 1
                print('SELFCHECK MISMATCH %s #%d: host %s ext %s start %s/%s' % (
                    sid, i, host == list(p.host), ext == want_ext, h2, h))
    print('selfcheck: %d programs, %d mismatches' % (5 * n, bad))
    return bad == 0


def run_case(ctx, cdir, cid):
    text = open(os.path.join(cdir, cid + '.script.txt')).read()
    sc = parse_script(text)
    host, h = split_host(sc)
    hexp = os.path.join(cdir, sc['load'][2])
    classes = ctx.tools.classify(hexp)
    # the harness assembles the .s with pasm: compare with the hand-assembled image
    wd = os.path.join(ctx.out, 'asm')
    os.makedirs(wd, exist_ok=True)
    s_copy = os.path.join(wd, cid + '.s')
    shutil.copy(os.path.join(cdir, cid + '.s'), s_copy)
    try:
        ph = ctx.tools.assemble(s_copy)
        pw = [int(x, 16) for x in open(ph).read().split()]
        asm_note = 'pasm == hand' if pw == [w for _, w, _, _ in classes] else \
            'pasm differs from hand image (%d vs %d words)' % (len(pw), len(classes))
    except RuntimeError as e:
        asm_note = 'pasm refuses: %s' % str(e).strip().splitlines()[-1][:120]
    rD = ctx.run(['job D %s pads fullexport' % os.path.abspath(os.path.join(cdir, cid + '.script.txt'))], cid)['D']
    running = set()
    for a, b in rD.runs:
        running.update(range(a, b + 1))
    after = [op for c, op in sc['ops'] if c in running]
    static = L.check_items_1_2(classes, host, after, sc['pads'])
    cfg = {}
    for op in host:
        if op[0] == 'wcfg':
            cfg[(op[1], op[2])] = op[3]
    el = cfg.get((0, 0x19), 0)
    E, Lh = el & 0xFF, (el >> 8) & 0xFF
    S = E + Lh + 3
    check = cfg.get((0, 0x18), 0) & 0xF
    tv, nchk = None, 0
    if not rD.error:
        evs = L.model_events(rD.lat, rD.runs)
        nchk = len([e for e in evs if (check >> e.v) & 1])
        tv = L.first_violation(evs, check, S)
    if static or rD.cfgviol or rD.error:
        verdict = 'REJECT'
    elif tv is not None:
        verdict = 'TRUNCATE_AT cycle %d' % tv
    else:
        verdict = 'ACCEPT'
    detail = {'static': static, 'dynamic': rD.cfgviol[:4], 'error': rD.error, 'E': E, 'L': Lh, 'check': check,
              'start': h, 'runs': rD.runs[:4], 'after_start_ops': after, 'check_events': nchk, 'asm': asm_note}
    return verdict, detail


def run_trigger(ctx, tdir, tag, delete_edge=False):
    """A directed trigger of part A (cases/model/<id>/trigger.*): the DRIVE run of its script, then the self-fed
    SHADOW copy built the way rs1run.selffed builds it (same OPs plus mode_shadow before the START, every pad
    from the DRIVE run's sampled-pad trace instead of the script's own pad lines)."""
    src = os.path.join(tdir, 'trigger.script.txt')
    sc = parse_script(open(src).read())
    wd = os.path.join(ctx.out, 'trig_' + tag)
    os.makedirs(wd, exist_ok=True)
    shutil.copy(os.path.join(tdir, sc['load'][2]), wd)
    rD = ctx.run(['job D %s pads fullexport' % os.path.abspath(src)], tag + 'd')['D']
    if rD.error:
        return {'drive_error': rD.error}
    h = [c for c, op in sc['ops'] if op[0] == 'start'][0]
    lines = ['period %d' % sc['period'], 'run %d' % sc['run'], 'load %d %d %s' % sc['load']]
    ops = sorted(sc['ops'] + [(h - 2, ('mode', 0, 'shadow'))], key=lambda x: x[0])
    lines += ['op %d %s' % (c, L.op_text(op)) for c, op in ops]
    lines += ['pad %d %s %d' % (c * sc['period'], L.PAD_NAMES[pad], lvl)
              for c, pad, lvl in L.pad_events_from(rD.pads) if c < sc['run']]
    sp = os.path.join(wd, 'shadow.script.txt')
    R.write(sp, '\n'.join(lines) + '\n')
    extra, note = '', None
    if delete_edge:
        # the m15 trigger's own stimulus (its trigger.s header): RS-1 class 5 "delete an edge" on the first EDGE(1) of
        # vp0: V of vp0's observed pad held at 0 on [t+1, t+lambda+L+1], applied as the harness applies every V-domain
        # perturbation (rs1lib.v_to_pad: pad cycles 2 earlier)
        cfg = {}
        for c, op in sc['ops']:
            if op[0] == 'wcfg':
                cfg[(op[1], op[2])] = op[3]
        el = cfg.get((0, 0x19), 0)
        lam_l = 3 + ((el >> 8) & 0xFF)
        pad = cfg.get((0, 0x11), 0) & 0xF
        evs = [e for e in L.model_events(rD.lat, rD.runs) if e.v == 0 and e.kind == 'EDGE' and e.y == 1]
        t = evs[0].t
        extra = ' perturb=' + L.v_to_pad(pad, t + 1, t + lam_l + 1, 'set0')
        note = 'delete-edge on vp0 EDGE(1) at t=%d: V of pad %d set to 0 on [%d, %d]' % (t, pad, t + 1, t + lam_l + 1)
    rS = ctx.run(['job S %s fullexport%s' % (os.path.abspath(sp), extra)], tag + 's')['S']
    if rS.error:
        return {'shadow_error': rS.error}
    return {'perturbation': note, 'divs': [' '.join(map(str, x)) for x in rS.divs][:6], 'n_divs': len(rS.divs),
            'LATCH.KIND': rS.export.get('LATCH.KIND'), 'DIVCNT': rS.export.get('DIVCNT'),
            'passive': len(rS.passive), 'drive_runs': rD.runs[:3]}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--cases', required=True, help='cases/gen directory of the channel-2 package')
    ap.add_argument('--build', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--selfcheck', type=int, default=20)
    ap.add_argument('--trigger', action='append', default=[], help='a cases/model/<id> directory with trigger.*')
    ap.add_argument('--delete-edge', action='store_true', help='apply the m15 trigger stimulus (delete vp0 first EDGE(1))')
    a = ap.parse_args(argv)
    if a.trigger:
        tools = L.Tools(a.build, work=os.path.join(os.path.abspath(a.out), 'tw'))
        ctx = R.Ctx(tools, a.out)
        for t in a.trigger:
            tag = os.path.basename(os.path.normpath(t))
            print('TRIGGER %s %s' % (tag, run_trigger(ctx, t, tag, a.delete_edge)))
        return 0
    ok = selfcheck(a.selfcheck)
    tools = L.Tools(a.build, work=os.path.join(os.path.abspath(a.out), 'tw'))
    ctx = R.Ctx(tools, a.out)
    rows = [l.rstrip('\n').split('\t') for l in open(os.path.join(a.cases, 'labels.tsv'))][1:]
    n_ok = 0
    for r in rows:
        cid, expected = r[0], r[1]
        want = expected.split(' (')[0]
        verdict, d = run_case(ctx, a.cases, cid)
        if want.startswith('TRUNCATE_AT'):
            m = re.match(r'TRUNCATE_AT cycle (\d+)', want)
            good = verdict == 'TRUNCATE_AT cycle %s' % m.group(1)
            kind_ok = verdict.startswith('TRUNCATE_AT')
        else:
            good = verdict == want
            kind_ok = good
        n_ok += good
        print('%-6s %-34s expected %-28s got %-28s%s' % ('OK' if good else ('CYCLE' if kind_ok else 'WRONG'), cid,
                                                         want, verdict, ''))
        for k in ('static', 'dynamic', 'error', 'E', 'L', 'check', 'start', 'runs', 'after_start_ops',
                  'check_events', 'asm'):
            print('         %-16s %s' % (k, d[k]))
    print('CALIBRATION part B: %d cases, %d as labelled, %d not' % (len(rows), n_ok, len(rows) - n_ok))
    print('selfcheck %s' % ('ok' if ok else 'FAILED'))
    return 0 if (ok and n_ok == len(rows)) else 1


if __name__ == '__main__':
    sys.exit(main())

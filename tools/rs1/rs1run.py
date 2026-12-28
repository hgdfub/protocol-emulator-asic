#!/usr/bin/env python3
"""RS-1 driver (W3-R): run (E, L) settings with a given seed and write the report numbers of
docs/plans/2026-11-14-rs1-counts.md section 5.

  rs1run.py --seed-hex HEX | --seed-text TEXT --out DIR [--settings G00,G14,...] [--build DIR]
            [--programs 50] [--min-events 600] [--n-out 300] [--n-in 300] [--od 20]

Stream order (rs1-counts 4): phase 1 generates the programs of every setting in the listed order (32 bytes of
the stream per program, voided programs replaced in stream order); phase 2 draws the perturbation sites of every
setting in the same order, template by template in table order, 4 bytes per draw with rejection. Running a subset
of the settings therefore changes the stream offsets of the later ones (the official run uses all of them).
The open-drain directed cases (rs1od.py) do not use the stream.

Outputs in DIR: report.json, report.txt, programs.tsv, perturb.tsv, od.tsv, findings/ (program, scripts and the
site of every divergence in a self-fed run, missed out-of-window variant, false report or report-set mismatch).
"""
import argparse
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rs1lib as L  # noqa: E402
import rs1od  # noqa: E402

ALLOWED_DIFF = ('core0.MODE', 'RBV1', 'RBV2', 'RBE1', 'RBE2')


def write(path, text):
    with open(path, 'w') as f:
        f.write(text)


class Ctx:
    def __init__(self, tools, out):
        out = os.path.abspath(out)       # rs1sim reads job script paths relative to the jobs file
        self.tools = tools
        self.out = out
        self.work = os.path.join(out, 'work')
        self.findings = os.path.join(out, 'findings')
        os.makedirs(self.work, exist_ok=True)
        os.makedirs(self.findings, exist_ok=True)
        self.njobs = 0

    def run(self, lines, tag):
        """Run job lines (one rs1sim process); returns {id: JobResult}."""
        self.njobs += 1
        jp = os.path.join(self.work, 'jobs_%s.txt' % tag)
        op = os.path.join(self.work, 'out_%s.txt' % tag)
        write(jp, '\n'.join(lines) + '\n')
        res = self.tools.run_jobs(jp, op)
        os.remove(op)
        return res


def export_diff(xd, xs):
    keys = sorted(set(xd) | set(xs))
    return [k for k in keys if xd.get(k) != xs.get(k) and not k.startswith(ALLOWED_DIFF)
            and not k.startswith('core0.SHD.')]


class ProgData:
    pass


def prepare(ctx, st, name, asm):
    """Write NAME.s, assemble it with pasm, classify the words with hw/isa. Returns (base, hexname, classes)."""
    d = os.path.join(ctx.work, st.sid)
    os.makedirs(d, exist_ok=True)
    base = os.path.join(d, name)
    write(base + '.s', asm)
    hexp = ctx.tools.assemble(base + '.s')
    return base, os.path.basename(hexp), ctx.tools.classify(hexp)


def drive(ctx, st, base, hexname, nw, host, ext, N, check):
    """The DRIVE run, truncated at the first violation of item 3 (isa 8.16.2): the run then ends with the cycle
    before the violating event's reference cycle t_v (it simulates cycles 0 .. t_v - 1), so the violating event
    is never registered. Returns (result, N, t_v or None, model events)."""
    dtext, _ = L.script_text(hexname, nw, host, 'drive', st.period, N, ext)
    write(base + '_d.txt', dtext)
    rD = ctx.run(['job D %s pads fullexport' % (base + '_d.txt')], 'd')['D']
    if rD.error:
        return rD, N, None, []
    evs = L.model_events(rD.lat, rD.runs)
    tv = L.first_violation(evs, check, st.S)
    if tv is None:
        return rD, N, None, evs
    N = tv
    dtext, _ = L.script_text(hexname, nw, host, 'drive', st.period, N, ext)
    write(base + '_d.txt', dtext)
    rD = ctx.run(['job D %s pads fullexport' % (base + '_d.txt')], 'd')['D']
    evs = [] if rD.error else L.model_events(rD.lat, rD.runs)
    if not rD.error and L.first_violation(evs, check, st.S) is not None:
        raise RuntimeError('%s: violation left after truncation' % base)
    return rD, N, tv, evs


def selffed(ctx, st, base, hexname, nw, host, N, rD):
    """The SHADOW copy on the DRIVE pads (every pad, isa 8.15.2), with the xcheck against tools/modelrun."""
    pev = L.pad_events_from(rD.pads)
    stext, _ = L.script_text(hexname, nw, host, 'shadow', st.period, N, pev)
    write(base + '_s.txt', stext)
    return ctx.run(['job S %s fullexport xcheck' % (base + '_s.txt')], 's')['S']


def eval_program(ctx, st, pidx, sub, rows):
    """Generate, check (items 1-2), run DRIVE, truncate at the first item-3 violation, run the self-fed SHADOW
    copy and list the perturbation candidates. Returns (record, ProgData or None)."""
    p = L.gen_program(sub, st)
    base, hexname, classes = prepare(ctx, st, 'p%04d' % pidx, p.asm)
    nw = len(classes)
    rec = {'setting': st.sid, 'pidx': pidx, 'subseed': sub.hex(), 'words': nw, 'check': p.check, 'od': p.od,
           'status': 'kept', 'truncated': False, 'check_events': 0, 'selffed_divs': None, 'selffed_ok': None}
    viol = L.check_items_1_2(classes, p.host, [], p.ext)
    if viol or nw > L.MAX_WORDS:
        rec['status'] = 'rejected'
        rec['why'] = viol or ['%d words' % nw]
        return rec, None
    N = L.run_length(nw, len(p.host))
    rD, N, tv, evs = drive(ctx, st, base, hexname, nw, p.host, p.ext, N, p.check)
    if rD.error or rD.cfgviol:
        rec['status'] = 'rejected'
        rec['why'] = [rD.error] if rD.error else ['dynamic %s' % (rD.cfgviol[:3],)]
        return rec, None
    if tv is not None:
        rec['truncated'] = True
        rec['trunc_cycle'] = tv
    chk = sorted([e for e in evs if (p.check >> e.v) & 1], key=lambda e: (e.t, e.v))
    rec['check_events'] = len(chk)
    rec['run_cycles'] = N
    if not rD.runs or len(chk) < L.MIN_CHECK_EVENTS:
        rec['status'] = 'void'
        return rec, None
    rS = selffed(ctx, st, base, hexname, nw, p.host, N, rD)
    if rS.error:
        raise RuntimeError('%s p%d: self-fed run failed: %s' % (st.sid, pidx, rS.error))
    sev = L.model_events(rS.lat, rS.runs)
    s_chk = sorted([e for e in sev if (p.check >> e.v) & 1], key=lambda e: (e.t, e.v))
    rec['selffed_divs'] = len(rS.divs)
    rec['selffed_latch'] = rS.export.get('LATCH.KIND')
    rec['selffed_divcnt'] = rS.export.get('DIVCNT')
    rec['selffed_events_equal'] = [e.key() for e in s_chk] == [e.key() for e in chk]
    rec['selffed_export_diff'] = export_diff(rD.export, rS.export)
    rec['xcheck'] = rS.xcheck
    rec['passive'] = len(rS.passive)
    ok = (len(rS.divs) == 0 and rS.export.get('LATCH.KIND') == '0' and rS.export.get('DIVCNT') == '0'
          and rec['selffed_events_equal'] and not rec['selffed_export_diff'] and rS.xcheck == 'xcheck ok'
          and not rS.passive)
    rec['selffed_ok'] = ok
    if not ok:
        fd = os.path.join(ctx.findings, '%s_p%04d_selffed' % (st.sid, pidx))
        os.makedirs(fd, exist_ok=True)
        for ext in ('.s', '.hex', '_d.txt', '_s.txt'):
            shutil.copy(base + ext, fd)
        write(os.path.join(fd, 'divs.txt'), '\n'.join(' '.join(map(str, x)) for x in rS.divs) + '\n')
    pd = ProgData()
    pd.p, pd.base, pd.N, pd.hexname = p, base, N, hexname
    pd.u0, pd.u1 = rD.runs[0][0], rD.runs[-1][1]
    pd.chk = chk
    pd.dpads = rD.pads
    pd.padS = L.pad_levels(rD.pads, N)
    pd.cands = candidates(st, pd, rows, pidx)
    pd.padS = None
    return rec, pd


def candidates(st, pd, rows, pidx):
    """Every site of every template of the setting in this program, in (event index, template) order."""
    out = {tid: [] for tid, _, _, _ in rows}
    for v in range(4):
        if not (pd.p.check >> v) & 1:
            continue
        evs = [e for e in pd.chk if e.v == v]
        V = L.v_of_pad(pd.padS, pd.p.pad_of(v))
        for k, e in enumerate(evs):
            if k + 1 >= len(evs):
                continue
            tn = evs[k + 1].t
            if tn + L.LAM + st.L + st.WC + 2 > pd.u1 or e.t + L.LAM - st.E - 3 < pd.u0 + 2:
                continue
            evidx = pd.chk.index(e)
            for tid, _, _, _ in rows:
                span = L.template_site(tid, st, evs, k, V)
                if span is not None and L.site_ok(st, evs, k, span, pd.u0, pd.u1):
                    out[tid].append((pidx, evidx, v, k, e.t, span))
    for tid in out:
        out[tid].sort()
    return out


def phase1(ctx, stream, st, rows, n_prog, min_events, log):
    recs, kept = [], []
    pidx = 0
    while len(kept) < n_prog or sum(len(pd.chk) for _, pd in kept) < min_events:
        sub = stream.take(32)
        rec, pd = eval_program(ctx, st, pidx, sub, rows)
        recs.append(rec)
        if pd is not None:
            kept.append((pidx, pd))
        log('%s p%d %s trunc=%s events=%d selffed=%s %s' % (st.sid, pidx, rec['status'], rec['truncated'],
                                                            rec['check_events'], rec.get('selffed_ok'),
                                                            rec.get('why', '')))
        pidx += 1
        if pidx > 20 * n_prog + 200:
            raise RuntimeError('%s: too many voided programs' % st.sid)
    return recs, kept


def judge_run(st, pd, cand, side, required, res):
    pidx, evidx, v, k, t, (a, b, op) = cand
    if getattr(pd, 'padS', None) is None:
        pd.padS = L.pad_levels(pd.dpads, pd.N)
    padS = pd.padS
    Vs = {w: L.v_of_pad(padS, pd.p.pad_of(w)) for w in range(4) if (pd.p.check >> w) & 1}
    Vp = L.apply_v(Vs[v], a, b, op)
    rec = {'pidx': pidx, 'evidx': evidx, 'vpin': v, 't': t, 'a': a, 'b': b, 'op': op, 'side': side,
           'required': required}
    seen = L.v_from_changes(res.v, pd.N)
    rec['vcheck'] = seen[2:] == Vp[2:]
    sev = sorted([e for e in L.model_events(res.lat, res.runs) if (pd.p.check >> e.v) & 1], key=lambda e: (e.t, e.v))
    branched = [e.key() for e in sev] != [e.key() for e in pd.chk]
    rec['branched'] = branched
    rec['latch_ok'] = L.latch_consistent(res)
    per, n41 = L.report_kinds(res.divs)
    rec['reports'] = ';'.join('vp%d:%s' % (w, '+'.join(sorted(ks))) for w, ks in sorted(per.items())) + \
        (';fw41:%d' % n41 if n41 else '')
    rec['first_det'] = (res.divs[0][0] - t) if res.divs else ''
    evs_v = [e for e in pd.chk if e.v == v]
    adm, why = L.oracle_pin(evs_v, Vp, pd.u0, pd.u1, st)
    rec['oracle'] = adm
    rec['oracle_agrees'] = (adm == (side != 'out-of-window'))
    if not branched:
        verdict, detail = L.judge_required(required, v, res.divs)
        rec['verdict'] = verdict
        rec['detail'] = detail
    else:
        verdicts = {}
        for w in Vs:
            Vw = Vp if w == v else Vs[w]
            ew = [e for e in sev if e.v == w]
            verdicts[w] = L.oracle_pin(ew, Vw, pd.u0, pd.u1, st)[0]
        if any(x is None for x in verdicts.values()):
            rec['verdict'] = 'unjudged'
        else:
            ok = n41 == 0 and all((w in per) == (not verdicts[w]) for w in verdicts)
            want_report = not all(verdicts.values())
            rec['verdict'] = 'pass' if ok else ('miss' if want_report and not per else
                                                 'false' if not want_report else 'kinds')
        rec['detail'] = 'oracle on S events %s' % verdicts
    return rec


def phase2(ctx, stream, st, rows, kept, n_out, n_in, log):
    pds = dict(kept)
    out_t = [r for r in rows if r[1] == 'out-of-window']
    in_t = [r for r in rows if r[1] != 'out-of-window']
    allc = {tid: [] for tid, _, _, _ in rows}
    for pidx, pd in kept:
        for tid in allc:
            allc[tid].extend(pd.cands[tid])
    plan = []
    notes = []
    qo = dict(zip([r[0] for r in out_t], L.quotas(n_out, len(out_t))))
    qi = dict(zip([r[0] for r in in_t], L.quotas(n_in, len(in_t))))
    for tid, side, req, _ in rows:
        q = qo[tid] if side == 'out-of-window' else qi[tid]
        cands = allc[tid]
        if len(cands) < q:
            notes.append('%s-%s: %d candidates, quota %d: all taken' % (st.sid, tid, len(cands), q))
        for c in L.draw(stream, cands, q):
            plan.append((tid, side, req, c))
    jobs = []
    for i, (tid, side, req, c) in enumerate(plan):
        pidx, evidx, v, k, t, (a, b, op) = c
        pd = pds[pidx]
        pad = pd.p.pad_of(v)
        jobs.append('job %d %s perturb=%s vpad=%d' % (i, pd.base + '_s.txt', L.v_to_pad(pad, a, b, op), pad))
    res = {}
    for j0 in range(0, len(jobs), 50):
        res.update(ctx.run(jobs[j0:j0 + 50], 'p_%s_%d' % (st.sid, j0)))
    recs = []
    for i, (tid, side, req, c) in enumerate(plan):
        r = res[str(i)]
        pd = pds[c[0]]
        if r.error:
            rec = {'template': tid, 'side': side, 'required': req, 'verdict': 'error', 'detail': r.error}
        else:
            rec = judge_run(st, pd, c, side, req, r)
            rec['template'] = tid
        rec['setting'] = st.sid
        recs.append(rec)
        bad = rec['verdict'] != 'pass' or not rec.get('vcheck', False) or not rec.get('latch_ok', False)
        if bad:
            fd = os.path.join(ctx.findings, '%s_%s_%03d' % (st.sid, tid, i))
            os.makedirs(fd, exist_ok=True)
            for ext in ('.s', '.hex', '_d.txt', '_s.txt'):
                shutil.copy(pd.base + ext, fd)
            pidx, evidx, v, k, t, (a, b, op) = c
            write(os.path.join(fd, 'site.json'), json.dumps(rec, indent=1, default=str) + '\n')
            write(os.path.join(fd, 'divs.txt'), '\n'.join(' '.join(map(str, x)) for x in (r.divs or [])) + '\n')
            write(os.path.join(fd, 'rerun.txt'), 'job X %s_s.txt perturb=%s vpad=%d dump=perturbed_s.txt\n' % (
                os.path.basename(pd.base), L.v_to_pad(pd.p.pad_of(v), a, b, op), pd.p.pad_of(v)))
    log('%s phase 2: %d runs' % (st.sid, len(recs)))
    return recs, notes, {tid: len(allc[tid]) for tid in allc}


def run_od(ctx, st, n, log):
    recs = []
    for case, i, prm in rs1od.instances(st, n):
        try:
            rec = rs1od.run_instance(ctx, st, case, i, prm)
        except RuntimeError as e:
            rec = {'case': case, 'inst': i, 'verdict': 'error', 'detail': str(e)}
        rec['setting'] = st.sid
        recs.append(rec)
    log('%s open-drain: %d instances' % (st.sid, len(recs)))
    return recs


def summarize(st, precs, pert, od, notes, ncand):
    kept = [r for r in precs if r['status'] == 'kept']
    s = {'setting': st.sid, 'row': st.row, 'E': st.E, 'L': st.L,
         'programs_generated': len(precs), 'programs': len(kept),
         'rejected': sum(r['status'] == 'rejected' for r in precs),
         'void': sum(r['status'] == 'void' for r in precs),
         'truncated_generated': sum(r['truncated'] for r in precs),
         'truncated_kept': sum(r['truncated'] for r in kept),
         'check_events': sum(r['check_events'] for r in kept),
         'selffed_divergences': sum(r['selffed_divs'] or 0 for r in kept),
         'selffed_not_ok': sum(not r['selffed_ok'] for r in kept)}
    s['truncation_rate'] = '%d/%d' % (s['truncated_generated'], len(precs))
    out = [r for r in pert if r['side'] == 'out-of-window']
    inn = [r for r in pert if r['side'] != 'out-of-window']
    s['out_denominator'] = sum(r['verdict'] != 'unjudged' for r in out)
    s['out_missed'] = sum(r['verdict'] == 'miss' for r in out)
    s['out_report_set_differs'] = sum(r['verdict'] == 'kinds' for r in out)
    s['in_denominator'] = sum(r['verdict'] != 'unjudged' for r in inn)
    s['in_false_reports'] = sum(r['verdict'] in ('false', 'kinds') for r in inn)
    s['branched'] = sum(bool(r.get('branched')) for r in pert)
    s['unjudged'] = sum(r['verdict'] == 'unjudged' for r in pert)
    s['errors'] = sum(r['verdict'] == 'error' for r in pert)
    s['vcheck_failed'] = sum(not r.get('vcheck', True) for r in pert)
    s['latch_inconsistent'] = sum(not r.get('latch_ok', True) for r in pert)
    s['oracle_disagrees'] = sum(not r.get('oracle_agrees', True) for r in pert if not r.get('branched'))
    per = {}
    for r in pert:
        d = per.setdefault(r['template'], {'side': r['side'], 'required': r['required'], 'n': 0, 'pass': 0,
                                           'miss': 0, 'false': 0, 'kinds': 0, 'unjudged': 0, 'branched': 0,
                                           'error': 0, 'candidates': ncand.get(r['template'], 0)})
        d['n'] += 1
        d[r['verdict']] = d.get(r['verdict'], 0) + 1
        d['branched'] += bool(r.get('branched'))
    for tid, nc in ncand.items():
        per.setdefault(tid, {'n': 0, 'candidates': nc})
    s['templates'] = per
    s['od_instances'] = len(od)
    s['od_false_reports'] = sum(r['verdict'] == 'false' for r in od)
    s['od_errors'] = sum(r['verdict'] not in ('pass', 'false') for r in od)
    s['od_by_case'] = {c: {'n': sum(r['case'] == c for r in od),
                           'false': sum(r['case'] == c and r['verdict'] == 'false' for r in od)}
                       for c in ('case1', 'case2')}
    s['notes'] = notes
    return s


def main(argv=None):
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument('--seed-hex')
    g.add_argument('--seed-text')
    ap.add_argument('--out', required=True)
    ap.add_argument('--settings', default=','.join(s.sid for s in L.SETTINGS))
    ap.add_argument('--build', default=None)
    ap.add_argument('--programs', type=int, default=50)
    ap.add_argument('--min-events', type=int, default=600)
    ap.add_argument('--n-out', type=int, default=300)
    ap.add_argument('--n-in', type=int, default=300)
    ap.add_argument('--od', type=int, default=20)
    ap.add_argument('--table', default=L.TABLE, help='perturbation table (default: delivery 3, draft3)')
    a = ap.parse_args(argv)
    seed = bytes.fromhex(a.seed_hex) if a.seed_hex else L.dev_seed(a.seed_text)
    os.makedirs(a.out, exist_ok=True)
    ctx = Ctx(L.Tools(a.build, os.path.join(a.out, 'work')), a.out)
    logf = open(os.path.join(a.out, 'log.txt'), 'w')

    def log(m):
        logf.write(m + '\n')
        logf.flush()
    t0 = time.time()
    stream = L.Stream(seed)
    table = L.load_table(a.table)
    sts = [L.SETTING[x] for x in a.settings.split(',')]
    import hashlib
    table_sha = hashlib.sha256(open(a.table, 'rb').read()).hexdigest()
    log('seed %s settings %s table %s sha256 %s' % (seed.hex(), [s.sid for s in sts], a.table, table_sha))
    p1 = {}
    for st in sts:
        rows = L.table_rows(st, table)
        recs, kept = phase1(ctx, stream, st, rows, a.programs, a.min_events, log)
        p1[st.sid] = (rows, recs, kept)
    log('stream offset after phase 1: %d' % stream.pos)
    summ, allp, allpert, allod = [], [], [], []
    for st in sts:
        rows, recs, kept = p1[st.sid]
        pert, notes, ncand = phase2(ctx, stream, st, rows, kept, a.n_out, a.n_in, log)
        od = run_od(ctx, st, a.od, log)
        summ.append(summarize(st, recs, pert, od, notes, ncand))
        summ[-1]['provisional'] = L.provisional(st, table)
        allp += recs
        allpert += pert
        allod += od
    log('stream offset after phase 2: %d' % stream.pos)
    elapsed = time.time() - t0
    rep = {'seed': seed.hex(), 'settings': summ, 'elapsed_s': round(elapsed, 1), 'rs1sim_calls': ctx.njobs,
           'stream_bytes': stream.pos, 'table': os.path.relpath(a.table, L.REPO), 'table_sha256': table_sha,
           'settings_run': [s.sid for s in sts]}
    write(os.path.join(a.out, 'report.json'), json.dumps(rep, indent=1, default=str) + '\n')
    write(os.path.join(a.out, 'report.txt'), report_text(rep))
    cols = ['setting', 'pidx', 'subseed', 'words', 'check', 'od', 'status', 'truncated', 'trunc_cycle',
            'check_events', 'run_cycles', 'selffed_divs', 'selffed_latch', 'selffed_divcnt', 'selffed_events_equal',
            'selffed_export_diff', 'xcheck', 'passive', 'selffed_ok', 'why']
    write(os.path.join(a.out, 'programs.tsv'), tsv(cols, allp))
    cols = ['setting', 'template', 'side', 'required', 'pidx', 'evidx', 'vpin', 't', 'a', 'b', 'op', 'verdict',
            'reports', 'first_det', 'branched', 'oracle', 'oracle_agrees', 'vcheck', 'latch_ok', 'detail']
    write(os.path.join(a.out, 'perturb.tsv'), tsv(cols, allpert))
    cols = ['setting', 'case', 'inst', 'verdict', 'reports', 'r', 't', 'gap', 'detail']
    write(os.path.join(a.out, 'od.tsv'), tsv(cols, allod))
    shutil.rmtree(ctx.work, ignore_errors=True)
    logf.close()
    return rep


def tsv(cols, recs):
    lines = ['\t'.join(cols)]
    for r in recs:
        lines.append('\t'.join(str(r.get(c, '')) for c in cols))
    return '\n'.join(lines) + '\n'


def report_text(rep):
    o = ['RS-1 development run: seed %s' % rep['seed'], 'elapsed %s s, rs1sim calls %s, stream bytes %s' % (
        rep['elapsed_s'], rep['rs1sim_calls'], rep['stream_bytes']),
        'table %s (sha256 %s); settings run %s' % (rep.get('table'), rep.get('table_sha256'),
                                                   ','.join(rep.get('settings_run', []))), '']
    for s in rep['settings']:
        o.append('%s (%s, E=%d, L=%d)%s' % (s['setting'], s['row'], s['E'], s['L'],
                                            ' PROVISIONAL (table source column)' if s.get('provisional') else ''))
        for k in ('programs', 'programs_generated', 'truncation_rate', 'truncated_kept', 'void', 'rejected',
                  'check_events', 'selffed_divergences', 'selffed_not_ok', 'out_denominator', 'out_missed',
                  'out_report_set_differs', 'in_denominator', 'in_false_reports', 'branched', 'unjudged', 'errors',
                  'vcheck_failed', 'latch_inconsistent', 'oracle_disagrees', 'od_instances', 'od_false_reports',
                  'od_errors'):
            o.append('  %-24s %s' % (k, s[k]))
        o.append('  od_by_case               %s' % s['od_by_case'])
        o.append('  template  side                  required     cand    n pass miss false kinds unj branched')
        for tid, d in s['templates'].items():
            o.append('  %-8s  %-20s  %-11s %6s %4s %4s %4s %5s %5s %3s %8s' % (
                tid, d.get('side', ''), d.get('required', ''), d.get('candidates', ''), d.get('n', 0),
                d.get('pass', 0), d.get('miss', 0), d.get('false', 0), d.get('kinds', 0), d.get('unjudged', 0),
                d.get('branched', 0)))
        for n in s['notes']:
            o.append('  note: ' + n)
        o.append('')
    return '\n'.join(o) + '\n'


if __name__ == '__main__':
    main()

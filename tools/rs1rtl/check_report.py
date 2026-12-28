#!/usr/bin/env python3
"""Check of an RS-1 RTL report against the table and docs/plans/2026-11-14-rs1-counts.md (W7-A6, role 乙,
2026-12-06; docs/plans/w7-a6/README.md §design D.5-D.6 and §counts C.3).

  check_report.py DIR [--table TSV] [--official | --rehearsal]

Reads DIR/report.json, DIR/perturb.tsv, DIR/od.tsv, DIR/programs.tsv and the table (default: the table of record,
draft3; its sha256 must be cd7b52ea…f5055955 unless --table names another file, which is then reported). Checks:
  K1 settings: with --official exactly the 19 settings of rs1-counts §1 in that order (rs1lib.SETTINGS), and the
     counts of rs1-counts (programs 50, min_events 600, n_out 300, n_in 300, od 20), and the report says run=official
     with no planted runner; with --rehearsal the same except the counts, and run=rehearsal (K0 with either: the
     table of record); otherwise the settings the report names, each a known setting
  K2 per setting: the templates run are exactly the table's rows of the setting (same ids, sides and required
     results; none dropped, none added); each template's quota is rs1-counts §3's equal split in table order of
     its side; the number run is min(quota, candidates)
  K3 per setting: kept programs >= programs and their CHECK-pin events >= min_events; programs.tsv agrees
  K4 per setting: open-drain instances = od for each of the two cases
  K5 every perturb.tsv row: its required result is the table's for (setting row, E, L, template) - read from the
     table here, not from the runner - and its verdict is recomputed from the RTL observation columns (reports,
     hidden, branched) by the rule of README D.5 (for branched rows the verdict must be one the oracle rule allows:
     not checked beyond the side, see README §contract)
  K6 denominators: out-of-window = judged rows of out-of-window templates only; the 0-false-report denominator =
     judged rows of the admissible-in-window and admissible-unchecked templates; per class and side the sums equal
     the side totals; report.json's numbers equal the sums over the rows
  K7 the verdict line of report.json equals the one recomputed from the rows
     W7-A6b (2026-12-07): K7 recomputes every number of the verdict line (programs, out_window, in_window_false,
     unjudged, hidden, selffed_div, opendrain_cases, opendrain_false, failures with each of its terms) and the
     verdict from the rows of programs.tsv, perturb.tsv and od.tsv, as README D.6 defines them; every per-setting
     field of report.json behind them and the per-class denominators (n, judged, failed per class and side) must
     equal the recomputed ones; the verdict must be PASS iff the recomputed criteria hold and the line's check= is
     not FAIL; report.txt's last line must equal the verdict line once it carries check=
  K1 also always, with or without flags (W7-A6b, role 丁's F1): the run label against the official field, the seed
     source and the planted runner: run=official iff official is true, and then a hex seed and no planted runner;
     run=rehearsal only with a text seed, official false and no planted runner; a text seed must hash to the seed;
     the verdict line's run= must be the report's run
Prints one line per finding "RS1RTL CHECK WRONG <K> <detail>" and last "RS1RTL CHECK PASS settings=<n> rows=<r>"
(exit 0) or "RS1RTL CHECK FAIL wrong=<n>" (exit 1); 2 on a usage error.
"""
import argparse
import csv
import hashlib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, os.path.join(REPO, 'tools', 'rs1'))
import rs1lib as L  # noqa: E402

RECORD_SHA = 'cd7b52eaa61c5844'
RECORD_SHA_TAIL = 'f5055955'
OFFICIAL_COUNTS = {'programs': 50, 'min_events': 600, 'n_out': 300, 'n_in': 300, 'od': 20}
KINDS = {1: 'LATE', 2: 'EXTRA'}


csv.field_size_limit(1 << 30)  # a reports column of a long-diverging instance exceeds csv's default 128 KiB


def rows_of(path):
    with open(path) as f:
        return list(csv.DictReader(f, delimiter='\t'))


def recompute(required, pin, reports, hidden):
    """README D.5 for a non-branched row, from the reports column 'c:n:kind:vpN:code;...'."""
    per, n41, unl = {}, 0, 0
    reps = [x for x in reports.split(';') if x]
    for x in reps:
        c, n, kind, vp, code = x.split(':')
        kind, vp, code = int(kind), int(vp[2:]), int(code)
        if kind in KINDS:
            per.setdefault(vp, set()).add(KINDS[kind])
        elif kind == 3 and code == 0x41:
            n41 += 1
        elif kind == 0:
            unl += 1
    if required == 'no report':
        return 'pass' if not reps else 'false'
    want = set(required.split('+'))
    if not reps:
        return 'miss'
    got = per.get(pin, set())
    contra = any(v != pin for v in per) or n41 > 0 or not got <= want
    if hidden == 0 and unl == 0:
        return 'pass' if got == want and not contra else 'kinds'
    if contra:
        return 'kinds'
    return 'pass-hidden' if got == want else 'kinds-hidden'


def toint(x):
    x = (x or '').strip()
    return int(x) if x.lstrip('-').isdigit() else 0


SIDES = ('out-of-window', 'admissible-in-window', 'admissible-unchecked')
FAILS = ('miss', 'kinds', 'kinds-hidden', 'false', 'error')
FAIL_TERMS = ('out_missed', 'out_kinds', 'out_kinds_hidden', 'in_false', 'in_miss', 'errors', 'vcheck_failed',
              'latch_inconsistent', 'drive_differs', 'pass2_differs', 'od_errors', 'passive', 'selffed_not_ok',
              'rtl_cfgviol')


def recount(nm, progs, pert, od):
    """README D.5-D.6 from the rows of one setting (W7-A6b: the report check's own count, not the runner's)."""
    pr = [p for p in progs if p['setting'] == nm]
    kp = [p for p in pr if p['status'] == 'kept']
    rows = [r for r in pert if r['setting'] == nm]
    orow = [r for r in od if r['setting'] == nm]
    out = [r for r in rows if r['side'] == 'out-of-window']
    adm = [r for r in rows if r['side'] in ('admissible-in-window', 'admissible-unchecked')]
    v = lambda rs, *vs: sum(r['verdict'] in vs for r in rs)  # noqa: E731
    s = {'programs': len(kp), 'programs_generated': len(pr),
         'selffed_reports': sum(toint(p['selffed_reports']) for p in kp),
         'selffed_not_ok': sum(p['selffed_ok'] != 'True' for p in kp),
         'drive_differs': sum(p['drive_differs'] == 'True' for p in kp),
         'rtl_cfgviol': sum(p['rtl_cfgviol'] not in ('', '[]') for p in kp),
         'passive': sum(toint(p['passive']) for p in kp),
         'out_required': len(out) - v(out, 'unjudged'), 'out_detected': v(out, 'pass', 'pass-hidden'),
         'out_missed': v(out, 'miss'), 'out_kinds': v(out, 'kinds'), 'out_kinds_hidden': v(out, 'kinds-hidden'),
         'in_judged': len(adm) - v(adm, 'unjudged'), 'in_false': v(adm, 'false', 'kinds', 'kinds-hidden'),
         'in_miss': v(adm, 'miss'), 'hidden_instances': v(rows, 'pass-hidden'), 'unjudged': v(rows, 'unjudged'),
         'errors': v(rows, 'error'),
         'vcheck_failed': sum(r['vcheck'] != 'True' for r in rows if r['verdict'] != 'error'),
         'latch_inconsistent': sum(r['latch_ok'] != 'True' for r in rows if r['verdict'] != 'error'),
         'pass2_differs': sum(r['pass2'] != '' for r in rows),
         'od_instances': len(orow), 'od_false_reports': v(orow, 'false'),
         'od_errors': len(orow) - v(orow, 'pass', 'false')}
    s['od_by_case'] = {c: {'n': sum(r['case'] == c for r in orow),
                           'false': sum(r['case'] == c and r['verdict'] == 'false' for r in orow),
                           'errors': sum(r['case'] == c and r['verdict'] not in ('pass', 'false') for r in orow)}
                       for c in ('case1', 'case2')}
    cls = {}
    for r in rows:
        d = cls.setdefault(r['class'], {sd: {'n': 0, 'judged': 0, 'failed': 0} for sd in SIDES})
        if r['side'] not in d:
            continue
        d[r['side']]['n'] += 1
        d[r['side']]['judged'] += r['verdict'] != 'unjudged'
        d[r['side']]['failed'] += r['verdict'] in FAILS
    s['classes'] = cls
    return s


def recompute_line(run, ss):
    """The verdict line of README D.6 without check= and verdict=, and whether the criteria hold, from recount()."""
    t = lambda k: sum(s[k] for s in ss)  # noqa: E731
    od_ok = sum(1 for c in ('case1', 'case2')
                if all(s['od_by_case'][c]['n'] > 0 and s['od_by_case'][c]['false'] == 0
                       and s['od_by_case'][c]['errors'] == 0 for s in ss))
    fails = sum(t(k) for k in FAIL_TERMS)
    ok = (fails == 0 and t('out_detected') == t('out_required') and t('out_required') > 0 and t('in_judged') > 0
          and od_ok == 2 and t('selffed_reports') == 0)
    line = ('RS1RTL SUMMARY run=%s programs=%d/%d settings=%d out_window=%d/%d in_window_false=%d/%d unjudged=%d '
            'hidden=%d selffed_div=%d opendrain_cases=%d/2 opendrain_false=%d/%d failures=%d' % (
                run, t('programs'), t('programs_generated'), len(ss), t('out_detected'), t('out_required'),
                t('in_false'), t('in_judged'), t('unjudged'), t('hidden_instances'), t('selffed_reports'), od_ok,
                t('od_false_reports'), t('od_instances'), fails))
    return line, ok


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('dir')
    ap.add_argument('--table', default=L.TABLE)
    ap.add_argument('--official', action='store_true')
    ap.add_argument('--rehearsal', action='store_true')
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        print('RS1RTL CHECK FAIL usage')
        return 2
    wrong = []

    def bad(k, msg):
        wrong.append((k, msg))
        print('RS1RTL CHECK WRONG %s %s' % (k, msg))
    try:
        rep = json.load(open(os.path.join(a.dir, 'report.json')))
        pert = rows_of(os.path.join(a.dir, 'perturb.tsv'))
        od = rows_of(os.path.join(a.dir, 'od.tsv'))
        progs = rows_of(os.path.join(a.dir, 'programs.tsv'))
    except (OSError, ValueError) as e:
        print('RS1RTL CHECK FAIL cannot read the report: %s' % e)
        return 1
    tsha = hashlib.sha256(open(a.table, 'rb').read()).hexdigest()
    if os.path.abspath(a.table) == os.path.abspath(L.TABLE):
        if not (tsha.startswith(RECORD_SHA) and tsha.endswith(RECORD_SHA_TAIL)):
            bad('K0', 'the table of record has sha256 %s' % tsha)
    else:
        print('RS1RTL CHECK NOTE table %s sha256 %s (not the table of record)' % (a.table, tsha))
        if a.official or a.rehearsal:
            bad('K0', 'an official or rehearsal check needs the table of record')
    if rep.get('table_sha256') != tsha:
        bad('K0', 'report table sha256 %s, checked table %s' % (rep.get('table_sha256'), tsha))
    table = L.load_table(a.table)
    names = [s['setting'] for s in rep['settings']]
    if a.official and a.rehearsal:
        print('RS1RTL CHECK FAIL usage: --official and --rehearsal')
        return 2
    if a.official or a.rehearsal:
        kind = 'official' if a.official else 'rehearsal'
        if names != [s.sid for s in L.SETTINGS]:
            bad('K1', 'settings %s are not the 19 of rs1-counts 1' % names)
        if a.official and rep.get('counts') != OFFICIAL_COUNTS:
            bad('K1', 'counts %s are not rs1-counts %s' % (rep.get('counts'), OFFICIAL_COUNTS))
        if rep.get('run') != kind or bool(rep.get('official')) != a.official or rep.get('bad'):
            bad('K1', 'the report is not a %s run (run=%s official=%s bad=%r)' % (kind, rep.get('run'), rep.get('official'),
                                                                               rep.get('bad')))
        if ('run=%s ' % kind) not in rep.get('verdict_line', ''):
            bad('K1', 'the verdict line does not say run=%s' % kind)
    # K1 always (W7-A6b F1): the run label against the official field, the seed source and the planted runner
    run, off, src, pb = rep.get('run'), rep.get('official'), rep.get('seed_source'), rep.get('bad')
    if run not in ('official', 'rehearsal', 'development'):
        bad('K1', 'run=%r is not official, rehearsal or development' % (run,))
    if src not in ('hex', 'text'):
        bad('K1', 'the report does not name its seed source (seed_source=%r)' % (src,))
    if run == 'official' and not (off is True and src == 'hex' and not pb):
        bad('K1', 'run=official needs --official --seed-hex and no planted runner (official=%r seed_source=%r bad=%r)'
            % (off, src, pb))
    if off and run != 'official':
        bad('K1', 'official=%r with run=%s' % (off, run))
    if run == 'rehearsal' and not (src == 'text' and not off and not pb):
        bad('K1', 'run=rehearsal needs --rehearsal --seed-text and no planted runner (official=%r seed_source=%r bad=%r)'
            % (off, src, pb))
    if src == 'text' and L.dev_seed(rep.get('seed_text') or '').hex() != rep.get('seed'):
        bad('K1', 'the seed is not the SHA-256 of the seed text %r' % (rep.get('seed_text'),))
    if src == 'hex' and rep.get('seed_text'):
        bad('K1', 'a hex seed with a seed text %r' % (rep.get('seed_text'),))
    if not rep.get('verdict_line', '').startswith('RS1RTL SUMMARY run=%s ' % run):
        bad('K1', 'the verdict line does not say run=%s' % run)
    cnt = rep['counts']
    for nm in names:
        if nm not in L.SETTING:
            bad('K1', 'unknown setting %s' % nm)
    tot = {'out_required': 0, 'out_detected': 0, 'in_judged': 0, 'in_false': 0}
    for s in rep['settings']:
        nm = s['setting']
        if nm not in L.SETTING:
            continue
        st = L.SETTING[nm]
        trows = L.table_rows(st, table)
        rows = [r for r in pert if r['setting'] == nm]
        # K2
        tids = [t for t, _, _, _ in trows]
        ran = sorted(set(r['template'] for r in rows))
        if set(s['templates']) != set(tids):
            bad('K2', '%s: templates in the report %s, table %s' % (nm, sorted(s['templates']), tids))
        for t in sorted(set(tids) - set(ran)):
            if s['templates'].get(t, {}).get('candidates', 0) > 0:
                bad('K2', '%s: template %s has candidates but no run' % (nm, t))
        for t in sorted(set(ran) - set(tids)):
            bad('K2', '%s: template %s is not a table row of the setting' % (nm, t))
        out_t = [t for t, sd, _, _ in trows if sd == 'out-of-window']
        in_t = [t for t, sd, _, _ in trows if sd != 'out-of-window']
        q = dict(zip(out_t, L.quotas(cnt['n_out'], len(out_t))))
        q.update(zip(in_t, L.quotas(cnt['n_in'], len(in_t))))
        for t, sd, req, row in trows:
            d = s['templates'].get(t, {})
            n = sum(1 for r in rows if r['template'] == t)
            if d.get('quota') != q[t]:
                bad('K2', '%s %s: quota %s, rs1-counts gives %d' % (nm, t, d.get('quota'), q[t]))
            if n != min(q[t], d.get('candidates', -1)):
                bad('K2', '%s %s: %d runs, want min(quota %d, candidates %s)' % (nm, t, n, q[t], d.get('candidates')))
            for r in rows:
                if r['template'] == t and (r['side'] != sd or r['required'] != req):
                    bad('K5', '%s %s: row side/required %s/%s, table %s/%s' % (nm, t, r['side'], r['required'], sd, req))
                    break
        # K3
        kp = [p for p in progs if p['setting'] == nm and p['status'] == 'kept']
        if len(kp) < cnt['programs'] or s['programs'] != len(kp):
            bad('K3', '%s: %d kept programs (report %s), want >= %d' % (nm, len(kp), s['programs'], cnt['programs']))
        ev = sum(int(p['check_events'] or 0) for p in kp)
        if ev < cnt['min_events']:
            bad('K3', '%s: %d CHECK-pin events, want >= %d' % (nm, ev, cnt['min_events']))
        # K4
        for c in ('case1', 'case2'):
            n = sum(1 for r in od if r['setting'] == nm and r['case'] == c)
            if n != cnt['od']:
                bad('K4', '%s %s: %d instances, want %d' % (nm, c, n, cnt['od']))
        # K5
        req_of = {t: req for t, _, req, _ in trows}
        side_of = {t: sd for t, sd, _, _ in trows}
        for r in rows:
            if r['verdict'] in ('error', 'unjudged') or r['branched'] == 'True':
                continue
            want = recompute(req_of.get(r['template'], '?'), int(r['vpin']), r['reports'], int(r['hidden'] or 0))
            if want != r['verdict']:
                bad('K5', '%s %s p%s ev%s: verdict %s, the table and the RTL reports give %s' % (
                    nm, r['template'], r['pidx'], r['evidx'], r['verdict'], want))
        # K6
        judged = [r for r in rows if r['verdict'] != 'unjudged']
        o = [r for r in judged if side_of.get(r['template']) == 'out-of-window']
        i = [r for r in judged if side_of.get(r['template']) in ('admissible-in-window', 'admissible-unchecked')]
        if len(o) + len(i) != len(judged):
            bad('K6', '%s: %d judged rows in no denominator' % (nm, len(judged) - len(o) - len(i)))
        det = sum(r['verdict'] in ('pass', 'pass-hidden') for r in o)
        fal = sum(r['verdict'] in ('false', 'kinds', 'kinds-hidden') for r in i)
        for k, v in (('out_required', len(o)), ('out_detected', det), ('in_judged', len(i)), ('in_false', fal)):
            if s[k] != v:
                bad('K6', '%s: report %s = %s, rows give %d' % (nm, k, s[k], v))
            tot[k] += v
        for sd in ('out-of-window', 'admissible-in-window', 'admissible-unchecked'):
            n_cls = sum(d[sd]['judged'] for d in s['classes'].values())
            n_rows = sum(1 for r in judged if r['side'] == sd)
            if n_cls != n_rows:
                bad('K6', '%s %s: class judged sum %d, rows %d' % (nm, sd, n_cls, n_rows))
    # K7
    line = rep.get('verdict_line', '')
    want = 'out_window=%d/%d in_window_false=%d/%d' % (tot['out_detected'], tot['out_required'], tot['in_false'],
                                                     tot['in_judged'])
    if want not in line:
        bad('K7', 'verdict line %r lacks %r' % (line, want))
    # K7, W7-A6b: every number of the verdict line and the verdict, recomputed from the rows
    ss = []
    for s in rep['settings']:
        rc = recount(s['setting'], progs, pert, od)
        ss.append(rc)
        for k, x in rc.items():
            if s.get(k) != x:
                bad('K7', '%s: report.json %s = %s, the rows give %s' % (s['setting'], k, s.get(k), x))
    for nm in sorted(set(r['setting'] for r in pert + od + progs) - set(names)):
        bad('K7', 'rows of setting %s, which the report does not list' % nm)
    exp, crit = recompute_line(rep.get('run'), ss)
    m = re.match(r'^(.*?)(?: check=(PASS|FAIL))? verdict=(PASS|FAIL)$', line)
    if not m:
        bad('K7', 'verdict line %r does not end in [check=PASS|FAIL] verdict=PASS|FAIL' % line)
    else:
        if m.group(1) != exp:
            bad('K7', 'verdict line %r, the rows give %r' % (m.group(1), exp))
        vwant = 'PASS' if crit and m.group(2) != 'FAIL' else 'FAIL'
        if m.group(3) != vwant:
            bad('K7', 'verdict=%s, the rows give verdict=%s (criteria %s, check=%s)' % (
                m.group(3), vwant, 'met' if crit else 'not met', m.group(2)))
        tp = os.path.join(a.dir, 'report.txt')
        if m.group(2) and os.path.exists(tp):
            last = (open(tp).read().rstrip('\n').split('\n') or [''])[-1]
            if last != line:
                bad('K7', 'report.txt ends in %r, report.json has %r' % (last, line))
    if wrong:
        print('RS1RTL CHECK FAIL wrong=%d' % len(wrong))
        return 1
    print('RS1RTL CHECK PASS settings=%d rows=%d' % (len(names), len(pert)))
    return 0


if __name__ == '__main__':
    sys.exit(main())

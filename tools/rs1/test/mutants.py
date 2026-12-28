#!/usr/bin/env python3
"""Mutants of the RS-1 generator, checker, engine, sampling and judge (W3-R). Each mutant is one textual change
(the old text must occur exactly once). For each mutant the Python files are copied into a scratch tree whose
tools/drand and docs are links to the real ones, the change is applied, and test_rs1.py runs there against the
built pasm and rs1sim (--build). A mutant is killed when the suite exits non-zero. The rs1sim mutant (M13) needs a
rebuild: it copies the whole source tree, edits rs1sim.ml and runs dune.

  python3 tools/rs1/test/mutants.py --build _build/default [--only M1,M2] [--full]

Without --full a mutant runs only the tests named in its row (the ones meant to catch it); --full runs the whole
suite for every mutant. Prints one KILLED/SURVIVED line per mutant and exits 1 if any survives.
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
RS1 = os.path.dirname(HERE)
REPO = os.path.normpath(os.path.join(RS1, '..', '..'))

# (id, file, old, new, what it breaks, tests meant to catch it)
MUTANTS = [
    ('M1', 'rs1lib.py', "        elif cls == 'INIT':\n", "        elif cls == 'INIT_':\n",
     'checker: INIT word not rejected (item 2)', 'checker_rejects_item_1_2_violations'),
    ('M2', 'rs1lib.py', "            if not (5 <= ins <= 12 and osel[ins - 5] == 1 + v):",
     "            if not (5 <= ins <= 12):",
     'checker: CHECK pin INSEL may select any uio pad (R0 observation path)',
     'checker_rejects_item_1_2_violations'),
    ('M3', 'rs1lib.py', "    for op in after_start:\n", "    for op in after_start[:0]:\n",
     'checker: host writes while core0 runs not rejected (R0)', 'checker_rejects_item_1_2_violations'),
    ('M4', 'rs1lib.py', "        if e.v in last and e.t - last[e.v] < S:", "        if e.v in last and e.t - last[e.v] < S - 1:",
     'item 3: spacing E+L+2 accepted (off by one)', 'item3_truncates_at_first_violation'),
    ('M5', 'rs1run.py', "    N = tv\n    dtext, _ = L.script_text", "    N = tv + 1\n    dtext, _ = L.script_text",
     'truncation keeps the violating event', 'item3_truncates_at_first_violation'),
    ('M6', 'rs1lib.py', "V_TO_PAD = 2 ", "V_TO_PAD = 1 ",
     'V-to-pad offset 1 instead of 2', 'v_domain_change_through_pad_stimulus,known_perturbations_G00'),
    ('M7', 'rs1lib.py', "        return (t + LAM - E - 1, t + LAM - 1, setl(e.y))\n    if tid == 'SH2'",
     "        return (t + LAM - E, t + LAM - 1, setl(e.y))\n    if tid == 'SH2'",
     'SH1 shift off by one (lands on the window start)', 'template_spans_match_the_table,known_perturbations_G14'),
    ('M8', 'rs1lib.py', "            if r < lim:\n", "            if r < (1 << 32):\n",
     'sampling bias: no rejection of the tail', 'below_rejects_the_tail'),
    ('M9', 'rs1lib.py', "    if got == want and not other and n41 == 0:", "    if got & want and not other and n41 == 0:",
     'judge: EXTRA+LATE satisfied by one kind (wrong expected result)', 'judge_required_results'),
    ('M10', 'rs1lib.py', "    return t + LAM - st.E if st.E <= LAM else t - 1",
     "    return t + LAM - st.E if st.E <= LAM + 2 else t - 1",
     'GL4 pulse start regime boundary moved (E = 4, 5 take t+λ-E)', 'template_spans_match_the_table'),
    ('M11', 'rs1lib.py', "    if tid == 'SH5' and kind == 'REL':\n        return (t + LAM - E - 1, t + LAM - 1, setl(1 - e.y))",
     "    if tid == 'SH5' and kind == 'REL':\n        return (t + LAM - E - 1, t + LAM - 1, setl(e.y))",
     'SH5 sets the held level (identity perturbation)', 'template_spans_match_the_table,known_perturbations_G00'),
    ('M12', 'rs1lib.py', "            g.emit('WAIT TICK, %s%s' % (mode, anc))\n        filler()",
     "            g.emit('WAIT TICK, %s%s' % (mode, anc))\n        g.emit('INIT vp0, HIGH')",
     'generator: emits an INIT word (item 2 not enforced)', 'generated_programs_meet_items_1_2'),
    ('M14', 'rs1lib.py', "    if name == 'NCO_CTL':\n        return (R.below(2)) | (R.below(16) << 4)",
     "    if name == 'NCO_CTL':\n        return (R.below(4)) | (R.below(16) << 4)",
     'generator: CFGW NCO_CTL may set FOLLOW_EN', 'generated_programs_meet_items_1_2'),
    ('M15', 'rs1lib.py', "            ('wcfg', 0, 0x18, p.check), ('wcfg', 0, 0x19, st.E | (st.L << 8))]",
     "            ('wcfg', 0, 0x18, p.check | 0x10), ('wcfg', 0, 0x19, st.E | (st.L << 8))]",
     'generator: LEARN = 1 in the host configuration', 'generated_programs_meet_items_1_2'),
    ('M16', 'rs1lib.py', "        if b.t - a.t < st.S:\n            return None", "        if b.t - a.t < st.S - 100:\n            return None",
     'oracle: R1 not required for the row-by-row reading', 'oracle_admissible_set'),
    ('M17', 'rs1lib.py', "            if len(zone) > 1:", "            if len(zone) > 2:",
     'oracle: two changes in the REL claim zone admitted', 'oracle_admissible_set'),
    ('M18', 'rs1lib.py', "            m0, m1 = md(o0, e0, d0, v), md(o1, e1, d0, v)",
     "            m0, m1 = md(o0, e0, d0, v), md(o1, e1, d0, v) if v else md(o1, o1, d0, v)",
     'model events: vpin 0 MD from the wrong latch', 'model_events_kinds,item3_truncates_at_first_violation'),
    ('M19', 'rs1lib.py', "    return [n_total // k + (1 if i < n_total % k else 0) for i in range(k)]",
     "    return [n_total // k for i in range(k)]",
     'sampling: quotas lose the remainder (fewer than 300 drawn)', 'sampling_quota_and_determinism'),
    ('M20', 'rs1lib.py', "    if tail and (tail[0] + st.WC <= u1 or len(tail) > 1):",
     "    if tail and (tail[0] <= u1 or len(tail) > 1):",
     'oracle: a claim still pending at the run end counted as a violation', 'oracle_admissible_set'),
    ('M21', 'rs1lib.py', "TABLE = os.path.join(REPO, 'docs', 'plans', '2026-11-14-rs1-table', 'draft3', 'perturbation-table.tsv')",
     "TABLE = os.path.join(REPO, 'docs', 'plans', '2026-11-14-rs1-table', 'draft2', 'perturbation-table.tsv')",
     'table delivery 2 left as the default (A2: delivery 3 is the table of record)', 'table_draft3_is_the_default,template_spans_match_the_table'),
    ('M22', 'rs1lib.py', "    Setting('SPIs40', 'SPIs@40MHz', 2, 2, 25),", "    Setting('SPIs40', 'SPIs@40MHz', 2, 2, 20),",
     'SPIs@40MHz run at the 50 MHz period', 'settings_in_counts_order'),
    ('M23', 'rs1lib.py', "and 'PROVISIONAL' in r['source']", "and 'provisional' in r['source']",
     'PROVISIONAL read from the wrong marker (I2Cm "not provisional")', 'settings_in_counts_order'),
    ('M24', 'rs1lib.py', "            out.append((r['id'].split('-', 1)[1], r['side'], r['required result'], r))",
     "            out.append((r['id'].split('-', 1)[1], 'admissible-unchecked' if r['side'] == 'admissible-in-window' else r['side'], r['required result'], r))",
     'draft2 side change lost (in-window read as unchecked)', 'g52_sides_under_draft2,known_perturbations_I2CmF50'),
    ('M25', 'rs1lib.py', "    Setting('I2CmS40', 'I2CmS@40MHz', 78, 78, 25),", "    Setting('I2CmS40', 'I2CmS@40MHz', 98, 98, 25),",
     'I2CmS@40MHz with the 50 MHz E and L', 'settings_in_counts_order,template_spans_match_the_table'),
    ('M26', 'rs1lib.py', "    Setting('I2CmF50', 'I2CmF@50MHz', 26, 1, 20),", "    Setting('I2CmF50', 'I2CmF@50MHz', 26, 2, 20),",
     'I2CmF@50MHz with L = 2 (A2: L = 1)', 'settings_in_counts_order,known_perturbations_I2CmF50,template_spans_match_the_table'),
]
SIM_MUTANT = ('M13', 'rs1sim.ml', "    let uio = (o.M.uio_oe land o.M.uio_out) lor (lnot o.M.uio_oe land uio_ext) land 0xFF in",
              "    let uio = uio_ext land 0xFF in",
              'rs1sim: open loop (own pad drive not on the pad / in V)', 'closed_loop_open_drain_and_xcheck')


def apply(path, old, new):
    s = open(path).read()
    n = s.count(old)
    if n != 1:
        raise SystemExit('mutant text occurs %d times in %s: %r' % (n, path, old))
    open(path, 'w').write(s.replace(old, new))


def run_py(mid, fname, old, new, tests, build, full):
    tmp = tempfile.mkdtemp(prefix='rs1mut_')
    try:
        os.makedirs(os.path.join(tmp, 'tools', 'rs1', 'test'))
        for f in os.listdir(RS1):
            if f.endswith('.py'):
                shutil.copy(os.path.join(RS1, f), os.path.join(tmp, 'tools', 'rs1', f))
        shutil.copy(os.path.join(HERE, 'test_rs1.py'), os.path.join(tmp, 'tools', 'rs1', 'test'))
        os.symlink(os.path.join(REPO, 'tools', 'drand'), os.path.join(tmp, 'tools', 'drand'))
        os.symlink(os.path.join(REPO, 'docs'), os.path.join(tmp, 'docs'))
        apply(os.path.join(tmp, 'tools', 'rs1', fname), old, new)
        cmd = [sys.executable, os.path.join(tmp, 'tools', 'rs1', 'test', 'test_rs1.py'), '--build', build]
        if not full:
            cmd += ['--only', tests]
        r = subprocess.run(cmd, capture_output=True, text=True)
        return r.returncode, r.stdout
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def run_sim(mid, fname, old, new, tests, full):
    tmp = tempfile.mkdtemp(prefix='rs1mutsim_')
    try:
        for f in ('dune-project', 'model', 'tools', 'hw', 'docs', 'test'):
            src = os.path.join(REPO, f)
            if os.path.isdir(src):
                shutil.copytree(src, os.path.join(tmp, f), ignore=shutil.ignore_patterns('_build', '_rs1work'))
            elif os.path.exists(src):
                shutil.copy(src, os.path.join(tmp, f))
        apply(os.path.join(tmp, 'tools', 'rs1', fname), old, new)
        b = subprocess.run(['dune', 'build', '--root', tmp, 'tools/rs1/rs1sim.exe', 'tools/asm/pasm.exe'],
                           capture_output=True, text=True, cwd=tmp)
        if b.returncode != 0:
            return 99, b.stdout + b.stderr
        cmd = [sys.executable, os.path.join(tmp, 'tools', 'rs1', 'test', 'test_rs1.py'), '--build',
               os.path.join(tmp, '_build', 'default')]
        if not full:
            cmd += ['--only', tests]
        r = subprocess.run(cmd, capture_output=True, text=True)
        return r.returncode, r.stdout
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    args = sys.argv[1:]
    build, only, full = None, None, False
    while args:
        a = args.pop(0)
        if a == '--build':
            build = os.path.abspath(args.pop(0))
        elif a == '--only':
            only = set(args.pop(0).split(','))
        elif a == '--full':
            full = True
    surv = 0
    for m in MUTANTS + [SIM_MUTANT]:
        mid, fname, old, new, what, tests = m
        if only and mid not in only:
            continue
        if m is SIM_MUTANT:
            rc, out = run_sim(mid, fname, old, new, tests, full)
        else:
            rc, out = run_py(mid, fname, old, new, tests, build, full)
        fails = [ln for ln in out.splitlines() if ln.startswith(('FAIL', 'ERROR'))]
        verdict = 'KILLED' if rc != 0 and rc != 99 else ('BUILD-ERROR' if rc == 99 else 'SURVIVED')
        if verdict != 'KILLED':
            surv += 1
        print('%s %s (%s; %s): %s' % (verdict, mid, what, fname, '; '.join(f[:160] for f in fails[:3]) or out[-300:]))
        sys.stdout.flush()
    print('MUTANTS: %d run, %d not killed' % (len([m for m in MUTANTS + [SIM_MUTANT] if not only or m[0] in only]),
                                               surv))
    sys.exit(1 if surv else 0)


if __name__ == '__main__':
    main()

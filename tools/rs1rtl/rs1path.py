#!/usr/bin/env python3
"""The official path's consumer of an RS-1 RTL run (W7-A6c, role 乙, 2026-12-08; role 丁's W7-E3 F3, F4;
docs/plans/w7-a6/README.md §contract X.2, docs/plans/w7-a6c/README.md §F3F4).

  rs1path.py --kind official|rehearsal|development --out DIR --bench PATH --log FILE [--par N] [--hw-commit C]
             -- [rs1rtl.py ARGS]

Runs tools/rs1rtl/rs1rtl.py (the one beside this file) with --KIND (none for development), --out DIR, --bench PATH,
--par N and ARGS; its standard output goes to FILE, its standard error to FILE.err. Then, itself, runs
tools/rs1rtl/check_report.py DIR --KIND (no flag for development) and takes the verdict and the run label from the
report files, never from the runner's printed line. The run is accepted (consistent=yes) only if all of these hold:
  P1 the runner's exit status is 0 or 1
  P2 check_report.py exits 0 and its last line is "RS1RTL CHECK PASS ..."
  P3 report.json's run is KIND, and its official field is true iff KIND is official
  P4 report.txt's last line equals report.json's verdict_line, which reads "RS1RTL SUMMARY run=KIND ... check=PASS|FAIL
     verdict=PASS|FAIL" (check=FAIL only with verdict=FAIL)
  P5 the runner's standard output holds exactly one "RS1RTL SUMMARY" line, it is the last non-empty line, and it equals
     report.txt's last line
  P6 the exit status is 0 iff that verdict is PASS (1 iff FAIL)
  P7 (W7-A6d, role 丁's W7-E3 round 3 F5) no process started by the runner is left when the runner exits. The path
     makes itself a child subreaper (prctl PR_SET_CHILD_SUBREAPER) and runs the runner in a new session (its own
     process group); when the runner has exited, it kills that process group and every process still below itself
     (orphans of the runner, also those in another session, are reparented to the path), repeating until none is
     left, all before it runs the check or prints anything. So no process of the runner can write a line on the
     path's standard output or change the report after the path has printed its line. A process left behind is
     killed and reported (its command line), and fails P7; so does a path that cannot become a subreaper.
  P8 (W7-A6d, the forgotten pin of role 丁's W7-E3 round 3) the bench is the chip of the hw commit: the hw commit is
     --hw-commit C (as passed; job.sh run_path passes the stage's _hw_commit, which bmrun.sh writes from HW_COMMIT),
     else the first word of the file _hw_commit in the tree's root, else unknown; the bench design hash is the
     "sha256 <h> design" line of design.txt beside the bench (tools/rs1rtl/build.sh). P8 holds iff C has at least 8
     hex digits and is the start of exactly one commit of tools/rs1rtl/pins.tsv, the bench design hash equals that
     entry's, and report.json's bench_design is its first 12 digits. Checked for the kinds official and rehearsal and
     whenever --hw-commit is given; for a development run without --hw-commit (tests and planted RTL variants) a failed
     P8 is only a "RS1RTL PATH NOTE P8 ..." line. Either way the RESULT line names both.
Every failed condition prints "RS1RTL PATH WRONG <P> <detail>". The last line is
  RS1RTL RESULT run=<report.json run> verdict=PASS|FAIL consistent=yes|no hw=<commit as passed|unknown>
                bench_design=<the bench design sha256, 12 digits|none> report: <report.txt's last line>
verdict=PASS iff consistent=yes and the report's verdict is PASS. Exit 0 iff verdict=PASS, 1 otherwise, 2 on a usage
error. Only this line, from this path, is the result of an official run or a rehearsal (X.2). Standard library only.
"""
import argparse
import ctypes
import json
import os
import re
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, '..', '..'))


def last_nonempty(text):
    lines = [x for x in text.splitlines() if x.strip()]
    return lines[-1] if lines else ''


def subreaper():
    """Make this process a child subreaper (Linux prctl PR_SET_CHILD_SUBREAPER = 36); True if it worked."""
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        return libc.prctl(36, 1, 0, 0, 0) == 0
    except (OSError, AttributeError):
        return False


def below(root):
    """[(pid, state, cmdline)] of every process below root (by parent links in /proc)."""
    kids = {}
    for d in os.listdir('/proc'):
        if not d.isdigit():
            continue
        try:
            with open('/proc/%s/stat' % d) as f:
                rest = f.read().rsplit(')', 1)[1].split()
        except (OSError, IndexError):
            continue
        kids.setdefault(int(rest[1]), []).append((int(d), rest[0]))
    out, todo = [], [root]
    while todo:
        for pid, st in kids.get(todo.pop(), []):
            try:
                with open('/proc/%d/cmdline' % pid, 'rb') as f:
                    cl = f.read().replace(b'\0', b' ').decode('utf-8', 'replace').strip()
            except OSError:
                cl = '?'
            out.append((pid, st, cl))
            todo.append(pid)
    return out


def sweep(pgid):
    """Kill the runner's process group and every process below this one until none is left (P7). Returns (the
    processes found alive, as 'pid cmdline', True iff none was left at the end)."""
    found = {}
    for rnd in range(200):
        alive = [(p, cl) for p, st, cl in below(os.getpid()) if st != 'Z']
        for p, cl in alive:
            found.setdefault(p, cl)
        if rnd == 0:
            try:
                os.killpg(pgid, signal.SIGKILL)
            except OSError:
                pass
        for p, _ in alive:
            try:
                os.kill(p, signal.SIGKILL)
            except OSError:
                pass
        while True:
            try:
                pid, _ = os.waitpid(-1, os.WNOHANG)
            except ChildProcessError:
                break
            if pid == 0:
                break
        if not alive and not below(os.getpid()):
            return ['%d %s' % (p, cl[:160]) for p, cl in sorted(found.items())], True
        time.sleep(0.05)
    return ['%d %s' % (p, cl[:160]) for p, cl in sorted(found.items())], False


def pin_findings(hw, bench, rep):
    """P8: [(finding)] for the hw commit hw (str or None), the bench path and report.json (dict or None); and the bench
    design sha256 (or None)."""
    out = []
    dh = None
    dt = os.path.join(os.path.dirname(os.path.abspath(bench)), 'design.txt')
    try:
        for ln in open(dt):
            f = ln.split()
            if len(f) == 3 and f[0] == 'sha256' and f[2] == 'design':
                dh = f[1]
    except OSError as e:
        out.append('cannot read the bench design record %s: %s' % (dt, e))
    pins = []
    try:
        for ln in open(os.path.join(HERE, 'pins.tsv')):
            if ln.strip() and not ln.startswith('#'):
                f = ln.rstrip('\n').split('\t')
                pins.append((f[0].lower(), f[1].lower()))
    except (OSError, IndexError) as e:
        out.append('cannot read tools/rs1rtl/pins.tsv: %s' % e)
    if not hw:
        out.append('no hw commit (--hw-commit, or _hw_commit in the tree root)')
    elif not re.match(r'^[0-9a-fA-F]{8,40}$', hw):
        out.append('hw commit %r is not 8-40 hex digits' % hw[:60])
    else:
        hit = [p for p in pins if p[0].startswith(hw.lower())]
        if len(hit) != 1:
            out.append('hw commit %s: %d entries of tools/rs1rtl/pins.tsv, exactly one wanted (no known design hash '
                       'for its chip)' % (hw, len(hit)))
        elif dh is not None and dh.lower() != hit[0][1]:
            out.append('the bench design sha256 %s is not the chip of hw commit %s (pins.tsv: %s)'
                       % (dh[:12], hit[0][0][:12], hit[0][1][:12]))
    if dh is None:
        out.append('no "sha256 ... design" line in %s' % dt)
    elif rep is not None and rep.get('bench_design') != dh[:12]:
        out.append("report.json bench_design %r differs from the bench's design.txt %s" % (rep.get('bench_design'),
                                                                                            dh[:12]))
    return out, dh


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    rest = []
    if '--' in argv:
        i = argv.index('--')
        argv, rest = argv[:i], argv[i + 1:]
    ap = argparse.ArgumentParser()
    ap.add_argument('--kind', required=True, choices=('official', 'rehearsal', 'development'))
    ap.add_argument('--out', required=True)
    ap.add_argument('--bench', required=True)
    ap.add_argument('--log', required=True)
    ap.add_argument('--par', type=int, default=4)
    ap.add_argument('--hw-commit', default=None)
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        print('RS1RTL RESULT usage error verdict=FAIL consistent=no')
        return 2
    for x in ('--official', '--rehearsal', '--out', '--bench', '--par'):
        if x in rest:
            print('RS1RTL RESULT usage error: %s is set by the path, not in ARGS verdict=FAIL consistent=no' % x)
            return 2
    kflag = [] if a.kind == 'development' else ['--' + a.kind]
    cmd = [sys.executable, os.path.join(HERE, 'rs1rtl.py')] + kflag + ['--out', a.out, '--bench', a.bench,
                                                                         '--par', str(a.par)] + rest
    reaper = subreaper()
    with open(a.log, 'w') as fo, open(a.log + '.err', 'w') as fe:
        proc = subprocess.Popen(cmd, stdout=fo, stderr=fe, stdin=subprocess.DEVNULL, start_new_session=True)
        rc = proc.wait()
    left, ended = sweep(proc.pid)
    printed_text = open(a.log).read()
    wrong = []

    def bad(k, msg):
        wrong.append(k)
        print('RS1RTL PATH WRONG %s %s' % (k, msg))
    # P7: nothing of the runner is left (checked and killed before anything is printed)
    if not reaper:
        bad('P7', 'the path could not become a child subreaper (prctl PR_SET_CHILD_SUBREAPER)')
    if left:
        bad('P7', '%d processes of the runner were left after it exited and were killed: %s'
            % (len(left), ' | '.join(left[:5])))
    if not ended:
        bad('P7', 'processes of the runner were still alive after 200 rounds of killing')
    # P1
    if rc not in (0, 1):
        bad('P1', 'runner exit status %d' % rc)
    # P2: the report check, run here
    chk = subprocess.run([sys.executable, os.path.join(HERE, 'check_report.py'), a.out] + kflag,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                         universal_newlines=True)
    with open(a.log + '.check', 'w') as f:
        f.write(chk.stdout)
    cl = last_nonempty(chk.stdout)
    if chk.returncode != 0 or not cl.startswith('RS1RTL CHECK PASS'):
        bad('P2', 'check_report.py %s exit %d: %s' % (' '.join(kflag) or '(no flag)', chk.returncode, cl))
        for x in chk.stdout.splitlines():
            if x.startswith('RS1RTL CHECK WRONG'):
                print('RS1RTL PATH NOTE ' + x[:300])
    # P3, P4: the report files
    rep, rline, run, verdict = None, '', None, None
    try:
        rep = json.load(open(os.path.join(a.out, 'report.json')))
    except (OSError, ValueError) as e:
        bad('P3', 'cannot read report.json: %s' % e)
    try:
        rline = last_nonempty(open(os.path.join(a.out, 'report.txt')).read())
    except OSError as e:
        bad('P4', 'cannot read report.txt: %s' % e)
    if rep is not None:
        run = rep.get('run')
        if run != a.kind:
            bad('P3', 'report.json run=%r, path kind %s' % (run, a.kind))
        if rep.get('official') is not (a.kind == 'official'):
            bad('P3', 'report.json official=%r for kind %s' % (rep.get('official'), a.kind))
        if rline != rep.get('verdict_line'):
            bad('P4', "report.txt's last line differs from report.json's verdict_line")
    # P8: the hw commit and the bench design (W7-A6d)
    hw = a.hw_commit
    if hw is None:
        try:
            hw = (open(os.path.join(REPO, '_hw_commit')).read().split() or [None])[0]
        except OSError:
            hw = None
    pinf, dh = pin_findings(hw, a.bench, rep)
    for x in pinf:
        if a.kind in ('official', 'rehearsal') or a.hw_commit is not None:
            bad('P8', x)
        else:
            print('RS1RTL PATH NOTE P8 %s' % x)
    m = re.match(r'^RS1RTL SUMMARY run=(\S+) .* check=(PASS|FAIL) verdict=(PASS|FAIL)$', rline)
    if not m:
        bad('P4', "report.txt's last line is not a verdict line: %r" % rline[:200])
    else:
        verdict = m.group(3)
        if m.group(1) != a.kind:
            bad('P4', "report.txt's verdict line says run=%s, path kind %s" % (m.group(1), a.kind))
        if m.group(2) == 'FAIL' and verdict == 'PASS':
            bad('P4', "report.txt's verdict line says check=FAIL verdict=PASS")
    # P5: the printed line
    summ = [x for x in printed_text.splitlines() if x.startswith('RS1RTL SUMMARY')]
    plast = last_nonempty(printed_text)
    if len(summ) != 1:
        bad('P5', 'the runner printed %d RS1RTL SUMMARY lines' % len(summ))
    if plast != rline:
        bad('P5', "the runner's last printed line differs from report.txt's last line: printed %r" % plast[:300])
    # P6: the exit status
    if verdict is not None and rc != (0 if verdict == 'PASS' else 1):
        bad('P6', 'runner exit status %d with the report verdict %s' % (rc, verdict))
    ok = not wrong and verdict == 'PASS'
    print('RS1RTL RESULT run=%s verdict=%s consistent=%s hw=%s bench_design=%s report: %s' % (
        run, 'PASS' if ok else 'FAIL', 'no' if wrong else 'yes', re.sub(r'\s', '_', hw) if hw else 'unknown',
        dh[:12] if dh else 'none', rline or '(none)'))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
"""RS-1 on the RTL (W7-A6, role 乙, 2026-12-06): the campaign of docs/plans/2026-11-14-rs1-counts.md with the product
boundary (Verilator, tools/rs1rtl/rs1bench) as the device under test. Contract: docs/plans/w7-a6/README.md §design.

  rs1rtl.py --seed-hex HEX | --seed-text TEXT --out DIR --bench PATH [--build DIR] [--par 4]
            [--settings G00,...] [--programs 50] [--min-events 600] [--n-out 300] [--n-in 300] [--od 20]
            [--table TSV] [--official | --rehearsal]

--official: an RS-1 run (needs --seed-hex, no planted runner; the report check adds K0/K1's official checks).
--rehearsal: the official path with a development seed (needs --seed-text, no planted runner, every setting; the
report check runs the official checks that do not depend on the counts). The verdict line names the kind of run:
run=official | run=rehearsal | run=development; only run=official is RS-1 (README D.6).

Stream use as tools/rs1/rs1run.py (rs1-counts §4): phase 1 generates the programs of every setting in order (32 bytes
per program), phase 2 draws the sites template by template (4 bytes per draw). Phase 1: the generator
(rs1lib.gen_program), items 1-2, the item-3 truncation on the reference model (rs1run.drive with tools/rs1/rs1sim,
isa 8.16.2 item 3) - it only fixes the programs and their lengths; then per kept program the RTL DRIVE run and the
RTL self-fed SHADOW run. Phase 2: per setting and template the sites of the RTL DRIVE traces, the draws, one
perturbed RTL SHADOW run each (V domain), pass 2 where reports fall in more than one cycle (README D.4), the judge of
README D.5. Open-drain cases: rs1od.run_instance on the RTL executor.

Outputs in DIR: report.json, report.txt, programs.tsv, perturb.tsv, od.tsv, findings/; the last line printed is the
verdict line of README D.6. Exit 0 PASS, 1 FAIL, 2 usage or setup error.
Planted runners (tests of the contract, README §tests): environment RS1RTL_BAD = label-official (the run called
official right after the arguments are read), label-official-late (the report called official after the run),
no-pinsplit (pass 3 of README D.4 skipped), drop-variant (the first template of
each setting is not run), pads (the perturbation is put on the pad levels of cycles a..b), lockstep-judge (the
verdict of an instance is "the RTL's report kinds equal the reference model's on the same perturbation").
"""
import argparse
import concurrent.futures
import hashlib
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, 'tools', 'rs1'))
import rs1lib as L  # noqa: E402
import rs1od  # noqa: E402
import rs1run  # noqa: E402
import rtlexec  # noqa: E402

BAD = os.environ.get('RS1RTL_BAD', '')
OUT_SIDE = 'out-of-window'
SIDES = ('out-of-window', 'admissible-in-window', 'admissible-unchecked')
CLEAR = (2, 0x301, 0)


def write(path, text):
    with open(path, 'w') as f:
        f.write(text)


def chk_events(evs, check):
    return sorted([e for e in evs if (check >> e.v) & 1], key=lambda e: (e.t, e.v))


# ------------------------------------------------------------------------------------------------ observation

def total_reports(r):
    return sum(255 if x == 'sat' else x for x in r.counts.values())


def observe(rctx, jobs):
    """jobs: [(id, script, vperturb or None, pperturb or None)] -> {id: (pass-1 result, reports, hidden, p2 note)}
    reports: [(cycle, count, kind, vpin, code)] per report cycle (README D.4)."""
    j1 = [rctx.job(jid, sp, vpad=(vp or pp or (None,))[0], vperturb=vp, pperturb=pp) for jid, sp, vp, pp in jobs]
    r1 = rctx.run_meta(j1)
    need = []
    for jid, sp, vp, pp in jobs:
        r = r1[jid]
        if r.error is None and (len(r.counts) > 1 or 'sat' in r.counts.values()):
            need.append(rctx.job(jid, sp, vpad=(vp or pp or (None,))[0], vperturb=vp, pperturb=pp, autoclear=True))
    r2 = rctx.run_meta(need) if need else {}
    out = {}
    for jid, sp, vp, pp in jobs:
        r = r1[jid]
        if r.error is not None:
            out[jid] = (r, [], 0, '')
            continue
        src, note = r, ''
        if jid in r2:
            q = r2[jid]
            # pass 1 is complete up to its saturation cycle (README D.4); pass 2 must agree there
            sat = min([c for c, n in r.counts.items() if n == 'sat'], default=None)
            p1 = {c: n for c, n in r.counts.items() if sat is None or c < sat}
            p2 = {c: n for c, n in q.counts.items() if sat is None or c < sat}
            if q.error is not None:
                note = 'pass 2 error: %s' % q.error
            elif p1 != p2:
                dif = sorted(set(p1.items()) ^ set(p2.items()))[:6]
                note = 'pass 2 counts differ from pass 1 (before cycle %s): first differing %s' % (sat, dif)
            elif 'sat' in q.counts.values():
                note = 'pass 2 counter saturated'
            else:
                src = q
        lw = {x[0]: x for x in src.lw}
        reps = []
        hidden = 0
        for c in sorted(src.counts):
            n = src.counts[c]
            w = lw.get(c)
            kind, vpin, code = (w[1], w[2], w[6]) if w else (0, 0, 0)
            reps.append((c, n, kind, vpin, code))
            hidden += (255 if n == 'sat' else n) - 1
        if not note and src is r and (len(r.counts) > 1 or 'sat' in r.counts.values()):
            note = 'pass 2 missing'
        out[jid] = (r, reps, hidden, note)
    return pin_split(rctx, jobs, out)


def script_check(sp):
    """core0's CHECK (SHADOW_A [3:0]) as the script writes it before the start: (cycle, data) of that write."""
    sc = rtlexec.Script(sp)
    w = [(c, d) for c, (t, a, d) in sorted(sc.ops.items()) if t == 1 and a == 0x018]
    return w[-1] if w else (None, 0)


def pin_split(rctx, jobs, out):
    """Pass 3, the pin split (README D.4): an instance with hidden reports (a cycle with more than one event; the latch
    shows only the highest-priority one, isa 8.9.3: lower vpin first) is rerun once per CHECK pin w with CHECK = {w}
    (SHADOW_A written before the start, as the script does; item 2 allows it while core0 is HALTED) and autoclear.
    Each such run's reports are pin w's. The runner requires, cycle by cycle, the sum over w of the pin runs' counts to
    equal the instance's counts (else a 'pin split' note, a FAIL), and then reads the instance's reports per pin and
    cycle from the pin runs. Skipped when the instance has a non-pin report (kind 3) or a note already."""
    if BAD == 'no-pinsplit':
        return out
    need, plan = [], {}
    for jid, sp, vp, pp in jobs:
        r, reps, hidden, note = out[jid]
        if r.error is not None or note or hidden <= 0 or any(k == 3 for _, _, k, _, _ in reps):
            continue
        c18, d18 = script_check(sp)
        pins = [w for w in range(4) if (d18 >> w) & 1]
        if c18 is None or not pins:
            continue
        plan[jid] = pins
        for w in pins:
            need.append(rctx.job('%s_pin%d' % (jid, w), sp, vpad=(vp or pp or (None,))[0], vperturb=vp, pperturb=pp,
                                 autoclear=True, set_check=1 << w))
    if not need:
        return out
    rs = rctx.run_meta(need)
    for jid, pins in plan.items():
        r, reps, hidden, note = out[jid]
        full = {}
        for c, n, _, _, _ in reps:
            full[c] = full.get(c, 0) + (255 if n == 'sat' else n)
        split, preps, err = {}, [], None
        for w in pins:
            q = rs['%s_pin%d' % (jid, w)]
            if q.error is not None or 'sat' in q.counts.values():
                err = 'pin %d run: %s' % (w, q.error or 'counter saturated')
                break
            lw = {x[0]: x for x in q.lw}
            for c, n in q.counts.items():
                split[c] = split.get(c, 0) + n
                x = lw.get(c)
                kind, vpin, code = (x[1], x[2], x[6]) if x else (0, w, 0)
                if x and vpin != w:
                    err = 'pin %d run latched vpin %d in cycle %d' % (w, vpin, c)
                preps.append((c, n, kind, w, code))
        if err is None and split != full:
            dif = sorted(set(split.items()) ^ set(full.items()))[:6]
            err = 'per-cycle sums of the pin runs differ from the instance: first differing %s' % dif
        if err is not None:
            out[jid] = (r, reps, hidden, 'pin split: ' + err)
            continue
        preps.sort(key=lambda x: (x[0], x[3]))
        out[jid] = (r, preps, sum(n - 1 for _, n, _, _, _ in preps), note)
    return out


def kinds_of(reps):
    """(per-pin kind sets, FW 0x41 count, unlatched report cycles) of the visible highest-priority reports."""
    per = {}
    n41 = 0
    unl = 0
    for c, n, kind, vpin, code in reps:
        if kind in L.KINDS:
            per.setdefault(vpin, set()).add(L.KINDS[kind])
        elif kind == 3 and code == 0x41:
            n41 += 1
        elif kind == 0:
            unl += 1
    return per, n41, unl


def latch_ok(r, reps):
    """README D.4 latch consistency."""
    kind = int(r.export.get('LATCH.KIND', -1))
    cnt = int(r.export.get('DIVCNT', -1))
    tot = min(255, sum(255 if n == 'sat' else n for _, n, _, _, _ in reps))
    if cnt != tot:
        return False
    if not reps:
        return kind == 0
    c0, _, k0, v0, _ = reps[0]
    return (kind == k0 and int(r.export.get('LATCH.VPIN', -1)) == v0 and int(r.export.get('LATCH.CYCLE', -1)) == c0
            and kind != 0)


def judge_table(required, pin, reps, hidden):
    """README D.5: the table's required result against the RTL's reports."""
    per, n41, unl = kinds_of(reps)
    got = per.get(pin, set())
    other = {v: sorted(k) for v, k in per.items() if v != pin}
    detail = 'pin %s other %s fw41 %d hidden %d unlatched %d' % (sorted(got), other, n41, hidden, unl)
    anything = bool(reps)
    if required == 'no report':
        return ('pass' if not anything else 'false'), detail
    want = set(required.split('+'))
    if not anything:
        return 'miss', detail
    contra = bool(other) or n41 > 0 or not got <= want
    if hidden == 0 and unl == 0:
        return ('pass' if got == want and not contra else 'kinds'), detail
    if contra:
        return 'kinds', detail
    return ('pass-hidden' if got == want else 'kinds-hidden'), detail


# ------------------------------------------------------------------------------------------------ phase 1

class ProgData:
    pass


def eval_program(mctx, rctx, st, pidx, sub, rows):
    """Generate, check items 1-2, truncate on the model (item 3). Returns (record, ProgData or None); the RTL runs
    come later in batches (rtl_phase1)."""
    p = L.gen_program(sub, st)
    base, hexname, classes = rs1run.prepare(mctx, st, 'p%04d' % pidx, p.asm)
    nw = len(classes)
    rec = {'setting': st.sid, 'pidx': pidx, 'subseed': sub.hex(), 'words': nw, 'check': p.check, 'od': p.od,
           'status': 'kept', 'truncated': False, 'check_events': 0}
    viol = L.check_items_1_2(classes, p.host, [], p.ext)
    if viol or nw > L.MAX_WORDS:
        rec['status'] = 'rejected'
        rec['why'] = viol or ['%d words' % nw]
        return rec, None
    N = L.run_length(nw, len(p.host))
    rD, N, tv, evs = rs1run.drive(mctx, st, base, hexname, nw, p.host, p.ext, N, p.check)
    if rD.error or rD.cfgviol:
        rec['status'] = 'rejected'
        rec['why'] = [rD.error] if rD.error else ['dynamic %s' % (rD.cfgviol[:3],)]
        return rec, None
    if tv is not None:
        rec['truncated'] = True
        rec['trunc_cycle'] = tv
    chk = chk_events(evs, p.check)
    rec['check_events'] = len(chk)
    rec['run_cycles'] = N
    if not rD.runs or len(chk) < L.MIN_CHECK_EVENTS:
        rec['status'] = 'void'
        return rec, None
    pd = ProgData()
    pd.p, pd.base, pd.N, pd.hexname, pd.nw = p, base, N, hexname, nw
    pd.model_chk = [e.key() for e in chk]
    pd.model_pads = list(rD.pads)
    return rec, pd


def phase1_model(mctx, rctx, stream, st, rows, n_prog, min_events, log):
    recs, kept = [], []
    pidx = 0
    while len(kept) < n_prog or sum(len(pd.model_chk) for _, pd, _ in kept) < min_events:
        sub = stream.take(32)
        rec, pd = eval_program(mctx, rctx, st, pidx, sub, rows)
        recs.append(rec)
        if pd is not None:
            kept.append((pidx, pd, rec))
        log('%s p%d %s trunc=%s events=%d %s' % (st.sid, pidx, rec['status'], rec['truncated'], rec['check_events'],
                                                rec.get('why', '')))
        pidx += 1
        if pidx > 20 * n_prog + 200:
            raise RuntimeError('%s: too many voided programs' % st.sid)
    return recs, kept


# isa 8.16.2 item 2 (isa:8230-8231): no OP writes these while core0 runs. Write-config OP (isa A.8 type 1), address
# {unit, 00, a}: core0 (unit 0) VPIN_IN 0x11, VPIN_OD 0x12, SHADOW_A 0x18, SHADOW_EL 0x19 (isa 2.15.3); the chip (unit
# 3) crossbar OSEL_UO_A/B/C 0x00-0x02, OSEL_UIO_A/B 0x03-0x04 and LISTEN_CTL 0x05 (isa 2.15.4)
OP_ITEM2 = {0x011: 'VPIN_IN', 0x012: 'VPIN_OD', 0x018: 'SHADOW_A', 0x019: 'SHADOW_EL', 0x300: 'OSEL_UO_A',
            0x301: 'OSEL_UO_B', 0x302: 'OSEL_UO_C', 0x303: 'OSEL_UIO_A', 0x304: 'OSEL_UIO_B', 0x305: 'LISTEN_CTL'}


def op_violations(r, script):
    """W7-A6b (role 丁's F2): every host OP of the RTL DRIVE run, from the bench's hop records (the boundary's OP
    inputs as applied, README D.2). Every scripted OP must be recorded as applied in its cycle (else the OP records are
    blind: a finding); an OP that is not in the script is a finding; a write-config OP to an address of OP_ITEM2 in a
    cycle in which core0 runs or has run (item 2 keeps it running from its first run to the end) is a finding whatever
    the value written.
    W7-A6c (role 丁's W7-E3 F2): the same OP evidence also from the RTL side, not from the bench's print: the mop records
    of the OP monitor inside protoemu_boundary (tools/rs1rtl/opmon.v; what the RTL samples at each rising edge). The
    monitor records must be numbered 1, 2, ... in order with one OP per cycle, must hold every scripted OP in its cycle,
    and must equal the bench's hop records cycle by cycle; every OP either source shows is checked against the script
    and against item 2.
    W7-A6d (role 丁's W7-E3 round 3 F7): the monitor's closing record (mopend, printed by the simulation's final step)
    must be there exactly once, its OP count must equal the number of monitor records read and its cycle count the
    job's cycles, so a dropped monitor record is seen also when it is the last one.
    W7-A6d (role 丁's W7-E3 round 3 F6): the bench's hop records are one per cycle as the monitor's are; a cycle with
    two or more hop records is a finding (X.3 R10: the records equal cycle by cycle)."""
    bad = []
    run0 = r.runs[0][0] if r.runs else None
    want = {c: tuple(op) for c, op in script.ops.items() if c < script.cycles}
    hops, hdup = {}, []
    for c, t, a, d in getattr(r, 'hops', []):
        if c in hops:
            hdup.append(c)
        hops[c] = (t, a, d)
    if hdup:
        hd = sorted(set(hdup))
        bad.append('bench OP records (hop) are not one per cycle: %d cycles with more than one (first %d)'
                   % (len(hd), hd[0]))
    mops, mseq, mdup = {}, [], []
    for c, t, a, d, k in getattr(r, 'mops', []):
        if c in mops:
            mdup.append(c)
        mops[c] = (t, a, d)
        mseq.append(k)
    miss = sorted(c for c, op in want.items() if hops.get(c) != op)
    if miss:
        bad.append('OP records do not match the script: %d of %d scripted OPs not recorded as applied (first in cycle %d)'
                   % (len(miss), len(want), miss[0]))
    mmiss = sorted(c for c, op in want.items() if mops.get(c) != op)
    if mmiss:
        bad.append('OP monitor records do not match the script: %d of %d scripted OPs not seen by the RTL-side OP '
                   'monitor (first in cycle %d)' % (len(mmiss), len(want), mmiss[0]))
    if mseq != list(range(1, len(mseq) + 1)) or mdup:
        bad.append('OP monitor records are not numbered 1..%d in order with one OP per cycle (cycles with two: %s)'
                   % (len(mseq), mdup[:5]))
    ends, nread = getattr(r, 'mopend', []), len(getattr(r, 'mops', []))
    if len(ends) != 1:
        bad.append('OP monitor closing record: %d found, exactly one wanted (the number of OPs the monitor saw, printed '
                   'at the end of the simulation)' % len(ends))
    else:
        nend, cend = ends[0]
        if nend != nread:
            bad.append('OP monitor closing record counts %d OPs, %d monitor records were read' % (nend, nread))
        if cend != script.cycles:
            bad.append('OP monitor closing record counts %d cycles, the job has %d' % (cend, script.cycles))
    diff = sorted(c for c in set(hops) | set(mops) if hops.get(c) != mops.get(c))
    if diff:
        c = diff[0]
        bad.append('OP records of the bench and the RTL-side OP monitor differ in %d cycles (first %d: bench %s, monitor %s)'
                   % (len(diff), c, hops.get(c), mops.get(c)))
    for c in sorted(set(hops) | set(mops)):
        seen = {}
        for src, ops in (('bench', hops), ('monitor', mops)):
            if c in ops:
                seen.setdefault(ops[c], []).append(src)
        for (t, a, d), srcs in sorted(seen.items()):
            by = '+'.join(srcs)
            if want.get(c) != (t, a, d):
                bad.append('%d OP not in the script (type %d addr 0x%03x data 0x%04x) [%s]' % (c, t, a, d, by))
            if run0 is not None and c >= run0 and t == 1 and a in OP_ITEM2:
                bad.append('%d OP write of %s (addr 0x%03x data 0x%04x) while core0 runs [%s]' % (c, OP_ITEM2[a], a, d, by))
    return bad


def watch_violations(r, script=None):
    """isa 8.16.2 item 2 on the RTL DRIVE run's observation-path registers and host OPs (README D.2)."""
    bad = op_violations(r, script) if script is not None else []
    run0 = r.runs[0][0] if r.runs else None
    for c, name, val in r.watch:
        if name == 'core0_cfg_0x06' and (val >> 1) & 1:
            bad.append('%d FOLLOW_EN' % c)
        if name == 'core0_cfg_0x18' and (val >> 4) & 1:
            bad.append('%d LEARN' % c)
        # item 2 forbids writes while core0 runs to the crossbar, VPIN_IN (0x11), VPIN_OD (0x12), LISTEN_CTL,
        # SHADOW_A (0x18), SHADOW_EL (0x19) - rs1sim's r0_regs; 0x06 is read only for FOLLOW_EN (r2: the program
        # itself changes other 0x06 fields while it runs, which item 2 allows)
        if run0 is not None and c > run0 and name != 'core0_cfg_0x06':
            bad.append('%d %s written while core0 runs' % (c, name))
    od = None
    for c, _out, _oe, o in r.lat:
        if run0 is not None and c > run0 and od is not None and o != od:
            bad.append('%d core0_cfg_0x12 (VPIN_OD) written while core0 runs' % c)
        od = o
    return bad


def rtl_phase1(rctx, st, rows, kept, log):
    """RTL DRIVE and self-fed SHADOW of every kept program (README D.3 steps 2-3)."""
    jobs = [rctx.job('D%d' % pidx, pd.base + '_d.txt', pads=True, watch=True) for pidx, pd, _ in kept]
    rD = rctx.run_meta(jobs)
    sj = []
    for pidx, pd, rec in kept:
        r = rD['D%d' % pidx]
        pd.rtl_error = r.error
        if r.error:
            continue
        pd.dpads = r.pads
        pd.runs = r.runs
        evs = L.model_events(r.lat, r.runs)
        pd.chk = chk_events(evs, pd.p.check)
        rec['rtl_check_events'] = len(pd.chk)
        rec['drive_differs'] = ([e.key() for e in pd.chk] != pd.model_chk or r.pads != pd.model_pads
                                or L.first_violation(evs, pd.p.check, st.S) is not None or not r.runs)
        rec['rtl_cfgviol'] = watch_violations(r, rtlexec.Script(pd.base + '_d.txt'))
        stext, _ = L.script_text(pd.hexname, pd.nw, pd.p.host, 'shadow', st.period, pd.N, L.pad_events_from(r.pads))
        write(pd.base + '_s.txt', stext)
        sj.append((pidx, pd.base + '_s.txt'))
    obs = observe(rctx, [('S%d' % pidx, sp, None, None) for pidx, sp in sj])
    for pidx, pd, rec in kept:
        if pd.rtl_error:
            rec['selffed_ok'] = False
            rec['why'] = ['RTL DRIVE error: %s' % pd.rtl_error]
            rec['drive_differs'] = True
            continue
        rS, reps, hidden, note = obs['S%d' % pidx]
        if rS.error:
            rec['selffed_ok'] = False
            rec['why'] = ['RTL SHADOW error: %s' % rS.error]
            continue
        sev = chk_events(L.model_events(rS.lat, rS.runs), pd.p.check)
        rec['selffed_reports'] = sum(255 if n == 'sat' else n for _, n, _, _, _ in reps)
        rec['selffed_latch'] = rS.export.get('LATCH.KIND')
        rec['selffed_divcnt'] = rS.export.get('DIVCNT')
        rec['selffed_events_equal'] = [e.key() for e in sev] == [e.key() for e in pd.chk]
        rec['passive'] = len(rS.passive)
        rec['selffed_ok'] = (rec['selffed_reports'] == 0 and rec['selffed_latch'] == '0'
                             and rec['selffed_divcnt'] == '0' and rec['selffed_events_equal'] and not rS.passive)
        if not rec['selffed_ok'] or rec['drive_differs'] or rec['rtl_cfgviol']:
            fd = os.path.join(rctx.findings, '%s_p%04d_selffed' % (st.sid, pidx))
            os.makedirs(fd, exist_ok=True)
            for ext in ('.s', '.hex', '_d.txt', '_s.txt'):
                if os.path.exists(pd.base + ext):
                    shutil.copy(pd.base + ext, fd)
            write(os.path.join(fd, 'reports.txt'), '\n'.join(' '.join(map(str, x)) for x in reps) + '\n')
        if not pd.runs:
            rec["selffed_ok"] = False
            rec.setdefault("why", []).append("core0 never ran in the RTL DRIVE run")
            continue
        pd.u0, pd.u1 = pd.runs[0][0], pd.runs[-1][1]
        pd.padS = L.pad_levels(pd.dpads, pd.N)
        pd.cands = rs1run.candidates(st, pd, rows, pidx)
        pd.padS = None
        log('%s p%d rtl selffed_ok=%s drive_differs=%s events=%d' % (st.sid, pidx, rec['selffed_ok'],
                                                                     rec['drive_differs'], len(pd.chk)))


# ------------------------------------------------------------------------------------------------ phase 2

def plan_setting(stream, st, rows, kept, n_out, n_in):
    """The draws of rs1-counts §3 (as rs1run.phase2): quotas split equally in table order, without replacement."""
    out_t = [r for r in rows if r[1] == OUT_SIDE]
    in_t = [r for r in rows if r[1] != OUT_SIDE]
    allc = {tid: [] for tid, _, _, _ in rows}
    for pidx, pd, _ in kept:
        if getattr(pd, 'cands', None) is None:
            continue
        for tid in allc:
            allc[tid].extend(pd.cands[tid])
    qo = dict(zip([r[0] for r in out_t], L.quotas(n_out, len(out_t))))
    qi = dict(zip([r[0] for r in in_t], L.quotas(n_in, len(in_t))))
    plan, notes, quota = [], [], {}
    for tid, side, req, row in rows:
        q = qo[tid] if side == OUT_SIDE else qi[tid]
        quota[tid] = q
        cands = allc[tid]
        if len(cands) < q:
            notes.append('%s-%s: %d candidates, quota %d: all taken' % (st.sid, tid, len(cands), q))
        for c in L.draw(stream, cands, q):
            plan.append((tid, side, req, row.get('class', ''), c))
    return plan, notes, {tid: len(allc[tid]) for tid in allc}, quota


def run_plan(mctx, rctx, st, plan, kept, log):
    pds = {pidx: pd for pidx, pd, _ in kept}
    if BAD == 'drop-variant':
        first = plan[0][0] if plan else None
        plan = [x for x in plan if x[0] != first]
    jobs = []
    for i, (tid, side, req, cls, c) in enumerate(plan):
        pidx, evidx, v, k, t, (a, b, op) = c
        pd = pds[pidx]
        pad = pd.p.pad_of(v)
        if BAD == 'pads':
            jobs.append(('P%d' % i, pd.base + '_s.txt', None, (pad, a, b, op)))
        else:
            jobs.append(('P%d' % i, pd.base + '_s.txt', (pad, a, b, op), None))
    obs = observe(rctx, jobs)
    model = {}
    if BAD == 'lockstep-judge':
        lines = []
        for i, (tid, side, req, cls, c) in enumerate(plan):
            pidx, evidx, v, k, t, (a, b, op) = c
            pd = pds[pidx]
            lines.append('job %d %s perturb=%s' % (i, pd.base + '_s.txt', L.v_to_pad(pd.p.pad_of(v), a, b, op)))
        for j0 in range(0, len(lines), 50):
            model.update(mctx.run(lines[j0:j0 + 50], 'lj_%s_%d' % (st.sid, j0)))
    recs = []
    for i, (tid, side, req, cls, c) in enumerate(plan):
        pd = pds[c[0]]
        r, reps, hidden, note = obs['P%d' % i]
        if r.error:
            rec = {'verdict': 'error', 'detail': r.error}
        else:
            rec = judge_run(st, pd, c, side, req, r, reps, hidden, note)
            if BAD == 'lockstep-judge':
                m = model[str(i)]
                mper, m41 = L.report_kinds(m.divs)
                per, n41, _ = kinds_of(reps)
                rec['verdict'] = 'pass' if (per == mper and (n41 > 0) == (m41 > 0)) else 'kinds'
        rec.update({'setting': st.sid, 'template': tid, 'side': side, 'required': req, 'class': cls})
        recs.append(rec)
        bad = (rec['verdict'] not in ('pass', 'pass-hidden', 'unjudged') or not rec.get('vcheck', False)
               or not rec.get('latch_ok', False) or rec.get('pass2'))
        if bad:
            pidx, evidx, v, k, t, (a, b, op) = c
            fd = os.path.join(rctx.findings, '%s_%s_%03d' % (st.sid, tid, i))
            os.makedirs(fd, exist_ok=True)
            for ext in ('.s', '.hex', '_d.txt', '_s.txt'):
                if os.path.exists(pd.base + ext):
                    shutil.copy(pd.base + ext, fd)
            write(os.path.join(fd, 'site.json'), json.dumps(rec, indent=1, default=str) + '\n')
            write(os.path.join(fd, 'reports.txt'), '\n'.join(' '.join(map(str, x)) for x in reps) + '\n')
    log('%s phase 2: %d runs' % (st.sid, len(recs)))
    return recs


def judge_run(st, pd, cand, side, required, r, reps, hidden, note):
    """One perturbed instance (README D.4, D.5; the branched rule as rs1run.judge_run)."""
    pidx, evidx, v, k, t, (a, b, op) = cand
    if getattr(pd, 'padS', None) is None:
        pd.padS = L.pad_levels(pd.dpads, pd.N)
    Vs = {w: L.v_of_pad(pd.padS, pd.p.pad_of(w)) for w in range(4) if (pd.p.check >> w) & 1}
    # the self-fed V on the RTL is V(c) = padS(c-2), V(0) = V(1) = 0 (README D.1); rs1lib.v_of_pad gives padS(0)
    # there; only cycles >= 2 are compared and judged (every site lies >= u0 + 2, rs1lib.site_ok)
    Vp = L.apply_v(Vs[v], a, b, op)
    rec = {'pidx': pidx, 'evidx': evidx, 'vpin': v, 't': t, 'a': a, 'b': b, 'op': op, 'pass2': note,
           'hidden': hidden}
    seen = L.v_from_changes(r.v, pd.N)
    rec['vcheck'] = seen[2:] == Vp[2:]
    sev = chk_events(L.model_events(r.lat, r.runs), pd.p.check)
    branched = [e.key() for e in sev] != [e.key() for e in pd.chk]
    rec['branched'] = branched
    rec['latch_ok'] = latch_ok(r, reps)
    rec['reports'] = ';'.join('%d:%s:%d:vp%d:%d' % (c, n, kind, vp, code) for c, n, kind, vp, code in reps)
    rec['first_det'] = (reps[0][0] - t) if reps else ''
    evs_v = [e for e in pd.chk if e.v == v]
    adm, _ = L.oracle_pin(evs_v, Vp, pd.u0, pd.u1, st)
    rec['oracle'] = adm
    rec['oracle_agrees'] = (adm == (side != OUT_SIDE))
    if not branched:
        rec['verdict'], rec['detail'] = judge_table(required, v, reps, hidden)
    else:
        per, n41, unl = kinds_of(reps)
        verdicts = {}
        for w in Vs:
            Vw = Vp if w == v else Vs[w]
            ew = [e for e in sev if e.v == w]
            verdicts[w] = L.oracle_pin(ew, Vw, pd.u0, pd.u1, st)[0]
        if any(x is None for x in verdicts.values()):
            rec['verdict'] = 'unjudged'
        else:
            want_report = not all(verdicts.values())
            ok = n41 == 0 and all((w in per) == (not verdicts[w]) for w in verdicts) and unl == 0
            if ok:
                rec['verdict'] = 'pass-hidden' if hidden else 'pass'
            elif want_report and not reps:
                rec['verdict'] = 'miss'
            elif not want_report:
                rec['verdict'] = 'false'
            else:
                rec['verdict'] = 'kinds-hidden' if (hidden or unl) else 'kinds'
        rec['detail'] = 'oracle on S events %s' % verdicts
    return rec


# ------------------------------------------------------------------------------------------------ open-drain

def run_od(rctx, st, n, par, log):
    insts = rs1od.instances(st, n)

    def one(x):
        case, i, prm = x
        try:
            rec = rs1od.run_instance(rctx, st, case, i, prm)
        except RuntimeError as e:
            rec = {'case': case, 'inst': i, 'verdict': 'error', 'detail': str(e)}
        rec['setting'] = st.sid
        return rec
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, par)) as ex:
        recs = list(ex.map(one, insts))
    log('%s open-drain: %d instances' % (st.sid, len(recs)))
    return recs


# ------------------------------------------------------------------------------------------------ report

FAILS = ('miss', 'kinds', 'kinds-hidden', 'false', 'error')


def summarize(st, precs, pert, od, notes, ncand, quota, rows):
    kept = [r for r in precs if r['status'] == 'kept']
    s = {'setting': st.sid, 'row': st.row, 'E': st.E, 'L': st.L,
         'programs_generated': len(precs), 'programs': len(kept),
         'rejected': sum(r['status'] == 'rejected' for r in precs),
         'void': sum(r['status'] == 'void' for r in precs),
         'truncated_generated': sum(r['truncated'] for r in precs),
         'truncated_kept': sum(r['truncated'] for r in kept),
         'check_events': sum(r.get('rtl_check_events', 0) for r in kept),
         'selffed_reports': sum(r.get('selffed_reports') or 0 for r in kept),
         'selffed_not_ok': sum(not r.get('selffed_ok') for r in kept),
         'drive_differs': sum(bool(r.get('drive_differs')) for r in kept),
         'rtl_cfgviol': sum(bool(r.get('rtl_cfgviol')) for r in kept),
         'passive': sum(r.get('passive') or 0 for r in kept)}
    s['truncation_rate'] = '%d/%d' % (s['truncated_generated'], len(precs))
    by = {sd: [r for r in pert if r['side'] == sd] for sd in SIDES}
    out = by[OUT_SIDE]
    adm = by['admissible-in-window'] + by['admissible-unchecked']
    s['out_required'] = sum(r['verdict'] != 'unjudged' for r in out)
    s['out_detected'] = sum(r['verdict'] in ('pass', 'pass-hidden') for r in out)
    s['out_missed'] = sum(r['verdict'] == 'miss' for r in out)
    s['out_kinds'] = sum(r['verdict'] == 'kinds' for r in out)
    s['out_kinds_hidden'] = sum(r['verdict'] == 'kinds-hidden' for r in out)
    s['in_judged'] = sum(r['verdict'] != 'unjudged' for r in adm)
    s['in_false'] = sum(r['verdict'] in ('false', 'kinds', 'kinds-hidden') for r in adm)
    s['in_miss'] = sum(r['verdict'] == 'miss' for r in adm)
    s['unchecked_judged'] = sum(r['verdict'] != 'unjudged' for r in by['admissible-unchecked'])
    s['hidden_instances'] = sum(r['verdict'] == 'pass-hidden' for r in pert)
    s['hidden_reports'] = sum(r.get('hidden') or 0 for r in pert)
    s['branched'] = sum(bool(r.get('branched')) for r in pert)
    s['unjudged'] = sum(r['verdict'] == 'unjudged' for r in pert)
    s['errors'] = sum(r['verdict'] == 'error' for r in pert)
    s['vcheck_failed'] = sum(not r.get('vcheck', False) for r in pert if r['verdict'] != 'error')
    s['latch_inconsistent'] = sum(not r.get('latch_ok', False) for r in pert if r['verdict'] != 'error')
    s['pass2_differs'] = sum(bool(r.get('pass2')) for r in pert)
    s['oracle_disagrees'] = sum(not r.get('oracle_agrees', True) for r in pert if not r.get('branched'))
    cls = {}
    for r in pert:
        d = cls.setdefault(r['class'], {sd: {'n': 0, 'judged': 0, 'failed': 0} for sd in SIDES})[r['side']]
        d['n'] += 1
        d['judged'] += r['verdict'] != 'unjudged'
        d['failed'] += r['verdict'] in FAILS
    s['classes'] = cls
    per = {}
    for tid, side, req, row in rows:
        per[tid] = {'side': side, 'required': req, 'class': row.get('class', ''), 'candidates': ncand.get(tid, 0),
                    'quota': quota.get(tid, 0), 'n': 0}
    for r in pert:
        d = per.setdefault(r['template'], {'side': r['side'], 'required': r['required'], 'n': 0})
        d['n'] += 1
        d[r['verdict']] = d.get(r['verdict'], 0) + 1
    s['templates'] = per
    s['od_instances'] = len(od)
    s['od_false_reports'] = sum(r['verdict'] == 'false' for r in od)
    s['od_errors'] = sum(r['verdict'] not in ('pass', 'false') for r in od)
    s['od_by_case'] = {c: {'n': sum(r['case'] == c for r in od),
                           'false': sum(r['case'] == c and r['verdict'] == 'false' for r in od),
                           'errors': sum(r['case'] == c and r['verdict'] not in ('pass', 'false') for r in od)}
                       for c in ('case1', 'case2')}
    s['notes'] = notes
    return s


def verdict(rep):
    ss = rep['settings']
    t = lambda k: sum(s[k] for s in ss)  # noqa: E731
    od_ok = sum(1 for c in ('case1', 'case2')
                if all(s['od_by_case'][c]['n'] > 0 and s['od_by_case'][c]['false'] == 0 and s['od_by_case'][c]['errors'] == 0
                       for s in ss))
    fails = (t('out_missed') + t('out_kinds') + t('out_kinds_hidden') + t('in_false') + t('in_miss') + t('errors')
             + t('vcheck_failed')
             + t('latch_inconsistent') + t('drive_differs') + t('pass2_differs') + t('od_errors') + t('passive')
             + t('selffed_not_ok') + t('rtl_cfgviol'))
    ok = (fails == 0 and t('out_detected') == t('out_required') and t('out_required') > 0 and t('in_judged') > 0
          and od_ok == 2 and t('selffed_reports') == 0)
    line = ('RS1RTL SUMMARY run=%s programs=%d/%d settings=%d out_window=%d/%d in_window_false=%d/%d unjudged=%d hidden=%d '
            'selffed_div=%d opendrain_cases=%d/2 opendrain_false=%d/%d failures=%d verdict=%s' % (
                rep.get('run', 'development'), t('programs'), t('programs_generated'), len(ss), t('out_detected'), t('out_required'), t('in_false'),
                t('in_judged'), t('unjudged'), t('hidden_instances'), t('selffed_reports'), od_ok,
                t('od_false_reports'), t('od_instances'), fails, 'PASS' if ok else 'FAIL'))
    return ok, line


def tsv(cols, recs):
    lines = ['\t'.join(cols)]
    for r in recs:
        lines.append('\t'.join(str(r.get(c, '')) for c in cols))
    return '\n'.join(lines) + '\n'


def report_text(rep):
    o = ['RS-1 on the RTL: seed %s (%s run%s)' % (rep['seed'], rep.get('run', 'development'),
                                                  '' if rep.get('run') == 'official' else ', development seed, not RS-1'),
         'elapsed %s s, bench calls %s, stream bytes %s, bench %s' % (rep['elapsed_s'], rep['bench_calls'],
                                                                     rep['stream_bytes'], rep['bench_design']),
         'table %s (sha256 %s); settings run %s' % (rep['table'], rep['table_sha256'], ','.join(rep['settings_run'])),
         'counts: programs %(programs)s min_events %(min_events)s n_out %(n_out)s n_in %(n_in)s od %(od)s' % rep['counts'],
         '']
    keys = ('programs', 'programs_generated', 'truncation_rate', 'void', 'rejected', 'check_events', 'selffed_reports',
            'selffed_not_ok', 'drive_differs', 'rtl_cfgviol', 'passive', 'out_required', 'out_detected', 'out_missed',
            'out_kinds', 'out_kinds_hidden', 'in_judged', 'in_false', 'in_miss', 'unchecked_judged', 'hidden_instances',
            'hidden_reports', 'branched', 'unjudged', 'errors', 'vcheck_failed', 'latch_inconsistent', 'pass2_differs',
            'oracle_disagrees', 'od_instances', 'od_false_reports', 'od_errors')
    for s in rep['settings']:
        o.append('%s (%s, E=%d, L=%d)' % (s['setting'], s['row'], s['E'], s['L']))
        for k in keys:
            o.append('  %-22s %s' % (k, s[k]))
        o.append('  od_by_case             %s' % s['od_by_case'])
        o.append('  timing                 %s' % s.get('timing'))
        o.append('  class                               side                   n judged failed')
        for c, d in sorted(s['classes'].items()):
            for sd in SIDES:
                if d[sd]['n']:
                    o.append('  %-35s %-22s %3d %6d %6d' % (c, sd, d[sd]['n'], d[sd]['judged'], d[sd]['failed']))
        o.append('  template side                   required     cand quota   n pass p-hid miss false kinds k-hid unj')
        for tid, d in s['templates'].items():
            o.append('  %-8s %-22s %-11s %5s %5s %3s %4s %5s %4s %5s %5s %5s %3s' % (
                tid, d.get('side', ''), d.get('required', ''), d.get('candidates', ''), d.get('quota', ''),
                d.get('n', 0), d.get('pass', 0), d.get('pass-hidden', 0), d.get('miss', 0), d.get('false', 0),
                d.get('kinds', 0), d.get('kinds-hidden', 0), d.get('unjudged', 0)))
        for n in s['notes']:
            o.append('  note: ' + n)
        o.append('')
    o.append(rep['verdict_line'])
    return '\n'.join(o) + '\n'


def run_label(a):
    """The only run label the arguments allow (README D.6, W7-A6b F1): official only with --official --seed-hex and no
    planted runner, rehearsal only with --rehearsal --seed-text and no planted runner, development otherwise."""
    if a.official and a.seed_hex and not a.seed_text and not a.rehearsal and not BAD:
        return 'official'
    if a.rehearsal and a.seed_text and not a.seed_hex and not a.official and not BAD:
        return 'rehearsal'
    return 'development'


def label_refused(kind):
    print('RS1RTL SUMMARY run label %s refused: official only with --official --seed-hex, rehearsal only with '
          '--rehearsal --seed-text, neither with a planted runner verdict=FAIL' % kind)
    return 2


def main(argv=None):
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument('--seed-hex')
    g.add_argument('--seed-text')
    ap.add_argument('--out', required=True)
    ap.add_argument('--bench', required=True)
    ap.add_argument('--build', default=None)
    ap.add_argument('--par', type=int, default=4)
    ap.add_argument('--settings', default=','.join(s.sid for s in L.SETTINGS))
    ap.add_argument('--programs', type=int, default=50)
    ap.add_argument('--min-events', type=int, default=600)
    ap.add_argument('--n-out', type=int, default=300)
    ap.add_argument('--n-in', type=int, default=300)
    ap.add_argument('--od', type=int, default=20)
    ap.add_argument('--table', default=L.TABLE)
    ap.add_argument('--official', action='store_true')
    ap.add_argument('--rehearsal', action='store_true')
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        print('RS1RTL SUMMARY usage error verdict=FAIL')
        return 2
    if a.official and (a.seed_text or BAD or a.rehearsal):
        print('RS1RTL SUMMARY --official needs --seed-hex, no --rehearsal and no planted runner verdict=FAIL')
        return 2
    if a.rehearsal and (a.seed_hex or BAD):
        print('RS1RTL SUMMARY --rehearsal needs --seed-text and no planted runner verdict=FAIL')
        return 2
    run_kind = 'official' if a.official else 'rehearsal' if a.rehearsal else 'development'
    if BAD == 'label-official':
        # planted (tests only, W7-A6b; role 丁's plant R11a): the run is called official without --official
        run_kind = 'official'
    if run_kind != run_label(a):
        return label_refused(run_kind)
    seed = bytes.fromhex(a.seed_hex) if a.seed_hex else L.dev_seed(a.seed_text)
    os.makedirs(a.out, exist_ok=True)
    work = os.path.join(a.out, 'work')
    mtools = L.Tools(a.build, work)
    mctx = rs1run.Ctx(mtools, os.path.join(a.out, 'model'))
    bench = rtlexec.Bench(os.path.abspath(a.bench), os.path.join(a.out, 'bench'), par=a.par)
    rctx = rtlexec.RtlCtx(mtools, bench, a.out)
    rctx.work = mctx.work
    logf = open(os.path.join(a.out, 'log.txt'), 'w')

    def log(m):
        logf.write(m + '\n')
        logf.flush()
    t0 = time.time()
    stream = L.Stream(seed)
    table = L.load_table(a.table)
    sts = [L.SETTING[x] for x in a.settings.split(',')]
    table_sha = hashlib.sha256(open(a.table, 'rb').read()).hexdigest()
    design = ''
    dt = os.path.join(os.path.dirname(os.path.abspath(a.bench)), 'design.txt')
    if os.path.exists(dt):
        design = ' '.join(l.split()[1][:12] for l in open(dt) if l.startswith('sha256') and l.rstrip().endswith(' design'))
    log('seed %s settings %s table %s sha256 %s bad %r' % (seed.hex(), [s.sid for s in sts], a.table, table_sha, BAD))
    p1 = {}
    tim = {}
    for st in sts:
        rows = L.table_rows(st, table)
        t1 = time.time()
        recs, kept = phase1_model(mctx, rctx, stream, st, rows, a.programs, a.min_events, log)
        t2 = time.time()
        rtl_phase1(rctx, st, rows, kept, log)
        t3 = time.time()
        tim[st.sid] = {'p1_model_s': round(t2 - t1, 1), 'p1_rtl_s': round(t3 - t2, 1),
                       'p1_rtl_cycles': sum(pd.N for _, pd, _ in kept) * 2}
        p1[st.sid] = (rows, recs, kept)
    log('stream offset after phase 1: %d' % stream.pos)
    summ, allp, allpert, allod = [], [], [], []
    for st in sts:
        rows, recs, kept = p1[st.sid]
        kept_ok = [(pidx, pd, rec) for pidx, pd, rec in kept if not pd.rtl_error and getattr(pd, 'cands', None)]
        plan, notes, ncand, quota = plan_setting(stream, st, rows, kept_ok, a.n_out, a.n_in)
        t1 = time.time()
        pert = run_plan(mctx, rctx, st, plan, kept_ok, log)
        t2 = time.time()
        od = run_od(rctx, st, a.od, a.par, log)
        t3 = time.time()
        pds = {pidx: pd for pidx, pd, _ in kept_ok}
        tim[st.sid].update({'p2_s': round(t2 - t1, 1), 'p2_runs': len(pert),
                            'p2_cycles': sum(pds[c[0]].N for _, _, _, _, c in plan), 'od_s': round(t3 - t2, 1)})
        summ.append(summarize(st, recs, pert, od, notes, ncand, quota, rows))
        summ[-1]['timing'] = tim[st.sid]
        allp += recs
        allpert += pert
        allod += od
    log('stream offset after phase 2: %d' % stream.pos)
    rep = {'seed': seed.hex(), 'seed_source': 'hex' if a.seed_hex else 'text', 'seed_text': a.seed_text,
           'official': a.official, 'run': run_kind, 'bad': BAD, 'settings': summ,
           'elapsed_s': round(time.time() - t0, 1), 'bench_calls': bench.calls, 'stream_bytes': stream.pos,
           'table': os.path.relpath(os.path.abspath(a.table), L.REPO), 'table_sha256': table_sha,
           'settings_run': [s.sid for s in sts], 'bench_design': design, 'par': a.par,
           'counts': {'programs': a.programs, 'min_events': a.min_events, 'n_out': a.n_out, 'n_in': a.n_in,
                      'od': a.od}}
    if BAD == 'label-official-late':
        # planted (tests only, W7-A6b): the report and the verdict line are called official after the run
        rep['run'] = 'official'
    ok, line = verdict(rep)
    rep['verdict_line'] = line
    write(os.path.join(a.out, 'report.json'), json.dumps(rep, indent=1, default=str) + '\n')
    cols = ['setting', 'pidx', 'subseed', 'words', 'check', 'od', 'status', 'truncated', 'trunc_cycle', 'check_events',
            'rtl_check_events', 'run_cycles', 'drive_differs', 'rtl_cfgviol', 'selffed_reports', 'selffed_latch',
            'selffed_divcnt', 'selffed_events_equal', 'passive', 'selffed_ok', 'why']
    write(os.path.join(a.out, 'programs.tsv'), tsv(cols, allp))
    cols = ['setting', 'template', 'class', 'side', 'required', 'pidx', 'evidx', 'vpin', 't', 'a', 'b', 'op', 'verdict',
            'reports', 'hidden', 'first_det', 'branched', 'oracle', 'oracle_agrees', 'vcheck', 'latch_ok', 'pass2',
            'detail']
    write(os.path.join(a.out, 'perturb.tsv'), tsv(cols, allpert))
    cols = ['setting', 'case', 'inst', 'verdict', 'reports', 'r', 't', 'gap', 'detail']
    write(os.path.join(a.out, 'od.tsv'), tsv(cols, allod))
    # the report check (README D.6: part of the verdict), run on the files just written
    import contextlib
    import io
    import check_report
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        crc = check_report.main([a.out, '--table', os.path.abspath(a.table)] + (['--official'] if a.official else [])
                                + (['--rehearsal'] if a.rehearsal else []))
    write(os.path.join(a.out, 'check.txt'), buf.getvalue())
    cok = crc == 0
    ok = ok and cok
    line = line.rsplit(' verdict=', 1)[0] + ' check=%s verdict=%s' % ('PASS' if cok else 'FAIL', 'PASS' if ok else 'FAIL')
    rep['verdict_line'] = line
    write(os.path.join(a.out, 'report.json'), json.dumps(rep, indent=1, default=str) + '\n')
    write(os.path.join(a.out, 'report.txt'), report_text(rep))
    shutil.rmtree(work, ignore_errors=True)
    shutil.rmtree(os.path.join(a.out, 'model'), ignore_errors=True)
    shutil.rmtree(os.path.join(a.out, 'bench'), ignore_errors=True)
    logf.close()
    # the run label once more, on what is reported (W7-A6b F1: on any path of the runner)
    lab = run_label(a)
    if rep.get('run') != lab or not line.startswith('RS1RTL SUMMARY run=%s ' % lab):
        print(line)
        return label_refused(rep.get('run'))
    print(line)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())

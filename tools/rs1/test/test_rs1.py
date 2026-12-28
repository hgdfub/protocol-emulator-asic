#!/usr/bin/env python3
"""tools/rs1 tests (W3-R). One PASS/FAIL line per check, exit 1 on any failure. A check that raises is reported
as ERROR (and also fails the run). Needs pasm and rs1sim built: dune build tools/asm/pasm.exe tools/rs1/rs1sim.exe.

  python3 tools/rs1/test/test_rs1.py [--build DIR] [--only NAME,...]
"""
import os
import re
import shutil
import sys
import tempfile
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import rs1lib as L  # noqa: E402
import rs1run  # noqa: E402
import rs1od  # noqa: E402
import drand_seed  # noqa: E402

RESULTS = []
TESTS = []


def test(fn):
    TESTS.append(fn)
    return fn


class Fail(Exception):
    pass


def check(cond, msg):
    if not cond:
        raise Fail(msg)


def eq(got, want, msg):
    if got != want:
        raise Fail('%s: got %r, want %r' % (msg, got, want))


CTX = None


def ctx():
    global CTX
    if CTX is None:
        work = tempfile.mkdtemp(prefix='rs1test_')
        CTX = rs1run.Ctx(L.Tools(BUILD, os.path.join(work, 'work')), work)
    return CTX


G00, G14, G52, U3M50 = L.SETTING['G00'], L.SETTING['G14'], L.SETTING['G52'], L.SETTING['U3M50']
GOOD_HOST = [('wcfg', 3, 0x03, 0x0001), ('wcfg', 3, 0x04, 0), ('wcfg', 3, 0x05, 0), ('wcfg', 0, 0x11, 5),
             ('wcfg', 0, 0x12, 0), ('wcfg', 0, 0x15, 0), ('wcfg', 0, 0x18, 1), ('wcfg', 0, 0x19, 0)]


def host_for(st, check=1, od=0):
    h = [x for x in GOOD_HOST if x[2] not in (0x18, 0x19, 0x12)]
    return h + [('wcfg', 0, 0x12, od), ('wcfg', 0, 0x18, check), ('wcfg', 0, 0x19, st.E | (st.L << 8))]


def ext_const(levels):
    """Free inputs constant from time 0: {pad: level}, other pads 0."""
    return [(0, p, levels.get(p, 0)) for p in range(13)]


def build(st, name, asm):
    return rs1run.prepare(ctx(), st, name, asm)


# ------------------------------------------------------------------------------------------------ stream

@test
def stream_test_vector():
    """isa 8.16.2 item 6: commit 84b3b25a.., round 32591601 randomness edd639aa.. give S = 67349359.. and the stream
    starts 024beade01d7bf98; reading in pieces gives the same bytes as one read."""
    s = drand_seed.seed('84b3b25a83fdcb347aedbc059b0c59c1e1ff43eb',
                        'edd639aa2fe857674ccbd05a1e8f49e6ba2e69e143f53869ba8159e4ab97d1c5')
    eq(s.hex(), '6734935963eb111f83dda48fcda1e8b1808085e591b8cd7f50a9f9f7b55552dc', 'S')
    st = L.Stream(s)
    eq(st.take(8).hex(), '024beade01d7bf98', 'first 8 stream bytes')
    st2 = L.Stream(s)
    pieces = st2.take(3) + st2.take(70) + st2.take(2000) + st2.take(1)
    eq(pieces, drand_seed.stream(s, 2074), 'pieces = one read')


class FakeStream(L.Stream):
    def __init__(self, words):
        super().__init__(b'x')
        self.words = list(words)
        self.used = 0

    def u32(self):
        self.used += 1
        return self.words.pop(0)


@test
def below_rejects_the_tail():
    """rs1-counts 4: a 4-byte draw r >= the largest multiple of n below 2^32 is rejected (unbiased)."""
    f = FakeStream([0xFFFFFFFF, 7])
    eq(f.below(3), 1, 'below(3) after a rejected 0xFFFFFFFF')
    eq(f.used, 2, 'draws used')
    f = FakeStream([(1 << 32) - ((1 << 32) % 5), (1 << 32) - 1, 12])
    eq(f.below(5), 2, 'below(5): two rejections, then 12 mod 5')
    eq(f.used, 3, 'draws used')
    f = FakeStream([(1 << 32) - ((1 << 32) % 5) - 1])
    eq(f.below(5), ((1 << 32) - ((1 << 32) % 5) - 1) % 5, 'below(5): the last accepted value')


@test
def sampling_quota_and_determinism():
    q = L.quotas(300, 11)
    eq(sum(q), 300, 'quota total')
    check(all(x in (27, 28) for x in q), 'equal split %s' % q)
    cands = [(i, j) for i in range(7) for j in range(9)]
    a = L.draw(L.Stream(L.dev_seed('t')), cands, 20)
    b = L.draw(L.Stream(L.dev_seed('t')), cands, 20)
    eq(a, b, 'same seed, same sample')
    eq(len(set(a)), 20, 'without replacement')
    eq(L.draw(L.Stream(L.dev_seed('t')), cands[:5], 20), cands[:5], 'fewer candidates: all')
    c = L.draw(L.Stream(L.dev_seed('u')), cands, 20)
    check(c != a, 'another seed, another sample')


# ------------------------------------------------------------------------------------------------ generator

@test
def same_seed_same_program():
    for st in (G00, G52, L.SETTING['U115k50']):
        sub = L.dev_seed('prog ' + st.sid)
        p1, p2 = L.gen_program(sub, st), L.gen_program(sub, st)
        eq((p1.asm, p1.host, p1.ext), (p2.asm, p2.host, p2.ext), 'byte-identical program %s' % st.sid)
        p3 = L.gen_program(L.dev_seed('other ' + st.sid), st)
        check(p3.asm != p1.asm, 'another sub-seed gives another program')


@test
def generated_programs_meet_items_1_2():
    """Every generated program: <= 200 words, legal used words, no INIT, checker accepts; LEARN 0; R0 path."""
    n = 0
    for st in (G00, G14, G52, U3M50, L.SETTING['U1M50'], L.SETTING['U115k40']):
        for i in range(4):
            p = L.gen_program(L.dev_seed('items %s %d' % (st.sid, i)), st)
            base, hexname, classes = build(st, 'gen%d' % i, p.asm)
            check(len(classes) <= L.MAX_WORDS, '%d words' % len(classes))
            check(all(c[2] not in ('INIT', 'ILLEGAL') and c[3] == 'used' for c in classes), 'classes')
            eq(L.check_items_1_2(classes, p.host, [], p.ext), [], 'checker on %s #%d' % (st.sid, i))
            n += 1
    check(n == 24, 'programs checked')


# ------------------------------------------------------------------------------------------------ checker

def classes_of(st, name, asm):
    return build(st, name, asm)[2]


@test
def checker_rejects_item_1_2_violations():
    st = G00
    ok = classes_of(st, 'ok', 'start: SETX vp0=1\n NOP\n JMP start\n')
    eq(L.check_items_1_2(ok, GOOD_HOST, [], ext_const({})), [], 'good program accepted')
    bad = classes_of(st, 'init', 'start: INIT vp0, HIGH\n JMP start\n')
    check(any('INIT' in x for x in L.check_items_1_2(bad, GOOD_HOST, [], ext_const({}))), 'INIT rejected')
    d = os.path.join(ctx().work, st.sid)
    with open(os.path.join(d, 'rsv.hex'), 'w') as f:
        f.write('C105\n2500\n0000\n')          # DJNZ.Y (reserved row), NOP, 0x0000 (illegal)
    cl = ctx().tools.classify(os.path.join(d, 'rsv.hex'))
    v = L.check_items_1_2(cl, GOOD_HOST, [], ext_const({}))
    check(any('reserved' in x for x in v) and any('illegal' in x for x in v), 'reserved and illegal: %s' % v)
    learn = [x if x[2] != 0x18 else ('wcfg', 0, 0x18, 0x11) for x in GOOD_HOST]
    check(any('LEARN' in x for x in L.check_items_1_2(ok, learn, [], ext_const({}))), 'LEARN rejected')
    fol = GOOD_HOST + [('wcfg', 0, 0x06, 0x0002)]
    check(any('FOLLOW' in x for x in L.check_items_1_2(ok, fol, [], ext_const({}))), 'host FOLLOW_EN rejected')
    unguarded = classes_of(st, 'cfgw1', 'start: CFGW NCO_CTL, X\n JMP start\n')
    check(any('FOLLOW' in x for x in L.check_items_1_2(unguarded, GOOD_HOST, [], ext_const({}))), 'unguarded CFGW')
    bit1 = classes_of(st, 'cfgw2', 'start: LDI X, #2\n CFGW NCO_CTL, X\n JMP start\n')
    check(any('FOLLOW' in x for x in L.check_items_1_2(bit1, GOOD_HOST, [], ext_const({}))), 'CFGW with bit 1')
    wrongreg = classes_of(st, 'cfgw3', 'start: LDI Y, #0\n CFGW NCO_CTL, X\n JMP start\n')
    check(any('FOLLOW' in x for x in L.check_items_1_2(wrongreg, GOOD_HOST, [], ext_const({}))), 'CFGW other reg')
    target = classes_of(st, 'cfgw4', 'start: LDI X, #0\nc: CFGW NCO_CTL, X\n JMP c\n')
    check(any('FOLLOW' in x for x in L.check_items_1_2(target, GOOD_HOST, [], ext_const({}))), 'jump onto CFGW')
    slot = classes_of(st, 'cfgw5', 'start: WAIT P0, POLL\n LDI X, #0\n CFGW NCO_CTL, X\n JMP start\n')
    check(any('FOLLOW' in x for x in L.check_items_1_2(slot, GOOD_HOST, [], ext_const({}))), 'skippable LDI')
    guarded = classes_of(st, 'cfgw6', 'start: LDI X, #0xF1\n CFGW NCO_CTL, X\n JMP start\n')
    eq(L.check_items_1_2(guarded, GOOD_HOST, [], ext_const({})), [], 'guarded CFGW accepted')
    insel = [x if x[2] != 0x11 else ('wcfg', 0, 0x11, 5 + 3) for x in GOOD_HOST]
    check(any('INSEL' in x for x in L.check_items_1_2(ok, insel, [], ext_const({}))), 'INSEL mismatch rejected')
    nolisten = [x for x in GOOD_HOST if x[2] != 0x05 or x[1] != 3]
    check(any('LISTEN' in x for x in L.check_items_1_2(ok, nolisten, [], ext_const({4: 1}))), 'LISTEN active')
    eq(L.check_items_1_2(ok, nolisten, [], ext_const({4: 0})), [], 'LISTEN_EN 1 with ui_in[4] held low')
    for op in [('wcfg', 0, 0x19, 0x0101), ('wcfg', 3, 0x03, 0), ('wcfg', 0, 0x11, 5), ('wcfg', 0, 0x12, 1),
               ('wcfg', 0, 0x18, 0), ('wcfg', 3, 0x05, 1), ('mode', 0, 'shadow')]:
        check(L.check_items_1_2(ok, GOOD_HOST, [op], ext_const({})) != [], 'write after start rejected: %s' % (op,))


@test
def dynamic_check_reports_mid_run_writes():
    """rs1sim's cfgviol lines: a host write to SHADOW_EL while core0 runs."""
    st = G00
    base, hexname, cl = build(st, 'dyn', 'start: NOP\n JMP start\n')
    text, h = L.script_text(hexname, len(cl), GOOD_HOST, 'drive', 20, 0, [])
    N = h + 40
    text, h = L.script_text(hexname, len(cl), GOOD_HOST, 'drive', 20, N, ext_const({}))
    text += 'op %d wcfg 0 0x19 0x0101\n' % (h + 10)
    rs1run.write(base + '_dyn.txt', text)
    r = ctx().run(['job D %s' % (base + '_dyn.txt')], 'dyn')['D']
    check(any('SHADOW_EL' in w for _, w in r.cfgviol), 'cfgviol %s' % r.cfgviol)


# ------------------------------------------------------------------------------------------------ item 3

def straight(st, body, name):
    """Run a straight-line program at setting st in DRIVE (vp0 CHECK, push-pull, uio0) through drive()."""
    asm = 'start:\n' + body + '\n        PARK\n'
    base, hexname, cl = build(st, name, asm)
    host = host_for(st)
    N = L.run_length(len(cl), len(host))
    return rs1run.drive(ctx(), st, base, hexname, len(cl), host, ext_const({5: 1}), N, 1)


@test
def item3_truncates_at_first_violation():
    """G00 needs CHECK events >= 3 apart: events 2 apart truncate the run before the second event; 3 apart do not."""
    rD, N, tv, evs = straight(G00, ' SETX vp0=1\n NOP\n SETV vp0=0\n NOP\n NOP\n NOP\n SETV vp0=1', 'tr2')
    check(tv is not None, 'violation found')
    ts = [e.t for e in evs if e.v == 0]
    eq(len(ts), 1, 'events left after truncation %s' % ts)
    eq(N, tv, 'run ends before the violating event')
    eq(tv - ts[0], 2, 'violating spacing')
    check(rD.runs and rD.runs[-1][1] == tv - 1, 'last processed cycle t_v - 1: %s' % rD.runs)
    rD, N, tv, evs = straight(G00, ' SETX vp0=1\n NOP\n NOP\n SETV vp0=0\n NOP\n NOP\n SETV vp0=1', 'tr3')
    check(tv is None, 'spacing 3 = E+L+3 is allowed (tv %s)' % tv)
    eq(len([e for e in evs if e.v == 0]), 3, 'all events kept')
    rD, N, tv, evs = straight(G14, ' SETX vp0=1\n LDI X, #6\nw: DJNZ X, w\n SETV vp0=0\n LDI X, #5\nv: DJNZ X, v\n'
                                    ' SETV vp0=1', 'tr8')
    ts = [e.t for e in evs if e.v == 0]
    check(tv is not None and len(ts) == 2 and ts[1] - ts[0] == 8 and tv - ts[1] == 7, 'G14: 8 ok, 7 truncated %s %s'
          % (ts, tv))


@test
def model_events_kinds():
    """isa 8.4.1-8.4.2 on latch changes: push-pull LEVEL/EDGE/REL and open-drain LEVEL(0)/REL(0)."""
    lat = [(0, 0, 0, 0b10), (11, 1, 1, 0b10), (21, 0, 1, 0b10), (31, 0, 0, 0b10), (41, 0, 2, 0b10),
           (51, 2, 2, 0b10)]
    evs = L.model_events(lat, [(5, 60)], vpins=range(2))
    eq([(e.t, e.v, e.kind, e.y) for e in evs],
       [(10, 0, 'LEVEL', 1), (20, 0, 'EDGE', 0), (30, 0, 'REL', 0), (40, 1, 'LEVEL', 0), (50, 1, 'REL', 0)],
       'events')


# ------------------------------------------------------------------------------------------------ the loop and V

@test
def v_domain_change_through_pad_stimulus():
    """A V-domain change on cycles a..b becomes the pad change on a-2..b-2 (V is the pad 2 cycles later): the V the
    model saw equals the intended V on every cycle."""
    st = G14
    base, hexname, cl = build(st, 'vdom', 'start: NOP\n JMP start\n')
    host = host_for(st)
    N = L.run_length(len(cl), len(host)) - L.RUN_CYCLES + 200
    ext = ext_const({7: 1}) + [(N - 100, 7, 0)]
    rD, N, tv, evs = rs1run.drive(ctx(), st, base, hexname, len(cl), host, ext, N, 1)
    rs1run.selffed(ctx(), st, base, hexname, len(cl), host, N, rD)
    V = L.v_of_pad(L.pad_levels(rD.pads, N), 7)
    for (a, b, op) in [(N - 150, N - 140, 'set0'), (N - 103, N - 97, 'inv'), (N - 120, N - 120, 'set0')]:
        r = ctx().run(['job P %s perturb=%s vpad=7' % (base + '_s.txt', L.v_to_pad(7, a, b, op))], 'vd')['P']
        seen = L.v_from_changes(r.v, N)
        want = L.apply_v(V, a, b, op)
        eq(list(seen[2:]), list(want[2:]), 'V seen for %s' % ((a, b, op),))
        check(want != V, 'the change is not the identity')


@test
def closed_loop_open_drain_and_xcheck():
    """DRIVE runs close the loop: an open-drain pull-low is on the pad and in V; INB reads it. For push-pull pins
    the closed loop gives what tools/modelrun gives (xcheck ok); for the open-drain read it does not."""
    st = G00
    asm = 'start: SETX vp0=0\n LDI X, #10\nw: DJNZ X, w\n INB vp0\n INB vp0\n PARK\n'
    base, hexname, cl = build(st, 'odl', asm)
    host = host_for(st, check=1, od=1) + [('wcfg', 0, 0x00, 0x0002)]    # ISR_THR 0 (16), OSR_THR 2
    N = L.run_length(len(cl), len(host)) - L.RUN_CYCLES + 60
    text, h = L.script_text(hexname, len(cl), host, 'drive', 20, N, ext_const({5: 1}))
    rs1run.write(base + '_d.txt', text)
    r = ctx().run(['job D %s pads fullexport xcheck' % (base + '_d.txt')], 'odl')['D']
    eq(r.export.get('core0.ISR'), '0', 'INB read the own pull-down (closed loop)')
    check(r.xcheck.startswith('xcheck mismatch'), 'open loop differs: %s' % r.xcheck)
    V = L.v_of_pad(L.pad_levels(r.pads, N), 5)
    check(V[h + 5] == 0 and V[1] == 1, 'V low after the pull-down')
    asm = 'start: SETX vp0=1\n LDI X, #10\nw: DJNZ X, w\n INB vp0\n SETV vp0=0\n PARK\n'
    base, hexname, cl = build(st, 'ppl', asm)
    host = host_for(st, check=1, od=0)
    text, h = L.script_text(hexname, len(cl), host, 'drive', 20, N, ext_const({5: 0}))
    rs1run.write(base + '_d.txt', text)
    r = ctx().run(['job D %s fullexport xcheck' % (base + '_d.txt')], 'ppl')['D']
    eq(r.xcheck, 'xcheck ok', 'push-pull: closed loop = tools/modelrun')
    eq(r.export.get('core0.ISR'), '1', 'INB read the own push-pull high through the readback')


# ------------------------------------------------------------------------------------------------ self-fed

@test
def selffed_random_programs_no_divergence():
    for st in (G00, G52):
        rows = L.table_rows(st)
        rec, pd = rs1run.eval_program(ctx(), st, 0, L.dev_seed('selffed %s' % st.sid), rows)
        if rec['status'] != 'kept':
            rec, pd = rs1run.eval_program(ctx(), st, 1, L.dev_seed('selffed2 %s' % st.sid), rows)
        eq(rec['status'], 'kept', 'program kept %s' % rec)
        eq(rec['selffed_divs'], 0, 'self-fed divergences %s' % st.sid)
        check(rec['selffed_ok'], 'self-fed checks %s' % rec)


# ------------------------------------------------------------------------------------------------ templates

HAND = '''start:
        SETX vp0=0          ; LEVEL(0), visible (free input 1)
        @
        SETV vp0=1          ; EDGE(1)
        @
        SETV vp0=0          ; EDGE(0)
        @
        SETV vp0=1          ; EDGE(1)
        @
        SETD vp0=0          ; REL(1), not visible
        @
        SETX vp0=0          ; LEVEL(0), visible
        @
        SETD vp0=0          ; REL(0), visible
        @
        SETX vp0=1          ; LEVEL(1), not visible
        @
        SETV vp0=0          ; EDGE(0)
        @
        SETD vp0=0          ; REL(0), visible
        @
        JMP start
'''


def hand_program(st, gap):
    asm = HAND.replace('@', 'LDI X, #%d\n%%s: DJNZ X, %%s' % (gap - 2))
    k = [0]

    def lab(m):
        k[0] += 1
        return 'LDI X, #%d\nd%d: DJNZ X, d%d' % (gap - 2, k[0], k[0])
    return re.sub(r'LDI X, #\d+\n%s: DJNZ X, %s', lab, asm)


def hand_runs(st, tids, gap=60):
    """The hand program at setting st; one perturbation per template in tids at its first candidate; returns
    {tid: (verdict, detail, record)}."""
    asm = hand_program(st, gap)
    base, hexname, cl = build(st, 'hand', asm)
    host = host_for(st)
    N = L.run_length(len(cl), len(host)) - L.RUN_CYCLES + 40 * gap
    ext = ext_const({5: 1})
    rD, N, tv, evs = rs1run.drive(ctx(), st, base, hexname, len(cl), host, ext, N, 1)
    check(tv is None, 'hand program keeps item 3')
    rs1run.selffed(ctx(), st, base, hexname, len(cl), host, N, rD)
    pd = rs1run.ProgData()
    p = L.Program()
    p.check, p.uio = 1, [0, 1, 2, 3]
    pd.p, pd.base, pd.N = p, base, N
    pd.u0, pd.u1 = rD.runs[0][0], rD.runs[-1][1]
    pd.chk = [e for e in evs if e.v == 0]
    pd.dpads = rD.pads
    pd.padS = L.pad_levels(rD.pads, N)
    rows = {r[0]: r for r in L.table_rows(st)}
    cands = rs1run.candidates(st, pd, [rows[t] for t in tids if t in rows], 0)
    out = {}
    for tid in tids:
        if tid not in rows:
            continue
        cs = cands.get(tid, [])
        if not cs:
            out[tid] = ('nosite', '', None)
            continue
        c = cs[0]
        pidx, evidx, v, k, t, (a, b, op) = c
        r = ctx().run(['job P %s perturb=%s vpad=5' % (base + '_s.txt', L.v_to_pad(5, a, b, op))], 'hand')['P']
        rec = rs1run.judge_run(st, pd, c, rows[tid][1], rows[tid][2], r)
        out[tid] = (rec['verdict'], rec['detail'], rec)
    return out


ALL_T = ['SH1', 'SH2', 'SH3', 'SH4', 'SH5', 'SH6', 'MV1', 'MV2', 'MV3', 'MV4', 'FL1', 'FL2', 'FL3', 'GL1', 'GL2',
         'GL3', 'GL4', 'GL5', 'DL1', 'DL2', 'DL3']


def known_sites(st, gap=60):
    out = hand_runs(st, ALL_T, gap)
    rows = {r[0]: r for r in L.table_rows(st)}
    eq(sorted(out), sorted(rows), 'every template of the table at %s ran' % st.sid)
    for tid, (verdict, detail, rec) in out.items():
        eq(verdict, 'pass', '%s-%s (%s) %s' % (st.sid, tid, rows[tid][2], detail))
        check(rec['vcheck'] and rec['latch_ok'] and not rec['branched'], '%s-%s checks %s' % (st.sid, tid, rec))
        check(rec['oracle_agrees'], '%s-%s oracle %s' % (st.sid, tid, rec['oracle']))
    return out


@test
def known_perturbations_G00():
    out = known_sites(G00)
    eq(out['SH1'][2]['reports'], 'vp0:EXTRA', 'SH1@(0,0) EXTRA only')
    eq(out['SH2'][2]['reports'], 'vp0:EXTRA+LATE', 'SH2@(0,0) EXTRA and LATE')
    eq(out['DL1'][2]['reports'], 'vp0:LATE', 'DL1@(0,0) LATE')
    eq(out['SH6'][2]['reports'], '', 'SH6@(0,0) no report')


@test
def known_perturbations_G14():
    out = known_sites(G14)
    eq(out['MV2'][2]['reports'], '', 'MV2@(1,4) no report')
    eq(out['FL2'][2]['reports'], 'vp0:LATE', 'FL2@(1,4) LATE')


@test
def known_perturbations_G52():
    out = known_sites(G52)
    eq(out['GL5'][2]['reports'], 'vp0:EXTRA', 'GL5@(5,2) EXTRA')
    eq(out['SH1'][2]['reports'], 'vp0:EXTRA+LATE', 'SH1@(5,2) EXTRA and LATE')
    eq(out['MV1'][2]['reports'], '', 'MV1@(5,2) no report')


@test
def known_perturbations_U3M50():
    known_sites(U3M50)


def new_setting(sid):
    st = L.SETTING.get(sid)
    check(st is not None, 'setting %s defined' % sid)
    return st


@test
def known_perturbations_SPIs50():
    """E = λ-1 (2, 2): SH1 and SH5 are EXTRA in cycle t (claim of age 0, step 3 not ok), no LATE; MV1, MV4 none."""
    out = known_sites(new_setting('SPIs50'))
    eq(out['SH1'][2]['reports'], 'vp0:EXTRA', 'SH1@(2,2) EXTRA only')
    eq(out['SH1'][2]['first_det'], 0, 'SH1@(2,2) detected in cycle t')
    eq(out['SH5'][2]['reports'], 'vp0:EXTRA', 'SH5@(2,2) EXTRA')
    eq(out['MV4'][2]['reports'], '', 'MV4@(2,2) no report')
    check('GL1' not in out and 'GL5' not in out, 'no GL1, GL5 at (2, 2)')


@test
def known_perturbations_I2CmF50():
    """A2 (2026-11-15): I2CmF at 50 MHz is (26, 1); draft3 keeps GL5 EXTRA and GL4 in the window, and GL1 is placed
    before the change (L ≤ 2, table questions Q9)."""
    st = new_setting('I2CmF50')
    eq((st.E, st.L), (26, 1), 'I2CmF50 window (A2)')
    out = known_sites(st)
    eq(out['GL5'][2]['reports'], 'vp0:EXTRA', 'GL5@(26,1) EXTRA')
    eq(out['GL4'][2]['side'], 'admissible-in-window', 'GL4@(26,1) in the window (draft3)')
    check('GL1' in out, 'GL1@(26,1) ran (pulse before the change)')


@test
def known_perturbations_I2CmS40():
    known_sites(new_setting('I2CmS40'), gap=200)


@test
def judge_required_results():
    D = lambda c, k, v, code=0: (c, k, v, 0, code, 0, 0)  # noqa: E731
    eq(L.judge_required('EXTRA+LATE', 0, [D(1, 2, 0), D(5, 1, 0)])[0], 'pass', 'both kinds')
    eq(L.judge_required('EXTRA+LATE', 0, [D(1, 2, 0)])[0], 'kinds', 'EXTRA only for EXTRA+LATE')
    eq(L.judge_required('EXTRA', 0, [])[0], 'miss', 'nothing reported')
    eq(L.judge_required('EXTRA', 0, [D(1, 2, 0), D(3, 1, 0)])[0], 'kinds', 'EXTRA required, LATE extra')
    eq(L.judge_required('LATE', 0, [D(1, 1, 0), D(2, 3, 0, 0x41)])[0], 'kinds', 'FW 0x41 never required')
    eq(L.judge_required('EXTRA', 0, [D(1, 2, 0), D(1, 2, 1)])[0], 'kinds', 'report on another pin')
    eq(L.judge_required('no report', 2, [D(9, 1, 2)])[0], 'false', 'false report')
    eq(L.judge_required('no report', 2, [])[0], 'pass', 'no report')


@test
def oracle_admissible_set():
    st = G14   # W0 = 2, W1 = 7: window [t+2, t+7]
    e1 = L.Ev(100, 0, 'EDGE', 1, 0, 1)
    e2 = L.Ev(140, 0, 'EDGE', 0, 1, 0)

    def V(changes, n=200, init=0):
        return L.v_from_changes([(0, init)] + changes, n)
    ok = lambda vv, evs=(e1, e2): L.oracle_pin(list(evs), vv, 50, 190, st)[0]  # noqa: E731
    check(ok(V([(103, 1), (143, 0)])), 'on time')
    check(ok(V([(102, 1), (147, 0)])), 'window ends')
    check(not ok(V([(101, 1), (143, 0)])), 'one before the window')
    check(not ok(V([(108, 1), (143, 0)])), 'one after the window')
    check(not ok(V([(103, 1), (105, 0), (106, 1), (143, 0)])), 'extra changes')
    check(not ok(V([(103, 1), (120, 0), (122, 1), (143, 0)])), 'glitch on a steady pin')
    lv = L.Ev(100, 0, 'LEVEL', 0, None, 0)
    rl = L.Ev(140, 0, 'REL', 0, 0, None)
    check(ok(V([(101, 0), (104, 1), (106, 0), (150, 1), (160, 0)], init=1), (lv, rl)), 'LEVEL gap, released changes')
    check(not ok(V([(101, 0), (104, 1)], init=1), (lv, rl)), 'LEVEL wrong at the last cycle')
    check(not ok(V([(103, 0), (141, 1)], init=1), (lv, rl)), 'REL change inside the pending REL (E=1)')
    st5 = G52
    rl = L.Ev(140, 0, 'REL', 1, 1, None)
    lv = L.Ev(100, 0, 'LEVEL', 1, None, 1)
    ok5 = lambda vv: L.oracle_pin([lv, rl], vv, 50, 190, st5)[0]  # noqa: E731
    check(ok5(V([(103, 1), (139, 0), (141, 1)])), 'one claim in [t+λ-E, t], then released')
    check(not ok5(V([(103, 1), (138, 0), (140, 1)])), 'two changes in [t+λ-E, t] (GL5)')
    eq(L.oracle_pin([e1, L.Ev(105, 0, 'EDGE', 0, 1, 0)], V([]), 50, 190, st)[0], None, 'R1 broken')
    # end of the run (u1 = 190): a change after the last event is a claim; G52 has WC = 2
    lv5 = L.Ev(100, 0, 'LEVEL', 1, None, 1)
    endok = lambda vv: L.oracle_pin([lv5], vv, 50, 190, st5)[0]  # noqa: E731
    check(endok(V([(103, 1), (189, 0)])), 'claim at 189 still pending at 190 (WC = 2)')
    check(not endok(V([(103, 1), (188, 0)])), 'claim at 188 expires at 190')
    check(not endok(V([(103, 1), (189, 0), (190, 1)])), 'second unexplained change while the claim is pending')
    check(not L.oracle_pin([lv5], V([(103, 1), (190, 0)]), 50, 190, st)[0], 'G14 (WC = 0): EXTRA in its own cycle')


# ------------------------------------------------------------------------------------------------ table text

def _sym(x, t, tn, n):
    x = x.strip()
    m = re.fullmatch(r'(tn|t|n)([+-]\d+)?', x)
    if not m:
        raise Fail('cannot read %r' % x)
    base = {'t': t, 'tn': tn, 'n': n}[m.group(1)]
    return base + int(m.group(2) or 0)


def table_span(variant, t, tn, n, x, y):
    """The perturbed interval and level of a table variant text ('V:=LEVEL on [a, b]' or 'V:=¬V there')."""
    ms = list(re.finditer(r'V:=(\S+) on \[([^\],]+), ([^\]]+)\]', variant))
    if ms:
        m = ms[-1]
        lvl, a, b = m.group(1), m.group(2), m.group(3)
    else:
        m = re.search(r'=\[([^\],]+), ([^\]]+)\]: V:=(\S+) there', variant)
        lvl, a, b = m.group(3), m.group(1), m.group(2)
    op = {'y': 'set%d' % y, 'x': 'set%d' % x, '¬y': 'set%d' % (1 - y), '¬x': 'set%d' % (1 - x), '¬V': 'inv'}[lvl]
    return (_sym(a, t, tn, n), _sym(b, t, tn, n), op)


@test
def template_spans_match_the_table():
    """Every known row of the three table deliveries (draft: 180 known rows; draft2 and draft3: 386 rows, none TBD):
    the interval and level of its variant text equal template_span's, and the site conditions written there
    ('V=... on [a, b]', 'tn >= t+N') equal template_cond and gl2_min. Every row of the table of record (draft3)
    belongs to exactly one current setting; a row of an earlier delivery whose E and L no current setting has any
    more (A2 changed U1M50 and I2CmF) is compared with a setting built from the row itself, so no row goes unchecked."""
    check(getattr(L, 'TABLE_DRAFT1', None) is not None, 'rs1lib.TABLE_DRAFT1 (delivery 1) defined')
    for path, n_want, current in ((L.TABLE_DRAFT1, 180, False), (L.TABLE_DRAFT2, 386, False), (L.TABLE, 386, True)):
        spans_vs_table(L.load_table(path), n_want, current)


def spans_vs_table(rows, n_want, current=True):
    n_rows = 0
    for r in rows:
        if r['E'] == 'TBD':
            continue
        sts = [s for s in L.SETTINGS if s.row == r['row'] and str(s.E) == r['E'] and str(s.L) == r['L']]
        if not sts and not current:
            sts = [L.Setting('row-' + r['id'], r['row'], int(r['E']), int(r['L']), 25 if '@40MHz' in r['row'] else 20)]
        check(len(sts) == 1, 'one setting for row %s (%s E=%s L=%s): %s' % (r['id'], r['row'], r['E'], r['L'], sts))
        st = sts[0]
        tid = r['id'].split('-', 1)[1]
        t, tn, n = 1000, 1600, 1700
        kind = {'SH1': 'EDGE', 'SH2': 'EDGE', 'MV1': 'EDGE', 'MV2': 'EDGE', 'FL1': 'EDGE', 'GL1': 'EDGE',
                'DL1': 'EDGE'}.get(tid, 'LEVEL' if tid in ('SH3', 'SH4', 'MV3', 'FL2', 'GL2', 'GL3', 'DL2') else 'REL')
        if kind == 'EDGE':
            e, x, y = L.Ev(t, 0, 'EDGE', 1, 0, 1), 0, 1
            nx = L.Ev(tn, 0, 'EDGE', 0, 1, 0)
        elif kind == 'LEVEL':
            e, x, y = L.Ev(t, 0, 'LEVEL', 1, None, 1), 0, 1
            nx = L.Ev(tn, 0, 'REL', 1, 1, None)
        else:
            e, x, y = L.Ev(t, 0, 'REL', 1, 1, None), 1, 0
            nx = L.Ev(tn, 0, 'LEVEL', 0, None, 0)
        got = L.template_span(tid, st, e, nx, n)
        want = table_span(r['variant'], t, tn, n, x, y)
        eq(got, want, r['id'])
        cm = re.search(r'with V=(\S+) on \[([^\],]+), ([^\]]+)\]|, V=(\S+) on \[([^\],]+), ([^\]]+)\]', r['variant'])
        if cm:
            g = [x_ for x_ in cm.groups() if x_ is not None]
            lvl = {'y': y, 'x': x, '¬y': 1 - y, '¬x': 1 - x}[g[0]]
            c = L.template_cond(tid, st, e, None)
            eq(c, (_sym(g[1], t, tn, n), _sym(g[2], t, tn, n), lvl), r['id'] + ' condition')
        gm = re.search(r'tn ≥ t\+(\d+)', r['variant'])
        if gm:
            eq(L.gl2_min(st), int(gm.group(1)), r['id'] + ' GL2 spacing')
        n_rows += 1
    eq(n_rows, n_want, 'known rows compared')


# A2 (owner's approval 2026-11-15, docs/plans/2026-11-15-a2-decisions.md): I2CmF (26, 1) / (20, 1); I2CmS kept at
# 98 / 78 as window coverage (not an on-chip row); I2Cs and SPIs no longer provisional (draft3)
NEW_SETTINGS = [('I2CmS50', 'I2CmS@50MHz', 98, 98, 20, False), ('I2CmS40', 'I2CmS@40MHz', 78, 78, 25, False),
                ('I2CmF50', 'I2CmF@50MHz', 26, 1, 20, False), ('I2CmF40', 'I2CmF@40MHz', 20, 1, 25, False),
                ('I2CsS50', 'I2Cs-Sm@50MHz', 98, 98, 20, False), ('I2CsS40', 'I2Cs-Sm@40MHz', 78, 78, 25, False),
                ('I2CsF50', 'I2Cs-Fm@50MHz', 13, 13, 20, False), ('I2CsF40', 'I2Cs-Fm@40MHz', 10, 10, 25, False),
                ('SPIs50', 'SPIs@50MHz', 2, 2, 20, False), ('SPIs40', 'SPIs@40MHz', 2, 2, 25, False)]


@test
def table_draft3_is_the_default():
    """The harness reads delivery 3 (draft3, the table of record approved at A2: 386 rows, none TBD, sha256 as
    draft3/sha256.txt); deliveries 2 and 1 stay readable for the old receipts (386 and 268 rows)."""
    import hashlib
    check(L.TABLE.endswith(os.path.join('draft3', 'perturbation-table.tsv')), 'default table %s' % L.TABLE)
    rows = L.load_table()
    eq(len(rows), 386, 'draft3 rows')
    eq(sum(r['E'] == 'TBD' for r in rows), 0, 'TBD rows in draft3')
    want = [ln.split()[0] for ln in open(os.path.join(os.path.dirname(L.TABLE), 'sha256.txt'))
            if ln.split()[1] == 'perturbation-table.tsv'][0]
    eq(hashlib.sha256(open(L.TABLE, 'rb').read()).hexdigest(), want, 'draft3 table sha256')
    d2 = getattr(L, 'TABLE_DRAFT2', None)
    check(d2 is not None and d2.endswith(os.path.join('draft2', 'perturbation-table.tsv')), 'draft2 path %s' % d2)
    eq(len(L.load_table(d2)), 386, 'draft2 rows')
    d1 = getattr(L, 'TABLE_DRAFT1', None)
    check(d1 is not None and d1.endswith(os.path.join('draft', 'perturbation-table.tsv')), 'draft1 path %s' % d1)
    eq(len(L.load_table(d1)), 268, 'draft rows')


@test
def settings_in_counts_order():
    """rs1-counts 1: the generic pairs and (6, 6) = U3M@50MHz, the 8.12.4 rows at both clocks, then the I2C and SPI
    rows at both clocks in table order, with E, L and the clock of draft3 table-notes 4 (the A2 values; I2Cs and
    SPIs no longer PROVISIONAL); every setting has its table rows (386 in all)."""
    old = [('G00', 0, 0, 20), ('G14', 1, 4, 20), ('G52', 5, 2, 20), ('U3M50', 6, 6, 20), ('U3M40', 5, 5, 25),
           ('U1M50', 22, 22, 20), ('U1M40', 18, 18, 25), ('U115k50', 211, 211, 20), ('U115k40', 168, 168, 25)]
    got = [(s.sid, s.E, s.L, s.period) for s in L.SETTINGS]
    want = old + [(sid, E, Lv, per) for sid, _, E, Lv, per, _ in NEW_SETTINGS]
    eq(got, want, 'settings, in order')
    check(hasattr(L, 'provisional'), 'rs1lib.provisional')
    rows = L.load_table()
    n = 0
    for sid, row, E, Lv, per, prov in NEW_SETTINGS:
        st = L.SETTING[sid]
        eq(st.row, row, sid + ' row')
        eq(L.provisional(st, rows), prov, sid + ' PROVISIONAL')
    for st in L.SETTINGS:
        k = len(L.table_rows(st, rows))
        check(k >= 13, '%s has %d table rows' % (st.sid, k))
        n += k
    eq(n, 386, 'table rows over all settings')
    eq(L.provisional(G52, rows), False, 'G52 not provisional')


@test
def g52_sides_under_draft2():
    """draft2 (s13-w3a 8.5.3): MV4, GL4, FL3 at E >= 5 are admissible-in-window, required result unchanged;
    delivery 1 had them admissible-unchecked."""
    d2 = {r[0]: r for r in L.table_rows(G52, L.load_table())}
    d1 = {r[0]: r for r in L.table_rows(G52, L.load_table(getattr(L, 'TABLE_DRAFT1', L.TABLE)))}
    for tid in ('MV4', 'GL4', 'FL3'):
        eq((d2[tid][1], d2[tid][2]), ('admissible-in-window', 'no report'), 'draft2 G52-' + tid)
        eq((d1[tid][1], d1[tid][2]), ('admissible-unchecked', 'no report'), 'draft G52-' + tid)
    eq(sorted(d1), sorted(d2), 'same templates at G52')


# ------------------------------------------------------------------------------------------------ open-drain

@test
def open_drain_directed_cases():
    for st in (G00, G52, new_setting('SPIs50')):
        for case, i, prm in rs1od.instances(st, 3):
            rec = rs1od.run_instance(ctx(), st, case, i, prm)
            eq(rec['verdict'], 'pass', '%s %s #%d %s' % (st.sid, case, i, rec))
            if case == 'case1' and prm['r'] == 't+2-E':
                eq(rec['gap'], st.E - 1, 'case 1 high gap inside the window (E=%d)' % st.E)


# ------------------------------------------------------------------------------------------------ main

def main():
    global BUILD
    args = sys.argv[1:]
    BUILD = None
    only = None
    while args:
        a = args.pop(0)
        if a == '--build':
            BUILD = args.pop(0)
        elif a == '--only':
            only = set(args.pop(0).split(','))
    nfail = 0
    for fn in TESTS:
        if only and fn.__name__ not in only:
            continue
        try:
            fn()
            print('PASS %s' % fn.__name__)
        except Fail as e:
            nfail += 1
            print('FAIL %s: %s' % (fn.__name__, e))
        except Exception as e:  # noqa: BLE001
            nfail += 1
            print('ERROR %s: %s: %s' % (fn.__name__, type(e).__name__, e))
            traceback.print_exc(limit=3, file=sys.stdout)
        sys.stdout.flush()
    n = len([f for f in TESTS if not only or f.__name__ in only])
    print('SUMMARY: %d tests, %d passed, %d failed' % (n, n - nfail, nfail))
    if CTX is not None:
        shutil.rmtree(CTX.out, ignore_errors=True)
    sys.exit(1 if nfail else 0)


BUILD = None
if __name__ == '__main__':
    main()

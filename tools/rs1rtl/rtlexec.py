"""RS-1 RTL executor (W7-A6, role 乙, 2026-12-06; docs/plans/w7-a6/README.md §design D.2-D.4).

Runs tools/modelrun scripts (the subset tools/rs1/rs1lib.script_text writes: period, run, load, op, pad) on the RTL
bench tools/rs1rtl/rs1bench (Verilator, the product boundary) and returns rs1lib.JobResult objects, so that the
model-side code that only reads results (rs1lib.model_events, rs1od.run_instance) runs unchanged on the RTL.

Job lines (rs1sim's form, a subset): job ID SCRIPT [pads] [fullexport] [xcheck] [vpad=PAD] [vperturb=PAD:A:B:OP]
[watch]. vperturb is the V-domain perturbation of input PAD on cycles A..B (README D.3); rs1sim's pad-domain
perturb= is refused. fullexport and xcheck have no RTL meaning: fullexport is ignored, xcheck gives
'xcheck n/a (rtl)'. A JobResult gets, besides rs1sim's fields:
  divs     one entry per report cycle: (cycle, kind, vpin, err, code, exp, obs) of its highest-priority report
           (from the latch, README D.4), kind 0 if the cycle's report was not latched (pass 1 only, see rs1rtl.py)
  counts   {cycle: number of reports} from chip_divcnt; 'sat' if the counter was saturated
  lw       the latch writes [(cycle, kind, vpin, exp, obs, err, code, latch cycle field)]
  ext      [(cycle, M bits)] with vpad: the M the bench applied (bit PAD is checked against the intended V)
  oe       [(cycle, uio_oe)]
  watch    [(cycle, name, value)]
  hops     [(cycle, type, addr, data)] (watch jobs) every OP the bench applied on the boundary's OP inputs
  mops     [(cycle, type, addr, data, k)] (every job; W7-A6c) every OP the RTL-side OP monitor (tools/rs1rtl/opmon.v,
           inside protoemu_boundary) saw at a rising edge with op_valid = 1, k = 1, 2, ... in order
  mopend   [(n, cycles)] (every job; W7-A6d) the OP monitor's closing records (one wanted): the number of OPs it saw
           and the cycles it counted, printed by the simulation's final step
  export   LATCH.KIND, LATCH.VPIN, LATCH.CODE, LATCH.CYCLE, DIVCNT, MODE (final RTL values)
  passive  [(cycle, oe bits)] cycles in which core0 is in SHADOW and uio_oe drives a pad whose OSEL selects a core0
           vpin (computed from the script's crossbar writes)
Standard library only.
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, os.path.join(REPO, 'tools', 'rs1'))
import rs1lib as L  # noqa: E402

PAD_NAMES = ['ui_in_%d' % i for i in range(5)] + ['uio_in_%d' % j for j in range(8)]
PERT_OPS = {'set0': 0, 'set1': 1, 'inv': 2}


class ScriptError(Exception):
    pass


def _num(s):
    if s.startswith(('0x', '0X')):
        return int(s, 16)
    if not s.isdigit():
        raise ScriptError('not a number: %r' % s)
    return int(s)


def op_of(kind, args):
    """isa A.8 OP (type, addr, data) of a tools/modelrun OP text (tools/modelrun/modelrun.ml parse_op)."""
    n = [_num(a) for a in args]
    ctrl = {'start': 1, 'stop': 2, 'step': 3, 'reset': 4, 'mode_drive': 5, 'mode_shadow': 6}
    if kind in ctrl and len(n) == 1:
        return (2, (n[0] << 8) | ctrl[kind], 0)
    if kind == 'wprog' and len(n) == 3:
        return (0, (n[0] << 8) | n[1], n[2])
    if kind == 'wcfg' and len(n) == 3:
        return (1, (n[0] << 8) | n[1], n[2])
    if kind == 'wreg' and len(n) == 3:
        return (6, (n[0] << 8) | n[1], n[2])
    if kind == 'clear_latch' and not n:
        return (2, (3 << 8) | 1, 0)
    if kind == 'push' and len(n) == 2:
        return (3, n[0] << 8, n[1])
    if kind == 'pop' and len(n) == 1:
        return (4, n[0] << 8, 0)
    if kind == 'wevt' and len(n) == 2:
        return (5, 0, (n[1] << 8) | n[0])
    if kind == 'raw' and len(n) == 3:
        return (n[0], n[1], n[2])
    raise ScriptError('unknown OP %s %s' % (kind, args))


class Script:
    """A parsed tools/modelrun script: period, cycles, ops {cycle: (t, a, d)}, free pad events [(cycle, pad, lvl)]."""

    def __init__(self, path):
        self.path = path
        d = os.path.dirname(path)
        self.period = None
        self.cycles = None
        self.ops = {}
        self.pads = []
        with open(path) as f:
            for raw in f:
                t = raw.split('#', 1)[0].split()
                if not t:
                    continue
                if t[0] == 'period' and len(t) == 2:
                    self.period = _num(t[1])
                elif t[0] == 'run' and len(t) == 2:
                    self.cycles = _num(t[1])
                elif t[0] == 'load' and len(t) in (4, 5):
                    c, u = _num(t[1]), _num(t[2])
                    pc0 = _num(t[4]) if len(t) == 5 else 0
                    hp = t[3] if os.path.isabs(t[3]) else os.path.join(d, t[3])
                    words = []
                    with open(hp) as hf:
                        for hl in hf:
                            hw = hl.split('#', 1)[0].split()
                            if hw:
                                words.append(int(hw[0], 16))
                    for i, w in enumerate(words):
                        self._op(c + i, (0, (u << 8) | (pc0 + i), w))
                elif t[0] == 'op' and len(t) >= 3:
                    self._op(_num(t[1]), op_of(t[2], t[3:]))
                elif t[0] == 'pad' and len(t) == 4:
                    if t[2] not in PAD_NAMES:
                        raise ScriptError('pad name %s' % t[2])
                    self.pads.append((_num(t[1]), PAD_NAMES.index(t[2]), _num(t[3])))
                else:
                    raise ScriptError('%s: cannot read %r' % (path, raw))
        if self.period is None:
            self.period = 20
        if self.cycles is None:
            raise ScriptError('%s: no run line' % path)
        for tns, pad, lvl in self.pads:
            if tns % self.period:
                raise ScriptError('%s: pad event at %d ns is not on an edge' % (path, tns))

    def _op(self, c, op):
        if c in self.ops:
            raise ScriptError('%s: two OPs in cycle %d' % (self.path, c))
        if c < 256:
            raise ScriptError('%s: OP in cycle %d (scrub)' % (self.path, c))
        self.ops[c] = op

    def free_changes(self):
        """[(cycle, 13 bits)]: the free pad levels from each cycle on (level of cycle k = the last event at <= k*P)."""
        evs = sorted((tns // self.period, pad, lvl) for tns, pad, lvl in self.pads)
        out = []
        cur = 0
        i = 0
        while i < len(evs):
            c = evs[i][0]
            while i < len(evs) and evs[i][0] == c:
                _, pad, lvl = evs[i]
                cur = (cur & ~(1 << pad)) | (lvl << pad)
                i += 1
            if out and out[-1][0] == c:
                out[-1] = (c, cur)
            else:
                out.append((c, cur))
        if not out or out[0][0] != 0:
            out.insert(0, (0, 0))
        return out

    def core0_pads(self):
        """uio pads whose OSEL selects a core0 vpin (codes 1-4), from the script's crossbar writes."""
        osel = [0] * 8
        for c in sorted(self.ops):
            t, a, d = self.ops[c]
            if t == 1 and a in (0x303, 0x304):
                base = 0 if a == 0x303 else 4
                for k in range(4):
                    osel[base + k] = (d >> (4 * k)) & 0xF
        return sum(1 << j for j in range(8) if 1 <= osel[j] <= 4)


def bench_job(jid, sc, ncyc=None, pads=False, ext=False, watch=False, vperturb=None, pperturb=None, extra_ops=None,
              autoclear=False, set_check=None):
    """The rs1bench job text of script sc (README D.2)."""
    n = sc.cycles if ncyc is None else ncyc
    flags = [f for f, on in (('pads', pads), ('ext', ext), ('watch', watch), ('autoclear', autoclear)) if on]
    lines = [('job %s %d %s' % (jid, n, ' '.join(flags))).rstrip()]
    ops = dict(sc.ops)
    if set_check is not None:
        # pass 3 (README D.4): core0's CHECK = set_check in the script's own SHADOW_A write before the start
        w = [c for c, (t, a, d) in sorted(ops.items()) if t == 1 and a == 0x018]
        if not w:
            raise ScriptError('set_check: the script writes no SHADOW_A')
        t, a, d = ops[w[-1]]
        ops[w[-1]] = (t, a, (d & ~0xF) | (set_check & 0xF))
    for c, op in (extra_ops or {}).items():
        if c in ops:
            raise ScriptError('extra OP in cycle %d collides with the script' % c)
        ops[c] = op
    for c in sorted(ops):
        if c < n:
            lines.append('op %d %d %d %d' % ((c,) + tuple(ops[c])))
    for c, bits in sc.free_changes():
        if c < n:
            lines.append('free %d %d' % (c, bits))
    for kind, p in (('vp', vperturb), ('pp', pperturb)):
        if p is not None:
            pad, a, b, op = p
            lines.append('%s %d %d %d %d' % (kind, pad, a, b, PERT_OPS[op]))
    lines.append('end')
    return '\n'.join(lines) + '\n'


def parse_bench(text, scripts):
    """rs1bench output -> {id: JobResult} (rs1lib.JobResult with the RTL fields of this module's docstring)."""
    res = {}
    cur = None
    for line in text.splitlines():
        f = line.split()
        if not f:
            continue
        k = f[0]
        if k == '@job':
            cur = L.JobResult(f[1])
            cur.counts, cur.lw, cur.ext, cur.oe, cur.watch, cur.halted = {}, [], [], [], [], []
            cur.hops = []
            cur.mops = []
            cur.mopend = []
            cur.passive = []
        elif k == '@end':
            _finish(cur, scripts.get(cur.id))
            res[cur.id] = cur
            cur = None
        elif k == '@error':
            r = L.JobResult(f[1])
            r.error = ' '.join(f[2:]) or 'error'
            res[r.id] = r
            cur = None
        elif cur is None:
            continue
        elif k == 'lat':
            cur.lat.append(tuple(map(int, f[1:5])))
        elif k == 'h':
            cur.halted.append((int(f[1]), int(f[2])))
        elif k == 'pad':
            cur.pads.append((int(f[1]), int(f[2])))
        elif k == 'ext':
            cur.ext.append((int(f[1]), int(f[2])))
        elif k == 'oe':
            cur.oe.append((int(f[1]), int(f[2])))
        elif k == 'd':
            cur.counts[int(f[1])] = 'sat' if f[2] == 'sat' else int(f[2])
        elif k == 'lw':
            cur.lw.append(tuple(map(int, f[1:9])))
        elif k == 'w':
            cur.watch.append((int(f[1]), f[2], int(f[3])))
        elif k == 'hop':
            cur.hops.append(tuple(map(int, f[1:5])))
        elif k == 'mop':
            cur.mops.append(tuple(map(int, f[1:6])))
        elif k == 'mopend':
            cur.mopend.append(tuple(map(int, f[1:3])))
        elif k == 'x':
            cur.export[f[1]] = f[2]
    return res


_XNAMES = {'chip_latch_kind': 'LATCH.KIND', 'chip_latch_vpin': 'LATCH.VPIN', 'chip_latch_code': 'LATCH.CODE',
           'chip_latch_cycle': 'LATCH.CYCLE', 'chip_latch_err': 'LATCH.ERR', 'chip_latch_expected': 'LATCH.EXPECTED',
           'chip_latch_observed': 'LATCH.OBSERVED', 'chip_divcnt': 'DIVCNT', 'core0_mode': 'MODE'}


def _finish(r, meta):
    """runs (processed cycles: core0_halted = 0, as rs1sim), divs (README D.4), export names, passive."""
    n = meta['n'] if meta else None
    runs = []
    start = None
    for c, h in r.halted:
        if h == 0 and start is None:
            start = c
        elif h != 0 and start is not None:
            runs.append((start, c - 1))
            start = None
    if start is not None:
        runs.append((start, (n - 1) if n else start))
    r.runs = runs
    r.export = {_XNAMES.get(k, k): v for k, v in r.export.items()}
    lw = {x[0]: x for x in r.lw}
    divs = []
    for c in sorted(r.counts):
        w = lw.get(c)
        if w is not None:
            _, kind, vpin, exp, obs, err, code, _lc = w
            if err >= 256:
                err -= 512
            divs.append((c, kind, vpin, err, code, exp, obs))
        else:
            divs.append((c, 0, 0, 0, 0, 0, 0))
    r.divs = divs
    r.v = []
    if meta and meta.get('vpad') is not None:
        pad = meta['vpad']
        last = None
        for c, m in r.ext:
            b = (m >> pad) & 1
            if b != last:
                r.v.append((c, b))
                last = b
    if meta and meta.get('mine') is not None and meta.get('shadow', False):
        # core0 is in SHADOW from the cycle after its switch-MODE OP (cycle sw): uio_oe on a pad that selects a core0
        # vpin in any cycle from sw + 1 on is a passive violation (F-PASSIVE (b), as rs1sim's 'passive')
        mine, s1 = meta['mine'], meta.get('switch', 0) + 1
        held = 0
        for c, oe in r.oe:
            if c <= s1:
                held = oe
            elif oe & mine:
                r.passive.append((c, oe & mine))
        if held & mine:
            r.passive.insert(0, (s1, held & mine))
    r.warns = 0
    r.xcheck = 'xcheck n/a (rtl)' if meta and meta.get('xcheck') else None


class Bench:
    """The rs1bench binary and a scratch directory; runs job texts, in up to `par` processes at once."""

    def __init__(self, path, work, par=1, env=None):
        self.path = path
        self.work = work
        self.par = max(1, par)
        self.env = env
        self.calls = 0
        os.makedirs(work, exist_ok=True)

    def run_texts(self, jobs, scripts):
        """jobs: [(id, text)] -> {id: JobResult}. Split into self.par chunks run concurrently."""
        if not jobs:
            return {}
        k = min(self.par, len(jobs))
        chunks = [jobs[i::k] for i in range(k)]
        procs = []
        for ch in chunks:
            fd, jp = tempfile.mkstemp(suffix='.jobs', dir=self.work)
            with os.fdopen(fd, 'w') as f:
                f.write(''.join(t for _, t in ch))
            op = jp[:-5] + '.out'
            ep = jp[:-5] + '.err'
            fo, fe = open(op, 'w'), open(ep, 'w')
            p = subprocess.Popen([self.path, jp], stdout=fo, stderr=fe, env=self.env)
            procs.append((p, jp, op, ep, fo, fe))
            self.calls += 1
        res = {}
        for p, jp, op, ep, fo, fe in procs:
            rc = p.wait()
            fo.close()
            fe.close()
            with open(op) as f:
                text = f.read()
            with open(ep) as f:
                etext = f.read()
            if rc != 0:
                raise RuntimeError('rs1bench exit %d: %s' % (rc, etext[-2000:]))
            res.update(parse_bench(text, scripts))
            for x in (jp, op, ep):
                os.remove(x)
        missing = [jid for jid, _ in jobs if jid not in res]
        if missing:
            raise RuntimeError('rs1bench gave no result for jobs %s' % missing[:5])
        return res


class RtlCtx:
    """The executor with the interface rs1od.run_instance uses: run(job lines, tag), tools.assemble/classify
    (pasm and rs1sim classify, the model side's tools: they only assemble and decode words), findings, work."""

    def __init__(self, tools, bench, out):
        self.tools = tools
        self.bench = bench
        self.out = os.path.abspath(out)
        self.work = os.path.join(self.out, 'work')
        self.findings = os.path.join(self.out, 'findings')
        os.makedirs(self.work, exist_ok=True)
        os.makedirs(self.findings, exist_ok=True)
        self.njobs = 0

    def job(self, jid, script_path, pads=False, vpad=None, vperturb=None, pperturb=None, extra_ops=None, watch=False,
            xcheck=False, ncyc=None, autoclear=False, set_check=None):
        """(id, text, meta) of one bench job of a modelrun script."""
        sc = Script(script_path)
        shadow = False
        sw = 0
        for c in sorted(sc.ops):
            t, a, d = sc.ops[c]
            if t == 2 and (a & 0xFF) in (5, 6) and (a >> 8) == 0:
                shadow = (a & 0xFF) == 6
                sw = c
        text = bench_job(jid, sc, ncyc=ncyc, pads=pads, ext=vpad is not None, watch=watch, vperturb=vperturb,
                         pperturb=pperturb, extra_ops=extra_ops, autoclear=autoclear, set_check=set_check)
        meta = {'n': ncyc or sc.cycles, 'vpad': vpad, 'mine': sc.core0_pads(), 'shadow': shadow, 'switch': sw,
                'xcheck': xcheck, 'script': sc}
        return jid, text, meta

    def run_meta(self, jobs):
        self.njobs += 1
        metas = {jid: meta for jid, _, meta in jobs}
        return self.bench.run_texts([(jid, text) for jid, text, _ in jobs], metas)

    def run(self, lines, tag):
        """rs1sim-style job lines (README D.3: used by rs1od.run_instance) -> {id: JobResult}."""
        jobs = []
        for line in lines:
            t = line.split()
            if len(t) < 3 or t[0] != 'job':
                raise ValueError('bad job line %r' % line)
            kw = {'pads': False, 'vpad': None, 'vperturb': None, 'watch': False, 'xcheck': False}
            for o in t[3:]:
                if o == 'pads':
                    kw['pads'] = True
                elif o == 'fullexport':
                    pass
                elif o == 'xcheck':
                    kw['xcheck'] = True
                elif o == 'watch':
                    kw['watch'] = True
                elif o.startswith('vpad='):
                    kw['vpad'] = int(o[5:])
                elif o.startswith('vperturb='):
                    pad, a, b, op = o[9:].split(':')
                    kw['vperturb'] = (int(pad), int(a), int(b), op)
                else:
                    raise ValueError('job option %s is not available on the RTL (README D.3)' % o)
            jobs.append(self.job(t[1], t[2], **kw))
        return self.run_meta(jobs)

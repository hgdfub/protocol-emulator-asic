"""RS-1 open-drain directed cases (isa 8.16.4; docs/plans/2026-11-14-rs1-table/draft/open-drain-cases.txt).

Both cases are self-fed runs: the program runs on core0 in DRIVE with the external I2C device as the free input
(wired-AND on the open-drain pads, closed loop in rs1sim); the SHADOW copy runs the same program on the DRIVE pads.
Required result: no report (counts toward the 0-false-report set). Instances are directed (a fixed grid derived
from SHA-256 of a fixed text per setting and instance), not drawn from the RS-1 stream.

Case 1 (host ACK after reading a byte with LSB = 0; shadowed I2C master): vp0 = SCL, vp1 = SDA, both open-drain
and CHECK. The master firmware is straight-line (its timing does not depend on what it reads), so pass 1 runs it
with the slave absent, pass 2 places the slave's bits relative to the master's events: the LSB's low from p to
r-1 with r in {t+2-E (E >= 2), t, t+1}, t = the ACK LEVEL(0). The run is checked for the case's constraints
K1-K5 before it counts.

Case 2 (slave ACK after writing a byte with bit0 = 1; shadowed I2C slave): vp1 = SDA open-drain CHECK; vp0 reads
SCL from a uio pad no core0 vpin drives (CHECK = 0 there). The master is the free input; the slave firmware
waits for SCL edges, pulls SDA low (LEVEL(0) at t >= f0 + 3) and releases it after the ACK clock.
"""
import os

import rs1lib as L

LAM = L.LAM


def _dl(lines, lab, n):
    lines += ['        LDI X, #%d' % (n - 1), '%s:' % lab, '        DJNZ X, %s' % lab]


def case1_program(st, D):
    """The I2C master read of one byte with ACK, straight-line, every phase D cycles (D >= E + L + 4)."""
    a = ['; RS-1 open-drain case 1: I2C master reads one byte (LSB = 0) and ACKs; vp0 = SCL, vp1 = SDA (open-drain)']
    k = [0]

    def dl(n):
        k[0] += 1
        _dl(a, 'w%d' % k[0], n)
    a.append('        SETX vp0=1, vp1=1')     # oe = 1, out = 1: both released (MD = Z), no event
    dl(D)
    a.append('        SETV vp1=0')            # START: SDA LEVEL(0)
    dl(D)
    a.append('        SETV vp0=0')            # SCL LEVEL(0)
    dl(D)
    a.append('        SETV vp1=1')            # SDA REL(0) at t_R: the slave drives the byte
    dl(D)
    for _ in range(8):
        a.append('        SETV vp0=1')        # SCL REL(0): rise
        dl(D)
        a.append('        INB vp1')           # sample SDA while SCL is high
        dl(D)
        a.append('        SETV vp0=0')        # SCL LEVEL(0): fall
        dl(D)
    a.append('        SETV vp1=0')            # ACK: SDA LEVEL(0) at t
    dl(D)
    a.append('        SETV vp0=1')            # ACK clock rise
    dl(D)
    a.append('        SETV vp0=0')            # ACK clock fall
    dl(D)
    a.append('        SETV vp1=1')            # SDA REL(0) at t'
    dl(D)
    a.append('        PARK')
    return '\n'.join(a) + '\n'


def case2_program():
    return '\n'.join([
        '; RS-1 open-drain case 2: I2C slave receives one byte and ACKs; vp0 reads SCL, vp1 = SDA (open-drain)',
        '        SETX vp1=1',                 # released, no event
        '        LDI X, #8',
        'bit:    WAIT EDGE vp0, RISE',
        '        INB vp1',
        '        WAIT EDGE vp0, FALL',
        '        DJNZ X, bit',
        '        SETV vp1=0',                 # ACK: SDA LEVEL(0) at t
        '        WAIT EDGE vp0, RISE',
        '        WAIT EDGE vp0, FALL',
        '        SETV vp1=1',                 # SDA REL(0) at t'
        '        PARK',
    ]) + '\n'


def common_host(st, uio_sda, uio_scl, check, scl_driven):
    osel = [0] * 8
    osel[uio_sda] = 2                          # core0 vp1
    if scl_driven:
        osel[uio_scl] = 1                      # core0 vp0
    osel_a = sum(osel[j] << (4 * j) for j in range(4))
    osel_b = sum(osel[4 + j] << (4 * j) for j in range(4))
    insel = (5 + uio_scl) | ((5 + uio_sda) << 4)
    return [('wcfg', 3, 0x03, osel_a), ('wcfg', 3, 0x04, osel_b), ('wcfg', 3, 0x05, 0),
            ('wcfg', 0, 0x11, insel), ('wcfg', 0, 0x12, 0x3), ('wcfg', 0, 0x15, 0),
            ('wcfg', 0, 0x18, check), ('wcfg', 0, 0x19, st.E | (st.L << 8))]


def instances(st, n=20):
    """(case, instance) parameter grid: case 1 r-choices cycle over {t+2-E, t, t+1} (E >= 2) or {t, t+1}."""
    out = []
    for i in range(n):
        R = L.Stream(L.dev_seed('rs1 open-drain case 1 %s %d' % (st.sid, i)))
        rch = ['t+2-E', 't', 't+1'] if st.E >= 2 else ['t', 't+1']
        D = st.S + 2 + R.below(st.S + 6)
        bits = [R.below(2) for _ in range(7)] + [0]          # bits 7..1 random, LSB = 0
        out.append(('case1', i, {'D': D, 'bits': bits, 'r': rch[i % len(rch)], 'seed': R}))
    for i in range(n):
        R = L.Stream(L.dev_seed('rs1 open-drain case 2 %s %d' % (st.sid, i)))
        tlo = st.S + 2 + R.below(st.S + 6)
        thi = st.S + 2 + R.below(st.S + 6)
        bits = [R.below(2) for _ in range(7)] + [1]          # bit0 = 1
        out.append(('case2', i, {'tlo': tlo, 'thi': thi, 'bits': bits, 'seed': R}))
    return out


def _write(path, text):
    with open(path, 'w') as f:
        f.write(text)


def _d_run(ctx, base, hexname, nw, host, st, N, ext, tag):
    text, h = L.script_text(hexname, nw, host, 'drive', st.period, N, ext)
    _write(base + '_d%s.txt' % tag, text)
    r = ctx.run(['job D %s pads' % (base + '_d%s.txt' % tag)], 'od')['D']
    if r.error or r.cfgviol:
        raise RuntimeError('DRIVE run: %s %s' % (r.error, r.cfgviol[:3]))
    return r


def _s_run(ctx, base, hexname, nw, host, st, N, rD):
    pev = L.pad_events_from(rD.pads)
    text, _ = L.script_text(hexname, nw, host, 'shadow', st.period, N, pev)
    _write(base + '_s.txt', text)
    r = ctx.run(['job S %s xcheck' % (base + '_s.txt')], 'od')['S']
    if r.error:
        raise RuntimeError('SHADOW run: %s' % r.error)
    return r


def _verdict(rS):
    per, n41 = L.report_kinds(rS.divs)
    rep = ';'.join('vp%d:%s' % (w, '+'.join(sorted(k))) for w, k in sorted(per.items())) + (';fw41:%d' % n41 if n41 else '')
    ok = not per and n41 == 0 and rS.export.get('LATCH.KIND') == '0' and rS.export.get('DIVCNT') == '0'
    return ('pass' if ok else 'false'), rep


def run_instance(ctx, st, case, i, prm):
    """One directed instance: build, check the case's constraints on the DRIVE trace, run the self-fed SHADOW copy.
    Returns a record with verdict 'pass' (no report) or 'false' (a report); a broken construction raises."""
    d = os.path.join(ctx.work, st.sid + '_od')
    os.makedirs(d, exist_ok=True)
    base = os.path.join(d, '%s_%02d' % (case, i))
    R = prm['seed']
    S, E, Lw = st.S, st.E, st.L
    SCL, SDA = 5 + 0, 5 + 1          # script pads of uio[0] (SCL) and uio[1] (SDA)
    if case == 'case1':
        asm = case1_program(st, prm['D'])
        host = common_host(st, uio_sda=1, uio_scl=0, check=3, scl_driven=True)
    else:
        asm = case2_program()
        host = common_host(st, uio_sda=1, uio_scl=0, check=2, scl_driven=False)
    _write(base + '.s', asm)
    hexp = ctx.tools.assemble(base + '.s')
    hexname = os.path.basename(hexp)
    classes = ctx.tools.classify(hexp)
    nw = len(classes)
    base_ext = [(0, p, 1 if p in (SCL, SDA) else 0) for p in range(13)]
    viol = L.check_items_1_2(classes, host, [], base_ext)
    if viol:
        raise RuntimeError('items 1-2: %s' % viol)
    h = 256 + nw + len(host) + 1
    rec = {'case': case, 'inst': i}
    if case == 'case1':
        D = prm['D']
        N = h + 1 + 40 * (D + 3) + 2 * S + 60
        r1 = _d_run(ctx, base, hexname, nw, host, st, N, base_ext, '1')
        ev1 = L.model_events(r1.lat, r1.runs)
        sda = [e for e in ev1 if e.v == 1]
        scl = [e for e in ev1 if e.v == 0]
        if [e.kind for e in sda] != ['LEVEL', 'REL', 'LEVEL', 'REL'] or len(scl) != 19:
            raise RuntimeError('case 1 master events: %s %s' % (sda, scl[:4]))
        t_s, t_R, t, t2 = [e.t for e in sda]
        rise = [scl[1 + 2 * b].t for b in range(9)]
        fall = [scl[2 + 2 * b].t for b in range(9)]
        t_f0 = fall[7]
        r = {'t+2-E': t + 2 - E, 't': t, 't+1': t + 1}[prm['r']]
        ext = [x for x in base_ext if x[1] != SDA] + [(0, SDA, 1)]
        lvl = 1
        for b in range(8):
            lo = t_R + 1 if b == 0 else fall[b - 1] + 1
            hi = rise[b]
            pb = lo + R.below(hi - lo + 1)
            if prm['bits'][b] != lvl:
                ext.append((pb, SDA, prm['bits'][b]))
                lvl = prm['bits'][b]
        ext.append((r, SDA, 1))
        ext.sort()
        r2 = _d_run(ctx, base, hexname, nw, host, st, N, ext, '')
        ev2 = L.model_events(r2.lat, r2.runs)
        if [e.key() for e in ev2] != [e.key() for e in ev1]:
            raise RuntimeError('case 1: master events depend on the slave')
        V = L.v_of_pad(L.pad_levels(r2.pads, N), SDA)
        k = []
        if not (t - t_R >= S and t2 - t >= S):
            k.append('K1')
        if any(b.t - a.t < S for a, b in zip(scl, scl[1:])):
            k.append('K2')
        if not (t_f0 < t and t_f0 < r):
            k.append('K3')
        if any(V[c] != V[t_s + 3] for c in range(t_s + 3, t_R + LAM)):
            k.append('K4')
        if any(V[c] != 0 for c in range(t + LAM, t2 + LAM)):
            k.append('level')
        if r <= t:
            if E >= 2 and not (V[t + LAM - E] == 0 and all(V[c] == 1 for c in range(r + 2, t + 3))):
                k.append('K5')
        if k:
            raise RuntimeError('case 1 constraints %s (t=%d r=%d)' % (k, t, r))
        rec.update({'r': prm['r'], 't': t, 'gap': sum(V[c] for c in range(t + LAM - E, t + LAM))})
        rS = _s_run(ctx, base, hexname, nw, host, st, N, r2)
    else:
        tlo, thi = prm['tlo'], prm['thi']
        c = h + 20 + R.below(10)
        ext = [x for x in base_ext]
        ext.append((c, SDA, 0))                       # START: SDA falls while SCL is high
        c += thi
        ext.append((c, SCL, 0))
        f = c
        lvl = 0
        b_cyc = None
        falls = []
        for b in range(8):
            pb = f + 1 + R.below(max(1, tlo - 2))
            if prm['bits'][b] != lvl:
                ext.append((pb, SDA, prm['bits'][b]))
                lvl = prm['bits'][b]
            if b == 7:
                b_cyc = pb
            ext.append((f + tlo, SCL, 1))
            f = f + tlo + thi
            ext.append((f, SCL, 0))
            falls.append(f)
        f0 = f
        ext.append((f0 + tlo, SCL, 1))                # ACK clock; SDA stays released by the master
        fa = f0 + tlo + thi
        ext.append((fa, SCL, 0))
        ext.sort()
        N = fa + 2 * S + 80
        r2 = _d_run(ctx, base, hexname, nw, host, st, N, ext, '')
        ev = L.model_events(r2.lat, r2.runs)
        sda = [e for e in ev if e.v == 1]
        if [e.kind for e in sda] != ['LEVEL', 'REL'] or any(e.v != 1 for e in ev):
            raise RuntimeError('case 2 slave events: %s' % ev)
        t, t2 = sda[0].t, sda[1].t
        V = L.v_of_pad(L.pad_levels(r2.pads, N), SDA)
        k = []
        if not t2 - t >= S:
            k.append('K1')
        if not (t >= f0 + 3 and all(V[c] == 1 for c in range(t + LAM - E, t + LAM))):
            k.append('K3')
        if any(V[c] != 0 for c in range(t + LAM, t2 + LAM)):
            k.append('level')
        if k:
            raise RuntimeError('case 2 constraints %s (t=%d f0=%d b=%d)' % (k, t, f0, b_cyc))
        rec.update({'t': t, 'r': 'b=%d' % b_cyc})
        rS = _s_run(ctx, base, hexname, nw, host, st, N, r2)
    v, rep = _verdict(rS)
    rec['verdict'] = v
    rec['reports'] = rep
    rec['detail'] = rS.xcheck
    if v != 'pass':
        import shutil
        fd = os.path.join(ctx.findings, '%s_od_%s_%02d' % (st.sid, case, i))
        os.makedirs(fd, exist_ok=True)
        for f in os.listdir(d):
            if f.startswith('%s_%02d' % (case, i)):
                shutil.copy(os.path.join(d, f), fd)
    return rec

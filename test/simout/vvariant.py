#!/usr/bin/env python3
"""G5 of W9-S12 cut C (role 乙; docs/plans/w9/s12/G-CHECKS.md §5): the variant base verdict for runs whose spec sets
`variant` (`end` OVERFLOW or TRUNCATED, a mid-run reset, or a (W, k_trace) schedule that test/rec's fixed-setting
deframer cannot follow).

  vvariant.py --run RUNDIR [--words FILE] [--boot-words FILE] [--ditto EXE]
RUNDIR is a record-bench run folder (spec.json, pins.txt(.gz), probe.txt(.gz), frames.json, result.json). --words
replaces the deframed STREAM words: one hex word per line, the words of every STREAM tape concatenated in capture order
(the run's own per-segment word counts split them; the last segment takes the rest). --ditto is accepted for the
command line of §13; X2 is not run here (G-CHECKS §5 asks X1).

Per reset segment (rst_n release r, R = r + 2) with STREAM words:
  J1  facts.py's G4-schedule deframer: no deframe error (pads; not with --words);
  J2  test/rec/tapedec.py decodes the words as one tape;
  end the last segment's tape ends as the spec's `end` says (RECCLOSE: TAPE_END reason 0 with e = the action point
      of an accepted RECCLOSE frame, tape §8.3; OVERFLOW: OVERFLOW, forced CHECKPOINT, TAPE_END reason 1 interval 0, and the saved
      rec_stat_end reads STATE 2 with OVF 1); every earlier segment's tape is truncated (no TAPE_END, tape §8.3-§8.4);
  R   the probe's K lines in the segment give CNT(R) = 0; V(n) = pins(n - 2) and M a subset of V from R + 2 on;
  M   the tape's M(c) equals the probe's chip_m for every cycle the tape covers;
  X1  tools/ditto/encode.py on the chip's per-cycle M and Q (test/rec/xcheck.py q_of) with the OPs of the pin log's
      host frames (content.pin_frames), and the PAIR, MARK and P_STREAM changes of the accepted RECCFG and MARK frames
      at their action points (G-CHECKS §0); for `end` OVERFLOW with its chain model Chain(W, k_trace, 512, trace_on),
      trace_on = the first cycle with TRACE_EN = 1 (RECCFG in effect from AP + 1) and FRAME and each TRACE[m < W] on a
      uo_out pad (the WCFG OPs to OSEL_UO_A/B/C, in effect from the OP cycle + 1). A complete tape must equal X1 word
      for word; a truncated tape must be a prefix of X1's words before its closing words;
  MISR from the chip's Q (m from 0 in the origin cycle): each CHECKPOINT of cycle c against m(c + 1), the forced one
      against m(e) (e = c_o after an OVERFLOW).
Spec `mode` BOOT (G10d, G-CHECKS §10 (d)): besides the STREAM tapes, every accepted ARM's BOOT tape, read back by
the last full RDBOOT from address 0 of its ARM epoch (REC_WCNT from the READ 0x43 before it; --boot-words replaces
those words: every BOOT tape's words concatenated in ARM order, split by the run's REC_WCNTs, the last takes the
rest), against the spec's `boot_ends` (one RECCLOSE or OVERFLOW per tape): J2 decode as one BOOT tape (P_BOOT in
effect at b); b = the ARM frame's action point (tape §8.5); RECCLOSE: TAPE_END reason 0 with e = the
action point of an accepted RECCLOSE frame (§8.3); OVERFLOW: TAPE_END
reason 1 with e = c_o and 498 <= o <= 505 words before the OVERFLOW record (CAP = S_rec = 512, tape §9.2) and a
non-empty bundle in c_o that does not fit (o + n > 505, n at most: 2 for a change of the chip's M, 3 for a scheduled
checkpoint, 3 per OP or MARK, 2 for a RECCFG's PAIR); at most
512 words; the last READ of REC_STAT between e and the RDBOOT gives STATE 3, CHAIN_EMPTY 1 and OVF as the end; M,
HOST_OPs and MARKs against the chip and the host frames over [b, e); the MISR from the chip's Q with m(b) = 0. There
is no X1 for BOOT.
Prints 'RECVERDICT PASS|FAIL <tag>: ending=<end> ... ; <first failure>' (with 'c_o=<c>' or 'after=<c>', and on an X1
difference 'X1chain first difference word <i> (<record>, cycle <c>)'). Exit 0 PASS, 1 FAIL, 2 usage."""
import argparse
import gzip
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REC = os.path.join(HERE, "..", "rec")
sys.path.insert(0, REC)
sys.path.insert(0, HERE)
import capture  # noqa: E402
import content  # noqa: E402
import facts as F  # noqa: E402
import gcheck  # noqa: E402
import tapedec  # noqa: E402
import xcheck  # noqa: E402

enc = xcheck.enc
OSEL_NAMES = [f"o{j}" for j in range(7)]
PC_NAMES = ["p0", "p1", "p2"]


class Fail(Exception):
    pass


def vpins(pins, n):
    ui, uio = pins.ui[n], pins.uio[n]
    if ui < 0 or uio < 0:
        return -1
    return (ui & 0x1F) | ((uio & 0xFF) << 5)


def read_words(path):
    out = []
    op = gzip.open if path.endswith(".gz") else open
    with op(path, "rt") as f:
        for ln in f:
            t = ln.split("#", 1)[0].strip()
            if t:
                out.append(int(t, 16))
    return out


def host_events(frames, ctx, R, lo, hi):
    """pairs, marks, pstream for encode.encode (tape cycles c = sim - R), from the accepted frames with lo <= AP < hi."""
    pairs, marks, pst = [], [], []
    for ap, c0, c1, _s in ctx.reccfgs():
        if lo <= ap < hi:
            pen, pa, pb = gcheck.pair_of(c1)
            pairs.append((ap - R, (pa, pb) if pen else None))
            pst.append((ap - R, gcheck.fields0(c0)["ps"]))
    for fr in frames:
        m, s = fr["mosi"], fr["miso"]
        if m and m[0] == 0x07 and len(m) >= 3 and len(s) > 1 and s[1] == 0xF8 and fr.get("ap") is not None \
                and lo <= fr["ap"] < hi:
            marks.append((fr["ap"] - R, (m[1] << 8) | m[2]))
    # pstream: only the changes (encode applies (c, P) from c + 1)
    out, cur = [], 12
    for c, p in pst:
        if p != cur:
            out.append((c, p))
            cur = p
    return pairs, marks, out


def trace_on(ctx, pframes, R, lo, hi, W):
    """first sim cycle in [lo, hi) with TRACE_EN = 1 and FRAME, TRACE[m < W] each on some uo_out pad (selects from the
    WCFG OPs to OSEL_UO_A/B/C, in effect from the OP cycle + 1; reset value 0); None if never."""
    sel = [0] * 7
    writes = []
    for f in pframes:
        for c, (t, a, d) in f.get("ops", []):
            if t == 1 and a in (0x300, 0x301, 0x302) and lo <= c < hi:
                writes.append((c + 1, a - 0x300, d))
    writes.sort()
    pts = sorted({lo} | {c for c, _, _ in writes if c < hi} | {ap + 1 for ap, *_ in ctx.reccfgs() if lo <= ap + 1 < hi})
    wi = 0
    for p in pts:
        while wi < len(writes) and writes[wi][0] <= p:
            _, reg, d = writes[wi]
            for j in range(3):
                if 3 * reg + j < 7:
                    sel[3 * reg + j] = (d >> (5 * j)) & 31
            wi += 1
        f0 = gcheck.fields0(ctx.cfg_at(p)[0])
        need = {15} | {16 + m for m in range(W)}
        if f0["en"] and need <= set(sel):
            return p
    return None


def close_aps(frames):
    """action points (last header bit's SCK rise + DET, G-CHECKS §0) of the accepted RECCLOSE frames (facts.py)."""
    return {f["ap"] for f in frames if f["cmd"] == 0x08 and f["accepted"] and f["ap"] is not None}


def near(aps, c):
    return min(aps, key=lambda a: abs(a - c)) if aps else None


def boot_epochs(frames):
    """{epoch: (frame index, words, REC_WCNT)}: per ARM epoch (accepted ARM frames before the frame) the last accepted
    RDBOOT from address 0 that clocks at least REC_WCNT words (REC_WCNT from the last accepted READ 0x43 before it)."""
    ep = {}
    for i, f in enumerate(frames):
        if f["cmd"] == 0x03 and f["accepted"] and len(f["mosi"]) >= 4 and f["mosi"][1] == 0 and f["mosi"][2] == 0:
            wc = None
            for g in frames[:i]:
                if g["mosi"][:2] == [0x02, 0x43] and g["accepted"] and len(g["miso"]) >= 5:
                    wc = (g["miso"][3] << 8) | g["miso"][4]
            nw = (len(f["miso"]) - 4) // 2
            if wc is not None and nw >= wc:
                k = sum(1 for g in frames[:i] if g["cmd"] == 0x06 and g["accepted"])
                ep[k] = (i, [(f["miso"][4 + 2 * j] << 8) | f["miso"][5 + 2 * j] for j in range(wc)], wc)
    return ep


def boot_check(a, facts, ctx, spec, pins, probe, pframes, info):
    """G10d and the BOOT tapes of a BOOT run: every accepted ARM's tape, read back with a full RDBOOT, checked like a
    STREAM tape without X1 (tape §9.2: CAP = S_rec in BOOT; G-CHECKS §10 (d))."""
    frames, segs = facts["frames"], facts["segments"]
    ends = spec.get("boot_ends")
    if not isinstance(ends, list) or not all(x in ("RECCLOSE", "OVERFLOW") for x in ends):
        raise Fail("spec: mode BOOT needs `boot_ends`, a list of RECCLOSE or OVERFLOW per BOOT tape")
    arms = [i for i, f in enumerate(frames) if f["cmd"] == 0x06 and f["accepted"]]
    ep = boot_epochs(frames)
    if 0 in ep:
        raise Fail(f"BOOT: an RDBOOT from 0 accepted before any ARM (frame {ep[0][0]})")
    if len(ends) != len(arms):
        raise Fail(f"BOOT: {len(arms)} accepted ARM frames, the spec's boot_ends lists {len(ends)} tapes")
    miss = [k for k in range(1, len(arms) + 1) if k not in ep]
    if miss:
        raise Fail(f"BOOT: the tape of ARM #{miss[0]} (frame {arms[miss[0] - 1]}) is not read back by a full RDBOOT "
                   "from address 0")
    if a.boot_words:
        allw = read_words(a.boot_words)
        info.append(f"boot_words={os.path.basename(a.boot_words)}")
        pos, ks = 0, sorted(ep)
        for k in ks:
            i, ws, wc = ep[k]
            take = allw[pos:] if k == ks[-1] else allw[pos:pos + wc]
            pos += len(take)
            ep[k] = (i, take, wc)
    for n, k in enumerate(sorted(ep)):
        i, ws, wc = ep[k]
        armf = frames[arms[k - 1]]
        si = ctx.seg_of(armf["first"])
        if si is None:
            raise Fail(f"BOOT tape {n}: the ARM frame is before the first rst_n release")
        R, se = segs[si][1], segs[si][2]
        if len(ws) < 9 or ws[0] >> 10 != 0b111001:
            raise Fail(f"BOOT tape {n}: the read-back words do not start with an ARM record ({len(ws)} words)")
        b = R + ((ws[1] << 16) | ws[2])
        if armf["ap"] is None or b != armf["ap"]:
            raise Fail(f"BOOT tape {n}: b = sim {b} (CNT(b) {b - R}), the ARM frame's action point is sim "
                       f"{armf['ap']} (tape §8.5: b = the ARM's action point)")
        pb = gcheck.fields0(ctx.cfg_at(b)[0])["pb"]
        try:
            bt = tapedec.decode(ws, p_boot=pb)
        except tapedec.TapeError as e:
            raise Fail(f"J2 BOOT tape {n}: {e}")
        if len(bt) != 1 or bt[0].kind != "BOOT":
            raise Fail(f"J2 BOOT tape {n}: {len(bt)} tapes in the read-back words, 1 BOOT tape expected")
        t = bt[0]
        want = ends[n]
        got = "TRUNCATED" if t.e is None else ("OVERFLOW" if t.overflow is not None else "RECCLOSE")
        if got != want:
            raise Fail(f"end: BOOT tape {n} ends {got}, the spec wants {want}")
        if len(ws) > 512:
            raise Fail(f"CAP: BOOT tape {n} has {len(ws)} words, more than S_rec = 512 (tape §9.2)")
        e = b + t.e
        if e > se or e >= pins.n:
            raise Fail(f"e: BOOT tape {n}: e = sim {e} is beyond its segment or the capture")
        nxt = frames[arms[k]]["first"] if k < len(arms) else se
        if want == "RECCLOSE":
            if t.reason != 0 or e not in close_aps(frames):
                raise Fail(f"e: BOOT tape {n}: TAPE_END reason {t.reason}, e = sim {e}; reason 0 with e = the action "
                           f"point of an accepted RECCLOSE frame wanted (tape §8.3; nearest {near(close_aps(frames), e)})")
        else:
            if t.reason != 1 or t.e != t.overflow:
                raise Fail(f"end: BOOT tape {n}: OVERFLOW tape with TAPE_END reason {t.reason}, e {t.e}, c_o "
                           f"{t.overflow}")
            jo = next(j for j, c, nm in t.recs if nm == "OVERFLOW")
            # o = q + REC_WCNT = every word before c_o (no word leaves the chain in BOOT); the last accepted bundle
            # kept o <= CAP - 7 and the refused one (1 to 8 words) did not fit: 498 <= o <= 505
            if not 512 - 7 - 7 <= jo <= 512 - 7:
                raise Fail(f"CAP: BOOT tape {n}: {jo} words before the OVERFLOW record; with CAP = S_rec = 512 the "
                           "refused bundle (1-8 words) needs 498 <= o <= 505 (tape §9.2)")
            # the refused bundle B(c_o) is not empty and does not fit: o + n > CAP - 7 with n at most 2 pin words (a
            # change of the chip's M in c_o), 3 for a scheduled checkpoint, 3 per OP or MARK, 2 for a RECCFG's PAIR
            co = b + t.overflow
            cnt0 = (ws[1] << 16) | ws[2]
            if t.cps:
                lc, P = t.cps[-1][0], 1 << t.cps[-1][2]
                ncp = lc + (P - ((cnt0 + lc) % P))
            else:
                P = 1 << pb
                ncp = 5 + ((-(cnt0 + 5)) % P)
            parts = []
            if probe["m"][co] != probe["m"][co - 1]:
                parts.append(("pin", 2))
            if t.overflow == ncp:
                parts.append(("checkpoint", 3))
            parts += [("OP", 3) for f in pframes for c, _op in f["ops"] if c == co]
            parts += [(f["name"], 3 if f["cmd"] == 0x07 else 2) for f in frames
                      if f["cmd"] in (0x07, 0x05) and f["accepted"] and f["ap"] == co]
            nmax = sum(w for _, w in parts)
            if jo + nmax <= 512 - 7:
                raise Fail(f"CAP: BOOT tape {n}: OVERFLOW in tape cycle {t.overflow} (sim {co}), whose bundle has at most "
                           f"{nmax} words ({', '.join(p for p, _ in parts) or 'empty'}); o + n <= {jo} + {nmax} <= 505 is "
                           "accepted (tape §9.2)")
            info.append(f"boot{n}_c_o={t.overflow},o={jo},refused={'+'.join(p for p, _ in parts)}")
        # READ expectations after the close and before the read-back: REC_STAT STATE 3, CHAIN_EMPTY 1, OVF as the end
        st = [f for f in frames if f["mosi"][:2] == [0x02, 0x42] and f["accepted"] and len(f["miso"]) >= 5
              and e < f["first"] < frames[i]["first"] and f["first"] < nxt]
        if not st:
            raise Fail(f"READ: BOOT tape {n}: no READ of REC_STAT between e (sim {e}) and its RDBOOT")
        v = (st[-1]["miso"][3] << 8) | st[-1]["miso"][4]
        wv = 0xF if want == "OVERFLOW" else 0xB
        if v & 0xF != wv:
            raise Fail(f"READ: BOOT tape {n}: REC_STAT 0x{v:04X} before the RDBOOT; STATE 3, CHAIN_EMPTY 1, OVF "
                       f"{int(want == 'OVERFLOW')} wanted ([3:0] = 0x{wv:X}; isa A.9 0x42)")
        if wc != len(ep[k][1]) and not a.boot_words:
            raise Fail(f"READ: BOOT tape {n}: REC_WCNT {wc}, {len(ws)} words read back")
        # M from the tape against the chip
        for c in range(t.e):
            mt = tapedec.m_at(t, c)
            if probe["m"][b + c] != mt:
                raise Fail(f"M: BOOT tape {n}: tape M({c}) = 0x{mt:04X}, chip_m in sim cycle {b + c} = "
                           f"0x{probe['m'][b + c]:04X}")
        # HOST_OPs and MARKs against the pin log's host frames in [b, e)
        exp = sorted(((c - b, tuple(op)) for f in pframes for c, op in f["ops"] if b <= c < e), key=lambda x: x[0])
        got_ops = [(c, tuple(op)) for c, op in t.ops]
        if got_ops != exp:
            kk = next((j for j in range(min(len(got_ops), len(exp))) if got_ops[j] != exp[j]),
                      min(len(got_ops), len(exp)))
            raise Fail(f"OP: BOOT tape {n}: {len(got_ops)} HOST_OPs on the tape, {len(exp)} issued by the host frames; "
                       f"first difference #{kk}: tape {got_ops[kk] if kk < len(got_ops) else None}, frames "
                       f"{exp[kk] if kk < len(exp) else None}")
        tags = [(f["mosi"][1] << 8) | f["mosi"][2] for f in frames
                if f["cmd"] == 0x07 and f["accepted"] and len(f["mosi"]) == 3 and f["ap"] is not None
                and b <= f["ap"] < e]
        if [x for _, x in t.marks] != tags:
            raise Fail(f"MARK: BOOT tape {n}: tags {[x for _, x in t.marks]}, the MARK frames give {tags}")
        # MISR from the chip's Q, m(b) taken as 0 (tape §6.3)
        mm, cps = 0, {cp[0]: cp[4] for cp in t.cps}
        for c in range(t.e):
            nn = b + c
            q = xcheck.q_of(pins.uo[nn], pins.uioo[nn], pins.uioe[nn], [probe[o][nn] for o in OSEL_NAMES],
                            [probe[p][nn] for p in PC_NAMES])
            mm = enc.misr_step(mm, q)
            if c in cps and cps[c] != mm:
                raise Fail(f"MISR BOOT tape {n}: checkpoint of cycle {c}: tape 0x{cps[c]:08X}, chip Q gives 0x{mm:08X}")
        if t.forced != mm:
            raise Fail(f"MISR BOOT tape {n}: forced checkpoint: tape 0x{t.forced:08X}, chip Q gives m(e) 0x{mm:08X}")
        nz = sum(1 for cp in t.cps if cp[4]) + (1 if t.forced else 0)
        info.append(f"boot{n}={got}:{len(ws)}w,b={b},misr_nonzero={nz}")


def check(a):
    rundir = a.run
    facts = F.build(rundir)
    spec = facts["spec"]
    tag = spec.get("name", "?")
    end = spec.get("end", "RECCLOSE")
    info = [f"ending={end}"]
    if facts.get("driver_error"):
        raise Fail(f"driver: {facts['driver_error'][:200]}")
    pins = capture.read_pins(F.find(rundir, "pins.txt"))
    ch, ks, _ = capture.read_probe(F.find(rundir, "probe.txt"))
    n = pins.n
    probe = {k: capture.expand(v, n) for k, v in ch.items()}
    ctx = gcheck.Ctx(facts)
    pframes, err = content.pin_frames(pins, content.host_rule(spec)[0])
    if err:
        raise Fail(f"frames: {err}")
    segs = facts["segments"]
    if not segs:
        raise Fail("R: no rst_n release in the pin log")
    # the per-segment deframed words (facts.json's trace_words carry no segment: deframe again)
    tw, errs, _cut = F.deframe(pins.uo, segs, ctx, spec["frame_pads"], spec["trace_pads"], n)
    per = [[w["w"] for w in tw if w["seg"] == si] for si in range(len(segs))]
    if a.words:
        allw = read_words(a.words)
        info.append(f"words={os.path.basename(a.words)}")
        new, pos = [], 0
        live = [si for si in range(len(segs)) if per[si]]
        for si in range(len(segs)):
            if si == (live[-1] if live else len(segs) - 1):
                new.append(allw[pos:])
                pos = len(allw)
            elif si in live:
                new.append(allw[pos:pos + len(per[si])])
                pos += len(per[si])
            else:
                new.append([])
        per = new
    elif errs:
        raise Fail(f"J1 deframe: {len(errs)} errors, first: {errs[0]}")
    live = [si for si in range(len(segs)) if per[si]]
    if not live:
        raise Fail("J1: no STREAM word on the trace port")
    if end == "TRUNCATED" and len(live) < 2:
        raise Fail(f"end: the spec wants a truncated tape and a later one; {len(live)} reset segment(s) hold words")
    # R from the K lines, per segment
    for si, (r, R, se) in enumerate(segs):
        bad = [(c, x) for c, x in ks if R <= c < se and x >= 0 and x != c - R]
        if bad:
            raise Fail(f"R: segment {si}: chip_cycle {bad[0][1]} in sim cycle {bad[0][0]}, R = {R}")
        for c in range(R + 2, se):
            vp = vpins(pins, c - 2)
            if probe["v"][c] != vp:
                raise Fail(f"V: chip_sync2 0x{probe['v'][c]:04X} in sim cycle {c}, pins of cycle {c - 2} give 0x{vp:04X}")
            if probe["m"][c] < 0 or probe["m"][c] & ~vp:
                raise Fail(f"M: chip_m 0x{probe['m'][c]:04X} not a subset of V 0x{vp:04X} in sim cycle {c}")
    for si in live:
        r, R, se = segs[si]
        last = si == live[-1]
        ws = per[si]
        try:
            tapes = tapedec.decode(ws)
        except tapedec.TapeError as e:
            raise Fail(f"J2 segment {si}: {e}")
        if len(tapes) != 1:
            raise Fail(f"J2 segment {si}: {len(tapes)} tapes in one reset segment")
        t = tapes[0]
        if t.kind != "STREAM":
            raise Fail(f"J2 segment {si}: a {t.kind} tape on the trace port")
        ids, _ = content.read_answer([f for f in pframes if r <= f["first"] < se], 0x38, 2)
        if ids is None or t.design_id != ((ids[0] << 16) | ids[1]):
            raise Fail(f"ID segment {si}: RESET design ID {t.design_id}, the segment's READ 0x38/0x39 gives {ids}")
        # `end` TRUNCATED: the earlier tapes are truncated by the reset and the last one closes normally (row 22)
        want = ("RECCLOSE" if end == "TRUNCATED" else end) if last else "TRUNCATED"
        got = "TRUNCATED" if t.e is None else ("OVERFLOW" if t.overflow is not None else "RECCLOSE")
        if got != want:
            raise Fail(f"end: segment {si} tape ends {got}, the spec wants {want}")
        if want == "OVERFLOW" and (t.reason != 1 or t.e != t.overflow):
            raise Fail(f"end: OVERFLOW tape with TAPE_END reason {t.reason}, e {t.e}, c_o {t.overflow}")
        if t.e is not None and R + t.e > se:
            raise Fail(f"e: TAPE_END cycle e = {t.e} is sim {R + t.e}, beyond the segment's end {se}")
        if want == "RECCLOSE" and R + t.e not in close_aps(facts["frames"]):
            raise Fail(f"e: TAPE_END cycle e = sim {R + t.e} is not the action point of an accepted RECCLOSE frame "
                       f"(tape §8.3; nearest {near(close_aps(facts['frames']), R + t.e)})")
        if want == "OVERFLOW":
            st = facts["reads"].get("rec_stat_end")
            v = st[0] if isinstance(st, list) and st else st
            if v is not None and (v & 0x7) != 0x6:
                raise Fail(f"REC_STAT after the OVERFLOW 0x{v:04X}: STATE 2 with OVF 1 wanted (isa A.9 0x42)")
            info.append(f"c_o={t.overflow}")
        if want == "TRUNCATED":
            info.append(f"after={len(ws)}words")
        # M from the tape against the chip, over the cycles the tape covers
        cover = t.e if t.e is not None else min(se - R, (t.recs[-1][1] or 0) + 1 if t.recs else 1)
        for c in range(cover):
            mt = tapedec.m_at(t, c)
            if probe["m"][R + c] != mt:
                raise Fail(f"M: segment {si}: tape M({c}) = 0x{mt:04X}, chip_m in sim cycle {R + c} = "
                           f"0x{probe['m'][R + c]:04X}")
        # X1 (with the chain for OVERFLOW)
        hi = se if t.e is None or want == "OVERFLOW" else R + t.e
        ops = {}
        for f in pframes:
            for c, op in f["ops"]:
                if R <= c < hi:
                    ops[c - R] = tuple(op)
        rows = []
        for c in range(hi - R):
            nn = R + c
            q = xcheck.q_of(pins.uo[nn], pins.uioo[nn], pins.uioe[nn], [probe[o][nn] for o in OSEL_NAMES],
                            [probe[p][nn] for p in PC_NAMES])
            rows.append(enc.Row(probe["m"][nn], probe["m"][nn], ops.get(c), q))
        pairs, marks, pst = host_events(facts["frames"], ctx, R, R, hi)
        chain = None
        if want == "OVERFLOW":
            f0 = gcheck.fields0(ctx.cfg_at(se - 1)[0])
            W, K = f0["W"], f0["k"]
            if not W:
                raise Fail("X1chain: TRACE_W 3 in effect at the end of the segment")
            on = trace_on(ctx, pframes, R, R, se, W)
            chain = enc.Chain(W, K, 512, None if on is None else on - R)
            info.append(f"chain=W{W}k{K},trace_on={'none' if on is None else on}")
        try:
            xr = enc.encode(rows, t.design_id,
                            close=None if want in ("OVERFLOW", "TRUNCATED") else t.e, chain=chain, pairs=pairs,
                            marks=marks, pstream=pst)
        except enc.EncodeError as e:
            raise Fail(f"X1: encode.py refused the chip's trace (segment {si}): {e}")
        xw = xr.words
        if want == "TRUNCATED":
            body = xw[:len(xw) - 5]                      # without forced CHECKPOINT (3) and TAPE_END (2)
            if len(ws) > len(body) or ws != body[:len(ws)]:
                eqv, msg = xcheck.compare(ws, body[:len(ws)], t)
                raise Fail(f"X1 segment {si}: the truncated tape is not a prefix of X1's words: {msg}")
        else:
            eqv, msg = xcheck.compare(ws, xw, t)
            if not eqv:
                lab = "X1chain" if chain is not None else "X1"
                raise Fail(f"{lab} first difference {msg} (segment {si})")
        # MISR from the chip's Q
        if t.e is not None:
            mm, cps = 0, {cp[0]: cp[4] for cp in t.cps}
            for c in range(t.e):
                mm = enc.misr_step(mm, rows[c].q)
                if c in cps and cps[c] != mm:
                    raise Fail(f"MISR segment {si}: checkpoint of cycle {c}: tape 0x{cps[c]:08X}, chip Q gives "
                               f"0x{mm:08X}")
            if t.forced != mm:
                raise Fail(f"MISR segment {si}: forced checkpoint: tape 0x{t.forced:08X}, chip Q gives m(e) 0x{mm:08X}")
        info.append(f"seg{si}={got}:{len(ws)}w")
    if spec.get("mode") == "BOOT":
        boot_check(a, facts, ctx, spec, pins, probe, pframes, info)
    return tag, info


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--words")
    ap.add_argument("--boot-words")
    ap.add_argument("--ditto")
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        return 2
    if not os.path.isfile(os.path.join(a.run, "spec.json")) or (a.words and not os.path.isfile(a.words)) \
            or (a.boot_words and not os.path.isfile(a.boot_words)):
        print(f"RECVERDICT USAGE: no spec.json in {a.run} or no words file", file=sys.stderr)
        return 2
    tag = "?"
    try:
        with open(os.path.join(a.run, "spec.json")) as f:
            tag = json.load(f).get("name", "?")
        tag, info = check(a)
    except Fail as e:
        print(f"RECVERDICT FAIL {tag}: {e}")
        return 1
    except (OSError, ValueError, KeyError, IndexError, TypeError) as e:
        print(f"RECVERDICT FAIL {tag}: run folder not readable ({type(e).__name__}: {e})")
        return 1
    print(f"RECVERDICT PASS {tag}: G5 variant; {' '.join(info)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

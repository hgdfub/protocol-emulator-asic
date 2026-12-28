#!/usr/bin/env python3
"""G-checks of W9-S12 cut C (role 乙, producer): docs/plans/w9/s12/G-CHECKS.md §1-§10 on one facts.json (§12).

  gcheck.py G FACTS.json      G = G1 G2 G3 G4 G6 G7 G8 G9 G10a G10b G10c: prints 'GCHK <G> PASS|FAIL|NA <tag>: ...'
  gcheck.py all FACTS.json    every check the spec's `gchecks` names (G5 excluded: vvariant.py); NA there prints FAIL
Exit 0 PASS or NA, 1 FAIL, 2 usage (unknown check, unreadable facts, a key the check needs is missing).
Standard library only. Expected values come from the spec lines G-CHECKS.md names, never from a run."""
import bisect
import json
import sys

RESET_CFG0, RESET_CFG1 = 0x0F14, 0x0000          # isa A.10.3
ACK_RECCFG, ACK_MARK, ACK_ARM, ACK_RDBOOT, ACK_READ = 0xFA, 0xF8, 0xF9, 0xFC, 0xFD
T_CSS, D_SPI, DET = 8, 8, 2                      # isa A.2.2 schedule (test/rec/hostframes.py)


class Usage(Exception):
    pass


def need(f, *keys):
    for k in keys:
        if k not in f:
            raise Usage(f"facts lacks {k}")


def legal(cfg0, cfg1):
    if cfg0 >> 12 or (cfg0 >> 1) & 3 == 3 or cfg1 >> 9:
        return False
    if cfg1 & 1:
        a, b = (cfg1 >> 1) & 15, (cfg1 >> 5) & 15
        return a <= 12 and b <= 12 and a != b
    return True


def pair_of(cfg1):
    return (1, (cfg1 >> 1) & 15, (cfg1 >> 5) & 15) if cfg1 & 1 else (0, 0, 0)


def fields0(cfg0):
    return {"en": cfg0 & 1, "W": {0: 1, 1: 2, 2: 4}.get((cfg0 >> 1) & 3), "k": (cfg0 >> 3) & 7,
            "ps": ((cfg0 >> 6) & 7) + 8, "pb": ((cfg0 >> 9) & 7) + 8}


def words_from(miso, first, n):
    return [(miso[first + 2 * j] << 8) | miso[first + 2 * j + 1] for j in range(n)]


def at(changes, c, default=-1):
    """value of a change-only series [[cycle, value], ...] in cycle c."""
    i = bisect.bisect_right([x[0] for x in changes], c) - 1
    return changes[i][1] if i >= 0 else default


class Ctx:
    def __init__(self, f):
        self.f = f
        need(f, "spec")
        self.spec = f["spec"]
        self.tag = self.spec.get("name", "?")
        self._cfg = None

    # ------------------------------------------------------------------ record control in effect (G-CHECKS §0)
    def segments(self):
        need(self.f, "segments")
        return self.f["segments"]

    def seg_of(self, c):
        k = None
        for i, s in enumerate(self.segments()):
            if s[0] <= c:
                k = i
        return k

    def reccfgs(self):
        """[(ap, cfg0, cfg1, segment)] of the accepted, legal RECCFG frames, in frame order."""
        if self._cfg is None:
            need(self.f, "frames")
            out = []
            for fr in self.f["frames"]:
                m, s = fr["mosi"], fr["miso"]
                if m and m[0] == 0x05 and len(m) >= 5 and len(s) > 1 and s[1] == ACK_RECCFG and fr.get("ap") is not None:
                    c0, c1 = (m[1] << 8) | m[2], (m[3] << 8) | m[4]
                    if legal(c0, c1):
                        out.append((fr["ap"], c0, c1, self.seg_of(fr["ap"])))
            self._cfg = out
        return self._cfg

    def cfg_at(self, c):
        """(cfg0, cfg1) in effect in cycle c: the last accepted legal RECCFG of c's segment with AP + 1 <= c."""
        sg = self.seg_of(c)
        cur = (RESET_CFG0, RESET_CFG1)
        for ap, c0, c1, s in self.reccfgs():
            if s == sg and ap + 1 <= c:
                cur = (c0, c1)
        return cur

    # ------------------------------------------------------------------ tapes
    def tapes(self):
        need(self.f, "tapes")
        return self.f["tapes"]

    @staticmethod
    def interval(t):
        o = t["origin"]
        if t.get("end") == "TRUNCATED" or t.get("e") is None:
            sims = [r["sim"] for r in t["records"] if r.get("sim") is not None]
            return o, (max(sims) + 1 if sims else o)
        return o, o + t["e"]

    @staticmethod
    def recs(t, name):
        return [r for r in t["records"] if r["rec"] == name]


def line(g, v, tag, msg):
    return v, f"GCHK {g} {v} {tag}: {msg}"


def first_diff(got, exp):
    k = next((i for i in range(min(len(got), len(exp))) if got[i] != exp[i]), min(len(got), len(exp)))
    return k, (exp[k] if k < len(exp) else None), (got[k] if k < len(got) else None)


# ---------------------------------------------------------------------------------------------------- G1
def g1(x):
    applicable, total = False, 0
    for ti, t in enumerate(x.tapes()):
        lo, hi = x.interval(t)
        tseg = x.seg_of(t["origin"])
        exp, prev_seg, prev = [], None, None
        for ap, c0, c1, sg in x.reccfgs():
            if sg != prev_seg:
                prev_seg, prev = sg, pair_of(RESET_CFG1)
            new = pair_of(c1)
            if sg == tseg and lo <= ap < hi:
                applicable = True
                if ap == lo:
                    return line("G1", "FAIL", x.tag, f"ambiguous: RECCFG action point {ap} is tape {ti}'s origin")
                if new != prev:
                    exp.append((ap, new))
            prev = new
        got = [(r["sim"], (r["fields"]["pen"], r["fields"]["a"], r["fields"]["b"])) for r in x.recs(t, "PAIR")]
        applicable = applicable or bool(got)
        if got != exp:
            k, e_, g_ = first_diff(got, exp)
            return line("G1", "FAIL", x.tag, f"tape {ti} ({t['kind']}): {len(got)} PAIR records, {len(exp)} expected "
                                             f"from the RECCFG frames; first difference #{k}: expected (cycle, (PEN, a, "
                                             f"b)) {e_}, tape {g_}")
        total += len(got)
    if not applicable:
        return line("G1", "NA", x.tag, "no accepted RECCFG inside a recording interval and no PAIR record")
    return line("G1", "PASS", x.tag, f"{total} PAIR records as the RECCFG frames give")


# ---------------------------------------------------------------------------------------------------- G2
def g2(x):
    need(x.f, "frames")
    marks = [fr for fr in x.f["frames"] if fr["mosi"] and fr["mosi"][0] == 0x07 and len(fr["mosi"]) >= 3
             and len(fr["miso"]) > 1 and fr["miso"][1] == ACK_MARK and fr.get("ap") is not None]
    total, any_rec = 0, False
    for ti, t in enumerate(x.tapes()):
        lo, hi = x.interval(t)
        co = t["origin"] + t["c_o"] if t.get("c_o") is not None else None
        exp = []
        for fr in marks:
            ap = fr["ap"]
            if co is not None and ap == co:
                return line("G2", "FAIL", x.tag, f"ambiguous: MARK action point {ap} = c_o of tape {ti}")
            if x.seg_of(ap) == x.seg_of(t["origin"]) and lo <= ap < hi:
                exp.append((ap, (fr["mosi"][1] << 8) | fr["mosi"][2]))
        got = [(r["sim"], r["fields"]["tag"]) for r in x.recs(t, "MARK")]
        any_rec = any_rec or bool(got)
        if got != exp:
            k, e_, g_ = first_diff(got, exp)
            return line("G2", "FAIL", x.tag, f"tape {ti} ({t['kind']}): {len(got)} MARK records, {len(exp)} expected; "
                                             f"first difference #{k}: expected (cycle, tag) {e_}, tape {g_}")
        total += len(got)
    if not marks and not any_rec:
        return line("G2", "NA", x.tag, "no MARK accepted at byte 0 and no MARK record")
    return line("G2", "PASS", x.tag, f"{total} MARK records at their action points ({len(marks)} MARK frames accepted "
                                     "at byte 0)")


# ---------------------------------------------------------------------------------------------------- G3
def g3(x):
    n, changes = 0, []
    aps = {ap for ap, _, _, _ in x.reccfgs()}
    for ti, t in enumerate(x.tapes()):
        key = "ps" if t["kind"] == "STREAM" else "pb"
        prev_next = None
        for i, r in enumerate(x.recs(t, "CHECKPOINT")):
            c = r["sim"]
            if c in aps:
                return line("G3", "FAIL", x.tag, f"ambiguous: a RECCFG action point = the checkpoint cycle {c}")
            want_next = fields0(x.cfg_at(c)[0])[key]
            want_this = fields0(x.cfg_at(t["origin"])[0])[key] if i == 0 else prev_next
            pt, pn = r["fields"]["p_this"], r["fields"]["p_next"]
            if pt != want_this:
                return line("G3", "FAIL", x.tag, f"tape {ti} checkpoint at {c}: P_this {pt}, expected {want_this} ("
                                                 + ("the value in effect at the origin" if i == 0 else
                                                    "the previous checkpoint's P_next") + ")")
            if pn != want_next:
                return line("G3", "FAIL", x.tag, f"tape {ti} checkpoint at {c}: P_next {pn}, expected {want_next} (in "
                                                 f"effect in cycle {c} from the RECCFG frames)")
            if pn != pt:
                changes.append(c)
            prev_next = pn
            n += 1
    if n == 0:
        return line("G3", "NA", x.tag, "no scheduled checkpoint")
    return line("G3", "PASS", x.tag, f"{n} checkpoints, P_next as the RECCFG frames give (changes at {changes})")


# ---------------------------------------------------------------------------------------------------- G4
def g4(x):
    need(x.f, "trace_words", "deframe_errors")
    if x.f["deframe_errors"]:
        e = x.f["deframe_errors"]
        return line("G4", "FAIL", x.tag, f"{len(e)} deframe errors, first: {e[0]}")
    ws = x.f["trace_words"]
    if not ws:
        return line("G4", "NA", x.tag, "no trace word")
    sets, last = [], None
    for i, w in enumerate(ws):
        s, W, k = w["s"], w["W"], w["k"]
        if W not in (1, 2, 4) or not 0 <= k <= 7:
            return line("G4", "FAIL", x.tag, f"word {i} at {s}: setting W {W} k {k}")
        allowed = set()
        for c in (s, s - 2):
            f0 = fields0(x.cfg_at(c)[0])
            if f0["en"]:
                allowed.add((f0["W"], f0["k"]))
        if not allowed:                                      # G-CHECKS §4: no word starts while TRACE_EN = 0
            return line("G4", "FAIL", x.tag, f"word {i} at cycle {s}: starts while TRACE_EN = 0 is in effect "
                                             f"(cycles {s - 2} and {s}; a word may start only if TRACE_EN = 1 by "
                                             f"the old setting for s <= AP or the new one for s >= AP + 3)")
        if (W, k) not in allowed:
            return line("G4", "FAIL", x.tag, f"word {i} at cycle {s}: deframed with W {W} k {k}; the RECCFG frames allow "
                                             f"{sorted(allowed)} (old for s <= AP, new for s >= AP + 3)")
        if last is not None and s < last:
            return line("G4", "FAIL", x.tag, f"word {i} at cycle {s} starts inside the previous word (until {last - 1})")
        last = s + ((16 // W) << k)
        if not sets or sets[-1][1:] != (W, k):
            sets.append((s, W, k))
    return line("G4", "PASS", x.tag, f"{len(ws)} words, settings (first cycle, W, k) {sets}")


# ---------------------------------------------------------------------------------------------------- G6
def g6(x):
    need(x.f, "trace_words", "osel")
    ws = x.f["trace_words"]
    if not ws:
        return line("G6", "NA", x.tag, "no trace word")
    osel = x.f["osel"]

    def closed(t):
        f0 = fields0(x.cfg_at(t)[0])
        if not f0["en"]:
            return "TRACE_EN 0"
        sel = at(osel, t, None)
        if sel is None:
            return "no select"
        have = {v for v in sel if isinstance(v, int) and v >= 0}
        miss = [n for n, code in [("FRAME", 15)] + [(f"TRACE[{m}]", 16 + m) for m in range(f0["W"] or 4)]
                if code not in have]
        return f"{', '.join(miss)} on no pad" if miss else None

    for i, w in enumerate(ws):
        s = w["s"]
        why = [closed(t) for t in (s - 2, s - 1, s)]
        if all(why):
            return line("G6", "FAIL", x.tag, f"word {i} started at cycle {s} while the interlock was closed in "
                                             f"{s - 2}..{s} ({why[-1]})")
    pts = sorted({0} | {ap + 1 for ap, _, _, _ in x.reccfgs()} | {c for c, _ in osel} | {s[0] for s in x.segments()})
    n_end = x.f.get("n", pts[-1] + 1)
    ncl, first, lastc = 0, None, None
    for j, p in enumerate(pts):
        q = pts[j + 1] if j + 1 < len(pts) else n_end
        if q > p and closed(p):
            ncl += q - p
            first = p if first is None else first
            lastc = q - 1
    return line("G6", "PASS", x.tag, f"{len(ws)} words, none started while closed; closed {ncl} cycles "
                                     f"({first}..{lastc})")


# ---------------------------------------------------------------------------------------------------- G7
def g7(x):
    if x.spec.get("cl") is not True:
        return line("G7", "NA", x.tag, "the spec does not declare a (CL) run")
    need(x.f, "q")
    q = x.f["q"]
    peak, peak_c, n = -1, None, 0
    for ti, t in enumerate(x.tapes()):
        lo, hi = x.interval(t)
        n += 1
        hosts = sorted(r["sim"] for r in t["records"] if r["rec"] in ("HOST_OP", "MARK", "PAIR"))
        for a, b in zip(hosts, hosts[1:]):
            if b - a < 4:
                return line("G7", "FAIL", x.tag, f"not a (CL) run: host records in {a} and {b}, less than 4 cycles apart")
        for i in range(len(hosts) - 2):
            if hosts[i + 2] - hosts[i] < 64:
                return line("G7", "FAIL", x.tag, f"not a (CL) run: 3 host records in {hosts[i]}..{hosts[i + 2]}, "
                                                 "within 64 cycles")
        pw = sorted((r["sim"], 1 if r["rec"] == "SHORT_PIN" else 2) for r in t["records"]
                    if r["rec"] in ("SHORT_PIN", "LONG_PIN") and r["cycle"] != 0)
        for i, (c, _) in enumerate(pw):
            tot = sum(w for cc, w in pw[i:] if cc < c + 8)
            if tot > 4:
                return line("G7", "FAIL", x.tag, f"not a (CL) run: {tot} pin words in cycles {c}..{c + 7}")
        for c in [lo] + [c for c, _ in q if lo < c < hi]:
            v = at(q, c)
            if v < 0:
                return line("G7", "FAIL", x.tag, f"rec_q is X in cycle {c}")
            if v > peak:
                peak, peak_c = v, c
    if n == 0:
        return line("G7", "NA", x.tag, "no tape")
    if peak > 11:
        return line("G7", "FAIL", x.tag, f"q={peak} > 11 at cycle {peak_c} (tape §9.2 (CL): peak 11 of 12)")
    return line("G7", "PASS", x.tag, f"peak q={peak} at cycle {peak_c}")


# ---------------------------------------------------------------------------------------------------- G8
def g8(x):
    bg = x.spec.get("bg") or {}
    exp = []
    for s in x.spec.get("steps", []):
        nm = s.get("name", "") if s.get("op") == "mark_cycle" else ""
        if nm.startswith("bg:"):
            evs = [e for e in bg.get(nm[3:], []) if e[1] == "ena"]
            if evs:
                need(x.f, "cycle_marks")
                if nm not in x.f["cycle_marks"]:
                    return line("G8", "FAIL", x.tag, f"no cycle mark {nm}: the schedule did not start")
                base = x.f["cycle_marks"][nm]
                exp += [(base + e[0], e[3]) for e in evs]
    if not exp:
        return line("G8", "NA", x.tag, "no ena event in the spec")
    need(x.f, "ena_changes")
    exp.sort()
    got = [tuple(e) for e in x.f["ena_changes"]]
    if got != exp:
        k, e_, g_ = first_diff(got, exp)
        return line("G8", "FAIL", x.tag, f"{len(got)} ena changes logged, {len(exp)} scheduled; first difference #{k}: "
                                         f"scheduled {e_}, logged {g_}")
    return line("G8", "PASS", x.tag, f"{len(got)} ena changes logged, cycles {got[0][0]}..{got[-1][0]}")


# ---------------------------------------------------------------------------------------------------- G9
def g9(x):
    intents = x.spec.get("intents") or []
    if not intents:
        return line("G9", "NA", x.tag, "no intent")

    def point(p):
        if p.startswith("ap:"):
            need(x.f, "marks", "frames")
            i = x.f["marks"].get(p[3:])
            return None if i is None else x.f["frames"][i].get("ap")
        if p.startswith("cyc:"):
            need(x.f, "cycle_marks")
            return x.f["cycle_marks"].get(p[4:])
        if p == "co":
            t = next((t for t in x.tapes() if t.get("c_o") is not None), None)
            return None if t is None else t["origin"] + t["c_o"]
        if p.startswith("b") and p[1:].isdigit():
            bt = [t for t in x.tapes() if t["kind"] == "BOOT"]
            i = int(p[1:])
            return bt[i]["origin"] if i < len(bt) else None
        raise Usage(f"unknown point {p!r}")

    for it in intents:
        kind, what = it.get("kind"), it.get("what", "?")
        if kind not in ("pin_at", "cp_at", "residue", "gap", "beat"):
            raise Usage(f"unknown intent kind {kind!r}")
        names = [it[k] for k in ("at", "from", "to") if k in it]
        pts = [point(p) for p in names]
        if any(p is None for p in pts):
            return line("G9", "FAIL", x.tag, f"intent '{what}' missed: a point is not in the run ({names})")
        if kind == "pin_at":
            c = pts[0]
            pins = [r["sim"] for t in x.tapes() for r in t["records"]
                    if r["rec"] in ("SHORT_PIN", "LONG_PIN") and r["cycle"] != 0]
            if c not in pins:
                near = sorted(pins, key=lambda s: abs(s - c))[:1]
                return line("G9", "FAIL", x.tag, f"intent '{what}' missed: no pin record at {c} (nearest {near})")
        elif kind == "cp_at":
            c = pts[0]
            if not any(r["rec"] == "CHECKPOINT" and r["sim"] == c for t in x.tapes() for r in t["records"]):
                return line("G9", "FAIL", x.tag, f"intent '{what}' missed: no scheduled checkpoint at {c}")
        elif kind == "residue":
            c = pts[0]
            v = (c - x.segments()[x.seg_of(c)][1]) % it["mod"]
            if v != it["r"]:
                return line("G9", "FAIL", x.tag, f"intent '{what}' missed: CNT({c}) mod {it['mod']} = {v}, "
                                                 f"wanted {it['r']}")
        elif kind == "gap":
            if pts[1] - pts[0] != it["n"]:
                return line("G9", "FAIL", x.tag, f"intent '{what}' missed: gap {pts[1] - pts[0]}, wanted {it['n']}")
        else:
            need(x.f, "trace_words")
            c = pts[0]
            w = next((w for w in x.f["trace_words"] if w["s"] <= c < w["s"] + ((16 // w["W"]) << w["k"])), None)
            j = None if w is None else (c - w["s"]) >> w["k"]
            if j != it["j"]:
                return line("G9", "FAIL", x.tag, f"intent '{what}' missed: cycle {c} is in beat {j}, wanted {it['j']}")
    return line("G9", "PASS", x.tag, f"{len(intents)} intents met")


# ---------------------------------------------------------------------------------------------------- G10
def g10a(x):
    bt = [t for t in x.tapes() if t["kind"] == "BOOT"]
    if not bt:
        return line("G10a", "NA", x.tag, "no BOOT tape")
    for t in bt:
        arm = x.recs(t, "ARM")
        if not arm:
            return line("G10a", "FAIL", x.tag, f"BOOT tape at {t['origin']} has no ARM record")
        f_ = arm[0]["fields"]
        got = (f_["pen"], f_["a"], f_["b"])
        want = pair_of(x.cfg_at(t["origin"])[1])
        if got != want:
            return line("G10a", "FAIL", x.tag, f"ARM pair {got}, expected {want} (in effect at b = {t['origin']})")
    return line("G10a", "PASS", x.tag, f"{len(bt)} ARM records with the pair in effect at b")


def _arm_epoch(frames, i):
    return sum(1 for fr in frames[:i] if fr["mosi"] and fr["mosi"][0] == 0x06 and len(fr["miso"]) > 1
               and fr["miso"][1] == ACK_ARM)


def g10b(x):
    need(x.f, "frames")
    fr = x.f["frames"]
    acc = [i for i, f in enumerate(fr) if f["mosi"] and f["mosi"][0] == 0x03 and len(f["mosi"]) >= 4
           and len(f["miso"]) > 1 and f["miso"][1] == ACK_RDBOOT]
    if not acc:
        return line("G10b", "NA", x.tag, "no accepted RDBOOT frame")
    for i in acc:
        f = fr[i]
        A = (f["mosi"][1] << 8) | f["mosi"][2]
        N = (len(f["miso"]) - 4) // 2
        got = words_from(f["miso"], 4, N)
        wc = None
        for g in fr[:i]:
            if g["mosi"][:2] == [0x02, 0x43] and len(g["miso"]) >= 5 and g["miso"][1] == ACK_READ:
                wc = words_from(g["miso"], 3, 1)[0]
        if wc is None:
            return line("G10b", "FAIL", x.tag, f"RDBOOT frame {i}: no READ 0x43 (REC_WCNT) before it")
        ep = _arm_epoch(fr, i)
        full = [j for j in acc if _arm_epoch(fr, j) == ep and fr[j]["mosi"][1] == 0 and fr[j]["mosi"][2] == 0
                and (len(fr[j]["miso"]) - 4) // 2 >= wc]
        if not full:
            return line("G10b", "FAIL", x.tag, f"RDBOOT frame {i} A=0x{A:04X}: no full read from address 0 in the same "
                                               "ARM epoch to compare with")
        sram = words_from(fr[full[-1]]["miso"], 4, wc)
        exp = [sram[A + j] if A + j < wc else 0 for j in range(N)]
        if got != exp:
            k = next(j for j in range(N) if got[j] != exp[j])
            return line("G10b", "FAIL", x.tag, f"RDBOOT A=0x{A:04X} n={N}: word {k} (address 0x{A + k:X}) is "
                                               f"0x{got[k]:04X}, expected 0x{exp[k]:04X} (REC_WCNT {wc})")
    return line("G10b", "PASS", x.tag, f"{len(acc)} accepted RDBOOT frames as the SRAM words and REC_WCNT give")


def g10c(x):
    need(x.f, "frames", "state")
    fr = x.f["frames"]
    rd = [i for i, f in enumerate(fr) if f["mosi"] and f["mosi"][0] == 0x03]
    if not rd:
        return line("G10c", "NA", x.tag, "no RDBOOT frame")
    nref = 0
    for i in rd:
        f = fr[i]
        d0 = f["first"] + T_CSS + D_SPI * 7 + DET
        st = at(x.f["state"], d0)
        b1 = f["miso"][1] if len(f["miso"]) > 1 else None
        if b1 == 0x00:
            nref += 1
            if any(f["miso"][1:]):
                k = next(j for j in range(1, len(f["miso"])) if f["miso"][j])
                return line("G10c", "FAIL", x.tag, f"refused RDBOOT frame {i}: MISO byte {k} is 0x{f['miso'][k]:02X}, "
                                                   "0x00 to the end expected")
            if 0 < i < len(fr) - 1:
                a, b = fr[i - 1], fr[i + 1]
                if all(g["mosi"][:2] == [0x02, 0x40] and len(g["miso"]) >= 5 and g["miso"][1] == ACK_READ
                       for g in (a, b)):
                    va, vb = words_from(a["miso"], 3, 1)[0], words_from(b["miso"], 3, 1)[0]
                    if va != vb:
                        return line("G10c", "FAIL", x.tag, f"refused RDBOOT frame {i}: HIF_ERR 0x{va:04X} before, "
                                                           f"0x{vb:04X} after (a refused RDBOOT sets no bit)")
        elif b1 == ACK_RDBOOT:
            if st != 3:
                return line("G10c", "FAIL", x.tag, f"RDBOOT frame {i} accepted with REC_STAT.STATE {st} at byte 0 "
                                                   f"(cycle {d0}); only state 3 accepts")
        else:
            return line("G10c", "FAIL", x.tag, f"RDBOOT frame {i}: MISO byte 1 {b1}, neither ACK 0xFC nor 0x00")
    return line("G10c", "PASS", x.tag, f"{nref} refused RDBOOT frames, {len(rd) - nref} accepted in state 3")


CHECKS = {"G1": g1, "G2": g2, "G3": g3, "G4": g4, "G6": g6, "G7": g7, "G8": g8, "G9": g9, "G10a": g10a,
          "G10b": g10b, "G10c": g10c}


def main(argv):
    if len(argv) != 2 or (argv[0] not in CHECKS and argv[0] != "all"):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    f = None
    try:
        with open(argv[1]) as fh:
            f = json.load(fh)
        if not isinstance(f, dict):
            raise ValueError("not a JSON object")
        x = Ctx(f)
        if argv[0] != "all":
            v, ln = CHECKS[argv[0]](x)
            print(ln)
            return 1 if v == "FAIL" else 0
        names = [g for g in x.spec.get("gchecks", []) if g != "G5"]
        bad = [g for g in names if g not in CHECKS]
        if bad:
            raise Usage(f"spec gchecks names unknown checks {bad}")
        if not names:
            print(f"GCHK all NA {x.tag}: the spec names no G-check")
            return 0
        rc = 0
        for g in names:
            v, ln = CHECKS[g](x)
            if v == "NA":
                ln = ln.replace(f"GCHK {g} NA ", f"GCHK {g} FAIL ", 1) + " (NA, but the spec names this check)"
                v = "FAIL"
            print(ln)
            rc = max(rc, 1 if v == "FAIL" else 0)
        return rc
    except Usage as e:
        print(f"GCHK {argv[0]} USAGE: {e}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as e:
        print(f"GCHK {argv[0]} USAGE: facts not readable: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    except (KeyError, TypeError, IndexError, AttributeError) as e:   # malformed facts: fail closed, no traceback
        tag = f.get("spec", {}).get("name", "?") if isinstance(f, dict) and isinstance(f.get("spec"), dict) else "?"
        print(f"GCHK {argv[0]} FAIL {tag}: malformed facts ({type(e).__name__}: {e})")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

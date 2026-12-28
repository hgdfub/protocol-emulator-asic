#!/usr/bin/env python3
"""Reach guards of W9-S12 cut C (role 乙): evaluates role 丁's REACH.txt (docs/plans/w9/s12d/reach/REACH.txt; its
header §1-§4 is the grammar and the field vocabulary, agreed by message 2026-12-17) on one facts.json (G-CHECKS §12).

  reach.py REACH.txt FACTS.json
Prints 'REACH <row> YES|NO|NONE <need>: <guard>' per applicable line (rows = the spec's `row`, plus row 15 for rows
1-14); for NO also ' first unmet: <term> (actual <x>)'. Exit 0 iff every applicable `must` line is YES (and there is
one); 1 otherwise; 2 on a usage error (unknown source or field, bad syntax, missing $spec key)."""
import bisect
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gcheck  # noqa: E402

S_REC = 512
CAP = {"STREAM": 12 + S_REC, "BOOT": S_REC}
RECLEN = {"SHORT_PIN": 1, "LONG_PIN": 2, "HOST_OP": 3, "MARK": 3, "PAIR": 2, "CHECKPOINT": 3, "RESET": 3, "ARM": 3}
BUNDLE_RECS = set(RECLEN)
REC_SOURCES = ("SHORT_PIN", "LONG_PIN", "HOST_OP", "CHECKPOINT", "FORCED_CP", "RESET", "ARM", "MARK", "OVERFLOW",
               "TAPE_END", "PAIR", "PIN")
REC_COMMON = {"rec", "cycle", "sim", "word", "tape", "kind", "gap", "bundle_words", "trace_en", "open", "q", "fifo",
              "state", "nwv", "wcnt", "code", "interval", "m", "type", "addr", "data", "misr", "p_this", "p_next",
              "seq", "design_id", "pen", "a", "b", "cnt_b", "tag", "reason"}
VOCAB = {s: set(REC_COMMON) for s in REC_SOURCES}
VOCAB["PIN"] |= {"dmask", "dbits", "dbit", "dpair", "pairsens"}
VOCAB["OVERFLOW"] |= {"at_cp"}
VOCAB["ARM"] |= {"win"}
VOCAB["TAPE_END"] |= {"would_refuse"}
VOCAB["BUNDLE"] = {"tape", "kind", "cycle", "sim", "words", "q", "fifo", "wcnt", "o", "r", "slack"}
VOCAB["TAPE"] = {"index", "kind", "origin", "end", "e", "c_o", "n_words", "n_pin", "n_cp", "win"}
VOCAB["FRAME"] = {"i", "cmd", "name", "first", "last", "ap", "accepted", "miso1", "nbytes", "d0", "at", "state",
                  "in_tape", "arms", "trace_en", "open", "beat", "cfg0", "cfg1", "en", "W", "k", "p_stream", "p_boot",
                  "pair_en", "pair_a", "pair_b", "legal", "chg_en", "chg_W", "chg_k", "chg_p_stream", "chg_p_boot",
                  "chg_cfg1", "chg_pair", "tag", "ra", "addr", "nwords", "last_addr", "beyond"}
for _s in ("Q", "FIFO", "STATE"):
    VOCAB[_s] = {"sim", "v", "in_tape", "since_b"}
VOCAB["ENA"] = {"sim", "v", "in_tape", "since_b", "in_frame"}

TERM = re.compile(r"^(count|max|min|distinct)\((\w+)(?:\[([^\]]*)\])?(?:\.(\w+))?\)\s*(!=|<=|>=|=|<|>)\s*(\S+)$")
COND = re.compile(r"^\s*(\w+)\s*(!=|<=|>=|=|<|>)\s*(\S+)\s*$")


class Usage(Exception):
    pass


class Series:
    def __init__(self, ch):
        self.c = [x[0] for x in ch]
        self.v = [x[1] for x in ch]

    def at(self, c, default=None):
        i = bisect.bisect_right(self.c, c) - 1
        return self.v[i] if i >= 0 else default


def pin_enc(dmask, gap, pair):
    """tape §5.4: ('S', code) or ('L',); pair = (pen, a, b); None for no change."""
    if dmask == 0:
        return None
    if bin(dmask).count("1") == 1 and gap <= 2047:
        return ("S", dmask.bit_length() - 1)
    if pair[0] and dmask == (1 << pair[1]) | (1 << pair[2]) and gap <= 2047:
        return ("S", 13)
    return ("L",)


class Model:
    def __init__(self, f):
        self.f = f
        self.x = gcheck.Ctx(f)
        self.spec = f["spec"]
        self.ser = {k: Series(f.get(k, [])) for k in ("q", "fifo", "state", "m", "nwv", "wcnt")}
        self.osel = f.get("osel", [])
        self.tapes = f.get("tapes", [])
        self.items = {}
        self.ivs = self.intervals()
        self._build()

    # -------------------------------------------------------------- helpers
    def open_at(self, c):
        f0 = gcheck.fields0(self.x.cfg_at(c)[0])
        if not f0["en"]:
            return 0, 0
        sel = gcheck.at(self.osel, c, None)
        have = {v for v in (sel or []) if isinstance(v, int) and v >= 0}
        need = {15} | {16 + m for m in range(f0["W"] or 4)}
        return 1, (1 if need <= have else 0)

    def intervals(self):
        """recording intervals; a truncated tape up to the end of its segment."""
        out = []
        segs = self.f.get("segments", [])
        for t in self.tapes:
            if t.get("origin") is None:
                continue
            if t.get("e") is not None:
                out.append((t["origin"], t["origin"] + t["e"]))
            else:
                sg = t.get("segment")
                hi = segs[sg][2] if sg is not None and sg < len(segs) else self.f.get("n", t["origin"])
                out.append((t["origin"], hi))
        return out

    def in_tape(self, c):
        return 1 if c is not None and any(lo <= c < hi for lo, hi in self.ivs) else 0

    def since_b(self, c):
        bs = [t["origin"] for t in self.tapes if t["kind"] == "BOOT" and t.get("origin") is not None
              and t["origin"] <= c]
        return c - max(bs) if bs else -1

    def r_at(self, sim, kind):
        if kind != "STREAM":
            return 0
        a, b = self.ser["nwv"].at(sim), self.ser["nwv"].at(sim + 1)
        return 1 if a == 0 and b == 1 else 0

    def occ(self, sim, kind):
        q = self.ser["q"].at(sim)
        other = self.ser["fifo"].at(sim) if kind == "STREAM" else self.ser["wcnt"].at(sim)
        if q is None or other is None or q < 0 or other < 0:
            return q, None
        return q, q + other

    # -------------------------------------------------------------- items
    def _build(self):
        recs = {s: [] for s in REC_SOURCES}
        bundles, tapes_items = [], []
        for ti, t in enumerate(self.tapes):
            kind, origin = t["kind"], t.get("origin")
            rs = t.get("records", [])
            cnt0, pair, m_dec, last_timed, next_cp, win = 0, (0, 0, 0), 0, None, None, -1
            bw = {}
            for r in rs:
                if r["rec"] in BUNDLE_RECS and r.get("cycle") is not None:
                    bw[r["cycle"]] = bw.get(r["cycle"], 0) + RECLEN[r["rec"]]
            pairs_in = {r["cycle"]: (r["fields"]["pen"], r["fields"]["a"], r["fields"]["b"]) for r in rs
                        if r["rec"] == "PAIR"}
            n_pin = n_cp = 0
            for idx, r in enumerate(rs):
                it = dict(r["fields"])
                it.update({"rec": r["rec"], "cycle": r.get("cycle"), "sim": r.get("sim"), "word": r.get("word"),
                           "tape": ti, "kind": kind})
                c, sim = r.get("cycle"), r.get("sim")
                if sim is not None:
                    it["trace_en"], it["open"] = self.open_at(sim)
                    for k in ("q", "fifo", "state", "nwv", "wcnt"):
                        it[k] = self.ser[k].at(sim)
                if r["rec"] in BUNDLE_RECS and c is not None:
                    it["bundle_words"] = bw.get(c)
                origin_rec = r["rec"] in ("RESET", "ARM") or (r["rec"] == "LONG_PIN" and c == 0)
                if r["rec"] == "RESET":
                    pair, cnt0, next_cp = (0, 0, 0), 0, 1 << 12
                elif r["rec"] == "ARM":
                    f_ = r["fields"]
                    pair = (f_["pen"], f_["a"], f_["b"]) if f_["pen"] else (0, 0, 0)
                    cnt0 = f_["cnt_b"]
                    P = 1 << gcheck.fields0(self.x.cfg_at(origin)[0])["pb"]
                    next_cp = 5 + ((-(cnt0 + 5)) % P)
                    win = next((k for k in range(5) if (cnt0 + k) % P == 0), -1)
                    it["win"] = win
                elif r["rec"] == "LONG_PIN" and c == 0:
                    m_dec = r["fields"]["m"]
                if not origin_rec and c is not None and r["rec"] != "FORCED_CP":
                    it["gap"] = r["fields"]["interval"] if "interval" in r["fields"] else \
                        (c - last_timed if last_timed is not None else None)
                if r["rec"] in ("SHORT_PIN", "LONG_PIN") and not origin_rec:
                    if r["rec"] == "SHORT_PIN":
                        code = r["fields"]["code"]
                        new_m = m_dec ^ (((1 << pair[1]) | (1 << pair[2])) if code == 13 else (1 << code))
                    else:
                        new_m = r["fields"]["m"]
                    d = new_m ^ m_dec
                    m_dec = new_m
                    pit = dict(it)
                    nb = bin(d).count("1")
                    pit.update({"dmask": d, "dbits": nb, "dbit": (d.bit_length() - 1) if nb == 1 else -1,
                                "pen": pair[0],
                                "dpair": (((d >> pair[1]) & 1) + ((d >> pair[2]) & 1)) if pair[0] else 0})
                    newp = pairs_in.get(c)
                    g = pit.get("gap") or 0
                    newp_eff = None if newp is None else (newp if newp[0] else (0, 0, 0))
                    pit["pairsens"] = 1 if newp_eff is not None and pin_enc(d, g, pair) != pin_enc(d, g, newp_eff) \
                        else 0
                    recs["PIN"].append(pit)
                    n_pin += 1
                if r["rec"] == "CHECKPOINT":
                    n_cp += 1
                    P = 1 << r["fields"]["p_next"]
                    next_cp = c + (P - (((cnt0 + c) & 0xFFFFFFFF) % P))
                if r["rec"] == "OVERFLOW":
                    it["at_cp"] = 1 if next_cp is not None and c == next_cp else 0
                if r["rec"] == "TAPE_END" and r["fields"].get("reason") == 0 and sim is not None:
                    it["would_refuse"] = self.would_refuse(t, c, sim, last_timed, pair, next_cp)
                recs[r["rec"]].append(it)
                # a PAIR record's setting applies from the next cycle (tape §5.4): switch after the cycle's records
                nxt = rs[idx + 1] if idx + 1 < len(rs) else None
                if c is not None and c in pairs_in and (nxt is None or nxt.get("cycle") != c):
                    p_ = pairs_in[c]
                    pair = p_ if p_[0] else (0, 0, 0)
                if c is not None and r["rec"] != "FORCED_CP":
                    last_timed = c
            for c, n in sorted(bw.items()):
                sim = origin + c
                q, o = self.occ(sim, kind)
                rr = self.r_at(sim, kind)
                bundles.append({"tape": ti, "kind": kind, "cycle": c, "sim": sim, "words": n, "q": q,
                                "fifo": self.ser["fifo"].at(sim), "wcnt": self.ser["wcnt"].at(sim), "o": o, "r": rr,
                                "slack": None if o is None else CAP[kind] - 7 - (o - rr + n)})
            tapes_items.append({"index": ti, "kind": kind, "origin": origin, "end": t.get("end"), "e": t.get("e"),
                                "c_o": t.get("c_o"), "n_words": len(t.get("words", [])), "n_pin": n_pin,
                                "n_cp": n_cp, "win": win if kind == "BOOT" else -1})
        self.items.update(recs)
        self.items["BUNDLE"] = bundles
        self.items["TAPE"] = tapes_items
        self.items["FRAME"] = self.frame_items()
        for src, key in (("Q", "q"), ("FIFO", "fifo"), ("STATE", "state")):
            self.items[src] = [{"sim": c, "v": v, "in_tape": self.in_tape(c), "since_b": self.since_b(c)}
                               for c, v in self.f.get(key, [])]
        frs = self.f.get("frames", [])
        self.items["ENA"] = [{"sim": c, "v": v, "in_tape": self.in_tape(c), "since_b": self.since_b(c),
                              "in_frame": 1 if any(fr["first"] <= c <= fr["last"] for fr in frs) else 0}
                             for c, v in self.f.get("ena_changes", [])]

    def would_refuse(self, t, e, se, last_timed, pair, next_cp):
        kind = t["kind"]
        m1, m0 = self.ser["m"].at(se), self.ser["m"].at(se - 1)
        if m1 is None or m0 is None or m1 < 0 or m0 < 0:
            return None
        enc = pin_enc(m1 ^ m0, e - (last_timed or 0), pair)
        n = 0 if enc is None else (1 if enc[0] == "S" else 2)
        if next_cp is not None and e == next_cp:
            n += 3
        q, o = self.occ(se, kind)
        if q is None or o is None:
            return None
        rr = self.r_at(se, kind)
        full = (self.ser["fifo"].at(se) if kind == "STREAM" else self.ser["wcnt"].at(se)) >= S_REC
        h = 1 if q > 0 and rr == 0 and not full else 0
        return 1 if n > 0 and (n > 12 - q + h or o - rr + n > CAP[kind] - 7) else 0

    def frame_items(self):
        frs = self.f.get("frames", [])
        tw = self.f.get("trace_words", [])
        arm_aps = [fr["ap"] for fr in frs if fr["mosi"] and fr["mosi"][0] == 0x06 and len(fr["miso"]) > 1
                   and fr["miso"][1] == 0xF9 and fr.get("ap") is not None]
        out = []
        for fr in frs:
            m, s = fr["mosi"], fr["miso"]
            d0 = fr["first"] + 66
            at_ = fr["ap"] if fr.get("ap") is not None else d0
            it = {"i": fr.get("i"), "cmd": fr.get("cmd"), "name": fr.get("name"), "first": fr["first"],
                  "last": fr["last"], "ap": fr.get("ap"), "accepted": 1 if fr.get("accepted") else 0,
                  "miso1": s[1] if len(s) > 1 else None, "nbytes": len(m), "d0": d0, "at": at_,
                  "state": self.ser["state"].at(d0), "in_tape": self.in_tape(at_),
                  "arms": sum(1 for a in arm_aps if a < at_)}
            it["trace_en"], it["open"] = self.open_at(at_)
            w = next((w for w in tw if w["s"] <= at_ < w["s"] + ((16 // w["W"]) << w["k"])), None)
            it["beat"] = (at_ - w["s"]) >> w["k"] if w else -1
            c = m[0] if m else None
            if c == 0x05 and len(m) >= 5:
                c0, c1 = (m[1] << 8) | m[2], (m[3] << 8) | m[4]
                f0 = gcheck.fields0(c0)
                lg = gcheck.legal(c0, c1)
                it.update({"cfg0": c0, "cfg1": c1, "en": f0["en"], "W": f0["W"] if f0["W"] else 3, "k": f0["k"],
                           "p_stream": f0["ps"], "p_boot": f0["pb"], "pair_en": c1 & 1, "pair_a": (c1 >> 1) & 15,
                           "pair_b": (c1 >> 5) & 15, "legal": 1 if lg else 0})
                if it["accepted"] and lg and fr.get("ap") is not None:
                    p0, p1 = self.x.cfg_at(fr["ap"])
                    g0 = gcheck.fields0(p0)
                    it.update({"chg_en": int(g0["en"] != f0["en"]), "chg_W": int(g0["W"] != f0["W"]),
                               "chg_k": int(g0["k"] != f0["k"]), "chg_p_stream": int(g0["ps"] != f0["ps"]),
                               "chg_p_boot": int(g0["pb"] != f0["pb"]), "chg_cfg1": int(p1 != c1),
                               "chg_pair": int(gcheck.pair_of(p1) != gcheck.pair_of(c1))})
            elif c == 0x07 and len(m) >= 3:
                it["tag"] = (m[1] << 8) | m[2]
            elif c == 0x02 and len(m) >= 2:
                it["ra"] = m[1]
            elif c == 0x03 and len(m) >= 3:
                a = (m[1] << 8) | m[2]
                nw = max(0, (len(s) - 4) // 2)
                wc = self.ser["wcnt"].at(at_)
                it.update({"addr": a, "nwords": nw, "last_addr": a + nw - 1,
                           "beyond": None if wc is None else sum(1 for j in range(nw) if a + j >= wc)})
            out.append(it)
        return out


# ------------------------------------------------------------------ the guard language (REACH.txt §1)
def parse_value(v, spec):
    if v.startswith("$spec."):
        k = v[6:]
        if k not in spec:
            raise Usage(f"$spec.{k}: the spec has no key {k}")
        return spec[k]
    try:
        return int(v, 0)
    except ValueError:
        if not re.match(r"^\w+$", v):
            raise Usage(f"bad value {v!r}")
        return v


def cmp(a, op, b):
    if a is None or b is None or isinstance(a, str) != isinstance(b, str):
        return False
    return {"=": a == b, "!=": a != b, "<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]


def eval_term(model, term, spec):
    m = TERM.match(term.strip())
    if not m:
        raise Usage(f"bad term {term!r}")
    agg, src, conds, field, op, val = m.groups()
    if src not in VOCAB:
        raise Usage(f"unknown source {src}")
    cl = []
    if conds:
        for cd in conds.split(","):
            mm = COND.match(cd)
            if not mm:
                raise Usage(f"bad condition {cd!r} in {term!r}")
            fn, cop, cv = mm.groups()
            if fn not in VOCAB[src]:
                raise Usage(f"unknown field {src}.{fn}")
            cl.append((fn, cop, parse_value(cv, spec)))
    if field is not None and field not in VOCAB[src]:
        raise Usage(f"unknown field {src}.{field}")
    if agg == "count" and field is not None:
        raise Usage(f"count takes no .field: {term!r}")
    if agg != "count" and field is None:
        raise Usage(f"{agg} needs a .field: {term!r}")
    rhs = parse_value(val, spec)
    items = [it for it in model.items[src] if all(cmp(it.get(fn), cop, cv) for fn, cop, cv in cl)]
    if agg == "count":
        lhs = len(items)
    else:
        vals = [it.get(field) for it in items if it.get(field) is not None]
        if agg == "distinct":
            lhs = len(set(vals))
        elif not vals:
            return False, None
        else:
            lhs = max(vals) if agg == "max" else min(vals)
    return cmp(lhs, op, rhs), lhs


def main(argv):
    if len(argv) != 2:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    try:
        lines = []
        for ln in open(argv[0], encoding="utf-8"):
            if not ln.strip() or ln.lstrip().startswith("#"):
                continue
            p = ln.rstrip("\n").split("\t")
            if len(p) != 4:
                raise Usage(f"REACH line has {len(p)} TAB fields: {ln.strip()[:80]!r}")
            if p[1] not in ("must", "info"):
                raise Usage(f"need {p[1]!r}")
            lines.append((int(p[0]), p[1], p[2], p[3].strip()))
        with open(argv[1]) as fh:
            facts = json.load(fh)
        spec = facts["spec"]
        row = spec.get("row")
        rows = {row} | ({15} if isinstance(row, int) and 1 <= row <= 14 else set())
        app = [x for x in lines if x[0] in rows]
        model = Model(facts)
        ok, nmust = True, 0
        for r, need, bins, guard in app:
            if guard == "none":
                print(f"REACH {r} NONE {need}: none")
                if need == "must":
                    nmust += 1
                    ok = False
                continue
            res, first = True, None
            for term in guard.split(" && "):
                good, lhs = eval_term(model, term, spec)
                if not good and first is None:
                    first, res = (term, lhs), False
            if need == "must":
                nmust += 1
                ok = ok and res
            tail = "" if res else f" first unmet: {first[0]} (actual {first[1]})"
            print(f"REACH {r} {'YES' if res else 'NO'} {need}: {guard}{tail}")
        if nmust == 0:
            print(f"REACH {row} NOGUARD: no must line applies to row {row}")
            return 1
        return 0 if ok else 1
    except Usage as e:
        print(f"REACH USAGE: {e}", file=sys.stderr)
        return 2
    except (OSError, ValueError, KeyError) as e:
        print(f"REACH USAGE: {type(e).__name__}: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

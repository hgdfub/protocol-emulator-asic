#!/usr/bin/env python3
"""b7cmp.py (W11-DITTO B7 stage 2): one shadow run against docs/plans/w11/ditto/b7/EXPECT.txt, field by field.

  b7cmp.py --expect EXPECT.txt --obs RUN.obs [--row ROW.json] [--ways WAYKEYS.txt]

EXPECT.txt (not written by the author of this tool; read as it is): lines 'defect.FIELD = VALUE' and
'control.FIELD = VALUE'. RUN.obs (b7obs.py): 'key=value' lines of what one run showed: session (defect or control),
way (cyclesim, model, rtl), the divergence latch after the run (latch.kind, latch.cycle, latch.core, latch.pc,
latch.vpin, latch.expected, latch.observed, latch.err, latch.code; divcnt), attn_first (the first cycle in which
ATTN reads 1), pc0.c<N> (core0's PC in tape cycle N), listing.0x<PC> (word and source text of the SHADOW build), and
from the tape of the run tape.start_cycle, tape.scl_rise1_cycle, tape.ninth_clock_end.
WAYKEYS.txt (default: the file of that name beside this tool, which is beside the committed EXPECT.txt): the keys
each way of running must show, one line 'WAY = KEY KEY ...' for each of the three ways, with two forms that stand
for several keys: 'pc0.c<tape.scl_rise1_cycle+A..+B>' (core0's PC in every cycle from A to B after the cycle RUN.obs
gives as tape.scl_rise1_cycle) and 'listing.0x<AA..BB>' (every PC from 0xAA to 0xBB).

Every field of the session in EXPECT.txt gets one line:
  B7CMP equal        SESSION.FIELD expected=... observed=... (what was looked at)
  B7CMP DIFFERENT    SESSION.FIELD expected=... observed=...
  B7CMP not-observed SESSION.FIELD expected=... why=...
The keys a way must show (main's ruling Q3 of checker fix 2, 2026-12-23): a key that WAYKEYS.txt declares for the
run's way and that RUN.obs does not hold makes the run red (verdict FAIL, exit 1), whichever key it is:
  - a field that reads the key is DIFFERENT ('no observation'), not not-observed;
  - every such key is named in one line before the last, whether a field reads it or not (a control run's listing,
    op_rej, the PC of a cycle no field asks for):
      B7CMP MISSING way=W keys=N declared for this way (WAYKEYS.txt) and not in the observation file: KEY KEY ...
    (the first eight by name, then 'and K more'); a 'pc0.c<...>' form that cannot be placed because RUN.obs has no
    tape.scl_rise1_cycle is named as the form;
  - not-observed is a legal outcome only for a key the way does not declare (with the committed table: attn_first
    in the chip's run, so defect.latch_written_at_edge there) and for the fields no run shows (the last line of the
    list below).
So an observation file cut at any line, the optional keys included, is red; one cut inside its last line (the text
does not end with a line end) is refused. A latch field, the divergence counter or a tape cycle that is missing from
RUN.obs is DIFFERENT (no observation) whatever the table says.
Refusals (exit 2, 'B7CMP REFUSED why="..."'): a key that stands twice in RUN.obs (two runs appended; checker fix 2,
2026-12-22); a field of EXPECT.txt that this tool does not know (an error, not skipped); a field this tool knows
that EXPECT.txt does not hold for the session (a cut expectation); a WAYKEYS.txt that is missing, does not hold each
of the three ways once, holds a key twice in a line, or holds a line or a form this tool does not know.
Last line 'B7CMP SUMMARY session=S way=W fields=N equal=E different=D not_observed=K verdict=PASS|FAIL'; exit 0 iff
no field is DIFFERENT and no declared key is missing, 1 otherwise, 2 on a refusal.
ROW.json (read by b7table.py) holds the session, the way, the verdict, one entry per field (expected, observed, status,
the source of the observed value), since checker fix 1 (2026-12-22) "expect_sha256": the sha256 of the EXPECT.txt
this run was compared with, and, only when a declared key is missing, "missing_keys": their names (b7table.py
refuses such a row).

How each field is read (isa A.9 for the latch words; kind 00 none, 01 LATE, 10 EXTRA, 11 FW):
  latch, core, vpin, expected, observed, err, code, pc, cycle   the latch fields
  latch_written_at_edge       attn_first: the latch reads empty up to the cycle before and holds the entry from it
  in_first_byte               yes iff the latch is not empty and its cycle is before tape.ninth_clock_end
  first_byte_ninth_clock_end  tape.ninth_clock_end (the tenth fall of SCL after START, as M shows it)
  failing_prediction_anchor_cycle   tape.scl_rise1_cycle (the first rise of SCL after START, as M shows it)
  init_anchor_cycle           tape.start_cycle (the fall of SDA with SCL high, as M shows it); that INIT's hold ends
                              in that cycle is inside the core and is not looked at separately
  pc_instruction              'TEXT (word 0xWWWW; issued in C, ...)': listing.<pc> is that word and text; core0's PC
                              is pc from cycle C to the latch's cycle and is not pc in cycle C - 1
  predicting_pc, reference_cycle    core0's PC in the reference cycle is the predicting PC
  predicting_instruction      listing.<predicting_pc> is that word and text
  latch_fields (control)      every latch field is 0
  divergence_count (control)  divcnt
  vpin_line, init_anchor_lag, init_anchor_reference_cycle   not observed: a name, and quantities inside the core
                              or derived by arithmetic from fields that are compared"""
import argparse
import hashlib
import json
import os
import re
import sys

WAYKEYS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "WAYKEYS.txt")
WAYS = ("cyclesim", "model", "rtl")
PC_FORM = re.compile(r"^pc0\.c<tape\.scl_rise1_cycle\+(\d+)\.\.\+(\d+)>$")
LISTING_FORM = re.compile(r"^listing\.0x<([0-9A-F]{2})\.\.([0-9A-F]{2})>$")
KIND = {0: "none", 1: "LATE", 2: "EXTRA", 3: "FW"}
LATCH_KEYS = ("latch.kind", "latch.cycle", "latch.core", "latch.pc", "latch.vpin", "latch.expected", "latch.observed",
              "latch.err", "latch.code")
NOT_OBSERVED = {"vpin_line": "a name; it follows from vpin and the configuration (VPIN_IN: vp0 <- uio[2])",
                "init_anchor_lag": "a quantity inside the core (the distance of INIT from the START path's anchor)",
                "init_anchor_reference_cycle": "arithmetic: init_anchor_cycle - lambda"}
KNOWN = {"defect": ("latch", "core", "vpin", "vpin_line", "expected", "observed", "err", "code", "pc", "pc_instruction",
                    "predicting_pc", "predicting_instruction", "reference_cycle", "cycle", "latch_written_at_edge",
                    "in_first_byte", "first_byte_ninth_clock_end", "init_anchor_lag", "init_anchor_cycle",
                    "init_anchor_reference_cycle", "failing_prediction_anchor_cycle"),
         "control": ("latch", "latch_fields", "divergence_count", "init_anchor_lag", "init_anchor_cycle",
                     "init_anchor_reference_cycle")}


class Refused(Exception):
    pass


def read_expect(path):
    out = {}
    try:
        text = open(path).read()
    except OSError as e:
        raise Refused(str(e))
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^(defect|control)\.([a-z0-9_]+) = (.*)$", line)
        if not m:
            raise Refused("%s: line not understood: %s" % (path, line[:80]))
        key = (m.group(1), m.group(2))
        if key in out:
            raise Refused("%s: %s.%s twice" % ((path,) + key))
        out[key] = m.group(3).strip()
    return out


def read_obs(path):
    out = {}
    try:
        text = open(path).read()
    except OSError as e:
        raise Refused(str(e))
    if text and not text.endswith("\n"):
        raise Refused("%s: the last line has no line end (a cut file?)" % path)
    for line in text.splitlines():
        if line.strip() and not line.startswith("#"):
            k, _, v = line.partition("=")
            if k.strip() in out:
                raise Refused("%s: the key %s stands twice (two runs in one file?)" % (path, k.strip()))
            out[k.strip()] = v.strip()
    return out


def read_ways(path):
    """WAYKEYS.txt: {way: [key or form, ...]}, each of the three ways once"""
    out = {}
    try:
        text = open(path).read()
    except OSError as e:
        raise Refused("the table of the keys each way must show cannot be read: %s" % e)
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^(%s) = (\S+(?: \S+)*)$" % "|".join(WAYS), line)
        if not m:
            raise Refused("%s: line not understood: %s" % (path, line[:80]))
        if m.group(1) in out:
            raise Refused("%s: the way %s twice" % (path, m.group(1)))
        keys = m.group(2).split(" ")
        for k in keys:
            if keys.count(k) != 1:
                raise Refused("%s: %s declares %s twice" % (path, m.group(1), k))
            f = PC_FORM.match(k) or LISTING_FORM.match(k)
            if not (re.fullmatch(r"[A-Za-z0-9_.]+", k) or (f and int(f.group(1), 16) <= int(f.group(2), 16))):
                raise Refused("%s: %s declares %s, a form this tool does not know" % (path, m.group(1), k))
        out[m.group(1)] = keys
    absent = [w for w in WAYS if w not in out]
    if absent:
        raise Refused("%s does not hold every way (cut?): no %s" % (path, ", ".join(absent)))
    return out


def declared(keys, obs):
    """the keys one way declares, the forms written out for this observation file: (keys in the table's order, the
    forms that cannot be placed because the file does not hold the key they count from)"""
    out, unplaced = [], []
    for k in keys:
        pc, ls = PC_FORM.match(k), LISTING_FORM.match(k)
        if pc and "tape.scl_rise1_cycle" not in obs:
            unplaced.append(k)
        elif pc:
            at = num(obs["tape.scl_rise1_cycle"])
            out += ["pc0.c%d" % c for c in range(at + int(pc.group(1)), at + int(pc.group(2)) + 1)]
        elif ls:
            out += ["listing.0x%02X" % p for p in range(int(ls.group(1), 16), int(ls.group(2), 16) + 1)]
        else:
            out.append(k)
    return out, unplaced


def num(s):
    return int(str(s).replace("+", ""), 0)


def squash(s):
    return " ".join(s.split())


def compare(expect, obs, ways):
    ses, way = obs.get("session"), obs.get("way")
    if ses not in KNOWN or way not in WAYS:
        raise Refused("session %r, way %r" % (ses, way))
    must, unplaced = declared(ways[way], obs)
    missing = [k for k in must if k not in obs] + unplaced
    must = set(must)
    exp = {f: v for (s, f), v in expect.items() if s == ses}
    unknown = [f for f in exp if f not in KNOWN[ses]]
    if unknown:
        raise Refused("EXPECT.txt has fields this tool does not know: %s" % ", ".join("%s.%s" % (ses, f) for f in unknown))
    absent = [f for f in KNOWN[ses] if f not in exp]
    if absent:
        raise Refused("EXPECT.txt does not hold every field of the session (cut?): no %s" % ", ".join("%s.%s" % (ses, f) for f in absent))
    rows = []

    def put(field, status, observed, how, short=None):
        """short: the observed value in a few characters, for the table of the page"""
        rows.append({"field": "%s.%s" % (ses, field), "status": status, "expected": exp[field], "observed": observed, "how": how,
                     "short": observed if short is None else short})

    def need(key):
        if key not in obs:
            raise KeyError(key)
        return obs[key]

    def by(field, fn):
        """fn() -> (ok, observed text, what was looked at); a KeyError is a missing mandatory observation"""
        try:
            ok, observed, how = fn()
            put(field, "equal" if ok else "DIFFERENT", observed, how)
        except KeyError as e:
            put(field, "DIFFERENT", "no observation", "%s is missing from the run's observations" % e.args[0])

    def simple(field, key, fmt=lambda x: x, conv=num):
        by(field, lambda: (conv(need(key)) == conv(exp[field]), fmt(need(key)), key))

    for field in KNOWN[ses]:
        if field not in exp:
            continue
        e = exp[field]
        if field in NOT_OBSERVED:
            put(field, "not-observed", "-", NOT_OBSERVED[field])
        elif field == "latch":
            by(field, lambda: (KIND.get(num(need("latch.kind"))) == e, KIND.get(num(need("latch.kind")), "?"), "latch.kind"))
        elif field in ("core", "vpin", "expected", "observed", "err", "code", "pc", "cycle"):
            simple(field, "latch." + field)
        elif field == "latch_written_at_edge":
            if "attn_first" not in obs and "attn_first" in must:
                put(field, "DIFFERENT", "no observation", "attn_first is missing from the run's observations")
            elif "attn_first" not in obs:
                put(field, "not-observed", "-", "this way of running shows the latch only after the run")
            else:
                a = obs["attn_first"]
                put(field, "equal" if a != "none" and num(a) == num(e) else "DIFFERENT", a, "attn_first")
        elif field == "in_first_byte":
            def f():
                inb = num(need("latch.kind")) != 0 and num(need("latch.cycle")) < num(need("tape.ninth_clock_end"))
                return (("yes" if inb else "no") == e, "yes" if inb else "no",
                        "latch.cycle %s against tape.ninth_clock_end %s" % (obs["latch.cycle"], obs["tape.ninth_clock_end"]))
            by(field, f)
        elif field == "first_byte_ninth_clock_end":
            simple(field, "tape.ninth_clock_end")
        elif field == "failing_prediction_anchor_cycle":
            simple(field, "tape.scl_rise1_cycle")
        elif field == "init_anchor_cycle":
            simple(field, "tape.start_cycle")
        elif field in ("pc_instruction", "predicting_instruction"):
            m = re.match(r"^(.*?) \(word 0x([0-9A-Fa-f]{4})(?:; issued in (\d+))?", e)
            if not m:
                raise Refused("%s.%s: value not understood: %s" % (ses, field, e))
            text, word, issued = squash(m.group(1)), m.group(2).upper(), m.group(3)
            pc = num(exp["pc" if field == "pc_instruction" else "predicting_pc"])
            seen, bad = [], []
            lk = "listing.0x%02X" % pc
            if lk in obs:
                w, _, t = obs[lk].partition(" ")
                seen.append("%s: %s" % (lk, obs[lk]))
                if w.upper() != word or squash(t) != text:
                    bad.append(lk)
            elif lk in must:
                seen.append("%s: no observation" % lk)
                bad.append(lk)
            if field == "pc_instruction" and issued is not None:
                c0, c1 = int(issued), num(exp["cycle"])
                keys = ["pc0.c%d" % c for c in range(c0 - 1, c1 + 1)]
                if all(k in obs for k in keys):
                    vals = [num(obs[k]) for k in keys]
                    seen.append("core0's PC in cycles %d..%d: %s" % (c0 - 1, c1, " ".join("0x%02X" % v for v in vals)))
                    if vals[0] == pc or any(v != pc for v in vals[1:]):
                        bad.append("pc0")
                elif any(k in must for k in keys if k not in obs):
                    seen.append("core0's PC in cycles %d..%d: no observation of %s" % (
                        c0 - 1, c1, " ".join(k for k in keys if k not in obs)))
                    bad.append("pc0")
            if not seen:
                put(field, "not-observed", "-", "neither the listing nor core0's PC is in the run's observations")
            else:
                put(field, "DIFFERENT" if bad else "equal", "; ".join(seen), "listing and PC" if len(seen) > 1 else "one of listing, PC",
                    short="differs" if bad else "as expected")
        elif field in ("predicting_pc", "reference_cycle"):
            k = "pc0.c%d" % num(exp["reference_cycle"])
            if k not in obs and k in must:
                put(field, "DIFFERENT", "no observation", "%s is missing from the run's observations" % k)
            elif k not in obs:
                put(field, "not-observed", "-", "this way of running does not show core0's PC per cycle")
            else:
                ok = num(obs[k]) == num(exp["predicting_pc"])
                put(field, "equal" if ok else "DIFFERENT", "core0's PC in cycle %d is %s" % (num(exp["reference_cycle"]), obs[k]), k, short=obs[k])
        elif field == "latch_fields":
            def f():
                vals = [num(need(k)) for k in LATCH_KEYS]
                return (all(v == 0 for v in vals), "all 0" if all(v == 0 for v in vals) else
                        " ".join("%s=%s" % (k.split(".")[1], obs[k]) for k in LATCH_KEYS if num(obs[k]) != 0), "the nine latch fields")
            by(field, f)
        elif field == "divergence_count":
            simple(field, "divcnt")
        else:
            raise Refused("no rule for %s.%s" % (ses, field))
    return ses, way, rows, missing


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--expect", required=True)
    ap.add_argument("--obs", required=True)
    ap.add_argument("--row")
    ap.add_argument("--ways", default=WAYKEYS)
    a = ap.parse_args(argv)
    try:
        ses, way, rows, missing = compare(read_expect(a.expect), read_obs(a.obs), read_ways(a.ways))
    except (Refused, ValueError) as e:
        print('B7CMP REFUSED why="%s"' % str(e).replace('"', "'"))
        return 2
    for r in rows:
        if r["status"] == "not-observed":
            r["short"] = "–"
            print("B7CMP not-observed %s expected=%s why=%s" % (r["field"], r["expected"], r["how"]))
        else:
            print("B7CMP %-9s %s expected=%s observed=%s (%s)" % (r["status"], r["field"], r["expected"], r["observed"], r["how"]))
    n = {s: sum(1 for r in rows if r["status"] == s) for s in ("equal", "DIFFERENT", "not-observed")}
    if missing:
        print("B7CMP MISSING way=%s keys=%d declared for this way (WAYKEYS.txt) and not in the observation file: %s%s"
              % (way, len(missing), " ".join(missing[:8]), "" if len(missing) <= 8 else " and %d more" % (len(missing) - 8)))
    verdict = "PASS" if n["DIFFERENT"] == 0 and not missing else "FAIL"
    print("B7CMP SUMMARY session=%s way=%s fields=%d equal=%d different=%d not_observed=%d verdict=%s"
          % (ses, way, len(rows), n["equal"], n["DIFFERENT"], n["not-observed"], verdict))
    if a.row:
        with open(a.expect, "rb") as f:
            sha = hashlib.sha256(f.read()).hexdigest()
        with open(a.row, "w") as f:
            row = {"session": ses, "way": way, "verdict": verdict, "rows": rows, "counts": n, "expect_sha256": sha}
            if missing:
                row["missing_keys"] = missing
            json.dump(row, f, indent=1, sort_keys=True)
            f.write("\n")
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

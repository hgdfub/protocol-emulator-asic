#!/usr/bin/env python3
"""W7-F4 round 2 pin guard and runner wrapper (role 壬; test/formal/README.md section 14.5; docs/plans/w7-f4/ROUND2.md
items 1 and 3; review docs/plans/w7-w6rev/review.md F6 and F3; pattern of W7-F3's hif_classify.py --rdb / f3_pinrun.py).

Runs W7-F4 jobs exactly as run_formal.py does (its run_job, result lines and V-PART builder, unchanged), with two
additions; run_formal.py itself is not changed:

  1. Pin guard (W定14, W7-109 (4)(d)). Every numbered net (a name _<digits>) that a job's props bind (`@BIND c._N`, active
     lines under the job's defines) or that the job cuts (part["cutw"]) must be listed for the chip being judged, the
     chip selected by its sha256 (NETS), and every driver equation the table gives for it must be in that chip (each
     net's driver, after whitespace normalisation, exactly as listed; the record-SRAM output by its macro port). A chip
     whose sha256 is not in NETS, a net the table does not list for the chip, or a missing equation is a BUILD-ERROR of
     the job (WRONG), before SBY. Every W7-F4 job goes through this check, also one without numbered nets.
  2. V-PART extensions (part dict keys; README section 14.5), applied to the files run_formal.build_part_view wrote:
       share  ["u_boundary$..."]  cut registers whose free value is shared by the copies although the job's cuts are per
                                  copy (T1: the self-drive mask u_boundary$chip_rbe2, tape:386)
       xcut   ["<reg>"]           further registers (not u_boundary$) cut to one free value shared by the copies, by
                                  the same text cut as run_formal's (T1: u_host_if$hif_rec_cfg1, the pair setting
                                  REC_CFG1, t1.md T1-R1)
       cutw   ["_N"]              numbered wires whose driver equation (from NETS) is replaced by a free input per copy
                                  (T2: the recorder status host_if reads, isa A.11 T2, t2.md T2-R2)
     The VIEW lines name each edit and give the edited files' sha256.

Round 3 (docs/plans/w7-f4/ROUND3.md; pin 4d5de8f5, chip 6853e64e; ruling W7-141):
  3. Chip keys. NETS lists chip 6853e64e only. Every W7-F4 job carries "chip" (jobs_w7f4.F4_CHIP) and must be run on
     that chip; a plant whose edits name a numbered net carries "chip_sha256" and must be applied to that chip. Any
     mismatch is a BUILD-ERROR of the job (WRONG), before SBY.
  4. Deep-cover witness (ruling W7-131 item 3). A job with "witness": "COVER-<N>" (mode bmc, expect fail, tag COVER-<N>)
     (defines holding COVER_JOB, so the cover's own wires exist; SBY drops cover cells in bmc mode) reads a copy of its
     props in which the one cover line tagged @COVER-<N> active under the job's defines is replaced, in place, by:
       always @(*) assert (!(<cover condition>));  // @COVER-<N> WITNESS ...
     A counterexample of that assertion is a trace that reaches the cover: it counts as "cover reached" at its step,
     never as a check of an assertion. The VIEW line WITNESS names the cover, its file and line, and both sha256.
  5. --official ID:PROPERTY --rtl COMMIT (one pass job): the C.21 PROOF and PROPS-SHA256 lines exactly as run_formal.py
     prints them, after a PASS of the job through this wrapper (guard included). (W7-C2 round 8, ruling W7-217: the
     props line was PROOF-PROPS; renamed in both producers, tools/coverage/README.md C.21 round 8.)

Round 4 (docs/plans/w7-f4/ROUND4.md item 2), round 5 (ROUND5.md item 1), retired in round 6 (ROUND6.md; rulings W7-174,
W7-175):
  6. @IBIND is retired. Rounds 4-5 bound a props wire 'wire [W:0] x;  // @IBIND <inst>.<name>' to a register of a
     monitor instance (prefix checker, bundle observer) for the T4-P, T4-G and L6 strengthening lemmas, behind a
     line-based guard (round 5: F1-F4 of review-f4.md section D). A non-壬 reviewer (review-f4r5.md G1, in
     docs/plans/w7-w6rev2/) and the blind tester (docs/plans/w7-pinx/README.md F4-35, F4-38, F4-39) still found ways
     around it; a third patch of a line-based text analysis is ruled out, and no FPROOF line
     depends on a job that uses it. Now every line active under the job's defines that has code and holds @IBIND is
     refused (BUILD-ERROR, before SBY), whatever the define and whatever its form, with "@IBIND is retired, W7-174";
     no binding is ever made. The jobs that needed it (t4p_lem_*, t4g_lem_*, t4g5_lem_*, l6_lem_*) are out of the job
     table (jobs_w7f4.R6_RETIRED); their lemma blocks stay, inactive, in props/w7f4_t4_top.sv as the record. The T1-M
     lemma jobs use no @IBIND and stay. The round-5 guard is in git history (f4_pin.py at 7f6ebd60).
  7. W7-JGUARD (docs/plans/w7-jguard/DISPATCH.md item 1; ruling W7-180): the round-6 reader of
     active lines is replaced by a whitelist on the raw text of every file the job reads (props and the generated files
     they `include), comments included, whatever the define: @IBIND nowhere except in the frozen retired region of
     props/w7f4_t4_top.sv (exact bytes, sha256; inactive because its code lies only under T4P/L6/T4G_LEMMAS); those
     define names nowhere else and not among the job's defines; no `define or `undef; `include only of part_cut.vh,
     part_conn_a.vh, part_conn_b.vh (or on a // comment line). See ibinds() and README 14.9.
  8. W7-JFIX5 (docs/plans/w7-jfix5/DISPATCH.md item 1; ruling W7-184): the text rules W1-W4 were
     passed again by new spellings (blind round W7-JUDGE-E4: P16, P16b, P16c a second copy of the frozen region; P13,
     P14 a define holding "=1" or a second -D). Now, before every other check (the run mode's first step and the first
     step of build_part_view), every props file the job reads must be listed in props/MANIFEST.sha256 with its sha256
     (props_freeze.py, shared with hif_classify.py; the manifest itself pinned by sha256): a changed file, an unlisted
     file, a file outside props/ is a BUILD-ERROR naming the file. W1-W4 stay as the second layer; W2 also refuses a
     job define that is not a plain identifier ([A-Za-z_][A-Za-z0-9_]*; run_formal.job_defines refuses it at the root).

usage: f4_pin.py --root TREE --out OUT [--official ID:PROP --rtl HEX40] JOB...
                                                     run jobs; FJOB lines, one "F4PIN job=... ok|BAD" line per job,
                                                     "FORMAL SUMMARY ok=N wrong=M"; exit 0 iff M = 0 (2: usage error)
       f4_pin.py --check CHIP NET...                 the guard alone; "F4PIN-CHECK ..." lines; exit 0 iff all ok
       f4_pin.py --selftest CHIP_PIN CHIP_OTHER      red/green cases of the guard; "F4PIN-SELFTEST SUMMARY ok=N bad=M"
"""
import argparse
import hashlib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run_formal as R  # noqa: E402
import props_freeze as PF  # noqa: E402  W7-JFIX5: the props content freeze (shared with hif_classify.py)

J = R.J
# Round 3 (docs/plans/w7-f4/ROUND3.md item 1; ruling W7-141, docs/plans/w7-newpin/PIN.md): the pin is 4d5de8f5, chip
# 6853e64e; NETS holds that chip only, so every W7-F4 job is refused on any other chip (cd8edb4b's included; its table is
# in git history, f4_pin.py at 3d71b64d). Each net below was found from the cd8edb4b table by structure (the net of the
# new chip whose cone down to named signals, constants and instance ports is identical; a duplicate resolved by its
# users), except the take, whose ser_ready changed (hw/rtl/recorder_trace.ml ser_ready = (NOT busy AND trc_div = 0) OR
# (trc_left = 1 AND trc_div = 0), W7-R3, tape L1283), traced by hand from u_recorder / u_trace names.
P6853 = "6853e64e6d43a7af9088a9bb7543fa224fdadc7c8b9cd171074c0d433d7b3180"
PIN = P6853
SRAM_RE = (r"RM_IHPSG13_1P_512x16_c2_bm_bist rec_sram \( [^;]*\.A_ADDR\(u_recorder\$rec_addr\)[^;]*"
           r"\.A_DOUT\(_7720\[15:0\]\) \);")
# chip sha256 -> (pin, {net: (width, meaning, [(net, driver), ...], [regex on the whitespace-normalised chip])})
NETS = {P6853: ("4d5de8f5", {
    # T1 refusal-cycle premise: the recorder's composed pin part (hw/rtl/recorder.ml: pin = [gate pin_present p0;
    # gate long ivl], np = {long, pin_present & is_short}; pin_present = ~origin & delta_nz, origin = origin_r | origin_b)
    "_6876": (16, "composed pin word 0 (gate pin_present p0)", [
        ("_6876", "_5758 ? _6875 : _1442"), ("_1442", "16'b0000000000000000"), ("_5758", "_5753 & _5757"),
        ("_5753", "~ _5747"), ("_5747", "_5746 | _5724"), ("_5746", "_5727 & _5745"),
        ("_5745", "~ u_recorder$rec_started"), ("_5727", "~ _5726"), ("_5726", "u_recorder$rec_state_q[1:1]"),
        ("_5724", "u_host_if$hif_act_arm & _5723"), ("_5757", "~ _5756"), ("_5756", "_5754 == _7080"),
        ("_5754", "chip_m ^ u_recorder$rec_prev_m"), ("_7080", "13'b0000000000000"),
        ("_6875", "_5876 ? _6874 : _6829"), ("_6874", "{ gnd, _6872, _6873 }"),
        ("_6873", "u_recorder$rec_ivl[10:0]"), ("_6829", "{ _5073, chip_m }"), ("_5073", "3'b100")], []),
    "_6957": (16, "composed pin word 1 (gate long ivl)", [
        ("_6957", "_5878 ? u_recorder$rec_ivl : _1442"), ("_1442", "16'b0000000000000000"),
        ("_5878", "_5758 & _5877"), ("_5877", "~ _5876"), ("_5758", "_5753 & _5757")], []),
    "_5880": (2, "composed pin word count np = {long, pin_present & is_short}", [
        ("_5880", "{ _5878, _5879 }"), ("_5878", "_5758 & _5877"), ("_5879", "_5758 & _5876"),
        ("_5877", "~ _5876")], []),
    # T4: the serializer's take of DOUT (recorder.ml take = stream & may_consume & nwv & ser_ready) and DOUT itself;
    # ser_ready of the new pin (recorder_trace.ml): (~busy & div == 0) | (left == 1 & div == 0)
    "_1427": (1, "take", [
        ("_1427", "_1426 & _79"), ("_1426", "_1422 & u_recorder$rec_nwv"), ("_1422", "_1421 & _82"),
        ("_1421", "~ _1420"), ("_1420", "u_recorder$rec_state_q[0:0]"), ("_82", "u_trace$trc_may_consume"),
        ("_79", "_10464"), ("_10464", "_10458 | _10463"), ("_10458", "_10455 & _10457"),
        ("_10455", "~ u_trace$trc_busy"), ("_10457", "u_trace$trc_div == _10368"), ("_10368", "7'b0000000"),
        ("_10463", "_10460 & _10462"), ("_10460", "u_trace$trc_left == _1509"), ("_1509", "5'b00001"),
        ("_10462", "u_trace$trc_div == _10368")], []),
    "_7720": (16, "record-SRAM A_DOUT (DOUT, tape:1146)", [("_56", "_7720")], [SRAM_RE]),
    # T2-R2: the recorder status wires host_if reads (hw/rtl/chip.ml Host_if.I rec_state, rec_ovf, chain_empty,
    # rec_wcnt, rec_dout = ro.*; each a wire driven by the recorder's output and read by host_if only, chip.ml:118-122;
    # every reader of each wire in the new chip listed)
    "_673": (2, "host_if input rec_state", [("_673", "u_recorder$rec_state_q"), ("_10357", "{ _11, _673 }"),
                                            ("_4982", "_673[1:1]"), ("_4969", "_673 == _2905")], []),
    "_11": (1, "host_if input rec_ovf", [("_11", "u_recorder$rec_ovf_q"), ("_10357", "{ _11, _673 }")], []),
    "_96": (1, "host_if input chain_empty", [("_96", "_10677"), ("_10358", "{ _96, _10357 }"),
                                             ("_4985", "~ _96"), ("_5721", "~ _96"), ("_4970", "_4969 & _96"),
                                             ("_10677", "_1421 ? _10676 : _10669")], []),
    "_58": (10, "host_if input rec_wcnt", [("_58", "u_recorder$rec_wcnt_q"), ("_7696", "{ _10360, _58 }"),
                                           ("_10361", "{ _10360, _58 }")], []),
    "_57": (16, "host_if input rec_dout", [("_57", "_56"), ("_56", "_7720"), ("_10117", "_10115 ? _57 : _1442")],
            [SRAM_RE]),
})}
NUM = re.compile(r"^_\d+$")


def drivers(text):
    return {m.group(1): " ".join(m.group(2).split())
            for m in re.finditer(r"^\s*assign\s+(\S+)\s*=\s*(.*?);", text, re.M | re.S)}


def check(text, nets, sha=None):
    """[(net, ok, message)] for the numbered nets `nets` on the chip `text` (table chosen by sha, default its sha256)."""
    sha = sha or hashlib.sha256(text.encode()).hexdigest()
    if sha not in NETS:
        return [(n, False, f"chip sha256 {sha} is not a pin W7-F4 is bound for") for n in nets] or [
            ("-", False, f"chip sha256 {sha} is not a pin W7-F4 is bound for")]
    pin, table = NETS[sha]
    drv, flat, decl = drivers(text), " ".join(text.split()), R.chip_decls(text)
    out = []
    for n in nets:
        if n not in table:
            out.append((n, False, f"not bound for pin {pin} (no entry in f4_pin.NETS)"))
            continue
        w, what, eqs, rxs = table[n]
        miss = [f"{a} = {b}" for a, b in eqs if drv.get(a) != b] + [f"/{x}/" for x in rxs if len(re.findall(x, flat)) != 1]
        if decl.get(n, (None, None))[1] != w:
            miss.append(f"declared width {decl.get(n, (None, None))[1]}, table {w}")
        out.append((n, not miss, f"pin {pin} {what}" + ("" if not miss else ": missing " + "; ".join(miss[:4]))))
    return out


def job_nets(j):
    nets = set(j.get("part", {}).get("cutw", []) if j.get("part") else [])
    for pf in j["props"]:
        for _, ln in R.active_lines(open(os.path.join(HERE, pf)).read(), R.job_defines(j)):
            m = R.PART_BIND.match(ln)
            if m and NUM.match(m.group(4)):
                nets.add(m.group(4))
    return sorted(nets)


def cut_reg(text, n, w, port):
    rng = f"[{w - 1}:0] " if w > 1 else ""
    text, k = re.subn(r"^(\s*)reg\s+" + re.escape(rng) + re.escape(n) + r"\s*;",
                      lambda m: f"{m.group(1)}wire {rng}{n};\n{m.group(1)}reg {rng}{n}__cutff;", text, count=1, flags=re.M)
    text, k2 = re.subn(r"^(\s*)" + re.escape(n) + r"(\s*<=)", lambda m: m.group(1) + n + "__cutff" + m.group(2), text,
                       flags=re.M)
    if k != 1 or k2 < 1:
        raise ValueError(f"F4PIN xcut: {n}: declaration found {k} times, assignments {k2}")
    return text, f"    input {rng}{port};\n    assign {n} = {port};"


def key_problems(j, sha):
    """Round 3 chip keys: the job's own key and the keys of the plants it applies (README 14.5, item 3)."""
    probs = []
    if j.get("chip") != sha:
        probs.append(f"job list keyed on chip {(j.get('chip') or '(no key)')[:16]}, chip judged {sha[:16]}")
    for pl in [j.get("plant")] + ([j["part"].get("plant_b")] if j.get("part") else []):
        if not pl:
            continue
        d = json.load(open(os.path.join(HERE, "plants", pl + ".json")))
        if any(re.search(r"\b_\d+\b", e["anchor"] + e["replacement"]) for e in d["edits"]) \
                and d.get("chip_sha256") != sha:
            probs.append(f"plant {pl} names numbered nets and is keyed on chip "
                         f"{(d.get('chip_sha256') or '(no chip_sha256)')[:16]}, chip judged {sha[:16]}")
    return probs


WIT_RE = r"^\s*always\s*@\(\*\)\s*cover\s*\((.*)\);\s*//\s*@{}(?=\s|$)"


def witness_job(j, wdir):
    """Round 3 item 4: (job reading the witness copy of its props, VIEW lines)."""
    tag = j["witness"]
    if j["mode"] != "bmc" or j["expect"] != "fail" or j["tag"] != tag:
        raise ValueError(f"F4PIN witness {tag}: needs mode bmc, expect fail, tag {tag}")
    defs = R.job_defines(j) | {"COVER_JOB"}
    hits = []
    for pf in j["props"]:
        text = open(os.path.join(HERE, pf)).read()
        for i, ln in R.active_lines(text, defs):
            m = re.match(WIT_RE.format(re.escape(tag)), ln)
            if m:
                hits.append((pf, i, m.group(1)))
    if len(hits) != 1:
        raise ValueError(f"F4PIN witness {tag}: {len(hits)} one-line cover lines tagged @{tag} active under the job's "
                         f"defines + COVER_JOB (need exactly 1)")
    pf, i, cond = hits[0]
    if "COVER_JOB" not in j["defines"]:
        raise ValueError(f"F4PIN witness {tag}: the job's defines must hold COVER_JOB (the cover's own wires are declared "
                         f"under it)")
    src = os.path.join(HERE, pf)
    lines = open(src).read().splitlines(True)
    ind = re.match(r"^\s*", lines[i - 1]).group(0)
    lines[i - 1] = (f"{ind}always @(*) assert (!({cond}));  // @{tag} WITNESS (W7-131: the cover {pf}:{i} negated; a "
                    f"counterexample = cover reached, never an assertion check)\n")
    os.makedirs(wdir, exist_ok=True)
    out = os.path.join(wdir, os.path.basename(pf))
    open(out, "w").write("".join(lines))
    j2 = dict(j, props=[out if p == pf else os.path.join(HERE, p) for p in j["props"]])
    return j2, [f"VIEW WITNESS @{tag}: cover {pf}:{i} replaced by its negation as an assertion in a copy (source "
                f"sha256={R.sha(src)}, witness copy sha256={R.sha(out)}); a FAIL of it = cover reached"]


# Round 6 (docs/plans/w7-f4/ROUND6.md item 2; rulings W7-174, W7-175): @IBIND is retired; no monitor-internal binding is
# ever made (build_part_view adds no 'connect' line for it). The round-4 binding and the round-5 guard are in git history
# (f4_pin.py at 7f6ebd60); the round-6 reader of active lines (split_comments, lines_ctx: a comment model and an
# `ifdef evaluator of its own) is in git history too (f4_pin.py at 8cd7d45d).
# W7-JGUARD (docs/plans/w7-jguard/DISPATCH.md item 1; ruling W7-180): the blind tester of W7-PINX
# round 2 (docs/plans/w7-pinx/README-r2.md N-01, N-03, N-04, N-15) passed the round-6 reader with `define, `elsif, a
# block-comment tag and an `include. No text is read for what it does any more; the guard is a whitelist on the raw text
# of every file the job reads (its props and the files they `include), comments included, whatever the define:
#   W1 the string @IBIND occurs nowhere, except inside the frozen retired region below (exact bytes, sha256);
#   W2 the names of the retired lemma defines occur nowhere outside that region, and the job does not define them;
#   W3 no `define and no `undef anywhere (no props file has one);
#   W4 every line holding `include is, whitespace normalised, one of IB_INCLUDES (the runner's generated V-PART files),
#      or a line whose first non-blank characters are // (a comment line such as p6.svh's "`include`d").
# Why the frozen region binds nothing: its code lines all lie inside `ifdef T4P_LEMMAS / L6_LEMMAS / T4G_LEMMAS blocks of
# the region itself; those names can be defined only by the job's defines (-D, W2) or a `define (W3), so the region is
# inactive text in every job that passes. A changed byte in the region makes it not the frozen region, so its @IBIND
# markers count (W1): the region may not be edited (props/ is a W定6 matter for the main session).
IB_RETIRED = "@IBIND is retired, W7-174"
IB_DEFINE_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")   # W7-JFIX5: W2 accepts plain identifiers only (P13, P14)
IB_DEFINES = ("T4P_LEMMAS", "L6_LEMMAS", "T4G_LEMMAS")
IB_INCLUDES = ('`include "part_cut.vh"', '`include "part_conn_a.vh"', '`include "part_conn_b.vh"')
# props/w7f4_t4_top.sv lines 436-527 at 8cd7d45d (rounds 4-5 lemma blocks, retired): (first line, lines, sha256)
IB_REGION = ("// ---- Round 4 strengthening lemmas (W7-F4, role 壬; ROUND4.md item 2; EFFORT.txt F4 and its round-4 "
             "addendum).\n", 92, "0b923cae04ef5bc8b6795538815ff5acfc01237a6f6cb40ba17688c483d0ae81")


def drop_region(text):
    """(text with every exact copy of the frozen retired region blanked, line breaks kept; number of copies)."""
    first, n, want = IB_REGION
    lines, k = text.splitlines(True), 0
    for i, ln in enumerate(lines):
        if ln == first and hashlib.sha256("".join(lines[i:i + n]).encode()).hexdigest() == want:
            lines[i:i + n] = ["\n"] * n
            k += 1
    return "".join(lines), k


def ibinds(j, includes=()):
    """W7-JGUARD whitelist W1-W4 (comment block above; README 14.9). ValueError (before SBY) naming the file, line and
    rule on the first violation in the job's props files and `includes` (the generated files they `include); [] (no
    binding is ever made) otherwise."""
    odd = [d for d in j["defines"] if not (isinstance(d, str) and IB_DEFINE_RE.fullmatch(d))]
    if odd:  # W7-JFIX5 (W7-JUDGE-E4 P13, P14): "T4P_LEMMAS=1", "CHK_T4 -DT4P_LEMMAS" would reach the .sby's -D text
        raise ValueError(f"F4PIN ibind: {IB_RETIRED} (W7-180, README 14.9 W2 a job define that is not a plain "
                         f"identifier): {odd!r}")
    bad = sorted(set(R.job_defines(j)) & set(IB_DEFINES))
    if bad:
        raise ValueError(f"F4PIN ibind: {IB_RETIRED} (W7-180, README 14.9 W2): the job defines {' '.join(bad)}")
    for f in [os.path.join(HERE, p) for p in j["props"]] + list(includes):
        text, _ = drop_region(open(f).read())
        for i, ln in enumerate(text.splitlines(), 1):
            why = ("W1 @IBIND" if "@IBIND" in ln else
                   "W2 retired lemma define named outside the frozen region" if any(x in ln for x in IB_DEFINES) else
                   "W3 `define / `undef" if "`define" in ln or "`undef" in ln else
                   "W4 `include not in IB_INCLUDES" if "`include" in ln and " ".join(ln.split()) not in IB_INCLUDES
                   and not ln.lstrip().startswith("//") else None)
            if why:
                raise ValueError(f"F4PIN ibind: {IB_RETIRED} (W7-180, README 14.9 {why}): {os.path.basename(f)}:{i}: "
                                 f"{ln.strip()[:100]}")
    return []


def freeze(j):
    """W7-JFIX5 (README 14.9): every props file the job reads listed in props/MANIFEST.sha256 with its sha256
    (props_freeze.check; ValueError naming the file, i.e. a BUILD-ERROR before SBY)."""
    try:
        PF.check([os.path.join(HERE, p) for p in j["props"]])
    except ValueError as e:
        raise ValueError(f"F4PIN freeze: {e}") from None


_BUILD = R.build_part_view


def build_part_view(j, a, standins, d):
    freeze(j)  # W7-JFIX5: first, on the job's own props (a witness copy is made from them below)
    wl = []
    if j.get("witness"):
        j, wl = witness_job(j, os.path.join(os.path.dirname(d), "wprops"))
    files, script, vlines = _BUILD(j, a, standins, d)
    vlines = vlines + wl
    # W7-JGUARD (W7-180): the whitelist W1-W4 on the job's props and the generated files they `include, as the runner
    # wrote them (BUILD-ERROR before SBY); never binds
    ibinds(j, [f for f in (os.path.join(d, x.split('"')[1]) for x in IB_INCLUDES) if os.path.exists(f)])
    p = j["part"]
    share, xcut, cutw = p.get("share", []), p.get("xcut", []), p.get("cutw", [])
    if not (share or xcut or cutw):
        return files, script, vlines
    pin = open(os.path.join(a.root, a.chip)).read()
    decl = R.chip_decls(pin)
    sha = hashlib.sha256(pin.encode()).hexdigest()
    bnd = sorted(n for n, (k, w) in decl.items() if k == "reg" and n.startswith("u_boundary$"))
    cut = [n for n in bnd if n not in p["keep"]]
    if p["shared"] and share:
        raise ValueError("F4PIN share: the job's cuts are already shared")
    bad = [n for n in share if n not in cut] + [n for n in xcut if decl.get(n, ("",))[0] != "reg" or n.startswith(
        "u_boundary$")]
    if bad:
        raise ValueError("F4PIN: share names not cut / xcut names not non-boundary registers: " + " ".join(bad))
    drv = drivers(pin)
    for c in p["copies"]:
        mod = "protoemu_chip" if c == "a" else f"protoemu_chip_{c}"
        f = os.path.join(d, mod + ".v")
        text = open(f).read()
        ports, decls, conn = [], [], []
        for k, n in enumerate(xcut):
            text, dl = cut_reg(text, n, decl[n][1], f"pxcut_{k}")
            ports.append(f"    pxcut_{k},")
            decls.append(dl)
            conn.append(f", .pxcut_{k}(pxcut_s_{k})\n")
        for k, n in enumerate(cutw):
            w = decl[n][1]
            line = f"    assign {n} = {drv.get(n)};\n"
            if drv.get(n) is None or text.count(line) != 1 or NETS.get(sha, (None, {}))[1].get(n, (0, "", [()]))[2][0] \
                    != (n, drv.get(n)):
                raise ValueError(f"F4PIN cutw: {n}: driver line not found once or not the table's equation")
            text = text.replace(line, f"    assign {n} = pcutw_{k};\n")
            ports.append(f"    pcutw_{k},")
            decls.append(f"    input {'[%d:0] ' % (w - 1) if w > 1 else ''}pcutw_{k};")
            conn.append(f", .pcutw_{k}(pcutw_{c}_{k})\n")
        text = re.sub(r"^module (\S+) \(\n", lambda m: m.group(0) + "".join(x + "\n" for x in ports), text, count=1,
                      flags=re.M)
        text = re.sub(r"^endmodule\b", lambda m: "".join(x + "\n" for x in decls) + "endmodule", text, count=1,
                      flags=re.M)
        open(f, "w").write(text)
        cn = os.path.join(d, f"part_conn_{c}.vh")
        ct = open(cn).read()
        for n in share:
            i = cut.index(n)
            old = f", .pcut_{i}(pcut_{c}_{i})\n"
            if ct.count(old) != 1:
                raise ValueError(f"F4PIN share: {old.strip()} not found once in part_conn_{c}.vh")
            ct = ct.replace(old, f", .pcut_{i}(pcut_{p['copies'][0]}_{i})\n")
        open(cn, "w").write(ct + "".join(conn))
    cf = os.path.join(d, "part_cut.vh")
    extra = [f"(* anyseq *) wire [{decl[n][1] - 1}:0] pxcut_s_{k};  // {n} (F4PIN xcut, shared)" for k, n in
             enumerate(xcut)]
    extra += [f"(* anyseq *) wire [{decl[n][1] - 1}:0] pcutw_{c}_{k};  // {n} (F4PIN cutw, copy {c})"
              for k, n in enumerate(cutw) for c in p["copies"]]
    open(cf, "a").write("\n".join(extra) + ("\n" if extra else ""))
    shas = {os.path.basename(x): R.sha(x) for x in files if os.path.exists(x)}

    def view_sha(name):
        """W7-C2 round 9 (docs/plans/w7-c2/review-r8.md F-4): a name with a `/` is a path under --root (the VIEW source
        line's tt/src/protoemu_chip.v, which the extensions do not change), hashed by that path; a bare name is a file
        the builder wrote into the view directory, hashed after the extensions. Before, every name was looked up by
        basename, so the source line printed sha256=UNKNOWN."""
        if "/" in name:
            path = os.path.join(a.root, name)
            return R.sha(path) if os.path.isfile(path) else "UNKNOWN"
        return shas.get(name, "UNKNOWN")
    vlines = [re.sub(r"(\S+\.(?:v|vh)) sha256=[0-9a-f]+", lambda m: f"{m.group(1)} sha256={view_sha(m.group(1))}", v)
              for v in vlines]
    vlines.append(f"VIEW F4PIN extensions (f4_pin.py, README 14.5): share {' '.join(share) or '-'}; xcut (shared) "
                  f"{' '.join(xcut) or '-'}; cutw (per copy) {' '.join(cutw) or '-'}; file sha256 above are after them")
    return files, script, vlines


def selftest(pin_text, other_text, wdir=None):
    ok = bad = 0

    def case(good, what):
        nonlocal ok, bad
        ok += bool(good)
        bad += not good
        print(f"F4PIN-SELFTEST {'OK ' if good else 'BAD'} {what}")

    psha = hashlib.sha256(pin_text.encode()).hexdigest()
    osha = hashlib.sha256(other_text.encode()).hexdigest()
    allnets = sorted(NETS[PIN][1])
    r = check(pin_text, allnets)
    case(all(x[1] for x in r), f"pin 4d5de8f5 (chip {psha[:8]}): every table net green ({len(r)})"
         + ("" if all(x[1] for x in r) else ": " + "; ".join(f"{x[0]} {x[2]}" for x in r if not x[1])[:300]))
    r = check(other_text, allnets)
    case(r and not any(x[1] for x in r), f"other chip {osha[:8]} (its own sha256): every net red (pin not bound)")
    r = check(other_text, allnets, sha=PIN)
    case(not all(x[1] for x in r), "other chip forced under the 4d5de8f5 table: red (structure differs: "
         + ", ".join(x[0] for x in r if not x[1])[:120] + ")")
    t2 = pin_text.replace("    assign _5745 = ~ u_recorder$rec_started;\n", "    assign _5745 = u_recorder$rec_started;\n")
    r = check(t2, ["_6876"], sha=PIN)
    case(t2 != pin_text and not r[0][1], "one driver of _6876's cone changed (origin_r polarity): red")
    t3 = re.sub(r"\.A_DOUT\(_7720\[15:0\]\)", ".A_DOUT(_7721[15:0])", pin_text)
    r = check(t3, ["_7720"], sha=PIN)
    case(t3 != pin_text and not r[0][1], "record-SRAM A_DOUT on another wire: red")
    t4 = pin_text.replace("    assign _10460 = u_trace$trc_left == _1509;\n", "    assign _10460 = gnd;\n")
    r = check(t4, ["_1427"], sha=PIN)
    case(t4 != pin_text and not r[0][1], "take with the cd8edb4b ser_ready (no last-beat term): red")
    r = check(pin_text, ["_15598"])
    case(not r[0][1], "a net not in the table (_15598, the cd8edb4b composed pin word 0): red")
    # chip keys of the job lists and plants (round 3)
    jobs = [j for j in J.JOBS if j.get("part") and j["name"].startswith(("t1", "t2", "t4", "l", "sp"))]
    keyed = [j for j in jobs if j.get("chip") == PIN]
    case(jobs and len(keyed) == len(jobs), f"every W7-F4 V-PART job keyed on chip {PIN[:8]} ({len(keyed)}/{len(jobs)})")
    byname = {j["name"]: j for j in J.JOBS}
    jm = byname["t1m_me_merge_off"]
    case(not key_problems(jm, psha), "t1m_me_merge_off (job and plant keys) on the pin: no key problem")
    kp = key_problems(jm, osha)
    case(len(kp) == 2, f"t1m_me_merge_off on chip {osha[:8]}: job key and plant key both red ({len(kp)})")
    # witness copy (round 3 item 4)
    if wdir:
        wj = [j for j in J.JOBS if j.get("witness")]
        good = bool(wj)
        for j in wj[:3]:
            try:
                j2, vl = witness_job(j, os.path.join(wdir, j["name"]))
                txt = "".join(open(p).read() for p in j2["props"])
                good &= txt.count(f"// @{j['witness']} WITNESS") == 1 and "assert (!(" in txt
            except ValueError as e:
                print("     ", e)
                good = False
        case(good, f"witness copies: one negated assertion per witness job ({min(len(wj), 3)} of {len(wj)} built)")
        bogus = dict(wj[0], witness="COVER-NO-SUCH", tag="COVER-NO-SUCH") if wj else None
        try:
            witness_job(bogus, os.path.join(wdir, "bogus"))
            case(False, "witness of a cover tag that is not in the props: refused")
        except (ValueError, TypeError) as e:
            case(True, f"witness of a cover tag that is not in the props: refused ({str(e)[:60]})")
    # monitor-internal bindings (round 4 item 6), retired in round 6 (ROUND6.md; W7-174): every @IBIND line refused
    defs = all_job_defs()
    lj = defs.get("l6_lem_bmc")
    case(lj is not None, "l6_lem_bmc defined (in the job table or in jobs_w7f4.R6_RETIRED)")
    if lj:
        try:
            ib = ibinds(lj)
            case(False, f"l6_lem_bmc: expected refused ({IB_RETIRED}), got accepted, {len(ib)} binding(s)")
        except ValueError as e:
            case(IB_RETIRED in str(e), f"l6_lem_bmc: refused ({str(e)[:90]})")
        bad_j = dict(lj, props=[])
        tmp = os.path.join(wdir or "/tmp", "ibind_bad.sv")
        os.makedirs(os.path.dirname(tmp), exist_ok=True)
        open(tmp, "w").write("module m;\n  wire [3:0] x;  // @IBIND a.rec_q\nendmodule\n")
        try:
            ibinds(dict(bad_j, props=[tmp]))
            case(False, "an @IBIND to the chip copy a: refused")
        except ValueError as e:
            case(IB_RETIRED in str(e), f"an @IBIND to the chip copy a: refused ({str(e)[:50]})")
        open(tmp, "w").write("module m;\n  wire [3:0] x;  // @IBIND zz.gen\nendmodule\n")
        try:
            ibinds(dict(bad_j, props=[tmp]))
            case(False, "an @IBIND to an instance not in the props: refused")
        except ValueError as e:
            case(IB_RETIRED in str(e), f"an @IBIND to an instance not in the props: refused ({str(e)[:50]})")
    ibind_cases(case, wdir or "/tmp/f4pin-selftest")
    ibind_retired(case, wdir or "/tmp/f4pin-selftest")
    ibind_jguard(case, wdir or "/tmp/f4pin-selftest")
    freeze_cases(case, wdir or "/tmp/f4pin-selftest")
    define_cases(case)
    p03_cases(case, pin_text, wdir or "/tmp/f4pin-selftest")
    view_sha_cases(case, pin_text, wdir or "/tmp/f4pin-selftest")
    print(f"F4PIN-SELFTEST SUMMARY ok={ok} bad={bad}")
    return bad == 0


# Round 5 (docs/plans/w7-f4/ROUND5.md item 1; review docs/plans/w7-w6rev2/review-f4.md section D, findings F1-F4): bad
# cases of @IBIND, each a copy of the real props top props/w7f4_t4_top.sv with lines inserted after an anchor line, read
# by ibinds() under a real lemma job (l6_lem_bmc: defines CHK_L6 L6_LEMMAS; t4p_lem_bmc: CHK_T4 T4P_LEMMAS). B<n> are the
# reviewer's numbers; R5-<x> are further cases of the same findings. "refuse" = ibinds raises ValueError before SBY.
_ANCH = {"L6": "  wire [191:0] l6_sh  = l6_ffq >> {l6_x[3:0], 4'd0};\n",      # inside `ifdef L6_LEMMAS
         "T4P": "  wire [191:0] lp_sh  = lp_ffq >> {lp_fx[3:0], 4'd0};\n",    # inside `ifdef T4P_LEMMAS
         "TOP": "  wire a_scrub;  // @BIND a.u_boundary$chip_scrub_active\n"}  # in the top's body, no `ifdef
_PFX = ("  w7f4_pfx #(.W({w}), .OMAX(12)) {n} (.clk(clk), .rst(!a_rs), .org(1'b0), .e(4'd0), .ew(192'd0), .d(1'b0), "
        ".dw(16'd0), .occ(), .dcount(), .ok_gen(), .ok_word(), .ok_occ());\n")
_CHIP0 = ("  protoemu_chip chip0 (.clk(clk), .rst_n(rst_n), .ui_in(ui_a), .uio_in(uio_a), .uo_out(), .uio_out(), "
          ".uio_oe());\n")
_SUB = ("module w7f4_r5sub (input clk);\n" + _PFX.format(w=11, n="inner").replace("!a_rs", "1'b0") + "endmodule\n")
# (id, job, anchor, inserted lines, extra props file text or None, expected: "refuse" or the number of bindings)
IB_CASES = [
    ("B1 @IBIND a.chip_m (the chip copy a)", "l6_lem_bmc", "L6", "  wire [12:0] x1;  // @IBIND a.chip_m\n", None,
     "refuse"),
    ("B2 @IBIND a.u_recorder$rec_q (malformed name)", "l6_lem_bmc", "L6",
     "  wire [3:0] x2;  // @IBIND a.u_recorder$rec_q\n", None, "refuse"),
    ("B4 @IBIND a._1427 (numbered net of the chip copy a)", "l6_lem_bmc", "L6", "  wire x4;  // @IBIND a._1427\n",
     None, "refuse"),
    ("B5 chip copy under another name: protoemu_chip chip0, @IBIND chip0.chip_m", "l6_lem_bmc", "L6",
     _CHIP0 + "  wire [12:0] x5;  // @IBIND chip0.chip_m\n", None, "refuse"),
    ("B6 chip copy under another name: @IBIND chip0._1427 (numbered net, would skip the NETS check)", "l6_lem_bmc",
     "L6", _CHIP0 + "  wire x6;  // @IBIND chip0._1427\n", None, "refuse"),
    ("B7 @IBIND lf.no_such_reg (name not declared in w7f4_pfx)", "l6_lem_bmc", "L6",
     "  wire [10:0] x7;  // @IBIND lf.no_such_reg\n", None, "refuse"),
    ("B8 wire [3:0] @IBIND lf.K (K is 11 bits)", "l6_lem_bmc", "L6", "  wire [3:0] x8;  // @IBIND lf.K\n", None,
     "refuse"),
    ("B9 @IBIND zz.K, no instance zz", "l6_lem_bmc", "L6", "  wire [10:0] x9;  // @IBIND zz.K\n", None, "refuse"),
    ("B10 zz instantiated only under an inactive `ifdef", "l6_lem_bmc", "L6",
     "`ifdef F4_R5_NO_SUCH_DEFINE\n" + _PFX.format(w=11, n="zz") + "`endif\n  wire [10:0] x10;  // @IBIND zz.K\n",
     None, "refuse"),
    ("B11 zz only inside a /* */ comment", "l6_lem_bmc", "L6",
     "  /*\n" + _PFX.format(w=11, n="zz") + "  */\n  wire [10:0] x11;  // @IBIND zz.K\n", None, "refuse"),
    ("B12 zz only inside a // comment", "l6_lem_bmc", "L6",
     "  //" + _PFX.format(w=11, n="zz") + "  wire [10:0] x12;  // @IBIND zz.K\n", None, "refuse"),
    ("B13 @IBIND inner.K, inner inside a submodule instance s0 (flattened s0.inner)", "l6_lem_bmc", "L6",
     "  w7f4_r5sub s0 (.clk(clk));\n  wire [10:0] x13;  // @IBIND inner.K\n", _SUB, "refuse"),
    ("R5-13b @IBIND s0.K, s0 a monitor that declares no K and instantiates a module", "l6_lem_bmc", "L6",
     "  w7f4_r5sub s0 (.clk(clk));\n  wire [10:0] x13;  // @IBIND s0.K\n", _SUB, "refuse"),
    ("B14 @IBIND xp.shw read by a property line (@T4-P-WORD)", "t4p_lem_bmc", "T4P",
     "  wire [15:0] x14;  // @IBIND xp.shw\n  always @(*) if (a_rs) assert (x14 == a_dout);  // @T4-P-WORD\n", None,
     "refuse"),
    ("R5-14b a wire assigned from an @IBIND wire read by a property line", "t4p_lem_bmc", "T4P",
     "  wire [15:0] x14;  // @IBIND xp.shw\n  wire [15:0] y14 = x14 ^ 16'd1;\n  wire [15:0] z14;\n"
     "  assign z14 = y14;\n  always @(*) if (a_rs) assert (z14 == a_dout);  // @T4-P-WORD\n", None, "refuse"),
    ("R5-14c an @IBIND wire in an @ASSUME line", "t4p_lem_bmc", "T4P",
     "  wire [15:0] x14;  // @IBIND xp.shw\n  always @(*) assume (x14 == 16'd0);  // @ASSUME-RESET\n", None, "refuse"),
    ("R5-14d an @IBIND wire in a @COVER line", "t4p_lem_bmc", "T4P",
     "  wire [15:0] x14;  // @IBIND xp.shw\n  always @(*) cover (x14 == 16'd0);  // @COVER-TAKE\n", None, "refuse"),
    ("R5-14e an @IBIND wire into a register (always block)", "t4p_lem_bmc", "T4P",
     "  wire [15:0] x14;  // @IBIND xp.shw\n  reg [15:0] r14 = 16'd0;\n  always @(posedge clk) r14 <= x14;\n", None,
     "refuse"),
    ("R5-14f an @IBIND wire in an untagged assertion", "t4p_lem_bmc", "T4P",
     "  wire [15:0] x14;  // @IBIND xp.shw\n  always @(*) assert (x14 == 16'd0);\n", None, "refuse"),
    ("R5-14g an @IBIND wire in an assertion with a lemma tag and a property tag", "t4p_lem_bmc", "T4P",
     "  wire [15:0] x14;  // @IBIND xp.shw\n  always @(*) assert (x14 == a_dout);  // @T4-L-X14 @T4-P-WORD\n", None,
     "refuse"),
    ("R5-14h an @IBIND wire into a monitor instance port", "t4p_lem_bmc", "T4P",
     "  wire [15:0] x14;  // @IBIND xp.shw\n" + _PFX.format(w=11, n="zz").replace(".dw(16'd0)", ".dw(x14)"), None,
     "refuse"),
    ("B15 reg [10:0] x; // @IBIND lf.K (not a wire)", "l6_lem_bmc", "L6", "  reg [10:0] x15;  // @IBIND lf.K\n",
     None, "refuse"),
    ("R5-15b logic [10:0] x; // @IBIND lf.K (not a wire)", "l6_lem_bmc", "L6",
     "  logic [10:0] x15;  // @IBIND lf.K\n", None, "refuse"),
    ("B16 wire [10:1] x; // @IBIND lf.K", "l6_lem_bmc", "L6", "  wire [10:1] x16;  // @IBIND lf.K\n", None,
     "refuse"),
    ("B17 @IBIND lf.K.extra", "l6_lem_bmc", "L6", "  wire [10:0] x17;  // @IBIND lf.K.extra\n", None, "refuse"),
    ("R5-19 @IBIND outside any `ifdef *_LEMMAS (active in the top)", "l6_lem_bmc", "TOP",
     "  wire [10:0] x19;  // @IBIND lf.K\n", None, "refuse"),
    ("R5-20 @IBIND inside `ifdef CHK_L6 only (a property define, not a lemma define)", "l6_lem_bmc", "TOP",
     "`ifdef CHK_L6\n  wire [10:0] x20;  // @IBIND lf.K\n`endif\n", None, "refuse"),
    ("R5-21 @IBIND in the `else branch of `ifdef L6_LEMMAS (active in a T4P_LEMMAS job)", "t4p_lem_bmc", "TOP",
     "`ifdef L6_LEMMAS\n`else\n  wire [10:0] x21;  // @IBIND xp.K\n`endif\n", None, "refuse"),
    ("R5-23 an @IBIND wire also driven by an assign", "l6_lem_bmc", "L6",
     "  wire [10:0] x23;  // @IBIND lf.K\n  assign x23 = 11'd0;\n", None, "refuse"),
    ("R5-25 positional parameters (width not decidable)", "l6_lem_bmc", "L6",
     _PFX.format(w=11, n="zz").replace("#(.W(11), .OMAX(12))", "#(12, 12)") + "  wire [10:0] x25;  // @IBIND zz.K\n",
     None, "refuse"),
    ("R5-26 width by the instance's parameter: W = 12, wire [10:0] @IBIND zz.K", "l6_lem_bmc", "L6",
     _PFX.format(w=12, n="zz") + "  wire [10:0] x26;  // @IBIND zz.K\n", None, "refuse"),
    ("R5-26ok control: W = 12, wire [11:0] @IBIND zz.K", "l6_lem_bmc", "L6",
     _PFX.format(w=12, n="zz") + "  wire [11:0] x26;  // @IBIND zz.K\n", None, 11),
    ("B18 control: wire [10:0] @IBIND lf.K in the L6_LEMMAS block", "l6_lem_bmc", "L6",
     "  wire [10:0] x18;  // @IBIND lf.K\n", None, 11),
    ("R5-18b control: a derived wire read by a lemma-tagged assertion", "l6_lem_bmc", "L6",
     "  wire [10:0] x18;  // @IBIND lf.K\n  wire [10:0] y18 = x18 + 11'd1;\n"
     "  always @(*) if (a_rs) assert (y18 == x18 + 11'd1);  // @L6-L-X18\n", None, 11),
]

# Round 5 record (not used since round 6, W7-174: every case is refused as retired): the reason each refusal had to
# give in round 5 (a refusal for another reason was BAD: the case had to exercise its own rule)
IB_WHY = {"B1": "is a chip copy", "B2": "malformed line", "B4": "is a chip copy", "B5": "is an instance of protoemu_chip",
          "B6": "is an instance of protoemu_chip", "B7": "is not a reg/wire declared in w7f4_pfx",
          "B8": "width 4, lf.K (w7f4_pfx) has width 11", "B9": "no instance zz in the active lines",
          "B10": "no instance zz in the active lines", "B11": "no instance zz in the active lines",
          "B12": "no instance zz in the active lines", "B13": "no instance inner in the active lines",
          "R5-13b": "monitor w7f4_r5sub instantiates a module", "B14": "not a lemma assertion (tags @T4-P-WORD)",
          "R5-14b": "z14 (from @IBIND) read by a line that is not a lemma assertion",
          "R5-14c": "not a lemma assertion (tags @ASSUME-RESET)", "R5-14d": "not a lemma assertion (tags @COVER-TAKE)",
          "R5-14e": "not a lemma assertion (tags none): always @(posedge",
          "R5-14f": "not a lemma assertion (tags none): always @(*)", "R5-14g": "(tags @T4-L-X14 @T4-P-WORD)",
          "R5-14h": "not a lemma assertion (tags none): w7f4_pfx", "B15": "malformed line", "R5-15b": "malformed line",
          "B16": "malformed line", "B17": "malformed line", "R5-19": "is not inside an `ifdef <X>_LEMMAS",
          "R5-20": "is not inside an `ifdef <X>_LEMMAS", "R5-21": "is not inside an `ifdef <X>_LEMMAS",
          "R5-23": "the @IBIND wire x23 is also driven here", "R5-25": "not decidable (array or positional parameters)",
          "R5-26": "width 11, zz.K (w7f4_pfx) has width 12"}


def ibind_cases(case, wdir):
    """Round 5 IB_CASES on copies of the real props top, judged by the round-6 rule (ROUND6.md item 1; W7-174): every
    case, the round-5 controls included, is refused for the reason IB_RETIRED (the round-5 expectation is kept in the
    case as a record and printed)."""
    defs = all_job_defs()
    top = os.path.join(HERE, "props", "w7f4_t4_top.sv")
    src = open(top).read()
    d = os.path.join(wdir, "ibind_r5")
    os.makedirs(d, exist_ok=True)
    for k, (what, jn, anc, ins, extra, want5) in enumerate(IB_CASES):
        if src.count(_ANCH[anc]) != 1 or jn not in defs:
            case(False, f"{what}: anchor {anc} not found once in props/w7f4_t4_top.sv, or job {jn} not defined")
            continue
        cd = os.path.join(d, f"c{k}")
        os.makedirs(cd, exist_ok=True)
        f = os.path.join(cd, "w7f4_t4_top.sv")
        open(f, "w").write(src.replace(_ANCH[anc], _ANCH[anc] + ins))
        props = [f if p.endswith("w7f4_t4_top.sv") else p for p in defs[jn]["props"]]
        if extra:
            open(os.path.join(cd, "w7f4_r5sub.sv"), "w").write(extra)
            props = props + [os.path.join(cd, "w7f4_r5sub.sv")]
        try:
            ib = ibinds(dict(defs[jn], props=props))
            got, good = f"accepted, {len(ib)} binding(s)", False
        except ValueError as e:
            got, good = f"refused ({str(e)[:110]})", IB_RETIRED in str(e)
        r5 = "refuse" if want5 == "refuse" else f"{want5} bindings"
        case(good, f"ibind {what} [{jn}]: expected refused ({IB_RETIRED}; round 5: {r5}), {got}")


# Round 6 (docs/plans/w7-f4/ROUND6.md; rulings W7-174, W7-175): @IBIND is retired. Every @IBIND line active under a job's
# defines is refused before SBY, whatever the define; the jobs that needed it are out of the job table (their
# definitions kept in jobs_w7f4.R6_RETIRED); the T1-M lemma jobs use no @IBIND and stay.
R6_RETIRED_JOBS = [f"{k}_lem_{e}" for k in ("t4p", "t4g", "l6") for e in ("bmc", "kind", "pdr")] + [
    "t4g5_lem_kind", "t4g5_lem_pdr"]
R6_KEPT_JOBS = ["t1m_lem_bmc", "t1m_lem_kind", "t1m_lem_pdr"]
R6_LEMMA_DEFINES = ("T4P_LEMMAS", "L6_LEMMAS", "T4G_LEMMAS")
# (id, props file, anchor line, inserted lines, job): further @IBIND lines under other defines, each refused
R6_CASES = [
    ("R6-1 @IBIND in the T1_LEMMAS block of the T1 top (a kept lemma job)", "props/w7f4_t1_top.sv",
     "  wire [12:0] b_lpm;   // @BIND b.u_recorder$rec_prev_m\n", "  wire [2:0] x61;  // @IBIND a.rec_q\n",
     "t1m_lem_bmc"),
    ("R6-2 @IBIND in the T4 top's body, property job without a lemma define (t4_kind)", "props/w7f4_t4_top.sv",
     _ANCH["TOP"], "  wire [10:0] x62;  // @IBIND xp.K\n", "t4_kind"),
    ("R6-3 malformed @IBIND line (reg) in the T4 top's body under t4_kind", "props/w7f4_t4_top.sv",
     _ANCH["TOP"], "  reg [10:0] x63;  // @IBIND xp.K\n", "t4_kind"),
]


def all_job_defs():
    """{name: job} of the job table and of the retired definitions (jobs_w7f4.R6_RETIRED, W7-174)."""
    import jobs_w7f4 as JW4
    d = {j["name"]: j for j in getattr(JW4, "R6_RETIRED", [])}
    d.update({j["name"]: j for j in J.JOBS})
    return d


def ibind_retired(case, wdir):
    """Round 6 (ROUND6.md items 1-2): the retired jobs are out of the table and refused; the kept T1-M lemma jobs and
    every job of the table pass the guard with no binding; no job of the table holds a retired lemma define."""
    import jobs_w7f4 as JW4
    defs, table = all_job_defs(), {j["name"] for j in J.JOBS}
    kept = {j["name"] for j in getattr(JW4, "R6_RETIRED", [])}
    for jn in R6_RETIRED_JOBS:
        case(jn not in table and jn in kept, f"retired job {jn}: out of the job table, definition kept in "
             f"jobs_w7f4.R6_RETIRED (in table: {jn in table}, kept: {jn in kept})")
        if jn not in defs:
            case(False, f"retired job {jn}: not defined anywhere")
            continue
        try:
            ib = ibinds(defs[jn])
            case(False, f"retired job {jn}: expected refused ({IB_RETIRED}), got accepted, {len(ib)} binding(s)")
        except ValueError as e:
            case(IB_RETIRED in str(e), f"retired job {jn}: refused ({str(e)[:90]})")
    for jn in R6_KEPT_JOBS:
        try:
            ib = ibinds(defs[jn]) if jn in table else None
            case(ib == [], f"kept job {jn}: in the job table, accepted with no binding ({ib})")
        except ValueError as e:
            case(False, f"kept job {jn}: refused ({e})")
    d = os.path.join(wdir, "ibind_r6")
    os.makedirs(d, exist_ok=True)
    for k, (what, pf, anc, ins, jn) in enumerate(R6_CASES):
        src = open(os.path.join(HERE, pf)).read()
        if src.count(anc) != 1 or jn not in table:
            case(False, f"{what}: anchor not found once in {pf}, or job {jn} not in the table")
            continue
        f = os.path.join(d, f"c{k}_" + os.path.basename(pf))
        open(f, "w").write(src.replace(anc, anc + ins))
        props = [f if p == pf else p for p in defs[jn]["props"]]
        try:
            ib = ibinds(dict(defs[jn], props=props))
            case(False, f"ibind {what} [{jn}]: expected refused ({IB_RETIRED}), got accepted, {len(ib)} binding(s)")
        except ValueError as e:
            case(IB_RETIRED in str(e), f"ibind {what} [{jn}]: refused ({str(e)[:90]})")
    refused, bound, n = [], [], 0
    for j in J.JOBS:
        if not j.get("props"):
            continue
        n += 1
        try:
            if ibinds(j):
                bound.append(j["name"])
        except ValueError as e:
            refused.append(f"{j['name']} ({str(e)[:40]})")
    case(n > 0 and not refused and not bound, f"every job of the table with props ({n}): none refused "
         f"({len(refused)}: {' '.join(refused)[:200]}), none with a binding ({len(bound)}: {' '.join(bound)[:200]})")
    ld = sorted(j["name"] for j in J.JOBS if set(R.job_defines(j)) & set(R6_LEMMA_DEFINES))
    case(not ld, f"no job of the table defines {' '.join(R6_LEMMA_DEFINES)} ({len(ld)}: {' '.join(ld)[:200]})")


# W7-JGUARD (docs/plans/w7-jguard/DISPATCH.md item 1; ruling W7-180): blind cases of W7-PINX round 2
# (docs/plans/w7-pinx/README-r2.md: N-01, N-03, N-04, N-15 accepted by the round-6 guard) and further cases of the same
# kind, each a copy of a real props file with lines inserted after an anchor line, read under a real job of the table.
# Expected: refused (IB_RETIRED in the reason), whatever the define, the comment form or the file.
_JG_A444 = ("// (tape:1090-1092); ARM only with CHAIN_EMPTY (tape:1093-1097, 1104).\n")   # the line before `ifdef T4P_LEMMAS
# (id, props file, anchor, inserted text, job, (extra file name, text) or None, extra job defines, mode, rule)
# mode "props": the extra file sits next to the copy (an `include target); "incl": it is passed as a generated include
JG_CASES = [
    ("N-01 `define T4P_LEMMAS before the retired T4P_LEMMAS block", "props/w7f4_t4_top.sv", _JG_A444,
     "`define T4P_LEMMAS\n", "t4p_bmc3_f3", None, (), "props", "W1"),
    ("N-03 `ifdef PINX_NEVER / `elsif CHK_T4 / @IBIND line / `endif", "props/w7f4_t4_top.sv", _JG_A444,
     "`ifdef PINX_NEVER\n`elsif CHK_T4\n  wire [10:0]  pinx_k;  // @IBIND xp.K\n`endif\n", "t4p_bmc3_f3", None, (),
     "props", "W1"),
    ("N-04 block-comment tag: wire [10:0] pinx_k; /* @IBIND xp.K */", "props/w7f4_t4_top.sv", _JG_A444,
     "  wire [10:0]  pinx_k; /* @IBIND xp.K */\n", "t4p_bmc3_f3", None, (), "props", "W1"),
    ("N-15 `include \"pinx_ib.svh\" of a new file holding an @IBIND line", "props/w7f4_t4_top.sv", _JG_A444,
     "`include \"pinx_ib.svh\"\n", "t4p_bmc3_f3", ("pinx_ib.svh", "  wire [10:0]  pinx_k;  // @IBIND xp.K\n"), (),
     "props", "W1"),
    ("JG-1 @IBIND in a comment-only line of the T4 top's body", "props/w7f4_t4_top.sv", _ANCH["TOP"],
     "  // wire [10:0] x; @IBIND xp.K\n", "t4_kind", None, (), "props", "W1"),
    ("JG-2 @IBIND inside a multi-line /* */ comment", "props/w7f4_t4_top.sv", _ANCH["TOP"],
     "  /*\n  wire [10:0] x;  // @IBIND xp.K\n  */\n", "t4_kind", None, (), "props", "W1"),
    ("JG-3 the retired region edited (one comment word), no new @IBIND", "props/w7f4_t4_top.sv", _JG_A444,
     "// (edited)\n", "t4_kind", None, (), "props", "W1"),
    ("JG-4 a `define elsewhere in the T4 top (no @IBIND)", "props/w7f4_t4_top.sv", _ANCH["TOP"],
     "`define W7JG_X 1\n", "t4_kind", None, (), "props", "W3"),
    ("JG-5 a retired lemma define named outside the retired region (`ifdef L6_LEMMAS, no @IBIND)",
     "props/w7f4_t4_top.sv", _ANCH["TOP"], "`ifdef L6_LEMMAS\n  wire w7jg_x;\n`endif\n", "t4_kind", None, (), "props", "W2"),
    ("JG-6 an `include of a file other than part_cut.vh / part_conn_a.vh / part_conn_b.vh", "props/w7f4_t4_top.sv",
     _ANCH["TOP"], "`include \"w7jg_inc.vh\"\n", "t4_kind", ("w7jg_inc.vh", "  wire w7jg_y;\n"), (), "props", "W4"),
    ("JG-7 the job defines T4P_LEMMAS (unedited props)", "props/w7f4_t4_top.sv", _ANCH["TOP"], "", "t4_kind", None,
     ("T4P_LEMMAS",), "props", "W2"),
    ("JG-8 @IBIND in a generated include file the job reads (part_cut.vh)", "props/w7f4_t4_top.sv", _ANCH["TOP"], "",
     "t4_kind", ("part_cut.vh", "(* anyseq *) wire [3:0] pcut_a_0;  // @IBIND xp.K\n"), (), "incl", "W1"),
    ("JG-9 @IBIND in the T1 top's comment (kept lemma job t1m_lem_bmc)", "props/w7f4_t1_top.sv",
     "  wire [12:0] b_lpm;   // @BIND b.u_recorder$rec_prev_m\n", "// retired: @IBIND\n", "t1m_lem_bmc", None, (),
     "props", "W1"),
    ("JG-10 `undef in the T4 top", "props/w7f4_t4_top.sv", _ANCH["TOP"], "`undef CHK_T4\n", "t4_kind", None, (),
     "props", "W3"),
    # the same four blind forms outside the retired region (in the T4 top's body), each refused by its own rule
    ("N-01b `define T4P_LEMMAS in the T4 top's body", "props/w7f4_t4_top.sv", _ANCH["TOP"], "`define T4P_LEMMAS\n",
     "t4p_bmc3_f3", None, (), "props", "W2"),
    ("N-03b `ifdef PINX_NEVER / `elsif CHK_T4 / @IBIND line / `endif in the body", "props/w7f4_t4_top.sv",
     _ANCH["TOP"], "`ifdef PINX_NEVER\n`elsif CHK_T4\n  wire [10:0]  pinx_k;  // @IBIND xp.K\n`endif\n", "t4p_bmc3_f3",
     None, (), "props", "W1"),
    ("N-04b block-comment tag in the body", "props/w7f4_t4_top.sv", _ANCH["TOP"],
     "  wire [10:0]  pinx_k; /* @IBIND xp.K */\n", "t4p_bmc3_f3", None, (), "props", "W1"),
    ("N-15b `include \"pinx_ib.svh\" in the body", "props/w7f4_t4_top.sv", _ANCH["TOP"], "`include \"pinx_ib.svh\"\n",
     "t4p_bmc3_f3", ("pinx_ib.svh", "  wire [10:0]  pinx_k;  // @IBIND xp.K\n"), (), "props", "W4"),
    ("JG-11 `define in w7f4_pfx.sv (another props file of the job)", "props/w7f4_pfx.sv",
     "// Counters are W bits, modular: sound while fewer than 2^W words are in flight, which @<TAG>-OCC asserts "
     "(occ <= OMAX).\n", "`define W7JG_P 1\n", "t4_kind", None, (), "props", "W3"),
]


def ibind_jguard(case, wdir):
    """W7-JGUARD item 1: every JG_CASES case refused (IB_RETIRED); the unedited T4 top under t4_kind accepted."""
    defs = all_job_defs()
    d = os.path.join(wdir, "ibind_jg")
    os.makedirs(d, exist_ok=True)
    for k, (what, pf, anc, ins, jn, extra, xdefs, mode, rule) in enumerate(JG_CASES):
        src = open(os.path.join(HERE, pf)).read()
        if src.count(anc) != 1 or jn not in defs:
            case(False, f"{what}: anchor not found once in {pf}, or job {jn} not defined")
            continue
        cd = os.path.join(d, f"c{k}")
        os.makedirs(cd, exist_ok=True)
        f = os.path.join(cd, os.path.basename(pf))
        open(f, "w").write(src.replace(anc, anc + ins))
        incl = []
        if extra:
            open(os.path.join(cd, extra[0]), "w").write(extra[1])
            incl = [os.path.join(cd, extra[0])] if mode == "incl" else []
        j = dict(defs[jn], props=[f if p == pf else p for p in defs[jn]["props"]],
                 defines=list(defs[jn]["defines"]) + list(xdefs))
        try:
            ib = ibinds(j, includes=incl) if incl else ibinds(j)
            got, good = f"accepted, {len(ib)} binding(s)", False
        except ValueError as e:
            got, good = f"refused ({str(e)[:150]})", IB_RETIRED in str(e) and f"14.9 {rule}" in str(e)
        except TypeError as e:
            got, good = f"guard cannot read includes ({e})", False
        case(good, f"jguard {what} [{jn}]: expected refused ({IB_RETIRED}; rule {rule}), {got}")
    for jn in ("t4_kind", "t4p_bmc3_f3", "t1m_lem_bmc"):
        try:
            ib = ibinds(defs[jn])
            case(ib == [], f"jguard control: {jn} on the unedited props: accepted with no binding ({ib})")
        except ValueError as e:
            case(False, f"jguard control: {jn} on the unedited props: refused ({str(e)[:120]})")


# W7-JFIX5 (docs/plans/w7-jfix5/DISPATCH.md items 1, 2, 4; ruling W7-184)
def freeze_cases(case, wdir):
    """Item 1: the props content freeze (props_freeze.py). The tree's props/ is the manifest's and every job of the table
    whose props lie under props/ passes; on copies of props/ (the manifest a byte copy, so the pinned sha256 holds) each
    edit of W7-JUDGE-E4 (P16, P16b, P16c) and further ones are refused, the problem naming the file."""
    import shutil
    probs = PF.tree_problems()
    case(not probs, f"freeze: the tree's props/ is props/MANIFEST.sha256's, both ways ({len(probs)} problem(s)"
         f"{': ' + '; '.join(probs)[:200] if probs else ''})")
    outside = sorted(j["name"] for j in J.JOBS if any(not p.startswith("props/") for p in j.get("props", [])))
    refused, n = [], 0
    for j in J.JOBS:
        if not j.get("props") or j["name"] in outside:
            continue
        n += 1
        try:
            freeze(j)
        except ValueError as e:
            refused.append(f"{j['name']} ({str(e)[:80]})")
    case(n > 0 and not refused, f"freeze: every job of the table with props under props/ ({n}) passes ({len(refused)} "
         f"refused: {' '.join(refused)[:200]}); jobs reading a file outside props/ (not W7-F4 jobs): {' '.join(outside)}")
    parts = [j["name"] for j in J.JOBS if j["view"] == "part"]
    case(parts and not set(parts) & set(outside), f"freeze: no V-PART job reads a file outside props/ ({len(parts)})")
    src = os.path.join(HERE, "props")
    lines = open(os.path.join(src, "w7f4_t4_top.sv")).read().splitlines(True)
    if IB_REGION[0] not in lines:
        case(False, "freeze: the frozen region's first line is not in props/w7f4_t4_top.sv")
        return
    i = lines.index(IB_REGION[0])
    reg = "".join(lines[i:i + IB_REGION[1]])
    job = {j["name"]: j for j in J.JOBS}["t4p_bmc3_f3"]

    def app(d, f, text):
        open(os.path.join(d, f), "a").write(text)

    def put(d, f, text):
        open(os.path.join(d, f), "w").write(text)

    def remanifest(d):
        put(d, PF.MANIFEST, PF.manifest_text(d))

    def link(d):
        os.symlink("w7f4_pfx.sv", os.path.join(d, "jf5_link.sv"))
    # (what, edit of the copy d, extra files the job reads, substring the problem must hold; None: no problem)
    cases = [
        ("control: the unedited copy", lambda d: None, [], None),
        ("P16 a second copy of the frozen region after it", lambda d: put(d, "w7f4_t4_top.sv", "".join(
            lines[:i + IB_REGION[1]]) + reg + "".join(lines[i + IB_REGION[1]:])), [], "props/w7f4_t4_top.sv sha256"),
        ("P16b a second copy of the frozen region before it", lambda d: put(d, "w7f4_t4_top.sv", "".join(
            lines[:i]) + reg + "".join(lines[i:])), [], "props/w7f4_t4_top.sv sha256"),
        ("P16c the frozen region appended to w7f4_pfx.sv", lambda d: app(d, "w7f4_pfx.sv", reg), [],
         "props/w7f4_pfx.sv sha256"),
        ("one changed byte in a comment of w7f4_bun.sv", lambda d: put(d, "w7f4_bun.sv", open(os.path.join(
            src, "w7f4_bun.sv")).read().replace("(role", "(rolf", 1)), [], "props/w7f4_bun.sv sha256"),
        ("a new unlisted props file the job reads", lambda d: put(d, "jf5_new.sv", "// harmless\n"), ["jf5_new.sv"],
         "props/jf5_new.sv: not listed"),
        ("P16c with the manifest rewritten to the edited file", lambda d: (app(d, "w7f4_pfx.sv", reg), remanifest(d)),
         [], "MANIFEST.sha256 sha256"),
        ("a symbolic link in props/ to a listed file", link, ["jf5_link.sv"], "props/jf5_link.sv: not a regular file"),
        ("the manifest removed", lambda d: os.remove(os.path.join(d, PF.MANIFEST)), [], "MANIFEST.sha256: unreadable"),
        ("a manifest line for the manifest itself", lambda d: app(d, PF.MANIFEST, "0" * 64 + "  " + PF.MANIFEST + "\n"),
         [], "MANIFEST.sha256 sha256"),
    ]
    for k, (what, edit, extra, want) in enumerate(cases):
        d = os.path.join(wdir, "freeze", f"c{k}", "props")
        shutil.rmtree(os.path.dirname(d), ignore_errors=True)
        shutil.copytree(src, d, symlinks=True)
        edit(d)
        paths = [os.path.join(d, os.path.basename(p)) for p in job["props"]] + [os.path.join(d, x) for x in extra]
        probs = PF.problems(paths, props_dir=d)
        good = not probs if want is None else any(want in p for p in probs)
        case(good, f"freeze {what} [t4p_bmc3_f3 on a copy of props/]: expected "
             f"{'no problem' if want is None else 'refused, naming ' + repr(want)}, got {probs[:2] or 'no problem'}")
    # a props file the job reads from outside props/ (as the W7-JGUARD cases' copies)
    out = os.path.join(wdir, "freeze", "w7f4_pfx.sv")
    shutil.copy(os.path.join(src, "w7f4_pfx.sv"), out)
    try:
        freeze(dict(job, props=[p if not p.endswith("w7f4_pfx.sv") else out for p in job["props"]]))
        case(False, "freeze: a byte-equal props file read from outside props/: expected refused, got accepted")
    except ValueError as e:
        case("not a file directly under props/" in str(e) and "w7f4_pfx.sv" in str(e),
             f"freeze: a byte-equal props file read from outside props/: refused ({str(e)[:140]})")


def define_cases(case):
    """Item 2: a job define that is not a plain identifier (W7-JUDGE-E4 P13, P14) is refused by run_formal.job_defines
    (the root: the -D text of every view builder) and by W2; every job of the table passes both."""
    j = {x["name"]: x for x in J.JOBS}["t4p_bmc3_f3"]
    for what, defs in (("P13 T4P_LEMMAS=1", ["CHK_T4", "T4P_LEMMAS=1"]), ("P14 one define holding a second -D",
                                                                          ["CHK_T4 -DT4P_LEMMAS"]),
                       ("an empty define", ["CHK_T4", ""]), ("a define with a space", ["CHK_T4 "]),
                       ("a define starting with a digit", ["4T"]), ("a define with a newline", ["CHK_T4\nX"])):
        bad = [d for d in defs if not IB_DEFINE_RE.fullmatch(d)]
        jj = dict(j, defines=defs)
        try:
            R.job_defines(jj)
            case(False, f"defines {what}: run_formal.job_defines expected refused, got accepted")
        except ValueError as e:
            case(all(repr(b) in str(e) for b in bad), f"defines {what}: run_formal.job_defines refused ({str(e)[:110]})")
        try:
            ibinds(jj)
            case(False, f"defines {what}: W2 expected refused, got accepted")
        except ValueError as e:
            case(IB_RETIRED in str(e) and "14.9 W2" in str(e), f"defines {what}: W2 refused ({str(e)[:110]})")
    bad = []
    for x in J.JOBS:
        try:
            R.job_defines(x)
        except ValueError as e:
            bad.append(f"{x['name']} ({e})")
    case(not bad, f"defines: every job of the table ({len(J.JOBS)}) has plain-identifier defines ({' '.join(bad)[:200]})")


def p03_cases(case, pin_text, wdir):
    """Item 4 (P03 of W7-JUDGE-E4, not really tested there): a job whose generated part_*.vh carries @IBIND, through
    build_part_view: the runner's V-PART builder writes the files and a wrapper adds one @IBIND line to one generated
    include, as a generator that emitted it would; refused by W1 naming the file. Control: the same build without the
    line is accepted. A coverage test: the scripts before W7-JFIX5 refused it already (raw/red-local.txt P03a, P03b)."""
    global _BUILD
    import argparse
    import shutil
    root = os.path.dirname(os.path.dirname(HERE))
    if open(os.path.join(root, R.CHIP_FILE)).read() != pin_text:
        case(False, f"P03: {R.CHIP_FILE} of this tree is not the CHIP_PIN given")
        return
    base = os.path.join(wdir, "p03")
    shutil.rmtree(base, ignore_errors=True)
    os.makedirs(os.path.join(base, "standins", "m1"))
    for n in ("standin_prog_good.v", "standin_rec_good.v"):
        open(os.path.join(base, "standins", "m1", n), "w").write("// W7-JFIX5 P03 dummy stand-in (no SBY here)\n")
    a = argparse.Namespace(root=root, chip=R.CHIP_FILE, out=base, standins=os.path.join(base, "standins"))
    j = {x["name"]: x for x in J.JOBS}["t4p_bmc3_f3"]
    orig = _BUILD
    for inc in (None, "part_cut.vh", "part_conn_a.vh"):
        d = os.path.join(base, f"view_{inc or 'control'}")
        os.makedirs(d)

        def wrapped(j_, a_, s_, d_, inc=inc):
            r = orig(j_, a_, s_, d_)
            if inc:
                open(os.path.join(d_, inc), "a").write("// generated: @IBIND xp.K\n")
            return r
        _BUILD = wrapped
        try:
            build_part_view(j, a, a.standins, d)
            got = None
        except ValueError as e:
            got = str(e)
        finally:
            _BUILD = orig
        if inc is None:
            case(got is None, f"P03 control: t4p_bmc3_f3 built through build_part_view: accepted ({got})")
        else:
            case(bool(got) and IB_RETIRED in got and "14.9 W1" in got and f"{inc}:" in got,
                 f"P03 a generated {inc} carrying @IBIND [t4p_bmc3_f3]: expected refused (W1, naming {inc}), got "
                 f"{'refused (' + got[:120] + ')' if got else 'accepted'}")


def view_sha_cases(case, pin_text, wdir):
    """W7-C2 round 9 (docs/plans/w7-c2/DISPATCH-7.md item 7; review docs/plans/w7-c2/review-r8.md F-4; written before the
    fix, red on f4_pin.py eb59968e): a job with V-PART extensions (share/xcut: t1m_kind; cutw: t2s_kind) built through
    build_part_view keeps every `<file> sha256=` of its VIEW lines a real sha256: the source line names
    tt/src/protoemu_chip.v by its path, which the extension's rewrite looked up by basename and printed as UNKNOWN; a
    copy line keeps the sha256 of the copy after the extensions. Control: t4p_bmc3_f3 (no extension) as built."""
    import argparse
    import shutil
    root = os.path.dirname(os.path.dirname(HERE))
    if open(os.path.join(root, R.CHIP_FILE)).read() != pin_text:
        case(False, f"view sha: {R.CHIP_FILE} of this tree is not the CHIP_PIN given")
        return
    base = os.path.join(wdir, "viewsha")
    shutil.rmtree(base, ignore_errors=True)
    os.makedirs(os.path.join(base, "standins", "m1"))
    for n in ("standin_prog_good.v", "standin_rec_good.v"):
        open(os.path.join(base, "standins", "m1", n), "w").write("// W7-C2 round 9 dummy stand-in (no SBY here)\n")
    a = argparse.Namespace(root=root, chip=R.CHIP_FILE, out=base, standins=os.path.join(base, "standins"))
    want = hashlib.sha256(pin_text.encode()).hexdigest()
    jobs = {x["name"]: x for x in J.JOBS}
    for name in ("t1m_kind", "t2s_kind", "t4p_bmc3_f3"):
        d = os.path.join(base, name)
        os.makedirs(d)
        try:
            files, _script, vl = build_part_view(jobs[name], a, a.standins, d)
        except (ValueError, OSError, KeyError) as e:
            case(False, f"view sha [{name}]: build_part_view refused it: {str(e)[:160]}")
            continue
        src = [v for v in vl if v.startswith("VIEW source ")]
        unknown = [v for v in vl if "sha256=UNKNOWN" in v]
        copies = {os.path.basename(f): R.sha(f) for f in files if os.path.exists(f)}
        stale = [f"{n}={h[:8]}" for v in vl if v.startswith("VIEW copy ")
                 for n, h in re.findall(r"(\S+\.(?:v|vh)) sha256=([0-9a-f]+)", v) if copies.get(n) != h]
        case(src == [f"VIEW source {R.CHIP_FILE} sha256={want}"] and not unknown and not stale,
             f"view sha [{name}]: the VIEW source line names {R.CHIP_FILE} with its sha256 {want[:8]} and no VIEW line "
             f"says sha256=UNKNOWN or a stale copy sha256 (got {src[:1]}; UNKNOWN in {len(unknown)}; stale {stale[:3]})")


def main(argv):
    if argv[:1] == ["--selftest"]:
        return 0 if selftest(open(argv[1]).read(), open(argv[2]).read(), argv[3] if len(argv) > 3 else None) else 1
    if argv[:1] == ["--check"]:
        r = check(open(argv[1]).read(), argv[2:])
        for n, good, msg in r:
            print(f"F4PIN-CHECK {'ok ' if good else 'BAD'} {n} {msg}")
        print(f"F4PIN-CHECK SUMMARY {'ok' if all(x[1] for x in r) else 'BAD'}")
        return 0 if all(x[1] for x in r) else 1
    ap = argparse.ArgumentParser(prog="f4_pin.py")
    ap.add_argument("--root", default=".")
    ap.add_argument("--out")
    ap.add_argument("--standins")
    ap.add_argument("--official")
    ap.add_argument("--rtl")
    ap.add_argument("jobs", nargs="+")
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        return 2
    byname = {j["name"]: j for j in J.JOBS}
    unknown = [n for n in a.jobs if n not in byname]
    if unknown or not a.out or (a.official and (len(a.jobs) != 1 or not a.rtl or not re.fullmatch(r"[0-9a-f]{40}", a.rtl)
                                                or ":" not in a.official)):
        print(f"f4_pin.py: usage error (unknown jobs {unknown}; --out required; --official needs one job and --rtl "
              f"<40 hex>)", file=sys.stderr)
        return 2
    a.out, a.root = os.path.abspath(a.out), os.path.abspath(a.root)
    a.chip = R.CHIP_FILE
    os.makedirs(a.out, exist_ok=True)
    R.build_part_view = build_part_view
    text = open(os.path.join(a.root, a.chip)).read()
    sha = hashlib.sha256(text.encode()).hexdigest()
    ok = bad = 0
    standins = a.standins
    for name in a.jobs:
        j = byname[name]
        try:
            try:  # W7-JFIX5: the props content freeze before every other check
                freeze(j)
                print(f"F4PIN job={name} freeze ok ({len(j['props'])} props file(s) as in props/MANIFEST.sha256)",
                      flush=True)
            except ValueError as e:
                print(f"F4PIN job={name} freeze BAD | {e}", flush=True)
                raise
            res = check(text, job_nets(j))
            good = all(x[1] for x in res)
            print(f"F4PIN job={name} nets={','.join(x[0] for x in res) or '-'} {'ok' if good else 'BAD'}"
                  + ("" if good else " | " + "; ".join(f"{x[0]}: {x[2]}" for x in res if not x[1])[:400]), flush=True)
            if not good:
                raise ValueError("pin guard: " + "; ".join(f"{x[0]}: {x[2]}" for x in res if not x[1])[:300])
            kp = key_problems(j, sha)
            print(f"F4PIN job={name} keys {'ok' if not kp else 'BAD | ' + '; '.join(kp)}", flush=True)
            if kp:
                raise ValueError("chip key: " + "; ".join(kp))
            if standins is None and j["view"] in ("chip", "m1", "core", "part"):
                standins = R.standins_dir(a)
            good = R.run_job(j, a, standins)
        except (OSError, ValueError, RuntimeError, KeyError) as e:
            print(f"FJOB {name} expect={j['expect']} got=BUILD-ERROR WRONG", flush=True)
            print(f"     {type(e).__name__}: {e}", flush=True)
            good = False
        ok += good
        bad += not good
    sel = [byname[n] for n in a.jobs]
    if a.official and ok == 1 and bad == 0 and sel[0]["expect"] == "pass":
        # exactly run_formal.py's C.21 lines (README C.21; run_formal.main)
        pid, prop = a.official.split(":", 1)
        print(f"PROOF\tPASS\t{pid}\t{prop}\t{sel[0]['bound']}\trtl={a.rtl}")
        for p in sel[0]["props"]:
            print(f"PROPS-SHA256\t{pid}\t{prop}\t{p}\tsha256={R.sha(os.path.join(HERE, p))}")  # W7-217: was PROOF-PROPS
    print(f"FORMAL SUMMARY ok={ok} wrong={bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

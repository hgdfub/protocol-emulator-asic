#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""W6-A2 (role 甲, 2026-12-01): structural check of the generated product Verilog (hw/README.md 22.5). Standard
library only. Written from docs/specs/tape.md (sha256 prefix cc8eacd6c777028a) §2.2 R-c (L252), §3.2 T6′ (L415-L421),
§9.6, and docs/specs/isa.md §2.17 L1376-1388, L1214 (RESET_B), §8.10.4 L7706-7707, §8.15.2 L8132-8133; rd RD-51,
RD-73, RD-76.

usage: check_t6p.py CHIP.v
  CHIP.v  the flat generated chip (tt/src/protoemu_chip.v or a planted copy)
Requirements (each failure is one line "T6P FAIL <reason>"):
  T6′ set   every name of the tape L415-L421 rows of hw/README.md 22.5 is a reg of the file (the 13-input
            synchronizers with width 13, the host_if SCK/CS_n/MOSI stages with width 1, REC_CFG0/1 with widths 12, 9);
            every reg named u_recorder$* and u_trace$* (enumerated from the file, at least one each) is in the set
  R+C       every flip-flop of the set, and every other reg outside u_reset_sync$*, is written by its own block
            "always @(posedge K or negedge u_reset_sync$rs_sync)" with K a wire from the port clk, whose branches are
            "if (u_reset_sync$rs_sync == 0) r <= Z" and "if (C) r <= Z", C a wire assigned ~ u_reset_sync$rs_sync, Z a
            constant 0 (RESET_B type; non-zero reset values are stored complemented, RD-41)
  R-c       the combinational fan-out of the ports ui_in and uio_in (through assign statements) reaches the D input
            of exactly chip_sync1, u_host_if$hif_sck1, u_host_if$hif_cs1_cpl, u_host_if$hif_mosi1, and no other
            reg, no macro instance pin and no output port
  F-SELF-a  u_boundary$core0_mode and u_boundary$chip_rbv1/2, chip_rbe1/2 are regs; core0's shadow per-pin state
            u_boundary$core0_shd_<v>_k/_y/_a (v = 0..3) is required only if the file has a core0_shd_ reg
exit 0 + "T6P OK ..." when every requirement holds, 1 otherwise, 2 = usage or unreadable file."""
import re
import sys

RST = "u_reset_sync$rs_sync"
SYNC13 = ["chip_sync1", "chip_sync2"]
HIF_SYNC = ["u_host_if$hif_sck1", "u_host_if$hif_sck_s", "u_host_if$hif_cs1_cpl", "u_host_if$hif_cs_s_cpl",
            "u_host_if$hif_mosi1", "u_host_if$hif_mosi_s"]
REC_CFG = {"u_host_if$hif_rec_cfg0_cpl": 12, "u_host_if$hif_rec_cfg1": 9}
REC_NAMED = ["rec_prev_m", "rec_hist2", "rec_ivl", "rec_p_sched_cpl", "rec_arm_cnt", "rec_close_left", "rec_q"] \
    + [f"rec_ffq_{i}" for i in range(12)] \
    + ["rec_wp", "rec_rp", "rec_count", "rec_wcnt_q", "rec_state_q", "rec_ovf_q", "rec_nwv", "rec_misr"]
TRC_NAMED = ["trc_word", "trc_left", "trc_div", "trc_w", "trc_k"]
STAGE1 = {"chip_sync1", "u_host_if$hif_sck1", "u_host_if$hif_cs1_cpl", "u_host_if$hif_mosi1"}
FSELF = ["u_boundary$core0_mode", "u_boundary$chip_rbv1", "u_boundary$chip_rbv2", "u_boundary$chip_rbe1",
         "u_boundary$chip_rbe2"]
OUTPUTS = ["uo_out", "uio_out", "uio_oe"]
IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_$]*")
LITERAL = re.compile(r"\d*'[sS]?[bdhoBDHO][0-9a-fA-FxXzZ_]+")
ZERO = re.compile(r"\d*'[bB]0+|\d*'[hH]0+|0")
# the R+C block; the last branch is "else r <= D" or, for a register with an enable, "else if (E) r <= D"
BLOCK = re.compile(
    r"always @\(posedge (\S+) or negedge (\S+)\) begin\s*"
    r"if \((\S+) == 0\)\s*(\S+) <= (\S+);\s*"
    r"else\s*if \((\S+)\)\s*(\S+) <= (\S+);\s*"
    r"else\s*(?:if \(\S+\)\s*)?(\S+) <= (.+?);\s*end$", re.S)


def idents(expr):
    return set(IDENT.findall(LITERAL.sub(" ", expr)))


def parse(text):
    body = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    body = re.sub(r"//[^\n]*", "", body)
    regs = {}
    for m in re.finditer(r"^\s*reg\s+(?:\[(\d+):(\d+)\]\s+)?([^\s;]+)\s*;", body, re.M):
        regs[m.group(3)] = (int(m.group(1)) - int(m.group(2)) + 1) if m.group(1) else 1
    assigns = {}
    for m in re.finditer(r"^\s*assign\s+([^\s=]+)\s*=\s*(.*?);", body, re.M | re.S):
        assigns[m.group(1)] = " ".join(m.group(2).split())
    blocks = []  # (text, set of regs written)
    lines = body.split("\n")
    i = 0
    while i < len(lines):
        if lines[i].lstrip().startswith("always "):
            ind = len(lines[i]) - len(lines[i].lstrip())
            j = i + 1
            while j < len(lines) and not (lines[j].strip() == "end" and len(lines[j]) - len(lines[j].lstrip()) == ind):
                j += 1
            text = "\n".join(lines[i:j + 1]).strip()
            written = set(re.findall(r"([^\s(]+)\s*<=", text))
            blocks.append((text, written))
            i = j + 1
        else:
            i += 1
    insts = []  # (instance name, connected expressions)
    for m in re.finditer(r"\b(RM_IHPSG13_1P_\w+)\s+(\w+)\s*\((.*?)\);", body, re.S):
        insts.append((m.group(2), re.findall(r"\.\w+\s*\(([^()]*)\)", m.group(3))))
    return regs, assigns, blocks, insts


def resolve(assigns, name, depth=0):
    """follow plain wire-to-wire assigns: x = y"""
    while depth < 50 and name in assigns and IDENT.fullmatch(assigns[name]):
        name = assigns[name]
        depth += 1
    return name


def rc_problem(reg, info, assigns):
    """'' if the block of reg has the R+C form with reset value 0, else the problem"""
    if info is None:
        return "not written by a block of the R+C form (always @(posedge K or negedge R) begin if (R == 0) … else if (C) … else … end)"
    clk, rneg, rcond, r1, z1, ccond, r2, z2, r3, _d = info
    if not (r1 == r2 == r3 == reg):
        return f"the block writes {r1}, {r2}, {r3}"
    if rneg != RST or rcond != RST:
        return f"asynchronous reset on {rneg} (condition {rcond}), expected {RST}"
    if resolve(assigns, clk) != "clk":
        return f"clocked by {clk} (resolves to {resolve(assigns, clk)}), expected the port clk"
    c = assigns.get(ccond, ccond).replace(" ", "")
    if c != "~" + RST:
        return f"synchronous clear condition {ccond} = '{assigns.get(ccond, '?')}', expected ~ {RST}"
    for z in (z1, z2):
        v = assigns.get(z, z).replace(" ", "")
        if not ZERO.fullmatch(v):
            return f"reset value {z} = '{assigns.get(z, z)}', expected a constant 0 (RESET_B type, isa L1214)"
    return ""


def check(text):
    problems, notes = [], []
    regs, assigns, blocks, insts = parse(text)
    form = {}
    for btext, written in blocks:
        m = BLOCK.fullmatch(btext)
        for r in written:
            form[r] = m.groups() if (m and len(written) == 1) else None
    # 1. the T6′ set by name (tape L415-L421; hw/README.md 22.5)
    named = {}
    for n in SYNC13:
        named[n] = 13
    for n in HIF_SYNC:
        named[n] = 1
    named.update(REC_CFG)
    for n in REC_NAMED:
        named["u_recorder$" + n] = None
    for n in TRC_NAMED:
        named["u_trace$" + n] = None
    for n, w in named.items():
        if n not in regs:
            problems.append(f"T6′ register {n} is not a reg of the file")
        elif w is not None and regs[n] != w:
            problems.append(f"T6′ register {n} has width {regs[n]}, expected {w}")
    rec = sorted(r for r in regs if r.startswith("u_recorder$"))
    trc = sorted(r for r in regs if r.startswith("u_trace$"))
    if not rec:
        problems.append("no reg u_recorder$* (every recorder flip-flop is enumerated from the netlist, tape L417)")
    if not trc:
        problems.append("no reg u_trace$* (every trace-port register, tape L421)")
    t6p = [n for n in named if n in regs] + [r for r in rec + trc if r not in named]
    bits = sum(regs[n] for n in t6p)
    # 2. R+C of the set and of every other flip-flop outside the reset synchroniser (RD-73; T6 inside)
    for n in t6p:
        p = rc_problem(n, form.get(n), assigns)
        if p:
            problems.append(f"T6′ register {n}: {p}")
    others = [r for r in regs if r not in t6p and not r.startswith("u_reset_sync$")]
    bad_other = [(r, rc_problem(r, form.get(r), assigns)) for r in others]
    bad_other = [(r, p) for r, p in bad_other if p]
    for r, p in bad_other[:10]:
        problems.append(f"register {r} (outside the T6′ set, RD-73/T6): {p}")
    if len(bad_other) > 10:
        problems.append(f"... {len(bad_other) - 10} more registers outside the T6′ set without the R+C form")
    # 3. R-c (tape L252; isa L7706-7707)
    users = {}
    for lhs, rhs in assigns.items():
        for x in idents(rhs):
            users.setdefault(x, []).append(lhs)
    tainted = set()
    todo = ["ui_in", "uio_in"]
    while todo:
        x = todo.pop()
        if x in tainted:
            continue
        tainted.add(x)
        todo.extend(users.get(x, []))
    reached = set()
    for btext, written in blocks:
        reads = idents(re.sub(r"[^\s(]+\s*<=", " ", btext.split(" begin", 1)[1] if " begin" in btext else btext))
        if reads & tainted:
            reached |= written
    if reached != STAGE1:
        extra = sorted(reached - STAGE1)
        missing = sorted(STAGE1 - reached)
        problems.append(f"R-c: ui_in/uio_in reach the registers {sorted(reached)}; not stage 1: {extra}; stage 1 not reached: {missing}")
    for inst, conns in insts:
        hit = [c for c in conns if idents(c) & tainted]
        if hit:
            problems.append(f"R-c: ui_in/uio_in reach a pin of macro instance {inst}: {hit[:3]}")
    for o in OUTPUTS:
        if o in tainted:
            problems.append(f"R-c: ui_in/uio_in reach the output port {o} combinationally")
    # 4. F-SELF-a names (isa L8132-8133; hw/README.md 22.5)
    for n in FSELF:
        if n not in regs:
            problems.append(f"F-SELF-a: {n} is not a reg of the file")
    shd = sorted(r for r in regs if "core0_shd_" in r)
    if shd:
        for v in range(4):
            for f in ("k", "y", "a"):
                n = f"u_boundary$core0_shd_{v}_{f}"
                if n not in regs:
                    problems.append(f"F-SELF-a: {n} is not a reg of the file (the file has core0_shd_ registers)")
        notes.append(f"F-SELF-a shadow per-pin registers: {len(shd)}")
    else:
        notes.append("F-SELF-a: no core0_shd_ register in this file (shadow unit not built in)")
    summary = (f"T6′ set {len(t6p)} registers / {bits} flip-flops (u_recorder$ {len(rec)}, u_trace$ {len(trc)}); "
               f"R+C on {RST} for all {len(t6p) + len(others)} registers outside u_reset_sync$; "
               f"R-c fan-out of ui_in/uio_in = {', '.join(sorted(STAGE1))}; F-SELF-a names present; " + "; ".join(notes))
    return problems, summary


def main(argv):
    if len(argv) != 2:
        print("usage: check_t6p.py CHIP.v")
        return 2
    try:
        text = open(argv[1]).read()
    except OSError as e:
        print(f"check_t6p: {e}")
        return 2
    problems, summary = check(text)
    for p in problems:
        print(f"T6P FAIL {argv[1]}: {p}")
    if problems:
        return 1
    print(f"T6P OK {argv[1]}: {summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

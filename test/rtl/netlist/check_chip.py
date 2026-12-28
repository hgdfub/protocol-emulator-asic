#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Generated-chip check (hw/README.md section 8): the macro instances, their tie-offs and the skeleton
outputs of the generated product Verilog. Standard library only.
usage: check_chip.py --core-v CORE.v --spy-log LOG
  CORE.v   the generated core (tt/src/protoemu_chip.v or a planted variant)
  LOG      output of vvp on tb_chip.v + tt/src/tt_um_hgdfub_protoemu.v + CORE.v + spy_macros.v
Requirements (each failure is one line "CHIP FAIL <reason>"):
  core file  exactly one module, named protoemu_chip (flat, RD-76); exactly four macro instances,
             RM_IHPSG13_1P_256x16_c2_bm_bist prog_sram_0, prog_sram_1, prog_sram_2 and
             RM_IHPSG13_1P_512x16_c2_bm_bist rec_sram, each directly preceded by the attribute (* keep *)
  spy log    exactly four SPY lines, at tb_chip.dut.core.prog_sram_0/1/2 (type 256x16) and
             tb_chip.dut.core.rec_sram (type 512x16); on each: BM=ffff, DLY=1, every BIST input 0
             (design v1 L152, isa 3.3.3), no tie input changed after time 0, A_CLK saw >= 100 rising
             edges (connected to clk); and the line CHIPTB PASS
  port rows  (since W4-G step G2, hw/README.md 16.13; isa 3.3.3, 3.13.3) the SPYE lines, one per rising edge and
             instance, carry the port values of the cycle the edge ends. rec_sram (since W6-A2, hw/README.md 22.6;
             tape §9.3 L1157-1167): a row is a reset row iff the program macros have rows at the same t and all of
             them are RESET rows; no x or z; a reset row has MEN=WEN=REN=0, ADDR=0, DIN=0; every other row MEN=1
             and never WEN=1 with REN=1; after every reset phase that is followed by other rows there is a row with
             WEN=1, and the first one has ADDR=0, DIN=e001 (the RESET record's first word, tape §5.7, §9.6; the
             recorder of hw/README.md section 20; until W6-A2 the rule was "MEN=WEN=REN=0, ADDR=0, DIN=0 in every
             row", the recorder stub). Each program macro: every row is one of RESET (MEN=WEN=REN=0,
             DIN=0), SCRUB a (MEN=WEN=1, REN=0, DIN=0, ADDR=a) or IDLE (MEN=1, WEN=REN=0, DIN=0: halted, no OP);
             the first row is RESET; RESET is followed by RESET or SCRUB 0, SCRUB a by SCRUB a+1 (a < 255), by
             IDLE (a = 255) or by RESET; IDLE by IDLE or RESET; at least one complete scrub and one IDLE row; no
             x or z; the three program macros have the same number of rows and, row by row, the same MEN, WEN,
             REN, ADDR and DIN
             (since 2026-11-22, hw/README.md 19.3, main-session ruling 45: DIN = 0 also in RESET rows, 16.12; ADDR
             compared in every row, not only in SCRUB rows; "at least two scrub starts" is no longer part of this
             verdict, the runner's step chip asserts it on the real logs as a coverage condition)
exit 0 + "CHIP OK ..." when every requirement holds, 1 otherwise, 2 = usage."""
import argparse
import re
import sys

PROG = "RM_IHPSG13_1P_256x16_c2_bm_bist"
REC = "RM_IHPSG13_1P_512x16_c2_bm_bist"
WANT_INSTANCES = {("prog_sram_0", PROG), ("prog_sram_1", PROG), ("prog_sram_2", PROG), ("rec_sram", REC)}
WANT_PATHS = {"tb_chip.dut.core.prog_sram_0": "256x16", "tb_chip.dut.core.prog_sram_1": "256x16",
              "tb_chip.dut.core.prog_sram_2": "256x16", "tb_chip.dut.core.rec_sram": "512x16"}
TIES = {"BM": "ffff", "DLY": "1", "BIST_CLK": "0", "BIST_EN": "0", "BIST_MEN": "0", "BIST_WEN": "0",
        "BIST_REN": "0", "changes": "0"}
ZERO_FIELDS = ["BIST_ADDR", "BIST_DIN", "BIST_BM"]
PROG_PATHS = ["tb_chip.dut.core.prog_sram_0", "tb_chip.dut.core.prog_sram_1", "tb_chip.dut.core.prog_sram_2"]
REC_PATH = "tb_chip.dut.core.rec_sram"


def row_class(r):
    """RESET, ("SCRUB", a), IDLE or None for one SPYE row (a dict of strings)."""
    if any(c in r.get(k, "?") for k in ("MEN", "WEN", "REN", "ADDR", "DIN") for c in "xXzZ"):
        return None
    men, wen, ren = r.get("MEN"), r.get("WEN"), r.get("REN")
    try:
        addr, din = int(r.get("ADDR", "?"), 16), int(r.get("DIN", "?"), 16)
    except ValueError:
        return None
    if (men, wen, ren) == ("0", "0", "0") and din == 0:
        return "RESET"
    if (men, wen, ren) == ("1", "1", "0") and din == 0:
        return ("SCRUB", addr)
    if (men, wen, ren) == ("1", "0", "0") and din == 0:
        return "IDLE"
    return None


def check_rows(path, rows):
    """the 3.3.3 sequence of one program macro; returns a list of problems"""
    problems = []
    prev = None
    complete = idle = 0
    for i, r in enumerate(rows):
        c = row_class(r)
        where = f"{path}: SPYE row {i} (t={r.get('t')})"
        if c is None:
            ports = f"MEN={r.get('MEN')} WEN={r.get('WEN')} REN={r.get('REN')} ADDR={r.get('ADDR')} DIN={r.get('DIN')}"
            if (r.get("MEN"), r.get("WEN"), r.get("REN")) == ("0", "0", "0"):
                problems.append(f"{where}: {ports}: a reset row with DIN != 0 (hw/README.md 16.12: DIN = 0 outside scrub and program writes; 19.3)")
            else:
                problems.append(f"{where}: {ports} is no 3.3.3 row of a chip without OPs")
            return problems
        if prev is None:
            ok = c == "RESET"
        elif prev == "RESET":
            ok = c == "RESET" or c == ("SCRUB", 0)
        elif prev == "IDLE":
            ok = c in ("IDLE", "RESET")
        else:
            a = prev[1]
            ok = c == "RESET" or (a < 255 and c == ("SCRUB", a + 1)) or (a == 255 and c == "IDLE")
        if not ok:
            problems.append(f"{where}: {c} after {prev}")
            return problems
        if c == ("SCRUB", 255):
            complete += 1
        if c == "IDLE":
            idle += 1
        prev = c
    if complete < 1 or idle < 1:
        problems.append(f"{path}: {complete} complete scrubs, {idle} IDLE rows (need >= 1, >= 1)")
    return problems


def rec_problems(rec_rows, progs):
    """the rec_sram port-table rule (hw/README.md 22.6; tape §9.3 L1157-1167); returns a list of problems"""
    problems = []
    at = {}
    for rs in progs:
        for r in rs:
            at.setdefault(r.get("t"), []).append(r)

    def reset_at(t):
        rs = at.get(t, [])
        return bool(rs) and all((r.get("MEN"), r.get("WEN"), r.get("REN")) == ("0", "0", "0") for r in rs)

    phase_start = None  # row index where the current reset phase ended (first non-reset row), None if no phase open
    need_write = False
    in_reset = False
    for i, r in enumerate(rec_rows):
        where = f"{REC_PATH}: SPYE row {i} (t={r.get('t')})"
        ports = f"MEN={r.get('MEN')} WEN={r.get('WEN')} REN={r.get('REN')} ADDR={r.get('ADDR')} DIN={r.get('DIN')}"
        if any(c in r.get(k, "?") for k in ("MEN", "WEN", "REN", "ADDR", "DIN") for c in "xXzZ?"):
            problems.append(f"{where}: {ports}: x, z or a missing field")
            return problems
        try:
            addr, din = int(r.get("ADDR"), 16), int(r.get("DIN"), 16)
        except ValueError:
            problems.append(f"{where}: {ports}: ADDR or DIN not hexadecimal")
            return problems
        if reset_at(r.get("t")):
            if need_write and phase_start is not None:
                problems.append(f"{REC_PATH}: no write row (WEN=1) between the reset phase ending at row {phase_start} and row {i} (the RESET record, tape §9.6)")
                return problems
            if (r.get("MEN"), r.get("WEN"), r.get("REN")) != ("0", "0", "0") or addr != 0 or din != 0:
                problems.append(f"{where}: {ports}: a reset row must have MEN=WEN=REN=0, ADDR=0, DIN=0 (tape §9.3 L1161; hw/README.md 20.4, 22.6)")
                return problems
            in_reset, need_write, phase_start = True, True, None
            continue
        if in_reset:
            in_reset, phase_start = False, i
        if r.get("MEN") != "1":
            problems.append(f"{where}: {ports}: MEN=0 outside reset (tape §9.3 L1162-1165: MEN=1 in every non-reset cycle)")
            return problems
        if r.get("WEN") == "1" and r.get("REN") == "1":
            problems.append(f"{where}: {ports}: a write with REN=1 (tape §9.3 L1167)")
            return problems
        if need_write and r.get("WEN") == "1":
            if addr != 0 or din != 0xE001:
                problems.append(f"{where}: {ports}: the first write after the reset phase must be ADDR=0, DIN=e001 (the RESET record's first word, tape §5.7, §9.6)")
                return problems
            need_write = False
    if need_write and phase_start is not None:
        problems.append(f"{REC_PATH}: no write row (WEN=1) after the reset phase ending at row {phase_start} (the RESET record, tape §9.6)")
    if not rec_rows:
        problems.append(f"{REC_PATH}: no SPYE rows")
    return problems


def check_core(text):
    problems = []
    body = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    body = re.sub(r"//[^\n]*", "", body)
    modules = re.findall(r"^\s*module\s+(\w+)", body, re.M)
    if modules != ["protoemu_chip"]:
        problems.append(f"modules {modules}, expected exactly ['protoemu_chip'] (flat generation, RD-76)")
    # Hardcaml writes:  (* keep *)\n    <TYPE>\n        <instance>\n        ( .A_CLK(...
    found = set()
    for m in re.finditer(r"(\(\*[^*]*\*\)\s*)?\b(RM_IHPSG13_1P_\w+)\s+(\w+)\s*\(", body):
        attr, mtype, inst = m.group(1), m.group(2), m.group(3)
        if (inst, mtype) in found:
            problems.append(f"instance {inst} of {mtype} appears twice")
        found.add((inst, mtype))
        if not attr or not re.fullmatch(r"\(\*\s*keep\s*\*\)\s*", attr):
            problems.append(f"instance {inst} of {mtype} is not preceded by (* keep *)")
    if found != WANT_INSTANCES:
        problems.append(f"macro instances {sorted(found)}, expected {sorted(WANT_INSTANCES)}")
    return problems


def check_log(text):
    problems = []
    spies = {}
    for line in text.splitlines():
        if not line.startswith("SPY "):
            continue
        fields = dict(kv.split("=", 1) for kv in line.split()[1:] if "=" in kv)
        path = fields.get("path", "?")
        if path in spies:
            problems.append(f"SPY {path} reported twice")
        spies[path] = fields
    if set(spies) != set(WANT_PATHS):
        problems.append(f"SPY paths {sorted(spies)}, expected {sorted(WANT_PATHS)}")
    for path, fields in sorted(spies.items()):
        want_type = WANT_PATHS.get(path)
        if want_type and fields.get("type") != want_type:
            problems.append(f"{path}: type {fields.get('type')}, expected {want_type}")
        for k, v in TIES.items():
            if fields.get(k) != v:
                problems.append(f"{path}: {k}={fields.get(k)}, expected {v}")
        for k in ZERO_FIELDS:
            if not re.fullmatch(r"0+", fields.get(k, "")):
                problems.append(f"{path}: {k}={fields.get(k)}, expected 0")
        try:
            edges = int(fields.get("clk_edges", "-1"))
        except ValueError:
            edges = -1
        if edges < 100:
            problems.append(f"{path}: clk_edges={fields.get('clk_edges')}, expected >= 100 (A_CLK from clk)")
    rows = {}
    for line in text.splitlines():
        if line.startswith("SPYE "):
            fields = dict(kv.split("=", 1) for kv in line.split()[1:] if "=" in kv)
            rows.setdefault(fields.get("path", "?"), []).append(fields)
    if set(rows) != set(WANT_PATHS):
        problems.append(f"SPYE paths {sorted(rows)}, expected {sorted(WANT_PATHS)}")
    progs = [rows.get(p, []) for p in PROG_PATHS]
    problems += rec_problems(rows.get(REC_PATH, []), progs)
    for p, rs in zip(PROG_PATHS, progs):
        problems += check_rows(p, rs)
    if len({len(rs) for rs in progs}) != 1:
        problems.append(f"program macros with different SPYE row counts {[len(rs) for rs in progs]}")
    else:
        for i, trio in enumerate(zip(*progs)):
            keys = ["MEN", "WEN", "REN", "ADDR", "DIN"]  # ADDR in every row since ruling 45 (hw/README.md 19.3)
            if any(r.get(k) != trio[0].get(k) for r in trio[1:] for k in keys):
                problems.append(f"program macros differ in SPYE row {i} (t={trio[0].get('t')}): " +
                                " / ".join(" ".join(f"{k}={r.get(k)}" for k in keys) for r in trio))
                break
    if not re.search(r"^CHIPTB PASS$", text, re.M):
        problems.append("no 'CHIPTB PASS' line (skeleton outputs not 0 in every checked cycle, or the bench did not finish)")
    return problems


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--core-v", required=True)
    ap.add_argument("--spy-log", required=True)
    try:
        a = ap.parse_args(argv)
        core = open(a.core_v).read()
        log = open(a.spy_log).read()
    except SystemExit:
        return 2
    except OSError as e:
        print(f"check_chip: {e}")
        return 2
    problems = check_core(core) + check_log(log)
    for p in problems:
        print(f"CHIP FAIL {a.core_v}: {p}")
    if problems:
        return 1
    print(f"CHIP OK {a.core_v}: 1 flat module, 4 macro instances with (* keep *), ties, the 3.3.3 port rows, the rec_sram port-table rows and outputs as required")
    return 0


if __name__ == "__main__":
    sys.exit(main())

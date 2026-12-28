#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Negative controls for tools/synth/check_reset_tree.py on a real product netlist (W4-K K2, 2026-11-21; ported from
the spike's probe/hardcaml-spike/tools/reset_tree_mutants.py, review fix X3). Takes the yosys JSON of a netlist that
check_reset_tree.py judged OK, and writes
  bypass        one ordinary flop's clear pin connected to the rst_n port bit        -> R3 (bypasses)
  tied          the same flop's clear pin tied to constant 1                          -> R3 (tied)
  stage2-d      the synchroniser's second stage takes constant 1 on D                 -> R2 (second stage)
  rst-to-logic  the same ordinary flop's D pin connected to the rst_n port bit        -> R4
The synchroniser stages are taken from check_reset_tree.py's own report of the unmodified netlist; the
ordinary flop is the first (by name) flip-flop with an asynchronous clear that is not a stage.
usage: reset_tree_mutants.py NETLIST.json OUT_DIR --liberty LIB [--top T] [--rst-port rst_n] [--blackbox X ...]
       writes OUT_DIR/<name>.json and prints "MUTANT <name> <rule> <cell>.<pin>" per mutant; exit 0 on success.
Standard library only."""
import argparse
import copy
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_reset_tree as crt  # noqa: E402

RULES = {"bypass": "R3", "tied": "R3", "stage2-d": "R2", "rst-to-logic": "R4"}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("netlist")
    ap.add_argument("out_dir")
    ap.add_argument("--liberty", required=True)
    ap.add_argument("--top", default="tt_um_hgdfub_protoemu")
    ap.add_argument("--rst-port", default="rst_n")
    ap.add_argument("--blackbox", action="append", default=[])
    a = ap.parse_args(argv)
    nl = json.load(open(a.netlist))
    lib = crt.load_liberty(open(a.liberty).read())
    problems, report = crt.check(nl, lib, a.top, a.rst_port, "clk", tuple(a.blackbox))
    if problems:
        print(f"reset_tree_mutants: the input netlist is not OK ({len(problems)} problems); no mutants made")
        return 2
    syn = next((r for r in report if r.startswith("synchroniser: ")), "")
    m = re.match(r"synchroniser: first stage (\S+) .*, second stage (\S+) ", syn)
    if not m:
        print(f"reset_tree_mutants: cannot read the synchroniser from the report: {syn!r}")
        return 2
    stage1, stage2 = m.group(1), m.group(2)
    mod = nl["modules"][a.top]
    cells = mod["cells"]
    rst_bit = mod["ports"][a.rst_port]["bits"][0]
    ordinary = sorted(n for n, c in cells.items() if c["type"] in lib.cells and lib.cells[c["type"]].seq == "ff"
                      and lib.cells[c["type"]].clear and n not in (stage1, stage2))
    if not ordinary:
        print("reset_tree_mutants: no ordinary flop")
        return 2
    f = ordinary[0]
    clear = lib.cells[cells[f]["type"]].clear[0]
    edits = {
        "bypass": (f, clear, [rst_bit]),
        "tied": (f, clear, ["1"]),
        "stage2-d": (stage2, "D", ["1"]),
        "rst-to-logic": (f, "D", [rst_bit]),
    }
    os.makedirs(a.out_dir, exist_ok=True)
    for name, (cell, pin, bits) in edits.items():
        mut = copy.deepcopy(nl)
        mut["modules"][a.top]["cells"][cell]["connections"][pin] = bits
        with open(os.path.join(a.out_dir, name + ".json"), "w") as fh:
            json.dump(mut, fh)
        print(f"MUTANT {name} {RULES[name]} {cell}.{pin} <- {bits}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

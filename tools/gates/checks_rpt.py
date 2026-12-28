#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Summarise the design-rule part of LibreLane checks.rpt files (W6-F1 item N7, 2026-12-01). Report only: it chooses
nothing and gates nothing; it is the evidence of the DOUT/DIN buffering choice (isa:577 "buffer DOUT next to the macro";
probe iter 2: max_cap on SRAM DOUT pins, max_slew on record-macro DIN). Python standard library only.

Input: one or more checks.rpt of an OpenROAD STA step (runs/wokwi/<n>-openroad-sta*/<corner>/checks.rpt). Read from
each: the block of `report_check_types -max_slew -max_cap -max_fanout -violators` (its corner line
"== <corner> Corner ==", the sections "max slew", "max capacitance", "max fanout" and their "(VIOLATED)" rows
"<pin> <limit> <value> [<slack>] (VIOLATED)") and the three lines "max <slew|fanout|cap> violation count N".
Each VIOLATED row is classed by its pin "<instance>/<pin>": DOUT = pin A_DOUT* of a --macro-inst instance, DIN = pin
A_DIN* of one, MACRO = any other pin of one, OTHER = everything else.
usage: checks_rpt.py --macro-inst INST... [--label-from-path] -- CHECKS.RPT...
One line per file:
  CHECKS <label> corner=<c> slew=<n> (DOUT a DIN b MACRO c OTHER d) cap=<n> (...) fanout=<n> (...); worst DOUT cap <pin> <v> pF (limit <l>)|none
  (label = the path, or with --label-from-path "<step dir>/<corner dir>"), or
  CHECKS <label> INCONSISTENT: <kind> rows <r> vs count line <n>   (the rows listed differ from the count line)
  checks_rpt: <file>: <reason>                                     (unreadable, no block, no corner, a count line
                                                                    missing or repeated, two corners in one block)
exit 0 every file summarised; 1 some file INCONSISTENT; 2 some file unreadable or malformed, or no file given."""
import argparse
import os
import re
import sys

SECTIONS = {"max slew": "slew", "max capacitance": "cap", "max fanout": "fanout"}
ORDER = ("slew", "cap", "fanout")
CLASSES = ("DOUT", "DIN", "MACRO", "OTHER")
# the slack column can be blank (fanout rows of the I0 report: "_22263_/Y  8  9  (VIOLATED)")
ROW = re.compile(r"^(\S+)\s+(\S+)\s+(\S+)(?:\s+(\S+))?\s+\(VIOLATED\)\s*$")
COUNT = re.compile(r"^max (slew|fanout|cap) violation count (\d+)\s*$", re.M)
CORNER = re.compile(r"^=+ (\S+) Corner =+\s*$")


class Malformed(Exception):
    pass


def classify(pin, macros):
    inst, _, name = pin.rpartition("/")
    if inst in macros:
        if name.startswith("A_DOUT"):
            return "DOUT"
        if name.startswith("A_DIN"):
            return "DIN"
        return "MACRO"
    return "OTHER"


def summarise(text, macros):
    lines = text.split("\n")
    starts = [i for i, l in enumerate(lines) if re.match(r"^\s*report_check_types\b.*-violators", l)]
    if len(starts) != 1:
        raise Malformed(f"{len(starts)} report_check_types ... -violators blocks, want 1")
    end = len(lines)
    for j in range(starts[0] + 1, len(lines)):
        if re.match(r"^\s*report_\w+", lines[j]):
            end = j
            break
    corners, rows, sec = [], {k: [] for k in ORDER}, None
    for l in lines[starts[0] + 1:end]:
        m = CORNER.match(l)
        if m:
            corners.append(m.group(1))
            continue
        if l.strip() in SECTIONS:
            sec = SECTIONS[l.strip()]
            continue
        m = ROW.match(l)
        if m:
            if sec is None:
                raise Malformed(f"VIOLATED row before any section: {l.strip()}")
            rows[sec].append(m.groups())
    if len(corners) != 1:
        raise Malformed(f"{len(corners)} corner lines in the report_check_types block, want 1")
    counts = {}
    for kind, n in COUNT.findall(text):
        if kind in counts:
            raise Malformed(f"'max {kind} violation count' appears twice")
        counts[kind] = int(n)
    missing = [k for k in ORDER if k not in counts]
    if missing:
        raise Malformed(f"no 'max {missing[0]} violation count' line")
    return corners[0], rows, counts


def line_for(label, corner, rows, counts, macros):
    bad = [f"{k} rows {len(rows[k])} vs count line {counts[k]}" for k in ORDER if len(rows[k]) != counts[k]]
    if bad:
        return f"CHECKS {label} INCONSISTENT: " + "; ".join(bad), 1
    parts = []
    for k in ORDER:
        c = {x: 0 for x in CLASSES}
        for r in rows[k]:
            c[classify(r[0], macros)] += 1
        parts.append(f"{k}={counts[k]} (" + " ".join(f"{x} {c[x]}" for x in CLASSES) + ")")
    dout = [r for r in rows["cap"] if classify(r[0], macros) == "DOUT"]
    if dout:
        w = max(dout, key=lambda r: float(r[2]))
        worst = f"worst DOUT cap {w[0]} {w[2]} pF (limit {float(w[1]):g})"
    else:
        worst = "worst DOUT cap none"
    return f"CHECKS {label} corner={corner} " + " ".join(parts) + f"; {worst}", 0


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--macro-inst", nargs="+", required=True)
    ap.add_argument("--label-from-path", action="store_true")
    ap.add_argument("files", nargs="*")
    a = ap.parse_args(argv)
    if not a.files:
        print("checks_rpt: no checks.rpt given")
        return 2
    macros = set(a.macro_inst)
    rc = 0
    for p in a.files:
        label = p
        if a.label_from_path:
            d = os.path.dirname(os.path.abspath(p))
            label = f"{os.path.basename(os.path.dirname(d))}/{os.path.basename(d)}"
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                corner, rows, counts = summarise(f.read(), macros)
        except (OSError, Malformed) as e:
            print(f"checks_rpt: {p}: {e}")
            rc = 2
            continue
        line, r = line_for(label, corner, rows, counts, macros)
        print(line)
        rc = max(rc, r)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

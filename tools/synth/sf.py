#!/usr/bin/env python3
"""S and F from a yosys `stat -json` file (W4-K step K1, 2026-11-21; W4 plan 定12 ①, design v1 §3.12).

  S = the cell area of the design without the macros: "design"."area" when the file has a "design" object (yosys
      writes it with the hierarchy totals), else the "area" of its only module. Cells of unknown area (the SRAM
      macros: "Area for cell type ... is unknown!") contribute nothing, as in every earlier S of this project.
  F = flip-flop cells: types sg13cmos5l_df* and sg13cmos5l_sdf* (IHP SG13 naming; with --liberty, the cells of that
      liberty with an ff group instead). L = latch cells (sg13cmos5l_dl* other than delay cells sg13cmos5l_dly*, or
      the liberty's latch group), reported apart, never in F.
  macros = cells whose type starts with RM_IHPSG13_ (counted, no area).
  --liberty (K3, 2026-11-22, role 丁's case SF10b; the reading of tools/synth/check_reset_tree.md): only the top-level
      cell groups of the library group are read, and in each cell only its own top-level ff or latch group; a group
      nested deeper (a test_cell, with or without an argument list: `test_cell () {` or `test_cell {`) is ignored, so a
      cell whose only ff group is inside its test_cell is not a flip-flop. A liberty file that cannot be read, or that
      has no library group with at least one cell group, is unreadable input.
  --liberty, K4 (2026-11-23, ruling 78, role 丁's INFO case SL11): a liberty whose braces do not pair is unreadable
      input too: a `{` without its `}` (a library group, or a group in it, that does not close: a file cut off inside
      its library group, whose later cells would be lost and F low without an error) and a `}` without its `{` (it
      would close the library group early and leave the cells after it outside). Braces inside a quoted string or a
      /* comment */ do not count. SF ERROR <reason>, exit 2, as for every unreadable liberty.
usage: sf.py STAT_JSON [--liberty LIB ...]
prints "SF S=<area %.4f> F=<n> L=<n> seq_area=<%.4f or -> macros=<n> cells=<n> src=<file>"; exit 0;
"SF ERROR <reason>" and exit 2 on unreadable or ambiguous input. K3 (role 丁's case SF16): unreadable includes valid
JSON that is not a yosys stat object: a top level that is not an object; "modules", "design" or the module used that
is not an object; an "area" or a present "sequential_area" that is not a number (true/false are not numbers); a
"num_cells_by_type" count that is not a non-negative integer. No other output and no traceback in these cases.
"""
import argparse
import json
import math
import re
import sys

LIB_TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|[A-Za-z0-9_.!&|*+\'\-\[\]]+|[(){}:;,]')


def _tokens(text):
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    text = re.sub(r"\\\s*\n", " ", text)
    return LIB_TOKEN.findall(text)


def _unpaired(toks):
    """K4 (SL11): None if every '{' token has its '}' and every '}' its '{', else the reason (strings and comments are
    already single tokens or gone, so their braces do not count)."""
    depth = 0
    for t in toks:
        if t == "{":
            depth += 1
        elif t == "}":
            depth -= 1
            if depth < 0:
                return "a '}' without its '{'"
    if depth:
        return f"{depth} '{{' without '}}' (a group that does not close: a file cut off?)"
    return None


def _close(toks, k):
    """toks[k] == '{' -> the index after its matching '}'."""
    depth = 0
    for j in range(k, len(toks)):
        if toks[j] == "{":
            depth += 1
        elif toks[j] == "}":
            depth -= 1
            if depth == 0:
                return j + 1
    return len(toks)


def _groups(toks, j, end):
    """The direct child groups of the body toks[j:end): (name, args, body_start, body_end). A group is a `{ }` block
    after `name (args)` or after a bare `name`; an anonymous block is skipped; nothing inside a group is a child."""
    while j < end:
        t = toks[j]
        if t == "{":
            j = _close(toks, j)
        elif j + 1 < end and toks[j + 1] == "(" and t not in "(){}:;,":
            k, args = j + 2, []
            while k < end and toks[k] != ")":
                if toks[k] != ",":
                    args.append(toks[k].strip('"'))
                k += 1
            k += 1
            if k < end and toks[k] == "{":
                e = _close(toks, k)
                yield t, args, k + 1, e - 1
                j = e
            else:
                j = k
        elif j + 1 < end and toks[j + 1] == "{" and t not in "(){}:;,":
            e = _close(toks, j + 1)
            yield t, [], j + 2, e - 1
            j = e
        else:
            j += 1


def liberty_seq(paths):
    """K3 (SF10b): the cells of each library group's top-level cell groups whose own top-level group is ff (or else
    latch); nested groups (test_cell) are not read. Raises OSError/ValueError on an unreadable liberty."""
    ff, latch = set(), set()
    for p in paths:
        with open(p, errors="replace") as fh:
            toks = _tokens(fh.read())
        why = _unpaired(toks)
        if why:
            raise ValueError(f"liberty {p}: braces do not pair: {why}")
        ncell = 0
        for lname, _, ls, le in _groups(toks, 0, len(toks)):
            if lname != "library":
                continue
            for cname, args, cs, ce in _groups(toks, ls, le):
                if cname != "cell" or not args:
                    continue
                ncell += 1
                kinds = {g[0] for g in _groups(toks, cs, ce)}
                if "ff" in kinds:
                    ff.add(args[0])
                elif "latch" in kinds:
                    latch.add(args[0])
        if not ncell:
            raise ValueError(f"liberty {p}: no library group with a cell group")
    return ff, latch


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def stat_top(d):
    """The object S and F are read from (contract in the header), or a reason string for SF ERROR."""
    if not isinstance(d, dict):
        return f"the top level is a JSON {type(d).__name__}, not an object"
    mods = d.get("modules", {})
    if not isinstance(mods, dict):
        return f"'modules' is a JSON {type(mods).__name__}, not an object"
    if "design" in d:
        if not isinstance(d["design"], dict):
            return f"'design' is a JSON {type(d['design']).__name__}, not an object"
        top = d["design"]
    elif len(mods) == 1:
        top = next(iter(mods.values()))
        if not isinstance(top, dict):
            return f"its only module is a JSON {type(top).__name__}, not an object"
    else:
        return f"no 'design' object and {len(mods)} modules (want exactly 1)"
    by = top.get("num_cells_by_type")
    if "area" not in top or not isinstance(by, dict):
        return "no area or num_cells_by_type"
    if not _number(top["area"]):
        return f"area {top['area']!r} is not a number"
    if "sequential_area" in top and not _number(top["sequential_area"]):
        return f"sequential_area {top['sequential_area']!r} is not a number"
    bad = [t for t, n in by.items() if not (isinstance(n, int) and not isinstance(n, bool) and n >= 0)]
    if bad:
        return f"num_cells_by_type count of {bad[0]} is {by[bad[0]]!r}, not a non-negative integer"
    return top


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("stat")
    ap.add_argument("--liberty", action="append", default=[])
    a = ap.parse_args(argv)
    try:
        with open(a.stat) as fh:
            d = json.load(fh)
    except (OSError, ValueError) as e:
        print(f"SF ERROR {a.stat}: {e}")
        return 2
    top = stat_top(d)
    if isinstance(top, str):
        print(f"SF ERROR {a.stat}: {top}")
        return 2
    by = top["num_cells_by_type"]
    if a.liberty:
        try:
            ffs, lats = liberty_seq(a.liberty)
        except (OSError, ValueError) as e:
            print(f"SF ERROR {e}")
            return 2
        isff = lambda t: t in ffs
        islat = lambda t: t in lats
    else:
        isff = lambda t: re.match(r"sg13cmos5l_s?df", t) is not None
        islat = lambda t: re.match(r"sg13cmos5l_dl", t) is not None and not t.startswith("sg13cmos5l_dly")
    f = sum(n for t, n in by.items() if isff(t))
    lt = sum(n for t, n in by.items() if islat(t))
    mac = sum(n for t, n in by.items() if t.startswith("RM_IHPSG13_"))
    cells = sum(by.values())
    seq = top.get("sequential_area")
    seqs = f"{float(seq):.4f}" if seq is not None else "-"
    print(f"SF S={float(top['area']):.4f} F={f} L={lt} seq_area={seqs} macros={mac} cells={cells} src={a.stat}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

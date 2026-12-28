#!/usr/bin/env python3
"""Measure the named list of accepted cell types against the image's yosys (W7-M1e, main ruling W7-75 (3);
test/formal/README.md section 2.5).

usage: cell_types_check.py LIST DATDIR
  LIST    load_compare/cell_types.tsv: "<type>\\t<input ports>\\t<output ports>" (ports space-separated, "-" for none),
          the only cell types load_compare/model_state.py accepts
  DATDIR  the yosys data directory of the image (`yosys-config --datdir`): simlib.v (the simulation models of the
          coarse internal cells), simcells.v (the fine-grained ones), include/kernel/celltypes.h (the type table)
Each listed type is looked up as a module of simlib.v or simcells.v; its ports and their directions are read from the
module's input/output declarations (comments, functions and tasks removed). A type with such a module must have
exactly the listed input and output ports ("same", else "DIFF"); a type without one must at least be named ID(<type>)
in celltypes.h ("header_only": known to the image's yosys, ports not measured), else "NOTFOUND". Modules of the two
files that the list does not name are printed (image_not_listed): model_state.py rejects them, $fsm among them.
Prints one line per type that is not "same", then
  CELLTYPES listed=.. same=.. diff=.. header_only=.. notfound=.. image_not_listed=..: <names>
  CELLTYPES OK | CELLTYPES FAIL <reason>
Exit 0 iff diff = notfound = 0 and simlib.v and simcells.v were read; 1 otherwise; 2 on a usage error.
"""
import os
import re
import sys


def modules(path):
    """{type: (inputs, outputs)} of the modules of a yosys cell library file"""
    text = open(path).read()
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    text = re.sub(r"//[^\n]*", " ", text)
    text = re.sub(r"\bfunction\b.*?\bendfunction\b", " ", text, flags=re.S)
    text = re.sub(r"\btask\b.*?\bendtask\b", " ", text, flags=re.S)
    out = {}
    for m in re.finditer(r"\bmodule\s+\\(\$\S+)\s*(?:#\s*\(.*?\)\s*)?\((.*?)\)\s*;(.*?)\bendmodule\b", text, re.S):
        name, body = m.group(1), m.group(3)
        ins, outs = set(), set()
        for st in body.split(";"):
            d = re.match(r"\s*(input|output|inout)\b(.*)$", st, re.S)
            if not d:
                continue
            decl = re.sub(r"\[[^\]]*\]", " ", d.group(2))
            # an initial value ("output reg Y = 1;", $initstate in the image's simlib.v) is not a port name
            decl = re.sub(r"=[^,]*", " ", decl)
            names = [x for x in re.split(r"[\s,]+", decl) if x and x not in ("reg", "wire", "signed", "logic")]
            (ins if d.group(1) == "input" else outs).update(names)
        if name in out and out[name] != (ins, outs):
            raise ValueError(f"{path}: module {name} declared twice with other ports")
        out[name] = (ins, outs)
    return out


def main(argv):
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    lst, dd = argv
    try:
        listed = {}
        for ln in open(lst).read().splitlines():
            if ln.strip() and not ln.startswith("#"):
                t, i, o = ln.split("\t")
                listed[t] = tuple(set() if x.strip() == "-" else set(x.split()) for x in (i, o))
        img = {}
        for f in ("simlib.v", "simcells.v"):
            img.update(modules(os.path.join(dd, f)))
    except (OSError, ValueError) as e:
        print(f"CELLTYPES FAIL {e}")
        return 1
    try:
        hdr = open(os.path.join(dd, "include", "kernel", "celltypes.h")).read()
    except OSError as e:
        hdr = ""
        print(f"CELLTYPES note: no celltypes.h ({e}); a listed type without a module is NOTFOUND")
    n = {"same": 0, "diff": 0, "header_only": 0, "notfound": 0}
    for t, (i, o) in listed.items():
        if t in img:
            ii, oo = img[t]
            if (ii, oo) == (i, o):
                n["same"] += 1
                continue
            n["diff"] += 1
            print(f"CELLTYPES DIFF {t}: listed in={' '.join(sorted(i)) or '-'} out={' '.join(sorted(o)) or '-'}; image "
                  f"in={' '.join(sorted(ii)) or '-'} out={' '.join(sorted(oo)) or '-'}")
        elif f"ID({t})" in hdr:
            n["header_only"] += 1
            print(f"CELLTYPES header_only {t}: no module in simlib.v/simcells.v, named in celltypes.h (ports not measured)")
        else:
            n["notfound"] += 1
            print(f"CELLTYPES NOTFOUND {t}: not a module of simlib.v/simcells.v, not named in celltypes.h")
    extra = sorted(t for t in img if t not in listed)
    print(f"CELLTYPES listed={len(listed)} same={n['same']} diff={n['diff']} header_only={n['header_only']} "
          f"notfound={n['notfound']} image_not_listed={len(extra)}: {' '.join(extra)}")
    if n["diff"] or n["notfound"]:
        print(f"CELLTYPES FAIL diff={n['diff']} notfound={n['notfound']}")
        return 1
    print("CELLTYPES OK")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

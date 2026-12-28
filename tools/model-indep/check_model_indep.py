#!/usr/bin/env python3
"""Reference-model independence check (design v1 §4 item 13; W2 plan r3 WP4).

The reference model must decode instructions from the isa.md bit map on its own and must not use the
single-source encoding library hw/isa (OCaml library protoemu_isa) or its golden tables; otherwise a defect in
the single source would be copied into the judge that is meant to catch it.

Usage: check_model_indep.py MODEL_DIR
Red (exit 1) on any of, anywhere under MODEL_DIR:
  - the library or module name protoemu_isa / Protoemu_isa (dune libraries, open, qualified names);
  - a path into hw/isa (copy_files, include, relative paths);
  - a symlink whose target resolves outside MODEL_DIR;
  - a file named like the single source's golden tables (golden_tw*.rle).
Prints one line per hit and PASS or FAIL. Exit 2 if MODEL_DIR is not a directory.
"""
import os
import re
import sys

PATTERNS = [
    (re.compile(r"\b[Pp]rotoemu_isa\b"), "uses the single-source library protoemu_isa"),
    (re.compile(r"hw/isa\b"), "refers to a path in hw/isa"),
]
GOLDEN = re.compile(r"golden_tw\d+\.rle$")


def main(argv):
    if len(argv) != 2 or not os.path.isdir(argv[1]):
        print("usage: check_model_indep.py MODEL_DIR (a directory)", file=sys.stderr)
        return 2
    root = os.path.realpath(argv[1])
    hits = []
    for d, dirs, files in os.walk(argv[1], followlinks=False):
        for name in dirs + files:
            path = os.path.join(d, name)
            rel = os.path.relpath(path, argv[1])
            if os.path.islink(path):
                target = os.path.realpath(path)
                if os.path.commonpath([root, target]) != root:
                    hits.append(f"{rel}: symlink to {target}, outside the model directory")
                continue
            if name in files and GOLDEN.search(name):
                hits.append(f"{rel}: golden table of the single source")
            if name not in files:
                continue
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    for n, line in enumerate(f, 1):
                        for pat, why in PATTERNS:
                            if pat.search(line):
                                hits.append(f"{rel}:{n}: {why}: {line.strip()[:120]}")
            except OSError as e:
                hits.append(f"{rel}: unreadable ({e})")
    for h in hits:
        print(h)
    print("FAIL" if hits else "PASS", f"({len(hits)} hits)")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

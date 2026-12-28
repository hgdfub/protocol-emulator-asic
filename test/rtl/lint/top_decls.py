#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Count the declarations of one module over Verilog files (product lint step, check 1; hw/README.md 9.1).

isa 9.2: the Tiny Tapeout tools find the top module by its `module` declaration and require it in exactly one
source file, however the declaration is written. A declaration is found on the text with comments removed
(`//` to the end of the line, `/* ... */`; line ends kept): the keyword `module` or `macromodule`, not preceded
by an identifier character [A-Za-z0-9_$], white space (line ends included), then NAME not followed by an
identifier character.
usage: top_decls.py NAME FILE...
Prints one line "DECL <file> <count>" per file with at least one declaration, then
"TOP-DECLS <total> in <files> files"; exit 0. Exit 2: usage error or a file that cannot be read."""
import re
import sys


def strip_comments(text):
    def blank(m):
        return re.sub(r"[^\n]", " ", m.group(0))
    # one pass, so that "//" inside a block comment and "/*" inside a line comment are both handled in order
    return re.sub(r"/\*.*?\*/|//[^\n]*", blank, text, flags=re.S)


def count(name, text):
    rx = re.compile(r"(?<![A-Za-z0-9_$])(?:module|macromodule)\s+" + re.escape(name) + r"(?![A-Za-z0-9_$])")
    return len(rx.findall(strip_comments(text)))


def main(argv):
    if len(argv) < 3 or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", argv[1]):
        print("usage: top_decls.py NAME FILE...", file=sys.stderr)
        return 2
    total = files = 0
    for path in argv[2:]:
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                n = count(argv[1], fh.read())
        except OSError as e:
            print(f"top_decls.py: cannot read {path}: {e}", file=sys.stderr)
            return 2
        if n:
            print(f"DECL {path} {n}")
            total += n
            files += 1
    print(f"TOP-DECLS {total} in {files} files")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

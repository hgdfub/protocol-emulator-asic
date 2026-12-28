#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""W6-A2 (role 甲, 2026-12-01): planted copies of a generated chip for the negative controls of check_t6p.py
(hw/README.md 22.8). Standard library only.

usage: plant_t6p.py IN.v OUT.v KIND [REG]
  rename REG     REG renamed to REG_x everywhere (a T6′ register the check no longer finds by name)
  noasync REG    REG's always block without "or negedge u_reset_sync$rs_sync" (no asynchronous reset)
  noclear REG    REG's synchronous clear condition replaced by 1'b0 (asynchronous reset only)
  resetval REG   REG's asynchronous reset value replaced by the complement of the constant (reset value not 0)
  rc REG         REG's D input XORed with uio_in (a pad path into a register that is not synchronizer stage 1)
  move_trace     every u_trace$ register renamed to u_trc$ (the trace port's registers outside u_trace$)
exit 0 = OUT.v written and different from IN.v; 1 = the edit did not apply; 2 = usage."""
import re
import sys

IDCH = r"A-Za-z0-9_$"


def block_span(text, reg):
    """(start, end) of the always block that writes reg"""
    m = re.search(r"^\s*" + re.escape(reg) + r"\s*<=", text, re.M)
    if not m:
        return None
    start = text.rfind("always @", 0, m.start())
    end = text.find("\n    end", m.start())
    if start < 0 or end < 0:
        return None
    return start, end


def edit_block(text, reg, f):
    span = block_span(text, reg)
    if span is None:
        return text
    s, e = span
    return text[:s] + f(text[s:e]) + text[e:]


def main(argv):
    if len(argv) not in (4, 5):
        print(__doc__)
        return 2
    src, dst, kind = argv[1], argv[2], argv[3]
    reg = argv[4] if len(argv) == 5 else None
    text = open(src).read()
    r = re.escape(reg) if reg else None
    if kind == "rename" and reg:
        out = re.sub(r"(?<![" + IDCH + r"])" + r + r"(?![" + IDCH + r"])", reg + "_x", text)
    elif kind == "noasync" and reg:
        out = edit_block(text, reg, lambda b: b.replace(" or negedge u_reset_sync$rs_sync", "", 1))
    elif kind == "noclear" and reg:
        out = edit_block(text, reg, lambda b: re.sub(r"(else\s*if \()[^)]+(\))", r"\g<1>1'b0\2", b, count=1))
    elif kind == "resetval" and reg:
        out = edit_block(text, reg, lambda b: re.sub(r"(==\s*0\)\s*" + r + r"\s*<=\s*)([^;]+);", r"\1~\2;", b, count=1))
    elif kind == "rc" and reg:
        def f(b):
            i = b.rfind(reg + " <=")
            j = b.find(";", i)
            return b[:j] + " ^ uio_in" + b[j:] if i >= 0 and j >= 0 else b
        out = edit_block(text, reg, f)
    elif kind == "move_trace":
        out = text.replace("u_trace$", "u_trc$")
    else:
        print(__doc__)
        return 2
    if out == text:
        print(f"plant_t6p: {kind} {reg or ''}: the edit did not apply")
        return 1
    with open(dst, "w") as fh:
        fh.write(out)
    print(f"plant_t6p: wrote {dst} ({kind} {reg or ''})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

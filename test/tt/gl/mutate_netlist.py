#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Stated bad netlists for the product gate-level test (W6-F1 item N6, 2026-12-01): the test must fail on them.

  miso-inv   the sg13cmos5l_buf_<n> cell whose X drives uo_out[7] (MISO) becomes sg13cmos5l_inv_<n> (A -> Y): every
             MISO bit is inverted, so P7 (MISO 0 when idle) and the identity walk both fail.
usage: mutate_netlist.py MUTANT IN.v OUT.v       prints "MUTANT <name> applied: <instance> ..." ; exit 0 applied,
       1 the pattern is not found exactly once (nothing written), 2 usage or IO (IN.v cannot be read or OUT.v cannot
       be written: one line "mutate_netlist: ...", nothing written; W6-F1c, 2026-12-02, blind case W6-E M07).
       Python standard library only."""
import re
import sys

BUF_TO_MISO = re.compile(r"sg13cmos5l_buf_(\d+)(\s+)(\S+)(\s*\(\s*)\.A\(([^()]*)\)(\s*,\s*)\.X\(uo_out\[7\]\)")


def miso_inv(text):
    hits = list(BUF_TO_MISO.finditer(text))
    if len(hits) != 1:
        return None, f"{len(hits)} sg13cmos5l_buf_* cells drive uo_out[7], want exactly 1"
    m = hits[0]
    new = f"sg13cmos5l_inv_{m.group(1)}{m.group(2)}{m.group(3)}{m.group(4)}.A({m.group(5)}){m.group(6)}.Y(uo_out[7])"
    return text[:m.start()] + new + text[m.end():], f"{m.group(3)} sg13cmos5l_buf_{m.group(1)} -> sg13cmos5l_inv_{m.group(1)}"


MUTANTS = {"miso-inv": miso_inv}


def main(argv):
    if len(argv) != 3 or argv[0] not in MUTANTS:
        print(f"usage: mutate_netlist.py {{{'|'.join(MUTANTS)}}} IN.v OUT.v")
        return 2
    try:
        with open(argv[1], encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as e:
        print(f"mutate_netlist: cannot read {argv[1]}: {getattr(e, 'strerror', None) or e}")
        return 2
    out, msg = MUTANTS[argv[0]](text)
    if out is None:
        print(f"MUTANT {argv[0]} NOT applied: {msg}")
        return 1
    try:
        with open(argv[2], "w", encoding="utf-8") as f:
            f.write(out)
    except OSError as e:
        print(f"mutate_netlist: cannot write {argv[2]}: {e.strerror or e}")
        return 2
    print(f"MUTANT {argv[0]} applied: {msg}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

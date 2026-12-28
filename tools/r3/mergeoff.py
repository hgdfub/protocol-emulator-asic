#!/usr/bin/env python3
"""W7-A5 calibration mutant "same-cycle merge off" (tape.md §5.4 L600-603; design v1:290; docs/plans/w7-a5/DESIGN.md
§5) of a generated chip view (the P view docs/plans/w7-a3/P/protoemu_chip.v): the recorder's pin-record delta
(hw/rtl/recorder.ml:171, delta = M ^ prev_m) is replaced by its lowest set bit, so a cycle in which several M bits
change is recorded as SHORT_PIN of the lowest one (I <= 2047; LONG_PIN with the full M when I > 2047), the others are
dropped; prev_m still follows the true M. The same rule as the reference-encoder mutant e4
(tools/ditto/test/mutants.py:20-22).

  mergeoff.py IN OUT
Exactly one line of IN must be 'assign _N = chip_m ^ u_recorder$rec_prev_m;' (else exit 1, nothing written).
Prints 'MERGEOFF wire=_N line=L in_sha256=.. out_sha256=..'."""
import hashlib
import re
import sys

PAT = re.compile(r"^(\s*assign (_\d+) = )chip_m \^ u_recorder\$rec_prev_m;\n$")


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    src, dst = argv
    raw = open(src).read()
    lines = raw.splitlines(keepends=True)
    hits = [(i, m) for i, x in enumerate(lines) for m in [PAT.match(x)] if m]
    if len(hits) != 1:
        print(f"MERGEOFF REFUSE: {len(hits)} lines match the delta assignment (one wanted)")
        return 1
    i, m = hits[0]
    d = "(chip_m ^ u_recorder$rec_prev_m)"
    lines[i] = f"{m.group(1)}{d} & (~{d} + 13'd1);   // W7-A5 calibration mutant: same-cycle merge off\n"
    out = "".join(lines)
    with open(dst, "w") as f:
        f.write(out)
    print(f"MERGEOFF wire={m.group(2)} line={i + 1} in_sha256={hashlib.sha256(raw.encode()).hexdigest()} "
          f"out_sha256={hashlib.sha256(out.encode()).hexdigest()}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

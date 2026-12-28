#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Standard-cell density D in the design v1 section 3.12 sense. Python standard library only.

  D = design__instance__area__stdcell / (design__core__area - design__instance__area__macros)

design__instance__area__stdcell is every placed non-fill, non-macro instance (logic, flip-flops, clock tree,
timing-repair / hold buffers, antenna cells); the denominator is the core minus the macro footprints, with no
halo subtracted (v1 3.12 lists "with 10 um halo" as a separate column). D is cross-checked against LibreLane's
design__instance__utilization__stdcell; a difference of more than 0.5 percentage points raises an ALARM,
because then the two definitions no longer agree and D must not be compared with v1 numbers until the
reason is known.

Usage: density.py RUN_DIR | metrics.json
Exit: 0 D computed and cross-check agrees; 1 ALARM (cross-check off by > 0.5 pp); 2 input error."""
import json
import math
import os
import sys

KEYS = ("design__instance__area__stdcell", "design__core__area", "design__instance__area__macros",
        "design__instance__utilization__stdcell")
TOL_PP = 0.5


class DensityError(Exception):
    pass


class Density:
    def __init__(self, stdcell, core, macros, util):
        self.stdcell, self.core, self.macros, self.util = stdcell, core, macros, util
        self.denominator = core - macros
        self.d = stdcell / self.denominator
        self.d_pct = 100.0 * self.d
        self.util_pct = 100.0 * util
        self.diff_pp = self.d_pct - self.util_pct
        self.alarm = abs(self.diff_pp) > TOL_PP

    def report(self):
        return "\n".join([
            f"D = {self.d_pct:.2f}%  ({self.d_pct:.4f}%)",
            f"    = stdcell {self.stdcell:g} / (core {self.core:g} - macros {self.macros:g} = {self.denominator:g}) um^2",
            f"cross-check: design__instance__utilization__stdcell = {self.util_pct:.4f}%, "
            f"difference {self.diff_pp:+.4f} pp, tolerance {TOL_PP} pp -> "
            + ("ALARM: definitions disagree" if self.alarm else "OK"),
        ])


def _num(m, k):
    if k not in m:
        raise DensityError(f"missing key {k}")
    v = m[k]
    if isinstance(v, bool) or not isinstance(v, (int, float)) or math.isnan(v) or math.isinf(v):
        raise DensityError(f"{k} = {v!r} is not a finite number")
    return v


def compute(m):
    if not isinstance(m, dict):
        raise DensityError("metrics is not a JSON object")
    stdcell, core, macros, util = (_num(m, k) for k in KEYS)
    if stdcell < 0 or macros < 0 or core <= 0:
        raise DensityError(f"negative area or empty core: stdcell {stdcell}, core {core}, macros {macros}")
    if core - macros <= 0:
        raise DensityError(f"core {core} - macros {macros} <= 0")
    return Density(stdcell, core, macros, util)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    p = argv[0]
    if os.path.isdir(p):
        p = os.path.join(p, "final", "metrics.json")
    try:
        with open(p, encoding="utf-8") as f:
            m = json.load(f)
        r = compute(m)
    except (OSError, ValueError, DensityError) as e:
        print(f"ERROR {p}: {e}")
        return 2
    print(f"metrics: {p}")
    print(r.report())
    return 1 if r.alarm else 0


if __name__ == "__main__":
    sys.exit(main())

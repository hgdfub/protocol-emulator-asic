#!/usr/bin/env python3
"""W11-JUDGE-D1 EM4305 reader judge (docs/plans/w11/judge-d1/PROFILE.md): one bench run -> verdict.json and one
'GC run=...' line. The columns and the code are d1judge.py's (shared by both protocols); the protocol's part is
em_spec.py (rows, bit strings, decoder texts) and em_bus.py (the spec-derived decode and timing checks).
usage: em_judge.py --dir RUNDIR --row 'ROW LINE' [--want W] [--no-sigrok]"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import d1judge  # noqa: E402

if __name__ == "__main__":
    sys.exit(d1judge.main("em4305", sys.argv[1:]))

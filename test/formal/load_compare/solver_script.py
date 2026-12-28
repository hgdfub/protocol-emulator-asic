#!/usr/bin/env python3
"""The yosys script that writes the netlist the solver gets (W7-M1c item 1; test/formal/README.md section 2.5).

usage: solver_script.py SMT2_YS OUT.il [RERUN.smt2] > SCRIPT.ys
  SMT2_YS  the script SBY ran to write the solver's model (OUT/JOB/JOB/model/design_smt2.ys; it reads design_prep.il,
           SBY's prepared model, and applies the last passes before write_smt2)
Prints SMT2_YS with its one write_smt2 command replaced by "write_rtlil OUT.il"; run the result with yosys in the
model directory and classify OUT.il with model_state.py. Run w7m1c-final2 showed that model/design.il is not that
netlist: SBY's prep removes further state (the recorder SRAM and the registers feeding only it), which the trace then
does not carry.
With RERUN.smt2 (W7-M1e, E6 case N36; README section 2.5) the write_rtlil is followed by SBY's own write_smt2 command
with RERUN.smt2 as its file name, so the runner can check that the rerun gives the solver's model byte for byte (the
netlist classified is then the netlist the solver got, not one from an edited or other script).
Exit 1 ("SOLVERYS FAIL <reason>") if SMT2_YS cannot be read or has not exactly one write_smt2 command, or (with
RERUN.smt2) if that command has no file name argument; 2 on a usage error.
"""
import sys


def main(argv):
    if len(argv) not in (2, 3):
        print(__doc__, file=sys.stderr)
        return 2
    src, out = argv[:2]
    try:
        lines = open(src).read().splitlines()
    except OSError as e:
        print(f"SOLVERYS FAIL {e}", file=sys.stderr)
        return 1
    hits = [i for i, ln in enumerate(lines) if ln.split()[:1] == ["write_smt2"]]
    if len(hits) != 1:
        print(f"SOLVERYS FAIL {src}: {len(hits)} write_smt2 commands, need exactly one", file=sys.stderr)
        return 1
    cmd = lines[hits[0]]
    lines[hits[0]] = f"write_rtlil {out}"
    if len(argv) == 3:
        w = cmd.split()
        if len(w) < 2 or w[-1].startswith("-"):
            print(f"SOLVERYS FAIL {src}: '{cmd.strip()}' names no file", file=sys.stderr)
            return 1
        lines.insert(hits[0] + 1, " ".join(w[:-1] + [argv[2]]))
    sys.stdout.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

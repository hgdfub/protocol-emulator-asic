#!/usr/bin/env python3
"""Offline self-test of load_compare/solver_script.py (W7-M1c item 1; test/formal/README.md section 2.5). No yosys.

solver_script.py turns the yosys script SBY ran to write the solver's model (OUT/JOB/JOB/model/design_smt2.ys) into
the same script with its one write_smt2 command replaced by "write_rtlil OUT.il", so the netlist the solver gets can be
classified (model_state.py). Cases (each must give the stated result):
  plain      a script like SBY's: every other line kept in order, write_smt2 replaced by write_rtlil OUT.il: exit 0
  none       no write_smt2 command: exit 1 (not the script that wrote the solver's model)
  two        two write_smt2 commands: exit 1 (ambiguous)
  nofile     the script does not exist: exit 1
  usage      wrong argument count: exit 2
W7-M1e (E6 case N36; README section 2.5): solver_script.py SMT2_YS OUT.il RERUN.smt2 keeps SBY's write_smt2 command
after the write_rtlil, with RERUN.smt2 as its file name (the runner compares it with the solver's model byte for byte):
  rerun        exit 0, output as plain plus "write_smt2 -wires RERUN.smt2"
  rerun_nofile write_smt2 without a file name argument: exit 1
  usage4       four arguments: exit 2
Run from the repository root (locally through tools/hostguard with -I). Prints "SOLVERYS OK|BAD <case>" and
"SOLVERYS SUMMARY ok=N bad=M"; exit 0 iff M = 0.
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(os.path.dirname(HERE), "load_compare", "solver_script.py")
SBY = """# running in x/model/
read_rtlil design_prep.il
hierarchy -smtcheck
delete */t:$print
formalff -assume
dffunmap
stat
write_smt2 -wires design_smt2.smt2
"""
WANT = """# running in x/model/
read_rtlil design_prep.il
hierarchy -smtcheck
delete */t:$print
formalff -assume
dffunmap
stat
write_rtlil /abs/solver.il
"""
WANT3 = WANT + "write_smt2 -wires /abs/rerun.smt2\n"


def run(args):
    r = subprocess.run([sys.executable, TOOL] + args, capture_output=True, text=True)
    return r.returncode, r.stdout


def main():
    ok = bad = 0
    d = tempfile.mkdtemp(prefix="solverys-")

    def put(name, text):
        p = os.path.join(d, name)
        open(p, "w").write(text)
        return p

    plain = put("plain.ys", SBY)
    none = put("none.ys", SBY.replace("write_smt2 -wires design_smt2.smt2\n", ""))
    two = put("two.ys", SBY + "write_smt2 other.smt2\n")
    cases = []
    rc, out = run([plain, "/abs/solver.il"])
    cases.append(("plain: exit 0", rc == 0))
    cases.append(("plain: output = the script with write_rtlil OUT.il in place of write_smt2", out == WANT))
    cases.append(("none: exit 1", run([none, "/abs/solver.il"])[0] == 1))
    cases.append(("two: exit 1", run([two, "/abs/solver.il"])[0] == 1))
    cases.append(("nofile: exit 1", run([os.path.join(d, "absent.ys"), "/abs/solver.il"])[0] == 1))
    cases.append(("usage: exit 2", run([plain])[0] == 2))
    # W7-M1e (E6 case N36; main ruling W7-75 (1)): the rerun also writes the solver's model again, so that the runner
    # can check that the rerun netlist is the netlist the solver got (the same write_smt2 output, byte for byte)
    rc, out = run([plain, "/abs/solver.il", "/abs/rerun.smt2"])
    cases.append(("rerun: exit 0", rc == 0))
    cases.append(("rerun: write_rtlil OUT.il, then SBY's write_smt2 command with RERUN.smt2 as its file", out == WANT3))
    nofile = put("nofile.ys", SBY.replace("write_smt2 -wires design_smt2.smt2", "write_smt2 -wires"))
    cases.append(("rerun_nofile: write_smt2 without a file name: exit 1",
                  run([nofile, "/abs/solver.il", "/abs/rerun.smt2"])[0] == 1))
    cases.append(("usage4: four arguments: exit 2", run([plain, "a", "b", "c"])[0] == 2))
    for name, good in cases:
        ok += good
        bad += not good
        print(f"SOLVERYS {'OK ' if good else 'BAD'} {name}")
    print(f"SOLVERYS SUMMARY ok={ok} bad={bad}")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

# SPDX-License-Identifier: Apache-2.0
"""Mutation check of tools/synth/test_check_reset_tree.py (author-chosen mutants = sanity only; role 丁 writes the
blind bad cases from tools/synth/check_reset_tree.md): each mutant of tools/synth/check_reset_tree.py must make the
unit tests fail. Ported from the spike's probe/hardcaml-spike/tools/tests/mutate_check_reset_tree.py (W4-K K2,
2026-11-21), the spike's mutants unchanged plus the product's (R5, default top). Bound: each unit-test run of a
mutant has a 120 s timeout; reaching it counts as KILLED (the tests did not pass).
Run: tools/hostguard/hostguard.sh python3 tools/synth/mutate_check_reset_tree.py"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "check_reset_tree.py")
MUTANTS = [
    ("unknown-cells-allowed", '''            problems.append(f"R0 {cname}: {kind} {c['type']} (not in the liberty, not an allowed blackbox)")''',
     '''            pass'''),
    ("latch-allowed", '''        if t.seq == "latch":''', '''        if False:'''),
    ("no-clear-allowed", '''            problems.append(f"R1 {cname}: {c['type']} has no asynchronous clear (T6: every flop a RESET_B type)")
            continue''', '''            continue'''),
    ("preset-unchecked", '''            if r != ("const", inactive):''', '''            if False:'''),
    ("tie-cell-not-constant", '''                if t is not None and t.const is not None:''', '''                if False:'''),
    ("buffers-not-followed", '''                if t is not None and t.is_buffer:
                    path.append(d[1])''', '''                if False:
                    path.append(d[1])'''),
    ("inverter-is-buffer", '''            self.is_buffer = self.functions.get(outs[0], "").replace(" ", "") == ins[0]''',
     '''            self.is_buffer = True'''),
    ("first-stage-d-unchecked", '''    first = [f for f in by_rst if root(conn(f, "D"))[0] == ("const", "1")]''', '''    first = list(by_rst)'''),
    ("second-stage-d-unchecked", '''        return [g for g in by_rst if g != f and q_pin(f) and root(conn(g, "D"))[0] == ("cell", f, q_pin(f))]''',
     '''        return [g for g in by_rst if g != f]'''),
    ("sync-clock-unchecked", '''            if r != ("port", clk_port, 0):''', '''            if False:'''),
    ("bypass-unreported", '''            problems.append(f"R3 {label(f)}: clear driven by the {rst_port} port directly (bypasses the synchroniser)")''',
     '''            pass'''),
    ("any-clear-source", '''        if rst_sync is not None and r == rst_sync:''', '''        if True:'''),
    ("rst-fanout-unchecked", '''        if not on_clear:''', '''        if False:'''),
    ("scopeinfo-with-connections-allowed", '''    scopeinfo = [n for n, c in cells.items() if c["type"] == "$scopeinfo" and not c.get("connections")]''',
     '''    scopeinfo = [n for n, c in cells.items() if c["type"] == "$scopeinfo"]'''),
    ("exit-0-on-fail", '''            print(f"  - {p}")
        return 1''', '''            print(f"  - {p}")
        return 0'''),
    ("r5-vacuous-unchecked", '''    if on_sync == 0:''', '''    if False:'''),
    ("r5-expect-flops-ignored", '''    if expect_flops is not None and n_ff != expect_flops:''', '''    if False:'''),
    ("r5-flops-counted-wrong", '''    n_ff = sum(1 for c in cells.values() if c["type"] in lib.cells and lib.cells[c["type"]].seq == "ff")''',
     '''    n_ff = len(flops) - 1'''),
    ("default-top-spike", '''    ap.add_argument("--top", default="tt_um_hgdfub_protoemu")''',
     '''    ap.add_argument("--top", default="protoemu_spike_core")'''),
]


def main():
    src = open(SRC).read()
    survived = 0
    for name, old, new in MUTANTS:
        if src.count(old) != 1:
            print(f"MUTANT {name}: INVALID (pattern found {src.count(old)} times)")
            survived += 1
            continue
        with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as fh:
            fh.write(src.replace(old, new))
            path = fh.name
        env = dict(os.environ, CHECK_RESET_TREE_IMPL=path)
        try:
            r = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", HERE, "-p", "test_check_reset_tree.py"],
                               env=env, capture_output=True, text=True, timeout=120)
        except subprocess.TimeoutExpired:
            os.unlink(path)
            print(f"MUTANT {name}: KILLED (unit tests timed out after 120 s)")
            continue
        os.unlink(path)
        failed = [l for l in r.stderr.splitlines() if l.startswith("FAIL:") or l.startswith("ERROR:")]
        nerr = sum(l.startswith("ERROR:") for l in failed)
        verdict = "KILLED" if r.returncode != 0 else "SURVIVED"
        survived += verdict == "SURVIVED"
        print(f"MUTANT {name}: {verdict} ({len(failed)} failing, {nerr} of them errors: {failed[0] if failed else '-'})")
    print(f"MUTATION SUMMARY mutants={len(MUTANTS)} survived_or_invalid={survived}")
    return 1 if survived else 0


if __name__ == "__main__":
    sys.exit(main())

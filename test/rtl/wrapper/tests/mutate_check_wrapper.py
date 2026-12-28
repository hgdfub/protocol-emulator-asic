# SPDX-License-Identifier: Apache-2.0
"""Mutation check of test_check_wrapper.py (author-chosen mutants = sanity only; product copy of the
spike's tools/tests/mutate_check_wrapper.py): each mutant of test/rtl/wrapper/check_wrapper.py must make
the unit tests fail. A mutant whose pattern is not found exactly once is INVALID (counted as a failure of
this script, never as a kill). Run: python3 test/rtl/wrapper/tests/mutate_check_wrapper.py
Prints one line per mutant and "MUTATION SUMMARY mutants=N survived_or_invalid=M"; exit 0 iff M = 0."""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "check_wrapper.py")
MUTANTS = [
    ("unknown-items-skipped", '''                raise Reject(f"line {tok[2]}: {tok[1]!r} not allowed in the wrapper (only wire, assign, instances)")''',
     '''                self.i += 1'''),
    ("operators-allowed", '''        raise Reject(f"line {tok[2]}: {tok[1]!r} not allowed in a wiring expression (no operators)")''',
     '''        self.take()
        return self.wexpr()'''),
    ("no-port-contract", '''        if ports != TT_PORTS:''', '''        if False:'''),
    ("any-directive", '''            raise Reject(f"line {line}: compiler directive {val} not allowed (could hide logic)")''',
     '''            while self.peek()[2] == line and self.peek()[0] != "eof":
                self.i += 1'''),
    ("many-modules", '''            if modules > 1:''', '''            if modules > 9:'''),
    ("any-instance", '''        if mod[1] != self.core:''', '''        if False:'''),
    ("comments-kept", '''    clean = strip_comments(text)
    toks = tokenize(clean)
    try:''', '''    clean = text
    toks = tokenize(clean)
    try:'''),
    ("exit-0-on-fail", '''            print(f"WRAPPER FAIL {a.wrapper}: {r}")
        return 1''', '''            print(f"WRAPPER FAIL {a.wrapper}: {r}")
        return 0'''),
    # connectivity rules (review M1)
    ("ena-rule-off", '''            if b[0] != "const" and resolve(b) == ("port", "ena", 0):''', '''            if False:'''),
    ("input-source-unchecked", '''            if got != ("port",) + want and got != ("port", "ena", 0):   # ena: reported above''',
     '''            if False:'''),
    ("output-source-unchecked", '''                if got != ("core", port, k):''', '''                if False:'''),
    ("multi-driver-allowed", '''        if len(ds) > 1:''', '''        if False:'''),
    ("unconnected-allowed", '''            problems.append(f"core port .{port} is not connected")''', '''            pass'''),
    ("width-unchecked", '''        if len(expr) != len(bits):''', '''        if False:'''),
    ("unknown-core-port-allowed", '''        if port not in CONTRACT:''', '''        if False:'''),
    ("alias-not-followed", '''                bit = (src[1], src[2])
                continue''', '''                return src'''),
    ("undeclared-allowed", '''            raise Reject(f"line {line}: undeclared net {name!r}")''', '''            return []'''),
    ("core-ports-extra-ignored", '''            problems.append(f"core port {name} {got} is not in the wrapper contract (it would stay unconnected)")''',
     '''            pass'''),
    ("core-ports-width-ignored", '''        elif got != want[name]:''', '''        elif False:'''),
    ("core-v-optional", '''    if not os.path.exists(core_v):''', '''    if False:'''),
    # product contract (isa 9.2): the spike's 5-bit uio_in_hi contract instead of the full uio_in
    ("spike-uio-contract", '''    "uio_in": ("input", [("uio_in", k) for k in range(8)]),''',
     '''    "uio_in_hi": ("input", [("uio_in", 3 + k) for k in range(5)]),'''),
    ("uio-bits-shifted", '''    "uio_in": ("input", [("uio_in", k) for k in range(8)]),''',
     '''    "uio_in": ("input", [("uio_in", (k + 1) % 8) for k in range(8)]),'''),
    ("default-core-spike", '''DEFAULT_CORE = "protoemu_chip"''', '''DEFAULT_CORE = "protoemu_spike_core"'''),
    ("param-override-unnamed", '''            elif tok[0] == "id" and self.peek(1)[1] == "#":''', '''            elif False:'''),
    # W4-A fix (2026-11-19; hw/README.md 6.2, 6.4)
    ("output-read-allowed", '''        if b[0] != "const" and p.nets[b[0]][2] == "output" and (line, b) not in seen_reads:''',
     '''        if False:'''),
    ("keywords-are-names", '''        if kind == "id" and val in KEYWORDS:''', '''        if False:'''),
    ("any-instance-name", '''        if itok[1] != CORE_INSTANCE:''', '''        if False:'''),
    ("second-instance-at-endmodule", '''                if instances:''', '''                if False:'''),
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
        env = dict(os.environ, CHECK_WRAPPER_IMPL=path)
        r = subprocess.run([sys.executable, os.path.join(HERE, "test_check_wrapper.py")],
                           env=env, capture_output=True, text=True, timeout=300)
        os.unlink(path)
        failed = [l for l in r.stderr.splitlines() if l.startswith("FAIL:") or l.startswith("ERROR:")]
        verdict = "KILLED" if r.returncode != 0 else "SURVIVED"
        survived += verdict == "SURVIVED"
        print(f"MUTANT {name}: {verdict} ({len(failed)} failing: {failed[0] if failed else '-'})")
    print(f"MUTATION SUMMARY mutants={len(MUTANTS)} survived_or_invalid={survived}")
    return 1 if survived else 0


if __name__ == "__main__":
    sys.exit(main())

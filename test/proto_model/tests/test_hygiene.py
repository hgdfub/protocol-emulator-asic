#!/usr/bin/env python3
"""Run-hygiene note classification of test/proto_model/run_matrix.py (W3 WP8b B7; sub-plan section 7 ruling Q7):
a run fails hygiene on any model note except exactly the two per-use reports of isa 5.10.6 (isa:4235 "every INBC",
isa:4248 "a JMP in a timeout slot (informational)"; texts of model/src/model.ml:632 and :628), matched on the
note's exact text; each run reports their counts. OP_REJ notes and the open-drain push-pull note keep their own
columns. Pure Python (no model): PASS/FAIL lines, SUMMARY, exit 1 on any failure.

usage: python3 -B test/proto_model/tests/test_hygiene.py      (HYG_IMPL=DIR: run_matrix.py from DIR, the mutants)
"""
import os
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "judges"))
if os.environ.get("HYG_IMPL"):            # tests/mutants_hygiene.py: a directory with a mutated run_matrix.py
    sys.path.insert(0, os.environ["HYG_IMPL"])
import run_matrix  # noqa: E402

INBC = "cycle 484: model: core0: every INBC is reported: it consumes a pending tick (isa 5.10.6)"
SLOT = "cycle 1311: model: core0: JMP in a timeout slot: the timeout path pays 1 cycle (J = 1; isa 5.10.6)"
SLOT2 = "cycle 77: model: core2: JMP in a timeout slot: the timeout path pays 2 cycle (J = 2; isa 5.10.6)"
TOGGLE = "cycle 900: model: core0: toggle limit: vp0 out latch written 1 and 0 in adjacent retire cycles (isa 10.10)"
WAITINV = "cycle 12: model: core1: WAIT on inverted TICK (isa 5.10.6)"
OVR = "cycle 30: model: core0: tick overrun (a merged tick was consumed)"
REJ = "cycle 400: OP pop 0 rejected by the boundary (OP_REJ, isa A.8)"
OD = ("cycle 5: open-drain pad uio_in_2 is driven 1 push-pull by the chip (uio_oe = uio_out = 1; wired-AND "
      "contention): the loop takes the external level")
NEAR = [INBC + " (twice)", INBC.replace("every INBC", "every INB"),
        SLOT.replace("(J = 1;", "(J = 2;"), SLOT.replace("informational", "x") + " extra",
        "cycle 3: model: core0: every INBC is reported"]

RESULTS = []


class Check(Exception):
    pass


def eq(what, got, want):
    if got != want:
        raise Check(f"{what}: got {got!r}, want {want!r}")


def test(name, f):
    try:
        f()
        RESULTS.append((name, None))
    except Check as e:
        RESULTS.append((name, str(e)))
    except Exception as e:  # noqa: BLE001
        RESULTS.append((name, f"exception {e!r}"))


def counts(notes):
    f = getattr(run_matrix, "per_use_counts", None)
    return f(notes) if f else {}


def t_two_per_use_reports_pass():
    rej, mw, od = run_matrix.notes_split([INBC, INBC, SLOT, SLOT2])
    eq("model-warning column with only the two isa 5.10.6 per-use reports", mw, [])
    eq("no OP_REJ", rej, [])
    eq("no od note", od, [])


def t_other_model_notes_fail():
    for n in (TOGGLE, WAITINV, OVR):
        rej, mw, od = run_matrix.notes_split([INBC, n, SLOT])
        eq(f"model-warning column for {n[:40]}...", mw, [n])


def t_exact_text_only():
    for n in NEAR:
        rej, mw, od = run_matrix.notes_split([n])
        eq(f"a near-miss of the per-use texts stays red: {n[:70]}", mw, [n])


def t_rej_and_od_columns():
    rej, mw, od = run_matrix.notes_split([REJ, OD, INBC])
    eq("OP_REJ column", rej, [REJ])
    eq("od column", od, [OD])
    eq("model-warning column", mw, [])


def t_counts_reported():
    eq("per-use counts", counts([INBC, INBC, SLOT, TOGGLE, SLOT2, REJ]),
       {"every INBC": 2, "JMP in a timeout slot": 2})
    eq("per-use counts of a run without them", counts([TOGGLE]), {"every INBC": 0, "JMP in a timeout slot": 0})


def main():
    for name, f in (("hygiene.two_per_use_reports_pass", t_two_per_use_reports_pass),
                    ("hygiene.other_model_notes_fail", t_other_model_notes_fail),
                    ("hygiene.exact_text_only", t_exact_text_only),
                    ("hygiene.rej_and_od_columns", t_rej_and_od_columns),
                    ("hygiene.counts_reported", t_counts_reported)):
        test(name, f)
    bad = 0
    for name, err in RESULTS:
        print(f"{'PASS' if err is None else 'FAIL'} {name}" + (f": {err}" if err else ""))
        bad += err is not None
    print(f"SUMMARY: {len(RESULTS)} tests, {len(RESULTS) - bad} passed, {bad} failed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

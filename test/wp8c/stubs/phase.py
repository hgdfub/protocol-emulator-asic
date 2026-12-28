"""RED STUB of test/wp8c/phase.py (W3 WP8c): the same API, no behaviour. Every function returns a value of the
right type that is wrong, so that test/wp8c/test_phase.py goes red by assertion, not by exception:
  PHASE_IMPL=test/wp8c/stubs python3 test/wp8c/test_phase.py [--image WORK]
"""
PAD_MASK = 0


def shift_events(pads, delta_ns):
    return list(pads)


def predicted_shift(o, phi, period):
    return 0


def v_changes(vs, bit, first=3):
    return []


def compare(chip_rows, la_rows, bit):
    return {"v_cycles": 0, "q_cycles": 0, "pad_cycles": 0, "first_q": -1, "shifts": [], "edges": 0}


def trace_shift(meta):
    return -1


def read_trace(path):
    return {"period": 0, "rows": [], "meta": [], "shift": -1}


def parse_replay(text):
    return {"cycles": -1, "mismatches": -1, "clean": None, "checkpoints": None}


def uart_stimulus(clk):
    return [(0, "ui_in_3", 0)], {"bit_ns": 0, "edges": 0, "expected_words": [], "last_ns": 0}


def turnaround_stimulus(clk):
    return [], {"edges": 0}


def design_id():
    return ""


def family(program, clk, work):
    return {"lines": [], "pads": [], "bit": -1, "n_edges": -1}


def cell_problems(cell):
    return []


def jumps(rows):
    return [None]


def sweep(fam, work, did, registry, os_=None, phis=None, slices=None):
    return {"cells": [], "chip_replays": {}, "problems": ["stub"], "words": {}}


def main(argv):
    print("phase.py stub: no behaviour")
    return 1

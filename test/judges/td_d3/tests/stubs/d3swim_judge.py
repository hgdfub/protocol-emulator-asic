"""Stub (red run of tests/test_td_d3.py): a judge that passes everything."""
COLS = ("rc", "sig", "seq", "tim", "drv", "rx", "hyg")
PAD = 0


def view(pw):
    return {"line": [(0, 1)], "end": 0}


def judge(pw, row, result, plan, sig):
    return {c: ("PASS", []) for c in COLS}, {"counts": {}, "times_ns": {}}


def hostcal_view(pw, result):
    return pw, result, {}

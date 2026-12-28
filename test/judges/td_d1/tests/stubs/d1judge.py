"""Stub (red run of tests/test_td_d1.py): every function returns an empty or zero value."""


def sig_start(ch):
    return 0


def sig_expected(proto, row, pw):
    return []


def sig_texts_or_error(proto, pw, d, row, run=None):
    return None


def judge(proto, pw, row, result, plan, texts):
    return {"rc": ("PASS", [])}, {}

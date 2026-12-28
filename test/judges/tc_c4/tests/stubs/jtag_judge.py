"""Stub (red run of tests/test_tc_c4.py): every function returns an empty or zero value."""


def judge(pw, row, result, plan, sig):
    return {"rc": ("PASS", [])}, {}


def sig_parse(lines):
    return {"states": [], "tdi": [], "tdo": []}


def rx_decode(words, fmt):
    return [], []


def hostcal_view(pw, result):
    return pw, result, {}


def main(argv):
    return 0

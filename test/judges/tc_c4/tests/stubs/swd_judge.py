"""Stub (red run of tests/test_tc_c4.py): every function returns an empty or zero value."""


def judge(pw, row, result, plan, texts, ref=None):
    return {"rc": ("PASS", [])}, {}


def ref_wire(row):
    return {}, 0


def sig_findings(texts, want):
    return []


def sig_parse(lines):
    return []


def rx_decode(words, fmt):
    return [], []


def hostcal_view(pw, result):
    return pw, result, {}


def main(argv):
    return 0

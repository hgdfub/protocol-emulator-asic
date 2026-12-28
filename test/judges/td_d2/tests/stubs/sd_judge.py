"""Stub (red run of tests/test_td_d2.py): every function returns an empty or zero value."""
PD = ANN = ""


def view(pw):
    return {}


def tokenize(v):
    return [], [], []


def judge(pw, row, result, plan, sig):
    return {"rc": ("PASS", [])}, {}


def sig_parse(lines):
    return []


def sig_expect(exp):
    return []


def sig_findings(got, exp):
    return []


def hostcal_view(pw, result):
    return pw, result, {}


def main(argv):
    return 0


def main_findings(d, row, result, plan, end_ns, hostcal):
    return []

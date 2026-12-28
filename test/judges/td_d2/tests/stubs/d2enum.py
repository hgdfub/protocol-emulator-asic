"""Stub (red run of tests/test_td_d2.py): every function returns an empty or zero value."""
SPACE = {"sd": ("0", 1), "iec": ("0", 1)}
KINDS = ()
OUTC = ()


class Proto:
    def __init__(self, name):
        self.name = name

    def base(self, row):
        return {"info": {"phases": []}, "log": {}, "pops": []}

    def run(self, row, fault=None, t_max=None):
        return {"cols": [], "log": {}, "pops": []}


def norm(log):
    return {}


def sd_states(row):
    return {}, []


def iec_steps(row):
    return []


def enumerate_proto(name, lists=None, space=None):
    return {"points": [], "rows": []}


def result(name):
    return {"points": [], "rows": []}


def counts(res):
    return {}


def part2():
    return []


def main(argv=None):
    return 0

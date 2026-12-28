"""Stub (red run of tests/test_td_d3.py): every function returns an empty or zero value."""
REF_RX, REF_TX, POINTS, PHASES = {}, {}, [], []


class RowError(ValueError):
    pass


def parse_row(line):
    return {"key": line.split()[0], "plan": "", "line": line, "steps": [], "sw": {}, "mem": {}, "want": "pass",
            "budget": None}


def frame_bits(kind, val, bad=False):
    return []


def data_bits(byte):
    return []


def frames(step):
    return []


def mem_default(a):
    return 0


def check_rx_format(fmt):
    return []


def check_tx_format(fmt):
    return []


def classify(w, fmt):
    return None


def rx_word(cls, val, fmt):
    return 0


def rx_findings(pops, exp, fmt):
    return []


class Memory:
    def __init__(self, init=None):
        self.errors = []

    def feed(self, cls, val):
        return None


class Service:
    def __init__(self, rx_format, tx_format, init=None):
        self.errors, self.pushes = [], []

    def word(self, w):
        return []

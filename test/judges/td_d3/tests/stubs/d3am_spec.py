"""Stub (red run of tests/test_td_d3.py): every function returns an empty or zero value."""
POINTS, PHASES, TABLE = [], [], {"TH0": (0, 0, 0), "Tgo": (0, 0, 0)}


class RowError(ValueError):
    pass


def parse_row(line):
    return {"key": line.split()[0], "plan": "", "line": line, "steps": [], "sw": {}, "want": "pass", "budget": None}


def checksum(h, t):
    return 0


def bits40(h, t):
    return []


def tx_words(row):
    return []


def rx_words(row):
    return []

"""Stub (red run of tests/test_tc_c1.py)."""
PROFILES = {}


def pid(i):
    return i


def parity_ok(p):
    return True


def sum_with_carry(bs):
    return 0


def frame_checksum(p, d):
    return 0


def parse_row(line):
    return {"key": line.split()[0], "gl": False}


def schedule(row, t0):
    return [], 0


def expect(row):
    return {"chip": [], "col": [], "tokens": [], "rx": []}


def sig_tokens(kind, p, b, a):
    return []

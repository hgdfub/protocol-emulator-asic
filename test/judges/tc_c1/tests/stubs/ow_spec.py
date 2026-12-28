"""Stub (red run of tests/test_tc_c1.py)."""
PROFILES = {"nom": {}, "fast": {}, "slow": {}}


def crc8(bs):
    return 0


def parse_row(line):
    return {"key": line.split()[0], "gl": False}


def schedule(row, t0):
    return [], 0


def expect(row):
    return {"slots": [], "rx": [], "texts": []}

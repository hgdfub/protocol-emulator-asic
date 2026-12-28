"""Stub (red run of tests/test_gd_smbus.py): every function returns an empty or zero value."""
T2 = {}


def crc8(data):
    return 0


def is_word(cmd):
    return False


def parse_txn(s):
    return {}


def parse_row(line):
    return {"key": "", "plan": "", "addr": 0, "want": "pass", "ab": None, "ref_target": False, "txns": []}


def messages(row):
    return []


def expect(row):
    return {"msgs": [], "tokens": [], "rx": []}

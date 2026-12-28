"""Stub (red run of tests/test_tc_c3.py): every function returns an empty or zero value."""
RATES = {}


def parse_row(line):
    return {"key": line.split()[0], "plan": "", "line": line, "frames": [], "rate": 0, "bit": 0, "tq": 0, "ab": None,
            "crc_host": False, "want": "pass"}


def crc15(bits):
    return 0


def body_bits(ident, data):
    return []


def stuff(bits):
    return [], []


def frame(ident, data):
    return {"id": 0, "dlc": 0, "data": [], "crc": 0, "raw": [], "wire": [], "is_stuff": []}


def expect(row):
    return {"frames": [], "rx": []}


def push_bits(row):
    return []


def tx_words(fmt, ident, data):
    return []


def fmt_findings(fmt):
    return []


def fmt_uses_crc(fmt):
    return False

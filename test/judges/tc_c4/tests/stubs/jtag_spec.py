"""Stub (red run of tests/test_tc_c4.py): every function returns an empty or zero value."""
IDCODE = 0
SETUP_MIN = 0
NEXT = {}


class Tap:
    state = ""

    def rise(self, tms, tdi):
        return {}

    def drive(self):
        return 0


def parse_row(line):
    return {"key": "", "plan": "", "line": line, "cyc": [], "tck_ns": 0, "want": "", "ab": 0}


def timeline(row):
    return [(0, 0, 0)] * 64


def expect(row):
    return {"cyc": [], "scans": [], "rx": None, "sig_tdo": [], "sig_tdi": [], "sig_states": []}

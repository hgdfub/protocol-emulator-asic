"""Stub (red run of tests/test_tc_c4.py): every function returns an empty or zero value."""
DPIDR = 0


class DpWire:
    writes = None

    def rise(self, bit):
        return 0


def req_bits(apndp, rnw, a):
    return []


def parity32(v):
    return 2


def parse_row(line):
    return {"key": "", "plan": "", "line": line, "swclk_ns": 0, "want": "", "ab": 0}


def expect(row):
    return {"cyc": [], "steps": [], "rx": None, "sig": [], "answers": []}

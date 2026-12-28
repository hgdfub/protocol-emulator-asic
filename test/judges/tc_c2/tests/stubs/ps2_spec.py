"""Stub (red run of tests/test_tc_c2.py): every function returns an empty or zero value."""
US = 1000


def parity(b):
    return 0


def frame_bits(b, par_ok=True):
    return []


def parse_row(line):
    return {"key": line.split()[0], "plan": "", "line": line, "steps": [], "half_us": 40, "inh0_us": 0, "ab": None,
            "want": "pass", "wait_us": 0}


def expect(row):
    return {"frames": [], "rx": [], "tx_fifo": []}

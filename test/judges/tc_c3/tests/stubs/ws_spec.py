"""Stub (red run of tests/test_tc_c3.py): every function returns an empty or zero value."""


def parse_row(line):
    return {"key": line.split()[0], "plan": "", "line": line, "frames": [], "t": (0, 0, 0, 0), "gap_us": 0, "ab": None,
            "want": "pass"}


def expect(row):
    return {"frames": [], "rx": [], "din_sig": [], "dout_sig": []}

"""Stub (red run of tests/test_tc_c2.py): every function returns an empty or zero value."""
NBITS = 64


def parse_frame(tok):
    return {}


def frame_bits(fr):
    return []


def parse_row(line):
    return {"key": line.split()[0], "plan": "", "line": line, "frames": [], "phyad": 0, "mdc_ns": 0, "ab": None,
            "want": "pass"}


def expect(row):
    return {"frames": [], "rx": [], "regs_end": {}}

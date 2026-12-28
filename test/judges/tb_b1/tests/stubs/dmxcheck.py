"""RED STUB of dmxcheck: no findings, no packets."""


def parse(view, end):
    return {"pre_low": [], "packets": []}


def check(lines, row, end):
    return {"findings": [], "packets": [], "bit_ns": None, "breaks_ns": []}

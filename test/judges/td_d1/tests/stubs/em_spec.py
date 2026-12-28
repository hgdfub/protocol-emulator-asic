"""Stub (red run of tests/test_td_d1.py): every function returns an empty or zero value."""


def parse_row(line):
    t = line.split()
    return {"key": t[0], "line": line, "cmds": [{}], "want": "pass", "sig": True, "per": 320}


def wire_bits(cmd):
    return []


def raw_bits(cmd):
    return []


def pu(per):
    return 0


def pause(cmd, per):
    return 0


def length(cmd, row):
    return 0


def timeline(row):
    return {"push": [], "start": [], "end": [], "run_end": 0}


def tx_words(fmt, row, cmd):
    return []


def sig_pd(row):
    return ""


def sig_texts(row, tight=()):
    return []


def sig_texts_bits(cmds, tight=()):
    return []

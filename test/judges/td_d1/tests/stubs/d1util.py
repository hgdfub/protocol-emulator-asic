"""Stub (red run of tests/test_td_d1.py): every function returns an empty or zero value."""
TOL = 0
FIRST_START_CYCLES = 0


def verdict(cols, want):
    return ("PASS", True, [])


def vcd_text(ch, end, start=0):
    return ""


def tx_words(fmt, env, bits, fields, srcs):
    return []


def timeline(pu, lens, pauses, queued, tail):
    return {"push": [], "start": [], "end": [], "run_end": 0}


def at(ch, t):
    return 0

"""W7-A3 stated bad implementation of test/rec/gcjudge_rec.py for test_s21.py's red run: no S21 exemption (the c6
pad view is the view itself at every k_trace)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
for _d in ("test/judges",):
    sys.path.insert(0, os.path.join(REPO, _d))
import pads  # noqa: E402,F401

TRACE_PADS = ("uo_out_0", "uo_out_1", "uo_out_2", "uo_out_3", "uo_out_5")


def s21_wave(wave, k_trace):
    return wave


def install(k_trace):
    return pads.toggle_violations

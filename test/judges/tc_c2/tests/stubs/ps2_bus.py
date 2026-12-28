"""Stub (red run of tests/test_tc_c2.py): every function returns an empty or zero value."""


def view(pw):
    return pw


def decode(bw):
    return {"segments": [], "frames": [], "host_pulls": []}


def ftext(f):
    return ""


def check(bw, pw, row):
    return {"seq": [], "tim": [], "drv": [], "harness": [], "info": {}}

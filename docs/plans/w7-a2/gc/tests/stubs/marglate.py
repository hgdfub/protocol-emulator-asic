"""red stub of marglate (same API, no behaviour)"""
NAMES = ("late_in", "late_out")


def params(name, d):
    return {"setting": name, "sample": "edge", "sample_offset_ps": 0, "t_io_ps": 0}


def describe(p, seed):
    return "stub"


def verdict(h0_path, paths):
    return True, "GCLATE SUMMARY verdict=OK"

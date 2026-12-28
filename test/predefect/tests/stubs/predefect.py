# RED STUB of test/predefect/predefect.py (W3-P): same names, no behaviour (empty or zero values, never raises).
CONFIG = {20: {"E": 0, "L": 0, "H": 0, "nco_h": 0, "nco_per": 0}, 25: {"E": 0, "L": 0, "H": 0, "nco_h": 0, "nco_per": 0}}


def shadow_source(src):
    return src


def expected_cycle(t_rise_ns, clk):
    return 0


def expected_latch(clk, t_rise_ns):
    return {}


def init_lag(clk):
    return 0


def start_time(scl, sda):
    return 0


def first_scl_rise_after_start(scl, sda):
    return 0


def scl_fall_after_start(scl, sda, n):
    return 0


def pad_events(scl, sda, offset_ns):
    return []


def compare_latch(got, exp):
    return []


def compare_empty(export):
    return []

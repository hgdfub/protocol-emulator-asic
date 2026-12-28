"""RED STUB of test/usb_model/u4.py (same API for the pure functions, no behaviour)."""


def with_clkrec_adv(text, adv):
    return text


def jk_transitions(ev):
    return []


def pair_skews(ev, max_ns=None):
    return []


def skew_events(ev, skew_ns, late="uio_in_1", only=None):
    return ev


def se0_intervals(ev):
    return []


def set_se0_width(ev, t_start, width_ns):
    return ev


def shift_events(ev, dt):
    return ev


def script_events(text):
    return {}


def with_events(text, ev):
    return text


def truncate(text, n, period):
    return text


def post_eop_path(states, wait_word, ctl_words):
    return {"d": 0, "ctl": 0, "cycles": 0, "pcs": []}


def pass_range(values, passes, ref):
    return None


def runs(values):
    return []


def sweep_summary(rows):
    return {}


def fail_band(rows):
    return {}


def nco_trace(states, p, adv):
    return []


def limit_search(f, hi, coarse, fine):
    return None, None, []


def tick_rows(states, p, adv, v):
    return []


def first_divergence(a, b, keys):
    return -1

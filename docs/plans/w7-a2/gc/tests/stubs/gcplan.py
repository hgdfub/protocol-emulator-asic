"""red stub of gcplan (same API, no behaviour): the offline tests must fail on it"""
MARGIN, GC_SEED = 8, 20261206


def ceil_div(a, b):
    return 0


def shift_cycles(s_r, s_m, margin=MARGIN):
    return 0


def shift_stim(stim, dns):
    return stim


def start_cycle(c0_rel, nbits, d_sck_ps, clk_ps, t_css=8, d_spi=8, t_host_ps=25000):
    return 0


def event_script(clk, ops):
    return f"period {clk}\nrun 1\n"


def gate(listed, verdicts):
    return {"listed": len(listed), "pass": len(listed), "fail": 0, "skip": 0, "extra": 0, "fails": [], "skips": [],
            "extras": []}, True

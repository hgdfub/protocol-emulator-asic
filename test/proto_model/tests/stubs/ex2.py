"""RED STUB of test/proto_model/ex2.py (same API, no behaviour): never selects, never a finding."""
M_C_CYCLES = 0


def select(line, t0_ns, chip, sigrok, samplerate=10**9):
    return {"selected": False, "reasons": [], "t0_ns": t0_ns, "D_ns": None, "s_stop_max_ns": None, "lower_ns": None,
            "margin_lower_ns": None, "break_min": None, "D_samples": None, "margin_upper_samples": None}


def judge_segment(line, frames, rows, chip, n, parity, bit_ns, samplerate=10**9):
    return [], [], [select(line, f["start_ns"], chip, None) for f in frames]


def main(argv):
    return 0

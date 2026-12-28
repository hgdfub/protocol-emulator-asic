"""RED STUB of test/proto_model/hostops.py (same API, no behaviour): no slots, no OPs."""
D, C_BYTES, T_CSS, G = 8, 2, 8, 12


def frame_slots(t0, n, d=D, c=C_BYTES, t_css=T_CSS, g=G):
    return {"t0": t0, "snapshot": 0, "push": [0] * n, "pop": [0] * n, "last_sck": 0, "period": 0, "next": 0}


def schedule(frames, count_at, depth=8):
    return [], []


def op_lines(ops):
    return []


def _with_run(lines, n):
    return list(lines)


def _truncate(script, cycle):
    return script


class ModelCounter:
    def __init__(self, base, out_dir, tag="count", runner=None):
        self.calls = 0

    def __call__(self, cycle, core, fifo, ops):
        return 0

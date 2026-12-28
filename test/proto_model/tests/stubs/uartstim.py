"""RED STUB of test/proto_model/uartstim.py (same API, no behaviour)."""


def parity_of(value, n, parity):
    return 0


def frame_cells(value, n, parity, stop_bits):
    return []


def author_frame(value, n, parity, stop_bits, bit_ns, kind="good", margin_bits=1, low_ns=None):
    return [], 0


def stream(frames, bit_ns, t0=0, idle_before_ns=0):
    return [(0, 1)], []


def line_from_vcd(path, name):
    return [(0, 1)], 0


def pad_events(changes, pad, offset_ns=0):
    return [(0, pad, 1)]


def merge(*lines):
    return [(0, 1)]


def c7_frames(changes, n, parity, bit_ns, t_from=0, t_to=None):
    return []


def cocotb_baud(bit_ns):
    return 1.0


def cocotb_values(values, n, parity):
    return list(values), n

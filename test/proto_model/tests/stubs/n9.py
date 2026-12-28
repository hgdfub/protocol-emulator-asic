"""RED STUB of test/proto_model/n9.py (same API, no behaviour): never a finding."""


def sigrok_uart_rows(vcd_path, baud, n, parity):
    return []


def uart_options(baud, n, parity):
    return {}


def pd_break_min(sigrok, samplerate=10**9):
    return 0


def pd_stop_sample(t0, sigrok, samplerate=10**9):
    return 0


def ex2_clause_b_findings(rows, t0, sigrok, samplerate=10**9):
    return []


def stim_uart_findings(rows, frames, n, parity, bit_ns):
    return []


def peer_i2c_findings(view, mode):
    return []


def peer_spi_findings(view, spi, clk_ns):
    return []


def outer_side_findings(pad_wave, view, pins):
    return []


def split_glitch_rows(rows, glitch_starts, frame_starts):
    return list(rows), []

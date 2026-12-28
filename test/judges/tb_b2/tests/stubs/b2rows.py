"""RED STUB of b2rows (offline red run): no rows, every derivation empty."""


def load(path):
    return {}


def validate_row(rid, row):
    return None


def snap(t):
    return t


def nec_words(addr, cmd):
    return [addr, cmd]


def nec_rx_expected(row):
    return []


def nec_tx_pushes(row):
    return []


def nec_tx_expected(row):
    return []


def stimulus(row):
    return {}, []


def pad_changes(row, s_ns):
    return {}


def wiegand26(fc, ident, flip=()):
    return ""


def wg_words(bits):
    return []


def wg_expected(row):
    return []


def wg_window(row):
    return (0, 0)


def wg_bitwidth(row):
    return 1


def quad_plan(row):
    return {"changes": [], "reads": [], "steps": 0, "doubles": [], "cursor": 0}


def quad_expected(row):
    return []


def pulse_expected(row, depth=None):
    return []

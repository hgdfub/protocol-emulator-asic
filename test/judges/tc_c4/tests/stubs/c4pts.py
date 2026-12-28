"""Stub (red run of tests/test_tc_c4.py): every function returns an empty or zero value."""
OLD_J, OLD_S = 0, 0
T_CHIPS = ()
RATES = ()
QVALS = ()
FAULT_MODEL = ""
REDUCTIONS = ()
MEASURED = {}
BEHAVIOURS = ()
RTI = TLR = PWR = ""


def feed(proto, row, mut=None, log=None):
    return (), ()


def kill(proto, mut, row):
    return []


def in_scope(row):
    return [], 0


def jtag_space():
    return set(), set()


def chips(proto):
    return []


def n_points(proto):
    return 0


def prove_equiv(m):
    return 0


def same_result(m):
    return None


def jtag_limit(m):
    return None


def swd_limit(m):
    return None


def behaviour(proto, m):
    return ""


def key_of(proto, m):
    return ()


def is_fast(proto, row):
    return False


def shape(row):
    return ""


def run(repo, lists=None):
    return []


def testers(repo, lists=None):
    return []


def render(res, tst, ls):
    return ""


class PTap:
    def __init__(self, fz=None):
        self.state = ""

    def rise(self, tms, tdi):
        return {"update_ir": None}

    def drive(self):
        return None

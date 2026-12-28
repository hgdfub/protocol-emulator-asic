"""The stated bad implementation of tools/ditto/rtl/w3set.py for the red run of tools/ditto/rtl/test/test_w3set.py
(W3SET_IMPL=tools/ditto/rtl/test/stubs): the names exist, nothing is implemented."""


class Refuse(Exception):
    pass


class ScriptError(Exception):
    pass


PAD_NAMES = [f"ui_in_{i}" for i in range(5)] + [f"uio_in_{i}" for i in range(8)]


def translate(text, name, sdir=".", source=None, drop_raw7=False):
    raise NotImplementedError("stub")


def w3runs(table):
    raise NotImplementedError("stub")


def main(argv):
    raise NotImplementedError("stub")

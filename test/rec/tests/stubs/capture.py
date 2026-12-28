"""Stub for the red run of tests/test_offline.py (REC_IMPL=test/rec/tests/stubs): the interface only."""


class Pins:
    def __init__(self, *a):
        raise NotImplementedError("capture.Pins")


def write_pins(path, cols):
    raise NotImplementedError("capture.write_pins")


def read_pins(path):
    raise NotImplementedError("capture.read_pins")


def spi_frames(ui, uo):
    raise NotImplementedError("capture.spi_frames")

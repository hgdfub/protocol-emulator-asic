"""RED STUB of b1rows (tests/test_b1.py with B1_IMPL=tests/stubs): accepts every row, schedules nothing."""
import json


def validate_row(rid, row):
    return None


def load(path):
    return json.load(open(path))["rows"]


def spi_period_ns(sck_hz):
    return int(1e9 / sck_hz)


def spi_master(row, s_ns):
    return {"P": 0, "sck": [(0, 0)], "mosi": [(0, 1)], "cs": [(0, 1)], "transfers": []}


def spi_expected(row, depth):
    return {"miso": [], "rx": []}


def i2s_expected(row):
    return []


def dmx_packets(row):
    return []


def host_chunks(row, room=8):
    return {"pre": [], "timed": [], "marker": []}

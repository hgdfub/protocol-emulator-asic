"""RED STUB of test/proto_model/views.py (same API, no behaviour): every line 0, no checks, no events."""
import json

import vcd1

LINES = {"uart": ("uart_tx", "uart_rx"), "spi": ("spi_sck", "spi_mosi", "spi_cs_n", "spi_miso"),
         "i2c": ("i2c_scl", "i2c_sda")}


class ContractError(ValueError):
    pass


def judge_view(pw, protocol, pins):
    names = []
    for line in LINES.get(protocol, ()):
        names += [line, line + "__oe", line + "__out"]
    return vcd1.Wave({n: [(0, 0)] for n in names}, pw.end_time)


def view_text(wave):
    return vcd1.to_vcd_text(wave, module="judge")


def cfg(clk_ns, protocol, view="judge", open_drain=(), events=(), rst_n_low=(), uart=None, spi=None, i2c=None,
        rx_words=None, expected_payload_file=None, payload_classes=None):
    c = {"view": view, "clk_ns": clk_ns, "protocol": protocol, "open_drain": list(open_drain), "events": list(events),
         "rst_n_low": list(rst_n_low)}
    if rx_words is not None:
        c["rx_words"] = list(rx_words)
    return c


def dump(c):
    return json.dumps(c) + "\n"


def check_cfg(c):
    return None


def events(script_text, clk_ns, notes=()):
    return []


def spi_transfers(sck, cs, requests, word_bits):
    return []

"""RED STUB of test/proto_model/peers.py (same API, no behaviour): the peers keep their lines released."""


class I2cSlavePeer:
    def __init__(self, scl_j, sda_j, mode, address, ack=None, read_data=b"", stretch=None, hd_ns=300):
        self.scl_j, self.sda_j, self.tokens, self.received = scl_j, sda_j, [], []

    def stimulus(self, prev):
        return [(0, f"uio_in_{self.scl_j}", 1), (0, f"uio_in_{self.sda_j}", 1)]


class SpiMisoPeer:
    def __init__(self, sck_j, cs_j, miso_j, cpol, cpha, word_bits, bit_order, h_cycles, clk_ns, words):
        self.miso_j, self.windows = miso_j, []

    def stimulus(self, prev):
        return [(0, f"uio_in_{self.miso_j}", 1)]

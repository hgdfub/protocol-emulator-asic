# protoemu host driver, per-protocol word functions (W3 WP8b step B10; sub-plan row B10). Runs under CPython and
# MicroPython: no imports. host_if moves opaque 16-bit words (isa.md A.6.8 "Words are opaque"); how characters,
# headers, commands and results sit in them is a convention of each firmware and this driver, from the firmware
# headers: fw/uart/uart_tx.s (C5) and uart_rx.s (C6) with isa.md 7.9; fw/spi/spi_master.s (C7); fw/i2c/i2c_master.s
# (C3) and i2c_slave.s (C4). The matrix harnesses of test/proto_model push and read their words through these
# functions.

# ---------------------------------------------------------------- UART (isa 7.9)
UART_Y_PARITY, UART_Y_STOP2, UART_Y_ONE = 0x1, 0x2, 0x4     # transmit Y bits: parity enabled, two stop bits,
                                                            # one character per word


def _uart_n(n):
    if n not in (5, 6, 7, 8, 9):
        raise ValueError("UART data bits must be 5-9 (got %r)" % (n,))


def uart_tx_y(parity, stop_bits, one_per_word):
    """Transmit Y: [0] parity enabled (odd/even is CRC_XOROUT), [1] two stop bits, [2] one character per word."""
    if parity not in ("none", "odd", "even") or stop_bits not in (1, 2):
        raise ValueError("parity none/odd/even and 1 or 2 stop bits")
    return ((UART_Y_PARITY if parity != "none" else 0) | (UART_Y_STOP2 if stop_bits == 2 else 0)
            | (UART_Y_ONE if one_per_word else 0))


def uart_tx_q(n):
    """Characters per TX FIFO word of the reference transmitter: 2 for n <= 8, 1 for n = 9."""
    _uart_n(n)
    return 1 if n == 9 else 2


def uart_tx_one(char, n):
    """A one-character word (Y[2] = 1): the character in [n-1:0]."""
    _uart_n(n)
    return char & ((1 << n) - 1)


def uart_tx_pack(chars, n):
    """-> (words, tail). n <= 8: two characters per word, low byte first (first in [n-1:0], second in [n+7:8]);
    an odd count leaves the last character as tail, to be pushed alone as uart_tx_one with Y[2] = 1 once the TX
    FIFO is empty (and Y[2] cleared when it is empty again). n = 9: one character per word, tail None."""
    _uart_n(n)
    m = (1 << n) - 1
    if n == 9:
        return [c & m for c in chars], None
    words = []
    k = len(chars) - (len(chars) % 2)
    for i in range(0, k, 2):
        words.append((chars[i] & m) | ((chars[i + 1] & m) << 8))
    tail = (chars[-1] & m) if len(chars) % 2 else None
    return words, tail


def uart_rx_decode(word, n, parity):
    """RX word of the reference receiver: [0] PE, [n:1] data, [n+1] received parity bit, [13:n+2] 0, [14] FE,
    [15] BRK."""
    _uart_n(n)
    p = 0 if parity == "none" else 1
    if parity not in ("none", "odd", "even"):
        raise ValueError("parity none/odd/even")
    if word & (((1 << 14) - 1) & ~((1 << (n + 1 + p)) - 1)):
        raise ValueError("RX word 0x%04X has bits set in [13:%d]" % (word, n + 1 + p))
    return {"data": (word >> 1) & ((1 << n) - 1), "parity_bit": (word >> (n + 1)) & 1 if p else 0,
            "pe": word & 1, "fe": (word >> 14) & 1, "brk": (word >> 15) & 1}


def uart_rx_word(data, n, parity_bit, pe, fe, brk):
    _uart_n(n)
    return ((pe & 1) | ((data & ((1 << n) - 1)) << 1) | ((parity_bit & 1) << (n + 1)) | ((fe & 1) << 14)
            | ((brk & 1) << 15))


# ---------------------------------------------------------------- SPI master (C7)
SPI_CPHA, SPI_CPOL, SPI_KEEP = 0x1, 0x2, 0x4


def spi_h0(cpol, cpha, keep):
    """H0: [0] CPHA, [1] CPOL, [2] KEEP (CS stays asserted after this transfer)."""
    return (SPI_CPHA if cpha else 0) | (SPI_CPOL if cpol else 0) | (SPI_KEEP if keep else 0)


def spi_h1(n):
    """H1: the number of data words, 1-65536 (65536 is sent as 0, the DJNZ rule)."""
    if not 1 <= n <= 65536:
        raise ValueError("SPI transfer of 1-65536 words")
    return n & 0xFFFF


def spi_transfer(mode, data, keep, w):
    """TX FIFO words of one transfer: H0, H1, then the data words (each W bits, [15:W] = 0). mode = 2 CPOL + CPHA."""
    if mode not in (0, 1, 2, 3) or w not in (8, 16):
        raise ValueError("mode 0-3, 8- or 16-bit words")
    for d in data:
        if not 0 <= d < (1 << w):
            raise ValueError("data word 0x%X wider than %d bits" % (d, w))
    return [spi_h0(mode >> 1, mode & 1, keep), spi_h1(len(data))] + list(data)


def spi_rx_decode(word, w):
    """RX word: the W bits sampled on MISO, zero-extended."""
    if word >> w:
        raise ValueError("SPI RX word 0x%04X has bits above %d" % (word, w))
    return word


# ---------------------------------------------------------------- I2C master (C3)
I2C_START, I2C_STOP, I2C_RD = 0x01, 0x02, 0x04
I2C_RESYNC = 0x0000                  # pushed once per error word (ERR_NACK, ERR_TMO), never otherwise
I2C_ERR_NACK, I2C_ERR_TMO = 0x401, 0x402


def i2c_addr(a, rw):
    """Address byte with START: ((a << 1 | rw) << 8) | 0x80 (the slave ACKs) | START."""
    if not 0 <= a <= 0x7F or rw not in (0, 1):
        raise ValueError("7-bit address and R/W 0 or 1")
    return ((((a << 1) | rw) << 8) | 0x80 | I2C_START)


def i2c_wr(d, stop=False):
    if not 0 <= d <= 0xFF:
        raise ValueError("I2C data byte")
    return (d << 8) | 0x80 | (I2C_STOP if stop else 0)


def i2c_rd(last=False, stop=False):
    """Read byte: the master ACKs (bit 7 = 0) unless last (NACK, bit 7 = 1)."""
    return (0xFF80 if last else 0xFF00) | I2C_RD | (I2C_STOP if stop else 0)


def i2c_write(a, data, stop=True):
    return [i2c_addr(a, 0)] + [i2c_wr(d, stop and i == len(data) - 1) for i, d in enumerate(data)]


def i2c_read(a, n):
    if n < 1:
        raise ValueError("read at least one byte")
    return [i2c_addr(a, 1)] + [i2c_rd() for _ in range(n - 1)] + [i2c_rd(last=True, stop=True)]


def i2c_result(byte, nack):
    """Result word: [8:1] the 8 SDA bits, [0] the ACK bit sampled (0 = ACK)."""
    return ((byte & 0xFF) << 1) | (nack & 1)


def i2c_rx_decode(word):
    if word == I2C_ERR_NACK:
        return ("nack_error",)
    if word == I2C_ERR_TMO:
        return ("timeout",)
    if word > 0x1FF:
        raise ValueError("I2C master RX word 0x%04X" % word)
    return ("byte", (word >> 1) & 0xFF, word & 1)


# ---------------------------------------------------------------- I2C slave (C4)
I2C_S_END, I2C_S_ACK, I2C_S_NACK = 0x200, 0x300, 0x301


def i2c_s_marker(a, rw):
    """Addressed marker 0x100 | address byte (bit 0 = R/W)."""
    if not 0 <= a <= 0x7F or rw not in (0, 1):
        raise ValueError("7-bit address and R/W 0 or 1")
    return 0x100 | (a << 1) | rw


def i2c_s_decode(word):
    if word <= 0xFF:
        return ("data", word)
    if word <= 0x1FF:
        return ("addr", (word >> 1) & 0x7F, word & 1)
    if word == I2C_S_END:
        return ("end",)
    if word == I2C_S_ACK:
        return ("ack",)
    if word == I2C_S_NACK:
        return ("nack",)
    raise ValueError("I2C slave RX word 0x%04X" % word)


def i2c_s_reply(byte):
    """TX FIFO word with one reply byte in [7:0]."""
    if not 0 <= byte <= 0xFF:
        raise ValueError("reply byte")
    return byte

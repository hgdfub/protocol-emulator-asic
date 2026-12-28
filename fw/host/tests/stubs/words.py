# RED STUB of fw/host/words.py (W3 WP8b B10): same names, no behaviour (every function returns an empty value).
UART_Y_PARITY, UART_Y_STOP2, UART_Y_ONE = 0, 0, 0
SPI_CPHA, SPI_CPOL, SPI_KEEP = 0, 0, 0
I2C_START, I2C_STOP, I2C_RD = 0, 0, 0
I2C_RESYNC, I2C_ERR_NACK, I2C_ERR_TMO = None, None, None
I2C_S_END, I2C_S_ACK, I2C_S_NACK = None, None, None


def uart_tx_y(parity, stop_bits, one_per_word):
    return 0


def uart_tx_q(n):
    return 0


def uart_tx_pack(chars, n):
    return [], None


def uart_tx_one(char, n):
    return 0


def uart_rx_decode(word, n, parity):
    return {"data": 0, "parity_bit": 0, "pe": 0, "fe": 0, "brk": 0}


def uart_rx_word(data, n, parity_bit, pe, fe, brk):
    return 0


def spi_h0(cpol, cpha, keep):
    return 0


def spi_h1(n):
    return 0


def spi_transfer(mode, data, keep, w):
    return []


def spi_rx_decode(word, w):
    return 0


def i2c_addr(a, rw):
    return 0


def i2c_wr(d, stop=False):
    return 0


def i2c_rd(last=False, stop=False):
    return 0


def i2c_write(a, data, stop=True):
    return []


def i2c_read(a, n):
    return []


def i2c_result(byte, nack):
    return 0


def i2c_rx_decode(word):
    return ()


def i2c_s_marker(a, rw):
    return 0


def i2c_s_decode(word):
    return ()


def i2c_s_reply(byte):
    return 0

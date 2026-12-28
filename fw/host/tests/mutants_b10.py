#!/usr/bin/env python3
"""One-point mutants of fw/host/words.py and of the B10 part of fw/host/hostif.py (W3 WP8b step B10); each must make
tests/test_words.py or tests/test_hostif_b10.py fail (the old frame tests, tests/test_hostif.py, run on the mutated
hostif too). usage: python3 -B fw/host/tests/mutants_b10.py      Exit 0 iff every mutant is killed and the baselines
pass."""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
W, H = "words.py", "hostif.py"
MUTANTS = [
    ("w1 pair high byte first", W, "words.append((chars[i] & m) | ((chars[i + 1] & m) << 8))",
     "words.append((chars[i + 1] & m) | ((chars[i] & m) << 8))"),
    ("w2 no masking to n bits", W, "    m = (1 << n) - 1\n    if n == 9:", "    m = 0x1FF\n    if n == 9:"),
    ("w3 odd tail dropped", W, "tail = (chars[-1] & m) if len(chars) % 2 else None", "tail = None"),
    ("w4 two-stop bit is Y[2]", W, "(UART_Y_STOP2 if stop_bits == 2 else 0)", "(UART_Y_ONE if stop_bits == 2 else 0)"),
    ("w5 RX data taken from bit 0", W, '"data": (word >> 1) & ((1 << n) - 1)', '"data": word & ((1 << n) - 1)'),
    ("w6 RX reserved bits not checked", W, "if word & (((1 << 14) - 1) & ~((1 << (n + 1 + p)) - 1)):", "if False:"),
    ("w7 FE and BRK swapped", W, '"fe": (word >> 14) & 1, "brk": (word >> 15) & 1', '"fe": (word >> 15) & 1, "brk": (word >> 14) & 1'),
    ("w8 H0 CPOL/CPHA swapped", W, "(SPI_CPHA if cpha else 0) | (SPI_CPOL if cpol else 0)",
     "(SPI_CPHA if cpol else 0) | (SPI_CPOL if cpha else 0)"),
    ("w9 H1 65536 not sent as 0", W, "    return n & 0xFFFF", "    return n"),
    ("w10 address byte without START", W, "| 0x80 | I2C_START)", "| 0x80)"),
    ("w11 last read byte ACKed", W, "(0xFF80 if last else 0xFF00)", "0xFF00"),
    ("w12 STOP on every written byte", W, "i2c_wr(d, stop and i == len(data) - 1)", "i2c_wr(d, stop)"),
    ("w13 ERR_NACK decoded as timeout", W, '        return ("nack_error",)', '        return ("timeout",)'),
    ("w14 slave marker without 0x100", W, "    return 0x100 | (a << 1) | rw", "    return (a << 1) | rw"),
    ("w15 slave ACK/NACK markers swapped", W, '        return ("ack",)', '        return ("nack",)'),
    ("h1 XFER tt and rr swapped", H, "0x80 | (tt << 4) | (rr << 2)", "0x80 | (rr << 4) | (tt << 2)"),
    ("h2 XFER N nibbles swapped", H, "(n_rx << 4) | n_tx]", "(n_tx << 4) | n_rx]"),
    ("h3 XFER clocks only n_tx words", H, "        n = max(n_rx, n_tx)", "        n = n_tx"),
    ("h4 XFER eff_rx not limited by n_rx", H, "eff_rx, eff_tx = min(n_rx, rx_avail), min(n_tx, tx_free)",
     "eff_rx, eff_tx = rx_avail, min(n_tx, tx_free)"),
    ("h5 XFER words beyond eff_rx not checked", H, "            if words[j] != 0:", "            if False:"),
    ("h6 RDBOOT without the turnaround byte", H, "miso = self._frame([0x03, a >> 8, a & 0xFF, 0x00] + [0x00] * (2 * n))",
     "miso = self._frame([0x03, a >> 8, a & 0xFF] + [0x00] * (2 * n))"),
    ("h7 ARM sends MARK's command", H, "        self._frame([0x06, 0x00])", "        self._frame([0x07, 0x00])"),
    ("h8 RECCLOSE without its ACK byte", H, "        self._frame([0x08, 0x00])", "        self._frame([0x08])"),
    ("h9 MARK tag low byte first", H, "self._frame([0x07] + _words([tag]), data_from=2)",
     "self._frame([0x07, tag & 0xFF, tag >> 8], data_from=2)"),
    ("h10 XFER with tt = rr = 3 allowed", H, " or (tt == 3 and rr == 3):", ":"),
    ("h11 XFER count above the depth accepted", H, "        if rx_avail > depth or tx_free > depth:", "        if False:"),
]


def run(test, env_key, impl):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    if impl:
        env[env_key] = impl
    p = subprocess.run([sys.executable, "-B", str(HERE / test)], capture_output=True, text=True, env=env)
    return p.returncode, (p.stderr.strip().splitlines() or [""])[-1]


def main():
    src = {W: (HERE.parent / W).read_text(), H: (HERE.parent / H).read_text()}
    killed = 0
    for name, f, old, new in MUTANTS:
        n = src[f].count(old)
        if n != 1:
            print(f"{name}: MUTANT-ERROR (pattern found {n} times)")
            continue
        d = tempfile.mkdtemp()
        try:
            (pathlib.Path(d) / f).write_text(src[f].replace(old, new))
            if f == W:
                rc, last = run("test_words.py", "WORDS_IMPL", d)
            else:
                rc1, last1 = run("test_hostif_b10.py", "HOSTIF_IMPL", d)
                rc, last = rc1, last1
        finally:
            shutil.rmtree(d)
        killed += rc != 0
        print(f"{name}: {'KILLED' if rc != 0 else 'SURVIVED'} ({last})")
    base = [run(t, "", None) for t in ("test_words.py", "test_hostif_b10.py", "test_hostif.py")]
    print("baselines: " + "; ".join(f"{t} rc={r[0]} ({r[1]})" for t, r in zip(("test_words", "test_hostif_b10", "test_hostif"), base)))
    print(f"RESULT: {killed} of {len(MUTANTS)} mutants killed")
    return 0 if killed == len(MUTANTS) and all(r[0] == 0 for r in base) else 1


if __name__ == "__main__":
    sys.exit(main())

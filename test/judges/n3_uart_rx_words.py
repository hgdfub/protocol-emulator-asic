#!/usr/bin/env python3
"""N3: UART receive word (W3 WP8b step B5; new check N3 of the sub-plan 4.1).
spec_ref: isa.md §7.9 RX word layout and criteria (isa:6796-6819 at tag s13-w4a)
Rule (BRIEF-CH2-WP8B-A.txt N3): for each entry of cfg.uart.frames (C7: the line levels at the centre of each bit
cell as sent), in order, the expected RX word is
  bit 0 PE = 1 if parity is not none and the received parity bit does not match the data (even: the count of 1s
             in data plus parity is even; odd: odd);
  bits [n:1] the n data bits, LSB at bit 1;  bit n+1 the received parity bit (0 when parity is none);
  bits [13:n+2] 0;  bit 14 FE = 1 if stop_bit = 0;  bit 15 BRK = FE and every data bit and the parity bit 0.
cfg.rx_words (C10) must equal these words one by one, with the same count. Only the first stop bit is checked.
findings(cfg) -> list of strings starting with "N3:"; empty = green. No waveform (the brief: cfg only).
Standard library only; ledger class spec-derived (test/ledger.yaml id wp8b-n3-uart-rx-words).
"""


def expected_word(frame, n, parity):
    data = int(frame["data"], 16) & ((1 << n) - 1)
    pb = frame["parity_bit"] if parity != "none" else 0
    pb = pb or 0
    pe = 0
    if parity != "none":
        ones = bin(data).count("1") + pb
        pe = int((ones % 2 == 1) if parity == "even" else (ones % 2 == 0))
    fe = int(frame["stop_bit"] == 0)
    brk = int(fe and data == 0 and pb == 0)
    return pe | (data << 1) | (pb << (n + 1)) | (fe << 14) | (brk << 15)


def findings(cfg):
    u = cfg["uart"]
    n, parity = u["data_bits"], u["parity"]
    want = [expected_word(f, n, parity) for f in u.get("frames", [])]
    got = [int(w, 16) for w in cfg.get("rx_words", [])]
    out = []
    for i in range(max(len(want), len(got))):
        if i >= len(got):
            out.append(f"N3: word {i}: missing, expected 0x{want[i]:04X} (frame at {u['frames'][i]['start_ns']} ns)")
        elif i >= len(want):
            out.append(f"N3: word {i}: extra 0x{got[i]:04X}")
        elif got[i] != want[i]:
            out.append(f"N3: word {i}: got 0x{got[i]:04X}, expected 0x{want[i]:04X} "
                       f"(frame at {u['frames'][i]['start_ns']} ns)")
    return out

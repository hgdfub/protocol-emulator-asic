# Independent USB CRC5/CRC16 per the USB-IF CRC whitepaper (crcdes.pdf): register preset to
# all ones, input fed LSB-first in transmission order, remainder inverted, sent MSb first.
import sys
sys.path.insert(0, sys.argv[1])
from valentyusb.usbcore.utils import packet as vp

def crc_bits(bits, width, poly):
    mask = (1 << width) - 1
    reg = mask
    for b in bits:
        fb = ((reg >> (width - 1)) & 1) ^ b
        reg = (reg << 1) & mask
        if fb:
            reg ^= poly
    reg ^= mask
    return "".join(str((reg >> i) & 1) for i in range(width - 1, -1, -1))

def lsb_first(v, n):
    return [(v >> i) & 1 for i in range(n)]

def crc5(v11):
    return crc_bits(lsb_first(v11, 11), 5, 0b00101)

def crc16_bytes(data):
    bits = [b for byte in data for b in lsb_first(byte, 8)]
    return crc_bits(bits, 16, 0x8005)

ok = True
def check(name, got, want):
    global ok
    print(("OK  " if got == want else "FAIL"), name, got, want)
    ok &= got == want

# whitepaper vectors (input bits and CRC bits both in transmission order)
check("wp SOF 0x710 input bits", "".join(map(str, lsb_first(0x710, 11))), "00001000111")
check("wp SOF 0x710 crc5", crc5(0x710), "10100")
check("wp SOF 0x001 crc5", crc5(0x001), "10111")
check("wp SETUP 15/e crc5", crc5(0x15 | (0xE << 7)), "10111")
check("wp OUT 3a/a crc5", crc5(0x3A | (0xA << 7)), "11100")
check("wp IN 70/4 crc5", crc5(0x70 | (0x4 << 7)), "01110")
check("wp DATA0 00010203 crc16", crc16_bytes(bytes([0, 1, 2, 3])), "1111011101011110")
check("wp DATA1 23456789 crc16", crc16_bytes(bytes([0x23, 0x45, 0x67, 0x89])), "0111000000111000")

# ValentyUSB SOF packets vs independent bitstream (PID bits after sync as in the whitepaper)
pid_sof = "10100101"
for f in (1, 0x710, 100, 257, 1013, 1429, 2**11 - 2):
    mine = pid_sof + "".join(map(str, lsb_first(f, 11))) + crc5(f)
    check(f"ValentyUSB sof_packet({f})", vp.sof_packet(f), mine)
    print(f"     crc5_sof({f}) = {hex(vp.crc5_sof(f))}; transmitted crc5 bits {crc5(f)}")
print("RESULT", "PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)

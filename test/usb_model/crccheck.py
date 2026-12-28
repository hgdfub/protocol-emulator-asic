#!/usr/bin/env python3
"""Independent CRC check of the device's packets (matrix U-01: `usb-crc-check`, spec-derived; ledger id
usb-crc-check, test/ledger.yaml). It reuses probe/judges/usb-crc/usbcrc_check.py unchanged: that file is a
script, so it is executed here with its own argument (the vendored ValentyUSB path); it first checks the USB-IF
whitepaper vectors and must print RESULT PASS (its own control), and its crc_bits() is then applied to the bits
the line decoder (linedec.py) read from the judge view.

check(packet) -> findings for one device packet:
  SYNC 00000001; PID check field; no stuff error; data class (PID[1:0] = 11): whole bytes, and the 16 CRC bits on
  the wire equal crc_bits(payload bits, 16, 0x8005); token class: crc_bits(11 field bits, 5, 0b00101); handshake
  class: no bits after the PID.
"""
import contextlib
import io
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parents[2]
USBCRC = REPO / "probe" / "judges" / "usb-crc" / "usbcrc_check.py"
VENDOR = REPO / "test" / "vendor" / "valentyusb"

_G = None
SELFTEST = ""


def _load():
    global _G, SELFTEST
    if _G is not None:
        return _G
    g = {"__name__": "usbcrc_check", "__file__": str(USBCRC)}
    argv, buf, rc = sys.argv, io.StringIO(), None
    sys.argv = [str(USBCRC), str(VENDOR)]
    try:
        with contextlib.redirect_stdout(buf):
            exec(compile(USBCRC.read_text(), str(USBCRC), "exec"), g)
    except SystemExit as e:
        rc = e.code
    finally:
        sys.argv = argv
    SELFTEST = buf.getvalue()
    if rc != 0 or "RESULT PASS" not in SELFTEST:
        raise RuntimeError(f"usbcrc_check.py self-test did not pass (rc={rc}):\n{SELFTEST}")
    _G = g
    return g


def check(p):
    g = _load()
    f = []
    who = f"device packet at {p['t0']} ns ({p.get('name')})"
    if not p.get("sync_ok"):
        f.append(f"{who}: SYNC {p['data'][:8]!r}")
    if p.get("stuff_err"):
        f.append(f"{who}: stuff error")
    if p.get("pid") is None:
        return f + [f"{who}: no complete PID"]
    if not p.get("pid_ok"):
        f.append(f"{who}: PID check field wrong (0x{p['pid']:02X})")
    rest = p.get("rest", "")
    cls = p["pid"] & 3
    if cls == 3:
        if len(rest) < 16 or (len(rest) - 16) % 8:
            return f + [f"{who}: {len(rest)} bits after the PID, not whole bytes + CRC16"]
        want = g["crc_bits"]([int(b) for b in rest[:-16]], 16, 0x8005)
        if rest[-16:] != want:
            f.append(f"{who}: CRC16 on the wire {rest[-16:]}, independent CRC16 {want}")
    elif cls == 1:
        if len(rest) != 16:
            return f + [f"{who}: {len(rest)} bits after a token PID (16 expected)"]
        want = g["crc_bits"]([int(b) for b in rest[:11]], 5, 0b00101)
        if rest[11:] != want:
            f.append(f"{who}: CRC5 on the wire {rest[11:]}, independent CRC5 {want}")
    elif rest:
        f.append(f"{who}: {len(rest)} bits after a handshake/special PID (none expected)")
    return f

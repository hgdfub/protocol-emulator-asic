#!/usr/bin/env python3
"""N13: I2C SDA output hold (owner's A2 approval 2026-11-15, decision D2 = A2 report item 7; decisions
docs/plans/2026-11-15-a2-decisions.md; specification row: isa §10.9.4 as amended by the A2 batch).
spec_ref: isa.md §10.9.4 (A2 batch D2); source UM10204 Rev. 6 Table 10 note [3] ("a device must internally provide a
hold time of at least 300 ns for the SDA signal ... to bridge the undefined region of the falling edge of SCL"), read
on the driving side as a design rule of this chip (stricter than the UM10204 tHD;DAT minimum of 0).
Rule (BRIEF-CH2-WP8B-A3.txt N13): the chip's SDA drive is "pulling low" while i2c_sda__oe = 1 and "released" while
i2c_sda__oe = 0. Every change of that drive at time t (pull-low begins, or release) must come at least 300 ns after
the latest fall of the bus line i2c_scl (the wired-AND level, contract C6) at or before t: t - f >= 300 ns. A drive
change with no SCL fall at or before it is not judged. Both roles; the drive, not the bus level, is judged.
  READING A: an SCL fall is a change of i2c_scl from 1 to 0; a change at time 0 (the initial value) is not a fall.
  READING B: only 0/1 values of i2c_sda__oe are drive states; any other value (x, z) is a contract finding, not a
  drive change, and the check stops there (the run hygiene and check 1 judge such a view).
findings(wave, cfg) -> list of strings starting with "N13 hold:" (in time order) or "N13 contract:"; empty = green.
Standard library only; ledger class spec-derived (test/ledger.yaml id wp8b-n13-i2c-sda-hold).
"""
HOLD_NS = 300


def findings(wave, cfg):
    names = set(wave.names())
    missing = [n for n in ("i2c_scl", "i2c_sda__oe") if n not in names]
    if missing:
        return [f"N13 contract: judge view lacks {', '.join(missing)} (contract C6)"]
    scl, oe = wave.changes("i2c_scl"), wave.changes("i2c_sda__oe")
    for t, v in oe:
        if v not in (0, 1):
            return [f"N13 contract: i2c_sda__oe is {v!r} at {t} ns; only 0 and 1 are drive states"]
    falls = [t for i, (t, v) in enumerate(scl) if i > 0 and scl[i - 1][1] == 1 and v == 0]
    out = []
    for i in range(1, len(oe)):
        t, v = oe[i]
        if v == oe[i - 1][1]:
            continue
        before = [f for f in falls if f <= t]
        if not before:
            continue
        f = before[-1]
        if t - f < HOLD_NS:
            kind = "pull-low begins" if v == 1 else "release"
            out.append(f"N13 hold: chip SDA drive change at {t} ns ({kind}) is {t - f} ns after the SCL fall at "
                       f"{f} ns; at least {HOLD_NS} ns required")
    return out

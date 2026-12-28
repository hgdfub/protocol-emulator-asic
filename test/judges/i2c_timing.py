#!/usr/bin/env python3
"""I2C bus timing against UM10204 Rev. 6 Table 10, Standard and Fast mode (W3 plan WP5b-0 item 8; isa.md §10.9.1,
§10.9.4). Constants: docs/plans/2026-09-29-facts-i2c-smbus-sigrok/um10204-rev6-excerpt.txt (Table 10 L2784-2814,
note [5] L2855 for tr(max) + tSU;DAT). Standard library only.

Rows (isa.md §10.9.4 "rows the G-C check covers"), on the resolved lines i2c_scl, i2c_sda of the judge view:
  fSCL    SCL rise-to-rise period inside a transfer >= 1 / fSCL max
  tHD;STA START or repeated START (SDA fall, SCL high) to the next SCL fall
  tLOW    SCL fall to rise inside a transfer;  tHIGH  SCL rise to fall inside a transfer
  tSU;STA SCL rise to a repeated START;  tSU;STO SCL rise to STOP (SDA rise, SCL high);  tBUF STOP to next START
  tSU;DAT last SDA change in an SCL-low period to the SCL rise; on a stretched low period (longer than the
          configured tLOW) the bound is tr(max) + tSU;DAT (1250 / 400 ns) before the release (Rev. 6 note [4], [5])
  tVD;DAT, tVD;ACK  SCL fall to the last SDA change in that low period, only on low periods not longer than the
          configured tLOW; ACK = the 9th clock after a START
  tHD;DAT (min 0): an SDA change while SCL is high is a START or a STOP, which only the master makes; a slave chip
          changing SDA while SCL is high is a negative hold (added after channel-2 case 8/r18; EX1 F1 (a)).
Attribution (F1 (a), isa.md §10.9.1): SCL-based rows (fSCL, tHD;STA, tLOW, tHIGH, tSU;STA, tSU;STO, tBUF) are judged
when the chip is the master. SDA rows belong to the device that drives that bit: in the address byte the master
sends the data bits and the slave the ACK; after it, the transmitter (master if R/W = 0, slave if 1) sends the data
bits and the receiver the ACK; the low periods after the last ACK (STOP or repeated START set-up) belong to the
master. When that device is the chip, the row is judged on the chip's own output: the last change of
i2c_sda__oe in the low period (the resolved line may not change, e.g. a slave ACK taking over from a master's 0).
Otherwise it is recorded from the last change of the resolved line in that low period.
check() returns (findings, records); each item starts with the row name and a colon.
"""

LIMITS = {
    "Sm": dict(fscl_max=100e3, hd_sta=4000, low=4700, high=4000, su_sta=4700, su_dat=250, su_sto=4000, buf=4700,
               vd=3450, tr=1000),
    "Fm": dict(fscl_max=400e3, hd_sta=600, low=1300, high=600, su_sta=600, su_dat=100, su_sto=600, buf=1300,
               vd=900, tr=300),
}


def check(wave, mode, role, configured_tlow_ns):
    if mode not in LIMITS:
        raise ValueError(f"mode must be Sm or Fm (got {mode!r})")
    if role not in ("master", "slave"):
        raise ValueError(f"role must be master or slave (got {role!r})")
    L = LIMITS[mode]
    events = sorted([(t, "scl", v) for t, v in wave.changes("i2c_scl")[1:]] +
                    [(t, "sda", v) for t, v in wave.changes("i2c_sda")[1:]], key=lambda e: (e[0], e[1] == "sda"))
    findings, records = [], []

    def note(judge, row, value, bound, t, kind):
        msg = f"{row}: {value:.0f} ns at {t} ns ({kind} {bound:.0f} ns)"
        (findings if judge else records).append(msg)

    chip_oe = wave.changes("i2c_sda__oe")[1:]
    scl_rows = role == "master"
    scl = wave.value_at("i2c_scl", 0)
    in_xfer = False
    t_fall = t_rise = t_start = t_stop = t_prev_rise = None
    line_changes = []  # resolved SDA changes in the current SCL-low period
    nclk, rw = 0, 0
    chip_oe_times = {tc for tc, _ in chip_oe}
    for t, line, v in events:
        if line == "sda":
            if scl == 1 and role == "slave" and t in chip_oe_times:
                findings.append(f"tHD;DAT: slave changes SDA at {t} ns while SCL is high (hold < 0; min 0 ns)")
            if scl == 1 and v == 0:  # START or repeated START
                if in_xfer and t_rise is not None and t - t_rise < L["su_sta"]:
                    note(scl_rows, "tSU;STA", t - t_rise, L["su_sta"], t, "min")
                if not in_xfer and t_stop is not None and t - t_stop < L["buf"]:
                    note(scl_rows, "tBUF", t - t_stop, L["buf"], t, "min")
                in_xfer, t_start, nclk, rw = True, t, 0, 0
            elif scl == 1 and v == 1:  # STOP
                if in_xfer and t_rise is not None and t - t_rise < L["su_sto"]:
                    note(scl_rows, "tSU;STO", t - t_rise, L["su_sto"], t, "min")
                in_xfer, t_stop, t_prev_rise = False, t, None
            else:
                line_changes.append(t)
            continue
        if v == 0:  # SCL fall
            if in_xfer:
                if t_start is not None and t_start > (t_rise if t_rise is not None else -1):
                    if t - t_start < L["hd_sta"]:
                        note(scl_rows, "tHD;STA", t - t_start, L["hd_sta"], t, "min")
                elif t_rise is not None and t - t_rise < L["high"]:
                    note(scl_rows, "tHIGH", t - t_rise, L["high"], t, "min")
            t_fall, line_changes = t, []
        else:  # SCL rise
            if in_xfer and t_fall is not None:
                low = t - t_fall
                stretched = low > configured_tlow_ns
                if low < L["low"]:
                    note(scl_rows, "tLOW", low, L["low"], t, "min")
                if t_prev_rise is not None and t - t_prev_rise < 1e9 / L["fscl_max"]:
                    note(scl_rows, "fSCL", t - t_prev_rise, 1e9 / L["fscl_max"], t, "min period")
                nclk += 1
                bit, byte = (nclk - 1) % 9 + 1, (nclk - 1) // 9
                ack = bit == 9
                if byte == 0:
                    driver = "slave" if ack else "master"
                else:
                    tx = "master" if rw == 0 else "slave"
                    driver = ("master" if tx == "slave" else "slave") if ack else tx
                if driver == role:
                    mine = [tc for tc, _ in chip_oe if t_fall < tc < t]
                    tc, judge = (mine[-1] if mine else None), True
                else:
                    tc, judge = (line_changes[-1] if line_changes else None), False
                if tc is not None:
                    su = L["tr"] + L["su_dat"] if stretched else L["su_dat"]
                    if t - tc < su:
                        note(judge, "tSU;DAT", t - tc, su, t, "min")
                    if not stretched and tc - t_fall > L["vd"]:
                        note(judge, "tVD;ACK" if ack else "tVD;DAT", tc - t_fall, L["vd"], tc, "max")
                if byte == 0 and bit == 8:
                    rw = wave.value_at("i2c_sda", t)
                t_prev_rise = t
            t_rise = t
        scl = v
    return findings, records

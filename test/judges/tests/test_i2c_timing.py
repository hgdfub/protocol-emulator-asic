"""Tests for test/judges/i2c_timing.py (W3 plan WP5b-0 item 8): I2C timing against UM10204 Rev. 6 Table 10,
Standard and Fast mode (isa.md §10.9.1, §10.9.4; constants from docs/plans/2026-09-29-facts-i2c-smbus-sigrok/
um10204-rev6-excerpt.txt L2784-2814 and note [5] L2855). Rows: fSCL, tHD;STA, tLOW, tHIGH, tSU;STA, tSU;DAT (and
after stretching tr(max) + tSU;DAT = 1250 / 400 ns before the SCL release), tSU;STO, tBUF, tVD;DAT and tVD;ACK
on SCL-low periods of the configured tLOW. Only parameters the chip produces are judged: SCL-based rows when the
chip is the master, SDA rows for SDA changes the chip makes; the rest are recorded (F1 (a), isa.md §10.9.1).
Calibration point named by the specification: a symmetric 400 kHz clock (tLOW 1.25 us < 1.3 us) is red.
Run: PYTHONDONTWRITEBYTECODE=1 python3 test/judges/tests/test_i2c_timing.py
"""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import i2c_timing  # noqa: E402
import vcd1  # noqa: E402

FM = dict(t_low=1500, t_high=1000, t_hd_sta=700, t_su_sta=700, t_su_sto=700, t_buf=1400, t_vd=300)
SM = dict(t_low=5000, t_high=5000, t_hd_sta=4500, t_su_sta=5000, t_su_sto=4500, t_buf=5000, t_vd=1000)


class Bus:
    """Builds a judge view. Each line: chip pull (oe), outside pull; line = 0 if either pulls, else 1."""

    def __init__(self):
        self.t = 1000
        self.ev = {"scl": {"chip": [(0, 0)], "ext": [(0, 0)]}, "sda": {"chip": [(0, 0)], "ext": [(0, 0)]}}

    def pull(self, line, who, v, t=None):
        t = self.t if t is None else t
        lst = self.ev[line][who]
        if lst[-1][1] != v:
            lst.append((t, v)) if lst[-1][0] != t else lst.__setitem__(-1, (t, v))

    def wave(self):
        ch = {}
        for line in ("scl", "sda"):
            c, e = self.ev[line]["chip"], self.ev[line]["ext"]
            times = sorted({t for t, _ in c + e})
            val = lambda lst, t: [v for tt, v in lst if tt <= t][-1]
            res = []
            for t in times:
                v = 0 if (val(c, t) or val(e, t)) else 1
                if not res or res[-1][1] != v:
                    res.append((t, v))
            ch[f"i2c_{line}"] = res
            ch[f"i2c_{line}__oe"] = list(c)
            ch[f"i2c_{line}__out"] = [(0, 0)]
        return vcd1.Wave(ch, self.t + 10000)


def transfer(p, bytes_, chip="master", stretch=None, setup=None, sr=False, after_stop=None, read=False):
    """A master write of bytes_ (each followed by an ACK bit driven low by the receiver).
    chip = 'master': the chip drives SCL, START/STOP and the data bits; the outside drives the ACKs.
    chip = 'slave': the outside drives SCL, START/STOP and data; the chip drives the ACKs and may stretch.
    stretch: {bit_index: extra_ns} keeps SCL low longer (by whoever is the slave) on that bit's low period.
    setup: {bit_index: ns} sets the data change to that many ns before the SCL rise instead of t_vd after the fall.
    sr: a repeated START (t_su_sta after the SCL rise, then t_hd_sta) before the STOP.
    read: after the address byte (whose last bit should be 1) the slave sends the data bits and the master ACKs."""
    b = Bus()
    m, s = ("chip", "ext") if chip == "master" else ("ext", "chip")
    stretch, setup = stretch or {}, setup or {}

    def start():
        b.pull("sda", m, 1); b.t += p["t_hd_sta"]
        b.pull("scl", m, 1)
    bits = []  # (driver, value)
    for n, byte in enumerate(bytes_):
        tx, rx = (s, m) if (read and n > 0) else (m, s)
        bits += [(tx, (byte >> (7 - i)) & 1) for i in range(8)] + [(rx, 0)]
    start()
    for k, (drv, v) in enumerate(bits):
        fall = b.t
        low = p["t_low"] + stretch.get(k, 0)
        tset = fall + (low - setup[k] if k in setup else p["t_vd"])
        for who in ("chip", "ext"):  # release SDA by everyone except the bit's driver, then set the bit
            if who != drv:
                b.pull("sda", who, 0, tset)
        b.pull("sda", drv, 1 if v == 0 else 0, tset)
        if k in stretch:
            b.pull("scl", s, 1, fall + 1)
            b.pull("scl", s, 0, fall + low)
        b.t = fall + low
        b.pull("scl", m, 0)
        b.t += p["t_high"]
        if k < len(bits) - 1:
            b.pull("scl", m, 1)
    if sr:  # SCL falls, SDA released by everyone, SCL rises, t_su_sta, SDA falls (Sr), t_hd_sta
        b.pull("scl", m, 1); fall = b.t
        b.pull("sda", s, 0, fall + p["t_vd"]); b.pull("sda", m, 0, fall + p["t_vd"])
        b.t = fall + p["t_low"]; b.pull("scl", m, 0)
        b.t += p["t_su_sta"]; b.pull("sda", m, 1)
        b.t += p["t_hd_sta"]
    # STOP: SCL low, SDA low by the master, SCL rises, then SDA rises after t_su_sto
    b.pull("scl", m, 1); fall = b.t
    b.pull("sda", s, 0, fall + p["t_vd"]); b.pull("sda", m, 1, fall + p["t_vd"])
    b.t = fall + p["t_low"]; b.pull("scl", m, 0)
    b.t += p["t_su_sto"]; b.pull("sda", m, 0)
    if after_stop is not None:
        b.t += after_stop
        b.pull("sda", m, 1); b.t += p["t_hd_sta"]; b.pull("scl", m, 1)
        b.t += p["t_low"]; b.pull("scl", m, 0); b.t += p["t_high"]; b.pull("scl", m, 1)
        b.t += p["t_low"]; b.pull("scl", m, 0); b.t += p["t_su_sto"]; b.pull("sda", m, 0)
    return b.wave()


def judged(w, mode, role="master", tlow=None):
    tl = tlow if tlow is not None else (FM if mode == "Fm" else SM)["t_low"]
    return i2c_timing.check(w, mode=mode, role=role, configured_tlow_ns=tl)[0]


def params(findings):
    return sorted({f.split(":")[0] for f in findings})


class Rows(unittest.TestCase):
    def test_fm_good_transfer(self):
        self.assertEqual(judged(transfer(FM, [0xA4, 0x3C]), "Fm"), [])

    def test_sm_good_transfer(self):
        self.assertEqual(judged(transfer(SM, [0xA4, 0x3C]), "Sm"), [])

    def test_symmetric_400k_red(self):
        p = dict(FM, t_low=1250, t_high=1250)
        self.assertEqual(params(judged(transfer(p, [0xA4]), "Fm", tlow=1250)), ["tLOW"])

    def test_tlow_threshold_pair(self):
        # tHIGH chosen so that tLOW + tHIGH = 1 / fSCL max and fSCL stays legal
        self.assertEqual(judged(transfer(dict(FM, t_low=1300, t_high=1200), [0xA4]), "Fm", tlow=1300), [])
        self.assertEqual(params(judged(transfer(dict(FM, t_low=1250, t_high=1250), [0xA4]), "Fm", tlow=1250)), ["tLOW"])
        self.assertEqual(params(judged(transfer(dict(SM, t_low=4650, t_high=5350), [0xA4]), "Sm", tlow=4650)), ["tLOW"])
        self.assertEqual(judged(transfer(dict(SM, t_low=4700, t_high=5300), [0xA4]), "Sm", tlow=4700), [])

    def test_thigh_red(self):
        self.assertEqual(params(judged(transfer(dict(FM, t_low=1950, t_high=550), [0xA4]), "Fm", tlow=1950)), ["tHIGH"])

    def test_fscl_red(self):
        # tLOW and tHIGH each legal but their sum shorter than 1 / 400 kHz = 2.5 us
        p = dict(FM, t_low=1300, t_high=1100)
        self.assertEqual(params(judged(transfer(p, [0xA4]), "Fm", tlow=1300)), ["fSCL"])

    def test_thd_sta_red(self):
        self.assertEqual(params(judged(transfer(dict(FM, t_hd_sta=550), [0xA4]), "Fm")), ["tHD;STA"])

    def test_tsu_sto_red(self):
        self.assertEqual(params(judged(transfer(dict(FM, t_su_sto=550), [0xA4]), "Fm")), ["tSU;STO"])

    def test_tbuf_red_and_ok(self):
        self.assertEqual(params(judged(transfer(FM, [0xA4], after_stop=1250), "Fm")), ["tBUF"])
        self.assertEqual(judged(transfer(FM, [0xA4], after_stop=1300), "Fm"), [])

    def test_tsu_dat_red(self):
        # on an unstretched Fm low period (>= 1.3 us) a setup under 100 ns also means valid later than 0.9 us,
        # so both rows are red; 600 ns before the rise is valid at 0.9 us: both green
        self.assertEqual(params(judged(transfer(FM, [0xA4], setup={2: 90}), "Fm")), ["tSU;DAT", "tVD;DAT"])
        self.assertEqual(judged(transfer(FM, [0xA4], setup={2: 600}), "Fm"), [])

    def test_tsu_sta_red_and_ok(self):
        self.assertEqual(judged(transfer(FM, [0xA4], sr=True), "Fm"), [])
        self.assertEqual(params(judged(transfer(dict(FM, t_su_sta=550), [0xA4], sr=True), "Fm")), ["tSU;STA"])

    def test_tvd_dat_red(self):
        p = dict(FM, t_vd=950)
        self.assertEqual(params(judged(transfer(p, [0xA4]), "Fm")), ["tVD;DAT"])


class Stretching(unittest.TestCase):
    def test_stretched_setup_bound_fm(self):
        # chip is the slave and stretches before its ACK (bit 8); data valid 300 ns before the release: red (400)
        w = transfer(FM, [0xA4], chip="slave", stretch={8: 3000}, setup={8: 300})
        self.assertEqual(params(judged(w, "Fm", role="slave")), ["tSU;DAT"])
        w = transfer(FM, [0xA4], chip="slave", stretch={8: 3000}, setup={8: 400})
        self.assertEqual(judged(w, "Fm", role="slave"), [])

    def test_tvd_not_applied_to_stretched_low(self):
        w = transfer(FM, [0xA4], chip="slave", stretch={8: 3000}, setup={8: 500})
        self.assertEqual(judged(w, "Fm", role="slave"), [])

    def test_tvd_ack_red_for_slave(self):
        p = dict(FM, t_vd=950)
        self.assertEqual(params(judged(transfer(p, [0xA4], chip="slave"), "Fm", role="slave")), ["tVD;ACK"])


class Attribution(unittest.TestCase):
    def test_slave_case_records_master_rows(self):
        p = dict(FM, t_low=1250, t_high=1250)
        f, rec = i2c_timing.check(transfer(p, [0xA4], chip="slave"), mode="Fm", role="slave", configured_tlow_ns=1250)
        self.assertEqual(f, [])
        self.assertTrue(any(r.startswith("tLOW") for r in rec), rec)

    def test_master_case_does_not_judge_peer_ack(self):
        p = dict(FM, t_vd=950)
        w = transfer(p, [0xA4])
        f = judged(w, "Fm")
        self.assertEqual(params(f), ["tVD;DAT"])  # the chip's data bits; the peer's late ACK is only recorded

    def test_master_read_judges_own_ack_not_peer_data(self):
        # added after mutant i15 survived: in a read (R/W = 1) the slave sends the data bits and the chip (master)
        # the ACK; with every change 950 ns after the fall, the chip's address bits and its ACK are judged, the
        # peer's data bits only recorded
        p = dict(FM, t_vd=950)
        f, rec = i2c_timing.check(transfer(p, [0xA5, 0x3C], read=True), mode="Fm", role="master",
                                  configured_tlow_ns=1500)
        self.assertEqual(params(f), ["tVD;ACK", "tVD;DAT"])
        self.assertTrue(any(r.startswith("tVD;DAT") for r in rec), rec)

    def test_bad_mode_rejected(self):
        with self.assertRaises(ValueError):
            i2c_timing.check(transfer(FM, [0xA4]), mode="Fm+", role="master", configured_tlow_ns=1500)


if __name__ == "__main__":
    unittest.main()

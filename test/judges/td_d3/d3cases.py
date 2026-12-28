#!/usr/bin/env python3
"""W11-JUDGE-D3: the case table of the checks, shared by the offline tests (tests/test_td_d3.py) and the
calibration in the image (cal/run_cal.py). Every bound of PROFILE §2.3 and §3.3 has a pair in each direction:
green at the bound (with the measured value the judge must report), red one nanosecond beyond it in the named
column. The values are written here from the PROFILE's tables, not taken from the implementation.
A case: (name, protocol, row line, knobs of the reference device or a wave edit, red column or None, measured)."""
US = 1000
W = "w:00C3A5:5A,A5,0F"
R = "r:00C3A5:3"
S_BASE = f"C dev ent {W} {R}"
S_PAR = "C dev ent w:000010:11,22,33/p0 r:000010:3/p1"
S_RST = "C dev ent rst r:00C3A5:3 rst:8500 r:00C3A5:3"
S_NAK = "C dev ent r:000200:3/n1"
S_DEC = f"C dev ent {W} {R} per=2200 t1=925 t0=1200"
S_NAK12 = "C dev ent r:000200:3/n1 r:000200:1/n0 per=2200 t1=925 t0=1200"
S_BRK = "C dev ent w:000020:AA,BB/b6.9.8500 r:000020:2"
S_ARB = "C dev ent r:000300:4/a1 w:000300:99 r:000300:2/a0 r:000301:2 arb=250"
M_BASE = "C sensor rd:0292:010D"
M_800 = "C sensor rd:5A5A:A5A5/s800"
M_SHORT = "C sensor short:400 rd:0123:8456"
M_A800 = "C sensor rd:0292:010D rd:02A3:8011/s800 gap=100"
M_A400 = "C sensor rd:0292:010D short:400 rd:02A3:8011 gap=100"
M_S800 = "C sensor short:400 rd:02A3:8011/s800 gap=100"
M_S400 = "C sensor short:400 short:400 rd:02A3:8011 gap=100"


def _pair(name, proto, row, key, lo, hi, col, meas, step=1):
    """green at lo and hi, red at lo - step and hi + step"""
    out = []
    for tag, val, red in (("min", lo, None), ("under", lo - step, col), ("max", hi, None), ("over", hi + step, col)):
        if val is not None:
            out.append((f"{name}-{tag}", proto, row, {key: val}, red, None if red else (meas, val)))
    return out


CASES = {"swim": [], "am230x": []}
C = CASES["swim"]
C += _pair("swim-T1-data", "swim", S_BASE, "t1", 150, 250, "tim", "T1")
C += _pair("swim-T0-data", "swim", S_BASE, "t0", 1600, 2400, "tim", "T0")
C += _pair("swim-PER", "swim", S_BASE, "per", 2613, 2887, "tim", "PER")
C += _pair("swim-T1-ack", "swim", S_BASE, "ack_t1", 150, 250, "tim", None)
C += _pair("swim-T0-nack", "swim", S_PAR, "nack_t0", 1600, 2400, "tim", None)
C += _pair("swim-SYNC-entry", "swim", S_BASE, "sync_entry", 15200, 16800, "tim", None)
C += _pair("swim-SYNC-reset", "swim", S_RST, "sync_reset", 15200, 16800, "tim", None)
C += [
    # W9: a data frame no earlier than 2,612.5 ns after the fall of the acknowledge bit before it
    ("swim-W9-start-min", "swim", S_NAK, {"prefetch": True, "data_start": 2613}, None, None),
    ("swim-W9-start-under", "swim", S_NAK, {"prefetch": True, "data_start": 2612}, "tim", None),
    # W6: the acknowledge bit after the rise of the pb bit
    ("swim-W6-ack-1ns-after", "swim", S_BASE, {"ack_delay": 1}, None, None),
    ("swim-W6-ack-early", "swim", S_BASE, {"faults": ("ack-time:too-early",)}, "tim", None),
    # the receiving side: the rows fix the thresholds (D1 up to 925 ns, D0 from 1,200 ns; reset from 8,500 ns)
    ("swim-D1-925-read-as-1", "swim", S_DEC, {"th1": 926}, None, None),
    ("swim-D1-925-read-as-0", "swim", S_DEC, {"th1": 925}, "seq", None),
    ("swim-D0-1200-read-as-0", "swim", S_DEC, {"th1": 1200}, None, None),
    ("swim-D0-1200-read-as-1", "swim", S_DEC, {"th1": 1201}, "seq", None),
    ("swim-D0-2500-read-as-0", "swim", S_BASE, {"th_rst": 2501}, None, None),
    ("swim-D0-2500-read-as-reset", "swim", S_BASE, {"th_rst": 2500}, "seq", None),
    ("swim-RST-8500-seen", "swim", S_RST, {"th_rst": 8500}, None, None),
    ("swim-RST-8500-missed", "swim", S_RST, {"th_rst": 8501}, "seq", None),
    # r4, the same thresholds at the places the first blind round found unwatched: the debug host's acknowledge of a
    # data frame at 925 and 1,200 ns; a reset of 8,500 ns in the place of a pb bit; W11's window to its far end; the
    # repeated byte after a negative acknowledge of 1,200 ns (W9 counts from its fall: 1,200 + 1,413 = 2,613)
    ("swim-HACK-925-read-as-ack", "swim", S_NAK12, {"th_hack": 926}, None, None),
    ("swim-HACK-925-read-as-nack", "swim", S_NAK12, {"th_hack": 925}, "seq", None),
    ("swim-HACK-1200-read-as-nack", "swim", S_NAK12, {"th_hack": 1200}, None, None),
    ("swim-HACK-1200-read-as-ack", "swim", S_NAK12, {"th_hack": 1201}, "seq", None),
    ("swim-RST-8500-pb-seen", "swim", S_BRK, {"rst_pos": {("byte", 9): 8500}}, None, None),
    ("swim-RST-8500-pb-missed", "swim", S_BRK, {"rst_pos": {("byte", 9): 8501}}, "seq", None),
    ("swim-W11-250-seen", "swim", S_ARB, {"arb_watch": 250}, None, None),
    ("swim-W11-250-missed", "swim", S_ARB, {"arb_watch": 249}, "drv", None),
    ("swim-W11-250-t1-150", "swim", S_ARB, {"t1": 150}, None, None),
    ("swim-W11-250-t1-250", "swim", S_ARB, {"t1": 250}, None, None),
    ("swim-W9-resend-short-nack-min", "swim", S_NAK12, {"start_rise": 1413}, None, None),
    ("swim-W9-resend-short-nack-under", "swim", S_NAK12, {"start_rise": 1412}, "tim", None),
    # the bench's waiting times (bench checks, PROFILE §2.7): inside green, beyond red
    ("swim-wait-ack-150us", "swim", S_BASE, {"ack_delay": 150_000}, None, None),
    ("swim-wait-ack-250us", "swim", S_BASE, {"ack_delay": 250_000}, "seq", None),
    ("swim-wait-sync-900us", "swim", S_BASE, {"sync_delay": 900_000}, None, None),
    ("swim-wait-sync-1100us", "swim", S_BASE, {"sync_delay": 1_100_000}, "seq", None),
    # W6: "not yet ready": a negative acknowledge on a good frame, once; the debug host repeats (never red)
    ("swim-W6-busy-once", "swim", S_BASE, {"busy": (0, 3, 7)}, None, None),
    # the slowest and the fastest device the table allows, all at once
    ("swim-all-slow", "swim", S_BASE, {"t1": 250, "t0": 2400, "per": 2887, "ack_t1": 250, "sync_entry": 16800}, None,
     ("PER", 2887)),
    ("swim-all-fast", "swim", S_BASE, {"t1": 150, "t0": 1600, "per": 2613, "ack_t1": 150, "sync_entry": 15200}, None,
     ("PER", 2613)),
    # one bit wrong, one element missing or extra
    ("swim-data-bit-wrong", "swim", S_BASE, {"dflip": 4}, "seq", None),
    ("swim-data-parity-wrong", "swim", S_BASE, {"dflip": 9}, "seq", None),
    ("swim-data-nine-bits", "swim", S_BASE, {"faults": ("data-bits:omitted",)}, "seq", None),
    ("swim-data-eleven-bits", "swim", S_BASE, {"faults": ("data-bits:twice",)}, "drv", None),
    ("swim-two-syncs", "swim", S_BASE, {"faults": ("sync-entry:twice",)}, "drv", None),
    ("swim-ack-on-parity-error", "swim", S_PAR, {"faults": ("nack-cmd:inverted",)}, "seq", None),
    ("swim-extra-pull-at-the-end", "swim", S_BASE, {"faults": ("quiet:forbidden-end",)}, "drv", None),
    ("swim-rx-word-missing", "swim", "C dev ent srst", {"faults": ("rx:omitted-cmd",)}, "rx", None),
    ("swim-rx-word-twice", "swim", "C dev ent srst", {"faults": ("rx:twice",)}, "rx", None),
]
C = CASES["am230x"]
for _name, _key, _lo, _hi in (("Tgo", "tgo", 20, 200), ("Trel", "trel", 75, 85), ("Treh", "treh", 75, 85),
                              ("TLOW", "tlow", 48, 55), ("TH0", "th0", 22, 30), ("TH1", "th1", 68, 75),
                              ("Ten", "ten", 45, 55)):
    C += _pair(f"am-{_name}", "am230x", M_BASE, _key, _lo * US, _hi * US, "tim", _name)
C += [
    ("am-start-800us-answered", "am230x", M_800, {"th_start": 800 * US}, None, None),
    ("am-start-800us-refused", "am230x", M_800, {"th_start": 800 * US + 1}, "seq", None),
    ("am-short-400us-refused", "am230x", M_SHORT, {"th_start": 400 * US + 1}, None, None),
    ("am-short-400us-answered", "am230x", M_SHORT, {"th_start": 400 * US}, "seq", None),
    # r4, the same two thresholds in the other contexts: after an answer and after a start that was too short
    ("am-start-800us-after-answer-answered", "am230x", M_A800, {"th_ctx": {"answer": 800 * US}}, None, None),
    ("am-start-800us-after-answer-refused", "am230x", M_A800, {"th_ctx": {"answer": 800 * US + 1}}, "seq", None),
    ("am-short-400us-after-answer-refused", "am230x", M_A400, {"th_ctx": {"answer": 400 * US + 1}}, None, None),
    ("am-short-400us-after-answer-answered", "am230x", M_A400, {"th_ctx": {"answer": 400 * US}}, "seq", None),
    ("am-start-800us-after-short-answered", "am230x", M_S800, {"th_ctx": {"short": 800 * US}}, None, None),
    ("am-start-800us-after-short-refused", "am230x", M_S800, {"th_ctx": {"short": 800 * US + 1}}, "seq", None),
    ("am-short-400us-after-short-refused", "am230x", M_S400, {"th_ctx": {"short": 400 * US + 1}}, None, None),
    ("am-short-400us-after-short-answered", "am230x", M_S400, {"th_ctx": {"short": 400 * US}}, "seq", None),
    ("am-bit-wrong", "am230x", M_BASE, {"bflip": 17}, "seq", None),
    ("am-checksum-bit-wrong", "am230x", M_BASE, {"bflip": 39}, "seq", None),
    ("am-39-bits", "am230x", M_BASE, {"faults": ("bits:omitted",)}, "seq", None),
    ("am-41-bits", "am230x", M_BASE, {"faults": ("bits:twice",)}, "seq", None),
    ("am-no-end-pull", "am230x", M_BASE, {"faults": ("end:omitted",)}, "seq", None),
    ("am-pull-in-the-start", "am230x", M_BASE, {"faults": ("idle:forbidden",)}, "drv", None),
    ("am-pull-after-the-end", "am230x", M_BASE, {"faults": ("idle:forbidden-end",)}, "drv", None),
    ("am-rx-word-missing", "am230x", M_BASE, {"faults": ("rx:omitted",)}, "rx", None),
    ("am-rx-word-wrong", "am230x", M_BASE, {"faults": ("rx:inverted",)}, "rx", None),
]

# the third-party decoder (run in the image only, cal/run_cal.py): (name, protocol, row, knobs, sig must be red)
SIG_CASES = [
    ("sig-swim-good", "swim", "C dev ent w:007F80:A0 r:007F80:1", {}, False),
    ("sig-swim-limits", "swim", S_BASE, {"t1": 250, "t0": 2400, "per": 2887, "ack_t1": 150}, False),
    ("sig-swim-one-bit", "swim", "C dev ent w:007F80:A0 r:007F80:1", {"dflip": 3}, True),
    ("sig-swim-one-edge", "swim", "C dev ent w:007F80:A0 r:007F80:1", {"t0": 1300}, True),
    ("sig-am-good", "am230x", M_BASE, {}, False),
    ("sig-am-limits", "am230x", M_BASE, {"tlow": 55 * US, "th0": 22 * US, "th1": 75 * US, "tgo": 200 * US}, False),
    ("sig-am-one-bit", "am230x", M_BASE, {"bflip": 17}, True),
    ("sig-am-one-edge", "am230x", M_BASE, {"th0": 45 * US}, True),
]
# what the decoder must say on the good waves, written from the row and the decoder's source (raw/sigrok-...txt)
SIG_CONTENT = {
    "sig-swim-good": {"protocol": ["enter sequence", "write on-the-fly", "byte count 0x01", "address 0x007f80",
                                   "read on-the-fly", "byte count 0x01", "address 0x007f80"],
                      "target": ["start", "0xa0", "0xa0"], "count": ("0xa0", 4)},
    "sig-am-good": {"results": ["Humidity: 65.8 %", "Temperature: 26.9 °C", "Checksum: OK"], "bits": 40},
}

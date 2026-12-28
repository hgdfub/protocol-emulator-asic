#!/usr/bin/env python3
"""W7-A3 offline tests: the host frames of the merged bench (docs/plans/w7-a3/README.md §2 "Frame shape at the pins").
The cocotb host of test/host (delays.frame_events: T = the clock, CS_n fall at step 0, rising SCK at 8 + 8r, CS_n rise
4 steps after the last rise, t_CSW 8 steps) reaches the pins through one transport delay per pin kind, so in the pin log
the SCK rises are 8 cycles apart, first rise - CS_n fall = 8 + d and CS_n rise - last rise = 4 - d with one d in
{-1, 0, 1} per run; OPs follow the rises the pin log shows (isa A.8 issue cycles: detection = pad rise + 2).
content.pin_frames(pins, host="a24") checks that rule; the default (host="a22") keeps the A.2.2 schedule of C5R.
One PASS/FAIL line per test, then "RECA24 SUMMARY pass=N fail=M"; exit 1 on any failure. REC_IMPL=DIR imports the
modules from DIR (default test/rec). Every loop is bounded by its input size. Local runs only through hostguard."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REC = os.path.dirname(HERE)
IMPL = os.environ.get("REC_IMPL", REC)
sys.path.insert(0, os.path.abspath(IMPL))
import capture  # noqa: E402
import content  # noqa: E402
import hostframes as hf  # noqa: E402

TESTS = []


def test(fn):
    TESTS.append(fn)
    return fn


def eq(got, want, what):
    if got != want:
        raise AssertionError(f"{what}: got {got!r}, expected {want!r}")


def a24_frame(mosi, miso, d, cs_tail=4, spacing=8):
    """(ui, uo) of one frame from its CS_n fall (cycle 0) to the end of t_CSW: rises at 8 + d + spacing*r, SCK high
    4 cycles (the last 3), MOSI 4 cycles before each rise, MISO bit r on uo_out[7] from 4 cycles before rise r,
    CS_n rise cs_tail - d cycles after the last rise, then 8 cycles CS_n high."""
    nb = 8 * len(mosi)
    rises = [8 + d + spacing * r for r in range(nb)]
    cs_up = rises[-1] + cs_tail - d
    n = cs_up + 8
    ui, uo = [0x40] * n, [0] * n
    for c in range(cs_up):
        ui[c] &= ~0x40
    for r, x in enumerate(rises):
        b = (mosi[r // 8] >> (7 - r % 8)) & 1
        m = (miso[r // 8] >> (7 - r % 8)) & 1
        hi = 3 if r == nb - 1 else 4
        for c in range(max(0, x - 4), x):
            ui[c] = (ui[c] & ~0x20) | (b << 5)
            uo[c] = m << 7
        for c in range(x, min(x + hi, n)):
            ui[c] |= 0x80
            ui[c] = (ui[c] & ~0x20) | (b << 5)
            uo[c] = m << 7
    return ui, uo, rises, cs_up


def pins_of(parts, lead=20):
    ui, uo = [0x40] * lead, [0] * lead
    for pui, puo in parts:
        ui += pui + [0x40] * 6
        uo += puo + [0] * 6
    n = len(ui)
    return capture.Pins(n, ui, [0] * n, uo, [0] * n, [0] * n, [1] * n)


WCFG = hf.wcfg(3, 0x00, [0x460F])
WCFG_MISO = [0x80, (~WCFG.cmd) & 0xFF, 0x5A, 0x5A]


@test
def a24_accepts_each_delta():
    for d in (-1, 0, 1):
        ui, uo, rises, cs_up = a24_frame(WCFG.mosi, WCFG_MISO, d)
        fr, err = content.pin_frames(pins_of([(ui, uo)]), host="a24")
        eq(err, None, f"d={d}: error")
        f = fr[0]
        eq((f["first"], f["rise_first"], f["rise_last"], f["last"], f["end"]),
           (20, 20 + rises[0], 20 + rises[-1], 20 + cs_up - 1, 20 + cs_up + 7), f"d={d}: frame cycles")
        eq(f["ops"], [[20 + rises[31] + 2, [1, 0x300, 0x460F]]], f"d={d}: the WCFG OP at the last bit's rise + 2")


@test
def a24_one_delta_per_run():
    a = a24_frame(WCFG.mosi, WCFG_MISO, 0)[:2]
    b = a24_frame(WCFG.mosi, WCFG_MISO, 1)[:2]
    fr, err = content.pin_frames(pins_of([a, b]), host="a24")
    if err is None or "frame 1" not in err:
        raise AssertionError(f"a run with d = 0 then d = 1 must be refused at frame 1: {err!r}")


@test
def a24_rise_spacing():
    ui, uo, _, _ = a24_frame(WCFG.mosi, WCFG_MISO, 0, spacing=9)
    fr, err = content.pin_frames(pins_of([(ui, uo)]), host="a24")
    if err is None or "SCK rise" not in err:
        raise AssertionError(f"rises 9 cycles apart must be refused: {err!r}")


@test
def a24_cs_tail():
    ui, uo, _, _ = a24_frame(WCFG.mosi, WCFG_MISO, 0, cs_tail=5)
    fr, err = content.pin_frames(pins_of([(ui, uo)]), host="a24")
    if err is None or "CS_n" not in err:
        raise AssertionError(f"CS_n rising 5 cycles after the last rise (d = 0) must be refused: {err!r}")


@test
def a24_delta_bound():
    ui, uo, _, _ = a24_frame(WCFG.mosi, WCFG_MISO, 2)
    fr, err = content.pin_frames(pins_of([(ui, uo)]), host="a24")
    if err is None:
        raise AssertionError("first rise 10 cycles after the CS_n fall (d = 2) must be refused")


@test
def a22_default_unchanged():
    ui, uo, _, _ = a24_frame(WCFG.mosi, WCFG_MISO, 1)
    fr, err = content.pin_frames(pins_of([(ui, uo)]))
    if err is None or "A.2.2" not in err:
        raise AssertionError(f"the default rule (A.2.2) must refuse an a24 frame with d = 1: {err!r}")


@test
def a24_unknown_host():
    ui, uo, _, _ = a24_frame(WCFG.mosi, WCFG_MISO, 0)
    try:
        content.pin_frames(pins_of([(ui, uo)]), host="a25")
    except ValueError:
        return
    raise AssertionError("an unknown host rule must raise ValueError")


@test
def ops_follow_given_rises():
    rises = [9 + 8 * r for r in range(32)]
    eq(hf.expected_ops(WCFG, WCFG_MISO, rises=rises), [(rises[31] + 2, (1, 0x300, 0x460F))], "WCFG OP")
    eq(hf.expected_ops(WCFG, WCFG_MISO), [(8 + 8 * 31 + 2, (1, 0x300, 0x460F))], "default: the A.2.2 schedule")
    x = hf.xfer(3, 0, 2, 0, [])
    xm = [0x80, 0x20, 0x00, 0x11, 0x00, 0x22]
    rx = [7 + 8 * r for r in range(8 * len(x.mosi))]
    eq(hf.expected_ops(x, xm, rises=rx), [(rx[15] + 2 + 4, (4, 0, 0)), (rx[31] + 2 + 4, (4, 0, 0))], "XFER pops")


def main():
    npass = nfail = 0
    for fn in TESTS:
        try:
            fn()
            print(f"PASS {fn.__name__}")
            npass += 1
        except Exception as e:                     # noqa: BLE001 - any exception is that test's FAIL
            print(f"FAIL {fn.__name__}: {type(e).__name__}: {str(e)[:300]}")
            nfail += 1
    print(f"RECA24 SUMMARY pass={npass} fail={nfail} impl={os.path.relpath(IMPL, REC)}")
    return 1 if nfail else 0


if __name__ == "__main__":
    sys.exit(main())

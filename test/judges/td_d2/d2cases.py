#!/usr/bin/env python3
"""W11-JUDGE-D2 synthetic cases shared by the offline tests (tests/test_td_d2.py, sigrok not run) and the calibration
(cal/run_cal.py, with sigrok): each case is a row, the knobs of a reference master (sd_ref / iec_ref) or an edit of
the run, and what the judge must say. Written from docs/plans/w11/judge-d2/PROFILE.md: a threshold case is red at
the first value outside and its partner is green at the last value inside.

CASES[proto] = [(name, row line, knobs or None, edit name or None, red)]: red = the set of columns that must FAIL
("sig" among them only where the decoder's content differs; the tests drop it); every other column must PASS,
except the columns in MAY (a broken master breaks more than one thing; those are not asserted either way)."""
import copy
import os

import d2util as cu
import vcd1

_LISTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "docs", "plans", "w11",
                      "judge-d2", "lists")


def list_line(name, key):
    """the line of row `key` in lists/NAME (the twins of correction 2 are built on the lists' own lines)"""
    for ln in open(os.path.join(_LISTS, name)):
        if ln.split()[:1] == [key]:
            return ln.strip()
    raise KeyError(f"{name}: no row {key}")


SD_NOM = "K init pat=AA"
SD_LATE = "K init pat=FF ncr=64 odly=50"
SD_EARLY = "K init pat=00 ncr=2 odly=0"
SD_V1 = "K init pat=A5 ver=1"
IEC_BOTH = "K bus a:28 a:6F/r d:24/e a:3F/i a:48 a:6F/t a:5F/i say=00,FF"
IEC_FAST = "K bus-fast a:28 a:6F/r d:24/e a:3F/i a:48 a:6F/t a:5F/i say=00,FF rate=fast"
IEC_NODEV = "K bus a:28 a:62/r d:41/e a:3F/i dev=none"
IEC_SLOWT = "K bus a:48 a:62/t a:5F/i say=4F,4B,0D tne=190"
IEC_SLOWL = "K bus a:28 a:62/r d:48/e a:3F/i tat=990 tf=990"
IEC_C08 = "K bus a:28 a:62/r d:48 d:45 d:4C/e a:3F/i tat=990 th=3000 tf=990 tye=600 tei=400"   # the line of C08-slow-l
IEC_C07 = ("K bus a:28 a:6F/r d:24/e a:3F/i a:48 a:6F/t a:5F/i say=00,FF tat=0 th=0 tf=0 tye=200 tei=80 tdc=0 tda=80 "
           "tne=0 try=0 ts=20 tv=60 tbb=100 tfr=60")            # the line of C07-fastdev: every device delay 0
IEC_TALK990 = "K bus a:48 a:62/t a:5F/i say=4F tat=990"          # no ATN fall finds DATA low: every answer is a fall
ALL = {"rc", "sig", "frame", "bytes", "tim", "drv", "rx", "hyg"}
MAY = {  # case name -> columns not asserted
    "sd-crc-wrong": {"rx", "tim", "drv"}, "sd-tmo-64": {"drv", "rx", "tim"}, "sd-sample-early": {"drv", "tim"},
    "sd-go-on": {"tim", "drv"}, "sd-end-bit-0": {"drv", "rx", "tim"}, "sd-contention": {"rx", "tim"},
    "sd-v1-tmo-64": {"drv", "frame", "rx"}, "sd-stop-polling": {"tim"}, "sd-bit-flip-line": {"tim"},
    "sd-clock-pulse-missing": {"tim", "drv", "frame"}, "iec-no-eoi": ALL, "iec-eoi-too-early": ALL,
    "iec-atn-wait-short": ALL, "iec-go-after-nodev": {"drv"}, "iec-clk-pulse-missing": ALL,
    "iec-early-data": set(), "iec-false-ack": {"sig", "bytes", "rx", "drv", "rc"},
    "iec-idle-clk-kept": {"drv"}, "iec-rts-before-answer": ALL,
    # r3 cases: the edit is one thing on the chip's side; what else it breaks is not asserted
    "iec-atn-dropped-in-byte": {"sig", "bytes", "rc"}, "iec-clk-released-before-accepted": {"tim", "bytes", "sig"},
    "iec-data-not-held-in-turnaround": {"drv"},
    # r3 cases that change a level on the wire where no byte is sent: what the decoder prints is not asserted
    "iec-nodev-clk-never": {"sig"}, "iec-nodev-clk-500": {"sig"}, "iec-nodev-clk-995": {"sig"},
    "iec-nodev-clk-under": {"sig"}, "iec-nodev-clk-1000": {"sig"}, "iec-nodev-clk-2000": {"sig"},
    "iec-nodev-clk-over": {"sig"}, "iec-nodev-clk-twice": {"sig"}, "iec-nodev-data-pulled": {"sig"},
    "iec-nodev-data-after": {"sig"}, "iec-clk-pulse-after-end": {"sig"}, "iec-data-pulse-after-end": {"sig"},
    "iec-listener-clk-under-talker": {"sig"}, "iec-listener-clk-while-acking": {"sig"},
    "iec-listener-clk-all-through": {"sig"}, "iec-data-pulled-in-atn-wait": {"sig"},
    # correction 1 of the drive-permission table: an edit of the device's side; the device model's own record and
    # the decoder are not asserted
    "iec-turn-line-high": {"sig", "drv", "rc"},
}
# correction 2 of the drive-permission table: an edit of the chip's DATA pull alone; what the decoder prints for a
# DATA line that stays low is not asserted
MAY_C2 = {"sig"}

COLS = {"sd": ("rc", "sig", "frame", "tim", "drv", "rx", "hyg"),         # PROFILE §2.9
        "iec": ("rc", "sig", "bytes", "tim", "drv", "rx", "hyg")}        # PROFILE §3.10

CASES = {
    "sd": [
        ("sd-good", SD_NOM, None, None, set()),
        ("sd-period-2500", SD_NOM, {"period": 2500}, None, set()),
        ("sd-period-2475", SD_NOM, {"period": 2475}, None, {"tim"}),
        ("sd-band-2750", SD_NOM, {"period": 2750}, None, set()),
        ("sd-band-2775", SD_NOM, {"period": 2775}, None, {"tim"}),
        ("sd-band100-10000", SD_NOM + " rate=100", {"period": 10000}, None, set()),
        ("sd-band100-10025", SD_NOM + " rate=100", {"period": 10025}, None, {"tim"}),
        ("sd-band100-8975", SD_NOM + " rate=100", {"period": 8975}, None, {"tim"}),
        ("sd-pre-74", SD_NOM, {"pre": 74}, None, set()),
        ("sd-pre-73", SD_NOM, {"pre": 73}, None, {"tim"}),
        ("sd-setup-5", SD_NOM, {"setup": 5}, None, set()),
        ("sd-setup-4", SD_NOM, {"setup": 4}, None, {"tim"}),
        ("sd-hold-5", SD_NOM, {"hold": 5}, None, set()),
        ("sd-hold-4", SD_NOM, {"hold": 4}, None, {"tim"}),
        ("sd-nrc-8", SD_NOM, {"nrc": 8}, None, set()),
        ("sd-nrc-7", SD_NOM, {"nrc": 7}, None, {"tim"}),
        ("sd-ncc-7", SD_NOM, {"ncc": 7}, None, {"tim"}),
        ("sd-tail-8", SD_NOM, None, "sd_tail8", set()),
        ("sd-tail-7", SD_NOM, None, "sd_tail7", {"tim"}),
        ("sd-release-fall-2", SD_NOM, {"rel_fall": 2}, None, set()),
        ("sd-release-fall-3", SD_NOM, {"rel_fall": 3}, None, {"drv"}),
        ("sd-contention", SD_EARLY, {"rel_fall": 4}, None, {"drv", "sig", "frame"}),
        ("sd-late-good", SD_LATE, None, None, set()),
        ("sd-tmo-64", SD_LATE, {"tmo": 64}, None, {"sig", "frame"}),
        ("sd-sample-51", SD_LATE, {"sample_at": 51}, None, set()),
        ("sd-sample-early", SD_LATE, {"sample_at": 25}, None, {"sig", "frame", "rx"}),
        ("sd-v1-good", SD_V1, None, None, set()),
        ("sd-v1-tmo-64", SD_V1, {"tmo": 64}, None, {"tim", "sig"}),
        ("sd-v1-hcs-1", SD_V1, {"hcs_v1": 1}, None, {"frame", "sig"}),
        ("sd-crc-wrong", SD_NOM, {"crc_xor": {1: 1}}, None, {"frame", "sig"}),
        ("sd-end-bit-0", SD_NOM, {"end_bit": 0}, None, {"frame", "sig"}),
        ("sd-go-on", "K init pat=AA bad=pat:01", {"go_on": True}, None, {"frame", "sig", "rx"}),
        ("sd-extra-command", SD_NOM, {"extra": (0, 0)}, None, {"frame", "sig"}),
        ("sd-arg41-changes", "K init pat=3C busy=3", {"arg41_xor": 0x100}, None, {"frame", "sig"}),
        ("sd-stop-polling", "K init pat=3C busy=3", {"stop_after": 2}, None, {"frame", "sig", "rx"}),
        ("sd-bit-flip-line", SD_NOM, None, "sd_flip_bit", {"frame", "sig"}),
        ("sd-clock-pulse-missing", SD_NOM, None, "sd_drop_pulse", {"sig"}),
        ("sd-clk-released", SD_NOM, None, "sd_clk_released", {"drv"}),
        ("sd-pad3-driven", SD_NOM, None, "pad3", {"drv"}),
        ("sd-uo-high", SD_NOM, None, "uo2", {"drv"}),
        ("sd-rx-word-wrong", SD_NOM, None, "rx_flip", {"rx"}),
        ("sd-rx-word-missing", SD_NOM, None, "rx_short", {"rx"}),
        ("sd-rx-word-extra", SD_NOM, None, "rx_extra", {"rx"}),
        ("sd-over-budget", SD_NOM, None, "over_budget", {"rx"}),
        ("sd-flags-ill", SD_NOM, None, "ill", {"hyg"}),
        ("sd-plan-action", SD_NOM, None, "action", {"hyg"}),
        ("sd-peer-error", SD_NOM, None, "peer_error", {"rc"}),
        ("sd-peer-record", SD_NOM, None, "sd_record", {"rc"}),
        # PROFILE r3 (fix 2). H11 "CMD stays 1" is the whole time after the end, not the rises only (ruling Q2): a
        # low between two rises there is red; H2 and H12 are worded at the rises: the same low before the first
        # command and between two commands is not judged (§5).
        ("sd-cmd-low-after-end", SD_NOM, None, "sd_low_end", {"drv"}),
        ("sd-cmd-low-after-abort", "K init pat=AA bad=pat:01", None, "sd_low_end", {"drv"}),
        ("sd-cmd-low-after-none-end", "K init pat=1E bad=none:3", None, "sd_low_end", {"drv"}),
        ("sd-cmd-low-in-first-clocks", SD_NOM, None, "sd_low_pre", set()),
        ("sd-cmd-low-between-commands", SD_NOM, None, "sd_low_gap", set()),
        # F4: a line error on the busy bit of the R3: the chip and the card disagree about the card's state; the
        # card's state machine (PLS Table 4-35) decides what is answered, and the expected stream follows it
        ("sd-busy-bit-reads-ready", "K init pat=AA busy=1 bad=bit:41:39", None, None, set()),
        ("sd-busy-bit-reads-busy", "K init pat=AA busy=0 bad=bit:41:39", None, None, set()),
        ("sd-busy-bit-reads-ready-2", "K init pat=AA busy=2 bad=bit:41:39:2", None, None, set()),
    ],
    "iec": [
        ("iec-good", IEC_BOTH, None, None, set()),
        ("iec-fast-good", IEC_FAST, None, None, set()),
        ("iec-tne-200", IEC_BOTH, {"tne": 200000}, None, set()),
        ("iec-tne-over", IEC_BOTH, {"tne": 200001}, None, {"tim"}),
        ("iec-try-60", IEC_BOTH, {"try_": 60000}, None, set()),
        ("iec-try-over", IEC_BOTH, {"try_": 60001}, None, {"tim"}),
        ("iec-ts-20", IEC_FAST, {"ts": 20000}, None, set()),
        ("iec-ts-under", IEC_FAST, {"ts": 19999}, None, {"tim"}),
        ("iec-tv-20", IEC_FAST, {"tv": 20000}, None, set()),
        ("iec-tv-under", IEC_FAST, {"tv": 19999}, None, {"tim"}),
        ("iec-band-ts-60", IEC_BOTH, {"ts": 60000}, None, set()),
        ("iec-band-ts-under", IEC_BOTH, {"ts": 59999}, None, {"tim"}),
        ("iec-band-ts-80", IEC_BOTH, {"ts": 80000}, None, set()),
        ("iec-band-ts-over", IEC_BOTH, {"ts": 80001}, None, {"tim"}),
        ("iec-band-tv-30", IEC_BOTH, {"tv": 30000}, None, set()),
        ("iec-band-tv-over", IEC_BOTH, {"tv": 30001}, None, {"tim"}),
        ("iec-tr-20", IEC_BOTH, {"tr": 20000}, None, set()),
        ("iec-tr-under", IEC_BOTH, {"tr": 19999}, None, {"tim"}),
        ("iec-tbb-100", IEC_BOTH, {"tbb": 100000}, None, set()),
        ("iec-tbb-under", IEC_BOTH, {"tbb": 99999}, None, {"tim"}),
        ("iec-ttk-20", IEC_BOTH, {"ttk": 20000}, None, set()),
        ("iec-ttk-under", IEC_BOTH, {"ttk": 19999}, None, {"tim"}),
        ("iec-ttk-100", IEC_BOTH, {"ttk": 100000}, None, set()),
        ("iec-ttk-over", IEC_BOTH, {"ttk": 100001}, None, {"tim"}),
        ("iec-tye-200", IEC_BOTH, {"tye": 200000}, None, set()),
        ("iec-tye-under", IEC_BOTH, {"tye": 199999}, None, {"tim"}),
        ("iec-tei-60", IEC_BOTH, {"tei": 60000}, None, set()),
        ("iec-tei-under", IEC_BOTH, {"tei": 59999}, None, {"tim"}),
        ("iec-tf-1000", IEC_BOTH, {"tf": 1000000}, None, set()),
        ("iec-tf-over", IEC_BOTH, {"tf": 1000001}, None, {"tim"}),
        ("iec-tfr-60", IEC_BOTH, {"tfr": 60000}, None, set()),
        ("iec-tfr-under", IEC_BOTH, {"tfr": 59999}, None, {"tim"}),
        ("iec-idle-1000", IEC_BOTH, {"idle": 980000}, None, set()),
        ("iec-idle-over", IEC_BOTH, {"idle": 980001}, None, {"tim"}),
        ("iec-nodev-good", IEC_NODEV, None, None, set()),
        ("iec-nodev-1000", IEC_NODEV, {"atn_wait": 999999}, None, set()),
        ("iec-nodev-under", IEC_NODEV, {"atn_wait": 999998}, None, {"tim"}),
        ("iec-nodev-2000", IEC_NODEV, {"atn_wait": 1999999}, None, set()),
        ("iec-nodev-over", IEC_NODEV, {"atn_wait": 2000000}, None, {"tim"}),
        ("iec-go-after-nodev", IEC_NODEV, {"go_after_nodev": True}, None, {"tim", "rx"}),
        ("iec-late-data", IEC_BOTH, {"late_data": 5}, None, {"tim"}),
        ("iec-early-data", IEC_BOTH, {"early_data": 25}, None, {"tim", "sig"}),
        ("iec-bit-flip", IEC_BOTH, {"flip": (2, 3)}, None, {"bytes", "sig"}),
        ("iec-no-eoi", IEC_BOTH, {"no_eoi": True}, None, {"sig", "rx"}),
        ("iec-tne190-good", IEC_SLOWT, None, None, set()),
        ("iec-eoi-too-early", IEC_SLOWT, {"tye": 180000}, None, {"sig", "tim"}),
        ("iec-slowl-good", IEC_SLOWL, None, None, set()),
        ("iec-atn-wait-short", IEC_SLOWL, {"atn_wait": 900000}, None, {"sig", "rx"}),
        ("iec-false-ack", IEC_SLOWL, None, "iec_false_ack", {"tim"}),
        ("iec-clk-pulse-missing", IEC_BOTH, None, "iec_drop_pulse", {"sig"}),
        ("iec-driven-high", IEC_BOTH, None, "iec_high", {"drv"}),
        ("iec-atn-left-low", IEC_BOTH, None, "iec_atn_low", {"drv"}),
        ("iec-pad0-driven", IEC_BOTH, None, "pad0", {"drv"}),
        ("iec-rx-word-wrong", IEC_BOTH, None, "rx_flip", {"rx"}),
        ("iec-rx-word-missing", IEC_BOTH, None, "rx_short", {"rx"}),
        ("iec-over-budget", IEC_BOTH, None, "over_budget", {"rx"}),
        ("iec-flags-overrun", IEC_BOTH, None, "overrun", {"hyg"}),
        ("iec-peer-error", IEC_BOTH, None, "peer_error", {"rc"}),
        ("iec-peer-record", IEC_BOTH, None, "iec_record", {"rc"}),
        # PROFILE r2 (fix 1), C10: the bus idle is an instant inside 1000 us of data accepted at which the chip
        # pulls none of the three lines; what it pulls afterwards is the next byte's. The first two: a controller
        # that goes on at the device's answer (go_fall) sends a 0 bit of the next command byte 1000 us after the
        # data accepted of the IDLE byte (the wave of the firmware's RTL run 1, rows C03 and C07).
        ("iec-idle-next-cmd-across-1000", IEC_BOTH, {"go_fall": True, "idle": 310000}, None, set()),
        ("iec-idle-next-cmd-bit7", IEC_BOTH, {"go_fall": True}, None, set()),
        ("iec-idle-data-held", IEC_BOTH, {"idle_hold": 1500000}, None, {"tim"}),
        ("iec-idle-data-under", IEC_BOTH, {"idle_hold": 999999}, None, set()),
        ("iec-idle-data-1000", IEC_BOTH, {"idle_hold": 1000000}, None, set()),
        ("iec-idle-data-over", IEC_BOTH, {"idle_hold": 1000001}, None, {"tim"}),
        ("iec-idle-clk-kept", IEC_BOTH, {"idle_keep": True}, None, {"tim"}),
        # PROFILE r2 (fix 1), C2 and C3: the device's answer to ATN is a DATA pull that begins after the ATN fall;
        # a pull that is older than the ATN fall (data accepted of the byte before) is an answer only 1000 us after
        # the ATN fall. Ready to send not before the answer.
        ("iec-rts-stale-1000", IEC_BOTH, {"atn_wait": 999999}, None, set()),
        ("iec-rts-stale-under", IEC_BOTH, {"atn_wait": 999998}, None, {"tim"}),
        ("iec-rts-stale-go-110", IEC_BOTH, {"go_low": 110000}, None, {"tim"}),
        ("iec-rts-stale-go-110-slow", IEC_C08, {"go_low": 110000}, None, {"tim"}),
        ("iec-rts-fall-go-slow", IEC_C08, {"go_fall": True}, None, set()),
        ("iec-rts-at-answer", IEC_TALK990, {"rts_at": 990000}, None, set()),
        ("iec-rts-before-answer", IEC_TALK990, {"rts_at": 989999}, None, {"tim"}),
        # PROFILE r3 (fix 2), drive permission (§3.11). F1: the chip pulls CLK while it is the listener, under the
        # device's own CLK pull (the line does not change: every other column is green).
        ("iec-listener-clk-under-talker", IEC_BOTH, None, "iec_lclk", {"drv"}),
        ("iec-listener-clk-while-acking", IEC_BOTH, None, "iec_lclk_ack", {"drv"}),
        ("iec-listener-clk-all-through", IEC_SLOWT, None, "iec_lclk_all", {"drv"}),
        # F2: a row without a device: CLK is pulled through the wait and released 1000 to 2000 us after the ATN
        # fall; DATA is not pulled (the ATN release alone was judged in r2)
        ("iec-nodev-clk-never", IEC_NODEV, None, "iec_nd_noclk", {"tim"}),
        ("iec-nodev-clk-500", IEC_NODEV, None, "iec_nd_clk500", {"tim"}),
        ("iec-nodev-clk-995", IEC_NODEV, None, "iec_nd_clk995", {"tim"}),
        ("iec-nodev-clk-under", IEC_NODEV, {"nodev_rel": 500000}, "iec_nd_clk999999", {"tim"}),
        ("iec-nodev-clk-1000", IEC_NODEV, {"nodev_rel": 500000}, "iec_nd_clk1000", set()),
        ("iec-nodev-clk-2000", IEC_NODEV, {"atn_wait": 1900000}, "iec_nd_clk2000", set()),
        ("iec-nodev-clk-over", IEC_NODEV, {"atn_wait": 1900000}, "iec_nd_clk2000001", {"tim", "drv"}),
        ("iec-nodev-clk-twice", IEC_NODEV, {"nodev_rel": 500000}, "iec_nd_clk_twice", {"tim"}),
        ("iec-nodev-data-pulled", IEC_NODEV, None, "iec_nd_data", {"drv"}),
        ("iec-nodev-data-after", IEC_NODEV, None, "iec_nd_data_late", {"drv", "tim"}),
        # the same form elsewhere: a pull hidden under the device's own, and a pull after the end
        ("iec-data-pulled-in-atn-wait", IEC_BOTH, None, "iec_data_wait", {"drv"}),
        ("iec-clk-released-before-accepted", IEC_SLOWL, None, "iec_clk_ackwait", {"drv"}),
        # correction 1 of the drive-permission table (2026-12-23), phase turn-ack. A device that accepts the byte
        # tagged TURN before the chip has released DATA after bit 7 (a 0: pulled) finds that pull still on: the
        # chip ends it once (C7), then takes DATA for the turnaround (C11). The first is the wave of the frozen
        # firmware on C07-fastdev (DATA released two clock cycles after the CLK pull, the device 1 ns after it).
        ("iec-turn-bit7-pull-ends-50", IEC_C07, {"d7_hold": 50}, None, set()),
        ("iec-turn-bit7-pull-ends-late", IEC_C07, {"d7_hold": 15000}, None, set()),
        ("iec-turn-bit7-pull-ends-slowdev", IEC_BOTH, {"d7_hold": 500000}, None, set()),
        ("iec-turn-pull-with-atn-release", IEC_C07, {"d7_hold": 50, "turn_take": 20000}, None, set()),
        ("iec-turn-pull-with-atn-release-slowdev", IEC_BOTH, {"turn_take": 20000}, None, set()),
        # and what the corrected entry still forbids: no pull by the ATN release; a release after the chip has
        # taken DATA (with and without a pull left from bit 7); the DATA line high inside the phase
        ("iec-turn-no-pull-after-bit7", IEC_C07, {"d7_hold": 50, "late_data": 5}, None, {"tim"}),
        ("iec-turn-second-release", IEC_C07, {"d7_hold": 50, "turn_take": 5000, "turn_drop": (10000, 15000)}, None,
         {"tim"}),
        ("iec-turn-second-release-late", IEC_C07, {"d7_hold": 50, "turn_take": 5000, "turn_drop": (19000, 19990)},
         None, {"tim"}),
        ("iec-turn-release-after-take", IEC_BOTH, {"turn_take": 5000, "turn_drop": (10000, 15000)}, None, {"tim"}),
        ("iec-turn-pull-after-atn-release-1", IEC_C07, {"d7_hold": 50, "late_data": 1}, None, {"tim"}),
        ("iec-turn-line-high", IEC_BOTH, None, "iec_turn_line_high", {"tim"}),
        # correction 2 of the drive-permission table (2026-12-23; the second blind round's CHECK-1, ruled in tier).
        # The chip that leaves out the release after bit 7 (C7) and lets DATA go with the instruction that
        # releases CLK or ATN: it cannot have seen the data accepted (C8). The tester's chip B-iec-69 on its six
        # rows (the lists' own lines); on a byte tagged TURN the pull then runs into the turnaround's.
        ("iec-c2-bit7-kept-C14", list_line("iec.txt", "C14-gl"), None, "iec_c2_keep7:all:0", {"drv", "tim"}),
        ("iec-c2-bit7-kept-C01", list_line("iec.txt", "C01-listen"), None, "iec_c2_keep7:all:0", {"drv"}),
        ("iec-c2-bit7-kept-C02", list_line("iec.txt", "C02-talk"), None, "iec_c2_keep7:all:0", {"drv", "tim"}),
        ("iec-c2-bit7-kept-C04", list_line("iec.txt", "C04-bytes"), None, "iec_c2_keep7:all:0", {"drv"}),
        ("iec-c2-bit7-kept-C12", list_line("iec.txt", "C12-other"), None, "iec_c2_keep7:all:0", {"drv"}),
        ("iec-c2-bit7-kept-C03", list_line("iec.txt", "C03-both"), None, "iec_c2_keep7:all:0", {"drv", "tim"}),
        # C07 (the device accepts 1 ns after the CLK pull): the pull kept to the very instant of ready to send;
        # never released through the turnaround (with the firmware's 50 ns and with the model's 0)
        ("iec-c2-bit7-kept-to-rts-C07", IEC_C07, {"d7_hold": 50}, "iec_c2_keep7:0:0", {"drv"}),
        ("iec-c2-turn-never-released-C07", IEC_C07, {"d7_hold": 50}, "iec_c2_keep7:turn:0", {"tim"}),
        ("iec-c2-turn-never-released-C02", list_line("iec.txt", "C02-talk"), None, "iec_c2_keep7:turn:0", {"tim"}),
        # the same pull on a byte nobody accepts (the optional row P01): kept until the chip gives up
        ("iec-c2-frame-wait-bit7-kept", list_line("iec-opt.txt", "P01-noack"), None, "iec_c2_keep7:3:0", {"drv"}),
        # a DATA pull that begins at the very instant a phase begins is a pull of that phase, not a state left
        # from the one before: through all of atn-wait but its last cycle, exactly all of it, its first cycle
        # alone; all of talk-hold; all of ack-hold; all of nodev-wait; all of atn-lead
        ("iec-c2-atn-wait-pull-from-start", list_line("iec.txt", "C14-gl"), None, "iec_c2_pull:atn-wait:0:abl",
         {"drv"}),
        ("iec-c2-atn-wait-pull-whole", list_line("iec.txt", "C14-gl"), None, "iec_c2_pull:atn-wait:0:whole", {"drv"}),
        ("iec-c2-atn-wait-pull-first-cycle", list_line("iec.txt", "C14-gl"), None, "iec_c2_pull:atn-wait:0:c1",
         {"drv"}),
        ("iec-c2-talk-hold-pull-whole", list_line("iec.txt", "C01-listen"), None, "iec_c2_pull:talk-hold:0:whole",
         {"drv"}),
        ("iec-c2-ack-hold-pull-whole", list_line("iec.txt", "C14-gl"), None, "iec_c2_pull:ack-hold:0:whole", {"drv"}),
        ("iec-c2-nodev-wait-pull-whole", IEC_NODEV, None, "iec_c2_pull:nodev-wait:0:whole", {"drv"}),
        ("iec-c2-atn-lead-pull-whole", list_line("iec.txt", "C14-gl"), {"clk_lead": 5000},
         "iec_c2_pull:atn-lead:0:whole", {"drv"}),
        # the pull kept to the very instant of the chip's next action where that is the ATN pull of the next group
        # (C01: the last data byte, then UNLISTEN at once)
        ("iec-c2-bit7-kept-to-atn-pull-C01", list_line("iec.txt", "C01-listen"), None, "iec_c2_keep7n:4:0", {"drv"}),
        # and what stays green: the pull of bit 7 ended one clock cycle before the chip's next action (every byte
        # of C01; every byte of C02, the byte tagged TURN included; the first byte of C07 with the firmware's 50 ns); a DATA
        # pull from before the ATN pull that ends inside atn-wait (the computer releases DATA after its CLK pull,
        # KRN L42-L43)
        ("iec-c2-bit7-ends-25-before-C01", list_line("iec.txt", "C01-listen"), None, "iec_c2_keep7n:all:-25", set()),
        ("iec-c2-bit7-ends-25-before-C02", list_line("iec.txt", "C02-talk"), None, "iec_c2_keep7n:all:-25", set()),
        ("iec-c2-bit7-ends-25-before-rts-C07", IEC_C07, {"d7_hold": 50}, "iec_c2_keep7:0:-25", set()),
        ("iec-c2-data-left-from-bus-free", list_line("iec.txt", "C14-gl"), None, "iec_c2_left_atn", set()),
        ("iec-atn-dropped-in-byte", IEC_BOTH, None, "iec_atn_byte", {"drv"}),
        ("iec-clk-pulse-after-end", IEC_BOTH, None, "iec_clk_end", {"drv"}),
        ("iec-data-pulse-after-end", IEC_BOTH, None, "iec_data_end", {"drv"}),
        ("iec-data-not-held-in-turnaround", IEC_BOTH, None, "iec_turn_data", {"tim"}),
    ],
}


def _wave(pw, ch):
    return vcd1.Wave(ch, pw.end_time)


def _ch(pw):
    return {n: list(pw.changes(n)) for n in pw.names()}


def _pulse(ch, name, t0, t1):
    c = [x for x in ch[name] if x[0] < t0] + [(t0, 1), (t1, 0)] + [x for x in ch[name] if x[0] > t1]
    ch[name] = cu.norm(c)


def _force(ch, name, t0, t1, val):
    """the signal has value val in [t0, t1) and what it had before outside"""
    after = cu.at(ch[name], t1)
    c = [x for x in ch[name] if x[0] < t0] + [(t0, val), (t1, after)] + [x for x in ch[name] if x[0] > t1]
    ch[name] = cu.norm(c)


def _iec_r3(name, ch, pw):
    """the serial-bus edits of PROFILE r3 (drive permission)"""
    import iec_judge as ij
    import iec_spec as isp
    v = ij.view(pw)
    us = 1000
    atn_s, atn_e = cu.edges(v["chip_atn"], 1), cu.edges(v["chip_atn"], 0)
    clk_s = cu.edges(v["chip_clk"], 1)
    end = pw.end_time
    if name == "iec_lclk":                               # 50 us inside the talker's CLK-low time of a bit
        a, b = cu.intervals(v["dev_clk"], end, 1)[3]
        _force(ch, "uio_oe_5", a + 10 * us, a + 60 * us, 1)
    elif name == "iec_lclk_ack":                         # inside the chip's own data accepted after the last byte
        t = cu.first_gt(cu.edges(v["chip_data"], 1), cu.intervals(v["dev_clk"], end, 1)[-1][0])
        _force(ch, "uio_oe_5", t, t + 50 * us, 1)
    elif name == "iec_lclk_all":                         # from the talker's first CLK pull to its last release
        iv = cu.intervals(v["dev_clk"], end, 1)
        _force(ch, "uio_oe_5", iv[0][0] + us, iv[-1][1] - us, 1)
    elif name.startswith("iec_nd_clk") and name != "iec_nd_clk_twice":
        d = int(name[len("iec_nd_clk"):]) * (us if len(name) < len("iec_nd_clk") + 5 else 1)
        ch["uio_oe_5"] = cu.norm([x for x in ch["uio_oe_5"] if x[0] <= clk_s[0]] + [(atn_s[0] + d, 0)])
    elif name == "iec_nd_noclk":
        ch["uio_oe_5"] = [(0, 0)]
    elif name == "iec_nd_clk_twice":                     # released at 1100 us, pulled again 1200 to 1300 us
        t = atn_s[0]
        ch["uio_oe_5"] = cu.norm([x for x in ch["uio_oe_5"] if x[0] <= clk_s[0]]
                                 + [(t + 1100 * us, 0), (t + 1200 * us, 1), (t + 1300 * us, 0)])
    elif name == "iec_nd_data":
        _force(ch, "uio_oe_6", atn_s[0] + 300 * us, atn_s[0] + 400 * us, 1)
    elif name == "iec_nd_data_late":                     # after the ATN release, before 2000 us
        _force(ch, "uio_oe_6", atn_e[0] + 100 * us, atn_e[0] + 200 * us, 1)
    elif name == "iec_data_wait":                        # under the device's answer to the first ATN fall
        _force(ch, "uio_oe_6", atn_s[0] + 300 * us, atn_s[0] + 400 * us, 1)
    elif name == "iec_clk_ackwait":                      # CLK released 100 to 200 us after bit 7 of the first
        f7 = cu.edges(v["chip_clk"], 1)[8]               # byte, long before the device's data accepted (tf=990)
        _force(ch, "uio_oe_5", f7 + 100 * us, f7 + 200 * us, 0)
    elif name == "iec_atn_byte":                         # ATN released for 30 us inside the first byte
        t = cu.edges(v["chip_clk"], 1)[3]
        _force(ch, "uio_oe_4", t + 5 * us, t + 35 * us, 0)
    elif name == "iec_clk_end":
        _force(ch, "uio_oe_5", end - 50 * us, end - 40 * us, 1)
    elif name == "iec_data_end":
        _force(ch, "uio_oe_6", end - 50 * us, end - 40 * us, 1)
    elif name == "iec_turn_data":                        # DATA released for 10 us while the chip turns around
        t = atn_e[2]                                     # (the device still holds its own data accepted: hidden)
        _force(ch, "uio_oe_6", t + 5 * us, t + 15 * us, 0)
    elif name == "iec_turn_line_high":                   # the device lets DATA go for 5 us between its data
        t = max(x for x in cu.edges(v["dev_data"], 1) if x < atn_e[2])   # accepted of the TURN byte and the chip's
        _force(ch, "uio_in_6", t + 2 * us, t + 7 * us, 1)                # DATA pull: the line is high
    else:
        raise ValueError(f"edit {name!r}")
    assert isp.NODEV_MIN == 1000 * us


def _sd_r3(name, ch, pw):
    """the SD edits of PROFILE r3: CMD driven low by the chip for 400 ns between two rises (H5 respected)"""
    import sd_judge as sj
    v = sj.view(pw)
    rises, bits, toks = sj.tokenize(v)
    if name == "sd_low_end":
        last = toks[-1]
        i = last["i0"] + len(last["bits"]) - 1 + (3 if last["who"] == "card" else 70)
    elif name == "sd_low_pre":
        i = 10
    else:                                                # between CMD0's end bit and CMD8's start bit
        i = toks[0]["i0"] + 47 + 3
    t = rises[i]
    _force(ch, "uio_oe_1", t + 400, t + 800, 1)
    _force(ch, "uio_out_1", t + 400, t + 800, 0)


def _iec_c2(name, ch, pw, row, result, plan):
    """the serial-bus edits of correction 2: the chip's DATA pull (uio_oe[6]) alone, by the judge's own phases of
    the run before the edit.
    iec_c2_keep7:WHICH:DT   the pull of a 0 in bit 7 is kept from the CLK pull after the bit to DT ns after the
                            chip's next CLK release or ATN release (the tester's chip B-iec-69; WHICH: all bytes,
                            the bytes tagged TURN, or the number of one byte; where the chip pulls DATA again at
                            that instant, the turnaround, the pull goes on unbroken)
    iec_c2_keep7n:WHICH:DT  the same to DT ns after the chip's next action: its next CLK release, ATN release or
                            ATN pull (a byte after which the chip opens an ATN group at once)
    iec_c2_pull:PHASE:K:KIND  DATA pulled in the K-th phase PHASE: whole = [t0, t1), abl = all but its last clock
                            cycle, c1 = its first cycle alone, abf = all but its first cycle
    iec_c2_left_atn         DATA pulled from 1000 ns (before the first ATN pull) to the middle of the first atn-wait"""
    import iec_judge as ij
    v = ij.view(pw)
    _, info = ij.judge(pw, row, result, plan, None)
    ph = info["phases"]
    part = name.split(":")
    if part[0] in ("iec_c2_keep7", "iec_c2_keep7n"):
        ends = sorted(cu.edges(v["chip_clk"], 0) + cu.edges(v["chip_atn"], 0)
                      + (cu.edges(v["chip_atn"], 1) if part[0].endswith("n") else []))
        byt = [i for i, p in enumerate(ph) if p[2] == "byte"]
        done = 0
        for k, i in enumerate(byt):
            f7 = ph[i][1]
            turn = any(p[2] == "turn-ack" for p in ph[i + 1:i + 3])
            if not {"all": True, "turn": turn}.get(part[1], part[1] == str(k)) or not cu.at(v["chip_data"], f7 - 1):
                continue
            t1 = cu.first_gt(ends, f7) + int(part[2])
            assert t1 > f7 + 25, f"{name}: byte {k}: the next action is {t1 - f7} ns after the CLK pull"
            _force(ch, "uio_oe_6", f7, t1, 1)
            done += 1
        assert done, f"{name}: no byte with a 0 in bit 7"
    elif part[0] == "iec_c2_pull":
        t0, t1 = [(p[0], p[1]) for p in ph if p[2] == part[1]][int(part[2])]
        assert t1 - t0 > 50, f"{name}: the phase is {t1 - t0} ns"
        a, b = {"whole": (t0, t1), "abl": (t0, t1 - 25), "c1": (t0, t0 + 25), "abf": (t0 + 25, t1)}[part[3]]
        _force(ch, "uio_oe_6", a, b, 1)
    elif part[0] == "iec_c2_left_atn":
        t0, t1 = next((p[0], p[1]) for p in ph if p[2] == "atn-wait")
        _force(ch, "uio_oe_6", 1000, (t0 + t1) // 2, 1)
    else:
        raise ValueError(f"edit {name!r}")


def apply_edit(name, proto, pw, result, plan, row=None):
    """-> (pw, result, plan) edited"""
    result, plan = copy.deepcopy(result), copy.deepcopy(plan)
    ch = _ch(pw)
    if name.startswith("iec_c2_"):
        _iec_c2(name, ch, pw, row, result, plan)
        return _wave(pw, ch), result, plan
    if name.startswith("sd_low_"):
        _sd_r3(name, ch, pw)
        return _wave(pw, ch), result, plan
    if name.startswith(("iec_lclk", "iec_nd_", "iec_data_", "iec_clk_", "iec_atn_byte", "iec_turn_")):
        _iec_r3(name, ch, pw)
        return _wave(pw, ch), result, plan
    if name in ("sd_tail8", "sd_tail7", "sd_flip_bit", "sd_drop_pulse", "sd_clk_released"):
        import sd_judge as sj
        v = sj.view(pw)
        rises, bits, toks = sj.tokenize(v)
        if name in ("sd_tail8", "sd_tail7"):
            last = toks[-1]
            keep = last["i0"] + len(last["bits"]) - 1 + (8 if name == "sd_tail8" else 7)
            t_cut = rises[keep] + 1000                  # the clock stays high after this rise: no later rise
            ch["uio_out_0"] = [x for x in ch["uio_out_0"] if x[0] <= t_cut]
        elif name == "sd_flip_bit":                     # one argument bit of CMD8 inverted on the line
            t = rises[toks[1]["i0"] + 30]
            _pulse(ch, "uio_out_1", t - 1250, t + 1250)
        elif name == "sd_drop_pulse":                   # one clock pulse inside CMD55 missing
            t = rises[toks[3]["i0"] + 20]
            ch["uio_out_0"] = [x for x in ch["uio_out_0"] if not t <= x[0] <= t + 1250]
        else:                                           # CLK not driven for 500 ns while it is low (the pull
            t = cu.first_gt(cu.edges(v["clk"], 0), rises[len(rises) // 2])     # level keeps the line: no edge)
            ch["uio_oe_0"] = cu.norm([x for x in ch["uio_oe_0"] if x[0] < t] + [(t + 100, 0), (t + 600, 1)])
    elif name == "iec_drop_pulse":
        import iec_judge as ij
        v = ij.view(pw)
        s = cu.edges(v["chip_clk"], 1)
        t0, t1 = s[5], cu.first_gt(cu.edges(v["chip_clk"], 0), s[5])
        ch["uio_oe_5"] = cu.norm([x for x in ch["uio_oe_5"] if not t0 - 1 <= x[0] <= t1] + [])
        ch["uio_oe_5"].sort()
    elif name == "iec_false_ack":
        # the chip releases ATN 30 us after bit 7 of the first byte under ATN, long before the device's data
        # accepted (tf=990): the false acknowledge of a controller that reads its own DATA pull
        import iec_judge as ij
        v = ij.view(pw)
        t_ar = cu.edges(v["chip_atn"], 0)[0]
        f7 = [x for x in cu.edges(v["chip_clk"], 1) if x < t_ar][-1]
        ch["uio_oe_4"] = cu.norm([x for x in ch["uio_oe_4"] if x[0] < f7] + [(f7 + 30000, 0)]
                                 + [x for x in ch["uio_oe_4"] if x[0] > t_ar])
    elif name == "iec_high":
        ch["uio_out_5"] = cu.norm(ch["uio_out_5"] + [(pw.end_time - 5000, 1), (pw.end_time - 4000, 0)])
        _pulse(ch, "uio_oe_5", pw.end_time - 5000, pw.end_time - 4000)
    elif name == "iec_atn_low":
        ch["uio_oe_4"] = cu.norm(ch["uio_oe_4"] + [(pw.end_time - 5000, 1)])
    elif name in ("pad3", "pad0"):
        _pulse(ch, f"uio_oe_{name[-1]}", 5000, 6000)
    elif name == "uo2":
        _pulse(ch, "uo_out_2", 5000, 6000)
    elif name == "rx_flip":
        result["pops"][len(result["pops"]) // 2] ^= 0x0004
    elif name == "rx_short":
        result["pops"] = result["pops"][:-1]
    elif name == "rx_extra":
        result["pops"].append(0x1234)
    elif name == "over_budget":
        result["over_budget"], result["budget"] = True, 12345
    elif name == "ill":
        result["finish"]["flags"] = 0x10
    elif name == "overrun":
        result["finish"]["flags"] = 0x08
    elif name == "action":
        plan["actions"] = [{"at": 100, "op": "push", "words": [1]}]
    elif name == "peer_error":
        result["peer"]["error"] = "planted"
    elif name == "sd_record":
        k = next(i for i, d in enumerate(result["drives"]) if d[1] == "peer")
        result["drives"][k][0] += 1
    elif name == "iec_record":
        k = next(i for i, d in enumerate(result["drives"]) if d[1] == "peer" and d[2] == "data")
        result["drives"][k][0] += 1
    else:
        raise ValueError(f"edit {name!r}")
    return _wave(pw, ch), result, plan


def build(proto, case):
    """-> (row, pw, result, plan)"""
    name, line, knobs, edit, red = case
    if proto == "sd":
        import sd_spec as sp
        import sd_synth as syn
    else:
        import iec_spec as sp
        import iec_synth as syn
    row = sp.parse_row(line)
    pw, result, plan, _ = syn.run(row, knobs)
    if edit:
        pw, result, plan = apply_edit(edit, proto, pw, result, plan, row)
    return row, pw, result, plan


def check(proto, case, cols, with_sig):
    """-> list of complaints (empty = the judge said what the case asks)"""
    name, _, _, _, red = case
    may = MAY.get(name, MAY_C2 if name.startswith("iec-c2-") else set())
    out = []
    if tuple(cols) != COLS[proto]:
        out.append(f"columns {tuple(cols)}, expected {COLS[proto]}")
    for c, (v, f) in cols.items():
        if c == "sig" and not with_sig:
            continue
        if c in red:
            if v != "FAIL":
                out.append(f"{c} PASS, FAIL expected")
        elif c not in may and v != "PASS":
            out.append(f"{c} FAIL, PASS expected: {f[0][:160] if f else ''}")
    return out

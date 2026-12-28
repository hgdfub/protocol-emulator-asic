"""UART cases W-01..W-08 of the WP8b matrix on the reference model (W3 WP8b step B7): the case list, the host
configuration of fw/uart, and the tools/modelrun script of each run (sub-plan
docs/plans/2026-11-15-w3-wp8b-subplan.md section 3, with the section 7 rulings; judged by run_matrix.py).

Chip set-up (both directions on core 0; one direction per run):
  - transmit: fw/uart/uart_tx.s (count draft C5). TXD = core 0 vp0 on uo_out[4] (TT recommendation, isa 9.11;
    chip OSEL_UO_B = 0x0020: field [9:5] = select code 1 = core 0 vp0, isa 2.15.4). The RX pad ui_in[3] idles high.
  - receive: fw/uart/uart_rx.s (count draft C6, the reference receive firmware of isa 10.6.6). RXD = ui_in[3]
    (VPIN_IN = 0x0330: vp1 and vp2 select input 3, isa 10.6.6).
  - host configuration (written with write-config OPs before START, one per cycle from cycle 256 + words + 1):
    first the firmware's own .config records (pasm .cfg), then the documented per-format values below, which
    win; WRAP from the .wrap_target/.wrap records; then Y and TR (write-register OP, isa 2.15.5), then the
    prefilled TX words, then START. The values are those of the firmware headers (C5, C6) and isa 10.6.6:
      transmit: SHIFT_CTL 0x0010, BE_PINS 0x0000, BE_CTL 0x0011, BE_FMT 0x0020, CRC_POLY 0x0001, CRC_INIT 0,
        CRC_XOROUT 1 for odd parity else 0, NCO_CTL 0; TR = n; Y = [0] parity enabled, [1] two stop bits,
        [2] one character per word (n = 9).
      receive: VPIN_IN 0x0330, SHIFT_CTL 0x1000, BE_PINS 0x0008, BE_CTL 0x0002 (parity none) / 0x0012,
        BE_FMT 0x0020, CRC_POLY 0x0001, CRC_INIT 0, CRC_RESID 1 for odd parity else 0, NCO_CTL 0;
        Y = 0x1000 (= SHIFT_CTL), TR = n + p.
      NCO_PER and NCO_H (both directions): NCO table below. NCO_PER = round(256 f_clk / baud) (isa 10.3);
        NCO_H = the reference receive firmware's best H of isa 10.6.1 as rewritten by S84 (commit 859071109;
        W9-Q28R, docs/plans/w9/q28r/margin.py and raw/local-margin-eight-*.txt; 3 Mbaud = isa 10.6.4's table).
        Before W9-Q28R: model/delivery2.txt at 3 Mbaud and docs/plans/w3-wp8b-tdd/nco_h_rates.txt elsewhere
        (1 and 3 Mbaud differ; 9600 and 115200 are unchanged).
        The transmitter only needs NCO_H >= 0x000100 (C5 header); it uses the same values.
  - TX FIFO words (C5 header, isa 7.9 "Transmit word packing"): q = 2 characters per word for n <= 8 (low byte
    first), q = 1 for n = 9; an odd count: the pairs, then, when the TX FIFO is empty, Y[2] set and the last
    character as a one-character word, then, when it is empty again, Y[2] cleared. "When the FIFO is empty" is
    decided by the host from the chip's TX FIFO count (ModelCounter: a model run up to that cycle; a host would
    read it in an XFER count snapshot, isa A.6.8).
  - host link timing (W-03, W-07, W-08 "主机按 OP 时刻表"): hostops.schedule frame by frame (back-to-back XFER
    frames of n = 8 words, D = 8, c = 2, G = 12; isa 10.7.1), counts from ModelCounter.
  - W-02 and W-02c (transmit period, "背靠背不断流"; the row names no host timing): the bench pushes each further
    word on the line's frame clock (two cycles after the start edge of the character whose word the firmware
    has just pulled), so the stream never breaks for want of words. Run 1 used the link schedule here too: at
    9E1, 3 Mbaud, 40 MHz (q = 1, U = 90.9 %: burst only by isa 10.7.3) the TX FIFO ran empty after 69 us and N1
    found no continuous segment; that is the link's limit (W-03 judges it as burst), not the transmitter's.
  - receive pops outside the link schedule (W-04, W-05, W-06): one pop per stimulus frame, at
    max(1 bit, 64 cycles) + 2 cycles after the centre of the frame's first stop bit (after the chip's push on
    both the normal and the frame-error path; the host only reads, it does not pace the line).

Ruling Q14 (B11 closure, 2026-11-15) adds two rows:
  - W-03b (transmit 8N1 at 3 Mbaud and 115200, both clocks): 12 characters in three bursts of 2 words; before the
    second and the third burst the host waits until the TX FIFO is empty and then until the line has idled
    IDLE_GAP_BITS (6, 13.5) bit times after the last stop bit (the push cycle: FIFO empty + the 2 characters still
    on the line + the gap), so the transmitter idles >= 4 bit times twice (run_matrix judges this as `pre` on the
    line). Judged as the other transmit rows (s0, sp, sm, 7c and run hygiene: no tick overrun).
  - W-06b (receive 8N1 at 9600, 115200, 3 Mbaud, both clocks): per segment (+2 % and -2 % bit time) an
    author-written glitch on the idle line, a low pulse of round(0.3 T) ns (uartstim kind glitch), then
    W06B_IDLE_BITS = 12 idle bit times, then one good frame (0x55, then 0xAA). The C7 frames hold only the good
    frames (a false start is no frame, uartstim.c7_frames), so N3 expects exactly those RX words. The idle of 12
    bits (the row asks for >= 2) keeps the glitch a frame "without an internal edge" for check 7 (its rise lies
    0.3 bit after the fall: k = 0; the good frame starts after check 7's window of frame + 0.5 bits); sigrok's
    annotations of the glitch are recorded, not judged (run_matrix n9a, n9.split_glitch_rows).

W4 EX2 pre-gate (owner ruling 2026-11-19, batch docs/plans/2026-11-19-s13-batch-w4-1.md item 2: EX2 adopted with the
selection predicate in form (ii); contract docs/plans/w4-ex2/pregate/CONTRACT.md):
  - ex2_chip(case[, build]): the chip configuration test/proto_model/ex2.py's predicate needs (clk, NCO_PER, NCO_H,
    n, parity): with build, what host_config writes for the run (mutants included); without, the NCO table.
  - w06_short_low_ns(case, T): W-06's short low keeps uartstim's default length where EX2's predicate selects it
    (with the NCO table and the segment's sigrok call), else it moves to the middle of the window
    (S_stop,max + m_c, break_min): exactly the +2 % segments of r6-r8 (3 Mbaud), the other 15 unchanged.

Characters (sub-plan W-01): 0x55, 0xAA, 0x00, 0xFF twice each, plus one: 0x0F, read as its low n bits (n = 9:
0x155, 0x0AA, 0x000, 0x1FF, and 0x00F). The ninth character is the author's choice: at odd n the four fixed
bytes are bit palindromes (0x15/0x0A at n = 5, ...), so only a non-palindrome shows a reversed bit order in every
row (the same ninth byte as the B4 image test).
"""
import hashlib
import json
import math
import pathlib
import subprocess
import sys
from dataclasses import dataclass, field

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent.parent / "fw" / "host"))
import ca  # noqa: E402
import hostops  # noqa: E402
import words as hw  # noqa: E402  (fw/host/words.py: the driver's word functions, step B10)
import pm  # noqa: E402
import uartstim  # noqa: E402
import n9  # noqa: E402
import ex2  # noqa: E402

CORE = 0
TX_PAD, RX_PAD = "uo_4", "ui_3"
PINS = {"uart_tx": TX_PAD, "uart_rx": RX_PAD}
OSEL_UO_B_TX = 1 << 5            # uo_out[4] <- select code 1 = core 0 vp0
FIFO_DEPTH = 8
STIM_OFFSET_NS = 20000           # receive stimulus starts here (after START for any program of <= 256 words)
BREAK_MARGIN_BITS = 4            # W-06 break: low for the whole frame plus this many bits
IDLE_GAP_BITS = (6, 13.5)        # W-03b: idle line before the 2nd and 3rd burst, bit times after the last stop bit
W06B_IDLE_BITS = 12              # W-06b: idle bit times between the glitch's rise and the good frame

# (clk_ns, baud) -> (NCO_PER, NCO_H); see the module doc
NCO = {
    (20, 9600): (0x145855, 0x0A0C5A), (20, 115200): (0x01B207, 0x00D2B4),
    (20, 1000000): (0x003200, 0x001601), (20, 3000000): (0x0010AB, 0x000553),
    (25, 9600): (0x1046AB, 0x0809A8), (25, 115200): (0x015B39, 0x00A88E),
    (25, 1000000): (0x002800, 0x001101), (25, 3000000): (0x000D55, 0x000404),
}
# isa 10.5 table (frozen at A1): integer-ns bit times of the +2 % and -2 % judges
DEV_NS = {9600: (102124, 106293), 115200: (8510, 8858), 1000000: (980, 1021), 3000000: (326, 341)}
X_TX_PCT = {20: 0.0234375, 25: 0.029296875}
CFG_ADDR = {"SHIFT_CTL": 0x00, "T_CFG": 0x01, "NCO_PER_L": 0x02, "NCO_PER_H": 0x03, "NCO_H_L": 0x04,
            "NCO_H_H": 0x05, "NCO_CTL": 0x06, "BE_CTL": 0x08, "CRC_POLY": 0x09, "CRC_INIT": 0x0A,
            "CRC_XOROUT": 0x0B, "CRC_RESID": 0x0C, "BE_FMT": 0x0D, "PKT_CTL": 0x0E, "WRAP": 0x10, "VPIN_IN": 0x11,
            "VPIN_OD": 0x12, "BE_PINS": 0x13, "PKT_CFG": 0x14, "CORE_OPT": 0x15}


def nco_selfcheck():
    out = []
    for (clk, baud), (per, _) in NCO.items():
        want = round(256 * (1e9 / clk) / baud)
        if per != want:
            out.append(f"NCO_PER at clk {clk} baud {baud}: table 0x{per:06X}, round(256 f/baud) = 0x{want:06X}")
    return out


def p_bits(parity):
    return 0 if parity == "none" else 1


def frame_bits(n, parity, stop):
    return 1 + n + p_bits(parity) + stop


def fmt_name(n, parity, stop):
    return f"{n}{dict(none='N', odd='O', even='E')[parity]}{stop}"


RATE_TAG = {9600: "9k6", 115200: "115k2", 1000000: "1M", 3000000: "3M"}


def chars9(n):
    if n == 9:
        return [0x155, 0x0AA, 0x000, 0x1FF, 0x155, 0x0AA, 0x000, 0x1FF, 0x00F]
    m = (1 << n) - 1
    return [v & m for v in (0x55, 0xAA, 0x00, 0xFF, 0x55, 0xAA, 0x00, 0xFF, 0x0F)]


def pattern(n, k):
    base = [0x155, 0x0AA, 0x000, 0x1FF] if n == 9 else [v & ((1 << n) - 1) for v in (0x55, 0xAA, 0x00, 0xFF)]
    return [base[i % 4] for i in range(k)]


# W9-Q28R W-04d (9E1): 0x001, 0x101, 0x0FE, 0x1FE, 0x0AB, 0x154 have data bit 8 != the even parity bit (both
# directions of the edge into the parity bit); 0x155, 0x0AA, 0x00F have them equal (chars9's own)
D8P_CHARS = [0x001, 0x101, 0x0FE, 0x1FE, 0x0AB, 0x154, 0x155, 0x0AA, 0x00F]


def q_tx(n, one_per_word=False):
    return 1 if one_per_word else hw.uart_tx_q(n)


def pack(chars, n, q):
    """TX FIFO words through the driver (fw/host/words.py): q = 1 one character per word, q = 2 pairs (an even
    count: the odd tail goes alone, see tx_plan)."""
    if q == 1:
        return [hw.uart_tx_one(c, n) for c in chars]
    pairs, tail = hw.uart_tx_pack(chars, n)
    if tail is not None:
        raise ValueError("pack: odd character count for q = 2 (the tail goes alone with Y[2])")
    return pairs


def link_load(baud, b, q, clk_ns, depth=FIFO_DEPTH):
    """isa 10.7.1/10.7.3 (frozen at A1): U = (baud/b) (8 D (c + 2n) + G) / (q n f_clk), D = 8, c = 2, G = 12."""
    return (baud / b) * (8 * 8 * (2 + 2 * depth) + 12) / (q * depth * (1e9 / clk_ns))


def rate_class(baud, n, parity, stop, clk, direction):
    q = q_tx(n) if direction == "tx" else 1
    u = link_load(baud, frame_bits(n, parity, stop), q, clk)
    return ("sustained" if u <= 0.9 else "burst"), u


def decoder_baud(baud, sign):
    """The integer baudrate sigrok runs at for the isa 10.5 judge of this sign: round(1e9 / bit ns), moved one
    step outward while the 7c rule (2.00 % <= |delta| <= 2.25 %, delta = T_nominal / bit - 1) does not hold for
    it (9600 at -2 %: 1e9/106293 rounds to 9408, exactly -2.0000 %, which floating point puts just inside)."""
    ns = DEV_NS[baud][0 if sign > 0 else 1]
    b = round(1e9 / ns)
    for _ in range(100):
        d = ((1e9 / baud) / (1e9 / b) - 1) * 100 * sign
        if 2.0 <= d <= 2.25:
            return b
        b += sign
    raise ValueError(f"no integer decoder baud for {baud} sign {sign}")


# ------------------------------------------------------------------------------------------- cases

@dataclass
class Case:
    cid: str                          # matrix row (W-01 ...)
    run: str                          # unique run name
    direction: str                    # tx | rx
    n: int
    parity: str
    stop: int
    baud: int
    clk: int
    chars: list = field(default_factory=list)       # tx: characters in order
    tx_mode: str = ""                 # w01 | stream | burst
    seg_kind: str = ""                # tx: continuous | sustained | burst | "" (none declared)
    nco_per: int = 0                  # W-02c: the host code instead of the table's
    rx: dict = field(default_factory=dict)          # receive plan
    n8: bool = False                  # N8 applies (W-03, W-08)
    n1: bool = False                  # N1 applies (W-02, W-02c)
    ov: bool = False                  # W-07: OVERRUN = 1 expected
    feed: str = "link"                # tx stream: link (hostops schedule, W-03) | frame_clock (W-02, W-02c)
    expect_fail: frozenset = frozenset()            # judges that must be red (W-02c red codes)
    mut: dict = field(default_factory=dict)         # configuration mutants (mutants_uart.py)
    note: str = ""

    @property
    def fmt(self):
        return fmt_name(self.n, self.parity, self.stop)


def _tag(n, parity, stop, baud, clk):
    return f"{fmt_name(n, parity, stop)}.{RATE_TAG[baud]}.p{clk}"


def stream_count(n, parity, stop, baud, q):
    """Characters for a continuous segment of m*N >= 1024*N_3M cycles (isa 10.4.3, ruling N1-2): 1024*baud/3e6
    bit times, plus 2 frames; at least 8; even for q = 2."""
    b = frame_bits(n, parity, stop)
    k = max(8, math.ceil(1024 * baud / 3e6 / b) + 2)
    return k + (k % 2 if q == 2 else 0)


def all_cases():
    cases = []
    # W-01 transmit covering array
    for i, r in enumerate(ca.w01_rows()):
        n, par, st, baud, clk = r["data_bits"], r["parity"], r["stop_bits"], r["baud"], r["clk_ns"]
        cases.append(Case("W-01", f"W-01.r{i:02d}.{_tag(n, par, st, baud, clk)}", "tx", n, par, st, baud, clk,
                          chars=chars9(n), tx_mode="w01"))
    # W-02 transmit bit period (continuous phase)
    w02 = [(8, "none", 1, b, c) for b in (9600, 115200, 1000000, 3000000) for c in (20, 25)]
    w02 += [(5, "none", 1, 3000000, 25), (9, "even", 1, 3000000, 20), (9, "even", 1, 3000000, 25)]
    for n, par, st, baud, clk in w02:
        k = stream_count(n, par, st, baud, q_tx(n))
        cases.append(Case("W-02", f"W-02.{_tag(n, par, st, baud, clk)}", "tx", n, par, st, baud, clk,
                          chars=pattern(n, k), tx_mode="stream", seg_kind="continuous", n1=True, feed="frame_clock"))
    # W-02c the N1 calibration codes (isa:8822-8828), 3 Mbaud 8N1, firmware unchanged
    for clk, codes in ((20, ((0x10AB, 0), (0x10AA, 0), (0x10AD, 1), (0x10A8, 1))),
                       (25, ((0x0D55, 0), (0x0D56, 0), (0x0D53, 1), (0x0D58, 1)))):
        for code, red in codes:
            k = stream_count(8, "none", 1, 3000000, 2)
            cases.append(Case("W-02c", f"W-02c.8N1.3M.p{clk}.0x{code:04X}", "tx", 8, "none", 1, 3000000, clk,
                              chars=pattern(8, k), tx_mode="stream", seg_kind="continuous", n1=True, nco_per=code,
                              feed="frame_clock",
                              expect_fail=frozenset({"n1"}) if red else frozenset(),
                              note="red code (>= x_tx + 1 LSB): N1 must be red" if red else "green code"))
    # W-03 transmit burst / sustained at 3 Mbaud
    fmts = [(5, "none", 1), (7, "none", 1), (8, "none", 1), (8, "even", 1), (9, "even", 1), (9, "even", 2)]
    for n, par, st in fmts:
        for clk in (20, 25):
            cls, u = rate_class(3000000, n, par, st, clk, "tx")
            q = q_tx(n)
            if cls == "sustained":
                c = Case("W-03", f"W-03.{_tag(n, par, st, 3000000, clk)}", "tx", n, par, st, 3000000, clk,
                         chars=pattern(n, 80), tx_mode="stream", seg_kind="sustained", n8=True,
                         note=f"U = {u * 100:.1f} % <= 90 %: sustained")
            else:
                c = Case("W-03", f"W-03.{_tag(n, par, st, 3000000, clk)}", "tx", n, par, st, 3000000, clk,
                         chars=pattern(n, FIFO_DEPTH * q), tx_mode="burst", seg_kind="burst", n8=True,
                         note=f"U = {u * 100:.1f} % > 90 %: burst only (isa 10.7.3); the prefilled FIFO is judged")
            cases.append(c)
    # W-03b transmit after an idle line (ruling Q14): the TX FIFO left empty, the line idle >= 4 bits, twice
    for baud in (3000000, 115200):
        for clk in (20, 25):
            cases.append(Case("W-03b", f"W-03b.{_tag(8, 'none', 1, baud, clk)}", "tx", 8, "none", 1, baud, clk,
                              chars=pattern(8, 12), tx_mode="idle_gaps",
                              note=f"three bursts of 4 characters; the line idles {IDLE_GAP_BITS} bits before bursts 2, 3"))
    # W-04 receive covering array: +2 % and -2 % segments of the nine characters each
    for i, r in enumerate(ca.w01_rows()):
        n, par, st, baud, clk = r["data_bits"], r["parity"], r["stop_bits"], r["baud"], r["clk_ns"]
        cases.append(Case("W-04", f"W-04.r{i:02d}.{_tag(n, par, st, baud, clk)}", "rx", n, par, st, baud, clk,
                          rx={"source": "cocotb", "segments": [("+", chars9(n)), ("-", chars9(n))],
                              "pops": "per_frame", "phase_ns": 0}))
    # W-05 receive start phase at 3 Mbaud, 9E1; each segment 16 frames back to back (ruling Q8: at 50 MHz the r = 5
    # mutant drifts 0.4 cycle per frame, 9 frames stayed inside the 3.45-cycle margin)
    for clk in (20, 25):
        for q4 in range(4):
            ph = int(q4 * clk / 4 + 0.5)
            w05 = chars9(9) + chars9(9)[:7]          # ruling Q8: 16 back-to-back frames per segment
            cases.append(Case("W-05", f"W-05.9E1.3M.p{clk}.ph{q4}of4", "rx", 9, "even", 1, 3000000, clk,
                              rx={"source": "cocotb", "segments": [("+", w05), ("-", w05)],
                                  "pops": "per_frame", "phase_ns": ph},
                              note=f"stimulus shifted by {ph} ns ({q4}/4 cycle, whole ns)"))
    # W-06 receive error frames
    for i, r in enumerate(ca.w06_rows()):
        baud, par, clk = r["baud"], r["parity"], r["clk_ns"]
        cases.append(Case("W-06", f"W-06.r{i}.{_tag(8, par, 1, baud, clk)}", "rx", 8, par, 1, baud, clk,
                          rx={"source": "author", "segments": [("+", None), ("-", None)], "pops": "per_frame",
                              "phase_ns": 0}))
    # W-06b receive: a glitch of about 0.3 bit on the idle line, then a good frame (ruling Q14)
    for baud in (9600, 115200, 3000000):
        for clk in (20, 25):
            cases.append(Case("W-06b", f"W-06b.{_tag(8, 'none', 1, baud, clk)}", "rx", 8, "none", 1, baud, clk,
                              rx={"source": "glitch", "segments": [("+", None), ("-", None)], "pops": "per_frame",
                                  "phase_ns": 0},
                              note=f"per segment: glitch round(0.3 T) ns, {W06B_IDLE_BITS} idle bits, one good frame; "
                                   f"expected RX words: the good frames only"))
    # W-07 receive overrun, host not reading
    for baud in (115200, 3000000):
        for clk in (20, 25):
            cases.append(Case("W-07", f"W-07.{_tag(8, 'none', 1, baud, clk)}", "rx", 8, "none", 1, baud, clk,
                              rx={"source": "cocotb", "segments": [("+", pattern(8, 12)), ("-", pattern(8, 4))],
                                  "pops": "w07", "phase_ns": 0}, ov=True,
                              note="frames 9-12 dropped (RX FIFO full, NOSTALL): expected words = frames 1-8, 13-16"))
    # W-08 receive burst / sustained at 3 Mbaud
    for n, par, st in fmts:
        for clk in (20, 25):
            cls, u = rate_class(3000000, n, par, st, clk, "rx")
            k = 72 if cls == "sustained" else FIFO_DEPTH
            cases.append(Case("W-08", f"W-08.{_tag(n, par, st, 3000000, clk)}", "rx", n, par, st, 3000000, clk,
                              rx={"source": "cocotb", "segments": [("+", pattern(n, k))], "pops": "link",
                                  "phase_ns": 0, "kind": cls}, n8=True,
                              note=f"U = {u * 100:.1f} % {'<=' if cls == 'sustained' else '>'} 90 %: {cls}"
                                   + ("" if cls == "sustained" else " only (isa 10.7.3): fifo_depth frames")))
    # W9-Q28R (2026-12-17; docs/plans/w9/q28r/STATUS.txt), G-C rows added (the list rules allow additions only). The
    # run names start with a cid of the G-C key grammar (docs/plans/w7-a2/gc/burstset.py DIRECTION); the cases carry
    # their own cid (W-04d, W-06x), so the W3 matrix rows W-04 and W-06 and their tests stay as they were.
    # W-04d: receive 9E1 with frames whose data bit 8 differs from the parity bit (D8P_CHARS), where the frozen list
    # had none in the -2 % segment: 3 Mbaud at 50 MHz, 1 Mbaud at both clocks (3 Mbaud at 40 MHz: W-04.r19.9O2.3M.p25)
    for baud, clk in ((3000000, 20), (1000000, 20), (1000000, 25)):
        cases.append(Case("W-04d", f"W-04.{_tag(9, 'even', 1, baud, clk)}.d8p", "rx", 9, "even", 1, baud, clk,
                          rx={"source": "cocotb", "segments": [("+", list(D8P_CHARS)), ("-", list(D8P_CHARS))],
                              "pops": "per_frame", "phase_ns": 0},
                          note="6 of 9 characters with data bit 8 != parity bit (the parity engine's sample S_k - 2)"))
    # W-06x: the EX2 calibration pair on the RTL (docs/plans/w7-z/Q-DRAFTS.md QD10 (a)); ex2cal_segments
    for which in ("in", "out"):
        cases.append(Case("W-06x", f"W-06.{_tag(8, 'none', 1, 9600, 20)}.ex2{which}", "rx", 8, "none", 1, 9600, 20,
                          rx={"source": "ex2cal", "ex2": which, "segments": [("-", None)], "pops": "per_frame",
                              "phase_ns": 0},
                          note="EX2 must cover the short low (break_min - 1 samples)" if which == "in" else
                               "just outside EX2: a break of one whole frame (>= break_min), judged as usual"))
    return cases


# ------------------------------------------------------------------------------------------- firmware

def assemble(fw, out_dir, name):
    """pasm --tw 8 --prog-depth 256 --r 0.8 (the count row's options) -> build dict."""
    d = pathlib.Path(out_dir) / "build" / name
    d.mkdir(parents=True, exist_ok=True)
    src = d / f"{name}.s"
    src.write_text(pathlib.Path(fw).read_text())
    r = subprocess.run([pm.pasm(), "--tw", "8", "--prog-depth", "256", "--r", "0.8", src.name], cwd=d,
                       capture_output=True, text=True)
    (d / "pasm.out").write_text(r.stdout + r.stderr)
    if r.returncode != 0:
        raise RuntimeError(f"pasm {fw} failed:\n{r.stdout}{r.stderr}")
    count = json.loads(r.stdout.strip().splitlines()[-1])
    words = [l for l in (d / f"{name}.hex").read_text().splitlines() if l.strip() and not l.startswith("#")]
    recs, ws, we = [], None, None
    for line in (d / f"{name}.cfg").read_text().splitlines():
        f = line.split()
        if not f:
            continue
        if f[0] == "config" and len(f) == 4:
            recs.append((f[1], int(f[2], 16), int(f[3], 16)))
        elif f[0] == "wrap_target":
            ws = int(f[1], 16)
        elif f[0] == "wrap":
            we = int(f[1], 16)
        else:
            raise ValueError(f"{fw}: .cfg record not handled: {line!r}")
    return {"fw": str(fw), "dir": d, "hex": d / f"{name}.hex", "n": len(words), "recs": recs, "wrap": (ws, we),
            "count": count, "warnings": [l for l in r.stderr.splitlines() if l.strip()]}


def host_config(case, build):
    """[(name, addr, value)] in write order, and (Y, TR)."""
    per, h = NCO[(case.clk, case.baud)]
    if case.nco_per:
        per = case.nco_per
    if case.mut.get("nco_h_half"):
        h = per // 2                                   # W-05 mutant: H = N/2 (isa:9031)
    odd = case.parity == "odd"
    if case.direction == "tx":
        shift = 0x0010 | (0x0100 if case.mut.get("osr_msb") else 0)
        xor = int(odd) ^ int(bool(case.mut.get("crc_xorout_swap")) and case.parity != "none")
        doc = [("SHIFT_CTL", shift), ("BE_PINS", 0x0000), ("BE_CTL", 0x0011), ("BE_FMT", 0x0020), ("CRC_POLY", 0x0001),
               ("CRC_INIT", 0x0000), ("CRC_XOROUT", xor)]
        one = case.n == 9 or bool(case.mut.get("tx_q1"))
        y = hw.uart_tx_y(case.parity, case.stop, one)
        tr = case.n
    else:
        shift = 0x0000 if case.mut.get("nostall0") else 0x1000
        resid = int(odd) ^ int(bool(case.mut.get("crc_resid_swap")) and case.parity != "none")
        doc = [("VPIN_IN", 0x0330), ("SHIFT_CTL", shift), ("BE_PINS", 0x0008),
               ("BE_CTL", 0x0002 if case.parity == "none" else 0x0012), ("BE_FMT", 0x0020), ("CRC_POLY", 0x0001),
               ("CRC_INIT", 0x0000), ("CRC_RESID", resid)]
        y = shift
        tr = case.n + p_bits(case.parity)
    doc += [("NCO_PER_L", per & 0xFFFF), ("NCO_PER_H", per >> 16), ("NCO_H_L", h & 0xFFFF), ("NCO_H_H", h >> 16),
            ("NCO_CTL", 0x0000)]
    ws, we = build["wrap"]
    if ws is not None or we is not None:
        doc.append(("WRAP", ((we if we is not None else 255) << 8) | (ws or 0)))
    order, val = [], {}
    for name, addr, v in build["recs"]:
        if addr not in val:
            order.append((addr, name))
        val[addr] = v
    for name, v in doc:
        a = CFG_ADDR[name]
        if a not in val:
            order.append((a, name))
        val[a] = v
    return [(name, a, val[a]) for a, name in order], y, tr


def ex2_chip(case, build=None):
    """The chip configuration of EX2's selection predicate (ex2.select): with build, the NCO_PER and NCO_H that
    host_config writes for this run (a configuration mutant is evaluated with its own values); without, the NCO
    table (the stimulus is placed with these, so a mutant never moves it)."""
    if build is None:
        per, h = NCO[(case.clk, case.baud)]
    else:
        v = {a: x for _, a, x in host_config(case, build)[0]}
        per = (v[CFG_ADDR["NCO_PER_H"]] << 16) | v[CFG_ADDR["NCO_PER_L"]]
        h = (v[CFG_ADDR["NCO_H_H"]] << 16) | v[CFG_ADDR["NCO_H_L"]]
    return {"clk_ns": case.clk, "nco_per": per, "nco_h": h, "data_bits": case.n, "parity": case.parity}


def w06_short_low_ns(case, T):
    """The W-06 short low's low run at bit time T (ns): uartstim's default (1 + n + p) T + floor(3 T / 4) where EX2's
    predicate selects it (lower < D < break_min, ex2.window with the NCO table and the options of the segment's sigrok
    call, n9.uart_options(1e9 / T, n, parity); the judge view's 1 ns VCD: samples = ns), else the middle of that
    window, (lower + break_min) // 2. In W-06 that moves the +2 % segments of r6-r8 only (review F2: they ended
    4-38 ns after the firmware's stop sample)."""
    default = (1 + case.n + p_bits(case.parity)) * T + (3 * T) // 4
    lo, hi = ex2.window(ex2_chip(case), n9.uart_options(1e9 / T, case.n, case.parity))
    if lo < default < hi:
        return default
    if hi - lo < 2:
        raise ValueError(f"{case.run}: no whole ns strictly inside EX2's window ({lo}, {hi}) at T = {T} ns")
    return (lo + hi) // 2


# ------------------------------------------------------------------------------------------- model counts

class Counter:
    """FIFO count of core 0 at a cycle, from a model run of the base script plus OP lines, cut before the cycle
    (hostops.ModelCounter's method, with arbitrary OP lines)."""

    def __init__(self, base_lines, pads, out_dir, tag, base_dir):
        self.base_lines, self.pads, self.out_dir, self.tag, self.calls = list(base_lines), list(pads), out_dir, tag, 0
        self.base_dir = base_dir

    def __call__(self, cycle, fifo, op_lines):
        self.calls += 1
        s = pm.Script(hostops._with_run(self.base_lines, cycle) + list(op_lines), self.base_dir)
        s.extra = list(self.pads)
        run = pm.run_modelrun(hostops._truncate(s, cycle), self.out_dir, f"{self.tag}.{self.calls:03d}")
        if run.rc != 0:
            raise RuntimeError(f"count run to cycle {cycle} failed: {run.stderr.strip()[:300]}")
        return int(run.export.get(f"core{CORE}.{fifo}.COUNT", "0x0"), 16)


def wait_until(counter, fifo, pred, guess, deadline, op_lines):
    """The host polls the count: a cycle >= guess at which pred(count) holds (the first one after guess when the
    count only falls, as it does with no host push in between), or None if it does not hold at the deadline."""
    if guess >= deadline:
        guess = deadline
    if pred(counter(guess, fifo, op_lines)):
        return guess
    if not pred(counter(deadline, fifo, op_lines)):
        return None
    lo, hi = guess, deadline                       # pred(lo) false, pred(hi) true
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if pred(counter(mid, fifo, op_lines)):
            hi = mid
        else:
            lo = mid
    return hi


def link_frames(counter, t0, deadline, tx_words=None, rx_until=None):
    """Back-to-back host frames from cycle t0 (hostops.schedule per frame; isa 10.7.1). tx: push tx_words in order
    until all are in; rx: pop until rx_until (a cycle) is passed. -> (op lines, frame log)."""
    lines, log, queue = [], [], list(tx_words or [])
    t = t0
    while t < deadline:
        if tx_words is not None and not queue:
            break
        if rx_until is not None and t > rx_until:
            break
        f = {"t0": t, "n": FIFO_DEPTH, "tt": CORE if tx_words is not None else None,
             "rr": CORE if rx_until is not None else None, "words": queue[:FIFO_DEPTH]}
        ops, lg = hostops.schedule([f], lambda c, core, fifo, o: counter(c, fifo, lines + hostops.op_lines(o)))
        lines += hostops.op_lines(ops)
        log += lg
        queue = queue[lg[0]["eff_tx"]:]
        t = hostops.frame_slots(t, FIFO_DEPTH)["next"]
    return lines, log, queue


# ------------------------------------------------------------------------------------------- scripts

def _setup(case, build, prefill, hexname):
    lines = [f"# {case.run} ({case.cid}): {case.direction} {case.fmt} {case.baud} baud, clk {case.clk} ns"
             + (f"; mutant {case.mut}" if case.mut else ""), f"period {case.clk}", f"load 256 {CORE} {hexname}"]
    c = 256 + build["n"] + 1
    recs, y, tr = host_config(case, build)
    for name, a, v in recs:
        lines.append(f"op {c} wcfg {CORE} 0x{a:02X} 0x{v:04X}    # {name}")
        c += 1
    if case.direction == "tx":
        lines.append(f"op {c} wcfg 3 0x01 0x{OSEL_UO_B_TX:04X}    # OSEL_UO_B: uo_out[4] <- core 0 vp0 (TXD)")
        c += 1
    lines.append(f"op {c} wreg {CORE} 1 0x{y:04X}    # Y")
    lines.append(f"op {c + 1} wreg {CORE} 2 0x{tr:04X}    # TR")
    c += 2
    for w in prefill:
        lines.append(f"op {c} push {CORE} 0x{w:04X}    # prefill")
        c += 1
    lines.append(f"op {c} start {CORE}")
    return lines, c, y


def tx_plan(case, build, work):
    """-> (script lines incl. run, meta). work: scratch directory for the count runs."""
    q = q_tx(case.n, case.mut.get("tx_q1"))
    per, h = NCO[(case.clk, case.baud)]
    per = case.nco_per or per
    N, H = per / 256, h / 256
    bN = frame_bits(case.n, case.parity, case.stop) * N
    chars = list(case.chars)
    meta = {"q": q, "host": []}
    if case.tx_mode == "w01" and q == 2:
        words, tail = hw.uart_tx_pack(chars, case.n)          # 4 pair words and the odd tail (9 characters)
        tail = hw.uart_tx_one(tail, case.n)
        base, start, y = _setup(case, build, words, build["hex"].name)
        base.append("pad 0 ui_in_3 1")
        cnt = Counter(base, [], work, "count", build["dir"])
        deadline = start + math.ceil(H + 14 * bN)
        ops = []
        c1 = wait_until(cnt, "TXF", lambda k: k == 0, start + math.ceil(H + 6.5 * bN) + 4, deadline, ops)
        if c1 is None:
            meta["host"].append(f"TX FIFO not empty by cycle {deadline}: Y[2] not set, tail not pushed")
        else:
            ops += [f"op {c1} wreg {CORE} 1 0x{y | hw.UART_Y_ONE:04X}    # Y[2] = 1 (TX FIFO empty)",
                    f"op {c1 + 1} push {CORE} 0x{tail:04X}    # the last character alone"]
            meta["host"].append(f"cycle {c1}: TX FIFO empty -> Y[2] = 1, tail pushed at {c1 + 1}")
            c2 = wait_until(cnt, "TXF", lambda k: k == 0, max(c1 + 2, start + math.ceil(H + 8.5 * bN) + 4),
                            deadline, ops)
            if c2 is None:
                meta["host"].append(f"TX FIFO not empty again by cycle {deadline}: Y[2] not cleared")
            else:
                ops.append(f"op {c2} wreg {CORE} 1 0x{y:04X}    # Y[2] = 0 (TX FIFO empty again)")
                meta["host"].append(f"cycle {c2}: TX FIFO empty again -> Y[2] = 0")
        meta["count_runs"] = cnt.calls
        end = start + math.ceil(H + 15 * bN) + 200
    elif case.tx_mode == "w01":                       # q = 1 (n = 9): 8 words prefilled, the ninth when there is room
        words = pack(chars, case.n, 1)
        base, start, y = _setup(case, build, words[:8], build["hex"].name)
        base.append("pad 0 ui_in_3 1")
        cnt = Counter(base, [], work, "count", build["dir"])
        deadline = start + math.ceil(H + 14 * bN)
        c1 = wait_until(cnt, "TXF", lambda k: k < FIFO_DEPTH, start + math.ceil(H + 1.5 * bN) + 4, deadline, [])
        ops = []
        if c1 is None:
            meta["host"].append(f"TX FIFO still full at cycle {deadline}: the ninth word not pushed")
        else:
            ops.append(f"op {c1} push {CORE} 0x{words[8]:04X}    # ninth character (room in the TX FIFO)")
            meta["host"].append(f"cycle {c1}: room in the TX FIFO -> ninth word pushed")
        meta["count_runs"] = cnt.calls
        end = start + math.ceil(H + 15 * bN) + 200
    elif case.tx_mode == "idle_gaps":                # W-03b (ruling Q14)
        words = pack(chars, case.n, q)
        bursts = [words[i:i + 2] for i in range(0, len(words), 2)]
        base, start, y = _setup(case, build, bursts[0], build["hex"].name)
        base.append("pad 0 ui_in_3 1")
        cnt = Counter(base, [], work, "count", build["dir"])
        ops, t = [], start + 1
        fb = frame_bits(case.n, case.parity, case.stop)
        for k, (burst, g) in enumerate(zip(bursts[1:], IDLE_GAP_BITS)):
            deadline = t + math.ceil(H + (2 * q * fb + 8) * N) + 400
            c1 = wait_until(cnt, "TXF", lambda x: x == 0, t, deadline, ops)
            if c1 is None:
                meta["host"].append(f"burst {k + 2}: TX FIFO not empty by cycle {deadline}: not pushed")
                break
            c2 = c1 + math.ceil((q * fb + g) * N) + 2
            for i, w in enumerate(burst):
                ops.append(f"op {c2 + i} push {CORE} 0x{w:04X}    # burst {k + 2} after an idle line")
            meta["host"].append(f"burst {k + 2}: TX FIFO empty at cycle {c1}; pushed at {c2} (the last {q} characters "
                                f"plus {g} idle bits later)")
            t = c2 + len(burst) + 1
        meta["count_runs"] = cnt.calls
        end = start + math.ceil(H + (len(chars) + 4) * bN) + 200
    else:
        words = pack(chars, case.n, q)
        pre = words[:FIFO_DEPTH]
        base, start, y = _setup(case, build, pre, build["hex"].name)
        base.append("pad 0 ui_in_3 1")
        ops = []
        end = start + math.ceil(H + (len(chars) + 4) * bN) + 200
        if case.tx_mode == "stream" and case.feed == "frame_clock" and len(words) > FIFO_DEPTH:
            # W-02, W-02c: the bench pushes word w + 8 two cycles after the start edge of character w*q (the
            # firmware pulls word w after the OUTB of that character's start bit, i.e. before its edge; isa 7.9 C5),
            # on the frame clock of the first start edge (probe run) and the configured NCO period
            pr = pm.run_modelrun(pm.Script(base + [f"run {start + math.ceil(H + 2 * bN) + 50}"], build["dir"]),
                                 work, "probe")
            t_first = None
            if pr.rc == 0:
                ch = pr.wave.changes(f"uo_out_{TX_PAD.split('_')[1]}")
                hi = ch[0][1] == 1
                for tt, v in ch[1:]:
                    if v == 1:
                        hi = True
                    elif hi:
                        t_first = tt
                        break
            if t_first is None:
                meta["host"].append("probe: no start edge on the TX line: no further words pushed")
            else:
                c0 = t_first / case.clk
                for w in range(len(words) - FIFO_DEPTH):
                    ops.append(f"op {math.ceil(c0 + w * q * bN) + 2} push {CORE} 0x{words[FIFO_DEPTH + w]:04X}")
                meta["host"].append(f"probe: first start edge at {t_first} ns; {len(ops)} words pushed on the "
                                    f"frame clock")
        elif case.tx_mode == "stream" and len(words) > FIFO_DEPTH:
            cnt = Counter(base, [], work, "count", build["dir"])
            ops, log, left = link_frames(cnt, start + 4, end, tx_words=words[FIFO_DEPTH:])
            meta["count_runs"] = cnt.calls
            meta["frames"] = len(log)
            meta["host"].append(f"{len(log)} host frames from cycle {start + 4}; words left unpushed: {len(left)}")
    if ops:
        # the run lasts until the last host OP plus what the FIFO can still hold (8 words of q characters) and
        # 2 frames; B7 run 2: with the q = 1 mutant the link pushed after the planned end (a script error)
        last = max(int(o.split()[1]) for o in ops)
        end = max(end, last + math.ceil((FIFO_DEPTH * q + 2) * bN) + 200)
    lines = base + ops + [f"run {end}"]
    meta.update({"start": start, "end": end, "N": N, "H": H})
    return lines, meta


# ------------------------------------------------------------------------------------------- receive stimulus

def _bit_ns(case, sign):
    return DEV_NS[case.baud][0 if sign == "+" else 1]


def cocotb_job(case):
    segs = []
    for k, (sign, values) in enumerate(case.rx["segments"]):
        T = _bit_ns(case, sign)
        pv, nb = uartstim.cocotb_values(values, case.n, case.parity)
        lead = 2 * T if k == 0 else (1600 * case.clk + 2 * T if case.rx["pops"] == "w07" else 4 * T)
        segs.append({"baud": uartstim.cocotb_baud(T), "bits": nb, "stop_bits": case.stop, "values": pv,
                     "lead_ns": lead, "tail_ns": 2 * T})
    return {"segments": segs}


def author_segments(case):
    """W-06: per segment (bit time T of its sign) the frames
    [parity error (parity rows only), good, frame error, good, break, good, short low, good]; an error frame is
    followed by an idle gap of 3 bits (the chip's frame-error path waits for the line, isa 7.9), good frames run
    back to back. The break is low for the whole frame plus BREAK_MARGIN_BITS = 4 bits ("一整帧加余量"): with the
    first version's 1 bit, the line was already high again when the frame-error path of the receive firmware
    (12 + 2 (13 - n - p) cycles, isa 10.6.6) reached its WAIT P1 at 3 Mbaud / 40 MHz, so the mutant without that
    WAIT survived there (B7 run 1). The short low's length: w06_short_low_ns (W4 EX2 pre-gate).
    -> [(sign, T, [(value, n, parity, stop, kind, gap_ns, margin_bits, low_ns)])], low_ns None except for the short low"""
    m = (1 << case.n) - 1
    out = []
    for sign, _ in case.rx["segments"]:
        T = _bit_ns(case, sign)
        fr = []
        if case.parity != "none":
            fr += [(0x55 & m, "parity_error", 0), (0xAA & m, "good", 0)]
        fr += [(0x55 & m, "frame_error", 3 * T), (0xAA & m, "good", 0), (0, "break", 3 * T), (0x55 & m, "good", 0),
               (0, "short_low", 3 * T), (0xAA & m, "good", 0)]
        out.append((sign, T, [(v, case.n, case.parity, case.stop, kind, gap, BREAK_MARGIN_BITS,
                               w06_short_low_ns(case, T) if kind == "short_low" else None) for v, kind, gap in fr]))
    return out


def glitch_segments(case):
    """W-06b (ruling Q14): per segment (bit time T of its sign) a glitch (uartstim kind glitch: a low pulse of
    round(0.3 T) ns) followed by W06B_IDLE_BITS idle bit times, then one good frame (0x55 in the first segment, 0xAA
    in the second). -> as author_segments."""
    m = (1 << case.n) - 1
    out = []
    for k, (sign, _) in enumerate(case.rx["segments"]):
        T = _bit_ns(case, sign)
        v = (0x55 if k % 2 == 0 else 0xAA) & m
        fr = [(0, "glitch", W06B_IDLE_BITS * T), (v, "good", 0)]
        out.append((sign, T, [(x, case.n, case.parity, case.stop, kind, gap, BREAK_MARGIN_BITS) for x, kind, gap in fr]))
    return out


def ex2cal_segments(case):
    """W9-Q28R W-06x, the EX2 calibration pair on the RTL (QD10 (a); test/judge-exemptions.yaml EX2 minimal_repro e1
    and not_affected): one segment (its sign, bit time T), frames good 0x55, X, good 0xAA, an idle gap of 3 bits after
    X (as W-06). X for ex2 'in': a short low of break_min_sample_count - 1 samples (sigrok's own integer rule for the
    segment's call, n9.uart_options(1e9 / T, n, parity); 1 sample = 1 ns): EX2 must select it. X for 'out': a break
    of one whole frame (author_frame kind break, margin 0 bits: 10 T at 8N1), the shortest break the author stimulus
    writes; at T = 106293 ns (-2 %, 9600) that is break_min + 4 samples: sigrok reports Break, EX2 does not apply and
    the frame is judged as usual (FE + BRK). Only the -2 % segment: at +2 % (T = 102124 ns) break_min - 1 = 1021241 ns
    is longer than the frame (1021240 ns), which author_frame refuses for a short low. -> as author_segments."""
    m = (1 << case.n) - 1
    out = []
    for sign, _ in case.rx["segments"]:
        T = _bit_ns(case, sign)
        bmin = n9.pd_break_min(n9.uart_options(1e9 / T, case.n, case.parity))
        if case.rx["ex2"] == "in":
            x = (0, case.n, case.parity, case.stop, "short_low", 3 * T, BREAK_MARGIN_BITS, bmin - 1)
        elif case.rx["ex2"] == "out":
            x = (0, case.n, case.parity, case.stop, "break", 3 * T, 0, None)
        else:
            raise ValueError(f"{case.run}: rx ex2 {case.rx['ex2']!r}: want 'in' or 'out'")
        out.append((sign, T, [(0x55 & m, case.n, case.parity, case.stop, "good", 0, BREAK_MARGIN_BITS, None), x,
                              (0xAA & m, case.n, case.parity, case.stop, "good", 0, BREAK_MARGIN_BITS, None)]))
    return out


def stimulus(case, cache_dir, work):
    """-> dict: line (absolute change list on the RX pad), segments [{start_ns, end_ns, sign, bit_ns}], frames
    (C7 list with "kind"), source, cache key. cocotb runs in the image only (cocotb_job.py); cached by job."""
    off = STIM_OFFSET_NS + case.rx.get("phase_ns", 0)
    pathlib.Path(work).mkdir(parents=True, exist_ok=True)
    glitches = []
    if case.rx["source"] == "cocotb":
        job = cocotb_job(case)
        key = hashlib.sha256(json.dumps(job, sort_keys=True).encode()).hexdigest()[:16]
        cpath = pathlib.Path(cache_dir) / f"uart_{key}.json"
        if cpath.exists():
            res = json.loads(cpath.read_text())
        else:
            import cocotb_job as cj
            res = cj.run("uart_cocotb", job, pathlib.Path(work) / f"cocotb_{key}")
            cpath.parent.mkdir(parents=True, exist_ok=True)
            cpath.write_text(json.dumps(res))
        vpath = pathlib.Path(work) / "stim_line.vcd"
        vpath.write_text(res["vcd"])
        line, _ = uartstim.line_from_vcd(vpath, "uart_line")
        segs = []
        for (sign, values), s in zip(case.rx["segments"], res["segments"]):
            segs.append({"start_ns": s["start_ns"] + off, "end_ns": s["end_ns"] + off, "sign": sign,
                         "bit_ns": _bit_ns(case, sign), "sent": list(values)})
        kinds = None
    else:
        key = case.rx["source"]
        lines, segs, kinds = [], [], []
        t = 0
        segments = {"glitch": glitch_segments, "ex2cal": ex2cal_segments}.get(case.rx["source"], author_segments)(case)
        for sign, T, frames in segments:
            lead = 2 * T if not segs else 4 * T
            ch, starts = uartstim.stream(frames, T, t0=t, idle_before_ns=lead)
            total = sum(uartstim.author_frame(v, n, p, s, T, kd, *x)[1] + g for v, n, p, s, kd, g, *x in frames)
            end = t + lead + total + 2 * T
            segs.append({"start_ns": starts[0] + off, "end_ns": end + off, "sign": sign, "bit_ns": T,
                         "sent": [v for v, n, p, s, kd, *_ in frames if kd != "glitch"]})
            for f, st in zip(frames, starts):
                if f[4] == "glitch":
                    glitches.append(st + off)
                else:
                    kinds.append(f[4])
            lines.append(ch[1:])
            t = end
        line = uartstim.merge(*lines)
    absline = [(0, 1)] + [(t + off, v) for t, v in line[1:]]
    frames = []
    for s in segs:
        frames += uartstim.c7_frames(absline, case.n, case.parity, s["bit_ns"], s["start_ns"], s["end_ns"])
    if kinds is None:
        kinds = ["good"] * len(frames)
    if len(kinds) != len(frames):
        raise RuntimeError(f"{case.run}: the stimulus holds {len(frames)} frames as a receiver finds them, "
                           f"{len(kinds)} were written")
    for f, kd in zip(frames, kinds):
        f["kind"] = kd
    return {"line": absline, "segments": segs, "frames": frames, "key": key, "glitches": glitches}


def rx_plan(case, build, stim, work):
    base, start, y = _setup(case, build, [], build["hex"].name)
    pads = uartstim.pad_events(stim["line"], "ui_in_3")
    if pads[0][0] != 0:
        raise RuntimeError("stimulus must start at 0")
    if start * case.clk >= STIM_OFFSET_NS:
        raise RuntimeError(f"{case.run}: START at cycle {start} is after the stimulus offset")
    clk = case.clk
    last = stim["segments"][-1]["end_ns"]
    end = math.ceil(last / clk) + 400
    meta = {"start": start, "host": []}
    ops = []
    np_ = p_bits(case.parity)
    if case.rx["pops"] == "per_frame":
        for f in stim["frames"]:
            T = next(s["bit_ns"] for s in stim["segments"] if s["start_ns"] <= f["start_ns"] < s["end_ns"])
            t_stop = f["start_ns"] + (1 + case.n + np_ + 0.5) * T
            c = math.ceil(t_stop / clk) + 2 + max(math.ceil(T / clk), 64)
            ops.append(f"op {c} pop {CORE}")
        end = max(end, int(ops[-1].split()[1]) + 50) if ops else end
        meta["host"].append(f"{len(ops)} pops, one per stimulus frame")
    elif case.rx["pops"] == "w07":
        seg1 = stim["segments"][0]
        last12 = [f for f in stim["frames"] if f["start_ns"] < seg1["end_ns"]][-1]
        t_after = last12["start_ns"] + (1 + case.n + np_ + 2.5) * seg1["bit_ns"]
        t0 = math.ceil(t_after / clk) + 64
        if (t0 + hostops.frame_slots(t0, FIFO_DEPTH)["period"]) * clk >= stim["segments"][1]["start_ns"]:
            raise RuntimeError(f"{case.run}: the pop frame overlaps the second segment")
        cnt = Counter(base, pads, work, "count", build["dir"])
        ops, log, _ = link_frames(cnt, t0, t0 + 1, rx_until=t0)
        meta["count_runs"] = cnt.calls
        meta["host"].append(f"one host frame at cycle {t0}: rx_avail {log[0]['rx_avail']}, pops {log[0]['eff_rx']}")
    elif case.rx["pops"] == "link":
        f0 = stim["frames"][0]
        T = stim["segments"][0]["bit_ns"]
        t0 = math.ceil((f0["start_ns"] + (1 + case.n + np_ + 0.5) * T) / clk)
        until = math.ceil(stim["segments"][-1]["end_ns"] / clk) + 2 * hostops.frame_slots(0, FIFO_DEPTH)["period"]
        cnt = Counter(base, pads, work, "count", build["dir"])
        ops, log, _ = link_frames(cnt, t0, until + 1, rx_until=until)
        end = max(end, until + 2 * hostops.frame_slots(0, FIFO_DEPTH)["period"])
        meta["count_runs"] = cnt.calls
        meta["frames"] = len(log)
        meta["host"].append(f"{len(log)} host frames from cycle {t0}: pops {sum(x['eff_rx'] for x in log)}")
    lines = base + ops + [f"run {end}"]
    meta["end"] = end
    return lines, pads, meta

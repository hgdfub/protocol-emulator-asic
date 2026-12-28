"""SPI master cases W-09 and W-10 of the WP8b matrix on the reference model (W3 WP8b step B8): the case list, the
host configuration of fw/spi, the host pushes and the bench (sub-plan docs/plans/2026-11-15-w3-wp8b-subplan.md
section 3 rows W-09, W-10, section 2 rows R3, R4; judged by run_spi.py).

Chip set-up (core 0; fw/spi/spi_master.s = count draft C7):
  - pins (C7 header, tape.md scenario D2): SCK = vp0 on uio[3], MOSI = vp1 on uio[1], CS_n = vp3 on uio[0], MISO =
    uio[2] read by vp2; chip OSEL_UIO_A (0x03) = 0x1024 ([15:12] = 1 core 0 vp0, [11:8] = 0, [7:4] = 2 vp1,
    [3:0] = 4 vp3); VPIN_IN = 0x5768 (INSEL0 = 8 uio_in[3], INSEL1 = 6, INSEL2 = 7 uio_in[2], INSEL3 = 5).
  - host configuration (write-config OPs before START, after the firmware's own .config records, which they
    override): SHIFT_CTL 0x0388 / 0x0088 (8 bits, MSB / LSB first), 0x0300 / 0x0000 (16 bits); NCO_PER = 256 P
    (P = 4 in W-09: SCK = clk/8; 4.5 or 8 in W-10), NCO_H = NCO_PER - 0x300 (H = P - 3), NCO_CTL 0; T_CFG 0 (k_T = 0)
    and TR = 8 (every CS DELAY 8 cycles: a bench choice, CS timing is not a G-C item, isa 10.8.2 note);
    WRAP from the .wrap records.
  - TX FIFO per transfer (C7 header): H0 = [0] CPHA, [1] CPOL, [2] KEEP; H1 = N; then N data words. Each run makes
    two transfers of the same four words, first with KEEP, then without (sub-plan W-09 "先一次 KEEP，再一次不
    KEEP"): 12 TX words. 8 bits: 0x55, 0xAA, 0x00, 0xFF; 16 bits: 0x55AA, 0xAA55, 0x00FF, 0xFF00.
  - W-09 host: the first 8 TX words before START, each later word in the first cycle a model count shows room
    in the TX FIFO. W-10 host ("主机隔开 push，让字与字之间断流"): the two headers before START, then one word every
    3 word times, so that the firmware stalls between words (CS held, SCK idle: the word gaps of N4/N5).
  - receive: 8 RX words (one per data word) stay in the RX FIFO (depth 8; no pops needed); rx_words = the POP log
    (empty) then the RX FIFO at the end (contract C10).
  - MISO: peers.SpiMisoPeer (B4; calibrated with channel 2's peer-spi cases in B6) gives the complement of the
    MOSI words (sub-plan W-09 "MISO 由窗口对端给反码图案") within (h - 2) cycles of each launching edge,
    h = floor(P) cycles (P = 4.5 has 4- and 5-cycle half periods), the complement outside; replayed to a fixed
    point (fp.py, N9 (b)).
  - requests (contract C12, ruling Q14): plan() returns meta["requests"], one entry per transfer whose header word
    H0 the host pushed: keep = H0 bit 2, words = H1 (0 = 65536), request_ns = the cycle of the H0 push * clk_ns
    (a prefill push counts at its OP cycle); run_spi.py turns them into cfg.spi.transfers (views.spi_transfers).
  - bench (the outer side of the judge view, contract C2b/C6): CS_n pulled up (C7 header: "a board pull-up holds
    CS high while the pins are released"), SCK pulled to its idle level CPOL, MOSI pulled down: pad levels from
    time 0 on uio_in_0, uio_in_3, uio_in_1. They show only while the chip does not drive the pin.
"""
import math
import pathlib
import sys
from dataclasses import dataclass, field

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent.parent / "fw" / "host"))
import ca  # noqa: E402
import pm  # noqa: E402
import words as hw  # noqa: E402  (fw/host/words.py: the driver's word functions, step B10)
import uartcases as uc  # noqa: E402  (assemble, Counter, wait_until, CFG_ADDR)

CORE = 0
PINS = {"spi_sck": "uio_3", "spi_mosi": "uio_1", "spi_miso": "uio_2", "spi_cs_n": "uio_0"}
SCK_J, MOSI_J, MISO_J, CS_J = 3, 1, 2, 0
OSEL_UIO_A = 0x1024
VPIN_IN = 0x5768
TR_CS = 8
FIFO_DEPTH = 8
F_CPHA, F_CPOL, F_KEEP = 0x1, 0x2, 0x4


def shift_ctl(w, order, mut=None):
    msb = order == "msb-first" or bool((mut or {}).get("msb_always"))
    return (0x0300 if msb else 0x0000) | (0x0088 if w == 8 else 0x0000)


def data_words(w):
    return [0x55, 0xAA, 0x00, 0xFF] if w == 8 else [0x55AA, 0xAA55, 0x00FF, 0xFF00]


def peer_words(w):
    m = (1 << w) - 1
    return [(~x) & m for x in data_words(w)] * 2


@dataclass
class Case:
    cid: str
    run: str
    mode: int
    order: str
    w: int
    clk: int
    P: float
    gapped: bool = False
    mut: dict = field(default_factory=dict)
    note: str = ""

    @property
    def cpol(self):
        return self.mode >> 1

    @property
    def cpha(self):
        return self.mode & 1

    @property
    def spi(self):
        return {"cpol": self.cpol, "cpha": self.cpha, "bit_order": self.order, "word_bits": self.w,
                "half_period_cycles": self.P}


def all_cases():
    cases = []
    for mode in range(4):
        for order in ("msb-first", "lsb-first"):
            for w in (8, 16):
                for clk in (20, 25):
                    cases.append(Case("W-09", f"W-09.m{mode}.{order[:3]}.w{w}.p{clk}", mode, order, w, clk, 4))
    for i, r in enumerate(ca.w10_rows()):
        cases.append(Case("W-10", f"W-10.r{i}.P{r['P']}.m{r['mode']}.p{r['clk_ns']}", r["mode"], "msb-first", 8,
                          r["clk_ns"], r["P"], gapped=True,
                          note="8-bit MSB-first words (W-10's factors are P, mode and clock); words pushed apart"))
    return cases


def host_config(case, build):
    per = round(256 * case.P)
    if case.mut.get("p3"):
        per = 0x0300                                   # W-10 mutant: NCO P = 3
    h = max(per - 0x0300, 0x0100)
    doc = [("VPIN_IN", VPIN_IN), ("SHIFT_CTL", shift_ctl(case.w, case.order, case.mut)), ("T_CFG", 0x0000),
           ("NCO_PER_L", per & 0xFFFF), ("NCO_PER_H", per >> 16), ("NCO_H_L", h & 0xFFFF), ("NCO_H_H", h >> 16),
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
        a = uc.CFG_ADDR[name]
        if a not in val:
            order.append((a, name))
        val[a] = v
    return [(name, a, val[a]) for a, name in order]


def tx_words(case):
    """Two transfers through the driver (fw/host/words.py spi_transfer): with KEEP, then without."""
    d = data_words(case.w)
    return hw.spi_transfer(case.mode, d, True, case.w) + hw.spi_transfer(case.mode, d, False, case.w)


def requests(words, push_cycles, clk):
    """Contract C12 requests from the TX word stream and the cycle of each push (in order; words not pushed have no
    cycle): [{"keep", "words", "request_ns"}] for every transfer whose H0 was pushed."""
    out, i = [], 0
    while i < len(words) and i < len(push_cycles):
        n = words[i + 1] or 65536
        out.append({"keep": int(bool(words[i] & F_KEEP)), "words": n, "request_ns": push_cycles[i] * clk})
        i += 2 + n
    return out


def word_cycles(case):
    return math.ceil(2 * case.w * case.P) + 6


def plan(case, build, work):
    """-> (base script lines with the bench pads, incl. the run line; meta)."""
    lines = [f"# {case.run} ({case.cid}): SPI mode {case.mode} {case.order} {case.w}-bit, P = {case.P}, clk {case.clk} ns"
             + (f"; mutant {case.mut}" if case.mut else ""), f"period {case.clk}",
             f"load 256 {CORE} {build['hex'].name}"]
    c = 256 + build["n"] + 1
    for name, a, v in host_config(case, build):
        lines.append(f"op {c} wcfg {CORE} 0x{a:02X} 0x{v:04X}    # {name}")
        c += 1
    lines.append(f"op {c} wcfg 3 0x03 0x{OSEL_UIO_A:04X}    # OSEL_UIO_A: uio[3] SCK vp0, uio[1] MOSI vp1, uio[0] CS_n vp3")
    lines.append(f"op {c + 1} wreg {CORE} 2 0x{TR_CS:04X}    # TR: CS delay")
    c += 2
    words = tx_words(case)
    pre = words[:2] if case.gapped else words[:FIFO_DEPTH]
    pushed = []
    for wd in pre:
        lines.append(f"op {c} push {CORE} 0x{wd:04X}    # prefill")
        pushed.append(c)
        c += 1
    start = c
    lines.append(f"op {start} start {CORE}")
    lines += [f"pad 0 uio_in_{CS_J} 1    # bench: CS_n pull-up", f"pad 0 uio_in_{SCK_J} {case.cpol}    # bench: SCK at CPOL",
              f"pad 0 uio_in_{MOSI_J} 0    # bench: MOSI pull-down"]
    wc = word_cycles(case)
    meta = {"start": start, "host": []}
    rest = words[len(pre):]
    ops = []
    if case.gapped:
        g = 3 * wc
        t = start + 40
        for i, wd in enumerate(rest):
            ops.append(f"op {t} push {CORE} 0x{wd:04X}    # gapped")
            t += g if i not in (3,) else 2 * g          # after the first transfer's last word: a longer pause
        end = t + 4 * wc + 400
        meta["host"].append(f"{len(rest)} words pushed {g} cycles apart from cycle {start + 40}")
    else:
        end = start + 12 * wc + 600
        cnt = uc.Counter(lines, [], work, "count", build["dir"])
        t = start + 1
        for wd in rest:
            c1 = uc.wait_until(cnt, "TXF", lambda k: k < FIFO_DEPTH, t, end - 200, ops)
            if c1 is None:
                meta["host"].append(f"TX FIFO still full at cycle {end - 200}: {len(rest) - len(ops)} words not pushed")
                break
            ops.append(f"op {c1} push {CORE} 0x{wd:04X}    # room in the TX FIFO")
            t = c1 + 1
        meta["count_runs"] = cnt.calls
        meta["host"].append(f"{len(ops)} words pushed when the TX FIFO had room")
    if ops:
        end = max(end, int(ops[-1].split()[1]) + 4 * wc + 400)
    meta["end"] = end
    meta["requests"] = requests(words, pushed + [int(o.split()[1]) for o in ops], case.clk)
    return lines + ops + [f"run {end}"], meta

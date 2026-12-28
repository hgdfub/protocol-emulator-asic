"""H0: the starter host_if tests of the W7-P1 cocotb host (docs/plans/w7-p1/README.md §3; list in H0.txt). Each test
is a synchronous function of the host (hostdrv.Host), run in a cocotb.bridge thread; it drives the chip through
fw/host/hostif.py (unchanged) where the W3 frame layer can express the frame, and through the host's raw frame
(Host.s_frame) where it cannot (a cut frame, an illegal command byte, a read whose data may hold 0xFF: u06 §4
defect 1). A test passes when it returns and fails on any exception (hostif errors included). Spec lines: isa.md at
w6 373eea05. Every loop is bounded."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("HOST_REPO", os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.abspath(os.path.join(REPO, "fw", "host")))
import hostif  # noqa: E402

RESET_CYCLES = 10
BUDGET = 100000                 # cycles per test (Host.cycle_limit)
SCRUB = 256                     # BUSY length from the reset-release cycle (isa A.4, isa:10240)
LOOP10 = [0xC600, 0x4510, 0xC810, 0x8008, 0x4000, 0xC400, 0xC004, 0x4000, 0xC811, 0x4000]   # isa A.10.2 vectors


def check(cond, what):
    if not cond:
        raise AssertionError(what)


def raw_read(h, ra, n):
    """READ through the raw frame (u06 §4 defect 1: hostif.read takes a data byte 0xFF for 'illegal')."""
    m = h.s_frame([0x02, ra, 0x00] + [0] * (2 * n))
    check(m[0] & 0x80 and m[1] == 0xFD and m[2] == 0x5A, f"READ 0x{ra:02X}: S, ACK, turnaround {m[:3].hex()}")
    return [(m[3 + 2 * j] << 8) | m[4 + 2 * j] for j in range(n)]


def bringup(h):
    """A.13.1 steps 2-3 (isa:10903-10915): reset, NOP until S.BUSY = 0 (at most 32 frames)."""
    h.s_reset(RESET_CYCLES)
    hif = hostif.HostIf(h.xfer)
    for _ in range(32):
        if not hif.nop()["BUSY"]:
            return hif
        h.s_idle(16)
    raise AssertionError("S.BUSY did not clear in 32 NOP frames")


def t_status_byte(h):
    """A.4 (isa:10224-10247, BUSY :10240): the first frame after reset release has S.ONE = S.BUSY = 1 and NOP ACK
    0xFE (never refused); BUSY = 1 in every frame that starts before release + 200 cycles and 0 in every frame that
    starts after release + 300 (SCRUB_CYCLES = 256 from the reset-release cycle); after BUSY: ONE = 1, BUSY = ATTN =
    ERR = 0, RXNE2-0 = 0 (RECSTOP is not checked: it depends on the STREAM tape that runs from reset, A.13.1)."""
    h.s_reset(RESET_CYCLES)
    rel = h.rst_release
    m = h.s_frame([0x01, 0x00])
    check(m[0] & 0xC0 == 0xC0, f"first S 0x{m[0]:02X}: ONE and BUSY expected")
    check(m[1] == 0xFE, f"first NOP ACK 0x{m[1]:02X}")
    seen = [(h.frames[-1]["c0"], m[0])]
    for _ in range(40):
        m = h.s_frame([0x01, 0x00])
        check(m[1] == 0xFE, f"NOP ACK 0x{m[1]:02X}")
        seen.append((h.frames[-1]["c0"], m[0]))
        if h.frames[-1]["c0"] > rel + SCRUB + 300:
            break
    for c0, s in seen:
        if c0 < rel + 200:
            check(s & 0x40, f"S 0x{s:02X} in a frame from cycle {c0} (release {rel}): BUSY expected")
        if c0 > rel + 300:
            check(not s & 0x40, f"S 0x{s:02X} in a frame from cycle {c0} (release {rel}): BUSY = 0 expected")
            check(s & 0xF7 == 0x80, f"S 0x{s:02X} after BUSY: ONE only expected (RECSTOP masked)")
    check(seen[-1][0] > rel + 300, "no frame after release + 300")
    st = hostif.HostIf(h.xfer).nop()
    check((st["BUSY"], st["ATTN"], st["ERR"], st["RXNE0"], st["RXNE1"], st["RXNE2"]) == (0,) * 6, f"hostif S {st}")


def t_refused_busy(h):
    """A.5, A.7, A.10.1 (isa:10255-10270, :10565-10571, :10715-10727): WPROG in a frame that begins while BUSY is
    refused (ACK 0x00, MISO 0x00 to the end), sets HIF_ERR.BUSY_REF (bit 1) and S.ERR, writes nothing (HIF_CRC stays
    0xFFFF); HIFCLR 0x02 clears the bit."""
    h.s_reset(RESET_CYCLES)
    hif = hostif.HostIf(h.xfer)
    try:
        hif.wprog(0, 0, [0x2500])
    except hostif.Refused:
        pass
    else:
        raise AssertionError("WPROG while BUSY was not refused")
    check(h.frames[-1]["miso"][2:] == "000000", f"refused WPROG MISO {h.frames[-1]['miso']}")
    for _ in range(32):
        if not hif.nop()["BUSY"]:
            break
        h.s_idle(16)
    else:
        raise AssertionError("S.BUSY did not clear")
    check(hif.last_status["ERR"] == 1, f"S.ERR after a refusal: {hif.last_status}")
    check(hif.read(0x40, 1) == [0x0002], "HIF_ERR after the BUSY refusal: 0x0002 expected")
    check(raw_read(h, 0x41, 1) == [0xFFFF], "HIF_CRC after a refused WPROG: 0xFFFF expected")
    hif.hifclr(0x02)
    check(hif.read(0x40, 1) == [0x0000], "HIF_ERR after HIFCLR 0x02")
    check(hif.nop()["ERR"] == 0, "S.ERR after HIFCLR")


def t_design_id(h):
    """A.9 (isa:10685-10688), A.13.1 step 4: READ 0x38-0x39 is the design ID of the chip view (HOST_DESIGN_ID);
    PARAM protocol version 1, 1 <= FIFO_DEPTH <= 8; PARAM2 N_CORES - 1 = 2."""
    want = int(os.environ["HOST_DESIGN_ID"], 0)
    hif = bringup(h)
    hi, lo = hif.read(0x38, 2)
    check((hi << 16) | lo == want, f"design ID 0x{hi:04X}{lo:04X}, expected 0x{want:08X}")
    param, param2 = hif.read(0x3A, 2)
    check(param >> 13 == 1, f"PARAM 0x{param:04X}: protocol version {param >> 13}")
    check(1 <= param & 0xF <= 8, f"PARAM 0x{param:04X}: FIFO_DEPTH {param & 0xF}")
    check((param2 >> 4) & 3 == 2, f"PARAM2 0x{param2:04X}: N_CORES - 1 = {(param2 >> 4) & 3}")


def t_prog_load_crc(h):
    """A.6.3, A.10.2 (isa:10301-10319, :10729-10747): there is no program readback; the read-back of a loaded
    program is HIF_CRC. Vectors: core 0 pc 0 word 0x2500 -> 0x7DD3; the 10-word UART TX loop at core 0 pc 0-9 ->
    0x2FC5; then CHIP_STAT.OP_REJ = 0, HIF_ERR = 0, core 0 HALTED."""
    hif = bringup(h)
    hif.hifclr(0x80)
    hif.wprog(0, 0, [0x2500])
    check(hif.read(0x41, 1) == [0x7DD3], f"HIF_CRC after one word: 0x{raw_read(h, 0x41, 1)[0]:04X}, 0x7DD3 expected")
    hif.hifclr(0x80)
    hif.wprog(0, 0, LOOP10)
    crc = hif.read(0x41, 1)[0]
    check(crc == 0x2FC5, f"HIF_CRC after the 10-word loop: 0x{crc:04X}, 0x2FC5 expected")
    check(hif.read(0x31, 1)[0] & 1 == 0, "CHIP_STAT.OP_REJ = 1")
    check(hif.read(0x40, 1) == [0], "HIF_ERR != 0")
    check(hif.read(0x00, 1)[0] & 3 == 0, "core 0 not HALTED")


def t_xfer_push(h):
    """A.6.8 (isa:10386-10414): XFER tt = 0, rr = 3 (C = 0x8C) with two TX words to a halted core 0: CNT = {0,
    FIFO_DEPTH}, eff_tx = 2, MISO words 0x0000; core 0 FIFO_CNT TX = 2; a second XFER sees tx_free = FIFO_DEPTH - 2.
    FIFO_DEPTH from PARAM (never hard-coded)."""
    hif = bringup(h)
    depth = hif.read(0x3A, 1)[0] & 0xF
    r = hif.xfer(0, 3, 0, [0x1111, 0x2222])
    check((r["rx_avail"], r["tx_free"], r["eff_tx"], r["eff_rx"]) == (0, depth, 2, 0), f"first XFER {r}")
    check(h.frames[-1]["miso"][4:] == "00000000", f"XFER MISO words {h.frames[-1]['miso']}")
    check(hif.read(0x08, 1)[0] & 0xF == 2, "core 0 TX FIFO count after two pushes")
    r2 = hif.xfer(0, 3, 0, [])
    check(r2["tx_free"] == depth - 2, f"second XFER {r2}, tx_free {depth - 2} expected")
    check(hif.read(0x40, 1) == [0] and hif.read(0x31, 1)[0] & 1 == 0, "HIF_ERR or OP_REJ set")


def t_illegal_cmd(h):
    """A.3.2, A.5, A.7 H2 (isa:10182-10183, :10269-10270, :10573-10577): command byte 0x09 is illegal: MISO 0xFF
    from byte 1; an illegal frame sets no error bit (HIF_ERR stays 0, S.ERR = 0) and leaves HIF_CRC; HIFCLR with M =
    0x00 is illegal at byte 1: ACK 0xFB in MISO byte 1, 0xFF from byte 2, no action."""
    hif = bringup(h)
    m = h.s_frame([0x09, 0x00, 0x00])
    check(m[0] & 0x80 and m[1:] == b"\xff\xff", f"illegal 0x09: MISO {m.hex()}")
    check(hif.read(0x40, 1) == [0], "HIF_ERR after an illegal command")
    check(hif.last_status["ERR"] == 0, f"S.ERR after an illegal command: {hif.last_status}")
    m = h.s_frame([0x04, 0x00, 0x00])
    check(m[1] == 0xFB and m[2] == 0xFF, f"HIFCLR 0x00: MISO {m.hex()}")
    check(hif.read(0x40, 1) == [0], "HIF_ERR after an illegal HIFCLR")
    check(raw_read(h, 0x41, 1) == [0xFFFF], "HIF_CRC after illegal frames")
    m2 = h.s_frame([0x09, 0x00])
    try:   # the W3 frame layer classifies the chip's own answer (its _frame is the check every command uses)
        hostif.HostIf(lambda o: m2)._frame([0x09, 0x00])
    except hostif.Illegal as e:
        check(e.position == 0, f"hostif Illegal position {e.position}")
    else:
        raise AssertionError("hostif did not report the illegal command")


def t_cs_abort(h):
    """A.3.1 H1 (isa:10145-10147), A.6.3: CS_n released mid-frame discards the partial word: a WPROG cut 8 bits into
    its second word writes only the first (HIF_CRC 0x7DD3); a WPROG cut inside its header and a READ cut after 5 bits
    have no effect; the next frames are normal (NOP ACK, design ID)."""
    want = int(os.environ["HOST_DESIGN_ID"], 0)
    hif = bringup(h)
    hif.hifclr(0x80)
    m = h.s_frame([0x10, 0x00, 0x25, 0x00, 0x12, 0x34], cut_bits=40)
    check(m[1] == 0xEF and m[2:4] == b"\x5a\x5a", f"cut WPROG MISO {m.hex()}")
    check(hif.read(0x41, 1) == [0x7DD3], "HIF_CRC after a WPROG cut in its second word: 0x7DD3 expected")
    h.s_frame([0x10, 0x00, 0x26, 0x00], cut_bits=12)
    check(hif.read(0x41, 1) == [0x7DD3], "HIF_CRC after a WPROG cut in its header")
    h.s_frame([0x02, 0x38, 0x00, 0x00, 0x00], cut_bits=5)
    hif.nop()
    hi, lo = hif.read(0x38, 2)
    check((hi << 16) | lo == want, f"design ID after cut frames 0x{hi:04X}{lo:04X}")
    check(hif.read(0x40, 1) == [0], "HIF_ERR after cut frames")


TESTS = {"status_byte": t_status_byte, "refused_busy": t_refused_busy, "design_id": t_design_id,
         "prog_load_crc": t_prog_load_crc, "xfer_push": t_xfer_push, "illegal_cmd": t_illegal_cmd,
         "cs_abort": t_cs_abort}


def read_list(path):
    names = []
    with open(path) as f:
        for line in f:
            s = line.split("#", 1)[0].strip()
            if s:
                names.append(s.split()[0])
    return names

"""W7-A1 chip tests of the cocotb host (role 乙; docs/plans/w7-a1/README.md §1-§4; list in A1.txt). Like h0.py: each test
is a synchronous function of the host (hostdrv.Host) run in a cocotb.bridge thread, from a chip reset, with a cycle
budget; it passes when it returns. Async parts (cocotbext peers, the pad monitor, pin stimulus) run in the simulator
through Host.s_run. Spec lines: isa.md at w7 ca63232e. Every loop is bounded (frames, polls, cycles).

Tests (README §1 table for the five u06 §4 defects; §2 K3-17; §3 RX readback; §4 WP5b-2 and K3-16):
  ff_payload            defect 1: READ 0x41 after HIFCLR 0x9F returns [0xFFFF] through hostif (A.3.2, A.6.2, A.10.2)
  hifclr_illegal_mask   defect 2: hifclr(0x00), hifclr(0x20) refused before sending; a 3-byte HIFCLR 0x00 shows 0xFF in
                        MISO byte 2 = Illegal(1); HIF_ERR unchanged (A.6.9, A.7 H2)
  reccfg_illegal        defect 3: illegal REC_CFG values refused before sending; a 6-byte RECCFG on the chip shows 0xFF
                        in the header and nothing is written (READ 0x44-0x45); a legal pair is accepted and read back
  mark_refused          defect 4: MARK whose header straddles the recorder's OVERFLOW (ACK 0xF8, MARK_REF set at the
                        action point) raises Refused (A.6.12); MARK after RECCLOSE is refused at byte 0; an accepted
                        MARK leaves HIF_ERR 0
  xfer_depth_from_param defect 5: the driver takes FIFO_DEPTH from PARAM; XFER counts checked against it (A.6.8, A.9)
  reload                K3-17: load_session (A.13.1 steps 2-9 with the write-log CRC check) twice, the second after a
                        new reset with another image; a driver whose log differs from what it clocked is caught
  rx_uart               RX readback: fw/uart/uart_rx.s receives 4 characters from cocotbext-uart on ui_in[3]
                        (incl. 0x7F with a bad parity bit -> RX word 0x00FF), read by S.RXNE0 + XFER (hostrx.py)
  rx_spi                RX readback: fw/spi/spi_master.s with a cocotbext-spi slave (explicit cs_name) on uio[0:3];
                        the MISO words (one 0xFF) read back by XFER; the slave got the MOSI words
  rx_i2c                RX readback: fw/i2c/i2c_master.s with the stretching memory slave (i2cpeer.py) on uio[2:3],
                        open drain; write then read back; SCL held low >= the stretch; the pad monitor clean
  od_contention         K3-16 red case: the I2C master with VPIN_OD = 0 drives 1 push-pull on the open-drain pads: the
                        pad monitor must report contention
  od_x                  K3-16 red case: an X driven onto an open-drain line by the bench is reported, never resolved
  spi_no_cs_name        J2 red case: cocotbext-spi SpiBus.from_entity without cs_name binds no chip select
  i2c_no_stretch        red case of the stretching subclass: with stretch 0 the SCL-low check of rx_i2c fails
"""
import os
import sys
from types import SimpleNamespace as NS

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("HOST_REPO", os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.abspath(os.path.join(REPO, "fw", "host")))
import hostif  # noqa: E402
import words  # noqa: E402

import h0  # noqa: E402
import spiperi  # noqa: E402
import hostrx  # noqa: E402

check = h0.check
RA_HIF_ERR, RA_HIF_CRC, RA_REC_STAT = 0x40, 0x41, 0x42
LOG = []          # lines printed by the cocotb module after each test (HOSTA1 ...)


def note(s):
    LOG.append(s)
    print("HOSTA1 " + s, flush=True)


def frames_since(h, n0):
    return h.frames[n0:]


# ---------------------------------------------------------------- defect 1
def t_ff_payload(h):
    hif = h0.bringup(h)
    hif.hifclr(0x9F)
    v = hif.read(RA_HIF_CRC, 1)
    check(v == [0xFFFF], f"HIF_CRC after HIFCLR 0x9F through hostif.read: {v}")
    hi, lo = hif.read(0x38, 2)
    check((hi << 16) | lo == int(os.environ["HOST_DESIGN_ID"], 0), "design ID")


# ---------------------------------------------------------------- defect 2
def t_hifclr_illegal_mask(h):
    hif = h0.bringup(h)
    for m in (0x00, 0x20):
        n0 = len(h.frames)
        try:
            hif.hifclr(m)
        except ValueError:
            pass
        else:
            raise AssertionError(f"hifclr(0x{m:02X}) was not refused locally (frames sent: {len(h.frames) - n0})")
        check(len(h.frames) == n0, f"hifclr(0x{m:02X}) sent {len(h.frames) - n0} frames")
    try:
        hif._frame([0x04, 0x00, 0x00])
    except hostif.Illegal as e:
        check(e.position == 1, f"Illegal position {e.position}, 1 expected")
    else:
        raise AssertionError("3-byte HIFCLR 0x00: no Illegal")
    check(h.frames[-1]["miso"][4:6] == "ff", f"HIFCLR 0x00 MISO {h.frames[-1]['miso']}")
    check(hif.read(RA_HIF_ERR, 1) == [0], "HIF_ERR after an illegal HIFCLR")


# ---------------------------------------------------------------- defect 3
RECCFG_ILLEGAL = [(0x1F14, 0x0000, "REC_CFG0[15:12]"), (0x0F16, 0x0000, "TRACE_W = 3"),
                  (0x0F14, 0x0200, "REC_CFG1[15:9]"), (0x0F14, 1 | (3 << 1) | (3 << 5), "PAIR_A = PAIR_B"),
                  (0x0F14, 1 | (13 << 1) | (2 << 5), "PAIR_A = 13")]


def t_reccfg_illegal(h):
    hif = h0.bringup(h)
    r_before = hif.read(0x44, 2)
    for r0, r1, why in RECCFG_ILLEGAL:
        n0 = len(h.frames)
        try:
            hif.reccfg(r0, r1)
        except ValueError:
            pass
        else:
            raise AssertionError(f"reccfg(0x{r0:04X}, 0x{r1:04X}) ({why}) not refused locally")
        check(len(h.frames) == n0, f"reccfg {why}: {len(h.frames) - n0} frames sent")
        out = [0x05, r0 >> 8, r0 & 0xFF, r1 >> 8, r1 & 0xFF, 0x00]
        try:
            hif._frame(out, data_from=2)
        except hostif.Illegal as e:
            m = bytes.fromhex(h.frames[-1]["miso"])
            first = next(k for k in range(1, 6) if m[k] == 0xFF)
            check(all(b == 0xFF for b in m[first:]), f"{why}: MISO {m.hex()} not 0xFF to the end")
            check(1 <= e.position <= 4 and e.position == first - 1, f"{why}: position {e.position}, MISO {m.hex()}")
            note(f"reccfg_illegal {why}: chip MISO {m.hex()} -> Illegal({e.position})")
        else:
            raise AssertionError(f"6-byte RECCFG {why}: no Illegal (MISO {h.frames[-1]['miso']})")
        check(hif.read(0x44, 2) == r_before, f"{why}: REC_CFG written by an illegal RECCFG")
    check(hif.read(RA_HIF_ERR, 1) == [0], "HIF_ERR after illegal RECCFG frames")
    pair = 1 | (2 << 1) | (5 << 5)
    hif.reccfg(r_before[0], pair)
    check(hif.read(0x44, 2) == [r_before[0], pair], f"legal pair 0x{pair:04X} not read back")


# ---------------------------------------------------------------- defect 4
def _start_toggle(h, every, n):
    """from the next falling clock edge: ui_in[0] toggles every `every` cycles, n times (a fixed pin burst)"""
    import cocotb

    async def run():
        from cocotb.triggers import FallingEdge
        d = h.dut
        for _ in range(n):
            for _ in range(every):
                await FallingEdge(d.clk)
            d.h_lo.value = (int(d.h_lo.value) ^ 1) & 0x1F

    async def go():
        return cocotb.start_soon(run())
    return h.s_run(go)


def cancel(h, task):
    async def c():
        if not task.done():
            task.cancel()
        return True
    return h.s_run(c)


def _recstop_at(h, c_probe, start_after, every, n):
    """from a reset: the burst from release + start_after, one NOP frame starting at release + c_probe;
    returns S.RECSTOP of that frame (A.4: S shows the state at the CS_n fall)"""
    h.s_reset(h0.RESET_CYCLES)
    r = h.rst_release
    h.s_until(r + start_after)
    task = _start_toggle(h, every, n)
    h.s_until(r + c_probe)
    m = h.s_frame([0x01])
    cancel(h, task)
    return (m[0] >> 3) & 1


MARK_AIM = 128       # overflow aimed this many cycles after the MARK frame's CS_n fall: byte 0 completes ~67 cycles,
                     # the action point (last bit of TL) ~195 cycles after it at D_spi = 8 (A.2.2, A.6.12)


def t_mark_refused(h):
    hif = h0.bringup(h)
    # an accepted MARK leaves HIF_ERR 0 (the STREAM tape records from reset release, A.6.12)
    hif.mark(0x0001)
    check(hif.read(RA_HIF_ERR, 1) == [0], "HIF_ERR after an accepted MARK")
    # refused at byte 0: RECCLOSE the STREAM tape, then MARK (A.6.12: ACK shows the state at byte 0)
    hif.recclose()
    for _ in range(40):
        if hif.read(RA_REC_STAT, 1)[0] & 3 == 2:
            break
    else:
        raise AssertionError("REC_STAT.STATE did not reach 2 after RECCLOSE")
    hif.hifclr(0x1F)
    try:
        hif.mark(0x0002)
    except hostif.Refused:
        pass
    else:
        raise AssertionError("MARK after RECCLOSE not refused")
    # refused at the action point (the exception of A.6.12): find the OVERFLOW cycle of a fixed pin burst (ui_in[0]
    # toggles every 2 cycles: the STREAM chain fills, A.10.3) by bisection over fresh resets (a NOP is pure, H3, so
    # the overflow cycle does not depend on the probes); then the MARK frame starts MARK_AIM cycles before it.
    start_after, every, n = 400, 2, 6000
    lo, hi = start_after, start_after + every * n + 2000
    check(_recstop_at(h, hi, start_after, every, n) == 1, f"no OVERFLOW by cycle {hi} after release (S.RECSTOP 0)")
    for _ in range(14):                              # hi - lo <= 8 after at most 11 halvings of 14000
        if hi - lo <= 8:
            break
        mid = (lo + hi) // 2
        if _recstop_at(h, mid, start_after, every, n):
            hi = mid
        else:
            lo = mid
    check(hi - lo <= 8, f"bisection did not converge: [{lo}, {hi}]")
    note(f"mark_refused: OVERFLOW seen by a NOP frame starting {hi} cycles after release, not by one at {lo}")
    aim = {"c": None}

    def xfer_aimed(out):
        """the bench's frame callback: a MARK frame (command 0x07) starts at cycle aim, whatever the driver
        sends before it (a driver may read HIF_ERR first)"""
        if out and out[0] == 0x07 and aim["c"] is not None:
            check(h.cyc() < aim["c"], f"the driver reached its MARK frame after the aim (cycle {h.cyc()})")
            h.s_until(aim["c"])
        return h.xfer(out)
    h.s_reset(h0.RESET_CYCLES)
    r = h.rst_release
    hif2 = hostif.HostIf(xfer_aimed)
    for _ in range(32):
        if not hif2.nop()["BUSY"]:
            break
        h.s_idle(16)
    h.s_until(r + start_after)
    task = _start_toggle(h, every, n)
    aim["c"] = r + hi - MARK_AIM
    h.s_until(aim["c"] - 600)
    n0 = len(h.frames)
    refused = None
    try:
        hif2.mark(0x1234)
    except hostif.Refused as e:
        refused = f"Refused: {e}"
    cancel(h, task)
    mk = [f for f in h.frames[n0:] if f["mosi"].startswith("071234")]
    check(len(mk) == 1, f"{len(mk)} MARK frames sent")
    ack = mk[0]["miso"][2:4]
    err = h0.raw_read(h, RA_HIF_ERR, 1)[0]
    note(f"mark_refused: MARK frame from cycle {mk[0]['c0'] - r} after release, ACK 0x{ack}, HIF_ERR 0x{err:04X}; "
         f"driver: {refused or 'returned'}")
    check(ack == "f8", f"MARK ACK 0x{ack}: the recorder had stopped by byte 0 (aim missed)")
    check(err & 0x08, f"HIF_ERR 0x{err:04X}: MARK_REF not set (aim missed: the overflow came after the action point)")
    check(refused is not None, "MARK refused at its action point (ACK 0xF8, MARK_REF set) but the driver returned")


# ---------------------------------------------------------------- defect 5
def t_xfer_depth_from_param(h):
    hif = h0.bringup(h)
    p = hif.param()
    want = hif.read(0x3A, 1)[0] & 0xF
    check(hif.fifo_depth == want == p["fifo_depth"], f"driver depth {hif.fifo_depth}, PARAM {want}")
    note(f"xfer_depth_from_param FIFO_DEPTH={hif.fifo_depth} from PARAM 0x{p['param']:04X}")
    r = hif.xfer(0, 3, 0, [0x1111] * hif.fifo_depth)
    check(r["tx_free"] == hif.fifo_depth and r["eff_tx"] == hif.fifo_depth, f"XFER {r}")
    r = hif.xfer(0, 3, 0, [])
    check(r["tx_free"] == 0, f"tx_free after filling the TX FIFO: {r}")


# ---------------------------------------------------------------- K3-17
LOOP10 = h0.LOOP10


def t_reload(h):
    did = int(os.environ["HOST_DESIGN_ID"], 0)
    hif = hostif.HostIf(h.xfer)

    def reset():
        h.s_reset(h0.RESET_CYCLES)

    def idle():
        h.s_idle(16)
    img_a = {"core": 0, "pc": 0, "words": LOOP10}
    rep = hostif.load_session(hif, reset, [img_a], design_id=did, start=[0], idle=idle)
    check(rep["crc"] == 0x2FC5, f"session A HIF_CRC 0x{rep['crc']:04X}, 0x2FC5 expected (A.10.2)")
    st0 = hif.read(0x00, 1)[0]
    check(st0 & 0x08, f"core 0 CORE_STAT 0x{st0:04X}: RAN = 0 after START")
    note(f"reload session A: CRC 0x{rep['crc']:04X} = write log, {rep['frames']} frames, FIFO_DEPTH {rep['fifo_depth']}")
    img_b = {"core": 1, "pc": 0x10, "words": [0xC600, 0x4510]}
    rep = hostif.load_session(hif, reset, [img_b], design_id=did, idle=idle)
    check(rep["crc"] == 0x90A8, f"session B HIF_CRC 0x{rep['crc']:04X}, 0x90A8 expected (A.10.2)")
    st0 = hif.read(0x00, 1)[0]
    check(st0 & 0x0B == 0, f"core 0 CORE_STAT 0x{st0:04X} after the reload: HALTED and RAN = 0 expected")
    check(hif.log and hif.log[0][0][0] == 0x01, "the write log did not restart at the reset")
    note(f"reload session B: CRC 0x{rep['crc']:04X} = write log, core 0 CORE_STAT 0x{st0:04X}")

    class BadLog(hostif.HostIf):
        """a driver whose write log is not what it clocked: one program-word bit flipped in the log"""

        def exchange(self, out):
            miso = hostif.HostIf.exchange(self, out)
            m, s = self.log[-1]
            if m[0] == 0x10 and len(m) > 3:
                self.log[-1] = (m[:3] + bytes([m[3] ^ 0x01]) + m[4:], s)
            return miso
    try:
        hostif.load_session(BadLog(h.xfer), reset, [img_a], design_id=did, idle=idle)
    except hostif.LoadError as e:
        note(f"reload bad-log driver caught: {e}")
    else:
        raise AssertionError("a write log that differs from the frames sent passed the CRC check")


# ---------------------------------------------------------------- RX readback (K3-13) and the cocotbext peers
def _proto():
    pm_dir = os.path.join(REPO, "test", "proto_model")
    if pm_dir not in sys.path:
        sys.path.insert(0, pm_dir)
    import uartcases as uc
    return uc


def build_fw(name, rel):
    uc = _proto()
    return uc.assemble(os.path.join(REPO, rel), os.environ["HOST_FW_DIR"], name)


def bursts(recs):
    """[(name, addr, value)] in write order -> WCFG bursts of consecutive addresses (NCO halves in one burst, A.6.4)"""
    out = []
    for _, a, v in recs:
        if out and out[-1][0] + len(out[-1][1]) == a:
            out[-1][1].append(v)
        else:
            out.append((a, [v]))
    return out


def load_fw(h, hif, build, recs, regs, chip_cfg, core=0):
    """A.13.1 steps 5-7 with the frame methods every driver version has (so a test fails on its own defect): HIFCLR
    0x9F, WPROG, WCFG bursts, WREG, chip WCFG; HIF_CRC against the CRC of the words written (computed here)."""
    ws = [int(x.split()[0], 16) for x in open(build["hex"]).read().splitlines() if x.strip() and not x.startswith("#")]
    hif.hifclr(0x9F)
    hif.wprog(core, 0, ws)
    for a, vs in bursts(recs):
        hif.wcfg(core, a, vs)
    for a, vs in chip_cfg:
        hif.wcfg(3, a, vs)
    for idx, v in regs:
        hif.wreg(core, idx, v)
    crc = 0xFFFF
    for j, w in enumerate(ws):
        crc = _crc(crc, [core, j, w >> 8, w & 0xFF])
    got = h0.raw_read(h, RA_HIF_CRC, 1)[0]
    check(got == crc, f"HIF_CRC 0x{got:04X} after loading {build['fw']}, 0x{crc:04X} expected")
    check(hif.read(0x31, 1)[0] & 1 == 0, "OP_REJ after loading")
    return ws


def _crc(c, data):
    for b in data:
        c ^= b << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
    return c


def _ext_versions():
    import importlib.metadata as md
    out = {}
    for p in ("cocotb", "cocotbext-uart", "cocotbext-spi"):
        try:
            out[p] = md.version(p)
        except md.PackageNotFoundError:
            out[p] = "absent"
    import cocotbext.i2c as ci
    out["cocotbext-i2c"] = getattr(ci, "__version__", "?") + " (vendored " + os.path.dirname(ci.__file__) + ")"
    return out


UART_CHARS = [(0x3C, False), (0xA5, False), (0xFF, False), (0x7F, True)]      # (char, bad parity), 8E1


def uart_expect(ch, bad):
    p = bin(ch).count("1") & 1                          # even parity bit
    pb = p ^ int(bad)
    return words.uart_rx_word(ch, 8, pb, int(bad), 0, 0)


def t_rx_uart(h):
    uc = _proto()
    hif = h0.bringup(h)
    b = build_fw("uart_rx", "fw/uart/uart_rx.s")
    case = NS(clk=25, baud=1000000, nco_per=None, mut={}, parity="even", direction="rx", n=8)
    recs, y, tr = uc.host_config(case, b)
    load_fw(h, hif, b, recs, [(1, y), (2, tr)], [])
    h.dut.ui3_peer.value = 1
    h.dut.ui3_use.value = 1
    hif.ctrl(0, hostif.START)
    h.s_idle(100)

    async def send():
        from cocotb.triggers import RisingEdge
        from cocotbext.uart import UartSource
        await RisingEdge(h.dut.clk)                     # bit times on the ns grid of edge 0 (adapter, README §6)
        src = UartSource(h.dut.ui3_peer, baud=1000000, bits=9, stop_bits=1)
        for ch, bad in UART_CHARS:                      # parity as a ninth data bit (W3 uartstim convention)
            p = (bin(ch).count("1") & 1) ^ int(bad)
            await src.write([ch | (p << 8)])
        await src.wait()
        return True
    h.s_run(send)
    want = [uart_expect(c, bad) for c, bad in UART_CHARS]
    got = hostrx.read_rx(hif, 0, len(want), max_frames=200, idle=lambda: h.s_idle(64))
    note("rx_uart RX words " + " ".join(f"0x{w:04X}" for w in got) + " decoded "
         + " ".join(str(words.uart_rx_decode(w, 8, "even")) for w in got))
    check(got == want, f"RX words {[hex(w) for w in got]}, expected {[hex(w) for w in want]}")
    check(0x00FF in got, "no RX word 0x00FF")


SPI_DATA = [0x55, 0xAA, 0x00, 0xFF]
SPI_MISO = [0xA5, 0xFF, 0x00, 0x3C]


def _spi_setup(h, hif):
    sys.path.insert(0, os.path.join(REPO, "test", "proto_model"))
    import spicases as sc
    b = build_fw("spi_master", "fw/spi/spi_master.s")
    case = sc.Case("W-09", "a1.spi", spiperi.MODE, "msb-first", 8, 25, 4)
    recs = sc.host_config(case, b)
    d = h.dut
    d.pad_mode.value = 1
    d.od_mask.value = 0
    d.dflt.value = (1 << sc.CS_J)                       # CS_n pull-up, SCK at CPOL = 0, MOSI pull-down (spicases)
    d.ext_en.value = 1 << sc.MISO_J
    load_fw(h, hif, b, recs, [(2, sc.TR_CS)], [(0x03, [sc.OSEL_UIO_A])])
    return sc


def t_rx_spi(h, cs_name="cs"):
    hif = h0.bringup(h)
    _spi_setup(h, hif)
    peer = h.s_run(spiperi.start, h.dut, SPI_MISO, cs_name)
    import padmon
    mon = padmon.PadMonitor(h.dut, 0, 1 << 2, "spi")
    h.s_run(_start_mon, h, mon)
    tx = words.spi_transfer(spiperi.MODE, SPI_DATA, False, 8)
    hif.xfer(0, 3, 0, tx)
    hif.ctrl(0, hostif.START)
    got = hostrx.read_rx(hif, 0, len(SPI_DATA), max_frames=200, idle=lambda: h.s_idle(64))
    note(f"rx_spi RX words {' '.join(f'0x{w:04X}' for w in got)}; slave got {[hex(x) for x in peer.received]}; "
         + mon.verdict())
    check(got == SPI_MISO, f"RX words {[hex(w) for w in got]}, expected {[hex(w) for w in SPI_MISO]}")
    check(not peer.errors, f"slave frame errors: {peer.errors}")
    check(peer.received == SPI_DATA, f"slave received {peer.received}")
    check(not mon.errors, mon.verdict())


def t_spi_no_cs_name(h):
    """J2 (docs/plans/2026-09-29-p0-4-judge-deps-receipt.md:27, :34): without cs_name the bus binds no chip select."""
    r = h.s_run(spiperi.bus_has_cs, h.dut, None)
    note(f"spi_no_cs_name: SpiBus without cs_name -> cs bound: {r}")
    check(r, "SpiBus without cs_name binds no chip select (J2) (expected red)")


async def _start_mon(h, mon):
    import cocotb
    from hostdrv import now_ps
    return cocotb.start_soon(mon.run(now_ps))


I2C_A = 0x2A


def _i2c_setup(h, hif, od=True):
    sys.path.insert(0, os.path.join(REPO, "test", "proto_model"))
    import i2ccases as ic
    b = build_fw("i2c_master", "fw/i2c/i2c_master.s")
    case = ic.Case("W-11", "a1.i2c", "master", "Fm", 25)
    recs, tr, _ = ic.host_config(case, b)
    if not od:
        recs = [(n, a, 0 if n == "VPIN_OD" else v) for n, a, v in recs]
    d = h.dut
    d.pad_mode.value = 2
    d.od_mask.value = (1 << ic.SCL_J) | (1 << ic.SDA_J)
    d.i2c_scl_o.value = 1
    d.i2c_sda_o.value = 1
    load_fw(h, hif, b, recs, [(2, tr)], [(0x03, [ic.OSEL_UIO_A])])
    return ic


def i2c_plan():
    cmds = words.i2c_write(I2C_A, [0x10, 0xFF, 0x5A]) + words.i2c_write(I2C_A, [0x10], stop=False) \
        + words.i2c_read(I2C_A, 2)
    rx = [words.i2c_result(I2C_A << 1, 0), words.i2c_result(0x10, 0), words.i2c_result(0xFF, 0),
          words.i2c_result(0x5A, 0), words.i2c_result(I2C_A << 1, 0), words.i2c_result(0x10, 0),
          words.i2c_result((I2C_A << 1) | 1, 0), words.i2c_result(0xFF, 0), words.i2c_result(0x5A, 1)]
    return cmds, rx


STRETCH_NS = 6000


def run_i2c(h, stretch_ns, od=True):
    import i2cperi
    import padmon
    hif = h0.bringup(h)
    _i2c_setup(h, hif, od)
    mon = padmon.PadMonitor(h.dut, (1 << 2) | (1 << 3), 0, "i2c")
    h.s_run(_start_mon, h, mon)
    peer = h.s_run(i2cperi.start, h.dut, I2C_A, stretch_ns)
    cmds, want = i2c_plan()
    depth = hostrx.fifo_depth(hif)
    hif.xfer(0, 3, 0, cmds[:depth])                     # the commands that fit, before START (A.13.1 step 9)
    hif.ctrl(0, hostif.START)
    try:
        r = hostrx.service(hif, 0, cmds[depth:], len(want), max_frames=400, idle=lambda: h.s_idle(128))
        got = r["rx"]
    except hostrx.RxTimeout as e:
        got = None
        note(f"i2c RX timeout: {e}")
    return peer, mon, got, want


def long_lows(peer, ns):
    return sum(1 for a, b in peer.lows if b - a >= ns)


N_STRETCH = 6        # handle_write: 0x10, 0xFF, 0x5A, 0x10; handle_read: 2 bytes (i2c_plan)


def t_rx_i2c(h):
    peer, mon, got, want = run_i2c(h, STRETCH_NS)
    lows = peer.max_scl_low_ns()
    nl = long_lows(peer, STRETCH_NS)
    note(f"rx_i2c RX words {' '.join(f'0x{w:04X}' for w in got or [])} decoded "
         + " ".join(str(words.i2c_rx_decode(w)) for w in got or []) + f"; memory[0x10:0x12] = "
         + f"{peer.mem_bytes(0x10, 2).hex()}; SCL lows >= {STRETCH_NS} ns: {nl} (stretches {peer.mem.stretches}), "
         + f"max {lows} ns; " + mon.verdict())
    check(got == want, f"RX words {got}, expected {[hex(w) for w in want]}")
    check(peer.mem_bytes(0x10, 2) == bytes([0xFF, 0x5A]), "memory slave content")
    check(nl >= N_STRETCH, f"{nl} SCL low intervals >= {STRETCH_NS} ns, {N_STRETCH} expected (the slave's stretches)")
    check(not mon.errors, mon.verdict())


def t_i2c_no_stretch(h):
    """red case of the stretching subclass: the same run with stretch 0 must fail rx_i2c's stretch check"""
    peer, mon, got, want = run_i2c(h, 0)
    nl = long_lows(peer, STRETCH_NS)
    note(f"i2c_no_stretch: SCL lows >= {STRETCH_NS} ns: {nl} with stretch 0 (rx_i2c needs {N_STRETCH}); RX ok: "
         f"{got == want}")
    check(nl >= N_STRETCH, f"{nl} SCL low intervals >= {STRETCH_NS} ns < {N_STRETCH} (expected red)")


def t_od_contention(h):
    """K3-16 red case: VPIN_OD = 0 on the I2C pads: the chip drives 1 push-pull on open-drain lines"""
    peer, mon, got, want = run_i2c(h, 0, od=False)
    note("od_contention " + mon.verdict())
    check(not mon.errors, mon.verdict() + " (expected red)")


def t_od_x(h):
    """K3-16 red case: the bench puts X on open-drain line uio[3] (a peer driving X) for 10 cycles"""
    import padmon
    hif = h0.bringup(h)
    d = h.dut
    d.pad_mode.value = 0
    d.od_mask.value = 1 << 3
    mon = padmon.PadMonitor(d, 1 << 3, 0, "x")
    h.s_run(_start_mon, h, mon)

    async def inject():
        from cocotb.triggers import FallingEdge
        from cocotb.types import LogicArray
        await FallingEdge(d.clk)
        d.peer_pull_r.value = LogicArray("0000X000")
        for _ in range(10):
            await FallingEdge(d.clk)
        d.peer_pull_r.value = 0
        await FallingEdge(d.clk)
        return True
    h.s_run(inject)
    note("od_x " + mon.verdict())
    check(not mon.errors, mon.verdict() + " (expected red)")


TESTS = {"ff_payload": t_ff_payload, "hifclr_illegal_mask": t_hifclr_illegal_mask, "reccfg_illegal": t_reccfg_illegal,
         "mark_refused": t_mark_refused, "xfer_depth_from_param": t_xfer_depth_from_param, "reload": t_reload,
         "rx_uart": t_rx_uart, "rx_spi": t_rx_spi, "rx_i2c": t_rx_i2c, "od_contention": t_od_contention,
         "od_x": t_od_x, "spi_no_cs_name": t_spi_no_cs_name, "i2c_no_stretch": t_i2c_no_stretch}
EXPECT_RED = ("od_contention", "od_x", "spi_no_cs_name", "i2c_no_stretch")    # red cases: must FAIL


# ---------------------------------------------------------------- pin recorder (README §6: the adapter's check)
class PinRecorder:
    """The bench's own record of a run, for adapter.check (independent of the VCD): from the last rising clock edge
    at which the reset synchronizer's output rose (rs_sync_mon, isa §2.17), the outputs uo_out[6:0], uio_out, uio_oe
    in every cycle (read in ReadOnly after edge c) and every change of ui_lo / uio_ext (ps after that edge). A value
    with X or Z is recorded as None (the check then differs). Ends with the simulation."""

    def __init__(self, dut):
        self.dut = dut
        self.rec = None

    @staticmethod
    def _int(v):
        try:
            return int(v)
        except ValueError:
            return None

    async def clock(self):
        from cocotb.triggers import ReadOnly, RisingEdge
        from hostdrv import now_ps
        d = self.dut
        prev = 0
        while True:
            await RisingEdge(d.clk)
            await ReadOnly()
            rs = self._int(d.rs_sync_mon.value)
            if rs == 1 and prev != 1:
                self.rec = {"period_ps": h0_period_ps(), "origin_ps": now_ps(), "cycles": [], "inputs": [],
                            "inputs0": {"ui_lo": self._int(d.ui_lo.value), "uio_ext": self._int(d.uio_ext.value)}}
                self.last_in = dict(self.rec["inputs0"])
            prev = rs
            if self.rec is not None:
                c = len(self.rec["cycles"])
                uo = self._int(d.uo_out.value)
                self.rec["cycles"].append([c, None if uo is None else uo & 0x7F, self._int(d.uio_out.value),
                                           self._int(d.uio_oe.value)])

    async def inputs(self):
        from cocotb.triggers import First, ReadOnly
        from hostdrv import now_ps
        d = self.dut
        while True:
            await First(d.ui_lo.value_change, d.uio_ext.value_change)
            await ReadOnly()
            if self.rec is None:
                continue
            t = now_ps() - self.rec["origin_ps"]
            for n in ("ui_lo", "uio_ext"):
                v = self._int(getattr(d, n).value)
                if v != self.last_in[n]:
                    if t == 0:
                        self.rec["inputs0"][n] = v
                    else:
                        self.rec["inputs"].append([t, n, v])
                    self.last_in[n] = v


def h0_period_ps():
    """the chip clock period of this run (W7-A1c: measured by hostdrv.use_clock; the host's T equals it)"""
    import hostdrv
    if hostdrv.CLK_PS is None:
        raise RuntimeError("the chip clock was not measured")
    return hostdrv.CLK_PS


RECORDER = []


async def start_recorder(dut):
    import cocotb
    r = PinRecorder(dut)
    cocotb.start_soon(r.clock())
    cocotb.start_soon(r.inputs())
    RECORDER.append(r)
    return r


# ---------------------------------------------------------------- README §8: RTL speed with protocol firmware running
def speedfw_body(proto, target, gap=20000):
    """bring-up, the protocol's W3 firmware loaded and configured as in the rx tests (peers idle), START, then a NOP
    frame every `gap` cycles until `target` cycles after the reset release"""
    def body(h):
        hif = h0.bringup(h)
        if proto == "uart":
            uc = _proto()
            b = build_fw("uart_rx", "fw/uart/uart_rx.s")
            case = NS(clk=25, baud=1000000, nco_per=None, mut={}, parity="even", direction="rx", n=8)
            recs, y, tr = uc.host_config(case, b)
            load_fw(h, hif, b, recs, [(1, y), (2, tr)], [])
            h.dut.ui3_peer.value = 1
            h.dut.ui3_use.value = 1
        elif proto == "spi":
            _spi_setup(h, hif)
            h.dut.spi_miso.value = 1
        elif proto == "i2c":
            _i2c_setup(h, hif)
        else:
            raise ValueError(proto)
        hif.ctrl(0, hostif.START)
        n = 0
        r = h.rst_release
        while h.cyc() < r + target and n < target // gap + 10:
            hif.nop()
            h.s_until(min(h.cyc() + gap, r + target))
            n += 1
        return {"frames": n, "cycles_from_release": h.cyc() - r}
    return body

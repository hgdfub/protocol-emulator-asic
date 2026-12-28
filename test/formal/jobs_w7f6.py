"""W7-F6 job table (role 壬; test/formal/README.md section 15): N1-UART on the chip, harness C (props/n1uart.md).
Registered in jobs.py by one import line; run ONLY through test/formal/n1_run.py, which builds the N1 view (the product
chip under a generated top `ftop` with the scripted host, the harness and the checker props/n1uart_chk.sv). The N1
starts carry the key "n1" and no "frames" key, so run_formal.py alone stops every N1 job with a BUILD-ERROR.

Starts (v1:260 "装载后状态"): POSTLOAD_N1TX, POSTLOAD_N1RX. Frames from cycle 300 (reset released in cycle 2, the
256-cycle scrub over), every frame at the A.2.2 minimum timings (n1_run.py: CS_n falls in s, rising SCK in s+8+8i, high 4
cycles, MOSI changes 4 cycles after each rise, CS_n rises 5 cycles after the last rise, 8 cycles high between frames).
The start is the cycle in which CS_n falls for the first window frame (the CTRL START frame): every core HALTED, never
started. The scripted host keeps driving after the start (window frames; the driver window covers every job depth).
Firmware variants (minimum examples, design v1:258 "门槛边固件变体") are starts of their own with a changed image or
configuration; the RTL view is the product's.
"""
from jobs import job, SMT, SNAPSHOTS

BMC3 = "abc bmc3"


def words(ws):
    return [b for w in ws for b in (w >> 8, w & 0xFF)]


# isa §4.22 (isa:3666-3680): the 10-word transmit loop, then the R1 prologue at 0x0A: SETX vp0=1 (0xCA11), JMP 0x00
TX_PROG = [0xC600, 0x4510, 0xC810, 0x8008, 0x4000, 0xC400, 0xC004, 0x4000, 0xC811, 0x4000, 0xCA11, 0x0500]
# isa §10.6.6 (isa:9422-9454): the 31-word reference receive program
RX_PROG = [0x4A00, 0x6A10, 0x4000, 0x0A01, 0xD040, 0xD181, 0xCF04, 0x4000, 0xC520, 0xC007, 0xCF01, 0xAA00, 0xD000,
           0x7180, 0x4000, 0x2A11, 0xC680, 0xD040, 0xCF04, 0xBBFF, 0xA00E, 0x6580, 0xC015, 0xCE0F, 0xB3FE, 0x4580,
           0x261C, 0x4580, 0xC680, 0x4A00, 0x0501]
START0 = [0x30, 0x01]                                   # CTRL core0 START (A.6.5)
XFER_TX2 = [0x8C, 0x02, 0x00, 0x00, 0x00, 0x00]          # XFER tt = 0, rr = 3, n_tx = 2 (A.6.8); data bits from ftop


def tx_load(prog=TX_PROG, h=0x0700, per=0x0800, wrap=0x0900):
    return [
        [0x20, 0x02] + words([per, 0x0000, h, 0x0000]),  # WCFG core0 0x02-0x05: NCO_PER = P, NCO_H = H (isa §10.6.5)
        [0x20, 0x10] + words([wrap]),                     # WCFG core0 WRAP: WRAP_START 0x00, WRAP_END 0x09 (the loop)
        [0x23, 0x01] + words([0x0020]),                   # WCFG chip OSEL_UO_B: uo_out[4] <- code 1 = vpin (0,0)
        [0x23, 0x05] + words([0x0000]),                   # WCFG chip LISTEN_CTL: LISTEN_EN = 0
        [0x10, 0x00] + words(prog),                       # WPROG core0 pc 0
        [0x50, 0x03, 0x00, 0x0A],                         # WREG core0 PC = 0x0A (the R1 prologue)
    ]


def rx_load(h=0x0200, prog=RX_PROG, wrap=0x1001):
    return [
        [0x20, 0x00] + words([0x1000]),                                   # SHIFT_CTL: ISR_THR 16, LSB first, NOSTALL
        [0x20, 0x02] + words([0x0800, 0x0000, h, 0x0000, 0x0000]),        # NCO_PER = 8, NCO_H = H, NCO_CTL = 0
        [0x20, 0x08] + words([0x0002, 0x0001, 0x0000, 0x0000, 0x0000, 0x0020]),  # BE_CTL RX_EN, CRC_POLY 1, INIT 0,
                                                                          # XOROUT 0, RESID 0, BE_FMT 0x0020
        [0x20, 0x10] + words([wrap, 0x0330, 0x0000, 0x0008]),           # WRAP 0x01-0x10, VPIN_IN 0x0330, VPIN_OD 0,
                                                                          # BE_PINS VP_B = vp2
        [0x50, 0x01, 0x10, 0x00],                                         # WREG core0 Y = 0x1000
        [0x50, 0x02, 0x00, 0x08],                                         # WREG core0 TR = 8
        [0x10, 0x00] + words(prog),                                       # WPROG core0 pc 0
    ]


def n1snap(d, load, window, xfer=None):
    """d: "tx" or "rx"; load: frames before the start; window: frames after it (the first one's CS_n fall is the start
    cycle); xfer: index in window of the TX XFER frame whose data bytes 2-5 ftop drives with the free words."""
    return dict(n1=dict(dir=d, load=load, window=window, xfer=xfer, first=300))


# minimum examples ME_ONE (review F1, ruling W7-207): only the first frame. TX: the loop's wrap goes to a JMP-to-self at
# 0x0C after the first character (WRAP_START 0x0C), so W2 is never sent. RX: after the first PUSH ISR (0x10) the wrap
# goes to 0x1D, made a JMP-to-self, so word 2 is never pushed. Each must PASS at the old depths (610 / 296: the gap of
# F1) and FAIL on @N1-TXLIVE / @N1-RXLIVE at the raised depths.
TX_ME_ONE = TX_PROG + [0x050C]
RX_ME_ONE = list(RX_PROG)
RX_ME_ONE[0x1D] = 0x051D
TX_ME_STOP = list(TX_PROG)
TX_ME_STOP[8] = 0xC810  # minimum example: the stop bit driven 0 (SETV vp0=0 at 0x08)
SNAPSHOTS.update({
    "POSTLOAD_N1TX": n1snap("tx", tx_load(), [START0, XFER_TX2], xfer=1),
    "POSTLOAD_N1RX": n1snap("rx", rx_load(), [START0]),
    # minimum examples (firmware variants on the product view)
    "POSTLOAD_N1TX_ME_STOP": n1snap("tx", tx_load(prog=TX_ME_STOP), [START0, XFER_TX2], xfer=1),
    "POSTLOAD_N1RX_ME_H6": n1snap("rx", rx_load(h=0x0600), [START0]),   # ⌈H⌉ = 6 > 5: outside R1 (isa:9382-9384)
    "POSTLOAD_N1TX_ME_ONE": n1snap("tx", tx_load(prog=TX_ME_ONE, wrap=0x090C), [START0, XFER_TX2], xfer=1),
    "POSTLOAD_N1RX_ME_ONE": n1snap("rx", rx_load(prog=RX_ME_ONE, wrap=0x101D), [START0]),
})
TX, RX = "POSTLOAD_N1TX", "POSTLOAD_N1RX"
BTOR = "smtbmc boolector"
TXT = "N1-TXDATA|N1-TXFRAME|N1-TXLIVE"   # any N1 assertion of the direction (audits)
RXT = "N1-RXDATA|N1-RXLIVE|N1-RXOVR"


def n1(name, mode, depth, expect, init, *, free=False, drv=True, rom=False, shrink=False, rst_only=False, **kw):
    j = job(name, "w7f6", "chip", mode, depth, expect, init=init, props=(), timeout=kw.pop("timeout", 3600), **kw)
    j["n1"] = dict(free=free, drv=drv, rom=rom, shrink=shrink, rst_only=rst_only)
    return j


F6_JOBS = [
    # ---- step 2: small depths first (W定4): covers of the start, BMC from the start ----
    # v1:260 load comparison of each start: the start cover with the host script only (N1_LOADCMP: no free data, no
    # peer, no assumption); cover_assert on keeps the assertions' cone in the model (README 2.5, W7-F2 round 2)
    n1("n1tx_loadcmp_cover", "cover", 4, "cover", TX, defines=["N1_LOADCMP"], opts=("cover_assert on",)),
    n1("n1rx_loadcmp_cover", "cover", 4, "cover", RX, defines=["N1_LOADCMP"], opts=("cover_assert on",)),
    n1("n1tx_me_loadcmp_cover", "cover", 4, "cover", "POSTLOAD_N1TX_ME_STOP", defines=["N1_LOADCMP"],
       opts=("cover_assert on",)),
    n1("n1rx_me_loadcmp_cover", "cover", 4, "cover", "POSTLOAD_N1RX_ME_H6", defines=["N1_LOADCMP"],
       opts=("cover_assert on",)),
    n1("n1tx_bmc_s40", "bmc", 40, "pass", TX),
    n1("n1rx_bmc_s40", "bmc", 40, "pass", RX),
    n1("n1tx_bmc3_s40", "bmc", 40, "pass", TX, engine=BMC3),
    n1("n1rx_bmc3_s40", "bmc", 40, "pass", RX, engine=BMC3),
    # ---- step 3 (EFFORT.txt): probes (<= 15 min, past the START frame), then the required depths ----
    n1("n1tx_probe_bmc3", "bmc", 609, "pass", TX, engine=BMC3, timeout=900, label="probe: frames reached in 900 s"),
    n1("n1rx_probe_bmc3", "bmc", 296, "pass", RX, engine=BMC3, timeout=900, label="probe: frames reached in 900 s"),
    n1("n1tx_probe_smt", "bmc", 609, "pass", TX, timeout=900, label="probe: smtbmc steps reached in 900 s"),
    n1("n1rx_probe_smt", "bmc", 296, "pass", RX, timeout=900, label="probe: smtbmc steps reached in 900 s"),
    n1("n1rx_probe_bmc3_rom", "bmc", 296, "pass", RX, engine=BMC3, rom=True, timeout=900,
       label="probe: ROM-ised program store (v1:281 fallback (a))"),
    n1("n1rx_probe_btor", "bmc", 296, "pass", RX, engine=BTOR, timeout=900, label="probe: boolector"),
    # Depths (review F1, ruling W7-207; v1:260: the required depth is that of the shortest violating path, never
    # lowered). TX 628: W2's last SCK rise is in step 525, so @N1-TXLIVE for W2 first fails in step 627; the deepest
    # event of a correct chip, delivery 2 (step 608), is covered at depth - 1 = 627. RX 305: the peer may start in step
    # 133 (run w7f6-diag1, COVER-PEERSTART); frame 1 is taken in 133, frame 2 latched in 214 (uart_tx.v: 81 cycles per
    # frame), its stop bit begins in 287 (stopb in 286) and @N1-RXLIVE checks it in 303; that check is the deepest event
    # (COVER-N1_RX_LIVE2), covered at depth - 1 = 304, so the BMC depth is 305. (Earlier: TX 610, the delivery of W2
    # first possible in step 608, runs w7f6-d4a, -d6b, -d7b; RX 296, the owner's figure.)
    n1("n1tx_bmc3_610", "bmc", 610, "pass", TX, engine=BMC3, timeout=14000, label="superseded depth (F1)"),
    n1("n1tx_bmc3_628", "bmc", 628, "pass", TX, engine=BMC3, timeout=14000),
    n1("n1rx_bmc3_296", "bmc", 296, "pass", RX, engine=BMC3, timeout=14000, label="effort floor: abc bmc3 attempt"),
    n1("n1rx_bmc_btor_296", "bmc", 296, "pass", RX, engine=BTOR, timeout=14000, label="superseded depth (F1)"),
    n1("n1rx_bmc_btor_305", "bmc", 305, "pass", RX, engine=BTOR, timeout=14000),
    # every cover of the checker (the start, the judge's branches for frames 1 and 2, the deepest event) at depth - 1
    n1("n1tx_cover_609", "cover", 609, "cover", TX, timeout=14000, label="covers at the superseded depth - 1"),
    n1("n1tx_cover_627", "cover", 627, "cover", TX, timeout=14000, label="covers at depth - 1"),
    # smtbmc yices in cover mode: 15 min per step at step 150 (run w7f6-d4b, 154 steps in 14000 s); boolector reached
    # step 150 of the RX cover job in under 10 min (run w7f6-diag1)
    n1("n1tx_cover_627_btor", "cover", 627, "cover", TX, engine=BTOR, timeout=14000, label="covers at depth - 1"),
    n1("n1rx_cover_304", "cover", 304, "cover", RX, engine=BTOR, timeout=14000, label="covers at depth - 1"),
    # n1rx_cover_304 reached step 287 of 304 in 14000 s, 10 covers reached, WORD2 and LIVE2 not yet (run w7f6-r7):
    # three variants, each one 4 h segment: fallback (a) ROM (EFFORT.txt 3 (a)); the assertions kept in the cover model
    # (constraints on the earlier steps, as in bmc mode); both
    n1("n1rx_cover_304_rom", "cover", 304, "cover", RX, engine=BTOR, rom=True, timeout=14000,
       label="covers at depth - 1, fallback (a) ROM"),
    n1("n1rx_cover_304_ca", "cover", 304, "cover", RX, engine=BTOR, opts=("cover_assert on",), timeout=14000,
       label="covers at depth - 1, cover_assert on"),
    n1("n1rx_cover_304_rom_ca", "cover", 304, "cover", RX, engine=BTOR, rom=True, opts=("cover_assert on",),
       timeout=14000, label="covers at depth - 1, fallback (a) ROM, cover_assert on"),
    # all three variants also stopped at step 290-292 in 14000 s (runs w7f6-r19rom, -r19ca, -r19rom_ca): fallback (b),
    # a 15 min probe first (n1rx_probe_cover_shrink, compare the step reached with w7f6-r19rom at 15 min: step 205)
    n1("n1rx_probe_cover_shrink", "cover", 304, "cover", RX, engine=BTOR, rom=True, shrink=True, timeout=900,
       label="probe 900 s: covers, fallbacks (a) ROM and (b) shrink"),
    n1("n1rx_cover_304_shrink", "cover", 304, "cover", RX, engine=BTOR, rom=True, shrink=True, timeout=14000,
       label="covers at depth - 1, fallbacks (a) ROM and (b) shrink"),
    # diagnosis (review F1, ruling W7-207): the first step in which the peer may start (COVER-PEERSTART), for the RX
    # depth from the shortest violating path; a cover job of 150 steps, whose deeper covers are unreached (WRONG)
    n1("n1rx_diag_cover_150", "cover", 150, "cover", RX, engine=BTOR, label="diagnosis: step of COVER-PEERSTART"),
    # effort floor (W定9, EFFORT.txt): unbounded attempts, one each
    n1("n1tx_kind", "prove", 20, "pass", TX, timeout=3600, label="effort floor: smtbmc k-induction, k = 20"),
    n1("n1rx_kind", "prove", 20, "pass", RX, timeout=3600, label="effort floor: smtbmc k-induction, k = 20"),
    n1("n1tx_pdr", "prove", 628, "pass", TX, engine="abc pdr", timeout=3600, label="effort floor: abc pdr"),
    n1("n1rx_pdr", "prove", 305, "pass", RX, engine="abc pdr", timeout=3600, label="effort floor: abc pdr"),
    # ---- step 4: assume audit (W定5 (d)): drop each assumption in turn; each drop must give a counterexample ----
    n1("n1tx_audit_free", "bmc", 628, "fail", TX, free=True, tag=TXT, label="audit: start removed"),
    n1("n1tx_audit_nodrv", "bmc", 628, "fail", TX, drv=False, tag=TXT, label="audit: driver window removed"),
    # smtbmc with free host pins: step 65 in 3600 s (run w7f6-r4b); abc bmc3 attempts. vcd off: SBY's smtbmc replay of
    # an abc counterexample does not end in time (run w7f6-d4a), so a FAIL here has no trace and the runner says WRONG;
    # the abc frame of the failure is the evidence (logfile)
    n1("n1tx_audit_nodrv_bmc3", "bmc", 628, "fail", TX, engine=BMC3, drv=False, tag=TXT, opts=("vcd off",),
       label="audit: driver window removed, abc bmc3 (no trace)"),
    n1("n1rx_audit_nodrv_bmc3", "bmc", 305, "fail", RX, engine=BMC3, drv=False, tag=RXT, opts=("vcd off",),
       label="audit: driver window removed, abc bmc3 (no trace)"),
    # the start removed: smtbmc reached step 25 in 3600 s (run w7f6-r9); abc bmc3 attempts, no trace (as above)
    n1("n1tx_audit_free_bmc3", "bmc", 628, "fail", TX, engine=BMC3, free=True, tag=TXT, opts=("vcd off",),
       label="audit: start removed, abc bmc3 (no trace)"),
    n1("n1rx_audit_free_bmc3", "bmc", 305, "fail", RX, engine=BMC3, free=True, tag=RXT, opts=("vcd off",),
       label="audit: start removed, abc bmc3 (no trace)"),
    # RX driver window removed: no counterexample in 3600 s with abc bmc3 (run w7f6-r11) nor boolector (step 60, w7f6-r18);
    # one 4 h segment with abc bmc3
    n1("n1rx_audit_nodrv_bmc3_4h", "bmc", 305, "fail", RX, engine=BMC3, drv=False, tag=RXT, opts=("vcd off",),
       timeout=14000, label="audit: driver window removed, abc bmc3 (no trace), 4 h"),
    n1("n1rx_audit_free", "bmc", 305, "fail", RX, engine=BTOR, free=True, tag=RXT, label="audit: start removed"),
    n1("n1rx_audit_nodrv", "bmc", 305, "fail", RX, engine=BTOR, drv=False, tag=RXT,
       label="audit: driver window removed"),
    n1("n1rx_audit_nopeerstart", "bmc", 305, "fail", RX, engine=BTOR, defines=["N1_NO_PEERSTART"], tag=RXT,
       label="audit: @ASSUME-PEERSTART removed"),
    n1("n1rx_audit_nopeeraxi", "bmc", 305, "fail", RX, engine=BTOR, defines=["N1_NO_PEERAXI"], tag=RXT,
       timeout=14000, label="audit: @ASSUME-PEERAXI removed"),
    # ---- step 4: minimum examples (planted UART defects in the firmware, product RTL view): BMC must FAIL ----
    n1("n1tx_me_stop", "bmc", 628, "fail", "POSTLOAD_N1TX_ME_STOP", tag="N1-TXFRAME", label="minimum example: stop bit 0"),
    n1("n1rx_me_h6", "bmc", 305, "fail", "POSTLOAD_N1RX_ME_H6", engine=BTOR, tag="N1-RXDATA",
       label="minimum example: sample point H = 6"),
    # ME_ONE (review F1): only the first frame; PASS at the old depth (the gap), FAIL on the LIVE check at the new one
    n1("n1tx_me_one_610", "bmc", 610, "pass", "POSTLOAD_N1TX_ME_ONE", engine=BMC3, label="F1 gap: only W1 sent, depth 610"),
    # timeout 7200: at 3600 s smtbmc had found the failure in step 627 but not written the trace (run w7f6-r4b)
    n1("n1tx_me_one", "bmc", 628, "fail", "POSTLOAD_N1TX_ME_ONE", tag="N1-TXLIVE", timeout=7200,
       label="minimum example: only W1 sent"),
    n1("n1rx_me_one_296", "bmc", 296, "pass", "POSTLOAD_N1RX_ME_ONE", engine=BTOR, timeout=14000,
       label="F1 gap: only word 1 pushed, depth 296"),
    n1("n1rx_me_one", "bmc", 305, "fail", "POSTLOAD_N1RX_ME_ONE", engine=BTOR, tag="N1-RXLIVE", timeout=14000,
       label="minimum example: only word 1 pushed"),
    n1("n1tx_me1_loadcmp_cover", "cover", 4, "cover", "POSTLOAD_N1TX_ME_ONE", defines=["N1_LOADCMP"],
       opts=("cover_assert on",)),
    n1("n1rx_me1_loadcmp_cover", "cover", 4, "cover", "POSTLOAD_N1RX_ME_ONE", defines=["N1_LOADCMP"],
       opts=("cover_assert on",)),
    # ---- round 2 (docs/plans/w7-f6/ROUND2.md, ruling W7-244) ----
    # item 1: the TX audits with a trace. abc bmc3 found the first failing frame (start removed: 78, run w7f6-r16;
    # driver window removed: 114, w7f6-r11) without a trace; smtbmc boolector to a depth just past it (80, 116) writes
    # one. A 900 s probe of each first (UPDATE-20261215 item 2).
    n1("n1tx_probe_audit_free_btor", "bmc", 80, "fail", TX, engine=BTOR, free=True, tag=TXT, timeout=900,
       label="probe 900 s: audit start removed, boolector"),
    n1("n1tx_probe_audit_nodrv_btor", "bmc", 116, "fail", TX, engine=BTOR, drv=False, tag=TXT, timeout=900,
       label="probe 900 s: audit driver window removed, boolector"),
    n1("n1tx_audit_free_btor", "bmc", 80, "fail", TX, engine=BTOR, free=True, tag=TXT, timeout=14000,
       label="audit: start removed, boolector to 80 (abc frame 78)"),
    n1("n1tx_audit_nodrv_btor", "bmc", 116, "fail", TX, engine=BTOR, drv=False, tag=TXT, timeout=14000,
       label="audit: driver window removed, boolector to 116 (abc frame 114)"),
    # item 2: the RX driver-window audit, the predicted path checked directly (STATUS.txt "Round 2, item 2"). Each model
    # below is the audit model n1rx_audit_nodrv (every host pin free from the start) with fewer behaviours: the free
    # host of the audit can replay the script's pin values, so a counterexample here is one of the audit model.
    #   n1rx_audit_nodrv134: the script holds the CTRL START frame (134 cycles, CS_n high again in step 133), then
    #     every host pin is free;
    #   n1rx_audit_rst134: the script holds every pin for the whole window except rst_n, free from step 134 (the
    #     predicted action: a chip reset while frame 1 is under way).
    n1("n1rx_probe_nodrv134", "bmc", 230, "fail", RX, engine=BTOR, drv=134, tag=RXT, timeout=900,
       label="probe 900 s: driver window cut after the START frame"),
    n1("n1rx_probe_rst134", "bmc", 230, "fail", RX, engine=BTOR, drv=134, rst_only=True, tag=RXT, timeout=900,
       label="probe 900 s: rst_n free from step 134"),
    n1("n1rx_audit_nodrv134", "bmc", 230, "fail", RX, engine=BTOR, drv=134, tag=RXT, timeout=14000,
       label="audit: driver window cut after the START frame (sub-model of the audit)"),
    n1("n1rx_audit_rst134", "bmc", 230, "fail", RX, engine=BTOR, drv=134, rst_only=True, tag=RXT, timeout=14000,
       label="audit: rst_n free from step 134 (sub-model of the audit; the predicted path)"),
    # ruling W7-248 (review docs/plans/w7-f6rev/review-2.md G1): the RX covers of record ran with fallbacks (a) ROM and
    # (b) shrink (n1rx_cover_304_shrink, w7f6-r21); W定5 (c) asks for the positive result in the same job setting. The
    # RX BMC to 305 in that view (one <= 4 h job: a 900 s probe first in the same bm2 job, the full run only if the
    # probe reaches the step the unsubstituted probe reached, 223, w7f6-d4c). The unsubstituted 305 PASS (w7f6-r6) stays.
    n1("n1rx_probe_bmc_shrink", "bmc", 305, "pass", RX, engine=BTOR, rom=True, shrink=True, timeout=900,
       label="probe 900 s: RX BMC, fallbacks (a) ROM and (b) shrink"),
    n1("n1rx_bmc_btor_305_shrink", "bmc", 305, "pass", RX, engine=BTOR, rom=True, shrink=True, timeout=12400,
       label="RX BMC in the cover view: fallbacks (a) ROM and (b) shrink"),
    # ROM and SHRINK selection guards shown red (G1): cheap jobs of the two views, PASS with the runner as committed and
    # JOB-ERROR with staged-only mutants of n1_run.py (each mutant breaks one guard's selection; GUARDS.md G10)
    n1("n1rx_rom_s10", "bmc", 10, "pass", RX, rom=True, label="guard check: ROM view, depth 10"),
    n1("n1rx_shrink_s10", "bmc", 10, "pass", RX, rom=True, shrink=True, label="guard check: shrink view, depth 10"),
    # item 1, TX driver window: the boolector probe of the audit model reached step 46 of 116 in 900 s (run w7f6-r2p2;
    # 3.5 min for steps 39-44, the step cost doubling every few steps), so the full run is projected far over 4 h.
    # The predicted path checked directly in a sub-model (as for RX; STATUS "Round 2, item 1"): rst_n free from step
    # 135 (core0 has set the line high, uart_rx is armed); a chip reset drops uo_out[4] to 0, uart_rx takes a start
    # bit and samples a 0 stop bit: @N1-TXFRAME near step 215.
    n1("n1tx_audit_rst135", "bmc", 230, "fail", TX, engine=BTOR, drv=135, rst_only=True, tag=TXT, timeout=14000,
       label="audit: rst_n free from step 135 (sub-model of the driver-window audit)"),
]

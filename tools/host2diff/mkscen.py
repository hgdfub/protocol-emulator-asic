"""W7-D part 1 (role 乙): the closed scenario list of the two-host differential bench, written as Python so that the
CRC vectors and register words are computed, not typed. `python3 -I mkscen.py` prints the JSON block that
docs/plans/w7-d/SCENARIOS.md carries between its BEGIN/END markers; `--write FILE` replaces that block in FILE.
SCENARIOS.md is the normative copy (the bench and the second host read it, scen.py parses it); the offline test
checks that the block equals this script's output.

Step vocabulary and report formats: docs/plans/w7-d/HOST-API.md. Every value below is stated in isa.md Appendix A
terms; the spec line of each expectation is in the step's "note" (isa.md at w7 4d5de8f5)."""
import json
import sys

START, STOP, STEP, RESET, MODE_DRIVE, MODE_SHADOW = 1, 2, 3, 4, 5, 6
LOOP10 = [0xC600, 0x4510, 0xC810, 0x8008, 0x4000, 0xC400, 0xC004, 0x4000, 0xC811, 0x4000]   # isa:10747
ECHO = [0xC620, 0xC6A0, 0x0500]          # PULL X; PUSH X; JMP 0 (isa 4.11, 4.2): TX FIFO -> RX FIFO loopback
SLOWPUSH = [0xC6C0, 0xA401, 0x8028, 0xC003, 0x0500]   # PUSH Y; ADD Y,#1; LDI X,#40; DJNZ X,3; JMP 0 (one push ~45 cycles)
PARK = [0x0500]                          # JMP 0: a core that runs and never stalls
NOPS = [0x2500, 0x2500, 0x0502]          # NOP; NOP; JMP 2


def crc16(data, crc=0xFFFF):
    """CRC-16/IBM-3740 (isa:10731-10732)"""
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def crc_of(writes, crc=0xFFFF, depth=256):
    """HIF_CRC after accepted program words [(core, pc, [words])] (isa:10733-10736)"""
    for core, pc, words in writes:
        for j, w in enumerate(words):
            crc = crc16([core, (pc + j) % depth, w >> 8, w & 0xFF], crc)
    return crc


assert crc16(b"123456789") == 0x29B1                     # isa:10732
assert crc_of([(0, 0, [0x2500])]) == 0x7DD3                  # isa:10745
assert crc_of([(1, 0x10, [0xC600, 0x4510])]) == 0x90A8       # isa:10746
assert crc_of([(0, 0, LOOP10)]) == 0x2FC5                    # isa:10747


def M(mask, value):
    return {"mask": mask, "value": value}


def hx(bs):
    return bytes(bs).hex()


def s(do, note=None, **kw):
    d = {"do": do}
    if do in ("poll_busy", "poll_chain", "reset", "idle"):
        d["expect"] = "done"          # W7-D part 5 (review F4): procedure steps are judged too
    d.update(kw)
    if note:
        d["note"] = note
    return d


def frame(bs, cut=None, note=None, **kw):
    d = s("frame", note, mosi=hx(bs), **kw)
    if cut is not None:
        d["cut"] = cut
    return d


def read(ra, n, note=None, **kw):
    return s("read", note, ra=ra, n=n, **kw)


def BRINGUP():
    return [s("poll_busy", "A.13.1 step 3 (isa:10915)", max=32),
            s("param", "A.13.1 step 4, A.9 PARAM (isa:10916-10917, :10687)", expect="accepted"),
            read(0x38, 2, "A.9 ID_H, ID_L (isa:10685-10686)", expect="accepted"),
            s("hifclr", "A.13.1 step 5 (isa:10918)", m=0x9F, expect="accepted")]


def ERR(v, note="A.10.1 HIF_ERR (isa:10715-10727)"):
    return read(0x40, 1, note, expect="accepted", expect_data=[v])


def CRC(v, note="A.10.2 HIF_CRC (isa:10729-10747)"):
    return read(0x41, 1, note, expect="accepted", expect_data=[v])


def scenarios():
    S = []

    def add(sid, title, spec, steps):
        S.append({"id": sid, "title": title, "spec": spec, "steps": steps})

    # ---------------------------------------------------------------- S01
    add("s01_status_busy", "status byte during and after BUSY; NOP forms", "A.3.1, A.4, A.6.1, A.14 #1-#2", [
        frame([0x01], note="A.14 #1: 1-byte NOP during the scrub, S = C0 (isa:11027, :10240)", expect="short",
              expect_s=M(0xFF, 0xC0)),
        frame([0x01, 0x00], note="NOP during BUSY: ACK FE, never refused (isa:10253)", expect="accepted",
              expect_s=M(0xFF, 0xC0)),
        s("nop", "frame from step 216, still inside SCRUB_CYCLES = 256 (isa:10240)", expect="accepted",
          expect_s=M(0x40, 0x40)),
        s("poll_busy", "A.13.1 step 3", max=32),
        frame([0x01, 0x00], note="A.14 #2: link check after the scrub, 80 FE (isa:11028)", expect="accepted",
              expect_s=M(0xFF, 0x80)),
        frame([0x01, 0x00, 0x00, 0x00], note="NOP with two extra bytes (A.3.2 filler after the defined response)",
              expect="accepted"),
        frame([0x01, 0xFF], note="NOP's argument byte is don't-care (isa:10280)", expect="accepted"),
        read(0x31, 1, "CHIP_STAT after the scrub: OP_REJ, BUSY, LISTEN (ui_in[4] = 0), ATTN all 0 (isa:10679)",
             expect="accepted", expect_data=[0x0000]),
        read(0x42, 1, "REC_STAT after reset: STREAM recording (STATE 0), trace port off (isa:10696, :10778)",
             expect="accepted", expect_data=[M(0x0003, 0x0000)]),
    ])
    # ---------------------------------------------------------------- S02
    add("s02_read_map", "READ bursts over the read map, wrap and unused addresses", "A.6.2, A.9", BRINGUP() + [
        read(0x00, 11, "core 0 after reset: HALTED, RAN 0, DRIVE; FIFO_CNT 0; FLAGS 0 (isa:10661-10670); PIDREG"
             " (RA 0x0A) 0: reset value, written only by packet-mode receive, core 0 has not run (isa:10671, :641, :1399)",
             expect="accepted", expect_data=[0, None, None, None, None, None, None, None, 0, 0, 0]),
        read(0x0B, 5, "B+11..B+15 reserved, read 0 (isa:10672)", expect="accepted", expect_data=[0] * 5),
        read(0x30, 16, "chip block 0x30-0x3F; 0x37, 0x3C-0x3F unused (isa:10676-10688, :10655)", expect="accepted",
             expect_data=[0, 0, 0, 0, 0, 0, 0, 0, None, None, M(0xE00F, 0x2008), M(0x003F, 0x0029), 0, 0, 0, 0]),
        read(0x40, 8, "host_if block after HIFCLR 0x9F: HIF_ERR 0, HIF_CRC FFFF, REC_WCNT 0, REC_CFG0 0F14, REC_CFG1 0;"
             " 0x46-0x47 unused (isa:10694-10699, :10756)", expect="accepted",
             expect_data=[0, 0xFFFF, None, 0, 0x0F14, 0, 0, 0]),
        read(0xFE, 4, "word j is R[(RA + j) mod 256] (isa:10293-10294)", expect="accepted",
             expect_data=[0, 0, 0, None]),
        read(0x50, 2, "unused addresses read 0 (isa:10294)", expect="accepted", expect_data=[0, 0]),
        read(0x38, 0, "READ of no word: header and turnaround only", expect="accepted", expect_data=[]),
        read(0x10, 11, "core 1 block. CORE_STAT 0 after chip reset: HALTED, STEP 0, RAN 0, MODE DRIVE, unused bits 0"
             " (isa:10661, :629, :1399, :1354-1355, :10655); PIDREG (RA 0x1A) 0: reset value, written only by packet-mode"
             " receive, and core 1 has not run (isa:10671, :641, :1399); FIFO_CNT 0: FIFOs empty at reset (isa:10669,"
             " :644, :1399); FLAGS 0: TOUT, BITC, UNDERRUN, OVERRUN, ILL and the packet flags reset 0 and are written"
             " only by the running core or its engine (isa:10670, :633, :637, :642, :645, :1399)", expect="accepted",
             expect_data=[0, None, None, None, None, None, None, None, 0, 0, 0]),
        read(0x20, 11, "core 2 block. CORE_STAT 0 after chip reset: HALTED, STEP 0, RAN 0, MODE DRIVE, unused bits 0"
             " (isa:10661, :629, :1399, :1354-1355, :10655); FIFO_CNT 0, FLAGS 0, PIDREG (RA 0x2A) 0 as for core 1"
             " (isa:10669-10671, :633, :637, :641, :642, :644, :645, :1399)", expect="accepted",
             expect_data=[0, None, None, None, None, None, None, None, 0, 0, 0]),
    ])
    # ---------------------------------------------------------------- S03
    ill = []
    for c in (0x00, 0xFF, 0x09, 0x0F, 0x13, 0x24, 0x34, 0x41, 0x54, 0x60, 0xC0, 0x81, 0xBC):
        ill.append(frame([c, 0x00, 0x00], note=f"command byte 0x{c:02X} not in A.5 (isa:10269-10270, :10569)",
                         expect="illegal", expect_pos=0))
    args = [
        ([0x22, 0x40, 0x00, 0x00], 1, "WCFG a > 0x3F (isa:10328)"),
        ([0x30, 0x07, 0x00], 1, "CTRL core unit with SUB 0x07 (isa:10354)"),
        ([0x30, 0x00, 0x00], 1, "CTRL SUB 0x00"),
        ([0x33, 0x02, 0x00], 1, "CTRL chip unit with SUB 0x02 (only 0x01 is assigned, isa:10352)"),
        ([0x31, 0x11, 0x00], 1, "CTRL SUB 0x11: not in the table (isa:10354)"),
        ([0x40, 0x00, 0x00, 0x00], 2, "WEVT SET = CLR = 0 (isa:10365)"),
        ([0x04, 0x00, 0x00], 1, "HIFCLR M = 0 (isa:10447-10448)"),
        ([0x04, 0x20, 0x00], 1, "HIFCLR M[5] = 1"),
        ([0x04, 0xC1, 0x00], 1, "HIFCLR M[6] = 1"),
    ]
    for bs, pos, note in args:
        ill.append(frame(bs, note=note, expect="illegal", expect_pos=pos))
    for r0, r1, why in ((0x1F14, 0x0000, "REC_CFG0[15:12] != 0"), (0x0F16, 0x0000, "TRACE_W = 3"),
                        (0x0F14, 0x0200, "REC_CFG1[15:9] != 0"), (0x0F14, 0x001B, "PAIR_A = 13"),
                        (0x0F14, 0x01A1, "PAIR_B = 13"), (0x0F14, 0x0045, "PAIR_A = PAIR_B")):
        ill.append(frame([0x05, r0 >> 8, r0 & 0xFF, r1 >> 8, r1 & 0xFF, 0x00],
                         note=f"RECCFG {why}: illegal, nothing written (isa:10457-10459, :10765-10776)",
                         expect="illegal"))
    add("s03_illegal", "every class of illegal command byte and argument", "A.3.2, A.5, A.6.3-A.6.10, A.7 (H2)",
        BRINGUP() + ill + [
            ERR(0, "an illegal frame sets no error bit (H2, isa:10573-10579)"),
            CRC(0xFFFF, "an illegal frame does not change the CRC (isa:10576)"),
            read(0x44, 2, "REC_CFG0/1 unchanged by the illegal RECCFG frames (isa:10458-10459)", expect="accepted",
                 expect_data=[0x0F14, 0x0000]),
            read(0x30, 2, "EVT and CHIP_STAT: no OP was issued, so no OP_REJ (isa:10569)", expect="accepted",
                 expect_data=[0, 0]),
            s("nop", "S.ERR = 0 after illegal frames (isa:10234)", expect="accepted", expect_s=M(0x10, 0x00)),
        ])
    # ---------------------------------------------------------------- S04
    st = []
    busy_cases = [
        ([0x10, 0x00, 0x25, 0x00], "WPROG"), ([0x21, 0x00, 0x12, 0x34], "WCFG"), ([0x30, 0x01, 0x00], "CTRL START"),
        ([0x40, 0x01, 0x00, 0x00], "WEVT"), ([0x50, 0x00, 0x12, 0x34, 0x00], "WREG"), ([0x06, 0x00], "ARM")]
    for k, (bs, name) in enumerate(busy_cases):
        if k:
            st.append(s("reset", "board reset (A.13.1 step 2)"))
        st += [frame(bs, note=f"{name} in a frame that begins while BUSY: refused, MISO 00 to the end "
                     "(isa:10232, :10255-10266, :10570)", expect="refused", expect_s=M(0x40, 0x40)),
               s("poll_busy", "A.13.1 step 3", max=32),
               ERR(0x02, "BUSY_REF (bit 1), not ARM_REF, for a BUSY frame (isa:10720-10721)"),
               CRC(0xFFFF, "a refused WPROG writes nothing (isa:10311)"),
               read(0x00, 1, "core 0 still HALTED, RAN 0 (isa:10661)", expect="accepted", expect_data=[0]),
               read(0x30, 2, "EVT 0, no OP_REJ: no OP in a BUSY frame (isa:10650)", expect="accepted",
                    expect_data=[0, 0])]
    st += [s("reset", "board reset"),
           frame([0x8C, 0x02, 0x11, 0x11, 0x22, 0x22], note="XFER while BUSY: CNT = 00, nothing transferred, BUSY_REF "
                 "(isa:10398-10399); refused for the whole frame, read from S.BUSY (isa:10232; W7-D part 5 B.1)",
                 expect="refused", expect_s=M(0x40, 0x40)),
           s("poll_busy", "A.13.1 step 3", max=32),
           ERR(0x02), read(0x08, 1, "core 0 FIFO_CNT 0 (isa:10669)", expect="accepted", expect_data=[0]),
           s("reset", "board reset"),
           frame([0x22, 0x40, 0x00, 0x00], note="WCFG a > 0x3F while BUSY: refused and illegal: 0xFF after the "
                 "illegal byte, no refusal bit (isa:10184-10185, :10202-10204)", expect="illegal", expect_pos=1),
           s("poll_busy", "A.13.1 step 3", max=32),
           ERR(0x00, "a refused command with an illegal header sets nothing (isa:10203-10204)"),
           s("reset", "board reset"),
           frame([0x30, 0x07, 0x00], note="CTRL SUB 0x07 while BUSY: refused and illegal (isa:10354)",
                 expect="illegal", expect_pos=1),
           s("poll_busy", "A.13.1 step 3", max=32),
           ERR(0x00, "no refusal bit on an illegal header (isa:10203-10204)")]
    add("s04_refused_busy", "OP-issuing commands and ARM refused in a BUSY frame", "A.3.3, A.4, A.5, A.6.8, A.7, A.10.1",
        st)
    # ---------------------------------------------------------------- S05
    add("s05_busy_others", "commands that work while BUSY; BUSY sampled at the CS_n fall",
        "A.3.3, A.4, A.6.2, A.6.9, A.6.10, A.6.12", [
            read(0x31, 1, "READ works while BUSY (isa:10298); CHIP_STAT[1] BUSY = 1 (isa:10679), the word read whole "
                 "(isa:10294-10297)", expect="accepted", expect_s=M(0x40, 0x40), expect_data=[M(0x0002, 0x0002)]),
            s("reset", "board reset"),
            frame([0x07, 0x12, 0x34, 0x00], note="MARK works while BUSY: recording starts at reset release "
                  "(isa:10532)", expect="accepted", expect_s=M(0x40, 0x40)),
            s("poll_busy", "", max=32), ERR(0x00),
            s("reset", "board reset"),
            frame([0x05, 0x0F, 0x15, 0x00, 0x03, 0x00], note="RECCFG works while BUSY, never refused (isa:10457)",
                  expect="accepted", expect_s=M(0x40, 0x40)),
            s("poll_busy", "", max=32),
            read(0x44, 2, "REC_CFG0/1 written (isa:10698-10699)", expect="accepted", expect_data=[0x0F15, 0x0003]),
            s("reset", "board reset"),
            frame([0x04, 0x80, 0x00], note="HIFCLR works while BUSY, never refused (isa:10448)", expect="accepted",
                  expect_s=M(0x40, 0x40)),
            s("reset", "board reset"),
            s("idle", "the next frame falls while BUSY; its byte 0 completes after the scrub (isa:10200, :10240)",
              n=230),
            frame([0x21, 0x00, 0x12, 0x34], note="WCFG: BUSY is sampled when CS_n falls; refused for the whole frame "
                  "(isa:10200-10201)", expect="refused", expect_s=M(0x40, 0x40)),
            s("poll_busy", "", max=32),
            ERR(0x02, "BUSY_REF (isa:10720)"),
            read(0x31, 1, "no OP, no OP_REJ", expect="accepted", expect_data=[0]),
            s("reset", "board reset"),
            s("idle", "as above, XFER", n=230),
            frame([0x8C, 0x01, 0x11, 0x11], note="XFER in a frame that began while BUSY: CNT 00 (isa:10398), "
                  "refused (isa:10232; W7-D part 5 B.1)", expect="refused", expect_s=M(0x40, 0x40)),
            s("poll_busy", "", max=32),
            read(0x08, 1, "core 0 TX FIFO empty", expect="accepted", expect_data=[0]),
            ERR(0x02),
        ])
    # ---------------------------------------------------------------- S06
    c0 = crc_of([(0, 0, PARK)])
    c1 = crc_of([(1, 0, PARK)], c0)
    c2 = crc_of([(0, 0, [0x2500])], c1)
    add("s06_prog_refused", "WPROG to a core that is not HALTED (P5), also at the top PC 0xFF",
        "A.6.3, A.7, A.10.1, A.10.2, A.11 P5, A.14 #11", BRINGUP() + [
            s("param", "", expect="accepted"),
            s("wprog", "accepted while HALTED (isa:10310)", core=0, pc=0, words=PARK, expect="accepted"),
            s("ctrl", "START core 0 (isa:10346)", unit=0, sub=START, expect="accepted"),
            read(0x00, 1, "core 0 not HALTED, RAN = 1 (isa:10661)", expect="accepted",
                 expect_data=[M(0x0008, 0x0008)]),
            frame([0x10, 0x00, 0x12, 0x34], note="A.14 #11: WPROG to a running core: S 00 00 00 (isa:11037)",
                  expect="refused"),
            ERR(0x01, "PROG_REF (isa:10719)"),
            CRC(c0, "the refused word is not in the CRC (isa:10311, :10733-10734)"),
            s("hifclr", "", m=0x01, expect="accepted"),
            frame([0x10, 0xFF, 0x12, 0x34], note="PC 0xFF is legal at PCW = 8 (isa:543, :10308): refused, PROG_REF "
                  "(isa:10310-10311)", expect="refused"),
            ERR(0x01, "PROG_REF (isa:10719)"),
            s("hifclr", "", m=0x01, expect="accepted"),
            s("wprog", "core 1 is HALTED: accepted", core=1, pc=0, words=PARK, expect="accepted"),
            s("ctrl", "STOP core 0 (isa:10347)", unit=0, sub=STOP, expect="accepted"),
            read(0x00, 1, "core 0 HALTED, RAN = 1 (isa:10661)", expect="accepted", expect_data=[M(0x000B, 0x0008)]),
            s("wprog", "now accepted", core=0, pc=0, words=[0x2500], expect="accepted"),
            CRC(c2, "two accepted bursts after the first (isa:10733)"),
            ERR(0x00),
        ])
    # ---------------------------------------------------------------- S07
    add("s07_ctrl_wreg_wcfg_wevt", "CTRL, WREG, WCFG, WEVT accepted; boundary rejections (OP_REJ)",
        "A.6.4-A.6.7, A.7, A.8, A.9", BRINGUP() + [
            s("param", "", expect="accepted"),
            s("wcfg", "burst from a = 0x3F wraps to 0x00 (isa:10328); 0x3F is unused: OP_REJ (isa:10331)", unit=0,
              a=0x3F, words=[0x0000, 0x0000], expect="accepted"),
            read(0x31, 1, "CHIP_STAT.OP_REJ = 1 (isa:10679, :10571)", expect="accepted", expect_data=[M(1, 1)]),
            s("nop", "S.ERR = 1 (isa:10234)", expect="accepted", expect_s=M(0x10, 0x10)),
            s("wreg", "ERR_CLR (isa:10381-10382)", unit=3, idx=0, value=0x0001, expect="accepted"),
            read(0x31, 1, "OP_REJ cleared", expect="accepted", expect_data=[0]),
            s("wprog", "", core=0, pc=0, words=NOPS, expect="accepted"),
            s("wreg", "X (isa:10380)", unit=0, idx=0, value=0x1234, expect="accepted"),
            s("wreg", "Y", unit=0, idx=1, value=0xABCD, expect="accepted"),
            s("wreg", "TR", unit=0, idx=2, value=0x0055, expect="accepted"),
            s("wreg", "PC while HALTED", unit=0, idx=3, value=0x0000, expect="accepted"),
            s("wreg", "FLAG_CLR", unit=0, idx=4, value=0x0007, expect="accepted"),
            read(0x00, 5, "CORE_STAT, PC, X, Y, TR (isa:10661-10665)", expect="accepted",
                 expect_data=[0, 0, 0x1234, 0xABCD, 0x0055]),
            s("wreg", "unknown index: rejected (isa:10382-10383)", unit=0, idx=9, value=0, expect="accepted"),
            read(0x31, 1, "OP_REJ", expect="accepted", expect_data=[M(1, 1)]),
            s("wreg", "ERR_CLR", unit=3, idx=0, value=0x0001, expect="accepted"),
            s("wreg", "PC bits above PCW = 8 are ignored, not rejected (isa:10383-10384, :1333)", unit=0, idx=3, value=0x0101,
              expect="accepted"),
            read(0x01, 1, "PC = 0x01", expect="accepted", expect_data=[0x0001]),
            read(0x31, 1, "no OP_REJ", expect="accepted", expect_data=[0]),
            s("ctrl", "STEP core 0 (isa:10348)", unit=0, sub=STEP, expect="accepted"),
            read(0x00, 2, "HALTED after the step, RAN = 1, PC = 2 (isa:10661)", expect="accepted",
                 expect_data=[M(0x000B, 0x0008), 0x0002]),
            s("ctrl", "START core 0", unit=0, sub=START, expect="accepted"),
            s("ctrl", "START of a running core: rejected (isa:10346, :10571)", unit=0, sub=START, expect="accepted"),
            s("ctrl", "MODE <- SHADOW of a running core: rejected (isa:10351)", unit=0, sub=MODE_SHADOW,
              expect="accepted"),
            read(0x31, 1, "OP_REJ", expect="accepted", expect_data=[M(1, 1)]),
            s("wreg", "ERR_CLR", unit=3, idx=0, value=0x0001, expect="accepted"),
            s("ctrl", "STOP core 0", unit=0, sub=STOP, expect="accepted"),
            s("ctrl", "MODE <- SHADOW while HALTED (isa:10351)", unit=0, sub=MODE_SHADOW, expect="accepted"),
            read(0x00, 1, "MODE = SHADOW (isa:10661)", expect="accepted", expect_data=[M(0x0013, 0x0010)]),
            s("ctrl", "MODE <- DRIVE (isa:10350)", unit=0, sub=MODE_DRIVE, expect="accepted"),
            read(0x00, 1, "MODE = DRIVE", expect="accepted", expect_data=[M(0x0013, 0x0000)]),
            s("ctrl", "per-core RESET (isa:10349)", unit=0, sub=RESET, expect="accepted"),
            s("ctrl", "clear the divergence latch (isa:10352, A.14 #12)", unit=3, sub=1, expect="accepted"),
            s("wevt", "EVT <- (EVT & ~CLR) | SET (isa:10366)", set=0x81, clr=0x00, expect="accepted"),
            read(0x30, 1, "EVT (isa:10678)", expect="accepted", expect_data=[0x0081]),
            s("wevt", "set beats clear (isa:10366-10367)", set=0x02, clr=0x03, expect="accepted"),
            read(0x30, 1, "EVT", expect="accepted", expect_data=[0x0082]),
            s("wevt", "clear only", set=0x00, clr=0xFF, expect="accepted"),
            read(0x30, 1, "EVT", expect="accepted", expect_data=[0x0000]),
            s("wcfg", "chip unit: LISTEN_CTL (A.14 #8, isa:11034)", unit=3, a=0x05, words=[0x0000], expect="accepted"),
            s("wcfg", "core 1 configuration 0x07 is unused: rejected (isa:10331)", unit=1, a=0x07, words=[0x0001],
              expect="accepted"),
            read(0x31, 1, "OP_REJ", expect="accepted", expect_data=[M(1, 1)]),
            ERR(0x00),
            read(0x00, 11, "core 0 block at the end. CORE_STAT 0x0008: HALTED after the per-core RESET (isa:1350, :2407),"
                 " STEP 0 when HALTED (isa:1364-1368), RAN 1 since the accepted STEP, kept by RESET, cleared only by chip"
                 " reset (isa:1354-1355, :1350), MODE DRIVE since MODE <- DRIVE, kept by RESET (isa:1350, :2408);"
                 " unused bits 0 (isa:10661, :10655)", expect="accepted",
                 expect_data=[0x0008, None, None, None, None, None, None, None, None, None, None]),
        ])
    # ---------------------------------------------------------------- S08
    wrap_crc = crc_of([(2, 0xFF, [0x1111, 0x2222])])
    add("s08_crc", "HIF_CRC vectors, reset by HIFCLR M[7], partial and illegal words", "A.6.3, A.6.9, A.10.2, A.14 #4-#6",
        BRINGUP() + [
            s("param", "", expect="accepted"),
            CRC(0xFFFF, "none (isa:10744)"),
            s("wprog", "core 0, pc 0, 0x2500", core=0, pc=0, words=[0x2500], expect="accepted"),
            CRC(0x7DD3, "isa:10745"),
            s("hifclr", "M[7] = 1 resets the CRC (isa:10446-10447, :10736)", m=0x80, expect="accepted"),
            CRC(0xFFFF),
            frame([0x11, 0x10, 0xC6, 0x00, 0x45, 0x10], note="A.14 #5 (isa:11031)", expect="accepted"),
            CRC(0x90A8, "A.14 #6 (isa:11032, :10746)"),
            s("hifclr", "", m=0x80, expect="accepted"),
            s("wprog", "the 10-word loop (isa:10747)", core=0, pc=0, words=LOOP10, expect="accepted"),
            CRC(0x2FC5, "isa:10747"),
            s("hifclr", "", m=0x80, expect="accepted"),
            frame([0x10, 0x00, 0x25, 0x00, 0x12, 0x34], cut=40, note="cut in the second word: only the first word "
                  "counts (isa:10146, :10316, :10734)"),
            CRC(0x7DD3, "partial words do not count"),
            frame([0x13, 0x00, 0x25, 0x00], note="0x13 (core 3 has no program) is an illegal command byte: no CRC "
                  "update (isa:10269-10270, :10734)", expect="illegal", expect_pos=0),
            s("hifclr", "M[7] = 0 leaves the CRC (isa:10446)", m=0x1F, expect="accepted"),
            CRC(0x7DD3),
            s("hifclr", "", m=0x80, expect="accepted"),
            s("wprog", "address (PC + j) mod PROG_DEPTH (isa:10314)", core=2, pc=0xFF, words=[0x1111, 0x2222],
              expect="accepted"),
            CRC(wrap_crc, "pc 0xFF then 0x00 in the CRC input (PROG_DEPTH 256, isa:543, :10733-10734)"),
            ERR(0x00),
        ])
    # ---------------------------------------------------------------- S09
    add("s09_hif_err_bits", "every HIF_ERR bit set by its refusal and cleared by HIFCLR",
        "A.6.9, A.6.11-A.6.13, A.7, A.10.1", [
            frame([0x21, 0x00, 0x00, 0x00], note="BUSY frame: refused, BUSY_REF (isa:10720)", expect="refused"),
            s("poll_busy", "", max=32),
            s("param", "", expect="accepted"),
            s("arm", "STREAM recording (STATE 0): ARM_REF (isa:10470-10477, :10721)", expect="refused"),
            s("recclose", "STATE 0 -> 2 (isa:10541-10543)", expect="accepted"),
            s("recclose", "nothing recording: BOOT_REF (isa:10543, :10723)", expect="refused"),
            s("mark", "recorder not recording: MARK_REF, ACK 00 (isa:10529)", tag=0x1234, expect="refused"),
            s("wprog", "", core=0, pc=0, words=PARK, expect="accepted"),
            s("ctrl", "START core 0", unit=0, sub=START, expect="accepted"),
            frame([0x10, 0x00, 0x12, 0x34], note="PROG_REF (isa:10719)", expect="refused"),
            ERR(0x1F, "all five bits (isa:10717-10723)"),
            s("nop", "S.ERR (isa:10234), S.RECSTOP (isa:10235)", expect="accepted", expect_s=M(0x18, 0x18)),
            s("hifclr", "write 1 to clear (isa:10446)", m=0x01, expect="accepted"),
            ERR(0x1E),
            s("hifclr", "", m=0x06, expect="accepted"),
            ERR(0x18),
            s("hifclr", "", m=0x18, expect="accepted"),
            ERR(0x00),
            s("nop", "S.ERR = 0", expect="accepted", expect_s=M(0x10, 0x00)),
            s("arm", "RAN = 1 on core 0: ARM_REF (isa:10470-10471)", expect="refused"),
            ERR(0x04),
            s("hifclr", "M[4:0] and M[7] (isa:10918)", m=0x9F, expect="accepted"),
            ERR(0x00), CRC(0xFFFF),
        ])
    # ---------------------------------------------------------------- S10
    add("s10_xfer_halted", "XFER push into halted cores: CNT, effective counts, discarded words, long frames",
        "A.6.8, A.8 (rows 9-10), A.14 #9", BRINGUP() + [
            s("param", "", expect="accepted"),
            s("xfer", "tt = 0, rr = 3: CNT = {0, FIFO_DEPTH} (isa:10396-10397)", tt=0, rr=3, n_rx=0,
              tx=[0x1111, 0x2222], expect="accepted",
              expect_data={"cnt": 0x08, "eff_rx": 0, "eff_tx": 2, "rx": []}),
            read(0x08, 1, "TX FIFO count 2 (isa:10669)", expect="accepted", expect_data=[0x0002]),
            s("xfer", "7 offered, tx_free = 6: the 7th is discarded (isa:10408-10409)", tt=0, rr=3, n_rx=0,
              tx=[0x3333, 0x4444, 0x5555, 0x6666, 0x7777, 0x8888, 0x9999], expect="accepted",
              expect_data={"cnt": 0x06, "eff_rx": 0, "eff_tx": 6, "rx": []}),
            read(0x08, 1, "TX FIFO full", expect="accepted", expect_data=[0x0008]),
            s("xfer", "full: tx_free 0, nothing pushed (isa:10415)", tt=0, rr=3, n_rx=0, tx=[0xAAAA],
              expect="accepted", expect_data={"cnt": 0x00, "eff_rx": 0, "eff_tx": 0, "rx": []}),
            read(0x31, 1, "host_if never pushes into a full FIFO: no OP_REJ (isa:10415-10419)", expect="accepted",
                 expect_data=[0]),
            frame([0xAC, 0x02] + [0x5A, 0xA5] * 18, note="18 words clocked, n_tx = 2: two pushes, the rest discarded "
                  "(isa:10409, :10412-10414)", expect="accepted"),
            read(0x28, 1, "core 2 TX FIFO count 2", expect="accepted", expect_data=[0x0002]),
            s("xfer", "rr = 0 with an empty RX FIFO: rx_avail 0, MISO words 0000 (isa:10403-10407)", tt=3, rr=0,
              n_rx=3, tx=[], expect="accepted", expect_data={"cnt": 0x00, "eff_rx": 0, "eff_tx": 0, "rx": []}),
            frame([0xB0, 0xF0] + [0x00] * 30, note="n_rx = 15 from an empty FIFO: MISO 0000 (isa:10407)",
                  expect="accepted"),
            s("xfer", "tt = rr = 0 on a halted core: full duplex, nothing to pop (isa:10394)", tt=0, rr=0, n_rx=2,
              tx=[0xBBBB], expect="accepted", expect_data={"cnt": 0x00, "eff_rx": 0, "eff_tx": 0, "rx": []}),
            read(0x31, 1, "no OP_REJ", expect="accepted", expect_data=[0]),
            ERR(0x00),
        ])
    # ---------------------------------------------------------------- S11
    add("s11_xfer_echo", "XFER push and pop through a running loopback core; full duplex; two cores in one frame",
        "A.4 RXNE, A.6.8, A.14 #9", BRINGUP() + [
            s("param", "", expect="accepted"),
            s("wprog", "loopback on core 1: PULL X; PUSH X; JMP 0", core=1, pc=0, words=ECHO, expect="accepted"),
            s("ctrl", "START core 1", unit=1, sub=START, expect="accepted"),
            s("xfer", "push 3 words to core 1 (isa:10408)", tt=1, rr=3, n_rx=0, tx=[0x0101, 0x0202, 0x0303],
              expect="accepted", expect_data={"cnt": 0x08, "eff_rx": 0, "eff_tx": 3, "rx": []}),
            s("nop", "S.RXNE1 (isa:10237)", expect="accepted", expect_s=M(0x07, 0x02)),
            s("xfer", "pop 2 of 3 (isa:10400-10407)", tt=3, rr=1, n_rx=2, tx=[], expect="accepted",
              expect_data={"cnt": 0x30, "eff_rx": 2, "eff_tx": 0, "rx": [0x0101, 0x0202]}),
            s("xfer", "full duplex on core 1: pop 1, push 2 (isa:10394, :10410-10411)", tt=1, rr=1, n_rx=4,
              tx=[0x0404, 0x0505], expect="accepted",
              expect_data={"cnt": 0x18, "eff_rx": 1, "eff_tx": 2, "rx": [0x0303]}),
            s("idle", "the core moves the words", n=200),
            s("xfer", "full duplex: pop 2, push 3; pop of word j+1 4 cycles after the push of word j (isa:10410-10411)",
              tt=1, rr=1, n_rx=3, tx=[0x0606, 0x0707, 0x0808], expect="accepted",
              expect_data={"cnt": 0x28, "eff_rx": 2, "eff_tx": 3, "rx": [0x0404, 0x0505]}),
            s("idle", "", n=200),
            s("xfer", "two cores: TX core 0 (halted), RX core 1, C = 0x84 (isa:10435-10436, A.14 #9)", tt=0, rr=1,
              n_rx=8, tx=[0x1010, 0x2020], expect="accepted",
              expect_data={"cnt": 0x38, "eff_rx": 3, "eff_tx": 2, "rx": [0x0606, 0x0707, 0x0808]}),
            read(0x08, 1, "core 0 TX FIFO 2", expect="accepted", expect_data=[0x0002]),
            read(0x18, 1, "core 1 FIFOs empty", expect="accepted", expect_data=[0x0000]),
            s("nop", "RXNE clear", expect="accepted", expect_s=M(0x07, 0x00)),
            s("ctrl", "STOP core 1", unit=1, sub=STOP, expect="accepted"),
            read(0x10, 9, "core 1 block. CORE_STAT 0x0008: HALTED after STOP (isa:1348), STEP 0 when HALTED"
                 " (isa:1364-1368), RAN 1 since the accepted START (isa:1354-1355), MODE DRIVE, the reset value, never"
                 " changed (isa:1399); unused bits 0 (isa:10661, :10655)", expect="accepted",
                 expect_data=[0x0008, None, None, None, None, None, None, None, None]),
            read(0x31, 1, "no OP_REJ", expect="accepted", expect_data=[0]),
            ERR(0x00),
        ])
    # ---------------------------------------------------------------- S12
    add("s12_xfer_snapshot", "count snapshot at byte 0 while a core pushes; committed pop after an early CS_n rise",
        "A.6.8", BRINGUP() + [
            s("param", "", expect="accepted"),
            s("wprog", "core 2: PUSH Y; ADD Y,#1; LDI X,#40; DJNZ X,3; JMP 0 (one push about every 45 cycles)",
              core=2, pc=0, words=SLOWPUSH, expect="accepted"),
            s("ctrl", "START core 2", unit=2, sub=START, expect="accepted"),
            s("xfer", "rx_avail is the count when byte 0 completes; later pushes are not popped (isa:10396-10402)",
              tt=3, rr=2, n_rx=8, tx=[], expect="accepted"),
            s("xfer", "again", tt=3, rr=2, n_rx=8, tx=[], expect="accepted"),
            s("idle", "the RX FIFO fills, PUSH stalls (isa 4.11)", n=600),
            s("xfer", "a full FIFO: 8 words", tt=3, rr=2, n_rx=8, tx=[], expect="accepted"),
            frame([0xB8, 0x30, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00], cut=36,
                  note="cut inside word 1: words 0 and 1 are popped, word 1 is lost (isa:10404-10407, :10412-10413)"),
            s("xfer", "the next words", tt=3, rr=2, n_rx=2, tx=[], expect="accepted"),
            s("ctrl", "STOP core 2", unit=2, sub=STOP, expect="accepted"),
            read(0x20, 9, "core 2 block. CORE_STAT 0x0008: HALTED after STOP (isa:1348), STEP 0 when HALTED"
                 " (isa:1364-1368), RAN 1 since the accepted START (isa:1354-1355), MODE DRIVE, the reset value, never"
                 " changed (isa:1399); unused bits 0 (isa:10661, :10655)", expect="accepted",
                 expect_data=[0x0008, None, None, None, None, None, None, None, None]),
            read(0x31, 1, "no OP_REJ: never a pop from an empty FIFO (isa:10415)", expect="accepted",
                 expect_data=[0]),
        ])
    # ---------------------------------------------------------------- S13
    add("s13_frame_aborts", "frames cut by CS_n at every stage; the next frame is clean (H1)", "A.3.1 (H1), A.6",
        BRINGUP() + [
            frame([0x10, 0x00, 0x25, 0x00, 0x12, 0x34], cut=40, note="WPROG cut in its second word (isa:10316)"),
            frame([0x50, 0x00, 0x12, 0x34, 0x00], cut=20, note="WREG cut in its header: no OP (isa:10157-10158)"),
            frame([0x02, 0x38, 0x00, 0x00, 0x00], cut=5, note="READ cut in byte 0"),
            frame([0x21, 0x05, 0x00, 0x00], cut=31, note="WCFG cut one bit before its first word ends"),
            frame([0x30, 0x01, 0x00], cut=15, note="CTRL START cut one bit before SUB ends: no OP"),
            frame([0x04, 0x9F, 0x00], cut=15, note="HIFCLR cut before M ends: no action (isa:10449)"),
            frame([0x05, 0x0F, 0x15, 0x00, 0x00, 0x00], cut=39, note="RECCFG cut before R1L ends: nothing written"),
            frame([0x40, 0x01, 0x00, 0x00], cut=23, note="WEVT cut before CLR ends"),
            frame([0x01], cut=3, note="NOP cut after 3 bits"),
            s("nop", "the next frame starts clean (H1, isa:10145-10146)", expect="accepted"),
            read(0x38, 2, "", expect="accepted"),
            CRC(0x7DD3, "only the complete WPROG word counts (isa:10316, :10734)"),
            read(0x44, 1, "REC_CFG0 unchanged", expect="accepted", expect_data=[0x0F14]),
            read(0x30, 1, "EVT unchanged", expect="accepted", expect_data=[0]),
            read(0x00, 3, "core 0 HALTED; X unchanged", expect="accepted", expect_data=[0, None, 0]),
            ERR(0x00),
            s("wreg", "a frame right after a cut works", unit=0, idx=0, value=0x5555, expect="accepted"),
            read(0x02, 1, "X", expect="accepted", expect_data=[0x5555]),
        ])
    # ---------------------------------------------------------------- S14
    add("s14_reccfg", "RECCFG legal writes and read-back; an illegal R1 writes neither register (H2)",
        "A.6.10, A.10.3, A.11 H2", BRINGUP() + [
            read(0x44, 2, "reset values 0F14, 0000 (isa:10756, :10767)", expect="accepted",
                 expect_data=[0x0F14, 0x0000]),
            s("reccfg", "pair 2/3 enabled, P_STREAM 13 (isa:10763, :10771-10774)", r0=0x0F54, r1=0x0065,
              expect="accepted"),
            read(0x44, 2, "", expect="accepted", expect_data=[0x0F54, 0x0065]),
            frame([0x05, 0x0F, 0x14, 0x02, 0x00, 0x00], note="legal R0, illegal R1: nothing written (A.11 H2 minimal "
                  "example, isa:10797-10798)", expect="illegal"),
            read(0x44, 2, "both unchanged", expect="accepted", expect_data=[0x0F54, 0x0065]),
            frame([0x05, 0x0E, 0x00, 0x00, 0x1B, 0x00], note="PAIR_A 13: illegal", expect="illegal"),
            frame([0x05, 0x0F, 0x14, 0x00, 0x45, 0x00], note="PAIR_A = PAIR_B: illegal", expect="illegal"),
            read(0x44, 2, "", expect="accepted", expect_data=[0x0F54, 0x0065]),
            s("reccfg", "all fields 0 is legal (isa:10760-10765)", r0=0x0000, r1=0x0000, expect="accepted"),
            read(0x44, 2, "", expect="accepted", expect_data=[0x0000, 0x0000]),
            s("reccfg", "PAIR_EN = 0 ignores the indices (isa:10776)", r0=0x0F14, r1=0x01BA, expect="accepted"),
            read(0x44, 2, "", expect="accepted", expect_data=[0x0F14, 0x01BA]),
            s("reccfg", "restore", r0=0x0F14, r1=0x0000, expect="accepted"),
            ERR(0x00),
        ])
    # ---------------------------------------------------------------- S15
    add("s15_stream_mark_close", "MARK, RECCLOSE, ARM and RDBOOT against the STREAM tape",
        "A.6.11-A.6.14, A.10.3 states", BRINGUP() + [
            s("param", "", expect="accepted"),
            s("mark", "recording: accepted (isa:10527-10528)", tag=0x1234, expect="accepted"),
            read(0x42, 1, "STATE 0 (isa:10696)", expect="accepted", expect_data=[M(0x0003, 0x0000)]),
            frame([0x03, 0x00, 0x00, 0x00, 0x00, 0x00], note="RDBOOT while STATE != 3: ACK 00, MISO 00, no error bit "
                  "(isa:10556-10558)", expect="refused"),
            s("arm", "tape recording: ARM_REF (isa:10472-10475)", expect="refused"),
            s("recclose", "STATE 0 -> 2 (isa:10541-10543)", expect="accepted"),
            read(0x42, 1, "STATE 2, RECSTOP (isa:10780-10781)", expect="accepted", expect_data=[M(0x0003, 0x0002)]),
            s("nop", "S.RECSTOP = 1 (isa:10235)", expect="accepted", expect_s=M(0x08, 0x08)),
            s("mark", "not recording: refused (isa:10529)", tag=0x5678, expect="refused"),
            s("recclose", "not recording: BOOT_REF (isa:10543)", expect="refused"),
            s("arm", "trace port off: the chain does not drain, ARM_REF (isa:10479-10483)", expect="refused"),
            frame([0x03, 0x00, 0x00, 0x00, 0x00, 0x00], note="RDBOOT in STATE 2: refused, no bit (isa:10556)",
                  expect="refused"),
            ERR(0x1C, "ARM_REF, MARK_REF, BOOT_REF; nothing for RDBOOT (isa:10720-10723)"),
        ])
    # ---------------------------------------------------------------- S16
    trace_r0 = 1 | (2 << 1) | (1 << 3) | (4 << 6) | (7 << 9)    # TRACE_EN, W = 4, k_trace = 1, reset P values
    assert trace_r0 == 0x0F0D
    osel_a = 15 | (16 << 5) | (17 << 10)                         # FRAME, TRACE[0], TRACE[1] on uo_out[0..2]
    osel_b = 18 | (19 << 5)                                      # TRACE[2], TRACE[3] on uo_out[3..4]
    prep = [s("param", "", expect="accepted"),
            s("reccfg", "TRACE_EN = 1, W = 4, k_trace = 1 (A.13.1 BOOT capture, isa:10938-10939, :10760-10763)",
              r0=trace_r0, r1=0x0000, expect="accepted"),
            s("wcfg", "chip OSEL_UO_A/B: FRAME, TRACE[0..3] on uo_out[0..4] (codes 15-19, isa:1294-1304)", unit=3,
              a=0x00, words=[osel_a, osel_b], expect="accepted"),
            s("recclose", "close the STREAM tape (isa:10944)", expect="accepted"),
            s("poll_chain", "READ REC_STAT until CHAIN_EMPTY = 1 (isa:10944-10945)", max=64),
            s("wcfg", "restore the output selects before ARM (isa:10945-10948)", unit=3, a=0x00,
              words=[0x0000, 0x0000], expect="accepted")]
    add("s16_boot_capture", "BOOT capture: ARM accepted, MARK, HOST_OP records, RECCLOSE, RDBOOT of the closed tape",
        "A.6.11-A.6.14, A.13.1 BOOT capture", BRINGUP() + prep + [
            s("wprog", "core 0: NOP; NOP; JMP 2", core=0, pc=0, words=NOPS, expect="accepted"),
            s("arm", "STATE 2, CHAIN_EMPTY = 1, RAN = 0: accepted (isa:10470-10474)", expect="accepted"),
            read(0x42, 1, "STATE 1 (isa:10778-10780)", expect="accepted", expect_data=[M(0x0003, 0x0001)]),
            frame([0x03, 0x00, 0x00, 0x00, 0x00, 0x00], note="RDBOOT while BOOT recording: refused, no bit "
                  "(isa:10556)", expect="refused"),
            s("mark", "BOOT recording: accepted", tag=0xBEEF, expect="accepted"),
            s("ctrl", "START core 0 (a HOST_OP record)", unit=0, sub=START, expect="accepted"),
            s("wevt", "a HOST_OP record", set=0x01, clr=0x00, expect="accepted"),
            s("recclose", "STATE 1 -> 3 (isa:10542-10543)", expect="accepted"),
            s("poll_chain", "closing words in the SRAM (isa:10556)", max=64),
            read(0x42, 1, "STATE 3, CHAIN_EMPTY (isa:10696)", expect="accepted", expect_data=[M(0x000B, 0x000B)]),
            s("rdboot_tape", "READ REC_WCNT, then RDBOOT from 0 for REC_WCNT words (isa:10948-10949)",
              expect="accepted"),
            s("rdboot", "two words from 0 again: repeated reads are identical (isa:10562-10563)", a=0x0000, n=2,
              expect="accepted"),
            s("rdboot", "beyond REC_WCNT: 0000 (isa:10559-10561)", a=0x01F0, n=3, expect="accepted",
              expect_data=[0, 0, 0]),
            s("rdboot", "from 0xFFFF: no wrap into the written range (isa:10559-10560)", a=0xFFFF, n=3,
              expect="accepted", expect_data=[0, 0, 0]),
            s("arm", "RAN = 1 on core 0: ARM_REF (isa:10470-10471)", expect="refused"),
            ERR(0x04),
            s("ctrl", "STOP core 0", unit=0, sub=STOP, expect="accepted"),
        ])
    # ---------------------------------------------------------------- S17
    add("s17_boot_rearm", "BOOT tape closed, read back, re-ARM before any START", "A.6.11 re-ARM, A.6.13, A.6.14",
        BRINGUP() + prep + [
            s("arm", "accepted", expect="accepted"),
            s("mark", "", tag=0x0001, expect="accepted"),
            s("recclose", "STATE 3", expect="accepted"),
            s("poll_chain", "", max=64),
            s("rdboot_tape", "", expect="accepted"),
            s("arm", "re-ARM from STATE 3 with CHAIN_EMPTY = 1 and RAN = 0 (isa:10509-10511)", expect="accepted"),
            read(0x42, 2, "STATE 1; REC_WCNT restarts (isa:10511-10512, :10697)", expect="accepted",
                 expect_data=[M(0x0003, 0x0001), None]),
            s("mark", "", tag=0x0002, expect="accepted"),
            s("recclose", "", expect="accepted"),
            s("poll_chain", "", max=64),
            s("rdboot_tape", "the new tape", expect="accepted"),
            ERR(0x00),
        ])
    # ---------------------------------------------------------------- S18
    img_a = {"core": 0, "pc": 0, "words": LOOP10, "cfg": [[0x10, [0x0900]]], "regs": [[1, 0x0004]]}
    img_b = {"core": 1, "pc": 0x10, "words": [0xC600, 0x4510]}
    add("s18_reload", "A.13.1 bring-up and load (steps 2-9) with the write-log CRC check, then a reload (K3-17)",
        "A.10.2, A.13.1", [
            s("load", "session A: LOOP10 on core 0, WRAP, Y, a chip select, START (isa:10903-10929)", images=[img_a],
              chip_cfg=[[0x00, [0x0001]]], shadow=[], start=[0], release_listen=False, expect="done",
              expect_data={"crc": 0x2FC5, "design_id": None, "fifo_depth": None, "pcw": 8, "frames": None}),
            read(0x00, 1, "core 0 running, RAN = 1", expect="accepted", expect_data=[M(0x0008, 0x0008)]),
            s("load", "session B after a new reset: 2 words on core 1 at pc 0x10 (isa:10746)", images=[img_b],
              chip_cfg=[], shadow=[], start=[], release_listen=True, expect="done",
              expect_data={"crc": 0x90A8, "design_id": None, "fifo_depth": None, "pcw": 8, "frames": None}),
            read(0x00, 1, "core 0 HALTED with RAN = 0 after the reset (isa:10661)", expect="accepted",
                 expect_data=[0]),
            CRC(0x90A8), ERR(0x00),
            read(0x31, 1, "LISTEN released by WCFG chip 0x05 = 0 (isa:10929)", expect="accepted", expect_data=[0]),
        ])
    # ---------------------------------------------------------------- S19
    ff_crc = crc_of([(0, 0, [0xFFFF, 0x5A5A, 0x0000])])
    add("s19_ff_payload", "0x00, 0x5A and 0xFF are data inside READ, WPROG and XFER payloads", "A.3.2, A.6.2, A.6.8",
        BRINGUP() + [
            s("param", "", expect="accepted"),
            s("wreg", "X = FF5A", unit=0, idx=0, value=0xFF5A, expect="accepted"),
            s("wreg", "Y = 00FF", unit=0, idx=1, value=0x00FF, expect="accepted"),
            read(0x02, 2, "data bytes FF and 5A are data (isa:10180-10184)", expect="accepted",
                 expect_data=[0xFF5A, 0x00FF]),
            s("hifclr", "", m=0x80, expect="accepted"),
            s("wprog", "words FFFF, 5A5A, 0000 (isa:10303-10305)", core=0, pc=0, words=[0xFFFF, 0x5A5A, 0x0000],
              expect="accepted"),
            CRC(ff_crc),
            s("wprog", "loopback on core 1", core=1, pc=0, words=ECHO, expect="accepted"),
            s("ctrl", "", unit=1, sub=START, expect="accepted"),
            s("xfer", "push FFFF, 00FF, 5A5A", tt=1, rr=3, n_rx=0, tx=[0xFFFF, 0x00FF, 0x5A5A], expect="accepted",
              expect_data={"cnt": 0x08, "eff_rx": 0, "eff_tx": 3, "rx": []}),
            s("idle", "", n=100),
            s("xfer", "pop them: MISO words hold FF bytes (isa:10403)", tt=3, rr=1, n_rx=3, tx=[], expect="accepted",
              expect_data={"cnt": 0x30, "eff_rx": 3, "eff_tx": 0, "rx": [0xFFFF, 0x00FF, 0x5A5A]}),
            s("hifclr", "", m=0x80, expect="accepted"),
            CRC(0xFFFF, "READ data FF FF"),
            ERR(0x00),
        ])
    # ---------------------------------------------------------------- S20
    add("s20_status_bits", "status byte bits ERR (OP_REJ, ILL), RECSTOP, RXNE0-2", "A.4", BRINGUP() + [
        s("param", "", expect="accepted"),
        s("nop", "S = 80 after the bring-up (isa:10231-10238)", expect="accepted", expect_s=M(0xFF, 0x80)),
        s("wcfg", "unused address: OP_REJ (isa:10331)", unit=0, a=0x07, words=[0x0000], expect="accepted"),
        s("nop", "S.ERR from OP_REJ (isa:10234)", expect="accepted", expect_s=M(0xFF, 0x90)),
        s("wreg", "ERR_CLR", unit=3, idx=0, value=1, expect="accepted"),
        s("nop", "", expect="accepted", expect_s=M(0xFF, 0x80)),
        s("wprog", "loopback core 0", core=0, pc=0, words=ECHO, expect="accepted"),
        s("wprog", "loopback core 1", core=1, pc=0, words=ECHO, expect="accepted"),
        s("wprog", "loopback core 2", core=2, pc=0, words=ECHO, expect="accepted"),
        s("ctrl", "", unit=0, sub=START, expect="accepted"),
        s("ctrl", "", unit=1, sub=START, expect="accepted"),
        s("ctrl", "", unit=2, sub=START, expect="accepted"),
        s("xfer", "", tt=2, rr=3, n_rx=0, tx=[0x0002], expect="accepted"),
        s("nop", "RXNE2 (isa:10236)", expect="accepted", expect_s=M(0x07, 0x04)),
        s("xfer", "", tt=0, rr=3, n_rx=0, tx=[0x0000], expect="accepted"),
        s("nop", "RXNE0, RXNE2 (isa:10236-10238)", expect="accepted", expect_s=M(0x07, 0x05)),
        s("xfer", "", tt=1, rr=3, n_rx=0, tx=[0x0001], expect="accepted"),
        s("nop", "RXNE0-2", expect="accepted", expect_s=M(0x07, 0x07)),
        s("xfer", "", tt=3, rr=2, n_rx=1, tx=[], expect="accepted",
          expect_data={"cnt": 0x10, "eff_rx": 1, "eff_tx": 0, "rx": [0x0002]}),
        s("nop", "", expect="accepted", expect_s=M(0x07, 0x03)),
        s("ctrl", "", unit=2, sub=STOP, expect="accepted"),
        s("wprog", "core 2: an illegal word (0x0000, isa:4.2 last note)", core=2, pc=0, words=[0x0000],
          expect="accepted"),
        s("wreg", "core 2 PC 0", unit=2, idx=3, value=0, expect="accepted"),
        s("ctrl", "STEP core 2 onto the illegal word: ILL (isa:10234)", unit=2, sub=STEP, expect="accepted"),
        s("nop", "S.ERR from ILL", expect="accepted", expect_s=M(0x10, 0x10)),
        read(0x29, 1, "core 2 FLAGS.ILL (isa:10670)", expect="accepted", expect_data=[M(0x0010, 0x0010)]),
        s("wreg", "FLAG_CLR ILL (isa:10381)", unit=2, idx=4, value=0x0004, expect="accepted"),
        s("nop", "", expect="accepted", expect_s=M(0x10, 0x00)),
        s("recclose", "", expect="accepted"),
        s("nop", "S.RECSTOP (isa:10235)", expect="accepted", expect_s=M(0x08, 0x08)),
    ])
    # ---------------------------------------------------------------- S21 (W7-D part 5, review F3)
    add("s21_boot_ops", "BOOT tape with OPs to cores 1 and 2 (WREG, CTRL STEP/MODE/RESET, WCFG) and XFER pops",
        "A.6.4, A.6.5, A.6.7, A.6.8, A.6.11-A.6.14, tape.md 5.5", BRINGUP() + prep + [
            s("wprog", "core 0: loopback PULL X; PUSH X; JMP 0", core=0, pc=0, words=ECHO, expect="accepted"),
            s("wprog", "core 1: NOP; NOP; JMP 2", core=1, pc=0, words=NOPS, expect="accepted"),
            s("wprog", "core 2: NOP; NOP; JMP 2", core=2, pc=0, words=NOPS, expect="accepted"),
            s("arm", "RAN = 0 on every core: accepted (isa:10470-10474)", expect="accepted"),
            s("mark", "", tag=0x0021, expect="accepted"),
            s("wreg", "core 1 X (a HOST_OP record, type 6)", unit=1, idx=0, value=0x1234, expect="accepted"),
            s("wreg", "core 1 PC 0", unit=1, idx=3, value=0x0000, expect="accepted"),
            s("ctrl", "STEP core 1 (isa:10348)", unit=1, sub=STEP, expect="accepted"),
            s("ctrl", "MODE <- SHADOW core 1 while HALTED (isa:10351)", unit=1, sub=MODE_SHADOW, expect="accepted"),
            s("ctrl", "MODE <- DRIVE core 1 (isa:10350)", unit=1, sub=MODE_DRIVE, expect="accepted"),
            s("ctrl", "per-core RESET core 1 (isa:10349)", unit=1, sub=RESET, expect="accepted"),
            s("wreg", "core 2 Y", unit=2, idx=1, value=0x5678, expect="accepted"),
            s("wcfg", "core 2 CRC_POLY (configuration 0x09, any value, isa:1256)", unit=2, a=0x09, words=[0x1021],
              expect="accepted"),
            s("ctrl", "STEP core 2", unit=2, sub=STEP, expect="accepted"),
            s("ctrl", "MODE <- SHADOW core 2", unit=2, sub=MODE_SHADOW, expect="accepted"),
            s("ctrl", "MODE <- DRIVE core 2", unit=2, sub=MODE_DRIVE, expect="accepted"),
            s("ctrl", "per-core RESET core 2", unit=2, sub=RESET, expect="accepted"),
            s("ctrl", "START core 0 (loopback)", unit=0, sub=START, expect="accepted"),
            s("xfer", "push 2 words to core 0", tt=0, rr=3, n_rx=0, tx=[0x1111, 0x2222], expect="accepted",
              expect_data={"cnt": 0x08, "eff_rx": 0, "eff_tx": 2, "rx": []}),
            s("idle", "the loopback moves the words", n=200),
            s("xfer", "pop 1 from core 0 (rr = 0)", tt=3, rr=0, n_rx=1, tx=[], expect="accepted",
              expect_data={"cnt": 0x20, "eff_rx": 1, "eff_tx": 0, "rx": [0x1111]}),
            s("xfer", "tt = 2, rr = 0: push to core 2 (halted), pop from core 0", tt=2, rr=0, n_rx=1, tx=[0x3333],
              expect="accepted", expect_data={"cnt": 0x18, "eff_rx": 1, "eff_tx": 1, "rx": [0x2222]}),
            s("xfer", "tt = 2, rr = 1: core 1 RX FIFO empty", tt=2, rr=1, n_rx=1, tx=[0x4444], expect="accepted",
              expect_data={"cnt": 0x07, "eff_rx": 0, "eff_tx": 1, "rx": []}),
            s("recclose", "STATE 1 -> 3", expect="accepted"),
            s("poll_chain", "", max=64),
            read(0x42, 1, "STATE 3, CHAIN_EMPTY", expect="accepted", expect_data=[M(0x000B, 0x000B)]),
            s("rdboot_tape", "the tape: HOST_OP records of every OP above (tape.md 5.5)", expect="accepted"),
            s("ctrl", "STOP core 0", unit=0, sub=STOP, expect="accepted"),
            read(0x28, 1, "core 2 TX FIFO: 2 words (0x3333, 0x4444)", expect="accepted",
                 expect_data=[M(0x000F, 0x0002)]),
            read(0x31, 1, "no OP_REJ", expect="accepted", expect_data=[0]),
            ERR(0x00),
        ])
    return S


BEGIN = "<!-- BEGIN SCENARIOS JSON (generated by tools/host2diff/mkscen.py; do not edit by hand) -->"
END = "<!-- END SCENARIOS JSON -->"


def block():
    body = json.dumps(scenarios(), indent=1, sort_keys=True)
    return BEGIN + "\n```json\n" + body + "\n```\n" + END


def main(argv):
    if argv[1:2] == ["--write"] and len(argv) == 3:
        path = argv[2]
        with open(path) as f:
            text = f.read()
        if text.count(BEGIN) != 1 or text.count(END) != 1:
            sys.exit(f"{path}: the BEGIN/END markers must appear once each")
        a, rest = text.split(BEGIN)
        _, b = rest.split(END)
        with open(path, "w") as f:
            f.write(a + block() + b)
        print(f"wrote {len(scenarios())} scenarios into {path}")
        return 0
    if len(argv) == 1:
        print(block())
        return 0
    sys.exit("usage: mkscen.py [--write SCENARIOS.md]")


if __name__ == "__main__":
    sys.exit(main(sys.argv))

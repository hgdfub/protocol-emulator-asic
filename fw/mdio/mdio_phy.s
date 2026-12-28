; fw/mdio/mdio_phy.s - MDIO Clause 22 PHY (the managed device) on one core (W11-FW-C2, role 丑″, 2026-12-22).
; Dispatch docs/plans/w11/fw-c2/DISPATCH.md; interface docs/plans/w11/judge-c2/PROFILE.md r1.1 §3 (registers 0-3 of
; §3.3, rows M01-M12). Tier C: named as a candidate at design time, firmware written after the freeze.
; Cores used: 1 (core 0). Program words: the assembler's count line (docs/plans/w11/fw-c2/STATUS.txt).
;
; ---- Pins -------------------------------------------------------------------------------------------
; vp0 = MDC  (ui_in[0], INSEL0 = 0), input only.
; vp1 = MDIO (uio[2], INSEL1 = 7), push-pull (VPIN_OD = 0): driven (SETX: out and oe = 1) only from the MDC rise
;       that samples TA bit 1 to the rise that samples data bit 0 of a read to this PHY; released (oe = 0)
;       everywhere else. Chip OSEL_UIO_A (host, chip unit) = 0x0200: uio[2] <- core 0 vp1; LISTEN_CTL = 0.
; Every MDIO drive change follows an MDC rise by 3-4 cycles (WAIT EDGE retires 2 cycles after the pad edge is
; sampled, the next word writes the latch; isa 1.6): 75-100 ns at 40 MHz before pad delays, inside 0-300 ns.
;
; ---- Host configuration (configuration records below; plans fw/mdio/plans/*.json) -------------------------
;   VPIN_IN 0x0070, VPIN_OD 0, SHIFT_CTL 0x1300 (OSR and ISR 16 bits, both MSB first, no autopull or autopush,
;   NOSTALL = 1), T_CFG 0, NCO_PER 0xFFFFFF and H 1.0 (no timed waits; a tick only every 65536 cycles, consumed
;   by the INB/OUTB of every frame, so no tick merges), NCO_CTL 0.
;   Registers (write-register OP), set before START:
;     Y  = 0x00C0 | PHYAD: the header bits ST2, OP1, OP0, PHYAD[4:0] of a read to this PHY (1 10 PPPPP);
;     TR = 0x3100: BMCR at start (PROFILE §3.3). TR holds BMCR for the whole run (no timeout WAIT uses it).
;
; ---- Frames (PROFILE §3.1, §3.4) ----------------------------------------------------------------------------
;   At least 32 preamble ones, then the first 0 is ST bit 1. The next 8 bits (ST2, OP, PHYAD) are compared with Y:
;   read (1 10 PHYAD) or write (1 01 PHYAD) to this PHY; anything else (another PHYAD, clause 45 ST = 00, op 00 or
;   11) drives nothing and returns to the preamble count. The rest of such a frame cannot hold 32 ones in a row
;   (at most TA + 16 data bits = 18), so the count resynchronises on the next frame's preamble.
;   Read:  REGAD (5 bits); header record; drive 0 after the TA1 rise; 16 bits MSB first, each after an MDC rise
;          (TA2 rise, D15 .. D1 rises); release after the D0 rise. Values: REGAD 0 BMCR (TR), 1 BMSR 0x7809,
;          2 PHYIDR1 0xA5C3, 3 PHYIDR2 0x5A3C, 4-31 0x0000 (outside the profile; this PHY implements 0-3 only).
;   Write: REGAD; header record; TA and 16 data bits sampled (18 inserts, ISR keeps the last 16); data record;
;          REGAD 0: BMCR <- data with bits 6-0 cleared (reserved, read 0) and bits 15 (reset) and 9 (restart
;          auto-negotiation) cleared (self-clearing, read 0; neither function exists here); REGAD 1-31 ignored.
;   Constants wider than 11 bits are built in ISR: LDI X with the high 11 bits, MOV ISR,X, five INBC inserts
;   (MSB first) for the low 5 bits, MOV OSR,ISR (8 words, 8 cycles; fits between the TA1 and TA2 rises at 2.5 MHz).
;
; ---- RX FIFO words (chip -> host), PROFILE §3.5 ---------------------------------------------------------------
;   header  0x1000 | OP << 10 | PHYAD << 5 | REGAD (ST2 = 1 at bit 12; OP 2 read, 1 write as on the wire),
;           pushed after REGAD's last bit, for every valid clause-22 frame to this PHYAD (REGAD 0-31);
;   data    the 16 written bits, raw, pushed after the D0 rise of a write (only after a write header).
;   rx_format: hdr mask 0xF000 match 0x1000, op_shift 10, reg_shift 0. Nothing for other frames.
;   TX FIFO: not used. A row pushes at most 6 words (M03); the host drains at the end (FIFO depth 8).
;
; ---- Timing budget at MDC = 2.5 MHz (16 cycles per bit; PROFILE M06, M10) -----------------------------------
;   Every path issues its next WAIT EDGE at most 13 cycles after the previous rise was detected: header decision
;   7 cycles, REGAD dispatch to the TA1 wait at most 9, register build after TA1 at most 11.
;
; ---- Known limits ---------------------------------------------------------------------------------------------
;   No preamble suppression (BMSR bit 6 = 0): frames with fewer than 32 preamble ones are not answered. MDC must
;   have no phase shorter than about 4 cycles (no edge latch, isa 4.3); the rows run MDC at 1 and 2.5 MHz and
;   aperiodic (long low phases, M07). A write with a wrong TA is taken as a write (PROFILE §3.1: not in the rows).
;   NOSTALL = 1: a 9th unread RX word is dropped and sets OVERRUN (the host drains every 8 words at the latest).

.config VPIN_IN, 0x0070
.config VPIN_OD, 0x0
.config SHIFT_CTL, 0x1300
.config T_CFG, 0
.config NCO_PER_L, 0xFFFF
.config NCO_PER_H, 0xFF
.config NCO_H_L, 0x0100
.config NCO_H_H, 0
.config NCO_CTL, 0

; a read of a register whose value is built from 11 high bits and 5 low bits (c4 .. c0: ALWAYS = 1, !ALWAYS = 0)
.macro RDCONST hi, c4, c3, c2, c1, c0
        WAIT EDGE vp0, RISE         ; TA1 rise
        SETX vp1=0                  ; drive 0: TA bit 2
        LDI  X, #hi
        MOV  ISR, X
        INBC c4
        INBC c3
        INBC c2
        INBC c1
        INBC c0
        MOV  OSR, ISR
        JMP  dat
.endm

        SETD vp1=0                  ; MDIO released
pre:    LDI  X, #32                 ; count 32 preamble ones
p1:     WAIT EDGE vp0, RISE
        JMP  !P1, pre               ; a 0: count again
        DJNZ X, p1
p2:     WAIT EDGE vp0, RISE         ; 32 ones seen: wait for ST bit 1 (0)
        JMP  P1, p2
        CTL  CLR_ISR
        LDI  X, #8
hd:     WAIT EDGE vp0, RISE         ; ST2, OP1, OP0, PHYAD 4..0
        INB  vp1
        DJNZ X, hd
        EXT  X, 8
        JMP  !XNEY, rd              ; 1 10 PHYAD: read to this PHY
        XOR  X, #0x60
        JMP  !XNEY, wr              ; 1 01 PHYAD: write to this PHY
        JMP  pre                    ; other PHYAD, clause 45, op 00 / 11: drive nothing
; ---- read ----
rd:     LDI  X, #5
r1:     WAIT EDGE vp0, RISE         ; REGAD 4..0
        INB  vp1
        DJNZ X, r1
        EXT  X, 5
        PUSH ISR                    ; header record (read, REGAD)
        JMP  XZ, rr0
        SUB  X, #1
        JMP  XZ, rr1
        SUB  X, #1
        JMP  XZ, rr2
        SUB  X, #1
        JMP  XZ, rr3
        LDI  OSR, #0                ; REGAD 4-31: 0x0000
        WAIT EDGE vp0, RISE         ; TA1 rise
        SETX vp1=0                  ; drive 0: TA bit 2
        JMP  dat
rr0:    WAIT EDGE vp0, RISE         ; TA1 rise
        SETX vp1=0                  ; drive 0: TA bit 2
        MOV  OSR, TR                ; BMCR
        JMP  dat
rr1:    RDCONST 0x3C0, !ALWAYS, ALWAYS, !ALWAYS, !ALWAYS, ALWAYS      ; BMSR    0x7809
rr2:    RDCONST 0x52E, !ALWAYS, !ALWAYS, !ALWAYS, ALWAYS, ALWAYS      ; PHYIDR1 0xA5C3
rr3:    RDCONST 0x2D1, ALWAYS, ALWAYS, ALWAYS, !ALWAYS, !ALWAYS       ; PHYIDR2 0x5A3C
dat:    LDI  X, #16
dt:     WAIT EDGE vp0, RISE         ; TA2 rise, then D15 .. D1 rises
        OUTB vp1                    ; next data bit, MSB first
        DJNZ X, dt
        WAIT EDGE vp0, RISE         ; D0 rise
        SETD vp1=0                  ; release
        JMP  pre
; ---- write ----
wr:     LDI  X, #5
w1:     WAIT EDGE vp0, RISE         ; REGAD 4..0
        INB  vp1
        DJNZ X, w1
        EXT  X, 5
        PUSH ISR                    ; header record (write, REGAD)
        JMP  !XZ, wn
        LDI  X, #18                 ; TA (2) and data (16): ISR keeps the last 16
w2:     WAIT EDGE vp0, RISE
        INB  vp1
        DJNZ X, w2
        MOV  X, ISR                 ; the written value
        PUSH ISR                    ; data record (raw)
        AND  X, #-128               ; bits 6-0 read 0
        MOV  ISR, X
        EXT  X, 15                  ; bit 15 (reset) reads 0
        MOV  OSR, Y                 ; keep Y (the header pattern)
        EXT  Y, 10
        AND  Y, #-512               ; bit 9 alone
        JMP  YZ, w3
        ADD  X, #-512               ; bit 9 (restart auto-negotiation) reads 0
w3:     MOV  Y, OSR
        MOV  TR, X                  ; BMCR
        JMP  pre
wn:     LDI  X, #18                 ; another register: TA and data recorded, nothing stored
w4:     WAIT EDGE vp0, RISE
        INB  vp1
        DJNZ X, w4
        PUSH ISR                    ; data record (raw)
        JMP  pre

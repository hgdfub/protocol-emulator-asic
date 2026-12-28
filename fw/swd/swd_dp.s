; fw/swd/swd_dp.s - Serial Wire Debug target: a minimal SW-DP (DPv1, no access port) on one core
; (W11-FW-C4, 2026-12-22).
; Dispatch docs/plans/w11/fw-c4/DISPATCH.md; interface docs/plans/w11/judge-c4/PROFILE.md r1 §3 (rows S01-S16).
; Tier C: named as a candidate at design time, firmware written after the freeze.
; Cores used: 1 (core 0). Program words: the assembler's count line (docs/plans/w11/fw-c4/STATUS.txt).
;
; ---- Pins -----------------------------------------------------------------------------------------------------
; vp0 = SWCLK (ui_in[3], INSEL0 = 3), input only.
; vp1 = SWDIO (uio[1], INSEL1 = 6), push-pull (VPIN_OD = 0). Chip OSEL_UIO_A (host, chip unit) = 0x0020:
;       uio[1] <- core 0 vp1; LISTEN_CTL = 0. Driven (oe = 1) only from the rise that starts ACK[0] to the rise
;       after the last bit the target sends (ACK[2] of a write or a FAULT, the parity bit of a read).
; vp3 = scratch, routed to no pad: OUTB vp3 only shifts OSR (CTRL/STAT read).
;
; ---- What the chip does by itself / what the host precomputes ----------------------------------------------------
; The chip: follows the foreign SWCLK (WAIT EDGE on the rise, no timeout), detects the line reset (50 ones in a
;   row), decodes the request bit by bit, checks its parity, Stop and Park, chooses the answer (OK, FAULT, none),
;   sends ACK, read data and data parity, takes write data and checks its parity, keeps CTRL/STAT bits 30 and 28
;   and the sticky flag WDATAERR, clears it on ABORT.WDERRCLR, and pushes the write records.
; The host: loads the program and the configuration records below. Nothing else: no register write, no TX FIFO
;   word, nothing during a row. The DPIDR value is in the program (the .define below; its four LDI words and its
;   parity bit follow from it at assembly time). It pops the RX FIFO at the end.
;
; ---- Host configuration (plan fw/swd/plans/dp.json) -------------------------------------------------------------
;   VPIN_IN 0x0063, VPIN_OD 0, SHIFT_CTL 0x1000 (OSR and ISR 16 bits, both LSB first, no autopull or autopush,
;   NOSTALL = 1), T_CFG 0, NCO_PER 0xFFFFFF and H 1.0 (no timed waits), NCO_CTL 0. No register write.
;
; ---- State ---------------------------------------------------------------------------------------------------------
;   EVT flag 0 = WDATAERR (sticky). TR = the high data word of the last accepted CTRL/STAT write (bits 14 and 12 =
;   CSYSPWRUPREQ and CDBGPWRUPREQ; reset 0). EVT flags 1, 2 = the write in progress is CTRL/STAT, ABORT.
;   A line reset changes none of them.
;
; ---- Protocol (PROFILE §3.4; s = the cycle of the Start bit; every target bit is driven by the word after the
;      WAIT that sees the rise, the host's bits are read one cycle after the rise is seen) ----------------------------
;   Waiting for a request: SWDIO 0 = idle, 1 = Start. Then APnDP, RnW, A[2], A[3] select a branch, and the branch
;   checks Parity (the value that belongs to its four bits), Stop = 0, Park = 1:
;     read  A = 00 DPIDR      OK, 0x5A311001 and its parity; release at rise(s+44); rise(s+45) is not sampled
;     read  A = 01 CTRL/STAT  OK, bits 31:30 = TR[14], bits 29:28 = TR[12], bit 7 = WDATAERR, parity = WDATAERR
;     write A = 00 ABORT      OK always; data bit 3 (WDERRCLR) = 1 clears WDATAERR
;     write A = 01 CTRL/STAT  FAULT if WDATAERR, else OK; TR <- data[31:16]
;     write A = 10 SELECT     FAULT if WDATAERR, else OK; nothing stored
;   OK write: ACK 1,0,0 from rise(s+8), release at rise(s+11), rise(s+12) not sampled, data at rise(s+13..s+44),
;   parity at rise(s+45). Wrong data parity: WDATAERR <- 1, nothing stored, no record. FAULT: ACK 0,0,1, release
;   at rise(s+11), rise(s+12) not sampled. The next Start bit may be in the first cycle the host drives again.
;   Protocol error (wrong Parity, Stop = 1, Park = 0, APnDP = 1, or one of the requests this port does not have:
;   read A = 10, 11, write A = 11): nothing is driven and the target waits for a line reset: 50 SWCLK rises in a
;   row with SWDIO high (the ones of a refused request with Start = APnDP = 1 count, so a line reset sent while
;   the target waits for a request needs 50 cycles, not more), then the first 0. Power-up state: the same wait.
;
; ---- RX FIFO words (chip -> host), PROFILE §3.5 -------------------------------------------------------------------
;   One record per write answered OK whose data parity was right: header 0x05A0 | A (A = A[3:2]: 0 ABORT,
;   1 CTRL/STAT, 2 SELECT), data[15:0], data[31:16]. rx_format: wr mask 0xFFFC match 0x05A0 a_shift 0, data lo_hi.
;   Nothing else is pushed. TX FIFO: not used.
;
; ---- Timing (40 MHz; d = cycle in which the core sees the rise, 2 cycles after the pad) ---------------------------
;   Every SWDIO drive change (start, value, release) is made by the word at d+1: pad edge 3-4 cycles (75-100 ns)
;   after the SWCLK rise, so a high phase of 5 cycles or more contains it. Host bits are read at d+1 (and d+2 for
;   the parity count): hold 75 ns after the rise. Longest path between two rises: 10 words (the end of an ABORT
;   write: records, WDERRCLR), so the WAIT for the next rise issues in time down to a period of 11 cycles; the
;   profile's rows go to 12 cycles (3.33 MHz).
;
; ---- Known limits ------------------------------------------------------------------------------------------------
;   No access port: APnDP = 1 is refused as a protocol error, so is RDBUFF, RESEND and a write to A = 11; no WAIT
;   answer (nothing is ever outstanding). Turnaround 1 cycle only. No overrun detection, no SWD version 2. A line
;   reset is seen only while the target waits for a request or for a line reset, not inside a transaction. After a
;   line reset every request is served (the specification uses only a DPIDR read there). SWCLK phases shorter than
;   about 6 cycles are not followed (no edge latch, isa 4.3). NOSTALL = 1: a record word that finds the RX FIFO full
;   is dropped and sets OVERRUN (the host drains every 2 records at the latest; FIFO depth 8).

.config VPIN_IN, 0x0063
.config VPIN_OD, 0x0
.config SHIFT_CTL, 0x1000
.config T_CFG, 0
.config NCO_PER_L, 0xFFFF
.config NCO_PER_H, 0xFF
.config NCO_H_L, 0x0100
.config NCO_H_H, 0
.config NCO_CTL, 0

.define DPIDR  0x5A311001
.define DP_Q1  (DPIDR ^ (DPIDR >> 16))
.define DP_Q2  (DP_Q1 ^ (DP_Q1 >> 8))
.define DP_Q3  (DP_Q2 ^ (DP_Q2 >> 4))
.define DP_Q4  (DP_Q3 ^ (DP_Q3 >> 2))
.define DP_PAR ((DP_Q4 ^ (DP_Q4 >> 1)) & 1)
; an OK read on the wire, first bit first: ACK 1,0,0, data bits 0-31, parity = 36 bits in 11 + 11 + 11 + 3
.define ID_C0  (1 | ((DPIDR & 0xFF) << 3))
.define ID_C1  ((DPIDR >> 8) & 0x7FF)
.define ID_C2  ((DPIDR >> 19) & 0x7FF)
.define ID_C3  (((DPIDR >> 30) & 3) | (DP_PAR << 2))
.define HDR    0x5A0                ; write record header 0x05A0 | A[3:2]

.macro RQTAIL0                      ; Parity 0, Stop 0, Park 1
        WAIT EDGE vp0, RISE
        JMP  P1, perr
        WAIT EDGE vp0, RISE
        JMP  P1, perr
        WAIT EDGE vp0, RISE
        JMP  !P1, perr
.endm
.macro RQTAIL1                      ; Parity 1, Stop 0, Park 1
        WAIT EDGE vp0, RISE
        JMP  !P1, perr
        WAIT EDGE vp0, RISE
        JMP  P1, perr
        WAIT EDGE vp0, RISE
        JMP  !P1, perr
.endm
.macro SEND val, n                  ; n bits of val, LSB first, one from each rise; SWDIO driven
        LDI  OSR, #val
        LDI  X, #n
sl:     WAIT EDGE vp0, RISE
        OUTB vp1, ss vp1.OE=1
        DJNZ X, sl
.endm

; ---- power-up and protocol-error state: wait for a line reset -------------------------------------------------------
perr:   LDI  X, #50
lr1:    WAIT EDGE vp0, RISE
        JMP  !P1, perr              ; a 0: count again
        DJNZ X, lr1
lr2:    WAIT EDGE vp0, RISE         ; 50 ones: reset state; further ones belong to the line reset
        JMP  P1, lr2
; ---- waiting for a request (the 0 just seen was an idle cycle)
idle:   WAIT EDGE vp0, RISE
        JMP  !P1, idle
        WAIT EDGE vp0, RISE         ; Start seen; APnDP
        JMP  P1, e_ap
        WAIT EDGE vp0, RISE         ; RnW
        JMP  P1, rq_r
        WAIT EDGE vp0, RISE         ; write: A[2]
        JMP  P1, rq_w1
        WAIT EDGE vp0, RISE         ; A[3]
        JMP  P1, rq_w2
; ---- write ABORT (A = 00): always OK
        RQTAIL0
        EVTC ev1
        EVTS ev2
        LDI  X, #HDR
        JMP  w_ok
; ---- write SELECT (A = 10)
rq_w2:
        RQTAIL1
        JMP  EV0, fault
        EVTC ev1|ev2
        LDI  X, #(HDR + 2)
        JMP  w_ok
rq_w1:  WAIT EDGE vp0, RISE         ; A[3]
        JMP  P1, perr               ; write A = 11: not in this port
; ---- write CTRL/STAT (A = 01)
        RQTAIL1
        JMP  EV0, fault
        EVTC ev2
        EVTS ev1
        LDI  X, #(HDR + 1)
; ---- OK write: ACK, turnaround, 32 data bits (ones counted in Y), parity
w_ok:   LDI  OSR, #1
        WAIT EDGE vp0, RISE         ; rise(s+8)
        OUTB vp1, ss vp1.OE=1       ; ACK[0] = 1, SWDIO driven
        WAIT EDGE vp0, RISE
        OUTB vp1                    ; ACK[1] = 0
        WAIT EDGE vp0, RISE         ; ACK[2] = 0
        WAIT EDGE vp0, RISE         ; rise(s+11)
        SETD vp1=0                  ; SWDIO released
        LDI  Y, #0
        CTL  CLR_ISR
        WAIT EDGE vp0, RISE         ; rise(s+12): turnaround, not sampled
wd0:    WAIT EDGE vp0, RISE         ; data bits 0-15
        INB  vp1
        JMP  !P1, wd0s
        ADD  Y, #1
wd0s:   JMP  !BITC, wd0
        MOV  OSR, ISR               ; data[15:0] waits in OSR
        CTL  CLR_ISR
wd1:    WAIT EDGE vp0, RISE         ; data bits 16-31
        INB  vp1
        JMP  !P1, wd1s
        ADD  Y, #1
wd1s:   JMP  !BITC, wd1
        AND  Y, #1                  ; parity of the 32 data bits
        JMP  !YZ, wodd
        MOV  Y, OSR
        WAIT EDGE vp0, RISE         ; parity bit, must be 0
        JMP  !P1, wgood
wbad:   EVTS ev0                    ; WDATAERR: the write is discarded, no record
        JMP  idle
wodd:   MOV  Y, OSR
        WAIT EDGE vp0, RISE         ; parity bit, must be 1
        JMP  !P1, wbad
wgood:  PUSH X                      ; header
        PUSH Y                      ; data[15:0]
        JMP  EV1, c_cs
        JMP  EV2, c_ab
wend:   PUSH ISR                    ; data[31:16]
        JMP  idle
c_cs:   MOV  TR, ISR                ; CTRL/STAT: bits 30 and 28 kept (TR[14], TR[12])
        PUSH ISR
        JMP  idle
c_ab:   AND  Y, #8                  ; ABORT: WDERRCLR
        JMP  YZ, wend
        EVTC ev0
        PUSH ISR
        JMP  idle
; ---- FAULT: ACK 0,0,1
fault:
        SEND 4, 3
        JMP  rel
; ---- the first two ones of a refused request (Start, APnDP) count for a line reset
e_ap:   LDI  X, #48
        JMP  lr1
; ---- reads
rq_r:   WAIT EDGE vp0, RISE         ; A[2]
        JMP  P1, rq_r1
        WAIT EDGE vp0, RISE         ; A[3]
        JMP  P1, perr               ; read A = 10: not in this port
; ---- read DPIDR (A = 00)
        RQTAIL1
        SEND ID_C0, 11
        SEND ID_C1, 11
        SEND ID_C2, 11
        SEND ID_C3, 3
; ---- end of a read or a FAULT: release, one turnaround cycle
rel:    WAIT EDGE vp0, RISE
        SETD vp1=0                  ; SWDIO released
        WAIT EDGE vp0, RISE         ; turnaround, not sampled
        JMP  idle
rq_r1:  WAIT EDGE vp0, RISE         ; A[3]
        JMP  P1, perr               ; read A = 11: not in this port
; ---- read CTRL/STAT (A = 01)
        RQTAIL0
        LDI  OSR, #1                ; ACK 1,0,0, data bits 0-8 = 0
        JMP  !EV0, r_cs1
        LDI  OSR, #0x401            ; data bit 7 = WDATAERR
r_cs1:  LDI  X, #12
r_cs2:  WAIT EDGE vp0, RISE
        OUTB vp1, ss vp1.OE=1
        DJNZ X, r_cs2
        LDI  X, #7                  ; data bits 9-15 = 0: SWDIO stays low
r_cs3:  WAIT EDGE vp0, RISE
        DJNZ X, r_cs3
        MOV  OSR, TR
        LDI  X, #12                 ; data bits 16-27 = 0: the 12 low bits of TR leave through the scratch vpin
r_cs4:  WAIT EDGE vp0, RISE
        OUTB vp3
        DJNZ X, r_cs4
        WAIT EDGE vp0, RISE
        OUTB vp1                    ; bit 28 CDBGPWRUPREQ
        WAIT EDGE vp0, RISE
        OUTB vp3                    ; bit 29 CDBGPWRUPACK = bit 28: SWDIO stays
        WAIT EDGE vp0, RISE
        OUTB vp1                    ; bit 30 CSYSPWRUPREQ
        LDI  OSR, #0
        JMP  !EV0, r_cs5
        LDI  OSR, #1
r_cs5:  WAIT EDGE vp0, RISE         ; bit 31 CSYSPWRUPACK = bit 30: SWDIO stays
        WAIT EDGE vp0, RISE
        OUTB vp1                    ; parity = WDATAERR (the two pairs cancel)
        JMP  rel

; fw/lin/lin_slave.s - LIN 2.2A slave task, publisher of unconditional frames, on one core (W11-FW-C1, role 子', 2026-12-22).
; Tier C: named as a candidate at design time (GD-FROZEN 3.4, LIN row "从机发布者"), firmware written after the freeze.
; Dispatch docs/plans/w11/fw-c1/DISPATCH.md; interface docs/plans/w11/judge-c1/PROFILE.md r1 (commit 8466b1995) Part L;
; main's rulings Q-C1-1 (a), Q-C1-2 (a) (docs/plans/w11/tierc/PLAN.md). Cores used: 1 (core 0). Program words: see the
; count line of the assembler (docs/plans/w11/fw-c1/STATUS.txt).
;
; ---- Pin ---------------------------------------------------------------------------------------------------------
; vp0 = the LIN bus (uio[0], INSEL0 = 5), open drain: out = 0 pulls the bus dominant, out = 1 releases it (recessive);
;       the chip never drives a 1. The chip reads the wired-AND bus back on the same pad (its own bits and everybody
;       else's dominant bits). Chip OSEL_UIO_A (host, chip unit) = 0x0001: uio[0] <- core 0 vp0. LISTEN_CTL = 0.
;
; ---- Timing --------------------------------------------------------------------------------------------------------
; T = the nominal bit time (19,200 bit/s: 2083.33 cycles at 40 MHz; 20,000 bit/s: 2000 cycles). The NCO ticks every
; T/2 (NCO_PER = T/2 in 16.8); every byte field is timed from an anchor at its start-bit fall with H = T: tick k comes
; at T + k*T/2, so even k are cell boundaries and odd k cell middles. Receive samples each data bit in its cell middle
; (the master may be off by +-0.5 %: the last sample at 8.5 T is off by 0.04 T at most). The chip's own bit rate is
; its exact clock (a slave without synchronization, LIN Table 6.1 Param 2): the response bits keep the PID's anchor.
;   Break: dominant for more than BRK_T = 20 half-bit ticks after the first (anchored) tick at 1 T, i.e. 10.5 T
;          (T_CFG.T_SRC = 1: the timeout WAIT counts NCO ticks, so the threshold follows the configured rate). A byte
;          0x00 (9 T dominant) is not a break; the master's break is at least 13 T_m. The delimiter is not checked.
;   Sync:  all 8 data bits sampled; any value other than 0x55 ends the frame (Q-C1-1 (a): no break/sync sequence,
;          silent).
;   PID:   the 8 bits as received (parity bits included) are compared with the PID of the queued response; a parity
;          error or another identifier does not match: silent. The PID's stop bit is not checked.
;   Response: the first start bit at tick 20 after the PID's start-bit fall = 11 T, a response space of 1 T
;          (0.95-1.05 T_m for a master off by +-0.5 %; within 0 .. 6 T_m, the k_auto bound of Q-C1-2); the bytes back
;          to back, no inter-byte space; length 10 (N + 1) T + 1 T <= TResponse_Maximum.
;   Readback (LIN L1812-1814 as PROFILE L3 cites it): for every bit the chip sends as recessive (1, stop bit
;          included) it reads the bus in the cell middle; dominant there is a mismatch: the chip aborts at once (it
;          is released in that cell already), sends nothing more of the frame, discards the frame's remaining TX
;          words and reports ERR. Bits sent dominant cannot mismatch on a wired-AND bus.
;
; ---- Host configuration (records below are 19,200 bit/s; plans: fw/lin/plans/*.json) ------------------------------
;   VPIN_IN 0x0005, VPIN_OD 0x1, SHIFT_CTL 0x008A (OSR_THR 10, ISR_THR 8, both LSB first, no autopull or autopush,
;   NOSTALL = 0), T_CFG 0x0010 (T_SRC = 1, k_T = 0), NCO_CTL 0, BE_CTL 0 (bit engine unused).
;   NCO_PER = round(T/2 * 256), NCO_H = round(T * 256):
;     19,200 bit/s: NCO_PER 0x0411AB (1041.668 cycles), NCO_H 0x082355 (2083.332 cycles)  <- the .config records
;     20,000 bit/s: NCO_PER 0x03E800 (1000 cycles),     NCO_H 0x07D000 (2000 cycles)      <- plan of row L10-20k
;   No register is written by the host (Y and TR are set by the firmware).
;
; ---- TX FIFO words (host -> chip), in bus order of the published frames (PROFILE L5) -------------------------------
;   per response: one descriptor, then its N + 1 byte fields
;     descriptor  ((N + 1) << 8) | PID     N = data bytes (1-8); PID = the protected identifier as on the bus
;     byte field  (B << 1) | 0x200          B = a data byte, then the checksum byte last: start bit 0 (bit 0), B LSB
;                                           first (bits 8:1), stop bit 1 (bit 9); bits 15:10 = 0
;   The host computes the checksum (enhanced, or classic for 0x3C/0x3D): the chip has no register-register add.
;   The descriptor of the first response is pulled at START; each next one right after a response ends (OK or ERR).
;   NOSTALL = 0: the host must have each word in the FIFO before the chip needs it (a byte field before its byte, a
;   descriptor before the next header); a late byte field stalls the core and breaks that response's timing. After
;   the last response the chip waits in PULL Y for a descriptor and answers nothing more (no data, no response).
; ---- RX FIFO words (chip -> host): one record per frame the chip recognized as its own ----------------------------
;   0x0100 | PID   OK  (successful transfer: the whole response sent with a correct readback)
;   0x0200 | PID   ERR (error in response: readback mismatch, transmission aborted)
;   rx_format: ok mask 0xFF00 match 0x0100 shift 0; err mask 0xFF00 match 0x0200 shift 0.
;
; ---- Profile error cases ---------------------------------------------------------------------------------------------
;   other identifiers (f:, m:), parity errors (p:), a 9-T fake break (fb:), a bad sync byte (bs:): silent, no record;
;   a readback mismatch (col:): abort in the mismatching cell, ERR record, the frame's remaining byte fields consumed.
; ---- Known limits ----------------------------------------------------------------------------------------------------
;   The chip answers the PID of the next queued response only: the host queues the responses in the order the master
;   schedules them (PROFILE L5). A header of another published identifier while a different response is queued is
;   ignored (no data for it). Not implemented: sleep and wake-up, event-triggered and sporadic frames, diagnostics
;   transport, subscribing, node configuration, bit-rate measurement on the sync byte (not needed: exact clock), a
;   master break during the response (abort happens only through the readback of a recessive bit).

.define EV_OK  0x100
.define BRK_T  20                   ; half-bit ticks after the first tick at 1 T: 10.5 T

.config VPIN_IN, 0x0005
.config VPIN_OD, 0x1
.config SHIFT_CTL, 0x008A
.config T_CFG, 0x0010
.config NCO_PER_L, 0x11AB
.config NCO_PER_H, 0x04
.config NCO_H_L, 0x2355
.config NCO_H_H, 0x08
.config NCO_CTL, 0
.config BE_CTL, 0

; one byte field, entered right after the anchored start-bit fall: 8 data bits, each sampled in its cell middle, LSB
; first into ISR (ISR_THR = 8)
.macro RXBYTE
rb:     WAIT TICK                   ; cell boundary (even tick)
        WAIT TICK                   ; cell middle (odd tick)
        INB  vp0
        JMP  !BITC, rb
.endm

        SETX vp0=1                  ; out 1, oe 1: released (recessive)
        PULL Y                      ; the descriptor of the first response
; ---- idle: wait for a break ----
idle:   LDI  TR, #BRK_T
il:     WAIT !P0, ANC               ; dominant: anchor the half-bit ticks here
        WAIT P0, TR                 ; recessive again before 10.5 T: a byte, not a break
        JMP  brk                    ; slot (timeout): dominant for 10.5 T: a break
        JMP  il
brk:    WAIT P0                     ; end of the break: the delimiter
        CTL  CLR_ISR
        WAIT EDGE vp0, FALL, ANC    ; start bit of the sync byte
        RXBYTE
        EXT  X, 8
        XOR  X, #0x55
        JMP  !XZ, il                ; not 0x55: no break/sync field sequence (Q-C1-1 (a)), silent
        CTL  CLR_ISR
        WAIT EDGE vp0, FALL, ANC    ; start bit of the PID
        RXBYTE
        EXT  X, 8                   ; the PID as received, parity bits included
        MOV  TR, Y                  ; keep the descriptor
        AND  Y, #0xFF               ; the queued response's PID
        JMP  XNEY, other            ; another identifier or a parity error: not this node's frame, silent
        MOV  Y, TR                  ; descriptor: (byte fields << 8) | PID
        LDI  X, #4
rs:     WAIT TICK                   ; ticks 16-19: the PID's stop bit and 1 T of response space
        DJNZ X, rs
; ---- response: byte fields from the TX FIFO, readback of every recessive bit ----
byte:   PULL OSR                    ; next byte field
        ADD  Y, #-256               ; one byte field fewer to pull
bit:    MOV  X, OSR
        AND  X, #1                  ; the bit about to be sent
        WAIT TICK                   ; cell boundary
        OUTB vp0                    ; 0 pulls the bus, 1 releases it
        WAIT TICK                   ; cell middle
        JMP  XZ, b0                 ; sent dominant: nothing to compare
        JMP  !P0, col               ; sent recessive, read dominant: readback mismatch
b0:     MOV  X, OSR
        JMP  !XZ, bit               ; bits left (the stop bit is the field's last 1)
        MOV  X, Y
        AND  X, #-256
        JMP  !XZ, byte              ; byte fields left
        ADD  Y, #EV_OK              ; 0x0100 | PID
        PUSH Y
        PULL Y                      ; next descriptor
        JMP  idle
; ---- readback mismatch: abort, consume the frame's remaining byte fields, ERR ----
col:    MOV  X, Y
        AND  X, #-256
        JMP  XZ, cerr
        PULL X
        ADD  Y, #-256
        JMP  col
cerr:   ADD  Y, #EV_OK              ; 0x0200 | PID (the ALU immediate stops at 511: two steps of 0x100)
        ADD  Y, #EV_OK
        PUSH Y
        PULL Y                      ; next descriptor
        JMP  idle
other:  MOV  Y, TR                  ; the descriptor stays queued
        JMP  idle

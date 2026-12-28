; W9-PROBE draft (role 丙, 2026-12-17): DMX512 transmitter (BREAK, MARK AFTER BREAK, slots at 250 kbaud 8N2).
; Probe program, not product firmware; run by ../run_probe.py.
;
; Pin (core0): vp0 = TX -> uio[0] (push-pull, to the RS-485 driver; its DE is tied on). OSEL_UIO_A[3:0] = 1.
; Host configuration: NCO_PER = 256 * f_clk / 250000 (40 MHz: 160 cycles per bit, NCO_PER = 0x00A000, an
; integer: every edge is exactly on the bit grid; 50 MHz: 200 cycles, 0x00C800).
; BREAK 25 bit times = 100 us (E1.11 transmit minimum 92 us); MAB 4 bit times = 16 us (minimum 12 us).
; TX FIFO per packet: N (slot count including the start code, 1-513), then N words, one slot byte in [7:0] each.
; Flow control: PULL may stall. Before a packet that is MARK BEFORE BREAK; inside a packet an empty FIFO only
; lengthens the MARK between slots, which E1.11 allows (up to 1 s); the next start bit is re-anchored.

.config SHIFT_CTL, 0x0008           ; OSR_THR 8, LSB first, no autopull, NOSTALL 0
.config NCO_PER_L, 0xA000
.config NCO_H_L,   0x0300           ; H = 3: after an anchor the first edge has the same offset from its tick as every other

        SETX vp0=1                  ; MARK (idle high), driven
        .wrap_target
frame:  PULL Y                      ; N (stall: MARK BEFORE BREAK)
        ANCHOR                      ; fresh tick phase after the stall
        LDI  X, #25
brk:    WAIT TICK
        SETV vp0=0                  ; BREAK
        DJNZ X, brk
        LDI  X, #4
mab:    WAIT TICK
        SETV vp0=1                  ; MARK AFTER BREAK
        DJNZ X, mab
slot:   WAIT TXNE, POLL             ; next slot byte queued? (met: skip the slot word)
        JMP  gap                    ; FIFO empty: longer inter-slot MARK
go:     PULL OSR
        WAIT TICK
        SETV vp0=0                  ; start bit
        LDI  X, #8
db:     WAIT TICK
        OUTB vp0                    ; data bits, LSB first (direct writes, 1 instruction after the tick)
        DJNZ X, db
        WAIT TICK
        SETV vp0=1                  ; stop bit 1
        WAIT TICK                   ; stop bit 2
        SUB  Y, #1
        JMP  !YZ, slot
        WAIT TICK                   ; end of the last stop bit
        .wrap                       ; -> frame
gap:    WAIT TICK                   ; let the second stop bit run out
        WAIT TXNE, ANC              ; wait for the byte; re-anchor
        JMP  go

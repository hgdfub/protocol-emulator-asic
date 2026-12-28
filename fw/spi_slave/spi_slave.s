; W9-PROBE draft (role 丙, 2026-12-17): SPI slave, modes 0 and 3, with chip select. Probe program, not product
; firmware. Purpose: find what the ISA cannot do (docs/plans/w9/probe/LIMITS.md); run by ../run_probe.py.
;
; Pins (core0): vp0 = SCK  <- ui_in[0]  (INSEL0 = 0)
;               vp1 = MOSI <- ui_in[1]  (INSEL1 = 1)
;               vp2 = MISO -> uio[0]    (OSEL_UIO_A[3:0] = 3; push-pull; OE = 0 while CS_n is high)
;               vp3 = CS_n <- ui_in[2]  (INSEL3 = 2)
; Words: 8 bits, MSB first. TX FIFO: one MISO byte per word ([7:0]); RX FIFO: one MOSI byte per word ([7:0]) and,
; at every CS_n rise, the marker 0x0100 (bit 8 set, cannot be a data byte).
; Mode: chosen by the master. CPOL is read from SCK at the CS_n fall (mode 0: SCK low, mode 3: SCK high); both
; modes sample on the rising edge and shift on the falling edge. Modes 1 and 2 are not handled by this program.
; Host convention: push the MISO bytes of the next transfer only after the marker of the previous transfer (in
; mode 0 the falling edge after the last bit already pulls the next byte if one is queued, like a hardware SPI slave;
; if none is queued that edge drives TX_IDLE without a pull, so a transfer ending there sets no UNDERRUN).
; Flow control: NOSTALL. An empty TX FIFO sends TX_IDLE = 1 (0xFF) and sets UNDERRUN; a full RX FIFO drops the
; byte and sets OVERRUN. A stall here would lose SCK edges (the master does not wait).

.config VPIN_IN,   0x2510           ; INSEL3 = 2, INSEL2 = 5 (unused), INSEL1 = 1, INSEL0 = 0
.config SHIFT_CTL, 0x3F88           ; THR 8/8, MSB first both, AUTOPULL, AUTOPUSH, NOSTALL, TX_IDLE = 1

        SETD vp2=0                  ; MISO not driven
idle:   WAIT P3                     ; CS_n high (level test: a fall cannot be missed)
        WAIT !P3                    ; CS_n low: a transfer starts
        CTL  CLR_ISR|CLR_OSR|CLR_UNDERRUN   ; drop a partial byte of an aborted transfer
        OUTB vp2, ss vp2.OE=1       ; bit 7 of the first byte on MISO (autopull), MISO driven
        JMP  P0, m3                 ; SCK high at the CS_n fall: mode 3
        .wrap_target
lo:     WAIT CHG vp0|vp3            ; SCK low: next change is the rising edge (or CS_n)
        JMP  P3, done               ; CS_n rose
        INB  vp1                    ; MOSI (autopush every 8 bits)
        JMP  !BITC, hi              ; bits 1-7 of a byte (W11-FW-B: from here to e8, see e8)
        WAIT TXNE, POLL             ; 8th bit sampled: next MISO byte queued? (met: skip the slot)
        JMP  e8                     ; slot: TX FIFO empty
hi:     WAIT CHG vp0|vp3            ; SCK high: next change is the falling edge (or CS_n)
        JMP  P3, done
        OUTB vp2                    ; next MISO bit (autopull every 8 bits)
        .wrap                       ; -> lo, 0 cycles
m3:     WAIT CHG vp0|vp3            ; mode 3: the first falling edge carries no new bit
        JMP  P3, done
        JMP  lo
e8:     WAIT CHG vp0|vp3            ; falling edge after a whole byte with the TX FIFO empty (or CS_n)
        JMP  P3, done               ; mode 0: CS_n rises after this edge; no byte was clocked from the empty FIFO
        SETV vp2=1                  ; MISO = TX_IDLE (1) without a pull: no UNDERRUN for the mode-0 trailing edge;
        JMP  lo                     ; if the master clocks on, the next OUTB pulls from the empty FIFO: UNDERRUN
done:   SETD vp2=0                  ; release MISO
        LDI  X, #0x100
        PUSH X                      ; end-of-transfer marker
        JMP  idle

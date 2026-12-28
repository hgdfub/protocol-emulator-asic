; W9-PROBE draft (role 丙, 2026-12-17): Wiegand receiver (26-bit, and any other length). Probe program, not
; product firmware; run by ../run_probe.py.
;
; Pins (core0): vp0 = DATA0 <- ui_in[0], vp1 = DATA1 <- ui_in[1]; both idle high; a 0 bit is a low pulse on DATA0,
; a 1 bit a low pulse on DATA1 (pulse 20-100 us, pulse interval 200 us - 20 ms in common reader data sheets).
; Bits arrive MSB first (leading parity first). Frame end: no pulse for TR units of T (T_CFG k_T = 9: one unit
; = 512 cycles = 12.8 us at 40 MHz). The host writes TR (write-register OP, index 2) longer than the reader's
; longest pulse interval; the firmware never writes TR.
; RX FIFO per frame: every full 16 bits as they arrive (autopush, first bit at [15]), then the remaining
; (count mod 16) bits right-aligned (0x0000 if none), then the bit count. The host checks the parity bits.

.config VPIN_IN,   0x0010           ; INSEL1 = 1, INSEL0 = 0
.config SHIFT_CTL, 0x1A00           ; ISR THR 16, MSB first, AUTOPUSH, NOSTALL
.config T_CFG,     0x0009           ; k_T = 9

        .wrap_target
frame:  CTL  CLR_ISR
        LDI  X, #0                  ; bit count
pulse:  WAIT P0                     ; DATA0 released
        WAIT P1                     ; DATA1 released: both high, the next change is a pulse start
        WAIT CHG vp0|vp1, TR        ; a pulse starts, or the frame-end timeout
        JMP  fend                   ; slot: timeout
        INBC !P1                    ; DATA1 low -> 1, DATA0 low -> 0
        INC  X
        JMP  pulse
fend:   JMP  XZ, pulse              ; nothing received yet: keep waiting
        PUSH ISR                    ; remaining bits
        PUSH X                      ; bit count
        .wrap                       ; -> frame

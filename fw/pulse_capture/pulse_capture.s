; W9-PROBE draft (role 丙, 2026-12-17): pulse-width capture (input capture: raw infrared timings, PWM/servo
; input, ultrasonic echo width). Probe program, not product firmware; run by ../run_probe.py.
;
; Pin (core0): vp0 <- ui_in[0].
; Method: firmware cannot read a timer (the cycle counter is not visible to cores and T is not readable: MOV
; source "live T" is the reserved row MOV.rsvSRC, isa 4.20.9), so each level is timed by a counting loop of
; 2 cycles per count. RX FIFO: one word per level, alternately low and high widths, starting with the first full
; low level after start: count = width in units of 2 cycles (+-1). A level longer than 65535 counts (3.3 ms at
; 40 MHz) wraps: the host must know the range (or a slower loop with a wrap check is needed).
; NOSTALL: a full RX FIFO drops widths and sets OVERRUN.

.config VPIN_IN,   0x0000
.config SHIFT_CTL, 0x1000           ; NOSTALL

        WAIT P0                     ; start at the next falling edge: skip the partial level
        WAIT !P0
        .wrap_target
        LDI  X, #1                  ; the PUSH and LDI cycles count as one unit
lo:     INC  X
        JMP  !P0, lo                ; 2 cycles per count while low
        PUSH X                      ; low width
        LDI  X, #1
hi:     INC  X
        JMP  P0, hi                 ; 2 cycles per count while high
        PUSH X                      ; high width
        .wrap

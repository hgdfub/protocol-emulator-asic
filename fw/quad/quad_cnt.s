; W9-PROBE draft (role 丙, 2026-12-17): quadrature encoder counter, x4 decoding. Probe program, not product
; firmware; run by ../run_probe.py.
;
; Pins (core0): vp0 = A <- ui_in[0], vp1 = B <- ui_in[1].
; Counter: X, 16 bits, wraps (the host reads X with a read command at any time, isa 2.19, and keeps the
; high part itself; it must read at least once per 32768 counts). A leading B counts up.
; Method: the state (A, B) is the program position; each state polls its two pins (2-cycle poll loop) instead of
; WAIT CHG, because WAIT CHG misses a change that happened before it issued (no edge latch, isa 4.3), which
; would leave the state machine out of step. No error detection for a double step (both pins changed between
; two polls): that counts as two steps in one direction.

.config VPIN_IN,   0x0010           ; INSEL1 = 1, INSEL0 = 0

init:   JMP  P0, i1x
        JMP  P1, s01
        JMP  s00
i1x:    JMP  P1, s11
        JMP  s10
        .wrap_target
s00:    JMP  P1, b00                ; B rose: 00 -> 01, down
        JMP  !P0, s00               ; poll
        INC  X                      ; A rose: 00 -> 10, up
s10:    JMP  !P0, b10               ; A fell: 10 -> 00, down
        JMP  !P1, s10
        INC  X                      ; B rose: 10 -> 11, up
s11:    JMP  !P1, b11               ; B fell: 11 -> 10, down
        JMP  P0, s11
        INC  X                      ; A fell: 11 -> 01, up
s01:    JMP  P0, b01                ; A rose: 01 -> 11, down
        JMP  P1, s01
        INC  X                      ; B fell: 01 -> 00, up
        .wrap                       ; -> s00, 0 cycles
b00:    DEC  X
        JMP  s01
b10:    DEC  X
        JMP  s00
b11:    DEC  X
        JMP  s10
b01:    DEC  X
        JMP  s11

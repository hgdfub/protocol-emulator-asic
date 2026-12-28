; W9-PROBE draft (role 丙, 2026-12-17): NEC infrared transmitter with a 38 kHz carrier generated on chip.
; Probe program, not product firmware; run by ../run_probe.py.
;
; Pin (core0): vp0 = IR LED drive -> uio[0] (push-pull, 1 = LED on). OSEL_UIO_A[3:0] = 1.
; Carrier: one NCO tick per 1/3 carrier period; LED on for 1 tick, off for 2 (duty 1/3).
;   38 kHz at 40 MHz: P = 40e6 / 114e3 = 350.877 cycles, NCO_PER = round(256 * P) = 0x015EE1.
; Envelope (counted in carrier periods N for a burst and in ticks S for a gap; a burst of N periods is 3N - 2
; ticks from its first rising to its last falling edge, and a gap of S ticks shows as S + 2 ticks of darkness):
;   leader burst 9 ms        N = 343  (1027 ticks = 9.009 ms)
;   leader gap   4.5 ms      S = 511  ( 513 ticks = 4.500 ms)
;   repeat gap   2.25 ms     S = 254  ( 256 ticks = 2.246 ms)
;   bit burst    562.5 us    N = 22   (  64 ticks = 561.4 us)
;   bit-0 gap    562.5 us    S = 62   (  64 ticks = 561.4 us)
;   bit-1 gap    1687.5 us   S = 190  ( 192 ticks = 1.684 ms)
; TX FIFO, per command: H = 0 then two data words (bits 0-15 and 16-31 of the frame, each sent LSB first; for
; standard NEC word 0 = addr | ~addr << 8, word 1 = cmd | ~cmd << 8, computed by the host); H != 0: repeat code.
; The host times the 108 ms frame period (it pushes the next command when it is due).
; After every transmission the LED stays off for S0 more ticks (about 0.55 ms) before the next command is taken, so a
; command pushed early is sent after it, not merged into the final burst (W11-FW-B).

.define NLEAD   343
.define SLEAD   511
.define SREP    254
.define NBIT    22
.define S0      62
.define S1      190

.config SHIFT_CTL, 0x0000           ; OSR LSB first, THR 16 (OSR is the data shifter); ISR THR 16 (bit counter)
.config NCO_PER_L, 0x5EE1
.config NCO_PER_H, 0x0001
.config NCO_H_L,   0x0100

.macro BURST n                      ; n carrier periods: on 1 tick, off 2 ticks
        LDI  X, #n
c:      WAIT TICK
        SETV vp0=1
        WAIT TICK
        SETV vp0=0
        WAIT TICK
        DJNZ X, c
.endm

.macro WORD16                       ; one 16-bit word from the TX FIFO, LSB first
        PULL OSR
        CTL  CLR_ISR                ; ISR counts the bits: BITC after 16 INBCs
b:      MOV  Y, OSR
        AND  Y, #1                  ; Y = the current bit (no bit-test instruction; OSR is the shifter)
        BURST NBIT
        LDI  X, #S0
        JMP  YZ, g
        LDI  X, #S1
g:      WAIT TICK
        DJNZ X, g
        OUTB vp3                    ; OSR >>= 1 (vp3 is a scratch vpin, no pad; no tick is pending here)
        INBC !ALWAYS                ; count the bit (no tick is pending here either)
        JMP  !BITC, b
.endm

        SETX vp0=0                  ; LED off, driven
        .wrap_target
cmd:    PULL X                      ; header word (stall: idle, LED off)
        ANCHOR                      ; drop ticks merged while PULL waited
        MOV  Y, X                   ; Y = header
        BURST NLEAD
        LDI  X, #SLEAD
        JMP  YZ, lg
        LDI  X, #SREP
lg:     WAIT TICK
        DJNZ X, lg
        JMP  !YZ, stop              ; repeat code: only the stop burst follows
        WORD16
        WORD16
stop:   BURST NBIT
        LDI  X, #S0                 ; LED off for S0 more ticks after the final burst (>= 63 ticks = 553 us dark)
eg:     WAIT TICK
        DJNZ X, eg
        .wrap

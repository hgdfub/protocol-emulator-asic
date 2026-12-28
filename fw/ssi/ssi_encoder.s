; W11-F SSI encoder slave (role 午, 2026-12-21): absolute-encoder side of SSI (synchronous serial interface), master
; clock 500 kHz, 24-bit binary position, MSB first, asynchronous SSI mode. Interface and protocol values:
; docs/plans/w11/judge-ssi/PROFILE.md r2 (P1-P15; source SICK "SSI Interface Description" 8027422/2022-02-08).
; One core (core 0); 32 of 256 words. Chip clock 40 MHz (25 ns): T = 2000 ns = 80 cycles, T/2 = 40 cycles.
;
; Pins (core 0)
;   vp0 = CLOCK <- ui_in[0]   (VPIN_IN INSEL0 = 0; peer -> chip; idle high)
;   vp1 = DATA  -> uo_out[4]  (push-pull; chip config OSEL_UO_B (chip address 0x01) = 0x0040: field [9:5] = 2 =
;                              core 0 vp1; uo_out has no OE: "not driven" reads 0 until the first SETX)
;   Nothing else is driven: uo_out[0-3,5,6] stay const 0, every uio_oe stays 0. ui_in[4] (LISTEN) must be held 0.
;
; Host configuration (all before START)
;   core 0: the .config records below (SHIFT_CTL 0x110C, VPIN_IN 0x0000, NCO_PER_L 0xFFFF, NCO_PER_H 0x00FF);
;   chip: OSEL_UO_B = 0x0040; no register writes (TR, X, Y are set by the program).
;
; TX FIFO word format: one position p (24 bits) = two words, in this order:
;   word 1 = p[23:12] in bits [11:0], word 2 = p[11:0] in bits [11:0]; bits [15:12] of both words must be 0.
;   Each read (each first falling CLOCK edge F1) takes one pair: two PULLs per frame (n = 24 > 16).
;   The host keeps the next position queued before the read that should send it (prefill before START, or push a
;   pair in one XFER while no read is due). Asynchronous mode (PROFILE P14): positions are sent in FIFO order.
;   Empty TX FIFO at F1 (NOSTALL = 1): the PULL underruns, the register keeps its value, UNDERRUN is set: the read
;   sends the previous position again (an encoder that has not moved; SICK Q13 lets the master see a value twice).
;   Before the first pair, the position is 0. A pair split across F1 (word 1 in the FIFO, word 2 not yet) sends the
;   new p[23:12] with the previous p[11:0]; the host avoids it by pushing both words in one XFER between reads.
;
; Frame (PROFILE P6-P12; F_k / R_k = k-th falling / rising CLOCK edge of a read, k = 1..25)
;   F1 (CLOCK falls while idle): latch the position (the two PULLs); DATA stays high (P7).
;   R_k, k = 1..24: drive bit k of p (k = 1 MSB p[23] ... k = 24 LSB p[0]) on DATA, 3-4 cycles after the edge
;     (input synchronizer 2 cycles + WAIT + OUTB; isa §1.6); the master samples it at F_{k+1} (P8, P9).
;   R25: DATA low 3-4 cycles after the edge (P10; main Q-J1 (a): one change in (F25, R25 + T/2)).
;   tm (monoflop): DATA rises once CLOCK has stayed high for TM cycles after its last rising edge: with no
;     extra clock, tm = t_up - F25 = 1000 ns + (TM + 6) x 25 ns - d = 20 025 ns - d, 0 <= d < 25 ns the CLOCK
;     edge's position inside its chip cycle (model, run w11fssi-m1; P11: 15-25 us). DATA then stays high until
;     the next F1 (P12). Measured on the model: DATA changes 100 ns (4 cycles) after an on-grid rising edge.
; Behaviour outside the PROFILE's rows (PROFILE §1 "out of scope"; author checks in docs/plans/w11/fw-ssi/):
;   Extra clocks (more than 25 falls): every extra bit reads 0 (DATA stays low, as SICK TTK70, Q15) and each extra
;     rising edge restarts tm; DATA rises TM cycles after the last rising edge.
;   Clock pause shorter than tm (a sequence starting while DATA is still low): it is not a read. It is handled
;     as extra clocks: the master reads 0 bits, no position is taken from the FIFO, and DATA rises TM cycles
;     after that sequence's last rising edge; the next sequence that starts with DATA high reads the next position.
;   Read cut short (CLOCK stays at one level for TM cycles inside a read): the read ends and its position is
;     spent. CLOCK held high: DATA rises at once (the monoflop has run out). CLOCK held low: DATA keeps its level
;     until CLOCK rises, then rises after tm as above.
; Start-up delay (main's ruling Q-J2 (b), MAIN-DECISIONS.md): after START the program leaves DATA undriven (0)
;   until CLOCK has been high for STARTUP = 400 cycles (10 us), then drives DATA high once (PROFILE P15). The
;   bench's start mark S lags the chip's START by about 62 cycles, and no declared pin may change between reset
;   release and S (autonomy rule A7), so the first DATA change must come >= 200 cycles after START. A read that
;   starts before DATA is high is answered as a clock sequence during tm (0 bits, nothing taken).
;
; NCO: never used for timing (all timing is TR timeouts at k_T = 0 and CLOCK edges). NCO_PER is set to its maximum
;   (one tick per 65 536 cycles) and F1 anchors it, so OUTB never consumes a merged tick (isa §3.8.1 consequence
;   3; LIMITS L15): the model prints no tick-overrun note.

.define STARTUP 400          ; cycles of CLOCK high after START before DATA is driven high (>= 200, Q-J2 (b))
.define TM      755          ; monoflop time in cycles: tm = 20.0 us after F25 (see the header)

.config SHIFT_CTL, 0x110C    ; OSR_THR 12, OSR MSB first, AUTOPULL 0, AUTOPUSH 0, NOSTALL 1, TX_IDLE 0
.config VPIN_IN,   0x0000    ; INSEL0 = 0: vp0 = ui_in[0] (CLOCK); vp1-vp3 are not read
.config NCO_PER_L, 0xFFFF    ; NCO period 0xFFFFFF (16.8): one tick per 65 536 cycles (hygiene only, see header)
.config NCO_PER_H, 0x00FF

start:  LDI  TR, #STARTUP        ; first pass through the monoflop: the start-up delay
tm:     WAIT !P0, TR             ; CLOCK stays high for TR cycles? met (CLOCK low): -> next-but-one; timeout: slot
tmup:   SETX vp1=1               ; slot: DATA high (idle level), driven; TOUT = 1
        JMP  TOUT, up            ; slot path -> idle
low:    WAIT P0                  ; CLOCK low during tm (extra clock or early sequence): wait for its rise
        JMP  tm                  ;   and restart tm (DATA stays low: the master reads 0)
up:     LDI  TR, #TM             ; from now on TR = the monoflop time
idle:   WAIT !P0, ANC            ; F1: the master starts a read (level test: a fall cannot be missed)
        MOV  X, ISR              ; X = previous p[11:0] (kept if the FIFO is empty)
        PULL Y                   ; latch p[23:12] (NOSTALL: unchanged on an empty FIFO, UNDERRUN set)
        PULL X                   ; latch p[11:0]
        MOV  ISR, X              ; keep p[11:0] in ISR for the second half
        MOV  OSR, Y              ; OSR = p[23:12], OSR_CNT = 12
        LDI  X, #12
hi:     WAIT P0, TR              ; R_k, k = 1..12
        JMP  low                 ;   CLOCK low for TM cycles: read cut short
        OUTB vp1                 ; bit k = p[24-k] on DATA
        WAIT !P0, TR             ; F_{k+1}: the master samples bit k
        JMP  tmup                ;   CLOCK high for TM cycles: read cut short, DATA high now
        DJNZ X, hi
        MOV  OSR, ISR            ; OSR = p[11:0]
        LDI  X, #12
lo:     WAIT P0, TR              ; R_k, k = 13..24
        JMP  low
        OUTB vp1                 ; bit k = p[24-k]; k = 24 is the LSB
        WAIT !P0, TR             ; F_{k+1}; k = 24: F25, the master takes the LSB
        JMP  tmup
        DJNZ X, lo
        WAIT P0, TR              ; R25, the last rising edge
        JMP  low
        SETV vp1=0               ; DATA low after the LSB (P10)
        JMP  tm                  ; tm: DATA rises once CLOCK has stayed high for TM cycles

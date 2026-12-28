; fw/ws2812/ws_pixel.s - WS2812B forwarding pixel on one core (W11-FW-C3, 2026-12-22).
; Dispatch docs/plans/w11/fw-c3/DISPATCH.md; interface docs/plans/w11/judge-c3/PROFILE.md r1 §3 with main's rulings
; Q-C3-5 (a), Q-C3-6 (a), Q-C3-7. Tier C: named as a candidate at design time, firmware written after the freeze.
; Cores used: 1 (core 0). Program words: the assembler's count line (docs/plans/w11/fw-c3/STATUS.txt).
;
; ---- What the chip does by itself, what the host precomputes ---------------------------------------------------
; The chip: measures every DIN bit (0 or 1 by the high time), finds the reset gap, counts 24 bits after it, keeps
;   them and reports them, and from bit 25 on answers every DIN rise with a DOUT pulse of its own width.
; The host: nothing. It loads the program and the configuration, starts the core and pops the records; it pushes no
;   word, and no constant of the plan depends on a frame.
;
; ---- Pins ------------------------------------------------------------------------------------------------------------
; vp0 = DIN  (ui_in[0], INSEL0 = 0), input.
; vp1 = DOUT (uo_out[4]), push-pull: chip OSEL_UO_B (host, chip unit) = 0x0040 (uo_out[4] <- core 0 vp1);
;       LISTEN_CTL = 0. Driven low from the first word on (out 0, oe 1).
;
; ---- Timing (40 MHz, 25 ns; s = the clock edge that first samples DIN high, 0-25 ns after the DIN rise) -----------
; T counts cycles (T_CFG = 0). Every bit starts at a WAIT on the DIN rise, which retires in cycle s + 1.
;   Bit value: DIN is read as sampled at edge s + 23, 575-600 ns after its rise: a 0 (high <= 550 ns) is low by
;     then, a 1 (high >= 650 ns) still high (the usable edges are s + 22 ... s + 25, PROFILE §3.1).
;   Forwarded bit: DOUT rises at edge s + 9 (225-250 ns after the DIN rise; data sheet tPLZ <= 300 ns), falls at
;     edge s + 26 for a 0 (high 425 ns) and at edge s + 41 for a 1 (high 800 ns), whatever the DIN high time: the
;     pulse is the chip's own, not a delayed copy (typical 400 and 800 ns, PROFILE P6 within 75 ns). The 0 cannot
;     end earlier: the chip must have seen DIN low (s + 23) and needs 3 cycles to act, so the rise is delayed to
;     s + 9 to keep the 0 near 400 ns. DOUT low between two forwarded bits = the DIN period - 425 ns after a 0,
;     - 800 ns after a 1 (825 and 450 ns at 1,250 ns).
;   Reset gap: DIN low for RES = 1,800 cycles (45 us) after the chip is ready for the next rise (about 0.7 to 1.1 us
;     after the previous rise) ends the frame: the next 24 bits are a new colour. The B sheet says "above 50 us".
;     The wait for the first rise of a new frame is the timeout slot of the wait that found the gap, so no DIN rise
;     can fall between two waits.
;   The first 24 bits: DOUT stays low. Twelve bits at a time are collected in ISR (MSB first).
; The NCO is not used; its period and anchor offset are set to the maximum and every DIN-rise wait anchors, so that
; no tick is ever pending when INB runs (INB would consume it; isa 3.8.1).
;
; ---- Host configuration (records below; plan fw/ws2812/plans/ws.json) ---------------------------------------------
;   SHIFT_CTL 0x02C0 (ISR MSB first, ISR_THR 12, no autopush, NOSTALL = 0), T_CFG 0, NCO_PER and NCO_H 0xFFFFFF,
;   VPIN_IN 0x0000, VPIN_OD 0, BE_CTL 0, BE_PINS 0. Registers: none.
;
; ---- Host interface --------------------------------------------------------------------------------------------------
;   TX FIFO: not used. RX FIFO: per frame of 24 bits or more, two words, pushed right after the 24th bit:
;   word 0 = bits 1-12 (G7..G0 R7..R4) in [11:0], word 1 = bits 13-24 (R3..R0 B7..B0) in [11:0].
;   rx_format: words 2, fields [{word 0, shift 0, bits 12}, {word 1, shift 0, bits 12}].
;   A frame that ends before its 24th bit gives no record; the next frame is taken whole (Q-C3-7).
;
; ---- Known limits ----------------------------------------------------------------------------------------------------
;   DIN bit period >= 1,100 ns (after a forwarded 1 the chip waits for the next rise from s + 43; PROFILE P7 needs
;   1,100 ns too); the B sheet's rows are 1,200-1,300 ns. A DIN high between 550 and 650 ns is read either way. The
;   reset threshold is about 45.1 to 45.5 us of DIN low (1,800 cycles from the wait, which starts 5 to 18 cycles
;   after the DIN fall), fixed; lows up to 45 us never end a frame. No glitch filter. The records are pushed with NOSTALL = 0: with
;   8 unread words in the RX FIFO the core stalls at bit 24 (the host must pop).

.define RES 1800                    ; reset gap threshold, cycles

.config SHIFT_CTL, 0x02C0
.config T_CFG,     0x0000
.config NCO_PER_L, 0xFFFF
.config NCO_PER_H, 0x00FF
.config NCO_H_L,   0xFFFF
.config NCO_H_H,   0x00FF
.config NCO_CTL,   0x0000
.config BE_CTL,    0x0000
.config VPIN_IN,   0x0000
.config VPIN_OD,   0x0
.config BE_PINS,   0x0000

        SETX vp1=0                  ; DOUT low, driven
        WAIT P0, ANC                ; the first DIN rise after the start: retires in s + 1
        JMP  first                  ; s + 2
; ---- the frame's own 24 bits ----
own:    LDI  TR, #RES
        WAIT EDGE vp0, RISE, TR, ANC ; a DIN rise: retires in s + 1
        WAIT P0, ANC                ; slot (reset gap found): the first rise of the next frame, retires in s + 1
        JMP  TOUT, first            ; s + 2: after a gap the count starts again (a frame shorter than 24 bits)
        LDI  TR, #20                ; s + 3
ownd:   DELAY                       ; to s + 23
        INB  vp0                    ; slot, s + 24: DIN as sampled at edge s + 23
        JMP  !BITC, own
        DJNZ X, half                ; 12 bits: the first half
        PUSH Y                      ; 24 bits: the record, bits 1-12
        PUSH ISR                    ; bits 13-24
; ---- bit 25 on: forward, reshaped ----
fwd:    LDI  TR, #RES
        WAIT EDGE vp0, RISE, TR, ANC ; retires in s + 1
        WAIT P0, ANC                ; slot (reset gap found): the first rise of the next frame
        JMP  TOUT, first            ; s + 2
        LDI  TR, #4                 ; s + 3
        DELAY                       ; s + 4 ... s + 7
        SETV vp1=1                  ; slot, s + 8: DOUT rises at edge s + 9
        LDI  TR, #14                ; s + 9
        DELAY                       ; s + 10 ... s + 23
        JMP  P0, one                ; slot, s + 24: DIN as sampled at edge s + 23
        SETV vp1=0                  ; s + 25: a 0, DOUT falls at edge s + 26 (17 cycles)
        JMP  fwd
one:    NOP                         ; s + 25
        DELAY                       ; s + 26 ... s + 39
        SETV vp1=0                  ; slot, s + 40: a 1, DOUT falls at edge s + 41 (32 cycles)
        JMP  fwd
half:   MOV  Y, ISR                 ; bits 1-12
        CTL  CLR_ISR
        JMP  own
; ---- the first bit of a frame (after the start or a reset gap): s + 2 was the jump here ----
first:  CTL  CLR_ISR                ; s + 3
        LDI  X, #2                  ; s + 4: two halves of 12 bits
        LDI  TR, #17                ; s + 5
        JMP  ownd                   ; s + 6: DELAY to s + 23, INB in s + 24

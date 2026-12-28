; W9-PROBE draft (role 丙, 2026-12-17): NEC infrared receiver behind a demodulating IR receiver module.
; Probe program, not product firmware; run by ../run_probe.py.
;
; Pin (core0): vp0 = IR data <- ui_in[0] (INSEL0 = 0); idle high, low during a carrier burst (module output).
; Timing by the T timer in clock units: T_CFG k_T = 8, one unit = 256 cycles (6.4 us at 40 MHz; at 50 MHz the
; host sets k_T = 8 too and every threshold below shrinks by 1/1.25, still between the NEC values).
;   leader burst > TLMIN (3.2 ms) and < TLMIN + TLREST (12.8 ms); leader gap < TGAP (3.2 ms) = repeat (2.25 ms),
;   else frame (4.5 ms, < 2 TGAP); bit burst < TBIT (1.126 ms); bit gap < TBIT = 0 (562.5 us), < 2 TBIT = 1
;   (1.6875 ms), else error.
; RX FIFO, one record per event: 0x0001 then bits 0-15 then bits 16-31 (frame, LSB first as sent); 0x0002
; (repeat code); 0x0003 (timing error; the receiver then waits for the line to idle and a new leader).
; NOSTALL: a full RX FIFO drops words (OVERRUN); the host then cannot trust the record boundaries.

.config VPIN_IN,   0x0000
.config SHIFT_CTL, 0x1000           ; ISR LSB first, THR 16, no autopush, NOSTALL
.config T_CFG,     0x0008           ; k_T = 8

.define TLMIN   500
.define TLREST  1500
.define TGAP    500
.define TBIT    176

        .wrap_target
idle:   WAIT P0                     ; line idle (high)
        WAIT EDGE vp0, FALL         ; a burst starts
        LDI  TR, #TLMIN
        WAIT EDGE vp0, RISE, TR     ; burst ends within 3.2 ms: not a leader
        JMP  lead                   ; slot: long burst, a leader
        JMP  idle
lead:   LDI  TR, #TLREST
        WAIT EDGE vp0, RISE, TR     ; end of the leader burst (within 12.8 ms in all)
        JMP  err
        LDI  TR, #TGAP
        WAIT EDGE vp0, FALL, TR     ; gap ends within 3.2 ms: repeat code
        JMP  frm                    ; slot: longer gap, a frame
        LDI  TR, #TBIT
        WAIT EDGE vp0, RISE, TR     ; end of the stop burst
        JMP  err
        LDI  X, #2
        PUSH X                      ; record: repeat code
        JMP  idle
frm:    WAIT EDGE vp0, FALL, TR     ; rest of the 4.5 ms gap (within 6.4 ms in all)
        JMP  err
        CTL  CLR_ISR
        LDI  X, #2                  ; two halves of 16 bits
        LDI  TR, #TBIT              ; 1.126 ms: burst timeout and the 0/1 threshold
bit:    WAIT EDGE vp0, RISE, TR     ; end of the bit burst
        JMP  err
        WAIT EDGE vp0, FALL, TR     ; gap ends within 1.126 ms: bit 0
        JMP  one
        INBC !ALWAYS                ; bit 0
        JMP  nxt
one:    WAIT EDGE vp0, FALL, TR     ; gap ends within 2.25 ms: bit 1
        JMP  err
        INBC ALWAYS                 ; bit 1
nxt:    JMP  !BITC, bit
        DJNZ X, half                ; X: 2 -> 1 after bit 15
        WAIT EDGE vp0, RISE, TR     ; end of the stop burst
        JMP  err
        LDI  X, #1
        PUSH X                      ; record: frame
        PUSH Y                      ; bits 0-15
        PUSH ISR                    ; bits 16-31
        JMP  idle
half:   MOV  Y, ISR                 ; bits 0-15 (a MOV from ISR does not clear it, isa 2.4)
        CTL  CLR_ISR                ; so that the next 16 inserts trigger BITC again
        JMP  bit
err:    LDI  X, #3
        PUSH X                      ; record: timing error
        .wrap                       ; -> idle

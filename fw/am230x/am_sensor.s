; fw/am230x/am_sensor.s - AM2302 single-bus sensor (the sensor's side) on one core (W11-FW-D3, 2026-12-23).
; Tier D: written after the freeze; taken in public-beacon order from the third-party decoder list (census row
; `am230x`). Dispatch docs/plans/w11/fw-d3/DISPATCH.md; contract docs/plans/w11/judge-d3/PROFILE.md r2 (commit
; b467a5a84) section 3 (Aosong AM2302 product manual). Cores used: 1 (core 0). Words: the assembler's count line
; (docs/plans/w11/fw-d3/STATUS.txt).
;
; ---- Pin -------------------------------------------------------------------------------------------------------------
; vp0 = SDA (uio[4], INSEL0 = 9), open drain: out = 0 pulls the line low, out = 1 releases it; the chip never drives a
;       1. Chip OSEL_UIO_B (host, chip unit) = 0x0001: uio[4] <- core 0 vp0. LISTEN_CTL = 0.
; vp1 is not routed to any pad: OUTB vp1 only shifts OSR (8 shifts bring the checksum byte to the output end).
;
; ---- Host configuration (records below; plan fw/am230x/plans/sensor.json) ------------------------------------------------
;   VPIN_IN 0x0009, VPIN_OD 0x1, SHIFT_CTL 0x0500 (OSR 16 bits, most significant bit first, AUTOPULL: the 1st and the
;   17th OUTB of a read take the next TX word; NOSTALL = 0), T_CFG 4 (one T unit = 16 cycles = 0.4 us). No register is
;   written by the host. The NCO and the bit engine are not used.
;
; ---- What the chip does by itself and what the host computer does (PROFILE 1.2) ------------------------------------------
;   The host computer pushes, before START, two TX words per read: the humidity field and the temperature field as
;   they go on the wire (it holds the measurement and its sign-and-magnitude coding). It pushes nothing later.
;   The chip, alone: tells a start signal (low for more than 600 us) from one that is too short, times the response
;   and all 40 bits, sends the two words most significant bit first, COMPUTES THE CHECKSUM (each 1 bit adds its weight
;   128 .. 1 to Y while it goes out; the low byte of the sum of the four bytes is sent as the fifth byte), ends the
;   transmission and reports the checksum it sent.
; ---- TX FIFO words: humidity, temperature (16 bits each, as on the wire). RX FIFO: one word per answered start, the
;   checksum byte in bits 7..0 (A8), pushed after the end pull.
;
; ---- Timing (T units of 0.4 us plus a few cycles; measured at the pad) -------------------------------------------------
;   start signal: a low of at least 600.05 us is answered, a shorter one is not (the rows: 400 us no, 800 us yes)
;   Tgo 30.15 us after the rise; response low 80.05 us, high 80.1 us; bit low 50.05-50.15 us (50.7 us before the
;   checksum byte); high of a 0 26.05 us, of a 1 70.175 us; end pull 50.1-50.2 us. Ready for the next start signal
;   6 cycles after the release (A9).
; ---- Profile cases -----------------------------------------------------------------------------------------------------
;   A start that is too short: no pull, the two TX words stay for the next valid start (A3). A valid start with no
;   word in the TX FIFO: no pull (the sensor has no measurement).
; ---- Known limits --------------------------------------------------------------------------------------------------------
;   The 2 s between two reads of the manual is not enforced. A host that pulls the line during an answer is not
;   noticed. Only one word in the TX FIFO at a valid start: the chip answers and stalls at the 17th bit with the line
;   low until the second word comes.

.config VPIN_IN, 0x0009
.config VPIN_OD, 0x1
.config SHIFT_CTL, 0x0500
.config T_CFG, 4

; one bit: the line is low (the bit's 50 us); w = the weight of this bit in its byte
.macro BIT w
        LDI  TR, #125
        DELAY
        SETV vp0=1                  ; (slot) the low ends
        LDI  TR, #65
        DELAY
        OUTB vp0                    ; (slot) 26 us high: a 0 pulls now (the next low begins), a 1 stays high
        LDI  TR, #110
        NOP
        JMP  !P0, z                 ; the line shows the bit
        ADD  Y, #w                  ; a 1: into the checksum
        DELAY
        SETV vp0=0                  ; (slot) 70 us high: the next low begins
z:
.endm

        SETX vp0=1                  ; out 1, oe 1: released
; ---- the start signal (A1-A3) ------------------------------------------------------------------------------------------
idle:   WAIT !P0                    ; the host pulls
        LDI  TR, #1500              ; 600 us
        WAIT P0, TR                 ; released before that: too short, no answer
        JMP  go                     ; (slot) a valid start signal
        JMP  idle
go:     WAIT P0                     ; the host releases
        WAIT TXNE, POLL             ; a measurement?
        JMP  idle                   ; (slot) none: no answer
; ---- the response (A4) ---------------------------------------------------------------------------------------------------
        LDI  TR, #75                ; Tgo: 30 us
        DELAY
        SETV vp0=0                  ; (slot) low 80 us
        LDI  TR, #200
        DELAY
        SETV vp0=1                  ; (slot) high 80 us
        LDI  Y, #0                  ; the checksum starts at 0 for every read
        LDI  X, #4                  ; four bytes from the two TX words
        LDI  TR, #200
        DELAY
        SETV vp0=0                  ; (slot) the low of the first bit
; ---- 8 bits (A5); the fifth byte is the checksum (A6) ------------------------------------------------------------------
byte:   BIT 128
        BIT 64
        BIT 32
        BIT 16
        BIT 8
        BIT 4
        BIT 2
        BIT 1
        DJNZ X, byte
        JMP  EV0, fin               ; the checksum byte is out
        EVTS ev0
        MOV  ISR, Y                 ; the sum, kept for the RX word
        MOV  OSR, Y
        LDI  X, #8
sh:     OUTB vp1                    ; (no pad) the low byte of the sum to the output end
        DJNZ X, sh
        LDI  X, #1
        JMP  byte
; ---- the end (A7, A8) ------------------------------------------------------------------------------------------------------
fin:    EVTC ev0
        LDI  TR, #125
        DELAY
        SETV vp0=1                  ; (slot) released after 50 us
        EXT  X, 8
        PUSH X                      ; RX: the checksum byte that was sent
        WAIT P0                     ; the chip sees its own release
        JMP  idle

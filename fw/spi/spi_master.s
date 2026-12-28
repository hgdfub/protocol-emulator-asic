; fw/spi/spi_master.s - SPI master on one core (W3 WP8b step B8; sub-plan row B8 "从 C7 起步").
; Origin: a verbatim copy of the W2 count-only draft tools/asm/test/fixtures/count/c7_spi_master.s (sha256
; 93cbf00dd591..., 75 words in the 10-03 count table), taken 2026-11-15; no instruction changed (only these header
; lines). Host configuration per format, mode and rate, as the harness writes it: test/proto_model/spicases.py
; (from the "Host configuration" block below). Runs on the reference model: docs/plans/w3-wp8b-tdd/spi-*.txt.
; Changes from here on are made test first. B8 changes (both red in run A, commit 79a6570; README-B8.txt):
;   S1 (N4 red in every CPOL = 1 run): the init no longer drives SCK low before CPOL is known; SCK is first
;      driven, with SETX, at its idle level in the per-transfer CPOL branch (CS still high). Same word count.
;   S2 (model "tick overrun" in every CPHA = 0 run): in XFER_CPHA0 an ANCHOR now precedes the OUTB of bit 0, so
;      the ticks merged while PULL waited are discarded (isa:1992) instead of consumed by that OUTB (isa:2588);
;      the second ANCHOR keeps tick 0 and the bit timing as before. +1 word per CPHA 0 expansion (+2 words) and
;      +1 cycle of SCK idle phase at each CPHA 0 word boundary (isa:2122 gives +5 for the draft; now +6).
;
; Count-only draft (W2 WP4 instruction-count table): not product firmware.
;
; C7 - SPI master (design v1 §7 G-C SPI items, isa.md §10.8.2): modes 0-3 (CPOL/CPHA), MSB or LSB first,
; 8 or 16 bits per word, full duplex, SCK <= clk/8 within a word, CS handling, words from the TX FIFO and
; received words to the RX FIFO, gaps between words. One program for every host-selected format: the mode
; is chosen per transfer by a header word, the word format and SCK rate are host configuration. No reserved
; rows (no CALL/RET, DJNZ.Y, WAIT.rsvTR2).
;
; ---- Pins (tape.md §11 scenario D2, core n; chip OSEL_UIO_A is host config, not a .config of this core) ----
;   vp0 = SCK  -> uio[3]  (push-pull, OE = 1)      OSEL_UIO_A[15:12] = 1 + 4n
;   vp1 = MOSI -> uio[1]  (push-pull, OE = 1)      OSEL_UIO_A[7:4]   = 2 + 4n
;   vp2 = MISO <- uio[2]  (input, OE = 0)          OSEL_UIO_A[11:8]  = 0 (const 0: the pad is never driven)
;   vp3 = CS_n -> uio[0]  (push-pull, OE = 1)      OSEL_UIO_A[3:0]   = 4 + 4n
;   VPIN_IN: INSEL0 = 8 (uio_in[3]), INSEL1 = 6 (uio_in[1]), INSEL2 = 7 (uio_in[2]), INSEL3 = 5 (uio_in[0]).
;   Only INSEL2 (MISO) is read. Core1: OSEL_UIO_A = 0x5068.
;
; ---- Host configuration (not counted) --------------------------------------------------------------------
;   SHIFT_CTL  W = 8: 0x0388 (MSB first) / 0x0088 (LSB first); W = 16: 0x0300 (MSB first) / 0x0000 (LSB
;              first). OSR_THR = ISR_THR = W (field 8, or 0 for 16), OSR_DIR = ISR_DIR, AUTOPULL = AUTOPUSH =
;              NOSTALL = 0 (every FIFO stall happens between words with SCK at its idle level).
;              Write it only between transfers: after the last RX word of the previous transfer has been
;              popped and before the next header is pushed (the firmware never reads SHIFT_CTL outside a
;              word, so this is race-free).
;   NCO_PER    = 256 * P, P = f_clk / (2 * f_SCK) >= 4 (one tick per SCK half period; P = 4 is SCK = clk/8,
;              NCO_PER = 0x000400, §10.3).
;   NCO_H      = NCO_PER - 0x000300 (H = P - 3): the half period that follows each per-word ANCHOR is then P
;              like every other half period (features file, static cycle counts).
;   T_CFG      = k_T, T_SRC = 0;  TR (write-register index 2) = CS delay in 2^k_T-cycle units. Each DELAY
;              is max(1, TR * 2^k_T) cycles; one value serves tCSW (CS high before the fall), tCSS (CS fall
;              to the first SCK edge) and tCSH (last SCK edge to the CS rise). Firmware never writes TR.
;   WRAP       = from .wrap_target / .wrap.
;
; ---- TX FIFO: per transfer, 2 header words then N data words -------------------------------------------
;   H0 control: [0] CPHA, [1] CPOL, [2] KEEP (CS stays asserted after this transfer; the next transfer must
;               use the same CPOL and CPHA), [15:3] 0.
;   H1 N:       number of data words, 1-65535 (0 means 65536, DJNZ rule §4.8).
;   N words:    data in [W-1:0], [15:W] = 0 (for W = 8 LSB first, bit 8 appears on MOSI after the last bit of
;               a word in CPHA = 0 modes, see below).
; ---- RX FIFO: one word per data word, the W bits sampled on MISO, zero-extended ([15:W] = 0) ----------------
; ---- Flow control: an empty TX FIFO stalls PULL, a full RX FIFO stalls PUSH. Both stall points are between
;      words (CS asserted, SCK at its idle level) or between transfers; each word is re-anchored after them.
; ---- Abort: there is no line-level error in SPI. To abandon a transfer the host stops the core, issues a
;      per-core reset (FIFOs empty, vpin latches 0 = pins released) and starts it at PC 0 again; the init
;      SETX drives CS high (a board pull-up holds CS high while the pins are released).
;
; ---- Edges (every SCK edge is one instruction after a released WAIT TICK, so every half period is one tick
;      interval, floor(P) or ceil(P) cycles) --------------------------------------------------------------
;   CPHA = 0: MOSI bit 0 before the first edge; leading edge; MISO sampled at that edge (INB two
;             instructions after the edge-making SETV, §3.10 item 2); trailing edge together with the next
;             MOSI bit (OUTB with side-set). After the last bit the trailing OUTB shifts out the next OSR
;             output-end bit (0 for MSB first and for LSB first with [15:W] = 0): MOSI is don't-care there.
;   CPHA = 1: leading edge together with the MOSI bit (OUTB with side-set); trailing edge; MISO sampled at
;             the next tick, 4 cycles before the next leading edge (= at the trailing edge itself for P = 4).

.define F_CPHA 0x1
.define F_CPOL 0x2
.define F_KEEP 0x4

.config VPIN_IN,   0x5768
.config SHIFT_CTL, 0x0388           ; default: 8-bit words, MSB first
.config NCO_PER_L, 0x0400           ; default: P = 4, SCK = clk/8
.config NCO_H_L,   0x0100           ; H = P - 3 = 1.0
.config T_CFG,     0x0000           ; k_T = 0, T_SRC = 0 (TR = 0 gives the 1-cycle minimum DELAY)

; One transfer of N words, CPHA = 0: sample on the leading edge, shift on the trailing edge.
; idle = SCK idle level (CPOL), act = active level.
.macro XFER_CPHA0 idle, act
        PULL X                      ; H1: N (a stall here only lengthens tCSS)
w:      PULL OSR                    ; next word (stall: gap, SCK idle, CS asserted)
        ANCHOR                      ; S2: drop the ticks merged during the PULL (the OUTB then consumes none)
        OUTB vp1                    ; MOSI <- bit 0
        ANCHOR                      ; tick 0 at d + ceil(H): MOSI setup = ceil(P) + 1 whatever the gap was
b:      WAIT TICK
        SETV vp0=act                ; leading edge
        NOP                         ; (filler: the INB samples 2 instructions after the edge-maker)
        INB  vp2                    ; MISO sampled at the leading edge itself (pad at edge c-1)
        WAIT TICK
        OUTB vp1, ss vp0.OUT=idle   ; trailing edge + next MOSI bit (junk after the last bit)
        JMP  !BITC, b               ; BITC: the W-th INB of the word (ISR_THR = W)
        PUSH ISR                    ; received word (stall: gap, SCK idle)
        DJNZ X, w
.endm

; One transfer of N words, CPHA = 1: shift on the leading edge, sample after the trailing edge.
.macro XFER_CPHA1 idle, act
        PULL X                      ; H1: N
w:      PULL OSR                    ; next word (stall: gap, SCK idle, CS asserted)
        ANCHOR                      ; tick 0 at d + ceil(H): first active phase = ceil(P)
r:      OUTB vp1, ss vp0.OUT=act    ; leading edge + MOSI bit
        WAIT TICK
        NOP
        NOP                         ; (fillers: trailing edge at the same offset as the leading edge)
        SETV vp0=idle               ; trailing edge
        WAIT TICK
        INB  vp2                    ; MISO sampled 4 cycles before the next leading edge
        JMP  !BITC, r               ; not the last bit: next leading edge 1 instruction later
        PUSH ISR                    ; received word (stall: gap, SCK idle)
        DJNZ X, w
.endm

        SETX vp1=0, vp3=1           ; S1: MOSI low, CS_n high, OE = 1; SCK not yet driven (vp2 stays input)
        .wrap_target
next:   PULL Y                      ; H0: control word (stall: bus idle, or CS held after a KEEP transfer)
        MOV  X, Y
        AND  X, #F_CPOL
        JMP  !XZ, pol1
        SETX vp0=0                  ; CPOL 0: SCK idle low, driven (OE = 1) while CS is still high (S1)
        JMP  cs
pol1:   SETX vp0=1                  ; CPOL 1: SCK idle high, driven (OE = 1) while CS is still high (S1)
cs:     DELAY                       ; tCSW (and SCK level settled before the CS fall)
        SETV vp3=0                  ; slot: CS asserted (no edge if it is still asserted after KEEP)
        DELAY                       ; tCSS
        MOV  X, Y                   ; slot
        AND  X, #F_CPOL|F_CPHA      ; X = mode 0-3
        JMP  XZ, m0
        DJNZ X, m23                 ; mode 1 falls through; modes 2, 3 continue with X = 1, 2
m1:     XFER_CPHA1 0, 1             ; mode 1: CPOL 0, CPHA 1
        JMP  tend
m23:    DJNZ X, m3                  ; mode 2 falls through
m2:     XFER_CPHA0 1, 0             ; mode 2: CPOL 1, CPHA 0
        JMP  tend
m3:     XFER_CPHA1 1, 0             ; mode 3: CPOL 1, CPHA 1
        JMP  tend
m0:     XFER_CPHA0 0, 1             ; mode 0: CPOL 0, CPHA 0
tend:   AND  Y, #F_KEEP             ; Y still holds H0 (only X is used as scratch)
        JMP  !YZ, next              ; KEEP: CS stays asserted, SCK idle
        DELAY                       ; tCSH
        SETV vp3=1                  ; slot: CS deasserted
        .wrap                       ; -> next (0 cycles)

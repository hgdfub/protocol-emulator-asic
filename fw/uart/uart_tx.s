; fw/uart/uart_tx.s - UART transmitter on one core (W3 WP8b step B7; sub-plan row B7 "发从 C5 起步").
; Origin: a verbatim copy of the W2 count-only draft tools/asm/test/fixtures/count/c5_uart_tx.s (sha256
; 82193297384c..., 46 words in the 10-03 count table), taken 2026-11-15; no instruction changed (only these header
; lines). Host configuration per format and rate, as the harness writes it: test/proto_model/uartcases.py (taken
; from the "Host configuration" block below; NCO_H as the receive direction's). Runs on the reference model:
; docs/plans/w3-wp8b-tdd/uart-*.txt. Changes from here on are made test first.
;
; Count-only draft (W2 WP4 instruction-count table): not product firmware.
;
; C5 - UART transmit. One program for every host-selected format: 5-9 data bits, parity none/odd/even,
; 1 or 2 stop bits, LSB first, any rate the NCO can make (9600 .. 3 Mbaud). No reserved rows.
; Two characters per TX FIFO word for n <= 8, low byte first (q = 2, design v1 §3.7; revision W10-34);
; one character per word for n = 9 and for the last character of an odd count (Y bit 2, below).
;
; ---- Method -------------------------------------------------------------------------------------------
; Every bit of the frame (start, data, parity, stop) goes out through the bit engine (generic mode,
; single-ended, NRZI and stuffing off), so every line edge falls at edge x+1 of an NCO tick x whatever
; instruction path drove it (isa.md §3.9.2, §7.5.4): single-edge jitter is the NCO quantization only
; (< 1 cycle, §7.3.2). The parity bit is the width-1 CRC (x+1) emitted by OUTCRC 1 (§4.18, §6.9.4);
; its slot is engine-owned, so the tick loop runs through it unchanged (§6.5.4). Start and stop bits are
; OUTBs of a constant loaded into OSR (LDI OSR), the word is PULLed into OSR after the first start bit.
; Two characters per word: after the low-byte character's n data bits, OSR (now word >> n) is kept in ISR
; across the stop and start constants and restored after the high-byte character's start bit; its 8 - n
; pad bits [7:n] are then shifted out to the scratch vpin vp3 (direct writes, isa.md §3.9.1: never on the
; TX pad, never into TXHOLD), which leaves the high-byte character at OSR[n-1:0]. BITC (ISR_THR 1) tells
; the two characters apart: 0 while a high-byte character is still due (after CTL CLR_ISR or the MOV into
; ISR), 1 after the INBC ALWAYS of a high-byte or a one-character word (isa.md §2.4).
; Back-to-back frames keep the NCO phase (continuous-phase segment of §10.4.3): the program re-anchors
; only after the TX FIFO has run empty.
;
; ---- Pins ---------------------------------------------------------------------------------------------
; vp0 = TXD, push-pull, the bit engine's transmit vpin (BE_PINS.VP_A = 0, BE_CTL.TX_EN = 1). The host maps
; vp0 to the TX pad (TT recommendation uo_out[4], isa.md Appendix B row 299) with OSEL_*; board-dependent,
; not recorded here. vp3 = scratch: it receives the dropped pad bits (OUTB vp3 writes its out bit only);
; the host maps no pad to vp3 of this core, and its OE stays 0.
;
; ---- Host configuration (not counted) -----------------------------------------------------------------
;   SHIFT_CTL  = 0x0010   OSR_THR 16, OSR LSB first, AUTOPULL 0, NOSTALL 0 (PULL never stalls: TXNE is
;                         tested first); ISR_THR 1, AUTOPUSH 0 (ISR: kept word, BITC) (recorded below)
;   BE_PINS    = 0x0000   VP_A = vp0, single-ended, generic mode                     (recorded below)
;   BE_CTL     = 0x0011   TX_EN, CRC_EN; NRZI_EN = STUFF_EN = RX_EN = 0             (recorded below)
;   BE_FMT     = 0x0020   CRC_W = 0 (W = 1), CRC_MSB_OUT = 1; no stuffing          (recorded below)
;   CRC_POLY   = 0x0001   x + 1                                                      (recorded below)
;   CRC_INIT   = 0x0000                                                              (recorded below)
;   CRC_XOROUT = 0 even (or parity none), 1 odd      per format (8N1 example recorded below)
;   NCO_PER    = round(256 * f_clk / baud)           per rate, isa.md §10.3 (e.g. 0x0010AB = 3 Mbaud @ 50 MHz)
;   NCO_H      = any value >= 0x000100               only the latency from an idle FIFO to the start edge
;                (the anchor happens only after the last stop bit is on the line, see idle)
;   NCO_CTL    = 0                                   (no clock recovery, no FOLLOW)
;   WRAP       = from .wrap_target / .wrap
; Host register writes (write-register OP, before START; firmware never writes them):
;   TR = n, the number of data bits, 5..9
;   Y  = format flags: bit 0 = parity enabled (odd/even is CRC_XOROUT), bit 1 = two stop bits,
;        bit 2 = ONE: one character per word (must be 1 for n = 9); other bits 0. While running the host
;        rewrites Y (same bits 0-1) only to change bit 2, and only while the TX FIFO is empty.
;
; ---- TX FIFO words ------------------------------------------------------------------------------------
;   Y bit 2 = 0 (n <= 8): two characters per word, low byte first: [n-1:0] = first character,
;     [n+7:8] = second character, each sent LSB first; bits [7:n] and [15:n+8] are ignored.
;   Y bit 2 = 1: one character per word, right-aligned: [n-1:0] = data, sent LSB first; bits [15:n] ignored.
;   The firmware reads Y bit 2 for each word after it has seen the word (TXNE) and before it pulls it, and
;   the FIFO stays non-empty in between, so a Y write made while the FIFO is empty applies exactly to the
;   words pushed after it. Odd character count (any n <= 8; at n = 8 the word has no spare bit for an
;   in-band marker): push the pairs; when the TX FIFO is empty, set Y bit 2 and push the last character as
;   a one-character word; when the FIFO is empty again, clear Y bit 2. The host may push at any time; an
;   empty FIFO only lengthens the idle (high) time after the last stop bit. The line idles high; the first
;   frame after an idle FIFO starts about H + P cycles after the push became visible.
; ---- Format change ------------------------------------------------------------------------------------
;   STOP the core, wait until the last frame is on the line (or accept a truncated frame), rewrite the
;   configuration and TR/Y, write PC = 0, START.
;
; ---- Timing (P = NCO period in cycles; 3 Mbaud: P = 13.33 at 40 MHz, 16.67 at 50 MHz) ----------------
; Every OUTB to vp0 follows a WAIT TICK released by the tick that emitted the previous bit, and every gap
; from a WAIT TICK retire to the next WAIT TICK issue is <= 13 cycles <= floor(P) (isa.md §7.4.3; 13 only
; for the high-byte start bit at n = 5), so no tick is late, no OUTB overwrites a pending bit, and no INBC
; or OUTB vp3 in a gap finds a pending tick to consume. Gaps (J = 1, isa.md §3.3.8; with J = 2 the n = 5
; gap is 15) are listed in uart.features.md. C5 thus needs floor(P) >= 13 (8N1 alone: >= 11), so the
; 8-cycle bit of the formal property N1-UART (isa.md §10.6.5) needs another, 8N1-only transmit program.

.define NBITS      8                ; example format recorded below: 8N1
.define PAR_EN     0x1              ; Y bit 0
.define STOP2      0x2              ; Y bit 1
.define ONE        0x4              ; Y bit 2: one character per word
.define ONES       0x7FF            ; OSR source for stop bits

.config SHIFT_CTL,  0x0010
.config BE_PINS,    0x0000
.config BE_CTL,     0x0011
.config BE_FMT,     0x0020
.config CRC_POLY,   0x0001
.config CRC_INIT,   0x0000
.config CRC_XOROUT, 0x0000

        SETX vp0=1                  ; TXD high (idle level) and OE on, once
idle:   WAIT TICK                   ; the last stop bit is now on the line: nothing left in TXHOLD or the
                                    ; CRC phase, so the anchor below can only lengthen the stop/idle level
        WAIT TXNE, ANC              ; idle until a word arrives; anchor (drops the stale tick, §4.22)
        .wrap_target
char:   LDI  OSR, #0                ; start-bit source (OSR_CNT <- 16)
        WAIT TICK                   ; the previous bit (stop bit, or nothing after an anchor) was emitted
        OUTB vp0                    ; start bit (first character of the word) -> TXHOLD, emitted next tick
        MOV  X, Y
        AND  X, #ONE                ; Y bit 2, read before the PULL (TXNE was tested: the FIFO is non-empty)
        PULL OSR                    ; the word (never stalls: TXNE was tested)
        CTL  CLR_ISR                ; BITC <- 0
        JMP  XZ, ch                 ; two characters per word: the high byte stays due (BITC = 0)
        INBC ALWAYS                 ; one character per word: BITC <- 1 (ISR_THR 1; no tick is pending)
        JMP  ch
second: MOV  X, TR
        XOR  X, #-1
        ADD  X, #9                  ; X = 8 - n, the pad bits [7:n] of the low byte
        LDI  OSR, #0                ; start-bit source
        WAIT TICK                   ; the last stop bit of the low-byte character was emitted
        OUTB vp0                    ; start bit (high-byte character)
        MOV  OSR, ISR               ; word >> n: pad bits [7-n:0], high-byte character above them
        INBC ALWAYS                 ; BITC <- 1: no character left in this word (ISR is free again)
        JMP  XZ, ch                 ; n = 8: no pad bits
pad:    OUTB vp3                    ; drop one pad bit: direct write (§3.9.1), TXHOLD keeps the start bit
        DJNZ X, pad
ch:     CTL  CRC_INIT               ; parity register <- 0 at the start bit's tick (start = 0 adds nothing)
        MOV  X, TR                  ; X = n
dbit:   WAIT TICK
        OUTB vp0                    ; data bit, LSB first
        DJNZ X, dbit
        MOV  X, Y
        AND  X, #PAR_EN
        JMP  XZ, stop1              ; parity none
        OUTCRC 1                    ; parity = XOR(data) ^ CRC_XOROUT, after the pending last data bit
stop1:  JMP  BITC, s1               ; high-byte or only character: nothing to keep
        MOV  ISR, OSR               ; keep word >> n for the high-byte character (BITC stays 0)
s1:     LDI  OSR, #ONES             ; stop-bit source
        WAIT TICK
        OUTB vp0                    ; stop bit 1 (held through the engine-owned parity slot)
        MOV  X, Y
        AND  X, #STOP2
        JMP  XZ, half               ; one stop bit
        WAIT TICK
        OUTB vp0                    ; stop bit 2
half:   JMP  !BITC, second          ; the high-byte character of this word is due
next:   WAIT TXNE, POLL             ; next word already queued: skip the slot, keep the NCO phase
        JMP  idle                   ; slot (FIFO empty): finish the frame on the line, then idle
        .wrap                       ; -> char in 0 cycles

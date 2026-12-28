; fw/uart/uart_rx.s - UART receiver on one core (W3 WP8b step B7; sub-plan row B7 "收从 C6 起步"); the reference
; receive firmware of isa 10.6.6.
; Origin: a verbatim copy of the W2 count-only draft tools/asm/test/fixtures/count/c6_uart_rx.s (sha256
; 2a87c16bf5b6..., 31 words), taken 2026-11-15; no instruction changed (only these header lines). Host
; configuration per format and rate, as the harness writes it: test/proto_model/uartcases.py (isa 10.6.6 and the
; "Host configuration" block below; NCO_H = the best H of isa 10.6.1 as rewritten by S84, W9-Q28R margin.py;
; before W9-Q28R model/delivery2.txt and docs/plans/w3-wp8b-tdd/nco_h_rates.txt). Runs on the reference model:
; docs/plans/w3-wp8b-tdd/uart-*.txt. Changes from here on are made test first.
;
; Count-only draft (W2 WP4 instruction-count table): not product firmware.
;
; C6 - UART receive. One program for every host-selected format: 5-9 data bits, parity none/odd/even,
; 1 or 2 stop bits (only the first stop bit is checked, isa.md §7.9), LSB first, 9600 .. 3 Mbaud.
; No reserved rows.
;
; ---- Method -------------------------------------------------------------------------------------------
; Start: level wait with anchor, `WAIT !P1, ANC` (§10.6.1); tick k falls at d + ceil(H + k*P) (§7.5.3),
; tick 0 = start-bit centre (false-start check), ticks 1.. = data, parity, stop. Every firmware sample is
; taken raw at j = 1 after its WAIT TICK, as §10.6.1 assumes: INB vp1 (data, parity), JMP P1 (start check),
; JMP !P1 (stop, §7.9 idiom). The parity verdict comes from the bit engine (generic mode, single-ended, NRZI
; and stuffing off, width-1 CRC x+1, §6.9.4) on its own receive vpin vp2, an alias of the same pad; CRCOK
; after the parity tick is the verdict. The engine samples at VIS(x_k), 2 cycles before the firmware's
; j = 1 sample (§3.10): see uart.features.md, open question Q1. INB on vp1 is a direct read because vp1 is
; not the engine's receive vpin.
; Flags are judged by firmware and stored at fixed bits of the pushed word, the same bits for every format.
; Data are inserted LSB first; then ISR_DIR is switched to MSB first for the PE insert, which shifts the
; character up by one and puts PE at bit 0. FE and BRK live at bits 14/15: on the normal path they are never
; written (0); the error path switches back to LSB first and pads up to bit 14.
; Overflow: NOSTALL = 1, so PUSH into a full RX FIFO drops the word and sets OVERRUN; the core never stalls
; and keeps receiving (§2.12).
;
; ---- RX FIFO word (one character per word) ------------------------------------------------------------
;   bit  0       PE   parity error (0 when parity is none)
;   bits [n:1]   data, d0 at bit 1 (character = (word >> 1) & (2^n - 1))
;   bit  n+1     the received parity bit (parity enabled only; else 0)
;   bits [13:n+p+1]  0
;   bit 14       FE   frame error: first stop bit sampled 0
;   bit 15       BRK  break: FE and every data and parity bit 0 (BRK implies FE)
; ---- Pins ---------------------------------------------------------------------------------------------
; vp1 = RXD input for every firmware read; vp2 = the same pad again (INSEL2 = INSEL1), the engine's receive
; vpin (BE_PINS.VP_B = 2), read only by the engine for the parity CRC. The host points INSEL1 and INSEL2
; (VPIN_IN) at the RX pad (TT recommendation ui_in[3]); board-dependent, not recorded here.
;
; ---- Host configuration (not counted) -----------------------------------------------------------------
;   SHIFT_CTL  = A = 0x1000   ISR_THR 16, ISR LSB first, AUTOPUSH 0, NOSTALL 1; OSR unused; bit 9 must be 0
;   BE_PINS    = 0x0008   VP_B = vp2, single-ended, generic mode                     (recorded below)
;   BE_CTL     = 0x0002 (parity none) or 0x0012 (parity): RX_EN, CRC_EN = parity enabled; TX_EN = 0
;   BE_FMT     = 0x0020   W = 1, CRC_MSB_OUT = 1, no stuffing                        (recorded below)
;   CRC_POLY   = 0x0001, CRC_INIT = 0x0000                                           (recorded below)
;   CRC_RESID  = 0 even or none, 1 odd   (none: CRC_EN = 0, so CRCOK = (INIT = RESID) = 1 and PE = 0)
;   NCO_CTL    = 0        no clock recovery: each frame is anchored on its own start edge
;   NCO_PER    = round(256 * f_clk / baud), §10.3
;   NCO_H      = from the reference model (§10.6.1/§10.6.3); every firmware sample is the canonical j = 1
;                read, so the §10.6 analysis applies unchanged to data, start and stop; the parity CRC sees
;                samples 2 cycles earlier (open question Q1).
;   WRAP       = from .wrap_target / .wrap
; Host register writes (write-register OP, before START; firmware never writes them):
;   Y  = A (the SHIFT_CTL value above; > 0x7FF, so it cannot be LDI-loaded)
;   TR = n + p   (data bits plus 1 if parity is enabled: 5..10)
; Example recorded below: 8N1 (TR = 8, BE_CTL = 0x0002, CRC_RESID = 0).
; ---- Format change ------------------------------------------------------------------------------------
;   STOP, rewrite configuration and Y/TR, write PC = 0, START (the program re-arms on an idle line).

.define DIR_MSB  -512               ; SUB X, #-512 adds 0x200 = SHIFT_CTL.ISR_DIR
.define FE_POS   14                 ; pad target: ISR_CNT = 14 when FE is inserted

.config SHIFT_CTL, 0x1000
.config BE_PINS,   0x0008
.config BE_CTL,    0x0002
.config BE_FMT,    0x0020
.config CRC_POLY,  0x0001
.config CRC_INIT,  0x0000
.config CRC_RESID, 0x0000
.config NCO_CTL,   0x0000

        WAIT P1                     ; arm only on an idle (high) line
        .wrap_target
start:  WAIT !P1, ANC               ; start bit seen (level): anchor in cycle d
        WAIT TICK                   ; tick 0 = start-bit centre
        JMP  P1, start              ; false start (glitch): the line is high again, re-arm
        CFGW SHIFT_CTL, Y           ; ISR LSB first (the previous frame left it MSB first)
        CTL  CRC_INIT               ; parity register <- 0, applied at tick 1 before data bit 0
        MOV  X, TR                  ; X = n + p
bit:    WAIT TICK
        INB  vp1                    ; raw pad at j = 1: d0 .. d(n-1), then the parity bit
        DJNZ X, bit
        MOV  X, Y
        SUB  X, #DIR_MSB            ; X = A + 0x200: ISR MSB first
        CFGW SHIFT_CTL, X           ; from the next cycle inserts shift ISR left
        INBC !CRCOK                 ; PE -> bit 0 (CRCOK of the parity tick; 1 when parity is none)
        WAIT TICK                   ; stop-bit centre
        JMP  !P1, ferr              ; stop-sampling instruction: 0 = frame error (maybe break)
        PUSH ISR                    ; FE = BRK = 0; full RX FIFO: dropped, OVERRUN <- 1, no stall
        .wrap                       ; -> start: the start wait issues r = 2 cycles after the stop sample

; ---- frame error / break: the line may still be low ----
ferr:   CFGW SHIFT_CTL, Y           ; LSB first again: the next insert lands at ISR_CNT = n + p + 1
        MOV  X, TR
        NOT  X
        ADD  X, #FE_POS             ; X = 13 - (n + p) >= 3 pad bits
pad:    INBC !ALWAYS                ; 0 at bits n+p+1 .. 13
        DJNZ X, pad
        EXT  X, 16                  ; bits [13:0]; 14 and 15 are still 0
        AND  X, #-2                 ; drop PE: X = 0 iff every data and parity bit was 0
        INBC ALWAYS                 ; FE -> bit 14
        JMP  !XZ, fpush
        INBC ALWAYS                 ; BRK -> bit 15
fpush:  PUSH ISR                    ; NOSTALL: dropped with OVERRUN when the RX FIFO is full
        WAIT P1                     ; line back high before re-arming (§7.9)
        JMP  start

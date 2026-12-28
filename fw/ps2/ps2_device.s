; fw/ps2/ps2_device.s - PS/2 device (keyboard / auxiliary-device side of the link) on one core
; (W11-FW-C2, role 丑″, 2026-12-22). Dispatch docs/plans/w11/fw-c2/DISPATCH.md; interface
; docs/plans/w11/judge-c2/PROFILE.md r1.1 §2 with main's rulings Q-C2-1..6 (docs/plans/w11/tierc/PLAN.md).
; Tier C: named as a candidate at design time, firmware written after the freeze.
; Cores used: 1 (core 0). Program words: the assembler's count line (docs/plans/w11/fw-c2/STATUS.txt).
;
; ---- Pins -------------------------------------------------------------------------------------------
; vp0 = PS2_CLK  (uio[0], INSEL0 = 5), open drain (VPIN_OD bit 0): out 0 pulls the line low, out 1 releases it.
; vp1 = PS2_DATA (uio[1], INSEL1 = 6), open drain (VPIN_OD bit 1), same. The chip never drives a 1; it reads the
;       wired lines (isa 9.7). Chip OSEL_UIO_A (host, chip unit) = 0x0021: uio[0] <- core 0 vp0, uio[1] <- core 0
;       vp1; LISTEN_CTL = 0. Both lines are released (out = 1, oe = 1) from the first word on.
;
; ---- Timing: one unit u = the half period / 8, from the NCO -------------------------------------------------
; T counts delivered NCO ticks (T_CFG.T_SRC = 1); the NCO period is u, set by the host per row (NCO_PER and the
; anchor offset NCO_H both = u in 16.8; half period 40 us: u = 200 cycles = 0x00C800, 32 us: 160 = 0x00A000,
; 48 us: 240 = 0x00F000 at 40 MHz). Every wait below is a whole number of ticks, so every interval is an exact
; multiple of u (+-1 cycle NCO jitter) wherever it starts on the tick grid. The frame start anchors the grid
; (ANCHOR: tick k at d + (k + 1) u).
;   CLK low phase 8u, high phase 8u (T3, T4, T7, T8: 30-50 us and the row's target +-2 us for u = 3.75-6.25 us).
;   Device to host: start bit (DATA low) 3u before the first fall (T1 5-25 us); each later DATA change 3u after a
;     CLK rise, 5u before the next fall (T2 >= 5 us); release after the 11th rise; no new start for 16u after it
;     (T5: >= 50 us for u >= 3.2 us).
;   Host to device: the first fall 8u after the request-to-send is seen; DATA sampled 3u after each rise; the
;     line-control pull 3u after the rise that took a high stop bit (5u before the next fall), released 2u after
;     the line-control clock's rise (5-50 us); no new start for 16u after the release.
;   CLK watched (D6, Q-C2-6): every high phase is two waits on "CLK low" with a tick timeout (3u, then 5u), and
;     3 cycles after each release the firmware checks that CLK went high. A host pull is seen within 4 cycles in a
;     high phase, at the next release (<= 8u) in a low phase, so the chip's pulls end within 8u + 4 cycles of the
;     host's pull (<= 50.1 us at the 48-us row; bound 100 us). 3u, not 2u: a host that pulls CLK 10 us after a
;     rise (row P07) never meets a DATA change of the chip at the same instant (u = 5 us at the 40-us row).
;   Re-anchor before every OUTB and INB: the firmware never waits on the pending tick (TICKP), but OUTB and INB
;     consume it, and a pending tick merged from several unconsumed ticks would be a tick overrun (isa 2.6, model
;     diagnostic). ANCHOR clears TICKP and restarts the grid 3 cycles after the in-phase tick, so each such high
;     phase is 8u + 3-4 cycles (+0.1 us); the DATA change or sample comes 3u + 4 cycles after the rise.
;
; ---- Host configuration (configuration records below; plans fw/ps2/plans/*.json) -------------------------
;   VPIN_IN 0x0065, VPIN_OD 0x3, SHIFT_CTL 0x1080 (OSR LSB first, ISR LSB first with ISR_THR 8, no autopull or
;   autopush, NOSTALL = 1), T_CFG 0x10 (T_SRC = 1, k_T = 0), NCO_PER = NCO_H = u (the records below are the
;   40-us default; a plan writes its row's u), NCO_CTL 0. Registers: none.
;
; ---- Host interface ------------------------------------------------------------------------------------------
;   TX FIFO (host -> chip): one byte per word, 0x00bb (bits 15:8 zero). The chip pulls a word only when the line is
;   free and nothing of its own is pending, and sends it as one frame (odd parity computed on chip).
;   RX FIFO (chip -> host): one word per host-to-device frame: BYTE 0x00bb (odd parity, high stop bit), BAD
;   0x01bb (parity or framing error; bb = the 8 data bits as sampled). Nothing else (PROFILE §2.5).
;   rx_format: byte mask 0xFF00 match 0x0000 shift 0; bad mask 0xFF00 match 0x0100.
;
; ---- Behaviour (PROFILE §2.4) --------------------------------------------------------------------------------
;   D1: a frame starts only with CLK and DATA high, checked 3 cycles before the start bit. CLK low (inhibit): the
;       chip waits; DATA low with CLK high (request-to-send): it receives first, a pending byte waits.
;   D6: the host pulls CLK in the first 10 clocks (or during the start bit): the chip releases both lines at once
;       and keeps the byte pending; it sends it again, whole, when the line is free (Q-C2-2 (a)). A host pull after
;       the 10th clock's high phase does not abort (the frame is complete).
;   H4-H6: the line-control bit after a high stop bit; framing error (stop bit low): the chip keeps clocking,
;       sampling DATA 3u after each rise, until DATA is high, then gives the line-control bit; a parity or framing
;       error makes a BAD record and the chip's Resend FE (Q-C2-5), which is pending at once and goes out before any
;       TX FIFO byte (H7). A host pull of CLK during a host-to-device frame: both lines released, no record.
;   Pending state: OSR = 0x100 | byte while a byte of the chip waits to be sent (pulled from the TX FIFO, interrupted,
;       or the Resend 0x1FE); OSR = 0 otherwise. ISR holds a copy during a send (restored on abort).
;
; ---- Known limits ---------------------------------------------------------------------------------------------
;   A host-to-device frame with an error while an interrupted byte is pending replaces that byte by the Resend FE
;   (the interrupted byte is lost; not in the rows). A host that holds DATA low forever after the stop bit keeps
;   the chip clocking (IBM: "until DATA is high"). The keyboard command set is the host's (PROFILE §2.1).
;   NOSTALL = 1: a 9th unread RX word is dropped and sets OVERRUN.

.config VPIN_IN, 0x0065
.config VPIN_OD, 0x3
.config SHIFT_CTL, 0x1080
.config T_CFG, 0x10
.config NCO_PER_L, 0xC800
.config NCO_PER_H, 0
.config NCO_H_L, 0xC800
.config NCO_H_H, 0
.config NCO_CTL, 0

; low phase of 8u (the chip pulls CLK), then the rise; 3 cycles after the release CLK must read high (else the host
; holds it: onab); leaves TR = 3 for the first wait of the high phase (the in-phase point 3u after the rise)
.macro LOWRISE onab
        LDI  TR, #8
        DELAY                       ; low phase: 8 ticks
        SETV vp0=1                  ; slot: release CLK (rise)
        LDI  TR, #3
        NOP
        JMP  !P0, onab              ; 3 cycles after the release (isa 1.6, lambda = 3)
.endm

; the rest of a high phase (n ticks, CLK watched), then the fall
.macro FALL n, onab
        LDI  TR, #n
        WAIT !P0, TR
        SETV vp0=0                  ; slot (timeout path only): CLK fall
        JMP  !TOUT, onab            ; met: the host pulled CLK
.endm

        SETX vp0=1, vp1=1           ; both lines released (open drain: out 1, oe 1)
        LDI  OSR, #0                ; nothing pending
; ---- idle ----
idle:   WAIT P0                     ; CLK high: not inhibited
        JMP  !P1, rx                ; DATA low with CLK high: request-to-send
        MOV  X, OSR
        AND  X, #0x100
        JMP  !XZ, send              ; a byte of the chip is pending (interrupted, or the Resend)
        LDI  TR, #1
        WAIT TXNE, TR               ; up to one tick for a host byte
        LDI  X, #0                  ; slot (timeout path only): no effect
        JMP  TOUT, idle             ; none: watch the lines again
        PULL OSR                    ; the next host byte
        MOV  X, OSR
        ADD  X, #0x100              ; pending marker
        MOV  OSR, X
        JMP  idle                   ; check the lines again, then send
; ---- device to host ----
send:   MOV  ISR, OSR               ; copy for a resend after an abort
        LDI  Y, #1                  ; odd parity: Y = 1 xor the data bits = the parity bit
        LDI  X, #8
        JMP  !P0, idle              ; D1: inhibited meanwhile
        JMP  !P1, rx                ; D1: request-to-send meanwhile (the byte stays pending)
        ANCHOR                      ; tick grid of this frame
        SETV vp1=0                  ; start bit
        FALL 3, abort               ; T1 = 3u, then the 1st CLK fall
sbit:   LOWRISE abort               ; clocks 1-8
        WAIT !P0, TR
        LDI  TR, #5                 ; slot: the rest of the high phase
        JMP  !TOUT, abort
        ANCHOR                      ; the grid restarts here: no stale tick for the OUTB
        OUTB vp1                    ; data bit (LSB first), 3u + 4 cycles after the rise
        NOP
        NOP
        JMP  !P1, sb0               ; the bit on the line (3 cycles after the OUTB) into the parity
        XOR  Y, #1
sb0:    WAIT !P0, TR
        SETV vp0=0                  ; slot: fall
        JMP  !TOUT, abort
        DJNZ X, sbit
        MOV  OSR, Y                 ; the parity bit in OSR[0]
        LOWRISE abort               ; clock 9
        WAIT !P0, TR
        LDI  TR, #5                 ; slot
        JMP  !TOUT, abort
        ANCHOR
        OUTB vp1                    ; parity bit
        WAIT !P0, TR
        SETV vp0=0                  ; slot: fall
        JMP  !TOUT, abort
        LOWRISE abort               ; clock 10
        WAIT !P0, TR
        SETV vp1=1                  ; slot: stop bit (DATA released)
        JMP  !TOUT, abort
        FALL 5, abort
        LDI  TR, #8                 ; clock 11
        DELAY
        SETV vp0=1                  ; slot: 11th rise, frame complete
        LDI  OSR, #0                ; nothing pending
        LDI  TR, #16
        DELAY                       ; T5: no new start within 16u of the 11th rise
        LDI  TR, #1                 ; slot: no effect
        JMP  idle
abort:  SETV vp0=1, vp1=1           ; D6: the host pulled CLK; release both lines
        MOV  OSR, ISR               ; the byte stays pending: sent again, whole
        JMP  idle
; ---- host to device ----
rx:     ANCHOR                      ; request-to-send seen: tick grid of this frame
        CTL  CLR_ISR
        LDI  Y, #0                  ; parity over 8 data bits + parity bit: odd -> Y = 1
        LDI  X, #8
        LDI  TR, #8
        DELAY
        SETV vp0=0                  ; slot: the 1st CLK fall, 8u after the request was seen
rbit:   LOWRISE rxab                ; clocks 1-8
        WAIT !P0, TR
        LDI  TR, #5                 ; slot
        JMP  !TOUT, rxab
        ANCHOR                      ; the grid restarts here: no stale tick for the INB
        INB  vp1                    ; data bit (LSB first), 3u + 4 cycles after the rise
        JMP  !P1, rb0
        XOR  Y, #1
rb0:    WAIT !P0, TR
        SETV vp0=0                  ; slot: fall
        JMP  !TOUT, rxab
        DJNZ X, rbit
        LOWRISE rxab                ; clock 9: parity bit
        WAIT !P0, TR
        LDI  TR, #5                 ; slot
        JMP  !TOUT, rxab
        JMP  !P1, rp0
        XOR  Y, #1
rp0:    WAIT !P0, TR
        SETV vp0=0                  ; slot: fall
        JMP  !TOUT, rxab
        LOWRISE rxab                ; clock 10: stop bit
        WAIT !P0, TR
        LDI  TR, #5                 ; slot
        JMP  !TOUT, rxab
stp:    JMP  !P1, frm               ; stop bit low: framing error
        SETV vp1=0                  ; line-control bit: DATA pulled, 3u after the rise
        WAIT !P0, TR
        SETV vp0=0                  ; slot: fall of the line-control clock
        JMP  !TOUT, rxab
        LDI  TR, #8
        DELAY
        SETV vp0=1                  ; slot: rise of the line-control clock
        LDI  TR, #2
        DELAY
        SETV vp1=1                  ; slot: DATA released 2u after that rise
        JMP  YZ, bad
        PUSH ISR                    ; BYTE record 0x00bb
        JMP  post
frm:    LDI  Y, #0                  ; framing error: BAD whatever the parity
        WAIT !P0, TR                ; TR = 5
        SETV vp0=0                  ; slot: fall
        JMP  !TOUT, rxab
        LOWRISE rxab                ; one more clock
        WAIT !P0, TR
        LDI  TR, #5                 ; slot
        JMP  !TOUT, rxab
        JMP  stp                    ; DATA sampled 3u after the rise again
bad:    EXT  X, 8
        ADD  X, #0x100
        PUSH X                      ; BAD record 0x01bb
        LDI  OSR, #0x1FE            ; the chip's Resend FE, pending: before any TX FIFO byte (H7)
post:   LDI  TR, #16
        DELAY                       ; no new start within 16u of the release
        LDI  TR, #1                 ; slot: no effect
        JMP  idle
rxab:   SETV vp0=1, vp1=1           ; the host pulled CLK during its own frame: release both, no record
        JMP  idle

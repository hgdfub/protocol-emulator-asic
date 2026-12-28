; W11-FW-D1 (tier D, written after the RTL freeze): T5557 / ATA5577C (T55xx) reader, downlink half, fixed-bit-length
; protocol in normal downlink mode, on one core.
; Contract: docs/plans/w11/judge-d1/PROFILE.md r3, sections 1 and 3. One core, 60 of 256 words.
;
; PIN (core 0)
;   vp0 = COIL -> uo_out[4], push-pull (chip configuration OSEL_UO_B = 0x0020, LISTEN_CTL = 0). Low = field off.
;   vp3 has no pad: OUTB vp3 is only the shift of OSR. No input is read, no other pad is driven, nothing is pushed
;   to the RX FIFO.
;
; WHAT THE CHIP DOES BY ITSELF
;   The carrier: the NCO ticks every HALF clock cycles (NCO_PER = HALF * 256 in 16.8 format, fraction 0); the loop
;   PERIOD below sets COIL high after one tick and low after the next, so a carrier period is 2 * HALF cycles and
;   the duty is 50 %. The field comes on by itself HALF + 3 cycles after START and never goes off outside a gap.
;   The gating: a gap of N periods is 2 * N ticks that pass with COIL low (macro STOP); a field-on time of M periods
;   is M runs of PERIOD. Every count of periods is made here: the power-up time PU before the first command is
;   taken, the start gap SGAP, per bit D0 or D1 periods of field and the write gap WGAP (also behind the last bit),
;   the pause behind a command (its length comes from the host, the counting and the holding back of the next
;   command are the chip's), which bit is next, when the command ends.
;   Jitter: every COIL edge is made by the same two instructions (WAIT TICK; SETV) and falls 3 cycles after its tick;
;   the ticks are exactly HALF cycles apart, the phase is never restarted, and the code between a tick and the next
;   WAIT TICK is at most 19 cycles long (the author's simulator over all rows; HALF is 134 or more), so no WAIT TICK
;   ever finds its tick already gone. Every high and every carrier low is HALF cycles, every gap is
;   (2 * N + 1) * HALF cycles from fall to rise, and the jitter is zero clock cycles at all three carriers.
;
; WHAT THE HOST HANDS OVER (TX FIFO words per command; built by the bench from the row through the plan's tx_format)
;   head  1 word : n = number of bits of the command (2, 6, 34, 38 or 70; any 1 ... 127 is sent)
;   data  ceil(n / 15) words: bit 15 = 1 (a marker), bits 14..0 = 15 bits of the command in the order they are
;                  sent, the first one in bit 0; a short last chunk has zeros above its last bit
;   tail  1 word : the pause behind this command in carrier periods (1 ... 65535)
;   The protocol has no parity or checksum: the bit string is the command's fields in order (opcode, password,
;   lock bit, data, address). The host precomputes nothing about timing.
;   At most 7 words per command (protected write: 1 + 5 + 1), so a command always fits the TX FIFO at once.
;
; HOST CONFIGURATION (.config records below; the plan variants differ only in the .define lines)
;   plan      HALF  PU   SGAP WGAP D0  D1   carrier
;   t55       160   375  15   10   24  56   125 kHz, the data sheet's typical column
;   t55min    160   375  8    8    16  48   125 kHz, the lower end of every window
;   t55max    160   375  50   20   32  64   125 kHz, the upper end of every window
;   t55f100   200   375  15   10   24  56   100 kHz
;   t55f149   134   448  15   10   24  56   149.25 kHz (PU = 3 ms in periods of 6.7 us)
;
; BEHAVIOUR OUTSIDE THE ROWS
;   TX FIFO empty, between commands: the field stays on; the FIFO is looked at once per carrier period.
;   A command pushed during the power-up time: taken when PU periods of field have passed since START.
;   A command pushed while another is sent or its pause runs: stays in the FIFO until the pause is over, then
;   starts 2 periods later (one carrier period per word taken while idle).
;   The words of a command must all be in the FIFO before its 16th bit ends: later data words and the tail are
;   taken without looking first; if one is missing the program waits for it with the carrier stopped at low, which
;   on the air is one long gap (not met in the rows: a command is one host frame).
;   n = 0 or pause = 0 are not valid (the counters would run 65,536 times). A pause of 64 periods or less would
;   make the tag read the next start gap as one more write gap: the host's number, not checked here.
;
; KNOWN LIMITS
;   Downlink only: nothing is received from the tag (the contract has no reply path). Fixed-bit-length protocol
;   only (no fast downlink, no reference-pulse protocols). Timing constants are part of the program: another
;   timing or carrier needs another plan variant (same words but the LDI constants and the NCO period). Counts: PU,
;   D0, D1 1 ... 2047, SGAP, WGAP 1 ... 1023 periods; HALF 24 ... 65,535 cycles (below 24 the code between two
;   ticks no longer fits; above, the NCO period's 16 integer bits end).

.define HALF  160                   ; clock cycles per carrier half period
.define PU    375                   ; periods of field before the first command is taken
.define SGAP  15                    ; start gap, periods
.define WGAP  10                    ; write gap, periods
.define D0    24                    ; a 0: periods of field
.define D1    56                    ; a 1: periods of field

.config SHIFT_CTL, 0x0000           ; OSR shifts right (LSB first); no autopull, no autopush, stalling pulls
.config NCO_PER_L, (HALF * 256) & 0xFFFF
.config NCO_PER_H, HALF >> 8

.macro PERIOD                       ; one carrier period: high at a tick, low at the next
        WAIT TICK
        SETV vp0=1
        WAIT TICK
        SETV vp0=0
.endm

.macro STOP n                       ; n carrier periods are left out: 2n ticks pass with COIL low
        LDI  X, #(2 * n)
s:      WAIT TICK
        DJNZ X, s
.endm

.macro GETW dst                     ; next TX FIFO word into dst; the field stays on while there is none
g:      PERIOD
        WAIT !TXNE, POLL            ; FIFO empty: skip the PULL (TOUT = 0)
        PULL dst                    ; (slot) a word is there (TOUT = 1)
        JMP  !TOUT, g
.endm

        SETX vp0=0                  ; COIL driven, low
        LDI  X, #PU
pu:     PERIOD                      ; the field comes on by itself; PU periods before any command
        DJNZ X, pu
idle:   GETW TR                     ; head: n
        GETW OSR                    ; first data word
        STOP SGAP                   ; start gap
bit:    MOV  Y, OSR
        AND  Y, #1                  ; Y = the bit to send
        LDI  X, #D1
        JMP  !YZ, on
        LDI  X, #D0
on:     PERIOD
        DJNZ X, on
        STOP WGAP                   ; write gap, behind the last bit too
        MOV  Y, TR
        SUB  Y, #1
        JMP  YZ, done               ; that was bit n
        MOV  TR, Y
        OUTB vp3                    ; OSR >>= 1 (no tick is pending here; vp3 has no pad)
        MOV  Y, OSR
        SUB  Y, #1
        JMP  !YZ, bit               ; bits left in this word
        PULL OSR                    ; only the marker is left: the next data word
        JMP  bit
done:   GETW X                      ; tail: the pause in periods
pz:     PERIOD                      ; field on; the next command stays in the FIFO meanwhile
        DJNZ X, pz
        JMP  idle

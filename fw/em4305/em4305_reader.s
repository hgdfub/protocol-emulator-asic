; W11-FW-D1 (tier D, written after the RTL freeze): EM4205/EM4305 reader, downlink half, on one core.
; Contract: docs/plans/w11/judge-d1/PROFILE.md r3, sections 1 and 2. One core, 61 of 256 words.
; This is the mandatory form (src: wire, par=host). The form in which the chip makes the parity itself is
; em4305_reader_raw.s (src: raw, par=chip).
;
; PIN (core 0)
;   vp0 = COIL -> uo_out[4], push-pull (chip configuration OSEL_UO_B = 0x0020, LISTEN_CTL = 0). Low = field off.
;   vp3 has no pad: OUTB vp3 is only the shift of OSR. No input is read, no other pad is driven, nothing is pushed
;   to the RX FIFO.
;
; WHAT THE CHIP DOES BY ITSELF
;   The carrier: the NCO ticks every HALF clock cycles (NCO_PER = HALF * 256 in 16.8 format, fraction 0); the loop
;   PERIOD below sets COIL high after one tick and low after the next, so a carrier period is 2 * HALF cycles and
;   the duty is 50 %. The field comes on by itself HALF + 3 cycles after START and never goes off outside a stop.
;   The gating: a stop of N periods is 2 * N ticks that pass with COIL low (macro STOP); a burst of M periods is M
;   runs of PERIOD. Every count of periods is made here: the power-up time PU before the first command is taken, the
;   first field stop FFS, a 1 = ONE periods of field, a 0 = ON0 periods of field and STOPN periods without, the pause
;   behind a command (its length comes from the host, the counting and the holding back of the next command are the
;   chip's), which bit is next, when the command ends.
;   Jitter: every COIL edge is made by the same two instructions (WAIT TICK; SETV) and falls 3 cycles after its tick;
;   the ticks are exactly HALF cycles apart, the phase is never restarted, and the code between a tick and the next
;   WAIT TICK is at most 19 cycles long (the author's simulator over all rows; HALF is 134 or more), so no WAIT TICK
;   ever finds its tick already gone. Every high and every carrier low is HALF cycles, every stop is
;   (2 * N + 1) * HALF cycles from fall to rise, and the jitter is zero clock cycles at all three carriers. A carrier
;   whose half period is not a whole number of clock cycles (150.0 kHz = 133.33) would get half periods of 133 and
;   134 cycles from the same NCO (one cycle of jitter); the contract's limit row is 149.25 kHz (134) for that reason.
;
; WHAT THE HOST HANDS OVER (TX FIFO words per command; built by the bench from the row through the plan's tx_format)
;   head  1 word : n = number of bits of the command on the air (2 ... 127)
;   data  ceil(n / 15) words: bit 15 = 1 (a marker), bits 14..0 = 15 bits of the command exactly as they go on the
;                  air, the first one in bit 0; a short last chunk has zeros above its last bit
;   tail  1 word : the pause behind this command in carrier periods (1 ... 65535)
;   With src: wire the bit string is complete: the leading 0, the command and address parity, the row and column
;   parity and the final 0 come from the host (par=host). The host precomputes nothing about timing.
;   At most 6 words per command (Write Word: 1 + 4 + 1), so a command always fits the TX FIFO at once.
;
; HOST CONFIGURATION (.config records below; the plan variants differ only in the .define lines)
;   plan       HALF  PU   FFS ON0 STOPN ONE   carrier
;   em125      160   413  55  18  14    32    125 kHz
;   em125s23   160   413  55  18  23    32    125 kHz, stop of a 0 = 23 periods (a 0 is then 41 periods long)
;   em100      200   413  55  18  14    32    100 kHz
;   em149      134   493  55  18  14    32    149.25 kHz (PU = 3.3 ms in periods of 6.7 us)
;
; BEHAVIOUR OUTSIDE THE ROWS
;   TX FIFO empty, between commands: the field stays on; the FIFO is looked at once per carrier period.
;   A command pushed during the power-up time: taken when PU periods of field have passed since START.
;   A command pushed while another is sent or its pause runs: stays in the FIFO until the pause is over, then
;   starts 2 periods later (one carrier period per word taken while idle).
;   The words of a command must all be in the FIFO before its 16th bit ends: later data words and the tail are
;   taken without looking first; if one is missing the program waits for it with the carrier stopped at low, which
;   on the air is a field stop that no command has (not met in the rows: a command is one host frame).
;   n = 0 or pause = 0 are not valid (the counters would run 65,536 times).
;
; KNOWN LIMITS
;   Downlink only: nothing is received from the tag (the contract has no reply path). Timing constants are part of
;   the program: another stop length or carrier needs another plan variant (same words but the LDI constants and
;   the NCO period). Counts: PU, ONE, ON0 1 ... 2047, FFS, STOPN 1 ... 1023 periods; HALF 24 ... 65,535 cycles (below
;   24 the code between two ticks no longer fits; above, the NCO period's 16 integer bits end).

.define HALF  160                   ; clock cycles per carrier half period
.define PU    413                   ; periods of field before the first command is taken
.define FFS   55                    ; first field stop, periods
.define ON0   18                    ; a 0: periods of field before its stop
.define STOPN 14                    ; a 0: periods of the stop
.define ONE   32                    ; a 1: periods of field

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
        STOP FFS                    ; first field stop
bit:    MOV  Y, OSR
        AND  Y, #1                  ; Y = the bit to send
        LDI  X, #ONE
        JMP  !YZ, on
        LDI  X, #ON0
on:     PERIOD
        DJNZ X, on
        JMP  !YZ, next              ; a 1 has no stop
        STOP STOPN
next:   MOV  Y, TR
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

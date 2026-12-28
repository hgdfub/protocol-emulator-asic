; W11-FW-D1 (tier D, written after the RTL freeze): EM4205/EM4305 reader, downlink half, on one core:
; the optional form of the contract (src: raw, par=chip). The host hands over the command code, the address and
; the data word as they are; the chip makes the frame: the start 0, the parity of the command code, the two zeros
; and the parity of the address field, the four row parities, the eight column parities and the final 0.
; Contract: docs/plans/w11/judge-d1/PROFILE.md r3, sections 1, 2 and 2.4. One core, 121 of 256 words.
; The mandatory form (src: wire, par=host) is em4305_reader.s; carrier, gating and timing are the same code.
;
; PIN (core 0)
;   vp0 = COIL -> uo_out[4], push-pull (chip configuration OSEL_UO_B = 0x0020, LISTEN_CTL = 0). Low = field off.
;   vp3 has no pad: OUTB vp3 is only the shift of OSR. No input is read, no other pad is driven, nothing is pushed
;   to the RX FIFO (ISR is used as an 8-bit ring for the column parities and never pushed).
;
; WHAT THE CHIP DOES BY ITSELF
;   Carrier, gating, every count of periods, power-up time and pause: as em4305_reader.s (the NCO ticks every HALF
;   clock cycles, every COIL edge is WAIT TICK; SETV, zero jitter).
;   The frame: a command is sent as groups of r bits, r counted down in TR:
;     the start bit        r = 1   the "parity" of no bits = 0
;     the command code     r = 4   cc0 cc1 cc2, P
;     the address field    r = 7   A0 A1 A2 A3, 0, 0, P            (only if the head word says so)
;     the data field       r = 45  4 x (8 data bits, P), PC0 ... PC7, 0   (only if the head word says so)
;   The last bit of a group (r = 1) is the even parity of the bits of the raw string sent since the last parity bit
;   (event flag EV0, turned over by every 1); in the data field r = 37, 28, 19 and 10 are parity bits as well (the
;   four rows). The column parities are kept in a ring of 8 bits (ISR[7:0], shifted left): for every data bit the
;   oldest bit of the ring is its column's parity so far, and it goes back in turned over by a 1; after four rows
;   the ring holds PC0 ... PC7, oldest first, and r = 9 ... 2 send them. The final 0 is the parity of nothing.
;   Event flags (this core only; all cleared when a command is taken): EV0 parity, EV1 address field running (its
;   r = 3 and 2 are the two zeros), EV3 column parities running, EV4 / EV5 / EV6 command code / address field /
;   data field still to come.
;
; WHAT THE HOST HANDS OVER (TX FIFO words per command; built by the bench from the row through the plan's tx_format)
;   head  1 word : bit 0 = the command has an address field, bit 1 = it has a data field
;   data  1 or 3 words: bit 15 = 1 (a marker), bits 14..0 = 15 bits of the raw string cc0 cc1 cc2 [A0 A1 A2 A3]
;                  [D0 ... D31] (3, 7, 35 or 39 bits), the first one in bit 0; a short last chunk has zeros above
;   tail  1 word : the pause behind this command in carrier periods (1 ... 65535)
;   The host precomputes no parity, no framing bit and nothing about timing. It says which fields the command has
;   (the chip does not decode the command code for that) and how long the tag needs afterwards.
;   At most 5 words per command.
;
; HOST CONFIGURATION (.config records below; the plan variants differ only in the .define lines)
;   plan          HALF  PU   FFS ON0 STOPN ONE   carrier
;   em125raw      160   413  55  18  14    32    125 kHz
;   em125s23raw   160   413  55  18  23    32    125 kHz, stop of a 0 = 23 periods
;   em100raw      200   413  55  18  14    32    100 kHz
;   em149raw      134   493  55  18  14    32    149.25 kHz
;
; BEHAVIOUR OUTSIDE THE ROWS
;   As em4305_reader.s for an empty TX FIFO, a command pushed early or while another runs, and a missing word.
;   A head word 0 sends the start bit and the command code only (5 bits; no such command exists).
;
; KNOWN LIMITS
;   As em4305_reader.s. The three INBC of this program run where no tick is pending (the assembler and the
;   reference model report every INBC because it would take a pending tick; the author's simulator notes one that
;   does, and none does). The code between a tick and the next WAIT TICK is at most 47 cycles long.

.define HALF  160                   ; clock cycles per carrier half period
.define PU    413                   ; periods of field before the first command is taken
.define FFS   55                    ; first field stop, periods
.define ON0   18                    ; a 0: periods of field before its stop
.define STOPN 14                    ; a 0: periods of the stop
.define ONE   32                    ; a 1: periods of field

.config SHIFT_CTL, 0x0200           ; OSR shifts right (LSB first); ISR shifts left, the new bit into bit 0; no
                                    ; autopull, no autopush, stalling pulls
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
idle:   GETW Y                      ; head: which fields the command has
        EVTC #0xFF
        EVTS ev4                    ; the command code is to come
        MOV  X, Y
        AND  X, #1
        JMP  XZ, h1
        EVTS ev5                    ; an address field is to come
h1:     AND  Y, #2
        JMP  YZ, h2
        EVTS ev6                    ; a data field is to come
h2:     GETW OSR                    ; first word of the raw string
        STOP FFS                    ; first field stop
        LDI  Y, #1                  ; the start bit: a group of its parity bit only
gset:   MOV  TR, Y
bit:    MOV  Y, TR                  ; r = bits left in this group, this one included
        SUB  Y, #1
        JMP  YZ, par                ; r = 1: the group's parity bit
        SUB  Y, #9
        JMP  YZ, par10              ; r = 10: the parity of the fourth data row
        SUB  Y, #9
        JMP  YZ, par                ; r = 19: of the third
        SUB  Y, #9
        JMP  YZ, par                ; r = 28: of the second
        SUB  Y, #9
        JMP  YZ, par                ; r = 37: of the first
        JMP  EV3, col               ; r = 9 ... 2 of the data field: the column parities
        JMP  !EV1, data
        MOV  Y, TR                  ; address field: r = 7 ... 4 are A0 ... A3, r = 3 and 2 the two zeros
        AND  Y, #4
        JMP  YZ, air                ; (Y = 0: a zero)
data:   MOV  Y, OSR
        SUB  Y, #1
        JMP  !YZ, d1
        PULL OSR                    ; only the marker is left: the next word of the raw string
d1:     MOV  Y, OSR
        AND  Y, #1                  ; Y = the next bit of the raw string
        EXT  X, 8
        AND  X, #128                ; X = the oldest bit of the ring: this bit's column parity so far
        JMP  YZ, d0
        INBC XZ                     ; a 1: the column's parity goes back in turned over ...
        JMP  EV0, t1                ; ... and the group's parity turns over
        EVTS ev0
        JMP  dsh
t1:     EVTC ev0
        JMP  dsh
d0:     INBC !XZ                    ; a 0: the column's parity goes back in as it was
dsh:    OUTB vp3                    ; OSR >>= 1 (no tick is pending here; vp3 has no pad)
        JMP  air
col:    EXT  Y, 8
        AND  Y, #128                ; Y = the oldest bit of the ring: the next column parity
        INBC ALWAYS                 ; turn the ring by one place (what goes in is not used)
        JMP  air
par10:  EVTS ev3                    ; behind this parity bit: the column parities
par:    LDI  Y, #0
        JMP  !EV0, air
        EVTC ev0                    ; the next group starts from even
        LDI  Y, #1
air:    LDI  X, #ONE                ; send the bit Y (zero or not)
        JMP  !YZ, on
        LDI  X, #ON0
on:     PERIOD
        DJNZ X, on
        JMP  !YZ, bend              ; a 1 has no stop
        STOP STOPN
bend:   MOV  Y, TR
        SUB  Y, #1
        MOV  TR, Y
        JMP  !YZ, bit               ; bits left in this group
        JMP  EV4, gc                ; the start bit is out: the command code
        JMP  EV5, ga                ; then the address field, if the command has one
        JMP  EV6, gd                ; then the data field, if it has one
        GETW X                      ; the command is out. Tail: the pause in periods
pz:     PERIOD                      ; field on; the next command stays in the FIFO meanwhile
        DJNZ X, pz
        JMP  idle
gc:     EVTC ev4
        LDI  Y, #4                  ; cc0 cc1 cc2 P
        JMP  gset
ga:     EVTC ev5
        EVTS ev1
        LDI  Y, #7                  ; A0 A1 A2 A3 0 0 P
        JMP  gset
gd:     EVTC ev1|ev6
        CTL  CLR_ISR                ; the column parities start from zero
        LDI  Y, #45                 ; 4 x (8 data bits, P), PC0 ... PC7, 0
        JMP  gset

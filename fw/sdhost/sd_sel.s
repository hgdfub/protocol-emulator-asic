; sd_sel.s - SD memory card host, SD mode, command line: card identification, then CMD7 (select) and CMD13
; (status) addressed with the RCA the card chose; one core. The program of plan `sel` (optional row O03 of
; docs/plans/w11/judge-d2/PROFILE.md r1 section 2.8). The plans `init` and `init100` run sd_host.s, which ends
; after CMD3; this program is sd_host.s with the changes listed under DIFFERENCES. (W11-FW-D2; chip unchanged.)
;
; WHAT THE CHIP DOES BY ITSELF (one core)
;   everything sd_host.s does (clock, 84 clocks, CMD0, CMD8, CMD55 + ACMD41 until ready, CMD2, CMD3; CRC7 of
;   every command made by the bit engine; responses captured, CRC7 of R7 / R1 / R6 and of the CID in R2 checked,
;   R7 echo checked; version branch; 65-rise time-out), and then: takes the RCA out of the R6 response, builds
;   CMD7 and CMD13 with that RCA in argument bits 31-16, computes their CRC7 (over a value only the card knew),
;   receives and checks both R1 responses.
; WHAT THE HOST COMPUTER SUPPLIES
;   the same as for sd_host.s: the configuration below, TR = the half clock period (48), and exactly one TX word
;   0x01PP before START. Nothing else; nothing after START. The host never sees the RCA before the chip used it.
;
; PINS      vp0 = CLK = uio[0] push-pull; vp1 = CMD = uio[1] push-pull with output enable, input uio_in[1];
;           vp2 is no pad (the target of 8 dummy shifts)
; HOST CONFIGURATION  as sd_host.s (the .config records below; chip: OSEL_UIO_A (0x03) = 0x0021, LISTEN_CTL = 0).
;   The program itself rewrites SHIFT_CTL to 0x0300 after CMD3 (OSR taken from bit 15 instead of bit 10).
; RX RECORDS (rx_format as sd_host.s: ok 1, crc 2, echo 3, done 4, abort 5, none 0xFFFF, tail low)
;   as sd_host.s up to the verdict of CMD3's response; then the three R1 words and the verdict of CMD7, the
;   three R1 words and the verdict of CMD13, then `done`; a missing response or a wrong CRC7: `none` / `crc`,
;   then `abort`. The ninth R2 word holds the last 8 bits in its low byte, 0 in its high byte.
; ERROR CASES  as sd_host.s; CMD7 / CMD13 without response: `none`, `abort`; wrong CRC7 in their R1: `crc`, `abort`.
; KNOWN LIMITS  as sd_host.s, and:
;   - CMD0 is told from the later commands by the TX FIFO still holding the TX word (it is taken for CMD8): the
;     host must push exactly one TX word. With a second word left in the FIFO every command would be taken for
;     CMD0 (no response awaited).
;   - R1 of CMD7 is taken as R1 on CMD (no busy on DAT0: no data line is connected).
;
; DIFFERENCES FROM sd_host.s
;   1. ev0 no longer marks CMD0 (see the limit above): ev0 = "CMD7 or CMD13"; CMD13 = ev0 + ev2.
;   2. A wrong CRC7 is kept in ev7 (not in Y), so that Y can hold the RCA from bit 24 of the R6 to the end.
;   3. After each pushed word ISR gets the word back (MOV ISR, OSR): ISR always holds the last 16 bits received
;      and the word count restarts; 24 bits into the R6, ISR is therefore response bits 39-24 = the RCA.
;   4. The transmit loop exists twice (first piece, second piece), so that the three lengths of the second piece
;      (11, 24, 32 bits) are chosen inside one clock period of at most 107 cycles.
;   5. CMD7 / CMD13: first piece = the 8 header bits (LDI OSR, shifted to bits 15-8 by 8 OUTB to vp2), second
;      piece = Y = the RCA and 16 zeros; the end bit of every command is taken from OSR = 0xFFFF.
;
; EVENT FLAGS  ev0 CMD7/CMD13; ev1 C8 (CMD8); ev2 S (CMD55; with ev0: CMD13); ev3 A (ACMD41); ev4 L (CMD2);
;   ev5 HCS0; ev6, ev7 the phase of the plain clock loop as in sd_host.s; while receiving: ev6 = the CRC7 is
;   judged, ev7 = second stage reached (R7: echo done, R2: first 8 bits done, R6: RCA taken), after the CRC7 is
;   judged ev7 = wrong CRC7.
; REGISTERS  X counter and scratch; Y second piece of the command / echo state / busy bit, from the R6 on the
;   RCA; OSR the piece being sent, the last pushed word while receiving; TR the half period (host).
; ONE CLOCK PERIOD  as sd_host.s: 2 * TR + 5 = 101 cycles; 104 to 107 at the two places inside a command where the
;   program reloads, up to 109 in the period that ends at a start-bit rise and in the one after an end-bit rise.

.define BE_TX   0x11                ; TX_EN | CRC_EN
.define BE_RX   0x12                ; RX_EN | CRC_EN
.define V_OK    1
.define V_CRC   2
.define V_ECHO  3
.define V_DONE  4
.define V_ABORT 5

.config SHIFT_CTL, 0x030B
.config T_CFG, 0
.config NCO_PER_L, 0xFFFF
.config NCO_PER_H, 0xFF
.config NCO_H_L, 0x0100
.config NCO_H_H, 0
.config NCO_CTL, 0
.config BE_CTL, BE_TX
.config CRC_POLY, 0x09
.config CRC_INIT, 0
.config CRC_XOROUT, 0
.config CRC_RESID, 0
.config BE_FMT, 0x01A0              ; CRC_W = 6 (7 bits), CRC_MSB_OUT
.config VPIN_IN, 0x0065             ; vp0 <- uio_in[0], vp1 <- uio_in[1]
.config VPIN_OD, 0
.config BE_PINS, 0x05               ; VP_A = VP_B = vp1

start:  SETX vp0=0, vp1=1           ; CLK driven low, CMD driven high
        EVTC ev0|ev1|ev2|ev3|ev4|ev5|ev6|ev7
        CTL  CRC_INIT
        LDI  Y, #0
        LDI  OSR, #0x200            ; CMD0: 0x40 << 3
        LDI  X, #84                 ; 84 clocks with CMD high before the first start bit (H2: 74)
        JMP  pb

; ---- before every later command: CMD driven high, engine to transmit, CRC cleared, 9 clocks ----------------
pro:    LDI  X, #BE_TX
        CFGW BE_CTL, X
        CTL  CRC_INIT
        EVTC ev6|ev7
        SETX vp1=1
        LDI  X, #9

; ---- the plain clock loop: X periods -----------------------------------------------------------------------
pb:     DELAY
        ANCHOR
        SETV vp0=0
        DELAY
        SETV vp0=1
        JMP  EV7, hchk              ; waiting for a start bit (or the last clocks)
pbn:    DJNZ X, pb
        JMP  EV7, hdone
        JMP  EV6, tdone             ; the end bit is out
        LDI  X, #8                  ; CMD7 / CMD13: first piece = the 8 header bits
        JMP  EV0, txb
        LDI  X, #16                 ; first piece: 16 bits ...
        JMP  !EV1, txb
        LDI  X, #29                 ; ... CMD8: 29 bits, so that the TX word is the last 11

; ---- the transmit loops: X bits of OSR ---------------------------------------------------------------------
txb:    DELAY
        OUTB vp1                    ; the bit goes out at the tick after the ANCHOR, with the fall
        ANCHOR
        SETV vp0=0
        DELAY
        SETV vp0=1
        DJNZ X, txb
        MOV  OSR, Y                 ; second piece
        LDI  X, #11
        JMP  EV1, txc               ; CMD8: the TX word
        LDI  X, #32
        JMP  EV0, txc               ; CMD7 / CMD13: the RCA and 16 zeros
        LDI  X, #24
txc:    DELAY
        OUTB vp1
        ANCHOR
        SETV vp0=0
        DELAY
        SETV vp0=1
        DJNZ X, txc
        EVTS ev6
        OUTCRC 7                    ; the CRC7 of the 40 bits, on the next 7 ticks
        SUB  X, #1                  ; X = 0xFFFF
        MOV  OSR, X
        OUTB vp1                    ; the end bit, held through the CRC
        LDI  X, #8
        JMP  pb
tdone:  WAIT TXNE, POLL             ; the TX word is still in the FIFO: this was CMD0
        SETD vp1=0                  ; (slot: a later command) release CMD before the first fall after the end bit
        JMP  !TOUT, drv8            ; CMD0: no response exists
        EVTS ev7
        LDI  X, #65                 ; a start bit at any of the next 65 rises
        JMP  pb
hchk:   JMP  P1, pbn                ; CMD high at this rise: no start bit
        LDI  X, #BE_RX              ; start bit: the engine samples it at the next tick
        CFGW BE_CTL, X
        CTL  CRC_INIT               ; applied at that tick, before the bit
        CTL  CLR_ISR
        EVTC ev6|ev7
        LDI  X, #8
        JMP  EV4, rxl
        LDI  X, #9
        JMP  EV3, rxl
        LDI  X, #40
        JMP  EV1, rxl
        LDI  X, #47
        JMP  EV2, rxl               ; CMD55, CMD13
        JMP  EV0, rxl               ; CMD7
        LDI  X, #24                 ; CMD3: the RCA is in ISR after 24 bits

; ---- the receive loop: X bits into ISR, a word pushed every 16 ---------------------------------------------
rxl:    DELAY
        ANCHOR                      ; sample
        SETV vp0=0
        DELAY
        INB  vp1, ss vp0.OUT=1
        JMP  BITC, wpush
rxn:    DJNZ X, rxl
        JMP  EV6, rfin              ; all bits in
        JMP  EV3, a9
        JMP  EV7, c47
        JMP  EV4, l8
        JMP  EV1, echo
        JMP  EV2, c47               ; CMD55, CMD13 after 47 bits
        JMP  EV0, c47               ; CMD7 after 47 bits
        MOV  Y, ISR                 ; CMD3 after 24 bits: ISR = response bits 39-24 = the RCA
        EVTS ev7
        LDI  X, #23
        JMP  rxl
echo:   EVTS ev7                    ; R7 after 40 bits: ISR[7:0] = echoed pattern, OSR = word 2
        EXT  X, 8
        ADD  X, #256
        JMP  XNEY, ebad             ; pattern differs from the TX word 0x01PP
        MOV  X, OSR
        AND  X, #15
        SUB  X, #1
        JMP  !XZ, ebad              ; voltage accepted is not 0001
        LDI  Y, #0                  ; echo right
ebad:   LDI  X, #7
        JMP  rxl
c47:    EVTS ev6                    ; all but the end bit in: CRC_OK is the verdict over data + CRC7
        EVTC ev7
        JMP  CRCOK, cok
        EVTS ev7                    ; wrong CRC7
cok:    LDI  X, #1
        JMP  rxl
a9:     EVTS ev6                    ; R3 after 9 bits: ISR[0] = bit 39, the busy bit (1 = ready)
        EXT  Y, 1
        LDI  X, #39
        JMP  rxl
wpush:  MOV  OSR, ISR
        PUSH ISR
        MOV  ISR, OSR               ; ISR keeps the last 16 bits; the word count restarts
        JMP  rxn
l8:     EVTS ev7                    ; R2 after 8 bits: the CRC7 inside it covers what follows
        CTL  CRC_INIT
        LDI  X, #127
        JMP  rxl
rfin:   JMP  EV3, vok               ; R3: no CRC
        JMP  !EV4, rf2
        EXT  X, 8
        PUSH X                      ; R2: the last 8 bits, low byte
rf2:    JMP  EV7, vcrc
        JMP  !EV1, vok
        JMP  YZ, vok                ; R7: echo right
        LDI  X, #V_ECHO
        JMP  vbad
vcrc:   LDI  X, #V_CRC
vbad:   PUSH X
abort:  LDI  X, #V_ABORT
        JMP  fin
vok:    LDI  X, #V_OK
        PUSH X
next:   JMP  EV0, seln
        JMP  EV1, drv55
        JMP  EV2, drv41
        JMP  EV3, aft41
        JMP  EV4, drv3
        EVTS ev0                    ; CMD3 answered: CMD7 with the RCA (Y)
        LDI  X, #0x300
        CFGW SHIFT_CTL, X           ; OSR is taken from bit 15 from here on
        LDI  OSR, #0x47             ; 0, 1, index 7
shl8:   LDI  X, #8
shl:    OUTB vp2                    ; (vp2 is no pad) the header moves to bits 15-8
        DJNZ X, shl
        JMP  pro
seln:   JMP  EV2, sdone             ; CMD13 answered
        EVTS ev2                    ; CMD7 answered: CMD13 with the RCA
        LDI  OSR, #0x4D             ; 0, 1, index 13
        JMP  shl8
sdone:  LDI  X, #V_DONE
fin:    PUSH X
        SETX vp1=1                  ; CMD high, no further start bit
        EVTC ev6
        EVTS ev7
        LDI  X, #9                  ; the last clocks
        JMP  pb
hdone:  JMP  EV6, hfail
        PARK
hfail:  LDI  X, #0                  ; 65 rises without a start bit
        SUB  X, #1
        PUSH X                      ; none = 0xFFFF
        JMP  !EV1, abort
        EVTS ev5                    ; no R7: a Version 1.x card, HCS = 0

; ---- the commands ------------------------------------------------------------------------------------------
drv55:  EVTC ev1|ev2|ev3|ev4
        EVTS ev2
        LDI  Y, #0
        LDI  OSR, #0x3B8            ; 0x77 << 3
        JMP  pro
drv8:   EVTS ev1
        PULL Y                      ; the TX word 0x01PP
        LDI  OSR, #0x240            ; 0x48 << 3
        JMP  pro
drv41:  EVTC ev2
        EVTS ev3
        LDI  Y, #0x7FC              ; argument bits 23-15 (the voltage window), then zeros
        LDI  OSR, #0x34A            ; 0x69, then argument bits 31-29 = 010: HCS
        JMP  !EV5, pro
        LDI  OSR, #0x348            ; HCS = 0
        JMP  pro
aft41:  JMP  YZ, drv55              ; busy: another round
        EVTC ev3
        EVTS ev4
        LDI  Y, #0
        LDI  OSR, #0x210            ; 0x42 << 3
        JMP  pro
drv3:   EVTC ev4
        LDI  OSR, #0x218            ; 0x43 << 3 (Y is 0)
        JMP  pro

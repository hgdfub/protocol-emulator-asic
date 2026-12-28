; sd_host.s - SD memory card host, SD mode, command line: the whole card identification on one core
; (W11-FW-D2; contract docs/plans/w11/judge-d2/PROFILE.md r1 section 2; chip unchanged, RTL frozen).
;
; WHAT THE CHIP DOES BY ITSELF (one core, no other core used)
;   makes the SD clock; >= 74 clocks with CMD high; builds CMD0, CMD8, CMD55, ACMD41, CMD2, CMD3 (start bit,
;   transmission bit, index, argument); computes the CRC7 of every command in the bit engine (W = 7, polynomial
;   x^7 + x^3 + 1, start value 0) and sends it with OUTCRC; releases CMD; finds the response's start bit at any
;   of the 65 clock rises after the command's end bit (response gap 0 to 64), or reports the response missing;
;   receives 48 or 136 bits; checks the CRC7 of R7, R1 and R6 with the same engine (residual 0 after 40 bits +
;   CRC7, tested before the end bit) and the CRC7 inside R2; checks the R7 echo (bits 19-16 = 0001, bits 15-8 = the check pattern);
;   takes the version branch (no R7: HCS = 0); repeats CMD55 + ACMD41 while the busy bit (R3 bit 39) is 0, with
;   no round limit; stops by itself on a missing response, a wrong CRC7 or a wrong echo.
; WHAT THE HOST COMPUTER SUPPLIES
;   the configuration below (constants), TR = the half clock period in chip cycles (the only value that differs
;   between the 400 kHz and the 100 kHz plan), and one TX word 0x01PP (PP = the check pattern of CMD8) pushed
;   before START. No command, no argument, no CRC, no decision. Nothing is pushed after START.
;
; PINS      vp0 = CLK = uio[0], push-pull, driven from the first instruction (low) to the end
;           vp1 = CMD = uio[1], push-pull with output enable; input uio_in[1]; released while a response is due
; HOST CONFIGURATION (core 0; the .config records below) and chip: OSEL_UIO_A (0x03) = 0x0021, LISTEN_CTL (0x05) = 0
;   SHIFT_CTL 0x030B: OSR 11 bits MSB first (a command is sent in two pieces of an 11-bit LDI each), ISR 16 bits
;   MSB first, no autopull, no autopush, NOSTALL = 0 (a full RX FIFO stretches the clock, no word is lost)
;   NCO period maximal, H = 1: one tick, the cycle after each ANCHOR: the engine acts once per clock period
;   BE_PINS: VP_A = VP_B = vp1; CRC: W = 7, POLY 0x09, INIT 0, RESID 0, sent MSB first
;   registers: TR = half period: 48 (period 101 cycles = 2,525 ns; 106 to 108 at the three places inside a
;   command where the program reloads) or 185 (period 375 cycles = 9,375 ns; 380 to 382)
; RX RECORDS (rx_format: ok 0x0001, crc 0x0002, echo 0x0003, done 0x0004, abort 0x0005, none 0xFFFF, tail low)
;   for every command but CMD0: `none`, or the response as 16-bit words in the order received (start bit in bit
;   15 of the first word; 3 words, 9 for R2 with the last 8 bits in the low byte of the ninth) and a verdict
;   `ok` / `crc` / `echo`; after CMD3's verdict `done`; after a stop `abort`. Then 9 more clocks and the core parks.
; ERROR CASES  no R7: `none`, HCS = 0, go on. No R1, R3, R2 or R6: `none`, `abort`. Wrong CRC7 in R7, R1, R6:
;   the words, `crc`, `abort`. Right CRC7 and wrong echo in R7: the words, `echo`, `abort`. After a stop CMD
;   is driven high, 9 clocks follow, no further start bit.
; KNOWN LIMITS
;   - R3 is not checked (it has no CRC). R2: the CRC7 over the 120 CID bits is checked (`crc`, `abort` when
;     wrong; the optional row O02), nothing else of it.
;   - CMD7 and CMD13 are not sent (optional row O03); no data line.
;   - No TX word in the FIFO: the core waits before CMD8 with the clock stopped (after CMD0).
;   - While a push waits on a full RX FIFO the clock is stopped (high); if the host leaves the FIFO full for more
;     than 65,536 chip cycles in the middle of a response, the free-running NCO gives the engine one extra sample
;     and the CRC verdict of that response is wrong. The bench polls every 1,000 cycles.
;   - A response whose start bit comes earlier than gap 2 is taken like any other (gap 0 and 1 are not refused).
;   - The command index, transmission bit and end bit of a response are returned in the words, not checked.
;
; EVENT FLAGS as state (chip-wide; no other core runs):
;   ev0 N   the command is CMD0 (no response)          ev4 L   CMD2 (136-bit response)
;   ev1 C8  CMD8 (R7, echo check, missing = legal)      ev5 HCS0  CMD8 was not answered
;   ev2 S   CMD55                                       ev6 PH0, ev7 PH1  phase of the plain clock loop:
;   ev3 A   ACMD41 (R3: no CRC check, busy bit)             00 before a command, 01 CRC7 + end bit,
;                                                           11 waiting for the start bit, 10 the last clocks;
;                                                           while receiving: PH1 = echo done (R2: first 8
;                                                           bits done), PH0 = CRC done
; REGISTERS  X loop counter and scratch; Y the second piece of the command (TX word 0x01PP for CMD8, 0x7FC for
;   ACMD41, else 0), then the verdict state (0 good, 2 wrong CRC, TX word = wrong echo; busy bit after R3);
;   OSR the piece being sent, then the last pushed response word; TR the half period (host).
; ONE CLOCK PERIOD in every loop: DELAY (high); engine tick (ANCHOR: a command bit or CRC bit goes out with the
;   fall, or the response bit that was valid through the high time is sampled 2 cycles before the fall); fall;
;   DELAY (low); rise. CMD therefore changes at a fall, never near a rise; a response bit is sampled later than
;   the whole low time after the fall that produced it and before the next fall.
;   (The assembler's "outb-before-emission" warnings on the two OUTB lines are expected: it cannot see that the
;   tick after each ANCHOR emits the bit before the next OUTB; the reference model reports no overwrite.)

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
        EVTS ev0                    ; CMD0
        LDI  OSR, #0x200            ; 0x40 << 3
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
        LDI  X, #16                 ; first piece: 16 bits ...
        JMP  !EV1, txb
        LDI  X, #29                 ; ... CMD8: 29 bits, so that the TX word is the last 11

; ---- the transmit loop: X bits of OSR ----------------------------------------------------------------------
txb:    DELAY
        OUTB vp1                    ; the bit goes out at the tick after the ANCHOR, with the fall
        ANCHOR
        SETV vp0=0
        DELAY
        SETV vp0=1
        DJNZ X, txb
        JMP  EV6, tail
        EVTS ev6
        MOV  OSR, Y                 ; second piece
        LDI  X, #24
        JMP  !EV1, txb
        LDI  X, #11
        JMP  txb
tail:   OUTCRC 7                    ; the CRC7 of the 40 bits, on the next 7 ticks
        LDI  OSR, #0x400
        OUTB vp1                    ; the end bit, held through the CRC
        LDI  X, #8
        JMP  pb
tdone:  JMP  EV0, next              ; CMD0: no response exists
        SETD vp1=0                  ; release CMD before the first fall after the end bit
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
        JMP  !EV1, c47
        EVTS ev7                    ; R7 after 40 bits: ISR[7:0] = echoed pattern, OSR = word 2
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
        JMP  CRCOK, cok
        LDI  Y, #2
cok:    LDI  X, #1
        JMP  rxl
a9:     EVTS ev6                    ; R3 after 9 bits: ISR[0] = bit 39, the busy bit (1 = ready)
        EXT  Y, 1
        LDI  X, #39
        JMP  rxl
wpush:  MOV  OSR, ISR
        PUSH ISR
        JMP  rxn
l8:     EVTS ev7                    ; R2 after 8 bits: the CRC7 inside it covers what follows
        CTL  CRC_INIT
        LDI  X, #127
        JMP  rxl
rfin:   JMP  EV3, vok               ; R3: no CRC
        JMP  !EV4, rf2
        PUSH ISR                    ; R2: the last 8 bits, low byte
rf2:    JMP  YZ, vok
        LDI  X, #V_ECHO
        SUB  Y, #2
        JMP  !YZ, vbad
        LDI  X, #V_CRC
vbad:   PUSH X
abort:  LDI  X, #V_ABORT
        JMP  fin
vok:    LDI  X, #V_OK
        PUSH X
next:   JMP  EV0, drv8
        JMP  EV1, drv55
        JMP  EV2, drv41
        JMP  EV3, aft41
        JMP  EV4, drv3
        LDI  X, #V_DONE             ; CMD3 answered: Stand-by State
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
drv55:  EVTC ev0|ev1|ev2|ev3|ev4
        EVTS ev2
        LDI  Y, #0
        LDI  OSR, #0x3B8            ; 0x77 << 3
        JMP  pro
drv8:   EVTC ev0
        EVTS ev1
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

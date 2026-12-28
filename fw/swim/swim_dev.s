; fw/swim/swim_dev.s - STM8 SWIM device (the microcontroller's side), low-speed bit format, on one core
; (W11-FW-D3, 2026-12-23). Tier D: written after the freeze; taken in public-beacon order from the third-party decoder
; list (census row `swim`). Dispatch docs/plans/w11/fw-d3/DISPATCH.md; contract docs/plans/w11/judge-d3/PROFILE.md r2
; (commit b467a5a84) section 2 (UM0470 rev 4). Cores used: 1 (core 0). Words: the assembler's count line
; (docs/plans/w11/fw-d3/STATUS.txt).
;
; ---- Pin -------------------------------------------------------------------------------------------------------------
; vp0 = SWIM (uio[3], INSEL0 = 8), open drain: out = 0 pulls the line low, out = 1 releases it; the chip never drives
;       a 1. Chip OSEL_UIO_A (host, chip unit) = 0x1000: uio[3] <- core 0 vp0. LISTEN_CTL = 0. No other pad is used.
;
; ---- Host configuration (records below; plan fw/swim/plans/dev.json) ---------------------------------------------------
;   VPIN_IN 0x0008, VPIN_OD 0x1, SHIFT_CTL 0x0308 (OSR_THR 8 and ISR_THR 16, both first bit = most significant bit, no
;   autopull or autopush, NOSTALL = 0), T_CFG 7 (one T unit = 128 cycles = 3.2 us while OFF; the program writes T_CFG = 0,
;   one cycle per unit, when it becomes ACTIVE). No register is written by the host. The NCO and the bit engine are
;   not used: every time is a count of clock cycles (25 ns).
;
; ---- What the chip does by itself and what the host computer does (PROFILE 1.2) ------------------------------------------
;   The chip, alone: the entry sequence (16 edge intervals: 8 of 352-704 us, then 8 of 176-352 us), the
;   synchronisation frame, every bit of the debug host by the length of its low (1 / 0 / communication reset), the
;   parity of every frame and the choice acknowledge / negative acknowledge, the command decode, the count N of a write
;   or a read, the frames it sends (header, 8 bits, its own parity bit, all pulse lengths), the repeat of a byte the
;   debug host refused, giving way to a command (cancel, arbitration), and dropping the answer to a `need` of a read
;   that was cancelled.
;   The host computer: holds the memory. It gets every acknowledged command and byte (RX) and answers every `need`
;   with one TX word, the byte at the address the pending read has reached (the bench's fixed memory service). It never
;   sees a bit time, a parity bit or an acknowledge. A read byte crosses the SPI link while the debug host waits.
;
; ---- RX FIFO words (chip -> host computer), in the order of the wire -----------------------------------------------------
;   0x0100 | b2 b1 b0   cmd: an acknowledged command frame (0 SRST, 1 ROTF, 2 WOTF)
;   0x0000 | b7..b0     byte: an acknowledged byte frame (N, @E, @H, @L, write data)
;   0x0200              need: "the next byte of the pending read, please"
;   rx_format: cmd mask 0xFFF8 match 0x0100; byte mask 0xFF00 match 0x0000; need mask 0xFFFF match 0x0200.
;   Nothing is pushed for a frame answered with a negative acknowledge, a reset, a synchronisation frame, a sent byte.
; ---- TX FIFO words (host computer -> chip): tx_format {"byte": "low"} --------------------------------------------------
;   One word per `need`: the byte in bits 7..0. An answer to a `need` of a cancelled read is pulled and dropped (flags
;   ev3, ev4 count up to two such answers still under way; they are older than the answer the pending read waits for).
;
; ---- Timing (cycles of 25 ns; measured at the pad) ----------------------------------------------------------------------
;   Sent: a 1 and an acknowledge = 8 cycles low (200 ns); a 0 and a negative acknowledge = 68 cycles (1,700 ns); fall to
;   fall inside a frame 109-111 cycles (2,725-2,775 ns: a 1 is one cycle shorter than a 0); synchronisation frame
;   640 cycles (16,000 ns). A data frame begins no earlier than 113 cycles after the fall of the acknowledge bit
;   before it.
;   Read: a low seen for up to 42 cycles (1,050 ns) is a 1, from 43 cycles a 0; a low of 319 to 333 cycles or more
;   (7,975-8,325 ns, by the path the program is on) is a communication reset. Between a rise and the next fall the
;   program needs 3 cycles (75 ns); after its own synchronisation frame it is ready 4 cycles after the release.
;   Arbitration: after its own header (8 cycles) the chip looks at the line 12 cycles after the release; a line still
;   low is the debug host's header: the chip sends nothing more and receives that frame.
;
; ---- State ---------------------------------------------------------------------------------------------------------------
;   ev0 = a byte frame is due (inside ROTF / WOTF), else a command; ev1 = the command is ROTF; ev2 = a `need` of the
;   pending read is not yet answered; ev3, ev4 = answers to cancelled `need`s still to come.
;   Y = N << 8 | parity (bit 7) | H << 1 (H = header bytes N, @E, @H, @L still due). ISR = the frame being received,
;   then the byte being sent (kept for a repeat). X = bit counter and scratch.
;
; ---- Profile cases -----------------------------------------------------------------------------------------------------
;   OFF: nothing is pulled until the entry sequence is complete (W1, W2). Parity error: negative acknowledge, the frame
;   is not taken (W5-W7). Command while a read is pending: the read ends (W10). Header at the same time as the chip's:
;   W11. Low longer than 64 periods: everything ends, synchronisation frame, a command is due (W12).
; ---- Known limits --------------------------------------------------------------------------------------------------------
;   Low speed only. A header is not checked to be a 0 (any low shorter than a reset is taken as the header). Reserved
;   command codes 3-7 are acknowledged and treated like WOTF; N = 0 counts as 65,536 for a write and is not defined for
;   a read. No reset is detected while the chip itself sends a frame or an acknowledge bit (a low of the debug host
;   that begins before the chip's acknowledge bit ends is waited out, whatever its length). More than two cancelled
;   `need`s whose answers have not yet arrived are not counted. An entry sequence in ACTIVE is read as lows of the
;   debug host (resets).

.define W_CMD    0x100
.define W_NEED   0x200
.define PAR      0x80               ; parity bit in Y
.define T_D01    42                 ; low of at most 42 cycles: a 1
.define T_ONE    7                  ; pulse of a 1: 8 cycles
.define T_ZERO   67                 ; pulse of a 0: 68 cycles

.config VPIN_IN, 0x0008
.config VPIN_OD, 0x1
.config SHIFT_CTL, 0x0308
.config T_CFG, 7

        SETX vp0=1                  ; out 1, oe 1: released
; ---- OFF: the entry sequence. From a rise, 8 edge intervals of 352-704 us, then 8 of 176-352 us (W1, W2) ----------------
off:    WAIT !P0                    ; a low ...
        WAIT P0                     ; ... and its rise: the intervals are counted from here
        LDI  Y, #110                ; 110 units = 352 us
ph:     LDI  X, #8
iv:     MOV  TR, Y
        WAIT CHG vp0, TR            ; an edge in the first Y units: too early
        NOP                         ; (slot)
        JMP  !TOUT, off
        WAIT CHG vp0, TR            ; an edge in the next Y units: this interval is right
        NOP                         ; (slot)
        JMP  TOUT, off              ; too late
        DJNZ X, iv
        XOR  Y, #110
        JMP  !YZ, act               ; the second phase is done: ACTIVE
        LDI  Y, #55                 ; 55 units = 176 us
        JMP  ph
act:    LDI  X, #0
        CFGW T_CFG, X               ; from here one T unit is one cycle
; ---- synchronisation frame: one pull of 640 cycles (W2, W12) -------------------------------------------------------------
sync:   SETV vp0=0
        LDI  TR, #638
        DELAY
        SETV vp0=1                  ; (slot)
        WAIT P0                     ; the chip sees its own release
        JMP  pl
; ---- a communication reset (the line is still low) ---------------------------------------------------------------------
crst:   WAIT P0                     ; the debug host releases the line
        EVTC ev0|ev1                ; a command is due
        JMP  sync
; ---- read: ask for the next byte (W9); no data frame earlier than one bit after the acknowledge before it --------------
rdn:    LDI  X, #W_NEED
        PUSH X                      ; RX: need
        EVTS ev2
        LDI  TR, #100
        WAIT !P0, TR                ; a fall in this time is the debug host's (seen in the loop below)
        NOP                         ; (slot)
; ---- waiting: a TX word (an answer of the memory service) or a low of the line (a frame of the debug host) -------------
pl:     WAIT TXNE, POLL
        JMP  P0, pl                 ; (slot) no word, line high: go on
        JMP  !P0, low
        PULL X
        JMP  EV4, st2             ; an answer to a cancelled need: dropped
        JMP  EV3, st1
        JMP  !EV2, pl           ; nothing asked for: dropped
        EVTC ev2
        MOV  ISR, X                 ; the byte to send, kept for a repeat
        JMP  send
st2:    EVTC ev4
        JMP  pl
st1:    EVTC ev3
        JMP  pl
; ---- the line is low: the header of a frame, or a communication reset -----------------------------------------------------
low:    LDI  TR, #318
        JMP  !EV2, hdr
        EVTC ev0|ev1|ev2            ; a read was pending: it is cancelled (W10); its need will still be answered
        JMP  EV3, low2
        EVTS ev3
        JMP  hdr
low2:   EVTS ev4
hdr:    JMP  EV0, hb
        LDI  X, #3                  ; a command: 3 bits
        LDI  Y, #(PAR | 8)          ; parity of 3 + 1 bits; H = 4
        JMP  hc
hb:     LDI  X, #8                  ; a byte: 8 bits
hc:     CTL  CLR_ISR
        WAIT P0, TR                 ; the end of the header's low ...
        JMP  crst                   ; (slot) ... or a low of more than 64 periods
        LDI  TR, #T_D01
; ---- the bits of the frame, first bit first; Y bit 7 toggles with every 0 ------------------------------------------------
rxb:    WAIT !P0                    ; the fall of a bit
        WAIT P0, TR                 ; low for at most 42 cycles: a 1
        XOR  Y, #PAR                ; (slot) a 0
        INBC !TOUT
        LDI  TR, #278
        WAIT P0, TR                 ; the rise of a 0 ...
        JMP  crst                   ; (slot) ... or a communication reset
        LDI  TR, #T_D01
        DJNZ X, rxb
; ---- the parity bit (not kept) ---------------------------------------------------------------------------------------
        WAIT !P0
        WAIT P0, TR
        XOR  Y, #PAR                ; (slot)
        LDI  TR, #279
        WAIT P0, TR
        JMP  crst                   ; (slot)
; ---- parity (W5): the 0 bits of the frame, the pb bit included, must have left Y bit 7 set ------------------------------
        MOV  X, Y
        AND  X, #PAR
        AND  Y, #(~PAR)
        JMP  XZ, nak
        JMP  EV0, gby
; ---- an acknowledged command (W8) -----------------------------------------------------------------------------------
        EXT  X, 3
        ADD  X, #W_CMD
        PUSH X                      ; RX: cmd
        XOR  X, #(W_CMD | 1)
        JMP  XZ, crd                ; ROTF
        XOR  X, #1
        JMP  XZ, ack                ; SRST: nothing follows
        EVTS ev0                    ; WOTF: bytes follow
        JMP  ack
crd:    EVTS ev0|ev1
        JMP  ack
; ---- an acknowledged byte ----------------------------------------------------------------------------------------------
gby:    EXT  X, 8
        PUSH X                      ; RX: byte
        MOV  X, Y
        AND  X, #0x0E               ; H
        JMP  XZ, wdat               ; no header byte due: a byte of the write
        SUB  Y, #2
        XOR  X, #8
        JMP  !XZ, adr
        LDI  X, #8                  ; N: ISR << 8 gives N in Y bits 15..8
shl:    INBC !ALWAYS
        DJNZ X, shl
        MOV  Y, ISR
        ADD  Y, #6                  ; H = 3
        JMP  ack
adr:    XOR  X, #(8 ^ 2)
        JMP  !XZ, ack               ; @E, @H
        JMP  !EV1, ack            ; @L of a write: the data follow
        LDI  TR, #T_ONE             ; @L of a read: acknowledge, then the first need
        SETV vp0=0
        DELAY
        SETV vp0=1                  ; (slot)
        WAIT P0
        JMP  rdn
wdat:   SUB  Y, #256                ; one byte less
        MOV  X, Y
        AND  X, #-256
        JMP  !XZ, ack
        EVTC ev0|ev1                ; the write is complete: a command is due
; ---- the acknowledge bit: a 1; the negative acknowledge: a 0 (W5, W6) ---------------------------------------------------
ack:    LDI  TR, #T_ONE
ackp:   SETV vp0=0
        DELAY
        SETV vp0=1                  ; (slot)
        WAIT P0                     ; the chip sees its own release
        JMP  pl
nak:    LDI  TR, #T_ZERO
        JMP  ackp
; ---- the debug host pulls where the chip wanted to send: its frame is received (W10, W11) ----------------------------------
arb0:   LDI  TR, #312               ; seen before the chip's header
        JMP  arb1
arb:    LDI  TR, #302               ; seen after the chip's header (arbitration)
arb1:   EVTC ev0|ev1                ; the read is over; the byte is not sent later
        JMP  hdr
; ---- a data frame (W9): header 1, b7 .. b0 from OSR, pb = the XOR of the eight bits ---------------------------------------
send:   MOV  OSR, ISR
        LDI  X, #8
        JMP  !P0, arb0              ; the debug host has begun a frame: give way
        SETV vp0=0                  ; header: 8 cycles
        LDI  TR, #6
        DELAY
        SETV vp0=1                  ; (slot)
        LDI  TR, #10
        DELAY
        AND  Y, #(~PAR)             ; (slot)
        JMP  !P0, arb               ; 12 cycles after the release the line is still low: the debug host's header
        LDI  TR, #87
        DELAY
txb:    SETV vp0=0                  ; (slot) the fall of a bit
        LDI  TR, #6
        DELAY
        OUTB vp0                    ; (slot) a 1: released after 8 cycles
        LDI  TR, #55
        NOP
        WAIT P0, POLL               ; what the line shows: released = a 1
        XOR  Y, #PAR                ; (slot) a 0
        DELAY
        SETV vp0=1                  ; (slot) a 0: released after 68 cycles
        LDI  TR, #39
        DELAY
        DJNZ X, txb                 ; (slot)
        MOV  OSR, Y                 ; the parity bit: Y bit 7 at the output end
        SETV vp0=0
        LDI  TR, #6
        DELAY
        OUTB vp0                    ; (slot)
        LDI  TR, #58
        DELAY
        SETV vp0=1                  ; (slot)
        WAIT P0                     ; the chip sees its own release
        LDI  TR, #T_D01
; ---- the debug host's acknowledge bit ------------------------------------------------------------------------------------
        WAIT !P0
        WAIT P0, TR
        JMP  hnak                   ; (slot) a 0: the same byte again
        SUB  Y, #256                ; acknowledged: one byte less
        MOV  X, Y
        AND  X, #-256
        JMP  !XZ, rdn               ; the next byte
        EVTC ev0|ev1                ; N bytes acknowledged: a command is due
        JMP  pl
hnak:   LDI  TR, #280
        WAIT P0, TR                 ; the end of the negative acknowledge ...
        JMP  crst                   ; (slot) ... or a communication reset
        LDI  TR, #75
        DELAY
        NOP                         ; (slot)
        JMP  send

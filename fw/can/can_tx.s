; fw/can/can_tx.s - CAN 2.0A transmit node that checks the ACK slot, on one core (W11-FW-C3, 2026-12-22).
; Dispatch docs/plans/w11/fw-c3/DISPATCH.md; interface docs/plans/w11/judge-c3/PROFILE.md r1 §2 with main's rulings
; Q-C3-1 (a), Q-C3-2 (a), Q-C3-3, Q-C3-4. Tier C: named as a candidate at design time, firmware written after the
; freeze. Cores used: 1 (core 0). Program words: the assembler's count line (docs/plans/w11/fw-c3/STATUS.txt).
;
; ---- What the chip does by itself, what the host precomputes ---------------------------------------------------
; The chip: every frame bit from the identifier, the length and the data bytes (START OF FRAME, RTR, r1, r0
;   included); the CRC SEQUENCE (the bit engine's CRC register, CRC-15 0x4599, over the destuffed bits START OF
;   FRAME ... DATA); every stuff bit, the one after the last CRC bit included (the bit engine inserts them, the
;   firmware tells it after every bit which value is running, see "Stuffing"); the bit timing (NCO); CRC DELIMITER,
;   ACK SLOT, ACK DELIMITER, END OF FRAME, INTERMISSION; the ACK decision (one sample of the bus in the ACK SLOT);
;   the active error flag at the next bit, the error delimiter counted from the bus going recessive; one record.
; The host: per frame, the identifier and the length in one word and the data bytes two per word, as plain bit
;   fields (tx_format below); nothing else. No CRC, no stuffed stream, no constant that depends on a frame. After a
;   NAK record the host queues the frame again if it wants it sent again (Q-C3-2: no automatic retransmission).
;
; ---- Pin -----------------------------------------------------------------------------------------------------------
; vp0 = CAN bus (uio[0], INSEL0 = 5), open drain (VPIN_OD bit 0): out 0 pulls the bus dominant, out 1 releases it;
;   the chip never drives a 1 and reads the wired line (isa 9.7). vp0 is the bit engine's transmit pin (BE_PINS 0).
;   Chip OSEL_UIO_A (host, chip unit) = 0x0001: uio[0] <- core 0 vp0; LISTEN_CTL = 0.
;
; ---- Bit timing ----------------------------------------------------------------------------------------------------
; One NCO tick per bit: NCO_PER = P = the bit time in cycles, a whole number (80 at 500 kbit/s, 40 at 1 Mbit/s, 320
; at 125 kbit/s; 40 MHz). Every bit of the frame and of the error flag leaves through the bit engine at a tick, the
; pin changing at the edge after it, so every edge of the chip is exactly on a P-cycle grid from START OF FRAME on.
; T counts delivered ticks (T_CFG.T_SRC = 1) and TR = 1 throughout.
; NCO_H = P/4 - 3: "ANCHOR; WAIT TICK; DJNZ" is then exactly a quarter bit. Three such hops from the start of the ACK
; SLOT and one more ANCHOR put the bus sample at (3P/4 + 3)/P of the slot (82.5 % at 1 Mbit/s, 78.75 % at 500
; kbit/s, 75.9 % at 125 kbit/s; a conformant node samples between 5/9 and 24/25) and the ticks back on the bit
; grid, so an error flag starts exactly at the next bit boundary.
;
; ---- Stuffing (the engine has no "five equal bits of either value" mode, isa 6.8) --------------------------------
; The engine counts bits equal to BE_FMT.RUNVAL and inserts INSVAL after STUFF_RUN + 1 of them. The firmware keeps
; RUNVAL = the level now on the bus (INSVAL = the other level) with STUFF_RUN + 1 = 4: after every bit that changes
; the bus (seen on the pin 3 cycles after its tick, long before the next tick) it writes BE_FMT again. The engine's
; count is then (the length of the current run of equal bits) - 1, whatever the bits are: a bit that changes the
; level resets the count (it differs from RUNVAL), the firmware turns RUNVAL to the new level, and four more equal
; bits bring the count to 4 = five equal bits on the bus: the engine inserts the other level, which again resets the
; count and is itself the first bit of the next run. This holds through the CRC SEQUENCE, whose bits the firmware
; cannot read but whose effect on the bus it follows on the pin, and gives the stuff bit after the last CRC bit when
; the last five bits are equal (the CRC DELIMITER, loaded before the CRC, is held behind it by the engine).
; The tracker is two waits on the bus level with a one-tick timeout: a level change takes the met path (new BE_FMT),
; a delivered tick (a data bit went out: the next one is due) takes the timeout path; stuff and CRC slots are
; engine-owned ticks and do not time out.
;
; ---- Host configuration (records below; plans fw/can/plans/can500.json, can1000.json, can125.json) ---------------
;   SHIFT_CTL 0x0100 (OSR MSB first, 16 bits; no autopull, NOSTALL = 0), T_CFG 0x10, NCO_PER = P, NCO_H = P/4 - 3
;   (16.8; the records below are 500 kbit/s, the plans differ only in these two), BE_CTL 0x11 (TX_EN, CRC_EN),
;   CRC_POLY 0x4599, CRC_INIT 0, CRC_XOROUT 0, BE_FMT 0x3AB (run 4, CRC MSB first, 15 bits), VPIN_IN 0x0005,
;   VPIN_OD 0x1, BE_PINS 0. Registers: none. Event flags EV0-EV2 are used as state bits (the host must not write them).
;
; ---- Host interface ------------------------------------------------------------------------------------------------
;   TX FIFO, per frame: head word = ID << 4 | DLC (bit 15 = 0: it is sent as the START OF FRAME bit); then
;   ceil(DLC / 2) data words = byte(2k) << 8 | byte(2k+1) (the last byte of an odd length in the high half).
;   tx_format: head [[{f id, w 11, shl 4}, {f dlc, w 4}]], data {per_word 2, word [{f d0, w 8, shl 8}, {f d1, w 8}]},
;   no tail. Three queued frames of 8, 1 and 0 bytes are 5 + 2 + 1 = 8 words (the FIFO depth).
;   RX FIFO: one word per frame, pushed at the end of the INTERMISSION: 0x00AC = acknowledged (OK), 0x00EE =
;   acknowledgment error, the frame ended in the chip's error flag (NAK). rx_format: ok mask 0xFFFF match 0x00AC, nak
;   mask 0xFFFF match 0x00EE.
;
; ---- Behaviour (PROFILE §2.5) --------------------------------------------------------------------------------------
;   T5: CRC DELIMITER, ACK SLOT, ACK DELIMITER are sent recessive; the bus is read once, in the ACK SLOT.
;   T6: ACK seen: 11 recessive bit times after the ACK SLOT (ACK DELIMITER, END OF FRAME, INTERMISSION), then the
;       record OK; a frame already in the TX FIFO starts at the first bit after the INTERMISSION (exactly 11 bit
;       times after the end of the ACK SLOT), a later one at the first tick after its head word arrives.
;   T7: no ACK: six dominant bits from the next bit boundary, then recessive.
;   T8: the chip waits until the bus is recessive (its own flag, or a longer superposed one), re-anchors the bit grid
;       there and lets 11 bit times pass (error delimiter 8, INTERMISSION 3), then the record NAK and the next frame.
;   T9: nothing is driven between frames.
;
; ---- Known limits ----------------------------------------------------------------------------------------------------
;   One transmitter: no arbitration, no reception, no remote or extended frames, no overload frames, no bit-error or
;   form-error detection (the bus is read only in the ACK SLOT and after the error flag), no error counters (always
;   error active), no automatic retransmission. DLC 0-8 (a head word with DLC 9-15 would wait for words that never
;   come). A frame's data words must arrive in time: word k (k = 1 ...) before bit 19 + 16 (k - 1) of the frame is
;   on the bus; the host link pushes a word in far less (a late word would stretch a bit: the core stalls in PULL).
;   The record is pushed with NOSTALL = 0: the host must not let 8 records pile up.

.define F_DOM    0x3B3              ; BE_FMT while the bus is dominant: run value 0, insert 1, run 4, CRC 15 MSB first
.define F_REC    0x3AB              ; BE_FMT while the bus is recessive: run value 1, insert 0
.define BE_STUFF 0x19               ; BE_CTL: TX_EN, STUFF_EN, CRC_EN
.define BE_PLAIN 0x11               ; BE_CTL: TX_EN, CRC_EN (fixed-form fields: no stuffing)
.define SH_16    0x100              ; SHIFT_CTL: OSR MSB first, 16 bits
.define SH_7     0x107              ; SHIFT_CTL: OSR MSB first, 7 bits (RTR, r1, r0, DLC3..0 from a 4-bit value)
.define REC_OK   0x0AC
.define REC_NAK  0x0EE

.config SHIFT_CTL,  0x0100
.config T_CFG,      0x0010
.config NCO_PER_L,  0x5000
.config NCO_PER_H,  0x0000
.config NCO_H_L,    0x1100
.config NCO_H_H,    0x0000
.config NCO_CTL,    0x0000
.config BE_CTL,     0x0011
.config CRC_POLY,   0x4599
.config CRC_INIT,   0x0000
.config CRC_XOROUT, 0x0000
.config CRC_RESID,  0x0000
.config BE_FMT,     0x03AB
.config VPIN_IN,    0x0005
.config VPIN_OD,    0x1
.config BE_PINS,    0x0000

        SETX vp0=1                  ; bus released (open drain: out 1, oe 1)
        LDI  TR, #1                 ; every timeout below: one delivered tick
; ---- bus idle: one look at the TX FIFO per bit time ----
idle:   WAIT TXNE, POLL
        JMP  idlet                  ; slot: no frame waiting
        PULL X                      ; head word: 0 | ID | DLC
        MOV  ISR, X                 ; kept for the DLC
        MOV  OSR, X
        CTL  CRC_INIT|BE_RESET      ; at the START OF FRAME tick: CRC register 0, stuff count 0
        LDI  Y, #BE_STUFF
        CFGW BE_CTL, Y
        LDI  Y, #F_REC              ; the bus is recessive before START OF FRAME
        CFGW BE_FMT, Y
        EVTS ev0                    ; EV0: the head segment is on its way
        LDI  X, #12                 ; START OF FRAME + 11 identifier bits
        OUTB vp0                    ; START OF FRAME (bit 15 of the head word, 0) goes out at the next tick
        JMP  trk1
idlet:  WAIT TICK
        JMP  idle
; ---- the tracker: BE_FMT follows the bus level; a delivered tick ends the wait ----
resync: JMP  P0, set1
set0:   LDI  Y, #F_DOM
        CFGW BE_FMT, Y
        WAIT P0, TR                 ; bus dominant: wait for recessive, or one delivered tick
        JMP  bitout                 ; slot: a data bit went out
set1:   LDI  Y, #F_REC
        CFGW BE_FMT, Y
trk1:   WAIT !P0, TR                ; bus recessive: wait for dominant, or one delivered tick
        JMP  bitout                 ; slot
        JMP  set0
; ---- a delivered tick: load the next bit, or the next segment ----
bitout: DJNZ X, feed                ; bits of this segment still to load
        JMP  EV0, ctlf              ; the identifier is out: RTR, r1, r0, DLC
        JMP  EV1, tail              ; the CRC DELIMITER is out
        LDI  Y, #SH_16
        CFGW SHIFT_CTL, Y
        MOV  X, ISR                 ; data bytes still to send
        JMP  XZ, crcq
        PULL OSR                    ; two bytes (stalls only if the host is late, see "Known limits")
        OUTB vp0
        SUB  X, #1
        JMP  XZ, last1              ; an odd last byte
        SUB  X, #1
        MOV  ISR, X
        LDI  X, #16
        JMP  resync
last1:  MOV  ISR, X
        LDI  X, #8
        JMP  resync
feed:   OUTB vp0
        JMP  resync
ctlf:   EVTC ev0
        LDI  Y, #SH_7
        CFGW SHIFT_CTL, Y
        EXT  X, 4                   ; the DLC
        MOV  ISR, X                 ; = data bytes still to send
        MOV  OSR, X                 ; 7 bits MSB first: 0 0 0 DLC3 DLC2 DLC1 DLC0
        OUTB vp0
        LDI  X, #7
        JMP  resync
crcq:   OUTCRC 15                   ; the CRC SEQUENCE follows the last data bit (already out), stuffed
        EVTS ev1                    ; EV1: the CRC is on its way
        NOT  X                      ; X was 0
        MOV  OSR, X
        OUTB vp0                    ; CRC DELIMITER (1): the engine holds it behind the CRC and its last stuff bit
        LDI  X, #1
        JMP  resync
; ---- the CRC DELIMITER is on the bus: ACK SLOT ----
tail:   EVTC ev1
        LDI  Y, #BE_PLAIN           ; no stuffing from here on
        CFGW BE_CTL, Y
        DELAY                       ; the tick that starts the ACK SLOT
        LDI  X, #3                  ; slot
hop:    ANCHOR                      ; a quarter bit per turn (NCO_H = P/4 - 3)
hopw:   WAIT TICK
        DJNZ X, hop
        ANCHOR                      ; ticks back on the bit grid
        JMP  EV2, errend            ; (the same three hops after an error flag)
        JMP  P0, nak                ; the ACK sample: recessive = acknowledgment error
        LDI  Y, #REC_OK
        LDI  X, #11                 ; ACK DELIMITER, END OF FRAME, INTERMISSION from the end of the ACK SLOT
ifs:    WAIT TICK
        DJNZ X, ifs
        PUSH Y                      ; the record
        JMP  idle
; ---- active error flag at the next bit: six dominant bits, then recessive ----
nak:    LDI  OSR, #0x3FF            ; MSB first: 0 0 0 0 0 0 1 ...
        OUTB vp0                    ; goes out at the tick that ends the ACK SLOT
        LDI  X, #6
eflag:  WAIT TICK
        OUTB vp0
        DJNZ X, eflag
        WAIT TICK                   ; the 1 after the flag is out: the chip releases the bus
        EVTS ev2                    ; EV2: error path
        WAIT P0, ANC                ; the bus is recessive (after a longer superposed flag too): new bit grid here
        LDI  X, #3
        JMP  hopw                   ; three quarter bits and an ANCHOR: the grid is P after the recessive edge
errend: EVTC ev2
        LDI  Y, #REC_NAK
        LDI  X, #10                 ; with the bit just passed: error delimiter 8 + INTERMISSION 3
        JMP  ifs

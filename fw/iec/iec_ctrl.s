; iec_ctrl.s - Commodore serial bus controller (the computer's side) on one core
; (W11-FW-D2; contract docs/plans/w11/judge-d2/PROFILE.md r1 section 3; chip unchanged, RTL frozen).
;
; WHAT THE CHIP DOES BY ITSELF (one core, no other core used; the bit engine is not used)
;   ATN; the device-present decision (DATA low 1010 us after the ATN fall, else `nodev`); ready to send /
;   ready for data in both directions; the bit clock and the eight bits, bit 0 first; the EOI signalling as the
;   talker (it waits for the listener's response) and as the listener (it answers after 215 us without a clock);
;   the turnaround; receiving, the byte acknowledge and the frame time-out; every time of the table.
; WHAT THE HOST COMPUTER SUPPLIES
;   the configuration below (constants; NCO_H = the clock-low time T_S of a bit the chip sends, the only value
;   that differs between plan `bus` and plan `bus-fast`) and up to 8 TX words pushed before START: one per byte
;   to send, the byte plus five tag bits. No bit reversal, no per-byte timing, no byte count for the receive side.
;
; PINS (all three open-drain: pulled with out = 0, released with out = 1; never driven high)
;   vp0 = ATN = uio[4]; vp1 = CLK = uio[5]; vp2 = DATA = uio[6]; vp3 is not routed to a pad (scratch target)
; HOST CONFIGURATION (core 0; the .config records below) and chip: OSEL_UIO_B (0x04) = 0x0321, LISTEN_CTL (0x05) = 0
;   SHIFT_CTL 0: OSR and ISR LSB first, 16 bits, no autopull or autopush, NOSTALL = 0
;   T_CFG 5: one timer unit = 32 cycles = 0.8 us; NCO period maximal, NCO_H = T_S - 4 cycles:
;   2796 (plan `bus`: CLK low 2800 cycles = 70.0 us) or 876 (plan `bus-fast`: 880 cycles = 22.0 us)
; TX WORD (tx_format: byte_shift 5, atn 0, eoi 1, rel 2, turn 3, idle 4)   word = byte << 5 | tags
;   ATN: send under attention. EOI: the last data byte. REL: release ATN after the byte. TURN (with REL): turn
;   around and receive until a byte comes with EOI. IDLE (with REL): release the bus after the byte, record `ok`.
; RX RECORDS (rx_format: data mask 0xFF00 match 0x0000 shift 0; mark mask 0xFF00 match 0x0100 shift 0;
;   eoi_mark before)   data record = the received byte; mark = 0x0100 + code: 0x40 EOI (directly before the
;   data record of the last byte), 0x00 `ok` after an IDLE byte, 0x80 `nodev`, 0x03 frame error, 0x02 read time-out
; TIMES the chip makes (us): CLK low before each bit 70.0 (bus) / 22.0 (bus-fast), CLK high 22.4, DATA set 3
;   cycles after the CLK fall; ready-for-data -> CLK pull 22.4 (also after the listener's EOI response);
;   data accepted -> ATN release >= 22.4; data accepted -> next ready to send >= 132; ATN rise -> CLK release at
;   the turnaround 22.4; as the listener: EOI answer 215.3 after its ready for data, held 70.4; data accepted at
;   once after the CLK fall of bit 7; after the EOI byte DATA held 70.4 more; after every ATN fall the chip waits
;   1009.6 us (T_AT: every device has answered by then; a DATA line that was low already at the ATN fall is the
;   listener's data-accepted hold, not an answer) and looks at DATA once: low = a device is present, ready to send
;   110 us later; high = device absent: ATN and CLK released 1009.7 us after the ATN fall. After an IDLE byte all
;   three lines stay released for 1000 us (until 1023 us after the data-accepted fall), then `ok`, then the next
;   TX word.
; ERROR CASES
;   - DATA high 1009.6 us after an ATN fall: ATN and CLK released, record `nodev`, the core parks (the
;     remaining TX words are not sent).
;   - no data accepted within 1100 us of the end of a byte the chip sent: all lines released, mark 0x03, the
;     core parks.
;   - after the chip's EOI answer the talker sends no byte within 215 us: mark 0x02, go on with the next TX word.
; KNOWN LIMITS
;   - no time-out on the listener's ready for data (T_H is unbounded in the table), on the listener's EOI response,
;     on the device taking the clock at the turnaround, or on a device that stops in the middle of a byte: the core
;     waits. No SRQ, no second controller, no collision detection.
;   - a byte tagged TURN or IDLE without REL keeps ATN low (the tag sets of the contract always carry REL).
;   - with no TX word left the core waits at PULL; lines stay as the last tag left them.
;   - a full RX FIFO delays the next ready for data (records are pushed while the chip holds DATA low), never a bit.
;
; REGISTERS  Y the TX word; X bit counter and scratch; ev0 = "the byte being received is the last (EOI)".
; THE NCO runs free between bits (a tick every 65,536 cycles); OUTB and INB take a pending tick with them, so
; every OUTB / INB (group) comes directly after an anchor, which discards whatever is pending: the only tick
; the program uses is the one it waits for in the bit loop. A timeout slot never holds a jump.
; A line the chip has just released is read not earlier than 3 cycles later (its own pull is visible until then).

.config SHIFT_CTL, 0
.config T_CFG, 5
.config NCO_PER_L, 0xFFFF
.config NCO_PER_H, 0xFF
.config NCO_H_L, 0xEC00             ; 2796 cycles (bus); bus-fast: 0x6C00, 0x03 = 876 cycles
.config NCO_H_H, 0x0A
.config NCO_CTL, 0
.config BE_CTL, 0
.config VPIN_IN, 0x0BA9             ; vp0 <- uio_in[4], vp1 <- uio_in[5], vp2 <- uio_in[6]
.config VPIN_OD, 0x7
.config BE_PINS, 0

start:  SETX vp0=1, vp1=1, vp2=1    ; all three released
        EVTC ev0
next:   PULL Y                      ; the next TX word (waits here when there is none)
        MOV  OSR, Y
        ANCHOR                      ; (discards a pending tick)
        LDI  X, #5
skip:   OUTB vp3                    ; drop the five tag bits
        DJNZ X, skip
        MOV  X, Y
        AND  X, #1                  ; ATN
        JMP  XZ, rts
        JMP  !P0, rts               ; ATN is low already: a further byte of the group
        SETV vp0=0, vp1=0, vp2=1    ; C1: pull ATN and CLK, release DATA
        LDI  TR, #1262              ; 1009.6 us
        DELAY                       ; C2: T_AT: every device has answered the ATN by now
        LDI  X, #0x180              ; (slot) the mark `nodev`, in case
        JMP  !P2, rts               ; a device holds DATA low
        SETV vp0=1, vp1=1           ; no device: release ATN and CLK
        PUSH X
        PARK
rts:    LDI  TR, #138               ; 110.4 us: T_BB, and CLK low after an ATN fall
        DELAY
        SETV vp1=1                  ; C3: ready to send
        WAIT P2                     ; C4: ready for data
        MOV  X, Y
        AND  X, #2                  ; EOI
        JMP  XZ, tne
        WAIT !P2                    ; C6: the listener's EOI response ...
        WAIT P2                     ; ... and its end
tne:    LDI  TR, #28                ; 22.4 us
        DELAY
        SETV vp1=0                  ; C5 / C6: the byte starts
        LDI  X, #8
bitl:   ANCHOR
        OUTB vp2                    ; C7: DATA = the bit, CLK low
        WAIT TICK                   ; T_S (NCO_H)
        SETV vp1=1
        DELAY                       ; T_V
        SETV vp1=0
        DJNZ X, bitl
        SETV vp2=1                  ; after bit 7: DATA released, CLK low
        LDI  TR, #1375              ; 1100 us
        NOP
        WAIT !P2, TR                ; C8: data accepted
        SETV vp0=1, vp1=1, vp2=1    ; (slot) frame error: release the bus
        JMP  TOUT, ferr
        LDI  TR, #28
        DELAY                       ; T_R
        MOV  X, Y
        AND  X, #4                  ; REL
        JMP  XZ, next               ; the chip stays the talker, CLK low
        MOV  X, Y
        AND  X, #8                  ; TURN
        JMP  !XZ, turn
        SETV vp0=1                  ; C9: release ATN
        MOV  X, Y
        AND  X, #16                 ; IDLE
        JMP  XZ, next
        SETV vp1=1, vp2=1           ; C10: release CLK and DATA
        LDI  TR, #1250              ; 1000 us
        DELAY                       ; the bus stays released until 1000 us after data accepted have passed
        LDI  X, #0x100              ; mark ok
        PUSH X
        JMP  next

turn:   SETV vp2=0                  ; C11: hold DATA low before ATN goes
        SETV vp0=1                  ; release ATN
        DELAY                       ; T_TK
        SETV vp1=1                  ; release CLK: the device is the talker
        NOP
        NOP
        WAIT !P1                    ; C12: the device takes the clock ...
rbyte:  WAIT P1                     ; ... talker ready to send
        SETV vp2=1                  ; C13: ready for data
        LDI  TR, #269               ; 215.2 us
        WAIT !P1, TR                ; C14: the byte starts within 200 us: no EOI
        SETV vp2=0                  ; (slot) EOI: answer
        JMP  !TOUT, rbits
        EVTS ev0                    ; the byte that follows is the last
        LDI  TR, #88                ; 70.4 us
        DELAY                       ; T_EI
        SETV vp2=1
        LDI  TR, #269
        WAIT !P1, TR                ; the talker starts the last byte
        EVTC ev0                    ; (slot) it does not
        JMP  TOUT, rto
rbits:  LDI  X, #8
rbit:   WAIT P1, ANC                ; C15: the bit is valid (the anchor discards a pending tick)
        INB  vp2
        WAIT !P1
        DJNZ X, rbit
        SETV vp2=0                  ; C16: data accepted
        JMP  !EV0, rpush
        LDI  X, #0x140              ; mark EOI
        PUSH X
rpush:  PUSH ISR                    ; the data record
        JMP  !EV0, rbyte            ; C17: the next byte
        EVTC ev0
        LDI  TR, #88
        DELAY                       ; T_FR
        SETV vp2=1
        JMP  next
rto:    LDI  X, #0x102              ; read time-out
        PUSH X
        JMP  next
ferr:   LDI  X, #0x103              ; frame error (the bus is released already)
        PUSH X
        PARK

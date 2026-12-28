; fw/smbus/smbus_target.s - SMBus 3.3.1 target (slave) with PEC on one core (W11-F, role 巳, 2026-12-21).
; Dispatch docs/plans/w11/fw-smbus/DISPATCH.md; interface docs/plans/w11/judge-smbus/PROFILE.md (Write Byte,
; Write Word, Read Byte, Read Word, Receive Byte, each with or without PEC; 7-bit address; 100 kHz class); round 2
; per main's answers Q1-Q3 (docs/plans/w11/fw-smbus/STATUS.txt). Started from fw/i2c/i2c_slave.s.
; Cores used: 1 (core 0). Program words: see the count line of the assembler (docs/plans/w11/fw-smbus/STATUS.txt).
;
; ---- Pins -------------------------------------------------------------------------------------------
; vp0 = SMBCLK (uio[2], INSEL0 = 7), open drain, never pulled: the target does not stretch the clock.
; vp1 = SMBDAT (uio[3], INSEL1 = 8), open drain: ACK and read data by direct writes; it is also the bit engine's
;       transmit vpin VP_A, which drives the PEC of a read (the engine writes out[vp1] at its CRC slots).
; vp2 = a second input on SMBDAT (INSEL2 = 8), the bit engine's receive vpin VP_B (isa 9.4: two vpins may select
;       the same input; isa 7.5.4 the UART parity case). vp2 drives no pad.
; Chip OSEL_UIO_A (host, chip unit) = 0x2100: uio[2] <- core 0 vp0, uio[3] <- core 0 vp1. LISTEN_CTL = 0.
; Out = 1 releases a line, out = 0 pulls it low (isa 2.8); the chip never drives a 1.
;
; ---- PEC on chip (isa 6.9, 6.5.4, 7.5) ---------------------------------------------------------------
; The bit engine's CRC (W = 8, POLY 0x07, INIT 0, XOROUT 0, RESID 0, MSB first; isa 6.18.2 preset 1, CRC-8/SMBUS)
; runs over every bit on SMBDAT in wire order, whoever drives it. The NCO never ticks by itself within a message
; (NCO_PER = 0xFFFFFF: 65536 cycles between ticks); the firmware anchors (ANCHOR) right after every SCL fall that
; ends a data bit, and with H = 1.0 the engine samples VIS(vp2) in the next cycle: the pad 2-4 cycles after the SCL
; fall, inside the data hold time (the peer changes SMBDAT 500 ns after a fall, this target D cycles after it). No
; anchor in an acknowledge clock and none in START, repeated START or STOP, so the CRC sees exactly the message
; bytes (SMBus 3.3.1 6.4: ACK/NACK and START/STOP excluded) and runs on across a repeated START.
;   START: CTL CRC_INIT, then an anchor at the SCL fall that ends the START hold. That tick applies CRC_INIT and
;          samples SDA = 0; crc_step(0, 0) = 0, so the CRC starts the address byte at 0.
;   Write: after the last data byte the master sends a STOP (no PEC: OK at the STOP) or a further byte, the PEC:
;          after its 8th bit CRCOK (residual 0 over the message and its PEC) decides ACK or NACK (SMBus 3.3.1 6.4).
;   Read:  the PEC follows only if the master ACKs the last data byte (a NACK ends a read without PEC): then
;          BE_CTL <- transmit and OUTCRC 8; for each PEC bit one anchor D cycles after the SCL fall, whose tick is
;          a CRC slot that drives the next PEC bit (MSB first). BE_CTL <- receive again after the PEC.
;
; ---- Host configuration (configuration records below; plans: fw/smbus/plans/*.json) --------------------
;   VPIN_OD 0x3, VPIN_IN 0x0887, SHIFT_CTL 0x1388 (OSR_THR 8, ISR_THR 8, both MSB first, no autopull or
;   autopush, NOSTALL = 1: a full RX FIFO sets OVERRUN and an empty TX FIFO UNDERRUN; the target never loses step
;   with the bus and never stretches), T_CFG 0, NCO_PER 0xFFFFFF, H (NCO_H) 1.0 = 0x000100, NCO_CTL 0,
;   BE_CTL 0x12 (RX_EN, CRC_EN), CRC_POLY 0x07, CRC_INIT 0, CRC_XOROUT 0, CRC_RESID 0, BE_FMT 0x01E0 (CRC_W 7,
;   CRC_MSB_OUT 1, no stuffing), BE_PINS 0x09 (VP_A vp1, VP_B vp2, generic mode), WRAP from .wrap_target/.wrap.
;   Registers (write-register OP): TR = D = 40 cycles at 40 MHz (1000 ns): the hold after an SCL fall before the
;   target changes SMBDAT (ACK, release, read data, PEC). Rules: D >= 300 ns + 1 cycle (hold, PROFILE 6);
;   D + 8 cycles <= 4450 ns (data valid, PROFILE 6); D + 8 cycles + 250 ns <= the peer's tLOW (set-up).
;   Y = own 7-bit address << 1 (the address byte of a write; the firmware compares with XNEY).
;
; ---- RX FIFO words (target -> host) ------------------------------------------------------------------
;   0x0000-0x00FF  a byte received after an address byte, PEC excepted (Write Byte: cmd, data; Write Word: cmd,
;                  lo, hi; Read Byte / Read Word: cmd)
;   0x0100         OK: a write whose PEC was correct (pushed after its ACK), a write without PEC (pushed at its
;                  STOP), or a read (Read Byte, Read Word, Receive Byte) that ended with the master's NACK of the PEC
;                  or, without PEC, of the last data byte, and a STOP (pushed at the STOP). Receive Byte pushes
;                  only this word.
;   0x0101         BAD: a write whose PEC was wrong (the target NACKed it; the host must not use its bytes)
;   rx_format: byte mask 0xFF00 match 0x0000 shift 0; OK mask 0xFFFF match 0x0100; BAD mask 0xFFFF match 0x0101.
; ---- TX FIFO words (host -> target) ------------------------------------------------------------------
;   one data byte of a read or Receive Byte per word, in [7:0], in wire order (Read Word: low byte first). The
;   host pushes them before the read (prefill or a push action); an empty TX FIFO at a data byte sets UNDERRUN.
; ---- Flow control (stated limitation, accepted by main, Q2 2026-12-21) ---------------------------------
;   LIMITATION: the target never stretches SMBCLK and runs with NOSTALL = 1. It always keeps step with the bus and
;   answers its own address (SMBus 3.3.1, PROFILE r2 L1528-1539: ACK even when busy), but it cannot hold the
;   master off when the host falls behind: a push to a full RX FIFO is dropped and sets OVERRUN; a read byte from
;   an empty TX FIFO sets UNDERRUN (the target still sends 8 bits, not ones the host chose, and the PEC over the
;   bits it sent). The bus protocol itself stays correct; the host must check OVERRUN / UNDERRUN. A message to
;   this target pushes at most 4 words (Write Word: cmd, lo, hi, OK); the host keeps room for them (pops at least
;   every 2 messages with the FIFO depth of 8).
; ---- Own address after a repeated START -------------------------------------------------------------------
;   The own address with W after a repeated START is ACKed (main Q1; PROFILE r2 3.2, row R16). The bytes after it
;   are outside the profile (PROFILE r2 3.2, Q-J5): this firmware takes them as a new write (command byte next);
;   its CRC runs on from the message's START when the repeated START followed a command byte, and restarts when
;   it came at any other point.
; ---- Behaviour outside the profile (not covered by the rows) ------------------------------------------
;   Quick Command, Send Byte, Process Call, block protocols, extra bytes after the PEC: ignored, no RX record. A
;   write or read ended by a repeated START instead of a STOP, a NACK of the low byte of Read Word and an ACK of the
;   read PEC end the message without a record. The 50 ns spike filter, tTIMEOUT, ARP, Host Notify, Alert and
;   general call are not implemented.

.define EV_OK  0x100
.define EV_BAD 0x101
.define BE_RX  0x12                 ; RX_EN | CRC_EN
.define BE_TX  0x11                 ; TX_EN | CRC_EN (RX_EN = 0: one direction at a time, isa 6.2.3)

.config VPIN_OD, 0x3
.config VPIN_IN, 0x0887
.config SHIFT_CTL, 0x1388
.config T_CFG, 0
.config NCO_PER_L, 0xFFFF
.config NCO_PER_H, 0xFF
.config NCO_H_L, 0x0100
.config NCO_H_H, 0
.config NCO_CTL, 0
.config BE_CTL, BE_RX
.config CRC_POLY, 0x07
.config CRC_INIT, 0
.config CRC_XOROUT, 0
.config CRC_RESID, 0
.config BE_FMT, 0x01E0
.config BE_PINS, 0x09

.macro HOLDSET pin, level           ; wait D after an SCL fall, then drive SDA: the SETV is the slot of
        DELAY                       ; WAIT !ALWAYS,TR and always runs
        SETV pin=level
.endm

; receive 8 bits from the master into ISR (MSB first); START / repeated START -> onstart, STOP -> onstop.
; Each bit: INB at SCL high; at the SCL fall ANCHOR, whose tick (next cycle) feeds the bit to the CRC.
.macro RXBYTE onstart, onstop
        JMP  rxb
cnd:    DELAY                       ; SDA moved while SCL was high: qualify for D
        JMP  !P0, fell              ; slot: SCL fell within D: a late data change, end the bit
        JMP  !P1, onstart           ; SDA low: (repeated) START
        JMP  onstop                 ; SDA high: STOP
rxb:    WAIT P0                     ; SCL high
        INB  vp1                    ; the data bit
        WAIT CHG vp0|vp1            ; SCL falls, or SDA moves while SCL is high
        JMP  P0, cnd                ; SCL still high: START or STOP candidate
fell:   ANCHOR                      ; the engine samples this bit in the next cycle (CRC)
        JMP  !BITC, rxb             ; ISR_THR = 8
.endm

; acknowledge a received byte: hold, SDA low through the 9th clock, release after the hold
.macro ACKBYTE
        HOLDSET vp1, 0
        WAIT P0
        WAIT !P0
        HOLDSET vp1, 1
.endm

; send one byte of a read from the TX FIFO, entered with SCL low right after the previous clock's fall; returns
; in the high phase of the master's acknowledge clock (ACK seen), or goes to onnack at a NACK
.macro TXBYTE onnack
        PULL OSR                    ; NOSTALL: an empty TX FIFO sets UNDERRUN
        LDI  X, #8
tb:     DELAY                       ; hold after the SCL fall
        OUTB vp1                    ; slot: the next bit, MSB first
        WAIT P0
        WAIT !P0
        ANCHOR                      ; the engine samples the bit just clocked (CRC)
        DJNZ X, tb
        HOLDSET vp1, 1              ; release SDA for the master's acknowledge
        WAIT P0                     ; acknowledge clock high
        JMP  P1, onnack             ; NACK of the data byte
.endm

; repeated START seen while waiting for a data byte: receive the next address byte (own address with W: ACK it
; and start a new write; main Q1)
.macro RDADDR
        CTL  CLR_ISR
        WAIT !P0                    ; end of the repeated START's hold: no anchor, the CRC runs on
        RXBYTE start, idle          ; address byte with R/W (in the CRC)
        EXT  X, 8
        JMP  !XNEY, wr              ; own address with W
.endm

; X = an address byte that is not (own address, W): ACK it if it is (own address, R), else NACK
.macro RDACK
        SUB  X, #1                  ; (own address << 1 | R) - 1 = Y
        JMP  XNEY, idle             ; another address: NACK
        HOLDSET vp1, 0              ; ACK
        WAIT P0
        WAIT !P0                    ; the acknowledge clock's fall: the first data bit follows
.endm

        SETX vp0=1, vp1=1           ; out = 1, OE = 1 on both open-drain lines: released
        .wrap_target
; ---- idle: wait for START (SDA falls while SCL is high) ----
idle:   WAIT EDGE vp1, FALL
        JMP  !P0, idle              ; SCL low at the SDA fall: a data change, not a START
        DELAY                       ; D: an SDA fall just ahead of an SCL fall is a data change
        JMP  !P0, idle              ; slot: SCL low after D: not a START
start:  CTL  CLR_ISR
        CTL  CRC_INIT               ; applied at the next tick
        WAIT !P0                    ; end of the START hold
        ANCHOR                      ; tick: CRC_INIT, then SDA = 0 sampled: the CRC stays 0
; ---- address byte ----
        RXBYTE start, idle
        EXT  X, 8
        JMP  XNEY, rcv              ; not (own address, W): Receive Byte if (own address, R), else NACK
wr:     CTL  CLR_ISR
        ACKBYTE
; ---- command byte ----
        RXBYTE start, idle
        EXT  X, 8
        PUSH ISR                    ; command code -> host
        ACKBYTE
        AND  X, #0x80               ; c[7]: 0 byte command, 1 word command (PROFILE 1)
        JMP  !XZ, word
; ---- byte command: the data byte, or a repeated START (Read Byte) ----
        RXBYTE rdb, idle
        JMP  last
; ---- word command: the low byte, or a repeated START (Read Word) ----
word:   RXBYTE rdw, idle
        PUSH ISR
        ACKBYTE
        RXBYTE start, idle          ; high byte
last:   PUSH ISR
        ACKBYTE
        RXBYTE start, okend         ; PEC byte (in the CRC, not pushed), or a STOP: no PEC, OK
; ---- PEC of a write: CRCOK after its 8th bit ----
        DELAY                       ; hold (the CRC verdict of the last tick is visible by now)
        LDI  X, #EV_OK              ; slot
        JMP  !CRCOK, pecbad         ; wrong PEC: NACK (SDA stays released)
        SETV vp1=0                  ; ACK
        PUSH X                      ; OK record
        WAIT P0
        WAIT !P0
        HOLDSET vp1, 1
        JMP  idle                   ; STOP follows
pecbad: LDI  X, #EV_BAD
        PUSH X                      ; BAD record
        JMP  idle
; ---- Read Byte / Receive Byte / Read Word ----
rdb:    RDADDR
rcv:    RDACK                       ; also Receive Byte: the first address byte with R (main Q1)
        TXBYTE rdend                ; NACK: no PEC, the read ends at the STOP
        JMP  rdpec
rdw:    RDADDR
        RDACK
        TXBYTE idle                 ; NACK of the low byte: not covered, no record
        WAIT !P0                    ; acknowledge clock fall
        TXBYTE rdend
; ---- PEC of a read, driven by the engine (SCL high in the master's ACK of the last data byte) ----
rdpec:  LDI  X, #BE_TX
        CFGW BE_CTL, X              ; transmit direction from the next tick
        OUTCRC 8                    ; the CRC phase starts at the next tick
        LDI  X, #8
        WAIT !P0                    ; acknowledge clock fall
pb:     DELAY                       ; hold
        ANCHOR                      ; slot: tick next cycle = CRC slot, the next PEC bit on SDA
        WAIT P0
        WAIT !P0
        DJNZ X, pb
        HOLDSET vp1, 1              ; release SDA for the master's NACK
        LDI  X, #BE_RX
        CFGW BE_CTL, X              ; receive direction again (at the next message's first tick)
        WAIT P0                     ; acknowledge clock of the PEC
        JMP  !P1, idle              ; ACK of the PEC: not an SMBus read end (not covered, no record)
rdend:  WAIT !P0                    ; the master's NACK (of the PEC, or without PEC of the last data byte)
stopw:  WAIT P0
        WAIT CHG vp0|vp1            ; SCL falls, or SDA moves while SCL is high
        JMP  !P0, stopw             ; another clock (not covered): keep waiting
        DELAY
        JMP  !P0, stopw             ; slot: SCL fell within D: a data change
        JMP  !P1, start             ; repeated START: no record for the read
okend:  LDI  X, #EV_OK
        PUSH X                      ; NACK and STOP: the read is complete; or a write without PEC
        .wrap                       ; -> idle

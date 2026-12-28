; fw/onewire/onewire_slave.s - 1-Wire slave at standard speed on one core (W11-FW-C1, role 子', 2026-12-22).
; Tier C: named as a candidate at design time (GD-FROZEN 3.4, 1-Wire row "从机，标准速率，位 = 时隙"), firmware written
; after the freeze. Dispatch docs/plans/w11/fw-c1/DISPATCH.md; interface docs/plans/w11/judge-c1/PROFILE.md r1 (commit
; 8466b1995) Part W (DS18B20 data sheet REV 042208, AN126). Cores used: 1 (core 0). Program words: see the count line of
; the assembler (docs/plans/w11/fw-c1/STATUS.txt).
;
; ---- Pin ---------------------------------------------------------------------------------------------------------
; vp0 = DQ (uio[1], INSEL0 = 6), open drain: out = 0 pulls DQ low, out = 1 releases it; the chip never drives a 1.
;       Chip OSEL_UIO_A (host, chip unit) = 0x0010: uio[1] <- core 0 vp0. LISTEN_CTL = 0.
;
; ---- Timing (from the NCO: anchor H = 30 us, period P = 150 us; T_CFG.T_SRC = 1 and TR = 1: a timeout WAIT ends at
; the next NCO tick) ----------------------------------------------------------------------------------------------------
; Every time slot starts with an anchored WAIT on the fall of DQ; tick 0 comes 30 us later, tick 1 at 180 us.
;   Write slot (the master writes, or reads while the chip does not send): DQ sampled at 30 us (inside the
;          DS18B20 sampling window 15-60 us; the master's write-1 low is at most 14 us, its write-0 low at least 60).
;   Read slot (the chip sends): the chip's bit goes out with an OUTB right after the WAIT on the fall: a 0 pulls DQ
;          3-4 cycles after the fall (before the master's release, even in the `fast` slot of 1 us), a 1 leaves it
;          released; DQ is released at 30 us (valid >= 15 us after the fall, released <= 60 us: tRDV, tSLOT).
;   Reset: after tick 0 of every slot the chip waits for DQ high with a timeout of one tick: DQ still low at tick 1
;          (180 us after the fall; a write-0 lasts at most 120 us, a reset pulse at least 480 us) is a reset pulse.
;          The chip then waits for its end (anchored on the rise, 2 cycles after it is seen), pulls DQ at tick 0 (30 us
;          after the rise, inside 15-60 us) and releases it at tick 1 (150 us of presence, inside 60-240 us). A reset
;          pulse is honoured in every state, also inside a transaction (DS18B20 Table 3 note 2).
; The fall of a reset pulse cannot be told from a slot's fall: if the chip is sending, it puts its next bit out at that
; fall as in a read slot (a 0 pulls DQ for 30 us inside the master's reset low; not visible on the bus).
;
; ---- Host configuration (records below; plans: fw/onewire/plans/*.json) ------------------------------------------------
;   VPIN_IN 0x0006, VPIN_OD 0x1, SHIFT_CTL 0x0088 (OSR_THR 8, ISR_THR 8, both LSB first, no autopull or autopush,
;   NOSTALL = 0), T_CFG 0x0010 (T_SRC = 1: timeouts count NCO ticks), NCO_PER 0x177000 (6000 cycles = 150 us),
;   NCO_H 0x04B000 (1200 cycles = 30 us), NCO_CTL 0, BE_CTL 0 (bit engine unused). No register is written by the host
;   (TR = 1 and Y are set by the firmware).
;
; ---- TX FIFO words (host -> chip): one byte per word in [7:0], LSB first on the bus ------------------------------------
;   In bus order, the data of every transaction the master will perform with this slave:
;     Read ROM 0x33:          the 8 ROM bytes (family code first, CRC last), sent in the next 64 read slots;
;     Match ROM 0x55:         the 8 ROM bytes, compared with the 64 bits the master writes (one byte at a time);
;     Read Scratchpad 0xBE:   the 9 scratchpad bytes (byte 0 first, CRC last), sent in the next 72 read slots
;                             (only when the function command is reached: after 0x33's 64 slots, 0xCC, a matching 0x55).
;   Y counts the words of the running transaction not yet pulled. A reset pulse that cuts a transaction discards them
;   (the chip never sends them later, PROFILE W6, row W06); so does the reset that follows a Match ROM mismatch. A
;   Match ROM byte is pulled after its 8 bits are in (the compare), a Read ROM / Read Scratchpad byte before its first
;   slot.
;   NOSTALL = 0: the host must have each word in the FIFO before the chip needs it (a byte before its first slot);
;   a missing word stalls the core and the slot is lost.
; ---- RX FIFO words (chip -> host) ------------------------------------------------------------------------------------
;   0x0200        RST: a reset pulse answered with a presence pulse (pushed after the presence)
;   0x0100 | B    a byte B received where a command was due: the ROM command after each presence; the function
;                 command after 0x33's 64 slots, after 0xCC, after a matching 0x55
;   rx_format: byte mask 0xFF00 match 0x0100 shift 0; reset mask 0xFFFF match 0x0200.
;
; ---- Profile cases ---------------------------------------------------------------------------------------------------
;   0x55 with another ROM code, a byte that is not 0x33/0x55/0xCC where a ROM command is due, a function command
;   other than 0xBE, the end of the scratchpad: wait for the next reset pulse (no pull in any slot, no record).
; ---- Known limits ----------------------------------------------------------------------------------------------------
;   One slave, standard speed. Not implemented: Search ROM, Alarm Search, overdrive, Convert T, Write/Copy Scratchpad,
;   Recall E2, Read Power Supply, parasite power. A low between 120 us and 180 us is taken as a write-0, not a reset.

.define EV_BYTE 0x100
.define EV_RST  0x200

.config VPIN_IN, 0x0006
.config VPIN_OD, 0x1
.config SHIFT_CTL, 0x0088
.config T_CFG, 0x0010
.config NCO_PER_L, 0x7000
.config NCO_PER_H, 0x17
.config NCO_H_L, 0xB000
.config NCO_H_H, 0x04
.config NCO_CTL, 0
.config BE_CTL, 0

; end of a time slot (entered after tick 0): DQ high again before tick 1, or a reset pulse
.macro SLOTEND
        WAIT P0, TR                 ; DQ high again before tick 1 (180 us after the fall): an ordinary slot
        JMP  reset                  ; slot (timeout): DQ still low at 180 us: a reset pulse
.endm

; a write slot (or a read slot the chip does not drive): one bit into ISR
.macro RXBIT
        WAIT EDGE vp0, FALL, ANC
        WAIT TICK                   ; 30 us after the fall
        INB  vp0
        SLOTEND
.endm

; a read slot the chip drives: the next bit of OSR
.macro TXBIT
        WAIT EDGE vp0, FALL, ANC
        OUTB vp0                    ; 0: pull now; 1: stay released
        WAIT TICK                   ; 30 us after the fall
        SETV vp0=1                  ; release
        SLOTEND
.endm

; 8 write slots -> X = the byte (LSB first)
.macro RXBYTE
        CTL  CLR_ISR
rb:     RXBIT
        JMP  !BITC, rb              ; ISR_THR = 8
        EXT  X, 8
.endm

; send the Y bytes of a transaction from the TX FIFO, one per word
.macro TXBLOCK
tb:     PULL OSR
        SUB  Y, #1                  ; words of the transaction not yet pulled
        LDI  X, #8
tl:     TXBIT
        DJNZ X, tl
        JMP  !YZ, tb
.endm

        SETX vp0=1                  ; out 1, oe 1: released
        LDI  TR, #1                 ; timeouts of one NCO tick (T_SRC = 1)
        LDI  Y, #0                  ; no transaction data owed
; ---- wait for a reset pulse: at start, after a command this slave does not take, after a mismatch, after the
; scratchpad ----
wrst:   WAIT EDGE vp0, FALL, ANC
        WAIT TICK
        SLOTEND
        JMP  wrst
; ---- a reset pulse (DQ low for 180 us): discard the cut transaction's words, presence pulse, RST record ----
reset:  JMP  YZ, rend
        PULL X
        SUB  Y, #1
        JMP  reset
rend:   WAIT P0, ANC                ; end of the reset pulse: presence timing from here
        WAIT TICK                   ; 30 us
        SETV vp0=0                  ; presence pulse
        WAIT TICK                   ; 180 us
        SETV vp0=1
        LDI  X, #EV_RST
        PUSH X
; ---- ROM command ----
        RXBYTE
        ADD  X, #EV_BYTE
        PUSH X                      ; 0x0100 | ROM command
        XOR  X, #(EV_BYTE | 0x33)
        JMP  XZ, rdrom
        XOR  X, #(0x33 ^ 0xCC)
        JMP  XZ, fcmd               ; Skip ROM
        XOR  X, #(0xCC ^ 0x55)
        JMP  !XZ, wrst              ; not a ROM command of this slave
; ---- Match ROM: the 64 bits against the 8 ROM bytes of the TX FIFO, a byte at a time ----
        LDI  Y, #8
mb:     RXBYTE                      ; X = the next 8 bits
        MOV  OSR, Y                 ; keep the count (OSR is free here)
        PULL Y                      ; the ROM byte they must equal
        JMP  XNEY, mis
        MOV  Y, OSR
        SUB  Y, #1
        JMP  !YZ, mb
        JMP  fcmd
mis:    MOV  Y, OSR
        SUB  Y, #1                  ; that byte was pulled; the rest go at the next reset
        JMP  wrst                   ; another slave's ROM: wait for a reset
; ---- Read ROM: the 8 ROM bytes in 64 read slots ----
rdrom:  LDI  Y, #8
        TXBLOCK
; ---- function command ----
fcmd:   RXBYTE
        ADD  X, #EV_BYTE
        PUSH X                      ; 0x0100 | function command
        XOR  X, #(EV_BYTE | 0xBE)
        JMP  !XZ, wrst              ; only Read Scratchpad is implemented
; ---- Read Scratchpad: 9 bytes in 72 read slots ----
        LDI  Y, #9
        TXBLOCK
        JMP  wrst

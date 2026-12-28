; fw/i2c/i2c_slave.s - I2C slave on one core (W3 WP8b step B9; sub-plan row B9 "从机从 C4 起步").
; Origin: a verbatim copy of the W2 count-only draft tools/asm/test/fixtures/count/c4_i2c_slave.s (sha256
; febbe4cca8d5..., 69 words in the 10-03 count table), taken 2026-11-15; no instruction changed (only these header lines).
; Host configuration per speed and clock, as the harness writes it: test/proto_model/i2ccases.py (TR = D, Y = own
; address << 1). Runs on the reference model: docs/plans/w3-wp8b-tdd/i2c-*.txt. Changes from here on are made test
; first.
; B9 host configuration added (comment only): NCO_PER = NCO_H = 0xFFFFFF. The program uses no ticks, but its INB
; and OUTB consume them (isa:2588); with the reset NCO (P = H = 1.0, a tick every cycle) every INB consumed a merged
; tick and the model reported a tick overrun in every slave run of B9 run 1 (commit c02c7ef).
; Q13 (test first: W-17b red on the previous form): rx's SCL-rise wait anchors the NCO (WAIT P0, ANC). An idle of
; more than two tick intervals before a START merges two ticks (isa:1992); the anchor discards them (TICKP <- 0,
; isa:1985-1986) before the INB that would consume them (isa:2588). Same word count (ANC is a field of the WAIT).
;
; Count-only draft (W2 WP4 instruction-count table): not product firmware.
;
; C4 - I2C slave (isa.md §10.9.1 slave items), 7-bit address, Standard and Fast mode with one program:
; the only speed-dependent value is the hold/setup delay D = TR * 2^k_T (host). No reserved rows.
;
; ---- Pins -------------------------------------------------------------------------------------------
; vp0 = SCL, vp1 = SDA, both open-drain (VPIN_OD), OE = 1 set once; out = 1 releases, out = 0 pulls low.
; The slave drives SDA (ACK, read data) and SCL (stretching only). Tiny Tapeout recommended pins (§9.11):
; SCL on uio[2] (input index 7), SDA on uio[3] (index 8) -> VPIN_IN below; chip OSEL_UIO_A (host, chip
; unit, not a .config of this core): uio[2] <- 1 + 4n (vp0 of core n), uio[3] <- 2 + 4n (vp1).
;
; ---- Host configuration and registers (not counted) --------------------------------------------------
;   VPIN_OD    = 0x3                     (recorded below)
;   VPIN_IN    = 0x0087                  (recorded below): INSEL0 = 7 (uio_in[2]), INSEL1 = 8 (uio_in[3])
;   SHIFT_CTL  = 0x0388                  (recorded below): OSR_THR = 8, ISR_THR = 8, OSR MSB first,
;                                        ISR MSB first, AUTOPULL = 0, AUTOPUSH = 0, NOSTALL = 0 (blocking
;                                        PULL/PUSH = clock stretching, §2.12)
;   T_CFG      = k_T, T_SRC = 0
;   TR         = D / 2^k_T, the hold/setup delay (write-register index 2; firmware never writes TR).
;                D is used (a) as SDA hold after an SCL fall before the slave changes SDA, (b) as SDA
;                setup before the slave releases a stretched SCL (UM10204 Rev. 6 Table 10 note [4]/[5] =
;                Rev. 7.0 Table 11 note [3]/[4]: "valid by the set-up time before it releases the clock";
;                tr(max) + tSU;DAT = 300 + 100 ns Fm (derived), 1000 + 250 ns Sm), and (c) as the
;                START/STOP qualification time: an SDA move counts as a START or STOP only if SCL is
;                high when the move is seen AND still high D later (Rev. 6 Table 10 note [3]: a device
;                bridges the undefined region of the SCL fall with >= 300 ns internal SDA hold).
;                Rules: 300 ns <= D; tr + tSU;DAT <= D + 1 cycle; D + 4 cycles < tHD;STA,min (0.6 us
;                Fm, 4.0 us Sm); read data valid D + 4 cycles after the SCL fall <= tVD;DAT (0.9 us Fm,
;                3.45 us Sm). 2 * D + 16 cycles <= master tLOW avoids a visible stretch at the ACK (a
;                visible stretch is legal, only slower).
;                50 MHz, k_T = 0 (§10.9.2): Fm TR = 20 (setup 21 cycles = 420 ns), Sm TR = 63 (1280 ns).
;   Y          = own 7-bit address << 1 (write-register index 1). Firmware has no shift, so the host
;                pre-shifts; the received address byte with R/W masked off is compared with XNEY.
;   WRAP       = from .wrap_target / .wrap
;
; ---- RX FIFO words (slave -> host) -------------------------------------------------------------------
;   0x000-0x0FF  a data byte written by the master
;   0x100 | a    addressed: START or repeated START with our address; a = address byte, bit 0 = R/W
;                (bit 0 = 1: the master reads - push the first reply byte)
;   0x200        end of a master write (STOP or repeated START after the address/data of our write)
;   0x300        the master ACKed a byte we sent: push the next reply byte
;   0x301        the master NACKed a byte we sent: end of the read, push nothing more
; ---- TX FIFO words (host -> slave) -------------------------------------------------------------------
;   one reply byte per word in [7:0]. Push exactly one word after each 0x1.. marker with R/W = 1 and after
;   each 0x300; never after 0x301 (a word pushed then would be sent in the next read). While the TX FIFO
;   is empty the slave holds SCL low (stretch) - the master's stretch timeout bounds the host latency.
; ---- Flow control ------------------------------------------------------------------------------------
;   A full RX FIFO stalls PUSH with SCL held low at byte boundaries (write data, markers, 0x300). The
;   0x200 and 0x301 pushes happen while the master owns SCL: if the RX FIFO is full there, the slave may
;   miss the next START; the host must keep room for them (pop at least once per marker it handles).
; ---- Not covered (see i2c.features.md) ---------------------------------------------------------------
;   general call, 10-bit addresses, the 50 ns spike filter tSP, an SMBus target-side timeout.

.define ADDR_MARK 0x100
.define EV_END    0x200
.define EV_ACK    0x300
.define EV_NACK   0x301

.config VPIN_OD, 0x3
.config VPIN_IN, 0x0087
.config SHIFT_CTL, 0x0388

.macro HOLDSET pin, level           ; wait D (hold or setup), then drive a line: the SETV is the slot
        DELAY                       ; of WAIT !ALWAYS,TR and always runs
        SETV pin=level
.endm

.macro CLOCK                        ; one master SCL high phase: rise, then fall
        WAIT P0
        WAIT !P0
.endm

        SETX vp0=1, vp1=1           ; out = 1 and OE = 1 on both open-drain lines: released
        .wrap_target
; ---- idle: wait for START (SDA falls while SCL is high); a STOP needs no action here ----
idle:   WAIT EDGE vp1, FALL
        JMP  !P0, idle              ; SCL low at the SDA fall: a data change (e.g. another slave's bit
                                    ; ahead of its SCL release), not a START
        DELAY                       ; D: an SDA fall just ahead of a slow SCL fall is a data change
        JMP  !P0, idle              ; slot: SCL low after D: not a START, keep waiting
start:  CTL  CLR_ISR                ; new frame: drop a partial byte
        LDI  X, #1                  ; X != 0: the next byte is the address byte
        WAIT !P0                    ; end of tHD;STA
; ---- receive 8 bits from the master; START/STOP detected in every SCL high phase ----
rx:     WAIT P0, ANC                ; SCL high; Q13: the anchor discards a tick merged during a long idle
        INB  vp1                    ; sample SDA
        WAIT CHG vp0|vp1            ; SCL falls, or SDA moves while SCL is high
        JMP  P0, cond               ; SCL still high: START or STOP candidate
bitend: JMP  !BITC, rx              ; ISR_THR = 8
        JMP  XZ, wrbyte             ; X = 0: a data byte of a master write
; ---- address byte (SCL low) ----
        EXT  X, 8
        AND  X, #-2                 ; address << 1, R/W bit cleared
        JMP  XNEY, idle             ; not ours: leave SDA released (NACK), wait for the next START
        SETV vp0=0                  ; stretch: hold SCL low while we act
        EXT  X, 8
        ADD  X, #ADDR_MARK          ; marker 0x100 | address byte (bit 0 = R/W)
        PUSH X                      ; stalls with SCL held while the RX FIFO is full
        JMP  ack
wrbyte: SETV vp0=0                  ; stretch
        PUSH ISR                    ; data byte to the host (stalls with SCL held while the RX FIFO is full)
ack:    HOLDSET vp1, 0              ; hold, then ACK: SDA low
        HOLDSET vp0, 1              ; setup, then release SCL
        CLOCK                       ; the master clocks our ACK
        SETV vp0=0                  ; stretch
        EXT  X, 1                   ; R/W of the address byte; 0 after a data byte (PUSH ISR cleared ISR)
        JMP  !XZ, rdbyte            ; master read
        CTL  CLR_ISR                ; master write: drop the address byte
        HOLDSET vp1, 1              ; hold, then release SDA (the master's next bit appears)
        HOLDSET vp0, 1              ; setup, then release SCL
        JMP  rx                     ; X = 0: data bytes follow
; ---- master read: send bytes from the TX FIFO ----
rdack:  WAIT !P0                    ; ACK clock low
        SETV vp0=0                  ; stretch
        LDI  X, #EV_ACK
        PUSH X                      ; ask the host for the next byte
rdbyte: PULL OSR                    ; SCL held low while the TX FIFO is empty
        DELAY                       ; hold after the SCL fall
        OUTB vp1                    ; slot: bit 7 on SDA
        HOLDSET vp0, 1              ; setup (D + 1 cycles after the SDA change), release SCL
        LDI  X, #7
rdbit:  CLOCK                       ; the master samples, SCL falls
        DELAY                       ; hold
        OUTB vp1                    ; slot: next bit
        DJNZ X, rdbit
        CLOCK                       ; bit 0
        HOLDSET vp1, 1              ; hold, then release SDA for the master's ACK
        WAIT P0                     ; ACK clock high
        JMP  !P1, rdack             ; SDA low: ACK, another byte follows
        LDI  X, #EV_NACK            ; NACK: end of the read; SDA stays released
        PUSH X
        .wrap                       ; -> idle: STOP or repeated START follows
; ---- SDA moved while SCL was high ----
cond:   DELAY                       ; D: qualify (SCL must still be high, see TR above)
        JMP  !P0, bitend            ; slot: SCL fell within D: the SDA move was a data change
        JMP  !XZ, cond2             ; in the address byte: no transfer of ours to close
        LDI  X, #EV_END
        PUSH X                      ; end of our master write
cond2:  JMP  !P1, start             ; SDA low: repeated START
        JMP  idle                   ; SDA high: STOP

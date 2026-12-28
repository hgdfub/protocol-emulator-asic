; fw/i2c/i2c_master.s - I2C master on one core (W3 WP8b step B9; sub-plan row B9 "主机从 C3 起步"; for W3-P).
; Origin: a verbatim copy of the W2 count-only draft tools/asm/test/fixtures/count/c3_i2c_master.s (sha256
; 0bf3ebeacb29..., 64 words in the 10-03 count table), taken 2026-11-15; no instruction changed (only these header lines).
; Host configuration per speed and clock, as the harness writes it: test/proto_model/i2ccases.py (from the "Host
; configuration" block below: NCO_PER = 256 f tLOW / 3, NCO_H = 256 (f tHIGH - 4), T_CFG = k_T, TR).
; Runs on the reference model: docs/plans/w3-wp8b-tdd/i2c-*.txt. Changes from here on are made test first.
;
; Count-only draft (W2 WP4 instruction-count table): not product firmware.
;
; C3 - I2C master (isa.md §10.9.1 master items). One program for 100 kHz and 400 kHz: the bus timing is
; host configuration only (NCO period, anchor offset H, TR/k_T). No reserved rows.
; Updated to revision list E2 (2026-10-03): errors are reported in RX FIFO words only (no event flag,
; isa.md §6.14.4, §10.9.3); the aborted transfer is dropped up to one host resync word per error word.
;
; ---- Pins -------------------------------------------------------------------------------------------
; vp0 = SCL, vp1 = SDA, both open-drain (VPIN_OD), OE = 1 set once; out = 1 releases the line, out = 0
; pulls it low (§2.8). Tiny Tapeout recommended pins (§9.11): SCL on uio[2] (input index 7), SDA on uio[3]
; (index 8) -> VPIN_IN below; chip OSEL_UIO_A (host, chip unit, not a .config of this core):
; uio[2] <- 1 + 4n (vp0 of core n), uio[3] <- 2 + 4n (vp1).
;
; ---- Host configuration (not counted) ----------------------------------------------------------------
;   VPIN_OD    = 0x3                      (recorded below)
;   VPIN_IN    = 0x0087                   (recorded below): INSEL0 = 7 (uio_in[2]), INSEL1 = 8 (uio_in[3])
;   SHIFT_CTL  = 0x0390                   (recorded below): OSR_THR = 16 (field 0), ISR_THR = 9,
;                                         OSR MSB first, ISR MSB first, AUTOPULL = 0, AUTOPUSH = 0, NOSTALL = 0
;   NCO_PER    = 256 * f_clk * tLOW / 3   one tick = a THIRD of the SCL low time (P = tLOW/3): SDA changes
;                                         one tick after the SCL fall (hold = P, valid by P + tr), and SCL
;                                         is released two ticks later (setup = 2P); see i2c.features.md
;   NCO_H      = 256 * (f_clk * tHIGH - 4)   §7.5.4: high time = H + 4 cycles from the SCL threshold crossing
;   T_CFG      = k_T, T_SRC = 0           unit of the clock-stretch timeout
;   TR         = stretch timeout in 2^k_T-cycle units (write-register index 2; firmware never writes TR).
;                It runs from our SCL release edge (§10.9.3), so the bus sees tLOW + TR * 2^k_T (+ c_f)
;                of SCL low before the abort. I2C has no stretch limit: any value the host likes. SMBus
;                option: tTIMEOUT is a window, min 25 ms / max 35 ms (SMBus 3.3.1 Table 2, read first-hand
;                in docs/plans/2026-09-29-facts-i2c-smbus-sigrok-receipt.md). Take t_TO = 30 ms and
;                TR * 2^k_T = t_TO * f_clk exactly (§10.9.3 Test, first bullet): 50 MHz k_T = 5,
;                TR = 46875; 40 MHz k_T = 5, TR = 37500. The bus then sees 30 ms + tLOW + c_f, inside
;                the window counted from either SCL edge.
;   WRAP       = from .wrap_target / .wrap
;   Example at 50 MHz: 400 kHz tLOW 1.5 us, tHIGH 1.0 us: NCO_PER 0x001900 (25.0),  NCO_H 0x002E00 (46);
;                      100 kHz tLOW 5.0 us, tHIGH 5.0 us: NCO_PER 0x005355 (83.33), NCO_H 0x00F600 (246).
;   Host rules: tHIGH >= max(tHIGH,min, tSU;STA,min, tSU;STO,min) + 1 cycle, i.e. >= 4.7 us + 1 cycle in
;   Standard mode (tSU;STA = 4.7 us > tHIGH,min = 4.0 us), >= 0.6 us + 1 cycle in Fast mode;
;   P = tLOW/3 >= 4 cycles (keep-up, §7.4.3); P + tr <= tVD;DAT,max, i.e. tLOW <= 1.8 us in Fast mode
;   (0.9 us - 300 ns) and tLOW <= 7.35 us in Standard mode (3.45 us - 1000 ns), UM10204 Rev. 6 Table 10 =
;   Rev. 7.0 Table 11.
;   Deviation from the §4.22 reference program (P = tLOW, SDA changed 2 cycles after our SCL fall): here
;   SDA changes P = tLOW/3 after the SCL fall: hold >= 433 ns >= tf,max (UM10204 Rev. 7.0 Table 11 note [2]:
;   SCL below 0.3 VDD before SDA moves), and data valid within tVD;DAT inside an unstretched tLOW.
;
; ---- Command word (TX FIFO, one per byte transfer) ---------------------------------------------------
;   [15:8]  data byte to send (write), or 0xFF (read: SDA released for the 8 data bits)
;   [7]     the 9th (ACK) bit the master drives: 1 = release (write: the slave ACKs; read: master NACK,
;           used for the LAST byte of a read); 0 = master ACK (read, more bytes follow)
;   [2] RD     1 = read byte: bit [7] is our own ACK/NACK, the sampled ACK bit is not checked
;   [1] STOP   send STOP after this byte
;   [0] START  send START before this byte; a repeated START if the bus is held (same code path)
;   [6:3]   0
;   7-bit address: the first byte after START, host-formed: ((addr << 1 | R/W) << 8) | 0x80 | START.
;   Write n bytes: START|addr/W, data ... , data|STOP.  Read n bytes: START|addr/R, then (n-1) x
;   (0xFF00 | RD) and 0xFF80 | RD | STOP. Write-then-read: ..., START|addr/R (repeated START), ...
;   Host rule: write bytes have [7] = 1 and the last read byte before a START or STOP has [7] = 1, so SDA
;   is released at every START (the START block does not release it again).
;   0x0000 is therefore never a command (a write byte with [7] = 0): it is the resync word (error protocol).
;
; ---- RX FIFO words -----------------------------------------------------------------------------------
;   one result per executed byte command: [8:1] the 8 SDA bits sampled (read data, or the echo of the
;   written byte), [0] the ACK bit sampled (0 = ACK, 1 = NACK); 0x000-0x1FF
;   ERR_NACK 0x401: a byte without RD was NACKed (address: no such device); after its result word; the
;                   master then sends STOP
;   ERR_TMO  0x402: a slave held SCL low longer than TR * 2^k_T (clock-stretch timeout); both lines are
;                   released 2 cycles after the timeout (c_f = 2, §10.9.3), no STOP is sent (§10.9.3:
;                   not SMBus-compliant on that point, SMBus 3.3.1 note 3 wants a STOP), the partial byte
;                   gives no result word
; ---- Error protocol (RX FIFO words only; no event flag, isa.md §6.14.4) ------------------------------
;   On an error the firmware pushes the error word, finishes the error action (STOP after a NACK, line
;   release after a timeout), then, once per error word, drops TX FIFO words up to and including the next
;   0x0000 (stalling, bus released, while the FIFO is empty; a timeout in the STOP after a NACK pushes two
;   error words and drops twice, `tmo2`). Host: on every error word stop pushing commands of the transfer,
;   push one resync word 0x0000, then the next transfer. The k-th drop ends at the k-th resync word (no race).
; ---- Flow control ------------------------------------------------------------------------------------
;   An empty TX FIFO stalls PULL: bus idle after a STOP, or SCL held low between bytes (master stretch).
;   A full RX FIFO stalls PUSH with SCL held low. After either stall the NCO is re-anchored, so SDA setup
;   and tLOW are met however long the stall was.

.define F_START  0x01
.define F_STOP   0x02
.define F_RD     0x04
.define ERR_NACK 0x401
.define ERR_TMO  0x402

.config VPIN_OD, 0x3
.config VPIN_IN, 0x0087
.config SHIFT_CTL, 0x0390

.macro SCLHI                        ; release SCL, wait until it is seen high (a slave may stretch),
        SETV vp0=1                  ; anchor the NCO at the observed rise; the slot is the stretch timeout
        WAIT P0, TR, ANC
        JMP  tmo
.endm

.macro TESTF flag                   ; Y <- command AND flag; test with YZ
        MOV  Y, X
        AND  Y, #flag
.endm

        SETX vp0=1, vp1=1           ; out = 1 and OE = 1 on both open-drain lines, same edge: bus released
        .wrap_target
cmd:    PULL X                      ; next command (stalls: bus idle, or SCL held low between bytes)
        MOV  OSR, X                 ; bits [15:7] go out MSB first (OSR_THR = 16)
        ANCHOR                      ; a stall leaves the tick phase unknown: tick 0 at +H, then every P
        WAIT TICK                   ; tick 0: SDA hold after our last SCL fall >= H
        TESTF F_START
        JMP  YZ, bit                ; no START: first data bit
; ---- START or repeated START (SDA already released, see host rule; bus idle: SCL high, bus held: low) ----
        WAIT TICK
        WAIT TICK                   ; SCL low >= H + 2P >= tLOW,min; after a STOP also tBUF (see .md)
        SCLHI
        WAIT TICK                   ; tSU;STA = H + 4 cycles (= tHIGH)
        INIT vp1, LOW               ; W3-P SHADOW build: wait for the peer's START (isa 8.11.3), the only added line
        SETV vp1=0                  ; START: SDA falls while SCL is high
        WAIT TICK
        WAIT TICK
        WAIT TICK                   ; tHD;STA = 3P = tLOW (Sm: 4.7 us >= 4.0 us)
        SETV vp0=0                  ; SCL low
; ---- 9 bits: 8 data + ACK, full duplex (SDA out from OSR, SDA in to ISR) ----
bit:    WAIT TICK                   ; P after the SCL fall: data hold = P, data valid by P + tr
        OUTB vp1                    ; SDA <- next bit (1 = release)
        WAIT TICK
        WAIT TICK                   ; end of tLOW (3P): data setup = 2P
        SCLHI
        WAIT TICK                   ; end of tHIGH
        INB  vp1, ss vp0.OUT=0      ; sample SDA (edge c-1), then SCL low (edge c+1)
        JMP  !BITC, bit             ; ISR_THR = 9
; ---- byte done, SCL low ----
        TESTF F_RD
        JMP  !YZ, done              ; read byte: the ACK bit is our own
        EXT  Y, 1                   ; ACK bit sampled from the slave
        JMP  !YZ, nack              ; 1 = NACK
done:   PUSH ISR                    ; result word (stalls with SCL held low while the RX FIFO is full)
        TESTF F_STOP
        JMP  YZ, cmd
; ---- STOP (SCL low) ----
stop:   ANCHOR                      ; the PUSH above may have stalled
        WAIT TICK                   ; SDA hold after the SCL fall
        SETV vp1=0                  ; SDA low while SCL is low
        WAIT TICK
        WAIT TICK                   ; SCL low >= H + 2P; SDA setup 2P
        SCLHI
        WAIT TICK                   ; tSU;STO = H + 4 cycles (= tHIGH)
        SETV vp1=1                  ; STOP: SDA rises while SCL is high (tBUF: next START path)
        JMP  !XZ, cmd               ; X = 0 only on the STOP that follows a NACK
; ---- error exit: drop the rest of the aborted transfer up to the host's resync word ----
errfl:  PULL X                      ; stalls while the TX FIFO is empty (bus released)
        JMP  !XZ, errfl             ; a stale command: drop it; 0x0000: resync, next transfer
        .wrap                       ; -> cmd

nack:   PUSH ISR                    ; result of the NACKed byte
        LDI  Y, #ERR_NACK
        PUSH Y
        LDI  X, #0                  ; mark: after the STOP take the error exit (tmo tests it too)
        JMP  stop

tmo:    SETV vp0=1, vp1=1           ; release both lines; no STOP while a slave holds SCL low
        CTL  CLR_ISR                ; drop the partial byte
        LDI  Y, #ERR_TMO
        PUSH Y
        JMP  !XZ, errfl             ; one error word: one drop
tmo2:   PULL X                      ; X = 0: the timeout came in the STOP after a NACK, two error words
        JMP  !XZ, tmo2              ; (ERR_NACK, ERR_TMO): drop up to the first resync word here,
        JMP  errfl                  ; and up to the second one in errfl

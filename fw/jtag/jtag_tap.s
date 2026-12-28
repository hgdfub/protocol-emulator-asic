; fw/jtag/jtag_tap.s - JTAG test access port (TAP) on one core (W11-FW-C4, 2026-12-22).
; Dispatch docs/plans/w11/fw-c4/DISPATCH.md; interface docs/plans/w11/judge-c4/PROFILE.md r1 §2 (rows J01-J16).
; Tier C: named as a candidate at design time, firmware written after the freeze.
; Cores used: 1 (core 0). Program words: the assembler's count line (docs/plans/w11/fw-c4/STATUS.txt).
;
; ---- Pins -----------------------------------------------------------------------------------------------------
; vp0 = TCK (ui_in[0], INSEL0 = 0), vp1 = TMS (ui_in[1], INSEL1 = 1), vp2 = TDI (ui_in[2], INSEL2 = 2): inputs.
; vp3 = TDO (uio[0], INSEL3 = 5), push-pull (VPIN_OD = 0). Chip OSEL_UIO_A (host, chip unit) = 0x0004:
;       uio[0] <- core 0 vp3; LISTEN_CTL = 0. TDO is driven (oe = 1) only between the first TCK fall after the
;       entry into Shift-IR / Shift-DR and the first fall after the entry into Exit1; released everywhere else.
;
; ---- What the chip does by itself / what the host precomputes ----------------------------------------------------
; The chip: follows the foreign TCK (WAIT EDGE on both edges, no timeout: TCK may stop in either phase for any
;   time), the 16-state controller (the state is the program position; TMS is read one cycle after the rise is
;   seen), the 4-bit instruction register (capture 0001, true shift register, Update-IR), the decode (1110 IDCODE,
;   everything else bypass), the bypass register (capture 0), the 32-bit identification register (capture IDCODE,
;   true shift register), the TDO enable, value and release at the TCK fall, the IR records.
; The host: loads the program and the configuration records below, and writes the IDCODE constant once before
;   START (write-register OP): TR = IDCODE[15:0] = 0x9001, Y = IDCODE[31:16] = 0xA5C3. Nothing during a row; the
;   TX FIFO is not used. It pops the RX FIFO at the end.
;
; ---- Host configuration (plan fw/jtag/plans/tap.json) -----------------------------------------------------------
;   VPIN_IN 0x5210, VPIN_OD 0, SHIFT_CTL 0x1000 (OSR and ISR 16 bits, both LSB first, no autopull or autopush,
;   NOSTALL = 1), T_CFG 0, NCO_PER 0xFFFFFF and H 1.0 (no timed waits; a tick only every 65536 cycles), NCO_CTL 0.
;
; ---- Registers ---------------------------------------------------------------------------------------------------
;   EVT flag 0: the current instruction, 1 = IDCODE (set in Test-Logic-Reset, written in Update-IR), 0 = bypass.
;   Instruction scan: OSR = the 4-bit register, bit 0 next on TDO. The OUTB at each fall in Shift-IR puts bit 0 on
;     TDO and shifts right; the TDI bit of the next rise is added at bit 3 (through X: OSR has no ALU), or at bit 2
;     when the OUTB of the following fall came first. In Exit1/Pause/Exit2/Update-IR OSR holds the register.
;   Bypass scan: OSR bit 0 = the bypass bit (LDI OSR by the TDI level at each rise in Shift-DR).
;   IDCODE scan: a 32-bit shift register in three 16-bit stages. OSR shifts out (OUTB at each fall), ISR takes TDI
;     in (INB at each rise, LSB first), X holds the middle 16 bits. Every 16 shifts (BITC): OSR <- X, X <- ISR,
;     ISR cleared. Capture-DR: OSR <- TR, X <- Y, ISR cleared. TDI therefore appears on TDO 32 TCK later.
;
; ---- RX FIFO words (chip -> host), PROFILE §2.5 -------------------------------------------------------------------
;   IR record 0x01A0 | r, pushed at every entry into Update-IR; r = the 4 bits of the instruction shift register,
;   bit 0 = the bit that was next on TDO (after a 4-bit scan: the first TDI bit).
;   rx_format: ir mask 0xFFF0 match 0x01A0 shift 0. Nothing else is pushed. TX FIFO: not used.
;
; ---- Timing (40 MHz; d = cycle in which the core sees the edge, 2 cycles after the pad) --------------------------
;   TDO changes (enable, value, release) by the word at d+1 after a TCK fall: pad edge 3-4 cycles (75-100 ns)
;   after the fall. TMS is read at d+1 and TDI at d+1 or d+2 after the rise: they must hold 3 cycles (75 ns) after
;   the TCK rise. Longest path between a rise and the WAIT for the fall: 4 words; between a fall and the WAIT for
;   the rise: 4 words; between two rises without a fall wait: 9 words (Exit2-IR -> Update-IR with its record). The
;   WAIT for an edge must issue no later than the cycle the edge is seen in, so a TCK half period needs 5 cycles
;   (4 MHz at 40 MHz); the profile's rows go to 6 cycles (3.33 MHz).
;
; ---- Behaviour on the profile's error and corner cases -------------------------------------------------------------
;   Unknown instruction codes select bypass. A reset out of any state (TMS = 1 for 5 rises) ends in
;   Test-Logic-Reset with IDCODE current; on the way Update-IR/-DR are passed like any Update (an IR record with
;   the part-shifted register). A 0-bit scan (Capture -> Exit1 -> Update) never enables TDO. Pause keeps the
;   registers; after Exit2 -> Shift the scan goes on with the next bit.
;
; ---- Known limits ------------------------------------------------------------------------------------------------
;   No boundary-scan register, no TRST*, no instruction but BYPASS and IDCODE. TCK phases shorter than 5 cycles are
;   not followed (no edge latch, isa 4.3): the controller then loses step without a flag. TMS/TDI hold 75 ns after
;   the rise (a real 1149.1 device asks a few ns). TDO delay 75-100 ns from the TCK fall (PROFILE T7 reading (a)).
;   NOSTALL = 1: a 9th unread IR record is dropped and sets OVERRUN (the host drains every 8 records at the latest).

.config VPIN_IN, 0x5210
.config VPIN_OD, 0x0
.config SHIFT_CTL, 0x1000
.config T_CFG, 0
.config NCO_PER_L, 0xFFFF
.config NCO_PER_H, 0xFF
.config NCO_H_L, 0x0100
.config NCO_H_H, 0
.config NCO_CTL, 0

.define IR_TAG    0x1A0             ; IR record 0x01A0 | r
.define IR_IDCODE 0xE               ; 1110

; ---- Test-Logic-Reset (power-up state: the program starts here) --------------------------------------------------
tlr:    EVTS ev0                    ; IDCODE is the current instruction
tlr_w:  WAIT EDGE vp0, RISE
        JMP  P1, tlr_w
; ---- Run-Test/Idle
rti:    WAIT EDGE vp0, RISE
        JMP  !P1, rti
; ---- Select-DR-Scan
seldr:  WAIT EDGE vp0, RISE
        JMP  P1, selir
; ---- Capture-DR: load the selected register, the rise that leaves the state finds it loaded
        JMP  EV0, capid
        LDI  OSR, #0                ; bypass captures 0
        JMP  capw
capid:  MOV  OSR, TR                ; IDCODE[15:0]
        MOV  X, Y                   ; IDCODE[31:16]
        CTL  CLR_ISR
capw:   WAIT EDGE vp0, RISE
        JMP  P1, ex1dr              ; Capture-DR -> Exit1-DR: no shift, TDO stays released
; ---- Shift-DR (entered from Capture-DR or Exit2-DR: this rise did not shift)
shdr:   JMP  EV0, shid
; bypass register
shby:   WAIT EDGE vp0, FALL
        OUTB vp3, ss vp3.OE=1       ; TDO <- the bypass bit, enabled; OSR <- 0
        WAIT EDGE vp0, RISE
        JMP  P1, shbx               ; last shift of this stretch
        JMP  !P2, shby              ; TDI = 0: the bit is 0 already
        LDI  OSR, #1                ; TDI = 1
        JMP  shby
shbx:   JMP  !P2, ex1dr
        LDI  OSR, #1
        JMP  ex1dr
; identification register
shid:   WAIT EDGE vp0, FALL
        OUTB vp3, ss vp3.OE=1       ; TDO <- bit 0, enabled; OSR shifts right
shid_r: WAIT EDGE vp0, RISE
        INB  vp2                    ; TDI in at the far end
        JMP  P1, shix               ; last shift of this stretch
        JMP  !BITC, shid
        MOV  OSR, X                 ; 16 shifts: the next 16 bits move up
        WAIT EDGE vp0, FALL
        OUTB vp3, ss vp3.OE=1
        MOV  X, ISR
        CTL  CLR_ISR
        JMP  shid_r
shix:   JMP  !BITC, ex1dr
        MOV  OSR, X                 ; 16 shifts completed by the exit shift
        WAIT EDGE vp0, FALL         ; Exit1-DR
        SETD vp3=0                  ; TDO released
        MOV  X, ISR
        CTL  CLR_ISR
        JMP  ex1dr_b
; ---- Exit1-DR
ex1dr:  WAIT EDGE vp0, FALL
        SETD vp3=0                  ; TDO released
ex1dr_b: WAIT EDGE vp0, RISE
        JMP  P1, upddr
; ---- Pause-DR
padr:   WAIT EDGE vp0, RISE
        JMP  !P1, padr
; ---- Exit2-DR
        WAIT EDGE vp0, RISE
        JMP  !P1, shdr
; ---- Update-DR (nothing to update: neither register has a parallel output)
upddr:  WAIT EDGE vp0, RISE
        JMP  P1, seldr
        JMP  rti
; ---- Select-IR-Scan
selir:  WAIT EDGE vp0, RISE
        JMP  P1, tlr
; ---- Capture-IR
        LDI  OSR, #1                ; 0001
        WAIT EDGE vp0, RISE
        JMP  P1, ex1ir
        JMP  shir
; ---- Shift-IR
shir1:  WAIT EDGE vp0, FALL         ; the last rise shifted a 1 in: it is added after this fall's OUTB, at bit 2
        OUTB vp3, ss vp3.OE=1
        MOV  X, OSR
        ADD  X, #4
        MOV  OSR, X
shir_r: WAIT EDGE vp0, RISE
        JMP  P1, shirx              ; last shift of this stretch
        JMP  P2, shir1
shir:   WAIT EDGE vp0, FALL         ; (entry from Capture-IR or Exit2-IR, or the last rise shifted a 0 in)
        OUTB vp3, ss vp3.OE=1       ; TDO <- bit 0, enabled; OSR shifts right
        JMP  shir_r
shirx:  JMP  !P2, ex1ir
        WAIT EDGE vp0, FALL         ; Exit1-IR
        SETD vp3=0                  ; TDO released
        MOV  X, OSR
        ADD  X, #8                  ; the 1 of the exit shift, at bit 3
        MOV  OSR, X
ex1ir_b: WAIT EDGE vp0, RISE
        JMP  P1, updir
; ---- Pause-IR
pair:   WAIT EDGE vp0, RISE
        JMP  !P1, pair
; ---- Exit2-IR
        WAIT EDGE vp0, RISE
        JMP  !P1, shir
        JMP  updir
; ---- Exit1-IR (after a shift of 0, or straight from Capture-IR)
ex1ir:  WAIT EDGE vp0, FALL
        SETD vp3=0                  ; TDO released
        JMP  ex1ir_b
; ---- Update-IR: the shift register becomes the current instruction; one IR record
updir:  MOV  X, OSR
        ADD  X, #IR_TAG
        PUSH X
        XOR  X, #(IR_TAG | IR_IDCODE)
        EVTC ev0                    ; every other code: bypass
        JMP  !XZ, updw
        EVTS ev0                    ; 1110: IDCODE
updw:   WAIT EDGE vp0, RISE
        JMP  P1, seldr
        JMP  rti

; fw/manchester/manchester.s - house Manchester protocol, chip side, on one core (W11-F, role 未, 2026-12-21).
; Protocol: docs/plans/w11/manchester/PROTOCOL.md r1 (this project's own protocol on the IEEE 802.3 Manchester
; line code; the reply rule is the project's own, not DALI). Judge interface: docs/plans/w11/judge-manchester/
; PROFILE.md r1. Host plan: docs/plans/w11/fw-manchester/plans/manchester.json.
;
; What the chip does by itself (no host traffic between START and the end of the run):
;   receive a 17-bit frame on RX (preamble 10101011, data byte LSB first, even parity), decide whether it is
;   valid, report each valid data byte to the host, and to every valid frame (and only to valid frames) send
;   one reply frame on TX: same layout, data = the received byte inverted, starting 2 T after the received
;   frame's end (PROTOCOL §4). The reply is encoded on chip, half-bit by half-bit; the host supplies nothing.
;
; ---- Pins -----------------------------------------------------------------------------------------------
;   vp0 = RX  <- ui_in[1]   (VPIN_IN INSEL0 = 1; recorded below)
;   vp1 = TX  -> uo_out[6]  (chip OSEL_UO_C = 2 = vpin 1 of core 0: the plan's chip_cfg), push-pull, idle low
;   No other pad is selected or driven (uo_out[0..5] and every uio stay 0; ui_in[4] LISTEN is not used).
;
; ---- Host configuration -----------------------------------------------------------------------------------
;   All core-0 values are the .config records below (written by the host in source order before START):
;   SHIFT_CTL 0x1000  ISR and OSR LSB first, thresholds 16, no autopush/autopull, NOSTALL = 1 (a PUSH into a
;                     full RX FIFO drops the word and sets OVERRUN; the core never stalls)
;   T_CFG     0x0000  T counts clock cycles (k_T = 0): the RX windows below are in cycles
;   NCO_PER   200 cycles = T/2 (0x00C800, 16.8): one tick per reply half-bit
;   NCO_H     995 cycles (0x03E300, 16.8): the reply grid offset (derivation below)
;   NCO_CTL, BE_CTL 0: no clock recovery, bit engine off (OUTB on vp1 is a direct write)
;   VPIN_IN   0x0001
;   Chip unit (plan chip_cfg): OSEL_UO_C (0x02) = 2. No register writes, no TX FIFO prefill, then START.
;
; ---- FIFO words ---------------------------------------------------------------------------------------------
;   RX FIFO (chip -> host): one word per valid frame, in order: [7:0] = the received data byte, [15:8] = 0.
;     Invalid or abandoned frames give no word. Nothing else is pushed.
;   TX FIFO (host -> chip): not used. The reply byte is the received byte inverted (PROTOCOL §4), not a host
;     payload, and the host does not pre-encode anything.
;
; ---- Receiving (PROTOCOL §3) --------------------------------------------------------------------------------
;   Arm only after RX has been idle low for 2 T (at START, and after any invalid or abandoned frame). The first
;   rising edge is the mid-bit edge of preamble bit 1. Every later bit k = 2..17 is taken at its mid-bit edge,
;   which must come within a window of about 0.74 T .. 1.25 T after the previous mid-bit edge (a boundary edge
;   at T/2 falls before the window and is ignored); the bit value is the RX level after that edge. Each
;   mid-bit edge re-anchors the NCO (WAIT CHG ..., ANC), so the ±2 % rate rows do not accumulate drift.
;   Window (cycles after the met cycle d of a mid-bit edge; edges reach VIS 2 cycles after the pad):
;     the WAIT CHG issues at d + o + RX_SKIP + 1 (o = 4..11 instructions after d, by place in the program) and
;     expires RX_WIN - 1 cycles later: about [d + 295, d + 505] = [0.74 T, 1.26 T]. A boundary edge comes at
;     most 205 cycles after d (-2 % rate: T'/2 = 204.1 cycles, +1 for sampling); a mid-bit edge 391 .. 409.
;   No edge in the window: the frame is abandoned (no word, no reply) and the chip re-arms after 2 T of idle
;   low. Reading: PROTOCOL §3 abandons after "no edge for more than 1.25 T"; here the window is measured from
;   the last mid-bit edge, so a frame whose mid-bit edge is missing is dropped at 1.25 T after the previous
;   mid-bit edge even when a boundary edge came in between (such a frame is invalid either way).
;   Valid: 17 mid-bit edges, preamble 10101011 (bit 1 is a 1 by construction: the arming edge rises), even
;   parity (the parity bit equals the XOR of the data bits). Preamble error: dropped after bit 8.
;
; ---- Reply timing (PROTOCOL §4, PROFILE P1) ----------------------------------------------------------------
;   The 17th (parity) mid-bit edge at the pad, time m17, is seen by the anchoring WAIT CHG in cycle d.
;   Pad change during cycle e (25e <= m17 < 25e + 25 ns) -> sampled at edge e+1 -> VIS from cycle d = e + 2
;   (isa §3.10). The anchor puts tick k at cycle d + ceil(H + k P) = d + 995 + 200 k (isa §3.5.7, §7.5).
;   Every reply level is written by the instruction right after a WAIT TICK, so it reaches the pad at edge
;   tick + 3 (isa §3.8.5): edge e + 1000 + 200 k, i.e. m17 + 25,000 + 5,000 k ns when m17 is on a clock edge
;   (up to 25 ns earlier otherwise). Rule: G = F_end + 2 T = m17 + T/2 + 2 T = m17 + 25,000 ns, half-bit
;   boundary j at G + 5,000 j. So tick k = boundary j = k (k = 0..34) with H = 1000 - 5 = 995 cycles:
;   5 = 2 (synchronizer, constant) + 3 (WAIT TICK release and the writing instruction). The first reply edge
;   (bit 1 = 1: low half then high) is tick 1: G + T/2 = m17 + 3 T. Tick 34 returns TX to idle low at G + 17 T.
;   The reply's bit time is the NCO's exact 400 cycles (no drift); the tolerance ±200 ns is 8 cycles.
;
; ---- Encoding the reply ----------------------------------------------------------------------------------------
;   OSR holds the complement of the bits to send (LSB first); per bit: the first half level = OSR[0] (OUTB vp1,
;   a direct write that also shifts OSR), the second half = its complement (SETV, chosen by a branch on a copy
;   taken before the shift: no shift or bit test exists except the OSR trick, LIMITS L4).
;   Word 1 = 0x2A: complement of the preamble 10101011. Word 2 = data | (NOT parity) << 8 (9 bits): the reply
;   byte is NOT data, so its complement is the received byte itself, and the reply's even parity equals the
;   received parity (8 inverted bits keep the parity).
;
; ---- Assembler rules kept (the judge treats assembler warnings as errors, PROFILE §4) --------------------------
;   No INBC, no JMP in a WAIT's timeout slot (the slots are MOV X, X and LDI TR; the timeout is tested by
;   JMP TOUT after the slot), no write to vp1 in two consecutive instructions.

.define RX_SKIP  290                ; DELAY after a mid-bit edge (cycles)
.define RX_WIN   205                ; window for the next mid-bit edge (cycles)
.define IDLE_2T  800                ; 2 T of idle low before arming (cycles)

.config SHIFT_CTL, 0x1000
.config T_CFG,     0x0000
.config NCO_PER_L, 0xC800           ; P = 200 cycles
.config NCO_PER_H, 0x0000
.config NCO_H_L,   0xE300           ; H = 995 cycles (0x03E300 / 256)
.config NCO_H_H,   0x0003
.config NCO_CTL,   0x0000
.config BE_CTL,    0x0000
.config VPIN_IN,   0x0001           ; vp0 <- ui_in[1]

.macro RXBIT                        ; wait for the next mid-bit edge; anchored; abandon the frame without one
        LDI  TR, #RX_SKIP
        DELAY                       ; skip a boundary edge (WAIT !ALWAYS, TR: the slot always runs)
        LDI  TR, #RX_WIN            ; DELAY's slot
        WAIT CHG vp0, TR, ANC       ; the mid-bit edge (met: the slot is skipped, TOUT = 0)
        MOV  X, X                   ; timeout slot: no effect
        JMP  TOUT, bad              ; no mid-bit edge in the window
.endm

.macro TXBITS                       ; send X bits whose complements are OSR[0], OSR[1], ...
b:      MOV  Y, OSR
        AND  Y, #1                  ; Y = first half level (complement of the bit)
        WAIT TICK                   ; bit start
        OUTB vp1                    ; first half; OSR >>= 1
        JMP  YZ, z
        WAIT TICK                   ; mid-bit
        SETV vp1=0                  ; bit 0: second half low
        JMP  n
z:      WAIT TICK                   ; mid-bit
        SETV vp1=1                  ; bit 1: second half high
n:      DJNZ X, b
.endm

        SETX vp1=0                  ; TX driven, low (no pad change: uo_out[6] was 0)
bad:    CTL  CLR_ISR                ; drop a partial frame
        WAIT !P0                    ; RX low
        LDI  TR, #IDLE_2T
        WAIT CHG vp0, TR            ; an edge within 2 T: not idle yet
        MOV  X, X                   ; timeout slot: no effect
        JMP  !TOUT, bad             ; edge seen: start the idle check again
armed:  WAIT EDGE vp0, RISE, ANC    ; preamble bit 1 (a 1): its mid-bit edge
        LDI  X, #7
pre:    RXBIT                       ; preamble bits 2..8
        INB  vp0
        DJNZ X, pre
        EXT  X, 7
        XOR  X, #0x6A               ; bits 2..8 = 0101011, LSB first
        JMP  !XZ, bad
        CTL  CLR_ISR
        LDI  Y, #0                  ; parity accumulator
        LDI  X, #8
dat:    RXBIT                       ; data bits 0..7 (frame bits 9..16)
        INB  vp0
        JMP  !P0, d0
        XOR  Y, #1
d0:     DJNZ X, dat
        RXBIT                       ; parity bit: this anchor starts the reply grid
        EXT  X, 8                   ; X = data byte
        JMP  P0, p1
        ADD  X, #256                ; parity bit 0: its complement 1 goes to bit 8 of TX word 2
        JMP  pc
p1:     XOR  Y, #1
pc:     JMP  !YZ, bad               ; odd parity: invalid (the RX line returns low by F_end)
        PUSH ISR                    ; report: [7:0] data, [15:8] 0
        MOV  TR, X                  ; TX word 2 kept in TR
        LDI  OSR, #0x2A             ; TX word 1: complement of the preamble
        LDI  X, #8
        TXBITS
        MOV  OSR, TR
        LDI  X, #9
        TXBITS
        WAIT TICK                   ; G + 17 T
        SETV vp1=0                  ; back to idle low
        JMP  armed

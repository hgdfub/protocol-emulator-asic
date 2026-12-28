; Count-only draft (W2 WP4 instruction-count table): not product firmware.
; C2 receive core: the USB low-speed device split into a receive core and a transmit core (isa.md §6.18.3).
; This core: OUT/SETUP data into its RX FIFO (marker, payload, engine status word), validity (the status
; word's CRC_OK), packet-ready report. The transmit core's own packets are masked by the RX_ACCEPT window
; alone (set after the store request, cleared after the next close; §6.18.3, no "TX busy" flag). Token
; decode, replies, halt (STALL), turnaround, flow-control decision and bus reset are on the transmit core
; (c2_usb_tx.s). No reserved rows. Feature map, cycle table, open questions and the critic dispositions:
; docs/plans/w2-count-drafts/usb.features.md.
; Updated to revision list E2 (2026-10-03): the "TX busy" (EV5) mask is dropped.
;
; HOST CONFIGURATION (this core; 50 MHz values, 40 MHz in [ ]):
;   no output select for this core's vpins (the transmit core drives the pads)
;   VPIN_IN           INSEL0 = 5 (uio_in[0] = D+), INSEL1 = 6 (uio_in[1] = D-): the same pads
;   BE_PINS           VP_A = vp0, VP_B = vp1, DIFF = 1, PKT_MODE = 1                  = 0x0034
;   BE_CTL            RX_EN | NRZI_EN, TX_EN = 0 (§6.18.3)                            = 0x0006
;   SHIFT_CTL         ISR THR 16, LSB first, AUTOPUSH, NOSTALL = 1                    = 0x1800
;   T_CFG             k_T = 2, T_SRC = 0                                              = 0x0002
;   NCO_PER 0x002155 [0x001AAB]; NCO_CTL CLKREC_ADV 7 [6] = 0x0070; PKT_CFG SE0_MIN 22 [18]; PKT_CTL 0
;   No .wrap. Start at address 0 (rx) before the transmit core.
;
; HOST PROTOCOL: OUT/SETUP data are popped from THIS core's RX FIFO: marker = token PID (0x00E1 OUT,
;   0x002D SETUP), payload words, status word (§6.13.5); EV0 = packet ready after the status word (host
;   clears). Discard back to the marker when status bit 14 (CRC_OK) = 0 or bit 12 (PID[2]) = 1. A marker
;   whose data packet never came is closed by a firmware status word 0x0000; after it the host discards
;   every word up to the next marker (late engine words of an EOP-lost data packet, §6.14.4). EV6 is a
;   core-to-core flag (see c2_usb_tx.s); the host never writes it. EV5 (IN ready) belongs to the transmit core.

.define TR_PKT     1200                ; 4800 cycles = 144 bit times [960]

.config VPIN_IN,   0x0065
.config BE_PINS,   0x0034
.config BE_CTL,    0x0006
.config SHIFT_CTL, 0x1800
.config T_CFG,     0x0002
.config NCO_PER_L, 0x2155
.config NCO_PER_H, 0x0000
.config NCO_CTL,   0x0070
.config PKT_CFG,   22
.config PKT_CTL,   0x0000

.macro DATACLASS other                 ; X <- 0 iff the last packet is of class data (PID[1:0] = 11):
        MOV  X, PIDREG                 ; exactly the packets for which the engine pushes a status word
        AND  X, #3                     ; (with ACC_L = 1, §6.13.5). A close in phase PID pushes none and
        XOR  X, #3                     ; leaves PIDREG[0] = 0 (PIDREG <- 0 at SYNC, shift from bit 7, §6.13.3)
        JMP  !XZ, other
.endm

rx:     LDI  X, #0
        CFGW PKT_CTL, X                ; RX_ACCEPT = 0: the window ends after every close (§6.18.3)
        EVTW EV6                       ; the transmit core accepted an OUT or SETUP token
        EVTC EV6
        PUSH PIDREG                    ; marker = token PID (closed on this core in the same cycle)
        LDI  X, #1
        CFGW PKT_CTL, X                ; RX_ACCEPT = 1
        LDI  TR, #TR_PKT
        CTL  CLR_PKT                   ; the token's PKT_EOP
        WAIT PKTEOP, TR                ; the data packet closes (no anchor: this core never replies)
        JMP  rorph                     ; slot: no data packet
        DATACLASS rorph                ; another packet instead of the data packet (the transmit core
                                       ; replies only after a close, so its own packets fall outside)
        EVTS EV0                       ; packet ready: payload words and status word are in the FIFO
        JMP  rx

rorph:  LDI  X, #0
        PUSH X                         ; status word 0x0000 (CRC_OK = 0): host discards back to the marker
        EVTS EV0
        JMP  rx                        ; RX_ACCEPT is cleared there

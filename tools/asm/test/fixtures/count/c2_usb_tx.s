; Count-only draft (W2 WP4 instruction-count table): not product firmware.
; C2 transmit core: the USB low-speed device split into a receive core and a transmit core (isa.md §6.18.3).
; This core: token decode, every reply (DATA, ACK, NAK, STALL), the turnaround anchor on its own PKTEOP, IN
; data from its TX FIFO, handshake wait, bus reset. Its partner is c2_usb_rx.s (OUT/SETUP data into the
; receive core's RX FIFO, status words, packet-ready report). Serves endpoint 0 only. No reserved rows.
; Feature map, cycle table, open questions and the critic dispositions:
; docs/plans/w2-count-drafts/usb.features.md.
; Updated to revision list E2 (2026-10-03): EV5 = IN ready, "TX busy" dropped, SETUP flush.
;
; HOST CONFIGURATION (this core; 50 MHz values, 40 MHz in [ ]):
;   chip OSEL_UIO_A   uio[0] <- vp0 (D+), uio[1] <- vp1 (D-) of THIS core; push-pull (VPIN_OD = 0)
;   VPIN_IN           INSEL0 = 5 (uio_in[0] = D+), INSEL1 = 6 (uio_in[1] = D-)
;   BE_PINS           VP_A = vp0, VP_B = vp1, DIFF = 1, PKT_MODE = 1                  = 0x0034
;   BE_CTL            TX_EN | RX_EN | NRZI_EN                                         = 0x0007
;   SHIFT_CTL         OSR/ISR THR 16, LSB first, AUTOPULL, AUTOPUSH, NOSTALL = 1      = 0x1C00
;   T_CFG             k_T = 2 (T unit = 4 cycles), T_SRC = 0                          = 0x0002
;   NCO_PER 0x002155 [0x001AAB]; NCO_H 0x005FFF [0x004C01]; NCO_CTL CLKREC_ADV 7 [6] = 0x0070
;   PKT_CFG           SE0_MIN 22 [18]; PKT_CTL 0 (this core never stores data: RX_ACCEPT stays 0)
;   Y                 device address (write-register OP). Firmware never writes Y.
;   No .wrap. Start at address 0 (rstend). Start the receive core first (it must reach its EVTW).
;
; HOST PROTOCOL: as c1_usb_one.s, with IN data pushed into THIS core's TX FIFO and OUT/SETUP data popped
;   from the RECEIVE core's RX FIFO. Driver flags (§6.14.4): EV0 packet ready (receive core sets, host
;   clears), EV1 IN acknowledged, EV2 IN failed, EV3 bus reset (this core sets, host clears), EV4 host
;   ready for OUT data (host sets), EV5 IN ready (host sets after the last word of an IN packet; this core
;   clears it when it pulls the header, on a SETUP token and at the end of a bus reset), EV7 endpoint 0
;   halted (host sets; this core clears it on a SETUP token). Core-to-core flag, the host never writes it:
;   EV6 store request (this core sets after accepting an OUT or SETUP token; the receive core clears it).

.define PID_IN     0x69                ; USB 2.0 Table 8-1, §6.16
.define PID_OUT    0xE1
.define PID_SETUP  0x2D
.define PID_ACK    0xD2
.define PID_NAK    0x5A
.define PID_STALL  0x1E
.define TR_RESET   32                  ; 128 cycles = 2.56 us [25 = 100]
.define TR_PKT     1200                ; 4800 cycles = 144 bit times [960]
.define TR_HSK     334                 ; 1336 cycles = 40.08 bit times, handshake close (§6.14.3) [267]

.config VPIN_IN,   0x0065
.config BE_PINS,   0x0034
.config BE_CTL,    0x0007
.config SHIFT_CTL, 0x1C00
.config T_CFG,     0x0002
.config NCO_PER_L, 0x2155
.config NCO_PER_H, 0x0000
.config NCO_H_L,   0x5FFF
.config NCO_H_H,   0x0000
.config NCO_CTL,   0x0070
.config PKT_CFG,   22
.config PKT_CTL,   0x0000

.macro PKTWAIT tmo                     ; next packet close, anchored; slot runs on timeout
        LDI  TR, #TR_PKT
        CTL  CLR_PKT
        WAIT PKTEOP, TR, ANC
        JMP  tmo
.endm

.macro DATA01 other                    ; X <- 0 iff the last PID is DATA0 or DATA1 (PID[2:0] = 011);
        MOV  X, PIDREG                 ; DATA2 and MDATA (PID[2:0] = 111) are undefined at low speed
        AND  X, #7                     ; and get no handshake (§6.13.3)
        XOR  X, #3
        JMP  !XZ, other
.endm

; ---- idle loop: keep-alive and bus reset (§6.13.9) ----------------------------------------------
rstend: EVTC EV5                       ; start, and end of a reset's flush: no IN packet queued
idle:   LDI  TR, #TR_RESET
wj:     WAIT !J
        JMP  !SE0, pkt
        WAIT !SE0, TR
        JMP  busrst                    ; slot: bus reset
        JMP  wj                        ; keep-alive: ignored

busrst: EVTS EV3
        WAIT !SE0
flush:  WAIT TXNE, POLL
        JMP  rstend                    ; slot: TX FIFO empty -> clear EV5 (the flush pulled the header)
        PULL X
        JMP  flush

; ---- one packet: token decode --------------------------------------------------------------------
pkt:    PKTWAIT idle
tok:    JMP  !CRCOK, idle
        EXT  X, 11
        JMP  XNEY, idle
        MOV  X, PIDREG
        XOR  X, #PID_IN
        JMP  XZ, in
        XOR  X, #(PID_IN ^ PID_OUT)
        JMP  XZ, out
        XOR  X, #(PID_OUT ^ PID_SETUP)
        JMP  !XZ, idle

        EVTC EV7                       ; SETUP: endpoint 0 no longer halted (USB 2.0 §8.5.3)
sflush: WAIT TXNE, POLL                ; SETUP aborts the previous control transfer: drop stale IN data
        JMP  sdone                     ; slot: TX FIFO empty
        PULL X
        JMP  sflush
sdone:  EVTC EV5                       ; no IN packet queued (after the flush; before the store request)
acc:    EVTS EV6                       ; receive core: marker, RX_ACCEPT, store and report the data packet
        PKTWAIT idle                   ; the data packet, on this core's own receiver
        DATA01 tok                     ; not DATA0/DATA1: decode it (a token), or drop it (via tok)
        JMP  !CRCOK, idle              ; invalid data: no handshake
ack:    LDI  OSR, #PID_ACK
        JMP  hsend

out:    JMP  EV7, onak                 ; halted: valid data gets STALL
        JMP  EV0, onak                 ; previous packet not yet collected by the host
        JMP  !EV4, onak                ; host not ready
        JMP  acc

onak:   PKTWAIT idle
        DATA01 tok
        JMP  !CRCOK, idle
        JMP  EV7, stall                ; halted: STALL (precedes NAK, USB 2.0 Table 8-6)
nak:    LDI  OSR, #PID_NAK

hsend:  CTL  PKT_TX_START
        LDI  X, #8
hs:     OUTB vp0
        WAIT TICK
        DJNZ X, hs
        CTL  PKT_TX_END
        CTL  CLR_OSR
        WAIT TICK                      ; completion
        JMP  idle

stall:  LDI  OSR, #PID_STALL
        JMP  hsend

in:     JMP  EV7, stall                ; halted: STALL whatever EV5 says (USB 2.0 Table 8-4)
        JMP  !EV5, nak                 ; no complete IN packet queued -> NAK (EV5, not TXNE: §6.14.3)
        PULL X                         ; bit count 8 + 8n
        EVTC EV5                       ; header pulled: the packet is taken
        CTL  PKT_TX_START
dtx:    OUTB vp0
        WAIT TICK
        DJNZ X, dtx
        CTL  PKT_TX_END
        CTL  CLR_OSR
        WAIT TICK                      ; completion
        LDI  TR, #TR_HSK
        WAIT PKTEOP, TR, ANC           ; host handshake
        JMP  infail
        JMP  !CRCOK, infail
        MOV  X, PIDREG
        XOR  X, #PID_ACK
        JMP  !XZ, infail
        EVTS EV1                       ; acknowledged
        JMP  idle
infail: EVTS EV2                       ; failed
        JMP  tok

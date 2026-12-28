; fw/usb/usb_device.s - low-speed USB device on one core, packet mode (W3-U U2).
; Origin: a verbatim copy of the W2 count-only draft tools/asm/test/fixtures/count/c1_usb_one.s (sha256
; 339890a9..., 106 words in the 10-03 count table), taken 2026-11-14. Run on the reference model 2026-11-14 with
; the USB case matrix (harness test/usb_model/, receipts docs/plans/w3-usb-model-tdd/): every case green at 50 and
; 40 MHz and host rates -1.5 %, 0, +1.5 % with no instruction changed from the draft (only these header lines).
; At 40 MHz the harness assembles it with the [ ] values below (test/usb_model/cases.py CLOCK_VALUES).
; Changes from here on are made test first against the reference model.
; Feature map and open questions of the draft: docs/plans/w2-count-drafts/usb.features.md.
;
; Count-only draft (W2 WP4 instruction-count table): not product firmware.
; C1: USB low-speed device on ONE core in packet mode (isa.md §6.13-§6.14). Serves endpoint 0 only (SETUP,
; OUT, IN; see the endpoint-scope note in docs/plans/w2-count-drafts/usb.features.md). Written straight,
; without the reserved rows (no CALL/RET, no DJNZ.Y, no WAIT.rsvTR2). Feature map, cycle table, open
; questions and the critic dispositions: docs/plans/w2-count-drafts/usb.features.md.
; Updated to revision list E2 (2026-10-03): EV5 = IN ready, SETUP flush, event flags of isa.md §6.14.4.
;
; HOST CONFIGURATION (before start; 50 MHz values, 40 MHz in [ ]):
;   chip OSEL_UIO_A   uio[0] <- vp0 (D+), uio[1] <- vp1 (D-) of this core; push-pull (VPIN_OD = 0)
;   VPIN_IN           INSEL0 = 5 (uio_in[0] = D+), INSEL1 = 6 (uio_in[1] = D-)
;   BE_PINS           VP_A = vp0 (D+), VP_B = vp1 (D-), DIFF = 1, PKT_MODE = 1        = 0x0034
;   BE_CTL            TX_EN | RX_EN | NRZI_EN                                         = 0x0007
;   SHIFT_CTL         OSR/ISR THR 16, LSB first, AUTOPULL, AUTOPUSH, NOSTALL = 1      = 0x1C00
;   T_CFG             k_T = 2 (T unit = 4 cycles), T_SRC = 0 (clock units; SE0 slots deliver no
;                     tick, so tick units cannot time a bus reset)                    = 0x0002
;   NCO_PER 0x002155 [0x001AAB]; NCO_H 0x005FFF [0x004C01] (§6.14.2); NCO_CTL CLKREC_ADV 1 (both clocks) = 0x0010
;                     (was 7 [6] = 0x0070 [0x0060]; changed 2026-11-15 by the owner's A2 approval, decision C1,
;                     docs/plans/2026-11-15-a2-decisions.md; evidence docs/plans/2026-11-15-g1-usb-u4-receipt.md §8)
;   PKT_CFG           SE0_MIN 22 [18]
;   PKT_CTL           0 (RX_ACCEPT off; firmware owns it from then on; per-core reset keeps configuration)
;   Y                 device address (write-register OP; 0 after a bus reset). Firmware never writes Y.
;   No .wrap. Start at address 0 (rstend). TR_* below are 50 MHz values; use the [ ] values at 40 MHz.
;
; HOST PROTOCOL (event flags: the driver convention of §6.14.4)
;   IN data: before the IN token, push one packet: {bit count 8 + 8n}, {byte0 << 8 | PID}, {byte2 << 8 |
;     byte1}, ... (§6.14.3; PID = DATA0 0xC3 or DATA1 0x4B, chosen by the host; n <= 8), then set EV5
;     (IN ready). Firmware tests EV5, not TXNE, so a partly pushed packet is never started; it clears EV5
;     when it pulls the bit-count word. One IN packet queued at a time.
;     EV1 = acknowledged (host ACK seen). EV2 = failed (no handshake within TR_HSK, a corrupt handshake,
;     or a non-ACK packet): the host re-pushes the same PID and payload and sets EV5 again. UNDERRUN
;     (host-readable) means the packet was aborted for lack of words (§6.12.4).
;   OUT/SETUP data: RX FIFO receives marker = token PID (0x00E1 OUT, 0x002D SETUP), payload words, then the
;     engine's status word (§6.13.5). EV0 = packet ready, set after the status word. The host clears EV0 and
;     pops up to and including the status word. Discard back to the marker when status bit 14 (CRC_OK) = 0 or
;     bit 12 (PID[2]) = 1 (DATA2/MDATA, undefined at low speed): that packet got no handshake. A marker whose
;     data packet never came is closed by a firmware status word 0x0000 (CRC_OK = 0). After a firmware 0x0000
;     the host discards every word up to the next marker: a data packet whose EOP was lost may still deliver
;     late engine words (§6.13.5, §6.14.4; a rare, known limitation). EV4 = host ready for OUT data: set only
;     while the RX FIFO has room for marker + 4 + status = 6 words, cleared no later than EV0 (one WEVT may
;     clear both; J-d2). OUT data is NAKed while EV4 = 0 or EV0 = 1. SETUP is always accepted and ACKed; the
;     host keeps the FIFO drained between control transfers (§6.14.3; OVERRUN reports a drop). A SETUP aborts
;     the previous control transfer (USB 2.0): the firmware flushes the TX FIFO and clears EV5 and EV7 before
;     it pushes the marker; the host pushes IN data for the new transfer only after reading the marker. An
;     old-transfer IN push in flight can leave words (and EV5) after the flush; the host then sets EV7 (data
;     stage STALL, PC retry, next SETUP flushes; J-d4). This races too (K4, §6.14.3): EV7 follows the marker
;     read, so an earlier data-stage IN still sends the stale words (known limitation; W3: a transfer tag).
;   EV7 = endpoint 0 halted (protocol stall), set by the host for the data or status stage of a request it
;     does not support (IN and valid OUT data get STALL, USB 2.0 Tables 8-4, 8-6); firmware clears it on SETUP.
;   EV3 = bus reset seen: host writes Y = 0, clears EV7, resets its endpoint state (toggles), clears EV3.
;     Firmware drops stale IN data from the TX FIFO and clears EV5 when the reset SE0 ends; the host
;     pushes IN data again only after the first SETUP that follows the reset.
;   The host clears EV0-EV3 and owns EV4; firmware sets EV0-EV3. EV5 is set by the host and cleared by
;   the firmware; EV7 is set by the host and cleared by both. EV6 is not used (split cores only).

.define PID_IN     0x69                ; USB 2.0 Table 8-1, §6.16
.define PID_OUT    0xE1
.define PID_SETUP  0x2D
.define PID_ACK    0xD2
.define PID_NAK    0x5A
.define PID_STALL  0x1E
.define TR_RESET   32                  ; 128 cycles = 2.56 us: bus-reset SE0 threshold (§6.13.9) [25 = 100]
.define TR_PKT     1200                ; 4800 cycles = 144 bit times: longest packet + turnaround [960]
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
.config NCO_CTL,   0x0010
.config PKT_CFG,   22
.config PKT_CTL,   0x0000

.macro PKTWAIT tmo                     ; next packet close, anchored; slot runs on timeout
        LDI  TR, #TR_PKT
        CTL  CLR_PKT                   ; stale flags of the previous close (this packet cannot have closed)
        WAIT PKTEOP, TR, ANC           ; met in d = close + 1; anchors the turnaround (§6.14.2)
        JMP  tmo                       ; timeout slot
.endm

.macro DATACLASS other                 ; X <- 0 iff the last packet is of class data (PID[1:0] = 11):
        MOV  X, PIDREG                 ; exactly the packets for which the engine pushes a status word
        AND  X, #3                     ; (with ACC_L = 1, §6.13.5). A close in phase PID pushes none and
        XOR  X, #3                     ; leaves PIDREG[0] = 0 (PIDREG <- 0 at SYNC, shift from bit 7, §6.13.3)
        JMP  !XZ, other
.endm

.macro DATA01 other                    ; X <- 0 iff the last PID is DATA0 or DATA1 (PID[2:0] = 011);
        MOV  X, PIDREG                 ; DATA2 0x87 and MDATA 0x0F (PID[2:0] = 111) are undefined at low
        AND  X, #7                     ; speed and get no handshake (§6.13.3)
        XOR  X, #3
        JMP  !XZ, other
.endm

; ---- idle loop: keep-alive and bus reset (§6.13.9) ----------------------------------------------
rstend: EVTC EV5                       ; start, and end of a reset's flush: no IN packet queued
idle:   LDI  TR, #TR_RESET
wj:     WAIT !J                        ; line leaves idle J: K (packet) or SE0
        JMP  !SE0, pkt                 ; K: a packet starts
        WAIT !SE0, TR                  ; met: SE0 ended in time (keep-alive EOP, glitch)
        JMP  busrst                    ; slot: SE0 lasted TR_RESET -> bus reset
        JMP  wj                        ; keep-alive: ignored (it sets BARE_EOP only)

busrst: EVTS EV3                       ; report the bus reset
        WAIT !SE0                      ; the reset lasts >= 10 ms
flush:  WAIT TXNE, POLL                ; drop IN data queued before the reset
        JMP  rstend                    ; slot: TX FIFO empty -> clear EV5 (the flush pulled the header)
        PULL X
        JMP  flush

; ---- one packet: token decode --------------------------------------------------------------------
pkt:    PKTWAIT idle
tok:    JMP  !CRCOK, idle              ; any invalid packet: never answered
        EXT  X, 11                     ; token payload: ENDP:ADDR
        JMP  XNEY, idle                ; not (ADDR = Y, ENDP = 0), or not a token for us
        MOV  X, PIDREG
        XOR  X, #PID_IN
        JMP  XZ, in
        XOR  X, #(PID_IN ^ PID_OUT)
        JMP  XZ, out
        XOR  X, #(PID_OUT ^ PID_SETUP)
        JMP  !XZ, idle                 ; SOF, DATA, handshakes, undefined PIDs: no reply

; ---- SETUP: always accepted; ends a protocol stall, aborts the previous control transfer (§6.14.3) ----
        EVTC EV7                       ; endpoint 0 no longer halted (USB 2.0 §8.5.3)
sflush: WAIT TXNE, POLL                ; drop stale IN data of an abandoned control transfer
        JMP  sdone                     ; slot: TX FIFO empty
        PULL X
        JMP  sflush
sdone:  EVTC EV5                       ; no IN packet queued (after the flush; before the marker push)

; ---- OUT accepted, or SETUP: store the data packet ---------------------------------------------------
acc:    PUSH PIDREG                    ; marker word = token PID
        LDI  X, #1
        CFGW PKT_CTL, X                ; RX_ACCEPT = 1 (>= 600 cycles before the data PID completes)
        PKTWAIT aorph                  ; the data packet
        LDI  X, #0
        CFGW PKT_CTL, X                ; RX_ACCEPT = 0 (ACC_L of this packet is already latched)
        DATACLASS aorph                ; not a data packet: the token got no data
        EVTS EV0                       ; packet ready: the engine pushed the status word at the close
        JMP  !CRCOK, idle              ; invalid data: no handshake
        MOV  X, PIDREG
        AND  X, #4                     ; PID[2] = 1: DATA2 or MDATA, undefined at low speed
        JMP  !XZ, idle                 ; no handshake (the host discards it by status bit 12)
ack:    LDI  OSR, #PID_ACK
        JMP  hsend

aorph:  LDI  X, #0
        CFGW PKT_CTL, X                ; RX_ACCEPT = 0 (timeout path: still 1)
        PUSH X                         ; status word 0x0000, CRC_OK = 0: host discards back to the marker
        EVTS EV0
        JMP  tok                       ; decode the packet that came instead, if any

; ---- OUT: halt and flow control ----------------------------------------------------------------------
out:    JMP  EV7, onak                 ; endpoint halted: valid data gets STALL
        JMP  EV0, onak                 ; previous packet not yet collected by the host
        JMP  !EV4, onak                ; host not ready for OUT data
        JMP  acc

; ---- OUT not accepted: nothing stored; STALL or NAK valid data ----------------------------------------
onak:   PKTWAIT idle
        DATA01 tok                     ; not DATA0/DATA1: decode it (a token), or drop it (via tok)
        JMP  !CRCOK, idle              ; invalid data: no handshake
        JMP  EV7, stall                ; halted: STALL (precedes NAK, USB 2.0 Table 8-6)
nak:    LDI  OSR, #PID_NAK

; ---- handshake reply (ACK, NAK or STALL in OSR) -------------------------------------------------------
hsend:  CTL  PKT_TX_START              ; SYNC from the first tick after the anchor
        LDI  X, #8
hs:     OUTB vp0                       ; PID bit -> TXHOLD
        WAIT TICK                      ; released by the tick that emits it
        DJNZ X, hs
        CTL  PKT_TX_END                ; handshake class: no CRC; EOP, release
        CTL  CLR_OSR                   ; drop the 8 unused OSR bits
        WAIT TICK                      ; completion
        JMP  idle

stall:  LDI  OSR, #PID_STALL
        JMP  hsend

; ---- IN: STALL, DATAx from the TX FIFO, or NAK ----------------------------------------------------------
in:     JMP  EV7, stall                ; halted: STALL whatever EV5 says (USB 2.0 Table 8-4)
        JMP  !EV5, nak                 ; no complete IN packet queued -> NAK (EV5, not TXNE: §6.14.3)
        PULL X                         ; bit count 8 + 8n
        EVTC EV5                       ; header pulled: the packet is taken
        CTL  PKT_TX_START
dtx:    OUTB vp0                       ; autopull {byte, PID}, {byte, byte}, ... (NOSTALL: never stalls)
        WAIT TICK
        DJNZ X, dtx
        CTL  PKT_TX_END                ; data class: engine appends CRC16, EOP, release
        CTL  CLR_OSR                   ; even n leaves 8 unused bits
        WAIT TICK                      ; completion: packet on the line
        LDI  TR, #TR_HSK
        WAIT PKTEOP, TR, ANC           ; host handshake (anchored: it may be a new token instead)
        JMP  infail                    ; slot: no handshake in time
        JMP  !CRCOK, infail            ; corrupt handshake
        MOV  X, PIDREG
        XOR  X, #PID_ACK
        JMP  !XZ, infail               ; not an ACK
        EVTS EV1                       ; acknowledged
        JMP  idle
infail: EVTS EV2                       ; failed: host re-pushes the same PID and payload
        JMP  tok                       ; a valid token here gets its normal reply

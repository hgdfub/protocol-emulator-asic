; W9-PROBE draft (role 丙, 2026-12-17): I2S transmitter (bus master), stereo, 16-bit samples, Philips format.
; Probe program, not product firmware; run by ../run_probe.py.
;
; Pins (core0): vp0 = BCLK -> uio[0], vp1 = WS (LRCLK) -> uio[1], vp2 = SD -> uio[2]; push-pull.
;   OSEL_UIO_A = 0x0321 (uio[0] = vp0, uio[1] = vp1, uio[2] = vp2).
; Format: WS = 0 left, 1 right; WS changes one BCLK before the MSB (with the previous word's LSB); SD changes on
; the falling BCLK edge and is sampled by the receiver on the rising edge; MSB first; 16 BCLK per channel.
; TX FIFO: one 16-bit sample per word, left then right, alternating.
; Host configuration: NCO_PER = 256 * P, P = f_clk / (2 * f_BCLK) = half BCLK period in cycles, P >= 4.
;   48 kHz at 40 MHz: f_BCLK = 1.536 MHz, P = 13.02, NCO_PER = 0x000D05.
; Underrun: NOSTALL, explicit PULL at the word boundary: an empty FIFO gives a zero sample in the right slot
; (OSR is all zeros after 16 shifts) and sets UNDERRUN; AUTOPULL is off so a late word is never sent shifted.
; No MCLK (see LIMITS.md).

.config SHIFT_CTL, 0x1100           ; OSR_THR 16, MSB first, AUTOPULL 0, NOSTALL 1, TX_IDLE 0
.config NCO_PER_L, 0x0D05           ; default 48 kHz at 40 MHz
.config NCO_H_L,   0x0100

        SETX vp0=0, vp1=1, vp2=0    ; BCLK low, WS right, SD 0 (W11-FW-B: BCLK starts low, see the next lines)
        ANCHOR
        WAIT TICK
        WAIT TICK                   ; BCLK low for a half period: the drive-on is no clock edge and WS is set up
        SETV vp0=1                  ; first rising edge: the receiver latches WS = 1 (right), no WS change yet
        WAIT TICK
        SETV vp0=0, vp1=0           ; dummy LSB slot: BCLK falls, WS -> left before the first left MSB
        PULL OSR                    ; first left sample
        WAIT TICK
        SETV vp0=1
        .wrap_target
        LDI  X, #15
lb:     WAIT TICK
        OUTB vp2, ss vp0.OUT=0      ; BCLK falls, SD = left bit 15 .. 1
        WAIT TICK
        SETV vp0=1                  ; BCLK rises: the receiver samples SD
        DJNZ X, lb
        WAIT TICK
        OUTB vp2, ss vp0.OUT=0      ; left LSB
        SETV vp1=1                  ; WS -> right, 1 cycle after the BCLK fall
        PULL OSR                    ; right sample (zero on underrun)
        WAIT TICK
        SETV vp0=1
        LDI  X, #15
rb:     WAIT TICK
        OUTB vp2, ss vp0.OUT=0      ; right bit 15 .. 1
        WAIT TICK
        SETV vp0=1
        DJNZ X, rb
        WAIT TICK
        OUTB vp2, ss vp0.OUT=0      ; right LSB
        SETV vp1=0                  ; WS -> left
        PULL OSR                    ; next left sample
        WAIT TICK
        SETV vp0=1
        .wrap

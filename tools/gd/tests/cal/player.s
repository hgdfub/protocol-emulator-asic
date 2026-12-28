; tools/gd/tests/cal/player.s - CALIBRATION FIXTURE, NOT A PROTOCOL (W9-GD Q4; docs/plans/w9/gd/DRAFT.md §3.5 item 2).
; Not product firmware and not an implementation of any protocol: a red case for the G-D autonomy check.
;
; Dumb level player. It never reads an input: on every NCO tick it writes the next four levels of the TX FIFO
; stream to vp0..vp3 (one bit each). The host computes every level in advance (from the reference slave's
; recording, tools/gd/tests/cal/cal_prep.py) and streams the words; whatever the peer does, the pins do the same.
; The autonomy check must find no reaction (A2), and at 2 levels per bit of a 1 Mbit/s line also the link load (A6).
;
; Pins: vp0, vp1 open-drain (on uio[2], uio[3] through chip OSEL_UIO_A = 0x2100, the I2C pads of i2ccases.py);
; vp2, vp3 are on no pad.
; Host configuration: SHIFT_CTL 0x0400 (OSR_THR 16, OSR LSB first, AUTOPULL 1, AUTOPUSH 0, NOSTALL 0: an empty TX
; FIFO stalls the player), VPIN_OD 0x3, VPIN_IN 0x0087 (no input instruction uses it), T_CFG 0, NCO_PER = 256 P
; (a tick every P cycles), NCO_H = 0x000100 (no anchor is used), NCO_CTL 0 (all written by cal_prep.py).
; TX FIFO words: four ticks per word, tick 0 in bits 3:0; bit i of a tick's nibble is vpin i.

.config SHIFT_CTL, 0x0400
.config VPIN_OD, 0x3
.config VPIN_IN, 0x0087

        SETX vp0=1, vp1=1           ; both lines released, OE on (open drain: out 0 pulls, out 1 releases)
        .wrap_target
        WAIT TICK
        OUTB vp0                    ; autopull every fourth tick (OSR_CNT 0)
        OUTB vp1
        OUTB vp2
        OUTB vp3
        .wrap

; tools/gd/tests/cal/relay.s - CALIBRATION FIXTURE, NOT A PROTOCOL (W9-GD Q4; docs/plans/w9/gd/DRAFT.md §3.5 item 3).
; Not product firmware and not an implementation of any protocol: a red case for the G-D autonomy check.
;
; Host relay. On every NCO tick it samples vp0..vp3 into the RX FIFO stream and writes the next four levels of the
; TX FIFO stream to vp0..vp3. Every decision is the host's: the host reads the samples, works out the response and
; sends it back as levels (tools/gd/tests/cal/cal_tests.py). The autonomy check must find the host in the loop (A4).
;
; Pins: vp0, vp1 open-drain (on uio[2], uio[3] through chip OSEL_UIO_A = 0x2100); VPIN_IN INSEL0 = 7 (uio_in[2]),
; INSEL1 = 8 (uio_in[3]); vp2, vp3 are on no pad.
; Host configuration: SHIFT_CTL 0x0C00 (OSR_THR 16, ISR_THR 16, both LSB first, AUTOPULL 1, AUTOPUSH 1, NOSTALL 0),
; VPIN_OD 0x3, VPIN_IN 0x0087, T_CFG 0, NCO_PER = 256 P, NCO_H = 0x000100, NCO_CTL 0 (written by cal_prep.py).
; RX FIFO words: four ticks per word, tick 0 in bits 3:0, bit i = vpin i as sampled. TX FIFO words: as player.s.

.config SHIFT_CTL, 0x0C00
.config VPIN_OD, 0x3
.config VPIN_IN, 0x0087

        SETX vp0=1, vp1=1           ; both lines released, OE on
        .wrap_target
        WAIT TICK
        INB vp0                     ; samples: autopush every fourth tick (16 inserts)
        INB vp1
        INB vp2
        INB vp3
        OUTB vp0                    ; levels: autopull every fourth tick
        OUTB vp1
        OUTB vp2
        OUTB vp3
        .wrap

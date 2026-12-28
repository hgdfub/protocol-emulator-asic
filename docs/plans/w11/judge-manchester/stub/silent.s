; docs/plans/w11/judge-manchester/stub/silent.s - CALIBRATION STUB OF THE MANCHESTER JUDGE (W11-J, role 辰), NOT A
; PROTOCOL FIRMWARE. It never reads RX and never writes a vpin: the TX pad (uo_out[6], OSEL_UO_C = vpin 0 of core 0,
; whose out latch stays 0 from reset) stays idle low and nothing reaches the RX FIFO. Every row of lists/stub.txt has
; a valid frame, so every row must be red by the judge's reply column ("no reply"; PROFILE.md r1 §5).
loop:   NOP
        JMP  loop

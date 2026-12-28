; RED STUB for the W11-J SSI G-D bench (docs/plans/w11/judge-ssi/PROFILE.md §4): an SSI "encoder" that never
; answers. It drives DATA (vp0, push-pull, on uo_out[4] through chip OSEL_UO_B = 0x0020) to the idle level high and
; spins; it never reads CLOCK and never pulls the TX FIFO. Every row must be red in column ssi (no low after the LSB,
; no tm; and the position bits wrong for every position but 0xFFFFFF).
        SETX vp0=1                  ; DATA high (idle level) and OE on
hold:   JMP  hold                   ; never answer

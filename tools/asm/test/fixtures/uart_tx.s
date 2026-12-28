; Count-only fixture (W2 plan WP4): not product firmware.
; isa.md draft §4.22 "UART transmit, 8N1, one character per TX FIFO word in [7:0]" - 10 words.
; Each instruction line ends with the address and hex listed in the draft (the tests read them back).
            .wrap_target
top:        PULL OSR              ; 00 C600 block until the host supplies a character
            ANCHOR                ; 01 4510 WAIT ALWAYS,ANC: phase reference, clears a stale tick
            SETV vp0=0            ; 02 C810 start bit
            LDI  X,#8             ; 03 8008
bit:        WAIT TICK             ; 04 4000
            OUTB vp0              ; 05 C400 direct pin
            DJNZ X,bit            ; 06 C004
            WAIT TICK             ; 07 4000
            SETV vp0=1            ; 08 C811 stop bit
            WAIT TICK             ; 09 4000
            .wrap                 ; back to top in 0 cycles

; Count-only fixture (W2 plan WP4): not product firmware.
; The §4.22 UART transmit program rewritten with macros (one nested), aliases, a .define and a .config
; record, for the count-table calibration of isa.md §5.10.8: known size 10 words, and the same 10 words
; as uart_tx.s.
.define NBITS 8
.config SHIFT_CTL, 0x0008           ; host precondition: OSR_THR = 8, LSB first, AUTOPULL = 0, NOSTALL = 0
.macro TXBIT pin                    ; wait for the tick, then shift one data bit out
        WAIT TICK
        OUTB pin
.endm
.macro TICKSET pin, level           ; wait for the tick, then drive the pin
        WAIT TICK
        SETV pin=level
.endm
.macro STOPBIT pin                  ; stop bit: nested macro plus one word
        TICKSET pin, 1
        WAIT TICK
.endm
            .wrap_target
top:        PULL OSR
            ANCHOR
            SETV vp0=0
            LDI  X,#NBITS
bit:        TXBIT vp0
            DJNZ X,bit
            STOPBIT vp0
            .wrap

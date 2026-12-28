; Count-only fixture (W2 plan WP4): not product firmware.
; isa.md draft §4.22 "I2C master, read one byte and send ACK or NACK" - 12 words.
; Each instruction line ends with the address and hex listed in the draft (the tests read them back).
.define err 0x70                    ; external label of the draft (counts 0 words)
rd:     LDI  OSR,#0x1FE             ; 00 99FE 8 release bits + ACK
        JMP  !YZ,go                 ; 01 2703 more bytes follow: ACK
        LDI  OSR,#0x1FF             ; 02 99FF last byte: NACK
go:     LDI  X,#9                   ; 03 8009
bit:    OUTB vp1                    ; 04 C420 SDA (1 = release)
        WAIT TICK                   ; 05 4000 end of tLOW
        SETV vp0=1                  ; 06 C811 release SCL
        WAIT P0,TR,ANC              ; 07 4930 SCL seen high: anchor
        JMP  err                    ; 08 0570 timeout slot: clock-stretch timeout
        WAIT TICK                   ; 09 4000 end of tHIGH
        INB  vp1, ss vp0.OUT=0      ; 0A C530 sample SDA (edge c-1); SCL low (edge c+1)
        DJNZ X,bit                  ; 0B C004 the 9th INB autopushes

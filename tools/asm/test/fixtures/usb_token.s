; Count-only fixture (W2 plan WP4): not product firmware.
; isa.md draft §4.22 "USB low-speed token: PID, address and endpoint check" - 17 words.
; Each instruction line ends with the address and hex listed in the draft (the tests read them back).
.define nak   0x71                  ; external labels of the draft (count 0 words)
.define in1   0x72
.define out   0x74
.define setup 0x76
rx:     CTL  CLR_PKT                ; 00 D110
        WAIT PKTEOP                 ; 01 5300 a lone BAREEOP never satisfies it
        JMP  !CRCOK,rx              ; 02 3100 CRC5 or PID check failed
        MOV  X,PIDREG               ; 03 CF05
        XOR  X,#0x069               ; 04 B869 X = PID ^ IN
        JMP  !XZ,notin              ; 05 260C
        EXT  X,11                   ; 06 CE0A ENDP:ADDR
        XOR  X,#0x080               ; 07 B880 X == Y iff ENDP = 1 and ADDR = Y
        JMP  XNEY,rx                ; 08 0800 other address or endpoint
        WAIT TXNE,POLL              ; 09 4140 IN data preloaded?
        JMP  nak                    ; 0A 0571 timeout slot: TX FIFO empty -> NAK
        JMP  in1                    ; 0B 0572 send DATAx
notin:  XOR  X,#0x088               ; 0C B888 X = PID ^ OUT
        JMP  XZ,out                 ; 0D 0674
        XOR  X,#0x0CC               ; 0E B8CC X = PID ^ SETUP
        JMP  XZ,setup               ; 0F 0676
        JMP  rx                     ; 10 0500 SOF, DATA, handshakes: ignore

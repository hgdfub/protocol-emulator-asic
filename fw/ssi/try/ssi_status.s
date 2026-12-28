; fw/ssi/try/ssi_status.s: an example of a changed protocol. It is ../ssi_encoder.s with one status bit added.
;
; A read has 26 clocks in place of 25. After the 24 position bits comes the status bit: 1 means that this read repeats an
; old position, because the host had queued no new one; 0 means a fresh position. The chip's RTL is not touched.
; Pins, host configuration, FIFO words and the tm monoflop are those of ../ssi_encoder.s, whose header explains them.
;
; How it works: PULL from an empty FIFO keeps the old value and sets the flag UNDERRUN. After the last position bit has
; been read, the program puts that flag on DATA and clears it for the next read.
;
; The changed lines stand between "status bit:" and "end of the status bit". See the bits: fw/ssi/try/try.py.

.define STARTUP 400          ; cycles of CLOCK high after START before DATA is driven high
.define TM      755          ; monoflop time in cycles: tm = 20.0 us after F25 (header of ../ssi_encoder.s)

.config SHIFT_CTL, 0x110C    ; OSR_THR 12, OSR MSB first, AUTOPULL 0, AUTOPUSH 0, NOSTALL 1, TX_IDLE 0
.config VPIN_IN,   0x0000    ; INSEL0 = 0: vp0 = ui_in[0] (CLOCK); vp1-vp3 are not read
.config NCO_PER_L, 0xFFFF    ; NCO period 0xFFFFFF (16.8): one tick per 65 536 cycles (hygiene only, see header)
.config NCO_PER_H, 0x00FF

start:  LDI  TR, #STARTUP        ; first pass through the monoflop: the start-up delay
tm:     WAIT !P0, TR             ; CLOCK stays high for TR cycles? met (CLOCK low): -> next-but-one; timeout: slot
tmup:   SETX vp1=1               ; slot: DATA high (idle level), driven; TOUT = 1
        JMP  TOUT, up            ; slot path -> idle
low:    WAIT P0                  ; CLOCK low during tm (extra clock or early sequence): wait for its rise
        JMP  tm                  ;   and restart tm (DATA stays low: the master reads 0)
up:     LDI  TR, #TM             ; from now on TR = the monoflop time
idle:   WAIT !P0, ANC            ; F1: the master starts a read (level test: a fall cannot be missed)
        MOV  X, ISR              ; X = previous p[11:0] (kept if the FIFO is empty)
        PULL Y                   ; latch p[23:12] (NOSTALL: unchanged on an empty FIFO, UNDERRUN set)
        PULL X                   ; latch p[11:0]
        MOV  ISR, X              ; keep p[11:0] in ISR for the second half
        MOV  OSR, Y              ; OSR = p[23:12], OSR_CNT = 12
        LDI  X, #12
hi:     WAIT P0, TR              ; R_k, k = 1..12
        JMP  low                 ;   CLOCK low for TM cycles: read cut short
        OUTB vp1                 ; bit k = p[24-k] on DATA
        WAIT !P0, TR             ; F_{k+1}: the master samples bit k
        JMP  tmup                ;   CLOCK high for TM cycles: read cut short, DATA high now
        DJNZ X, hi
        MOV  OSR, ISR            ; OSR = p[11:0]
        LDI  X, #12
lo:     WAIT P0, TR              ; R_k, k = 13..24
        JMP  low
        OUTB vp1                 ; bit k = p[24-k]; k = 24 is the LSB
        WAIT !P0, TR             ; F_{k+1}; k = 24: F25, the master takes the LSB
        JMP  tmup
        DJNZ X, lo
        WAIT P0, TR              ; R25: the first rising edge after the LSB
        JMP  low
        JMP  UNDERRUN, stale     ; status bit: 1 = this read repeats an old position (FIFO empty at F1)
        SETV vp1=0               ; fresh position: status 0
        JMP  stat
stale:  SETV vp1=1
        CTL  CLR_UNDERRUN        ; the flag is sticky: clear it for the next read
stat:   WAIT !P0, TR             ; F26: the master samples the status bit
        JMP  tmup
        WAIT P0, TR              ; R26, now the last rising edge
        JMP  low
        SETV vp1=0               ; end of the status bit: DATA low
        JMP  tm                  ; tm: DATA rises once CLOCK has stayed high for TM cycles

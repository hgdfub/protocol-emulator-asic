; test/usb_model/fixtures/stub_park.s - stub firmware for the red run of the firmware TDD receipt
; (docs/plans/w3-usb-model-tdd/): design v1 6.3, "the red of firmware is its failure against the third-party
; judges while it is not implemented". The .define and .config lines are copied verbatim from
; fw/usb/usb_device.s (same host configuration, and the 40 MHz substitutions of test/usb_model/cases.py apply);
; the program has no USB behaviour: the core parks.
.define PID_IN     0x69                ; USB 2.0 Table 8-1, §6.16
.define PID_OUT    0xE1
.define PID_SETUP  0x2D
.define PID_ACK    0xD2
.define PID_NAK    0x5A
.define PID_STALL  0x1E
.define TR_RESET   32                  ; 128 cycles = 2.56 us: bus-reset SE0 threshold (§6.13.9) [25 = 100]
.define TR_PKT     1200                ; 4800 cycles = 144 bit times: longest packet + turnaround [960]
.define TR_HSK     334                 ; 1336 cycles = 40.08 bit times, handshake close (§6.14.3) [267]
.config VPIN_IN,   0x0065
.config BE_PINS,   0x0034
.config BE_CTL,    0x0007
.config SHIFT_CTL, 0x1C00
.config T_CFG,     0x0002
.config NCO_PER_L, 0x2155
.config NCO_PER_H, 0x0000
.config NCO_H_L,   0x5FFF
.config NCO_H_H,   0x0000
.config NCO_CTL,   0x0070
.config PKT_CFG,   22
.config PKT_CTL,   0x0000

rstend: PARK                           ; not implemented: never answers

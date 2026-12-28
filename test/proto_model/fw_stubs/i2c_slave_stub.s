; RED STUB for W3 WP8b step B9: an I2C "slave" that never answers. It releases both open-drain lines (as
; fw/i2c/i2c_slave.s does first) and spins; it never ACKs, never stretches, never pushes an RX word. Every slave
; case must be red.
        SETX vp0=1, vp1=1           ; released
hold:   JMP  hold                   ; never answer

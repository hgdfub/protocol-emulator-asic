; RED STUB for W3 WP8b step B9 (sub-plan row B9, "做法同 B7"): an I2C "master" that never transfers. It releases
; both open-drain lines (as fw/i2c/i2c_master.s does first) and spins; it never pulls the TX FIFO. Run through
; test/proto_model/run_i2c.py with the same host configuration as the real firmware, every master case must be red.
        SETX vp0=1, vp1=1           ; out = 1, OE = 1 on both open-drain lines: released
hold:   JMP  hold                   ; never transfer

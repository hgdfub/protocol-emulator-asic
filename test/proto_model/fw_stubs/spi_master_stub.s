; RED STUB for W3 WP8b step B8 (sub-plan row B8, "做法同 B7"): an SPI "master" that never transfers. It drives
; CS_n high (deasserted, as fw/spi does first) and spins; SCK and MOSI stay undriven (the bench levels show), it
; never pulls the TX FIFO. Run through test/proto_model/run_spi.py with the same host configuration as the real
; firmware, every case of W-09 and W-10 must be red by the judges.
        SETX vp3=1                  ; CS_n high, OE on
hold:   JMP  hold                   ; never transfer

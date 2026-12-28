; RED STUB for W3 WP8b step B7 (sub-plan row B7, "先拿不动的桩固件跑 W-01..W-08"): a UART "transmitter" that
; never transmits. It drives the TX line to its idle level (vp0 = 1, as fw/uart/uart_tx.s does first) and then
; spins; it never pulls the TX FIFO. Run through test/proto_model/run_matrix.py with the same host configuration
; as the real firmware, every transmit case W-01..W-03 must be red by the judges.
        SETX vp0=1                  ; TXD high (idle level) and OE on
hold:   JMP  hold                   ; never transmit

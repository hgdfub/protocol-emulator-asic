; RED STUB for W3 WP8b step B7 (sub-plan row B7): a UART "receiver" that never receives. It spins and never
; pushes an RX word. Run through test/proto_model/run_matrix.py with the same host configuration as the real
; firmware, every receive case W-04..W-08 must be red by the judges.
hold:   JMP  hold                   ; never receive

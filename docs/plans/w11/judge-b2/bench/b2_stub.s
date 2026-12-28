; RED STUB for the W11-JUDGE-B2 benches (docs/plans/w11/judge-b2/PROFILE.md §6): a firmware that never drives or reads
; anything: no SETX, no input read, never pulls the TX FIFO, never pushes the RX FIFO. Every functional row must be red
; in column spec (contract for pulse capture).
hold:   JMP  hold                   ; spin

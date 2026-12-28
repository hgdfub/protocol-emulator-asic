; RED STUB for the W11-JUDGE-B1 tier-B bench (docs/plans/w11/judge-b1/PROFILE.md 1.5): a firmware that never answers.
; It enables no output, never reads a pin and never pulls or pushes a FIFO. Every row must be red in column spec.
hold:   JMP  hold                   ; never answer

(* ID_FILE of tape.md §7: the design ID constant (first 32 bits of the SHA-256 of the hw/ tree without this file).
   The value below is a placeholder: W4-K's design-ID script overwrites this one line before synthesis. host_if reads
   it (read map 0x38, 0x39 and the O7 walk, hw/README.md 17.6, 17.7). *)
let value = 0x00000000

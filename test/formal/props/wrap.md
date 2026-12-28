# LONG-010 and LAT-022 — statement from the specs (W7-F2, role 壬; written 2026-12-08 before any binding)

Spec lines of the w7 branch at e319c6f1. The binding (`wrap.svh`) comes after this file and must not change it.

## Sources

- tools/coverage/props.tsv: LONG-010 `boundary-counter-wrap-32` ("a proof of the boundary 32-bit counter wrap"); LAT-022
  `latch-cycle-field-wrap` ("a proof of the latch cycle field across the wrap"). Both are FORMAL bins; their receipt is
  C.21 format 2 with bound `unbounded` (tools/coverage/README.md C.21).
- isa §6.19 (isa:6140-6158) and tape §6.1 (tape:762-770): the wrap of the boundary counter and of the latch's cycle
  field (2^32 cycles; the counter is not host-writable) rests on proofs of the 32-bit counter wrap and of the latch
  cycle field (design v1 §13 S68; isa B row 367 isa:11468, D.3 row 32 isa:11655).
- isa §3.1.1 (isa:1565): "Cycle numbers reported by the chip (the 32-bit cycle counter, the divergence latch, the tape)
  are n = k − R modulo 2^32." isa §2.17 (isa:1389): "The cycle counter is 0 in that cycle" (R). isa §3.13.2 table
  (isa:2283): cycle counter 0 in R. isa §3.14.6 (isa:2399): the chip-wide cycle counter continues while cores are
  halted. tape §2.1 (tape:229-231): the 32-bit cycle counter is boundary state.
- isa §8.9.2 (isa:7503): latch field "cycle | 32 | detection cycle c, as the 32-bit cycle counter value n(c) = c − R mod
  2^32 | retire cycle | trap cycle"; isa:7526: "The 32-bit cycle field wraps after 2^32 cycles". isa §8.9.3
  (isa:7531-7539): in cycle c, if the latch is empty (or cleared by an OP in c) and an event occurs in c, the latch takes
  the highest-priority event of c at edge c+1; later events do not change a non-empty latch. isa §8.9.7 (isa:7587-7589):
  the clear OP empties the latch (every field ← 0) at edge h+1, events of h applied after the clear.

## Terms

- CNT(c): the boundary cycle counter in cycle c. R as in isa:2277.
- Latch fields in cycle c: kind(c) (00 = empty), cycle_f(c) (32 bits), and the other fields.

## Statement

- **(LONG-010)** For every R and every cycle c ≥ R with no chip reset in R … c: CNT(c) = (c − R) mod 2^32. Equivalently:
  CNT(R) = 0, and for every cycle c with rst_sync deasserted in c and c+1: CNT(c+1) = (CNT(c) + 1) mod 2^32; in
  particular CNT(c) = 2^32 − 1 ⇒ CNT(c+1) = 0 (the wrap).
- **(LAT-022)** For every cycle c with rst_sync deasserted in c and c+1: if the latch takes an event at edge c+1
  (kind(c+1) ≠ 00 and (kind(c) = 00 or a clear OP occurs in c)), then cycle_f(c+1) = CNT(c); and if the latch is
  non-empty in c and no clear OP occurs in c, cycle_f(c+1) = cycle_f(c). With LONG-010 this gives cycle_f = n(c) =
  (c − R) mod 2^32 of the detection cycle across the wrap (CNT(c) = 2^32 − 1 and CNT(c) = 0 included).

**Method**: unbounded (C.21: bound `unbounded`). Both are one-step statements on the boundary: they are checked from an
arbitrary state (no reset assumption, no init constraint; the counter and the latch hold any value, 2^32 − 1 included)
over one transition, which covers every reachable state, and by k-induction from RESET; covers in the same setup: the
transition CNT = 2^32 − 1 → 0, and a latch write in a cycle with CNT = 2^32 − 1 and with CNT = 0.

## Readings (marked; for_main)

- R1 ("event taken" from the outside). The binding does not read the chip's internal write-enable of the latch; it uses
  the latch's own fields: an event was taken at edge c+1 iff the latch is non-empty in c+1 and was empty in c or a
  clear OP occurred in c (isa:7531-7539, 7587-7589). A latch that stays non-empty without a clear must keep its cycle
  field (isa:7539 "Later events do not change a non-empty latch").
- R2 (LONG-010 "for every c ≥ R"). The k-step form (CNT(c) = (c − R) mod 2^32) follows from the one-step form and
  CNT(R) = 0 by induction on c; the job checks the one-step form and CNT(R) = 0.

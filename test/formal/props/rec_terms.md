# Recorder terms shared by T1, T2, T4 (L1-L10) and T7 — from the specs (W7-F4, role 壬; written 2026-12-10 before any binding)

Spec lines are of the w7 branch at 9aa2ff41 (docs/specs unchanged since the RTL pin d014f5f1): `tape:N` = docs/specs/tape.md
line N, `isa:N` = docs/specs/isa.md, `v1:N` = docs/specs/2026-09-28-protoemu-design-v1.md. This file defines the spec
terms the statements `t1.md`, `t2.md`, `t4.md`, `t4l1.md` … `t4l10.md`, `t7.md` use. It states no property and names no
RTL signal; the bindings come after it and must not change it. Readings are marked R-n and listed at the end (for_main).

## Time, reset, inputs

- **Cycle** c runs from clock edge c to edge c+1; a register written in c holds the new value from c+1 (isa §1.8).
- **R**: the reset-release cycle, the first cycle with rst_sync deasserted (isa §2.17, §3.13.2; tape:484-488). The
  scrub window is R … R + SCRUB_CYCLES − 1, SCRUB_CYCLES = 256 (isa §3.13.2-3.13.3; tape:344-347).
- **CNT(c)**: the boundary's 32-bit cycle counter; 0 in R, +1 mod 2^32 per cycle (tape:486-488).
- **V(c)**, **mask(c)**, **M(c)** (tape:259-285): V is the 13-bit value of `ui_in[4:0]`, `uio_in[7:0]` after the 2-stage
  synchronizers (bit order tape:265-270, both stages reset to 0, tape:1231-1233, so M(R) = 0, tape:672); mask is the
  self-drive mask, sd delayed by 2 cycles, 0 on the `ui_in` bits (tape:274-278); M(c) = V(c) AND NOT mask(c) (tape:280).
- **OP(c)** (tape:325-341; isa A.8 isa:10583-10651): the OP bus {valid, type[2:0], addr[9:0], data[15:0]} that host_if
  drives; "an OP in c" = valid(c) = 1. Two OPs are **identical** iff both are not valid, or both are valid with equal type,
  addr and data (the boundary acts only on a valid OP, isa:10585-10587; reading R-1).
- **Host actions** (tape:452, isa:10204-10207): an OP, a MARK, a RECCFG, a RECCLOSE or an ARM, at its action point
  (isa A.6.10-A.6.13). "ARM in c" means an **accepted** ARM whose action point is c; then b = c is the BOOT start
  cycle (tape:976). Refused commands are no host action (isa:10473-10476, 10528, 10541).

## Recorder states, tapes and tape cycles

- **STATE** (REC_STAT.STATE, tape:872-883): 0 STREAM recording, 1 BOOT recording, 2 STREAM stopped, 3 BOOT closed.
  **Recording** = STATE ∈ {0, 1}. STREAM starts at every reset release (tape:890).
- **Tape** (tape:479-481, 403-409; v1 §13 S23b): runs from its **origin** record (RESET in R for STREAM; ARM in b for
  BOOT) to its TAPE_END, or is truncated by the next chip reset. Its **origin cycle** is R or b (tape:486).
- **End cycle e** (tape:906-914): a RECCLOSE in cycle a gives e = a; an overflow in cycle c_o gives e = c_o (the first
  cycle of the tape whose bundle the recorder refuses, tape:933). "The end cycle is not covered: records of cycles ≥ e
  are not written" (tape:914).
- **Tape cycles** of a tape: its origin cycle o and every later cycle c < e (all later cycles if it has no end yet), up
  to the next chip reset. A cycle is "in a tape" if it is a tape cycle of some tape. R is a tape cycle of the STREAM
  tape of that reset; b is a tape cycle of the BOOT tape it starts (and of no earlier tape).

## Records, bundles, closing records

- **Records** (tape:537-546, §5): SHORT_PIN (1 word, prefix 0), LONG_PIN (2, prefix 100), HOST_OP (3, prefix 101),
  CHECKPOINT (3, prefix 110, F = 0 scheduled / F = 1 forced), CONTROL (prefix 111: RESET 3, ARM 3, MARK 3, OVERFLOW 2,
  TAPE_END 2, PAIR 2; tape:653-679). Words are 16 bits (tape:477).
- **Bundle B(c)** (tape:509-516): for a tape cycle c, the concatenation in this order of (1) the origin record (only in
  the origin cycle: in R RESET + LONG_PIN(M(R), 0); in b ARM + LONG_PIN(M(b−2), 0), LONG_PIN(M(b−1), 0),
  LONG_PIN(M(b), 0), tape:672-675), which replaces the pin record of that cycle, or the pin record of c (0-2 words);
  (2) the host record of c (0 or 1 of HOST_OP 3, MARK 3, PAIR 2); (3) the scheduled CHECKPOINT of c (0 or 3 words).
  Closing records are never part of a bundle (tape:518-519). |B(c)| is its number of words; a bundle may be empty.
- **Pin part** of B(c) (reading R-2 of tape:397 "the pin part of each cycle's bundle (§4.4)"): in an origin cycle the
  LONG_PIN records of the origin record (one in R, three in b); in any other tape cycle the pin record of c if
  Δ(c) = M(c) XOR M(c−1) ≠ 0 (tape:593-598), none if Δ(c) = 0. **Pin record valid** = the pin part is not empty
  (tape:397-398).
- **Pin record of c** (tape:591-598): SHORT_PIN(index, I) if popcount(Δ) = 1 and I ≤ 2047; else SHORT_PIN(13, I) if a
  pair (a, b) is in effect, Δ = 2^a + 2^b and I ≤ 2047; else LONG_PIN(M(c), I). I = c − (cycle of the previous timed
  record) (tape:593). The pair in effect in c is the pair setting held before any RECCFG of c (tape:615-616).
- **Host record of c** (tape:511-512, 622-632, 664-667): HOST_OP(type, addr, data, J) for an OP in c, MARK(tag, J) for
  a MARK in c, PAIR(setting, J) for a RECCFG in c that changes the pair setting (tape:612-614); J = 0 iff B(c) has a pin
  record, else I (tape:630). None in an origin cycle (tape:526: ARM is the host action of b; R carries none by L2).
- **Operation record of c** (tape:398): the HOST_OP record of B(c), if any. **Operation record valid** = B(c) has one.
- **Timed records and intervals** (tape:491-505): every record except the forced CHECKPOINT is timed; I counts from the
  previous timed record's cycle; a scheduled CHECKPOINT's cycle follows from the schedule (§6.1).
- **Checkpoint schedule** (tape:752-781): a scheduled CHECKPOINT is taken in every tape cycle c with CNT(c) ≡ 0 mod
  2^P_this, except in the **checkpoint-free window** (the origin cycle R; b and b+1 … b+4 of a BOOT tape). P_this of the
  first checkpoint is the P in effect at the origin (P_STREAM in STREAM, reset value 12; P_BOOT in BOOT); each
  scheduled checkpoint reports P_next = the P of the running mode held then, which is P_this of the next one
  (tape:777-781, 640-647). Its sequence field is CNT(c)[P_this+5 : P_this] (tape:645).
- **Closing records** (tape:906-920): after RECCLOSE in a: CHECKPOINT(F = 1, m(e)), TAPE_END(reason 00, interval e − last
  timed); after an overflow in c_o: OVERFLOW(interval c_o − last timed), CHECKPOINT(F = 1, m(e)), TAPE_END(reason 01,
  interval 0). A chip reset writes none (tape:913).
- **Generated words G(τ)** of a tape τ (the recorder's output, tape:534 "the drain order is the bundle order above,
  then bundle after bundle in cycle order"): the bundles B(c) of τ's tape cycles in cycle order, then τ's closing
  records in the order above. "Generated by cycle t": the words of the bundles of tape cycles c < t and the closing
  words written so far.

## The chain and delivery (tape §9)

- **Chain** (tape:1064-1080, 1084-1092): the FF queue (12 words) plus the record SRAM; CAP = 12 + S_rec in STREAM,
  S_rec in BOOT; occupancy o as tape:1090-1092. S_rec = 512 at the pin (tape:1198; hw `Params.w4_w5`).
- **Acceptance rule** (tape:1098-1110): B(c) is accepted iff n ≤ 12 − q + h and o − r + n ≤ CAP − 7; an empty bundle and
  an origin bundle are always accepted; refusal of a non-empty bundle is the overflow (tape:1109).
- **Delivered words D(τ)** (tape:401-404): in STREAM, the words the trace serializer takes from DOUT (the take,
  tape:1181-1189; "a word leaves the chain when it is read into DOUT, so T4 also covers that one-word stage",
  tape:401-403), in the order taken; in BOOT, the words written at record-SRAM addresses 0 … REC_WCNT − 1, in address
  order (tape:403-404, 1142-1143, 989-993). The words of τ are those delivered after τ's origin and before the next
  origin or chip reset (tape:403-409); in STREAM a word of the STREAM tape still in the chain at an ARM cannot exist
  (L10).
- **CHAIN_EMPTY** (tape:1093-1097): STREAM: no closing word waiting, q = 0, SRAM FIFO count 0, NWV = 0, serializer
  idle; BOOT: STATE = 3, every closing word in the FF queue, q = 0. 0 otherwise.

## Readings (marked; for_main)

- R-1 "identical OP" (tape:387) compares the fields only when valid: the OP bus fields are don't care while valid = 0
  (isa A.8 defines OP(c) by valid; "at most one OP is valid per cycle", tape:328).
- R-2 The pin part of an origin cycle is the origin record's LONG_PIN records: tape:511 says the origin record
  "replaces the pin record of that cycle" and tape:672-675 put M(R), resp. M(b−2), M(b−1), M(b) in them; without this
  reading T1 would say nothing about M(b) (the ARM cycle has no pin record).
- R-3 "In a tape" is per copy; a two-copy statement (T1, T2) concludes only in cycles that are tape cycles of both
  copies: outside a tape no bundle exists (tape:509 "while a tape is recording"), so the records cannot determine M or
  OP there. The specs do not state the domain of T1/T2's "in every cycle" (tape:386-387); this is the reading.
- R-4 The bundle B(c) of a tape cycle is accepted (tape:933: c_o is the first refused cycle and it is e, which is not a
  tape cycle), so "the records of B(c)" are the words of B(c) that enter the chain.

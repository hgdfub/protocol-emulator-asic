# H-FREEZE and RUN-036 — statement from the specs (W7-F2, role 壬; written 2026-12-08 before any binding)

Spec lines of the w7 branch at e319c6f1. The binding (`hfreeze.svh`, `hfreeze_op.sv`) comes after this file and must
not change it.

## Sources

- design v1 §6.4 row H-FREEZE (v1:247, as amended by §13 change record S6): 对每一拍 t：若 t 拍全部核停机、复位后 scrub
  已完成、t 拍无 OP，则 t+1 拍的边界状态等于 t 拍，除外：拍计数；依赖 V 的前值寄存器（边沿前值 VIS_PREV；经 LISTEN 的自
  驱动 OE 回读级）；回读值级（焊盘输出的 2 拍延迟，由 P3 约束）；TRIG_OUT 脉冲寄存器在其非全零的拍（2 拍内归零）; method
  k-induction; minimum examples 停机时 NCO 仍计数 (NCO counts while halted), 停机后首拍 NCO 仍计数 (NCO counts in the
  first cycle after a halt).
- isa §3.15.5 (isa:2492-2506): the claim (isa:2494-2499), the frozen list (isa:2501: "Everything listed as frozen in
  §3.14.6 must be proven unchanged: the NCO, TICKP, T and prescaler, bit engine, TXHOLD, packet RX and monitor, the shadow
  unit, FIFOs, flags, PCs, and DOUT (REN = 0)"), the premise reading (isa:2503), the halted-OP lemma (isa:2505).
- isa §2.18.3 (isa:1456-1509): H-FREEZE as used for proofs; exempt set (isa:1466-1473); the RAN = 0 lemma
  (isa:1482-1489: "every vpin latch is 0 and ATTN and TRIG_OUT are 0, so every pad the chip drives push-pull outputs 0
  and RB_OUT ≡ 0 … The lemma 'RAN = 0 on every core ⇒ RB_OUT ≡ 0' is proven together with the BOOT premises"); the
  halted-OP lemma (isa:1492-1498).
- isa §2.18.1 (isa:1415-1434), §2.18.2 (isa:1436-1454), §3.14.6 (isa:2378-2402): what a halted core freezes; the
  V-dependent registers.
- tape §8.5 premises 1-3 (tape:1000-1028): premise 2 the halted-OP lemma; premise 3 "RAN = 0 on every core ⇒ RB_OUT ≡ 0
  on every self-driven pad in b−3 … b … is proved together with H-FREEZE". tape §3.5 (tape:467-469): the halted-OP lemma
  is an obligation on the H-FREEZE proof, minimal example "an OP whose effect depends on M while every core is halted".
- tape §2.1 (tape:227-244): the boundary: the 3 cores with their program SRAMs, the shadow unit, the crossbar, the
  readback delay, the event flags, all configuration, the scrub controller and the 32-bit cycle counter; outside: both
  synchronizer stages, host_if, the recorder, the MISR, the record SRAM, the trace port.
- tools/coverage/props.tsv rows RUN-036 `halted-op-lemma` and `ran0-rbout0`.
- isa §2.16 (RAN: set when the core first runs after the chip reset); isa §3.13.3 (isa:2302-2304): the scrub has
  completed from R+SCRUB_CYCLES on.

## Terms

- Boundary state (tape:229-231): every boundary register (cores incl. configuration, vpin latches, FIFOs, flags, NCO,
  bit engine, shadow unit, divergence latch and its counter, TRIG_OUT pulse registers, crossbar selects, LISTEN_EN,
  readback stages, VIS_PREV, scrub controller, cycle counter, MODE, RAN) and the three program macros (contents and DOUT).
- Premises in cycle t: H(t) = every core is HALTED in t; S(t) = the post-reset scrub has completed in t (t ≥ R+256 for
  the last R, isa:2304); N(t) = no OP in t (the OP bus of isa A.8 is not valid in t).
- Exempt set E(t): (i) the 32-bit cycle counter; (ii) VIS_PREV and the self-drive OE readback stages rbe1, rbe2;
  (iii) the readback value stages rbv1, rbv2; (iv) the TRIG_OUT pulse registers TP0, TP1 if non-zero in t (reading R1).
- RAN[n]: the "has run since chip reset" flag of core n. RB_OUT_u = rbv2_u, the readback value of uio pad u; mask_u =
  rbe2_u (isa §3.11.1).

## Statement

- **(HF)** For every cycle t: H(t) ∧ S(t) ∧ N(t) ⇒ for every element x of the boundary state not in E(t):
  x(t+1) = x(t). For the program macros: contents unchanged and DOUT unchanged (isa:2501 "DOUT (REN = 0)").
- **(HOP, halted-OP lemma; RUN-036 `halted-op-lemma`)** For every cycle t with H(t) ∧ S(t) (with or without an OP): the
  boundary state in t+1 outside E(t) is a function of the boundary state in t outside E(t) and of OP(t) alone: two runs
  that agree in t on every boundary element outside E(t) and on OP(t), whatever M(t) (and VIS(t)) and the exempt
  registers in t, agree in t+1 on every boundary element outside E(t).
- **(RB0, RUN-036 `ran0-rbout0`)** For every cycle c: RAN[0] = RAN[1] = RAN[2] = 0 in c ⇒ for every uio pad u with
  mask_u(c) = 1: RB_OUT_u(c) = 0 (tape:1024 "RB_OUT ≡ 0 on every self-driven pad").

**Method** (v1:247): k-induction from the named start RESET (HF, RB0). (HF) and (HOP) are one-step statements: they are
also checked from an arbitrary state (no reset assumption, no init constraint), which proves them for every state if it
passes; (HOP) needs two copies of the chip (a 2-copy miter, the same arbitrary boundary state outside E, the same OP,
independent pins). RB0 needs reachability (RAN = 0 ⇒ the latches, ATTN and TRIG_OUT are 0, isa:1482-1484).

## Readings (marked; for_main)

- R1 (TP0/TP1). "the TRIG_OUT pulse registers TP0 and TP1 in cycles in which they are non-zero" (isa:2499, 1472-1473):
  read, as v1:247 says it (「TRIG_OUT 脉冲寄存器在其非全零的拍」, in the cycles in which they are not all zero), for the
  pair TP0/TP1 together: both are exempt in the transition t → t+1 iff the pair is not all zero in t (TP0 or TP1
  non-zero); while the pair is all zero in t, both must be zero in t+1. (W7-F2 round 3, ROUND3.md item 6: the text
  said "TP0 or TP1 (respectively)"; the binding has checked the pair since 61c5e8e7.)
- R2 (the scrub has completed). Read as "t ≥ R+256 for the last R" (the cycle in which the first OP is accepted,
  isa:2287), with the chip reset not asserted in t and t+1 (a reset in t+1 is a reset, not a freeze).
- R3 (boundary elements bound). The binding lists every register of the boundary unit in the generated chip and the
  three program macros' write and read ports (unchanged contents: no write in t; unchanged DOUT: no read in t, M1's
  contract holds DOUT when REN = 0). Registers of host_if, the recorder, the trace port and the synchronizers are outside
  the boundary (tape:235-238).
- R4 (RB0 scope). isa:1482-1484 says "RB_OUT ≡ 0" for every pad; tape:1024 and props.tsv say "on every self-driven
  pad". The tape form is the statement; the isa form is asserted as well under tag `@RB0-ALL` (stronger).

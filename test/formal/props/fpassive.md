# F-PASSIVE and PIN-034 — statement from the specs (W7-F2, role 壬; written 2026-12-08 before any binding)

Spec lines of the w7 branch at e319c6f1. The binding (`fpassive.svh`, `cone_pin034.sh`) comes after this file and must
not change it.

## Sources

- design v1 §6.4 row F-PASSIVE (v1:255): 3.6 (a)(b), method 无界 (unbounded), minimum example 漏一路 OE 门控 (one OE
  gating path missing). design v1 §3.6 (v1:125): (a) LISTEN 生效 ⇒ 所有 `uio_oe = 0`，`uo_out[6:0]` 除仪器源（TRACE、
  FRAME、ATTN、TRIG_OUT）外为 0 … (b) vpin 的源核处于 SHADOW ⇒ 映射到的 `uio_oe = 0`、`uo_out = 0`. v1:368: never
  degraded.
- isa §8.13.1 (isa:8005-8018): the statement (a), (b) with LISTEN(c) = LISTEN_EN(c) ∧ (V[4](c) at the active level, high);
  "Both hold for every program, configuration and OP sequence, on every core, whether a shadow unit is present or not."
- isa §9.9 F-PASSIVE (isa:8779-8783); isa §9.8 (isa:8670-8679, LISTEN, LISTEN_EN); isa §9.5 (isa:8531-8573: source
  codes; on `uo_out` 0 const 0, 1–12 vpin, 13 ATTN, 14 TRIG_OUT, 15 FRAME, 16–19 TRACE[0]–[3], 20–31 unused).
- PIN-034: isa §3.11.3 (isa:2212-2223), isa §8.13.2 (isa:8036-8038), isa §9.9 (isa:8784-8787), tape §2.4 (tape:317-322):
  "the P8 and F-PASSIVE proofs include a structural check that rbv1/2 and rbe1/2 lie outside the cone of influence of
  uio_oe, uio_out and uo_out. A mutation that adds such a path must go red." Readback stages: isa §3.11.1
  (isa:2156-2161): rbv1_u(c+1) = po_u(c), rbv2_u(c+1) = rbv1_u(c), rbe1_u(c+1) = sd_u(c), rbe2_u(c+1) = rbe1_u(c),
  per uio pad, 32 flip-flops. isa:2217-2219: "Those outputs are functions of the vpin out/oe registers, the crossbar
  selects, MODE and VIS[ui_in[4]] in that cycle. … The readback stages feed only VIS and M. So no path exists from rbv
  or rbe to any pad output."
- tools/coverage/props.tsv row PIN-034 `rb-outside-pad-cone`.

## Terms

- LISTEN(c) = LISTEN_EN(c) ∧ V[4](c) (isa:8007-8009).
- SEL_UIO[j](c), SEL_UO[k](c): the select registers as held in c. Instrument source on `uo_out`: s ∈ {13 … 19}
  (ATTN, TRIG_OUT, FRAME, TRACE[0..3]; isa:8012).
- For a select s with 1 ≤ s ≤ 12: core(s) = (s−1) div 4.

## Statement

- **(A)** For every cycle c: LISTEN(c) ⇒ `uio_oe[j]`(c) = 0 for j = 0 … 7, and `uo_out[k]`(c) = 0 for every k = 0 … 6
  with SEL_UO[k](c) ∉ {13, …, 19} (isa:8011-8012).
- **(B)** For every cycle c: for every j = 0 … 7 with 1 ≤ SEL_UIO[j](c) ≤ 12 and MODE[core(SEL_UIO[j](c))](c) = SHADOW:
  `uio_oe[j]`(c) = 0; for every k = 0 … 6 with 1 ≤ SEL_UO[k](c) ≤ 12 and MODE[core(SEL_UO[k](c))](c) = SHADOW:
  `uo_out[k]`(c) = 0 (isa:8013-8015).
- **(PIN-034)** In the netlist of the proved view, no flip-flop of the readback stages rbv1, rbv2, rbe1, rbe2 (any pad)
  lies in the combinational fan-in cone of any bit of `uio_oe`, `uio_out` or `uo_out` (the cone traced backward from
  the port bits through combinational cells, stopping at flip-flop outputs). A mutant view that adds one such path
  (an output bit made to depend on one readback bit) must fail the check (isa:2220).

**Method** (v1:255: unbounded): (A) and (B) relate outputs to registers of the same cycle; they are checked in every
state (no reset assumption, no init constraint: every register free) by a depth-1 BMC, which proves them for every
reachable cycle; and by k-induction and abc pdr from RESET. PIN-034 by a structural yosys script on the same view.
Bug-finding BMC and the covers of (A) and (B) antecedents from a named after-load start (W定13).

## Readings (marked; for_main)

- R1 (cone of PIN-034). The specs say "outside the cone of influence" (isa:2220) and reason per cycle ("functions of …
  in that cycle", isa:2217); through flip-flops the readback stages do reach the pads (VIS feeds firmware, which writes
  the vpin latches). Read as the same-cycle (combinational) cone. The sequential cone would contain them by design.
- R2 (unused codes 20–31 on `uo_out`, 15 on `uio`): not instrument sources, so (A) requires 0 for them.

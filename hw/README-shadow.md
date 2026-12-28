# The shadow unit: interface (W6-B1 step 1)

Written 2026-12-01 by role 甲 (package W6-B1, docs/plans/w6-b1/DISPATCH.md step 1), before any RTL, for the main
session's check. It answers u2s (docs/plans/w6-understand/u2s-rtl-spec.md) §5 IQ-1, IQ-2, IQ-3 and IQ-7 and fixes
the signals, modules and register names that W6-B1 builds and W6-B2 (LEARN) extends. The main session links this
file from hw/README.md; until then, where the two differ about the shadow unit, this file is the plan and hw/README.md
the state before W6-B1.

Citations: `isa Lnnnn` = docs/specs/isa.md at tag s13-w5a (82b793c7; `git diff s13-w5a HEAD -- docs/specs/isa.md`
was empty on 2026-12-01). `rd` = docs/plans/2026-11-19-w4-readings.md. "Cycle c" = the value in cycle c
(registers as held in c, combinational from them and from c's inputs); "edge c+1" = takes effect at the edge that
ends c. λ = 3 (isa L7145).

## 1. Answers

**IQ-1 (where the signals go).** The shadow unit is a new block `Shadow` (hw/rtl/shadow.ml), built inside
`Core_units.unit_` on every core with `Cfg_table.has_shadow params ~index` (core0 at SHD_PRESENT 0b001). Its input
record is the extended `Shadow_hook.To_shadow` (section 2) and its output record `Shadow_hook.From_shadow`
(section 3). Every input it needs is already inside the unit: the env (VIS through INSEL, the OP strobes), `Cfg_table`
(SHADOW_A, SHADOW_EL, VPIN_OD), `Mode_init` (MODE, the INIT peer edge) and `Core.O` (run state, the latches and their
next state). Its LEARN outputs (W6-B2) go into `Core.I`, which is also built inside the unit. So nothing goes from the
unit to the boundary and back, except the pin events, which leave through `Core_units.Unit_o.shd` to the boundary's
`Div_latch` (the one chip latch, isa L7496). The boundary's `?shadow` argument and `Shadow_hook.none` are removed: the
boundary no longer builds `To_shadow` (hw/README §16.9.4 and §16.9.5 then need the main session's edit; see
for_main). Per-core copies at SHD_PRESENT 0b111 come from `unit_` running once per core (section 6).

`Core.I`/`Core.O` carry only what the core itself must produce or apply:
- W6-B1: two new outputs, `Core.O.vout_mn` and `voe_mn` (mn, section 4);
- W6-B2: the learn-OUTB mask, the learned write, the LEARN inserts and the learn-OUTB starts (section 4; on paper
  here, built by B2).

**IQ-2 (signals no interface had).** The following come into `To_shadow` (section 2), from these sources:
- E, L: `Cfg_table.O.shadow_el`;
- LEARN: `shadow_a[4]`;
- VPIN_OD: `Cfg_table.O.vpin_od[3:0]`;
- the observed level: the core's 4-bit `vis` and `vis_prev` through INSEL (the env fields the crossbar already makes;
  INSEL 13–15 read 0, rd RD-35). These replace the 13-bit chip VIS of the W4 hook;
- mn: `Core.O.vout_mn`, `voe_mn`;
- iend: `Mode_init.O.init_anchor` together with `init_v`;
- the learn-slot starts: `lrn_start`, which exists in B1 and is tied to 0 in the chip until B2.

The learned write and the LEARN insert are `From_shadow` fields that go into `Core.I` (B2; section 3, section 4).

**IQ-3 (= rd RD-107, where the ⑥ registers live).** They live in the `Shadow` block (hw/rtl/shadow.ml), not in the
engine module (hw/rtl/engine.ml). They are `core<n>_learn_lvl`, `core<n>_learn_valid` and `core<n>_learn_req`, one
flip-flop each, R+C, reset 0. They follow the tools/lockstep/MAPPING.md convention for the rows `core0.LEARN.LVL`,
`.VALID` and `.REQ`. Spec basis:
- isa L917: "⑥ the LEARN registers of core0's shadow unit (§8.10.3)";
- isa L2488;
- isa L7658: "ℓ is held in a 1-bit learn register (with valid)";
- isa L7678: "A 1-bit register REQ";
- isa L8357: 3 flip-flops.

The B1 structural script classifies them by the prefix `learn_`. W6-B2 builds them; W6-B1 reserves the names.

**IQ-7 (PARAM readability).** hw/README L1875 (and §17.6 L2103) is right; hw/README L68 ("PARAM and PARAM2 are not yet
readable (no host_if)") is stale. The basis is:
- isa A.9 L10655: "READ (A.6.2) addresses 16-bit registers by RA";
- isa L10687: "0x3A PARAM";
- isa L10688: "0x3B PARAM2" in the read map;
- hw/rtl/host_if.ml exists since W4-H, and the boundary's read map has `chip_param` and `chip_param2` at 0x3A and
  0x3B.

The edit of L68 is the main session's (DISPATCH: hw/README.md is not this package's file).

## 2. `Shadow_hook.To_shadow` (extended): into the shadow unit of core n, all in cycle c

Built in `Core_units.unit_` (`e` = the unit's env, `co` = `Core.O`, `cfg` = `Cfg_table.O`, `mi` = `Mode_init.O`). The
row "B2" means the field is defined now and driven by W6-B2.

| Field | Bits | Meaning in cycle c | Source | isa |
|---|---|---|---|---|
| `processed` | 1 | core n running and no per-core RESET OP of core n in c | `~co.halted & ~e.op_reset` | L7019-L7022; L2410; rd RD-103 |
| `mode` | 1 | MODE as held (1 = SHADOW) | `mi.mode` | L7037, L7023 |
| `check` | 4 | CHECK = SHADOW_A[3:0] as held | `cfg.shadow_a[3:0]` | L7038, L7023 |
| `learn` | 1 | LEARN = SHADOW_A[4] as held (B1: unread) | `cfg.shadow_a[4]` | L7039, L7611 |
| `e` | 8 | E = SHADOW_EL[7:0] as held | `cfg.shadow_el[7:0]` | L7040, L7026, L7051-L7056 |
| `l` | 8 | L = SHADOW_EL[15:8] as held | `cfg.shadow_el[15:8]` | L7041, L7026 |
| `od` | 4 | VPIN_OD[3:0] as held (for md and mn alike) | `cfg.vpin_od[3:0]` | L7117-L7123, L7134, L7308-L7310 |
| `vis` | 4 | s(c) = VIS[INSEL[v]](c) | `e.vis` | L7024; L2250-L2254 |
| `vis_prev` | 4 | s(c−1) = VIS_PREV[INSEL[v]](c) | `e.vis_prev` | L7024-L7025; L2252-L2254 |
| `vout`, `voe` | 4, 4 | the latches as held in c: md | `co.vout`, `co.voe` | L7117-L7123, L7308 |
| `vout_mn`, `voe_mn` | 4, 4 | the latches after c's instruction and engine writes; learned write and RESET row excluded: mn | `co.vout_mn`, `co.voe_mn` (section 4) | L7308-L7310, L7130-L7134 |
| `init_anchor` | 1 | the INIT hold of core n ends in c through the peer edge (the edge wins over the timeout) | `mi.init_anchor` | L7315, L7760-L7771 |
| `init_v` | 2 | INIT's vpin V as held; iend[v] = `init_anchor` ∧ `init_v` = v | `mi.init_v` | L7315, L7746-L7750, L7786-L7790 |
| `mode_switch`, `mode_new` | 1, 1 | an accepted switch-MODE OP of core n in c and its new MODE | `e.op_mode`, `e.op_mode_val` | L7067-L7072, L7428 |
| `shadow_a_wr`, `check_new` | 1, 4 | an accepted write-config OP of core n to SHADOW_A (0x18) in c and its data[3:0] | `e.wcfg & (e.wcfg_addr == 0x18)`, `e.wcfg_data[3:0]` | L7057-L7062, L7428-L7429 |
| `core_reset` | 1 | a per-core RESET OP of core n in c | `e.op_reset` | L7430-L7434; L2407; rd RD-04 |
| `lrn_start` | 4 | bit v: a learn slot with reference cycle c starts on v (B1: tied 0 in the chip; driven by the block tests) | `co.lrn_start` (B2: the direct learn OUTB one-hot ∨ (VP_A one-hot ∧ `e.eng_lrn_slot`), built in the core) | L7311-L7314, L7618-L7621, L7651-L7653 |
| `lrn_eng` | 1 | B2: the start on VP_A in c is an engine learn slot (REQ ← 1) | B2: `e.eng_lrn_slot` | L7678-L7684 |
| `vp_a`, `pkt_mode`, `diff`, `tx_en` | 2, 1, 1, 1 | B2: VP_A (BE_PINS) and the engine-learn condition bits, as held | `cfg.be_pins` (VP_A [1:0], DIFF [4], PKT_MODE [5] on a core with packet hardware), `cfg.be_ctl` (TX_EN [0]) | L7649-L7650, L7684-L7686, L7612-L7613 |

The removed W4 fields are `vis` and `vis_prev` at 13 bits, which were the chip VIS; the observed level is
VIS[INSEL[v]] (isa L7024). The other W4 fields keep their names. There is no `clear` input: the clear-latch OP does
not touch the per-pin state (isa L7590).

## 3. `Shadow_hook.From_shadow`: out of the shadow unit of core n, all in cycle c

| Field | Bits | Meaning | Goes to | isa |
|---|---|---|---|---|
| `pins` (`Pin_events`) | count 4, kind 2, vpin 2, expected 1, observed 1, err 9, code 8 | the number of core n's pin events in c (0–12) and the highest-priority one; all 0 in a non-processed cycle | `Unit_o.shd` → boundary → `Div_latch ~pins` | L7396-L7400, L7414-L7424, L7531-L7539 |
| `lrn_sample` | 4 | bit v: step 1 LRN does LEARN_SAMPLE(v, s) in c (ℓ = `vis[v]`) (B1: built and tested at block level, unread in the chip) | B2's logic in `Shadow` | L7350 (step 1 LRN), L7633 |
| `lrn_mask` | 4 | B2: bit v: an OUTB to v retiring in c is a learn OUTB (SHADOW ∧ LEARN ∧ CHECK[v] ∧ not the excepted engine OUTB) | `Core.Learn_i.lrn_mask` | L7611-L7613 |
| (learned write) | – | B2: no field of its own: `lrn_sample` is the write enable and the core's `vis` the level: `out[v]` ← ℓ_v at edge h+1 for a slot on v sampled in h, also when h halts (rd RD-110) | `Core.Learn_i.lrn_we` | L7636-L7639 |
| `lrn_ins` | 4 | B2: bit v: ℓ_v = `vis`[v] of a slot sampled in h is a direct-vpin LEARN insert at edge h+1 (v ≠ VP_A or REQ = 0, as held in h) | `Core.Learn_i.lrn_ins` | L7643-L7648, L7684-L7686; §2.4 L775-L801 |
| `eng_learn`, `learn_lvl`, `learn_valid` | 1, 1, 1 | B2: engine learn holds in c; the ⑥ learn register as held | boundary → `Engine.I` | L7649-L7667 |

W6-B1 defined the rows `pins` and `lrn_sample` in `From_shadow` (hw/rtl/shadow_hook.ml); W6-B2 built the rows marked
B2 and drives the B2 rows of `To_shadow` (section 9.2 is the final list).

There is no ACCEPT output. ACCEPT only changes K and Y inside the block, and it "feeds FOLLOW (§8.11.4) and nothing
else" (isa L7396). FOLLOW stays out (FOLLOW_RTL 0, W定3), so `Core_units.Hook` stays the `Core_stubs.Shadow` stub.

`Core_units.Unit_o` gets `shd : 'a From_shadow.t option`, which is `Some` on a core with a shadow unit. In
`Unit_o.named` its fields carry the prefix `shd_` (pin fields `shd_pins_<name>`), so `Core_units.circuit` exposes them
only on shadow cores. The boundary passes `Some u.shd.pins` to `Div_latch` where `Cfg_table.has_shadow`, and `None`
otherwise. `Div_latch` itself is unchanged: it already drops the pin events of a cycle with RESET of core n
(rd RD-103) and already sizes its increment from the build (section 6).

## 4. `Core.I` / `Core.O`

**W6-B1 (built in this package):**

| Field | Bits | Meaning in cycle c | isa |
|---|---|---|---|
| `Core.O.vout_mn` | 4 | the `out` latches after c's side-set, direct write (SETV, SETX, direct OUTB) and engine write, in the order of hw/README §18.4, without the per-core RESET row; that is, core.ml's `vout_next` before `mux2 i.op_reset` | L7130-L7134, L7308-L7310; L2109 |
| `Core.O.voe_mn` | 4 | the same for `oe` (SETD, SETX, side-set, engine) | same |

The RESET row is left out because "Host-OP effects are excluded from mn" (isa L7310). The per-core RESET cycle is not
processed anyway (L7430-L7434), so this changes nothing observable. B1 changes no existing `Core.I` field and no
latch logic. Both outputs are combinational and add no flip-flop.

**W6-B2 (defined here before B2; as built, the LEARN inputs are the record `Core.Learn_i`, the optional argument
`?learn` of `Core.create`, not `Core.I` fields, and section 9.2 is the final list):**
- `Core.Learn_i.lrn_mask` 4 (cycle c): an OUTB to v in DOUT is a learn OUTB. It does not read OSR (no shift, no OSR_CNT
  change, no autopull, no TX FIFO access, no UNDERRUN), never blocks, writes no latch, and still consumes a pending
  tick and applies its side-set (isa L7615-L7618). For the engine's transmit vpin it sets the pending TX valid bit
  without data (L7619-L7620).
- `Core.O.lrn_start` 4 (cycle c; planned as `lrn_outb`): one-hot, a learn OUTB to direct vpin v retires in c
  (reference t = c, L7618-L7619), ORed with onehot(VP_A) at the tick of an engine learn slot (`Env.eng_lrn_slot`)
  → `To_shadow.lrn_start`.
- `Core.Learn_i.lrn_we` 4 (cycle h; the level is the core's own `vis`, no `lrn_lvl` field): the learned write,
  applied at edge h+1 below the instruction and engine writes and above hold (isa L7636-L7637; u2s A4). The latch chain becomes `vout_next = op_reset ? 0 :
  chain(merge(vout, lrn_we, vis))` while `vout_mn = chain(vout)` stays without the learned write (L7309 "learn
  writes excluded").
- `Core.Learn_i.lrn_ins` 4 (cycle h): the direct-vpin LEARN inserts at edge h+1, with the precedence of isa §2.4 L779-L801
  (several in one cycle: L792). The engine learn's decoded bit reaches the core as an engine LEARN insert through new
  `Env` fields (W6-B2, item E).

**RD-22 stall-term placeholder.** isa §5.8 L4133 `outb_blk` has no learn-OUTB term, while a learn OUTB "never blocks"
(L7615-L7616). rd RD-22: "停顿项结构留位，W6 加". The term goes in at one place: in core.ml, the `outb_blk` that feeds
`Next_addr` (today `outb_blk = i.outb_blk`) becomes `i.outb_blk &: ~:lrn_now`, with `lrn_now` = DOUT is OUTB ∧
`lrn_mask`[DOUT's v]. B2 adds it together with `lrn_mask`. B1 leaves the stall path unchanged, so B1's timing figures
do not contain the term (the same caveat as the W5 report, rd RD-22 column 4).

## 5. Registers and stable names

All are R+C (`Rst.spec`) with reset 0 (isa L7063 "All shadow registers are boundary flip-flops with R+C reset"). The
names follow the MAPPING.md convention (`core<n>.NAME` → `core<n>_<name>`). There is no hierarchy level in a flattened
scope, which covers the product and every test circuit. In the unflattened scope of the route-A measure view (as
k1gen `hier`, `Scope.flatten_design scope = false`), the block becomes the module `protoemu_shadow<n>` with instance
`u_shadow<n>`, so step 4 gets per-block numbers without changing the product's netlist or names.

| Item | Register(s) | Module | Built by | isa |
|---|---|---|---|---|
| Per-pin state of vpin v (v = 0..3) | `core<n>_shd_<v>_k` (3: NONE 0, START 1, EDGE 2, LEVEL 3, REL 4, LRN 5, CLAIM 6, ICLAIM 7), `core<n>_shd_<v>_y` (1), `core<n>_shd_<v>_a` (9, saturating at 511) | `Shadow` | B1 | L7298-L7304, L7044, L8349 (52 FF per core) |
| ⑥ LEARN registers | `core<n>_learn_lvl`, `core<n>_learn_valid`, `core<n>_learn_req` (1 each) | `Shadow` | B2 | L917, L2488, L7658, L7678, L8357 |
| CHECK, LEARN | `core<n>_cfg_0x18` (5 bits: CHECK [3:0], LEARN [4]) | `Cfg_table` (exists) | — | L7038-L7039 |
| E, L | `core<n>_cfg_0x19` (16 bits: E [7:0], L [15:8]) | `Cfg_table` (exists) | — | L7040-L7041 |
| MODE | `core<n>_mode` (every core) | `Mode_init` (exists) | — | L7037 |
| HALT_ON_DIV | `core<n>_cfg_0x15` bit 0 (every core) | `Cfg_table` (exists) | — | L7042, L7573-L7579 |
| INIT_HOLD, operands O, P, V[1:0], TR0 | `core<n>_init_hold`, `core<n>_init_hold_o`, `_p`, `_v` (2), `_tr0` | `Mode_init` (exists; INIT_RTL ∧ SHD_PRESENT[n]) | — | L7045-L7046, L7746-L7750, L7796 |
| First-divergence latch | `chip_latch_kind` 2, `_cycle` 32, `_core` 2, `_pc` PCW, `_vpin` 2, `_expected` 1, `_observed` 1, `_err` 9, `_code` 8 (65 at PCW 8) | `Div_latch` (exists) | — | L7501-L7514 |
| Counter, TRIG_OUT pulse | `chip_divcnt` 8; `chip_tp0`, `chip_tp1` | `Div_latch` (exists) | — | L7543-L7544, L7556-L7557 |

The OP effects on the per-pin state, at edge h+1 of an OP in cycle h, whether or not h is processed (isa L7437-L7438):
- the switch-MODE OP sets each pin to START if `mode_new` and `check[v]`, else NONE (L7069);
- a per-core RESET OP sets each pin to START if `mode` and `check[v]`, else NONE (L7430-L7432);
- a SHADOW_A write with `check_new[v]` ≠ `check[v]` sets pin v to START if `check_new[v]` and `mode`, else NONE
  (L7057-L7062).

Each of these also sets Y = 0 and A = 0 (L7438-L7439). The LEARN registers are cleared by the MODE switch and the reset
(L7070-L7071, L2407), and REQ also by CHECK[VP_A] 1→0 (L7058). An OP's setting replaces the algorithm's next state of
that pin at the same edge. The algorithm in h still runs with the values held in h, so h's reports stand: "a write
takes effect from the next cycle and applies to every rule evaluated from then on" (L7051-L7052).

## 6. SHD_PRESENT: replication and removal

| | 0b001 (baseline) | 0b111 (expansion rule, measure-only build, rd RD-111) | 0b000 (area-ladder step 5, LATCH_PRESENT 0) |
|---|---|---|---|
| `Shadow` block, per-pin state | core0: `core0_shd_<v>_*`, 52 FF | each core n its own block and registers `core<n>_shd_<v>_*` (3 × 52) | none; `Unit_o.shd = None`; `Div_latch ~pins` all `None` |
| ⑥ `learn_*` (B2) | `core0_learn_*` | `core<n>_learn_*` on each core | none |
| SHADOW_A, SHADOW_EL | core0 only; writes to core1 and core2 rejected (OP_REJ) | every core, same addresses | rejected on every core |
| INIT (INIT_RTL 1) | core0 | every core | no-op on every core (no registers) |
| MODE, HALT_ON_DIV | every core | every core | every core (nothing is latched, so HALT_ON_DIV never acts) |
| Latch, counter, TP0/TP1 | one; pin events only from core0 | one; entry core = the detecting core; priority core 0, 1, 2, within a core vpin 0..3 then its instruction event | none (ATTN = TRIG_OUT = `latched` = 0) |
| Latch increment width | 4 bits: 12 + 3 = 15 events | 6 bits: 3 · 12 + 3 = 39 events | — |

The isa basis for the table:
- the build constants: isa L600-L601;
- the 0b111 semantics: L8339, L7504, L7533-L7537;
- the counter: L7544;
- u2s C9 and J5.

The existing code already does the per-core parts:
- `Cfg_table.stored_mask` stores 0x18 and 0x19 per SHD_PRESENT[n], and `Chip_cfg`/`Op_decode` reject on that basis;
- `Mode_init.has_init` gives INIT per core;
- `Div_latch.max_events` gives Σ(1 + 12·SHD_PRESENT[n]) and the width ⌈log2(max + 1)⌉;
- `Div_latch` with `latch_present = false` has no registers.

B1 adds the `Shadow` instance per core in `unit_`, under the same `has_shadow` test. The 0b111 and 0b000 builds are
generated by an executable under test/rtl/shadow/ into a run's output directory, never into tt/src or measure/
(rd RD-111).

## 7. What W6-B1 builds, and its readings

B1 builds the per-pin algorithm of isa §8.6.3 (L7319-L7392) completely, steps 0–4 and AGE, the LRN branches
included (u2s B7 asks for it line by line). In the chip `lrn_start` = 0 until B2. The block tests drive `lrn_start`
and read `lrn_sample`. B1 also builds the events, the report fields, the per-core priority encoder into `Pin_events`,
the wiring to `Div_latch`, and `vout_mn`/`voe_mn`. The ⑥ registers, the learned write, the LEARN inserts, the learn
OUTB, the RD-22 term and engine learn are B2's.

Readings B1 implements, each from the cited text:
- The algorithm runs only for checked pins: `processed` ∧ `mode` ∧ `check[v]` (L7023, L7021). An unchecked pin is
  NONE by the OP rules of section 5 and stays NONE.
- md and mn from the latches and `od` as held in c (L7121-L7123, L7308-L7310). ev is chosen by these rules:
  - LEVEL(mn) if md = Z and mn ≠ Z;
  - EDGE(mn) if both are driven and differ;
  - REL(md) if md ≠ Z and mn = Z;
  - otherwise LRN if `lrn_start[v]`, else NONE (table L7153-L7155; L7157 edge-only).
- ldrop = `lrn_start[v]` ∧ a latch event on v; ev is then the latch event (L7312-L7314).
- iend[v] = `init_anchor` ∧ `init_v` = v (L7315; the edge wins, L7771).
- Report order on one pin: the steps 1–2 LATE/EXTRA first, then the steps 3–4 LATE/EXTRA, then FW 0x41. Across
  pins: vpin 0..3 (L7398-L7400, L7535-L7536). `count` = the sum over the pins, at most 3 per pin (L7398-L7399). An
  overlap and a dropped learn slot in one cycle give one FW 0x41 with the overlap's err (L7398-L7399).
- err in 9 bits without saturation (L7418-L7424). The values are:
  - A − 3, taken while A ≤ 258;
  - −a − 3, with a ≤ 252;
  - −min(E+1, 256);
  - min(L+1, 255);
  - −3 for a dropped learn slot without overlap.
- Fields (L7414-L7416):
  - LATE: expected = Y;
  - EXTRA: expected = ¬s;
  - FW 0x41: expected = the new predicted level, which is 0 for REL and LRN;
  - every report: observed = s, code 0x00 or 0x41.
- In a non-processed cycle nothing changes except by an OP (L7406, L7437-L7438). A does not advance.
- Step 0 ends the pin's processing in that cycle (L7322-L7325). An ev, a ldrop or an LRN start in the cycle a pin
  leaves START is ignored, with no report. This matters for B2: such a learn slot is lost.

## 8. Not decided here (for the main session; also in docs/plans/w6-b1/STATUS.txt)

See STATUS.txt, section "for_main": the removal of the boundary `?shadow` hook and the hw/README edits; the B1/B2
split of LRN; the LEARN gap between B1 and B2 under W定2; the area figures without LEARN; two LEARN readings for B2.

## 9. LEARN (W6-B2)

Written 2026-12-01 by role 甲 (package W6-B2, docs/plans/w6-b2/DISPATCH.md step 1 (b)) before the LEARN RTL. Specs at
tag s13-w5a: isa §8.10 L7602-L7707, §8.6.2 L7311-L7314 and §8.6.3 (LRN), §2.4 L775-L801, §4.9 L3055-L3063, §6.2.3
L4502-L4508, §6.4.1 L4672-L4677, §6.4.3 L4801, §6.5.5 L4941-L4946, §6.9.2 L5088, §3.14.7 L2407-L2410, §2.18.1
L1426-L1428, §8.2.1 L7057-L7058, §8.2.2 L7069-L7071; rd RD-22, RD-107, RD-110, RD-116, RD-117. This section replaces
the rows marked B2 in sections 2, 3 and 4 where it differs from them (in particular PKT_MODE is BE_PINS[5], isa L1274,
not a PKT_CTL bit, the learned write has no field of its own: it is `lrn_sample`, the learned level is the core's
own `Core.I.vis` (the same signal as `To_shadow.vis`), and the core's LEARN inputs are not `Core.I` fields but the
record `Core.Learn_i`, the optional argument `?learn` of `Core.create` (default all 0), so that the core benches that
build `Core.I` field by field keep compiling unchanged).

### 9.1 Terms (all values as held in cycle c)

- VP_A = BE_PINS[1:0], DIFF = BE_PINS[4], TX_EN = BE_CTL[0]; PKT_MODE = BE_PINS[5] on a core with packet hardware
  (PKT_HW[n]) and 0 otherwise, as the engine reads it. The engine's transmit vpin is VP_A while TX_EN = 1 (isa L3035,
  rd RD-116).
- **lrn_mask[v]** = MODE ∧ LEARN ∧ CHECK[v] ∧ ¬(v = VP_A ∧ TX_EN ∧ (PKT_MODE ∨ DIFF)): an OUTB to v retiring in c is a
  learn OUTB (L7611-L7613). With TX_EN = 0 an OUTB to VP_A is a direct learn OUTB (RD-116).
- **Engine learn** holds in c: el = MODE ∧ LEARN ∧ CHECK[VP_A] ∧ TX_EN ∧ ¬PKT_MODE ∧ ¬DIFF (L7649-L7650). A learn
  OUTB to the transmit vpin exists only while el holds.

### 9.2 New signals (width; the cycle they belong to)

| Record | Field | Bits | Meaning | Source / sink |
|---|---|---|---|---|
| `To_shadow` | `lrn_start` | 4 | bit v: a learn slot with reference cycle c starts on v | `Core.O.lrn_start` |
| `To_shadow` | `lrn_eng` | 1 | c is the tick of an engine learn slot (its start on VP_A writes REQ ← 1) | `Env.eng_lrn_slot` |
| `To_shadow` | `vp_a`, `pkt_mode`, `diff`, `tx_en` | 2, 1, 1, 1 | section 9.1, as held in c | `Cfg_table.O.be_pins`, `be_ctl` |
| `To_shadow` | `tick` | 1 | a tick event of core n in c (new field) | `Nco.O.tick` of the unit |
| `From_shadow` | `lrn_mask` | 4 | section 9.1, cycle c | `Core.Learn_i.lrn_mask` |
| `From_shadow` | `lrn_ins` | 4 | bit v: the sample of pin v in c goes into ISR as a direct-vpin LEARN insert of ℓ_v = `vis`[v] at edge c+1 | `Core.Learn_i.lrn_ins` |
| `From_shadow` | `eng_learn` | 1 | el in c | `Engine.I.lrn_on` |
| `From_shadow` | `learn_lvl`, `learn_valid` | 1, 1 | the learn register as held in c | `Engine.I.lrn_lvl`, `lrn_valid` |
| `From_shadow` | `lrn_sample` (B1) | 4 | bit v: LEARN_SAMPLE(v) in c: also the learned write of `out[v]` ← `vis`[v] at edge c+1 | `Core.Learn_i.lrn_we` |
| `Core.Learn_i` | `lrn_mask`, `lrn_we`, `lrn_ins` | 4 each | the three rows above (0 on a core without a shadow unit) | |
| `Core.Learn_i` | `eng_lrn_slot`, `eng_lrn_ins`, `eng_lrn_bit` | 1 each | from the env (engine, cycle c) | `Env` |
| `Core.O` | `lrn_start` | 4 | onehot(v) for a direct learn OUTB to v retiring in c, OR onehot(VP_A) ∧ `eng_lrn_slot` | `To_shadow.lrn_start` |
| `Core.O` | `txh_lrn` | 1 | the OUTB retiring in c is a learn OUTB to the transmit vpin (with `txh_wr` = 1) | `Engine.I.txh_lrn` |
| `Core.O` | `lrn_lost` | 1 | a learned bit is dropped in c (section 9.5): OVERRUN ← 1 at edge c+1 | `Fifo` `flag_set[1]`, ORed in `Core_units.unit_` |
| `Env` | `eng_lrn_slot`, `eng_lrn_ins`, `eng_lrn_bit` | 1 each | `Engine.O.lrn_slot`, `lrn_ins`, `lrn_bit` of the unit's engine | boundary |
| `Engine.I` | `lrn_on`, `lrn_lvl`, `lrn_valid`, `txh_lrn` | 1 each | el, the learn register, the learn OUTB marker (0 on a core without a shadow unit) | boundary |
| `Engine.O` | `lrn_slot` | 1 | tick in c ∧ el ∧ no RESET OP ∧ the transmit slot is a stuff, CRC or DATA-kind data slot | `Env.eng_lrn_slot` |
| `Engine.O` | `lrn_ins`, `lrn_bit` | 1, 1 | the learned level processed at the tick of c decodes to data bit `lrn_bit` (a LEARN insert at edge c+1) | `Env.eng_lrn_ins`, `eng_lrn_bit` |

`lrn_start` is a `Core.O` field (not the shadow unit's own OR of `Core.O.lrn_outb` and the engine's slot) because every
`Env` field must be read on every core (hw/README 15.10.3 checks the ports of `Core_units.circuit`): the core reads
`eng_lrn_slot` on every core, the shadow unit only where it exists. All new signals are combinational except the three
registers of section 9.4.

### 9.3 The learn OUTB in the core (cycle c)

- lv = `lrn_mask`[v] for the vpin field v of the word in DOUT (combinational from registers and DOUT only).
- **RD-22 stall term:** the `outb_blk` that feeds `Next_addr` is `Env.outb_blk ∧ ¬lv`. A learn OUTB never blocks
  (L7615-L7616); isa §5.8 L4133 is unchanged for every other OUTB.
- A learn OUTB retiring in c (not killed by a per-core RESET OP in c): no autopull (no TX FIFO pop, no UNDERRUN), no
  shift, no OSR_CNT change (L7615-L7616); its side-set and its consumption of a pending tick are those of any OUTB
  (L7617; the NCO's rule reads the retiring OUTB word and is unchanged).
  - Direct (v is not the transmit vpin): no latch write (L7618); `lrn_start`[v] = 1, reference t = c (L7618-L7619).
  - Transmit vpin (el holds): `txh_wr` = 1, `txh_lrn` = 1, `txh_idle` = 0: TXHOLD valid ← 1, kind DATA, VALUE kept,
    mark F by the rules of §6.5.1, the overwrite rule unchanged (L7619-L7623). The learn slot starts at the tick of
    the data slot that takes it (section 9.6).
- An OUTB with lv = 0 (non-CHECK vpin, LEARN = 0, DRIVE, the excepted OUTB) is unchanged (L7612-L7613).

### 9.4 The LEARN registers in the shadow unit (R+C, reset 0; rd RD-107)

`core<n>_learn_req` (REQ), `core<n>_learn_lvl`, `core<n>_learn_valid`; MAPPING rows `core<n>.LEARN.REQ`, `.LVL`,
`.VALID`. In cycle c, with VP_A as held in c:

```
clr_op  = core_reset ∨ mode_switch ∨ (shadow_a_wr ∧ CHECK[VP_A] ∧ ¬check_new[VP_A])     -- L2407, L7070-L7071, L7058
st      = lrn_start[VP_A]                                     -- a learn slot starts on VP_A (RD-117: whatever K is)
clr_alg = lrn_sample[VP_A] ∨ ovl[VP_A]                        -- L7680-L7682
REQ(c+1)         = clr_op ? 0 : st ? lrn_eng : clr_alg ? 0 : REQ(c)        -- start after clear, L7683-L7684
to_reg[v]        = (v = VP_A) ∧ REQ(c)                        -- routing in the sample cycle, L7684-L7687
lrn_ins[v]       = lrn_sample[v] ∧ ¬to_reg[v]
wr               = lrn_sample[VP_A] ∧ REQ(c)
learn_lvl(c+1)   = clr_mr ? 0 : wr ? s_VP_A(c) : learn_lvl(c)            -- clr_mr = core_reset ∨ mode_switch
learn_valid(c+1) = clr_mr ? 0 : wr ? 1 : tick ? 0 : learn_valid(c)      -- L7658-L7667
```

- ovl[v]: step 3 of §8.6.3 drops a pending learn slot of pin v as an overlap (K = LRN after steps 1-2, ev ≠ NONE, the
  algorithm running on v in c); not the ldrop of a starting slot (which drops the new slot, not a pending one; its own
  start writes REQ in the same cycle either way).
- A learn slot that starts on VP_A in the cycle of a sample or an overlap drop on VP_A still writes REQ (L7683-L7684).
  An OP clear (per-core RESET, switch-MODE, CHECK[VP_A] 1 → 0) in the cycle of a start wins: reading (a) of 9.8.
- The learn register is consumed at every tick event of the core after it is written (the first is x' ≥ t+λ+L+1):
  valid ← 0; the engine processes it at that tick only if el holds there, otherwise it is discarded (L7666-L7667). A
  new ℓ overwrites an unconsumed one (L7666): written at edge h+1, it is valid from h+1 whatever a tick in h did.
  learn_lvl keeps its value when valid is cleared: reading (b) of 9.8.
- **The learned write** (L7636-L7639): `Core.Learn_i.lrn_we` = `lrn_sample`, level `vis`. In the core,
  `out(c+1) = op_reset ? 0 : chain(merge(out, lrn_we, vis))` (built as `merge(chain(out), lrn_we ∧ ¬written, vis)`,
  written = the bits that a side-set, direct or engine write of c writes) with chain = engine write, then the direct write,
  then the side-set (18.4), while `vout_mn = chain(out)` (learn writes excluded, L7309). `oe` is not written. For
  every learn slot, engine learn on VP_A included; also when h carries a STOP OP or a divergence halt (rd RD-110).
- H-FREEZE (L1428): while the core is HALTED there is no sample, no start and no tick, so only the OP clears change
  the three registers. Chip reset: R+C.

### 9.5 The ISR insert path and its priority (core, cycle c; the insert takes effect at edge c+1)

The LEARN inserts of c: `lrn_ins`[v] with ℓ_v = `vis`[v] (direct vpins, sample cycle c; L7643) and `eng_lrn_ins`
with `eng_lrn_bit` (the decoded data bit of engine learn at the tick of c; L7662-L7663).

```
n       = popcount(lrn_ins) + eng_lrn_ins
blocked = INB or INBC retiring (it inserts) ∨ a firmware PUSH retiring (any source, PUSH ISR included)
          ∨ eng_ins ∨ eng_clr ∨ eng_push                                     -- §2.4 L789-L791
l_ok    = n ≥ 1 ∧ ¬blocked
l_bit   = eng_lrn_ins ? eng_lrn_bit : vis[lowest v with lrn_ins[v]]          -- L792
lrn_lost = (n ≥ 1 ∧ blocked) ∨ n ≥ 2                                          -- OVERRUN ← 1, L789-L792
```

- With l_ok, ℓ is a hardware insert exactly like the packet engine's insert of 18.10.7: a MOV ISR or CTL CLR_ISR that
  is performed in c is applied first and ℓ becomes the first bit of the new word (ISR_CNT before = 0; L785); a MOV
  ISR or CLR_ISR withdrawn by a packet close (L787) is not performed and ℓ goes into ISR as held (L793); BITC and
  autopush follow the trigger rule; a push into a full RX FIFO is dropped and sets OVERRUN whatever NOSTALL is
  (L775-L776; `Fifo`'s existing rule for `apush`).
- Priority: per-core RESET OP, then the packet engine, then firmware, then LEARN (L779-L780). A stalled instruction
  does not retire, so it blocks nothing and ℓ is inserted alone (L795, L7648).
- `lrn_lost` reaches OVERRUN through `Fifo`'s `flag_set[1]` (ORed with the engine's in `Core_units.unit_`), not through
  `fw_lost`, which withdraws a firmware push: with a LEARN insert the firmware PUSH is performed (L790).

### 9.6 Engine learn in the engine (tick event in cycle x; el as held in x; isa L7649-L7677, §6.2.3, §6.4.1)

At a tick, in this order (§6.4.2 with L7668-L7670):
1. Step 2 as before; a BE_RESET uses the transmit derivation of the line level (L4945).
2. **Receive side, if el ∧ learn_valid:** the line sample is s = learn_lvl, whatever RX_EN holds (L7660-L7661):
   d = NRZI_EN ? ¬(s ⊕ NRZI_ST) : s and NRZI_ST ← s (§6.7); if STUFF_EN and STUFF_CNT = N (after step 2) it is a stuff
   bit: STUFF_CNT ← 0, STUFF_ERR ← 1 if d ≠ STUFF_INSVAL (L7663, §6.6 step 3); otherwise a data bit: STUFF_CNT counts
   it (STUFF_EN), CRC_R ← crc_step(CRC_R, d) and CRC_OK is recomputed (CRC_EN; §6.9.2 L5088), RXBIT ← d, and
   `lrn_ins` = 1, `lrn_bit` = d (a LEARN insert, section 9.5). Without a valid ℓ the receive side does nothing (L7665).
3. **Transmit side:** the slot decision of §6.5.2 reads STUFF_CNT as updated by 2 (L7668-L7670). Slot sequencing
   (TXHOLD consumption, TX_PH, SLOT_CNT, CRC_P) is unchanged; the transmit side writes no vpin latch and changes none
   of NRZI_ST, STUFF_CNT, CRC_R (L7655-L7657): a data slot does not count or update the CRC, a CRC slot does not shift
   CRC_R and the first CRC slot does not apply CRC_XOROUT, an idle slot does not write NRZI_ST.
4. `lrn_slot` = el ∧ no per-core RESET OP in x ∧ (stuff slot ∨ CRC slot ∨ data slot of kind DATA): a learn slot on
   VP_A with t = x (L7651-L7653). Idle slots (kind IDLE) and hold slots are not learn slots (L7653-L7654).
5. `engine_owned` from the transmit slot type alone (stuff, CRC), computed with the updated STUFF_CNT of step 2
   (L7670-L7672); the receive processing never adds an engine-owned tick.

This is the one exception to the one-direction rule (§6.2.3 L4502-L4508): with el a tick carries the receive
processing of the previous slot's ℓ and the transmit slot. el = 0 (PKT_MODE = 1, DIFF = 1, TX_EN = 0, LEARN = 0,
CHECK[VP_A] = 0, DRIVE) leaves the engine exactly as before (L7688-L7691; §6.13.7: the receive mask is unchanged). A
transmit data slot in engine learn is not a CRC_OK event: reading (c) of 9.8.

### 9.7 SHD_PRESENT

0b001: core 0 only (`core0_learn_*`). 0b111: each core its own copy (`core<n>_learn_*`; each engine reads its own
core's `eng_learn`). 0b000: no LEARN logic: the `Core.Learn_i` fields and `Engine.I.lrn_on`, `lrn_valid`, `txh_lrn` are 0
(SHADOW_A writes are rejected on every core, so LEARN is never 1).

### 9.7a K's encoding in synthesis (W6-B2 step 4)

Each per-pin K register (`core<n>_shd_<v>_k`, 3 bits, the code order of isa §8.6.1 L7300) carries the RTL attribute
`fsm_encoding = "none"` (Hardcaml `Signal.add_attribute` with `Rtl_attribute.create`; the Verilog has
`(* fsm_encoding="none" *)` on the line before the declaration). yosys `fsm_detect` then does not extract K as an FSM:
without it the route-A flow re-encoded each K one-hot (8 flip-flops) and kept the 3-bit K as well (W6-B1:
84 flip-flops per unit instead of 52). Simulation is unaffected. test/rtl/shadow/run.sh step `lfsm` checks the
attribute in the generated views (x000 0, x111 12, hier001 4, hier111 12, each directly before a K declaration).

### 9.8 Readings where the spec is silent (also in docs/plans/w6-b2/STATUS.txt for_main)

(a) A learn slot that starts on VP_A in the cycle of a per-core RESET OP, a switch-MODE OP or a CHECK[VP_A] 1 → 0
write: the OP clear wins (REQ = 0 at the edge). L7683-L7684 says the start's write comes after the clear only for a
sample or an overlap drop. Stimulus: engine learn running; a SHADOW_A write that clears CHECK[VP_A] in the cycle of a
data-slot tick; `core0.LEARN.REQ` in the next cycle: 0 here, 1 under the other reading.

(b) learn_lvl when valid is cleared (consumption or discard): kept. L7658 names "a 1-bit learn register (with valid)"
and says nothing of the level after consumption. Stimulus: engine learn with ℓ = 1 consumed at x'; `core0.LEARN.LVL`
in x'+1: 1 here, 0 under "cleared with valid".

(c) CRC_OK at an engine-learn transmit data slot: not recomputed. §6.9.2 L5088 lists "a transmit or receive data bit
with CRC_EN = 1 (learned data bits of engine learn included)", while L7656-L7657 says the transmit side does not
change CRC_R in engine learn. Stimulus: engine learn with CRC_EN = 1, CRC_R = CRC_RESID, CRC_OK cleared by CTL
CLR_PKT, then a data-slot tick without a valid ℓ: CRC_OK stays 0 here, becomes 1 under the other reading.

(d) An OUTB to VP_B with DIFF = 1 (or PKT_MODE = 1), CHECK[VP_B] = 1 and LEARN = 1: a direct learn OUTB here, from
§8.10.1 L7611-L7613, which excepts only the OUTB to the transmit vpin; L7688 says "LEARN does not act on the engine's
vpins". Stimulus: core0 SHADOW, LEARN = 1, BE_PINS VP_A = 0, VP_B = 1, DIFF = 1, TX_EN = 1, CHECK = 0b0011; OUTB vp1:
here no OSR shift and a learn slot on vpin 1 (ℓ into ISR at t+λ+L+1); under the other reading an ordinary OUTB (OSR
shifts, out[1] ← b, an EDGE prediction).

# F-SELF-b — statement from the specs (W7-F5, role 壬; written 2026-12-15 before any binding)

Spec lines of the w7 branch at d3063434a (docs/specs unchanged since the pin 4d5de8f5). The binding comes after this
file and must not change it.

Changed in W7-F5B (2026-12-15, review docs/plans/w7-f5rev/review.md R-B1 and §1.2, rulings W7-224, W7-225), before the
binding change: (NM) is stated for every violation, not only the first (isa:7276-7277, isa:8065-8067; reading F5-B2
withdrawn, F5-B7 added); the statement is proven for each vpin index v = 0, 1, 2, 3 of core0's unit (F5-B8); the NF
and NM line citations corrected (isa:8062-8064, isa:8065-8067).

## Sources

- design v1 §6.4 row F-SELF-b (v1:256, as amended by §13 change records S12 and S54): 影子单元隔离模型（单脚；含开漏电平型
  预测；不含 INIT 认领（孤立模型没有 INIT 输入 …）；E、L 取全部 8 位值；前提：同脚相邻模型事件间距 ≥ λ+L）：窗口外 ⇒
  必报——与参考拍 t 的预测相关的违例在第 t+λ+L 拍前（含）报，无预测可认领的变化（第 e 拍）在第 e+max(E−λ,0) 拍前（含）报
  （E ≤ L+2λ 时即 λ+L 拍内）；窗口内 ⇒ 不报. Method: 无界 (unbounded). Minimum example: ≤ 改 < ("≤" changed to "<" in
  a window comparison).
- design v1 §3.6 (v1:121): the semantics (push-pull window [t+λ−E, t+λ+L]; open-drain level type, as amended by S13).
- isa §8.14 (isa:8044-8083): the statement and its precise form (isolated model, items 1 and 2, attribution by S19).
- isa §8.1.3 (isa:7010-7029): λ = 3; processed cycle; s(c) = VIS[INSEL[v]](c); chg(c) = (s(c) ≠ s(c−1));
  W0 = λ − E, W1 = λ + L, WC = max(E − λ, 0).
- isa §8.4.1 (isa:7115-7126): model drive state MD_v(c) ∈ {Z, 0, 1}: push-pull (OD = 0) oe ? out : Z; open-drain
  (OD = 1) (oe ∧ ¬out) ? 0 : Z.
- isa §8.4.2 (isa:7128-7162): model event in cycle t when MD(t+1) ≠ MD(t); reference cycle t; Z → y LEVEL(y), x → y
  (both driven, x ≠ y) EDGE(y), x → Z REL(x); edge-only rule.
- isa §8.5.1-§8.5.6 (isa:7180-7292): the admissible observations and the violations per row, the detection cycles,
  "Every violation related to a prediction with reference t is reported no later than cycle t+λ+L. Every unexplained
  change in cycle e is reported no later than cycle e + WC" (isa:7276-7277), and attribution when windows overlap
  (isa:7279-7292, S19).
- isa §8.6.5 (isa:7426-7440): start of checking (START): in the first processed cycle u with K = START the pin installs
  LEVEL(MD(u+1)) with reference u if the model drives it, NONE otherwise; changes of s in cycle u are ignored.
- isa §8.6.1 (isa:7296-7304): the per-pin state K (codes NONE 0, START 1, EDGE 2, LEVEL 3, REL 4, LRN 5, CLAIM 6,
  ICLAIM 7), Y, A (normative; used only by strengthening lemmas, never by the statement).
- isa §8.9.3 (isa:7529-7539): priority within one vpin: LATE or EXTRA before FW 0x41 (how a report is read from the
  unit's per-cycle event slot).

## The isolated model (isa §8.14 "Precise form")

One checked pin v of core0's shadow unit, for each vpin index v = 0, 1, 2, 3 (reading F5-B8). Free inputs: the model drive state sequence MD(c) (any sequence over
{Z, 0, 1} that the pin's latches and its VPIN_OD bit give) and the observation sequence s(c) (any bit sequence);
E and L are free 8-bit values, constant over the run; VPIN_OD of the pin is free, constant over the run, so push-pull
pins (all three MD values) and open-drain pins (MD ∈ {Z, 0}, the level-type check) are both covered; λ = 3. Every
cycle is a processed cycle (window arithmetic counts processed cycles, isa:7019-7022; the model has no halt). There is
no INIT input (iend = 0), no learn slot (LEARN = 0; reading F5-B6), no OP after checking has started, MODE = SHADOW, CHECK[v] = 1.
Checking starts in a cycle u with the pin's state START (isa §8.6.5), Y = A = 0.

## Terms

- md(c) = MD(c); mn(c) = MD(c+1) (the latches after c's writes, VPIN_OD as held in c, isa:7308-7310).
- Model event of cycle c (c ≥ u+1): ev(c) = LEVEL(mn) if md = Z ≠ mn; EDGE(mn) if md, mn driven and md ≠ mn;
  REL(md) if md ≠ Z = mn; NONE otherwise. In cycle u (START): if mn(u) ≠ Z, a LEVEL(mn(u)) with reference u
  (isa:7433-7435); the events of cycle u are not otherwise registered, and chg(u) is ignored.
- Admissible: s is admissible for MD if every row of the table of isa §8.5.6 holds in its "Admissible" column, each
  change of s counted for the prediction (or the driven-steady interval) it is attributed to by isa:7279-7292: a change
  counts for the earlier unresolved prediction; once that one is resolved (accepted, LATE or EXTRA; a LEVEL at its last
  window cycle), a later change counts for the next prediction, as an early arrival (claim, isa §8.5.4) if it comes
  before that event is registered. Released intervals (MD = Z, nothing pending) and the part of a LEVEL window before
  its last cycle are unconstrained (isa:8070-8071, S13).
- Violation: a row's "Violation" column applying to an attributed change, or to the absence of a change; its
  **deadline** is t+λ+L for a violation related to a prediction with reference t (LATE; a change before the window
  opens, in or after t; a change away from y while pending; for REL, a change before t+λ−E in or after t), and e + WC
  for a change in cycle e that no prediction can claim (a claim that expires, a claim the next event does not match,
  a second unexplained change while a claim is pending: deadline of the first unexplained change).
- Report: the shadow unit reports a LATE or an EXTRA for pin v in cycle c (the unit's pin-event slot of cycle c names
  pin v with kind LATE or EXTRA; by isa:7533-7536 a LATE/EXTRA of the pin has priority over its FW 0x41 in the slot,
  and with one checked pin no other pin's event can take the slot).

## Premise (v1:256, isa:8057-8058)

(PRE) Consecutive model events on the pin are at least λ + L cycles apart (the unit's part of R1). Reading F5-B1
below: the LEVEL installed by START at reference u counts as an event for this spacing.

## Statement

For every MD and s of the isolated model satisfying (PRE), every E, L ∈ 0..255 and either VPIN_OD value:

**(NF) No false report** (isa:8062-8064): as long as no violation has occurred, the unit reports no LATE and no
EXTRA. Formally: if the unit reports a LATE or an EXTRA in cycle c, then the observation up to and including cycle c is
not admissible (a violation has occurred in a cycle ≤ c).

**(NM) No miss** (isa:8065-8067; isa:7276-7277 "Every violation related to a prediction with reference t is reported
no later than cycle t+λ+L. Every unexplained change in cycle e is reported no later than cycle e + WC"): every
violation is reported, a LATE or an EXTRA of the pin no later than the violation's deadline: by t+λ+L for a violation
related to the prediction with reference t, by e + max(E − λ, 0) for an unexplained change in cycle e. Formally
(reading F5-B7): each cycle c in which a violation is detected is one obligation with deadline d ≥ c (the earliest
deadline of the violations of that cycle); each cycle in which the unit reports a LATE or an EXTRA of the pin
discharges one obligation detected in or before that cycle and not yet discharged; there is an assignment in which
every obligation is discharged in a cycle ≤ its deadline. In particular the first violation of the run, with deadline
d, has a report in some cycle ≤ d (the first-violation form of W7-F5, kept as its own assertion).

(Supporting, isa:7279-7283 with (PRE): no FW 0x41 is reported, because consecutive events at least λ + L apart are
overlap-free. Checked as a separate assertion; not part of F-SELF-b's text.)

**Method** (v1:256): unbounded, on an isolation view of the product's shadow unit (the unit's generated Verilog alone,
its registers bound by name and width to the product chip's, W定3). Bug-finding BMC and the covers of the rows first;
then k-induction, abc pdr and abc bmc3 (W定9). Strengthening lemmas, if any, are asserted (never assumed) and cite
isa §8.6.1 for the state encoding.

**Minimum example** (v1:256, isa:8081): "≤" changed to "<" in a window comparison of the unit; it must give a BMC
counterexample. W定5 (e) (W7-F5B, review §3): each plant is a text edit of the product view tt/src/protoemu_chip.v
(core0's unit, pin 0), the monitor of this statement bound on the whole chip from a load-compared after-load start
with core0 in SHADOW and the observed pad not driven by the chip; the unplanted chip passes the same BMC. One plant is a
false report, so that (NF) is shown red as well as (NM) (review §1.4).

## Readings (marked; for_main)

- F5-B1 (START and the spacing premise). v1:256 states the premise for "adjacent model events"; the LEVEL that START
  installs (isa:7433-7435) is not a model event by isa §8.4.2 but behaves as one ("exactly like a model OE onset",
  isa:7435-7436), and an event less than λ + L after it overlaps it. Read: the START LEVEL counts as an event at
  reference u for (PRE). Without this reading the premise does not exclude an overlap at the start. ACCEPTED by the
  owner as a reading note (review R-B2; ruling W7-230): the START LEVEL counts as a model event in the spacing
  premise (support isa:7435-7436).
- F5-B6 (no learn slot). The isolated model's free inputs are MD(c) and s(c) (isa:8054-8055); it has no learn slot
  (LEARN = 0, no learn OUTB), so F-SELF-b does not cover the learn-slot row of isa §8.5.6 (§8.10). ACCEPTED by the
  owner as a reading note (review R-B3; ruling W7-230): the §8.5.6 learn-slot row has no formal proof (F-SELF-a also
  assumes LEARN = 0) and is a listed gap.
- F5-B2 (first violation) — WITHDRAWN in W7-F5B (review R-B1, ruling W7-225): (NM) is stated for every violation.
  How a violation resolves the state, for the attribution of the changes after it, is the S19 text "once it is
  resolved (accepted, LATE or EXTRA ...)" (isa:7283) with §8.6.3 (normative) for the state after it. (NF) stays
  conditional on admissibility, as isa:8062-8064 states it: after the first violation it constrains nothing.
- F5-B7 (counting violations and reports). The rows of isa §8.5.6, with attribution, give at most one violation per
  cycle on one pin (a cycle's change is attributed once, and a claim and a pending prediction never coexist; the
  binding's monitor detects at most one, and if two ever coincided it would take the earlier deadline); all LATE/EXTRA
  events of the pin in one cycle count as one report (the slot names one, isa:7529-7536; counting fewer reports only
  makes the check stricter). A report is not tied to a violation by its fields (err, expected, observed are outside F-SELF-b's
  text, review §1.2), so any report in or after a violation's cycle may discharge it; the binding discharges the
  pending obligation with the earliest deadline (earliest-deadline-first is optimal: if any assignment meets every
  deadline, it does). The binding holds at most 4 obligations at once; a fifth outstanding obligation is a failure of
  (NM) (stronger than the text, which bounds none; a unit that reports each violation within its deadline but leaves 5
  undischarged at once would fail).
- F5-B8 (which pin). isa:8052-8054 "one checked pin" is read as any one vpin v of core0 with CHECK = {v}; the property
  is proven for v = 0, 1, 2, 3 separately (the per-pin logic is one function of v, but the pin-event slot's pin order
  and the VP_A, INIT_V matching depend on v, review §1.2).
- F5-B9 (the product-view binding, W定5 (e) only; props/w7f5_fsbp.svh). On the whole chip a report is seen through the
  divergence counter and the first-event latch (isa §8.9.2-§8.9.4): rep_now = the counter changed in the cycle and the
  latch was full, or its new entry is a LATE or EXTRA of core 0, vpin 0. In that setup core0's checked pin 0 is the only
  source of divergence events, so with the latch full every counted event is taken as a report of pin 0 (an FW event is
  told apart only while the latch is empty). The setup is the named assume @ASSUME-FSBP_SETUP: from u on, every cycle
  processed, MODE SHADOW, CHECK = {0}, LEARN 0, E, L, VPIN_OD, INSEL unchanged and the counter below 255 (after the
  start's driver window rst_n and the host pins are free; a reset or a host write leaves the isolated model). It is the
  minimum examples' precondition, not a premise of the proof on V-SHD (owner ruling Q34 (c), W7-251: accepted as that
  precondition only). Drop audit (W7-F5D; job fsbp_audit_setup = fsbp_control with FSBP_NO_SETUP, BMC 48 from
  POSTLOAD_F5B, run w7f5-od1): FAIL at step 20 on @FSB-NM and @FSB-NM-EVERY (the unplanted chip; through a chip reset,
  rst_n low at step 20 after a pad change at step 19), so the assume is necessary. The control's PASS under
  @ASSUME-FSBP_SETUP is not product-view evidence of the statement.
- F5-B3 (every cycle processed). The isolated model has no halt; non-processed cycles (isa:7019-7022, H-FREEZE) are not
  part of it.
- F5-B4 (E, L, VPIN_OD constant). "E and L take every 8-bit value" (v1:256) is read as free constants per run; the
  detection cycles assume E and L constant over a prediction (isa:7056).
- F5-B5 (the start state). Checking starts from START with Y = A = 0 (isa:7437-7439), reached from chip reset by a
  CHECK 0 → 1 write while SHADOW (isa:7058-7059); before u the pin is not checked.

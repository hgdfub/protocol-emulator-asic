# F-SELF-a — statement from the specs (W7-F5, role 壬; written 2026-12-15 before any binding)

Spec lines of the w7 branch at d3063434a (docs/specs unchanged since the pin 4d5de8f5). The binding comes after this
file and must not change it.

## Sources

- design v1 §6.4 row F-SELF-a (v1:257, as amended by §13 change records S2, S18 and S42): 同程序 DRIVE 与 SHADOW 状态逐拍
  相等且无分歧（无 INIT、FOLLOW=0、LEARN=0；core0 一旦运行过，此后到运行结束每拍都在运行（FETCH 或 RUN）；CHECK 脚相邻边沿
  间距在适用范围规则之内；观测路径：每个 CHECK 脚的输入选择指向它所驱动的那个 uio 焊盘、LISTEN 不生效、核运行期间主机不改交叉
  开关、该核的输入选择与开漏位、LISTEN 配置、CHECK 与 E/L；「无分歧」指无 LATE/EXTRA，两种模式下 FW 记录相同）；起点为具名
  assume「装载后状态」. Method: 有界可接受，深度〔二冻〕; minimum examples 多停一拍；λ 写 2；回读不延迟.
- design v1 §6.4 last paragraph (v1:260): the named assume "post-load state" (SRAM initial-value constraint, scrub
  completed, configuration written), in the necessity audit, shown reachable by one simulation that loads the chip
  from reset through SPI (tech-15).
- design v1 §7 G-E (v1:281): F-SELF-a reaches the second-freeze depth (unbounded; only after 进3 bounded, depth ≥ K_b,
  with a cover that reaches the deepest state of K_b's derivation).
- isa §8.15.1-§8.15.5 (isa:8085-8202): statement, precise setup (two copies D and S, isa:8099-8109), preconditions
  (isa:8110-8131), conclusion (isa:8132-8137), self-reads (isa:8138-8141), depth (isa:8143-8164), negative controls
  (isa:8166-8179), necessity audit (isa:8181-8202).
- isa §8.12.1 R0, R1 (isa:7872-7873): the observation path and the model-event spacing E + L + 3.
- isa §8.4.1, §8.4.2 (isa:7115-7162): MD and model events (for R1).
- Approved depths (owner 2026-12-06, depths-draft a3eec5ab §4, §5): unbounded (k-induction; owner Q8: IC3/PDR also
  accepted); fallback K_b = 775 cycles from the post-load state, with the cover "second event's deadline with no
  report" at step 773 (E = L = 255, a CHECK pin with a model event in step 2 and the next in step 515).

## Setup (isa:8099-8109)

- Two copies of the chip, **D** and **S**, start from the same state satisfying the named assume **post-load state**:
  the program in the program SRAM, the scrub completed, the configuration written; equal in D and S except MODE[0]
  (DRIVE in D, SHADOW in S) and what MODE[0] sets (S's CHECK pins in START, isa:7067-7070).
- Both copies receive the same OP sequence and the same free external inputs.
- S's pad inputs are D's pad levels: `ui_in` = the free input (both); `uio_in[j]` = D's output where D drives `uio[j]`
  (`uio_oe[j]` = 1, push-pull, or open-drain pulling low), the free input `uio_in[j]` where D does not drive it (D
  receives the same free input). S's pad outputs are left unconnected.

## Preconditions (each a named assume, in the necessity audit, isa §8.15.5)

- (P-INIT) The program contains no INIT word (isa:8110).
- (P-FOLLOW) FOLLOW_EN = 0 (isa:8110).
- (P-LEARN) LEARN = 0 (isa:8110).
- (P-R1) On every CHECK pin of core0, consecutive model events of D are at least E + L + 3 cycles apart
  (isa:8110-8114, R1 isa:7873).
- (P-RUN) Core0, once it has run, is running (FETCH or RUN) in every cycle to the end of the run (S42, isa:8115-8122).
- (P-OBS) Observation path (S18, R0, isa:8123-8131): for every CHECK pin v of core0, INSEL[v] selects a `uio` pad
  whose output select is vpin v of core0; LISTEN is not active in any cycle; in no cycle in which core0 is running does
  an OP write the crossbar (the output selects), core0's VPIN_IN or VPIN_OD, LISTEN_CTL, SHADOW_A or SHADOW_EL.
- (P-LOAD) The start is the post-load state (v1:260).

## Statement (conclusion, isa:8132-8137)

In every cycle of the run:

- **(EQ)** every boundary register of S equals that of D, except MODE[0], the shadow unit's per-pin state (K, Y, A of
  every vpin of core0) and the readback stages (rbv, rbe) of the `uio` pads that core0 drives in D; the program-SRAM
  contents (inside the boundary, isa:336) are equal too;
- **(VIS)** VIS is equal in both copies (so every value any core reads is equal);
- **(NODIV)** S reports no LATE, no EXTRA and no FW 0x41;
- **(FW)** every FW entry (ASSERT 0x40 and the rest) is identical in both copies, cycle by cycle, and so are the
  divergence latch and the divergence counter.

(Pad outputs differ by design and are not compared.)

**Method**: unbounded proof (k-induction; abc pdr accepted, owner Q8) from the post-load state. Effort floor W定9
first; only at the floor without convergence, the bounded fallback 进3: BMC to K_b = 775 cycles from the post-load
state, in segments of at most 4 h, stated as "holds ≤ K cycles from the post-load state" with K the depth completed,
as a finding (v1:366); if K_b is not reached, FAIL for the owner.

**Minimum examples** (v1:257, isa §8.15.4; DISPATCH): NC1 an extra stall cycle in SHADOW; NC2a/NC2b "λ written as 2"
(readback 2 cycles; window offset 2 with L = 0); NC3 readback not delayed; and the two plants of the dispatch: a shadow
that mispredicts one bit, a SHADOW-mode output that drives a pin. Each must give a BMC counterexample on the product view.

## Readings (marked; for_main)

- F5-A1 ("the uio pads that core0 drives in D"). Read as the pads whose output select names a vpin of core0 (codes
  1-4, isa §9.5) in D in that cycle or in the two cycles before it (the readback stages are two cycles deep); their rbv
  and rbe stages are not compared. When such a pad's vpin is not OE-active both copies' stages hold the same values, so
  this reading leaves out only comparisons that hold anyway in D's undriven cycles.
- F5-A2 (NODIV through the latch and counter). The chip has no named per-cycle report of the shadow unit; (NODIV) is
  read through (FW): S's latch and counter equal D's, and D's shadow unit, in DRIVE, makes no pin event (isa:7023,
  §8.6). This misses a LATE/EXTRA/0x41 of S only in a cycle in which both counters are saturated at 255 and both
  latches already hold an earlier entry (isa §8.9.3-§8.9.4).
- F5-A3 (post-load state). v1:260 names the constrained parts (program, scrub completed, configuration). The proof
  objects of this base start from named after-load starts built by a scripted SPI load of the product chip from reset
  (README section 2), one program and one configuration per start, each checked against an Icarus load of the product
  with the IHP SRAM models (v1:260); the free inputs after the script are every pin. A statement "for every post-load
  state" needs a start whose program-SRAM words are free but equal in D and S; that is recorded as a gap of the proof,
  not a change of the statement.
- F5-A4 (MODE[0] and START). The two copies differ in MODE[0] from the load's switch-MODE OP on (isa:8103-8104), which
  also sets S's CHECK pins to START (isa:7067-7070); D's pins are NONE. Both are in the exemptions above.

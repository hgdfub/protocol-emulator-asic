# tape.md — Ditto tape format and recorder

**Status:** Draft for the A1 hard point (2026-10); design baseline, frozen at A1 together with this document.

**References.** `isa.md` chapters are cited by title: *Programmer model* (`isa.md` chapter 2), *Timing
contract* (3), *Instruction reference* (4), *Bit engine and packet mode* (6), *NCO and timing formulas* (7 and
10), *Shadow mode* (8), *Pins and crossbar* (9) and the *host_if appendix* (Appendix A). The design document is
cited as "design v1 §x.y". Section numbers of this document are stable: spec-derived checks cite them, and
they are not renumbered after A1.

---

## Contents

- 1 Scope and purpose
  - 1.1 What Ditto does
  - 1.2 The claim and its limits
  - 1.3 Prior art
  - 1.4 Freeze levels, references and symbols
- 2 What is recorded
  - 2.1 The replay boundary [F1]
  - 2.2 Boundary rules [F1]
  - 2.3 The recorded pin quantity M [BL]
  - 2.4 Mask alignment around OE changes [BL]
  - 2.5 Host operations (OP) and their type code [BL]
  - 2.6 What is not recorded
- 3 Completeness theorem
  - 3.1 Statement [F1]
  - 3.2 Sub-theorems T1–T7 [F1 statements; methods and minimal examples from design v1 §6.4]
  - 3.3 Combination and whole-chip sanity check
  - 3.4 If an unbounded proof is not reached
  - 3.5 Obligations this document places on the proofs
- 4 Tape model
  - 4.1 Words, records and bundles
  - 4.2 Time
  - 4.3 Timed records and intervals [BL]
  - 4.4 Bundle composition, order and words per cycle [BL]
  - 4.5 Record summary
- 5 Record layouts [BL]
  - 5.1 Prefix code
  - 5.2 SHORT_PIN (1 word)
  - 5.3 LONG_PIN (2 words)
  - 5.4 Pin-record encoding rule (canonical) [BL]
  - 5.5 HOST_OP (3 words)
  - 5.6 CHECKPOINT (3 words)
  - 5.7 CONTROL
  - 5.8 Canonical form and illegal words (T7)
  - 5.9 Decoding procedure (normative outline)
  - 5.10 Worked example (informative; MISR values illustrative)
- 6 Checkpoints and the MISR
  - 6.1 Checkpoint schedule [BL]
  - 6.2 Folded quantities [BL]
  - 6.3 MISR update and snapshot rule [BL]
  - 6.4 Coverage
- 7 Design ID [BL]
- 8 Recording modes and the tape life cycle
  - 8.1 Recorder states [BL]
  - 8.2 STREAM mode
  - 8.3 Ending a tape
  - 8.4 Overflow semantics [BL]
  - 8.5 BOOT mode (boot-segment recording)
  - 8.6 Record-control commands (not OPs)
  - 8.7 What the host sees
- 9 Recorder datapath [BL]
  - 9.1 Structure
  - 9.2 FF queue and acceptance rule
  - 9.3 Record-SRAM FIFO and port arbitration
  - 9.4 Record SRAM macro
  - 9.5 Requirement on host_if: action spacing
  - 9.6 Reset
  - 9.7 Area and timing (estimates, UNVERIFIED)
- 10 Trace port
  - 10.1 Pins, width and divider [BL]
  - 10.2 Word framing [BL]
  - 10.3 Word rates
  - 10.4 Mapping interlock [BL]
  - 10.5 Capture side [expected]
- 11 Pin budget: capture width × protocol
- 12 Reproduction-completeness workspace
  - 12.1 Definition
  - 12.2 Derivation method
  - 12.3 Workspace table (frozen at A1)
  - 12.4 Silicon captures are expected
  - 12.5 Burst bounds in cycles
  - 12.6 SPI-master divider condition
  - 12.7 R1 configuration
  - 12.8 Record SRAM size
  - 12.9 BOOT duration
- 13 Replay tool contract (`ditto`, OCaml)
  - 13.1 Inputs and design-ID lookup
  - 13.2 Building and stepping the model
  - 13.3 Checkpoint comparison and first-mismatch report
  - 13.4 BOOT replay
  - 13.5 Outputs, offline shadow, record once / decode many
  - 13.6 freeze-test
  - 13.7 Throughput
- 14 Gates and calibrations that use this document
- 15 Status and schedule
- 16 Items open at this draft
- Appendix A Design choices recorded for A1
- Appendix B Open items for the A1 owner decisions
  - B.1 Second-freeze values proposed in `tape.md`
  - B.2 Readings and baseline decisions confirmed at A1, or frozen with the baseline

---

## 1 Scope and purpose

### 1.1 What Ditto does

protoemu is determined by exactly two inputs: the values of its 13 external input pins after the on-chip
synchronizers, and the state-changing operations of its host. An on-chip recorder logs every change of these
two inputs as a stream of 16-bit words, the **tape**. The tape leaves the chip through a trace port
(STREAM mode) or is kept in the on-chip record SRAM and read back over the host link (BOOT mode).

A tape without OVERFLOW replays the run cycle by cycle in Hardcaml Cyclesim, built from the source that the
tape's design ID selects. Every internal signal of every cycle is then visible. `ditto freeze-test` turns
a recorded run into a dune expect test.

The **completeness theorem** (§3) states that two runs of the same design whose tapes agree have the same
boundary state and the same boundary-driven outputs. Its sub-theorems T1–T7 show that the boundary has **no
third input source**: nothing besides the recorded pins and the recorded host operations can influence it.

### 1.2 The claim and its limits

- Any run whose tape contains no OVERFLOW replays exactly (§3.1 for STREAM tapes; a BOOT tape under the
  premises of §8.5). The workspace table (§12) lists the configurations and burst bounds for which no
  OVERFLOW is guaranteed under worst-case traffic (with the traffic assumptions of §12.2); the public
  claim is limited to these (S entries, and B entries within their bounds). Any other run may end in
  OVERFLOW, and replay then stops at the overflow cycle c_o and says so (§8.4).
- The theorem is presented as "no third input source". It is not presented as a proof of determinism, which
  for a synchronous single-clock design holds almost by definition.
- A replay with zero mismatches shows that the chip agrees with its own source. It does not show that a
  protocol is implemented correctly. Protocol correctness is judged only by third-party judges and by the
  formal UART check (N1-UART; design v1 §6, §7). Its transmit image drives a direct pin, so N1-UART does not
  cover the bit-engine transmit path (`isa.md` §10.6.5; §12.2).
- Silicon capture bandwidth (the Tiny Tapeout output multiplexer chain and the capture device) is not
  verified. Every silicon capture figure in this document is *expected*, not measured.
- BOOT mode is a short boot-segment recorder (≈ 0.1 s on an idle bus, less on an active one; §12.9; within
  (CL) the start bundle causes no early OVERFLOW, §16 item 14). It is not a flight recorder and is not
  described as one.

### 1.3 Prior art

Record and replay is established practice, and this document does not claim to have invented it:

- software record-and-replay debugging: rr (R. O'Callahan, C. Jones, N. Froyd, K. Huey, A. Noll,
  N. Partush, "Engineering Record and Replay for Deployability", USENIX ATC 2017,
  https://www.usenix.org/conference/atc17/technical-sessions/presentation/ocallahan; arXiv:1705.05937;
  https://rr-project.org/);
- a hardware flight data recorder for full-system deterministic replay: FDR (M. Xu, R. Bodik, M. D. Hill,
  "A 'Flight Data Recorder' for Enabling Full-system Multiprocessor Deterministic Replay", ISCA 2003,
  DOI 10.1145/859618.859633);
- hardware support for continuous application-level recording for deterministic replay debugging: BugNet
  (S. Narayanasamy, G. Pokam, B. Calder, "BugNet: Continuously Recording Program Execution for
  Deterministic Replay Debugging", ISCA 2005, pp. 284–295, DOI 10.1109/ISCA.2005.16);
- processor trace macrocells, which observe but do not replay: Arm ETM (Arm, "Embedded Trace Macrocell
  Architecture Specification, ETMv1.0 to ETMv3.5", ARM IHI 0014Q, 2011);
- MISR signature compaction from built-in self-test. Its first-hand original source is still open
  (design v1 §12, O11).

The four citations above were checked first-hand (`docs/plans/2026-09-29-facts-board-priorart-receipt.md`).
The contest precedents closest to Ditto (design v1 Appendix A.6, novelty E9 and E10 and synthesis
Appendix A; part of the G-H precedent list) are:

- smprather, `wiki/plans/feature-brainstorm.md` item A1 (main@`ea106571c264`): the host records the
  machine's architectural state at every instruction boundary and replays forward by single-stepping
  (host-side record plus single-step re-run);
- matthiasgoergens, `protocol-emulator-notes/brainstorm-wild.md` #20 (master@`bda4d2042c13`): "Differential
  fuzzing of silicon against simulation after fabrication";
- TeslaCoilerOW, `ttihp-protocol-emulator` commit `65cb65c6ada8` (2026-09-28): an FPGA-side capture unit,
  outside the ASIC core, that timestamps every change of `uo_out`, `uio` and `ui_in` with a 48-bit cycle
  counter into block RAM with explicit overflow, with a model-side stand-in that records in the same
  format. The same precedent drives design v1 §9 retreat condition (c).

What is specific to protoemu is the combination: the recorded quantity is chosen so that a proof shows the
record is complete, the replay runs on the chip's own Hardcaml source, and the same chip can check a real
bus in shadow mode.

### 1.4 Freeze levels, references and symbols

Every normative statement carries one of the levels defined in the *Programmer model* §1.2:

| Marker | Level |
|---|---|
| [F1] | first freeze: goals, scope, gate structure and judgement; the statements of the properties of design v1 §6.4 (T1–T7, H-FREEZE, P3, P8, H2, H3, F-PASSIVE), with the amendments of design v1 §13 change records S1 and S9 (P8), S6 (H-FREEZE), S7 (P3) and S11 (H2), and the reading rulings S17 (H3: read frames do not interfere), S21 (G-C toggle limit: the TRACE/FRAME pads of R1's simulation-only k_trace = 0 setting are not counted, §10.1, §12.7) and S23b (T4: the records of one tape, §3.2); the theorem of §3.1 |
| [BL] | design baseline: everything else in this document, frozen at A1; later changes follow design v1 §13 |
| [F2] | second freeze: numeric values of design v1 §8. Until approved they are written "Proposed (second freeze; latest *point*): …", *point* being the latest freeze point of design v1 §8; those approved by the owner's A1 ruling of 2026-10-04 (`docs/plans/2026-10-04-a1-proposal.md`, ruling in its §六) are written "Frozen at A1 (second freeze; owner ruling 2026-10-04): …", and a later change follows design v1 §13 |

**Calibration wording** (design v1 §6.2). Every concrete bad case that this document names by its content
(for example the "merge off" mutant of §5.4, the design-ID checks of §7, the register flip and the
non-holding stand-in of §14) is a minimal example or an at-threshold stimulus required by design v1 §6.2:
it must go red before the judge or check is used, but it is a sanity demonstration, not calibration evidence.
Formal calibration still comes only from the three channels of design v1 §6.2: `mutate` sampling with the
§6.2 seed, bad cases written by an independent subagent that has not seen the tests, and owner picks from a
list written by an independent subagent. Bad cases chosen by the §6.2 seed (the `mutate` sample of §14, the
corrupted checkpoint bit of §13.6) are not author-chosen.

Symbols (distinct names replace the overloaded symbols of design v1):

| Symbol | Meaning |
|---|---|
| f_clk | clock frequency; every rate is given at 50 MHz and at the approved 40 MHz fallback |
| M(c) | the 13-bit recorded pin quantity in cycle c (§2.3) |
| OP(c) | the host operation bus in cycle c: {valid, type, addr, data} (§2.5) |
| CNT(c) | the 32-bit boundary cycle counter in cycle c (inside the boundary) |
| R | reset-release cycle: the first cycle with `rst_sync` deasserted; CNT(R) = 0 |
| b | BOOT start cycle (§8.5) |
| e | end cycle of a tape: the first cycle not covered by it (§8.3) |
| c_o | overflow cycle (§8.4) |
| P_cp | checkpoint period exponent, 8–15; P_STREAM and P_BOOT are its two record-control registers |
| W | trace width, 1, 2 or 4 data lines |
| k_trace | trace divider exponent; one beat lasts 2^k_trace cycles |
| ρ | W / 2^k_trace, the trace capacity in 16ths of a word per cycle |
| S_rec | record SRAM depth in 16-bit words (512 or 256, second freeze) |
| PCW | PC width: 8 (program storage 1 × 256x16 per core, approved 2026-10-03, `docs/plans/2026-10-03-storage-decision.md`; the 2 × 64x16 candidate with PCW 7 is excluded) |
| FF queue | the 12-word flip-flop queue of the recorder (staging registers and 4×16 buffer, §9.2) |
| chain | FF queue + record SRAM: in STREAM the FF queue and the SRAM FIFO (words written but not yet read by the trace port); in BOOT the FF queue and the REC_WCNT words already in the SRAM (§9.2) |

Cycle notation follows the *Programmer model* §1.8: cycle c is the interval between clock edges c and c+1;
a register written in cycle c holds its new value from cycle c+1.

---

## 2 What is recorded

### 2.1 The replay boundary [F1]

**Inside** (design v1 §3.2): the 3 cores including their program SRAMs, the shadow unit (core0 only), the
crossbar, the readback delay, the event flags, all configuration, the scrub controller and the 32-bit cycle
counter. The boundary is a single-clock synchronous machine:

  state(t+1) = f(state(t), M(t), OP(t))

**Outside:** both synchronizer stages (the first is the only possible metastable point), host_if shift and
frame state, the recorder, the MISR, the record SRAM and the trace port, including the TRACE/FRAME legs of
the `uo_out` multiplexer. On a `uo_out` pad whose select is 15–19 (FRAME, TRACE[0]–TRACE[3], §10.1) the
boundary drives 0; the multiplexer leg outside the boundary substitutes FRAME or TRACE, reading the select
over a read-only path (R-d). T3's structural script counts that leg as part of the trace port, and the MISR
(§6.2) and R1's per-cycle pad compare see the boundary's 0. (Placing these legs outside is a reading of
design v1 §3.2, which puts the crossbar inside and the trace port outside; the drive-0 rule is [BL]; both
were confirmed at A1 (owner ruling 2026-10-04, A1 proposal row H), B.2 #9.)

This list is the definition used by the gates. It supersedes every other list of "what Ditto covers".

### 2.2 Boundary rules [F1]

| Rule | Statement |
|---|---|
| R-a | Every boundary flip-flop has an asynchronous reset (R+C: asynchronous `RESET_B` plus a synchronous clear on the same `rst_sync` net; design v1 §3.9). |
| R-b | After reset the scrub controller clears every boundary SRAM (the three program macros). The record macro is outside the boundary, written before it is read, and not scrubbed. |
| R-c | Pins enter the boundary only through the 2-stage synchronizers; the record point is after the synchronizer; top-level `ui_in`/`uio_in` fan out only into synchronizer stage 1. |
| R-d | Every host action that changes boundary state is an OP. Read-only paths reach no clock enable or write enable of a boundary storage element and no SRAM MEN/REN. |
| R-e | One clock, no gated clocks, no scan chain. The host SCK is oversampled, not used as a clock. |

The recorder reads boundary state (the cycle counter, the PCs, the pad outputs, the crossbar selects) only
over read-only paths; R-d applies to it like to host_if.

### 2.3 The recorded pin quantity M [BL]

**V** is the 13-bit value of the external inputs after the 2-stage synchronizers. Pad to V is always 2
cycles (P3 [F1]).

**Bit order** of V and M, and the meaning of pin codes 0–12 in §5.2:

| M bit / pin code | Pad |
|---|---|
| 0–4 | `ui_in[0]`–`ui_in[4]` |
| 5–12 | `uio_in[0]`–`uio_in[7]` |

`ui_in[7:5]` belong to host_if and are not in V. `uo_out` is output only and is never an input source.
The same index is used by the vpin input selects (*Pins and crossbar*).

**Self-drive mask.** For each `uio` pad u, sd_u(c) = 1 iff the chip drives pad u push-pull in cycle c, i.e.
its pad output enable after all gating (crossbar, DRIVE/SHADOW, LISTEN, P8) is 1 and its selected source is
not an open-drain vpin. This includes ATTN and TRIG_OUT when they are routed to `uio` (P8 as amended by S1).
The mask is sd delayed by 2 cycles through the readback stages inside the boundary
(*Timing contract* §3.11): mask_u(c) = sd_u(c−2). For `ui_in[4:0]` the mask is 0.

**Recorded quantity.** M(c) = V(c) AND NOT mask(c).

A core reading a pad it drives push-pull sees its own output through the 3-cycle on-chip readback delay
(output register + 2 flip-flops, the same length as pad → 2-stage synchronizer; λ = 3). That value and the
mask are functions of boundary state, so the masked bits are not recorded and are rebuilt by replay. Open-
drain pins, pins with OE = 0 and pins checked in SHADOW are always recorded.

### 2.4 Mask alignment around OE changes [BL]

The table is identical to the one in the *Timing contract* §3.11.2 (that chapter is normative for timing;
this one for what is recorded). A push-pull pad; an instruction retires in cycle c; ext(k) is the external
level during cycle k; VIS is the core-visible value (*Programmer model* §1.5).

OE 0 → 1 (for example SETX with value y):

| Cycle | pad OE | sd | mask = sd(c−2) | V | VIS | M |
|---|---|---|---|---|---|---|
| c | 0 | 0 | 0 | ext(c−2) | ext(c−2) | V |
| c+1 | 1 | 1 | 0 | ext(c−1) | ext(c−1) | V |
| c+2 | 1 | 1 | 0 | ext(c) (edge c+1 samples before the pad turns) | ext(c) | V |
| c+3 | 1 | 1 | 1 | y | readback = y | 0 |
| c+4 … | 1 | 1 | 1 | y | y | 0 |

OE 1 → 0 (last driven value y):

| Cycle | pad OE | sd | mask | V | VIS | M |
|---|---|---|---|---|---|---|
| c | 1 | 1 | 1 | y | y | 0 |
| c+1 | 0 | 0 | 1 | y | y | 0 |
| c+2 | 0 | 0 | 1 | y (edge c+1 still sees the driven pad) | y | 0 |
| c+3 | 0 | 0 | 0 | ext(c+1) | ext(c+1) | V |

- A value flip x → y with OE held at 1 never shows in M (M stays 0).
- A crossbar change on a `uio` select written by an OP in cycle h behaves as above with c = h.
- LISTEN: when VIS of `ui_in[4]` first shows the LISTEN-active level in cycle t, every `uio` OE falls in
  cycle t (the gate is combinational) and the masks fall in t+2. From t+2 every `uio` is recorded.
- **T1** is proved with this mask (the recorder uses the delayed mask, never the current OE).
- **P8 and F-PASSIVE re-check** (against the delayed mask, not the current-cycle mask used before design v1
  r2): both constrain `uio_oe`, `uio_out` and `uo_out` in the same cycle. These outputs depend on the vpin
  registers, the crossbar selects, MODE and VIS of `ui_in[4]`, which is never masked. The readback stages
  feed only VIS and M. So no path exists from the delayed mask to any pad output, and the earlier clearance
  carries over. This is a paper argument. **Obligation:** the P8 and F-PASSIVE proofs include a structural
  check that the four readback stages are outside the cone of influence of `uio_oe`, `uio_out` and `uo_out`;
  a mutant that adds such a path must go red. If P8 as worded fails, the change goes through design v1 §13.

### 2.5 Host operations (OP) and their type code [BL]

**OP** is every host action that changes boundary state. The OP bus is {valid (1), type (3), addr (10),
data (16)}; host_if is its only driver. At most one OP is valid per cycle. There are nine OP classes
(design v1 §3.2). The 3-bit type field holds all nine because two classes are folded into core control.
The codes are those of the *host_if appendix* A.8; a HOST_OP record copies type, addr and data verbatim:

| type | Name | addr[9:0] | data[15:0] | OP classes (design v1 §3.2) |
|---|---|---|---|---|
| 0 | write program | {core[1:0], pc[7:0]} | instruction word | 1 write program |
| 1 | write config | {unit[1:0], 00, a[5:0]} (unit 3 = chip) | value | 2 write config |
| 2 | core control | {unit[1:0], 0000, sub[3:0]} | 0x0000 | 3 start (sub 1), stop (2), single-step (3), reset (4); 4 switch MODE: DRIVE (5), SHADOW (6); 9 clear divergence latch (unit 3, sub 1) |
| 3 | push TX FIFO | {core[1:0], 0x00} | word | 5 push TX FIFO |
| 4 | pop RX FIFO | {core[1:0], 0x00} | 0x0000 | 6 pop RX FIFO |
| 5 | write events | 0x000 | {clear[7:0], set[7:0]} | 7 write events |
| 6 | write register | {unit[1:0], index[7:0]} | value | 8 write register |
| 7 | reserved | — | — | never issued by host_if |

- The mapping from classes to (type, addr) patterns is a bijection, so T2 sees every class.
- Every OP-bus value that host_if never issues, or never issues in the current state, is rejected by the
  boundary if it ever reaches it (OP_REJ ← 1, nothing else changes): the closed list of the *host_if
  appendix* A.8 Totality, among them type 7, unassigned (unit, sub) pairs, a program write to a core that
  is not HALTED, a push into a full TX FIFO and a pop from an empty RX FIFO, in addition to the rejections
  of A.7. During the scrub (R … R + SCRUB_CYCLES − 1) the boundary ignores every OP, OP_REJ included
  (*Timing contract* §3.13.3; L2). The tape format encodes every OP-bus value, so no OP value is
  unrepresentable.
- Effects and latencies of each class: *Programmer model* §1.5, *Timing contract* §3.12.1. Rejections
  inside the boundary (OP_REJ) are reproduced by replay because they depend only on recorded OPs and
  boundary state.

**Not OPs:** read-only commands, record control (RECCFG), MARK, RECCLOSE, ARM and BOOT readback
(design v1 §3.7). MARK, a pair change in RECCFG, RECCLOSE and ARM produce CONTROL records (§5.7). There is
no program-memory readback, because a read would change the program SRAM's DOUT, which is boundary state.
Firmware is checked with the CRC that host_if computes over accepted program writes, plus the design ID.

### 2.6 What is not recorded

- Pads the chip drives push-pull (masked, rebuilt by replay).
- Any internal state and any output. Replay recomputes every output; the MISR (§6) checks them at
  checkpoints.
- MISO, TRACE and FRAME: they are outside the boundary; they are neither recorded nor folded into the MISR,
  and R1 does not compare them.
- Record control, status reads and BOOT readback (they do not change boundary state).

---

## 3 Completeness theorem

### 3.1 Statement [F1]

**Theorem (Ditto completeness, STREAM mode).** Take two runs of chips with the same design ID, both from
reset release. If their tapes are word-for-word identical for every record up to cycle t and contain no
OVERFLOW, then for every cycle s < t the two runs have identical boundary state and identical boundary-driven
outputs.

It is stated publicly as: **there is no third input source.**

### 3.2 Sub-theorems T1–T7 [F1 statements; methods and minimal examples from design v1 §6.4]

| # | Statement | Method | Minimal example (sanity demonstration, not calibration evidence) |
|---|---|---|---|
| T1 | Pin-record completeness: two copies of "synchronizer + visibility rule + pin recorder" with identical self-drive masks; identical pin records (including valid) in every cycle ⇒ identical M in every cycle. | unbounded (k-induction or IC3, 2-copy miter) | two bits change together, only one is recorded |
| T2 | Host-operation completeness: two copies of "host_if + operation recorder" with free SPI inputs; identical operation records ⇒ identical OP. | unbounded, 2-copy miter | POP_RX not recorded |
| T3 | Boundary structure: the boundary's ports are only M, OP, clk and rst_sync; read-only paths reach no clock enable, write enable or SRAM MEN/REN of boundary storage; top-level `ui_in`/`uio_in` fan out only into synchronizer stage 1. | final-netlist structural script | for T3, T6 and T6′ together: one extra wire; a different tie cell; a vpin wired straight to a pad |
| T4 | No silent loss: every record either appears, in order, or an OVERFLOW precedes it; nothing is lost, duplicated or reordered; with a cover "three record kinds in one cycle". | unbounded | overwrite when full |
| T5 | Scrub precedes every read and covers every address of the boundary SRAMs. | BMC (the scrub is finite) | scrub skips one address |
| T6 | Every boundary flip-flop is a `RESET_B` type connected to the reset net. | final-netlist script | see T3 |
| T6′ | The recorder, the MISR and the synchronizer pre-value registers are reset as well (first record and first checkpoint are determined). | final-netlist script | see T3 |
| T7 | The encoder and the OCaml decoder are inverses. | QuickCheck + bounded | pin 13 misread |

How this document makes them precise (no statement is changed):

- **T1** "pin records" are the pin part of each cycle's bundle (§4.4); "valid" is "the cycle has a pin
  record". The mask is the delayed mask of §2.3.
- **T2** "operation records" are the HOST_OP records; every OP-bus value maps to exactly one HOST_OP
  (§5.5). host_if's read-only gating inputs are free inputs in the miter (*host_if appendix* A.11).
- **T4** is observed where the tape leaves the recorder: in STREAM, the word the serializer takes from
  DOUT (§9.3; a word leaves the chain when it is read into DOUT, so T4 also covers that one-word stage); in
  BOOT, where no word leaves the chain (§9.2), the record SRAM: the words written at addresses 0 …
  REC_WCNT − 1, in address order. T4's "every record" means the records of one tape (reading ruling design
  v1 §13 S23b): a tape runs from its RESET record (a BOOT tape from its ARM record) to its TAPE_END or the
  next chip reset (§4.1). A chip reset ends the tape: the records still in the chain then, a word left in
  DOUT included, belong to the ended tape, not to the next one, and end with it, with no OVERFLOW; the ended
  tape has no TAPE_END, and the replay tool reports it as truncated (§8.3, §13.3). ARM ends no tape and
  discards no record: it is refused until the current tape is closed and REC_STAT.CHAIN_EMPTY = 1 (§8.5;
  design change design v1 §13 S23a), so T4 holds for ARM as stated. T4 is a prefix property: in every cycle
  the words delivered so far are, record by record and in order, the records generated so far, up to an
  OVERFLOW after which none is generated; a chip reset ends the run, so the records still in the chain are
  an undelivered suffix of the ended tape, which is how S23b reads them, not a violation. Its lemmas are
  listed in §3.5.
- **T6′** "synchronizer pre-value registers" are both stages of the 13 input synchronizers (reset 0, so
  M(R) = 0, §5.7) and the host_if SCK, CS_n and MOSI synchronizers (reset to SCK 0, CS_n 1 and MOSI 0, the
  idle levels, so release starts no frame). The set T6′'s script checks is: those stages; every recorder
  flip-flop, enumerated from the netlist, not from this list (among them the previous-M register, M-history
  registers, interval counter, the schedule exponent in effect and the count of cycles since ARM (§6.1), the
  closing-sequence progress (§8.3), FF queue, record-SRAM FIFO pointers and count, REC_WCNT, state, OVF,
  REC_CFG0/1 and NWV); every trace-port register; the MISR (§9.6). The host_if synchronizer levels are
  also checked behaviourally by P7's MISO clause (no phantom frame at release, *Programmer model* §2.17).
- **T7** covers the canonical form of §5.8: the decoder accepts exactly the word sequences the encoder can
  produce and returns the recorded (cycle, M, OP, checkpoint) sequence.

### 3.3 Combination and whole-chip sanity check

- T3 + T5 + T6 ⇒ the boundary is a synchronous deterministic machine with no extra input and no undefined
  initial value.
- T1 + T2 + T7, together with the full M after RESET (§5.7), ⇒ both inputs are rebuilt uniquely from the
  tape.
- T4 ⇒ the tape never shrinks silently.
- A whole-chip 2-copy sanity check starts both copies from the **same arbitrary state** (not from reset:
  after reset the first hundreds of cycles are scrub only), with covers showing that OP and fetch are
  reachable within the depth. It is not the main proof. The shadow unit is inside the boundary and is
  covered like everything else.

### 3.4 If an unbounded proof is not reached

If T1, T2 or T4 cannot be proved unbounded, the published theorem is restated as "holds for runs of at most
K cycles", where K is the proved depth, and the shortfall is reported as a finding. The gate never passes
while the material states the unbounded theorem. T1–T4 and R1 are never degraded otherwise.

### 3.5 Obligations this document places on the proofs

T4 is provable unbounded because the transport is specified as a small set of in-order queues with an exact
acceptance rule (§9). The following lemmas are part of the T4 proof and are cited by section:

| # | Lemma | Where it comes from |
|---|---|---|
| L1 | host_if issues at most one host action per cycle; two host actions are at least 4 cycles apart, and any 64 consecutive cycles contain at most 2 host actions (host actions: OPs, MARK, RECCFG, RECCLOSE, ARM) | *host_if appendix* A.3.3; requirement §9.5 |
| L2 | no OP takes effect in cycles R … R + SCRUB_CYCLES − 1 (host_if BUSY; the boundary also ignores OPs during scrub) | design v1 §3.9; *Timing contract* §3.13.3 |
| L3 | no scheduled checkpoint falls in the checkpoint-free window of an origin: the origin cycle R, or b and the four cycles b+1 … b+4 after a BOOT origin | §6.1 |
| L4 | a bundle has at most 8 words, except the BOOT start bundle (9 words), which is written into an empty chain | §4.4 |
| L5 | after accepting a bundle, the chain holds at most CAP − 7 words (the closing reserve) | §9.2 |
| L6 | the FF queue and the record-SRAM FIFO are each in order, never overwrite and never read an unwritten word | §9.2, §9.3 |
| L7 | after the first refused bundle, the chain receives exactly OVERFLOW, CHECKPOINT (forced), TAPE_END, then nothing until the next origin | §8.4 |
| L8 | the closing sequence always fits (it uses the reserve of L5) | §8.3 |
| L9 | the checkpoint schedule survives the counter wrap: at the step CNT = 2^32 − 1 → 0 the recorder keeps the schedule, the sequence field and the P_this/P_next chain (unbounded, k-induction on the counter and checkpoint logic; minimal example: a schedule that breaks at 2^32 − 1 → 0) | §6.1 |
| L10 | an ARM is accepted only in state 2 or 3 with REC_STAT.CHAIN_EMPTY = 1, so it ends no tape and discards no record (design v1 §13 S23a; the state term is a [BL] detail, §8.5) | §8.5; *host_if appendix* A.6.11 |

T4 needs a cover of a cycle carrying a pin record, a HOST_OP and a CHECKPOINT, and a cover of a RECCLOSE in a
cycle whose bundle the acceptance rule would refuse (the tape ends with reason 00, §8.3). T7 needs covers of
pin code 13, of LONG_PIN after an interval ≥ 2048, of a P_cp change, of every CONTROL subtype, and of a BOOT
tape whose CNT is a multiple of 2^P_BOOT in one of b+1 … b+4 (no checkpoint there, §6.1).

BOOT replay places one more obligation, on the H-FREEZE proof (*Timing contract* §3.15.5): the halted-OP
lemma of §8.5 premise 2, proved in the same k-induction. Minimal example: an OP whose effect depends on M
while every core is halted.

---

## 4 Tape model

### 4.1 Words, records and bundles

- The tape unit is a 16-bit word. A **record** is 1–3 words. The recorder emits records only for changes:
  it compares M with the previous cycle's M, and it logs every OP.
- All records of one cycle form that cycle's **bundle**. A bundle is accepted or refused as a whole (§9.2).
- A **tape** starts with an origin record (RESET for STREAM, ARM for BOOT) and, when complete, ends with
  TAPE_END. A tape runs from its origin record to its TAPE_END or the next chip reset (design v1 §13 S23b,
  §3.2). A tape without TAPE_END is **truncated** (a chip reset cut it short; §8.3).

### 4.2 Time

- The **origin cycle** of a tape is R (STREAM) or b (BOOT). Every record has a cycle number relative to the
  origin, and the decoder tracks absolute cycles without limit.
- CNT, the boundary's 32-bit cycle counter, is 0 in R and wraps modulo 2^32 (85.9 s at 50 MHz, 107.4 s at
  40 MHz). The ARM record carries CNT(b), so every record of a BOOT tape also has a known CNT value.

### 4.3 Timed records and intervals [BL]

- Every record except the forced CHECKPOINT is **timed**: it has a cycle.
  - The origin record has the origin cycle. The LONG_PIN records that belong to RESET and ARM (§5.7) are
    part of the origin record.
  - SHORT_PIN, LONG_PIN, HOST_OP, MARK, PAIR, OVERFLOW and TAPE_END carry an **interval**: the number of
    cycles since the previous timed record.
  - A scheduled CHECKPOINT carries no interval; its cycle follows from the schedule of §6.1.
- The forced CHECKPOINT (F = 1) has no cycle of its own. It sits directly before TAPE_END and covers the
  cycles up to e − 1, where e is TAPE_END's cycle (§8.3).
- **No time overflow.** Consecutive scheduled CHECKPOINTs are at most 2^P_cp ≤ 2^15 cycles apart, and the
  first lies at most 2^15 + 4 cycles after the origin (§6.1: a checkpoint that would fall in b+1 … b+4 is
  skipped), so the gap between consecutive timed records is at most 2^15 + 4 = 32 772 cycles (655.44 µs at
  50 MHz, 819.3 µs at 40 MHz). Every interval therefore fits a 16-bit field. SHORT_PIN has an 11-bit
  interval (1–2047); a single-pin change after a longer gap is written as LONG_PIN.

### 4.4 Bundle composition, order and words per cycle [BL]

The bundle of cycle c, while a tape is recording, is the concatenation in this fixed order:

1. **origin record** (only in R: RESET + LONG_PIN; only in b: ARM + 3 LONG_PIN), which replaces the pin
   record of that cycle; **or** the **pin record** of c (0–2 words);
2. the **host record** of c (0 or 1 of: HOST_OP 3 words, MARK 3 words, PAIR 2 words);
3. the scheduled **CHECKPOINT** of c (0 or 3 words).

Closing records (forced CHECKPOINT, TAPE_END, OVERFLOW) are never part of a bundle; they are written by
the closing sequence (§8.3).

Worst-case words per cycle:

| Cycle | Content | Words |
|---|---|---|
| ordinary | LONG_PIN 2 + HOST_OP or MARK 3 + CHECKPOINT 3 | **8** |
| with a pair change | pin 2 + PAIR 2 + CHECKPOINT 3 | 7 |
| R | RESET 3 + LONG_PIN 2 (no OP by L2, no checkpoint by L3) | 5 |
| b | ARM 3 + 3 × LONG_PIN 2 (no host record: ARM is the cycle's host action; no checkpoint by L3) | **9**, written into an empty chain |

The bound "at most 8 words per cycle" of design v1 §3.5 therefore holds in every cycle except the BOOT
start cycle. That cycle is handled by a dedicated rule: ARM is accepted only with REC_STAT.CHAIN_EMPTY = 1,
which implies an empty FF queue (§9.2), and the BOOT tape starts at SRAM address 0 (§8.5); the 9-word
bundle is therefore written into an empty chain and always fits the 12-word FF queue (§9.2). Its words are
still in the queue in the cycles right after it, so L3 also keeps scheduled checkpoints out of b+1 … b+4
(§6.1); with the host spacing of §9.5 the queue then needs at most 11 words there under (CL) (§9.2, §16
item 14). The **drain order** is the bundle order above, then bundle after bundle in cycle order; the FF
queue and the record SRAM preserve it (L6).

### 4.5 Record summary

| Record | Words | Prefix | Timed | Content |
|---|---|---|---|---|
| SHORT_PIN | 1 | 0 | interval 1–2047 | pin code 0–12, or 13 = the configured pair |
| LONG_PIN | 2 | 100 | interval 16 bits | full M |
| HOST_OP | 3 | 101 | interval 16 bits | OP type, addr, data |
| CHECKPOINT | 3 | 110 | scheduled: by schedule; forced: no | 32-bit MISR |
| CONTROL | 2–3 | 111 | yes | RESET, ARM, MARK, OVERFLOW, TAPE_END, PAIR |

---

## 5 Record layouts [BL]

Bit 15 is the MSB. Fields not listed are 0 (must-be-zero); a word with a must-be-zero bit set is illegal.

### 5.1 Prefix code

| Word 0 bits [15:13] | Record |
|---|---|
| 0xx | SHORT_PIN (bit 15 = 0) |
| 100 | LONG_PIN |
| 101 | HOST_OP |
| 110 | CHECKPOINT |
| 111 | CONTROL |

SHORT_PIN needs a 4-bit pin code and an 11-bit interval, so its prefix can only be 1 bit. LONG_PIN's first
word holds the 13-bit M, so its prefix is at most 3 bits. The code is prefix-free and decodes from word 0
alone. Words 1 and 2 of a record are never examined for a prefix: the decoder knows each record's length.

### 5.2 SHORT_PIN (1 word)

```
 15 | 14 13 12 11 | 10 ... 0
  0 |  pin code   | interval
```

- pin code 0–12: M bit (pin code) toggled in this cycle, and no other M bit changed.
- pin code 13: both pins of the configured pair (§5.4) toggled in this cycle, and no other M bit changed.
  Legal only while a pair is configured.
- pin codes 14, 15: illegal.
- interval: 1–2047. Interval 0 is illegal: a pin record is always the first record of its cycle.

### 5.3 LONG_PIN (2 words)

```
word 0:  15 14 13 | 12 ... 0        word 1: 15 ... 0
          1  0  0 |  M[12:0]                interval[15:0]
```

- M is the full new value M(c), not a difference.
- Outside RESET and ARM, interval ≥ 1.
- Inside RESET and ARM the interval word is 0 (§5.7).

### 5.4 Pin-record encoding rule (canonical) [BL]

Let Δ(c) = M(c) XOR M(c−1), and I = c − (cycle of the previous timed record). If Δ(c) = 0 there is no pin
record. Otherwise:

1. popcount(Δ) = 1 and I ≤ 2047 → SHORT_PIN(pin = the index of the set bit, I);
2. else a pair (a, b) is configured, Δ = 2^a + 2^b and I ≤ 2047 → SHORT_PIN(13, I);
3. else → LONG_PIN(M(c), I).

**Same-cycle merge** is the name of this rule for the design v1 §7 G-G calibration: every M bit that
changes in a cycle goes into that cycle's single pin record, either as one LONG_PIN with the full M or as
code 13 for a same-cycle pair flip. The calibration mutant "merge off" encodes only the lowest changed bit
of a cycle and drops the others; R3 (random extra synchronizer delay) must then report a mismatch.

**Pair code 13 is lossless.** It is used only when both pins change in the **same** cycle. Changes in
different cycles, which is common for USB D+/D− (they can cross the threshold about 10 cycles apart), are
two SHORT_PIN records. Flips from different cycles are never merged, and no "both flipped within N cycles"
rule exists.

**Pair configuration.** The pair (a = D+, b = D−) is a record-control setting (REC_CFG1, *host_if
appendix* A.10.3), outside the boundary and not an OP. It resets to "no pair". The **pair setting** is the
effective value, the §5.7 payload: PEN, plus a and b when PEN = 1 (with PEN = 0 the stored PAIR_A and
PAIR_B do not matter). A PAIR record is written, in the cycle of the RECCFG, iff that setting changes while a
tape is recording (§5.7); a RECCFG that leaves it unchanged, for example one that changes only PAIR_A while
PAIR_EN = 0, writes none (C9). A BOOT tape carries the setting in its ARM record. The new setting applies
to pin records from the next cycle; the pin record of the change cycle uses the old one. The decoder
therefore always knows the pair in effect.

**Word cost.** A pin record costs at most max(1, popcount(Δ)) words, plus 1 when a single change follows a
gap of 2048 cycles or more. Over any window, pin words ≤ M-bit changes + records after long gaps.

### 5.5 HOST_OP (3 words)

```
word 0:  15 14 13 | 12 11 10 | 9 ... 0      word 1: data[15:0]      word 2: interval[15:0]
          1  0  1 |   type   | addr[9:0]
```

- type, addr and data are the OP-bus fields of §2.5, copied verbatim. Every value is representable.
- interval = 0 iff the host record follows a pin record of the same cycle; otherwise interval ≥ 1.
- A host record (HOST_OP, MARK, PAIR) is at least 4 cycles after the previous host record (L1). It never
  follows a CHECKPOINT or an origin record with interval 0.

### 5.6 CHECKPOINT (3 words)

```
word 0:  15 14 13 | 12 | 11 ... 0          word 1: MISR[31:16]      word 2: MISR[15:0]
          1  1  0 |  F | header payload
```

Scheduled checkpoint (F = 0):

| Bits | Field |
|---|---|
| [11:9] | P_this − 8: the exponent that scheduled this checkpoint |
| [8:6] | P_next − 8: the exponent that schedules the next checkpoint (§6.1) |
| [5:0] | CNT(c)[P_this + 5 : P_this]: sequence number of this checkpoint modulo 64 (self-check) |

Forced checkpoint (F = 1): payload 0. It appears only directly before TAPE_END.

MISR words: §6.3 (scheduled: MISR through cycle c; forced: MISR through e − 1).

### 5.7 CONTROL

```
word 0:  15 14 13 | 12 11 10 | 9 ... 0
          1  1  1 | subtype  | payload
```

| subtype | Record | Words | Word 0 payload | Word 1 | Word 2 | Timing |
|---|---|---|---|---|---|---|
| 000 | RESET | 3 (+ LONG_PIN) | TAPE_FORMAT = 0x001 | design ID [31:16] | design ID [15:0] | origin R |
| 001 | ARM | 3 (+ 3 LONG_PIN) | pair setting | CNT(b) [31:16] | CNT(b) [15:0] | origin b |
| 010 | MARK | 3 | 0 | host tag | interval | interval |
| 011 | OVERFLOW | 2 | 0 | interval to c_o | — | interval |
| 100 | TAPE_END | 2 | [1:0] reason: 00 RECCLOSE, 01 overflow; [9:2] 0 | interval to e | — | interval |
| 101 | PAIR | 2 | pair setting | interval | — | interval |
| 110, 111 | reserved (illegal) | | | | | |

- **Pair setting** payload: [9] PEN (1 = pair configured), [8] 0, [7:4] a (D+ index), [3:0] b (D− index).
  PEN = 0 ⇒ a = b = 0. PEN = 1 ⇒ a ≠ b and a, b ≤ 12.
- **RESET** is immediately followed by LONG_PIN(M(R), interval 0). The synchronizers are reset, so M(R) is 0;
  the first live pin values (from R+2) are ordinary change records.
- **ARM** is immediately followed by LONG_PIN(M(b−2), 0), LONG_PIN(M(b−1), 0) and LONG_PIN(M(b), 0), in that
  order. The first two are history for BOOT replay (§13.4); the third is M in cycle b.
- **TAPE_END**'s cycle e is the first cycle not covered by the tape. After OVERFLOW its interval is 0
  (e = c_o).
- TAPE_FORMAT identifies this layout. It is 0x001 for the format frozen at A1; any later format change,
  which needs design v1 §13, increments it.

### 5.8 Canonical form and illegal words (T7)

The decoder accepts exactly the word sequences the encoder can produce. It rejects, with the offending word
index:

| # | Rule |
|---|---|
| C1 | A tape starts with RESET (+ its LONG_PIN) or ARM (+ its 3 LONG_PIN). Its TAPE_FORMAT, from the RESET record or, for a BOOT tape, from its container (§13.1), is the decoder's format. |
| C2 | Illegal words: SHORT_PIN with code 14 or 15, with code 13 while no pair is configured, or with interval 0; reserved CONTROL subtypes; must-be-zero bits set; a pair-setting payload violating §5.7. Hence 0x0000 and 0xFFFF are illegal words, so a stuck trace line is detected. |
| C3 | Pin records follow §5.4 exactly: Δ ≠ 0, and a LONG_PIN outside the origin is used only when neither SHORT_PIN form applies. |
| C4 | Intervals: pin records ≥ 1; a host record has interval 0 only directly after a pin record, otherwise ≥ 1, and it lies at least 4 cycles after the previous host record; the LONG_PIN words of RESET and ARM have interval 0. |
| C5 | Scheduled CHECKPOINTs: each lies at the cycle given by §6.1, its sequence field matches, and its P_this equals the previous checkpoint's P_next. The first checkpoint of a STREAM tape has P_this = 12 (the reset value of P_STREAM); the first checkpoint of a BOOT tape has P_this = the P_BOOT of the REC_CFG0 in its container (§13.1), so the first scheduled cycle of either tape is known at its origin. No scheduled cycle inside the tape is skipped: once the next scheduled cycle is known, a timed record beyond it before its CHECKPOINT is illegal. No checkpoint in the checkpoint-free window of §6.1 (the origin cycle R; for a BOOT tape b … b+4: a cycle there with CNT ≡ 0 mod 2^P_BOOT is not a scheduled cycle, so the first scheduled cycle of a BOOT tape is the first such cycle after b+4). |
| C6 | A forced CHECKPOINT is followed directly by TAPE_END; TAPE_END is preceded directly by a forced CHECKPOINT; OVERFLOW is followed directly by a forced CHECKPOINT and a TAPE_END with interval 0 and reason 01. |
| C7 | Nothing follows TAPE_END except a new origin record (a new tape). |
| C8 | At most one host record per cycle, one pin record per cycle, one CHECKPOINT per cycle, in the order of §4.4. |
| C9 | A PAIR record changes the pair setting: its payload differs from the setting in effect (§5.4). |

T7's QuickCheck generator produces random legal record sequences (including every rule above as a boundary
case); the bounded part checks the RTL encoder against the OCaml decoder on random M/OP stimuli.

### 5.9 Decoding procedure (normative outline)

```
state: cycle (absolute, from origin), last_timed, M, pair, P_next_known (option), next_cp (option)
on RESET:  origin := R; cycle := 0; read LONG_PIN(M, 0); pair := none; last_timed := 0;
           next_cp := the cycle with CNT = 2^12 (P_STREAM = 12, C5)
on ARM:    origin := b; CNT0 := CNT(b); pair := payload; read 3 LONG_PIN: hist2, hist1, M; last_timed := 0;
           next_cp := smallest cycle c > b + 4 with CNT(c) ≡ 0 mod 2^P_BOOT (P_BOOT from the container,
           C5; window b … b+4, §6.1)
on SHORT_PIN(p, I):   cycle := last_timed + I; M := M xor bit(p) (p = 13: both pair bits); last_timed := cycle
on LONG_PIN(v, I):    cycle := last_timed + I; M := v;                                       last_timed := cycle
on HOST_OP(t,a,d,I):  cycle := last_timed + I; OP(cycle) := {1,t,a,d};                        last_timed := cycle
on MARK(tag, I), PAIR(s, I): as HOST_OP; PAIR requires s ≠ pair (C9) and sets pair from the next cycle
on CHECKPOINT F=0 (Pt, Pn, seq, misr):
     c := smallest cycle ≥ last_timed with CNT(c) ≡ 0 mod 2^Pt, c outside the checkpoint-free window
          (R; b … b+4, §6.1), and c > last_timed if the previous timed record is a CHECKPOINT
     check seq, check against next_cp; emit (c, misr); next_cp := next multiple of 2^Pn after c
     last_timed := c
on OVERFLOW(I):   c_o := last_timed + I; last_timed := c_o
on CHECKPOINT F=1 (misr): hold misr; expect TAPE_END
on TAPE_END(r, I): e := last_timed + I; emit forced checkpoint (through e − 1, misr); end of tape
M is constant between pin records; OP is idle in cycles without HOST_OP.
```

### 5.10 Worked example (informative; MISR values illustrative)

A STREAM tape of design ID 0x1234ABCD: reset release R; `ui_in[3]` toggles in R+300; every other pin of M
(§2.3), `ui_in[4]` included, is held at 0 throughout (so LISTEN is never active and disabling it changes no
pin record); the host disables LISTEN (write config, chip unit, address 0x05, data 0) in R+1300; the
scheduled checkpoint at CNT = 4096; RECCLOSE in R+5000. The host_if pins `ui_in[7:5]` are not in M and carry
the frames (CS_n idles at 1). Holding `ui_in[4]` at 0 departs from the reference driver, which drives
`ui_in[4]` = 1 from reset (*host_if appendix* A.13.1 step 2, `ui_in` = 0x50); with it the tape would also
carry SHORT_PIN pin 4, interval 2 (0x2002) in R+2, and the `ui_in[3]` record would be 0x192A (interval 298).
Words were generated by a script from the layouts above.

| Words (hex) | Record |
|---|---|
| E001 1234 ABCD | RESET, TAPE_FORMAT 1, design ID |
| 8000 0000 | LONG_PIN, M(R) = 0, interval 0 |
| 192C | SHORT_PIN, pin 3, interval 300 |
| A705 0000 03E8 | HOST_OP, type 1, addr 0x305 = {unit 3, a 0x05}, data 0, interval 1000 |
| C901 5A5A 0F0F | CHECKPOINT F = 0, P_this = P_next = 12, sequence 1, MISR |
| D000 1357 2468 | CHECKPOINT F = 1, MISR through R+4999 |
| F000 0388 | TAPE_END, reason RECCLOSE, interval 904 (from the checkpoint at 4096): e = R+5000 |

---

## 6 Checkpoints and the MISR

### 6.1 Checkpoint schedule [BL]

- A scheduled checkpoint is taken in every cycle c of a recording tape with CNT(c) ≡ 0 (mod 2^P_cp), except
  in the **checkpoint-free window** of the origin (L3): the origin cycle R of a STREAM tape; the BOOT start
  cycle b and the four cycles b+1 … b+4 of a BOOT tape. A cycle of the window with CNT(c) ≡ 0 is not a
  scheduled cycle (its checkpoint is skipped, C5), and the next checkpoint comes at its regular time,
  c + 2^P_cp. R is always such a cycle (CNT(R) = 0); R+1 … R+4 never are, so a STREAM window needs no more
  than R. After b the 9 start words are still in the FF queue; with the window it needs at most 11 of its
  12 words there under (CL) and the host spacing of §9.5 (§9.2, §16 item 14). The recorder keeps a 3-bit
  count of cycles since ARM, saturating once past b+4 so that the window does not reopen, and a compare
  (§9.7); the skip is a function of CNT(b), which the ARM record carries, so the decoder (§5.9) and replay
  recompute it. Because 2^P_cp divides 2^32, the schedule survives the counter wrap.
- **Verifying the wrap.** The wrap needs 2^32 cycles (85.9 s at 50 MHz) and the counter is not
  host-writable, so no ordinary simulation reaches it. It is verified as lemma L9 of the T4 proof (§3.5), by
  k-induction on the counter and the checkpoint-schedule logic (the step CNT = 2^32 − 1 → 0 keeps the
  schedule, the sequence field and the P_this/P_next chain), and on the decoder side by T7's QuickCheck
  generator with BOOT tapes whose CNT(b) lies just below 2^32. It is not a simulation coverage bin: its bin
  (LONG-008) stays formal. The wrap of the boundary counter and of the latch's cycle field (bins LONG-010 and
  LAT-022) was first given to long lockstep runs, a provisional rule approved at A1 with the bin list (`isa.md` D.3 row 32);
  re-decided at W4 (design v1 §13 change record S68), these bins are formal and rest on proofs of the counter wrap and of the latch cycle field (W6 proof list, `isa.md` §6.19), which, like the lockstep runs, concern the boundary and
  the latch and do not judge the recorder. If L9 is
  not proved unbounded, T4 is not unbounded and §3.4 applies: the theorem is restated for runs of at most K
  cycles, K being the depth to which T4, L9 included, is proved. That bound comes from the proof depth, not
  from the wrap: with K < 2^32 the restated claim never reaches the wrap, and the shortfall finding also
  reports the wrap to the owner as an explicit coverage exclusion (as `isa.md` §6.19 does for its bin).
- P_cp ∈ {8, …, 15}; there is no "off" setting. The recorder uses P_STREAM in STREAM (reset value 12) and
  P_BOOT in BOOT (reset value 15). Both are record-control registers (*host_if appendix* A.10.3).
- **Changing P.** A write to P_STREAM or P_BOOT does not move the current schedule. The value in effect for
  the running mode is sampled at each scheduled checkpoint and reported there as P_next; it schedules the
  following checkpoint. The first checkpoint of a tape uses the value in effect at the origin. Hence the gap
  between consecutive checkpoints never exceeds 2^15 (and the first lies at most 2^15 + 4 cycles after the
  origin, §4.3), and every scheduled checkpoint cycle is known to the decoder one checkpoint ahead (C5).
- Period and word overhead (3 words per checkpoint):

| P_cp | Period | 50 MHz | 40 MHz | Words/s, 50 MHz | Words/s, 40 MHz |
|---|---|---|---|---|---|
| 8 | 256 cycles | 5.12 µs | 6.40 µs | 585 938 | 468 750 |
| 12 (STREAM default) | 4 096 cycles | 81.92 µs | 102.4 µs | 36 621 | 29 297 |
| 15 (BOOT default) | 32 768 cycles | 655.36 µs | 819.2 µs | 4 578 | 3 662 |

Every tape has at least one checkpoint: a complete tape ends with a forced checkpoint (§8.3).

### 6.2 Folded quantities [BL]

The MISR folds only boundary-driven quantities, sampled after the output registers, i.e. the values the
chip presents at its top-level ports in cycle c. Every bit of Q(c) is a value of cycle c: the pad fields
are the boundary's outputs during cycle c, and the PC fields are PC(c) as defined in the *Timing contract*
§3.3.4, the value held during cycle c. The fold vector Q(c) has N_Q = 23 + 3·PCW bits
(47 with the approved program storage, PCW = 8, §1.4):

| Q bits (PCW = 8) | Quantity |
|---|---|
| [6:0] | `uo_out[6:0]`; bit j is forced to 0 while `uo_out[j]` selects TRACE[0–3] or FRAME (codes 15–19) |
| [14:7] | `uio_out[7:0]` |
| [22:15] | `uio_oe[7:0]` |
| [30:23] | PC of core0 (registered) |
| [38:31] | PC of core1 |
| [46:39] | PC of core2 |

MISO (`uo_out[7]`), TRACE and FRAME are never folded. Every pad output whose selected source is inside the
boundary is folded: vpins, ATTN, TRIG_OUT and constant 0. The masking of TRACE/FRAME pads uses the crossbar
selects, which are boundary state, so replay applies the same mask.

### 6.3 MISR update and snapshot rule [BL]

- The MISR is a 32-bit register m outside the boundary, in Galois form with the primitive polynomial
  x^32 + x^26 + x^23 + x^22 + x^16 + x^12 + x^11 + x^10 + x^8 + x^7 + x^5 + x^4 + x^2 + x + 1 (the
  IEEE 802.3 CRC-32 generator; primitivity checked by
  `docs/plans/2026-10-04-a1-traversal/scripts/crc32_primitive.py`, output `crc32_primitive.out`):

  ```
  u(c)   = Q(c)[31:0] XOR zero_extend(Q(c)[N_Q−1:32])
  m(c+1) = ((m(c) << 1) mod 2^32) XOR (m(c)[31] ? 0x04C11DB7 : 0) XOR u(c)
  ```

- m starts from 0 at the origin: m(R) = 0 by reset; in the BOOT start cycle b the update uses 0 in place
  of the old value, so the BOOT tape's MISR covers Q from b on as if m(b) were 0. m is updated in every cycle
  while the tape records, and it stops (holds its value) from the end cycle e on.
- **Snapshot rule (chosen): the checkpoint of cycle c carries m(c+1)**, the MISR covering Q of every cycle
  from the origin through c. The snapshot is taken in cycle c itself and written into the FF queue with the
  rest of the bundle; no cross-cycle split exists. A forced checkpoint carries m(e), the MISR through e − 1.
- The fold XORs Q bit j with Q bit j + 32. Like any linear compaction it can alias: two errors in the same
  cycle on paired bits cancel, and multi-cycle aliasing has probability about 2^−32. In simulation R1 also
  compares every boundary-driven pad output in every cycle, so aliasing affects only silicon-side checking.

### 6.4 Coverage

A difference in any folded quantity in any cycle changes the next checkpoint's MISR (up to aliasing). An
internal register that never affects a PC or a pad within the tape is outside MISR coverage by design; the
theorem, not the MISR, covers it.

---

## 7 Design ID [BL]

The design ID is the first 32 bits of the SHA-256 of the Hardcaml source tree, excluding the file that holds
the ID constant. It is computed by a checked-in script:

```
ROOT     = the Hardcaml RTL source tree that generates the netlist (including the shared encoding library)
entries  = for every regular file p under ROOT, except ID_FILE:
               lowercase_hex(sha256(contents(p))) + "  " + relative_path(p, '/'-separated, UTF-8) + "\n"
sort entries bytewise by relative path
digest    = sha256(concatenation of entries)
DESIGN_ID = digest bytes 0..3 as a big-endian 32-bit number
```

- A symbolic link or a non-regular file under ROOT makes the script fail.
- The ID constant is written into ID_FILE before synthesis. The chip reports it in the RESET record and in
  a read-only register (the *host_if appendix* read map).
- Calibration: changing one source byte must change the ID; changing only the ID constant must not; adding
  an empty file must change it.
- The repository keeps a registry `ID → (source commit, TAPE_FORMAT)` for every build that was synthesized or
  recorded (TAPE_FORMAT is the build's constant of §5.7; a BOOT container takes it from here, §13.1).
  The replay tool refuses an ID that is not in the registry and refuses a registry with a duplicate ID.
- Regenerated Verilog is byte-identical to the committed Verilog (gate layer V0), so the ID also pins the
  netlist source.

---

## 8 Recording modes and the tape life cycle

### 8.1 Recorder states [BL]

REC_STAT.STATE (*host_if appendix* A.9, A.10.3), with the transitions below:

| State | Meaning | Left by |
|---|---|---|
| 0 STREAM recording | entered at every reset release | RECCLOSE or overflow → 2 (ARM is refused, §8.5) |
| 1 BOOT recording | entered at an accepted ARM | RECCLOSE or overflow (SRAM full) → 3 (ARM is refused, §8.5) |
| 2 STREAM stopped | the STREAM tape ended (overflow or RECCLOSE) | reset → 0; ARM → 1, once CHAIN_EMPTY = 1 (§8.5) |
| 3 BOOT closed | the BOOT tape ended | reset → 0; ARM → 1 (re-ARM), once CHAIN_EMPTY = 1 (§8.5) |

While a closing sequence is being written, the state already shows its target (2 or 3). REC_STAT also
carries OVF (the current or last tape contains OVERFLOW) and CHAIN_EMPTY (REC_STAT[3], *host_if appendix*
A.9; defined per mode in §9.2: in STREAM every word of the tape has been sent on the trace port, including
the words in DOUT and in the serializer; in BOOT the tape is closed and every word of it is in the SRAM).

### 8.2 STREAM mode

- STREAM starts automatically at every reset release, in cycle R, with the RESET record. The record macro is
  not scrubbed, so recording works immediately.
- The record SRAM is an elastic FIFO between the FF queue and the trace port (§9.3). Words leave the chip
  only through the trace port.
- **The theorem of §3.1 applies to STREAM only.**
- The trace port is off after reset and TRACE/FRAME are not mapped to pads (the crossbar resets to const 0).
  Until the host enables the port and maps the pins, words accumulate in the chain. **Driver sequence for a
  STREAM capture:** after BUSY clears, first RECCFG (TRACE_EN = 1, W, k_trace) and WCFG of the chip output
  selects for TRACE and FRAME, then load firmware. Loading first would put about 3 tape words per program
  word into the chain (768 words per 256-word core) and overflow it. The *host_if appendix* A.13.1 gives
  this sequence.
- STREAM restarts only by chip reset. There is no mid-run STREAM restart: the theorem needs a tape that
  starts at reset release, and a mid-run restart would have no state snapshot.

### 8.3 Ending a tape

A tape ends in one of three ways:

| Cause | End cycle e | Closing sequence | Resulting state |
|---|---|---|---|
| RECCLOSE (host command, STREAM or BOOT) in cycle a | e = a | CHECKPOINT (F = 1, MISR m(e)) + TAPE_END (reason 00, interval e − last timed) | 2 or 3 |
| overflow (§8.4) in cycle c_o | e = c_o | OVERFLOW (interval c_o − last timed) + CHECKPOINT (F = 1, m(e)) + TAPE_END (reason 01, interval 0) | 2 or 3 |
| chip reset | — | none: the tape is truncated | — |

- The end cycle is not covered: records of cycles ≥ e are not written. RECCLOSE is a host action, so no OP
  occurs in cycle a (L1). In the RECCLOSE cycle no bundle is offered to the acceptance rule, so RECCLOSE
  always ends the tape with reason 00, even if the bundle of cycle a would have been refused (cover in §3.5).
- The closing words are not a bundle. The recorder writes them into the FF queue as soon as it has room.
  They always fit, because every accepted bundle leaves 7 words of the chain free (L5, L8): OVERFLOW 2 +
  CHECKPOINT 3 + TAPE_END 2.
- The MISR and the interval counter freeze at e, so the closing words are fixed when the tape stops.
- **RECCLOSE in STREAM** (*host_if appendix* A.6.13) is needed so that every R1 test, including tests
  shorter than one checkpoint period, ends with a checkpoint (design v1 §7 G-G).
- **Truncated tapes.** Only a chip reset truncates a tape. It clears the recorder and the chain (T6′); words
  not yet delivered belong to the ended tape and end with it (design v1 §13 S23b, §3.2), and the delivered
  part has no TAPE_END. The replay tool reports such a tape as truncated and replays it only up to its last
  record, and compares only the checkpoints it contains.
- **ARM ends no tape** (design v1 §13 S23a): it is refused while a tape is recording or
  REC_STAT.CHAIN_EMPTY = 0, so the host closes the recording tape with RECCLOSE and waits for CHAIN_EMPTY
  before ARM (§8.5).

### 8.4 Overflow semantics [BL]

- The **overflow cycle c_o** is the first cycle of a tape whose bundle the recorder refuses (§9.2). A bundle
  is accepted or refused as a whole.
- The records of c_o and of every later cycle are not written. The recorder writes the overflow closing
  sequence (§8.3) and stops. The forced CHECKPOINT carries m(c_o), the MISR through c_o − 1, the last cycle
  replay can reproduce: every folded quantity of cycles < c_o depends only on inputs of cycles < c_o, which
  are all in the tape.
- Replay stops at c_o and reports it. Nothing is ever dropped silently: either a record is in the tape, or
  an OVERFLOW record precedes the place it would have had (T4), or a chip reset ended the tape, which then
  has no TAPE_END (§8.3; T4 covers the records of one tape, which a chip reset ends: design v1 §13 S23b,
  §3.2).
- The recorder stays stopped (state 2 or 3) until a chip reset or an accepted ARM (§8.1, §8.5).
- Any OVERFLOW in an R1 tape makes R1 red (design v1 §7 G-G). "Overflow" is a property of the whole chain
  (FF queue + record SRAM), not of the 4×16 buffer alone.

### 8.5 BOOT mode (boot-segment recording)

BOOT records the first part of a run into the record SRAM, for read-back over SPI, without a trace capture.

**ARM** (host command, not an OP; *host_if appendix* A.6.11):

- Accepted only if the frame is not BUSY, RAN = 0 on every core, i.e. no core has run since the chip
  reset (the *Programmer model* §2.16 defines the cycle in which RAN is set; a frame that is not BUSY also
  implies that the scrub has completed), and the current tape is closed with its chain drained: state 2 or 3
  (the status byte's RECSTOP, §8.7) and REC_STAT.CHAIN_EMPTY = 1 (defined per mode, §9.2: every word of a
  STREAM tape sent on the trace port; every word of a BOOT tape in the SRAM) at the action point (design
  change design v1 §13 S23a). Otherwise host_if refuses it and sets its sticky ARM_REF or BUSY_REF bit,
  outside the boundary; no record is written. This follows the refusal pattern of P5; a refused command is
  well formed, so H2 (illegal commands, design v1 §3.7 as amended by design v1 §13 S11) is not involved.
  The state term matters only in STREAM: in state 1 CHAIN_EMPTY is 0, but in state 0 it can be 1 between
  records, and an ARM accepted there would end the STREAM tape without TAPE_END ([BL], B.2 #4).
- **Host procedure to ARM** (design v1 §13 S23a; *host_if appendix* A.13.1): if a tape is recording (state 0
  or 1), RECCLOSE it (§8.3); wait for REC_STAT.CHAIN_EMPTY = 1; restore the output selects of the pads used
  for TRACE and FRAME during the drain (*host_if appendix* A.13.1); then ARM. A STREAM tape's words leave the
  chain only through the trace port (§9.3), so CHAIN_EMPTY rises in STREAM only while the port is enabled and
  mapped (§10.4); a driver that captures no trace still enables and maps it for this drain. **Drain time** of
  a full STREAM chain, CAP = 12 + S_rec words (§9.2) plus a word in DOUT (525 words at S_rec = 512): the port
  sends one word every 16/W · 2^k_trace cycles, C = f_clk · W / (16 · 2^k_trace) words/s (§9.3, §10.3), so
  the drain takes 525 · 16 · 2^k_trace / W cycles, plus at most one word time for a word the serializer is
  already sending. That is 8 400 cycles, ≈ 0.17 ms at 50 MHz and ≈ 0.21 ms at 40 MHz, at the reset
  configuration (W = 4, k_trace = 2, §10.1); 4 200 cycles, ≈ 0.08 ms and ≈ 0.11 ms (84 µs, 105 µs), at W = 4,
  k_trace = 1; and up to 1 075 200 cycles, ≈ 22 ms and ≈ 27 ms (21.5 ms, 26.9 ms), at the slowest legal
  configuration (W = 1, k_trace = 7). The driver drains with W = 4 and 1 ≤ k_trace ≤ 2 (*host_if appendix*
  A.13.1; k_trace ≥ 1 on silicon, §10.1). With S_rec = 256 (269 words) every figure is about half.
- Accepted in cycle a (the ARM action point): the BOOT start cycle is **b = a**. At edge b+1 the recorder
  resets the SRAM write address to 0, restarts the MISR from 0 (§6.3), switches to P_BOOT (no scheduled
  checkpoint in b … b+4, §6.1) and writes the BOOT start bundle: ARM (CNT(b), pair setting) + LONG_PIN of
  M(b−2), M(b−1), M(b). The recorder keeps M(c−1) and M(c−2) in two history registers at all times (outside
  the boundary, reset by T6′). ARM discards no record: every word of the previous tape has been sent
  (STREAM) or is in the SRAM as a complete tape (BOOT), so T4 holds for ARM as stated (§3.2).
- **re-ARM** is allowed under the same precondition, so only from state 3 (a BOOT tape still recording is
  closed with RECCLOSE first). It starts a new BOOT tape at SRAM address 0. The previous BOOT tape is
  complete (it ends with TAPE_END), every record of it has appeared in the SRAM, where T4 observes a BOOT tape
  (§3.2), and it has been readable with RDBOOT in state 3 (Read-back below); the new tape overwrites it from
  address 0, so a host that wants it reads it back before the re-ARM. In practice re-ARM is only possible
  before any core has started.

**Recording:** exactly as STREAM, except that the SRAM is written linearly from address 0, nothing is read
from it, the trace port takes no word (§9.3; the serializer is idle at an accepted ARM and stays idle),
and the chain capacity is S_rec (the whole tape must end up in the SRAM).
The BOOT tape stops when full (overflow closing sequence, reason 01) or on RECCLOSE, then REC_STAT.STATE = 3
and REC_WCNT gives the number of words written. It never wraps.

**Read-back** (RDBOOT, *host_if appendix* A.6.14): allowed only in state 3 with CHAIN_EMPTY = 1 (the closing words are in the SRAM; design v1 §13 S82), only for addresses below
REC_WCNT (the macro's DOUT and unwritten words are undefined, so nothing else is ever returned).

**Premises of BOOT replay** (design v1 §3.5; these do not extend the theorem, which is STREAM only):

1. **H-FREEZE** [F1, k-induction; design v1 §6.4 as amended by design v1 §13 S6]: for every cycle t, if
   every core is HALTED in t, the post-reset scrub has completed and no OP occurs in t, then boundary state
   in t+1 equals boundary state in t, except: the cycle counter; the V-dependent previous-value registers
   (VIS_PREV, and the self-drive OE readback stages SD, which depend on V through LISTEN); the readback value
   stages (the 2-cycle pad-output delay, constrained by P3); and the TRIG_OUT pulse registers in cycles in
   which they are non-zero (they return to 0 within 2 cycles). The NCO, the T prescaler and packet-mode
   receive are frozen. *Programmer model* §2.18.3 states it for the proofs.
2. **Halted-OP lemma** [BL; an obligation of this document (§3.5) on the H-FREEZE k-induction of the
   *Timing contract* §3.15.5, proved together with it]: for every cycle t in
   which every core is HALTED and the post-reset scrub has completed, the boundary state in t+1 outside the
   H-FREEZE exempt set depends only on the boundary state in t outside that set and on OP(t), not on M.
   Under the BOOT precondition (RAN = 0 on every core, so no core has run since the chip reset) every
   pre-ARM cycle after the scrub meets these premises, with or without an OP; together with H-FREEZE the
   lemma lets replay apply the logged OPs at any spacing that host_if can produce (≥ 4 cycles, L1) and with
   arbitrary M (§13.4).
3. **Depth-2 lemma** (under the BOOT precondition): in cycle b every V-dependent boundary register is a
   function of the non-V-dependent boundary state (everything outside the list below, rebuilt from the log
   and CNT(b), §13.4) and of M(b−2), M(b−1) and M(b). The complete list is in the *Programmer
   model* §2.18.2: the per-pin edge history VIS_PREV (13 bits) and the readback OE stages SD (16 bits,
   depth 2 in M[4], through LISTEN). Without the precondition the lemma is false: VIS_PREV(b) = VIS(b−1),
   and VIS(b−1) uses the self-drive mask of b−1, which depends through LISTEN on M[4](b−3), outside the ARM
   snapshot. With RAN = 0 on every core, no vpin latch is 1 and ATTN and TRIG_OUT are 0 in cycles
   b−3 … b, so every self-driven pad reads back 0 (RB_OUT ≡ 0); a masked bit of M is 0 as well, so
   VIS(c) = M(c) whatever the mask, and VIS_PREV(b) = M(b−1) (depth 1). This premise (RAN = 0 on every
   core ⇒ RB_OUT ≡ 0 on every self-driven pad in b−3 … b) is proved together with H-FREEZE. The readback
   value stages and the TRIG_OUT pulse registers do not depend on V; with RAN = 0 only an OP changes them,
   they settle within 2 cycles after it, and an ARM frame follows any earlier OP by at least 64 cycles.
   Every register added to the list must have depth ≤ 2 under the BOOT precondition, or the ARM snapshot
   must grow.
4. The host's log of every frame since the last chip reset, in order (it has no cycle numbers; entry format
   §13.1). The driver keeps it (*host_if appendix* A.13.1).

The ARM record's CNT(b) and three M values, together with 1–4, determine state(b) exactly (§13.4).

### 8.6 Record-control commands (not OPs)

Normative semantics here; command bytes and register layout in the *host_if appendix* A.6, A.10.3.

| Command | Effect | Record | When refused |
|---|---|---|---|
| RECCFG | writes REC_CFG0 (TRACE_EN, W, k_trace, P_STREAM, P_BOOT) and REC_CFG1 (pair) | PAIR, in the command cycle, iff the pair setting (§5.4: PEN, plus a and b when PEN = 1) changes while a tape records | never (illegal values: the command is illegal and writes nothing) |
| MARK tag | — | MARK with the 16-bit tag | when no tape is recording (MARK_REF) |
| RECCLOSE | ends the recording tape (§8.3) | forced CHECKPOINT + TAPE_END | when no tape is recording (BOOT_REF) |
| ARM | starts a BOOT tape (§8.5) | ARM + 3 LONG_PIN | BUSY (BUSY_REF); RAN = 1 on some core, a tape recording (state 0 or 1) or CHAIN_EMPTY = 0 (ARM_REF; design v1 §13 S23a) |
| RDBOOT | reads the closed BOOT tape | — | state ≠ 3 or CHAIN_EMPTY = 0 (design v1 §13 S82; no error bit: a read command sets none, design v1 §13 S17; *host_if appendix* A.6.14) |

Effect timing: P changes take effect as in §6.1; TRACE_EN, W and k_trace take effect at the next word
boundary of the trace serializer (never inside a word); the pair from the next cycle (§5.4). RECCLOSE,
MARK, ARM and RECCFG are host actions for L1.

### 8.7 What the host sees

The status byte's RECSTOP bit (states 2 and 3), REC_STAT (STATE, OVF, CHAIN_EMPTY), REC_WCNT, and read-back
of REC_CFG0/1. These reads do not interfere (H3 in the reading of design v1 §13 S17; *host_if appendix*
A.11): a read frame issues no OP, takes no host_if-local action and writes no host_if register other than
the frame state and the pin-only registers (synchronizers, edge detection), and a refused RDBOOT sets no
error bit. Toward the recorder only an accepted RDBOOT acts, and only by reading the record SRAM. Two
identical reads return the same bytes only if nothing they read changed between them; REC_STAT, for
example, changes while a tape records.

---

## 9 Recorder datapath [BL]

### 9.1 Structure

```
 M(c) (after sync and mask) ─┐
 OP(c) ──────────────────────┤  encoder: pin record, host record, scheduled checkpoint,
 CNT(c), P, pair, MISR ──────┘  origin and closing records          (≤ 8 words per cycle; 9 at b)
                                   │
                                   ▼
            FF queue: 12 × 16 flip-flops, in order, multi-word write at the tail
            (the source-side staging of one worst-case bundle, 8 words, plus the 4×16 buffer)
                                   │  1 word per cycle when the SRAM port is free
                                   ▼
            record SRAM (S_rec × 16, single port): STREAM elastic FIFO / BOOT linear buffer
                                   │  1 word per 16/W · 2^k_trace cycles (STREAM only)
                                   ▼
            trace serializer → TRACE[W−1:0], FRAME → crossbar → uo_out
```

### 9.2 FF queue and acceptance rule

- **FF queue:** 12 words. Design v1 §3.5 names two parts: source-side staging registers that must hold one
  worst-case bundle (8 words) and a 4×16 buffer that absorbs single-port conflicts (4 words). They are one
  circular queue: a bundle's words go to consecutive tail positions in bundle order, the head is written to
  the SRAM, and order is kept across cycles. Any implementation is allowed if its accept/refuse decision in
  every cycle equals this rule's.
- **Chain capacity:** CAP = 12 + S_rec in STREAM; CAP = S_rec in BOOT.
- **Chain occupancy** o, per mode: in STREAM, o = q + the SRAM FIFO count, and a word leaves the chain when
  the trace port reads it into DOUT (§9.3); in BOOT, o = q + REC_WCNT, and no word ever leaves the chain
  (every word of the tape stays in the SRAM, so CAP binds and a full SRAM is refused, §8.4).
- **CHAIN_EMPTY** (REC_STAT[3]) is not "o = 0". In STREAM it is 1 iff no closing word is waiting for the FF
  queue, q = 0, the SRAM FIFO count is 0, NWV = 0 and the serializer is idle (§9.3), i.e. every word of the
  tape has been sent on the trace port. In BOOT it is 1 iff the tape is closed (state 3), every closing word
  has entered the FF queue and q = 0, i.e. every word of the tape is in the SRAM and REC_WCNT is final. It is 0
  in every other case. ARM is refused while it is 0 or a tape is recording (§8.5).
- **Acceptance rule.** In cycle c let n = |B(c)|, q = FF-queue occupancy at the start of c, h = 1 if the
  queue head is written to the SRAM in c, o = chain occupancy at the start of c, and r = 1 if a word leaves
  the chain in c (a trace read in STREAM; r = 0 in BOOT). B(c) is accepted iff

  n ≤ 12 − q + h  and  o − r + n ≤ CAP − 7.

  An empty bundle is always accepted. The origin bundle is always accepted, evaluated with q = o = h = r = 0:
  the chain is empty in R (reset); ARM is accepted only with CHAIN_EMPTY = 1 (§8.5), so in b the FF queue is
  empty and, after a STREAM tape, so is the SRAM FIFO, and the BOOT tape's chain starts empty at the edge that
  writes the BOOT start bundle (write address 0; after a closed BOOT tape its words, all in the SRAM, belong
  to that tape); and 9 ≤ 12 and 9 ≤ S_rec − 7.
- **Refusal** of a non-empty bundle is the overflow of §8.4.
- The inputs of the rule (q, h, o, r) do not depend on the bundle, so there is no combinational loop.
- **Cluster premise (CL).** Under the following conditions the FF-queue term never refuses a bundle while
  the SRAM has room, also in the first cycles after a BOOT origin, whose 9 words are then still in the
  queue (there L3 keeps scheduled checkpoints out of b … b+4, and (i) also needs the first host action after
  the ARM at b+12 or later, which §9.5 gives; peak 11 of 12 words, §16 item 14): (i) host actions as in L1
  (≥ 4 cycles apart, ≤ 2 in any 64 cycles); (ii) scheduled checkpoints at least 256 cycles apart; (iii) at
  most 4 pin words in any 8 consecutive cycles; (iv) SRAM reads as §9.3 issues them: a read needs NWV = 0,
  so every read after the first follows the take of the word read before it, and takes are at least
  16/W · 2^k_trace ≥ 4 cycles apart; hence two
  reads are at least 2 cycles apart (the first two after an idle serializer: read, take, read) and the first
  and third of any three consecutive reads are at least 16/W · 2^k_trace + 2 ≥ 6 cycles apart (true for
  every W and k_trace, including the simulation-only k_trace = 0). Under (i)–(iv) the queue's long-run input
  (≤ 0.61 word per cycle) stays below its drain (≥ 0.75 word per cycle: in the long run at most one take,
  so one read, per 4 cycles). Peak occupancy (derived by exhaustive search over all input sequences of
  16 cycles that satisfy (i)–(iv), starting from an empty queue and any serializer state, with the
  serializer at 4 cycles per word and every read and take free to be withheld, which covers every W and
  k_trace; part 4 of the §12.2 script, where 32 cycles give the same peak and the former premise "at most
  one read in any 4 consecutive cycles" gives the same three figures): **11 of 12 words**. Examples:
  8 words in cycle c (LONG_PIN + HOST_OP + CHECKPOINT); a read and 2 more pin words in c+1 (10); the second
  host record of an XFER pair in c+4 (10); a read in c+5 (10); 2 pin words in c+8 and 2 more with a read in
  c+9 (11) (reads every 4 cycles: a back-to-back serializer at 4 cycles per word). Or, with the 2-cycle
  read pair of an idle serializer: a host record in c (3); reads in c+1 and c+3, 2 pin words in c+3 (4);
  LONG_PIN + HOST_OP + CHECKPOINT in c+4 (11). With host actions only 2 cycles apart the peak is exactly 12;
  with adjacent host actions a bundle can be refused (13 words would be needed). Every scenario of §11 meets
  (iii): UART and SPI pins change at most once per 8 cycles; at ≤ 400 kHz an I2C bus has at most one SCL
  edge and one SDA edge in any 8 cycles (SCL levels last ≥ 0.6 µs, 30 cycles), each 1 word per pad, and
  the on-chip I2C demonstration records each wire on 2 pads (≤ 4 words); USB D+/D− contribute ≤ 2 words per
  bit transition, and transitions are ≥ 26 cycles apart. Peak
  FF-queue occupancy is also measured per scenario in the model-level record/replay (§12.2).

### 9.3 Record-SRAM FIFO and port arbitration

- **STREAM:** circular FIFO with a write pointer, a read pointer and a count (0 … S_rec). **BOOT:** linear
  buffer, write address 0 … S_rec − 1; REC_WCNT = number of words written.
- **One access per cycle.** In each cycle, in priority order:
  1. **read**, if STREAM (state 0 or 2), the trace port may consume (TRACE_EN = 1 and the mapping
     interlock of §10.4 holds), the serializer's next-word register is empty (NWV = 0, below), and the FIFO
     is not empty;
  2. **write** of the FF-queue head, if the queue is not empty and the SRAM is not full;
  3. idle.

  RDBOOT word reads (state 3, *host_if appendix* A.6.14) are outside this order because they never meet a
  write. State 3 shows as soon as the closing sequence starts (§8.1); at most 12 words are then still in
  the FF queue, plus the ≤ 7 closing words; they fit in the SRAM (§9.2) and, with no trace reads in BOOT,
  are written one per cycle (≤ 19 cycles). An RDBOOT is accepted only if state = 3 when its byte 0 completes
  (*host_if appendix* A.3.3), and its first word read needs the address byte AL, at least 16·D_spi ≥ 128
  cycles later.
- **Port use** of the record macro (same form as the program-macro table, *Timing contract* §3.3.3):

  | Cycle type | MEN | WEN | REN | ADDR | DIN |
  |---|---|---|---|---|---|
  | rst_sync asserted | 0 | 0 | 0 | don't care | don't care |
  | read (STREAM, priority 1) | 1 | 0 | 1 | read pointer | don't care |
  | write of the FF-queue head (priority 2) | 1 | 1 | 0 | write pointer (STREAM) or write address (BOOT) | queue head |
  | RDBOOT word read (state 3, after the closing sequence is written, see above; *host_if appendix* A.6.14) | 1 | 0 | 1 | word address (< REC_WCNT) | don't care |
  | idle | 1 | 0 | 0 | don't care | don't care |

  A write never has REN = 1: under M1, MEN ∧ WEN ∧ REN writes through to DOUT and would overwrite a pending
  next word. Replay does not simulate the record macro (§9.4), so this is checked in RTL and gate-level
  simulation and by T4.
- The macro's DOUT, which holds its value while REN = 0, is the serializer's next-word register. A 1-bit
  **next-word-valid flag NWV** (a recorder flip-flop, reset to 0, §9.6) says whether DOUT holds a word the
  serializer has not yet taken: NWV is set at the edge that ends a read cycle and cleared at the edge that
  ends the cycle in which the serializer takes the word into its shift register. A read is issued only while
  NWV = 0, so a read and a take never fall in the same cycle. A read moves one word out of the chain.
  Takes are at least 16/W · 2^k_trace ≥ 4 cycles apart (≥ 8 on silicon at W = 4; take timing below), and
  the read after a read waits for the take of the word read. Reads are therefore at least 2 cycles apart
  (after an idle serializer: read in r, take in r + 1 at the earliest, read after the take), the first and third of any three
  consecutive reads are at least 16/W · 2^k_trace + 2 cycles apart, and back-to-back words are read
  exactly 16/W · 2^k_trace cycles apart. The FF queue absorbs every write deferred by a read (§9.2, (CL)
  premise (iv)).
- **Take timing.** The serializer takes the word in DOUT (NWV = 1) into its shift register in cycle t iff the
  recorder is in STREAM (state 0 or 2), the trace port may consume in t (TRACE_EN = 1 and the mapping
  interlock of §10.4) and t is the last cycle of a beat (L1283): of the last beat of the word the serializer
  is sending or, when it is idle, of an idle beat (idle beats continue the beat grid of the last take, 2^k_trace cycles of that take's k_trace; before the first take after reset each idle cycle ends a beat; W7-137, owner Q22). ARM resets none of DOUT, NWV and the serializer; it is accepted only with CHAIN_EMPTY = 1
  (§8.5), so after a STREAM tape NWV = 0 and the serializer is idle at ARM (no word is cut and none is left
  in DOUT); in BOOT (states 1 and 3) the serializer takes no word, so an RDBOOT read into DOUT is never
  sent, also after a re-ARM, and NWV is cleared by the next chip reset (§9.6). W and k_trace are those in
  effect at the take (§8.6). Beat j of the taken word occupies cycles t + 1 + j·2^k_trace …
  t + (j+1)·2^k_trace (j = 0 … 16/W − 1); the serializer is idle from the cycle after the last beat until
  its next take, also when TRACE_EN has just risen. Back-to-back words therefore follow with no idle cycle,
  and h, r, the overflow cycle c_o and the peak occupancies are fixed cycle by cycle (§9.2, §12.2).
- Read priority makes the trace capacity exact: whenever the chain is not empty, the port delivers
  f_clk · W / (16 · 2^k_trace) words per second.
- The recorder never reads an SRAM word it has not written (L6).

### 9.4 Record SRAM macro

| Item | Value |
|---|---|
| Macro | `RM_IHPSG13_1P_512x16_c2_bm_bist` (working assumption); `RM_IHPSG13_1P_256x16_c2_bm_bist` is the other candidate (second freeze, §12.8) |
| Size | 236.8 × 191.34 µm (512x16); 236.8 × 118.78 µm (256x16) |
| Placement | right end of the macro row along the bottom edge. With the approved program storage (1 × 256x16 per core, `docs/plans/2026-10-03-storage-decision.md`) the chip has 4 macros, which fit one row (P0② layout). The 2×64x16 program-storage candidate, whose 7 macros (1,657.6 µm, wider than the 1,283.52 µm core) needed two rows, is excluded. |
| Slow-corner DOUT | ≤ 6.56 ns (512x16), ≤ 5.30 ns (256x16) |
| Tie-offs | `A_BM = 16'hFFFF` (if tied to 0, writes fail silently), `A_BIST_EN = 0`, other BIST pins 0, `A_DLY = 1` |
| Address hold | slow corner 0.17–1.38 ns for both the 512x16 and the 256x16 macro (`*_slow_1p08V_125C.lib`, IHP-Open-PDK `2bbec755`; `docs/plans/2026-09-28-p0-sram-probe-plan.md` §1.2); fast corner −0.01–0.64 ns (A_ADDR hold_rising, fast_1p32V_m55C liberty in `probe/sram/macros/`, byte-identical to PDK `2bbec755`), with the P0② fast-corner hold WS 0.102/0.109 ns and 0 violations; met with delay cells |
| Contents | not reset, X at power-up, not scrubbed; outside the boundary; written before read |

In Cyclesim the macro is not simulated; the replay model contains only the boundary, and the recorder is
checked in RTL and gate-level simulation and by T4/T7.

### 9.5 Requirement on host_if: action spacing

Two host actions are at least 4 cycles apart, and any 64 consecutive cycles contain at most 2 of them. The
second condition holds because, apart from the XFER push/pop pair, the action points inside one frame are
tied to successive 16-bit words (≥ 128 cycles apart at D_spi = 8), and the first action point of a frame
lies at or after the end of its header. For the shortest header, 1 byte (ARM, RECCLOSE), that is at least
t_CSH + t_CSW + t_CSS + 7·D_spi = 4 + 8 + 8 + 56 = 76 cycles after the last rising SCK edge of the previous
frame (*host_if appendix* A.2.2 minimums, D_spi = 8); each further header byte adds 8·D_spi. An XFER pop can
follow that edge by 4 cycles, so consecutive host actions other than a push/pop pair are at least 72 cycles
apart, and any 64 consecutive cycles hold at most one such action or one pair. The first holds
because the appendix issues the XFER pop 4 cycles after the preceding push (A.3.3, A.6.8). The pop is a
prefetch commit, and the next MISO word is launched only 16·D_spi cycles later, so the delay costs nothing. With adjacent push and
pop, a checkpoint and 4 pin words in the same two cycles and a read in the second cycle would bring the
FF queue to 13 words and refuse a bundle (§9.2). A spacing of 2 cycles would suffice exactly (peak 12);
4 cycles leave one word of margin (peak 11). After a BOOT origin the peak is also 11, with no scheduled
checkpoint in b … b+4 (L3), because the next host action after the ARM (itself a host action in b) comes
at b+72 or later, no earlier than the b+12 that this figure needs (§16 item 14).

### 9.6 Reset

Every flip-flop of the T6′ set (§3.2: synchronizer stages, recorder, MISR, trace port) is an R+C reset
flip-flop on `rst_sync`. After reset: both stages of the 13 input synchronizers are 0 (M(R) = 0; the first
live V is in R+2, §5.7); the host_if CS_n, SCK and MOSI synchronizers are 1, 0 and 0 (idle, no frame at
release); the chain is empty, NWV is 0 and the serializer is idle; the MISR is 0; the previous-M register and
the M history are 0; REC_CFG takes its reset value (TRACE_EN = 0, W = 4, k_trace = 2, P_STREAM = 12,
P_BOOT = 15, no pair), state 0, and the RESET bundle is written in R.

### 9.7 Area and timing (estimates, UNVERIFIED)

- The r2 area baseline (design v1 §3.12) counts, for the recorder: pin logger 103 FF (previous M 13,
  interval 16, pair 8, staging 32, OP latch 28, state 6), MISR and counter 56, buffer control 117 (including
  the 64-FF buffer), trace port 26, MISR snapshot ≤ 32, readback delay 32.
- This datapath replaces staging, OP latch, MISR snapshot and buffer (156 FF) by the 12-word FF queue
  (192 FF) with a multi-word write path (an 8-input word selector per entry, or an equivalent rotator),
  and adds one M-history register (13 FF). Net: about +50 FF and the write selector, of the order of
  +1 percentage point of D. The checkpoint-free window after ARM (§6.1, revision list L1) adds a saturating
  3-bit count of cycles since ARM (≈ 3 FF) and a compare. The net, window count included, differs between
  the two ends of the r2 baseline: about +53 FF at the high end, and about +84 FF at the low end, which has
  no MISR snapshot (there the queue replaces only staging, OP latch and buffer, 124 FF; `isa.md`
  Appendix D.4). A smaller variant (checkpoint words expanded from a snapshot
  register at the SRAM side, 10-word queue) is noted in §16.
- **When the area is known** (same rule as `isa.md` §6.18.4 and §8.19): at A1 it is a paper estimate. This
  increment is summed with every other W2 increment over the r2 baseline in the consolidated area table of
  `isa.md` Appendix D.4, which is an A1 input; with the r2 upper bound of 52.1 % of D (design v1 §3.12),
  this increment alone already puts the upper estimate above the third-party routed point of 52.48 %
  (`docs/plans/2026-09-29-v5-receipt.md`) on the 6x4 denominator of that table (for 8x4, `isa.md` D.4). The W4–W5 yosys synthesis measures it (design v1 §3.12).
- Timing estimates (slow corner, from the exploration phase): encoder ≈ 3.9 ns, MISR ≈ 3.4 ns, SRAM read to
  trace ≈ 7.8 ns, 16-bit interval counter ≈ 6.7 ns; all below 10 ns at 50 MHz (20 ns). The queue write
  selector adds about one multiplexer level.

---

## 10 Trace port

### 10.1 Pins, width and divider [BL]

- W ∈ {1, 2, 4} data lines TRACE[W−1:0] plus FRAME, i.e. W + 1 `uo_out` pads.
- One beat lasts 2^k_trace cycles; k_trace ∈ 0–7 (REC_CFG0). **On silicon k_trace ≥ 1.** k_trace = 0 moves
  one beat per cycle and toggles at f_clk/2, above the self-imposed limit of f_clk/4 (adjacent edges at
  least 2 cycles apart; design v1 §11 item 8). It is a simulation-only setting: the hardware accepts it, the
  silicon driver never writes it, and runs with it are excluded from the TRACE/FRAME part of the toggle
  check (reading ruling design v1 §13 S21).
- Reset: port off, W = 4, k_trace = 2 (default). The port is enabled by RECCFG; the pads are chosen with the
  crossbar (write-config OP, codes 15 = FRAME, 16–19 = TRACE[0]–TRACE[3]). TRACE and FRAME may go only to
  `uo_out`: they are outside the boundary, and on `uio` a core could read them back.

### 10.2 Word framing [BL]

- A word is sent in 16/W beats, most significant bits first: beat j carries word bits
  [15 − j·W : 16 − (j+1)·W] on TRACE[W−1:0], with TRACE[W−1] the higher bit.
- **FRAME is 1 during beat 0 of every word and 0 otherwise.** No FRAME pulse means idle.
- Idle: TRACE = 0, FRAME = 0. Back-to-back words produce one FRAME pulse per word.
- Each TRACE and FRAME pad changes at most once per beat. With k_trace ≥ 1 adjacent edges are at least
  2 cycles apart; at W = 4 and k_trace = 1 the port sits exactly at the limit.
- A capture device samples each beat and aligns on FRAME = 1. After a lost sample it re-aligns at the next
  FRAME; the words in between are lost and the T7 decoder rejects the tape at that point (0x0000 and
  0xFFFF are illegal words, §5.8).

### 10.3 Word rates

Capacity C = f_clk · W / (16 · 2^k_trace) words/s. Equal ρ = W / 2^k_trace means equal capacity.

| W | k_trace = 0 (simulation only) | 1 | 2 (default) | 3 |
|---|---|---|---|---|
| 4 | 12.5 M / 10.0 M | 6.25 M / 5.0 M | 3.125 M / 2.5 M | 1.5625 M / 1.25 M |
| 2 | 6.25 M / 5.0 M | 3.125 M / 2.5 M | 1.5625 M / 1.25 M | 0.78125 M / 0.625 M |
| 1 | 3.125 M / 2.5 M | 1.5625 M / 1.25 M | 0.78125 M / 0.625 M | 0.390625 M / 0.3125 M |

(words/s at 50 MHz / 40 MHz)

### 10.4 Mapping interlock [BL]

The serializer consumes words only while TRACE_EN = 1 **and** FRAME and each of TRACE[0 … W−1] is selected
by at least one `uo_out` pad. Otherwise the port stays idle and the words stay in the chain, so a missing
pin mapping cannot deliver words onto unconnected wires; the chain fills and ends in OVERFLOW, which is
visible. The check reads the crossbar selects over a read-only path (R-d).

### 10.5 Capture side [expected]

The capture device (for example RP2350 PIO on the Tiny Tapeout board) and the chip's output multiplexer
chain are not verified. The rates of §10.3 at k_trace ≥ 1 are what the chip emits; whether a given board
captures them is checked before publication and is written as expected until then.

---

## 11 Pin budget: capture width × protocol

One row per demonstration scenario. Fixed pads in every row: host SPI on `ui_in[7:5]` and `uo_out[7]`
(MISO); `ui_in[4]` = LISTEN unless the host disables it. M indices from §2.3 (`uio[j]` = M(5 + j)). The
(W, k_trace) for each row come from §12. Recommended trace pads (driver default; any `uo_out` pads work):

| W | TRACE pads | FRAME | `uo_out` left for the scenario |
|---|---|---|---|
| 4 | TRACE[3:0] on `uo_out[3:0]` | `uo_out[5]` | `uo_out[4]`, `uo_out[6]` |
| 2 | TRACE[1:0] on `uo_out[1:0]` | `uo_out[5]` | `uo_out[2]`, `[3]`, `[4]`, `[6]` |
| 1 | TRACE[0] on `uo_out[0]` | `uo_out[5]` | `uo_out[1]`–`[4]`, `[6]` |

With this mapping the Tiny Tapeout UART TX pad `uo_out[4]` stays free at every width. ATTN and TRIG_OUT go
on the free `uo_out` pads or on `uio` (P8 as amended by S1: on `uio` they drive only while LISTEN is not
active).

| # | Scenario | Cores | Protocol pads | `uio` used | Recorded M bits | Capture (§12) | Instruments | Free after capture at W = 4 |
|---|---|---|---|---|---|---|---|---|
| D1 | UART full duplex (G-C UART); peer: the board's RP2350 on the Tiny Tapeout UART pins. An external peer goes on a `uio` pad, or on `ui_in[3]` only after the driver has switched that RP2350 GPIO to input (*Pins and crossbar* §9.12 item 4) | core0 TX, core1 RX | RX `ui_in[3]`, TX `uo_out[4]` | 0 | M3 | W = 4; k_trace = 1 at 3 Mbaud, 2 at ≤ 1 Mbaud | ATTN `uo_out[6]`; TRIG_OUT on a `uio` if wanted | `ui_in[2:0]`, `uio[7:0]` |
| D2 | SPI master (G-C SPI), external slave | core1 | CS_n `uio[0]`, MOSI `uio[1]`, MISO `uio[2]` (OE = 0), SCK `uio[3]` | 4 | M7 (MISO; the others are driven push-pull and masked) | W = 4; see §12.6 for SCK | ATTN `uo_out[6]`, TRIG_OUT `uo_out[4]` | `uio[7:4]`, `ui_in[3:0]` |
| D3 | I2C master (G-C I2C), external slave, pull-ups on the board | core1 | SCL `uio[2]`, SDA `uio[3]`, open drain | 2 | M7, M8 | W = 4, k_trace = 2 | ATTN `uo_out[6]`, TRIG_OUT `uo_out[4]` | `uio[7:4]`, `uio[1:0]` |
| D4 | I2C slave (G-C I2C), external master; slave address in Y (write-register OP) | core1 | SCL `uio[2]`, SDA `uio[3]`, open drain | 2 | M7, M8 | W = 4, k_trace = 2 | as D3 | as D3 |
| D5 | On-chip I2C master ↔ slave; board wiring `uio[2]`–`uio[4]` and `uio[3]`–`uio[5]`, one pair of pull-ups | core1 master, core2 slave | master SCL `uio[2]`, SDA `uio[3]`; slave SCL `uio[4]`, SDA `uio[5]`, all open drain | **4** | M7, M8, M9, M10 (each wire edge is recorded on two pads) | W = 4; k_trace = 2 at 50 MHz, 1 at 40 MHz (400 kHz) | ATTN `uo_out[6]` | `uio[7:6]`, `uio[1:0]` |
| D6 | USB low-speed device (hard gate), packet mode | core1 | D+ `uio[0]`, D− `uio[1]`; push-pull only while transmitting | 2 | M5, M6 while receiving; pair (5, 6) configured for code 13 | W = 4; k_trace = 2 at 50 MHz, 1 at 40 MHz | ATTN `uo_out[6]` | `uio[7:2]` |
| D7 | Shadow check of an external UART transmitter. The peer moves first, so this runs on chip only with RTL INIT (decided at A2, G1: INIT in RTL on condition that its area and timing after the W5 synthesis fit the `isa.md` §8.19 budget, `isa.md` §8.11.1); otherwise record the bus and run offline shadow (§13.5) | core0 SHADOW (CHECK on the TX vpin) | the peer's TX line on `uio[4]` (core0's TX vpin selected there, not driven in SHADOW) | 1 | M9 | as the UART RX row of the same rate | ATTN `uo_out[6]`, TRIG_OUT `uo_out[4]` | rest |
| D8 | Shadow check of an I2C bus (the preregistered-defect demonstration: listening to a third-party I2C master). The peer moves first, so this runs on chip only with RTL INIT (decided at A2, G1: INIT in RTL on condition that its area and timing after the W5 synthesis fit the `isa.md` §8.19 budget, `isa.md` §8.11.1); otherwise record the bus and run offline shadow (§13.5) | core0 SHADOW | SCL `uio[2]`, SDA `uio[3]`, not driven | 2 | M7, M8 | W = 4, k_trace = 2 | TRIG_OUT `uo_out[4]` to trigger an instrument, ATTN `uo_out[6]` | rest |
| D9 | Passive bus monitor with LISTEN active (every `uio` OE = 0, F-PASSIVE (a)) | any, typically SHADOW | the observed lines on `uio` | ≤ 8 | every observed line | the row of the observed protocol with all its lines recorded (USB: "bus monitor" row) | instruments on `uo_out` only | — |
| D10 | Post-freeze protocols of the programmability gate (drawn at A5; ≤ 4 vpins, digital levels): 1-Wire (1 `uio` OD), PS/2 (2 OD), JTAG (TCK, TMS, TDI out; TDO in), SWD (SWCLK out, SWDIO bidirectional `uio`), single-master CAN frame (TX out, RX in), WS2812 (1 out, `uo_out[4]`), LIN slave (1 OD), Manchester (1–2), MDIO C22 (MDC out, MDIO bidirectional), SMBus + PEC (2 OD) | one core | outputs on `uio` or free `uo_out`; bidirectional and OD lines on `uio`; inputs on `uio` or `ui_in[3:0]` | ≤ 4 | inputs, OD and bidirectional lines | W = 4 always fits (≤ 4 vpins); (W, k_trace) from the §12 method at the drawn bit rate | as needed | — |

Notes: in `ASIC_RP_CONTROL` the board's RP2350 drives `ui_in`; external devices are therefore placed on
`uio`, and `ui_in[3]` is used when the RP2350 itself is the UART peer (*Pins and crossbar* §9.12). The
driver's `config.ini` sets `uio_oe_pico = 0` in every scenario.

---

## 12 Reproduction-completeness workspace

### 12.1 Definition

The reproduction workspace is the set of (scenario, rate, f_clk, W, k_trace, S_rec) for which a tape of the
scenario's worst-case traffic contains no OVERFLOW. A configuration is:

- **S (sustained)**: worst-case demand d ≤ capacity C; no overflow for any duration, given (CL) (§9.2);
- **B (burst-limited)**: d > C; the table gives the largest worst-case burst that fits, in whole protocol
  units (rounded down), starting from an empty chain (the chain empties whenever the traffic stays below
  capacity long enough);
- outside the workspace otherwise.

The public "any run" claim is limited to S entries and to bursts within the stated B bounds, for the
traffic of the §12.2 models (UART: 8N1 frames, and transmit messages of even length, §12.3; I2C master: a
stretch timeout of at least 17/2 bit times, §12.2).

**Rounding** (revision list K1): every figure of this chapter that is a guarantee is rounded in the safe
direction: burst bounds (§12.3, §12.5, §12.7) and durations (§12.9) down, upper bounds on utilization (the
"≤" of §12.7) up. The S cells of §12.3 are utilizations rounded to the nearest percent; they are not bounds.

### 12.2 Derivation method

Analytic word rates plus a buffer-absorption model, with 50 MHz and 40 MHz columns and 512- and 256-word
record SRAM:

- **Demand** d = d_pin + 3·r_host + 3·f_clk / 2^P_cp (+ CONTROL words, negligible):
  - d_pin: worst-case M-bit changes per second; one word per change, two when a single change follows a gap
    ≥ 2048 cycles (§5.4);
  - r_host: host OPs per second the scenario needs at its rate (FIFO pushes and pops, and for USB two
    event-flag writes per packet; one 3-word HOST_OP each). The host link bounds it: at D_spi = 8 at most
    2 OPs per 128 cycles (full-duplex XFER), i.e. ≤ 2.34 M HOST_OP words/s at 50 MHz and ≤ 1.875 M at
    40 MHz;
  - checkpoints at P_cp = 12: 36.6 k words/s at 50 MHz, 29.3 k at 40 MHz.
- **Capacity** C = f_clk · ρ / 16 (§10.3).
- **Sustained** iff d ≤ C.
- **Burst.** Starting from an empty chain, a burst at demand d > C overflows after
  T = B_free / (d − C), with B_free = S_rec + 12 − 7 = 517 words (512) or 261 words (256). T is converted
  into protocol units (characters, bytes, transactions) and rounded down: B is the largest burst that fits
  (revision list J-d8, `docs/plans/2026-10-03-isa-revision-list.md` §J).
- **Corroboration.** The model-level record/replay measures each scenario's worst-case word rate, peak
  FF-queue occupancy and peak chain occupancy; a row is kept only if the measurement does not exceed the
  analytic value.
- **Script.** Every cell of §12.3, and the figures that §12.7–§12.9 and TA4 repeat, are computed by
  `docs/plans/2026-10-03-revision-r3/workspace_table.py` (Python standard library only; its output
  `workspace_table.out` beside it). It computes with exact rationals, so a burst that is an exact integer
  is not floored below itself (revision list K3; for example 261·64/3 = 5568). The same script first
  reproduces every cell of the two previous tables from their traffic models (revision r3 at c4ef455: UART
  transmit one character per word, I2C r_host = 2r/9; revision r2: bursts rounded to nearest, I2C
  r_host = r/18), then applies the WP10 response (UART transmit two characters per word, the I2C NACK path).
  Its part 4 is the exhaustive search of the (CL) peak FF-queue occupancy (§9.2), and part 5 the same
  search after a BOOT origin (§16 item 14).

Traffic models per scenario (worst case):

| Scenario | d_pin | r_host |
|---|---|---|
| UART RX at B baud, 8N1 | B (alternating data: one change per bit); 2B if f_clk/B ≥ 2048 | B/10 pops (one character per RX word, because of per-character flags) |
| UART TX at B baud, 8N1 (10 bit times per character; n = 9 needs one character per word, chapter 7 §7.9, and is not covered) | 0 (TX pad driven push-pull, masked) | B/20 pushes (two characters per TX word, q = 2: the reference transmit firmware's packing for n ≤ 8, design v1 §3.7; packing convention in *NCO and timing formulas* chapter 7, link load §10.7.3). That firmware needs ⌊P⌋ ≥ 11 at 8N1 (P = f_clk/B cycles per bit; `isa.md` §7.4.3, count draft C5), which every rate of §12.3 meets (3 Mbaud: P = 16.7 at 50 MHz, 13.3 at 40 MHz); the formal property N1-UART (P = 8) transmits with a one-character-per-word image instead (`isa.md` §10.6.5: the §4.22 direct-pin example, so N1-UART does not cover the bit-engine transmit path) and is not a workspace scenario. Traffic assumption: transmit messages of even length. An odd-length message of k characters costs (k + 1)/2 pushes and two register writes (set and clear Y[2], chapter 7 §7.9) instead of k/2 pushes, 2.5 OPs = 7.5 tape words more per message, which this row does not count (§12.3) |
| UART full duplex, 8N1 | RX + TX | RX + TX: B/10 pops + B/20 pushes (transmit messages of even length, as the TX row) |
| SPI master at SCK = f_clk/D, full duplex | f_clk/D (MISO; SCK, MOSI, CS_n driven push-pull) | 2 per 16 bits (push and pop) |
| I2C master or slave at r | 3r (SCL 2 changes per bit, SDA ≤ 1; both open drain, recorded) | 6r/17, the denser of two paths of count draft C3 (revision list K2). Per byte: one command word pushed and one result word popped, 2r/9. NACK path: a NACKed address-only transfer costs 4 OPs (command push, result pop, ERR_NACK pop, resync push) and lasts at least 34/3 bit times (C3 static cycle counts and host rules: tBUF, tHD;STA, the 9 clocks of the byte, the clock before the STOP), so 4r/(34/3) = 6r/17. The timeout path (3 OPs per transfer) is no denser while the stretch timeout is at least 17/2 bit times. The slave draft C4 needs less: one RX word per byte, one TX reply per read byte, 0x200 once per write, i.e. 2 OPs per address-only write transfer |
| On-chip I2C master ↔ slave at r | 6r (each wire on two pads) | 2 × 2r/9: both cores at 2 OPs per byte; the NACK path with the on-chip slave silent, and a matched address-only transfer (master 2 + slave 2 OPs), give at most 6r/17 |
| USB LS device, transaction bound | ≤ 260 words per worst-case OUT transaction (8-byte all-zero payload: 128 received bit times with one transition each, 2 words per transition, + 2 words per EOP), one transaction per ≥ 159 bit times (106 µs) | ≤ 8 OPs per transaction: clear EV0 and EV4 (one event-flag write), pop the marker word, 4 payload words and the status word, then set EV4 again (host rules of *Bit engine and packet mode* §6.14.4: the host sets EV4 only while the RX FIFO has room for marker + 4 + status = 6 words, as count draft C1, so at FIFO_DEPTH = 8 EV4 must be clear no later than EV0; one event-flag write may clear both) |
| USB LS device, per-bit bound (design v1 §3.5, reference) | 2 × 1.5 M = 3.0 M | as above |
| USB LS bus monitor (both directions from outside) | 3.0 M | 0 |

The USB transaction bound counts only what the device receives: its own transmissions are driven push-pull
and masked, and turnaround gaps, the device handshake and inter-packet gaps carry no received transitions.
The per-bit bound of design v1 §3.5 assumes received transitions in every bit time and is kept as a
reference row.

### 12.3 Workspace table (frozen at A1)

**Frozen at A1 (second freeze; owner ruling 2026-10-04, A1 proposal item 5): the values below, all 390
cells as the §12.2 script reproduces them, with the two traffic premises of §12.1 (UART transmit messages of
even length; I2C stretch timeout of at least 17/2 bit times) - derivation §12.2.** Cells: S with utilization d/C
(nearest percent), or B with the largest burst that fits for S_rec = 512 / 256, rounded down (ch =
characters, B = bytes (I2C: byte times of the bus, 9 bit times each), tx = worst-case OUT transactions;
0 tx: not one whole worst-case transaction fits).
Columns are grouped by ρ; each group lists its (W, k_trace) pairs. The last column is the simulation-only
setting.

#### 12.3.1 f_clk = 50 MHz (checkpoint words 36.6 k/s at P_cp = 12)

| Scenario | pin (M/s) | host (M/s) | d (M/s) | ρ = 2: (4,1), C 6.25 M | ρ = 1: (4,2), (2,1), C 3.125 M | ρ = 1/2: (4,3), (2,2), (1,1), C 1.5625 M | ρ = 1/4: (2,3), (1,2), C 0.781 M | ρ = 1/8: (1,3), C 0.391 M | simulation only (4,0), C 12.5 M |
|---|---|---|---|---|---|---|---|---|---|
| UART RX 3 Mbaud | 3.000 | 0.900 | 3.937 | S 63 % | B 191 / 96 ch | B 65 / 32 ch | B 49 / 24 ch | B 43 / 22 ch | S 31 % |
| UART RX 1 Mbaud | 1.000 | 0.300 | 1.337 | S 21 % | S 43 % | S 86 % | B 93 / 46 ch | B 54 / 27 ch | S 11 % |
| UART RX 115 200 baud | 0.115 | 0.035 | 0.186 | S 3 % | S 6 % | S 12 % | S 24 % | S 48 % | S 1 % |
| UART RX 9 600 baud | 0.019 | 0.003 | 0.059 | S 1 % | S 2 % | S 4 % | S 8 % | S 15 % | S 0 % |
| UART TX 3 Mbaud | 0.000 | 0.450 | 0.487 | S 8 % | S 16 % | S 31 % | S 62 % | B 1615 / 815 ch | S 4 % |
| UART full duplex 3 Mbaud | 3.000 | 1.350 | 4.387 | S 70 % | B 122 / 62 ch | B 54 / 27 ch | B 43 / 21 ch | B 38 / 19 ch | S 35 % |
| UART full duplex 1 Mbaud | 1.000 | 0.450 | 1.487 | S 24 % | S 48 % | S 95 % | B 73 / 37 ch | B 47 / 23 ch | S 12 % |
| SPI master SCK = f/8 | 6.250 | 2.344 | 8.630 | B 169 / 85 B | B 73 / 37 B | B 57 / 28 B | B 51 / 25 B | B 49 / 24 B | S 69 % |
| SPI master SCK = f/12 | 4.167 | 1.562 | 5.766 | S 92 % | B 101 / 51 B | B 64 / 32 B | B 54 / 27 B | B 50 / 25 B | S 46 % |
| SPI master SCK = f/16 | 3.125 | 1.172 | 4.333 | S 69 % | B 167 / 84 B | B 72 / 36 B | B 56 / 28 B | B 51 / 25 B | S 35 % |
| SPI master SCK = f/23 | 2.174 | 0.815 | 3.026 | S 48 % | S 97 % | B 96 / 48 B | B 62 / 31 B | B 53 / 26 B | S 24 % |
| SPI master SCK = f/32 | 1.562 | 0.586 | 2.185 | S 35 % | S 70 % | B 162 / 81 B | B 71 / 36 B | B 56 / 28 B | S 17 % |
| SPI master SCK = f/46 | 1.087 | 0.408 | 1.531 | S 24 % | S 49 % | S 98 % | B 93 / 47 B | B 61 / 31 B | S 12 % |
| SPI master f/8, transfer within the FIFOs (pins only) | 6.250 | 0.000 | 6.287 | B 11029 / 5568 B | B 127 / 64 B | B 85 / 43 B | B 73 / 37 B | B 68 / 34 B | S 50 % |
| I2C master or slave 400 kHz | 1.200 | 0.424 | 1.660 | S 27 % | S 53 % | B 235 / 118 B | B 26 / 13 B | B 18 / 9 B | S 13 % |
| I2C master or slave 100 kHz | 0.300 | 0.106 | 0.443 | S 7 % | S 14 % | S 28 % | S 57 % | B 110 / 55 B | S 4 % |
| On-chip I2C master ↔ slave 400 kHz | 2.400 | 0.533 | 2.970 | S 48 % | S 95 % | B 16 / 8 B | B 10 / 5 B | B 8 / 4 B | S 24 % |
| On-chip I2C master ↔ slave 100 kHz | 0.600 | 0.133 | 0.770 | S 12 % | S 25 % | S 49 % | S 99 % | B 15 / 7 B | S 6 % |
| USB LS device (transaction bound) | 2.453 | 0.226 | 2.716 | S 43 % | S 87 % | B 4 / 2 tx | B 2 / 1 tx | B 2 / 1 tx | S 22 % |
| USB LS device (per-bit bound, reference) | 3.000 | 0.226 | 3.263 | S 52 % | B 35 / 17 tx | B 2 / 1 tx | B 1 / 0 tx | B 1 / 0 tx | S 26 % |
| USB LS bus monitor (both directions) | 3.000 | 0.000 | 3.037 | S 49 % | S 97 % | B 3 / 1 tx | B 2 / 1 tx | B 1 / 0 tx | S 24 % |

#### 12.3.2 f_clk = 40 MHz (checkpoint words 29.3 k/s at P_cp = 12)

| Scenario | pin (M/s) | host (M/s) | d (M/s) | ρ = 2: (4,1), C 5.0 M | ρ = 1: (4,2), (2,1), C 2.5 M | ρ = 1/2: (4,3), (2,2), (1,1), C 1.25 M | ρ = 1/4: (2,3), (1,2), C 0.625 M | ρ = 1/8: (1,3), C 0.3125 M | simulation only (4,0), C 10.0 M |
|---|---|---|---|---|---|---|---|---|---|
| UART RX 3 Mbaud | 3.000 | 0.900 | 3.929 | S 79 % | B 108 / 54 ch | B 57 / 29 ch | B 46 / 23 ch | B 42 / 21 ch | S 39 % |
| UART RX 1 Mbaud | 1.000 | 0.300 | 1.329 | S 27 % | S 53 % | B 651 / 329 ch | B 73 / 37 ch | B 50 / 25 ch | S 13 % |
| UART RX 115 200 baud | 0.115 | 0.035 | 0.179 | S 4 % | S 7 % | S 14 % | S 29 % | S 57 % | S 2 % |
| UART RX 9 600 baud | 0.019 | 0.003 | 0.051 | S 1 % | S 2 % | S 4 % | S 8 % | S 16 % | S 1 % |
| UART TX 3 Mbaud | 0.000 | 0.450 | 0.479 | S 10 % | S 19 % | S 38 % | S 77 % | B 929 / 469 ch | S 5 % |
| UART full duplex 3 Mbaud | 3.000 | 1.350 | 4.379 | S 88 % | B 82 / 41 ch | B 49 / 25 ch | B 41 / 20 ch | B 38 / 19 ch | S 44 % |
| UART full duplex 1 Mbaud | 1.000 | 0.450 | 1.479 | S 30 % | S 59 % | B 225 / 113 ch | B 60 / 30 ch | B 44 / 22 ch | S 15 % |
| SPI master SCK = f/8 | 5.000 | 1.875 | 6.904 | B 169 / 85 B | B 73 / 37 B | B 57 / 28 B | B 51 / 25 B | B 49 / 24 B | S 69 % |
| SPI master SCK = f/12 | 3.333 | 1.250 | 4.613 | S 92 % | B 101 / 51 B | B 64 / 32 B | B 54 / 27 B | B 50 / 25 B | S 46 % |
| SPI master SCK = f/16 | 2.500 | 0.938 | 3.467 | S 69 % | B 167 / 84 B | B 72 / 36 B | B 56 / 28 B | B 51 / 25 B | S 35 % |
| SPI master SCK = f/23 | 1.739 | 0.652 | 2.421 | S 48 % | S 97 % | B 96 / 48 B | B 62 / 31 B | B 53 / 26 B | S 24 % |
| SPI master SCK = f/32 | 1.250 | 0.469 | 1.748 | S 35 % | S 70 % | B 162 / 81 B | B 71 / 36 B | B 56 / 28 B | S 17 % |
| SPI master SCK = f/46 | 0.870 | 0.326 | 1.225 | S 24 % | S 49 % | S 98 % | B 93 / 47 B | B 61 / 31 B | S 12 % |
| SPI master f/8, transfer within the FIFOs (pins only) | 5.000 | 0.000 | 5.029 | B 11029 / 5568 B | B 127 / 64 B | B 85 / 43 B | B 73 / 37 B | B 68 / 34 B | S 50 % |
| I2C master or slave 400 kHz | 1.200 | 0.424 | 1.653 | S 33 % | S 66 % | B 57 / 28 B | B 22 / 11 B | B 17 / 8 B | S 17 % |
| I2C master or slave 100 kHz | 0.300 | 0.106 | 0.435 | S 9 % | S 17 % | S 35 % | S 70 % | B 46 / 23 B | S 4 % |
| On-chip I2C master ↔ slave 400 kHz | 2.400 | 0.533 | 2.963 | S 59 % | B 49 / 25 B | B 13 / 6 B | B 9 / 4 B | B 8 / 4 B | S 30 % |
| On-chip I2C master ↔ slave 100 kHz | 0.600 | 0.133 | 0.763 | S 15 % | S 31 % | S 61 % | B 41 / 21 B | B 12 / 6 B | S 8 % |
| USB LS device (transaction bound) | 2.453 | 0.226 | 2.709 | S 54 % | B 23 / 11 tx | B 3 / 1 tx | B 2 / 1 tx | B 2 / 1 tx | S 27 % |
| USB LS device (per-bit bound, reference) | 3.000 | 0.226 | 3.256 | S 65 % | B 6 / 3 tx | B 2 / 1 tx | B 1 / 0 tx | B 1 / 0 tx | S 33 % |
| USB LS bus monitor (both directions) | 3.000 | 0.000 | 3.029 | S 61 % | B 9 / 4 tx | B 2 / 1 tx | B 2 / 1 tx | B 1 / 0 tx | S 30 % |

Readings of the table (silicon claim, frozen at A1 with the table):

| Setting | Sustained at 50 MHz | Sustained at 40 MHz |
|---|---|---|
| W = 4, k_trace = 1 | every scenario except SPI master with SCK faster than f/12 (burst-limited, 169 / 85 bytes at f/8) | the same |
| W = 4, k_trace = 2 (default) | UART ≤ 1 Mbaud (RX and full duplex), UART TX 3 Mbaud, SPI master SCK ≤ f/23, all I2C including on-chip 400 kHz, USB LS device (transaction bound) and bus monitor | UART ≤ 1 Mbaud, UART TX 3 Mbaud, SPI master SCK ≤ f/23, I2C 100/400 kHz, on-chip I2C 100 kHz |

- **Differences from design v1 §3.5, carried to A1 and settled there** (owner ruling 2026-10-04: frozen with
  this table, A1 proposal item 5; recorded in `isa.md` C.2 C20 and C21, which A1 proposal row C makes the
  reference for differences from design v1 §3–§4): (1) HOST_OP and checkpoint words are counted; design
  v1's demands are pin-only. With them, UART 3 Mbaud receive is not sustained at k_trace = 2 at either clock
  (3.94 M > 3.125 M). (2) Long SPI-master transfers need SCK ≤ f/23 at k_trace = 2 with host traffic, and
  SCK ≤ f/17 for pins only; design v1 §3.5 states SCK ≤ f/16, which leaves no room for checkpoint words
  (§12.6). (3) USB LS at k_trace = 2 and 50 MHz is sustained under the transaction bound; under design v1's
  per-bit bound it is burst-limited (35 / 17 worst-case transactions).
- A single USB packet (≈ 224 words, design v1 §3.5; fewer than B_free = 261) fits either SRAM size in every
  column, also where a cell shows 0 tx: the tx cells count whole worst-case transactions, i.e. bursts of
  159 bit times (106 µs) each at the row's demand d (§12.2), not packets.
- **UART transmit traffic assumption.** The UART TX and full-duplex rows hold for transmit messages of even
  length (§12.2); each odd-length message adds 7.5 tape words that they do not count, so a stream of short
  odd-length messages is not covered by these rows, and their B cells count characters of pair-packed
  traffic. Three S cells depend on the pair packing: UART TX 3 Mbaud at ρ = 1/4 (S 62 % at 50 MHz, S 77 %
  at 40 MHz) and UART full duplex 1 Mbaud at ρ = 1/2, 50 MHz (S 95 %). With one character per word
  (B/10 pushes) they are B 998 / 503, B 509 / 257 and B 697 / 352 ch (r3 model, `workspace_table.out`
  part 2).

### 12.4 Silicon captures are expected

Every non-simulation cell assumes the capture device takes the stated rate (§10.5). The claim in public
material uses "expected" for silicon until checked.

### 12.5 Burst bounds in cycles

The B entries are clock-independent when expressed in cycles: T_cycles = B_free / (d/f_clk − ρ/16). For
the SPI master, whose rates scale with f_clk, the byte counts are therefore identical at 50 and 40 MHz.

### 12.6 SPI-master divider condition

For SCK = f_clk/D with alternating data, d/f_clk = (1/D)(1 + 3/8) + 3/2^P_cp words per cycle (3/8: one
push and one pop per 16 bits, 3 words each). Sustained iff D ≥ D_min:

| (W, k_trace) | ρ | D_min with host traffic | D_min, pins only (transfer within the FIFOs) |
|---|---|---|---|
| (4,0), simulation only | 4 | 6 | 5 |
| (4,1) | 2 | 12 | 9 |
| (4,2), (2,1) | 1 | 23 | 17 |
| (4,3), (2,2), (1,1) | 1/2 | 46 | 33 |
| (2,3), (1,2) | 1/4 | 93 | 68 |
| (1,3) | 1/8 | 195 | 142 |

(P_cp = 12; the values are the same at 50 and 40 MHz.) Note also that at D = 8 the host link is itself
saturated by a continuous full-duplex transfer (*NCO and timing formulas* §10.7), so long SPI-master
transfers at f/8 are burst-limited on the host side as well.

### 12.7 R1 configuration

**Frozen at A1 (second freeze; owner ruling 2026-10-04, A1 proposal item 5): R1 records every G-C RTL and gate-level test at W = 4, k_trace = 1,
except SPI-master tests with SCK faster than f/12, which use the separately labelled simulation-only
setting W = 4, k_trace = 0 - derivation: §12.3.**

| G-C test family | R1 setting | Utilization at 50 MHz | Utilization at 40 MHz | Label |
|---|---|---|---|---|
| UART, all rates, including 3 Mbaud full duplex | (4, 1) | ≤ 71 % | ≤ 88 % | silicon-valid |
| SPI master, SCK ≤ f/12 | (4, 1) | ≤ 93 % | ≤ 93 % | silicon-valid |
| **SPI master, f/12 < SCK ≤ f/8** (G-C runs at SCK ≤ f/8 within a word) | **(4, 0)** | 69 % | 69 % | **simulation only**: not part of the silicon workspace claim; excluded from the TRACE/FRAME part of the toggle check (design v1 §13 S21) |
| I2C master and slave, 100 and 400 kHz | (4, 1) | ≤ 27 % | ≤ 34 % | silicon-valid |
| USB LS device | (4, 1) | ≤ 53 % (per-bit bound) | ≤ 66 % | silicon-valid |
| Gate-level subset | as its family | | | |

- A "≤" utilization is the largest exact d/C of the family's §12.3 rows at that setting, rounded up to a
  whole percent; the §12.3 cells round to the nearest percent, so a bound can lie 1 above the largest cell.
- Every R1 test ends with RECCLOSE, so it has at least one checkpoint (the forced one), even when it is
  shorter than 4 096 cycles.
- Why not (4, 1) for fast SPI: at SCK = f/8, MISO alone is 1/8 word per cycle, the full width-4 capacity at
  k_trace = 1; checkpoint and HOST_OP words make any long transfer overflow at every silicon setting. The
  alternatives (shortening G-C SPI tests to fit a burst bound, or testing at SCK ≤ f/16 only) would shrink
  G-C coverage or not test at the G-C clock. On silicon the SPI row states the burst bound: 169 / 85 bytes
  at (4, 1), 73 / 37 bytes at (4, 2).
- R3 uses the same settings.

### 12.8 Record SRAM size

**Frozen at A1 (second freeze; owner ruling 2026-10-04, A1 proposal item 1): record SRAM 512x16
(`RM_IHPSG13_1P_512x16_c2_bm_bist`); if the area does not suffice, area-ladder step 3 (pre-approved, below)
changes it to 256x16 after the W6 measurement (no storage probe is run: program storage decision 2026-10-03,
`docs/plans/2026-10-03-storage-decision.md`) - derivation:** no sustained entry of §12.3 depends on S_rec;
every burst bound halves with 256 words (for example UART RX 3 Mbaud at (4, 2), 50 MHz: 191 → 96
characters; SPI master f/8 at (4, 1): 169 → 85 bytes; USB LS at (4, 2), 40 MHz: 23 → 11 worst-case
transactions); BOOT on an idle bus halves (108 → 52 ms at 50 MHz, §12.9). 256x16 saves about 1 percentage
point of D (estimate). The "area data" at A1 are the consolidated paper estimate of `isa.md` Appendix D.4,
whose upper bound lies above the 52.48 % routed point on its 6x4 denominator (§9.7); that appendix states the effect on this
choice and on the area-ladder trigger (a synthesized placed area above 1.3 times the placed area of the D.4 estimate, design
v1 §3.12 and §13 change record S60). If area-ladder step 3 (record SRAM 512 → 256) is taken later, it voids exactly the
512-word burst figures and the 512-word BOOT duration; the sustained entries and the R1 configuration stay
valid. Step 3 is the 256x16 record macro **and** its y moved from 3.78 to 4.32 µm (at y 3.78 the 256x16 pin
edge is off the 0.42 µm Y tracks: P0② geometry check NC6), with the geometry check and the PDN positive and
negative controls re-run; that layout is unmeasured, and the E1/E2/E3 bounds carry over and are re-checked
by its first harden.

### 12.9 BOOT duration

Usable words: S_rec − 9 (ARM bundle) − 7 (closing reserve). On an idle bus only checkpoint words are written:
n = ⌊usable/3⌋ checkpoints fit, so the tape covers at least n·2^P_BOOT cycles. The table gives
n·2^P_BOOT/f_clk floored to 0.1 ms (§12.1), i.e. the guaranteed duration.

| S_rec | Usable words | P_BOOT = 15: 50 MHz | 40 MHz | P_BOOT = 12: 50 MHz | 40 MHz |
|---|---|---|---|---|---|
| 512 | 496 (165 checkpoints) | 108.1 ms | 135.1 ms | 13.5 ms | 16.8 ms |
| 256 | 240 (80 checkpoints) | 52.4 ms | 65.5 ms | 6.5 ms | 8.1 ms |

On an active bus the duration is about (usable words) / d (a long-run estimate, not a bound at bundle
granularity), with d from §12.3 minus the checkpoint term plus 3·f_clk/2^15; for example UART RX at
115 200 baud with host pops (≈ 0.154 M words/s): 3.2 ms with 512 words (3.21 ms, floored). The start
bundle does not shorten it: with no scheduled checkpoint in b … b+4, traffic within (CL) and the host
spacing of §9.5, the FF queue needs at most 11 of its 12 words after the origin (§9.2, §16 item 14).

---

## 13 Replay tool contract (`ditto`, OCaml)

### 13.1 Inputs and design-ID lookup

- A **STREAM tape** is the deframed word sequence starting with the RESET header.
- A **BOOT tape** is a container with: the design ID (read by the host over the read-only path);
  TAPE_FORMAT (the chip has no register for it: the driver writes the value that the registry, §7, gives for
  the design ID, and C1 reads it from here); REC_CFG0 as in effect at ARM (the driver's last RECCFG, or a
  read-back of REC_CFG0 before ARM; its P_BOOT fixes the first checkpoint, C5); the host's log; and the words
  read back (REC_WCNT words).
- **Log entry:** one per frame since the last chip reset, in order: every MOSI byte clocked (partial words
  and the XFER N byte included) and MISO bytes 0 and 1 (the status byte and, for XFER, the CNT snapshot).
  The tool converts the log to OPs with the host_if reference model (*host_if appendix*): illegal, BUSY and
  refused frames yield no OP; an XFER yields at most eff_tx = min(n_tx, tx_free) pushes and eff_rx =
  min(n_rx, rx_avail) pops, with tx_free and rx_avail from the logged CNT byte (A.6.8): a push for each
  MOSI word j < eff_tx whose last bit was clocked, and a pop for each MISO word j < eff_rx whose first bit
  was launched, i.e. whose preceding byte (the CNT byte for j = 0) was clocked completely, even if the frame
  ended before word j completed (A.6.8: a word whose first bit has been launched is popped).
- The tool decodes the tape with the T7 decoder (§5.9) and stops at the first non-canonical word, reporting
  its index.
- It looks the design ID up in the registry (§7), refuses unknown IDs, and builds Cyclesim of the
  **boundary** (not the synchronizers, host_if, recorder or trace port) from that source, with the SRAM
  stand-in (one-cycle synchronous read; REN = 0 holds DOUT; MEN & WEN & REN write-through; DOUT has no
  reset; no BM or BIST inputs, which matches the netlist's tie-offs `A_BM = 16'hFFFF` and BIST inactive of
  the program macros, *Timing contract* §3.3.3; the record macro has the same tie-offs, §9.4, but is not
  simulated). Its ports are M, OP, clk and rst_sync (T3).

### 13.2 Building and stepping the model

- `rst_n` low is modelled with `Cyclesim.reset`; the release cycles run cycle by cycle with rst_sync
  asserted (the synchronous clear of R+C), and rst_sync is deasserted in R. A canary test turns red if
  Hardcaml starts modelling the asynchronous reset cycle by cycle, which would invalidate this convention.
- In each cycle c from the origin: M(c) and OP(c) (idle when the tape has no HOST_OP in c) are applied.
  Every bit of Q(c), the registered PCs included, is the port value of cycle c, read with
  `~clock_edge:Before` after M(c) and OP(c) are applied; Q(c) is formed exactly as in §6.2 and folded into
  the tool's MISR (§6.3). Values read with `~clock_edge:After` belong to cycle c+1 and are used only for
  state queries (§13.5).
- Stepping happens only in `for` loops or `List.iter`; the evaluation order of `List.init`/`List.mapi` is not
  relied upon.

### 13.3 Checkpoint comparison and first-mismatch report

- At every CHECKPOINT the tool compares its MISR with the tape's. At the first mismatch it stops and reports
  the window (last matching checkpoint cycle, mismatching checkpoint cycle], and writes a VCD of that
  window.
- With a reference output trace (in R1: the Verilog simulation's pad outputs), the tool also compares every
  boundary-driven pad output in every cycle and reports the first differing cycle and pad.
- At TAPE_END it compares the forced checkpoint. For an OVERFLOW tape it reports "replay covers cycles
  [origin, c_o); stopped at overflow cycle c_o". For a truncated tape it reports "truncated after cycle x".

### 13.4 BOOT replay

1. Reset and release the model; step SCRUB_CYCLES cycles with idle OP.
2. Convert the pre-ARM log to OPs (§13.1) and apply them in order, at least 4 cycles apart (the closest
   spacing host_if produces, L1), with arbitrary M. Leave at least 3 idle cycles between the last OP and
   b − 2, so that the registers that settle within 2 cycles after an OP (the readback value stages and the
   TRIG_OUT pulse registers, §8.5) have settled before the M history of step 4.
3. Bring the cycle counter to CNT(b) − 2 (mod 2^32, §4.2; wrap verification §6.1; only this value matters,
   not how often the chip's counter wrapped before ARM): by stepping idle cycles, or by writing the counter
   register of the model directly when the number of steps needed, (CNT(b) − 2 − the model's counter after
   step 2) mod 2^32, is large. Direct register writes in Cyclesim of hardcaml v0.17.1 are
   UNVERIFIED (the check is deferred to W3, with the W2 plan Q12 items); stepping cycle by cycle always
   works, and is the normal case because ARM follows reset closely.
4. Apply M(b−2) and M(b−1) from the ARM record in the last two cycles before b, then continue from b with
   the tape as in §13.2, with the tool's MISR cleared in b.

By H-FREEZE, the halted-OP lemma and the depth-2 lemma (§8.5) the model's state in b equals the chip's,
whatever the spacing (within the bounds of step 2) chosen in steps 2 and 3, provided the log is complete
and in order.

### 13.5 Outputs, offline shadow, record once / decode many

- Outputs: VCD of any window, a `hardcaml_waveterm` view, queries (the value of any named signal in any
  cycle), and `freeze-test`.
- **Offline shadow:** a protocol diff on any tape with the independent reference model, which has INIT and
  FOLLOW and no on-chip window limits. INIT and FOLLOW exist in the reference model and in the encoding;
  whether they are in RTL was decided at A2 (G1; owner ruling 2026-11-15 on O10): INIT is, on the W5 area and
  timing condition of `isa.md` §8.11.1; FOLLOW is decided when the W5 area figures are known. Offline shadow
  does not depend on that decision. A tape
  that contains a host error of `isa.md` §6.2.3 (a host write that changes PKT_MODE or DIFF during a packet
  or CRC phase, after which the model no longer represents the chip) is diffed only up to that write: the
  tool reports "offline shadow covers cycles [origin, c_e); stopped at host error in cycle c_e". Replay and
  checkpoint comparison (§13.2, §13.3) step the RTL itself and are not affected.
- **Record once, decode many:** replaying a recorded M stream against different passive firmware (firmware
  that drives nothing the peer reacts to) is exact, with host FIFO pops modelled as an infinitely fast host.
  For active firmware the tool reports the **divergence horizon**: the first cycle in which the new
  firmware's boundary-driven outputs differ from the recorded run's, after which the recorded inputs no
  longer describe what the peer would have done.

### 13.6 freeze-test

`ditto freeze-test <tape>` writes a dune expect test that replays the tape (design ID and tape words; for a
BOOT tape the whole container of §13.1: TAPE_FORMAT, REC_CFG0, the log and the words) and prints "all N
checkpoints match" when every checkpoint matches, otherwise each mismatching checkpoint's comparison. The
expected block of the generated test is the canonical text "all N checkpoints match" (N = the number of
checkpoints in the tape), generated from the tape's checkpoint count independently of the replay result,
never the captured (promoted) replay output.
freeze-test first replays the tape and refuses, writing no test, a tape whose replay shows any mismatch.
Calibration: the test generated from the original tape is green; on a copy with one corrupted checkpoint
bit, freeze-test refuses the copy (writes no test), and the test generated from the original, with the
copy's words substituted for the original's, goes red. The checkpoint and the bit are chosen by the design
v1 §6.2 seed (SHA-256 of the gate commit id and of the randomness of the first drand quicknet round after
the report time + 60 s, the report time being the time of the message in which the session tells the owner
that commit id; frozen at A1, owner ruling 2026-10-04, A1 proposal item 6, with the BLS signature check run
before the first seed draw, `isa.md` §8.16.2 item 6, D.2), not by the author,
with the byte encoding and random byte stream of *Shadow mode* §8.16.2 item 6: the first 4 stream bytes,
read as a big-endian number, modulo N give the checkpoint (numbered from 0 in tape order, a forced one
included), and the next byte modulo 32 gives the bit k of its MISR field (MISR[k], §5.6).

### 13.7 Throughput

Replay is linear Cyclesim stepping. Its throughput is measured in W4 (design v1 §9); until then no
acceleration is adopted (neither simulator snapshots for random access nor a second simulator to locate the
mismatch window, which would need its own state-alignment proof).

---

## 14 Gates and calibrations that use this document

From design v1 §7 G-G [F1] (§1.4 says which of the bad cases below are minimal examples and which are
seed-chosen):

- **R1** (never degraded): every G-C RTL and gate-level test is recorded and replayed in Cyclesim. It
  compares "Verilog + IHP SRAM model" against "Cyclesim + stand-in", and so also checks M1 dynamically on
  every tested trace. Criteria: boundary-driven pad outputs 0 mismatches per cycle; all MISRs 0 mismatches;
  no OVERFLOW (any OVERFLOW is red, not "0 mismatches"); at least one checkpoint per test; (W, k_trace) from
  §12.7.
- **R3:** the DUT-side synchronizers get a random extra delay of 0 or 1 cycle; replay must still show 0
  mismatches.
- **R4:** gate-level fault injection; a no-fault baseline of at least 20 runs with 0 false alarms is the hard
  criterion; the detection rate is only reported.
- **Calibration:** a cycle-count mutant injected by `mutate` on the Verilog side makes R1 report a
  mismatch; flipping, on the Cyclesim side, an internal register that affects a PC or a pad within the test
  gives a MISR mismatch at the next checkpoint; a stand-in whose REN = 0 does not hold DOUT fails R1;
  turning off same-cycle merge (§5.4) makes R3 fail. The replay judge is recorded as self-model.
- **freeze-test** calibration: §13.6.
- **Synchronizer-phase demonstration** (W2–W3, on the model): quantify once how off-chip sampling phase,
  against the on-chip synchronizer's ±1-cycle resolution, produces per-cycle mismatches; this answers "how
  is this different from a logic analyzer".

Checks introduced by this document (baseline): the T7 canonical-form rules C1–C9 (§5.8); trace-port framing
(§10.2: every word the serializer takes (§9.3) appears as 16/W beats with FRAME in beat 0 and nothing else),
proved by k-induction; the mapping interlock (§10.4); the design-ID calibration (§7).

---

## 15 Status and schedule

- W2: model-level record/replay (encoder and decoder outside the reference model; per-scenario word rates and
  peak occupancies measured as corroboration of §12), and the synchronizer-phase demonstration.
- W4: Cyclesim replay throughput measured.
- A3 (W6): record/replay closes on RTL. If it does not, design v1 §9 retreat condition (a) applies: stop and
  hand to the owner, with the options to retreat to just-finish or to reduce Ditto to a host-side tool.
- This document freezes at A1. It is reviewed independently against the design reviews before A1, and
  becomes public with the repository at A6.

---

## 16 Items open at this draft

| # | Item | Status |
|---|---|---|
| 1 | Workspace table values (§12.3), R1 configuration (§12.7), record SRAM size (§12.8) | second freeze; frozen at A1 (owner ruling 2026-10-04, A1 proposal items 1 and 5) |
| 2 | Area of the recorder datapath (§9.7): +≈ 50 FF (≈ +81 against the r2 low end, which has no MISR snapshot) and a multi-word write selector over the r2 baseline, plus ≈ 3 FF and a compare for the checkpoint-free window after ARM (§6.1) | paper estimate at A1, summed with the other W2 increments in `isa.md` Appendix D.4 (upper estimate above the 52.48 % routed point on its 6x4 denominator); measured by the W4–W5 synthesis; fallback: 10-word queue with checkpoint words expanded from a 32-bit snapshot register at the SRAM side (its acceptance rule and the (CL) peak must be re-derived) |
| 3 | Host-interface items this document relies on: RECCLOSE also closes a STREAM tape (§8.3); XFER pop 4 cycles after the push (§9.5); REC_STAT.CHAIN_EMPTY (§8.1); the STREAM capture sequence "trace first, then firmware" (§8.2) | adopted in the *host_if appendix* (A.3.3, A.6.8, A.6.13, A.9, A.13.1) |
| 4 | ARM ends no tape (§8.5): it is refused (ARM_REF; BUSY_REF in a BUSY frame) until the current tape is closed and REC_STAT.CHAIN_EMPTY = 1, so the host closes a recording tape with RECCLOSE and waits for CHAIN_EMPTY before ARM, and the STREAM tape before a BOOT tape is complete. This replaces the earlier choice (ARM discarded the chain and truncated a running STREAM tape, losing its undelivered records with no OVERFLOW, against T4 as stated); the requirements review's recommendation to close the STREAM tape with CHECKPOINT + TAPE_END before the SRAM is reused is met by the host's RECCLOSE. The refusal also covers state 0, where CHAIN_EMPTY can be 1 between records (an ARM there would end the STREAM tape without TAPE_END). A STREAM tape drains only through the trace port, so the port is enabled and mapped before the wait, also when no trace is captured; a full STREAM chain (CAP = 12 + S_rec words plus a word in DOUT, 525 at S_rec = 512) drains in ≈ 0.17 ms at the reset configuration (W = 4, k_trace = 2) at 50 MHz (≈ 0.21 ms at 40 MHz), ≈ 0.08–0.11 ms at W = 4, k_trace = 1, and up to ≈ 22–27 ms at the slowest legal configuration (W = 1, k_trace = 7); the driver drains with W = 4 and 1 ≤ k_trace ≤ 2 (§8.5) | decided: design v1 §13 S23a (owner ruling 2026-10-04, kept after this drain cost was reported); the state-0 term is a [BL] detail of this document, listed for A1 (B.2 #4) |
| 5 | TAPE_END carries a 16-bit interval (2 words), because the forced CHECKPOINT before it has no cycle of its own | decided here; listed for A1 |
| 6 | V-dependent register list: VIS_PREV (depth 1 under the BOOT precondition, §8.5) and the readback OE stages SD (depth 2); the readback value stages are not V-dependent (LISTEN does not gate `uio_out`) but are exempt from H-FREEZE (design v1 §13 S6) as 2-cycle settling registers (*Programmer model* §2.18) | consistent with `isa.md` |
| 7 | H-FREEZE premises and exempt set (every core halted in t, scrub complete, no OP in t; §8.5) | decided: design v1 §13 S6 (owner ruling 2026-10-03) |
| 8 | Cyclesim register write for BOOT replay step 3 (§13.4) | UNVERIFIED for hardcaml v0.17.1; deferred to W3 with the W2 plan Q12 items (stepping cycle by cycle always works) |
| 9 | USB workspace rows use the transaction bound (§12.2); design v1 §3.5 uses the per-bit bound | settled at A1 with the workspace table (owner ruling 2026-10-04, A1 proposal item 5; B.2 #3) |
| 10 | Silicon capture of the trace port (§10.5) | expected; checked before publication |
| 11 | Prior art (§1.3): rr, FDR, BugNet and Arm ETM cited in full; MISR/BIST first-hand original source (design v1 O11); the contest precedents E9, E10 and TeslaCoilerOW `65cb65c6ada8`, re-checked with the W10 and W14 re-searches | MISR/BIST source open; all items before A6 |
| 12 | Recorder timing figures (§9.7) | estimates until the first whole-chip skeleton harden (W6, A3 = G2 "≥ 40 MHz"; the W4–W5 yosys synthesis gives area S and FF count F only, design v1 §9) |
| 13 | Cycle-counter wrap (2^32 cycles, 85.9 s at 50 MHz, §6.1; checkpoint schedule and BOOT replay step 3 rely on it). Provisional rule, approved with the bin list at A1 (owner ruling 2026-10-04, A1 proposal item 7; `isa.md` §6.19, D.3 row 32; WP7 Q29), re-decided at W4 from the measured model and RTL simulation throughput: the wrap of the boundary counter and of the latch's cycle field was first given to long lockstep simulation runs (kind SIM, bins LONG-010 and LAT-022), which compare the model with the RTL and do not judge the recorder; a long run that proves impractical goes back to formal and is reported. Re-decided at W4 (owner ruling 2026-11-28; design v1 §13 change record S68): the runs proved impractical, so LONG-010 and LAT-022 are formal, through the reclassification registry `model/bins-reclass.tsv` (`isa.md` §6.19), and rest on proofs of the counter wrap and of the latch cycle field (W6 proof list) | the recorder's checkpoint schedule across the wrap stays formal (bin LONG-008): verified as lemma L9 of the T4 proof (§3.5, k-induction) and by T7's QuickCheck generator (§6.1), not by a simulation coverage bin; if L9 is not proved unbounded, T4 falls under §3.4 (theorem restated for runs of at most K < 2^32 cycles) and the wrap is reported to the owner as an explicit coverage exclusion (§6.1) |
| 14 | FF queue after a BOOT origin (§4.4, §9.2 (CL), TA6): the 9 start words are still in the queue in the cycles after b (q = 9 at the start of b+1; in BOOT one word per cycle goes to the SRAM). With L3 keeping a scheduled checkpoint out of b only, a bundle could be refused under (CL) (ii)–(iii) and the spacing of §9.5: for example LONG_PIN + CHECKPOINT in b+1 (13 words), or LONG_PIN in b+1, then LONG_PIN + CHECKPOINT in b+2 (14). No change of the acceptance rule or of the bundle order avoids that without hardware: the order does not change a bundle's word count, and accepting a bundle the 12-word queue cannot hold would overwrite a queued word (T4). **Decided** (revision list L1, option (a)): L3 keeps scheduled checkpoints out of b+1 … b+4 as well as b (§6.1: a checkpoint that would fall there is skipped, and the next one comes at its regular time), at the cost of a saturating 3-bit count of cycles since ARM (≈ 3 FF) and a compare (§9.7). The skip is a function of CNT(b), which the ARM record carries, so the decoder (§5.9, C5) and replay recompute it; the first checkpoint then lies at most 2^15 + 4 cycles after b (§4.3). Exhaustive search (§12.2 script, part 5) of the size the queue would need, from the 9 start words, under (CL) (ii)–(iii) and L1: **11 words** with this window and the first host action after the ARM at b+12 or later, one word of margin in the 12-word queue. §9.5 gives that precondition (the next host action after the ARM, itself a host action in b, comes at least 72 cycles later; an XFER push/pop pair there is included); (CL) (i) alone does not (first host action at b+11 or later: 12 words; at b+6 or later: 13; at b+4 or later: 14). For comparison, at the spacing of §9.5: 14 words with L3 for b only, 12 with no checkpoint in b+1 … b+3 (no margin). Rejected (revision list L1): (b) a 14- or 15-word queue (+32 or +48 FF and a wider write selector, with the area estimate already above the routed point, §9.7); (c) no hardware, the refusal kept as a documented, visible exception with a re-ARM step for the driver | closed: baseline change (revision list L1), listed for A1 (B.2 #10) |

---

## Appendix A Design choices recorded for A1

Source keys: `tape O<n>`, `tape C<n>`, `fifo-hostif O<n>`, `pins O<n>` = entry n (0-based) of the `open` or
`contradictions` list of the consolidated requirement file for that section; `critic O<n>` / `critic C<n>` =
open item or cross-section resolution n of the consolidation critic (with the original finding identifier in
brackets where one exists); `v1:<n>` = design v1 line n; "new" = first decided in this document. This table
goes into the A1 report.

| # | Question | Choice | Why | Source |
|---|---|---|---|---|
| TA1 | Record prefixes and word layouts | SHORT_PIN 0, LONG_PIN 100, HOST_OP 101, CHECKPOINT 110, CONTROL 111; layouts §5 | The only layout reviewed as unambiguous; SHORT_PIN and LONG_PIN payloads leave no room for another | tape O0 (a); v1:93 |
| TA2 | HOST_OP op-type field for 9 OP classes | 3-bit type, same codes as the OP bus (*host_if appendix* A.8): MODE switch and latch clear folded into core control via addr subcodes; data-less OPs carry data 0 | Keeps the 10-bit program address of the approved program storage (1 × 256x16 per core) and the verified prefixes; bijective, so T2 sees every class; one code set for OP bus and tape | tape O1 (b); fifo-hostif O14 (a); v1:75, v1:93 |
| TA3 | Which merge mapping | Core control holds start/stop/step/reset, MODE ← DRIVE/SHADOW, and chip-unit latch clear | *Programmer model* has no MODE configuration address and no latch-clear register; follows the host_if appendix (A.8) | fifo-hostif O14 (a) over tape O1's example mapping |
| TA4 | HOST_OP length | 3 words for every class; the 2-word data-less variant is not adopted | It changes no workspace outcome at W = 4 with k_trace ≤ 2 (UART 3 Mbaud receive is not sustained at k_trace = 2 either way); at k_trace = 3 it would turn one cell from B to S (UART 1 Mbaud receive at 40 MHz) | tape O22 constraint (lever not taken) |
| TA5 | MISR sampling for a CHECKPOINT | Snapshot in the checkpoint cycle c: m(c+1), written into the FF queue with the bundle | Area already budgeted; one-cycle value makes replay and T7 alignment direct; the split would make the forced checkpoint after overflow unreplayable | tape O2 (a); v1:93, v1:168 |
| TA6 | Worst-case words per cycle and drain order | ≤ 8 in every cycle except the BOOT start cycle (9, written into an empty chain); order: origin or pin record, host record, checkpoint; closing records outside bundles | Keeps design v1's 8-slot bound; the only larger burst is one-off and cannot collide in b (ARM accepted only with CHAIN_EMPTY = 1, design v1 §13 S23a; no OP, no checkpoint); in the cycles after it, with no scheduled checkpoint in b+1 … b+4 either (L3, revision list L1), the FF queue needs at most 11 words under (CL) and the spacing of §9.5 (§16 item 14) | tape O3 (a); v1:93, v1:99 |
| TA7 | Lossless form of pair code 13 | Same-cycle flips of both pair pins only; otherwise two SHORT_PIN | No cross-cycle pending record in the recorder (T4) or decoder (T7); bandwidth saving not needed | tape O4 (a); v1:93, v1:593 |
| TA8 | ≥ 2 M bits changing in one cycle; meaning of "same-cycle merge" | One LONG_PIN with full M (or code 13 for the pair); "same-cycle merge" = this rule; calibration mutant keeps only the lowest changed bit | Caps pin words at 2 per cycle; gives R3 calibration a concrete mutant | tape O5 (a); v1:290 |
| TA9 | Where the pair configuration lives | Record control REC_CFG1 (outside the boundary, not an OP), reset "no pair"; changes announced by a PAIR record; ARM record carries it | Pair affects only encoding; tape stays self-describing for T7 | tape O6 (a); `isa.md` A.10.3 |
| TA10 | Bit order of M | M[4:0] = `ui_in[4:0]`, M[12:5] = `uio_in[7:0]` | Same convention as design v1 §3.2 order and the *Programmer model*; same concatenation order as the spike ({uio_in, ui_in}, LSB = ui_in[0]), the segment widths differ | tape O7 (a) |
| TA11 | Reset-release cycle for the RESET record | R = first cycle with rst_sync deasserted; CNT(R) = 0; M(R) = 0 | The boundary leaves reset on its own port there; no special case for the synchronizer flush | tape O8 (b); *Timing contract* §3.13.2 |
| TA12 | CONTROL layouts | RESET 3 (+LONG_PIN), ARM 3 (+3 LONG_PIN), MARK 3, OVERFLOW 2, TAPE_END 2, PAIR 2; subtypes 110/111 illegal | Every event keeps an exact cycle; all within 1–3 words | tape O9 (a), amended (TAPE_END and PAIR carry intervals) |
| TA13 | TAPE_END length | 2 words with an interval | The forced CHECKPOINT has no cycle; TAPE_END fixes the end cycle e | new |
| TA14 | RESET payload | TAPE_FORMAT = 0x001 | Lets a decoder check the format of a STREAM tape before looking up the source. A BOOT tape has no RESET record; its container's TAPE_FORMAT is written by the driver from the registry entry of the design ID (§13.1), so for BOOT the check is only a registry self-consistency check | new |
| TA15 | Overflow trigger and ending | Bundle refused as a whole by the acceptance rule; then OVERFLOW + forced CHECKPOINT (MISR through c_o − 1) + TAPE_END; 7-word reserve | One closing rule for all paths; MISR checkable up to the replay stop point | tape O10 (a) (reserve 7, not 5, because TAPE_END has 2 words); tape C1 |
| TA16 | STREAM restart after overflow | Only by chip reset; re-ARM is a BOOT concept | Theorem needs a tape from reset release | tape O11 (a); fifo-hostif O15 (a) |
| TA17 | ARM when a core has run, or before the current tape is closed and drained | Refused by host_if (ARM_REF/BUSY_REF, outside the boundary); no record. ARM_REF also when a tape is recording (state 0 or 1) or REC_STAT.CHAIN_EMPTY = 0 (§8.5) | P5 refusal pattern; no OP, no replay effect; ARM discards no record, so T4 holds for ARM as stated | tape O12 (a); fifo-hostif O15 (a); design v1 §13 S23a |
| TA18 | ARM snapshot | Always 3 LONG_PIN: M(b−2), M(b−1), M(b); two M-history registers | Covers depth-2 state without case analysis; cost 2 words per BOOT tape | tape O13 (a); v1:103 |
| TA19 | V-dependent register list | VIS_PREV (depth 1 under the BOOT precondition, §8.5) and the readback OE stages SD (depth 2) are the V-dependent registers (`isa.md` §2.18.2); the readback value stages are exempt from H-FREEZE (design v1 §13 S6) only as 2-cycle settling registers; rule: every entry depth ≤ 2 under the BOOT precondition | Needed by H-FREEZE and the depth-2 proof | tape O13 (a); tape C16 |
| TA20 | BOOT full, STREAM → BOOT transition | BOOT ends with the same closing sequence (reserve); the host closes the STREAM tape with RECCLOSE if it is still recording (state 0) and waits for CHAIN_EMPTY; ARM, refused before that, starts BOOT at SRAM address 0 in the ARM cycle | One decoder path; ARM immediate once accepted, no BUSY extension; the STREAM tape before ARM is always complete, and ARM discards no record (T4) | tape O14 (a), amended (close by host RECCLOSE, ARM refused until the chain is drained: design v1 §13 S23a) |
| TA21 | Closing a STREAM tape | RECCLOSE works in STREAM and BOOT | Every R1 test needs ≥ 1 checkpoint even when shorter than one period; adopted in the host_if appendix (A.6.13) | new; `isa.md` A.6.13 |
| TA22 | Checkpoint alignment and P configuration | CNT ≡ 0 mod 2^P_cp, origin excluded, and after a BOOT origin b+1 … b+4 as well (the checkpoint-free window, §6.1; revision list L1); P_STREAM/P_BOOT record-control registers; a change applies after the next checkpoint | Replay reproduces CNT, so positions are checkable; survives wrap; gaps ≤ 2^15 between checkpoints, ≤ 2^15 + 4 from the origin to the first; the window keeps the FF queue within 11 words after a BOOT origin (§16 item 14) | tape O15 (a); `isa.md` A.10.3 |
| TA23 | CHECKPOINT header | F bit; P_this, P_next, 6-bit sequence fragment | Decoder knows every next checkpoint cycle, so a missing checkpoint is detectable (T4/T7) | new (refines tape O15 (a)) |
| TA24 | MISR fold set and tap | All `uo_out[6:0]` bits whose source is inside the boundary (TRACE/FRAME pads forced to 0), `uio_out`, `uio_oe`, 3 registered PCs; after the output registers | Same set R1 compares; ATTN/TRIG_OUT are boundary-driven | tape O16 (b); pins O14 (a); v1:93 |
| TA25 | MISR polynomial and fold | Galois MISR, CRC-32 polynomial 0x04C11DB7 (primitive, checked by `docs/plans/2026-10-04-a1-traversal/scripts/crc32_primitive.py`); XOR-fold of Q bits ≥ 32 onto bits 0.. | Well known, easy for an independent implementation | new |
| TA26 | Design ID computation | SHA-256 over the sorted list of (file SHA-256, path), ID file excluded; registry ID → commit; unknown IDs refused | Independent of git internals, reproducible by any reader, calibratable | tape O17 (a); v1:93 |
| TA27 | Trace framing | FRAME = 1 in beat 0 only; MSB-first beats; idle = FRAME 0 and TRACE 0 | One pin gives alignment and idle detection; re-alignment after a lost sample | tape O18 (a) |
| TA28 | Default trace width and recommended pads | Reset W = 4, k_trace = 2, port off; TRACE[W−1:0] on `uo_out[W−1:0]`, FRAME on `uo_out[5]` | Width 2 at k_trace = 2 is below UART 3 Mbaud and USB demand; keeps the TT UART TX pad free | tape O19 (a); pins O10 (a) |
| TA29 | Cycle-counter wrap | Modulo 2^32 | Keeps 2^P alignment; counter is boundary state, replayed either way | tape O20 (a) |
| TA30 | Mask alignment around OE changes | Per-cycle table §2.4, T1 proves it; P8/F-PASSIVE re-checked on paper, structural cone check obligation added | The mask changed after the review that cleared P8 | tape O21 (b); pins O1 (a) |
| TA31 | Workspace table method | Analytic demand (pin + 3·HOST_OP + checkpoint words) against capacity, burst absorption model, 50/40 MHz, 512/256, bursts rounded down, guarantees rounded in the safe direction (§12.1); worst-case host traffic per path (I2C NACK path); corroborated by model-level measurements; cells computed by a committed script with exact rationals (§12.2) | Pin-only demand overstates the workspace; B is the largest burst that fits | tape O22 (a); critic C14; `docs/plans/2026-10-03-isa-revision-list.md` J-d8, K1–K3 |
| TA32 | USB demand criterion | Transaction bound (received transitions only), per-bit bound kept as reference row | The device's own transmissions are masked; gaps carry no received transitions | new |
| TA33 | UART host traffic | One character per RX FIFO word (per-character flags), i.e. one pop per character; transmit two characters per TX FIFO word for n ≤ 8 (q = 2, one push per two characters) | FIFO word layout of the host_if and FIFO sections (RX flags at fixed bits cannot fit twice); the reference transmit firmware (count draft C5) packs two characters per word, as design v1 §3.7 says | fifo-hostif O4 (a); `docs/plans/2026-10-03-isa-revision-list.md` E2 (UART Q4); WP10 response W10-34 option (a); v1:129 |
| TA34 | SPI-master divider condition | D ≥ 23 at k_trace = 2 with host traffic, D ≥ 17 pins only (not v1's f/16) | Checkpoint and HOST_OP words; baseline arithmetic governs | critic C14; nco-formulas C11 |
| TA35 | R1 configuration | W = 4, k_trace = 1; SPI master faster than f/12: W = 4, k_trace = 0, labelled simulation-only | Only k_trace = 0 sustains f/8 SPI; honest silicon claim | tape O23 (a); tape C22 |
| TA36 | Record SRAM size | 512x16, frozen at A1 (owner ruling 2026-10-04), with 256x16 as pre-approved area-ladder step 3 if area forces it (no storage probe, program storage decision 2026-10-03) | Doubles burst absorption and BOOT duration; 256 remains a pre-approved ladder step | tape O24 (a) |
| TA37 | Replay throughput strategy | Linear Cyclesim until the W4 measurement | No data yet; a second simulator needs its own alignment proof | tape O25 (a) |
| TA38 | Symbol names | k_trace, P_cp (P_STREAM, P_BOOT), W, ρ, S_rec, FF queue, chain, record SRAM | Each collision caused a misreading in review | tape O26 (a); pins O16 (a) |
| TA39 | Recorder transport | 12-word FF queue (staging + 4×16 buffer as one in-order queue, multi-word tail write), SRAM FIFO, exact acceptance rule, read-priority port | Order across cycles and bursts of several records; T4 provable unbounded; exact trace capacity | new; tape (CL-072) |
| TA40 | Host action spacing | ≥ 4 cycles apart (XFER pop 4 cycles after the push); ≤ 2 in any 64 cycles (already true) | Peak FF-queue occupancy under (CL) is 11 of 12 words (exhaustive search), also after a BOOT origin, where the next host action comes ≥ 72 cycles after the ARM (§9.5) and L3 keeps checkpoints out of b … b+4 (§16 item 14); 2 cycles give exactly 12; adjacent push/pop can need 13; adopted in the host_if appendix (A.3.3, A.6.8) | new; `isa.md` A.3.3, A.6.8 |
| TA41 | Mapping interlock | The trace port consumes words only while enabled and every TRACE/FRAME line is mapped to a pad | A missing mapping cannot silently lose words | new |
| TA42 | Trace settings timing | TRACE_EN, W, k_trace change only at a word boundary | Framing never breaks | new |
| TA43 | Driver sequence for STREAM | Enable and map the trace port before loading firmware | Firmware load alone would overflow the chain | new; `isa.md` A.13.1 |
| TA44 | BOOT capacity and trace port in BOOT | Chain capacity S_rec; the trace port takes no word (the serializer is idle at an accepted ARM; DOUT, NWV and the serializer are not reset, §9.3) | The whole BOOT tape must be in the SRAM for read-back | new |
| TA45 | BOOT read-back | Only in state 3 with CHAIN_EMPTY = 1 (design v1 §13 S82), only addresses < REC_WCNT; a refused RDBOOT sets no error bit | DOUT and unwritten words are undefined; H3 in the reading of design v1 §13 S17 (read frames do not interfere) | fifo-hostif O16 (a); `isa.md` A.6.14; v1:455 (S17) |
| TA46 | MISR at BOOT start | Cleared in b | Pre-ARM timing is not replayed exactly | new |
| TA47 | BOOT replay procedure | Log → OPs via the host_if reference model, counter brought to CNT(b) − 2, then M(b−2), M(b−1) | Follows from H-FREEZE and the depth-2 lemma | new |
| TA48 | Interval 0 for SHORT_PIN | Illegal | A pin record is always first in its cycle; makes 0x0000 an illegal word | new |
| TA49 | R1 sides and M1 | R1 compares "Verilog + IHP model" with "Cyclesim + stand-in" | Needed for the REN = 0 stand-in calibration | critic O9 (V1-141); v1:153 |
| TA50 | freeze-test seed | Design v1 §6.2 seed with the randomness of the first drand quicknet round after the report time of the commit id + 60 s (§13.6; frozen at A1, owner ruling 2026-10-04) | Checkpoint and bit not chosen by the author | critic O0 (V1-001); v1:289 |
| TA51 | Messaging limits | Prior art cited (rr, FDR/BugNet, ETM, BIST/MISR, and the contest precedents E9, E10 and the TeslaCoilerOW capture unit, §1.3); 0 mismatches ≠ protocol correctness; BOOT not a flight recorder | First-freeze messaging constraints | critic O1 (V1-011); v1:34, v1:103 |
| TA52 | Whole-chip 2-copy sanity check | Kept, from the same arbitrary state, with covers | Only check that the T1–T7 split leaves no whole-chip gap | critic O18 (V1-074); v1:101 |
| TA53 | Synchronizer-phase demonstration | Kept in the W2–W3 schedule | Answers "how is this different from a logic analyzer" | critic O16 (CL-089); v1:289 |
| TA54 | Pin-budget table | One row per demonstration scenario including the 4-`uio` on-chip I2C demo; kept only in `tape.md` | Design v1 §3.8 puts it here; isa.md references it | v1:138; critic C12; pins O10 (a) |
| TA55 | ATTN/TRIG_OUT on `uio` in the pin budget | Allowed while LISTEN is not active | P8 as amended by S1 | v1:246 (S1) |
| TA56 | Coverage of host_if, the recorder and the trace port | Their V2 bins (host-interface frames, recorder states, checkpoints, overflow, ARM) have kind SIM-OUT: closed on RTL simulation with the host_if reference model, the OCaml tape decoder (T7, §5.9) and the replay tool (§13) as judges, not by lockstep with the reference model (`isa.md` §1.1) | These blocks are outside the reference model (`isa.md` §1.1) | WP7 Q19 |

---

## Appendix B Open items for the A1 owner decisions

### B.1 Second-freeze values proposed in `tape.md`

Until approved, no gate that depends on these values may claim a pass, and no formal or gate run may be made
first and the number fixed afterwards (design v1 §8). The owner's A1 ruling of 2026-10-04 ("A1 全部按建议",
`docs/plans/2026-10-04-a1-proposal.md` §六) froze all three as proposed (its items 1 and 5); B.2 #2, #3 and
#9 are settled with it, and the other B.2 rows are unchanged. B.2 #5–#8 and #10, which the A1 proposal did
not put to the owner, are frozen as [BL] together with this document at A1 (§1.4; design v1 §13 change
record S33, 2026-11-14).

| # | Item | Proposed value | Derived in | Latest freeze point |
|---|---|---|---|---|
| 1 | Reproduction-workspace table | The S/B entries of §12.3 at 50 and 40 MHz, record SRAM 512 and 256 words (bursts rounded down, revision list J-d8; host traffic per the count drafts: UART 8N1, transmit two characters per word, for transmit messages of even length (§12.2, §12.3), I2C including the C3 NACK path, for a stretch timeout of at least 17/2 bit times (§12.2), WP10 response W10-34 and K2); silicon claim: sustained at W = 4, k_trace = 1 for every scenario except SPI master faster than f/12 | §12.2 (method and script `docs/plans/2026-10-03-revision-r3/workspace_table.py`), §12.3 | frozen at A1 (owner ruling 2026-10-04, A1 proposal item 5) |
| 2 | R1 configuration | W = 4, k_trace = 1 for every G-C RTL and gate-level test; SPI master with f/12 < SCK ≤ f/8 at W = 4, k_trace = 0, labelled simulation-only | §12.7 | frozen at A1 (owner ruling 2026-10-04, A1 proposal item 5) |
| 3 | Record SRAM | 512x16 (`RM_IHPSG13_1P_512x16_c2_bm_bist`); area-ladder step 3 (pre-approved: 256x16 with its y moved to 4.32 µm) if the area does not suffice | §12.8 | frozen at A1 (owner ruling 2026-10-04, A1 proposal item 1) |

### B.2 Readings and baseline decisions confirmed at A1, or frozen with the baseline

| # | Item | Put forward | Section |
|---|---|---|---|
| 1 | H-FREEZE, precise form used by BOOT | Decided, no confirmation needed (design v1 §13 S6, owner ruling 2026-10-03): every core halted in t, scrub complete, no OP in t; exempt: cycle counter, VIS_PREV and the self-drive OE readback stages, the readback value stages, the TRIG_OUT pulse registers while non-zero (`isa.md` §2.18.3) | §8.5 |
| 2 | Differences from design v1 §3.5 | HOST_OP and checkpoint words counted in the demand; SPI master sustained only for D ≥ 23 (D ≥ 17 pins only) at k_trace = 2, not SCK ≤ clk/16; USB rows by the transaction bound. Settled at A1 with the workspace table (owner ruling 2026-10-04, A1 proposal item 5; `isa.md` C.2 C20, C21, the reference for differences from design v1 §3–§4 under A1 proposal row C) | §12.3, §12.6 |
| 3 | USB workspace criterion | Transaction bound (received transitions only); design v1's per-bit bound kept as a reference row. Settled at A1 with the workspace table (owner ruling 2026-10-04, A1 proposal item 5) | §12.2 |
| 4 | ARM and the recording chain; the tape T4 refers to | Decided, no confirmation needed (design v1 §13 S23a design change and S23b reading, owner ruling 2026-10-04): ARM is refused (ARM_REF, or BUSY_REF in a BUSY frame; no OP, no record) while the recording chain is not drained (REC_STAT.CHAIN_EMPTY = 0); the host RECCLOSEs the recording tape, waits for CHAIN_EMPTY, then ARMs; ARM discards no record and truncates no tape; re-ARM after a closed BOOT tape starts a new tape, the previous one being complete and readable. T4's "every record" means the records of one tape, which runs from its RESET record (BOOT: ARM record) to its TAPE_END or the next chip reset; records still in the chain at a chip reset end with that tape, with no OVERFLOW. For A1 ([BL] detail of this document): the refusal also covers state 0, where CHAIN_EMPTY can be 1 between records; the trace port is enabled and mapped for the drain, also when no trace is captured, and a BOOT capture restores those pads' output selects after CHAIN_EMPTY = 1 and before the ARM (*host_if appendix* A.13.1); a full STREAM chain (CAP = 12 + S_rec words plus a word in DOUT, 525 at S_rec = 512) drains in ≈ 0.17 ms at the reset configuration (W = 4, k_trace = 2) at 50 MHz (≈ 0.21 ms at 40 MHz), ≈ 0.08–0.11 ms at W = 4, k_trace = 1, and up to ≈ 22–27 ms at the slowest legal configuration (W = 1, k_trace = 7); the driver drains with W = 4 and 1 ≤ k_trace ≤ 2 (§8.5); S23a kept by the owner after this cost was reported (2026-10-04) | §3.2, §4.1, §8.3, §8.5, §16 item 4 |
| 5 | TAPE_END length | 2 words with an interval, because the forced CHECKPOINT before it has no cycle of its own | §5.7, §16 item 5 |
| 6 | Host action spacing | XFER pop 4 cycles after the push (`isa.md` A.3.3, A.6.8), so that the FF-queue peak stays at 11 of 12 words (also after a BOOT origin, with #10 and the ≥ 72-cycle spacing after the ARM, §16 item 14) | §9.2, §9.5 |
| 7 | Recorder area | ≈ +50 FF (≈ +81 against the r2 low end, which has no MISR snapshot) and a multi-word write selector over the r2 baseline, plus ≈ 3 FF and a compare for #10; at A1 a paper estimate summed with the other W2 increments in `isa.md` Appendix D.4 (upper estimate above the 52.48 % routed point on its 6x4 denominator); measured by the W4–W5 synthesis; fallback 10-word queue | §9.7, §16 item 2 |
| 8 | Items checked before publication or later | Silicon capture of the trace port (expected); the MISR/BIST first-hand source (O11) and the contest precedents of §1.3 (W10, W14 re-searches); Cyclesim register write for BOOT replay (W3) | §10.5, §1.3, §13.4 |
| 9 | TRACE/FRAME legs of the `uo_out` multiplexer (WP10 W10-82) | Reading of design v1 §3.2 (crossbar inside, trace port outside): the legs belong to the trace port, outside the boundary; [BL]: the boundary drives 0 on a `uo_out` pad whose select is 15–19, and the MISR and R1 see that 0. Confirmed at A1 (owner ruling 2026-10-04, A1 proposal row H) | §2.1, §6.2; `isa.md` lists the same reading as D.3 row 30 (with [BL] §9.5 rule 1 and design choice B row 303) |
| 10 | Scheduled checkpoints after a BOOT origin (revision list L1) | Baseline change: no scheduled CHECKPOINT in b+1 … b+4 as well as b (a checkpoint that would fall there is skipped; the next one comes at its regular time); cost a saturating 3-bit count of cycles since ARM (≈ 3 FF) and a compare; the FF queue then needs at most 11 of its 12 words after a BOOT origin, given the first host action after the ARM at b+12 or later (§9.5 gives ≥ b+72). Rejected: a 14- or 15-word queue (+32 or +48 FF); a documented refusal | §4.3, §4.4, §5.8 C5, §5.9, §6.1, §9.2, §16 item 14 |

# Verification

This page says what has been checked, how, how strong each check is, and what is not done. A check counts only if it
has been shown to fail on a bad design: every judge, gate and formal property here was also run on deliberately
broken inputs, and where that has not been done, or where it failed, the page says so.

The specifications are in `docs/specs/` and the formal properties in `test/formal/`. The judge programs are in
`test/judges/`. The benches and row lists are in `docs/plans/w7-a2/gc/` (UART, SPI, I2C), `docs/plans/w9/u/usbgc/`
(USB) and `docs/plans/w11/judge-*/` (all later protocols). The bench of the gate-level protocol rows, the result
records and the raw outputs of the development runs are kept in the development repository. They can be shown on
request.

## Summary

One row per claim: what supports it, the result, and where it falls short. Negative results are in capitals. The
sections below give the detail.

| Claim | Evidence | Result on the frozen RTL | Where it falls short |
|---|---|---|---|
| UART, SPI and I2C work on the RTL | 221 test runs judged from the pin waveforms, plus 40 calibration rows that must go red | 261 of 261 rows as expected | — |
| The low-speed USB device works on the RTL | 90 test runs plus 74 calibration rows | 164 of 164 rows as expected | bus reset, STALL, DATA2 and timeouts are not covered |
| All four protocols work at gate level | the same 311 runs on the hardened netlist | 311 of 311 pass | simulation without delays; timing comes from static analysis only |
| A recording replays exactly (Ditto) | recorded runs replayed on the Hardcaml source: 372 on the RTL, 311 at gate level; three planted breakages | zero mismatches; the three breakages are caught | seeded mutation calibration of replay NOT ESTABLISHED |
| Replay holds under randomized synchronizer delay | every input edge delayed by 0 or 1 extra cycle at random | 361 of 361, and 6 of 6 for the USB rows added later | — |
| Shadow mode reports what it should | random programs and disturbed pin traces, on the RTL | all 5,698 out-of-window disturbances reported; 0 false reports in 5,697 in-window cases | 5 cases unjudged; the shadow unit is in core0 only |
| Nothing but the recorded pins and host operations can influence the chip | formal properties | 21 properties, 11 lemmas and 3 coverage items proven without a depth bound | F-SELF-a holds under stated preconditions only |
| The proofs would catch a wrong design | bad designs written by hand; seeded mutation under a contract fixed in advance | by hand: 27 of 81 valid cases caught; seeded mutation: FAIL (14 escapes among 48 mutants) | several properties have no calibration |
| The RTL matches the independent reference model | lockstep on 9 directed stimuli, 101,635 cycles, in Cyclesim and in Verilator | 0 mismatches | no other lockstep result on the frozen RTL; randomized differential testing NOT DONE |
| Functional coverage is closed | 33 directed recorder rows | the rows pass, no RTL finding | closure INCOMPLETE: no closure report; bins not reached stay open |
| Independent host implementations agree | three host implementations of the SPI host protocol | no disagreement about chip behavior | one difference not yet classified |
| The design hardens and passes the official flow | static timing at three corners (40 MHz), LVS, DRC, the official workflows | no setup or hold violations; LVS match; routing DRC and antenna clean; precheck, test and docs workflows pass | smallest hold slack +0.049 ns |
| A single flip-flop upset does not pass unseen | 40 seeded upsets in gate-level simulation, on two protocol rows, plan fixed before the seed | 30 changed nothing observable in the row; 10 did, and all 10 were red in some layer; 0 silent | a sample with NO PASS THRESHOLD; 1 of the 10 is red only against a fault-free run; of the 30, 26 left a different end state; no timing |
| Protocols the chip was not designed for run on it unchanged (SSI, Manchester, SMBus with PEC) | fresh-clone runs with the RTL-unchanged check, judged rows, replay and the autonomy check | RTL unchanged; 8 of 8, 12 of 12 and 19 of 19 rows pass on the RTL and at gate level; 0 replay mismatches; autonomy PASS (0.55, 3.5 and 1.0725 bit times; host link 0 %) | one reaction per protocol; what each protocol does not cover is in [post-freeze.md](post-freeze.md#4-what-these-results-do-not-show) |
| Sixteen more programs run on the unchanged chip (tiers B and C): 13 more protocols, SPI in a second role, and a pulse-width capture that is not counted as a protocol | judges written without sight of the firmware; every listed row on the RTL; one row per program at gate level, recorded and replayed | 235 of 235 RTL rows; 16 of 16 gate-level rows; 32 replays with 0 mismatches; RTL unchanged in all | one gate-level row each; no autonomy check; list adequacy NOT MEASURED for fourteen of the sixteen |
| Protocols picked by a census of a decoder library run on the chip (tier D) | seven rules over 111 third-party decoders; six remain; a public beacon fixes the order; evidence as for tiers B and C | all six pass: 171 of 171 RTL rows; 6 of 6 gate-level rows; 12 replays with 0 mismatches | the report time of the list has no public anchor; one gate-level row each; no autonomy check; SWIM in the low-speed format only |
| The judges of tiers B, C and D catch wrong chips | rounds by testers who had not seen the judges' code; for four judges also an enumeration of generated wrong chips, a tester's own wrong chips over the lists, and held-out random rows | at 7 of 9 judges a tester got a wrong chip passed or a right chip failed; each is repaired or listed as a limit. On the final JTAG and SWD lists 307 of 368 and 298 of 376 one-slip variants are red; 218 of 218 random rows pass at the four judges | 14 JTAG and SWD escapes STAY, published and not repaired; a ratio counts one tester's aimed chips. The readers' ratios are of the lists before their last six rows. The final SD and serial-bus lists were tried with edited files only, NOT with wrong programs. At the SWIM and AM2302 lists 9 of 40 and then 9 of 23 wrong programs passed the lists of their rounds. On the final lists 17 of these 18 are red; ONE PASSES all 21 AM2302 rows, a known hole, NOT REPAIRED. No fresh wrong program was run against the final lists. The lists of five judges: NOT MEASURED at all |
| The result records of tiers B, C and D belong to the runs they name | three rounds by second testers against the scripts that write them | round 1: 130 of 180 bad cases red, four findings with one root, repaired with a manifest of file hashes; round 2: 220 of 263, one finding, repaired; round 3: 133 of 138 | three findings of round 3 STAND OPEN, not repaired; the adapter for the tier D judges was NOT TESTED by a second tester |
| A tape can be frozen into a regression test | a generator for STREAM tapes; a seeded calibration on one tape | the generated test is green on the original and red on a corrupted copy | BOOT tapes NOT COVERED; one tape |
| It works on silicon | — | NOTHING MEASURED: the chip is not fabricated | every statement about silicon is expected, not measured |

## 1. Method

**Specifications first.** `docs/specs/isa.md` (instruction set, timing contract, pins, host protocol) and
`docs/specs/tape.md` (record format, recorder, replay) are normative. Expected values in tests come from them, not
from what the RTL or the model happens to do.

**Independent reference model.** A cycle-accurate OCaml model of everything inside the replay boundary, written from
the specification alone, without access to the RTL. It is the judge for lockstep comparison and for the shadow-mode
tests. On the frozen RTL a set of 9 directed lockstep stimuli (101,635 cycles in all; USB packet mode, shadow mode
and its INIT option among them) runs with **0 mismatches** against the model, both in Cyclesim on the Hardcaml source
and in Verilator on the generated Verilog with the IHP SRAM models; 379 to 387 named fields are compared in every
cycle, after a self-check that maps all 359 RTL registers and memories. No other lockstep result on the frozen RTL is
reported here; the randomized differential testing with coverage closure that was planned was cut back (section 7).

**Layers.**

| Layer | What |
|---|---|
| V0 | pinned tool images; regenerated Verilog must be byte-identical to the committed file |
| V1 | Hardcaml Cyclesim unit tests, each first seen failing |
| V2 | the generated Verilog with the IHP SRAM models, in lockstep with the reference model, cycle by cycle |
| V3 | formal properties with SymbiYosys (section 5) |
| V4, V5 | cocotb benches with third-party protocol judges, on RTL and gate level (section 2) |
| V6, V7 | seeded mutants of earlier RTL, two samples (section 6.3); RTL-to-netlist comparison, once, as hygiene (section 9) |
| V8, V9 | record/replay and shadow mode (sections 3, 4) |
| V10 | the chip RTL with its UART firmware against unmodified third-party UART RTL, formally (section 5) |

**Third-party judges where possible.** Protocol results are decided by sigrok protocol decoders, cocotbext-uart,
cocotbext-i2c and, for USB stimulus, ValentyUSB, used unmodified and pinned; author-written checks (timing windows, pin
toggle rate, USB turnaround) are listed as such.

**Calibration.** Every judge is run on bad inputs at the edge of its threshold and must go red; every gate's summary
must go red when a row is silently skipped. Formal properties are calibrated through three channels (section 6).

**Test first.** Code is changed only after a test fails on it; the red and the green outputs are kept.

## 2. Protocols on the RTL and at gate level

**RTL.** The test matrix has 119 UART, 40 SPI and 62 I2C runs (221) plus 40 calibration rows, and 90 USB runs plus
74 calibration rows. Each run loads the firmware and configuration through the real SPI host interface, drives live
peers, and is judged from the pin waveforms. Result: **261 of 261** and **164 of 164 rows as expected**, 0 failures,
0 skips.

- No row was exempted. 19 UART rows are tested as bursts only, because their sustained data rate exceeds
  what the SPI host link can carry; the reason is recorded per row. Two of them fail the sustained check and pass
  by the burst check.
- Calibration: mutated firmware rows go red and unmutated ones green as required (for example the SPI clock-polarity
  mutant and the I2C tLOW − 50 ns case are caught by their intended judges); the gate goes red on a planted skip.
- USB: the device's reply starts 3.009–3.038 bit times after the host's end of packet at 40 MHz (2.979–3.000 at
  50 MHz); the allowed window is 2 to 7.44 bit times.

**Gate level.** The same 311 rows (UART 119, SPI 40, I2C 62, USB 90) run on the hardened netlist, simulated without
delays: **311 of 311 pass**. Each row needs its protocol verdict, its record verdict, a replay with zero mismatches and
no unknown (X) value on any output. The two burst-only UART rows that also fail the sustained check on the RTL pass
by the burst check, as on the RTL. Timing is covered by static timing analysis (section 9), not by these runs.

What the rows cover is listed in [Protocols](protocols.md).

## 3. Record and replay (Ditto)

**R1: replay.** A set of 372 recorded runs (set v4: the 221 UART, SPI and I2C runs with their 40 calibration rows,
the 90 USB runs and 21 other recorder tests), frozen by hash before its official run. Each tape is replayed on the
chip's Hardcaml source in Cyclesim; every cycle's
boundary-driven pad outputs and every checkpoint MISR must match. Result: **372 of 372 pass**, 10,179 checkpoints in
all. Calibration, all red as required: (a) a cycle-count mutant planted in the Verilog makes the replay mismatch;
(b) flipping one PC bit in the middle of a replay is caught at the next checkpoint's MISR; (c) an SRAM stand-in that
does not hold its output when not reading makes the replay fail. At gate level every one of the 311 rows also replays
with zero mismatches (9,925 checkpoints).

**Judged run and recorded run.** The run that was judged and the run that was recorded can be two simulations of the
same row. The 311 gate-level runs were judged and recorded in one simulation. On the RTL, the recorded UART, SPI and
I2C runs were judged as well, and pass. The USB runs on the RTL and all runs of the post-freeze protocols were judged
in one simulation and recorded in another.

While it records, the chip drives its trace pads, which two of the three post-freeze judges require to stay quiet. A
judge's verdict on such a recorded run is therefore information only.

**Seeded calibration of replay: not established.** Mutants were drawn with a fixed random seed from the recorder
and host-interface logic of an earlier RTL revision and replayed on the first recorded set (set v1, streamed tapes
only). The threshold, fixed in advance, was that at most 20 % of the drawn mutants stay undecided (neither killed nor
shown harmless). Result: recorder layer, 24 mutants: 8 killed by replay; 6 shown not equivalent (they do change the
design) yet not caught by replay; 10 undecided, of which a later directed test, which is not counted in the score,
showed 2 to change behavior, so 8 of 24 = 33.3 % count as undecided; host-interface and reset
layer, 12 mutants, none killed by replay, 25.0 % undecided. Both are above 20 %: **R1 calibration not established
(stratum 1 U'/D = 0.333, stratum 2 0.250, cap 0.20)**. The replay check itself missed nothing: in both layers no
mutant whose effect reached a recorded run went unreported; the low figures come from stimulus that does not reach the
mutated logic and from equivalence that could not be decided. The mutants were not drawn again, and the calibration
has not been repeated on later revisions.

**R3: replay under randomized synchronizer delay.** In simulation every input edge is randomly delayed by 0 or 1
extra cycle in the synchronizer, as metastability might do on silicon. The tape records what the synchronizers
resolved, so replay must still match. Result on the frozen RTL: **361 of 361**, plus 6 of 6 for the USB rows added in
set v4; the calibration cases (for example switching off same-cycle record merging) go red; the predicted per-edge
shift table matched in all 4,010 cells.

**A finding and its fix.** Under R3 one UART row (9 data bits, odd parity, 2 stop bits, 3 Mbaud, 40 MHz) once
received a wrong parity bit. The cause was the specification, not the RTL: its rule for the receiver's sample point
did not allow for a whole extra synchronizer cycle, which left the parity sample −0.40 cycles of margin. The rule now
includes that delay; the new setting (H = 0x000404 at 40 MHz, 0x000553 at 50 MHz) was recomputed independently from
the specification, the RTL did not change, and the affected UART rows pass again (81 of 81, and 48 of 48 under R3).
At the slower reference clocks of the specification (33 and 25 MHz) the 3 Mbaud formats with parity still lack that
margin; the specification says so.

**Why record after the synchronizer.** On the reference model, a logic analyzer offset by a phase φ from the chip's
first synchronizer stage assigns a fraction |φ|/T of input edges to the neighboring cycle, each by exactly one cycle;
a model fed from it disagrees with the chip cycle by cycle, while replay from the chip's own tape matched at every
phase. This is the best case for the analyzer (ideal, no jitter, same clock); on silicon, edges inside the
synchronizer's aperture are not predictable at all.

## 4. Shadow mode on the RTL (RS-1)

Random programs are run in DRIVE mode; their pin traces are fed back to the same programs running in SHADOW mode,
which must report nothing. Then each trace is disturbed in five ways (an edge moved out of its tolerance window, moved
within it, a flipped bit, a glitch of two or more cycles, a deleted edge): every disturbance outside the window must be
reported and none inside it. Two open-drain directed cases (a read byte with LSB 0 followed by the master's ACK, a
written byte with bit 0 = 1 followed by the slave's ACK) must not be reported. The seed was taken from a public
randomness beacon round after the commit under test was fixed, and its signature was verified offline.

Result on the frozen RTL: 950 of 1,180 generated programs used, 19 settings; **5,698 of 5,698 out-of-window
disturbances reported; 0 false reports in 5,697 in-window cases**; 5 cases unjudged; open-drain cases 2 of 2 with 0
false reports in 760. Verdict PASS.

The shadow unit is built into core0 only ([Architecture](architecture.md#shadow-mode)).

## 5. Formal properties

All runs use SymbiYosys on the generated Verilog. Each property was first written in plain text and committed before
the assertion code that binds it to the design. Each run carries cover statements that show the proof is not vacuous,
and assumptions were audited by removing them one at a time: in most rows removal produces a counterexample, and the
rows where it does not are recorded as such. Where a bounded check is used, the required depth is derived from the
shortest violating path and is never lowered to fit.

### 5.1 Proven without a depth bound

| Property | Statement | Method |
|---|---|---|
| P1 | every instruction class takes the cycles of the timing contract, both paths of a timeout WAIT, direct and bit-engine pins | k-induction (k = 20), per core |
| P2 | the loop wrap adds no cycle | k-induction, PDR, per core |
| P4 | FIFOs lose, duplicate and reorder nothing; when full they stall or drop with a flag, never overwrite | k-induction, PDR, per core |
| B1 | bit-engine registers change only at NCO ticks, apart from six listed exceptions | k-induction, PDR, per core |
| P3 | pad to core is always 2 cycles; a pin the chip drives reads back 3 cycles after the write (λ = 3); a crossbar select acts in the next cycle | BMC from an unconstrained state over each clause's history window |
| P5 | the host cannot write the program memory of a running core; the write is refused and flagged | PDR |
| P6 | an open-drain pin never drives high; selecting an open-drain source for `uo_out` is rejected | k-induction, PDR |
| P7 | while reset is low every `uio` output enable is 0 (no clock needed); during the post-reset scrub the boundary drives nothing and the cores are halted | induction from an unconstrained state; k-induction with lemmas |
| P8 | a `uio` pin drives only when LISTEN is off and its source is a driving vpin of a DRIVE-mode core, or ATTN/TRIG_OUT | induction |
| T5 | the scrub covers every program-memory address before any read | k-induction with lemmas; BMC to the required depth 260 |
| F-PASSIVE | while LISTEN is on, no `uio` drives and `uo_out` carries only instrument signals; a SHADOW core drives no pin | induction |
| H-FREEZE | with all cores halted, the scrub done and no host operation, the chip state does not change (listed exceptions) | PDR |
| H1–H3 | host interface: CS_N high resets the frame; an illegal command does nothing; read commands change nothing | PDR |
| T1 | identical pin records imply identical synchronized inputs | k-induction (k = 1) with lemmas, [section 5.3](#53-proofs-added-after-the-freeze) |
| T2 | identical host-operation records imply identical host operations | k-induction (k = 40), PDR |
| T4 | the recorder loses, duplicates and reorders nothing | k-induction (k = 1 and 2) with lemmas, section 5.3 |
| F-SELF-a | under the preconditions of section 5.3, a SHADOW core runs exactly like the same program in DRIVE and reports nothing | k-induction (k = 1) with lemmas, section 5.3 |
| F-SELF-b | the shadow unit reports every out-of-window event in time and nothing inside the window (all 8-bit E, L) | k-induction, PDR, all four vpins |

Also proven: lemmas L1–L10 of the recorder's no-loss argument (L5, L6 and L8 in section 5.3), one lemma of the
host-operation path (section 5.3), and three coverage items proven without a depth bound. M1 (the Cyclesim SRAM stand-in
behaves as the IHP SRAM model) is proven by PDR; all four proof jobs passed again in the final run.

The structural properties T3, T6 and T6′ are checked by netlist scripts: the boundary's only ports are M, OP, clock and
reset, and every boundary and recorder flip-flop is reset. All 7 of 7 are green on the Yosys netlist of the frozen RTL. On
the hardened netlist six of the seven pass. The bit-engine check (B1) cannot attribute three flip-flops, one per core,
by name, because synthesis left a multiplexer alias on them.

An independent next-state proof shows that each is that core's configuration register 0x0E, so the property holds for
them. The check is recorded red with this named exception, valid for this netlist only. Two of its 13 planted bad cases
cannot act on it for the same reason. T7 (the tape encoder and decoder are inverses) is checked by QuickCheck:
7,496 and 13 cases, 0 bad.

### 5.2 Bounded

| Property | Status |
|---|---|
| N1-UART (chip RTL and UART firmware against unmodified third-party UART RTL: every byte right, no frame error, 8N1 at 8 cycles per bit) | **bounded**, as planned: transmit 628 cycles, receive 305, at least two frames each way. The transmit image drives a direct pin, so the bit-engine transmit path is not covered. |

### 5.3 Proofs added after the freeze

At the freeze T1 and T4 were bounded (192 and 106 cycles) and L5, L6 and L8 were not proven. On 2026-12-28 all five were
proven without a depth bound, on the unchanged chip and with the unchanged property files. Together with T2, T3 and T5 to
T7 this makes the claim that the chip has no third input source hold for recordings of any length in STREAM form.

The earlier runs asked the solver to find the invariant by itself. Now it is written by hand. Its main part says where
each word that the recorder has accepted is at any moment: in the queue, in the memory, in the memory's output register,
or delivered. Every line of it is an assertion too, never an assumption, so a wrong line can only make the proof fail.
Two solvers, `yices` and `bitwuzla`, each prove every property by induction over one or two steps.

A tester who had seen neither the invariant nor the program that runs the proofs wrote 38 bad cases: 26 defects in the
recorder and 12 faulty invariant files. The first round refused 37. The one that got through held the chip in reset, so that
everything was true for no reason. A rule on what such a file may drive now refuses it, and the second round refused all 38.

For a defect, "refused" means that the proof fails, not always that the property itself is shown broken. What the
properties do not look at is listed under [Limits](ditto.md#limits) of the recorder.

**A SHADOW core runs exactly like the same program in DRIVE and reports nothing (F-SELF-a).** At the freeze this had
failed: the required depth of 775 cycles was not reached. Only one program and one configuration were checked, to 83 and
23 steps. Since 2026-12-28 it is proven by induction over one step, from reset, for every program and configuration
within its preconditions. Two solvers, `bitwuzla` and `boolector`, each prove it.

The model is new. Two copies of the chip get the same pin levels and the same host operations, and a MODE operation for
core 0 selects DRIVE in one and SHADOW in the other. The preconditions are those of the original property:

- the program has no `INIT` instruction, and LEARN and LISTEN are off;
- once the core runs it does not halt, and its configuration does not change;
- each checked pin watches the pad it would drive;
- the edges of one pin are at least E + L + 3 cycles apart (E and L are the tolerances, early and late).

Leaving out any one of them makes the proof fail. So a program that aligns itself to a real bus with `INIT` is not
covered. A simulated run from reset shows that the preconditions leave room for a working shadow: 15 host operations
start a small program, and two predicted edges are accepted.

A tester who had seen neither the lemmas nor the program that runs them wrote 27 bad cases, 19 defects in the chip and 8
faulty lemma files. All 27 were refused in the first round.

**One lemma of the host-operation path (RUN-036).** While all cores are halted, what a host operation does must not depend
on the pins. At the freeze the proof already passed from every pair of states, but the lemma counted as not proven. We
count a proof only if a planted defect also fails in a run from reset. The search for that run had stopped at its time
limit, near step 280 of about 330.

A simulation of the same two-copy model now gives the run. After one SPI write the planted defect breaks exactly the
assertion it should, and the unmodified chip passes the same run.

The files are in `docs/plans/w15/ind/` (T1, T4, L5, L6, L8, L9), `docs/plans/w15/fsg/` (F-SELF-a) and
`docs/plans/w15/hop/` (RUN-036). In each, `SPEC.md` says what is shown, what is not, and the command that repeats it.

### 5.4 A second solver for proofs that rest on PDR alone

`abc` proves a property by finding an invariant. Some proofs had no other support: H-FREEZE, the reset
case of RUN-036, M1 and the recorder lemmas. There a second solver, `yices`, checked the invariant: it holds after reset,
every step keeps it, and it implies the property.

| Proof | Checked | Attempts |
|---|---|---|
| L2, L3, L4, L5, L7, L10, H-FREEZE | yes | 1 each |
| L1; RUN-036, reset case | yes | 2 each: in the first, `abc` ran out of time |
| M1, program memory, two jobs | yes | 1 each |
| M1, recorder memory, two jobs | yes, clause by clause | 1 each; as one question, `yices` gave no answer within four hours |
| L9 | yes | 4: in the first three, the tool that reads the invariant (over 20,000 clauses) crashed before `yices` started |

L8 failed this check three times: once `abc` ran out of time, and twice it reported "proved" but a step did not keep the
invariant. It counts as proven because of section 5.3 only.

The two invariants for the recorder memory have 16,929 clauses each. A program written for them asks about each clause on
its own; together the answers say the same as the one question. A tester who had not seen it wrote 225 small cases and 6
damaged copies of the real data. All of them now get the expected verdict; on the way one gate had to be corrected and
16 of the cases had to be added.

In the final run the invariant of one of the two H2 proofs failed this check, while the other passed. The failing job was
repeated 20 times. `abc` reported "proved" every time; 17 invariants passed and 3 did not, each because a step did not keep
one of its 2,300 to 2,600 clauses. H2 counts as proven because of the invariants that passed.

### 5.5 The final re-run

All formal jobs behind this page, except those of section 5.3, were run again on the final commit, with that commit's
property files. Assumptions, engines and depths are unchanged. The time limits of 15 long jobs were raised, and 60 of the 69
containers had a lower memory limit than before.

Since the earlier runs, some property files had gained checks and lemmas. H2 and H3 now watch every host-interface
register outside the frame state (88 bits instead of 53). F-SELF-b covers every violation, not only the first.

Every difference in the output was read. The conclusions are the same, with three exceptions:

- the H2 cases of section 6.2;
- the H2 invariant of section 5.4;
- lemma L4, whose job failed in the batch and passed when its container of six jobs was run once more. In the failed run
  `abc` grew to its 2,000 MiB limit in 234.6 s; it normally needs about 1 s.

Jobs that reach their time limit without a verdict are not counted as proofs.

## 6. How strong are the formal checks?

A passing proof says nothing if the property is too weak. Each property was therefore attacked with bad designs
through three channels:

1. seeded random mutations in the logic of the property's view, drawn and judged under a contract fixed in advance
   (section 6.1): **FAIL**;
2. bad designs written from the specification by an author who had not seen the formal tests: 79 cases for 26
   properties;
3. 10 cases picked from a list of 39 candidates.

### 6.1 Seeded mutation: FAIL

**What was run.** Twelve property lines: the instruction-timing property P1, the loop-wrap property P2, the FIFO
property P4 and the bit-engine property B1, each on core 0 and core 1 (core 2 is shown equal to core 1 by a netlist
check, so it was not sampled separately), and the shadow-unit property F-SELF-b on each of its four vpins. Four
mutants per line, 48 in all, were planted with yosys `mutate` into the netlist the proofs run on, drawn with a seed
from a public randomness beacon round that came after the contract and the population were frozen. Each mutant was
run against its line's proofs; one that survived was checked for equivalence with the original and against the other
lines' proofs, and then read against the written specification by a reader who had not seen the test runner's code.

**The contract.** The outcome is FAIL if any mutant breaks behavior that the specification requires and no proof of
that behavior catches it (an *escape*), or if a property's own proof misses it and only another property's proof
catches it. A FAIL stands: a later batch cannot replace it, and an escaped mutant becomes a fixed example that any
changed proof must catch.

**Result.**

| Class | Mutants |
|---|---|
| caught by the proof of its own line | 2 (both on the shadow unit) |
| escape: breaks specified behavior, no proof catches it | 14: 4 against P1 (one where the specification itself leaves the reset values open), 10 against F-SELF-b |
| breaks P1, missed by P1's proof, caught only by P4's | 1 |
| breaks behavior that another line's proof catches | 15 |
| breaks no specified behavior of the view | 15 |
| could not be decided | 1 |

**Outcome: FAIL.** In addition, 14 proof lines (P3, P5, P6, the two parts of P7 with T5, P8, F-PASSIVE, H-FREEZE,
H1, H2, H3, the two directions of N1-UART, T2) have no record in this batch, and a second segment was not run.

**What this means.** Some faults in the instruction decode and timing logic of a core and in the shadow unit change
what the chip is specified to do and still pass the proofs that state that behavior. One cause is visible in the
escapes: P1 takes
the design's own decisions "this word is legal" and "this condition is met" as given, so a fault in that decode is
invisible to it. In the shadow unit the escapes have several causes, for example: on the mutated design only a
helper lemma failed, on a trace not shown to be reachable; a bounded run was too shallow for the tolerance the fault
needs; or the proof jobs of the affected pin could not be built for the mutant. The proofs of P1 and F-SELF-b are
therefore weaker than their statements suggest. The proofs of P1, P2, P4 and B1 caught none of the 32 mutants drawn
for them; of those, 15 broke nothing specified and 12 were caught by another line's proof.

**What it does not mean.** The mutants are planted faults; the unmodified design passes all these proofs and every
protocol, replay and gate-level test above, which are judged by independent means. The result does not show that the
RTL has such a fault, and it does not show that the 14 lines without a record are strong: they were not measured. The
classes are a reader's judgement against the specification; that reading was not calibrated with planted items of
known answer, and a calibrated second reading cannot change the outcome. Nothing in this project is described as
verified by mutation testing.

### 6.2 Bad designs written by hand

Of the 81 valid cases of channels 2 and 3: **27 caught** (the proof turned red), 17 not red, 8 undecided, and 29 that
could not be planted into the view the proof runs on. An undecided case is, for example, a solver failure without a trace. A batch "PASS"
of the runner only means that each batch's unplanted control passed and its known-bad control failed; it does not
measure strength.

One of these verdicts comes from a separate run. In the final batch one H2 case ended undecided: its two longest proof jobs
stopped with a solver error after about 300 s, with the 20 GB container full. Run once more alone on a machine with 32 GB,
it was caught by both. An earlier start of that extra run was cut off before it gave a verdict.

| Property | Bad cases | Reading |
|---|---|---|
| P5 | 4 caught | calibrated |
| P7 | 4 caught | calibrated |
| T5 | 3 caught, 1 not red | calibrated |
| H1 | 3 caught, 1 undecided | calibrated |
| M1 | 3 caught, 1 could not be planted | calibrated |
| H2 | 2 caught, 1 not red (a harmless change, meant to stay green) | calibrated |
| T4 | 2 caught, 1 not red | calibrated |
| F-SELF-a | 2 caught, 1 not red | calibrated (the bounded jobs of the freeze, not the later proof) |
| P3 | 1 caught, 2 not red | weak |
| P6 | 1 caught, 2 undecided, 1 not red | weak |
| P8 | 1 caught, 4 not red | weak |
| T2 | 1 caught, 1 not red, 1 could not be planted | weak |
| H3 | 3 undecided | none went red |
| H-FREEZE | 1 not red, 2 undecided | none went red |
| F-PASSIVE | 5 not red | none went red |
| P1, P2, P4, B1 | 14, none could be planted (core-level view) | no calibration |
| F-SELF-b | 3, none could be planted (isolated shadow view) | no calibration |
| T3, T6 | 3 and 4, none could be planted (netlist scripts, not proofs) | no calibration |
| T7 | 3, none could be planted (Cyclesim, not a proof) | no calibration |
| T1, N1-UART | runs void (controls timed out) | no calibration |

A proven property is therefore described as "proven", with the strength shown in this table and the channel 1 result
above; no property is described as verified by mutation testing. "Not red" and "undecided" cases are to be classified
under rules fixed in advance.

### 6.3 Seeded mutants of the RTL

Layer V6 is two samples, both taken on earlier RTL. In the first, the lockstep comparison ran 173 stimuli against 24
seeded mutants: 7 were caught, 7 were proven harmless and 10 were neither. Ten stimuli written afterwards from the
traces of those ten catch all of them, which shows a repair, not a rate.

The second sample was drawn later, under rules fixed before its seed. The comparison ran 363 stimuli, without those
ten, against 24 counted mutants: 20 were caught, 1 changes behavior and was missed, and 3 stayed undecided. Three
more were proven harmless and replaced, as the rules said. This sample covers the cores and the shadow unit, not the
recorder, the trace port, the host interface or the reset logic. Neither sample was repeated on the frozen RTL. The two samples of
the replay check are in section 3.


## 7. Functional coverage

The coverage-bin list was written with the reference model, from the specification, before the RTL existed.
**Coverage closure is incomplete**: no closure report from the frozen coverage tool was produced, and development
runs show bins still open. Instead of the full closure, one targeted run went after recorder behavior that the
recorded sets above never exercised on the full chip: pair and mark records, interval boundaries, trace ports of 1
and 2 lines, slower trace rates, recorder configuration changed during a recording, overflow, and BOOT-mode
read-back. On the frozen RTL 33 directed rows pass (a 34th, optional, was skipped), with no disagreement between the
RTL and the specification. The bins those rows did not reach stay open.

## 8. Two independent host implementations

The SPI host protocol (isa.md Appendix A) has three host implementations: the driver used by the test benches, a
second one, and a third written from Appendix A and a minimal interface only. Host 1 against host 2: 20 of 20
scenarios without difference. On the frozen RTL, host 1 against host 3 shows no disagreement about chip behavior,
only listed items and timing rows; the comparator's calibration rows all behave as required. One difference is still
open: in one scenario a read-back register differs by 76 cycles between the hosts and has not been classified.

## 9. Hardening and official CI

The frozen RTL was hardened with LibreLane (3.1.0.dev3) for IHP SG13CMOS5L at a clock period of 25 ns (40 MHz).

| Corner | Setup violations | Worst setup slack | Hold violations | Worst hold slack |
|---|---|---|---|---|
| fast, 1.32 V, −40 °C | 0 | +15.542 ns | 0 | **+0.049 ns** |
| slow, 1.08 V, 125 °C | 0 | +1.638 ns | 0 | +0.473 ns |
| typical, 1.20 V, 25 °C | 0 | +10.535 ns | 0 | +0.202 ns |

- Recovery and removal: no violations at any corner (3,129 asynchronous pins); their planted bad cases go red.
- Slew and capacitance: no violations at any corner. Fanout: 213 violations per corner, reported, not gated.
- SRAM power: the four SRAM macros get power from the design's own power-grid script (`tt/harden/protoemu_pdn.tcl`,
  adapted from LibreLane's). A check of the hardening log finds 32 places where a supply stripe crosses a macro. Each
  lies over a pin of the same net, and the check goes red on a planted case where a strap misses its pins. The IR-drop
  step reports all shapes of VPWR and of VGND connected.
- Routing DRC, antenna and power-grid checks: 0 (what the power-grid check covers: see below). The Magic DRC markers that remain all lie inside the four SRAM macro
  boxes (a named exception); the KLayout DRC of the precheck passes.
- LVS: 42,955 devices and 43,019 nets on both sides, "Circuits match uniquely". The four SRAM macros are black
  boxes in LVS, a named exception: the match says nothing about their inside.
- Magic reports illegal overlaps where supply stripes cross the SRAM macros, a third named exception: 42 such
  overlaps, against a bound of 64.
- The netlist against the RTL: LibreLane's equivalence step was switched off. The project's own comparison, run once
  on the whole netlist, found all 3,129 flip-flops and all 386 outputs equal. It is supporting evidence only: its
  program was tried on its own self-test and three mutants, and it knows neither delays nor unknown values.
- Standard cells fill 51.55 % of the core area outside the SRAM macros (555,907 of 1,078,480 µm²).
- Power, as estimated by the tool (not measured, not gated): 9.09 mW in total; worst IR drop 0.285 mV at the typical
  corner.
- Precheck: passes locally on two routes (9 of 9 checks; 10 of 10 under two versions of the Tiny Tapeout support
  tools) and in the official Tiny
  Tapeout workflows on GitHub Actions, which also pass the test and documentation jobs. The GDS takes the custom-GDS
  route of those workflows; its precheck runs KLayout DRC and the zero-area, top-cell name, forbidden-layer,
  boundary, pin and Verilog syntax checks.
- A gate-level self-test inside the hardening job checks the design ID 0x443C9DAA on the product netlist; three
  planted bad cases (no netlist, a wrong expected ID, an inverted MISO) each make it fail.
- This repository's gate-level smoke job `gl-smoke.yaml` reads the design ID from the netlist with the harden's
  cell models; it checks only the netlist's identity and does not replace the gate-level results of section 2.

The fast-corner hold slack of +0.049 ns is the smallest margin in the design. It is not a failure, and no simulation
tests it: gate-level simulation here has no delays. Timing closes at 40 MHz only; the simulation runs at 50 MHz are
functional evidence.

**Why the layout comes by the custom-GDS route.** The harden took 16,318 seconds, about four and a half hours, on a
machine with 4 CPUs. A job on GitHub Actions ends after six hours, and the competition page points large designs to
this route. A harden of an earlier version, tried there with LibreLane 3.1.0.dev8, stopped after about five
minutes at the power-grid step, for the reason below. No complete harden was run there.

**What a newer tool version says about the power grid.** On an earlier layout, LibreLane 3.1.0.dev8 reports 16 shorts
on the supply net VPWR, on layer Metal4. Each is a place where a supply stripe crosses a blocked band in the abstract
(LEF) of an SRAM macro. The version used for the harden, 3.1.0.dev3, reports none because its short check is an empty
function: its 0 covers connectivity only.

In the macros' own layout (GDS) there is no Metal4 and no Via3 under the stripes in that band, in all 8 windows
examined. LVS matches and the KLayout DRC of the precheck passes. We therefore read the 16 reports as a conflict with
the abstract, not with metal. The power-grid script has not changed since that layout, but the newer version was not
run on the final one.

### 9.1 Seeded flip-flop upsets

This is a sample, not a pass or fail test. There is no pass threshold; the numbers are counts of this sample and
nothing more. The plan was fixed and committed before the seed was drawn.

**Fault model.** One flip-flop of the product netlist shows the inverse of its state for one clock cycle. One upset
per run. The simulation is functional gate level, without timing.

**Sample.** Two protocol rows, a UART receive (15,769 recorded cycles) and an SPI master transfer (21,233 cycles).
The candidates are the 3,129 flip-flops at every cycle of each row. A seed from the public beacon picked 40 sites,
20 per row. All 40 ran once and are reported; none was rerun. Only core 0 runs in these rows.

| Class | Meaning | Runs |
|---|---|---|
| masked | nothing differs, end state equal | 4 of 40 |
| latent | nothing observable differs during the run; the end state differs | 26 of 40 |
| caught by the tape | the tape alone shows it | 5 of 40 |
| caught with pad capture | shown only by the tape together with a per-cycle capture of the pads | 2 of 40 |
| caught by the judge or the host | shown only by the protocol judge or the host's own view | 3 of 40 |
| silent | something observable differs and no layer is red | 0 of 40 |

So 10 of 40 upsets changed something observable, and all 10 are in a caught class. Read this with four marks.

- Two of the five tape catches are red because a simulation X reached the trace pads. Silicon would show 0 or 1
  there; what the tape would then look like is not shown.
- One of the three judge or host catches is red only because a byte the host read differs from the fault-free run.
  The judge passed and the host driver raised no flag. A user without a fault-free run would not have been told.
- One upset put a wrong data word into a receive FIFO. The judge failed it, but the tape and its checkpoints stayed
  consistent: a word inside a FIFO is not in the checkpoints, and the host's data pin is outside the recorded
  boundary.
- 16 of the 26 latent runs are in the two idle cores. Whether a latent difference would show in a longer run is
  not known.

The baseline without a fault is not part of this experiment: the 311 fault-free gate-level rows of section 2 pass their
judges and replay with zero mismatches.

## 10. Protocols written after the freeze

The procedure (draw, the off-list choice, the RTL-unchanged check and the autonomy check) is described in
[post-freeze.md](post-freeze.md#1-procedure). Each check was itself calibrated before use: the draw
script against 60 test vectors computed independently and 10 deliberately wrong variants of it; the RTL-unchanged
check goes red when one byte of the RTL source changes, also when the change is hidden from git; the autonomy check on
synthetic records (each criterion with a
red and a green case at its threshold) and on real RTL recordings of our own I2C slave and USB device (pass) and of
a playback firmware and a host round trip (both fail).

One final run per protocol, from a fresh clone of the development repository at one commit, ran every check in
order; each run's own summary is `ok=6 wrong=0`.

| Check | SSI | Manchester | SMBus with PEC |
|---|---|---|---|
| RTL unchanged against the frozen commit; eight pinned files by SHA-256 | PASS; 8 of 8 | PASS; 8 of 8 | PASS; 8 of 8 |
| the same check with one byte added to the RTL sources in a scratch clone (must fail) | fails | fails | fails |
| judged rows on the RTL | 8 of 8 | 12 of 12 | 19 of 19 |
| judged rows on the hardened netlist (no delays, unknown values checked) | 8 of 8 | 12 of 12 | 19 of 19 |
| every row recorded and replayed: on the RTL, at gate level | 0 mismatches, 0 mismatches | 0, 0 | 0, 0 |
| one planted pad flip per gate-level recording (must be reported) | 8 of 8 reported | 12 of 12 | 19 of 19 |
| one row skipped on purpose (each summary must go red) | red | red | red |
| autonomy on the RTL recordings | PASS, L = 0.55 bit times | PASS, L = 3.5 | PASS, L = 1.0725 |
| host-link load during the protocol, runs A and B | 0 %, 0 % | 0 %, 0 % | 0 %, 0 % |
| the reaction measured | first falling clock edge of a read → the MSB on DATA at the next rising edge | the received frame's parity bit → a reply frame, or none | the last bit of the PEC → ACK or NACK of the PEC byte |

**Judges.** SSI: the sigrok `spi` decoder, an unmodified third-party SPI master model (cocotbext-spi) as the master,
and checks derived from SICK's *SSI Interface Description*. Manchester: the sigrok `ook` decoder in Manchester mode,
an independent decoder, and timing and content checks derived from the protocol definition. SMBus: the sigrok `i2c`
decoder plus sequence, PEC and timing checks derived from SMBus 3.3.1. Each judge was written from the
specification by an author who had not seen the firmware, and was calibrated before use on synthetic waveforms, each
check red just outside its threshold and green just inside, and on the RTL with a silent dummy firmware, which failed
as intended.

**What it does not show.** The autonomy check measures one reaction per protocol, decided on the RTL recordings; the
same check on the gate-level recordings, run for information, passes with the same values. The Manchester frame and
reply rule are this project's own; SMBus 3.3.1 only encourages the NACK of a wrong PEC that this project requires;
the SMBus target does not stretch the clock; and an SMBus firmware bug (its own address not acknowledged in two
message kinds that no row tested) was found during this work and fixed in firmware. Details and the parts of each
protocol not covered are in [post-freeze.md](post-freeze.md#4-what-these-results-do-not-show).

**Tests of the judges and of the result scripts.** Before the runs of record, each judge was tested with cases written
by a tester who had not seen its code. After them, the scripts that run the checks and assemble the records went
through two such rounds. The three result records were then reviewed, with the autonomy verdicts recomputed. Results, the gaps
found and the gaps that remain are in
[post-freeze.md, section 3](post-freeze.md#3-how-the-judges-and-the-result-scripts-were-tested).

**Tiers B, C and D.** Twenty-two further programs have a result record: 406 of 406 rows on the RTL, one gate-level
row each, and 44 replays without a mismatch. Sixteen are in
[post-freeze.md, section 6.5](post-freeze.md#65-results), six in
[section 7.5](post-freeze.md#75-state-of-the-attempts). They carry less evidence than the three protocols above: one
gate-level row per program and no autonomy check.

Each of the twenty-two records carries a review. The first four of tier D state one finding each, of form. The
last two state one each, on how their judge's lists were measured
([post-freeze.md, section 6.7](post-freeze.md#67-judges-whose-row-lists-are-measured)).

**How their judges were tested.** A judge is checks plus a row list, and second testers attacked both. At 7 of the 9
judges a tester got a wrong chip passed or a right chip failed; each case is named, with its repair, in
[post-freeze.md, sections 6.6 and 6.7](post-freeze.md#66-how-these-judges-were-tested).

For the five judges behind fourteen of the records, list adequacy was not measured. For the other four the lists
are measured against a stated fault model: by enumeration, by a tester's own wrong chips and by random rows from a
beacon seed. Wrong chips escaped. Each list was repaired twice and then closed. The 14 escapes found on the final
JTAG and SWD lists after that are published, not repaired.

Of the 18 programs that escaped at the SWIM and AM2302 lists, 17 are red on the final lists. One passes the final
AM2302 list; it is published, not repaired.

**The scripts that write the records.** Second testers attacked them in three rounds. The first two were followed
by a repair; the three findings of the third were not repaired and stand open. Each needs an interrupted or
hand-made run. Two leave a mismatched pair of record and raw files in the working tree; the third refuses a correct
pair until a leftover is removed by hand. None makes a failed run green.

Every record rebuilds byte for byte from the raw files of its run, and the runs were made again on the final commit,
with the same results
([post-freeze.md, section 6.8](post-freeze.md#68-the-scripts-that-write-the-result-records)).

## 11. Not done yet

- Gate-level fault injection: done as a seeded sample of 40 upsets without a pass threshold (section 9.1). A
  campaign with a coverage target is not done.
- Randomized differential testing against the reference model with coverage closure on the frozen RTL: not done
  (the 9 directed lockstep stimuli of section 1 pass).
- Coverage closure: incomplete; no closure report (section 7).
- Protocols written after the freeze: the gaps that the tests of the judges and scripts left unguarded are listed in
  [post-freeze.md, section 3](post-freeze.md#3-how-the-judges-and-the-result-scripts-were-tested).
- Tiers B and C ([results](post-freeze.md#65-results)): for tier B and six protocols of tier C, list adequacy of
  the judges was not measured.
- JTAG, SWD and tier D: the lists are measured and closed
  ([how](post-freeze.md#67-judges-whose-row-lists-are-measured)). The named escapes are not repaired. The readers'
  final lists were not attacked again with a tester's wrong chips after their last six rows were added. The final
  SD and serial-bus lists were tried with edited waveform and result files, not with wrong programs.
- SWIM and AM2302 ([how](post-freeze.md#67-judges-whose-row-lists-are-measured)): one wrong program passes all
  21 rows of the final AM2302 list, and the list was not repaired a third time. No fresh wrong program was run
  against the final lists; the 18 earlier escapes were. The round after the repair of the check used real
  programs only. SWIM is the low-speed format only.

- The scripts that write the result records: three findings of the third round stand open, and the adapter for the
  tier D judges was not tested by a second tester
  ([section 6.8](post-freeze.md#68-the-scripts-that-write-the-result-records)).
- The freeze-test generator covers STREAM tapes only, and was calibrated on one tape.
- Not fabricated. Every statement about silicon or the demo board (pin timing, trace-port capture bandwidth, board
  behavior) is expected, not measured.
- Seeded mutation of the formal checks, second segment; the 14 proof lines without a record.
- Known limits of the checks, stated above: F-SELF-a proven under stated preconditions only; seeded mutation of the formal
  checks FAIL; R1 seeded calibration not established; calibration of the formal checks partial.
- Known limits of the evidence: gate level without delays; nothing measured on silicon.

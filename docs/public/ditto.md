# Ditto: the chip records itself, and the record replays on its own source

Contents: [What is recorded](#what-is-recorded) · [Why that is enough](#why-that-is-enough) ·
[Why record after the synchronizer](#why-record-after-the-synchronizer) · [What replay gives](#what-replay-gives) ·
[Results](#results) · [Limits](#limits) · [Demonstrations](#demonstrations) · [Try it](#try-it) ·
[Prior art](#prior-art)

## What is recorded

Two things determine what the chip does:

- **M**, the values of its 13 external input pins (`ui_in[4:0]`, `uio_in[7:0]`) after the on-chip two-flop
  synchronizers;
- **OP**, every host operation that changes state: program and configuration writes, core control, FIFO pushes and
  pops, event and register writes.

An on-chip recorder logs every change of M and every OP as a stream of 16-bit words, the *tape*. It adds
*checkpoints*: a 32-bit checksum (a MISR) over the pad outputs and the three program counters. Every tape carries
the *design ID*, the first 32 bits of the SHA-256 of the Hardcaml source.

Some things are left out on purpose. A pad that the chip itself drives push-pull is masked: replay rebuilds its
value. No internal state and no output is recorded: replay recomputes them, and the checkpoints check them. Host
reads are not recorded: they change nothing.

The tape leaves the chip in one of two ways:

- **STREAM**: over a trace port of 1, 2 or 4 TRACE lines plus FRAME on `uo_out`. With 4 lines at 40 MHz that is
  5.0 million words per second, at the fastest trace divider setting on silicon (`k_trace` of one, not the default).
- **BOOT**: into a 512x16 on-chip memory that the host reads back over SPI. It holds about 0.1 s of an idle bus,
  less on an active one. It is a short boot-segment recorder, not a flight recorder.

## Why that is enough

All behavior of the chip sits inside a *replay boundary*: the three cores with their program memories, the shadow
unit, the crossbar, the readback delay, the event flags, all configuration and a cycle counter. The boundary is one
synchronous machine on one clock:

    state(t+1) = f(state(t), M(t), OP(t))

The synchronizers, the SPI host interface, the recorder and the trace port are outside it.

The claim is that the boundary has no third input: nothing besides M and OP can influence it. It is split into
seven parts, each checked by its own means.

| Part | Statement | Status |
|---|---|---|
| T1 | identical pin records imply identical M | proven without a depth bound |
| T2 | identical host-operation records imply identical OP | proven without a depth bound |
| T3 | the boundary's only ports are M, OP, clock and reset | netlist script, green |
| T4 | the recorder loses, duplicates and reorders nothing, or says OVERFLOW first | proven without a depth bound |
| T5 | the memory scrub after reset covers every program address before any read | proven without a depth bound |
| T6, T6′ | every flip-flop of the boundary and of the recorder is reset | netlist scripts, green |
| T7 | the tape encoder and decoder are inverses | QuickCheck: 7,496 and 13 cases, 0 bad |

The claim is made for recordings in STREAM form, without a depth bound. T1 and T4 were bounded (192 and 106 cycles)
until 2026-12-28; the proofs without a bound were added after the freeze, on the unchanged chip and properties. The
proofs, their strength and the failed mutation contract are in
[Verification, sections 5 and 6](verification.md#5-formal-properties).

## Why record after the synchronizer

A logic analyzer samples the pins with its own clock phase. Some input edges then land one cycle away from where
the chip's synchronizers put them. Nothing shows that a model fed from the analyzer saw what the chip saw.

This was measured on the reference model, with an ideal analyzer offset by a phase φ from the chip's first
synchronizer stage. A fraction |φ|/T of the input edges moved to the neighboring cycle, each by exactly one cycle. A
model fed from the analyzer disagreed with the chip cycle by cycle. Replay from the chip's own tape matched at every
phase.

And that analyzer was ideal: no jitter, the same clock. On silicon, an edge inside the synchronizer's aperture
cannot be predicted at all. The tape records what the synchronizers actually resolved.

## What replay gives

The replay tool decodes the tape and looks its design ID up. It then builds a cycle-accurate simulation of the
boundary from that Hardcaml source and steps it with the recorded M and OP.

- Every internal signal of every cycle is visible: program counters, registers, shift registers, FIFOs, timers.
- At every checkpoint the tool compares its checksum with the tape's. At the first mismatch it stops and reports
  the window between the last matching checkpoint and the failing one.
- With a reference trace of the pad outputs, it also compares every boundary-driven pad output in every cycle and
  reports the first differing cycle and pad.

Shadow mode profits too. The record of a shadow-mode report (cycle, program counter, pin, timing error) is state
inside the boundary, so a tape replays the cause of a report. Shadow mode itself is described in
[Architecture](architecture.md#shadow-mode); its test is in
[Verification, section 4](verification.md#4-shadow-mode-on-the-rtl-rs-1).

## Results

| Set | Recorded runs replayed | Mismatches |
|---|---|---|
| RTL, the frozen set of 372 runs (the 311 protocol runs of the four designed-for protocols, 40 calibration rows, 21 recorder tests) | 372 of 372; 10,179 checkpoints | 0 |
| Gate level, the same 311 protocol runs | 311 of 311; 9,925 checkpoints | 0 |
| The three post-freeze protocols, on the RTL | 39 of 39 (8, 12 and 19) | 0 |
| The three post-freeze protocols, at gate level | 39 of 39 | 0 |
| RTL with every input edge randomly delayed by 0 or 1 cycle in the synchronizer | 361 of 361, and 6 of 6 for USB rows added later | 0 |

For each of the 350 judged protocol runs (311 and 39), the same row was recorded and replayed with zero mismatches,
on the RTL and at gate level. The judged run and the recorded run of a row can be two simulations. For the
post-freeze protocols, and for USB on the RTL, they are. While it records, the chip drives its trace pads, which
two of the three post-freeze judges require to stay quiet. A judge's verdict on such a recorded run is therefore
information only.

The replay check was shown to fail on bad inputs. A cycle-count fault planted in the Verilog makes the replay
mismatch. One flipped program-counter bit in the middle of a replay is caught at the next checkpoint. A memory
stand-in that does not hold its output makes the replay fail. In the post-freeze runs, one planted pad flip in each
of the 39 gate-level recordings was reported exactly.

Details: [Verification, section 3](verification.md#3-record-and-replay-ditto).

## Limits

- **Overflow.** Exact replay is claimed only for tapes without OVERFLOW. If traffic exceeds what the recorder can
  carry, the tape gets an OVERFLOW record, and replay stops at that cycle and says so. Nothing is dropped silently.
  `docs/specs/tape.md` §12 lists the configurations that never overflow under worst-case traffic.
- **What the completeness proof covers.** T1 says that the pin records determine every input value of every cycle; T4
  that every record due is made, whole, in order and delivered. Neither proof looks at every field: a constant error in
  an interval count, or two pins exchanged in a record, would pass them. Catching those is left to the replays above.
- **What a zero-mismatch replay shows.** It shows that the chip agrees with its own source. It does not show that a
  protocol is right. Protocol correctness comes from the third-party judges and from the formal UART check, which
  does not cover the bit-engine transmit path.
- **Calibration with random mutants: not established.** The calibration of replay with randomly drawn mutants did
  not reach its preset bar ([Verification, section 3](verification.md#3-record-and-replay-ditto)).
- **No silicon.** Trace-port capture bandwidth on the demo board is not verified. Every silicon capture figure is
  expected, not measured.
- **BOOT tapes.** Replay of BOOT-mode tapes is not part of the verified replay set.
- **`ditto freeze-test`** turns a recorded run into a dune expect test (`docs/specs/tape.md` §13.6).
  It is built for STREAM tapes. From a tape it writes a test whose expected text is "all N checkpoints match", and it
  refuses a tape whose replay mismatches. A seeded calibration on one tape passed: the generated test is green on
  the original and red with the words of a corrupted copy. BOOT tapes are not covered.
- **Shadow mode** is built into core0 only.

## Demonstrations

Three demonstrations, each with its own page; the first two use one recorded run. In the development repository
page checks hold each page to its recorded run; how strong they were measured to be, and their known holes, are
under [limits of the page checks](demo-run.md#limits-of-the-page-checks). One command runs all three:
[running the demonstrations](demo-run.md).

### Record once, decode many

The specification states the property: a recorded input stream can be replayed against different passive firmware,
and the result is exact. Passive firmware drives nothing that the other device reacts to. For firmware that does
drive, the tool reports the first cycle at which its outputs differ from the recorded run. After that cycle the
recorded inputs no longer describe what the other device would have done.

The demonstration takes one recorded UART receive run and decodes it again offline, with another sample point
and with other firmware. Each offline result is compared with a run of the chip itself.

Page: [Record once, decode many](demo-decode-many.md).
One changed host operation, replayed on the first recording, predicts the later chip run's tape byte for byte (359
of 359 words, same SHA-256). Three more decoders were predicted from that recording and committed before their chip
runs; each chip tape equals its prediction word for word (360, 360 and 288 words). Command:
`bash docs/plans/w11/ditto/d3/run-d3.sh`.

### Time travel

The demonstration uses the same recorded run. Every frame on the wire is valid, yet the chip delivered two words with
the parity-error flag. That is the finding described in
[Verification, section 3](verification.md#3-record-and-replay-ditto), made with a simulated extra synchronizer delay.
The reader opens the recording and walks back from the flagged word to the cycle and the firmware line that caused
it.

Page: [Time travel](demo-time-travel.md).
`bash docs/plans/w11/ditto/d1/run-d1.sh` replays the recording, walks back from word 14 (0555, pushed in cycle
13513) to the input edge of cycle 13497 that fell between the engine's sample (13496) and the firmware's (13498),
and ends with `verdict=PASS`; 184 seconds in the recorded run, build included.

### Someone else's defect, predicted before the run

A third-party I2C master that clocks at half the speed asked for is reported by the shadow in the first bit.
Of that report, 15 fields were written down before the shadow ran on the recording. Each came out as predicted in the
offline replay, in the reference model and on chip, wherever it can be seen (44 comparisons).

Page: [Someone else's defect](demo-shadow-defect.md). Command: `bash docs/plans/w11/ditto/b7/run-b7.sh`.

## Try it

One command runs the three demonstrations and the checks that must fail in the project's Docker image. It writes
nothing into the clone and its last line is a verdict, `DEMOS SUMMARY ... verdict=PASS`. The image, the command
and the time it takes are in [running the demonstrations](demo-run.md).

The Ditto tools have their own run list and unit tests (`tools/ditto/README.txt`, "Build and test"). The run list
records every Ditto run on the reference model, encodes the tapes, decodes and replays them, and checks the
corrupted-tape cases: a flipped checkpoint bit, a dropped record, a moved host operation. Unlike the one command,
it builds and writes inside the clone. The unit tests run in the same image, from the root of a writable clone:

```
bash tools/ditto/test/run_tests.sh
```

The replays of the [Results](#results) table were made on the project's build machine, started by launcher scripts
that need that machine. Most are not published; a few launchers are still here and do not run without that machine.
The RTL replay tool itself is in `tools/ditto/rtl/`. This repository has no one command
that repeats those runs; their raw outputs are kept in the development repository and can be shown on request.

What can be repeated here is the replay inside the three demonstrations: the first two replay committed
recordings, and the third makes two new RTL simulations and compares their tapes with those the offline replay
predicts.

## Prior art

Record and replay is established practice and is not claimed as new here. Examples are rr (O'Callahan et al., USENIX
ATC 2017), the hardware Flight Data Recorder (Xu, Bodik, Hill, ISCA 2003) and BugNet (Narayanasamy, Pokam, Calder,
ISCA 2005). For observation without replay there is processor trace, such as the Arm Embedded Trace Macrocell.

Two simpler techniques are also established and are not claimed as new. With *pin readback*, a device compares the
level on a pin with the bit it is driving, which checks only its own output. A *listen-only* receiver decodes a bus
without driving it. It reports what was sent, not when each edge should have come. A logic analyzer feeding a model
samples the pins at its own clock phase; [the section above](#why-record-after-the-synchronizer) shows what that
changes.

Shadow mode resembles the drive/compare of automatic test equipment. There a tester drives a device's inputs and
compares its outputs with expected values at set times in each test cycle, all taken from a vector set stored
before the test. In shadow mode the expected edges are not stored in advance. The same firmware that would drive
the bus predicts them as it runs, with an early and a late tolerance, and never waits for the bus.

### In the same contest

Several entries of the contest this chip was made for have a part of this. The descriptions come from their public
GitHub repositories, read on 2026-12-28. The dates are those of their commits, and we ran none of their code.

- **wirespec** (`dwan-ith/wirespec`) records every value its core takes from outside, rebuilds every
  register and pin in every cycle, and has a time-travel debugger (2026-12-07). Its proofs on the RTL that nothing
  reaches the core unrecorded, for any program and any length, were public on 2026-12-23, five days before ours lost
  their depth bound. Its record is compact because it holds what the program read, and so replays that program.
- **escapement** (`parthDOOM/escapement`) keeps a tape of its synchronized pins, replays it in its
  instruction simulator and compares a digest with the board's (2026-10-17). Its programs run on an FPGA; ours have not
  run on any hardware.
- **TD-µT** (`JessicaTemplet/td-ut-protocol-emulator`), also written in Hardcaml, has a shadow mode: an engine runs the
  same program with its pads released and logs each mismatch with time and program counter (2026-10-25). A proof without
  a depth bound that a shadow of a driving program logs nothing followed on 2026-12-10; ours is of 2026-12-28.
- **proteus** (`MikeKovetsky/proteus`, 2026-12-22) and `Elgoghel/tt-protocol-emulator` (2026-12-17) also compare a bus
  with a prediction made on the chip.

What protoemu puts together:

- The record holds the synchronized pins and every host operation of the whole chip. So it replays on the chip's own
  Hardcaml source, and also against other listening firmware.
- A proof shows that this record is complete.
- Shadow mode runs inside the recorded boundary, so each of its reports can be replayed to its cause.

# protoemu

protoemu is a protocol emulator chip for Tiny Tapeout (IHP SG13CMOS5L, 8x4 tiles, 40 MHz): three small programmable
cores speak serial protocols from firmware, and a recorder lets every run be replayed exactly. Unlike a logic
analyzer feeding a model, it records the inputs as its own synchronizers resolved them, so a replay reproduces what
the chip did cycle by cycle.

Firmware for 26 protocols passes its judge's rows on the unchanged chip. The chip was designed for 4. Five were
written before the freeze as limit probes, 8 after it from the project's own candidate list. Others chose 3 after
the freeze: a public randomness beacon drew 2, a language model picked 1. A census of a third-party decoder library
left 6 more, ordered by a public beacon: all 6 were attempted, and 6 pass. A *judge* is a program that decides
whether a test run (a *row*) is correct.

A host microcontroller loads and feeds the cores over SPI. The RTL is frozen and hardened, and passes the official
Tiny Tapeout precheck. The chip is not fabricated: every result here comes from simulation.

## Main points

1. **The chip records what decides its behavior, and the record replays on its own source.** Everything the chip does
   follows from its inputs, as its own synchronizers resolved them, and from the host's operations. The chip logs both.
   That log (the *tape*) replays cycle by cycle on its Hardcaml source, with every internal signal
   visible. It holds the pins, not what one program read, so it also replays other listening firmware. For each
   of the 350 judged protocol rows, a recorded run replayed with zero mismatches. [Ditto](docs/public/ditto.md).
2. **The same firmware can watch a bus instead of driving it.** A core can run its firmware while driving nothing.
   It predicts each edge it would have driven and latches the first departure of the bus: cycle, program counter,
   pin, and cycles early or late. In RTL simulation this *shadow mode* reported all 5,698 disturbances outside the
   tolerance and none of the 5,697 inside it. The recording of such a run replays the cause of the report.
   [Shadow mode](docs/public/architecture.md#shadow-mode).
3. **Others chose protocols for it after the design was frozen.** A public randomness beacon drew two from a fixed
   list of ten; a language model without access to this repository picked a third. All three (Manchester, SMBus with
   PEC, SSI) pass all 39 judged tests on the unchanged chip, RTL and gate level. An *autonomy* check shows the chip,
   not the host, answering. Rules written beforehand cut 111 third-party decoders to six. All pass, the last two
   also on [rows added after their freeze](docs/public/post-freeze.md#75-state-of-the-attempts). [More](docs/public/post-freeze.md).
4. **The checks were tested, and failures are reported.** Every judge behind the results below has cases that must
   fail, and fails them. Testers who had not seen the judges' code then attacked them: none of 320 cases got a wrong
   chip past the three post-freeze judges of tier A on a complete waveform file. In the later tiers some did, and
   right chips were failed; [each miss and its repair is listed](docs/public/post-freeze.md#66-how-these-judges-were-tested). The
   seeded mutation test of the formal proofs failed: 14 of 48 planted faults escaped.
   [Verification](docs/public/verification.md#summary).

None of these ideas is claimed as new. Other entries of the same contest record and replay, have a shadow mode, or
draw protocols after the freeze; [Prior art](docs/public/ditto.md#prior-art) names them and says where they are stronger.

```mermaid
flowchart LR
  subgraph chip["protoemu"]
    sync["2-flop synchronizers"]
    hif["SPI host interface"]
    core["3 cores, crossbar, shadow unit"]
    rec["recorder"]
    sync -->|"M: 13 inputs"| core
    hif -->|"OP: host operations"| core
    sync --> rec
    hif --> rec
    core -->|"pad outputs, PCs"| rec
  end
  dev["other device"] -->|pins| sync
  host["host MCU"] -->|SPI| hif
  rec -->|tape| replay["replay on the Hardcaml source"]
  replay --> view["every signal, every cycle"]
```

The recorder logs M and OP, plus checksums of the pad outputs and program counters (PCs). Replay recomputes
everything else and compares the checksums. Full block diagram: [Architecture](docs/public/architecture.md#block-diagram).

The 8x4 tiles hold four SRAM macros: a 256x16 program memory per core and a 512x16 record memory. Outside
them, standard cells fill 51.55 % of the core area. They pay for three cores, the recorder and the shadow unit:
2,329 of 3,129 flip-flops are in the cores, 350 in the recorder.

## Protocols

Every program fits one 256-word core; every row runs on the frozen RTL. SPI fills two rows and counts once. A sixth probe, pulse-width capture, has no outside specification and is not counted. Judges in
code font are sigrok decoders. Details: [Protocols](docs/public/protocols.md).

| Tier | Protocol | Role | Words | Judge | RTL rows | Gate level | Replay mismatches |
|---|---|---|---|---|---|---|---|
| A | UART | transmit, receive | 46, 31 | sigrok, cocotbext-uart | 119/119 | 119/119 | 0 |
| A | SPI | master | 77 | sigrok | 40/40 | 40/40 | 0 |
| A | I2C | master, slave | 64, 69 | sigrok, cocotbext-i2c | 62/62 | 62/62 | 0 |
| A | USB low speed | device | 106 | sigrok | 90/90 | 90/90 | 0 |
| A | Manchester, drawn | receive, reply | 76 | sigrok `ook` | 12/12 | 12/12 | 0 |
| A | SMBus with PEC, drawn | target | 227 | sigrok `i2c` | 19/19 | 19/19 | 0 |
| A | SSI, off-list | encoder | 32 | sigrok `spi`, cocotbext-spi | 8/8 | 8/8 | 0 |
| B | SPI | slave | 26 | `spi`, cocotbext-spi | 8/8 | 1/1 | 0 |
| B | I2S | transmitter | 34 | `i2s` | 6/6 | 1/1 | 0 |
| B | DMX512 | transmitter | 29 | `dmx512` | 6/6 | 1/1 | 0 |
| B | NEC infrared | transmitter, receiver | 65, 46 | `ir_nec`, for the receiver on the stimulus | 4/4, 5/5 | 1/1, 1/1 | 0 |
| B | Wiegand | receiver | 12 | `wiegand`, on the stimulus | 5/5 | 1/1 | 0 |
| B | Quadrature | x4 counter | 25 | `graycode`, on the stimulus | 4/4 | 1/1 | 0 |
| B | Pulse width | capture | 10 | no decoder: own contract | 3/3 | 1/1 | 0 |
| C | LIN 2.2A | slave | 62 | `uart`, `lin` | 12/12 | 1/1 | 0 |
| C | 1-Wire | slave | 91 | `onewire_link`, `onewire_network` | 10/10 | 1/1 | 0 |
| C | PS/2 | device | 170 | `ps2` | 13/13 | 1/1 | 0 |
| C | MDIO clause 22 | PHY | 108 | `mdio` | 12/12 | 1/1 | 0 |
| C | CAN 2.0A | transmit node | 96 | `can` | 18/18 | 1/1 | 0 |
| C | WS2812B | forwarding pixel | 37 | `rgb_led_ws281x` | 15/15 | 1/1 | 0 |
| C | JTAG | TAP | 99 | `jtag` | 49/49 | 1/1 | 0 |
| C | SWD | target | 173 | `swd` | 65/65 | 1/1 | 0 |
| D | EM4305 | reader | 61 | `em4305` | 34/34 | 1/1 | 0 |
| D | SD card | host | 160 | `sdcard_sd` | 25/25 | 1/1 | 0 |
| D | T55xx | reader | 60 | `t55xx` | 32/32 | 1/1 | 0 |
| D | Commodore serial bus | controller | 107 | `iec` | 18/18 | 1/1 | 0 |
| D | SWIM, low speed | device | 188 | `swim` | 41/41 | 1/1 | 0 |
| D | AM2302 | sensor | 134 | `am230x` | 21/21 | 1/1 | 0 |

- **Tier A**: third-party decoders, cases that must fail, every row on the RTL and at gate level, every row
  recorded and replayed.
- **Tier B**: limit probes written before the freeze; judged after it by authors who never saw the firmware.
  One gate-level row each, replayed; tiers C and D likewise.
- **Tier C**: the eight candidates not drawn, written after the freeze.
- **Tier D**: six left by a census of a decoder library, in beacon order.

List adequacy was not measured for tier B and the first six of tier C; where measured,
[most lists let some wrong chips pass](docs/public/post-freeze.md#67-judges-whose-row-lists-are-measured).

## Where to look

- **Ten minutes.** This page, then [Ditto](docs/public/ditto.md) with its three demonstrations:
  [record once, decode many](docs/public/demo-decode-many.md), [time travel](docs/public/demo-time-travel.md) and
  [someone else's defect](docs/public/demo-shadow-defect.md).
- **One hour.** One command runs the three Ditto demonstrations, with the checks of their outputs, in the
  project's Docker image, writes nothing into the clone and ends with a verdict.
  [Running the demonstrations](docs/public/demo-run.md) gives the image's build line. Then, from the root of the clone:

  ```
  docker run --rm --network none -v "$PWD":/src:ro -w /src protoemu-hdl \
  bash docs/plans/w11/ditto/run-demos.sh --no-page-checks all
  ```

  The flag leaves out the checks of the pages against their recorded runs. For the protocol, follow the SSI
  encoder in [the tutorial, sections 6 and 7](docs/public/new-protocol-tutorial.md#6-check-on-the-reference-model).
- **A day.** [Verification](docs/public/verification.md); the specifications `docs/specs/isa.md` and
  `docs/specs/tape.md`; [Architecture](docs/public/architecture.md) with the [repository map](docs/public/architecture.md#repository-map);
  the [ISA quick reference](docs/public/isa-quickref.md).
- **The toolchain.** The assembler is `tools/asm/` (`pasm`), the runner of the reference model `tools/modelrun/`,
  and the firmware `fw/`, one directory per protocol, with the host driver in `fw/host/`.
  [The tutorial](docs/public/new-protocol-tutorial.md) takes one protocol through all three.

## What this does not show

- **No silicon.** Pin timing, trace-port bandwidth and board behavior are expected, not measured.
  [More](docs/public/verification.md#11-not-done-yet)
- **Fault injection is a sample.** 40 seeded flip-flop upsets at gate level, no pass threshold: 30 changed nothing
  observable, 10 were noticed, one only against a fault-free run.
  [More](docs/public/verification.md#91-seeded-flip-flop-upsets)
- **Gate level is functional only.** Simulation has no delays. Timing comes from static analysis at 40 MHz; the
  smallest hold slack is +0.049 ns. [More](docs/public/verification.md#9-hardening-and-official-ci)
- **The power grid was checked with one tool version.** A newer version reports 16 shorts on an earlier layout. They
  are against the abstract of the SRAM macros; the macros' layout has no metal of that layer there.
  [More](docs/public/verification.md#9-hardening-and-official-ci)
- **Replay shows agreement, not correctness.** Zero mismatches mean the chip agrees with its own source. OVERFLOW
  stops a replay. BOOT-mode tapes are not in the verified set. Calibration with random mutants was not established.
  The freeze-test tool covers STREAM tapes only, calibrated on one tape. [More](docs/public/ditto.md#limits)
- **Formal gaps.** That a shadow core runs like a driving one is proven only
  [under stated preconditions](docs/public/verification.md#53-proofs-added-after-the-freeze). Seeded mutation
  [failed](docs/public/verification.md#61-seeded-mutation-fail).
- **Shadow mode** is in core0 only, and 5 of its test cases were unjudged.
  [More](docs/public/verification.md#4-shadow-mode-on-the-rtl-rs-1)
- **USB is tested in part.** No judged row covers bus reset, STALL, NAK flow control on OUT, DATA2 or transaction
  timeouts. The host answers control requests and sets the data toggle. [More](docs/public/protocols.md#usb-low-speed-device)
- **Post-freeze protocols are subsets.** Manchester's frame is our own; the SMBus target does not stretch the clock;
  one reaction per protocol is measured. [More](docs/public/post-freeze.md#4-what-these-results-do-not-show)
- **Tiers B, C and D carry less evidence.** One gate-level row each, no autonomy check. A measured ratio counts one
  tester's wrong chips, not all possible ones; 14 named JTAG and SWD escapes stay. The lists of the two 125 kHz readers let a third of one
  tester's wrong chips pass when last measured. The scripts' tier D adapters had no second
  tester. One wrong AM2302 program passes its final list, a hole that is known and not repaired. SWIM is the
  low-speed format only.
  [More](docs/public/post-freeze.md#6-tiers-b-and-c)

## About this repository

This repository holds the product and these pages. It was assembled from a private development repository.
`INDEX.md` lists where things are.

- **Exactly the frozen state** (the RTL was frozen on 2026-12-21): `hw/`, `docs/specs/tape.md`, and the hardened
  files in the directories `gds`, `gl` and `lef`. `docs/specs/isa.md` is the frozen text except one line of section
  8.17, reworded in this repository to name techniques instead of two other projects. To check, from the root of the
  clone:

  ```
  python3 tools/ditto/design_id.py hw --id-file rtl/design_id.ml
  find gds gl lef -type f -exec sha256sum {} +
  ```

  The first line prints the design ID `0x443C9DAA`. The three checksums must equal those of the same file names
  in `docs/plans/w9/w10h/w10/tt_submission.sha256`.
- **Everything else** is the development file byte for byte, with three exceptions:
  - The pages in `docs/public/` had their comments removed. `README.md` and `docs/info.md` are copies of two of them,
    with adapted links.
  - `PUBLIC-EDITS.tsv` at the top of the repository lists the edited files. In 26 files, references to internal
    working documents and working notes were removed (40 lines); in one more file, a scratch path was replaced
    (1 line). The line of `docs/specs/isa.md` is listed too. No line was added to these files or taken away.
  - These files were written for this repository: `INDEX.md`, `NOTICE`, `PUBLIC-EDITS.tsv` itself and
    `tools/hostguard/hostguard.sh` (a pass-through that runs its arguments unchanged). `.gitignore` is a Tiny Tapeout
    template's, without two of its lines (`*.vcd` and `runs`, which match files here). So were four files with the
    checksum lines of third-party decoder files that the judges' runners look up. The development versions of three
    of the four also hold excerpts of the decoders' sources, which are not redistributed.
- **Working labels.** Specifications, READMEs and comments were written during development and are published as
  they were. They name work packages, decision numbers, roles, a second machine and paths that are not in this
  repository. Most launcher scripts of that machine and the lists of fetched documents are not here. A few launchers
  are still here and do not run without that machine. The commands on these pages are the ones that work here.
- **Hashes.** Where a file of the edit list is named with a hash elsewhere, the hash is the development file's.
- **Not here.** The result records, the raw outputs of the development runs and the bench of the gate-level protocol
  rows are kept in the development repository. They can be shown on request: through the organizers of the
  competition, or by an issue in this repository.
- **The ledger check of the judges passes here**: `python3 tools/ledger/ledger_check.py test/ledger.yaml` ends
  with exit status 0 and 131 `OK` lines.
- **Cannot be checked again here**: the calibration of the coverage report tool (`tools/coverage/`), which reads
  two development records. For the judge of JTAG and SWD, 6 of 47 offline tests and the calibration step read
  decoder excerpts, kept outputs of a development run and a tester's rows. In the judge image,
  `bash docs/plans/w11/judge-c4/bench/run-c4.sh PUBLIC offline cal` therefore ends with
  `C4RUN SUMMARY ok=4 wrong=2`; three of the tests and the calibration stop with `KeyError: 'Decoder'`. The other
  41 tests pass.
- **Fails here too**: 2 of the 25 offline tests of the USB bench (`docs/plans/w9/u/usbgc/`). They read a recorded
  comparison with the reference model that is not in this repository. The four test scripts in `env/harden/` fail too:
  three stage a commit of the development repository, one unpacks an archive of a run that is not here.

## License

Apache License 2.0 for the project's own files: `LICENSE`. Third-party files keep their licenses. `NOTICE` lists
them with their paths; `test/vendor/THIRD_PARTY.tsv` gives the source, the commit and the license of each.

## Tooling

The whole project was carried out using Claude.


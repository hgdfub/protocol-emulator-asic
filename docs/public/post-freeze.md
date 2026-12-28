# Protocols written after the RTL freeze

The chip was designed to be programmable, so the real test is a protocol it was not designed for. Three such
protocols now run as firmware on the frozen chip: Manchester, SMBus with PEC, and SSI. This page says how they were chosen,
how they were checked, what the results are, and what the results do not show.

The rules of section 1 were fixed and committed together with the frozen RTL, before anything was drawn.

Sections 6 and 7 cover the protocols that came after these three: tiers B and C, and tier D, a census of a
third-party decoder library.

The firmware (`fw/`), the judges' code (`test/judges/`) and the tools this page names by path are in this
repository; `INDEX.md` at its root gives the path of each judge's profile, row lists and bench. The result records,
the working files of the census and the raw outputs of the development runs are kept in the development repository
and can be shown on request. Commit ids and commit times on this page are of that private repository.

Contents: [1. Procedure](#1-procedure) · [2. Results](#2-results) ·
[3. How the judges and the result scripts were tested](#3-how-the-judges-and-the-result-scripts-were-tested) ·
[4. What these results do not show](#4-what-these-results-do-not-show) · [5. Draw record](#5-draw-record) ·
[6. Tiers B and C](#6-tiers-b-and-c) ·
[7. Tier D: a census of a decoder library](#7-tier-d-a-census-of-a-decoder-library)

## 1. Procedure

### 1.1 Draw

The candidates, in a fixed order, were 1-Wire, PS/2, JTAG, SWD, a single-master CAN frame without arbitration,
WS2812, LIN slave, Manchester, MDIO clause 22 and SMBus with PEC. Each had a fixed role for the chip.

The draw has two inputs. One is the id of the frozen commit. The other is the randomness of the first round of the
drand public beacon (quicknet) that came more than 60 s after the time the id was reported.

S = SHA-256(commit id ‖ randomness). The first protocol is index U₀ mod 10. The second is drawn from the remaining
nine with U₁ mod 9. U_j is SHA-256(S ‖ j as 4 bytes, big-endian), read as a big-endian number.

The draw script was frozen with 60 test vectors computed independently with shell tools. A drawn protocol that
cannot be done is reported as a failure, never redrawn.

### 1.2 Off-list protocol

A fixed prompt describes the chip's limits: at most 4 signal lines, two-level 3.3 V logic, 1 kbit/s to 1 Mbit/s, and
timing tolerances no tighter than ±50 ns. It asks for a protocol that needs a response to the other device within 8
bit times. It excludes the listed and the already demonstrated protocols.

The prompt was given once to a language model with no tools and no access to this repository (Claude Opus 5.5, in
a new session that saw only the prompt). Its ranked answers
were checked in order against the published specifications. The first that met every limit is the third protocol,
with the role and rate it proposed. The prompt and the full answer are published in [gd/](gd/README.md).

### 1.3 RTL unchanged

`tools/gd/hwdiff.sh` compares `hw/`, `tt/src/` and the source fields of `tt/info.yaml` with the tag `rtl-freeze`. It
fails on any change, including files that are added, deleted, renamed, linked or hidden from git. The tag belongs to
the development repository; how the frozen state is checked in this one is in the
[README](README.md#about-this-repository).

The chip view used for hardening, the two SRAM port views and the files the checking scripts depend on are compared
byte for byte with their frozen SHA-256.

### 1.4 Autonomy

Each new protocol must show at least one reaction that the chip makes on its own. The same firmware, configuration
and host script run twice. The second run differs only in one declared place on the other device's lines, for
example one bit flipped or an acknowledge withheld.

The test passes only if three things hold:

- the chip's output changes after that difference and within k = 8 bit times;
- the host's pins and all other inputs are identical in both runs up to that point;
- the host link is busy at most 30 % of the protocol's active time (an idle stretch counts as at most 64 bit times).

A "player" firmware that only plays a bit stream the host computed in advance fails: its output does not change. A
host that reads the input and answers also fails: its pins differ before the reaction.

On the RTL these two bad designs fail as intended. Our own I2C slave and USB device pass. They react after 1.98 bit
times (I2C at 400 kHz), 1.975 (I2C at 100 kHz) and 6.04 bit times (USB), with no host traffic during the protocol.

### 1.5 Judges

Each protocol is judged on the RTL and at gate level by a third-party decoder where one exists, plus a model of the
other device. Every row is recorded and replayed.

How each of these checks was itself shown to fail on bad inputs is in
[Verification, section 10](verification.md#10-protocols-written-after-the-freeze).

## 2. Results

One final run per protocol, from a fresh clone of the development repository at one commit, ran the checks of
sections 1.3 to 1.5.

| | Drawn or chosen | Chip's role | Firmware | Judges | Autonomy | RTL | Gate level |
|---|---|---|---|---|---|---|---|
| Manchester | drawn | receives 17-bit frames at 100 kbit/s (preamble, data byte, even parity) on one line. It answers each valid frame on another line, starting 2 bit times after its end, with a frame that carries the inverted byte. Invalid or cut frames get no answer. | `fw/manchester/manchester.s`, 76 of 256 words | sigrok `ook` decoder in Manchester mode, an independent decoder, and timing and content checks from the protocol definition | PASS: L = 3.5 bit times, host link 0 % | 12 of 12 | 12 of 12 |
| SMBus with PEC | drawn | target at 100 kHz with a 7-bit address: Write Byte, Write Word, Read Byte, Read Word and Receive Byte, each with and without PEC. It acknowledges its own address, answers a wrong PEC with a NACK, and appends the PEC to what it sends on a read. | `fw/smbus/smbus_target.s`, 227 of 256 words | sigrok `i2c` decoder, and PEC, sequence and timing checks from SMBus 3.3.1 | PASS: L = 1.0725 bit times, host link 0 % | 19 of 19 | 19 of 19 |
| SSI | off-list | absolute encoder, 24-bit binary position, master clock 500 kHz. It latches its position at the first falling clock edge, sends it MSB first from the next rising edge, then holds DATA low for about 20 µs. | `fw/ssi/ssi_encoder.s`, 32 of 256 words | sigrok `spi` decoder, an unmodified third-party SPI master model (cocotbext-spi) as the master, and checks from SICK's SSI interface description | PASS: L = 0.55 bit times, host link 0 % | 8 of 8 | 8 of 8 |

L is the time from the declared difference on the other device's lines to the first change of the chip's output, in
bit times; the limit is 8.

- **RTL unchanged** in all three runs. The check passed against the frozen commit, and the eight pinned files
  matched their SHA-256. With one byte added to the RTL sources in a scratch clone, the same check failed, as it
  must.
- **Manchester rows.** Data bytes 0x00, 0xFF, 0xA5 and 0x3C; a wrong parity bit; frames cut after 5 and after 12
  bits. The other device's bit rate 2 % slow and 2 % fast; three frames back to back; the autonomy pair.
- **SMBus rows.** Each message kind with and without PEC; a wrong PEC in Write Byte and in Write Word; messages to
  another address (no answer); mixed sequences; a write address after a repeated START; the autonomy pair.
- **SSI rows.** One read; three reads back to back at the minimum pause; positions with the MSB 0 and 1, all zeros,
  all ones; the autonomy pair.
- **Gate level and replay.** Every row also passed its judge on the hardened netlist (simulated without delays, with
  unknown values checked). Every row was recorded on chip and replayed on the Hardcaml source with zero mismatches,
  on the RTL and at gate level. With one row skipped on purpose, each summary went red, as it must. One planted pad
  flip in each gate-level recording was reported exactly.
- **Autonomy** was decided on the RTL recordings. The same check on the gate-level recordings, for information only,
  also passes with the same L.
- **Calibration of the judges.** Each judge was written from the protocol's specification by an author who did not
  see the firmware. It was calibrated on synthetic waveforms and on a silent dummy firmware, which failed as intended.
- **The reaction measured.** SSI: the master's first falling clock edge, answered by the MSB on DATA at the next
  rising edge. Manchester: the received frame's parity bit, answered by a reply frame or by none. SMBus: the last bit
  of the PEC, answered by ACK or NACK of the PEC byte.

## 3. How the judges and the result scripts were tested

A judge that its own author tested proves little: the bad cases come from the same head as the checks. Three further
steps were taken after the judges were finished.

### 3.1 A second tester for each judge

A tester who had not seen the judge's code wrote cases from the protocol's specification and the judge's profile,
and ran them through the judge. The cases: wrong, missing and reordered bits, timing just past each bound and just
inside it, wrong host words, broken files.

| Judge | Cases | Chip-behavior cases | Gaps found |
|---|---|---|---|
| SSI | 87 | all judged as expected, every boundary on the right side | 2, both in file handling |
| Manchester | 92 | 45 bad behaviors all red, 22 correct runs all green | 2, both in file handling |
| SMBus with PEC | 141 | all bad behaviors red, all correct ones green | 1, in file handling |

No judge accepted a wrong chip behavior that the tester tried. The five gaps were of another kind:

- a pin log that belongs to a different run than the waveform the judge read;
- a test list in which a line's name and its row differ, so that one row is counted and another runs;
- a waveform file that ends before the run does (found twice);
- a list file that does not exist, reported as success.

None changes what a chip must do to pass. Each could let a mixed-up or cut file through. A check for each was added
to the scripts that assemble the result records, and each was shown red on the tester's own cases.

### 3.2 Two rounds against the result scripts

Two more testers, who had not seen the scripts, attacked the scripts that run the checks and assemble the records.

- Round 1: 170 cases. All 27 good examples stayed green. Of 138 cases that had to go red, 127 did. The 11 misses
  fall into four groups. One is a gap that a normal run can reach: an SMBus list line whose name is not its row. It
  was fixed by pinning each protocol's list by SHA-256. The other three need an edited log or a run by hand; one
  of them was closed by a round-2 fix, and two are listed below as gaps that remain.
- Round 2, after the fix: 223 runs. All 52 good examples were as expected. No honest error or file slip was found
  that ends with a passing final verdict. Two defects in reporting were found and fixed: a record that could read
  green for a run that had failed, and a copy step that accepted a half-finished run.

### 3.3 Review

The three result records were then read by a reviewer who wrote none of the firmware, the judges or the scripts. The
reviewer recomputed each autonomy verdict from the pin logs of the runs and got the same values. No item in the
three records is red.

### 3.4 Gaps that remain

These are known and not guarded:

- the host's SPI input pins are not in the waveform file, so the pin-log comparison cannot cover them;
- an SMBus pin log and waveform cut together inside about the last 87 µs of a run would pass;
- a pin log ended early with a proper end line, next to a complete waveform, would pass;
- the scripts can be run by hand with wrong arguments; the official run does not do that;
- nothing here guards against forged records: that rests on commit ids and on recomputing from the files committed
  in the development repository.

The strength of the judges and scripts is measured only by these case sets. Anything beyond them was not measured.

## 4. What these results do not show

- **Manchester is our own protocol.** The line code is standard: a 1 is low then high. The convention source read is
  Microchip application note AN2371, §2.2; the IEEE 802.3 text itself was not read. The reply rule (one frame, 2 bit
  times after the received frame) was fixed before the draw. The frame format and the rest of the protocol were
  written after the draw and before any firmware. It is not DALI or any other published protocol.
- **SMBus: one rule is ours.** SMBus 3.3.1 §6.4.1 only *encourages* a target to answer a wrong PEC with a NACK. This
  project requires it, because that NACK is the reaction the autonomy check measures.
- **SMBus: no clock stretching.** The target never holds the clock low. If the host falls behind, a received byte
  that finds the receive FIFO full is dropped and OVERRUN is set. A byte read from an empty transmit FIFO is still
  sent, with a correct PEC over what was sent, and UNDERRUN is set. The bus traffic stays correct, and the host must
  check the two flags.
- **SMBus: a bug found and fixed.** The first firmware did not acknowledge its own address when a message began with
  a read (Receive Byte) or when a write address followed a repeated START. No row tested either case. SMBus requires
  a device always to acknowledge its own address (§5.2). Rows for both cases were added, the firmware was fixed (the
  chip is unchanged), and every row passes.
- **SMBus not covered:** Quick Command, Send Byte, Process Call, block transfers and the 32- and 64-bit protocols,
  ARP, Host Notify, Alert and general call. Also not covered: the timeout tTIMEOUT, the 400 kHz and 1 MHz classes,
  and the bytes after a write address that follows a repeated START. SMBus defines no such message; that row is
  judged up to the acknowledge of the repeated address.
- **SSI not covered:** extra or missing clocks, a read that starts during the 20 µs after a read, error bits, Gray
  code, the synchronous mode, other clock rates and cable-delay compensation. SSI has more than one vendor
  description; the rows follow SICK's.
- **One reaction per protocol** is measured by the autonomy check. For Manchester the reaction is typical only by
  this project's own definition, because the protocol is ours.
- **The tests of the judges have limits** of their own; section 3 lists the gaps that remain.

## 5. Draw record

| Item | Value |
|---|---|
| Frozen commit | `560c6fd2590bbf15f3c90395cc94f54a0d8fd02b` |
| drand quicknet round | 35019835 |
| Randomness | `6efd818b2303db2e2629174caa844724e2db02ffaf0b23440f5b5b8c81abc2a7` |
| S | `0ac554f9f75b90dc9f28a9e185d0a759d0dff6f8696c91912a34c936a0439116` |
| U₀ mod 10 | 7: Manchester |
| U₁ mod 9 | 8: SMBus with PEC |

The randomness was identical from two beacon hosts, and its BLS signature was verified offline.

The commit is in the development repository, so its id cannot be checked against a history here. This repository
holds the derivation, `docs/plans/w9/gd/draw/derive.txt`, with the beacon files beside it, and the draw script.
From the root of the clone, this line prints S and the two protocols again:

```
python3 tools/gd/draw.py draw --commit 560c6fd2590bbf15f3c90395cc94f54a0d8fd02b --round 35019835 \
--randomness 6efd818b2303db2e2629174caa844724e2db02ffaf0b23440f5b5b8c81abc2a7
```

There is one outside record of the order. GitHub ran the official workflows on these same hardened files before the
draw: the last job ended at 14:16:20 UTC on 2026-12-21, and round 35019835 was published at 14:21:09 UTC. It covers
the hardened files, not the list of protocols. The run is in a private repository; its record can be shown on
request.

The frozen sources are in `hw/`; the [README](README.md#about-this-repository) says how to check them.

The off-list model ranked seven protocols. The first, the SD card's native bus in 1-bit mode, fails the timing
limit. A card must drive its output within 50 ns of the host's clock edge (14 ns in data-transfer mode). The chip's
fastest reaction to an input is 75–100 ns. The second, SSI, meets every limit. The prompt and the full answer are
published in [gd/](gd/README.md).

## 6. Tiers B and C

The three protocols above, with the four the chip was designed for, are tier A. Two more groups of protocols carry
less evidence. They are listed one by one in [Protocols](protocols.md).

### 6.1 Tier B: programs written before the freeze

Eight programs were written before the freeze as probes of the chip's limits. They are SPI slave, I2S transmit,
DMX512 transmit, NEC infrared transmit and receive, Wiegand receive, a quadrature counter and pulse capture. Before
the freeze they ran only on the reference model, with their author's own checks.

A count of protocols takes five from this tier: I2S, DMX512, NEC, Wiegand and the quadrature counter. SPI slave
shares its protocol with the SPI master of tier A, so SPI counts once. Pulse capture is a measuring function with no
outside specification; it is in the tables and is not counted as a protocol.

### 6.2 Tier C: candidates that were not drawn

These come from the draw list of section 1.1. Their firmware was written after the freeze, each in the role fixed
for it before the draw. The first four are LIN slave, 1-Wire slave, PS/2 device and MDIO clause 22 PHY. Then came a
CAN transmit node, a WS2812 forwarding pixel, a JTAG TAP and an SWD target. That uses up the list of ten: two were
drawn, eight were written afterwards.

JTAG and SWD came last. Their firmware passed every row of their judge's first lists at its first RTL run. Second
testers then found holes in those lists (section 6.7), and the lists were repaired twice. The firmware was not
changed. It passes the final lists, 49 JTAG rows and 65 SWD rows, and both protocols are counted.

### 6.3 Method, the same for both tiers

1. **Independent judge author.** Each judge is written from the published specification by an author who does not
   see the firmware. A profile fixes the pins, the rows and the expected outcomes before the firmware runs.
2. **Third-party decoder where one exists.** Where none exists, the check is written from the specification and
   named as such. Pulse capture has no outside specification; it is checked against the program's own stated
   contract, and named so.
3. **Calibration.** A silent dummy firmware must fail every functional row. A row skipped on purpose must make the
   summary fail.
4. **A second tester.** A tester who has not seen the judge's code writes bad cases from the specification and runs
   them through the judge, as in section 3. What these testers found is in sections 6.6 and 6.7.
5. **One gate-level row per protocol** on the hardened netlist, judged by the same judge.
6. **Record and replay.** The gate-level row at least is recorded on chip, on the RTL and at gate level, and must
   replay with zero mismatches.
7. **RTL unchanged**, by the check of section 1.3.

The autonomy check of section 1.4 is not required for tiers B and C.

### 6.4 Firmware lines changed after the freeze (tier B)

The judges' first runs on the RTL failed for three of the eight programs. Each was changed, and each change is
listed:

| Program | Lines added / removed | Words before → now | What the judge found |
|---|---|---|---|
| SPI slave | 10 / 2 | 19 → 26 | in mode 0 every transfer set the UNDERRUN flag, although no byte was clocked from an empty FIFO |
| I2S transmit | 4 / 1 | 31 → 34 | the first clock edge coincided with a word-select change, the first high phase was 100 ns, and the first word counted 17 bits |
| NEC transmit | 5 / 0 | 62 → 65 | two commands queued together merged into one 9.58 ms burst that no NEC decoder can split |
| DMX512, NEC receive, Wiegand, quadrature, pulse capture | 0 | 29, 46, 12, 25, 10 | unchanged since before the freeze |

### 6.5 Results

Sixteen programs of tiers B and C have a result record. Each record holds the rows that the judge lists, run on the
RTL, and one of them run at gate level on the hardened netlist. That row is recorded on chip twice, on the RTL and
at gate level, and both recordings are replayed on the Hardcaml source. Each record also holds the RTL-unchanged
check of section 1.3; it passes in all sixteen. The six records of tier D are in section 7.5.

| Tier | Program | RTL rows passed | Gate-level row | Cycles in each replay | Replay mismatches |
|---|---|---|---|---|---|
| B | SPI slave | 8 of 8 | pass | 14,421 | 0 |
| B | I2S transmit | 6 of 6 | pass | 18,320 | 0 |
| B | DMX512 transmit | 6 of 6 | pass | 39,284 | 0 |
| B | NEC transmit | 4 of 4 | pass | 498,996 | 0 |
| B | NEC receive | 5 of 5 | pass | 489,192 | 0 |
| B | Wiegand receive | 5 of 5 | pass | 353,172 | 0 |
| B | Quadrature counter | 4 of 4 | pass | 72,804 | 0 |
| B | Pulse capture | 3 of 3 | pass | 22,716 | 0 |
| C | LIN slave | 12 of 12 | pass | 227,273 | 0 |
| C | 1-Wire slave | 10 of 10 | pass | 267,497 | 0 |
| C | PS/2 device | 13 of 13 | pass | 170,875 | 0 |
| C | MDIO PHY | 12 of 12 | pass | 32,105 | 0 |
| C | CAN transmit node | 18 of 18 | pass | 42,848 | 0 |
| C | WS2812 forwarding pixel | 15 of 15 | pass | 49,949 | 0 |
| C | JTAG TAP | 49 of 49 | pass | 30,553 | 0 |
| C | SWD target | 65 of 65 | pass | 45,761 | 0 |

In all: 235 RTL rows, 16 gate-level rows and 32 replays, with no failed row and no mismatch. A pass means that the
firmware passes its judge's rows. It does not mean that the chip complies with the standard. What each judge does
not look at is listed per protocol in [Protocols](protocols.md).

Three notes on these records:

- **1-Wire.** The list has ten rows because one row was added after a second tester's finding (section 6.6). That
  row ran on the RTL only.
- **CAN.** The record was written again from the kept files of its run. The run's own record was red on one rule of
  the result scripts: a host action later than planned. The rule had no exception for a frame queued behind another
  frame. The exception was then written down and the record rebuilt; 94 of its 96 raw files are byte-equal.
- **JTAG and SWD.** The record is the run on the final lists. The same firmware had passed 12 of 12 and 14 of 14
  rows of the first lists, and 25 of 25 and 45 of 45 rows after the first repair. Five optional JTAG rows and two
  optional SWD rows also pass; they are not counted in any result.
- **Reviews.** Each of the sixteen records carries a review by someone who wrote none of the firmware, the judge or
  the scripts. The reviews of the JTAG and SWD records state no finding.

### 6.6 How these judges were tested

A judge has two parts. Its checks decide whether a waveform obeys a rule. Its row list decides what the chip is
asked to do. A wrong chip can pass because a check is wrong, or because no row asks for the behavior. Second
testers, who had not seen the judge's code, attacked both parts.

The table says what each round found and what was repaired after it. A second round, where there was one, covered
the changed parts. "Red" counts wrong-chip cases that the judge failed, out of those the tester expected to fail.

| Judge of | Round | Wrong-chip cases red | Found in the judge | Repair |
|---|---|---|---|---|
| SPI slave, I2S, DMX512 | 1 | SPI 46 of 47, I2S 39 of 39, DMX512 38 of 38 | A wrong chip passes: in SPI mode 0 the output is not judged after the eighth sample edge. A right chip fails: an I2S bus that stops with the bit clock high right after the last word-select change, because the third-party decoder waits for one more falling edge. | None. Both are listed as limits of the result. No second round. |
| NEC, Wiegand, quadrature, pulse capture | 1 | NEC transmit 74 of 78, NEC receive 46 of 46, Wiegand 37 of 37, quadrature 25 of 25, pulse capture 31 of 31 | A wrong chip passes: an LED that is on without a carrier (the four NEC misses). | Two carrier checks (pulses per burst, longest single high), an overflow row for pulse capture, and a check that the receive FIFO ends empty. |
| the same | 2, changed parts | 181 cases, all as the tester expected | Nothing. | Quadrature was not retested. |
| LIN, 1-Wire | 1 | LIN 53 of 54, 1-Wire 43 of 44; the two green cases put an X into the waveform file only | A right chip fails: a 1-Wire reset that cuts a read where a 0 bit is due. The chip's answer to that falling edge was called a pull under reset. | The rule corrected, and a row added for the case. |
| 1-Wire | 2, changed parts | 55 of 55 | Nothing. | LIN was not retested. |
| PS/2, MDIO | 1 | PS/2 51 of 52, MDIO 35 of 35; the green PS/2 case is an edited waveform, and a real run of the same fault is red | Nothing in the checks. Earlier, at the firmware's first run, the judge's own host model was wrong in one PS/2 row. | That host model was corrected before the round. Nothing after it. |
| CAN, WS2812 | 1 | CAN 67 of 67, WS2812 44 of 44 | Nothing. | None. Seven of the tester's planned cases were not run. |

The rounds on these five judges did not take checks and lists apart. List adequacy was not measured. No tester
ran wrong chips of their own over all mandatory rows. The numbers above say how the checks did on the cases that were
tried. They do not say how many wrong chips the row lists would let pass. The fourteen programs of these five
judges are counted with this limit.

The same rounds found gaps in file handling: a cut waveform file, a list line whose name is not its row, a run
directory that belongs to another row. They do not change what a chip must do to pass. They belong to the scripts
that write the result records (section 6.8).

### 6.7 Judges whose row lists are measured

For four judges the lists are measured. They are the judge of JTAG and SWD (tier C) and the three judges of tier D
(section 7). The tier D judges are those of the two 125 kHz readers, of the SD host and the serial-bus controller,
and of the SWIM device and the AM2302 sensor. The method has five steps.

1. **A fault model in the contract.** The judge's profile states which wrong chips the list is built to catch: one
   wrong behavior from a fixed dictionary, at one point of a model of the specification.
2. **Enumeration.** A script walks every point of the model and every entry of the dictionary. For each generated
   wrong chip it prints the mandatory row that is red on it. Where there is none, it prints that the chip is
   equivalent to a right one (found by search), a stated limit, or uncovered.
3. **A second tester's wrong chips.** The tester's own wrong chips are run over the mandatory rows. The ratio caught
   is published, with the cause of every escape.
4. **Escapes become rows.** An escape shown with a real program became a row that the frozen firmware must pass.
   Each list was repaired twice and then closed. Escapes found after that are published, not repaired.
5. **Held-out random rows.** Rows drawn from a public-beacon seed, fixed after the list is committed, are run on the
   frozen firmware.

All five steps were done for the four judges, but not to the same depth. Only for JTAG and SWD did step 3 run
real wrong programs over every row of the final lists. The histories differ, so each is told on its own.

The checks were attacked in rounds, as in section 6.6. In a delta round a fresh tester attacked only the parts
repaired after the round before.

A measured ratio is the share of one tester's wrong chips that some mandatory row fails. The testers aimed many of
their chips at the gaps they expected. The ratio is not a rate over all possible wrong chips, and it says nothing
about faults outside the stated fault model.

Each round also listed findings that were ruled outside the defended class: edited files, behavior that no legal
row reaches, wording. Their number is given per judge, with the ones a reader is most likely to care about.

JTAG and SWD, as it went:

- **First lists**: 12 JTAG rows and 14 SWD rows. The frozen firmware passed all of them at its first RTL run.
- **Round 1.** Wrong-chip cases red: JTAG 67 of 69, SWD 63 of 67. No right chip failed. There were five misses. Four
  were holes in the lists: a decode that ignores one instruction bit, request checks missing in one branch, one
  ABORT bit, and a line reset that also clears an error flag. The fifth was in a check: a drive pulse between two
  clock edges went unseen.
- **First repair.** Rows were added, to 25 and 45, and the drive check now judges every moment of the waveform. A
  table of 305 input classes was written. Before the repair 191 of them had no mandatory row; after it, none.
- **Round 2**, on the repaired lists: 924 cases. Wrong-chip cases red: JTAG 307 of 321, SWD 231 of 237. Good
  examples green: 148 of 148 and 218 of 218. No right chip failed, and the five findings were all in the lists. The
  tester ran 104 wrong chips of their own over all mandatory rows: 87 were red on some row, and 17 passed every
  row. By protocol, 59 of 71 JTAG chips and 28 of 33 SWD chips were caught.
- **The 12 JTAG escapes of round 2.** Eight take TDI at a clock rise that does not shift; a real firmware variant of
  this kind passed 25 of 25 rows. Two start in another state at power-up. One makes IDCODE current on a count of
  five rises and not on entering the reset state. One does not load the bypass register on one path.
- **The 5 SWD escapes of round 2.** Four accept a line reset after a finished transaction only when it is longer
  than 50 cycles; a real variant passed 45 of 45 rows. One ignores a CTRL/STAT write of zero, which is wrong only in
  a combination outside the fault model.
- **Second repair, after which the lists were closed.** A script now cuts the classes from the state space of the two
  specification models. Rows were added, to 49 and 65.
- **Round 3**, on the final lists. In the checks, 35 of 35 legal cases were green and 22 of 22 real wrong programs
  were red. One finding was a false red: the decoder column failed the frozen firmware on 9 of 44 legal rows made by
  the judge's own random-row generator. No mandatory row was affected. The generator also ended without a row for 4
  of 39 seeds.
- **Third repair, of the checks only.** The judge had predicted the decoder's text by a rule of its own, and the
  rule was wrong for one shape of request. The column now compares the decoder's text for the run with the
  decoder's text for the correct wire of the same row. The generator was repaired. No row was added or changed.
- **Round 4, a delta round.** A fresh tester attacked the repaired column and the generator, not the whole judge:
  409 valid cases. Wrong cases red: 229 of 229. Right cases green: 180 of 180. Nothing was found inside the
  defended class. It was the last round on these checks, and it was not a full round. Sixty generated rows passed
  on the frozen firmware.
- **Outside the defended class**: three findings in round 3 and four in round 4. A waveform file cut right after
  the last clock fall still passes; that is file handling (section 6.8). A chip that samples half a clock period
  early is not seen, because the bench changes its outputs at clock falls only. One more finding of round 3 was
  ruled a limit of the row language: the judge refuses, loudly, a legal JTAG row whose step begins in
  Select-DR-Scan.

The final JTAG and SWD lists, measured in round 3. A wrong chip is the frozen program with one slip, run over all
mandatory rows.

| Protocol | Variants tried | Red on a mandatory row | Pass every row | Of those: equivalent to a right chip | Stated limit | Escape |
|---|---|---|---|---|---|---|
| JTAG | 368 | 307 | 61 | 49 | 6 | 6 |
| SWD | 376 | 298 | 78 | 55 | 15 | 8 |

Without the equivalent chips the ratio is 307 of 319 for JTAG and 298 of 321 for SWD. Of the variants, 220 of the
JTAG ones and 203 of the SWD ones were aimed at expected gaps. A chip counted under "stated limit" differs only
where no legal row can show it; eight of the SWD ones are not in the enumeration table.

The 14 escapes stay. All are wrong at 2 MHz only, each with one more condition that is not a point of the table.

- **Six JTAG variants.** Update-IR takes longer for one instruction code. The next clock rise is missed, and it
  shows only when Update-IR is left towards Select-DR-Scan.
- **Three SWD variants.** The path after an ABORT write that clears the write-data error is too slow. It shows only
  when the next request follows with no idle cycle.
- **Five SWD variants.** In the protocol-error state a 50-cycle line reset is taken after 8 idle cycles and missed
  after 13.

The lists were closed before this round, so none of the 14 became a mandatory row. The tester's four rows that show
them are kept beside the lists, in `docs/plans/w11/judge-c4/testers/` (`rows-jtag.txt`, `rows-swd.txt`); the frozen
firmware passed them in the tester's runs. The same round tried 236
model chips for JTAG, as edited waveforms: 188 were red. It also paired slips, two in one chip, and found no pair
in which one slip hides the other.

Enumeration on the final JTAG and SWD lists. The dictionary: stuck at 0, stuck at 1, takes the input, keeps the
stale value, one clock early, one clock late, a count plus one, a count minus one, another state or value. Each
wrong chip is run at two clock rates. In the tables below, "fix 1" is the first repair of a list.

| protocol | points | generated chips | red at both rates | red at one rate only | position or idle count not established | equivalent | limit | uncovered | red on rows of fix 1 alone |
|---|---|---|---|---|---|---|---|---|---|
| jtag | 1436 | 9285 | 7510 | 86 | 333 | 1251 | 105 | 0 | 1909 |
| swd | 364 | 487 | 340 | 114 | 1 | 0 | 32 | 0 | 214 |

"Not established" is a gap, not a pass. For the 333 JTAG chips no mandatory row passes the edge in question with
that count of bits shifted; the same wrong behavior at the same edge is red with other counts. The one SWD chip is
the third escape above: the generated chip is red, and real chips at the same point pass every row.

The two 125 kHz readers (EM4305, T55xx):

- **Round 1**, 264 cases. Wrong-chip cases red: EM4305 115 of 115, T55xx 71 of 71. Good examples green: 47 of 49
  and 29 of 29; the two red ones were the tester's own slips. No miss and no false red in the checks.
- **One finding, in the lists.** No mandatory row put some classes of the pause rule on the air. The tester showed
  it with a real variant: a pause field of 8 bits, at a carrier of 149.25 kHz.
- **First repair.** 13 EM4305 rows and 9 T55xx rows were added, to 32 and 28.
- **Round 2**, 767 cases on the checks: 341 of 341 right cases green, 426 of 426 wrong cases red. Nothing was found
  in the checks for the second time. It was the last round on them.
- **The lists, measured in round 2.** The tester's wrong chips were run over all mandatory rows of the lists as
  they then stood, 32 and 28 rows. EM4305: 51 of 76 were red on some row. T55xx: 50 of 77. These ratios are of the
  lists before their last six rows were added. Most chips were models, judged from their waveforms; four were real
  program variants. The chips were aimed at the gaps; they are not a sample of slips.
- **The 52 that passed.** Five have a wrong first field stop or start gap for one command kind or one place in a
  queue; the coverage table had not shown that gap. Five have a wrong power-up constant. This bench cannot show
  it, because it sends the first words only after the power-up time. The other 42 are as the table prints them: 41
  in reductions that it names as not covered, 1 equivalent to a right chip.
- **Second repair, after which the lists were closed.** Six rows were added, to 34 and 32. Four of the first five
  chips are now red. The fifth needs a third command at 100 kHz; that row would be longer than the row cap of
  2,050,000 cycles. The
  power-up points are now counted apart, as not showable on this bench.
- **The final lists were not measured again.** The six rows were added after the last measurement. No tester ran
  wrong chips of their own over the 34 and 32 rows. The enumeration below and the random rows are what stands
  behind the last six rows.
- **Outside the defended class**: three findings in round 2. A legal carrier 24 ppm off nominal is failed on rows
  whose timing plan sits on a bound; the profile prints this as a known limit. A chip that is later than the bench
  waits is red in the decoder column only.

Enumeration for the readers, against the list as it was at each stage:

| Protocol | List | Rows | Rules | Places | Points | With a row (red) | Equivalent (search) | Uncovered: reduced | Uncovered: OPEN | Not showable on this bench | Cannot be expressed (limit) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| em4305 | first | 19 | 16 | 381 | 823 | 581 | 29 | 88 | 104 | 14 | 7 |
| em4305 | after the first repair | 32 | 16 | 381 | 823 | 722 | 29 | 48 | 3 | 14 | 7 |
| em4305 | final | 34 | 16 | 381 | 823 | 733 | 29 | 40 | 0 | 14 | 7 |
| t55xx | first | 19 | 15 | 397 | 979 | 601 | 41 | 155 | 157 | 16 | 9 |
| t55xx | after the first repair | 28 | 15 | 397 | 979 | 870 | 41 | 43 | 0 | 16 | 9 |
| t55xx | final | 32 | 15 | 397 | 979 | 911 | 41 | 2 | 0 | 16 | 9 |

The 40 and 2 uncovered points are wrong chips that pass every mandatory row. Each is printed with the reduction
that leaves it open and a row that would show it. For EM4305, 32 of the 40 need a row longer than the row cap.

The first field stop is also not tried in every combination of timing plan, command kind, place in the run and way
of arrival. A row stands in 34 of 180 such cells for EM4305 and in 64 of 315 for T55xx.

The SD host and the serial-bus controller:

- **Before the first round.** The firmware's first RTL run showed that the judge did not apply one rule of its own
  profile as written. The judge was corrected: its first repair.
- **Round 1.** SD: 43 of 44 wrong-chip cases red, 33 of 35 good examples green (79 cases). Serial bus: 60 of 67
  red, 44 of 44 green (111 cases). The tester saw one line of the judge's code by accident, in an error trace, and
  recorded it.
- **Wrong chips that passed.** A serial-bus chip that pulls CLK while the device talks: no check saw it, in a real
  run. A serial-bus row without a device, where only the ATN release time was judged. An SD run that a plan value
  ended before a retry.
- **A right chip that failed.** An SD chip was called wrong for a line error on the busy bit of one response.
- **Second repair, the first of the lists.** Tables now say who may drive each line in each phase (21 phases by 3
  lines for the serial bus, 7 by 3 for SD). The run values are fixed by the profile. Three SD rows were added, to
  21; the serial-bus list stayed at 14.
- **The frozen firmware on these lists.** SD passed 21 of 21 rows, the serial bus 13 of 14. The red row was the
  judge's fault: one table entry forbade a release that the rules allow. All 84 entries of both tables were then
  gone through, and the class was corrected.
- **Round 2**, 462 cases judged. Right cases green: 179 of 180; the one red was the tester's slip. Wrong cases red:
  263 of 282. Of the 19 green, 7 were the tester's slips and 12 were one finding in the checks. The tables let a
  pull that was left over from the preceding phase stay for the whole phase. A serial-bus chip that never releases
  DATA after a byte, and so cannot see the acknowledge, was green on 6 of 6 rows tried.
- **The lists, measured in round 2.** The chips were edited waveforms of the frozen firmware's runs. Each was run
  over the rows that reach its fault, not over every row. SD: 61 chips tried, 46 red, 15 passed. Of the 15, 8 are
  legal, inside the rule or at a stated limit, and 7 are escapes. Serial bus: 68 tried, 56 red, 12 passed. Of the
  12, 7 are legal, inside the rule or at a stated limit; one is the chip of the check finding; 4 are escapes.
- **Real programs in round 2.** Four program variants, each with one changed word, were run beside the edited
  waveforms. Three passed the list rows they were run on and failed only a row of the tester's own: one SD escape
  and two serial-bus escapes, shown with real programs. The judge caught the fourth.
- **The 11 escapes of round 2.** No row reached the fault. SD: the voltage echo compared in 3 or in 2 bits; the
  ready loop given up after 8 rounds; two faults in the fifth round only; two faults from the third round on.
  Serial bus: a last-byte flag never cleared; the wait for "data accepted" 4 µs short; a timer armed only once; a
  receive counter of 6.
- **Third repair: the tables again, and the second repair of the lists, which were then closed.** Every table entry
  is now derived from five written rules, which say when a state left over from the phase before must end. Four SD
  rows and four
  serial-bus rows were added, to 25 and 18. Each of the 11 escapes is reached by one of them.
- **Round 3, the last**, 557 cases judged. Wrong cases red: 265 of 268. Right cases green: 280 of 289. The 12
  cases that came out other than expected are all explained; none is inside the defended class. Nothing was found
  in the checks.
- **Round 3 on the final lists: edited files, not wrong programs.** 34 of 34 serial-bus chips and 32 of 32 SD
  chips were red; a chip stopped at its first red row. No escape was found. Every one of these chips was an edit
  of a waveform or result file. No program variant was run, so this count is not a measurement of the final lists
  with wrong programs.
- **Outside the defended class**, two kinds in round 3, eight cases. A listener that releases DATA in the very
  instant of the talker's CLK release fails the decoder column; 25 ns later it passes, and the frozen chip reacts
  after 100 ns at the earliest. On a row that does not end with an idle byte, the chip that keeps the rule fails
  and one that breaks it passes; no list has such a row.
- **A stated limit that stays.** A chip that cannot see a missing acknowledge at all, because it has no time-out,
  is caught by no mandatory row. Only an optional row shows it.

| Protocol | Kind of point | chips | red on a mandatory row | equivalent (search) | inside the rule | legal (same path) | limit | UNCOVERED |
|---|---|---|---|---|---|---|---|---|
| serial bus | all | 706 | 467 | 160 | 34 | 12 | 33 | 0 |
| SD | all | 839 | 742 | 26 | 30 | 24 | 17 | 0 |

The SWIM device and the AM2302 sensor:

- **First lists**: 27 SWIM rows and 12 AM2302 rows. The frozen firmware passed all of them at its first RTL run.
- **Round 1, the checks.** Of 100 edited waveforms that were wrong, 98 were red: SWIM 60 of 62, AM2302 38 of 38.
  All 41 edited waveforms that were right were green, and so were 15 runs of a right chip on the RTL. No right
  chip failed.
- **One finding in the checks**, the two green SWIM cases. A chip that begins its next data frame too early was
  not seen when the debug host cancelled that frame by arbitration. The cases begin 2,350 and 2,500 ns after the
  acknowledge; the bound is 2,612.5 ns. It was shown with edited waveforms only.
- **Round 1, the lists.** 40 wrong programs, each a changed copy of the frozen source, were run on the RTL. Each
  ran on the one to three mandatory rows that reach its fault, of 27 and 12; the other rows were not run. 31 were
  red on a row that was run: SWIM 14 of 20, AM2302 17 of 20.
- **The escapes of round 1** are the other 9: not red on the rows that reach their fault. Eight of the nine were
  red on a row of the tester's own; for the ninth the row language had no row.
- **Six SWIM programs escaped in round 1.** One looks for the debug host's header until 225 ns after its
  own; the rows used 100 ns, and their language refused more. One sees no communication reset in the place of a
  parity bit. One reads the debug host's acknowledge with a threshold of 1,500 ns. One begins a repeated byte too
  early after a short negative acknowledge. One takes a write after a cancelled read for a read. One does not
  watch the line for 1.7 µs after its synchronisation frame.
- **Three AM2302 programs escaped in round 1.** One counts two short starts of 400 µs as one start of
  800 µs. One does not watch the line for 350 µs after an answer. One answers by itself after 3.2 ms of idle line.
- **First repair.** The check now holds a cancelled frame to the earliest begin. Ten SWIM rows and three AM2302
  rows were added, to 37 and 15. The row language was widened: an arbitration delay up to 250 ns, and resets of
  8,500 to 30,000 ns at any place of a frame of the debug host. No rule or bound for the chip changed. For each
  of the nine escapes a row was added on which a model device with that fault is red, offline.
- **The model behind the lists, widened after round 1.** Until then each rule was one point, with one wrong device
  that was wrong everywhere at once. Each rule was then split by place: every bit position, each end of a window,
  each kind of low, each thing that can come before a start. Two tables hold every pair of consecutive steps and
  every context of a start signal.
- **The enumeration after the first repair** uses model devices of the judge's author, run offline over every
  mandatory row; they are not programs on the RTL. Of the wrong devices that the split added, 72 of 134 for SWIM
  and 12 of 16 for AM2302 had been red on no row of the first lists. With the added rows, all 259 SWIM and 92
  AM2302 wrong devices were red on a mandatory row, with 5 and 3 stated limits.
- **The frozen firmware on the repaired lists**: 37 of 37 and 15 of 15 rows passed.
- **Round 2, by a second tester**, 61 runs on the RTL. The checks: no finding, and no false red in 22 runs of a
  right device or a right row. The repaired check was red on a real program whose header falls 2,575 or 2,600 ns
  after the acknowledge, and green at 2,625 ns.
- **Round 2, the lists.** 23 wrong programs, all real variants on the RTL. Each ran on one or two of the 37 and 15
  mandatory rows, those that reach its fault. 14 were red on a row that was run: SWIM 7 of 11, AM2302 7 of 12. The
  other 9 were not red on the rows that reach their fault. Each of the 9 was red on a row of the tester's own that
  the frozen firmware passes.
- **Four SWIM programs escaped in round 2.** One looks for the debug host's header once, 1.7 µs after its own. One
  drops a frame when the next bit begins later than about 2.7 µs after a rise. One does not watch the line for
  3.75 µs after the debug host's acknowledge of a data byte. One does not watch it for 0.9 µs after its
  synchronisation frame.
- **Five AM2302 programs escaped in round 2.** One has a start threshold of 300 µs after 3.2 ms of idle line. One
  does not answer a start of 3.0 to 3.6 ms. One answers a start of 150 to 250 µs. One adds up short starts under
  300 µs. One does not watch the line for 550 µs after a start under 100 µs.
- **What the lists had lacked for these nine.** Each is wrong where two things meet that the lists had taken one at
  a time. The debug host's shortest and longest bit times met plain writes and reads only, not an arbitration, a
  cancel or a short reset. The sensor's start lengths were the ends only, and nothing but a valid start followed a
  long idle line.
- **Second repair, of the lists only.** Four SWIM rows and six AM2302 rows were added, to 41 and 21. No check, no
  rule and no form of the row language changed. For each of the nine escapes of round 2 a row was added on
  which a model device with that fault is red, offline.
- **The model, widened after round 2.** It now crosses its dimensions pair by pair. For SWIM: ten moments at which
  the debug host can open, by five things it opens with, and the longest wait at 11 places of a frame. For
  AM2302: six things that come before a start, by eight start lengths. Before the new rows, 32 of 55 SWIM cells and
  38 of 48 AM2302 cells had no row.
- **The 18 escapes on the complete lists, after both rounds.** In the rounds a wrong program ran only on the rows
  that reach its fault. Afterwards each of the 18 escapes was run on the RTL over the complete final list of its
  protocol, 41 or 21 rows, with the final judge. Each of the 18 passes every row of the list that its round
  measured. So the ratios of both rounds hold over all mandatory rows of those lists.
- **What the judge's profile says of them.** It says that every mandatory row let the 18 programs through
  (`docs/plans/w11/judge-d3/PROFILE.md`, sections 7 and 8). When that was written it had been shown only for model
  devices, offline. The complete runs show it for the testers' programs.
- **The 18 on the final lists: 17 are red, one is not.** The nine of round 1 are red on rows of the first repair,
  five of them also on rows of the second. Eight of the nine of round 2 are red on rows of the second repair. All
  17 are red only on rows that the repairs added.
- **A known hole of the final AM2302 list.** The ninth program of round 2 passes all 21 rows. It is a sensor that
  does not forget a start signal shorter than 300 µs: it adds that low time to the next start, and so answers a
  start that is too short. The list was not repaired a third time.
- **Why no row reaches it.** None of the six rows of the second repair puts a start under 300 µs in front of one
  long enough to complete the sum. The tester's own row does, with 270 µs and then 400 µs. The wrong program
  answers there; the frozen program does not, and passes that row.
- **No fresh wrong program was run against the final lists.** The 18 old ones were, with the result above. The
  programs that were red in a round ran only on the rows named for them; for these the first red row is not
  verified. The frozen firmware passes the final lists (section 7.5).
- **The frozen programs on the testers' own rows.** The frozen firmware passes every row that the testers wrote
  themselves. Round 1: nine rows, 5 SWIM and 4 AM2302, run again with the final judge, all pass. Eight had
  passed in the round. The ninth was refused by the row language then; it equals a row that the first repair
  added. Round 2: 11 rows, judged in the round by judging code identical to the final judge's.
- **The checks after the repair.** Round 2, which found nothing in the checks, used real programs only and no
  edited waveform. The 141 edited waveforms of round 1 were then judged again by the final judge. 139 came out as
  in the round. The other 2 are the two cases of the finding, red now. So all 100 wrong ones are red, 62 and 38,
  and all 41 right ones green, 24 and 17. The checks had no third round.
- **How the 141 were judged again.** The round's waveforms had not been kept. They were made again by the round's
  script, from new runs of the same seven rows on the frozen firmware.
- **What the final lists do not cross**, by the judge's own statement. A cell of the model is two things that
  meet; a fault that needs a third condition has no row. The debug host's timing ends come in two fixed sets, the
  short ends together and the long end, not in other combinations.
- **Nothing between the samples.** The samples are resets of 8,500 and 16,000 ns at a moment, arbitration delays
  of 1 and 250 ns at the ends, and nine start lengths from 50 µs to 20 ms.
- **Declared as not taken**: 17 of the 48 AM2302 cells. They are a start of 1.7, 3.3 or 6.6 ms after an idle line
  or a short start, and a start of 20 ms anywhere but first. A SWIM chip that refuses a right frame is red only
  when it refuses more often than the debug host repeats.
- **Outside the defended class**: four notes in round 1 and two in round 2. One matters to a reader: no row puts
  the firmware's own stated limits on the wire (section 7.5).

Held-out random rows, the fifth step, for all four judges. For each judge a plan was committed first. The seed
came from a public beacon round after that commit, a generator wrote the rows from the seed, and the frozen
firmware ran them.

| Judge of | Rows drawn | Passed |
|---|---|---|
| JTAG and SWD | 120: 60 and 60 | 120 of 120 |
| EM4305 and T55xx readers | 20: 10 and 10 | 20 of 20 |
| SD host and serial-bus controller | 42: 30 and 12 | 42 of 42 |
| SWIM device and AM2302 sensor | 36: 24 and 12 | 36 of 36, in each of two runs |

What these rows do not show:

- **Not completeness.** Rows that nobody chose pass. That does not show that a list is complete; the measured
  ratios and the named escapes above say how far the lists reach.
- **No public anchor.** That each plan existed before its beacon round rests on the commit times of the development
  repository, and nothing was published between the commit of the plan and the beacon round.
- **Rows that were changed to fit.** The readers' generator keeps a row under the cap of 2,050,000 cycles. It
  shortens or drops a later command, or draws a command again: 10 such changes in the EM4305 rows, 3 in the T55xx
  rows.
- **One plan read by the tool's rule.** The readers' plan said "the first round at or after" the report time. The
  tool takes the first round more than 60 s later, and that round was used: it is 63 s later than the first.
- **Two beacon hosts failed** for the JTAG and SWD draw. The round had been fixed before any fetch, and two other
  relays of the same network gave it, byte for byte the same.
- **Timing of the third draw.** The SD and serial-bus rows ran while that judge's round 3 was still going on.
- **The fourth draw ran twice**, on the judge before its repairs and after the first one, with the same 36 rows.
  The first run was made while that judge's round 1 was going on. The draw is older than both repairs, and no
  drawn row holds a form that either repair added. The rows were not run a third time: between the second run
  and the final judge only the lists, the model devices and the coverage tables changed, not the judging code.

An enumeration measures a list against its own fault model. Two wrong behaviors at once, and state that the model
does not have, are outside it. The escapes above are the measure of how much that leaves.

### 6.8 The scripts that write the result records

The scripts that turn a run into a result record had a round of their own for tiers B and C, with 280 result lines.
Of 180 cases expected red, 130 were red. Of the 50 that stayed green, 37 belong to four findings with one root, 1 is
open, 11 were outside the scope of the round and 1 was void. Of 98 cases expected green, 97 were green; in the
other one the tester's expectation was wrong.

Everything decided inside one run held. Three tools that work on the files after the run did not: the record
writer, the copier and the tool that issues a record again. They took whatever files had the right names. Nothing
tied the files a record was written from to the run it names.

The first repair is a manifest: a list of the fetched files with their SHA-256, written when the files arrive and
before any of them is read. The three tools now refuse a file that is not in the manifest or whose hash differs.

Round 2, on the repaired scripts, had 303 cases. Of 263 expected red, 220 were red; of 40 expected green, 37 were
green. One finding was inside the defended class, and it was never a false green. A re-issue or a copy that was
ended by a hang-up or kill signal could leave a record without its raw files, and the next legal call was refused.
Of the 43 cases that stayed green, 2 belong to this finding; the other 41 are outside the defended class or known
limits.

The second repair put every replacement of a record and its raw files into one tool, which recovers after an
interruption.

Round 3 had 300 cases. Of 138 expected red, 133 were red; of 162 expected green, 157 were green. Three findings
stand open:

- **The record writer run by hand.** Called as the usage line in its own header shows, it can put a new record
  beside the raw files of an earlier run.
- **A wrong recovery message.** An install is interrupted between two renames, and the directory is then switched
  by git to another run's pair. Recovery reports the old pair whole and leaves a record beside another run's raw
  files.
- **A false refusal that stays.** After an interrupted install and a restore by git, the tools refuse a correct
  directory until a leftover directory is removed by hand.

Each needs an interrupted or hand-made run. The first two leave a mismatched pair in the working tree. None makes a
failed run green, and none concerns the content of a result record of this page. Each of the three rounds had findings
inside the defended class. The first two were followed by a repair. The three findings of round 3 were not
repaired, and they are published here as open.

Two things stand behind the records. Every record rebuilds byte for byte from the raw files of its run, up to its
review section. And the runs that write the records were made again on the final commit, with the same results.

The scripts were changed three times after their three rounds. None of the changes answers a finding of a round.
No second tester has attacked these changes; they have their own tests only.

The first two tier D kinds of judge needed an adapter, and the JTAG and SWD records were
bound to that judge's last repaired state. Later the record writer, which had cut copied lines at 400 characters,
was changed to copy them whole. That alters the first four tier D records only, and they were issued again from
their raw files.

The judge of SWIM and AM2302 is a third kind and needed an adapter of its own. With it came one rule that no
record had before: after the start, every word the host pushes must answer a request of the chip, in the poll that
read the request. No run of this kind was red in the scripts; each refusal was shown on planted directories only.

The first run of the SD host and the serial-bus controller through the adapter was red on one guard of the
scripts. The guard could not read the end of a run from that bench's result file. Every row of both programs
passed in that run. The red run is kept, the guard was extended, and the runs of record followed.

### 6.9 What it took to add a protocol

One row per program written after the freeze. "RTL runs" counts runs on the RTL after the program was green on the
reference model. Engineering time is not recorded. What the host computes for each protocol is in
[Protocols](protocols.md).

| Tier | Program | Words | RTL runs until every listed row passed | Firmware changed after an RTL result |
|---|---|---|---|---|
| A | SSI encoder | 32 | 2; the first ran no row (a launch error) | no |
| A | Manchester | 76 | 2; the first ran no row (a launch error) | no |
| A | SMBus with PEC | 227 | 2: 11 of 11, then 19 of 19 after the judge added eight rows | yes, 2 words: the acknowledge of the own address in two message kinds |
| C | LIN slave | 62 | 2: 12 of 12 on a preliminary judge, 12 of 12 on the final one | no |
| C | 1-Wire slave | 91 | 1: 9 of 9; the tenth row, added later, passed | no; a host plan was added for the tenth row |
| C | PS/2 device | 170 | 2: 12 of 13, then 13 of 13 after the judge's host model was corrected | no |
| C | MDIO PHY | 108 | 1 | no |
| C | CAN transmit node | 96 | 1 | no |
| C | WS2812 forwarding pixel | 37 | 1 | no |
| C | JTAG TAP | 99 | 1 on the first list (12 rows); the unchanged program passed each later list | no |
| C | SWD target | 173 | 1 on the first list (14 rows); the unchanged program passed each later list | no |
| D | EM4305 reader | 61 | 2: a subset of the first list, then the whole of it; the unchanged program passed the final list | no |
| D | T55xx reader | 60 | 2: a subset of the first list, then the whole of it; the unchanged program passed the final list | no |
| D | SD host | 160 | 1, on the first list; the unchanged program passed the final list | no |
| D | Serial-bus controller | 107 | 2: the first failed rows, the second passed the list of the time; the program then stayed unchanged and passed the final list | yes, once: it relied on a DATA level from before the ATN fall, and now waits after every ATN fall |
| D | SWIM device | 188 | 1 on the first list (27 rows); the unchanged program passed each later list | no |
| D | AM2302 sensor | 134 | 1 on the first list (12 rows); the unchanged program passed each later list | no |

Totals: 17 programs and 1,881 instruction words, from 32 to 227 words each, every one in a single core. Two
programs were changed after an RTL result (SMBus, the serial-bus controller); 15 were not. The results of record
are in sections 2, 6.5 and 7.5. For the eight tier B programs, written before the freeze, the number of RTL runs
is not recorded; three of them were changed (section 6.4).

## 7. Tier D: a census of a decoder library

In tiers A to C the project wrote the list that the beacon drew from. Tier D takes the choice of protocols away from
the project as far as it can. Every decoder of a third-party library goes through rules written beforehand. The
beacon orders the ones that remain, and they are attempted in that order.

All six have a result record, and each passes its judge's rows. This section gives the rules, the list, the order
and the result of each attempt.

### 7.1 The universe and the rules

The universe is every decoder of libsigrokdecode 0.5.3, the library whose decoders judge the other tiers. The
package is `libsigrokdecode4_0.5.3-4build3_amd64.deb`. It holds 111 decoders.

Seven rules are applied in order, and a decoder is out at the first rule it fails. Rules 4 to 7 are the chip limits
that were fixed at the freeze (section 1.2).

| Rule | A decoder stays in if | Out by this rule |
|---|---|---|
| 1 | it reads logic channels directly; a decoder that stacks on another decoder's output is out | 51 |
| 2 | it decodes an exchange between two devices; counters, meters and rate guessers are out | 8 |
| 3 | its protocol is not shown in tiers A to C under any name, and is not a variant with the same line-level framing | 29 |
| 4 | it needs at most 4 signal lines | 8 |
| 5 | its signalling has two levels | 0 |
| 6 | its specification defines a bit rate from 1 kbit/s to 1 Mbit/s; at most 1 MHz when the other device gives the clock | 8 |
| 7 | it asks no timing tolerance tighter than ±50 ns of the chip | 1 |
| | remaining | 6 |

Rule 1 is computed from the decoders' own metadata. For each of the other 60 decoders there is one written entry: a
verdict, a reason and a source. A source is the decoder's files, or a specification or maker's data sheet that was
fetched and read. Nothing was decided from memory.

The rules left some rows open. Two general decisions settled them before the order was drawn, and both could only
remove rows. Before them the count was 10 in and 5 undecided.

- **An open reading of rule 3 is settled towards exclusion.** This removed four decoders that were in until then:
  `usb_power_delivery`, `qi`, `avr_pdi` and `tlc5620`.
- **A rule that cannot be decided from a first-hand source counts as failed.** This removed the five undecided
  decoders: `maple_bus`, `miller`, `sda2506`, `parallel` and `tdm_audio`.

The chip's role was fixed with the list, before the order was known. It is the side that drives the most of the
decoder's channels, so that the third-party decoder judges the chip's own output. A tie goes to the device side.

### 7.2 The order

The six were ordered with the beacon and the seed rule of section 1.1, used as a Fisher-Yates shuffle. The ordering
tool and its 28 test vectors were committed before the list was fixed. The tool is `tools/census/order.py`, and the
census list it reads is `docs/plans/w11/tierd/CENSUS.tsv`. The beacon files, the derivation and the order are in
`docs/plans/w11/tierd/order/`. From the root of the clone, this line prints the order again:

```
python3 tools/census/order.py order --commit d4e742c99c2fcc3daef6acabae8301f08381746c --round 35047394 \
  --randomness 5acef62ec77681c9a05c3050bb2a3970f3ec8336a06f25fe8a4e3252d5c782cf \
  --census docs/plans/w11/tierd/CENSUS.tsv
```

Its output equals `docs/plans/w11/tierd/order/order.txt`.

| Item | Value |
|---|---|
| Commit that fixes the list | `d4e742c99c2fcc3daef6acabae8301f08381746c` |
| Report time of that commit | 2026-12-22T13:18:04Z |
| drand quicknet round | 35047394, round time 13:19:06Z: the first round more than 60 s after the report time |
| Randomness | `5acef62ec77681c9a05c3050bb2a3970f3ec8336a06f25fe8a4e3252d5c782cf` |
| S | `0182254464ff7a360017e8c45ae2f1dc6a5b06f993351c6c78552bdeb01a58d9` |
| Order | 1 `em4305`, 2 `sdcard_sd`, 3 `t55xx`, 4 `iec`, 5 `swim`, 6 `am230x` |
| Signature check | the BLS signature of the round verified offline; two altered inputs both rejected |

The randomness was identical from two beacon hosts. A request made at 13:18:31Z, before the round time, was answered
that the round did not exist yet.

The order decided which four were attempted first; the last two followed. A failed attempt would have been
reported as attempted and failed, with the limit and the numbers, not dropped and not replaced by an easier role.
None failed.

### 7.3 Limits of the method

- **No public anchor for the report time.** The order rests on the commit times of the development repository, and
  nothing was published between the commit of the list and the beacon round. A reader can check that the order
  follows from the commit id and the round. A reader cannot check that the commit existed before the round: that
  rests on a local commit and on the project's own record.
- **One library.** A protocol without a decoder in this library at this version cannot enter. The library is the
  one the project already used for its judges.
- **Rules that need reading.** Rules 3, 6 and 7 rest on specifications that were read. Five decoders are out
  because no first-hand source was read, not because the chip was shown unable. The catalogue marks them.
- **Evidence as tiers B and C.** One gate-level row for each protocol, and no autonomy check.

### 7.4 The six protocols

| Place | Decoder | Protocol and the chip's role | Lines | Nominal rate | Main demand of the contract | Firmware |
|---|---|---|---|---|---|---|
| 1 | `em4305` | EM4205/EM4305 commands, reader to tag; the chip is the reader | 1 | 3.9 kbit/s | all five commands (Login, Write Word, Read Word, Protect, Disable) with their parity bits and the pause after each | 61 words |
| 2 | `sdcard_sd` | SD card, command line in SD mode; the chip is the host | 2 | 400 kHz | card identification from power-up to the stand-by state: at least 74 clocks, CMD0, CMD8, CMD55 and ACMD41 until the card is ready, CMD2, CMD3 | 160 words |
| 3 | `t55xx` | T55xx downlink; the chip is the reader | 1 | 3.7 or 1.9 kbit/s | the fixed-bit-length commands: standard and protected write, direct access, wake-up, regular read of page 0 and page 1, reset | 60 words |
| 4 | `iec` | Commodore serial bus; the chip is the controller, the computer's side | 3 | about 11 kbit/s | LISTEN, data and UNLISTEN with EOI; TALK, turnaround, receive with EOI and UNTALK; a device that is not present | 107 words |
| 5 | `swim` | STM8 SWIM, low-speed format; the chip is the device side | 1 | 363.6 kbit/s | the entry sequence and the synchronisation frame; the commands SRST, ROTF and WOTF with parity and acknowledge on every frame; a read cancelled by a new command; arbitration; the communication reset | 188 words |
| 6 | `am230x` | AM2302 single-bus sensor; the chip is the sensor | 1 | 13.2 or 8.3 kbit/s | the response and the 40 data bits after a valid start signal, with the checksum computed on chip; no answer to a start that is too short | 134 words |

In two places the contract took the harder of two readings.

- **The two readers make the carrier.** The chip's pad carries the 125 kHz carrier itself, switched on and off, not
  the bare envelope of the gaps. The third-party decoders work on carrier edges; on an envelope they decode no bit.
  Limit rows run at 100 kHz and at 149.25 kHz.
- **The SD host runs the identification by itself.** The host hands over one word, the low 12 bits of the CMD8
  argument, and sends nothing after the start. The chip builds every command and computes every CRC7. It checks the
  CRC7 of the responses, decides the version branch and the ACMD41 loop, counts its own clocks to detect a missing
  response, and stops on an error.

What the readers do not have: a tag and a radio field. The pad is a logic-level signal, and the tag's reply is not
received. For the serial bus the host hands over up to 8 words, one byte with five tag bits each; everything on the
wires is the chip's. In section 5 the SD bus was rejected in the card role, where a card must answer within 50 ns.
Here the role rule gives the host role, in which the chip makes the clock.

For SWIM the memory is the host's. The chip is the SWIM module in front of it: it hands every acknowledged command
and byte to the host and asks for each byte it has to send. Bit times, parity, acknowledge, the byte count, repeat,
cancel, arbitration and reset are the chip's. For AM2302 the host hands over the two measured fields before the
start, and the chip computes the checksum.

### 7.5 State of the attempts

All six have a result record. Each record is one run of the frozen firmware on its judge's final list. It
holds every listed row on the RTL, the judge's gate-level row on the hardened netlist, and two recordings of that
row, replayed on the Hardcaml source. The RTL-unchanged check of section 1.3 passes in all six.

| Place | Program | RTL rows passed | Gate-level row | Cycles in each replay | Replay mismatches |
|---|---|---|---|---|---|
| 1 | EM4305 reader | 34 of 34 | pass | 446,168 | 0 |
| 2 | SD host | 25 of 25 | pass | 128,037 | 0 |
| 3 | T55xx reader | 32 of 32 | pass | 317,480 | 0 |
| 4 | Serial-bus controller | 18 of 18 | pass | 345,453 | 0 |
| 5 | SWIM device | 41 of 41 | pass | 308,701 | 0 |
| 6 | AM2302 sensor | 21 of 21 | pass | 236,997 | 0 |

In all: 171 RTL rows, 6 gate-level rows and 12 replays, with no failed row and no mismatch. Six were attempted and
six pass. A pass means that the firmware passes its judge's rows. How far those rows reach was measured for all
three judges, and wrong chips escaped; the numbers and the escapes are in section 6.7.

One fact about the last two programs is stated here, with its limit. The SWIM and AM2302 programs were frozen on
2026-12-23 at 21:27 UTC. Their judge's lists then had 27 and 12 rows, and no tester had yet attacked the judge: the
first tester's first cases were committed at 23:47 UTC.

The lists then grew twice, from 27 to 37 to 41 rows and from 12 to 15 to 21. Each time the added rows were aimed
at what a tester had just shown the lists to miss. The frozen programs passed every added row, 14 and 9, without a
change. In the run of record, started on 2026-12-24 at 08:26 UTC, the two firmware directories do not differ from
the frozen commit.

The limit of this fact: the added rows were aimed at gaps that testers had found, and they are not a sample of
all legal rows. No fresh wrong program was run against the final lists, and one wrong AM2302 program passes its
final list (section 6.7). The programs passed in
simulation, with the limits listed at the end of this section.

Notes on these records:

- **Optional rows.** Three optional SD rows, three optional serial-bus rows and two optional SWIM rows also pass.
  They are not counted in any result. One of the SD rows runs another program, `fw/sdhost/sd_sel.s` (194 words).
  EM4305 has 19 optional rows for a second program, `fw/em4305/em4305_reader_raw.s` (121 words), in which the chip
  makes the parity bits. They passed in development and are not in the result record. T55xx and AM2302 have no
  optional row.
- **A first run that was red.** The first run of the SD host and the serial-bus controller through the result
  scripts was red on one guard of the scripts, with every row passed. It is kept and told in section 6.8.
- **The adapters.** The scripts needed an adapter for each of the three kinds of tier D judge. No second tester
  has attacked them (section 6.8).
- **Host answers of SWIM.** The host holds the memory and answers each request of the chip with one word. The
  record counts these words, 0 to 255 per row; no answer was late and none was retried. The AM2302 host pushes
  nothing after the start.
- **Runs before the run of record.** For SWIM and AM2302, two short runs made the gate-level row and both
  recordings of each program at the same commit before the run of record. All their checks passed. They are not
  of record.
- **Queued commands of the readers.** A record counts host actions that came later than planned; a row of record
  has none. A reader command queued behind another has no planned time, so that count does not cover it.
- **Replays of the readers.** A reader row has no input from a tag, so its replay compares the chip's coil output
  alone.
- **Reviews.** Each of the first four records carries a review by someone who wrote none of the firmware, the
  judge or the scripts. No review found anything against a run. Each found one fault of form: in the record as
  reviewed, two or three copied lines were cut at 400 characters and lost the commit id of the judge's final
  state. The raw files hold them whole. The record writer was then changed, and the four records were issued
  again with the lines whole (section 6.8).
- **Reviews of the last two.** The records of SWIM and AM2302 carry a review as well. Each states one finding, on
  the judge and not on the run: no wrong program ran on more than 3 mandatory rows. The complete lists were run
  after the reviews (section 6.7).

What the results for SWIM and AM2302 do not show:

- **SWIM in the low-speed format only.** Rule 7 of the census leaves the high-speed format out. The memory is the
  host's: a read byte crosses the SPI link while the debug host waits, 50 to 150 µs per byte on this bench.
- **Limits that the SWIM firmware states.** A header is not checked to be a 0. Command codes 3 to 7 are
  acknowledged and treated like a write. A length of 0 is not handled. No reset is detected while the chip itself
  sends a frame or an acknowledge bit. No row puts these on the wire.
- **Limits that the AM2302 firmware states.** A start of at least 600.05 µs is answered; the rows have 400 µs, not
  answered, and 800 µs, answered. Both words of a read must be in the FIFO before the start. The 2 s that the
  manual asks between reads is not enforced. A host that pulls during an answer is not noticed.
- **Simulation only.** The rows run in RTL simulation, without pad delays, on a digital line with an ideal
  pull-up; rise and fall times are not modelled. The gate-level row has no delays.
- **One gate-level row per program**, as in tiers B and C, and no autonomy check.
- **The scripts' adapter for this judge** has its own tests only (section 6.8).
- **The final AM2302 list has a known hole.** One wrong program of the second tester passes all 21 rows (section
  6.7). No fresh wrong program was run against either final list.

### 7.6 The whole library

The table places all 111 decoders. A script builds it from the census files, and the script stops if its groups do
not add up to 111.

For a stacked decoder the last column speaks only of the wire-level protocol underneath. Nothing is claimed above
the wire level unless the stacked decoder itself was used in a judged row. Three were: `lin`, `onewire_network` and
`usb_packet`.

"Same class, not shown" means that rule 3 removed the decoder as a variant of a shown protocol. The chip was not run
on it, and it is not counted as covered.

| Outcome | Decoders | Count | The chip on that wire protocol |
|---|---|---|---|
| stacks on `spi` | `ade77xx`, `adf435x`, `adns5020`, `avr_isp`, `cc1101`, `enc28j60`, `max7219`, `mrf24j40`, `nes_gamepad`, `nrf24l01`, `rfm12`, `rgb_led_spi`, `sdcard_spi`, `spiflash`, `ssi32`, `x2444m` | 16 | wire level shown: SPI master and SSI encoder (tier A), SPI slave (tier B). None of these decoders is used in a row |
| stacks on `i2c` | `atsha204a`, `ds1307`, `edid`, `eeprom24xx`, `hdcp`, `i2cdemux`, `i2cfilter`, `lm75`, `mlx90614`, `mxc6225xu`, `nunchuk`, `pca9571`, `rtc8564`, `tca6408a`, `xfp` | 15 | wire level shown: I2C and SMBus with PEC (tier A). None of these decoders is used in a row |
| stacks on `uart` | `amulet_ascii`, `arm_etmv3`, `arm_itm`, `arm_tpiu`, `lin`, `midi`, `modbus`, `pan1321` | 8 | wire level shown: UART (tier A). Of these decoders only `lin` is used, in the LIN slave rows, tier C |
| stacks on `onewire_link` | `ds2408`, `ds243x`, `ds28ea00`, `onewire_network` | 4 | wire level shown: 1-Wire slave (tier C). Of these decoders only `onewire_network` is used, in the 1-Wire slave rows, tier C |
| stacks on `jtag` | `jtag_ejtag`, `jtag_stm32` | 2 | wire level shown: JTAG TAP (tier C). None of these decoders is used in a row |
| stacks on `ook` | `ook_oregon`, `ook_vis` | 2 | wire level shown: Manchester (tier A). None of these decoders is used in a row |
| stacks on `usb_signalling` | `usb_packet`, `usb_request` | 2 | wire level shown: USB low speed (tier A). Of these decoders only `usb_packet` is used, in the USB rows, tier A |
| stacks on `mdio` | `cfp` | 1 | wire level shown: MDIO clause 22 PHY (tier C). None of these decoders is used in a row |
| stacks on `microwire` | `eeprom93xx` | 1 | wire level: same class as SPI, not shown. None of these decoders is used in a row |
| wire level, the judge of a protocol here | `i2c` | 1 | I2C and SMBus with PEC (tier A) |
| wire level, the judge of a protocol here | `ook` | 1 | Manchester (tier A) |
| wire level, the judge of a protocol here | `spi` | 1 | SPI master and SSI encoder (tier A), SPI slave (tier B) |
| wire level, the judge of a protocol here | `uart` | 1 | UART (tier A) |
| wire level, the judge of a protocol here | `usb_signalling` | 1 | USB low speed (tier A) |
| wire level, the judge of a protocol here | `dmx512` | 1 | DMX512 transmit (tier B) |
| wire level, the judge of a protocol here | `i2s` | 1 | I2S transmit (tier B) |
| wire level, the judge of a protocol here | `ir_nec` | 1 | NEC infrared (tier B) |
| wire level, the judge of a protocol here | `wiegand` | 1 | Wiegand receive (tier B) |
| wire level, the judge of a protocol here | `can` | 1 | CAN transmit node (tier C) |
| wire level, the judge of a protocol here | `jtag` | 1 | JTAG TAP (tier C) |
| wire level, the judge of a protocol here | `mdio` | 1 | MDIO clause 22 PHY (tier C) |
| wire level, the judge of a protocol here | `onewire_link` | 1 | 1-Wire slave (tier C) |
| wire level, the judge of a protocol here | `ps2` | 1 | PS/2 device (tier C) |
| wire level, the judge of a protocol here | `rgb_led_ws281x` | 1 | WS2812 forwarding pixel (tier C) |
| wire level, the judge of a protocol here | `swd` | 1 | SWD target (tier C) |
| wire level, same class as a shown protocol | `dali`, `dsi`, `em4100` | 3 | same class, not shown: Manchester coding |
| wire level, same class as a shown protocol | `ir_rc5`, `ir_rc6`, `rc_encode` | 3 | same class, not shown: infrared remote code |
| wire level, same class as a shown protocol | `qi`, `usb_power_delivery` | 2 | same class, not shown: biphase mark, read as a version of Manchester coding |
| wire level, same class as a shown protocol | `microwire` | 1 | same class, not shown: SPI |
| wire level, same class as a shown protocol | `st7735` | 1 | same class, not shown: SPI with a data/command line |
| wire level, same class as a shown protocol | `tlc5620` | 1 | same class, not shown: SPI: a clocked word latched by a strobe |
| wire level, same class as a shown protocol | `avr_pdi` | 1 | same class, not shown: start/stop serial characters, with a clock line |
| wire level, out for a physical reason | `ac97` | 1 | no. Rule 4, more than 4 lines: 5 signal lines; bit clock 12.288 MHz |
| wire level, out for a physical reason | `aud` | 1 | no. Rule 4, more than 4 lines: 6 lines |
| wire level, out for a physical reason | `gpib` | 1 | no. Rule 4, more than 4 lines: 16 lines |
| wire level, out for a physical reason | `ieee488` | 1 | no. Rule 4, more than 4 lines: 16 lines |
| wire level, out for a physical reason | `lpc` | 1 | no. Rule 4, more than 4 lines: 6 lines |
| wire level, out for a physical reason | `mcs48` | 1 | no. Rule 4, more than 4 lines: 14 lines |
| wire level, out for a physical reason | `seven_segment` | 1 | no. Rule 4, more than 4 lines: 7 lines |
| wire level, out for a physical reason | `z80` | 1 | no. Rule 4, more than 4 lines: 11 lines |
| wire level, out for a physical reason | `cec` | 1 | no. Rule 6, rate outside 1 kbit/s to 1 Mbit/s: 417 bit/s, below 1 kbit/s |
| wire level, out for a physical reason | `dcf77` | 1 | no. Rule 6, rate outside 1 kbit/s to 1 Mbit/s: 1 bit/s |
| wire level, out for a physical reason | `flexray` | 1 | no. Rule 6, rate outside 1 kbit/s to 1 Mbit/s: 2.5 to 10 Mbit/s, above 1 Mbit/s |
| wire level, out for a physical reason | `spdif` | 1 | no. Rule 6, rate outside 1 kbit/s to 1 Mbit/s: 2.05 to 3.07 Mbit/s, above 1 Mbit/s |
| wire level, a rule could not be decided; counted as out | `maple_bus` (rule 6: no first-hand source), `miller` (rule 7: no first-hand source), `parallel` (rule 6: no first-hand source), `sda2506` (rule 3: no first-hand source), `tdm_audio` (rule 6: no first-hand source), `morse` (rule 6: its specification defines no bit rate) | 6 | not decided |
| not a protocol between two devices: counters and meters | `counter`, `graycode`, `guess_bitrate`, `jitter`, `pwm`, `signature`, `stepper_motor`, `timing` | 8 | not applicable; `graycode` reads the stimulus of the quadrature counter (tier B) |
| in the tier D list, place 1 | `em4305` | 1 | EM4205/EM4305 reader-to-tag commands, chip as reader: passes its judge's rows |
| in the tier D list, place 2 | `sdcard_sd` | 1 | SD card, SD mode, command line, chip as host: passes its judge's rows |
| in the tier D list, place 3 | `t55xx` | 1 | T55xx downlink, chip as reader: passes its judge's rows |
| in the tier D list, place 4 | `iec` | 1 | Commodore serial bus, chip as controller: passes its judge's rows |
| in the tier D list, place 5 | `swim` | 1 | STM8 SWIM, low-speed format, chip as device: passes its judge's rows |
| in the tier D list, place 6 | `am230x` | 1 | AM2302 single-bus sensor, chip as sensor: passes its judge's rows |

| Group | Decoders |
|---|---|
| stack on another decoder | 51 |
| wire level, the judge of a protocol here | 16 |
| wire level, same class as a shown protocol | 12 |
| wire level, out for a physical reason | 12 |
| wire level, a rule could not be decided | 6 |
| counters and meters | 8 |
| in the tier D list | 6 |
| in all | 111 |

All 16 judges belong to a protocol with a result record.
By rule, as in section 7.1: 51, 8, 29, 8, 0, 8, 1 decoders are out by rules 1 to 7, and 6 are in.
The first general decision set `avr_pdi`, `qi`, `tlc5620`, `usb_power_delivery` to out.
The second set `maple_bus`, `miller`, `parallel`, `sda2506`, `tdm_audio` to out.


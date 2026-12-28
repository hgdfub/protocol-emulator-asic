# Tier-D STM8 SWIM device (low-speed format) and AM2302 single-bus sensor profile r5 (W11-JUDGE-D3, 2026-12-24)

This file is the interface between the judge side and the firmware side for two tier-D protocols (tier-D plan
`docs/plans/w11/tierd/PLAN.md`, owner ruling W9-Q40 (a); census rows `swim` and `am230x` of
`docs/plans/w11/tierd/CENSUS.tsv`, order 5 and 6): what the chip must do on the pins and what the host computer
must see. It does not fix how (the program and the configuration are the firmware author's; the plan declares the
FIFO word formats where §2.6 leaves a choice). The judge, the peers and the bench are written blind to the firmware
(`test/judges/td_d3/`, `docs/plans/w11/judge-d3/bench/`). Points put to main are §6; each is built in the reading
marked "r1 uses". Nothing waits on them.



**r5 against r4 (commit 70d803e2d), 2026-12-24, after the second blind round: §8 has every change, with the
reason. For the firmware: no rule, no timing value, no FIFO word and no form of the row grammar changed, and no
check of the judge; four SWIM rows (S38-S41) and six AM2302 rows (M16-M21) are new and mandatory. §5 has the
limits added.**

**r4 against r3 (code commit 2cf813ed0), 2026-12-24, after the first blind round: §7 has every change, with the
reason. For the firmware: no rule W1-W13 or A1-A9 and no timing value changed; ten SWIM rows (S28-S37) and three
AM2302 rows (M13-M15) are new and mandatory, and one check of the judge is new (W9's earliest begin on the header
of a data frame that the debug host cancels, column `tim`).**

**r3 against r2 (commit b467a5a84), 2026-12-23: §4.3 only (which stub rows run in full); nothing for the firmware.**

**r2 against r1 (commit 935139eff), 2026-12-23. Nothing the chip must do became stricter.** (1) §2.6, TX words
left at the end: the answers to `need` words of cancelled reads after the chip's last data frame may be left (r1:
one); a chip need not drop an answer before it next reads. (2) §2.7, the debug host's acknowledge of a data frame
falls `per` after the fall of the chip's pb bit, or 250 ns after its rise if that is later (r1 had only the
first; with `per=2200` a legal 0 of the chip is longer than the debug host's bit). (3) §3.6, the reading host takes
the end of an answer at the rise of its 42nd pull, so that the next start can come 100 us later as A9 says (r1's
peer waited 300 us). (4) Row S15 has two `idle:400` steps (found by the coverage enumeration: without them no row
turned a device red whose pending read survives a communication reset). (5) §2.5 `reset`: the exception is the
arbitration header, as in `host-frame`. (6) §4.3: the stub lists cut some rows with `--budget 5000`
(r3 says which). (7) §6: main's rulings. The rules W1-W13, A1-A9, the timing tables and the FIFO words are r1's.

Sources (first-hand; excerpts with line numbers in `raw/`; URLs and sha256 in `raw/sources.txt`):
- `UM Lnnn`, `UM Fn`, `UM T3`: STMicroelectronics UM0470 rev 4, "STM8 SWIM communication protocol and debug
  module" (the file the census read, same sha256): text lines, figures 4 to 10 read from the page images, Table 3.
  `raw/um0470-excerpt.txt`.
- `DS Lnnnn`: STM8S003F3/K3 data sheet DS7147 Rev 10, Table 34: the accuracy of the HSI oscillator, to which UM L374
  refers ("see STM8 datasheets for HSI clock accuracy"). `raw/stm8s003-excerpt.txt`.
- `AM Lnnn`, `AM P6`: Aosong AM2302 product manual (the file the census read, same sha256): text lines, Table 6,
  the timing diagram Pic 6 read from the page image. `raw/am2302-excerpt.txt`.
- `SRD swim Lnnn`, `SRD am Lnnn`: libsigrokdecode 0.5.3 decoders `swim` and `am230x` (the deb pinned in
  `env/judge/Dockerfile`), `pd.py` line numbers. `raw/sigrok-swim-am230x-0.5.3.txt`.

## 1 Common to both protocols

- Clock 40 MHz (25 ns). Host link and loading as the G-C bench, host model the good A.2.4 host of seed
  `gcplan.GC_SEED`. Times: ns at the pads, from edge 0 (the rising clock edge at which the reset synchronizer
  releases). START = the host computer's START frame of core 0. **Peer time 0 = START + 2,000 cycles (50 us)**: the
  peer's first action of every row.
- In both protocols **the chip is the device**: a debug host (SWIM) or a reading host (AM2302) on the bench starts
  every exchange; the chip answers on the same line. "Host computer" below is always the SPI side of the chip (the
  machine that loads the program and moves FIFO words); "debug host", "reading host" or "peer" is the other end of
  the protocol line.
- One open-drain line per protocol, on a `uio` pad with the pull-up in the bench (pad model `od_mask`). The line's
  level is the wired AND of the chip's pull (`uio_oe` = 1 and `uio_out` = 0) and the peer's pull. **The chip never
  drives the line high**: `uio_oe` = 1 with `uio_out` = 1 on the protocol pad at any instant is red (`drv`). The
  bench's pull-up is ideal: a released line is 1 at once (rise and fall times are not modelled, §5).
- Pads not named in a protocol's pin table stay quiet: `uo_out[0..6]` = 0 and every other `uio_oe` = 0 from edge 0
  to the end (column `drv`). `ui_in[4]` (LISTEN) and the other `ui_in` bits are held 0 by the bench.
- Hygiene (column `hyg`): FLAGS ILL = 0 and OVERRUN = 0 of every loaded core, CHIP_STAT OP_REJ = 0, HIF_ERR = 0, no
  pad-monitor error; the plan rules of §1.2 and §1.3.
- A pull of the chip is measured from the instant its pad begins to pull to the instant it stops (both from the
  dump, `uio_oe` and `uio_out`); a time "from the fall" or "to the rise" of the line is taken on the resolved line.
  Every bound of this profile is inclusive and is tested on the whole interval, never at a sampling instant.
- Evidence label (tier D, TD-5): "written after the freeze; taken in public-beacon order from the third-party
  decoder list". Third-party decode: sigrok `swim` and `am230x` (column `sig`); every other column is named in
  §2.11 and §3.9 as spec-derived, project rule or bench check.
- Run length. The bench stops a row 20,000 cycles after the peer has finished its script (it finishes early, with
  a reason, when the chip does not answer within the waiting times of §2.7 / §3.6: a row never runs to its budget
  because the chip is silent), or at the row's budget B = 2 x D + 20,000 cycles after START, whichever comes
  first; D is the duration of the same row with the reference device of this profile (`d3swim_ref`, `d3am_ref`),
  printed per row by the bench. A row whose peer has not finished at B is red (`seq`).

### 1.1 The plan (JSON; `fw/swim/plans/NAME.json`, `fw/am230x/plans/NAME.json`; a name with a `/` is a repository path)

The schema of `docs/plans/w11/judge-d2/PROFILE.md` §1.1, loaded the same way:

```json
{"plan": "NAME", "clk": 25, "words": [16-bit program words of core 0],
 "cfg_bursts": [[ADDR, [values]], ...], "chip_cfg": [[ADDR, [values]], ...], "regs": [[INDEX, VALUE], ...],
 "cores": [{"core": 1, "words": [...], "cfg_bursts": [...], "regs": [...]}],
 "prefill": [TX FIFO words of core 0 pushed before the row's words],
 "poll_gap": 1000, "end_after": 20000, "final_reads": [RA, ...],
 "tx_format": {...}, "rx_format": {...}}
```

- `cores` (optional): further cores (1, 2), each loaded like core 0 and started before core 0, in list order; core
  0's START is the bench's start mark. TX words go to core 0 and RX words are read from core 0 only.
- `prefill` (optional): constants, the same for every row, pushed before the row's own words. `prefill` plus what
  the bench pushes before START must fit the TX FIFO (8 words).
- RX is drained by polling from START to the end of the run: XFER frames that pop up to 8 words of core 0, with
  1,000 idle cycles between two frames. A chip that loses a word because the RX FIFO was full is red (`hyg`
  OVERRUN, `rx`).
- All rows of a protocol's list run **one plan**: `dev` for SWIM, `sensor` for AM2302 (the list names it; one
  program image and one configuration for every row, whatever the peer sends).

### 1.2 What the host computer may do and what the chip must do itself

The host computer loads the program, the configuration and the registers of the plan, pushes `prefill`, starts the
cores and pops RX words. Beyond that it does exactly this, and the bench (not the plan) does it:

- **AM2302**: before START it pushes two TX words per read of the row, in the order of the reads: the humidity
  field and the temperature field, each the 16 bits that go on the wire (§3.5). It pushes nothing after START. The
  host computer therefore holds the "measurement" (the sensor element is not on the chip) and has done the
  sign-and-magnitude coding of the temperature. **The chip does everything else**: it finds the start signal and
  tells a start that is too short from a valid one, times the response and all 40 bits, serialises the two fields
  most-significant bit first, **computes the checksum byte itself** (the sum of the four bytes modulo 256; the
  host computer never sends it), ends the transmission, and reports the checksum it sent (one RX word per read).
- **SWIM**: the host computer **holds the memory** that the read and write commands act on (16 MiB of address
  space; the chip has no addressable store: isa.md §2.1). The chip is the SWIM module in front of it, and the SPI
  link is the memory bus: the chip hands every command and every byte it has acknowledged to the host computer
  (RX), and asks for each byte it has to send, one at a time (an RX word `need`); the host computer answers each
  `need` with exactly one TX word, the byte at the address the pending read has reached (§2.6). This is a table
  look-up done by the bench's fixed memory service, the same for every plan; a plan cannot change it. The host
  computer never sees a bit time, a parity bit or an acknowledge and decides none of them. **The chip does
  everything on the wire**: it detects the entry sequence and sends the synchronisation frame, measures every low
  pulse of the debug host and decides 1, 0 or communication reset, **checks the parity of every frame and decides
  acknowledge or negative acknowledge itself**, decodes the command, counts the N bytes of a read or write,
  frames every byte it sends with header and **its own parity bit**, times its own pulses, repeats a byte the
  debug host refused, and gives way when the debug host starts a command.
- UM0470 lets the device answer a read "when the SWIM is ready" (UM L539-L540) and gives no time for it: the
  round trip of a `need` (50 to 150 us on the bench) is inside the specification. The write-up must say that
  the memory is the host computer's and that a read byte crosses the SPI link while the debug host waits.

### 1.3 Values of a run and who sets them

| Value | From | If the plan says otherwise |
|---|---|---|
| quiet time after the peer's end (`end_after`) | fixed: 20,000 cycles | recorded in `result.json` (`info.plan_ignored`), not used; the judge measures the quiet time in the dump and is red (`hyg`) under 20,000 cycles |
| idle cycles between two pop frames (`poll_gap`) | fixed: 1,000 cycles | recorded, not used |
| the peer's waiting times (§2.7, §3.6), the budget B, `--budget N` | the bench; N from the list line | not plan values |
| the clock period `clk` | must be 25 | the bench refuses the plan (`rc`) |
| `rx_format`, `tx_format` (SWIM) | the plan, inside §2.6 | an invalid format stops the run (`rc`) |
| the memory service, the initial memory, the measurements | the bench, from the list line | not plan values |
| `prefill`, `final_reads`, program, configuration, registers, further cores | the plan | the thing under test; a timed action (`actions`) is red (`hyg`) |

## 2 SWIM device (STM8 single wire interface module, low-speed bit format)

### 2.1 Role and scope

| Item | Value | Source |
|---|---|---|
| Role | the microcontroller's side of SWIM: the device that a debug host activates, writes and reads | census row `swim` (role, 1 line); UM L207-L208, L248-L264 |
| Bit format | **low speed only**: a bit is 22 periods of the SWIM clock; the SWIM clock is 8 MHz (125 ns): 2.75 us, 363.6 kbit/s | UM L374-L376, L450-L454; census row (rate) |
| Modes | OFF after reset; ACTIVE after the entry sequence. The chip never leaves ACTIVE in a row | UM L251-L264, L341-L349 |
| Commands | SRST 000, ROTF 001, WOTF 010 | UM L545-L553 |
| Not the chip's | the high-speed format and the HS bit; the SWIM_CSR bits (the register is a byte of the host computer's memory like any other: SWIM_DM, RST, PRI have no effect on the chip); the reset that SRST asks for (the host computer's business); the debug module of UM section 4; I/O mode; reserved command codes | census row (C7); §5 |

### 2.2 Pins

| Line | Pad | Direction | Bench |
|---|---|---|---|
| SWIM | `uio[3]` (open drain: pull low or release; external input 8) | both | open-drain pad model (`od_mask` bit 3) with the pull-up; the debug host pulls through `peer_pull_r[3]` |

UM L207 (open-drain, bidirectional), L666-L667. Autonomy declaration: `peer_inputs` = `uio_in_3`; `chip_outputs` =
`uio_3`; `bit_time_ns` = 2750; `clock_period_ns` = 25.

### 2.3 Timing values

"Period" = one period of the 8 MHz SWIM clock, 125 ns. The device's clock tolerance is +-5 % (DS L3076-L3077;
UM L374 sends the reader there). The chip's own clock is exact; the tolerance is what the judge allows a device.

| Symbol | What | Bound | Source |
|---|---|---|---|
| T1 | low time of a 1 **the chip sends** (also an acknowledge) | 150 to 250 ns | UM T3 (Tb1 low speed), L704-L705 |
| T0 | low time of a 0 **the chip sends** (also a negative acknowledge) | 1,600 to 2,400 ns | UM T3 (tb0 low speed), L702; §6 Q-D3-1 |
| PER | fall to fall of two consecutive bits of one frame the chip sends | 22 periods +-5 %: 2,612.5 to 2,887.5 ns | UM L451, L375; DS L3076; §6 Q-D3-2 |
| SYNC | the chip's synchronisation frame | one pull of 128 periods +-5 %: 15,200 to 16,800 ns | UM L360-L361, L609-L610; DS L3076 |
| D1 | a low **from the debug host** that the chip must read as 1 | up to 8 periods; the rows use 150 to 925 ns | UM L456; row values: T3 edges 150 and 250, and 925 = 8 periods of a clock 5 % fast (950) less one chip cycle |
| D0 | a low from the debug host that the chip must read as 0 | 9 periods or more; the rows use 1,200 to 2,500 ns | UM L457; row values: T3 edges 1,600 and 2,400, the format's own 20 periods (2,500), and 1,200 = 9 periods of a clock 5 % slow (1,181.25) plus one chip cycle |
| RST | a low from the debug host that is a communication reset | more than 64 periods; the rows use 8,500 ns (64 periods of a clock 5 % slow is 8,400) and 16,000 ns (the 128 periods a host sends) | UM L603-L606 |
| LEAD | from the end of a synchronisation frame to the debug host's next fall | at least 300 ns | UM L364-L365 |
| tib | high time between two bits | more than 0 | UM T3 |
| tif | from the end of a frame to the next frame | 0 or more | UM T3 |

What the debug host of the rows sends (switches of §2.9): bit period `per` 2,750 ns (2,200 in the rows that use the
100 ns clock of Table 3's heading), a 1 with `t1` 250 ns low (the format's 2 periods), a 0 with `t0` 2,500 ns low
(20 periods); the entry sequence of UM L341-L347 and F5: 16,000 ns low, then four times 500 us high and 500 us
low, then four times 250 us high and 250 us low, then released (6,016 us in all).

### 2.4 What the device must do

States: OFF (after reset), ACTIVE. In ACTIVE the chip is idle, or inside a frame, or has a read pending.

| Rule | The chip must | Source |
|---|---|---|
| W1 | **OFF**: pull nothing, whatever is on the line (commands, long lows), until a complete entry sequence has been seen | UM L253-L255, L317; F3 |
| W2 | **Entry**: after the last rise of the entry sequence, send one synchronisation frame (SYNC). It begins after that rise and, on the bench, within 1 ms (the bench's waiting time, §2.7). An incomplete sequence (four pulses at 1 kHz and three at 2 kHz, then silence) or one without the frequency ratio (eight pulses at 1 kHz) does not activate: no pull, and W1 goes on | UM L341-L349, L359-L361; "the frequency ratio is detected and allows the SWIM entry" L344-L345 |
| W3 | be ready for a frame whose header begins LEAD = 300 ns after the end of its synchronisation frame | UM L364-L365 |
| W4 | read every low of the debug host by its length: D1 a 1, D0 a 0, RST a communication reset (W12) | UM L455-L457, L603-L606 |
| W5 | **Frames from the debug host**: a command is header 0, b2, b1, b0, pb; a byte is header 0, b7 ... b0, pb; first bit first as written; pb = the XOR of the b bits. After the pb bit the chip sends one bit, the acknowledge: **1 if the parity is right, 0 (negative acknowledge) if it is wrong** | UM L500-L512, F8 |
| W6 | The acknowledge bit begins after the line has risen from the pb bit (tib > 0) and, on the bench, within 200 us. A negative acknowledge is also allowed on a frame with the right parity while the chip "is not yet ready" (UM L506-L507): the debug host then sends the same frame again (the bench does so up to 8 times per frame) | UM L505-L507, T3 |
| W7 | A frame answered with a negative acknowledge is **not taken**: no RX word, no change of state; the frame sent again is treated as the frame it repeats | UM L505-L507, L595-L596 |
| W8 | **Commands**. The first frame in ACTIVE, and the first after a command has ended, is a command. SRST: nothing follows. ROTF and WOTF: four bytes follow, N (1 to 255), then the address @E, @H, @L (24 bits, high byte first). WOTF: N more bytes follow from the debug host, written to @, @+1, ... ROTF: the chip sends the N bytes at @, @+1, ... (W9). Every acknowledged command and byte goes to the host computer (§2.6) | UM L545-L575, L586-L596 |
| W9 | **Read data**: for each byte a frame header 1, b7 ... b0, pb = the XOR of b7 ... b0, sent with T1, T0, PER; then the chip releases the line and the debug host sends the acknowledge bit. On a negative acknowledge the chip sends **the same byte again**; on an acknowledge the next byte, until N bytes have been acknowledged; then nothing more. A data frame begins no earlier than 2,612.5 ns (one bit, less 5 %) after the fall of the acknowledge bit before it (tif >= 0), and on the bench within 2 ms | UM L525-L529, F9, L575, L538-L540; pb: §6 Q-D3-3 |
| W10 | **A command while a read is pending** (before the first data byte, or after the acknowledge of any data byte): the read is cancelled; the chip receives and acknowledges the new command and sends no further byte of the old read. This does not exist during a write: there every frame is the next byte | UM L538-L542 |
| W11 | **Arbitration**: when the debug host's header falls within 250 ns after the chip's own header fall (or the chip's header falls within 250 ns after the debug host's), the chip's pull is at most T1 long, the chip sees that the line is low without its own pull, sends nothing more of its frame, and receives the debug host's frame as W10. The byte it was about to send is not sent later. **The window is the whole of the 250 ns, both ends included** (the rows: 1, 100 and 250 ns after the chip's fall). UM0470 names no instant at which the device looks: a chip may look at the line once, several times or all the time, and with a header of 150 ns as well as of 250 ns, as long as a debug host's header that falls anywhere in the window stops its frame; with a header shorter than the delay the line is high again in between, and the fall that follows is the debug host's. **The header of a frame that ends this way is still the begin of a data frame: W9's earliest begin holds for it** (r4, §7) | UM L483-L486; the 250 ns: §6 Q-D3-5 |
| W12 | **Communication reset**: a low longer than 64 periods in ACTIVE (the rows: 8,500, 16,000 and 30,000 ns; idle, with a read pending, and in a frame from the debug host **at every place: in the place of the header of a byte, after any number of its bits, and in the place of its pb bit**) ends whatever was in progress (a frame is dropped, a pending read is cancelled, a write in progress ends with the bytes acknowledged so far). The chip answers with one synchronisation frame (SYNC) that begins after the debug host has released the line and, on the bench, within 1 ms. The next frame is a command | UM L603-L610 |
| W13 | Everything the chip pulls is one of: a synchronisation frame, an acknowledge bit, a bit of a data frame, an arbitration header (W11). Any other pull, at any time, is red (`drv`): §2.5 | W1-W12 |

Parity in numbers: command 001 has pb = 1, 010 has pb = 1, 000 has pb = 0; byte 0xA0 has pb = 0, 0x80 has pb = 1.
A read data frame of byte 0x80 is 1, 1,0,0,0,0,0,0,0, 1 on the wire (header, data, pb).

### 2.5 Drive permission (what the chip may pull, phase by phase; column `drv`, with `tim` where a time bounds it)

The judge follows the exchange in the dump (the debug host's pulls from the bench's own record, the chip's pulls
from the pad) and cuts the run into phases. For the whole of each phase:

| Phase | From, to | The chip may |
|---|---|---|
| `off` | edge 0 to the last rise of a complete entry sequence (to the end of the run if there is none) | pull nothing |
| `sync-due` | that rise, or the rise that ends a communication reset, to the chip's next pull | pull nothing; the pull that ends the phase is the synchronisation frame |
| `sync` | the synchronisation frame | hold one pull (SYNC) |
| `idle` | the end of a synchronisation frame, of an acknowledge bit that ended a frame, or of the last byte of a read, to the next fall of the line | pull nothing; with a read pending the fall may be the chip's own header (W9) |
| `host-frame` | the fall of the debug host's header to the rise of its pb bit | pull nothing, except an arbitration header: a pull of at most T1 (`tim`) that begins no later than 250 ns after the header's fall (W11) and no earlier than W9 allows a data frame to begin (`tim`) |
| `ack-due` | the rise of the pb bit to the chip's next pull | pull nothing; the pull that ends the phase is the acknowledge bit |
| `ack` | the acknowledge bit | hold one pull (T1 or T0) |
| `dev-frame` | the fall of the chip's header to the end of its pb bit's pull | only the ten bits of the frame (T1, T0, PER) |
| `host-ack` | the end of the chip's pb pull to the rise of the debug host's acknowledge bit | pull nothing |
| `reset` | the fall of a communication reset to its rise | pull nothing, except an arbitration header as in `host-frame`: the chip's header against the fall of the reset (W11) |
| `end` | the end of the script to the end of the run | pull nothing |

A phase that the table does not have, or a run that the phases do not cover from edge 0 to its end, stops the judge
(`rc`). `COVERAGE.md` part 1 prints the table from the model with the rule behind every entry.

### 2.6 Host interface: FIFO words (core 0)

**RX (chip to host computer), in the order of the wire.** One word for every frame of the debug host that the chip
acknowledged, and one word for every byte the chip wants to send:

| Class | Meaning | Value field |
|---|---|---|
| `cmd` | an acknowledged command frame | bits 2..0 = b2 b1 b0 (0 SRST, 1 ROTF, 2 WOTF) |
| `byte` | an acknowledged byte frame (N, @E, @H, @L, write data) | bits 7..0 = b7 ... b0 |
| `need` | "give me the next byte of the pending read" | none |

`rx_format`: `{"cmd": {"mask": M, "match": V}, "byte": {"mask": M, "match": V}, "need": {"mask": M, "match": V}}`.
A word w is of a class when `w & mask == match`. `cmd.mask` must not cover bits 2..0, `byte.mask` not bits 7..0;
every two classes must differ in a bit that both masks cover (no word is of two classes). A word of no class is
red (`rx`). Nothing is pushed for a frame answered with a negative acknowledge, for a synchronisation frame, for a
communication reset, or for a byte the chip sends.

**TX (host computer to chip).** Only the answers of the memory service: one word per `need`, pushed after that
`need` was popped. `tx_format`: `{"byte": "low"}` (the byte in bits 7..0, bits 15..8 zero) or `{"byte": "high"}`
(bits 15..8, bits 7..0 zero).

**The memory service (the bench; `d3swim_spec.Memory`, the same for every plan).** It reads the RX words in order:
- a `cmd` word begins a command and ends the one before it (whatever state that was in); SRST changes nothing;
- after `cmd` ROTF or WOTF the next four `byte` words are N, @E, @H, @L; after a WOTF header the next N `byte`
  words are written to @, @+1, ... (addresses modulo 2^24); 
- a `need` after a complete ROTF header is answered with the byte at @ + k, k = the number of `need` words of this
  read before it, as long as k < N;
- anything else (a `need` without a pending read or beyond N, a `byte` where none is due, a command code above 2,
  N = 0) is recorded as a service error (red, `rx`), and a `need` among them gets no answer.
The memory at the start of a row: byte at address A = (A xor (A >> 8) xor (A >> 16) xor 0x5A) & 0xFF, changed by
the row's `mem=` switch (§2.9). The chip uses for a read only the answers to that read's own `need` words: a
`need` it pushed for a read that was then cancelled is still answered, and that answer must not become a byte of a
later read (the rows S11 and S12 show it on the wire).

**What the host computer must see (`rx`)**: exactly the words that the wire implies, in order: a `cmd` or `byte`
word with the value on the wire for every frame the chip acknowledged; `need` words only inside a read, as many
as the bytes the chip went on to send (a byte sent twice after a negative acknowledge of the debug host counts
once), plus at most one more in a read that was cancelled or reset; no service error; and at the end of the run
no TX word left over other than the answers to such last `need` words of reads that were cancelled or reset
after the chip's last data frame (the chip need not drop an answer before it next reads; it must never send one).

### 2.7 The peer (debug host model, `test/judges/td_d3/d3swim_host.py`) and the run

- It follows the row's script (§2.9) and reacts to the chip the way UM0470 lets a debug host react; it is never
  stricter than the rules of §2.4. It reads a bit of the chip by its low time (under 1,000 ns: 1; the judge, not
  the peer, holds the chip to T1 and T0). It keeps a record of every pull it makes and of what it read
  (`result.json` `peer`), and the judge compares that record with the dump (`rc`).
- A frame: header and bits with `t1`, `t0`, `per`; then it releases the line and waits for the acknowledge bit.
  Acknowledge: on to the next frame, whose header falls `per` + `gap` after the fall of the acknowledge bit
  (`gap` 0 by default: tif = 0), or 250 ns after the rise of that bit if that is later (a negative acknowledge
  of the chip may be longer than a fast debug host's bit). Negative acknowledge: the same frame again, with the right parity if the row had
  asked for a wrong one (a wrong parity is sent once), at most 8 times. After a synchronisation frame the first
  header falls `lead` after its end (default 1,000 ns; row S25: 300).
- A read: after the acknowledge of @L it listens. A frame of the chip: ten falls; its own acknowledge bit falls
  `per` after the fall of the chip's pb bit, or 250 ns after the rise of that bit if that is later: an acknowledge (1), or once a negative acknowledge (0) where the row
  says `/nK`. After N acknowledged bytes the next step follows, its header `per` + `gap` after the last
  acknowledge bit's fall.
- Cancel `/cK` (K bytes acknowledged, K < N): the next step's header falls 2,600 ns after the fall of the
  acknowledge bit before it when that bit was the debug host's (K >= 1: earlier than any data frame W9 allows),
  2,900 ns after it when it was the chip's (K = 0). If the chip's header has fallen before that instant: within
  250 ns the debug host pulls all the same (arbitration, W11); longer ago, the debug host takes the byte,
  acknowledges it and cancels after that byte instead (the judge follows what happened).
- Arbitration `/aK`: the debug host waits for the fall of the chip's header of data byte K (counted from 0) and
  pulls its own header `arb` ns later (default 100; 1 to 250, the window of W11).
- A communication reset `rst[:NS]` (default 16,000) is sent like a frame, at the instant a header would fall; a
  break `/bF.J[.NS]` stops frame F of a command after J bits (the header counts; J = 0: the frames before F are
  sent and acknowledged, and the reset comes at the instant the header of frame F would fall) and sends the reset
  (NS long, default 16,000) where bit J would have begun. After it the peer waits for the synchronisation frame.
- **Waiting times (bench checks, not UM0470; the chip is red in `seq` when one runs out, and the peer ends the row
  there, with the reason)**: synchronisation frame 1 ms after the entry sequence or a reset; acknowledge bit
  200 us after the fall of the pb bit; first data frame, and each next one, 2 ms; 8 repeats of one frame. Where
  the model says that nothing must come (OFF, a failed entry) the peer watches for 200 us after a frame or a long low and
  goes on; whatever the chip pulls there is red (`drv`).
- Durations: the entry sequence 6.02 ms (240,640 cycles); a frame of a byte with its acknowledge 30.25 us; a
  read byte about 30 us plus the round trip of its `need`. Row lengths: §2.10.

### 2.8 The plan: §1.1 with the formats of §2.6. All rows: `fw/swim/plans/dev.json`.

### 2.9 Row grammar (`lists/swim.txt`): `KEY PLAN step ... [switch ...] [--want W] [--budget N]`

Steps, in order:
- `ent` the entry sequence; `ent:43` four pulses at 1 kHz and three at 2 kHz; `ent:same` eight pulses at 1 kHz.
  After `ent` the peer waits for the synchronisation frame; after the other two it expects none.
- `srst`; `w:AAAAAA:HH,HH,...` (WOTF, N = the number of bytes; `w:AAAAAA:*N` writes N bytes, byte i =
  (37 x i + 11) & 0xFF); `r:AAAAAA:N` (ROTF). Addresses and bytes in hexadecimal, N in decimal.
- `rst` or `rst:NS` a communication reset; `idle:US` the line left alone for US microseconds.
- Step modifiers: `/pF` frame F of the step (0 the command, 1 N, 2 @E, 3 @H, 4 @L, 5.. the write data) is sent
  once with its pb bit inverted; `/nK` the debug host answers data byte K of a read once with a negative
  acknowledge; `/cK` and `/aK` cancel and arbitration (§2.7; the next step must be a command, after `/cK` also `rst`); `/bF.J` or
  `/bF.J.NS` break and communication reset (§2.7; the rest of the step is not sent): J = 1 to 4 in the command
  frame (F = 0), 0 to 9 in a byte frame (9: in the place of the pb bit), NS = 8,500 to 30,000.
Switches: `per=NS`, `t1=NS`, `t0=NS` (the debug host's bits, §2.3), `lead=NS`, `gap=NS`, `arb=NS` (1 to 250: W11),
`mem=AAAAAA:HH,HH,...` (initial memory, may be given more than once). The grammar refuses a row outside the
contract (a `t1` above 925 or a `t0` under 1,200 or over 2,500, `lead` under 300, N outside 1..255, a step after `/c` or `/a` that is none of those named), and a row that the third-party decoder cannot read as the specification does: the decoder takes a
bit for 0 when its low is at least half of the bit (SRD swim L213-L218), so a row needs `t1` < `per`/2 <= `t0`.

### 2.10 Rows (`lists/swim.txt`; expected outcomes derived from §2.4-§2.6 by `d3swim_spec`)

All with plan `dev`. "W" = `w:00C3A5:5A,A5,0F`, "R" = `r:00C3A5:3` (bytes with every bit at 0 and at 1 on both sides).

| Row | Steps and switches | Shows | Cycles (about) |
|---|---|---|---|
| S01-gl (**gate level**) | `ent w:007F80:A0 r:007F80:1` | entry, synchronisation frame, a write (UM L366: 0xA0 to SWIM_CSR) and its read-back | 262,000 |
| S02-srst | `ent srst r:000100:2 srst` | SRST acknowledged; ACTIVE afterwards | 265,000 |
| S03-read8 | `ent r:A55A3C:8` | a read of 8 bytes of the initial memory (all three address bytes matter) | 275,000 |
| S04-wr8 | `ent w:123456:00,FF,55,AA,01,80,7E,81 r:123456:8` | write, then read back | 290,000 |
| S05-two | `ent W R w:00C3A6:3C r:00C3A5:3 srst` | a second write over the first; command after command | 290,000 |
| S06-pcmd | `ent w:000010:11,22,33/p0 r:000010:3/p0` | parity error in a command frame: negative acknowledge, not taken | 280,000 |
| S07-pn | `ent w:000010:11,22,33/p1 r:000010:3/p1` | parity error in N | 280,000 |
| S08-paddr | `ent w:000010:11,22,33/p3 r:000010:3/p4 r:000010:1/p2` | parity error in each address byte | 290,000 |
| S09-pdata | `ent w:000010:11,22,33/p6 r:000010:3` | parity error in a write byte: written once, in its place | 280,000 |
| S10-hnak | `ent r:000200:3/n1 r:000200:1/n0` | negative acknowledge from the debug host: the same byte again | 280,000 |
| S11-cancel | `ent r:000300:4/c1 srst r:000310:2/c0 r:000320:2` | a command cancels a read after a byte and before the first; the read after it is right | 285,000 |
| S12-arb | `ent r:000300:4/a1 w:000300:99 r:000300:2/a0 r:000301:2` | arbitration at the second and at the first data frame | 290,000 |
| S13-rst | `ent rst R rst:8500 R` | communication reset when idle, 16,000 and 8,500 ns | 280,000 |
| S14-brk | `ent w:000020:AA,BB/b6.4 r:000020:2 srst/b0.2 srst` | reset in the middle of a write byte and of a command; the byte before it stays written | 285,000 |
| S15-rstread | `ent r:000400:4/c1 rst idle:400 r:000400:1 r:000404:3/c0 rst:8500 idle:400 srst` | reset with a read pending; 400 us of silence after it, in which a read that survived would go on | 320,000 |
| S16-off | `srst idle:300 rst idle:2000 ent r:000000:1` | OFF: no acknowledge, no synchronisation frame; the entry works afterwards | 345,000 |
| S17-ent43 | `ent:43 idle:2000 ent srst` | incomplete entry: nothing; a complete one afterwards activates | 560,000 |
| S18-entsame | `ent:same idle:2000 ent srst` | no frequency ratio: nothing; a complete one afterwards activates | 650,000 |
| S19-t1min | `ent W R t1=150` | D1 at 150 ns | 275,000 |
| S20-t0min | `ent W R t0=1600` | D0 at 1,600 ns | 275,000 |
| S21-t0tab | `ent W R t0=2400 t1=200` | D0 at 2,400 ns | 275,000 |
| S22-fast | `ent W R per=2200 t1=200 t0=2000` | the 100 ns clock of Table 3: 200 ns between a 0 and the next fall | 275,000 |
| S23-dec | `ent W R per=2200 t1=925 t0=1200` | the decode rule at both edges | 275,000 |
| S24-lead | `ent W R lead=300 gap=0` | LEAD = 300 ns | 275,000 |
| S25-gap | `ent W R gap=5000 srst` | frames with idle time between them | 280,000 |
| S26-w255 | `ent w:010000:*255 r:0100FC:3` | N = 255 written | 560,000 |
| S27-r255 | `ent r:FFFF80:255` | N = 255 read; the address passes 0xFFFFFF | 1,550,000 |
| S28-arb250 | `ent r:000300:4/a1 w:000300:99 r:000300:2/a0 r:000301:2 arb=250` | the far end of W11's window: the debug host's header 250 ns after the chip's, at the second and at the first data frame; the write and the read after them are right | 290,000 |
| S29-arb1 | `ent r:000300:4/a1 w:000300:99 r:000300:2/a0 r:000301:2 arb=1` | the near end of the window: 1 ns after the chip's header fall | 290,000 |
| S30-nak1200 | `ent srst rst w:00C3A5:5A,A5,80/p0 r:00C3A5:3/p4/n1 r:000200:1/n0 srst lead=300 per=2200 t1=925 t0=1200` | the fastest debug host and its shortest 0 everywhere: a negative acknowledge of 1,200 ns (and an acknowledge of 925 ns) from the debug host; the repeated byte no earlier than W9; parity errors, so that the frame is repeated 250 ns after the chip's own negative acknowledge; both after a reset, with LEAD = 300 ns | 290,000 |
| S31-brkcmd | `ent srst/b0.1.8500 r:000010:1/b0.2.8500 w:000010:AA/b0.3.8500 srst/b0.4.8500 srst` | a reset of 8,500 ns after 1, 2, 3 bits of a command frame and in the place of its pb bit | 250,000 |
| S32-brkbyte | `ent w:000020:11,22/b1.0.8500 r:000020:2/b1.1.8500 w:000020:11,22/b2.2.8500 r:000020:2/b3.3.8500 w:000020:11,22/b4.4.8500 w:000020:AA,BB/b5.5.8500 w:000020:CC,DD/b6.6.8500 r:000020:2/b4.7.8500 w:000020:EE,FF/b6.8.8500 w:000022:5A,A5/b6.9.8500 r:000020:4 srst` | a reset of 8,500 ns in a byte frame: in the place of its header and after 1 to 8 bits, and in the place of its pb bit; in N, @E, @H, @L and write bytes; what was written before each stays written | 330,000 |
| S33-brk16 | `ent srst/b0.4 w:000020:AA,BB/b1.0 r:000020:2/b4.9 w:000020:AA,BB/b6.9 r:000020:2 rst:30000 srst` | resets of 16,000 ns in the place of a pb bit and of a header, with the bits before them complete; a reset of 30,000 ns | 285,000 |
| S34-idle | `idle:7000 ent srst idle:7000 r:000100:2 srst` | 7 ms of idle line in OFF and in ACTIVE: nothing happens by itself | 820,000 |
| S35-pairs1 | `ent srst srst w:000040:11 srst w:000040:22 w:000041:33 rst rst r:000040:2/c0 srst r:000040:2/c0 w:000042:44 r:000040:3/c1 r:000040:1 r:000040:3/c1 w:000043:55 r:000040:4` | every kind of step after an SRST, a write, a read, a cancelled read (before the first byte and after a byte) and a reset (§4.2, the pair table) | 350,000 |
| S36-pairs2 | `ent r:000050:2/a0 srst r:000050:2/a0 w:000050:66 r:000050:3/a1 srst r:000050:3/a1 r:000050:1 srst srst rst w:000051:77 rst srst srst r:000050:2/c1 rst srst srst r:000050:2/c0 rst rst r:000050:2/c1 rst w:000051:78 r:000050:4` | the same after an arbitration (first and later data frame) and after a reset with a read pending; an SRST is followed by a second one, so that a command taken for another kind shows | 390,000 |
| S37-pairs3 | `ent w:000052:88 srst/b0.2 srst srst srst/b0.3 r:000052:1 srst/b0.1 w:000053:99 srst/b0.2 rst w:000054:AA/b2.3 srst srst w:000054:AA/b3.0 r:000052:1 r:000052:1/b1.1 w:000055:BB r:000052:1/b4.5 rst w:000056:CC,DD/b6.5 srst srst w:000056:EE,FF/b5.0 rst r:000052:5` | the same after a reset inside a command frame, inside N or an address byte, and inside a write byte | 365,000 |

| S38-fast1 | `ent rst:8500 rst:8500 srst rst:8500 w:000060:5A rst:8500 r:000060:1 rst:8500 r:000060:2/c0 srst r:000060:3/c1 srst r:000060:3/c1 rst:8500 w:000061:A5,C3/b1.0.8500 r:000060:2/a0 srst r:000060:3/a1 srst lead=300 per=2200 t1=200 t0=1200 arb=1` | the debug host's shortest ends together (LEAD 300 ns, a bit period of 2,200 ns, a 0 of 1,200 ns) with every kind of opening (§8.2): a reset of 8,500 ns at the earliest instant after the synchronisation frame of the entry and of a reset, after an SRST, a write and a read, in the place of the header of N, and as the cancel of a read after a byte; a header of 1,200 ns that cancels a read before its first byte and after a byte, and one that wins the arbitration 1 ns after the chip's header, at the first and at a later data frame | 315,000 |
| S39-fast250 | `ent r:000060:2/a0 srst r:000060:3/a1 w:000060:99 r:000060:1 per=2200 t1=200 t0=1200 arb=250` | the header of 1,200 ns 250 ns after the chip's header: it is over 1,450 ns after the chip's header fall | 280,000 |
| S40-slow250 | `ent w:000070:5A,A5,80 r:000070:3 w:000071:FF/p0 rst r:000070:2/c0 r:000070:3/c1 w:000072:81 r:000070:1 rst w:000073:7E/p2 r:000070:2/a0 w:000074:C3 r:000070:3/a1 r:000070:1 per=3000 t1=150 t0=2500 arb=250` | the debug host's longest bit period with its shortest 1 (2,850 ns from the rise of a 1 to the next fall) in a frame opened at every moment (§8.2): after the entry, a write, a read, the chip's negative acknowledge, a reset, a cancel before the first byte and after a byte, and an arbitration 250 ns after the chip's header; a 1 at every bit position of a byte and at b1 and b0 of a command; a read byte with pb = 1, so that the debug host's acknowledge falls 3,000 ns after the fall of the chip's short pb bit; a reset of 16,000 ns after a read | 370,000 |
| S41-slow1 | `ent r:000070:2/a0 w:000070:C3 r:000070:3/a1 r:000070:1 per=3000 t1=150 t0=2500 arb=1` | the same bit period in the frame that wins an arbitration 1 ns after the chip's header | 285,000 |

S28 to S37 were added after the first blind round (§7), S38 to S41 after the second (§8). The mandatory list is
41 rows, about 14.7 million cycles.

`lists/swim-opt.txt` (optional, not part of the claim): a debug host that leaves 200 ns of high after a 0 of
2,500 ns (`per=2700`), and a longer exchange of 16-byte reads and writes.

### 2.11 Judge columns (`test/judges/td_d3/d3swim_judge.py`)

| Column | Kind | What |
|---|---|---|
| `sig` | **third-party decode** | sigrok `swim` on the resolved line of the dump, every annotation class, compared (class by class, in order, texts) with **the same decoder's output on the reference wire**: the debug host's pulls exactly as in the dump, and in the place of each pull of the chip the pull the specification model demands there: it begins where the chip's pull began and has the chip's length where that length is inside the bound for the model's value (SYNC, T1 for a 1, T0 for a 0), else the model's nominal length (16,000, 200, 2,000 ns). A legal chip therefore gives the reference wire itself; a wrong value gives another wire. Where the exchange cannot be followed to its end (`seq`), there is no reference wire and `sig` is red with it |
| `seq` | spec-derived | the exchange as §2.4 demands it: every element the chip must send is there, in its place, with the model's value (acknowledge or negative acknowledge, header, the data bits against the memory, the parity bit, the count of bytes, no byte after a cancel); the peer finished its script |
| `tim` | spec-derived | T1, T0, PER, SYNC of every pull of the chip; the beginnings W2, W6, W9, W12 allow |
| `drv` | spec-derived | §2.5 over the whole run; never driven high; the other pads quiet |
| `rx` | project rule | the RX words of §2.6; the memory service without an error |
| `hyg` | project rule | §1; §1.3 |
| `rc` | bench check | the run completed; the peer's record equals the dump; the plan is valid; the decoder ran |

## 3 AM2302 single-bus sensor

### 3.1 Role and scope

| Item | Value | Source |
|---|---|---|
| Role | the sensor: answers a start signal of the reading host with a response and 40 data bits | census row `am230x` (role, 1 line); AM L150-L156 |
| Data | 40 bits, most significant first: humidity high byte, humidity low, temperature high, temperature low, checksum | AM L159-L160, L226-L229 |
| Checksum | the sum of the first four bytes, modulo 256 (the manual's "parity bit") | AM L193, L200-L203 |
| Not the chip's | the measurement itself and its coding (§1.2); the 2 s between two reads (§3.6, §5) | AM L136-L137 |

### 3.2 Pins

| Line | Pad | Direction | Bench |
|---|---|---|---|
| SDA | `uio[4]` (open drain: pull low or release; external input 9) | both | open-drain pad model (`od_mask` bit 4) with the pull-up; the reading host pulls through `peer_pull_r[4]` |

AM L150-L154 (open-drain or tri-state port, pull-up, idle high). Autonomy declaration: `peer_inputs` = `uio_in_4`;
`chip_outputs` = `uio_4`; `bit_time_ns` = 76000 (the census row's shorter bit); `clock_period_ns` = 25.

### 3.3 Timing values (AM L244-L253, Table 6; all in microseconds)

| Symbol | What | min | typ | max | Whose |
|---|---|---|---|---|---|
| Tbe | the start signal: the host's low | 800 | 1,000 | 20,000 | host |
| Tgo | from the host's release to the fall of the response | 20 | 30 | 200 | **chip** |
| Trel | response, low | 75 | 80 | 85 | chip |
| Treh | response, high | 75 | 80 | 85 | chip |
| TLOW | the low of every bit | 48 | 50 | 55 | chip |
| TH0 | the high of a 0 | 22 | 26 | 30 | chip |
| TH1 | the high of a 1 | 68 | 70 | 75 | chip |
| Ten | the low after the last bit, then released | 45 | 50 | 55 | chip |

Tgo is drawn in AM P6 from the host's release to the sensor's fall; the judge measures it from the rise of the line.

### 3.4 What the sensor must do

| Rule | The chip must | Source |
|---|---|---|
| A1 | pull nothing while the line is idle (**however long: the rows leave it idle for up to 7 ms before the first start, after an answer and after a short start**), while the host holds the start signal, and after its own transmission until the next valid start signal | AM L154-L156, L262-L264 |
| A2 | **Start**: a low of the host of 800 us or more (the rows: 800, 1,000 and 20,000 us), then released: answer | AM L176, L246, L271-L276 |
| A3 | **A start that is too short** (the rows: 50 to 400 us): do not respond: no pull. The measurement is not used up; a valid start afterwards is answered. **Each start signal is measured alone, from its own fall to its own rise**: two short ones in a row are two short ones (row M13), and the rule holds for the first start, after an answer and after another short start alike | AM L155-L156 ("if there is a sequence of confusion, the sensor will not respond to the host"); the band 400 to 800 us: §5, §6 Q-D3-6 |
| A4 | **Response**: the pull begins Tgo after the rise of the line, lasts Trel; then the line is high for Treh | AM L179, L247-L249, P6 |
| A5 | **40 bits**: each a pull of TLOW, then the line high for TH0 (a 0) or TH1 (a 1); the two TX words of the read, humidity then temperature, each most significant bit first, then the checksum byte | AM L226-L229, L250-L252, L287-L288 |
| A6 | **Checksum** = (humidity high + humidity low + temperature high + temperature low) modulo 256, **computed by the chip** | AM L193, L203 |
| A7 | **End**: after the high of the last bit a pull of Ten, then released; nothing more | AM L253, L296-L297 |
| A8 | each answered start uses the next two TX words; after its transmission the chip pushes one RX word, the checksum byte it sent in bits 7..0, bits 15..8 zero | §1.2 |
| A9 | be ready for the next start signal 100 us after it released the line (the rows: 100 us to 2 ms), **for a start of any legal length: the shortest valid one (800 us) and a short one (400 us) begin 100 us after the end pull in row M14**. After a start that was too short the next start comes no earlier than 300 us after its release (the reading host listens that long for a response, §3.6) | the judge's value: the manual's interval is 2 s (AM L136-L137), which a simulation cannot afford; §5 |

Examples of the manual: humidity 0x0292, temperature 0x010D: checksum 0xA2 (AM L200-L203); -10.1 degrees is
0x8065 (AM L211).

### 3.5 Host interface: FIFO words (core 0)

TX: for each `rd` step of the row, in order, two words pushed before START: the humidity field, then the
temperature field (bit 15 the sign, bits 14..0 the magnitude: AM L189-L191). At most four reads per row (8 words,
less `prefill`). RX: A8. No `tx_format`, no `rx_format`.

### 3.6 The peer (reading host model, `test/judges/td_d3/d3am_host.py`) and the run

- A start: pull for the step's length, release. Then it listens: if the line has not fallen 300 us after the
  release it notes "no response" and goes on (after a valid start that is the chip's failure, `seq`; after a
  short start it is what A3 demands). Once the line has fallen it takes as the end of the answer the rise of its
  42nd pull (the response, 40 bits, the end pull), or 300 us of high without a break (longer than any high the
  transmission has) if that comes first.
- The next step begins `gap` after the instant the line last rose (default 1,000 us; the rows go down to 100), or
  `gap` after the release of a start that got no response, and then not before the 300 us of listening are over
  (with `gap=100` the start after a short start begins 300 us after its release).
- The peer does not judge; it records its pulls and the times it saw (`result.json` `peer`).
- Durations: a read with a 1 ms start is about 5.4 ms (216,000 cycles).

### 3.7 The plan: §1.1 without formats. All rows: `fw/am230x/plans/sensor.json`.

### 3.8 Row grammar and rows (`lists/am230x.txt`): `KEY PLAN step ... [switch ...] [--want W] [--budget N]`

Steps: `rd:HHHH:TTTT` (a read; the two fields in hexadecimal; start signal 1,000 us) and `rd:HHHH:TTTT/sUS` (start
signal of US microseconds, 800 to 20,000); `short:US` (a start of 50 to 400 us; no words); `idle:US`. Switch:
`gap=US` (100 to 5,000).

| Row | Steps and switches | Shows | Cycles (about) |
|---|---|---|---|
| M01-gl (**gate level**) | `rd:0292:010D` | the manual's example, checksum 0xA2 | 220,000 |
| M02-zero | `rd:0000:0000` | all bits 0 | 180,000 |
| M03-max | `rd:03E7:0320` | 99.9 % and 80.0 degrees, the largest values of the ranges (AM L64, L67) | 215,000 |
| M04-neg | `rd:0292:8065` | -10.1 degrees (the manual's example) | 220,000 |
| M05-negmax | `rd:03E7:8190` | -40.0 degrees; the sum 0x1FB passes eight bits: checksum 0xFB | 225,000 |
| M06-ones | `rd:FFFF:FFFF` | every data bit 1; the sum 0x3FC: checksum 0xFC | 300,000 |
| M07-s800 | `rd:5A5A:A5A5/s800` | the shortest start signal | 225,000 |
| M08-s20000 | `rd:A5C3:3C5A/s20000` | the longest start signal | 990,000 |
| M09-short | `short:400 rd:0123:8456` | a start that is too short, then a valid one with the words still there | 250,000 |
| M10-two | `rd:0292:010D rd:02A3:8011 gap=100` | two reads in a row, the second 100 us after the first | 440,000 |
| M11-mix | `rd:00FF:FF00 short:50 short:400 rd:FF00:00FF rd:8001:7FFE gap=250` | three reads with short starts between them; carries between the bytes of the sum | 700,000 |
| M12-four | `rd:0001:0002 rd:0100:0200 rd:FFFE:0003 rd:8000:8000 gap=2000` | four reads (a full TX FIFO); checksums 0x03, 0x03, 0x00, 0x00 | 900,000 |
| M13-shorts | `short:400 short:400 rd:0123:8456/s800 gap=100` | two short starts in a row, then the shortest valid one: each start is measured alone | 250,000 |
| M14-s800 | `rd:5A5A:A5A5/s800 rd:A5C3:3C5A/s800 short:400 rd:0292:8065/s800 gap=100` | the shortest valid start as the first start, 100 us after an answer, and after a short start that came 100 us after an answer | 635,000 |
| M15-idle | `idle:7000 rd:0292:010D/s800 idle:7000 rd:03E7:8190/s800 short:400 idle:7000 rd:8001:7FFE/s800 gap=100` | 7 ms of idle line before the first start, after an answer and after a short start: nothing happens by itself, and the shortest valid start after it is answered | 1,460,000 |

| M16-short200 | `short:200 short:200 short:50 short:50 short:200 short:200 short:400 short:50 rd:0123:8456/s800 gap=100` | short starts of 200 and 50 us as the first start and after each other (six in a row, 900 us together: each is measured alone); 400 us after 200 us, 50 us after 400 us; the shortest valid start 300 us after a start of 50 us | 345,000 |
| M17-short50 | `short:50 short:400 short:200 rd:0292:010D/s800 gap=100` | 50 us as the first start, 200 us after 400 us, the shortest valid start after a start of 200 us | 245,000 |
| M18-idleshort | `idle:7000 short:400 rd:03E7:8190/s800 idle:7000 short:50 idle:7000 short:200 rd:8001:7FFE/s800 gap=100` | short starts of 400, 50 and 200 us after 7 ms of idle line: the threshold is the same after an idle line | 1,310,000 |
| M19-s1700 | `rd:0292:010D/s1700 rd:A5C3:3C5A/s6600 gap=100` | start lengths between the ends: 1,700 us as the first start, 6,600 us after an answer | 660,000 |
| M20-s3300 | `rd:5A5A:A5A5/s3300 rd:0292:8065/s1700 gap=100` | 3,300 us as the first start, 1,700 us after an answer | 535,000 |
| M21-s6600 | `rd:03E7:8190/s6600 rd:FF00:00FF/s3300 short:200 rd:00FF:FF00/s800 gap=100` | 6,600 us as the first start, 3,300 us after an answer; a start of 200 us after an answer | 965,000 |

M13 to M15 were added after the first blind round (§7), M16 to M21 after the second (§8). The mandatory list is
21 rows, about 11.1 million cycles.

### 3.9 Judge columns (`test/judges/td_d3/d3am_judge.py`)

| Column | Kind | What |
|---|---|---|
| `sig` | **third-party decode** | sigrok `am230x` on the resolved line, every annotation class, compared with **the same decoder's output on the reference wire**: the host's pulls as in the dump, and for each start that A2 says is answered the model's response, 40 bits and end pull, from the instant the chip's response began: each pull and each high with the chip's length where that is inside the bound of §3.3 for the model's bit, else the typical value. Where the chip sent no response there is no reference wire for that read and `sig` is red with `seq` |
| `seq` | spec-derived | per step: a response where A2 demands one and none where A3 forbids it; exactly 41 pulls after the response; the 40 bits equal the two fields and the checksum of A6; the peer finished its script |
| `tim` | spec-derived | Tgo, Trel, Treh, TLOW, TH0 or TH1 by the model's bit, Ten: every pull and every high of every answer |
| `drv` | spec-derived | A1 and A7 over the whole run (no pull outside an answer; none during a start signal); never driven high; the other pads quiet |
| `rx` | project rule | A8: one word per answered start, the checksum; nothing else; no TX word left at the end |
| `hyg`, `rc` | project rule, bench check | as §2.11 |

## 4 Fault model, coverage, random rows, silent stub, calibration, running

### 4.1 The fault model the lists are built for

A mandatory list must turn red every chip that differs from §2.4 / §3.4 in **one** of these ways (classes), on at
least one row and in a column that names the fault:
1. **a wrong bit**: any single bit the chip sends (acknowledge value, header, each data bit position, parity,
   each of the 40 sensor bits, the checksum's carries), and any single bit it receives wrongly (each bit position
   of a command, of N, of each address byte, of a write byte);
2. **a wrong edge time beyond a bound, in each direction**: each of T1, T0, PER, SYNC, Tgo, Trel, Treh, TLOW, TH0,
   TH1, Ten below its minimum and above its maximum (these are red on every row that has the element: the rows
   need not provoke them); and on the receiving side a decision threshold outside what the rows fix: D1/D0
   (between 925 and 1,200 ns), RST (above 2,500 and at most 8,500 ns), the start signal (above 400 and at most
   800 us);
3. **a missing or an extra element**: no synchronisation frame, two of them, no acknowledge, a byte too few or
   too many in a read, a bit too few or too many in a frame, a missing response, a 41st bit, no end pull;
4. **a wrong reaction to a bad input**: an acknowledge on a parity error (in each kind of frame); a frame taken
   in spite of its negative acknowledge; a response to a short start; activity in OFF or after a failed entry;
   no reset on a communication reset;
5. **a state carried wrongly from one exchange into the next**: parity, bit or byte counters not cleared; a
   pending read alive after a cancel, an arbitration or a reset; an answer to a cancelled `need` used later; the
   second sensor read repeating the first or its checksum starting from the old sum; a short start using up the
   measurement;
6. **what these protocols add**: pulling while the other side sends (§2.5 in every phase); arbitration ignored;
   the address counting (increment, wrap at 2^24) and N at 1 and 255; the host-computer side (a missing, extra or
   wrong RX word).
7. **something that happens by itself after a time** (r4): a pull, or a response, after an idle line of a length
   the rows before r4 did not have (the rows: 7 ms; OFF and ACTIVE; the three contexts of a start signal).

**How finely the classes are taken (r4, after the first blind round, §7).** A chip is rarely wrong in a rule
everywhere at once; a program has separate code for separate places. So a threshold, a detector or a watch of
classes 2, 4 and 6 is taken **at each place where it acts by itself**: each bit position of a command frame and of
a byte frame (the header, every data bit, the pb bit), the debug host's acknowledge of a data frame, both ends of
the arbitration window, each of the chip's own pulls after which it must look at the line again, each context of a
start signal (the first of a run, after an answer, after a start that was too short). Class 5 is taken **for each
way an exchange can end and each kind of step that can follow** (13 endings and 4 kinds of step for SWIM;
`COVERAGE.md` part 3). A receive threshold is put on the wire **at both ends of what the peer may send, at each of
those places** (925 and 1,200 ns; 2,500 and 8,500 ns; 400 and 800 us).

**Pair by pair (r5, after the second blind round, §8).** The places are also taken two at a time where the peer
chooses both: each end of its timing with each kind of exchange it can open at that moment, and each length of a
start signal with each thing that can come before it. Three at a time is outside the model (§5, §8.4).

Outside the model (§5): two faults that hide each other, faults that need an input the row grammar cannot
express, analogue behaviour, and anything UM0470 or the manual leaves open.

### 4.2 Coverage and random rows

- `test/judges/td_d3/d3enum.py` takes the points of the specification models (`d3swim_spec.POINTS`,
  `d3am_spec.POINTS`: every rule of §2.4 / §3.4 split into the places where it acts) crossed with a fixed
  dictionary of wrong behaviours (omitted, done twice, value inverted, below the minimum, above the maximum, too
  early, done although forbidden, state kept), builds for every applicable cell the reference device wrong in
  that one way, runs it offline over every mandatory row and prints the first row and column that is red, or
  "equivalent" (the wrong device's wire and RX equal the right one's on every legal row of the grammar's
  generators, with the search stated), "limit" (with the reason) or "uncovered". `d3cover.py` writes
  `COVERAGE.md` from it (part 1 the drive-permission tables, part 2 the cells, counted cell by cell). The offline
  tests fail when `COVERAGE.md` is stale or a cell is "uncovered" without a line saying why.
- r4: the points added after the first blind round are the rules split by place (§4.1); part 2 counts them apart
  and says for every wrong device whether a row of the lists as they were before the round (S01-S27, M01-M12)
  turns it red, or only a row added since ("(new row)"). Part 3 is structural, with no wrong device: for SWIM the
  table of every pair (how a step left the exchange: after the entry, an SRST, a write, a read, a cancel before
  the first byte or after a byte, an arbitration at the first or a later data frame, a reset on an idle line,
  with a read pending, inside a command frame, inside N or an address byte, inside a write byte; the next step:
  `srst`, `r`, `w`, `rst`) with the first row that has it; for AM2302 the table of the three contexts of a start
  signal with the rows that have a start of 400 us and of 800 us there and the longest idle line before a start.
  The offline tests fail when a pair that the grammar allows, or a context, has no mandatory row.
- r5: part 4 crosses dimensions pair by pair (§8): for SWIM every moment at which the debug host opens with
  what it opens with, and its longest wait inside a frame with the place where the chip waits; for AM2302 what
  came before a start signal with the length of the start. A cell has a wrong device (`d3enum.crossing`) and, for
  the two big tables, the first row that has the cell by its text. The offline tests fail when a cell that is not
  declared as not taken has no row, or its wrong device is red on none.
- `test/judges/td_d3/d3randrows.py --seed S --proto swim|am230x --n N`: a total function of the seed (SHA-256
  counter stream, no library random generator) that writes N list lines inside the grammars of §2.9 / §3.8 with
  `--want pass`; the expected outcome of each row is what `d3swim_spec` / `d3am_spec` derive from the line, as for
  the mandatory rows. The generator's own tests run the reference device on a sample (STATUS.txt: how many, which
  seed) and require every row green. Without `--gen` the lines for a seed are the lines of r3 (the forms added in
  r4 are not drawn). `--gen 2` is a second generator with its own stream that also draws the forms of r4 (`arb`
  up to 250, `/bF.J.NS` with J from 0, idle lines up to 7 ms, short starts in a row, the shortest start after
  every kind of step).

### 4.3 Silent stub, planted skip, calibration

- Silent stub `plans/stub-park.json` (one PARK word; no pad driven, nothing pushed): every functional row is red
  in `seq` (`lists/stub-swim.txt`, `lists/stub-am230x.txt`, `--want red:seq`). Every AM2302 row runs in full
  there. Of the SWIM rows, S01-gl, S16, S17, S18 and S34 run in full; with a chip that pulls nothing the other 36 are
  the same run as S01-gl to the last edge (the debug host gives up 1 ms after the same entry sequence, with the
  reason), so they are cut with `--budget 5000` (simulation time) and are red because the peer has not finished;
  the offline tests run every row in full against a chip that pulls nothing.
- Calibration of the checks (`test/judges/td_d3/cal/run_cal.py`, synthetic waves written from this file): every
  bound of §2.3 and §3.3 green at the bound and red one step beyond it, in each direction; the third-party
  decoder's content on the good wave, and a different content with one bit or one edge wrong.
- Calibration of the peers (bench step `hostcal`, on the rows of `lists/hostcal-*.txt`; every mandatory row runs
  the same way offline): the rows with the silent stub chip and the reference device
  (`d3swim_ref`, `d3am_ref`) pulling the pad from outside in the chip's place; the judge runs on the reference
  device's drive record and must pass; the peer's own output is decoded by the third-party decoder in the same
  run (the entry sequence and every host bit are the peer's).
- Planted skip: the gate step of the runner, as judge d2's.
- Running: `docs/plans/w11/judge-d3/bench/bm-d3.sh --name NAME --limit S --memory M --fetch-dir DIR --commit C --
  list:lists/swim.txt list:lists/am230x.txt gate` (the forms of judge d2's launcher; STATUS.txt has the measured
  memory and speed).

### 4.4 What the chip can and cannot do here (LIMITS.md §1-§2 and isa.md, with the numbers)

- No bound of §2.3 or §3.3 was found that the chip clearly cannot meet; the contract is written as the sources
  give it and is not softened anywhere. The tight places, for the firmware author and the write-up:
- SWIM, what the chip sends: T1 = 150 to 250 ns is 6 to 10 clock cycles, set by the program itself (a pull, a
  count of cycles, a release): the 25 ns grid gives five legal lengths and no jitter. PER is 105 to 115 cycles.
- SWIM, what the chip reads: a pad edge is seen 2 cycles later and an output can follow 3 to 5 cycles after an
  input edge (LIMITS L1); there is no edge latch (L2), so the chip must already wait for a fall when it comes.
  The shortest gap it gets: 200 ns (8 cycles) between the rise of a 0 and the next fall in row S22 (250 ns in the
  nominal rows), 300 ns (12 cycles) after its own synchronisation frame (S24). A low is classified against a
  threshold with a timeout wait (L7): one threshold between 925 and 1,200 ns (37 to 48 cycles) and one between
  2,500 and 8,500 ns. In row S23 the line rises 1,200 ns after its fall, at most 275 ns after that threshold.
  The rows of r4 add: the header of a repeated frame 250 ns (10 cycles) after the end of the chip's own negative
  acknowledge when that is 2,000 ns or longer and the debug host is the fastest (S30; the random rows of r3 could
  draw this already); a header of 1,200 ns that falls 300 ns after the chip's synchronisation frame (S30); the
  debug host's header anywhere up to 250 ns after the chip's own header fall, which is up to 100 ns after the
  release of a header of 150 ns (S28); a reset of 8,500 ns at any place of a frame, so the reset threshold is
  the same one everywhere (S31, S32).
- SWIM, per bit: no shift or register-register operation (L4): the parity is one exclusive-or with a constant per
  1 bit; N is a counter; the bits of a byte to send are tested one by one.
- SWIM, waiting for the answer to a `need`: a wait tests one condition (L3), so "a TX word or a fall of the line"
  is a polling loop of a few cycles; the low-time threshold has room for it.
- AM2302: every time is tens of microseconds (TH0 = 22 to 30 us is 880 to 1,200 cycles); 800 us is 32,000
  cycles: a timeout with a prescaler (L8). The checksum has no adder for two registers: it can be built bit by
  bit with immediates while the bits go out (L4).
- Program size (256 words per core, no subroutines: L5) is the open risk for SWIM; `cores` allows more than one.

## 5 Known limits (what the judge does not establish)

- **The memory is the host computer's** (§1.2). The chip is shown to be a SWIM module in front of a memory bus,
  not a microcontroller with a memory of its own; a read byte needs a round trip over the SPI link (the debug
  host waits 50 to 150 us per byte, which UM0470 allows and a real tool may not).
- **AM2302: the interval between two reads** is 2 s in the manual (AM L136-L137); the rows use 100 us to 2 ms.
  This is a limit of the evidence (simulation time), not a property shown of the chip; and the "measurement" is
  two words from the host computer.
- Waiting times of the peers (§2.7, §3.6) are the bench's. UM0470 gives no latest instant for a synchronisation
  frame, an acknowledge or a read byte; a chip slower than the bench's waiting time is red although no sentence of
  UM0470 forbids it, and a chip inside them is green however slow.
- The position of the acknowledge bit inside the bit grid is judged only by "after the pb bit's rise", by the
  third-party decoder's reading of both bits and by the bench's 200 us (§6 Q-D3-4).
- The band between the rows' values of a receive threshold is not judged: 925 to 1,200 ns (1 or 0), 2,500 to
  8,500 ns (0 or reset), 400 to 800 us (short or valid start), a start signal over 20 ms.
- The entry sequence is sent with exact nominal times only (UM0470 gives no tolerance); only two wrong sequences
  are tried. An entry sequence sent to an ACTIVE device, the SRST reset itself, reserved command codes, N = 0,
  a frame left unfinished without a reset, a 1 header where a 0 is due: not in the rows (UM0470 does not say what
  the device does).
- Analogue behaviour (rise and fall times tf and tr of UM T3, the 30 % and 70 % levels of AM P6, the 8 mA sink)
  is not modelled: the line is digital and the pull-up ideal.
- The third-party decoders: `swim` does not check parity and reads a bit by comparing its low with the rest of
  the bit (SRD swim L213-L218), so the rows keep `t1` < `per`/2 <= `t0`; it marks every low of 7.3 to 35.6 us as a
  synchronisation frame (L119-L124, L231), the debug host's first 16 us pulse and its resets included. `am230x`
  accepts wider times than Table 6 (SRD am L23-L31): the bounds are `tim`'s, not the decoder's.
- **Added in r4** (what the rows added after the first blind round still do not put on the wire):
  - W9's earliest begin is provoked by a row only for a repeated byte (S10, S30: 1,950 ns would be possible
    after a negative acknowledge of 1,200 ns) and for the header of a frame the debug host cancels; every other
    data frame waits for the answer to its `need` (50 to 150 us). The judge measures every data frame all the same.
  - A communication reset comes only where the debug host of §2.7 could begin or go on with a frame of its own:
    not in the place of its acknowledge of a data frame, and not while the chip sends a data frame. Inside a
    frame the resets are 8,500 and 16,000 ns long; 30,000 ns only on an idle line. With a read pending the reset
    is 8,500 or 16,000 ns (S15, S36).
  - The longest idle line of a row is 7 ms (SWIM: in OFF before the entry and in ACTIVE after an SRST; AM2302:
    before the first start, after an answer, after a short start). A program that does something by itself after
    a longer time is not seen; nor is one that does so only in another state (SWIM: after a failed entry the
    longest idle line is 2 ms).
  - AM2302: a start of 20 ms only as the first start of a row (M08); after an answer and after a short start the
    longest start is 1,000 us. After a short start the next start is at least 300 us away (§3.6): a sensor that
    does not look at the line for less than that after a short start is not seen.
  - The arbitration delay is put at 1, 100 and 250 ns; the debug host's header **before** the chip's (the chip's
    header within 250 ns after it) only where a cancel happens to meet the chip's header: the rows cannot set
    that instant, the judge follows what happened.
  - What a device does with a frame whose header is a 1 (a low under the 1/0 threshold where a header is due) is
    not specified and not judged; a header is taken as a fall.
- **Added in r5** (the crossings that are not taken, §8.4; the lists are built pair by pair and no further):
  - SWIM: the debug host's timing ends meet the kinds of exchange in two sets only: the short ends together
    (`lead=300 per=2200 t1=200 t0=1200`) and the long end (`per=3000 t1=150 t0=2500`). Another combination of ends
    at a cancel, an arbitration or a reset (a 1 of 925 ns with a cancel; a 0 of 1,200 ns at the default period;
    LEAD 300 ns with the long period) is in no row.
  - SWIM: a cell is one opening at one moment. What came before the moment and what follows the opening are not
    crossed with it (three dimensions); the pair table of `COVERAGE.md` part 3 has "what follows what" by itself, at
    the default timing.
  - SWIM: an opening comes at the earliest instant of its moment or at the default one (`per=2750`, `lead=1000`,
    the fixed instants of a cancel); no instant in between. A reset is 8,500 ns at the earliest instant and
    16,000 ns at every moment; 30,000 ns is not crossed with the moments. The arbitration delay is 1 and 250 ns
    with each header length and with the long period; 100 ns at the default timing only.
  - SWIM: the wait of 2,850 ns comes after a 1 at every bit position (in one row), and in a frame opened at
    every moment; not every position at every moment. `gap` and `idle` steps are crossed with nothing new.
  - SWIM: the value of the chip's acknowledge is judged in one direction only. W6 lets a device answer a right
    frame with a negative acknowledge ("not yet ready"), so a chip that refuses a frame it should take is red
    only when it refuses it more often than the debug host repeats it.
  - AM2302: the start lengths in the rows are 50, 200, 400 us (too short) and 800, 1,000, 1,700, 3,300, 6,600,
    20,000 us. A sensor wrong only for lengths in a band that holds none of them is not seen. 1,700, 3,300 and
    6,600 us come as the first start of a row and after an answer, not after an idle line or a short start (12
    cells); 20 ms only as the first start (5 cells).
  - AM2302: before a start the idle line is 7 ms or the shortest the peer has (100 us after an answer, 300 us
    after a short start), nothing between except the rows of r4. Not looking at the line after an event is put
    to the test by the shortest valid start at the earliest instant after each of: a start of 50, 200, 400 us,
    an answer. Three starts in a row are crossed only as the rows happen to have them.
- **The low time of a 0 (Q-D3-1, ruled by main 2026-12-23).** UM0470's two statements on it differ: the format
  at the 8 MHz SWIM clock gives 2,500 ns (UM L454, L375), Table 3 gives 1.6 to 2.4 us. This profile holds the chip
  to the table as written; a device that follows the format at 8 MHz exactly (2,500 ns) would be red here (`tim`).

## 6 Points put to main (each built in the reading "r1 uses"; nothing waits on them)

**Ruled by main, 2026-12-23 (on commit 935139eff): Q-D3-1 to Q-D3-8 are all accepted as r1 builds them, reading
(a) in each.** No rule, row or value of r1 changes with the rulings.

| # | Point | Readings | r1 uses |
|---|---|---|---|
| Q-D3-1 | UM0470 contradicts itself on the low time of a 0. The format (L454: 20 periods) at the SWIM clock of L375 (8 MHz) gives 2,500 ns; Table 3 gives 1.6 to 2.4 us (its heading names 10 MHz, and its values are 20 and 2 periods of 100 ns, +-20 % and +-25 %) | (a) Table 3 as written: 1,600 to 2,400 ns; 2,500 is red; (b) 1,600 to 2,500 ns | (a), as the dispatch says ("those bounds as written"); one constant (`d3swim_spec.T0_MAX`). The debug host of the rows sends the format's 2,500 ns, and the chip must read it (D0) |
| Q-D3-2 | The bit period and the synchronisation frame have no tolerance in UM0470 | (a) 22 and 128 periods of 125 ns, +-5 % (the HSI accuracy of the data sheet UM0470 points to); (b) exact, +-1 chip cycle; (c) not judged | (a) |
| Q-D3-3 | The parity bit of a frame the device sends: UM0470 gives the formula only for the debug host's frames (L504, L511) and says "parity bit sent after data" for the device's (L528) | (a) the same formula: the XOR of b7..b0, the header not included; (b) the header included | (a); the third-party decoder does not check parity, so nothing but this reading decides |
| Q-D3-4 | When the acknowledge bit begins | (a) after the rise of the pb bit, no later than the bench waits; (b) on the bit grid: 22 periods +-5 % after the fall of the pb bit | (a): UM0470 gives tib > 0 and no grid across the change of direction |
| Q-D3-5 | "At the same time" in the arbitration (L483-L484) has no number | (a) 250 ns (2 periods); (b) one period | (a) |
| Q-D3-6 | A start signal between 400 and 800 us: the manual gives the host's minimum (800 us) and not the sensor's threshold | (a) not judged between 400 and 800 us; (b) under 800 us always red when answered (a row at 790 us) | (a): a real sensor must have its threshold below 800 us to answer at 800 |
| Q-D3-7 | The decode-rule rows (S23: 925 and 1,200 ns) and the reset at 8,500 ns are outside what Table 3 lets a debug host send; they hold the chip to UM L455-L457 and L605 | (a) mandatory; (b) optional | (a): the dispatch asks for the bounds in both directions |
| Q-D3-8 | The AM2302 RX word (A8) is this profile's, not the manual's: it lets the host computer see that a measurement was used and which checksum went out | (a) keep; (b) drop | (a) |

## 7 Changed after the first blind round (r4, 2026-12-24)

The first blind round (2026-12-23, `DISPATCH-fix1.md`) reported one finding on the checks (F1) and nine wrong
programs that every mandatory row of r3 let through (SE1 to SE6, AE1 to AE3). This section says what changed and
why. **No rule W1-W13 or A1-A9, no bound of §2.3 or §3.3 and no FIFO word changed.** For a firmware the changes
are: the mandatory lists have 37 and 15 rows (r3: 27 and 12), and the judge applies W9's earliest begin to one
more pull (§7.1). The rows S01-S27, M01-M12 and the optional rows are unchanged, line for line.

### 7.1 F1: what is judged of a frame of the chip that the debug host cancels

**The rule.** When the debug host begins a frame (a cancel `/cK`, an arbitration `/aK`, a reset) while the chip
has a read pending, and the chip has begun or begins a data frame at that moment, the judge holds the chip's
header to all of this:
1. it falls no earlier than W9 lets a data frame begin: 2,612.5 ns after the fall of the acknowledge bit before it
   (the debug host's acknowledge of the byte before; before the first byte, the chip's own acknowledge of @L):
   `tim`. **New in r4.** r3 measured this only on a frame that ran to its end, so a chip that began its next
   frame too early was judged only when the debug host did not happen to cancel at that moment;
2. it is at most T1 long: `tim` (as r3);
3. it begins no later than 250 ns after the fall of the debug host's header: else `drv` (as r3);
4. nothing more of the frame follows: `drv` (as r3); the byte is not sent later: `seq` (as r3).
Nothing is stricter for a correct chip: a header that W9 allows as the begin of a data frame passes point 1, and
one that W9 forbids was already red whenever the debug host let the frame run.

Shown (offline tests `t_swim_cancelled_frame_is_held_to_the_earliest_begin`; red on the judge of r3 in
`raw/blind1-f1-red-judge.txt`): on the wire of the reference device in the form of row S11, with one pull of
200 ns added as the chip's header, the debug host cancelling 2,600 ns after its acknowledge: the header 2,500 ns
and 2,350 ns after that acknowledge: red in `tim` (r3: every column green); 2,625 ns and 2,700 ns after it (25 and
100 ns after the debug host's header): green; 275 ns after the debug host's header: red in `drv`; the same early
begin without a cancel (a repeated byte 2,500 ns after the negative acknowledge): red in `tim`; before the first
byte (`/c0`, the chip's own acknowledge): 2,600 ns red in `tim`, 2,650 ns green.

### 7.2 The nine wrong programs, and what the table of r3 lacked for each

| # | The wrong program | What the enumeration of r3 lacked | Point added (`COVERAGE.md` part 2) | First row that is red |
|---|---|---|---|---|
| SE1 | looks for the debug host's header until 225 ns after its own header fall | the arbitration point had "ignored" and "state kept", no cell for the extent of the window; the grammar refused `arb` over 100 although W11 says 250 | `arb-window` | S28 (`drv`) |
| SE2 | sees no communication reset in the place of a frame's pb bit | one reset detector for every place; breaks only after 4 bits of a write byte and 2 of a command | `rst-pos` (every place of a command and of a byte frame, three thresholds each), `rst-length` | S31, S32 |
| SE3 | reads the debug host's acknowledge with a threshold of 1,500 ns | one 1/0 threshold for every low; the only negative acknowledge of the debug host was 2,500 ns long | `hostack-decode`, `decode-pos` (every bit position) | S30 |
| SE4 | begins the repeated byte 750 ns after the **end** of the negative acknowledge | the early device measured from the fall, as W9 does; after a negative acknowledge of 2,500 ns the rise plus 750 ns is legal | `resend-start` | S30 (`tim`) |
| SE5 | handles a write right after a cancelled read as a read | "state kept" after a cancel was only the pending read; no row had a write after a cancel | `after-cancel0` ... `after-brk-wdata` (13 endings, each with the kinds of step that can follow) | S35 |
| SE6 | does not look at the line for 1.7 us after its synchronisation frame | the device of r3 lost the edge altogether (red at LEAD = 300 ns with any header); one that looks late and still finds a header of 2,500 ns low needs LEAD = 300 ns together with a short 0 | `ready-own` (after each of the chip's own pulls) | S30 |
| AE1 | counts two short starts of 400 us as one of 800 us | "state kept" after a short start was only the TX words; no row had two short starts whose sum reaches the threshold | `short-sum` | M13 |
| AE2 | does not look at the line for 350 us after its end pull | as SE6: the device of r3 lost the edge; the start 100 us after an answer was 1,000 us long, so 750 us of it were still seen | `ready-ctx`, `start-ctx` | M14 |
| AE3 | falls into a response after 3.2 ms of idle line | no point for an idle line by its length; the longest in a row was 2 ms | `idle-long` | M15 |

The common cause: the points of r3 were the rules, each as one place, with one wrong device per cell that was
wrong everywhere at once; a cell counted as covered when that coarse device was red. The nine programs are each
wrong at one place of a rule. §4.1 now says how finely the classes are taken, and the models hold the places.

### 7.3 The siblings looked for, and what they showed

Looked for, beyond the nine: every bit position of a command and of a byte frame for the 1/0 threshold (at 925
and at 1,200 ns) and for a reset (not seen there; threshold above 8,500; threshold under 2,500); reset lengths a
counter could wrap at; every own pull of the chip after which it must look again (the two synchronisation frames,
acknowledge, negative acknowledge, data frame); both ends of the arbitration window and a chip that sees the
debug host's header only as a fall; every ending of an exchange crossed with every kind of next step (the command
taken for the kind before, a reset not seen, bits or the state of a broken frame kept, the read or its `need`
kept); idle lines of 3.3 and 6.6 ms in OFF and ACTIVE; on the sensor the start threshold, the idle line and the
blind time in each of the three contexts, and short starts that add up.

Counts (`COVERAGE.md`, written by `d3cover.py`): SWIM 21 new points, 168 new cells of the cross product, 134 new
wrong devices; **72 of them were red on no row of S01-S27**. AM2302 5 new points, 40 new cells, 16 new wrong
devices; **12 of them were red on no row of M01-M12**. With the rows added, all 259 and 92 wrong devices are red on
a mandatory row; equivalent 0; uncovered 0; limits 5 and 3 (§5). Of the 52 pairs (ending, next step) 2 are outside
the grammar and 29 of the other 50 had no row in r3; now each has one. On the sensor r3 had a start of 800 us only
as the first start of a row, and no short start of 400 us after an answer. Every wrong device of the table of r3
is still red on a row of r3.

Rows added: S28-arb250, S29-arb1 (SE1); S30-nak1200 (SE3, SE4, SE6, the 1/0 threshold at every bit position, the
frame repeated 250 ns after the chip's own negative acknowledge); S31-brkcmd, S32-brkbyte, S33-brk16 (SE2: resets
of 8,500 ns at every place of a command and of a byte frame, and so the threshold of 8,500 ns away from a
header; 16,000 and 30,000 ns); S34-idle; S35-pairs1, S36-pairs2, S37-pairs3 (SE5 and the pair table); M13-shorts
(AE1); M14-s800 (AE2); M15-idle (AE3). The tester's rows of the round are kept as inputs of the offline tests
(`t_blind1_*`), each red on its wrong device and green on the right one.

### 7.4 Grammar, peer and generator

- `arb=NS`: 1 to 250 (r3: 1 to 100). Source of the bound: W11, the window of 250 ns (§6 Q-D3-5, ruled).
- `/bF.J.NS`: a break with a reset of NS (8,500 to 30,000); `/bF.J` as before is 16,000 ns. J = 0 for F >= 1: the
  reset in the place of the header of byte frame F. The peer sends them as §2.7 says. Nothing else in the grammar
  changed; no line that was legal in r3 is illegal or has another meaning in r4.
- `d3randrows.py`: the stream for a seed is unchanged (the first generator draws none of the new forms, and the
  grammar refuses no line it accepted and accepts none of its lines that it refused). The 36 lines drawn on
  2026-12-23 (`docs/plans/w11/randrows/d3/lists/`): all still legal, the same steps and switches after parsing,
  the same wire of the reference device and the same verdict (`raw/blind1-compare.txt`). `--gen 2` is new and
  optional: a second generator, with its own stream, that also draws the new forms.

### 7.5 Forms the integration reads

Unchanged: `run`, `row`, `info.s_r`, `info.end_cycle`, `info.fixed.end_after`, the result file names, the line
kinds of the runner and of the gate, the columns and their order, the plan format, the list line format. Added
(nothing removed or renamed): the row grammar forms of §7.4, the option `--gen 2` of `d3randrows.py`, 10 list
lines in each of `lists/swim.txt` and `lists/stub-swim.txt`, 3 in each of `lists/am230x.txt` and
`lists/stub-am230x.txt`, 2 in `lists/hostcal-swim.txt`. The calibration's counts grow with them (`thresholds`,
`rows`); its line forms do not change.

## 8 Changed after the second blind round (r5, 2026-12-24)

The second blind round (2026-12-24, `DISPATCH-fix2.md`) ran 61 cases on the RTL. On the checks it reported no
finding and no false red. On the lists, nine of its 23 real wrong programs passed every mandatory row of r4
(sv01, sv03, sv05, sv06, av01, av02, av03, av04, av08). This section says what changed and why. **No rule W1-W13
or A1-A9, no bound of §2.3 or §3.3, no FIFO word, no form of the row grammar and no check of the judge changed;
the peers, the bench and the generator of random rows are the files of r4.** For a firmware the change is: the
mandatory lists have 41 and 21 rows (r4: 37 and 15). The rows S01-S37 and M01-M15 are unchanged, line for line
(an offline test holds their hash).

### 8.1 The nine wrong programs, and where two dimensions meet in each

| # | The wrong program | The two dimensions (what the lists of r4 lacked) | Cell (`COVERAGE.md` part 4) | First row that is red |
|---|---|---|---|---|
| sv01 | looks for the debug host's header once, 1.7 us after its own | an arbitration x the shortest 0: every arbitration row had a header of 2,500 ns, still low at that instant | `arb1` and `arb250` x `h1200` | S38; S39 |
| sv03 | drops a frame when the next bit begins more than about 2.7 us after a rise | the longest period x any frame: no row had `per` over 2,750 although the grammar takes 3,000 | the column `slow`; table 2 | S40 |
| sv05 | does not look at the line for 3.75 us after the debug host's acknowledge of a data byte (the reference device of this kind: 3.85 us after its fall, so that a header of 1,200 ns that falls 2.6 us after it is over) | a cancel after a byte x the shortest 0, and x a reset at the threshold: the cancels of r4 were a header of 2,500 ns or a reset of 16,000 ns | `cancelK` x `h1200`, `cancelK` x `r8500` | S38 |
| sv06 | does not look for 0.9 us after its synchronisation frame | LEAD = 300 ns x a reset at the threshold: with `lead=300` a header followed, never a reset of 8,500 ns | `entry-sync` and `reset-sync` x `r8500` | S38 |
| av01 | start threshold of 300 us after 3.2 ms of idle line | a long idle line x a short start: the idle lines of r4 came before valid starts | an idle line x 400 us | M18 |
| av02 | a start of 3.0 to 3.6 ms is not answered | a length between the ends: the starts of r4 were 800, 1,000 and 20,000 us | the first start x 3,300 us; an answer x 3,300 us | M20; M21 |
| av03 | a start of 150 to 250 us is answered | a length between the ends: the short starts of r4 were 50 and 400 us | every cell of the column 200 us | M16 |
| av04 | short starts under 300 us add up | a short start of 200 us x the same before it (AE1's kind, with lengths r4 did not have) | 200 us after 200 us | M16 |
| av08 | does not look for 550 us after a start under 100 us | a start of 50 us x a valid start after it: after the only start of 50 us of r4 came another short one | a start of 50 us x 800 us | M16 |

The common cause, in the tester's reading and in main's: after the first round the places of a rule were taken
one dimension at a time. Each timing end of the peer had a row and each kind of exchange had a row, but the ends
met only plain writes and reads; on the sensor the lengths were the ends only, and nothing but a valid start
followed an idle line. The offline tests `t_blind2_*` hold, for each of the nine, a reference device wrong in
that way: green on every row of r4, red on the tester's row (kept as an input) and red on the row named above.

### 8.2 SWIM: the crossing

**Table 1: the moment at which the debug host opens x what it opens with.** Ten moments: after the
synchronisation frame of the entry; after the one that answers a reset; after the chip's acknowledge that ends
a command; after its acknowledge inside a command; after its negative acknowledge; after the debug host's
acknowledge of a read's last byte; with a read pending before its first byte; with a read pending after a byte;
at the chip's own header of a data frame with `arb=1`; the same with `arb=250`. Five openings: a header of 1,200
ns at the earliest instant of that moment (`lead=300`, `per=2200`, the fixed instants of a cancel and of an
arbitration); a header of 2,500 ns; a frame at `per=3000 t1=150` with a 1 before its last bit; a reset of 8,500
ns at the earliest instant; a reset of 16,000 ns. In the words of the dispatch: the peer's timing ends are the
columns (t0 short and long, per long, the reset at the threshold and at 16,000 ns) and the earliest instants
(per short, lead short, arb at both ends); the kinds of exchange are the moments (a plain frame after a
synchronisation frame, an acknowledge or a read; an arbitration; a cancel before the first byte and after a
byte, which is a header or a reset by the column).

**Table 2: the longest wait inside a frame x the place where the chip waits.** At `per=3000 t1=150` the next fall
comes 2,850 ns after the rise of a 1: before b0 and before pb of a command, before each of b6 to b0 and pb of a
byte, and before the debug host's acknowledge of a data frame whose pb is 1 (11 places; after a 0 the wait is
short).

Every cell has one wrong reference device (the knobs `blind`, `th_m`, `max_m`, `gap_max_m`, `gap_max_pos`,
`arb_sample` of `d3swim_ref`, with a legal reset threshold of 8,000 ns where the cell is a reset of 8,500 ns);
table 1 also has, for every cell, the first row that has it by its text (`d3enum.swim_openings`).

Counts (`COVERAGE.md` part 4, written by `d3cover.py`): 61 cells (50 and 11); 6 of table 1 are outside the
grammar (a reset after a negative acknowledge, a reset in an arbitration); 55 cells, 55 wrong devices. **32 of
the 55 were uncovered before any new row** (21 of table 1: the column `slow` at all ten moments, the reset of
8,500 ns at six, the header of 1,200 ns at the two cancels and the two arbitration delays, the reset of 16,000
ns after a read; and all 11 of table 2). Rows added: S38-fast1 and S39-fast250 (the short ends), S40-slow250 and
S41-slow1 (the long end). All 32 are taken; no cell is declared as not taken; none is left uncovered. One of the
32 (a reset of 16,000 ns right after a read's last acknowledge) had its wrong device red on a row of r4 (S33, by
a reset of 30,000 ns there) and no row by its text.

### 8.3 AM2302: the crossing

**What came before a start signal x the length of the start.** Six things before: the start of the run (the
reset), an idle line of 7 ms, a short start of 50 us, of 200 us, of 400 us, the end of an answer. Eight lengths:
50, 200, 400 us (too short: below, between and at the ends r4 had), 800 us (the shortest valid), 1,700, 3,300,
6,600 us (between the ends) and 20,000 us. The wrong device of a cell answers a short start of that length
there, or does not answer a valid one of that length there (`ans_bef`, `no_bef` of `d3am_ref`). **The blind time
after each event** is a second device in the cells "800 us after a start of 50, 200, 400 us" and "800 us after
an answer": not looking for 350 us after a short start (150 us after an answer) with a legal start threshold of
780 us, so that the shortest valid start at the earliest instant is cut to 750 us. A third device in the cell
"200 us after 200 us": the lows of short starts under 300 us add up.

Counts: 48 cells, 53 wrong devices. **38 of the 48 were uncovered before any new row.** Rows added: M16-short200,
M17-short50, M18-idleshort, M19-s1700, M20-s3300, M21-s6600. 21 cells are taken; **17 are declared as not taken**
(§8.4); none is left uncovered.

### 8.4 The crossings that are not taken

These lines are the lists' stated limit (also §5, "added in r5").

1. **A third dimension, anywhere.** A cell is two things that meet. What came before the moment, what follows
   the opening, a second timing end at the same place, the position of the long wait in a frame opened at a
   particular moment: not crossed. Reason: the tables multiply (table 1 with the 13 endings of the pair table and
   the four kinds of next step alone is 2,600 cells) and the SWIM list is 14.7 million cycles as it is.
2. **Timing ends with each other.** The short ends come together in one set and the long end in another (§5).
   Reason: the grammar ties them (`t1` < `per`/2 <= `t0`: a 0 of 1,200 ns needs a period of at most 2,400 ns), and
   each further set is a further copy of S38 or S40.
3. **Instants between the earliest and the default; reset lengths other than 8,500 and 16,000 ns at a moment;
   arbitration delays other than 1 and 250 ns at the ends.** Reason: one sample per end; the bands between are
   the limit r1 already states for thresholds.
4. **AM2302, 17 cells**: a start of 1,700, 3,300 or 6,600 us after an idle line or after a short start of each
   length (12), and a start of 20 ms after anything but the start of the run (5). Reason: each cell costs a read
   and its start (0.25 to 1.0 million cycles); the AM2302 list grew from 7.1 to 11.1 million cycles with the 21
   cells that are taken.
5. **AM2302, lengths between the samples** (a band that holds none of 50, 200, 400, 800, 1,000, 1,700, 3,300,
   6,600, 20,000 us) **and idle lines between 300 us and 7 ms** before a start.
6. **The acknowledge's value in the refusing direction** (W6, §5): out of this tier.

### 8.5 The lists stay runnable

Reference durations (`d3swim_synth`, `d3am_synth`; the sum of the rows' D): SWIM 41 rows, 14,721,249 cycles (r4:
13,471,659; the four new rows 1,249,590, +9 %). AM2302 21 rows, 11,113,861 cycles (r4: 7,054,095; the six new
rows 4,059,766, +58 %). At the speed main measured on the lists of r4 (about 126 min for the SWIM list, 3,216 s
for the AM2302 list) that is about 138 min and about 85 min.

### 8.6 Forms the integration reads; the random rows

Unchanged: everything §7.5 names, and the row grammar. Added (nothing removed or renamed): 4 list lines in each of
`lists/swim.txt` and `lists/stub-swim.txt` (the four cut with `--budget 5000` as §4.3 says), 6 in each of
`lists/am230x.txt` and `lists/stub-am230x.txt`, 2 in `lists/hostcal-swim.txt`, 1 in `lists/hostcal-am230x.txt`.
The judges, `d3util`, the peers, the parsers of the row grammar, the runner, the bench and `d3randrows.py` are
byte for byte the files of r4 (commit 70d803e2d); the files that changed are the lists, the reference devices
(new knobs, used by wrong devices only), `d3enum.py`, `d3cover.py`, `COVERAGE.md` and the offline tests. So the
two runs of the 36 lines drawn on 2026-12-23 stand as they are.

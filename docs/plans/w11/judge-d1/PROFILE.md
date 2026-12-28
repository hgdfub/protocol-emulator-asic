# Tier-D EM4305 reader and T55xx reader profile r5 (W11-JUDGE-D1, 2026-12-22; r4 and r5 2026-12-23)

This file is the interface between the judge side and the firmware side for two tier-D protocols (tier-D plan
`docs/plans/w11/tierd/PLAN.md`, owner ruling W9-Q40 (a); census rows `em4305` and `t55xx` of
`docs/plans/w11/tierd/CENSUS.tsv` at commit d4e742c99): what the chip must do on the pin and what the host hands it.
It does not fix how (program, configuration; the FIFO word formats are declared by the plan inside the limits of
§1.6). The judge, the monitor and the bench are written blind to the firmware (`test/judges/td_d1/`,
`docs/plans/w11/judge-d1/bench/`). Points put to main are §9; each is built in the reading recommended there and
marked where it is used.



**Changes r4 -> r5 (list repair 2, 2026-12-23; written AFTER firmware had run on r4 and after the second blind
round, `docs/plans/w11/blind-d1r2/`). The last change these lists get: later escapes are published, not repaired.**
No rule, bound, format, plan name, judge column or bench file changes (the judge's code and the bench are the bytes
of FINAL d2dcf4f71), and no row that existed changes: the 32 and 28 rows keep their names, lines and places.
- **Rows.** 2 more EM4305 rows (E33, E34) and 4 more T55xx rows (T29 to T32), behind the old ones (§2.6, §3.6). E33
  and T29 are the rows the blind tester ran on two real one-line program variants that passed every mandatory row (a
  first field stop / start gap with its own constant for one command kind); the others give the edge-timing plans
  and `t55f100` the command kinds and places in a run they lacked. **A firmware that passed the r4 lists has not
  passed these rows until it has run them.**
- **The table set right** (§6, `COVERAGE.md`): the first field stop / start gap is a place per command kind and per
  place in the run, and their joint product is counted cell by cell (reduction R6); the power-up constant is printed
  as not showable on this bench (§5) and counted apart from red; a chip that is late is judged with the decoder's
  end of a command, so "equivalent" holds for `sig` too (reduction R7).
- §5: four more known limits (the power-up constant; parity supplied in two pieces; a carrier a few tens of ppm
  off; a chip beyond the bench's patience). §6: the random-row generator has a second draw (`--draw 2`, the default).

**Changes r3 -> r4 (fix 1, 2026-12-23; written AFTER firmware had run on r3: the first FINAL of this package is
commit ddd0f5dd0, and a blind tester's rows ran on the frozen firmware).** No rule, bound, format, plan name or judge
column changes, and no row that existed changes: the 19 rows of each list keep their names, lines and places, and a
run that was judged at r3 gets the same verdict and the same failing columns. What is new:
- **Rows.** 13 more EM4305 rows (E20 to E32) and 9 more T55xx rows (T20 to T28), behind the old ones (§2.6, §3.6):
  the old lists never put several classes of the pause rule on the air (the blind round's finding F1): no pause at
  100 kHz, at 149.25 kHz only Login's (EM4305) and none (T55xx), none behind a Disable, a protected write, an AOR or
  a Read Word that ends in a 0. The new rows come from a table of every place where the specification model divides
  the inputs (§6, `COVERAGE.md`, written by a script the offline tests run), not from the five reported parts. They
  use the plan names r3 already has; a firmware written from r3 needs no new plan file. **A firmware that passed
  the r3 lists has not passed these rows until it has run them.**
- **C1's 25 ns (the tester's question Q1): decided from the sources, no change** (§1.4): it is the tolerance of
  column `car` and relaxes no other bound.
- The label `par=`: a `src: raw` plan whose pushed words carry a bit that follows a parity bit is labelled
  `par=chip?` (§2.4). No column reads the label.
- §4: cost of the longer lists; §5: the fault model the lists are built for and more known limits; §6: the
  coverage table with its reductions and uncovered points, and the generator of random held-out rows.

Changes r2 -> r3 (nothing a firmware written from r2 has to undo; rows, numbers and formats are unchanged): the bench
ends a run that has no field when the first command's words are due (§1.5; such a run was red before as well); the
measured cost of the lists, the short `core-*` subsets and the bench subsets of the monitor calibration (§4); main's
rulings on Q-D1-1 to Q-D1-7 recorded, and Q-D1-8 (the cost of a full pass) added and ruled (a) (§9).

Changes r1 -> r2 (nothing a firmware written from r1 has to undo): a command may take up to 80 TX FIFO words (r1: 8),
and words the FIFO has not taken are offered again every 8 periods (§1.5, §1.6); said outright that the field stays
on to the end of the dump (§1.4); the judge's side: `coilfreq` of the 149.25-kHz rows is 149253 (§2.5), the T55xx
decoder's text order at a pause of exactly 65 periods (§3.5), the names of the reference reader's faults (§4), two
more known limits (§5).

Sources (first-hand; URLs and sha256 in `raw/sources.txt`; `EM Lnnn`, `ATA Lnnn` = line nnn of the data sheet's text,
quoted in `raw/em4305-excerpt.txt` and `raw/ata5577c-excerpt.txt`; `SRD em Lnnn`, `SRD t55 Lnnn` = file line of the
decoder source in `raw/sigrok-em4305-t55xx-0.5.3.txt`):
- EM Microelectronic EM4205/EM4305 data sheet 4205-4305-DS-01, Version 6.0 (sha256 5224315...5db3).
- Microchip ATA5577C data sheet DS70005357B (sha256 46faf19...7b72).
- Third-party decoders: libsigrokdecode 0.5.3 `em4305` and `t55xx` (the deb pinned in `env/judge/Dockerfile`, sha256
  b8d9d06...26fa). `raw/decoder-probe.txt`: what signal and which options they need (a local run of their `pd.py`).

## 1 Common to both protocols

### 1.1 Bench and conventions

- Clock 40 MHz (25 ns); the bench runs core 0 only, host link and plan loading as the G-C bench (`gcrtl.Run.load`,
  unchanged), host model the good A.2.4 host of seed `gcplan.GC_SEED`.
- Times: ns at the pads, from edge 0 (the rising clock edge at which the reset synchronizer releases; adapter.py).
  "Peer time 0" = the host's START + 2,000 cycles (50 µs).
- Pads not named in §1.2 stay quiet: `uo_out[0-3,5,6]` = 0 and every `uio_oe` = 0 from edge 0 to the end (judge column
  `drv`). `ui_in[4]` (LISTEN) and the unused `ui_in` bits are held 0.
- Hygiene (column `hyg`): FLAGS ILL = 0 and OVERRUN = 0, CHIP_STAT OP_REJ = 0, HIF_ERR = 0, no pad-monitor error.
- The host never reads the chip to decide what to send: pushes are timed actions (§1.5).
- Evidence label (tier D, TD-5): "written after the freeze; taken in public-beacon order from the third-party decoder
  list". Third-party decode: sigrok `em4305` and `t55xx` (column `sig`); everything else is spec-derived and named so.
- A tolerance of 1 ns applies to every measured time (the dump has ps resolution).

### 1.2 The one line: COIL, the gated carrier

| Line | Pad | Drive | Bench |
|---|---|---|---|
| COIL: the field on/off signal at the logic side of the reader's RF front end, as its coil-drive signal | `uo_out[4]` | push-pull | read by the monitor and the judge only; nothing drives the chip |

**COIL carries the carrier itself, gated**: while the field is on, a square wave of the row's RF period T (high
T/2, then low T/2; a period starts with its rising edge); while the field is off (a field stop, a gap), low. It is
not the bare envelope. Reason: both decoders are edge-driven and compare every interval between two edges of their
one channel with the gap threshold (SRD em L343-L351, SRD t55 L277-L287); on an envelope each field-on time is itself
taken as a gap and no bit is ever decoded, on a gated carrier the only long intervals are the stops
(`raw/decoder-probe.txt`: zero bits on the envelope, all bits on the gated carrier). The census row's "1 line" stands;
its cell "field on/off envelope" names the same signal less exactly (§9 Q-D1-1). Polarity: the decoders do not care;
this contract fixes low = field off.

RF period T = `--per` clock cycles × 25 ns: **320 cycles = 8,000 ns (125 kHz, nominal)**; limit rows 400 cycles =
10,000 ns (100 kHz, the low end of both tags' range) and 268 cycles = 6,700 ns (149.25 kHz; the top, 150 kHz, is
266.67 cycles, not a whole number of half periods of a 25-ns clock: the row takes the nearest even count inside the
range). Sources: EM L85, ATA L2085 (100 / 125 / 150 kHz); TC-3.

### 1.3 How the judge measures (the monitor, `test/judges/td_d1/d1mon.py`)

On COIL, with the row's T: every high time H and every low time L between two edges.
- A low with L > T is a **field stop** (a gap). Its length is **S = L − T/2**, in RF periods s = S / T (the low half
  of the last carrier period is not part of the stop).
- The highs and lows between two stops form a **burst**. Its **field-on time is D = (first rise to last fall) + T/2**,
  in RF periods d = D / T. A burst of M whole carrier periods has d = M; a stop of N missing periods has s = N.
- "Periods" below always means RF periods of the row's T, as measured this way. They are real numbers; a chip that
  gates the carrier at period boundaries gives whole numbers.

### 1.4 The carrier (column `car`)

| # | Rule | Bound | Source |
|---|---|---|---|
| C1 | every high time, and every low time that is not a stop, is T/2 | ± 25 ns (one clock cycle): a low between T/2 + 25 ns and T is a fault, not a short stop | "fCOIL = 125 kHz square wave" (EM L94, L122); the tolerance is a project choice (whole carrier periods, one cycle of NCO jitter) |
| C2 | every rise-to-rise time inside a burst lies in the tags' frequency range | 6,666.7 to 10,000 ns (150 to 100 kHz) | EM L85; ATA L2085 |
| C3 | COIL is low from edge 0 until the chip turns the field on; it does so once, by itself, after START, without waiting for a word | the first rise lies after START and before the first command's push (peer time 0 + PU + 40 periods, §1.5) | a tag is powered by the field (EM L22-L24); §1.5 |

Once on, the field is never off except in the stops and gaps of the row's commands, and it stays on behind the last
command: through `end_after` and the final reads, to the end of the dump (column `seq`: a stop that belongs to no
command; the field off at the end).

**C1's 25 ns relaxes no other bound (r4; the blind round's Q1, decided from the sources).** The data sheets give the
carrier as a frequency range only (EM L85, ATA L2085: 100 / 125 / 150 kHz; "fCOIL1 = 125 kHz square wave", EM L94,
L122, is a test condition) and no tolerance of a single edge or half period anywhere. Their timing bounds are counts
of field clocks: "14 RF periods ... up to 23" (EM L522-L523), "a first field stop of 55 RF clocks" (EM L535-L538),
gaps and data pulses in TC = 1/fC (ATA L951-L954, L1058-L1075), "wrong number of field clocks between two gaps" (ATA
L1380); the EM4305 detects a stop by a timeout behind the last clock it extracted (tMONO 20 to 60 µs, EM L126,
L150-L155). So the allowance of C1 is not something the sources give: it is this project's tolerance for column
`car` alone (one clock cycle of the chip), and the measured times of §1.3 are judged against every other bound as
they are, with 1 ns. Two consequences, both intended and both pinned by an offline test:
- a chip whose every high is 25 ns long (period kept) is green in `car`, and each stop then measures 25 ns short:
  on a row that sits exactly on a lower bound (first field stop 55, stop 14, T55xx gaps of 8) it is red in `tim`
  (55 periods less 25 ns). A chip that gates whole carrier periods measures whole numbers; one that stretches a half
  period next to a stop has made the stop shorter by that much;
- C2 is judged per period: one half period of 5,025 ns at 100 kHz is inside C1 and makes a period of 10,025 ns,
  below 100 kHz: red in `car`. At the ends of the range there is no room for jitter (§9 Q-D1-6 chose 149.25 kHz for
  that reason).
The judge measures time where the data sheets count clocks; with a carrier inside C1 and C2 the two differ by at most
25 ns per stop, on the strict side (§5).

### 1.5 A row's time line (the bench)

All in periods of the row's T. PU = the tag's power-up time (EM4305 §2.3, T55xx §3.3); L(k) = the length of command
k as the row's timing gives it; pause(k) = the pause the reader must leave after command k (§2.3 E6, §3.3 T6).
- The first command's TX FIFO words are pushed at peer time 0 + (PU + 40) periods. A chip that turns the field on
  within 40 periods of peer time 0 and starts the command when its words arrive has left the power-up time.
- **A run without field is ended there.** If the bench monitor has seen no rise of COIL when the first command's
  words are due, nothing is pushed and the run goes straight to `end_after` and the final reads; the row is red
  (column `seq`; C3 of §1.4 is broken in any case). This only saves simulation time: a row is 0.3 to 1.8 million
  clock cycles long (§4).
- A later command is pushed either **queued** (row option `q`: in the host frames right behind the previous command's
  words; the chip must hold it back until the pause is over: the pause is then the chip's own work) or **spaced** (no
  `q`): at the previous command's planned end + pause + 150 periods.
- Planned start of command k = (the later of its push and the planned end of command k−1 plus its pause) + 100
  periods; planned end = planned start + L(k). **The 100 periods are the bench's patience per command, not a
  specification bound**: a chip that starts each command within 100 periods of the moment it may start finishes
  inside the run; starting earlier is fine (lower bounds are judged on the pad, §2.3, §3.3).
- The run ends at the last command's planned end + TAIL periods (EM4305 340, T55xx 100: the decoders close a command
  only after 300 and 64 periods of field, SRD em L92, L352-L357, SRD t55 L96, L288-L293), then `end_after` cycles
  (plan, default 4,000), then the final reads. A command not complete by then is missing (column `seq`).
- A command's words (at most 80, §1.6) are offered in host XFER frames of up to 8 words; the words the TX FIFO
  (depth 8) has not taken are offered again every 8 periods, until every word is in, 4,000 periods have passed or
  the run is over (then the rest is dropped and reported in `seq`). A queued command's words follow as soon as its
  predecessor's are in. This is flow control of the host link, not protocol content.

### 1.6 Host interface: the plan and `tx_format`

**The chip has no reply path** (the census row is one line, the reader's own; §5): the host reads nothing during a
run, and the RX FIFO must stay empty (column `rx`: any popped word is a finding).

The plan does not carry the commands. The **bench** builds each command's TX FIFO words from the row through the
plan's `tx_format`, which can only place fields in words:

```json
"tx_format": {"head": [WORD, ...], "data": {"src": "wire", "per_word": 16, "word": WORD}, "tail": [WORD, ...]}
```

- A command's words, in push order: the `head` words; then one `data.word` per chunk of `per_word` (1 to 16) bits of
  the command's bit string, chunk j = bits j × per_word and following (none when `data` is null); then the `tail`
  words. At most 80 words per command.
- `src`: `"wire"` = the command's bits exactly as they go on the air, first bit first (§2.2, §3.2). EM4305 only:
  `"raw"` = the command code, address and data bits **without** the leading 0, the parity bits, the two reserved
  zeros, the column parity and the final 0 (§2.4): the chip then makes those itself.
- WORD = a list of PARTs; the word is the bitwise OR of its parts, 16 bits.
- PART = `{"c": CONST}` or `{"f": FIELD, "w": W, "shl": S, "mul": M, "add": A, "rev": 0|1, "inv": 0|1}` (mul 1, add 0,
  rev 0, inv 0, shl 0 when left out; 1 <= W, W + S <= 16): value = (FIELD × M + A) mod 2^W, bit-reversed within W
  bits when rev = 1, complemented within W bits when inv = 1, shifted left by S.
- FIELD, in every word: `n` (number of bits of the `src` string), `nw` (number of data words), `per` (clock cycles
  per RF period), `pause` (the pause after this command, periods), and the row's timing values in periods: EM4305
  `ffs`, `on0`, `stop`, `one` (always 32); T55xx `sgap`, `wgap`, `d0`, `d1`. EM4305 also `cc` (the 3-bit command code,
  cc0 = most significant), `has_addr`, `has_data` (0 or 1), `addr` (0-15).
- FIELD, in `data.word` only: `d` (the chunk as a `per_word`-bit number, its first bit on the air = the most
  significant; a short last chunk is padded with zeros behind its last bit), `cnt` (bits in this chunk), `k` (chunk
  index from 0), `last` (1 in the last chunk), `left` (bits of the string behind this chunk).

The plan (JSON; `fw/em4305/plans/NAME.json`, `fw/t55xx/plans/NAME.json`; a name with a `/` is a repository path) is
the schema of the tier-C plans plus `tx_format`:

```json
{"plan": "NAME", "clk": 25, "words": [16-bit program words of core 0],
 "cfg_bursts": [[ADDR, [values]], ...], "chip_cfg": [[ADDR, [values]], ...], "regs": [[INDEX, VALUE], ...],
 "prefill": [TX FIFO words pushed before START],
 "actions": [{"at": CYCLES, "op": "push", "words": [...]}, {"at": CYCLES, "op": "pop", "n": N}],
 "end_after": 4000, "final_reads": [RA, ...], "tx_format": {...}}
```

`at` counts cycles from the host's START. `prefill` and `actions` may push words that do not depend on the row. The
lists name one plan per timing variant (§2.6, §3.6); a firmware that takes its timing from the fields may ship the
same file under each name, a firmware with timing constants ships variants that differ only in them.

**What the host may precompute, what the chip must do itself** (both protocols):

| | Host (bench, from the row) | Chip |
|---|---|---|
| Carrier | - | all of it: frequency, duty, gating at the stops |
| Timing | may hand over the numbers of §2.3 / §3.3 as fields (periods) and the clock cycles per period | every count of RF periods: first field stop / start gap, every stop and gap, every bit's field-on time, the field kept on between commands |
| Pause after a command | hands over its length (field `pause`); for a spaced command it also waits itself | holds a queued command back for the pause (rows with `q`) |
| Bit string | the command's bits in order (`src: wire`) | serialising them: which bit is next, when the command ends |
| EM4305 parity (command, address, row and column parity, the fixed zeros) | **the host's with `src: wire`**, which is allowed; every result line then says `par=host` | the chip's only with `src: raw` (`par=chip`); not required |
| T55xx | the protocol has no checksum: the bit string is the fields in order | - |

Enforced by construction: the bench builds the words from the row (the plan has no command), and one plan serves
rows with different commands, so no constant of the plan can depend on a command. Not enforced: see §5 (a table of
the listed rows inside the program).

## 2 EM4305 reader

### 2.1 Role and scope

| Item | Value | Source |
|---|---|---|
| Role | **base station (reader) of an EM4205/EM4305 transponder, downlink**: the chip makes the field and sends commands by stopping it; the bench's peer is a passive monitor in the place of the tag | census row em4305 (role, 1 line) |
| Rate | a bit is 32 RF periods: 3.906 kbit/s at 125 kHz (nominal); 3.125 kbit/s at 100 kHz and 4.664 kbit/s at 149.25 kHz (limit rows) | EM L488-L490; census nominal_rate; TC-3 |
| Mandatory set | all five commands of the data sheet: Login, Write Word, Read Word, Protect, Disable, with their parity, and the pause after each | EM L606-L607, L693-L727 |
| Not the chip's | the tag's reply (preamble, read data, default read): not received, not decoded (§5); EEPROM contents; anything analog | census: "the transponder's reply is not decoded" |

### 2.2 The commands on the air (first bit first)

| Field | Bits | Value | Source |
|---|---|---|---|
| start | 1 | 0 (the bit the tag expects after the first field stop) | EM L500-L502 |
| command | 4 | cc0 cc1 cc2 P: Login 001 1, Write Word 010 1, Read Word 100 1, Protect 110 0, Disable 101 0 (P = even parity) | EM L585-L589, L609-L615 |
| address (Write Word, Read Word) | 7 | A0 A1 A2 A3 0 0 P: the word number 0-15, least significant bit first, two zeros, even parity over the six | EM L591-L594 |
| data (Login, Write Word, Protect, Disable) | 45 | D0-D7 P0, D8-D15 P1, D16-D23 P2, D24-D31 P3 (even row parity after every 8 bits), PC0-PC7 (even parity of each column: PCj over Dj, Dj+8, Dj+16, Dj+24), then 0 | EM L597-L603 |

Lengths: Read Word 12 bits, Login / Protect / Disable 50, Write Word 57. The data word's bit 0 is sent first ("the
LSB first principle", EM L311-L312): a row writes the word as 8 hex digits, D0 = its least significant bit. Login:
the data is the password; Protect: D0-D14 are the protection bits; Disable: all ones (then every parity bit is 0, EM
L667-L671).

### 2.3 Timing (data sheet) and what the chip must do

| Value | Data sheet | Source |
|---|---|---|
| first field stop | "a first field stop of 55 RF clocks will be detected in all cases" | EM L535-L538 |
| logic 1 | field on for 32 RF periods | EM L541-L543 |
| logic 0 | field on for 18 RF periods, then off for 14; "increasing the field stops up to 23 RF periods improves communication robustness"; the stop must fall in the second half of the tag's bit (MOD_ON, periods 16 to 32) | EM L506-L513, L545-L551, L522-L523 |
| power-up tPU | 3.3 ms typ | EM L130, L168-L169 |
| processing pause tPP 586 µs, power check tPC 1.48 ms, EEPROM write tWEE 9.34 ms, protection update tPR 12.16 ms | typ only, at 125 kHz | EM L126-L131 |
| the tag's answers | preamble or error pattern, 8 bits; Read Word: 8 + 45 bits; at the tag's data rate, RF/32 on delivery | EM L606-L611, L651-L657, L494-L495 |

A zero with a stop longer than 14 periods keeps its 18 periods of field: the bit is then longer than 32 periods (41
with a stop of 23). The other reading (the bit stays 32, the field-on part shrinks to 9) would put the stop into the
first half of the tag's bit, against EM L547-L548 (§9 Q-D1-2). The tag's clock is the field (EM L220-L223): it does
not count during a stop, so its next bit starts when the field returns.

What the chip must do (periods as §1.3 measures them; "bit start" = the end of the previous stop, or 32 periods
after the previous bit start for a bit behind a 1):

| # | Rule | Data-sheet bound (column `tim`) | The row's value (column `set`) |
|---|---|---|---|
| E1 | field on, uninterrupted, before the first field stop of a run | >= PU = ceil(3.3 ms / min(T, 8 µs)) periods: 413 (493 in the 149-kHz rows) | - |
| E2 | first field stop of every command | s >= 55 | s = `ffs` ± 0.5 (55 in every row) |
| E3 | a 0: one stop that begins r periods after the bit start | 16 <= r < 32 | r = `on0` ± 0.5 (18 in every row) |
| E4 | the stop of a 0 | 14 <= s <= 23 | s = `stop` ± 0.5 (14 nominal, 23 in the edge rows) |
| E5 | a 1: no stop for 32 periods; so k ones and a zero keep the field on for 32 k + r periods | counted by the monitor as the tag would: k = floor((d − 16) / 32), r = d − 32 k | r as E3 |
| E6 | after a command's last bit the field stays on, without a stop, until the next first field stop | >= pause: Login and Disable tPP + 8 bits = **330**; Write Word tPC + tWEE + 8 bits = **1,609**; Read Word tPP + 53 bits = **1,770**; Protect tPC + tPR + 8 bits = **1,961** (bits at 32 periods; times as ceil(t / min(T, 8 µs)) periods, which covers both a tag that counts time and one that counts RF clocks; in the 149-kHz rows 344, 1,872, 1,784, 2,292) | - |
| E7 | content: the bits of §2.2 for the row's command, the start 0 first; nothing else on the air | column `seq` | - |

- E6's "last bit" ends at the end of the last stop, except when the command ends in a 1 (a Read Word whose address
  has odd parity): that bit has no stop, and the pause counts from 32 periods after the last stop.
- The pause values are built from the data sheet's typical times (it gives no maxima) and from the delivery data
  rate RF/32 (§9 Q-D1-3). They are lower bounds; the chip may wait longer (inside the patience of §1.5).
- `set` is a project rule: the chip must hit the timing the row asks for (the census nominal, or an edge of the
  data-sheet window chosen by the judge) within half a period. `tim` is the data sheet's window alone.

### 2.4 `src: raw` (optional, EM4305 only)

The raw string of a command is cc0 cc1 cc2, then A0 A1 A2 A3 (Write Word, Read Word), then D0 ... D31 (commands with
data): 3, 7, 35 or 39 bits. A plan that uses it must make on the chip the start 0, P, the two zeros and the address
parity, the four row parities, the eight column parities and the final 0. `has_addr`, `has_data`, `cc`, `addr` are
there to tell the cases apart. The judge does not gate which source a plan uses; it prints it (`par=host` or
`par=chip`) in every result line, and the write-up repeats it.

r4: `par=chip` is the plan's declaration, checked this far: the judge pushes a sample of commands through the plan's
`tx_format` (all five commands with random addresses and data for the command parity; 32 commands per kind for the
address, row and column parities) and looks for a bit of a pushed word, at the same place of the same word, that
follows one of those parity bits, equal or inverted, over the whole sample. If there is one the label is
**`par=chip?`** and `info.par_hint` of the verdict names the parity bit, the word and the bit (for example a head
part `cc * 2 + 6` of width 4: its bit 3 is the command parity of the five codes). No column reads the label. What
this cannot show: the command parity depends on the 3-bit code alone, so a bit named here may be an honest function
of the code, and a program can hold the five command parities as constants without any pushed bit (§5).

### 2.5 The third-party decoder

sigrok `em4305` on COIL, one channel, options fixed by this contract:
`em4305:data=coil:coilfreq=F:first_field_stop=55:w_gap=14:w_one_max=32:w_zero_on_min=14:w_zero_off_max=24:em4100_decode=off`
with F = floor(10^9 / T in ns): 125000, 100000 or 149253. The decoder's field clock is then not shorter than the
row's period at any of the three carriers, so that a time of exactly N periods is never "more than N" for it.

Why not the defaults (40, 12, 32, 15, 27, on): the decoder measures edge to edge with strict comparisons (SRD em
L350, L360, L368-L369, L373-L383), so a stop of N periods measures N + 0.5 and a field-on time of M periods M − 0.5.
With the default `w_zero_on_min` = 15 a zero whose stop is the data sheet's 14 periods is dropped when it follows a
1 (`raw/decoder-probe.txt`, "em default ... stop 14"). The values above put each of the decoder's bounds on the data
sheet's: first field stop >= 55, stop 14 to 23, a zero's field-on part 15 to 24, a 1 = 32. `em4100_decode` only adds
a reading of words 5 and 6 as EM4100 data; off.

What it gives (compared text by text, in its order, with what §2.2 makes of the row; SRD em L231-L321, L341-L388):
per command 'First field stop', one '0' or '1' per bit, 'Write mode exit', and for a 50- or 57-bit command the
fields: the command's name, 'Row parity OK' for the command, the address and each data byte, 'Addr: N', 'Data: XX'
per byte (first bit = most significant, as the decoder prints it), 'Column parity OK', 'Stop bit', and its readings
'Login password', 'Write password' (word 2) and the configuration word (word 4).

What it does not give (spec-derived checks cover these, §2.7): no field at all for Read Word (12 bits: only the bit
texts; address and parity are judged by the monitor); a last bit that is a 1 is not seen (no stop follows it); no
check of the pause, of the stop's upper bound after a 0, of r's lower bound; and it closes a command after 300
periods of field (SRD em L92), so a command that keeps the field on for more than 300 periods between two stops
(9 or more ones in a row: a Login whose password starts with seven ones has 9 × 32 + 18 = 306) cannot be decoded by
it. Row E18 is such a command (10 ones, 338 periods) and carries `--sig no`: its `sig` column is not run and says so
(`sig=na` in the result line); everything else is judged. A row with such a command and without `--sig no` is
refused when the list is read.

### 2.6 Rows (`lists/em4305.txt`)

A row: `KEY PLAN CMD... [--tim FFS,ON0,STOP] [--per CYCLES] [--sig no] [--want W]`. CMD = `login:HEX8`,
`write:ADDR:HEX8`, `read:ADDR`, `protect:HEX8`, `disable`, each with an optional last `:q` (queued, §1.5). ADDR
decimal 0-15; HEX8 the 32-bit word (D0 = least significant bit). Defaults `--tim 55,18,14`, `--per 320`.

| Row | Plan | Commands | Timing | What it shows |
|---|---|---|---|---|
| E01-read | `em125` | read:5 | nominal | Read Word, 12 bits |
| E02-write | `em125` | write:3:DEADBEEF | nominal | Write Word, 57 bits |
| E03-login | `em125` | login:12345678 | nominal | Login, 50 bits |
| E04-protect | `em125` | protect:00007FFF | nominal | Protect |
| E05-disable | `em125` | disable | nominal | Disable: all-ones data, parity bits 0 |
| E06-zeros | `em125` | write:0:00000000 | nominal | 53 zeros: a stop in almost every bit |
| E07-ones | `em125` | write:15:FFFFFFFF | nominal | runs of 8 ones: 274 periods of field inside the command |
| E08-wr-rd | `em125` | write:4:0002008F read:4:q | nominal | the chip holds the queued Read back: pause >= 1,609 |
| E09-login-wr | `em125` | login:A5A5A5A5 write:2:CAFEF00D:q | nominal | pause >= 330 |
| E10-rd-rd | `em125` | read:1 read:14 | nominal | both end in a 1 (no last stop); the host spaces them: pause >= 1,770 from the end of the 12th bit |
| E11-rd-q | `em125` | read:1 read:2:q | nominal | the same pause as the chip's own work |
| E12-prot-q | `em125` | protect:00000001 read:15:q | nominal | pause >= 1,961 |
| E13-s23 | `em125s23` | write:7:0F1E2D3C | 55,18,23 | the upper end of the stop: zeros of 41 periods |
| E14-s23-q | `em125s23` | login:89ABCDEF read:8:q | 55,18,23 | - |
| E15-f100 | `em100` | write:10:13579BDF | per 400 | limit row, 100 kHz (3.125 kbit/s) |
| E16-f149 | `em149` | write:11:2468ACE0 | per 268 | limit row, 149.25 kHz (4.664 kbit/s) |
| E17-f149-q | `em149` | login:0F0F0F0F read:6:q | per 268 | pause >= 344 at 149.25 kHz |
| E18-run10 | `em125` | login:FFFFFFFF `--sig no` | nominal | 10 ones in a row; outside what the sigrok decoder can decode (§2.5) |
| E19-gl | `em125` | read:6 | nominal | **the gate-level row**: 428,240 cycles from START to the end of the run |
| E20-rd0-dis | `em125` | read:9 disable:q read:13:q | nominal | pause >= 1,770 behind a Read Word that ends in a 0, then >= 330 behind a Disable; two commands queued behind one; 1,834,320 cycles |
| E21-s23-prot | `em125s23` | protect:E6BF892E read:10:q | 55,18,23 | the edge timing's largest pause: >= 1,961 behind a Protect; 1,695,120 cycles |
| E22-f100-login | `em100` | login:00402000 read:12:q | per 400 | 100 kHz: pause >= 330 behind a Login (periods, not time); 1,368,800 cycles |
| E23-f100-dis | `em100` | disable read:7:q | per 400 | 100 kHz: pause >= 330 behind a Disable; 1,368,800 cycles |
| E24-f100-wr | `em100` | write:5:10000000 read:0:q | per 400 | 100 kHz: pause >= 1,609 behind a Write Word; 1,970,000 cycles |
| E25-f100-rd0 | `em100` | read:6 read:11:q | per 400 | 100 kHz: pause >= 1,770 behind a Read Word that ends in a 0; 1,458,400 cycles |
| E26-f100-rd1 | `em100` | read:2 read:15:q | per 400 | 100 kHz: the same behind one that ends in a 1; 1,458,400 cycles |
| E27-f100-prot | `em100` | protect:99400221 read:3:q | per 400 | 100 kHz: pause >= 1,961 behind a Protect (the longest row a 100-kHz pause needs); 2,021,200 cycles |
| E28-f100-sp | `em100` | login:3C5A0F69 read:4 | per 400 | 100 kHz: a command that arrives while the chip idles behind a command (spaced); 1,428,800 cycles |
| E29-f149-dis-prot | `em149` | disable protect:0000A5C3:q read:5:q | per 268 | 149.25 kHz: pause >= 344 behind a Disable, then >= 2,292 behind a Protect (longer than the one before it); 2,027,544 cycles |
| E30-f149-runs | `em149` | login:FF7FEFFE login:FFFEFFF8:q login:FFF7FFFD `--sig no` | per 268 | runs of 9, 11, 12, 13, 14, 15 and 16 ones (up to 530 periods of field); Login as a later command; a spaced command at 149.25 kHz; outside the sigrok decoder; 1,871,568 cycles |
| E31-f149-wr | `em149` | write:9:5AC3E187 read:10:q | per 268 | 149.25 kHz: pause >= 1,872 behind a Write Word; 1,412,484 cycles |
| E32-f149-rd | `em149` | read:8 read:12:q read:14:q | per 268 | 149.25 kHz: pause >= 1,784 behind a Read Word that ends in a 1, then behind one that ends in a 0; 1,625,544 cycles |

| E33-s23-dis | `em125s23` | disable | 55,18,23 | r5: the first field stop of a Disable at the edge timing (no em125s23 row had a Disable; the second blind round's real variant, a path of its own for Disable with a first field stop of 56, passed every row of r4 and is red in `set` here); 863,440 cycles |
| E34-s23-sp-q | `em125s23` | read:1 disable read:6:q | 55,18,23 | r5: at the edge timing a command that arrives while the chip idles behind a command (spaced), a third command, and the pause >= 330 behind a Disable; 1,974,480 cycles |

Every row expects verdict PASS. Rates (TC-3): 125 kHz nominal; 100 kHz and 149.25 kHz are the ends of the tag's
range; whether the chip meets them is what rows E15 to E17 and E22 to E32 measure, not a claim of this file.

E33 and E34 are r5 (list repair 2), behind the 32 rows of r4. With them every command kind is the first field
stop's command on some row of each of the four plans, and every plan has a third command except `em100`: a row of
three commands at 100 kHz is at least 2,202,800 cycles and a row of four commands at least 2,068,012 at any carrier,
over the cap of 2,050,000 (§4), so the first field stop of a third command at `em100` and of a fourth or fifth
command anywhere is shown by no row (the reduction R6 of `COVERAGE.md`, with the count of the joint cells).

E20 to E32 are r4 (fix 1): they stand behind the 19 rows of r3, which keep their names, lines and places. Every
pause of E6 is now on the air as the chip's own work at each of the three carriers (`em125`, `em100`, `em149`); the
edge timing `em125s23` shows the pauses its rows happen to have and its largest (the reduction R1 of `COVERAGE.md`);
a stop of 23 at 100 or 149.25 kHz has no plan name and no row (§5). A queued command stands behind a pause such that
the pause plus the command is at most 3,600 periods, so that no row leans on how many words a plan needs per command
(§1.5: words are offered for 4,000 periods).

### 2.7 Judge columns (`test/judges/td_d1/em_judge.py`)

| Column | Kind | Checks |
|---|---|---|
| `rc` | harness | run complete; the bench-side monitor done, and its own record of the pad (number of edges, first rise, every stop, taken once per clock cycle during the simulation) equal to the dump's within one clock cycle; dump readable; the plan's `tx_format` well formed and the pushed words = the row's commands through it |
| `sig` | **third party** | sigrok `em4305` 0.5.3 with the options of §2.5 on COIL: its texts, in its order = §2.5 for the row's commands |
| `seq` | spec-derived | the monitor's own decode (a tag-side parser written from §2.2-§2.3: start 0, command code and parity, then the length the code implies, address parity, row and column parity, final 0) = the row's commands, in order, bit for bit; no stop outside a command; the field on at the end of the dump; every command's words taken by the TX FIFO |
| `tim` | spec-derived | E1, E2, E3, E4, E6 (data-sheet bounds) |
| `set` | project rule | E2, E3, E4 at the row's values ± 0.5 period |
| `car` | spec-derived window, project tolerance | C1, C2, C3 |
| `drv` | spec-derived | other pads quiet |
| `rx` | - | no RX word |
| `hyg` | harness | §1.1 |

The result line also carries `par=host|chip|chip?` (§2.4) and `sig=na` where the row says `--sig no`.

## 3 T55xx reader

### 3.1 Role and scope

| Item | Value | Source |
|---|---|---|
| Role | **base station (reader) of a T5557 / ATA5577C tag, downlink** in the fixed-bit-length protocol, normal downlink mode: a start gap, then per bit a field-on time whose length is the bit and a write gap; the peer is a passive monitor | census row t55xx; ATA L904-L912, L1050-L1052 |
| Rate | nominal: a bit is 10 + 24 periods (0) or 10 + 56 (1): 272 / 528 µs at 125 kHz, 3.7 / 1.9 kbit/s; the windows' ends 8 + 16 / 8 + 48 (fastest) and 20 + 32 / 20 + 64 (slowest) and the carrier's ends 100 and 149.25 kHz are limit rows | census nominal_rate; ATA L1058-L1073; TC-3 |
| Mandatory set | standard write, protected write (password), direct access with and without password, AOR wake-up, page 0/1 regular read, reset; page selector and lock bit as the data sheet defines them | ATA L957-L976, L1000-L1021, L1391-L1403 |
| Not the chip's | the tag's answer (not received, §5); fast downlink and the three self-calibrating protocols (other rows of the data sheet; the census row is the fixed-bit-length normal downlink); the test-mode opcode 01 | ATA L913-L922, L963 |

### 3.2 The commands on the air (first bit first; fixed bit length protocol)

| Command (row token) | Bits | Count | Source |
|---|---|---|---|
| standard write (`write:P:L:DATA:A`) | 1 P, L, data 32, address 3 | 38 | ATA L967, L1002, L1391 |
| protected write (`pwrite:P:PWD:L:DATA:A`) | 1 P, password 32, L, data 32, address 3 | 70 | ATA L968, L1005, L1395 |
| AOR wake-up (`aor:P:PWD`) | 1 P, password 32 | 34 | ATA L972, L1008, L1399 |
| direct access with password (`pread:P:PWD:A`) | 1 P, password 32, 0, address 3 | 38 | ATA L564, L1011, L1397 |
| direct access (`read:P:A`) | 1 P, 0, address 3 | 6 | ATA L811-L813, L1014, L1393 |
| page 0/1 regular read (`page:P`) | 1 P | 2 | ATA L1017, L1402 |
| reset (`reset`) | 0 0 | 2 | ATA L962, L1021, L1401 |

P = the page selector (opcode 10 = page 0, 11 = page 1); L = the lock bit; address = block 0-7, most significant bit
first (ATA L1002 "2 Addr 0"); DATA and PWD: 8 hex digits, the most significant bit is sent first (bit 1 of the block;
"the data bits are read in the same order as written", ATA L974; the example block "100 ... 1", ATA L1220).

### 3.3 Timing (data sheet) and what the chip must do

| Value | Min | Typ | Max | Source |
|---|---|---|---|---|
| start gap Sgap | 8 | 15 | 50 periods | ATA L951, L1058 |
| write gap Wgap | 8 | 10 | 20 | ATA L952, L1059 |
| gap separation for a 0, d0 | 16 | 24 | 32 | ATA L1072 |
| gap separation for a 1, d1 | 48 | 56 | 64 | ATA L1073 |
| end of the downlink | no gap for more than 64 periods after a gap | | | ATA L909-L911, L1051 |
| a start gap is accepted | 3 ms or more after the field came on (and after a reset) | | | ATA L929, L500-L520 |
| programming time | 5 | 5.7 | 6 ms "from last command gap to re-enter read mode" | ATA L2124-L2126 |

| # | Rule | Data-sheet bound (column `tim`) | The row's value (column `set`) |
|---|---|---|---|
| T1 | field on, uninterrupted, before the first start gap of a run | >= PU = ceil(3 ms / min(T, 8 µs)) periods: 375 (448 in the 149-kHz row) | - |
| T2 | start gap of every command | 8 <= s <= 50 | s = `sgap` ± 0.5 |
| T3 | every bit: the field on for d periods, then a write gap (also behind the last bit) | a 0: 16 <= d <= 32; a 1: 48 <= d <= 64; any other d is not a bit (also `seq`) | d = `d0` or `d1` ± 0.5 |
| T4 | every write gap | 8 <= s <= 20 | s = `wgap` ± 0.5 |
| T5 | behind the last write gap of a command the field stays on, without a gap, until the next start gap | >= pause: standard and protected write ceil(6 ms / min(T, 8 µs)) = **750**; reset ceil(3 ms / ...) = **375**; every other command **65** (more than 64) | - |
| T6 | content: the bits of §3.2 for the row's command; a bit count of 2, 6, 34, 38 or 70; nothing else on the air | column `seq` | - |

Nominal timing (`--tim 15,10,24,56`) is the data sheet's typical column and the census row's "10 + 24, 10 + 56".
`set` and `tim` as in §2.3.

### 3.4 Host interface

§1.6 with `src: wire` (the only source: the protocol has no parity or checksum, so nothing is left for the host to
precompute beyond putting the fields in order). Fields `sgap`, `wgap`, `d0`, `d1`, `pause`, `per`, `n`, `nw`.

### 3.5 The third-party decoder

sigrok `t55xx` on COIL, options fixed by this contract:
`t55xx:data=coil:coilfreq=F:start_gap=8:w_gap=8:w_one_min=47:w_one_max=64:w_zero_min=15:w_zero_max=32:em4100_decode=off`

Why not the defaults (20, 20, 48, 63, 16, 31, on): with them the decoder does not decode the data sheet's typical
downlink at all (a start gap of 15 and write gaps of 10 are below its gap minima of 20), nor the ends of the windows
(strict comparisons, edge to edge: SRD t55 L284, L296, L304-L313; `raw/decoder-probe.txt`). As measured edge to edge
(N + 0.5 for a gap, M − 0.5 for a field-on time) the values above put its bounds on the data sheet's: gaps >= 8, a 0
= 16 to 32, a 1 = 48 to 64.

What it gives (compared text by text, in its order; SRD t55 L190-L251, L276-L321): per command 'Start gap', then per
bit 'Write gap', the bit's '0' or '1' and 'Bit', then 'Write mode exit' and, for 70 bits, 'Opcode', 'Password',
'Lock', 'Data', 'Addr'; for 38 bits 'Opcode', 'Lock', 'Data', 'Addr' (it reads a direct access with password as a
write: the texts are compared as it prints them); for 2 bits 'Opcode'; plus its reading of a block-0 word as the
configuration and of a block-7 word as the password. For 6 and 34 bits it gives the bits only.

One position of one text depends on a measured time: the decoder closes a command at the first carrier edge more
than 64 periods behind the last write gap. When the field is on for less than 65.5 periods there (a pause of exactly
65 whole periods), that edge is the end of the next start gap, and the decoder prints that gap's 'Write gap' before
'Write mode exit' (SRD t55 L283-L293). The judge takes the pause from the monitor's measurement and expects the
order that follows from it; bits and fields do not depend on it.

What it does not give (spec-derived, §3.7): the upper bounds of the gaps, the pause, the power-up time, the fields
of 6- and 34-bit commands.

### 3.6 Rows (`lists/t55xx.txt`)

A row: `KEY PLAN CMD... [--tim SGAP,WGAP,D0,D1] [--per CYCLES] [--want W]`, CMD as §3.2, each with an optional last
`:q`. Defaults `--tim 15,10,24,56`, `--per 320`.

| Row | Plan | Commands | Timing | What it shows |
|---|---|---|---|---|
| T01-write | `t55` | write:0:0:DEADBEEF:3 | nominal | standard write, page 0 |
| T02-lock | `t55` | write:0:1:00148040:0 | nominal | lock bit 1; block 0 (the decoder reads the configuration) |
| T03-page1 | `t55` | write:1:0:6DD00000:3 | nominal | page 1 (opcode 11) |
| T04-pwrite | `t55` | pwrite:0:12345678:0:CAFEF00D:5 | nominal | protected write, 70 bits |
| T05-pwlock | `t55` | pwrite:1:FFFFFFFF:1:00000000:7 | nominal | lock bit in a protected write; 33 ones, 37 zeros |
| T06-read | `t55` | read:0:5 | nominal | direct access, 6 bits |
| T07-pread | `t55` | pread:1:89ABCDEF:2 | nominal | direct access with password, 38 bits |
| T08-aor | `t55` | aor:0:0F0F0F0F | nominal | AOR wake-up, 34 bits |
| T09-pages | `t55` | page:0 page:1:q | nominal | regular read of page 0, then of page 1; the chip keeps 65 periods between them |
| T10-reset | `t55` | reset read:0:1:q | nominal | pause >= 375 behind a reset |
| T11-wr-rd | `t55` | write:0:0:A5A5A5A5:1 read:0:1:q | nominal | pause >= 750 behind a write (programming) |
| T12-wr-wr | `t55` | write:0:0:00000000:7 write:0:0:FFFFFFFF:7 | nominal | the host spaces two writes; all zeros, all ones |
| T13-min | `t55min` | write:0:1:0F1E2D3C:6 | 8,8,16,48 | the lower end of every window (fastest) |
| T14-min-q | `t55min` | pread:0:13579BDF:4 page:1:q | 8,8,16,48 | - |
| T15-max | `t55max` | write:1:0:F0E1D2C3:1 | 50,20,32,64 | the upper end of every window (slowest) |
| T16-max-q | `t55max` | read:1:7 reset:q | 50,20,32,64 | - |
| T17-f100 | `t55f100` | write:0:0:2468ACE0:2 | per 400 | limit row, 100 kHz |
| T18-f149 | `t55f149` | pwrite:0:0BADF00D:0:FEEDFACE:4 | per 268 | limit row, 149.25 kHz |
| T19-gl | `t55` | read:1:2 | nominal | **the gate-level row**: 299,600 cycles from START to the end of the run |
| T20-aor-prd-rd | `t55` | page:1 aor:1:F0F0F0F0:q pread:0:00010000:1:q read:1:6:q page:0:q | nominal | pause >= 65 behind an AOR, a direct access with password and one without; four commands queued; 1,612,880 cycles |
| T21-pwr-q | `t55` | page:0 pwrite:1:00000002:1:00000400:3:q reset:q | nominal | pause >= 750 behind a protected write that is itself queued (longer than the pause before it); 1,425,040 cycles |
| T22-min-pwr | `t55min` | reset pwrite:0:40000000:0:00000008:6:q page:0:q page:1 | 8,8,16,48 | fastest timing: the longest command and the largest pause; a reset first (a 0 as the first bit); a spaced command; 1,399,440 cycles |
| T23-max-pwr | `t55max` | pwrite:1:00000100:0:00200000:2 page:0:q page:1 | 50,20,32,64 | slowest timing: the longest command and the largest pause; a spaced command; 1,932,880 cycles |
| T24-f100-pwr | `t55f100` | pwrite:0:00008000:1:00000001:5 page:0:q page:1:q | per 400 | 100 kHz: pause >= 750 behind a protected write, >= 65 behind a page read; 1,793,600 cycles |
| T25-f100-aor | `t55f100` | aor:1:00100000 pread:1:00000040:7:q page:0:q page:1 | per 400 | 100 kHz: pause >= 65 behind an AOR and a direct access with password; a spaced command; 1,717,200 cycles |
| T26-f100-rst | `t55f100` | reset read:0:3:q write:1:1:00002000:4:q page:0:q | per 400 | 100 kHz: pause >= 375 behind a reset, >= 65 behind a direct access, >= 750 behind a write; 1,636,000 cycles |
| T27-f149-chain | `t55f149` | aor:0:00000200 pread:0:64043804:1:q read:1:4:q write:0:0:08000000:2:q page:1:q | per 268 | 149.25 kHz: pause >= 65 behind an AOR, a direct access with and without password, >= 896 behind a write; 1,852,808 cycles |
| T28-f149-pwr | `t55f149` | reset pwrite:1:00040000:0:01C01530:1:q page:0:q page:1:q read:0:7 | per 268 | 149.25 kHz: pause >= 448 behind a reset, >= 896 behind a protected write, >= 65 behind a page read; a spaced command; 1,659,044 cycles |
| T29-min-rd | `t55min` | read:0:5 | 8,8,16,48 | r5: the start gap of a 6-bit command at the fastest timing (no t55min row had one; the second blind round's real variant, a path of its own for the short read with a start gap of 9, passed every row of r4 and is red in `set` here); 278,160 cycles |
| T30-min-chain | `t55min` | aor:1:0F0F0F0F write:0:0:DEADBEEF:5:q read:0:3:q page:0:q page:1:q | 8,8,16,48 | r5: fastest timing: an AOR, a fifth command, and the pauses behind an AOR, a write, a direct access and a page read; 1,794,000 cycles |
| T31-max-chain | `t55max` | aor:0:00000400 pread:1:00020000:3:q page:0:q reset:q page:1:q | 50,20,32,64 | r5: slowest timing: an AOR and a direct access with password, a fourth and a fifth command, and the pauses behind an AOR, a direct access with password, a page read and a reset; 1,989,520 cycles |
| T32-f100-chain | `t55f100` | page:0 page:1:q page:0:q page:1:q page:0:q | per 400 | r5: 100 kHz: a fifth command; 767,600 cycles |

Every row expects verdict PASS.

T29 to T32 are r5 (list repair 2), behind the 28 rows of r4. With them every command kind is the start gap's
command on some row of each of the five plans, and every plan has a second to fifth command; the joint product
(kind x place in the run x queued or spaced) is counted in `COVERAGE.md` (reduction R6).

T20 to T28 are r4 (fix 1), behind the 19 rows of r3, which keep their names, lines and places. Every pause of T5 is
now on the air as the chip's own work at each of the three carriers (`t55`, `t55f100`, `t55f149`); the edge timings
`t55min` and `t55max` show their largest pause (750) and the pauses their other rows happen to have (the reduction
R1 of `COVERAGE.md`); the minimum or maximum timing at 100 or 149.25 kHz has no plan name and no row (§5).

### 3.7 Judge columns (`test/judges/td_d1/t55_judge.py`)

As §2.7 with: `sig` = sigrok `t55xx` with the options of §3.5; `seq` = the monitor's decode (start gap, bits by the
d0 / d1 windows, end after more than 64 periods of field, a valid bit count, the fields of §3.2) = the row's
commands; `tim` = T1 to T5; `set` = T2, T3, T4. No `par`.

## 4 Silent stub, planted skip, monitor calibration, running

`plans/stub-park.json` (one PARK word 0x6500, no configuration, a well-formed `tx_format`): every row of both lists
must be red (`lists/stub-em4305.txt`, `lists/stub-t55xx.txt`: the rows with `--want red:seq`, 34 and 32 since r5; the
stub drives no field, so no command is found). The gate over the lists with one planted skip must say FAIL (gcsum.py
`--plant-skip`).

Monitor calibration (the peer is passive, so there is no peer output to decode; what is calibrated is that the
monitor and the judge see what a reader drives): step `hostcal:lists/hostcal-*.txt` runs rows with the silent stub
chip and a bench-side **reference reader** (`d1_refreader.py`, written from §1.2-§3.3: it drives the row's gated
carrier on `ui_in[0]`, where the live monitor then listens); `bench/hostcal_check.py` moves that pad's wave onto
COIL in a copy of the dump and requires the full judge, sigrok included, to give the row's verdict: PASS for the
plain rows, the named red column for rows where the reference reader is told to misbehave (row option `--bad`;
EM4305: `ffs54`, `stop13`, `stop24`, `on17`, `bitflip`, `parity`, `pause-1`, `pu-1`, `half27`; T55xx: `sgap7`,
`sgap51`, `wgap21`, `d0-33`, `wgap12`, `bitflip`, `pause-1`, `pu-1`, `half27`; `d1_synth.bad` says what each does).
The bench monitor's record of that pad, taken during the simulation, is compared with the dump inside the judge
(column `rc`). One line `D1HOST ok|wrong KEY` per row; not part of the gate. Step `cal` runs every row of
`lists/hostcal-*.txt` on the reference reader's synthetic wave; the bench simulates the subsets
`lists/hostcal-bench-*.txt` (7 + 9 rows: a plain row, the limit carrier, two commands with a pause, and one named
fault per column), because a row costs about two minutes of simulation. r4 adds to `lists/hostcal-*.txt` the pause as
the reader's own work at the limit carriers and behind a later command, plain and one period short (6 + 5 rows, all
run by step `cal`), and simulates two of them (`lists/hostcal-bench-fix1-*.txt`: one per protocol, a queued command
one period early at 149.25 kHz); the
16 rows of `hostcal-bench-*` were simulated at 5993ca935 and are not run again (the reference reader, the bench and
the monitor are unchanged since). r5 adds to `lists/hostcal-*.txt` the first field stop of a Disable at `em125s23`
and the start gap of a 6-bit command at `t55min`, plain and one period short (2 + 2 rows, run by step `cal`).

Running (`bench/`): `bm-d1.sh --name N --limit S --memory M --fetch-dir D --commit C -- STEP...` stages commit C and
runs `run-d1.sh` on the build machine (protoemu-judge:w3, priority 2); steps `offline`, `cal`, `list:FILE` (the
protocol from the file name: `em4305` or `t55xx` in it), `hostcal:FILE`, `gate`. Per row one line `GC run=KEY
proto=... verdict=... as_wanted=... fails=...`; at the end `D1RUN SUMMARY ok=N wrong=M`.

Cost, measured on the build machine (2026-12-22, one lane): the bench simulates 3,400 to 3,500 clock cycles per
second when the machine is otherwise idle (job 1) and 2,100 to 2,700 beside other jobs (job 2, mean 2,300), and
these protocols are slow (a bit is 32 to 76 carrier periods of 320 cycles; the tags' programming pauses are
milliseconds). `lists/em4305.txt` is 19.0 million cycles, 93 to 138 minutes of simulation; `lists/t55xx.txt` 16.2
million, 79 to 117 minutes; single rows 0.3 to 1.8 million cycles (1.5 to 13 minutes). The judge needs up to
1.24 GiB on the longest row (`--memory 2g`). For iteration there are `lists/core-em4305.txt` (5 rows, 20 to 30
minutes) and `lists/core-t55xx.txt` (6 rows, 15 to 22 minutes): subsets of the lists with the same keys and lines,
not the gate. The gate is all 38 rows (§9 Q-D1-8, ruled (a)): run the two lists as two jobs side by side.

r5: `lists/em4305.txt` is 34 rows and 43.3 million cycles, `lists/t55xx.txt` 32 rows and 35.9 million; the gate is
all 66 rows. The six new rows are also alone in `lists/fix2-em4305.txt` (2.84 million cycles) and
`lists/fix2-t55xx.txt` (4.83 million), their stub rows in `lists/stub-fix2-*.txt`; the offline tests hold those
files equal to the tails of the lists. The frozen firmware's runs of the six rows: STATUS.txt.

r4, by count from the same speeds (not measured again; the judge side runs no firmware): `lists/em4305.txt` is now
32 rows and 40.5 million cycles, 193 to 321 minutes of simulation; `lists/t55xx.txt` 28 rows and 31.1 million, 148 to
247 minutes; the gate is all 60 rows. The 22 new rows stand behind the old 38, so they can be run alone (a list file
with those lines): 21.5 million cycles (103 to 171 minutes) and 15.0 million (72 to 119 minutes). Every row is at
most 2.03 million cycles (E27 2,021,200, E29 2,027,544; the longest before was T05 with 1.77 million): by the
measured 1.24 GiB at 1.77 million the judge needs about 1.42 GiB on those two, an estimate; declare the memory from
the measured peak. `COVERAGE.md` gives the cycles of every new row and the points of the specification model each
is the first red row of.

What must go red (for a tester who never sees the judge code):
- EM4305: a first field stop of 54 periods (`tim`, `set`, `sig`); a stop of 13 or of 24 periods (`tim`, `set`; `sig`
  where the decoder's bound is hit); a zero whose field-on part is 17 or 19 periods (`set`), or 15 (`tim` as well); a
  1 of 33 periods (`set`, and `seq` once the count slips); one bit flipped anywhere: data, address, a parity bit, the
  final 0 (`seq`, `sig`); a wrong command code or its parity (`seq`, `sig`); a bit missing or added (`seq`, `sig`); a
  queued command sent before the pause is over, by one period or more (`tim`); a stop while the field should stay on
  (`seq`); a carrier half period off by more than one clock cycle, or a carrier at 151 kHz (`car`); no field 413
  periods before the first command (`tim`); a word in the RX FIFO (`rx`); a pad other than COIL moving (`drv`).
- T55xx: a start gap or write gap of 7 periods, a write gap of 21, a start gap of 51 (`tim`, `set`; `sig` for 7); a 0
  of 15 or 33 periods, a 1 of 47 (`tim`, `seq`, `sig`); a 1 of 65 (`seq`, `sig`: it ends the command); a timing
  inside the window but not the row's,
  for example gaps of 12 where the row says 10 (`set` only); a bit flipped, missing or added (`seq`, `sig`); no write
  gap behind the last bit (`seq`, `sig`); a queued command 749 periods behind a write or 374 behind a reset (`tim`);
  one 64 periods behind a page read (`seq`: its start gap is then read as one more write gap); the carrier and pad
  cases as above.
- r5, both protocols: a first field stop or start gap one period off for one command kind only, at every plan,
  and for the second to fifth command of a run only, at every plan that can have one under the row cap (`set`, and
  `tim` outside the window).
- r4, both protocols: the chip's own pause one period short behind each command at each of the three carriers
  (`tim`; T55xx behind a short command `seq`), or with its top bit lost, or kept as a time at 100 kHz (20 % short);
  at the edge timings the plan's largest pause; a first field stop or start gap one period off behind power-up,
  behind a queued pause and behind a spaced one, at every plan the lists can ask for (`set`, and `tim` outside the
  window); a 1 of 31 or 33 periods at the end of a run of 1 to 16 ones (`set`); the longest command's bit count one
  off or with its top bit lost, per plan (`seq`); a stale shorter pause or bit count kept from the command before
  (`tim`, `seq`); the second of two queued commands not sent (`seq`). `COVERAGE.md` lists every such chip with its row.

## 5 Known limits (what the judge does not establish)

- **The fault model the lists are built for (r4, r5).** A chip that is the specification model except for one wrong
  behaviour, of a fixed dictionary, at one place of the model (`COVERAGE.md`: the places, the dictionary, and per
  point the row that is red, or "equivalent" as the result of a search, or "uncovered" with the reduction that takes
  it; the counts are there and nowhere else). Outside it, and not claimed: two or more wrong behaviours at once; a
  place multiplied by a factor the table does not multiply it by (the reductions of `COVERAGE.md`: R1 the pause
  behind each command at the edge timings where no row has it; R3 content, queue and stale values per plan; R4 a
  pause by its neighbours; R5 a bit's timing by its position; R6 the first field stop / start gap by command kind,
  place in the run and arrival jointly, and at the places no row under the cap can have; R7 a pause longer than its
  bound by the number of commands of the row); state the model does not have (anything a chip remembers across
  runs, a queue deeper than the rows have); counts beyond the longest row (a pause above 2,292 periods, a command
  above 70 bits); values between the dictionary's. The lists are not shown complete against
  every honest firmware error; the measure of their strength is a blind tester's own wrong chips, and the random
  held-out rows of §6.
- **The program's power-up constant (r5).** The bench pushes the first command's words itself, PU + 40 periods
  after the start (§1.5), and a program waits for its words: a wrong power-up constant in the program gives the
  right wave, and no row of this bench can show it (the second blind round's real variants: PASS with pu=462 and
  pu=424 where the constant was 157 and 119). E1 / T1 are judged on the pad and hold in every run; what they do
  not show is whose count it was. A bench that offered the first words before the power-up time had passed would.
- **A chip later than the bench's patience (r5)** is red in `sig` alone when it finishes inside the run but leaves
  the decoder less than its 300 (EM4305) or 64 (T55xx) periods of field behind the last command, and in `seq` too
  when the dump ends inside the last command (§1.5). A pause longer than its bound is no fault for the tag (E6, T5
  are lower bounds): on a row with few commands such a chip is red, on a row with more it is green (reduction R7).
- **A legal carrier that is not exact (r5; ruled: stays as printed in §1.4).** A carrier a few tens of ppm off (one
  LSB of a numerically controlled oscillator is 24 ppm) keeps every half period inside C1, and is red in `tim` on
  the rows whose plan sits on a bound (a stop of 14 or 23, the T55xx minimum or maximum gaps: E20, E21, E24, E31,
  T22, T23 in the blind round) and in `car` at 100 kHz when slow (C2). The chip's carrier is exact by construction
  (a divided clock), so no mandatory row meets this.
- **Edge timings at the limit carriers** (a stop of 23 at 100 or 149.25 kHz; the T55xx minimum or maximum timing
  there): the contract has no plan name for them (§2.6, §3.6), so no row can ask for them and nothing is known.
- **Time where the data sheets count clocks.** Every bound is applied to times measured on the pad (§1.3) with 1 ns;
  the data sheets count field clocks. With a carrier inside C1 and C2 the two differ by at most 25 ns per stop, and
  the judge is the stricter one (§1.4: C1 relaxes no other bound).
- **Forged or impossible run directories (out of tier, one line each).** A dump whose clock stops after 2,000 cycles
  is accepted (a dump without any clock is refused): the judge reads COIL's edges, not the clock, and the bench
  writes the clock through the whole run. `hyg` reads the raw FLAGS value of the final read: a result file with the
  decoded `ill` set and FLAGS clear passes; the bench writes both from one read, so no real run has that state.
  `par=chip` is the plan's declaration, checked for pushed bits that follow a parity bit (`par=chip?`, §2.4); a
  program that holds the five command parities as constants, or a plan whose honest function of the command code
  happens to follow the command parity, cannot be told from the plan alone: that needs the firmware source, which
  the judge does not read. r5: the label looks for ONE pushed bit that follows a parity bit over all commands; a
  `src: raw` plan in which the host supplies a parity in two pieces (the command parity of the three commands
  without an address as one pushed bit; half of the address parity) is labelled `par=chip`. No column reads the
  label.

- **No tag, no RF.** The judge sees the logic-level drive signal of the coil. The antenna, the field's decay and
  build-up (Q), the tag's detection thresholds and its timeout tMONO are not modelled; a real front end lengthens
  what the tag sees of a stop, and real readers choose longer stops for that reason. The data-sheet windows are
  applied to the logic signal as if the field followed it at once.
- **No reply path.** The chip never listens: the tag's preamble, read data, default-read stream (EM4305) and block
  or regular read (T55xx) are neither received nor decoded, and nothing checks that a command was accepted. "Reader"
  here means the downlink half; the pause is kept but not used. A reply path would be a second line (the census row
  has one) and Manchester or bi-phase decoding.
- **Host and chip.** With `src: wire` the host hands over every bit, EM4305 parity included (`par=host`); the chip's
  work is the carrier and all timing. The timing numbers themselves may come from the host as fields. A plan could
  carry the listed rows' commands or parities as a table in its program; only blind cases with other commands show
  that it does not.
- EM4305: the pauses rest on typical times and on the delivery data rate RF/32 (a tag set to RF/64 answers twice as
  long); the first field stop and the zero's field-on part are tested at one value each (55 and 18: the only ones the
  data sheet gives); a stop is tested at 14 and 23 only.
- The third-party decoders: see "what it does not give" in §2.5 and §3.5; Read Word, direct access without password
  and AOR are decoded by them as bits only; E18 is outside the em4305 decoder. Their options are set by this
  contract, not left at the defaults (§9 Q-D1-5). Their file starts at COIL's first rise (a file that starts before
  the field is on makes both take its first edge for a gap). The em4305 decoder uses one pair of options for two
  things: for a 0 behind a 1 they bound the stop (14 to 23), for a 0 behind a 0 the field-on part (15 to 24, not the
  data sheet's 16 to under 32): a chip with a field-on part of 25 to 31 periods would be `tim` green and `sig` red;
  the rows use 18. Their readings of the configuration word (EM4305 word 4, T55xx block 0) are compared as they
  print them, not against the data sheets' tables.
- T55xx: only the fixed-bit-length protocol in normal downlink mode; no fast downlink, no reference-pulse protocols,
  no test mode, no single gap (ATA L929-L930: a lone start gap; it has no bit to hand over).
- Carrier: three frequencies (125, 100, 149.25 kHz), not 150.0; C1's 25 ns and `set`'s half period are project
  tolerances. The bench's patience of 100 periods per command is not a specification bound.
- RTL simulation with zero pad delays; gate level and R1 are integration's. One clock (40 MHz).
- The monitor calibration uses a reference reader on another pad (`ui_in[0]`), moved onto COIL in a copy of the
  dump: it calibrates the monitor and the judge, not the chip.

## 6 Coverage of the lists and random held-out rows (r4, r5)

`COVERAGE.md` (next to this file) is written by `test/judges/td_d1/d1cover.py --write` and checked by the offline
tests (a stale file or an uncovered point that no listed reduction takes is a failed test). It holds, per protocol:
the places of the specification model and the fixed dictionary of wrong behaviours generated at each; per point
(one behaviour at one place) the first mandatory row on which the whole judge is red, and the red columns; the
points without such a row, each either "equivalent" (the result of a search of the wrong chip against the right chip
over every row of the model up to a stated bound) or uncovered (counted; with the reduction that takes it and a
witness row); what no row can ask (limits); the reductions with what the script computes for each; the cycles of
every new row. The wrong chips there are generated from the same model the judge was written against: all of them
red shows that the table agrees with itself, not how strong the judge is. r5: the totals are printed for the list
at each FINAL (19, 32 / 28, 34 / 32 rows) against the table as it is now; the power-up points are `bench` (not
showable on this bench, §5), counted apart; the product behind R6 is printed cell by cell (plan x command kind x
place in the run x queued or spaced: which cells have a row, and how many have none).

Random held-out rows (MAIN-DECISIONS addendum 2026-12-23 (6)): `test/judges/td_d1/randrows.py --proto em4305|t55xx
--seed HEX --n N [--max-cycles M] [--out FILE]` draws legal rows of §2.6 / §3.6 (plan, one to three commands, queued
or spaced, every address, word and password over its whole range) and writes a list file the bench runs like the
two lists (the file name must contain the protocol's name); the same seed gives the same bytes on every Python (its
own SHA-256 counter source, pinned by a digest in the offline tests). Every row expects PASS: the generator runs the
judge on the specification model's wave of each row and writes no row that is not green; rows are under 2,000,000
cycles and under the queued-link rule of `COVERAGE.md`. A drawn row averages 1.15 million cycles (EM4305) and 0.9
million (T55xx): at the speeds of §4 about 7 to 10 EM4305 rows and 9 to 13 T55xx rows fit in one hour of simulation
(`--max-cycles 1000000` gives shorter rows and more of them). The seed is fixed by main after this package's FINAL;
the judge side does not run them.

r5: `--draw 2` (the default) draws one to five commands, words that are uniform, sparse or dense (EM4305: runs of 13
and more ones), and shortens a row that is over the cap from its end instead of drawing it again, so that a long
command keeps its place and the chip's own pause behind it (behind a Protect at `em100`, a Write Word at
`em125s23`, a protected write at `t55max`: none of these came out of draw 1); its cap is the lists' own, 2,050,000
cycles. `--draw 1` is the draw of r4: an old seed gives its old rows byte for byte (both pinned by digests in the
offline tests). EM4305 rows have at most three commands under the cap, T55xx rows up to five.

## 9 Points put to main (each built in the reading recommended; nothing waits on them)

**Q-D1-1 to Q-D1-7: accepted by main 2026-12-22, each in the reading built** (the gated carrier made by the chip; a
zero with a long stop grows the bit; the EM4305 pauses as lower bounds at RF/32; parity by the host allowed in the
mandatory rows, `src: raw` optional and reported; the decoder options at the data sheet's bounds, fixed in this
contract; the limit carrier 149.25 kHz; no record to the host). No change of the contract follows.

- **Q-D1-1 (envelope or carrier).** The census cell says "field on/off envelope"; the decoders need edges while the
  field is on (§1.2, `raw/decoder-probe.txt`). (a) Built: COIL is the gated carrier, one line, the chip makes the
  carrier itself. (b) The chip drives the envelope and the judge multiplies it with a carrier before sigrok: the
  third-party decoder would then not see the chip's own signal. Recommended: (a).
- **Q-D1-2 (a zero with a long stop).** (a) Built: 18 periods of field, then the stop of 14 to 23: the bit grows to
  41 periods (§2.3). (b) The bit stays 32 periods and the field-on part shrinks: contradicts EM L547-L548.
  Recommended: (a).
- **Q-D1-3 (EM4305 pauses).** The data sheet gives typical times only and the answer's length depends on the tag's
  data rate. Built: typical times plus the answer at RF/32, as lower bounds (E6). Alternative: no pause rule (then
  nothing of the role's spacing is judged), or RF/64 (answers twice as long: 586, 1,865, 3,466, 2,217 periods).
  Recommended: as built.
- **Q-D1-4 (who makes the EM4305 parity).** Built: the host may (`src: wire`), labelled `par=host`; `src: raw`
  (`par=chip`) is optional and reported, not gated. Alternative: require `par=chip` (the chip has no shift or bit
  test and its parity unit sees only bits that pass the bit engine, LIMITS L4 and L17: a real risk of failing the
  row on a point the census row does not ask for). Recommended: as built; main may ask the firmware author for
  `raw` as a second step.
- **Q-D1-5 (decoder options).** Built: every gap and window option set to the data sheet's bound (§2.5, §3.5),
  because the defaults do not decode the data sheets' own typical values. Alternative: change only the options whose
  default fails on a listed row. Recommended: as built (one rule for all options, and the decoder is then as strict
  as the data sheet where it checks at all).
- **Q-D1-6 (limit carrier 149.25 kHz, not 150).** §1.2. Alternative: 150 kHz with one cycle of NCO jitter, which
  puts single periods outside the tag's range. Recommended: as built.
- **Q-D1-7 (no record to the host).** The role has nothing to report; built: the RX FIFO stays empty. Alternative:
  one "done" record per command (not in any specification). Recommended: as built.
- **Q-D1-8 (the cost of a full pass). Ruled (a) by main 2026-12-22:** the gate stays on all 38 rows of the two
  lists and no row is deleted to save time; iteration runs on the `core-*` subsets; the full lists run as two jobs
  side by side, one per list. The point as it was put: one pass over both lists is about 35 million clock cycles,
  2.9 hours of container time at the speed first measured (§4; up to 4.3 hours on a busy machine). (a) Built: the gate is all 38 rows; iterate on the `core-*`
  subsets, and run the lists as two to four jobs side by side. (b) Take 12 rows out of the gate that repeat what
  other rows already show (EM4305 E03, E04, E06, E07, E10, E13, E16; T55xx T02, T03, T05, T12, T14): every command,
  every pause, both limit carriers, the timing edges and the 10-ones row stay; a pass is then about 23 million
  cycles, 1.9 hours. What goes: the all-zeros and all-ones data words as rows of their own, the spaced (not queued)
  pair of each protocol, the lock-bit and page-1 writes as rows of their own, the queued pair at the shortest T55xx
  timing. Advantage of (a): each of those cases has its own row and its own line in the result; of (b): a third
  less time per pass, for the firmware author and for every formal run. Recommended: (a) for the formal run, since
  the rows exist and the time is paid once; (b) if main's time budget does not allow it. Deleting those lines from
  the two lists is the whole change (the offline test's row count, 19, changes with it).

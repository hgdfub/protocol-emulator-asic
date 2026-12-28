# Tier-C CAN transmit node and WS2812 forwarding pixel profile r2 (W11-JUDGE-C3, 2026-12-22)

This file is the interface between the judge side and the firmware side for two tier-C protocols (tier-C plan
`docs/plans/w11/tierc/PLAN.md`, owner ruling W9-Q35 (a)): what the chip must do on the pins and what the host must
see. It does not fix how (program, configuration; the FIFO word formats are declared by the plan inside the limits
of §2.6 and §3.5). The judge, the peers and the bench are written blind to the firmware (`test/judges/tc_c3/`,
`docs/plans/w11/judge-c3/bench/`). Points put to main are §9; each is implemented in the reading recommended there
and marked where it is used. Changes since r1 (commit 136b32ecb, the text the firmware author started from) are
listed in §8; none of them tightens what the chip must do.



Sources (first-hand; excerpts in `raw/`; `CAN Lnn`, `WSB Lnn`, `WS5 Lnn` = line nn of the excerpt file, `SRD can
Lnnn` / `SRD ws Lnnn` = file line of the decoder source; URLs and sha256 in `raw/sources.txt`):
- Bosch, CAN Specification Version 2.0 (Sep. 1991), Part A (sha256 99358a5...8927): `raw/can20-excerpt.txt`.
  ISO 11898-1 was not read; nothing below rests on it.
- Worldsemi WS2812B data sheet (sha256 670517e...7448), "the B sheet": `raw/ws2812b-excerpt.txt`.
- Worldsemi WS2812B Ver. No. V5 data sheet (sha256 3dd09e9...b31a), "the V5 sheet": `raw/ws2812b-v5-excerpt.txt`.
- Third-party decoders: libsigrokdecode 0.5.3 `can` and `rgb_led_ws281x` (the deb pinned in `env/judge/Dockerfile`,
  sha256 b8d9d06...26fa): `raw/sigrok-can-ws281x-0.5.3.txt`.

## 1 Common to both protocols

- Clock 40 MHz (25 ns); the bench runs core 0 only, host link and plan loading as the G-C bench (`gcrtl.Run.load`,
  unchanged), host model the good A.2.4 host of seed `gcplan.GC_SEED`.
- Times: ns at the pads, from edge 0 (the rising clock edge at which the reset synchronizer releases; adapter.py).
  "Peer time 0" = the host's START frame + 2,000 cycles (50 µs); every peer action of a row is timed from it.
- Pads not named in a protocol's pin table stay quiet: every other `uo_out[0..6]` = 0 and every other `uio_oe` = 0
  from edge 0 to the end (judge column `drv`). `ui_in[4]` (LISTEN) and the unused `ui_in` bits are held 0.
- Hygiene (column `hyg`): FLAGS ILL = 0 and OVERRUN = 0, CHIP_STAT OP_REJ = 0, HIF_ERR = 0, no pad-monitor error
  (X or Z on a judged pad, contention).
- The host never reads the chip to decide what to send (GD-FROZEN §3.1): pushes and pops are timed actions.
- Evidence label (tier C): "named as candidates at design time, firmware written after the freeze".
  Third-party decode: sigrok `can` and `rgb_led_ws281x` (columns `sig`); everything else is spec-derived (named so).
- A tolerance of 1 ns applies to every measured time (the dump has ps resolution; the peers act on whole ns).

## 2 CAN transmit node

### 2.1 Role and scope

| Item | Value | Source |
|---|---|---|
| Role | single-master **transmit node** that checks the ACK slot: the chip sends data frames on a bus where it is the only transmitter; the bench's peer is a receiver that gives or withholds the ACK | GD-FROZEN §3.4 CAN row |
| Frames | CAN 2.0A data frames: 11-bit identifier, 0 to 8 data bytes | CAN L41-L43, L62-L65, L102 |
| The reaction | no dominant ACK slot = acknowledgment error; the chip starts an active error flag (6 dominant bits) **at the next bit** | CAN L298-L300, L304-L306 (the sentence GD-FROZEN marked UNVERIFIED, now read first-hand), L184 |
| The chip's own work | the frame bits from identifier, length and data; the CRC sequence; the bit stuffing; the bit timing; the ACK check; the error flag, error delimiter and intermission; one host record per frame | §2.3-§2.6 |
| Not the chip's | arbitration, reception of frames, remote frames, extended (29-bit) frames, overload frames, bit-error and form-error detection (the chip reads the bus only in its ACK slot and after its error flag), the error counters with error-passive and bus-off, **automatic retransmission** (§9 Q-C3-2: the host queues the frame again) | GD-FROZEN §3.4 ("no arbitration, no receive path beyond its own ACK slot"); §5 |

### 2.2 Pins

| Line | Pad | Drive | Bench |
|---|---|---|---|
| CAN bus (wired-AND: dominant = low, recessive = released) | `uio[0]` | open drain: the chip pulls low for a dominant bit (`uio_oe[0] = 1`, `uio_out[0] = 0`) and releases for a recessive bit (`uio_oe[0] = 0`) | pull-up (tb_host `od_mask` bit 0); the receiver pulls through `peer_pull_r[0]` |

The chip must never drive 1 (`uio_oe = 1` with `uio_out = 1`: contention, column `hyg`); it reads the wired line
(isa §9.7). On a real bus the pad would feed a transceiver's TXD with RXD on the same node; the bench models the bus
as one wired-AND line without transceiver delay (§5). Autonomy declaration (GD-FROZEN §3.1): `peer_inputs` =
`uio_in_0`; `chip_outputs` = `uio_0`; `bit_time_ns` = the row's bit time; `clock_period_ns` = 25.

### 2.3 Frame (what goes on the bus; d = dominant = 0, r = recessive = 1)

| Field | Bits | Value | Source |
|---|---|---|---|
| START OF FRAME | 1 | d | CAN L50-L52 |
| IDENTIFIER | 11 | ID-10 first; the 7 most significant bits never all recessive (the rows keep to it) | CAN L62-L65 |
| RTR | 1 | d (data frame) | CAN L66-L69 |
| reserved r1 (the IDE position of 2.0B), r0 | 2 | d, d | CAN L70-L72 |
| DATA LENGTH CODE | 4 | number of data bytes 0-8, DLC3 first | CAN L74-L102 |
| DATA | 8 x DLC | each byte MSB first | CAN L106-L108 |
| CRC SEQUENCE | 15 | remainder of the destuffed bits START OF FRAME ... DATA (then 15 zeros) divided by x^15+x^14+x^10+x^8+x^7+x^4+x^3+1: shift register initialised to 0, `CRCNXT = NXTBIT xor CRC_RG(14)`, shift left, `xor 0x4599` when CRCNXT; sent bit 14 first | CAN L117-L142 |
| CRC DELIMITER | 1 | r | CAN L144-L146 |
| ACK SLOT | 1 | the transmitter sends r; a receiver that got the frame writes d over it | CAN L147-L158 |
| ACK DELIMITER | 1 | r | CAN L159-L162 |
| END OF FRAME | 7 | r | CAN L163-L165 |
| INTERMISSION | 3 | r; no frame may start in it | CAN L229-L233 |

**Bit stuffing** (CAN L261-L268): in START OF FRAME through CRC SEQUENCE, after five consecutive bits of the same
value in the transmitted stream (stuff bits count) the transmitter inserts one bit of the other value. CRC
DELIMITER, ACK field and END OF FRAME are fixed form, not stuffed. When the last five bits of the stuffed stream up
to the last CRC bit are equal, the stuff bit follows the last CRC bit, before the CRC DELIMITER (reading of
"the frame segments ... and CRC SEQUENCE are coded by the method of bit stuffing"; sigrok 0.5.3 reads it the same
way, SRD can L154-L166; §9 Q-C3-4; row C04).

### 2.4 Bit timing

| Item | Value | Source |
|---|---|---|
| Rates in the rows | **500 kbit/s** (bit time 2,000 ns = 80 cycles; nominal), **1 Mbit/s** (1,000 ns = 40 cycles; the specification's upper limit, TC-3 limit row), 125 kbit/s (8,000 ns = 320 cycles) | CAN L10 ("bitrates up to 1 Mbit/s"); TC-3 |
| Bit time accuracy | mean bit time of a frame within **±0.5 %** of nominal | CAN L503 ("the 0.5% currently possible"); 1.58 % needs the modified protocol (CAN L523) |
| Edges | every edge of the chip's drive within **1 time quantum** of the bench receiver's bit grid (below) | CAN L408-L410 ("An edge is expected to lie within" SYNC_SEG, 1 quantum, L435); the quantum is the bench receiver's, a project choice inside the Part A ranges |
| The bench receiver | 16 quanta per bit (8 at 1 Mbit/s): SYNC_SEG 1, PROP_SEG + PHASE_SEG1 11 (5), PHASE_SEG2 4 (2); sample point **75 %**; resynchronisation jump width 1 quantum; quantum tq = 125 ns at 500 kbit/s and at 1 Mbit/s, 500 ns at 125 kbit/s. Hard synchronisation on the START OF FRAME edge; resynchronisation on every later recessive-to-dominant edge of the chip (CAN L489-L496, L517) | CAN L435-L443 (segment ranges, 8 to 25 quanta), L457 |
| Where a conformant node samples | between **5/9 (55.6 %)** and **24/25 (96 %)** of the bit: sample point = 1 - PHASE_SEG2 / N with PHASE_SEG2 = max(PHASE_SEG1, IPT) >= PHASE_SEG1, PROP_SEG >= 1, N <= 25; earliest with PROP 1, PHASE_SEG1 = PHASE_SEG2 = 8 (N = 18), latest with PHASE_SEG2 = 1, N = 25 | derived from CAN L421-L443 |

"The grid" below: boundary 0 at the frame's START OF FRAME edge; boundary k = anchor + k x bit time; at every later
recessive-to-dominant edge of the chip the anchor moves to that edge (the edge must lie within 1 tq of a boundary).

### 2.5 What the chip must do

| # | Rule | Bound | Source |
|---|---|---|---|
| T1 | the frame fields of §2.3 from the frame's identifier, length and data; RTR, r1, r0 dominant | - | §2.3 |
| T2 | the CRC SEQUENCE of §2.3 | - | CAN L117-L142 |
| T3 | bit stuffing of §2.3, the stuff bit after the last CRC bit included | - | CAN L261-L268 |
| T4 | bit time: every edge of the chip's drive within 1 tq of the grid; the frame's mean bit time (START OF FRAME edge to the chip's last recessive-to-dominant edge of the frame, over the bit count between them) within ±0.5 % | 1 tq; 0.5 % | §2.4 |
| T5 | CRC DELIMITER, ACK SLOT, ACK DELIMITER: the chip sends recessive (it never pulls in them unless T7 applies) and reads the bus once in the ACK SLOT, at a sample point between 5/9 and 24/25 of the slot | - | CAN L147-L162, L421-L423; §2.4 |
| T6 | dominant at its ACK sample: the frame is acknowledged; the chip sends ACK DELIMITER, END OF FRAME and INTERMISSION: it does not pull for 11 bit times after the end of the ACK SLOT; its next START OF FRAME comes no earlier than **11 bit times - 1 tq** after the end of the ACK SLOT on the grid | 11 bits | CAN L159-L165, L229-L233 |
| T7 | recessive at its ACK sample: acknowledgment error; the chip starts an **active error flag at the next bit**: it pulls from the start of the bit after the ACK SLOT (grid boundary ± 1 tq) for **6 bit times** (release 6 bit times after the start, ± 1 tq) | next bit; 6 bits | CAN L298-L300, L304-L306, L184 |
| T8 | after its error flag the chip sends recessive and watches the bus; from the bus going recessive it lets the error delimiter (the first recessive bit and seven more) and the INTERMISSION pass: its next START OF FRAME comes no earlier than **11 bit times - 1 tq** after the recessive edge of the wired bus that ends the flag (the chip's own flag, or a longer one when another node's flag is superposed, 6 to 12 bits) | 8 + 3 bits | CAN L203-L206, L191-L194, L229-L233 |
| T9 | between frames and flags the chip pulls nothing | - | CAN L234-L238 (bus idle) |
| T10 | one host record per frame, after the frame: OK (acknowledged) or NAK (acknowledgment error) | - | §2.6 |

A frame whose words are in the TX FIFO while another frame is on the bus ("queued", rows C10, C11) starts after the
INTERMISSION; the specification says "in the first bit following INTERMISSION" (CAN L236-L238). The judge gates only
the lower bound of T6 / T8 and reports the gap (`gap_bits` in the verdict); a later start is not red (§5).

### 2.6 Host interface: what the host may precompute, what the chip must do

**The chip's own work, per frame: the CRC SEQUENCE, every stuff bit, the fixed-form tail, the ACK decision, the
error flag and the spacing. The host supplies only the frame's identifier, its length and its data bytes, each as a
bit field placed in FIFO words, plus constants that are the same for every frame.** This is enforced by
construction, not by trust:

- The plan does not carry the frames. The **bench** builds every frame's TX FIFO words from the row's frame through
  the plan's `tx_format` (below), which can only place fields (identifier, length, byte count, data bytes) in words,
  scaled by a constant, bit-reversed or inverted. It cannot express a CRC or a stuffed stream.
- One plan serves rows with different frames (the lists name `can500` in 14 rows, `can1000` and `can125` in two
  rows each), so no constant of the plan (program, configuration, `regs`, `prefill`, `actions`) can depend on a
  frame.
- Field `crc` (the bench computes the 15-bit CRC SEQUENCE and hands it to the chip) exists as a declared fallback.
  A plan whose `tx_format` uses it is **red in column `own`** in every row of `lists/can.txt`. If the CRC cannot be
  produced on the chip, say so to main; main may then run the rows with the row option `--crc host`, and every
  result line carries `crc_by=host` (§9 Q-C3-1). Stuffing has no fallback.
- What the host does besides: load program and configuration, START, the pushes below, pops, the final reads.

`tx_format` (JSON, in the plan):

```json
"tx_format": {"head": [WORD, ...], "data": {"per_word": 1, "word": WORD}, "tail": [WORD, ...]}
```

- A frame's words, in push order: the `head` words; then one `data.word` per chunk of `per_word` (1 or 2) data
  bytes, chunk j = 0 ... ceil(n / per_word) - 1 (none when the frame has no data, or when `data` is null); then the
  `tail` words. At most 16 words per frame.
- WORD = a list of PARTs; the word is the bitwise OR of its parts, 16 bits.
- PART = `{"c": CONST}` or `{"f": FIELD, "w": W, "shl": S, "mul": M, "add": A, "rev": 0|1, "inv": 0|1}` (mul 1, add 0,
  rev 0, inv 0, shl 0 when left out; 1 <= W, W + S <= 16): value = (FIELD x M + A) mod 2^W, bit-reversed within W
  bits when rev = 1, complemented within W bits when inv = 1, shifted left by S.
- FIELD: `id` (0-0x7FF), `dlc` (0-8), `n` (number of data bytes, = dlc), `b0` ... `b7` (data byte k, 0 beyond n),
  `crc` (the fallback above); in `data.word` also `d0`, `d1` (the chunk's first and second byte, 0 beyond n), `k`
  (the chunk index j), `last` (1 in the last chunk, else 0).

Pushes (bench, timed, never dependent on what the chip says): frame 1's words at peer time 0; frame k's words at
T(k) = T(k-1) + (L(k-1) + 60) bit times, L = the length of frame k-1's sequence on the bus as the row defines it
(stuffed frame, ACK field, END OF FRAME and INTERMISSION, or the error flag of 6 or 7 bits, the error delimiter and
INTERMISSION). A frame marked `q` is pushed together with the frame before it (queued behind it): its
words go out in the host frame after the previous frame's. A push is repeated (one host XFER frame of at most 8
words after the other, no pause) until the TX FIFO (depth 8) has taken every word (the A.6.8 count of the host
link: flow control, not protocol content) or 300 bit times have passed since the frame's planned push (r1: "up to
6 host frames"; §8); words still not taken then are dropped and reported in column `seq`. Once the peer's patience
(§2.7) has ended the row, nothing more is pushed. `prefill` and `actions` of the plan may push further words that do
not depend on the frame. The chip must not pull the bus before peer time 0 (T9; the receiver listens from then on).

RX FIFO, in order, one record (one word) per frame the chip sent: **OK** when the frame was acknowledged, **NAK**
when it ended in the chip's error flag. No other record. `rx_format`: `{"ok": {"mask": M, "match": V}, "nak":
{"mask": M, "match": V}}`: a popped word w is OK if `w & mask == match` for `ok`, NAK likewise; exactly one class must
match.

### 2.7 The peer (CAN receiver) and the run

- `test/judges/tc_c3/can_peer.py`: a receiver listening on the wired line from peer time 0, with the bit timing of
  §2.4. It takes a falling edge of the bus as a START OF FRAME when the bus has been recessive for at least 10 bit
  times (every start T6 and T8 allow is later than that: at least 10.6 bit times after the end of a late ACK, 10.9
  after a flag; an earlier pull is not received as a frame and is red in `seq`). It destuffs, checks the CRC and
  the fixed-form bits, and at the start of its ACK SLOT acts as the row says for the frame of that number, counted
  over the frames it received (times from the start of the slot on its grid):
  - (no option): ACK, the bus pulled from 0 to 1.00 bit time;
  - `late`: ACK from 0.30 to 1.30 bit times (a receiver's ACK delayed by propagation: dominant over the whole
    sample-point range of §2.4, recessive again before the earliest sample point of the ACK DELIMITER);
  - `glitch`: a pull from 0 to 0.40 bit times only (ends before the earliest sample point: **not** an ACK);
  - `nak`: nothing (the chip is alone on the bus);
  - `nak:eflag`: nothing in the slot, then a pull from 2.00 to 8.00 bit times: the error flag of a receiver that
    found a CRC error, started at the bit after the ACK DELIMITER (CAN L306-L308); with the chip's flag (1.00 to
    7.00) the bus is dominant for 7 bit times.
  A frame with a stuff, CRC or form error (a firmware fault) gets nothing from the peer, neither an ACK nor an
  error flag, whatever the row says, and the peer records why. (A real receiver would send an error flag; the
  bench leaves the chip alone so that its ACK reaction is what the dump shows.)
- Patience: the peer waits for each frame's START OF FRAME up to 300 bit times after that frame's planned push (for
  a queued frame: after the end of the previous sequence). When it runs out the row ends there: the peer is done
  and records `stopped`, column `rc` stays green, column `seq` shows what is missing. This is the bench's patience,
  not a specification bound.
- After the last frame's sequence the bench waits `end_after` cycles (plan, default 4,000), then the final reads.

### 2.8 The plan (JSON; `fw/can/plans/NAME.json`, a name with a `/` is a repository path)

The schema of the first-wave plans (`docs/plans/w11/judge-c2/PROFILE.md` §2.7), loaded the same way, plus
`tx_format`:

```json
{"plan": "NAME", "clk": 25, "words": [16-bit program words of core 0],
 "cfg_bursts": [[ADDR, [values]], ...], "chip_cfg": [[ADDR, [values]], ...], "regs": [[INDEX, VALUE], ...],
 "prefill": [TX FIFO words pushed before START],
 "actions": [{"at": CYCLES, "op": "push", "words": [...]}, {"at": CYCLES, "op": "pop", "n": N}],
 "end_after": 4000, "final_reads": [RA, ...],
 "tx_format": {...}, "rx_format": {"ok": {"mask": M, "match": V}, "nak": {"mask": M, "match": V}}}
```

`at` counts cycles from the host's START. Plans: `can500` (500 kbit/s), `can1000` (1 Mbit/s), `can125`
(125 kbit/s); they should differ only in the rate.

### 2.9 Rows (`lists/can.txt`; expected outcomes derived from §2.3-§2.6 by `can_spec.expect`)

A row: `KEY PLAN FRAME... [--rate KBIT] [--ab A|B] [--crc host] [--want W]`. FRAME = `f:ID:DATA[:OPT...]`, ID three
hex digits, DATA 0 to 16 hex digits (the bytes in bus order), OPT of `nak`, `late`, `glitch`, `eflag` (with `nak`),
`q`. `--rate` 500 (default), 1000 or 125.

| Row | Plan | Frames | Rate | Bus, per frame | RX |
|---|---|---|---|---|---|
| C01-nom | `can500` | f:123:DEADBEEF f:456:01 | 500 | frame + ACK; frame + ACK | OK OK |
| C02-len | `can500` | f:001: f:7EF:0102030405060708 f:2AA:55 | 500 | DLC 0, 8, 1, each acknowledged | OK OK OK |
| C03-stuff | `can500` | f:000:0000000000000000 f:01F:FFFFFFFFFFFFFFFF f:2E9:A0 | 500 | 16 and 15 stuff bits; a stuff bit right after the last data bit | OK OK OK |
| C04-crcstuff | `can500` | f:64C:350D439E f:555:F0F0F83E | 500 | CRC 0x0460: its last five bits are equal, the stuff bit follows the last CRC bit | OK OK |
| C05-nak | `can500` | f:123:DEADBEEF:nak f:123:DEADBEEF | 500 | no ACK: error flag at the next bit, 6 bits; the host queues the frame again; ACK | NAK OK |
| C06-alone | `can500` | f:322:A5:nak f:323:5A:nak f:324:C3:nak | 500 | the node alone on the bus: three error flags | NAK NAK NAK |
| C07-eflag | `can500` | f:123:DEADBEEF:nak:eflag f:456:01:q | 500 | the receiver's error flag superposed: bus dominant 7 bits; the queued frame not before 11 bits after the bus is recessive | NAK OK |
| C08-late | `can500` | f:123:DEADBEEF:late f:456:01 | 500 | ACK from 30 % to 130 %: acknowledged, no error flag | OK OK |
| C09-glitch | `can500` | f:123:DEADBEEF:glitch f:456:01 | 500 | dominant only 0-40 % of the slot: acknowledgment error | NAK OK |
| C10-b2b | `can500` | f:100:1122334455667788 f:101:99:q f:102::q | 500 | three frames queued: END OF FRAME and INTERMISSION between them | OK OK OK |
| C11-b2bnak | `can500` | f:100:11:nak f:101:22:q | 500 | a frame queued behind an error flag: error delimiter and INTERMISSION first | NAK OK |
| C12-fast | `can1000` | f:123:DEADBEEF f:456:01:nak f:7EF:0102030405060708 | 1000 | the limit rate | OK NAK OK |
| C13-fast2 | `can1000` | f:000:00 f:2AA:55:q | 1000 | - | OK OK |
| C14-slow | `can125` | f:123:DEADBEEF f:456:01:nak | 125 | - | OK NAK |
| C15-slow2 | `can125` | f:555:AA55 | 125 | - | OK |
| C16-gl | `can500` | f:123:DEAD f:456:01:nak | 500 | the gate-level row | OK NAK |
| C17-ab-a | `can500` | f:123:DEADBEEF | 500 | autonomy pair, A | OK |
| C18-ab-b | `can500` | f:123:DEADBEEF:nak | 500 | autonomy pair, B | NAK |

- C16-gl is the gate-level row (about 20,000 cycles after START at 40 MHz).
- C17-ab-a / C18-ab-b (GD-FROZEN §3.4 CAN row "ACK slot -> error flag, 1 bit"): one plan, one frame; B differs from
  A only by the receiver withholding the ACK. E = the start of the ACK SLOT (the peer's pull in A); R = the chip's
  first different drive, its error flag at the next bit in B.
- Rates (TC-3): 500 kbit/s nominal; 1 Mbit/s is the specification's limit; whether the chip meets it is what rows
  C12 and C13 measure, not a claim of this file.

### 2.10 Judge columns (`test/judges/tc_c3/can_judge.py`)

| Column | Checks |
|---|---|
| `rc` | harness: host run complete, the peer done without error, **the peer's own drive measured in the dump** (per frame the pull the row asks for, at its place on the grid: 0-1.00, 0.30-1.30, 0-0.40, none, 2.00-8.00 bit times from the ACK SLOT start, ± 1 tq), dump readable |
| `sig` | third party: sigrok `can` 0.5.3 (`nominal_bitrate` = the row's rate, `sample_point` = 75) on the wired bus; per frame, in order: identifier, 'data frame', 'standard frame', reserved bit 0, data length code, every data byte, the CRC sequence value, CRC delimiter 1, 'ACK slot: ACK' or 'NACK', ACK delimiter (1 after an ACK; 0 with the warning 'ACK delimiter must be a recessive bit' under the chip's error flag), end of frame (with the warning 'End of frame (EOF) must be 7 recessive bits' under an error flag), and the stuff bits it removed = expected. sigrok 0.5.3 does **not** check the CRC (SRD can L168-L169): the value it prints is compared with the spec-derived CRC of the fields it printed |
| `seq` | spec-derived: the judge's own receiver (grid of §2.4, destuffing, CRC by the Part A algorithm) on the wired bus: the frames in order with identifier, length, data, CRC, stuff bits, fixed-form bits = the row's; an error flag after exactly the frames the receiver did not acknowledge (whether it did is read from the receiver's own drive over 5/9 to 24/25 of the slot, never from the chip's) and no pull of the chip after an acknowledged frame; no other frame, no other pull; every frame's words taken by the TX FIFO |
| `tim` | spec-derived: T4, T6, T7, T8 |
| `drv` | spec-derived: T5 (no chip pull in CRC DELIMITER, ACK SLOT, ACK DELIMITER, END OF FRAME, INTERMISSION, the error delimiter), T9; the chip never drives 1 on the bus pad (also `hyg`, by the pad monitor); other pads quiet |
| `rx` | the popped RX words through `rx_format` = §2.6 |
| `own` | the plan's `tx_format` is well formed and does not use `crc` (unless the row says `--crc host`) |
| `hyg` | §1 |

## 3 WS2812 forwarding pixel

### 3.1 Role, scope and feasibility

| Item | Value | Source |
|---|---|---|
| Role | one **pixel** of a WS2812B chain: after a reset gap it takes the first 24 bits on DIN as its own colour and reports them to the host; every later bit of the frame it sends on to DOUT, reshaped, until the next reset gap; the bench's peer is the controller | GD-FROZEN §3.4 WS2812 row; WSB L28-L31, L10-L11 |
| Data sheet the role is built to | the B sheet (800 kbit/s, ±150 ns windows, reset above 50 µs); rows are also valid under the V5 sheet wherever the two agree (§3.3) | §9 Q-C3-5 |
| The reaction | bit 25 onward: DIN rise -> DOUT rise within tPLZ = 300 ns | WSB L68-L69; WS5 L72 |
| Not the chip's | the LED outputs (PWM of the colour), power-on behaviour | project scope |

Feasibility at 800 kbit/s, settled with numbers before the bench was built (main's note; isa §1.6, LIMITS L1):

| Quantity | Data sheet | In clock cycles (25 ns) | The chip |
|---|---|---|---|
| bit period | 1,250 ns | 50 | - |
| DIN rise -> DOUT rise | <= 300 ns | <= 12 | 3-4 cycles at the earliest (pad to V 2 cycles, the WAIT retires, the next instruction drives at its edge + 1), 75-100 ns: 8 cycles of margin at RTL; pad delays add a few ns (isa §9.6 estimate, UNVERIFIED until silicon) |
| telling 0 from 1 | T0H <= 550 ns, T1H >= 650 ns (B sheet) | DIN must be sampled between 550 and 650 ns after its rise: the sampling edges 22 to 25 after the first edge that saw DIN high | 4 usable edges |
| a reshaped 0 | T0H 400 ± 150 ns on DOUT | the chip cannot end a 0 before it has seen DIN low: DOUT falls 3 cycles after the deciding sample, so at the earliest 25 edges after the first one; with the DOUT rise d edges after it (3 <= d <= 11), the 0 pulse is 25 - d cycles: 350 ns (d = 11) to 550 ns (d = 3) | a 0 of 400 ns needs the DOUT rise delayed to d = 9 (225-250 ns after the DIN rise): inside the 300 ns |
| a reshaped 1 | T1H 800 ± 150 ns | DOUT falls d + 32 cycles after the first edge; the next DIN rise comes at 50 | 7-15 cycles before the next rise |

So the frozen role is feasible on paper at 800 kbit/s, with one consequence the firmware author should know: the
data-sheet delay bound and a 0 pulse of typical width can only both be met by delaying the DOUT rise to about
150-275 ns. No slower or looser role is proposed. What the RTL bench cannot show (pad delays) is in §5.

### 3.2 Pins

| Line | Pad | Direction | Bench |
|---|---|---|---|
| DIN | `ui_in[0]` (external input 0) | controller -> chip | tb_host `h_lo[0]`, low from time 0 |
| DOUT | `uo_out[4]` | chip -> next pixel, push-pull | read by the judge only |

Autonomy declaration: `peer_inputs` = `ui_in_0`; `chip_outputs` = `uo_out_4`; `bit_time_ns` = the row's bit period
(1,250 unless `--t` says otherwise); `clock_period_ns` = 25.

### 3.3 Timing values of the two data sheets

| Value | B sheet (WSB L80-L85) | V5 sheet (WS5 L85-L89, table re-read from the page image) | Valid under both |
|---|---|---|---|
| T0H | 400 ± 150 ns: 250-550 | 220-380 ns | 250-380 |
| T1H | 800 ± 150 ns: 650-950 | 580 ns-1 µs | 650-950 |
| T0L | 850 ± 150 ns: 700-1,000 | 580 ns-1 µs | 700-1,000 |
| T1L | 450 ± 150 ns: 300-600 | 580 ns-1 µs | **580-600** |
| TH + TL | 1.25 µs ± 600 ns | not stated | - |
| reset (RES) | above 50 µs | above 280 µs | a low of more than 280 µs is a reset under both; a low of at most 1 µs is not |
| tPLZ, DIN -> DOUT | <= 300 ns (CL 15 pF, RL 10 kΩ) | <= 300 ns | <= 300 ns |
| bit order | G7 ... G0, R7 ... R0, B7 ... B0 (WSB L113-L114) | the same (WS5 L103) | - |

The sheets differ on more than the reset time: their T1L windows share only 580-600 ns, narrower than one clock
cycle of the chip, so a DOUT that is valid under both sheets cannot be required of a 25-ns chip (and a pixel that
gives the B sheet's typical 1, 800 / 450 ns, breaks the V5 sheet's T1L). Hence: DOUT is judged against the B sheet;
the controller's DIN is valid under both sheets in row W06 and under the B sheet in the others; every reset gap in
the rows is 300 µs (a reset under both); no row has a low between 1 µs and 280 µs (§9 Q-C3-5).

### 3.4 What the pixel must do

| # | Rule | Bound | Source |
|---|---|---|---|
| P1 | after a reset gap the first 24 bits on DIN are the chip's colour; a bit is 1 when DIN is high for 650 ns or more, 0 when for 550 ns or less | - | WSB L28-L29, L81-L82 |
| P2 | one host record per frame of 24 bits or more: these 24 bits, first bit = G7; no record for a frame that ends before its 24th bit (§9 Q-C3-7) | - | WSB L113-L114 |
| P3 | DOUT stays low from the reset gap through the frame's 24th bit | - | WSB L29-L31, L106-L111 ("first 24 bit" not passed on) |
| P4 | for every later bit of the frame, one pulse on DOUT, rising **more than 0 and at most 300 ns** after the DIN rise of that bit | 300 ns | tPLZ, WSB L68-L69 |
| P5 | the DOUT pulse has the bit's value: high for 250-550 ns for a 0, 650-950 ns for a 1 | B windows | WSB L81-L82 (DOUT is the next pixel's DIN) |
| P6 | reshaped: the DOUT high time is within **75 ns** of the typical value, 325-475 ns for a 0 and 725-875 ns for a 1, whatever DIN's high time inside its window (a **project rule**: half the data-sheet tolerance, so that distortion shrinks from pixel to pixel; the sheet gives no number, §9 Q-C3-6) | 75 ns | WSB L10-L11 ("ensure wave-form distortion not accumulate") |
| P7 | between two forwarded bits DOUT is low for 700-1,000 ns after a 0 and 300-600 ns after a 1 (at the rows' periods of 1,200-1,300 ns this follows from P4-P6 when the delay of P4 does not vary by more than a cycle) | B windows | WSB L83-L84 |
| P8 | a DIN low of 300 µs ends the frame: the next 24 bits are a new colour (P1), DOUT stays low through them. A DIN low of at most 1,000 ns inside a frame never does | reset | WSB L85; WS5 L89, L35 |
| P9 | DOUT has exactly one pulse per forwarded bit and none otherwise | - | P3, P4 |

The delay of P4 is measured on rising edges only; the DOUT fall is the chip's own (P5, P6), not a delayed DIN fall.

### 3.5 Host interface: what the host may precompute, what the chip must do

**The host precomputes nothing and sends nothing during a run: the plan has no frame-dependent word and the bench
pushes no word. The chip itself measures every DIN bit, counts to 24 after a reset gap, detects the reset gap,
forwards and reshapes.** All rows use one plan, `ws`, so no constant of the plan can depend on a row. What the host
does: load program and configuration, START, pops, the final reads.

RX FIFO, in order: one record per frame of 24 bits or more = the frame's first 24 bits. `rx_format`:
`{"words": W, "fields": [{"word": I, "shift": S, "bits": N, "rev": 0|1}, ...]}`: a record is W consecutive popped
words (W = 1 to 3); the 24-bit value is the fields concatenated, first field = the most significant bits (G7
first), field = `(word[I] >> S) & (2^N - 1)`, bit-reversed within N when rev = 1; the N add up to 24; other bits of
the words are ignored. A number of popped words that is not a multiple of W is a finding.

### 3.6 The peer (controller) and the run

- `test/judges/tc_c3/ws_ctrl.py`: drives DIN. Frame 1 starts at peer time 0 + 7 ns (the 7 ns keep DIN edges off the
  chip's clock edges in the rows whose times are multiples of 25 ns; the chip must work at any phase). Bit: high for T0H or T1H, then low
  for T0L or T1L (`--t T0H,T0L,T1H,T1L` in ns, default 400,850,800,450). Between frames DIN is low for the gap,
  measured from the last fall of a frame to the first rise of the next: 300 µs (`--gap US`). After the last frame
  DIN stays low; the peer is done 350 µs after the last fall, then the bench waits `end_after` cycles (plan,
  default 4,000) and does the final reads.
- A frame `x:PIX.PIX...` sends the pixels in order, 24 bits each (hex GGRRBB as on the wire); `/N` cuts the frame
  after its first N bits.
- The controller is open loop. Its own output is checked in every run (column `rc`): the DIN highs and lows
  measured in the dump = the row's, and sigrok `rgb_led_ws281x` on DIN = the row's pixels.

### 3.7 The plan (`fw/ws2812/plans/ws.json`): the §2.8 schema without `tx_format`, with the `rx_format` of §3.5.

### 3.8 Rows (`lists/ws2812.txt`; expected outcomes by `ws_spec.expect`)

A row: `KEY PLAN FRAME... [--t T0H,T0L,T1H,T1L] [--gap US] [--ab A|B] [--want W]`.

| Row | Frames | DIN timing (ns) | Own colour(s) | Forwarded |
|---|---|---|---|---|
| W01-nom | x:112233.445566.778899 | 400,850,800,450 | 112233 | 445566 778899 |
| W02-one | x:A5C3F0 x:0F3C5A | default | A5C3F0, 0F3C5A | nothing |
| W03-vals | x:000000.FFFFFF.000000.FFFFFF x:FFFFFF.000000.800001 | default | 000000, FFFFFF | FFFFFF 000000 FFFFFF; 000000 800001 |
| W04-short | x:112233.445566.778899 | 250,1000,650,600 (shortest highs of the B sheet) | 112233 | 445566 778899 |
| W05-long | x:112233.445566.778899 | 550,700,950,300 (longest highs) | 112233 | 445566 778899 |
| W06-both | x:112233.445566.778899 | 350,900,660,590 (valid under both sheets) | 112233 | 445566 778899 |
| W07-fastp | x:112233.445566.778899 | 400,800,800,400 (period 1,200 ns, 833 kbit/s) | 112233 | 445566 778899 |
| W08-slowp | x:112233.445566.778899 | 400,900,800,500 (period 1,300 ns, 769 kbit/s) | 112233 | 445566 778899 |
| W09-two | x:010203.040506 x:A0B0C0.0D0E0F.102030 | default | 010203, A0B0C0 | 040506; 0D0E0F 102030 |
| W10-chain | x:8 pixels (list file) | default | the first | the other 7 (168 bits) |
| W11-cut | x:112233.445566/30 x:778899.AABBCC | default | 112233, 778899 | the 6 bits 010001; AABBCC |
| W12-part | x:112233/10 x:445566.778899 | default | 445566 (nothing for the 10-bit frame) | 778899 |
| W13-gl | x:112233.445566 x:778899.AABBCC | default | 112233, 778899 | 445566; AABBCC |
| W14-ab-a | x:112233.445566 | default | 112233 | 445566 |
| W15-ab-b | x:112233 | default | 112233 | nothing |

- Rates (TC-3): 800 kbit/s (period 1,250 ns) is the data sheet's rate and the nominal row. W04 and W05 are the edges
  of the B sheet's high-time windows at that period. W07 and W08 move the period: a pixel that regenerates typical
  high times keeps its DOUT low times inside the B windows only for periods of 1,175-1,325 ns (derived from P6 and
  P7), so the rows use 1,200 and 1,300 ns. The chip's limit is what these rows measure.
- W13-gl is the gate-level row (about 35,000 cycles after START).
- W14-ab-a / W15-ab-b (GD-FROZEN §3.4 WS2812 row "bit 25 onward -> DOUT edge"): one plan; B differs from A only by
  the controller stopping after bit 24. E = the DIN rise of bit 25; R = the chip's first different drive, the DOUT
  rise of bit 25 in A.

### 3.9 Judge columns (`test/judges/tc_c3/ws_judge.py`)

| Column | Checks |
|---|---|
| `rc` | harness: run complete, the controller done; **the controller's own output**: DIN highs and lows measured in the dump = the row's timings, the gaps = the row's, and sigrok `rgb_led_ws281x` on DIN = the row's bits and pixels; dump readable |
| `sig` | third party: sigrok `rgb_led_ws281x` 0.5.3 on DOUT: per frame the forwarded bits, a RESET after each frame that forwarded something, and '#rrggbb' for every 24 forwarded bits = expected (the decoder tells 0 from 1 by a duty cycle above 50 % of the bit period, the last bit before a reset by a high time of 625 ns or more, SRD ws L093-L117) |
| `seq` | spec-derived: P3, P9 and the values of the DOUT pulses by the P5 windows = the frame's bits from the 25th on |
| `tim` | spec-derived: P4 (delay), P5 (windows), P7 (lows) |
| `shape` | project rule P6 |
| `drv` | other pads quiet (every `uio_oe` = 0, `uo_out[0-3,5,6]` = 0) |
| `rx` | the popped words through `rx_format` = P2 |
| `hyg` | §1 |

## 4 Silent stub, planted skip, peer calibration, running

`plans/stub-park.json` (one PARK word 0x6500, no configuration; it carries a `tx_format` and an `rx_format` with
the keys of both protocols so that one file serves both benches): every functional row of both lists must be red
(`lists/stub-can.txt`: the rows of `can.txt` with `--want red:seq`; `lists/stub-ws2812.txt`: the rows of
`ws2812.txt` with `--want red:rx`: every row has at least one frame of 24 bits, whose record the stub never gives).
The gate over the lists with one planted skip must say FAIL (gcsum.py `--plant-skip`).

Peer calibration. WS2812: the controller's output is decoded in every run (§3.6, column `rc`). CAN: the receiver
only acts when it is sent frames, so `hostcal:lists/hostcal-can.txt` runs it against a bench-side **reference
transmitter** (`can_peer.RefTx`, written from §2.3-§2.5: sample point 75 %, error flag at the next bit, error
delimiter, intermission) with the silent stub chip; `bench/hostcal_check.py` moves the reference transmitter's
recorded pulls onto the chip's pad in a copy of the dump and requires the full CAN judge (sigrok included) to give
the row's verdict with the reference transmitter's records, after checking that the bus pad in the dump is low
exactly while the two peers say they pulled; one line `C3HOST ok|wrong KEY` per row; not part of the gate. Row
options of this list only: `--sp PERCENT` (the reference transmitter's ACK sample point: 56 and 96 are the ends of
the conformant range, with `late` and `glitch`), `--badcrc INDEX` (that frame is sent with one CRC bit wrong: the
receiver must not acknowledge it; the row wants `red:seq`).

Running (`bench/`): `bm-c3.sh --name N --limit S --memory M --fetch-dir D --commit C -- STEP...` stages commit C
and runs `run-c3.sh` on the build machine (protoemu-judge:w3, priority 2); steps `offline`, `cal`, `list:FILE` (the
protocol from the file name: `can` or `ws2812` in it), `hostcal:FILE`, `gate`. A row's plan is
`fw/can/plans/PLAN.json` or `fw/ws2812/plans/PLAN.json`. Per row one line `GC run=KEY proto=... verdict=...
as_wanted=... fails=...`; at the end `C3RUN SUMMARY ok=N wrong=M`.

What must go red (for a tester who never sees the judge code): a CRC bit or a data bit wrong (`seq`, `sig`); a stuff
bit missing, extra or of the wrong value (`seq`, `sig`); an edge more than 1 tq off the grid or a bit time off by
more than 0.5 % (`tim`); a pull in the ACK SLOT (`drv`); no error flag after a missing ACK, a flag after a good
ACK, a flag starting one bit late or lasting 5 or 7 bits (`seq` / `tim`); a START OF FRAME less than 11 bit times
after the ACK SLOT or after the bus went recessive (`tim`); a wrong or missing record (`rx`); a `tx_format` that
uses `crc` (`own`). WS2812: a DOUT rise more than 300 ns after the DIN rise (`tim`); a forwarded bit of the wrong
value, a missing or extra DOUT pulse, a pulse during the first 24 bits (`seq`, `sig`); a DOUT 0 of 500 ns or a 1 of
700 ns (`shape`); a wrong colour record, a record for a 10-bit frame, no new colour after a reset gap (`rx`).

## 5 Known limits (what the judge does not establish)

- RTL simulation with zero pad delays: the 300-ns bound of P4 and the 1-tq bound of T4 are met or missed at cycle
  resolution; real pad delays (a few ns each way, isa §9.6 estimate) are not in the bench. Gate level and R1 are
  integration's.
- CAN: the bus is one wired-AND pad without a transceiver or cable (no loop delay, no slew); one receiver; one
  transmitter. No arbitration, no second transmitter, no bit-error or form-error injection into the frame body: a
  dominant bit forced into the chip's recessive bits is not a row, because the role has no receive path there
  (GD-FROZEN §3.4). The error counters are not exercised: rows have at most 3 consecutive acknowledgment errors (a
  conformant node stays error active up to 15, CAN L335-L336, L368-L369). The chip does not retransmit by itself
  (§9 Q-C3-2). The upper bound "first bit following INTERMISSION" for a queued frame is reported, not gated.
- CAN: sigrok 0.5.3 does not verify the CRC; the CRC check is spec-derived (the judge's own Part A algorithm,
  compared with sigrok's printed value). The peer never acknowledges a frame it found wrong, so a firmware CRC
  fault shows as `seq` and usually `rx` as well.
- CAN: that the chip, not the host, makes the CRC and the stuff bits rests on §2.6 (the bench builds the words from
  the row through a format that cannot express them, and one plan serves many frames). A plan could still carry a
  table for the particular frames of the rows inside its program; the blind bad cases with other frames close that.
- WS2812: no row has a DIN low between 1 µs and 280 µs, a DIN high between 550 and 650 ns, glitches, or a bit period
  outside 1,200-1,300 ns; the judge does not establish the chip's reset threshold. DOUT is not judged against the
  V5 sheet. P6 is a project rule. One pixel; no chain of chips.
- The A/B autonomy difference of C17/C18 and W14/W15 is not computed here (the rows are judged as ordinary rows).

## 8 Changes since r1 (commit 136b32ecb)

1. §2.6, loosened: a frame's push is repeated until 300 bit times after its planned push, not "up to 6 host
   frames" (six XFER frames are over in 60 to 190 µs, too soon for a frame queued behind a long one at 125 kbit/s).
   Nothing more is pushed once the peer's patience has ended the row.
2. §2.6 / §2.7, made explicit: the receiver listens from peer time 0; it takes a falling edge as a START OF FRAME
   only after 10 recessive bit times; the row's options go by the number of the received frame.
3. §2.7, made explicit: a frame with a stuff, CRC or form error gets neither an ACK nor an error flag from the peer.
4. §2.10, wording: in `seq` the ACK is read from the receiver's own drive; `drv` also names the drive-1 check that §2.2
   puts in `hyg`.
5. §4: the stub plan carries the format keys of both protocols; the hostcal row options `--sp` and `--badcrc`.
6. Main ruled Q-C3-1 to Q-C3-7 in the recommended (built) reading (§9).

No rule T1-T10 or P1-P9, no bound, no row of `lists/can.txt` or `lists/ws2812.txt`, no plan key and no format
changed.

## 9 Points put to main (each implemented in the reading recommended; nothing waits on them)

Main ruled all seven in the recommended reading on 2026-12-22 (the text below is kept as put).

- **Q-C3-1 (who computes the CRC).** (a) The chip (the isa lists CAN CRC-15 among the CRC unit's uses, §6.9.1, and
  §6.8 says CAN stuff bits are inserted by firmware): the contract of §2.6, with `--crc host` as a labelled
  fallback main may switch on if the firmware author shows the CRC cannot be sent with correct stuffing (the CRC
  bits come out of the engine, which firmware cannot read; it has to watch its own line to stuff them). (b) The
  host computes the CRC from the start; only stuffing and the ACK reaction are the chip's. Recommended and built:
  (a).
- **Q-C3-2 (automatic retransmission).** Part A says a corrupted message is retransmitted automatically (CAN
  L251-L254). The chip cannot keep a frame of up to 8 bytes once the words have left the FIFO. (a) The chip
  reports NAK and the host queues the frame again (row C05); labelled in the write-up as the host's part. (b) The
  chip retransmits by itself: not feasible for frames longer than its registers. Recommended and built: (a).
- **Q-C3-3 (error counters).** Not required: the chip is always error active. A conformant node turns error
  passive after 16 consecutive acknowledgment errors; no row goes beyond 3. Recommended: accept, labelled.
- **Q-C3-4 (stuff bit after the last CRC bit).** Read as required when the last five bits are equal (§2.3; sigrok
  agrees). Alternative: no stuff bit there. Row C04 is the only row that depends on it.
- **Q-C3-5 (the two WS2812B sheets).** They also differ on T0H, T1H, T0L and T1L (§3.3). (a) Built: role and DOUT
  per the B sheet; DIN valid under both in W06; reset gaps of 300 µs; no low between 1 µs and 280 µs. (b) DOUT valid
  under both sheets: not possible for a 25-ns chip (T1L 580-600 ns). (c) The V5 sheet only: the 1 of the B sheet
  (800 / 450 ns) is then outside the input windows. Recommended: (a).
- **Q-C3-6 (what "reshaped" means).** The sheets give no DOUT pulse widths. (a) Built: P6, DOUT highs within 75 ns
  of typical whatever the input (gate column `shape`); a chip that copies the DIN widths fails W04 and W05. (b)
  Only the B windows (P5): then "reshaped" is not tested. Recommended: (a).
- **Q-C3-7 (a frame shorter than 24 bits).** The sheets are silent. Built: no record, and the next frame after the
  reset gap is taken whole (row W12). Alternative: leave the row out.

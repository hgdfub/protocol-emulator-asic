# Tier-C profile c1 r1 (W11, role 辛, 2026-12-22): LIN slave publisher and 1-Wire slave — the contract between the judge and the firmware



Revision: r1, then **fix 1** (2026-12-22, after the blind round's finding F1, `docs/plans/w11/blind-c1/STATUS.txt`):
§W5 rows "Reset low" and "Read cut by a reset" (new), §W6 (row name added), §W7 row W10 and the note under the
table (new), §W8 `bits` and `tim` wording, §13 (new). Part L and every other value are as in r1.

This file is what the firmware author gets. It fixes what the chip must do on the line and what the host must see; it
does not fix how (the firmware, its FIFO word formats and its configuration are the firmware author's). The judges, the
peers and the bench that check it are written blind to the firmware (`test/judges/tc_c1/`,
`docs/plans/w11/judge-c1/`). Each protocol is built in the role GD-FROZEN §3.4 froze for it (tier-C plan
`docs/plans/w11/tierc/PLAN.md`, owner W9-Q33 (a) item 1). Open points for main are §12; nothing in §1-§11 waits for them
except the one row named there.

Sources (first-hand; quoted lines in `raw/`, `L<n>` below = line of that excerpt's text file; PDFs not committed):
- **LIN**: LIN Specification Package Revision 2.2A, 2010-12-31 (sha256 e5e1a4ad...8b98, `raw/lin-2.2A-excerpt.txt`).
  Cited as `LIN L<n>`.
- **1-Wire**: Maxim DS18B20 data sheet REV 042208 (sha256 39d191cd...04d8, `raw/ds18b20-excerpt.txt`), cited `DS L<n>`;
  Maxim Application Note 126 (2002-05-30, sha256 36cf841d...4acd, `raw/an126-excerpt.txt`), cited `AN L<n>`.
- Third-party decoders: libsigrokdecode 0.5.3 `uart` + `lin`, `onewire_link` + `onewire_network` (hashes and the lines
  relied on in `raw/sigrok-decoders.txt`).
- Chip limits: `docs/plans/w9/probe/LIMITS.md` §1-§2 (reaction 3-5 cycles, no edge latch, no readable timer); isa §9.7
  (open drain only on `uio`, OD written by the host).

Common to both protocols (as the G-D judges, `docs/plans/w11/judge-smbus/PROFILE.md` §8):
- Clock 40 MHz (25 ns). Core 0 only. The line is an **open-drain `uio` pad with a pull-up** (isa §9.7): the chip pulls
  it low (`uio_oe = 1`, `uio_out = 0`) or releases it (`uio_oe = 0`); it must never drive 1 (contention, column `hyg`).
  No other pad is read by the judge. Avoided as the dispatch asks: `uo_out[0-3,5]` (recorder trace), `ui_in[4]`
  (LISTEN).
- The host never reads the chip to decide what to send (GD-FROZEN §3.1): it loads, prefills, pushes and pops at times
  fixed in the plan, then does the final reads.
- Hygiene (column `hyg`): FLAGS ILL = 0 and OVERRUN = 0, CHIP_STAT OP_REJ = 0, HIF_ERR = 0, no pad contention and no X
  on the line pad (pad monitor).
- Each check is labelled **third-party** (sigrok decoder) or **spec-derived** (the judge author's code from the lines
  cited) or **project rule** (a frozen project value, not a protocol spec).

---------------------------------------------------------------------------------------------------------------------
# Part L: LIN slave publisher (LIN 2.2A)

## L1 Role and scope

| Item | Value | Source |
|---|---|---|
| Role | LIN **slave task, publisher** of unconditional frames: on a header with one of its PIDs it transmits the response (data + checksum); the bench's peer is the master task (and, in some frames, a publisher itself) | GD-FROZEN §3.4 (LIN row, "从机发布者"); LIN L1350-1358 ("The publisher of the unconditional frame (the slave task) shall always provide the response to the header") |
| Published frames | the row's `--pub ID:N[,ID:N]`: one or two frame identifiers, each with its data length N (1..8) | LIN L1266-1268 (1 to 8 bytes, agreed per identifier) |
| Checksum | enhanced (data and PID) for IDs 0-59; **classic** (data only) for ID 0x3D (slave response frame, row L09) | LIN L1288-1303; Table 2.5 example L2225-2254 |
| Bit rate | nominal 19,200 bit/s (T = 52,083.3 ns); limit row 20,000 bit/s (T = 50,000 ns), the top of the spec range | LIN L4661 ("1 to 20 kbit/s"); TC-3 |
| Chip's own bit rate | a slave **without synchronization**: its response bit rate within ±1.5 % of the nominal (FTOL_RES_SLAVE); the chip's 40 MHz clock is exact, so no sync measurement is needed (a firmware may sync, the bound is the same) | LIN L4679-4680 (Table 6.1 Param 2) |
| Master's bit rate in the rows | nominal, or nominal ±0.49 % (`--mdev ±4900` ppm; FTOL_RES_MASTER is "< 0.5 %") | LIN L4678 (Param 1) |
| Not in scope | sleep and wake-up, event-triggered and sporadic frames, diagnostics (transport layer), subscribing (the chip receives no response data), node configuration, LIN 1.x | TC-1; the role is "publisher" |

## L2 Pin and declaration values

| Line | Pad | Drive | Bench |
|---|---|---|---|
| LIN bus (wired-AND; dominant = 0) | `uio[0]` | open drain: pull low = dominant, release = recessive | pull-up (`od_mask` bit 0); the master pulls through the pad model; the chip reads the bus back on the same pad |

This is the logical bus behind a transceiver (TXD and RXD folded into one wired-AND line): the chip sees its own bits
and anybody else's dominant bits on `uio_in[0]`. Declaration (GD-FROZEN §3.1): `peer_inputs` = `uio_in_0`;
`chip_outputs` = `uio_0`; `bit_time_ns` = 52083 (19,200) / 50000 (20,000); `clock_period_ns` = 25.

## L3 What the master sends (the peer; `test/judges/tc_c1/lin_spec.py`)

Per frame slot, all times in the master's bit time T_m = T / (1 + mdev):
- **break**: `brk` T_m dominant (default 13), **break delimiter** `del` T_m recessive (default 1) (LIN L1197-1200,
  "at least 13 nominal bit times of dominant value ... break delimiter ... at least one nominal bit time");
- **sync byte** 0x55 (LIN L1213-1214), then `ibs` T_m recessive (default 0), then the **PID** byte (LIN L1244-1263);
  bytes are start bit (0), 8 data bits LSB first, stop bit (1) (LIN L1174-1176);
- the header is at most THeader_Maximum = 1.4 × 34 T (LIN L1309, L1329): every row's header meets it;
- `m:` frames: the master itself sends the response (data and its checksum) right after the PID's stop bit;
- the **next break** starts TResponse_Maximum(N) + 22 T after the end of the PID's stop bit, N = the slot's data length
  (the published N for a chip PID, the data count for `m:`, else 2), TResponse_Maximum(N) = 1.4 × 10 (N + 1) T
  (LIN L1310, L1330): every compliant response fits; the 22 T of idle let the third-party decoder close the frame
  (`lin/pd.py:121`, two UART idle frames). `idle:B` adds B T of idle.
- The first break starts **2,000 cycles (50 µs) after the host's START** of core 0; after the last slot the bench waits
  `end_after` cycles (plan), then does the final reads.

Frame kinds of the rows (`lists/lin.txt`, the row grammar in §L9):

| Token | On the bus from the master | The chip must | Source |
|---|---|---|---|
| `f:ID=D1,..,DN` (ID published) | header with PID(ID) | transmit D1..DN and the checksum, then release; one OK record | LIN L1350-1358; L1288-1303 |
| `f:ID` (ID not published) | header only; nobody answers | stay silent | LIN L1712-1716; Figure 2.14 L1720-1790 ("Unknown PID ... Quit", L1745) |
| `m:ID=D..` (ID not published) | header and the master's own response | stay silent | as above; LIN L2275-2276 (a frame published by the master) |
| `p:ID^MM` (ID published) | header whose PID is PID(ID) XOR MM, MM touching only the parity bits (0x40, 0x80): a parity error | stay silent (the header is not recognized) | LIN L6003-6004 ("An error in the header results in the header not being recognized and thus, the frame is ignored"); L3206-3208; Figure 2.14 "Unknown PID" L1745 |
| `fb:ID` (ID published) | instead of the break a byte 0x00 with a valid stop bit (9 T dominant), then sync and PID(ID) | stay silent: 9 T is below every allowed break threshold (11 T, or 9.5 T for an accurate slave) | LIN L1201-1204; Table 2.3 L2106 |
| `bs:ID` (ID published) | break, a sync byte 0x54 (not 0x55), PID(ID) | stay silent: no break/sync field sequence was received (§12 Q-C1-1) | LIN L1213-1214, L1712-1716 |
| `col:ID=D..@J.K` (ID published) | header; during the chip's response the peer pulls the bus dominant over data bit K of response byte J (0 = D1, N = checksum) where the chip sends a recessive 1, from 1/16 to 15/16 of that bit cell (bit timing of the chip's own start bit fall, nominal T) | detect the readback mismatch and **abort**: no byte after byte J (it may stop inside byte J or at its end, but never pull a cell where byte J's bit is 1); one ERR record | LIN L1812-1814 ("A mismatch between readback and sent data shall be detected not later than after completion of the byte field containing the mismatch. When a mismatch is detected, the transmission shall be aborted."); Figure 2.14 "Readback not correct ... Error"; §2.7.4 L2066-2075 |

## L4 What the chip's response must look like (judge columns `bits`, `tim`, `csum`, `kauto`)

| Rule | Bound | Kind | Source |
|---|---|---|---|
| Byte format | start bit 0, D LSB first, stop bit 1; the chip's own pull, sampled in each bit cell from 7/16 to 10/16 of T after its start-bit fall, equals the expected bit | spec-derived | LIN L1174-1176; bit sample window LIN L4747-4799 (tEBS 7/16 L4785, tLBS = 10/16 − tBFS L4773) |
| Content | D1..DN of the row, then the checksum: inverted 8-bit sum with carry over PID and data (enhanced), over the data only for 0x3C/0x3D (classic) | spec-derived (column `csum` recomputes it on the decoded bytes) | LIN L1288-1303, L2225-2254 |
| Bit rate | every edge of a chip byte at k T from its start-bit fall within ±(1.5 % of k T + 50 ns); the next start-bit fall at least 10 T (1 − 1.5 %) − 50 ns after the previous one (stop bit) | spec-derived (50 ns = two clock cycles of NCO quantisation) | LIN L4679-4680 (Param 2) |
| Response space | the chip's first start-bit fall **not before the end of the PID's stop bit** (PID start-bit fall + 10 T_m) | spec-derived | LIN L1156-1159 ("Both of them must be non-negative") |
| Response length | end of the checksum's stop bit (its start fall + 10 T) − end of the PID's stop bit ≤ TResponse_Maximum = 1.4 × 10 (N + 1) T | spec-derived | LIN L1310, L1330 |
| Reaction (k_auto) | the chip's first start-bit fall at most **8 T_m after the start of the PID's P1 bit** (PID start fall + 16 T_m; P1 is the cell 8-9 T_m after the start fall), i.e. a response space of at most 6 T_m | **project rule** (GD-FROZEN §3.4 LIN row, k_auto = 8; §12 Q-C1-2) | GD-FROZEN §3.4: "LIN（从机发布者）PID 奇偶位 P1 → 应答首字节起始位, 最早 2" and "在 G-D 下实现必须取早端" |
| Silence | no chip pull outside its own response bytes: not during headers, not in other frames' slots, not after the checksum (or after the aborted byte) | spec-derived | LIN L1712-1716, L1745, L1812-1814 |
| Abort on new break | not exercised (the master never breaks into a response) | — | LIN L1237-1241 |

Not required: break detection faster than the break (the threshold is the firmware's choice between 9.5 and 11 T);
checking the break delimiter (LIN L1204-1205).

## L5 What the host must see (RX content; the word formats are the firmware author's)

RX FIFO, in order: **one record per frame the chip recognized as its own** (a header with one of its PIDs after a valid
break/sync sequence), carrying the received PID byte (8 bits, parity included) and one status (LIN §2.7.4 L2066-2075:
"error_in_response and successful_transfer ... the protected identifier of the last frame recognized by the node"):
- **OK** (successful transfer: the response was transmitted with a correct readback);
- **ERR** (error in response: the transmission was aborted on a readback mismatch, `col:`).
No record for any other frame (other PIDs, `m:` frames, parity errors, fake breaks, bad sync). The plan declares the
word classes (§L8 `rx_format`); a word that matches none or both is a finding.

TX FIFO: for every published response the bytes the host supplies, in the order of the row's published frames. The
word format, how many bytes a word holds, and whether the checksum byte is supplied by the host or computed by the
chip are the firmware author's; the plan carries the encoded words. An aborted response (`col:`) consumes its frame's
data: the next published frame of the row sends the next frame's data.

## L6 Rows (`lists/lin.txt`; expectations derived from §L3-§L5 by `lin_spec.expect`)

Data bytes and checksums (hex; PID per LIN Table 2.4 L2124-2210): ID 0x30 PID F0; 0x31 PID B1; 0x15 PID 55; 0x22 PID
E2; 0x2A PID 6A; 0x3D PID 7D. Checksums: `30: 4A 55` → 6F; `30: FF 7F` → 8F; `31: 01 23 45 67 89 AB CD EF` → 8A;
`31: 10 32 54 76 98 BA DC FE` → 12; `15: 00` → AA; `22: 12 34` (master) → D6; `3D: 10 06 62 01 02 FF FF FF`
(classic) → 84.

| Row | Rate, header | Published | Frames (master) | Chip on the bus | RX |
|---|---|---|---|---|---|
| L01-pub2 (**gate level**) | 19,200 | 30:2 | f:30=4A,55 | 4A 55 6F | OK F0 |
| L02-pub8 | 19,200 | 31:8 | f:31=01..EF | 01 23 45 67 89 AB CD EF 8A | OK B1 |
| L03-pub1 | 19,200 | 15:1 | f:15=00 (PID 0x55 = the sync value) | 00 AA | OK 55 |
| L04-mix | 19,200 | 30:2, 31:8 | f:22; m:22=12,34; f:30=4A,55; f:2A; f:31=10..FE | –; –; 4A 55 6F; –; 10 .. FE 12 | OK F0, OK B1 |
| L05-par | 19,200 | 30:2 | p:30^80 (PID 70); p:30^40 (PID B0); f:30=4A,55 | –; –; 4A 55 6F | OK F0 |
| L06-fbrk | 19,200 | 30:2 | fb:30; f:30=4A,55 | –; 4A 55 6F | OK F0 |
| L07-bsync | 19,200 | 30:2 | bs:30; f:30=4A,55 | –; 4A 55 6F | OK F0 (Q-C1-1) |
| L08-col | 19,200 | 31:8 | col:31=01..EF@1.1; f:31=10..FE | 01, byte 1 aborted (bit 1 forced 0); 10 .. FE 12 | ERR B1, OK B1 |
| L09-diag | 19,200 | 3D:8 | f:3D=10,06,62,01,02,FF,FF,FF | ... 84 (classic) | OK 7D |
| L10-20k | **20,000** | 30:2, 31:8 | f:30=4A,55; f:31=01..EF | 4A 55 6F; 01 .. EF 8A | OK F0, OK B1 |
| L11-slowhdr | 19,200, master −0.49 %, break 18 T, delimiter 4 T, 2 T between sync and PID (header 44 T_m) | 30:2 | f:30=FF,7F; f:30=4A,55 | FF 7F 8F; 4A 55 6F | OK F0, OK F0 |
| L12-fasthdr | 19,200, master +0.49 %, break 13 T, delimiter 1 T | 30:2 | f:30=4A,55; p:30^80; f:30=FF,7F | 4A 55 6F; –; FF 7F 8F | OK F0, OK F0 |

Every row must pass the judge (`--want pass`). L01 is the gate-level row (about 212,000 cycles).

## L7 Judge columns (`test/judges/tc_c1/lin_judge.py`)

| Column | What | Kind |
|---|---|---|
| `rc` | harness: run complete, peer done, the peer's planned frames = the row's, the master's header times inside LIN (break ≥ 13 T_m, delimiter ≥ 1 T_m, header ≤ 1.4 × 34 T, master rate within 0.5 %), pin dump readable | bench check |
| `sig` | sigrok `uart` (rx = bus, nominal baud, 8N1) + `lin` (version 2): per frame the Sync / ID (parity ok or bad) / Data / Checksum annotations = expected, no `error` class row (no "Checksum invalid", no "Sync is not 0x55") except where the row expects one (a collision frame, a bad sync) | **third-party** |
| `bits` | §L4 byte format and content of every chip byte per frame; silence | spec-derived |
| `tim` | §L4 bit rate, response space, response length | spec-derived |
| `csum` | on the sigrok-decoded response bytes: the checksum byte = enhanced / classic sum of the decoded PID and data | spec-derived |
| `kauto` | §L4 reaction bound | project rule |
| `rx` | the popped RX words classified by `rx_format` = the expected records | spec-derived (§L5) |
| `hyg` | common hygiene | bench check |

The decoder closes a frame on two UART idle frames (`lin/pd.py:121`): each stretch of 10 T without a byte inside a
response counts one. A response space above 6 T is already red in `kauto`; inter-byte spaces of 10 T or more
(allowed by LIN within TResponse_Maximum) would cut the third-party decode and turn `sig` red: keep them short.

## L8 Plan (the firmware author's file per row; JSON)

Path: a row names a plan `NAME`, read from `fw/lin/plans/NAME.json` (a name with a `/` is a repository path). One
plan may serve several rows. Keys as the G-D SMBus plan (`docs/plans/w11/judge-smbus/PROFILE.md` §8, loaded by
`gcrtl.Run.load` unchanged):

```json
{
 "plan": "NAME", "clk": 25,
 "words": [16-bit program words of core 0],
 "cfg_bursts": [[ADDR, [16-bit values]], ...], "chip_cfg": [[ADDR, [16-bit values]], ...], "regs": [[INDEX, VALUE], ...],
 "prefill": [TX FIFO words pushed before START],
 "actions": [{"at": CYCLES, "op": "push", "words": [...]}, {"at": CYCLES, "op": "pop", "n": N}],
 "end_after": 4000, "final_reads": [RA, ...],
 "rx_format": {"ok":  {"mask": M, "match": V, "shift": S},
               "err": {"mask": M, "match": V, "shift": S}}
}
```

A popped word `w` is an OK record if `w & mask == match` for `ok`, its PID `(w >> shift) & 0xFF`; ERR likewise.
`actions` are host_if frames at START + `at` cycles (push: XFER with words; pop: XFER asking for up to `n` words).
After the run: READ of each `final_reads` address, FLAGS, the RX FIFO drained, CHIP_STAT, HIF_ERR. The RX content is
every popped word, timed pops first.

Durations for planning (19,200 bit/s, T = 2,083.3 cycles; 20,000: 2,000 cycles): first break at START + 2,000
cycles; nominal header 34 T; slot = header + 14 (N + 1) T + 22 T (`f:`/`m:`/`p:`/`fb:`/`bs:` use N of §L3). The
response of a published frame starts after its header (§L4).

## L9 Row grammar

`KEY PLAN [--baud B] [--mdev PPM] [--brk BITS] [--del BITS] [--ibs BITS] --pub ID:N[,ID:N] FRAME... [--want W] [--gl]`
with FRAME one of `f:ID[=D,..]`, `m:ID=D,..`, `p:ID^MM`, `fb:ID`, `bs:ID`, `col:ID=D,..@J.K`, `idle:BITS` (hex IDs
and bytes). `--gl` marks the gate-level row. `--want pass` (default) or `red:COL` (calibration rows only).

---------------------------------------------------------------------------------------------------------------------
# Part W: 1-Wire slave, standard speed (DS18B20 data sheet, AN126)

## W1 Role and scope

| Item | Value | Source |
|---|---|---|
| Role | 1-Wire **slave** at standard speed, the only slave on the bus; the bench's peer is the bus master | GD-FROZEN §3.4 (1-Wire row, "从机，标准速率，位 = 时隙") |
| Command set (minimal, from the DS18B20 data sheet; this choice is the dispatch's) | ROM commands **Read ROM 0x33**, **Match ROM 0x55**, **Skip ROM 0xCC**; function command **Read Scratchpad 0xBE** | DS L527-569, L600-604; dispatch ("Read ROM 0x33 with the 8-bit CRC at least") |
| ROM code | 64 bits: family code (LSB byte), 48-bit serial, CRC byte; the row gives all 8 bytes (`--rom`), the CRC byte = CRC-8 x^8 + x^5 + x^4 + 1 of the first 7 bytes, LSB first, register initialised to 0 | DS L339-345, L425-447 |
| Scratchpad | 9 bytes (`--sp`), byte 8 = the same CRC of bytes 0-7 | DS L426-430, L600-604 |
| Not in scope | Search ROM 0xF0, Alarm Search 0xEC, Convert T, Write/Copy Scratchpad, Recall E², Read Power Supply, overdrive, parasite power and strong pull-up, more than one slave | the minimal set above |

## W2 Pin and declaration values

| Line | Pad | Drive | Bench |
|---|---|---|---|
| 1-Wire DQ | `uio[1]` | open drain: pull low or release | pull-up (`od_mask` bit 1); the master pulls through the pad model |

Declaration: `peer_inputs` = `uio_in_1`; `chip_outputs` = `uio_1`; `bit_time_ns` = 70000 (the AN126 slot; GD-FROZEN
§3.4 "位 = 时隙"); `clock_period_ns` = 25.

## W3 What the master does (the peer; `test/judges/tc_c1/ow_spec.py`)

Three timing profiles (µs), all inside the DS18B20 AC table (DS L1164-1184):

| | reset low (tRSTL) | presence sample (after release) | first slot after release (tRSTH) | write-1 low (tLOW1) | write-0 low (tLOW0) | read: low, sample | slot, fall to fall |
|---|---|---|---|---|---|---|---|
| `nom` (AN126 Table 2 standard, AN L78-109) | 480 | 70 | 481 | 6 | 60 | 6, 15 | 70 |
| `fast` (spec minimums) | 480 | 70 | 481 | 1 | 60 | 1, 15 | 61 (tSLOT 60 + tREC 1) |
| `slow` (spec maximums) | 960 | 70 | 600 | 14 | 119 | 10, 14 | 150 (tSLOT 120 + tREC 30) |

- tRSTH is 481 µs, not AN126's 480 (J = 410 after I = 70): the third-party decoder's presence window ends at exactly
  480 µs after the release (`onewire_link/pd.py:326`), and a slot falling on that sample is not seen. 481 is inside
  "tRSTH ≥ 480".
- `slow` write-1 low is 14 µs, not 15, and write-0 low 119 µs, not 120: the decoder classifies a low of 15 µs or more
  as a 0 and calls a low of 120 µs or more (below the reset) an error (`onewire_link/pd.py:240-246`,
  LOWR max 15). The chip samples in its window 15-60 µs (DS L918-919).
- Tokens (`lists/onewire.txt`): `rst` (reset pulse and presence window), `w:HH[,HH..]` (write bytes, LSB first, DS
  L474), `r:N` (N read slots), `idle:US`. The first reset starts **2,000 cycles after START**.

## W4 What the chip must do (a slave model, `ow_spec.expect`)

| Event | The chip must | Source |
|---|---|---|
| reset pulse (at any time, also inside a transaction) | answer with a **presence pulse**; record RST; expect a ROM command | DS L520-525, L867-880; Table 3 note 2 L663 ("The master can interrupt the transmission of data at any time by issuing a reset") |
| ROM command 0x33 | send its 64-bit ROM code in the next 64 read slots (LSB of the family code first); then expect a function command | DS L544-548; Figure 11 L680-760 |
| ROM command 0xCC | expect a function command | DS L560-569 |
| ROM command 0x55 + 64 bits | if the 64 bits equal its ROM code: expect a function command; otherwise **wait for the next reset** (no pull in any slot) | DS L549-555 ("all other slaves on the bus will wait for a reset pulse"), Figure 11 "BIT n MATCH? N" |
| any other byte where a ROM command is due (e.g. 0xBE without a ROM command) | wait for the next reset | DS L510-516 ("will not respond if any steps in the sequence are missing or out of order") |
| function command 0xBE | send the 9 scratchpad bytes (byte 0 LSB first) in the next 72 read slots; the master may reset at any time | DS L600-604, L663 |
| a read slot while the chip is not sending | no pull (the bus reads 1); while it receives, a read slot is a write-1 slot (same waveform) | DS L967-975 |

## W5 What the chip's drives must look like (judge columns `bits`, `tim`, `crc`)

| Rule | Bound | Kind | Source |
|---|---|---|---|
| Presence start | the chip's pull starts **15-60 µs** after the master releases the reset (the bus rise) | spec-derived | DS L874-876, AC tPDHIGH L1181 |
| Presence length | **60-240 µs** | spec-derived | DS L875-876, AC tPDLOW L1182 |
| Read 0 | the chip's pull starts after the slot's falling edge and **before the master releases** (the bus never rises inside the slot before the chip's release); the bus stays low until at least **15 µs** after the fall (tRDV) and the chip releases at most **60 µs** after the fall (end of a minimum slot, tSLOT 60) | spec-derived | DS L967-986 ("Output data ... is valid for 15µs after the falling edge"; "will release the bus by the end of the time slot"); AC tSLOT L1174, tRDV L1178 |
| Read 1, write slots | no chip pull | spec-derived | DS L903-919, L977-978 |
| Reset low (fix 1) | from the reset's falling edge to its release the chip pulls nothing: the presence pulse answers the **rising** edge and must not begin before it; no pull while the chip listens, waits for a reset or has nothing left to send. The one exception is the next row | spec-derived | DS L872-876 ("When the DS18B20 detects this rising edge, it waits 15µs to 60µs and then transmits a presence pulse"); L862-865 |
| Read cut by a reset (fix 1) | a reset that comes **while the chip is sending** (after 0x33 or 0xBE, bits still to send, also before the first of them is read) begins like the next read slot: the master pulls the bus low, and at that edge the low that will last 480 µs is the same waveform as a read slot's. If the bit due is **0**, the chip **may** answer that fall with **one read-0 pull**, under the bounds of a read 0 of the row's profile: it starts at or after the fall and before the time at which a read slot's master releases (the read low of §W3: 6 µs `nom`, 1 µs `fast`, 10 µs `slow`), and it is released **15-60 µs** after the fall. The pull is not required (the bus shows nothing of it: the master holds it low). Under that reset still forbidden: a second pull or a pull that starts later (`bits`), a release before 15 µs or after 60 µs (`tim`). If the bit due is 1 the chip pulls nothing | spec-derived | DS L600-604 ("The master may issue a reset to terminate reading at any time"), L663 ("can interrupt the transmission of data at any time by issuing a reset"); L862-865 and L974-979 (the master initiates every slot by pulling the bus low; "After the master initiates the read time slot, the DS18B20 will begin transmitting a 1 or 0"; "will release the bus by the end of the time slot"); L984 (data valid for 15 µs after the falling edge); AC tSLOT L1174, tRDV L1178 |
| Silence | no chip pull before the first reset, between slots, or while it waits for a reset | spec-derived | DS L510-516, L549-555 |
| Content | the bits sent = the ROM code / scratchpad of the row in the order of §W4 | spec-derived | DS L544-548, L600-604 |
| CRC | on the sigrok-decoded bytes: the ROM's byte 7 and the scratchpad's byte 8 = CRC-8 (x^8 + x^5 + x^4 + 1, LSB first, init 0) of the bytes before them (catalogue check value 0xA1 on "123456789", recomputed by the tests) | spec-derived | DS L425-447 |

At exactly 60 µs after the release the third-party decoder reports no presence (`onewire_link/pd.py:258`, the same
sample ends its window): aim inside the bound.

## W6 What the host must see (RX content; the word formats are the firmware author's)

RX FIFO, in order: **RST** for every reset the chip answered with a presence pulse; then **every byte the chip received
where a command was due**: the ROM command byte after each presence, and the function command byte when one was due
(after 0x33's 64 slots, after 0xCC, after a matching 0x55). Not recorded: the 64 bits after 0x55, anything received
while waiting for a reset. Example: `rst w:55 <other ROM> w:BE r:72 rst w:33 r:64` → RST 55 RST 33.

TX FIFO: the ROM code and the scratchpad are host data; when and how the host supplies them (for each Read ROM, Match
ROM and Read Scratchpad the row performs) is the firmware author's, within the rule that the host never reads the chip
to decide. A transaction cut by a reset (rows W06, W10) leaves part of its data unsent: the chip must not send it
later.

## W7 Rows (`lists/onewire.txt`; expectations derived by `ow_spec.expect`)

ROM = `28 A5 3C 96 0F 01 00 7F` (CRC 7F); ROM' = the same with bit 63 flipped (`... 00 FF`). SP = `50 05 4B 46 7F FF 0C
10 1C` (CRC 1C, the DS18B20 power-up content).

| Row | Profile | Master | Chip sends | RX |
|---|---|---|---|---|
| W01-rom (**gate level**) | nom | rst w:33 r:64 | presence, ROM | RST 33 |
| W02-skip | nom | rst w:CC,BE r:72 | presence, SP | RST CC BE |
| W03-match | nom | rst w:55 w:ROM w:BE r:72 | presence, SP | RST 55 BE |
| W04-nomatch | nom | rst w:55 w:ROM' w:BE r:72 rst w:33 r:64 | presence, nothing; presence, ROM | RST 55 RST 33 |
| W05-order | nom | rst w:BE r:16 rst rst w:33 r:64 | presence, nothing; presence; presence, ROM | RST BE RST RST 33 |
| W06-rstmid | nom | rst w:CC,BE r:16 rst w:33 r:64 | presence, SP bytes 0-1; presence, ROM | RST CC BE RST 33 |
| W07-romfn | nom | rst w:33 r:64 w:BE r:72 | presence, ROM, SP | RST 33 BE |
| W08-fast | fast | rst w:CC,BE r:72 rst w:33 r:64 | presence, SP; presence, ROM | RST CC BE RST 33 |
| W09-slow | slow | rst w:55 w:ROM w:BE r:72 | presence, SP | RST 55 BE |
| W10-rstmid0 (fix 1) | nom | rst w:CC,BE r:18 rst w:33 r:64 | presence, SP bits 0-17; presence, ROM | RST CC BE RST 33 |

Every row must pass (`--want pass`). W01 is the gate-level row (about 250,000 cycles).

W06 and W10 are a pair (SP byte 2 = 0x4B = 0100 1011, sent LSB first): W06's second reset comes where scratchpad bit
16, a **1**, is due (no pull under that reset); W10's comes where bit 18, a **0**, is due: the chip may answer that
reset's fall with one read-0 pull (§W5 "Read cut by a reset") and passes with or without it. W10 needs its own plan
`fw/onewire/plans/W10-rstmid0.json` (about 381,000 cycles with the stub's START).

## W8 Judge columns (`test/judges/tc_c1/ow_judge.py`)

| Column | What | Kind |
|---|---|---|
| `rc` | harness: run complete, peer done, the peer's planned slots = the row's, the master's times inside the AC table, pin dump readable | bench check |
| `sig` | sigrok `onewire_link` + `onewire_network`: the network texts (Reset/presence, ROM command, ROM, Data, ROM error data) = expected; no `warnings` row | **third-party** |
| `bits` | §W5 presence, read-0 pulls exactly in the expected slots, silence, content; no pull under a reset low except the one read-0 answer to a reset that cuts a read where a 0 is due (the accepted answers: `info.cut_read0_ns` of verdict.json) | spec-derived |
| `tim` | §W5 presence start and length, read-0 start, hold and release (hold and release also of the read-0 answer to a cutting reset) | spec-derived |
| `crc` | §W5 CRC of the decoded ROM and scratchpad | spec-derived |
| `rx` | popped RX words classified by `rx_format` = the expected records | spec-derived (§W6) |
| `hyg` | common hygiene | bench check |

## W9 Plan and row grammar

Plan: as §L8, path `fw/onewire/plans/NAME.json`, with
`"rx_format": {"byte": {"mask": M, "match": V, "shift": S}, "reset": {"mask": M, "match": V}}` (a byte record's
value `(w >> shift) & 0xFF`). Durations (nom): reset 961 µs (38,440 cycles), slot 70 µs (2,800 cycles), a byte 560 µs.

Rows: `KEY PLAN [--tim nom|fast|slow] [--rom HEX16] [--sp HEX18] TOKEN... [--want W] [--gl]`, TOKEN one of `rst`,
`w:HH[,HH..]`, `w:ROM`, `w:ROM'` (the row's ROM, or with bit 63 flipped), `r:N`, `idle:US`.

---------------------------------------------------------------------------------------------------------------------
## 10 What the chip can and cannot do here (LIMITS.md §1-§2, with the numbers)

- LIN: bit 52 µs = 2,083 cycles; the reaction bound of 6 T after the PID (12,500 cycles) and the readback of one bit
  are far above the 3-5 cycle reaction (L1). Break detection needs a timeout WAIT (L7, L8): 9.5-11 T = 19,800-22,900
  cycles, beyond TR's 2,047 at prescaler 1, so a prescaler or a counting loop.
- 1-Wire: the `fast` read slot gives the chip **1 µs (40 cycles)** from the fall to the master's release to start its
  pull (§W5 read 0): the WAIT on the fall and the pull must be adjacent (L1: 3-5 cycles; L2: no edge latch, so the
  chip must already wait on the fall when it comes: tREC = 1 µs between slots in `fast`). Reset detection needs a
  low longer than any slot (> 120 µs = 4,800 cycles) measured by a timeout WAIT.
- No role the chip clearly cannot meet was found.

## 11 Bench (for the firmware author's runs)

`docs/plans/w11/judge-c1/bench/bm-c1.sh --name N --limit S --memory 2g --fetch-dir D --commit C -- list:lists/lin.txt
list:lists/onewire.txt gate`: one Icarus simulation of `test/host/tb_host.v` (unchanged) per row with the P view of
pin 4d5de8f5, the peer on the line, then the judge; result.json, pins.vcd(.gz), the r4 pin log `pins.txt`,
verdict.json and one `GC run=` line per row; `gate` = `gcsum.py` over the rows, with the planted-skip calibration.
Other steps: `offline` (the judges' tests), `cal` (synthetic runs through sigrok), and the bench calibration lists
`lists/stub-lin.txt`, `lists/stub-onewire.txt` (every row with the silent stub firmware `stub/stub-park.json`, wanted
red in `bits`). A caller in another session sets `C1_STAGE_ROOT` to its own scratch directory (the staged copy).
Measured sizes (simulated cycles): see STATUS.txt.

## 12 Open points for main (the rows do not wait for them, except L07)

- **Q-C1-1** Bad sync byte (`bs:`, row L07). LIN 2.2A defines the sync field as the byte 0x55 (L1213-1214) and starts a
  frame only on "a break/sync field sequence" (L1712-1716); it does not say in so many words what a slave does after a
  break followed by another byte. Options: (a) the chip stays silent (no break/sync sequence was received; the row as
  written; recommended); (b) out of scope: drop L07 (a slave that only uses the sync byte's falling edges for timing
  might answer).
- **Q-C1-2** k_auto as a gate column for LIN (`kauto`, response space ≤ 6 T). It is a project rule (GD-FROZEN §3.4, k_auto
  = 8 for G-D candidates, "在 G-D 下实现必须取早端"), not a LIN requirement (LIN allows up to TResponse_Maximum). Options:
  (a) gate it (recommended: tier C builds G-D candidates in their frozen role, and the R1 replay later uses the same
  bound); (b) record it only. For 1-Wire the same bound holds by the spec itself (read slot ≈ 0, presence ≤ 1 slot).

## 13 Known limits (fix 1): what these judges do not check, and what does

- **`error` set with `complete` true** in result.json: `rc` reads `complete` only. The bench cannot write that pair:
  every path that sets `error` leaves or sets `complete` false (`bench/c1_tests.py`: the `except` of the run body and
  the pin-log write). A result file with both is an edited file, not a run.
- **`info.late` not empty**: recorded, not judged. An entry `[at, cycle]` says the host reached a plan action after
  START + `at` (the plan puts it closer to START or to the action before it than the host's frames allow) and ran it
  at once, at START + `cycle`;
  the order of the actions is kept, their real cycles are in `info.actions`, and no host time comes from the chip.
  The columns judge the run as it ran; a plan whose times the host cannot keep is the firmware author's to mend.
- **A list line whose key is not its row, a run directory under another key**: not seen by the judges or the
  `gate` step, which tie a key to its run by the directory name. Covered on the formal path by the integration
  package's guard **F2 "key = row"** (`docs/plans/w11/integ-bc/`).
- **A pin dump cut before the end of the run**: `rc` asks only for a readable dump. Covered on the formal path by
  the integration package's guard **G3 "dump reaches the bench end"**.

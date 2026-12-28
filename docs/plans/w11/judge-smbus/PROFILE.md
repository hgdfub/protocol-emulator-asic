# SMBus+PEC target profile r2 (W11-J, role 寅, 2026-12-21): the interface between the judge and the firmware

r2 (2026-12-21, main's rulings in `docs/plans/w11/sv/MAIN-DECISIONS.md`, addendum rows fw-smbus / judge-smbus): the
chip ACKs its own address in every case (Receive Byte, an address after a repeated START); the variants without PEC
are in scope (Q-J1 reversed). Added: Receive Byte with and without PEC, Write/Read Byte/Word without PEC, a write
address after a repeated START (§3, §3.2), rows R10-R17 (§9), one bus rule (§3, release before Sr / STOP). Rows
R01-R09, ab-a, ab-b and every r1 rule are unchanged.

This file is what the firmware author gets. It fixes what the chip must do on the bus and what the host must see; it
does not fix how (the firmware, its FIFO word formats and its configuration are the firmware author's). The judge,
the peer master and the bench that check it are written blind to the firmware (`test/judges/gd_smbus/`,
`docs/plans/w11/judge-smbus/`). Main's settlement: `docs/plans/w11/sv/MAIN-DECISIONS.md` (Q-SV2 (a), Q-SV3 (a),
Q-SV4 (a); addendum 2026-12-21). Open points for main are §11; nothing in §1-§10 waits for them.

Sources (first-hand, quoted lines in `raw/smbus-3.3.1-excerpt-judge.txt`, `L<n>` below = line of that text):
- SMBus Specification Version 3.3.1, 20 Oct 2024 (`https://smbus.org/specs/SMBus_3_3_1_20241020.pdf`, re-fetched
  2026-12-21, sha256 9049e11b0100919bf279c9064e85c5dea8be9df7a72e6ad766daa49cd1a409c2, the 2026-09-29 receipt's S2).
- UM10204 Rev. 6 Table 10 for the I2C base (`docs/plans/2026-09-29-facts-i2c-smbus-sigrok/um10204-rev6-excerpt.txt`).
- CRC-8/SMBUS catalogue line (`raw/crc-catalogue.txt`).

## 1 Role and scope

| Item | Value | Source |
|---|---|---|
| Role | SMBus **target** (slave); the bench's peer is the only controller | GD-FROZEN §3.4 line 275 |
| Speed class | 100 kHz class; the peer runs at exactly 100 kHz (bit time 10,000 ns) | Table 2 L823; Q-SV3 (a) |
| Addressing | 7-bit; the chip's address is set by the host (plan, §8) | §6.2; Table 17 L4427-4503 (address chosen outside the reserved ones) |
| Protocols | Write Byte, Write Word, Read Byte, Read Word, Receive Byte, each **with and without PEC** | §6.5.4 Fig. 25-28 (L2183-2228); §6.5.5 Fig. 29-32 (L2229-2283); §6.5.3 Fig. 23, 24 (L2163-2182); §6.4.1 L2026-2027 ("must always be prepared to perform the target transfer with or without a PEC"); r2 |
| Own address | ACKed in every case: after START with Wr or Rd, and after a repeated START with Rd or Wr (§3.2) | L1528-1539; L414-418 |
| Not in the rows | Quick Command, Send Byte, Process Call, block and 32/64-bit protocols, ARP, Host Notify, Alert, general call, tTIMEOUT rows, 400 kHz and 1 MHz classes; the bytes after a write address that follows a repeated START (§3.2) | Q-SV3 (a); §3.2 |

**Command set (project rule; SMBus leaves command codes to the device, §6.5.4 "The first byte ... is the command
code", §6.4.1.3 "after the device has identified the protocol and command").** Command code bit 7 selects the size:
`c[7] = 0` is a byte command (Write Byte / Read Byte), `c[7] = 1` a word command (Write Word / Read Word). Every code
is valid; there is no "invalid command" NACK in the rows. So after the command byte of a write the target knows
where the PEC byte would be: the 2nd byte after the command for a byte command, the 3rd for a word command. Whether
it comes the target learns only from the peer: a write without PEC ends with STOP after the last data byte, a write
with PEC after the PEC byte (§6.4.1.3 L2071-2073: "after the device has identified the protocol and command, it must
accept and check the additional PEC"). On a read the peer asks for the PEC by ACKing the last data byte and declines
it by NACKing that byte (L2074-2076 "respond to additional clocks after the last byte transfer and furnish a PEC";
L1550-1553). Receive Byte has no command code; its data byte comes from the host (§5).

## 2 Pins and declaration values

| Line | Pad | Drive | Chip may | Bench |
|---|---|---|---|---|
| SMBCLK | `uio[2]` | open drain | pull low (`uio_oe[2] = 1`, `uio_out[2] = 0`) or release (`uio_oe[2] = 0`) | pull-up, the peer master pulls through the pad model |
| SMBDAT | `uio[3]` | open drain | same, `uio[3]` | same |

The chip must never drive 1 on either pad (`uio_oe = 1` with `uio_out = 1` is contention, column `hyg`). No other pad
is read by the judge; the host pins (`ui_in[7:5]`, `uo_out[7]`) carry host_if only. For the autonomy declaration
(GD-FROZEN §3.1): `peer_inputs` = `uio_in_2`, `uio_in_3`; `chip_outputs` = `uio_2`, `uio_3`; `bit_time_ns` = 10000
(the judge prints the decoded nominal bit time, receipt rule (3)); `clock_period_ns` = 25.

## 3 What the target must do on the bus (per message)

A message is START ... STOP. "ACK" = the chip pulls SMBDAT low through the high phase of the 9th clock; "NACK" = the
chip leaves SMBDAT released through it (§5.2 L1522-1556).

| Message (from the peer) | The chip must | Spec |
|---|---|---|
| any message to **another** address | NACK the address byte (stay released) and drive neither line until the next START; the peer then sends STOP | §5.2; the peer follows "must generate a STOP" |
| Write Byte with PEC: `S addr+W A cmd A data A PEC A/N P` | ACK address, command and data; **ACK the PEC if it is correct, NACK it if it is wrong** | Fig. 27; §6.4.1 L2026-2030 (NACK "encouraged"; Q-SV2 (a) makes it required here) |
| Write Word with PEC: `S addr+W A cmd A lo A hi A PEC A/N P` | as Write Byte, two data bytes (low first) | Fig. 28 |
| Read Byte with PEC: `S addr+W A cmd A Sr addr+R A data A PEC N P` | ACK address, command and the repeated address; send the data byte (from the host, §5), then the PEC it computed; release SMBDAT after each byte so that the peer can ACK / NACK and STOP | Fig. 30; §6.4.1.3 L2073-2076 ("furnish a PEC") |
| Read Word with PEC: `... Sr addr+R A lo A hi A PEC N P` | as Read Byte, two data bytes (low first) | Fig. 32 |
| Write Byte without PEC: `S addr+W A cmd A data A P` (r2) | ACK address, command and data | Fig. 25 (L2183-2195); §6.4.1 L2026-2027 |
| Write Word without PEC: `S addr+W A cmd A lo A hi A P` (r2) | ACK every byte | Fig. 26 |
| Read Byte without PEC: `S addr+W A cmd A Sr addr+R A data N P` (r2) | ACK address, command and the repeated address; send the data byte; the peer NACKs it: **release SMBDAT, send no PEC** | Fig. 29 (L2229-2244); L1550-1553 |
| Read Word without PEC: `... Sr addr+R A lo A hi N P` (r2) | as Read Byte without PEC, two data bytes (low first) | Fig. 31 |
| Receive Byte with PEC: `S addr+R A data A PEC N P` (r2) | **ACK the address** (the first byte of the message is addr+R); send the data byte (from the host, §5); the peer ACKs it: send the PEC (CRC-8 over addr+R and the data byte, §4) | Fig. 24 (L2174-2182); L1528-1539; §6.4.1.3 L2074-2076 |
| Receive Byte without PEC: `S addr+R A data N P` (r2) | ACK the address; send the data byte; the peer NACKs it: release SMBDAT, send no PEC | Fig. 23 (L2163-2173); L1550-1553 |
| Write after a repeated START: `S addr+W A cmd A Sr addr+W A P` (r2, row R16) | ACK address and command, and **ACK the address after the repeated START**; the peer then sends STOP | L414-418, L1528-1539; §3.2 |

Bytes are MSB first (L1392). The peer ACKs every data byte it reads except the last byte of the message, which it
NACKs: the PEC with PEC (Fig. 24, 30, 32), the last data byte without (Fig. 23, 29, 31). The chip always ACKs its
own address (L1528-1539: "Specifically, being busy with another task or process does not permit a SMBus device to
not acknowledge its own address"). Outside a message (before the first START, between STOP and the next START) the
chip drives neither line.

**Release before a repeated START or STOP (r2, column `bits`).** From the SCL fall that ends the last clock of a
segment (START or Sr up to the next Sr or the STOP) until that Sr or STOP, the chip starts no SMBDAT pull; it may
only end one (the release of its ACK, in time by §6). In particular after a NACK, the peer's on a read or the chip's
own, SMBDAT stays released until the STOP (L1552-1553: "The target-transmitter must release the data line to allow
the controller to generate a STOP condition"; for another address, row 1 of the table). A chip that starts a PEC
after the peer's NACK breaks this rule even when the peer's own low level hides it on the bus.

### 3.2 A write address after a repeated START (row R16)

SMBus has no protocol in which a write address follows a repeated START: the repeated START "is used to switch
from write mode to read mode in a combined format protocol" (L414-416), the combined format repeats the target
address "but with the R/W# set to 1" (L2121-2123), and every Sr in §6.5 is followed by an address with Rd. What the
spec does give: the repeated START "always indicates that an address phase is beginning" (L417-418), so the byte
after it is an address, and the chip must ACK its own address (L1528-1539). The bytes that would follow that
address, and which bytes a PEC would cover (the PEC is "calculated on all the message bytes", L2021-2023, but this is
no message of the spec), are not given: **out of scope**. R16's peer therefore sends STOP right after the ACK of the
repeated address, so no byte the spec leaves open is on the bus. The RX records of that message are not judged
(§5); the message after it in the row is judged in full.

## 4 PEC

CRC-8 with C(x) = x^8 + x^2 + x + 1 (0x07), computed MSB first "in the order of the bits as received" (L2081-2082),
over every byte of the message from the first START, address bytes with their R/W bit included, ACK/NACK and START /
STOP / repeated START excluded (L2021-2023, L2093-2097): initial value 0, no reflection, no final XOR (catalogue
CRC-8/SMBUS, check value 0xF4 for the ASCII string "123456789"; the init value is §11 Q-J2). A received message
with a correct PEC gives a CRC of 0 over all its bytes including the PEC.

Worked example (Write Byte to 0x2A, command 0x21, data 0x5A; long division of M(x)·x^8 by 0x107, bytes 0x54 0x21
0x5A): PEC = 0xB5. Others used by the rows: `54 10 96` -> 0x33; `54 A2 34 12` -> 0xE9; `54 23 55 C3` -> 0x50;
`54 A4 55 78 56` -> 0x99 (the read examples include the repeated address byte 0x55 = 0x2A+R). r2, Receive Byte
(the message is addr+R and the data byte): `55 C3` -> 0x0A (R10), `55 5A` -> 0xCC (R17); R17 also `54 A5 00 FF` ->
0xDF.

## 5 What the host must see (FIFO payload content; the word formats are the firmware author's)

RX FIFO, in order, for every message addressed to the chip:
1. every byte the chip received after an address byte, except the PEC byte: Write Byte `cmd, data`; Write Word
   `cmd, lo, hi` (with or without PEC); Read Byte / Read Word `cmd` (with or without PEC); Receive Byte nothing;
2. then one end record: **OK** (a write whose PEC was correct, a write without PEC, or a read or Receive Byte that
   ended with the peer's NACK and STOP) or **BAD** (a write whose PEC was wrong; §6.4.1 "only process the message if
   the PEC is correct": the host learns it must not use the bytes).

A write after a repeated START (§3.2, R16): its records are not judged. The RX content must begin with the records
of the messages before it and end with those of the messages after it; what lies between is recorded, not judged.

Nothing for a message to another address. No other record (no address byte, no PEC byte, no status words between
messages). The plan declares how to tell byte words from OK and BAD words (§8 `rx_format`); a word that matches none
or more than one class is a finding.

TX FIFO: for every read and every Receive Byte to the chip the chip sends the data bytes the host prefilled, in the
order of the row (§9, low byte first for words; a Receive Byte to another address takes none). The word format and how many bytes a word holds are the firmware author's; the plan carries the
encoded words.

## 6 Timing the target's own drives must meet (judge column `tim`; 100 kHz class)

| Rule | Bound | Source |
|---|---|---|
| Data / ACK valid in time | the chip's last SMBDAT change in an SCL low period is at most **tLOW,MIN − tSU:DAT = 4,450 ns** after the SCL fall, unless the chip itself stretches that low period | Table 2 L830, L832 (a 100 kHz controller may run tLOW = 4.7 µs); §5.3.3 L1725-1726 uses the same interval |
| Data set-up | the last SMBDAT change at least **250 ns** before the SCL rise; in a low period the chip stretched, at least 250 ns before the chip releases SMBCLK | Table 2 L830; UM10204 Rev. 6 Table 10 note [4] (excerpt L2839) |
| Data hold | no SMBDAT change while SMBCLK is high (that would be a START or STOP from a target), and none less than **300 ns** after an SCL fall | Table 2 L829 + Note 2 L858-860 (the transmitter holds until SCL at the device is below VIL,MAX), tF max 300 ns L845; UM10204 Table 10 note [3] (300 ns) |
| Stretch start | the chip may pull SMBCLK only while it is low, starting at most **4,450 ns** after the SCL fall | §5.3.3 L1725-1726 |
| Stretch total | the time the chip alone holds SMBCLK low, summed over one message, at most **25 ms** | tLOW:TEXT, Table 2 L843, Note 5 L877-880 |

Stretching is allowed (§5.3.3) but nothing requires it. tTIMEOUT is not checked (Q-SV3 (a)).

## 7 The peer and the run (what the chip will see)

- Peer master: `Table10I2cMaster` (UM10204 Table 10 Standard-mode values, all inside SMBus Table 2 100 kHz class)
  with the SMBus messages of §3 on top (`test/judges/gd_smbus/smbus_master.py`): SCL low 5,300 ns, high 4,700 ns
  (period 10,000 ns), START hold 4,500 ns, repeated-START set-up 5,000 ns, STOP set-up 4,500 ns, bus free 5,000 ns,
  the peer changes SMBDAT 500 ns after each SCL fall. A chip that stretches lengthens the low phase; the peer counts
  its high time from the observed rise.
- The first START (SMBDAT fall) is **2,000 cycles (50 µs) after the host's START** of core 0; the messages of a row
  follow back to back (bus free 5,000 ns) unless the row has an `idle`.
- After the peer's last STOP the bench waits `end_after` cycles (plan, default 4,000), then does the final reads (§8).
- Durations, for planning pops: one byte with its ACK = 9 clocks = 90 µs; Write Byte with PEC about 375 µs START to
  STOP, Write Word about 465 µs, Read Byte about 480 µs, Read Word about 570 µs (without stretching). Without PEC one
  byte less (about 90 µs shorter). Receive Byte with PEC about 285 µs, without about 195 µs; R16's write after Sr
  about 300 µs.

## 8 The plan (the firmware author's file per row; JSON)

The bench runs core 0 only. Path: a row names a plan `NAME`, read from `fw/smbus/plans/NAME.json` (a name with a `/`
is a repository path). One plan may serve several rows (the A/B pair must share one, §10).

```json
{
 "plan": "NAME",
 "clk": 25,
 "words": [16-bit program words of core 0],
 "cfg_bursts": [[ADDR, [16-bit values]], ...],
 "chip_cfg": [[ADDR, [16-bit values]], ...],
 "regs": [[INDEX, VALUE], ...],
 "prefill": [TX FIFO words pushed before START],
 "actions": [{"at": CYCLES, "op": "push", "words": [...]}, {"at": CYCLES, "op": "pop", "n": N}],
 "end_after": 4000,
 "final_reads": [RA, ...],
 "rx_format": {"byte":    {"mask": M, "match": V, "shift": S},
               "end_ok":  {"mask": M, "match": V},
               "end_bad": {"mask": M, "match": V}}
}
```

- Loading is `gcrtl.Run.load` of the G-C bench, unchanged: bring-up, WPROG `words` to core 0, WCFG unit 0 each
  `cfg_bursts` record (configuration records), WCFG unit 3 each `chip_cfg` record (OSEL etc.), WREG core 0 each
  `regs` entry, HIF_CRC check, the `prefill` pushes, CTRL START.
- `actions`: host_if frames at START + `at` cycles, in `at` order (a push is XFER with words, a pop is XFER asking
  for up to `n` words); the host never reads the chip to decide what to send (GD-FROZEN §3.1). A late action is
  recorded, not refused.
- After the run: READ of each `final_reads` address, then FLAGS, the RX FIFO drained by XFER pops, CHIP_STAT,
  HIF_ERR, and one count snapshot. The RX content (§5) is every popped word, timed pops first, in order.
- `rx_format`: a popped word `w` is a byte if `w & mask == match` for `byte` (the byte is `(w >> shift) & 0xFF`), an
  OK end record or a BAD end record likewise. Exactly one class must match.
- Hygiene the judge requires (column `hyg`): FLAGS ILL = 0 and OVERRUN = 0, CHIP_STAT OP_REJ = 0, HIF_ERR = 0, no
  pad contention or X on `uio[2]`, `uio[3]` (pad monitor).

## 9 Rows (`lists/smbus.txt`; the expected outcome is derived from §3-§5 by `smbus_spec.expect`)

Transactions: `wb:ADDR:CMD:DATA`, `ww:ADDR:CMD:LO:HI`, `rb:ADDR:CMD=DATA`, `rw:ADDR:CMD=LO,HI` (hex), a write may
add `:pec^XX` (the PEC sent is the correct one XOR XX); `idle:NS` waits on the free bus. `--addr` is the chip address
the plan must set. r2: `:nopec` after any of the four (the variant without PEC), `rcv:ADDR=DATA` (Receive Byte with
PEC, the chip sends DATA), `rcv:ADDR=DATA:nopec`, `srw:ADDR:CMD` (the write after a repeated START of §3.2).

| Row | Plan | Chip address | Messages | Chip's answers on the bus | RX content |
|---|---|---|---|---|---|
| R01-wb | `R01-wb` | 0x2A | Write Byte cmd 0x21 data 0x5A | ACK x4 | 21 5A OK |
| R02-ww | `R02-ww` | 0x2A | Write Word cmd 0xA2 data 0x34 0x12 | ACK x5 | A2 34 12 OK |
| R03-rb | `R03-rb` | 0x2A | Read Byte cmd 0x23, chip sends 0xC3 | ACK x3, data C3, PEC 50 | 23 OK |
| R04-rw | `R04-rw` | 0x2A | Read Word cmd 0xA4, chip sends 0x78 0x56 | ACK x3, data 78 56, PEC 99 | A4 OK |
| R05-wbbad | `R05-wbbad` | 0x2A | Write Byte 21/5A with PEC ^ 0x80, then the same with the right PEC | ACK x3 NACK; ACK x4 | 21 5A BAD 21 5A OK |
| R06-wwbad | `R06-wwbad` | 0x2A | Write Word A2/34 12 with PEC ^ 0x10 | ACK x4 NACK | A2 34 12 BAD |
| R07-addr | `R07-addr` | 0x2A | Write Byte to 0x2B (address bit 0 differs), then Write Byte 21/5A to 0x2A | silent; ACK x4 | 21 5A OK |
| R08-addr5b | `R08-addr5b` | 0x5B | Write Byte to 0x2A, then Write Word A2/34 12 to 0x5B | silent; ACK x5 | A2 34 12 OK |
| R09-mix | `R09-mix` | 0x2A | Write Word A5/00 FF; Read Word 85 -> EF BE; Read Byte 06 -> FF; Write Byte 07/00 | all ACK, PECs computed | A5 00 FF OK 85 OK 06 OK 07 00 OK |
| ab-a | `ab` | 0x2A | Write Byte cmd 0x10 data 0x96 (PEC 0x33) | ACK x4 | 10 96 OK |
| ab-b | `ab` | 0x2A | same, B: PEC last bit flipped (0x32) | ACK x3 NACK | 10 96 BAD |
| R10-rcv | `R10-rcv` | 0x2A | Receive Byte with PEC, chip sends 0xC3 | ACK, data C3, PEC 0A | OK |
| R11-rcvnp | `R11-rcvnp` | 0x2A | Receive Byte without PEC, chip sends 0x3C | ACK, data 3C (peer NACKs), released | OK |
| R12-wbnp | `R12-wbnp` | 0x2A | Write Byte cmd 0x21 data 0x5A without PEC | ACK x3 | 21 5A OK |
| R13-wwnp | `R13-wwnp` | 0x2A | Write Word cmd 0xA2 data 0x34 0x12 without PEC | ACK x4 | A2 34 12 OK |
| R14-rbnp | `R14-rbnp` | 0x2A | Read Byte cmd 0x23 without PEC, chip sends 0xC3 | ACK x3, data C3 (peer NACKs), released | 23 OK |
| R15-rwnp | `R15-rwnp` | 0x2A | Read Word cmd 0xA4 without PEC, chip sends 0x78 0x56 | ACK x3, data 78 56 (peer NACKs 56), released | A4 OK |
| R16-srw | `R16-srw` | 0x2A | `S 54 A 21 A Sr 54 A P` (§3.2), then Write Byte 21/5A with PEC | ACK x3; ACK x4 | (not judged), then 21 5A OK |
| R17-mixnp | `R17-mixnp` | 0x2A | Write Byte 07/00 without PEC; Receive Byte 0x5A with PEC; Receive Byte to 0x2B; Write Word A5/00 FF with PEC; Read Byte 06 -> FF without PEC; Receive Byte 0xA5 without PEC | ACK x3; ACK, 5A, PEC CC; silent; ACK x5; ACK x3, FF; ACK, A5 | 07 00 OK OK A5 00 FF OK 06 OK OK |

R09 and R17 have 11 RX records each: the plan must pop during the run (RX FIFO depth, isa §2). Every row must pass the
judge (`--want pass`), the bad-PEC rows and ab-b included. R17's TX bytes in order: 5A, FF, A5.

## 10 A/B perturbation (autonomy, GD-FROZEN §3.1)

Reaction verified: **"PEC last bit -> NACK"** (SMBus 3.3.1 §6.4.1 L2028-2030; Q-SV2 (a)). Runs `ab-a` and `ab-b`:
same plan file (same firmware, configuration, host script and host times), same peer script; B = the peer's PEC
byte with its last bit (bit 0, the 8th bit on the wire) flipped. E = the peer's SMBDAT change for that bit (500 ns
after the 7th SCL fall of the PEC byte); R = the chip's first different drive: in A it pulls SMBDAT for the ACK of
the PEC, in B it does not. GD-FROZEN §3.4 gives 1-1.445 bit times for this reaction (without stretching).
The bench writes the r4 pin log (`pins.txt`, start mark = the host START) for both; `abdiff.py` shows the A/B
stimulus difference (receipt rule (2)).

## 11 Open points for main (the rows above do not wait for them)

Settled (main, MAIN-DECISIONS addendum 2026-12-21): Q-J1 first (a) PEC-only, then reversed: the variants without PEC
are in scope (r2); Q-J2 (a) init 0, no final XOR, catalogue CRC-8/SMBUS cited; Q-J3 (a) hold 300 ns.

- **Q-J5** (r2) The write after a repeated START (§3.2) is judged only up to the ACK of the repeated address; the
  rest is out of scope because the spec defines no such message. Options: (a) as written (recommended: every
  expectation in the row has a spec line); (b) read the repeated START as a new START (the I2C reading; not checked
  first-hand in UM10204 for this profile) and judge `Sr addr+W cmd data PEC P` as a Write Byte whose PEC covers the
  bytes from the Sr on; no SMBus line supports that reading.

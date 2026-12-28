# Tier-C JTAG TAP and SWD target profile r1 (W11-JUDGE-C4, 2026-12-22)

This file is the interface between the judge side and the firmware side for two tier-C protocols (tier-C plan
`docs/plans/w11/tierc/PLAN.md`, owner ruling W9-Q35 (a)): what the chip must do on the pins and what the host must
see. It does not fix how (program, configuration, FIFO word formats are the firmware author's; the plan declares
them, §1.1). The judge, the peers and the bench are written blind to the firmware (`test/judges/tc_c4/`,
`docs/plans/w11/judge-c4/bench/`). Points put to main are §6; each is implemented in the reading marked "r1 uses".
Fix 1 (2026-12-22, §8) added mandatory rows (`COVERAGE.md`) and made the `drv` columns judge the whole dump; no rule
of §2.4, §3.3 or §3.4 and no row of r1 changed. Fix 2 (2026-12-23, §9) added mandatory rows that walk the points of
the two specification models (`COVERAGE.md`, second part) and states the fault model the lists are built for (§5);
no rule, no judge column and no earlier row changed. Repair 3 (2026-12-23, §10, after the third blind round) changed
how the SWD judge's column `sig` gets its expectation (§3.10), made the random-row generator total, set the labels
right that the round showed wrong and prints the measured strength of the lists (§5, `COVERAGE.md`); no rule of
§2.4, §3.3 or §3.4, no row and no list changed.



Sources (first-hand; excerpts with line numbers in `raw/`; `ARM Lnn`, `SSYA Lnn`, `LVTH Lnn` below = line of the
excerpt file, `SRD jtag Lnn` / `SRD swd Lnn` = line of the decoder's `pd.py`; URLs and sha256 in `raw/sources.txt`):
- Arm Debug Interface Architecture Specification ADIv5.0 to ADIv5.2, ARM IHI 0031G (2022; sha256 3c7078c...ffa9):
  chapters B1, B2, B4. `raw/arm-ihi0031g-excerpt.txt`. (GD-FROZEN §3.4 cites issue C; G is a later issue of the
  same specification, allowed by the dispatch.)
- Texas Instruments, IEEE Std 1149.1 (JTAG) Testability Primer, SSYA002C (1997; sha256 e8a4812...9152), the source
  GD-FROZEN §3.4 cites: pp. 3-5 to 3-14. `raw/ti-ssya002c-excerpt.txt`.
- Texas Instruments SN74LVTH18502A data sheet SCBS668C (rev. June 2004; sha256 563c38b...d7e8), "conforms to IEEE
  Standard 1149.1-1990" (LVTH L19-L20): the named device data sheet with a JTAG timing table.
  `raw/ti-sn74lvth18502a-excerpt.txt`. IEEE Std 1149.1 itself was not read: a rule that only the data sheet states
  is marked "LVTH only" (§6 Q-C4-3).
- Third-party decoders: libsigrokdecode 0.5.3 `jtag` and `swd` (the deb pinned in `env/judge/Dockerfile`, sha256
  b8d9d06...26fa), source lines in `raw/sigrok-jtag-swd-0.5.3.txt`.

## 1 Common to both protocols

- Clock 40 MHz (25 ns). Host link and loading as the G-C bench, host model the good A.2.4 host of seed
  `gcplan.GC_SEED`. Times: ns at the pads, from edge 0 (the rising clock edge at which the reset synchronizer
  releases; adapter.py). "Peer time 0" = the host's START frame of core 0 + 2,000 cycles (50 µs); every peer action
  of a row is timed from it.
- Both clocks (TCK, SWCLK) come from the peer; the chip is a slave on a foreign clock. The peer's clock is low at
  peer time 0 and after its last cycle; a row's clock period is `--tck NS` / `--swclk NS` (even, default 1,000 ns),
  high and low half each.
- Pads not named in a protocol's pin table stay quiet: `uo_out[0..6]` = 0 and every other `uio_oe` = 0 from edge 0
  to the end (column `drv`). `ui_in[4]` (LISTEN) and the unused `ui_in` bits are held 0 by the bench.
- Hygiene (column `hyg`): FLAGS ILL = 0 and OVERRUN = 0 of every loaded core, CHIP_STAT OP_REJ = 0, HIF_ERR = 0,
  no pad-monitor error; and the plan rule of §1.2.
- Evidence label (tier C): "named as candidates at design time, firmware written after the freeze". Third-party
  decode: sigrok `jtag` and `swd` (columns `sig`, and for JTAG the peer's own TMS/TDI in `rc`); everything else is
  spec-derived (named so).
- Rates (TC-3): each protocol has rows at a nominal rate (1 MHz), one mandatory limit row at 2 MHz (period 500 ns
  = 20 chip cycles, half 10) and optional rows at 2.5 MHz and 3.33 MHz. The specifications allow far more (TCK up
  to the device's own maximum, 50 MHz for the named device, LVTH L251; SWD gives no rate at all). The chip's own
  limit is what LIMITS.md L1 measured for a slave that answers a foreign clock: an output follows a pad edge 3-5
  cycles later, full duplex up to f_clk/12 = 3.33 MHz (half period 6 cycles, 32 ns of setup left). 2 MHz is the
  judge's choice with margin for the extra per-bit work of these two protocols; the fastest optional row that
  passes is the chip's measured limit (a row, not a spec claim). §6 Q-C4-5.
- Feasibility in numbers (settled before the bench): a bit is 40 chip cycles at 1 MHz, 20 at 2 MHz, 12 at
  3.33 MHz. JTAG: TDO has half a bit from the TCK fall to the next rise (20, 10, 6 cycles) against a reaction of
  3-5 cycles. SWD: the target has one whole bit between the rise that samples Park and the rise at which ACK[0]
  is due (40, 20, 12 cycles) to finish the parity, Stop and Park checks and choose the answer, and half a bit
  from a rise to the fall at which its bit is read. Both roles fit the documented limits at 1 and 2 MHz; 3.33 MHz
  is the documented edge with no cycle to spare, hence optional.

### 1.1 The plan (JSON; `fw/jtag/plans/NAME.json`, `fw/swd/plans/NAME.json`; a name with a `/` is a repository path)

The schema of `docs/plans/w11/judge-c2/PROFILE.md` §2.7, loaded the same way, plus the optional `cores`:

```json
{"plan": "NAME", "clk": 25, "words": [16-bit program words of core 0],
 "cfg_bursts": [[ADDR, [values]], ...], "chip_cfg": [[ADDR, [values]], ...], "regs": [[INDEX, VALUE], ...],
 "cores": [{"core": 1, "words": [...], "cfg_bursts": [...], "regs": [...]}],
 "prefill": [TX FIFO words of core 0 pushed before START],
 "actions": [{"at": CYCLES, "op": "pop", "n": N}],
 "end_after": 4000, "final_reads": [RA, ...], "rx_format": {...}}
```

- `cores` (optional, default none): further cores (1, 2), each loaded like core 0 (WPROG, WCFG bursts, WREG) and
  started before core 0, in list order; core 0's START is the bench's start mark. A program core holds 256 words;
  this is the way to use more. RX records are read from core 0 only.
- `at` counts cycles from core 0's START. After the peer's last cycle the bench waits `end_after` cycles (default
  4,000), then the final reads, FLAGS, the RX drain (everything still in core 0's RX FIFO is popped and judged),
  CHIP_STAT and HIF_ERR. No row of §2.8 / §3.9 produces more than 8 RX words, so a plan without timed pops works
  if the FIFO depth is 8.

### 1.2 What the host may do and what the chip must do itself (both protocols)

The host (the SPI link) loads the program, the configuration and the registers of the plan, pushes `prefill`,
starts the cores, and pops RX words. **That is all**: a plan must not contain a `push` action (column `hyg`
fails a plan with one), and **every row of a protocol's list runs the same plan** (`tap` for JTAG, `dp` for SWD):
one program image, one configuration, one host script for all rows, whatever the peer sends. The host never reads
the chip to decide anything, and it sends nothing during a row. Constants the protocol needs (the IDCODE, the
DPIDR value) are part of the program or of the configuration written before START (`words`, `regs`, `prefill`);
that is the only thing the host "precomputes".

Everything that depends on the peer is the chip's: following the foreign clock, the TAP state machine, the
instruction decode, capture, shift and TDO enable (JTAG); line-reset detection, request decode and its parity,
stop and park checks, the ACK choice, the read data and its parity, the write-data parity check, the CTRL/STAT bits
and the sticky flag (SWD).

## 2 JTAG TAP

### 2.1 Role and scope

| Item | Value | Source |
|---|---|---|
| Role | a test access port (TAP) driven by an external probe (the bench's peer): TMS and TDI sampled on the rising TCK edge, TDO changed on the falling edge | GD-FROZEN §3.4 JTAG row; SSYA L11-L14; LVTH L24-L26 |
| Controller | the 16-state TAP controller, next state by TMS at each TCK rise (§2.3) | SSYA L16-L39 (Fig. 3-3); LVTH L35-L38, L290-L308 (Fig. 1, re-read from the image) |
| Reset | Test-Logic-Reset at power-up without any TCK; from any state by TMS = 1 for five TCK rises | LVTH L42 (power-up), L46-L47; SSYA L46-L49 |
| Instruction register | **4 bits**; Capture-IR loads **0001** (the two least-significant bits are always 01; bits 3-2 are this profile's choice, 00) | SSYA L121-L124; length: main's note in the dispatch (the primer asks for 2 bits or more) |
| Instructions | **BYPASS = 1111** (all ones); **IDCODE = 1110** (the code is the vendor's choice; this profile's); every other code selects the bypass register | SSYA L156-L157, L195-L196 (all ones), L177-L178 (vendor); LVTH L132, L175 ("All others: BYPASS"; LVTH only) |
| Instruction after reset | IDCODE: a data scan right after Test-Logic-Reset reads the identification register | SSYA L132-L136, L206-L210; LVTH L43-L44, L49-L50 |
| Bypass register | 1 bit between TDI and TDO; Capture-DR loads 0 | SSYA L150-L153; LVTH L142, L193 (the 0: LVTH only) |
| Identification register | 32 bits, Capture-DR loads **IDCODE = 0xA5C39001** (bit 0 = 1; manufacturer bits 11-1 = 0, no JEDEC code claimed; part number bits 27-12 = 0x5C39 and version bits 31-28 = 0xA, arbitrary test values) | SSYA L160-L170, L203 (32-bit shift register, structure of Fig. 3-8) |
| Not the chip's | a boundary-scan register and SAMPLE/PRELOAD, EXTEST (codes 0000 etc. select bypass like every unknown code); TRST*; so the chip is a TAP with BYPASS and IDCODE, not an IEEE 1149.1 boundary-scan device | project scope (dispatch); §5 |

### 2.2 Pins

| Line | Pad | Direction | Bench |
|---|---|---|---|
| TCK | `ui_in[0]` (external input 0) | probe -> chip | tb_host `h_lo[0]`, low at time 0 |
| TMS | `ui_in[1]` (external input 1) | probe -> chip | `h_lo[1]` |
| TDI | `ui_in[2]` (external input 2) | probe -> chip | `h_lo[2]` |
| TDO | `uio[0]` (crossbar output with output enable) | chip -> probe | push-pull pad model, bench pull level 1 (`od_mask` bit 0 = 0, `dflt` bit 0 = 1); the bench never drives it |

TDO is push-pull with output enable: while enabled the chip drives both levels (`uio_oe[0] = 1` with the value on
`uio_out[0]`), otherwise `uio_oe[0] = 0` and the probe reads the pull level 1. Autonomy declaration (GD-FROZEN
§3.1): `peer_inputs` = `ui_in_0`, `ui_in_1`, `ui_in_2`; `chip_outputs` = `uio_0`; `bit_time_ns` = the row's TCK
period; `clock_period_ns` = 25.

### 2.3 The controller (LVTH Fig. 1; next state for TMS = 0 / TMS = 1 at a TCK rise)

Test-Logic-Reset: Run-Test/Idle / Test-Logic-Reset. Run-Test/Idle: Run-Test/Idle / Select-DR-Scan.
Select-DR-Scan: Capture-DR / Select-IR-Scan. Select-IR-Scan: Capture-IR / Test-Logic-Reset. For x = DR, IR:
Capture-x: Shift-x / Exit1-x. Shift-x: Shift-x / Exit1-x. Exit1-x: Pause-x / Update-x. Pause-x: Pause-x / Exit2-x.
Exit2-x: Shift-x / Update-x. Update-x: Run-Test/Idle / Select-DR-Scan.

### 2.4 What the TAP must do

| # | Rule | Source |
|---|---|---|
| T1 | Every TCK rise moves the controller by the TMS level at that rise (§2.3), in every state, at every rate and after any stop of TCK (TCK may stand low or high for any time: the minimum frequency is 0) | LVTH L35, L251 |
| T2 | The rise that leaves Capture-IR loads 0001 into the 4-bit instruction shift register; the rise that leaves Capture-DR loads the selected data register: 0 (bypass) or IDCODE | LVTH L92-L95, L64-L68 |
| T3 | Every rise in Shift-IR / Shift-DR (the one that leaves the state included) shifts the selected register one place towards TDO and takes TDI in at the far end; the rise that enters Shift from Capture or Exit2 does not shift | LVTH L77-L80, L100-L103, L119-L123 |
| T4 | TDO is enabled at the first TCK fall after the entry into Shift-IR / Shift-DR, with the register's least-significant bit; it changes at every TCK fall while in Shift; it is released (high impedance) at the first fall after the entry into Exit1-IR / Exit1-DR and stays released in every other state | SSYA L13-L14; LVTH L74-L76, L83-L84, L97-L99, L106-L107 (enable and release: LVTH only) |
| T5 | Pause-IR / Pause-DR suspend a scan without loss: after Exit2 -> Shift the scan goes on with the next bit | LVTH L86-L87, L109-L111 |
| T6 | Update-IR makes the shifted-in instruction the current one (at the fall after the entry; it selects the register of every later data scan); entering Test-Logic-Reset makes IDCODE the current instruction | LVTH L112-L114, L43-L44 |
| T7 | Timing: every change of the chip's TDO drive (enable, value, release) happens while TCK is low, at or after a TCK fall and at least **4 ns** before the next TCK rise (r1 reading (a) of §6 Q-C4-1: the next device's TDI setup, 3.5 ns for the named device; a functional window, not the named device's own TCK-to-TDO delay of 1-9 ns, which the chip cannot meet) | SSYA L13-L14; LVTH L258 (TDI setup), L275-L289 |

Consequences the rows use: a 4-bit instruction scan shifts out 1, 0, 0, 0 (first bit first); a data scan with
IDCODE shifts out the IDCODE least-significant bit first; a data scan with bypass shifts out 0, then the TDI bits
one TCK late; a scan paused after K bits continues with bit K+1; a 0-bit data scan (Capture-DR -> Exit1-DR ->
Update-DR) never enables TDO.

Mandatory rows keep to scans a register of fixed content can serve: instruction scans of exactly 4 bits, IDCODE
scans of at most 32 bits, resets from the data column, and resets out of the instruction column only where the run
of TMS = 1 passes Update-IR with all 4 bits shifted (as in J21-rst-ir). **Optional rows** (marked in the list,
§2.8) need the true shift register: an instruction scan longer than 4 bits (TDO shows the TDI bits 4 TCK late, the
instruction is the last 4 bits), an IDCODE scan longer than 32 bits (TDI 32 TCK late), a reset out of the
instruction column that passes Update-IR with a part-shifted register (J14-opt-irrst) or that leaves from
Capture-IR (a 0-bit scan, J28-opt-rstcap). §6 Q-C4-7.

### 2.5 What the host must see

RX FIFO of core 0, in order: one **IR record** per entry into Update-IR, carrying the 4 bits of the instruction
shift register at that moment (after a 4-bit scan: the 4 TDI bits, first bit = bit 0). Nothing else (no record for
data scans, resets, pauses). `rx_format`: `{"ir": {"mask": M, "match": V, "shift": S}}`: a popped word w is an IR
record if `w & mask == match`, its value is `(w >> shift) & 15`; a word that is not an IR record is a finding.
TX FIFO: unused during a row (§1.2).

### 2.6 The peer (probe) and the run

- `test/judges/tc_c4/jtag_probe.py`: from peer time 0 it gives the row's TCK cycles one after the other. A cycle:
  TMS and TDI are set (at the TCK fall that ends the cycle before; at peer time 0 for the first), half a period
  later TCK rises, half a period later TCK falls. The probe checks nothing; it records TDO just before each rise.
  After the last cycle TCK stays low and TMS, TDI keep their last levels.
- The probe's setup and hold are half a period each (the named device asks 3.5 ns and 1.5 ns, LVTH L258-L266).
- Switches: `sl=K,NS` / `sh=K,NS` on a scan hold TCK low before / high after the rise of data bit K for NS more
  (a stopped clock); on a `rst`, `rti` or `w` step K counts the cycles of the step (fix 1); pauses and early ends
  are TMS sequences (§2.8).
- Durations: a row of §2.8 is 60-200 TCK cycles (at most 0.4 ms with the stops).

### 2.7 The plan: §1.1 with `rx_format` of §2.5. All rows: `fw/jtag/plans/tap.json`.

### 2.8 Rows (`lists/jtag.txt`; expected outcomes derived from §2.3-§2.5 by `jtag_spec.expect`)

Steps, each a run of TCK cycles (TDI = 0 unless given):
- `rst` (5 cycles TMS = 1), `rst:N`; `rti:N` (N cycles TMS = 0); `w:BITS` or `w:BITS/TDI` (one cycle per
  character, TMS = the character of BITS and TDI = the character of TDI, in time order). Each may carry stops
  `:sl=K,NS` / `:sh=K,NS` (§2.6): TCK low NS longer before, or high NS longer after, the rise of the step's K-th cycle.
- `ir:N=HEX`, `dr:N=HEX`: a scan from Run-Test/Idle: TMS 1 (1 more for `ir`), 0, 0 to Shift; N cycles with TDI =
  bit 0, 1, ... of HEX and TMS = 0, the last with TMS = 1 (Exit1); TMS 1 (Update), 0 (Run-Test/Idle).
  Modifiers, `:`-separated: `p=K,M` the K-th data bit (K from 1) is shifted with TMS = 1 (Exit1), then M cycles
  TMS = 0 (Pause), one TMS = 1 (Exit2), one TMS = 0 (Shift again), then the bits after K; `pe=M` after the last
  bit (Exit1) M cycles TMS = 0 (Pause), TMS = 1 (Exit2), TMS = 1 (Update), TMS = 0; `e=sel` leave Update with
  TMS = 1 (Select-DR-Scan; the next scan then starts there, without its first TMS = 1); `sl=K,NS`, `sh=K,NS`
  (§2.6; K from 1).
- Only a scan step (`ir:`, `dr:`) may begin in Select-DR-Scan. The state is entered by `e=sel` or by the last
  cycle of a `w:` step; a `rst`, `rti:` or `w:` step that would begin there is refused by the row parser, and a
  row does not end there. This is a rule of the row language as the parser enforces it (repair 3, the third blind
  round's K1), not a limit of the wire: the same TCK cycles cut so that no `rst`, `rti:` or `w:` step begins in
  Select-DR-Scan (for example as one `w:` step) are a legal row.
- A list line: `KEY PLAN STEP... [--tck NS] [--ab A|B] [--want W]` (`--ab` is a label; PLAN is `tap` in every
  row). Optional rows are in `lists/jtag-opt.txt`.

| Row | Steps | TCK ns | TDO in the scans (first bit first; hex = value read) | RX (IR records) |
|---|---|---|---|---|
| J01-id | rst rti:1 dr:32=00000000 | 1000 | A5C39001 | (none) |
| J02-pwr | rti:2 dr:32=FFFFFFFF | 1000 | A5C39001 (no reset before: power-up state) | (none) |
| J03-ir | rst rti:1 ir:4=F dr:8=A5 ir:4=E dr:32=00000000 | 1000 | IR 1; bypass 0 then A5's bits 0-6 (4A); IR 1; A5C39001 | F E |
| J04-unk | rst rti:1 ir:4=0 dr:5=1B ir:4=5 dr:5=0E ir:4=8 dr:3=5 ir:4=E dr:32=00000000 | 1000 | bypass after 0000, 0101, 1000; then A5C39001 | 0 5 8 E |
| J05-pause | rst rti:1 dr:32=00000000:p=13,3 ir:4=F:p=2,1 dr:9=155:p=4,2 ir:4=E:pe=2 dr:32=00000000:pe=1 | 1000 | A5C39001 in two parts; IR 1; bypass; IR 1; A5C39001 | F E |
| J06-walk | rst rti:3 w:10110 w:111 rti:1 dr:16=0000 ir:4=F:e=sel dr:4=9:e=sel ir:4=E:e=sel dr:32=00000000 w:111 rst:7 rti:1 dr:32=00000000 | 1000 | 0-bit data scan (no TDO); Select-IR -> reset; 9001; IR 1; bypass; IR 1; A5C39001; A5C39001 | F E |
| J07-rst | rst rti:1 ir:4=F dr:4=3 w:1000 rst rti:1 dr:32=00000000 ir:4=F w:100010 rst rti:1 dr:32=00000000 | 1000 | reset out of Shift-DR and out of Pause-DR: IDCODE is the instruction again | F F |
| J08-stop | rst rti:1 ir:4=F dr:12=ABC:sl=5,50000:sh=9,20000 ir:4=E dr:32=00000000:sl=17,30000 | 1000 | as without the stops | F E |
| J09-fast | rst rti:1 ir:4=F dr:8=A5 ir:4=E dr:32=00000000:p=16,1 ir:4=3 dr:6=2D | 500 | limit row (2 MHz) | F E 3 |
| J10-gl | rst rti:1 ir:4=F dr:6=2D ir:4=E dr:32=00000000 | 1000 | gate-level row | F E |
| J11-ab-a | rst rti:1 ir:4=F dr:8=5A | 1000 | bypass: 0 then 5A's bits 0-6 | F |
| J12-ab-b | rst rti:1 ir:4=F dr:8=7A | 1000 | B: TDI bit 5 differs; TDO differs one TCK later | F |
| J13-opt-thru | rst rti:1 ir:8=AF dr:6=15 ir:4=E dr:40=5AC3F00F12 (optional) | 1000 | IR 1 then F's bits; instruction A (bypass); A5C39001 then TDI's first 8 bits | A E |
| J14-opt-irrst | rst rti:1 ir:4=F w:11000/00001 w:1/1 rst rti:1 dr:32=00000000 (optional) | 1000 | reset out of Shift-IR after 2 shifts with TDI = 1: Update-IR sees 1100 (0001 -> 1000 -> 1100); then IDCODE again | F C |
| J15-opt-2m5 | as J09 (optional) | 400 | 2.5 MHz | F E 3 |
| J16-opt-3m3 | as J09 (optional) | 300 | 3.33 MHz | F E 3 |

Rows added by fix 1 (mandatory unless marked; the classes each row carries: `COVERAGE.md`):

| Row | Steps | TCK ns | What the row puts on the wire | RX (IR records) |
|---|---|---|---|---|
| J17-codes-a | rst rti:1 ir:4=0 dr:5=1B rst rti:1 ir:4=1 dr:5=0E rst rti:1 ir:4=2 dr:5=15 rst rti:1 ir:4=3 dr:5=1B rst rti:1 ir:4=4 dr:5=0D rst rti:1 ir:4=5 dr:5=16 rst rti:1 ir:4=6 dr:5=0B | 1000 | codes 0000-0110, each right after a reset (IDCODE current): every data scan is a bypass scan | 0 1 2 3 4 5 6 |
| J18-codes-b | rst rti:1 ir:4=7 dr:5=1B rst rti:1 ir:4=8 dr:5=0E rst rti:1 ir:4=9 dr:5=15 rst rti:1 ir:4=A dr:5=1B rst rti:1 ir:4=B dr:5=0D rst rti:1 ir:4=C dr:5=16 rst rti:1 ir:4=D dr:5=0B | 1000 | codes 0111-1101, the same | 7 8 9 A B C D |
| J19-rst-dr-a | rst rti:1 ir:4=F w:11111 rti:1 dr:8=FF ir:4=F w:111111 rti:1 dr:8=FF ir:4=F w:1011111 rti:1 dr:8=FF ir:4=F w:10011111 rti:1 dr:8=FF ir:4=F w:100111111 rti:1 dr:8=FF | 1000 | BYPASS loaded, then five rises with TMS = 1 that begin in Run-Test/Idle, Select-DR-Scan, Capture-DR, Shift-DR, Exit1-DR: IDCODE (01) each time | F F F F F |
| J20-rst-dr-b | rst rti:1 ir:4=F w:1001011111 rti:1 dr:8=FF ir:4=F w:10010111111 rti:1 dr:8=FF ir:4=F w:1001111111 rti:1 dr:8=FF ir:4=F w:1111111 rti:1 dr:8=FF | 1000 | the same from Pause-DR, Exit2-DR, Update-DR, Select-IR-Scan | F F F F |
| J21-rst-ir | rst rti:1 w:110000011111/000011110000 rti:1 dr:8=FF w:1100000111111/0000111100000 rti:1 dr:8=FF w:11000001011111/00001111000000 rti:1 dr:8=FF w:110000010111111/000011110000000 rti:1 dr:8=FF w:11000001111111/00001111000000 rti:1 dr:8=FF | 1000 | an instruction scan of F (exactly 4 bits) whose last part is five rises with TMS = 1 that begin in Shift-IR (3 bits shifted), Exit1-IR, Pause-IR, Exit2-IR, Update-IR: IDCODE (01) each time | F F F F F |
| J22-cap1 | rst rti:2 w:1101010000110/0000000111100 w:10101000000110/00000010110100 w:1101010000110/0000000011100 w:1010100000000000000000000000000000000110 | 1000 | Capture left with TMS = 1, then Pause, Exit2, Shift: IR 1; bypass 0 then the TDI bits; IR 1; A5C39001 | F E |
| J23-keep | rst rti:1 ir:4=F dr:5=15 dr:6=2B:pe=2 rti:3 dr:1=1 dr:4=9 ir:4=E dr:32=00000000 dr:1=0 dr:16=FFFF dr:32=FFFFFFFF | 1000 | two and more data scans after one instruction scan; a bypass scan ended through Pause (pe); scans of one bit; a second IDCODE scan | F E |
| J24-stops | rst:sh=5,7000 rti:1:sh=1,7000:sl=1,10000 w:1100001010111000010100111/0000111000100001010001100:sh=1,7000:sl=1,10000:sh=2,7000:sl=2,10000:sh=3,7000:sl=3,10000:sh=4,7000:sl=4,10000:sl=5,10000:sh=7,7000:sh=8,7000:sl=8,10000:sh=9,7000:sl=9,10000:sl=10,10000:sh=12,7000:sl=13,10000:sh=14,7000:sh=15,7000:sl=15,10000:sl=16,10000:sh=18,7000:sh=19,7000:sl=19,10000:sh=20,7000:sl=20,10000:sl=21,10000:sh=24,7000:sl=25,10000 ir:4=E dr:32=00000000 | 1000 | TCK stopped low (10 us) before a rise that leaves, and high (7 us) after a rise that enters, each of the 16 states; as without the stops | F E |
| J25-fast-pause | rst rti:1 dr:32=00000000:p=13,3 ir:4=F:p=2,1 dr:9=155:p=4,2 ir:4=E:pe=2 dr:32=00000000:pe=1 | 500 | the steps of J05-pause at the limit rate (2 MHz) | F E |
| J26-fast-walk | rst rti:3 w:10110 w:111 rti:1 dr:16=0000 ir:4=F:e=sel dr:4=9:e=sel ir:4=E:e=sel dr:32=00000000 w:111 rst:7 rti:1 dr:32=00000000 | 500 | the steps of J06-walk at the limit rate | F E |
| J27-fast-cap1 | rst rti:2 w:1101010000110/0000000111100 w:10101000000110/00000010110100 w:1101010000110/0000000011100 w:1010100000000000000000000000000000000110 | 500 | the steps of J22-cap1 at the limit rate | F E |
| J29-codes-pe-a | rst rti:1 ir:4=0:pe=1 dr:5=1B rst rti:1 ir:4=1:pe=1 dr:5=0E rst rti:1 ir:4=2:pe=1 dr:5=15 rst rti:1 ir:4=3:pe=1 dr:5=1B rst rti:1 ir:4=4:pe=1 dr:5=0D rst rti:1 ir:4=5:pe=1 dr:5=16 rst rti:1 ir:4=6:pe=1 dr:5=0B rst rti:1 ir:4=7:pe=1 dr:5=13 | 1000 | codes 0000-0111, each right after a reset, Update-IR entered from Exit2-IR (through Pause-IR): every data scan is a bypass scan | 0 1 2 3 4 5 6 7 |
| J30-codes-pe-b | rst rti:1 ir:4=8:pe=1 dr:5=1B rst rti:1 ir:4=9:pe=1 dr:5=0E rst rti:1 ir:4=A:pe=1 dr:5=15 rst rti:1 ir:4=B:pe=1 dr:5=1B rst rti:1 ir:4=C:pe=1 dr:5=0D rst rti:1 ir:4=D:pe=1 dr:5=16 rst rti:1 ir:4=F:pe=1 dr:5=0B | 1000 | codes 1000-1101 and 1111, the same | 8 9 A B C D F |
| J28-opt-rstcap | rst rti:1 ir:4=F w:11011111 rti:1 dr:8=FF | 1000 | (optional) five rises with TMS = 1 from Capture-IR: a 0-bit instruction scan, Update-IR sees 0001; then IDCODE | F 1 |

Rows added by fix 2 (§9; mandatory, each walk at 1 MHz and at 2 MHz; the steps are in the list: walks written with
`rst`, `rti` and `w`, built by `raw/fix2/jbuild.py` from the points of `COVERAGE.md`, second part):

| Row | Steps | TCK ns | What the row puts on the wire | RX (IR records) |
|---|---|---|---|---|
| J31-walk1 | `lists/jtag.txt` | 1000 | 607 cycles, 19 steps (in the list); TDO driven in 201 of 607 cycles | 0 1 0 0 1 0 |
| J32-walk1-fast | `lists/jtag.txt` | 500 | the steps of J31-walk1 at the limit rate | 0 1 0 0 1 0 |
| J33-walk2 | `lists/jtag.txt` | 1000 | 607 cycles, 19 steps (in the list); TDO driven in 258 of 607 cycles | F B F F F F 7 F |
| J34-walk2-fast | `lists/jtag.txt` | 500 | the steps of J33-walk2 at the limit rate | F B F F F F 7 F |
| J35-walk3 | `lists/jtag.txt` | 1000 | 610 cycles, 20 steps (in the list); TDO driven in 262 of 610 cycles | 0 0 0 1 1 2 0 0 |
| J36-walk3-fast | `lists/jtag.txt` | 500 | the steps of J35-walk3 at the limit rate | 0 0 0 1 1 2 0 0 |
| J37-walk4 | `lists/jtag.txt` | 1000 | 604 cycles, 19 steps (in the list); TDO driven in 293 of 604 cycles | F F F F F F 6 F |
| J38-walk4-fast | `lists/jtag.txt` | 500 | the steps of J37-walk4 at the limit rate | F F F F F F 6 F |
| J39-walk5 | `lists/jtag.txt` | 1000 | 605 cycles, 19 steps (in the list); TDO driven in 275 of 605 cycles | 0 0 1 1 0 1 2 4 |
| J40-walk5-fast | `lists/jtag.txt` | 500 | the steps of J39-walk5 at the limit rate | 0 0 1 1 0 1 2 4 |
| J41-walk6 | `lists/jtag.txt` | 1000 | 608 cycles, 19 steps (in the list); TDO driven in 309 of 608 cycles | F F F F F F B F |
| J42-walk6-fast | `lists/jtag.txt` | 500 | the steps of J41-walk6 at the limit rate | F F F F F F B F |
| J43-walk7 | `lists/jtag.txt` | 1000 | 625 cycles, 20 steps (in the list); TDO driven in 343 of 625 cycles | 0 0 1 0 1 0 1 0 |
| J44-walk7-fast | `lists/jtag.txt` | 500 | the steps of J43-walk7 at the limit rate | 0 0 1 0 1 0 1 0 |
| J45-walk8 | `lists/jtag.txt` | 1000 | 606 cycles, 19 steps (in the list); TDO driven in 334 of 606 cycles | D F 7 F F F F F |
| J46-walk8-fast | `lists/jtag.txt` | 500 | the steps of J45-walk8 at the limit rate | D F 7 F F F F F |
| J47-walk9 | `lists/jtag.txt` | 1000 | 206 cycles, 7 steps (in the list); TDO driven in 82 of 206 cycles | 0 E 0 E E 1 E 0 |
| J48-walk9-fast | `lists/jtag.txt` | 500 | the steps of J47-walk9 at the limit rate | 0 E 0 E E 1 E 0 |
| J49-walk10 | `lists/jtag.txt` | 1000 | 120 cycles, 4 steps (in the list); TDO driven in 36 of 120 cycles | E E F E E F E F |
| J50-walk10-fast | `lists/jtag.txt` | 500 | the steps of J49-walk10 at the limit rate | E E F E E F E F |
| J51-walk11 | `lists/jtag.txt` | 1000 | 68 cycles, 3 steps (in the list); TDO driven in 22 of 68 cycles | E E 0 0 1 |
| J52-walk11-fast | `lists/jtag.txt` | 500 | the steps of J51-walk11 at the limit rate | E E 0 0 1 |
| J53-walk12 | `lists/jtag.txt` | 1000 | 72 cycles, 3 steps (in the list); TDO driven in 12 of 72 cycles | E 1 0 |
| J54-walk12-fast | `lists/jtag.txt` | 500 | the steps of J53-walk12 at the limit rate | E 1 0 |

- J17-J27, J29 and J30 keep to the mandatory scope of §2.4: instruction scans of exactly 4 bits (in J21 and J22 the four bits are
  shifted on a walk written with `w`), IDCODE scans of at most 32 bits, no row with more than 8 IR records. A reset
  out of Capture-IR is a 0-bit instruction scan and stays optional (J28).

- J10-gl is the gate-level row (about 5,000 cycles after START at 40 MHz).
- J11-ab-a / J12-ab-b (GD-FROZEN §3.4 JTAG row "TMS/TDI sampled at the rise -> TDO at the fall", L = 1): one plan;
  B differs from A only by TDI bit 5 of the bypass scan. E = the probe's TDI change (the TCK fall before the rise
  that shifts bit 5); R = the chip's TDO change at the next fall, one TCK period later.

### 2.9 Judge columns (`test/judges/tc_c4/jtag_judge.py`)

| Column | Checks |
|---|---|
| `rc` | harness: host run complete, the probe done; the probe calibrated by a third party in every run: sigrok `jtag` 0.5.3 on the probe's own lines gives the row's state sequence and, per scan, the row's TDI bits; the probe's TCK phases and its TMS/TDI changes at TCK falls only; dump readable |
| `sig` | third party: sigrok `jtag` 0.5.3 'IR TDO' / 'DR TDO' bitstrings of every scan that reaches an Update state = expected. The decoder also collects the line at the rise that leaves Exit1 (SRD jtag L183-L184) and drops only the last such bit: after a pause the string holds one extra bit, the released line (1), where the pause was; the expectation is built with that rule |
| `bits` | spec-derived: the line at every TCK rise that shifts = the expected TDO bit (T2, T3, T5, T6) |
| `tim` | spec-derived: T7 |
| `drv` | spec-derived, T4 over the whole dump (fix 1: the rule text is the contract, not only the TCK rises): `uio_oe[0]` is 1 in exactly one interval per stay in Shift-IR / Shift-DR and 0 at every other time from edge 0 to the end of the dump. With f(c), r(c) the TCK fall and rise of cycle c, e the cycle whose rise enters Shift and x the cycle whose rise enters Exit1: the interval starts in [f(e), r(e+1)) and ends in [f(x), r(x+1)) (before the end of the dump when x is the row's last cycle). `uio_oe[0]` = 1 at any other time, a release inside the interval and a second enable are findings, however short. The 4 ns of T7 stay in `tim`. Also, as in r1: `uio_oe[0]` = 1 at every rise that shifts and 0 at every other rise; other pads quiet |
| `rx` | the popped RX words through `rx_format` = §2.5 |
| `hyg` | §1 |

## 3 SWD target

### 3.1 Role and scope

| Item | Value | Source |
|---|---|---|
| Role | a Serial Wire Debug **target**: the SW-DP of SWD protocol version 1, a minimal debug port (DPv1 with the MINDP convention) with no access port behind it; the bench's peer is the debug host | GD-FROZEN §3.4 SWD row; ARM L5-L19 (MINDP), L29-L69 (DPv1) |
| Operation | packet request (8 bits, host), turnaround, ACK (3 bits, target), then for an OK read 32 data bits and parity from the target and a turnaround, for an OK write a turnaround and 32 data bits and parity from the host; turnaround 1 cycle; everything least-significant bit first | ARM L255-L279, L286-L294, L301, L816-L820 (Fig. B4-1, B4-2) |
| Request | Start 1, APnDP, RnW, A[2], A[3], Parity (1 if the four bits before hold an odd number of 1s), Stop 0, Park 1 | ARM L305-L308, L352-L373 |
| ACK | OK 1 0 0, WAIT 0 1 0, FAULT 0 0 1 (on the wire, first bit first) | ARM L302-L303, L381-L390 |
| Data parity | 1 if the 32 bits hold an odd number of 1s | ARM L309-L311 |
| Line reset | at least 50 clock cycles with SWDIO high, then at least 2 idle cycles (low): while it waits for a request the target must enter the reset state; the only request used in the reset state is a DPIDR read, which leaves it | ARM L777-L779, L796-L801, L821-L822 (Fig. B4-8) |
| Protocol error | wrong request parity, Stop not 0 or Park not 1: the target does not answer and does not drive the line; it answers again after a line reset | ARM L531-L548, L574 |
| Not the chip's | an access port and with it WAIT (§6 Q-C4-4), RDBUFF, RESEND, DLCR and other turnaround lengths, overrun detection, SWD protocol version 2 (dormant state, TARGETSEL), the JTAG-to-SWD switch sequence | §5 |

### 3.2 Pins

| Line | Pad | Direction | Bench |
|---|---|---|---|
| SWCLK | `ui_in[3]` (external input 3) | host -> chip | tb_host `h_lo[3]`, low at time 0 |
| SWDIO | `uio[1]` (crossbar output with output enable; external input 6) | both | push-pull pad model with the pull-up level 1 (`od_mask` bit 1 = 0, `dflt` bit 1 = 1); the host drives through `ext_en[1]`, `ext_val_r[1]` |

Both sides drive SWDIO high and low or release it (ARM L758); the target has the pull-up (ARM L763-L766). The
bench's pull-up is ideal: a released line reads 1 at once (a real line keeps its last level for many clock
periods, ARM L764-L766; §5). The chip drives push-pull (`uio_oe[1] = 1` with the value) and releases with
`uio_oe[1] = 0`. Autonomy declaration: `peer_inputs` = `ui_in_3`, `uio_in_1`; `chip_outputs` = `uio_1`;
`bit_time_ns` = the row's SWCLK period; `clock_period_ns` = 25.

### 3.3 Registers (the target's debug port)

| Access | Register | Behaviour | Source |
|---|---|---|---|
| read, A[3:2] = 00 | DPIDR | **0x5A311001**: RAO bit 0 = 1, DESIGNER bits 11-1 = 0 (no JEDEC code claimed), VERSION bits 15-12 = 1 (DPv1), MIN bit 16 = 1, PARTNO bits 27-20 = 0xA3 and REVISION bits 31-28 = 0x5 (arbitrary test values). Always OK | ARM L188-L243, L14; L500, L619, L653 |
| write, 00 | ABORT | always OK. WDERRCLR (bit 3) = 1 clears WDATAERR; the other bits written in the rows (STKERRCLR bit 2, ORUNERRCLR bit 4) change nothing here; bits 0 and 1 are never written with 1 | ARM L70-L97, L502, L661-L662 |
| read, 01 | CTRL/STAT | always OK. Value: CSYSPWRUPREQ (bit 30) and CDBGPWRUPREQ (bit 28) as last written; CSYSPWRUPACK (bit 31) = bit 30 and CDBGPWRUPACK (bit 29) = bit 28 (a system without power control: acknowledge tied to request); WDATAERR (bit 7); every other bit 0. After power-up 0x00000000 | ARM L98-L187, L245-L252, L501, L620, L653 |
| write, 01 | CTRL/STAT | OK and bits 30 and 28 stored if no sticky flag is set; FAULT (no data phase, nothing stored) if WDATAERR = 1. The rows write only bits 30 and 28 | ARM L503, L663-L668 |
| write, 10 | SELECT | OK if no sticky flag is set, FAULT if WDATAERR = 1. Write only; no effect in the rows (bits 3-0, DPBANKSEL, are always written 0) | ARM L38, L503, L663-L668 |

The only sticky flag in this target is **WDATAERR**: set by a write whose data parity bit is wrong (the request was
answered OK before; that write is discarded: nothing stored, no RX record), cleared only by ABORT.WDERRCLR (ARM
L160-L176, L318-L323, L741-L744). A line reset changes none of these registers (ARM L793-L795). Accesses not in
this table (RDBUFF, RESEND, write 11, every APnDP = 1 request) are not in the rows.

### 3.4 What the target must do

Cycle numbering: the peer's SWCLK cycles of a row are numbered 1, 2, ...; cycle n is low, rises at rise(n) and
falls at fall(n). The host changes or releases SWDIO only at falls (and at peer time 0); the bit of cycle n is the
one the target samples at rise(n) (ARM L754). A request with its Start bit in cycle s:

| Case | The chip must |
|---|---|
| valid request, OK read | start driving at rise(s+8): ACK 1, 0, 0 from rise(s+8), rise(s+9), rise(s+10); data bits 0-31 from rise(s+11) ... rise(s+42); parity from rise(s+43); release at rise(s+44) |
| valid request, OK write | drive ACK 1, 0, 0 from rise(s+8) ... rise(s+10); release at rise(s+11); take the data bits at rise(s+13) ... rise(s+44) and the parity at rise(s+45) |
| valid request, FAULT | drive ACK 0, 0, 1 from rise(s+8) ... rise(s+10); release at rise(s+11); no data phase |
| protocol error (parity, Stop, Park) | drive nothing: `uio_oe[1]` = 0 through the ACK cycles and the 33 cycles after them; answer the DPIDR read after the next line reset |
| line reset (N >= 50 cycles high, Z >= 2 cycles low, sent only while the target waits for a request or after a protocol error) | drive nothing; then answer a DPIDR read whose Start bit is in the cycle after the Z idle cycles |
| idle cycles (SWDIO low), any number between a transaction and the next Start bit, none included | drive nothing; a transaction's first Start bit may be the first host bit after the one before |

- After an OK read the host drives again from fall(s+45): the next Start bit can be in cycle s+46. After an OK
  write: cycle s+46. After FAULT: the host drives from fall(s+12), next Start bit from cycle s+13. After a protocol
  error: the host releases at fall(s+7), gives 37 more cycles and drives again from fall(s+44) (ARM L580-L581).
- Timing (column `tim`): every change of the chip's SWDIO drive (start, value, release) happens while SWCLK is
  high: at or after a rise and before the next fall (r1 reading (a) of §6 Q-C4-2: ARM L754-L755 says "on the rising
  edge" and gives no figure; the third-party decoder and the peer read the target's bits at the fall).
- The line during a turnaround cycle is undefined for the target (ARM L288-L289): the chip must not take the
  released line (1 in the bench) in the cycle before the host drives again as a Start bit.

### 3.5 What the host must see

RX FIFO of core 0, in order: one **write record** per write that was answered OK and whose data parity was right:
a header word carrying A[3:2] (0 ABORT, 1 CTRL/STAT, 2 SELECT), then the 32 data bits in two words. Nothing else
(no record for reads, FAULT, protocol errors, line resets or a write with a wrong data parity). `rx_format`:
`{"wr": {"mask": M, "match": V, "a_shift": S}, "data": "lo_hi" | "hi_lo"}`: a header word w has `w & mask ==
match`, A = `(w >> a_shift) & 3`; the next two words are the data, low half first (`lo_hi`) or high half first.
TX FIFO: unused during a row (§1.2).

### 3.6 The peer (debug host) and the run

- `test/judges/tc_c4/swd_host.py`: SWCLK cycles from peer time 0 as §3.4 numbers them; SWDIO driven or released at
  falls only. It follows the row's script and the expected answers; it never reacts to what the chip does (it
  sends the write data after an expected OK even if no OK came). It records the line at each fall.
- Steps: a line reset drives 1 for N cycles and 0 for Z cycles (`lr` = 56 and 8; ARM L777-L779). A transaction is
  the 8 request bits, the release at fall(s+7), and then by the expected answer: OK read, 38 more cycles and
  driving again from fall(s+45); OK write, release until fall(s+12), then data and parity; FAULT, driving again
  from fall(s+12); protocol error, 37 undriven cycles. After every transaction the host drives 0 for 8 idle cycles
  (`:i=0` none; ARM L282-L285, L297-L299). After the row's last step it gives 8 idle cycles, releases SWDIO and
  stops SWCLK low.
- Switches for the bad cases: `:par` (request parity bit inverted), `:stop` (Stop = 1), `:park` (Park = 0),
  `:dpar` (data parity bit of a write inverted).
- Durations: a transaction is 46 cycles (13 with FAULT, 45 with a protocol error); a row of §3.9 is at most 700
  SWCLK cycles (0.7 ms at 1 MHz).

### 3.7 The plan: §1.1 with `rx_format` of §3.5. All rows: `fw/swd/plans/dp.json`.

### 3.8 Idle counts and the decoder

Idle counts in the rows are 0 or at least 8 (`:i=K`, `idle:N`, and Z of a line reset is at least 2): the 0.5.3
`swd` decoder takes one sample in the turnaround cycle after a read or a FAULT (SRD swd L206-L207, L267) and looks
for a request in its last 8 samples (SRD swd L051, L241), so 1 to 6 idle cycles there can make it see a request
that is not one. This is a limit of the third-party decoder, not of the protocol; §5. (Repair 3: the rule
stays as it is; the judge's own expectation of the decoder no longer rests on it, §3.10 `sig`.)

### 3.9 Rows (`lists/swd.txt`; expected outcomes derived from §3.1-§3.5 by `swd_spec.expect`)

Steps: `lr`, `lr:N:Z`; `rd:REG`, `wr:REG=HHHHHHHH` with REG = DPIDR, CTRLSTAT, SELECT, ABORT and the switches of
§3.6; `idle:N`. A list line: `KEY PLAN STEP... [--swclk NS] [--ab A|B] [--want W]` (PLAN is `dp` in every row).
Optional rows are in `lists/swd-opt.txt`.

| Row | Steps | SWCLK ns | Answers, in order (data read; F = FAULT; - = no answer) | RX (write records) |
|---|---|---|---|---|
| S01-id | lr rd:DPIDR | 1000 | 5A311001 | (none) |
| S02-ctrl | lr rd:DPIDR rd:CTRLSTAT wr:CTRLSTAT=50000000 rd:CTRLSTAT wr:CTRLSTAT=10000000 rd:CTRLSTAT | 1000 | 5A311001, 00000000, OK, F0000000, OK, 30000000 | W1 50000000, W1 10000000 |
| S03-sel | lr rd:DPIDR wr:CTRLSTAT=40000000 rd:CTRLSTAT wr:SELECT=010000F0 rd:CTRLSTAT rd:DPIDR | 1000 | 5A311001, OK, C0000000, OK, C0000000, 5A311001 | W1 40000000, W2 010000F0 |
| S04-wderr | lr rd:DPIDR wr:CTRLSTAT=50000000:dpar rd:CTRLSTAT wr:SELECT=00000000 rd:DPIDR wr:ABORT=00000008 rd:CTRLSTAT wr:SELECT=00000000 | 1000 | 5A311001, OK (discarded), 00000080, F, 5A311001, OK, 00000000, OK | W0 00000008, W2 00000000 |
| S05-abort | lr rd:DPIDR wr:SELECT=00000000:dpar wr:ABORT=00000004 wr:CTRLSTAT=50000000 rd:CTRLSTAT wr:ABORT=0000001C rd:CTRLSTAT | 1000 | 5A311001, OK (discarded), OK, F, 00000080, OK, 00000000 | W0 00000004, W0 0000001C |
| S06-par | lr rd:DPIDR rd:CTRLSTAT:par lr rd:DPIDR rd:CTRLSTAT | 1000 | 5A311001, -, 5A311001, 00000000 | (none) |
| S07-stop | lr rd:DPIDR wr:CTRLSTAT=50000000:stop lr rd:DPIDR rd:CTRLSTAT | 1000 | 5A311001, -, 5A311001, 00000000 | (none) |
| S08-park | lr rd:DPIDR rd:DPIDR:park lr rd:DPIDR | 1000 | 5A311001, -, 5A311001 | (none) |
| S09-min | lr:50:2 rd:DPIDR:i=0 rd:CTRLSTAT:i=0 wr:CTRLSTAT=10000000:i=0 rd:CTRLSTAT:i=0 rd:DPIDR | 1000 | 5A311001, 00000000, OK, 30000000, 5A311001 (shortest line reset, no idle cycles) | W1 10000000 |
| S10-gl | lr rd:DPIDR wr:CTRLSTAT=50000000 rd:CTRLSTAT | 1000 | 5A311001, OK, F0000000 (gate-level row) | W1 50000000 |
| S11-keep | lr rd:DPIDR wr:CTRLSTAT=50000000 idle:200 lr rd:DPIDR rd:CTRLSTAT | 1000 | 5A311001, OK, 5A311001, F0000000 (a line reset does not clear CTRL/STAT) | W1 50000000 |
| S12-fast | lr rd:DPIDR rd:CTRLSTAT wr:CTRLSTAT=50000000 rd:CTRLSTAT wr:SELECT=00000000 rd:CTRLSTAT:par lr rd:DPIDR | 500 | limit row (2 MHz): 5A311001, 00000000, OK, F0000000, OK, -, 5A311001 | W1 50000000, W2 00000000 |
| S13-ab-a | lr rd:DPIDR | 1000 | 5A311001 | (none) |
| S14-ab-b | lr rd:DPIDR:park | 1000 | - | (none) |
| S15-opt-2m5 | as S12 (optional) | 400 | 2.5 MHz | as S12 |
| S16-opt-3m3 | as S12 (optional) | 300 | 3.33 MHz | as S12 |

Rows added by fix 1 (all mandatory; the classes each row carries: `COVERAGE.md`):

| Row | Steps | SWCLK ns | What the row puts on the wire: answers in order | RX (write records) |
|---|---|---|---|---|
| S17-pe-idr | lr rd:DPIDR rd:DPIDR:par lr rd:DPIDR rd:DPIDR:stop lr rd:DPIDR rd:DPIDR:park lr rd:DPIDR | 1000 | a DPIDR read with a wrong parity, with Stop = 1, with Park = 0, each after a DPIDR read and followed by a line reset: 5A311001, -, 5A311001, -, 5A311001, -, 5A311001 | (none) |
| S18-pe-rcs | lr rd:DPIDR rd:CTRLSTAT:par lr rd:DPIDR rd:CTRLSTAT:stop lr rd:DPIDR rd:CTRLSTAT:park lr rd:DPIDR | 1000 | the same for a CTRL/STAT read: 5A311001, -, 5A311001, -, 5A311001, -, 5A311001 | (none) |
| S19-pe-wab | lr rd:DPIDR wr:ABORT=00000008:par lr rd:DPIDR wr:ABORT=00000008:stop lr rd:DPIDR wr:ABORT=00000008:park lr rd:DPIDR | 1000 | the same for an ABORT write: 5A311001, -, 5A311001, -, 5A311001, -, 5A311001 | (none) |
| S20-pe-wcs | lr rd:DPIDR wr:CTRLSTAT=40000000 wr:CTRLSTAT=50000000:par lr rd:DPIDR wr:CTRLSTAT=50000000:stop lr rd:DPIDR wr:CTRLSTAT=50000000:park lr rd:DPIDR rd:CTRLSTAT | 1000 | the same for a CTRL/STAT write, bits 30 set before: nothing stored, the line resets keep the bits: 5A311001, OK, -, 5A311001, -, 5A311001, -, 5A311001, C0000000 | W1 40000000 |
| S21-pe-wse | lr rd:DPIDR wr:SELECT=00000000:par lr rd:DPIDR wr:SELECT=00000000:stop lr rd:DPIDR wr:SELECT=00000000:park lr rd:DPIDR | 1000 | the same for a SELECT write: 5A311001, -, 5A311001, -, 5A311001, -, 5A311001 | (none) |
| S22-pe2-idr | lr rd:DPIDR rd:DPIDR:par:stop lr rd:DPIDR rd:DPIDR:par:park lr rd:DPIDR rd:DPIDR:stop:park lr rd:DPIDR rd:DPIDR:par:stop:park lr rd:DPIDR | 500 | a DPIDR read with two and with three of the faults (par+stop, par+park, stop+park, all), limit rate: 5A311001, -, 5A311001, -, 5A311001, -, 5A311001, -, 5A311001 | (none) |
| S23-pe2-rcs | lr rd:DPIDR rd:CTRLSTAT:par:stop lr rd:DPIDR rd:CTRLSTAT:par:park lr rd:DPIDR rd:CTRLSTAT:stop:park lr rd:DPIDR rd:CTRLSTAT:par:stop:park lr rd:DPIDR | 500 | the same for a CTRL/STAT read: 5A311001, -, 5A311001, -, 5A311001, -, 5A311001, -, 5A311001 | (none) |
| S24-pe2-wab | lr rd:DPIDR wr:ABORT=00000008:par:stop lr rd:DPIDR wr:ABORT=00000008:par:park lr rd:DPIDR wr:ABORT=00000008:stop:park lr rd:DPIDR wr:ABORT=00000008:par:stop:park lr rd:DPIDR | 500 | the same for an ABORT write: 5A311001, -, 5A311001, -, 5A311001, -, 5A311001, -, 5A311001 | (none) |
| S25-pe2-wcs | lr rd:DPIDR wr:CTRLSTAT=40000000 wr:CTRLSTAT=50000000:par:stop lr rd:DPIDR wr:CTRLSTAT=50000000:par:park lr rd:DPIDR wr:CTRLSTAT=50000000:stop:park lr rd:DPIDR wr:CTRLSTAT=50000000:par:stop:park lr rd:DPIDR rd:CTRLSTAT | 500 | the same for a CTRL/STAT write: 5A311001, OK, -, 5A311001, -, 5A311001, -, 5A311001, -, 5A311001, C0000000 | W1 40000000 |
| S26-pe2-wse | lr rd:DPIDR wr:SELECT=00000000:par:stop lr rd:DPIDR wr:SELECT=00000000:par:park lr rd:DPIDR wr:SELECT=00000000:stop:park lr rd:DPIDR wr:SELECT=00000000:par:stop:park lr rd:DPIDR | 500 | the same for a SELECT write: 5A311001, -, 5A311001, -, 5A311001, -, 5A311001, -, 5A311001 | (none) |
| S27-ab1 | lr rd:DPIDR wr:SELECT=00000000:dpar wr:ABORT=00000010 rd:CTRLSTAT wr:ABORT=00000014 rd:CTRLSTAT wr:SELECT=00000000 | 1000 | WDATAERR = 1: ABORT 0x10 and 0x14 keep it (SELECT still FAULT): 5A311001, OK, OK, 00000080, OK, 00000080, F | W0 00000010, W0 00000014 |
| S28-ab0-a | lr rd:DPIDR wr:ABORT=00000008 wr:ABORT=00000004 rd:CTRLSTAT | 1000 | WDATAERR = 0: ABORT 0x08, 0x04 are OK and leave it 0: 5A311001, OK, OK, 00000000 | W0 00000008, W0 00000004 |
| S29-ab0-b | lr rd:DPIDR wr:ABORT=0000000C wr:ABORT=00000010 rd:CTRLSTAT | 1000 | the same with 0x0C, 0x10: 5A311001, OK, OK, 00000000 | W0 0000000C, W0 00000010 |
| S30-ab0-c | lr rd:DPIDR wr:ABORT=00000018 wr:ABORT=00000014 rd:CTRLSTAT | 1000 | the same with 0x18, 0x14: 5A311001, OK, OK, 00000000 | W0 00000018, W0 00000014 |
| S31-ab0-d | lr rd:DPIDR wr:ABORT=0000001C wr:ABORT=00000000 rd:CTRLSTAT | 1000 | the same with 0x1C, 0x00: 5A311001, OK, OK, 00000000 | W0 0000001C, W0 00000000 |
| S32-cs-flt | lr rd:DPIDR wr:CTRLSTAT=50000000 wr:SELECT=00000000:dpar wr:CTRLSTAT=00000000 rd:CTRLSTAT wr:ABORT=00000008 rd:CTRLSTAT | 1000 | bits 30, 28 set, WDATAERR = 1: a CTRL/STAT write is FAULT and clears nothing; the read shows F0000080: 5A311001, OK, OK, F, F0000080, OK, F0000000 | W1 50000000, W0 00000008 |
| S33-cs-10e | lr rd:DPIDR wr:CTRLSTAT=10000000 wr:ABORT=00000000:dpar rd:CTRLSTAT wr:ABORT=0000000C rd:CTRLSTAT | 1000 | bit 28 set; an ABORT write with a wrong data parity (even data) sets WDATAERR: 30000080; ABORT 0x0C clears it: 5A311001, OK, OK, 30000080, OK, 30000000 | W1 10000000, W0 0000000C |
| S34-cs-40e | lr rd:DPIDR wr:CTRLSTAT=40000000 wr:ABORT=00000008:dpar rd:CTRLSTAT wr:ABORT=00000018 rd:CTRLSTAT | 1000 | bit 30 set; an ABORT write with a wrong data parity (odd data): C0000080; ABORT 0x18 clears it: 5A311001, OK, OK, C0000080, OK, C0000000 | W1 40000000, W0 00000018 |
| S35-cs-bits | lr rd:DPIDR wr:CTRLSTAT=50000000 wr:CTRLSTAT=40000000 rd:CTRLSTAT | 1000 | bit 28 written 0 while 1, bit 30 written 1 while 1: 5A311001, OK, OK, C0000000 | W1 50000000, W1 40000000 |
| S36-cs-ab | lr rd:DPIDR wr:CTRLSTAT=50000000 wr:ABORT=0000001C rd:CTRLSTAT | 1000 | an ABORT write leaves bits 30, 28: 5A311001, OK, OK, F0000000 | W1 50000000, W0 0000001C |
| S37-lr-wderr | lr rd:DPIDR wr:CTRLSTAT=50000000:dpar lr rd:DPIDR rd:CTRLSTAT wr:SELECT=00000000 wr:ABORT=00000008 rd:CTRLSTAT | 1000 | a line reset while WDATAERR = 1 keeps the flag (read 00000080, SELECT FAULT), ABORT clears it: 5A311001, OK, 5A311001, 00000080, F, OK, 00000000 | W0 00000008 |
| S38-lr-len | lr lr:60:4 rd:DPIDR wr:CTRLSTAT=10000000 wr:SELECT=010000F0 rd:DPIDR:par lr:100:20 rd:DPIDR rd:CTRLSTAT rd:CTRLSTAT:park lr:150:3 rd:DPIDR rd:CTRLSTAT | 1000 | two line resets in a row; line resets of 100 and 150 cycles high (20 and 3 low) after a request without an answer; the registers written before are kept: 5A311001, OK, OK, -, 5A311001, 30000000, -, 5A311001, 30000000 | W1 10000000, W2 010000F0 |
| S39-lr-err | lr rd:DPIDR wr:SELECT=00000010:dpar rd:DPIDR rd:CTRLSTAT wr:CTRLSTAT=50000000:park lr rd:DPIDR rd:CTRLSTAT | 1000 | a SELECT write with a wrong data parity (odd data); a DPIDR read, a request without an answer and the line reset after it keep WDATAERR: 5A311001, OK, 5A311001, 00000080, -, 5A311001, 00000080 | (none) |
| S40-lr-min | lr rd:DPIDR rd:CTRLSTAT:par lr:50:2 rd:DPIDR:i=0 rd:CTRLSTAT | 1000 | the shortest line reset (50 high, 2 low) ends the protocol-error state: 5A311001, -, 5A311001, 00000000 | (none) |
| S41-dpar | lr rd:DPIDR wr:CTRLSTAT=10000000:dpar rd:CTRLSTAT wr:ABORT=00000008:dpar rd:CTRLSTAT wr:ABORT=0000000C:dpar rd:CTRLSTAT wr:ABORT=00000000 rd:CTRLSTAT wr:ABORT=00000008 rd:CTRLSTAT | 1000 | a CTRL/STAT write with a wrong data parity (odd data) stores nothing; ABORT writes with a wrong data parity (odd, even data) do not clear WDATAERR; ABORT 0x00 keeps it, 0x08 clears it: 5A311001, OK, 00000080, OK, 00000080, OK, 00000080, OK, 00000080, OK, 00000000 | W0 00000000, W0 00000008 |
| S42-i0 | lr rd:DPIDR wr:SELECT=00000000:dpar:i=0 wr:SELECT=00000000:i=0 rd:CTRLSTAT:i=0 wr:ABORT=00000008:i=0 rd:CTRLSTAT | 1000 | no idle cycles after a discarded write, after a FAULT, after a read, after an OK write: 5A311001, OK, F, 00000080, OK, 00000000 | W0 00000008 |
| S43-fast-flt | lr rd:DPIDR wr:CTRLSTAT=50000000:dpar rd:CTRLSTAT wr:SELECT=00000000 wr:CTRLSTAT=50000000 wr:ABORT=00000008 rd:CTRLSTAT wr:CTRLSTAT=40000000 rd:CTRLSTAT | 500 | limit rate: discarded write, FAULT (SELECT, CTRL/STAT), ABORT clears, write stored: 5A311001, OK, 00000080, F, F, OK, 00000000, OK, C0000000 | W0 00000008, W1 40000000 |
| S44-fast-min | lr rd:DPIDR rd:DPIDR:stop lr:50:2 rd:DPIDR:i=0 rd:CTRLSTAT:i=0 wr:CTRLSTAT=10000000:i=0 rd:CTRLSTAT:i=0 wr:SELECT=00000010:dpar:i=0 wr:SELECT=00000000:i=0 rd:CTRLSTAT | 500 | limit rate: Stop = 1, the shortest line reset, no idle cycles, a discarded write and FAULT: 5A311001, -, 5A311001, 00000000, OK, 30000000, OK, F, 30000080 | W1 10000000 |
| S45-pe-rst | lr rd:DPIDR:par lr rd:DPIDR:stop lr rd:DPIDR:park lr rd:DPIDR | 1000 | a DPIDR read with a wrong parity, with Stop = 1, with Park = 0, each as the first request after a line reset: -, -, -, 5A311001 | (none) |
| S46-pe2-rst | lr rd:DPIDR:par:stop lr rd:DPIDR:par:park lr rd:DPIDR:stop:park lr rd:DPIDR:par:stop:park lr rd:DPIDR | 500 | the same with two and with three of the faults, limit rate: -, -, -, -, 5A311001 | (none) |
| S47-rx-bits | lr rd:DPIDR wr:SELECT=A5C3F0F0 idle:300 wr:SELECT=5A3C0F00 rd:CTRLSTAT | 1000 | two SELECT writes that together carry a 1 in every data bit from 4 to 31 (the write records), 300 idle cycles between them; CTRL/STAT stays 0: 5A311001, OK, OK, 00000000 | W2 A5C3F0F0, W2 5A3C0F00 |

Rows added by fix 2 (§9; mandatory, each at 1 MHz and at 2 MHz; built by `raw/fix2/sbuild.py` from the points of
`COVERAGE.md`, second part):

| Row | Steps | SWCLK ns | What the row puts on the wire: answers in order | RX (write records) |
|---|---|---|---|---|
| S48-pts1 | lr rd:DPIDR wr:ABORT=00000014:i=0 lr:50:2 rd:DPIDR wr:ABORT=00000000 lr:50:2 rd:DPIDR lr:56:2 rd:DPIDR:i=0 lr:60:2 lr:50:2 rd:DPIDR lr lr:50:2 rd:DPIDR wr:ABORT=00000010:dpar:i=0 rd:CTRLSTAT | 1000 | 980 cycles: 5A311001, OK, 5A311001, OK, 5A311001, 5A311001, 5A311001, 5A311001, OK, 00000080 | W0 00000014, W0 00000000 |
| S49-pts1-fast | lr rd:DPIDR wr:ABORT=00000014:i=0 lr:50:2 rd:DPIDR wr:ABORT=00000000 lr:50:2 rd:DPIDR lr:56:2 rd:DPIDR:i=0 lr:60:2 lr:50:2 rd:DPIDR lr lr:50:2 rd:DPIDR wr:ABORT=00000010:dpar:i=0 rd:CTRLSTAT | 500 | the steps of S48-pts1 at the limit rate | W0 00000014, W0 00000000 |
| S50-pts2 | lr rd:DPIDR wr:CTRLSTAT=50000000:i=0 lr:50:2 rd:DPIDR wr:CTRLSTAT=40000000 lr:50:2 rd:DPIDR rd:DPIDR:i=0 lr:50:2 rd:DPIDR rd:DPIDR lr:50:2 rd:DPIDR rd:CTRLSTAT:i=0 lr:50:2 rd:DPIDR | 1000 | 902 cycles: 5A311001, OK, 5A311001, OK, 5A311001, 5A311001, 5A311001, 5A311001, 5A311001, C0000000, 5A311001 | W1 50000000, W1 40000000 |
| S51-pts2-fast | lr rd:DPIDR wr:CTRLSTAT=50000000:i=0 lr:50:2 rd:DPIDR wr:CTRLSTAT=40000000 lr:50:2 rd:DPIDR rd:DPIDR:i=0 lr:50:2 rd:DPIDR rd:DPIDR lr:50:2 rd:DPIDR rd:CTRLSTAT:i=0 lr:50:2 rd:DPIDR | 500 | the steps of S50-pts2 at the limit rate | W1 50000000, W1 40000000 |
| S52-pts3 | lr rd:DPIDR wr:SELECT=0A3C0F00:i=0 rd:CTRLSTAT wr:SELECT=F5C3F0F0:i=0 lr:50:2 rd:DPIDR rd:CTRLSTAT lr:50:2 rd:DPIDR wr:ABORT=00000010:dpar:i=0 lr:50:2 rd:DPIDR wr:ABORT=00000010:dpar lr:50:2 rd:DPIDR wr:CTRLSTAT=50000000:i=0 rd:CTRLSTAT | 1000 | 917 cycles: 5A311001, OK, 00000000, OK, 5A311001, 00000000, 5A311001, OK, 5A311001, OK, 5A311001, F, 00000080 | W2 0A3C0F00, W2 F5C3F0F0 |
| S53-pts3-fast | lr rd:DPIDR wr:SELECT=0A3C0F00:i=0 rd:CTRLSTAT wr:SELECT=F5C3F0F0:i=0 lr:50:2 rd:DPIDR rd:CTRLSTAT lr:50:2 rd:DPIDR wr:ABORT=00000010:dpar:i=0 lr:50:2 rd:DPIDR wr:ABORT=00000010:dpar lr:50:2 rd:DPIDR wr:CTRLSTAT=50000000:i=0 rd:CTRLSTAT | 500 | the steps of S52-pts3 at the limit rate | W2 0A3C0F00, W2 F5C3F0F0 |
| S54-pts4 | lr rd:DPIDR wr:SELECT=0A3C0F00 lr:50:2 rd:DPIDR wr:ABORT=00000000 wr:SELECT=00000000:stop lr rd:DPIDR rd:CTRLSTAT wr:CTRLSTAT=10000000:dpar:i=0 rd:CTRLSTAT wr:CTRLSTAT=50000000:i=0 lr:50:2 rd:DPIDR wr:CTRLSTAT=50000000 lr:50:2 rd:DPIDR | 1000 | 911 cycles: 5A311001, OK, 5A311001, OK, -, 5A311001, 00000000, OK, 00000080, F, 5A311001, F, 5A311001 | W2 0A3C0F00, W0 00000000 |
| S55-pts4-fast | lr rd:DPIDR wr:SELECT=0A3C0F00 lr:50:2 rd:DPIDR wr:ABORT=00000000 wr:SELECT=00000000:stop lr rd:DPIDR rd:CTRLSTAT wr:CTRLSTAT=10000000:dpar:i=0 rd:CTRLSTAT wr:CTRLSTAT=50000000:i=0 lr:50:2 rd:DPIDR wr:CTRLSTAT=50000000 lr:50:2 rd:DPIDR | 500 | the steps of S54-pts4 at the limit rate | W2 0A3C0F00, W0 00000000 |
| S56-pts5 | lr rd:DPIDR wr:ABORT=00000014 rd:DPIDR:park lr rd:DPIDR rd:CTRLSTAT wr:ABORT=00000000 rd:DPIDR rd:CTRLSTAT wr:CTRLSTAT=10000000:dpar:i=0 lr:50:2 rd:DPIDR wr:SELECT=50000000:i=0 lr:50:2 rd:DPIDR wr:SELECT=50000000 lr:50:2 rd:DPIDR | 1000 | 965 cycles: 5A311001, OK, -, 5A311001, 00000000, OK, 5A311001, 00000000, OK, 5A311001, F, 5A311001, F, 5A311001 | W0 00000014, W0 00000000 |
| S57-pts5-fast | lr rd:DPIDR wr:ABORT=00000014 rd:DPIDR:park lr rd:DPIDR rd:CTRLSTAT wr:ABORT=00000000 rd:DPIDR rd:CTRLSTAT wr:CTRLSTAT=10000000:dpar:i=0 lr:50:2 rd:DPIDR wr:SELECT=50000000:i=0 lr:50:2 rd:DPIDR wr:SELECT=50000000 lr:50:2 rd:DPIDR | 500 | the steps of S56-pts5 at the limit rate | W0 00000014, W0 00000000 |
| S58-pts6 | lr rd:DPIDR wr:CTRLSTAT=00000000 rd:CTRLSTAT wr:CTRLSTAT=10000000:dpar lr:50:2 rd:DPIDR wr:ABORT=00000008:dpar rd:CTRLSTAT:par lr rd:DPIDR rd:CTRLSTAT wr:ABORT=00000008:dpar wr:SELECT=00000000:stop lr rd:DPIDR rd:CTRLSTAT | 1000 | 952 cycles: 5A311001, OK, 00000000, OK, 5A311001, OK, -, 5A311001, 00000080, OK, -, 5A311001, 00000080 | W1 00000000 |
| S59-pts6-fast | lr rd:DPIDR wr:CTRLSTAT=00000000 rd:CTRLSTAT wr:CTRLSTAT=10000000:dpar lr:50:2 rd:DPIDR wr:ABORT=00000008:dpar rd:CTRLSTAT:par lr rd:DPIDR rd:CTRLSTAT wr:ABORT=00000008:dpar wr:SELECT=00000000:stop lr rd:DPIDR rd:CTRLSTAT | 500 | the steps of S58-pts6 at the limit rate | W1 00000000 |
| S60-pts7 | lr rd:DPIDR wr:CTRLSTAT=50000000 wr:CTRLSTAT=00000000 rd:CTRLSTAT wr:SELECT=50000010:dpar:i=0 lr:50:2 rd:DPIDR wr:ABORT=00000010:dpar rd:DPIDR:park lr rd:DPIDR rd:CTRLSTAT wr:SELECT=50000000 rd:CTRLSTAT:par lr rd:DPIDR rd:CTRLSTAT | 1000 | 965 cycles: 5A311001, OK, OK, 00000000, OK, 5A311001, OK, -, 5A311001, 00000080, F, -, 5A311001, 00000080 | W1 50000000, W1 00000000 |
| S61-pts7-fast | lr rd:DPIDR wr:CTRLSTAT=50000000 wr:CTRLSTAT=00000000 rd:CTRLSTAT wr:SELECT=50000010:dpar:i=0 lr:50:2 rd:DPIDR wr:ABORT=00000010:dpar rd:DPIDR:park lr rd:DPIDR rd:CTRLSTAT wr:SELECT=50000000 rd:CTRLSTAT:par lr rd:DPIDR rd:CTRLSTAT | 500 | the steps of S60-pts7 at the limit rate | W1 50000000, W1 00000000 |
| S62-pts8 | lr rd:DPIDR wr:SELECT=50000010:dpar lr:50:2 rd:DPIDR wr:SELECT=50000000 wr:SELECT=00000000:stop lr rd:DPIDR rd:CTRLSTAT wr:SELECT=50000000 rd:DPIDR:park lr rd:DPIDR rd:CTRLSTAT wr:SELECT=50000000 wr:SELECT=00000000 rd:CTRLSTAT | 1000 | 874 cycles: 5A311001, OK, 5A311001, F, -, 5A311001, 00000080, F, -, 5A311001, 00000080, F, F, 00000080 | (none) |
| S63-pts8-fast | lr rd:DPIDR wr:SELECT=50000010:dpar lr:50:2 rd:DPIDR wr:SELECT=50000000 wr:SELECT=00000000:stop lr rd:DPIDR rd:CTRLSTAT wr:SELECT=50000000 rd:DPIDR:park lr rd:DPIDR rd:CTRLSTAT wr:SELECT=50000000 wr:SELECT=00000000 rd:CTRLSTAT | 500 | the steps of S62-pts8 at the limit rate | (none) |
| S64-pts9 | lr rd:DPIDR wr:CTRLSTAT=40000000 wr:CTRLSTAT=00000000:dpar rd:CTRLSTAT wr:SELECT=50000000 rd:CTRLSTAT | 1000 | 363 cycles: 5A311001, OK, OK, C0000080, F, C0000080 | W1 40000000 |
| S65-pts9-fast | lr rd:DPIDR wr:CTRLSTAT=40000000 wr:CTRLSTAT=00000000:dpar rd:CTRLSTAT wr:SELECT=50000000 rd:CTRLSTAT | 500 | the steps of S64-pts9 at the limit rate | W1 40000000 |
| S66-pts10 | lr rd:DPIDR wr:CTRLSTAT=10000000 wr:CTRLSTAT=00000000:dpar rd:CTRLSTAT | 1000 | 288 cycles: 5A311001, OK, OK, 30000080 | W1 10000000 |
| S67-pts10-fast | lr rd:DPIDR wr:CTRLSTAT=10000000 wr:CTRLSTAT=00000000:dpar rd:CTRLSTAT | 500 | the steps of S66-pts10 at the limit rate | W1 10000000 |

- In S17-S26 every wrong request follows a DPIDR read (the target is out of the reset state) and is followed by a
  line reset and a DPIDR read; in S45 and S46 the wrong DPIDR read is the first request after a line reset (as in
  S14-ab-b). No row has more than two accepted writes (6 RX words, §1.1).

- S10-gl is the gate-level row (about 9,000 cycles after START at 40 MHz).
- S13-ab-a / S14-ab-b (GD-FROZEN §3.4 SWD row "Park bit -> ACK[0]", 2 bits with Trn = 1): one plan; B differs from
  A only by the Park bit. E = the host's SWDIO level for the Park cycle (set at fall(s+6)); R = the chip's drive at
  rise(s+8) in A, absent in B: 1.5 periods plus the chip's delay after E.
- In S06-S08 and S12 the wrong request is followed by a line reset and a DPIDR read (ARM L580-L581, L801); what a
  target does with a valid request in the protocol-error state without a line reset is not in the rows (a DPIDR
  read there is IMPLEMENTATION DEFINED, ARM L566-L567).

### 3.10 Judge columns (`test/judges/tc_c4/swd_judge.py`)

| Column | Checks |
|---|---|
| `rc` | harness: host run complete, the peer done, the peer's cycles and its bits on the bench level as the row says, its SWDIO changes at falls only, its drive record (when it drives and when it has released) as §3.6, dump readable |
| `sig` | third party: sigrok `swd` 0.5.3 annotations of the whole run, in order, = the same decoder's annotations of the correct wire of the row (repair 3, §10). The correct wire is built from the row alone (`swd_judge.ref_wire`): SWCLK of the row's period, the host's bits of §3.6 set at the falls, the target's bits of §3.3-§3.4 (the list column `bits` uses) changed 100 ns after the rise, the released line at 1; a target that changes anywhere from the rise to before the fall gives the decoder the same samples (calibration `timing`). The judge does not predict what the decoder makes of a wire: the decoder is asked. For every row of the lists the decoder reads the correct wire as the plain request list (calibration `good`, as before): `LINERESET`; per request the register name (`IDCODE` for a DPIDR read, `R CTRL/STAT`, `W CTRL/STAT`, `W SELECT`, `W ABORT`); the ACK (`OK`, `FAULT`, `NOREPLY` when the line stays high); the data (`0x...`); a parity annotation only for a wrong data parity; a `:par` request shows as its name and `NOREPLY` (the decoder does not check the request parity, SRD swd L243-L244), a `:stop` or `:park` request shows nothing (it matches a request only with Stop 0 and Park 1, SRD swd L051). Other legal rows can read otherwise: a request with Stop = 1 whose parity bit is 0, sent with no idle cycle after a read or a FAULT, is read one bit early as a write to an access port (the released turnaround cycle is the decoder's Start bit; K3 of the third blind round). The verdict file keeps the decoder's reading of the correct wire (`info.sig_ref`) and says whether it is the plain request list (`info.sig_plain`) |
| `bits` | spec-derived: the line at the fall of every cycle in which the target drives = the expected ACK, data and parity bit (§3.3, §3.4); in a protocol error the line is 1 (released) at those falls |
| `tim` | spec-derived: §3.4 timing |
| `drv` | spec-derived, §3.4 over the whole dump (fix 1): `uio_oe[1]` is 1 in exactly one interval per answer and 0 at every other time from edge 0 to the end of the dump. For a request with its Start bit in cycle s the interval starts in [rise(s+8), fall(s+8)) and ends in [rise(q), fall(q)), q = s+44 for an OK read and s+11 for the ACK of a write and for FAULT; there is no interval for a protocol error, a line reset, idle cycles or a turnaround cycle. `uio_oe[1]` = 1 at any other time, a release inside the interval and a second start are findings, however short. Also, as in r1: `uio_oe[1]` at every fall = 1 exactly in the cycles §3.4 gives the target, 0 elsewhere; never 1 while the host drives; other pads quiet |
| `rx` | the popped RX words through `rx_format` = §3.5 |
| `hyg` | §1 |

## 4 Silent stub, peer calibration, planted skip, running

`plans/stub-park.json` (one PARK word 0x6500, no configuration): every functional row of both lists must be red
(`lists/stub-jtag.txt`, `lists/stub-swd.txt`: the rows with `--want red:bits`; S14-ab-b, whose one request is
wrong, is right when the chip is silent: `--want pass`). The gate over the lists with one planted skip must say
FAIL (gcsum.py `--plant-skip`).

Peer calibration (`hostcal:FILE`): the silent stub chip, and on the bench side a reference device written from
§2 / §3 (`jtag_probe.RefTap`, `swd_host.RefTarget`) that reads the peer's lines at the clock edges like a device
would and answers on the pad; the run then goes through the same judge with the reference device's drive in the
chip's place, and must pass columns `rc`, `sig`, `bits`, `tim`, `drv`. One line `C4HOST ok|wrong KEY` per row; not
part of the gate. It shows that the peer drives what each row says and that the judge passes a device built from
this profile.

Running (`bench/`): `bm-c4.sh --name N --limit S --memory M --fetch-dir D --commit C -- STEP...` stages commit C
and runs `run-c4.sh` on the build machine (protoemu-judge:w3, priority 2); steps `offline`, `cal`, `list:FILE` (the
protocol from the file name), `hostcal:FILE`, `gate`. A row's plan is `fw/jtag/plans/PLAN.json` or
`fw/swd/plans/PLAN.json`. Per row: `GC run=KEY proto=... verdict=... as_wanted=... fails=...`; at the end
`C4RUN SUMMARY ok=N wrong=M`. Optional rows are in `lists/jtag-opt.txt` and `lists/swd-opt.txt`, outside the gate
of the mandatory lists (`lists/jtag.txt`: J01-J12 and, since fix 1, J17-J27, J29, J30; `lists/swd.txt`: S01-S14 and S17-S47;
since fix 2 also J31-J54 and S48-S67, §9).

(fix 2) Step `rejudge:PATH` judges again, without simulating, every run directory kept under the repository path
PATH (`test/judges/tc_c4/rejudge.py`; one line `C4REJ same|changed|unusable KEY` each). Random held-out rows:
`test/judges/tc_c4/randrows.py --proto jtag|swd --seed HEX --n N [--max-cycles M] [--stub PLAN] [--out FILE]` writes
a list file of N legal rows drawn from the seed (the same seed gives the same bytes); the bench runs it like any
other list (`list:FILE` or `opt:FILE`). Every drawn row keeps to the mandatory scope of §2.4 / §3 and to the
grammar rules that keep the rows away from what the sources leave undefined (§5); its expected outcome is, as
for every row, what `jtag_spec.expect` / `swd_spec.expect` derive from §2 / §3 (a comment above the row shows it).

(repair 3) `randrows.py` gives its N rows for every seed (a draw without a legal row is drawn again from the same
stream; the rows of a seed that worked before are unchanged, byte for byte). `--ext 1` selects a second stream
(keys `R<seed>-jxNNN` / `-sxNNN`) that also draws scans chained with `e=sel`, `idle:N` steps, and after a request
without an answer 13 to 30 idle cycles and a 50-cycle line reset more often; what no option draws is listed at
the head of the file. The testers' rows of the third blind round are in `testers/rows-jtag.txt` and
`testers/rows-swd.txt`, the 44 rows of its set d in `testers/k3-swd.txt`: run as `opt:testers/FILE`, outside the
gate. Each SWD verdict file carries `info.sig_ref` (the decoder's texts of the correct wire of the row, §3.10) and
`info.sig_plain` (whether they are the plain request list).

## 5 Known limits (what the judge does not establish)

- RTL simulation at 40 MHz with zero pad delay; the gate-level row and R1 record and replay are integration's.
  The A/B autonomy diff is not built here (the pairs are judged as ordinary rows).
- Rates: nothing above 3.33 MHz is tried; clocks have equal halves except the JTAG stops; no glitch, no clock
  phase shorter than half a period of the row, no jitter.
- JTAG: IEEE Std 1149.1 was not read; the rules come from the TI primer and one TI data sheet. No boundary-scan
  register, no TRST*, no instruction but BYPASS and IDCODE. The TDO timing is a functional window (T7), not a
  data-sheet delay. Mandatory rows do not need the true shift register (§2.4). The sigrok decoder follows the same
  published state diagram from TMS; it is independent code, not an independent specification.
- SWD: protocol version 1 only, a debug port without an access port: no WAIT, no RDBUFF/RESEND, no posted reads.
  Turnaround fixed at 1 cycle. Overrun detection never enabled. What the target does in the reset state with
  anything but a DPIDR read, with a line reset inside a transaction, or with requests in the protocol-error or
  lockout state is not tested (UNPREDICTABLE or IMPLEMENTATION DEFINED in the specification). Line resets shorter
  than 50 cycles are not tested (the specification does not say they must be ignored). The pull-up is ideal.
  Idle counts of 1 to 7 cycles are not in the rows (§3.8).
- The dump cannot tell a host that drives 1 from a host that has released the line (the bench level is 1 in
  both): the judge takes the host's drive record from the peer (`rc`), and the peer calibration of §4 covers it.
- The host's part (§1.2) is checked by rule (no `push`, one plan), not by reading the firmware.
- (fix 1) Between two clock edges the judge checks the output enable at every moment (`drv`) and the place of every
  drive change (`tim`). The level driven is compared with the expected bit only at the sampling edge (TCK rise, SWCLK
  fall): several value changes inside the half period that T7 / §3.4 allow are not a finding, because both rules
  speak of where "every change" lies, not of how many there are (§8, put to main).
- (fix 1) JTAG stops: the longest stop of TCK in the rows is 50 us (J08-stop; 7 and 10 us in each state in
  J24-stops), the longest SWD idle run 300 cycles (S47-rx-bits); T1's "any time" is not tried beyond that, and SWCLK
  is never stopped.
- (fix 1) SWD, a request before the first line reset: not in the rows (the grammar's first step is a line reset).
  The specification asks the host for one: "A line reset is required when first connecting to the target" (ARM
  L791); "A debugger must use a line reset sequence to ensure that hot-plugging the serial connection does not result
  in unintentional transfers" (ARM L774). What a target does with a request before it is not judged.
- (fix 1) `COVERAGE.md` lists every class of §2 / §3 with its mandatory row, and at its end the classes the row
  grammar cannot express: requests with APnDP = 1, RDBUFF, RESEND, a write with A[3:2] = 11; ABORT bits 0 and 1,
  DPBANKSEL not 0, CTRL/STAT bits other than 30 and 28; a request before the first line reset; fewer than 50 cycles
  high or fewer than 2 low; 1 to 7 idle cycles; a valid request in the protocol-error state; a line reset that
  begins inside a transaction; for JTAG, TMS or TDI changing away from the TCK fall and a TCK phase shorter than
  half a period. The table shows that a chip wrong in one class is red; a chip wrong only in a combination of
  classes, or in a way no rule of this profile names, is outside it.
- (fix 2) The fault model of the mandatory lists (the same words as in `COVERAGE.md`, second part, where every
  count is; `test/judges/tc_c4/c4pts.py` generates the chips and the offline tests pin the counts):
  The lists are built for this fault model: ONE wrong behaviour of the dictionary (stuck at 0, stuck at 1, takes
  the input, keeps the stale value, one clock early, one clock late, a count plus one, a count minus one, another
  state or value of the model) at ONE point of the specification model, at one of the two clock rates. Outside it:
  two or more wrong behaviours together (they can mask each other); state the model does not have (extra counters,
  wider registers, a memory of more than one step back other than the families named in COVERAGE.md); counts
  beyond the longest row (a wrong behaviour that needs more cycles, records or transfers than a row holds);
  behaviour the specification leaves unpredictable or undefined (the limits of COVERAGE.md). Inside it and not
  established, each chip counted in COVERAGE.md: a point at the clock rate at which no mandatory row walks it
  (point x rate), and single positions of a JTAG scan on the edges off the straight scan (point x position). A
  generated chip is called equivalent only when a search over the product of the right chip and the wrong chip
  finds no input sequence of any length that tells them apart. Measured by the third blind round on wrong programs
  of the tester's own (2026-12-23; COVERAGE.md, the third blind round): of the variants that are not equivalent to
  the right chip the lists show 307 of 319 (JTAG) and 298 of 321 (SWD); the 14 that pass every row without being a
  limit are wrong at one rate only, each together with one more condition that is not a point of the table (the
  edge out of Update-IR for one instruction code; the idle count after an ABORT write; the idle count before a
  line reset in the protocol-error state).
- (fix 2) Point x rate not established. Every row of fix 2 runs at 1 MHz and at 2 MHz; the rows of r1 and fix 1
  were not doubled. A generated chip that only a row of one rate shows is counted as "red at one rate only"
  (`COVERAGE.md` lists the families, `c4pts.py --check` every chip). JTAG, shown at 1 MHz only: the decode and
  the IR record of the instruction codes 5, 6, 8, 9, 10 and 12 (the code rows J17, J18, J29, J30 run at 1 MHz); wrong
  next states, a flipped instruction and a record at three edges with TMS = 0 and TDI = 0 under BYPASS (Exit2-DR to
  Update-DR, Exit2-IR to Update-IR, staying in Run-Test/Idle); register operations and the TMS decision at the last
  bits of an instruction scan with TMS = 1 and TDI = 1; the reset by five rises that begin in Capture-DR, Pause-DR,
  Shift-IR and Pause-IR. SWD, shown at 1 MHz only: one framing fault per request kind and
  after a line reset or a read, the ABORT bits by flag, the stored bits kept by each event, some CTRL/STAT read
  values, the discarded writes, a right request left without an answer after a write (accepted or discarded) or a
  FAULT, the first cycle and the 50-cycle line reset right after power-up; shown at 2 MHz only: two and three
  framing faults in one request (S22-S26 run at 2 MHz), a CTRL/STAT write left without an answer after a FAULT,
  bit 28 changed by the FAULT of a SELECT write.
- (fix 2) Point x position not established (JTAG). On the straight scan (Capture, Shift, ...) every position has
  its chips red. In Exit1, Pause, Exit2 and on the way back from Exit2 into Shift the rows do not pass every edge
  at every count of bits shifted (the product edge x TMS x TDI x position): a chip there that no row shows is
  counted as "position not established", and only when the same wrong behaviour at the same edge is red at both
  rates at another position (`COVERAGE.md` has the counts; the specification model has no position counter, the
  position stands for the register content).
- (fix 2) Limits of the generated chips (no mandatory row may show them; `COVERAGE.md` has the counts): JTAG: a
  wrong register operation whose effect leaves TDO only after the 32nd bit of an IDCODE scan (§2.4; optional row
  J13); a reset by five rises from Capture-IR, and Capture-IR or the first Shift-IR rise leaving with TMS = 1 to
  Pause-IR, which only a scan of 0 bits or of 1 bit tells from the right chip (§2.4; optional row J28). SWD: a line
  reset of 49 cycles taken as one (not tested, above); the 50-cycle bound right after a request without an answer
  with no idle cycle between (the released line adds 37 cycles high, and the grammar lets only a line reset follow;
  with idle cycles between, the 50 is on the wire as 50: repair 3, the third round's L4); a request other than a
  DPIDR read right after a line reset (UNPREDICTABLE, above); bits 0 and 1 of a write record written as 1 (no
  register of the rows takes them, §3.3).
- (fix 2) Counts beyond the longest row: a row has at most 8 IR records (JTAG) or 2 accepted writes (SWD), 625 TCK
  cycles or 980 SWCLK cycles; a chip that goes wrong only after more is not shown.
- (repair 3) The measured strength of the mandatory lists (the third blind round, `docs/plans/w11/blind-c4r3/`;
  wrong chips = the frozen firmware with one slip, run over all mandatory rows; `COVERAGE.md` has the table and
  names every escape): of the real variants that are not equivalent to the right chip the lists show 307 of 319
  (JTAG) and 298 of 321 (SWD), without the limits 307 of 313 and 298 of 306; of 236 model chips wrong at one
  position of a pause, 188. The 14 escapes pass every mandatory row: L1, Update-IR too slow for one instruction
  code, seen only at 2 MHz when Update-IR is left with TMS = 1 (6 chips; the code 3 chip is in no line of the
  table, the edge out of Update-IR x code is not a point); L2, the path after an ABORT write that clears WDATAERR
  too slow, seen only at 2 MHz with no idle cycle after the write (3 chips); L3, a 50-cycle line reset in the
  protocol-error state missed at 2 MHz after 13 idle cycles and taken after 8 (5 chips). The lists are closed and
  stay as they are. The tester's four rows that show the 14 are in `testers/rows-jtag.txt` and
  `testers/rows-swd.txt`: testers' rows, not mandatory rows and not part of the gate.
- (repair 3) Point x idle count not established (SWD). The gaps of the table are two per origin, the shortest
  the grammar has and the default 8 idle cycles; longer gaps are not points. The generated chip that needs one
  cycle more than 50 for a line reset in the protocol-error state after 8 idle cycles is red on the rows, and
  fix 2 called its point red; L3 shows that the label did not hold for the point. It is now counted with the
  "not established" chips (`COVERAGE.md`).
- (repair 3) Not in the table and not shown by any legal row (SWD): a chip without the protocol-error state, or one
  whose count of cycles high is not restarted by a 0, is silent after a request without an answer all the same,
  because the grammar lets only a line reset follow such a request (§3.9).
- (repair 3) What column `sig` of SWD establishes: that the third party's decoder reads the run as it reads the
  correct wire of the row. The decoder's reading is checked against the request list of the row by the calibration
  for every row of the lists (and printed for any other row, `info.sig_plain`); for a row outside the lists whose
  correct wire the decoder does not read as its request list, `sig` is a comparison through independent code, not
  an independent reading of the content. JTAG: column `sig` still compares with `jtag_spec.expect`; the `jtag`
  decoder has no search for a frame (it walks the 16 states from TMS at every TCK rise, from a fixed start state,
  and prints what it collected at each Update), so there is no place where it can find a frame the row does not
  have; that its content equals the expectation on the generator's rows is measured by the calibration (`gen`).
- (repair 3) Random held-out rows the generator cannot draw are listed at the head of `randrows.py`; `--ext 1`
  rows (§10) have been through the calibration and the offline tests only: no tester has measured them.

## 6 Points put to main (each implemented in the reading "r1 uses")

- **Q-C4-1 (JTAG TDO timing).** The primer says only "TDO changes on the falling edge". (a) a functional window:
  every TDO change while TCK is low, at least 4 ns (the named device's TDI setup, 3.5 ns) before the next rise;
  (b) the named device's own TCK-to-TDO figures (1-9 ns, LVTH L275-L289): the chip cannot meet them (75-125 ns by
  LIMITS L1). r1 uses (a), as main ruled for MDIO (Q-C2-1).
- **Q-C4-2 (SWD target output timing).** ADIv5 gives no figure ("signal changes are performed on the rising edge",
  ARM L754-L755; "The diagrams do not show timing diagrams for the protocol", ARM L342-L343). (a) every change
  while SWCLK is high, so that the bit is valid at the fall, where the sigrok decoder and the peer read it; (b)
  valid only by the next rise (a host that reads at the rise). r1 uses (a): the stricter one, and the one the
  third-party decode needs.
- **Q-C4-3 (JTAG rules stated only by the data sheet).** TDO released outside the Shift states, bypass capture 0,
  unknown codes = BYPASS, the instruction taking effect at Update-IR: the primer is silent, the LVTH18502A data
  sheet states them for an IEEE 1149.1-1990 device. r1 enforces them (`drv`, `bits`). Alternative: leave `drv`'s
  release rule out.
- **Q-C4-4 (WAIT).** The dispatch's role names WAIT. ADIv5 lets a target answer WAIT only while an earlier access
  is outstanding (ARM L475-L496); a debug port without an access port always can answer at once. r1 has no WAIT
  row. Alternative: an optional row with an access port served by the host through the FIFOs (the host would then
  send during a row: an exception to §1.2). Recommended: accept r1 and say so in the write-up.
- **Q-C4-5 (limit rate).** The dispatch asks for a limit row "at the edge" (f_clk/12). r1 makes 2 MHz the
  mandatory limit row and 2.5 / 3.33 MHz optional rows, because the judge cannot know the firmware's per-bit path.
  Recommended: the write-up names the fastest row that passed as the measured limit.
- **Q-C4-6 (host rule).** r1 asks for one plan per protocol and fails (`hyg`) a plan with a `push` action (§1.2);
  the bench itself can execute timed pushes (the dispatch's schema). Stricter than the first wave; neither
  protocol needs host data during a row. Alternative if a firmware author shows a need: allow pushes, which the
  one-plan rule already makes independent of the row.
- **Q-C4-7 (JTAG shift-through optional).** IEEE 1149.1 registers are shift registers; r1's mandatory rows do not
  test scans longer than the register (rows J13, J14 are optional), following main's note to keep the mandatory
  set small. A probe that measures the chain by shifting a pattern through needs the optional rows (guess: common
  probe software does this; not verified first-hand).

## 7 Notes added after r1 (2026-12-22; no rule, row, value or column of r1 is changed)

- Main ruled Q-C4-1 to Q-C4-7 each in the reading "r1 uses" (2026-12-22); §6 stands as implemented.
- Two informational numbers of r1 were wrong and are corrected here: a row of §2.8 is 29 to 149 TCK cycles (§2.6
  said 60-200); S10-gl ends about 11,400 cycles after START (234 SWCLK cycles of 40 chip cycles after the 2,000
  cycles before peer time 0; §3.9 said about 9,000).
- What a row expects, cycle by cycle, can be printed without the bench: `python3 test/judges/tc_c4/jtag_spec.py
  --explain 'ROW LINE'` and `python3 test/judges/tc_c4/swd_spec.py --explain 'ROW LINE'` (the row line as in the
  list; standard library only).
- The runner has one more step than §4 lists: `opt:FILE` runs and judges a list of optional rows
  (`lists/jtag-opt.txt`, `lists/swd-opt.txt`) outside the gate, with one `OPT FILE rows=N pass=P fail=F` line; a
  failing optional row does not make the run wrong. The silent stub list of JTAG has one more row, `st2-J01-id`,
  which loads a second core through `cores` (§1.1) to check the bench's loader.
- With the silent stub every row that expects RX records is also red in `rx`, and every functional row in `drv`
  and `sig`; the stub lists ask for `bits` (§4).
- The bench of commit 9a4cc1ba4 refused a plan without `end_after` ("plan lacks ['end_after']"), against §1.1
  (default 4,000). Corrected in the commit that added this line (`raw/plan-default-check.txt`); a plan that names
  `end_after` runs the same on both. `plans/stub-park-2core.json` now leaves it out, so row `st2-J01-id` runs on
  the default.
- The optional rows have silent-stub rows too (`lists/stub-jtag-opt.txt`, `lists/stub-swd-opt.txt`: each must be
  red in `bits`; run as list steps, inside the gate of the stub run). `lists/selftest-swd.txt` is the runner's
  self-test of step `opt`: one stub row and one row whose plan file does not exist (a FAIL with the reason).

## 8 Fix 1 (2026-12-22, `DISPATCH-fix1.md`; what changed against r1 and §7)

- Cause: a blind round (`docs/plans/w11/blind-c4/STATUS.txt`) found five wrong chips that passed: four holes in the
  mandatory lists (H1 instruction code 0110, H2 twelve request checks, H3 ABORT bit 4, H4 a line reset clearing
  WDATAERR) and one in the `drv` columns (H5: a drive pulse between two clock edges).
- Rules: none changed. T4 and §3.4 always said when the chip drives and that it drives at no other time; the `drv`
  columns now judge that at every moment of the dump (§2.9, §3.10), not only at the clock edges. The windows are
  the rules' own: a JTAG drive change belongs to the TCK-low phase after the rise that makes it due (T4, T7), an SWD
  drive change to the SWCLK-high phase of the rise that makes it due (§3.4).
- Rows: J17-J27, J29, J30 and S17-S47 added to the mandatory lists, J28 to the optional JTAG list (§2.8, §3.9); every row of
  r1 is unchanged, word for word (`tests/test_tc_c4.py` pins them). `COVERAGE.md` (written by
  `test/judges/tc_c4/c4cov.py --md`) gives the rules, their classes, the row of each class and what a wrong chip of
  that class shows; the offline tests prove every line of it.
- Row grammar: stops `sl=` / `sh=` are accepted on `rst`, `rti` and `w` steps (§2.6, §2.8); every line that was
  valid before means the same.
- Numbers of r1 that the new rows pass: a row of §2.8 is 29 to 224 TCK cycles and at most 0.35 ms (J24-stops, with
  its stops); a row of §3.9 is at most 918 SWCLK cycles (S25-pe2-wcs at 2 MHz, 0.46 ms) and at most 0.9 ms
  (S38-lr-len, 893 cycles at 1 MHz).
- The gate-level rows are still J10-gl and S10-gl.
- Put to main: whether more than one value change inside the allowed half period should be a finding (§5).

## 9 Fix 2 (2026-12-23, `DISPATCH-fix2.md`; what changed against fix 1)

- Cause: the second blind round (`docs/plans/w11/blind-c4r2/STATUS.txt`) found wrong chips that passed every
  mandatory row: F1 (bypass and instruction register written by OR, 8 chips), F2 (the power-up state, 2), F3 (the
  reset counted as five rises, 1), F4 (a line reset taken only after more idle cycles, 4), F5 (bypass capturing 1
  on one path, 1) and the note N1 (a CTRL/STAT write of 0 ignored). The checks were right; the list of classes of
  fix 1 was cut from the sentences of this profile and was not complete.
- Method: the classes are now cut from the state space of the two specification models. `test/judges/tc_c4/c4pts.py`
  enumerates the points (state, how it was entered, TMS and TDI, instruction class, register content; for SWD the
  pairs the product is reduced to), generates at every point the chips of a fixed dictionary of wrong behaviours,
  each taken apart at the two clock rates, and shows for every chip the mandatory row and the columns that are red,
  or that a search finds it equivalent, or the rule that makes it a limit, or what is not established (§5). The
  second part of `COVERAGE.md` is printed from it and pinned by the offline tests, counts included.
- Rules, judge columns, peers, bench rows of r1 and fix 1: nothing changed. `jtag_judge.py`, `swd_judge.py`, the
  spec, synth and bus modules are byte for byte those of fix 1.
- Rows: J31-J54 (twelve walks, each at 1 MHz and at 2 MHz) and S48-S67 (ten rows, each at both rates) added to the
  mandatory lists (§2.8, §3.9), with their `st-` and `hc-` rows; every earlier row is unchanged, word for word
  (the offline test `t_points_rows` pins the sha256 of the rows of fix 1). They were added after the last blind
  measurement: no tester has tried them. This is the last repair of these lists
  (`docs/plans/w11/sv/MAIN-DECISIONS.md`, addendum 2026-12-23 (6)): what the lists do not establish is stated in §5
  and counted in `COVERAGE.md`, not chased with more rows.
- Numbers that the new rows pass: a row of §2.8 is 29 to 625 TCK cycles and at most 0.625 ms (J43-walk7); a row of
  §3.9 is at most 980 SWCLK cycles and 0.98 ms (S48-pts1). The lists grew from 2,921 to 13,597 TCK cycles (JTAG, 25
  to 49 rows) and from 21,362 to 37,596 SWCLK cycles (SWD, 45 to 65 rows); the rows of fix 2 are 8.0 ms and 12.2 ms
  of the peer's clock.
- The mandatory scope of §2.4 as the generated chips use it: instruction scans of exactly 4 bits (Update-IR is
  entered only with 4 bits shifted, so a reset out of the instruction column after the 4 bits is inside, as in
  J21-rst-ir, and one out of Capture-IR is not), IDCODE scans of at most 32 bits, at most 8 IR records in a row.
- New tools: `randrows.py` (random held-out rows from a seed) and `rejudge.py` with the bench step `rejudge:PATH`
  (§4). The gate-level rows are still J10-gl and S10-gl.

## 10 Repair 3 (2026-12-23, after the third blind round; what changed against fix 2)

- Cause: the measuring round (`docs/plans/w11/blind-c4r3/STATUS.txt`) found two faults of the checks and one of
  the generator, and measured the lists. K3: column `sig` of the SWD judge was red on a right chip for legal rows
  of the judge's own generator (9 of the round's 44 rows, 9 of the generator's 200 SWD rows of ten seeds, 0 of the
  65 mandatory rows). K1: the JTAG row parser refused a `w:` step that begins in Select-DR-Scan with a message
  about `e=sel`. G1: `randrows.py --proto jtag --n 20` ended without rows for 4 of 39 seeds.
- K3, the cause: until fix 2 the expectation of column `sig` was a prediction, written into `swd_spec.expect`, of
  what the decoder prints for the row's request list. The decoder frames requests by its own rule (the last 8
  samples, one sample taken in the turnaround after a read or a FAULT); the prediction did not hold that rule in
  every corner. The repair: the expectation is the decoder's own output on the correct wire of the row (§3.10).
  Chosen over keeping the prediction and listing the corners, because it leaves nothing of the decoder's framing
  for the judge to get wrong: any corner the decoder has, it has on the run's wire and on the correct wire alike.
  What it costs: column `sig` no longer holds an independent reading of the content for rows outside the lists
  (§5); for the rows of the lists the calibration still checks the decoder's reading against the request list.
  Excluding the shape from the grammar was not needed. The other columns and the JTAG judge are unchanged.
- K1: a limit of the row language, ruled by main: text only (§2.8), and the parser's message now names the rule.
- G1: the draw is total. An attempt that ends without a legal row is drawn again from the same stream, where the
  first stopped; a seed that gave its rows before gives the same bytes (the offline test `t_randrows_total` pins
  the sha256 of the round's own files). `--ext 1` is a second stream with keys of its own that also draws scans
  chained with `e=sel`, `idle:N` steps, and after a lost request 13 to 30 idle cycles and a 50-cycle line reset
  more often; `--max-cycles` gives rows as long as the lists' walks. What cannot be drawn is listed at the head of
  `randrows.py`.
- The lists: measured, not repaired (§5). `lists/` and `bench/` are byte for byte those of fix 2.
- Labels set right in `COVERAGE.md`: the chip `lrmin[err, idle]` from red to "idle count not established" (L3);
  the wording of the limit `lrmin[err, min]` (87 cycles high only with no idle cycle between, L4); the edge out
  of Update-IR x code and gaps longer than 8 idle cycles named as not being points (L1, L3).
- New files: `testers/rows-jtag.txt`, `testers/rows-swd.txt` (the tester's four rows), `testers/k3-swd.txt` (the
  44 rows of the round's set d); `test/judges/tc_c4/tests/srd_local.py` (test tool: the kept decoder source run
  without sigrok-cli; the calibration compares it with sigrok-cli on every wire).

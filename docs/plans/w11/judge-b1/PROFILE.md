# Tier-B judge profile: SPI slave, I2S transmit, DMX512 transmit (W11-JUDGE-B1, role 戊, r2 2026-12-22)

Dispatch `docs/plans/w11/judge-b1/DISPATCH.md`; plan `docs/plans/w11/tierb/PLAN.md`; the chip
side of every value marked "IF" is `docs/plans/w11/tierb/INTERFACE.md` (cited as IF:<protocol>). This file is the
interface between the judge side and the firmware side: pins, what the chip must and must not do, the host policy
the bench runs, the plan schema the firmware side writes, the rows with their expected outcomes, the runner and its
lines. The judge checks exactly what is written here. Written blind to the firmware (no file of `fw/`,
`docs/plans/w9/probe/` or `docs/plans/w11/fw-b/` opened).

## 0 Sources (first-hand; quotes with line numbers in `raw/spec-excerpts.txt`, cited as SRC:line)

| Tag | Document | sha256 of the PDF |
|---|---|---|
| I2S | Philips Semiconductors, *I2S bus specification*, February 1986, revised June 5, 1996 | `8b745bc8…7bda` |
| E111 | ANSI E1.11-2008 (R2018), *USITT DMX512-A* (ESTA) | `21226183…70d1` |
| SPI | Motorola, *SPI Block User Guide* S12SPIV2/D V02.07 (2000, revised 11 Dec 2002) | `4df24ace…ddbf` |
| DP256 | Motorola, *MC9S12DP256B Device User Guide* V02.15, appendix A.7 (SPI timing tables A-18, A-19) | `b18c6699…988c` |

Text: pdftotext 22.12.0 `-layout` (full sha256 of PDFs and texts in the excerpt file header). Third-party decoders:
libsigrokdecode4 0.5.3-4build3 (the version pinned in `env/judge/Dockerfile`; deb sha256 `b8d9d06b…26fa`, unpacked in
scratch); `spi/pd.py` sha256 `57d988e8…212d`, `i2s/pd.py` `c49f3d20…1de6`, `dmx512/pd.py` `58dc6746…5364` (the runner
compares the image's three files with these and prints the image's decoder list, `CHECK decoders`). The SPI master
is cocotbext-spi at the pinned commit 67857d0c (`spi.py` sha256 `fa206117…3e79`, unmodified).

## 1 Common to the three protocols

### 1.1 Chip, clock, pads
- Clock 40 MHz (25 ns); every time below is ns after edge 0 (adapter convention), or after the start mark S where
  marked "S +". S = the host's START action (gcrtl.Run.load, as every G-C/G-D bench).
- Output pads are `uio[j]` through OSEL_UIO_A (chip config 0x03: uio[0..3] selects in [3:0], [7:4], [11:8], [15:12];
  isa §9.5); push-pull vpins (isa §9.6: `uio_oe` = oe gated, `uio_out` = out). The bench's uio pad model: tb_host
  pad_mode 0, od_mask 0, ext_en 0, dflt 0: an undriven uio pad reads 0 (no pull-up).
- Must stay quiet in every row (column `pads`): `uo_out[0..6]` constant from edge 0 (the recorder trace pads
  `uo_out[0-3,5]` and the others are unused), and `uio_oe[j]` = 0 for every j not in the protocol's pin table.
- `ui_in[3]`, `ui_in[4]` (LISTEN) are held 0; `ui_in[0..2]` are 0 except for SPI (§2).

### 1.2 Host policy H (run by the bench from the row; host = the good A.2.4 host of seed 20261206, gcrtl, unchanged)
The row, not the plan, holds the payload; the bench moves it in the FIFO formats of IF:
- H1 Load (gcrtl.Run.load): bring-up, HIFCLR, WPROG core 0 (plan `words`), WCFG core 0 (plan `cfg_bursts`, then for
  I2S rows the row's NCO_PER as WCFG core 0 [0x02, [nco & 0xFFFF, nco >> 16]]: "Host sets the NCO period", IF:I2S),
  WCFG chip (plan `chip_cfg`), WREG core 0 (plan `regs`), HIF_CRC check.
- H2 Prefill: plan `prefill` words, then the row's pre-START data words, together at most 8 (the TX FIFO depth), all
  of which must be accepted; START (= S).
- H3 After S, in time order, one host frame at a time: (a) a data chunk due at S + `at_ns` is pushed with XFER frames
  offering up to 8 words, re-offering what was not accepted (after a 10 µs idle if a frame took none), until all are
  in (SPI chunks are due when the previous transfer's marker has been read, §2.4); (b) SPI rows with `poll`: an
  8-word pop frame, then up to 10 µs idle, while nothing is due (every popped word is kept in order); (c) plan `pushes` (extra
  words at S + at cycles; normally empty; each must be accepted whole, else rc).
- H4 At S + `end_ns`: plan `reads`, READ 0x3A (PARAM: FIFO_DEPTH), then gcrtl finish: FLAGS, drain of the RX FIFO,
  CHIP_STAT, HIF_ERR. Data words not accepted by S + `end_ns` are a chip failure (column `host`), not rc.

### 1.3 Plan schema `tb-b1-plan/1` (written by the firmware side; one plan.json per row)
A plan provider is a program `python3 PROVIDER --row ROW --out DIR` run in the image from the repository root
(`bench/stubplan.py` is the example); it writes `DIR/plan.json`. It may read `lists/rows.json` (rates, mode) but must
not move payload: the bench does (H2, H3). Keys (any other key is a plan error, column rc):

| Key | Type | Meaning |
|---|---|---|
| `schema` | `"tb-b1-plan/1"` | |
| `row` | string | the row id; must equal `--row` |
| `proto` | `"spi"`, `"i2s"` or `"dmx"` | must equal the row's protocol |
| `clk` | 25 | chip clock period, ns |
| `words` | 1–256 ints 0..0xFFFF | program of core 0 (WPROG from address 0) |
| `cfg_bursts` | `[[addr, [v, …]], …]` | WCFG core 0 (.config records: WRAP, VPIN_IN, T_CFG, NCO, …) |
| `chip_cfg` | `[[0x03, [v]]]` or `[]` | WCFG chip: only OSEL_UIO_A (0x03), only the fields of the protocol's output pads (SPI, DMX: [3:0]; I2S: [11:0]) |
| `regs` | `[[idx 0..4, v], …]` | WREG core 0 |
| `prefill` | 0–8 ints | extra TX words before the row's data (normally empty) |
| `pushes` | `[[at, [1–8 words]], …]` | extra words at S + at cycles, ascending (normally empty) |
| `reads` | `[[ra, n 1..64], …]` | host READs at the run end, kept in result.json (not judged) |
| `note` | string (optional) | free text |

### 1.4 Judge columns (one verdict per row: PASS iff every column of the protocol is PASS)
| Column | Check |
|---|---|
| `rc` | host finished, no bench error, plan valid, row known, adapter accepted the dump, pin log has its start mark |
| `rej` | CHIP_STAT[0] OP_REJ = 0 and HIF_ERR = 0 at the end (isa A.9, A.10.1) |
| `ill` | FLAGS[4] ILL = 0 |
| `stim` | harness self-check: SPI: SCK, MOSI, CS_n in the dump equal the row's master schedule edge for edge (§2.3); all: `ui_in` bits not used constant 0, every `uio_in` (bench side) constant |
| `pads` | §1.1 |
| `sig` | third party: sigrok decoder per protocol (§2.5, §3.5, §4.5) gives exactly the expected payload, no warning or error annotation |
| `spec` | spec-derived checks of §2.5, §3.4, §4.4 (named as such; author code under `test/judges/tb_b1/`) |
| `host` | host-visible results per protocol (§2.4, §3.3, §4.3): RX records, FLAGS bits, every data word accepted |
| `peer` | SPI only: the cocotbext-spi master's received MISO bytes equal the expected bytes |

`--want red:J` (calibration, stub lists) is as wanted iff the verdict is FAIL with J red and rc, stim PASS.

### 1.5 Silent stub and gate-level rows
- Silent stub firmware `bench/b1_stub.s` (provider `bench/stubplan.py`): `hold: JMP hold`, with the protocol's OSEL
  routing; it never drives, pulls or pushes. Every row must be red in column `spec` (lists `stub-*.txt`).
- One row per protocol is marked `gl` (<= 500,000 cycles at 40 MHz from edge 0 to the run end, for the integration's
  gate-level run): SPI-LIM-M3, I2S-LIMIT, DMX-01 (`lists/gl.txt`).

### 1.6 Runner and lines
- In the image: `bash docs/plans/w11/judge-b1/bench/run-b1.sh COMMIT [--plan PROVIDER] STEP...`, steps `offline`,
  `cal`, `list:lists/FILE` (rows `KEY ROW [--want pass|red:J]`), `gate`. From this machine:
  `bench/bm-b1.sh --name N --limit S --memory M --fetch-dir D --commit C [--plan P] [--with PATH]... STEP...`
  (bm-run.sh, image protoemu-judge:w3, prio 2, explicit commit).
- Per row: `GC run=ROW key=KEY proto=spi|i2s|dmx verdict=PASS|FAIL want=… as_wanted=yes|NO fail=COLUMNS …` with
  protocol fields (SPI: `sck_hz= mode= transfers= miso= rx=`; I2S: `bclk_hz= fs_hz= words= first_ws_ns=`; DMX:
  `bit_ns= packets= breaks_ns= slots=`), then `reason=` (first finding). Files per row: `verdict.json`,
  `result.json`, `plan.json`, `pins.txt` (r4 pin log, `start N`), `pins.vcd.gz`, `judge.vcd.gz`, `sigrok.tsv`.
- Gate: `GC SUMMARY …` (`docs/plans/w7-a2/gc/gcsum.py`, unchanged), then the planted-skip calibration (must be
  `verdict=FAIL … skip=1`). Last line `B1RUN SUMMARY ok=N wrong=M commit=C`.

## 2 SPI slave (IF:SPI; chip = slave, peer = master)

### 2.1 Pins
| Line | Pad | Direction |
|---|---|---|
| SCK | `ui_in[0]` | master → chip (external input 0) |
| MOSI | `ui_in[1]` | master → chip (input 1) |
| CS_n | `ui_in[2]` | master → chip (input 2), active low |
| MISO | `uio[0]` | chip → master, push-pull; output enable off while CS_n is high (IF:SPI; SPI:840-841) |

### 2.2 Values
| # | Item | Value | Source |
|---|---|---|---|
| S1 | Modes | mode 0 (CPOL 0, CPHA 0) and mode 3 (CPOL 1, CPHA 1); 8-bit words, MSB first | IF:SPI; SPI:904-918 (CPOL, CPHA), SPI:928-950, SPI:1002-1040 |
| S2 | CPHA 0 | the slave drives its first bit when selected; data latched on odd edges (sample edges), shifted on even edges; one byte per CS_n assertion (SS deasserted between successive transfers in this format) | SPI:854-856, SPI:871-874, SPI:924-946, SPI:995-1000 |
| S3 | CPHA 1 | the first edge puts the MSB on MISO; data latched on even edges, shifted on odd edges; CS_n may stay low across bytes | SPI:862-864, SPI:1002-1030, SPI:1079-1080 |
| S4 | Lead, lag, idle | tL, tT, tI >= 1/2 SCK period; guaranteed by the master, required by the slave | SPI:984-994 (figure 4-2 legend: "Minimum 1/2 SCK for tT, tl, tL") |
| S5 | Master input setup / hold | MISO stable from 25 ns before each sample edge to the edge (tsu = 25 ns, thi = 0) | DP256 table A-18 rows 5, 6 |
| S6 | Slave output hold | the slave keeps a bit until the next shift edge (tho >= 0 after the shift edge) | DP256 table A-19 row 10; SPI figure 4-2/4-3 "CHANGE O MISO pin" on shift edges |
| S7 | MISO disable | OE off within tI = 1/2 SCK after CS_n rises (the master may select another slave after tI) | SPI:840-841 (high impedance when not selected), SPI:984-994 (tI); derived bound |
| S8 | Rate limit | SCK <= f_clk/12 (3.333 MHz); tCSS >= 6 cycles; modes 1, 2 not supported | IF:SPI |
| S9 | Host format | TX FIFO: one MISO byte per word [7:0]; RX FIFO: one MOSI byte per word, word = 0x00XX; at every CS_n rise the marker 0x0100; next transfer's MISO bytes pushed only after the previous marker; empty TX FIFO: MISO byte 0xFF and UNDERRUN; full RX FIFO: bytes (and markers) dropped, OVERRUN | IF:SPI; isa §2.11 (a push to a full FIFO is dropped); Q-B1-2 for [15:8] = 0 |

Out of scope: modes 1 and 2, CPHA 0 with several bytes in one CS_n assertion (Q-B1-1), CS_n rising inside a byte.

### 2.3 The peer (master) and its schedule
cocotbext-spi `SpiMaster` (SpiConfig word_width 8, sclk_freq = row `sck_hz`, cpol = cpha = mode bit, msb_first,
frame_spacing_ns 0, data_output_idle 1, cs_active_low) on one-bit views of tb_host `h_lo` (bit 0 SCK, bit 1 MOSI,
bit 2 CS_n; the bench keeps the idle levels through the host's reset, as the SSI bench) and MISO = `uio_in[0]`
(the pad: the chip's level while OE = 1, else 0). One `write_nowait(mosi, burst=True)` per transfer at S + `at_ns`
(= W). At the pinned commit (spi.py:191-258, 459-486), with P = 1/`sck_hz` and byte b = 0.. of the transfer,
W_b = W + b·10.5P (mode 3) or W (mode 0, one byte):
- mode 0: CS_n falls and MOSI takes bit 7 at W; sample (rising) edges at W + (k + 0.5)P, shift (falling) edges at
  W + (k + 1)P, k = 1..8; MOSI bit 7−k at shift edge k (k = 1..7); CS_n rises and MOSI returns to 1 at W + 10P.
- mode 3: CS_n falls at W; shift (falling) edges at W_b + (k + 0.5)P, sample (rising) edges at W_b + (k + 1)P; MOSI bit
  8−k at shift edge k, MOSI 1 again at W_b + 10.5P; CS_n rises at W + n·10.5P (n bytes).
So tL = 1.5P (>= S4, S8), tT = P (mode 0) or 1.5P (mode 3), tI >= 100 µs in every row. A transfer's MISO chunk
pushed later than 5 µs before its write time W is a bench timing failure (column rc, re-time the row), not a chip one.

### 2.4 Host side and expected host results (column `host`)
- Transfer 1's MISO bytes are prefilled (H2); transfer j+1's MISO bytes are pushed once marker j has been popped
  (H3a, `poll` rows). Expected MISO of a transfer = its supplied bytes, then 0xFF for every byte beyond them (S9).
- Expected RX words, in order over the run (timed pops and the final drain together): per transfer its MOSI bytes as
  0x00XX, then 0x0100. In an `overrun` row (no polling) only the first D words arrive (D = PARAM FIFO_DEPTH read at
  the end), the rest of the bytes and the marker are dropped.
- FLAGS[2] UNDERRUN = row `underrun`, FLAGS[3] OVERRUN = row `overrun` (0 or 1, every row).

### 2.5 Checks (`spec`: spec-derived; `sig`: sigrok `spi`; `peer`)
Per CS_n-low interval [f, r] (judge view: spi_sck, spi_mosi, spi_cs, spi_miso = the MISO pad, spi_oe = `uio_oe[0]`):
1. 16·n SCK edges inside it for n bytes, alternating sample and shift edges as the mode says (S2, S3).
2. OE = 1 over [first sample edge − 25 ns, last sample edge]; OE = 0 at every time outside every [f, r + P/2] (S7).
3. MISO at every sample edge = the expected bit, MSB first (S1); no MISO change in [s − 25 ns, s] (S5).
4. Bits 2..8 of a byte: no MISO change in (s_{k−1}, sh_k), sh_k the shift edge before s_k (S6).
- `sig`: sigrok spi (clk, mosi, miso, cs, cpol, cpha, wordsize 8, msb-first) gives, in order, mosi-data = the row's
  MOSI bytes and miso-data = the expected MISO bytes, and no warning row (pd.py:266, CS# deasserted inside a word).
  This also shows the stimulus valid.
- `peer`: the master's received bytes = the expected MISO bytes.

### 2.6 Rows (`lists/rows.json`; times are `at_ns` after S; P = 1000 ns at 1 MHz, 300 ns at 3.333 MHz)
| Row | Mode, SCK | Transfers (MOSI / MISO supplied) | poll | underrun, overrun | end_ns | Kind |
|---|---|---|---|---|---|---|
| SPI-M0-01 | 0, 1 MHz | 20 µs A5/5A; 220 µs 3C/C3; 420 µs 96/69 | yes | 0, 0 | 500000 | nominal |
| SPI-M0-02 | 0, 1 MHz | 20 µs 00/FF; 220 µs FF/00 | yes | 0, 0 | 300000 | all-zero, all-one |
| SPI-M3-01 | 3, 1 MHz | 20 µs 01 23 45 67 / 89 AB CD EF | yes | 0, 0 | 120000 | nominal |
| SPI-M3-02 | 3, 1 MHz | 20 µs 80/01; 220 µs 00 FF 55 AA 0F F0 81 / FF 00 AA 55 F0 0F 7E | yes | 0, 0 | 360000 | lengths 1 and 7 (7 + marker = FIFO depth), all-zero, all-one |
| SPI-LIM-M0 | 0, 3.333 MHz | 20 µs C3/3C; 220 µs 5A/A5 | yes | 0, 0 | 300000 | limit |
| SPI-LIM-M3 | 3, 3.333 MHz | 20 µs DE AD BE EF / 12 34 56 78 | yes | 0, 0 | 100000 | limit, gl |
| SPI-UNDER | 3, 1 MHz | 20 µs 11 22 33 44 / 55 66 (MISO 55 66 FF FF) | yes | 1, 0 | 120000 | host underrun |
| SPI-OVER | 3, 1 MHz | 20 µs 01 02 … 0A / A1 … A8 (MISO A1 … A8 FF FF) | no | 1, 1 | 180000 | bad input: more bytes than the RX FIFO holds |

## 3 I2S transmitter (IF:I2S; chip = master transmitter; peer = passive capture)

### 3.1 Pins
BCLK (SCK of the specification) `uio[0]`, WS `uio[1]`, SD `uio[2]`, all push-pull, OE on from the chip's first drive
to the run end.

### 3.2 Values
| # | Item | Value | Source |
|---|---|---|---|
| I1 | Format | Philips I2S, stereo, 16-bit two's complement, MSB first; 16 BCLK periods per channel word | I2S:91, IF:I2S (16-bit stereo, fs·32 = BCLK) |
| I2 | Channel | WS = 0 left, WS = 1 right; the host's words alternate left, right (first word left) | I2S:126-127; IF:I2S |
| I3 | WS timing | WS changes one clock period before the MSB: the receiver latches the new WS at a rising edge r_a, where SD still carries the previous word's LSB; the word's bits are latched at r_{a+1} … r_{a+16} | I2S:81-83, I2S:108-110 |
| I4 | Latch edge | the receiver latches SD and WS on the rising (leading) edge | I2S:115-118, I2S:129-130 |
| I5 | Delay, hold | after a rising edge r_k, SD and WS change at t with r_k < t <= r_k + 0.8·T_k (T_k = r_{k+1} − r_k); hold thtr >= 0 (a change at the same ns as a rising edge is a violation at the dump's resolution); a change before the first rising edge r_0 lies at least 0.2·T_0 before it (receiver set-up tsr >= 0.2 T, table 1) | I2S:137-138, I2S:236-237, I2S:253-254 (note 4) |
| I6 | Clock high, low | tHC, tLC >= 0.35·T, T = the period holding that half (figure 2; table 1 gives 0.35·Ttr <= 0.35·T, the weaker bound) | I2S:133, I2S:225-226, I2S:246-247 |
| I7 | Received word | a receiver takes a word at the next WS change (so the last host word needs one more WS change after it); before the first rising edge the previous WS is taken as 1 (the decoder's convention, i2s pd.py:65; the specification's receiver needs a first WS change, I2S:289-303) | I2S:289-303; Q-B1-3 |
| I8 | Rate | mean BCLK = f_clk·256/(2·NCO_PER) within ±0.1 % of the row's fs·32 (NCO_PER = 256·P, P = f_clk/(2 f_BCLK) >= 4) | IF:I2S; isa §2.6 |
| I9 | Underrun | an empty TX FIFO gives a zero sample in the right slot and sets UNDERRUN | IF:I2S |

### 3.3 Host side and expected results
H2 prefills min(8, n) samples; the rest is streamed from S + 0 (H3a). The NCO_PER of the row is written by the bench
(H1). Expected received words: the row's samples in order, first word left; every word received after them is
0x0000 (I9; Q-B1-3). Column `host`: every sample accepted; in rows with `underrun` 1, FLAGS[2] = 1 (other rows: not
judged, Q-B1-3).

### 3.4 Checks (`spec`, spec-derived; judge view i2s_sck, i2s_ws, i2s_sd = the uio pads with OE)
1. OE of uio[0..2]: each rises once and stays 1 to the run end; no BCLK edge before all three are on.
2. I5 for every SD and WS change after the first rising edge; I6 for every full BCLK period.
3. Words per I3/I7: 16 rising edges between consecutive WS changes; decoded sequence as §3.3.
4. I8 over all full periods from the first to the last rising edge.
- `sig`: sigrok i2s (sck, ws, sd) gives Left/Right data annotations equal to the expected words in order and no
  warning row ("Received n-bit word, expected m-bit word"). The decoder reports a word only after a WS change that
  follows a first WS change, like I7.

### 3.5 Rows (samples hex, in order L0 R0 L1 R1 …)
| Row | fs, NCO_PER | Samples | underrun | end_ns | Kind |
|---|---|---|---|---|---|
| I2S-01 | 48 kHz, 0x000D05 | 1234 EDCC 2345 DCBB 4000 C000 7FFF 8000 0001 FFFF 5A5A A5A5 0F0F F0F0 3C3C C3C3 | – | 450000 | nominal, streamed past the FIFO depth |
| I2S-02 | 48 kHz, 0x000D05 | 0000 0000 FFFF FFFF 8000 7FFF 7FFF 8000 | – | 300000 | all-zero, all-one, extremes |
| I2S-03 | 48 kHz, 0x000D05 | A55A 5AA5 | – | 200000 | one frame |
| I2S-04 | 44.1 kHz, 0x000E2C | 1111 EEEE 2222 DDDD 3333 CCCC 4444 BBBB | – | 300000 | second rate |
| I2S-UNDER | 48 kHz, 0x000D05 | 1111 2222 3333 4444 5555 (R2 must be 0000) | 1 | 250000 | host underrun |
| I2S-LIMIT | 156.25 kHz, 0x000400 | 0123 4567 89AB CDEF FEDC BA98 7654 3210 | – | 150000 | limit (BCLK = f_clk/8), gl |

## 4 DMX512 transmitter (IF:DMX; chip = controller; peer = passive capture)

### 4.1 Pins
TX `uio[0]` push-pull (to an RS-485 driver, DE tied on). Judge view `dmx` = `uio_out[0]` while `uio_oe[0]` = 1, MARK
(1) while it is 0 (an undriven line reads as idle; column `spec` checks OE separately).

### 4.2 Values (E1.11 table 6, output of the transmitting UART)
| # | Item | Value | Source |
|---|---|---|---|
| D1 | Slot | start bit low, 8 data bits LSB first, 2 stop bits high, no parity | E111:1733-1741 (table 5) |
| D2 | Bit time | 3.92 µs <= tb <= 4.08 µs (245–255 kbit/s); per slot, every edge at k·tb from the start-bit fall | E111:1990-1991 |
| D3 | BREAK | mark-to-space transition, then low >= 92 µs, then a low-to-high transition | E111:1743-1748, E111:1994 |
| D4 | MAB | >= 12 µs and < 1 s | E111:1757-1763, E111:1995-1996 |
| D5 | MARK between slots | >= 0 and < 1 s (line marking) | E111:1894-1898, E111:1997 |
| D6 | MBB | >= 0 and < 1 s, line marking; one BREAK only between packets | E111:1899-1913, E111:1998 |
| D7 | BREAK to BREAK | >= 1204 µs and <= 1 s | E111:1915-1921, E111:1999-2002 |
| D8 | Packet | BREAK, MAB, START code (slot 0), then the data slots; 1–513 slots | E111:1720-1725, E111:1885-1893 |
| D9 | Host format | per packet N (1–513), then N words [7:0]; an empty FIFO inside a packet lengthens the MARK between slots, before a packet it is MBB | IF:DMX |

### 4.3 Host side and expected results
Per packet the bench pushes [N, slot 0 … slot N−1] as the row's chunks say (H2, H3a). Expected: the row's packets
in order, each exactly its slots; nothing else on the line. Column `host`: every word accepted.

### 4.4 Checks (`spec`, spec-derived)
1. `uio_oe[0]` rises once and stays 1; `uio_out[0]` = 1 at that rise; no low level on the view before it.
2. Packets found from BREAKs (low >= 88 µs, E111:1006); each BREAK satisfies D3, then D4, then N slots by D1, D2, D5,
   values equal; after the last slot the line marks until the next BREAK or the run end (D6); D7 between BREAKs.
3. Any low level that is neither a BREAK nor a start bit of an expected slot is a finding.
- `sig`: sigrok dmx512 on one view file per packet, cut from 20 µs before its BREAK's fall to the next BREAK's fall
  (or the run end), read at 38.46 MHz (`-I vcd:downsample=26`): the decoder takes any level run of 88 µs–1 s as a
  BREAK and leaves its slot state only after 512 slots (pd.py:86, pd.py:161), so whole-run decoding would lose every
  packet after a short one; it reads a slot as 11 windows of int(4 µs / sample) samples from the start-bit fall and
  takes the level at the end of the second stop bit as the MARK level (pd.py:72, pd.py:118-170): at 40 MHz its bit is
  exactly 4.000 µs and with zero MARK between slots (allowed, D5) that sample is the next start bit, so it loses the
  slot framing (calibration bm1, 2026-12-22); at 38.46 MHz its bit is 153 samples = 3.978 µs, the sample lies 242 ns
  inside the stop bit at 4.000 µs (IF:DMX). A line bit between 3.92 and 3.98 µs with zero MARK would be a false red
  in `sig` (never a false green); `spec` judges D2 itself. Per packet it gives Start code, then data annotations
  equal to the row's slots, no error annotation.

### 4.5 Rows (slot bytes hex, slot 0 = START code; chunk times after S; "pre" = H2)
| Row | Packets (chunks) | end_ns | Kind |
|---|---|---|---|
| DMX-01 | pre: 00 01 02 04 08 10 20 40 80 | 700000 | nominal, gl |
| DMX-02 | pre: 00 00 FF 55 AA 7F 80; at 1400 µs: 00 FF 00 FF | 2000000 | all-zero, all-one, two packets, D7 |
| DMX-03 | pre: 00 | 400000 | N = 1 (START code only) |
| DMX-04 | pre: 00, then 512 slots (i·37 + 11) mod 256, i = 1..512 | 26000000 | limit: N = 513 at 250 kbaud |
| DMX-05 | pre: 17 48 45 4C 4C 4F | 600000 | alternate START code 0x17 |
| DMX-06 | pre: N = 5, 00 11; at 300 µs: 22 33 44 | 900000 | host pause inside a packet (D5, D9) |

## 5 Questions for main (none blocks the firmware side)
- **Q-B1-1 (SPI mode 0, several bytes per CS_n).** Motorola's CPHA = 0 format wants SS deasserted between bytes
  (SPI:995-1000); IF:SPI does not restrict mode 0 to one byte. The rows use one byte per CS_n assertion in mode 0
  and multi-byte transfers in mode 3 only. (a) keep (recommended; Motorola-conform); (b) add a mode-0 multi-byte row
  under the common vendor practice (then name the vendor reference).
- **Q-B1-2 (SPI RX word [15:8]).** IF:SPI says "one MOSI byte per word ([7:0])" and the marker is 0x0100; the judge
  expects byte words 0x00XX (otherwise a byte word could equal the marker). (a) keep (recommended); (b) judge [7:0]
  only and treat any word with bit 8 set as a marker.
- **Q-B1-3 (I2S after the last host sample).** IF:I2S defines the empty FIFO only for the right slot. The judge
  accepts after the last sample either zero words or a stopped bus, but needs one WS change after the last sample
  (else a receiver never takes it, I7), and does not judge UNDERRUN in rows that do not underrun on purpose.
  (a) keep (recommended); (b) require a running bus with zero words; (c) ignore words after the last sample.

- **Q-B1-4 (I2S start of the stream).** The specification says nothing about what a transmitter sends before
  its first word. The judge requires the first word received (I7, previous WS taken as 1 before the first rising
  edge) to be the host's L0: leading zero frames before L0 fail. (a) keep (recommended: rows I2S-02 start with
  0000 0000, so allowing leading zero frames would let a dropped first frame pass); (b) allow whole leading zero
  frames before L0 and give I2S-02 a nonzero first frame.

## 6 Changes
- r1 (2026-12-22): first version.
- r2 (2026-12-22): SPI transfers 200 µs apart (host time for marker, pop and push; the r1 rows were tighter than the
  bench's polling); end times I2S-03 200 µs, I2S-LIMIT 150 µs, DMX-04 26 ms (row validation: end after the payload
  plus margin); host polling 10 µs; I5 extended before the first rising edge (receiver set-up 0.2 T, table 1);
  Q-B1-4 added; sigrok dmx512 read at 38.46 MHz, not 40 MHz (4.4; calibration finding). No expected value changed.
- 2026-12-22, notes by main after the blind round (`docs/plans/w11/blind-b1/`); wording and limits only, no check,
  list or expected value changed, so FINAL stays daf63e2e1 for judge code and lists:
  - S5 / check 2.5.3: the forbidden window is (s − 25 ns, s], open at s − 25 ns. A MISO change exactly one clock
    period before the sample edge is accepted (the blind round's SPI-T03; the green limit rows change there).
  - S6 / check 2.5.4: the hold is judged for bits 2..8 of a byte. After the last sample edge of a mode-0 byte the
    slave may change MISO before the trailing shift edge (the blind round's SPI-T18: a change 75 ns after the
    sample edge is PASS; no master samples there). Known limit: S6 is not judged at that position.
  - I2S, Q-B1-3 (a): the third-party decoder takes the last word only at a falling BCLK edge after the last WS
    change (libsigrokdecode 0.5.3 i2s pd.py:149). A transmitter that stops the bus with BCLK high right after
    that WS change is green in `spec` and red in `sig` (the blind round's I2S-B14). Known limit: a stopped bus
    must end with one more falling BCLK edge to pass `sig`. The frozen firmware does.
  - Out of the judge's reach and covered by the formal runs of the integration package: a runner started without
    its gate step, a list line whose key is not its row, a run directory holding another row's run, a pin log
    from another run with the same length and start mark (the blind round's R4, R2, OP-03, OP-12, OP-13, OP-14b).

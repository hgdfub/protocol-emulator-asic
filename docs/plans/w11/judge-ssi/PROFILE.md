# SSI profile for G-D: absolute-encoder slave, master clock 500 kHz (W11-J, role 卯, r2 2026-12-21; changes from r1 in §9)

Dispatch `docs/plans/w11/judge-ssi/DISPATCH.md`; settlement `docs/plans/w11/sv/MAIN-DECISIONS.md`.
This file is the interface between the judge side and the firmware side: the protocol subset, the pin table, the
peer's behaviour per row, the A/B perturbation, the plan schema the bench executes, the runner's command line and its
output lines. The firmware author starts from it; the judge checks exactly what is written here.

**Source.** SICK "SSI Interface Description" 8027422/2022-02-08 (en), sha256 `5af8f135…eddaa212`, fetched 2026-12-21;
text read with the Claude Code Read tool, the figures read from the PDF's vector drawing (stdlib zlib,
`raw/pdfforms.py`). Quotes Q1–Q16 and the figure coordinates: `raw/sick-8027422-excerpt.txt` (cited below as
"Qn" and "fig. 2 geometry"). Other vendors are cited only where SICK is silent, each named.

## 1 Protocol values

| # | Item | Value | Source |
|---|---|---|---|
| P1 | Position width n | **24 bits**, no error bits (> 16: the chip's 16-bit OSR needs a second pull inside a frame) | SICK §3.7 KH53, Q14 ("Clock 1–24: Position bits", "no defined error bits") |
| P2 | Code | **binary** (natural binary of the position) | Q11 (Gray or binary, configurable); Gray is only "preferentially" used (Q10) |
| P3 | Bit order | **MSB first**, LSB last | Q4, Q5 |
| P4 | Bit time | **T = 2000 ns** (500 kHz), the master's clock period; duty 50 % (low T/2, high T/2) | role and rate of the draw (`docs/plans/w9/gd/draw/README.md:33-35`); SICK does not fix the duty, fig. 2 draws equal halves (fig. 2 geometry: 175–178 units each of a 348.3-unit T) |
| P5 | CLOCK idle level | **high** | fig. 2 geometry (clock high before time 1 and after time 3); fig. 3 ("Clock +" high in the clock break) |
| P6 | Clock edges per frame | **n + 1 = 25 falling and 25 rising edges**, first edge falling, last edge rising | fig. 2 geometry: 5 falls and 5 rises around 4 data cells (MSB, one, a break, LSB); the LSB cell ends at time 3 = the last rising edge. §3.1 AHS/AHM36 figure: 15 bit cells between 16 falls and 16 rises. SICK's "Clock 1–24" numbering (Q14, Q16) counts the bit cells (rise to rise); the first low pulse is the load |
| P7 | Latch | the first falling edge F1 (time 1) latches the position; DATA stays at the idle level (high) until the first rising edge R1 | Q3; fig. 2 geometry (data high until the transition starting at 1038.25, right after time 2 at 1033.25) |
| P8 | Data edges | bit k (k = 1 MSB … 24 LSB) is driven at the rising edge R_k: the DATA change for bit k lies in **[R_k, R_k + T/2)**, i.e. tv < T/2 = 1000 ns | Q4, Q5; Q8 "tv Delay time for the clock tv < T/2" (tv arrow from a rising edge to the end of the data transition) |
| P9 | Master sample edge | **falling edges F2 … F25**: bit k is taken at F_{k+1} = R_k + T/2. F1 takes no position bit (it latches); a master that samples all 25 falls gets DATA's idle level 1 first | fig. 2 geometry (each bit cell holds one falling edge; the LSB cell holds the last fall 2363.16, then time 3); Q6 ("received the least significant bit" before time 3) |
| P10 | DATA after the LSB | DATA goes **low** after the LSB is taken: one change to 0 (if the LSB is 1) in **(F25, R25 + T/2)**; none if the LSB is 0 | fig. 2 geometry: the fall to low runs from 2491.43 to 2531.48, after the last fall (2363.16) and just before time 3 (2539.81). The window also holds the other readings: POSITAL "the last rising edge … switches the data line to low"; EPC TB529 "after the last falling edge … pulls the dataline low" (`docs/plans/w9/gd/draw/raw/check-ssi-search.json`). Question Q-J1 |
| P11 | tm | DATA stays low, then rises once to high at **t_up = F25 + tm, 15 µs ≤ tm ≤ 25 µs**; the firmware picks any tm in the range | Q8 "tm Time 15 µs to 25 µs"; fig. 2 geometry: the tm arrow runs from the last falling edge (2363.16) to time 4 (2853.12), where data rises |
| P12 | DATA idle level | **high**: from t_up until the next F1, no DATA change | fig. 2 geometry (data high before time 1 and after time 4) |
| P13 | Pause Tp | from the last rising edge R25 of a frame to the next F1: Tp > tm; the bench's minimum is **Tp = 26 µs** (= 13 T > tm max 25 µs) | Q9 (figure 3 caption); fig. 3 geometry: the Tp arrow runs from the last rising edge (1563) to the next first falling edge (2195) |
| P14 | New position | asynchronous SSI mode: the position latched at frame j's F1 is the host-supplied position p_j of the row (one per frame, in order) | Q12 (asynchronous mode); Q3; Q7 (new values after tm) |
| P15 | Power-up | before START the chip does not drive DATA (`uo_out` "not driven" = 0, isa §9.6). From edge 0 to the first F1, DATA may change once, 0 → 1 (taking the idle level), at any time (also before the start mark S, which lies after the chip's START, §9); the first F1 comes 20 µs after S | bench convention (SICK silent on power-up); 20 µs = 800 chip cycles |

Out of scope (the master never does it; SICK §2.2 silent, product sections differ): extra or missing clocks (TTK70
outputs 0 for extra clocks, Q15), a clock sequence during tm (repeat of the same value: POSITAL "multiple
transmission"; SICK asynchronous mode: the master must tolerate the same value twice, Q13), error bits, Gray code,
synchronous SSI mode, other clock rates, cable delay compensation.

## 2 Pins (judge's pin table; DECL lines for the autonomy check)

| Line | Pad | Direction | Notes |
|---|---|---|---|
| CLOCK | `ui_in[0]` | peer → chip | external input 0 (isa §9.4; VPIN_IN code 0). DECL `peer_inputs: ["ui_in_0"]` |
| DATA | `uo_out[4]` | chip → peer, push-pull | crossbar code 1 + i (vpin i of core 0) in chip config OSEL_UO_B (0x01) field [9:5] (isa §9.5). DECL `chip_outputs: ["uo_out_4"]`, `bit_time_ns: 2000` |

- Not used and must stay quiet (judge column `pads`): `uo_out[0-3,5]` (trace pads, isa §9.11; the R1 recorder owns
  them), `uo_out[6]`, every `uio` (uio_oe stays 0). `ui_in[4]` (LISTEN, isa §9.3) and `ui_in[1-3]` are held 0 by the
  bench; the host pins `ui_in[5-7]`, `uo_out[7]` are the host link.
- The bench drives CLOCK high from time 0, before rst_n rises (r4 bench convention, GD-FROZEN §3.1). The host's reset
  (test/host/hostdrv.Host.reset) writes ui_in[4:0] = 0 with rst_n = 0; the bench puts CLOCK back to 1 at the next
  falling clock edge, still in reset (bench/ssi_tests.py clock_idle_high), so CLOCK is 1 at rst_n's rise and at edge 0.
- `uio` pads: tb_host pad_mode 0, od_mask 0, ext_en 0, dflt 0 (every uio pad reads 0 unless the chip drives it).

## 3 The peer (master) and the A/B perturbation

- Peer: cocotbext-spi `SpiMaster` (pinned 67857d0c, `test/ledger.yaml` entry cocotbext-spi) with SpiConfig
  word_width 25, sclk_freq 500 kHz, cpol 1, cpha 0, msb_first, frame_spacing_ns 0, no chip select (cs_name None, so
  no CS line exists). SCLK = tb_host `h_lo` (ui_in[4:0]: bit 0 is CLOCK, bits 4:1 stay 0); MISO = a one-bit view of
  `uo_out[4]`; MOSI = a dummy object wired to nothing. At this commit a CPOL 1 / CPHA 0 word starts one period after
  `write()`, falls first, has 25 falls and 25 rises with 50 % duty, and its last rise comes T/2 after its last fall
  (the clock is stopped after the 25th sample and SCLK set back to 1): exactly the P6 frame. Its 25 samples (one per
  falling edge) are the recorded word: expected `(1 << 24) | p_j` (the first bit is DATA's idle level at F1).
- Schedule per row (`lists/rows.json`): F1 of frame 1 at S + `first_ns`; frame j+1's F1 at R25 of frame j + `pause_ns`;
  F_k = F1 + (k − 1)·T, R_k = F_k + T/2; the run ends at S + `end_ns`. S = the host's START action (the r4 start
  mark of the pin log), all times whole ns after edge 0.
- A/B pair (one declared perturbation, receipt rule (2)): **A = row SSI-AB-A** (one read, position 0x5A3C96, MSB 0);
  **B = row SSI-AB-B** = A with the first clock sequence later by one period T (first_ns 20000 → 22000): every edge
  of that frame moves by +2000 ns; host plan, position and run end are those of A. Reaction (GD-FROZEN §3.1 `reaction`
  text): the master's first falling edge (time 1, CLOCK) decides that the chip latches and drives the MSB (0) on DATA
  at the first rising edge (time 2), SICK §2.2 (Q3, Q4). E = A's F1 (B's CLOCK still high); R = A's DATA fall after
  R1; L = (T/2 + chip delay)/T, about 0.5–0.6 bits.

## 4 Rows (`lists/rows.json`; the plan provider reads the positions there)

| Row | What | Positions (hex, 24 bit) | first_ns | pause_ns | end_ns |
|---|---|---|---|---|---|
| SSI-01 | single read | 5A3C96 | 20000 | – | 129000 |
| SSI-02 | back-to-back at the minimum pause | 123456, EDCBA9, 555555 | 20000 | 26000 | 279000 |
| SSI-03 | MSB 0 | 7FFFFF | 20000 | – | 129000 |
| SSI-04 | MSB 1 | 800000 | 20000 | – | 129000 |
| SSI-05 | all zero | 000000 | 20000 | – | 129000 |
| SSI-06 | all one | FFFFFF | 20000 | – | 129000 |
| SSI-AB-A | A of the A/B pair | 5A3C96 | 20000 | – | 129000 |
| SSI-AB-B | B: first clock sequence one period later | 5A3C96 | 22000 | – | 129000 |

Expected outcome with a correct firmware: every row PASS (`lists/ssi.txt`, `--want pass`). With the silent stub
firmware (drives DATA high, never answers): every row red in column `ssi` (`lists/stub.txt`).

## 5 Plan schema (written by the firmware side; one plan.json per row)

A plan provider is a program `python3 PROVIDER --row ROW --out DIR` run in the image from the repository root; it
writes `DIR/plan.json`, takes the row's positions from `lists/rows.json`, and prints nothing the bench reads. Keys
(any other key is a plan error, column `rc`):

| Key | Type | Meaning (executed by the bench in this order) |
|---|---|---|
| `schema` | `"gd-ssi-plan/1"` | |
| `row` | string | the row id; must equal `--row` |
| `clk` | 25 | chip clock period in ns |
| `words` | list of 1–256 ints 0..0xFFFF | program of core 0 (WPROG core 0 from address 0) |
| `cfg_bursts` | list of `[addr, [v, …]]` | WCFG core 0 (the .config records, WRAP, NCO, …) |
| `chip_cfg` | list of `[addr, [v, …]]` | WCFG chip (unit 3); only address 0x01 (OSEL_UO_B) with only field [9:5] nonzero (DATA on `uo_out[4]`, §2) |
| `regs` | list of `[idx, v]` | WREG core 0 |
| `prefill` | list of 0–8 ints | TX FIFO words of core 0 before START; all must be accepted |
| `pushes` | list of `[at, [v, …]]` | after START: at cycle S + `at` (ascending, ≥ 0) one XFER push of ≤ 8 words; all must be accepted |
| `reads` | list of `[ra, n]` | host_if READs after the run end, kept in result.json (not judged) |
| `note` | string (optional) | free text |

The bench (as `docs/plans/w7-a2/gc/gcrtl.Run.load`): bring-up, HIFCLR, WPROG, cfg_bursts, chip_cfg, regs, HIF_CRC
check, prefill, CTRL START (= S); the master's schedule; the pushes; wait to S + end_ns; reads; then FLAGS, drain of
the RX FIFO, CHIP_STAT, HIF_ERR. Host: the good A.2.4 host of seed 20261206 at T = 25 ns, as every G-C bench.

## 6 Judge columns (one verdict per row: PASS iff every column PASS)

| Column | Check |
|---|---|
| `rc` | the host finished, no bench error, the plan is valid, the adapter accepted the dump, the pin log has its start mark |
| `rej` | CHIP_STAT[0] OP_REJ = 0 and HIF_ERR = 0 after the run (isa A.9, A.10.1) |
| `ill` | FLAGS[4] ILL = 0 (isa A.9) |
| `stim` | harness self-check: CLOCK in the dump equals the row's schedule edge for edge (P4–P6, P13); `ui_in[1-4]` and the uio pad levels constant |
| `pads` | `uo_out[0-3,5,6]` constant and every `uio_oe` 0 from edge 0 to the end (§2) |
| `sig` | third party: sigrok `spi` (CLK = CLOCK, MISO = DATA, no CS, cpol 1, cpha 0, msb-first, wordsize 25) decodes one word per frame, in order equal to `(1 << 24) \| p_j`, and no warning row |
| `ssi` | spec-derived checks of §1 per frame: 25 falls and 25 rises (P6); DATA 1 at F1 and no change in [F1, R1) (P7); every DATA change inside the frame in some [R_k, R_k + T/2), at most one per window (P8); DATA at F_{k+1} = bit k of p_j, MSB first (P3, P9), with the MSB's change (if MSB 0) in [R1, R1 + T/2); the low after the LSB (P10); one rise with 15 µs ≤ tm ≤ 25 µs (P11); no DATA change from that rise to the next F1 or the run end (P12); before the first F1 (from edge 0) at most one change, 0 → 1 (P15) |
| `peer` | the master's 25-bit samples, frame by frame, equal `(1 << 24) \| p_j` |

Calibration (synthetic VCDs, before any firmware): each check red just outside its threshold and green just inside;
sigrok decodes the good file to the expected word and a file with one clock missing differently.

## 7 Runner and output lines

- In the image: `bash docs/plans/w11/judge-ssi/bench/run-ssi.sh COMMIT STEP...` with steps `offline`, `cal`,
  `list:lists/FILE` (rows `KEY ROW [--want pass|red:COLUMN]`, the plan from `SSI_PLAN=PROVIDER`, default the stub
  provider), `gate`, `abdiff`. From this machine: `docs/plans/w11/judge-ssi/bench/bm-ssi.sh --name N --limit S
  --memory M --fetch-dir D --commit C [--plan PROVIDER] [--with PATH...] STEP...` (prio 2, explicit commit).
- Per row: `GC run=ROW key=KEY proto=ssi verdict=PASS|FAIL want=… as_wanted=yes|NO fail=COLUMNS clock_ns=2000
  clock_hz=500000 frames=N starts=t1,… tm_ns=… values=… reason=…` (starts and tm in ns after edge 0 and after F25;
  receipt rules (3) and (5)); files per row: `verdict.json`, `result.json`, `plan.json`, `pins.txt` (r4 pin log with
  `start N`), `pins.vcd.gz`, `sigrok.tsv`, `judge.vcd.gz`.
- Gate: `GC SUMMARY listed=… pass=… fail=… skip=… … verdict=OK|FAIL` (`docs/plans/w7-a2/gc/gcsum.py`, unchanged),
  then the planted-skip calibration (must say `verdict=FAIL … skip=1`). The runner's last line:
  `SSIRUN SUMMARY ok=N wrong=M commit=C`.

## 8 Questions for main (none blocks the firmware)

- **Q-J1 (P10, the instant DATA goes low after the LSB).** SICK draws the fall after the last falling edge and just
  before time 3 (figure only; the text says nothing); POSITAL puts it at the last rising edge, EPC after the last
  falling edge. The judge accepts any one change in (F25, R25 + T/2), which holds all three readings and keeps the
  LSB stable at its sample edge. (a) keep this window (recommended); (b) SICK's drawing only, (F25, R25];
  (c) POSITAL only, [R25, R25 + T/2). A firmware that drops DATA at R25 + a few cycles passes all three.
- **Q-J2 (the start mark S and the chip's START).** On the build machine (stub firmware, commit 62d49eed9) DATA rose
  at 44600 ns after edge 0 while S = s_r × 25 ns = 46150 ns: the stub's first instruction ran 62 cycles before S.
  gcrtl.Run.load takes s_r = frame_action(CTRL frame, 24), the last bit of the 3-byte CTRL frame, while the chip acts on
  START earlier (the third byte is the response byte). The judge no longer requires DATA to stay still before S (P15,
  r2). For the integration's autonomy check this matters: r4 (A7) wants no declared pin change in (T_rel, S), and an
  SSI firmware that takes DATA's idle level right after START changes uo_out[4] inside that interval. (a) main sets the
  start mark from the CTRL frame's action bit (a G-C bench change, main's call); (b) the firmware waits at least
  about 100 cycles after START before driving DATA high (works with the current S); (c) the integration treats this
  case as allowed. Recommended (b) for this wave (no change to frozen bench code), noted for (a) later.

## 9 Changes

- r2 (2026-12-21, after the first build-machine run of the stub rows): P15 allows the power-up rise before S (Q-J2);
  §2 says how the bench keeps CLOCK high through the host's reset. Every firmware that met r1 meets r2.

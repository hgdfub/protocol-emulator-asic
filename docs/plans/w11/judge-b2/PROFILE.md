# Tier-B judges B2: NEC IR transmit and receive, Wiegand receive, quadrature counter, pulse capture (W11-JUDGE-B2, role 己, r5 2026-12-22)

Dispatch `docs/plans/w11/judge-b2/DISPATCH.md`; plan `docs/plans/w11/tierb/PLAN.md`; interface
`docs/plans/w11/tierb/INTERFACE.md` (cited "IF" with its table row). This file is the interface between the judge side
and the firmware side: pins, protocol values with their sources, what the chip must and must not do, the rows with
expected outcomes, the plan schema, the bench's own host actions, the runner and its output lines. The judge checks
exactly what is written here. Written blind to the firmware (`docs/plans/w9/probe/`, `fw/`, `docs/plans/w11/fw-b/`
not opened).

**Sources** (quotes, URLs and sha256 in `raw/spec-excerpts.txt`, cited [V]n, [R]n, [F]n, [H]n):
[V] Vishay "Data Formats for IR Remote Control" 80071 Rev. 2.3 (IR-receiver maker); [R] Renesas AN-1184 "Remote
Control IR Receiver / Decoder" (2022); [F] Farpointe Data "Wiegand Data Format" 01546-002 Rev. 1.1 (a reader maker's
document quoting SIA AC-01; SIA AC-01 itself is sold by SIA/ANSI and its only free copy refused automated access, so it
was not read first-hand: question Q-B2-1); [H] Avago/Broadcom HCTL-2032/2022 data sheet AV02-0096EN (quadrature
decoder maker). The NEC uPD6121 data sheet could not be fetched (every mirror behind a bot check). Third-party decoders:
sigrok `ir_nec`, `wiegand`, `graycode` of libsigrokdecode 0.5.3 (deb sha256 b8d9d06b…26fa, pinned in
`protoemu-judge:w3`); the image has no pulse-capture decoder.

Clock 40 MHz, P = 25 ns. Times below are ns (or µs, ms as written) after the bench start mark **S** (the host's CTRL
START action, gcrtl `s_r`, S = s_r × 25 ns after edge 0), unless "after edge 0" is written.

## 0 Common

### 0.1 Pins and pads (bench: `test/host/tb_host.v`, pad_mode 0, od_mask 0, dflt 0, ext_en 0)

| Program | Line | Pad | Direction, idle | Source |
|---|---|---|---|---|
| nec_tx | LED | `uio[0]` | chip → peer, push-pull, 1 = LED on; the line level is `uio_out[0]` while `uio_oe[0]` = 1, else the bench's 0 | IF NEC transmitter |
| nec_rx | IR | `ui_in[0]` | peer → chip; idle 1, 0 during a carrier burst (output of an IR receiver module) | IF NEC receiver |
| wiegand | DATA0, DATA1 | `ui_in[0]`, `ui_in[1]` | peer → chip; idle 1; a 0 bit is a low pulse on DATA0, a 1 bit on DATA1 | IF Wiegand; [F] F3 |
| quad | A, B | `ui_in[0]`, `ui_in[1]` | peer → chip | IF quadrature |
| pulse | IN | `ui_in[0]` | peer → chip | IF pulse capture |

- Every other `ui_in[0-4]` is held 0 (`ui_in[4]` = LISTEN inactive); `ui_in[5-7]`, `uo_out[7]` are the host link.
- Must stay quiet from edge 0 to the run end (column `pads`): `uo_out[0-6]` constant (the trace pads `uo_out[0-3,5]`
  belong to the R1 recorder); every `uio_oe` 0, except `uio_oe[0]` for nec_tx (0 → 1 once, before the first burst).
- The host's reset (hostdrv `Host.reset`) writes `ui_in[4:0]` = 0 while rst_n = 0; the bench puts the row's idle
  levels back at the next falling clock edge, still in reset, so the inputs are at their idle levels at edge 0.
- Stimulus grid: every peer edge lies at S + 25 k + 10 ns (k integer): never on a clock edge (edges at 25 k and
  25 k + 12.5 after edge 0). The rows give nominal times; the bench and the judge both use `snap(t) = 25·⌊t/25⌋ + 10`.
  Expected values are computed from the snapped stimulus.

### 0.2 What every row checks (columns; a row is PASS iff every column of its program is PASS)

| Column | Check |
|---|---|
| `rc` | the host finished, no bench error, the plan is valid (§0.4), the adapter accepted the dump, the pin log has its start mark, the row is known, every bench host action (push, pop, X read) happened in its window |
| `rej` | CHIP_STAT[0] OP_REJ = 0 and HIF_ERR = 0 after the run (isa A.9, A.10.1) |
| `ill` | FLAGS[4] ILL = 0 |
| `ovr` | FLAGS[3] OVERRUN equals the row's `overrun` (false on every row but PC-OVR) |
| `stim` | harness self-check: the input pads in the dump equal the row's snapped stimulus edge for edge; the other `ui_in[0-4]` and every `uio_in` constant |
| `pads` | §0.1 quiet pads |
| `sig` | third-party decode, per program §1-§4 (none for pulse capture) |
| `spec` | the spec-derived checks of §1-§4; for pulse capture the column is named `contract` (author contract, §5); for nec_rx, wiegand and pulse also the drained end of §0.3 (r5) |

### 0.3 The bench's own host actions (judge side; defined by the row, not by the plan)

Bring-up, HIFCLR, WPROG core 0, the plan's `cfg_bursts`, `chip_cfg`, `regs`, HIF_CRC check, `prefill`, CTRL START (= S)
as `docs/plans/w7-a2/gc/gcrtl.Run.load` (unchanged); then, in time order:
- nec_tx: for every command of the row at S + `at_ns`, one XFER push of its words (IF: H = 0x0000 then the two frame
  words for a frame, H = 0x0001 for a repeat code; IF "H != 0: a repeat code"); every word must be accepted (rc).
- nec_rx, wiegand, pulse: at S + every `pops_ns` of the row, one XFER pop of up to 8 words of core 0's RX FIFO
  (Wiegand rows with more than 8 record words pop between frames, outside every TR window).
- quad: at every `read` of the row's script, one READ of X (RA 0x02, isa A.9) inside the row's quiet window.
- every program: at S + `end_ns` the plan's `reads` (kept, not judged), then gcrtl `finish` (FLAGS, drain of the RX FIFO,
  CHIP_STAT, HIF_ERR) and one READ of PARAM (RA 0x3A; FIFO_DEPTH = [3:0]).
The chip's RX records of a row = every word popped (timed pops, then the drain), in order. Host: the good A.2.4 host of
seed 20261206 at T = 25 ns, as every G-C bench.

Drained end (r5; nec_rx, wiegand, pulse: the programs whose records are judged): the final drain must meet an empty
RX FIFO, `finish.drained` = true in result.json; anything else is red in `spec` (`contract`). The drain pops up to
12 XFER frames of 8 words and stops at the first frame whose count snapshot (isa A.6.8 rx_avail) is 0; false means
that every one of the 12 frames still found a word, so the chip went on pushing RX words after the row's end and the
record list is not all of them ("No other word", §2; exact records, §3, §5). A chip that meets its row cannot
produce it: after the row's last event at most FIFO_DEPTH words wait, one or two frames.

### 0.4 Plan schema `tb-b2-plan/1` (written by the firmware side; one plan.json per row)

A plan provider is `python3 PROVIDER --row ROW --out DIR`, run in the image from the repository root; it writes
`DIR/plan.json` and may read `docs/plans/w11/judge-b2/lists/rows.json` (e.g. for the Wiegand TR window). Keys (any other
key, a missing key or a bad value is column `rc`):

| Key | Type | Meaning |
|---|---|---|
| `schema` | `"tb-b2-plan/1"` | |
| `row` | string | must equal `--row` |
| `proto` | one of `nec_tx`, `nec_rx`, `wiegand`, `quad`, `pulse` | must equal the row's program |
| `clk` | 25 | ns |
| `words` | 1–256 ints 0..0xFFFF | program of core 0 (WPROG from address 0) |
| `cfg_bursts` | `[[addr 0..0xFF, [v, …]], …]` | WCFG core 0 (T_CFG, NCO, VPIN_IN, WRAP, SHIFT_CTL, …) |
| `chip_cfg` | `[[addr, [v, …]], …]` | WCFG chip (unit 3), addresses 0x00–0x04 only (OSEL). nec_tx: OSEL_UIO_A (0x03) [3:0] = a vpin code 1–4 of core 0, every other OSEL field 0; other programs: every OSEL value 0 |
| `regs` | `[[idx 0..4, v], …]` | WREG core 0 before START (wiegand: TR = index 2) |
| `prefill` | 0–8 ints | TX FIFO words before START; all must be accepted |
| `reads` | `[[ra, n 1..64], …]` | READs after the run end, kept in result.json, not judged |
| `note` | string, optional | |

No timed pushes come from the plan: the only TX FIFO traffic after START is the bench's (§0.3).

### 0.5 Runner and output

- In the image: `bash docs/plans/w11/judge-b2/bench/run-b2.sh COMMIT [--plan PROVIDER] STEP...`, steps `offline`, `cal`,
  `list:lists/FILE` (rows `KEY ROW [--want pass|red:COLUMN]`; default provider the silent stub `bench/stubplan.py`),
  `gate` (rows in `B2_PAR` workers, default 2). From this machine: `docs/plans/w11/judge-b2/bench/bm-b2.sh --name N --limit S --memory M --fetch-dir D
  --commit C [--plan PROVIDER] [--with PATH]... [--par N] STEP...` (bm-run.sh, `protoemu-judge:w3`, prio 2).
- Per row one line `GC run=ROW key=KEY proto=P verdict=PASS|FAIL want=… as_wanted=yes|NO fail=COLUMNS check=…
  reason=…` (check = the decoded transmissions, the records or the X values); files per row: `verdict.json`, `result.json`, `plan.json`, `pins.txt` (r4 pin log with `start N`),
  `pins.vcd.gz` (the tb dump with the clock's changes after edge 0 + 1 µs removed, §0.6), `sigrok.tsv`,
  `judge.vcd.gz`.
- Gate: `GC SUMMARY …` (`docs/plans/w7-a2/gc/gcsum.py`, unchanged), then the planted skip (must be `verdict=FAIL
  skip=1`); last line `B2RUN SUMMARY ok=N wrong=M commit=C`.
- r5: step `rejudge` judges again, exactly as they are, the run directories staged with `bm-b2.sh --cases DIR`
  (`DIR/expect.tsv`: `ID<TAB>pass|red|red:COLUMN` per line), no simulation: `REJUDGE id=…` per case, then
  `B2REJUDGE SUMMARY cases=N as_expected=K wrong=M pass=a/b red=c/d` (`bench/rejudge.py`).

### 0.6 Dump and pin log (bench mechanics)

The tb dump (`+dumpvcd`) holds the 40 MHz clock; a 120 ms row would be ~10⁷ clock changes. The runner keeps the clock's
changes up to edge 0 + 1 µs (the adapter needs two rising edges after rst_n to place edge 0) and drops the rest
(`test/judges/tb_b2/vcdthin.py`); every other signal is kept. The r4 pin log (`calplan.pinlog_text`, unchanged format:
a line at falling-edge sample n when the pins sampled there differ from sample n − 1) is computed from value-change
events the bench records on `ui_in`, `uio_in`, `uo_out`, `uio_out`, `uio_oe`, `rst_n` (sample n is the falling edge at
(n + 1) × 25 ns; a change at t belongs to the first sample at or after t), not by a per-cycle coroutine (the per-cycle
pin logger runs at ~1,700 cycles/s, SURVEY §1.4; NEC rows are 2–5 million cycles).

## 1 NEC transmitter (program nec_tx; chip = transmitter, LED drive)

| # | Item | Value | Source |
|---|---|---|---|
| N1 | Carrier | 38 kHz, period 26.3 µs; judge: every rise-to-rise interval inside a burst 26.316 µs ± 5 %, the burst's mean period 26.316 µs ± 2 % | [V] V1, V4; [R] R1; IF (NCO_PER 0x015EE1) |
| N2 | Duty | mean high time / mean period inside each burst in [1/4 − 0.03, 1/3 + 0.03] | [V] V4 (8.77/26.3 = 1/3); [R] R1 ("1/4 or 1/3") |
| N3 | Burst | a burst = carrier pulses whose gaps (fall to next rise) are < 2 carrier periods; its length = first rise to last fall | judge definition |
| N4 | Leader | burst 9 ms, then the first data burst 13.5 ms after the leader's start | [V] V2, V6; [R] R2 |
| N5 | Bit | burst 560 µs; distance to the next burst's start 1.125 ms = "0", 2.25 ms = "1"; 32 bits, LSB first, then a final burst | [V] V4; [R] R1, R2, R5 |
| N6 | Frame bits | bits 0–15 = TX word 0 (bit i = word bit i), bits 16–31 = word 1; standard NEC: word 0 = addr + (~addr << 8), word 1 = cmd + (~cmd << 8) | IF; [V] V3, V5; [R] R3 |
| N7 | Repeat code | burst 9 ms, then one 560 µs burst 11.25 ms after the leader's start | [R] R4 (9 ms + 2.25 ms + 560 µs) |
| N8 | Period | a repeat code's leader starts 108 ms after the previous transmission's leader (rows with `period_ns`) | [V] V6 (108 ms; [R] R4 says 110 ms, inside the tolerance) |
| N9 | Tolerance | every duration and distance of N4–N8: ± 5 % | judge tolerance = the sigrok `ir_nec` tolerance (pd.py `tolerance = 0.05`); the sources give nominal values only |
| N10 | Idle | LED 0 outside bursts; no pulse outside a recognised transmission; `uio_oe[0]` rises at most once, before the first burst | IF ("1 = LED on") |
| N11 | Space between transmissions (r4) | from the end of a transmission's last burst to the next leader's start ≥ 534.375 µs = 562.5 µs − 5 % (N9). 562.5 µs is the shortest space NEC uses (a "0" bit: [R] R1 562.5 µs burst + 562.5 µs space; [V] V4 1.125 ms − 560 µs = 565 µs), so every NEC decoder separates a burst followed by it; with no space the final burst and the next leader merge into one burst that no NEC decoder splits. sigrok `ir_nec` itself needs less (its STOP state takes the next active edge after any carrier pause; calibrated: 534.3 µs decoded, merged not) | main's ruling Q-B2-7 (b): queued commands reach the LED as separately decodable transmissions; the bound from [R] R1, [V] V4, N9 |
| N12 | Carrier cycles of a burst (r5) | a burst of length L (N3) holds n carrier pulses with L / (1.02 × 26.316 µs) ≤ n ≤ L / (0.98 × 26.316 µs) + 1: n pulses span n − 1 carrier periods and the last pulse's high, a period being 26.316 µs ± 2 % (the tolerance of N1's burst mean). A 560 µs burst: 21 or 22 pulses; the 561.4 µs of 22 pulses at 26.3 µs: 21 or 22; a 9 ms leader: 336 to 349. Judged on every burst, also one of a single pulse, where N1 and N2 have no interval to measure: an LED that is on for the burst time without carrier is one pulse where 21 are needed, red whatever its envelope; so is a burst with half its cycles | [V] V1, V4 ("22 pulses, each with a width of 8.77 us and a period of 26.3 us"); [R] R1 ("560us long pulse burst with 38kHz carrier (about 21 periods)"); tolerance: N1 |
| N13 | Longest single high (r5) | no LED high inside a burst longer than 10.039 µs = (1/3 + 0.03) × 26.316 µs × 1.05: the largest duty N2 accepts at the longest single period N1 accepts (nominal 8.77 µs at duty 1/3, 6.58 µs at 1/4). A burst with one long pulse (a last pulse left on, a solid stretch) is red also when its mean duty stays inside N2 | [V] V4 (8.77 µs); [R] R1 (duty 1/4 or 1/3); tolerances: N1, N2 |

Must: send the row's commands in order (frame or repeat), with the host's words as frame bits (N6), timing N1–N9,
every burst made of 38 kHz carrier pulses and nothing else (N1, N2, N12, N13: an LED simply held on for the burst
time is not a burst),
two commands queued in the TX FIFO as two transmissions with the N11 space between them (the 108 ms period stays the
host's job, IF).
Must not: send anything else; drive any other pad.

Third party (`sig`): sigrok `ir_nec` on the LED line with `polarity=active-high`, `cd_freq=38000` (the decoder's own
carrier detection: the raw pad, no judge code between the pin and the decoder; PLAN.md says "on the demodulated line":
the decoder demodulates it itself), judge view written at 100 ns resolution. Expected annotations per transmission:
`Leader code`, `Address: 0x..`, `Address#: 0x..`, `Command: 0x..`, `Command#: 0x..` (the 4 bytes of the frame) or
`Repeat code`; no warning row. (The decoder accepts an inverted byte iff byte & inverse == 0; every row's frame meets
it.) The decoder's carrier detection also takes an LED held on without carrier as a burst (the blind round's T29,
T104: decoded as the row's commands), so the carrier itself is judged by `spec` alone (r5). Spec-derived (`spec`):
N1–N13 on the dump at 1 ns, the frame bits against the row's words.

Rows (`lists/nec_tx.txt`, all want PASS):

| Row | What | Commands (push time after S) | end |
|---|---|---|---|
| NTX-01 | nominal: a held key, addr 0xFF cmd 0xFF (all-one fields), repeat after 108 ms (N8 checked) | 100 µs frame FF/FF; 108.1 ms repeat | 121 ms |
| NTX-02 | limit: frame addr 0x00 cmd 0x00 (all-zero fields; the frame ends about 68.2 ms after S), then a repeat pushed early, 75 ms after S (host-timed, no N8) | 100 µs frame 00/00; 75 ms repeat | 90 ms |
| NTX-03 | queued (r4, Q-B2-7 (b)): frame addr 0x5A cmd 0x3C and a repeat pushed in one XFER (4 words); expected F:A55A/C33C then R with the N11 space; the end leaves room for a repeat whose leader starts up to one N8 period + 5 % (113.4 ms) after the frame's leader; a later repeat is cut off (red: transmission missing) | 100 µs frame 5A/3C + repeat | 126 ms |
| NTX-GL | gate level (≤ 500,000 cycles): one repeat code | 0 µs repeat | 12.1 ms |

## 2 NEC receiver (program nec_rx; chip behind an IR receiver module)

Stimulus (the peer, `test/judges/tb_b2/b2peer.py` playing `b2rows` schedules): IR = 0 during each burst, 1 otherwise,
nominal durations leader 9 ms + space 4.5 ms, bit burst 560 µs, distance 1.125 / 2.25 ms, final burst 560 µs; repeat
9 ms + 2.25 ms + 560 µs; all multiplied by the row's scale k ([V] V2–V6, [R] R1–R5; IF: "ran at x0.92, x1.00, x1.08").

Records (IF NEC receiver): per frame 0x0001, frame bits 0–15, bits 16–31 (LSB first as sent); 0x0002 per repeat code;
0x0003 per timing error ("the receiver then waits for idle and a new leader"). No other word.

Third party (`sig`): sigrok `ir_nec` (polarity active-low, no carrier) decodes the stimulus as read back from the dump
to the row's transmissions (a frame's 4 bytes, `Repeat code`), no warning row: the stimulus is shown valid. For
k ≠ 1 the decoder's input is the same line with its time axis divided by k (the decoder's own tolerance is ± 5 %).
The bad transmission of NRX-BAD is not given to the decoder (its window is cut out of the view). Spec-derived (`spec`):
the chip's records equal the expected records exactly, OVERRUN 0.

| Row | What | Stimulus (leader start after S) | Expected records | end |
|---|---|---|---|---|
| NRX-01 | nominal k 1.00: frame addr 0x41 cmd 0xA6, repeat 108 ms later | 1 ms frame; 109 ms repeat | 0001 BE41 59A6 0002 | 122 ms |
| NRX-02 | limit k 0.92, all-zero fields | 1 ms frame 00/00 | 0001 FF00 FF00 | 66.1 ms |
| NRX-03 | limit k 1.08, all-one fields | 1 ms frame FF/FF | 0001 00FF 00FF | 76.9 ms |
| NRX-BAD | bad input then a good frame: frame 0x12/0x34 sent up to the burst that starts bit 3 (bits 0-2 complete), that burst followed by a 6 ms space (longer than any NEC space, the 4.5 ms leader space included), one more 560 µs burst, then idle; a good frame 0x12/0x34 at 50 ms | 1 ms bad; 50 ms frame | 0003 0001 ED12 CB34 | 120.5 ms |
| NRX-GL | gate level: one repeat code at k 0.96 (r4: inside the IF band x0.92–x1.08; nominal k 1 does not fit 500,000 cycles with the firmware's load and finish, see §8) | 0.2 ms repeat, k 0.96 (ends 11.54 ms) | 0002 | 11.9 ms |

## 3 Wiegand receiver (program wiegand; the reader is the peer)

| # | Item | Value | Source |
|---|---|---|---|
| W1 | Lines | DATA0, DATA1 idle high; a bit is one low pulse, on DATA0 for 0 and DATA1 for 1; pulses never overlap | [F] F3; IF |
| W2 | Pulse width Tpw | 20–100 µs | [F] F2 (quoting SIA AC-01) |
| W3 | Pulse interval Tpi | 200 µs – 20 ms, the time from the end of one pulse to the start of the next | [F] F2, F3, F4 |
| W4 | 26-bit format | bit 1 even parity over bits 2–13; bits 2–9 facility code (bit 2 MSB); bits 10–25 ID (bit 10 MSB); bit 26 odd parity over 14–25; the chip does not check parity (IF "The host checks parity") | [F] F6; IF |
| W5 | Records | bits MSB first (first bit received = bit 1); per frame every full 16 bits as they arrive (first bit at [15]), then the remaining (count mod 16) bits right-aligned (0x0000 if none), then the bit count | IF |
| W6 | Frame end | no pulse for TR × 12.8 µs (T_CFG k_T = 9); the plan writes TR (regs index 2) inside the row's `tr_ns` window: longer than the row's longest pulse start-to-start interval, shorter than its shortest frame-to-frame or frame-to-end gap (both from rows.json) | IF |

Third party (`sig`): sigrok `wiegand` (active low, `bitwidth_ms` per row: the smallest option above the row's longest
start-to-start interval, below its shortest gap) decodes the stimulus to one `<n> bits <b1…bn>` state per frame, equal
to the row's frames, no `invalid`. Spec-derived (`spec`): the records equal W5 of the row's frames exactly, OVERRUN 0;
the stimulus obeys W1–W3 (part of `stim`).

| Row | What | Frames (start after S; Tpw / Tpi) | end |
|---|---|---|---|
| WG-01 | nominal 26-bit, facility 123, ID 4567, parity correct; Pyramid typical timing | 0.5 ms; 100 µs / 1 ms | 36 ms |
| WG-02 | edges and bad input: 26 zeros; 26 ones; a 26-bit frame (facility 123, ID 4567) with bit 1 inverted (parity error: reported as received, IF) | 0.5, 13.55, 26.6 ms; 50 µs / 350 µs (IF "50 us pulses every 400 us") | 39.6 ms |
| WG-LIM | limit (SIA minimum Tpw and Tpi) with boundary lengths 1, 16, 17, 32, 37 bits | 2 ms apart; 20 µs / 200 µs | 33 ms |
| WG-SLOW | the slowest legal interval: 2 bits "10" | 0.5 ms; 100 µs / 20 ms | 46.7 ms |
| WG-GL | gate level: 26-bit facility 5, ID 300 | 0.5 ms; 20 µs / 200 µs | 8.6 ms |

Exact bit strings, `tr_ns` windows, timed pops (WG-02 at 13.05, 26.1 ms; WG-LIM at 2.0, 7.3, 12.82, 21.64 ms) and
expected words: `lists/rows.json` and `b2rows.wg_expected`.

## 4 Quadrature counter x4 (program quad)

| # | Item | Value | Source |
|---|---|---|---|
| Q1 | Decoding | x4: every state transition of (A, B) counts one | [H] H1 |
| Q2 | Direction | A leading B counts up: (A,B) 10 → 11 → 01 → 00 → 10 is +1 per transition, the reverse −1; IF "A leading B counts up" | [H] H2, H3 |
| Q3 | Illegal step | both lines change between two samples: an erroneous count, no error flag; the counter goes on from the new state | [H] H2, H4; IF |
| Q4 | Count | X of core 0, 16 bits, wraps; the host reads X (READ RA 0x02) and keeps the high part, reading at least once per 32,768 counts | IF; [H] H5 |
| Q5 | Rate | ≥ 4 cycles (100 ns) between transitions (IF: passes at 10, 6, 4 cycles per transition) | IF |

Judge: every read is made in a quiet window (no transition from 20 µs before the READ frame to its end); for
consecutive reads i−1, i: (X_i − X_{i−1}) mod 2¹⁶ = (C_i − C_{i−1}) mod 2¹⁶, C = the x4 count of the stimulus (Q1, Q2)
at the read; read pairs across a declared double step are not compared (Q3). Third party (`sig`): sigrok `graycode`
(d0 = A, d1 = B) on the stimulus: its count at each read time equals C (the stimulus is decoded the same way by a third
party; the view gets one closing transition 1 µs after the run end so the decoder emits its last count). Spec-derived
(`spec`): the X differences above, OVERRUN 0.

| Row | What | Script (after S) | Expected X differences |
|---|---|---|---|
| QD-01 | nominal + gate level: 100 up, 40 down at 10 µs per transition (A, B start 0, 0) | pause 20 µs, read, 100 up, pause, read, 40 down, pause, read | +100, −40 |
| QD-02 | edges: 3 down (wraps below the start value), dither on A (20 × up 1 / down 1 at 1 µs), 5 up, at 6 cycles (150 ns) per transition | … | −3, 0, +5 |
| QD-LIM | limit 4 cycles (100 ns) per transition: 5 bursts of 17,500 up and one of 10,000 down at 6 cycles, a read after each burst; net +77,500 (> 2¹⁶: X wraps whatever its start) | … | +17500 ×3, −10000, +17500 ×2 |
| QD-BAD | illegal step: 10 up, a double step (A and B together), 10 up; reads before and after each part | pause 20 µs, read, 10 up at 1 µs, pause 20 µs, read, double step, pause 30 µs (r4), read, 10 up, pause 20 µs, read | +10, (not compared), +10 |

## 5 Pulse-width capture (program pulse; author contract, no external specification)

| # | Item | Value | Source |
|---|---|---|---|
| C1 | Records | one RX word per level, alternately low and high widths, starting with the first full low level after START; the level in progress at the end is not reported | IF pulse capture |
| C2 | Count | width in units of 2 cycles, ± 1: \|word − W/2\| ≤ 1 with W = the width in cycles (mod 2¹⁶) | IF |
| C3 | Wrap | a level longer than 65,535 counts wraps: expected (W/2) mod 2¹⁶ ± 1 | IF |
| C4 | Overflow | a full RX FIFO drops widths and sets OVERRUN: with no pop, the first FIFO_DEPTH widths are kept | IF; isa 3.7.3 |

No third-party decoder (column `sig` absent); column `contract`: C1–C4 on the levels read back from the dump.

| Row | What | Input (after S) | Expected words (counts ± 1) |
|---|---|---|---|
| PC-01 | nominal + gate level: idle high; levels 10, 20, 4, 100, 1, 2, 50, 30, 7.5, 15 µs (low first), then low to the end; a pop at 180 µs (6 widths, fits FIFO_DEPTH 6 or 8) | first edge 20 µs | 200, 400, 80, 2000, 20, 40, 1000, 600, 150, 300 |
| PC-02 | edges and limit: idle **low** at START (partial low not reported); high 5 µs (not reported: before the first full low), low 3.25 ms (65,000 counts), high 3.5 ms (70,000 counts: wraps), low 2 µs, then high to the end | first edge 20 µs | 65000, 4464, 40 |
| PC-OVR | bad host: 12 levels of 2, 3, 4, … 13 µs (r5: every width differs from every other by at least 20 counts, so the widths kept are told from the widths dropped; the r4 row had 12 equal levels of 2 µs), no pop before the end | first edge 20 µs | the first FIFO_DEPTH (PARAM) of 40, 60, 80, … 260 (C4): 40, 60, 80, 100, 120, 140, 160, 180 at depth 8; 40 … 140 at depth 6; OVERRUN 1 |

## 6 Silent stub and lists

`bench/b2_stub.s` (never drives or reads anything: one `JMP` to itself; chip_cfg OSEL_UIO_A = 1 for nec_tx, nothing
else) with `bench/stubplan.py`: every functional row red in column `spec` (`contract` for pulse), `lists/stub.txt`.
Lists: `lists/nec_tx.txt`, `nec_rx.txt`, `wiegand.txt`, `quad.txt`, `pulse.txt` (want PASS), `lists/gl.txt` (the five
gate-level rows NTX-GL, NRX-GL, WG-GL, QD-01, PC-01; run by the integration at gate level).

## 7 Questions for main (none blocks the firmware; the judge implements the reading marked)

Rulings of main, 2026-12-22: Q-B2-1 (a), Q-B2-2 (a), Q-B2-3 (a), Q-B2-4 (a), Q-B2-5 noted, Q-B2-6 (a), Q-B2-7 (b)
(implemented in r4: N11, row NTX-03).

- **Q-B2-1 (Wiegand source).** SIA AC-01 was not read first-hand (sold; the USPTO copy refuses automated access).
  Values W2, W3 come from Farpointe 01546-002, which quotes SIA. (a) accept the maker's quotation (implemented);
  (b) main obtains SIA AC-01 and the judge re-checks W2–W4.
- **Q-B2-2 (NEC bad input).** IF defines 0x0003 = timing error but not which timings are errors. NRX-BAD uses a 6 ms
  space inside a frame (longer than any NEC space) followed by a burst, so both a timeout-based and an edge-based
  receiver see it, then a good frame 25 ms after; expected 0003 then the good frame's record. (a) as implemented;
  (b) also accept no record for the bad frame ("ignore"), still requiring the good frame's record.
- **Q-B2-3 (repeat code without a preceding frame).** NTX-GL and NRX-GL (gate level, ≤ 500,000 cycles: no full frame
  fits) send / receive a lone repeat code; IF lists 0x0002 per repeat code with no condition. (a) a lone repeat code
  is sent and reported (implemented); (b) the gate-level rows use a frame (cost about 2.7 million cycles).
- **Q-B2-5 (reported, no decision needed).** PLAN.md says the quadrature counter has no third-party decoder; the
  image has sigrok `graycode` (rotary encoder, x4, A leading B counts up as [H] H3), so `sig` uses it on the stimulus.
  The NEC transmitter's `sig` runs `ir_nec` with its own carrier detection on the raw LED pad instead of "the
  demodulated line" of PLAN.md (no judge code between pad and decoder).
- **Q-B2-6 (Wiegand bad input).** INTERFACE.md defines no error record for the Wiegand receiver ("The host checks
  parity"), so the bad-input row WG-02 carries a frame with a parity error, which the chip must report bit for bit.
  Overlapping DATA0/DATA1 pulses (forbidden by [F] F3) would need a defined chip reaction; none is tested. (a) as
  implemented; (b) main defines a reaction to overlapping pulses and the judge adds a row.
- **Q-B2-7 (NEC transmitter, queued commands).** Neither source nor INTERFACE.md says what the LED does between two
  commands that are both in the TX FIFO (IF: "The host times the 108 ms period"); sent with no space, the frame's
  final burst and the next leader merge into one burst that no NEC receiver (nor sigrok ir_nec) can split. r2 tested
  that case (NTX-02 pushed frame and repeat in one XFER); r3 pushes the repeat after the frame has ended, so no row
  depends on it. (a) as r3, queued commands not tested; (b) main defines a minimum space (e.g. the 108 ms period, or
  some ms) and the judge adds a queued-command row.
- **Q-B2-4 (pulse capture, the first level).** With the input low at START (PC-02), the judge reads "starting with the
  first full low level after start" as: the partial low and the high after it are not reported. (a) as implemented.

### 7.1 Known limits (what the judge does not establish)

- SIA AC-01 itself was not read first-hand (Q-B2-1 (a)): the Wiegand values W2–W4 rest on the Farpointe 01546-002
  quotation of it.
- Overlapping Wiegand DATA0/DATA1 pulses ([F] F3 forbids them) are not sent: no row and no expected chip reaction
  (Q-B2-6 (a)).
- N11 is a lower bound only; between two queued commands the judge accepts any space up to the row's end (NTX-03:
  a repeat leader up to about 113.4 ms after the frame's leader). The 108 ms period of host-timed repeats is checked
  only in rows with `period_ns` (NTX-01).
- NRX-GL runs at k 0.96, not at nominal timing; the nominal receive rows (NRX-01, NRX-BAD) run at RTL level only.
- (r5) `finish.drained` is judged only where records are judged (nec_rx, wiegand, pulse; §0.3). nec_tx and quad have
  no record contract, so their RX words, and with them `finish.drained`, are not judged; a program that fills the RX
  FIFO there before the row's end is red in `ovr`.
- (r5) N13 bounds a single high from above only; a pulse shorter than a carrier high time (a clipped first or last
  pulse) is judged through N2's mean duty.
- (r5) Four faults of the run files are not this judge's to catch; on the formal path the integration package
  (`docs/plans/w11/integ-bc/`) guards them, under its own names:
  - a dump cut before the run end but after the last pad edge the row needs reads as a complete run here (the judge
    does not require the dump to reach `info.end`): integration guard G3, "dump reaches the bench end".
  - a list line whose key is not its row, or a directory that holds another row's run: the judge prints `run=` from
    result.json and `key=` from the directory name and compares neither with a list: integration guard F2, "key = row".
  - a launcher run without its `gate` step ends `B2RUN SUMMARY … wrong=0` with no `GC SUMMARY` line: integration
    guard G4, "gate line listed=N verdict=OK".
  - a pin log cut short after its `start` line (the judge reads only its `# cal: off=` and `start` lines):
    integration guard F1, "pin log = dump".

## 8 Changes

- r2 2026-12-22 (before any firmware run): timed pops added to the receive rows (`pops_ns`: WG-02, WG-LIM, which
  produce more than 8 record words; PC-01's pop moved from 140 to 180 µs so that no FIFO of depth 6 or 8 overflows);
  NRX-BAD wording made exact (the stimulus itself is unchanged: `b2rows.nec_bursts`); §0.5 worker count and GC line.
- r3 2026-12-22 (before any firmware run): NTX-02 no longer pushes the repeat together with the frame (queued
  commands have no defined space between them: Q-B2-7); the repeat is pushed 75 ms after S, the row ends at 90 ms.
  Q-B2-6 (Wiegand bad input) added.
- r4 2026-12-22 (main's rulings and two findings of a firmware run at judge a58aeb9aa): Q-B2-7 ruled (b): N11 (space
  between transmissions ≥ 534.375 µs) added to the `spec` column of every NEC transmitter row, new row NTX-03 (frame
  and repeat queued in one XFER, 126 ms), calibration cases `ntx-queued-space-*`. QD-BAD: the read after the double
  step was 20 µs after it, so the step sat on the edge of the read's quiet window (that run was red: "read 2: input
  transition ... within 20 us before or during the read frame"); the pause after the double step is now 30 µs, and
  an offline test checks every quad row's reads against the quiet window. NRX-GL simulated 503,938 cycles (over
  500,000; its schedule was 492,000 cycles, so load and finish took 11,938): now k 0.96 and end 11.9 ms (476,000 +
  11,938 = 487,938, 2.4 % below the limit); an offline test checks every gate-level row's end / 25 + 12,000 cycles ≤
  500,000 (NTX-GL: 484,000 + 12,000 = 496,000, left as it is: not reported over). §7 rulings and §7.1 known limits
  recorded.
- r5 2026-12-22 (fix 1, after the blind round `docs/plans/w11/blind-b2/`; `DISPATCH-fix1.md`):
  - NEC transmitter: N12 (carrier cycles of a burst) and N13 (longest single high) added to `spec`. Before, N1 and N2
    were measured on rise-to-rise intervals only, and a burst of one pulse has none: an LED held on for the burst
    time without carrier passed every row (the round's T29, T102, T103, T104). Firmware that passed r4 with a real
    carrier is not affected (the round's 29 good nec_tx examples stay green); rerun the nec_tx rows.
  - PC-OVR: levels 2, 3, … 13 µs instead of 12 × 2 µs, so the first FIFO_DEPTH widths cannot be mistaken for the
    last; `b2rows` refuses an overrun row whose widths are not all more than 2 counts apart. A PC-OVR run made at r4
    is red in `stim`; rerun the row.
  - Drained end (§0.3): `finish.drained` must be true for nec_rx, wiegand and pulse.
  - §7.1: the limits of the drained rule and of N13, and the four run-file faults the integration guards.
  - Calibration (`b2synth.burst`): the synthetic bursts of exact length now keep every pulse 8.775 µs wide and
    spread the length over the periods; up to r4 the last pulse was stretched instead (the 9 ms leader's to
    23.2 µs), which N13 forbids. The 90 r4 cases keep their names, thresholds and outcomes; 16 cases added.
  - Bench: `run-b2.sh` step `rejudge` and `bm-b2.sh --cases` (judge kept run directories again), list
    `lists/stub-fix1.txt`.

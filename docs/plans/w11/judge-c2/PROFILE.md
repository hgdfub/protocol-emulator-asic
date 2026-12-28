# Tier-C PS/2 device and MDIO Clause 22 PHY profile r1.2 (W11-JUDGE-C2, role 壬, 2026-12-22)

This file is the interface between the judge side and the firmware side for two tier-C protocols (tier-C plan
`docs/plans/w11/tierc/PLAN.md`, owner ruling W9-Q35 (a)): what the chip must do on the pins and what the host must
see. It does not fix how (program, configuration, FIFO word formats are the firmware author's; the plan declares
them, §2.7 and §3.7). The judge, the peers and the bench are written blind to the firmware (`test/judges/tc_c2/`,
`docs/plans/w11/judge-c2/bench/`). Points put to main are §9 (all settled 2026-12-22 as r1 read them).



Sources (first-hand; excerpts with line numbers in `raw/`, `IBM Lnn`, `DP Lnn`, `INT Lnn`, `SRD` below = line of
the excerpt file; URLs and sha256 in `raw/sources.txt`):
- IBM Personal System/2 Hardware Interface Technical Reference, May 1988 (bitsavers mirror; sha256 5422422...82af):
  "Keyboard and Auxiliary Device Controller (Type 1)" pp. 12-15 (pdf 345-348), "Keyboards (101- and 102-Key)"
  pp. 21-22, 27-28, 38-40 (pdf 530-531, 536-537, 547-549). `raw/ibm-hitr-excerpt.txt` (the PDF's OCR text layer
  through pdftotext 22.12.0; the timing tables of Figures 8 and 9 re-read from the page images, block at its end).
- TI DP83848C/I/VYB/YB data sheet SNLS266E (rev. March 2015; sha256 2add3ee...a07f): §5.6 T2.3.x, §6.4.3,
  Tables 6-4, 6-7, 6-9 to 6-12. `raw/dp83848-excerpt.txt`.
- IEEE 802.3 Interpretation 2-07/02 (quotes 802.3 22.2.2.11, "MDC is an aperiodic signal that has no maximum high
  or low times"). `raw/ieee-interp-2-0702.txt`. IEEE 802.3 clause 22 itself was not reachable (the IEEE GET
  program needs an account): every value taken from it below is marked UNVERIFIED with its secondary source.
- Third-party decoders: libsigrokdecode 0.5.3 `ps2` and `mdio` (the deb pinned in `env/judge/Dockerfile`, sha256
  b8d9d06...26fa), source lines in `raw/sigrok-ps2-mdio-0.5.3.txt`.

## 1 Common to both protocols

- Clock 40 MHz (25 ns); the bench runs core 0 only, host link and plan loading as the G-C bench (`gcrtl.Run.load`,
  unchanged), host model the good A.2.4 host of seed `gcplan.GC_SEED`.
- Times: ns at the pads, from edge 0 (the rising clock edge at which the reset synchronizer releases; adapter.py).
  "Peer time 0" = the host's START frame + 2,000 cycles (50 µs); every peer action of a row is timed from it.
- Pads not named in a protocol's pin table stay quiet: `uo_out[0..6]` = 0 and every other `uio_oe` = 0 from edge 0
  to the end (judge column `drv`). `ui_in[4]` (LISTEN) and the unused `ui_in` bits are held 0 by the bench.
- Hygiene (column `hyg`): FLAGS ILL = 0 and OVERRUN = 0, CHIP_STAT OP_REJ = 0, HIF_ERR = 0, no pad-monitor error
  (X or Z on a judged pad, contention).
- The host never reads the chip to decide what to send (GD-FROZEN §3.1): pushes and pops are timed actions.
- Evidence label (tier C): "named as candidates at design time, firmware written after the freeze".
  Third-party decode: sigrok `ps2` and `mdio` (columns `sig`); everything else is spec-derived (named so).

## 2 PS/2 device

### 2.1 Role and scope

| Item | Value | Source |
|---|---|---|
| Role | PS/2 **device** (keyboard / auxiliary-device side of the link); the bench's peer is the system (host) | GD-FROZEN §3.4 PS/2 row (device; IBM Type 1 pp. 12-14, Fig. 8/9) |
| Link layer | 11-bit frames both ways, device-generated clock, inhibit, request-to-send, line contention, line-control bit, Resend after a bad input | IBM L19-L97, L301-L357 |
| Not the chip's | the keyboard/mouse command set (scan codes, ACK FA, Echo, Read ID, Reset/BAT, Resend from the system, LEDs, typematic): the bytes the device sends come from the host (TX FIFO), the bytes it receives go to the host (RX FIFO) | project scope (the commands are the keyboard's, IBM L130-L250) |
| The chip's own reply | **Resend (FE)** after a host byte with a framing error or a wrong parity, sent by the chip without the host | IBM L84-L88 (aux device: framing error), L349-L352 (keyboard: framing error), L243-L244 ("following receipt of an invalid input, or any input with incorrect parity") |

### 2.2 Pins

| Line | Pad | Drive | Bench |
|---|---|---|---|
| PS2_CLK | `uio[0]` | open drain: the chip pulls low (`uio_oe[0] = 1`, `uio_out[0] = 0`) or releases (`uio_oe[0] = 0`) | pull-up (tb_host `od_mask` bit 0); the host pulls through `peer_pull_r[0]` |
| PS2_DATA | `uio[1]` | open drain, same | same, bit 1 |

Both lines open collector with pull-ups (IBM L102, L263). The chip must never drive 1 (`uio_oe = 1` with
`uio_out = 1`: contention, column `hyg`); it reads the wired lines (isa §9.7). Autonomy declaration (GD-FROZEN
§3.1): `peer_inputs` = `uio_in_0`, `uio_in_1`; `chip_outputs` = `uio_0`, `uio_1`; `bit_time_ns` = 2 × the row's
half period (§2.6); `clock_period_ns` = 25.

### 2.3 Frame (both directions)

11 bits: start 0, data bit 0 (LSB) ... data bit 7, parity, stop 1; **odd parity**: the 8 data bits plus the parity
bit hold an odd number of 1s (IBM L10-L24, L288-L301). The device generates every clock (IBM L275-L276).

### 2.4 What the device must do

Device to host (IBM Fig. 8, L28-L60, L305-L322):

| # | Rule | Bound | Source |
|---|---|---|---|
| D1 | start a frame only while CLK and DATA are both high (CLK low = inhibit: hold the byte; DATA low with CLK high = request-to-send: receive first, then send) | - | IBM L30-L33, L305-L311 |
| D2 | clock: each low phase (T3) and each high phase (T4) | **30-50 µs** | Fig. 8 T3, T4 (L367-L368) |
| D3 | start bit: DATA falls T1 before the 1st CLK fall | **5-25 µs** | Fig. 8 T1 (L365) |
| D4 | every later DATA change of the device (bits 0-7, parity, stop) only while CLK is high: at least 5 µs after the CLK rise and at least 5 µs before the next CLK fall (T2 = 5 µs to T4 - 5 µs) | 5 µs | Fig. 8 T2 (L366) |
| D5 | after the 11th clock the device releases both lines; the next start bit (DATA fall) not earlier than **50 µs** after the 11th CLK rise (the host has up to 50 µs to inhibit, T5) | 50 µs | Fig. 8 T5 (L369-L370); reading in §9 Q-C2-4 |
| D6 | line contention: if the host pulls CLK low during the first 10 clocks, the device terminates: all its pulls end within **100 µs** of the host's pull and it starts none while the host holds CLK low; the interrupted byte is sent again, whole, when the line is free (r1 reading (a) of §9 Q-C2-2) | 100 µs | IBM L34-L40 ("checks the 'clock' line ... at intervals not exceeding 100 microseconds"), L315-L322 |

Host to device (IBM Fig. 9, L66-L97, L329-L357):

| # | Rule | Bound | Source |
|---|---|---|---|
| H1 | request-to-send (the host releases CLK with DATA low after holding CLK low): the device starts clocking within **10 ms** of the CLK release | 10 ms | IBM L341-L343 |
| H2 | clock: low (T7) and high (T8) phases | **30-50 µs** | Fig. 9 T7, T8 (L375-L376) |
| H3 | the device takes data bits 0-7, parity and stop while CLK is high (the host changes DATA while CLK is low) | - | IBM L79-L83 |
| H4 | line-control bit: after the clock that took a high stop bit (the 10th), the device pulls DATA low, gives one more clock (the 11th), then releases DATA. Timing (r1 reading of §9 Q-C2-3): the pull starts at least 5 µs after the 10th CLK rise and at least 5 µs before the 11th CLK fall; the release comes 5-50 µs after the 11th CLK rise | Fig. 9 steps 6-7 | IBM L84-L90, L343-L346 |
| H5 | framing error (DATA still low after the 10th clock): the device keeps clocking until DATA is high, then clocks the line-control bit as H4 (counted from the clock that took DATA high), then sends **Resend (FE)** | - | IBM L84-L88, L349-L352 |
| H6 | parity error (stop bit high, parity wrong): line-control bit as H4, then **Resend (FE)** | - | IBM L243-L244 (keyboard); §9 Q-C2-5 |
| H7 | the Resend starts at the next opportunity: within **20 ms** of the line-control CLK rise, not counting time the host holds CLK low, and before any TX FIFO byte not yet started | 20 ms | IBM L87-L88 ("at the next opportunity"), L354-L355 ("will respond within 20 milliseconds unless the system prevents keyboard output") |

Always: the chip pulls DATA only for its own frames' 0 bits and the line-control bit, and CLK only for its own
clocks; while the host holds CLK low it pulls nothing (except the D6 100-µs window); between frames it pulls
nothing (column `drv`).

### 2.5 What the host must see (FIFO content; word formats are the firmware author's)

RX FIFO, in order, one record per host-to-device frame: **BYTE(b)** for a frame with odd parity and a high stop bit
(b = the data byte), **BAD** for a frame with a framing or parity error. No other record (no records for frames the
device sends, for aborts, inhibits or Resends). The plan declares the classes (§2.7 `rx_format`); a word that
matches no class or more than one is a finding.

TX FIFO: the bytes the device sends, in the order of the row (§2.8), excluding the chip's own Resends and excluding
the repetition of an interrupted byte (the chip keeps that byte itself, D6). Word format and bytes per word are the
firmware author's; the plan carries the encoded words.

### 2.6 The peer (PS/2 host) and the run

- `test/judges/tc_c2/ps2_host.py`: a receiver always on (samples DATA at each CLK fall of a device frame), and the
  row's steps in order from peer time 0. After every complete frame (either direction) the host inhibits: CLK pulled
  low 20 µs after the frame's last CLK rise (after a host frame: 20 µs after the chip has released DATA following the
  line-control clock, so a release anywhere in H4's 5-50 µs window is never caught by the inhibit), for 100 µs (IBM L42-L43, L91-L92, L325-L326; this also lets the 0.5.3
  `ps2` decoder emit the frame, §2.9).
- Sending a byte (Fig. 9): wait until no device frame is in progress; CLK low; DATA low (start bit) 90 µs later;
  CLK released 100 µs after it was pulled (IBM L336-L340: "more than 60 microseconds"); then after each device CLK
  fall the next bit is placed 10 µs after the fall (bits 0-7, parity, stop = release); then the host waits for the
  line-control bit (DATA low at a CLK fall) and for both lines high. Patience: first device clock 10 ms after the
  release (H1), next clock 1 ms, DATA released 1 ms after the line-control clock; for `rx` / `rs` / `abort` 25 ms
  for the next device frame. A patience that runs out ends the row there: the peer is done and records why
  (`stopped`), column `rc` stays green when the frames it sent are the row's first ones, and column `seq` shows what
  is missing. `--wait US` sets every patience to US (used only by the stub rows, §4).
- Switches for the bad cases: `:par` (parity bit inverted), `:frmN` (DATA pulled low after the 10th CLK fall, where the stop
  bit belongs, whatever level the parity bit left (Q-FC2-1), and released 10 µs after the (10+N)-th CLK fall; the line-control bit then comes at clock 10+N+1), `abort:K` (pull CLK
  low 10 µs after the K-th CLK rise of the next device frame, hold 200 µs), `inhibit:US`, `--inh0 US` (CLK held low
  from time 0 until peer time US; when the first step is `tx`, the hold ends as that byte's request-to-send: DATA
  pulled 10 µs before peer time US, CLK released at US).
- The device's half period: each row has a target `--half US` (default 40 µs, 12.5 kHz) that the plan must
  configure; column `tim` checks every clock phase against the spec window 30-50 µs **and** against the target
  ± 2 µs (the target is a project rule, TC-3, not a spec claim).
- After the peer's last step the bench waits `end_after` cycles (plan, default 40,000 = 1 ms), then the final reads.
- Durations for planning pushes: one frame 11 clocks ≈ 0.88 ms at 40 µs; a host frame + the inhibit before it
  ≈ 1.1 ms; every frame is followed by the 120-µs post-frame inhibit.

### 2.7 The plan (JSON; `fw/ps2/plans/NAME.json`, a name with a `/` is a repository path)

The same schema as the G-D SMBus plan (`docs/plans/w11/judge-smbus/PROFILE.md` §8), loaded the same way:

```json
{"plan": "NAME", "clk": 25, "words": [16-bit program words of core 0],
 "cfg_bursts": [[ADDR, [values]], ...], "chip_cfg": [[ADDR, [values]], ...], "regs": [[INDEX, VALUE], ...],
 "prefill": [TX FIFO words pushed before START],
 "actions": [{"at": CYCLES, "op": "push", "words": [...]}, {"at": CYCLES, "op": "pop", "n": N}],
 "end_after": 40000, "final_reads": [RA, ...],
 "rx_format": {"byte": {"mask": M, "match": V, "shift": S}, "bad": {"mask": M, "match": V}}}
```

`at` counts cycles from the host's START (the cycle the bench calls s_r). A popped word w is a BYTE if
`w & mask == match` for `byte` (the byte is `(w >> shift) & 0xFF`), BAD likewise; exactly one class must match.

### 2.8 Rows (`lists/ps2.txt`; expected outcomes derived from §2.3-§2.5 by `ps2_spec.expect`)

Steps: `tx:BB` (host sends byte BB, hex), `tx:BB:par`, `tx:BB:frmN`, `rx:BB` (the device sends BB; the peer waits
up to 25 ms), `rs` (the chip's own Resend FE), `abort:K` (interrupt the next device frame after clock K), `idle:US`,
`inhibit:US`. Options: `--half US`, `--inh0 US`, `--ab A|B` (a label: the steps are what the peer sends), `--want`,
`--wait US` (§2.6).

| Row | Plan | Steps | Half | TX FIFO bytes | RX content |
|---|---|---|---|---|---|
| P01-tx | `P01-tx` | rx:AA rx:1C rx:00 rx:FF | 40 | AA 1C 00 FF | (none) |
| P02-cmd | `P02-cmd` | tx:ED rx:FA tx:02 rx:FA | 40 | FA FA | ED 02 |
| P03-par | `P03-par` | tx:F3:par rs tx:F3 rx:FA | 40 | FA | BAD F3 |
| P04-frm | `P04-frm` | tx:F4:frm1 rs tx:F4 rx:FA | 40 | FA | BAD F4 |
| P05-inh | `P05-inh` | (`--inh0 3000`) rx:AA rx:55 | 40 | AA 55 | (none) |
| P06-rts | `P06-rts` | (`--inh0 1000`) tx:F4 rx:AA | 40 | AA | F4 |
| P07-abort | `P07-abort` | abort:4 rx:12 rx:34 | 40 | 12 34 | (none) |
| P08-fast | `P08-fast` | rx:E0 tx:EE rx:EE rx:0F | 32 | E0 EE 0F | EE |
| P09-slow | `P09-slow` | rx:E0 tx:EE rx:EE rx:0F | 48 | E0 EE 0F | EE |
| P10-gl | `P10-gl` | tx:ED rx:FA | 40 | FA | ED |
| P11-frm2 | `P11-frm2` | tx:5A:frm2 rs | 40 | (none) | BAD |
| P12-ab-a | `ab` | tx:F4 rx:FA | 40 | FA | F4 |
| P13-ab-b | `ab` | tx:F4:frm1 rs rx:FA | 40 | FA | BAD |

- P05: the host holds CLK low from time 0 until peer time 3,000 µs: the device holds its bytes (D1) and sends them
  after the release. P06: CLK low until peer time 1,000 µs, then (CLK still low) a request-to-send with F4, while AA waits in the
  TX FIFO from the start (prefill): the device receives F4 first (D1), then sends AA.
- P07: the device starts 12; the host pulls CLK low 10 µs after its 4th clock rise for 200 µs; the device ends its
  pulls within 100 µs (D6) and later sends 12 again, whole, then 34 (reading (a) of Q-C2-2; under (b) the row would
  read `abort:4 rx:34`).
- P10-gl is the gate-level row (about 120,000 cycles after START at 40 MHz).
- P12-ab-a / P13-ab-b (autonomy pair, GD-FROZEN §3.4 PS/2 row "stop bit -> line-control bit"): one plan; B differs from A
  only by the host's stop bit (DATA held low through it, released after one more clock). E = the stop bit's DATA
  change (10 µs after the 10th CLK fall); R = the chip's first different drive: in A it pulls DATA for the
  line-control bit after the 10th CLK rise, in B it does not (the host still holds DATA; the line-control bit comes
  at the 12th clock).

### 2.9 Judge columns (`test/judges/tc_c2/ps2_judge.py`)

| Column | Checks |
|---|---|
| `rc` | harness: host run complete, the peer done without error, the peer's frames as the row says, the peer's own timing (inhibit >= 100 µs before a request-to-send, DATA changes only while CLK is low), dump readable |
| `sig` | third party: sigrok `ps2` 0.5.3 on the bus, cut into segments at the host's CLK pulls (the 0.5.3 decoder emits a frame only at the 12th CLK fall and never resyncs, SRD ps2 L085-L093, so each frame needs its own segment closed by the host's next CLK pull); per complete frame: 'Data: bb' = expected, 'Parity OK' for every device frame and every host frame without `:par`; the 11th bit sigrok shows for a host frame is the line-control bit (0); an aborted segment yields no frame |
| `seq` | spec-derived: the judge's own decode of every frame on the bus (direction, byte, parity, stop, line-control, aborted) = the row's sequence |
| `tim` | spec-derived: D2-D6, H1, H2, H4, H5, H7 on the chip's drives; the row's half-period target |
| `drv` | spec-derived: no chip pull while the host holds CLK low (except the D6 window), no device start while CLK or DATA is low, chip pulls only inside its frames; other pads quiet |
| `rx` | the popped RX words through `rx_format` = §2.5 |
| `hyg` | §1 |

## 3 MDIO Clause 22 PHY

### 3.1 Role and scope

| Item | Value | Source |
|---|---|---|
| Role | MDIO **PHY** (MMD of clause 22: the managed device); the bench's peer is the station management entity (STA) | GD-FROZEN §3.4 MDIO C22 (PHY) row |
| Frame | `<preamble 32 x 1><01><op><PHYAD 5><REGAD 5><TA><data 16><idle>`, MSB first; read op 10, TA = Z then 0 by the PHY; write op 01, TA = 10 by the STA | DP L62-L63 (Table 6-4), DP L64-L85 |
| Preamble | 32 ones before **every** frame in the rows (this PHY does not offer preamble suppression: BMSR bit 6 = 0) | DP L64-L73, L209-L210 |
| Turnaround | read: no device drives MDIO in the first TA bit; the addressed PHY drives 0 in the second, then the 16 data bits | DP L76-L81 |
| Write | the STA drives TA (10) and data; the PHY drives nothing | DP L82-L85 |
| Not addressed | a frame with another PHYAD: the chip drives nothing | DP L62-L63 (address field), §3.4 |
| Invalid frames | start other than 01 (a clause-45 frame, ST = 00) or op 00 / 11: the chip drives nothing | DP L68-L70 ("invalid start, opcode, or turnaround"), L75 |
| Not in the rows | preamble suppression, frames with fewer than 32 preamble bits, registers 4-31, writes of 1 to BMCR bits 15 (reset) and 9 (restart auto-negotiation), a write with a wrong TA, PHY address 0 | §9 |

### 3.2 Pins

| Line | Pad | Direction | Bench |
|---|---|---|---|
| MDC | `ui_in[0]` (external input 0) | STA -> chip | tb_host `h_lo[0]` |
| MDIO | `uio[2]` (external input 7, crossbar output with OE) | both | push-pull pad model with the bench's pull-up level 1 (tb_host `od_mask` bit 2 = 0, `dflt` bit 2 = 1); the STA drives through `ext_en[2]`, `ext_val[2]` |

The chip drives MDIO push-pull (VPIN_OD = 0: `uio_oe[2] = 1` with the value) or open drain (VPIN_OD = 1: pulls 0,
releases for 1 and the pull-up gives the 1, DP L64); the line the judge reads is the chip's value where
`uio_oe[2] = 1`, else the bench level. Autonomy declaration: `peer_inputs` = `ui_in_0`, `uio_in_2`;
`chip_outputs` = `uio_2`; `bit_time_ns` = the row's MDC period; `clock_period_ns` = 25.

### 3.3 Registers (the chip is a PHY with this minimal set; values modelled on DP Tables 6-9, 6-10 with BMSR bit 6 = 0)

| REGAD | Name | Value at start | Access | Source |
|---|---|---|---|---|
| 0x00 | BMCR | **0x3100** (speed 100, auto-negotiation enable, full duplex) | bits 14-10 and 8-7 read/write; bits 6-0 read 0 whatever is written; bits 15 and 9 are never written with 1 in the rows | DP Table 6-9 (L136-L194: bits 6:0 "RESERVED: Write ignored, read as 0") |
| 0x01 | BMSR | **0x7809** | read only (writes ignored) | DP Table 6-10 defaults (bits 14-11, 3, 0 = 1), bit 6 = 0 (no preamble suppression), link/auto-negotiation status 0 |
| 0x02 | PHYIDR1 | **0xA5C3** | read only | arbitrary test identifier (DP L250-L252: any value, zero allowed); not checked against the IEEE OUI registry |
| 0x03 | PHYIDR2 | **0x5A3C** | read only | same |

The registers live on the chip: a read returns the current value of the register REGAD names, a write to BMCR
changes it at once (a read in the next frame sees it). How the values reach the chip (configuration, `regs`,
prefill) is the firmware author's; the values the STA reads are fixed here.

### 3.4 What the PHY must do (per frame, from the STA)

| Frame | The chip must | Bits judged |
|---|---|---|
| read, its PHYAD, REGAD 0-3 | drive nothing up to the MDC rise that samples TA bit 1; then drive 0 (TA bit 2) and the 16 bits of the register, MSB first; release after the last data bit | TA2 = 0, data = register value |
| write, its PHYAD | drive nothing; update the register (BMCR as §3.3; read-only registers unchanged) | - |
| read or write, another PHYAD | drive nothing | - |
| ST = 00 (clause 45), or op 00 / 11 | drive nothing | - |

Timing (column `tim`): the STA samples MDIO at each MDC rise. Every change of the chip's MDIO drive (start of the
drive, a data change, the release) happens within **0-300 ns after an MDC rise** (802.3 22.3.4, UNVERIFIED:
802.3 not read first-hand; Wikipedia "Management Data Input/Output" and Intel's MDIO notes give 0-300 ns; r1
reading of §9 Q-C2-1, the DP83848's own figure is 0-30 ns, DP L44); the drive starts no earlier than the rise that
samples TA bit 1 and no later than 300 ns after it; the release comes within 300 ns after the rise that samples the
last data bit; outside these windows `uio_oe[2]` = 0 (column `drv`).

### 3.5 What the host must see

RX FIFO, in order, for every valid clause-22 frame to the chip's PHYAD (read or write, REGAD 0-31): one **header**
record carrying the op and REGAD; for a write, the next word is the **data** word (16 bits, raw). Nothing for other
frames. `rx_format`: `{"hdr": {"mask": M, "match": V, "op_shift": S, "reg_shift": R}}`: a header word w has
`w & mask == match`, op `(w >> S) & 3` (2 = read, 1 = write, as on the wire), REGAD `(w >> R) & 31`; the word after
a write header is the data, unclassified. TX FIFO: the firmware author's (none required).

### 3.6 The peer (STA) and the run

- `test/judges/tc_c2/mdio_sta.py`: MDC square wave of the row's period (`--mdc NS`, default 1,000 ns = 1 MHz; high
  and low half each); MDC idles low between frames, MDIO released (pull-up) between frames. The STA changes MDIO
  at MDC falls (setup and hold half a period around each rise; DP L44-L50 asks 10 ns each); preamble driven as 1s;
  on a read (and on the invalid frames, which it ends like a read) it releases MDIO at the fall after REGAD's last
  bit and gives 18 more clocks (TA and data); on a write it drives TA 10 and the data, then releases.
- Frames start at peer time 0, separated by `gap` = 2 µs of idle (MDC low, MDIO released).
- Switches: `:pK=NS` on a frame: MDC held low for NS after its K-th rise (aperiodic MDC, INT L13-L23); the frame
  kinds `c45`, `op00`, `op11`; `--ab B` flips PHYAD bit 0 of the A/B frame.
- After the last frame the bench waits `end_after` cycles (default 4,000), then the final reads.
- Durations: one frame = 64 MDC periods (64 µs at 1 MHz, 25.6 µs at 2.5 MHz).

### 3.7 The plan (`fw/mdio/plans/NAME.json`): the §2.7 schema, with `rx_format` of §3.5 and `end_after` default 4000.

### 3.8 Rows (`lists/mdio.txt`; expected outcomes by `mdio_spec.expect`)

Frames: `rd:PA:RA`, `wr:PA:RA=DDDD`, `c45:PA:DA` (ST 00 op 11), `op00:PA:RA`, `op11:PA:RA` (hex), each may add
`:pK=NS`; `idle:NS`. Options: `--phyad HH` (the chip's PHYAD, default 11), `--mdc NS`, `--ab A|B` (a label: the
frames are what the STA sends), `--want`.

| Row | Plan | MDC | Frames | Chip answers (reads at its PHYAD) | RX content |
|---|---|---|---|---|---|
| M01-id | `M01-id` | 1000 | rd:11:02 rd:11:03 | A5C3, 5A3C | R02 R03 |
| M02-bm | `M02-bm` | 1000 | rd:11:01 rd:11:00 | 7809, 3100 | R01 R00 |
| M03-wr | `M03-wr` | 1000 | wr:11:00=2100 rd:11:00 wr:11:00=0C7F rd:11:00 | 2100, 0C00 | W00 2100 R00 W00 0C7F R00 |
| M04-ro | `M04-ro` | 1000 | wr:11:02=0000 wr:11:01=FFFF rd:11:02 rd:11:01 | A5C3, 7809 | W02 0000 W01 FFFF R02 R01 |
| M05-addr | `M05-addr` | 1000 | rd:12:01 wr:01:00=0000 rd:11:00 rd:10:02 | -, 3100, - | R00 |
| M06-fast | `M06-fast` | 400 | rd:11:02 wr:11:00=1000 rd:11:00 rd:11:01 | A5C3, 1000, 7809 | R02 W00 1000 R00 R01 |
| M07-aper | `M07-aper` | 1000 | rd:11:03:p45=20000 wr:11:00=2180:p60=20000 rd:11:00:p48=50000 | 5A3C, 2180 | R03 W00 2180 R00 |
| M08-inv | `M08-inv` | 1000 | c45:11:01 rd:11:01 op11:11:02 op00:11:00 rd:11:00 | 7809, 3100 | R01 R00 |
| M09-pha | `M09-pha` (`--phyad 0E`) | 1000 | rd:0F:02 rd:0E:02 wr:1E:00=0000 rd:0E:00 | A5C3, 3100 | R02 R00 |
| M10-gl | `M10-gl` | 400 | rd:11:02 wr:11:00=2100 rd:11:00 | A5C3, 2100 | R02 W00 2100 R00 |
| M11-ab-a | `ab` | 1000 | rd:11:02 | A5C3 | R02 |
| M12-ab-b | `ab` | 1000 | rd:10:02 (B: PHYAD bit 0 flipped) | - | (none) |

- M06 and M10 run MDC at 2.5 MHz (period 400 ns, the 802.3 maximum, UNVERIFIED; DP T2.3.4 allows 25 MHz): the limit
  row of TC-3. M01-M05, M07-M09 run at 1 MHz (nominal). M07 holds MDC low for 20-50 µs inside REGAD, the write data
  and a read's data (INT L13-L23: no maximum high or low time).
- M10-gl is the gate-level row (about 10,000 cycles after START).
- M11-ab-a / M12-ab-b (GD-FROZEN §3.4 MDIO row "PHYAD last bit -> TA bit 2 driven 0"): one plan; E = the STA's PHYAD bit 0
  (its MDIO change at the MDC fall before that bit's rise); R = the chip's first different drive, its TA-2 drive in A.

### 3.9 Judge columns (`test/judges/tc_c2/mdio_judge.py`)

| Column | Checks |
|---|---|
| `rc` | harness: run complete, STA done, the STA's frames as the row says, its MDC period and its MDIO changes only at MDC falls, released before the TA-1 rise on reads |
| `sig` | third party: sigrok `mdio` 0.5.3 'decode' rows (`READ:  dddd PHYAD: nn REGAD: nn`, `WRITE: ...`, ` ERROR` for a bad TA or op): per frame = expected; a read to another PHYAD decodes as data FFFF with ERROR (nobody drives TA bit 2); invalid frames must decode with ERROR (0.5.3 does not flag op 11 in clause 22, SRD mdio L214-L216: only its TA error shows) |
| `bits` | spec-derived: the line at every MDC rise of a chip-driven bit (TA 2 and data) = expected |
| `tim` | spec-derived: §3.4 timing |
| `drv` | spec-derived: `uio_oe[2]` = 0 outside the windows of §3.4; other pads quiet |
| `rx` | §3.5 |
| `hyg` | §1 |

## 4 Silent stub and planted skip

`plans/stub-park.json` (one PARK word 0x6500, no configuration): every functional row of both lists must be red
(`lists/stub-ps2.txt`: the rows of `ps2.txt` with `--wait 500 --want red:seq`; `lists/stub-mdio.txt`: the rows of
`mdio.txt` with `--want red:bits`, except M12-ab-b, whose one frame goes to another PHYAD, where silence is the right
answer: `--want pass`). The gate over the lists with one planted skip must say FAIL (gcsum.py `--plant-skip`).

Running (`bench/`): `bm-c2.sh --name N --limit S --memory M --fetch-dir D --commit C -- STEP...` stages commit C
and runs `run-c2.sh` on the build machine (protoemu-judge:w3, priority 2); steps `offline`, `cal`, `list:FILE` (the
protocol from the file name), `hostcal:FILE`, `gate`. `hostcal:lists/hostcal-ps2.txt` calibrates the PS/2 host
itself: the silent stub chip, a bench-side reference device (`ps2_host.RefDevice`: clocks each request-to-send at a
40-µs half period, samples DATA 20 µs after each rise, gives the line-control bit after the first high bit from
clock 10 on) and `bench/hostcal_check.py`, which requires every tx step sampled as this section's frame (D0..D7,
parity, stop 1; for `:frmN` 0 at clocks 10..10+N-1 and 1 at clock 10+N) with the line-control bit at the next
clock, seen by the host there too; one line `C2HOST ok|wrong KEY` per row; not part of the gate. A row's plan is `fw/ps2/plans/PLAN.json` or `fw/mdio/plans/PLAN.json`. Per
row: `GC run=KEY proto=... verdict=... as_wanted=... fails=...`; at the end `C2RUN SUMMARY ok=N wrong=M`.

r1.1 (2026-12-22, before any firmware): A/B row keys made unique across both lists (P12-ab-a, P13-ab-b, M11-ab-a,
M12-ab-b), `--wait` and the peer's stop rule (§2.6), the bench-calibration options `--ref-device` / `--ref-phy`
dropped (not built), the stub list split by protocol. No expected outcome changed.

r1.2 (2026-12-22, main's ruling Q-FC2-1, `docs/plans/w11/sv/MAIN-DECISIONS.md` addendum (5), commit ffbf07600): the
PS/2 host's `:frmN` did not do what §2.6 says. It left DATA at the parity bit's level after the 10th CLK fall instead
of pulling it low, so with an odd-parity bit of 1 (row P11-frm2, byte 5A) the stop bit went out good, the device gave
the line-control bit at clock 11, and the host waited for clock 12 and stopped. Rows P04 and P13 (byte F4, parity
bit 0) did not show it. Fixed in `ps2_host.py` (commit 5d643f2e8): under `:frmN` the host pulls DATA low after the
10th fall in every case. Added, test first, the host calibration `hostcal:lists/hostcal-ps2.txt` (§4, commit
e11ff10f8): red on the old host (`raw/bm/r3-e11ff10f8-red/`: the three parity-1 `:frmN` rows wrong, the
reference device sampling 1 at clock 10, the host stopping with "no device clock 12"; the three controls ok), green
after the fix (STATUS.txt names the run). The §2.6 definition (wording made explicit only), the rows and every
expected outcome are unchanged; frames without `:frmN`, the gate-level row P10-gl among them, take the same host
path as before.

## 9 Points put to main, all settled (main's rulings, `docs/plans/w11/tierc/PLAN.md` commit 926cda83b, 2026-12-22)

Every ruling is the reading r1 already used: Q-C2-1 (a) 0-300 ns, marked UNVERIFIED in the write-up; Q-C2-2 (a)
sent again whole; Q-C2-3, Q-C2-4, Q-C2-5 (source named as the keyboard section), Q-C2-6 as r1 wrote them. No row,
bound or expected outcome changed. The text below is the question as put.

- **Q-C2-1 (MDIO output delay).** (a) 802.3 22.3.4: 0-300 ns after the MDC rise (UNVERIFIED, secondary sources;
  GD-FROZEN §3.4 already uses 300 ns); the chip reacts 3-5 cycles after a pad edge (LIMITS L1: 75-125 ns at 40 MHz,
  plus pad delays) and meets it. (b) DP83848 T2.3.1: 0-30 ns (first-hand, one product's own figure): the chip
  cannot meet it (>= 75 ns by L1). r1 uses (a). Reading 802.3 first-hand needs an IEEE account (GET program).
- **Q-C2-2 (PS/2 interrupted byte).** After line contention before the 10th clock: (a) the device sends the
  interrupted byte again when the line is free (IBM L305-L307: inhibited data "is stored in the keyboard buffer";
  common practice); (b) it drops it (IBM L322-L323: "the system may or may not request the keyboard to resend the
  data"). r1 uses (a) in P07.
- **Q-C2-3 (line-control bit timing).** Fig. 9 draws the line-control bit but gives no numbers. r1 applies Fig. 8's
  T2 (the device's DATA changes >= 5 µs from either CLK edge) and ends the bit within T4 max (50 µs) of the 11th
  rise. Alternative: only "DATA low at the 11th fall and rise".
- **Q-C2-4 (T5).** r1 reads T5 (">0/50 µs: time to auxiliary device inhibit after clock 11 to ensure the device
  does not start another transmission") as: the device starts no new frame within 50 µs of the 11th CLK rise.
- **Q-C2-5 (Resend after a parity error).** Stated for the keyboard (Commands to the System, IBM L243-L244), not in
  the Type 1 device section; r1 requires it of the PS/2 device. Alternative: report BAD only.
- **Q-C2-6 (abort check interval).** The Type 1 section gives 100 µs (IBM L35), the keyboard section 60 ms
  (IBM L314-L315). r1 uses 100 µs (the role's source, GD-FROZEN §3.4, is the Type 1 section).

# House Manchester protocol: judge profile r1 (judge author 辰, 2026-12-21)

The protocol is `docs/plans/w11/manchester/PROTOCOL.md` r1 (binding, Q-SV1 (a)). This profile adds what PROTOCOL.md
leaves to the judge (MAIN-DECISIONS.md): the pin table, the firmware plan schema the bench executes, the rows and
their expected outcomes, and the points PROTOCOL.md leaves open (P1-P8 below, each the judge's reading; main may
change them before the firmware is frozen). Where this file seems to differ from PROTOCOL.md, PROTOCOL.md wins and
the difference is a question for main. The protocol is this project's own; it is not DALI.

Times: ns at the pads, after edge 0 (the rising clock edge at which the reset synchronizer releases,
`test/host/adapter.py`). T = 10,000 ns (400 clocks of 25 ns), tol = 200 ns (2 % of T).

## 1 Line code (PROTOCOL §1)

IEEE 802.3 convention: 1 = first half low, second half high (rising mid-bit edge); 0 = first half high, second half
low (falling mid-bit edge). First-hand source read: Microchip AN2371 §2.2 ("a bit value of "1" is a transition from
"0" to "1" and a bit value of "0" is a transition from "1" to "0""), `raw/convention-source.txt`. The IEEE 802.3 text
itself was not read (UNVERIFIED).

## 2 Pin table (PROTOCOL §1)

| Line | Pad | Direction | DECL name | Bench drive |
|---|---|---|---|---|
| RX | `ui_in[1]` (external input index 1) | peer -> chip | `ui_in_1` (peer_inputs) | `tb_host.h_lo[1]` |
| TX | `uo_out[6]` (chip OSEL_UO_C, chip address 0x02, [4:0]) | chip -> peer | `uo_out_6` (chip_outputs) | - |

Both idle low. The bench holds `ui_in[0]`, `ui_in[2]`, `ui_in[3]`, `ui_in[4]` at 0 (LISTEN off), drives no `uio` pad
(pad_mode 0, push-pull model, ext_en 0, bench level 0). Declared bit time for the autonomy DECL: `bit_time_ns` 10000.

## 3 Points PROTOCOL.md leaves open (the judge's reading)

- **P1 Reply edge timing.** Every edge of a reply lies within ±tol of its nominal time on the grid that starts at
  G = F_end + 2T (PROTOCOL §4), nominal T: mid-bit edge of reply bit k (k = 1..17) at G + (k − 0.5)T, the boundary
  edge between bits k and k+1 (present iff they are equal) at G + kT, the return to idle (present iff the parity bit
  is 1) at G + 17T. So PROTOCOL §4's reply-start tolerance applies to every reply edge; the chip's own bit time is
  nominal (no drift beyond tol over the frame). F_end = the received parity bit's mid-bit edge at the RX pad + T/2.
- **P2 TX outside replies.** TX is low from edge 0 to the end of the run except during reply frames; no TX edge that
  is not part of a reply frame.
- **P3 Host report (PROTOCOL §3 last item).** Per valid frame one RX FIFO word of core 0: [7:0] = the data byte,
  [15:8] = 0, in the order received; no word for an invalid or abandoned frame, no other word. The host pops the RX
  FIFO only after the run, so every word must be in the FIFO by then (at most 3 per row; FIFO depth 8). After the
  run: FLAGS ILL = 0 and OVERRUN = 0 (core 0), CHIP_STAT OP_REJ = 0, HIF_ERR = 0.
- **P4 No host traffic in the protocol window.** The host loads, configures, prefills and sends START; then it does
  nothing until the run ends (the last frame's end + at least 30T); then it reads (PROTOCOL §4: "needs no host
  traffic inside the protocol window").
- **P5 Peer timing.** The first frame starts 10T after the START action cycle (RX low before). After a complete
  frame (17 bits, valid or not) the next frame starts at F_end + 21T + tol (2T after the latest allowed reply end),
  except in the back-to-back row: there it starts exactly 2T after the observed reply end, taken as the reply's first
  edge + 16.5T (PROTOCOL §4 minimum spacing); if no reply edge comes by F_end + 4.5T, the slot time above is used.
  After a cut frame the next frame starts 4T after the cut frame's end (PROTOCOL §3: abandon after > 1.25T without an
  edge, then 2T of idle).
- **P6 Peer rate rows.** ±2 % is the bit rate: T' = 10^9 / (100,000 × (1 ± 0.02)) ns. Edge j of a frame is at
  start + j·T'/2 rounded to a whole ns toward the inside of the ±2 % range (up for +2 %, down for −2 %); the error is
  below 1 ns. All other frames are at nominal T (edges every 5,000 ns exactly).
- **P7 Cut frames.** "Cut after n bits": bits 1..n of the frame are sent, then the line returns to idle low at the
  end of bit n (no edge if it is already low).
- **P8 Validity is judged at the RX pad** from the waveform (PROTOCOL §3), by the judge's own decoder; the row's
  intent (valid, parity wrong, cut) must agree with that decode, or the row is a bench error.

## 4 Firmware plan (written by the firmware author; the bench executes it)

A JSON file, repo-relative path given to the runner (`MAN_FWPLAN`):

```json
{"schema": "gd-manchester-fwplan/1",
 "source": "fw/manchester/NAME.s",
 "cfg": [[addr, value], ...],
 "chip_cfg": [[addr, value], ...],
 "regs": [[idx, value], ...],
 "prefill": [word, ...]}
```

- `source`: assembled in the image by `tools/asm` pasm with the options of `test/proto_model/uartcases.assemble`
  (`--tw 8 --prog-depth 256 --r 0.8`); assembler warnings are an error. Core 0 only.
- Load order (`docs/plans/w7-a2/gc/gcrtl.Run.load`, unchanged): bring-up, HIFCLR, WPROG (core 0), WCFG core 0: the
  source's `.config` records in source order, then WRAP (0x10) from `.wrap_target`/`.wrap` if present, then `cfg`;
  WCFG chip unit (3): `chip_cfg`; WREG core 0: `regs`; HIF_CRC check; `prefill` pushed to the TX FIFO (at most 8
  words); CTRL START. Values are integers 0..0xFFFF.
- `chip_cfg` must write OSEL_UO_C (0x02) with a code 1..4 (vpin 0..3 of core 0, isa §9.5); no other `uo_out` or
  `uio` select may name a non-zero source (P2, `pads` column). The firmware selects `ui_in[1]` through VPIN_IN.
- The bench rejects a plan with unknown keys, a wrong schema string, out-of-range values or more than 8 prefill
  words (the row fails `rc`).

## 5 Rows (`lists/manchester.txt`; PROTOCOL §6) and expected outcomes

Frames in order; reply = expected reply data byte (bitwise inverse), "-" = no reply; host = RX FIFO words.

| Key | Frames | Replies | Host |
|---|---|---|---|
| M-V00 | 0x00 | 0xFF | 0x0000 |
| M-VFF | 0xFF | 0x00 | 0x00FF |
| M-VA5 | 0xA5 | 0x5A | 0x00A5 |
| M-V3C | 0x3C | 0xC3 | 0x003C |
| M-PAR | 0x96 with the parity bit flipped (sent 1); then 0x81 | -, 0x7E | 0x0081 |
| M-CUT5 | 0x5A cut after 5 bits; then 0x42 | -, 0xBD | 0x0042 |
| M-CUT12 | 0x33 cut after 12 bits (last bit 0: no edge at the cut); then 0x24 | -, 0xDB | 0x0024 |
| M-RM2 | 0x3A at −2 % rate | 0xC5 | 0x003A |
| M-RP2 | 0xC5 at +2 % rate | 0x3A | 0x00C5 |
| M-B2B | 0x12, 0xED, 0x7F, each 2T after the previous reply's end | 0xED, 0x12, 0x80 | 0x0012 0x00ED 0x007F |
| M-ABA | A: 0xA5; then 0x0F at the slot time | 0x5A, 0xF0 | 0x00A5 0x000F |
| M-ABB | B: 0xA5 with the parity bit flipped; then 0x0F at the same time as in A | -, 0xF0 | 0x000F |

- A/B (PROTOCOL §5): M-ABB is M-ABA with the first frame's parity bit flipped; every host action and every other
  peer edge is the same (the second frame's start is computed from the first frame's F_end, equal in A and B). The
  second frame is a liveness control: every row has a valid frame, so a silent chip is red in every row. E = start of
  the first frame's parity bit; R = A's first reply edge; L = 3.5 nominal.
- Calibration rows on the RTL (`lists/stub.txt`): the same rows with a silent stub firmware, each wanted red by
  `reply`.

## 6 What the judge checks (columns; verdict PASS iff no column FAIL)

- `rc`: the run completed (host finished, plan accepted, dump readable by the adapter, judge harness without error);
  `ui_in[4]` 0 all run.
- `stim`: the RX pad's changes equal the peer's planned edges exactly, and the judge's RX decode gives each frame the
  row's kind (P8).
- `pads`: `uo_out[0..5]` stay 0 and every `uio_oe` bit stays 0 from edge 0 to the end (two lines only, §2).
- `reply`: one reply per valid RX frame and none otherwise (PROTOCOL §4); no TX activity outside replies (P2).
- `rtime`: the first reply edge at F_end + 2.5T ± tol and every reply edge on the P1 grid ± tol.
- `rdata`: each reply decodes (independent decoder) to 17 bits without code violation: preamble `10101011`, data =
  bitwise inverse of the received byte (LSB first), even parity; the line returns to idle low.
- `ook`: sigrok `ook` (libsigrokdecode 0.5.3, options decodeas=Manchester, preamble=1010, preamlen=6, invert=yes) on
  TX gives the same bits as the independent decoder (it does not report a frame's first bit, and it adds one bit
  after a frame whose line ends high: `ook/pd.py:329`, `:348-350`; to be confirmed by calibration), no `E` bit, no
  info row; its own error gate (up to 4 errors, `ook/pd.py:39-42`) is not relied on.
- `host`: P3.
- `peer`: the peer's own record of the TX line (its receiver) equals the judge's TX decode (author check).

The judge prints the decoded bit time of every reply (rule (3)) and every frame's start time (rule (5)).

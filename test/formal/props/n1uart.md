# N1-UART, chip version — statement from the specs (W7-F6, role 壬; written 2026-12-15 before any binding)

Spec lines of the w7 branch at d3063434a. The binding (props files of W7-F6, test/formal/jobs_w7f6.py) comes after this
file and must not change it. Readings where the specs are silent are marked R<n> and listed for main at the end.

## Sources

- design v1 §6.4 row N1-UART (v1:258): 全部字节正确、不报 frame_error（8N1；每位 8 拍小周期，实际速率靠仿真，缺口写明）；
  起点为具名 assume「装载后状态」; method 有界 ≥ 2 帧，无界加分; minimum example 门槛边固件变体；逐条删 assume；从判官源码
  提取状态生成 cover. v1:260: 「装载后状态」(SRAM 初值约束、scrub 已完成、配置已写) is a named assume, in the
  necessity audit, reachability shown by one simulation from reset through an SPI load; required depth from the
  shortest violating path, never lowered.
- design v1 §6.3 V10 (v1:231): N1-UART = chip RTL + firmware image + the **unmodified** alexforencich `uart_rx` /
  `uart_tx` (MIT, pinned `1b867e53af73`). v1 §7 G-E (v1:281): 收发两向至少有界 ≥ 2 帧并过必要性审计; judge = SymbiYosys,
  N1's specification is the third-party RTL; fallbacks if the depth is not reached: 固件镜像常量化（ROM 化）、SRAM 缩到实际
  用量; otherwise stop for the owner (no narrowing such as "TX only").
- isa §10.6.5 (isa:9366-9385): 8 cycles per bit, start at the named "post-load state"; the images: **transmit** = the
  one-character-per-word encoding example of isa §4.22 (8N1, direct pin vp0) with NCO_PER = 0x000800 (P = 8) and
  H = P − 1 = 7.0; **receive** = the reference receive firmware of isa §10.6.6 configured for 8N1 (TR = 8,
  BE_CTL = 0x0002, CRC_RESID = 0x0000) with NCO_PER = 0x000800 and 1.0 ≤ H ≤ 4.0. Coverage limit stated there: the
  transmit image drives a direct pin, so the bit-engine transmit path (TXHOLD) is not covered by N1.
- isa §4.22 (isa:3661-3693): the transmit program (10 words, hex listed), its preconditions (isa:3663-3665: vp0 = TX,
  direct, push-pull, OE = 1, idle high; P = 1 bit; H = P − 1; OSR LSB first, AUTOPULL = 0, NOSTALL = 0), one character
  per TX FIFO word in [7:0]; back-to-back the stop bit lasts 10 cycles (isa:3691-3693).
- isa §10.6.6 (isa:9389-9460): the receive program (31 words, hex listed) and its host configuration (isa:9400-9419:
  VPIN_IN = 0x0330 with the RX input `ui_in[3]`, SHIFT_CTL = 0x1000, BE_PINS = 0x0008, BE_CTL = 0x0002, BE_FMT = 0x0020,
  CRC_POLY = 0x0001, CRC_INIT = 0, CRC_RESID = 0, NCO_CTL = 0, WRAP = 0x1001, Y = 0x1000, TR = 8).
- isa §7.9 (isa:6863-6870): the RX FIFO word: [0] PE (0 with parity none), [n:1] data LSB at bit 1, [n+1] received
  parity bit (0 with parity none), [13:n+2] 0, [14] FE (first stop bit sampled 0), [15] BRK.
- isa §9.11 (isa:8836): Tiny Tapeout recommended pins UART RX `ui_in[3]`, UART TX `uo_out[4]`.
- isa A.2.2 (isa:10065-10077): host timing minimums (SCK period ≥ 8 T, high and low ≥ 2 T, MOSI setup ≥ 1 T and hold
  ≥ 2 T, t_CSS ≥ 8 T, t_CSH ≥ 4 T with SCK low at the CS_n edge, t_CSW ≥ 8 T); A.6.5 (isa:10335-10350) CTRL START;
  A.6.8 (isa:10386-10437) XFER, push of TX word j in the detection cycle of its last bit; A.6.3, A.6.4, A.6.7 (WPROG,
  WCFG, WREG) for the load; §2.15 (isa:1200-1335) the configuration map (OSEL_UO_B, LISTEN_CTL, WRAP, NCO, VPIN_IN).
- Required depths (owner 2026-12-06 「需要深度按推荐」, depths-draft a3eec5ab §5): **TX 609, RX 296** (harness C, chip
  with SPI), each with the cover of its deepest event at depth − 1: TX "URX tvalid of byte 2" (step 607), RX "RX word 2
  in the RX FIFO" (step 294).
- The judge (specification of N1): `uart_rx.v`, `uart_tx.v` of alexforencich/verilog-uart at 1b867e53af73, copied
  verbatim (sha256 e686104e…9f5c rx, e9559dde…9d34 tx; probe/formal-mini/vendor/verilog-uart/PIN), DATA_WIDTH = 8,
  prescale = 1 (one bit = prescale·8 = 8 cycles, uart_tx.v:95,104 and uart_rx.v:111,118).

## Harness C (the environment of both directions)

- The product chip (V-CHIP view, test/formal/README.md 1.1) with its SPI host pins (`ui_in[7:5]`) driven by a scripted
  host at the A.2.2 minimum timings (above), every other input held at a fixed level by the same script, except the
  UART RX pin `ui_in[3]` in the RX direction, which is the peer's line.
- **Start (named, v1:260): the after-load state** `POSTLOAD_N1TX` / `POSTLOAD_N1RX`: reached from reset through the
  pins (reset, scrub, then SPI frames: configuration, program, PC), every core HALTED and never started, core0's
  program and configuration written, LISTEN released. Its reachability is shown by the v1:260 load comparison
  (README 2.5) of the cover job of that start. The scripted host continues after the start (the CTRL START frame, and
  in TX the XFER frame); keeping the script after the start (the driver window) is a named start constraint and in
  the audit.
- **TX direction.** core0 runs the §4.22 image (P = 8, H = 7.0), its vp0 selected onto `uo_out[4]`. After the start
  the host sends CTRL core0 START, then one XFER frame (tt = core 0, rr = none, n_tx = 2) carrying two TX words W1, W2
  whose 16 bits are free (any value; the character is W[7:0], W[15:8] is ignored by the image). The peer is
  `uart_rx` (prescale 1, m_axis_tready = 1) on `uo_out[4]`.
- **RX direction.** core0 runs the §10.6.6 program with the 8N1 configuration (H = 2.0, R5). After the start the host
  sends CTRL core0 START and then nothing (CS_n high). The peer is `uart_tx` (prescale 1) driving `ui_in[3]`; its
  bytes are free (any values, any number of frames), handed over by the AXI-Stream rule.

## Statement

TX direction (bytes the host writes over SPI, judged by `uart_rx`):

- **(TX-DATA)** Every byte `uart_rx` delivers (m_axis_tvalid) equals W_k[7:0] of the oldest host TX word W_k not yet
  delivered, in the order the host sent them; a delivery with no word outstanding is a violation. (v1:258 全部字节正确)
- **(TX-FRAME)** `uart_rx` never raises frame_error. (v1:258 不报 frame_error)
- **(TX-LIVE)** Every host TX word is delivered: W_k is delivered no later than 100 cycles after the later of (the
  host's last rising SCK of W_k) and (the delivery of W_{k−1}). (R3)

RX direction (frames `uart_tx` sends, judged at the RX FIFO of core0, the host-visible channel, A.6.8):

- **(RX-DATA)** For every k ≥ 1: whenever core0's RX FIFO holds at least k words, its k-th word from the head (the k-th
  word pushed since the start; the host pops nothing) equals the §7.9 word of the peer's k-th byte B_k for 8N1:
  {BRK = 0, FE = 0, [13:10] = 0, [9] = 0, [8:1] = B_k, [0] PE = 0}, i.e. B_k << 1; and the peer has started at least k
  frames. (v1:258 全部字节正确、不报 frame_error: FE and BRK are the chip's frame-error report)
- **(RX-LIVE)** Every peer frame is received: when the peer's k-th frame has ended (its stop bit complete) 8 cycles
  ago, the RX FIFO holds at least k words. (R3)
- **(RX-OVR)** core0's OVERRUN stays 0 (no word dropped; the host pops nothing and at most a few words arrive within
  the depth, below FIFO_DEPTH).

**Method** (v1:258, depths-draft §5): BMC from the named start, required depth TX 609, RX 296, with the cover of the
deepest event (TX: `uart_rx` delivers the second byte; RX: the RX FIFO holds 2 words) at depth − 1. Covers are taken
from the judge's source (K3-14; v1:258 从判官源码提取状态生成 cover): each branch of the judge's state machine that a
correct exchange passes through, at the cycle it is reached, for both frames; the binding lists file and lines.

**Named assumptions** (each in the necessity audit, each with a cover):

- the after-load start (above) and its driver window;
- RX: **PEERAXI** — the peer's byte source obeys AXI-Stream (once tvalid is high without tready, tvalid stays high and
  tdata stays the same in the next cycle; the uart_tx interface contract, as in the W1 reduced N1);
- RX: **PEERSTART** — the peer begins its first frame (tvalid) no earlier than the cycle in which core0 first issues the
  instruction at 0x01 (`WAIT !P1, ANC`, the armed start wait; isa:9424) after the start. A UART receiver that is not yet
  armed cannot be required to receive a frame already in progress (isa:9422 "arm only on an idle (high) line"). (R4)

## Readings (marked; for_main)

- **R1 (TX precondition vp0 OE = 1, idle high, isa:3663).** No host register sets a vpin's out/oe latches (isa §2.8,
  §2.15: only SETV/SETD/SETX, side-set, OUTB and the engine write them; reset leaves out = oe = 0, so `uo_out[4]` is
  0 = not driven). The image as listed starts with PULL and never sets OE. The harness loads the 10 words at 0x00-0x09
  unchanged (WRAP 0x00-0x09) plus a two-word prologue at 0x0A: `SETX vp0=1` (0xCA11), `JMP 0x00` (0x0500), and writes
  PC = 0x0A before START. The prologue establishes exactly the listed precondition and is not part of the loop.
- **R2 (TX peer listens from an idle line).** Before the prologue the pad is 0 (not driven), a break to any receiver.
  `uart_rx` is held in reset until the first cycle after the start in which `uo_out[4]` is 1 (the image's precondition
  "idle high" holds), then never again. It sees every later level.
- **R3 (delivery bounds).** v1:258 "全部字节正确" read as "every byte arrives and is correct", not only "no byte arrives
  wrong". The bounds are hand counts from the specs with slack: TX, from the last SCK rise of W_k: detection 2-3
  cycles (A.2.2), PULL, ANCHOR, SETV start edge at d+2 (isa:6580-6582), 9 bits of 8 cycles, `uart_rx` delivers at its
  stop sample (uart_rx.v:120-124) about 77 cycles after the start edge: about 85, bound 100. RX: the chip's stop sample
  lies at t_e + 72 + [2 + ⌈H⌉, 3 + ⌈H⌉) (isa:9382-9384), the PUSH retires one cycle later; the peer's frame ends at
  t_e + 81 (start 8, data 64, stop 9 cycles, uart_tx.v:95,104,108): the word is in the FIFO at about the frame end,
  bound frame end + 8.
- **R4 (peer start).** The specs do not state when the peer may begin; PEERSTART is the weakest rule under which the
  receive program can be expected to catch the first frame whole. It is bound to the stable monitor names of isa
  §3.14.8 (`core0_issue`, `core0_pc`).
- **R5 (RX H).** isa:9381 allows 1.0 ≤ H ≤ 4.0; the harness uses H = 2.0 (NCO_H_L = 0x0200): sample at
  S_k − t_e − 8k ∈ [4, 5), the centre of an 8-cycle bit for the exact-period peer.
- **R6 (TX word high byte).** isa:3661 puts the character in [7:0]; W[15:8] is left free (any value), so the property
  also says the image ignores it.

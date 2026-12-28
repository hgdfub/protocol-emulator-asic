# host_if terms shared by P5, H1, H2, H3 — from the specs (W7-F3, role 壬; written 2026-12-08 before any binding)

Spec lines are of the w7 branch at d6f98dee (docs/specs unchanged since the RTL pin d014f5f1). This file defines the
spec terms that the statements `p5.md`, `h1.md`, `h2.md`, `h3.md` use. It states no property and names no RTL signal;
the binding comes after it and must not change it.

## Sources

- isa A.2.1 (isa:10045-10063): SCK `ui_in[7]`, CS_n `ui_in[6]`, MOSI `ui_in[5]`, MISO `uo_out[7]`; mode 0; MSB first;
  "SCK, CS_n and MOSI are oversampled by the chip clock through 2-stage synchronizers"; "SCK must be low whenever CS_n
  changes. SCK high while CS_n is high is the O7 self-test entry".
- isa A.2.2 (isa:10065-10085): the host timing table (cycles: SCK period ≥ 8 T, SCK high and low ≥ 2 T, MOSI setup
  ≥ 1 T and hold ≥ 2 T, t_CSS ≥ 8 T, t_CSH ≥ 4 T with SCK low at the CS_n edge, t_CSW ≥ 8 T); isa B row 308
  (isa:11409) gives the same numbers in cycles.
- isa §10.8.1 (isa:9603-9606): a pad edge captured at clock edge s is shown by the synchronized signal in cycle s+1 and
  "detected against the previous cycle".
- isa §2.17 (isa:1376-1386, 1399-1403): rst_sync is asynchronous RESET_B plus a synchronous clear (R+C); the host_if
  SCK, CS_n and MOSI synchronizers reset to the idle levels SCK 0, CS_n 1, MOSI 0.
- isa §3.13.2-3.13.3 (isa:2275-2304): R = the first cycle with rst_sync deasserted; the scrub runs in R … R+255
  (SCRUB_CYCLES = 256, isa D.1 row 1); BUSY while the scrub is active.
- isa A.3.1 (isa:10139-10162): frame, H1, the closed list of the frame state, the other host_if registers.
- isa A.3.2 (isa:10164-10193): byte layout; "An illegal argument byte at position k gives 0xFF from MISO byte k+1 on".
- isa A.3.3 (isa:10195-10214): header, refusal at byte 0 (BUSY sampled when CS_n falls), "Every legality check of a
  command is complete when its header completes, before its first action", detection cycle.
- isa A.3.4 (isa:10216-10222): command classes. isa A.5 (isa:10249-10273): command set, header lengths, legal bytes.
- isa A.6.3-A.6.14 (isa:10301-10563): per command: legality, action points. isa A.7 (isa:10565-10581): illegal,
  refused, rejected. isa A.8 (isa:10583-10651): the OP bus, issue cycles. isa A.10.1-A.10.3 (isa:10711-10781):
  HIF_ERR, HIF_CRC, record control (REC_CFG0/1 legality). isa A.11 (isa:10783-10847).

## Terms

- **Pads.** CS(c), SCK(c), MOSI(c): the level of `ui_in[6]`, `ui_in[7]`, `ui_in[5]` in cycle c (the value the clock edge
  at the end of cycle c captures).
- **Synchronized pins** (2-stage, isa:10059, 9603-9606; reset isa:1381-1382, 1401-1403). For X in {CS, SCK, MOSI}
  with idle level I_CS = 1, I_SCK = 0, I_MOSI = 0: stage 1 X1 and stage 2 X_s; in a cycle in which rst_sync is
  asserted both are I_X (asynchronous reset); otherwise X1(c+1) = (rst_sync asserted in c) ? I_X : X(c) and
  X_s(c+1) = (rst_sync asserted in c) ? I_X : X1(c). So, away from reset, X_s(c) = X(c−2). The edge-detection previous
  value X_p(c) = X_s(c−1) (reset I_X the same way).
  We write CS_n_s, SCK_s, MOSI_s for CS_s, SCK_s, MOSI_s.
- **Frame** (isa:10141-10144). A frame starts in a cycle f with CS_n_s(f) = 0 and CS_n_p(f) = 1 (the detected falling
  edge; "a frame starts only at this edge, never at a low level") and ends in the first cycle e > f with CS_n_s(e) = 1
  ("until host_if detects CS_n high"). Its cycles are f … e (reading T-R1). A frame whose cycle f lies in R … R+255 is
  a **BUSY frame** ("BUSY is sampled when CS_n falls", isa:10200-10201; BUSY while the scrub is active, isa:2303).
- **Detected rising SCK edge** rise(c): f < c ≤ e−1 of some frame (CS_n_s(c) = 0, c not the frame's first cycle),
  SCK_s(c) = 1 and SCK_p(c) = 0 (isa:9605 "detected against the previous cycle"; reading T-R2 for c = f).
- **Bits and bytes** (isa:10054-10055, 10058): each detected rising SCK edge in a frame takes one MOSI bit, MOSI_s(c)
  (reading T-R3). Bits are MSB first; byte k (k = 0, 1, …) of the frame is made of bits 8k … 8k+7. Byte k **completes**
  in the detection cycle d_k of its last bit (bit 8k+7). Byte 0 is the command byte C. A partial byte at the frame's end
  is not a byte.
- **Header** (isa:10197-10199, A.5): the command byte plus the fixed argument bytes; header length H(C): NOP 1, READ 2,
  RDBOOT 3, HIFCLR 2, RECCFG 5, ARM 1, MARK 3, RECCLOSE 1, WPROG 2, WCFG 2, CTRL 2, WEVT 3, WREG 4, XFER 2. The header
  completes in d_{H(C)−1}.
- **Legal command bytes** (A.5, isa:10253-10269): 0x01-0x08 (NOP, READ, RDBOOT, HIFCLR, RECCFG, ARM, MARK, RECCLOSE);
  0x10-0x12 (WPROG n); 0x20-0x23 (WCFG u); 0x30-0x33 (CTRL u); 0x40 (WEVT); 0x50-0x53 (WREG u); XFER 0b10ttrr00 except
  tt = rr = 3 (0xBC). Every other byte is an illegal command byte (0x00, 0xFF, 0x09-0x0F, 0x13, …).
- **Illegal argument bytes** (A.7 isa:10569, A.6.3-A.6.10, A.10.3). In a frame whose command byte is legal, byte k ≥ 1 is
  illegal when (and only when):
  - WCFG: k = 1 and a = byte 1 > 0x3F (isa:10328);
  - CTRL u: k = 1 and (u, SUB) is not in the table of A.6.5 (u = 0-2 with SUB 0x01-0x06; u = 3 with SUB 0x01)
    (isa:10346-10355);
  - WEVT: k = 2 and SET = byte 1 = 0x00 and CLR = byte 2 = 0x00 (isa:10365);
  - HIFCLR: k = 1 and (M = 0x00 or M[6:5] ≠ 0) (isa:10447);
  - RECCFG (REC_CFG0 = {byte 1, byte 2}, REC_CFG1 = {byte 3, byte 4}; isa:10457-10459, 10756-10777): k = 1 and
    REC_CFG0[15:12] ≠ 0; k = 2 and TRACE_W = REC_CFG0[2:1] = 3; k = 3 and REC_CFG1[15:9] ≠ 0; k = 4 and PAIR_EN =
    REC_CFG1[0] = 1 and (PAIR_A = REC_CFG1[4:1] > 12 or PAIR_B = REC_CFG1[8:5] > 12 or PAIR_A = PAIR_B). The illegal
    byte is the byte that completes the illegal field (reading T-R4);
  - WPROG: PC ≥ PROG_DEPTH; never, since PROG_DEPTH = 256 and PCW = 8 (isa:10308-10309, D.1 row 1).
  No other argument byte and no byte after the header is illegal (every legality check is complete at the header's end,
  isa:10197-10199; data words are opaque). Once a frame has an illegal byte, IGNORE holds to its end (isa:10569): a
  frame **carries an illegal byte** iff its command byte is illegal or one of its argument bytes is.
- **Refusal** (isa:10200-10204, A.5 last column, A.7 isa:10570): decided in d_0 for the whole frame; for WPROG n:
  refused iff the frame is a BUSY frame or core n is not HALTED in d_0 (isa:10310-10313); for RDBOOT: refused iff
  REC_STAT.STATE ≠ 3 or REC_STAT.CHAIN_EMPTY = 0 in d_0, both evaluated in the cycle byte 0 completes (isa A.6.14
  L10555-10557 as amended by design v1 §13 change record S82, L735; A.3.3 L10200; also A.5 0x03 row L10255, A.7 L10570;
  amended 2026-12-12, W7-F3 round 4, owner ruling Q9; before: STATE ≠ 3 alone). Accepted = legal and not refused.
- **REC_STAT.CHAIN_EMPTY in BOOT** (REC_STAT[3], isa A.10.3 L10696; defined per mode in tape.md §9.2 L1093-1097): with
  STATE = 3 (BOOT tape closed), CHAIN_EMPTY = 1 iff every closing word of the tape has entered the FF queue and the FF
  queue is empty (q = 0), i.e. every word of the tape, closing words included, is in the record SRAM and REC_WCNT is final
  (isa A.6.14 L10556). STATE is 3 from the end cycle e of the tape while the closing words are still being written
  (tape.md §8.1 L883, §8.3; isa A.6.14 L10556), so STATE = 3 alone does not mean CHAIN_EMPTY = 1.
- **HALTED** (isa §2.16, isa:1338-1340): the core's run state is HALTED (not FETCH, not RUN).
- **OP** (A.8, isa:10585-10600): in cycle h the OP bus has `valid`, `type` (3 bits), `addr` (10), `data` (16); "issued in
  h" = valid in h. Type 0 = write program, addr = {core[1:0], pc[7:0]}; type 4 = pop RX FIFO.
- **host_if-local action** (isa:10027-10031, A.3.4): HIFCLR, RECCFG, ARM, MARK, RECCLOSE at their action points (the
  last bit of their header, A.6.9-A.6.13).
- **host_if register groups** (isa:10147-10158): the **frame state** (closed list: the bit and byte counters; the MOSI
  shift register and the 16-bit word assembly register; the MISO shift register; the captured status byte S; the
  command register and its decode; the header argument registers; the IGNORE and refusal flags; the XFER count
  snapshot, the effective counts and the word counter; the address counters of WPROG, WCFG, READ and RDBOOT; the
  READ/RDBOOT holding register); the **pin-only registers** (the synchronizers and the edge-detection previous values
  of SCK, CS_n and MOSI); the **other host_if registers** (the XFER pop commit, HIF_ERR, HIF_CRC, the record control
  registers, the O7 self-test registers). "A register added to host_if is placed in one of these groups".
- **Write** to a register in cycle c: its value in c+1 differs from its value in c (reading T-R5).
- **Action** in cycle c (H2, H3; isa:10792-10794): an OP issued in c, or a host_if-local action in c, or a write in c to
  a host_if register that is neither frame state nor pin-only.
- **MISO** = `uo_out[7]` (isa:10052). **ST(c)** = CS_n_s(c) ∧ SCK_s(c), the O7 self-test state (isa:8960).

## The environment assumption (named; isa A.11 isa:10820-10822)

"the host obeys A.2.2 (SCK period ≥ 8 cycles, levels ≥ 2 cycles, CS_n timing). It is a named assumption and goes into
the necessity audit." Name: `HOSTTIMING`. On the pads, in cycles (reading T-R6; an edge of a pad at c means its level
in c differs from its level in c−1):

- E1 every SCK level lasts ≥ 2 cycles: an SCK edge at c ⇒ no SCK edge at c−1;
- E2 consecutive rising SCK edges are ≥ 8 cycles apart;
- E3 MOSI setup ≥ 1 and hold ≥ 2 around a rising SCK edge at c: MOSI(c−1) = MOSI(c) = MOSI(c+1);
- E4 t_CSS ≥ 8: a falling CS_n edge at a ⇒ no rising SCK edge in a … a+7;
- E5 t_CSH ≥ 4: a rising CS_n edge at b ⇒ no rising SCK edge in b−3 … b;
- E6 t_CSW ≥ 8: a rising CS_n edge at b ⇒ no falling CS_n edge in b+1 … b+7;
- E7 SCK is low whenever CS_n changes (isa:10061): a CS_n edge at c ⇒ SCK(c−1) = SCK(c) = 0.

SCK high while CS_n is high (the O7 entry) is allowed. The assumption constrains the three host pins only; `rst_n`,
`ui_in[4:0]` and `uio_in` stay free.

## Readings (marked; for_main)

- T-R1 The frame includes its end cycle e (the cycle in which CS_n high is detected): "from the CS_n fall to its
  release" (isa:10789-10790, 10800-10801) read as f … e.
- T-R2 A rising SCK edge detected in the frame's first cycle f is not a bit of the frame. Under HOSTTIMING (E4, E7) it
  cannot occur; without HOSTTIMING the specs are silent.
- T-R3 The bit taken at a detected rising edge in cycle c is MOSI_s(c), the MOSI pad level of the cycle in which the
  SCK pad rose (isa:10055 "The chip samples MOSI on the rising edge of SCK"; both through the same synchronizer depth).
- T-R4 The illegal byte of a multi-byte illegal field (RECCFG PAIR_B spans bytes 3 and 4) is the byte that completes the
  field; REC_CFG1[15:9] ≠ 0 lies in byte 3 alone and is detected there.
- T-R5 A write is observed as a change of value; a write that stores the value already held is not observable at the
  register and is not checked.
- T-R6 The pad-level discretization of the A.2.2 times (one level per clock cycle), as listed E1-E7.
- T-R7 (added with the binding, before any run) A check that compares a value one or two cycles after its trigger
  cycle (a write seen as a change, HIF_ERR one cycle after d_1, HIF_CRC one cycle later) is not made when rst_sync is
  asserted in the checked cycle, and the frame flags read as cleared in a cycle with rst_sync asserted (that cycle is
  the frame's e). In such a cycle every host_if register holds its reset value because of the chip reset (isa §2.17;
  A.3.1 "host_if is reset with the chip"), not because of host_if; the specs do not say whether a reset counts as a
  write. Checks made in the trigger cycle itself (an OP issued, a local action) are made in every cycle.

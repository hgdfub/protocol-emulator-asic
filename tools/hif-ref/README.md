# tools/hif-ref: independent chip-side reference model of host_if (W4-I)

OCaml library `hif_ref` (stdlib only). It models host_if, the chip's SPI-slave command interface
(`docs/specs/isa.md` Appendix A), as seen from the chip side, for the differential test against the RTL's
host_if, as the judge of the SIM-OUT host_if bins, and as the log-to-OP converter of BOOT replay
(`tape.md` §13.1). Written from the spec only; the author has not seen the RTL, its tests, `fw/host/`,
`model/` or `tools/lockstep/`.

## What was read

- `isa.md` Appendix A L9918-10945 (text identical at 95019e5 and HEAD de279c3, sha256 of those lines
  d7a15d07...); §1.8 L487-501, §3.1.1 L1546-1553, §3.10 L2116, §10.8.1 L9500-9527, §2.17 L1362-1399,
  §3.13.2-3 L2262-2294, §2.11 L1032-1055, §2.16 L1324-1357, §3.12.1 L2213-2229, §8.9.5 L7454-7458,
  §9.3 L8367-8384, §9.14 L8844-8894; L543 and L560 (PCW).
- `tape.md` §2.5 L325-358, §8.1 L872-886, §8.3 L904-929, §8.5 L951-987, §8.6-8.7 L1034-1058, §9.2
  L1093-1097, §9.3 L1151-1156, §9.5 L1211-1227, §13.1 L1606-1621.
- design v1 L125-133 and change records S10, S11, S17, S23a (L447, L448, L455, L463).
- design v1 §13 change record **S82** (L735, owner 2026-12-11; W7-R2M): RDBOOT is accepted only while REC_STAT.STATE = 3
  **and CHAIN_EMPTY = 1** (`isa.md` A.6.14 L10555-10557 and its restatements A.5 L10255, A.7 L10570, A.13.1
  L10948; `tape.md` §8.5 L995, §8.6 L1044, TA45). `Chip` takes both from the status of the cycle byte 0 completes
  (A.3.3 L10200); before S82 (pin d014f5f1 and earlier) the model accepted RDBOOT in STATE 3 alone.
- Brief: `docs/plans/2026-11-19-w4-understand/06-appA-host-if.md` §2 only (L587-707).
- Readings register `docs/plans/2026-11-19-w4-readings.md` **as of commit 95019e5**: section D (RD-50 to
  RD-63) and RD-72, RD-73, all followed (table below).
- Points the readings do not settle: `docs/plans/w4-i/questions.txt` (Q1-Q10).

## Modules

| Module | Role |
|---|---|
| `Types` | build constants, status inputs, per-cycle inputs and outputs, OP and local-action types |
| `Chip` | **Contract P**: `create : build -> t`, `step : t -> inputs -> outputs` (one call per clock cycle), `events` (annotations of the last step) |
| `Frames` | **Contract F**: `convert : build -> frame_log list -> result` (write log to ordered OPs and local actions) |
| `Consistency` | `check ~p_events ~f`: Contract F of a run's log equals Contract P's actions projected to order; `run_and_check` |
| `Spi_pins` | A.2.2-conforming mode-0 pin sequences (`frame_wave`, `bits_of`) and a checker of the A.2.2 environment assumption (`check`) |
| `Drive` | test/consistency driver: items (frames, idle, raw pins, reset) to pads, steps `Chip`, samples MISO like a host, builds the write log (`log_of`) |
| `Proto` | command decode, header lengths, argument legality (shared by P and F) |
| `Crc` | CRC-16/IBM-3740 (A.10.2) |

## Contract P (cycle level)

Time base (isa §1.8, §3.1.1): cycle c is the interval from edge c to edge c+1; a register written in c holds
the new value from c+1. `step t inputs(c)` returns `outputs(c)` and moves the model's registers across the
edge ending c.

**Inputs of cycle c** (`Types.inputs`):

| Field | Meaning |
|---|---|
| `rst_sync` | synchronized reset asserted in c (see reset below) |
| `pad_sck`, `pad_cs_n`, `pad_mosi` | pad levels during c; synchronizer stage 1 captures them at edge c+1. The model owns both synchronizer stages and the edge-detect previous values (reset values: SCK 0, CS_n 1, MOSI 0) |
| `status.busy` | scrub active (S.BUSY; sampled in the CS_n fall detection cycle) |
| `status.halted.(n)`, `status.ran.(n)` | run state HALTED, RAN flag, cores 0-2 |
| `status.tx_cnt.(n)`, `status.rx_cnt.(n)`, `status.rx_head.(n)` | registered FIFO counts, RX head (show-ahead) |
| `status.attn`, `status.op_rej`, `status.ill.(n)` | status-byte sources |
| `status.rmap ra` | 16-bit read-map value the boundary presents in c, A.9 layout; called only for RA 0x00-0x0A, 0x10-0x1A, 0x20-0x2A, 0x30-0x36 |
| `status.rec_state`, `rec_ovf`, `chain_empty`, `rec_wcnt` | recorder status (REC_STAT.STATE 0-3, OVF, CHAIN_EMPTY; REC_WCNT) |
| `status.rec_mem a` | record-SRAM word; called only for a < rec_wcnt |

All status values are the boundary's port values of cycle c, before the edge; an OP issued in c changes them
from c+1 (§3.12.1). `Types.idle_status` is a neutral default.

**Outputs of cycle c** (`Types.outputs`), all compared every cycle:

| Field | Meaning |
|---|---|
| `op` | `None` or `{typ; addr; data}` issued in c (A.8 codes) |
| `local` | `None` or `Arm`, `Mark tag`, `Recclose`, `Reccfg (r0, r1)`, `Hifclr m`, taking effect at the end of c |
| `miso` | MISO level in c |
| `hif_err`, `hif_crc`, `rec_cfg0`, `rec_cfg1` | register values in c |

**Timing (derived from §3.10 and §10.8.1):** a pad edge first present in pad cycle e is detected in cycle
d = e+2 (the synchronized value changes in e+2 and is compared with the previous value). A MISO bit launched
in a detection cycle d is on the pin from d+1 (one register, RD-59). Hence, with pad times:

- first MISO bit (S[7]) on the pin from CS_n fall + 3; next bit from each rising SCK edge + 3;
- MISO 0 from CS_n rise + 3 (H1: frame state idle in the cycle after CS_n_s = 1; questions Q2);
- MOSI is sampled as MOSI_s in the SCK-edge detection cycle (Q3);
- **action points** (A.8 L10545-10547): WPROG, WCFG and XFER push in the detection cycle of a word's last
  bit; CTRL, WEVT, WREG at the detection cycle of the header's last bit; ARM and RECCLOSE at byte 0's last
  bit; HIFCLR at M's last bit; MARK at TL's last bit; RECCFG at R1L's last bit; XFER pop 4 cycles after the
  detection cycle that launched the RX word's first bit (committed, issued even if CS_n rises meanwhile);
- refusal conditions in the cycle byte 0 completes (BUSY from the CS_n fall; MARK's state again at its
  action point); HIF_ERR bits set when the header completes (only for a legal header); all register writes
  visible from the next cycle (RD-56 for HIF_CRC);
- status byte S captured in the CS_n fall detection cycle; XFER CNT snapshot when byte 0 completes; READ,
  RDBOOT and XFER words taken into a holding register in the launch cycle of their first bit (Q7).

**Reset:** in a cycle with `rst_sync = 1` the outputs are the reset outputs (no OP, no local action, MISO 0,
HIF_ERR 0, HIF_CRC 0xFFFF, REC_CFG0 0x0F14, REC_CFG1 0) and the next state is the reset state (asynchronous
reset plus synchronous clear; Q1). Every host_if register is in this reset domain (RD-73), including the
synchronizers, the O7 registers and a committed pop.

**O7 self-test** (§9.14 option C): ST(c) = CS_n_s(c) and SCK_s(c); MISO(c+1) = ID[31 - IDX(c)] while ST(c),
IDX reset to 0 on the first ST cycle and advanced on synchronized MOSI rises (Q4 for the first ST cycle).

**Non-conforming pins** (A.2.2 violated): the model stays total but is not normative there (Q6); a second
host action in one cycle is not output and is reported as a `Dropped` event.

**Annotations** (`Chip.events`, not compared): `Frame_start`, `Byte_done`, `Action` (with frame index since
reset and MOSI byte position), `Refused` (header completion; `at_ap` for MARK), `Illegal`, `Frame_end`,
`Dropped`.

## Contract F (frame level, order only)

Input: one `frame_log` per frame since the last chip reset, in order: `mosi` = complete MOSI bytes,
`miso` = the logged MISO bytes 0 and 1 (as many as were clocked), `partial_bits` = bits of an incomplete
final byte (discarded, RD-57). Output: entries `{frame; pos; action; basis}` in issue order, plus warnings
for logs inconsistent with the protocol.

Decisions use only logged bytes: S (BUSY, RECSTOP), MISO byte 1 (ACK = NOT C accepted, 0x00 refused; XFER
CNT, RD-54) and the MOSI bytes (legality, data). Illegal, BUSY and refused frames yield nothing. XFER: a push
for each MOSI word j < eff_tx whose last bit was clocked, a pop for each word j < eff_rx whose preceding byte
was clocked completely; `pos` of a pop is that preceding byte (1 + 2j), and a push precedes a pop at the same
position. `basis`: `Logged`; `Unconfirmed` for a MARK accepted at byte 0 (its action-point refusal is
invisible in the log); `Unknown` for ARM/RECCLOSE whose MISO byte 1 was not clocked and whose S does not
decide (Q8).

`Consistency.check` walks P's actions (cycle order) and F's entries together; `Unconfirmed`/`Unknown`
entries may instead match a P refusal at the same (frame, pos). Red on any mismatch, any F warning or any P
`Dropped` event.

## Build constants (`Types.build`)

`fifo_depth` (8; 6 at area-ladder step 4), `pcw` (8: PROG_DEPTH 256; 7: 128), `shd_present` (0b001),
`init_rtl`, `follow_rtl`, `design_id` (32 bits), `rec_depth_log2` (9). PARAM and PARAM2 (A.9) and ID_H/ID_L
are computed from them (Q5); FIFO_DEPTH sets tx_free; PCW sets the WPROG PC legality and address wrap.
`Types.default_build` uses a placeholder design ID 0xC0DE5A01.

## Readings followed (register at 95019e5)

| RD | Applied as |
|---|---|
| RD-50 | MISO = frame MISO register (frame state, cleared by H1) combined with the O7 bit register (Q2) |
| RD-51 | REC_CFG0/1 are host_if registers, written only by RECCFG (outputs `rec_cfg0/1`) |
| RD-52 | MARK refused at its action point after ACK 0xF8: MISO keeps 0x5A, MARK_REF set, no action |
| RD-53 | RECCFG illegal byte: R0[15:12] at byte 1, TRACE_W = 3 at byte 2, R1[15:9] at byte 3, pair indices at byte 4 |
| RD-54 | CNT = 0x00 is not taken as a refusal; Contract F uses S.BUSY and CNT |
| RD-55 | RDBOOT address computed without wrap; words at or beyond REC_WCNT read 0x0000 |
| RD-56 | HIF_CRC updated in the action cycle, visible from the next |
| RD-57 | Contract F discards an incomplete final MOSI byte |
| RD-58 | bytes after the defined response of 1-byte-header commands: 0x5A accepted, 0x00 refused |
| RD-59 | one register between the synchronizer and the MISO pin |
| RD-60 | structural (OP port cut); nothing to model |
| RD-61 | CTRL SUB with bits [7:4] != 0 is illegal |
| RD-62 | XFER word counter does not wrap; WPROG, WCFG, READ addresses wrap mod PROG_DEPTH, 64, 256 |
| RD-63 | this library is the chip-side reference model (W4-W5) |
| RD-72 | status inputs are the boundary's read-only export ports |
| RD-73 | all host_if registers reset with rst_sync (R+C) |

## Tests

`test/test_hif_ref.ml`: 107 tests (103 on the model, 4 on the pin helper; the three "S82" tests added by W7-R2M,
record `docs/plans/w7-r2m/bm-runs.txt`), written from the A.5/A.6 byte
layouts, A.2/A.3/A.8 timing rules, A.4, A.7, A.10, §9.14 and the A.14 worked frames before the
implementation, and run red against stubs first. One PASS/FAIL line per test, GROUP and SUMMARY lines, exit 1
on any failure. Run log: `docs/plans/w4-i/bm-runs.txt` (raw outputs under `docs/plans/w4-i/raw/`); mutant
evidence: `docs/plans/w4-i/make_variants.py`, `run_variants.sh`.

Build and run only on the build machine (image `protoemu-hdl:w1-locked`), staging the root `dune-project`
and `tools/hif-ref/`:

```
env/remote/bm-run.sh --src <staged tree> --name <name> -- \
  'dune build ./tools/hif-ref/test/test_hif_ref.exe && ./_build/default/tools/hif-ref/test/test_hif_ref.exe'
```

The verdict is the SUMMARY line.

## Not provided here

The differential harness against the RTL (written by someone else), the RTL mutants of brief §2.7, a host
driver (A.13.3 two-host test, W7-W8), and the HIF bin judge wiring.

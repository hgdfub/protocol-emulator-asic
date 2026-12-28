# W9-U: the USB family of the RTL G-C bench (role 乙)

Dispatch: `docs/plans/w9/u/DISPATCH.md`. Status, verdicts and runs:
`docs/plans/w9/u/STATUS.txt`, `docs/plans/w9/u/bm-runs.txt`, raw outputs `docs/plans/w9/u/raw/`.

The USB device hard gate (design v1:274, turnaround bound 7.44 bits v1:477) on the RTL of the final pin 4d5de8f5
(tt/src/protoemu_chip.v sha256 6853e64e…3180). Simulated view: the P view of that pin,
`docs/plans/w7-a3/P/protoemu_chip.v` (sha256 e3aa0895…06bf, design ID 0x443C9DAA), the same view as the G-C runs
on the final pin (docs/plans/w7-gcal/bm-runs.txt); it differs from tt/src only in the design-ID constant.

It sits next to the W7-A2 G-C bench (`docs/plans/w7-a2/gc/`, UART/SPI/I2C) and reuses it unchanged: the cocotb
host and time origin (`gcrtl.Run`, `gcrtl.Origin`), `test/host/tb_host.v`, the adapter (`test/host/adapter.py`) and
the gate (`gcsum.py`). The W3 USB matrix code (`test/usb_model/`, `test/judges/usb_*.py`) is used unchanged.

| file | what |
|---|---|
| `usbplan.py` | pure: run names, the 90 W3 rows, the W3 script read back into host_if actions and D+/D- events, the shift, the device-NCO codes of the v1:214 edge, the U-09 ACK placement, the state export, the verdict rule |
| `usb_prep.py` | per run (in the image): firmware assembled as W3 (`run_matrix.assemble`, optional `mutants_fw` edit), W3 script (`cases.script`), optional NCO override or host ACK -> `plan.json` |
| `usb_tests.py` | cocotb module on tb_host: load and START through host_if, the W3 host OPs as XFER/WEVT frames, the stimulus on uio[0] (D+) and uio[1] (D-) at the shifted ns, reads after the run -> `result.json`, `pins.vcd` |
| `usb_judge.py` | the dump -> W3 pad view (adapter), state export from the host reads, shifted metadata -> `run_matrix.judge_run` unchanged -> `verdict.json`, one `GC run=` line |
| `run-usb.sh`, `bm-usb.sh`, `Makefile` | in-image runner (parallel workers, U-09 two-pass), launcher (prio 2, explicit commit, `--memory` from a measured peak), cocotb build |
| `bm-w3cal.sh` | one-off launcher (W9-Q8 (a) rework): the W3 channel-2 calibration of `test/judges/usb_line.py` (unit, batch 1, 2b, batch 2 USB 11/12) in the image |
| `lists/usb.txt`, `lists/cal.txt`, `lists/smoke.txt` | the 90 matrix rows; 74 calibration rows; the bring-up smoke |
| `rejudge.py`, `bm-rejudge.sh`, `lists/ud-rejudge.txt` | judge kept directories again (copies; pins.vcd, .gz or .xz, or the kept pins a W9-UD case.json names), locally or in the image, optionally with an older commit's judge; the W9-UD list (9 findings, 42 originals) |
| `hostread.py`, `lists/ud-r3-hr.txt` | (W9-U-HR, owner ruling W9-Q16 (a)) column `hr`, default-deny: A.9 layouts of every read with EXPECT/OPEN fields and isa cites, the read-set walk of result.json, the BUSY/LISTEN premises from the pin dump; the 11 W9-UD round-3 cases it answers |
| `rejudge-gate.sh`, `lists/ud-r2-rework3.txt` | (rework 3) the kept runs of a G-C run judged again (`rejudge.py --rows`: each row with its own `--want`, compared with the kept verdict), then the G-C gate of `run-usb.sh` on the new verdicts (`bm-rejudge.sh --gate`); the two W9-UD round-2 inputs of rework 3 |
| `tests/test_usbplan.py` | offline tests (stubs in `tests/stubs` for the red run) |

## Carrier (what differs from the model run)

- Time base: judge time 0 = edge 0 of the RTL run. The model's START and the host OPs after it (TX FIFO pushes,
  WEVT) are host_if frames on the RTL, so they end later. Every model time of the stimulus moves by
  d = max(RTL START − model START, RTL end of the last host OP − model cycle of the last OP) + 8 whole cycles
  (`usbplan.shift_cycles`): at least the model's distance to START and to the last host OP, same clock phase.
  The host packets' times in the W3 metadata move by d·clk ns.
- Pads: tb_host pad_mode 0, push-pull; the host side drives uio[1:0] (D-, D+) from time 0 (idle J); the chip sees
  `oe ? out : ext`; the judge view takes the chip's drive where uio_oe = 1, else the bench level (V-13).
- State export: the model's final state becomes host_if reads after the run: READ EVT (0x30), PC (0x01), FLAGS
  (0x09: ILL, UNDERRUN, OVERRUN) and XFER pops of the RX FIFO (the words a host POP returns, in order).
- U-09 second run: run 1's device-DATA EOP and shift are read from its verdict; the host ACK goes 4 host bits after
  that EOP (run_matrix.main); run 2 must get the same shift (else the run fails), and column `ackp` checks the
  placement.
- Hygiene columns added: `rc` (host complete, adapter, harness), `rej` (OP_REJ, HIF_ERR).
- Column `hr` (rework 2, 2026-12-17, after W9-UD findings F1-F3: W3 compared host reads only in U-03): in every
  case the host reads after the run (EVT, FLAGS ILL/UNDERRUN/OVERRUN, the popped RX FIFO words in order) must equal
  `usbplan.expected_host_reads`, written from isa §6.13, §6.14, §2.9 with line citations, not from a run. PC, the
  other FLAGS bits and the TX FIFO are not compared (open in the spec for these flows, or not read).
  Rework 3 (2026-12-17, W9-UD round 2 F4): `hr` also requires CHIP_STAT[3] ATTN = 0 (isa A.9 L10724) in every case:
  ATTN has no source other than the divergence latch (§2.19 L1528, §8.9.5 L7548, §6.14.4 L5850 "ATTN stays
  divergence-only") and a USB run (DRIVE, firmware without ASSERT/FAIL, ILL = 0) latches nothing
  (`usbplan.attn_findings`). CHIP_STAT[0] OP_REJ stays in `rej`.
  W9-U-HR (2026-12-17, owner ruling W9-Q16 (a), design docs/plans/w9/u/DESIGN-REVIEW-20261217.md §2): `hr` is
  default-deny (`hostread.py`). EVT, PC, FLAGS, CHIP_STAT and HIF_ERR are compared as whole 16-bit words against
  layouts transcribed from isa A.9 / A.10.1 (every bit EXPECT with a value or OPEN, each with a quoted isa line;
  unused bits EXPECT 0, L10700); OPEN only FLAGS [0] TOUT, [1] BITC, [5]-[8] packet flags and PC[7:0]. The popped
  RX FIFO words and the XFER pop frames' rx_avail are compared too. Every key of result.json is a read, used, or on a
  reasoned ignore list (unknown or missing: FAIL); the derived finish.ill/overrun/op_rej/drained never decide
  (`rej` reads the raw CHIP_STAT and HIF_ERR). Premises from the pin dump (one rst_n release and the reads after the
  scrub, for BUSY = 0; ui_in[4] = 0 all run, for LISTEN = 0) are checked; a failed premise is an `rc` FAIL.
  Not in result.json, so not judged: the status byte S of each frame, the pop frames' tx_free nibble.
  Why the OPEN bits stay OPEN (owner W9-Q18 (a), 2026-12-17): the spec does not leave them open, it defines them by
  the firmware path (§2.9.2 L1011-1019; PC: state table L628); the host protocol does not use them (§6.14.4 L5848);
  the lockstep S11 pk-u compares them in every cycle against the independent reference model
  (tools/lockstep/src/names.ml:9; docs/plans/w7-s11/raw/l3-20261216035536.txt:41, 0 mismatches on 4d5de8f5). Each
  OPEN field cites its isa definition line and these two files as non-spec references (path, line, quoted phrase);
  `layout_problems` and the offline tests require each reference to be an existing file line holding the phrase.
- Known limits:
  - A fault only in the host read path of the OPEN bits (FLAGS TOUT, BITC, CRC_OK, STUFF_ERR, PKT_EOP, BARE_EOP
    and PC[7:0] as the A.9 read multiplexer returns them) is caught neither by this judge (OPEN) nor by S11, which
    reads the registers inside the RTL and not through host_if.
  - From W9-UD round 4 (docs/plans/w9/ud/raw/judge5-w9ud-r4judge-20261217T113519Z/, 0 findings in scope; blind
    rounds stopped), one line each (what; why not defended; what guards it):
  - An error text in result.json of a run marked complete passes; no normal flow writes one (both kept error texts
    have complete = false); the harness sets complete = true only after the host body returns and writes the error
    only when it raises (usb_tests.py:104-116).
  - ui_in[4] high only while rst_n is low, or a glitch between two clock edges, reds `rc` although LISTEN cannot be
    active; conservative (a false red, never a false pass); the premise check reads every pin change of the run.
  - A missing or renamed evt, flags or pc read reds through `rc` "harness: KeyError" instead of the `hr` "read …
    missing" message; only the message form differs, the verdict is right; the read-set walk and `rc`.
  - result.json params (host delay inputs) are not compared; they act only through the pins, and the pins are
    judged (sig, stim, the W3 judges).
- Scope: the chip-wide pin rules P3, P7 and P8 (other pads copying D+, driving before reset release, pad
  equations) are formal Gate E's (docs/plans/w7-f8/gate_e.py:49-58), not this judge's; it sees uio[1:0] only.
- Every kept run directory holds `pins.vcd.gz`; `usb_judge.py --dir` reads it when `pins.vcd` is absent, so a kept
  run can be judged again after a judge change (`rejudge.py`, `bm-rejudge.sh`).

## Calibration rows (fixed before any RTL run; `lists/cal.txt`)

| what | rows | wanted |
|---|---|---|
| v1:214 USB rate edge: device NCO for 1.5 Mbit/s × (1 ± 1.6 %) | U-01, host rate 0, both clocks | red with tx |
| just inside: × (1 ± 1.4 %) | same | green (every judge) |
| firmware mutants M1–M5 of `test/usb_model/mutants_fw.py` | every run of their target cases (2 clocks × 3 rates; M4 also the second U-09 run) | red with the judge the W3 matrix names: U-03/U-04 sig, U-05…U-09 nr, U-10 ka |
| skip = 0 (v1:277) | one planted skip in the gate | gate red, skip=1 |

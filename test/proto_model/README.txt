test/proto_model - stimulus and replay tools for the WP8b protocol runs on the reference model (W3 WP8b step B4)
=================================================================================================================

Plan: docs/plans/2026-11-15-w3-wp8b-subplan.md, row B4 (①-④), section 7 Q1 (fixed-point replay), 4.1 N9.
Interface: the judge views and cfg files follow the input contract C1-C3 of docs/plans/w3-cal-ch2/BRIEF-CH2.txt and
C6-C11 of docs/plans/w3-cal-ch2/BRIEF-CH2-WP8B-A.txt with the rulings of docs/plans/w3-cal-ch2/wp8b-a-rulings.txt.
Receipts: docs/plans/w3-wp8b-tdd/b4-*.txt and README-B4.txt there. Ledger class of everything here: author-check
(the peers are author-written; the third-party parts are cocotbext-uart, cocotbext-i2c and sigrok, called as is).

Modules (standard library + test/judges/vcd1.py; cocotb only inside the image)
  pm.py          tools/modelrun scripts (parse, build, add a peer's pad events), runs (CLI with --export and
                 --pop-log), the chip's outputs as canonical bytes, the chip's drive per uio pad
  fp.py          ② fixed-point replay: pass k's stimulus = the peer's reaction to pass k-1's chip outputs; stops
                 when two consecutive passes give byte-identical chip outputs; K = 64; a replay that does not
                 converge, or a failed model run, is a FAILURE (FPResult.converged False), never a pass; every
                 result records the passes and the wall clock (N9 (b))
  peers.py       ② I2cSlavePeer (chip = I2C master: ACK/NACK, read data, stretching with its setup bound) and
                 SpiMisoPeer (chip = SPI master: MISO in the window of isa:9356-9364, complement outside)
  i2cmaster.py   ② Table10MasterPeer: Table10I2cMaster (probe/judges/i2c-defect) in iverilog against a replay of
                 the chip's pull-downs (chip = I2C slave); runs i2c_master_cocotb.py through cocotb_job.py
  uartstim.py    ① UART receive stimulus: good frames from cocotbext-uart (uart_cocotb.py, one UartSource per
                 format, parity as an extra data bit, baud = 1e9/(T + 0.5)), author-written error frames (parity
                 error, frame error, break, short low), the VCD/line -> tools/modelrun pad-line converter, and the
                 C7 "frames" list re-derived from the line itself
  hostops.py     ③ host OP schedule of back-to-back XFER frames (isa A.6.8, A.3.3, 10.7.1, 10.8.1: D = 8, c = 2,
                 G = 12, n = 8, t_CSS = 8), with host_if's count snapshot; ModelCounter takes the counts from model
                 runs (frames are decided in order: no iteration)
  views.py       judge views (C6), cfg builders and the contract check (C3, C7-C11), and ④ the check-6 events
                 from a script's OPs and pad events (isa 10.10; pad names as test/judges/pads.py)
  n9.py          N9: (a) the UART stimulus decoded by sigrok as sent (error-frame annotations of isa:6748-6754),
                 (c) the peer rules (peer-i2c, peer-spi; rulings PI-1, PS-1, PS-2), (d) the view's outer side is
                 the test-bench stimulus, not V; (b) is fp.py
  cocotb_job.py  runs a cocotb module of this directory on probe/judges/i2c-defect/i2c_bus.v (a Makefile is
                 written into a scratch work directory)
Tests
  tests/test_pure.py     the pure-Python parts, on any host (python3): PASS/FAIL lines, SUMMARY, exit 1 on failure
                         PM_IMPL=test/proto_model/tests/stubs python3 tests/test_pure.py   (the red run)
  tests/stubs/           red stubs of fp, hostops, n9, peers, uartstim, views (same API, no behaviour)
  tests/mutants_pure.py  one-point mutants of the six modules; each must make test_pure.py fail
  tests/test_image.py    the image parts (protoemu-judge:w3): stage dune-project model/dune-project model/src
                         tools/modelrun tools/asm hw/isa test/judges test/proto_model test/vendor/cocotbext-i2c
                         probe/judges/i2c-defect; dune build tools/modelrun/modelrun_cli.exe tools/asm/pasm.exe;
                         python3 test/proto_model/tests/test_image.py --work DIR
                         The chip programs there are small test programs, not the WP8b firmware (B7-B9).

Not covered / known limits
  - host_if is outside the model: hostops places OPs by the formulas of A.6.8; no frame layer, no MISO word values,
    no t_io (sub-plan risk 3)
  - the fixed point is reached by repetition; it is the closed-loop solution only because the peers are causal
    (a reaction at t depends on chip outputs before t); fp.py cannot check causality, the peers are written so
  - the I2C slave peer models no clock-synchronization or arbitration (single master), no 10-bit addresses, no
    general call; a peer SDA change is always hd_ns after an SCL fall
  - Table10I2cMaster's own verdicts are recorded only (EX1 F6 not done); its read bytes are not judged here
  - N9 (c) and the peers are calibrated by channel 2's peer-i2c and peer-spi cases only in B6

Step B7 (fw/uart on the model: matrix rows W-01..W-08; receipts docs/plans/w3-wp8b-tdd/uart-*.txt)
  ca.py          covering arrays of W-01/W-04 (20 rows) and W-06 (9 rows) by formula, with the pairwise self-check
                 and a negative control (every one-row deletion uncovers a pair); the sub-plan's B0 names this file
  uartcases.py   the 104 UART runs (W-01 20, W-02 11, W-02c 8, W-03 12, W-04 20, W-05 8, W-06 9, W-07 4, W-08 12),
                 the host configuration of fw/uart (firmware .config records, then the documented per-format
                 values; NCO table), the transmit host (prefill, odd tail with the Y[2] switch on an empty TX FIFO,
                 link-timed pushes) and the receive stimulus (cocotbext-uart or author frames) with its pops
  run_matrix.py  one command: runs a case list on given TX / RX firmware and prints per run and judge PASS/FAIL
                 plus run hygiene (modelrun exit 0, ILL = 0, no OP_REJ, no model warning, no od push-pull note);
                 --expect-all-red for the red stubs; --mut for configuration mutants
  mutants_uart.py the "应红" mutants of section 3, each on its target runs only
  fw_stubs/      red stubs (a transmitter that never transmits, a receiver that never receives)
  run_bm.sh      in-container entry: steps ca, unit, red, matrix, mutants, count
  tests/test_hygiene.py, tests/mutants_hygiene.py  run hygiene (ruling Q7): any model note fails except exactly the
                 two isa 5.10.6 per-use reports ("every INBC", "a JMP in a timeout slot"), whose counts each run reports

Step B8 (fw/spi on the model: matrix rows W-09, W-10; receipts docs/plans/w3-wp8b-tdd/spi-*.txt)
  spicases.py    the 40 SPI runs (W-09 32: modes 0-3 x MSB/LSB x 8/16 bits x 2 clocks at P = 4; W-10 8: ca.w10_rows,
                 P = 4.5/8, words pushed apart), the host configuration of fw/spi, the bench (CS_n pull-up, SCK at
                 CPOL, MOSI pull-down) and the host pushes
  run_spi.py     one command: every run is a fixed-point replay of the MISO peer (peers.SpiMisoPeer, complement of the
                 MOSI words); judges sigrok spi + check 9 (MOSI and MISO payload), N4, N5, N9 (b)(c)(d), RX words,
                 checks 1 and 6, run hygiene as run_matrix.py
  mutants_spi.py the "应红" mutants of W-09 and W-10, each on its target runs only
  fw_stubs/spi_master_stub.s  red stub (CS high, never transfers)

Step B9 (fw/i2c on the model: matrix rows W-11..W-21 and the Q10 case; receipts docs/plans/w3-wp8b-tdd/i2c-*.txt)
  i2ccases.py    the 52 I2C runs (master W-11..W-16 + Q10 with peers.I2cSlavePeer; slave W-17..W-21 with
                 i2cmaster.Table10MasterPeer), the host configuration of fw/i2c (master NCO from tLOW/tHIGH, k_T 5 and
                 the 30 ms TR; slave TR = D, Y = own address), command words and expected words / sequences
  run_i2c.py     one command: fixed-point replay per run (reactive hosts W-14, W-19 re-planned until settled);
                 judges check 8 per role, check 5, check 6, sigrok i2c mapped to contract C9 + N6, N7 (W-16), RX
                 words, the peer's received bytes, N9 b/c/d, W-20's silence, hygiene; reports the master SCL period
  mutants_i2c.py the "应红" mutants of W-11..W-21, each on its target runs only
  fw_stubs/i2c_master_stub.s, i2c_slave_stub.s  red stubs

Ruling Q14 (B11 closure: new rows W-03b, W-06b, W-13b, W-14c and check N12; receipts docs/plans/w3-wp8b-tdd/q14-*.txt
and README-Q14.txt, docs/plans/w3-judges-tdd/n12-*.txt and README-N12.txt)
  uartcases.py   + W-03b (4 runs: transmit 8N1 at 3M / 115200 in three bursts, the line idle >= 4 bits twice) and
                 W-06b (6 runs: receive 8N1 at 9600 / 115200 / 3M, a 0.3-bit glitch then a good frame per segment):
                 114 UART runs
  uartstim.py    + kind glitch; c7_frames skips a false start (the line high at the start bit's centre)
  run_matrix.py  + column pre (W-03b's idle gaps on the line); n9a records sigrok's rows of a glitch, not judged
  n9.py          + split_glitch_rows
  spicases.py    + requests (contract C12 from the pushed header words); run_spi.py + column n12 (check N12 on
                 cfg.spi.transfers, views.spi_transfers)
  i2ccases.py    + W-13b (read 2, Sr, write 1) and W-14c (the STOP byte NACKed, resync, good write), Fm and Sm at
                 both clocks: 62 I2C runs (54 before)
  mutants_*.py   + W03b-idleanc, W06b-nofalse, W10-keep (W-09 and W-10, judge n12), W13b-rdstop, W14c-stopnack
  run_bm.sh      + steps pure, judges, uartmutant

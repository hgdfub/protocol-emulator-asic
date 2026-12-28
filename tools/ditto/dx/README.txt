tools/ditto/dx - the what-if replay: "record once, decode many" (W11-DITTO B1)
==============================================================================

Specification: docs/specs/tape.md 13.5 ("Record once, decode many", the divergence horizon), 2.1 (the replay
boundary: state(t+1) = f(state, M, OP)), 2.5 (host operations), 6.2-6.3 (Q and the MISR). Design v1 line 117.
Plan and answers: docs/plans/w11/ditto/PLAN.md section 3, MAIN-ANSWERS.md.

What it does
  A recorded STREAM tape holds M (the chip's inputs as its own synchronizers resolved them) and OP (the host's
  operations), cycle by cycle. The tool replays the tape on the Cyclesim of the chip's Hardcaml boundary twice, side
  by side: once as recorded (every checkpoint of the tape must match, else the tape is refused), once with the same
  inputs and other host operations: another setting, another program, another pop schedule. It reports the words
  that run delivers to the host, writes its per-cycle trace, and names the divergence horizon: the first cycle in
  which that run drives the pads differently from the recorded run. Up to there the recorded inputs are what the
  peer did; after it they are not, and results are marked "after-horizon".

Files
  whatif.ml          the two replays in step (library ditto_dx); uses tools/ditto/rtl/rreplay.ml unchanged
  ditto_dx_cli.ml    ditto_dx_cli.exe whatif | id (usage and the result line at its top)
  predict_tape.py    trace of a what-if run -> the tape the chip would record, through tools/ditto/encode.py (the
                     encoder of the R1 cross-check X1); compares it word for word with a recorded tape
  movepin.py         a copy of a tape with one input edge recorded in another cycle (for red checks)
  test/test_dxpy.py  offline tests of the two Python files (no simulator)
  test/test_dx.py    tests of the tool through its command line on archival recordings of the frozen RTL; every
                     expected value comes from a chip run (delivered words, the tape of a later run, the pads of a
                     transmit run) or from the independent decoder test/rec/tapedec.py

Build and test (HDL image; on the build machine through docs/plans/w11/ditto/d3/d3-bm.sh)
  python3 tools/design-id/set_design_id.py hw        in a staged copy only: writes the design ID the tapes carry
  dune build ./tools/ditto/dx/ditto_dx_cli.exe
  python3 tools/ditto/dx/test/test_dxpy.py && python3 tools/ditto/dx/test/test_dx.py
  Demonstration: bash docs/plans/w11/ditto/d3/run-d3.sh (it makes the staged copy itself).

Limits
  - STREAM tapes closed by RECCLOSE without OVERFLOW; one tape per file; the design ID must be registered and be the
    ID compiled into the tool.
  - Exact for the schedule of host operations it is given. --set-op keeps the recorded schedule; --ops-from takes
    the schedule of another recorded run; --pops fast replaces the recorded pops by an infinitely fast host, which
    no chip run has, so no tape is predicted for it.
  - A what-if run that drives a pad differently is only claimed up to its horizon.
  - The checkpoints cover the driven pads and the three program counters (tape 6.2), not the data path: a tape with
    an input edge off by one cycle can pass all its checkpoints and still deliver other words (test_dx.py
    test_moved_edge_is_not_the_chips_record).

W11-DITTO B4/B7 additions (2026-12-22)
  --ops-script FILE    the host operations of a session that was never recorded: lines 'op CYCLE TYPE ADDR DATA'
                       and 'xpop CYCLE CORE J SNAP' (a pop of core CORE in cycle CYCLE iff J < the RX FIFO count
                       of that core in cycle SNAP: an XFER frame pops min(n_rx, rx_avail) words, rx_avail taken
                       in the cycle byte 0 completes, isa A.6.8). test_dx.py checks the rule on both archival
                       recordings: the script of their own frames gives their own tapes.
  --hold-m BIT:LEVEL   one input strapped at a level from before the reset release (M shows it from cycle 2).
  WHATIF LATCH lines   the divergence latch (isa 8.9.2) of both runs after the last cycle, and the first cycle in
                       which ATTN reads 1; read from the registers chip_latch_* and chip_divcnt of the simulator.
  Limits: the script's operations are applied as given; whether the chip's host interface would accept each frame
  (BUSY, a full TX FIFO) is not modelled: a confirming run shows it. The words a READ frame returns are not predicted.

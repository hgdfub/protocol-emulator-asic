tools/modelrun - run the reference model from a script, write a pad-level 1-bit VCD (W3-U step U1)
=======================================================================================================

Plan: docs/plans/2026-11-14-w3u-subplan.md, row U1. Receipts (red, green, mutants): docs/plans/w3-modelrun-tdd/.
Step B3 of W3 WP8b (docs/plans/2026-11-15-w3-wp8b-subplan.md, row B3) adds the open-drain loop (directive od) and
the POP log (--pop-log); its receipts are docs/plans/w3-modelrun-tdd/b3-*.txt and README-B3.txt there.

Files
  modelrun.ml        the library; the comment at its top is the normative description of the script format,
                     the time convention and the VCD contents (summarised below)
  modelrun_cli.ml    modelrun_cli SCRIPT OUT.vcd [--export STATE.txt] [--pop-log POPS.txt]  (options in any order)
  model/dune         compiles model/src/*.ml again, as library modelrun_model (copy_files at build time). model/
                     is its own dune project and its library protoemu_model is private to it, so this project
                     cannot name it. Nothing of model/ is edited or kept here.
  test/              test_modelrun.ml (37 checks, one PASS/FAIL line each, exit 1 on any failure), fixtures/
  test_b3/test_b3.py the B3 tests (Python; they call the CLI, tools/asm pasm and, with --rs1sim, tools/rs1 rs1sim)

Build and test (no OCaml on the host; on the build machine through env/remote/bm-run.sh)
  stage:   git archive HEAD dune-project model/dune-project model/src tools/modelrun test/judges/vcd1.py | tar -x -C <dir>
  command: dune build @tools/modelrun/runtest
  run:     ./_build/default/tools/modelrun/modelrun_cli.exe SCRIPT OUT.vcd [--export STATE.txt] [--pop-log POPS.txt]
  The tests call the CLI and python3 (test/judges/vcd1.py); the HDL image has both.
  B3 tests: stage also tools/asm hw/isa tools/rs1 (for the cross-check), then
           dune build tools/modelrun/modelrun_cli.exe tools/asm/pasm.exe tools/rs1/rs1sim.exe
           python3 tools/modelrun/test_b3/test_b3.py --build _build/default --rs1sim

Script (one directive per line, '#' comments, numbers decimal or 0x)
  period 20|25                  clock period in ns (50 MHz default, 40 MHz)
  run N                         required: simulate cycles 0 .. N-1; the VCD ends at N*period
  load C CORE FILE [PC0]        one WPROG per word of FILE (16-bit hex per line, tools/asm .hex format) to
                                pc PC0.. in cycles C..; FILE relative to the script's directory
  op C <OP> ...                 one host OP in cycle C: wprog CORE PC WORD | wcfg UNIT ADDR DATA |
                                wreg UNIT IDX DATA | start|stop|step|reset|mode_drive|mode_shadow CORE |
                                clear_latch | push CORE WORD | pop CORE | wevt SET CLR | raw TYPE ADDR DATA
                                (UNIT 3 = chip; OP encodings as model/test/h.ml)
  pad T NAME 0|1                pad NAME (ui_in_0..4, uio_in_0..7: the 13 inputs of isa 1.5) takes the level at
                                T ns, 0 <= T < N*period
  od NAME [NAME ...]            (B3) the named uio pads (uio_in_0..7 only) are open-drain lines: their pad events
                                are the EXTERNAL level (device and pull-up; 1 = released) and the model sees the
                                wired-AND with the chip's own pull-down (below). Several od lines add up; a pad
                                named twice, an input-only pad (ui_in_*) or no name is a script error
  Cycles are values of the cycle counter. Every run starts with the chip reset (one rst_sync cycle, cycle -1)
  and the scrub (cycles 0-255); OPs are allowed from cycle 256, at most one per cycle. A rejected OP (OP_REJ)
  and every model warning become notes on stderr. Script errors name the line; nothing is written.

Time convention
  edge c is at c*period ns; cycle c runs from edge c to edge c+1; edge 0 starts cycle 0 (cycle counter 0). The
  first synchronizer stage samples, at edge e, the pad level just before e*period (an event exactly at an edge
  is sampled at the next one). V(c) = the sample of edge c-1 (isa 1.5 P3). A pad change inside cycle e
  (e*period <= T < (e+1)*period) is V from cycle e+2: exactly 2 cycles after an edge-aligned change, and 1
  cycle after the edge that captures it. A pad event at time 0 is also the level before the run.

Open-drain loop (od pads only; definition and time convention of tools/rs1/rs1sim.ml lines 13-21)
  pull(k) = uio_oe AND NOT uio_out of the pad in cycle k (an open-drain vpin pulling, or a push-pull 0).
  V(c) = (external level just before edge c-1) AND NOT pull(c-2) for c >= 2; V(0) = V(1) = the level at time 0.
  So the chip's pull-down on the pad from edge k is seen as 0 from cycle k+2, whatever the script says; the
  external level reaches V as for any pad. This equals vcd1.judge_view's open-drain line sampled just before
  edge c-1. Pads not named by od stay open loop. A push-pull 1 (uio_oe = uio_out = 1) on an od pad is a
  wired-AND contention: it does not pull low (V = the external level; rs1sim would take 1) and a note names
  the first cycle of every such stretch. An open-drain vpin never produces it (isa 9.6).

POP log (--pop-log POPS.txt)
  One line per POP that the chip accepts (RX FIFO not empty at the start of the cycle, isa 2.11), in cycle
  order: "CYCLE CORE 0xWORD" (decimal cycle and core, the popped head word in 4 hex digits). A rejected POP is an
  OP_REJ note and no line. No accepted POP gives an empty file. The library gives the same as result.pops
  (cycle, core, word) and Modelrun.pop_log_text.

VCD (accepted by test/judges/vcd1.py parse_file; timescale 1 ns, one scope, 49 scalar wires, 0/1 only)
  ui_in_0..4, uio_in_0..7                 pad levels at the script's exact times (test-bench stimulus, NOT V)
  uo_out_0..6, uio_out_0..7, uio_oe_0..7  model outputs of cycle c, changing at edge c
  v_ui_in_0..4, v_uio_in_0..7             V(c), what the model saw, changing at edge c
  For an od pad, uio_in_j is the external level and v_uio_in_j the looped V; the header has one more line,
  "$comment open-drain pads (wired-AND loop): NAME ... $end". Without od lines the bytes are as before B3.
  There is no uo_out_7: it is MISO, driven by host_if outside the boundary; the model does not produce it.
  The same script gives the same bytes. vcd1.validate_view(view "pad") also accepts a run whose pad events
  are on the clock grid; off-grid stimulus (allowed here) fails its grid check by design of that check.

Invalid outputs
  A cycle whose model outputs are invalid (valid = false after the host error of isa 6.2.3), or a
  Not_modelled exception, stops the run with an error naming the cycle; no VCD, state file or POP log is
  written and the CLI exits 1 (it also removes an existing OUT.vcd / STATE.txt / POPS.txt).

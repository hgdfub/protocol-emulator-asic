tools/ditto - record/replay on the reference model (W3 work package WP8a)
=========================================================================

Plan: docs/plans/2026-11-14-w3-plan.md section 4.2 row WP8a; docs/plans/2026-09-29-w2-plan.md line 170 (Q12 item 2);
design v1 line 373 (the early signal for W6). Specification: docs/specs/tape.md (tag s13-w3a) sections 2, 4-6, 8.2,
12, 13, 14; docs/specs/isa.md 1.4-1.5. Receipts, open questions and the choices made: docs/plans/w3-wp8a-tdd/.

The loop
  script (tools/modelrun format) --drive.ml--> trace (per cycle V, M, OP, Q) --encode.py--> tape words
  tape words --tape.ml (decoder, T7 forerunner)--> per-cycle M, OP, checkpoints --replay.ml--> a fresh model
  stepped with the decoded M and OP; every checkpoint MISR and (with the trace as reference) every cycle's Q
  compared; first mismatch reported as tape.md 13.3 says.

Files
  drive.ml       the driver: OP respacing (gap 72 = tape.md 9.5), Modelrun.run for V, an own model run that
                 records M = V AND NOT sd(c-2) (checked against the model's readback stage), OP and Q per cycle
  trace.ml       the trace and tape-word file formats (normative description at its top)
  q.ml           Q(c) of tape.md 6.2 and the MISR of 6.3 (OCaml side)
  encode.py      the record encoder (Python standard library; why Python: its top comment) incl. the chain model
                 of tape.md 9.2-9.3 (--chain W,K[,S_REC[,TRACE_ON]]) for overflow and occupancy figures
  tape.ml        the decoder: tape.md 5.9 with C1-C9 of 5.8, STREAM tapes only
  replay.ml      the replay and its report; registry check of the design ID
  corrupt.ml     the corruptions of the red cases (flip a checkpoint MISR bit, drop a record, move a HOST_OP)
  ditto_cli.ml   ditto record | decode | check | replay | corrupt (usage at its top)
  design_id.py   tape.md 7 design ID, applied to model/src as a stand-in (no Hardcaml RTL yet)
  usb_scripts.py the USB case matrix of test/usb_model (cases.py) as modelrun scripts
  runs.py        all runs, the red cases at the command line and the per-run table
  scenarios/     pin programs from model/test/t_core.ml pin.* (with external levels added), oe_fall, and the
                 stress generator gen_stress.py (dune rule -> stress.txt)
  test/          test_ditto.ml (OCaml), test_encode.py (Python), run_tests.sh, mutants.py

Build and test (no OCaml on the host; on the build machine through env/remote/bm-run.sh, image protoemu-judge:w3)
  stage:   git archive HEAD dune-project model/dune-project model/src tools/modelrun tools/ditto | tar -x -C <dir>
  tests:   bash tools/ditto/test/run_tests.sh
  runs:    additionally stage tools/asm hw/isa fw/usb test/judges test/vendor/valentyusb test/usb_model, then
           dune build tools/ditto/ditto_cli.exe tools/asm/pasm.exe && python3 tools/ditto/runs.py --out OUT

Not covered: see docs/plans/w3-wp8a-tdd/README.md.

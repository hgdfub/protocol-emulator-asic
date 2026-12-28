tools/rs1 - RS-1 random-program generator and self-fed perturbation harness (W3 plan 4.2 row W3-R)
=====================================================================================================

Specification: docs/specs/isa.md (tag s13-w3a) 8.16 (RS-1), 8.4-8.6 (events, windows, admissible set, algorithm),
8.12 (R0, R1), 8.2, 8.9. Counts and sampling: docs/plans/2026-11-14-rs1-counts.md. Table (expected results):
docs/plans/2026-11-14-rs1-table/draft2/perturbation-table.tsv (delivery 2, 386 rows, none TBD; the default since
commit 31ce21c) with table-notes.txt, open-drain-cases.txt, questions.txt and changes.txt; delivery 1 (draft/)
stays readable (rs1lib.TABLE_DRAFT1, rs1run --table) for the receipts made with it. Readings of the delivery 1
questions as sorted in docs/plans/2026-11-14-w3-early-batch-decisions.md ("1m 其余").
Receipts: docs/plans/w3-rs1-tdd/.

Files
  rs1sim.ml     OCaml runner (links the reference model as tools/modelrun does, and hw/isa for decoding):
                  classify HEX       hw/isa class of every word (the checker's item-1/2 input)
                  run JOBS OUT       jobs: a tools/modelrun script + options (perturb, vpad, pads, xcheck, ...)
                The comment at its top is the normative description of the loop, the options and the output.
  rs1lib.py     stream (isa 8.16.2 item 6, reusing tools/drand/drand_seed.stream), settings, table loader,
                generator, items 1-2 checker, scripts, model events (isa 8.4), item-3 check, V and the V-to-pad
                conversion, the 21 templates, the admissible-set oracle (isa 8.5.6), judge, sampling
  rs1od.py      the two open-drain directed cases of isa 8.16.4 (open-drain-cases.txt)
  rs1run.py     driver: phase 1 (programs of every setting), phase 2 (sampling, perturbed runs, open-drain cases),
                report numbers of rs1-counts section 5
  rs1dbg.py     generator diagnostics (events per vpin, where a program stops, PC trace)
  test/test_rs1.py   tests (PASS/FAIL per check, exit 1 on failure)
  test/mutants.py    mutants of generator, checker, engine, sampling, judge and rs1sim; each must make a test fail

Build and run (build machine only, env/remote/bm-run.sh, image protoemu-judge:w3)
  stage:  git archive HEAD dune-project model/dune-project model/src tools/modelrun tools/asm hw/isa
              tools/drand/drand_seed.py tools/rs1 test/judges/vcd1.py docs/plans/2026-11-14-rs1-table/draft
  build:  dune build tools/rs1/rs1sim.exe tools/asm/pasm.exe
  tests:  python3 tools/rs1/test/test_rs1.py --build _build/default
  mutants: python3 tools/rs1/test/mutants.py --build _build/default
  run:    python3 tools/rs1/rs1run.py --seed-hex S --out DIR       (official: S of isa 8.16.2 item 6)
          python3 tools/rs1/rs1run.py --seed-text TEXT --out DIR   (development: S = SHA-256(TEXT))

How a run works
  Phase 1, per setting in the order of rs1-counts 1 (G00 (0,0), G14 (1,4), G52 (5,2), U3M50 (6,6) = U3M@50MHz,
  U3M40, U1M50, U1M40, U115k50, U115k40, then I2CmS50/40 (98/78), I2CmF50/40 (13/10), I2CsS50/40 (98/78),
  I2CsF50/40 (13/10), SPIs50/40 (2/2); I2Cs and SPIs are PROVISIONAL in the table and in the report): 32 stream bytes per program are the
  generator's sub-seed (its own choices come from SHA-256(sub-seed || i)). The program is assembled by pasm (every
  word built by hw/isa), classified by hw/isa and checked (items 1-2). DRIVE runs core0 for 20 000 cycles from the
  start with the generated free inputs; the loop is closed (an open-drain pull-down is on the pad and in V). Item 3
  is checked on the DRIVE trace; at the first CHECK-pin event less than E+L+3 cycles after the previous one on its
  pin, the run is truncated (it ends with the cycle before that event's reference cycle) and DRIVE is rerun to that
  length. A program with fewer than 12 CHECK-pin events is void and replaced by the next sub-seed. The SHADOW copy
  runs the same script with MODE = SHADOW (DRIVE gets mode_drive in the same cycle, so the OP schedules match) on
  DRIVE's sampled pad trace for every pad. Self-fed criteria: no divergence event, export LATCH.KIND = 0 and DIVCNT
  = 0, SHADOW's CHECK-pin model events equal DRIVE's, the final exports equal except MODE, the shadow per-pin state
  and the readback stages, the same run through tools/modelrun gives the same events and export (xcheck), and no
  SHADOW pad drive. Programs are added until there are at least 50 and their CHECK events total at least 600.
  Phase 2: for each setting and each template of the table rows of that setting (table order), every site in the
  kept programs is a candidate, ordered by (program, event); quotas 300 out-of-window and 300 admissible split
  equally over the templates of a side (remainder to the first ones); a template with fewer candidates gives all.
  Draws: 4 bytes per draw, rejection, without replacement. One perturbation per run; HALT_ON_DIV[0] = 0.

V-domain perturbations through pad stimulus
  V(c) is the pad level of cycle c-2 (tools/modelrun convention: an edge-aligned pad event at k*P is sampled at
  edge k+1 and is V from cycle k+2). A change of V on cycles a..b is applied as the same change of the pad on
  cycles a-2..b-2 (rs1lib.V_TO_PAD = 2, v_to_pad). Every perturbed run prints the V the model saw on that pad
  (vpad) and the judge requires it to equal the intended V on every cycle (vcheck).

Judging a perturbed run
  If SHADOW's CHECK-pin model events equal DRIVE's, the table's required result decides (table-notes P5): 'no report'
  = no LATE, EXTRA or FW 0x41; EXTRA / LATE = at least one of that kind on the perturbed pin, none of the other, no
  report on another pin, no 0x41; EXTRA+LATE = at least one of each. Verdicts: pass, miss (a report was required,
  none came), false (no report allowed, one came), kinds (a report came but the set differs from the table).
  If SHADOW read its perturbed pin and its CHECK-pin model events differ from DRIVE's (branched), the instance is
  judged by the admissible set of isa 8.5.6 on SHADOW's own events (table questions Q5 reading (a)): rs1lib.oracle_pin,
  row by row, valid while consecutive events are >= E+L+3 apart; when SHADOW's own events break that spacing the
  instance is 'unjudged' and counted. Branched instances are counted separately. The oracle is also evaluated on
  every non-branched instance and compared with the table's side (oracle_agrees). The export's latch and counter are
  compared with the run's event list (latch_ok).

Not covered (see docs/plans/w3-rs1-tdd/README.md for the full list)
  - E = 3 and E = 4 (no setting of the table has them; the templates define them, table-notes 4).
  - ASSERT / FAIL are not generated (an FW entry would occupy the latch); NOSTALL is always 1 (no host FIFO traffic
    during a run, so a blocking FIFO operation would park the program); no LEARN, INIT, FOLLOW (by item 2).
  - Firmware CFGW never writes SHIFT_CTL, NCO_PER_H or NCO_H_H (hang sources); T_CFG writes repeat the host value.
  - Packet mode, DIFF, WRAP are never configured.

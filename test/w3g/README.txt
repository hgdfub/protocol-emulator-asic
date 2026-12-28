test/w3g - the W3-G driver: every G1 package rerun at one fixed commit (W3 plan row W3-G, decision 19)
=========================================================================================================

Command (from the repository root, after tagging the fixed commit):
  test/w3g/run_all.sh <COMMIT or tag> <OUTDIR>            all nine parts, in the order below
  test/w3g/run_all.sh <COMMIT> <OUTDIR> model tools ...   some parts
One bm-run container per part, name w3g-<part>-<utc stamp>, cleaned up after the part; the stage is
`git archive COMMIT <paths>` (judges: the whole tree), and test/w3g/parts.sh and test/w3g/w3g.py of that commit are
used. OUTDIR/<part>/ holds command.txt, output.txt (the full bm-run output with the bm-run line: wall_s,
lock_wait_s), fetched/out/ (small results), result.json, verdict.txt; OUTDIR/summary.txt the table
part x result x wall_s x lock_wait_s. Exit 0 iff every part passes.

Configuration (the judges part only). The command lines of the three channel-2 calibrations are documented only
inside docs/plans/w3-cal-ch2/, which the driver's author did not open (the dispatch's rule). Set, in the
environment or in test/w3g/config.sh (sourced if present; not part of the driver):
  W3G_CAL1_CASES    batch-1 cases directory (repo-relative) for `python3 test/judges/calibrate_ch2.py DIR`;
                    expected summary line "summary: 150 agree, 0 disagree"
  W3G_CAL2_CASES    USB batch-2 cases directory for `python3 test/usb_model/calibrate_ch2_usb.py DIR`;
                    expected "summary: 44 agree, 0 disagree"
  W3G_WP8BA_CMD     the WP8b batch-A runner command line (docs/plans/w3-cal-ch2/wp8b-a/runs/calibrate_wp8b.py with
                    N12), run from the repository root inside the container
  W3G_WP8BA_EXPECT  a regular expression its 221/221 summary line must match
An unset value makes that step NOT CONFIGURED, and the judges part fails.

Parts, commands and expected results (the expectation is in w3g.py EXPECT; source receipt in brackets)
  model   HDL image protoemu-hdl:w1-locked: `cd model && dune build && dune test`: SUMMARY: 497 tests, 497 passed,
          0 failed [485 of model/delivery9.txt, model delivery 9 (763ce688) + 12 of model/test/t_d10.ml, commit 02744004d;
          485 until 2026-12-18, W9-QD-Q1 (a); 470 of delivery 8 + 15 new at delivery 9; 470 until 2026-11-23,
          W4 ruling 90; 457 until 2026-11-19, W4 ruling 8]
  tools   judge image protoemu-judge:w3:
          dune build @tools/modelrun/runtest: 37/37 [docs/plans/w3-modelrun-tdd/u1-repair.txt]
          python3 tools/modelrun/test_b3/test_b3.py --build _build/default --rs1sim: 32/32 [b3-run.sh.txt, u1-repair.txt]
          python3 tools/rs1/test/test_rs1.py --build _build/default: 26/26 [docs/plans/w3-rs1-tdd/green-draft2.txt]
          bash tools/ditto/test/run_tests.sh: OCaml 100/100, Python 52/52 [docs/plans/w3-wp8a-tdd/main-session-after-q14.txt;
          Python 36 until 2026-12-18: + the encoder chain tests of commit 4c715790f, W9-QD-Q1 (a)]
          python3 -m unittest -v tools/drand/tests/test_drand_seed.py: 34 tests OK [docs/plans/w3-drand-tdd/green.txt;
            run on the host's python there, in the image here]
          fw/host/tests/test_words.py 30, test_hostif_b10.py 18, test_hostif.py 18, all OK
            [docs/plans/w3-host-tdd/b10-green.txt; host python there, the image's here]
  drand   image protoemu-drand:w3, --network none: node tools/drand/test_verify_bls.mjs: 22 PASS lines, ALL PASS
          [docs/plans/w3-drand-bls/green-final-and-mutants.txt]
  judges  judge image, full tree: every test/judges/tests/test_*.py with its count (i2c_timing 19, n12_spi_keep 16,
          pads 21, uart_annot 24, usb_line 21, usb_resample 8, vcd1 25, wp8b_ext 26, wp8b_new 66) [docs/plans/w3-
          wp8b-tdd/q14-run-1.txt]; a test file without a count fails until its count is added; the three
          calibrations above (150/150, 44/44 [G1 USB receipt section 2], 221/221 [WP8b receipt B6]);
          python3 tools/ledger/ledger_check.py test/ledger.yaml: no MISMATCH line [docs/plans/w3-judges-tdd/n12-ledger.txt]
  usb     judge image: bash test/usb_model/run_bm.sh COMMIT matrix fw/usb/usb_device.s ...: runs: 90, cells PASS 90;
          ... count ...: c1_usb_device total_words 106 (<= 204), count_table rc=0 [G1 USB receipt section 1]
  wp8b    judge image: bash test/proto_model/run_bm.sh COMMIT big out/wp8b ca unit matrix ... spimatrix ...
          i2cmatrix ... count count: runs 119/119 (114 + 5 G-C rows of commit eafd45022, W9-QD-Q1 (a)), 40/40, 62/62 PASS; ca, test_hygiene, mutants_hygiene,
          count_table rc=0 [docs/plans/2026-11-15-w3-wp8b-receipt.md; docs/plans/w3-wp8b-tdd/q14-run-1.txt]
  w3p     judge image: bash test/predefect/run_bm.sh COMMIT out/w3p: W3-P: 4/4 runs match the pre-registration;
          test_predefect rc=0, mutants_predefect rc=0 [docs/plans/2026-11-15-predefect-model-receipt.md]
  wp8a    judge image: bash tools/ditto/bm_all.sh COMMIT big/wp8a runs: "runs: 103; recorded and replayed: 102; not
          run: 1; with a mismatch: 0" (the one not run is hosterr), runs rc=0 [docs/plans/w3-wp8a-tdd/final-run.txt]
  rs1     judge image: python3 tools/rs1/rs1run.py --seed-text "protoemu W3-R RS-1 development run 1" --out out/rs1
          --build _build/default (all 19 settings, the official counts = rs1run's defaults): report.json seed
          87436e0e...facfe, 50 programs per setting, every failure counter 0 (rejected, selffed_divergences,
          selffed_not_ok, out_missed, out_report_set_differs, in_false_reports, errors, vcheck_failed,
          latch_inconsistent, oracle_disagrees, od_false_reports, od_errors); unjudged instances are reported, not
          failures (QR6) [docs/plans/w3-rs1-tdd/README.md]. The official seeded run follows W3-G at the same commit.
Every step must also end with rc=0, and every part's bm-run line with container rc=0.

Machine time (receipts): model about 1-2 min; tools a few min; drand under 1 min; judges a few min (plus the
calibrations); usb about 2 min; wp8b about 22 min; w3p under 1 min; wp8a about 3 min; rs1 about 17 min.

Files
  run_all.sh        the host-side driver (staging, bm-run, cleanup, verdicts, table)
  parts.sh          the in-container steps of each part, with step markers
  w3g.py            expectations, verdicts and the table; tests/test_w3g.py, tests/mutate_w3g.py, tests/stubs/w3g.py
Receipts of the driver itself: docs/plans/w3g-tdd/ (red, green, mutants, the smoke run of the drand part).

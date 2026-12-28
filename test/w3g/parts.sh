#!/bin/bash
# W3-G in-container part script (W3 plan row W3-G, decision 19): one part of the G1 rerun, in the bm-run container,
# from a tree staged by test/w3g/run_all.sh with git archive of the fixed commit. Each step prints
#   === W3G STEP <name> utc ...   <its output>   === W3G END <name> rc=<exit status>
# which test/w3g/w3g.py judges against the expected results of the accepted receipts (the commands and their
# sources are listed in test/w3g/README.txt). Large run trees go to big/ (not fetched), small results to out/.
# usage: bash test/w3g/parts.sh PART COMMIT
set -u
part=$1 commit=$2
export PYTHONDONTWRITEBYTECODE=1 F='Cache directories|disabling|^cache$|Hint: Make sure|can be created'
# judges: W3G_CAL1_CASES, W3G_CAL2_CASES, W3G_WP8BA_CMD, W3G_WP8BA_EXPECT; exported (set -a), because every step runs in a
# child bash -c (main session fix after W3-G run 1, where the plain shell variables did not reach the steps)
[ -f ./w3g.env ] && { set -a; . ./w3g.env; set +a; }
mkdir -p out big
TS() { date -u '+utc %Y-%m-%d %H:%M:%S'; }
RC=0
run_step() {   # name, command (run by bash -c; its exit status is the step's rc)
  echo "=== W3G STEP $1 $(TS)"
  bash -c "$2" 2>&1
  local r=$?
  echo "=== W3G END $1 rc=$r"
  [ $r = 0 ] || RC=1
}
echo "W3G part $part, commit $commit (tree staged by git archive), $(TS)"
case $part in
  model)          # model/delivery9.txt (model delivery 9, 763ce688): dune test in model/, 497/497 (+ t_d10.ml, 02744004d)
    run_step model-build 'cd model && dune build 2>&1 | grep -v -E "$F"; exit ${PIPESTATUS[0]}'
    run_step model-tests 'cd model && dune test 2>&1 | grep -v -E "$F"; exit ${PIPESTATUS[0]}' ;;
  tools)
    run_step tools-build 'dune build tools/modelrun/modelrun_cli.exe tools/asm/pasm.exe tools/rs1/rs1sim.exe 2>&1 | grep -v -E "$F"; exit ${PIPESTATUS[0]}'
    # tools/modelrun/README.txt; docs/plans/w3-modelrun-tdd/u1-repair.txt (37/37)
    run_step modelrun-u1 'dune build @tools/modelrun/runtest 2>&1 | grep -v -E "$F"; exit ${PIPESTATUS[0]}'
    # docs/plans/w3-modelrun-tdd/b3-run.sh.txt (32/32 with --rs1sim)
    run_step modelrun-b3 'python3 tools/modelrun/test_b3/test_b3.py --build _build/default --rs1sim --work big/b3-work'
    # tools/rs1/README.txt; docs/plans/w3-rs1-tdd/green-draft2.txt (26/26)
    run_step rs1-tests 'python3 tools/rs1/test/test_rs1.py --build _build/default'
    # tools/ditto/README.txt; docs/plans/w3-wp8a-tdd/main-session-after-q14.txt (100/100, 36/36; Python 52/52 since 4c715790f)
    run_step ditto-tests 'bash tools/ditto/test/run_tests.sh'
    # docs/plans/w3-drand-tdd/green.txt (34 tests; that receipt ran on the host's python3, here the image's)
    run_step drand-seed-tests 'python3 -m unittest -v tools/drand/tests/test_drand_seed.py'
    # docs/plans/w3-host-tdd/b10-green.txt (host python3 there, the image's here)
    run_step host-words 'python3 -B fw/host/tests/test_words.py'
    run_step host-hostif-b10 'python3 -B fw/host/tests/test_hostif_b10.py'
    run_step host-hostif 'python3 -B fw/host/tests/test_hostif.py' ;;
  drand)          # docs/plans/w3-drand-bls/green-final-and-mutants.txt (image protoemu-drand:w3, --network none)
    run_step verify-bls-tests 'node tools/drand/test_verify_bls.mjs' ;;
  judges)
    for t in test/judges/tests/test_*.py; do       # docs/plans/w3-wp8b-tdd/q14-run-1.txt, step judges
      run_step "judges-$(basename "$t" .py)" "python3 -B $t"
    done
    # batch-1 calibration (test/judges/calibrate_ch2.py CASES_DIR; 150/150)
    run_step cal-batch1 'if [ -n "${W3G_CAL1_CASES:-}" ]; then python3 -B test/judges/calibrate_ch2.py "$W3G_CAL1_CASES"; else echo "NOT CONFIGURED: W3G_CAL1_CASES"; exit 2; fi'
    # USB batch-2 calibration (test/usb_model/calibrate_ch2_usb.py CASES_DIR; 44/44)
    run_step cal-usb-batch2 'if [ -n "${W3G_CAL2_CASES:-}" ]; then python3 -B test/usb_model/calibrate_ch2_usb.py "$W3G_CAL2_CASES"; else echo "NOT CONFIGURED: W3G_CAL2_CASES"; exit 2; fi'
    # WP8b batch-A runner with N12 (221/221): command line and expected summary line from the main session
    run_step cal-wp8b-a 'if [ -n "${W3G_WP8BA_CMD:-}" ] && [ -n "${W3G_WP8BA_EXPECT:-}" ]; then echo "W3G-EXPECT: $W3G_WP8BA_EXPECT"; eval "$W3G_WP8BA_CMD"; else echo "NOT CONFIGURED: W3G_WP8BA_CMD / W3G_WP8BA_EXPECT"; exit 2; fi'
    # docs/plans/w3-judges-tdd/n12-ledger.txt (0 MISMATCH on a clean full archive)
    run_step ledger 'python3 -B tools/ledger/ledger_check.py test/ledger.yaml' ;;
  usb)            # docs/plans/w3-usb-model-tdd/README.txt "How to run"; G1 USB receipt section 1 (90/90, 106 words)
    run_step usb-matrix 'bash test/usb_model/run_bm.sh '"$commit"' matrix fw/usb/usb_device.s big/matrix; r=$?; mkdir -p out/usb-matrix; cp big/matrix/summary.txt big/matrix/findings.txt big/matrix/results.json out/usb-matrix/ 2>/dev/null; exit $r'
    run_step usb-count 'bash test/usb_model/run_bm.sh '"$commit"' count out/count' ;;
  wp8b)           # test/proto_model/run_bm.sh; docs/plans/w3-wp8b-tdd/q14-run-1.txt (114/114, 40/40, 62/62; first list 119/119 since eafd45022)
    run_step wp8b 'bash test/proto_model/run_bm.sh '"$commit"' big out/wp8b ca unit matrix fw/uart/uart_tx.s fw/uart/uart_rx.s uart spimatrix fw/spi/spi_master.s spi i2cmatrix fw/i2c/i2c_master.s fw/i2c/i2c_slave.s i2c count count' ;;
  w3p)            # test/predefect/run_bm.sh; docs/plans/2026-11-15-predefect-model-receipt.md (4/4)
    run_step w3p 'bash test/predefect/run_bm.sh '"$commit"' out/w3p' ;;
  wp8a)           # tools/ditto/bm_all.sh runs; docs/plans/w3-wp8a-tdd/final-run.txt (102 replayed, 0 mismatches)
    run_step wp8a-runs 'bash tools/ditto/bm_all.sh '"$commit"' big/wp8a runs; r=$?; mkdir -p out/wp8a; cp -r big/wp8a/keep/. out/wp8a/ 2>/dev/null; exit $r' ;;
  rs1)            # tools/rs1/README.txt; docs/plans/w3-rs1-tdd/README.md (development seed text 1, all 19 settings)
    run_step rs1-build 'dune build tools/rs1/rs1sim.exe tools/asm/pasm.exe 2>&1 | grep -v -E "$F"; exit ${PIPESTATUS[0]}'
    run_step rs1-run 'python3 tools/rs1/rs1run.py --seed-text "protoemu W3-R RS-1 development run 1" --out out/rs1 --build _build/default; r=$?; [ -f out/rs1/report.txt ] && cat out/rs1/report.txt; exit $r' ;;
  *) echo "unknown part $part"; exit 2 ;;
esac
echo "=== W3G PART $part rc=$RC $(TS)"
exit $RC

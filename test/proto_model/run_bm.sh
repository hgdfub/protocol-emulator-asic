#!/bin/bash
# In-container entry for the WP8b UART matrix (W3 WP8b step B7), run through env/remote/bm-run.sh in the image
# protoemu-judge:w3 from a tree staged with
#   git archive <commit> dune-project model/dune-project model/src tools/modelrun tools/asm hw/isa tools/count \
#     test/judges test/proto_model test/vendor/cocotbext-i2c probe/judges/i2c-defect [fw/uart]
# usage: bash test/proto_model/run_bm.sh COMMIT BIG OUT STEP...   (steps run in the order given)
#   BIG: directory for the run trees (VCDs; not fetched); OUT: directory for the small result files (fetched)
#   ca                   the covering arrays and their pairwise self-check (ca.py)
#   unit                 the run-hygiene classification tests and their mutants (ruling Q7)
#   pure                 tests/test_pure.py and tests/mutants_pure.py (the pure-Python harness modules)
#   ex2                  tests/test_ex2.py and tests/mutants_ex2.py (W4 EX2 pre-gate: selection predicate, N9 clause
#                        (b), W-06 short-low placement; needs fw/host in the staged tree for uartcases), and
#                        tests/test_ex2_wiring.py, tests/mutants_ex2_wiring.py (the EX2 runner wiring, 2026-11-19)
#   judges               every test file of test/judges/tests (the checks, N12 included)
#   matrix TX RX LABEL   run_matrix.py on firmware TX / RX: every run must PASS
#   red TX RX LABEL      the same for red (stub) firmware: every run must be red (--expect-all-red)
#   mutants LABEL        mutants_uart.py on fw/uart (each mutant on its target runs)
#   uartmutant MID[,MID] LABEL  those UART mutants only
#   spired FW LABEL      run_spi.py (W-09, W-10) on red (stub) firmware: every run must be red
#   spimatrix FW LABEL   run_spi.py on firmware FW: every run must PASS
#   spimutants LABEL     mutants_spi.py on fw/spi
#   spimutant MID LABEL  one SPI mutant only (its target runs)
#   i2cred M S LABEL     run_i2c.py (W-11..W-21, Q10) on red (stub) master M and slave S: every run must be red
#   i2cmatrix M S LABEL  run_i2c.py on firmware M and S: every run must PASS
#   i2cmutants LABEL     mutants_i2c.py on fw/i2c;  i2cmutant MID[,MID] LABEL: those I2C mutants only
#   i2csel M S REGEX LABEL  run_i2c.py on the runs matching REGEX (rc 1 if any is red)
#   count LABEL          word count: the pasm count rows of fw/uart/uart_tx.s, uart_rx.s (and fw/spi/spi_master.s
#                        when present), and tools/count/count_table.py with them as the C5, C6 (C7) rows (other
#                        rows: the count drafts)
set -u
commit=$1 big=$2 out=$3; shift 3
mkdir -p "$big" "$out"
TS() { date -u '+utc %Y-%m-%d %H:%M:%S'; }
echo "commit $commit (tree staged by git archive)"
echo "== start $(TS)"
export PYTHONDONTWRITEBYTECODE=1
F='Cache directories|disabling|^cache$|Hint: Make sure|can be created'
dune build tools/asm/pasm.exe tools/modelrun/modelrun_cli.exe 2>&1 | grep -v -E "$F"; echo "dune exit=${PIPESTATUS[0]}"
keep() { mkdir -p "$out/$1"; for f in summary.txt findings.txt results.json mutants.txt; do
           [ -f "$big/$1/$f" ] && cp "$big/$1/$f" "$out/$1/"; done; true; }
rc=0
while [ $# -gt 0 ]; do
  step=$1; shift
  case $step in
    ca)
      echo "== ca ($(TS))"; python3 -B test/proto_model/ca.py; r=$?; echo "ca rc=$r"; [ $r = 0 ] || rc=1 ;;
    unit)
      echo "== unit: tests/test_hygiene.py, tests/mutants_hygiene.py ($(TS))"
      python3 -B test/proto_model/tests/test_hygiene.py; r=$?; echo "test_hygiene rc=$r"; [ $r = 0 ] || rc=1
      python3 -B test/proto_model/tests/mutants_hygiene.py; r=$?; echo "mutants_hygiene rc=$r"; [ $r = 0 ] || rc=1 ;;
    pure)
      echo "== pure: tests/test_pure.py, tests/mutants_pure.py ($(TS))"
      python3 -B test/proto_model/tests/test_pure.py | grep -v '^PASS'; r=${PIPESTATUS[0]}; echo "test_pure rc=$r"; [ $r = 0 ] || rc=1
      python3 -B test/proto_model/tests/mutants_pure.py | grep -E '^== m0|RESULT|NOT KILLED|DID NOT'; r=${PIPESTATUS[0]}
      echo "mutants_pure rc=$r"; [ $r = 0 ] || rc=1 ;;
    ex2)
      echo "== ex2: tests/test_ex2.py, tests/mutants_ex2.py ($(TS))"
      python3 -B test/proto_model/tests/test_ex2.py | grep -v '^PASS'; r=${PIPESTATUS[0]}; echo "test_ex2 rc=$r"; [ $r = 0 ] || rc=1
      python3 -B test/proto_model/tests/mutants_ex2.py | grep -E '^== m0|RESULT|NOT KILLED|not a kill|DID NOT|TIMEOUT'
      r=${PIPESTATUS[0]}; echo "mutants_ex2 rc=$r"; [ $r = 0 ] || rc=1
      # EX2 runner wiring (calibration step 3, 2026-11-19, docs/plans/w4-ex2/calibration/README.md)
      python3 -B test/proto_model/tests/test_ex2_wiring.py | grep -v '^PASS'; r=${PIPESTATUS[0]}
      echo "test_ex2_wiring rc=$r"; [ $r = 0 ] || rc=1
      python3 -B test/proto_model/tests/mutants_ex2_wiring.py | grep -E '^== m0|RESULT|NOT KILLED|not a kill|DID NOT|TIMEOUT'
      r=${PIPESTATUS[0]}; echo "mutants_ex2_wiring rc=$r"; [ $r = 0 ] || rc=1 ;;
    judges)
      echo "== judges: test/judges/tests ($(TS))"
      for t in test/judges/tests/test_*.py; do python3 -B "$t" > "$big/judges.$$.txt" 2>&1; r=$?
        echo "$(basename "$t"): $(grep -E '^Ran' "$big/judges.$$.txt") $(tail -1 "$big/judges.$$.txt") rc=$r"; [ $r = 0 ] || rc=1; done
      rm -f "$big/judges.$$.txt" ;;
    uartmutant)
      only=$1 label=$2; shift 2
      echo "== uartmutant $only -> $label ($(TS))"
      python3 -B test/proto_model/mutants_uart.py --out "$big/$label" --stim-cache "$big/stim" --only "$only"; r=$?
      echo "uartmutant rc=$r ($(TS))"; keep "$label"
      for m in "$big/$label"/*/matrix; do mid=$(basename "$(dirname "$m")"); mkdir -p "$out/$label/$mid"
        cp "$m/summary.txt" "$m/findings.txt" "$m/results.json" "$out/$label/$mid/" 2>/dev/null; done
      [ $r = 0 ] || rc=1 ;;
    matrix|red)
      tx=$1 rx=$2 label=$3; shift 3
      extra=""; [ "$step" = red ] && extra="--expect-all-red"
      echo "== $step: tx $tx rx $rx -> $label ($(TS))"
      python3 -B test/proto_model/run_matrix.py --tx-fw "$tx" --rx-fw "$rx" --out "$big/$label" \
        --stim-cache "$big/stim" $extra; r=$?
      echo "$step rc=$r ($(TS))"; keep "$label"; [ $r = 0 ] || rc=1 ;;
    mutants)
      label=$1; shift
      echo "== mutants -> $label ($(TS))"
      python3 -B test/proto_model/mutants_uart.py --out "$big/$label" --stim-cache "$big/stim"; r=$?
      echo "mutants rc=$r ($(TS))"; keep "$label"
      for m in "$big/$label"/*/matrix; do mid=$(basename "$(dirname "$m")"); mkdir -p "$out/$label/$mid"
        cp "$m/summary.txt" "$m/findings.txt" "$m/results.json" "$out/$label/$mid/" 2>/dev/null; done
      [ $r = 0 ] || rc=1 ;;
    spired|spimatrix)
      fw=$1 label=$2; shift 2
      extra=""; [ "$step" = spired ] && extra="--expect-all-red"
      echo "== $step: $fw -> $label ($(TS))"
      python3 -B test/proto_model/run_spi.py --fw "$fw" --out "$big/$label" $extra; r=$?
      echo "$step rc=$r ($(TS))"; keep "$label"; [ $r = 0 ] || rc=1 ;;
    spimutants|spimutant)
      only=""; if [ "$step" = spimutant ]; then only="--only $1"; shift; fi
      label=$1; shift
      echo "== $step $only -> $label ($(TS))"
      python3 -B test/proto_model/mutants_spi.py --out "$big/$label" $only; r=$?
      echo "spimutants rc=$r ($(TS))"; keep "$label"
      for m in "$big/$label"/*/matrix; do mid=$(basename "$(dirname "$m")"); mkdir -p "$out/$label/$mid"
        cp "$m/summary.txt" "$m/findings.txt" "$m/results.json" "$out/$label/$mid/" 2>/dev/null; done
      [ $r = 0 ] || rc=1 ;;
    i2cred|i2cmatrix)
      m=$1 s=$2 label=$3; shift 3
      extra=""; [ "$step" = i2cred ] && extra="--expect-all-red"
      echo "== $step: master $m slave $s -> $label ($(TS))"
      python3 -B test/proto_model/run_i2c.py --master-fw "$m" --slave-fw "$s" --out "$big/$label" $extra; r=$?
      echo "$step rc=$r ($(TS))"; keep "$label"
      if [ "$step" = i2cmatrix ]; then             # the artefacts of every red run, for the receipt
        python3 -c "import json,sys; [print(x['run']) for x in json.load(open(sys.argv[1])) if x['pass']=='FAIL']" \
          "$big/$label/results.json" | while read -r run; do mkdir -p "$out/$label/red/$run"
          cp "$big/$label/runs/$run"/judge.vcd "$big/$label/runs/$run"/sigrok.tsv "$big/$label/runs/$run"/cfg.json \
            "$out/$label/red/$run/" 2>/dev/null; done
      fi
      [ $r = 0 ] || rc=1 ;;
    i2csel)
      m=$1 s=$2 sel=$3 label=$4; shift 4
      echo "== i2csel: master $m slave $s runs /$sel/ -> $label ($(TS))"
      python3 -B test/proto_model/run_i2c.py --master-fw "$m" --slave-fw "$s" --out "$big/$label" --select "$sel"; r=$?
      echo "i2csel rc=$r ($(TS))"; keep "$label"; [ $r = 0 ] || rc=1 ;;
    i2cmutants|i2cmutant)
      only=""; if [ "$step" = i2cmutant ]; then only="--only $1"; shift; fi
      label=$1; shift
      echo "== $step $only -> $label ($(TS))"
      python3 -B test/proto_model/mutants_i2c.py --out "$big/$label" $only; r=$?
      echo "$step rc=$r ($(TS))"; keep "$label"
      for mm in "$big/$label"/*/matrix; do mid=$(basename "$(dirname "$mm")"); mkdir -p "$out/$label/$mid"
        cp "$mm/summary.txt" "$mm/findings.txt" "$mm/results.json" "$out/$label/$mid/" 2>/dev/null; done
      [ $r = 0 ] || rc=1 ;;
    count)
      label=$1; shift
      echo "== count -> $label ($(TS))"
      d=$big/$label/c; mkdir -p "$d"
      cp tools/asm/test/fixtures/count/c[12]_*.s "$d/"
      if [ -f fw/i2c/i2c_master.s ]; then cp fw/i2c/i2c_master.s "$d/c3_i2c_master.s"; cp fw/i2c/i2c_slave.s "$d/c4_i2c_slave.s"
      else cp tools/asm/test/fixtures/count/c[34]_*.s "$d/"; fi
      cp fw/uart/uart_tx.s "$d/c5_uart_tx.s"; cp fw/uart/uart_rx.s "$d/c6_uart_rx.s"
      if [ -f fw/spi/spi_master.s ]; then cp fw/spi/spi_master.s "$d/c7_spi_master.s"
      else cp tools/asm/test/fixtures/count/c7_*.s "$d/"; fi
      pasm=$PWD/_build/default/tools/asm/pasm.exe
      ( cd "$d" && for f in c*.s; do "$pasm" --tw 8 --prog-depth 256 --r 0.8 "$f" 2>/dev/null; done ) > "$big/$label/rows.jsonl"
      grep -E '"program":"c([34]_i2c|[56]_uart|7_spi)' "$big/$label/rows.jsonl"
      python3 -B tools/count/count_table.py "$big/$label/rows.jsonl" > "$big/$label/table.txt"; r=$?
      cat "$big/$label/table.txt"; echo "count_table rc=$r"
      mkdir -p "$out/$label"; cp "$big/$label/rows.jsonl" "$big/$label/table.txt" "$out/$label/"
      [ $r = 0 ] || rc=1 ;;
    *) echo "unknown step $step"; exit 2 ;;
  esac
done
echo "== end $(TS) rc=$rc"
exit $rc

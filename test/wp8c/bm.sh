#!/bin/bash
# In-container entry of W3 WP8c (synchronizer-phase demonstration), run through env/remote/bm-run.sh in the image
# protoemu-judge:w3 from a tree staged with
#   git archive <commit> dune-project model/dune-project model/src tools/modelrun tools/ditto tools/asm hw/isa \
#     fw/uart fw/host test/proto_model test/judges test/wp8c
# usage: bash test/wp8c/bm.sh COMMIT BIG OUT STEP...   (steps run in the order given)
#   BIG: directory for run trees (scripts, traces, tapes; not fetched); OUT: small result files (fetched)
#   red      test_phase.py, pure and image tests, against the red stub test/wp8c/stubs -> OUT/red.txt
#            (the step passes iff the tests are red: exit 1)
#   tests    test_phase.py, pure and image tests, against test/wp8c/phase.py -> OUT/green.txt
#   mutants  test/wp8c/mutants.py (each mutant of phase.py must make test_phase.py fail) -> OUT/mutants.txt
#   table    the demonstration: python3 test/wp8c/phase.py --out BIG/table, then table.txt, grids and
#            results.json copied to OUT/table/
set -u
commit=$1 big=$2 out=$3; shift 3
mkdir -p "$big" "$out"
TS() { date -u '+utc %Y-%m-%d %H:%M:%S'; }
export PYTHONDONTWRITEBYTECODE=1 WP8C_COMMIT=$commit
echo "commit $commit (tree staged by git archive)"
echo "== start $(TS)"
F='Cache directories|disabling|^cache$|Hint: Make sure|can be created'
dune build tools/ditto/ditto_cli.exe tools/asm/pasm.exe tools/modelrun/modelrun_cli.exe 2>&1 | grep -v -E "$F"
echo "dune build ditto_cli.exe pasm.exe modelrun_cli.exe exit=${PIPESTATUS[0]}"
rc=0
for step in "$@"; do
  case $step in
    red)
      echo "== red: test_phase.py against the stub ($(TS))"
      PHASE_IMPL=test/wp8c/stubs python3 test/wp8c/test_phase.py --image "$big/red" > "$out/red.txt" 2>&1; r=$?
      cat "$out/red.txt"; echo "red rc=$r (want 1) ($(TS))"; [ $r = 1 ] || rc=1 ;;
    tests)
      echo "== tests: test_phase.py ($(TS))"
      python3 test/wp8c/test_phase.py --image "$big/green" > "$out/green.txt" 2>&1; r=$?
      cat "$out/green.txt"; echo "tests rc=$r ($(TS))"; [ $r = 0 ] || rc=1 ;;
    mutants)
      echo "== mutants ($(TS))"
      python3 test/wp8c/mutants.py --image "$big/mutants" > "$out/mutants.txt" 2>&1; r=$?
      cat "$out/mutants.txt"; echo "mutants rc=$r ($(TS))"; [ $r = 0 ] || rc=1 ;;
    table)
      echo "== table: python3 test/wp8c/phase.py --out $big/table ($(TS))"
      python3 test/wp8c/phase.py --out "$big/table" > "$out/table-run.txt" 2>&1; r=$?
      cat "$out/table-run.txt"; echo "table rc=$r ($(TS))"; [ $r = 0 ] || rc=1
      mkdir -p "$out/table"
      cp "$big"/table/*.txt "$big/table/results.json" "$out/table/" 2>/dev/null
      # raw ditto replay outputs (blocks of each family's replays.txt; s = o - phi names a run): the chip's own record
      # at o = 0 (tape s+00, ref s+00, also the cell o = 0, phi = 0), the analyzer's tape at o = 0, phi = +1 (s-01
      # against s+00), and at o = m = P/2: phi = +m (s+00, no move), phi = +m+1 (s-01) and phi = -(P-m) (s+P)
      for fam in uart_rx_p20 uart_rx_p25 turnaround_p20 turnaround_p25; do
        f="$big/table/$fam/replays.txt"; [ -f "$f" ] || continue
        case $fam in *_p20) P=20 ;; *) P=25 ;; esac
        m=$((P / 2))
        { for pair in "s+00 s+00" "s-01 s+00" "s+00 s+$m" "s-01 s+$m" "s+$P s+$m"; do
            set -- $pair
            echo "# $fam: tape $1 replayed with --ref $2"
            awk -v t="/$1/tape.words" -v r="/$2/trace" \
              '/^\$ /{p = (index($0, t) > 0 && index($0, "--ref") > 0 && index($0, r) > 0)} p' "$f"
          done; } > "$out/table/replay-samples_$fam.txt"
      done
      cp "$big/table/uart_rx_p20/s+00/log.txt" "$out/table/run-log_uart_rx_p20_s+00.txt" 2>/dev/null ;;
    *) echo "unknown step $step"; exit 2 ;;
  esac
done
echo "== end $(TS) rc=$rc"
exit $rc

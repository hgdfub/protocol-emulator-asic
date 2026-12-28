#!/bin/bash
# In-container entry for the USB model matrix (W3-U U2/U3), run through env/remote/bm-run.sh in the image
# protoemu-judge:w3 from a tree staged with
#   git archive <commit> dune-project model/dune-project model/src tools/modelrun tools/asm hw/isa tools/count \
#     fw/usb test/judges test/vendor/valentyusb test/usb_model probe/judges/usb-crc/usbcrc_check.py
# usage: bash test/usb_model/run_bm.sh COMMIT STEP...   (steps run in the order given)
#   unit                 tests of checks.py and its mutants
#   matrix FW OUT        run_matrix.py on firmware FW, results in OUT
#   matrixred FW OUT     the same for a firmware that must be red (exit 1 of run_matrix.py is the pass)
#   mutants OUT          mutants_fw.py (firmware mutants through the matrix), results in OUT
#   v13neg OUT           negative control of the V-13 guard (run_matrix --wrong-view-v must exit 1)
#   count OUT            word count: pasm count row, and tools/count/count_table.py with fw/usb/usb_device.s as
#                        the C1 row (the other rows from tools/asm/test/fixtures/count/)
#   u4unit               tests of u4.py's pure functions and their mutants (W3-U U4)
#   u4 FW OUT PARTS      u4.py (the U4 sweeps) on firmware FW, parts comma-separated, results in OUT
set -u
commit=$1; shift
echo "commit $commit (tree staged by git archive)"
echo "utc $(date -u +%FT%TZ)"
export PYTHONDONTWRITEBYTECODE=1
dune build tools/asm/pasm.exe tools/modelrun/modelrun_cli.exe 2>&1 | grep -v -i -e 'cache' -e 'can be created'
echo "build rc=${PIPESTATUS[0]}"
rc=0
while [ $# -gt 0 ]; do
  step=$1; shift
  case $step in
    unit)
      echo "== unit: test/usb_model/tests/test_checks.py"
      python3 test/usb_model/tests/test_checks.py 2>&1; r=$?; echo "rc=$r"; [ $r = 0 ] || rc=1
      echo "== unit: mutants of checks.py"
      python3 test/usb_model/tests/mutate_checks.py; r=$?; echo "rc=$r"; [ $r = 0 ] || rc=1 ;;
    matrix)
      fw=$1 out=$2; shift 2
      echo "== matrix: $fw -> $out ($(date -u +%FT%TZ))"
      python3 test/usb_model/run_matrix.py --fw "$fw" --out "$out"; r=$?; echo "rc=$r ($(date -u +%FT%TZ))"
      [ $r = 0 ] || rc=1 ;;
    matrixred)
      fw=$1 out=$2; shift 2
      echo "== matrix, red expected: $fw -> $out ($(date -u +%FT%TZ))"
      python3 test/usb_model/run_matrix.py --fw "$fw" --out "$out"; r=$?
      echo "rc=$r (1 = red, as expected for this firmware) ($(date -u +%FT%TZ))"; [ $r = 1 ] || rc=1 ;;
    mutants)
      out=$1; shift
      echo "== firmware mutants -> $out ($(date -u +%FT%TZ))"
      python3 test/usb_model/mutants_fw.py --out "$out"; r=$?; echo "rc=$r ($(date -u +%FT%TZ))"
      [ $r = 0 ] || rc=1 ;;
    v13neg)
      out=$1; shift
      echo "== V-13 negative control: judge view from the v_uio_in wires; the stim judge must go red"
      python3 test/usb_model/run_matrix.py --fw fw/usb/usb_device.s --out "$out" --cases U-01,U-03 --rates 0 \
        --wrong-view-v; r=$?; echo "rc=$r (1 = red, as required)"; [ $r = 1 ] || rc=1 ;;
    u4unit)
      echo "== u4unit: test/usb_model/tests/test_u4.py, mutate_u4.py ($(date -u +%FT%TZ))"
      python3 test/usb_model/tests/test_u4.py 2>&1 | tail -3; r=${PIPESTATUS[0]}; echo "rc=$r"; [ $r = 0 ] || rc=1
      python3 test/usb_model/tests/mutate_u4.py; r=$?; echo "rc=$r"; [ $r = 0 ] || rc=1 ;;
    u4)
      fw=$1 out=$2 parts=$3; shift 3
      echo "== u4: $fw -> $out parts $parts ($(date -u +%FT%TZ))"
      python3 test/usb_model/u4.py --fw "$fw" --out "$out" --parts "$parts"; r=$?; echo "rc=$r ($(date -u +%FT%TZ))"
      [ $r = 0 ] || rc=1 ;;
    count)
      out=$1; shift
      echo "== count -> $out"
      mkdir -p "$out/c"
      cp tools/asm/test/fixtures/count/c[2-7]_*.s "$out/c/"
      cp fw/usb/usb_device.s "$out/c/c1_usb_device.s"
      pasm=$PWD/_build/default/tools/asm/pasm.exe
      ( cd "$out/c" && for f in c*.s; do "$pasm" --tw 8 --prog-depth 256 --r 0.8 "$f" 2>/dev/null; done ) > "$out/rows.jsonl"
      grep '"program":"c1_usb_device"' "$out/rows.jsonl"
      python3 tools/count/count_table.py "$out/rows.jsonl"; r=$?; echo "count_table rc=$r"; [ $r = 0 ] || rc=1 ;;
    *) echo "unknown step $step"; exit 2 ;;
  esac
done
echo "== end $(date -u +%FT%TZ) rc=$rc"
exit $rc

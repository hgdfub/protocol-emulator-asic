#!/usr/bin/env bash
# W4-A2 task 1: Verilator C++ path smoke test (u09 1.1; plan 定11). Runs in the HDL image (or a layer on it)
# from the repository root of a staged tree:   bash tools/lockstep/probe/vsmoke/run.sh [--good FILE]
#
# Cases (each: build, then run if the build succeeded). Outcome classes:
#   PASS       build ok, run rc 0 and "SELFCHECK PASS" printed
#   FAIL-RUN   build ok, run rc != 0 and "MISMATCH" printed (the self-check caught it)
#   BUILD-FAIL verilator/make rc != 0 (INVALID: never a pass, never a kill)
#   ANOMALY    anything else (rc 0 without the pass line, rc != 0 without a mismatch line, ...)
# Expected:  bin-good PASS, bin-obo FAIL-RUN, bin-wrongexp FAIL-RUN, bin-syntax BUILD-FAIL,
#            cxx-good PASS, cxx-obo FAIL-RUN, cxx-wrongexp FAIL-RUN, cxx-syntax BUILD-FAIL.
# bin-* = `verilator --binary` with tb_counter.sv; cxx-* = `verilator --cc --exe --build` with sim_main.cpp.
# --good FILE replaces counter.sv in the *-good and *-wrongexp cases (the script's own red test: passing
# counter_obo.sv must make the summary FAIL).
# Last line: "VSMOKE RESULT PASS|FAIL (k/n cases as expected)"; exit 0 only on PASS.
set -u
here=$(cd "$(dirname "$0")" && pwd)
good=$here/counter.sv
while [ $# -gt 0 ]; do
  case $1 in
    --good) good=$(cd "$(dirname "$2")" && pwd)/$(basename "$2"); shift 2 ;;
    *) echo "usage: run.sh [--good FILE]" >&2; exit 2 ;;
  esac
done
work=${VSMOKE_WORK:-$PWD/_work/vsmoke}
rm -rf "$work"; mkdir -p "$work"
n=0 k=0

run_case() { # name expect mode design [define]
  local name=$1 expect=$2 mode=$3 design=$4 define=${5:-} m=$work/$1 brc rrc got t0 t1 t2
  mkdir -p "$m"
  t0=$(date +%s)
  if [ "$mode" = bin ]; then
    verilator --binary -j 4 --Mdir "$m" -o sim --top-module tb ${define:+-D$define} \
      "$design" "$here/tb_counter.sv" > "$m/build.log" 2>&1
  else
    verilator --cc --exe --build -j 4 --Mdir "$m" -o sim --top-module counter \
      ${define:+-CFLAGS -D$define} "$design" "$here/sim_main.cpp" > "$m/build.log" 2>&1
  fi
  brc=$?
  t1=$(date +%s)
  rrc=-
  if [ $brc -ne 0 ]; then
    got=BUILD-FAIL
  else
    "$m/sim" > "$m/run.log" 2>&1
    rrc=$?
    if [ $rrc -eq 0 ] && grep -q '^SELFCHECK PASS' "$m/run.log"; then got=PASS
    elif [ $rrc -ne 0 ] && grep -q 'MISMATCH' "$m/run.log"; then got=FAIL-RUN
    else got=ANOMALY; fi
  fi
  t2=$(date +%s)
  n=$((n + 1))
  local verdict=WRONG
  [ "$got" = "$expect" ] && { verdict=ok; k=$((k + 1)); }
  echo "CASE $name design=$(basename "$design")${define:+ define=$define} expect=$expect got=$got build_rc=$brc run_rc=$rrc build_s=$((t1 - t0)) run_s=$((t2 - t1)) $verdict"
  echo "  -- build.log (last 6 lines)"; tail -n 6 "$m/build.log" | sed 's/^/     /'
  [ -f "$m/run.log" ] && { echo "  -- run.log"; sed 's/^/     /' "$m/run.log"; }
}

run_case bin-good     PASS       bin "$good"
run_case bin-obo      FAIL-RUN   bin "$here/counter_obo.sv"
run_case bin-wrongexp FAIL-RUN   bin "$good" EXPECT_WRAP=8
run_case bin-syntax   BUILD-FAIL bin "$here/counter_syntax.sv"
run_case cxx-good     PASS       cxx "$good"
run_case cxx-obo      FAIL-RUN   cxx "$here/counter_obo.sv"
run_case cxx-wrongexp FAIL-RUN   cxx "$good" EXPECT_WRAP=8
run_case cxx-syntax   BUILD-FAIL cxx "$here/counter_syntax.sv"

if [ $k -eq $n ]; then echo "VSMOKE RESULT PASS ($k/$n cases as expected)"; exit 0; fi
echo "VSMOKE RESULT FAIL ($k/$n cases as expected)"; exit 1

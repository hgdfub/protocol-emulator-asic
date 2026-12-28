#!/usr/bin/env bash
# W4-A2 task 3: the IHP SRAM behavioural model under Verilator (u09 4.2-4.4, 7 G2; plan 定11, 险4).
# Run from the root of a staged tree that holds tools/lockstep/probe/sram and probe/sram/test/models:
#   bash tools/lockstep/probe/sram/run.sh [--model-dir DIR]
# Builds sram_top.v + the unmodified model (sha256 checked against probe/sram/test/models/NOTICE) with
# sram_main.cpp in several configurations, runs each mode, classifies each run:
#   PASS        rc 0 and "SRAM SELFCHECK PASS"
#   FAIL-RUN    rc != 0 and "MISMATCH" (the self-check caught a wrong value)
#   STOP        rc != 0 and the model's "A_DLY must" message (its simulation-only check stopped the run)
#   BUILD-FAIL  verilator rc != 0;   ANOMALY  anything else
# Gating configurations (their expectations decide the result):
#   timing     --timing --timescale 1ns/10ps -DFUNCTIONAL: good PASS, wrong FAIL-RUN, dly0 STOP, drop STOP
#   synthesis  -DFUNCTIONAL -DSYNTHESIS --timescale 1ns/10ps: good PASS, wrong FAIL-RUN, dly0 PASS, drop PASS
#              (with SYNTHESIS defined the A_DLY check is compiled out: A_DLY = 0 runs through silently)
#   X probe on the timing build: +verilator+rand+reset+2 with seeds 1 and 2 must differ in at least one of
#              the three printed values; +verilator+rand+reset+0 must print all zeros.
# Observed only (printed, not gating): XPROBE8 (eight more never-written words per seed), fill (memory words
# and dr_r written through VPI by name, then read through the port), notiming (--no-timing), noscale (no
# --timescale), nofunctional (no -DFUNCTIONAL: the timing/specify view).
# Every build passes -Wno-fatal so that the vendor model's warnings are listed but do not stop the probe.
# Last line "SRAM RESULT PASS|FAIL (k/n gating expectations met)"; exit 0 only on PASS.
set -u
here=$(cd "$(dirname "$0")" && pwd)
models=$PWD/probe/sram/test/models
[ "${1:-}" = --model-dir ] && models=$(cd "$2" && pwd)
work=${SRAM_WORK:-$PWD/_work/sram}
rm -rf "$work"; mkdir -p "$work"
n=0 k=0

echo "== model files (sha256 must equal probe/sram/test/models/NOTICE)"
for f in RM_IHPSG13_1P_256x16_c2_bm_bist.v RM_IHPSG13_1P_core_behavioral_bm_bist.v; do
  h=$(sha256sum "$models/$f" | cut -d' ' -f1)
  if grep -q "SHA-256 $h" "$models/NOTICE"; then echo "  $f $h ok"; else echo "  $f $h NOT IN NOTICE"; n=$((n + 1)); fi
done
MODEL=("$models/RM_IHPSG13_1P_256x16_c2_bm_bist.v" "$models/RM_IHPSG13_1P_core_behavioral_bm_bist.v")

build() { # config flags...
  local c=$1; shift
  mkdir -p "$work/$c"
  local t0=$(date +%s)
  verilator --cc --exe --build -j 4 -Wno-fatal --x-initial unique --x-assign unique --Mdir "$work/$c" -o sim \
    --top-module sram_top "$@" "$here/sram_top.v" "${MODEL[@]}" "$here/sram_main.cpp" > "$work/$c/build.log" 2>&1
  local rc=$?
  echo "BUILD $c rc=$rc build_s=$(( $(date +%s) - t0 )) flags: $*"
  grep -E '^%(Warning|Error)' "$work/$c/build.log" | sed 's/^/     /' | head -n 20
  return $rc
}

runcase() { # config mode expect gating args...
  local c=$1 mode=$2 expect=$3 gating=$4; shift 4
  local log=$work/$c/run-$mode.log got rc
  "$work/$c/sim" "$@" > "$log" 2>&1
  rc=$?
  if [ $rc -eq 0 ] && grep -q '^SRAM SELFCHECK PASS' "$log"; then got=PASS
  elif [ $rc -ne 0 ] && grep -q 'MISMATCH' "$log"; then got=FAIL-RUN
  elif [ $rc -ne 0 ] && grep -q 'A_DLY must' "$log"; then got=STOP
  else got=ANOMALY; fi
  local v=observe
  if [ "$gating" = gate ]; then
    n=$((n + 1)); v=WRONG
    [ "$got" = "$expect" ] && { v=ok; k=$((k + 1)); }
  fi
  echo "CASE $c/$mode args=[$*] expect=$expect got=$got rc=$rc $v"
  sed 's/^/     /' "$log" | head -n 8
}

gate_build() { # config flags... : a gating build that fails counts as one unmet expectation
  local c=$1; shift
  if build "$c" "$@"; then return 0; fi
  n=$((n + 1)); echo "CASE $c/build expect=built got=BUILD-FAIL WRONG"; return 1
}

if gate_build timing --timing --timescale 1ns/10ps -DFUNCTIONAL; then
  runcase timing good  PASS     gate
  runcase timing wrong FAIL-RUN gate --wrong
  runcase timing dly0  STOP     gate --dly0
  runcase timing drop  STOP     gate --dly-drop 3
  x1=$("$work/timing/sim" --xprobe +verilator+rand+reset+2 +verilator+seed+1 2>&1 | grep '^XPROBE ')
  x2=$("$work/timing/sim" --xprobe +verilator+rand+reset+2 +verilator+seed+2 2>&1 | grep '^XPROBE ')
  x0=$("$work/timing/sim" --xprobe +verilator+rand+reset+0 2>&1 | grep '^XPROBE ')
  echo "  seed 1, rand-reset 2: $x1"; echo "  seed 2, rand-reset 2: $x2"; echo "  rand-reset 0:         $x0"
  echo "  observe, eight more never-written words:"
  for a in "+verilator+rand+reset+2 +verilator+seed+1" "+verilator+rand+reset+2 +verilator+seed+2"; do
    # shellcheck disable=SC2086
    echo "    $a: $("$work/timing/sim" --xprobe $a 2>&1 | grep '^XPROBE8')"
  done
  n=$((n + 2))
  if [ -n "$x1" ] && [ -n "$x2" ] && [ "$x1" != "$x2" ]; then k=$((k + 1)); echo "CASE timing/xprobe-seeds-differ ok"
  else echo "CASE timing/xprobe-seeds-differ WRONG"; fi
  if [ "$x0" = "XPROBE powerup=0x0000 unwritten33=0x0000 unwritten34=0x0000" ]; then k=$((k + 1)); echo "CASE timing/xprobe-zero ok"
  else echo "CASE timing/xprobe-zero WRONG"; fi
fi
if gate_build synthesis --timescale 1ns/10ps -DFUNCTIONAL -DSYNTHESIS; then
  runcase synthesis good  PASS     gate
  runcase synthesis wrong FAIL-RUN gate --wrong
  runcase synthesis dly0  PASS     gate --dly0
  runcase synthesis drop  PASS     gate --dly-drop 3
fi
if build notiming --no-timing --timescale 1ns/10ps -DFUNCTIONAL; then
  runcase notiming good  PASS observe
  runcase notiming dly0  STOP observe --dly0
  runcase notiming drop  STOP observe --dly-drop 3
fi
if build fill --timing --timescale 1ns/10ps -DFUNCTIONAL -CFLAGS -DUSE_VPI --vpi --public-flat-rw; then
  "$work/fill/sim" --fill 7 > "$work/fill/run.log" 2>&1
  echo "OBSERVE fill/--fill 7 rc=$? (per-word power-up values written through VPI by name)"
  sed 's/^/     /' "$work/fill/run.log" | head -n 10
fi
if build noscale --timing -DFUNCTIONAL; then
  runcase noscale good PASS observe
fi
if build nofunctional --timing --timescale 1ns/10ps; then
  runcase nofunctional good PASS observe
fi

if [ $k -eq $n ]; then echo "SRAM RESULT PASS ($k/$n gating expectations met)"; exit 0; fi
echo "SRAM RESULT FAIL ($k/$n gating expectations met)"; exit 1

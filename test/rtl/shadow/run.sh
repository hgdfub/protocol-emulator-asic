#!/usr/bin/env bash
# W6-B1 checks of the shadow unit (hw/rtl/shadow.ml; hw/README-shadow.md), run INSIDE protoemu-hdl:w1-locked from the
# root of a staged tree (the files test/rtl/in-image.sh needs). Same contract as test/rtl/in-image.sh:
#   usage: OUT=<dir> bash test/rtl/shadow/run.sh [STEP...]     (no STEP = all, in this order)
#   Steps: build groups planted usage gen lgroups lplanted lusage lfsm
#     build    dune build ./hw/rtl ./hw/gen ./test/rtl
#     groups   every group of test_shadow.exe good: PASS
#     planted  each planted defect on the groups listed in PLANTED: FAIL (red for the named reason)
#     usage    test_shadow.exe and gen_shadow.exe usage errors: exit 2
#     gen      gen_shadow.exe out/shadow; product lint (hw/README section 9.1, tools/lockstep/lint.sh with the tt/src
#              wrapper and the port views) of the 0b000 and 0b111 chips; the two hier views are written
#   W6-B2 steps (test_learn.exe, LEARN; hw/README-shadow.md section 9), in the default list since W6-B2's RTL:
#     lgroups  every group of test_learn.exe good: PASS
#     lplanted each LEARN planted defect on the groups listed in L_PLANTED: FAIL
#     lusage   test_learn.exe usage errors: exit 2
#   W6-B2 step 4 (after gen, reads out/shadow; in the default list since K carries the attribute):
#     lfsm     every per-pin K register (core<n>_shd_<v>_k) of the generated views carries the yosys attribute
#              fsm_encoding "none" (keeps isa §8.6.1's 3-bit code in synthesis): x000 0, x111 12, hier001 4, hier111 12
#              lines with the attribute, each directly before the declaration reg [2:0] ...core<n>_shd_<v>_k;
#   Every check prints "OK    <what>" or "WRONG <what>"; the run ends with "SUMMARY ok=N wrong=M", exit 0 iff M = 0.
set -uo pipefail
OUT=${OUT:-out/logs}
mkdir -p "$OUT" out
ok=0 wrong=0
note() { echo "[$(date -u +%H:%M:%S)] $*"; }
good() { ok=$((ok + 1)); note "OK    $*"; }
bad() { wrong=$((wrong + 1)); note "WRONG $*"; }
want_rc() { if [ "$2" = "$3" ]; then good "$1 (rc=$2)"; else bad "$1 (rc=$2, required $3)"; fi; }

EXE=./_build/default/test/rtl/shadow/test_shadow.exe
GENX=./_build/default/test/rtl/shadow/gen_shadow.exe
SH_GROUPS=(steps table ops prio random mn chip x111 x000)  # not GROUPS: bash reserves it (the user's group IDs)
# group:defect,defect,... (each must FAIL on that group)
PLANTED=(
  steps:w1_wide,level_no_absorb,rel_always,fw_err_no_lambda,ldrop_ignored,iclaim_expires,iend_any_vpin,age_wraps,start_always_level,unprocessed_runs,od_ignored,lrn_second_ok
  table:wc_strict,extra_exp_y
  ops:op_none,check_wr_all,op_keeps_ya
  prio:w0_ignored,late_err_unsat,fw_first,count_pins
  random:w1_wide,wc_strict,fw_first
  chip:w1_wide,unprocessed_runs,iclaim_expires,op_none,mn_is_md,shd_everywhere
  x111:count_one,latched_swapped
  x000:shd_everywhere
)

LEXE=./_build/default/test/rtl/shadow/test_learn.exe
L_GROUPS=(direct noeffect engine x111)
# group:defect,defect,... (each must FAIL on that group; test_learn.ml's list [planted])
L_PLANTED=(
  direct:lrn_blocks,lrn_reads_osr,lrn_no_write,lrn_beats_fw,lrn_clear_after
  noeffect:lrn_mask_no_except,lrn_ignores_mode
  x111:lrn_core0_only
  engine:req_clear_wins,req_no_overlap_clear,req_check_wr_kept,req_mode_kept,req_start_needs_run,route_req_only,learn_valid_kept,lrn_txh_data,learn_tx_first,learn_writes_latch,learn_rx_en,learn_ignores_off
)

# one run of test_shadow.exe under a wall-clock limit (UNIT_TIMEOUT_S, default 600; rc 124/137 is WRONG)
one() { # want args...
  local want=$1 log rc res
  shift
  log="$OUT/shadow-$(echo "$*" | tr ' /' '--').txt"
  timeout -k 10 "${UNIT_TIMEOUT_S:-600}" "$EXE" "$@" > "$log" 2>&1
  rc=$?
  res=$(grep -E '^RESULT' "$log" | tail -n 1)
  if [ "$want" = PASS ] && [ $rc -eq 0 ] && [[ "$res" == *" PASS" ]]; then
    good "shadow $*: $res"
  elif [ "$want" = FAIL ] && [ $rc -eq 1 ] && [[ "$res" == *" FAIL" ]]; then
    good "shadow $* (planted defect): red as required: $res; first: $(grep -m1 '^ASSERT FAIL' "$log" | cut -c1-220)"
  else
    bad "shadow $*: rc=$rc '$res' (required $want); first: $(grep -m1 -E '^ASSERT FAIL|exception|Error' "$log" | cut -c1-220)"
  fi
}

# the same for test_learn.exe (W6-B2)
lone() { # want args...
  local want=$1 log rc res
  shift
  log="$OUT/learn-$(echo "$*" | tr ' /' '--').txt"
  timeout -k 10 "${UNIT_TIMEOUT_S:-600}" "$LEXE" "$@" > "$log" 2>&1
  rc=$?
  res=$(grep -E '^RESULT' "$log" | tail -n 1)
  if [ "$want" = PASS ] && [ $rc -eq 0 ] && [[ "$res" == *" PASS" ]]; then
    good "learn $*: $res"
  elif [ "$want" = FAIL ] && [ $rc -eq 1 ] && [[ "$res" == *" FAIL" ]]; then
    good "learn $* (planted defect): red as required: $res; first: $(grep -m1 '^ASSERT FAIL' "$log" | cut -c1-220)"
  else
    bad "learn $*: rc=$rc '$res' (required $want); first: $(grep -m1 -E '^ASSERT FAIL|exception|Error' "$log" | cut -c1-220)"
  fi
}

step_lgroups() {
  local g
  for g in "${L_GROUPS[@]}"; do lone PASS "$g"; done
}

step_lplanted() {
  local gv g vs v
  for gv in ${L_PLANTED[@]+"${L_PLANTED[@]}"}; do
    g=${gv%%:*}
    vs=${gv#*:}
    for v in ${vs//,/ }; do lone FAIL "$g" "$v"; done
  done
}

step_lusage() {
  "$LEXE" > "$OUT/learn-usage.txt" 2>&1
  want_rc "test_learn.exe without arguments is a usage error" $? 2
  "$LEXE" nowhere >> "$OUT/learn-usage.txt" 2>&1
  want_rc "test_learn.exe with an unknown group is a usage error" $? 2
  "$LEXE" direct no_such_defect >> "$OUT/learn-usage.txt" 2>&1
  want_rc "test_learn.exe with an unknown defect is a usage error" $? 2
}

step_build() {
  dune build ./hw/rtl ./hw/gen ./test/rtl > "$OUT/shadow-build.txt" 2>&1
  local rc=$?
  tail -n 40 "$OUT/shadow-build.txt" | sed 's/^/      /'
  want_rc "dune build ./hw/rtl ./hw/gen ./test/rtl" $rc 0
}

step_groups() {
  local g
  for g in "${SH_GROUPS[@]}"; do one PASS "$g"; done
}

step_planted() {
  local gv g vs v
  for gv in "${PLANTED[@]}"; do
    g=${gv%%:*}
    vs=${gv#*:}
    for v in ${vs//,/ }; do one FAIL "$g" "$v"; done
  done
}

step_usage() {
  "$EXE" > "$OUT/shadow-usage.txt" 2>&1
  want_rc "test_shadow.exe without arguments is a usage error" $? 2
  "$EXE" nowhere >> "$OUT/shadow-usage.txt" 2>&1
  want_rc "test_shadow.exe with an unknown group is a usage error" $? 2
  "$EXE" steps no_such_defect >> "$OUT/shadow-usage.txt" 2>&1
  want_rc "test_shadow.exe with an unknown defect is a usage error" $? 2
  "$EXE" mn w1_wide >> "$OUT/shadow-usage.txt" 2>&1
  want_rc "test_shadow.exe mn with a defect is a usage error" $? 2
  "$GENX" >> "$OUT/shadow-usage.txt" 2>&1
  want_rc "gen_shadow.exe without arguments is a usage error" $? 2
}

LINT=tools/lockstep/lint.sh
TOP=tt_um_hgdfub_protoemu
MACRO_VIEWS=(test/rtl/lint/views/RM_IHPSG13_1P_256x16_c2_bm_bist.v test/rtl/lint/views/RM_IHPSG13_1P_512x16_c2_bm_bist.v)
step_gen() {
  local d=out/shadow x log rc res n
  rm -rf "$d"
  "$GENX" "$d" > "$OUT/shadow-gen.txt" 2>&1
  want_rc "gen_shadow.exe $d" $? 0
  for x in x000 x111; do
    log="$OUT/shadow-lint-$x.txt"
    [ -f "$d/$x/protoemu_chip.v" ] || { bad "lint $x: $d/$x/protoemu_chip.v not written"; continue; }
    n=$((2 + ${#MACRO_VIEWS[@]}))
    bash "$LINT" --top-module "$TOP" "tt/src/$TOP.v" "$d/$x/protoemu_chip.v" "${MACRO_VIEWS[@]}" > "$log" 2>&1
    rc=$?
    res=$(tail -n 1 "$log")
    if [ $rc -eq 0 ] && [[ $res == "LINT RESULT PASS ($n sources, "* ]]; then
      good "product lint of the $x chip (tt/src wrapper + $d/$x/protoemu_chip.v + port views): $res"
    else
      bad "product lint of the $x chip: rc=$rc '$res': $(grep -m3 -E '^%(Warning|Error)|^lint: ' "$log" | sed 's|/work/[^ ]*/src/||' | tr '\n' ';' | cut -c1-300)"
    fi
  done
  for x in hier001 hier111; do
    if [ -s "$d/$x/protoemu_chip_hier.v" ]; then
      good "$x view written: $(grep -c '^module ' "$d/$x/protoemu_chip_hier.v") modules: $(grep -oE '^module [a-z_0-9]+' "$d/$x/protoemu_chip_hier.v" | cut -d' ' -f2 | tr '\n' ' ')"
    else bad "$x view not written"; fi
  done
  (cd "$d" && find . -name '*.v' | LC_ALL=C sort | xargs sha256sum) >> "$OUT/shadow-gen.txt"
}

step_lfsm() {
  local d=out/shadow x want n nk f
  for x in x000:0 x111:12 hier001:4 hier111:12; do
    want=${x#*:} x=${x%%:*}
    f=$d/$x/protoemu_chip.v
    [ -f "$f" ] || f=$d/$x/protoemu_chip_hier.v
    [ -f "$f" ] || { bad "fsm attribute $x: no view under $d/$x (run the gen step first)"; continue; }
    n=$(grep -c 'fsm_encoding' "$f")
    # Hardcaml writes the attribute on its own line just before the declaration: count the pairs (attribute line,
    # next line = the 3-bit reg declaration of a K register)
    nk=$(awk 'p && /reg \[2:0\] [^ ;]*core[0-9]_shd_[0-3]_k;/ {k++} {p = /fsm_encoding *= *"none"/} END {print k + 0}' "$f")
    if [ "$n" = "$want" ] && [ "$nk" = "$want" ]; then
      good "fsm attribute $x: $n lines with fsm_encoding, $nk of them on a K register (required $want)"
    else
      bad "fsm attribute $x: $n lines with fsm_encoding, $nk on a K register (required $want each): $(grep -m2 'fsm_encoding' "$f" | tr '\n' ';' | cut -c1-200)"
    fi
  done
}

STEPS=("$@")
[ ${#STEPS[@]} -gt 0 ] || STEPS=(build groups planted usage gen lgroups lplanted lusage lfsm)
for s in "${STEPS[@]}"; do
  case $s in
    build|groups|planted|usage|gen|lgroups|lplanted|lusage|lfsm) note "---- shadow step $s"; "step_$s" ;;
    *) note "unknown step $s"; echo "SUMMARY ok=$ok wrong=$((wrong + 1)) (unknown step $s)"; exit 2 ;;
  esac
done
echo "SUMMARY ok=$ok wrong=$wrong"
[ $wrong -eq 0 ]

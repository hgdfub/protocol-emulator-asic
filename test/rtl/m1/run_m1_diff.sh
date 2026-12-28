#!/usr/bin/env bash
# M1 (a): stand-in vs IHP behavioural model, four-state random differential simulation on the TT
# iverilog (tb_m1_diff.v). Contract (hw/README.md section 7):
#   usage: run_m1_diff.sh GEN_DIR MODELS_DIR OUT_DIR
#     GEN_DIR    output of `gen.exe test GEN_DIR` (m1/standin_*.v, m1/macro_*.v)
#     MODELS_DIR the IHP models (test/models): RM_IHPSG13_1P_core_behavioral_bm_bist.v and the
#                256x16 / 512x16 wrappers; compiled with -DFUNCTIONAL
#     OUT_DIR    per-case logs <case>.txt
#   Cases and their required outcome:
#     PASS  every seed: vvp rc 0 and the last verdict line "M1DIFF PASS"
#     FAIL  the run ends with "M1DIFF FAIL" and printed at least one "M1DIFF MISMATCH"
#     PWRUP (W4-A fix) the run ends with "M1DIFF FAIL" and printed "M1DIFF MISMATCH power-up ..." (a stand-in
#           whose DOUT powers up known; hand-written planted stand-ins in test/rtl/m1/neg, given by path)
#     STOP  (A_DLY = 0) vvp -N ends with rc != 0 at the model's own check: the log has one of the
#           model's two A_DLY errors ("A_DLY must be tied to 1'b1", "A_DLY must remain 1'b1"; which one
#           fires first is a scheduling detail) and no "M1DIFF PASS"
#   One line "OK|WRONG m1diff <case> ..." per case and seed, then "M1DIFF SUMMARY ok=N wrong=M";
#   exit 0 iff wrong = 0, else 1; usage error 2.
#   M1_SELFTEST=1 requires PASS of the planted case prog_ren_no_hold (the harness must then exit 1).
#   M1_N = cycles per run (default 100000).
set -u
[ $# -eq 3 ] || { echo "usage: run_m1_diff.sh GEN_DIR MODELS_DIR OUT_DIR" >&2; exit 2; }
GEN=$1 MODELS=$2 OUT=$3
HERE=$(cd "$(dirname "$0")" && pwd)
DLY_STOP="A_DLY must (be tied to|remain) 1'b1"
mkdir -p "$OUT"
ok=0 wrong=0
note() { echo "$*"; }
verdict() { if [ "$1" = OK ]; then ok=$((ok + 1)); else wrong=$((wrong + 1)); fi; note "$1 m1diff $2"; }

models_for() { # aw
  local w; [ "$1" = 8 ] && w=256x16 || w=512x16
  echo "$MODELS/RM_IHPSG13_1P_core_behavioral_bm_bist.v $MODELS/RM_IHPSG13_1P_${w}_c2_bm_bist.v"
}

m1_case() { # name standin macro aw want seeds...
  local name=$1 st=$2 mc=$3 aw=$4 want=$5; shift 5
  local log=$OUT/$name.txt vvp=$OUT/$name.vvp seed rc line stf mcf
  # a stand-in or macro given as an absolute path is used as is (planted files under test/rtl/m1/neg)
  case $st in /*) stf=$st ;; *) stf=$GEN/m1/$st.v ;; esac
  case $mc in /*) mcf=$mc ;; *) mcf=$GEN/m1/$mc.v ;; esac
  for f in "$stf" "$mcf"; do
    [ -f "$f" ] || { verdict WRONG "$name: $f missing"; return; }
  done
  # shellcheck disable=SC2046
  if ! iverilog -g2005 -DFUNCTIONAL -Ptb_m1_diff.AW="$aw" -o "$vvp" "$HERE/tb_m1_diff.v" \
      "$stf" "$mcf" $(models_for "$aw") > "$log" 2>&1; then
    verdict WRONG "$name: compile failed ($(tail -n 1 "$log"))"; return
  fi
  for seed in "$@"; do
    : > "$log.run"
    vvp -N "$vvp" +seed="$seed" +n="${M1_N:-100000}" > "$log.run" 2>&1
    rc=$?
    cat "$log.run" >> "$log"
    line=$(grep -E '^M1DIFF (PASS|FAIL)' "$log.run" | tail -n 1)
    case $want in
      PASS)
        if [ $rc -eq 0 ] && [ "$line" = "M1DIFF PASS" ]; then
          verdict OK "$name seed $seed: $(grep -E '^M1DIFF AW' "$log.run" | tail -n 1)"
        else verdict WRONG "$name seed $seed: rc=$rc '$line' (required PASS)"; fi ;;
      FAIL)
        if [[ "$line" == "M1DIFF FAIL"* ]] && grep -q '^M1DIFF MISMATCH' "$log.run"; then
          verdict OK "$name seed $seed: red as required: $(grep -m1 '^M1DIFF MISMATCH' "$log.run")"
        else verdict WRONG "$name seed $seed: rc=$rc '$line' (required FAIL with a mismatch)"; fi ;;
      PWRUP)
        if [[ "$line" == "M1DIFF FAIL"* ]] && grep -q '^M1DIFF MISMATCH power-up' "$log.run"; then
          verdict OK "$name seed $seed: red as required: $(grep -m1 '^M1DIFF MISMATCH power-up' "$log.run")"
        else verdict WRONG "$name seed $seed: rc=$rc '$line' (required FAIL with a power-up mismatch)"; fi ;;
      STOP)
        if [ $rc -ne 0 ] && grep -qE "$DLY_STOP" "$log.run" && ! grep -q '^M1DIFF PASS' "$log.run"; then
          verdict OK "$name seed $seed: red as required (rc=$rc): $(grep -m1 -E "$DLY_STOP" "$log.run" | sed 's/^ *//')"
        else verdict WRONG "$name seed $seed: rc=$rc '$line' (required the model's A_DLY stop)"; fi ;;
      *) verdict WRONG "$name seed $seed: unknown required outcome $want" ;;
    esac
    rm -f "$log.run"
  done
}

iverilog -V 2>&1 | head -n 1
want_rnh=FAIL
[ "${M1_SELFTEST:-0}" = 1 ] && want_rnh=PASS
m1_case prog_good            standin_prog_good             macro_prog_good 8 PASS 1 2 3
m1_case rec_good             standin_rec_good              macro_rec_good  9 PASS 1 2 3
m1_case prog_pwr0            "$HERE/neg/standin_prog_pwr0.v" macro_prog_good 8 PWRUP 1 2 3
m1_case rec_pwr0             "$HERE/neg/standin_rec_pwr0.v"  macro_rec_good  9 PWRUP 1 2 3
m1_case prog_comb_read       standin_prog_comb_read        macro_prog_good 8 FAIL 1
m1_case prog_ren_no_hold     standin_prog_ren_no_hold      macro_prog_good 8 "$want_rnh" 1
m1_case prog_no_write_through standin_prog_no_write_through macro_prog_good 8 FAIL 1
m1_case rec_comb_read        standin_rec_comb_read         macro_rec_good  9 FAIL 1
m1_case rec_ren_no_hold      standin_rec_ren_no_hold       macro_rec_good  9 FAIL 1
m1_case rec_no_write_through standin_rec_no_write_through  macro_rec_good  9 FAIL 1
m1_case prog_macro_bm0       standin_prog_good             macro_prog_bm0  8 FAIL 1
m1_case rec_macro_bm0        standin_rec_good              macro_rec_bm0   9 FAIL 1
m1_case prog_macro_dly0      standin_prog_good             macro_prog_dly0 8 STOP 1
m1_case rec_macro_dly0       standin_rec_good              macro_rec_dly0  9 STOP 1
note "M1DIFF SUMMARY ok=$ok wrong=$wrong"
[ $wrong -eq 0 ]

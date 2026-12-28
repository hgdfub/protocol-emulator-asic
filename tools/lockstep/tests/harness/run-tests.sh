#!/usr/bin/env bash
# Tests of the lockstep harness (W4-C; tools/lockstep/README.md section H.9). Runs inside protoemu-hdl:w1-locked
# from the root of a tree holding dune-project, model/src, tools/modelrun, tools/ditto, hw and tools/lockstep.
# One line "OK <case> ..." or "WRONG <case> ..." per case; last line "LOCKSTEP-TESTS SUMMARY ok=N wrong=M";
# exit 0 iff M = 0, else 1. Logs in $W (default _work/lockstep-tests).
#   LOCKSTEP_SELFTEST=1: build, then only the case "selftest-inverted" whose expectation is inverted on
#   purpose; the script must then exit 1 (the runner's own red test; case 00 of a normal run checks it).
set -u
ROOT=$(pwd)
W=${W:-$ROOT/_work/lockstep-tests}
mkdir -p "$W" || exit 2
export DUNE_CACHE=disabled
LS=$ROOT/_build/default/tools/lockstep/bin/lockstep.exe
UT=$ROOT/_build/default/tools/lockstep/tests/harness/test_lockstep.exe
GS=$ROOT/_build/default/tools/lockstep/tests/harness/gen_stims.exe
DC=$ROOT/_build/default/tools/ditto/ditto_cli.exe
FX=$ROOT/tools/modelrun/test/fixtures
SC=$ROOT/tools/ditto/scenarios
ok=0 wrong=0
pass() { ok=$((ok + 1)); echo "OK $*"; }
fail() { wrong=$((wrong + 1)); echo "WRONG $*"; }
summary() { echo "LOCKSTEP-TESTS SUMMARY ok=$ok wrong=$wrong"; [ "$wrong" = 0 ] && exit 0; exit 1; }

# case NAME EXIT RESULT-PREFIX GREP -- CMD...  : CMD's exit status must be EXIT, its last line must start with
# RESULT-PREFIX, and (unless GREP is "-") its output must contain the fixed string GREP.
case_() {
  local name=$1 want=$2 prefix=$3 pat=$4; shift 5
  local log=$W/$name.log
  "$@" > "$log" 2>&1
  local rc=$? last
  last=$(tail -n 1 "$log")
  if [ "$rc" != "$want" ]; then fail "$name: exit $rc, want $want; last line: $last"; return; fi
  case "$last" in "$prefix"*) ;; *) fail "$name: last line '$last' does not start with '$prefix'"; return ;; esac
  if [ "$pat" != "-" ] && ! grep -qF -- "$pat" "$log"; then fail "$name: output lacks '$pat'; last line: $last"; return; fi
  pass "$name: $last"
}
# item ITEM: the first-mismatch block names ITEM
item() { printf 'item=%s model=' "$1"; }

echo "== build"
if dune build ./tools/lockstep/bin/lockstep.exe ./tools/lockstep/tests/harness/test_lockstep.exe \
     ./tools/lockstep/tests/harness/gen_stims.exe ./tools/ditto/ditto_cli.exe > "$W/build.log" 2>&1; then
  pass "build"
else
  fail "build (see build.log)"; tail -n 30 "$W/build.log"
fi

if [ "${LOCKSTEP_SELFTEST:-0}" = 1 ]; then
  "$GS" "$W" > "$W/gen.log" 2>&1
  # inverted on purpose: the good baseline is expected to MISMATCH
  case_ selftest-inverted 1 "RESULT MISMATCH" - -- "$LS" run "$W/fifo3.stim" --rtl model
  summary
fi

echo "== 00 the runner's own red test"
LOCKSTEP_SELFTEST=1 W=$W/selftest bash "$0" > "$W/selftest.log" 2>&1
src=$?
if [ "$src" = 1 ] && grep -q '^WRONG selftest-inverted' "$W/selftest.log" && grep -q 'LOCKSTEP-TESTS SUMMARY ok=[0-9]* wrong=[1-9]' "$W/selftest.log"; then
  pass "00-runner-exits-nonzero-on-failure: inner run exit $src"
else
  fail "00-runner-exits-nonzero-on-failure: inner run exit $src"
fi

echo "== unit tests"
"$UT" "$W" > "$W/unit.log" 2>&1
urc=$?
grep -E '^(WRONG|UNIT SUMMARY)' "$W/unit.log"
if [ "$urc" = 0 ] && grep -q '^UNIT SUMMARY ok=[1-9][0-9]* wrong=0$' "$W/unit.log"; then pass "unit: $(tail -n 1 "$W/unit.log")"
else fail "unit: exit $urc, $(grep '^UNIT SUMMARY' "$W/unit.log" || echo 'no UNIT SUMMARY')"; fi

echo "== names"
n=$("$LS" names 2>&1 | wc -l)
if [ "$n" = 346 ]; then pass "names: 346 lines"; else fail "names: $n lines, want 346"; fi

echo "== converters"
conv() { # conv NAME KIND IN [ARGS...]
  local name=$1 kind=$2 in=$3; shift 3
  if "$LS" convert "$kind" "$in" "$W/$name.stim" "$@" > "$W/conv-$name.log" 2>&1 && grep -q '^CONVERT OK' "$W/conv-$name.log"; then
    pass "convert-$name: $(tail -n 1 "$W/conv-$name.log")"
  else fail "convert-$name: $(tail -n 1 "$W/conv-$name.log")"; fi
}
for f in drive20 drive25 pulse20 pulse25 turnaround turnaround_mid opcycles export reject hosterr; do conv "$f" modelrun "$FX/$f.txt"; done
for f in pin_open_drain pin_readback pin_setx pin_listen oe_fall; do conv "$f" modelrun "$SC/$f.txt"; done
conv drive20-low3 modelrun "$FX/drive20.txt" --low 3
python3 "$SC/gen_stress.py" --seed 8 --cycles 20000 --hexdir "$SC" > "$W/stress.txt" 2> "$W/stress-gen.log" || fail "stress-gen"
conv stress modelrun "$W/stress.txt"
"$DC" record "$FX/drive20.txt" "$W/drive20.trace" --gap 1 > "$W/ditto-drive20.log" 2>&1 || fail "ditto-record drive20"
conv drive20-ditto ditto "$W/drive20.trace"
"$DC" record "$SC/pin_readback.txt" "$W/pin_readback.trace" > "$W/ditto-readback.log" 2>&1 || fail "ditto-record pin_readback"
conv readback-ditto ditto "$W/pin_readback.trace"
if "$LS" convert modelrun "$FX/notmodelled.txt" "$W/x.stim" --build fifo_depth=7 > "$W/conv-badbuild.log" 2>&1; then
  fail "convert-bad-build accepted"
else
  if grep -q '^CONVERT ERROR' "$W/conv-badbuild.log"; then pass "convert-bad-build: $(tail -n 1 "$W/conv-badbuild.log")"; else fail "convert-bad-build: no CONVERT ERROR line"; fi
fi
"$GS" "$W" > "$W/gen.log" 2>&1 && grep -q '^GEN_STIMS OK' "$W/gen.log" && pass "gen-stims: $(tail -n 1 "$W/gen.log")" || fail "gen-stims: $(tail -n 1 "$W/gen.log")"
meta() { awk -v n="$1" -v k="$2" '$1 == n && $2 == k { print $3 }' "$W/meta.txt" 2>/dev/null; }
S=$(meta dout start_row); S=${S:-0}
WR=$(meta fifo3 wreg_row); WR=${WR:-0}
MR=$(meta midreset reset_row); MR=${MR:-0}
R0=$(meta dout refetch_row); R0=${R0:-0}
R2=$(meta midreset refetch2_row); R2=${R2:-0}
MV=$(meta mv mv_rows); MV=${MV:-0}

echo "== good baselines (--rtl model)"
for f in drive20 drive25 pulse20 pulse25 turnaround turnaround_mid opcycles export reject pin_open_drain pin_readback pin_setx pin_listen oe_fall drive20-low3 stress drive20-ditto readback-ditto fifo3 nco dout midreset mv; do
  case_ "base-$f" 0 "RESULT 0 mismatches" "SELFCHECK PASS" -- "$LS" run "$W/$f.stim" --rtl model
done
"$LS" mapping 2>/dev/null | sed 's/^core1\.ACC acc_as_r core1_nco_r$/core1.ACC signed core1_acc/' > "$W/map-acc-signed.txt"
if grep -q '^core1.ACC signed core1_acc$' "$W/map-acc-signed.txt"; then pass "map-acc-signed made"; else fail "map-acc-signed: row not found"; fi
case_ base-nco-acc-signed 0 "RESULT 0 mismatches" "SELFCHECK PASS" -- "$LS" run "$W/nco.stim" --rtl model --mapping "$W/map-acc-signed.txt"
# 2026-11-21 (W4-D V2 core bench round 2, tools/lockstep/MAPPING.md introduction): the default ACC rows are signed
# core<n>_acc, so the line above finds the signed row in the default itself; the remaining-phase form (README H.5 5)
# keeps its cases through a mapping file with core1's row in that form
"$LS" mapping 2>/dev/null | sed 's/^core1\.ACC signed core1_acc$/core1.ACC acc_as_r core1_nco_r/' > "$W/map-acc-r.txt"
if grep -q '^core1.ACC acc_as_r core1_nco_r$' "$W/map-acc-r.txt"; then pass "map-acc-r made"; else fail "map-acc-r: row not found"; fi
case_ base-nco-acc-r 0 "RESULT 0 mismatches" "SELFCHECK PASS" -- "$LS" run "$W/nco.stim" --rtl model --mapping "$W/map-acc-r.txt"
case_ base-stress-seed2 0 "RESULT 0 mismatches" - -- "$LS" run "$W/stress.stim" --rtl model --seed 2

echo "== faults (each must be red as stated)"
F=$W/fifo3.stim
case_ f-dout-after-refetch 1 "RESULT MISMATCH" "$(item core0.DOUT)" -- "$LS" run "$W/dout.stim" --rtl model --fault "flip:prog_sram_0_standin_dout:3@$((S + 1))"
case_ f-dout-in-window 0 "RESULT 0 mismatches" - -- "$LS" run "$W/dout.stim" --rtl model --fault "flip:prog_sram_0_standin_dout:3@$((S - 5))"
case_ f-acc-r-256 1 "RESULT MISMATCH" "$(item core1.ACC)" -- "$LS" run "$W/nco.stim" --rtl model --mapping "$W/map-acc-r.txt" --fault "add:core1_nco_r:256@300-"
case_ f-acc-signed-256-default 1 "RESULT MISMATCH" "$(item core1.ACC)" -- "$LS" run "$W/nco.stim" --rtl model --fault "add:core1_acc:256@300-"
case_ f-acc-signed-256 1 "RESULT MISMATCH" "$(item core1.ACC)" -- "$LS" run "$W/nco.stim" --rtl model --mapping "$W/map-acc-signed.txt" --fault "add:core1_acc:256@300-"
case_ f-fifo-tail 1 "RESULT MISMATCH" "$(item core0.TXF.0)" -- "$LS" run "$F" --rtl model --fault fifo-tail:0:TXF
case_ f-map-swap 1 "RESULT MISMATCH" "$(item core0.X)" -- "$LS" run "$F" --rtl model --fault map-swap:core0.X:core0.Y
case_ f-extra-reg 2 "RESULT ERROR" "SELFCHECK problem register-unmapped core0_bogus" -- "$LS" run "$F" --rtl model --fault extra-reg:core0_bogus
case_ f-map-drop 2 "RESULT ERROR" "SELFCHECK problem item-unmapped core0.T" -- "$LS" run "$F" --rtl model --fault map-drop:core0.T
case_ f-rtl-build-fifo6 1 "RESULT MISMATCH" "$(item PARAM)" -- "$LS" run "$F" --rtl model --fault rtl-build:fifo_depth=6
case_ f-drop-op 1 "RESULT MISMATCH" "$(item core0.X)" -- "$LS" run "$F" --rtl model --fault "drop-op@$WR"
case_ f-v-flip 1 "RESULT MISMATCH" "$(item VIS_PREV)" -- "$LS" run "$F" --rtl model --fault v-flip:0@280
case_ f-scrub-addr 1 "RESULT MISMATCH" "$(item SCRUB.ADDR)" -- "$LS" run "$F" --rtl model --fault set:chip_scrub_addr:0@280
case_ f-port-addr 1 "RESULT MISMATCH" "$(item port.0.ADDR)" -- "$LS" run "$F" --rtl model --fault flip:prog0_addr:0@100
case_ f-mon-issue 1 "RESULT MISMATCH" "$(item mon.0.issue)" -- "$LS" run "$W/dout.stim" --rtl model --fault "flip:core0_issue:0@$((S + 2))"
case_ f-pc 1 "RESULT MISMATCH" "$(item pc.0)" -- "$LS" run "$W/dout.stim" --rtl model --fault "add:core0_pc:1@$((S + 5))"
case_ f-pad 1 "RESULT MISMATCH" "$(item pad.uio_out)" -- "$LS" run "$W/drive20.stim" --rtl model --fault flip:uio_out:0@270
case_ f-midreset-cycle 1 "RESULT MISMATCH" "$(item CYCLE)" -- "$LS" run "$W/midreset.stim" --rtl model --fault "flip:chip_cycle:0@$((MR + 10))"
case_ f-model-invalid-all 3 "RESULT INVALID" - -- "$LS" run "$F" --rtl model --fault model-invalid@0-
case_ f-model-invalid-mid 4 "RESULT MODEL-ONLY" - -- "$LS" run "$F" --rtl model --fault model-invalid@270-275
case_ f-hosterr 4 "RESULT MODEL-ONLY" - -- "$LS" run "$W/hosterr.stim" --rtl model
# f-shadowcheck, scope-shadowcheck: exit 3 INVALID before W6-C1 (W4 定3); W定2 (README H.5 rule 14) compares core0 in
# SHADOW with CHECK = 1: corrected after J1 measured exit 0 / exit 5 (docs/plans/w6-c1/raw/j1-20261201064614.txt NEW-T)
case_ f-shadowcheck 0 "RESULT 0 mismatches" - -- "$LS" run "$W/shadowcheck.stim" --rtl model
case_ f-model-set-shd 3 "RESULT INVALID" - -- "$LS" run "$F" --rtl model --fault model-set:core2.SHD.1.A:5@270
case_ f-model-x-dout 2 "RESULT ERROR" - -- "$LS" run "$W/dout.stim" --rtl model --fault "model-x:core0.DOUT@$((S + 5))"
case_ f-model-x-dout-window 0 "RESULT 0 mismatches" - -- "$LS" run "$W/dout.stim" --rtl model --fault "model-x:core0.DOUT@$((S - 5))"
case_ f-model-x-other 2 "RESULT ERROR" - -- "$LS" run "$F" --rtl model --fault model-x:core0.X@270
case_ f-model-drop 2 "RESULT ERROR" - -- "$LS" run "$F" --rtl model --fault model-drop:core1.SHD.0.K@270
"$LS" mapping 2>/dev/null | sed 's/^core0\.X node core0_x$/core0.X const0 -/' > "$W/map-const0.txt"
case_ f-mapping-const0 2 "RESULT ERROR" "SELFCHECK problem const0-not-allowed core0.X" -- "$LS" run "$F" --rtl model --mapping "$W/map-const0.txt"
printf 'lockstep stimulus 1\nperiod 20\nbuild fifo_depth=8 pkt_hw=7 latch_present=1 shd_present=1 init_rtl=1 follow_rtl=0 rec_depth_log2=9\nrows 1\n0 0 0000 -\n' > "$W/bad-row0.stim"
case_ f-bad-stimulus 2 "RESULT ERROR" "line 5" -- "$LS" run "$W/bad-row0.stim" --rtl model
case_ f-bad-fault 2 "RESULT ERROR" - -- "$LS" run "$F" --rtl model --fault nonsense:1
case_ f-fault-beyond-stimulus 2 "RESULT ERROR" "would never fire" -- "$LS" run "$F" --rtl model --fault v-flip:0@100000

echo "== W4-C fix (2026-11-19): X5/X7, export-name faults, M <> V, the stop row"
# lacks CASE TEXT: the output of an earlier case must not contain the fixed string TEXT
lacks() {
  if [ ! -s "$W/$1.log" ]; then fail "$1-lacks: no output of case $1"
  elif grep -qF -- "$2" "$W/$1.log"; then fail "$1-lacks: output has '$2'"
  else pass "$1-lacks: no '$2'"; fi
}
if [ "$MV" -ge 30 ]; then pass "mv-rows: $MV rows with M <> V in mv.stim"; else fail "mv-rows: $MV rows with M <> V in mv.stim, want >= 30"; fi
case_ f-x5-dout-x-after-refetch-row 2 "RESULT ERROR" "row $R0: X in core0.DOUT outside its window" -- "$LS" run "$W/dout.stim" --rtl model --fault "model-x:core0.DOUT@$R0"
case_ f-x5-dout-x-in-refetch-cycle 0 "RESULT 0 mismatches" - -- "$LS" run "$W/dout.stim" --rtl model --fault "model-x:core0.DOUT@$((R0 - 1))"
case_ f-x7-dout-x-after-midreset-refetch 2 "RESULT ERROR" "row $R2: X in core2.DOUT outside its window" -- "$LS" run "$W/midreset.stim" --rtl model --fault "model-x:core2.DOUT@$R2"
case_ f-n6-model-rename 2 "RESULT ERROR" "row 0: export list (rule 9): extra name core0.TXPH" -- "$LS" run "$F" --rtl model --fault model-rename:core0.TX_PH:core0.TXPH
case_ f-n7-model-add 2 "RESULT ERROR" "row 0: export list (rule 9): extra name core0.SPARE" -- "$LS" run "$F" --rtl model --fault model-add:core0.SPARE:0
case_ f-n9-model-dup 2 "RESULT ERROR" "row 270: export list (rule 9): duplicate name core0.X" -- "$LS" run "$F" --rtl model --fault model-dup:core0.X:21845@270
case_ f-model-add-beyond-stimulus 2 "RESULT ERROR" "would never fire" -- "$LS" run "$F" --rtl model --fault model-add:core0.SPARE:0@100000
# the INVALID row: core1.LEARN.VALID since W6-C4 (core0.LEARN.VALID is compared; J0 NEW-T, docs/plans/w6-c4/bm-runs.txt)
case_ f-stoprow-invalid 3 "RESULT INVALID" "STOP-ROW row=270 cycle=" -- "$LS" run "$F" --rtl model --fault model-set:core1.LEARN.VALID:1@270
lacks f-stoprow-invalid "FIRST-MISMATCH"
lacks f-model-set-shd "FIRST-MISMATCH"
lacks f-shadowcheck "FIRST-MISMATCH"

echo "== W4-C scope step (2026-11-19): --scope D (README H.10), never fired (H.6), register-array FIFO (MAPPING.md 3)"
NF=$(awk '$1 == "rows" { print $2; exit }' "$F" 2>/dev/null); NF=${NF:-0}
LO_HEAD="scope=D left_out=168 left_out_names=pad.uo_out,pad.uio_out,pad.uio_oe,CYCLE,VIS_PREV,"
for f in fifo3 nco dout midreset mv drive20 stress pin_readback; do
  case_ "scope-base-$f" 5 "RESULT scope=D 0 mismatches in the compared subset (" "$LO_HEAD" -- "$LS" run "$W/$f.stim" --rtl model --scope D
done
lacks scope-base-fifo3 "RESULT 0 mismatches"
lacks scope-base-stress "RESULT 0 mismatches"
case_ scope-option-first 5 "RESULT scope=D 0 mismatches in the compared subset (" "; 168 items left out; not a full V2 result)" -- "$LS" run --scope D "$F" --rtl model
case_ scope-counts 5 "RESULT scope=D 0 mismatches" " scope=D left_out_items=168 left_out_compares=" -- "$LS" run "$F" --rtl model --scope D
case_ scope-left-out-cycle 5 "RESULT scope=D 0 mismatches" - -- "$LS" run "$F" --rtl model --scope D --fault flip:chip_cycle:0@280
case_ scope-left-out-pad 5 "RESULT scope=D 0 mismatches" - -- "$LS" run "$W/drive20.stim" --rtl model --scope D --fault flip:uio_out:0@270
case_ scope-left-out-acc 5 "RESULT scope=D 0 mismatches" - -- "$LS" run "$W/nco.stim" --rtl model --scope D --fault "add:core1_acc:256@300-"
case_ scope-left-out-acc-r 5 "RESULT scope=D 0 mismatches" - -- "$LS" run "$W/nco.stim" --rtl model --mapping "$W/map-acc-r.txt" --scope D --fault "add:core1_nco_r:256@300-"
case_ scope-compared-y 1 "RESULT scope=D MISMATCH (first at row 280" "$(item core0.Y)" -- "$LS" run "$F" --rtl model --scope D --fault flip:core0_y:0@280
case_ scope-compared-evt 1 "RESULT scope=D MISMATCH" "$(item EVT)" -- "$LS" run "$F" --rtl model --scope D --fault flip:chip_evt:0@280
case_ scope-compared-fifo 1 "RESULT scope=D MISMATCH" "$(item core0.TXF.0)" -- "$LS" run "$F" --rtl model --scope D --fault fifo-tail:0:TXF
case_ scope-compared-issue 1 "RESULT scope=D MISMATCH" "$(item mon.0.issue)" -- "$LS" run "$W/dout.stim" --rtl model --scope D --fault "flip:core0_issue:0@$((S + 2))"
case_ scope-model-x-left-out 2 "RESULT scope=D ERROR: row 280: X in CYCLE" - -- "$LS" run "$F" --rtl model --scope D --fault model-x:CYCLE@280
case_ scope-model-drop-left-out 2 "RESULT scope=D ERROR: row 280: export list (rule 9): missing name core0.TX_PH" - -- "$LS" run "$F" --rtl model --scope D --fault model-drop:core0.TX_PH@280
case_ scope-shadowcheck 5 "RESULT scope=D 0 mismatches in the compared subset (" - -- "$LS" run "$W/shadowcheck.stim" --rtl model --scope D
case_ scope-model-only 4 "RESULT scope=D MODEL-ONLY from cycle" - -- "$LS" run "$F" --rtl model --scope D --fault model-invalid@270-275
case_ scope-hosterr 4 "RESULT scope=D MODEL-ONLY from cycle" - -- "$LS" run "$W/hosterr.stim" --rtl model --scope D
case_ scope-zero-compared 3 "RESULT scope=D INVALID: 0 compared rows (rule 12)" - -- "$LS" run "$F" --rtl model --scope D --fault model-invalid@0-
case_ scope-bad-value 2 "RESULT ERROR: --scope must be D (got E)" - -- "$LS" run "$F" --rtl model --scope E
case_ scope-bad-stimulus 2 "RESULT scope=D ERROR: stimulus" "line 5" -- "$LS" run "$W/bad-row0.stim" --rtl model --scope D
case_ scope-bad-fault 2 "RESULT scope=D ERROR: bad --fault" - -- "$LS" run "$F" --rtl model --scope D --fault nonsense:1
case_ scope-bad-option 2 "RESULT scope=D ERROR" - -- "$LS" run "$F" --rtl model --scope D --no-such-option
case_ scope-bad-mapping 2 "RESULT scope=D ERROR: --mapping" - -- "$LS" run "$F" --rtl model --scope D --mapping "$W/no-such-mapping.txt"
case_ scope-beyond-stimulus 2 "RESULT scope=D ERROR: fault v-flip:0@100000: row 100000 is beyond the stimulus" - -- "$LS" run "$F" --rtl model --scope D --fault v-flip:0@100000
case_ scope-selfcheck-model 0 "SELFCHECK PASS" - -- "$LS" selfcheck --rtl model --scope D
"$LS" mapping 2>/dev/null | grep -v -e '^CYCLE ' -e '^core1\.TX_PH ' -e '^pad\.uio_oe ' > "$W/map-no-left-out.txt"
case_ scope-selfcheck-rows-optional 0 "SELFCHECK PASS" - -- "$LS" selfcheck --rtl model --scope D --mapping "$W/map-no-left-out.txt"
case_ selfcheck-rows-optional-full 1 "SELFCHECK FAIL 3 problems" "SELFCHECK problem item-unmapped CYCLE" -- "$LS" selfcheck --rtl model --mapping "$W/map-no-left-out.txt"
case_ scope-run-rows-optional 5 "RESULT scope=D 0 mismatches" "SELFCHECK PASS" -- "$LS" run "$F" --rtl model --scope D --mapping "$W/map-no-left-out.txt"
case_ scope-selfcheck-compared-required 1 "SELFCHECK FAIL" "SELFCHECK problem item-unmapped core0.T" -- "$LS" selfcheck --rtl model --scope D --fault map-drop:core0.T
case_ scope-selfcheck-bad-mapping 2 "RESULT scope=D ERROR: --mapping" - -- "$LS" selfcheck --rtl model --scope D --mapping "$W/no-such-mapping.txt"
case_ scope-list 0 "SCOPE D compared=226 left_out=168" "left-out core2.MODE" -- "$LS" scope D
nc=$(grep -c '^compared ' "$W/scope-list.log"); nl=$(grep -c '^left-out ' "$W/scope-list.log")
if [ "$nc" = 226 ] && [ "$nl" = 168 ] && [ "$(sed -n 1p "$W/scope-list.log")" = "left-out pad.uo_out" ] && grep -qx 'compared core1.TXF' "$W/scope-list.log" \
   && grep -qx 'compared EVT' "$W/scope-list.log" && grep -qx 'left-out OSEL_UIO.7' "$W/scope-list.log"; then
  pass "scope-list-lines: $nc compared, $nl left-out"
else fail "scope-list-lines: $nc compared, $nl left-out, first line '$(sed -n 1p "$W/scope-list.log")'"; fi
# never fired (ruling 13): the NL1 pattern (an absent FIFO entry), with and without --scope
case_ nf-dup-absent-entry 2 "RESULT ERROR: row $WR: fault model-dup:core1.TXF.6@$WR never fired: core1.TXF.6 is not in the export list (rule 9) the fault sees in any of its rows $WR-$WR" - -- "$LS" run "$F" --rtl model --fault "model-dup:core1.TXF.6@$WR"
lacks nf-dup-absent-entry "FIRST-MISMATCH"
case_ nf-x-absent-every-row 2 "RESULT ERROR: row $((NF - 1)): fault model-x:core0.BOGUS never fired: core0.BOGUS is not in the export list (rule 9) the fault sees in any of its rows 0-$((NF - 1))" - -- "$LS" run "$F" --rtl model --fault model-x:core0.BOGUS
case_ nf-two-faults 2 "RESULT ERROR: row $WR: fault model-set:core0.TXF.3:1@$WR never fired:" " (+1 more)" -- "$LS" run "$F" --rtl model --fault "model-set:core0.TXF.3:1@$WR" --fault "model-rename:core2.NOPE:core2.NOPE2@$WR"
case_ nf-set-present-same-value 0 "RESULT 0 mismatches" - -- "$LS" run "$F" --rtl model --fault "model-set:core0.TXF.0:4369@$WR-"
case_ nf-scope 2 "RESULT scope=D ERROR: row $WR: fault model-dup:core1.TXF.6@$WR never fired:" - -- "$LS" run "$F" --rtl model --scope D --fault "model-dup:core1.TXF.6@$WR"
# the register-array FIFO form
nreg=$("$LS" mapping 2>/dev/null | grep -c '^core[0-2]\.[TR]XF fifo core[0-2]_[tr]xf_mem_<k> core[0-2]_[tr]xf_rd$')
if [ "$nreg" = 6 ]; then pass "fifo-rows-register-form: 6 rows"; else fail "fifo-rows-register-form: $nreg rows, want 6"; fi
case_ fifo-flip-pattern 1 "RESULT MISMATCH" "$(item core0.TXF.0)" -- "$LS" run "$F" --rtl model --fault "flip:core0_txf_mem_<k>:0@$WR"
"$LS" mapping 2>/dev/null | sed 's/_mem_<k> /_mem /' > "$W/map-fifo-memory.txt"
case_ fifo-memory-form-base 0 "RESULT 0 mismatches" "SELFCHECK PASS" -- "$LS" run "$F" --rtl model --mapping "$W/map-fifo-memory.txt"
case_ fifo-memory-form-tail 1 "RESULT MISMATCH" "$(item core0.TXF.0)" -- "$LS" run "$F" --rtl model --mapping "$W/map-fifo-memory.txt" --fault fifo-tail:0:TXF
"$LS" mapping 2>/dev/null | sed 's/^core0\.X node core0_x$/core0.X node core0_x_<k>/' > "$W/map-k-node.txt"
case_ fifo-k-in-node 2 "RESULT ERROR: --mapping" "line" -- "$LS" run "$F" --rtl model --mapping "$W/map-k-node.txt"
"$LS" selfcheck --rtl cyclesim > "$W/selfcheck-cyclesim-d2.log" 2>&1
if grep -q '^SELFCHECK ' "$W/selfcheck-cyclesim-d2.log" && ! grep -E '^SELFCHECK problem .*(xf_mem|xf_rd|xf_count|_stalling|\.[TR]XF)' "$W/selfcheck-cyclesim-d2.log" > "$W/selfcheck-cyclesim-d2-fifo.txt"; then
  pass "selfcheck-cyclesim-d2-fifo: no problem of the FIFO rows or core<n>_stalling"
else fail "selfcheck-cyclesim-d2-fifo: $(head -n 3 "$W/selfcheck-cyclesim-d2-fifo.txt" | tr '\n' '|')"; fi

echo "== self-check and the Cyclesim side"
# W4-J (2026-11-22, ruling 39): "a side without OP ports" for the skeleton cases below is --rtl cyclesim with the default
# table whose input OP row names no port (map-noop.txt), no longer --rtl cyclesim-g1 (Stubs.Boundary); expectations unchanged
"$LS" mapping 2>/dev/null | sed "s/^input OP .*/input OP no_op_valid no_op_type no_op_addr no_op_data/" > "$W/map-noop.txt"
grep -q "^input OP no_op_valid " "$W/map-noop.txt" && pass "map-noop: the input OP row renamed" || fail "map-noop: no input OP row in the default table"
case_ selfcheck-model 0 "SELFCHECK PASS" - -- "$LS" selfcheck --rtl model
# FIFO_DEPTH of the RTL side's build (README H.5 6, amended after green1): the self-check under an rtl-build fault
case_ selfcheck-rtl-build-fifo6 0 "SELFCHECK PASS" - -- "$LS" selfcheck --rtl model --fault rtl-build:fifo_depth=6
case_ selfcheck-build6-rtl-build8 0 "SELFCHECK PASS" - -- "$LS" selfcheck --rtl model --build fifo_depth=6 --fault rtl-build:fifo_depth=8
# W4 chip V2 (2026-11-21, README H.6): the W4-A/D skeleton cases moved to --rtl cyclesim-g1 (Stubs.Boundary, the
# deprecated G1 wrapper without OP ports), expectations unchanged; --rtl cyclesim is the G2 boundary
case_ selfcheck-cyclesim-skeleton 1 "SELFCHECK FAIL" "SELFCHECK problem input-unresolved" -- "$LS" selfcheck --rtl cyclesim --mapping "$W/map-noop.txt"
# the default table on the G2 chip (after run r1, MAPPING.md section 4 item 5): exactly the 102 W4-F rows did not resolve
# while the engine was a stub. Engine V2 (2026-11-21, docs/plans/w4-f-v2/README.md 1.2): at an engine pin the default
# table self-checks PASS, item 5 is retired, a table with the W4-F rows const0 FAILs (const0-not-allowed)
case_ selfcheck-cyclesim-g2 0 "SELFCHECK PASS" - -- "$LS" selfcheck --rtl cyclesim
n_other=$(grep '^SELFCHECK problem' "$W/selfcheck-cyclesim-g2.log" | grep -Evc '^SELFCHECK problem node-unresolved core[0-2]\.(TXHOLD\.(VALID|VALUE|IDLE|F)|REQ\.(CRC_INIT|BE_RESET|PKT_TX_START|PKT_TX_END|OUTCRC)|CRC_OK|STUFF_ERR|PKT_EOP|BARE_EOP|NRZI_ST|STUFF_CNT|CRC_R|TX_PH|SLOT_CNT|CRC_P|END_P|RXBIT|TXCLS|SYNC_Z|PIDREG|RX_BITS|HB|CRC_BB|STF_PEND|STF_STK|ACC_L|SE0_CNT|EOPQ|RX_PH|LAST_JK): ')
if [ "$n_other" = 0 ]; then pass "selfcheck-cyclesim-g2-only-w4f: no problem other than the W4-F rows"; else fail "selfcheck-cyclesim-g2-only-w4f: $n_other other problems"; fi
"$LS" mapping 2>/dev/null | sed -E 's/^(core[0-2]\.(TXHOLD\.(VALID|VALUE|IDLE|F)|REQ\.(CRC_INIT|BE_RESET|PKT_TX_START|PKT_TX_END|OUTCRC)|CRC_OK|STUFF_ERR|PKT_EOP|BARE_EOP|NRZI_ST|STUFF_CNT|CRC_R|TX_PH|SLOT_CNT|CRC_P|END_P|RXBIT|TXCLS|SYNC_Z|PIDREG|RX_BITS|HB|CRC_BB|STF_PEND|STF_STK|ACC_L|SE0_CNT|EOPQ|RX_PH|LAST_JK)) node .*/\1 const0 -/' > "$W/map-w4f-const0.txt"
case_ selfcheck-cyclesim-g2-w4f 1 "SELFCHECK FAIL" "SELFCHECK problem const0-not-allowed core2.LAST_JK" -- "$LS" selfcheck --rtl cyclesim --mapping "$W/map-w4f-const0.txt"
lacks selfcheck-cyclesim-g2-w4f "SELFCHECK PASS"
case_ selfcheck-model-w4f 1 "SELFCHECK FAIL" "SELFCHECK problem const0-not-allowed core2.LAST_JK" -- "$LS" selfcheck --rtl model --mapping "$W/map-w4f-const0.txt"
# expected red: the W4-A skeleton has no state, no PCs and no OP ports (README H.6); G1 wrapper: no OP ports
case_ cyclesim-skeleton-run 2 "RESULT ERROR" "FIRST-MISMATCH" -- "$LS" run "$W/drive20.stim" --rtl cyclesim --mapping "$W/map-noop.txt"

echo "== W4 checker fixes (2026-11-21): refused faults (README H.6, H.7; rulings 18 and 19)"
RB="fault rtl-build:fifo_depth=6: rtl-build is for --rtl model only (README H.6); the cyclesim side is not rebuilt"
NN="is not a node of the"
case_ chk-cs-rtl-build-selfcheck 2 "RESULT ERROR: $RB" - -- "$LS" selfcheck --rtl cyclesim --fault rtl-build:fifo_depth=6
lacks chk-cs-rtl-build-selfcheck "SELFCHECK"
case_ chk-cs-rtl-build-selfcheck-scope 2 "RESULT scope=D ERROR: $RB" - -- "$LS" selfcheck --rtl cyclesim --scope D --fault rtl-build:fifo_depth=6
case_ chk-cs-rtl-build-run 2 "RESULT ERROR: $RB" "COUNTS compared_cycles=0 model_only_cycles=0 items_total=0" -- "$LS" run "$F" --rtl cyclesim --fault rtl-build:fifo_depth=6
lacks chk-cs-rtl-build-run "SELFCHECK"
case_ chk-cs-rtl-build-run-scope 2 "RESULT scope=D ERROR: $RB" " scope=D left_out_items=168 left_out_compares=0" -- "$LS" run "$F" --rtl cyclesim --scope D --fault rtl-build:fifo_depth=6
case_ chk-node-mem6-scope 2 "RESULT scope=D ERROR: fault flip:core1_txf_mem_6:0@$WR: core1_txf_mem_6 $NN model side; it would never act (README H.6)" - -- "$LS" run "$F" --rtl model --scope D --fault rtl-build:fifo_depth=6 --fault "flip:core1_txf_mem_6:0@$WR"
lacks chk-node-mem6-scope "SELFCHECK"
case_ chk-node-bogus-full 2 "RESULT ERROR: fault add:core0_bogus:1: core0_bogus $NN model side; it would never act (README H.6)" "COUNTS compared_cycles=0" -- "$LS" run "$F" --rtl model --fault add:core0_bogus:1
case_ chk-node-selfcheck 2 "RESULT ERROR: fault set:core0_bogus:5: core0_bogus $NN model side; it would never act (README H.6)" - -- "$LS" selfcheck --rtl model --fault set:core0_bogus:5
lacks chk-node-selfcheck "SELFCHECK"
case_ chk-node-cyclesim 2 "RESULT ERROR: fault flip:core0_bogus_q:0: core0_bogus_q $NN cyclesim side; it would never act (README H.6)" - -- "$LS" run "$F" --rtl cyclesim --fault flip:core0_bogus_q:0
# controls: not refused (the self-check runs as before)
case_ chk-node-present-selfcheck 0 "SELFCHECK PASS" - -- "$LS" selfcheck --rtl model --fault rtl-build:fifo_depth=6 --fault "flip:core1_txf_mem_5:0"
case_ chk-cs-pattern-selfcheck 1 "SELFCHECK FAIL" - -- "$LS" selfcheck --rtl cyclesim --mapping "$W/map-noop.txt" --fault "flip:core0_txf_mem_<k>:0"
case_ chk-cs-pattern-selfcheck-g2 0 "SELFCHECK PASS" - -- "$LS" selfcheck --rtl cyclesim --fault "flip:core0_txf_mem_<k>:0"
case_ chk-cs-no-fault-selfcheck 1 "SELFCHECK FAIL" - -- "$LS" selfcheck --rtl cyclesim --mapping "$W/map-noop.txt"
case_ chk-cs-no-fault-selfcheck-g2 0 "SELFCHECK PASS" - -- "$LS" selfcheck --rtl cyclesim
case_ cyclesim-g1-cov-design 2 "RESULT ERROR: --coverage under --rtl cyclesim-g1 needs --cov-design ID" - -- "$LS" run "$W/drive20.stim" --rtl cyclesim-g1 --coverage "$W/g1.cov" --cov-model x
case_ rtl-unknown-side 2 "RESULT ERROR: --rtl must be model, cyclesim, cyclesim-g1 or verilator (got \"cyclesim-g2\")" - -- "$LS" selfcheck --rtl cyclesim-g2

echo "== W4 checker fixes 2 (2026-11-21): the first model-only row (README H.7, ruling 37); dout_preset (H.2, H.6, ruling 38)"
# hosterr.txt: the erroneous OP is row 265 (cycle 262), the first model-only row 266 (cycle 263)
case_ chk2-hosterr-first-row 4 "RESULT MODEL-ONLY from cycle 263 (row 266): " "(host error in row 265, cycle 262: pre items compared, export X); 266 cycles compared, 37 model-only" -- "$LS" run "$W/hosterr.stim" --rtl model
case_ chk2-scope-hosterr-first-row 4 "RESULT scope=D MODEL-ONLY from cycle 263 (row 266): " - -- "$LS" run "$W/hosterr.stim" --rtl model --scope D
sed '/^rows /i dout_preset C701' "$W/drive20.stim" > "$W/preset.stim"
sed '/^rows /i dout_preset 701' "$W/drive20.stim" > "$W/preset-bad.stim"
if grep -qx 'dout_preset C701' "$W/preset.stim" && grep -qx 'dout_preset 701' "$W/preset-bad.stim"; then pass "chk2-preset-stims made"
else fail "chk2-preset-stims: no dout_preset line"; fi
case_ chk2-preset-model 0 "RESULT 0 mismatches" " faults=none dout_preset=C701" -- "$LS" run "$W/preset.stim" --rtl model
case_ chk2-preset-bad 2 "RESULT ERROR: stimulus $W/preset-bad.stim: line " "dout_preset" -- "$LS" run "$W/preset-bad.stim" --rtl model
# lockstep.exe passes the stimulus's preset to the Cyclesim side: with the model's DOUT set to 0xC701 (= 50945) in
# row 0, the side's DOUT register (no reset, hw/README.md 3.4) equals it only under the preset. While the engine was a
# stub (pins up to 7185c30) the run was RESULT ERROR (the default table's self-check failed on the G2 chip) and printed
# its first mismatch, row 0, for information (README H.6). Engine V2 (2026-11-21, docs/plans/w4-f-v2/README.md 1.2):
# at an engine pin the self-check passes, so the run itself is the verdict: 0 mismatches under the preset, a MISMATCH
# at row 0 on core0.DOUT without it.
case_ chk2-cs-preset-dout 0 "RESULT 0 mismatches" " dout_preset=C701" -- "$LS" run "$W/preset.stim" --rtl cyclesim --fault "model-set:core0.DOUT:50945@0"
lacks chk2-cs-preset-dout "item=core0.DOUT "
case_ chk2-cs-no-preset-dout 1 "RESULT MISMATCH" "MISMATCH row=0 cycle=rst item=core0.DOUT model=0xC701 " -- "$LS" run "$W/drive20.stim" --rtl cyclesim --fault "model-set:core0.DOUT:50945@0"

echo "== W6-C1 (2026-12-01; docs/plans/w6-c1/README.md 3.1): W定2 lifts 定3 for core0 (README H.5 rule 14, MAPPING.md 4)"
# core0 in SHADOW with CHECK = 1 (shadowcheck.stim, isa L7065-L7072: START at the switch): compared like any row
case_ w6c1-shadowcheck-model 0 "RESULT 0 mismatches" "SELFCHECK PASS" -- "$LS" run "$W/shadowcheck.stim" --rtl model
# (a scope run without mismatches exits 5, README H.10 L831; corrected from exit 0 after J1, docs/plans/w6-c1/bm-runs.txt)
case_ w6c1-shadowcheck-scope 5 "RESULT scope=D 0 mismatches in the compared subset (" - -- "$LS" run "$W/shadowcheck.stim" --rtl model --scope D
# a model-set fault on core0.SHD.1.A is a compared item's MISMATCH, no longer INVALID
case_ w6c1-model-set-core0-shd 1 "RESULT MISMATCH" "$(item core0.SHD.1.A)" -- "$LS" run "$F" --rtl model --fault model-set:core0.SHD.1.A:5@270
nc0=$("$LS" mapping 2>/dev/null | grep -c ' const0 -$')
# 47 -> 44 after W6-C4 (core0.LEARN.* bound; J0 NEW-T)
if [ "$nc0" = 44 ]; then pass "w6c1-mapping-const0-47: 44 const0 rows (47 until W6-C4)"; else fail "w6c1-mapping-const0-47: $nc0 const0 rows, want 44"; fi
nshd=$("$LS" mapping 2>/dev/null | grep -cE '^core0\.SHD\.[0-3]\.([KYA]) node core0_shd_[0-3]_[kya]$')
if [ "$nshd" = 12 ]; then pass "w6c1-mapping-core0-shd-node: 12 node rows"; else fail "w6c1-mapping-core0-shd-node: $nshd node rows core0.SHD -> core0_shd_*, want 12"; fi
# guards (hold before and after the change; red on the stated bad implementation of README 3.1): LEARN = 1 with
# CHECK = 1 in SHADOW (until W6-B2), a non-zero core1 SHD and a non-zero core0 LEARN stay INVALID
sed 's/ 1\.018\.0001$/ 1.018.0011/' "$W/shadowcheck.stim" > "$W/learncheck.stim"
if [ "$(grep -c ' 1\.018\.0011$' "$W/learncheck.stim")" = 1 ] && ! grep -q ' 1\.018\.0001$' "$W/learncheck.stim"; then pass "w6c1-learncheck-stim: SHADOW_A = 0x11 written once"
else fail "w6c1-learncheck-stim: not exactly one SHADOW_A = 0x11 write"; fi
# LEARN = 1 with CHECK = 1 in SHADOW is compared since W6-C4 (W6-B2; J0 NEW-T): 0 mismatches, as w6c4-learncheck-model
case_ w6c1-learncheck 0 "RESULT 0 mismatches" "SELFCHECK PASS" -- "$LS" run "$W/learncheck.stim" --rtl model
lacks w6c1-learncheck "FIRST-MISMATCH"
case_ w6c1-model-set-core1-shd 3 "RESULT INVALID" "core1.SHD.0.K" -- "$LS" run "$F" --rtl model --fault model-set:core1.SHD.0.K:3@270
# a compared item since W6-C4 (J0 NEW-T): MISMATCH
case_ w6c1-model-set-core0-learn 1 "RESULT MISMATCH" "$(item core0.LEARN.REQ)" -- "$LS" run "$F" --rtl model --fault model-set:core0.LEARN.REQ:1@270


echo "== W6-C4 (2026-12-01; docs/plans/w6-c4/README.md 2): core0's LEARN registers compared (W6-B2; README H.5 rule 14, MAPPING.md 4)"
# learncheck.stim (made above: shadowcheck with SHADOW_A = 0x11, LEARN = 1 and CHECK = 1 on core0 in SHADOW) is compared
case_ w6c4-learncheck-model 0 "RESULT 0 mismatches" "SELFCHECK PASS" -- "$LS" run "$W/learncheck.stim" --rtl model
lacks w6c4-learncheck-model "定3"
case_ w6c4-learncheck-cyclesim 0 "RESULT 0 mismatches" "SELFCHECK PASS" -- "$LS" run "$W/learncheck.stim" --rtl cyclesim
# a model-set fault on core0.LEARN.REQ is a compared item's MISMATCH, no longer INVALID
case_ w6c4-model-set-core0-learn 1 "RESULT MISMATCH" "$(item core0.LEARN.REQ)" -- "$LS" run "$F" --rtl model --fault model-set:core0.LEARN.REQ:1@270
case_ w6c4-selfcheck-cyclesim 0 "SELFCHECK PASS" - -- "$LS" selfcheck --rtl cyclesim
lacks w6c4-selfcheck-cyclesim "core0_learn"
nc0=$("$LS" mapping 2>/dev/null | grep -c ' const0 -$')
if [ "$nc0" = 44 ]; then pass "w6c4-mapping-const0-44: 44 const0 rows"; else fail "w6c4-mapping-const0-44: $nc0 const0 rows, want 44"; fi
nlrn=$("$LS" mapping 2>/dev/null | grep -cE '^core0\.LEARN\.(LVL node core0_learn_lvl|VALID node core0_learn_valid|REQ node core0_learn_req)$')
if [ "$nlrn" = 3 ]; then pass "w6c4-mapping-core0-learn-node: 3 node rows"; else fail "w6c4-mapping-core0-learn-node: $nlrn node rows core0.LEARN -> core0_learn_*, want 3"; fi
# guards (hold before and after the change; red on the stated bad implementation of README 2.3): core1's and core2's
# LEARN and SHD stay asserted 0
case_ w6c4-model-set-core1-learn 3 "RESULT INVALID" "定3: core1.LEARN.LVL" -- "$LS" run "$F" --rtl model --fault model-set:core1.LEARN.LVL:1@270
case_ w6c4-model-set-core2-shd 3 "RESULT INVALID" "定3: core2.SHD.3.K" -- "$LS" run "$F" --rtl model --fault model-set:core2.SHD.3.K:5@270

summary

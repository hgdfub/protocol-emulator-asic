#!/usr/bin/env bash
# test/lockstep/core/run-core.sh: the checks of the W4-D V2 core bench (role 乙, 2026-11-20; contract
# docs/plans/w4-d-v2/README.md 8.8). Runs inside protoemu-hdl:w1-locked from the root of a tree holding dune-project,
# model/src, tools/modelrun, tools/ditto, hw, tools/lockstep, test/lockstep/d and test/lockstep/core.
#
#   usage: bash test/lockstep/core/run-core.sh [--info]
#     --info   also run the informational Core.Variant defects (README 8.7) on D-dir, one INFO line each: since
#              round 2 the ten not required (reset_keeps_evt is required), counted in info=; and stalling_on_trap, an
#              equivalent mutant (main-session ruling 36, 2026-11-21): "CORE-BENCH INFO stalling_on_trap equivalent ...",
#              run and recorded, not counted
#
# Checks (one "CORE-BENCH CHECK <name> OK|WRONG <detail>" line each):
#   00          this script's own red test: CORE_BENCH_SELFTEST=1 inverts the unit-test check, so the good bench
#               must make the inner run exit 1 with "CORE-BENCH RESULT FAIL"
#   build       bench.exe, test_bench.exe, dv2.exe, lockstep.exe
#   unit        test_bench.exe: exit 0, last line "BENCH-UNIT SUMMARY ok=N wrong=0" with N > 0
#   gen         dv2.exe gen (the D-dir stimuli of test/lockstep/d)
#   full-refused  bench.exe run on a D-dir stimulus without --scope: exit 2, "RESULT ERROR: self-check failed (..."
#   rtl-build-refused  bench.exe run --scope D --fault rtl-build:fifo_depth=6: exit 2, "RESULT scope=D ERROR: ..."
#   red-<defect>  for the env faults wprog_dropped, op_core_swap, latch_never and the Core.Variant defects
#               mov_osr_keeps_cnt, pull_ignores_txne: run-d.sh --rtl bench --scope D --sets dir1,dir3 --stop-at-first
#               with the defect must exit 1 with "D-V2 RESULT FAIL", checks_wrong=0, at least one stimulus
#               "verdict=FAIL RESULT scope=D MISMATCH" followed by its FIRST-MISMATCH line, every stimulus scope=PASS
#               and none ERROR, INVALID or MODEL-ONLY; latch_never must include d1-lat-halt-on-div.
#               (round 2, 2026-11-21, README 8.8: reset_keeps_evt added to the defects that must be red)
#               One "CORE-BENCH KILL <defect> killed=<k>/<n> by=<stims> first=<first FIRST-MISMATCH line>" each.
#   gap-<defect>  round 2 (2026-11-21, README 4.3, 8.8): the gap stimuli written for the defect are red in that run:
#               pull_ignores_txne: d1-gap-pull-empty-fresh, d1-gap-pull-empty-stale; reset_keeps_evt: d1-gap-reset-evts,
#               d1-gap-reset-evtc (each "verdict=FAIL RESULT scope=D MISMATCH")
# Then "CORE-BENCH SUMMARY ok=N wrong=M info=I" and "CORE-BENCH RESULT PASS|FAIL". Exit 0 iff PASS (M = 0 and N > 0),
# 1 on FAIL, 2 on a usage error. Logs in $W (default _work/core-bench).
set -u
ROOT=$(pwd)
W=${W:-$ROOT/_work/core-bench}
INFO=0
case "${1:-}" in --info) INFO=1 ;; '') ;; *) echo "usage: run-core.sh [--info]"; exit 2 ;; esac
mkdir -p "$W" || exit 2
export DUNE_CACHE=disabled
B=$ROOT/_build/default
BE=$B/test/lockstep/core/bench.exe
TB=$B/test/lockstep/core/test_bench.exe
DV=$B/test/lockstep/d/dv2.exe
cok=0 cwrong=0 ninfo=0
ok() { cok=$((cok + 1)); local c=$1; shift; echo "CORE-BENCH CHECK $c OK $*"; }
wrong() { cwrong=$((cwrong + 1)); local c=$1; shift; echo "CORE-BENCH CHECK $c WRONG $*"; }
finish() {
  echo "CORE-BENCH SUMMARY ok=$cok wrong=$cwrong info=$ninfo"
  if [ "$cwrong" = 0 ] && [ "$cok" -gt 0 ]; then echo "CORE-BENCH RESULT PASS"; exit 0; fi
  echo "CORE-BENCH RESULT FAIL"; exit 1
}

if [ "${CORE_BENCH_SELFTEST:-0}" != 1 ]; then
  echo "== 00 the script's own red test"
  CORE_BENCH_SELFTEST=1 W=$W/selftest bash "$0" > "$W/selftest.log" 2>&1
  s0=$?
  if [ "$s0" = 1 ] && grep -q '^CORE-BENCH RESULT FAIL$' "$W/selftest.log" && grep -q '^CORE-BENCH CHECK unit-inverted WRONG' "$W/selftest.log"; then
    ok 00-exits-nonzero-on-failure "inner exit 1, $(grep '^CORE-BENCH SUMMARY' "$W/selftest.log")"
  else
    wrong 00-exits-nonzero-on-failure "inner exit $s0; $(tail -n 3 "$W/selftest.log" | tr '\n' '|')"
  fi
fi

echo "== build"
if dune build ./test/lockstep/core/bench.exe ./test/lockstep/core/test_bench.exe ./test/lockstep/d/dv2.exe ./tools/lockstep/bin/lockstep.exe > "$W/build.log" 2>&1; then
  ok build "bench.exe test_bench.exe dv2.exe lockstep.exe"
else
  wrong build "(see build.log)"; tail -n 60 "$W/build.log"; finish
fi

echo "== unit tests (test_bench.exe)"
"$TB" < /dev/null > "$W/unit.log" 2>&1
urc=$?
ulast=$(tail -n 1 "$W/unit.log")
grep '^WRONG ' "$W/unit.log" | head -n 40 | sed 's/^/  /'
uok=0
case $ulast in "BENCH-UNIT SUMMARY ok="*" wrong=0") [ "$urc" = 0 ] && ! [[ $ulast == *"ok=0 wrong=0" ]] && uok=1 ;; esac
if [ "${CORE_BENCH_SELFTEST:-0}" = 1 ]; then
  # inverted on purpose: the good bench's unit tests are expected to fail
  if [ "$uok" = 0 ]; then ok unit-inverted "exit $urc: $ulast"; else wrong unit-inverted "want failing unit tests, exit $urc: $ulast"; fi
  finish
fi
if [ "$uok" = 1 ]; then ok unit "$ulast"; else wrong unit "exit $urc: $ulast"; fi

echo "== generation (dv2.exe gen)"
rm -rf "$W/gen"; mkdir -p "$W/gen"
if "$DV" gen "$W/gen" > "$W/gen.log" 2>&1 && grep -q '^DGEN OK' "$W/gen.log"; then ok gen "$(grep '^DGEN OK' "$W/gen.log" | tail -n 1)"
else wrong gen "$(tail -n 1 "$W/gen.log")"; fi
first_dir1=$(awk '$1 == "dir1" { print $2; exit }' "$W/gen/sets.txt" 2>/dev/null)

echo "== refusals"
if [ -n "$first_dir1" ]; then
  "$BE" run "$W/gen/$first_dir1.stim" < /dev/null > "$W/full.log" 2>&1
  frc=$?
  fl=$(tail -n 1 "$W/full.log")
  if [ "$frc" = 2 ] && [[ $fl == "RESULT ERROR: self-check failed ("* ]]; then ok full-refused "$first_dir1: exit 2: ${fl:0:160}"
  else wrong full-refused "$first_dir1: want exit 2 and RESULT ERROR: self-check failed, exit $frc: ${fl:0:200}"; fi
  "$BE" run "$W/gen/$first_dir1.stim" --scope D --fault rtl-build:fifo_depth=6 < /dev/null > "$W/rtlbuild.log" 2>&1
  brc=$?
  bl=$(tail -n 1 "$W/rtlbuild.log")
  if [ "$brc" = 2 ] && [[ $bl == "RESULT scope=D ERROR: --fault rtl-build"* ]]; then ok rtl-build-refused "exit 2: $bl"
  else wrong rtl-build-refused "want exit 2 and RESULT scope=D ERROR: --fault rtl-build..., exit $brc: $bl"; fi
else
  wrong full-refused "no dir1 stimulus in the generated manifest"
fi

# red_check NAME KIND(env|core) MUST(1 required, 0 information): run-d.sh with one planted defect on D-dir
red_check() {
  local name=$1 kind=$2 must=$3 log=$W/red-$1.log opt rc n k byl first bad lat
  if [ "$kind" = env ]; then opt=(--env-fault "$name"); else opt=(--variant "core=$name"); fi
  W=$W/red-$name bash "$ROOT/test/lockstep/d/run-d.sh" --rtl bench --scope D --sets dir1,dir3 --stop-at-first "${opt[@]}" < /dev/null > "$log" 2>&1
  rc=$?
  n=$(grep -c '^D-RUN ' "$log")
  k=$(grep -c '^D-RUN .* verdict=FAIL RESULT scope=D MISMATCH' "$log")
  byl=$(grep '^D-RUN .* verdict=FAIL RESULT scope=D MISMATCH' "$log" | sed -n 's/.* stim=\([^ ]*\) .*/\1/p' | tr '\n' ',' | sed 's/,$//')
  first=$(grep -m1 '^  FIRST-MISMATCH' "$log" | sed 's/^  //')
  first_item=$(grep -m1 '^    MISMATCH' "$log" | sed 's/^ *//')
  bad=$(grep -E '^D-RUN .*(RESULT scope=D (ERROR|INVALID|MODEL-ONLY)| scope=FAIL )' "$log" | sed -n 's/.* stim=\([^ ]*\) .*/\1/p' | tr '\n' ',' | sed 's/,$//')
  if [ "$must" = equivalent ]; then
    # round 2 continued (2026-11-21, main-session ruling 36): an equivalent mutant, run and recorded, not counted in
    # info=; a kill would contradict the ruling and is printed as such (for the main session; no effect on the verdict)
    local note="not counted (equivalent mutant, main-session ruling 36: no run can see it)"
    [ "$k" -gt 0 ] && note="KILLED: contradicts main-session ruling 36 (equivalent mutant); not counted"
    echo "CORE-BENCH INFO $name equivalent killed=$k/$n by=${byl:--} other_errors=${bad:--} first=${first:--} ${first_item:-} $note"
    return
  fi
  if [ "$must" = 0 ]; then
    ninfo=$((ninfo + 1))
    echo "CORE-BENCH INFO $name killed=$k/$n by=${byl:--} other_errors=${bad:--} first=${first:--} ${first_item:-}"
    return
  fi
  echo "CORE-BENCH KILL $name killed=$k/$n by=${byl:--} first=${first:--} ${first_item:-}"
  local why=
  [ "$rc" = 1 ] || why="$why run-d exit $rc;"
  grep -q '^D-V2 RESULT FAIL$' "$log" || why="$why no D-V2 RESULT FAIL;"
  grep -q '^D-V2 SUMMARY .* checks_wrong=0$' "$log" || why="$why $(grep '^D-V2 SUMMARY' "$log" | tail -n 1);"
  [ "$k" -gt 0 ] || why="$why no stimulus MISMATCH;"
  [ -n "$first" ] || why="$why no FIRST-MISMATCH line;"
  [ -z "$bad" ] || why="$why ERROR/INVALID/MODEL-ONLY/scope FAIL in $bad;"
  if [ "$name" = latch_never ]; then
    grep -q '^D-RUN .* stim=d1-lat-halt-on-div .* verdict=FAIL RESULT scope=D MISMATCH' "$log" || why="$why d1-lat-halt-on-div not red;"
  fi
  if [ -z "$why" ]; then ok "red-$name" "killed by $k of $n stimuli; $first"
  else wrong "red-$name" "$why"; grep -E '^D-V2 CHECK .* WRONG' "$log" | head -n 5 | sed 's/^/  /'; fi
}

echo "== planted defects that must be red (README 8.7)"
for f in wprog_dropped op_core_swap latch_never; do red_check "$f" env 1; done
for v in mov_osr_keeps_cnt pull_ignores_txne reset_keeps_evt; do red_check "$v" core 1; done
# round 2 (2026-11-21, README 4.3, 8.8): the gap stimuli written for a defect must be red in its run
gap_check() {
  local d=$1 log=$W/red-$1.log miss= s; shift
  for s in "$@"; do grep -q "^D-RUN .* stim=$s .* verdict=FAIL RESULT scope=D MISMATCH" "$log" || miss="$miss $s"; done
  if [ -z "$miss" ]; then ok "gap-$d" "red: $*"; else wrong "gap-$d" "not red:$miss"; fi
}
gap_check pull_ignores_txne d1-gap-pull-empty-fresh d1-gap-pull-empty-stale
gap_check reset_keeps_evt d1-gap-reset-evts d1-gap-reset-evtc

if [ "$INFO" = 1 ]; then
  echo "== informational Core.Variant defects (README 8.7; no effect on the verdict)"
  # reset_keeps_evt is required since round 2 (above)
  for v in wrap_ignored step_no_halt trap_gates_ren alu_sub_swapped djnz_x_ne_0 jk_swapped \
           ext_off_by_one setx_no_oe evt_clear_wins fw_beats_host; do
    red_check "$v" core 0
  done
  # round 2 continued (2026-11-21, main-session ruling 36): stalling_on_trap is an equivalent mutant (a trap halts the
  # core, the refetch clears the stall register before it is used; README 4.3); recorded, not counted
  red_check stalling_on_trap core equivalent
fi
finish

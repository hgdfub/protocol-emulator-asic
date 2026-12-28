#!/usr/bin/env bash
# test/lockstep/core/bench-round.sh (W4-D V2 core bench, role 乙, 2026-11-21): one build-machine round of the core
# bench, in one container, so that one wait for the serial lock covers every step. Runs inside protoemu-hdl:w1-locked
# from the root of the staged tree (docs/plans/w4-d-v2/bmrun.sh). Steps, each with a "ROUND STEP <name> rc=<rc>
# <seconds> s" line:
#   build     bench.exe test_bench.exe stimdis.exe dv2.exe lockstep.exe (stops the round on failure)
#   unit      test_bench.exe (README 8.8): its OK/WRONG lines and "BENCH-UNIT SUMMARY"
#   selfcheck bench.exe selfcheck --scope D (the scoped structural self-check of the bench side)
#   rund      run-d.sh --rtl bench --scope D (every set unless ROUND_SETS): one D-RUN line per stimulus, D-V2 SUMMARY
#   core      run-core.sh --info (README 8.8: own red test, unit, refusals, planted defects red, informational
#             variants), unless ROUND_CORE=0; without --info when ROUND_CORE_INFO=0
#   info-rnd  information only: run-d.sh --rtl bench --scope D --sets rnd1,rnd3 --stop-at-first with the planted
#             defect core=pull_ignores_txne, one "ROUND INFO pull_ignores_txne-rnd" line (unless ROUND_INFO_RND=0)
#   collect   _work/fetch/: rund.log, core.log, every run log and scope output of the rund step; for every stimulus
#             of the rund step that did not pass, its .stim file and stimdis.exe of it (the files for the mismatch
#             report docs/plans/w4-d-v2/mismatch/); the red-defect logs of run-core.sh
# Last line "ROUND RESULT PASS|FAIL rund_rc=<a> core_rc=<b> unit_rc=<c>". Exit 0 only when unit, rund and core all
# exit 0 (core skipped counts as 0); 1 otherwise; 2 on a build failure.
set -u
ROOT=$(pwd)
export DUNE_CACHE=disabled
B=$ROOT/_build/default
F=$ROOT/_work/fetch
mkdir -p "$F" || exit 2
step() { echo "ROUND STEP $1 rc=$2 $(( $(date +%s) - $3 )) s"; }

t0=$(date +%s)
if dune build ./test/lockstep/core/bench.exe ./test/lockstep/core/test_bench.exe ./test/lockstep/core/stimdis.exe \
     ./test/lockstep/d/dv2.exe ./tools/lockstep/bin/lockstep.exe > "$F/build.log" 2>&1; then
  step build 0 "$t0"
else
  step build 1 "$t0"; head -n 200 "$F/build.log"; echo "ROUND RESULT FAIL build"; exit 2
fi

echo "== unit"
t0=$(date +%s)
"$B/test/lockstep/core/test_bench.exe" < /dev/null > "$F/unit.log" 2>&1
urc=$?
cat "$F/unit.log"
step unit "$urc" "$t0"

echo "== selfcheck"
t0=$(date +%s)
"$B/test/lockstep/core/bench.exe" selfcheck --scope D < /dev/null > "$F/selfcheck.log" 2>&1
src=$?
grep -v '^SELFCHECK problem' "$F/selfcheck.log"; grep '^SELFCHECK problem' "$F/selfcheck.log" | head -n 20
step selfcheck "$src" "$t0"

echo "== rund"
t0=$(date +%s)
W=$ROOT/_work/d-v2 bash test/lockstep/d/run-d.sh --rtl bench --scope D --sets "${ROUND_SETS:-dir1,dir3,rnd1,rnd3}" \
  < /dev/null > "$F/rund.log" 2>&1
rrc=$?
cat "$F/rund.log"
step rund "$rrc" "$t0"

crc=0
if [ "${ROUND_CORE:-1}" = 1 ]; then
  echo "== core"
  t0=$(date +%s)
  # ROUND_CORE_INFO=0 (round 2, 2026-11-21): without --info (the twelve informational variants)
  cinfo=--info; [ "${ROUND_CORE_INFO:-1}" = 0 ] && cinfo=
  W=$ROOT/_work/core-bench bash test/lockstep/core/run-core.sh $cinfo < /dev/null > "$F/core.log" 2>&1
  crc=$?
  cat "$F/core.log"
  step core "$crc" "$t0"
fi

if [ "${ROUND_INFO_RND:-1}" = 1 ]; then
  # information only (no effect on ROUND RESULT; added 2026-11-21 after run G3): the pre-named defect
  # pull_ignores_txne survived D-dir in G3; does D-rnd reach it?
  echo "== info pull_ignores_txne on D-rnd"
  t0=$(date +%s)
  W=$ROOT/_work/info-rnd bash test/lockstep/d/run-d.sh --rtl bench --scope D --sets rnd1,rnd3 --stop-at-first \
    --variant core=pull_ignores_txne < /dev/null > "$F/info-rnd.log" 2>&1
  irc=$?
  k=$(grep -c '^D-RUN .* verdict=FAIL RESULT scope=D MISMATCH' "$F/info-rnd.log")
  n=$(grep -c '^D-RUN ' "$F/info-rnd.log")
  by=$(grep '^D-RUN .* verdict=FAIL RESULT scope=D MISMATCH' "$F/info-rnd.log" | sed -n 's/.* stim=\([^ ]*\) .*/\1/p' | tr '\n' ',' | sed 's/,$//')
  first=$(grep -m1 '^    MISMATCH' "$F/info-rnd.log" | sed 's/^ *//')
  grep -E '^D-RUN |^  (FIRST-MISMATCH|  MISMATCH)|^D-V2 (SUMMARY|RESULT|CHECK .* WRONG)' "$F/info-rnd.log" | cut -c1-400
  echo "ROUND INFO pull_ignores_txne-rnd killed=$k/$n by=${by:--} first=${first:--} run_d_rc=$irc"
  step info-rnd "$irc" "$t0"
fi

echo "== collect"
t0=$(date +%s)
mkdir -p "$F/run" "$F/stims" "$F/dis" "$F/core"
cp _work/d-v2/run/* "$F/run/" 2>/dev/null
cp _work/d-v2/gen/sets.txt "$F/" 2>/dev/null
grep '^D-RUN ' "$F/rund.log" | grep -v ' verdict=PASS ' | sed -n 's/.* stim=\([^ ]*\) .*/\1/p' | while read -r s; do
  cp "_work/d-v2/gen/$s.stim" "$F/stims/" && "$B/test/lockstep/core/stimdis.exe" "_work/d-v2/gen/$s.stim" > "$F/dis/$s.txt" 2>&1
  echo "COLLECT $s rc=$?"
done
cp _work/core-bench/*.log "$F/core/" 2>/dev/null
for d in _work/core-bench/red-*; do
  [ -d "$d/run" ] || continue
  n=${d##*/}; mkdir -p "$F/core/$n"
  grep -l -E '^RESULT scope=D (MISMATCH|ERROR|INVALID|MODEL-ONLY)' "$d"/run/*.log 2>/dev/null | head -n 5 | while read -r l; do cp "$l" "$F/core/$n/"; done
done
step collect 0 "$t0"
# the reading aid on one D-dir stimulus (its run record; 2026-11-21)
echo "== stimdis d1-shift-ext-mov"
"$B/test/lockstep/core/stimdis.exe" _work/d-v2/gen/d1-shift-ext-mov.stim | head -n 30; echo "STIMDIS rc=${PIPESTATUS[0]}"

if [ "$urc" = 0 ] && [ "$rrc" = 0 ] && [ "$crc" = 0 ]; then
  echo "ROUND RESULT PASS rund_rc=$rrc core_rc=$crc unit_rc=$urc"; exit 0
fi
echo "ROUND RESULT FAIL rund_rc=$rrc core_rc=$crc unit_rc=$urc"; exit 1

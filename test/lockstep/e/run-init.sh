#!/usr/bin/env bash
# test/lockstep/e/run-init.sh: INIT's V2 directed run set (plan row W4-E; core bench round 2, role 乙, 2026-11-21;
# contract docs/plans/w4-d-v2/README.md 8.14). Runs inside protoemu-hdl:w1-locked from the root of a tree holding
# dune-project, model/src, model/bins.tsv, tools/modelrun, tools/ditto, tools/lockstep, tools/coverage and test/lockstep/e.
#
#   usage: bash test/lockstep/e/run-init.sh [--coverage]
#     --coverage  every run also writes a coverage file (lockstep.exe --coverage, model commit $COV_MODEL, default
#                 "unknown"); then the closure report over them (python3 tools/coverage/closure_report.py: exit 0
#                 COMPLETE or 1 INCOMPLETE, never 2/3/4) and one line per bin with a cmp hit:
#                 "INIT-COV-BIN <id> cases=<hit>/<declared> first=<stim>:<row> init_related=yes|no" (init_related:
#                 the bin's description in model/bins.tsv names INIT or the hold, or the bin is in area INIT)
#
# Steps: build (lockstep.exe, initset.exe); generation; the checks' own red test (initset.exe bad: "IBAD OK"); case 00 (this runner's own red test: INIT_SET_SELFTEST=1 inverts the
# expectation of one good run, the inner run must exit 1 with "INIT-SET RESULT FAIL"); generation (initset.exe gen,
# "IGEN OK", one INITGEN line per checked hold) and the comparison with the committed manifest test/lockstep/e/sets.txt
# (byte-identical); per stimulus lockstep.exe run --rtl model (no scope: every item compared): exit 0 and
# "RESULT 0 mismatches". Output: "INIT-SET CHECK <name> OK|WRONG <detail>" per setup check, one
# "INIT-RUN stim=<name> rows=<rows> md5=<md5> verdict=PASS|FAIL <RESULT line>" per stimulus,
# "INIT-SET SUMMARY stims=<N> pass=<P> fail=<F> checks_ok=<a> checks_wrong=<b>" and "INIT-SET RESULT PASS|FAIL".
# Exit 0 iff PASS (every check OK, at least one stimulus, every stimulus PASS); 1 on FAIL; 2 on a usage error.
# Logs in $W (default _work/init-set).
set -u
ROOT=$(pwd)
E=$ROOT/test/lockstep/e
W=${W:-$ROOT/_work/init-set}
COV=0
case "${1:-}" in --coverage) COV=1 ;; '') ;; *) echo "usage: run-init.sh [--coverage]"; exit 2 ;; esac
mkdir -p "$W/run" || exit 2
export DUNE_CACHE=disabled
LS=$ROOT/_build/default/tools/lockstep/bin/lockstep.exe
IS=$ROOT/_build/default/test/lockstep/e/initset.exe
cok=0 cwrong=0 n=0 np=0 nf=0
ok() { cok=$((cok + 1)); local c=$1; shift; echo "INIT-SET CHECK $c OK $*"; }
wrong() { cwrong=$((cwrong + 1)); local c=$1; shift; echo "INIT-SET CHECK $c WRONG $*"; }
finish() {
  echo "INIT-SET SUMMARY stims=$n pass=$np fail=$nf checks_ok=$cok checks_wrong=$cwrong"
  if [ "$cwrong" = 0 ] && [ "$nf" = 0 ] && [ "$n" -gt 0 ]; then echo "INIT-SET RESULT PASS"; exit 0; fi
  echo "INIT-SET RESULT FAIL"; exit 1
}
# run_one NAME ROWS MD5 STIM [INVERT]
run_one() {
  local name=$1 rows=$2 md5=$3 stim=$4 inv=${5:-0} got rc res good=0 cov=()
  n=$((n + 1))
  got=$(md5sum "$stim" 2>/dev/null | cut -d' ' -f1)
  [ "$COV" = 1 ] && cov=(--coverage "$W/cov/$name.cov" --cov-model "${COV_MODEL:-unknown}" --cov-run "init-$name" --cov-test "$name" --cov-seed -)
  # the relative path (README H.8.6: the coverage file's stimulus id names the stimulus)
  "$LS" run "${stim#"$ROOT"/}" --rtl model ${cov[@]+"${cov[@]}"} < /dev/null > "$W/run/$name.log" 2>&1
  rc=$?
  res=$(grep '^RESULT' "$W/run/$name.log" | tail -n 1)
  if [ "$inv" = 1 ]; then
    # inverted on purpose: a good run is expected to MISMATCH
    case $res in "RESULT MISMATCH"*) [ "$rc" = 1 ] && good=1 ;; esac
  else
    if [ "$rc" = 0 ] && printf '%s\n' "$res" | grep -Eq '^RESULT 0 mismatches( \(|$)'; then good=1; fi
    [ "$COV" = 1 ] && [ ! -f "$W/cov/$name.cov" ] && good=0
  fi
  if [ "$md5" != - ] && [ "$got" != "$md5" ]; then good=0; res="md5 $got differs from the manifest's $md5; $res"; fi
  if [ "$good" = 1 ]; then np=$((np + 1)); v=PASS; else nf=$((nf + 1)); v=FAIL; fi
  echo "INIT-RUN stim=$name rows=$rows md5=${got:--} verdict=$v ${res:-no RESULT line (exit $rc)}"
  [ "$v" = PASS ] || grep -E '^(SELFCHECK FAIL|FIRST-MISMATCH|  MISMATCH|STOP-ROW|RESULT)' "$W/run/$name.log" | head -n 6 | sed 's/^/  /'
}

echo "== build"
if dune build ./tools/lockstep/bin/lockstep.exe ./test/lockstep/e/initset.exe > "$W/build.log" 2>&1; then ok build "lockstep.exe initset.exe"
else wrong build "(see build.log)"; tail -n 40 "$W/build.log"; finish; fi

echo "== generation (initset.exe gen)"
rm -rf "$W/gen"; mkdir -p "$W/gen"
"$IS" gen "$W/gen" > "$W/gen.log" 2>&1
grc=$?
grep '^INITGEN ' "$W/gen.log"
if [ "$grc" = 0 ] && grep -q '^IGEN OK' "$W/gen.log"; then ok gen "$(grep '^IGEN OK' "$W/gen.log")"
else wrong gen "exit $grc: $(tail -n 1 "$W/gen.log")"; finish; fi

"$IS" bad > "$W/bad.log" 2>&1
brc=$?
grep -E '^IBAD ' "$W/bad.log" | grep -v FAILS-AS-WANTED
if [ "$brc" = 0 ] && grep -q '^IBAD OK' "$W/bad.log" && ! grep -q '^IBAD [^ ]* WRONG' "$W/bad.log"; then ok bad-expectations "$(grep '^IBAD OK' "$W/bad.log")"
else wrong bad-expectations "exit $brc: $(tail -n 1 "$W/bad.log")"; fi

if [ "${INIT_SET_SELFTEST:-0}" = 1 ]; then
  first=$(awk '$1 == "init1" { print $2; exit }' "$W/gen/sets.txt")
  run_one "$first" - - "$W/gen/$first.stim" 1
  finish
fi

echo "== 00 the runner's own red test"
INIT_SET_SELFTEST=1 W=$W/selftest bash "$0" > "$W/selftest.log" 2>&1
s0=$?
if [ "$s0" = 1 ] && grep -q '^INIT-SET RESULT FAIL$' "$W/selftest.log" && grep -q '^INIT-RUN .* verdict=FAIL RESULT 0 mismatches' "$W/selftest.log"; then
  ok 00-runner-exits-nonzero-on-failure "inner exit 1, $(grep '^INIT-SET SUMMARY' "$W/selftest.log")"
else
  wrong 00-runner-exits-nonzero-on-failure "inner exit $s0; $(tail -n 3 "$W/selftest.log" | tr '\n' '|')"
fi

echo "== the committed manifest"
if [ -f "$E/sets.txt" ] && cmp -s "$E/sets.txt" "$W/gen/sets.txt"; then
  ok manifest "$(grep -vc '^#' "$E/sets.txt") stimuli, generated sets.txt byte-identical to test/lockstep/e/sets.txt"
else
  wrong manifest "the generated sets.txt differs from test/lockstep/e/sets.txt (or it is missing)"
  [ -f "$E/sets.txt" ] && diff "$E/sets.txt" "$W/gen/sets.txt" 2>&1 | head -n 20 | sed 's/^/  /'
fi

echo "== stimuli (--rtl model, every item compared)"
rm -rf "$W/cov"; mkdir -p "$W/cov"
: > "$W/order.txt"
while read -r set name cores kind seed rows md5 minr bins; do
  case $set in '#'* | '') continue ;; esac
  run_one "$name" "$rows" "$md5" "$W/gen/$name.stim"
  echo "$name" >> "$W/order.txt"
done < "$W/gen/sets.txt"

if [ "$COV" = 1 ]; then
  echo "== coverage (closure report and the bins hit)"
  python3 tools/coverage/closure_report.py --root "$ROOT" "$W/cov" > "$W/report.txt" 2> "$W/report.err"
  cr=$?
  grep -E '^(CLOSURE|RUNSET|VALIDITY)' "$W/report.txt" | head -n 10
  head -n 5 "$W/report.err"
  if [ "$cr" = 0 ] || [ "$cr" = 1 ]; then ok closure-report "exit $cr: $(grep '^CLOSURE' "$W/report.txt" | head -n 1)"
  else wrong closure-report "exit $cr (want 0 or 1)"; fi
  : > "$W/hits.tsv"
  while read -r name; do
    f=$W/cov/$name.cov
    [ -f "$f" ] && awk -F'\t' -v s="$name" '$1 == "hit" && $4 == "cmp" { print $2 "\t" $3 "\t" s "\t" $6 }' "$f" >> "$W/hits.tsv"
  done < "$W/order.txt"
  f1=$(ls "$W/cov"/*.cov 2>/dev/null | head -n 1)
  nb=0 ninit=0
  for id in $(cut -f1 "$W/hits.tsv" | sort -u); do
    nb=$((nb + 1))
    dcl=$(awk -F'\t' -v id="$id" '$1 == "declare" && $2 == id { print $3 }' "$f1")
    case $dcl in
      none) nd=1 ;;
      list:*) nd=$(echo "${dcl#list:}" | tr ',' '\n' | wc -l) ;;
      range:*) r=${dcl#range:}; lo=${r%..*}; hi=${r#*..}; nd=$(( $(printf '%d' "$hi") - $(printf '%d' "$lo") + 1 )) ;;
      *) nd='?' ;;
    esac
    nh=$(awk -F'\t' -v id="$id" '$1 == id { print $2 }' "$W/hits.tsv" | sort -u | wc -l)
    fs=$(awk -F'\t' -v id="$id" '$1 == id { if (st == "") { st = $3; r = $4 } else if ($3 == st && $4 + 0 < r + 0) r = $4 } END { if (st != "") print st ":" r }' "$W/hits.tsv")
    rel=$(awk -F'\t' -v id="$id" '$1 == id { if ($2 == "INIT" || $3 ~ /INIT|[Hh]old/) print "yes"; else print "no" }' model/bins.tsv)
    [ "$rel" = yes ] && ninit=$((ninit + 1))
    echo "INIT-COV-BIN $id cases=$nh/$nd first=${fs:-none} init_related=${rel:-?}"
  done
  echo "INIT-COV SUMMARY bins_hit=$nb init_related_hit=$ninit closure_exit=$cr"
fi
finish

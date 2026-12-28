#!/usr/bin/env bash
# test/lockstep/lrn/run-lrn.sh: the directed V2 run sets lrn1 (core0 LEARN) and u3 (U3 bins) (plan W6 row W6-C4, ruling
# W6-27; role 乙, 2026-12-01; contract docs/plans/w6-c4/README.md 3, 5; after test/lockstep/shd/run-shd.sh). Runs inside protoemu-hdl:w1-locked from the root of a tree
# holding dune-project, model/src, tools/modelrun, tools/ditto, tools/lockstep, hw (for --rtl cyclesim) and
# test/lockstep/lrn.
#
#   usage: bash test/lockstep/lrn/run-lrn.sh [--rtl model|cyclesim]      (default model)
#
# Steps: build (lockstep.exe, lrnset.exe); generation (lrnset.exe gen: "LGEN OK", one LRNGEN line per case, every
# LRNGEN-WRONG and LRNGEN-RD line and the LRNTRACE lines of a wrong case are shown); the checks' own red test (lrnset.exe bad: "LBAD
# OK"); case 00 (this runner's own red test: LRN_SET_SELFTEST=1 inverts the expectation of one run, the inner run must
# exit 1 with "LRN-SET RESULT FAIL"); the comparison of the generated sets.txt with the committed manifest
# test/lockstep/lrn/sets.txt (byte-identical); per stimulus `lockstep.exe run STIM --rtl SIDE` (no scope: every item
# compared): exit 0 and "RESULT 0 mismatches". A failed generation check does not stop the runs (they are reported;
# the result is FAIL). Output: "LRN-SET CHECK <name> OK|WRONG <detail>" per setup check, one
# "LRN-RUN stim=<name> rtl=<side> rows=<rows> md5=<md5> verdict=PASS|FAIL <RESULT line>" per stimulus (a FAIL is
# followed by its self-check, first-mismatch, stop-row and COUNTS lines), "LRN-SET SUMMARY rtl=<side> stims=<N>
# pass=<P> fail=<F> checks_ok=<a> checks_wrong=<b>" and "LRN-SET RESULT PASS|FAIL". Exit 0 iff PASS (every check OK,
# at least one stimulus, every stimulus PASS); 1 on FAIL; 2 on a usage error. Logs in $W (default
# _work/lrn-set-<side>).
set -u
ROOT=$(pwd)
D=$ROOT/test/lockstep/lrn
SIDE=model
usage() { echo "usage: run-lrn.sh [--rtl model|cyclesim]"; exit 2; }
case "${1:-}" in
  --rtl) case "${2:-}" in model | cyclesim) SIDE=$2 ;; *) usage ;; esac; [ $# -eq 2 ] || usage ;;
  '') ;;
  *) usage ;;
esac
W=${W:-$ROOT/_work/lrn-set-$SIDE}
mkdir -p "$W/run" || exit 2
export DUNE_CACHE=disabled
LS=$ROOT/_build/default/tools/lockstep/bin/lockstep.exe
SS=$ROOT/_build/default/test/lockstep/lrn/lrnset.exe
cok=0 cwrong=0 n=0 np=0 nf=0
ok() { cok=$((cok + 1)); local c=$1; shift; echo "LRN-SET CHECK $c OK $*"; }
wrong() { cwrong=$((cwrong + 1)); local c=$1; shift; echo "LRN-SET CHECK $c WRONG $*"; }
finish() {
  echo "LRN-SET SUMMARY rtl=$SIDE stims=$n pass=$np fail=$nf checks_ok=$cok checks_wrong=$cwrong"
  if [ "$cwrong" = 0 ] && [ "$nf" = 0 ] && [ "$n" -gt 0 ]; then echo "LRN-SET RESULT PASS"; exit 0; fi
  echo "LRN-SET RESULT FAIL"; exit 1
}
# run_one NAME ROWS MD5 STIM [INVERT]
run_one() {
  local name=$1 rows=$2 md5=$3 stim=$4 inv=${5:-0} got rc res good=0 v
  n=$((n + 1))
  got=$(md5sum "$stim" 2>/dev/null | cut -d' ' -f1)
  "$LS" run "${stim#"$ROOT"/}" --rtl "$SIDE" < /dev/null > "$W/run/$name.log" 2>&1
  rc=$?
  res=$(grep '^RESULT' "$W/run/$name.log" | tail -n 1)
  if [ "$inv" = 1 ]; then
    # inverted on purpose: a good run is expected to MISMATCH
    case $res in "RESULT MISMATCH"*) [ "$rc" = 1 ] && good=1 ;; esac
  elif [ "$rc" = 0 ] && printf '%s\n' "$res" | grep -Eq '^RESULT 0 mismatches( \(|$)'; then
    good=1
  fi
  if [ "$md5" != - ] && [ "$got" != "$md5" ]; then good=0; res="md5 $got differs from the manifest's $md5; $res"; fi
  if [ "$good" = 1 ]; then np=$((np + 1)); v=PASS; else nf=$((nf + 1)); v=FAIL; fi
  echo "LRN-RUN stim=$name rtl=$SIDE rows=$rows md5=${got:--} verdict=$v ${res:-no RESULT line (exit $rc)}"
  [ "$v" = PASS ] || grep -E '^(SELFCHECK (FAIL|problem)|FIRST-MISMATCH|  MISMATCH|STOP-ROW|  DIFF|COUNTS)' "$W/run/$name.log" | head -n 14 | sed 's/^/  /'
}

echo "== build"
if dune build ./tools/lockstep/bin/lockstep.exe ./test/lockstep/lrn/lrnset.exe > "$W/build.log" 2>&1; then ok build "lockstep.exe lrnset.exe"
else wrong build "(see build.log)"; tail -n 40 "$W/build.log"; finish; fi

echo "== generation (lrnset.exe gen)"
rm -rf "$W/gen"; mkdir -p "$W/gen"
"$SS" gen "$W/gen" > "$W/gen.log" 2>&1
grc=$?
grep -E '^(LRNGEN|LGEN)' "$W/gen.log"
for c in $( (sed -n 's/^LRNGEN-WRONG \([^:]*\):.*/\1/p' "$W/gen.log"; sed -n 's/^LRNGEN-RD [^ ]* \([^ ]*\) CONTRADICTED.*/\1/p' "$W/gen.log") | sort -u); do grep "^LRNTRACE $c " "$W/gen.log"; done
if [ "$grc" = 0 ] && grep -q '^LGEN OK' "$W/gen.log"; then ok gen "$(grep '^LGEN OK' "$W/gen.log")"
else wrong gen "exit $grc: $(tail -n 1 "$W/gen.log")"; fi
[ -f "$W/gen/sets.txt" ] || { wrong gen-sets "no sets.txt written"; finish; }

"$SS" bad > "$W/bad.log" 2>&1
brc=$?
grep -E '^LBAD ' "$W/bad.log" | grep -v FAILS-AS-WANTED
if [ "$brc" = 0 ] && grep -q '^LBAD OK' "$W/bad.log" && ! grep -q '^LBAD .* WRONG' "$W/bad.log"; then ok bad-expectations "$(grep '^LBAD OK' "$W/bad.log")"
else wrong bad-expectations "exit $brc: $(tail -n 1 "$W/bad.log")"; fi

if [ "${LRN_SET_SELFTEST:-0}" = 1 ]; then
  first=$(awk '$1 == "lrn1" && $2 == "l1-d-basic" { print $2; exit }' "$W/gen/sets.txt")
  run_one "$first" - - "$W/gen/$first.stim" 1
  finish
fi

echo "== 00 the runner's own red test"
LRN_SET_SELFTEST=1 W=$W/selftest bash "$0" --rtl "$SIDE" > "$W/selftest.log" 2>&1
s0=$?
if [ "$s0" = 1 ] && grep -q '^LRN-SET RESULT FAIL$' "$W/selftest.log" && grep -q '^LRN-RUN .* verdict=FAIL ' "$W/selftest.log"; then
  ok 00-runner-exits-nonzero-on-failure "inner exit 1, $(grep '^LRN-SET SUMMARY' "$W/selftest.log")"
else
  wrong 00-runner-exits-nonzero-on-failure "inner exit $s0; $(tail -n 3 "$W/selftest.log" | tr '\n' '|')"
fi

echo "== the committed manifest"
if [ -f "$D/sets.txt" ] && cmp -s "$D/sets.txt" "$W/gen/sets.txt"; then
  ok manifest "$(grep -vc '^#' "$D/sets.txt") stimuli, generated sets.txt byte-identical to test/lockstep/lrn/sets.txt"
else
  wrong manifest "the generated sets.txt differs from test/lockstep/lrn/sets.txt (or it is missing)"
  [ -f "$D/sets.txt" ] && diff "$D/sets.txt" "$W/gen/sets.txt" 2>&1 | head -n 20 | sed 's/^/  /'
fi

echo "== stimuli (--rtl $SIDE, every item compared)"
while read -r set name cores kind seed rows md5 minr isa; do
  case $set in '#'* | '') continue ;; esac
  run_one "$name" "$rows" "$md5" "$W/gen/$name.stim"
done < "$W/gen/sets.txt"
finish

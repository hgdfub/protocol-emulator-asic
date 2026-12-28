#!/usr/bin/env bash
# test/lockstep/s11/run-s11.sh (W7-S11, role 乙, 2026-12-16; docs/plans/w7-s11/README.md): the S11 lockstep set on the
# RTL pin, with coverage. Runs inside protoemu-hdl:w1-locked from the root of a tree holding dune-project, model/src,
# model/bins.tsv, tools/{modelrun,ditto,asm,lockstep,coverage}, fw, hw (the pin) and test/lockstep/s11
# (docs/plans/w7-s11/bmrun.sh stages it; _hw_commit names the pin). After test/lockstep/f/run-f.sh and
# docs/plans/w6-c4/job2.sh (Verilator part).
#
#   1 build lockstep.exe, s11set.exe, vgen.exe
#   2 s11set.exe gen DIR ("S11GEN OK"); the generated sets.txt byte-identical to test/lockstep/s11/sets.txt
#   3 the default table (lockstep.exe mapping) and its self-check on --rtl cyclesim (SELFCHECK PASS)
#   4 per stimulus: lockstep.exe run STIM --rtl model (exit 0), then lockstep.exe run STIM --rtl cyclesim --mapping MAP
#     --coverage COV/s11-NAME.cov --cov-model MODEL --cov-design hw@PIN --cov-run s11-NAME --cov-test NAME --cov-seed -
#     (exit 0, "RESULT 0 mismatches"): "S11-RUN stim=<name> rows=<n> md5=<md5> model=<rc> cyclesim=<rc> verdict=PASS|FAIL
#     <RESULT line>" (a FAIL followed by its first-mismatch lines)
#   5 Verilator: vgen.exe boundary, tools/lockstep/verilator/build.sh ("VL-BUILD OK"), mapping --rtl verilator, its
#     self-check (SELFCHECK PASS), every stimulus on --rtl verilator (exit 0, "RESULT 0 mismatches"; no coverage file):
#     "S11-VL-RUN stim=<name> rc=<rc> <RESULT line>"
#   6 the runner's own red test: S11_SELFTEST=1 (the rows core0.X and core0.Y swapped in the cyclesim table, the first
#     stimulus only) must print "S11-SET RESULT FAIL" with that run FAIL and exit 1
#   7 the closure report over the coverage files (python3 tools/coverage/closure_report.py --root ROOT COVDIR; not an
#     official report: exit 1 CLOSURE INCOMPLETE expected): its CLOSURE line and the BIN lines of the S11 bins
#     ("S11-CLOSURE ..." and "S11-BIN ..." lines)
# "S11-SET CHECK <name> OK|WRONG <detail>" per check; "S11-SET SUMMARY stims=<n> pass=<p> fail=<f> vl_pass=<v>
# checks_ok=<a> checks_wrong=<b>" and "S11-SET RESULT PASS|FAIL"; exit 0 iff PASS (every check OK, every stimulus
# PASS on cyclesim and on verilator). COV_MODEL (env, the model commit), COV_DESIGN (env, default hw@<_hw_commit>).
set -u
ROOT=$(pwd)
export DUNE_CACHE=disabled
W=${W:-$ROOT/_work/s11set}
rm -rf "$W" && mkdir -p "$W/cov" "$W/log" "$W/stim" "$W/vl/run" || exit 2
B=$ROOT/_build/default
LS=$B/tools/lockstep/bin/lockstep.exe
SS=$B/test/lockstep/s11/s11set.exe
MODEL=${COV_MODEL:-unknown}
DESIGN=${COV_DESIGN:-}
[ -n "$DESIGN" ] || { [ -s _hw_commit ] && DESIGN=hw@$(head -n 1 _hw_commit); }
cok=0 cwrong=0 n=0 np=0 nf=0 vp=0
ok() { cok=$((cok + 1)); local c=$1; shift; echo "S11-SET CHECK $c OK $*"; }
wrong() { cwrong=$((cwrong + 1)); local c=$1; shift; echo "S11-SET CHECK $c WRONG $*"; }
finish() {
  echo "S11-SET SUMMARY stims=$n pass=$np fail=$nf vl_pass=$vp checks_ok=$cok checks_wrong=$cwrong"
  if [ "$cwrong" = 0 ] && [ "$nf" = 0 ] && [ "$n" -gt 0 ]; then echo "S11-SET RESULT PASS"; exit 0; fi
  echo "S11-SET RESULT FAIL"; exit 1
}
[ -n "$DESIGN" ] || { wrong design "no COV_DESIGN and no _hw_commit"; finish; }
echo "S11-SET INFO design=$DESIGN model=$MODEL"

echo "== 1 build"
if dune build ./tools/lockstep/bin/lockstep.exe ./test/lockstep/s11/s11set.exe ./tools/lockstep/verilator/gen/vgen.exe > "$W/build.log" 2>&1; then ok build "lockstep.exe s11set.exe vgen.exe"
else wrong build "(build.log below)"; tail -n 60 "$W/build.log"; finish; fi

echo "== 2 generation"
"$SS" gen "$W/stim" > "$W/gen.log" 2>&1
grc=$?
cat "$W/gen.log"
if [ "$grc" = 0 ] && grep -q '^S11GEN OK' "$W/gen.log"; then ok gen "$(grep '^S11GEN OK' "$W/gen.log")"; else wrong gen "exit $grc"; fi
[ -s "$W/stim/sets.txt" ] || { wrong gen-sets "no sets.txt"; finish; }
echo "S11-SET GENERATED-MANIFEST:"; sed 's/^/S11-MANIFEST /' "$W/stim/sets.txt"
if [ "${S11_SELFTEST:-0}" != 1 ]; then
  if [ -f test/lockstep/s11/sets.txt ] && cmp -s test/lockstep/s11/sets.txt "$W/stim/sets.txt"; then ok manifest "byte-identical to test/lockstep/s11/sets.txt"
  else wrong manifest "the generated sets.txt differs from test/lockstep/s11/sets.txt (or it is missing)"; diff test/lockstep/s11/sets.txt "$W/stim/sets.txt" 2>&1 | head -n 20; fi
fi

echo "== 3 mapping and self-check"
"$LS" mapping > "$W/default.map" 2>&1 || { wrong mapping "lockstep.exe mapping failed"; finish; }
MAP=$W/default.map
"$LS" selfcheck --rtl cyclesim --mapping "$MAP" > "$W/selfcheck.log" 2>&1
src=$?
grep -E '^SELFCHECK' "$W/selfcheck.log" | head -n 20
if [ "$src" = 0 ] && grep -q '^SELFCHECK PASS' "$W/selfcheck.log"; then ok selfcheck "$(grep '^SELFCHECK PASS' "$W/selfcheck.log")"; else wrong selfcheck "exit $src"; finish; fi
grep -v '^#' "$W/stim/sets.txt" > "$W/list"
if [ "${S11_SELFTEST:-0}" = 1 ]; then
  sed 's/^core0\.X node core0_x$/core0.X node core0_TMPY/; s/^core0\.Y node core0_y$/core0.Y node core0_x/; s/core0_TMPY$/core0_y/' "$MAP" > "$W/selftest.map"
  [ "$(diff "$MAP" "$W/selftest.map" | grep -c '^>')" = 2 ] || { wrong selftest-map "the X/Y swap did not apply"; finish; }
  MAP=$W/selftest.map
  head -n 1 "$W/list" > "$W/list1"; mv "$W/list1" "$W/list"
fi

echo "== 4 runs (model, cyclesim with coverage)"
while read -r set name cores kind seed rows md5; do
  f=$W/stim/$name.stim
  n=$((n + 1))
  "$LS" run "$f" --rtl model > "$W/log/$name.model.log" 2>&1
  mrc=$?
  log=$W/log/$name.log
  if [ "${S11_SELFTEST:-0}" = 1 ]; then
    "$LS" run "$f" --rtl cyclesim --mapping "$MAP" > "$log" 2>&1
  else
    "$LS" run "$f" --rtl cyclesim --mapping "$MAP" --coverage "$W/cov/s11-$name.cov" --cov-model "$MODEL" --cov-design "$DESIGN" \
      --cov-run "s11-$name" --cov-test "$name" --cov-seed - > "$log" 2>&1
  fi
  rc=$?
  res=$(grep '^RESULT' "$log" | tail -n 1)
  if [ "$mrc" = 0 ] && [ "$rc" = 0 ] && printf '%s\n' "$res" | grep -Eq '^RESULT 0 mismatches( \(|$)'; then np=$((np + 1)); v=PASS; else nf=$((nf + 1)); v=FAIL; fi
  echo "S11-RUN stim=$name rows=$rows md5=$md5 model=$mrc cyclesim=$rc verdict=$v ${res:-no RESULT line}"
  [ "$v" = PASS ] || { tail -n 2 "$W/log/$name.model.log" | sed 's/^/  model: /'; grep -E '^(SELFCHECK (FAIL|problem)|FIRST-MISMATCH|  MISMATCH|STOP-ROW|  DIFF|COUNTS)' "$log" | head -n 20 | cut -c1-300 | sed 's/^/  /'; }
done < "$W/list"
[ "${S11_SELFTEST:-0}" = 1 ] && finish

echo "== 5 Verilator"
V=$W/vl VD=$W/vl/build
if timeout -k 10 600 "$B/tools/lockstep/verilator/gen/vgen.exe" boundary "$V/good.v" < /dev/null > "$V/vgen.log" 2>&1 \
   && VL_VARIANT=good timeout -k 30 3600 bash tools/lockstep/verilator/build.sh "$V/good.v" "$VD" good < /dev/null > "$V/build.log" 2>&1 \
   && tail -n 1 "$V/build.log" | grep -q '^VL-BUILD OK' && [ -x "$VD/sim" ]; then
  ok vl-build "$(tail -n 1 "$V/build.log")"
  "$LS" mapping --rtl verilator > "$V/vl.map" 2>&1
  timeout -k 30 1800 "$LS" selfcheck --rtl verilator --verilator "$VD" --mapping "$V/vl.map" < /dev/null > "$V/selfcheck.log" 2>&1
  src=$?
  if [ "$src" = 0 ] && grep -q '^SELFCHECK PASS' "$V/selfcheck.log"; then ok vl-selfcheck "$(grep '^SELFCHECK PASS' "$V/selfcheck.log")"
  else wrong vl-selfcheck "exit $src"; grep -E '^SELFCHECK' "$V/selfcheck.log" | head -n 20 | cut -c1-250; fi
  while read -r set name cores kind seed rows md5; do
    timeout -k 30 3600 "$LS" run "$W/stim/$name.stim" --rtl verilator --verilator "$VD" --mapping "$V/vl.map" < /dev/null > "$V/run/$name.log" 2>&1
    rc=$?
    res=$(grep '^RESULT' "$V/run/$name.log" | tail -n 1)
    echo "S11-VL-RUN stim=$name rc=$rc ${res:-no RESULT line}" | cut -c1-300
    if [ "$rc" = 0 ] && printf '%s\n' "$res" | grep -Eq '^RESULT 0 mismatches( \(|$)'; then vp=$((vp + 1))
    else grep -E '^(FIRST-MISMATCH|  MISMATCH|STOP-ROW|  DIFF|COUNTS|SELFCHECK problem)' "$V/run/$name.log" | head -n 16 | cut -c1-300 | sed "s/^/  /"; fi
  done < "$W/list"
  if [ "$vp" = "$n" ]; then ok vl-runs "$vp of $n runs 0 mismatches on --rtl verilator"; else wrong vl-runs "$vp of $n runs 0 mismatches on --rtl verilator"; fi
else
  tail -n 8 "$V/build.log" "$V/vgen.log" 2>/dev/null | cut -c1-250
  wrong vl-build "$(tail -n 1 "$V/build.log" 2>/dev/null)"
fi

echo "== 6 the runner's own red test"
S11_SELFTEST=1 W=$W/selftest bash "$0" > "$W/selftest.log" 2>&1
s0=$?
if [ "$s0" = 1 ] && grep -q '^S11-SET RESULT FAIL$' "$W/selftest.log" && grep -q '^S11-RUN .* verdict=FAIL ' "$W/selftest.log"; then
  ok 00-runner-exits-nonzero-on-failure "inner exit 1, $(grep '^S11-SET SUMMARY' "$W/selftest.log")"
else
  wrong 00-runner-exits-nonzero-on-failure "inner exit $s0; $(tail -n 3 "$W/selftest.log" | tr '\n' '|')"
fi

echo "== 7 closure report"
python3 tools/coverage/closure_report.py --root "$ROOT" "$W/cov" > "$W/closure.txt" 2> "$W/closure.err"
crc=$?
grep -E '^CLOSURE' "$W/closure.txt" | sed 's/^/S11-CLOSURE /'
head -n 5 "$W/closure.err" | sed 's/^/S11-CLOSURE-ERR /'
echo "S11-CLOSURE exit=$crc"
awk -F '\t' '$1 == "BIN" && $2 ~ /^(PKRX-0(39|66|67|74|75|77)|SHD-0(28|29|30|31|33)|INIT-026|SHIFT-018|LRN-012)$/' "$W/closure.txt" | sed 's/^/S11-BIN /'
grep -E '^(INVALID|VALIDITY)' "$W/closure.txt" | head -n 10 | sed 's/^/S11-CLOSURE /'
# (the report's fields are TAB-separated: run l2 read "CLOSURE<TAB>INCOMPLETE" as no CLOSURE line with '^CLOSURE ')
case $crc in 0 | 1) grep -q '^CLOSURE[[:space:]]' "$W/closure.txt" && ok closure "exit $crc $(grep '^CLOSURE[[:space:]]' "$W/closure.txt" | head -n 1 | tr '\t' ' ' | cut -c1-200)" || wrong closure "no CLOSURE line" ;; *) wrong closure "exit $crc" ;; esac
mkdir -p "$ROOT/_work/s11-out" && cp -r "$W/cov" "$W/closure.txt" "$ROOT/_work/s11-out/" 2>/dev/null
finish

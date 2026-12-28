#!/usr/bin/env bash
# test/lockstep/f/run-f.sh (engine V2, role 乙, 2026-11-21; plan row W4-F, main-session rulings 40 and 42): the engine
# V2 run set F on the full chip. Runs inside protoemu-hdl:w1-locked from the root of a tree with hw/ and tt/ of the pin
# (docs/plans/w4-f-v2/bmrun.sh stages it; _hw_commit names the pin). Contract: docs/plans/w4-f-v2/README.md section 4.
#
#   1 build test/lockstep/f/fset.exe and tools/lockstep/bin/lockstep.exe
#   2 the checker's own red test: fset.exe bad must print "FBAD OK ..." (every planted case fails)
#   3 generate: fset.exe gen DIR (every expectation checked on a fresh model run of the written stimulus); "FGEN OK"
#     wanted; on FGEN CHECK-FAIL the stimuli are still run (a finding)
#   4 the default table (lockstep.exe mapping) and its self-check on --rtl cyclesim (must PASS)
#   5 per stimulus: lockstep.exe run STIM --rtl model (must give exit 0, or 4 = MODEL-ONLY for kind herr), then
#     lockstep.exe run STIM --rtl cyclesim --mapping MAP --coverage COV --cov-model MODEL --cov-design hw@PIN
#     --cov-run f-NAME --cov-test NAME --cov-seed SEED; "F-V2-RUN stim=.. cores=.. kind=.. rows=.. md5=.. model=..
#     exit=.. group=.. | <RESULT line>"; group = the first mismatching row's first item (core index written <n>);
#     the first-mismatch block of a run with exit 1 ("F-V2-FIRST <stim> ...")
#   6 the closure report over the coverage files; "F-V2 SUMMARY stims=N zero=a mismatch=b error=c invalid=d
#     model_only=e other=f model_bad=g fbad=OK|WRONG fgen=OK|CHECK-FAIL|ERROR herr_ok=h"; "F-V2 RESULT PASS" iff every
#     stimulus of kind fw/dir gives exit 0, every herr stimulus exit 4, every model run is as wanted, FBAD OK, FGEN OK
# Exit 0 on PASS, 1 on FAIL, 2 on a runner error (build, mapping, self-check, no stimulus).
# F_V2_GEN_ONLY=1 (development, no verdict on the RTL): steps 1-3 and the --rtl model runs, then "F-V2 GEN-ONLY
# fbad=.. fgen=.. model_bad=.." and exit 0 iff all three are good, else 1.
# F_V2_SELFTEST=1: the runner's own red test: the rows core0.X and core0.Y swapped in the table, one firmware
# stimulus (f-fw-uart-tx): must print F-V2 RESULT FAIL with that run's exit 1, exit 1.
set -u
ROOT=$(pwd)
export DUNE_CACHE=disabled
W=${W:-_work/fv2}
rm -rf "$W" && mkdir -p "$W/cov" "$W/log" "$W/stim" || exit 2
B=$ROOT/_build/default
LS=$B/tools/lockstep/bin/lockstep.exe
FS=$B/test/lockstep/f/fset.exe
MODEL=${COV_MODEL:-419519a9db3dd21a37179320da4a5af785d587a6}
DESIGN=${COV_DESIGN:-}
die() { echo "F-V2 ERROR: $*"; echo "F-V2 RESULT FAIL"; exit 2; }
if [ -z "$DESIGN" ]; then
  [ -s _hw_commit ] || die "no COV_DESIGN and no _hw_commit file"
  DESIGN=hw@$(head -n 1 _hw_commit)
fi
echo "F-V2 INFO design=$DESIGN model=$MODEL"

echo "== 1 build"
dune build ./tools/lockstep/bin/lockstep.exe ./test/lockstep/f/fset.exe > "$W/build.log" 2>&1 || { tail -n 60 "$W/build.log"; die "build"; }
echo "F-V2 STEP build OK"

echo "== 2 the checker's red test (fset.exe bad)"
"$FS" bad > "$W/bad.log" 2>&1
brc=$?
grep -E '^FBAD ' "$W/bad.log" | cut -c1-300
fbad=WRONG
[ "$brc" = 0 ] && grep -q '^FBAD OK ' "$W/bad.log" && fbad=OK
echo "F-V2 STEP fbad $fbad exit=$brc $(tail -n 1 "$W/bad.log")"

echo "== 3 generate"
"$FS" gen "$W/stim" > "$W/gen.log" 2>&1
grc=$?
cut -c1-600 "$W/gen.log"
case $grc in 0) fgen=OK ;; 1) fgen=CHECK-FAIL ;; *) fgen=ERROR ;; esac
[ "$fgen" = OK ] && ! grep -q '^FGEN OK ' "$W/gen.log" && fgen=ERROR
echo "F-V2 STEP fgen $fgen exit=$grc"
[ -s "$W/stim/sets.txt" ] || die "no sets.txt"
grep -v '^#' "$W/stim/sets.txt" > "$W/list"
[ -s "$W/list" ] || die "no stimulus"
echo "F-V2 LIST $(grep -c . "$W/list") stimuli: $(awk '{print $4}' "$W/list" | sort | uniq -c | awk '{printf "%s=%s ", $2, $1}')"

if [ "${F_V2_GEN_ONLY:-0}" = 1 ]; then
  model_bad=0
  while read -r set name cores kind seed rows md5 lastc checks src; do
    "$LS" run "$W/stim/$name.stim" --rtl model > "$W/log/$name.model.log" 2>&1
    mrc=$?
    if [ "$kind" = herr ]; then want=4; else want=0; fi
    [ "$mrc" = "$want" ] || model_bad=$((model_bad + 1))
    echo "F-V2-MODEL $name kind=$kind rows=$rows exit=$mrc want=$want | $(tail -n 1 "$W/log/$name.model.log")"
  done < "$W/list"
  echo "F-V2 GEN-ONLY fbad=$fbad fgen=$fgen model_bad=$model_bad"
  [ "$fbad" = OK ] && [ "$fgen" = OK ] && [ "$model_bad" = 0 ] && exit 0
  exit 1
fi

echo "== 4 mapping and self-check"
"$LS" mapping > "$W/default.map" 2>&1 || die "lockstep.exe mapping"
MAP=$W/default.map
"$LS" selfcheck --rtl cyclesim --mapping "$MAP" > "$W/selfcheck.log" 2>&1
src=$?
cat "$W/selfcheck.log"
[ "$src" = 0 ] && grep -q '^SELFCHECK PASS' "$W/selfcheck.log" || die "self-check of the default table on --rtl cyclesim: exit $src"
echo "F-V2 STEP mapping OK the default table ($(grep -vc '^#' "$MAP") lines, $(grep -c ' const0 -$' "$MAP") const0 rows)"

if [ "${F_V2_SELFTEST:-0}" = 1 ]; then
  sed 's/^core0\.X node core0_x$/core0.X node core0_TMPY/; s/^core0\.Y node core0_y$/core0.Y node core0_x/; s/core0_TMPY$/core0_y/' "$MAP" > "$W/selftest.map"
  [ "$(diff "$MAP" "$W/selftest.map" | grep -c '^>')" = 2 ] || die "selftest: the X/Y swap did not apply"
  MAP=$W/selftest.map
  grep -E '^fset f-fw-uart-tx ' "$W/list" | head -n 1 > "$W/list1"
  [ -s "$W/list1" ] || die "selftest: no stimulus f-fw-uart-tx"
  mv "$W/list1" "$W/list"
  echo "F-V2 SELFTEST core0.X and core0.Y rows swapped, stimulus f-fw-uart-tx"
fi

echo "== 5 runs"
zero=0 mism=0 err=0 inv=0 monly=0 other=0 model_bad=0 herr_ok=0 bad_verdict=0
: > "$W/groups"
while read -r set name cores kind seed rows md5 lastc checks src; do
  f=$W/stim/$name.stim
  [ -f "$f" ] || die "no stimulus file $f"
  "$LS" run "$f" --rtl model > "$W/log/$name.model.log" 2>&1
  mrc=$?
  if [ "$kind" = herr ]; then want=4; else want=0; fi
  if [ "$mrc" != "$want" ]; then
    model_bad=$((model_bad + 1))
    echo "F-V2-MODEL-BAD $name exit=$mrc want=$want | $(tail -n 1 "$W/log/$name.model.log")"
  fi
  log=$W/log/$name.log
  "$LS" run "$f" --rtl cyclesim --mapping "$MAP" --coverage "$W/cov/f-$name.cov" --cov-model "$MODEL" --cov-design "$DESIGN" \
    --cov-run "f-$name" --cov-test "$name" --cov-seed "$seed" > "$log" 2>&1
  rc=$?
  last=$(tail -n 1 "$log")
  items=$(awk '/^FIRST-MISMATCH /{f=1; next} f && /^  MISMATCH /{for(i=1;i<=NF;i++) if($i ~ /^item=/) print substr($i,6); next} f {exit}' "$log")
  grp=-
  [ -n "$items" ] && grp=$(printf '%s\n' "$items" | head -n 1 | sed 's/^core[0-9]\./core<n>./; s/^pc\.[0-9]$/pc.<n>/; s/^\(port\|mon\)\.[0-9]\./\1.<n>./')
  case $rc in 0) zero=$((zero + 1)) ;; 1) mism=$((mism + 1)) ;; 2) err=$((err + 1)) ;; 3) inv=$((inv + 1)) ;; 4) monly=$((monly + 1)) ;; *) other=$((other + 1)) ;; esac
  if [ "$kind" = herr ]; then
    if [ "$rc" = 4 ]; then herr_ok=$((herr_ok + 1)); else bad_verdict=$((bad_verdict + 1)); fi
  elif [ "$rc" != 0 ]; then bad_verdict=$((bad_verdict + 1)); fi
  echo "F-V2-RUN stim=$name cores=$cores kind=$kind rows=$rows md5=$md5 model=$mrc exit=$rc group=$grp | $last"
  if [ "$rc" = 1 ]; then
    printf '%s\t%s\t%s\n' "$grp" "$name" "$(printf '%s' "$items" | tr '\n' ',')" >> "$W/groups"
    awk '/^FIRST-MISMATCH /{f=1; print; next} f && /^  /{print; next} f {exit}' "$log" | head -n 40 | sed "s/^/F-V2-FIRST $name /"
  elif [ "$rc" != 0 ] && [ "$kind" != herr ]; then
    printf '%s\t%s\t%s\n' "exit$rc" "$name" "-" >> "$W/groups"
  fi
done < "$W/list"
total=$(grep -c . "$W/list")
echo "F-V2 GROUPS (first mismatching row's first item):"
cut -f1 "$W/groups" | sort | uniq -c | while read -r n k; do echo "F-V2 GROUP $k stims=$n: $(awk -F '\t' -v k="$k" '$1 == k {printf "%s%s", (c++ ? "," : ""), $2}' "$W/groups")"; done

echo "== 6 closure report"
python3 tools/coverage/closure_report.py --root "$ROOT" "$W/cov" > "$W/closure.txt" 2> "$W/closure.err"
crc=$?
grep -E '^(COVERAGE-REPORT|TOOL|BINS|RECEIPTS|RUNSET|VALIDITY|INVALID|CLOSURE|COUNTS)' "$W/closure.txt" | sed 's/^/F-V2-CLOSURE /'
echo "F-V2-CLOSURE exit=$crc"
awk -F '\t' 'NR == FNR { if (FNR > 1) area[$1] = $2; next } $1 == "BIN" { a = ($2 in area) ? area[$2] : "?"; n[a "\t" $4]++; t[a]++ }
  END { for (k in n) { split(k, p, "\t"); s[p[1]] = s[p[1]] " " p[2] "=" n[k] } for (a in t) print "F-V2-AREA " a " bins=" t[a] s[a] }' \
  model/bins.tsv "$W/closure.txt" | sort
echo "F-V2 SUMMARY stims=$total zero=$zero mismatch=$mism error=$err invalid=$inv model_only=$monly other=$other model_bad=$model_bad fbad=$fbad fgen=$fgen herr_ok=$herr_ok closure_exit=$crc"
if [ "$bad_verdict" = 0 ] && [ "$model_bad" = 0 ] && [ "$fbad" = OK ] && [ "$fgen" = OK ] && [ "$total" -gt 0 ]; then echo "F-V2 RESULT PASS"; exit 0; fi
echo "F-V2 RESULT FAIL"
exit 1

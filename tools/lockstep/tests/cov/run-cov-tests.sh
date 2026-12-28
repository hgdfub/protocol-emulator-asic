#!/usr/bin/env bash
# tools/lockstep/tests/cov/run-cov-tests.sh: the tests of the W4-N coverage hook writer (role 乙, 2026-11-21; contract
# tools/lockstep/README.md H.8.1-H.8.6 and H.9 "W4-N coverage hook writer", tools/coverage/pred/README.md). Runs inside
# protoemu-hdl:w1-locked from the root of a tree holding dune-project, model/src, model/bins.tsv, tools/modelrun,
# tools/ditto, hw, tools/lockstep, test/lockstep/d and tools/coverage (closure_report.py and pred/).
#
#   usage: bash tools/lockstep/tests/cov/run-cov-tests.sh
#   env:   W          work directory (default _work/cov-tests; removed and made again)
#          COV_MODEL  the model commit written into the coverage files (--cov-model; default "unknown")
#          COV_TESTS_SELFTEST=1  the runner's own red test: one case with an inverted expectation, then exit 1
#
# Output: one "OK <case> <detail>" or "WRONG <case> <detail>" line per check, then "COV-TESTS SUMMARY ok=N wrong=M" and
# "COV-TESTS RESULT PASS|FAIL"; exit 0 iff PASS (M = 0 and N > 0), else 1.
set -u
ROOT=$(pwd)
W=${W:-$ROOT/_work/cov-tests}
MODEL=${COV_MODEL:-unknown}
rm -rf "$W" && mkdir -p "$W" || { echo "COV-TESTS RESULT FAIL: cannot make $W"; exit 1; }
export DUNE_CACHE=disabled
LS=$ROOT/_build/default/tools/lockstep/bin/lockstep.exe
TC=$ROOT/_build/default/tools/lockstep/tests/cov/test_cov.exe
DV=$ROOT/_build/default/test/lockstep/d/dv2.exe
PC=$ROOT/_build/default/tools/coverage/pred/check/predcheck.exe
CR=$ROOT/tools/coverage/closure_report.py
STIMNAME=d1-cls-alu
# corrected 2026-12-02 (W6-C3 round 2, docs/plans/w6-c3/README.md section 7 row 4a): README H.8.6 refusal 3b refuses
# --coverage under --rtl model before checks 4-8, so the runs and refusals that need a --coverage run use the Cyclesim
# side with a stated design (hw@cov-tests); the cases of checks 1, 2, 3 and the selfcheck and convert refusals stay on
# --rtl model (they come first). Measured: docs/plans/w6-c3/README.md section 8 (the old commands on the new lockstep.exe).
V2=(--rtl cyclesim --cov-design hw@cov-tests)
nok=0 nwrong=0
ok() { nok=$((nok + 1)); local c=$1; shift; echo "OK $c $*"; }
wrong() { nwrong=$((nwrong + 1)); local c=$1; shift; echo "WRONG $c $*"; }
finish() {
  echo "COV-TESTS SUMMARY ok=$nok wrong=$nwrong"
  if [ "$nwrong" = 0 ] && [ "$nok" -gt 0 ]; then echo "COV-TESTS RESULT PASS"; exit 0; fi
  echo "COV-TESTS RESULT FAIL"; exit 1
}
# cli NAME EXIT LAST -- CMD...: the command must exit EXIT and its last stdout line must be LAST exactly
cli() {
  local name=$1 want=$2 last=$3; shift 4
  "$@" > "$W/$name.out" 2> "$W/$name.err" < /dev/null
  local rc=$?
  local got; got=$(tail -n 1 "$W/$name.out")
  if [ "$rc" = "$want" ] && [ "$got" = "$last" ]; then ok "$name" "exit $rc: $got"; else wrong "$name" "exit $rc (want $want): $got (want $last)"; fi
}
# closure NAME DIR: the closure report of DIR into $W/NAME.rep; sets crc
closure() { python3 "$CR" --root "$ROOT" "$2" > "$W/$1.rep" 2> "$W/$1.rep.err"; crc=$?; }
tab=$'\t'

# pred_want DIR: the pred lines a file written by a lockstep.exe built from DIR must have (tools/coverage/README.md
# C.3 round 2): one per .ml and .mli file directly in DIR/tools/coverage/pred, in name order (W6-C3 round 2)
pred_want() {
  (cd "$1/tools/coverage/pred" && for f in $(ls | LC_ALL=C sort); do
     case $f in *.ml | *.mli) [ -f "$f" ] && printf 'pred\tpred/%s=%s\n' "$f" "$(sha256sum "$f" | cut -d' ' -f1)" ;; esac
   done)
}
# pred_check NAME FILE DIR: FILE's pred lines are pred_want DIR
pred_check() {
  local want got
  want=$(pred_want "$3")
  got=$(grep "^pred${tab}" "$2")
  if [ -n "$want" ] && [ "$got" = "$want" ]; then ok "$1" "$(printf '%s\n' "$got" | wc -l) pred lines = $3/tools/coverage/pred"
  else wrong "$1" "$(printf '%s' "$got" | grep -c .) pred lines, want $(printf '%s\n' "$want" | grep -c .) ($(printf '%s' "$got" | head -n 1 | tr '\t' ' '))"; fi
}

build() { # build ROOTDIR TARGET...: one dune build in ROOTDIR
  local r=$1; shift
  (cd "$r" && dune build --root . "$@") > "$W/build-$(basename "$r").log" 2>&1
}

if [ "${COV_TESTS_SELFTEST:-0}" = 1 ]; then
  if build "$ROOT" ./tools/lockstep/bin/lockstep.exe; then
    # inverted on purpose: "lockstep.exe names" prints the export list and exits 0; this case wants exit 3 and "never"
    cli selftest-inverted 3 never -- "$LS" names
  else
    wrong selftest-build "(see $W/build-*.log)"
  fi
  finish
fi

echo "== 00 the runner's own red test"
COV_TESTS_SELFTEST=1 W=$W/selftest bash "$0" > "$W/selftest.log" 2>&1
s0=$?
if [ "$s0" = 1 ] && [ "$(tail -n 1 "$W/selftest.log")" = "COV-TESTS RESULT FAIL" ] && grep -q '^WRONG selftest-inverted ' "$W/selftest.log"; then
  ok 00-runner-exits-nonzero-on-failure "inner exit 1, $(grep '^COV-TESTS SUMMARY' "$W/selftest.log")"
else
  wrong 00-runner-exits-nonzero-on-failure "inner exit $s0; $(tail -n 3 "$W/selftest.log" | tr '\n' '|')"
fi

echo "== build (python3: $(python3 --version 2>&1))"
if build "$ROOT" ./tools/lockstep/bin/lockstep.exe ./tools/lockstep/tests/cov/test_cov.exe ./test/lockstep/d/dv2.exe ./tools/coverage/pred/check/predcheck.exe; then
  ok build "lockstep.exe test_cov.exe dv2.exe predcheck.exe"
else
  wrong build "(see build-$(basename "$ROOT").log)"; tail -n 40 "$W/build-$(basename "$ROOT").log"; finish
fi

echo "== unit tests (test_cov.exe)"
mkdir -p "$W/unit"
"$TC" unit "$W/unit" > "$W/unit.log" 2>&1
urc=$?
grep -E '^(OK|WRONG) ' "$W/unit.log"
usum=$(grep '^COV-UNIT SUMMARY' "$W/unit.log" | tail -n 1)
if [ "$urc" = 0 ] && [[ $usum == "COV-UNIT SUMMARY ok="*" wrong=0" ]]; then ok unit "$usum"; else wrong unit "exit $urc: ${usum:-no summary; $(tail -n 2 "$W/unit.log" | tr '\n' '|')}"; fi

echo "== the known stimulus (D-dir set $STIMNAME)"
"$DV" gen "$W/d" > "$W/gen.log" 2>&1
STIM=$W/d/$STIMNAME.stim
want_md5=$(awk -v n="$STIMNAME" '$2 == n { print $7 }' "$ROOT/test/lockstep/d/sets.txt")
got_md5=$(md5sum "$STIM" 2>/dev/null | cut -d' ' -f1)
if [ -n "$want_md5" ] && [ "$got_md5" = "$want_md5" ]; then ok stimulus "$STIMNAME md5 $got_md5 = test/lockstep/d/sets.txt"
else wrong stimulus "$STIMNAME md5 ${got_md5:-none}, sets.txt ${want_md5:-none}"; finish; fi

echo "== the fake tree (covpred = the fake batch of tools/lockstep/tests/cov/fake_batch.ml)"
FT=$W/fake
mkdir -p "$FT"
(cd "$ROOT" && tar --exclude=./_work --exclude=./_build -cf - .) | tar -xf - -C "$FT"
cp "$ROOT/tools/lockstep/tests/cov/fake_batch.ml" "$FT/tools/coverage/pred/fake_batch.ml"
cp "$ROOT/tools/lockstep/tests/cov/fake/covpred.ml" "$FT/tools/coverage/pred/covpred.ml"
if build "$FT" ./tools/lockstep/bin/lockstep.exe ./tools/coverage/pred/check/predcheck.exe; then ok fake-build "lockstep.exe predcheck.exe"
else wrong fake-build "(see build-fake.log)"; tail -n 30 "$W/build-fake.log"; finish; fi
FLS=$FT/_build/default/tools/lockstep/bin/lockstep.exe
FPC=$FT/_build/default/tools/coverage/pred/check/predcheck.exe

mkdir -p "$W/set1" "$W/set2" "$W/set3" "$W/set4" "$W/set5" "$W/pcout"
F1=$W/set1/$STIMNAME.cov
"$FLS" run "$STIM" "${V2[@]}" --coverage "$F1" --cov-model "$MODEL" > "$W/fake-cli-pass.out" 2>&1
frc=$?
flast=$(tail -n 1 "$W/fake-cli-pass.out")
if [ "$frc" = 0 ] && [[ $flast == "RESULT 0 mismatches"* ]] && [ -f "$F1" ]; then ok fake-cli-pass "exit 0: $flast"
else wrong fake-cli-pass "exit $frc, file $( [ -f "$F1" ] && echo yes || echo no ): $flast"; fi
# W6-C3 round 2 (C.3 pred, H.8.3; written before the writer change): the file names the fake tree's predicate files
pred_check fake-pred-lines "$F1" "$FT"

"$TC" expect "$STIM" > "$W/expect.txt" 2>&1
closure set1 "$W/set1"
if [ "$crc" = 1 ] && grep -q "^CLOSURE${tab}INCOMPLETE${tab}" "$W/set1.rep" && ! grep -q "^INVALID${tab}" "$W/set1.rep"; then
  ok closure-pass-valid "rc 1, $(grep "^CLOSURE${tab}" "$W/set1.rep" | tr '\t' ' ')"
else
  wrong closure-pass-valid "rc $crc: $(grep -E "^(CLOSURE|INVALID)${tab}" "$W/set1.rep" | head -n 4 | tr '\t\n' ' |')"
fi
if grep -q "^RUN${tab}$STIMNAME${tab}lockstep${tab}.*${tab}passing${tab}" "$W/set1.rep"; then ok closure-pass-run-line "passing"
else wrong closure-pass-run-line "$(grep "^RUN${tab}" "$W/set1.rep" | tr '\t' ' ')"; fi
# every fake bin: kind, status, cases, counted and the first counted hit's cycle as test_cov.exe expect computed them
nexp=0 nbad=0 bad1=
while read -r tag id kind status cases counted first; do
  [ "$tag" = EXPECT-BIN ] || continue
  nexp=$((nexp + 1))
  line=$(grep "^BIN${tab}$id${tab}" "$W/set1.rep")
  got=$(printf '%s\n' "$line" | awk -F'\t' '{ c = $7; if (c != "-") { sub(/.*cycle=/, "", c) } ; print $3, $4, $5, $6, c }')
  if [ "$got" != "$kind $status $cases $counted $first" ]; then nbad=$((nbad + 1)); [ -z "$bad1" ] && bad1="$id: report '$got', want '$kind $status $cases $counted $first'"; fi
done < "$W/expect.txt"
if [ "$nexp" = 12 ] && [ "$nbad" = 0 ]; then ok closure-pass-bins "12 fake bins as computed"
else wrong closure-pass-bins "$nexp expected lines, $nbad differ; ${bad1:-$(tail -n 2 "$W/expect.txt" | tr '\n' '|')}"; fi

# a failing run's hits are listed and never counted
cp "$F1" "$W/set2/"
"$TC" write fail "$STIM" "$W/set2/fail.cov" > "$W/write-fail.out" 2>&1
wrc=$?
closure set2 "$W/set2"
same=1
for id in $(awk '$1 == "EXPECT-BIN" { print $2 }' "$W/expect.txt"); do
  a=$(grep "^BIN${tab}$id${tab}" "$W/set1.rep" | cut -f 5,6,7)
  b=$(grep "^BIN${tab}$id${tab}" "$W/set2.rep" | cut -f 5,6,7)
  [ "$a" = "$b" ] || same=0
done
if [ "$wrc" = 0 ] && [ "$crc" = 1 ] && [ "$same" = 1 ] && grep -q "^UNCOUNTED${tab}fake-fail${tab}failing:verdict=FAIL,mismatches=1${tab}" "$W/set2.rep"; then
  ok closure-failing-run-not-counted "$(grep "^UNCOUNTED${tab}fake-fail" "$W/set2.rep" | tr '\t' ' ')"
else
  wrong closure-failing-run-not-counted "write exit $wrc ($(tail -n 1 "$W/write-fail.out")), closure rc $crc, counts equal $same, $(grep -E "^(UNCOUNTED|INVALID)${tab}" "$W/set2.rep" | head -n 3 | tr '\t\n' ' |')"
fi

# a host-error run: valid; the error DIAG bin counts in herr, the other herr hits do not
"$TC" write herr - "$W/set3/herr.cov" > "$W/write-herr.out" 2>&1
wrc=$?
closure set3 "$W/set3"
b62=$(grep "^BIN${tab}BEG-062${tab}" "$W/set3.rep" | cut -f 4,5)
if [ "$wrc" = 0 ] && [ "$crc" = 1 ] && ! grep -q "^INVALID${tab}" "$W/set3.rep" && [ "$b62" = "CLOSED${tab}1/1" ] \
   && grep -q "^UNCOUNTED${tab}fake-herr${tab}passing:not-taken${tab}" "$W/set3.rep" && grep -q "^RUN${tab}fake-herr${tab}lockstep${tab}.*herr=1${tab}.*${tab}passing${tab}" "$W/set3.rep"; then
  ok closure-herr "BEG-062 $(printf '%s' "$b62" | tr '\t' ' '), $(grep "^UNCOUNTED${tab}fake-herr" "$W/set3.rep" | tr '\t' ' ')"
else
  wrong closure-herr "write exit $wrc ($(tail -n 1 "$W/write-herr.out")), rc $crc, BEG-062 '$b62', $(grep -E "^(INVALID|UNCOUNTED|RUN)${tab}" "$W/set3.rep" | head -n 4 | tr '\t\n' ' |')"
fi

# a model-only file: valid
cp "$F1" "$W/set4/"
"$TC" write mo "$STIM" "$W/set4/mo.cov" > "$W/write-mo.out" 2>&1
wrc=$?
closure set4 "$W/set4"
if [ "$wrc" = 0 ] && [ "$crc" = 1 ] && ! grep -q "^INVALID${tab}" "$W/set4.rep" && grep -q "^RUN${tab}fake-mo${tab}model-only${tab}.*${tab}passing${tab}" "$W/set4.rep"; then
  ok closure-model-only "$(grep "^RUNSET${tab}" "$W/set4.rep" | tr '\t' ' ')"
else
  wrong closure-model-only "write exit $wrc, rc $crc, $(grep -E "^(INVALID|RUN)${tab}" "$W/set4.rep" | head -n 4 | tr '\t\n' ' |')"
fi

# a planted META-001 hit makes the report INVALID
cp "$F1" "$W/set5/"
"$TC" write meta "$STIM" "$W/set5/meta.cov" > "$W/write-meta.out" 2>&1
wrc=$?
closure set5 "$W/set5"
if [ "$wrc" = 0 ] && [ "$crc" = 3 ] && grep -q "^CLOSURE${tab}INVALID${tab}" "$W/set5.rep" && grep -q "^INVALID${tab}meta-hit${tab}" "$W/set5.rep"; then
  ok closure-meta-hit-invalid "$(grep "^INVALID${tab}meta-hit" "$W/set5.rep" | head -n 1 | tr '\t' ' ')"
else
  wrong closure-meta-hit-invalid "write exit $wrc, rc $crc, $(grep -E "^(CLOSURE|INVALID)${tab}" "$W/set5.rep" | head -n 3 | tr '\t\n' ' |')"
fi

# a scope run with --coverage: the H.10 item 5 ERROR, no file
cli fake-cli-scope 2 "RESULT scope=D ERROR: coverage hooks are not run in a scope run (H.10)" -- "$FLS" run "$STIM" "${V2[@]}" --scope D --coverage "$W/scope.cov" --cov-model "$MODEL"
if [ ! -e "$W/scope.cov" ]; then ok fake-cli-scope-no-file "no $W/scope.cov"; else wrong fake-cli-scope-no-file "a scope run wrote $W/scope.cov"; fi
# an existing file is refused and left alone
h0=$(sha256sum "$F1" | cut -d' ' -f1)
cli fake-cli-exists 2 "RESULT ERROR: --coverage $F1 exists; a coverage file is never overwritten" -- "$FLS" run "$STIM" "${V2[@]}" --coverage "$F1" --cov-model "$MODEL"
if [ "$(sha256sum "$F1" | cut -d' ' -f1)" = "$h0" ]; then ok fake-cli-exists-unchanged "sha256 $h0"; else wrong fake-cli-exists-unchanged "the file changed"; fi
# (added after run G1: rerunning the same stimulus writes the same bytes, so the check above cannot see an overwrite of
#  F1; a placeholder with other content can)
PH=$W/set1-placeholder.cov
printf 'placeholder, not a coverage file\n' > "$PH"
cli fake-cli-exists-other 2 "RESULT ERROR: --coverage $PH exists; a coverage file is never overwritten" -- "$FLS" run "$STIM" "${V2[@]}" --coverage "$PH" --cov-model "$MODEL"
if [ "$(cat "$PH")" = "placeholder, not a coverage file" ]; then ok fake-cli-exists-other-unchanged "placeholder kept"; else wrong fake-cli-exists-other-unchanged "the placeholder was overwritten"; fi

# the batch check on the fake batch: PASS, and its model-only files are valid
cli fake-predcheck 0 "PRED-CHECK RESULT PASS" -- "$FPC" --out "$W/pcout" --model "$MODEL"
closure pcout "$W/pcout"
if [ "$crc" = 1 ] && ! grep -q "^INVALID${tab}" "$W/pcout.rep" && [ -f "$W/pcout/fake-s1.cov" ]; then ok fake-predcheck-files-valid "$(grep "^RUNSET${tab}" "$W/pcout.rep" | tr '\t' ' ')"
else wrong fake-predcheck-files-valid "rc $crc, $(grep -E "^(INVALID|RUNSET)${tab}" "$W/pcout.rep" | head -n 3 | tr '\t\n' ' |')"; fi
# a registry with a surviving plant: FAIL, exit 1
cp "$ROOT/tools/lockstep/tests/cov/fake/covpred_bad.ml" "$FT/tools/coverage/pred/covpred.ml"
if build "$FT" ./tools/coverage/pred/check/predcheck.exe; then
  cli fake-predcheck-survivor 1 "PRED-CHECK RESULT FAIL" -- "$FPC"
  if grep -q '^PRED-CHECK PLANT fakebad dec002-same-as-real target=DEC-002 SURVIVED' "$W/fake-predcheck-survivor.out"; then ok fake-predcheck-survivor-line "SURVIVED printed"
  else wrong fake-predcheck-survivor-line "no SURVIVED line"; fi
else
  wrong fake-predcheck-survivor "build failed (see build-fake.log)"
fi

echo "== a tree without tools/coverage/pred"
NT=$W/nopred
mkdir -p "$NT"
(cd "$ROOT" && tar --exclude=./_work --exclude=./_build --exclude=./tools/coverage/pred -cf - .) | tar -xf - -C "$NT"
if [ ! -e "$NT/tools/coverage/pred" ] && build "$NT" ./tools/lockstep/bin/lockstep.exe; then
  ok nopred-build "lockstep.exe builds without tools/coverage/pred"
  NLS=$NT/_build/default/tools/lockstep/bin/lockstep.exe
  "$NLS" run "$STIM" --rtl model > "$W/nopred-run.out" 2>&1
  nrc=$?
  if [ "$nrc" = 0 ] && [[ $(tail -n 1 "$W/nopred-run.out") == "RESULT 0 mismatches"* ]]; then ok nopred-run "$(tail -n 1 "$W/nopred-run.out")"
  else wrong nopred-run "exit $nrc: $(tail -n 1 "$W/nopred-run.out")"; fi
  cli nopred-coverage 2 "RESULT ERROR: --coverage: this lockstep.exe was built without tools/coverage/pred (README H.8.6)" -- "$NLS" run "$STIM" --rtl model --coverage "$W/np.cov" --cov-model "$MODEL"
  [ ! -e "$W/np.cov" ] || wrong nopred-coverage-file "a file was written"
else
  wrong nopred-build "(see build-nopred.log)"; tail -n 20 "$W/build-nopred.log"
fi

echo "== the real tree"
F=$W/real.cov
cli real-1-cov-without-coverage 2 "RESULT ERROR: --cov-model needs --coverage" -- "$LS" run "$STIM" --rtl model --cov-model "$MODEL"
cli real-3-fault 2 "RESULT ERROR: --coverage with --fault: a run with planted faults is not a V2 run (README H.8.6)" -- "$LS" run "$STIM" --rtl model --coverage "$F" --cov-model "$MODEL" --fault flip:core0_y:0@5
cli real-4-no-model 2 "RESULT ERROR: --coverage needs --cov-model COMMIT" -- "$LS" run "$STIM" "${V2[@]}" --coverage "$F"
cli real-5-cyclesim-design 2 "RESULT ERROR: --coverage under --rtl cyclesim needs --cov-design ID" -- "$LS" run "$STIM" --rtl cyclesim --coverage "$F" --cov-model "$MODEL"
cli real-6-word 2 "RESULT ERROR: --coverage: test a b is not a C.3 word" -- "$LS" run "$STIM" "${V2[@]}" --coverage "$F" --cov-model "$MODEL" --cov-test "a b"
cli real-7-no-dir 2 "RESULT ERROR: --coverage $W/nodir/x.cov: directory $W/nodir does not exist" -- "$LS" run "$STIM" "${V2[@]}" --coverage "$W/nodir/x.cov" --cov-model "$MODEL"
cli real-selfcheck 2 "RESULT ERROR: --coverage is for lockstep.exe run only" -- "$LS" selfcheck --rtl model --coverage "$F" --cov-model "$MODEL"
cli real-convert 2 "CONVERT ERROR: --coverage is for lockstep.exe run only" -- "$LS" convert modelrun tools/modelrun/test/fixtures/drive20.txt "$W/c.stim" --coverage "$F"
# W6-C3 round 2 (H.8.6 refusal 3b, review section 3 1; written before the refusal)
cli real-3b-rtl-model 2 "RESULT ERROR: --coverage under --rtl model: the model adapter is not an RTL; not a V2 run (README H.8.6)" -- "$LS" run "$STIM" --rtl model --coverage "$F" --cov-model "$MODEL"
cli real-3b-rtl-model-design 2 "RESULT ERROR: --coverage under --rtl model: the model adapter is not an RTL; not a V2 run (README H.8.6)" -- "$LS" run "$STIM" --rtl model --coverage "$F" --cov-model "$MODEL" --cov-design hw@cov-tests
[ ! -e "$F" ] && ok real-no-file "no file from the refused runs" || wrong real-no-file "a refused run wrote $F"
# check 8 while the real registry has no META-001; a valid file once it has
mkdir -p "$W/real"
"$LS" run "$STIM" "${V2[@]}" --coverage "$W/real/r.cov" --cov-model "$MODEL" > "$W/real-registry.out" 2>&1
rrc=$?
rlast=$(tail -n 1 "$W/real-registry.out")
if [ "$rrc" = 2 ] && [[ $rlast == "RESULT ERROR: --coverage: predicates: "*META-001* ]] && [ ! -e "$W/real/r.cov" ]; then
  ok real-8-registry "no batch registers META-001 yet: $rlast"
elif [ "$rrc" = 0 ] && [ -f "$W/real/r.cov" ]; then
  closure real "$W/real"
  pred_check real-pred-lines "$W/real/r.cov" "$ROOT"  # W6-C3 round 2
  if [ "$crc" = 1 ] || [ "$crc" = 0 ]; then ok real-8-registry "registered batches: the file is valid (closure rc $crc)"
  else wrong real-8-registry "closure rc $crc: $(grep -E "^(INVALID|CLOSURE)${tab}" "$W/real.rep" | head -n 3 | tr '\t\n' ' |')"; fi
else
  wrong real-8-registry "exit $rrc: $rlast"
fi
"$PC" > "$W/real-predcheck.out" 2>&1
prc=$?
plast=$(tail -n 1 "$W/real-predcheck.out")
if { [ "$prc" = 0 ] && [ "$plast" = "PRED-CHECK RESULT PASS" ]; } || { [ "$prc" = 1 ] && [ "$plast" = "PRED-CHECK RESULT FAIL" ]; }; then
  ok real-predcheck-exit-agrees "exit $prc: $plast ($(grep '^PRED-CHECK SUMMARY' "$W/real-predcheck.out"))"
else
  wrong real-predcheck-exit-agrees "exit $prc: $plast"
fi
libs=$(grep -c '(libraries' "$ROOT/tools/coverage/pred/dune")
if [ "$libs" = 1 ] && grep -Eq '^ *\(libraries lockstep modelrun_model\) *$' "$ROOT/tools/coverage/pred/dune"; then ok pred-dune-libraries "exactly: lockstep modelrun_model"
else wrong pred-dune-libraries "$(grep '(libraries' "$ROOT/tools/coverage/pred/dune")"; fi

finish

#!/usr/bin/env bash
# tools/coverage/diagrun/run-diagrun-tests.sh (W6-C3 round 2, role 乙, 2026-12-02; written before diagrun.ml): the
# tests of diagrun.exe, the K2 model-only DIAG runner. Contract: docs/plans/w6-c3/README.md section 3 and section 9
# (the CLI below). Runs inside protoemu-hdl:w1-locked from the root of a tree holding dune-project, model/src,
# tools/lockstep, tools/coverage (closure_report.py, pred/, diagrun/), test/lockstep/d and docs/plans/w4-runset.
#
#   diagrun.exe STIMLIST OUTDIR --cov-model COMMIT
#     STIMLIST: one "<run id> <stimulus path>" per line ('#' lines and empty lines skipped); OUTDIR must exist.
#     Every check comes before the first run (exit 2, "DIAGRUN ERROR: <why>" last, nothing written): usage; built
#     without tools/coverage/pred; OUTDIR not a directory; a list line that is not two words; a run id that is not a
#     C.3 run id or is given twice; a stimulus that cannot be read; OUTDIR/<run>.cov or OUTDIR/<run>.out exists; the
#     predicate list (H.8.5); an empty list.
#     Per stimulus, in list order: OUTDIR/<run>.cov (Covfile.model_only, every registered predicate, the pred lines of
#     the build; header run=test=<run>, seed -, model COMMIT, stimulus <path>@md5:<hex>) and OUTDIR/<run>.out, exactly
#       MODEL-ONLY-RUN run=<run> stim=<path> md5=<hex> build=<Stim.build_to_string> rows=<N>
#     (corrected 2026-12-02 after run r2job-20261202102129, the check below unchanged: Stim.build_to_string separates
#     its fields by spaces, and the check wants build=<one word>; the build value is written with each space as ",")
#       RESULT PASS (<N> rows)        or        RESULT ERROR: <why>
#     stdout "DIAGRUN RUN <run> | <RESULT line>" per stimulus, last "DIAGRUN SUMMARY runs=<n> pass=<p> error=<e>";
#     exit 0 iff e = 0, else 1.
#
#   env: W (default _work/diagrun-tests), COV_MODEL (40 hex; default 763ce688..., the run set's model delivery)
# Output: "OK <case> ..." / "WRONG <case> ..." lines, "DIAGRUN-TESTS SUMMARY ok=N wrong=M", "DIAGRUN-TESTS RESULT
# PASS|FAIL"; exit 0 iff PASS.
set -u
ROOT=$(pwd)
W=${W:-$ROOT/_work/diagrun-tests}
MODEL=${COV_MODEL:-763ce6887d672c01d169cb8e4cfb1e2c8fa3f87a}
rm -rf "$W" && mkdir -p "$W" || { echo "DIAGRUN-TESTS RESULT FAIL: cannot make $W"; exit 1; }
export DUNE_CACHE=disabled
DR=$ROOT/_build/default/tools/coverage/diagrun/diagrun.exe
DV=$ROOT/_build/default/test/lockstep/d/dv2.exe
CR=$ROOT/tools/coverage/closure_report.py
CM=$ROOT/docs/plans/w4-runset/covmanifest.py
tab=$'\t'
nok=0 nwrong=0
ok() { nok=$((nok + 1)); local c=$1; shift; echo "OK $c $*"; }
wrong() { nwrong=$((nwrong + 1)); local c=$1; shift; echo "WRONG $c $*"; }
finish() {
  echo "DIAGRUN-TESTS SUMMARY ok=$nok wrong=$nwrong"
  if [ "$nwrong" = 0 ] && [ "$nok" -gt 0 ]; then echo "DIAGRUN-TESTS RESULT PASS"; exit 0; fi
  echo "DIAGRUN-TESTS RESULT FAIL"; exit 1
}
# refuse NAME LAST -- CMD...: exit 2, last stdout line LAST, and OUTDIR $W/r unchanged (its listing and sha256)
refuse() {
  local name=$1 last=$2; shift 3
  local before after got rc
  before=$(cd "$W/r" && find . -type f | LC_ALL=C sort | xargs -r sha256sum)
  "$@" > "$W/$name.out" 2>&1 < /dev/null
  rc=$?
  got=$(tail -n 1 "$W/$name.out")
  after=$(cd "$W/r" && find . -type f | LC_ALL=C sort | xargs -r sha256sum)
  if [ "$rc" = 2 ] && [ "$got" = "$last" ] && [ "$before" = "$after" ]; then ok "$name" "exit 2: $got"
  else wrong "$name" "exit $rc (want 2): $got (want $last); outdir unchanged: $([ "$before" = "$after" ] && echo yes || echo no)"; fi
}

echo "== build"
if (dune build --root . ./tools/coverage/diagrun/diagrun.exe ./test/lockstep/d/dv2.exe) > "$W/build.log" 2>&1; then ok build "diagrun.exe dv2.exe"
else wrong build "(see $W/build.log)"; tail -n 30 "$W/build.log"; finish; fi

echo "== stimuli"
"$DV" gen "$W/d" > "$W/gen.log" 2>&1
SA=$W/d/d1-cls-alu.stim
SB=$W/d/d1-run-start-timing.stim
if [ -f "$SA" ] && [ -f "$SB" ]; then ok stimuli "$(md5sum "$SA" | cut -c1-12) $(md5sum "$SB" | cut -c1-12)"
else wrong stimuli "not generated (see $W/gen.log)"; finish; fi

echo "== a run of two stimuli"
mkdir -p "$W/r"
printf '# K2 test list\n\nk2-a %s\nk2-b\t%s\n' "$SA" "$SB" > "$W/list.txt"
"$DR" "$W/list.txt" "$W/r" --cov-model "$MODEL" > "$W/run.out" 2>&1 < /dev/null
rc=$?
last=$(tail -n 1 "$W/run.out")
if [ "$rc" = 0 ] && [ "$last" = "DIAGRUN SUMMARY runs=2 pass=2 error=0" ]; then ok run "exit 0: $last"; else wrong run "exit $rc: $last"; fi
for id in k2-a k2-b; do
  s=$SA; [ "$id" = k2-b ] && s=$SB
  c=$W/r/$id.cov o=$W/r/$id.out
  if [ ! -f "$c" ] || [ ! -f "$o" ]; then wrong "files-$id" "cov $([ -f "$c" ] && echo yes || echo no) out $([ -f "$o" ] && echo yes || echo no)"; continue; fi
  ok "files-$id" "$id.cov $id.out"
  md5=$(md5sum "$s" | cut -d' ' -f1)
  n=$(awk -F '\t' '$1 == "cycles" { print $2; exit }' "$c")
  l1=$(sed -n 1p "$o") l2=$(sed -n 2p "$o") nl=$(wc -l < "$o")
  if [ "$nl" = 2 ] && [[ $l1 =~ ^MODEL-ONLY-RUN\ run=$id\ stim=$s\ md5=$md5\ build=[^\ ]+\ rows=$n$ ]] && [ "$l2" = "RESULT PASS ($n rows)" ]; then
    ok "raw-$id" "$l2"
  else wrong "raw-$id" "lines $nl: $l1 | $l2 (cycles $n, md5 $md5)"; fi
  hv=$(awk -F '\t' '$1 == "declare" { exit } $1 == "run" || $1 == "test" || $1 == "seed" || $1 == "source" || $1 == "model" || $1 == "stimulus" || $1 == "verdict" { printf "%s=%s ", $1, $2 }' "$c")
  want="run=$id test=$id seed=- source=model-only model=$MODEL stimulus=$s@md5:$md5 verdict=PASS "
  if [ "$hv" = "$want" ]; then ok "header-$id" "${hv% }"; else wrong "header-$id" "$hv (want $want)"; fi
  pw=$(cd "$ROOT/tools/coverage/pred" && for f in $(ls | LC_ALL=C sort); do
         case $f in *.ml | *.mli) [ -f "$f" ] && printf 'pred\tpred/%s=%s\n' "$f" "$(sha256sum "$f" | cut -d' ' -f1)" ;; esac; done)
  pg=$(grep "^pred${tab}" "$c")
  if [ -n "$pw" ] && [ "$pg" = "$pw" ]; then ok "pred-$id" "$(printf '%s\n' "$pg" | wc -l) pred lines = tools/coverage/pred"
  else wrong "pred-$id" "$(printf '%s' "$pg" | grep -c .) pred lines, want $(printf '%s\n' "$pw" | grep -c .)"; fi
  rl=$(grep -c "^DIAGRUN RUN $id | RESULT PASS ($n rows)\$" "$W/run.out")
  [ "$rl" = 1 ] && ok "stdout-$id" "one DIAGRUN RUN line" || wrong "stdout-$id" "$rl DIAGRUN RUN lines"
done

echo "== the files in a manifest (C.16 model-only rows) and the closure tool"
printf 'model-only %s %s\nmodel-only %s %s\n' "$W/r/k2-a.cov" "$W/r/k2-a.out" "$W/r/k2-b.cov" "$W/r/k2-b.out" > "$W/rows.txt"
python3 -I "$CM" write --root "$ROOT" --out "$W/manifest.tsv" --model "$MODEL" --rtl "$(printf '0%.0s' $(seq 40))" "$W/rows.txt" > "$W/cm.out" 2>&1
crc=$?
python3 -I "$CR" --root "$ROOT" --manifest "$W/manifest.tsv" "$W/r" > "$W/closure.txt" 2> "$W/closure.err"
krc=$?
# the binding of the runner's files (C.16 checks manifest and pins, C.3 format, C.6 runset) must hold; the tree's
# cases.tsv and reviewed.tsv need not cover every registered bin, so INVALID cases/reviewed/changes lines are allowed
inv=$(grep -cE "^INVALID${tab}(manifest|pins|format|runset|read)${tab}" "$W/closure.txt")
if [ "$crc" = 0 ] && { [ "$krc" = 0 ] || [ "$krc" = 1 ] || [ "$krc" = 3 ]; } && [ "$inv" = 0 ] && grep -q "^CLOSURE${tab}" "$W/closure.txt"; then
  ok closure-manifest "writer exit 0; closure exit $krc, no INVALID manifest/pins/format/runset/read; $(grep -E "^(OFFICIAL|CLOSURE)${tab}" "$W/closure.txt" | tr '\t\n' ' |')"
else
  wrong closure-manifest "writer exit $crc ($(tail -n 1 "$W/cm.out")), closure exit $krc, binding INVALID $inv: $(grep -E "^(INVALID|CLOSURE)${tab}" "$W/closure.txt" | head -n 4 | tr '\t\n' ' |')"
fi

echo "== refusals (nothing written)"
refuse refuse-exists "DIAGRUN ERROR: $W/r/k2-a.cov exists; a coverage file is never overwritten" -- "$DR" "$W/list.txt" "$W/r" --cov-model "$MODEL"
mkdir -p "$W/r2"
cp "$W/r/k2-b.out" "$W/r2/k2-b.out"
refuse refuse-raw-exists "DIAGRUN ERROR: $W/r2/k2-b.out exists; a raw output is never overwritten" -- "$DR" "$W/list.txt" "$W/r2" --cov-model "$MODEL"
[ "$(ls "$W/r2")" = k2-b.out ] && ok refuse-raw-exists-nothing "only the planted file" || wrong refuse-raw-exists-nothing "$(ls "$W/r2" | tr '\n' ' ')"
mkdir -p "$W/r3"
printf 'k2-a %s extra\n' "$SA" > "$W/l-three.txt"
refuse refuse-three-words "DIAGRUN ERROR: $W/l-three.txt:1: want <run id> <stimulus path>" -- "$DR" "$W/l-three.txt" "$W/r3" --cov-model "$MODEL"
printf 'x/y %s\n' "$SA" > "$W/l-id.txt"
refuse refuse-run-id "DIAGRUN ERROR: $W/l-id.txt:1: run x/y is not a C.3 run id" -- "$DR" "$W/l-id.txt" "$W/r3" --cov-model "$MODEL"
printf 'k2-a %s\nk2-a %s\n' "$SA" "$SB" > "$W/l-twice.txt"
refuse refuse-id-twice "DIAGRUN ERROR: $W/l-twice.txt:2: run id k2-a given twice" -- "$DR" "$W/l-twice.txt" "$W/r3" --cov-model "$MODEL"
printf 'k2-a %s\nk2-z %s\n' "$SA" "$W/d/no-such.stim" > "$W/l-nostim.txt"
refuse refuse-no-stimulus "DIAGRUN ERROR: $W/l-nostim.txt:2: stimulus $W/d/no-such.stim cannot be read" -- "$DR" "$W/l-nostim.txt" "$W/r3" --cov-model "$MODEL"
printf '# nothing\n' > "$W/l-empty.txt"
refuse refuse-empty "DIAGRUN ERROR: $W/l-empty.txt has no stimulus" -- "$DR" "$W/l-empty.txt" "$W/r3" --cov-model "$MODEL"
refuse refuse-no-dir "DIAGRUN ERROR: OUTDIR $W/no-such-dir is not a directory" -- "$DR" "$W/list.txt" "$W/no-such-dir" --cov-model "$MODEL"
refuse refuse-usage "DIAGRUN ERROR: usage: diagrun.exe STIMLIST OUTDIR --cov-model COMMIT" -- "$DR" "$W/list.txt" "$W/r3"
refuse refuse-model-word "DIAGRUN ERROR: $W/list.txt:3: model a b is not a C.3 word" -- "$DR" "$W/list.txt" "$W/r3" --cov-model "a b"
[ -z "$(ls "$W/r3")" ] && ok refuse-nothing-written "$W/r3 empty" || wrong refuse-nothing-written "$(ls "$W/r3" | tr '\n' ' ')"

finish

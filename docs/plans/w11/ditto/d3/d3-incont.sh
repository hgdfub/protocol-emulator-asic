#!/bin/bash
# W11-DITTO D3 in-container runner (B1, B3): builds and tests the what-if replay tools/ditto/dx and runs the D3
# demonstration, in protoemu-hdl:w1-locked under env/remote/bm-run.sh, from the root of a git-archive stage (launcher
# docs/plans/w11/ditto/d3/d3-bm.sh). The stage's hw/ gets the design ID written (the repository keeps its placeholder).
# usage: D3RUN=<bm-run name> bash docs/plans/w11/ditto/d3/d3-incont.sh COMMIT STEP...
#   id       tools/design-id/set_design_id.py hw; the ID must be the first ID of docs/plans/w7-a3/registry.txt
#   build    dune build of ditto_dx_cli.exe and ditto_rtl_cli.exe; both must report that ID
#   r1       the existing R1 replay (ditto_rtl_cli.exe replay, not changed) of the two R3 recordings of row
#            W-04.r19.9O2.3M.p25 against their Verilog pads: both must PASS (and how long one replay takes)
#   offline  tools/ditto/dx/test/test_dxpy.py (predict_tape.py, movepin.py; no simulator): 0 failures
#   red      tools/ditto/dx/test/test_dx.py on the stub of tools/ditto/dx/whatif.ml (the line 'let stub = false'
#            changed to 'let stub = true' in the stage; a committed file that already is the stub is used as it is):
#            every test but the ID test must fail. Then the file is put back and the tool rebuilt.
#   green    test_dx.py on the tool: 0 failures
#   demo     docs/plans/w11/ditto/d3/run-d3.sh --built out/d3/demo: its last line must be 'D3 SUMMARY ... verdict=PASS'
#   reader   the command a reader runs: run-d3.sh without --built, from a tree whose hw/ holds the placeholder ID as
#            committed (the script copies the sources, writes the ID into its copy and builds there); PASS as well
# Lines 'D3CHECK ok|wrong <name>: ...', 'D3COST <step> wall_s=N', last 'D3RUN SUMMARY ok=N wrong=M'; exit 0 iff
# wrong=0. Outputs to fetch: out/d3/ (logs, test outputs, the demo's outputs without the per-cycle traces).
set -u
commit=$1; shift
STEPS=" $* "
export PYTHONDONTWRITEBYTECODE=1 DUNE_CACHE=disabled
ROOT=$(pwd)
O=$ROOT/out/d3; BIG=$ROOT/big/d3
ROW=W-04.r19.9O2.3M.p25
TA=docs/plans/w7-a5/r3/set/$ROW
TB=docs/plans/w9/q28r/r3set/$ROW
REG=docs/plans/w7-a3/registry.txt
X=_build/default/tools/ditto/dx/ditto_dx_cli.exe
XR=_build/default/tools/ditto/rtl/ditto_rtl_cli.exe
WF=tools/ditto/dx/whatif.ml
WANT_ID=$(grep -v '^#' "$REG" | awk 'NF {print $1; exit}')
rm -rf "$O" "$BIG"; mkdir -p "$O/logs" "$BIG"
cp hw/rtl/design_id.ml "$BIG/design_id.ml.committed"
ok=0 wrong=0
chk() { if [ "$1" = ok ]; then ok=$((ok + 1)); else wrong=$((wrong + 1)); fi; echo "D3CHECK $1 $2: $3"; }
has() { case "$STEPS" in *" $1 "*) return 0;; esac; return 1; }
TS() { date -u '+%Y-%m-%dT%H:%M:%SZ'; }
cost() { echo "D3COST $1 wall_s=$(( $(date +%s) - $2 ))"; }
build() { dune build "./$X" "./$XR" > "$O/logs/dune-$1.txt" 2>&1; }
echo "=== D3RUN start $(TS) commit $commit run ${D3RUN:-} steps$STEPS; $(nproc) CPUs; $(python3 --version 2>&1); ocaml $(ocamlfind ocamlopt -version 2>/dev/null)"
grep -E '^(MemTotal|MemAvailable)' /proc/meminfo

if has id; then
  echo "=== D3RUN STEP id $(TS)"
  python3 tools/design-id/set_design_id.py hw > "$O/logs/P.id" 2>&1; r=$?
  idl=$(cat "$O/logs/P.id")
  case "$idl" in "DESIGN-ID $WANT_ID "*) [ $r = 0 ] && chk ok design-id "$idl; registry $WANT_ID" || chk wrong design-id "rc=$r $idl";;
    *) chk wrong design-id "set_design_id.py said: ${idl:-nothing}; registry $WANT_ID";; esac
fi

if has build; then
  echo "=== D3RUN STEP build $(TS)"
  t0=$(date +%s)
  build first; r=$?
  cost build $t0
  [ $r = 0 ] && chk ok dune-build "ditto_dx_cli, ditto_rtl_cli" || { chk wrong dune-build "rc=$r"; tail -n 60 "$O/logs/dune-first.txt"; }
  s=$("$X" id 2>&1)
  case "$s" in "DITTO-DX design-id $WANT_ID stub="*) chk ok dx-id "$s";; *) chk wrong dx-id "${s:-no output}";; esac
  s=$("$XR" id 2>&1)
  [ "$s" = "DITTO-RTL design-id $WANT_ID stub=false" ] && chk ok rtl-id "$s" || chk wrong rtl-id "${s:-no output}"
fi

if has r1; then
  echo "=== D3RUN STEP r1 $(TS)"
  for n in TA TB; do
    d=$TA; [ $n = TB ] && d=$TB
    zcat "$d/refpads.txt.gz" > "$BIG/refpads-$n.txt"
    t0=$(date +%s)
    timeout 1200 "$XR" replay "$d/tape.words" --registry "$REG" --ref "$BIG/refpads-$n.txt" --cfg0 0x010D --period 25 > "$O/logs/r1-$n.txt" 2>&1; r=$?
    cost "r1-$n" $t0
    line=$(grep '^R1REPLAY RESULT' "$O/logs/r1-$n.txt" | tail -1)
    case "$line" in "R1REPLAY RESULT PASS "*"checkpoints=9/9"*"padmismatch=0"*) [ $r = 0 ] && chk ok "r1-$n" "$line" || chk wrong "r1-$n" "rc=$r $line";;
      *) chk wrong "r1-$n" "rc=$r ${line:-no result line: $(tail -c 300 "$O/logs/r1-$n.txt" | tr '\n' ' ')}";; esac
  done
fi

if has offline; then
  echo "=== D3RUN STEP offline $(TS)"
  timeout 600 python3 tools/ditto/dx/test/test_dxpy.py > "$O/test_dxpy.txt" 2>&1; r=$?
  line=$(grep '^DXPY SUMMARY' "$O/test_dxpy.txt" | tail -1)
  case "$line" in "DXPY SUMMARY tests="*" fail=0") [ $r = 0 ] && chk ok offline "$line" || chk wrong offline "rc=$r $line";;
    *) chk wrong offline "rc=$r ${line:-no summary}"; tail -n 30 "$O/test_dxpy.txt";; esac
fi

# dxtest FILE: test_dx.py -> FILE; sets line (summary), r (rc), tests, pass, fail
dxtest() {
  t0=$(date +%s)
  timeout 3000 python3 tools/ditto/dx/test/test_dx.py > "$1" 2>&1; r=$?
  cost "$(basename "$1" .txt)" $t0
  line=$(grep '^DXTEST SUMMARY' "$1" | tail -1)
  tests=$(sed -n 's/^DXTEST SUMMARY tests=\([0-9]*\) pass=\([0-9]*\) fail=\([0-9]*\)$/\1/p' <<< "$line")
  pass=$(sed -n 's/^DXTEST SUMMARY tests=\([0-9]*\) pass=\([0-9]*\) fail=\([0-9]*\)$/\2/p' <<< "$line")
  fail=$(sed -n 's/^DXTEST SUMMARY tests=\([0-9]*\) pass=\([0-9]*\) fail=\([0-9]*\)$/\3/p' <<< "$line")
}

if has red; then
  echo "=== D3RUN STEP red $(TS)"
  cp "$WF" "$BIG/whatif.ml.committed"
  if grep -q '^let stub = true$' "$WF"; then how="the committed whatif.ml is the stub"
  else sed -i 's/^let stub = false$/let stub = true/' "$WF"; how="stub switched on in the stage"; fi
  if grep -q '^let stub = true$' "$WF" && build stub && [ "$("$X" id 2>&1)" = "DITTO-DX design-id $WANT_ID stub=true" ]; then
    dxtest "$O/test_dx-red.txt"
    idok=$(grep -c '^test_id_is_the_registered_one .* ok$' "$O/test_dx-red.txt")
    if [ $r != 0 ] && [ -n "$tests" ] && [ "$tests" -ge 9 ] && [ "$pass" = 1 ] && [ "$idok" = 1 ]; then chk ok red "$how; $line (only the ID test passes)"
    else chk wrong red "$how; rc=$r ${line:-no summary}; ID test ok lines $idok"; tail -n 20 "$O/test_dx-red.txt"; fi
  else chk wrong red "$how; the stub did not build or does not say stub=true"; tail -n 40 "$O/logs/dune-stub.txt" 2>/dev/null; fi
  cp "$BIG/whatif.ml.committed" "$WF"
  build back || chk wrong red-restore "the committed whatif.ml did not build again"
fi

if has green; then
  echo "=== D3RUN STEP green $(TS)"
  s=$("$X" id 2>&1)
  if [ "$s" = "DITTO-DX design-id $WANT_ID stub=false" ]; then
    dxtest "$O/test_dx-green.txt"
    if [ $r = 0 ] && [ -n "$tests" ] && [ "$tests" -ge 9 ] && [ "$fail" = 0 ]; then chk ok green "$line"
    else chk wrong green "rc=$r ${line:-no summary}"; grep -E '(FAIL|ERROR|Error|assert)' "$O/test_dx-green.txt" | head -n 60; fi
  else chk wrong green "the tool is not the real one: ${s:-no output}"; fi
fi

if has demo; then
  echo "=== D3RUN STEP demo $(TS)"
  t0=$(date +%s)
  D3_TRACE_DIR=$BIG timeout 3000 bash docs/plans/w11/ditto/d3/run-d3.sh --built "$O/demo" > "$O/demo-console.txt" 2>&1; r=$?
  cost demo $t0
  cat "$O/demo-console.txt"
  line=$(grep '^D3 SUMMARY' "$O/demo-console.txt" | tail -1)
  case "$line" in "D3 SUMMARY "*" verdict=PASS") [ $r = 0 ] && chk ok demo "$line" || chk wrong demo "rc=$r $line";;
    *) chk wrong demo "rc=$r ${line:-no summary}";; esac
fi

if has reader; then
  echo "=== D3RUN STEP reader $(TS)"
  cp hw/rtl/design_id.ml "$BIG/design_id.ml.staged"
  cp "$BIG/design_id.ml.committed" hw/rtl/design_id.ml
  if grep -q '^let value = 0x00000000$' hw/rtl/design_id.ml; then
    t0=$(date +%s)
    timeout 3000 bash docs/plans/w11/ditto/d3/run-d3.sh "$O/reader" > "$O/reader-console.txt" 2>&1; r=$?
    cost reader $t0
    grep -E '^(run-d3:|D3 SUMMARY)' "$O/reader-console.txt"
    rm -rf "$O/reader/traces"
    line=$(grep '^D3 SUMMARY' "$O/reader-console.txt" | tail -1)
    case "$line" in "D3 SUMMARY "*" verdict=PASS") [ $r = 0 ] && chk ok reader "from the placeholder ID: $line" || chk wrong reader "rc=$r $line";;
      *) chk wrong reader "rc=$r ${line:-no summary}"; tail -n 20 "$O/reader-console.txt";; esac
    grep -q '^let value = 0x00000000$' hw/rtl/design_id.ml && chk ok reader-clean "the tree the reader's command ran from still holds the placeholder ID" \
      || chk wrong reader-clean "run-d3.sh changed hw/rtl/design_id.ml of the tree it was started in"
  else chk wrong reader "the committed hw/rtl/design_id.ml is not the placeholder"; fi
  cp "$BIG/design_id.ml.staged" hw/rtl/design_id.ml
fi

echo "D3RUN SUMMARY ok=$ok wrong=$wrong steps=$(echo $STEPS | tr ' ' ',') commit=$commit end=$(TS)"
[ "$wrong" = 0 ]

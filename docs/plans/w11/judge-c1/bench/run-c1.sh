#!/bin/bash
# W11 tier-C c1 bench and judges (LIN slave publisher, 1-Wire slave), in-image runner (protoemu-judge:w3, through
# env/remote/bm-run.sh; see bm-c1.sh). Role 辛; docs/plans/w11/judge-c1/PROFILE.md.
# usage: bash docs/plans/w11/judge-c1/bench/run-c1.sh COMMIT STEP...
#   offline      test/judges/tc_c1/tests/test_tc_c1.py on the judges (must pass) and on tests/stubs (must fail, pass=0)
#   cal          test/judges/tc_c1/cal.py: synthetic runs from the specs through sigrok and the judges
#   list:FILE    every row of FILE (docs/plans/w11/judge-c1/lists/*.txt; a name with 'lin' is LIN, with 'onewire'
#                1-Wire): plan -> one Icarus simulation (c1_tests.py) -> lin_judge.py / ow_judge.py; a 'GC run=' line
#                each; C1_PAR workers (default 1)
#   gate         docs/plans/w7-a2/gc/gcsum.py (unchanged) over the rows of every list step of this invocation ->
#                'GC SUMMARY ...'; GC VERIFY of the kept line and receipt; then the planted-skip calibration: the same
#                gate with one planted skip (the first row) must say verdict=FAIL skip=1
# C1_VIEW=PATH C1_VIEW_SHA=SHA256 select the chip view (default: the P view of pin 4d5de8f5,
# docs/plans/w7-a3/P/protoemu_chip.v).
# Plans: a row's PLAN is fw/lin/plans/PLAN.json or fw/onewire/plans/PLAN.json (a name with a '/' is a repository path).
# Prints 'CHECK ok|wrong NAME: ...' per check and 'C1RUN SUMMARY ok=N wrong=M'; exit 1 if wrong > 0.
# Outputs: out/c1 (fetched: logs, verdicts, results, pin logs, pins.vcd.gz per run), big/c1 (builds, dumps).
set -euo pipefail
commit=$1; shift
ROOT=$(pwd)
JS=$ROOT/docs/plans/w11/judge-c1
B=$JS/bench
TC=$ROOT/test/judges/tc_c1
GC=$ROOT/docs/plans/w7-a2/gc
export PYTHONDONTWRITEBYTECODE=1 HOST_REPO=$ROOT
export PYTHONPATH=$B:$TC:$GC:$ROOT/tools/gd/tests/cal:$ROOT/test/host:$ROOT/test/judges${PYTHONPATH:+:$PYTHONPATH}
OUT=$ROOT/out/c1 BIG=$ROOT/big/c1
rm -rf "$OUT" "$BIG"; mkdir -p "$OUT/logs" "$OUT/runs" "$BIG/runs" "$BIG/build"
PAR=${C1_PAR:-1}
TS() { date -u '+%Y-%m-%dT%H:%M:%SZ'; }
ok=0; wrong=0
chk() { if [ "$1" = ok ]; then ok=$((ok + 1)); else wrong=$((wrong + 1)); fi; echo "CHECK $1 $2: $3"; }
echo "== W11 tier-C c1 (LIN, 1-Wire), commit $commit, steps $*, start $(TS)"
echo "env: $(iverilog -V 2>&1 | head -1) | cocotb $(cocotb-config --version 2>&1) | $(python3 --version 2>&1) | $(nproc) CPUs | PAR=$PAR | $(sigrok-cli --version 2>&1 | head -1)"
PVIEW=${C1_VIEW:-docs/plans/w7-a3/P/protoemu_chip.v}
PVIEW_SHA=${C1_VIEW_SHA:-e3aa0895768c6cb6a98b54035f96beebafe03268dd778df6de9d5739b6c306bf}
s=$(sha256sum "$PVIEW" | cut -c1-64)
if [ "$s" = "$PVIEW_SHA" ]; then chk ok pview-sha "$PVIEW $s"; else chk wrong pview-sha "$PVIEW $s, expected $PVIEW_SHA"; fi
for f in "$B"/*.py "$B"/Makefile "$TC"/*.py "$GC"/gcrtl.py "$GC"/gcplan.py "$GC"/gcsum.py test/host/tb_host.v \
         test/host/adapter.py test/host/hostdrv.py test/host/padmon.py test/judges/vcd1.py fw/host/hostif.py \
         tools/gd/tests/cal/calplan.py; do
  echo "sha256 $(sha256sum "$f")"
done
for d in uart lin onewire_link onewire_network; do
  for f in pd.py __init__.py; do
    p=/usr/share/libsigrokdecode/decoders/$d/$f
    [ -f "$p" ] && echo "sha256 $(sha256sum "$p")" || echo "sha256 MISSING $p"
  done
done

BUILT=no
build() {
  local sb=$BIG/build/icarus-p25 t0 r=0 c
  t0=$(date +%s)
  ( cd "$B" && timeout -k 30 1800 make -s REPO="$ROOT" PERIOD_NS=25 SIM_BUILD="$sb" CHIP_V="$ROOT/$PVIEW" \
      "$sb/sim.vvp" ) < /dev/null > "$OUT/logs/build-p25.txt" 2>&1 || r=$?
  echo "  build p25 rc=$r wall_s=$(( $(date +%s) - t0 ))"
  if [ $r != 0 ] || [ ! -s "$sb/sim.vvp" ]; then
    chk wrong build-p25 "rc=$r $(tail -3 "$OUT/logs/build-p25.txt" | tr '\n' ' ')"; return 1
  fi
  c=$(grep -o '"[^"]*protoemu_chip\.v";' "$sb/sim.vvp" | sort -u | tr '\n' ' ' || true)
  if [ "$c" = "\"$ROOT/$PVIEW\"; " ]; then chk ok sim-view "compiled from $PVIEW only"
  else chk wrong sim-view "compiled from ${c:-no chip file}, selected $PVIEW"; return 1; fi
  BUILT=yes
}

fail_row() {   # KEY LINE WANT PROTO REASON: a verdict for a row that could not run
  local o=$OUT/runs/$1
  mkdir -p "$o"
  python3 -c "import json,sys; json.dump({'run':sys.argv[1],'proto':sys.argv[4],'row':sys.argv[2],'verdict':'FAIL','want':sys.argv[3],'as_wanted':False,'fails':['rc'],'columns':{'rc':{'result':'FAIL','findings':[sys.argv[5]]}}},open(sys.argv[6],'w'),indent=1)" \
    "$1" "$2" "$3" "$4" "$5" "$o/verdict.json"
  echo "GC run=$1 proto=$4 verdict=FAIL as_wanted=NO reason=$5" > "$o/line.txt"
}

# row PROTO LINE: plan, simulation, judge of one row; output in $OUT/runs/KEY
row() {
  local proto=$1 line=$2 key plan want d o pf bnd t0 r=0 sw v s spec judge
  key=$(echo "$line" | awk '{print $1}')
  plan=$(echo "$line" | awk '{print $2}')
  want=$(echo "$line" | sed -n 's/.*--want \([^ ]*\).*/\1/p'); want=${want:-pass}
  d=$BIG/runs/$key o=$OUT/runs/$key
  rm -rf "$d" "$o"; mkdir -p "$d" "$o"
  if [ "$proto" = lin ]; then spec=lin_spec judge=lin_judge.py; else spec=ow_spec judge=ow_judge.py; fi
  case $plan in */*) pf=$ROOT/$plan;; *) pf=$ROOT/fw/$proto/plans/$plan.json;; esac
  if [ ! -f "$pf" ]; then fail_row "$key" "$line" "$want" "$proto" "plan file ${pf#$ROOT/} missing"; return 0; fi
  cp "$pf" "$d/plan.json"
  bnd=$(python3 -c "
import sys; sys.path.insert(0, sys.argv[2])
import $spec as sp
r = sp.parse_row(sys.argv[1])
_, end = sp.schedule(r, 0)
print(400000 + end // 25)" "$line" "$TC" 2>"$d/bound.err") || { fail_row "$key" "$line" "$want" "$proto" "row: $(tail -1 "$d/bound.err")"; return 0; }
  t0=$(date +%s)
  ( cd "$B" && env C1_PROTO="$proto" C1_ROW="$line" C1_PLAN="$d/plan.json" C1_OUT="$d" C1_MAXCYC="$bnd" \
      COCOTB_RESULTS_FILE="$d/results.xml" \
      timeout -k 30 $((bnd / 1000 + 900)) make -s REPO="$ROOT" PERIOD_NS=25 SIM_BUILD="$BIG/build/icarus-p25" \
      CHIP_V="$ROOT/$PVIEW" COCOTB_PLUSARGS="+maxcyc=$bnd +dumpvcd=$d/pins.vcd" ) < /dev/null > "$d/sim.log" 2>&1 || r=$?
  sw=$(( $(date +%s) - t0 ))
  s=$(grep -h '^C1SIM' "$d/sim.log" | tail -1 || true)
  python3 "$TC/$judge" "$d" "$line" "$d/plan.json" < /dev/null > "$d/judge.log" 2>&1 || true
  v=$(grep -h '^GC run=' "$d/judge.log" | tail -1 || true)
  echo "${v:-GC run=$key verdict=FAIL as_wanted=NO reason=no judge line: $(tail -2 "$d/judge.log" | tr '\n' ' ')} sim_rc=$r sim_wall_s=$sw" > "$o/line.txt"
  echo "  sim $key rc=$r wall_s=$sw ${s:-no C1SIM line}" >> "$o/line.txt"
  [ -f "$d/verdict.json" ] || fail_row "$key" "$line" "$want" "$proto" "no verdict.json (judge: $(tail -1 "$d/judge.log"))"
  for f in verdict.json result.json plan.json judge.log sigrok.tsv pins.txt; do
    [ -f "$d/$f" ] && cp "$d/$f" "$o/" || true
  done
  tail -60 "$d/sim.log" > "$o/sim-tail.log" || true
  [ -f "$d/judge.vcd" ] && gzip -c "$d/judge.vcd" > "$o/judge.vcd.gz" || true
  [ -f "$d/pins.vcd" ] && gzip -9 -c "$d/pins.vcd" > "$o/pins.vcd.gz" || true
  rm -f "$d/pins.vcd" "$d/judge.vcd"
  return 0
}

ALLLISTS=()
for st in "$@"; do
  case $st in
    offline)
      echo "== offline ($(TS))"
      r=0; python3 "$TC/tests/test_tc_c1.py" > "$OUT/logs/offline.txt" 2>&1 || r=$?
      s=$(tail -1 "$OUT/logs/offline.txt")
      if [ $r = 0 ]; then chk ok offline "$s"; else chk wrong offline "rc=$r $s"; fi
      r=0; TC_C1_IMPL=$TC/tests/stubs python3 "$TC/tests/test_tc_c1.py" > "$OUT/logs/offline-stubs.txt" 2>&1 || r=$?
      s=$(tail -1 "$OUT/logs/offline-stubs.txt")
      case "$r $s" in "1 TC-C1-OFFLINE SUMMARY pass=0 "*) chk ok offline-red "$s";; *) chk wrong offline-red "rc=$r $s";; esac
      ;;
    cal)
      echo "== cal ($(TS))"
      r=0; python3 "$TC/cal.py" --out "$OUT/cal" > "$OUT/logs/cal.txt" 2>&1 || r=$?
      grep '^C1CAL' "$OUT/logs/cal.txt" | cut -c1-400 || true
      s=$(grep '^C1CAL SUMMARY' "$OUT/logs/cal.txt" | tail -1 || true)
      if [ $r = 0 ]; then chk ok cal "$s"; else chk wrong cal "rc=$r ${s:-no summary} $(tail -2 "$OUT/logs/cal.txt" | tr '\n' ' ')"; fi
      ;;
    list:*)
      L=${st#list:}
      case $(basename "$L") in
        *onewire*) P=onewire;; *lin*) P=lin;;
        *) chk wrong "list-$L" "no protocol in the list name (lin or onewire)"; continue;;
      esac
      ALLLISTS+=("$L")
      [ $BUILT = yes ] || build || { echo "C1RUN SUMMARY ok=$ok wrong=$wrong commit=$commit end $(TS)"; exit 1; }
      echo "== rows of $L ($P, $(TS)), $PAR workers"
      while IFS= read -r line; do
        line=${line%%#*}
        [ -n "${line// /}" ] || continue
        while [ "$(jobs -rp | wc -l)" -ge "$PAR" ]; do wait -n || true; done
        row "$P" "$line" &
      done < "$JS/$L"
      wait || true
      while IFS= read -r line; do
        line=${line%%#*}
        [ -n "${line// /}" ] || continue
        key=$(echo "$line" | awk '{print $1}')
        cat "$OUT/runs/$key/line.txt" 2>/dev/null || echo "GC run=$key verdict=FAIL as_wanted=NO reason=row not run"
      done < "$JS/$L"
      echo "== end of rows of $L ($(TS))"
      ;;
    gate)
      echo "== gate ($(TS))"
      if [ ${#ALLLISTS[@]} = 0 ]; then chk wrong gate "no list step before gate"; continue; fi
      for L in "${ALLLISTS[@]}"; do sed 's/#.*//' "$JS/$L"; done | awk 'NF' > "$OUT/all-rows.txt"
      r=0; python3 "$GC/gcsum.py" --list "$OUT/all-rows.txt" --runs "$OUT/runs" --receipt "$OUT/receipt.tsv" > "$OUT/logs/gate.txt" 2>&1 || r=$?
      v=$(grep '^GC SUMMARY' "$OUT/logs/gate.txt" | head -1 || true); echo "$v"
      if [ $r = 0 ]; then chk ok gate "$v"; else chk wrong gate "rc=$r ${v:-no summary}"; fi
      r=0; python3 "$GC/gcsum.py" --list "$OUT/all-rows.txt" --runs "$OUT/runs" --verify-line "$OUT/logs/gate.txt" \
        --verify-receipt "$OUT/receipt.tsv" > "$OUT/logs/gate-verify.txt" 2>&1 || r=$?
      v=$(grep '^GC VERIFY' "$OUT/logs/gate-verify.txt" | head -1 || true); echo "$v"
      case "$v" in "GC VERIFY line=match receipt=match verdict=OK") chk ok verify-line "$v";;
        *) chk wrong verify-line "rc=$r ${v:-no GC VERIFY line}";; esac
      first=$(awk '{print $1; exit}' "$OUT/all-rows.txt")
      r=0; python3 "$GC/gcsum.py" --list "$OUT/all-rows.txt" --runs "$OUT/runs" --plant-skip "$first" > "$OUT/logs/gate-plant.txt" 2>&1 || r=$?
      v=$(grep '^GC SUMMARY' "$OUT/logs/gate-plant.txt" | head -1 || true); echo "$v"
      case "$r $v" in "1 GC SUMMARY"*"skip=1"*"verdict=FAIL planted_skip=$first"*) chk ok skip-calibration "$v";;
        *) chk wrong skip-calibration "rc=$r ${v:-no summary}";; esac
      ;;
    *) chk wrong step "unknown step $st";;
  esac
done
echo "C1RUN SUMMARY ok=$ok wrong=$wrong commit=$commit end $(TS)"
[ $wrong = 0 ]

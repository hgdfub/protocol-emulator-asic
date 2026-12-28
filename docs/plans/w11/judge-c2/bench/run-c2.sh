#!/bin/bash
# W11-JUDGE-C2 bench and judges, in-image runner (protoemu-judge:w3, through env/remote/bm-run.sh; see bm-c2.sh).
# Role 壬; docs/plans/w11/judge-c2/PROFILE.md. Copied from docs/plans/w11/judge-smbus/bench/run-smbus.sh (W11-J).
# usage: bash docs/plans/w11/judge-c2/bench/run-c2.sh COMMIT STEP...
#   offline        test/judges/tc_c2/tests/test_tc_c2.py on the judges (must pass) and on tests/stubs (must fail
#                  with pass=0)
#   cal            test/judges/tc_c2/cal/run_cal.py: synthetic runs from PROFILE through the judges, thresholds red
#                  and green, sigrok ps2 / mdio on good and one-bit / one-edge-wrong files
#   list:FILE      every row of FILE (docs/plans/w11/judge-c2/lists/*.txt; the protocol from the file name: 'ps2' or
#                  'mdio' in it): plan -> one Icarus simulation (c2_tests.py) -> ps2_judge.py / mdio_judge.py; a
#                  'GC run=...' line each; C2_PAR workers (default 1)
#   hostcal:FILE   the PS/2 host's own calibration (Q-FC2-1): every row of FILE (lists/hostcal-ps2.txt) simulated
#                  with the silent stub chip and the bench-side reference device (C2_REFDEV=1, ps2_host.RefDevice);
#                  bench/hostcal_check.py per row -> 'C2HOST ok|wrong KEY: ...'; outputs in out/c2/hostcal/KEY (not
#                  part of the gate)
#   gate           docs/plans/w7-a2/gc/gcsum.py (unchanged) over the rows of every list step of this invocation ->
#                  'GC SUMMARY ...'; GC VERIFY of the kept line and receipt; then the planted-skip calibration: the
#                  same gate with one planted skip (the first row) must say verdict=FAIL skip=1
# Plans: a row's PLAN is fw/ps2/plans/PLAN.json or fw/mdio/plans/PLAN.json (by protocol); a PLAN with a '/' is a
# repository path. C2_VIEW=PATH C2_VIEW_SHA=SHA256 select the chip view (default: the P view of pin 4d5de8f5,
# docs/plans/w7-a3/P/protoemu_chip.v, the view of the G-C and G-D calibration runs).
# Prints 'CHECK ok|wrong NAME: ...' per check and 'C2RUN SUMMARY ok=N wrong=M'; exit 1 if wrong > 0.
# Outputs: out/c2 (fetched: logs, verdicts, results, pin logs, pins.vcd.gz per run), big/c2 (builds, dumps).
set -euo pipefail
commit=$1; shift
ROOT=$(pwd)
JS=$ROOT/docs/plans/w11/judge-c2
B=$JS/bench
GS=$ROOT/test/judges/tc_c2
GC=$ROOT/docs/plans/w7-a2/gc
export PYTHONDONTWRITEBYTECODE=1 HOST_REPO=$ROOT
export PYTHONPATH=$B:$GS:$GC:$ROOT/tools/gd/tests/cal:$ROOT/test/host${PYTHONPATH:+:$PYTHONPATH}
OUT=$ROOT/out/c2 BIG=$ROOT/big/c2
rm -rf "$OUT" "$BIG"; mkdir -p "$OUT/logs" "$OUT/runs" "$BIG/runs" "$BIG/build"
PAR=${C2_PAR:-1}
TS() { date -u '+%Y-%m-%dT%H:%M:%SZ'; }
ok=0; wrong=0
chk() { if [ "$1" = ok ]; then ok=$((ok + 1)); else wrong=$((wrong + 1)); fi; echo "CHECK $1 $2: $3"; }
echo "== W11-JUDGE-C2, commit $commit, steps $*, start $(TS)"
echo "env: $(iverilog -V 2>&1 | head -1) | cocotb $(cocotb-config --version 2>&1) | $(python3 --version 2>&1) | $(nproc) CPUs | PAR=$PAR | $(sigrok-cli --version 2>&1 | head -1)"
PVIEW=${C2_VIEW:-docs/plans/w7-a3/P/protoemu_chip.v}
PVIEW_SHA=${C2_VIEW_SHA:-e3aa0895768c6cb6a98b54035f96beebafe03268dd778df6de9d5739b6c306bf}
s=$(sha256sum "$PVIEW" | cut -c1-64)
if [ "$s" = "$PVIEW_SHA" ]; then chk ok pview-sha "$PVIEW $s"; else chk wrong pview-sha "$PVIEW $s, expected $PVIEW_SHA"; fi
for f in "$B"/*.py "$B"/Makefile "$GS"/*.py "$GS"/cal/*.py "$GC"/gcrtl.py "$GC"/gcplan.py "$GC"/gcsum.py \
         test/host/tb_host.v test/host/adapter.py test/host/hostdrv.py test/host/padmon.py fw/host/hostif.py \
         tools/gd/tests/cal/calplan.py; do
  echo "sha256 $(sha256sum "$f")"
done
for d in /usr/share/libsigrokdecode/decoders/ps2 /usr/share/libsigrokdecode/decoders/mdio; do
  for f in "$d"/__init__.py "$d"/pd.py; do echo "sha256 $(sha256sum "$f")"; done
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

fail_row() {   # KEY LINE WANT REASON PROTO: a verdict for a row that could not run
  local o=$OUT/runs/$1
  mkdir -p "$o"
  python3 -c "import json,sys; json.dump({'run':sys.argv[1],'proto':sys.argv[6],'row':sys.argv[2],'verdict':'FAIL','want':sys.argv[3],'as_wanted':False,'fails':['rc'],'judges':{'rc':['FAIL',[sys.argv[4]]]}},open(sys.argv[5],'w'),indent=1)" \
    "$1" "$2" "$3" "$4" "$o/verdict.json" "$5"
  echo "GC run=$1 proto=$5 verdict=FAIL as_wanted=NO reason=$4" > "$o/line.txt"
}

# row PROTO LINE: plan, simulation, judge of one row; output in $OUT/runs/KEY
row() {
  local proto=$1 line=$2 key plan want d o pf bnd t0 r=0 sw v s
  key=$(echo "$line" | awk '{print $1}')
  plan=$(echo "$line" | awk '{print $2}')
  want=$(echo "$line" | sed -n 's/.*--want \([^ ]*\).*/\1/p'); want=${want:-pass}
  d=$BIG/runs/$key o=$OUT/runs/$key
  rm -rf "$d" "$o"; mkdir -p "$d" "$o"
  case $plan in */*) pf=$ROOT/$plan;; *) pf=$ROOT/fw/$proto/plans/$plan.json;; esac
  if [ ! -f "$pf" ]; then fail_row "$key" "$line" "$want" "plan file ${pf#$ROOT/} missing" "$proto"; return 0; fi
  cp "$pf" "$d/plan.json"
  bnd=$(python3 "$B/bound.py" "$proto" "$line" 2>"$d/bound.err") || {
    fail_row "$key" "$line" "$want" "row: $(tail -1 "$d/bound.err")" "$proto"; return 0; }
  t0=$(date +%s)
  ( cd "$B" && env C2_PROTO="$proto" C2_ROW="$line" C2_PLAN="$d/plan.json" C2_OUT="$d" C2_MAXCYC="$bnd" \
      COCOTB_RESULTS_FILE="$d/results.xml" timeout -k 30 $((bnd / 1000 + 900)) make -s REPO="$ROOT" PERIOD_NS=25 \
      SIM_BUILD="$BIG/build/icarus-p25" CHIP_V="$ROOT/$PVIEW" COCOTB_PLUSARGS="+maxcyc=$bnd +dumpvcd=$d/pins.vcd" \
    ) < /dev/null > "$d/sim.log" 2>&1 || r=$?
  sw=$(( $(date +%s) - t0 ))
  s=$(grep -h '^C2SIM' "$d/sim.log" | tail -1 || true)
  python3 "$GS/${proto}_judge.py" --dir "$d" --row "$line" < /dev/null > "$d/judge.log" 2>&1 || true
  v=$(grep -h '^GC run=' "$d/judge.log" | tail -1 || true)
  echo "${v:-GC run=$key verdict=FAIL as_wanted=NO reason=no judge line: $(tail -2 "$d/judge.log" | tr '\n' ' ')} sim_rc=$r sim_wall_s=$sw" > "$o/line.txt"
  echo "  sim $key rc=$r wall_s=$sw ${s:-no C2SIM line}" >> "$o/line.txt"
  [ -f "$d/verdict.json" ] || fail_row "$key" "$line" "$want" "no verdict.json (judge: $(tail -1 "$d/judge.log"))" "$proto"
  for f in verdict.json result.json plan.json judge.log sigrok.json pins.txt; do
    [ -f "$d/$f" ] && cp "$d/$f" "$o/" || true
  done
  tail -60 "$d/sim.log" > "$o/sim-tail.log" || true
  [ -f "$d/judge.vcd" ] && gzip -c "$d/judge.vcd" > "$o/judge.vcd.gz" || true
  [ -f "$d/pins.vcd" ] && gzip -9 -c "$d/pins.vcd" > "$o/pins.vcd.gz" || true
  rm -f "$d/pins.vcd" "$d/judge.vcd"
  return 0
}

# hostrow LINE: the host calibration of one row (reference device, no judge); output in $OUT/hostcal/KEY
hostrow() {
  local line=$1 key d o bnd t0 r=0 sw s
  key=$(echo "$line" | awk '{print $1}')
  d=$BIG/hostcal/$key o=$OUT/hostcal/$key
  rm -rf "$d" "$o"; mkdir -p "$d" "$o"
  cp "$ROOT/$(echo "$line" | awk '{print $2}')" "$d/plan.json"
  bnd=$(python3 "$B/bound.py" ps2 "$line" 2>"$d/bound.err") || { echo "C2HOST wrong $key: row: $(tail -1 "$d/bound.err")" > "$o/line.txt"; return 0; }
  t0=$(date +%s)
  ( cd "$B" && env C2_PROTO=ps2 C2_REFDEV=1 C2_ROW="$line" C2_PLAN="$d/plan.json" C2_OUT="$d" C2_MAXCYC="$bnd" \
      COCOTB_RESULTS_FILE="$d/results.xml" timeout -k 30 $((bnd / 1000 + 900)) make -s REPO="$ROOT" PERIOD_NS=25 \
      SIM_BUILD="$BIG/build/icarus-p25" CHIP_V="$ROOT/$PVIEW" COCOTB_PLUSARGS="+maxcyc=$bnd +dumpvcd=$d/pins.vcd" \
    ) < /dev/null > "$d/sim.log" 2>&1 || r=$?
  sw=$(( $(date +%s) - t0 ))
  s=$(grep -h '^C2SIM' "$d/sim.log" | tail -1 || true)
  python3 "$B/hostcal_check.py" --dir "$d" --row "$line" < /dev/null > "$o/line.txt" 2>&1 || true
  grep -q '^C2HOST ' "$o/line.txt" || echo "C2HOST wrong $key: no check line ($(tail -1 "$o/line.txt"))" > "$o/line.txt"
  echo "  sim $key rc=$r wall_s=$sw ${s:-no C2SIM line}" >> "$o/line.txt"
  for f in result.json plan.json; do [ -f "$d/$f" ] && cp "$d/$f" "$o/" || true; done
  tail -60 "$d/sim.log" > "$o/sim-tail.log" || true
  [ -f "$d/pins.vcd" ] && gzip -9 -c "$d/pins.vcd" > "$o/pins.vcd.gz" || true
  rm -f "$d/pins.vcd"
  return 0
}

ALLLISTS=()
for st in "$@"; do
  case $st in
    offline)
      echo "== offline ($(TS))"
      r=0; python3 "$GS/tests/test_tc_c2.py" > "$OUT/logs/offline.txt" 2>&1 || r=$?
      s=$(tail -1 "$OUT/logs/offline.txt")
      if [ $r = 0 ]; then chk ok offline "$s"; else chk wrong offline "rc=$r $s"; fi
      r=0; TC_C2_IMPL=$GS/tests/stubs python3 "$GS/tests/test_tc_c2.py" > "$OUT/logs/offline-stubs.txt" 2>&1 || r=$?
      s=$(tail -1 "$OUT/logs/offline-stubs.txt")
      case "$r $s" in "1 TC-C2-OFFLINE SUMMARY pass=0 "*) chk ok offline-red "$s";; *) chk wrong offline-red "rc=$r $s";; esac
      ;;
    cal)
      echo "== cal ($(TS))"
      r=0; python3 "$GS/cal/run_cal.py" --out "$OUT/cal" > "$OUT/logs/cal.txt" 2>&1 || r=$?
      grep '^C2CAL' "$OUT/logs/cal.txt" | cut -c1-400 || true
      s=$(grep '^C2CAL SUMMARY' "$OUT/logs/cal.txt" | tail -1 || true)
      if [ $r = 0 ]; then chk ok cal "$s"; else chk wrong cal "rc=$r ${s:-no summary}"; fi
      ;;
    list:*)
      L=${st#list:}
      case $L in *ps2*mdio*|*mdio*ps2*) chk wrong "list-$L" "protocol ambiguous"; continue;;
        *ps2*) P=ps2;; *mdio*) P=mdio;; *) chk wrong "list-$L" "no protocol in the file name"; continue;; esac
      ALLLISTS+=("$L")
      [ $BUILT = yes ] || build || { echo "C2RUN SUMMARY ok=$ok wrong=$wrong commit=$commit end $(TS)"; exit 1; }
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
    hostcal:*)
      L=${st#hostcal:}
      [ $BUILT = yes ] || build || { echo "C2RUN SUMMARY ok=$ok wrong=$wrong commit=$commit end $(TS)"; exit 1; }
      echo "== hostcal $L ($(TS))"
      mkdir -p "$OUT/hostcal" "$BIG/hostcal"
      n=0; bad=0
      while IFS= read -r line; do
        line=${line%%#*}
        [ -n "${line// /}" ] || continue
        hostrow "$line"
        key=$(echo "$line" | awk '{print $1}')
        cat "$OUT/hostcal/$key/line.txt"
        n=$((n + 1)); grep -q '^C2HOST ok ' "$OUT/hostcal/$key/line.txt" || bad=$((bad + 1))
      done < "$JS/$L"
      if [ $bad = 0 ] && [ $n -gt 0 ]; then chk ok "hostcal-$L" "rows=$n wrong=0"; else chk wrong "hostcal-$L" "rows=$n wrong=$bad"; fi
      ;;
    gate)
      echo "== gate ($(TS))"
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
echo "C2RUN SUMMARY ok=$ok wrong=$wrong commit=$commit end $(TS)"
[ $wrong = 0 ]

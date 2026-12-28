#!/bin/bash
# W11-JUDGE-B2 tier-B bench, in-image runner (protoemu-judge:w3, through env/remote/bm-run.sh; see bm-b2.sh). Role 己;
# docs/plans/w11/judge-b2/PROFILE.md §0.5.
# usage: bash docs/plans/w11/judge-b2/bench/run-b2.sh COMMIT [--plan PROVIDER] STEP...
#   --plan PROVIDER  the firmware plan provider (PROFILE §0.4: python3 PROVIDER --row ROW --out DIR writes DIR/plan.json),
#                    a path from the repository root; default the silent stub docs/plans/w11/judge-b2/bench/stubplan.py
#   offline          test/judges/tb_b2/tests/test_b2.py on the judge (must pass) and on tests/stubs (must fail)
#   cal              test/judges/tb_b2/b2cal.py: the synthetic calibration with sigrok (every case as wanted)
#   list:FILE        every row of FILE (docs/plans/w11/judge-b2/lists/*.txt: 'KEY ROW [--want pass|red:J]'): the
#                    provider's plan -> one Icarus simulation (bench/b2_tests.py) -> vcdthin -> b2judge.py; a
#                    'GC run=...' line each. Rows run in B2_PAR workers (default 2)
#   gate             gcsum.py of docs/plans/w7-a2/gc (unchanged) over the rows of every list step of this invocation ->
#                    'GC SUMMARY ...'; then the planted-skip calibration (the first row): verdict=FAIL skip=1 wanted
#   rejudge          (fix 1) bench/rejudge.py: every run directory of ./cases (staged by bm-b2.sh --cases DIR, with
#                    cases/expect.tsv 'ID<TAB>pass|red|red:COLUMN') judged again as it is, with sigrok ->
#                    'REJUDGE id=...' per case and 'B2REJUDGE SUMMARY ...'; no simulation
# Prints 'CHECK ok|wrong NAME: ...' per check and 'B2RUN SUMMARY ok=N wrong=M commit=C'; exit 1 if wrong > 0.
# Outputs: out/b2 (fetched: logs, calibration files, per run verdict.json, result.json, plan.json, pins.txt,
# judge.vcd.gz, pins.vcd.gz (thinned), sigrok.tsv), big/b2 (sim build and raw dumps; not fetched).
set -euo pipefail
commit=$1; shift
ROOT=$(pwd)
PK=$ROOT/docs/plans/w11/judge-b2
BENCH=$PK/bench
J=$ROOT/test/judges/tb_b2
GC=$ROOT/docs/plans/w7-a2/gc
ROWS=$PK/lists/rows.json
PROVIDER=docs/plans/w11/judge-b2/bench/stubplan.py
if [ "${1:-}" = --plan ]; then PROVIDER=$2; shift 2; fi
export PYTHONDONTWRITEBYTECODE=1 HOST_REPO=$ROOT
export PYTHONPATH=$BENCH:$J:$GC:$ROOT/test/host:$ROOT/tools/gd/tests/cal${PYTHONPATH:+:$PYTHONPATH}
OUT=$ROOT/out/b2 BIG=$ROOT/big/b2
rm -rf "$OUT" "$BIG"; mkdir -p "$OUT/logs" "$OUT/runs" "$OUT/cal" "$BIG/runs" "$BIG/build"
PAR=${B2_PAR:-2}
TS() { date -u '+%Y-%m-%dT%H:%M:%SZ'; }
ok=0; wrong=0
chk() { if [ "$1" = ok ]; then ok=$((ok + 1)); else wrong=$((wrong + 1)); fi; echo "CHECK $1 $2: $3"; }
echo "== W11-JUDGE-B2 bench, commit $commit, provider $PROVIDER, steps $*, start $(TS)"
echo "env: $(iverilog -V 2>&1 | head -1) | cocotb $(cocotb-config --version 2>&1) | $(python3 --version 2>&1) | $(nproc) CPUs | PAR=$PAR | $(sigrok-cli --version 2>&1 | head -1)"
PVIEW=docs/plans/w7-a3/P/protoemu_chip.v
PVIEW_SHA=e3aa0895768c6cb6a98b54035f96beebafe03268dd778df6de9d5739b6c306bf
PIN_SHA=6853e64e6d43a7af9088a9bb7543fa224fdadc7c8b9cd171074c0d433d7b3180
echo "view: $PVIEW sha256 $PVIEW_SHA (CHIP_V of every simulation)"
s=$(sha256sum "$PVIEW" | cut -c1-64)
if [ "$s" = "$PVIEW_SHA" ]; then chk ok pview-sha "$PVIEW $s"; else chk wrong pview-sha "$PVIEW $s, expected $PVIEW_SHA"; fi
s=$(sha256sum tt/src/protoemu_chip.v | cut -c1-64)
if [ "$s" = "$PIN_SHA" ]; then chk ok chip-sha "tt/src/protoemu_chip.v $s"; else chk wrong chip-sha "tt/src/protoemu_chip.v $s, expected $PIN_SHA"; fi
for f in "$J"/*.py "$BENCH"/*.py "$BENCH"/*.s "$BENCH"/Makefile "$ROWS" "$GC"/gcrtl.py "$GC"/gcplan.py "$GC"/gcsum.py \
         test/host/tb_host.v test/host/adapter.py test/host/hostdrv.py tools/gd/tests/cal/calplan.py test/judges/vcd1.py; do
  echo "sha256 $(sha256sum "$f")"
done
for d in ir_nec wiegand graycode; do
  echo "sha256 $(sha256sum /usr/share/libsigrokdecode/decoders/$d/pd.py)"
done
r=0; dune build tools/asm/pasm.exe > "$OUT/logs/dune.txt" 2>&1 || r=$?
echo "dune exit=$r $(tail -3 "$OUT/logs/dune.txt" | tr '\n' ' ')"
BUILT=
build() {
  local sb=$BIG/build/icarus-p25 t0 r=0 c
  t0=$(date +%s)
  ( cd "$BENCH" && timeout -k 30 1800 make -s REPO="$ROOT" PERIOD_NS=25 SIM_BUILD="$sb" CHIP_V="$ROOT/$PVIEW" \
      "$sb/sim.vvp" ) < /dev/null > "$OUT/logs/build-p25.txt" 2>&1 || r=$?
  echo "  build p25 rc=$r wall_s=$(( $(date +%s) - t0 ))"
  if [ $r != 0 ] || [ ! -s "$sb/sim.vvp" ]; then chk wrong build-p25 "rc=$r $(tail -3 "$OUT/logs/build-p25.txt" | tr '\n' ' ')"; return 0; fi
  c=$(grep -o '"[^"]*protoemu_chip\.v";' "$sb/sim.vvp" | sort -u | tr '\n' ' ' || true)
  if [ "$c" = "\"$ROOT/$PVIEW\"; " ]; then chk ok sim-view "compiled from $PVIEW only"; else chk wrong sim-view "compiled from ${c:-no chip file}, selected $PVIEW"; fi
  BUILT=1
}
failrow() {   # KEY RID WANT REASON OUTDIR: a verdict for a row that did not reach the judge
  python3 -c "import json,sys; json.dump({'run':sys.argv[1],'proto':None,'verdict':'FAIL','want':sys.argv[2],'as_wanted':False,'fails':['rc'],'judges':{'rc':['FAIL',[sys.argv[3]]]}},open(sys.argv[4],'w'),indent=1)" \
    "$2" "$3" "$4" "$5/verdict.json"
  echo "GC run=$2 key=$1 proto=- verdict=FAIL want=$3 as_wanted=NO reason=$4" > "$5/line.txt"
}
# row KEY ROW [--want W]: plan, simulation, judge of one row; output in $OUT/runs/KEY
row() {
  local key=$1 rid=$2; shift 2
  local d=$BIG/runs/$key o=$OUT/runs/$key want=pass t0 r=0 bnd sw s v f
  rm -rf "$d" "$o"; mkdir -p "$d" "$o"
  while [ $# -gt 0 ]; do
    case $1 in
      --want) want=$2; shift 2;;
      *) echo "bad option $1 for $key"; shift;;
    esac
  done
  python3 "$ROOT/$PROVIDER" --row "$rid" --out "$d" < /dev/null > "$d/plan.log" 2>&1 || r=$?
  cp "$d/plan.log" "$o/"
  if [ $r != 0 ] || [ ! -f "$d/plan.json" ]; then
    failrow "$key" "$rid" "$want" "plan provider rc=$r: $(tail -1 "$d/plan.log")" "$o"; return 0
  fi
  bnd=$(python3 -c "import json,sys; r=json.load(open(sys.argv[1]))['rows'][sys.argv[2]]; print(400000 + r['end_ns'] // 25)" "$ROWS" "$rid") || {
    failrow "$key" "$rid" "$want" "row $rid not in rows.json" "$o"; return 0; }
  t0=$(date +%s); r=0
  ( cd "$BENCH" && env B2_PLAN="$d/plan.json" B2_ROW="$rid" B2_ROWS="$ROWS" B2_OUT="$d" COCOTB_RESULTS_FILE="$d/results.xml" \
      timeout -k 30 $((bnd / 1000 + 900)) make -s REPO="$ROOT" PERIOD_NS=25 SIM_BUILD="$BIG/build/icarus-p25" \
      CHIP_V="$ROOT/$PVIEW" COCOTB_PLUSARGS="+maxcyc=$bnd +dumpvcd=$d/pins-raw.vcd" ) < /dev/null > "$d/sim.log" 2>&1 || r=$?
  sw=$(( $(date +%s) - t0 ))
  s=$(grep -h '^B2SIM' "$d/sim.log" | tail -1 || true)
  if [ -f "$d/pins-raw.vcd" ]; then
    python3 "$J/vcdthin.py" "$d/pins-raw.vcd" "$d/pins.vcd" > "$d/thin.log" 2>&1 || echo "vcdthin failed" >> "$d/thin.log"
    rm -f "$d/pins-raw.vcd"
  fi
  python3 "$J/b2judge.py" --dir "$d" --rows "$ROWS" --want "$want" < /dev/null > "$d/judge.log" 2>&1 || true
  v=$(grep -h '^GC run=' "$d/judge.log" | tail -1 || true)
  echo "${v:-GC run=$rid key=$key proto=- verdict=FAIL want=$want as_wanted=NO reason=no judge line: $(tail -2 "$d/judge.log" | tr '\n' ' ')} sim_rc=$r sim_wall_s=$sw" > "$o/line.txt"
  echo "  sim $key rc=$r wall_s=$sw ${s:-no B2SIM line} $(cat "$d/thin.log" 2>/dev/null | tr '\n' ' ')" >> "$o/line.txt"
  for f in verdict.json result.json plan.json pins.txt judge.log sigrok.tsv thin.log; do
    if [ -f "$d/$f" ]; then cp "$d/$f" "$o/"; fi
  done
  tail -40 "$d/sim.log" > "$o/sim-tail.log"
  if [ -f "$d/judge.vcd" ]; then gzip -9 -c "$d/judge.vcd" > "$o/judge.vcd.gz"; fi
  if [ -f "$d/pins.vcd" ]; then gzip -6 -c "$d/pins.vcd" > "$o/pins.vcd.gz"; rm -f "$d/pins.vcd"; fi
  return 0
}
ALLLISTS=()
for st in "$@"; do
  case $st in
    offline)
      echo "== offline ($(TS))"
      r=0; python3 "$J/tests/test_b2.py" > "$OUT/logs/test_b2.txt" 2>&1 || r=$?
      s=$(tail -1 "$OUT/logs/test_b2.txt")
      if [ $r = 0 ]; then chk ok b2-offline "$s"; else chk wrong b2-offline "rc=$r $s"; fi
      r=0; B2_IMPL=$J/tests/stubs python3 "$J/tests/test_b2.py" > "$OUT/logs/test_b2-stubs.txt" 2>&1 || r=$?
      s=$(tail -1 "$OUT/logs/test_b2-stubs.txt")
      case "$r $s" in "1 B2-OFFLINE SUMMARY pass="*" fail="[1-9]*) chk ok b2-offline-red "$s";; *) chk wrong b2-offline-red "rc=$r $s";; esac
      ;;
    cal)
      echo "== synthetic calibration with sigrok ($(TS))"
      r=0; python3 "$J/b2cal.py" --out "$OUT/cal" > "$OUT/logs/cal.txt" 2>&1 || r=$?
      cat "$OUT/logs/cal.txt"
      s=$(grep '^B2CAL SUMMARY' "$OUT/logs/cal.txt" | tail -1 || true)
      if [ $r = 0 ]; then chk ok calibration "$s"; else chk wrong calibration "rc=$r ${s:-no summary: $(tail -2 "$OUT/logs/cal.txt" | tr '\n' ' ')}"; fi
      ;;
    list:*)
      L=${st#list:}
      ALLLISTS+=("$PK/$L")
      [ -n "$BUILT" ] || build
      [ -n "$BUILT" ] || continue
      echo "== rows of $L ($(TS)), $PAR workers"
      while read -r key rid rest; do
        case "$key" in ""|\#*) continue;; esac
        while [ "$(jobs -rp | wc -l)" -ge "$PAR" ]; do wait -n || true; done
        # shellcheck disable=SC2086
        row "$key" "$rid" $rest &
      done < "$PK/$L"
      wait || true
      while read -r key rid rest; do
        case "$key" in ""|\#*) continue;; esac
        cat "$OUT/runs/$key/line.txt" 2>/dev/null || echo "GC run=$rid key=$key verdict=FAIL as_wanted=NO reason=row not run"
      done < "$PK/$L"
      echo "== end of rows of $L ($(TS))"
      ;;
    gate)
      echo "== gate ($(TS))"
      cat "${ALLLISTS[@]}" > "$OUT/all-rows.txt" 2>/dev/null || true
      r=0; python3 "$GC/gcsum.py" --list "$OUT/all-rows.txt" --runs "$OUT/runs" --receipt "$OUT/receipt.tsv" > "$OUT/logs/gate.txt" 2>&1 || r=$?
      v=$(grep '^GC SUMMARY' "$OUT/logs/gate.txt" | head -1 || true); echo "$v"
      if [ $r = 0 ]; then chk ok gate "$v"; else chk wrong gate "rc=$r ${v:-no summary}"; fi
      first=$(awk '!/^[[:space:]]*(#|$)/ {print $1; exit}' "$OUT/all-rows.txt")
      r=0; python3 "$GC/gcsum.py" --list "$OUT/all-rows.txt" --runs "$OUT/runs" --plant-skip "$first" > "$OUT/logs/gate-plant.txt" 2>&1 || r=$?
      v=$(grep '^GC SUMMARY' "$OUT/logs/gate-plant.txt" | head -1 || true); echo "$v"
      case "$r $v" in "1 GC SUMMARY"*"skip=1"*"verdict=FAIL planted_skip=$first"*) chk ok skip-calibration "$v";;
        *) chk wrong skip-calibration "rc=$r ${v:-no summary}";; esac
      ;;
    rejudge)
      echo "== rejudge of the run directories under cases/ ($(TS))"
      mkdir -p "$OUT/rejudge"
      r=0; python3 "$BENCH/rejudge.py" --cases "$ROOT/cases" --rows "$ROWS" --out "$OUT/rejudge" > "$OUT/logs/rejudge.txt" 2>&1 || r=$?
      cat "$OUT/logs/rejudge.txt"
      s=$(grep '^B2REJUDGE SUMMARY' "$OUT/logs/rejudge.txt" | tail -1 || true)
      if [ $r = 0 ] && [ -n "$s" ]; then chk ok rejudge "$s"; else chk wrong rejudge "rc=$r ${s:-no summary: $(tail -2 "$OUT/logs/rejudge.txt" | tr '\n' ' ')}"; fi
      ;;
    *) chk wrong step "unknown step $st";;
  esac
done
echo "B2RUN SUMMARY ok=$ok wrong=$wrong commit=$commit end $(TS)"
[ $wrong = 0 ]

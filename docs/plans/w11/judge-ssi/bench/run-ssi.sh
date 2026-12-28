#!/bin/bash
# W11-J SSI G-D bench, in-image runner (protoemu-judge:w3, through env/remote/bm-run.sh; see bm-ssi.sh). Role 卯;
# docs/plans/w11/judge-ssi/PROFILE.md §7.
# usage: bash docs/plans/w11/judge-ssi/bench/run-ssi.sh COMMIT [--plan PROVIDER] STEP...
#   --plan PROVIDER  the firmware plan provider (PROFILE §5: python3 PROVIDER --row ROW --out DIR writes DIR/plan.json),
#                    a path from the repository root; default the stub provider docs/plans/w11/judge-ssi/bench/stubplan.py
#   offline          test/judges/gd_ssi/tests/test_ssi.py on the judge (must pass) and on tests/stubs (must fail)
#   cal              test/judges/gd_ssi/calib.py: the synthetic calibration with sigrok (every case as wanted)
#   list:FILE        every row of FILE (docs/plans/w11/judge-ssi/lists/*.txt: 'KEY ROW [--want pass|red:J]'): the
#                    provider's plan -> one Icarus simulation (bench/ssi_tests.py) -> ssijudge.py; a 'GC run=...' line
#                    each. Rows run in SSI_PAR workers (default 3)
#   gate             gcsum.py of docs/plans/w7-a2/gc (unchanged) over the rows of every list step of this invocation ->
#                    'GC SUMMARY ...'; then the planted-skip calibration (the first row): verdict=FAIL skip=1 wanted
#   abdiff:KA,KB     test/judges/gd_ssi/abdiff.py on the runs KA (A) and KB (B): only the declared change (receipt (2))
# Prints 'CHECK ok|wrong NAME: ...' per check and 'SSIRUN SUMMARY ok=N wrong=M commit=C'; exit 1 if wrong > 0.
# Outputs: out/ssi (fetched: logs, calibration files, per run verdict.json, result.json, plan.json, pins.txt, judge.vcd.gz,
# pins.vcd.gz, sigrok.tsv), big/ssi (sim build and dumps; not fetched).
set -u
commit=$1; shift
ROOT=$(pwd)
PK=$ROOT/docs/plans/w11/judge-ssi
BENCH=$PK/bench
J=$ROOT/test/judges/gd_ssi
GC=$ROOT/docs/plans/w7-a2/gc
ROWS=$PK/lists/rows.json
PROVIDER=docs/plans/w11/judge-ssi/bench/stubplan.py
if [ "${1:-}" = --plan ]; then PROVIDER=$2; shift 2; fi
export PYTHONDONTWRITEBYTECODE=1 HOST_REPO=$ROOT
export PYTHONPATH=$BENCH:$J:$GC:$ROOT/test/host${PYTHONPATH:+:$PYTHONPATH}
OUT=$ROOT/out/ssi BIG=$ROOT/big/ssi
rm -rf "$OUT" "$BIG"; mkdir -p "$OUT/logs" "$OUT/runs" "$OUT/cal" "$BIG/runs" "$BIG/build"
PAR=${SSI_PAR:-3}
TS() { date -u '+%Y-%m-%dT%H:%M:%SZ'; }
ok=0; wrong=0
chk() { if [ "$1" = ok ]; then ok=$((ok + 1)); else wrong=$((wrong + 1)); fi; echo "CHECK $1 $2: $3"; }
echo "== W11-J SSI G-D bench, commit $commit, provider $PROVIDER, steps $*, start $(TS)"
echo "env: $(iverilog -V 2>&1 | head -1) | cocotb $(cocotb-config --version 2>&1) | $(python3 --version 2>&1) | $(nproc) CPUs | PAR=$PAR | $(sigrok-cli --version 2>&1 | head -1)"
PVIEW=${SSI_VIEW:-docs/plans/w7-a3/P/protoemu_chip.v}
PVIEW_SHA=${SSI_VIEW_SHA:-e3aa0895768c6cb6a98b54035f96beebafe03268dd778df6de9d5739b6c306bf}
PIN_SHA=6853e64e6d43a7af9088a9bb7543fa224fdadc7c8b9cd171074c0d433d7b3180
echo "view: $PVIEW sha256 $PVIEW_SHA (CHIP_V of every simulation)"
s=$(sha256sum "$PVIEW" | cut -c1-64)
[ "$s" = "$PVIEW_SHA" ] && chk ok pview-sha "$PVIEW $s" || chk wrong pview-sha "$PVIEW $s, expected $PVIEW_SHA"
s=$(sha256sum tt/src/protoemu_chip.v | cut -c1-64)
[ "$s" = "$PIN_SHA" ] && chk ok chip-sha "tt/src/protoemu_chip.v $s (pin 4d5de8f5)" || chk wrong chip-sha "tt/src/protoemu_chip.v $s, expected $PIN_SHA"
for f in "$J"/*.py "$BENCH"/*.py "$BENCH"/*.s "$BENCH"/Makefile "$ROWS" "$GC"/gcrtl.py "$GC"/gcplan.py "$GC"/gcsum.py \
         test/host/tb_host.v test/host/adapter.py test/host/hostdrv.py fw/host/hostif.py tools/gd/tests/cal/calplan.py \
         test/judges/vcd1.py test/judges/annot.py; do
  echo "sha256 $(sha256sum "$f")"
done
python3 -c "import cocotbext.spi, hashlib, inspect; import cocotbext.spi.spi as m; print('cocotbext-spi', cocotbext.spi.__version__, 'spi.py sha256', hashlib.sha256(open(inspect.getfile(m),'rb').read()).hexdigest())" 2>&1
dune build tools/asm/pasm.exe 2>&1 | tail -5; echo "dune exit=${PIPESTATUS[0]}"
BUILT=
build() {
  local sb=$BIG/build/icarus-p25 t0 r c; t0=$(date +%s)
  ( cd "$BENCH" && timeout -k 30 1800 make -s REPO="$ROOT" PERIOD_NS=25 SIM_BUILD="$sb" CHIP_V="$ROOT/$PVIEW" \
      "$sb/sim.vvp" ) < /dev/null > "$OUT/logs/build-p25.txt" 2>&1
  r=$?
  echo "  build p25 rc=$r wall_s=$(( $(date +%s) - t0 ))"
  [ $r = 0 ] && [ -s "$sb/sim.vvp" ] || { chk wrong build-p25 "rc=$r $(tail -3 "$OUT/logs/build-p25.txt" | tr '\n' ' ')"; return; }
  c=$(grep -o '"[^"]*protoemu_chip\.v";' "$sb/sim.vvp" | sort -u | tr '\n' ' ')
  [ "$c" = "\"$ROOT/$PVIEW\"; " ] && chk ok sim-view "compiled from $PVIEW only" || chk wrong sim-view "compiled from ${c:-no chip file}, selected $PVIEW"
  BUILT=1
}
# row KEY ROW [--want W]: plan, simulation, judge of one row; output in $OUT/runs/KEY
row() {
  local key=$1 rid=$2; shift 2
  local d=$BIG/runs/$key o=$OUT/runs/$key want=pass t0 r bnd sw s v f
  rm -rf "$d" "$o"; mkdir -p "$d" "$o"
  while [ $# -gt 0 ]; do
    case $1 in
      --want) want=$2; shift 2;;
      *) echo "bad option $1 for $key"; shift;;
    esac
  done
  python3 "$ROOT/$PROVIDER" --row "$rid" --out "$d" < /dev/null > "$d/plan.log" 2>&1
  r=$?
  cp "$d/plan.log" "$o/"
  if [ $r != 0 ] || [ ! -f "$d/plan.json" ]; then
    python3 -c "import json,sys; json.dump({'run':sys.argv[1],'proto':'ssi','verdict':'FAIL','want':sys.argv[2],'as_wanted':False,'fails':['rc'],'judges':{'rc':['FAIL',[sys.argv[3]]]}},open(sys.argv[4],'w'),indent=1)" \
      "$rid" "$want" "plan provider rc=$r: $(tail -1 "$d/plan.log")" "$o/verdict.json"
    echo "GC run=$rid key=$key proto=ssi verdict=FAIL want=$want as_wanted=NO reason=plan provider rc=$r" > "$o/line.txt"
    return
  fi
  bnd=$(python3 -c "import json,sys; r=json.load(open(sys.argv[1]))['rows'][sys.argv[2]]; print(400000 + r['end_ns'] // 25)" "$ROWS" "$rid")
  t0=$(date +%s)
  ( cd "$BENCH" && env SSI_PLAN="$d/plan.json" SSI_ROW="$rid" SSI_ROWS="$ROWS" SSI_OUT="$d" COCOTB_RESULTS_FILE="$d/results.xml" \
      timeout -k 30 $((bnd / 1000 + 900)) make -s REPO="$ROOT" PERIOD_NS=25 SIM_BUILD="$BIG/build/icarus-p25" \
      CHIP_V="$ROOT/$PVIEW" COCOTB_PLUSARGS="+maxcyc=$bnd +dumpvcd=$d/pins.vcd" ) < /dev/null > "$d/sim.log" 2>&1
  r=$?
  sw=$(( $(date +%s) - t0 ))
  s=$(grep -h '^SSISIM' "$d/sim.log" | tail -1)
  python3 "$J/ssijudge.py" --dir "$d" --rows "$ROWS" --want "$want" < /dev/null > "$d/judge.log" 2>&1
  v=$(grep -h '^GC run=' "$d/judge.log" | tail -1)
  echo "${v:-GC run=$rid key=$key proto=ssi verdict=FAIL as_wanted=NO reason=no judge line: $(tail -2 "$d/judge.log" | tr '\n' ' ')} sim_rc=$r sim_wall_s=$sw" > "$o/line.txt"
  echo "  sim $key rc=$r wall_s=$sw ${s:-no SSISIM line}" >> "$o/line.txt"
  for f in verdict.json result.json plan.json pins.txt judge.log sigrok.tsv; do
    [ -f "$d/$f" ] && cp "$d/$f" "$o/"
  done
  tail -40 "$d/sim.log" > "$o/sim-tail.log"
  [ -f "$d/judge.vcd" ] && gzip -9 -c "$d/judge.vcd" > "$o/judge.vcd.gz"
  [ -f "$d/pins.vcd" ] && gzip -9 -c "$d/pins.vcd" > "$o/pins.vcd.gz"
  rm -f "$d/pins.vcd"
}
ALLLISTS=()
for st in "$@"; do
  case $st in
    offline)
      echo "== offline ($(TS))"
      python3 "$J/tests/test_ssi.py" > "$OUT/logs/test_ssi.txt" 2>&1; r=$?
      [ $r = 0 ] && chk ok ssi-offline "$(tail -1 "$OUT/logs/test_ssi.txt")" || chk wrong ssi-offline "rc=$r $(tail -1 "$OUT/logs/test_ssi.txt")"
      SSI_IMPL=$J/tests/stubs python3 "$J/tests/test_ssi.py" > "$OUT/logs/test_ssi-stubs.txt" 2>&1; r=$?
      s=$(tail -1 "$OUT/logs/test_ssi-stubs.txt")
      case "$r $s" in "1 SSI-OFFLINE SUMMARY pass="*" fail="[1-9]*) chk ok ssi-offline-red "$s";; *) chk wrong ssi-offline-red "rc=$r $s";; esac
      ;;
    cal)
      echo "== synthetic calibration with sigrok ($(TS))"
      python3 "$J/calib.py" --out "$OUT/cal" > "$OUT/logs/cal.txt" 2>&1; r=$?
      cat "$OUT/logs/cal.txt"
      s=$(grep '^SSICAL SUMMARY' "$OUT/logs/cal.txt" | tail -1)
      [ $r = 0 ] && chk ok calibration "$s" || chk wrong calibration "rc=$r ${s:-no summary: $(tail -2 "$OUT/logs/cal.txt" | tr '\n' ' ')}"
      ;;
    list:*)
      L=${st#list:}
      ALLLISTS+=("$PK/$L")
      [ -n "$BUILT" ] || build
      echo "== rows of $L ($(TS)), $PAR workers"
      while read -r key rid rest; do
        case "$key" in ""|\#*) continue;; esac
        while [ "$(jobs -rp | wc -l)" -ge "$PAR" ]; do wait -n; done
        # shellcheck disable=SC2086
        row "$key" "$rid" $rest &
      done < "$PK/$L"
      wait
      while read -r key rid rest; do
        case "$key" in ""|\#*) continue;; esac
        cat "$OUT/runs/$key/line.txt" 2>/dev/null || echo "GC run=$rid key=$key verdict=FAIL as_wanted=NO reason=row not run"
      done < "$PK/$L"
      echo "== end of rows of $L ($(TS))"
      ;;
    gate)
      echo "== gate ($(TS))"
      cat "${ALLLISTS[@]}" > "$OUT/all-rows.txt" 2>/dev/null
      python3 "$GC/gcsum.py" --list "$OUT/all-rows.txt" --runs "$OUT/runs" --receipt "$OUT/receipt.tsv" > "$OUT/logs/gate.txt" 2>&1; r=$?
      v=$(grep '^GC SUMMARY' "$OUT/logs/gate.txt" | head -1); echo "$v"
      [ $r = 0 ] && chk ok gate "$v" || chk wrong gate "rc=$r ${v:-no summary}"
      first=$(awk '!/^[[:space:]]*(#|$)/ {print $1; exit}' "$OUT/all-rows.txt")
      python3 "$GC/gcsum.py" --list "$OUT/all-rows.txt" --runs "$OUT/runs" --plant-skip "$first" > "$OUT/logs/gate-plant.txt" 2>&1; r=$?
      v=$(grep '^GC SUMMARY' "$OUT/logs/gate-plant.txt" | head -1); echo "$v"
      case "$r $v" in "1 GC SUMMARY"*"skip=1"*"verdict=FAIL planted_skip=$first"*) chk ok skip-calibration "$v";;
        *) chk wrong skip-calibration "rc=$r ${v:-no summary}";; esac
      ;;
    abdiff:*)
      ka=${st#abdiff:}; kb=${ka#*,}; ka=${ka%%,*}
      echo "== A/B stimulus diff $ka / $kb ($(TS))"
      python3 "$J/abdiff.py" --rows "$ROWS" --a "$OUT/runs/$ka" --b "$OUT/runs/$kb" > "$OUT/logs/abdiff.txt" 2>&1; r=$?
      cat "$OUT/logs/abdiff.txt"
      v=$(grep '^SSI ABDIFF' "$OUT/logs/abdiff.txt" | tail -1)
      [ $r = 0 ] && chk ok abdiff "$v" || chk wrong abdiff "rc=$r ${v:-no line}"
      ;;
    *) chk wrong step "unknown step $st";;
  esac
done
echo "SSIRUN SUMMARY ok=$ok wrong=$wrong commit=$commit end $(TS)"
[ $wrong = 0 ]

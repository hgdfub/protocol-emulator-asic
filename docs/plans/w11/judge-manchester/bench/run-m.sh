#!/bin/bash
# W11-J Manchester judge and bench, in-image runner (protoemu-judge:w3, through env/remote/bm-run.sh; see bm-m.sh).
# Role 辰; docs/plans/w11/judge-manchester/PROFILE.md r1.
# usage: bash docs/plans/w11/judge-manchester/bench/run-m.sh COMMIT STEP...
#   offline      test/judges/gd_manchester/tests/test_gdm.py on the judge (must pass) and on tests/stubs (must fail)
#   cal          test/judges/gd_manchester/cal.py --sigrok: the synthetic calibration with sigrok ook on every TX line
#                (must say wrong=0 and good_ook_equal=N/N)
#   list:FILE    every row of FILE (a list of the package, 'KEY ROW [--want pass|red:COL] [--fwplan PATH]'; without
#                --fwplan MAN_FWPLAN): mprep.py -> one Icarus simulation (mtests.py) -> mjudge.py; a 'GC run=...' line
#                each. Rows run in MAN_PAR workers (default 3)
#   gate         docs/plans/w7-a2/gc/gcsum.py (unchanged) over the rows of every list step of this invocation ->
#                'GC SUMMARY ...'; GC VERIFY of the kept line and receipt; then the v1:277 calibration: the same gate
#                with one planted skip (the first row) must say verdict=FAIL skip=1
#   abdiff:A,B   test/judges/gd_manchester/abdiff.py on the pin logs of rows A and B (run earlier in this invocation):
#                the inputs may differ only on ui_in[1] within A's first frame's parity bit, up to A's run end
# MAN_VIEW=PATH MAN_VIEW_SHA=SHA256 select the chip view (default: the P view of pin 4d5de8f5, docs/plans/w7-a3/P);
# CHECK pview-sha checks it, CHECK chip-sha the staged tt/src/protoemu_chip.v (the pin), CHECK sim-view the compiled
# source list.
# Prints 'CHECK ok|wrong NAME: ...' per check and 'MANRUN SUMMARY ok=N wrong=M'; exit 1 if wrong > 0.
# Outputs: out/man (fetched: logs, calibration, verdicts, small results, pin logs, pins.vcd.gz per row), big/man
# (sim builds, dumps; not fetched).
set -u
commit=$1; shift
ROOT=$(pwd)
PKG=$ROOT/docs/plans/w11/judge-manchester
MB=$PKG/bench
J=$ROOT/test/judges/gd_manchester
GC=$ROOT/docs/plans/w7-a2/gc
export PYTHONDONTWRITEBYTECODE=1 HOST_REPO=$ROOT
export PYTHONPATH=$MB:$J:$ROOT/tools/gd/tests/cal:$GC:$ROOT/test/host${PYTHONPATH:+:$PYTHONPATH}
OUT=$ROOT/out/man BIG=$ROOT/big/man
rm -rf "$OUT" "$BIG"; mkdir -p "$OUT/logs" "$OUT/runs" "$BIG/runs" "$BIG/build"
PAR=${MAN_PAR:-3}
TS() { date -u '+%Y-%m-%dT%H:%M:%SZ'; }
ok=0; wrong=0
chk() { if [ "$1" = ok ]; then ok=$((ok + 1)); else wrong=$((wrong + 1)); fi; echo "CHECK $1 $2: $3"; }
jget() {   # jget FILE KEY... -> the value at that path of a JSON file (list indices as numbers)
  python3 -c 'import json, sys
v = json.load(open(sys.argv[1]))
for k in sys.argv[2:]:
    v = v[int(k)] if isinstance(v, list) else v[k]
print(v)' "$@"
}
echo "== W11-J Manchester, commit $commit, steps $*, start $(TS)"
echo "env: $(iverilog -V 2>&1 | head -1) | cocotb $(cocotb-config --version 2>&1) | $(python3 --version 2>&1) | $(nproc) CPUs | PAR=$PAR | $(sigrok-cli --version 2>&1 | head -1)"
PVIEW=${MAN_VIEW:-docs/plans/w7-a3/P/protoemu_chip.v}
PVIEW_SHA=${MAN_VIEW_SHA:-e3aa0895768c6cb6a98b54035f96beebafe03268dd778df6de9d5739b6c306bf}
PIN_SHA=6853e64e6d43a7af9088a9bb7543fa224fdadc7c8b9cd171074c0d433d7b3180
echo "view: $PVIEW sha256 $PVIEW_SHA (CHIP_V of every simulation)"
s=$(sha256sum "$PVIEW" | cut -c1-64)
[ "$s" = "$PVIEW_SHA" ] && chk ok pview-sha "$PVIEW $s" || chk wrong pview-sha "$PVIEW $s, expected $PVIEW_SHA"
s=$(sha256sum tt/src/protoemu_chip.v | cut -c1-64)
[ "$s" = "$PIN_SHA" ] && chk ok chip-sha "tt/src/protoemu_chip.v $s (pin 4d5de8f5)" || chk wrong chip-sha "tt/src/protoemu_chip.v $s, expected $PIN_SHA"
for f in "$J"/*.py "$MB"/*.py "$MB"/Makefile "$PKG"/stub/* "$GC"/gcrtl.py "$GC"/gcplan.py "$GC"/gcsum.py \
         test/host/tb_host.v test/host/adapter.py test/host/hostdrv.py fw/host/hostif.py test/judges/vcd1.py \
         tools/gd/tests/cal/calplan.py; do
  echo "sha256 $(sha256sum "$f")"
done
BUILT=no
build() {   # once, before the first row
  local sb=$BIG/build/icarus-p25 t0 r c; t0=$(date +%s)
  dune build tools/asm/pasm.exe > "$OUT/logs/dune.txt" 2>&1; r=$?
  [ $r = 0 ] && chk ok pasm "dune build tools/asm/pasm.exe" || { chk wrong pasm "dune rc=$r $(tail -3 "$OUT/logs/dune.txt" | tr '\n' ' ')"; return 1; }
  ( cd "$MB" && timeout -k 30 1800 make -s REPO="$ROOT" PERIOD_NS=25 SIM_BUILD="$sb" CHIP_V="$ROOT/$PVIEW" \
      "$sb/sim.vvp" ) < /dev/null > "$OUT/logs/build-p25.txt" 2>&1
  r=$?
  echo "  build p25 rc=$r wall_s=$(( $(date +%s) - t0 ))"
  [ $r = 0 ] && [ -s "$sb/sim.vvp" ] || { chk wrong build-p25 "rc=$r $(tail -3 "$OUT/logs/build-p25.txt" | tr '\n' ' ')"; return 1; }
  c=$(grep -o '"[^"]*protoemu_chip\.v";' "$sb/sim.vvp" | sort -u | tr '\n' ' ')
  [ "$c" = "\"$ROOT/$PVIEW\"; " ] && chk ok sim-view "compiled from $PVIEW only" || { chk wrong sim-view "compiled from ${c:-no chip file}, selected $PVIEW"; return 1; }
  BUILT=yes
}

# row KEY ROW OPTIONS...: prep, simulation, judge of one row; output in $OUT/runs/KEY
row() {
  local key=$1 run=$2; shift 2
  local d=$BIG/runs/$key o=$OUT/runs/$key want=pass fwp=${MAN_FWPLAN:-} t0 bnd r p
  rm -rf "$d" "$o"; mkdir -p "$d" "$o"
  while [ $# -gt 0 ]; do
    case $1 in
      --want) want=$2; shift 2;;
      --fwplan) fwp=$2; shift 2;;
      *) echo "bad option $1 for $key" > "$o/prep.log"; fwp=; break;;
    esac
  done
  if [ -n "$fwp" ]; then
    python3 "$MB/mprep.py" --row "$run" --fwplan "$fwp" --out "$d" < /dev/null >> "$d/prep.log" 2>&1
  else
    echo "MANPREP error $run no firmware plan (--fwplan or MAN_FWPLAN)" >> "$d/prep.log"
  fi
  cat "$d/prep.log" >> "$o/prep.log"
  if [ ! -f "$d/plan.json" ]; then
    p=$(grep -h '^MANPREP' "$d/prep.log" | tail -1)
    python3 -c "import json,sys; json.dump({'run':sys.argv[1],'proto':'manchester','verdict':'FAIL','want':sys.argv[2],'as_wanted':False,'fails':['rc'],'expect_fail':[],'judges':{'rc':['FAIL',[sys.argv[3]]]}},open(sys.argv[4],'w'),indent=1)" \
      "$run" "$want" "prep: ${p:-no MANPREP line}" "$o/verdict.json"
    echo "GC run=$run key=$key verdict=FAIL as_wanted=NO reason=prep: ${p:-no MANPREP line}" > "$o/line.txt"
    return
  fi
  bnd=$(jget "$d/plan.json" bound)
  t0=$(date +%s)
  ( cd "$MB" && env MAN_PLAN="$d/plan.json" MAN_OUT="$d" COCOTB_RESULTS_FILE="$d/results.xml" \
      timeout -k 30 $((bnd / 1000 + 900)) make -s REPO="$ROOT" PERIOD_NS=25 SIM_BUILD="$BIG/build/icarus-p25" \
      CHIP_V="$ROOT/$PVIEW" COCOTB_PLUSARGS="+maxcyc=$bnd +dumpvcd=$d/pins.vcd" ) < /dev/null > "$d/sim.log" 2>&1
  r=$?
  local sw=$(( $(date +%s) - t0 )) s v
  s=$(grep -h '^MANSIM' "$d/sim.log" | tail -1)
  python3 "$J/mjudge.py" --dir "$d" --want "$want" < /dev/null > "$d/judge.log" 2>&1
  v=$(grep -h '^GC run=' "$d/judge.log" | tail -1)
  echo "${v:-GC run=$run key=$key verdict=FAIL as_wanted=NO reason=no judge line: $(tail -2 "$d/judge.log" | tr '\n' ' ')} key=$key sim_rc=$r sim_wall_s=$sw" > "$o/line.txt"
  echo "  sim $key rc=$r wall_s=$sw ${s:-no MANSIM line}" >> "$o/line.txt"
  grep -h '^MANFRAME\|^MANRATE' "$d/judge.log" >> "$o/line.txt"
  for f in verdict.json result.json plan.json judge.log pins.txt ook.tsv results.xml; do
    [ -f "$d/$f" ] && cp "$d/$f" "$o/"
  done
  [ -f "$d/build/pasm.out" ] && cp "$d/build/pasm.out" "$o/"
  tail -40 "$d/sim.log" > "$o/sim-tail.log"
  [ -f "$d/tx.vcd" ] && gzip -c "$d/tx.vcd" > "$o/tx.vcd.gz"
  [ -f "$d/pins.vcd" ] && gzip -9 -c "$d/pins.vcd" > "$o/pins.vcd.gz"   # kept, so a kept run can be judged again
  rm -f "$d/pins.vcd"
}

ALLLISTS=()
for st in "$@"; do
  case $st in
    offline)
      echo "== offline ($(TS))"
      python3 "$J/tests/test_gdm.py" > "$OUT/logs/test_gdm.txt" 2>&1; r=$?
      s=$(tail -1 "$OUT/logs/test_gdm.txt")
      case "$r $s" in "0 GDM-OFFLINE SUMMARY pass="*" fail=0 "*) chk ok gdm-offline "$s";; *) chk wrong gdm-offline "rc=$r $s";; esac
      MAN_IMPL=$J/tests/stubs python3 "$J/tests/test_gdm.py" > "$OUT/logs/test_gdm-stubs.txt" 2>&1; r=$?
      s=$(tail -1 "$OUT/logs/test_gdm-stubs.txt")
      case "$r $s" in "1 GDM-OFFLINE SUMMARY pass=0 "*) chk ok gdm-offline-red "$s";; *) chk wrong gdm-offline-red "rc=$r $s";; esac
      ;;
    cal)
      echo "== synthetic calibration with sigrok ook ($(TS))"
      t0=$(date +%s)
      timeout -k 30 3000 python3 "$J/cal.py" --sigrok --out "$OUT/cal" < /dev/null > "$OUT/logs/cal.txt" 2>&1; r=$?
      grep -h '^CAL ' "$OUT/logs/cal.txt"
      s=$(grep -h '^GDM-CAL SUMMARY' "$OUT/logs/cal.txt" | tail -1)
      echo "  cal rc=$r wall_s=$(( $(date +%s) - t0 ))"
      ge=$(echo "$s" | sed -n 's/.*good_ook_equal=\([0-9]*\)\/[0-9]*.*/\1/p')
      gn=$(echo "$s" | sed -n 's/.*good_ook_equal=[0-9]*\/\([0-9]*\).*/\1/p')
      if [ $r = 0 ] && echo "$s" | grep -q ' wrong=0 ' && [ -n "$ge" ] && [ "$ge" = "$gn" ] && [ "$ge" -gt 0 ]; then
        chk ok cal "$s"
      else
        chk wrong cal "rc=$r ${s:-no GDM-CAL SUMMARY line: $(tail -3 "$OUT/logs/cal.txt" | tr '\n' ' ')}"
      fi
      ;;
    list:*)
      L=${st#list:}
      ALLLISTS+=("$L")
      echo "== rows of $L ($(TS)), $PAR workers"
      if [ $BUILT = no ]; then build || { echo "MANRUN SUMMARY ok=$ok wrong=$wrong commit=$commit end $(TS)"; exit 1; }; fi
      while read -r key run rest; do
        case "$key" in ""|\#*) continue;; esac
        while [ "$(jobs -rp | wc -l)" -ge "$PAR" ]; do wait -n; done
        # shellcheck disable=SC2086
        row "$key" "$run" $rest &
      done < "$PKG/$L"
      wait
      while read -r key run rest; do
        case "$key" in ""|\#*) continue;; esac
        cat "$OUT/runs/$key/line.txt" 2>/dev/null || echo "GC run=$run key=$key verdict=FAIL as_wanted=NO reason=row not run"
      done < "$PKG/$L"
      echo "== end of rows of $L ($(TS))"
      ;;
    gate)
      echo "== gate ($(TS))"
      cat "${ALLLISTS[@]/#/$PKG/}" > "$OUT/all-rows.txt" 2>/dev/null
      python3 "$GC/gcsum.py" --list "$OUT/all-rows.txt" --runs "$OUT/runs" --receipt "$OUT/receipt.tsv" > "$OUT/logs/gate.txt" 2>&1; r=$?
      v=$(grep '^GC SUMMARY' "$OUT/logs/gate.txt" | head -1); echo "$v"
      [ $r = 0 ] && chk ok gate "$v" || chk wrong gate "rc=$r ${v:-no summary}"
      python3 "$GC/gcsum.py" --list "$OUT/all-rows.txt" --runs "$OUT/runs" --verify-line "$OUT/logs/gate.txt" \
        --verify-receipt "$OUT/receipt.tsv" > "$OUT/logs/gate-verify.txt" 2>&1; r=$?
      v=$(grep '^GC VERIFY' "$OUT/logs/gate-verify.txt" | head -1); echo "$v"
      case "$v" in "GC VERIFY line=match receipt=match verdict=OK") chk ok verify-line "$v";;
        *) chk wrong verify-line "rc=$r ${v:-no GC VERIFY line: $(tail -1 "$OUT/logs/gate-verify.txt")}";; esac
      first=$(awk '!/^[[:space:]]*(#|$)/ {print $1; exit}' "$OUT/all-rows.txt")
      python3 "$GC/gcsum.py" --list "$OUT/all-rows.txt" --runs "$OUT/runs" --plant-skip "$first" > "$OUT/logs/gate-plant.txt" 2>&1; r=$?
      v=$(grep '^GC SUMMARY' "$OUT/logs/gate-plant.txt" | head -1); echo "$v"
      case "$r $v" in "1 GC SUMMARY"*"skip=1"*"verdict=FAIL planted_skip=$first"*) chk ok skip-calibration "$v";;
        *) chk wrong skip-calibration "rc=$r ${v:-no summary}";; esac
      ;;
    abdiff:*)
      ab=${st#abdiff:}; ka=${ab%%,*}; kb=${ab#*,}
      echo "== A/B stimulus diff $ka $kb ($(TS))"
      ra=$OUT/runs/$ka/result.json
      if lo=$(jget "$ra" peer frames 0 parity_start) && end=$(jget "$ra" info end_ns) && [ -f "$OUT/runs/$ka/pins.txt" ] \
          && [ -f "$OUT/runs/$kb/pins.txt" ]; then
        hi=$((lo + 10000))
        python3 "$J/abdiff.py" "$OUT/runs/$ka/pins.txt" "$OUT/runs/$kb/pins.txt" --lo-ns "$lo" --hi-ns "$hi" \
          --until-ns "$end" > "$OUT/logs/abdiff-$ka-$kb.txt" 2>&1; r=$?
        cat "$OUT/logs/abdiff-$ka-$kb.txt"
        v=$(grep '^ABDIFF verdict=' "$OUT/logs/abdiff-$ka-$kb.txt" | tail -1)
        [ $r = 0 ] && chk ok "abdiff-$ka-$kb" "$v" || chk wrong "abdiff-$ka-$kb" "rc=$r ${v:-no verdict}"
      else
        chk wrong "abdiff-$ka-$kb" "no pin logs or result of $ka / $kb"
      fi
      ;;
    *) chk wrong step "unknown step $st";;
  esac
done
echo "MANRUN SUMMARY ok=$ok wrong=$wrong commit=$commit end $(TS)"
[ $wrong = 0 ]

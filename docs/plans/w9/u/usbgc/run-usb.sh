#!/bin/bash
# W9-U USB family of the RTL G-C bench, in-image runner (protoemu-judge:w3, through env/remote/bm-run.sh; see
# bm-usb.sh). Role 乙; docs/plans/w9/u/usbgc/README.md.
# usage: bash docs/plans/w9/u/usbgc/run-usb.sh COMMIT STEP...
#   offline      tests/test_usbplan.py on usbgc/ (must pass) and on tests/stubs (must fail)
#   list:FILE    every row of FILE (usbgc/lists/*.txt: 'KEY RUN [--want pass|red:J] [--mut-fw ID] [--nco-dev X]
#                [--ack-of KEY1]'): usb_prep -> one Icarus simulation (usb_tests.py) -> usb_judge; a 'GC run=...' line
#                each. Rows run in USB_PAR workers (default 3); a row with --ack-of KEY1 must follow KEY1's row and runs
#                after it in the same worker (U-09's two-pass flow, run_matrix.main)
#   gate         gcsum.py of docs/plans/w7-a2/gc (unchanged) over the rows of every list step of this invocation ->
#                'GC SUMMARY ...'; GC VERIFY of the kept line and receipt; then the v1:277 calibration: the same gate
#                with one planted skip (the first row) must say verdict=FAIL skip=1
# USB_VIEW=PATH USB_VIEW_SHA=SHA256 select the chip view (default: the P view of pin 4d5de8f5, docs/plans/w7-a3/P,
# design ID 0x443C9DAA, the view the G-C runs on the final pin used); CHECK pview-sha checks it, CHECK chip-sha the
# staged tt/src/protoemu_chip.v (the pin, 6853e64e...), CHECK sim-view (once per build) the compiled source list.
# Prints 'CHECK ok|wrong NAME: ...' per check and 'USBRUN SUMMARY ok=N wrong=M'; exit 1 if wrong > 0.
# Outputs: out/usb (fetched: logs, verdicts, small results, judge views, pins.vcd.gz per run), big/usb (sim builds, dumps; not fetched).
set -u
commit=$1; shift
ROOT=$(pwd)
UG=$ROOT/docs/plans/w9/u/usbgc
GC=$ROOT/docs/plans/w7-a2/gc
export PYTHONDONTWRITEBYTECODE=1 HOST_REPO=$ROOT
export PYTHONPATH=$UG:$GC:$ROOT/test/host${PYTHONPATH:+:$PYTHONPATH}
OUT=$ROOT/out/usb BIG=$ROOT/big/usb
rm -rf "$OUT" "$BIG"; mkdir -p "$OUT/logs" "$OUT/runs" "$BIG/runs" "$BIG/build"
PAR=${USB_PAR:-3}
TS() { date -u '+%Y-%m-%dT%H:%M:%SZ'; }
ok=0; wrong=0
chk() { if [ "$1" = ok ]; then ok=$((ok + 1)); else wrong=$((wrong + 1)); fi; echo "CHECK $1 $2: $3"; }
echo "== W9-U USB on the RTL, commit $commit, steps $*, start $(TS)"
echo "env: $(iverilog -V 2>&1 | head -1) | cocotb $(cocotb-config --version 2>&1) | $(python3 --version 2>&1) | $(nproc) CPUs | PAR=$PAR | $(sigrok-cli --version 2>&1 | head -1)"
PVIEW=${USB_VIEW:-docs/plans/w7-a3/P/protoemu_chip.v}
PVIEW_SHA=${USB_VIEW_SHA:-e3aa0895768c6cb6a98b54035f96beebafe03268dd778df6de9d5739b6c306bf}
PIN_SHA=6853e64e6d43a7af9088a9bb7543fa224fdadc7c8b9cd171074c0d433d7b3180
echo "view: $PVIEW sha256 $PVIEW_SHA (CHIP_V of every simulation)"
s=$(sha256sum "$PVIEW" | cut -c1-64)
[ "$s" = "$PVIEW_SHA" ] && chk ok pview-sha "$PVIEW $s" || chk wrong pview-sha "$PVIEW $s, expected $PVIEW_SHA"
s=$(sha256sum tt/src/protoemu_chip.v | cut -c1-64)
[ "$s" = "$PIN_SHA" ] && chk ok chip-sha "tt/src/protoemu_chip.v $s (pin 4d5de8f5)" || chk wrong chip-sha "tt/src/protoemu_chip.v $s, expected $PIN_SHA"
for f in "$UG"/*.py "$UG"/Makefile "$GC"/gcrtl.py "$GC"/gcplan.py "$GC"/gcsum.py test/host/tb_host.v test/host/adapter.py \
         test/host/hostdrv.py fw/host/hostif.py fw/usb/usb_device.s test/usb_model/*.py test/judges/usb_line.py \
         test/judges/usb_resample.py; do
  echo "sha256 $(sha256sum "$f")"
done
dune build tools/asm/pasm.exe 2>&1 | tail -5; echo "dune exit=${PIPESTATUS[0]}"

# build PERIOD: compile the simulation of one clock once (before the workers start)
VIEWCHKED=" "
build() {
  local per=$1 sb=$BIG/build/icarus-p$1 t0; t0=$(date +%s)
  ( cd "$UG" && timeout -k 30 1800 make -s REPO="$ROOT" PERIOD_NS="$per" SIM_BUILD="$sb" CHIP_V="$ROOT/$PVIEW" \
      "$sb/sim.vvp" ) < /dev/null > "$OUT/logs/build-p$per.txt" 2>&1
  local r=$? c
  echo "  build p$per rc=$r wall_s=$(( $(date +%s) - t0 ))"
  [ $r = 0 ] && [ -s "$sb/sim.vvp" ] || { chk wrong "build-p$per" "rc=$r $(tail -3 "$OUT/logs/build-p$per.txt" | tr '\n' ' ')"; return; }
  c=$(grep -o '"[^"]*protoemu_chip\.v";' "$sb/sim.vvp" | sort -u | tr '\n' ' ')
  [ "$c" = "\"$ROOT/$PVIEW\"; " ] && chk ok sim-view "p$per: compiled from $PVIEW only" || chk wrong sim-view "p$per: compiled from ${c:-no chip file}, selected $PVIEW"
}

# row KEY RUN OPTIONS...: prep, simulation, judge of one row; output in $OUT/runs/KEY
row() {
  local key=$1 run=$2; shift 2
  local d=$BIG/runs/$key o=$OUT/runs/$key want=pass prep=() t0 per bnd r
  rm -rf "$d" "$o"; mkdir -p "$d" "$o"
  while [ $# -gt 0 ]; do
    case $1 in
      --want) want=$2; shift 2;;
      --mut-fw|--nco-dev) prep+=("$1" "$2"); shift 2;;
      --ack-of) prep+=(--ack-of "$BIG/runs/$2"); shift 2;;
      *) echo "bad option $1 for $key"; shift;;
    esac
  done
  python3 "$UG/usb_prep.py" --run "$run" --out "$d" "${prep[@]}" < /dev/null > "$d/prep.log" 2>&1
  cp "$d/prep.log" "$o/"
  if [ ! -f "$d/plan.json" ]; then
    local p; p=$(grep -h '^USBPREP' "$d/prep.log" | tail -1)
    python3 -c "import json,sys; json.dump({'run':sys.argv[1],'proto':'usb','verdict':'FAIL','want':sys.argv[2],'as_wanted':False,'fails':['prep'],'expect_fail':[],'judges':{'rc':['FAIL',[sys.argv[3]]]}},open(sys.argv[4],'w'),indent=1)" \
      "$run" "$want" "prep: ${p:-no USBPREP line}" "$o/verdict.json"
    echo "GC run=$run key=$key verdict=FAIL as_wanted=NO reason=prep: ${p:-no USBPREP line}" > "$o/line.txt"
    return
  fi
  per=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['clk'])" "$d/plan.json")
  bnd=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['bound'])" "$d/plan.json")
  t0=$(date +%s)
  ( cd "$UG" && env USB_PLAN="$d/plan.json" USB_OUT="$d" COCOTB_RESULTS_FILE="$d/results.xml" \
      timeout -k 30 $((bnd / 1000 + 900)) make -s REPO="$ROOT" PERIOD_NS="$per" SIM_BUILD="$BIG/build/icarus-p$per" \
      CHIP_V="$ROOT/$PVIEW" COCOTB_PLUSARGS="+maxcyc=$bnd +dumpvcd=$d/pins.vcd" ) < /dev/null > "$d/sim.log" 2>&1
  r=$?
  local sw=$(( $(date +%s) - t0 )) s v
  s=$(grep -h '^USBSIM' "$d/sim.log" | tail -1)
  python3 "$UG/usb_judge.py" --dir "$d" --want "$want" < /dev/null > "$d/judge.log" 2>&1
  v=$(grep -h '^GC run=' "$d/judge.log" | tail -1)
  echo "${v:-GC run=$run key=$key verdict=FAIL as_wanted=NO reason=no judge line: $(tail -2 "$d/judge.log" | tr '\n' ' ')} key=$key sim_rc=$r sim_wall_s=$sw" > "$o/line.txt"
  echo "  sim $key rc=$r wall_s=$sw ${s:-no USBSIM line}" >> "$o/line.txt"
  for f in verdict.json result.json plan.json judge.log meta.json state.txt sigrok.tsv script.txt prep.log; do
    [ -f "$d/$f" ] && cp "$d/$f" "$o/"
  done
  tail -40 "$d/sim.log" > "$o/sim-tail.log"
  [ -f "$d/judge.vcd" ] && gzip -c "$d/judge.vcd" > "$o/judge.vcd.gz"
  [ -f "$d/pins.vcd" ] && gzip -9 -c "$d/pins.vcd" > "$o/pins.vcd.gz"   # kept, so a kept run can be judged again (usb_judge.py reads it)
  rm -f "$d/pins.vcd" "$d/pad.vcd"
}

unit() {   # rows of one unit, in order, in this worker
  local line
  for line in "$@"; do
    # shellcheck disable=SC2086
    row $line
  done
}

ALLLISTS=()
for st in "$@"; do
  case $st in
    offline)
      echo "== offline ($(TS))"
      python3 "$UG/tests/test_usbplan.py" > "$OUT/logs/test_usbplan.txt" 2>&1; r=$?
      [ $r = 0 ] && chk ok usbplan-offline "$(tail -1 "$OUT/logs/test_usbplan.txt")" || chk wrong usbplan-offline "rc=$r $(tail -1 "$OUT/logs/test_usbplan.txt")"
      USB_IMPL=$UG/tests/stubs python3 "$UG/tests/test_usbplan.py" > "$OUT/logs/test_usbplan-stubs.txt" 2>&1; r=$?
      s=$(tail -1 "$OUT/logs/test_usbplan-stubs.txt")
      case "$r $s" in "1 USBPLAN-OFFLINE SUMMARY pass=0 "*) chk ok usbplan-offline-red "$s";; *) chk wrong usbplan-offline-red "rc=$r $s";; esac
      ;;
    list:*)
      L=${st#list:}
      ALLLISTS+=("$L")
      echo "== rows of $L ($(TS)), $PAR workers"
      for per in $(awk '!/^[[:space:]]*(#|$)/ {print $2}' "$UG/$L" | sed -n 's/^U-[0-9ab]*_p\(2[05]\)_.*/\1/p' | sort -u); do
        case "$VIEWCHKED" in *" $per "*) ;; *) VIEWCHKED="$VIEWCHKED$per "; build "$per";; esac
      done
      units=(); cur=()
      while read -r key run rest; do
        case "$key" in ""|\#*) continue;; esac
        case " $rest " in
          *" --ack-of "*)
            ref=$(echo "$rest" | sed -n 's/.*--ack-of \([^ ]*\).*/\1/p')
            first=${cur[0]%% *}
            [ "$ref" = "$first" ] || { chk wrong "list-order" "$key: --ack-of $ref does not follow $ref"; continue; }
            cur+=("$key $run $rest");;
          *)
            [ ${#cur[@]} -gt 0 ] && units+=("$(printf '%s\n' "${cur[@]}")")
            cur=("$key $run $rest");;
        esac
      done < "$UG/$L"
      [ ${#cur[@]} -gt 0 ] && units+=("$(printf '%s\n' "${cur[@]}")")
      echo "  ${#units[@]} units"
      for u in "${units[@]}"; do
        while [ "$(jobs -rp | wc -l)" -ge "$PAR" ]; do wait -n; done
        mapfile -t rows <<< "$u"
        unit "${rows[@]}" &
      done
      wait
      while read -r key run rest; do
        case "$key" in ""|\#*) continue;; esac
        cat "$OUT/runs/$key/line.txt" 2>/dev/null || echo "GC run=$run key=$key verdict=FAIL as_wanted=NO reason=row not run"
      done < "$UG/$L"
      echo "== end of rows of $L ($(TS))"
      ;;
    gate)
      echo "== gate ($(TS))"
      cat "${ALLLISTS[@]/#/$UG/}" > "$OUT/all-rows.txt" 2>/dev/null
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
    *) chk wrong step "unknown step $st";;
  esac
done
echo "USBRUN SUMMARY ok=$ok wrong=$wrong commit=$commit end $(TS)"
[ $wrong = 0 ]

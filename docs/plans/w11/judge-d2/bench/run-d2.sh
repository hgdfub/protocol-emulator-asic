#!/bin/bash
# W11-JUDGE-D2 bench and judges, in-image runner (protoemu-judge:w3, through env/remote/bm-run.sh; see bm-d2.sh).
# docs/plans/w11/judge-d2/PROFILE.md §4. Copied from docs/plans/w11/judge-c4/bench/run-c4.sh (W11-JUDGE-C4).
# usage: bash docs/plans/w11/judge-d2/bench/run-d2.sh COMMIT STEP...
#   offline        test/judges/td_d2/tests/test_td_d2.py on the judges (must pass) and on tests/stubs (must fail
#                  with pass=0)
#   cal            test/judges/td_d2/cal/run_cal.py: synthetic runs from PROFILE through the judges, thresholds red
#                  and green, sigrok sdcard_sd / iec on good and one-bit / one-edge-wrong files
#   list:FILE      every row of FILE (docs/plans/w11/judge-d2/lists/*.txt; the protocol from the file name: 'sd'
#                  or 'iec' in it): plan -> one Icarus simulation (d2_tests.py) -> sd_judge.py / iec_judge.py; a
#                  'GC run=...' line each; D2_PAR workers (default 1). The rows of every list step are the gate's.
#   opt:FILE       the same for a list of optional rows (lists/sd-opt.txt, lists/iec-opt.txt): run and judged, a
#                  'GC run=...' line each and one 'OPT FILE rows=N pass=P fail=F ...' line; outputs in out/d2/opt/KEY;
#                  not part of the gate and not counted in the summary's wrong
#   hostcal:FILE   the peer's own calibration (PROFILE §4): every row of FILE (lists/hostcal-sd.txt,
#                  lists/hostcal-iec.txt) simulated with the silent stub chip and the bench-side reference master
#                  (D2_HOSTCAL=1: sd_ref / iec_ref driving the chip's pads from outside), then the judge with
#                  --hostcal (the reference master's recorded drive in the chip's place) -> 'D2HOST ok|wrong KEY:
#                  ...'; outputs in out/d2/hostcal/KEY (not part of the gate)
#   gate           docs/plans/w7-a2/gc/gcsum.py (unchanged) over the rows of every list step of this invocation ->
#                  'GC SUMMARY ...'; GC VERIFY of the kept line and receipt; then the planted-skip calibration: the
#                  same gate with one planted skip (the first row) must say verdict=FAIL skip=1
# Plans: a row's PLAN is fw/sdhost/plans/PLAN.json or fw/iec/plans/PLAN.json (by protocol); a PLAN with a '/' is a
# repository path. A row with a rate= switch (the limit-rate row) also gets the nominal plan (init / bus; for a
# PLAN with a '/', the plan itself) as plan-nominal.json: the judge compares the program words (PROFILE §1.2).
# D2_VIEW=PATH D2_VIEW_SHA=SHA256 select the chip view (default: the P view of pin 4d5de8f5,
# docs/plans/w7-a3/P/protoemu_chip.v, the view of the G-C and G-D calibration runs).
# Prints 'CHECK ok|wrong NAME: ...' per check and 'D2RUN SUMMARY ok=N wrong=M'; exit 1 if wrong > 0.
# Outputs: out/d2 (fetched: logs, verdicts, results, pin logs, pins.vcd.gz per run), big/d2 (builds, dumps).
set -euo pipefail
commit=$1; shift
ROOT=$(pwd)
JS=$ROOT/docs/plans/w11/judge-d2
B=$JS/bench
GS=$ROOT/test/judges/td_d2
GC=$ROOT/docs/plans/w7-a2/gc
export PYTHONDONTWRITEBYTECODE=1 HOST_REPO=$ROOT
export PYTHONPATH=$B:$GS:$GC:$ROOT/tools/gd/tests/cal:$ROOT/test/host${PYTHONPATH:+:$PYTHONPATH}
OUT=$ROOT/out/d2 BIG=$ROOT/big/d2
rm -rf "$OUT" "$BIG"; mkdir -p "$OUT/logs" "$OUT/runs" "$BIG/runs" "$BIG/build"
PAR=${D2_PAR:-1}
TS() { date -u '+%Y-%m-%dT%H:%M:%SZ'; }
ok=0; wrong=0
chk() { if [ "$1" = ok ]; then ok=$((ok + 1)); else wrong=$((wrong + 1)); fi; echo "CHECK $1 $2: $3"; }
echo "== W11-JUDGE-D2, commit $commit, steps $*, start $(TS)"
echo "env: $(iverilog -V 2>&1 | head -1) | cocotb $(cocotb-config --version 2>&1) | $(python3 --version 2>&1) | $(nproc) CPUs | PAR=$PAR | $(sigrok-cli --version 2>&1 | head -1)"
PVIEW=${D2_VIEW:-docs/plans/w7-a3/P/protoemu_chip.v}
PVIEW_SHA=${D2_VIEW_SHA:-e3aa0895768c6cb6a98b54035f96beebafe03268dd778df6de9d5739b6c306bf}
s=$(sha256sum "$PVIEW" | cut -c1-64)
if [ "$s" = "$PVIEW_SHA" ]; then chk ok pview-sha "$PVIEW $s"; else chk wrong pview-sha "$PVIEW $s, expected $PVIEW_SHA"; fi
for f in "$B"/*.py "$B"/Makefile "$GS"/*.py "$GS"/cal/*.py "$GC"/gcrtl.py "$GC"/gcplan.py "$GC"/gcsum.py \
         test/host/tb_host.v test/host/adapter.py test/host/hostdrv.py test/host/padmon.py fw/host/hostif.py \
         tools/gd/tests/cal/calplan.py; do
  echo "sha256 $(sha256sum "$f")"
done
# the decoders that run are the ones whose source was read (raw/sigrok-sdcard_sd-iec-0.5.3.txt and raw/sources.txt
# keep their sha256)
for n in sdcard_sd iec; do
  f=/usr/share/libsigrokdecode/decoders/$n/pd.py
  h=$(sha256sum "$f" | cut -c1-64)
  echo "sha256 $h  $f"
  if grep -q "^# sha256 $h  x/usr/share/libsigrokdecode/decoders/$n/pd.py\$" "$JS/raw/sigrok-sdcard_sd-iec-0.5.3.txt"; then
    chk ok "decoder-$n" "pd.py $h = the source in raw/sigrok-sdcard_sd-iec-0.5.3.txt"
  else chk wrong "decoder-$n" "pd.py $h is not the source recorded in raw/sigrok-sdcard_sd-iec-0.5.3.txt"; fi
done
f=/usr/share/libsigrokdecode/decoders/common/sdcard/mod.py
h=$(sha256sum "$f" | cut -c1-64)
echo "sha256 $h  $f"
if grep -q "^$h  decoders/common/sdcard/mod.py\$" "$JS/raw/sources.txt"; then
  chk ok decoder-sdcard-common "mod.py $h = the file recorded in raw/sources.txt"
else chk wrong decoder-sdcard-common "mod.py $h is not the file recorded in raw/sources.txt"; fi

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

proto_of() {   # FILE -> sdhost | iec | '' (ambiguous or none)
  case $1 in *sd*iec*|*iec*sd*) echo "";; *sd*) echo sdhost;; *iec*) echo iec;; *) echo "";; esac
}
judge_of() { case $1 in sdhost) echo sd_judge.py;; *) echo iec_judge.py;; esac; }

fail_row() {   # SUB KEY LINE WANT REASON PROTO: a verdict for a row that could not run
  local o=$OUT/$1/$2
  mkdir -p "$o"
  python3 -c "import json,sys; json.dump({'run':sys.argv[1],'proto':sys.argv[6],'row':sys.argv[2],'verdict':'FAIL','want':sys.argv[3],'as_wanted':False,'fails':['rc'],'judges':{'rc':['FAIL',[sys.argv[4]]]}},open(sys.argv[5],'w'),indent=1)" \
    "$2" "$3" "$4" "$5" "$o/verdict.json" "$6"
  echo "GC run=$2 proto=$6 verdict=FAIL as_wanted=NO reason=$5" > "$o/line.txt"
}

# row SUB PROTO LINE [hostcal]: plan, simulation, judge of one row; output in $OUT/SUB/KEY (SUB: runs, opt, hostcal)
row() {
  local sub=$1 proto=$2 line=$3 hc=${4:-} key plan want d o pf bnd dur nom t0 r=0 sw v s jopt="" ref=0
  key=$(echo "$line" | awk '{print $1}')
  plan=$(echo "$line" | awk '{print $2}')
  want=$(echo "$line" | sed -n 's/.*--want \([^ ]*\).*/\1/p'); want=${want:-pass}
  d=$BIG/$sub/$key o=$OUT/$sub/$key
  rm -rf "$d" "$o"; mkdir -p "$d" "$o"
  if [ -n "$hc" ]; then jopt=--hostcal; ref=1; fi
  case $plan in */*) pf=$ROOT/$plan;; *) pf=$ROOT/fw/$proto/plans/$plan.json;; esac
  if [ ! -f "$pf" ]; then fail_row "$sub" "$key" "$line" "$want" "plan file ${pf#$ROOT/} missing" "$proto"; return 0; fi
  cp "$pf" "$d/plan.json"
  case " $line " in *" rate="*)
    case $plan in */*) nom=$pf;; *) case $proto in sdhost) nom=$ROOT/fw/sdhost/plans/init.json;; *) nom=$ROOT/fw/iec/plans/bus.json;; esac;; esac
    [ -f "$nom" ] && cp "$nom" "$d/plan-nominal.json" || true;;
  esac
  bnd=$(python3 "$B/bound.py" "$proto" "$line" 2>"$d/bound.err") || {
    fail_row "$sub" "$key" "$line" "$want" "row: $(tail -1 "$d/bound.err")" "$proto"; return 0; }
  dur=${bnd#* }; bnd=${bnd%% *}
  t0=$(date +%s)
  ( cd "$B" && env D2_PROTO="$proto" D2_HOSTCAL="$ref" D2_ROW="$line" D2_PLAN="$d/plan.json" D2_OUT="$d" \
      D2_MAXCYC="$bnd" COCOTB_RESULTS_FILE="$d/results.xml" timeout -k 30 $((bnd / 1000 + 900)) make -s REPO="$ROOT" \
      PERIOD_NS=25 SIM_BUILD="$BIG/build/icarus-p25" CHIP_V="$ROOT/$PVIEW" \
      COCOTB_PLUSARGS="+maxcyc=$bnd +dumpvcd=$d/pins.vcd" ) < /dev/null > "$d/sim.log" 2>&1 || r=$?
  sw=$(( $(date +%s) - t0 ))
  s=$(grep -h '^D2SIM' "$d/sim.log" | tail -1 || true)
  # shellcheck disable=SC2086
  python3 "$GS/$(judge_of "$proto")" --dir "$d" --row "$line" $jopt < /dev/null > "$d/judge.log" 2>&1 || true
  v=$(grep -h '^GC run=' "$d/judge.log" | tail -1 || true)
  echo "${v:-GC run=$key verdict=FAIL as_wanted=NO reason=no judge line: $(tail -2 "$d/judge.log" | tr '\n' ' ')} sim_rc=$r sim_wall_s=$sw" > "$o/line.txt"
  echo "  sim $key rc=$r wall_s=$sw ref_D=$dur maxcyc=$bnd ${s:-no D2SIM line}" >> "$o/line.txt"
  [ -f "$d/verdict.json" ] || fail_row "$sub" "$key" "$line" "$want" "no verdict.json (judge: $(tail -1 "$d/judge.log"))" "$proto"
  for f in verdict.json result.json plan.json plan-nominal.json judge.log sigrok.json pins.txt; do
    [ -f "$d/$f" ] && cp "$d/$f" "$o/" || true
  done
  tail -60 "$d/sim.log" > "$o/sim-tail.log" || true
  [ -f "$d/judge.vcd" ] && gzip -c "$d/judge.vcd" > "$o/judge.vcd.gz" || true
  [ -f "$d/pins.vcd" ] && gzip -9 -c "$d/pins.vcd" > "$o/pins.vcd.gz" || true
  rm -f "$d/pins.vcd" "$d/judge.vcd"
  return 0
}

# rows SUB PROTO FILE [hostcal]: every row of FILE through row(), D2_PAR at once; then the rows' lines in list order
rows() {
  local sub=$1 proto=$2 L=$3 hc=${4:-} line key
  mkdir -p "$OUT/$sub" "$BIG/$sub"
  while IFS= read -r line; do
    line=${line%%#*}
    [ -n "${line// /}" ] || continue
    while [ "$(jobs -rp | wc -l)" -ge "$PAR" ]; do wait -n || true; done
    row "$sub" "$proto" "$line" "$hc" &
  done < "$JS/$L"
  wait || true
  while IFS= read -r line; do
    line=${line%%#*}
    [ -n "${line// /}" ] || continue
    key=$(echo "$line" | awk '{print $1}')
    cat "$OUT/$sub/$key/line.txt" 2>/dev/null || echo "GC run=$key verdict=FAIL as_wanted=NO reason=row not run"
  done < "$JS/$L"
}

# count SUB FILE -> "N BAD KEYS": rows of FILE, those whose verdict.json is not as wanted, and their keys
count() {
  python3 - "$OUT/$1" "$JS/$2" <<'PYEOF'
import json, os, sys
n, bad = 0, []
for line in open(sys.argv[2]):
    t = line.split("#", 1)[0].split()
    if not t:
        continue
    n += 1
    try:
        ok = json.load(open(os.path.join(sys.argv[1], t[0], "verdict.json"))).get("as_wanted") is True
    except (OSError, ValueError):
        ok = False
    if not ok:
        bad.append(t[0])
print(n, len(bad), ",".join(bad) or "-")
PYEOF
}

ALLLISTS=()
for st in "$@"; do
  case $st in
    offline)
      echo "== offline ($(TS))"
      r=0; python3 "$GS/tests/test_td_d2.py" > "$OUT/logs/offline.txt" 2>&1 || r=$?
      s=$(tail -1 "$OUT/logs/offline.txt")
      if [ $r = 0 ]; then chk ok offline "$s"; else chk wrong offline "rc=$r $s"; fi
      r=0; TD_D2_IMPL=$GS/tests/stubs python3 "$GS/tests/test_td_d2.py" > "$OUT/logs/offline-stubs.txt" 2>&1 || r=$?
      s=$(tail -1 "$OUT/logs/offline-stubs.txt")
      case "$r $s" in "1 TD-D2-OFFLINE SUMMARY pass=0 "*) chk ok offline-red "$s";; *) chk wrong offline-red "rc=$r $s";; esac
      ;;
    cal)
      echo "== cal ($(TS))"
      r=0; python3 "$GS/cal/run_cal.py" --out "$OUT/cal" > "$OUT/logs/cal.txt" 2>&1 || r=$?
      grep '^D2CAL' "$OUT/logs/cal.txt" | cut -c1-400 || true
      s=$(grep '^D2CAL SUMMARY' "$OUT/logs/cal.txt" | tail -1 || true)
      if [ $r = 0 ]; then chk ok cal "$s"; else chk wrong cal "rc=$r ${s:-no summary} $(tail -2 "$OUT/logs/cal.txt" | tr '\n' ' ' | cut -c1-300)"; fi
      ;;
    list:*|opt:*|hostcal:*)
      K=${st%%:*}; L=${st#*:}
      P=$(proto_of "$L")
      if [ -z "$P" ] || [ ! -f "$JS/$L" ]; then chk wrong "$K-$L" "no such list, or no single protocol (sd, iec) in the file name"; continue; fi
      [ $BUILT = yes ] || build || { echo "D2RUN SUMMARY ok=$ok wrong=$wrong commit=$commit end $(TS)"; exit 1; }
      echo "== $K rows of $L ($P, $(TS)), $PAR workers"
      case $K in
        list)
          ALLLISTS+=("$L")
          rows runs "$P" "$L"
          ;;
        opt)
          rows opt "$P" "$L"
          read -r n bad keys <<< "$(count opt "$L")"
          echo "OPT $L rows=$n pass=$((n - bad)) fail=$bad fails=$keys (optional rows: reported, not gated)"
          ;;
        hostcal)
          rows hostcal "$P" "$L" hostcal | sed 's/^GC run=\([^ ]*\) \(.*as_wanted=yes.*\)$/D2HOST ok \1: \2/; s/^GC run=\([^ ]*\) \(.*\)$/D2HOST wrong \1: \2/'
          read -r n bad keys <<< "$(count hostcal "$L")"
          if [ "$bad" = 0 ] && [ "$n" -gt 0 ]; then chk ok "hostcal-$L" "rows=$n wrong=0"; else chk wrong "hostcal-$L" "rows=$n wrong=$bad ($keys)"; fi
          ;;
      esac
      echo "== end of $K rows of $L ($(TS))"
      ;;
    gate)
      echo "== gate ($(TS))"
      if [ ${#ALLLISTS[@]} = 0 ]; then chk wrong gate "no list step before the gate"; continue; fi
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
echo "D2RUN SUMMARY ok=$ok wrong=$wrong commit=$commit end $(TS)"
[ $wrong = 0 ]

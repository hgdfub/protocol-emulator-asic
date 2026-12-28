#!/bin/bash
# W11-J SMBus+PEC bench and judge, in-image runner (protoemu-judge:w3, through env/remote/bm-run.sh; see bm-smbus.sh).
# Role 寅; docs/plans/w11/judge-smbus/PROFILE.md.
# usage: bash docs/plans/w11/judge-smbus/bench/run-smbus.sh COMMIT STEP...
#   offline        test/judges/gd_smbus/tests/test_gd_smbus.py on the judge (must pass) and on tests/stubs (must fail
#                  with pass=0)
#   cal            test/judges/gd_smbus/cal/run_cal.py: synthetic VCDs from the spec through sigrok and the judge
#   list:FILE      every row of FILE (docs/plans/w11/judge-smbus/lists/*.txt): plan -> one Icarus simulation
#                  (smbus_tests.py) -> smbus_judge.py; a 'GC run=...' line each; SMBUS_PAR workers (default 1)
#   abdiff:A:B:W[:silent]  abdiff.py on the kept runs of rows A and B (silent: --silent-chip, the bench's own
#                  stimulus check with the silent stub and the bench-side target); W = ok or wrong (wanted verdict)
#   refcheck:FILE  r2: every --ref-target row of FILE except --ab B (already run by list:FILE): the judge columns seq,
#                  pec, tim, rc and hyg PASS, i.e. the peer, the bench-side reference target and sigrok give the
#                  expected bus for every message kind of that row (the chip is silent, so bits and rx are red)
#   gate           docs/plans/w7-a2/gc/gcsum.py (unchanged) over the rows of every list step of this invocation ->
#                  'GC SUMMARY ...'; GC VERIFY of the kept line and receipt; then the v1:277 calibration: the same
#                  gate with one planted skip (the first row) must say verdict=FAIL skip=1
# SMBUS_VIEW=PATH SMBUS_VIEW_SHA=SHA256 select the chip view (default: the P view of pin 4d5de8f5,
# docs/plans/w7-a3/P/protoemu_chip.v, the view of the G-C and G-D calibration runs).
# Prints 'CHECK ok|wrong NAME: ...' per check and 'SMBRUN SUMMARY ok=N wrong=M'; exit 1 if wrong > 0.
# Outputs: out/smbus (fetched: logs, verdicts, results, pin logs, pins.vcd.gz per run), big/smbus (builds, dumps).
set -euo pipefail
commit=$1; shift
ROOT=$(pwd)
JS=$ROOT/docs/plans/w11/judge-smbus
B=$JS/bench
GS=$ROOT/test/judges/gd_smbus
GC=$ROOT/docs/plans/w7-a2/gc
export PYTHONDONTWRITEBYTECODE=1 HOST_REPO=$ROOT
export PYTHONPATH=$B:$GS:$GC:$ROOT/tools/gd/tests/cal:$ROOT/test/vendor/cocotbext-i2c:$ROOT/probe/judges/i2c-defect:$ROOT/test/host${PYTHONPATH:+:$PYTHONPATH}
OUT=$ROOT/out/smbus BIG=$ROOT/big/smbus
rm -rf "$OUT" "$BIG"; mkdir -p "$OUT/logs" "$OUT/runs" "$BIG/runs" "$BIG/build"
PAR=${SMBUS_PAR:-1}
TS() { date -u '+%Y-%m-%dT%H:%M:%SZ'; }
ok=0; wrong=0
chk() { if [ "$1" = ok ]; then ok=$((ok + 1)); else wrong=$((wrong + 1)); fi; echo "CHECK $1 $2: $3"; }
echo "== W11-J SMBus+PEC, commit $commit, steps $*, start $(TS)"
echo "env: $(iverilog -V 2>&1 | head -1) | cocotb $(cocotb-config --version 2>&1) | $(python3 --version 2>&1) | $(nproc) CPUs | PAR=$PAR | $(sigrok-cli --version 2>&1 | head -1)"
PVIEW=${SMBUS_VIEW:-docs/plans/w7-a3/P/protoemu_chip.v}
PVIEW_SHA=${SMBUS_VIEW_SHA:-e3aa0895768c6cb6a98b54035f96beebafe03268dd778df6de9d5739b6c306bf}
s=$(sha256sum "$PVIEW" | cut -c1-64)
if [ "$s" = "$PVIEW_SHA" ]; then chk ok pview-sha "$PVIEW $s"; else chk wrong pview-sha "$PVIEW $s, expected $PVIEW_SHA"; fi
for f in "$B"/*.py "$B"/Makefile "$GS"/*.py "$GS"/cal/*.py "$GC"/gcrtl.py "$GC"/gcplan.py "$GC"/gcsum.py \
         test/host/tb_host.v test/host/adapter.py test/host/hostdrv.py test/host/padmon.py fw/host/hostif.py \
         tools/gd/tests/cal/calplan.py probe/judges/i2c-defect/table10_master.py; do
  echo "sha256 $(sha256sum "$f")"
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

fail_row() {   # KEY LINE WANT REASON: a verdict for a row that could not run
  local o=$OUT/runs/$1
  mkdir -p "$o"
  python3 -c "import json,sys; json.dump({'run':sys.argv[1],'proto':'smbus','row':sys.argv[2],'verdict':'FAIL','want':sys.argv[3],'as_wanted':False,'fails':['rc'],'judges':{'rc':['FAIL',[sys.argv[4]]]}},open(sys.argv[5],'w'),indent=1)" \
    "$1" "$2" "$3" "$4" "$o/verdict.json"
  echo "GC run=$1 proto=smbus verdict=FAIL as_wanted=NO reason=$4" > "$o/line.txt"
}

# row LINE: plan, simulation, judge of one row; output in $OUT/runs/KEY
row() {
  local line=$1 key plan want d o pf bnd t0 r=0 sw v s
  key=$(echo "$line" | awk '{print $1}')
  plan=$(echo "$line" | awk '{print $2}')
  want=$(echo "$line" | sed -n 's/.*--want \([^ ]*\).*/\1/p'); want=${want:-pass}
  d=$BIG/runs/$key o=$OUT/runs/$key
  rm -rf "$d" "$o"; mkdir -p "$d" "$o"
  case $plan in */*) pf=$ROOT/$plan;; *) pf=$ROOT/fw/smbus/plans/$plan.json;; esac
  if [ ! -f "$pf" ]; then fail_row "$key" "$line" "$want" "plan file ${pf#$ROOT/} missing"; return 0; fi
  cp "$pf" "$d/plan.json"
  bnd=$(python3 -c "
import sys; sys.path.insert(0, sys.argv[2])
import smbus_spec as sp
r = sp.parse_row(sys.argv[1])
n = sum(1 for t in r['txns'] if t['kind'] != 'idle'); idle = sum(t['ns'] for t in r['txns'] if t['kind'] == 'idle')
print(400000 + 80000 * n + idle // 25)" "$line" "$GS" 2>"$d/bound.err") || { fail_row "$key" "$line" "$want" "row: $(tail -1 "$d/bound.err")"; return 0; }
  t0=$(date +%s)
  ( cd "$B" && env SMBUS_ROW="$line" SMBUS_PLAN="$d/plan.json" SMBUS_OUT="$d" SMBUS_MAXCYC="$bnd" COCOTB_RESULTS_FILE="$d/results.xml" \
      timeout -k 30 $((bnd / 1000 + 900)) make -s REPO="$ROOT" PERIOD_NS=25 SIM_BUILD="$BIG/build/icarus-p25" \
      CHIP_V="$ROOT/$PVIEW" COCOTB_PLUSARGS="+maxcyc=$bnd +dumpvcd=$d/pins.vcd" ) < /dev/null > "$d/sim.log" 2>&1 || r=$?
  sw=$(( $(date +%s) - t0 ))
  s=$(grep -h '^SMBSIM' "$d/sim.log" | tail -1 || true)
  python3 "$GS/smbus_judge.py" --dir "$d" --row "$line" < /dev/null > "$d/judge.log" 2>&1 || true
  v=$(grep -h '^GC run=' "$d/judge.log" | tail -1 || true)
  echo "${v:-GC run=$key verdict=FAIL as_wanted=NO reason=no judge line: $(tail -2 "$d/judge.log" | tr '\n' ' ')} sim_rc=$r sim_wall_s=$sw" > "$o/line.txt"
  echo "  sim $key rc=$r wall_s=$sw ${s:-no SMBSIM line}" >> "$o/line.txt"
  [ -f "$d/verdict.json" ] || fail_row "$key" "$line" "$want" "no verdict.json (judge: $(tail -1 "$d/judge.log"))"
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
      r=0; python3 "$GS/tests/test_gd_smbus.py" > "$OUT/logs/offline.txt" 2>&1 || r=$?
      s=$(tail -1 "$OUT/logs/offline.txt")
      if [ $r = 0 ]; then chk ok offline "$s"; else chk wrong offline "rc=$r $s"; fi
      r=0; GD_SMBUS_IMPL=$GS/tests/stubs python3 "$GS/tests/test_gd_smbus.py" > "$OUT/logs/offline-stubs.txt" 2>&1 || r=$?
      s=$(tail -1 "$OUT/logs/offline-stubs.txt")
      case "$r $s" in "1 GD-SMBUS-OFFLINE SUMMARY pass=0 "*) chk ok offline-red "$s";; *) chk wrong offline-red "rc=$r $s";; esac
      ;;
    cal)
      echo "== cal ($(TS))"
      r=0; python3 "$GS/cal/run_cal.py" --out "$OUT/cal" > "$OUT/logs/cal.txt" 2>&1 || r=$?
      grep '^SMBCAL' "$OUT/logs/cal.txt" | cut -c1-400 || true
      s=$(grep '^SMBCAL SUMMARY' "$OUT/logs/cal.txt" | tail -1 || true)
      if [ $r = 0 ]; then chk ok cal "$s"; else chk wrong cal "rc=$r ${s:-no summary}"; fi
      ;;
    list:*)
      L=${st#list:}
      ALLLISTS+=("$L")
      [ $BUILT = yes ] || build || { echo "SMBRUN SUMMARY ok=$ok wrong=$wrong commit=$commit end $(TS)"; exit 1; }
      echo "== rows of $L ($(TS)), $PAR workers"
      while IFS= read -r line; do
        line=${line%%#*}
        [ -n "${line// /}" ] || continue
        while [ "$(jobs -rp | wc -l)" -ge "$PAR" ]; do wait -n || true; done
        row "$line" &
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
    refcheck:*)
      L=${st#refcheck:}
      echo "== refcheck $L ($(TS))"
      r=0; python3 - "$JS/$L" "$OUT/runs" > "$OUT/logs/refcheck.txt" 2>&1 <<'EOF' || r=$?
import json, os, sys
need = ("seq", "pec", "tim", "rc", "hyg")
n, bad = 0, []
for line in open(sys.argv[1]):
    t = line.split("#", 1)[0].split()
    if not t or "--ref-target" not in t or ("--ab" in t and t[t.index("--ab") + 1] == "B"):
        continue
    n += 1
    try:
        j = json.load(open(os.path.join(sys.argv[2], t[0], "verdict.json")))["judges"]
        red = [c for c in need if j.get(c, ["MISSING"])[0] != "PASS"]
    except (OSError, ValueError, KeyError) as e:
        red = [f"no verdict ({e.__class__.__name__})"]
    print(f"REFCHECK {t[0]} {'ok' if not red else 'red ' + ','.join(red)}")
    bad += [t[0]] if red else []
print(f"REFCHECK SUMMARY rows={n} red={len(bad)} {' '.join(bad)}".rstrip())
sys.exit(1 if bad or n == 0 else 0)
EOF
      cat "$OUT/logs/refcheck.txt"
      v=$(grep '^REFCHECK SUMMARY' "$OUT/logs/refcheck.txt" | tail -1 || true)
      if [ $r = 0 ]; then chk ok "refcheck-$L" "$v"; else chk wrong "refcheck-$L" "rc=$r ${v:-no summary}"; fi
      ;;
    abdiff:*)
      IFS=: read -r _ ka kb wa md <<< "$st"
      echo "== abdiff $ka $kb want $wa ${md:-chip} ($(TS))"
      r=0; python3 "$GS/abdiff.py" --a "$OUT/runs/$ka" --b "$OUT/runs/$kb" ${md:+--silent-chip} \
        > "$OUT/logs/abdiff-$ka-$kb.txt" 2>&1 || r=$?
      cat "$OUT/logs/abdiff-$ka-$kb.txt"
      v=$(sed -n 's/^ABDIFF mode=[a-z-]* verdict=\([a-z]*\).*/\1/p' "$OUT/logs/abdiff-$ka-$kb.txt" | tail -1)
      if [ "$v" = "$wa" ]; then chk ok "abdiff-$ka-$kb" "verdict=$v (rc=$r)"; else chk wrong "abdiff-$ka-$kb" "verdict=${v:-none} rc=$r, wanted $wa"; fi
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
echo "SMBRUN SUMMARY ok=$ok wrong=$wrong commit=$commit end $(TS)"
[ $wrong = 0 ]

#!/bin/bash
# W9-GD Q4 calibration of the G-D autonomy check on real RTL recordings (CALIBRATION FIXTURES, NOT PROTOCOLS).
# In-image runner (protoemu-judge:w3, through env/remote/bm-run.sh; see bm-cal.sh).
# usage: bash tools/gd/tests/cal/run-cal.sh COMMIT
# Steps (sequential): offline tests of calplan.py; one Icarus build; then per pair the A and B simulations
# (cal_prep.py -> cal_tests.py) and tools/gd/autonomy.py on the two pin logs with the pair's declaration:
#   i2c-fm, i2c-sm   I2C slave W-17.{Fm,Sm}.p25, B: master addresses own address ^ 1     want PASS
#   usb              USB device U-03_p25_r+0.0, B: last CRC16 bit of DATA0 flipped         want PASS
#   player-slow      player.s, a tick every 200 cycles (2 levels per Sm bit)                want FAIL with A2
#   player-fast      player.s, a tick every 20 cycles (2 levels per bit at 1 Mbit/s)        want FAIL with A6
#   relay            relay.s, a tick every 200 cycles, the host decides the acknowledge     want FAIL with A4
# (player and relay A/B need the probe run of their firmware and tick, and the i2c-sm A run as the reference.)
# Prints 'CAL pair=... want=... got=... fails=... as_wanted=yes|NO' per pair and 'CALRUN SUMMARY ok=N wrong=M';
# exit 1 if wrong > 0. Outputs: out/cal (fetched: logs, plans, results, pin logs, autonomy outputs), big/cal (build).
set -euo pipefail
commit=$1
ROOT=$(pwd)
CAL=$ROOT/tools/gd/tests/cal
GC=$ROOT/docs/plans/w7-a2/gc
UG=$ROOT/docs/plans/w9/u/usbgc
export PYTHONDONTWRITEBYTECODE=1 HOST_REPO=$ROOT
export PYTHONPATH=$CAL:$UG:$GC:$ROOT/test/vendor/cocotbext-i2c:$ROOT/probe/judges/i2c-defect:$ROOT/test/host${PYTHONPATH:+:$PYTHONPATH}
OUT=$ROOT/out/cal BIG=$ROOT/big/cal
rm -rf "$OUT" "$BIG"; mkdir -p "$OUT/logs" "$OUT/runs" "$OUT/verdicts" "$BIG/build"
TS() { date -u '+%Y-%m-%dT%H:%M:%SZ'; }
ok=0; wrong=0
chk() { if [ "$1" = ok ]; then ok=$((ok + 1)); else wrong=$((wrong + 1)); fi; echo "CHECK $1 $2: $3"; }
echo "== W9-GD calibration runs, commit $commit, start $(TS)"
echo "env: $(iverilog -V 2>&1 | head -1) | cocotb $(cocotb-config --version 2>&1) | $(python3 --version 2>&1) | $(nproc) CPUs"
PVIEW=docs/plans/w7-a3/P/protoemu_chip.v
PVIEW_SHA=e3aa0895768c6cb6a98b54035f96beebafe03268dd778df6de9d5739b6c306bf
PIN_SHA=6853e64e6d43a7af9088a9bb7543fa224fdadc7c8b9cd171074c0d433d7b3180
s=$(sha256sum "$PVIEW" | cut -c1-64)
if [ "$s" = "$PVIEW_SHA" ]; then chk ok pview-sha "$PVIEW $s"; else chk wrong pview-sha "$PVIEW $s, expected $PVIEW_SHA"; fi
s=$(sha256sum tt/src/protoemu_chip.v | cut -c1-64)
if [ "$s" = "$PIN_SHA" ]; then chk ok chip-sha "tt/src/protoemu_chip.v $s (pin 4d5de8f5)"; else chk wrong chip-sha "tt/src/protoemu_chip.v $s, expected $PIN_SHA"; fi
for f in "$CAL"/*.py "$CAL"/*.s "$CAL"/Makefile "$CAL"/decl/*.json tools/gd/autonomy.py test/host/tb_host.v "$GC"/gci2c.py \
         "$GC"/gcrtl.py "$GC"/gc_prep.py "$UG"/usb_prep.py "$UG"/usbplan.py fw/i2c/i2c_slave.s fw/usb/usb_device.s; do
  echo "sha256 $(sha256sum "$f")"
done
echo "== offline ($(TS))"
if python3 "$CAL/test_calplan.py" > "$OUT/logs/test_calplan.txt" 2>&1; then
  chk ok calplan-offline "$(tail -1 "$OUT/logs/test_calplan.txt")"
else
  chk wrong calplan-offline "$(tail -3 "$OUT/logs/test_calplan.txt" | tr '\n' ' ')"
fi
r=0; dune build tools/asm/pasm.exe > "$OUT/logs/dune.txt" 2>&1 || r=$?
echo "dune exit=$r"; [ $r = 0 ] || { chk wrong pasm "dune rc=$r"; echo "CALRUN SUMMARY ok=$ok wrong=$wrong"; exit 1; }
SB=$BIG/build/icarus-p25
t0=$(date +%s); r=0
( cd "$CAL" && timeout -k 30 1800 make -s REPO="$ROOT" PERIOD_NS=25 SIM_BUILD="$SB" CHIP_V="$ROOT/$PVIEW" "$SB/sim.vvp" ) \
  < /dev/null > "$OUT/logs/build.txt" 2>&1 || r=$?
echo "  build rc=$r wall_s=$(( $(date +%s) - t0 ))"
c=$(grep -o '"[^"]*protoemu_chip\.v";' "$SB/sim.vvp" 2>/dev/null | sort -u | tr '\n' ' ' || true)
if [ $r = 0 ] && [ "$c" = "\"$ROOT/$PVIEW\"; " ]; then chk ok sim-view "compiled from $PVIEW only"
else chk wrong sim-view "rc=$r compiled from ${c:-nothing}"; echo "CALRUN SUMMARY ok=$ok wrong=$wrong"; exit 1; fi

# run NAME PREP-ARGS...: cal_prep into out/cal/runs/NAME, then one simulation
run() {
  local name=$1; shift
  local d=$OUT/runs/$name t0 r=0
  mkdir -p "$d"
  python3 "$CAL/cal_prep.py" "$@" --out "$d" < /dev/null > "$d/prep.log" 2>&1 || r=$?
  echo "  prep $name rc=$r $(grep -h '^CALPREP' "$d/prep.log" | tail -1)"
  [ $r = 0 ] || return 1
  local bnd; bnd=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['bound'] + 300000)" "$d/plan.json")
  t0=$(date +%s); r=0
  ( cd "$CAL" && env CAL_PLAN="$d/plan.json" CAL_OUT="$d" COCOTB_RESULTS_FILE="$d/results.xml" timeout -k 30 \
      $((bnd / 1500 + 900)) make -s REPO="$ROOT" PERIOD_NS=25 SIM_BUILD="$SB" CHIP_V="$ROOT/$PVIEW" \
      COCOTB_PLUSARGS="+maxcyc=$bnd" ) < /dev/null > "$d/sim.log" 2>&1 || r=$?
  echo "  sim $name rc=$r wall_s=$(( $(date +%s) - t0 )) $(grep -h '^CALSIM' "$d/sim.log" | tail -1)"
  grep -q '^CALSIM .*complete=True' "$d/sim.log" && [ -s "$d/pins.txt" ]
}

# pair NAME WANT: autonomy.py on runs NAME-A and NAME-B with decl/NAME.json; WANT = PASS or FAIL:A<n>[,A<m>]
pair() {
  local name=$1 want=$2 v=$OUT/verdicts/$1.txt r=0
  python3 tools/gd/autonomy.py --decl "$CAL/decl/$name.json" --a "$OUT/runs/$name-A/pins.txt" \
    --b "$OUT/runs/$name-B/pins.txt" --format pinlog > "$v" 2>&1 || r=$?
  local got fails aw=NO
  got=$(grep -h '^VERDICT' "$v" | tail -1 || true)
  fails=$(grep -ho '^FAIL A[0-9]' "$v" | sed 's/FAIL //' | sort -u | tr '\n' ',' | sed 's/,$//' || true)
  case $want in
    PASS) [ "$got" = "VERDICT: PASS" ] && [ $r = 0 ] && aw=yes ;;
    FAIL:*) if [ "$got" = "VERDICT: FAIL" ] && [ $r = 1 ]; then
              aw=yes; for x in $(echo "${want#FAIL:}" | tr ',' ' '); do case ",$fails," in *",$x,"*) ;; *) aw=NO;; esac; done
            fi ;;
  esac
  local l; l=$(grep -h '^L = ' "$v" | head -1 || true)
  echo "CAL pair=$name want=$want got=${got:-none (rc=$r)} fails=${fails:-none} ${l:+$l }as_wanted=$aw"
  if [ $aw = yes ]; then chk ok "pair-$name" "$want"; else chk wrong "pair-$name" "want $want, got ${got:-rc=$r} fails ${fails:-none}"; fi
}

echo "== I2C slave and USB device pairs ($(TS))"
for m in fm sm; do
  case $m in fm) M=Fm ;; sm) M=Sm ;; esac
  run "i2c-$m-A" i2c --case "W-17.$M.p25" --variant A && run "i2c-$m-B" i2c --case "W-17.$M.p25" --variant B \
    && pair "i2c-$m" PASS || chk wrong "runs-i2c-$m" "a run of the pair failed"
done
{ run usb-A usb --variant A && run usb-B usb --variant B && pair usb PASS; } || chk wrong runs-usb "a run of the pair failed"
echo "== probes ($(TS))"
run probe-player-200 fw --fw player --tick 200 --variant probe || chk wrong probe-player-200 "failed"
run probe-player-20 fw --fw player --tick 20 --variant probe || chk wrong probe-player-20 "failed"
run probe-relay-200 fw --fw relay --tick 200 --variant probe || chk wrong probe-relay-200 "failed"
REF=$OUT/runs/i2c-sm-A
echo "== player and relay pairs ($(TS))"
for v in A B; do run "player-slow-$v" fw --fw player --tick 200 --variant $v --ref "$REF" --probe "$OUT/runs/probe-player-200" || true; done
pair player-slow FAIL:A2
for v in A B; do run "player-fast-$v" fw --fw player --tick 20 --variant $v --mode stream --ref "$REF" --probe "$OUT/runs/probe-player-20" || true; done
pair player-fast FAIL:A6
for v in A B; do run "relay-$v" fw --fw relay --tick 200 --variant $v --ref "$REF" --probe "$OUT/runs/probe-relay-200" || true; done
pair relay FAIL:A4
for d in "$OUT"/runs/*; do rm -rf "$d/build" "$d/fwsrc" "$d/sim_build"; [ -f "$d/sim.log" ] && tail -60 "$d/sim.log" > "$d/sim-tail.log" && rm -f "$d/sim.log"; done
echo "CALRUN SUMMARY ok=$ok wrong=$wrong end $(TS)"
[ "$wrong" = 0 ]

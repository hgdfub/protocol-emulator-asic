#!/bin/bash
# W11-DITTO B7 stage 1, in-container job (image protoemu-judge:w3, through docs/plans/w11/ditto/b7/b7-bm.sh): the
# passive recordings of the pre-registered defect session and of its control on the RTL, and their replay.
#   B7RUN=NAME bash docs/plans/w11/ditto/b7/b7-incont.sh COMMIT STEP...
# Steps (stage 1; NO SHADOW RUN IS MADE HERE, on any of the three: RTL simulation, Cyclesim, reference model):
#   id      the design ID written into the staged hw/ (the replay tool's ID must be the registry's)
#   tools   pasm, modelrun_cli, ditto_cli, ditto_rtl_cli
#   tests   test_b7rec.py in the image
#   stim    b7stim.py: the defect stimulus (cocotbext-i2c in Icarus) and the control stimulus (the program in DRIVE on
#           the reference model), as the model receipt made them
#   rec     per stimulus: a probe pass (how long the recorder set-up takes), the spec with the idle that puts
#           stimulus time 0 in bench cycle BASE, its registry line appended to the STAGED test/rec/spec-registry.txt
#           (not committed; these are not set records), the RTL simulation on the frozen record bench (tb_host of
#           test/rec/tb_rec.v, rec_driver.py, the P view of the chip), verdict.py, refpads.py
#   r1      ditto_rtl_cli replay of both tapes (R1: checkpoints and every pad of every cycle)
#   check   b7rec.py check: the tapes hold the stimuli at the stated cycles, the chip was passive
# Lines 'B7CHECK ok|wrong <name>: ...', 'B7COST <step> wall_s=N', last 'B7RUN SUMMARY ok=N wrong=M'; exit 0 iff wrong=0.
# Outputs: out/b7 (fetched): stim/, specs/, records/, logs/; big/b7 stays on the build machine.
set -u
commit=$1; shift
STEPS=" $* "
export PYTHONDONTWRITEBYTECODE=1 DUNE_CACHE=disabled
ROOT=$(pwd)
O=$ROOT/out/b7; BIG=$ROOT/big/b7; REC=$O/records
B7=docs/plans/w11/ditto/b7
REG=docs/plans/w7-a3/registry.txt
CHIP=docs/plans/w7-a3/P/protoemu_chip.v
WRAP=tt/src/tt_um_hgdfub_protoemu.v
BASE=20000
PVIEW_SHA=e3aa0895768c6cb6a98b54035f96beebafe03268dd778df6de9d5739b6c306bf
XR=_build/default/tools/ditto/rtl/ditto_rtl_cli.exe
DITTO=$ROOT/_build/default/tools/ditto/ditto_cli.exe
WANT_ID=$(grep -v '^#' "$REG" | awk 'NF {print $1; exit}')
rm -rf "$O" "$BIG"; mkdir -p "$O/logs" "$O/stim" "$O/specs" "$REC" "$BIG/run"
ok=0 wrong=0
chk() { if [ "$1" = ok ]; then ok=$((ok + 1)); else wrong=$((wrong + 1)); fi; echo "B7CHECK $1 $2: $3"; }
has() { case "$STEPS" in *" $1 "*) return 0;; esac; return 1; }
TS() { date -u '+%Y-%m-%dT%H:%M:%SZ'; }
cost() { echo "B7COST $1 wall_s=$(( $(date +%s) - $2 ))"; }
F='Cache directories|disabling|^cache$|Hint: Make sure|can be created'
echo "=== B7RUN start $(TS) commit $commit run ${B7RUN:-} steps$STEPS; $(nproc) CPUs; $(iverilog -V 2>&1 | head -1); cocotb $(cocotb-config --version 2>&1); $(python3 --version 2>&1)"
grep -E '^(MemTotal|MemAvailable)' /proc/meminfo
for f in "$CHIP" "$WRAP" "$REG" test/rec/spec-registry.txt test/rec/tb_rec.v test/rec/rec_driver.py test/rec/verdict.py \
  fw/i2c/i2c_master.s test/predefect/run_predefect.py test/predefect/predefect_cocotb.py; do echo "sha256 $(sha256sum "$f")"; done
TOOLS=$(python3 -c "import json,subprocess as s; print(json.dumps({'iverilog': s.run(['iverilog','-V'],capture_output=True,text=True).stdout.splitlines()[0], 'cocotb': s.run(['cocotb-config','--version'],capture_output=True,text=True).stdout.strip(), 'image': 'protoemu-judge:w3'}))")

if has id; then
  echo "=== B7RUN STEP id $(TS)"
  python3 tools/design-id/set_design_id.py hw > "$O/logs/P.id" 2>&1; r=$?
  idl=$(cat "$O/logs/P.id")
  case "$idl" in "DESIGN-ID $WANT_ID "*) [ $r = 0 ] && chk ok design-id "$idl; registry $WANT_ID" || chk wrong design-id "rc=$r $idl";;
    *) chk wrong design-id "set_design_id.py said: ${idl:-nothing}; registry $WANT_ID";; esac
  # the P view: the chip's Verilog with the design ID in place of the placeholder; the file of every record of set v4
  # (provenance.json chip_v.sha256 of docs/plans/w7-a3/set4/*), written for the registry's ID (P.id)
  s=$(sha256sum "$CHIP" | cut -c1-64)
  [ "$s" = "$PVIEW_SHA" ] && [ "$(cat "$(dirname "$CHIP")/P.id")" = "DESIGN-ID $WANT_ID ROOT=hw ID_FILE=rtl/design_id.ml written" ] \
    && chk ok chip-view "$CHIP sha256 $s, the chip view of the set v4 records; P.id $WANT_ID" \
    || chk wrong chip-view "$CHIP sha256 $s (wanted $PVIEW_SHA); P.id: $(cat "$(dirname "$CHIP")/P.id" 2>&1)"
fi

if has tools; then
  echo "=== B7RUN STEP tools $(TS)"
  t0=$(date +%s)
  dune build tools/asm/pasm.exe tools/modelrun/modelrun_cli.exe tools/ditto/ditto_cli.exe tools/ditto/rtl/ditto_rtl_cli.exe > "$O/logs/dune.txt" 2>&1; r=$?
  cost tools $t0
  grep -v -E "$F" "$O/logs/dune.txt" | tail -n 20
  [ $r = 0 ] && chk ok dune-build "pasm, modelrun_cli, ditto_cli, ditto_rtl_cli" || chk wrong dune-build "rc=$r"
  s=$("$XR" id 2>&1)
  [ "$s" = "DITTO-RTL design-id $WANT_ID stub=false" ] && chk ok rtl-id "$s" || chk wrong rtl-id "${s:-no output}"
fi

if has tests; then
  echo "=== B7RUN STEP tests $(TS)"
  python3 -I "$B7/test_b7rec.py" > "$O/logs/test_b7rec.txt" 2>&1; r=$?
  s=$(tail -n 1 "$O/logs/test_b7rec.txt")
  case "$s" in "B7RECTEST SUMMARY tests="*" fail=0") [ $r = 0 ] && chk ok test_b7rec "$s" || chk wrong test_b7rec "rc=$r $s";; *) chk wrong test_b7rec "rc=$r $s";; esac
fi

if has stim; then
  echo "=== B7RUN STEP stim $(TS)"
  t0=$(date +%s)
  python3 -B "$B7/b7stim.py" --master-fw fw/i2c/i2c_master.s --out "$BIG/stim" > "$O/logs/stim.txt" 2>&1; r=$?
  cost stim $t0
  grep '^B7STIM' "$O/logs/stim.txt" | cut -c1-600
  if [ $r = 0 ] && [ -s "$BIG/stim/defect.json" ] && [ -s "$BIG/stim/control.json" ]; then
    cp "$BIG/stim/defect.json" "$BIG/stim/control.json" "$O/stim/"
    chk ok stim "defect.json sha256 $(sha256sum "$O/stim/defect.json" | cut -c1-16), control.json sha256 $(sha256sum "$O/stim/control.json" | cut -c1-16)"
  else chk wrong stim "rc=$r $(tail -n 5 "$O/logs/stim.txt" | tr '\n' ' ' | cut -c1-600)"; fi
fi

# sim SPEC RUNDIR: the RTL simulation of one spec on a pristine copy of the record bench
sim() {
  local sp=$1 d=$2 mc
  rm -rf "$d"; mkdir -p "$d"
  mc=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['max_cycles'])" "$sp")
  ( cd "$BIG/bench" && REC_SPEC=$sp REC_OUT=$d COCOTB_RESULTS_FILE=$d/results.xml \
    make -s REPO="$ROOT" CHIP_V="$ROOT/$CHIP" PERIOD_NS=25 SIM_BUILD="$BIG/build-p25" \
    COCOTB_PLUSARGS="+pins=$d/pins.txt +probe=$d/probe.txt +maxcyc=$mc" ) > "$d/sim.log" 2>&1
}

if has rec; then
  echo "=== B7RUN STEP rec $(TS)"
  cp -r test/rec "$BIG/bench"                    # the pristine bench, copied before the staged registry grows
  for kind in defect control; do
    t=b7-$kind-passive
    st=$O/stim/$kind.json
    [ -s "$st" ] || { chk wrong "rec-$t" "no stimulus $st"; continue; }
    # probe pass: the same steps with idle 0 (not registered, not judged), to read where the set-up ends
    if python3 -I "$B7/b7rec.py" spec "$st" --name "$t" --idle 0 --out "$BIG/probe-$t.json" > "$O/logs/spec-probe-$t.txt" 2>&1; then
      t0=$(date +%s); sim "$BIG/probe-$t.json" "$BIG/run/probe-$t"; cost "probe-$t" $t0
    fi
    idle=$(python3 -I "$B7/b7rec.py" idle "$BIG/run/probe-$t/result.json" --base $BASE --probe-idle 0 2>&1 | tail -n 1)
    case "$idle" in "B7REC IDLE "*) idle=${idle#B7REC IDLE };; *) chk wrong "rec-$t" "probe pass: ${idle:-nothing} $(grep -h -o -E 'RECDRIVER FAIL.*|Error.*' "$BIG/run/probe-$t/sim.log" 2>/dev/null | head -2 | cut -c1-300 | tr '\n' ' ')"; continue;; esac
    sp=$O/specs/$t.json
    python3 -I "$B7/b7rec.py" spec "$st" --name "$t" --idle "$idle" --out "$sp" > "$O/logs/spec-$t.txt" 2>&1 || { chk wrong "rec-$t" "$(tail -n 1 "$O/logs/spec-$t.txt")"; continue; }
    cat "$O/logs/spec-$t.txt"
    grep -q "^$t " test/rec/spec-registry.txt || cat "$sp.reg" >> test/rec/spec-registry.txt
    cat "$sp.reg" >> "$O/specs/registry-lines.txt"
    d=$BIG/run/$t
    t0=$(date +%s); sim "$sp" "$d"; cost "sim-$t" $t0
    cp "$d/sim.log" "$O/logs/sim-$t.log"
    python3 test/rec/verdict.py --spec "$sp" --run "$d" --chip "$CHIP" --wrap "$WRAP" --bench test/rec \
      --commit "$commit" --tag "$t" --tools "$TOOLS" --ditto "$DITTO" --records "$REC" > "$O/logs/verdict-$t.txt" 2>&1
    grep -E '^(RECVERDICT|RECXMODEL)' "$O/logs/verdict-$t.txt" | cut -c1-700
    if grep -q '^RECVERDICT PASS' "$O/logs/verdict-$t.txt" && [ -d "$REC/$t" ]; then
      python3 tools/ditto/rtl/refpads.py "$d" "$REC/$t/refpads.txt.gz" > "$O/logs/refpads-$t.txt" 2>&1
    fi
    v=$(grep '^RECVERDICT' "$O/logs/verdict-$t.txt" | head -1)
    if [ "${v#RECVERDICT PASS}" != "$v" ] && [ -f "$REC/$t/refpads.txt.gz" ]; then chk ok "rec-$t" "idle $idle; ${v:0:300}"
    else chk wrong "rec-$t" "${v:0:700}$(grep -h -o -E 'RECDRIVER FAIL.*|Error.*' "$O/logs/sim-$t.log" 2>/dev/null | head -2 | cut -c1-300 | tr '\n' ' ')$(tail -n 3 "$O/logs/verdict-$t.txt" | tr '\n' ' ' | cut -c1-400)"; fi
    echo "B7SIZE $t $(cd "$REC/$t" 2>/dev/null && for f in *; do printf '%s=%s ' "$f" "$(stat -c %s "$f")"; done)"
  done
  echo "staged spec registry after the two lines: sha256 $(sha256sum test/rec/spec-registry.txt | cut -c1-64)"
fi

if has r1; then
  echo "=== B7RUN STEP r1 $(TS)"
  for kind in defect control; do
    t=b7-$kind-passive
    [ -f "$REC/$t/tape.words" ] || { chk wrong "r1-$t" "no record"; continue; }
    zcat "$REC/$t/refpads.txt.gz" > "$BIG/refpads-$t.txt"
    t0=$(date +%s)
    timeout 1200 "$XR" replay "$REC/$t/tape.words" --registry "$REG" --ref "$BIG/refpads-$t.txt" --cfg0 0x010D --period 25 > "$O/logs/r1-$t.txt" 2>&1; r=$?
    cost "r1-$t" $t0
    line=$(grep '^R1REPLAY RESULT' "$O/logs/r1-$t.txt" | tail -1)
    case "$line" in "R1REPLAY RESULT PASS "*"padmismatch=0"*) [ $r = 0 ] && chk ok "r1-$t" "$line" || chk wrong "r1-$t" "rc=$r $line";;
      *) chk wrong "r1-$t" "rc=$r ${line:-no result line: $(tail -c 300 "$O/logs/r1-$t.txt" | tr '\n' ' ')}";; esac
  done
fi

if has check; then
  echo "=== B7RUN STEP check $(TS)"
  for kind in defect control; do
    t=b7-$kind-passive
    python3 -I "$B7/b7rec.py" check "$REC/$t" "$O/stim/$kind.json" --base $BASE --r1 "$O/logs/r1-$t.txt" > "$O/logs/check-$t.txt" 2>&1; r=$?
    cat "$O/logs/check-$t.txt" | cut -c1-500
    s=$(tail -n 1 "$O/logs/check-$t.txt")
    case "$s" in "B7REC SUMMARY "*" verdict=PASS") [ $r = 0 ] && chk ok "check-$t" "$s" || chk wrong "check-$t" "rc=$r $s";; *) chk wrong "check-$t" "rc=$r ${s:0:300}";; esac
  done
fi

echo "B7RUN SUMMARY ok=$ok wrong=$wrong steps=$(echo $STEPS | tr ' ' ',') commit=$commit end=$(TS)"
[ "$wrong" = 0 ]

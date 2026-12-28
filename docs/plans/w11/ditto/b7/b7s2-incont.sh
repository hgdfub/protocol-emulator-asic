#!/bin/bash
# W11-DITTO B7 stage 2, in-container job (image protoemu-judge:w3, through docs/plans/w11/ditto/b7/b7s2-bm.sh): the
# shadow runs on the two recorded sessions (defect, control), three ways each, compared with EXPECT.txt.
#   B7RUN=NAME bash docs/plans/w11/ditto/b7/b7s2-incont.sh COMMIT STEP...
# Steps (in this order; the launcher has checked that the expectation commit is an ancestor of COMMIT):
#   id       the design ID written into the staged hw/
#   tools    pasm, modelrun_cli, ditto_cli, ditto_rtl_cli, ditto_dx_cli
#   tests    test_b7rec.py, test_b7session.py, test_b7cmp.py, test_b7obs.py in the image
#   build    b7build.py: the SHADOW build (fw/i2c/i2c_master.s plus the one INIT line), the diff printed; and the
#            check 'image' (after B9, A2, 2026-12-23): the built image is the image of the recorded receipt
#            (receipt_image=equal). Another image, or none to compare with, is 'B7CHECK wrong image' and the run is
#            red: the numbers of the page belong to one program image. Only with B7_OTHER_IMAGE=yes in the
#            environment (run-b7.sh --other-image) is such a run made all the same: then the line is
#            'B7IMAGE other: ...', not counted, and the summary line ends ' image=other'
#   session  b7session.py make and cond, per session: frames, operations script, model script; the conditions of
#            the expectation's derivation checked on the script before any run
#   dry      no shadow: the replay tool and the reference model on the passive recordings as they are (latch empty)
#   offline  SHADOW, way 1: the passive tape replayed on the Cyclesim of the RTL with the session's operations
#            (tools/ditto/dx whatif --ops-script); b7obs.py; b7cmp.py against EXPECT.txt
#   model    SHADOW, way 2: the reference model on the X2 script of the passive record plus the same operations
#   chip     SHADOW, way 3: the same session in the RTL simulation (frozen record bench, record driver, P view of
#            the chip), recorded; verdict.py, refpads.py, R1 replay of the new tape; b7rec.py check --ops (same bus
#            cycles, same operations, no pad driven); the new tape against the tape the offline replay predicts
#   red      the comparison is red when it must be: one expected field changed; the control's run given as the
#            defect's (each way)
#   table    expected against observed, six runs
#   reader   the command a reader runs (run-b7.sh, which calls this script without tests and reader), from a copy
#            of the staged tree taken before any step touched it (hw/ with the placeholder design ID)
# Lines 'B7CHECK ok|wrong <name>: ...', 'B7COST <step> wall_s=N', 'B7CMP ...' (the comparison lines of every run),
# last 'B7S2 SUMMARY ok=N wrong=M ...' (with ' wrong_checks=NAME,NAME' at its end when M > 0, the checks that are
# wrong by name); exit 0 iff wrong=0. A B7CMP DIFFERENT line is a finding and is left as it is:
# nothing here retries with other windows or another configuration.
# Outputs: out/b7s2 (fetched): shadow/ (the build), session/, offline/, model/, records/, obs/, cmp/, rows/, logs/,
# table.md; big/b7s2 stays on the build machine.
set -u
commit=$1; shift
STEPS=" $* "
export PYTHONDONTWRITEBYTECODE=1 DUNE_CACHE=disabled
ROOT=$(pwd)
O=$ROOT/out/b7s2; BIG=$ROOT/big/b7s2; REC=$O/records
B7=docs/plans/w11/ditto/b7
REG=docs/plans/w7-a3/registry.txt
CHIP=docs/plans/w7-a3/P/protoemu_chip.v
WRAP=$(ls tt/src/tt_um_*_protoemu.v | head -1)
RECEIPT=docs/plans/w4-ev9/raw/w4ev9-g-20261123072214/res/w3p/fetched/out/w3p/w3p/build/i2c_master_shadow
BASE=20000
START_MAX=21068      # EXPECT-derivation.md section 4: INIT must hold before the peer's START of the defect tape
PVIEW_SHA=e3aa0895768c6cb6a98b54035f96beebafe03268dd778df6de9d5739b6c306bf
X=_build/default/tools/ditto/dx/ditto_dx_cli.exe
XR=_build/default/tools/ditto/rtl/ditto_rtl_cli.exe
MR=_build/default/tools/modelrun/modelrun_cli.exe
DITTO=$ROOT/_build/default/tools/ditto/ditto_cli.exe
WANT_ID=$(grep -v '^#' "$REG" | awk 'NF {print $1; exit}')
rm -rf "$O" "$BIG"; mkdir -p "$O"/{logs,session,offline,model,obs,cmp,rows,specs,red} "$REC" "$BIG/run"
case "$STEPS" in *" reader "*) mkdir -p "$BIG/pristine" && tar -cf - --exclude=./out --exclude=./big --exclude=./_build . | tar -xf - -C "$BIG/pristine";; esac
ok=0 wrong=0 WRONG_NAMES= OTHER_IMAGE=
chk() { if [ "$1" = ok ]; then ok=$((ok + 1)); else wrong=$((wrong + 1)); WRONG_NAMES="${WRONG_NAMES:+$WRONG_NAMES,}$2"; fi; echo "B7CHECK $1 $2: $3"; }
has() { case "$STEPS" in *" $1 "*) return 0;; esac; return 1; }
TS() { date -u '+%Y-%m-%dT%H:%M:%SZ'; }
cost() { echo "B7COST $1 wall_s=$(( $(date +%s) - $2 ))"; }
F='Cache directories|disabling|^cache$|Hint: Make sure|can be created|^Entering directory|^Leaving directory'
HEX=$O/shadow/build/i2c_master_shadow/i2c_master_shadow.hex
LST=$O/shadow/build/i2c_master_shadow/i2c_master_shadow.lst
# the frozen record bench's verdict.py takes the commit as 40 hex digits; say so here, not in the middle of the chip step
case "$commit" in *[!0-9a-f]*|"") chk wrong commit-arg "the first argument must be a commit id of 40 hex digits, got '$commit'";; esac
[ ${#commit} = 40 ] || chk wrong commit-arg "the first argument must be a commit id of 40 hex digits, got '$commit'"
echo "=== B7S2 start $(TS) commit $commit run ${B7RUN:-} steps$STEPS; $(nproc) CPUs; $(iverilog -V 2>&1 | head -1); cocotb $(cocotb-config --version 2>&1); $(python3 --version 2>&1)"
grep -E '^(MemTotal|MemAvailable)' /proc/meminfo
for f in "$B7/EXPECT.txt" "$B7/rec/b7-defect-passive/tape.words" "$B7/rec/b7-control-passive/tape.words" "$B7/rec/stim/defect.json" \
  "$B7/rec/stim/control.json" "$CHIP" "$REG" test/rec/tb_rec.v test/rec/rec_driver.py test/rec/verdict.py fw/i2c/i2c_master.s \
  test/predefect/run_predefect.py test/predefect/predefect.py; do echo "sha256 $(sha256sum "$f")"; done
echo "sha256 $(sha256sum "$WRAP" | cut -c1-64)  the Tiny Tapeout wrapper of tt/src"
TOOLS=$(python3 -c "import json,subprocess as s; print(json.dumps({'iverilog': s.run(['iverilog','-V'],capture_output=True,text=True).stdout.splitlines()[0], 'cocotb': s.run(['cocotb-config','--version'],capture_output=True,text=True).stdout.strip(), 'image': 'protoemu-judge:w3'}))")

if has id; then
  echo "=== B7S2 STEP id $(TS)"
  python3 tools/design-id/set_design_id.py hw > "$O/logs/P.id" 2>&1; r=$?
  idl=$(cat "$O/logs/P.id")
  case "$idl" in "DESIGN-ID $WANT_ID "*) [ $r = 0 ] && chk ok design-id "$idl; registry $WANT_ID" || chk wrong design-id "rc=$r $idl";;
    *) chk wrong design-id "set_design_id.py said: ${idl:-nothing}; registry $WANT_ID";; esac
  s=$(sha256sum "$CHIP" | cut -c1-64)
  [ "$s" = "$PVIEW_SHA" ] && [ "$(cat "$(dirname "$CHIP")/P.id")" = "DESIGN-ID $WANT_ID ROOT=hw ID_FILE=rtl/design_id.ml written" ] \
    && chk ok chip-view "$CHIP sha256 $s, the chip view of the stage-1 recordings; P.id $WANT_ID" \
    || chk wrong chip-view "$CHIP sha256 $s (wanted $PVIEW_SHA); P.id: $(cat "$(dirname "$CHIP")/P.id" 2>&1)"
fi

if has tools; then
  echo "=== B7S2 STEP tools $(TS)"
  t0=$(date +%s)
  # --root .: a copy nested in another dune project (the reader's scratch copy in this job) must build into its own _build
  dune build --root . tools/asm/pasm.exe tools/modelrun/modelrun_cli.exe tools/ditto/ditto_cli.exe tools/ditto/rtl/ditto_rtl_cli.exe \
    tools/ditto/dx/ditto_dx_cli.exe > "$O/logs/dune.txt" 2>&1; r=$?
  cost tools $t0
  grep -v -E "$F" "$O/logs/dune.txt" | tail -n 20
  [ $r = 0 ] && chk ok dune-build "pasm, modelrun_cli, ditto_cli, ditto_rtl_cli, ditto_dx_cli" || chk wrong dune-build "rc=$r"
  s=$("$XR" id 2>&1)
  [ "$s" = "DITTO-RTL design-id $WANT_ID stub=false" ] && chk ok rtl-id "$s" || chk wrong rtl-id "${s:-no output}"
  s=$("$X" id 2>&1)
  [ "$s" = "DITTO-DX design-id $WANT_ID stub=false" ] && chk ok dx-id "$s" || chk wrong dx-id "${s:-no output}"
fi

if has tests; then
  echo "=== B7S2 STEP tests $(TS)"
  for t in test_b7rec:B7RECTEST test_b7session:B7SESSIONTEST test_b7cmp:B7CMPTEST test_b7obs:B7OBSTEST; do
    f=${t%%:*}; tag=${t##*:}
    python3 -I "$B7/$f.py" > "$O/logs/$f.txt" 2>&1; r=$?
    s=$(tail -n 1 "$O/logs/$f.txt")
    case "$s" in "$tag SUMMARY tests="*" fail=0") [ $r = 0 ] && chk ok "$f" "$s" || chk wrong "$f" "rc=$r $s";; *) chk wrong "$f" "rc=$r ${s:0:300}";; esac
  done
fi

WRAPV=
if has build; then
  echo "=== B7S2 STEP build $(TS)"
  python3 -B "$B7/b7build.py" --master-fw fw/i2c/i2c_master.s --out "$O/shadow" --receipt-hex "$RECEIPT/i2c_master_shadow.hex" > "$O/logs/build.txt" 2>&1; r=$?
  grep '^B7BUILD' "$O/logs/build.txt" | cut -c1-400
  s=$(grep '^B7BUILD words=' "$O/logs/build.txt" | tail -1)
  WRAPV=$(echo "$s" | sed -n 's/.* wrap=\(0x[0-9A-F]*,0x[0-9A-F]*\) .*/\1/p')
  [ $r = 0 ] && [ -n "$WRAPV" ] && [ -s "$HEX" ] && [ -s "$LST" ] && chk ok build "${s:0:330}" || chk wrong build "rc=$r ${s:-$(tail -n 4 "$O/logs/build.txt" | tr '\n' ' ' | cut -c1-500)}"
  # the numbers of the page belong to one program image: another image, or none to compare with, is red
  img=$(echo "$s" | sed -n 's/.* receipt_image=\([a-z-]*\) .*/\1/p'); sha=$(echo "$s" | sed -n 's/.* hex_sha256=\([0-9a-f]*\) .*/\1/p')
  if [ "$img" = equal ]; then chk ok image "the program image is the recorded one (receipt_image=equal hex_sha256=$sha)"
  elif [ "${B7_OTHER_IMAGE:-}" = yes ]; then
    OTHER_IMAGE=yes
    echo "B7IMAGE other: receipt_image=${img:-not-said}: the program image is not the recorded one (hex_sha256=${sha:-not-said}); it is run all the same because --other-image asks for it: the numbers of the page do not apply to this run"
  else chk wrong image "receipt_image=${img:-not-said}: the program image is not the recorded one (hex_sha256=${sha:-not-said}); the numbers of the page belong to the recorded image, and a run with another image is not this demonstration (run-b7.sh --other-image makes such a run and says so)"; fi
  rm -rf "$O/shadow/build/i2c_master"                        # the DRIVE build was only counted
fi

if has session; then
  echo "=== B7S2 STEP session $(TS)"
  for k in defect control; do
    python3 -I "$B7/b7session.py" make --record "$B7/rec/b7-$k-passive" --words "$HEX" --wrap "$WRAPV" --name $k --out "$O/session" > "$O/logs/session-$k.txt" 2>&1; r=$?
    s=$(tail -n 1 "$O/logs/session-$k.txt")
    case "$s" in "B7SESSION name=$k "*) [ $r = 0 ] && chk ok "session-$k" "$s" || chk wrong "session-$k" "rc=$r $s";; *) chk wrong "session-$k" "rc=$r ${s:0:300}";; esac
    python3 -I "$B7/b7session.py" cond "$O/session/$k.ops" --words "$HEX" --wrap "$WRAPV" --start-max $START_MAX > "$O/logs/cond-$k.txt" 2>&1; r=$?
    cut -c1-330 "$O/logs/cond-$k.txt"
    s=$(tail -n 1 "$O/logs/cond-$k.txt")
    case "$s" in "B7COND SUMMARY "*" verdict=PASS") [ $r = 0 ] && chk ok "cond-$k" "$s" || chk wrong "cond-$k" "rc=$r $s";; *) chk wrong "cond-$k" "rc=$r ${s:0:300}";; esac
  done
  cmp -s "$O/session/defect.ops" "$O/session/control.ops" && chk ok same-session "the two sessions get the same operations in the same tape cycles ($(grep -c '^op ' "$O/session/defect.ops") operations)" \
    || chk wrong same-session "the operations scripts of the two sessions differ"
fi

# latch_line FILE RUN: the 'WHATIF LATCH run=RUN' line
latch_line() { grep "^WHATIF LATCH run=$2 " "$1" | tail -1; }

if has dry; then
  echo "=== B7S2 STEP dry $(TS) (no shadow: the recordings as they are)"
  for k in defect control; do
    p=$B7/rec/b7-$k-passive
    t0=$(date +%s)
    timeout 900 "$X" whatif "$p/tape.words" --registry "$REG" --period 25 > "$O/logs/dry-replay-$k.txt" 2>&1; r=$?
    cost "dry-replay-$k" $t0
    res=$(grep '^WHATIF RESULT' "$O/logs/dry-replay-$k.txt" | tail -1)
    l=$(latch_line "$O/logs/dry-replay-$k.txt" whatif)
    case "$res" in "WHATIF RESULT OK "*" changed_ops=0 "*) case "$l" in *" kind=0 "*" divcnt=0 attn_first=none") [ $r = 0 ] && chk ok "dry-replay-$k" "${res#WHATIF RESULT OK tape=* id=* }; $l" || chk wrong "dry-replay-$k" "rc=$r";;
      *) chk wrong "dry-replay-$k" "latch not empty without a shadow core: ${l:-no latch line}";; esac;;
      *) chk wrong "dry-replay-$k" "rc=$r ${res:-$(tail -n 3 "$O/logs/dry-replay-$k.txt" | tr '\n' ' ' | cut -c1-400)}";; esac
    "$MR" "$p/x2-model.script" "$BIG/dry-$k.vcd" --export "$O/logs/dry-model-$k.state" > "$O/logs/dry-model-$k.txt" 2>&1; r=$?
    s=$(grep -E '^(LATCH\.KIND|DIVCNT|OP_REJ) ' "$O/logs/dry-model-$k.state" 2>/dev/null | tr '\n' ' ')
    [ $r = 0 ] && [ "$s" = "LATCH.KIND 0x0 DIVCNT 0x0 OP_REJ 0x0 " ] && chk ok "dry-model-$k" "the model on the passive record's X2 script: $s" \
      || chk wrong "dry-model-$k" "rc=$r ${s:-$(tail -n 3 "$O/logs/dry-model-$k.txt" | tr '\n' ' ' | cut -c1-300)}"
  done
fi

# compare NAME OBS: b7cmp.py against the committed expectation; every line printed
compare() {
  python3 -I "$B7/b7cmp.py" --expect "$B7/EXPECT.txt" --obs "$2" --row "$O/rows/$1.json" > "$O/cmp/$1.txt" 2>&1; local r=$?
  cut -c1-420 "$O/cmp/$1.txt"
  local s; s=$(tail -n 1 "$O/cmp/$1.txt")
  case "$s" in "B7CMP SUMMARY "*" verdict=PASS") [ $r = 0 ] && chk ok "expect-$1" "$s" || chk wrong "expect-$1" "rc=$r $s";; *) chk wrong "expect-$1" "rc=$r ${s:0:400}";; esac
}

if has offline; then
  # the order of recording, expectation and first shadow run is part of the claim: only the job that made the first
  # shadow runs says BEGIN; once $B7/FIRST-SHADOW.txt names that job, and in a reader's run, this is a repeat
  first=$(sed -n 's/^run = //p' "$B7/FIRST-SHADOW.txt" 2>/dev/null | head -n 1)
  if [ -n "$first" ]; then echo "=== B7S2 STEP offline $(TS) SHADOW RUNS: a repeat; the first shadow runs on these sessions were made by job $first ($B7/FIRST-SHADOW.txt)"
  elif [ "${B7RUN:-}" = reader ] || [ -f "$B7/FIRST-SHADOW.txt" ]; then echo "=== B7S2 STEP offline $(TS) SHADOW RUNS: a repeat; the first shadow runs on these sessions are named on the page"
  else echo "=== B7S2 STEP offline $(TS) SHADOW RUNS BEGIN: no shadow run on these sessions was made before this line, on any of the three"; fi
  for k in defect control; do
    p=$B7/rec/b7-$k-passive
    t0=$(date +%s)
    timeout 1500 "$X" whatif "$p/tape.words" --registry "$REG" --ops-script "$O/session/$k.ops" --trace "$BIG/$k.trace" \
      --pops-out "$O/offline/$k.pops" --period 25 > "$O/offline/$k.whatif.txt" 2>&1; r=$?
    cost "offline-$k" $t0
    res=$(grep '^WHATIF RESULT' "$O/offline/$k.whatif.txt" | tail -1)
    grep '^WHATIF LATCH' "$O/offline/$k.whatif.txt"
    if [ $r = 0 ] && [ "${res#WHATIF RESULT OK}" != "$res" ]; then
      chk ok "offline-$k" "${res#WHATIF RESULT OK tape=* id=* }"
      # the recorded inputs stay valid only if the replayed chip drives no pad: output enables and uo_out[6:0] (Q of tape 6.2)
      nd=$(python3 -c "
import sys
n = bad = 0
lv = set()
for line in open(sys.argv[1]):
    t = line.split()
    if len(t) == 5 and t[0].isdigit():
        q = int(t[4], 16)
        n += 1
        bad += 1 if (q >> 15) & 0xFF or q & 0x7F else 0
        lv.add((q >> 7) & 0xFF)
print('cycles=%d driven=%d uio_out_values=%s' % (n, bad, ','.join('%02X' % v for v in sorted(lv))))" "$BIG/$k.trace" 2>&1)
      case "$nd" in "cycles="*" driven=0 "*) chk ok "no-drive-offline-$k" "in the replay with core0 in SHADOW the chip enables no pad driver and drives no uo_out pin: $nd; ${res##* pop_mode=* }";;
        *) chk wrong "no-drive-offline-$k" "${nd:0:300}; ${res##* pop_mode=* }";; esac
      awk '$1 ~ /^[0-9]+$/ && $1 >= 21150 && $1 <= 21460' "$BIG/$k.trace" > "$O/offline/$k.trace-21150-21460.txt"
      python3 tools/ditto/dx/predict_tape.py "$BIG/$k.trace" --like "$p/tape.words" --out "$O/offline/$k.pred.words" > "$O/offline/$k.predict.txt" 2>&1
      tail -n 1 "$O/offline/$k.predict.txt" | cut -c1-300
      python3 -I "$B7/b7obs.py" cyclesim --session $k --whatif "$O/offline/$k.whatif.txt" --trace "$BIG/$k.trace" --tape "$p/tape.words" \
        --listing "$LST" --out "$O/obs/$k-cyclesim.obs" > "$O/logs/obs-$k-cyclesim.txt" 2>&1 || cat "$O/logs/obs-$k-cyclesim.txt"
      compare "$k-cyclesim" "$O/obs/$k-cyclesim.obs"
    else chk wrong "offline-$k" "rc=$r ${res:-$(tail -n 3 "$O/offline/$k.whatif.txt" | tr '\n' ' ' | cut -c1-400)}"; fi
  done
fi

if has model; then
  echo "=== B7S2 STEP model $(TS)"
  for k in defect control; do
    p=$B7/rec/b7-$k-passive
    t0=$(date +%s)
    "$MR" "$O/session/$k.model.script" "$BIG/$k-model.vcd" --export "$O/model/$k.state" --pop-log "$O/model/$k.pops" > "$O/model/$k.txt" 2>&1; r=$?
    cost "model-$k" $t0
    s=$(grep -E '^(LATCH\.|DIVCNT|OP_REJ)' "$O/model/$k.state" 2>/dev/null | tr '\n' ' ')
    if [ $r = 0 ] && [ -n "$s" ]; then
      chk ok "model-$k" "$s"
      # the model's state per cycle around the report (the receipt's locate probe): the script cut at 'run N'
      r1c=$(python3 -I -c "import sys; sys.path.insert(0, sys.argv[2]); import b7obs; print(b7obs.tape_cycles(sys.argv[1])['tape.scl_rise1_cycle'])" "$p/tape.words" "$B7" 2>&1)
      t1=$(date +%s); pr=0
      python3 -I "$B7/b7session.py" probe "$O/session/$k.model.script" --from $((r1c + 30)) --to $((r1c + 50)) --out "$BIG/probe-$k" > "$O/logs/probe-$k.txt" 2>&1 || pr=1
      mkdir -p "$O/model/probe-$k"
      for n in $(seq $((r1c + 30)) $((r1c + 50))); do
        "$MR" "$BIG/probe-$k/$n.script" "$BIG/probe-$k/$n.vcd" --export "$BIG/probe-$k/$n.state" > "$BIG/probe-$k/$n.txt" 2>&1 || pr=$((pr + 1))
        python3 -I "$B7/b7session.py" keep "$BIG/probe-$k/$n.state" "$O/model/probe-$k/$n.state" >> "$O/logs/probe-$k.txt" 2>&1 || pr=$((pr + 1))
        rm -f "$BIG/probe-$k/$n.vcd"
      done
      cost "model-probe-$k" $t1
      [ $pr = 0 ] && chk ok "model-probe-$k" "the model cut at cycle counters $((r1c + 30))..$((r1c + 50)): 21 states (core0's PC, the latch)" \
        || chk wrong "model-probe-$k" "$pr of the cut runs failed: $(tail -n 2 "$O/logs/probe-$k.txt" | tr '\n' ' ' | cut -c1-300)"
      python3 -I "$B7/b7obs.py" model --session $k --export "$O/model/$k.state" --tape "$p/tape.words" --probe "$O/model/probe-$k" --listing "$LST" \
        --out "$O/obs/$k-model.obs" > "$O/logs/obs-$k-model.txt" 2>&1 || cat "$O/logs/obs-$k-model.txt"
      compare "$k-model" "$O/obs/$k-model.obs"
    else chk wrong "model-$k" "rc=$r $(tail -n 3 "$O/model/$k.txt" | tr '\n' ' ' | cut -c1-400)"; fi
  done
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

if has chip; then
  echo "=== B7S2 STEP chip $(TS)"
  cp -r test/rec "$BIG/bench"                    # the pristine bench, copied before the staged registry grows
  for k in defect control; do
    t=b7-$k-shadow
    p=$B7/rec/b7-$k-passive
    st=$B7/rec/stim/$k.json
    idle=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['idle'])" "$O/session/$k.session.json" 2>&1)
    sp=$O/specs/$t.json
    python3 -I "$B7/b7rec.py" spec "$st" --name "$t" --idle "$idle" --session "$O/session/$k.session.json" --out "$sp" > "$O/logs/spec-$t.txt" 2>&1 \
      || { chk wrong "chip-$t" "$(tail -n 1 "$O/logs/spec-$t.txt")"; continue; }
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
    if [ "${v#RECVERDICT PASS}" != "$v" ] && [ -f "$REC/$t/refpads.txt.gz" ]; then chk ok "chip-$t" "idle $idle; ${v:0:300}"
    else chk wrong "chip-$t" "${v:0:700}$(grep -h -o -E 'RECDRIVER FAIL.*|Error.*' "$O/logs/sim-$t.log" 2>/dev/null | head -2 | cut -c1-300 | tr '\n' ' ')$(tail -n 3 "$O/logs/verdict-$t.txt" | tr '\n' ' ' | cut -c1-400)"; continue; fi
    xm=$(grep '^RECXMODEL' "$O/logs/verdict-$t.txt" | head -1)
    case "$xm" in "RECXMODEL EQUAL "*) chk ok "xmodel-$t" "the reference model on the on-chip run's own pins and operations writes the chip's tape: ${xm:0:260}";;
      *) chk wrong "xmodel-$t" "${xm:-no RECXMODEL line}";; esac
    echo "B7SIZE $t $(cd "$REC/$t" 2>/dev/null && for f in *; do printf '%s=%s ' "$f" "$(stat -c %s "$f")"; done)"
    # R1: the new tape replayed on the Hardcaml source
    zcat "$REC/$t/refpads.txt.gz" > "$BIG/refpads-$t.txt"
    t0=$(date +%s)
    timeout 1200 "$XR" replay "$REC/$t/tape.words" --registry "$REG" --ref "$BIG/refpads-$t.txt" --cfg0 0x010D --period 25 > "$O/logs/r1-$t.txt" 2>&1; r=$?
    cost "r1-$t" $t0
    line=$(grep '^R1REPLAY RESULT' "$O/logs/r1-$t.txt" | tail -1)
    case "$line" in "R1REPLAY RESULT PASS "*"padmismatch=0"*) [ $r = 0 ] && chk ok "r1-$t" "$line" || chk wrong "r1-$t" "rc=$r $line";;
      *) chk wrong "r1-$t" "rc=$r ${line:-no result line: $(tail -c 300 "$O/logs/r1-$t.txt" | tr '\n' ' ')}";; esac
    # the same session: the bus in the cycles of the passive tape, the operations of the script, no pad driven
    python3 -I "$B7/b7rec.py" check "$REC/$t" "$st" --base $BASE --r1 "$O/logs/r1-$t.txt" --ops "$O/session/$k.ops" > "$O/logs/check-$t.txt" 2>&1; r=$?
    cut -c1-420 "$O/logs/check-$t.txt"
    s=$(tail -n 1 "$O/logs/check-$t.txt")
    case "$s" in "B7REC SUMMARY "*" verdict=PASS") [ $r = 0 ] && chk ok "check-$t" "$s" || chk wrong "check-$t" "rc=$r $s";; *) chk wrong "check-$t" "rc=$r ${s:0:300}";; esac
    if [ -s "$BIG/$k.trace" ]; then
      python3 tools/ditto/dx/predict_tape.py "$BIG/$k.trace" --like "$p/tape.words" --out "$BIG/$k.pred2.words" --expect "$REC/$t/tape.words" > "$O/logs/chip-tape-$t.txt" 2>&1; r=$?
      s=$(tail -n 1 "$O/logs/chip-tape-$t.txt")
      case "$s" in "PREDICT RESULT "*" equal=yes") [ $r = 0 ] && chk ok "chip-tape-$t" "the tape of the on-chip run is, byte for byte, the tape the offline replay of the passive tape gives: ${s:0:200}" || chk wrong "chip-tape-$t" "rc=$r $s";;
        *) chk wrong "chip-tape-$t" "rc=$r ${s:0:400}";; esac
    fi
    s=$(python3 -I "$B7/b7session.py" latch "$REC/$t/result.json" 2>&1 | tail -n 1)
    case "$s" in "B7LATCH "*" listen=1 busy=0 op_rej=0 "*" core0_ran=1 core0_mode=SHADOW "*) chk ok "host-read-$t" "$s";; *) chk wrong "host-read-$t" "${s:0:400} (wanted listen=1 busy=0 op_rej=0, core0 ran, MODE SHADOW)";; esac
    python3 -I "$B7/b7obs.py" rtl --session $k --record "$REC/$t" --listing "$LST" --out "$O/obs/$k-rtl.obs" > "$O/logs/obs-$k-rtl.txt" 2>&1 || cat "$O/logs/obs-$k-rtl.txt"
    compare "$k-rtl" "$O/obs/$k-rtl.obs"
  done
  echo "staged spec registry after the two lines: sha256 $(sha256sum test/rec/spec-registry.txt | cut -c1-64)"
fi

if has red; then
  echo "=== B7S2 STEP red $(TS)"
  # 1 one expected field changed: the runs that agree with EXPECT.txt must not agree with these
  sed 's/^defect\.cycle = 21383$/defect.cycle = 21384/' "$B7/EXPECT.txt" > "$O/red/EXPECT-defect-cycle.txt"
  sed 's/^control\.divergence_count = 0$/control.divergence_count = 1/' "$B7/EXPECT.txt" > "$O/red/EXPECT-control-count.txt"
  for way in cyclesim model rtl; do
    for c in "defect:EXPECT-defect-cycle:defect.cycle" "control:EXPECT-control-count:control.divergence_count"; do
      k=${c%%:*}; e=${c#*:}; e=${e%%:*}; fld=${c##*:}
      [ -s "$O/obs/$k-$way.obs" ] || { chk wrong "red-field-$k-$way" "no observation file"; continue; }
      cmp -s "$B7/EXPECT.txt" "$O/red/$e.txt" && { chk wrong "red-field-$k-$way" "the changed expectation is not changed"; continue; }
      python3 -I "$B7/b7cmp.py" --expect "$O/red/$e.txt" --obs "$O/obs/$k-$way.obs" > "$O/red/$k-$way-field.txt" 2>&1; r=$?
      n=$(grep -c '^B7CMP DIFFERENT' "$O/red/$k-$way-field.txt")
      base=$(grep -c '^B7CMP DIFFERENT' "$O/cmp/$k-$way.txt")
      if [ $r = 1 ] && grep -q "^B7CMP DIFFERENT *$fld " "$O/red/$k-$way-field.txt" && [ "$n" -gt "$base" ]; then
        chk ok "red-field-$k-$way" "with $fld changed in the expectation the comparison fails on that field ($n fields different, the real comparison $base): $(grep "^B7CMP DIFFERENT *$fld " "$O/red/$k-$way-field.txt" | cut -c1-160)"
      else chk wrong "red-field-$k-$way" "rc=$r, $n fields different (the real comparison: $base)"; fi
    done
  done
  # 2 the control's run given as the defect's
  for way in cyclesim model rtl; do
    p=$B7/rec/b7-control-passive
    case $way in
      cyclesim) python3 -I "$B7/b7obs.py" cyclesim --session defect --whatif "$O/offline/control.whatif.txt" --trace "$BIG/control.trace" --tape "$p/tape.words" --listing "$LST" --out "$O/red/swap-$way.obs" > "$O/red/swap-$way-obs.txt" 2>&1;;
      model) python3 -I "$B7/b7obs.py" model --session defect --export "$O/model/control.state" --tape "$p/tape.words" --listing "$LST" --out "$O/red/swap-$way.obs" > "$O/red/swap-$way-obs.txt" 2>&1;;
      rtl) python3 -I "$B7/b7obs.py" rtl --session defect --record "$REC/b7-control-shadow" --listing "$LST" --out "$O/red/swap-$way.obs" > "$O/red/swap-$way-obs.txt" 2>&1;;
    esac
    python3 -I "$B7/b7cmp.py" --expect "$B7/EXPECT.txt" --obs "$O/red/swap-$way.obs" > "$O/red/swap-$way.txt" 2>&1; r=$?
    s=$(tail -n 1 "$O/red/swap-$way.txt")
    if [ $r = 1 ] && grep -q '^B7CMP DIFFERENT *defect\.latch ' "$O/red/swap-$way.txt" && grep -q '^B7CMP DIFFERENT *defect\.init_anchor_cycle ' "$O/red/swap-$way.txt"; then
      chk ok "red-swap-$way" "the control's run given as the defect's fails: ${s#B7CMP SUMMARY }; fields: $(grep '^B7CMP DIFFERENT' "$O/red/swap-$way.txt" | awk '{print $3}' | tr '\n' ' ')"
    else chk wrong "red-swap-$way" "rc=$r ${s:0:300}"; fi
  done
fi

if has table; then
  echo "=== B7S2 STEP table $(TS)"
  # shellcheck disable=SC2046
  python3 -I "$B7/b7table.py" --out "$O/table.md" --page "$O/page-table.md" $(ls "$O"/rows/*.json 2>/dev/null) > "$O/logs/table.txt" 2>&1; r=$?
  cat "$O/table.md" "$O/page-table.md" 2>/dev/null
  s=$(tail -n 1 "$O/logs/table.txt")
  case "$s" in "B7TABLE runs=6 pass=6 fail=0 "*) [ $r = 0 ] && chk ok table "$s" || chk wrong table "rc=$r $s";; *) chk wrong table "rc=$r ${s:0:300}";; esac
fi

if has reader; then
  echo "=== B7S2 STEP reader $(TS)"
  if grep -q '^let value = 0x00000000$' "$BIG/pristine/hw/rtl/design_id.ml"; then
    t0=$(date +%s)
    ( cd "$BIG/pristine" && TMPDIR=$BIG timeout 3000 bash "$B7/run-b7.sh" "$O/reader" ) > "$O/reader-console.txt" 2>&1; r=$?
    cost reader $t0
    grep -E '^(run-b7:|B7 SUMMARY)' "$O/reader-console.txt"
    line=$(grep '^B7 SUMMARY' "$O/reader-console.txt" | tail -1)
    case "$line" in "B7 SUMMARY runs=6 pass=6 fail=0 "*" verdict=PASS") [ $r = 0 ] && chk ok reader "from the placeholder ID: $line" || chk wrong reader "rc=$r $line";;
      *) chk wrong reader "rc=$r ${line:-no summary}"; tail -n 20 "$O/reader-console.txt";; esac
    grep -q '^let value = 0x00000000$' "$BIG/pristine/hw/rtl/design_id.ml" && chk ok reader-clean "the tree the reader's command ran from still holds the placeholder ID" \
      || chk wrong reader-clean "run-b7.sh changed hw/rtl/design_id.ml of the tree it was started in"
    if [ -f "$O/reader/table.md" ] && [ -f "$O/table.md" ]; then
      cmp -s "$O/reader/table.md" "$O/table.md" && chk ok reader-table "the reader's table is the table of this run, byte for byte" || chk wrong reader-table "the reader's table differs from this run's"
    fi
  else chk wrong reader "the staged hw/rtl/design_id.ml is not the placeholder"; fi
fi

echo "B7S2 SUMMARY ok=$ok wrong=$wrong steps=$(echo $STEPS | tr ' ' ',') commit=$commit end=$(TS)${WRONG_NAMES:+ wrong_checks=$WRONG_NAMES}${OTHER_IMAGE:+ image=other}"
[ "$wrong" = 0 ]

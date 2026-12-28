#!/bin/bash
# W11-DITTO B4, in-container job (image protoemu-judge:w3, through docs/plans/w11/ditto/b4/b4-bm.sh): new RTL runs of
# "record once, decode many" with the LISTEN pin high, each predicted from the archival recording TA before it is
# made.   B4RUN=NAME bash docs/plans/w11/ditto/b4/b4-incont.sh COMMIT STEP...
# Steps of the first job (no RTL run of a predicted variant):
#   id       the design ID written into the staged hw/; the chip view of the records
#   tools    pasm, ditto_dx_cli, ditto_rtl_cli
#   tests    test_b4plan.py, test_b4tape.py, tools/ditto/dx/test/test_dxpy.py
#   red      tools/ditto/dx/test/test_dx.py on the stub of whatif.ml: only the ID test passes
#   green    the same on the tool: 0 failures
#   asm      pasm: fw/uart/uart_rx.s and the same source with one instruction changed (INBC !CRCOK -> INBC CRCOK,
#            the diff printed); fw/pulse_capture/pulse_capture.s (must give the committed .hex and .cfg)
#   plan     b4plan.py: the input tables, operation scripts and plans of n0, n1, n4, n3
#   calib    the RTL run n0 (TA's port levels, nothing changed) through b4_player.py on the frozen bench: its tape
#            must be TA's byte for byte, every chip pin TA's in every cycle, and the R1 replay must pass
#   predict  ditto_dx_cli whatif TA --ops-script ... [--hold-m 4:1] and predict_tape.py: the predicted tape and
#            words of n1, n4, n3 (out/b4/pred), and of n0 (must be TA's tape)
# Steps of the second job, at a commit that holds the predictions under docs/plans/w11/ditto/b4/pred:
#   rtl      the RTL runs n1, n4, n3; the tape of each from its pin log; refpads.py and the R1 replay; b4tape.py
#            compare with the committed prediction; the table
# Lines 'B4CHECK ok|wrong <name>: ...', 'B4COST <step> wall_s=N', last 'B4RUN SUMMARY ok=N wrong=M'; exit 0 iff wrong=0.
# Outputs: out/b4 (fetched): plan/, pred/, runs/, rows/, logs/; big/b4 stays on the build machine.
set -u
commit=$1; shift
STEPS=" $* "
export PYTHONDONTWRITEBYTECODE=1 DUNE_CACHE=disabled
ROOT=$(pwd)
O=$ROOT/out/b4; BIG=$ROOT/big/b4
B4=docs/plans/w11/ditto/b4
ROW=W-04.r19.9O2.3M.p25
TA=docs/plans/w7-a5/r3/set/$ROW
REG=docs/plans/w7-a3/registry.txt
CHIP=docs/plans/w7-a3/P/protoemu_chip.v
PVIEW_SHA=e3aa0895768c6cb6a98b54035f96beebafe03268dd778df6de9d5739b6c306bf
X=_build/default/tools/ditto/dx/ditto_dx_cli.exe
XR=_build/default/tools/ditto/rtl/ditto_rtl_cli.exe
PASM=$ROOT/_build/default/tools/asm/pasm.exe
WF=tools/ditto/dx/whatif.ml
WANT_ID=$(grep -v '^#' "$REG" | awk 'NF {print $1; exit}')
rm -rf "$O" "$BIG"; mkdir -p "$O/logs" "$O/plan" "$O/pred" "$O/runs" "$O/rows" "$BIG/run" "$BIG/pred" "$BIG/asm"
ok=0 wrong=0
chk() { if [ "$1" = ok ]; then ok=$((ok + 1)); else wrong=$((wrong + 1)); fi; echo "B4CHECK $1 $2: $3"; }
has() { case "$STEPS" in *" $1 "*) return 0;; esac; return 1; }
TS() { date -u '+%Y-%m-%dT%H:%M:%SZ'; }
cost() { echo "B4COST $1 wall_s=$(( $(date +%s) - $2 ))"; }
build() { dune build "./$X" "./$XR" tools/asm/pasm.exe > "$O/logs/dune-$1.txt" 2>&1; }
echo "=== B4RUN start $(TS) commit $commit run ${B4RUN:-} steps$STEPS; $(nproc) CPUs; $(iverilog -V 2>&1 | head -1); cocotb $(cocotb-config --version 2>&1); $(python3 --version 2>&1)"
grep -E '^(MemTotal|MemAvailable)' /proc/meminfo
for f in "$CHIP" tt/src/tt_um_hgdfub_protoemu.v "$REG" test/rec/tb_rec.v test/rec/Makefile "$TA/tape.words" "$TA/pins.txt.gz" \
  fw/uart/uart_rx.s fw/pulse_capture/pulse_capture.s fw/pulse_capture/pulse_capture.hex; do echo "sha256 $(sha256sum "$f")"; done

if has id; then
  echo "=== B4RUN STEP id $(TS)"
  python3 tools/design-id/set_design_id.py hw > "$O/logs/P.id" 2>&1; r=$?
  idl=$(cat "$O/logs/P.id")
  case "$idl" in "DESIGN-ID $WANT_ID "*) [ $r = 0 ] && chk ok design-id "$idl; registry $WANT_ID" || chk wrong design-id "rc=$r $idl";;
    *) chk wrong design-id "set_design_id.py said: ${idl:-nothing}; registry $WANT_ID";; esac
  s=$(sha256sum "$CHIP" | cut -c1-64)
  [ "$s" = "$PVIEW_SHA" ] && [ "$(cat "$(dirname "$CHIP")/P.id")" = "DESIGN-ID $WANT_ID ROOT=hw ID_FILE=rtl/design_id.ml written" ] \
    && [ "$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['chip_v']['sha256'])" "$TA/provenance.json")" = "$PVIEW_SHA" ] \
    && chk ok chip-view "$CHIP sha256 $s: the chip view TA was recorded on (its provenance.json); P.id $WANT_ID" \
    || chk wrong chip-view "$CHIP sha256 $s (wanted $PVIEW_SHA, and TA's provenance)"
fi

if has tools; then
  echo "=== B4RUN STEP tools $(TS)"
  t0=$(date +%s)
  build first; r=$?
  cost tools $t0
  [ $r = 0 ] && chk ok dune-build "pasm, ditto_dx_cli, ditto_rtl_cli" || { chk wrong dune-build "rc=$r"; tail -n 60 "$O/logs/dune-first.txt"; }
  s=$("$X" id 2>&1)
  case "$s" in "DITTO-DX design-id $WANT_ID stub="*) chk ok dx-id "$s";; *) chk wrong dx-id "${s:-no output}";; esac
  s=$("$XR" id 2>&1)
  [ "$s" = "DITTO-RTL design-id $WANT_ID stub=false" ] && chk ok rtl-id "$s" || chk wrong rtl-id "${s:-no output}"
fi

if has tests; then
  echo "=== B4RUN STEP tests $(TS)"
  for t in "$B4/test_b4plan.py:B4PLANTEST" "$B4/test_b4tape.py:B4TAPETEST" "tools/ditto/dx/test/test_dxpy.py:DXPY"; do
    f=${t%%:*}; tag=${t##*:}; n=$(basename "$f" .py)
    timeout 900 python3 -I "$f" > "$O/logs/$n.txt" 2>&1; r=$?
    s=$(grep "^$tag SUMMARY" "$O/logs/$n.txt" | tail -1)
    case "$s" in "$tag SUMMARY tests="*" fail=0") [ $r = 0 ] && chk ok "$n" "$s" || chk wrong "$n" "rc=$r $s";;
      *) chk wrong "$n" "rc=$r ${s:-no summary}"; tail -n 30 "$O/logs/$n.txt";; esac
  done
fi

dxtest() {
  t0=$(date +%s)
  timeout 3000 python3 tools/ditto/dx/test/test_dx.py > "$1" 2>&1; r=$?
  cost "$(basename "$1" .txt)" $t0
  line=$(grep '^DXTEST SUMMARY' "$1" | tail -1)
  tests=$(sed -n 's/^DXTEST SUMMARY tests=\([0-9]*\) pass=\([0-9]*\) fail=\([0-9]*\)$/\1/p' <<< "$line")
  pass=$(sed -n 's/^DXTEST SUMMARY tests=\([0-9]*\) pass=\([0-9]*\) fail=\([0-9]*\)$/\2/p' <<< "$line")
  fail=$(sed -n 's/^DXTEST SUMMARY tests=\([0-9]*\) pass=\([0-9]*\) fail=\([0-9]*\)$/\3/p' <<< "$line")
}

if has red; then
  echo "=== B4RUN STEP red $(TS)"
  cp "$WF" "$BIG/whatif.ml.committed"
  sed -i 's/^let stub = false$/let stub = true/' "$WF"
  if grep -q '^let stub = true$' "$WF" && build stub && [ "$("$X" id 2>&1)" = "DITTO-DX design-id $WANT_ID stub=true" ]; then
    dxtest "$O/logs/test_dx-red.txt"
    idok=$(grep -c '^test_id_is_the_registered_one .* ok$' "$O/logs/test_dx-red.txt")
    if [ $r != 0 ] && [ -n "$tests" ] && [ "$tests" -ge 13 ] && [ "$pass" = 1 ] && [ "$idok" = 1 ]; then chk ok red "stub switched on in the stage; $line (only the ID test passes)"
    else chk wrong red "rc=$r ${line:-no summary}; ID test ok lines $idok"; tail -n 20 "$O/logs/test_dx-red.txt"; fi
  else chk wrong red "the stub did not build or does not say stub=true"; tail -n 40 "$O/logs/dune-stub.txt" 2>/dev/null; fi
  cp "$BIG/whatif.ml.committed" "$WF"
  build back || chk wrong red-restore "the committed whatif.ml did not build again"
fi

if has green; then
  echo "=== B4RUN STEP green $(TS)"
  s=$("$X" id 2>&1)
  if [ "$s" = "DITTO-DX design-id $WANT_ID stub=false" ]; then
    dxtest "$O/logs/test_dx-green.txt"
    if [ $r = 0 ] && [ -n "$tests" ] && [ "$tests" -ge 13 ] && [ "$fail" = 0 ]; then chk ok green "$line"
    else chk wrong green "rc=$r ${line:-no summary}"; grep -E '(FAIL|ERROR|Error|assert|REFUSED)' "$O/logs/test_dx-green.txt" | head -n 60 | cut -c1-600; fi
  else chk wrong green "the tool is not the real one: ${s:-no output}"; fi
fi

if has asm; then
  echo "=== B4RUN STEP asm $(TS)"
  A=$BIG/asm
  cp fw/uart/uart_rx.s "$A/uart_rx.s"; cp fw/pulse_capture/pulse_capture.s "$A/pulse_capture.s"
  python3 - "$A/uart_rx.s" "$A/uart_rx_planted.s" <<'PY'
import sys
src = open(sys.argv[1]).read().splitlines(keepends=True)
hit = [i for i, l in enumerate(src) if l.split(";")[0].split() == ["INBC", "!CRCOK"]]
assert len(hit) == 1, "the instruction 'INBC !CRCOK' must occur once, found %d" % len(hit)
src[hit[0]] = src[hit[0]].replace("INBC !CRCOK ", "INBC CRCOK  ", 1)
open(sys.argv[2], "w").write("".join(src))
PY
  r0=$?
  echo "planted source against fw/uart/uart_rx.s (diff):"; diff "$A/uart_rx.s" "$A/uart_rx_planted.s"; dn=$(diff "$A/uart_rx.s" "$A/uart_rx_planted.s" | grep -c '^[<>]')
  bad=
  for n in uart_rx uart_rx_planted pulse_capture; do
    ( cd "$A" && "$PASM" --tw 8 --prog-depth 256 --r 0.8 "$n.s" ) > "$O/logs/pasm-$n.txt" 2>&1 || bad="$bad $n"
  done
  if [ $r0 = 0 ] && [ "$dn" = 2 ] && [ -z "$bad" ]; then chk ok asm-build "three images assembled; the planted source differs from fw/uart/uart_rx.s in one line"
  else chk wrong asm-build "edit rc=$r0, diff lines $dn, pasm failed for:${bad:- none}; $(tail -n 3 "$O"/logs/pasm-*.txt | tr '\n' ' ' | cut -c1-400)"; fi
  if cmp -s "$A/pulse_capture.hex" fw/pulse_capture/pulse_capture.hex && cmp -s "$A/pulse_capture.cfg" fw/pulse_capture/pulse_capture.cfg; then
    chk ok asm-pulse "fw/pulse_capture/pulse_capture.s assembles to the committed .hex ($(wc -l < "$A/pulse_capture.hex") words) and .cfg"
  else chk wrong asm-pulse "the assembled pulse_capture differs from the committed image"; fi
  s=$(python3 -I "$B4/b4plan.py" plant "$TA" --orig "$A/uart_rx.hex" --planted "$A/uart_rx_planted.hex" --out "$O/plan/n4.hex" 2>&1 | tail -n 1)
  case "$s" in "B4PLANT word="*) chk ok asm-plant "$s";; *) chk wrong asm-plant "${s:-no output}";; esac
  cp "$A/uart_rx_planted.s" "$O/plan/uart_rx_planted.s" 2>/dev/null
fi

if has plan; then
  echo "=== B4RUN STEP plan $(TS)"
  for v in n0 n1 n4 n3; do
    case $v in
      n4) extra="--words $O/plan/n4.hex";;
      n3) extra="--words fw/pulse_capture/pulse_capture.hex --cfg fw/pulse_capture/pulse_capture.cfg --set VPIN_IN=0x0003";;
      *) extra=;;
    esac
    # shellcheck disable=SC2086
    s=$(python3 -I "$B4/b4plan.py" make "$TA" $v --out "$O/plan" $extra 2>&1 | tail -n 1)
    case "$s" in "B4PLAN name=$v "*) chk ok "plan-$v" "$s";; *) chk wrong "plan-$v" "${s:-no output}";; esac
  done
fi

# sim NAME: the RTL simulation of one input table on a pristine copy of the record bench, the player as the module
sim() {
  local v=$1 d=$BIG/run/$1 n
  rm -rf "$d"; mkdir -p "$d"
  [ -d "$BIG/bench" ] || cp -r test/rec "$BIG/bench"
  n=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['cycles'])" "$O/plan/$v.plan.json")
  ( cd "$BIG/bench" && B4_TABLE=$O/plan/$v.table.gz PYTHONPATH=$ROOT/$B4:${PYTHONPATH:-} COCOTB_RESULTS_FILE=$d/results.xml \
    make -s REPO="$ROOT" CHIP_V="$ROOT/$CHIP" PERIOD_NS=25 SIM_BUILD="$BIG/build-p25" COCOTB_TEST_MODULES=b4_player \
    COCOTB_PLUSARGS="+pins=$d/pins.txt +probe=$d/probe.txt +maxcyc=$((n + 200))" ) > "$d/sim.log" 2>&1
  cp "$d/sim.log" "$O/logs/sim-$v.log"
  grep -q 'B4PLAYER OK' "$d/sim.log" && grep -q 'TESTS=1 PASS=1 FAIL=0' "$d/sim.log"
}

# tape NAME: the tape and the host's view from the pin log; refpads; R1 replay. Sets r1line.
tape() {
  local v=$1 d=$BIG/run/$1
  python3 -I "$B4/b4tape.py" extract "$d" --spec "$TA/spec.json" --out "$O/runs/$v" > "$O/logs/extract-$v.txt" 2>&1 || return 1
  tail -n 1 "$O/logs/extract-$v.txt"
  python3 tools/ditto/rtl/refpads.py "$d" "$O/runs/$v/refpads.txt.gz" > "$O/logs/refpads-$v.txt" 2>&1 || return 1
  zcat "$O/runs/$v/refpads.txt.gz" > "$BIG/refpads-$v.txt"
  timeout 1200 "$XR" replay "$O/runs/$v/tape.words" --registry "$REG" --ref "$BIG/refpads-$v.txt" --cfg0 0x010D --period 25 > "$O/logs/r1-$v.txt" 2>&1
  r1line=$(grep '^R1REPLAY RESULT' "$O/logs/r1-$v.txt" | tail -1)
  gzip -9 -n -c "$d/pins.txt" > "$O/runs/$v/pins.txt.gz"
}

if has calib; then
  echo "=== B4RUN STEP calib $(TS)"
  t0=$(date +%s)
  if sim n0; then
    cost sim-n0 $t0
    if tape n0; then
      if cmp -s "$O/runs/n0/tape.words" "$TA/tape.words"; then chk ok calib-tape "the tape of the run n0 is TA's, byte for byte ($(wc -l < "$TA/tape.words") words, sha256 $(sha256sum "$TA/tape.words" | cut -c1-16))"
      else chk wrong calib-tape "the tape of n0 differs from TA's: $(cmp "$O/runs/n0/tape.words" "$TA/tape.words" 2>&1 | head -1)"; fi
      s=$(python3 -I "$B4/b4tape.py" samepins "$BIG/run/n0" "$TA" 2>&1 | tail -n 1)
      case "$s" in "B4PINS equal=yes "*) chk ok calib-pins "$s";; *) chk wrong calib-pins "${s:-no output}";; esac
      case "$r1line" in "R1REPLAY RESULT PASS "*"padmismatch=0"*) chk ok calib-r1 "${r1line:0:300}";; *) chk wrong calib-r1 "${r1line:-no result line}";; esac
    else chk wrong calib-tape "$(tail -n 2 "$O/logs/extract-n0.txt" "$O/logs/refpads-n0.txt" 2>/dev/null | tr '\n' ' ' | cut -c1-500)"; fi
  else cost sim-n0 $t0; chk wrong calib-sim "the player run failed: $(grep -h -o -E 'B4PLAYER FAIL.*|Error.*|error.*' "$BIG/run/n0/sim.log" | head -3 | cut -c1-300 | tr '\n' ' ')$(tail -n 4 "$BIG/run/n0/sim.log" | tr '\n' ' ' | cut -c1-400)"; fi
fi

if has predict; then
  echo "=== B4RUN STEP predict $(TS)"
  for v in n0 n1 n4 n3; do
    hold="--hold-m 4:1"; [ $v = n0 ] && hold=
    t0=$(date +%s)
    # shellcheck disable=SC2086
    timeout 1500 "$X" whatif "$TA/tape.words" --registry "$REG" --ops-script "$O/plan/$v.ops" $hold \
      --trace "$BIG/pred/$v.trace" --pops-out "$O/pred/$v.pops" --period 25 > "$O/pred/$v.whatif.txt" 2>&1; r=$?
    cost "whatif-$v" $t0
    res=$(grep '^WHATIF RESULT' "$O/pred/$v.whatif.txt" | tail -1)
    grep '^WHATIF LATCH run=whatif' "$O/pred/$v.whatif.txt"
    if [ $r = 0 ] && [ "${res#WHATIF RESULT OK}" != "$res" ]; then
      exp=; [ $v = n0 ] && exp="--expect $TA/tape.words"
      # shellcheck disable=SC2086
      python3 tools/ditto/dx/predict_tape.py "$BIG/pred/$v.trace" --like "$TA/tape.words" --out "$O/pred/$v.tape.words" $exp > "$O/pred/$v.predict.txt" 2>&1; rp=$?
      pl=$(tail -n 1 "$O/pred/$v.predict.txt")
      if [ $rp = 0 ] && [ "${pl#PREDICT RESULT}" != "$pl" ]; then chk ok "predict-$v" "${res#WHATIF RESULT OK tape=* id=* }; ${pl%% like=*}"
      else chk wrong "predict-$v" "predict_tape rc=$rp ${pl:0:400}"; fi
      cp "$O/plan/$v.ops" "$O/plan/$v.plan.json" "$O/pred/"
    else chk wrong "predict-$v" "whatif rc=$r ${res:-$(tail -n 3 "$O/pred/$v.whatif.txt" | tr '\n' ' ' | cut -c1-400)}"; fi
  done
  # what the predictions say, against what can be said without the tool
  python3 - "$O/pred" "$TA" <<'PY' > "$O/logs/predict-reasoned.txt" 2>&1
import json, sys
pred, ta = sys.argv[1], sys.argv[2]
chip = json.load(open(ta + "/result.json"))["pops"]
def pops(v):
    out = []
    for line in open("%s/%s.pops" % (pred, v)):
        t = line.split()
        if t and not t[0].startswith("#"):
            out.append((int(t[1]), None if t[4] == "-" else int(t[4], 16), t[5]))
    return out
def res(v):
    line = [x for x in open("%s/%s.whatif.txt" % (pred, v)) if x.startswith("WHATIF RESULT")][-1]
    return dict(kv.split("=", 1) for kv in line.split()[3:] if "=" in kv)
for v, want, why in (("n0", chip, "the chip's own 18 words"),
                     ("n1", chip, "the chip's own 18 words (LISTEN only takes the chip's pad drive away, isa 2.16; the chip drove no pad)"),
                     ("n4", [w ^ 1 for w in chip], "the chip's 18 words with bit 0 inverted (INBC CRCOK puts the inverse of PE into bit 0)")):
    got = [w for c, w, s in pops(v) if s == "ok"]
    r = res(v)
    print("B4REASON %s %s: %d words predicted, %s; horizon=%s changed_ops=%s" % ("ok" if got == want and r["horizon"] == "none" else "wrong", v, len(got), why, r["horizon"], r["changed_ops"]))
p3 = pops("n3"); r = res("n3")
print("B4INFO n3: %d pops predicted (%d not claimed), first words %s; horizon=%s changed_ops=%s" % (len(p3), sum(1 for c, w, s in p3 if s != "ok"), " ".join("%04X" % w for c, w, s in p3[:10] if w is not None), r["horizon"], r["changed_ops"]))
PY
  cat "$O/logs/predict-reasoned.txt" | cut -c1-500
  n=$(grep -c '^B4REASON ok' "$O/logs/predict-reasoned.txt"); m=$(grep -c '^B4REASON' "$O/logs/predict-reasoned.txt")
  [ "$n" = 3 ] && [ "$m" = 3 ] && chk ok predict-reasoned "n0, n1, n4: the predicted words are the reasoned ones" || chk wrong predict-reasoned "$n of 3 as reasoned ($m lines)"
  s=$(grep '^PREDICT RESULT' "$O/pred/n0.predict.txt" | tail -1)
  case "$s" in *" equal=yes") chk ok predict-n0-is-ta "the operations script of TA's own frames predicts TA's tape: ${s##* expect_words=}";; *) chk wrong predict-n0-is-ta "${s:0:400}";; esac
  # the fast host on pulse_capture: every width, whatever the recorded host's pace (information for the page)
  timeout 1500 "$X" whatif "$TA/tape.words" --registry "$REG" --ops-script "$O/plan/n3.ops" --hold-m 4:1 --pops fast \
    --pops-out "$O/pred/n3-fast.pops" > "$O/pred/n3-fast.whatif.txt" 2>&1
  echo "B4INFO n3 fast host: $(grep '^WHATIF RESULT' "$O/pred/n3-fast.whatif.txt" | tail -1 | cut -c1-400)"
fi

if has rtl; then
  echo "=== B4RUN STEP rtl $(TS)"
  P=$B4/pred
  python3 - > "$O/notes.json" <<'PY'
import json
print(json.dumps({"n1": "the LISTEN pin `ui_in[4]` high", "n4": "LISTEN high; one instruction of the program wrong (`INBC CRCOK` for `INBC !CRCOK`, word 0x0D)",
                  "n3": "LISTEN high; another program and configuration: `fw/pulse_capture/pulse_capture.s`, reading the same line"}))
PY
  rows=
  for v in n1 n4 n3; do
    [ -f "$P/$v.tape.words" ] && [ -f "$P/$v.pops" ] && [ -f "$P/$v.plan.json" ] || { chk wrong "rtl-$v" "no committed prediction $P/$v.*"; continue; }
    same=$(python3 -c "import json,sys; a=json.load(open(sys.argv[1])); b=json.load(open(sys.argv[2])); print('yes' if a==b else 'no')" "$O/plan/$v.plan.json" "$P/$v.plan.json" 2>&1)
    cmp -s "$O/plan/$v.ops" "$P/$v.ops" && [ "$same" = yes ] && chk ok "input-$v" "the input table and the operations script of this run are those of the committed prediction (table sha256 $(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['table_sha256'][:16])" "$P/$v.plan.json"))" \
      || { chk wrong "input-$v" "the plan or the operations script differs from the committed prediction's"; continue; }
    t0=$(date +%s)
    if sim $v; then
      cost "sim-$v" $t0
      if tape $v; then
        python3 -I "$B4/b4tape.py" compare --name $v --pred "$P/$v.tape.words" --pred-pops "$P/$v.pops" --run "$O/runs/$v" \
          --ta "$TA/tape.words" --listen 1 --r1 "$O/logs/r1-$v.txt" --row "$O/rows/$v.json" > "$O/logs/compare-$v.txt" 2>&1; r=$?
        cut -c1-400 "$O/logs/compare-$v.txt"
        s=$(tail -n 1 "$O/logs/compare-$v.txt")
        case "$s" in "B4CMP SUMMARY "*" verdict=PASS") [ $r = 0 ] && chk ok "rtl-$v" "$s" || chk wrong "rtl-$v" "rc=$r $s";; *) chk wrong "rtl-$v" "rc=$r ${s:0:400}";; esac
        [ -f "$O/rows/$v.json" ] && rows="$rows $O/rows/$v.json"
        python3 - "$O/runs/$v/host.json" <<'PY'
import json, sys
h = json.load(open(sys.argv[1]))
rd = [(f["name"], "".join("%02X" % b for b in f["miso"][3:5])) for f in h["frames"] if f["name"].startswith("READ")]
print("B4INFO host view: XFER counts %s; reads %s" % ([x["cnt"] >> 4 for x in h["xfers"]], rd))
PY
      else chk wrong "rtl-$v" "$(tail -n 2 "$O/logs/extract-$v.txt" "$O/logs/refpads-$v.txt" 2>/dev/null | tr '\n' ' ' | cut -c1-500)"; fi
    else cost "sim-$v" $t0; chk wrong "rtl-$v" "the player run failed: $(grep -h -o -E 'B4PLAYER FAIL.*|Error.*|error.*' "$BIG/run/$v/sim.log" | head -3 | cut -c1-300 | tr '\n' ' ')$(tail -n 4 "$BIG/run/$v/sim.log" | tr '\n' ' ' | cut -c1-400)"; fi
  done
  if [ -n "$rows" ]; then
    # shellcheck disable=SC2086
    python3 -I "$B4/b4tape.py" table --notes "$O/notes.json" --out "$O/table.md" $rows > "$O/logs/table.txt" 2>&1
    tail -n 1 "$O/logs/table.txt"; cat "$O/table.md"
  fi
fi

echo "B4RUN SUMMARY ok=$ok wrong=$wrong steps=$(echo $STEPS | tr ' ' ',') commit=$commit end=$(TS)"
[ "$wrong" = 0 ]

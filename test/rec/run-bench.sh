#!/bin/bash
# W6-C5 record bench, in-image runner (HDL image protoemu-hdl:w1-locked; through env/remote/bm-run.sh, see bm.sh).
# Tree staged with
#   git archive <commit> dune-project model/dune-project model/src tools/modelrun tools/ditto tools/asm hw/isa \
#     fw/uart tt/src test/models test/rec docs/plans/w6-f3pre/P/protoemu_chip.v
# usage: RECRUN=NAME bash test/rec/run-bench.sh COMMIT [TEST ...]  (no TEST: everything; TEST: product runs of those
#   only; NAME: the bm-run name, written into the records' manifest, README §11.5; bm.sh sets it). TEST 'pview':
#   the product runs on the P view (README §11.9).
# Prints one 'CHECK ok|wrong <name>: ...' line per check and 'RECBENCH SUMMARY ok=N wrong=M'; exit 1 if wrong > 0.
# Outputs: out/rec/ (fetched: records, logs, verdicts), big/rec/ (build dirs, probe logs; stays on the build machine).
set -u
commit=$1; shift
ONLY="$*"
ROOT=$(pwd)
export PYTHONDONTWRITEBYTECODE=1
TS() { date -u '+%Y-%m-%dT%H:%M:%SZ'; }
OUT=out/rec; BIG=big/rec
rm -rf "$OUT" "$BIG"; mkdir -p "$OUT/logs" "$OUT/records" "$OUT/red" "$BIG/run" "$BIG/build"
ok=0; wrong=0
chk() { # chk ok|wrong name text
  if [ "$1" = ok ]; then ok=$((ok + 1)); else wrong=$((wrong + 1)); fi
  echo "CHECK $1 $2: $3"
}
echo "== W6-C5 record bench, commit $commit, start $(TS)"
echo "env: $(iverilog -V 2>&1 | head -1) | cocotb $(cocotb-config --version 2>&1) | $(python3 --version 2>&1) | $(nproc) CPUs"
# the P view (ruling W6-40, W6-50): tt/src of pin 73915844 with the design ID 0x25F40EC8 instead of the placeholder 0
PVIEW=docs/plans/w6-f3pre/P/protoemu_chip.v
PVIEW_ID=0x25F40EC8
for f in tt/src/protoemu_chip.v tt/src/tt_um_hgdfub_protoemu.v $PVIEW; do echo "sha256 $(sha256sum $f)"; done
BENCH_SHA=$(python3 -c "import sys; sys.path.insert(0,'test/rec'); import provenance; print(provenance.bench_version('test/rec'))")
echo "bench_version $BENCH_SHA"
# a pristine bench: the simulations run from a copy, so test/rec (hashed into every provenance record) is not touched
cp -r test/rec "$BIG/bench"
TOOLS=$(python3 -c "import json,subprocess as s; print(json.dumps({'iverilog': s.run(['iverilog','-V'],capture_output=True,text=True).stdout.splitlines()[0], 'cocotb': s.run(['cocotb-config','--version'],capture_output=True,text=True).stdout.strip(), 'image': 'protoemu-hdl:w1-locked'}))")

echo "== offline tests ($(TS))"
python3 test/rec/tests/test_offline.py > "$OUT/logs/offline.txt" 2>&1; r=$?
s=$(tail -1 "$OUT/logs/offline.txt")
[ $r = 0 ] && chk ok offline "$s" || chk wrong offline "rc=$r $s"
python3 test/rec/tests/test_verdict_synth.py > "$OUT/logs/verdict-synth.txt" 2>&1; r=$?
s=$(tail -1 "$OUT/logs/verdict-synth.txt")
[ $r = 0 ] && chk ok verdict-synth "$s" || chk wrong verdict-synth "rc=$r $s"
python3 test/rec/tests/test_prov2.py > "$OUT/logs/prov2.txt" 2>&1; r=$?
s=$(tail -1 "$OUT/logs/prov2.txt")
[ $r = 0 ] && chk ok prov2 "$s" || chk wrong prov2 "rc=$r $s"
REC_IMPL=test/rec/tests/stubs python3 test/rec/tests/test_offline.py > "$OUT/logs/offline-stubs.txt" 2>&1; r=$?
s=$(tail -1 "$OUT/logs/offline-stubs.txt")
case "$s" in *"pass=0 "*) chk ok offline-red-on-stubs "$s";; *) chk wrong offline-red-on-stubs "rc=$r $s";; esac

echo "== build pasm, ditto ($(TS))"
F='Cache directories|disabling|^cache$|Hint: Make sure|can be created'
dune build tools/asm/pasm.exe tools/ditto/ditto_cli.exe 2>&1 | grep -v -E "$F" | tail -20
r=${PIPESTATUS[0]}
[ $r = 0 ] && chk ok dune-build "pasm, ditto_cli" || chk wrong dune-build "rc=$r"
DITTO=$ROOT/_build/default/tools/ditto/ditto_cli.exe
mkdir -p "$BIG/fw" && cp fw/uart/uart_rx.s "$BIG/fw/"
_build/default/tools/asm/pasm.exe "$BIG/fw/uart_rx.s" > "$OUT/logs/pasm.txt" 2>&1; r=$?
[ $r = 0 ] && chk ok pasm "uart_rx: $(wc -l < $BIG/fw/uart_rx.hex) words" || chk wrong pasm "rc=$r"
cp "$BIG/fw/uart_rx.hex" "$BIG/fw/uart_rx.cfg" "$OUT/logs/" 2>/dev/null
python3 test/rec/specs.py "$BIG/specs" --fixture-hex tools/modelrun/test/fixtures/wait_setx.hex \
  --uart-hex "$BIG/fw/uart_rx.hex" --uart-cfg "$BIG/fw/uart_rx.cfg" || chk wrong specs "specs.py failed"
cp -r "$BIG/specs" "$OUT/specs"
echo "== the spec registry: every spec the bench writes is the registered spec of its name (README §12.2) ($(TS))"
for f in "$BIG/specs"/*.json; do
  n=$(basename "$f" .json)
  s=$(python3 -c "import json,sys; sys.path.insert(0,'test/rec'); import provenance; e=provenance.registry_error(json.load(open(sys.argv[1]))); print(e or 'registered')" "$f" 2>&1)
  [ "$s" = registered ] && chk ok "registry-$n" "spec $n is the registered spec of $n" || chk wrong "registry-$n" "${s:0:300}"
done

maxcyc() { python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['max_cycles'])" "$1"; }
# sim TAG CHIP SPEC: one simulation into $BIG/run/TAG; prints RECSIM with rc, cycles, wall and speed
sim() {
  local tag=$1 chip=$2 spec=$3 d=$ROOT/$BIG/run/$1 b mc
  b=$ROOT/$BIG/build/$(echo "$chip" | tr '/.' '__')   # one build per chip file (P view and tt/src share a name)
  rm -rf "$d"; mkdir -p "$d"
  mc=$(maxcyc "$spec")                       # before the cd below: the spec path is relative to $ROOT
  case "$mc" in ''|*[!0-9]*) echo "RECSIM $tag: no max_cycles in $spec"; return 0;; esac
  local t0=$(date +%s.%N)
  ( cd "$BIG/bench" && REC_SPEC=$ROOT/$spec REC_OUT=$d COCOTB_RESULTS_FILE=$d/results.xml \
      make -s REPO=$ROOT CHIP_V=$ROOT/$chip SIM_BUILD=$b \
      COCOTB_PLUSARGS="+pins=$d/pins.txt +probe=$d/probe.txt +maxcyc=$mc" ) > "$d/sim.log" 2>&1
  local rc=$? t1=$(date +%s.%N)
  local cyc=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['end_cycle'])" "$d/result.json" 2>/dev/null)
  local wall=$(python3 -c "print(round($t1 - $t0, 1))")
  echo "RECSIM $tag rc=$rc cycles=${cyc:-none} wall_s=$wall cycles_per_s=$(python3 -c "print(round(${cyc:-0}/max($t1-$t0,1e-9)))")"
  grep -E "RECTB|RECDRIVER|FAIL|Error|error" "$d/sim.log" | grep -v -E "^\s*$" | head -5
  cp "$d/sim.log" "$OUT/logs/sim-$tag.log"
  [ -f "$d/frames.json" ] && cp "$d/frames.json" "$OUT/logs/frames-$tag.json"
  [ -f "$d/driver-error.txt" ] && cp "$d/driver-error.txt" "$OUT/logs/driver-error-$tag.txt"
  [ -f "$d/probe.txt" ] && echo "sha256 $(sha256sum "$d/probe.txt" | cut -c1-64) $BIG/run/$tag/probe.txt ($(wc -l < "$d/probe.txt") lines)"
  return 0
}
# verdict TAG SPEC [extra args]: prints the verdict lines into $OUT/logs/verdict-TAG.txt and stdout
verdict() {
  local tag=$1 spec=$2; shift 2
  python3 test/rec/verdict.py --spec "$spec" --run "$BIG/run/${VRUN:-$tag}" --chip "${VCHIP:-tt/src/protoemu_chip.v}" \
    --wrap tt/src/tt_um_hgdfub_protoemu.v --bench test/rec --commit "$commit" --tag "${VTAG:-$tag}" --tools "$TOOLS" "$@" \
    > "$OUT/logs/verdict-$tag.txt" 2>&1
  local r=$?
  cat "$OUT/logs/verdict-$tag.txt"
  return $r
}
want() { [ -z "$ONLY" ] || case " $ONLY " in *" $1 "*) return 0;; *) return 1;; esac; }

echo "== product runs ($(TS))"
for t in fixture-stream fixture-boot uart long full rd118; do
  want "$t" || continue
  sim "$t" tt/src/protoemu_chip.v "$BIG/specs/$t.json"
  verdict "$t" "$BIG/specs/$t.json" --ditto "$DITTO" --records "$OUT/records"; r=$?
  v=$(grep '^RECVERDICT' "$OUT/logs/verdict-$t.txt" | head -1)
  [ $r = 0 ] && chk ok "product-$t" "${v:0:300}" || chk wrong "product-$t" "${v:0:600}"
  while read -r line; do
    case "$line" in
      "RECXMODEL EQUAL"*|"RECXMODEL NONE"*) chk ok "xmodel-$t" "${line:0:300}";;
      "RECXMODEL"*) chk wrong "xmodel-$t" "${line:0:600}";;
    esac
  done < <(grep '^RECXMODEL' "$OUT/logs/verdict-$t.txt")
done
if [ -z "$ONLY" ] || want pview; then
  echo "== product runs on the P view $PVIEW ($(TS))"
  mkdir -p "$OUT/records-pview"
  for t in fixture-stream fixture-boot; do
    sim "pview-$t" "$PVIEW" "$BIG/specs/$t.json"
    VCHIP=$PVIEW VTAG=$t verdict "pview-$t" "$BIG/specs/$t.json" --ditto "$DITTO" --records "$OUT/records-pview"; r=$?
    v=$(grep '^RECVERDICT' "$OUT/logs/verdict-pview-$t.txt" | head -1)
    [ $r = 0 ] && chk ok "product-pview-$t" "${v:0:300}" || chk wrong "product-pview-$t" "${v:0:600}"
    while read -r line; do
      case "$line" in
        "RECXMODEL EQUAL"*|"RECXMODEL NONE"*) chk ok "xmodel-pview-$t" "${line:0:300}";;
        "RECXMODEL"*) chk wrong "xmodel-pview-$t" "${line:0:600}";;
      esac
    done < <(grep '^RECXMODEL' "$OUT/logs/verdict-pview-$t.txt")
  done
fi
if [ -f "$OUT/logs/verdict-rd118.txt" ]; then
  mkdir -p "$OUT/records/rd118" && cp "$OUT/logs/verdict-rd118.txt" "$OUT/records/rd118/verdict.txt"
fi
echo "== manifest of the records (README §11.5) ($(TS))"
MAN=$OUT/records/MANIFEST.txt
if python3 test/rec/provenance.py manifest --run "${RECRUN:-}" --commit "$commit" --chip tt/src/protoemu_chip.v \
     --wrap tt/src/tt_um_hgdfub_protoemu.v --bench test/rec --records "$OUT/records" --out "$MAN" > "$OUT/logs/manifest.txt" 2>&1
then
  grep '^RECMANIFEST' "$MAN"
  chk ok manifest "run ${RECRUN:-} $(grep -c '^RECMANIFEST file' "$MAN") files"
else
  chk wrong manifest "$(tail -2 "$OUT/logs/manifest.txt")"
fi
MANP=$OUT/records-pview/MANIFEST.txt
if [ -d "$OUT/records-pview" ]; then
  if python3 test/rec/provenance.py manifest --run "${RECRUN:-}" --commit "$commit" --chip "$PVIEW" \
       --wrap tt/src/tt_um_hgdfub_protoemu.v --bench test/rec --records "$OUT/records-pview" --out "$MANP" \
       > "$OUT/logs/manifest-pview.txt" 2>&1
  then
    grep '^RECMANIFEST' "$MANP"
    chk ok manifest-pview "run ${RECRUN:-} chip $PVIEW $(grep -c '^RECMANIFEST file' "$MANP") files"
  else
    chk wrong manifest-pview "$(tail -2 "$OUT/logs/manifest-pview.txt")"
  fi
fi
# records SET (records | records-pview), the chip view they were recorded on, its manifest; LABEL for the check names
for rset in "records tt/src/protoemu_chip.v $MAN" "records-pview $PVIEW $MANP"; do
  set -- $rset; rdir=$OUT/$1; rchip=$2; rman=$3; lab=${1#records}; lab=${lab#-}; lab=${lab:+$lab-}
  [ -d "$rdir" ] || continue
  echo "== provenance checks of $rdir on $rchip ($(TS))"
  for d in "$rdir"/*/; do
    [ -f "$d/provenance.json" ] || continue
    n=$(basename "$d")
    s=$(python3 test/rec/provenance.py check --tape "$d/tape.words" --prov "$d/provenance.json" --pins "$d/pins.txt.gz" \
        --chip "$rchip" --bench test/rec --spec "$d/spec.json" --manifest "$rman" 2>&1); r=$?
    [ $r = 0 ] && chk ok "prov-$lab$n" "$s" || chk wrong "prov-$lab$n" "$s"
  done
  echo "== RECVERDICT on each record directory of $rdir as a run folder (README §11.6-§11.7) ($(TS))"
  for d in "$rdir"/*/; do
    [ -f "$d/provenance.json" ] || continue
    n=$(basename "$d")
    python3 test/rec/verdict.py --run "$d" > "$OUT/logs/reverdict-$lab$n.txt" 2>&1; r=$?
    v=$(grep '^RECVERDICT' "$OUT/logs/reverdict-$lab$n.txt")
    [ $r = 0 ] && [ "$(echo "$v" | wc -l)" = 1 ] && echo "$v" | grep -q '^RECVERDICT PASS' \
      && chk ok "reverdict-$lab$n" "${v:0:300}" || chk wrong "reverdict-$lab$n" "rc=$r ${v:0:600}"
  done
done
if [ -d "$OUT/records-pview" ]; then
  echo "== the chip view is the one the record names (README §11.9) ($(TS))"
  for d in "$OUT"/records-pview/*/; do
    [ -f "$d/provenance.json" ] || continue
    n=$(basename "$d")
    id=$(python3 -c "import json,sys; print('0x%08X' % json.load(open(sys.argv[1]))['design_id'])" "$d/provenance.json" 2>&1)
    [ "$id" = "$PVIEW_ID" ] && chk ok "pview-id-$n" "design ID $id (READ 0x38/0x39 in the pin log)" \
      || chk wrong "pview-id-$n" "design ID $id, the P view's is $PVIEW_ID"
    s=$(python3 test/rec/provenance.py check --tape "$d/tape.words" --prov "$d/provenance.json" --pins "$d/pins.txt.gz" \
        --chip tt/src/protoemu_chip.v --bench test/rec --spec "$d/spec.json" --manifest "$MANP" 2>&1); r=$?
    [ $r = 1 ] && echo "$s" | grep -q "chip.v sha256" && chk ok "chip-swap-pview-$n" "$s" \
      || chk wrong "chip-swap-pview-$n" "rc=$r $s (wanted PROV REFUSE chip.v sha256: a P-view record against tt/src)"
  done
  d=$OUT/records/fixture-stream
  if [ -f "$d/provenance.json" ]; then
    s=$(python3 test/rec/provenance.py check --tape "$d/tape.words" --prov "$d/provenance.json" --pins "$d/pins.txt.gz" \
        --chip "$PVIEW" --bench test/rec --spec "$d/spec.json" --manifest "$MAN" 2>&1); r=$?
    [ $r = 1 ] && echo "$s" | grep -q "chip.v sha256" && chk ok "chip-swap-ttsrc-fixture-stream" "$s" \
      || chk wrong "chip-swap-ttsrc-fixture-stream" "rc=$r $s (wanted PROV REFUSE chip.v sha256: a tt/src record against the P view)"
  fi
fi

if [ -z "$ONLY" ]; then
  echo "== red: planted chips, spec fixture-stream ($(TS))"
  for p in frame misr close4; do
    python3 test/rec/plant_chip.py tt/src/protoemu_chip.v "$BIG/chip-$p.v" $p > "$OUT/red/plant-$p.txt" 2>&1 \
      || { chk wrong "red-plant-$p" "plant_chip failed: $(cat $OUT/red/plant-$p.txt)"; continue; }
    cat "$OUT/red/plant-$p.txt"
    sim "plant-$p" "$BIG/chip-$p.v" "$BIG/specs/fixture-stream.json"
    VCHIP=$BIG/chip-$p.v verdict "plant-$p" "$BIG/specs/fixture-stream.json" --ditto "$DITTO"; r=$?
    v=$(grep '^RECVERDICT' "$OUT/logs/verdict-plant-$p.txt" | head -1)
    case $p in frame) key="deframe:";; misr) key="X1:";; close4) key="decode:";; esac
    if [ $r = 1 ] && echo "$v" | grep -q "^RECVERDICT FAIL.*$key"; then chk ok "red-plant-$p" "${v:0:400}"
    else chk wrong "red-plant-$p" "rc=$r, expected RECVERDICT FAIL with '$key': ${v:0:400}"; fi
  done
  echo "== red: cycle bound (fixture-stream with max_cycles 3000) ($(TS))"
  python3 -c "import json,sys; s=json.load(open(sys.argv[1])); s['max_cycles']=3000; s['name']='fixture-stream'; json.dump(s, open(sys.argv[2],'w'))" \
    "$BIG/specs/fixture-stream.json" "$BIG/specs/bound.json"
  sim bound tt/src/protoemu_chip.v "$BIG/specs/bound.json"
  verdict bound "$BIG/specs/bound.json"; r=$?
  v=$(grep '^RECVERDICT' "$OUT/logs/verdict-bound.txt" | head -1)
  if [ $r = 1 ] && echo "$v" | grep -q "RECVERDICT FAIL.*driver:" && grep -q "RECTB BOUND cycle 3000 reached" "$OUT/logs/sim-bound.log"; then
    chk ok red-bound "${v:0:300}"; else chk wrong red-bound "rc=$r ${v:0:300}"; fi
  echo "== red: corrupted captures of fixture-stream ($(TS))"
  # only on a capture whose own verdict is PASS; a corrupted copy must FAIL on its content, not on the run
  if grep -q '^RECVERDICT PASS' "$OUT/logs/verdict-fixture-stream.txt" 2>/dev/null \
     && python3 test/rec/redcases.py capture "$BIG/run/fixture-stream/pins.txt" "$BIG/specs/fixture-stream.json" \
          "$BIG/run/fixture-stream" "$BIG/red" > "$OUT/red/capture.txt" 2>&1; then
    cat "$OUT/red/capture.txt"
    for c in flip-frame flip-trace drop-word; do
      VRUN=fixture-stream verdict "cap-$c" "$BIG/specs/fixture-stream.json" --pins "$BIG/red/$c.txt"; r=$?
      v=$(grep '^RECVERDICT' "$OUT/logs/verdict-cap-$c.txt" | head -1)
      if [ $r = 1 ] && echo "$v" | grep -q "^RECVERDICT FAIL" \
         && ! echo "$v" | grep -q -E "(FAIL [^:]*:|[|]) (driver|capture|R|input|internal|frames|spec|registry):"; then
        chk ok "red-cap-$c" "${v:0:400}"; else chk wrong "red-cap-$c" "rc=$r ${v:0:400}"; fi
    done
    for wk in "W2 --W 2" "k2 --k 2" "k0 --k 0"; do
      set -- $wk
      VRUN=fixture-stream verdict "cap-$1" "$BIG/specs/fixture-stream.json" "$2" "$3"; r=$?
      v=$(grep '^RECVERDICT' "$OUT/logs/verdict-cap-$1.txt" | head -1)
      [ $r = 1 ] && echo "$v" | grep -q "^RECVERDICT FAIL.*deframe:" && chk ok "red-cap-$1" "${v:0:400}" \
        || chk wrong "red-cap-$1" "rc=$r ${v:0:400}"
    done
  else
    chk wrong red-captures "no PASS capture of fixture-stream to corrupt: $(tail -2 "$OUT/red/capture.txt" 2>/dev/null)"
  fi
  echo "== red: provenance ($(TS))"
  if [ -f "$OUT/records/fixture-stream/provenance.json" ] && [ -f "$BIG/chip-misr.v" ] && [ -f "$MAN" ]; then
    python3 test/rec/redcases.py prov "$OUT/records/fixture-stream" "$OUT/records/fixture-stream/spec.json" "$MAN" \
      tt/src/protoemu_chip.v "$BIG/chip-misr.v" test/rec "$BIG/redprov" > "$OUT/red/prov.txt" 2>&1
    cat "$OUT/red/prov.txt"
    nprov=0
    while read -r tag case res rest; do
      [ "$tag" = REDPROV ] || continue
      nprov=$((nprov + 1))
      case $case in good) w=OK;; *) w=REFUSE;; esac
      # the same table as test/rec/tests/test_prov2.py REDPROV_WANT
      case $case in good) k="";; encode-own) k="capture method";; encode-swap) k="tape.words sha256";;
        encode-swap-sha) k="capture does not give";; chip-other) k="chip.v sha256";; bench-other) k="bench version";;
        verdict-fail) k="recorded verdict";; no-manifest) k="manifest: none given";; id-edit) k="design ID";;
        spec-other) k="spec:";; *) k="UNKNOWN CASE";; esac
      if [ "$res" = "$w" ] && echo "$rest" | grep -q -F -- "$k"; then chk ok "red-prov-$case" "$res $rest"
      else chk wrong "red-prov-$case" "got $res $rest (wanted $w '$k')"; fi
    done < "$OUT/red/prov.txt"
    [ $nprov = 10 ] && chk ok red-prov-count "10 cases" || chk wrong red-prov-count "$nprov REDPROV lines, 10 expected"
  else
    chk wrong red-prov "no fixture-stream record, no plant-misr chip or no manifest"
  fi
  echo "== red: round 3 (README §12.5: the reset anchor V11, the registered spec V34, the config texts) ($(TS))"
  if [ -f "$OUT/records/fixture-stream/provenance.json" ] && [ -f "$MAN" ]; then
    python3 test/rec/redcases.py r3 "$OUT/records/fixture-stream" "$MAN" tt/src/protoemu_chip.v test/rec "$BIG/redr3" \
      > "$OUT/red/r3.txt" 2>&1
    cat "$OUT/red/r3.txt"
    nr3=0
    while read -r tag case res rest; do
      [ "$tag" = REDR3 ] || continue
      nr3=$((nr3 + 1))
      case $case in good-verdict) w=PASS; k="";; good-prov) w=OK; k="";; rs-moved) w=FAIL; k="R: the probe's first rs_sync = 1";;
        renamed-verdict) w=FAIL; k="registry:";; renamed-prov) w=REFUSE; k="registry:";;
        mapping) w=REFUSE; k="pins_mapping";; listen) w=REFUSE; k="listen_pin";; *) w=UNKNOWN; k="UNKNOWN CASE";; esac
      if [ "$res" = "$w" ] && echo "$rest" | grep -q -F -- "$k"; then chk ok "red-r3-$case" "$res ${rest:0:300}"
      else chk wrong "red-r3-$case" "got $res ${rest:0:300} (wanted $w '$k')"; fi
    done < "$OUT/red/r3.txt"
    [ $nr3 = 7 ] && chk ok red-r3-count "7 cases" || chk wrong red-r3-count "$nr3 REDR3 lines, 7 expected"
  else
    chk wrong red-r3 "no fixture-stream record or no manifest"
  fi
  echo "== red: the design-ID rule on the P-view records (README §11.9; ruling W6-50 (2)) ($(TS))"
  for t in fixture-stream fixture-boot; do
    d=$OUT/records-pview/$t
    if [ ! -f "$d/provenance.json" ] || [ ! -f "$MANP" ]; then chk wrong "red-id-$t" "no P-view record or manifest"; continue; fi
    python3 test/rec/redcases.py idcases "$d" "$d/spec.json" "$MANP" "$PVIEW" tt/src/protoemu_chip.v test/rec \
      "$BIG/redid-$t" > "$OUT/red/id-$t.txt" 2>&1
    cat "$OUT/red/id-$t.txt"
    nid=0
    while read -r tag case res rest; do
      [ "$tag" = REDID ] || continue
      nid=$((nid + 1))
      case $case in good) w=OK;; *) w=REFUSE;; esac
      # the same table as test/rec/tests/test_prov2.py REDID_WANT
      case $case in good) k="";; tape-id|container-id|pin-id|record-id) k="design ID";; chip-other) k="chip.v sha256";;
        *) k="UNKNOWN CASE";; esac
      if [ "$res" = "$w" ] && echo "$rest" | grep -q -F -- "$k"; then chk ok "red-id-$t-$case" "$res $rest"
      else chk wrong "red-id-$t-$case" "got $res $rest (wanted $w '$k')"; fi
    done < "$OUT/red/id-$t.txt"
    [ $nid = 5 ] && chk ok "red-id-$t-count" "5 cases" || chk wrong "red-id-$t-count" "$nid REDID lines, 5 expected"
  done
  # RECVERDICT on the P-view fixture-stream run folder whose READ 0x38/0x39 answer was edited (pin-id): FAIL on ID
  d=$BIG/redid-fixture-stream/pin-id/fixture-stream
  python3 test/rec/verdict.py --run "$d" > "$OUT/logs/verdict-red-pview-pin-id.txt" 2>&1; r=$?
  v=$(grep '^RECVERDICT' "$OUT/logs/verdict-red-pview-pin-id.txt" | head -1)
  if [ $r = 1 ] && echo "$v" | grep -q -E "(FAIL [^:]*:|[|]) ID: RESET design ID $PVIEW_ID, the pin log's READ"; then
    chk ok red-verdict-pview-pin-id "${v:0:400}"
  else chk wrong red-verdict-pview-pin-id "rc=$r, expected RECVERDICT FAIL with ID: ${v:0:400}"; fi
fi
# the bench directory was not changed by the runs (its hash is in every record)
B2=$(python3 -c "import sys; sys.path.insert(0,'test/rec'); import provenance; print(provenance.bench_version('test/rec'))")
[ "$B2" = "$BENCH_SHA" ] && chk ok bench-unchanged "$B2" || chk wrong bench-unchanged "$BENCH_SHA -> $B2"
echo "== end $(TS)"
echo "RECBENCH SUMMARY ok=$ok wrong=$wrong commit=$commit"
[ $wrong = 0 ]

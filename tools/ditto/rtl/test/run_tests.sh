#!/bin/bash
# Tests of the RTL replay tool (tools/ditto/rtl; docs/plans/w6-c2/README.md §2-§3), in the HDL image from the root of
# a staged tree, after
#   dune build tools/ditto/rtl/ditto_rtl_cli.exe tools/ditto/ditto_cli.exe
# usage: bash tools/ditto/rtl/test/run_tests.sh DEVDIR WORK
#   DEVDIR/<t>/{tape.words,refpads.txt,frames.json} for t in fixture-stream fixture-boot-stream uart long full: STREAM
#   tapes of the RTL recorder (W6-C5 bench) and their pad references (tools/ditto/rtl/refpads.py); they carry the
#   placeholder design ID 0 and are development inputs only (never the closed-loop set), replayed against
#   WORK/registry-dev.txt, a registry with that ID only.
# Each test runs ditto_rtl_cli.exe replay under `timeout 900` and matches its last line "R1REPLAY RESULT ..." against
# the expected verdict and text; prints "RTLTEST ok|wrong <name>: <line>" and "RTLTEST SUMMARY pass=N fail=M";
# exit 1 if M > 0. Red run: the same on the stub build (every replay answers UNIMPLEMENTED): pass=0.
set -u
X=_build/default/tools/ditto/rtl/ditto_rtl_cli.exe
D=_build/default/tools/ditto/ditto_cli.exe
dev=$1 work=$2
REGP=docs/plans/w6-c2/registry.txt
mkdir -p "$work"
pass=0 fail=0
run() { # name expect-ERE args...
  local name=$1 exp=$2; shift 2
  timeout 900 "$X" replay "$@" > "$work/$name.out" 2>&1
  local r=$? line
  line=$(grep '^R1REPLAY RESULT' "$work/$name.out" | tail -1)
  [ -n "$line" ] || line="(no R1REPLAY line, rc=$r: $(tail -c 300 "$work/$name.out" | tr '\n' ' '))"
  local want=1; case $exp in "^R1REPLAY RESULT PASS"*) want=0;; esac
  if echo "$line" | grep -q -E -- "$exp" && echo "$line" | grep -q "judge=self-model" && [ "$r" = "$want" ]; then
    pass=$((pass + 1)); echo "RTLTEST ok $name: $line"
  else
    fail=$((fail + 1)); echo "RTLTEST wrong $name (rc=$r, expected /$exp/): $line"
  fi
}
printf '# dev registry: the placeholder ID of the W6-C5 records\n0x00000000 dev-only\n' > "$work/registry-dev.txt"
echo "RTLTEST tool: $("$X" id)"
for t in fixture-stream fixture-boot-stream uart long full; do
  d=$dev/$t
  cfg0=$(python3 -c "import json,sys; f=[x for x in json.load(open(sys.argv[1])) if x['name']=='RECCFG']; print('0x%04X' % ((f[0]['mosi'][1]<<8)|f[0]['mosi'][2]) if len(f)==1 else 'none')" "$d/frames.json")
  run "good-$t" '^R1REPLAY RESULT PASS .*padmismatch=0 ovf=0 close=RECCLOSE wk=4,1 family=default' \
    "$d/tape.words" --registry "$work/registry-dev.txt" --ref "$d/refpads.txt" --cfg0 "$cfg0"
done
for t in fixture-stream long; do
  d=$dev/$t c=$work/cases-$t
  cfg0=$(python3 -c "import json,sys; f=[x for x in json.load(open(sys.argv[1])) if x['name']=='RECCFG']; print('0x%04X' % ((f[0]['mosi'][1]<<8)|f[0]['mosi'][2]) if len(f)==1 else 'none')" "$d/frames.json")
  e=$(grep '^R1REPLAY RESULT' "$work/good-$t.out" | sed -n 's/.* cycles=\([0-9]*\) .*/\1/p')
  [ -n "$e" ] || e=$(( $(sed -n 's/^end //p' "$d/refpads.txt") / 4 ))
  mid=$((e / 2))
  python3 tools/ditto/rtl/test/mk_cases.py "$d/tape.words" "$d/refpads.txt" "$d/frames.json" "$c" "$mid" || { fail=$((fail + 1)); echo "RTLTEST wrong mk_cases-$t"; continue; }
  "$D" corrupt "$d/tape.words" "$c/misr.words" --flip-cp 0:5 > "$c/corrupt.txt" 2>&1 || { fail=$((fail + 1)); echo "RTLTEST wrong corrupt-$t: $(cat "$c/corrupt.txt")"; }
  A=(--ref "$d/refpads.txt" --cfg0 "$cfg0")
  run "unregistered-$t" '^R1REPLAY RESULT REFUSED .*not in the registry' "$d/tape.words" --registry "$REGP" "${A[@]}"
  run "dupregistry-$t" '^R1REPLAY RESULT REFUSED .*duplicate ID' "$d/tape.words" --registry "$c/registry-dup.txt" "${A[@]}"
  run "idcompiled-$t" '^R1REPLAY RESULT REFUSED .*not the ID compiled' "$c/id.words" --registry "$c/registry-id.txt" "${A[@]}"
  run "two-$t" '^R1REPLAY RESULT REFUSED .*holds 2 tapes' "$c/two.words" --registry "$work/registry-dev.txt" "${A[@]}"
  run "padsbad-$t" '^R1REPLAY RESULT REFUSED ' "$d/tape.words" --registry "$work/registry-dev.txt" --ref "$c/pads-bad.txt" --cfg0 "$cfg0"
  run "misr-$t" '^R1REPLAY RESULT MISMATCH .*first=misr@' "$c/misr.words" --registry "$work/registry-dev.txt" "${A[@]}"
  run "pad-$t" "^R1REPLAY RESULT MISMATCH .*padmismatch=1 .*first=pad@$mid:uio_out\\[3\\]" "$d/tape.words" --registry "$work/registry-dev.txt" --ref "$c/pads-flip.txt" --cfg0 "$cfg0"
  run "trunc-$t" '^R1REPLAY RESULT FAIL .*close=TRUNCATED .*fail=[A-Z,-]*CLOSE' "$c/trunc.words" --registry "$work/registry-dev.txt" "${A[@]}"
  run "ovf-$t" '^R1REPLAY RESULT FAIL .*ovf=1 close=OVERFLOW .*fail=OVF' "$c/ovf.words" --registry "$work/registry-dev.txt" "${A[@]}"
  run "wk-$t" '^R1REPLAY RESULT FAIL .*wk=4,2 family=default fail=WK' "$d/tape.words" --registry "$work/registry-dev.txt" --ref "$d/refpads.txt" --cfg0 0x0115
  run "family-$t" '^R1REPLAY RESULT FAIL .*wk=4,1 family=spi-fast fail=WK' "$d/tape.words" --registry "$work/registry-dev.txt" "${A[@]}" --family spi-fast
  run "short-$t" '^R1REPLAY RESULT FAIL .*fail=[A-Z,-]*PADS-REF-SHORT' "$d/tape.words" --registry "$work/registry-dev.txt" --ref "$c/pads-short.txt" --cfg0 "$cfg0"
  # the --flip option (a tool option test on a development tape; the W定6 (c) calibration is a separate run on the set)
  run "flipopt-$t" "^R1REPLAY RESULT MISMATCH .*first=(misr|pad)@.*flip=core0_pc:0:$mid" "$d/tape.words" --registry "$work/registry-dev.txt" "${A[@]}" --flip "core0_pc:0:$mid"
done
echo "RTLTEST SUMMARY pass=$pass fail=$fail"
[ $fail = 0 ]

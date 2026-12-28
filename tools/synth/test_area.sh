#!/usr/bin/env bash
# Tests for tools/synth/area.py (W4-K step K1, 2026-11-21, written before the script), on numbers the specs state:
#   design v1 §3.12 model placed = 1.1 S + 19.05 F; P0② iter2 S 261265.0572, F 3265 -> model 349,590 µm²
#     (isa D.4 at s13-w3c, "model 349,590 µm² placed against 352,977 measured")
#   6x4 denominator 902,417 − 129,691 = 772,726 µm²; trigger 1.3 × 56.9 % ≈ 74 % (isa D.4 at s13-w3c)
#   8x4 derived denominator 1,078,482 µm² (core 1,208,173 − macros), area-ratio trigger D > 53.0 % (b41 item 3)
#   usage: tools/hostguard/hostguard.sh tools/synth/test_area.sh ; AREA_UNDER_TEST=<path> for another copy
set -uo pipefail
repo=$(cd "$(dirname "$0")/../.." && pwd)
SUT=${AREA_UNDER_TEST:-$repo/tools/synth/area.py}
ok=0 wrong=0
chk() { if grep -qE -- "$2" <<<"$OUT"; then echo "PASS $1"; ok=$((ok + 1)); else echo "FAIL $1: /$2/"; wrong=$((wrong + 1)); fi; }
OUT=$(python3 "$SUT" --S 261265.0572 --F 3265 2>&1); echo "$OUT" | sed 's/^/     | /'
chk placed       '^AREA placed=349589\.8 '
chk den6         '^AREA-6x4 den=772726 D=45\.24% '
chk thr6         '^AREA-6x4 .* trigger_D=73\.97%$'
chk den8-derived '^AREA-8x4 core=1208173 \(derived\) den=1078482 D=32\.41% '
chk thr8-ratio   '^AREA-8x4 .* trigger_D_ratio=53\.00% '
chk thr8-literal '^AREA-8x4 .* trigger_D_literal=73\.97%$'
chk ref          '^AREA-REF D\.4 s13-w3c total low=47\.6% high=56\.9% placed_low=367817\.6 placed_high=439681\.1 '
chk ratio        '^AREA-REF .* placed/placed_high=0\.7951 placed/placed_low=0\.9504$'
OUT=$(python3 "$SUT" --S 261265.0572 --F 3265 --core8 1208173 2>&1)
chk den8-measured '^AREA-8x4 core=1208173 \(measured\) den=1078482 '
OUT=$(python3 "$SUT" --S x --F 3265 2>&1); rc=$?
if [ $rc = 2 ]; then echo "PASS bad-arg"; ok=$((ok + 1)); else echo "FAIL bad-arg rc=$rc"; wrong=$((wrong + 1)); fi
# K3 (2026-11-22, ruling 57; before the code): role 丁's AR15/AR16 and their neighbours are bad arguments (exit 2,
# nothing on stdout)
refused() { # NAME ARGS...
  local name=$1 out rc; shift; out=$(python3 "$SUT" "$@" 2>/dev/null); rc=$?
  if [ $rc = 2 ] && [ -z "$out" ]; then echo "PASS $name"; ok=$((ok + 1)); else echo "FAIL $name: rc=$rc stdout: $(head -1 <<<"$out")"; wrong=$((wrong + 1)); fi
}
refused k3-S-negative --S -5 --F 1
refused k3-S-nan --S nan --F 1
refused k3-S-inf --S inf --F 1
refused k3-F-negative --S 1 --F -1
refused k3-core8-below-macros --S 1 --F 1 --core8 100000
refused k3-core8-equal-macros --S 1 --F 1 --core8 129691
refused k3-core8-negative --S 1 --F 1 --core8 -1208173
refused k3-core8-nan --S 1 --F 1 --core8 nan
OUT=$(python3 "$SUT" --S 0 --F 0 --core8 129691.5 2>&1); rc=$?
if [ $rc = 0 ] && grep -qE '^AREA-8x4 core=129692 \(measured\) den=0 D=0\.00% ' <<<"$OUT"; then echo "PASS k3-core8-just-above"; ok=$((ok + 1)); else echo "FAIL k3-core8-just-above: rc=$rc $OUT"; wrong=$((wrong + 1)); fi
echo "AREA-TEST SUMMARY ok=$ok wrong=$wrong"
[ $wrong = 0 ]

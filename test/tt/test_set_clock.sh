#!/usr/bin/env bash
# Tests for tt/harden/set_clock.py, the one-command clock switch 20.0 <-> 25.0 ns (W6-F1 item N11, 2026-12-01;
# written before the tool; W6 plan W定5: 50 MHz first, 40 MHz if the slow corner fails setup). The tool changes the three
# places test/tt/check_product_config.py cross-checks: tt/harden/config.json CLOCK_PERIOD, tt/harden/protoemu.sdc
# 'set clk_period', tt/info.yaml clock_hz. Every case works on a copy of tt/ in a temp directory, except the last
# one, which only reads the repository.
# W6-F3 step 1 (2026-12-03, role 辛; W定5, ruling W6-71 (3)): the tool was applied to the repository (25.0 ns, 40 MHz, the
# A3 round). Expectation corrections, measured in docs/plans/w6-f3/raw/step1-suites-after-switch-before-test-fix-*.txt
# (8 of 14 cases red only because the copy was no longer a 50 MHz product): fresh() now sets the copy's three lines to the
# 50 MHz values the cases were written for (20 / 20.0 / 50000000, the bytes of the repository before the switch) and
# checks them, so cases 1-7 test the same switches as before whatever the repository's clock is; case 8 reads the
# repository at 40 MHz ('repo-at-40MHz', was 'repo-at-50MHz').
#   usage: tools/hostguard/hostguard.sh bash test/tt/test_set_clock.sh
#   SET_CLOCK_UNDER_TEST=<path>  run against another copy of the tool
# Prints PASS/FAIL per case and "SET-CLOCK-TEST SUMMARY ok=N wrong=M"; exit 0 iff wrong=0.
set -uo pipefail
repo=$(cd "$(dirname "$0")/../.." && pwd)
SUT=${SET_CLOCK_UNDER_TEST:-$repo/tt/harden/set_clock.py}
CHK=$repo/test/tt/check_product_config.py
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
ok=0 wrong=0
at50() { # DIR (a copy of tt/): the three clock lines at the 50 MHz values (W6-F3: the cases below start from 50 MHz)
  sed -i 's/^\([ \t]*"CLOCK_PERIOD":[ \t]*\)[0-9.]*\(,[ \t]*\)$/\120\2/' "$1/harden/config.json"
  sed -i 's/^\([ \t]*set[ \t]\+clk_period[ \t]\+\)[0-9.]*\([ \t]*\)$/\120.0\2/' "$1/harden/protoemu.sdc"
  sed -i 's/^\([ \t]*clock_hz:[ \t]*\)[0-9]*/\150000000/' "$1/info.yaml"
}
fresh() { rm -rf "$T/c" "$T/orig"; mkdir -p "$T/c"; cp -a "$repo/tt" "$T/c/tt"; cp -a "$repo/tt" "$T/orig"; at50 "$T/c/tt"; at50 "$T/orig"
  [ "$(vals)" = "20 20.0 50000000" ] || { echo "FAIL fixture: the copy is not at 50 MHz after at50: '$(vals)'"; echo "SET-CLOCK-TEST SUMMARY ok=$ok wrong=$((wrong + 1))"; exit 1; }; }
good() { echo "PASS $1"; ok=$((ok + 1)); }
bad() { echo "FAIL $1: $2"; wrong=$((wrong + 1)); }
vals() { # prints "CLOCK_PERIOD clk_period clock_hz" of the copy
  echo "$(sed -n 's/^\s*"CLOCK_PERIOD":\s*\([0-9.]*\),\s*$/\1/p' "$T/c/tt/harden/config.json")" \
       "$(sed -n 's/^\s*set\s\+clk_period\s\+\([0-9.]*\)\s*$/\1/p' "$T/c/tt/harden/protoemu.sdc")" \
       "$(sed -n 's/^\s*clock_hz:\s*\([0-9]*\).*$/\1/p' "$T/c/tt/info.yaml")"
}
same_as_orig() { diff -r "$T/orig" "$T/c/tt" >/dev/null; }
changed_lines() { diff -r "$T/orig" "$T/c/tt" | grep -c '^>'; }
checker() { python3 "$CHK" --tt "$T/c/tt" --probe-config "$repo/probe/sram/src/config.json" 2>&1 | tail -1; }

# 1. 20.0 -> 25.0: exactly three lines change, the three values agree, the product checker passes
fresh; out=$(python3 "$SUT" --tt "$T/c/tt" 25.0 2>&1); rc=$?
v=$(vals); n=$(changed_lines); c=$(checker)
if [ $rc = 0 ] && [ "$v" = "25 25.0 40000000" ] && [ "$n" = 3 ] && grep -q '^CONFIG-CHECK RESULT PASS' <<<"$c" \
   && grep -qE '^SET-CLOCK 25\.0 ns \(40000000 Hz\): ' <<<"$out"; then good "to-25"
else bad "to-25" "rc=$rc values '$v' changed lines $n checker '$c' out '$out'"; fi
# 2. and back to 20.0: byte-identical to the original
out=$(python3 "$SUT" --tt "$T/c/tt" 20.0 2>&1); rc=$?
if [ $rc = 0 ] && same_as_orig && grep -q '^CONFIG-CHECK RESULT PASS' <<<"$(checker)"; then good "back-to-20"
else bad "back-to-20" "rc=$rc out '$out' diff: $(diff -r "$T/orig" "$T/c/tt" | head -5 | tr '\n' ' ')"; fi
# 3. idempotent: 20.0 on the original changes nothing and says so
fresh; out=$(python3 "$SUT" --tt "$T/c/tt" 20.0 2>&1); rc=$?
if [ $rc = 0 ] && same_as_orig && grep -q 'unchanged' <<<"$out"; then good "idempotent"; else bad "idempotent" "rc=$rc out '$out'"; fi
# 4. any other period is refused (W定5: other frequencies are an owner decision), nothing written
for p in 30.0 22.5 25 abc; do
  fresh; out=$(python3 "$SUT" --tt "$T/c/tt" "$p" 2>&1); rc=$?
  if [ $rc = 2 ] && same_as_orig && grep -q '^SET-CLOCK refused: period must be 20.0 or 25.0' <<<"$out"; then good "refuse-$p"
  else bad "refuse-$p" "rc=$rc out '$out'"; fi
done
# 5. a place missing or ambiguous: refused (rc 1), and NONE of the three files is written
fresh; sed -i '/^\s*"CLOCK_PERIOD":/d' "$T/c/tt/harden/config.json"; cp "$T/c/tt/harden/config.json" "$T/orig/harden/config.json"
out=$(python3 "$SUT" --tt "$T/c/tt" 25.0 2>&1); rc=$?
if [ $rc = 1 ] && same_as_orig && grep -q 'CLOCK_PERIOD' <<<"$out"; then good "no-cfg-line"; else bad "no-cfg-line" "rc=$rc out '$out'"; fi
fresh; sed -i 's/^\(set clk_period 20.0\)$/\1\nset clk_period 20.0/' "$T/c/tt/harden/protoemu.sdc"; cp "$T/c/tt/harden/protoemu.sdc" "$T/orig/harden/protoemu.sdc"
out=$(python3 "$SUT" --tt "$T/c/tt" 25.0 2>&1); rc=$?
if [ $rc = 1 ] && same_as_orig && grep -q 'clk_period' <<<"$out"; then good "sdc-twice"; else bad "sdc-twice" "rc=$rc out '$out'"; fi
fresh; sed -i 's/^\(\s*\)clock_hz:/\1clock_mhz:/' "$T/c/tt/info.yaml"; cp "$T/c/tt/info.yaml" "$T/orig/info.yaml"
out=$(python3 "$SUT" --tt "$T/c/tt" 25.0 2>&1); rc=$?
if [ $rc = 1 ] && same_as_orig && grep -q 'clock_hz' <<<"$out"; then good "no-clock-hz"; else bad "no-clock-hz" "rc=$rc out '$out'"; fi
# 6. the three places disagree before the switch: refused (the tool switches a consistent product only)
fresh; sed -i 's/^set clk_period 20.0$/set clk_period 25.0/' "$T/c/tt/harden/protoemu.sdc"; cp "$T/c/tt/harden/protoemu.sdc" "$T/orig/harden/protoemu.sdc"
out=$(python3 "$SUT" --tt "$T/c/tt" 25.0 2>&1); rc=$?
if [ $rc = 1 ] && same_as_orig && grep -qi 'disagree' <<<"$out"; then good "inconsistent-before"; else bad "inconsistent-before" "rc=$rc out '$out'"; fi
# 7. --check PERIOD: exit 0 iff all three places are at PERIOD; writes nothing
fresh; out=$(python3 "$SUT" --tt "$T/c/tt" --check 20.0 2>&1); rc=$?
if [ $rc = 0 ] && same_as_orig && grep -q '^SET-CLOCK-CHECK OK 20.0' <<<"$out"; then good "check-20"; else bad "check-20" "rc=$rc out '$out'"; fi
out=$(python3 "$SUT" --tt "$T/c/tt" --check 25.0 2>&1); rc=$?
if [ $rc = 1 ] && same_as_orig && grep -q '^SET-CLOCK-CHECK MISMATCH' <<<"$out"; then good "check-25-on-20"; else bad "check-25-on-20" "rc=$rc out '$out'"; fi
# 8. the repository itself is at 40 MHz (read only; W定5: the A3 round starts at 40 MHz; W6-F3 step 1, was repo-at-50MHz)
out=$(python3 "$SUT" --tt "$repo/tt" --check 25.0 2>&1); rc=$?
if [ $rc = 0 ]; then good "repo-at-40MHz"; else bad "repo-at-40MHz" "rc=$rc out '$out'"; fi
echo "SET-CLOCK-TEST SUMMARY ok=$ok wrong=$wrong"
[ $wrong = 0 ]

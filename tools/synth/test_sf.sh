#!/usr/bin/env bash
# Tests for tools/synth/sf.py (W4-K step K1, 2026-11-21, written before the extractor): S (cell area without the
# macros) and F (flip-flop cells) from a yosys `stat -json` file, on two committed LibreLane stat.json files whose
# values are in their stat.rpt and receipts, and on synthetic files for hierarchy, latches and malformed input.
# The plan's criterion (W4 plan, W4-K row) is a check on role 丁's known stat.json; that check is still owed.
#   usage: tools/hostguard/hostguard.sh tools/synth/test_sf.sh
#   SF_UNDER_TEST=<path>  run against another copy
# K3 (2026-11-22, ruling 57): cases k3-* (SF16: JSON that is not a stat object; SF10b: --liberty nested groups),
# written before the code; the cases above are unchanged.
# K4 (2026-11-23, ruling 78; written before the fix): cases k4-* (role 丁's SL11 liberty, cut off inside its library
# group; role 乙's own: cut off in a pin list, a '}' too many; controls: the whole file, braces in strings and
# comments); the cases above are unchanged.
# Prints PASS/FAIL per case and "SF-TEST SUMMARY ok=N wrong=M"; exit 0 iff wrong=0.
set -uo pipefail
repo=$(cd "$(dirname "$0")/../.." && pwd)
SUT=${SF_UNDER_TEST:-$repo/tools/synth/sf.py}
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
ok=0 wrong=0
expect() { # NAME FILE WANT-REGEX [WANT_RC]
  local out rc; out=$(python3 "$SUT" "$2" 2>&1); rc=$?
  if [ "$rc" = "${4:-0}" ] && grep -qE -- "$3" <<<"$out"; then echo "PASS $1"; ok=$((ok + 1))
  else echo "FAIL $1: rc=$rc want ${4:-0} /$3/: $out"; wrong=$((wrong + 1)); fi
}
P=$repo/docs/plans
# probe iter2 (stat.rpt L22, L45-46: 3265 x dfrbpq_1, chip area 261265.057200; 4 macros of unknown area; no "design")
expect probe-iter2 "$P/p0-sram-probe-20260928/iter2/reports/06-yosys-synthesis/stat.json" \
  '^SF S=261265\.0572 F=3265 L=0 seq_area=159948\.4320 macros=4 '
# spike campaign pos (stat.rpt L47-48: 22944.486600; 270 x dfrbpq_1; "design" present)
expect spike-pos "$P/p0-3-spike-campaign-20260928/pos/reports/06-yosys-synthesis/stat.json" \
  '^SF S=22944\.4866 F=270 L=0 seq_area=13226\.9760 macros=1 '
# hierarchy: the totals are in "design"; the top module's own numbers exclude its submodules
cat > "$T/hier.json" <<'J'
{ "modules": {
    "\\top": { "num_cells": 3, "area": 10.0, "num_cells_by_type": { "sub": 1, "sg13cmos5l_inv_1": 1, "sg13cmos5l_dfrbpq_1": 1 } },
    "\\sub": { "num_cells": 3, "area": 100.0, "num_cells_by_type": { "sg13cmos5l_dfrbpq_1": 2, "sg13cmos5l_nand2_1": 1 } } },
  "design": { "num_cells": 5, "area": 110.0,
    "num_cells_by_type": { "sg13cmos5l_inv_1": 1, "sg13cmos5l_dfrbpq_1": 3, "sg13cmos5l_nand2_1": 1 } } }
J
expect hierarchy "$T/hier.json" '^SF S=110\.0000 F=3 L=0 seq_area=- macros=0 '
# latches are not flip-flops; scan and set/reset variants are
cat > "$T/latch.json" <<'J'
{ "modules": { "\\t": { "num_cells": 9, "area": 50.0, "num_cells_by_type": {
  "sg13cmos5l_dlhq_1": 2, "sg13cmos5l_dllrq_1": 1, "sg13cmos5l_dfrbp_1": 1, "sg13cmos5l_sdfrbpq_1": 1,
  "sg13cmos5l_dfrbpq_2": 1, "sg13cmos5l_nand2_1": 2, "sg13cmos5l_dlygate4sd3_1": 1 } } } }
J
expect latches "$T/latch.json" '^SF S=50\.0000 F=3 L=3 seq_area=- macros=0 '
# more than one module and no "design": ambiguous -> error
cat > "$T/amb.json" <<'J'
{ "modules": { "\\a": { "area": 1.0, "num_cells_by_type": {} }, "\\b": { "area": 2.0, "num_cells_by_type": {} } } }
J
expect ambiguous "$T/amb.json" '^SF ERROR' 2
echo '{"modules": {}}' > "$T/empty.json"
expect no-module "$T/empty.json" '^SF ERROR' 2
echo 'not json' > "$T/bad.json"
expect not-json "$T/bad.json" '^SF ERROR' 2
# ---- K3 (2026-11-22, ruling 57; written before the code): role 丁's SF16 (valid JSON that is not a stat object) and
# SF10b (--liberty reads only top-level cell groups and their own ff/latch group), contract in the sf.py header.
expect_err() { # NAME FILE [ARGS...]: SF ERROR, exit 2, no SF S= line, no traceback
  local name=$1 f=$2 out rc; shift 2; out=$(python3 "$SUT" "$f" "$@" 2>&1); rc=$?
  if [ "$rc" = 2 ] && grep -qE '^SF ERROR ' <<<"$out" && ! grep -qE '^SF S=|Traceback' <<<"$out"; then echo "PASS $name"; ok=$((ok + 1))
  else echo "FAIL $name: rc=$rc want 2, SF ERROR, no traceback: $out" | head -4; wrong=$((wrong + 1)); fi
}
echo '[1, 2, 3]' > "$T/list.json";              expect_err k3-json-list "$T/list.json"
echo '"stat"' > "$T/str.json";                  expect_err k3-json-string "$T/str.json"
echo 'null' > "$T/null.json";                   expect_err k3-json-null "$T/null.json"
echo '42' > "$T/num.json";                      expect_err k3-json-number "$T/num.json"
echo '{"modules": [1]}' > "$T/modlist.json";    expect_err k3-modules-list "$T/modlist.json"
echo '{"modules": {"\\t": 5}}' > "$T/modnum.json"; expect_err k3-module-number "$T/modnum.json"
echo '{"design": [], "modules": {"\\t": {"area": 1.0, "num_cells_by_type": {}}}}' > "$T/deslist.json"; expect_err k3-design-list "$T/deslist.json"
echo '{"design": {"area": 1.0, "num_cells_by_type": {}}, "modules": "x"}' > "$T/desmodstr.json"; expect_err k3-design-modules-string "$T/desmodstr.json"
echo '{"modules": {"\\t": {"area": "12", "num_cells_by_type": {}}}}' > "$T/areastr.json"; expect_err k3-area-string "$T/areastr.json"
echo '{"modules": {"\\t": {"area": true, "num_cells_by_type": {}}}}' > "$T/areabool.json"; expect_err k3-area-bool "$T/areabool.json"
echo '{"modules": {"\\t": {"area": 1.0, "num_cells_by_type": {"sg13cmos5l_dfrbpq_1": 1.5}}}}' > "$T/cntf.json"; expect_err k3-count-float "$T/cntf.json"
echo '{"modules": {"\\t": {"area": 1.0, "num_cells_by_type": {"sg13cmos5l_dfrbpq_1": -1}}}}' > "$T/cntn.json"; expect_err k3-count-negative "$T/cntn.json"
echo '{"modules": {"\\t": {"area": 1.0, "num_cells_by_type": {"sg13cmos5l_dfrbpq_1": "3"}}}}' > "$T/cnts.json"; expect_err k3-count-string "$T/cnts.json"
echo '{"modules": {"\\t": {"area": 1.0, "sequential_area": "x", "num_cells_by_type": {}}}}' > "$T/seqs.json"; expect_err k3-seqarea-string "$T/seqs.json"
# --liberty: cells with an ff group only inside a test_cell (with and without an argument list) are not flip-flops
cat > "$T/k3.lib" <<'LIB'
library (k3) {
  cell (myflop) {
    area : 20;
    ff (IQ, IQN) { next_state : "D"; clocked_on : "CLK"; }
    pin (D) { direction : input; }
    pin (CLK) { direction : input; }
    pin (Q) { direction : output; function : "IQ"; }
  }
  cell (scanwrap) {
    area : 7;
    pin (A) { direction : input; }
    pin (X) { direction : output; function : "A"; }
    test_cell {
      ff (IQ, IQN) { next_state : "A"; clocked_on : "A"; }
      pin (X) { direction : output; function : "IQ"; }
    }
  }
  cell (scanwrap2) {
    area : 7;
    pin (A) { direction : input; }
    pin (X) { direction : output; function : "A"; }
    test_cell () {
      latch (IQ, IQN) { enable : "A"; data_in : "A"; }
      ff (IQ, IQN) { next_state : "A"; clocked_on : "A"; }
    }
  }
  cell (mylatch) {
    area : 15;
    latch (IQ, IQN) { enable : "G"; data_in : "D"; }
    pin (D) { direction : input; }
    pin (G) { direction : input; }
    pin (Q) { direction : output; function : "IQ"; }
  }
  cell (sdff) {
    area : 25;
    pin (D) { direction : input; }
    ff (IQ, IQN) { next_state : "D"; clocked_on : "CLK"; }
    test_cell () { ff (IQ, IQN) { next_state : "D"; clocked_on : "CLK"; } }
  }
}
LIB
echo '{"modules": {"\\t": {"area": 77.0, "num_cells_by_type": {"myflop": 3, "scanwrap": 2, "scanwrap2": 4, "mylatch": 1, "sdff": 5}}}}' > "$T/libstat.json"
out=$(python3 "$SUT" "$T/libstat.json" --liberty "$T/k3.lib" 2>&1); rc=$?
if [ $rc = 0 ] && grep -qE '^SF S=77\.0000 F=8 L=1 seq_area=- macros=0 cells=15 ' <<<"$out"; then echo "PASS k3-liberty-nested"; ok=$((ok + 1))
else echo "FAIL k3-liberty-nested: rc=$rc want F=8 L=1 cells=15: $out"; wrong=$((wrong + 1)); fi
expect_err k3-liberty-missing "$T/libstat.json" --liberty "$T/nosuch.lib"
echo 'library (empty) { time_unit : "1ns"; }' > "$T/empty.lib"; expect_err k3-liberty-no-cell "$T/libstat.json" --liberty "$T/empty.lib"
echo 'cell (myflop) { ff (IQ, IQN) { next_state : "D"; } }' > "$T/nolib.lib"; expect_err k3-liberty-no-library "$T/libstat.json" --liberty "$T/nolib.lib"
# ---- K4 (2026-11-23, ruling 78; written before the fix): braces that do not pair make the liberty unreadable
# (contract in the sf.py header). k4-sl11 is role 丁's SL11 liberty (docs/plans/w4-ding5/cases_k5.py, byte for byte:
# the library group cut off inside a second cell); the others are role 乙's own.
printf '%s' 'library (k5h) {
  cell (c_ff) {
    area : 5;
    pin (D) { direction : input; } pin (C) { direction : input; } pin (Q) { direction : output; function : "IQ"; }
    ff (IQ, IQN) { next_state : "D"; clocked_on : "C"; }
  }
  cell (c_x) {
    area : 1;
' > "$T/sl11.lib"
echo '{"modules": {"\\t": {"area": 50.0, "num_cells_by_type": {"c_ff": 2}}}}' > "$T/sl11.json"
expect_err k4-sl11-truncated-in-library "$T/sl11.json" --liberty "$T/sl11.lib"
# a liberty of three flip-flop cells cut off in the second cell's pin list: before K4 F counted only the first (2 of 9)
cat > "$T/k4.lib" <<'LIB'
library (k4) {
  cell (f1) {
    ff (IQ, IQN) { next_state : "D"; clocked_on : "CLK"; }
    pin (Q) { direction : output; function : "IQ"; }
  }
  cell (f2) {
    pin (D) { direction : input; }
    ff (IQ, IQN) { next_state : "D"; clocked_on : "CLK"; }
  }
  cell (f3) {
    ff (IQ, IQN) { next_state : "D"; clocked_on : "CLK"; }
  }
}
LIB
echo '{"modules": {"\\t": {"area": 9.0, "num_cells_by_type": {"f1": 2, "f2": 3, "f3": 4}}}}' > "$T/k4.json"
out=$(python3 "$SUT" "$T/k4.json" --liberty "$T/k4.lib" 2>&1); rc=$?   # control: the whole file reads F=9
if [ $rc = 0 ] && grep -qE '^SF S=9\.0000 F=9 L=0 ' <<<"$out"; then echo "PASS k4-control-whole"; ok=$((ok + 1))
else echo "FAIL k4-control-whole: rc=$rc want F=9: $out"; wrong=$((wrong + 1)); fi
sed -n '1,7p' "$T/k4.lib" > "$T/k4cut.lib"
expect_err k4-truncated-in-pin "$T/k4.json" --liberty "$T/k4cut.lib"
# a '}' too many closes the library group after f1: f2 and f3 would fall outside it (F 2 of 9 before K4)
sed '5a }' "$T/k4.lib" > "$T/k4stray.lib"
[ "$(sed -n 6p "$T/k4stray.lib")" = "}" ] && [ "$(wc -l < "$T/k4stray.lib")" = 14 ] || { echo "FAIL k4-stray-close: fixture"; wrong=$((wrong + 1)); }
expect_err k4-stray-close "$T/k4.json" --liberty "$T/k4stray.lib"
# control: braces inside a quoted string and inside a comment do not count
cat > "$T/k4str.lib" <<'LIB'
library (k4s) {
  comment : "an open { brace and a } { in a string";
  /* a comment } with { braces } } */
  cell (f1) {
    ff (IQ, IQN) { next_state : "D"; clocked_on : "CLK"; }
  }
  cell (f2) { pin (A) { function : "{"; } ff (IQ, IQN) { next_state : "D"; clocked_on : "CLK"; } }
}
LIB
out=$(python3 "$SUT" "$T/k4.json" --liberty "$T/k4str.lib" 2>&1); rc=$?
if [ $rc = 0 ] && grep -qE '^SF S=9\.0000 F=5 L=0 ' <<<"$out"; then echo "PASS k4-control-braces-in-strings"; ok=$((ok + 1))
else echo "FAIL k4-control-braces-in-strings: rc=$rc want F=5: $out"; wrong=$((wrong + 1)); fi
echo "SF-TEST SUMMARY ok=$ok wrong=$wrong"
[ $wrong = 0 ]

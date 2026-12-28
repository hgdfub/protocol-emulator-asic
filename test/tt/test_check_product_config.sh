#!/usr/bin/env bash
# Tests for test/tt/check_product_config.py (W4-K step K1, 2026-11-21, written before the checker): the product
# tt/ files (info.yaml, harden/config.json, harden/protoemu.sdc, the wrapper and the generated chip in src/) must PASS;
# each stated bad copy (one defect each) must FAIL with its own reason. Fixtures are copies of tt/ and
# probe/sram/src/config.json of a commit (git archive), changed with sed/python in a temp directory.
# W4-K step K2 (2026-11-21, ruling 42): config.json and protoemu.sdc moved from tt/src to tt/harden (tt/src holds only
# the wrapper and protoemu_*.v, lint check 6 of test/rtl/in-image.sh); the staging scripts copy them into the staged
# project's src/. The fixtures follow the move (J and sdc-period edit tt/harden/); cases harden-in-src, sdc-in-src,
# old-layout and sdc-not-beside-config are new.
#   usage: tools/hostguard/hostguard.sh test/tt/test_check_product_config.sh [COMMIT|worktree]   (default worktree)
#   CHECK_UNDER_TEST=<path>  run against another copy of the checker
# K3 (2026-11-22, ruling 57; tightened): a FAIL case's pattern is looked for only in the checker's "FAIL <check>: ..."
# lines (before, anywhere in the output: case wrapper-instance's pattern 'wrapper' matched the NOTE PDN_CFG line, so a
# checker that missed the wrapper defect but failed elsewhere passed it; shown on docs/plans/w4-k/bad/
# check_product_config-bad2.py), and wrapper-instance names its check: 'wrapper instance core'.
# W6-F3 step 1 (2026-12-03, role 辛; W定5): the repository moved to 25 ns / 40 MHz (tt/harden/set_clock.py), and the three
# clock cases wrote the 40 MHz values as their defect, which made them no defect at all (measured, rc 0 PASS for each:
# docs/plans/w6-f3/raw/step1-suites-after-switch-before-test-fix-*.txt). Corrected inputs, the same one defect each and
# the same expected FAIL: clock-mismatch CLOCK_PERIOD 30, clock-hz clock_hz 33000000 (whatever it was), sdc-period
# create_clock -period 30.0: values that are neither product period, so the cases hold at 50 and at 40 MHz.
# Prints PASS/FAIL per case and "CONFIG-CHECK-TEST SUMMARY ok=N wrong=M"; exit 0 iff wrong=0.
set -uo pipefail
repo=$(cd "$(dirname "$0")/../.." && pwd)
SUT=${CHECK_UNDER_TEST:-$repo/test/tt/check_product_config.py}
src=${1:-worktree}
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
ok=0 wrong=0
fresh() {
  rm -rf "$T/c"; mkdir -p "$T/c/probe/sram/src"
  if [ "$src" = worktree ]; then
    cp -a "$repo/tt" "$T/c/tt"; cp "$repo/probe/sram/src/config.json" "$T/c/probe/sram/src/"
  else
    git -C "$repo" archive "$src" tt probe/sram/src/config.json | tar -x -C "$T/c" || exit 2
  fi
}
run() { python3 "$SUT" --tt "$T/c/tt" --probe-config "$T/c/probe/sram/src/config.json" 2>&1; }
expect() { # NAME WANT(PASS|FAIL) PATTERN
  local out rc; out=$(run); rc=$?
  local res; res=$(grep -E '^CONFIG-CHECK RESULT (PASS|FAIL)' <<<"$out" | tail -1 | awk '{print $3}')
  if [ "$2" = PASS ] && [ "$rc" = 0 ] && [ "$res" = PASS ]; then echo "PASS $1"; ok=$((ok + 1))
  elif [ "$2" = FAIL ] && [ "$rc" = 1 ] && [ "$res" = FAIL ] && grep -E '^FAIL ' <<<"$out" | grep -qE -- "$3"; then echo "PASS $1 (FAIL as required: $(grep -E '^FAIL ' <<<"$out" | grep -E -- "$3" | head -1 | cut -c1-100))"; ok=$((ok + 1))
  else echo "FAIL $1: rc=$rc result=${res:-none} want $2 /$3/"; echo "$out" | tail -6 | sed 's/^/     /'; wrong=$((wrong + 1)); fi
}
expect_err() { # NAME PATTERN: the checker cannot read its inputs (exit 2) and says why
  local out rc; out=$(run); rc=$?
  if [ "$rc" = 2 ] && grep -qE -- "$2" <<<"$out"; then echo "PASS $1 (exit 2 as required: $(grep -E -- "$2" <<<"$out" | head -1 | cut -c1-100))"; ok=$((ok + 1))
  else echo "FAIL $1: rc=$rc want 2 /$2/"; echo "$out" | tail -6 | sed 's/^/     /'; wrong=$((wrong + 1)); fi
}
J() { python3 - "$T/c/tt/harden/config.json" "$1" <<'EOF'
import json, sys
p, code = sys.argv[1], sys.argv[2]
c = json.load(open(p))
exec(code)
json.dump(c, open(p, "w"), indent=2)
EOF
}

fresh; expect good PASS ''
fresh; J 'c["MACROS"]["RM_IHPSG13_1P_256x16_c2_bm_bist"]["instances"]["core.prog_sram_1"]["location"][0] = 281.28'; expect macro-moved FAIL 'MACROS'
fresh; J 'c["MACROS"]["RM_IHPSG13_1P_512x16_c2_bm_bist"]["instances"]["core.rec_sram"]["orientation"] = "N"'; expect macro-orient FAIL 'MACROS'
fresh; J 'c["MACROS"]["RM_IHPSG13_1P_256x16_c2_bm_bist"]["instances"]["core.prog_sram_3"] = c["MACROS"]["RM_IHPSG13_1P_256x16_c2_bm_bist"]["instances"].pop("core.prog_sram_2")'; expect macro-renamed FAIL 'MACROS'
fresh; J 'c["FP_PDN_VOFFSET"] = 25.88'; expect strap-offset FAIL 'FP_PDN_VOFFSET'
fresh; J 'c["FP_OBSTRUCTIONS"] = c["FP_OBSTRUCTIONS"][:2]'; expect obstruction-missing FAIL 'FP_OBSTRUCTIONS'
fresh; J 'c["FP_MACRO_HORIZONTAL_HALO"] = 16.48'; expect halo FAIL 'FP_MACRO_HORIZONTAL_HALO'
fresh; J 'c["MAGIC_EXT_ABSTRACT_CELLS"] = []'; expect e2 FAIL 'MAGIC_EXT_ABSTRACT_CELLS'
fresh; J 'del c["SETUP_VIOLATION_CORNERS"]'; expect no-setup-corners FAIL 'SETUP_VIOLATION_CORNERS'
fresh; J 'c["SETUP_VIOLATION_CORNERS"] = ["*tt*"]'; expect setup-corners-typ FAIL 'SETUP_VIOLATION_CORNERS'
fresh; J 'c["CLOCK_PERIOD"] = 30'; expect clock-mismatch FAIL 'CLOCK_PERIOD'
fresh; J 'c["PNR_SDC_FILE"] = "dir::missing.sdc"'; expect sdc-missing FAIL 'PNR_SDC_FILE'
fresh; J 'del c["SIGNOFF_SDC_FILE"]'; expect sdc-signoff-unset FAIL 'SIGNOFF_SDC_FILE'
fresh; sed -i 's/^  tiles: "8x4"/  tiles: "6x4"/' "$T/c/tt/info.yaml"; expect tiles-6x4 FAIL 'tiles'
fresh; sed -i 's/^  top_module:  "tt_um_hgdfub_protoemu"/  top_module:  "tt_um_other"/' "$T/c/tt/info.yaml"; expect top-module FAIL 'top_module'
fresh; sed -i 's/^    - "protoemu_chip.v"/    - "protoemu_chip.v"\n    - "RM_IHPSG13_1P_256x16_c2_bm_bist.v"/' "$T/c/tt/info.yaml"; expect nl-view-listed FAIL 'source_files'
fresh; sed -i 's/^    - "protoemu_chip.v"/    - "protoemu_core.v"/' "$T/c/tt/info.yaml"; expect source-missing FAIL 'source_files'
fresh; sed -i 's/^\(  clock_hz: *\)[0-9][0-9]*/\133000000/' "$T/c/tt/info.yaml"; expect clock-hz FAIL 'clock_hz'
fresh; sed -i 's/  protoemu_chip core (/  protoemu_chip u_core (/' "$T/c/tt/src/tt_um_hgdfub_protoemu.v"; expect wrapper-instance FAIL 'wrapper instance core'
fresh; sed -i 's/^\(\s*\)prog_sram_2$/\1prog_sram_x/' "$T/c/tt/src/protoemu_chip.v"; expect chip-instance FAIL 'prog_sram_2'
fresh; sed -i 's/create_clock \[get_ports clk\] -name clk -period $clk_period/create_clock [get_ports clk] -name clk -period 30.0/' "$T/c/tt/harden/protoemu.sdc"; expect sdc-period FAIL 'SDC'
# K2 (ruling 42): the harden files live in tt/harden, never in tt/src
fresh; cp "$T/c/tt/harden/config.json" "$T/c/tt/src/"; expect harden-in-src FAIL 'harden files in tt/src'
fresh; cp "$T/c/tt/harden/protoemu.sdc" "$T/c/tt/src/other.sdc"; expect sdc-in-src FAIL 'harden files in tt/src'
fresh; mv "$T/c/tt/harden/config.json" "$T/c/tt/harden/protoemu.sdc" "$T/c/tt/src/"; expect_err old-layout 'harden/config.json'
fresh; mv "$T/c/tt/harden/protoemu.sdc" "$T/c/tt/src/"; expect sdc-not-beside-config FAIL 'PNR_SDC_FILE'
# W6-F1 N1 (2026-12-01, written before the checker change): PDN_CFG is the 8x4 product PDN script beside config.json
# (tt/harden/protoemu_pdn.tcl, generated by tt/harden/make_pdn.py), and its exact-count block is the 8x4 one: macros =
# the MACROS instance count, crossings = 8 per macro, 4 stripes per pin, 26 tall pairs (28.28 + 67.44n, n = 0..25).
fresh; J 'del c["PDN_CFG"]'; expect pdn-cfg-absent FAIL 'PDN_CFG'
fresh; J 'c["PDN_CFG"] = "dir::missing_pdn.tcl"'; expect pdn-cfg-missing-file FAIL 'PDN_CFG'
fresh; J 'c["PDN_CFG"] = "protoemu_pdn.tcl"'; expect pdn-cfg-not-dir FAIL 'PDN_CFG'
fresh; sed -i 's/^set ::pp_expect_tall_pairs 26 /set ::pp_expect_tall_pairs 19 /' "$T/c/tt/harden/protoemu_pdn.tcl"; expect pdn-6x4-pairs FAIL 'PDN_CFG'
fresh; sed -i 's/^set ::pp_expect_macros     4$/set ::pp_expect_macros     3/' "$T/c/tt/harden/protoemu_pdn.tcl"; expect pdn-macros FAIL 'PDN_CFG'
fresh; sed -i 's/^set ::pp_expect_crossings  32 /set ::pp_expect_crossings  24 /' "$T/c/tt/harden/protoemu_pdn.tcl"; expect pdn-crossings FAIL 'PDN_CFG'
fresh; sed -i 's/^set ::pp_expect_per_pin    4 /set ::pp_expect_per_pin    3 /' "$T/c/tt/harden/protoemu_pdn.tcl"; expect pdn-per-pin FAIL 'PDN_CFG'
fresh; sed -i '/^set ::pp_expect_tall_pairs/d' "$T/c/tt/harden/protoemu_pdn.tcl"; expect pdn-no-pairs-line FAIL 'PDN_CFG'
fresh; sed -i 's/^\(set ::pp_expect_tall_pairs 26 .*\)$/\1\nset ::pp_expect_tall_pairs 19/' "$T/c/tt/harden/protoemu_pdn.tcl"; expect pdn-pairs-twice FAIL 'PDN_CFG'
fresh; cp "$T/c/tt/harden/protoemu_pdn.tcl" "$T/c/tt/src/"; expect pdn-in-src FAIL 'harden files in tt/src'
echo "CONFIG-CHECK-TEST SUMMARY ok=$ok wrong=$wrong"
[ $wrong = 0 ]

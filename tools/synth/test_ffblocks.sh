#!/usr/bin/env bash
# Tests for tools/synth/ffblocks.py (W4-K step K1, 2026-11-21, written before the script): flip-flops of a yosys JSON
# netlist attributed to the RTL registers of the generated Verilog by the name of each flip-flop's Q net, each cell
# exactly once; registers whose bits have no flip-flop are "removed", a cell whose Q carries two register names is
# counted once under the first and the other is reported as merged.
#   usage: tools/hostguard/hostguard.sh tools/synth/test_ffblocks.sh
#   FFB_UNDER_TEST=<path>  run against another copy
# K3 (2026-11-22, ruling 57): cases k3-* for rules d and fsm (--yosys-log), written before the code; the cases above
# are unchanged.
# Prints PASS/FAIL per case and "FFB-TEST SUMMARY ok=N wrong=M"; exit 0 iff wrong=0.
set -uo pipefail
repo=$(cd "$(dirname "$0")/../.." && pwd)
SUT=${FFB_UNDER_TEST:-$repo/tools/synth/ffblocks.py}
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
ok=0 wrong=0
chk() { if grep -qE -- "$2" "$T/out.txt"; then echo "PASS $1"; ok=$((ok + 1)); else echo "FAIL $1: /$2/"; wrong=$((wrong + 1)); fi; }
cat > "$T/chip.v" <<'V'
module protoemu_chip (input clk);
    reg [2:0] u_boundary$core0_pc;
    reg u_boundary$core0_x;
    reg u_boundary$core0_y;
    reg [1:0] u_host_if$hif_bitc;
    reg chip_sync1;
endmodule
V
# bits: core0_pc 10 11 12; core0_x 20 (also named core0_y: merged); hif_bitc 30 31 (31 has no FF); chip_sync1 40;
# one FF on an unnamed net 50; one non-FF cell
cat > "$T/net.json" <<'J'
{ "modules": { "protoemu_chip": {
  "netnames": {
    "u_boundary$core0_pc": { "hide_name": 0, "bits": [10, 11, 12] },
    "u_boundary$core0_x": { "hide_name": 0, "bits": [20] },
    "u_boundary$core0_y": { "hide_name": 0, "bits": [20] },
    "u_boundary$core0_x_alias": { "hide_name": 0, "bits": [20] },
    "u_host_if$hif_bitc": { "hide_name": 0, "bits": [30, 31] },
    "chip_sync1": { "hide_name": 0, "bits": [40] },
    "$abc$123": { "hide_name": 1, "bits": [50] } },
  "cells": {
    "a": { "type": "sg13cmos5l_dfrbpq_1", "connections": { "D": [1], "CLK": [2], "RESET_B": [3], "Q": [10] } },
    "b": { "type": "sg13cmos5l_dfrbpq_1", "connections": { "D": [1], "CLK": [2], "RESET_B": [3], "Q": [11] } },
    "c": { "type": "sg13cmos5l_dfrbpq_1", "connections": { "D": [1], "CLK": [2], "RESET_B": [3], "Q": [12] } },
    "d": { "type": "sg13cmos5l_dfrbpq_1", "connections": { "D": [1], "CLK": [2], "RESET_B": [3], "Q": [20] } },
    "e": { "type": "sg13cmos5l_dfrbpq_1", "connections": { "D": [1], "CLK": [2], "RESET_B": [3], "Q": [30] } },
    "f": { "type": "sg13cmos5l_dfrbp_1", "connections": { "D": [1], "CLK": [2], "RESET_B": [3], "Q": [40], "Q_N": [41] } },
    "g": { "type": "sg13cmos5l_dfrbpq_1", "connections": { "D": [1], "CLK": [2], "RESET_B": [3], "Q": [50] } },
    "h": { "type": "sg13cmos5l_nand2_1", "connections": { "A": [10], "B": [20], "Y": [60] } } } } } }
J
python3 "$SUT" --verilog "$T/chip.v" --netlist "$T/net.json" > "$T/out.txt" 2>&1; rc=$?
cat "$T/out.txt" | sed 's/^/     | /'
if [ $rc = 0 ]; then echo "PASS rc0"; ok=$((ok + 1)); else echo "FAIL rc0: rc=$rc"; wrong=$((wrong + 1)); fi
chk reg-pc         '^REG u_boundary\$core0_pc rtl=3 ff=3 block=core0\.seq$'
chk reg-x          '^REG u_boundary\$core0_x rtl=1 ff=1 block=core0\.seq$'
chk merged-y       '^REG u_boundary\$core0_y rtl=1 ff=0 block=core0\.seq merged_into=u_boundary\$core0_x$'
chk removed-bitc   '^REG u_host_if\$hif_bitc rtl=2 ff=1 block=host_if$'
chk sync           '^REG chip_sync1 rtl=1 ff=1 block=input_sync$'
chk unnamed        '^UNATTRIBUTED 1 '
chk block-core0    '^BLOCK core0\.seq rtl=5 ff=4$'
chk total          '^FFBLOCKS TOTAL cells=7 attributed=6 unattributed=1 rtl_bits=8$'
chk check          '^FFBLOCKS CHECK OK'
# ---- K3 (2026-11-22, ruling 57; written before the code): rules d and fsm (contract: the ffblocks.py header).
# Fixture after the K2 netlist of P (docs/plans/w4-k/d4-draft.md section 3): a 3-bit state register re-encoded
# one-hot (4 bits, bit 0 of the reset state inverted by dfflegalize and its net left undriven), the original 3-bit
# register kept under a Hardcaml wire name with D = $0\R[2:0]$n, a 2-bit FSM re-encoded to 3 bits with bit 0 inverted;
# controls: a D net named $0\ of a name that is no RTL register, and a shift-register copy whose D carries a register's
# own name (neither is rule d).
cat > "$T/k3.v" <<'V'
module protoemu_chip (input clk);
    reg [2:0] u_boundary$core0_tx_ph;
    reg [1:0] u_boundary$core0_rx_ph;
    reg [1:0] u_boundary$core0_q;
    reg u_boundary$core1_sr;
endmodule
V
cat > "$T/k3.json" <<'J'
{ "modules": { "protoemu_chip": {
  "netnames": {
    "u_boundary$core0_tx_ph": { "hide_name": 0, "bits": [100, 101, 102, 103] },
    "_14731": { "hide_name": 0, "bits": [100] },
    "$abc$9$auto$ff.cc:792:flip_bits$5": { "hide_name": 1, "bits": [110] },
    "$abc$9$auto$rtlil.cc:3471:NotGate$7": { "hide_name": 1, "bits": [111] },
    "_365": { "hide_name": 0, "bits": [120, 121, 122] },
    "$0\\u_boundary$core0_tx_ph[2:0]$8892": { "hide_name": 1, "bits": [130, 131, 132] },
    "u_boundary$core0_rx_ph": { "hide_name": 0, "bits": [140, 141, 142] },
    "$abc$9$auto$ff.cc:792:flip_bits$11": { "hide_name": 1, "bits": [150] },
    "u_boundary$core0_q": { "hide_name": 0, "bits": [160, 161] },
    "$0\\u_boundary$core0_nosuch[0:0]$3": { "hide_name": 1, "bits": [170] },
    "u_boundary$core1_sr": { "hide_name": 0, "bits": [180] } },
  "cells": {
    "t1": { "type": "sg13cmos5l_dfrbpq_1", "connections": { "D": [1], "CLK": [2], "RESET_B": [3], "Q": [101] } },
    "t2": { "type": "sg13cmos5l_dfrbpq_1", "connections": { "D": [1], "CLK": [2], "RESET_B": [3], "Q": [102] } },
    "t3": { "type": "sg13cmos5l_dfrbpq_1", "connections": { "D": [1], "CLK": [2], "RESET_B": [3], "Q": [103] } },
    "tinv": { "type": "sg13cmos5l_dfrbpq_1", "connections": { "D": [111], "CLK": [2], "RESET_B": [3], "Q": [110] } },
    "c0": { "type": "sg13cmos5l_dfrbpq_1", "connections": { "D": [130], "CLK": [2], "RESET_B": [3], "Q": [120] } },
    "c1": { "type": "sg13cmos5l_dfrbpq_1", "connections": { "D": [131], "CLK": [2], "RESET_B": [3], "Q": [121] } },
    "c2": { "type": "sg13cmos5l_dfrbpq_1", "connections": { "D": [132], "CLK": [2], "RESET_B": [3], "Q": [122] } },
    "r1": { "type": "sg13cmos5l_dfrbpq_1", "connections": { "D": [1], "CLK": [2], "RESET_B": [3], "Q": [141] } },
    "r2": { "type": "sg13cmos5l_dfrbpq_1", "connections": { "D": [1], "CLK": [2], "RESET_B": [3], "Q": [142] } },
    "rinv": { "type": "sg13cmos5l_dfrbpq_1", "connections": { "D": [151], "CLK": [2], "RESET_B": [3], "Q": [150] } },
    "q0": { "type": "sg13cmos5l_dfrbpq_1", "connections": { "D": [1], "CLK": [2], "RESET_B": [3], "Q": [160] } },
    "q1": { "type": "sg13cmos5l_dfrbpq_1", "connections": { "D": [1], "CLK": [2], "RESET_B": [3], "Q": [161] } },
    "ns": { "type": "sg13cmos5l_dfrbpq_1", "connections": { "D": [170], "CLK": [2], "RESET_B": [3], "Q": [171] } },
    "sr": { "type": "sg13cmos5l_dfrbpq_1", "connections": { "D": [1], "CLK": [2], "RESET_B": [3], "Q": [180] } },
    "cp": { "type": "sg13cmos5l_dfrbpq_1", "connections": { "D": [180], "CLK": [2], "RESET_B": [3], "Q": [181] } },
    "n1": { "type": "sg13cmos5l_inv_1", "connections": { "A": [110], "Y": [190] } } } } } }
J
# the FSM report as yosys 0.69 writes it (route A log, docs/plans/w4-k/raw/redo-synA-20261122061555/out/P/yosys.log
# L3283-3925); _999 is no RTL register (ignored), its reset code would add a bit
cat > "$T/log1" <<'L'
4.9.2. Executing FSM_EXTRACT pass (extracting FSM from design).
Extracting FSM `\u_boundary$core0_tx_ph' from module `\protoemu_chip'.
  found $adff cell for state register: $procdff$14431
  root of input selection tree: $0\u_boundary$core0_tx_ph[2:0]$8892
  found reset state: 3'000 (from async reset)
  found ctrl input: \u_reset_sync$rs_sync
  transition:      3'011 14'110--0--00010- ->      3'110 6'110100
Extracting FSM `\u_boundary$core0_rx_ph' from module `\protoemu_chip'.
  found $adff cell for state register: $procdff$14531
  root of input selection tree: $0\u_boundary$core0_rx_ph[1:0]$8518
  found reset state: 2'00 (from async reset)
Extracting FSM `\_999' from module `\protoemu_chip'.
  found reset state: 2'01 (from async reset)

4.9.6. Executing FSM_RECODE pass (re-assigning FSM state encoding).
Recoding FSM `$fsm$\u_boundary$core0_tx_ph$15623' from module `\protoemu_chip' using `auto' encoding:
  mapping auto encoding to `one-hot` for this FSM.
  000 -> ---1
  100 -> --1-
  010 -> -1--
  110 -> 1---
Recoding FSM `$fsm$\u_boundary$core0_rx_ph$15628' from module `\protoemu_chip' using `auto' encoding:
  mapping auto encoding to `one-hot` for this FSM.
  00 -> --1
  10 -> -1-
  01 -> 1--
Recoding FSM `$fsm$\_999$15700' from module `\protoemu_chip' using `auto' encoding:
  mapping auto encoding to `one-hot` for this FSM.
  01 -> -1
  00 -> 1-

4.9.7. Executing FSM_INFO pass (dumping all available information on FSM cells).
L
k3() { # NAME WANT_RC ARGS...   (output in $T/out.txt)
  local name=$1 want=$2; shift 2
  python3 "$SUT" --verilog "$T/k3.v" --netlist "$T/k3.json" "$@" > "$T/out.txt" 2>&1; local rc=$?
  sed 's/^/     | /' "$T/out.txt"
  if [ "$rc" = "$want" ]; then echo "PASS $name-rc$want"; ok=$((ok + 1)); else echo "FAIL $name-rc$want: rc=$rc"; wrong=$((wrong + 1)); fi
}
nochk() { if grep -qE -- "$2" "$T/out.txt"; then echo "FAIL $1: /$2/ present"; wrong=$((wrong + 1)); else echo "PASS $1"; ok=$((ok + 1)); fi; }
k3 k3-log 0 --yosys-log "$T/log1"
chk k3-log-txph      '^REG u_boundary\$core0_tx_ph rtl=3 ff=7 block=core0\.seq$'
chk k3-log-rxph      '^REG u_boundary\$core0_rx_ph rtl=2 ff=3 block=core0\.seq$'
chk k3-log-q         '^REG u_boundary\$core0_q rtl=2 ff=2 block=core0\.seq$'
chk k3-log-sr        '^REG u_boundary\$core1_sr rtl=1 ff=1 block=core1\.seq$'
chk k3-log-via-tx    '^VIA u_boundary\$core0_tx_ph q=3 d=3 fsm=1$'
chk k3-log-via-rx    '^VIA u_boundary\$core0_rx_ph q=2 d=0 fsm=1$'
nochk k3-log-no-via-q '^VIA u_boundary\$core0_q '
chk k3-log-fsm-tx    '^FSM u_boundary\$core0_tx_ph width=4 reset=0001 inverted_bits=0$'
chk k3-log-fsm-rx    '^FSM u_boundary\$core0_rx_ph width=3 reset=001 inverted_bits=0$'
nochk k3-log-no-999  '^FSM _999'
chk k3-log-inv       '^FSM-INVERTED cells=2 bits=2 attributed=2$'
chk k3-log-unattr    '^UNATTRIBUTED 2 '
chk k3-log-vias      '^FFBLOCKS VIA q=8 d=3 fsm=2$'
chk k3-log-total     '^FFBLOCKS TOTAL cells=15 attributed=13 unattributed=2 rtl_bits=8$'
chk k3-log-check     '^FFBLOCKS CHECK OK'
# without the log: rule d still applies, the inverted cells stay unattributed
k3 k3-nolog 0
chk k3-nolog-txph    '^REG u_boundary\$core0_tx_ph rtl=3 ff=6 block=core0\.seq$'
chk k3-nolog-rxph    '^REG u_boundary\$core0_rx_ph rtl=2 ff=2 block=core0\.seq$'
chk k3-nolog-inv     '^FSM-INVERTED cells=2 bits=- attributed=0$'
chk k3-nolog-vias    '^FFBLOCKS VIA q=8 d=3 fsm=0$'
chk k3-nolog-total   '^FFBLOCKS TOTAL cells=15 attributed=11 unattributed=4 rtl_bits=8$'
# a reset-1 bit whose net is a flip-flop's Q is no inverted FSM bit (core0_q, bit 0 = q0's Q): same attribution
sed -e 's/^4\.9\.6\. Executing FSM_RECODE.*/Extracting FSM `\\u_boundary$core0_q'"'"' from module `\\protoemu_chip'"'"'.\n  found reset state: 2'"'"'01 (from async reset)\n&/' "$T/log1" > "$T/log2"
k3 k3-qbit 0 --yosys-log "$T/log2"
chk k3-qbit-fsm      '^FSM u_boundary\$core0_q width=2 reset=01 inverted_bits=-$'
chk k3-qbit-inv      '^FSM-INVERTED cells=2 bits=2 attributed=2$'
chk k3-qbit-total    '^FFBLOCKS TOTAL cells=15 attributed=13 unattributed=2 rtl_bits=8$'
# counts differ (tx_ph resets to state 100 -> code --1-: bit 1 is t1's Q, no inverted bit): MISMATCH, nothing by fsm
sed 's/found reset state: 3'"'"'000/found reset state: 3'"'"'100/' "$T/log1" > "$T/log3"
k3 k3-mismatch 0 --yosys-log "$T/log3"
chk k3-mismatch-fsm   '^FSM u_boundary\$core0_tx_ph width=4 reset=0010 inverted_bits=-$'
chk k3-mismatch-inv   '^FSM-INVERTED cells=2 bits=1 attributed=0 MISMATCH$'
chk k3-mismatch-txph  '^REG u_boundary\$core0_tx_ph rtl=3 ff=6 '
chk k3-mismatch-rxph  '^REG u_boundary\$core0_rx_ph rtl=2 ff=2 '
chk k3-mismatch-total '^FFBLOCKS TOTAL cells=15 attributed=11 unattributed=4 rtl_bits=8$'
# the code is wider than the netname (5 against 4 bits): no inverted bits for tx_ph -> MISMATCH
sed -e 's/  000 -> ---1/  000 -> ----1/' -e 's/  100 -> --1-/  100 -> ---1-/' -e 's/  010 -> -1--/  010 -> --1--/' -e 's/  110 -> 1---/  110 -> -1---/' "$T/log1" > "$T/log4"
k3 k3-width 0 --yosys-log "$T/log4"
chk k3-width-fsm      '^FSM u_boundary\$core0_tx_ph width=5 reset=00001 inverted_bits=- no_netname$'
chk k3-width-inv      '^FSM-INVERTED cells=2 bits=1 attributed=0 MISMATCH$'
# no FSM_RECODE lines for an FSM: the extracted code is kept (rx_ph 2'00: no inverted bit) -> bits 1 -> MISMATCH
awk '/^Recoding FSM `\$fsm\$\\u_boundary\$core0_rx_ph/ {skip = 1; next} skip && /^  / {next} {skip = 0; print}' "$T/log1" > "$T/log5"
k3 k3-norecode 0 --yosys-log "$T/log5"
chk k3-norecode-fsm   '^FSM u_boundary\$core0_rx_ph width=2 reset=00 inverted_bits=- no_netname$'
chk k3-norecode-inv   '^FSM-INVERTED cells=2 bits=1 attributed=0 MISMATCH$'
# an FSM register extracted twice in the report: ambiguous input
sed 's/^Extracting FSM `\\_999/Extracting FSM `\\u_boundary$core0_rx_ph/' "$T/log1" > "$T/log6"
k3 k3-twice 2 --yosys-log "$T/log6"
nochk k3-twice-nocheck '^FFBLOCKS CHECK OK'
# unreadable log
k3 k3-nolog-file 2 --yosys-log "$T/nosuch.log"
nochk k3-nolog-file-nocheck '^FFBLOCKS CHECK OK'
# an FSM register recoded twice in the report: ambiguous input
{ cat "$T/log1"; printf '%s\n' "Recoding FSM \`\$fsm\$\\u_boundary\$core0_tx_ph\$15999' from module \`\\protoemu_chip' using \`auto' encoding:" '  000 -> ---1'; } > "$T/log7"
k3 k3-recode-twice 2 --yosys-log "$T/log7"
nochk k3-recode-twice-nocheck '^FFBLOCKS CHECK OK'
# K3 (second contract amendment, 2026-11-22, before its code): rule d through the FSM report's "root of input
# selection tree" (the RA view: the kept copy's D net carries the Hardcaml wire _19226, no $0\ name; route A RA log
# docs/plans/w4-k/raw/redo-synA-20261122061555/out/RA/yosys.log L3181-3184)
sed -e 's/"\$0\\\\u_boundary\$core0_tx_ph\[2:0\]\$8892": { "hide_name": 1,/"_19226": { "hide_name": 0,/' "$T/k3.json" > "$T/k3r.json"
sed 's/^  root of input selection tree: \$0\\u_boundary\$core0_tx_ph\[2:0\]\$8892$/  root of input selection tree: \\_19226/' "$T/log1" > "$T/log1r"
if grep -q '"_19226"' "$T/k3r.json" && grep -q 'tree: \\_19226$' "$T/log1r"; then echo "PASS k3-root-fixture"; ok=$((ok + 1)); else echo "FAIL k3-root-fixture: sed did not apply"; wrong=$((wrong + 1)); fi
k3r() { local name=$1 want=$2; shift 2
  python3 "$SUT" --verilog "$T/k3.v" --netlist "$T/k3r.json" "$@" > "$T/out.txt" 2>&1; local rc=$?
  sed 's/^/     | /' "$T/out.txt"
  if [ "$rc" = "$want" ]; then echo "PASS $name-rc$want"; ok=$((ok + 1)); else echo "FAIL $name-rc$want: rc=$rc"; wrong=$((wrong + 1)); fi
}
k3r k3-root-log 0 --yosys-log "$T/log1r"
chk k3-root-log-txph  '^REG u_boundary\$core0_tx_ph rtl=3 ff=7 block=core0\.seq$'
chk k3-root-log-via   '^VIA u_boundary\$core0_tx_ph q=3 d=3 fsm=1$'
chk k3-root-log-total '^FFBLOCKS TOTAL cells=15 attributed=13 unattributed=2 rtl_bits=8$'
k3r k3-root-nolog 0
chk k3-root-nolog-txph  '^REG u_boundary\$core0_tx_ph rtl=3 ff=3 block=core0\.seq$'
chk k3-root-nolog-total '^FFBLOCKS TOTAL cells=15 attributed=8 unattributed=7 rtl_bits=8$'
# the report's root is another net: the copies stay unattributed (the $0\ form is gone from this netlist)
sed 's/tree: \\_19226$/tree: \\_77777/' "$T/log1r" > "$T/log1s"
k3r k3-root-other 0 --yosys-log "$T/log1s"
chk k3-root-other-txph  '^REG u_boundary\$core0_tx_ph rtl=3 ff=4 block=core0\.seq$'
chk k3-root-other-total '^FFBLOCKS TOTAL cells=15 attributed=10 unattributed=5 rtl_bits=8$'
echo "FFB-TEST SUMMARY ok=$ok wrong=$wrong"
[ $wrong = 0 ]

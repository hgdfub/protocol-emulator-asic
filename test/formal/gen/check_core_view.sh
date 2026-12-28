#!/usr/bin/env bash
# V-CORE smoke check (W7-P2; test/formal/README.md section 1.2), run INSIDE protoemu-hdl:w1-locked from the root of a
# staged tree:  bash test/formal/gen/check_core_view.sh OUT
# Builds gen_core.exe, writes OUT/protoemu_core_units.v, and has yosys (read, prep -flatten) assert that every stable
# monitor name of isa §3.14.8 exists for each core (core<i>_refetch, _issue, _stall, _retire, _trap, _halted, _pc; core0
# also _hold). Negative control: the same check on core3_issue (no core 3) must fail.
# Prints "CORE-VIEW OK|BAD <what>" and "CORE-VIEW SUMMARY ok=N bad=M"; exit 0 iff M = 0.
set -uo pipefail
O=${1:?usage: check_core_view.sh OUT}; mkdir -p "$O"
ok=0 bad=0
res() { if [ "$1" = 0 ]; then ok=$((ok + 1)); echo "CORE-VIEW OK  $2"; else bad=$((bad + 1)); echo "CORE-VIEW BAD $2"; fi; }
DUNE_CACHE=disabled dune build ./test/formal/gen/gen_core.exe > "$O/build.txt" 2>&1; res $? "dune build gen_core.exe"
./_build/default/test/formal/gen/gen_core.exe "$O" > "$O/gen.txt" 2>&1; res $? "gen_core.exe writes the view"
[ -s "$O/protoemu_core_units.v" ]; res $? "view non-empty: $(sha256sum "$O/protoemu_core_units.v" 2>/dev/null | cut -c1-16) $(wc -l < "$O/protoemu_core_units.v" 2>/dev/null) lines"
sel=""
for i in 0 1 2; do for n in refetch issue stall retire trap halted pc; do sel="$sel select -assert-min 1 w:core${i}_$n;"; done; done
sel="$sel select -assert-min 1 w:core0_hold;"
yosys -q -l "$O/names.log" -p "read_verilog $O/protoemu_core_units.v; prep -flatten -top protoemu_core_units;$sel stat" > /dev/null 2>&1
res $? "isa §3.14.8 names present after prep -flatten (22 selections)"
grep -E 'Number of (cells|wires|wire bits)|\$_?(a?dff|mem)' "$O/names.log" | head -n 8 | sed 's/^/      /'
yosys -q -p "read_verilog $O/protoemu_core_units.v; prep -flatten -top protoemu_core_units; select -assert-min 1 w:core3_issue" > "$O/neg.log" 2>&1
[ $? != 0 ] && grep -q 'selection contains 0 elements' "$O/neg.log"; res $? "negative control: core3_issue is not found (select fails)"
echo "CORE-VIEW SUMMARY ok=$ok bad=$bad"
[ $bad = 0 ]

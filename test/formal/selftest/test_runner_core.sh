#!/usr/bin/env bash
# Red-first runner check on V-CORE (W7-F1; test/formal/README.md section 1.2), run INSIDE protoemu-hdl:w1-locked from
# the root of a staged tree:   bash test/formal/selftest/test_runner_core.sh OUT
# Jobs VC_SELFTEST of test/formal/jobs_f1.py: vc_ok_bind_c0 / vc_ok_bind_c1 (the pin's view, core 0 and core 1) must be
# OK with the binding line "equal"; vc_wrong_view_extra_reg (a view built with the planted engine variant extra_reg, so
# not the pin's core) must be WRONG with reason BINDING; vc_wrong_core_index (a core-1 job whose props name u0_pc) must be
# WRONG with reason CORE-INDEX; vc_wrong_core3 (core 3 does not exist) must be WRONG with reason NAME
# (its bound names are not declared in the view).
# Prints "SELFTEST-CORE OK|BAD <what>" and "SELFTEST-CORE SUMMARY ok=N bad=M"; exit 0 iff M = 0.
set -uo pipefail
OUT=${1:?usage: test_runner_core.sh OUT}
mkdir -p "$OUT"
python3 test/formal/run_formal.py --root . --out "$OUT/run" vc_ok_bind_c0 vc_ok_bind_c1 vc_wrong_view_extra_reg \
  vc_wrong_core_index vc_wrong_core3 > "$OUT/runner.txt" 2>&1
rc=$?
sed 's/^/      /' "$OUT/runner.txt"
ok=0 bad=0
chk() { if [ "$1" = 1 ]; then ok=$((ok + 1)); echo "SELFTEST-CORE OK  $2"; else bad=$((bad + 1)); echo "SELFTEST-CORE BAD $2"; fi; }
for c in 0 1; do
  grep -qE "^FJOB vc_ok_bind_c$c expect=pass got=PASS OK$" "$OUT/runner.txt"; chk $((1 - $?)) "pin's view, core $c: OK"
done
n=$(awk '/^FJOB /{j=$2} /VIEW binding: 317 view registers .*: equal$/ && (j == "vc_ok_bind_c0" || j == "vc_ok_bind_c1") {k++} END {print k+0}' "$OUT/runner.txt"); [ "$n" = 2 ]; chk $((1 - $?)) "binding line 'equal' (317 registers) on both good jobs (got $n)"
grep -qE "^FJOB vc_wrong_view_extra_reg expect=pass got=BUILD-ERROR WRONG$" "$OUT/runner.txt"; chk $((1 - $?)) "view not the pin's: WRONG"
grep -qE "ValueError: BINDING: .*core0_eng_spare: view only" "$OUT/runner.txt"; chk $((1 - $?)) "reason BINDING names core0_eng_spare"
grep -qE "^FJOB vc_wrong_core_index expect=pass got=BUILD-ERROR WRONG$" "$OUT/runner.txt"; chk $((1 - $?)) "wrong core index: WRONG"
grep -qE "ValueError: CORE-INDEX: the job binds core 1 but its props name u0_pc" "$OUT/runner.txt"; chk $((1 - $?)) "reason CORE-INDEX names u0_pc"
grep -qE "^FJOB vc_wrong_core3 expect=pass got=(ERROR|BUILD-ERROR|NOSTATUS)[^ ]* WRONG$" "$OUT/runner.txt"; chk $((1 - $?)) "core 3: WRONG"
grep -qE "ValueError: NAME: bound names not declared in the view: .*(env3|u3)_" "$OUT/runner.txt"; chk $((1 - $?)) "reason NAME names a core-3 signal"
grep -qE "^FORMAL SUMMARY ok=2 wrong=3$" "$OUT/runner.txt"; chk $((1 - $?)) "runner summary ok=2 wrong=3"
[ "$rc" = 1 ]; chk $((1 - $?)) "runner exit 1 (got $rc)"
echo "SELFTEST-CORE SUMMARY ok=$ok bad=$bad"
[ $bad = 0 ]

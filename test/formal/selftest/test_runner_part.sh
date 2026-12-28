#!/usr/bin/env bash
# Red-first runner check on V-PART (W7-F4; test/formal/README.md section 14.1), run INSIDE protoemu-hdl:w1-locked from
# the root of a staged tree:   bash test/formal/selftest/test_runner_part.sh OUT
# Jobs SP_SELFTEST of test/formal/jobs_w7f4.py: sp_ok_shared (two copies of the pin, every pad and every cut register
# shared) must be OK; sp_wrong_unshared (the cut registers free per copy, so the masks differ) and sp_wrong_plant_b (copy b
# without the visibility rule) must FAIL @ST-EQ and be OK as expected failures; sp_wrong_view_extra_reg (a view with a
# register the pin lacks) and sp_wrong_bind (a @BIND to a name the pin lacks) must be WRONG with reason BINDING.
# Prints "SELFTEST-PART OK|BAD <what>" and "SELFTEST-PART SUMMARY ok=N bad=M"; exit 0 iff M = 0.
set -uo pipefail
OUT=${1:?usage: test_runner_part.sh OUT}
mkdir -p "$OUT"
python3 test/formal/run_formal.py --root . --out "$OUT/run" sp_ok_shared sp_wrong_unshared sp_wrong_plant_b \
  sp_wrong_view_extra_reg sp_wrong_bind > "$OUT/runner.txt" 2>&1
rc=$?
sed 's/^/      /' "$OUT/runner.txt"
ok=0 bad=0
chk() { if [ "$1" = 1 ]; then ok=$((ok + 1)); echo "SELFTEST-PART OK  $2"; else bad=$((bad + 1)); echo "SELFTEST-PART BAD $2"; fi; }
grep -qE "^FJOB sp_ok_shared expect=pass got=PASS OK$" "$OUT/runner.txt"; chk $((1 - $?)) "pin's view, shared cuts: PASS"
grep -qE "VIEW part top w7f4_st_top; copies a b; cut [0-9]+ u_boundary. registers to free values \(shared\)" "$OUT/runner.txt"; chk $((1 - $?)) "VIEW part line (shared)"
grep -qE "^FJOB sp_wrong_unshared expect=fail got=FAIL@w7f4_st_top.sv:[0-9]+ OK$" "$OUT/runner.txt"; chk $((1 - $?)) "per-copy cuts: @ST-EQ fails"
grep -qE "^FJOB sp_wrong_plant_b expect=fail got=FAIL@w7f4_st_top.sv:[0-9]+ OK$" "$OUT/runner.txt"; chk $((1 - $?)) "copy-b plant: @ST-EQ fails"
grep -qE "^FJOB sp_wrong_view_extra_reg expect=pass got=BUILD-ERROR WRONG$" "$OUT/runner.txt"; chk $((1 - $?)) "view not the pin's: WRONG"
grep -qE "ValueError: BINDING: copy a: the view's registers are not the pin's: w7f4_extra\[1\]: view only" "$OUT/runner.txt"; chk $((1 - $?)) "reason BINDING names w7f4_extra"
grep -qE "^FJOB sp_wrong_bind expect=pass got=BUILD-ERROR WRONG$" "$OUT/runner.txt"; chk $((1 - $?)) "bad @BIND: WRONG"
grep -qE "ValueError: BINDING: @BIND names do not bind to the product: a_bad: u_recorder.rec_no_such_reg not declared in the pin" "$OUT/runner.txt"; chk $((1 - $?)) "reason BINDING names rec_no_such_reg"
grep -qE "^FORMAL SUMMARY ok=3 wrong=2$" "$OUT/runner.txt"; chk $((1 - $?)) "runner summary ok=3 wrong=2"
[ "$rc" = 1 ]; chk $((1 - $?)) "runner exit 1 (got $rc)"
echo "SELFTEST-PART SUMMARY ok=$ok bad=$bad"
[ $bad = 0 ]

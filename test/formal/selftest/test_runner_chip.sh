#!/usr/bin/env bash
# Red-first runner check on the chip view (W7-P2; test/formal/README.md section 6), run INSIDE protoemu-hdl:w1-locked
# from the root of a staged tree:   bash test/formal/selftest/test_runner_chip.sh OUT
# Job stc_wrong_start_past_violation (test/formal/jobs.py STC_JOBS) starts from a state whose building simulation already
# fails an assertion; the runner must print "FJOB stc_wrong_start_past_violation ... WRONG" with the reason "SIM", and
# exit 1. Prints "SELFTEST-CHIP OK|BAD <what>" and "SELFTEST-CHIP SUMMARY ok=N bad=M"; exit 0 iff M = 0.
set -uo pipefail
OUT=${1:?usage: test_runner_chip.sh OUT}
mkdir -p "$OUT"
python3 test/formal/run_formal.py --root . --out "$OUT/run" stc_wrong_start_past_violation > "$OUT/runner.txt" 2>&1
rc=$?
sed 's/^/      /' "$OUT/runner.txt"
ok=0 bad=0
chk() { if [ "$1" = 1 ]; then ok=$((ok + 1)); echo "SELFTEST-CHIP OK  $2"; else bad=$((bad + 1)); echo "SELFTEST-CHIP BAD $2"; fi; }
grep -qE "^FJOB stc_wrong_start_past_violation expect=fail got=[^ ]+ WRONG$" "$OUT/runner.txt"; chk $((1 - $?)) "start past a violation: WRONG required"
grep -qE "\| SIM: " "$OUT/runner.txt"; chk $((1 - $?)) "reason SIM printed"
[ "$rc" = 1 ]; chk $((1 - $?)) "runner exit 1 (got $rc)"
echo "SELFTEST-CHIP SUMMARY ok=$ok bad=$bad"
[ $bad = 0 ]

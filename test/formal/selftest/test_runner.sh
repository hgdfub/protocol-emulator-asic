#!/usr/bin/env bash
# Red-first test of test/formal/run_formal.py (W7-P2 step 2; test/formal/README.md section 6), run INSIDE
# protoemu-hdl:w1-locked from the root of a staged tree:   bash test/formal/selftest/test_runner.sh OUT
# The runner runs the jobs of group "selftest" (test/formal/jobs.py) on selftest/st_design.v. Jobs named st_ok_* declare
# the right outcome and must print "FJOB <job> ... OK"; jobs named st_wrong_* declare a wrong outcome (or break a rule:
# unpaired assume, untagged failure, induction not closed, depth too short) and must print "FJOB <job> ... WRONG"; the
# runner must end with "FORMAL SUMMARY ok=<#ok> wrong=<#wrong>" and exit 1 (some job WRONG). W7-M1 added the capacity
# probe outcome (measure) and the cell counts; W7-F2 round 2 the job's SBY options (opts: cover_assert, vcd).
# Prints "SELFTEST OK|BAD <what>" per check and "SELFTEST SUMMARY ok=N bad=M"; exit 0 iff M = 0.
set -uo pipefail
OUT=${1:?usage: test_runner.sh OUT}
mkdir -p "$OUT"
OKJ="st_ok_bmc_pass st_ok_prove_pass st_ok_pdr_pass st_ok_bmc_fail st_ok_cover st_ok_measure st_ok_cover_assert st_ok_cover_novcd"
BADJ="st_wrong_pass_is_fail st_wrong_fail_is_pass st_wrong_fail_tag st_wrong_cover_unreached st_wrong_unpaired st_wrong_induction st_wrong_bmc_short st_wrong_measure_assert"
python3 test/formal/run_formal.py --root . --out "$OUT/run" $OKJ $BADJ > "$OUT/runner.txt" 2>&1
rc=$?
sed 's/^/      /' "$OUT/runner.txt"
ok=0 bad=0
chk() { if [ "$1" = 1 ]; then ok=$((ok + 1)); echo "SELFTEST OK  $2"; else bad=$((bad + 1)); echo "SELFTEST BAD $2"; fi; }
for j in $OKJ; do
  grep -qE "^FJOB $j expect=[a-z]+ got=[^ ]+ OK$" "$OUT/runner.txt"; chk $((1 - $?)) "$j: OK required"
done
for j in $BADJ; do
  grep -qE "^FJOB $j expect=[a-z]+ got=[^ ]+ WRONG$" "$OUT/runner.txt"; chk $((1 - $?)) "$j: WRONG required"
done
nok=$(echo $OKJ | wc -w) nbad=$(echo $BADJ | wc -w)
grep -qx "FORMAL SUMMARY ok=$nok wrong=$nbad" "$OUT/runner.txt"; chk $((1 - $?)) "summary line ok=$nok wrong=$nbad"
[ "$rc" = 1 ]; chk $((1 - $?)) "runner exit 1 with WRONG jobs (got $rc)"
# W7-M1 (P6 review F8): every job prints the number of assert, assume and cover cells yosys keeps after prep
grep -A1 -E "^FJOB st_ok_bmc_pass " "$OUT/runner.txt" | grep -qE "cells_assert=1 cells_assume=1 cells_cover=0"; chk $((1 - $?)) "cell counts printed (st_ok_bmc_pass: 1 assert, 1 assume, 0 cover)"
# W7-F2 round 2: the job's SBY options reach the .sby file and SBY: with "cover_assert on" SBY keeps the assertions in
# the cover job's model (its model/design_prep.il has $assert cells; st_ok_cover without the option has none);
# with "vcd off" no VCD trace is written
ncells() { local f=$OUT/run/$1/$1/model/design_prep.il; if [ -f "$f" ]; then grep -cE '^ *cell \$(assert|check) ' "$f"; else echo none; fi; }
grep -qx "cover_assert on" "$OUT/run/st_ok_cover_assert/st_ok_cover_assert.sby"; chk $((1 - $?)) "st_ok_cover_assert: 'cover_assert on' in its .sby"
na=$(ncells st_ok_cover_assert) nc=$(ncells st_ok_cover)
[ "$na" != none ] && [ "$na" -ge 1 ]; chk $((1 - $?)) "st_ok_cover_assert: assert cells in SBY's model with cover_assert on (got $na)"
[ "$nc" = 0 ]; chk $((1 - $?)) "st_ok_cover: no assert cell in SBY's model without the option (control; got $nc)"
grep -qx "vcd off" "$OUT/run/st_ok_cover_novcd/st_ok_cover_novcd.sby"; chk $((1 - $?)) "st_ok_cover_novcd: 'vcd off' in its .sby"
grep -A1 -E "^FJOB st_ok_cover_novcd " "$OUT/runner.txt" | grep -qE " traces=0 "; chk $((1 - $?)) "st_ok_cover_novcd: traces=0 (no VCD with vcd off)"
grep -A1 -E "^FJOB st_ok_cover " "$OUT/runner.txt" | grep -qE " traces=[1-9]"; chk $((1 - $?)) "st_ok_cover: traces written by default (control of the traces=0 check)"
# usage error: unknown job -> exit 2
python3 test/formal/run_formal.py --root . --out "$OUT/run2" no_such_job > "$OUT/usage.txt" 2>&1
rc2=$?
[ "$rc2" = 2 ]; chk $((1 - $?)) "unknown job is a usage error, exit 2 (got $rc2)"
echo "SELFTEST SUMMARY ok=$ok bad=$bad"
[ $bad = 0 ]

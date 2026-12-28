#!/bin/bash
# In-container entry for W3-P (the pre-registered defect on the reference model), run through env/remote/bm-run.sh in
# protoemu-judge:w3 from a tree staged with
#   git archive <commit> dune-project model/dune-project model/src tools/modelrun tools/asm hw/isa test/judges \
#     test/proto_model test/predefect test/vendor/cocotbext-i2c probe/judges/i2c-defect fw/i2c fw/host
# usage: bash test/predefect/run_bm.sh COMMIT OUT
set -u
commit=$1 out=$2
TS() { date -u '+utc %Y-%m-%d %H:%M:%S'; }
echo "commit $commit (tree staged by git archive)"
echo "== start $(TS)"
export PYTHONDONTWRITEBYTECODE=1
F='Cache directories|disabling|^cache$|Hint: Make sure|can be created'
dune build tools/asm/pasm.exe tools/modelrun/modelrun_cli.exe 2>&1 | grep -v -E "$F"; echo "dune exit=${PIPESTATUS[0]}"
rc=0
echo "== unit ($(TS))"
python3 -B test/predefect/tests/test_predefect.py 2>&1 | tail -3; r=${PIPESTATUS[0]}; echo "test_predefect rc=$r"; [ $r = 0 ] || rc=1
python3 -B test/predefect/tests/mutants_predefect.py; r=$?; echo "mutants_predefect rc=$r"; [ $r = 0 ] || rc=1
echo "== W3-P runs ($(TS))"
python3 -B test/predefect/run_predefect.py --master-fw fw/i2c/i2c_master.s --out "$out/w3p"; r=$?
echo "run_predefect rc=$r ($(TS))"; [ $r = 0 ] || rc=1
echo "== end $(TS) rc=$rc"
exit $rc

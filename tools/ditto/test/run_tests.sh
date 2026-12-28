#!/bin/bash
# In-container test entry of tools/ditto (W3 WP8a), run through env/remote/bm-run.sh from a tree staged with
#   git archive <commit> dune-project model/dune-project model/src tools/modelrun tools/ditto
# usage: bash tools/ditto/test/run_tests.sh   (from the stage root)
set -u
export PYTHONDONTWRITEBYTECODE=1
echo "utc $(date -u +%FT%TZ)"
echo "== dune build @tools/ditto/test/runtest (OCaml: Q/MISR, decoder, replay, driver, end-to-end, red cases)"
dune build @tools/ditto/test/runtest 2>&1 | grep -v -E "Cache directories|disabling|^cache$|Hint: Make sure"
r1=${PIPESTATUS[0]}
echo "dune exit=$r1"
echo "== python3 tools/ditto/test/test_encode.py (encoder, chain model, design ID)"
python3 tools/ditto/test/test_encode.py
r2=$?
echo "python exit=$r2"
echo "== end $(date -u +%FT%TZ)"
[ "$r1" = 0 ] && [ "$r2" = 0 ]

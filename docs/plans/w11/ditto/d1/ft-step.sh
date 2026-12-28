#!/usr/bin/env bash
# W11-DITTO-D1, the last step of run-d1.sh: the tape with the anomaly becomes a regression test (freeze-test,
# docs/specs/tape.md 13.6).
# usage (root of the prepared work copy): PLANT=[tape] bash docs/plans/w11/ditto/d1/ft-step.sh FT_CLI_EXE TAPE REG OUT
# freeze-test writes the dune expect test into ./d1-freeze-test/ (inside the dune workspace; the two files of an
# earlier run of this script are removed first), "dune runtest" runs it, the generated files are copied to OUT as
# *.txt. With PLANT=tape the tool is given a copy of the tape in which one checkpoint bit is inverted (checkpoint 2,
# MISR bit 0): it must refuse, and the step is then RED. Exit 0 iff a test was written and is green.
set -euo pipefail
FT=$1 TAPE=$2 REG=$3 OUT=$4
GEN=d1-freeze-test
NAME=d1_ta
if [ -d "$GEN" ]; then rm -f "$GEN/dune" "$GEN/ft_$NAME.ml"; rmdir "$GEN"; fi
T=$TAPE
if [ "${PLANT:-}" = tape ]; then
  T=$OUT/tape-one-bit.words
  python3 -I - "$TAPE" "$T" <<'PY'
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, "tools/ditto/ft")
import calibrate as C
w = C.read_words(sys.argv[1])
C.write_words(sys.argv[2], C.flip_cp_bit(w, 2, 0))
PY
  echo "D1 freeze-test PLANT: the tape given to freeze-test has MISR bit 0 of checkpoint 2 inverted ($T)"
fi
rc=0
"$FT" freeze-test "$T" --registry "$REG" --name "$NAME" --out "$GEN" > "$OUT/freeze-test.txt" 2>&1 || rc=$?
sed 's/^/D1 freeze-test: /' "$OUT/freeze-test.txt"
if [ "$rc" != 0 ] || [ ! -f "$GEN/ft_$NAME.ml" ]; then echo "D1 freeze-test: RED: no test was written (exit $rc)"; exit 1; fi
cp "$GEN/dune" "$OUT/freeze-test-dune.txt"
cp "$GEN/ft_$NAME.ml" "$OUT/freeze-test-ft_$NAME.ml.txt"
rc=0
dune runtest --root . --force "$GEN" > "$OUT/freeze-test-runtest.txt" 2>&1 || rc=$?
if [ "$rc" != 0 ]; then
  tail -20 "$OUT/freeze-test-runtest.txt"
  echo "D1 freeze-test: RED: the generated test fails (dune runtest $GEN: exit $rc)"; exit 1
fi
echo "D1 freeze-test: the generated test $GEN/ft_$NAME.ml is green (dune runtest $GEN: exit 0); its expected text: $(grep -o '\[%expect {| [^|]* |}\]' "$GEN/ft_$NAME.ml")"

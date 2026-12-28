#!/usr/bin/env bash
# isa §5.2 regeneration check (hw/README.md section 12; isa §5.9): (a) the two §5.2 tables regenerated from
# hw/isa equal the committed ones byte by byte, (b) check511.exe (the §5.11 checks on the module) passes,
# (c) the golden-table test hw/isa/test passes.
#   usage: bash test/isa/regen52.sh SRC_ROOT OUT_DIR      (SRC_ROOT: dune-project, hw/isa, test/isa,
#          docs/specs/isa.md). Exit 0 = REGEN52 RESULT PASS, 1 = FAIL, 2 = usage. Builds in SRC_ROOT with
#          DUNE_CACHE=disabled.
set -uo pipefail
usage() { echo "usage: bash test/isa/regen52.sh SRC_ROOT OUT_DIR" >&2; exit 2; }
[ $# -eq 2 ] || usage
[ -d "$1" ] || usage
SRC=$(cd "$1" && pwd)
mkdir -p "$2" || usage
OUTD=$(cd "$2" && pwd)
export DUNE_CACHE=disabled
fails=0
fail() { fails=$((fails + 1)); echo "REGEN52 FAIL $*"; }
pass() { echo "REGEN52 PASS $*"; }
for p in dune-project hw/isa test/isa docs/specs/isa.md; do
  [ -e "$SRC/$p" ] || { fail "a: $p missing in $SRC"; echo "REGEN52 RESULT FAIL"; exit 1; }
done
if ! (cd "$SRC" && dune build ./test/isa/render52.exe ./test/isa/check511.exe ./hw/isa/test/test_encoding.exe) \
     > "$OUTD/build.txt" 2>&1; then
  sed 's/^/  build: /' "$OUTD/build.txt" | tail -n 30
  fail "a: build failed (render52, check511, test_encoding)"
  echo "REGEN52 RESULT FAIL"; exit 1
fi
B=$SRC/_build/default
# (a) regeneration
if ! "$B/test/isa/render52.exe" > "$OUTD/regenerated.md" 2> "$OUTD/render52.err"; then
  fail "a: render52.exe failed: $(head -n 3 "$OUTD/render52.err" | tr '\n' ' ')"
else
  awk '
    /^### 5\.2 Bitmap table$/ { in52 = 1; next }
    in52 && /^### / { exit }
    in52 && /^\|/ { if (!intable) { t++; intable = 1 } ; if (t <= 2) print; next }
    in52 { if (intable && t == 1) print ""; intable = 0 }
  ' "$SRC/docs/specs/isa.md" > "$OUTD/committed.md"
  ncom=$(grep -c '^|' "$OUTD/committed.md")
  if [ "$ncom" -eq 0 ]; then
    fail "a: no table found after '### 5.2 Bitmap table' in docs/specs/isa.md"
  elif cmp -s "$OUTD/committed.md" "$OUTD/regenerated.md"; then
    pass "a: regenerated isa 5.2 tables equal the committed ones ($(grep -c '^|' "$OUTD/regenerated.md") table lines, 2 tables)"
  else
    first=$(cmp "$OUTD/committed.md" "$OUTD/regenerated.md" 2>&1 | sed -n 's/.* line \([0-9]*\).*/\1/p' | head -n 1)
    if [ -z "$first" ]; then first=$(( $(wc -l < "$OUTD/committed.md") < $(wc -l < "$OUTD/regenerated.md") ? $(wc -l < "$OUTD/committed.md") + 1 : $(wc -l < "$OUTD/regenerated.md") + 1 )); fi
    fail "a: line $first of the tables differs: committed '$(sed -n "${first}p" "$OUTD/committed.md")' regenerated '$(sed -n "${first}p" "$OUTD/regenerated.md")' ($(diff "$OUTD/committed.md" "$OUTD/regenerated.md" | grep -c '^[<>]') differing lines)"
  fi
fi
# (b) the isa 5.11 checks on the module
"$B/test/isa/check511.exe" > "$OUTD/check511.txt" 2>&1
rc=$?
if [ $rc -eq 0 ] && [ "$(tail -n 1 "$OUTD/check511.txt")" = "CHECK511 RESULT PASS" ]; then
  pass "b: check511 ($(grep -c '^CHECK511 PASS' "$OUTD/check511.txt") checks)"
else
  fail "b: check511 rc=$rc: $(grep -m 3 '^CHECK511 FAIL\|exception' "$OUTD/check511.txt" | tr '\n' ';' | cut -c1-400) $(tail -n 1 "$OUTD/check511.txt")"
fi
# (c) the golden-table test, run from its own directory (it reads golden_tw8.rle, golden_tw7.rle)
(cd "$SRC/hw/isa/test" && "$B/hw/isa/test/test_encoding.exe") > "$OUTD/golden.txt" 2>&1
rc=$?
if [ $rc -eq 0 ] && [ "$(tail -n 1 "$OUTD/golden.txt")" = "ALL PASS (0 failures)" ]; then
  pass "c: hw/isa golden test: $(tail -n 1 "$OUTD/golden.txt")"
else
  fail "c: hw/isa golden test rc=$rc: $(grep -m 3 '^FAIL' "$OUTD/golden.txt" | tr '\n' ';' | cut -c1-300) $(tail -n 1 "$OUTD/golden.txt")"
fi
if [ $fails -eq 0 ]; then echo "REGEN52 RESULT PASS"; exit 0; fi
echo "REGEN52 RESULT FAIL"; exit 1

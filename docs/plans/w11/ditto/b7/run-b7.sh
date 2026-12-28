#!/bin/bash
# Demonstration "a defect in someone else's code, predicted before the run and located by the shadow" (W11-DITTO
# B7). Run inside the HDL image (built from env/hdl), from the root of a checkout of this repository:
#     bash docs/plans/w11/ditto/b7/run-b7.sh [--other-image] [OUTDIR]
# It copies the sources it needs to a scratch directory (nothing is written into the checkout; the design ID goes
# into the copy's hw/), builds the assembler, the reference model and the replay tools there, and runs
# docs/plans/w11/ditto/b7/b7s2-incont.sh on the two committed passive recordings (docs/plans/w11/ditto/b7/rec/):
#   build, session   the SHADOW build of fw/i2c/i2c_master.s (one added line, the diff printed) and the host
#                    session that loads and starts it in SHADOW, the same operations in the same cycles three ways
#   offline          the passive tapes replayed on the Hardcaml source of the chip with that session
#   model            the reference model on the same recordings with that session
#   chip             the session in the RTL simulation of the chip (Icarus, the record bench), recorded and replayed
#   red              the comparison fails when one expected field is changed or the control is given as the defect
#   table            every field of docs/plans/w11/ditto/b7/EXPECT.txt against what the six runs showed
# Last line: 'B7 SUMMARY runs=6 pass=P fail=F checks_ok=K checks_wrong=M seconds=S verdict=PASS|FAIL'; exit 0 iff PASS.
# When a check is wrong the line names it before the verdict: '... seconds=S wrong_checks=NAME,NAME verdict=FAIL'.
# The program image (after B9, A2, 2026-12-23): the numbers of the page belong to the image of the recorded receipt.
# If the SHADOW build of this checkout is another image (fw/i2c/i2c_master.s changed), the check 'image' is wrong
# and the run is red. --other-image makes such a run all the same; its last line then reads
# '... verdict=PASS; the program image is not the recorded one (asked for by --other-image): the numbers of the
# page do not apply to this run', which is not the line of a pass of the demonstration.
# OUTDIR (default: a new directory under the scratch directory, named at the end) gets console.txt, table.md and the
# observation, comparison and row files of the six runs.
set -uo pipefail
B7=docs/plans/w11/ditto/b7
[ -f "$B7/run-b7.sh" ] && [ -d hw ] || { echo "run-b7: run me from the root of the repository" >&2; exit 2; }
OUT=; OTHER=
for a in "$@"; do
  case "$a" in
    --other-image) OTHER=yes ;;
    -*) echo "run-b7: unknown option $a (usage: run-b7.sh [--other-image] [OUTDIR])" >&2; exit 2 ;;
    *) [ -z "$OUT" ] || { echo "run-b7: two output directories given ($OUT, $a)" >&2; exit 2; }; OUT=$a ;;
  esac
done
export PYTHONDONTWRITEBYTECODE=1 DUNE_CACHE=disabled
# the records of the on-chip runs carry the commit they were made from (the record bench's verdict.py asks for 40 hex
# digits): the checkout's HEAD, or forty zeros where this is not a git checkout
COMMIT=$(git rev-parse HEAD 2>/dev/null)
case "$COMMIT" in *[!0-9a-f]*|"") COMMIT=0000000000000000000000000000000000000000;; esac
[ ${#COMMIT} = 40 ] || COMMIT=0000000000000000000000000000000000000000
WORK=$(mktemp -d "${TMPDIR:-/tmp}/b7-XXXXXX") || exit 2
for p in dune-project model/dune-project model/src tools/modelrun tools/ditto tools/asm tools/design-id hw fw/i2c fw/host \
         tt/src test/models test/rec test/host test/judges test/proto_model test/predefect \
         docs/plans/w7-a3/registry.txt docs/plans/w7-a3/P \
         docs/plans/w4-ev9/raw/w4ev9-g-20261123072214/res/w3p/fetched/out/w3p/w3p/build/i2c_master_shadow \
         "$B7/EXPECT.txt" "$B7/WAYKEYS.txt" "$B7/FIRST-SHADOW.txt" "$B7/rec" "$B7/b7s2-incont.sh" "$B7/b7rec.py" "$B7/b7session.py" "$B7/b7build.py" "$B7/b7obs.py" \
         "$B7/b7cmp.py" "$B7/b7table.py"; do
  mkdir -p "$WORK/src/$(dirname "$p")" && cp -R "$p" "$WORK/src/$p" || { echo "run-b7: cannot copy $p" >&2; exit 2; }
done
rm -rf "$WORK/src/_build"
[ -n "$OUT" ] || OUT=$WORK/out
mkdir -p "$OUT" && OUT=$(cd "$OUT" && pwd) || exit 2
cd "$WORK/src" || exit 2
t0=$(date +%s)
echo "run-b7: running in $WORK/src (build, then six runs; a few minutes)"
B7RUN=reader B7_OTHER_IMAGE=$OTHER bash "$B7/b7s2-incont.sh" "$COMMIT" id tools build session dry offline model chip red table > "$OUT/console.txt" 2>&1
grep -E '^(B7BUILD DIFF [+-][^+-]|B7CHECK|B7IMAGE|B7CMP SUMMARY)' "$OUT/console.txt" | cut -c1-260
for d in obs cmp rows; do [ -d "out/b7s2/$d" ] && cp -R "out/b7s2/$d" "$OUT/"; done
[ -f out/b7s2/table.md ] && cp out/b7s2/table.md out/b7s2/page-table.md "$OUT/" && cat "$OUT/table.md" "$OUT/page-table.md"
s=$(grep '^B7S2 SUMMARY' "$OUT/console.txt" | tail -1)
t=$(grep '^B7TABLE runs=' "$OUT/table.md" 2>/dev/null | tail -1)
okc=$(echo "$s" | sed -n 's/^B7S2 SUMMARY ok=\([0-9]*\) wrong=\([0-9]*\) .*/\1/p')
wrc=$(echo "$s" | sed -n 's/^B7S2 SUMMARY ok=\([0-9]*\) wrong=\([0-9]*\) .*/\2/p')
runs=$(echo "$t" | sed -n 's/^B7TABLE runs=\([0-9]*\) pass=\([0-9]*\) fail=\([0-9]*\) .*/\1/p')
pass=$(echo "$t" | sed -n 's/^B7TABLE runs=\([0-9]*\) pass=\([0-9]*\) fail=\([0-9]*\) .*/\2/p')
fail=$(echo "$t" | sed -n 's/^B7TABLE runs=\([0-9]*\) pass=\([0-9]*\) fail=\([0-9]*\) .*/\3/p')
v=FAIL
[ "${runs:-0}" = 6 ] && [ "${pass:-0}" = 6 ] && [ "${fail:-1}" = 0 ] && [ -n "$okc" ] && [ "${wrc:-1}" = 0 ] && v=PASS
echo "run-b7: outputs in $OUT"
wn=$(grep '^B7CHECK wrong ' "$OUT/console.txt" | sed 's/^B7CHECK wrong \([^:]*\):.*/\1/' | paste -sd, -)
said=
[ $v = PASS ] && grep -q '^B7IMAGE other: ' "$OUT/console.txt" && said="; the program image is not the recorded one (asked for by --other-image): the numbers of the page do not apply to this run"
echo "B7 SUMMARY runs=${runs:-0} pass=${pass:-0} fail=${fail:-?} checks_ok=${okc:-0} checks_wrong=${wrc:-?} seconds=$(( $(date +%s) - t0 ))${wn:+ wrong_checks=$wn} verdict=$v$said"
[ $v = PASS ]

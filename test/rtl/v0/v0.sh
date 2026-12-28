#!/usr/bin/env bash
# V0 (design v1 6.3; tape.md 7 L865): the Verilog regenerated from the Hardcaml sources in a clean tree is
# byte-identical to the committed Verilog in tt/src/. Contract (hw/README.md section 5):
#   usage: v0.sh SRC_ROOT
#     SRC_ROOT holds dune-project, hw/ (the generator hw/gen and everything it links) and tt/src/.
#   Steps: copy SRC_ROOT/dune-project and SRC_ROOT/hw into a fresh empty directory (no _build, nothing
#   else); `dune build ./hw/gen/gen.exe` there with DUNE_CACHE=disabled; `gen.exe product OUT` into a
#   fresh empty OUT; compare.
#   PASS iff the set of file names written to OUT equals the set of committed generated files
#   SRC_ROOT/tt/src/protoemu_*.v (hand-written files in tt/src are never named protoemu_*.v), and every
#   pair is byte-identical (cmp). A build or generator failure is a FAIL, never a PASS.
#   Output: "V0 PASS files=N" plus one "V0 sha256 <hash> <name>" per file, exit 0;
#           "V0 FAIL <reason>" lines, exit 1; usage error, exit 2.
set -u
[ $# -eq 1 ] && [ -d "$1" ] || { echo "usage: v0.sh SRC_ROOT" >&2; exit 2; }
ROOT=$(cd "$1" && pwd)
for p in dune-project hw tt/src; do
  [ -e "$ROOT/$p" ] || { echo "V0 FAIL $ROOT/$p missing"; exit 1; }
done
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$WORK/tree" "$WORK/out"
cp "$ROOT/dune-project" "$WORK/tree/" && cp -R "$ROOT/hw" "$WORK/tree/hw" || { echo "V0 FAIL copy into the clean tree failed"; exit 1; }
rm -rf "$WORK/tree/hw/_build"
if ! (cd "$WORK/tree" && DUNE_CACHE=disabled dune build ./hw/gen/gen.exe > "$WORK/build.log" 2>&1); then
  echo "V0 FAIL generator build failed in the clean tree:"; tail -n 20 "$WORK/build.log" | sed 's/^/  /'; exit 1
fi
if ! (cd "$WORK/tree" && ./_build/default/hw/gen/gen.exe product "$WORK/out" > "$WORK/gen.log" 2>&1); then
  echo "V0 FAIL generator run failed:"; tail -n 20 "$WORK/gen.log" | sed 's/^/  /'; exit 1
fi
fail=0
gen_names=$(cd "$WORK/out" && find . -type f | sed 's|^\./||' | LC_ALL=C sort)
com_names=$(cd "$ROOT/tt/src" && find . -maxdepth 1 -type f -name 'protoemu_*.v' | sed 's|^\./||' | LC_ALL=C sort)
[ -n "$gen_names" ] || { echo "V0 FAIL the generator wrote no file"; exit 1; }
for n in $(LC_ALL=C comm -23 <(echo "$gen_names") <(echo "$com_names")); do
  echo "V0 FAIL $n is generated but not committed in tt/src"; fail=1
done
for n in $(LC_ALL=C comm -13 <(echo "$gen_names") <(echo "$com_names")); do
  echo "V0 FAIL tt/src/$n is committed but no longer generated"; fail=1
done
for n in $(LC_ALL=C comm -12 <(echo "$gen_names") <(echo "$com_names")); do
  if ! cmp -s "$WORK/out/$n" "$ROOT/tt/src/$n"; then
    echo "V0 FAIL tt/src/$n differs from the regenerated file: $(cmp "$WORK/out/$n" "$ROOT/tt/src/$n" 2>&1 | head -n 1)"; fail=1
  fi
done
[ $fail -eq 0 ] || exit 1
echo "V0 PASS files=$(echo "$gen_names" | wc -l)"
(cd "$WORK/out" && for n in $gen_names; do echo "V0 sha256 $(sha256sum "$n" | cut -d' ' -f1) $n"; done)
exit 0

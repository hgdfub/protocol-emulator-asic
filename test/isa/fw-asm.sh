#!/usr/bin/env bash
# fw assembly identity (hw/README.md section 13; W4-B). Assembles every fw/**/*.s with the protocol runners'
# command line and prints the sha256 of every output; with BASELINE, compares with a recorded list.
#   usage: bash test/isa/fw-asm.sh SRC_ROOT OUT_DIR [BASELINE]
#   SRC_ROOT holds dune-project, hw/isa, tools/asm, fw. Exit 0 = recorded / PASS, 1 = FAIL (or build
#   failure), 2 = usage. Set DUNE_CACHE=disabled in the calling environment.
set -uo pipefail
usage() { echo "usage: bash test/isa/fw-asm.sh SRC_ROOT OUT_DIR [BASELINE]" >&2; exit 2; }
[ $# -eq 2 ] || [ $# -eq 3 ] || usage
SRC=$1 OUTD=$2 BASE=${3:-}
[ -d "$SRC" ] || usage
[ -z "$BASE" ] || [ -r "$BASE" ] || usage
SRC=$(cd "$SRC" && pwd)
mkdir -p "$OUTD" || exit 2
OUTD=$(cd "$OUTD" && pwd)
if ! (cd "$SRC" && dune build ./tools/asm/pasm.exe) > "$OUTD/build.txt" 2>&1; then
  sed 's/^/  build: /' "$OUTD/build.txt" | tail -n 20
  echo "FWASM RESULT FAIL (build of tools/asm/pasm.exe failed)"
  exit 1
fi
PASM=$SRC/_build/default/tools/asm/pasm.exe
cur=$OUTD/fwasm-lines.txt
: > "$cur"
n=0
while IFS= read -r rel; do
  n=$((n + 1))
  mkdir -p "$OUTD/$(dirname "$rel")"
  cp "$SRC/$rel" "$OUTD/$rel"
  (cd "$OUTD" && "$PASM" --tw 8 --prog-depth 256 --r 0.8 "$rel" > "$rel.json" 2> "$rel.err")
  rc=$?
  base=${rel%.s}
  for f in "$base.hex" "$base.lst" "$base.cfg" "$rel.json" "$rel.err"; do
    if [ -f "$OUTD/$f" ]; then
      echo "FWASM $(cd "$OUTD" && sha256sum "$f" | cut -d' ' -f1) $f" >> "$cur"
    else
      echo "FWASM missing $f" >> "$cur"
    fi
  done
  echo "FWASM rc=$rc $rel" >> "$cur"
done < <(cd "$SRC" && find fw -name '*.s' -type f | LC_ALL=C sort)
cat "$cur"
if [ -z "$BASE" ]; then
  if [ $n -gt 0 ] && ! grep -q '^FWASM rc=[^0]' "$cur"; then
    echo "FWASM RECORDED programs=$n"; exit 0
  fi
  echo "FWASM RECORD FAIL programs=$n (no program or an rc != 0)"; exit 1
fi
want=$OUTD/fwasm-baseline.txt
grep '^FWASM \(rc=\|missing \|[0-9a-f]\{64\} \)' "$BASE" > "$want"
if [ $n -gt 0 ] && diff -q "$want" "$cur" > /dev/null; then
  echo "FWASM RESULT PASS programs=$n files=$(grep -c '^FWASM [0-9a-f]\{64\} ' "$cur")"; exit 0
fi
diff "$want" "$cur" | grep '^[<>]' | sed 's/^</FWASM DIFF baseline:/; s/^>/FWASM DIFF now:     /'
echo "FWASM RESULT FAIL programs=$n"
exit 1

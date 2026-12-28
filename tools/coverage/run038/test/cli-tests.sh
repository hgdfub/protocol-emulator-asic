#!/usr/bin/env bash
# tools/coverage/run038/test/cli-tests.sh (W4-J fix round, role 乙, 2026-11-22; written before the fix; contract
# tools/coverage/pred/README.md P.7.1 and P.7.4, role 丁's case G04): the command line of run038.exe gen. Run from the
# root of the tree, inside protoemu-hdl:w1-locked, after `dune build ./tools/coverage/run038/bin/run038.exe`.
# One line "PASS <name>" or "FAIL <name> <why>" per test, last line "RUN038-CLI SUMMARY pass=<p> fail=<f>"; exit 0 iff
# f = 0, else 1. Every command runs under "timeout 120" (a hang fails its test). Files in $W (default _work/r038cli).
set -u
ROOT=$(pwd)
X=$ROOT/_build/default/tools/coverage/run038/bin/run038.exe
W=${W:-$ROOT/_work/r038cli}
rm -rf "$W"; mkdir -p "$W" || exit 2
np=0 nf=0
pass() { np=$((np + 1)); echo "PASS $1"; }
fail() { nf=$((nf + 1)); echo "FAIL $1 $2"; }
# gen NAME ARGS...: runs "run038.exe gen ARGS..." into $W/NAME.out (exit status in $W/NAME.rc)
gen() { local n=$1; shift; timeout 120 "$X" gen "$@" > "$W/$n.out" 2>&1 < /dev/null; echo $? > "$W/$n.rc"; }
rows_of() { awk '$1 == "rows" { print $2; exit }' "$1" 2>/dev/null; }      # the stimulus's "rows N" header line
okline() { grep -m1 '^RUN038 GEN OK ' "$W/$1.out"; }
field() { printf '%s\n' "$1" | tr ' ' '\n' | sed -n "s/^$2=//p" | head -n 1; }
[ -x "$X" ] || { echo "no $X (dune build first)"; echo "RUN038-CLI SUMMARY pass=0 fail=1"; exit 1; }

# gen-rows-50 (G04): 53 rows, no OP (N <= 420), exit 0, the file written
gen g50 --ops-seed 1 --v-seed 1 --rows 50 "$W/g50.stim"
l=$(okline g50)
if [ "$(cat "$W/g50.rc")" = 0 ] && [ -s "$W/g50.stim" ] && [ "$(field "$l" rows)" = 53 ] && [ "$(field "$l" ops)" = 0 ] \
   && [ "$(rows_of "$W/g50.stim")" = 53 ]; then pass gen-rows-50
else fail gen-rows-50 "exit $(cat "$W/g50.rc"), line '${l:-$(tail -n 1 "$W/g50.out")}', file rows $(rows_of "$W/g50.stim")"; fi

# gen-rows-range: --rows 0 gives the reset block alone (3 rows, exit 0); -1 and a non-number are the usage text, exit 2,
# no file
gen g0 --ops-seed 1 --v-seed 1 --rows 0 "$W/g0.stim"
gen gm1 --ops-seed 1 --v-seed 1 --rows -1 "$W/gm1.stim"
gen gx --ops-seed 1 --v-seed 1 --rows x "$W/gx.stim"
l=$(okline g0)
why=
[ "$(cat "$W/g0.rc")" = 0 ] && [ "$(field "$l" rows)" = 3 ] && [ "$(rows_of "$W/g0.stim")" = 3 ] || why="$why rows 0: exit $(cat "$W/g0.rc") '$(tail -n 1 "$W/g0.out")';"
for n in gm1 gx; do
  { [ "$(cat "$W/$n.rc")" = 2 ] && grep -q '^usage: run038.exe' "$W/$n.out" && [ ! -e "$W/$n.stim" ]; } || why="$why $n: exit $(cat "$W/$n.rc") '$(tail -n 1 "$W/$n.out")';"
done
if [ -z "$why" ]; then pass gen-rows-range; else fail gen-rows-range "$why"; fi

# gen-rows-default: without --rows, 3000 rows after the reset block; the same file as --rows 3000
gen gd --ops-seed 1 --v-seed 1 "$W/gd.stim"
gen g3k --ops-seed 1 --v-seed 1 --rows 3000 "$W/g3k.stim"
if [ "$(cat "$W/gd.rc")" = 0 ] && [ "$(rows_of "$W/gd.stim")" = 3003 ] && cmp -s "$W/gd.stim" "$W/g3k.stim"; then pass gen-rows-default
else fail gen-rows-default "exit $(cat "$W/gd.rc"), rows $(rows_of "$W/gd.stim"), same as --rows 3000: $(cmp -s "$W/gd.stim" "$W/g3k.stim" && echo yes || echo no)"; fi

echo "RUN038-CLI SUMMARY pass=$np fail=$nf"
[ "$nf" = 0 ] && exit 0
exit 1

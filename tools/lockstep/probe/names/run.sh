#!/usr/bin/env bash
# W4-A2 task 4 (plan 险5): read named internal registers every cycle, in Cyclesim and in Verilator.
# Run from the root of a staged tree that holds tools/lockstep/probe/names (HDL image, via bm-run):
#   bash tools/lockstep/probe/names/run.sh [--verilator-design bad]
# Steps (outputs under _work/names):
#   1  dune build (DUNE_CACHE=disabled) of bin/gen.exe and bin/cyc.exe (bin_sel/ is built later, observe only)
#   2  gen.exe twice: probe_names.v / probe_names_bad.v, byte-identical across the two runs
#   3  Cyclesim: cyc.exe must print CYC SELFCHECK PASS; cyc.exe --wrong and cyc.exe --bad must FAIL
#   4  Verilator builds of probe_names.v (the same file for every build; its sha256 is printed):
#        rootp     --public-flat-rw, C++ reads rootp members by their flattened names
#        vpi       --public-flat-rw --vpi, VPI vpi_handle_by_name at run time
#        vlt       --vpi plus a .vlt that marks only the four registers public_flat_rw (no global flag)
#        none      --vpi without any public marking (observe: are the names reachable?)
#        bad       as vpi, on probe_names_bad.v (negative control: its dump must differ)
#   5  comparisons: the D lines of rootp, vpi and vlt must equal Cyclesim's; bad's must differ; the output
#      column o of none must equal rootp's (the public marking does not change behaviour)
# --verilator-design bad: the rootp, vpi and vlt builds use probe_names_bad.v (the script's own red test:
# the comparisons must then fail). Last line "NAMES RESULT PASS|FAIL (k/n)"; exit 0 only on PASS.
set -u
here=$(cd "$(dirname "$0")" && pwd)
vdesign=probe_names.v
[ "${1:-}" = --verilator-design ] && [ "${2:-}" = bad ] && vdesign=probe_names_bad.v
work=${NAMES_WORK:-$PWD/_work/names}
rm -rf "$work"; mkdir -p "$work"
n=0 k=0
check() { # name condition-result(0 ok)
  n=$((n + 1))
  if [ "$2" = 0 ]; then k=$((k + 1)); echo "CHECK $1 ok"; else echo "CHECK $1 WRONG"; fi
}
finish() {
  if [ $k -eq $n ]; then echo "NAMES RESULT PASS ($k/$n)"; exit 0; fi
  echo "NAMES RESULT FAIL ($k/$n)"; exit 1
}

echo "== 1 dune build"
export DUNE_CACHE=disabled
t0=$(date +%s)
( cd "$here" && dune build --root . bin/gen.exe bin/cyc.exe 2>&1 ); rc=$?
echo "dune build rc=$rc build_s=$(( $(date +%s) - t0 ))"
check dune-build $rc
[ $rc = 0 ] || finish
B=$here/_build/default/bin

echo "== 2 gen"
mkdir -p "$work/v1" "$work/v2"
"$B/gen.exe" "$work/v1" && "$B/gen.exe" "$work/v2"
cmp "$work/v1/probe_names.v" "$work/v2/probe_names.v" && cmp "$work/v1/probe_names_bad.v" "$work/v2/probe_names_bad.v"
check gen-byte-identical $?
sha256sum "$work/v1/probe_names.v" "$work/v1/probe_names_bad.v" | sed "s|$work/||"
echo "-- generated probe_names.v (register declarations and always blocks)"
grep -nE '^\s*(module|reg |always|if|else|assign o|probe_names_sub|endmodule)' "$work/v1/probe_names.v" | head -n 60

echo "== 3 Cyclesim"
"$B/cyc.exe" > "$work/cyc-good.txt" 2>&1; rc=$?
grep -E '^(LOOKUP|CYC|MISMATCH)' "$work/cyc-good.txt"
grep -q '^CYC SELFCHECK PASS' "$work/cyc-good.txt"; r=$?; [ $rc = 0 ] && [ $r = 0 ]; check cyc-good-PASS $?
"$B/cyc.exe" --wrong > "$work/cyc-wrong.txt" 2>&1; rc=$?
grep -E '^(CYC|MISMATCH)' "$work/cyc-wrong.txt" | head -n 3
grep -q '^CYC SELFCHECK FAIL' "$work/cyc-wrong.txt"; r=$?; [ $rc != 0 ] && [ $r = 0 ]; check cyc-wrong-FAIL $?
"$B/cyc.exe" --bad > "$work/cyc-bad.txt" 2>&1; rc=$?
grep -E '^(CYC|MISMATCH)' "$work/cyc-bad.txt" | head -n 3
grep -q '^CYC SELFCHECK FAIL' "$work/cyc-bad.txt"; r=$?; [ $rc != 0 ] && [ $r = 0 ]; check cyc-bad-FAIL $?
grep '^D ' "$work/cyc-good.txt" > "$work/d-cyc.txt"
echo "-- observe: Cyclesim with is_internal_port = named signals only (bin_sel/cyc_sel.ml; not gating)"
( cd "$here" && dune build --root . bin_sel/cyc_sel.exe 2>&1 | head -n 20 ); "$here/_build/default/bin_sel/cyc_sel.exe" 2>&1 | head -n 20
echo "Cyclesim D lines: $(wc -l < "$work/d-cyc.txt"); first and last:"; head -n 1 "$work/d-cyc.txt"; tail -n 1 "$work/d-cyc.txt"

echo "== 4 Verilator (design file for rootp/vpi/vlt: $vdesign)"
cat > "$work/public.vlt" <<'EOF'
`verilator_config
public_flat_rw -module "probe_names" -var "cnt"
public_flat_rw -module "probe_names" -var "acc"
public_flat_rw -module "probe_names" -var "flag"
public_flat_rw -module "probe_names_sub" -var "sreg"
EOF
vbuild() { # name design defines-and-flags...
  local nm=$1 des=$2; shift 2
  local m=$work/vl-$nm t0=$(date +%s)
  mkdir -p "$m"
  verilator --cc --exe --build -j 4 --Mdir "$m" -o sim --top-module probe_names "$@" \
    "$work/v1/$des" "$here/sim_main.cpp" > "$m/build.log" 2>&1
  local rc=$?
  echo "BUILD $nm design=$des rc=$rc build_s=$(( $(date +%s) - t0 )) flags: $*"
  grep -E '^%(Warning|Error)|error:' "$m/build.log" | head -n 8 | sed 's/^/     /'
  return $rc
}
vrun() { # name -> D lines in d-NAME.txt, prints LOOKUP lines
  local nm=$1 rc
  "$work/vl-$nm/sim" > "$work/vl-$nm/run.log" 2>&1; rc=$?
  echo "RUN $nm rc=$rc"
  grep -E '^(LOOKUP|NAMES)' "$work/vl-$nm/run.log" | sed 's/^/     /'
  grep '^D ' "$work/vl-$nm/run.log" > "$work/d-$nm.txt"
  return $rc
}
vbuild rootp "$vdesign" -CFLAGS -DUSE_ROOTP --public-flat-rw && vrun rootp; check rootp-built-and-ran $?
diff "$work/d-cyc.txt" "$work/d-rootp.txt" > "$work/diff-rootp.txt"; check rootp-dump-equals-cyclesim $?
head -n 4 "$work/diff-rootp.txt"
vbuild vpi "$vdesign" -CFLAGS -DUSE_VPI --vpi --public-flat-rw && vrun vpi; check vpi-built-and-ran $?
diff "$work/d-cyc.txt" "$work/d-vpi.txt" > "$work/diff-vpi.txt"; check vpi-dump-equals-cyclesim $?
head -n 4 "$work/diff-vpi.txt"
vbuild vlt "$vdesign" -CFLAGS -DUSE_VPI --vpi "$work/public.vlt" && vrun vlt; check vlt-built-and-ran $?
diff "$work/d-cyc.txt" "$work/d-vlt.txt" > "$work/diff-vlt.txt"; check vlt-dump-equals-cyclesim $?
head -n 4 "$work/diff-vlt.txt"
vbuild none probe_names.v -CFLAGS -DUSE_VPI --vpi; vrun none; echo "OBSERVE none rc=$? (4 = names unavailable)"
sed -n 's/^D \([0-9]*\) .* o=\([01]\)$/\1 \2/p' "$work/vl-rootp/run.log" > "$work/o-rootp.txt"
sed -n 's/^[DO] \([0-9]*\) .*o=\([01]\)$/\1 \2/p' "$work/vl-none/run.log" > "$work/o-none.txt"
[ -s "$work/o-none.txt" ] && cmp -s "$work/o-rootp.txt" "$work/o-none.txt"; check none-output-equals-rootp $?
vbuild bad probe_names_bad.v -CFLAGS -DUSE_VPI --vpi --public-flat-rw && vrun bad
[ -s "$work/d-bad.txt" ] && ! cmp -s "$work/d-cyc.txt" "$work/d-bad.txt"; check bad-dump-differs $?
diff "$work/d-cyc.txt" "$work/d-bad.txt" | head -n 4
echo "verilog used by every good build: $(sha256sum "$work/v1/probe_names.v" | cut -c1-16) (generated once, not edited)"
finish

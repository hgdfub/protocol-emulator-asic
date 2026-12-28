#!/usr/bin/env bash
# tools/rs1rtl/build.sh DESIGN.v OUTDIR [LABEL] (W7-A6, role 乙, 2026-12-06; docs/plans/w7-a6/README.md §design D.1):
# builds the RS-1 RTL bench OUTDIR/rs1bench for a flat module protoemu_boundary (tools/rs1rtl/gen/rs1vgen.exe) with
# the unmodified IHP models of test/models (-DFUNCTIONAL), with the Verilator flags of
# tools/lockstep/verilator/build.sh; only the names the bench reads are public. Run from the root of the tree inside
# protoemu-hdl:w1-locked. Writes OUTDIR/rs1bench, OUTDIR/public.vlt, OUTDIR/design.txt (label, source, sha256 of the
# design and the models, verilator version), OUTDIR/build.log. Last line "RS1-BUILD OK <label> build_s=<s>
# names=<n>" (exit 0; the bench's --names check passed) or "RS1-BUILD FAIL <label> <why>" (exit 1).
# W7-A6c (2026-12-08; role 丁's W7-E3 F2): the design is compiled with the RTL-side OP monitor tools/rs1rtl/opmon.v,
# instantiated inside module protoemu_boundary on the boundary's own OP input nets (one line inserted before that
# module's endmodule in OUTDIR/design-mon.v; the source design file is not changed). design.txt names the monitor
# ("monitor rs1_opmon sha256 ..."). Planted (tests only): RS1BUILD_BAD=no-monitor builds without it ("monitor none").
set -u
[ $# -ge 2 ] || { echo "usage: build.sh DESIGN.v OUTDIR [LABEL]"; echo "RS1-BUILD FAIL - usage"; exit 1; }
design=$1 out=$2 label=${3:-$(basename "$1" .v)}
here=$(cd "$(dirname "$0")" && pwd)
M=$PWD/test/models
fail() { echo "RS1-BUILD FAIL $label $*"; exit 1; }
[ -r "$design" ] || fail "no design file $design"
grep -q '^module protoemu_boundary' "$design" || fail "$design has no module protoemu_boundary"
mkdir -p "$out" || fail "mkdir $out"
for f in RM_IHPSG13_1P_256x16_c2_bm_bist.v RM_IHPSG13_1P_core_behavioral_bm_bist.v; do
  h=$(sha256sum "$M/$f" 2>/dev/null | cut -d' ' -f1)
  grep -q "SHA-256 $h" "$M/NOTICE" 2>/dev/null || fail "model $f sha256 ${h:-missing} not in test/models/NOTICE"
done
# the names of rs1bench.cpp (kLat, kMisc, kLatch, kWatch)
names=$(sed -n '/^static const char\* k[A-Z][a-z]*\[\] = {/,/};/p' "$here/rs1bench.cpp" | grep -o '"[a-z0-9_]*"' | tr -d '"')
[ -n "$names" ] || fail "no names read from rs1bench.cpp"
{
  echo '`verilator_config'
  for n in $names; do printf 'public_flat_rw -module "protoemu_boundary" -var "%s"\n' "$n"; done
} > "$out/public.vlt"
{
  echo "label $label"
  echo "source $design"
  echo "sha256 $(sha256sum "$design" | cut -c1-64) design"
  for f in RM_IHPSG13_1P_256x16_c2_bm_bist.v RM_IHPSG13_1P_core_behavioral_bm_bist.v; do echo "sha256 $(sha256sum "$M/$f" | cut -c1-64) $f"; done
  echo "sha256 $(sha256sum "$here/rs1bench.cpp" | cut -c1-64) rs1bench.cpp"
  echo "verilator $(verilator --version 2>&1 | head -n 1)"
} > "$out/design.txt"
mon=$here/opmon.v
if [ "${RS1BUILD_BAD:-}" = no-monitor ]; then
  # planted (tests only, W7-A6c T24): a bench without the RTL-side OP monitor
  cp "$design" "$out/design-mon.v" || fail "copy $design"
  monfiles=()
  echo "monitor none (RS1BUILD_BAD=no-monitor)" >> "$out/design.txt"
else
  [ -r "$mon" ] || fail "no monitor $mon"
  awk 'BEGIN { m = 0; n = 0 } /^module protoemu_boundary[ (]/ { m = 1 } m && /^endmodule/ {
         print "  rs1_opmon rs1_opmon_i (.clock(clock), .rst_sync_n(rst_sync_n), .op_valid(op_valid), .op_type(op_type), .op_addr(op_addr), .op_data(op_data));"
         m = 0; n++ } { print } END { exit (n == 1 ? 0 : 1) }' "$design" > "$out/design-mon.v" \
    || fail "the monitor instance was not inserted once into module protoemu_boundary"
  monfiles=("$mon")
  echo "monitor rs1_opmon sha256 $(sha256sum "$mon" | cut -c1-64) (instance inserted: design-mon.v sha256 $(sha256sum "$out/design-mon.v" | cut -c1-64))" >> "$out/design.txt"
fi
t0=$(date +%s)
rm -rf "$out/obj" "$out/rs1bench"
verilator --cc --exe --build -j 4 --vpi --timing --timescale 1ns/10ps -DFUNCTIONAL --x-initial unique --x-assign unique \
  -Wno-fatal -Wno-lint -Wno-style --top-module protoemu_boundary --Mdir "$out/obj" -o rs1bench "$out/public.vlt" \
  "$out/design-mon.v" ${monfiles[@]+"${monfiles[@]}"} "$M/RM_IHPSG13_1P_256x16_c2_bm_bist.v" "$M/RM_IHPSG13_1P_core_behavioral_bm_bist.v" "$here/rs1bench.cpp" \
  > "$out/build.log" 2>&1
rc=$?
el=$(( $(date +%s) - t0 ))
if [ $rc != 0 ] || [ ! -x "$out/obj/rs1bench" ]; then
  grep -E '^%Error' "$out/build.log" | head -n 8
  tail -n 15 "$out/build.log"
  fail "verilator rc=$rc build_s=$el"
fi
cp "$out/obj/rs1bench" "$out/rs1bench" || fail "copy rs1bench"
rm -rf "$out/obj"
"$out/rs1bench" --names > "$out/names.txt" 2>&1
nrc=$?
tail -n 1 "$out/names.txt" | grep -q '^RS1BENCH NAMES OK' && [ $nrc = 0 ] || { grep MISSING "$out/names.txt"; fail "names: $(tail -n 1 "$out/names.txt")"; }
echo "RS1-BUILD OK $label build_s=$el names=$(grep -c ' width ' "$out/names.txt")"

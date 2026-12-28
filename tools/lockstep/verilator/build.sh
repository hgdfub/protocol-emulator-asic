#!/usr/bin/env bash
# tools/lockstep/verilator/build.sh DESIGN.v OUTDIR [LABEL] (W4-J, role 乙, 2026-11-22; contract
# docs/plans/w4-j/README.md 3, tools/lockstep/README.md H.11): builds the bench of the Verilator side for a flat
# Verilog module protoemu_boundary (written by tools/lockstep/verilator/gen/vgen.exe, or a yosys netlist of it) with the
# unmodified IHP models of test/models (-DFUNCTIONAL, never -DSYNTHESIS). Run from the root of the tree, inside
# protoemu-hdl:w1-locked. Writes OUTDIR/sim, regs.txt ("NAME WIDTH"), ports.txt ("in|out NAME WIDTH"), aliases.txt
# ("A R"), public.vlt, design.txt ("label L", "variant V", "source F", "sha256 ..."), build.log. VARIANT comes from
# the environment VL_VARIANT (default "good"; vgen.exe prints it). Last line "VL-BUILD OK <label> build_s=<s>
# regs=<n> public=<n>" (exit 0) or "VL-BUILD FAIL <label> <why>" (exit 1). VL_KEEP_OBJ=1 keeps the generated C++ and objects
# in OUTDIR/obj (W4-J fix round 2026-11-22, README 13.3: the x-initial measurement reads the generated C++).
set -u
[ $# -ge 2 ] || { echo "usage: build.sh DESIGN.v OUTDIR [LABEL]"; echo "VL-BUILD FAIL - usage"; exit 1; }
design=$1 out=$2 label=${3:-$(basename "$1" .v)}
here=$(cd "$(dirname "$0")" && pwd)
M=$PWD/test/models
fail() { echo "VL-BUILD FAIL $label $*"; exit 1; }
[ -r "$design" ] || fail "no design file $design"
mkdir -p "$out" || fail "mkdir $out"
for f in RM_IHPSG13_1P_256x16_c2_bm_bist.v RM_IHPSG13_1P_core_behavioral_bm_bist.v; do
  h=$(sha256sum "$M/$f" 2>/dev/null | cut -d' ' -f1)
  grep -q "SHA-256 $h" "$M/NOTICE" 2>/dev/null || fail "model $f sha256 ${h:-missing} not in test/models/NOTICE"
done
bash "$here/scan.sh" "$design" > "$out/scan.txt" || fail "scan.sh"
grep -q '^module protoemu_boundary' "$design" || fail "$design has no module protoemu_boundary"
awk '$1 == "reg" { print $2, $3 }' "$out/scan.txt" > "$out/regs.txt"
awk '$1 == "in" || $1 == "out"' "$out/scan.txt" > "$out/ports.txt"
awk '$1 == "alias" { print $2, $3 }' "$out/scan.txt" > "$out/aliases.txt"
# VL_REGS_FROM=DIR (docs/plans/w4-l/README.md 3): the register list (regs.txt, aliases.txt) of another build, the
# unmutated control of a yosys mutant: where mutate inserts a cell at a flip-flop output, write_verilog renames that
# register (_<n>_), which the self-check would refuse as register-unmapped (W4-J run r2) though the design is the same
if [ -n "${VL_REGS_FROM:-}" ]; then
  [ -s "$VL_REGS_FROM/regs.txt" ] && [ -f "$VL_REGS_FROM/aliases.txt" ] || fail "VL_REGS_FROM $VL_REGS_FROM has no regs.txt and aliases.txt"
  cp "$VL_REGS_FROM/regs.txt" "$out/regs.txt" && cp "$VL_REGS_FROM/aliases.txt" "$out/aliases.txt" || fail "copy of the register list"
fi
{
  echo '`verilator_config'
  awk '$1 == "decl" { printf "public_flat_rw -module \"protoemu_boundary\" -var \"%s\"\n", $2 }' "$out/scan.txt"
  echo 'public_flat_rw -module "SRAM_1P_behavioral_bm_bist" -var "dr_r"'
  echo 'public_flat_rw -module "SRAM_1P_behavioral_bm_bist" -var "memory"'
} > "$out/public.vlt"
for p in clock rst_sync_n ext op_valid op_type op_addr op_data; do
  grep -q "^in $p " "$out/ports.txt" || fail "the design has no input port $p"
done
{
  echo "label $label"
  echo "variant ${VL_VARIANT:-good}"
  echo "source $design"
  echo "sha256 $(sha256sum "$design" | cut -c1-64) design"
  for f in RM_IHPSG13_1P_256x16_c2_bm_bist.v RM_IHPSG13_1P_core_behavioral_bm_bist.v; do echo "sha256 $(sha256sum "$M/$f" | cut -c1-64) $f"; done
  echo "verilator $(verilator --version 2>&1 | head -n 1)"
  [ -n "${VL_REGS_FROM:-}" ] && echo "regs-from $VL_REGS_FROM"
} > "$out/design.txt"
# VL_OPT (docs/plans/w4-j/README.md 7): the C++ optimisation of the bench, e.g. -O0 for the one-stimulus builds of
# planted variants (faster to build, slower to run); default: Verilator's own
mk=()
[ -n "${VL_OPT:-}" ] && mk=(-MAKEFLAGS "OPT_FAST=$VL_OPT" -MAKEFLAGS "OPT_SLOW=$VL_OPT" -MAKEFLAGS "OPT_GLOBAL=$VL_OPT")
echo "opt ${VL_OPT:-default}" >> "$out/design.txt"
t0=$(date +%s)
rm -rf "$out/obj" "$out/sim"
verilator ${mk[@]+"${mk[@]}"} --cc --exe --build -j 4 --vpi --timing --timescale 1ns/10ps -DFUNCTIONAL --x-initial unique --x-assign unique \
  -Wno-fatal -Wno-lint -Wno-style --top-module protoemu_boundary --Mdir "$out/obj" -o sim "$out/public.vlt" \
  "$design" "$M/RM_IHPSG13_1P_256x16_c2_bm_bist.v" "$M/RM_IHPSG13_1P_core_behavioral_bm_bist.v" "$here/bench/bench.cpp" \
  > "$out/build.log" 2>&1
rc=$?
el=$(( $(date +%s) - t0 ))
if [ $rc != 0 ] || [ ! -x "$out/obj/sim" ]; then
  grep -E '^%Error' "$out/build.log" | head -n 8
  tail -n 15 "$out/build.log"
  fail "verilator rc=$rc build_s=$el"
fi
cp "$out/obj/sim" "$out/sim" || fail "copy sim"
objsz=$(du -sm "$out/obj" | cut -f1); [ "${VL_KEEP_OBJ:-}" = 1 ] || rm -rf "$out/obj"
echo "VL-BUILD OK $label build_s=$el obj_mb=$objsz regs=$(grep -c . "$out/regs.txt") public=$(grep -c '^decl ' "$out/scan.txt")"

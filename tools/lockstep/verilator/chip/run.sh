#!/usr/bin/env bash
# tools/lockstep/verilator/chip/run.sh OUTDIR [--bad-step K] (W4-J, role 乙, 2026-11-22; docs/plans/w4-j/README.md 2
# (b)): builds (once per OUTDIR) tt/src/protoemu_chip.v + tt/src/tt_um_hgdfub_protoemu.v + the IHP models of
# test/models (sha256 checked against test/models/NOTICE) with smoke.cpp, flags as tools/lockstep/verilator/build.sh,
# and runs the smoke; run from the root of the tree. Last line: smoke.cpp's "CHIP-SMOKE PASS|FAIL ...", or
# "CHIP-SMOKE FAIL build ..." / "CHIP-SMOKE FAIL model ..."; exit 0 on PASS, else 1.
set -u
[ $# -ge 1 ] || { echo "usage: chip/run.sh OUTDIR [--bad-step K]"; echo "CHIP-SMOKE FAIL usage"; exit 1; }
here=$(cd "$(dirname "$0")" && pwd)
out=$1; shift
M=$PWD/test/models
for f in RM_IHPSG13_1P_256x16_c2_bm_bist.v RM_IHPSG13_1P_512x16_c2_bm_bist.v RM_IHPSG13_1P_core_behavioral_bm_bist.v; do
  h=$(sha256sum "$M/$f" 2>/dev/null | cut -d' ' -f1)
  grep -q "SHA-256 $h" "$M/NOTICE" 2>/dev/null || { echo "CHIP-SMOKE FAIL model $f sha256 ${h:-missing} not in test/models/NOTICE"; exit 1; }
done
if [ ! -x "$out/sim" ]; then
  mkdir -p "$out" || exit 1
  # no_inline: the counter keeps its scope TOP.tt_um_hgdfub_protoemu.core (public_flat_rw alone does not stop the
  # module being inlined into the wrapper); the pattern's * also matches Verilator's encoding of $ (__024)
  printf '`verilator_config\nno_inline -module "protoemu_chip"\npublic_flat_rw -module "protoemu_chip" -var "u_boundary*chip_cycle"\n' > "$out/public.vlt"
  t0=$(date +%s)
  verilator --cc --exe --build -j 4 --vpi --timing --timescale 1ns/10ps -DFUNCTIONAL --x-initial unique --x-assign unique \
    -Wno-fatal -Wno-lint -Wno-style --top-module tt_um_hgdfub_protoemu --Mdir "$out/obj" -o sim "$out/public.vlt" \
    tt/src/tt_um_hgdfub_protoemu.v tt/src/protoemu_chip.v "$M/RM_IHPSG13_1P_256x16_c2_bm_bist.v" \
    "$M/RM_IHPSG13_1P_512x16_c2_bm_bist.v" "$M/RM_IHPSG13_1P_core_behavioral_bm_bist.v" "$here/smoke.cpp" > "$out/build.log" 2>&1
  rc=$?
  echo "CHIP-SMOKE BUILD rc=$rc build_s=$(( $(date +%s) - t0 ))"
  [ $rc = 0 ] && cp "$out/obj/sim" "$out/sim" && [ -x "$out/sim" ] || { tail -n 25 "$out/build.log"; echo "CHIP-SMOKE FAIL build rc=$rc"; exit 1; }
fi
"$out/sim" +verilator+rand+reset+0 "$@" > "$out/run.log" 2>&1
rc=$?
cat "$out/run.log" | tail -n 8
last=$(tail -n 1 "$out/run.log")
case $last in "CHIP-SMOKE PASS"*) [ $rc = 0 ] && exit 0 ;; esac
case $last in "CHIP-SMOKE "*) ;; *) echo "CHIP-SMOKE FAIL the bench ended with rc=$rc without a verdict line" ;; esac
exit 1

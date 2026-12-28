#!/usr/bin/env bash
# P7 (RST) RTL simulation repro (W7-F2; test/formal/sim/p7_rst_noclk_tb.v). Runs inside protoemu-hdl:w1-locked from the
# root of a staged tree: iverilog on tt/src/protoemu_chip.v + the IHP SRAM models of test/models, the three RSTMODEs, on
# the product and on the plant w7f2_p7_rst_oe (uio_oe[0] = 1 while rst_n is low; the red check of the repro).
# Prints "P7SIM CASE <view> mode=<m> expect=<e> got=<ZERO|NOT-ZERO> OK|WRONG|RECORD"; RSTMODE0 is recorded, not judged
# (no event on rst_n: Verilog edge-triggered always blocks never run, see README section 12).
# usage: bash test/formal/sim/run_p7_rst_sim.sh OUTDIR
set -uo pipefail
OUT=${1:?outdir}; mkdir -p "$OUT"
cp tt/src/protoemu_chip.v "$OUT/chip_good.v"
perl -MJSON::PP -e 'local $/; open my $j, "<", $ARGV[0]; my $p = decode_json(<$j>); open my $c, "<", $ARGV[1];
  my $t = <$c>; for my $e (@{$p->{edits}}) { my $n = () = $t =~ /\Q$e->{anchor}\E/g; die "anchor $n\n" if $n != 1;
  $t =~ s/\Q$e->{anchor}\E/$e->{replacement}/; } print $t' test/formal/plants/w7f2_p7_rst_oe.json tt/src/protoemu_chip.v \
  > "$OUT/chip_plant.v" || { echo "P7SIM ERROR plant"; exit 2; }
M="test/models/RM_IHPSG13_1P_core_behavioral_bm_bist.v test/models/RM_IHPSG13_1P_256x16_c2_bm_bist.v test/models/RM_IHPSG13_1P_512x16_c2_bm_bist.v"
bad=0
for view in good plant; do
  for mode in 0 1 2; do
    exe="$OUT/sim_${view}_$mode"
    if ! iverilog -g2012 -DRSTMODE$mode -o "$exe" -s p7_rst_noclk_tb test/formal/sim/p7_rst_noclk_tb.v "$OUT/chip_$view.v" $M \
         > "$OUT/iverilog_${view}_$mode.log" 2>&1; then
      echo "P7SIM ERROR iverilog $view mode=$mode: $(tail -3 "$OUT/iverilog_${view}_$mode.log" | tr '\n' ' ')"; bad=$((bad+1)); continue
    fi
    vvp -n "$exe" > "$OUT/vvp_${view}_$mode.log" 2>&1
    grep "^P7SIM t=" "$OUT/vvp_${view}_$mode.log" | sed "s/^/   [$view mode=$mode] /"
    got=$(sed -n 's/^P7SIM RESULT .*: \(ZERO\|NOT-ZERO\)$/\1/p' "$OUT/vvp_${view}_$mode.log")
    if [ "$mode" = 0 ]; then exp=record; v=RECORD
    else exp=$([ $view = good ] && echo ZERO || echo NOT-ZERO); [ "$got" = "$exp" ] && v=OK || { v=WRONG; bad=$((bad+1)); }; fi
    echo "P7SIM CASE $view mode=$mode expect=$exp got=${got:-none} $v"
  done
done
echo "P7SIM SUMMARY wrong_or_error=$bad"
exit $([ $bad = 0 ] && echo 0 || echo 1)

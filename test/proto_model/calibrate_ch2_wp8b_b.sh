#!/usr/bin/env bash
# Channel-2 calibration, WP8b batch B (bad firmware), main session 2026-11-15: every broken copy runs through the
# full matrix of its protocol (test/proto_model/run_bm.sh steps matrix / spimatrix / i2cmatrix), with the other
# program(s) of that protocol as accepted. One bm-run container per program family. The labels are compared by the
# main session afterwards (calibrate_ch2_wp8b_b_summary.py); nothing here judges.
#   usage: calibrate_ch2_wp8b_b.sh PKG WORKDIR
set -uo pipefail
REPO=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
PKG=$(cd "$1" && pwd); W=$2
[ -e "$W" ] && { echo "workdir $W exists" >&2; exit 2; }
mkdir -p "$W/stage/st" "$W/res"
. "$REPO/env/versions.env"
H=$(git -C "$REPO" rev-parse --short HEAD)
git -C "$REPO" archive HEAD dune-project model/dune-project model/src tools/modelrun tools/asm hw/isa tools/count \
  test/judges test/proto_model test/vendor/cocotbext-i2c probe/judges/i2c-defect fw/uart fw/spi fw/i2c fw/host \
  | tar -x -C "$W/stage/st"
cp -a "$PKG/bad" "$W/stage/st/bad"
echo "staged HEAD $H; bad/ from the package; local $(TZ=UTC date +'utc %F %T')" | tee -a "$W/local.txt"
for fam in uart_tx uart_rx spi_master i2c_master i2c_slave; do
  STEPS=""
  for f in "$W/stage/st/bad/$fam"/*.s; do
    id=$(basename "$f" .s); b="bad/$fam/$id.s"
    case $fam in
      uart_tx)    STEPS="$STEPS matrix $b fw/uart/uart_rx.s $id" ;;
      uart_rx)    STEPS="$STEPS matrix fw/uart/uart_tx.s $b $id" ;;
      spi_master) STEPS="$STEPS spimatrix $b $id" ;;
      i2c_master) STEPS="$STEPS i2cmatrix $b fw/i2c/i2c_slave.s $id" ;;
      i2c_slave)  STEPS="$STEPS i2cmatrix fw/i2c/i2c_master.s $b $id" ;;
    esac
  done
  echo "== $fam start local $(TZ=UTC date +'utc %F %T'):$STEPS" | tee -a "$W/local.txt"
  "$REPO/env/remote/bm-run.sh" --src "$W/stage" --name "w3-wp8bb-$fam" --image protoemu-judge:w3 \
    --expect-image-id "$PROTOEMU_JUDGE_IMAGE_ID" --out "$W/res/$fam" --fetch out -- \
    "mkdir -p out big; cd st && bash test/proto_model/run_bm.sh $H ../big ../out$STEPS > ../out/run.txt 2>&1; echo run_bm_rc=\$? >> ../out/run.txt" \
    > "$W/res/$fam.bm.log" 2>&1
  echo "== $fam end rc=$? local $(TZ=UTC date +'utc %F %T')" | tee -a "$W/local.txt"
  grep -h "^bm-run:" "$W/res/$fam.bm.log" | tee -a "$W/local.txt"
  "$REPO/env/remote/bm-run.sh" --cleanup --name "w3-wp8bb-$fam" 2>&1 | tail -1 | tee -a "$W/local.txt"
done

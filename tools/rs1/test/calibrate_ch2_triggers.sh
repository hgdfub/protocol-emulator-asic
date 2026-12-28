#!/usr/bin/env bash
# Channel-2 RS-1 calibration, part A: the directed triggers only (m15, m17, m19 and the same three on the
# unmodified model). Written because calibrate_ch2_bm.sh built the broken-model trigger command without a space
# ("calibrate_ch2.py--trigger"), so those three triggers did not run in the main calibration (main session,
# 2026-11-15; the control's triggers did run). One bm-run container per model; each runs
# tools/rs1/test/calibrate_ch2.py --trigger cal/<id> on its own model build.
#   usage: calibrate_ch2_triggers.sh PKG_CASES WORKDIR
set -uo pipefail
REPO=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
CASES=$(cd "$1" && pwd); W=$2
[ -e "$W" ] && { echo "workdir $W exists" >&2; exit 2; }
mkdir -p "$W/base" "$W/res"
. "$REPO/env/versions.env"
COMMIT=$(git -C "$REPO" rev-parse --short HEAD)
git -C "$REPO" archive HEAD dune-project model/dune-project model/src tools/modelrun tools/asm hw/isa \
  tools/drand/drand_seed.py tools/rs1 test/judges/vcd1.py docs/plans/2026-11-14-rs1-table/draft \
  docs/plans/2026-11-14-rs1-table/draft2 | tar -x -C "$W/base"
TRIGS="m15_latch_insn_before_pins m17_od_md_as_pushpull m19_observes_uio_v_not_insel"
for ID in correct $TRIGS; do
  ST=$W/stage-$ID; OUT=$W/res/$ID
  cp -a "$W/base" "$ST"; mkdir -p "$OUT" "$ST/cal"
  ARGS=""
  for t in $TRIGS; do
    if [ "$ID" = correct ] || [ "$ID" = "$t" ]; then
      cp -a "$CASES/model/$t" "$ST/cal/$t"; rm -f "$ST/cal/$t/model.ml"; ARGS="$ARGS --trigger cal/$t"; fi
  done
  [ "$ID" != correct ] && cp "$CASES/model/$ID/model.ml" "$ST/model/src/model.ml"
  MSHA=$(sha256sum "$ST/model/src/model.ml" | cut -c1-16)
  CMD="mkdir -p out; { echo '# ID=$ID commit $COMMIT model.ml sha256 $MSHA'; TZ=UTC date +'# start utc %F %T'
  dune build tools/rs1/rs1sim.exe tools/asm/pasm.exe 2>&1 | grep -v -E 'Cache directories|disabling|^cache\$|Hint: Make sure'; echo build_rc=\${PIPESTATUS[0]}
  python3 tools/rs1/test/calibrate_ch2.py $ARGS --cases cal --build _build/default --out out/trig 2>&1; echo trigger_rc=\$?
  TZ=UTC date +'# end utc %F %T'; } > out/summary.txt 2>&1; cat out/summary.txt"
  echo "== $ID start local $(TZ=UTC date +'utc %F %T') model.ml $MSHA" | tee -a "$W/local.txt"
  "$REPO/env/remote/bm-run.sh" --src "$ST" --name "w3-rs1trig-$ID" --image protoemu-judge:w3 \
    --expect-image-id "$PROTOEMU_JUDGE_IMAGE_ID" --out "$OUT" --fetch out/summary.txt -- "$CMD" > "$OUT/bm-run.log" 2>&1
  echo "== $ID end rc=$? local $(TZ=UTC date +'utc %F %T')" | tee -a "$W/local.txt"
  grep -h "^bm-run:" "$OUT/bm-run.log" | tee -a "$W/local.txt"
  "$REPO/env/remote/bm-run.sh" --cleanup --name "w3-rs1trig-$ID" 2>&1 | tail -1 | tee -a "$W/local.txt"
  rm -rf "$ST"
done

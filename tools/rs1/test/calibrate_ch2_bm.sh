#!/usr/bin/env bash
# Channel-2 calibration of the RS-1 harness on the build machine (main W3 session; not the harness author).
#   usage: [RS1_SETTINGS=S1,S2,...] calibrate_ch2_bm.sh PKG_CASES WORKDIR ID...
#     PKG_CASES  the channel-2 package's cases/ directory (gen/ and model/)
#     WORKDIR    a new local directory (stages, fetched results, local log)
#     ID         control | partb | m01_... (a cases/model/<id> directory)
# One bm-run container per ID, run one after another (the serial lock lets other work in between):
#   control  the unmodified model: rs1run with all 19 settings at the official counts and the development seed
#            "protoemu W3-R RS-1 development run 1", plus the three directed triggers (m15, m17, m19)
#   partb    tools/rs1/test/calibrate_ch2.py on cases/gen (items 1-3), unmodified model
#   m<nn>_*  the case's model.ml in place of model/src/model.ml, then the same rs1run command as control (and
#            its trigger when the case has one)
# A broken model that does not compile is reported (build_rc != 0) and not run.
# Fetched per ID into WORKDIR/res/ID: summary.txt, report.txt, report.json, perturb.tsv, programs.tsv
# (control and m*), partb.txt (partb).
set -uo pipefail
REPO=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
CASES=$(cd "$1" && pwd); W=$2; shift 2
[ -e "$W/base" ] && { echo "workdir $W already has a base stage" >&2; exit 2; }
mkdir -p "$W/base" "$W/res"
. "$REPO/env/versions.env"
COMMIT=$(git -C "$REPO" rev-parse --short HEAD)
git -C "$REPO" archive HEAD dune-project model/dune-project model/src tools/modelrun tools/asm hw/isa \
  tools/drand/drand_seed.py tools/rs1 test/judges/vcd1.py docs/plans/2026-11-14-rs1-table/draft \
  docs/plans/2026-11-14-rs1-table/draft2 docs/plans/2026-11-14-rs1-table/draft3 | tar -x -C "$W/base"
echo "base stage HEAD $COMMIT local $(TZ=UTC date +'utc %F %T')" | tee -a "$W/local.txt"
SEED='protoemu W3-R RS-1 development run 1'
# RS1_SETTINGS (optional, 2026-11-16): a comma list passed to rs1run --settings, e.g. the settings A2 changed;
# default: all 19 (the official configuration). A subset changes the stream offsets of the settings it keeps.
SETOPT=""; [ -n "${RS1_SETTINGS:-}" ] && SETOPT=" --settings $RS1_SETTINGS"
for ID in "$@"; do
  ST=$W/stage-$ID; OUT=$W/res/$ID
  rm -rf "$ST"; cp -a "$W/base" "$ST"; mkdir -p "$OUT" "$ST/cal"
  TRIG=""
  case $ID in
    control)
      for t in m15_latch_insn_before_pins m17_od_md_as_pushpull m19_observes_uio_v_not_insel; do
        cp -a "$CASES/model/$t" "$ST/cal/$t"; rm -f "$ST/cal/$t/model.ml"; TRIG="$TRIG --trigger cal/$t"; done ;;
    partb)
      cp -a "$CASES/gen" "$ST/cal/gen" ;;
    m[0-9][0-9]_*)
      [ -f "$CASES/model/$ID/model.ml" ] || { echo "$ID: no model.ml" >&2; continue; }
      cp "$CASES/model/$ID/model.ml" "$ST/model/src/model.ml"
      if [ -f "$CASES/model/$ID/trigger.script.txt" ]; then
        cp -a "$CASES/model/$ID" "$ST/cal/$ID"; rm -f "$ST/cal/$ID/model.ml"; TRIG=" --trigger cal/$ID"; fi ;;
    *) echo "unknown ID $ID" >&2; continue ;;
  esac
  MSHA=$(sha256sum "$ST/model/src/model.ml" | cut -c1-16)
  if [ "$ID" = partb ]; then
    BODY="python3 tools/rs1/test/calibrate_ch2.py --cases cal/gen --build _build/default --out out/pb > out/partb.txt 2>&1; echo partb_rc=\$?"
    FETCH=(--fetch out/summary.txt --fetch out/partb.txt)
  else
    BODY="python3 tools/rs1/rs1run.py --seed-text '$SEED'$SETOPT --build _build/default --out out/run > out/run.log 2>&1; echo rs1run_rc=\$?
  tail -3 out/run.log
  echo findings_dirs=\$(ls out/run/findings 2>/dev/null | wc -l); ls out/run/findings 2>/dev/null | head -20"
    [ -n "$TRIG" ] && BODY="$BODY
  python3 tools/rs1/test/calibrate_ch2.py$TRIG --cases cal --build _build/default --out out/trig 2>&1; echo trigger_rc=\$?"
    FETCH=(--fetch out/summary.txt --fetch out/run/report.txt --fetch out/run/report.json --fetch out/run/perturb.tsv
           --fetch out/run/programs.tsv)
  fi
  CMD="mkdir -p out; {
  echo '# ID=$ID commit $COMMIT model.ml sha256 $MSHA'
  TZ=UTC date +'# container start utc %F %T'
  dune build tools/rs1/rs1sim.exe tools/asm/pasm.exe 2>&1 | tail -30; b=\${PIPESTATUS[0]}; echo build_rc=\$b
  if [ \$b = 0 ]; then
  $BODY
  fi
  TZ=UTC date +'# container end utc %F %T'; } > out/summary.txt 2>&1; cat out/summary.txt"
  echo "== $ID start local $(TZ=UTC date +'utc %F %T') model.ml $MSHA" | tee -a "$W/local.txt"
  "$REPO/env/remote/bm-run.sh" --src "$ST" --name "w3-rs1cal-$ID" --image protoemu-judge:w3 \
    --expect-image-id "$PROTOEMU_JUDGE_IMAGE_ID" --out "$OUT" "${FETCH[@]}" -- "$CMD" > "$OUT/bm-run.log" 2>&1
  rc=$?
  grep -h "^bm-run:" "$OUT/bm-run.log" | tee -a "$W/local.txt"
  "$REPO/env/remote/bm-run.sh" --cleanup --name "w3-rs1cal-$ID" 2>&1 | tail -1 | tee -a "$W/local.txt"
  echo "== $ID end rc=$rc local $(TZ=UTC date +'utc %F %T')" | tee -a "$W/local.txt"
  rm -rf "$ST"
done

#!/bin/bash
# W3-G driver (W3 plan row W3-G, decision 19): rerun every G1 package at ONE fixed commit, one bm-run container per
# part, and keep each part's command, full output, bm-run line (wall_s, lock_wait_s) and verdict in one directory.
#
# usage: test/w3g/run_all.sh COMMIT OUTDIR [PART...]      (from the repository root, on this host)
#   PART: model tools drand judges usb wp8b w3p wp8a rs1 (default: all, in this order)
#   COMMIT: the fixed commit (tag it first); every part stages `git archive COMMIT <paths>` and runs
#           test/w3g/parts.sh of that commit; the verdicts use test/w3g/w3g.py of that commit too.
#   Configuration of the judges part (not in any receipt outside docs/plans/w3-cal-ch2, which the driver's author
#   did not open): set in the environment or in test/w3g/config.sh (optional, sourced):
#     W3G_CAL1_CASES    batch-1 cases directory for test/judges/calibrate_ch2.py (repo-relative)
#     W3G_CAL2_CASES    USB batch-2 cases directory for test/usb_model/calibrate_ch2_usb.py
#     W3G_WP8BA_CMD     the WP8b batch-A runner command line (calibrate_wp8b.py with N12), run from the repo root
#     W3G_WP8BA_EXPECT  a regular expression its 221/221 summary line must match
#   Unset values make that step NOT CONFIGURED, which fails the judges part.
# Memory: each part's bm-run job declares --memory from memory() below (W9-QD-Q2 (a)): the measured mem_peak_mib of
#   docs/plans/w9/qd/raw/w3g-20261218060711 plus margin (rs1 1818 MiB -> 3g; every other part <= 187 MiB -> 1g), so the
#   parts can run beside other jobs instead of asking bm-run's default 6g.
# OUTDIR/<part>/: command.txt, output.txt (bm-run stdout and stderr, the bm-run line, the cleanup line),
#   fetched/out/ (the part's small results), result.json and verdict.txt (w3g.py judge);
# OUTDIR/summary.txt: the table part x result x wall_s x lock_wait_s. Exit 0 iff every part passes.
set -u
[ $# -ge 2 ] || { sed -n 2,20p "$0"; exit 2; }
COMMIT=$1 OUTDIR=$2; shift 2
PARTS=("$@"); [ ${#PARTS[@]} -gt 0 ] || PARTS=(model tools drand judges usb wp8b w3p wp8a rs1)
REPO=$(cd "$(dirname "$0")/../.." && pwd)
FULL=$(git -C "$REPO" rev-parse --verify "$COMMIT^{commit}") || { echo "w3g: no commit $COMMIT"; exit 2; }
SHORT=${FULL:0:12}
mkdir -p "$OUTDIR"; OUTDIR=$(cd "$OUTDIR" && pwd)
[ -f "$REPO/test/w3g/config.sh" ] && . "$REPO/test/w3g/config.sh"
STAMP=$(date -u +%Y%m%d%H%M%S)
VERS=$(git -C "$REPO" show "$FULL:env/versions.env")
id_of() { printf '%s\n' "$VERS" | sed -n "s/^$1=//p"; }
TOOLS="$OUTDIR/.w3g-$SHORT"; rm -rf "$TOOLS"; mkdir -p "$TOOLS"
git -C "$REPO" archive "$FULL" test/w3g | tar -x -C "$TOOLS"

paths() {
  case $1 in
    model)  echo "model test/w3g" ;;
    tools)  echo "dune-project model/dune-project model/src tools/modelrun tools/asm hw/isa tools/rs1 tools/ditto tools/drand docs/plans/2026-09-29-drand test/judges docs/plans/2026-11-14-rs1-table fw/host test/w3g" ;;
    drand)  echo "tools/drand docs/plans/2026-09-29-drand test/w3g" ;;
    judges) echo "." ;;      # a clean full archive: the ledger derives categories from the whole tree
    usb)    echo "dune-project model/dune-project model/src tools/modelrun tools/asm hw/isa tools/count fw/usb test/judges test/vendor/valentyusb test/usb_model probe/judges/usb-crc/usbcrc_check.py test/w3g" ;;
    wp8b)   echo "dune-project model/dune-project model/src tools/modelrun tools/asm hw/isa tools/count test/judges test/proto_model test/vendor/cocotbext-i2c probe/judges/i2c-defect fw/uart fw/spi fw/i2c fw/host test/w3g" ;;
    w3p)    echo "dune-project model/dune-project model/src tools/modelrun tools/asm hw/isa test/judges test/proto_model test/predefect test/vendor/cocotbext-i2c probe/judges/i2c-defect fw/i2c fw/host test/w3g" ;;
    wp8a)   echo "dune-project model/dune-project model/src tools/modelrun tools/ditto tools/asm hw/isa fw/usb test/judges test/vendor/valentyusb test/usb_model test/w3g" ;;
    rs1)    echo "dune-project model/dune-project model/src tools/modelrun tools/asm hw/isa tools/drand/drand_seed.py tools/rs1 test/judges/vcd1.py docs/plans/2026-11-14-rs1-table test/w3g" ;;
    *) return 1 ;;
  esac
}
memory() {  # bm-run --memory per part (W9-QD-Q2 (a)); see the header
  case $1 in
    rs1) echo 3g ;;
    *)   echo 1g ;;
  esac
}
image() {   # image tag and expected id: model in the HDL image (receipt 43), drand in its own, the rest in judge
  case $1 in
    model) echo "protoemu-hdl:w1-locked $(id_of PROTOEMU_HDL_IMAGE_ID)" ;;
    drand) echo "protoemu-drand:w3 $(id_of PROTOEMU_DRAND_IMAGE_ID)" ;;
    *)     echo "protoemu-judge:w3 $(id_of PROTOEMU_JUDGE_IMAGE_ID)" ;;
  esac
}

for part in "${PARTS[@]}"; do
  p=$(paths "$part") || { echo "w3g: unknown part $part"; exit 2; }
  read -r img want <<< "$(image "$part")"
  [ -n "$want" ] || { echo "w3g: no image id for $part in env/versions.env at $SHORT"; exit 2; }
  d="$OUTDIR/$part"; rm -rf "$d"; mkdir -p "$d/stage"
  # shellcheck disable=SC2086
  git -C "$REPO" archive "$FULL" $p | tar -x -C "$d/stage"
  if [ "$part" = judges ]; then
    { printf 'W3G_CAL1_CASES=%q\n' "${W3G_CAL1_CASES:-}"; printf 'W3G_CAL2_CASES=%q\n' "${W3G_CAL2_CASES:-}"
      printf 'W3G_WP8BA_CMD=%q\n' "${W3G_WP8BA_CMD:-}"; printf 'W3G_WP8BA_EXPECT=%q\n' "${W3G_WP8BA_EXPECT:-}"; } > "$d/stage/w3g.env"
  fi
  name="w3g-$part-$STAMP"
  mem=$(memory "$part")
  cmd="bash test/w3g/parts.sh $part $FULL"
  {
    echo "# W3-G part $part, commit $FULL, staged utc $(date -u '+%Y-%m-%d %H:%M:%S')"
    echo "# stage: git archive $FULL $p | tar -x -C <stage>"
    [ "$part" = judges ] && echo "# w3g.env:" && sed 's/^/#   /' "$d/stage/w3g.env"
    echo "env/remote/bm-run.sh --src <stage> --name $name --image $img --expect-image-id $want --memory $mem --out <outdir>/$part/fetched --fetch out -- '$cmd'"
  } > "$d/command.txt"
  echo "== w3g part $part ($name), utc $(date -u '+%Y-%m-%d %H:%M:%S')"
  "$REPO/env/remote/bm-run.sh" --src "$d/stage" --name "$name" --image "$img" --expect-image-id "$want" \
    --memory "$mem" --out "$d/fetched" --fetch out -- "$cmd" > "$d/output.txt" 2>&1
  echo "bm-run exit=$?" >> "$d/output.txt"
  "$REPO/env/remote/bm-run.sh" --cleanup --name "$name" >> "$d/output.txt" 2>&1
  rm -rf "$d/stage"
  grep -E "^bm-run: container" "$d/output.txt" | head -1
  python3 -B "$TOOLS/test/w3g/w3g.py" judge "$part" "$d" | tee "$d/verdict.txt"
done
echo "== summary (commit $FULL)"
python3 -B "$TOOLS/test/w3g/w3g.py" table "$OUTDIR" "${PARTS[@]}" | tee "$OUTDIR/summary.txt"
rc=${PIPESTATUS[0]}
rm -rf "$TOOLS"
exit $rc

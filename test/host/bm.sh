#!/bin/bash
# W7-P1 local launcher: stage a commit of the cocotb host bench and run test/host/run-host.sh on the build machine through
# env/remote/bm-run.sh (never wrapped in a local timeout). Output: the bm-run log on stdout; out/host of the run
# fetched into FETCHDIR/out/host. Environment passed on: HOST_LAYER, HOST_SEED (README §1), HOST_A1 (the A1 test
# list file, default test/host/A1.txt).
# W7-A1: --judge runs in protoemu-judge:w3 (PROTOEMU_JUDGE_IMAGE_ID of env/versions.env: the HDL image plus
# cocotbext-uart and cocotbext-spi) and stages what the A1 steps need besides (the assembler, firmware, the proto_model
# helpers, the W3 judges, the vendored cocotbext-i2c).
# usage: test/host/bm.sh --name NAME --limit SECONDS --fetch-dir FETCHDIR [--commit C] [--judge] STEP...
set -u
REPO=$(cd "$(dirname "$0")/../.." && pwd)
NAME= LIMIT= FD= C=HEAD JUDGE=0
while [ $# -gt 0 ]; do
  case $1 in
    --name) NAME=$2; shift 2 ;;
    --limit) LIMIT=$2; shift 2 ;;
    --fetch-dir) FD=$2; shift 2 ;;
    --commit) C=$2; shift 2 ;;
    --judge) JUDGE=1; shift ;;
    *) break ;;
  esac
done
[ -n "$NAME" ] && [ -n "$LIMIT" ] && [ -n "$FD" ] || { echo "usage: $0 --name N --limit S --fetch-dir D [--commit C] [TEST ...]"; exit 2; }
SHA=$(git -C "$REPO" rev-parse "$C") || exit 2
STAGE=$(mktemp -d "${TMPDIR:-/tmp}/w7p1-stage.XXXXXX")
PATHS="test/host fw/host tt/src test/models docs/plans/w6-f3pre/P/protoemu_chip.v"
IMG=()
if [ $JUDGE = 1 ]; then
  PATHS="$PATHS dune-project model/dune-project model/src tools/asm hw/isa fw/uart fw/spi fw/i2c test/proto_model"
  PATHS="$PATHS test/judges test/vendor/cocotbext-i2c"
  IMG=(--image protoemu-judge:w3 --expect-image-id "$(sed -n 's/^PROTOEMU_JUDGE_IMAGE_ID=//p' "$REPO/env/versions.env")")
fi
# shellcheck disable=SC2086
git -C "$REPO" archive "$SHA" $PATHS | tar -x -C "$STAGE" || exit 2
echo "bm.sh: staged $SHA ($(du -sh "$STAGE" | cut -f1)) start $(date -u +%FT%TZ)"
"$REPO/env/remote/bm-run.sh" --src "$STAGE" --name "$NAME" "${IMG[@]}" --limit "$LIMIT" --out "$FD" --fetch out/host \
  -- "HOST_LAYER=${HOST_LAYER:-on} ${HOST_SEED:+HOST_SEED=$HOST_SEED }${HOST_A1:+HOST_A1=$HOST_A1 }bash test/host/run-host.sh $SHA $*"
rc=$?
rm -rf "$STAGE"
echo "bm.sh: end $(date -u +%FT%TZ) rc=$rc"
exit $rc

#!/bin/bash
# W6-C5 local launcher: stage a commit of the record bench and run test/rec/run-bench.sh on the build machine through
# env/remote/bm-run.sh (never wrapped in a local timeout). Output: the bm-run log on stdout; out/rec of the run
# fetched into FETCHDIR/out/rec.
# usage: test/rec/bm.sh --name NAME --limit SECONDS --fetch-dir FETCHDIR [--commit C] [TEST ...]
set -u
REPO=$(cd "$(dirname "$0")/../.." && pwd)
NAME= LIMIT= FD= C=HEAD
while [ $# -gt 0 ]; do
  case $1 in
    --name) NAME=$2; shift 2 ;;
    --limit) LIMIT=$2; shift 2 ;;
    --fetch-dir) FD=$2; shift 2 ;;
    --commit) C=$2; shift 2 ;;
    *) break ;;
  esac
done
[ -n "$NAME" ] && [ -n "$LIMIT" ] && [ -n "$FD" ] || { echo "usage: $0 --name N --limit S --fetch-dir D [--commit C] [TEST ...]"; exit 2; }
SHA=$(git -C "$REPO" rev-parse "$C") || exit 2
STAGE=$(mktemp -d "${TMPDIR:-/tmp}/w6c5-stage.XXXXXX")
git -C "$REPO" archive "$SHA" dune-project model/dune-project model/src tools/modelrun tools/ditto tools/asm hw/isa \
  fw/uart tt/src test/models test/rec docs/plans/w6-f3pre/P/protoemu_chip.v | tar -x -C "$STAGE" || exit 2
echo "bm.sh: staged $SHA ($(du -sh "$STAGE" | cut -f1)) start $(date -u +%FT%TZ)"
"$REPO/env/remote/bm-run.sh" --src "$STAGE" --name "$NAME" --limit "$LIMIT" --out "$FD" --fetch out/rec \
  -- "RECRUN=$NAME bash test/rec/run-bench.sh $SHA $*"
rc=$?
rm -rf "$STAGE"
echo "bm.sh: end $(date -u +%FT%TZ) rc=$rc"
exit $rc

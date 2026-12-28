#!/usr/bin/env bash
# One-command product harden on the build machine (W6-F1 item N4, 2026-12-01). Contract: docs/plans/w6-f1/README.md.
# Stages a tree from COMMITTED files only (git archive), then runs env/harden/harden-job.sh in it through
# env/remote/bm-synth.sh --route B (project serial lock for the whole job, remote watchdog that docker-kills the driver,
# every LibreLane container and every container labelled for this run at --limit; host receipts and memory peak per
# run), and fetches out/ (pack, logs, summary) back.
#
# usage: env/harden/harden.sh --pin REV --name NAME --limit SECONDS --steps "STEP ..." --out DIR
#                             [--view FILE --design-id 0xXXXXXXXX] [--add LOCAL:REL ...] [--set KEY=VALUE ...]
#                             [--pkg REV] [--stage-only]
#   --pin REV       the hardware pin: tt/src/tt_um_hgdfub_protoemu.v and tt/src/protoemu_chip.v come from REV
#   --view FILE     a generated chip view to harden instead of REV's tt/src/protoemu_chip.v (e.g. the P view with its
#                   design ID); --design-id is then required and must be carried by FILE
#   --design-id ID  required: the design ID the chip to harden must carry as READ returns it (0x38 ID_H = ID[31:16],
#                   0x39 ID_L = ID[15:0]; rule in env/harden/design-id.sh), checked here and again by the job's prep
#   --pkg REV       where the harden files come from (default HEAD): env/harden, env/versions.env, env/tt-fetch-pinned.sh,
#                   tt/info.yaml, tt/harden, tools/gates, tools/synth, test/tt (config check, geometry check, gl test),
#                   probe/sram (macro views, port views, SRAM models, classifier, geometry checker). probe/sram must be
#                   identical at --pin and --pkg (the frozen macro files), else the wrapper refuses.
#   --add LOCAL:REL copy a local file into the staged tree at REL (test inputs: HJ_GL_NETLIST, HJ_PC_GDS, HJ_PC_LEF, HJ_PC_INFO, limits)
#                   in a folder of its own (e.g. inputs/): REL may not start with env/ tt/ tools/ test/ probe/ out/ or be
#                   DESIGN_ID PKG PIN hj.env SHA256SUMS, may not exist yet, plain names only (W6-F1d, 2026-12-02)
#   --set KEY=VALUE an HJ_* variable for the job (written to hj.env; VALUE without ' or " or newlines)
#   --stage-only    build and check the staged tree in --out/stage and stop (no build machine); every refusal below
#                   applies as in a real run (--name, --limit and --steps are required and checked: W6-F1c, 2026-12-02)
# The staged tree carries SHA256SUMS (the job checks it first), PKG, PIN, DESIGN_ID and hj.env. Prints
# "HARDEN stage ...", the bm-synth output (host receipts, memory peak, "bm-synth: container rc=..."), the job's HJ lines,
# and last "HARDEN DONE rc=N job_sha256=... pkg=... pin=... out=DIR". Exit: the job's rc (0 iff HJ SUMMARY fail=0),
# 124 at the limit, 2 on a wrapper error. Never wrap this in a local `timeout` (bm-synth's watchdog is the limit).
set -uo pipefail
die() { echo "harden: $*" >&2; exit 2; }
REPO=$(git -C "$(dirname "$0")" rev-parse --show-toplevel) || { echo "harden: not inside the repository" >&2; exit 2; }
PIN= NAME= LIMIT= STEPS= OUTD= VIEW= DID= PKG=HEAD STAGE_ONLY=0
ADDS=() SETS=()
while [ $# -gt 0 ]; do
  case $1 in
    --pin) PIN=$2; shift 2 ;;
    --name) NAME=$2; shift 2 ;;
    --limit) LIMIT=$2; shift 2 ;;
    --steps) STEPS=$2; shift 2 ;;
    --out) OUTD=$2; shift 2 ;;
    --view) VIEW=$2; shift 2 ;;
    --design-id) DID=$2; shift 2 ;;
    --pkg) PKG=$2; shift 2 ;;
    --add) ADDS+=("$2"); shift 2 ;;
    --set) SETS+=("$2"); shift 2 ;;
    --stage-only) STAGE_ONLY=1; shift ;;
    *) die "unknown argument: $1" ;;
  esac
done
[ -n "$PIN" ] || die "--pin is required"
[ -n "$OUTD" ] || die "--out is required"
PINC=$(git -C "$REPO" rev-parse --verify -q "$PIN^{commit}") || die "--pin $PIN is not a commit"
PKGC=$(git -C "$REPO" rev-parse --verify -q "$PKG^{commit}") || die "--pkg $PKG is not a commit"
# the run arguments are refused in both modes, --stage-only included (W6-F1c item 4, ruling W6-30, blind cases W6-E H15-H18)
[[ $NAME =~ ^[A-Za-z0-9._-]+$ ]] || die "--name must match [A-Za-z0-9._-]+ (got '$NAME')"
[[ $LIMIT =~ ^[1-9][0-9]*$ ]] || die "--limit SECONDS is required (a positive integer)"
[ -n "$STEPS" ] || die "--steps is required"
for s in $STEPS; do [[ $s =~ ^[a-z0-9]+$ ]] || die "bad step name '$s'"; done
# shellcheck source=env/harden/design-id.sh
. "$REPO/env/harden/design-id.sh" || die "cannot read env/harden/design-id.sh"
STAGED_PATHS="env/harden env/versions.env env/tt-fetch-pinned.sh tt/info.yaml tt/harden tools/gates tools/synth test/tt probe/sram"
git -C "$REPO" diff --quiet "$PINC" "$PKGC" -- probe/sram/src probe/sram/macros probe/sram/test/models \
  || die "probe/sram/{src,macros,test/models} differ between --pin $PIN and --pkg $PKG (frozen macro files)"
mkdir -p "$OUTD" || die "cannot create $OUTD"
OUTD=$(cd "$OUTD" && pwd)
ST=$OUTD/stage
rm -rf "$ST" && mkdir -p "$ST" || die "cannot create $ST"
# shellcheck disable=SC2086
git -C "$REPO" archive "$PKGC" $STAGED_PATHS | tar -x -C "$ST" || die "git archive of $PKG failed"
git -C "$REPO" archive "$PINC" tt/src/tt_um_hgdfub_protoemu.v tt/src/protoemu_chip.v | tar -x -C "$ST" || die "git archive of $PIN tt/src failed"
[ -s "$ST/env/harden/harden-job.sh" ] || die "env/harden/harden-job.sh is not committed at --pkg $PKG"
bin16() { local n=$1 s="" i; for i in $(seq 15 -1 0); do s+=$(( (n >> i) & 1 )); done; echo "$s"; }
if [ -n "$VIEW" ]; then
  [ -s "$VIEW" ] || die "--view $VIEW is not a file"
  [ -n "$DID" ] || die "--view needs --design-id"
  cp "$VIEW" "$ST/tt/src/protoemu_chip.v"
fi
[[ $DID =~ ^0x[0-9A-Fa-f]{8}$ ]] || die "--design-id must be 0x followed by 8 hex digits (got '$DID')"
id=$((DID)); lo=$(bin16 $((id & 0xFFFF))); hi=$(bin16 $(((id >> 16) & 0xFFFF)))
idm=$(design_id_check "$ST/tt/src/protoemu_chip.v" "$DID") \
  || die "the chip to harden does not carry design ID $DID (16'b$hi, 16'b$lo): $idm"
printf '%s\n' "$DID" > "$ST/DESIGN_ID"
echo "$PKGC" > "$ST/PKG"; echo "$PINC" > "$ST/PIN"
# --add may not replace or extend what this wrapper stages or checks, nor plant files in the job's out/ (W6-F1d item 2,
# ruling W6-33 (2), blind cases W6-E part 3 K02-K05: an --add over DESIGN_ID or tt/src/protoemu_chip.v was staged after
# the checks above, exit 0): the first component of REL must not be a top-level folder of the archive (env tt tools test
# probe), one of the files written here (DESIGN_ID PKG PIN hj.env SHA256SUMS) or out; REL is plain names joined by '/'
# (no '.', '..' or empty component) and must not exist in the stage yet. Test inputs go to their own folders (nl/,
# inputs/).
ADD_RESERVED=" env tt tools test probe out DESIGN_ID PKG PIN hj.env SHA256SUMS "
for a in "${ADDS[@]}"; do
  src=${a%%:*} rel=${a#*:}
  [ -f "$src" ] || die "--add $src is not a file"
  case $rel in ''|/*|*..*) die "--add REL must be a relative path without '..' (got '$rel')" ;; esac
  [[ $rel =~ ^[A-Za-z0-9_-][A-Za-z0-9._-]*(/[A-Za-z0-9_-][A-Za-z0-9._-]*)*$ ]] \
    || die "--add REL must be a relative path of plain names [A-Za-z0-9._-] joined by '/', no '.' or empty component (got '$rel')"
  [[ $ADD_RESERVED != *" ${rel%%/*} "* ]] \
    || die "--add destination '$rel' is inside what harden.sh stages or checks (env/ tt/ tools/ test/ probe/, DESIGN_ID PKG PIN hj.env SHA256SUMS) or the job's out/; put test inputs in another folder (e.g. inputs/)"
  [ ! -e "$ST/$rel" ] && [ ! -L "$ST/$rel" ] || die "--add destination '$rel' already exists in the staged tree"
  mkdir -p "$ST/$(dirname "$rel")" && cp "$src" "$ST/$rel" || die "cannot copy $src to $rel"
done
# what the stage line and the job read is what was checked above (W6-F1d item 2): the staged DESIGN_ID is --design-id
# and the staged chip carries it by the READ rule
[ "$(cat "$ST/DESIGN_ID")" = "$DID" ] || die "staged DESIGN_ID '$(cat "$ST/DESIGN_ID")' is not --design-id $DID"
idm=$(design_id_check "$ST/tt/src/protoemu_chip.v" "$(cat "$ST/DESIGN_ID")") \
  || die "the staged chip does not carry the staged DESIGN_ID $(cat "$ST/DESIGN_ID"): $idm"
: > "$ST/hj.env"
for kv in "${SETS[@]}"; do
  k=${kv%%=*} v=${kv#*=}
  [[ $k =~ ^HJ_[A-Z0-9_]+$ ]] || die "--set key must look like HJ_NAME (got '$k')"
  [[ $v != *"'"* && $v != *'"'* && $v != *$'\n'* ]] || die "--set value must not contain quotes (' or \") or newlines"
  printf "export %s='%s'\n" "$k" "$v" >> "$ST/hj.env"
done
(cd "$ST" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)
JOBSHA=$(sha256sum "$ST/env/harden/harden-job.sh" | cut -c1-64)
echo "HARDEN stage $ST: pkg $PKGC pin $PINC design ID $(cat "$ST/DESIGN_ID") chip $(sha256sum "$ST/tt/src/protoemu_chip.v" | cut -c1-16) job_sha256 $JOBSHA files $(wc -l < "$ST/SHA256SUMS") sums $(sha256sum "$ST/SHA256SUMS" | cut -c1-16)"
[ $STAGE_ONLY = 1 ] && { echo "HARDEN STAGED (stage only) $ST"; exit 0; }

rc=0
"$REPO/env/remote/bm-synth.sh" --route B --src "$ST" --name "$NAME" --limit "$LIMIT" --out "$OUTD" --fetch out \
  -- "bash env/harden/harden-job.sh $STEPS" || rc=$?
echo "HARDEN DONE rc=$rc job_sha256=$JOBSHA pkg=$PKGC pin=$PINC out=$OUTD/out"
exit $rc

#!/usr/bin/env bash
# tools/coverage/stage-refs.sh (W6-C3 round 3, role 乙, 2026-12-02; ruling W6-57; tools/coverage/README.md C.26): make a
# build-machine stage self-sufficient for tools/coverage/closure_report.py. Every runner that stages a tree holding the
# tool calls it after its own staging (and after it removes raw/ directories): the stage's own tool lists the files it
# reads by itself (--list-refs: fixed inputs, its calibration row's raw output and run record, the files the pinned
# tables cite), this script copies each missing one that COMMIT holds from `git archive COMMIT` into the stage, and
# lists again. Runs locally, before the build-machine lock: a stage that still lacks a file fails here in seconds.
#
#   usage: tools/coverage/stage-refs.sh STAGE COMMIT [REPO]
#   STAGE   the stage root (holds tools/coverage/closure_report.py of COMMIT)
#   COMMIT  the commit the stage was made from (the files are taken from it, never from the working tree)
#   REPO    the repository (default: the one of the current directory); its tools/hostguard/hostguard.sh runs python3
# Output: "STAGE-REFS ADD <path>" per file copied, "STAGE-REFS MISSING <path> <why>" per file still missing, last line
# "STAGE-REFS OK refs=<n> added=<k>" (exit 0) or "STAGE-REFS FAIL ..." (exit 1); "STAGE-REFS SKIP <why>" (exit 0) when
# the staged tool has no --list-refs (a commit before C.26: nothing to list); exit 2 on a usage error.
set -u
[ $# -ge 2 ] && [ $# -le 3 ] || { echo "usage: stage-refs.sh STAGE COMMIT [REPO]" >&2; exit 2; }
stage=$1 commit=$2
repo=${3:-$(git rev-parse --show-toplevel)} || exit 2
[ -d "$stage" ] || { echo "stage-refs.sh: $stage is not a directory" >&2; exit 2; }
git -C "$repo" rev-parse --verify -q "$commit^{commit}" > /dev/null || { echo "stage-refs.sh: $commit is not a commit" >&2; exit 2; }
tool=$stage/tools/coverage/closure_report.py
[ -f "$tool" ] || { echo "STAGE-REFS SKIP no tools/coverage/closure_report.py in the stage"; exit 0; }
grep -q -- '--list-refs' "$tool" || { echo "STAGE-REFS SKIP the staged closure_report.py has no --list-refs (before README C.26)"; exit 0; }
lr() { PYTHONDONTWRITEBYTECODE=1 HG_WALL=300 "$repo/tools/hostguard/hostguard.sh" python3 -I "$tool" --root "$stage" --list-refs; }
out=$(lr)
rc=$?
case $rc in 0 | 1) ;; *) echo "STAGE-REFS FAIL --list-refs exit $rc: $(printf '%s\n' "$out" | tail -n 3 | tr '\n' ' ')"; exit 1 ;; esac
add=()
while IFS=$'\t' read -r k path st _why; do
  [ "$k" = REF ] && [ "$st" = MISSING ] || continue
  case /$path/ in //* | */../* | */./*) continue ;; esac  # a path that leaves the stage cannot be staged; it stays missing
  git -C "$repo" cat-file -e "$commit:$path" 2> /dev/null && add+=("$path")
done <<< "$out"
if [ ${#add[@]} -gt 0 ]; then
  git -C "$repo" archive "$commit" "${add[@]}" | tar -x -C "$stage" || { echo "STAGE-REFS FAIL git archive $commit of ${add[*]}"; exit 1; }
  printf 'STAGE-REFS ADD %s\n' "${add[@]}"
fi
out=$(lr)
rc=$?
n=$(printf '%s\n' "$out" | sed -n 's/^REFS\trefs=\([0-9]*\)\t.*/\1/p')
if [ $rc = 0 ]; then
  echo "STAGE-REFS OK refs=${n:-?} added=${#add[@]}"
  exit 0
fi
printf '%s\n' "$out" | awk -F'\t' '$1 == "REF" && $3 == "MISSING" { print "STAGE-REFS MISSING " $2 " " $4 }'
echo "STAGE-REFS FAIL --list-refs exit $rc, missing=$(printf '%s\n' "$out" | grep -c $'^REF\t.*\tMISSING')"
exit 1

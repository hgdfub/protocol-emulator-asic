#!/bin/bash
# tools/gd/hwdiff.sh - G-D check "git diff rtl-freeze -- hw/ src/*.v is empty" (design v1:279; W9-GD item 2).
#
# In this repository the Tiny Tapeout project's src/ is tt/src/ and its src/config.json is tt/harden/config.json.
# The check is tree-to-tree between the commit the freeze tag peels to (F) and the evaluated revision (R), with git
# pathspecs instead of the shell glob of the design text: a shell-expanded src/*.v lists only files that exist now,
# so a deleted or renamed .v would slip through.
#   FAIL (exit 1): any add, delete, rename, mode or content change under hw/ or tt/src/ (any file, any depth)
#                  between F and R; a symlink under hw/ or tt/src/ in F or R (its target could change unseen);
#                  top_module or source_files of tt/info.yaml differ between F and R; the tag does not peel to
#                  --expect-commit; when R is the commit HEAD points to (however --rev is spelled, or absent):
#                  modified, staged or untracked (not ignored) files in those paths or in tt/info.yaml in the working
#                  tree, or an assume-unchanged / skip-worktree flag there (they hide changes from git status).
#                  Replace objects (git replace) are ignored (GIT_NO_REPLACE_OBJECTS=1). The working tree is
#                  compared by content, not through git's stat cache: every file of R in those paths and
#                  tt/info.yaml must exist with the same type and executable bit and the same blob hash without
#                  filters; the index is compared with R; git runs with core.fsmonitor=false (no repo hook runs).
#   PASS (exit 0): none of these. Changes under tt/harden/ (config.json: design v1 §13 record, gate level re-run on
#                  the final netlist) or elsewhere in tt/info.yaml are printed as NOTE lines, and so is a missing
#                  --expect-commit (a moved tag is then not detected; gate runs must give it).
#   exit 2: usage error, not a repository, tag or revision missing.
# Usage: hwdiff.sh [--repo DIR] [--tag NAME] [--rev REV] [--expect-commit ID]   (defaults: ., rtl-freeze, HEAD)
set -euo pipefail
export GIT_NO_REPLACE_OBJECTS=1

repo=. tag=rtl-freeze rev= expect=
usage() { echo "usage: hwdiff.sh [--repo DIR] [--tag NAME] [--rev REV] [--expect-commit ID]" >&2; exit 2; }
while [ $# -gt 0 ]; do
  case $1 in
    --repo) [ $# -ge 2 ] || usage; repo=$2; shift 2 ;;
    --tag) [ $# -ge 2 ] || usage; tag=$2; shift 2 ;;
    --rev) [ $# -ge 2 ] || usage; rev=$2; shift 2 ;;
    --expect-commit) [ $# -ge 2 ] || usage; expect=$2; shift 2 ;;
    *) usage ;;
  esac
done

g() { git -C "$repo" --no-optional-locks -c core.fsmonitor=false -c core.untrackedCache=false "$@"; }
err() { echo "ERROR: $*" >&2; exit 2; }

g rev-parse --git-dir >/dev/null 2>&1 || err "not a git repository: $repo"
F=$(g rev-parse --verify --quiet --end-of-options "refs/tags/$tag^{commit}") || err "tag $tag does not exist or does not peel to a commit"
[ -n "$rev" ] || rev=HEAD
R=$(g rev-parse --verify --quiet --end-of-options "$rev^{commit}") || err "revision $rev is not a commit"
HEADC=$(g rev-parse --verify --quiet "HEAD^{commit}" || true)
worktree=0
if [ "$R" = "$HEADC" ]; then worktree=1; fi

fail=0
say_fail() { echo "FAIL: $*"; fail=1; }

if [ -n "$expect" ] && [ "$F" != "$expect" ]; then
  say_fail "tag $tag peels to $F, not to the recorded freeze commit $expect"
fi

RTL=(hw/ tt/src/)

changed=$(g diff --no-renames --name-status "$F" "$R" -- "${RTL[@]}")
if [ -n "$changed" ]; then
  say_fail "RTL paths differ between $tag ($F) and $rev ($R):"
  printf '%s\n' "$changed" | sed 's/^/  /'
fi

links=$( { g ls-tree -r "$F" -- "${RTL[@]}"; g ls-tree -r "$R" -- "${RTL[@]}"; } | awk '$1 == "120000" { sub(/^[^\t]*\t/, ""); print }' | sort -u)
if [ -n "$links" ]; then
  say_fail "symlinks in RTL paths (their targets are not checked):"
  printf '%s\n' "$links" | sed 's/^/  /'
fi

# top_module and source_files of tt/info.yaml (a source list pointing elsewhere would bypass the path check)
info_keys() {  # info_keys COMMIT: print "top_module ..." and one "source_file ..." line per list entry
  local text
  text=$(g show "$1:tt/info.yaml" 2>/dev/null) || { echo "missing tt/info.yaml"; return 0; }
  printf '%s\n' "$text" | awk '
    /^[[:space:]]*top_module:/ { v = $0; sub(/^[[:space:]]*top_module:[[:space:]]*/, "", v); sub(/[[:space:]]*#.*$/, "", v); print "top_module " v; next }
    /^[[:space:]]*source_files:/ { inlist = 1; next }
    inlist && /^[[:space:]]*#/ { next }
    inlist && /^[[:space:]]*-/ { v = $0; sub(/^[[:space:]]*-[[:space:]]*/, "", v); sub(/[[:space:]]*#.*$/, "", v); print "source_file " v; next }
    inlist && /^[[:space:]]*$/ { next }
    inlist { inlist = 0 }'
}
kf=$(info_keys "$F") kr=$(info_keys "$R")
if [ "$kf" != "$kr" ]; then
  say_fail "tt/info.yaml top_module/source_files differ between $tag and $rev:"
  diff <(printf '%s\n' "$kf") <(printf '%s\n' "$kr") | sed 's/^/  /' || true
fi

if [ "$worktree" -eq 1 ]; then
  WT=("${RTL[@]}" tt/info.yaml)
  dirty=$( {
    g diff-index --cached --no-renames --no-ext-diff --name-status "$R" -- "${WT[@]}" | sed 's/^/staged /'
    g ls-files --others --exclude-standard -- "${WT[@]}" | sed 's/^/untracked /'
    g ls-tree -r -z "$R" -- "${WT[@]}" | while IFS= read -r -d '' ent; do
      meta=${ent%%$'\t'*}; path=${ent#*$'\t'}
      read -r mode _ oid <<<"$meta"
      f=$repo/$path
      if [ -L "$f" ] || [ ! -f "$f" ]; then echo "missing-or-not-a-file $path"; continue; fi
      if [ "$mode" = 100755 ] && [ ! -x "$f" ]; then echo "mode $path"; continue; fi
      if [ "$mode" = 100644 ] && [ -x "$f" ]; then echo "mode $path"; continue; fi
      h=$(g hash-object --no-filters -- "$path")
      [ "$h" = "$oid" ] || echo "content $path"
    done
  } )
  if [ -n "$dirty" ]; then
    say_fail "working tree has uncommitted or untracked files in RTL paths or tt/info.yaml:"
    printf '%s\n' "$dirty" | sed 's/^/  /'
  fi
  flagged=$(g ls-files -v -- "${RTL[@]}" tt/info.yaml | awk 'substr($0, 1, 1) ~ /[a-zS]/')
  if [ -n "$flagged" ]; then
    say_fail "assume-unchanged or skip-worktree flags in RTL paths or tt/info.yaml (they hide working-tree changes):"
    printf '%s\n' "$flagged" | sed 's/^/  /'
  fi
fi

notes=$(g diff --no-renames --name-status "$F" "$R" -- tt/harden/ tt/info.yaml)
if [ -n "$notes" ]; then
  echo "NOTE: outside the RTL check but changed since $tag (tt/harden/config.json: design v1 §13 record and a gate-level re-run on the final netlist):"
  printf '%s\n' "$notes" | sed 's/^/  /'
fi

if [ -z "$expect" ]; then
  echo "NOTE: no --expect-commit given, so a moved $tag tag would not be detected (gate runs must give the recorded freeze commit)"
fi

if [ "$fail" -ne 0 ]; then exit 1; fi
if [ "$worktree" -eq 1 ]; then wt=" and the working tree is clean there"; else wt=""; fi
echo "PASS: no change under hw/ or tt/src/, no symlink there, same top_module/source_files, between $tag ($F) and $rev ($R)$wt"

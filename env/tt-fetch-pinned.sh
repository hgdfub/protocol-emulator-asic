# shellcheck shell=bash
# tt_fetch_pinned URL DIR SHA: make DIR a checkout of commit SHA of the git repository URL, fetched BY SHA (never by
# branch name) and checked: HEAD must equal SHA afterwards (W4-K step K2, 2026-11-21, main-session ruling 49).
# Why: TT_TEMPLATE_REF b86a2a78 of env/versions.env is no longer reachable from the template's branches (cmos5l moved
# to 231f26a5; git ls-remote 2026-11-21), so "git clone URL; git checkout SHA" fails with "reference is not a tree"
# (run docs/plans/w4-k/raw/synB-20261121131815.txt). Every script that fetches the TT template or tt-support-tools
# sources this file and calls tt_fetch_pinned (checked by env/test-tt-fetch-pinned.sh, case static).
#   SHA must be a full 40-hex commit id; DIR must not exist or be empty; the remote 'origin' is URL afterwards
#   (tt_tool reads it; callers may set-url a placeholder). The server must serve the commit by id (GitHub does).
# Prints "tt_fetch_pinned: URL @ SHA -> DIR" on success; any failure prints its reason on stderr and returns 1.
tt_fetch_pinned() {
  if [ $# -ne 3 ]; then echo "tt_fetch_pinned: usage: tt_fetch_pinned URL DIR SHA" >&2; return 1; fi
  local url=$1 dir=$2 sha=$3 head
  if ! [[ $sha =~ ^[0-9a-f]{40}$ ]]; then echo "tt_fetch_pinned: '$sha' is not a full 40-hex commit id" >&2; return 1; fi
  if [ -e "$dir" ] && [ -n "$(ls -A "$dir" 2>/dev/null)" ]; then echo "tt_fetch_pinned: $dir exists and is not empty" >&2; return 1; fi
  if ! { git -c init.defaultBranch=main init -q "$dir" && git -C "$dir" remote add origin "$url" \
         && git -C "$dir" fetch -q origin "$sha" \
         && git -C "$dir" -c advice.detachedHead=false checkout -q --detach FETCH_HEAD; }; then
    echo "tt_fetch_pinned: fetch of $sha from $url into $dir failed" >&2; return 1
  fi
  head=$(git -C "$dir" rev-parse HEAD 2>/dev/null)
  if [ "$head" != "$sha" ]; then echo "tt_fetch_pinned: $dir HEAD is '$head', the pin is $sha" >&2; return 1; fi
  echo "tt_fetch_pinned: $url @ $sha -> $dir"
}

#!/usr/bin/env bash
# Tests for env/tt-fetch-pinned.sh (W4-K step K2, 2026-11-21, written before the helper; main-session ruling 49: the
# template pin TT_TEMPLATE_REF b86a2a78 no longer comes with a plain clone, so every script that clones the TT template
# fetches the pinned commit by SHA and checks HEAD).
# Dynamic cases, local and hermetic: a fake upstream (a bare repository in a temp dir, file:// URL) in which the pinned
# commit A is no longer reachable from any branch (its branch was force-moved to a new root commit B, as the template's
# cmos5l branch moved off b86a2a78) and uploadpack.allowAnySHA1InWant is on (GitHub serves such a commit by SHA: run
# docs/plans/w4-k/raw/synB2-20261121132201.txt fetched b86a2a78 that way).
#   pin-unreachable  tt_fetch_pinned URL DIR A: rc 0, HEAD = A, the worktree holds A's file and not B's
#   pin-on-branch    the branch head B as the pin: rc 0, HEAD = B
#   remote-origin    after success, remote origin = URL (tt_tool reads the remote)
#   wrong-sha        a full-length id that is not in the repository: rc != 0, no checkout of the branch head
#   short-sha        the abbreviated id of A: rc != 0 (full 40-hex ids only)
#   dir-not-empty    DIR holds a file: rc != 0 and the file is untouched
# Static check (the callers): every tracked shell script outside probe/, docs/plans/w4-k/{bad,raw}/, the helper and
#   this test that names the repository github.com/TinyTapeout/ttihp-verilog-template or .../tt-support-tools has no 'git clone' of it, sources
#   tt-fetch-pinned.sh and calls tt_fetch_pinned. probe/ is out of scope: probe and spike files are frozen (W4 plan
#   定11); probe/hardcaml-spike/scripts/tt-config-check.sh still clones by branch and is reported, not changed.
# usage: tools/hostguard/hostguard.sh env/test-tt-fetch-pinned.sh
#   TT_FETCH_UNDER_TEST=<path>  the dynamic cases against another copy of the helper (red on stated bad copies)
#   TT_FETCH_CASES="<name> ..." only these cases (default all; the static check is case "static")
# Prints PASS/FAIL per case and "TT-FETCH-TEST SUMMARY ok=N wrong=M"; exit 0 iff wrong=0. Every git command runs
# against local paths only (no network).
set -uo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
SUT=${TT_FETCH_UNDER_TEST:-$REPO/env/tt-fetch-pinned.sh}
ONLY=${TT_FETCH_CASES:-}
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
ok=0 wrong=0
want() { [ -z "$ONLY" ] || grep -qw -- "$1" <<<"$ONLY"; }
pass() { echo "PASS $1${2:+ ($2)}"; ok=$((ok + 1)); }
fail() { echo "FAIL $1: $2"; wrong=$((wrong + 1)); }
G() { git -c user.name=t -c user.email=t@localhost -c init.defaultBranch=main -c advice.detachedHead=false "$@"; }

# the fake upstream
G init -q --bare "$T/up.git"
G -C "$T/up.git" config uploadpack.allowAnySHA1InWant true
G init -q "$T/w"; echo A > "$T/w/a.txt"; G -C "$T/w" add a.txt; G -C "$T/w" commit -qm A
A=$(G -C "$T/w" rev-parse HEAD)
G -C "$T/w" push -q "$T/up.git" HEAD:refs/heads/main
G -C "$T/w" checkout -q --orphan new; G -C "$T/w" rm -q -f a.txt; echo B > "$T/w/b.txt"; G -C "$T/w" add b.txt; G -C "$T/w" commit -qm B
B=$(G -C "$T/w" rev-parse HEAD)
G -C "$T/w" push -q -f "$T/up.git" HEAD:refs/heads/main
URL=file://$T/up.git
# the fixture itself: a plain clone does not contain A (else the case would not model the template)
G clone -q "$URL" "$T/plain" 2>/dev/null
if G -C "$T/plain" cat-file -e "$A^{commit}" 2>/dev/null; then echo "FIXTURE BROKEN: a plain clone holds A"; exit 2; fi
[ "$(G -C "$T/plain" rev-parse HEAD)" = "$B" ] || { echo "FIXTURE BROKEN: branch head is not B"; exit 2; }

fetch() { # DIR SHA -> rc; the helper runs in a fresh bash that only sources it
  bash -c '. "$1" && tt_fetch_pinned "$2" "$3" "$4"' fetch "$SUT" "$URL" "$1" "$2" > "$T/out" 2>&1
}
head_of() { G -C "$1" rev-parse HEAD 2>/dev/null; }

if want pin-unreachable; then
  fetch "$T/d1" "$A"; rc=$?
  if [ $rc = 0 ] && [ "$(head_of "$T/d1")" = "$A" ] && [ -f "$T/d1/a.txt" ] && [ ! -e "$T/d1/b.txt" ]; then pass pin-unreachable "HEAD $A"
  else fail pin-unreachable "rc=$rc HEAD=$(head_of "$T/d1") want $A; $(tail -n 2 "$T/out" | tr '\n' ' ')"; fi
fi
if want pin-on-branch; then
  fetch "$T/d2" "$B"; rc=$?
  if [ $rc = 0 ] && [ "$(head_of "$T/d2")" = "$B" ]; then pass pin-on-branch; else fail pin-on-branch "rc=$rc HEAD=$(head_of "$T/d2") want $B; $(tail -n 2 "$T/out" | tr '\n' ' ')"; fi
fi
if want remote-origin; then
  fetch "$T/d3" "$A"; rc=$?
  u=$(G -C "$T/d3" remote get-url origin 2>/dev/null)
  if [ $rc = 0 ] && [ "$u" = "$URL" ]; then pass remote-origin; else fail remote-origin "rc=$rc origin='$u' want $URL"; fi
fi
if want wrong-sha; then
  W=0123456789abcdef0123456789abcdef01234567
  fetch "$T/d4" "$W"; rc=$?
  h=$(head_of "$T/d4")
  if [ $rc != 0 ] && [ "$h" != "$B" ]; then pass wrong-sha "rc=$rc: $(tail -n 1 "$T/out" | cut -c1-120)"; else fail wrong-sha "rc=$rc HEAD=$h (must fail and not check out the branch head)"; fi
fi
if want short-sha; then
  fetch "$T/d5" "${A:0:12}"; rc=$?
  if [ $rc != 0 ]; then pass short-sha "rc=$rc: $(tail -n 1 "$T/out" | cut -c1-120)"; else fail short-sha "rc=0 for an abbreviated id (HEAD=$(head_of "$T/d5"))"; fi
fi
if want dir-not-empty; then
  mkdir -p "$T/d6"; echo keep > "$T/d6/mine.txt"
  fetch "$T/d6" "$A"; rc=$?
  if [ $rc != 0 ] && [ "$(cat "$T/d6/mine.txt")" = keep ] && [ ! -e "$T/d6/a.txt" ]; then pass dir-not-empty "rc=$rc"; else fail dir-not-empty "rc=$rc (must refuse and leave DIR alone)"; fi
fi

if want static; then
  pat='github\.com/TinyTapeout/(ttihp-verilog-template|tt-support-tools)'
  n=0 bad=""
  while IFS= read -r f; do
    case $f in probe/*|docs/plans/w4-k/bad/*|docs/plans/w4-k/raw/*|env/tt-fetch-pinned.sh|env/test-tt-fetch-pinned.sh) continue ;; esac
    grep -qE "$pat" "$REPO/$f" || continue
    n=$((n + 1))
    if grep -nE "git( -C [^ ]+)? clone[^|;&]*$pat" "$REPO/$f" >/dev/null; then bad+=" $f(clones by URL: line $(grep -nE "git( -C [^ ]+)? clone[^|;&]*$pat" "$REPO/$f" | head -1 | cut -d: -f1))"
    elif ! grep -qE '(^|[;&|[:space:]])(source|\.) +[^ ]*tt-fetch-pinned\.sh' "$REPO/$f"; then bad+=" $f(does not source tt-fetch-pinned.sh)"
    elif ! grep -qE '(^|[;&|[:space:]!{(])tt_fetch_pinned ' "$REPO/$f"; then bad+=" $f(no tt_fetch_pinned call)"; fi
  done < <(git -C "$REPO" ls-files '*.sh')
  if [ $n = 0 ]; then fail static "no tracked script names the template or tt-support-tools (the check would be vacuous)"
  elif [ -z "$bad" ]; then pass static "$n scripts fetch the template / tt-support-tools only through tt_fetch_pinned"
  else fail static "$n scripts name the repositories; wrong:$bad"; fi
fi
echo "TT-FETCH-TEST SUMMARY ok=$ok wrong=$wrong"
[ $wrong = 0 ]

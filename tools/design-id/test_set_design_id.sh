#!/usr/bin/env bash
# Tests for tools/design-id/set_design_id.py (W4-K step K1, 2026-11-21, written before the script): the three
# calibrations of tape.md §7 ("changing one source byte must change the ID; changing only the ID constant must not;
# adding an empty file must change it") and the writer's own contract (exactly the one 'let value = 0x........' line
# of the ID file changes; refusals). Fixture: a copy of hw/ of a commit (git archive), never the working tree.
#   usage: tools/hostguard/hostguard.sh tools/design-id/test_set_design_id.sh [COMMIT]   (default HEAD)
#   SET_ID_UNDER_TEST=<path>  run against another copy of the script (red checks on stated bad copies)
# Prints PASS/FAIL per case and "SET-ID-TEST SUMMARY ok=N wrong=M"; exit 0 iff wrong=0.
set -uo pipefail
repo=$(cd "$(dirname "$0")/../.." && pwd)
SUT=${SET_ID_UNDER_TEST:-$repo/tools/design-id/set_design_id.py}
commit=${1:-HEAD}
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
ok=0 wrong=0
pass() { echo "PASS $1"; ok=$((ok + 1)); }
fail() { echo "FAIL $1: $2"; wrong=$((wrong + 1)); }
fresh() { rm -rf "$T/hw"; mkdir -p "$T/hw"; git -C "$repo" archive "$commit" hw | tar -x -C "$T" || exit 2; }
sut() { python3 "$SUT" "$@" 2>&1; }
idof() { sed -n 's/^DESIGN-ID \(0x[0-9A-F]\{8\}\) .*/\1/p' <<<"$1"; }
line() { grep -E '^let value = 0x[0-9A-Fa-f]{8}$' "$T/hw/rtl/design_id.ml"; }
IDF=rtl/design_id.ml

# W0: writes, prints the ID, and the written value is that ID; the ID equals the checked-in algorithm of tape §7
fresh
out=$(sut "$T/hw"); rc=$?; id0=$(idof "$out")
ref=$(python3 "$repo/tools/ditto/design_id.py" "$T/hw" --id-file "$IDF" 2>&1)
if [ $rc = 0 ] && [ -n "$id0" ] && [ "$(line)" = "let value = $id0" ] && [ "$id0" = "$ref" ]; then pass "W0 write ($id0 = design_id.py)"
else fail W0 "rc=$rc id=$id0 line='$(line)' design_id.py=$ref out=$out"; fi

# W1: exactly one line changed against the archived file (the value line)
git -C "$repo" show "$commit:hw/rtl/design_id.ml" > "$T/orig.ml"
d=$(diff "$T/orig.ml" "$T/hw/rtl/design_id.ml" | grep -cE '^[<>]')
if [ "$d" = 2 ] && { diff "$T/orig.ml" "$T/hw/rtl/design_id.ml" || true; } | grep -qE '^> let value = 0x'; then pass "W1 only the value line changes"
else fail W1 "diff lines $d"; fi

# C2 (tape §7): changing only the ID constant does not change the ID; --check then fails until rewritten
sed -i 's/^let value = 0x[0-9A-Fa-f]\{8\}$/let value = 0x12345678/' "$T/hw/rtl/design_id.ml"
out=$(sut "$T/hw" --check); rc=$?
if [ $rc != 0 ] && grep -q 'MISMATCH' <<<"$out"; then pass "W4a --check fails on a stale constant"; else fail W4a "rc=$rc out=$out"; fi
out=$(sut "$T/hw"); id1=$(idof "$out")
if [ -n "$id1" ] && [ "$id1" = "$id0" ]; then pass "C2 only the ID constant changed: ID unchanged"; else fail C2 "$id0 -> $id1"; fi
out=$(sut "$T/hw" --check); rc=$?
if [ $rc = 0 ] && grep -q '^DESIGN-ID-CHECK OK' <<<"$out"; then pass "W4b --check passes after the write"; else fail W4b "rc=$rc out=$out"; fi

# C1 (tape §7): changing one source byte changes the ID
f=$T/hw/rtl/params.ml
b=$(head -c 1 "$f"); [ "$b" = "(" ] && r="{" || r="("
printf '%s' "$r" | dd of="$f" bs=1 count=1 conv=notrunc status=none
out=$(sut "$T/hw" --check); rc=$?
if [ $rc != 0 ]; then pass "W4c --check fails after a source change"; else fail W4c "rc=$rc"; fi
out=$(sut "$T/hw"); id2=$(idof "$out")
if [ -n "$id2" ] && [ "$id2" != "$id0" ]; then pass "C1 one source byte changed: ID $id0 -> $id2"; else fail C1 "$id0 -> $id2"; fi

# C3 (tape §7): adding an empty file changes the ID (also in a new subdirectory)
fresh; out=$(sut "$T/hw"); a=$(idof "$out")
: > "$T/hw/rtl/empty_added.ml"
out=$(sut "$T/hw"); b=$(idof "$out")
if [ -n "$a" ] && [ -n "$b" ] && [ "$a" != "$b" ]; then pass "C3 empty file added: ID $a -> $b"; else fail C3 "$a -> $b"; fi

# R1: a symbolic link under ROOT is refused, the ID file untouched
fresh; cp "$T/hw/rtl/design_id.ml" "$T/before.ml"; ln -s params.ml "$T/hw/rtl/link.ml"
out=$(sut "$T/hw"); rc=$?
if [ $rc = 1 ] && cmp -s "$T/before.ml" "$T/hw/rtl/design_id.ml"; then pass "R1 symlink refused"; else fail R1 "rc=$rc out=$out"; fi

# R2: the value line missing -> refused, file untouched
fresh; sed -i '/^let value = /d' "$T/hw/rtl/design_id.ml"; cp "$T/hw/rtl/design_id.ml" "$T/before.ml"
out=$(sut "$T/hw"); rc=$?
if [ $rc = 1 ] && cmp -s "$T/before.ml" "$T/hw/rtl/design_id.ml"; then pass "R2 no value line: refused"; else fail R2 "rc=$rc out=$out"; fi

# R3: the value line twice -> refused, file untouched
fresh; echo 'let value = 0x00000000' >> "$T/hw/rtl/design_id.ml"; cp "$T/hw/rtl/design_id.ml" "$T/before.ml"
out=$(sut "$T/hw"); rc=$?
if [ $rc = 1 ] && cmp -s "$T/before.ml" "$T/hw/rtl/design_id.ml"; then pass "R3 two value lines: refused"; else fail R3 "rc=$rc out=$out"; fi

# R4: ROOT without the ID file -> refused
fresh; rm "$T/hw/rtl/design_id.ml"
out=$(sut "$T/hw"); rc=$?
if [ $rc = 1 ]; then pass "R4 no ID file: refused"; else fail R4 "rc=$rc out=$out"; fi

echo "SET-ID-TEST SUMMARY ok=$ok wrong=$wrong"
[ $wrong = 0 ]

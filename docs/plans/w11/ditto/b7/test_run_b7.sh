#!/bin/bash
# Test of W11-DITTO "after B9", A2 (2026-12-23): a b7 run whose program image is not the recorded one is red, unless
# the reader asks for it by --other-image, and then the result line says so in words.
#   bash docs/plans/w11/ditto/b7/test_run_b7.sh          (from the repository root; no Python, no image, a few seconds)
# Last line 'B7RUNTEST SUMMARY tests=N pass=P fail=F'; exit 0 iff F = 0.
# Part 1 runs the build step of b7s2-incont.sh itself (the lines from 'if has build; then' to its 'fi', its helpers
# chk, has and TS, and its summary line, taken from the file) on the build tool's recorded output and on that
# output with another receipt_image value; the build tool is stood in for by a shell function of this test.
# Part 2 runs run-b7.sh itself in a made-up tree whose b7s2-incont.sh is a stand-in that prints the lines run-b7.sh
# reads. Not shown here: the two files together in the image (the reader's run of record does that).
set -u
B7=docs/plans/w11/ditto/b7
[ -f "$B7/run-b7.sh" ] || { echo "test_run_b7: run me from the root of the repository" >&2; exit 2; }
SRC=$(cd "$B7" && pwd)
T=$(mktemp -d "${TMPDIR:-/tmp}/b7runtest-XXXXXX") || exit 2
trap 'rm -rf "$T"' EXIT
pass=0; fail=0
t() { local name=$1; shift; if "$@"; then pass=$((pass + 1)); echo "ok   $name"; else fail=$((fail + 1)); echo "FAIL $name"; fi; }
has_line() { grep -Eq -- "$2" "$1"; }
no_line() { ! grep -Eq -- "$2" "$1"; }

# ---- part 1: the build step of the job script --------------------------------------------------------------
REC=$SRC/raw/w11b7s2-a3-20261222172435/out/b7s2/logs/build.txt
grep -q ' receipt_image=equal ' "$REC" || { echo "test_run_b7: the recorded build log does not say receipt_image=equal" >&2; exit 2; }
sed 's/ receipt_image=equal / receipt_image=different /' "$REC" > "$T/different.txt"
sed 's/ receipt_image=equal / receipt_image=not-given /' "$REC" > "$T/not-given.txt"
grep -v '^B7BUILD words=' "$REC" > "$T/no-line.txt"
block() {   # block NAME CANNED-OUTPUT OTHER-IMAGE(yes|'') : the step's lines and the summary line into $T/NAME.out
  ( cd "$T" || exit 9
    O=$T/$1.o; mkdir -p "$O/logs" "$O/shadow/build/i2c_master_shadow"
    HEX=$O/shadow/build/i2c_master_shadow/i2c_master_shadow.hex; LST=${HEX%.hex}.lst; echo x > "$HEX"; echo x > "$LST"
    RECEIPT=receipt; STEPS=" build "; commit=0000000000000000000000000000000000000000; ok=0; wrong=0
    eval "$(grep -E '^(chk|has|TS)\(\) ' "$SRC/b7s2-incont.sh")"
    CANNED=$2
    python3() { cat "$CANNED"; }                              # the build tool's output, as recorded or altered
    if [ -n "$3" ]; then B7_OTHER_IMAGE=$3; else unset B7_OTHER_IMAGE; fi
    eval "$(sed -n '/^if has build; then$/,/^fi$/p' "$SRC/b7s2-incont.sh")"
    eval "$(grep '^echo "B7S2 SUMMARY ' "$SRC/b7s2-incont.sh")"
  ) > "$T/$1.out" 2>&1
}
block equal "$REC" ""
t "job: the recorded image: build ok"            has_line "$T/equal.out" '^B7CHECK ok build: '
t "job: the recorded image: image ok, counted"   has_line "$T/equal.out" '^B7CHECK ok image: .*recorded'
t "job: the recorded image: summary ok=2 wrong=0" has_line "$T/equal.out" '^B7S2 SUMMARY ok=2 wrong=0 steps=\S+ commit=\S+ end=\S+$'
block different "$T/different.txt" ""
t "job: another image: one counted check is wrong" has_line "$T/different.out" '^B7CHECK wrong image: .*receipt_image=different.*not the recorded'
t "job: another image: the summary counts and names it" has_line "$T/different.out" '^B7S2 SUMMARY ok=1 wrong=1 .* wrong_checks=image$'
block notgiven "$T/not-given.txt" ""
t "job: no receipt image given: wrong"            has_line "$T/notgiven.out" '^B7CHECK wrong image: .*receipt_image=not-given'
t "job: no receipt image given: named"            has_line "$T/notgiven.out" '^B7S2 SUMMARY ok=1 wrong=1 .* wrong_checks=image$'
block noline "$T/no-line.txt" ""
t "job: the build says nothing of its image: wrong" has_line "$T/noline.out" '^B7CHECK wrong image: '
t "job: the build says nothing: build and image named" has_line "$T/noline.out" '^B7S2 SUMMARY ok=0 wrong=2 .* wrong_checks=build,image$'
block asked "$T/different.txt" yes
t "job: another image, asked for: not counted wrong" no_line "$T/asked.out" '^B7CHECK wrong'
t "job: another image, asked for: said in words"  has_line "$T/asked.out" '^B7IMAGE other: .*not the recorded one.*do not apply'
t "job: another image, asked for: not counted ok" no_line "$T/asked.out" '^B7CHECK ok image'
t "job: another image, asked for: the summary says so" has_line "$T/asked.out" '^B7S2 SUMMARY ok=1 wrong=0 .* image=other$'
block askedequal "$REC" yes
t "job: the recorded image with the option: as without" has_line "$T/askedequal.out" '^B7S2 SUMMARY ok=2 wrong=0 steps=\S+ commit=\S+ end=\S+$'
block askedword "$T/different.txt" 1
t "job: only the value yes asks for it"           has_line "$T/askedword.out" '^B7CHECK wrong image: '

# ---- part 2: the reader's script ----------------------------------------------------------------------------
F=$T/tree
mkdir -p "$F/$B7"
cp "$SRC/run-b7.sh" "$F/$B7/run-b7.sh"
list=$(sed -n '/^for p in /,/; do$/p' "$SRC/run-b7.sh" | tr -d '\\' | tr '\n' ' ' | sed 's/^for p in //; s/; do *$//')
eval "paths=( $list )"
[ "${#paths[@]}" -ge 20 ] || { echo "test_run_b7: the list of copied paths of run-b7.sh was not found" >&2; exit 2; }
for p in "${paths[@]}"; do
  case "$(basename "$p")" in *.*) mkdir -p "$F/$(dirname "$p")" && : > "$F/$p";; *) mkdir -p "$F/$p";; esac
done
cat > "$F/$B7/b7s2-incont.sh" <<'EOF'
#!/bin/bash
# stand-in for b7s2-incont.sh (test_run_b7.sh): the lines run-b7.sh reads, for an image that is or is not the recorded one
commit=$1; shift
mkdir -p out/b7s2/obs out/b7s2/cmp out/b7s2/rows
echo "STANDIN steps=$* other=${B7_OTHER_IMAGE:-} run=${B7RUN:-} cwd-has-waykeys=$([ -f docs/plans/w11/ditto/b7/WAYKEYS.txt ] && echo yes || echo no)"
ok=1; wrong=0; tail=
echo "B7CHECK ok build: B7BUILD words=65 receipt_image=${FAKE_IMAGE:-equal} hex_sha256=00"
if [ "${FAKE_IMAGE:-equal}" = equal ]; then echo "B7CHECK ok image: the program image is the recorded one"; ok=2
elif [ "${B7_OTHER_IMAGE:-}" = yes ]; then echo "B7IMAGE other: the program image is not the recorded one (asked for): the numbers of the page do not apply to this run"; tail=" image=other"
else echo "B7CHECK wrong image: receipt_image=${FAKE_IMAGE}: the program image is not the recorded one"; wrong=1; tail=" wrong_checks=image"; fi
for k in defect control; do for w in cyclesim model rtl; do echo "B7CMP SUMMARY session=$k way=$w fields=1 equal=1 different=0 not_observed=0 verdict=PASS"; done; done
echo "B7TABLE runs=6 pass=6 fail=0 fields_equal=6" > out/b7s2/table.md
echo "| a table |" > out/b7s2/page-table.md
echo "B7S2 SUMMARY ok=$ok wrong=$wrong steps=,x, commit=$commit end=now$tail"
[ "$wrong" = 0 ]
EOF
eval "$(grep '^PASS_b7=' "$SRC/../run-demos.sh")"             # the form of a pass that the one-command wrapper holds the last line to
[ -n "${PASS_b7:-}" ] || { echo "test_run_b7: PASS_b7 not found in run-demos.sh" >&2; exit 2; }
rb7() {   # rb7 NAME FAKE_IMAGE args... : console of run-b7.sh into $T/NAME.txt, its exit status into $T/NAME.rc
  local n=$1 img=$2; shift 2
  ( cd "$F" && FAKE_IMAGE=$img TMPDIR=$T bash "$B7/run-b7.sh" "$@" ) > "$T/$n.txt" 2>&1; echo $? > "$T/$n.rc"
}
last_is() { tail -n 1 "$1" | grep -Eq -- "$2"; }
last_not() { ! tail -n 1 "$1" | grep -Eq -- "$2"; }
rc_is() { [ "$(cat "$1")" = "$2" ]; }

rb7 plain equal
t "reader: the recorded image: exit 0"            rc_is "$T/plain.rc" 0
t "reader: the recorded image: the last line has the form the wrapper holds a pass to" last_is "$T/plain.txt" "$PASS_b7"
t "reader: the recorded image: checks_ok=2"       last_is "$T/plain.txt" '^B7 SUMMARY runs=6 pass=6 fail=0 checks_ok=2 checks_wrong=0 seconds=[0-9]+ verdict=PASS$'
t "reader: the image check is printed"            has_line "$T/plain.txt" '^B7CHECK ok image: '
t "reader: the table of keys is copied with the tools" has_line "$F/../$(ls "$T" | grep '^b7-' | head -1)/out/console.txt" 'cwd-has-waykeys=yes'
rb7 other different
t "reader: another image: exit 1"                 rc_is "$T/other.rc" 1
t "reader: another image: the last line counts and names the check" last_is "$T/other.txt" '^B7 SUMMARY runs=6 pass=6 fail=0 checks_ok=1 checks_wrong=1 seconds=[0-9]+ wrong_checks=image verdict=FAIL$'
t "reader: another image: the wrong line is printed" has_line "$T/other.txt" '^B7CHECK wrong image: .*not the recorded'
rb7 asked different --other-image
t "reader: --other-image: the option reaches the job script" has_line "$T/asked.txt" '^B7IMAGE other: '
t "reader: --other-image: exit 0"                 rc_is "$T/asked.rc" 0
t "reader: --other-image: the last line says it in words" last_is "$T/asked.txt" '^B7 SUMMARY runs=6 pass=6 fail=0 checks_ok=1 checks_wrong=0 seconds=[0-9]+ verdict=PASS; .*not the recorded one.*--other-image.*do not apply'
t "reader: --other-image: not the form of a pass" last_not "$T/asked.txt" "$PASS_b7"
rb7 askedout different --other-image "$T/out-a"
t "reader: --other-image OUTDIR: outputs in OUTDIR" test -s "$T/out-a/console.txt"
t "reader: --other-image OUTDIR: exit 0"          rc_is "$T/askedout.rc" 0
rb7 outasked different "$T/out-b" --other-image
t "reader: OUTDIR --other-image: outputs in OUTDIR" test -s "$T/out-b/console.txt"
t "reader: OUTDIR --other-image: said in words"   last_is "$T/outasked.txt" 'verdict=PASS; .*not the recorded one'
rb7 askedequal equal --other-image
t "reader: --other-image with the recorded image: a plain pass" last_is "$T/askedequal.txt" "$PASS_b7"
( cd "$F" && B7_OTHER_IMAGE=yes FAKE_IMAGE=different TMPDIR=$T bash "$B7/run-b7.sh" ) > "$T/env.txt" 2>&1; echo $? > "$T/env.rc"
t "reader: the variable alone, without the option, asks for nothing: exit 1" rc_is "$T/env.rc" 1
t "reader: the variable alone: the check is wrong" has_line "$T/env.txt" '^B7CHECK wrong image: '
rb7 unknown equal --no-such-option
t "reader: an option it does not know: exit 2"    rc_is "$T/unknown.rc" 2
t "reader: an option it does not know: nothing ran" no_line "$T/unknown.txt" 'B7 SUMMARY'
rb7 two equal "$T/out-c" "$T/out-d"
t "reader: two output directories: exit 2"        rc_is "$T/two.rc" 2

echo "B7RUNTEST SUMMARY tests=$((pass + fail)) pass=$pass fail=$fail"
[ "$fail" = 0 ]

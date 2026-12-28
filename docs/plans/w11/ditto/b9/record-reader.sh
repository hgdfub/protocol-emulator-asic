#!/usr/bin/env bash
# W11-DITTO, the pages for a reader of the public repository (2026-12-24), in-container driver (through b9-bm.sh):
# the one command in the form docs/public/demo-run.md prints for that reader,
#     bash docs/plans/w11/ditto/run-demos.sh --no-page-checks all
# from the root of the fresh clone, through the image's own entry point (opam exec --), with no other option, and
# after it the unit tests of the Ditto tools as docs/public/ditto.md prints them.
#   bash clone/docs/plans/w11/ditto/b9/record-reader.sh COMMIT
#   form   the command above. Wanted: exit 0; one line each
#              DEMO d1 run=ok red=3/3 page=skipped seconds=N verdict=PASS
#              DEMO d3 run=ok red=in-run page=skipped seconds=N verdict=PASS
#              DEMO b7 run=ok red=in-run page=skipped seconds=N verdict=PASS
#          and no other line 'DEMO <name> run='; no line 'DEMO <name> step page' (no page check ran); one line
#          'DEMOS SUMMARY', the last line of the console, of the form
#              DEMOS SUMMARY demos=3 pass=3 fail=0 red_checks=run page_checks=skipped seconds=N verdict=PASS
#          and nothing in the clone's working tree created, removed or changed (the listing of record-run.sh: path,
#          type, mode, size, change time; git status --porcelain --ignored empty). The console: out/b9/reader.console.txt.
#   tools  bash tools/ditto/test/run_tests.sh from the root of a copy of the commit's tree without .git (the tests
#          build inside the tree they run in; the clone itself stays untouched). Wanted: exit 0, at least one line
#          'SUMMARY: N tests, N passed, 0 failed' and no 'SUMMARY:' line of another form. The console:
#          out/b9/ditto-tests.console.txt.
# Lines 'B9COST ...', 'B9READER ok|wrong <name>: ...'; last 'B9READER SUMMARY ok=N wrong=M commit=... end=...';
# exit 0 iff wrong=0.
#   bash record-reader.sh --judge CONSOLE RC     the judging of the form's console alone (this driver's own test on
#          stand-ins; no job uses it): the lines 'B9READER ...' of step form that read the console, and a summary.
set -uo pipefail
W=docs/plans/w11/ditto
ok=0 wrong=0
say() { if [ "$1" = ok ]; then ok=$((ok + 1)); else wrong=$((wrong + 1)); fi; echo "B9READER $1 $2: $3"; }
TS() { date -u '+%Y-%m-%dT%H:%M:%SZ'; }
count() { grep -cE "$1" "$2" 2> /dev/null || true; }

# judge CONSOLE RC: the console of the form and its exit status
judge() {
  local con=$1 rc=$2 last n miss= d red
  if [ ! -s "$con" ]; then say wrong form-console "no console at $con, or it is empty"; return; fi
  [ "$rc" = 0 ] && say ok form-exit "exit 0" || say wrong form-exit "exit $rc (wanted 0)"
  for d in d1 d3 b7; do
    red=in-run; [ $d = d1 ] && red=3/3
    n=$(count "^DEMO $d run=ok red=$red page=skipped seconds=[0-9]+ verdict=PASS\$" "$con")
    [ "$n" = 1 ] || miss="$miss $d($n)"
  done
  n=$(count '^DEMO [a-z0-9]+ run=' "$con")
  [ -z "$miss" ] && [ "$n" = 3 ] \
    && say ok form-demo-lines "three lines 'DEMO <name> run=ok ... page=skipped ... verdict=PASS', one each for d1, d3, b7, and no other 'DEMO <name> run=' line" \
    || say wrong form-demo-lines "lines 'DEMO <name> run=': $n (wanted 3); not exactly one line of the wanted form for:${miss:- none}; found: $(grep -E '^DEMO [a-z0-9]+ run=' "$con" | head -n 4 | tr '\n' ';' | cut -c1-400)"
  n=$(count '^DEMO [a-z0-9]+ step page' "$con")
  [ "$n" = 0 ] && say ok form-no-page-step "no line 'DEMO <name> step page': no page check ran" \
    || say wrong form-no-page-step "$n line(s) 'DEMO <name> step page': $(grep -E '^DEMO [a-z0-9]+ step page' "$con" | head -n 2 | tr '\n' ';' | cut -c1-300)"
  last=$(tail -n 1 "$con")
  n=$(count '^DEMOS SUMMARY ' "$con")
  [ "$n" = 1 ] && [[ $last =~ ^DEMOS\ SUMMARY\ demos=3\ pass=3\ fail=0\ red_checks=run\ page_checks=skipped\ seconds=[0-9]+\ verdict=PASS$ ]] \
    && say ok form-last-line "$last" || say wrong form-last-line "lines 'DEMOS SUMMARY': $n (wanted 1, the last line of the console, with page_checks=skipped and verdict=PASS); the last line: $(cut -c1-300 <<< "$last")"
}

if [ "${1:-}" = --judge ]; then
  [ $# -eq 3 ] || { echo "usage: bash record-reader.sh COMMIT | --judge CONSOLE RC" >&2; exit 2; }
  judge "$2" "$3"
  echo "B9READER SUMMARY ok=$ok wrong=$wrong (judge only)"
  [ $wrong = 0 ]; exit
fi
[ $# -eq 1 ] || { echo "usage: bash record-reader.sh COMMIT | --judge CONSOLE RC" >&2; exit 2; }
commit=$1
TOP=$(pwd); CLONE=$TOP/clone; O=$TOP/out/b9
[ -d "$CLONE/.git" ] || { echo "record-reader: no clone at $CLONE" >&2; exit 2; }
mkdir -p "$O"
echo "=== B9 reader's form, start $(TS); commit $commit; $(nproc) CPUs; uid $(id -u); $(git --version)"
grep -E '^(MemTotal|MemAvailable)' /proc/meminfo
if [ -f "$TOP/.t0" ] && [ -f "$TOP/.t1" ] && [ -f "$TOP/.t2" ]; then
  echo "B9COST git-clone seconds=$(( $(cat "$TOP/.t1") - $(cat "$TOP/.t0") ))"
  echo "B9COST git-checkout seconds=$(( $(cat "$TOP/.t2") - $(cat "$TOP/.t1") ))"
fi
st=$(git -C "$CLONE" status --porcelain --ignored)
[ "$(git -C "$CLONE" rev-parse HEAD)" = "$commit" ] && [ -z "$st" ] && say ok fresh-clone "HEAD is $commit; git status --porcelain --ignored is empty" \
  || say wrong fresh-clone "HEAD $(git -C "$CLONE" rev-parse HEAD); status: $(head -n 5 <<< "$st" | tr '\n' ';')"
ENTRY="opam exec --"
if ! opam exec -- true > "$O/entry.txt" 2>&1; then ENTRY=; say wrong entry-point "opam exec -- fails in this container: $(head -c 300 "$O/entry.txt"); the runs below start bash directly"; fi

echo "=== B9 STEP form $(TS): bash $W/run-demos.sh --no-page-checks all"
listing() { ( cd "$CLONE" && find . -path ./.git -prune -o -printf '%p %y %m %s %C@\n' | sort ) > "$1"; }
listing /tmp/b9-list-before.txt
t0=$(date +%s)
# shellcheck disable=SC2086
( cd "$CLONE" && $ENTRY bash "$W/run-demos.sh" --no-page-checks all ) > "$O/reader.console.txt" 2>&1; rc=$?
echo "B9COST form rc=$rc seconds=$(( $(date +%s) - t0 ))"
cat "$O/reader.console.txt"
judge "$O/reader.console.txt" "$rc"
listing /tmp/b9-list-after.txt
if cmp -s /tmp/b9-list-before.txt /tmp/b9-list-after.txt; then say ok form-nothing-written "the listing of the clone's working tree ($(wc -l < /tmp/b9-list-after.txt) entries: path, type, mode, size, change time) is the same before and after the run"
else say wrong form-nothing-written "the listing changed: $(diff /tmp/b9-list-before.txt /tmp/b9-list-after.txt | head -n 8 | tr '\n' ';' | cut -c1-600)"; fi
st=$(git -C "$CLONE" status --porcelain --ignored)
[ -z "$st" ] && say ok form-clone-unchanged "git status --porcelain --ignored is empty after the run" \
  || say wrong form-clone-unchanged "$(wc -l <<< "$st") entries: $(head -n 8 <<< "$st" | tr '\n' ';')"
rm -rf /tmp/demos.*

echo "=== B9 STEP tools $(TS): bash tools/ditto/test/run_tests.sh, in a copy of the tree without .git"
COPY=$TOP/copy
mkdir "$COPY" && git -C "$CLONE" archive "$commit" | tar -x -C "$COPY"; rc_copy=$?
if [ $rc_copy != 0 ]; then say wrong tools-copy "the copy of the tree could not be made (exit $rc_copy)"
else
  t0=$(date +%s)
  # shellcheck disable=SC2086
  ( cd "$COPY" && $ENTRY bash tools/ditto/test/run_tests.sh ) > "$O/ditto-tests.console.txt" 2>&1; rc=$?
  echo "B9COST tools rc=$rc seconds=$(( $(date +%s) - t0 ))"
  grep -E '^(SUMMARY:|dune exit=|python exit=)' "$O/ditto-tests.console.txt"
  n_all=$(count '^SUMMARY:' "$O/ditto-tests.console.txt")
  n_good=0
  while IFS= read -r l; do
    [[ $l =~ ^SUMMARY:\ ([0-9]+)\ tests,\ ([0-9]+)\ passed,\ 0\ failed$ ]] && [ "${BASH_REMATCH[1]}" = "${BASH_REMATCH[2]}" ] && [ "${BASH_REMATCH[1]}" -ge 1 ] && n_good=$((n_good + 1))
  done < <(grep -E '^SUMMARY:' "$O/ditto-tests.console.txt")
  [ $rc = 0 ] && [ "$n_all" -ge 1 ] && [ "$n_good" = "$n_all" ] \
    && say ok tools-tests "exit 0; $(grep -E '^SUMMARY:' "$O/ditto-tests.console.txt" | tr '\n' ';')" \
    || say wrong tools-tests "exit $rc; 'SUMMARY:' lines: $n_all, of the form 'N tests, N passed, 0 failed': $n_good; last line: $(tail -n 1 "$O/ditto-tests.console.txt" | cut -c1-300)"
  st=$(git -C "$CLONE" status --porcelain --ignored)
  [ -z "$st" ] && say ok tools-clone-unchanged "git status --porcelain --ignored of the clone is empty after the tests in the copy" \
    || say wrong tools-clone-unchanged "$(wc -l <<< "$st") entries: $(head -n 8 <<< "$st" | tr '\n' ';')"
fi
rm -rf "$COPY"

echo "B9READER SUMMARY ok=$ok wrong=$wrong commit=$commit end=$(TS)"
[ "$wrong" = 0 ]

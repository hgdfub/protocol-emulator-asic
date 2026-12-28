#!/usr/bin/env bash
# W11-DITTO, last text round (2026-12-23), in-container driver (through b9-bm.sh): the recorded job in which every
# page check runs on the final text of the five public pages.
#   bash clone/docs/plans/w11/ditto/b9/record-pages.sh COMMIT
#   1. record-run.sh COMMIT all, unchanged: the one command on the fresh clone. It runs the page checks of the three
#      demonstration pages and of the page of the command itself (four lines 'DEMO <name> step page rc=0 ...').
#   2. the page check of the overview, docs/plans/w11/ditto/ov/pagecheck.py, which the one command does not run: in
#      the same clone, from its root, with the Python the one command uses; wanted: exit 0 and a last line that ends
#      verdict=PASS; and nothing in the clone changed by it (git status --porcelain --ignored before and after).
#   3. the five page checks' own last lines together, one line 'B9PAGES ok|wrong <page>: <the checker's line>'.
# Last line 'B9PAGES SUMMARY pages=5 ok=N wrong=M run_of_record_rc=R verdict=PASS|FAIL'; exit 0 iff verdict=PASS.
#   bash record-pages.sh --pages-only CLONE OUTDIR     steps 2 and 3 alone, on an existing OUTDIR that holds
#      green.console.txt (the driver's own test on stand-ins; no job uses it).
set -uo pipefail
W=docs/plans/w11/ditto
PY=${DEMOS_PYTHON:-python3}
if [ "${1:-}" = --pages-only ]; then
  [ $# -eq 3 ] || { echo "usage: bash record-pages.sh COMMIT | --pages-only CLONE OUTDIR" >&2; exit 2; }
  CLONE=$2; O=$3; rc_run=0
else
  [ $# -eq 1 ] || { echo "usage: bash record-pages.sh COMMIT | --pages-only CLONE OUTDIR" >&2; exit 2; }
  commit=$1; TOP=$(pwd); CLONE=$TOP/clone; O=$TOP/out/b9
  bash "$CLONE/$W/b9/record-run.sh" "$commit" all
  rc_run=$?
fi
[ -d "$CLONE/.git" ] && [ -d "$O" ] || { echo "record-pages: no clone at $CLONE or no output directory $O" >&2; exit 2; }
echo "=== B9 pages: the five page checks on the text of this commit, start $(date -u '+%Y-%m-%dT%H:%M:%SZ'); run of record rc=$rc_run"
ok=0 wrong=0
say() { if [ "$1" = ok ]; then ok=$((ok + 1)); else wrong=$((wrong + 1)); fi; echo "B9PAGES $1 $2: $3"; }
# the four page checks the one command ran: exactly one line each, rc=0, the checker's line ends verdict=PASS
for n in d1 d3 b7 run; do
  l=$(grep -E "^DEMO $n step page rc=" "$O/green.console.txt" 2>/dev/null)
  if [ "$(grep -c . <<< "$l")" = 1 ] && [[ $l =~ ^DEMO\ $n\ step\ page\ rc=0\ seconds=[0-9]+:\ .*verdict=PASS$ ]]; then
    say ok "$n" "${l#*: }"
  else
    say wrong "$n" "wanted one line 'DEMO $n step page rc=0 seconds=N: ... verdict=PASS' in green.console.txt; found: ${l:-none}"
  fi
done
# the overview's page check
before=$(git -C "$CLONE" status --porcelain --ignored 2>&1)
t0=$(date +%s)
(cd "$CLONE" && timeout 900 "$PY" -I -B "$W/ov/pagecheck.py") > "$O/ov.console.txt" 2>&1
rc_ov=$?
after=$(git -C "$CLONE" status --porcelain --ignored 2>&1)
last=$(tail -n 1 "$O/ov.console.txt")
echo "B9COST ov page seconds=$(( $(date +%s) - t0 ))"
if [ $rc_ov = 0 ] && [[ $last =~ ^DITTOPAGE\ checks=[0-9]+\ ok=[0-9]+\ wrong=0\ .*verdict=PASS$ ]] && [ "$before" = "$after" ]; then
  say ok ov "$last"
else
  grep -E '^DITTOPAGE (wrong|number RED)' "$O/ov.console.txt" | head -n 12
  say wrong ov "exit $rc_ov; last line: ${last:-none}; git status of the clone before and after: $([ "$before" = "$after" ] && echo the same || echo DIFFERENT)"
fi
v=FAIL; [ $wrong = 0 ] && [ $ok = 5 ] && [ $rc_run = 0 ] && v=PASS
echo "B9PAGES SUMMARY pages=5 ok=$ok wrong=$wrong run_of_record_rc=$rc_run verdict=$v"
[ $v = PASS ]

#!/bin/bash
# W11-DITTO B9, step 3, supplement to the run of record w11b9-rec2-20261222221344 (in-container driver, through
# b9-bm.sh, fresh clone ./clone). It is the driver of job w11b9-rec3-20261222233745 (commit 973e345f1) and is kept as
# that job's record. NOT RUN SINCE: after that job the page checks and the run tools were changed so that none
# writes under the tree it reads (STATUS.txt, "after B9" and "ruling Q4"; commit 6f61dd124), and the expectation of
# step 'writes' below was changed with them on 2026-12-23: no page check changes any path (that job wanted, and
# found, bytecode caches after d3's). The run of record that replaces both jobs is made by record-run.sh.
# That job left two things open:
#   (1) its check "nothing written into the clone" found one new file, test/rec/__pycache__/tapedec.cpython-311.pyc.
#       Here: where it comes from. `run-demos.sh --no-page-checks d3` must leave the working tree as it was (path,
#       type, mode, size, change time of every file and directory); then the three page checks, each started as the
#       wrapper starts it, with the tree listed after each: no change is allowed (2026-12-23; in the job: that
#       cache after d3's).
#   (2) its planted fault for b7 (one instruction of fw/i2c/i2c_master.s changed) did NOT make b7 fail. Here a second
#       fault for b7: one word of the committed passive tape of the defect session changed (line 32, 3832 -> 3833:
#       the record of SCL's first rise, one cycle later); `run-demos.sh b7` must then be FAIL.
#   bash clone/docs/plans/w11/ditto/b9/record-supp.sh COMMIT
# Lines 'B9COST ...', 'B9CHECK ok|wrong <name>: ...', last 'B9RUN SUMMARY ok=N wrong=M ...'; exit 0 iff wrong=0.
set -uo pipefail
commit=$1
TOP=$(pwd)
CLONE=$TOP/clone
O=$TOP/out/b9
W=docs/plans/w11/ditto
mkdir -p "$O"
ok=0 wrong=0
chk() { if [ "$1" = ok ]; then ok=$((ok + 1)); else wrong=$((wrong + 1)); fi; echo "B9CHECK $1 $2: $3"; }
TS() { date -u '+%Y-%m-%dT%H:%M:%SZ'; }
echo "=== B9 supplement, start $(TS); commit $commit; $(nproc) CPUs; uid $(id -u); $(git --version)"
grep -E '^(MemTotal|MemAvailable)' /proc/meminfo
if [ -f "$TOP/.t0" ] && [ -f "$TOP/.t1" ] && [ -f "$TOP/.t2" ]; then
  echo "B9COST git-clone seconds=$(( $(cat "$TOP/.t1") - $(cat "$TOP/.t0") ))"
  echo "B9COST git-checkout seconds=$(( $(cat "$TOP/.t2") - $(cat "$TOP/.t1") ))"
fi
st=$(git -C "$CLONE" status --porcelain --ignored)
[ "$(git -C "$CLONE" rev-parse HEAD)" = "$commit" ] && [ -z "$st" ] && chk ok fresh-clone "HEAD is $commit; git status --porcelain --ignored is empty" \
  || chk wrong fresh-clone "HEAD $(git -C "$CLONE" rev-parse HEAD); status: $(head -n 5 <<< "$st" | tr '\n' ';')"
echo "run-demos.sh: sha256 $(sha256sum "$CLONE/$W/run-demos.sh" | cut -c1-16)"

# listing FILE: every file and directory of the clone's working tree (not .git)
listing() { ( cd "$CLONE" && find . -path ./.git -prune -o -printf '%p %y %m %s %C@\n' | sort ) > "$1"; }
# changed A B: the paths whose line differs between two listings, one per line
changed() { diff "$1" "$2" | sed -n 's/^[<>] \(\.[^ ]*\) .*/\1/p' | sort -u; }

echo "=== B9 STEP writes $(TS)"
listing /tmp/b9-l0.txt
t0=$(date +%s)
( cd "$CLONE" && opam exec -- bash "$W/run-demos.sh" --no-page-checks --out "$O/d3-nopage" d3 ) > "$O/d3-nopage.console.txt" 2>&1; r=$?
echo "B9COST run-demos.sh --no-page-checks d3 rc=$r seconds=$(( $(date +%s) - t0 ))"
grep -E '^(DEMO d3 (step run rc|run=)|DEMOS SUMMARY)' "$O/d3-nopage.console.txt" | cut -c1-300
last=$(tail -n 1 "$O/d3-nopage.console.txt")
[ $r = 0 ] && [[ $last =~ ^DEMOS\ SUMMARY\ demos=1\ pass=1\ fail=0\ red_checks=run\ page_checks=skipped\ .*verdict=PASS$ ]] \
  && chk ok d3-without-page-check "exit 0; $last" || chk wrong d3-without-page-check "exit $r; $last"
find "$O/d3-nopage" -type f \( -size +1023k -o -name '*.trace' \) -delete
listing /tmp/b9-l1.txt
c=$(changed /tmp/b9-l0.txt /tmp/b9-l1.txt)
[ -z "$c" ] && chk ok d3-run-writes-nothing "the listing of the working tree ($(wc -l < /tmp/b9-l1.txt) entries: path, type, mode, size, change time) is the same before and after run-demos.sh --no-page-checks d3" \
  || chk wrong d3-run-writes-nothing "changed: $(tr '\n' ' ' <<< "$c" | cut -c1-500)"
prev=/tmp/b9-l1.txt
page() {     # NAME WANTED-CHANGES CMD...: one page check as the wrapper starts it, then the listing
  local n=$1 want=$2 r c; shift 2
  ( cd "$CLONE" && PYTHONDONTWRITEBYTECODE=1 "$@" ) > "$O/page-$n.console.txt" 2>&1; r=$?
  listing "/tmp/b9-l-$n.txt"
  c=$(changed "$prev" "/tmp/b9-l-$n.txt" | tr '\n' ' ')
  prev=/tmp/b9-l-$n.txt
  [ $r = 0 ] && [ "$c" = "$want" ] && chk ok "page-check-$n" "exit 0; $(tail -n 1 "$O/page-$n.console.txt" | cut -c1-120); paths of the working tree changed by it: ${c:-none}" \
    || chk wrong "page-check-$n" "exit $r; paths changed: ${c:-none} (wanted: ${want:-none}); $(tail -n 1 "$O/page-$n.console.txt" | cut -c1-200)"
}
page d1 "" python3 -I -B "$W/d1/pagecheck.py" --page docs/public/demo-time-travel.md --raw "$W/d1/raw/d1-j4/out/d1/d1-fresh.txt"
page d3 "" python3 -I -B "$W/d3/pagecheck.py" "$W/d3/raw/w11d3-g1-20261222130002" docs/public/demo-decode-many.md --b4 "$W/b4/page"
page b7 "" python3 -I -B "$W/b7/pagecheck.py" "$W/b7/raw/w11b7s2-a3-20261222172435" docs/public/demo-shadow-defect.md --first "$W/b7/raw/w11b7s2-a1-20261222170351"
echo "git status --porcelain --ignored now: $(git -C "$CLONE" status --porcelain --ignored | tr '\n' ';')"

echo "=== B9 STEP fault-b7 $(TS)"
TP=$W/b7/rec/b7-defect-passive/tape.words
( cd "$CLONE" && sed -i '32s/^3832$/3833/' "$TP" )
echo "the planted fault (git diff of the clone):"
git -C "$CLONE" diff --no-color -U0 | grep -E '^(diff|@@|[-+][^-+])' | cut -c1-160
ns=$(git -C "$CLONE" diff --numstat | tr '\t' ' ' | tr '\n' ';')
[ "$ns" = "1 1 $TP;" ] && chk ok fault-planted "one file, one line: $ns" || chk wrong fault-planted "git diff --numstat: $ns"
t0=$(date +%s)
( cd "$CLONE" && opam exec -- bash "$W/run-demos.sh" --out "$O/fault-b7" b7 ) > "$O/fault-b7.console.txt" 2>&1; r=$?
echo "B9COST run-demos.sh b7 (with the fault) rc=$r seconds=$(( $(date +%s) - t0 ))"
grep -E '^(DEMO b7 (step (run|page) rc|run=)|DEMOS SUMMARY)' "$O/fault-b7.console.txt" | sed 's/^/B9RED /' | cut -c1-420
grep -E '^(B7CHECK wrong|B7CMP SUMMARY.*verdict=FAIL|B7CMP DIFFERENT)' "$O/fault-b7/b7/console.txt" 2> /dev/null | head -n 12 | sed 's/^/B9RED   /' | cut -c1-300
last=$(tail -n 1 "$O/fault-b7.console.txt")
grep -qE '^DEMO b7 run=FAIL .*verdict=FAIL$' "$O/fault-b7.console.txt" && [ $r = 1 ] && [[ $last =~ ^DEMOS\ SUMMARY\ demos=1\ pass=0\ fail=1\ .*verdict=FAIL$ ]] \
  && chk ok fault-b7-red "exit 1; DEMO b7 run=FAIL; $last" || chk wrong fault-b7-red "exit $r; $(grep -E '^DEMO b7 run=' "$O/fault-b7.console.txt"); last line: $last"
find "$O/fault-b7" -type f -size +1023k -delete
( cd "$CLONE" && git checkout -q -- "$TP" )

echo "B9RUN SUMMARY ok=$ok wrong=$wrong supplement commit=$commit end=$(TS)"
[ "$wrong" = 0 ]

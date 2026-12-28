#!/bin/bash
# W11-DITTO B9, step 3, in-container driver (through b9-bm.sh): the clean run of record of
# docs/plans/w11/ditto/run-demos.sh in a fresh clone (./clone, made by the job's command line), with nothing but the
# clone and the image.
#   bash clone/docs/plans/w11/ditto/b9/record-run.sh COMMIT [NAME]        (NAME: default all)
#   green   from the clone's root and through the image's own entry point, the line a reader is given:
#               opam exec -- bash docs/plans/w11/ditto/run-demos.sh --out <dir outside the clone> NAME
#           wanted: exit 0, every DEMO line PASS, last line DEMOS SUMMARY ... verdict=PASS; the step of the page of
#           the command itself ('DEMO run step page rc=0 ...: RUNPAGE ... verdict=PASS'); the scripts' own lines
#           that say the tapes and the program image are the recorded ones; and nothing in the clone's working
#           tree created, removed or changed (path, type, mode, size and change time of every file and directory,
#           before and after). A job cannot mount the clone read-only; a first job (w11b9-rec1-20261222212830)
#           used chmod -R a-w instead, which is not the same: the scripts' copies inherit the modes and fail.
#   faults  three faults planted in the clone, one per demonstration (each one changed line, the diff printed):
#             d1  one word of the committed tape T0
#             d3  one word of the committed tape TB
#             b7  one instruction of the firmware fw/i2c/i2c_master.s
#           then the same line; wanted: exit 1, every DEMO line FAIL with run=FAIL, last line verdict=FAIL, each
#           for its reason: d1 and d3 stop before anything is copied or built ('D1 STOP: tape T0 ... is not the
#           recorded one', 'D3 STOP: tape TB ...'), b7 runs and is red on the program image (wrong_checks=image).
#           (Before the scripts had these rules, job w11b9-rec2-20261222221344: d1 and d3 red after a full run, b7
#           a pass.)
#   seen    in the same faulted clone, the scripts' own option that replays a foreign tape all the same, started
#           directly (the one command has no way to give it): run-d1.sh --other-tape and run-d3.sh --other-tape;
#           wanted: the checks themselves see the fault (exit 1, verdict RED / FAIL with a count that is not
#           full) and the last line ends with the option's words. b7 has no such line: with --other-image the
#           changed instruction passes every other check, the image check is the only one that sees it.
#   test    docs/plans/w11/ditto/test_run_demos.sh in the image (the wrapper's own logic on stand-ins)
# Lines 'B9COST <what> seconds=N', 'B9CHECK ok|wrong <name>: ...', last 'B9RUN SUMMARY ok=N wrong=M ...';
# exit 0 iff wrong=0. Outputs in ./out/b9 (fetched): green/, faults/, seen-d1/, seen-d3/, the consoles.
set -uo pipefail
commit=$1; NAME=${2:-all}
TOP=$(pwd)
CLONE=$TOP/clone
O=$TOP/out/b9
W=docs/plans/w11/ditto
ROW=W-04.r19.9O2.3M.p25
mkdir -p "$O"
ok=0 wrong=0
chk() { if [ "$1" = ok ]; then ok=$((ok + 1)); else wrong=$((wrong + 1)); fi; echo "B9CHECK $1 $2: $3"; }
TS() { date -u '+%Y-%m-%dT%H:%M:%SZ'; }
echo "=== B9 run of record, start $(TS); commit $commit; name $NAME; $(nproc) CPUs; uid $(id -u); $(git --version)"
grep -E '^(MemTotal|MemAvailable)' /proc/meminfo
if [ -f "$TOP/.t0" ] && [ -f "$TOP/.t1" ] && [ -f "$TOP/.t2" ]; then
  echo "B9COST git-clone seconds=$(( $(cat "$TOP/.t1") - $(cat "$TOP/.t0") ))"
  echo "B9COST git-checkout seconds=$(( $(cat "$TOP/.t2") - $(cat "$TOP/.t1") ))"
fi
echo "clone: HEAD $(git -C "$CLONE" rev-parse HEAD); $(du -sh "$CLONE" | cut -f1) in all, .git $(du -sh "$CLONE/.git" | cut -f1); $(git -C "$CLONE" ls-files | wc -l) files"
st=$(git -C "$CLONE" status --porcelain --ignored)
[ "$(git -C "$CLONE" rev-parse HEAD)" = "$commit" ] && [ -z "$st" ] && chk ok fresh-clone "HEAD is $commit; git status --porcelain --ignored is empty" \
  || chk wrong fresh-clone "HEAD $(git -C "$CLONE" rev-parse HEAD); status: $(head -n 5 <<< "$st" | tr '\n' ';')"
# the reader's entry point: the image's ENTRYPOINT is `opam exec --`
ENTRY="opam exec --"
if ! opam exec -- true > "$O/entry.txt" 2>&1; then ENTRY=; chk wrong entry-point "opam exec -- fails in this container: $(head -c 300 "$O/entry.txt"); the runs below start bash directly"; fi

# costs CONSOLE OUTDIR: the seconds the wrapper and the scripts print, as B9COST lines
costs() {
  local tag=$1 con=$2 out=$3
  sed -n 's/^DEMO \([a-z0-9]*\) step \([a-z-]*\) rc=\([0-9-]*\) seconds=\([0-9]*\):.*/B9COST '"$tag"' \1 \2 rc=\3 seconds=\4/p' "$con"
  [ -f "$out/d1.console.txt" ] && grep '^D1 SUMMARY' "$out/d1.console.txt" | sed -n 's/.*; \(build [0-9]* s, queries [0-9]* s, total [0-9]* s\);.*/B9COST '"$tag"' d1 inside the run: \1 (build includes the copy and the design ID; the rest is the checks and freeze-test)/p'
  [ -f "$out/d3.console.txt" ] && grep -E '^run-d3: (built|[a-z0-9-]+ rc=|outputs in)' "$out/d3.console.txt" | sed 's/: .*(\([0-9]* s\)).*/ \1/; s/^run-d3: outputs in .*; /in all /; s/^/B9COST '"$tag"' d3 inside the run: /' | cut -c1-200
  [ -f "$out/b7/console.txt" ] && grep '^B7COST' "$out/b7/console.txt" | sed 's/^B7COST /B9COST '"$tag"' b7 inside the run: /'
  return 0
}

run_wrapper() {     # TAG: the reader's line, console to O/TAG.console.txt; sets RC and SEC
  local tag=$1 t0
  t0=$(date +%s)
  # shellcheck disable=SC2086
  ( cd "$CLONE" && $ENTRY bash "$W/run-demos.sh" --out "$O/$tag" "$NAME" ) > "$O/$tag.console.txt" 2>&1; RC=$?
  SEC=$(( $(date +%s) - t0 ))
  cat "$O/$tag.console.txt"
  echo "B9COST $tag run-demos.sh $NAME rc=$RC seconds=$SEC"
  costs "$tag" "$O/$tag.console.txt" "$O/$tag"
  # keep the fetched outputs small (the console of every step stays): of d1's red checks only what differs from the
  # run (the rule of docs/plans/w11/ditto/d1/d1-incont.sh); d1's two tables gzipped; no per-cycle traces, no
  # waveform dumps, nothing over 1 MB
  local d
  for d in "$O/$tag"/d1-red-*; do
    [ -d "$d" ] && find "$d" -type f ! -name 'check.txt' ! -name 'cause-*.txt' ! -name 'control.txt' ! -name 'EXPECT-planted.txt' ! -name 'freeze-test*.txt' -delete
  done
  gzip -9 -f "$O/$tag"/d1/table-T?.txt 2> /dev/null
  find "$O/$tag" -type f \( -size +1023k -o -name '*.trace' -o -name '*.vcd' \) -printf 'not kept (large): %P %s bytes\n' -delete
  echo "kept under out/b9/$tag: $(find "$O/$tag" -type f | wc -l) files, $(du -sh "$O/$tag" | cut -f1)"
  # what the scripts left in the scratch directories the one command gave them (a script that stops makes none)
  SCR_d1=$(find /tmp/demos.*/tmp-d1 -mindepth 1 -maxdepth 1 -name 'd1-work.*' 2> /dev/null | wc -l)
  SCR_d3=$(find /tmp/demos.*/tmp-d3 -mindepth 1 -maxdepth 1 -name 'd3-*' 2> /dev/null | wc -l)
  echo "B9INFO $tag scratch: $SCR_d1 work copies of run-d1.sh (d1-work.*) under tmp-d1, $SCR_d3 of run-d3.sh (d3-*) under tmp-d3; all entries: $(cd /tmp && find demos.* -mindepth 2 -maxdepth 2 2> /dev/null | sed 's/^demos\.[A-Za-z0-9]*\///' | sort | tr '\n' ' ' | cut -c1-300)"
  rm -rf /tmp/demos.*
}
want_n=$(case $NAME in all) echo 3 ;; short) echo 2 ;; *) echo 1 ;; esac)

echo "=== B9 STEP green $(TS)"
# listing FILE: every file and directory of the clone's working tree (not .git, which git itself may refresh)
listing() { ( cd "$CLONE" && find . -path ./.git -prune -o -printf '%p %y %m %s %C@\n' | sort ) > "$1"; }
t0=$(date +%s); listing /tmp/b9-list-before.txt; echo "B9COST listing seconds=$(( $(date +%s) - t0 )) ($(wc -l < /tmp/b9-list-before.txt) entries)"
gi=$(sha256sum "$CLONE/.git/index" | cut -c1-16)
run_wrapper green
last=$(tail -n 1 "$O/green.console.txt")
npass=$(grep -cE '^DEMO (d1|d3|b7) run=ok .*page=ok .*verdict=PASS$' "$O/green.console.txt")
[ $RC = 0 ] && [ "$npass" = "$want_n" ] && [[ $last =~ ^DEMOS\ SUMMARY\ demos=$want_n\ pass=$want_n\ fail=0\ red_checks=run\ page_checks=run\ .*verdict=PASS$ ]] \
  && chk ok green "exit 0; $npass DEMO lines PASS; $last" || chk wrong green "exit $RC; $npass DEMO lines PASS of $want_n; last line: $last"
# the step of the page of the command itself; the scripts' lines for the recorded tapes and the recorded image
if [ "$NAME" = all ]; then
  nrp=$(grep -cE '^DEMO run step page rc=0 seconds=[0-9]+: RUNPAGE checks=([0-9]+) ok=\1 wrong=0 words=[0-9]+ verdict=PASS$' "$O/green.console.txt")
  [ "$nrp" = 1 ] && [ "$(grep -c '^DEMO run step page rc=' "$O/green.console.txt")" = 1 ] \
    && chk ok green-run-page "$(grep '^DEMO run step page rc=' "$O/green.console.txt")" \
    || chk wrong green-run-page "wanted one line 'DEMO run step page rc=0 seconds=N: RUNPAGE checks=K ok=K wrong=0 words=W verdict=PASS'; got: $(grep '^DEMO run step page' "$O/green.console.txt" | head -n 3 | tr '\n' ';' | cut -c1-400)"
  l1=$(grep -h '^D1 recorded tapes: TA, T0 are the recorded ones' "$O/green/d1.console.txt" 2> /dev/null | head -n 1)
  l3=$(grep -h '^D3 recorded tapes: TA, TB, TX are the recorded ones' "$O/green/d3.console.txt" 2> /dev/null | head -n 1)
  l7=$(grep -h '^B7CHECK ok image: ' "$O/green/b7/console.txt" 2> /dev/null | head -n 1)
  [ -n "$l1" ] && [ -n "$l3" ] && [ -n "$l7" ] && ! grep -qE '^(D1|D3) TAPE other|^B7IMAGE other' "$O/green/d1.console.txt" "$O/green/d3.console.txt" "$O/green/b7/console.txt" \
    && chk ok green-recorded "$l1 | $l3 | $(cut -c1-140 <<< "$l7")" \
    || chk wrong green-recorded "d1: ${l1:-no line 'D1 recorded tapes'} | d3: ${l3:-no line 'D3 recorded tapes'} | b7: ${l7:-no line 'B7CHECK ok image'}"
  echo "B9INFO green b7: $(grep -o 'checks_ok=[0-9]* checks_wrong=[0-9]*' <<< "$(grep '^DEMO b7 step run ' "$O/green.console.txt")")"
fi
listing /tmp/b9-list-after.txt
if cmp -s /tmp/b9-list-before.txt /tmp/b9-list-after.txt; then chk ok green-nothing-written "the listing of the clone's working tree ($(wc -l < /tmp/b9-list-after.txt) entries: path, type, mode, size, change time) is the same before and after the run"
else chk wrong green-nothing-written "the listing changed: $(diff /tmp/b9-list-before.txt /tmp/b9-list-after.txt | head -n 8 | tr '\n' ';' | cut -c1-600)"; fi
echo "B9INFO .git/index sha256 before the run $gi, after $(sha256sum "$CLONE/.git/index" | cut -c1-16) (git may refresh it; not part of the check)"
st=$(git -C "$CLONE" status --porcelain --ignored)
[ -z "$st" ] && chk ok green-clone-unchanged "git status --porcelain --ignored is empty after the run" \
  || chk wrong green-clone-unchanged "$(wc -l <<< "$st") entries: $(head -n 8 <<< "$st" | tr '\n' ';')"

echo "=== B9 STEP faults $(TS)"
T0F=docs/plans/w7-a3/set/$ROW/tape.words
TBF=docs/plans/w9/q28r/r3set/$ROW/tape.words
FWF=fw/i2c/i2c_master.s
( cd "$CLONE" && sed -i '200s/^180D$/180C/' "$T0F" && sed -i '250s/^1810$/1811/' "$TBF" \
  && sed -i '124s/SETV vp0=0 /SETV vp0=1 /' "$FWF" )
echo "the planted faults (git diff of the clone):"
git -C "$CLONE" diff --no-color -U0 | grep -E '^(diff|@@|[-+][^-+])' | cut -c1-160
ns=$(git -C "$CLONE" diff --numstat | tr '\t' ' ' | tr '\n' ';')
[ "$ns" = "1 1 $T0F;1 1 $TBF;1 1 $FWF;" ] \
  && chk ok faults-planted "three files, one line each: $ns" || chk wrong faults-planted "git diff --numstat: $ns"
run_wrapper faults
last=$(tail -n 1 "$O/faults.console.txt")
nfail=$(grep -cE '^DEMO (d1|d3|b7) run=FAIL .*verdict=FAIL$' "$O/faults.console.txt")
grep -E '^DEMO (d1|d3|b7) (step run|run=)' "$O/faults.console.txt" | sed 's/^/B9RED /' | cut -c1-420
[ $RC = 1 ] && [ "$nfail" = "$want_n" ] && [[ $last =~ ^DEMOS\ SUMMARY\ demos=$want_n\ pass=0\ fail=$want_n\ .*verdict=FAIL$ ]] \
  && chk ok faults-red "exit 1; $nfail DEMO lines FAIL with run=FAIL; $last" || chk wrong faults-red "exit $RC; $nfail DEMO lines with run=FAIL of $want_n; last line: $last"
# each for its reason
fl() { grep -E "^DEMO $1 step run rc=" "$O/faults.console.txt" | head -n 1; }
if [ "$NAME" = all ]; then
  [[ $(fl d1) =~ ^DEMO\ d1\ step\ run\ rc=1\ seconds=[0-9]+:\ D1\ STOP:\ tape\ T0\ \($T0F\)\ is\ not\ the\ recorded\ one\ \(T0:\ .*\)\;\ nothing\ was\ run\. ]] && [ "$SCR_d1" = 0 ] && [ ! -e "$O/faults/d1" ] \
    && chk ok faults-d1-refused "the script stops on the foreign tape T0; no work copy, no output directory" \
    || chk wrong faults-d1-refused "$SCR_d1 work copies under tmp-d1; output directory: $([ -e "$O/faults/d1" ] && echo there || echo none); line: $(fl d1 | cut -c1-300)"
  [[ $(fl d3) =~ ^DEMO\ d3\ step\ run\ rc=1\ seconds=[0-9]+:\ D3\ STOP:\ tape\ TB\ \($TBF\)\ is\ not\ the\ recorded\ one\ \(TB:\ .*\)\;\ nothing\ was\ run\. ]] && [ "$SCR_d3" = 0 ] && [ ! -e "$O/faults/d3" ] \
    && chk ok faults-d3-refused "the script stops on the foreign tape TB; no work copy, no output directory" \
    || chk wrong faults-d3-refused "$SCR_d3 work copies under tmp-d3; output directory: $([ -e "$O/faults/d3" ] && echo there || echo none); line: $(fl d3 | cut -c1-300)"
  [[ $(fl b7) =~ ^DEMO\ b7\ step\ run\ rc=1\ seconds=[0-9]+:\ B7\ SUMMARY\ runs=6\ .*checks_wrong=1\ seconds=[0-9]+\ wrong_checks=image\ verdict=FAIL$ ]] \
    && grep -q '^B7CHECK wrong image: ' "$O/faults/b7/console.txt" 2> /dev/null \
    && chk ok faults-b7-image "the run is red on the program image and on nothing else: $(fl b7 | sed 's/^.*: B7 SUMMARY/B7 SUMMARY/')" \
    || chk wrong faults-b7-image "line: $(fl b7 | cut -c1-300); 'B7CHECK wrong' lines: $(grep -h '^B7CHECK wrong' "$O/faults/b7/console.txt" 2> /dev/null | cut -c1-160 | head -n 4 | tr '\n' ';')"
fi

if [ "$NAME" = all ]; then
  echo "=== B9 STEP seen $(TS)"
  # seen DEMO PATTERN FULL CMD...: the script with its own option, in the faulted clone; wanted: exit 1, the last line
  # as PATTERN, and its one bracketed number (what held) below FULL
  seen() {
    local d=$1 pat=$2 full=$3 t0 r l; shift 3
    mkdir -p /tmp/b9-seen
    t0=$(date +%s)
    # shellcheck disable=SC2086
    ( cd "$CLONE" && TMPDIR=/tmp/b9-seen $ENTRY "$@" ) > "$O/seen-$d.console.txt" 2>&1; r=$?
    l=$(tail -n 1 "$O/seen-$d.console.txt")
    echo "B9COST seen $d rc=$r seconds=$(( $(date +%s) - t0 ))"
    echo "B9RED seen $d: $(cut -c1-420 <<< "$l")"
    grep -hE '^(D1|D3) TAPE other' "$O/seen-$d.console.txt" | sed 's/^/B9RED seen '"$d"': /' | cut -c1-300
    [ $r = 1 ] && [[ $l =~ $pat ]] && [ "${BASH_REMATCH[1]}" -lt "$full" ] && chk ok "seen-$d" "exit 1; the check sees the fault and the line says the tape is not the recorded one: $(cut -c1-300 <<< "$l")" \
      || chk wrong "seen-$d" "exit $r; last line: $(cut -c1-400 <<< "$l")"
    gzip -9 -f "$O/seen-$d"/table-T?.txt 2> /dev/null
    find "$O/seen-$d" -type f \( -size +1023k -o -name '*.trace' -o -name '*.vcd' \) -printf 'not kept (large): %P %s bytes\n' -delete 2> /dev/null
    rm -rf /tmp/b9-seen
  }
  ENDING='; not the recorded tape: T[0B] \(asked for by --other-tape\): the numbers of the page do not apply to this run$'
  seen d1 "^D1 SUMMARY .*expect=([0-9]+)/882 .*verdict=RED$ENDING" 882 bash "$W/d1/run-d1.sh" --other-tape --out "$O/seen-d1"
  seen d3 "^D3 SUMMARY claims=32 ok=([0-9]+) wrong=[1-9][0-9]* verdict=FAIL$ENDING" 32 bash "$W/d3/run-d3.sh" --other-tape "$O/seen-d3"
  echo "B9INFO seen: job w11b9-rec2-20261222221344, before the scripts refused a foreign tape, had expect=828/882 for d1 and ok=27 wrong=5 for d3 with the same two faults"
fi
( cd "$CLONE" && git checkout -q -- "$T0F" "$TBF" "$FWF" )

echo "=== B9 STEP test $(TS)"
t0=$(date +%s)
( cd "$CLONE" && bash "$W/test_run_demos.sh" ) > "$O/test_run_demos.txt" 2>&1; r=$?
echo "B9COST test_run_demos seconds=$(( $(date +%s) - t0 ))"
s=$(tail -n 1 "$O/test_run_demos.txt")
grep -v '^DEMOSTEST ok' "$O/test_run_demos.txt" | cut -c1-400
case "$r $s" in "0 DEMOSTEST SUMMARY tests="*" fail=0") chk ok wrapper-test "$s" ;; *) chk wrong wrapper-test "rc=$r $s" ;; esac
st=$(git -C "$CLONE" status --porcelain --ignored)
[ -z "$st" ] && chk ok clone-unchanged-at-end "git status --porcelain --ignored is empty" || chk wrong clone-unchanged-at-end "$(head -n 8 <<< "$st" | tr '\n' ';')"

echo "B9RUN SUMMARY ok=$ok wrong=$wrong name=$NAME commit=$commit end=$(TS)"
[ "$wrong" = 0 ]

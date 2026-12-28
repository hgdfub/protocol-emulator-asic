#!/bin/bash
# Test of docs/plans/w11/ditto/run-demos.sh (W11-DITTO B9): the wrapper's OWN logic, on a made-up repository whose
# three demonstration scripts and four page checkers (the three pages' and the one of the page of the command itself,
# docs/public/demo-run.md) are stand-ins that end as the test tells them to. No OCaml, no
# simulator and no Python is needed or started (the wrapper's Python command is replaced by a shell stand-in through
# DEMOS_PYTHON; the stand-ins for dune and iverilog are empty scripts in a directory this test puts on PATH).
#   bash docs/plans/w11/ditto/test_run_demos.sh [WRAPPER]        (WRAPPER: default run-demos.sh beside this file)
# Everything is made under ${TMPDIR:-/tmp} in a new directory, removed at the end; the repository this file lies in is
# not written. Lines 'DEMOSTEST ok|FAIL <name>: ...', last 'DEMOSTEST SUMMARY tests=N pass=P fail=F'; exit 0 iff F=0.
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
WRAPPER=${1:-$HERE/run-demos.sh}
T=$(mktemp -d "${TMPDIR:-/tmp}/demostest.XXXXXX") || exit 2
trap 'chmod -R u+w "$T" 2>/dev/null; rm -rf "$T"' EXIT
FAKE=$T/repo; CTL=$T/ctl; BIN=$T/bin; W=docs/plans/w11/ditto
tests=0 pass=0 fail=0
ok() { tests=$((tests + 1)); pass=$((pass + 1)); echo "DEMOSTEST ok $1"; }
bad() { tests=$((tests + 1)); fail=$((fail + 1)); echo "DEMOSTEST FAIL $1: $2"; }
# t NAME COMMAND...: the test NAME passes iff COMMAND succeeds
t() { local n=$1; shift; if "$@"; then ok "$n"; else bad "$n" "rc=$RC; stdout: $(tail -n 4 "$T/out.txt" 2>/dev/null | tr '\n' '|' | cut -c1-500); stderr: $(tail -n 2 "$T/err.txt" 2>/dev/null | tr '\n' '|' | cut -c1-300)"; fi; }

# ---- the made-up repository ----
mkdir -p "$FAKE/$W/d1" "$FAKE/$W/d3" "$FAKE/$W/b7" "$FAKE/$W/run" "$FAKE/docs/public" "$FAKE/hw" "$CTL" "$BIN" "$T/tmp"
[ -f "$WRAPPER" ] && cp "$WRAPPER" "$FAKE/$W/run-demos.sh"
for p in demo-time-travel demo-decode-many demo-shadow-defect demo-run; do echo "page $p" > "$FAKE/docs/public/$p.md"; done
echo placeholder > "$FAKE/hw/x"
# stand-in for run-d1.sh: as the real one, it makes its work copy under TMPDIR (d1-work.*) with itself inside, and
# takes --in-place --plant X there; how it ends is read from CTL/d1 or CTL/d1-plant-X
cat > "$FAKE/$W/d1/run-d1.sh" <<'EOF'
#!/bin/bash
OUT= PLANT= INPLACE=0
echo "d1 cwd=$PWD args=$*" >> "$FAKE_CTL/calls.log"
while [ $# -gt 0 ]; do case $1 in --out) OUT=$2; shift 2;; --plant) PLANT=$2; shift 2;; --in-place) INPLACE=1; shift;; *) exit 2;; esac; done
if [ $INPLACE = 0 ]; then
  WORK=$(mktemp -d "${TMPDIR:-/tmp}/d1-work.XXXXXX") || exit 2
  mkdir -p "$WORK/docs/plans/w11/ditto/d1" && cp "$0" "$WORK/docs/plans/w11/ditto/d1/run-d1.sh"
fi
[ -n "$OUT" ] && mkdir -p "$OUT" && echo x > "$OUT/check.txt"
key=d1; [ -n "$PLANT" ] && key=d1-plant-$PLANT
mode=$(cat "$FAKE_CTL/$key" 2>/dev/null || echo default)
H='D1 SUMMARY tape=TA 18 words, flagged: 14,15;'; Z='build 1 s, queries 2 s, total 3 s;'
green() { echo "$H expect=882/882 cause=ok replay=ok red=none checks=PASS; freeze-test=ok; plant=${PLANT:-none}; $Z verdict=PASS"; }
NOTREC='not the recorded tape: T0 (asked for by --other-tape): the numbers of the page do not apply to this run'
echo "D1 recorded tapes: TA, T0 are the recorded ones (git blob ids dfeaf89dad2a, e8a94b63b0a5)"
case "$mode:$PLANT" in
  default:) green; exit 0 ;;
  default:expect) echo "$H expect=881/882 cause=ok replay=ok red=expect-walk checks=RED; freeze-test=ok; plant=expect; $Z verdict=RED"; exit 1 ;;
  default:cause) echo "$H expect=882/882 cause=RED replay=ok red=cause-14,cause-14-tape checks=RED; freeze-test=ok; plant=cause; $Z verdict=RED"; exit 1 ;;
  default:tape) echo "$H expect=882/882 cause=ok replay=ok red=none checks=PASS; freeze-test=RED; plant=tape; $Z verdict=RED"; exit 1 ;;
  fail:*) echo "$H expect=880/882 cause=ok replay=ok red=expect-word checks=RED; freeze-test=ok; plant=none; $Z verdict=RED"; exit 1 ;;
  nosummary:*) echo "D1 tapes: something"; exit 0 ;;
  pass-rc1:*) green; exit 1 ;;
  red-rc0:*) echo "$H expect=880/882 cause=ok replay=ok red=expect-word checks=RED; freeze-test=ok; plant=none; $Z verdict=RED"; exit 0 ;;
  green:*) green; exit 0 ;;                       # a red check that is not red
  crash:*) echo "D1 STOP: the build failed"; exit 1 ;;
  other-red:*) echo "$H expect=700/882 cause=ok replay=ok red=expect-word,expect-push checks=RED; freeze-test=ok; plant=$PLANT; $Z verdict=RED"; exit 1 ;;
  stop-tape:*) echo "D1 STOP: tape T0 (docs/plans/w7-a3/set/W-04.r19.9O2.3M.p25/tape.words) is not the recorded one (T0: git blob id 111111111111, recorded e8a94b63b0a5); nothing was run. The numbers of the page belong to the recorded tapes; to replay this one all the same, give --other-tape"; exit 1 ;;
  other-tape:*) echo "$(green); $NOTREC"; exit 0 ;;
  nowork:*) rmdir "$WORK/docs/plans/w11/ditto/d1" 2>/dev/null; rm -rf "$WORK"; green; exit 0 ;;
esac
exit 3
EOF
cat > "$FAKE/$W/d3/run-d3.sh" <<'EOF'
#!/bin/bash
echo "d3 cwd=$PWD args=$*" >> "$FAKE_CTL/calls.log"
[ -n "${1:-}" ] && mkdir -p "$1" && echo x > "$1/claims.txt"
case $(cat "$FAKE_CTL/d3" 2>/dev/null || echo default) in
  default) echo "run-d3: outputs in ${1:-?}; 3 s in all"; echo "D3 SUMMARY claims=32 ok=32 wrong=0 verdict=PASS"; exit 0 ;;
  fail) echo "D3 SUMMARY claims=32 ok=31 wrong=1 verdict=FAIL"; exit 1 ;;
  sleep) sleep 6; echo "D3 SUMMARY claims=32 ok=32 wrong=0 verdict=PASS"; exit 0 ;;
  refuse) echo "run-d3: the build failed:" >&2; exit 2 ;;
  stop-tape) echo "D3 STOP: tape TB (docs/plans/w9/q28r/r3set/W-04.r19.9O2.3M.p25/tape.words) is not the recorded one (TB: git blob id 222222222222, recorded 7adf61a15a58); nothing was run. The numbers of the page belong to the recorded tapes; to replay this one all the same, give --other-tape"; exit 1 ;;
  other-tape) echo "D3 SUMMARY claims=32 ok=32 wrong=0 verdict=PASS; not the recorded tape: TB (asked for by --other-tape): the numbers of the page do not apply to this run"; exit 0 ;;
esac
EOF
cat > "$FAKE/$W/b7/run-b7.sh" <<'EOF'
#!/bin/bash
echo "b7 cwd=$PWD args=$*" >> "$FAKE_CTL/calls.log"
[ -n "${1:-}" ] && mkdir -p "$1" && echo x > "$1/console.txt"
case $(cat "$FAKE_CTL/b7" 2>/dev/null || echo default) in
  default) echo "B7 SUMMARY runs=6 pass=6 fail=0 checks_ok=52 checks_wrong=0 seconds=3 verdict=PASS"; exit 0 ;;
  fail) echo "B7 SUMMARY runs=6 pass=5 fail=1 checks_ok=51 checks_wrong=1 seconds=3 wrong_checks=expect-defect-cyclesim verdict=FAIL"; exit 1 ;;
  image) echo "B7 SUMMARY runs=6 pass=6 fail=0 checks_ok=51 checks_wrong=1 seconds=3 wrong_checks=image verdict=FAIL"; exit 1 ;;
  other-image) echo "B7 SUMMARY runs=6 pass=6 fail=0 checks_ok=51 checks_wrong=0 seconds=3 verdict=PASS; the program image is not the recorded one (asked for by --other-image): the numbers of the page do not apply to this run"; exit 0 ;;
  fewer) echo "B7 SUMMARY runs=4 pass=4 fail=0 checks_ok=40 checks_wrong=0 seconds=3 verdict=PASS"; exit 0 ;;
esac
EOF
for d in d1 d3 b7 run; do echo "# stand-in, never run by Python" > "$FAKE/$W/$d/pagecheck.py"; done
# stand-in for the Python command (not named python3): it only records the call and ends as CTL/page-<demo> says
cat > "$BIN/fakepy" <<'EOF'
#!/bin/bash
echo "py cwd=$PWD args=$*" >> "$FAKE_CTL/calls.log"
d=; for a in "$@"; do case $a in */d1/pagecheck.py) d=d1;; */d3/pagecheck.py) d=d3;; */b7/pagecheck.py) d=b7;; */run/pagecheck.py) d=run;; esac; done
[ -n "$d" ] || { echo "fakepy: not a page check: $*"; exit 9; }
# as the real page checkers, it asks git about the repository it is started in
git rev-parse HEAD > /dev/null 2>&1 || { echo "fakepy: git refuses the repository in $PWD"; exit 7; }
if [ $d = run ]; then      # the check of docs/public/demo-run.md: its last line and exit status as CTL/page-run says
  case $(cat "$FAKE_CTL/page-run" 2>/dev/null || echo default) in
    default) echo "RUNPAGE ok length: 835 words"; echo "RUNPAGE checks=10 ok=10 wrong=0 words=835 verdict=PASS"; exit 0 ;;
    fail) echo "RUNPAGE checks=10 ok=9 wrong=1 words=835 verdict=FAIL"; exit 1 ;;
    fail-rc0) echo "RUNPAGE checks=10 ok=9 wrong=1 words=835 verdict=FAIL"; exit 0 ;;
    pass-rc1) echo "RUNPAGE checks=10 ok=10 wrong=0 words=835 verdict=PASS"; exit 1 ;;
    miscount) echo "RUNPAGE checks=10 ok=9 wrong=0 words=835 verdict=PASS"; exit 0 ;;
    noline) echo "usage: pagecheck.py RUNDIR [PAGE]"; exit 0 ;;
  esac
  exit 3
fi
case $(cat "$FAKE_CTL/page-$d" 2>/dev/null || echo default) in
  default) echo "PAGECHECK SUMMARY $d verdict=PASS"; exit 0 ;;
  fail) echo "PAGECHECK SUMMARY $d red=numbers verdict=RED"; exit 1 ;;
esac
EOF
printf '#!/bin/bash\nexit 0\n' > "$BIN/dune"; cp "$BIN/dune" "$BIN/iverilog"
chmod +x "$BIN/fakepy" "$BIN/dune" "$BIN/iverilog"
# the system commands the wrapper and the stand-ins use, and nothing else: so that 'no dune' and 'no simulator' hold
# on any machine (in the HDL image iverilog is also reachable through /usr/bin; seen in job w11b9-rec1-20261222212830)
mkdir -p "$T/sysbin"
for c in bash basename cat chmod cp cut date dirname env find git grep head ls mkdir mktemp rm rmdir sed sleep sort stat tail tar timeout tr wc; do
  p=$(command -v "$c") || { echo "DEMOSTEST FAIL setup: the command $c is not on PATH"; exit 2; }
  ln -s "$p" "$T/sysbin/$c"
done
G=(git -C "$FAKE" -c user.name=test -c user.email=test@example.invalid -c commit.gpgsign=false)
"${G[@]}" init -q . && "${G[@]}" add -A && "${G[@]}" commit -q -m one && echo second >> "$FAKE/hw/x" && "${G[@]}" commit -q -a -m two \
  || { echo "DEMOSTEST FAIL setup: git could not make the made-up repository"; exit 2; }

snapshot() { ( cd "$1" && find . -path ./.git -prune -o -print | sort && find . -path ./.git -prune -o -type f -print0 | sort -z | xargs -0 sha256sum && git status --porcelain --ignored ); }
snapshot "$FAKE" > "$T/snap0.txt"
unchanged() { snapshot "$FAKE" > "$T/snap1.txt"; cmp -s "$T/snap0.txt" "$T/snap1.txt"; }
ctl() { rm -f "$CTL"/*; local kv; for kv in "$@"; do echo "${kv#*=}" > "$CTL/${kv%%=*}"; done; }
# run ARGS...: the wrapper of the made-up repository, started from another directory; RC, out.txt, err.txt
RC=0 REPO=$FAKE LIMIT=60 TMPD=$T/tmp SYS=$T/sysbin XPATH=$BIN:$T/sysbin OTHEROWNER=
run() {
  RC=0
  # OTHEROWNER=1: git behaves as if the repository belonged to another user (git's own switch for its tests)
  ( cd "$T" && { [ -z "$OTHEROWNER" ] || export GIT_TEST_ASSUME_DIFFERENT_OWNER=1; } && FAKE_CTL=$CTL DEMOS_PYTHON=$BIN/fakepy DEMOS_STEP_LIMIT=$LIMIT TMPDIR=$TMPD PATH=$XPATH \
    bash "$REPO/$W/run-demos.sh" "$@" ) > "$T/out.txt" 2> "$T/err.txt" || RC=$?
}
last() { tail -n 1 "$T/out.txt"; }
calls() { grep -c "$1" "$CTL/calls.log" 2>/dev/null || true; }
has() { grep -qE -- "$1" "$T/out.txt"; }
nocalls() { [ ! -s "$CTL/calls.log" ]; }
refused() { [ "$RC" = 2 ] && ! grep -q '^DEMOS SUMMARY' "$T/out.txt" && nocalls && grep -qE -- "$1" "$T/err.txt"; }

# ---- refusals: exit 2, a reason on stderr, nothing run, no summary line ----
ctl; run;                          t refuse-no-name refused 'usage|d1\|d3\|b7\|all'
ctl; run d2;                       t refuse-unknown-name refused "unknown name 'd2'"
ctl; run d1 D3;                    t refuse-unknown-name-after-good refused "unknown name 'D3'"
ctl; run --fast all;               t refuse-unknown-option refused "unknown option '--fast'"
ctl; run --out;                    t refuse-out-without-value refused '--out needs'
ctl; run --out "$FAKE/out" all;    t refuse-out-inside-repository refused 'inside the repository'
mkdir -p "$T/full" && echo x > "$T/full/x"
ctl; run --out "$T/full" all;      t refuse-out-not-empty refused 'not empty'
TMPD=$FAKE/tmp; ctl; run all;      t refuse-scratch-inside-repository refused 'inside the repository'; TMPD=$T/tmp
t refuse-left-the-repository-alone unchanged
XPATH=$SYS; ctl; run d1;           t refuse-no-dune refused 'dune.*image'; XPATH=$BIN:$SYS
mkdir -p "$T/bin-nosim" && cp "$BIN/dune" "$T/bin-nosim/dune"
XPATH=$T/bin-nosim:$SYS; ctl; run b7;    t refuse-b7-without-simulator refused 'iverilog'
XPATH=$T/bin-nosim:$SYS; ctl; run d1 d3; t short-path-needs-no-simulator test "$RC" = 0; XPATH=$BIN:$SYS
mkdir -p "$T/plain" && ( cd "$FAKE" && tar -cf - --exclude=.git . ) | tar -xf - -C "$T/plain"
REPO=$T/plain; ctl; run all;       t refuse-page-checks-without-git refused 'git checkout.*--no-page-checks'
REPO=$T/plain; ctl; run --no-page-checks d3; t no-git-but-no-page-checks test "$RC" = 0; REPO=$FAKE
git clone -q --depth 1 "file://$FAKE" "$T/shallow" 2>/dev/null
REPO=$T/shallow; ctl; run all;     t refuse-page-checks-on-shallow-clone refused 'shallow.*--no-page-checks'; REPO=$FAKE

# ---- all green ----
ctl; run --out "$T/o-all" all
t all-green-exit0 test "$RC" = 0
t all-green-last-line eval '[[ $(last) =~ ^DEMOS\ SUMMARY\ demos=3\ pass=3\ fail=0\ red_checks=run\ page_checks=run\ seconds=[0-9]+\ verdict=PASS$ ]]'
t all-green-three-lines-in-order eval '[ "$(grep -E "^DEMO (d1|d3|b7) " "$T/out.txt" | grep -v " step " | sed "s/^DEMO \([a-z0-9]*\) .*verdict=\([A-Z]*\)$/\1:\2/" | tr "\n" " ")" = "d1:PASS d3:PASS b7:PASS " ]'
t all-green-d1-line has '^DEMO d1 run=ok red=3/3 page=ok seconds=[0-9]+ verdict=PASS$'
t all-green-d3-line has '^DEMO d3 run=ok red=in-run page=ok seconds=[0-9]+ verdict=PASS$'
t all-green-b7-line has '^DEMO b7 run=ok red=in-run page=ok seconds=[0-9]+ verdict=PASS$'
t all-green-quotes-each-script-line eval 'has "^DEMO d1 step run rc=0 seconds=[0-9]+: D1 SUMMARY .*verdict=PASS$" && has "^DEMO d3 step run rc=0 seconds=[0-9]+: D3 SUMMARY claims=32 ok=32 wrong=0 verdict=PASS$" && has "^DEMO b7 step run rc=0 seconds=[0-9]+: B7 SUMMARY runs=6 .*verdict=PASS$"'
t all-green-scripts-run-from-the-root eval '[ "$(calls "^d1 cwd=$FAKE args=--out $T/o-all/d1$")" = 1 ] && [ "$(calls "^d3 cwd=$FAKE args=$T/o-all/d3$")" = 1 ] && [ "$(calls "^b7 cwd=$FAKE args=$T/o-all/b7$")" = 1 ]'
t all-green-red-checks-in-d1s-own-copy eval '[ "$(calls "^d1 cwd=$T/tmp/demos\.[A-Za-z0-9]*/tmp-d1/d1-work\.[A-Za-z0-9]* args=--in-place --plant \(expect\|cause\|tape\) --out $T/o-all/d1-red-\(expect\|cause\|tape\)$")" = 3 ]'
t all-green-page-checks-as-documented eval '[ "$(calls "^py cwd=$FAKE args=-I -B $W/d1/pagecheck.py --page docs/public/demo-time-travel.md --raw $W/d1/raw/d1-j4/out/d1/d1-fresh.txt$")" = 1 ] && [ "$(calls "^py cwd=$FAKE args=-I -B $W/d3/pagecheck.py $W/d3/raw/w11d3-g1-20261222130002 docs/public/demo-decode-many.md --b4 $W/b4/page$")" = 1 ] && [ "$(calls "^py cwd=$FAKE args=-I -B $W/b7/pagecheck.py $W/b7/raw/w11b7s2-a3-20261222172435 docs/public/demo-shadow-defect.md --first $W/b7/raw/w11b7s2-a1-20261222170351$")" = 1 ]'
t all-green-outputs-kept eval '[ -f "$T/o-all/d1/check.txt" ] && [ -f "$T/o-all/d3/claims.txt" ] && [ -f "$T/o-all/b7/console.txt" ] && [ -s "$T/o-all/d1.console.txt" ] && [ -s "$T/o-all/d1-red-tape.console.txt" ] && [ -s "$T/o-all/b7-page.console.txt" ]'
t all-green-repository-unchanged unchanged
# the page of the command itself (docs/public/demo-run.md): one more step, no fourth demonstration
RUNPAGE_CALL="^py cwd=$FAKE args=-I -B $W/run/pagecheck.py $W/b9/raw/w11b9-[a-z0-9]*-[0-9]\{14\} docs/public/demo-run.md$"
t all-green-run-page-step has '^DEMO run step page rc=0 seconds=[0-9]+: RUNPAGE checks=10 ok=10 wrong=0 words=835 verdict=PASS$'
t all-green-run-page-as-ruled eval '[ "$(calls "$RUNPAGE_CALL")" = 1 ] && [ "$(calls "run/pagecheck.py")" = 1 ]'
t all-green-run-page-console-kept test -s "$T/o-all/run-page.console.txt"
t all-green-run-page-is-no-fourth-demonstration eval '[ "$(grep -cE "^DEMO [a-z0-9]+ run=" "$T/out.txt")" = 3 ] && [ "$(grep -E "^DEMO " "$T/out.txt" | grep -vcE "^DEMO [a-z0-9]+ step ")" = 3 ] && [ "$(grep -c "^DEMOS SUMMARY " "$T/out.txt")" = 1 ]'
t all-green-run-page-step-before-the-result-lines eval '[ "$(grep -nE "^DEMO run step page rc=" "$T/out.txt" | cut -d: -f1)" -lt "$(grep -nE "^DEMO d1 run=" "$T/out.txt" | cut -d: -f1)" ]'

# ---- selections ----
ctl; run d3
t only-d3 eval '[ "$RC" = 0 ] && [ "$(calls "^d3 ")" = 1 ] && [ "$(calls "^d1 ")" = 0 ] && [ "$(calls "^b7 ")" = 0 ] && [ "$(calls "^py ")" = 1 ] && [[ $(last) =~ ^DEMOS\ SUMMARY\ demos=1\ pass=1\ fail=0\ .*verdict=PASS$ ]]'
ctl; run short
t short-is-d1-d3 eval '[ "$RC" = 0 ] && [ "$(calls "^d3 ")" = 1 ] && [ "$(calls "^d1 ")" = 4 ] && [ "$(calls "^b7 ")" = 0 ] && [[ $(last) =~ demos=2\ pass=2\ fail=0 ]]'
ctl; run b7 d1 d1
t names-once-in-fixed-order eval '[ "$RC" = 0 ] && [ "$(grep -E "^DEMO (d1|d3|b7) run=" "$T/out.txt" | cut -d" " -f2 | tr "\n" " ")" = "d1 b7 " ] && [[ $(last) =~ demos=2\ pass=2 ]]'
ctl; run --no-red d1
t no-red eval '[ "$RC" = 0 ] && [ "$(calls "^d1 ")" = 1 ] && has "^DEMO d1 run=ok red=skipped page=ok seconds=[0-9]+ verdict=PASS$" && [[ $(last) =~ red_checks=skipped\ page_checks=run\ .*verdict=PASS$ ]]'
ctl; run d1 d3 b7
t run-page-with-the-three-names eval '[ "$RC" = 0 ] && [ "$(calls "$RUNPAGE_CALL")" = 1 ] && has "^DEMO run step page rc=0 "'
ctl; run short
t run-page-not-with-short eval '[ "$RC" = 0 ] && [ "$(calls "run/pagecheck.py")" = 0 ] && ! has "^DEMO run "'
ctl; run b7
t run-page-not-with-one-name eval '[ "$RC" = 0 ] && [ "$(calls "run/pagecheck.py")" = 0 ] && ! has "^DEMO run "'
ctl; run --no-page-checks all
t no-page-checks-no-run-page eval '[ "$RC" = 0 ] && [ "$(calls "run/pagecheck.py")" = 0 ] && ! has "^DEMO run "'
t no-page-checks eval '[ "$RC" = 0 ] && [ "$(calls "^py ")" = 0 ] && has "^DEMO b7 run=ok red=in-run page=skipped seconds=[0-9]+ verdict=PASS$" && [[ $(last) =~ red_checks=run\ page_checks=skipped\ .*verdict=PASS$ ]]'

# ---- a failing demonstration: its line FAIL, the others still run, the last line FAIL, exit 1 ----
ctl d3=fail; run all
t d3-fails-exit1 test "$RC" = 1
t d3-fails-last-line eval '[[ $(last) =~ ^DEMOS\ SUMMARY\ demos=3\ pass=2\ fail=1\ .*verdict=FAIL$ ]]'
t d3-fails-its-line has '^DEMO d3 run=FAIL red=in-run page=ok seconds=[0-9]+ verdict=FAIL$'
t d3-fails-others-still-pass eval 'has "^DEMO d1 run=ok red=3/3 page=ok seconds=[0-9]+ verdict=PASS$" && has "^DEMO b7 run=ok .*verdict=PASS$"'
t d3-fails-repository-unchanged unchanged
ctl d3=refuse; run d3;       t d3-script-stops eval '[ "$RC" = 1 ] && has "^DEMO d3 run=FAIL .*verdict=FAIL$" && has "^DEMO d3 step run rc=2 "'
ctl b7=fail; run b7;         t b7-fails eval '[ "$RC" = 1 ] && has "^DEMO b7 run=FAIL .*verdict=FAIL$" && [[ $(last) =~ verdict=FAIL$ ]]'
ctl b7=fewer; run b7;        t b7-pass-line-with-fewer-runs-is-not-a-pass eval '[ "$RC" = 1 ] && has "^DEMO b7 run=FAIL "'
ctl d1=fail; run d1;         t d1-fails-and-its-red-checks-are-not-run eval '[ "$RC" = 1 ] && has "^DEMO d1 run=FAIL red=not-run page=ok seconds=[0-9]+ verdict=FAIL$" && [ "$(calls "^d1 ")" = 1 ]'
ctl d1=nosummary; run d1;    t d1-exit0-without-summary-line eval '[ "$RC" = 1 ] && has "^DEMO d1 run=FAIL "'
ctl d1=pass-rc1; run d1;     t d1-pass-line-but-exit1 eval '[ "$RC" = 1 ] && has "^DEMO d1 run=FAIL "'
ctl d1=red-rc0; run d1;      t d1-red-line-but-exit0 eval '[ "$RC" = 1 ] && has "^DEMO d1 run=FAIL "'
LIMIT=2; ctl d3=sleep; run d3; LIMIT=60
t step-over-its-limit eval '[ "$RC" = 1 ] && has "^DEMO d3 step run rc=124 .*over the limit of 2 s" && has "^DEMO d3 run=FAIL "'

# ---- a red check that is not red, or red for another reason, or that did not run ----
ctl d1-plant-cause=green; run d1
t red-check-not-red eval '[ "$RC" = 1 ] && has "^DEMO d1 run=ok red=2/3 page=ok seconds=[0-9]+ verdict=FAIL$" && has "^DEMO d1 step red-cause rc=0 .*NOT RED"'
ctl d1-plant-tape=crash; run d1
t red-check-crashed eval '[ "$RC" = 1 ] && has "^DEMO d1 run=ok red=2/3 .*verdict=FAIL$" && has "^DEMO d1 step red-tape rc=1 .*NOT RED"'
ctl d1-plant-expect=other-red; run d1
t red-check-red-for-another-reason eval '[ "$RC" = 1 ] && has "^DEMO d1 run=ok red=2/3 .*verdict=FAIL$"'
ctl d1=crash; run d1
t red-checks-not-run-after-a-failed-run eval '[ "$RC" = 1 ] && has "^DEMO d1 run=FAIL red=not-run .*verdict=FAIL$" && [ "$(calls "^d1 ")" = 1 ]'
ctl d1=nowork; run d1
t red-checks-need-the-work-copy eval '[ "$RC" = 1 ] && has "^DEMO d1 run=ok red=0/3 .*verdict=FAIL$" && has "^DEMO d1 step red rc=- .*work copy" && [ "$(calls "^d1 ")" = 1 ]'

# ---- a failing page check ----
ctl page-b7=fail; run all
t page-check-fails eval '[ "$RC" = 1 ] && has "^DEMO b7 run=ok red=in-run page=FAIL seconds=[0-9]+ verdict=FAIL$" && has "^DEMO d3 run=ok red=in-run page=ok .*verdict=PASS$" && [[ $(last) =~ demos=3\ pass=2\ fail=1\ .*verdict=FAIL$ ]]'

# ---- the page of the command itself is not as its recorded job: the three demonstrations keep their lines, the last
# line and the exit status are FAIL ----
RPFAIL='^DEMOS SUMMARY demos=3 pass=3 fail=0 red_checks=run page_checks=run-page-FAIL seconds=[0-9]+ verdict=FAIL$'
ctl page-run=fail; run all
t run-page-fails-exit1 test "$RC" = 1
t run-page-fails-last-line eval '[[ $(last) =~ $RPFAIL ]]'
t run-page-fails-step-line has '^DEMO run step page rc=1 seconds=[0-9]+: RUNPAGE checks=10 ok=9 wrong=1 words=835 verdict=FAIL \(NOT '
t run-page-fails-demonstrations-keep-their-lines eval '[ "$(grep -cE "^DEMO (d1|d3|b7) run=ok .*page=ok .*verdict=PASS$" "$T/out.txt")" = 3 ]'
ctl page-run=fail-rc0; run all;  t run-page-fail-line-but-exit0 eval '[ "$RC" = 1 ] && [[ $(last) =~ $RPFAIL ]]'
ctl page-run=pass-rc1; run all;  t run-page-pass-line-but-exit1 eval '[ "$RC" = 1 ] && [[ $(last) =~ $RPFAIL ]]'
ctl page-run=miscount; run all;  t run-page-ok-is-not-checks eval '[ "$RC" = 1 ] && [[ $(last) =~ $RPFAIL ]]'
ctl page-run=noline; run all;    t run-page-exit0-without-its-line eval '[ "$RC" = 1 ] && [[ $(last) =~ $RPFAIL ]]'
ctl d3=fail page-run=fail; run all
t run-page-and-a-demonstration-fail eval '[ "$RC" = 1 ] && [[ $(last) =~ ^DEMOS\ SUMMARY\ demos=3\ pass=2\ fail=1\ red_checks=run\ page_checks=run-page-FAIL\ .*verdict=FAIL$ ]]'
ctl d3=fail; run all
t run-page-still-run-after-a-failed-demonstration eval '[ "$RC" = 1 ] && [ "$(calls "$RUNPAGE_CALL")" = 1 ] && [[ $(last) =~ ^DEMOS\ SUMMARY\ demos=3\ pass=2\ fail=1\ red_checks=run\ page_checks=run\ .*verdict=FAIL$ ]]'

# ---- the scripts' own refusals and options (after B9): a tape or a program image that is not the recorded one. The
# stop is a fail; a line that ends with the option's words after the verdict is not the line of a pass; the wrapper
# has no way to give the options ----
ctl d1=stop-tape; run d1
t d1-stops-on-a-foreign-tape eval '[ "$RC" = 1 ] && has "^DEMO d1 step run rc=1 seconds=[0-9]+: D1 STOP: tape T0 .*is not the recorded one" && has "^DEMO d1 run=FAIL red=not-run page=ok seconds=[0-9]+ verdict=FAIL$" && [ "$(calls "^d1 ")" = 1 ]'
ctl d3=stop-tape; run d3
t d3-stops-on-a-foreign-tape eval '[ "$RC" = 1 ] && has "^DEMO d3 step run rc=1 seconds=[0-9]+: D3 STOP: tape TB .*is not the recorded one" && has "^DEMO d3 run=FAIL red=in-run page=ok seconds=[0-9]+ verdict=FAIL$"'
ctl d1=other-tape; run d1
t d1-line-of-other-tape-is-not-a-pass eval '[ "$RC" = 1 ] && has "^DEMO d1 run=FAIL red=not-run .*verdict=FAIL$" && [ "$(calls "^d1 ")" = 1 ]'
ctl d3=other-tape; run d3
t d3-line-of-other-tape-is-not-a-pass eval '[ "$RC" = 1 ] && has "^DEMO d3 run=FAIL .*verdict=FAIL$"'
ctl b7=image; run b7
t b7-wrong-image eval '[ "$RC" = 1 ] && has "^DEMO b7 step run rc=1 seconds=[0-9]+: B7 SUMMARY .*wrong_checks=image verdict=FAIL$" && has "^DEMO b7 run=FAIL .*verdict=FAIL$"'
ctl b7=other-image; run b7
t b7-line-of-other-image-is-not-a-pass eval '[ "$RC" = 1 ] && has "^DEMO b7 run=FAIL .*verdict=FAIL$"'
ctl; run --other-tape d1;        t refuse-other-tape refused "unknown option '--other-tape'"
ctl; run --other-image b7;       t refuse-other-image refused "unknown option '--other-image'"

# ---- a repository that belongs to another user than the one who runs the command (a reader's clone mounted into the
# container, where the user is the image's): git refuses such a repository ("dubious ownership") unless it is told to
# accept it. The command says so and accepts it for itself and for what it starts; nothing is refused.
# Where git accepts any repository without being told (the HDL image: its system configuration says safe.directory =
# *, env/hdl/Dockerfile; seen in job w11b9-rec4-20261223055120, where the first form of these cases wanted the line
# all the same), nothing is refused either, and the command must NOT say that git refuses: the two cases about the
# line then want it absent ----
NOTE='^run-demos: git refuses this repository because it belongs to another user'
if GIT_TEST_ASSUME_DIFFERENT_OWNER=1 PATH=$XPATH git -C "$FAKE" rev-parse --git-dir > /dev/null 2>&1; then
  GITREFUSES=0; echo "DEMOSTEST note: git here accepts a repository of another user without being told; the cases other-owner-* want no line about a refusal"
else GITREFUSES=1; fi
said_iff_refused() { if [ $GITREFUSES = 1 ]; then has "$NOTE"; else ! has "$NOTE"; fi; }
OTHEROWNER=1; ctl; run all
t other-owner-all-green eval '[ "$RC" = 0 ] && [[ $(last) =~ ^DEMOS\ SUMMARY\ demos=3\ pass=3\ fail=0\ red_checks=run\ page_checks=run\ seconds=[0-9]+\ verdict=PASS$ ]] && [ "$(calls "^py ")" = 4 ]'
t other-owner-says-so-iff-git-refuses said_iff_refused
t other-owner-names-the-commit eval 'has "^run-demos: d1 d3 b7; repository $FAKE \([0-9a-f]{40}\); "'
OTHEROWNER=1; ctl; run --no-page-checks d3
t other-owner-without-page-checks eval '[ "$RC" = 0 ] && said_iff_refused'
OTHEROWNER=; ctl; run d3
t same-owner-says-nothing eval '[ "$RC" = 0 ] && ! has "$NOTE"'
t other-owner-left-the-repository-unchanged unchanged

# ---- a tree whose files are read-only by mode (chmod; not a read-only mount, which leaves the modes alone): the
# scripts' scratch copies inherit the modes and fail in their first step, the design ID (seen with the real scripts in
# job w11b9-rec1-20261222212830). The wrapper refuses with that reason. This replaces the test
# 'read-only-repository', which wanted a PASS on such a tree: with stand-ins that was true, with the real scripts not. ----
chmod -R a-w "$FAKE"
ctl; run all
t refuse-tree-read-only-by-mode refused 'read-only by mode'
chmod -R u+w "$FAKE"
t read-only-run-left-it-unchanged unchanged

echo "DEMOSTEST SUMMARY tests=$tests pass=$pass fail=$fail"
[ "$fail" = 0 ]

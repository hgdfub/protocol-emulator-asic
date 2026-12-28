#!/bin/bash
# One command for the three Ditto demonstrations (W11-DITTO B9). Run it inside the project's HDL image (built from
# env/hdl; how to build and start it: docs/public/demo-run.md), from anywhere:
#
#     bash docs/plans/w11/ditto/run-demos.sh [--out DIR] [--no-red] [--no-page-checks] d1|d3|b7|short|all ...
#
#   d1     "time travel" (docs/public/demo-time-travel.md): replay of two committed tapes on the chip's Hardcaml
#          source. No RTL simulator. Then its three red checks (--plant expect, cause, tape), each a full replay.
#   d3     "record once, decode many" (docs/public/demo-decode-many.md), the first table and the red checks R1 to R3:
#          replay of committed tapes with other settings and other firmware. No RTL simulator.
#          (The rows N1, N4, N3 and R4 to R6 of that page are new chip runs of a recorded job; no reader's script
#          makes them again.)
#   b7     "someone else's defect" (docs/public/demo-shadow-defect.md): six runs, two of them NEW CHIP RUNS in the RTL
#          simulator (Icarus Verilog with cocotb), and its red checks.
#   The scripts themselves stop (d1, d3) or are red (b7) when a tape or the program image of the checkout is not the
#   recorded one: the numbers of the pages belong to the recorded ones. Their options that run such a thing all the
#   same (--other-tape, --other-image) are not given by this command, and a line that ends with those options'
#   words is not the line of a pass here.
#   short  = d1 d3: the short path, replay of committed tapes only.
#   all    = d1 d3 b7: the long path, with the new chip runs.
# Seconds measured on a 4-thread, 8 GB machine: docs/public/demo-run.md.
#
# What it does, for each chosen demonstration, in the order d1, d3, b7:
#   run    the page's own command (run-d1.sh, run-d3.sh, run-b7.sh), from the root of the repository. Each of those
#          scripts copies the sources it needs into a new scratch directory, writes the design ID into that copy,
#          builds its tools there with dune, runs, and judges its own outputs. This wrapper does not repeat any of
#          that: it gives each script a scratch directory (TMPDIR) and an output directory, bounds its time, and
#          holds its last line and exit status to the form of a pass.
#   red    d1: run-d1.sh --in-place --plant expect|cause|tape in the work copy the run just made (no second build);
#          each must end RED, for its own reason. d3 and b7 make their red checks inside the run ("in-run").
#   page   the page checker of the demonstration, by its documented command line: the committed page against the
#          recorded run it names. This needs a git checkout with its history (not a shallow clone, not an archive).
# And once, after the demonstrations, when all three are chosen (the run that docs/public/demo-run.md quotes) and the
# page checks are not left out: the checker of that page, the page of this command, against the recorded job it
# names ('DEMO run step page ...'). It is a step, not a fourth demonstration: it has no line of its own below and is
# not counted in demos=, pass=, fail=; if it fails, the last line says page_checks=run-page-FAIL and verdict=FAIL.
# Nothing is written into the repository: the scratch copies and builds go under ${TMPDIR:-/tmp}/demos.XXXXXX, the
# outputs to DIR (default: out/ in that scratch directory); a DIR or TMPDIR inside the repository is refused. The
# repository may be mounted read-only (docker -v ...:ro); a tree made read-only by chmod is refused, because the
# scripts' copies inherit the modes.
# A repository that belongs to another user than the one who runs this command (a reader's clone mounted into the
# container, where the user is the image's): git refuses such a repository ("dubious ownership"). The reader started
# this script from it, so it is accepted: safe.directory for this repository, in the environment of this command and
# of what it starts (git's configuration by environment; no configuration file is written), and one line says so.
#   --no-red          leave out d1's three red checks (about two thirds of d1's time); the lines say red=skipped
#   --no-page-checks  leave out the page checks (the lines say page=skipped)
#
# Lines:  DEMO <name> step <step> rc=<n> seconds=<n>: <the step's last line>        (<name>: d1, d3, b7, or run)
#         DEMO <name> run=ok|FAIL red=<k>/<n>|in-run|skipped|not-run page=ok|FAIL|skipped seconds=<n> verdict=PASS|FAIL
# last:   DEMOS SUMMARY demos=<n> pass=<n> fail=<n> red_checks=run|skipped page_checks=run|skipped|run-page-FAIL
#         seconds=<n> verdict=PASS|FAIL
# Exit status 0 only if every chosen demonstration is PASS and the step of the page of this command, if made, held;
# 1 if not; 2 if the command was refused (nothing was run then: unknown name or option, missing tool, DIR not
# usable, no git history for the page checks).
# Environment: DEMOS_STEP_LIMIT (seconds one step may take, default 1800); DEMOS_PYTHON (the Python command, default
# python3; the test docs/plans/w11/ditto/test_run_demos.sh replaces it).
set -uo pipefail
W=docs/plans/w11/ditto
refuse() { echo "run-demos: $*" >&2; exit 2; }
usage() { echo "usage: bash $W/run-demos.sh [--out DIR] [--no-red] [--no-page-checks] d1|d3|b7|short|all ...   (see the head of the script)"; }
SRC=$(cd "$(dirname "$0")/../../../.." && pwd -P) || refuse "cannot find the repository above $0"
PY=${DEMOS_PYTHON:-python3}
LIMIT=${DEMOS_STEP_LIMIT:-1800}
IMG="run this inside the HDL image built from env/hdl (docs/public/demo-run.md)"

# ---- arguments ----
OUT= RED=1 PAGE=1 w_d1=0 w_d3=0 w_b7=0 names=0
while [ $# -gt 0 ]; do
  case $1 in
    --out) [ $# -ge 2 ] || refuse "--out needs a directory"; OUT=$2; shift 2 ;;
    --no-red) RED=0; shift ;;
    --no-page-checks) PAGE=0; shift ;;
    -h|--help) sed -n '2,/^set -uo pipefail$/p' "$0" | sed '$d; s/^# \{0,1\}//'; exit 0 ;;
    -*) refuse "unknown option '$1'" ;;
    d1) w_d1=1; names=1; shift ;;
    d3) w_d3=1; names=1; shift ;;
    b7) w_b7=1; names=1; shift ;;
    short) w_d1=1; w_d3=1; names=1; shift ;;
    all) w_d1=1; w_d3=1; w_b7=1; names=1; shift ;;
    *) refuse "unknown name '$1' (the names are d1, d3, b7, short, all)" ;;
  esac
done
[ $names = 1 ] || { usage >&2; exit 2; }
[[ $LIMIT =~ ^[1-9][0-9]*$ ]] || refuse "DEMOS_STEP_LIMIT must be a number of seconds (got '$LIMIT')"
DEMOS=; [ $w_d1 = 1 ] && DEMOS="$DEMOS d1"; [ $w_d3 = 1 ] && DEMOS="$DEMOS d3"; [ $w_b7 = 1 ] && DEMOS="$DEMOS b7"

# ---- refusals, before anything is made or run ----
for d in $DEMOS; do [ -f "$SRC/$W/$d/run-$d.sh" ] || refuse "$W/$d/run-$d.sh is missing under $SRC: this script must lie in the repository"; done
[ -n "$(find "$SRC/hw" -maxdepth 0 -perm -u+w 2> /dev/null)" ] || refuse "$SRC/hw is missing or read-only by mode: the scripts copy the sources with their modes and then write the design ID into the copy; a read-only mount (docker -v ...:ro) leaves the modes alone and is fine, a tree after chmod -R a-w is not"
command -v dune > /dev/null || refuse "dune (the OCaml build tool) is not on PATH: $IMG"
command -v "$PY" > /dev/null || refuse "$PY is not on PATH: $IMG"
if [ $w_b7 = 1 ]; then command -v iverilog > /dev/null || refuse "iverilog (the RTL simulator of b7's chip runs) is not on PATH: $IMG; 'short' needs no simulator"; fi
NOTE=
if command -v git > /dev/null; then
  err=$(LC_ALL=C git -C "$SRC" rev-parse --git-dir 2>&1 > /dev/null) || true
  case $err in *'dubious ownership'*)
    n=${GIT_CONFIG_COUNT:-0}; [[ $n =~ ^[0-9]+$ ]] || n=0
    export "GIT_CONFIG_KEY_$n=safe.directory" "GIT_CONFIG_VALUE_$n=$SRC" GIT_CONFIG_COUNT=$((n + 1))
    NOTE="run-demos: git refuses this repository because it belongs to another user than the one who runs this command (the files: user id $(stat -c %u "$SRC" 2> /dev/null || echo '?'), this command: $UID); it is accepted for this run: safe.directory=$SRC in the environment of this command and of what it starts, no git configuration is written" ;;
  esac
fi
if [ $PAGE = 1 ]; then
  nopage="--no-page-checks runs the demonstrations without them"
  top=$(git -C "$SRC" rev-parse --show-toplevel 2> /dev/null) && [ "$(cd "$top" 2> /dev/null && pwd -P)" = "$SRC" ] \
    || refuse "the page checks need a git checkout with its history, and $SRC is not one; $nopage"
  [ "$(git -C "$SRC" rev-parse --is-shallow-repository 2> /dev/null)" = false ] \
    || refuse "this is a shallow clone, and the page checks compare commits of the history (git fetch --unshallow gets it); $nopage"
fi
# phys PATH: PATH made absolute and physical as far as it exists
phys() {
  local p=$1 rest=
  case $p in /*) ;; *) p=$PWD/$p ;; esac
  while [ ! -d "$p" ]; do rest=/$(basename "$p")$rest; p=$(dirname "$p"); done
  printf '%s%s' "$(cd "$p" && pwd -P)" "$rest"
}
inside() { case "$1/" in "$SRC"/*) return 0 ;; esac; return 1; }
TMPR=${TMPDIR:-/tmp}
case "$TMPR/$OUT/" in */../*) refuse "a path with '..' is not taken for --out or TMPDIR" ;; esac
inside "$(phys "$TMPR")" && refuse "TMPDIR ($TMPR) is inside the repository: the scratch copies must lie outside it"
[ -d "$TMPR" ] || refuse "TMPDIR ($TMPR) is not a directory"
if [ -n "$OUT" ]; then
  OUT=$(phys "$OUT")
  inside "$OUT" && refuse "--out $OUT is inside the repository: nothing is written there"
  if [ -e "$OUT" ]; then { [ -d "$OUT" ] && [ -z "$(ls -A "$OUT")" ]; } || refuse "--out $OUT exists and is not empty (or is not a directory)"; fi
fi

# ---- run ----
ROOT=$(mktemp -d "$TMPR/demos.XXXXXX") || refuse "cannot make a scratch directory under $TMPR"
[ -n "$OUT" ] || OUT=$ROOT/out
mkdir -p "$OUT" || refuse "cannot make $OUT"
export PYTHONDONTWRITEBYTECODE=1
T_ALL=$(date +%s)
[ -z "$NOTE" ] || echo "$NOTE"
echo "run-demos:$DEMOS; repository $SRC ($(git -C "$SRC" rev-parse HEAD 2> /dev/null || echo 'not a git checkout')); outputs in $OUT; scratch $ROOT; step limit $LIMIT s"

# step DEMO STEP DIR CMD...: CMD in DIR, bounded; console in OUT/DEMO[-STEP].console.txt. Sets S_RC S_SEC S_LAST.
S_RC=0 S_SEC=0 S_LAST=
step() {
  local d=$1 s=$2 dir=$3 f t0; shift 3
  f=$OUT/$d-$s.console.txt; [ "$s" = run ] && f=$OUT/$d.console.txt
  mkdir -p "$ROOT/tmp-$d"
  echo "DEMO $d step $s started $(date -u +%H:%M:%SZ); console: $f"
  t0=$(date +%s)
  ( cd "$dir" && TMPDIR=$ROOT/tmp-$d timeout -k 10 "$LIMIT" "$@" ) > "$f" 2>&1; S_RC=$?
  S_SEC=$(( $(date +%s) - t0 ))
  S_LAST=$(tail -n 1 "$f" | cut -c1-400)
  if [ $S_RC -ge 124 ] && [ $S_SEC -ge "$LIMIT" ]; then S_RC=124; S_LAST="$S_LAST (stopped: over the limit of $LIMIT s)"; fi
}
said() { echo "DEMO $1 step $2 rc=$S_RC seconds=$S_SEC: $S_LAST${3:-}"; }

# the form of a pass: the last line of each script (and exit status 0)
PASS_d1='^D1 SUMMARY .*red=none .*freeze-test=ok; plant=none.*verdict=PASS$'
PASS_d3='^D3 SUMMARY claims=[0-9]+ ok=[0-9]+ wrong=0 verdict=PASS$'
PASS_b7='^B7 SUMMARY runs=6 pass=6 fail=0 checks_ok=[0-9]+ checks_wrong=0 seconds=[0-9]+ verdict=PASS$'
# the form of each red check of d1 (exit status 1): red for its own reason, as docs/plans/w11/ditto/d1/d1-incont.sh asks
RED_expect='red=expect-walk .*plant=expect.*verdict=RED$'
RED_cause='red=cause-14,cause-14-tape .*plant=cause.*verdict=RED$'
RED_tape='red=none .*freeze-test=RED; plant=tape.*verdict=RED$'

n_pass=0 n_fail=0
demo() {
  local d=$1 run=FAIL red=in-run page=skipped t0 v pat k p work rpat
  t0=$(date +%s)
  case $d in
    d1) step d1 run "$SRC" bash "$W/d1/run-d1.sh" --out "$OUT/d1" ;;
    d3) step d3 run "$SRC" bash "$W/d3/run-d3.sh" "$OUT/d3" ;;
    b7) step b7 run "$SRC" bash "$W/b7/run-b7.sh" "$OUT/b7" ;;
  esac
  said "$d" run
  pat=PASS_$d
  [ $S_RC = 0 ] && [[ $S_LAST =~ ${!pat} ]] && run=ok
  if [ "$d" = d1 ]; then
    if [ $RED = 0 ]; then red=skipped
    elif [ $run != ok ]; then red=not-run
    else
      k=0
      work=$(find "$ROOT/tmp-d1" -mindepth 1 -maxdepth 1 -type d -name 'd1-work.*')
      if [ -z "$work" ] || [ "$(wc -l <<< "$work")" != 1 ]; then
        echo "DEMO d1 step red rc=- seconds=0: the work copy that run-d1.sh makes (one directory d1-work.* under $ROOT/tmp-d1) was not found; the red checks were not made"
      else
        for p in expect cause tape; do
          step d1 "red-$p" "$work" bash "$W/d1/run-d1.sh" --in-place --plant "$p" --out "$OUT/d1-red-$p"
          rpat=RED_$p
          if [ $S_RC = 1 ] && [[ $S_LAST =~ ${!rpat} ]]; then k=$((k + 1)); said d1 "red-$p" " (red, as required)"
          else said d1 "red-$p" " (NOT RED as required: wanted exit status 1 and a last line with '${!rpat}')"; fi
        done
      fi
      red=$k/3
    fi
  fi
  if [ $PAGE = 1 ]; then
    case $d in
      d1) step d1 page "$SRC" "$PY" -I -B "$W/d1/pagecheck.py" --page docs/public/demo-time-travel.md --raw "$W/d1/raw/d1-j4/out/d1/d1-fresh.txt" ;;
      d3) step d3 page "$SRC" "$PY" -I -B "$W/d3/pagecheck.py" "$W/d3/raw/w11d3-g1-20261222130002" docs/public/demo-decode-many.md --b4 "$W/b4/page" ;;
      b7) step b7 page "$SRC" "$PY" -I -B "$W/b7/pagecheck.py" "$W/b7/raw/w11b7s2-a3-20261222172435" docs/public/demo-shadow-defect.md --first "$W/b7/raw/w11b7s2-a1-20261222170351" ;;
    esac
    said "$d" page
    [ $S_RC = 0 ] && page=ok || page=FAIL
  fi
  v=FAIL
  [ $run = ok ] && { [ $page = ok ] || [ $page = skipped ]; } && { [ $red = in-run ] || [ $red = skipped ] || [ $red = 3/3 ]; } && v=PASS
  [ $v = PASS ] && n_pass=$((n_pass + 1)) || n_fail=$((n_fail + 1))
  LINES="$LINES"$'\n'"DEMO $d run=$run red=$red page=$page seconds=$(( $(date +%s) - t0 )) verdict=$v"
}
LINES=
for d in $DEMOS; do demo "$d"; done
# the page of this command, against the recorded job it names: a step, not a demonstration
RUNPAGE='^RUNPAGE checks=([0-9]+) ok=([0-9]+) wrong=0 words=[0-9]+ verdict=PASS$'
runpage=not-made
if [ $PAGE = 1 ] && [ "$w_d1$w_d3$w_b7" = 111 ]; then
  step run page "$SRC" "$PY" -I -B "$W/run/pagecheck.py" "$W/b9/raw/w11b9-rec5-20261223070510" docs/public/demo-run.md
  if [ $S_RC = 0 ] && [[ $S_LAST =~ $RUNPAGE ]] && [ "${BASH_REMATCH[1]}" = "${BASH_REMATCH[2]}" ]; then runpage=ok; said run page
  else runpage=FAIL; said run page " (NOT a pass: wanted exit status 0 and a last line 'RUNPAGE checks=N ok=N wrong=0 words=W verdict=PASS')"; fi
fi
echo "run-demos: outputs in $OUT; scratch copies and builds in $ROOT (not removed)"
echo "${LINES#$'\n'}"
V=FAIL; [ $n_fail = 0 ] && [ $n_pass -ge 1 ] && [ $runpage != FAIL ] && V=PASS
r=run; [ $RED = 0 ] && r=skipped
p=run; [ $PAGE = 0 ] && p=skipped; [ $runpage = FAIL ] && p=run-page-FAIL
echo "DEMOS SUMMARY demos=$((n_pass + n_fail)) pass=$n_pass fail=$n_fail red_checks=$r page_checks=$p seconds=$(( $(date +%s) - T_ALL )) verdict=$V"
[ $V = PASS ]

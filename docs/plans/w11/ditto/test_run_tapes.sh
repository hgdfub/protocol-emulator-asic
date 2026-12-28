#!/bin/bash
# Test of W11-DITTO "after B9", ruling Q1 (2026-12-23): run-d1.sh and run-d3.sh stop, red, before anything runs,
# when a tape they replay is not the recorded one (its git blob id is not the one the repository's commit holds),
# unless the reader asks for it by --other-tape; then the last line says in words that the tape is not the
# recorded one and that the page's numbers do not apply, and is not the form run-demos.sh holds a pass to.
#   bash docs/plans/w11/ditto/test_run_tapes.sh        (from the repository root; no Python, no image, seconds)
# Last line 'TAPESTEST SUMMARY tests=N pass=P fail=F'; exit 0 iff F = 0.
# The two scripts themselves are run, in a made-up tree that holds the real tapes and the real registry; the tools
# they start (dune, the built executables, python3, timeout) are stood in for by shell functions and small scripts
# of this test, which print the lines the scripts read. The planted faults are the two of the reader's record-run.sh
# (line 200 of T0, 180D to 180C; line 250 of TB, 1810 to 1811). Not shown here: the scripts in the image (the
# reader's run of record does that).
set -u
W=docs/plans/w11/ditto
[ -f "$W/d1/run-d1.sh" ] && [ -f "$W/d3/run-d3.sh" ] || { echo "test_run_tapes: run me from the root of the repository" >&2; exit 2; }
SRC=$PWD
T=$(mktemp -d "${TMPDIR:-/tmp}/tapestest-XXXXXX") || exit 2
trap 'rm -rf "$T"' EXIT
pass=0; fail=0
t() { local name=$1; shift; if "$@"; then pass=$((pass + 1)); echo "ok   $name"; else fail=$((fail + 1)); echo "FAIL $name"; fi; }
has_line() { grep -Eq -- "$2" "$1"; }
no_line() { ! grep -Eq -- "$2" "$1"; }
last_is() { tail -n 1 "$1" | grep -Eq -- "$2"; }
last_not() { ! tail -n 1 "$1" | grep -Eq -- "$2"; }
rc_is() { [ "$(cat "$1")" = "$2" ]; }
eval "$(grep -E '^PASS_d[13]=' "$SRC/$W/run-demos.sh")"       # the forms of a pass that the one-command wrapper holds the last lines to
[ -n "${PASS_d1:-}" ] && [ -n "${PASS_d3:-}" ] || { echo "test_run_tapes: PASS_d1, PASS_d3 not found in run-demos.sh" >&2; exit 2; }

ROW=W-04.r19.9O2.3M.p25
TA=docs/plans/w7-a5/r3/set/$ROW/tape.words
T0=docs/plans/w7-a3/set/$ROW/tape.words
TB=docs/plans/w9/q28r/r3set/$ROW/tape.words
TX=docs/plans/w7-a3/set4/W-01.r19.9O2.3M.p25/tape.words
REG=docs/plans/w7-a3/registry.txt

# ---- the stand-ins: exported shell functions, seen by the scripts under test and by what they start ----------
python3() {
  case "$*" in
    *set_design_id.py*) echo "DESIGN-ID $(grep -v '^#' docs/plans/w7-a3/registry.txt | awk 'NF {print $1; exit}') written (stand-in)"; echo design-id >> "$MARK" ;;
    *check_d1.py*) if [ -z "${FAKE_RED:-}" ]; then echo "D1CHECK SUMMARY expect=882/882 cause=ok replay=ok red=none verdict=PASS"
                   else echo "D1CHECK SUMMARY expect=828/882 cause=ok replay=RED red=replay verdict=RED"; return 1; fi ;;
    *"d3table.py flipcp"*) : ;;
    *d3table.py*) local a="$*"; local o=${a##* }                   # the last argument: the output directory
                  if [ -z "${FAKE_RED:-}" ]; then echo "D3 SUMMARY claims=32 ok=32 wrong=0 verdict=PASS" > "$o/claims.txt"
                  else echo "D3 SUMMARY claims=32 ok=27 wrong=5 verdict=FAIL" > "$o/claims.txt"; return 1; fi ;;
    *) : ;;
  esac
}
dune() {
  echo dune >> "$MARK"
  local x
  for x in tools/ditto/dq/dq_cli.exe tools/asm/pasm.exe tools/ditto/ft/ft_cli.exe tools/ditto/dx/ditto_dx_cli.exe; do
    mkdir -p "_build/default/$(dirname "$x")"
    printf '#!/bin/bash\n[ "${1:-}" = id ] && echo "ditto_dx stand-in stub=false"\nexit 0\n' > "_build/default/$x"
    chmod +x "_build/default/$x"
  done
}
timeout() { shift; "$@"; }
export -f python3 dune timeout

# ---- a made-up tree: the paths the two scripts copy, the real tapes and registry, the scripts themselves -------
tree() {   # tree DIR
  local F=$1 p
  for p in model/src tools/modelrun tools/ditto tools/asm tools/design-id hw fw/uart test/rec "$W/d1" "$W/d3"; do mkdir -p "$F/$p"; done
  for p in dune-project model/dune-project test/rec/tapedec.py "$W/d1/check_d1.py" "$W/d1/EXPECT.txt" "$W/d3/d3table.py"; do : > "$F/$p"; done
  for p in "$TA" "$T0" "$TB" "$TX" "$REG"; do mkdir -p "$F/$(dirname "$p")" && cp "$SRC/$p" "$F/$p"; done
  cp "$SRC/$W/d1/run-d1.sh" "$F/$W/d1/run-d1.sh"
  cp "$SRC/$W/d3/run-d3.sh" "$F/$W/d3/run-d3.sh"
  printf '#!/bin/bash\n# stand-in for ft-step.sh (test_run_tapes.sh)\nexit 0\n' > "$F/$W/d1/ft-step.sh"
}
fault_t0() { sed -i '200s/^180D$/180C/' "$1/$T0"; ! cmp -s "$1/$T0" "$SRC/$T0"; }       # record-run.sh's fault for d1
fault_tb() { sed -i '250s/^1810$/1811/' "$1/$TB"; ! cmp -s "$1/$TB" "$SRC/$TB"; }       # record-run.sh's fault for d3
run() {   # run NAME TREE SCRIPT args... : console into $T/NAME.txt, exit status into $T/NAME.rc, what ran into $T/NAME.mark;
          # the script's scratch directory (its work copy) is $T/tmp-NAME
  local n=$1 F=$2 s=$3; shift 3
  : > "$T/$n.mark"; mkdir -p "$T/tmp-$n"
  ( cd "$F" && MARK=$T/$n.mark TMPDIR=$T/tmp-$n bash "$W/$s" "$@" ) > "$T/$n.txt" 2>&1; echo $? > "$T/$n.rc"
}
nothing_made() { [ -z "$(ls -A "$T/tmp-$1")" ] && [ ! -s "$T/$1.mark" ]; }
mkdir -p "$T/tmp"
STOP1='^D1 STOP: tape T0 \(docs/plans/w7-a3/set/W-04\.r19\.9O2\.3M\.p25/tape\.words\) is not the recorded one'
STOP3='^D3 STOP: tape TB \(docs/plans/w9/q28r/r3set/W-04\.r19\.9O2\.3M\.p25/tape\.words\) is not the recorded one'
SAID='not the recorded.*--other-tape.*the numbers of the page do not apply to this run$'

# ---- the constants of the scripts are the blob ids the repository's commit holds ---------------------------------
for x in "d1/run-d1.sh TA $TA" "d1/run-d1.sh T0 $T0" "d3/run-d3.sh TA $TA" "d3/run-d3.sh TB $TB" "d3/run-d3.sh TX $TX"; do
  set -- $x
  held=$(git rev-parse "HEAD:$3" 2> /dev/null)
  t "$1: the recorded blob id of $2 is the one HEAD holds for the tape" grep -Eq "^REC_$2=$held( |\$)" "$SRC/$W/$1"
done

# ---- d1 ---------------------------------------------------------------------------------------------------------
tree "$T/a"
run d1-plain "$T/a" d1/run-d1.sh --out "$T/o-d1-plain"
t "d1, the recorded tapes: exit 0"                            rc_is "$T/d1-plain.rc" 0
t "d1, the recorded tapes: the last line is a pass for the wrapper" last_is "$T/d1-plain.txt" "$PASS_d1"
t "d1, the recorded tapes: the run says its tapes are the recorded ones" has_line "$T/d1-plain.txt" '^D1 recorded tapes: TA, T0 are the recorded ones \(git blob ids'
tree "$T/b"; fault_t0 "$T/b" || { echo "test_run_tapes: the fault for d1 was not planted" >&2; exit 2; }
run d1-fault "$T/b" d1/run-d1.sh --out "$T/o-d1-fault"
t "d1, T0 changed: exit 1"                                    rc_is "$T/d1-fault.rc" 1
t "d1, T0 changed: the last line is the stop and names the tape" last_is "$T/d1-fault.txt" "$STOP1"
t "d1, T0 changed: the stop names the option"                 last_is "$T/d1-fault.txt" '--other-tape'
t "d1, T0 changed: nothing ran (no work copy, no design ID, no build)" nothing_made d1-fault
t "d1, T0 changed: no summary line"                           no_line "$T/d1-fault.txt" '^D1 SUMMARY'
run d1-asked "$T/b" d1/run-d1.sh --other-tape --out "$T/o-d1-asked"
t "d1, T0 changed, --other-tape: exit 0"                      rc_is "$T/d1-asked.rc" 0
t "d1, T0 changed, --other-tape: the run says which tape"     has_line "$T/d1-asked.txt" '^D1 TAPE other: T0 .*not the recorded'
t "d1, T0 changed, --other-tape: the last line says it in words" last_is "$T/d1-asked.txt" "^D1 SUMMARY .*verdict=PASS; not the recorded tape: T0 \\(asked for by --other-tape\\): the numbers of the page do not apply to this run$"
t "d1, T0 changed, --other-tape: not the form of a pass"      last_not "$T/d1-asked.txt" "$PASS_d1"
run d1-asked2 "$T/b" d1/run-d1.sh --out "$T/o-d1-asked2" --other-tape
t "d1, the option after --out: said in words"                 last_is "$T/d1-asked2.txt" "verdict=PASS; .*$SAID"
( cd "$T/b" && FAKE_RED=1 MARK=$T/x.mark TMPDIR=$T/tmp bash "$W/d1/run-d1.sh" --other-tape --out "$T/o-d1-red" ) > "$T/d1-red.txt" 2>&1; echo $? > "$T/d1-red.rc"
t "d1, T0 changed, --other-tape, a check red: exit 1"         rc_is "$T/d1-red.rc" 1
t "d1, T0 changed, --other-tape, a check red: verdict RED and the words" last_is "$T/d1-red.txt" "^D1 SUMMARY .*verdict=RED; .*$SAID"
run d1-askedrec "$T/a" d1/run-d1.sh --other-tape --out "$T/o-d1-askedrec"
t "d1, --other-tape with the recorded tapes: a plain pass"    last_is "$T/d1-askedrec.txt" "$PASS_d1"
tree "$T/c"; printf '0000\n' >> "$T/c/$TA"
run d1-ta "$T/c" d1/run-d1.sh --out "$T/o-d1-ta"
t "d1, a word appended to TA: exit 1, the stop names TA"      last_is "$T/d1-ta.txt" '^D1 STOP: tape TA \('
fault_t0 "$T/c"
run d1-both "$T/c" d1/run-d1.sh --out "$T/o-d1-both"
t "d1, both changed: the stop names both"                     last_is "$T/d1-both.txt" '^D1 STOP: tapes? TA .*T0 '
tree "$T/d"; : > "$T/d/$T0"
run d1-empty "$T/d" d1/run-d1.sh --out "$T/o-d1-empty"
t "d1, T0 emptied: exit 1 and the stop"                       last_is "$T/d1-empty.txt" "$STOP1"
# the prepared copy of a run (--in-place, as the wrapper's red checks use it): the tapes of the copy are checked too
work=$(find "$T/tmp-d1-plain" -mindepth 1 -maxdepth 1 -type d -name 'd1-work.*' | head -n 1)
if [ -n "$work" ]; then
  ( cd "$work" && MARK=$T/x.mark TMPDIR=$T/tmp bash "$W/d1/run-d1.sh" --in-place --out "$T/o-d1-inplace" ) > "$T/d1-inplace.txt" 2>&1; echo $? > "$T/d1-inplace.rc"
  sed -i '200s/^180D$/180C/' "$work/$T0"
  ( cd "$work" && MARK=$T/x.mark TMPDIR=$T/tmp bash "$W/d1/run-d1.sh" --in-place --out "$T/o-d1-inplace2" ) > "$T/d1-inplace2.txt" 2>&1; echo $? > "$T/d1-inplace2.rc"
else echo "no work copy" > "$T/d1-inplace.txt"; echo x > "$T/d1-inplace.rc"; cp "$T/d1-inplace.txt" "$T/d1-inplace2.txt"; echo x > "$T/d1-inplace2.rc"; fi
t "d1 --in-place, the recorded tapes: a pass"                 last_is "$T/d1-inplace.txt" "$PASS_d1"
t "d1 --in-place, T0 of the copy changed: exit 1"             rc_is "$T/d1-inplace2.rc" 1
t "d1 --in-place, T0 of the copy changed: the stop"           last_is "$T/d1-inplace2.txt" "$STOP1"

# ---- d3 ---------------------------------------------------------------------------------------------------------
run d3-plain "$T/a" d3/run-d3.sh "$T/o-d3-plain"
t "d3, the recorded tapes: exit 0"                            rc_is "$T/d3-plain.rc" 0
t "d3, the recorded tapes: the last line is a pass for the wrapper" last_is "$T/d3-plain.txt" "$PASS_d3"
t "d3, the recorded tapes: the run says its tapes are the recorded ones" has_line "$T/d3-plain.txt" '^D3 recorded tapes: TA, TB, TX are the recorded ones \(git blob ids'
tree "$T/e"; fault_tb "$T/e" || { echo "test_run_tapes: the fault for d3 was not planted" >&2; exit 2; }
run d3-fault "$T/e" d3/run-d3.sh "$T/o-d3-fault"
t "d3, TB changed: exit 1"                                    rc_is "$T/d3-fault.rc" 1
t "d3, TB changed: the last line is the stop and names the tape" last_is "$T/d3-fault.txt" "$STOP3"
t "d3, TB changed: the stop names the option"                 last_is "$T/d3-fault.txt" '--other-tape'
t "d3, TB changed: nothing ran (no work copy, no design ID, no build)" nothing_made d3-fault
t "d3, TB changed: no summary line"                           no_line "$T/d3-fault.txt" '^D3 SUMMARY'
run d3-asked "$T/e" d3/run-d3.sh --other-tape "$T/o-d3-asked"
t "d3, TB changed, --other-tape: exit 0"                      rc_is "$T/d3-asked.rc" 0
t "d3, TB changed, --other-tape: the run says which tape"     has_line "$T/d3-asked.txt" '^D3 TAPE other: TB .*not the recorded'
t "d3, TB changed, --other-tape: the last line says it in words" last_is "$T/d3-asked.txt" "^D3 SUMMARY claims=32 ok=32 wrong=0 verdict=PASS; not the recorded tape: TB \\(asked for by --other-tape\\): the numbers of the page do not apply to this run$"
t "d3, TB changed, --other-tape: not the form of a pass"      last_not "$T/d3-asked.txt" "$PASS_d3"
t "d3, --other-tape OUTDIR: outputs in OUTDIR"                test -s "$T/o-d3-asked/claims.txt"
run d3-asked2 "$T/e" d3/run-d3.sh "$T/o-d3-asked2" --other-tape
t "d3, OUTDIR --other-tape: said in words"                    last_is "$T/d3-asked2.txt" "verdict=PASS; .*$SAID"
( cd "$T/e" && FAKE_RED=1 MARK=$T/x.mark TMPDIR=$T/tmp bash "$W/d3/run-d3.sh" --other-tape "$T/o-d3-red" ) > "$T/d3-red.txt" 2>&1; echo $? > "$T/d3-red.rc"
t "d3, TB changed, --other-tape, claims wrong: exit 1"        rc_is "$T/d3-red.rc" 1
t "d3, TB changed, --other-tape, claims wrong: verdict FAIL and the words" last_is "$T/d3-red.txt" "^D3 SUMMARY claims=32 ok=27 wrong=5 verdict=FAIL; .*$SAID"
run d3-askedrec "$T/a" d3/run-d3.sh --other-tape "$T/o-d3-askedrec"
t "d3, --other-tape with the recorded tapes: a plain pass"    last_is "$T/d3-askedrec.txt" "$PASS_d3"
tree "$T/f"; printf '0000\n' >> "$T/f/$TX"
run d3-tx "$T/f" d3/run-d3.sh "$T/o-d3-tx"
t "d3, a word appended to TX: exit 1, the stop names TX"      last_is "$T/d3-tx.txt" '^D3 STOP: tape TX \('
printf '0000\n' >> "$T/f/$TA"
run d3-two "$T/f" d3/run-d3.sh "$T/o-d3-two"
t "d3, TA and TX changed: the stop names both"                last_is "$T/d3-two.txt" '^D3 STOP: tapes? TA .*TX '
run d3-unknown "$T/a" d3/run-d3.sh --no-such-option "$T/o-d3-unknown"
t "d3, an option it does not know: exit 2"                    rc_is "$T/d3-unknown.rc" 2
t "d3, an option it does not know: nothing ran"               nothing_made d3-unknown
run d3-twoout "$T/a" d3/run-d3.sh "$T/o-d3-x" "$T/o-d3-y"
t "d3, two output directories: exit 2"                        rc_is "$T/d3-twoout.rc" 2
# the prepared copy of a run (--built, as the build-machine job uses it): the tapes of the copy are checked too
copy=$(find "$T/tmp-d3-plain" -mindepth 2 -maxdepth 2 -type d -path '*/d3-*/src' | head -n 1)
if [ -n "$copy" ]; then
  ( cd "$copy" && MARK=$T/x.mark TMPDIR=$T/tmp bash "$W/d3/run-d3.sh" --built "$T/o-d3-built" ) > "$T/d3-built.txt" 2>&1; echo $? > "$T/d3-built.rc"
  sed -i '250s/^1810$/1811/' "$copy/$TB"
  ( cd "$copy" && MARK=$T/x.mark TMPDIR=$T/tmp bash "$W/d3/run-d3.sh" --built "$T/o-d3-built2" ) > "$T/d3-built2.txt" 2>&1; echo $? > "$T/d3-built2.rc"
else echo "no copy" > "$T/d3-built.txt"; echo x > "$T/d3-built.rc"; cp "$T/d3-built.txt" "$T/d3-built2.txt"; echo x > "$T/d3-built2.rc"; fi
t "d3 --built, the recorded tapes: a pass"                    last_is "$T/d3-built.txt" "$PASS_d3"
t "d3 --built, TB of the copy changed: exit 1"                rc_is "$T/d3-built2.rc" 1
t "d3 --built, TB of the copy changed: the stop"              last_is "$T/d3-built2.txt" "$STOP3"

echo "TAPESTEST SUMMARY tests=$((pass + fail)) pass=$pass fail=$fail"
[ "$fail" = 0 ]

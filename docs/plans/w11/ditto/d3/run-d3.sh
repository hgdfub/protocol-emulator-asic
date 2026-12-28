#!/bin/bash
# Demonstration D3, "record once, decode many" (W11-DITTO B3). Run inside the HDL image (built from env/hdl), from the
# root of a checkout of this repository:
#     bash docs/plans/w11/ditto/d3/run-d3.sh [--other-tape] [OUTDIR]
# It copies the sources it needs to a scratch directory, writes the design ID into that copy's hw/ (the repository
# keeps its placeholder), builds the what-if replay tools/ditto/dx there, runs the steps below on archival recordings
# of the frozen RTL and judges the outputs with d3table.py. Nothing is written into the checkout; the outputs go to
# OUTDIR (default: a new directory under the scratch directory, named at the end).
#     bash docs/plans/w11/ditto/d3/run-d3.sh --built OUTDIR
# skips the copy and the build: the current directory is already such a copy with the tools built (the build-machine
# job docs/plans/w11/ditto/d3/d3-incont.sh uses this).
#
# The recordings (TA, TB: the two R3 recordings of G-C row W-04.r19.9O2.3M.p25, UART receive, 9 data bits, odd
# parity, 2 stop bits, 3 Mbaud, 40 MHz; TX: the transmit row W-01.r19.9O2.3M.p25) and what each step shows:
#   p1   TA replayed as recorded: the 18 words the chip delivered, the two parity-error flags included; the tape
#        written from the replay is TA itself
#   p2   TA's inputs with one host operation changed (the receiver's sample point, cycle 8737: 0x035A -> 0x0404):
#        the words and the tape the chip produced in a later run with that setting (TB), byte for byte
#   p1f  as p1, the host's pops by an infinitely fast host: the same words
#   a    TA's inputs with the host operations of TX, a program that drives a pad: the divergence horizon
#   r1   red check: TA with one input edge moved by one cycle no longer gives the chip's words
#   r2   red check: the same tape with p2's operation no longer predicts TB
#   r3   red check: TA with one checkpoint bit flipped is refused
# Last line: 'D3 SUMMARY claims=N ok=K wrong=M verdict=PASS|FAIL'; exit 0 iff PASS.
# The three tapes must be the recorded ones (ruling Q1 after B9, 2026-12-23): before anything is copied, built or
# run, the git blob id of each (what 'git hash-object FILE' prints; computed here without git, so a source archive
# does as well) is compared with the one the repository's commits hold, REC_TA, REC_TB and REC_TX below. Another
# tape: the last line is 'D3 STOP: tape ... is not the recorded one ...', exit 1, and nothing ran.
#     --other-tape   replay the tapes that are there all the same. The run says which tape is not the recorded one
#                    ('D3 TAPE other: ...') and its last line ends '; not the recorded tape: NAME (asked for by
#                    --other-tape): the numbers of the page do not apply to this run': not the line of a pass.
# An option it does not know, or a second OUTDIR: exit 2 and nothing ran.
set -uo pipefail
BUILT=0 OTHER=0 OUT=
while [ $# -gt 0 ]; do
  case $1 in
    --built) BUILT=1; shift ;;
    --other-tape) OTHER=1; shift ;;
    -*) echo "run-d3: unknown option $1; usage: bash docs/plans/w11/ditto/d3/run-d3.sh [--other-tape] [--built] [OUTDIR]" >&2; exit 2 ;;
    *) [ -z "$OUT" ] || { echo "run-d3: two output directories ($OUT, $1); usage: bash docs/plans/w11/ditto/d3/run-d3.sh [--other-tape] [--built] [OUTDIR]" >&2; exit 2; }
       OUT=$1; shift ;;
  esac
done
export PYTHONDONTWRITEBYTECODE=1 DUNE_CACHE=disabled
ROW=W-04.r19.9O2.3M.p25
TA=docs/plans/w7-a5/r3/set/$ROW
TB=docs/plans/w9/q28r/r3set/$ROW
TX=docs/plans/w7-a3/set4/W-01.r19.9O2.3M.p25
REG=docs/plans/w7-a3/registry.txt
DX=tools/ditto/dx
D3=docs/plans/w11/ditto/d3
X=_build/default/tools/ditto/dx/ditto_dx_cli.exe
t_start=$(date +%s)
REC_TA=dfeaf89dad2a7687fe00b11fbd19a89358341135      # git blob id of the recorded TA (test_run_tapes.sh: what HEAD holds)
REC_TB=7adf61a15a58865ab376704eaec7f0788cb70207      # git blob id of the recorded TB
REC_TX=116a3d6bbcbf967b21b2011302b071381d52c518      # git blob id of the recorded TX
NOTREC=                                                # the tapes that are not the recorded ones, when --other-tape allows them
blob() { { printf 'blob %d\0' "$(wc -c < "$1")"; cat "$1"; } | sha1sum | cut -c1-40; }
tapes() {   # stop, unless the tapes under the current directory are the recorded ones or the reader asked for another
  local n f want got names= ids= k=0
  for n in TA TB TX; do
    f=${!n}/tape.words; want=REC_$n; want=${!want}
    got=$( [ -f "$f" ] && blob "$f" ) || got=unreadable
    [ "$got" = "$want" ] && continue
    k=$((k + 1)); NOTREC="$NOTREC${NOTREC:+, }$n"; names="$names${names:+, }$n ($f)"; ids="$ids${ids:+; }$n: git blob id $got, recorded $want"
  done
  if [ $k = 0 ]; then echo "D3 recorded tapes: TA, TB, TX are the recorded ones (git blob ids ${REC_TA:0:12}, ${REC_TB:0:12}, ${REC_TX:0:12})"; return 0; fi
  if [ $OTHER = 1 ]; then
    echo "D3 TAPE other: $names: not the recorded tape ($ids); asked for by --other-tape: the numbers of the page do not apply to this run"
    return 0
  fi
  if [ $k = 1 ]; then echo "D3 STOP: tape $names is not the recorded one ($ids); nothing was run. The numbers of the page belong to the recorded tapes; to replay this one all the same, give --other-tape"
  else echo "D3 STOP: tapes $names are not the recorded ones ($ids); nothing was run. The numbers of the page belong to the recorded tapes; to replay these all the same, give --other-tape"; fi
  exit 1
}

if [ $BUILT = 0 ]; then
  [ -f "$D3/run-d3.sh" ] && [ -d hw ] || { echo "run-d3: run me from the root of the repository" >&2; exit 2; }
  tapes
  WORK=$(mktemp -d "${TMPDIR:-/tmp}/d3-XXXXXX") || exit 2
  for p in dune-project model/dune-project model/src tools/modelrun tools/ditto tools/design-id hw test/rec "$REG" \
           "$D3/run-d3.sh" "$D3/d3table.py" "$TA" "$TB" "$TX"; do
    mkdir -p "$WORK/src/$(dirname "$p")" && cp -R "$p" "$WORK/src/$p" || { echo "run-d3: cannot copy $p" >&2; exit 2; }
  done
  rm -rf "$WORK/src/_build"
  [ -n "$OUT" ] || OUT=$WORK/out
  mkdir -p "$OUT" && OUT=$(cd "$OUT" && pwd) || exit 2
  cd "$WORK/src" || exit 2
  want=$(grep -v '^#' "$REG" | awk 'NF {print $1; exit}')
  idl=$(python3 tools/design-id/set_design_id.py hw 2>&1) || { echo "run-d3: set_design_id.py failed: $idl" >&2; exit 2; }
  case "$idl" in "DESIGN-ID $want "*) echo "run-d3: $idl (the registry's ID)";; *) echo "run-d3: design ID is not the registry's $want: $idl" >&2; exit 2;; esac
  t0=$(date +%s)
  dune build --root . "./$X" > "$OUT/dune.log" 2>&1 || { echo "run-d3: the build failed:" >&2; tail -n 30 "$OUT/dune.log" >&2; exit 2; }
  echo "run-d3: built $X in $(( $(date +%s) - t0 )) s in $WORK/src"
else
  [ -n "$OUT" ] || { echo "run-d3: --built needs OUTDIR" >&2; exit 2; }
  tapes
  mkdir -p "$OUT" || exit 2
fi
[ -x "$X" ] || { echo "run-d3: $X is not built" >&2; exit 2; }
s=$("$X" id 2>&1)
case "$s" in *" stub=false") echo "run-d3: $s";; *) echo "run-d3: the tool is not usable: $s" >&2; exit 2;; esac
TR=${D3_TRACE_DIR:-$OUT/traces}        # the per-cycle traces (1.4 MB each) are kept apart from the small outputs
mkdir -p "$TR"
rm -f "$OUT/rc.txt"

# step NAME CMD...: run CMD, keep its output in OUT/NAME.log and its exit status in OUT/rc.txt
step() {
  local n=$1 t0 r; shift
  t0=$(date +%s)
  timeout 900 "$@" > "$OUT/$n.log" 2>&1; r=$?
  echo "$n $r" >> "$OUT/rc.txt"
  echo "run-d3: $n rc=$r ($(( $(date +%s) - t0 )) s): $(tail -n 1 "$OUT/$n.log" | cut -c1-260)"
}
W() { local n=$1 tape=$2; shift 2; step "$n" "$X" whatif "$tape" --registry "$REG" --trace "$TR/$n.trace" --pops-out "$OUT/$n.pops" "$@"; }
P() { local n=$1 like=$2 expect=$3; step "$n-tape" python3 "$DX/predict_tape.py" "$TR/$n.trace" --like "$like" --out "$OUT/$n.words" --expect "$expect"; }

W p1 "$TA/tape.words"
P p1 "$TA/tape.words" "$TA/tape.words"
W p2 "$TA/tape.words" --set-op 8737:0x0404
P p2 "$TA/tape.words" "$TB/tape.words"
W p1f "$TA/tape.words" --pops fast
W a "$TA/tape.words" --ops-from "$TX/tape.words"
step r-move python3 "$DX/movepin.py" "$TA/tape.words" "$OUT/ta-moved.words" --cycle 13497 --by -1
W r1 "$OUT/ta-moved.words"
W r2 "$OUT/ta-moved.words" --set-op 8737:0x0404
P r2 "$OUT/ta-moved.words" "$TB/tape.words"
step r-flip python3 "$D3/d3table.py" flipcp "$TA/tape.words" "$OUT/ta-cpflip.words"
W r3 "$OUT/ta-cpflip.words"

echo
python3 "$D3/d3table.py" "$OUT"; r=$?
echo "run-d3: outputs in $OUT; $(( $(date +%s) - t_start )) s in all"
last=$(tail -n 1 "$OUT/claims.txt" 2>/dev/null)
if [ -n "$NOTREC" ]; then echo "${last:-D3 SUMMARY (no claims file was written)}; not the recorded tape: $NOTREC (asked for by --other-tape): the numbers of the page do not apply to this run"
elif [ -n "$last" ]; then echo "$last"; fi
exit $r

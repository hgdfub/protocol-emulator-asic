#!/usr/bin/env bash
# The "time travel" demonstration (W11-DITTO-D1): one archival tape of a UART receive test at 3 Mbaud, replayed on the
# chip's own Hardcaml source; from a word the chip flagged with a parity error on a clean bus back, cycle by cycle,
# to the cause inside the chip. Page: docs/public/demo-time-travel.md.
#
# Run it in the HDL image (env/hdl) from the root of the repository:
#   bash docs/plans/w11/ditto/d1/run-d1.sh [--out DIR] [--plant expect|cause|tape] [--in-place] [--dq EXE] [--other-tape]
# It copies the sources it needs into a new work directory, writes the design ID into that copy (tape.md 7), builds
# the query tool there and runs it; it never writes into the repository. Results go to DIR (default: a new directory
# under ${TMPDIR:-/tmp}) and to stdout.
#   --in-place   the current directory is already such a prepared copy (design ID written): build and run here
#   --dq EXE     use this query executable instead of the one built (the red run with a wrong tool)
#   --plant X    run with one claim made false; the summary must then be RED:
#                expect  one value of the committed expectation changed (the engine's sample cycle of word 14)
#                cause   the "cause" check moves another pin record than the one the walk-back names
#                tape    freeze-test is given a copy of the tape with one checkpoint bit changed
# Tapes (docs/plans/.../W-04.r19.9O2.3M.p25/tape.words): TA = the recording of 2026-12-15 whose synchronizers were
# given a random extra cycle (the R3 hook of the test bench), T0 = the same test recorded with the synchronizers as
# specified. Last line: "D1 SUMMARY ... verdict=PASS|RED"; exit 0 iff PASS.
# The two tapes must be the recorded ones (ruling Q1 after B9, 2026-12-23): before anything is copied, built or run,
# the git blob id of each (what 'git hash-object FILE' prints; computed here without git, so a source archive does
# as well) is compared with the one the repository's commits hold, REC_TA and REC_T0 below. Another tape: the last
# line is "D1 STOP: tape ... is not the recorded one ...", exit 1, and nothing ran.
#   --other-tape replay the tapes that are there all the same. The run says which tape is not the recorded one
#                ("D1 TAPE other: ...") and its last line ends "; not the recorded tape: NAME (asked for by
#                --other-tape): the numbers of the page do not apply to this run": not the line of a pass of the page.
set -euo pipefail
OUT= PLANT= INPLACE=0 DQ= OTHER=0
while [ $# -gt 0 ]; do
  case $1 in
    --out) OUT=$2; shift 2 ;;
    --plant) PLANT=$2; shift 2 ;;
    --in-place) INPLACE=1; shift ;;
    --dq) DQ=$2; shift 2 ;;
    --other-tape) OTHER=1; shift ;;
    *) echo "run-d1.sh: unknown argument $1" >&2; exit 2 ;;
  esac
done
case "$PLANT" in ''|expect|cause|tape) ;; *) echo "run-d1.sh: --plant expect|cause|tape" >&2; exit 2 ;; esac
case "$OUT" in ''|/*) ;; *) OUT=$PWD/$OUT ;; esac      # a relative --out is the caller's, not the work copy's
export DUNE_CACHE=disabled
ROW=W-04.r19.9O2.3M.p25
REG=docs/plans/w7-a3/registry.txt
TA=docs/plans/w7-a5/r3/set/$ROW/tape.words
T0=docs/plans/w7-a3/set/$ROW/tape.words
D1=docs/plans/w11/ditto/d1
T_START=$(date +%s)
REC_TA=dfeaf89dad2a7687fe00b11fbd19a89358341135      # git blob id of the recorded TA (test_run_tapes.sh: what HEAD holds)
REC_T0=e8a94b63b0a5ab20326df1e4f1f624a9782b6b48      # git blob id of the recorded T0
NOTREC=                                                # the tapes that are not the recorded ones, when --other-tape allows them
blob() { { printf 'blob %d\0' "$(wc -c < "$1")"; cat "$1"; } | sha1sum | cut -c1-40; }
tapes() {   # tapes ROOT: stop, unless the tapes under ROOT are the recorded ones or the reader asked for another
  local n f want got names= ids= k=0
  for n in TA T0; do
    f=$1/${!n}; want=REC_$n; want=${!want}
    got=$( [ -f "$f" ] && blob "$f" ) || got=unreadable
    [ "$got" = "$want" ] && continue
    k=$((k + 1)); NOTREC="$NOTREC${NOTREC:+, }$n"; names="$names${names:+, }$n (${!n})"; ids="$ids${ids:+; }$n: git blob id $got, recorded $want"
  done
  if [ $k = 0 ]; then echo "D1 recorded tapes: TA, T0 are the recorded ones (git blob ids ${REC_TA:0:12}, ${REC_T0:0:12})"; return 0; fi
  if [ "$OTHER" = 1 ]; then
    echo "D1 TAPE other: $names: not the recorded tape ($ids); asked for by --other-tape: the numbers of the page do not apply to this run"
    return 0
  fi
  if [ $k = 1 ]; then echo "D1 STOP: tape $names is not the recorded one ($ids); nothing was run. The numbers of the page belong to the recorded tapes; to replay this one all the same, give --other-tape"
  else echo "D1 STOP: tapes $names are not the recorded ones ($ids); nothing was run. The numbers of the page belong to the recorded tapes; to replay these all the same, give --other-tape"; fi
  exit 1
}

if [ "$INPLACE" = 1 ]; then
  WORK=$PWD
  tapes "$WORK"
else
  SRC=$(cd "$(dirname "$0")/../../../../.." && pwd)
  tapes "$SRC"
  WORK=$(mktemp -d "${TMPDIR:-/tmp}/d1-work.XXXXXX")
  ( cd "$SRC" && tar -cf - dune-project model/dune-project model/src tools/modelrun tools/ditto tools/asm tools/design-id \
      hw fw/uart test/rec/tapedec.py "$REG" "$TA" "$T0" "$D1"/*.sh "$D1"/*.py "$D1"/EXPECT.txt ) | tar -xf - -C "$WORK"
  cd "$WORK"
  want=$(grep -v '^#' "$REG" | awk 'NF {print $1; exit}')
  s=$(python3 -I tools/design-id/set_design_id.py hw 2>&1) || true
  case "$s" in "DESIGN-ID $want "*) echo "D1 design ID of the copied source: $want (the registry's)" ;;
    *) echo "D1 STOP: the source's design ID is not the registry's $want: $s"; exit 1 ;; esac
fi
[ -n "$OUT" ] || OUT=$(mktemp -d "${TMPDIR:-/tmp}/d1-out.XXXXXX")
mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)

# --root .: the work copy is the dune workspace, wherever it lies
if ! dune build --root . tools/ditto/dq/dq_cli.exe tools/asm/pasm.exe tools/ditto/ft/ft_cli.exe > "$OUT/build.txt" 2>&1; then
  tail -40 "$OUT/build.txt"; echo "D1 STOP: the build failed"; exit 1
fi
T_BUILT=$(date +%s)
[ -n "$DQ" ] || DQ=$WORK/_build/default/tools/ditto/dq/dq_cli.exe
./_build/default/tools/asm/pasm.exe fw/uart/uart_rx.s > "$OUT/pasm.txt" 2>&1 || { cat "$OUT/pasm.txt"; echo "D1 STOP: pasm failed"; exit 1; }
LST=fw/uart/uart_rx.lst
SIG='ext[3],core0_tick,core0_rxbit,core0_crc_r,core0_crc_ok,core0_pc,core0_x,core0_isr_cnt,core0_isr'
# a query; its exit status is kept in FILE.rc (1 = the replay mismatches or the query was refused: judged by check_d1.py)
q() { local f=$1; shift; local rc=0; "$DQ" "$@" > "$OUT/$f" 2>&1 || rc=$?; echo "$rc" > "$OUT/$f.rc"; }

echo "D1 tapes: TA $(sha256sum "$TA" | cut -c1-16) T0 $(sha256sum "$T0" | cut -c1-16) (sha256, first 16 hex digits); query tool $DQ"
IFS=. read -r _ _ FMT BAUD PER <<< "$ROW"      # the row's name carries the frame format, the baud rate and the clock period
[ "${FMT:1:1}" = O ] || { echo "D1 STOP: the row name $ROW does not say odd parity"; exit 1; }
echo "D1 test row $ROW: UART receive, ${FMT:0:1} data bits, odd parity, ${FMT:2:1} stop bits, ${BAUD%M} Mbaud, clock period ${PER#p} ns"
q rx-TA.txt rx "$TA" --registry "$REG" --listing "$LST"
q rx-T0.txt rx "$T0" --registry "$REG" --listing "$LST"
q table-TA.txt table "$TA" --registry "$REG" --from 10800 --to 14100 --signals "$SIG" --listing "$LST"
q table-T0.txt table "$T0" --registry "$REG" --from 10800 --to 14100 --signals "$SIG" --listing "$LST"
q cmp.txt cmp "$T0" "$TA"
: > "$OUT/lines.txt"
for a in $(seq 0 30); do "$DQ" line --listing "$LST" --pc "$a" >> "$OUT/lines.txt" 2>&1 || true; done
# the cause, as a what-if: the pin record of the edge into the parity bit, one cycle earlier (where T0 has it)
M14=13497:13496 M15=13674:13673 MCTL=13483:13482
[ "$PLANT" = cause ] && M14=$MCTL
q cause-14.txt rx "$TA" --registry "$REG" --move-pin "$M14"
q cause-15.txt rx "$TA" --registry "$REG" --move-pin "$M15"
q control.txt rx "$TA" --registry "$REG" --move-pin "$MCTL"
# the first of these edits once more, made in the tape file itself by the tape editor of the what-if demonstration
# (tools/ditto/dx/movepin.py, not part of the query tool) and replayed as any tape
python3 -I tools/ditto/dx/movepin.py "$TA" "$OUT/TA-moved.words" --cycle "${M14%%:*}" --by -1 > "$OUT/movepin.txt" 2>&1 || true
q cause-14-tape.txt rx "$OUT/TA-moved.words" --registry "$REG"
q wave-TA.txt wave "$TA" --registry "$REG" --from 13488 --to 13517 --signals 'ext[3],core0_tick,core0_rxbit,core0_crc_ok,core0_pc,core0_isr'
q wave-T0.txt wave "$T0" --registry "$REG" --from 13488 --to 13517 --signals 'ext[3],core0_tick,core0_rxbit,core0_crc_ok,core0_pc,core0_isr'
q vcd.txt vcd "$TA" --registry "$REG" --from 13400 --to 13720 --signals "$SIG,pc,rx_count,rx_head[15:0]" --out "$OUT/d1-TA-13400-13720.vcd"
q state-TA-13496.txt state "$TA" --registry "$REG" --at 13496 --grep core0_
q lastchange-rx.txt lastchange "$TA" --registry "$REG" --signal 'ext[3]' --before 13499
T_QUERIED=$(date +%s)

EXPECT=$D1/EXPECT.txt
if [ "$PLANT" = expect ]; then
  sed 's/^E walk TA 14 engine_sample_cycle 13496 /E walk TA 14 engine_sample_cycle 13495 /' "$EXPECT" > "$OUT/EXPECT-planted.txt"
  cmp -s "$EXPECT" "$OUT/EXPECT-planted.txt" && { echo "D1 STOP: the plant changed nothing"; exit 1; }
  EXPECT=$OUT/EXPECT-planted.txt
fi
crc=0
python3 -I "$D1/check_d1.py" --out "$OUT" --expect "$EXPECT" > "$OUT/check.txt" 2>&1 || crc=$?
grep -E '^D1 (WORDS|WALK|CMP|NOTE)' "$OUT/check.txt" || true
echo "D1 the last change of the receive input before cycle 13499: $(grep '^lastchange' "$OUT/lastchange-rx.txt" || echo '(none printed)')"
echo "D1 waveform of TA, tape cycles 13488..13517 (the same window of T0: $OUT/wave-T0.txt; VCD with more signals: $(grep '^# dq vcd' "$OUT/vcd.txt" | sed 's/^# dq vcd: wrote //'))"
grep -v '^DQ RESULT' "$OUT/wave-TA.txt" || true
grep -E '^D1CHECK' "$OUT/check.txt" || true
CHK=$(grep '^D1CHECK SUMMARY' "$OUT/check.txt" | tail -1)
CV=$(sed -n 's/.*verdict=\([A-Z]*\).*/\1/p' <<< "$CHK")

# last step: the tape with the anomaly becomes a regression test (freeze-test, tape.md 13.6)
frc=0
PLANT=$PLANT bash "$D1/ft-step.sh" "$WORK/_build/default/tools/ditto/ft/ft_cli.exe" "$TA" "$REG" "$OUT" || frc=$?
[ "$frc" = 0 ] && FT=ok || FT=RED
V=PASS
{ [ "$crc" = 0 ] && [ "$CV" = PASS ] && [ "$FT" != RED ]; } || V=RED
T_END=$(date +%s)
echo "D1 SUMMARY tape=TA $(grep -c '^push ' "$OUT/rx-TA.txt" || true) words, flagged: $(awk '$1 == "push" && (index("13579BDF", substr($4, 4, 1)) > 0) {printf "%s%s", s, $2; s = ","}' "$OUT/rx-TA.txt"); $(sed 's/^D1CHECK SUMMARY //; s/verdict=/checks=/' <<< "$CHK"); freeze-test=$FT; plant=${PLANT:-none}; build $((T_BUILT - T_START)) s, queries $((T_QUERIED - T_BUILT)) s, total $((T_END - T_START)) s; verdict=$V${NOTREC:+; not the recorded tape: $NOTREC (asked for by --other-tape): the numbers of the page do not apply to this run}"
[ "$V" = PASS ]

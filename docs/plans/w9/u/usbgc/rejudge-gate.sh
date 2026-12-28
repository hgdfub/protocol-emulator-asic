#!/bin/bash
# W9-U rework 3 (role 乙): judge the kept runs of a G-C run again with the usb_judge.py of this tree, then the G-C
# gate on the new verdicts, in protoemu-judge:w3 (through bm-rejudge.sh --gate; sigrok on). No simulation.
# usage: bash docs/plans/w9/u/usbgc/rejudge-gate.sh SRC LIST...
#   SRC   the kept runs directory of a run-usb.sh run (out/usb/runs: KEY/verdict.json, result.json, plan.json,
#         pins.vcd.gz, ...), e.g. docs/plans/w9/u/raw/w9u-hrfull-20261217T065639Z/out/usb/runs
#   LIST  usbgc/lists/*.txt, the row lists that run used (usb.txt cal.txt)
# Steps: offline (tests/test_usbplan.py must pass, and fail on tests/stubs, as run-usb.sh's offline step); per list
# rejudge.py --rows SRC out/rejudge/runs LIST (each row with its own --want; 'REJUDGE ... kept=same|differs');
# then the gate of run-usb.sh unchanged: gcsum.py of docs/plans/w7-a2/gc over the rows of every LIST -> GC SUMMARY,
# GC VERIFY of the kept line and receipt, the planted-skip calibration (first row) that must say verdict=FAIL skip=1.
# Prints 'CHECK ok|wrong NAME: ...' and 'REJUDGEGATE SUMMARY ok=N wrong=M'; exit 1 if wrong > 0.
set -u
SRC=$1; shift
ROOT=$(pwd)
UG=$ROOT/docs/plans/w9/u/usbgc
GC=$ROOT/docs/plans/w7-a2/gc
export PYTHONDONTWRITEBYTECODE=1 HOST_REPO=$ROOT
export PYTHONPATH=$UG:$GC:$ROOT/test/host${PYTHONPATH:+:$PYTHONPATH}
OUT=$ROOT/out/rejudge
rm -rf "$OUT"; mkdir -p "$OUT/logs" "$OUT/runs"
TS() { date -u '+%Y-%m-%dT%H:%M:%SZ'; }
ok=0; wrong=0
chk() { if [ "$1" = ok ]; then ok=$((ok + 1)); else wrong=$((wrong + 1)); fi; echo "CHECK $1 $2: $3"; }
echo "== W9-U rejudge of kept runs + G-C gate, SRC $SRC, lists $*, start $(TS)"
echo "env: $(python3 --version 2>&1) | $(sigrok-cli --version 2>&1 | head -1) | $(nproc) CPUs"
[ -d "$SRC" ] || { chk wrong src "no directory $SRC"; echo "REJUDGEGATE SUMMARY ok=$ok wrong=$wrong"; exit 1; }
echo "kept run directories: $(find "$SRC" -mindepth 1 -maxdepth 1 -type d | wc -l), with pins.vcd.gz: $(ls "$SRC"/*/pins.vcd.gz 2>/dev/null | wc -l)"
for f in "$UG"/usb_judge.py "$UG"/usbplan.py "$UG"/rejudge.py "$GC"/gcsum.py test/judges/usb_line.py \
         test/judges/usb_resample.py test/usb_model/*.py; do
  echo "sha256 $(sha256sum "$f")"
done

echo "== offline ($(TS))"
python3 "$UG/tests/test_usbplan.py" > "$OUT/logs/test_usbplan.txt" 2>&1; r=$?
[ $r = 0 ] && chk ok usbplan-offline "$(tail -1 "$OUT/logs/test_usbplan.txt")" || chk wrong usbplan-offline "rc=$r $(tail -1 "$OUT/logs/test_usbplan.txt")"
USB_IMPL=$UG/tests/stubs python3 "$UG/tests/test_usbplan.py" > "$OUT/logs/test_usbplan-stubs.txt" 2>&1; r=$?
s=$(tail -1 "$OUT/logs/test_usbplan-stubs.txt")
case "$r $s" in "1 USBPLAN-OFFLINE SUMMARY pass=0 "*) chk ok usbplan-offline-red "$s";; *) chk wrong usbplan-offline-red "rc=$r $s";; esac

ALL=()
for L in "$@"; do
  ALL+=("$UG/$L")
  echo "== rejudge rows of $L ($(TS))"
  timeout -k 30 5400 python3 "$UG/rejudge.py" --rows "$SRC" "$OUT/runs" "$UG/$L" < /dev/null > "$OUT/logs/rejudge-$(basename "$L" .txt).txt" 2>&1; r=$?
  cat "$OUT/logs/rejudge-$(basename "$L" .txt).txt"
  s=$(grep '^REJUDGE SUMMARY' "$OUT/logs/rejudge-$(basename "$L" .txt).txt" | tail -1)
  [ $r = 0 ] && chk ok "rejudge-$L" "$s" || chk wrong "rejudge-$L" "rc=$r ${s:-no summary}"
done

echo "== gate ($(TS))"
cat "${ALL[@]}" > "$OUT/all-rows.txt"
python3 "$GC/gcsum.py" --list "$OUT/all-rows.txt" --runs "$OUT/runs" --receipt "$OUT/receipt.tsv" > "$OUT/logs/gate.txt" 2>&1; r=$?
v=$(grep '^GC SUMMARY' "$OUT/logs/gate.txt" | head -1); echo "$v"
[ $r = 0 ] && chk ok gate "$v" || chk wrong gate "rc=$r ${v:-no summary}"
python3 "$GC/gcsum.py" --list "$OUT/all-rows.txt" --runs "$OUT/runs" --verify-line "$OUT/logs/gate.txt" \
  --verify-receipt "$OUT/receipt.tsv" > "$OUT/logs/gate-verify.txt" 2>&1; r=$?
v=$(grep '^GC VERIFY' "$OUT/logs/gate-verify.txt" | head -1); echo "$v"
case "$v" in "GC VERIFY line=match receipt=match verdict=OK") chk ok verify-line "$v";;
  *) chk wrong verify-line "rc=$r ${v:-no GC VERIFY line: $(tail -1 "$OUT/logs/gate-verify.txt")}";; esac
first=$(awk '!/^[[:space:]]*(#|$)/ {print $1; exit}' "$OUT/all-rows.txt")
python3 "$GC/gcsum.py" --list "$OUT/all-rows.txt" --runs "$OUT/runs" --plant-skip "$first" > "$OUT/logs/gate-plant.txt" 2>&1; r=$?
v=$(grep '^GC SUMMARY' "$OUT/logs/gate-plant.txt" | head -1); echo "$v"
case "$r $v" in "1 GC SUMMARY"*"skip=1"*"verdict=FAIL planted_skip=$first"*) chk ok skip-calibration "$v";;
  *) chk wrong skip-calibration "rc=$r ${v:-no summary}";; esac
# the new verdicts only (small); the kept inputs stay where they are
find "$OUT/runs" -mindepth 2 -maxdepth 2 -type f ! -name verdict.json -delete
echo "REJUDGEGATE SUMMARY ok=$ok wrong=$wrong end $(TS)"
[ $wrong = 0 ]

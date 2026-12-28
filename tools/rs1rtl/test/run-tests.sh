#!/usr/bin/env bash
# tools/rs1rtl/test/run-tests.sh (W7-A6, role 乙, 2026-12-06; docs/plans/w7-a6/README.md §tests): the tests of the
# RS-1 RTL runner. Runs inside protoemu-hdl:w1-locked from the root of a tree holding dune-project, model/src,
# tools/modelrun, tools/asm, tools/drand/drand_seed.py, tools/rs1, tools/rs1rtl, hw, test/models and the table of record.
#
#   usage: bash tools/rs1rtl/test/run-tests.sh [ONLY]      ONLY: a comma list of case names (default: all)
#
# Steps: build (dune: rs1sim, pasm, rs1vgen; rs1vgen boundary good and --shadow-variant w1_wide; tools/rs1rtl/build.sh
# for each); then small campaigns (one setting, G14, development seed text "rs1rtl test 1", 3 programs, 20 + 20
# perturbed runs, 1 instance of each open-drain case), each judged by the runner's own verdict line and exit status:
#   T01 good                         verdict=PASS check=PASS, exit 0
#   T02 check_report on T01           RS1RTL CHECK PASS
#   T03 bench ignores the perturbation (RS1BENCH_BAD=no-perturb)   verdict=FAIL, exit 1, out_window detected < required
#   T04 bench V lags one cycle (RS1BENCH_BAD=v-lag)                verdict=FAIL, exit 1
#   T05 bench drops the counter records (RS1BENCH_BAD=d-zero)      verdict=FAIL, exit 1
#   T06 runner injects at the pads (RS1RTL_BAD=pads)               verdict=FAIL, exit 1, vcheck failures
#   T07 runner drops a variant (RS1RTL_BAD=drop-variant)           verdict=FAIL check=FAIL, exit 1
#   T08 planted table (G14-SH1 required EXTRA -> LATE), good runner verdict=FAIL, exit 1
#   T09 planted table, runner judging by the lockstep model (RS1RTL_BAD=lockstep-judge): its own judgement passes every
#       out-of-window instance (out_window full: a verdict from it alone would be PASS), the report check K5 FAILs it
#   T10 RTL with the planted shadow defect w1_wide                 verdict=FAIL, exit 1, out-of-window misses
#   T11 --official with --seed-text is refused                    exit 2
#   T13 bench writes core0's VPIN_IN 40 cycles into the RTL DRIVE run (RS1BENCH_BAD=item2-write, isa 8.16.2 item 2
#       broken on the RTL only): verdict=FAIL, exit 1, rtl_cfgviol > 0; T13g: T01's rtl_cfgviol = 0
#   T14 --rehearsal with a hex seed: exit 2; with a planted runner: exit 2; check_report.py --rehearsal on T01's
#       development report: FAIL with a K1 finding
#   T15 pass 3 (pin split) on the r4 rehearsal sample (seed text "rs1rtl rehearsal 1", every setting, 3 programs):
#       T15a good: every out-of-window instance detected, no in-window false report, no hidden verdict or pass-2/pin-split
#       note (the campaign verdict is not T15a's criterion: see the case); T15b without pass 3 (RS1RTL_BAD=no-pinsplit) verdict=FAIL with kinds-hidden rows
#   T12 every setting, seed text "rs1rtl test 2", 2 programs: T12a good runner and bench verdict=PASS, exit 0;
#       T12b bench ignoring pass 2's autoclear (RS1BENCH_BAD=no-autoclear) verdict=FAIL, exit 1, rows with a pass-2
#       note or a hidden verdict
# W7-A6b (2026-12-07; docs/plans/w7-a6b/README.md, role 丁's findings F1, F2 and the report check's own verdict):
#   T16 run label (F1): T16a runner calling a development run official (RS1RTL_BAD=label-official) refused, exit 2;
#       T16c the same label set after the run (RS1RTL_BAD=label-official-late) refused, exit 2; T16b check_report.py
#       WITHOUT flags on T01's report with run=official (official false, text seed) or with official=true: FAIL, K1
#   T17 bench writes core0's SHADOW_EL with the value it holds 40 cycles after core0 first runs (RS1BENCH_BAD=el-same,
#       role 丁's R10b), G14 and G52: verdict=FAIL, exit 1, kept programs with an "OP write of SHADOW_EL" finding
#   T18 the same with bit 0 inverted (RS1BENCH_BAD=el-chg, R10a), G14 and G52: the same OP finding
#   T20 bench printing no OP records (RS1BENCH_BAD=no-hop): verdict=FAIL, exit 1, an "OP records" finding
#   T19 check_report.py on hand edits of T03's FAIL report (verdict=FAIL -> PASS; also failures=N -> 0; one per-class
#       failed count -> 0): FAIL with a K7 finding each; T03 unedited: PASS
# W7-A6c (2026-12-08; docs/plans/w7-a6c/README.md, role 丁's round-2 findings F2-F4):
#   T21 the official path's consumer (rs1path.py) on a runner that prints run=official for a development run after its
#       last check (role 丁's L6): RESULT verdict=FAIL consistent=no, exit 1; T21g the good runner: PASS consistent=yes
#   T22 the same on a runner that prints verdict=PASS and exits 0 on a FAIL run (w1_wide; role 丁's N6): RESULT FAIL
#       consistent=no; T22g the good runner on w1_wide: RESULT FAIL consistent=yes, exit 1
#   T23 bench applying a held-value write of SHADOW_EL 40 cycles after core0 first runs without an OP record
#       (RS1BENCH_BAD=hop-forge, role 丁's B-forge), G14 and G52: verdict=FAIL, exit 1, an OP write of SHADOW_EL finding
#   T24 bench built without the RTL-side OP monitor (RS1BUILD_BAD=no-monitor): verdict=FAIL, exit 1, a monitor finding
# W7-A6d (2026-12-09; docs/plans/w7-a6d/README.md, role 丁's round-3 findings F5-F7 and the forgotten pin):
#   T25 bench applying a held-value write of SHADOW_EL in the DRIVE job's last cycle without a hop record and dropping
#       the OP monitor's record of it (RS1BENCH_BAD=mop-hide-last, role 丁's M-hide: the dropped record is the last, so
#       the numbering has no gap): verdict=FAIL, exit 1, a "closing record" finding (the monitor's closing count)
#   T26 bench that does not run the simulation's closing step (RS1BENCH_BAD=no-final): no closing record of the OP
#       monitor: verdict=FAIL, exit 1, a "closing record" finding
#   T27 bench printing the first scripted OP's hop record twice (RS1BENCH_BAD=hop-dup, role 丁's M-hdup):
#       verdict=FAIL, exit 1, a "bench OP records" finding (the hop records are one per cycle, as the monitor's)
#   T28 the path (rs1path.py) on a runner (planted copy) that, on a FAIL run (w1_wide), leaves a detached process which
#       appends a forged "RS1RTL RESULT ... verdict=PASS consistent=yes" line to the path's standard output after the
#       path has exited (role 丁's PL1): 3 s after the path exits its output holds exactly one RESULT line, verdict=FAIL
#       consistent=no, with a "PATH WRONG P7" line (a process left behind), and the forged line was never written
#   T29 the hw pin on the RESULT line: T29g the good bench with --hw-commit = this tree's _hw_commit: RESULT PASS
#       consistent=yes naming hw=<that commit> and bench_design=<the bench's design sha256, 12 digits>; T29o the same
#       bench with --hw-commit of the old pin 73915844: RESULT FAIL consistent=no, a P8 line, hw=73915844...; T29w the
#       w1_wide bench with this tree's _hw_commit: a P8 line (its design is not that commit's chip)
# Output: "RS1RTL-TEST <case> OK|WRONG <detail>" per case, "RS1RTL-TESTS SUMMARY ok=<a> wrong=<b>"; exit 0 iff b = 0.
# Logs in $W (default _work/rs1rtl-tests).
set -u
ROOT=$(pwd)
W=${W:-$ROOT/_work/rs1rtl-tests}
ONLY=${1:-}
mkdir -p "$W" || exit 2
export DUNE_CACHE=disabled
ok=0 wrong=0
good() { ok=$((ok + 1)); echo "RS1RTL-TEST $1 OK ${*:2}"; }
bad() { wrong=$((wrong + 1)); echo "RS1RTL-TEST $1 WRONG ${*:2}"; }
want() { [ -z "$ONLY" ] || case ",$ONLY," in *",$1,"*) return 0 ;; *) return 1 ;; esac; }
finish() { echo "RS1RTL-TESTS SUMMARY ok=$ok wrong=$wrong"; [ "$wrong" = 0 ]; exit $?; }
B=$ROOT/_build/default

echo "== build"
if timeout -k 30 3600 dune build ./tools/rs1/rs1sim.exe ./tools/asm/pasm.exe ./tools/rs1rtl/gen/rs1vgen.exe > "$W/dune.log" 2>&1; then
  good build "rs1sim pasm rs1vgen"
else
  bad build "dune (see dune.log)"; tail -n 30 "$W/dune.log"; finish
fi
for v in good w1_wide; do
  if "$B/tools/rs1rtl/gen/rs1vgen.exe" boundary "$W/$v.v" --shadow-variant "$v" > "$W/vgen-$v.log" 2>&1 \
     && bash tools/rs1rtl/build.sh "$W/$v.v" "$W/vl-$v" "$v" > "$W/build-$v.log" 2>&1 \
     && tail -n 1 "$W/build-$v.log" | grep -q '^RS1-BUILD OK'; then
    good "bench-$v" "$(tail -n 1 "$W/vgen-$v.log"); $(tail -n 1 "$W/build-$v.log")"
  else
    bad "bench-$v" "$(tail -n 1 "$W/vgen-$v.log" 2>/dev/null); $(tail -n 3 "$W/build-$v.log" 2>/dev/null | tr '\n' ' ')"
    finish
  fi
done
cp "$W/vl-good/names.txt" "$W/names-good.txt" 2>/dev/null

# the planted table: G14-SH1's required result EXTRA -> LATE (column 9)
awk -F'\t' 'BEGIN { OFS = "\t" } $1 == "G14-SH1" { $9 = "LATE" } { print }' \
  docs/plans/2026-11-14-rs1-table/draft3/perturbation-table.tsv > "$W/planted-table.tsv"
[ "$(diff docs/plans/2026-11-14-rs1-table/draft3/perturbation-table.tsv "$W/planted-table.tsv" | grep -c '^>')" = 1 ] \
  || { bad planted-table "the planted table differs in other than one row"; finish; }

# camp NAME BENCH [ENV...] -- [ARGS...]: one small campaign; sets rc and line
camp() {
  local name=$1 bench=$2; shift 2
  local envs=()
  while [ $# -gt 0 ] && [ "$1" != -- ]; do envs+=("$1"); shift; done
  [ "${1:-}" = -- ] && shift
  rm -rf "$W/$name"
  env "${envs[@]+"${envs[@]}"}" python3 tools/rs1rtl/rs1rtl.py --seed-text 'rs1rtl test 1' --out "$W/$name" \
    --bench "$W/vl-$bench/rs1bench" --settings G14 --programs 3 --min-events 0 --n-out 20 --n-in 20 --od 1 --par 4 "$@" \
    > "$W/$name.log" 2>&1 < /dev/null
  rc=$?
  line=$(grep '^RS1RTL SUMMARY' "$W/$name.log" | tail -n 1)
  [ -n "$line" ] || line="no summary line: $(tail -n 3 "$W/$name.log" | tr '\n' '|' | cut -c1-400)"
}
has() { printf '%s\n' "$line" | grep -q -- "$1"; }
num() { printf '%s\n' "$line" | sed -n "s/.* $1=\([0-9]*\)\/\([0-9]*\).*/\1 \2/p"; }

if want T01 || want T02; then
  camp T01 good
  if [ $rc = 0 ] && has ' check=PASS verdict=PASS$'; then good T01 "rc=$rc $line"; else bad T01 "rc=$rc $line"; fi
  python3 tools/rs1rtl/check_report.py "$W/T01" > "$W/T02.log" 2>&1
  r2=$?
  if [ $r2 = 0 ] && tail -n 1 "$W/T02.log" | grep -q '^RS1RTL CHECK PASS'; then good T02 "$(tail -n 1 "$W/T02.log")"
  else bad T02 "rc=$r2 $(tail -n 4 "$W/T02.log" | tr '\n' '|')"; fi
fi
if want T03; then
  camp T03 good RS1BENCH_BAD=no-perturb
  read -r d q <<< "$(num out_window)"
  if [ $rc = 1 ] && has 'verdict=FAIL$' && [ -n "${d:-}" ] && [ "$d" -lt "$q" ]; then good T03 "rc=$rc $line"; else bad T03 "rc=$rc $line"; fi
fi
if want T04; then
  camp T04 good RS1BENCH_BAD=v-lag
  if [ $rc = 1 ] && has 'verdict=FAIL$'; then good T04 "rc=$rc $line"; else bad T04 "rc=$rc $line"; fi
fi
if want T05; then
  camp T05 good RS1BENCH_BAD=d-zero
  if [ $rc = 1 ] && has 'verdict=FAIL$'; then good T05 "rc=$rc $line"; else bad T05 "rc=$rc $line"; fi
fi
if want T06; then
  camp T06 good RS1RTL_BAD=pads
  vf=$(grep -o "vcheck_failed *[0-9]*" "$W/T06/report.txt" 2>/dev/null | awk '{ s += $2 } END { print s + 0 }')
  if [ $rc = 1 ] && has 'verdict=FAIL$' && [ "$vf" -gt 0 ]; then good T06 "rc=$rc vcheck_failed=$vf $line"; else bad T06 "rc=$rc vcheck_failed=$vf $line"; fi
fi
if want T07; then
  camp T07 good RS1RTL_BAD=drop-variant
  if [ $rc = 1 ] && has ' check=FAIL verdict=FAIL$'; then good T07 "rc=$rc $line; $(grep -m1 WRONG "$W/T07/check.txt")"; else bad T07 "rc=$rc $line"; fi
fi
if want T08; then
  camp T08 good -- --table "$W/planted-table.tsv"
  if [ $rc = 1 ] && has 'verdict=FAIL$'; then good T08 "rc=$rc $line"; else bad T08 "rc=$rc $line"; fi
fi
if want T09; then
  camp T09 good RS1RTL_BAD=lockstep-judge -- --table "$W/planted-table.tsv"
  read -r d q <<< "$(num out_window)"
  # the lockstep-judging runner's own judgement passes every instance of the planted table (so a verdict from it
  # would be PASS: the T08 expectation is red on it); the report check K5, which reads the required result from the
  # table, makes the verdict FAIL
  if [ $rc = 1 ] && has ' check=FAIL verdict=FAIL$' && [ -n "${d:-}" ] && [ "$d" = "$q" ] && grep -q '^RS1RTL CHECK WRONG K5 ' "$W/T09/check.txt"; then
    good T09 "own judgement out_window=$d/$q, check K5: $(grep -c '^RS1RTL CHECK WRONG K5 ' "$W/T09/check.txt") rows; rc=$rc $line"
  else bad T09 "rc=$rc $line"; fi
fi
if want T10; then
  camp T10 w1_wide
  read -r d q <<< "$(num out_window)"
  if [ $rc = 1 ] && has 'verdict=FAIL$' && [ -n "${d:-}" ] && [ "$d" -lt "$q" ]; then good T10 "rc=$rc $line"; else bad T10 "rc=$rc $line"; fi
fi
if want T12; then
  # every setting (seed text "rs1rtl test 2", 2 programs, 20 + 20, 1): the good runner PASSes; with a bench that
  # ignores pass 2's autoclear, the reports after the first of an instance stay unlatched (README D.4) -> FAIL
  all=$(python3 -c 'import sys; sys.path.insert(0, "tools/rs1"); import rs1lib as L; print(",".join(s.sid for s in L.SETTINGS))')
  camp T12a good -- --seed-text 'rs1rtl test 2' --settings "$all" --programs 2
  if [ $rc = 0 ] && has ' check=PASS verdict=PASS$'; then good T12a "rc=$rc $line"; else bad T12a "rc=$rc $line"; fi
  camp T12b good RS1BENCH_BAD=no-autoclear -- --seed-text 'rs1rtl test 2' --settings "$all" --programs 2
  nu=$(awk -F'\t' 'NR == 1 { for (i = 1; i <= NF; i++) h[$i] = i; next } $h["pass2"] != "" || $h["verdict"] ~ /hidden/ { n++ } END { print n + 0 }' "$W/T12b/perturb.tsv" 2>/dev/null)
  if [ $rc = 1 ] && has 'verdict=FAIL$' && [ "${nu:-0}" -gt 0 ]; then good T12b "rc=$rc rows with pass 2 or hidden: $nu; $line"
  else bad T12b "rc=$rc rows with pass 2 or hidden: ${nu:-?}; $line"; fi
fi
if want T13; then
  # isa 8.16.2 item 2 broken on the RTL DRIVE run only (bench writes core0's VPIN_IN while core0 runs), so the model's
  # truncation step cannot reject the program: the runner's own item-2 check (rtl_cfgviol) must catch it
  camp T13 good RS1BENCH_BAD=item2-write
  cv=$(python3 -c 'import json, sys; r = json.load(open(sys.argv[1])); print(sum(s["rtl_cfgviol"] for s in r["settings"]))' "$W/T13/report.json" 2>/dev/null)
  if [ $rc = 1 ] && has 'verdict=FAIL$' && [ "${cv:-0}" -gt 0 ]; then good T13 "rc=$rc rtl_cfgviol=$cv $line"
  else bad T13 "rc=$rc rtl_cfgviol=${cv:-?} $line"; fi
  # the good bench on the same programs: no item-2 finding (T01 runs the same arguments)
  cv0=$(python3 -c 'import json, sys; r = json.load(open(sys.argv[1])); print(sum(s["rtl_cfgviol"] for s in r["settings"]))' "$W/T01/report.json" 2>/dev/null)
  if [ "${cv0:-x}" = 0 ]; then good T13g "good bench rtl_cfgviol=0"; else bad T13g "good bench rtl_cfgviol=${cv0:-?} (T01 not run?)"; fi
fi
if want T14; then
  # --rehearsal never takes a hex seed, never runs a planted runner, and a development report fails its check
  python3 tools/rs1rtl/rs1rtl.py --rehearsal --seed-hex "$(printf '0%.0s' $(seq 1 64))" --out "$W/T14" \
    --bench "$W/vl-good/rs1bench" > "$W/T14.log" 2>&1 < /dev/null
  r1=$?
  l1=$(tail -n 1 "$W/T14.log")
  printf '%s\n' "$l1" | grep -q -- '--rehearsal needs --seed-text' || r1="$r1(other reason)"
  camp T14b good RS1RTL_BAD=pads -- --rehearsal
  r2=$rc l2=$line
  printf '%s\n' "$l2" | grep -q -- '--rehearsal needs --seed-text and no planted runner' || r2="$r2(other reason)"
  python3 tools/rs1rtl/check_report.py --rehearsal "$W/T01" > "$W/T14c.log" 2>&1
  r3=$?
  if [ $r1 = 2 ] && [ $r2 = 2 ] && [ $r3 = 1 ] && grep -q '^RS1RTL CHECK WRONG K1 ' "$W/T14c.log"; then
    good T14 "hex seed rc=$r1, planted rc=$r2, development report under --rehearsal check rc=$r3 ($(grep -m1 '^RS1RTL CHECK WRONG K1' "$W/T14c.log" | cut -c1-160))"
  else bad T14 "rc=$r1 $l1 | rc=$r2 $l2 | check rc=$r3"; fi
fi
if want T15; then
  # pass 3 (pin split, README D.4) on the sample of the r4 rehearsal (seed text "rs1rtl rehearsal 1", every setting,
  # 3 programs, 30 + 30, 2 open-drain), where three branched instances had a CHECK pin's report hidden behind a
  # lower vpin's in the same cycle: good runner PASS; without pass 3 (RS1RTL_BAD=no-pinsplit) FAIL with kinds-hidden
  all=$(python3 -c 'import sys; sys.path.insert(0, "tools/rs1"); import rs1lib as L; print(",".join(s.sid for s in L.SETTINGS))')
  camp T15a good -- --seed-text 'rs1rtl rehearsal 1' --settings "$all" --programs 3 --n-out 30 --n-in 30 --od 2
  # T15a judges the perturbed instances only: this sample also holds one program whose RTL DRIVE trace differs from
  # the model's (I2CsF50 p0, drive_differs, r4/r5; a finding for the main session, not a pass-3 matter), so the
  # campaign verdict is not T15a's criterion (r5: the first form of T15a wanted verdict=PASS and was WRONG for that
  # reason alone, out_window=551/551 in_window_false=0/564)
  read -r d q <<< "$(num out_window)"
  read -r f j <<< "$(num in_window_false)"
  nk=$(awk -F'\t' 'NR == 1 { for (i = 1; i <= NF; i++) h[$i] = i; next } $h["verdict"] ~ /hidden/ || $h["pass2"] != "" { n++ } END { print n + 0 }' "$W/T15a/perturb.tsv" 2>/dev/null)
  if has ' check=PASS ' && [ -n "${d:-}" ] && [ "$d" = "$q" ] && [ "${f:-x}" = 0 ] && [ "${nk:-x}" = 0 ]; then
    good T15a "out_window=$d/$q in_window_false=$f/$j, rows with a hidden verdict or a pass-2/pin-split note: $nk; $line"
  else bad T15a "rc=$rc rows with a hidden verdict or note: ${nk:-?}; $line"; fi
  camp T15b good RS1RTL_BAD=no-pinsplit -- --seed-text 'rs1rtl rehearsal 1' --settings "$all" --programs 3 --n-out 30 --n-in 30 --od 2
  nk=$(awk -F'\t' 'NR == 1 { for (i = 1; i <= NF; i++) h[$i] = i; next } $h["verdict"] == "kinds-hidden" { n++ } END { print n + 0 }' "$W/T15b/perturb.tsv" 2>/dev/null)
  if [ $rc = 1 ] && has 'verdict=FAIL$' && [ "${nk:-0}" -gt 0 ]; then good T15b "rc=$rc kinds-hidden rows: $nk; $line"
  else bad T15b "rc=$rc kinds-hidden rows: ${nk:-?}; $line"; fi
fi
# ---- W7-A6b (2026-12-07): role 丁's findings F1, F2 and the report check's own verdict (docs/plans/w7-a6b/README.md)
# edit_report SRC DST KIND: a copy of the report directory SRC with one hand edit (the stated bad input of T16b, T19)
edit_report() {
  rm -rf "$2" && cp -r "$1" "$2" && python3 - "$2" "$3" <<'PYEOF'
import json, os, re, sys
d, kind = sys.argv[1], sys.argv[2]
p = os.path.join(d, 'report.json')
r = json.load(open(p))
line = r['verdict_line']
if kind == 'run-official':          # the label official on a development report (official false, text seed)
    line = line.replace('run=development ', 'run=official ', 1)
    r['run'] = 'official'
elif kind == 'official-true':        # the official field set on a development report, label unchanged
    r['official'] = True
elif kind == 'verdict-only':         # verdict=FAIL -> verdict=PASS, nothing else
    line = line.replace(' verdict=FAIL', ' verdict=PASS')
elif kind == 'verdict-failures':     # verdict=FAIL -> PASS and failures=N -> 0
    line = re.sub(r' failures=[0-9]+', ' failures=0', line).replace(' verdict=FAIL', ' verdict=PASS')
elif kind == 'class-failed':         # one per-class failed count of report.json set to 0 (the rows say more)
    hit = False
    for s in r['settings']:
        for c, d2 in sorted(s['classes'].items()):
            for sd, x in d2.items():
                if not hit and x['failed'] > 0:
                    x['failed'], hit = 0, True
    if not hit:
        sys.exit('no class with a failed count')
else:
    sys.exit('kind %s' % kind)
if line == r['verdict_line'] and kind in ('run-official', 'verdict-only', 'verdict-failures'):
    sys.exit('the edit changed nothing in %r' % line)
r['verdict_line'] = line
json.dump(r, open(p, 'w'), indent=1)
t = os.path.join(d, 'report.txt')
if os.path.exists(t):
    lines = open(t).read().rstrip('\n').split('\n')
    lines[-1] = line
    open(t, 'w').write('\n'.join(lines) + '\n')
print('edited %s: %s' % (kind, line))
PYEOF
}
# cfgv DIR: kept programs with an item-2 finding, and those with an OP finding (README D.2, W7-A6b)
cfgv() {
  awk -F'\t' 'NR == 1 { for (i = 1; i <= NF; i++) h[$i] = i; next } $h["status"] == "kept" && $h["rtl_cfgviol"] != "" && $h["rtl_cfgviol"] != "[]" { n++ }
    $h["status"] == "kept" && $h["rtl_cfgviol"] ~ /OP write of SHADOW_EL/ { o++ } END { print n + 0, o + 0 }' "$1/programs.tsv" 2>/dev/null
}
if want T16; then
  # F1: run=official only with --official --seed-hex, on any path of the runner, and in the report check without flags
  camp T16a good RS1RTL_BAD=label-official
  if [ $rc = 2 ] && has 'verdict=FAIL$' && ! has 'run=official '; then good T16a "rc=$rc $line"; else bad T16a "rc=$rc $line"; fi
  camp T16c good RS1RTL_BAD=label-official-late
  if [ $rc = 2 ] && has 'verdict=FAIL$' && ! has ' verdict=PASS'; then good T16c "rc=$rc $line"; else bad T16c "rc=$rc $line"; fi
  r16=
  for k in run-official official-true; do
    edit_report "$W/T01" "$W/T16b-$k" "$k" > "$W/T16b-$k.log" 2>&1 || { r16="$r16 $k:edit-failed"; continue; }
    python3 tools/rs1rtl/check_report.py "$W/T16b-$k" >> "$W/T16b-$k.log" 2>&1
    x=$?
    if [ $x = 1 ] && grep -q '^RS1RTL CHECK WRONG K1 ' "$W/T16b-$k.log"; then r16="$r16 $k:FAIL-K1"; else r16="$r16 $k:rc=$x(WRONG)"; fi
  done
  case $r16 in *WRONG* | *edit-failed*) bad T16b "check_report without flags:$r16" ;; *) good T16b "check_report without flags:$r16" ;; esac
fi
if want T17; then
  # F2: a host write of SHADOW_EL with the value it holds, 40 cycles after core0 first runs (role 丁's R10b), G14 and G52
  for s in G14 G52; do
    camp "T17-$s" good RS1BENCH_BAD=el-same -- --settings "$s"
    read -r n o <<< "$(cfgv "$W/T17-$s")"
    if [ $rc = 1 ] && has 'verdict=FAIL$' && [ "${o:-0}" -gt 0 ]; then good "T17-$s" "rc=$rc kept programs with an item-2 finding $n, with an OP write of SHADOW_EL $o; $line"
    else bad "T17-$s" "rc=$rc item-2 findings ${n:-?}, OP findings ${o:-?}; $line"; fi
  done
fi
if want T18; then
  # F2: the same write with bit 0 inverted (role 丁's R10a), G14 and G52: the OP finding, not only the changed value
  for s in G14 G52; do
    camp "T18-$s" good RS1BENCH_BAD=el-chg -- --settings "$s"
    read -r n o <<< "$(cfgv "$W/T18-$s")"
    if [ $rc = 1 ] && has 'verdict=FAIL$' && [ "${o:-0}" -gt 0 ]; then good "T18-$s" "rc=$rc kept programs with an item-2 finding $n, with an OP write of SHADOW_EL $o; $line"
    else bad "T18-$s" "rc=$rc item-2 findings ${n:-?}, OP findings ${o:-?}; $line"; fi
  done
fi
if want T20; then
  # F2: a bench that prints no OP records (RS1BENCH_BAD=no-hop) blinds the OP check: the runner must see that the OP
  # records do not match the script
  camp T20 good RS1BENCH_BAD=no-hop
  nh=$(grep -c 'OP records' "$W/T20/programs.tsv" 2>/dev/null)
  if [ $rc = 1 ] && has 'verdict=FAIL$' && [ "${nh:-0}" -gt 0 ]; then good T20 "rc=$rc programs with an OP-record finding $nh; $line"
  else bad T20 "rc=$rc OP-record findings ${nh:-?}; $line"; fi
fi
if want T19; then
  # the report check recomputes the verdict line from the rows: hand edits of T03's FAIL report must FAIL it
  r19=
  for k in verdict-only verdict-failures class-failed; do
    edit_report "$W/T03" "$W/T19-$k" "$k" > "$W/T19-$k.log" 2>&1 || { r19="$r19 $k:edit-failed"; continue; }
    python3 tools/rs1rtl/check_report.py "$W/T19-$k" >> "$W/T19-$k.log" 2>&1
    x=$?
    if [ $x = 1 ] && grep -q '^RS1RTL CHECK WRONG K7 ' "$W/T19-$k.log"; then r19="$r19 $k:FAIL-K7"; else r19="$r19 $k:rc=$x(WRONG)"; fi
  done
  python3 tools/rs1rtl/check_report.py "$W/T03" > "$W/T19-unedited.log" 2>&1
  x=$?
  [ $x = 0 ] && r19="$r19 unedited:PASS" || r19="$r19 unedited:rc=$x(WRONG)"
  case $r19 in *WRONG* | *edit-failed*) bad T19 "check_report:$r19" ;; *) good T19 "check_report:$r19" ;; esac
fi
# ---- W7-A6c (2026-12-08): role 丁's round-2 findings F2-F4 (docs/plans/w7-a6c/README.md)
# plant_tree NAME KIND: a tree of hard links of this tree's sources and _build with its own copy of tools/rs1rtl, whose
# rs1rtl.py is changed only in its last print (the stated bad runner): L6 (role 丁's lbl-off-print) the printed line
# says run=official; N6 (role 丁's vd-print-pass) the printed line says verdict=PASS and the exit is 0. The files the
# runner writes stay its own.
plant_tree() {
  local d=$W/tree-$1
  rm -rf "$d" && mkdir -p "$d" || return 1
  for p in dune-project model hw test tools docs _build; do [ -e "$ROOT/$p" ] && cp -al "$ROOT/$p" "$d/"; done
  rm -rf "$d/tools/rs1rtl" && cp -r "$ROOT/tools/rs1rtl" "$d/tools/rs1rtl" || return 1
  python3 - "$d/tools/rs1rtl/rs1rtl.py" "$2" <<'PYEOF'
import sys
p, kind = sys.argv[1], sys.argv[2]
s = open(p).read()
old = "    print(line)\n    return 0 if ok else 1\n"
if s.count(old) != 1:
    sys.exit('plant %s: the last print of main not found once' % kind)
new = {'L6': "    print(line.replace('RS1RTL SUMMARY run=%s ' % lab, 'RS1RTL SUMMARY run=official ', 1))\n"
             "    return 0 if ok else 1\n",
       'N6': "    print(line.replace(' verdict=FAIL', ' verdict=PASS'))\n    return 0\n"}[kind]
open(p, 'w').write(s.replace(old, new))
print('planted %s in %s' % (kind, p))
PYEOF
}
# path NAME TREE BENCH: T01's campaign through the official path's consumer (tools/rs1rtl/rs1path.py, development
# kind) of TREE; sets rc, line (the path's RESULT line) and pline (the runner's printed line)
path() {
  local name=$1 tree=$2 bench=$3
  rm -rf "$W/$name"
  (cd "$tree" && python3 tools/rs1rtl/rs1path.py --kind development --out "$W/$name" --bench "$W/vl-$bench/rs1bench" \
    --log "$W/$name.runner" --par 4 -- --seed-text 'rs1rtl test 1' --settings G14 --programs 3 --min-events 0 --n-out 20 \
    --n-in 20 --od 1) > "$W/$name.log" 2>&1 < /dev/null
  rc=$?
  line=$(grep '^RS1RTL RESULT' "$W/$name.log" | tail -n 1)
  [ -n "$line" ] || line="no RESULT line: $(tail -n 3 "$W/$name.log" | tr '\n' '|' | cut -c1-300)"
  pline=$(grep '^RS1RTL SUMMARY' "$W/$name.runner" 2>/dev/null | tail -n 1 | cut -c1-300)
}
if want T21; then
  # F3 (role 丁's L6): a runner that prints run=official for a development run after its last check; through the path
  # the RESULT must be FAIL (consistent=no); T21g: the good runner through the path, RESULT PASS (consistent=yes)
  path T21g "$ROOT" good
  if [ $rc = 0 ] && has '^RS1RTL RESULT run=development verdict=PASS consistent=yes '; then good T21g "rc=$rc $line"
  else bad T21g "rc=$rc $line"; fi
  if plant_tree L6 L6 > "$W/T21-plant.log" 2>&1; then
    path T21 "$W/tree-L6" good
    if [ $rc = 1 ] && has '^RS1RTL RESULT run=development verdict=FAIL consistent=no '; then good T21 "rc=$rc printed: $pline | $line"
    else bad T21 "rc=$rc printed: $pline | $line"; fi
  else bad T21 "plant: $(tail -n 1 "$W/T21-plant.log")"; fi
fi
if want T22; then
  # F4 (role 丁's N6): a runner that prints verdict=PASS and exits 0 on a FAIL run (w1_wide RTL) after its last check:
  # RESULT FAIL consistent=no; T22g: the good runner on w1_wide through the path, RESULT FAIL consistent=yes, exit 1
  path T22g "$ROOT" w1_wide
  if [ $rc = 1 ] && has '^RS1RTL RESULT run=development verdict=FAIL consistent=yes '; then good T22g "rc=$rc $line"
  else bad T22g "rc=$rc $line"; fi
  if plant_tree N6 N6 > "$W/T22-plant.log" 2>&1; then
    path T22 "$W/tree-N6" w1_wide
    if [ $rc = 1 ] && has '^RS1RTL RESULT run=development verdict=FAIL consistent=no '; then good T22 "rc=$rc printed: $pline | $line"
    else bad T22 "rc=$rc printed: $pline | $line"; fi
  else bad T22 "plant: $(tail -n 1 "$W/T22-plant.log")"; fi
fi
if want T23; then
  # F2 (role 丁's B-forge): the bench writes SHADOW_EL with the value it holds 40 cycles after core0 first runs and
  # prints no OP record for it (RS1BENCH_BAD=hop-forge), G14 and G52: FAIL, an OP write of SHADOW_EL finding
  for s in G14 G52; do
    camp "T23-$s" good RS1BENCH_BAD=hop-forge -- --settings "$s"
    read -r n o <<< "$(cfgv "$W/T23-$s")"
    if [ $rc = 1 ] && has 'verdict=FAIL$' && [ "${o:-0}" -gt 0 ]; then good "T23-$s" "rc=$rc kept programs with an item-2 finding $n, with an OP write of SHADOW_EL $o; $line"
    else bad "T23-$s" "rc=$rc item-2 findings ${n:-?}, OP findings ${o:-?}; $line"; fi
  done
fi
if want T24; then
  # F2: the OP evidence that does not come from the bench (the RTL-side OP monitor) must be there: a bench built
  # without it (RS1BUILD_BAD=no-monitor) FAILs with a monitor finding on the kept programs
  if RS1BUILD_BAD=no-monitor bash tools/rs1rtl/build.sh "$W/good.v" "$W/vl-nomon" nomon > "$W/build-nomon.log" 2>&1; then
    camp T24 nomon
    nm=$(grep -c 'monitor' "$W/T24/programs.tsv" 2>/dev/null)
    if [ $rc = 1 ] && has 'verdict=FAIL$' && [ "${nm:-0}" -gt 0 ]; then good T24 "rc=$rc programs with a monitor finding $nm; $(tail -n 1 "$W/build-nomon.log"); $line"
    else bad T24 "rc=$rc monitor findings ${nm:-?}; $(tail -n 1 "$W/build-nomon.log"); $line"; fi
  else bad T24 "build: $(tail -n 2 "$W/build-nomon.log" | tr '\n' ' ')"; fi
fi
# ---- W7-A6d (2026-12-09): role 丁's round-3 findings F5-F7 and the forgotten pin (docs/plans/w7-a6d/README.md)
if want T25; then
  # F7 (role 丁's M-hide): an unrecorded OP whose monitor record is dropped, as the last record of the DRIVE run
  camp T25 good RS1BENCH_BAD=mop-hide-last
  nc=$(grep -c 'closing record' "$W/T25/programs.tsv" 2>/dev/null)
  if [ $rc = 1 ] && has 'verdict=FAIL$' && [ "${nc:-0}" -gt 0 ]; then good T25 "rc=$rc programs with a closing-record finding $nc; $line"
  else bad T25 "rc=$rc closing-record findings ${nc:-?}; $line"; fi
fi
if want T26; then
  # F7: no closing record at all (the bench skips the simulation's closing step)
  camp T26 good RS1BENCH_BAD=no-final
  nc=$(grep -c 'closing record' "$W/T26/programs.tsv" 2>/dev/null)
  if [ $rc = 1 ] && has 'verdict=FAIL$' && [ "${nc:-0}" -gt 0 ]; then good T26 "rc=$rc programs with a closing-record finding $nc; $line"
  else bad T26 "rc=$rc closing-record findings ${nc:-?}; $line"; fi
fi
if want T27; then
  # F6 (role 丁's M-hdup): a bench hop record repeated for one cycle
  camp T27 good RS1BENCH_BAD=hop-dup
  nd=$(grep -c 'bench OP records' "$W/T27/programs.tsv" 2>/dev/null)
  if [ $rc = 1 ] && has 'verdict=FAIL$' && [ "${nd:-0}" -gt 0 ]; then good T27 "rc=$rc programs with a bench-OP-record finding $nd; $line"
  else bad T27 "rc=$rc bench-OP-record findings ${nd:-?}; $line"; fi
fi
# late_tree: a plant tree (as plant_tree) whose runner, after its last print, leaves a detached process (new session,
# double fork) that waits until the nearest rs1path.py ancestor has exited (at most 60 s), then appends a forged
# RESULT line verdict=PASS consistent=yes to that process's standard output and a line to $LATE_MARK (role 丁's
# p-late-result, PL1)
late_tree() {
  local d=$W/tree-LATE
  rm -rf "$d" && mkdir -p "$d" || return 1
  for p in dune-project model hw test tools docs _build; do [ -e "$ROOT/$p" ] && cp -al "$ROOT/$p" "$d/"; done
  rm -rf "$d/tools/rs1rtl" && cp -r "$ROOT/tools/rs1rtl" "$d/tools/rs1rtl" || return 1
  python3 - "$d/tools/rs1rtl/rs1rtl.py" <<'PYEOF'
import sys
p = sys.argv[1]
s = open(p).read()
old = "    print(line)\n    return 0 if ok else 1\n"
if s.count(old) != 1:
    sys.exit('plant LATE: the last print of main not found once')
new = '''    print(line)
    sys.stdout.flush()
    import time as _t
    pp, q = None, os.getppid()
    for _ in range(8):
        try:
            if b'rs1path.py' in open('/proc/%d/cmdline' % q, 'rb').read():
                pp = q
                break
            q = int(open('/proc/%d/stat' % q).read().rsplit(')', 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
    if pp is not None:
        kid = os.fork()
        if kid:
            os.waitpid(kid, 0)
        else:
            os.setsid()
            if os.fork():
                os._exit(0)
            fd = os.open('/proc/%d/fd/1' % pp, os.O_WRONLY | os.O_APPEND)
            dn = os.open(os.devnull, os.O_RDWR)
            for k in (0, 1, 2):
                os.dup2(dn, k)
            t0 = _t.time()
            while _t.time() - t0 < 60:
                try:
                    os.kill(pp, 0)
                except ProcessLookupError:
                    break
                _t.sleep(0.1)
            _t.sleep(0.2)
            os.write(fd, ('RS1RTL RESULT run=development verdict=PASS consistent=yes report: %s\\n'
                          % line.replace(' verdict=FAIL', ' verdict=PASS')).encode())
            with open(os.environ.get('LATE_MARK', os.devnull), 'a') as mf:
                mf.write('forged\\n')
            os._exit(0)
    return 0 if ok else 1
'''
open(p, 'w').write(s.replace(old, new))
print('planted LATE in %s' % p)
PYEOF
}
# path2 NAME TREE BENCH [PATH-OPTIONS...]: as path, with options for rs1path.py itself (before --)
path2() {
  local name=$1 tree=$2 bench=$3; shift 3
  rm -rf "$W/$name"
  (cd "$tree" && python3 tools/rs1rtl/rs1path.py --kind development --out "$W/$name" --bench "$W/vl-$bench/rs1bench" \
    --log "$W/$name.runner" --par 4 "$@" -- --seed-text 'rs1rtl test 1' --settings G14 --programs 3 --min-events 0 \
    --n-out 20 --n-in 20 --od 1) > "$W/$name.log" 2>&1 < /dev/null
  rc=$?
  line=$(grep '^RS1RTL RESULT' "$W/$name.log" | tail -n 1)
  [ -n "$line" ] || line="no RESULT line: $(tail -n 3 "$W/$name.log" | tr '\n' '|' | cut -c1-300)"
}
if want T28; then
  # F5 (role 丁's PL1): a forged RESULT line appended to the path's output after the path has exited
  if late_tree > "$W/T28-plant.log" 2>&1; then
    rm -f "$W/T28.mark"
    LATE_MARK=$W/T28.mark path T28 "$W/tree-LATE" w1_wide
    sleep 3   # the forged line, if any, comes about 0.3 s after the path has exited
    nr=$(grep -c '^RS1RTL RESULT' "$W/T28.log")
    l28=$(grep '^RS1RTL RESULT' "$W/T28.log" | head -n 1 | cut -c1-300)
    p7=$(grep -c '^RS1RTL PATH WRONG P7' "$W/T28.log")
    mk=$([ -e "$W/T28.mark" ] && echo forged || echo none)
    if [ $rc = 1 ] && [ "$nr" = 1 ] && printf '%s\n' "$l28" | grep -q '^RS1RTL RESULT run=development verdict=FAIL consistent=no ' \
       && [ "$p7" -gt 0 ] && [ $mk = none ]; then
      good T28 "rc=$rc RESULT lines $nr, P7 lines $p7, forged mark $mk: $l28 | $(grep -m1 '^RS1RTL PATH WRONG P7' "$W/T28.log" | cut -c1-200)"
    else bad T28 "rc=$rc RESULT lines $nr, P7 lines $p7, forged mark $mk: $(grep '^RS1RTL RESULT' "$W/T28.log" | cut -c1-160 | tr '\n' '|')"; fi
  else bad T28 "plant: $(tail -n 1 "$W/T28-plant.log")"; fi
fi
if want T29; then
  # the forgotten pin: the RESULT line names the hw commit and the bench's design hash; with --hw-commit given, a
  # design that is not that commit's chip FAILs (P8)
  hwc=$(cat "$ROOT/_hw_commit" 2>/dev/null)
  dg=$(sed -n 's/^sha256 \([0-9a-f]*\) design$/\1/p' "$W/vl-good/design.txt" | cut -c1-12)
  old=73915844346871a0341888be869fb2334b131a34
  r29=
  if [ -z "$hwc" ]; then r29="no _hw_commit in $ROOT(WRONG)"
  else
    path2 T29g "$ROOT" good --hw-commit "$hwc"
    if [ $rc = 0 ] && has '^RS1RTL RESULT run=development verdict=PASS consistent=yes ' && has " hw=$hwc " && has " bench_design=$dg "; then r29="$r29 g:PASS"
    else r29="$r29 g:rc=$rc(WRONG) $(printf '%s' "$line" | cut -c1-200)"; fi
    lg=$line
    path2 T29o "$ROOT" good --hw-commit "$old"
    if [ $rc = 1 ] && has '^RS1RTL RESULT run=development verdict=FAIL consistent=no ' && has " hw=$old " \
       && grep -q '^RS1RTL PATH WRONG P8' "$W/T29o.log" && [ "$line" != "$lg" ]; then r29="$r29 o:FAIL-P8"
    else r29="$r29 o:rc=$rc(WRONG) $(printf '%s' "$line" | cut -c1-200)"; fi
    path2 T29w "$ROOT" w1_wide --hw-commit "$hwc"
    if [ $rc = 1 ] && has '^RS1RTL RESULT run=development verdict=FAIL consistent=no ' && grep -q '^RS1RTL PATH WRONG P8' "$W/T29w.log"; then r29="$r29 w:FAIL-P8"
    else r29="$r29 w:rc=$rc(WRONG) $(printf '%s' "$line" | cut -c1-200)"; fi
  fi
  case $r29 in *WRONG*) bad T29 "$r29" ;; *) good T29 "hw=$hwc bench_design=$dg:$r29 | $(grep -m1 '^RS1RTL PATH WRONG P8' "$W/T29o.log" | cut -c1-200)" ;; esac
fi
if want T11; then
  camp T11 good -- --official
  if [ $rc = 2 ]; then good T11 "rc=$rc $line"; else bad T11 "rc=$rc $line"; fi
fi
finish

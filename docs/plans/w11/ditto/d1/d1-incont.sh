#!/usr/bin/env bash
# W11-DITTO-D1, in-container part (author 2). Runs INSIDE protoemu-hdl:w1-locked from the root of a staged copy of an
# explicit commit (docs/plans/w11/ditto/d1/bm-d1.sh stages it). The staged hw/ is changed in place by the design-ID
# write (tape.md 7; the stage is thrown away).
# usage: bash docs/plans/w11/ditto/d1/d1-incont.sh COMMIT STEP...
#   fresh   the reader's way, on the untouched stage: run-d1.sh copies the sources, writes the ID, builds and runs
#   api     what the image offers: the Cyclesim interface and hardcaml_waveterm's (files into out/d1/api/)
#   ident   the design ID into the staged hw/ (tools/design-id/set_design_id.py); it must be the registry's
#   probe   tools/ditto/dq/probe/names.exe: internal signals of the boundary's Cyclesim; is a named wire readable
#   build   dune build of the query tool, the assembler and freeze-test; the listing of fw/uart/uart_rx.s; the stated
#           bad builds of each tool (dq.ml with "let stub = true" and with "let plant_after_edge = true"; ft.ml with
#           "let stub = true" and with "let plant_no_refuse = true"), each built from a changed copy of the file
#           that is then put back
#   dqtest  tools/ditto/dq/test/test_dq.py on the stub (must be red), on the planted build (must be red) and on the
#           tool (must be green)
#   d1      run-d1.sh --in-place: green; then red with --plant expect, --plant cause, --plant tape and with the
#           planted build of the query tool
#   fttest  tools/ditto/ft/test/test_ft.py on the stub and on the planted build (must be red) and on the tool (must
#           be green); then the calibration script with the seed of the specification's test vector (isa.md 8.16.2
#           item 6; not the seed of record): red on the planted build, green on the tool
#   ftcal=S tools/ditto/ft/calibrate.py with the seed S (64 hex digits) on tape TA: the calibration of record
# Lines "D1CHECK ok|wrong <name> <detail>", last "D1RUN SUMMARY commit=C steps=... ok=N wrong=M verdict=OK|WRONG";
# exit 0 iff wrong=0. Everything it writes for the caller is under out/d1/.
set -uo pipefail
export DUNE_CACHE=disabled
C=${1:?commit}; shift
O=out/d1
mkdir -p "$O/logs" bin
ok=0 wrong=0
chk() { if [ "$1" = ok ]; then ok=$((ok + 1)); else wrong=$((wrong + 1)); fi; echo "D1CHECK $1 $2 ${3:-}"; }
TS() { date -u +%H:%M:%S; }
REG=docs/plans/w7-a3/registry.txt
D1=docs/plans/w11/ditto/d1
ROW=W-04.r19.9O2.3M.p25
TA=docs/plans/w7-a5/r3/set/$ROW/tape.words
WANT_ID=$(grep -v '^#' "$REG" | awk 'NF {print $1; exit}')
STEPS="$*"
has() { local s; for s in $STEPS; do [ "$s" = "$1" ] && return 0; done; return 1; }
FT_SEED=
for s in $STEPS; do case $s in ftcal=*) FT_SEED=${s#ftcal=} ;; esac; done
echo "D1RUN start $(date -u +%FT%TZ) commit=$C steps=$STEPS ocaml=$(ocamlfind ocamlopt -version 2>/dev/null)"
# the last line of a file that starts with a marker
last() { grep "^$1" "$2" 2>/dev/null | tail -1; }

if has fresh; then
  echo "=== D1RUN STEP fresh $(TS)"
  if grep -q '^let value = 0x00000000$' hw/rtl/design_id.ml; then
    mkdir -p .fresh-tmp      # the reader's work copy: under the stage (the container mounts nothing else), unseen by dune
    TMPDIR=$PWD/.fresh-tmp bash "$D1/run-d1.sh" --out "$O/d1-fresh" > "$O/d1-fresh.txt" 2>&1; r=$?
    s=$(last 'D1 SUMMARY' "$O/d1-fresh.txt")
    case "$r $s" in "0 D1 SUMMARY"*"red=none "*"freeze-test=ok; plant=none"*"verdict=PASS") chk ok fresh "$s" ;; *) chk wrong fresh "rc=$r ${s:-$(tail -3 "$O/d1-fresh.txt" | tr '\n' ' ')}" ;; esac
    grep -E '^D1 ' "$O/d1-fresh.txt" | grep -vE '^D1 (WORDS|WALK|NOTE)' | cut -c1-240
    gzip -9 -f "$O/d1-fresh"/table-T?.txt 2>/dev/null
    rm -rf .fresh-tmp
  else chk wrong fresh "the stage's hw/ is not untouched (design_id.ml is not the placeholder): run this step first"; fi
fi

if has api; then
  echo "=== D1RUN STEP api $(TS)"
  mkdir -p "$O/api"
  for p in hardcaml hardcaml_waveterm hardcaml_waveterm.kernel ppx_expect expect_test_helpers_core ppx_inline_test; do
    d=$(ocamlfind query "$p" 2>/dev/null) && echo "API $p $(opam show --field=installed-version "${p%%.*}" 2>/dev/null | tr -d '"') $d" || echo "API $p not found"
  done | tee "$O/api/packages.txt"
  h=$(ocamlfind query hardcaml 2>/dev/null)
  for f in cyclesim.mli cyclesim_intf.ml cyclesim0.mli cyclesim0.ml cyclesim0_intf.ml cyclesim_lookup.mli cyclesim_lookup.ml \
           wave_data.mli wave_format.mli; do [ -f "$h/$f" ] && cp "$h/$f" "$O/api/hardcaml-$f"; done
  w=$(ocamlfind query hardcaml_waveterm 2>/dev/null)
  if [ -n "$w" ]; then
    ( cd "$w/.." && find hardcaml_waveterm -maxdepth 3 \( -name '*.mli' -o -name '*_intf.ml' \) | sort ) > "$O/api/waveterm-files.txt"
    while read -r f; do mkdir -p "$O/api/$(dirname "$f")"; cp "$w/../$f" "$O/api/$f"; done < "$O/api/waveterm-files.txt"
  fi
  n=$(find "$O/api" -type f | wc -l)
  [ "$n" -ge 3 ] && chk ok api "$n files in $O/api" || chk wrong api "only $n files"
fi

if has ident; then
  echo "=== D1RUN STEP ident $(TS)"
  s=$(python3 -I tools/design-id/set_design_id.py hw 2>&1)
  case "$s" in "DESIGN-ID $WANT_ID "*) chk ok design-id "$s" ;; *) chk wrong design-id "set_design_id.py said: ${s:0:200}; registry $WANT_ID" ;; esac
fi

if has probe; then
  echo "=== D1RUN STEP probe $(TS)"
  t0=$(date +%s)
  dune build tools/ditto/dq/probe/names.exe > "$O/logs/dune-probe.txt" 2>&1; r=$?
  [ $r = 0 ] && chk ok probe-build "names.exe in $(( $(date +%s) - t0 )) s" || { chk wrong probe-build "rc=$r"; tail -30 "$O/logs/dune-probe.txt"; }
  if [ $r = 0 ]; then
    ./_build/default/tools/ditto/dq/probe/names.exe > "$O/probe-names.txt" 2> "$O/logs/probe-names.err"; r=$?
    grep -E '^(COUNT|WIRE|NODES|PROBE) ' "$O/probe-names.txt"
    s=$(tail -1 "$O/probe-names.txt")
    [ $r = 0 ] && [ "$s" = "PROBE RESULT PASS" ] && chk ok probe "$s; $(grep -c '^SIG ' "$O/probe-names.txt") SIG lines" || { chk wrong probe "rc=$r $s"; tail -5 "$O/logs/probe-names.err"; }
  fi
fi

badbuilds() {  # badbuilds TOOL SOURCE EXE VARIANT...: bin/TOOL-real.exe, then one bad build per variant; SOURCE put back
  local tool=$1 src=$2 exe=$3 v br; shift 3
  cp "$src" "bin/$tool.ml.orig"; cp "_build/default/$exe" "bin/$tool-real.exe"
  for v in "$@"; do
    sed "s/^let $v = false\$/let $v = true/" "bin/$tool.ml.orig" > "$src"
    if cmp -s "bin/$tool.ml.orig" "$src"; then chk wrong "bad-build-$tool-$v" "the line 'let $v = false' was not found"; continue; fi
    dune build "$exe" > "$O/logs/dune-$tool-$v.txt" 2>&1; br=$?
    if [ $br = 0 ] && cp "_build/default/$exe" "bin/$tool-$v.exe"; then chk ok "bad-build-$tool-$v" "bin/$tool-$v.exe"
    else chk wrong "bad-build-$tool-$v" "rc=$br"; head -30 "$O/logs/dune-$tool-$v.txt"; fi
  done
  cp "bin/$tool.ml.orig" "$src"
  dune build "$exe" > "$O/logs/dune-$tool-rebuild.txt" 2>&1; br=$?
  if [ $br = 0 ] && cmp -s "bin/$tool.ml.orig" "$src"; then
    chk ok "rebuild-$tool" "$src put back and rebuilt (executable equal to the first build: $(cmp -s "_build/default/$exe" "bin/$tool-real.exe" && echo yes || echo no))"
  else chk wrong "rebuild-$tool" "rc=$br, or $src is not the committed file"; fi
}
if has build; then
  echo "=== D1RUN STEP build $(TS)"
  TARGETS="tools/ditto/dq/dq_cli.exe tools/asm/pasm.exe tools/ditto/ft/ft_cli.exe"
  t0=$(date +%s)
  # shellcheck disable=SC2086
  dune build $TARGETS > "$O/logs/dune-build.txt" 2>&1; r=$?
  if [ $r = 0 ]; then chk ok build "$TARGETS in $(( $(date +%s) - t0 )) s"
  else chk wrong build "rc=$r"; grep -v '^ *$' "$O/logs/dune-build.txt" | head -60; fi
  if [ $r = 0 ]; then
    ./_build/default/tools/asm/pasm.exe fw/uart/uart_rx.s > "$O/logs/pasm.txt" 2>&1; pr=$?
    [ $pr = 0 ] && [ -s fw/uart/uart_rx.lst ] && chk ok listing "fw/uart/uart_rx.lst $(grep -c -v '^;' fw/uart/uart_rx.lst) words" || chk wrong listing "pasm rc=$pr"
    badbuilds dq tools/ditto/dq/dq.ml tools/ditto/dq/dq_cli.exe stub plant_after_edge
    badbuilds ft tools/ditto/ft/ft.ml tools/ditto/ft/ft_cli.exe stub plant_no_refuse
  fi
fi

if has dqtest; then
  echo "=== D1RUN STEP dqtest $(TS)"
  for v in stub plant_after_edge; do
    python3 -I tools/ditto/dq/test/test_dq.py --dq "bin/dq-$v.exe" --tmp "$O/dqtest-tmp-$v" > "$O/dqtest-red-$v.txt" 2>&1; r=$?
    s=$(last 'DQTEST SUMMARY' "$O/dqtest-red-$v.txt")
    grep '^DQTEST FAIL' "$O/dqtest-red-$v.txt" | cut -c1-200 | head -40
    case "$r $s" in "1 DQTEST SUMMARY"*" fail=0 "*) chk wrong "dqtest-red-$v" "rc=$r $s" ;; "1 DQTEST SUMMARY"*) chk ok "dqtest-red-$v" "red on the stated bad build: $s" ;; *) chk wrong "dqtest-red-$v" "rc=$r ${s:-$(tail -2 "$O/dqtest-red-$v.txt" | tr '\n' ' ')}" ;; esac
  done
  t0=$(date +%s)
  python3 -I tools/ditto/dq/test/test_dq.py --dq bin/dq-real.exe --tmp "$O/dqtest-tmp" > "$O/dqtest-green.txt" 2>&1; r=$?
  s=$(last 'DQTEST SUMMARY' "$O/dqtest-green.txt")
  grep '^DQTEST FAIL' "$O/dqtest-green.txt" | cut -c1-400
  case "$r $s" in "0 DQTEST SUMMARY"*" fail=0 "*) chk ok dqtest-green "$s ($(( $(date +%s) - t0 )) s)" ;; *) chk wrong dqtest-green "rc=$r ${s:-$(tail -4 "$O/dqtest-green.txt" | tr '\n' ' ')}" ;; esac
  rm -rf "$O"/dqtest-tmp*
fi

d1run() {  # d1run NAME WANT_RC WANT_VERDICT_REGEX ARGS...
  local name=$1 wrc=$2 wre=$3; shift 3
  bash "$D1/run-d1.sh" --in-place --out "$O/$name" "$@" > "$O/$name.txt" 2>&1; local r=$?
  local s; s=$(last 'D1 SUMMARY' "$O/$name.txt")
  if [ "$r" = "$wrc" ] && grep -qE "$wre" <<< "$s"; then chk ok "$name" "rc=$r $s"; else chk wrong "$name" "rc=$r (want $wrc, /$wre/) ${s:-$(tail -3 "$O/$name.txt" | tr '\n' ' ')}"; fi
}
if has d1; then
  echo "=== D1RUN STEP d1 $(TS)"
  d1run d1-green 0 'red=none .*freeze-test=ok; plant=none.*verdict=PASS$'
  grep -E '^D1 (WORDS|WALK|CMP)|^(cycle|ext|core0)' "$O/d1-green.txt" | cut -c1-200
  d1run d1-red-expect 1 'red=expect-walk .*plant=expect.*verdict=RED$' --plant expect
  d1run d1-red-cause 1 'red=cause-14,cause-14-tape .*plant=cause.*verdict=RED$' --plant cause
  d1run d1-red-tape 1 'red=none .*freeze-test=RED; plant=tape.*verdict=RED$' --plant tape
  d1run d1-red-tool 1 'red=.*expect-.*verdict=RED$' --dq "$PWD/bin/dq-plant_after_edge.exe"
  # keep the fetched directory small: the two long tables are gzipped, the red runs keep only their check output
  for d in d1-green d1-red-expect d1-red-cause d1-red-tape d1-red-tool; do
    [ -d "$O/$d" ] || continue
    gzip -9 -f "$O/$d"/table-T?.txt 2>/dev/null
    [ "$d" = d1-green ] || find "$O/$d" -type f ! -name 'check.txt' ! -name 'cause-*.txt' ! -name 'control.txt' ! -name 'EXPECT-planted.txt' ! -name 'freeze-test*.txt' -delete
  done
fi

if has fttest; then
  echo "=== D1RUN STEP fttest $(TS)"
  for v in stub plant_no_refuse; do
    python3 -I tools/ditto/ft/test/test_ft.py --ft "bin/ft-$v.exe" --work "fttest-work-$v" > "$O/fttest-red-$v.txt" 2>&1; r=$?
    s=$(last 'FTTEST SUMMARY' "$O/fttest-red-$v.txt")
    grep '^FTTEST FAIL' "$O/fttest-red-$v.txt" | cut -c1-220 | head -30
    case "$r $s" in "1 FTTEST SUMMARY"*" fail=0 "*) chk wrong "fttest-red-$v" "rc=$r $s" ;; "1 FTTEST SUMMARY"*) chk ok "fttest-red-$v" "red on the stated bad build: $s" ;; *) chk wrong "fttest-red-$v" "rc=$r ${s:-$(tail -2 "$O/fttest-red-$v.txt" | tr '\n' ' ')}" ;; esac
  done
  t0=$(date +%s)
  python3 -I tools/ditto/ft/test/test_ft.py --ft bin/ft-real.exe --work fttest-work --keep "$O/fttest-gen" > "$O/fttest-green.txt" 2>&1; r=$?
  s=$(last 'FTTEST SUMMARY' "$O/fttest-green.txt")
  grep '^FTTEST FAIL' "$O/fttest-green.txt" | cut -c1-500
  case "$r $s" in "0 FTTEST SUMMARY"*" fail=0 "*) chk ok fttest-green "$s ($(( $(date +%s) - t0 )) s)" ;; *) chk wrong fttest-green "rc=$r ${s:-$(tail -4 "$O/fttest-green.txt" | tr '\n' ' ')}" ;; esac
  # the calibration script itself, with the seed of the specification's test vector
  VS=6734935963eb111f83dda48fcda1e8b1808085e591b8cd7f50a9f9f7b55552dc
  python3 -I tools/ditto/ft/calibrate.py --seed $VS --tape "$TA" --registry "$REG" --ft bin/ft-plant_no_refuse.exe --out "$O/ftcal-red-plant" --work ftcal-work > "$O/ftcal-red-plant.txt" 2>&1; r=$?
  s=$(last 'FTCAL SUMMARY' "$O/ftcal-red-plant.txt")
  case "$r $s" in "1 FTCAL SUMMARY"*"refused=RED"*"verdict=RED") chk ok ftcal-red-plant "red on the build that does not refuse: $s" ;; *) chk wrong ftcal-red-plant "rc=$r ${s:-$(tail -3 "$O/ftcal-red-plant.txt" | tr '\n' ' ')}" ;; esac
  python3 -I tools/ditto/ft/calibrate.py --seed $VS --tape "$TA" --registry "$REG" --ft bin/ft-real.exe --out "$O/ftcal-vector-seed" --work ftcal-work > "$O/ftcal-vector-seed.txt" 2>&1; r=$?
  s=$(last 'FTCAL SUMMARY' "$O/ftcal-vector-seed.txt")
  grep -E '^FTCAL ' "$O/ftcal-vector-seed.txt" | cut -c1-300
  case "$r $s" in "0 FTCAL SUMMARY"*"verdict=PASS") chk ok ftcal-vector-seed "$s" ;; *) chk wrong ftcal-vector-seed "rc=$r ${s:-$(tail -3 "$O/ftcal-vector-seed.txt" | tr '\n' ' ')}" ;; esac
fi

if [ -n "$FT_SEED" ]; then
  echo "=== D1RUN STEP ftcal $(TS)"
  python3 -I tools/ditto/ft/calibrate.py --seed "$FT_SEED" --tape "$TA" --registry "$REG" --ft bin/ft-real.exe --out "$O/ftcal" --work ftcal-work > "$O/ftcal.txt" 2>&1; r=$?
  s=$(last 'FTCAL SUMMARY' "$O/ftcal.txt")
  grep -E '^FTCAL ' "$O/ftcal.txt" | cut -c1-300
  case "$r $s" in "0 FTCAL SUMMARY"*"verdict=PASS") chk ok ftcal "$s" ;; *) chk wrong ftcal "rc=$r ${s:-$(tail -4 "$O/ftcal.txt" | tr '\n' ' ')}" ;; esac
fi

v=OK; [ "$wrong" -eq 0 ] || v=WRONG
echo "D1RUN SUMMARY commit=$C steps=$(echo $STEPS | tr ' ' ',') ok=$ok wrong=$wrong verdict=$v"
[ "$wrong" -eq 0 ]

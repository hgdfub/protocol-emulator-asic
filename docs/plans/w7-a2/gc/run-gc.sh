#!/bin/bash
# W7-A2 G-C on the RTL, in-image runner (protoemu-judge:w3, through env/remote/bm-run.sh; see bm-gc.sh). Role 乙;
# docs/plans/w7-a2/README.md.
# usage: bash docs/plans/w7-a2/gc/run-gc.sh COMMIT STEP...
#   offline        tests/test_gc.py on gc/ (must pass) and on tests/stubs (must fail)
#   list:FILE      every row of FILE (gc/lists/*.txt: 'KEY RUN [--want pass|red:J] [--mut-fw ID] [--mut-cfg K]
#                  [--tlow-ns N]'): gc_prep -> one Icarus simulation (gc_tests.py) -> gc_judge; a 'GC run=...' line each
#   gate           gcsum.py over the rows of every list: step of this invocation -> 'GC SUMMARY ...'; then the v1:277
#                  calibration: the same gate with one planted skip (the first row) must say verdict=FAIL skip=1
#                  W7-A1d: burst-only rows (lists/burst.txt) are judged by the burst check (gcburst.py), the receipt
#                  goes to out/gc/receipt.tsv, and the first listed burst row planted red (--plant-burst-red) must
#                  make the gate red; offline also runs tests/test_burstset.py and tests/test_burst.py
#                  W7-N2: then gcsum --verify-line logs/gate.txt --verify-receipt receipt.tsv (CHECK verify-line)
#   marg           H0 with the four W7-A1 marginal rows (test/host/marginal.py, hostmarg.py) and the two late rows of
#                  README §6 (marglate.py), at each clock of GC_MARG_PERIODS (default "20 25"; W7-A1c): HOSTMARG and
#                  GCLATE summary lines must be verdict=OK and name that clock
# W7-N2: GC_VIEW=PATH GC_VIEW_SHA=SHA256 GC_VIEW_ID=ID select the chip view (CHIP_V of every simulation; default the W6
# P view of pin 73915844); CHECK pview-sha checks it, CHECK sim-view (once per build) checks the compiled source list.
# Prints 'CHECK ok|wrong NAME: ...' per check and 'GCRUN SUMMARY ok=N wrong=M'; exit 1 if wrong > 0.
# Outputs: out/gc (fetched: logs, verdicts, small results), big/gc (sim builds, dumps; stays on the build machine).
set -u
commit=$1; shift
ROOT=$(pwd)
GC=$ROOT/docs/plans/w7-a2/gc
export PYTHONDONTWRITEBYTECODE=1 HOST_REPO=$ROOT
export PYTHONPATH=$ROOT/test/vendor/cocotbext-i2c:$ROOT/probe/judges/i2c-defect:$GC:$ROOT/test/host${PYTHONPATH:+:$PYTHONPATH}
OUT=$ROOT/out/gc BIG=$ROOT/big/gc
rm -rf "$OUT" "$BIG"; mkdir -p "$OUT/logs" "$OUT/runs" "$BIG/runs" "$BIG/build"
export GC_STIM_CACHE=$BIG/stimcache
TS() { date -u '+%Y-%m-%dT%H:%M:%SZ'; }
ok=0; wrong=0
chk() { if [ "$1" = ok ]; then ok=$((ok + 1)); else wrong=$((wrong + 1)); fi; echo "CHECK $1 $2: $3"; }
echo "== W7-A2 G-C on the RTL, commit $commit, steps $*, start $(TS)"
echo "env: $(iverilog -V 2>&1 | head -1) | cocotb $(cocotb-config --version 2>&1) | $(python3 --version 2>&1) | $(nproc) CPUs | $(sigrok-cli --version 2>&1 | head -1)"
# W7-N2: the chip view is a parameter. GC_VIEW (repo-relative path), GC_VIEW_SHA (its sha256, required with GC_VIEW)
# and GC_VIEW_ID (its design ID, for marg); unset = the W6 P view of pin 73915844 (docs/plans/w6-f3pre/P, frozen).
PVIEW=${GC_VIEW:-docs/plans/w6-f3pre/P/protoemu_chip.v}
PVIEW_SHA=${GC_VIEW_SHA-748143bac9a76057481cc7e4c78d000dc291d865780a8805a327e05bba135622}
PVIEW_ID=${GC_VIEW_ID:-0x25F40EC8}
[ -z "${GC_VIEW:-}" ] || [ -n "${GC_VIEW_SHA:-}" ] || PVIEW_SHA="(GC_VIEW_SHA not given)"
[ -z "${GC_VIEW:-}" ] || [ -n "${GC_VIEW_ID:-}" ] || chk wrong view-id "GC_VIEW $GC_VIEW without GC_VIEW_ID"
echo "view: $PVIEW sha256 $PVIEW_SHA design ID $PVIEW_ID (CHIP_V of every simulation)"
s=$(sha256sum "$PVIEW" | cut -c1-64)
[ "$s" = "$PVIEW_SHA" ] && chk ok pview-sha "$PVIEW $s" || chk wrong pview-sha "$PVIEW $s, expected $PVIEW_SHA"
for f in "$GC"/*.py "$GC"/Makefile test/host/tb_host.v test/host/delays.py test/host/hostdrv.py test/host/adapter.py fw/host/hostif.py; do
  echo "sha256 $(sha256sum "$f")"
done
dune build tools/asm/pasm.exe 2>&1 | tail -5; echo "dune exit=${PIPESTATUS[0]}"

# sim DIR PERIOD MAXCYC WALL [ENV...]: one simulation of gc_tests.py into DIR
sim() {
  local d=$1 per=$2 mc=$3 wl=$4; shift 4
  local t0; t0=$(date +%s)
  ( cd "$GC" && env "$@" GC_OUT="$d" COCOTB_RESULTS_FILE="$d/results.xml" timeout -k 30 "$wl" \
      make -s REPO="$ROOT" PERIOD_NS="$per" SIM_BUILD="$BIG/build/icarus-p$per" CHIP_V="$ROOT/$PVIEW" \
      COCOTB_PLUSARGS="+maxcyc=$mc +dumpvcd=$d/pins.vcd" ) < /dev/null > "$d/sim.log" 2>&1
  SIMRC=$? SIMWALL=$(( $(date +%s) - t0 ))
  viewchk "$per"
}
# W7-N2: once per build, the chip file the simulation was compiled from (the source list Icarus writes into sim.vvp,
# ':file_names') must be the selected view and no other protoemu_chip.v
VIEWCHKED=" "
viewchk() {
  case "$VIEWCHKED" in *" $1 "*) return;; esac
  VIEWCHKED="$VIEWCHKED$1 "
  local v=$BIG/build/icarus-p$1/sim.vvp c
  [ -f "$v" ] || { chk wrong sim-view "p$1: no compiled file $v"; return; }
  c=$(grep -o '"[^"]*protoemu_chip\.v";' "$v" | sort -u | tr '\n' ' ')
  [ "$c" = "\"$ROOT/$PVIEW\"; " ] && chk ok sim-view "p$1: compiled from $PVIEW only" || chk wrong sim-view "p$1: compiled from ${c:-no chip file}, selected $PVIEW"
}

ALLLISTS=()
has() { for x in "${STEPS[@]}"; do [ "$x" = "$1" ] && return 0; done; return 1; }
STEPS=("$@")

if has offline; then
  echo "== offline ($(TS))"
  python3 "$GC/tests/test_gc.py" > "$OUT/logs/test_gc.txt" 2>&1; r=$?
  [ $r = 0 ] && chk ok gc-offline "$(tail -1 "$OUT/logs/test_gc.txt")" || chk wrong gc-offline "rc=$r $(tail -1 "$OUT/logs/test_gc.txt")"
  python3 "$GC/tests/test_gc_period.py" > "$OUT/logs/test_gc_period.txt" 2>&1; r=$?      # W7-A1c
  [ $r = 0 ] && chk ok gc-period-offline "$(tail -1 "$OUT/logs/test_gc_period.txt")" || chk wrong gc-period-offline "rc=$r $(tail -1 "$OUT/logs/test_gc_period.txt")"
  for t in test_burstset test_burst; do                                                       # W7-A1d
    python3 "$GC/tests/$t.py" > "$OUT/logs/$t.txt" 2>&1; r=$?
    [ $r = 0 ] && chk ok "$t" "$(tail -1 "$OUT/logs/$t.txt")" || chk wrong "$t" "rc=$r $(tail -1 "$OUT/logs/$t.txt")"
  done
  GC_IMPL=$GC/tests/stubs python3 "$GC/tests/test_gc.py" > "$OUT/logs/test_gc-stubs.txt" 2>&1; r=$?
  s=$(tail -1 "$OUT/logs/test_gc-stubs.txt")
  case "$r $s" in "1 GC-OFFLINE SUMMARY"*"fail=0"*) chk wrong gc-offline-red "rc=$r $s";;
    "1 GC-OFFLINE SUMMARY"*) chk ok gc-offline-red "$s";; *) chk wrong gc-offline-red "rc=$r $s";; esac
fi

for st in "${STEPS[@]}"; do
  case $st in list:*) ;; *) continue;; esac
  L=${st#list:}
  ALLLISTS+=("$L")
  echo "== rows of $L ($(TS))"
  while read -r key run rest; do
    case "$key" in ""|\#*) continue;; esac
    d=$BIG/runs/$key o=$OUT/runs/$key
    rm -rf "$d" "$o"; mkdir -p "$d" "$o"
    want=pass; prep=()
    set -- $rest
    while [ $# -gt 0 ]; do
      case $1 in --want) want=$2; shift 2;; --mut-fw|--mut-cfg|--tlow-ns) prep+=("$1" "$2"); shift 2;; *) echo "bad option $1 in $L"; shift;; esac
    done
    python3 "$GC/gc_prep.py" --case "$run" --out "$d" "${prep[@]}" < /dev/null > "$d/prep.log" 2>&1
    p=$(grep -h '^GCPREP' "$d/prep.log" | tail -1); cp "$d/prep.log" "$o/"
    if [ -f "$d/plan.json" ]; then
      per=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['clk'])" "$d/plan.json")
      bnd=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['bound'] + 300000)" "$d/plan.json")
      sim "$d" "$per" "$bnd" $((bnd / 1500 + 900)) GC_MODE=case GC_PLAN="$d/plan.json"
      s=$(grep -h '^GCSIM' "$d/sim.log" | tail -1)
      echo "  sim $key rc=$SIMRC wall_s=$SIMWALL ${s:-no GCSIM line} $(grep -h 'HOSTTB BOUND' "$d/sim.log" | head -1)"
      python3 "$GC/gc_judge.py" --dir "$d" --want "$want" < /dev/null > "$d/judge.log" 2>&1
      v=$(grep -h '^GC run=' "$d/judge.log" | tail -1)
      echo "${v:-GC run=$run key=$key verdict=FAIL as_wanted=NO reason=no judge line: $(tail -2 "$d/judge.log" | tr '\n' ' ')} sim_wall_s=$SIMWALL"
      for f in verdict.json result.json plan.json judge.log cfg.json; do [ -f "$d/$f" ] && cp "$d/$f" "$o/"; done
      tail -40 "$d/sim.log" > "$o/sim-tail.log"
      # the judge view is kept for a red row and, W7-A1d, for every burst-only row (the burst check reads uart_tx)
      { ! grep -q 'as_wanted=yes' "$d/judge.log" || grep -q "^$key " "$GC/lists/burst.txt"; } && \
        { [ -f "$d/judge.vcd" ] && gzip -c "$d/judge.vcd" > "$o/judge.vcd.gz"; }
    else
      echo "GC run=$run key=$key verdict=FAIL as_wanted=NO reason=prep: ${p:-no GCPREP line}"
    fi
    rm -f "$d/pins.vcd"
  done < "$GC/$L"
done

if has gate; then
  echo "== gate ($(TS))"
  cat "${ALLLISTS[@]/#/$GC/}" > "$OUT/all-rows.txt" 2>/dev/null
  python3 "$GC/gcsum.py" --list "$OUT/all-rows.txt" --runs "$OUT/runs" --receipt "$OUT/receipt.tsv" > "$OUT/logs/gate.txt" 2>&1; r=$?
  v=$(grep '^GC SUMMARY' "$OUT/logs/gate.txt" | head -1); echo "$v"
  [ $r = 0 ] && chk ok gate "$v" || chk wrong gate "rc=$r ${v:-no summary}"
  # W7-N2 MAIN-NOTE-20261208 (rulings W7-47, W7-51): the kept line (logs/gate.txt) and receipt.tsv must equal the
  # gate's recomputation from the same inputs; judged on the GC VERIFY line itself, so a red gate with a faithful
  # record still gives 'CHECK ok verify-line'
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
  # W7-A1d: a burst-only row planted red (gcsum --plant-burst-red: one stated bad input on the first listed burst row)
  fb=$(awk '!/^[[:space:]]*(#|$)/ {print $1}' "$OUT/all-rows.txt" | while read -r k; do grep -q "^$k " "$GC/lists/burst.txt" && { echo "$k"; break; }; done)
  if [ -n "$fb" ] && [ -d "$OUT/runs/$fb" ]; then
    python3 "$GC/gcsum.py" --list "$OUT/all-rows.txt" --runs "$OUT/runs" --plant-burst-red "$fb" > "$OUT/logs/gate-plant-burst.txt" 2>&1; r=$?
    v=$(grep '^GC SUMMARY' "$OUT/logs/gate-plant-burst.txt" | head -1); echo "$v"
    case "$r $v" in "1 GC SUMMARY"*"verdict=FAIL"*"planted_burst_red=$fb"*"fails="*"$fb"*) chk ok burst-red-calibration "$v";;
      *) chk wrong burst-red-calibration "rc=$r ${v:-no summary}";; esac
  fi
fi

if has marg; then
  # W7-A1c: at each clock of GC_MARG_PERIODS (default "20 25"); the host runs at T = that clock. Seeds: 25 ns the
  # W7-A2 seed 20261206 (gcplan.GC_SEED); 20 ns 20261207, the first seed from 20261206 up that all six rows accept
  # at 20 ns (20261206 is refused by the race guard for tio_in and early_in there; docs/plans/w7-a1c/README.md)
  for per in ${GC_MARG_PERIODS:-20 25}; do
    case $per in 20) mseed=20261207;; 25) mseed=20261206;; *) chk wrong marg-period "period $per"; continue;; esac
    echo "== host timing rows: 4 W7-A1 rows + 2 late rows, H0, Icarus, T = $per ns, seed $mseed ($(TS))"
    for row in tio_in tio_out early_in early_out late_in late_out; do
      d=$BIG/marg/p$per-$row; mkdir -p "$d"
      sim "$d" "$per" 3000000 3600 GC_MODE=marg GC_ROW="$row" HOST_SEED="$mseed" HOST_H0="$ROOT/test/host/H0.txt" \
        HOST_DESIGN_ID="$PVIEW_ID" HOST_VIEW="$PVIEW" HOST_VIEW_SHA="$PVIEW_SHA"
      grep -h '^HOSTCLOCK\|^HOSTDELAY\|^H0 SUMMARY' "$d/sim.log" | cut -c1-300
      cp "$d/result.json" "$OUT/logs/marg-p$per-$row-result.json" 2>/dev/null; cp "$d/sim.log" "$OUT/logs/marg-p$per-$row-sim.log"
      rm -f "$d/pins.vcd"
    done
    M=$OUT/logs P=marg-p$per
    python3 test/host/hostmarg.py --h0 test/host/H0.txt tio_in=$M/$P-tio_in-result.json tio_out=$M/$P-tio_out-result.json \
      early_in=$M/$P-early_in-result.json early_out=$M/$P-early_out-result.json > "$M/hostmarg-p$per.txt" 2>&1; r=$?
    v=$(grep '^HOSTMARG SUMMARY' "$M/hostmarg-p$per.txt" | head -1); echo "$v"
    case "$r $v" in "0 HOSTMARG SUMMARY seed=$mseed T_ns=$per.0 "*"verdict=OK"*) chk ok "hostmarg-p$per" "$v";;
      *) chk wrong "hostmarg-p$per" "rc=$r ${v:-$(tail -2 "$M/hostmarg-p$per.txt")}";; esac
    python3 "$GC/marglate.py" --h0 test/host/H0.txt late_in=$M/$P-late_in-result.json late_out=$M/$P-late_out-result.json \
      > "$M/marglate-p$per.txt" 2>&1; r=$?
    v=$(grep '^GCLATE SUMMARY' "$M/marglate-p$per.txt" | head -1); echo "$v"
    case "$r $v" in "0 GCLATE SUMMARY seed=$mseed T_ns=$per.0 "*"verdict=OK"*) chk ok "marglate-p$per" "$v";;
      *) chk wrong "marglate-p$per" "rc=$r ${v:-$(tail -2 "$M/marglate-p$per.txt")}";; esac
  done
fi
echo "GCRUN SUMMARY ok=$ok wrong=$wrong commit=$commit end $(TS)"
[ $wrong = 0 ]

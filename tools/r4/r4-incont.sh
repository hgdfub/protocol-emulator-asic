#!/bin/bash
# W11-R4 in-container runner: gate-level runs with one flip-flop upset (docs/plans/w11/r4/PLAN.md), in
# protoemu-judge:w3 under env/remote/bm-run.sh, from the root of a git-archive stage (launcher tools/r4/r4-bm.sh,
# which also places gl/netlist.v and gl/pdk/ in the stage). The frozen gate-level bench docs/plans/w9/gl/ is used
# unchanged: its runner for the fault-free flow, its Makefile and tb_gl.v for every run; the injector is a second
# top-level module compiled beside tb_gl.v (TB_V with two files, '-s r4_inj' through the COMPILE_ARGS environment
# variable, to which the frozen Makefile appends its own).
# usage: R4RUN=<bm-run name> R4_NETLIST_SHA=<sha256> bash tools/r4/r4-incont.sh COMMIT RUNS STEP...
#   RUNS   run list (TSV: name row mode site cycle expect note; tools/r4/r4check.py)
#   frozen   the frozen runner gl-incont.sh (env tools elab rows) on the two rows; each row's result must equal the
#            frozen fault-free result in git (r4check.py frozen: pads per cycle, tape words, host frames, result,
#            judge line, replay line with 0 mismatches)
#   tools    instead of 'frozen': the frozen runner's env and tools steps only (pins, P view, replay tool)
#   r4env    the candidate files at their sha256; flops.tsv regenerated from the netlist, byte for byte; the injector
#            generated in both forms
#   bind     the binding check of all flip-flops, both forms (r4_bind); the form used is 'port' if it passes for
#            every flip-flop, else 'net' if that one does, else the step is wrong and no run is made
#   runs     every line of RUNS: prep and spec as the frozen runner, one simulation with the injector, frames, the
#            row's judge, r4classify.py extract; then classify against the row's reference run (the run of the list
#            with mode off, or R4_REF_DIR/<row>/ if the list has none); MECHANICAL runs are run again once, unchanged
#            (not a flip-flop whose state is X in its cycle: that cannot change). A line with expect 'reserve' runs
#            only if a seeded line ('-' or an earlier reserve) of its row ended MECHANICAL, one reserve for each.
#   controls r4check.py controls on RUNS (the expectations of the control list)
# The runner does not stop at the first failing run (a faulted run may fail any step: that is the result); every
# check is counted: lines 'R4CHECK-RUN ok|wrong <name>: ...', 'R4COST <run> <step> wall_s=..', 'R4RUN ...' (one per
# run), last 'R4RUN SUMMARY ok=N wrong=M ...'; exit 0 only when wrong = 0.
set -uo pipefail
commit=$1 RUNS=$2; shift 2
STEPS=" $* "
export PYTHONDONTWRITEBYTECODE=1 DUNE_CACHE=disabled
ROOT=$(pwd)
GL=$ROOT/docs/plans/w9/gl
GC=$ROOT/docs/plans/w7-a2/gc
UG=$ROOT/docs/plans/w9/u/usbgc
R4=$ROOT/tools/r4
PK=$ROOT/docs/plans/w11/r4
export HOST_REPO=$ROOT
export PYTHONPATH=$ROOT/test/vendor/cocotbext-i2c:$ROOT/probe/judges/i2c-defect:$GL:$ROOT/test/rec:$GC:$UG:$ROOT/test/host${PYTHONPATH:+:$PYTHONPATH}
TS() { date -u '+%Y-%m-%dT%H:%M:%SZ'; }
O=$ROOT/out/r4; BIG=$ROOT/big/r4
NL=$ROOT/gl/netlist.v PDKV=$ROOT/gl/pdk
REG=docs/plans/w7-a3/registry.txt
X=_build/default/tools/ditto/rtl/ditto_rtl_cli.exe
CAND=$PK/candidates
rm -rf "$O" "$BIG"; mkdir -p "$O/logs" "$O/runs" "$BIG/run"
ok=0 wrong=0
chk() { if [ "$1" = ok ]; then ok=$((ok + 1)); else wrong=$((wrong + 1)); fi; echo "R4CHECK-RUN $1 $2: $3" | tee -a "$O/logs/checks.txt"; }
has() { case "$STEPS" in *" $1 "*) return 0;; esac; return 1; }
now() { date +%s.%N; }
cost() { echo "R4COST $1 $2 wall_s=$(python3 -I -c "import sys; print(round(float(sys.argv[2]) - float(sys.argv[1]), 1))" "$3" "$(now)")"; }
jget() { python3 -I -c "import json,sys; print(json.load(open(sys.argv[1])).get(sys.argv[2]))" "$1" "$2"; }
T00=$(now)
echo "=== R4RUN start $(TS) commit $commit run ${R4RUN:-} runs $RUNS steps$STEPS; $(nproc) CPUs; $(iverilog -V 2>&1 | head -1); cocotb $(cocotb-config --version 2>&1)"
grep -E '^(MemTotal|MemAvailable)' /proc/meminfo

if has frozen || has tools; then
  st="env tools"; has frozen && st="env tools elab rows"
  echo "=== R4RUN STEP frozen flow ($st) $(TS)"
  t0=$(now)
  # shellcheck disable=SC2086
  GLRUN=${R4RUN:-} GL_NETLIST_RECORD=w10-harden GL_NETLIST_SHA=${R4_NETLIST_SHA:-} bash "$GL/gl-incont.sh" "$commit" \
    "$PK/rows-gl.txt" $st > "$O/logs/frozen-flow.txt" 2>&1; r=$?
  cost - frozen-flow "$t0"
  grep -E '^(GLCHECK|GLCOST|GLSPEED|GLROW|GLRUN SUMMARY|GC run=)' "$O/logs/frozen-flow.txt" | cut -c1-420
  s=$(grep -h '^GLRUN SUMMARY' "$O/logs/frozen-flow.txt" | tail -1)
  [ $r = 0 ] && [[ $s == "GLRUN SUMMARY ok="*" wrong=0 "* ]] && chk ok frozen-flow "$s" || chk wrong frozen-flow "rc=$r ${s:-no GLRUN SUMMARY line}"
  if has frozen; then
    while IFS=$'\t' read -r row key fdir; do
      case $row in ''|'#'*) continue;; esac
      n=$ROOT/out/gl/runs/$key
      mkdir -p "$O/frozen/$key"
      cp -r "$n/." "$O/frozen/$key/" 2>/dev/null; rm -f "$O/frozen/$key/judge.vcd.gz"
      m=$(python3 -I "$R4/r4check.py" frozen "$n" "$ROOT/$fdir" 2>&1) && chk ok "frozen-$row" "$m" || chk wrong "frozen-$row" "$m"
    done < "$PK/rows-frozen.tsv"
  fi
fi

if has r4env; then
  echo "=== R4RUN STEP r4env $(TS)"
  m=$(cd "$CAND" && sha256sum -c SHA256SUMS 2>&1 | tr '\n' ' ') && chk ok candidates "$m" || chk wrong candidates "$m"
  t0=$(now)
  m=$(python3 -I "$R4/r4flops.py" flops --netlist "$NL" --pview docs/plans/w7-a3/P/protoemu_chip.v --out "$BIG/flops.tsv" 2>&1 | tail -1)
  cmp -s "$BIG/flops.tsv" "$CAND/flops.tsv" && chk ok flops-regenerated "flops.tsv regenerated from the staged netlist and the P view = candidates/flops.tsv: $m" \
    || chk wrong flops-regenerated "the regenerated flops.tsv differs from candidates/flops.tsv: $m"
  cost - flops "$t0"
  for form in port net; do
    m=$(python3 -I "$R4/r4gen.py" --flops "$CAND/flops.tsv" --form "$form" --out "$BIG/r4_inj.$form.v" 2>&1) \
      && chk ok "gen-$form" "$m" || chk wrong "gen-$form" "$m"
  done
fi

FORM=
if has bind; then
  echo "=== R4RUN STEP bind $(TS)"
  for form in port net; do
    t0=$(now)
    iverilog -g2012 -DGL_TEST -DFUNCTIONAL -DSIM -DPERIOD_NS=20 -s tb_host -s r4_inj -s r4_bind -o "$BIG/bind-$form.vvp" \
      "$PDKV/sg13cmos5l_stdcell.v" "$PDKV/sg13cmos5l_udp.v" test/models/RM_IHPSG13_1P_core_behavioral_bm_bist.v \
      test/models/RM_IHPSG13_1P_256x16_c2_bm_bist.v test/models/RM_IHPSG13_1P_512x16_c2_bm_bist.v "$NL" "$GL/tb_gl.v" \
      "$BIG/r4_inj.$form.v" > "$O/logs/bind-$form.txt" 2>&1; r=$?
    cost - "bind-compile-$form" "$t0"
    if [ $r = 0 ]; then
      t0=$(now)
      ( cd "$BIG" && timeout 900 vvp -N "$BIG/bind-$form.vvp" "+pins=$BIG/bind-$form.pins" "+r4out=$BIG/bind-$form.inj" ) >> "$O/logs/bind-$form.txt" 2>&1; r=$?
      cost - "bind-run-$form" "$t0"
    fi
    b=$(grep -h '^R4BIND form=' "$O/logs/bind-$form.txt" | tail -1)
    grep -h '^R4BIND bad' "$O/logs/bind-$form.txt" | head -5 | cut -c1-300
    if [ $r = 0 ] && [[ $b == "R4BIND form=$form sites=3129 good=3129 bad=0 "* ]]; then
      echo "R4BIND-RESULT $form passes: $b"; [ -n "$FORM" ] || FORM=$form
    else echo "R4BIND-RESULT $form does NOT pass: rc=$r ${b:-no R4BIND line: $(tail -3 "$O/logs/bind-$form.txt" | tr '\n' ' ' | cut -c1-400)}"; fi
    rm -f "$BIG/bind-$form.vvp" "$BIG/bind-$form.pins"
  done
  [ -n "$FORM" ] && chk ok bind "all 3129 flip-flops bind; form used: $FORM" || chk wrong bind "no form passes the binding check: no run is made"
  echo "${FORM:-none}" > "$O/logs/form.txt"
else
  FORM=${R4_FORM:-}
fi

sim_one() { # sim_one NAME ROW MODE SITE CYC ATTEMPT: one run; outputs in $BIG/run/NAME and $O/runs/NAME
  local name=$1 row=$2 mode=$3 site=$4 cyc=$5 key d o per mc kt snap rend m plus t0
  key=$(awk -F'\t' -v r="$row" '$1 == r {print $2}' "$CAND/rows.tsv")
  rend=$(awk -F'\t' '!/^#/ {print $7}' "$CAND/$(awk -F'\t' -v r="$row" '$1 == r {print $3}' "$CAND/rows.tsv")")
  d=$BIG/run/$name; o=$O/runs/$name
  rm -rf "$d" "$o"; mkdir -p "$d" "$o"
  [ -n "$key" ] && [ -n "$rend" ] || { echo "R4 $name: no row $row in rows.tsv"; return 1; }
  t0=$(now)
  python3 "$GC/gc_prep.py" --case "$key" --out "$d" < /dev/null > "$d/prep.log" 2>&1 \
    && python3 "$GL/glspec.py" --key "$key" --run "$key" --plan "$d/plan.json" --out "$d/spec.json" --options "" < /dev/null > "$d/spec.log" 2>&1 \
    || { echo "R4 $name: prep/spec failed: $(tail -1 "$d/prep.log") | $(tail -1 "$d/spec.log" 2>/dev/null)"; return 1; }
  per=$(jget "$d/spec.json" period_ns); kt=$(jget "$d/spec.json" k_trace)
  mc=$((3 * rend)); snap=$((rend - 3))
  case $mode in off) m=0;; flip) m=1;; null) m=2;; *) echo "R4 $name: mode $mode"; return 1;; esac
  plus="+pins=$d/pins.txt +maxcyc=$mc +dumpvcd=$d/pins.vcd +r4mode=$m +r4snap=$snap +r4out=$d/r4inj.txt +r4state=$d/r4state.txt"
  [ $m = 0 ] || plus="$plus +r4site=$site +r4cyc=$cyc"
  cost "$name" prep "$t0"; t0=$(now)
  mkdir -p "$BIG/w/p$per"
  ( cd "$BIG/w/p$per" || exit 2
    export REC_SPEC="$d/spec.json" COCOTB_RESULTS_FILE="$d/results.xml" COCOTB_TEST_MODULES=gc_rec GC_PLAN="$d/plan.json" GC_OUT="$d"
    COMPILE_ARGS="-s r4_inj" timeout 1800 make -s -f "$GL/Makefile" REPO="$ROOT" NETLIST="$NL" PDK_V="$PDKV" PERIOD_NS="$per" \
      SIM_BUILD="$BIG/build-p$per" TB_V="$GL/tb_gl.v $BIG/r4_inj.$FORM.v" COCOTB_PLUSARGS="$plus" ) < /dev/null > "$d/sim.log" 2>&1
  echo "R4SIM $name make_rc=$?" >> "$d/sim.log"
  cost "$name" sim "$t0"; t0=$(now)
  grep -E '^(GCREC|GLXCHECK|GLX |RECTB BOUND|R4SIM)' "$d/sim.log" | cut -c1-300
  python3 test/rec/gcframes.py "$d" < /dev/null > "$d/gcframes.log" 2>&1
  python3 test/rec/gcjudge_rec.py --dir "$d" --want pass --k-trace "$kt" < /dev/null > "$d/judge.log" 2>&1
  g=$(grep -h '^GC run=' "$d/judge.log" | tail -1); echo "${g:-no GC line: $(tail -2 "$d/judge.log" | tr '\n' ' ' | cut -c1-200)}"
  cost "$name" judge "$t0"; t0=$(now)
  python3 -I "$R4/r4classify.py" extract "$d" --spec "$d/spec.json" --replay "$ROOT/$X" --registry "$REG" > "$d/extract.log" 2>&1 \
    || echo "R4 $name: extract failed: $(tail -2 "$d/extract.log" | tr '\n' ' ' | cut -c1-300)"
  grep -h '^R4FACTS' "$d/extract.log"
  cost "$name" extract "$t0"
  if [ "$mode" = off ]; then   # the reference: the frozen record verdict too (it must pass and give the same words)
    t0=$(now)
    GL_COMMIT=$commit python3 "$GL/glverdict.py" --run "$d" --spec "$d/spec.json" --out "$d/glrec" --replay "$ROOT/$X" \
      --registry "$REG" < /dev/null > "$d/glverdict.log" 2>&1
    grep -E '^(GLRECVERDICT|GLR1)' "$d/glverdict.log" | cut -c1-400
    cost "$name" glverdict "$t0"
    mkdir -p "$o/glrec"; cp "$d/glrec/tape.words" "$d/glrec/replay.out" "$o/glrec/" 2>/dev/null; cp "$d/glverdict.log" "$o/"
  fi
  tail -40 "$d/sim.log" > "$o/sim-tail.log"
  for f in result.json host-frames.json judge.log gcframes.log extract.log r4inj.txt spec.json results.xml; do [ -f "$d/$f" ] && cp "$d/$f" "$o/"; done
  [ -f "$d/pins.txt" ] && gzip -c "$d/pins.txt" > "$o/pins.txt.gz"
  [ -f "$d/r4state.txt" ] && gzip -c "$d/r4state.txt" > "$o/r4state.txt.gz"
  [ -d "$d/r4" ] && cp -r "$d/r4" "$o/"
  rm -f "$d/pins.vcd" "$d/judge.vcd"
  return 0
}

if has runs; then
  echo "=== R4RUN STEP runs $(TS) form ${FORM:-none}"
  if [ -z "$FORM" ] || [ ! -s "$BIG/r4_inj.$FORM.v" ]; then chk wrong runs "no injector form (bind step) or no generated injector"; else
    echo "injector: $BIG/r4_inj.$FORM.v sha256 $(sha256sum "$BIG/r4_inj.$FORM.v" | cut -c1-64)"; cp "$BIG/r4_inj.$FORM.v" "$O/logs/"; gzip -f "$O/logs/r4_inj.$FORM.v"
    grep -v -E '^[[:space:]]*(#|$)' "$RUNS" > "$BIG/runs.tsv"
    export GC_STIM_CACHE=$BIG/stimcache      # as the frozen runner's rows step
    declare -A REFDIR
    # pass 1: the reference runs (mode off) of the list; a row without one takes R4_REF_DIR/<row>
    while IFS=$'\t' read -r name row mode site cyc expect note <&3; do
      [ "$mode" = off ] || continue
      echo "--- $name row $row reference start $(TS)"
      sim_one "$name" "$row" off - - && REFDIR[$row]=$O/runs/$name
      key=$(awk -F'\t' -v r="$row" '$1 == r {print $2}' "$CAND/rows.tsv")
      if [ -d "$ROOT/out/gl/runs/$key" ]; then   # the frozen flow ran in this job: the injector build with nothing forced must equal it
        m=$(python3 -I "$R4/r4check.py" same "$O/runs/$name" "$ROOT/out/gl/runs/$key" --no-state 2>&1) \
          && chk ok "reference-$row" "the run with the injector compiled in and nothing forced = the frozen flow's rerun: $m" \
          || chk wrong "reference-$row" "$m"
      fi
      r1=$(grep -h '^GLR1' "$O/runs/$name/glverdict.log" 2>/dev/null | tail -1)
      [[ $r1 == "GLR1 PASS "* ]] && cmp -s "$O/runs/$name/glrec/tape.words" "$O/runs/$name/r4/tape.words" \
        && chk ok "reference-r1-$row" "${r1:0:200}; the classifier's deframed words = the frozen verdict's tape.words" \
        || chk wrong "reference-r1-$row" "${r1:-no GLR1 line} / words $(cmp -s "$O/runs/$name/glrec/tape.words" "$O/runs/$name/r4/tape.words" && echo same || echo differ)"
    done 3< "$BIG/runs.tsv"
    for row in $(awk -F'\t' '!/^#/ && NF {print $1}' "$CAND/rows.tsv"); do
      if [ -z "${REFDIR[$row]:-}" ] && [ -n "${R4_REF_DIR:-}" ] && [ -f "$ROOT/$R4_REF_DIR/$row/r4/facts.json" ]; then
        REFDIR[$row]=$ROOT/$R4_REF_DIR/$row; echo "reference of row $row: $R4_REF_DIR/$row (staged)"
      fi
    done
    declare -A NEED USED
    while IFS=$'\t' read -r name row mode site cyc expect note <&3; do
      ref=${REFDIR[$row]:-}
      if [ -z "$ref" ]; then chk wrong "run-$name" "no reference run of row $row"; continue; fi
      if [ "$expect" = reserve ]; then   # a reserve runs only in place of a seeded site of its row that gave no result
        if [ "${NEED[$row]:-0}" -le "${USED[$row]:-0}" ]; then echo "R4RESERVE $name row $row not needed, not run" | tee -a "$O/logs/runs.txt"; continue; fi
        USED[$row]=$(( ${USED[$row]:-0} + 1 )); echo "R4RESERVE $name row $row runs in place of site ${USED[$row]} without a result"
      fi
      inst=$(awk -F'\t' -v s="$site" '$1 == s {print $2}' "$CAND/flops.tsv"); reg=$(awk -F'\t' -v s="$site" '$1 == s {print $5}' "$CAND/flops.tsv")
      meta=(row="$row" mode="$mode" site="$site" cyc="$cyc" inst="${inst:--}" region="${reg:--}")
      if [ "$mode" != off ]; then
        echo "--- $name row $row $mode site $site cycle $cyc start $(TS)"
        sim_one "$name" "$row" "$mode" "$site" "$cyc"
      fi
      l=$(python3 -I "$R4/r4classify.py" classify "$O/runs/$name" --ref "$ref" --name "$name" --meta "${meta[@]}" 2>&1 | tail -1)
      if [[ $l == *" class=MECHANICAL"* ]] && [ "$mode" != off ] && ! grep -q 'why=x-state' "$O/runs/$name/r4inj.txt" 2>/dev/null; then
        echo "R4RERUN $name: first run mechanical, run again once unchanged: ${l:0:500}"
        mkdir -p "$O/first-attempt"; rm -rf "$O/first-attempt/$name"; cp -r "$O/runs/$name" "$O/first-attempt/$name"
        sim_one "$name" "$row" "$mode" "$site" "$cyc"
        l=$(python3 -I "$R4/r4classify.py" classify "$O/runs/$name" --ref "$ref" --name "$name" --meta "${meta[@]}" 2>&1 | tail -1)
      fi
      echo "$l" | tee -a "$O/logs/runs.txt"
      case $expect in -|reserve) [[ $l == *" class=MECHANICAL"* ]] && NEED[$row]=$(( ${NEED[$row]:-0} + 1 ));; esac
      [[ $l == "R4RUN $name "* ]] && chk ok "run-$name" "classified" || chk wrong "run-$name" "no R4RUN line: ${l:0:300}"
    done 3< "$BIG/runs.tsv"
  fi
fi

if has controls; then
  echo "=== R4RUN STEP controls $(TS)"
  python3 -I "$R4/r4check.py" controls --runs "$RUNS" --dir "$O/runs" > "$O/logs/controls.txt" 2>&1; r=$?
  cut -c1-900 "$O/logs/controls.txt"
  s=$(grep -h '^R4CHECK SUMMARY' "$O/logs/controls.txt" | tail -1)
  [ $r = 0 ] && chk ok controls "$s" || chk wrong controls "rc=$r ${s:-no R4CHECK SUMMARY line}"
fi
python3 -I "$R4/r4check.py" table --runs "$RUNS" --dir "$O/runs" --flops "$CAND/flops.tsv" > "$O/logs/table.tsv" 2>&1
grep -h '^R4TABLE' "$O/logs/table.tsv"
cost - total "$T00"
echo "R4RUN SUMMARY ok=$ok wrong=$wrong commit=$commit run=${R4RUN:-} form=${FORM:-none} end=$(TS)"
[ "$wrong" = 0 ]

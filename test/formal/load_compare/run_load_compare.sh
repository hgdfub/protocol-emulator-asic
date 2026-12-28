#!/usr/bin/env bash
# v1:260 load comparison (W7-M1 item 3; gate since W7-M1c, main ruling W7-39; test/formal/README.md sections 2.1, 2.5),
# run INSIDE protoemu-hdl:w1-locked from the root of a staged tree, after run_formal.py has run the named cover jobs into OUT:
#   bash test/formal/load_compare/run_load_compare.sh OUT SPEC ...
# SPEC = CASE[=OK|=FAIL|=ERROR|=NOCONTROL], CASE = JOB | JOB:start-sim | JOB:init[:F<name>:<bit>] | JOB:trace
#                                      | JOB:SIMJOB[:R<n>|:S<n>|:F<name>:<bit>|:D<name>]
# (JOB:trace = the trace case of JOB against its own load alone, without the two gating cases below; W7-M1e, for
# controls on edited copies whose start-simulation or init case is not the point)
# (=VERDICT states the required verdict of that one case, for the caller's own edited copies of a job directory, e.g.
# the E6 inputs M03, M14, M20 of W7-M1d; without it the verdict below is required). For each JOB (a cover job whose start is an after-load
# state): simulate the product chip (tt/src/protoemu_chip.v, not the view) with the unmodified IHP SRAM models
# (test/models, -DFUNCTIONAL) from reset under the same scripted host (OUT/SIMJOB/view/fdrv.v; SIMJOB defaults to JOB) in
# Icarus (tb_load.v), then compare that waveform with the longest trace of JOB on every step in which the host still
# drives the pins (compare_vcd.py). The trace's first step must be an aligned, compared step, every driven trace step
# must have a load step, and a repeated drv.t is an ERROR (main ruling W7-65 (1), (3)).
# THE GATE (W7-M1c): the state rule on the state list derived once per call from the netlist of the product chip
# (yosys proc, IHP macros as blackboxes; state_signals.py: every flip-flop/latch output bit, the pins, the SRAM macro
# ports, the SRAM words), with completeness (everything listed is compared, or shown not to be in the job's proof
# model by model_state.py on the netlist the solver gets: OUT/JOB/JOB/model/design_smt2.ys rerun with write_rtlil in
# place of write_smt2, solver_script.py), the x bound X_BOUND on the bits x in the load, and the bits
# x in the job's start simulation free at the start step (compare_vcd.py --state-list --x-bound --model-free --free). Required OK: JOB:JOB, and with every
# plain JOB (or JOB:JOB) also the two gating cases below, which can be named alone as JOB:start-sim and JOB:init:
#   JOB:start-sim  the start simulation of the job (OUT/JOB/view/start_sim.vcd) against the load under the same rule,
#                  the bound applied at the start cycle; it must cover every script cycle 0..start (--cover-to; main
#                  ruling W7-65 (2)); the start cycle N is read from OUT/JOB/result.json ("yosys sim from reset N cycles")
#   JOB:init       the SRAM words of the init the solver loaded (the $mem_v2 INIT of the solver's netlist,
#                  init_words.py) against the load at the start cycle: the backstop of the SRAM-x rule (main ruling
#                  W7-65 (8b)); JOB:init:F<name>:<bit> = that init with one word bit flipped (required FAIL)
# An entry absent from the solver's netlist that the job's trace carries is an ERROR (W7-65 (8a)). Required FAIL
# (negative controls): JOB:SIMJOB with another script, which must drive the pins differently from JOB's own script
# in some cycle before JOB's start (script_diff.py; if they agree there, the case is NOCONTROL: no control, main
# ruling W7-65 (7)); R<n> =
# reset released from cycle n in the simulation only; S<n> = the trace step at script cycle t against the simulation at
# t + n; F<name>:<bit> = the start (first trace step) with that state bit flipped; D<name> = NAME left out of the
# comparison (planted exclusion; the completeness check must fail).
# Information, not the gate: every case also runs the W7-M1 full rule (every signal common to both waveforms) and prints
# its result and mismatching names as LOADCMP-INFO lines.
# Since W7-M1e (main ruling W7-75; README section 2.5): the bound counts free and undriven bits too (compare_vcd.py);
# only step-marked waveforms are read; the rerun of the solver's script also rewrites the solver's model
# (solver_script.py RERUN.smt2), which must equal OUT/JOB/JOB/model/<the file of its write_smt2> byte for byte
# ("SOLVERNET SAME"), else the netlist classified is not the netlist the solver got and every case of JOB is an ERROR
# unless its comparison FAILs; and in every case a FAIL of the comparison wins over an error condition found with it
# (the other-script check's error, the netlist check, compare_vcd.py's W7-65 (8a) error).
# Prints compare_vcd.py's lines, "LOADCMP-CASE OK|BAD <case> required <R> got <G>", "LOADCMP-INFO ...",
# "LOADCMP-ALL SUMMARY ..." (information) and "LOADCMP SUMMARY ok=N bad=M"; exit 0 iff M = 0.
set -uo pipefail
OUT=${1:?usage: run_load_compare.sh OUT JOB[:SIMJOB[:R<n>|:S<n>|:F<name>:<bit>|:D<name>]] ...}
shift
HERE=test/formal/load_compare
CHIP=tt/src/protoemu_chip.v
MODELS="test/models/RM_IHPSG13_1P_256x16_c2_bm_bist.v test/models/RM_IHPSG13_1P_512x16_c2_bm_bist.v"
# X_BOUND (W7-M1c item 2, fixed before the gate run; README section 2.5): a step comparison FAILs when more than this
# share (%) of the state bits of a step (SRAM words excepted) is x in the load. Measured before: 1.44 % (POSTLOAD_RUN,
# 240 of 16680 bits over 6 steps) and 1.73 % (REJ1, REJ2: 144 of 8340 over 3 steps) on the 443-signal state set of run
# w7m1b-final2, and 82 % for the R1 controls (13725 of 16680, 6882 of 8340: with reset low one cycle the registers stay
# x). 5 % is about 3 times the real share and a 16th of R1's. SRAM words are not in the bound: a word never written is x
# in every load (the macro powers up X, design v1 L153), and 488 of the 512 recorder words are such words here.
X_BOUND=5
L=$OUT/loadcmp
mkdir -p "$L"
ok=0 bad=0 aok=0 abad=0
WL=$L/word_list.txt

# --- the state list, once: netlist of the product chip -> state_signals.py (+ SRAM words)
SL=$L/state_list.txt
rm -f "$SL"
if yosys -q -l "$L/netlist.log" -p "read_verilog -lib -DFUNCTIONAL $MODELS; read_verilog $CHIP; hierarchy -top protoemu_chip; proc; write_rtlil $L/netlist.il" > /dev/null 2>&1 \
   && python3 "$HERE/state_signals.py" "$L/netlist.il" protoemu_chip "$SL" | tee "$L/state_signals.txt" | sed 's/^/      /' \
   && grep -q '^STATESET OK' "$L/state_signals.txt"; then
  awk -F'\t' '$1 == "sram-word"' "$SL" > "$WL"
  echo "LOADCMP-STATESET netlist $CHIP sha256=$(sha256sum $CHIP | cut -c1-16): $(grep -c -v '^#' "$SL") entries, $(awk -F'\t' '!/^#/ {b += $3 - $4 + 1} END {print b}' "$SL") bits per step; by kind: $(awk -F'\t' '!/^#/ {n[$1]++; b[$1] += $3 - $4 + 1} END {for (k in n) printf "%s=%d/%d ", k, n[k], b[k]}' "$SL")"
else
  echo "LOADCMP-STATESET FAIL: no state list (yosys rc or state_signals.py failed; $L/netlist.log, $L/state_signals.txt)"
  rm -f "$SL"
fi

sim_load() {  # sim_load JOB SIMJOB REL DIR -> DIR/load.vcd (Icarus), 0 on success
  local job=$1 sim=$2 rel=$3 d=$4 stop
  stop=$(grep -o 'driver stops at cycle [0-9]*' "$OUT/$sim/result.json" | head -1 | grep -o '[0-9]*$')
  [ -n "$stop" ] && [ -f "$OUT/$sim/view/fdrv.v" ] || { echo "      missing inputs: stop='$stop' fdrv=$OUT/$sim/view/fdrv.v"; return 1; }
  [ -f "$d/load.vcd" ] && return 0
  mkdir -p "$d"
  cp "$OUT/$sim/view/fdrv.v" "$d/"
  if [ -n "$rel" ]; then
    local n0
    n0=$(grep -c "rst_n = t >= 16'd2;" "$d/fdrv.v")
    sed -i "s/rst_n = t >= 16'd2;/rst_n = t >= 16'd$rel;/" "$d/fdrv.v"
    echo "      variant R$rel: reset release line replaced ($n0 occurrence(s)): $(grep -o "rst_n = t >= 16'd[0-9]*;" "$d/fdrv.v")"
    [ "$n0" = 1 ] || { echo "      variant R$rel: expected exactly one reset line"; rm -f "$d/fdrv.v"; return 1; }
  fi
  if iverilog -g2012 -DFUNCTIONAL -DNCYC=$((stop + 4)) -o "$d/tb.vvp" -s tb "$HERE/tb_load.v" "$d/fdrv.v" "$CHIP" \
       test/models/RM_IHPSG13_1P_core_behavioral_bm_bist.v $MODELS > "$d/iverilog.txt" 2>&1 \
     && (cd "$d" && vvp -n tb.vvp > vvp.txt 2>&1) && [ -s "$d/load.vcd" ]; then
    echo "      sim: $(sha256sum "$CHIP" | cut -c1-16) product chip, fdrv of $sim (stop $stop)${rel:+, reset from cycle $rel}"
    return 0
  fi
  echo "      simulation failed: $(tail -3 "$d/iverilog.txt" "$d/vvp.txt" 2>/dev/null | tr '\n' ' ' | cut -c1-300)"
  rm -f "$d/load.vcd"
  return 1
}

model_free() {  # model_free JOB: writes $L/model-free-JOB.txt once (the job's state bits not in its proof model)
  local f=$L/model-free-$1.txt m=$OUT/$1/$1/model sv sy slog sm orig nf=$L/solver-net-$1.txt
  [ -f "$f" ] && return 0
  # the proof model = the netlist SBY hands the solver: its own smt2 script, with write_rtlil instead of write_smt2,
  # followed by its own write_smt2 to RERUN.smt2 (W7-M1e: the rerun must give the solver's model byte for byte)
  sv=$(realpath -m "$L/solver-$1.il") sy=$(realpath -m "$L/solver-$1.ys") slog=$(realpath -m "$L/solver-$1.log")  # before the cd
  sm=$(realpath -m "$L/solver-$1.rerun.smt2")
  rm -f "$sv" "$slog" "$sm" "$nf"
  if python3 "$HERE/solver_script.py" "$m/design_smt2.ys" "$sv" "$sm" > "$sy" 2> "$L/model-state-$1.txt" \
     && (cd "$m" && yosys -q -l "$slog" -s "$sy") > /dev/null 2>&1 \
     && [ -s "$sv" ] \
     && python3 "$HERE/model_state.py" "$sv" ftop chip. "$SL" "$f" > "$L/model-state-$1.txt" 2>&1; then
    orig=$(awk '$1 == "write_smt2" {print $NF}' "$m/design_smt2.ys")
    case $orig in /*) ;; ?*) orig=$m/$orig ;; esac
    if [ -n "$orig" ] && [ -s "$orig" ] && [ -s "$sm" ] && cmp -s "$orig" "$sm"; then
      echo "SOLVERNET SAME $orig = the rerun's write_smt2 output, sha256 $(sha256sum < "$sm" | cut -c1-16)" > "$nf"
    else
      echo "SOLVERNET DIFFER the solver's model '$orig' sha256 $( { sha256sum < "$orig"; } 2>/dev/null | cut -c1-16) vs the rerun's write_smt2 output sha256 $( { sha256sum < "$sm"; } 2>/dev/null | cut -c1-16)" > "$nf"
    fi
    rm -f "$sm"
    echo "      proof model of $1 (the solver's netlist: $m/design_smt2.ys with write_rtlil, $L/solver-$1.il):"
    echo "        $(cat "$nf")"
    sed 's/^/        /' "$L/model-state-$1.txt" | cut -c1-900
  else
    echo "      proof model of $1 failed (solver_script.py, yosys $L/solver-$1.log or model_state.py): $(tail -3 "$L/model-state-$1.txt" | tr '\n' ' ' | cut -c1-300) $(tail -2 "$L/solver-$1.log" 2>/dev/null | tr '\n' ' ' | cut -c1-200)"
    rm -f "$f"
  fi
}

start_of() {  # start_of JOB -> the start cycle N of the job's after-load start (empty if not found)
  grep -o 'yosys sim from reset [0-9]* cycles' "$OUT/$1/result.json" 2>/dev/null | head -1 | grep -o '[0-9][0-9]*'
}

show() {  # show FILE: compare_vcd.py's diagnostic and count lines
  grep -E '^LOADCMP (MISMATCH|MISSING|BOUND|START|UNALIGNED|COVER|ERROR)' "$1" | head -8
  grep -E '^LOADCMP STATESET|^LOADCMP .* steps=[0-9]' "$1"
}

start_sim_case() {  # start_sim_case JOB WANT: the start simulation against the load (gate)
  local job=$1 want=$2 d=$L/sim-$1 free=$OUT/$1/view/start_sim.vcd n c got=ERROR mf=$L/model-free-$1.txt
  n=$(start_of "$job")
  if [ -f "$SL" ] && [ -f "$mf" ] && [ -f "$free" ] && [ -n "$n" ] && sim_load "$job" "$job" "" "$d"; then
    c=$L/cmp-$job-start-sim.txt
    python3 "$HERE/compare_vcd.py" "$job:start-sim" "$d/load.vcd" "$free" --state-list "$SL" --x-bound "$X_BOUND" \
      --model-free "$mf" --bound-steps last --skip-trace-x --words-absent xonly --not-solver-trace --cover-to "$n" > "$c"
    show "$c"
    got=$(verdict "$c")
    net_gate "$job"
  else
    echo "      missing inputs: state_list=$([ -f "$SL" ] && echo yes || echo no) model_free=$([ -f "$mf" ] && echo yes || echo no) start_sim=$([ -f "$free" ] && echo yes || echo no) start='$n'"
  fi
  case_line "$job:start-sim" "$want" "$got"
}

init_case() {  # init_case JOB WANT [FLIP]: the init the solver loaded (SRAM words) against the load at the start cycle
  local job=$1 want=$2 fl=${3:-} d=$L/sim-$1 n c got=ERROR mf=$L/model-free-$1.txt iv=$L/init-$1.vcd name
  name="$job:init${fl:+ F$fl}"
  n=$(start_of "$job")
  if [ -f "$WL" ] && [ -f "$mf" ] && [ -f "$L/solver-$job.il" ] && [ -n "$n" ] && sim_load "$job" "$job" "" "$d"; then
    if python3 "$HERE/init_words.py" "$L/solver-$job.il" ftop chip. "$SL" "$n" "$iv" > "$L/init-$job.txt" 2>&1; then
      grep -E '^INITWORDS (memories|memory)' "$L/init-$job.txt" | sed 's/^/      /'
      c=$L/cmp-$job-init$(echo "${fl:+-F$fl}" | tr -c 'A-Za-z0-9_.-' '_').txt
      python3 "$HERE/compare_vcd.py" "$name" "$d/load.vcd" "$iv" --state-list "$WL" --x-bound "$X_BOUND" \
        --model-free "$mf" --skip-trace-x ${fl:+--flip "$fl"} > "$c"
      show "$c"
      got=$(verdict "$c")
      net_gate "$job"
    else
      echo "      init_words.py failed: $(tail -3 "$L/init-$job.txt" | tr '\n' ' ' | cut -c1-400)"
    fi
  else
    echo "      missing inputs: word_list=$([ -f "$WL" ] && echo yes || echo no) model_free=$([ -f "$mf" ] && echo yes || echo no) solver_netlist=$([ -f "$L/solver-$job.il" ] && echo yes || echo no) start='$n'"
  fi
  case_line "$name" "$want" "$got"
}

net_gate() {  # net_gate JOB: the classified netlist must be the solver's (SOLVERNET SAME); else the caller's verdict
  # $got becomes ERROR unless it is FAIL (FAIL wins over an error condition, main ruling W7-75 (4))
  local nf=$L/solver-net-$1.txt
  grep -q '^SOLVERNET SAME' "$nf" 2>/dev/null && return 0
  echo "LOADCMP ERROR $1: the rerun netlist is not the netlist the solver got ($(cat "$nf" 2>/dev/null || echo 'not checked')); comparison verdict $got$([ "$got" = FAIL ] && echo ', FAIL wins (main ruling W7-75 (4))')"
  [ "$got" = FAIL ] || got=ERROR
}

verdict() {  # verdict FILE -> OK | FAIL | ERROR (compare_vcd.py's own verdict line)
  if grep -qE '^LOADCMP OK ' "$1"; then echo OK; elif grep -qE '^LOADCMP FAIL ' "$1"; then echo FAIL; else echo ERROR; fi
}

case_line() {  # case_line NAME WANT GOT
  if [ "$3" = "$2" ]; then ok=$((ok + 1)); echo "LOADCMP-CASE OK  $1 required $2 got $3"
  else bad=$((bad + 1)); echo "LOADCMP-CASE BAD $1 required $2 got $3"; fi
}

for spec in "$@"; do
  rel= shf= flp= drp= force= only= iflp= tronly=
  case $spec in
    *=OK|*=FAIL|*=ERROR|*=NOCONTROL) force=${spec##*=}; spec=${spec%=*} ;;
  esac
  case $spec in
    *:start-sim) only=start-sim; spec=${spec%:start-sim} ;;
    *:init:F*) only=init; iflp=${spec#*:init:F}; spec=${spec%%:init:F*} ;;
    *:init) only=init; spec=${spec%:init} ;;
    *:trace) tronly=1; spec=${spec%:trace} ;;
  esac
  if [ -n "$only" ]; then
    want=OK
    [ -n "$iflp" ] && want=FAIL
    [ -n "$force" ] && want=$force
    [ -f "$SL" ] && model_free "$spec"
    if [ $only = start-sim ]; then start_sim_case "$spec" "$want"; else init_case "$spec" "$want" "$iflp"; fi
    continue
  fi
  case $spec in
    *:R[0-9]*) rel=${spec##*:R}; spec=${spec%:R*} ;;
    *:S[0-9]*) shf=${spec##*:S}; spec=${spec%:S*} ;;
    *:F*) flp=${spec#*:F}; spec=${spec%%:F*} ;;
    *:D*) drp=${spec#*:D}; spec=${spec%%:D*} ;;
  esac
  job=${spec%%:*}
  sim=${spec#*:}
  want=OK
  [ "$sim" != "$job" ] && want=FAIL
  [ -n "$rel$shf$flp$drp" ] && want=FAIL
  [ -n "$force" ] && want=$force
  var=${rel:+ R$rel}${shf:+ S$shf}${flp:+ F$flp}${drp:+ D$drp}
  name="$job<-$sim$var${tronly:+ (trace case only)}"
  d=$L/sim-$sim${rel:+-R$rel}
  trace=$(ls -S "$OUT/$job/$job"/engine_*/trace*.vcd 2>/dev/null | head -1)
  free=$OUT/$job/view/start_sim.vcd
  got=ERROR
  mf=
  if [ -f "$SL" ]; then model_free "$job"; [ -f "$L/model-free-$job.txt" ] && mf=$L/model-free-$job.txt; fi
  if [ -f "$SL" ] && [ -n "$mf" ] && [ -n "$trace" ] && [ -f "$free" ] && sim_load "$job" "$sim" "$rel" "$d"; then
    c=$L/cmp-$(echo "$name" | tr -c 'A-Za-z0-9_.-' '_').txt
    echo "      trace $(basename "$(dirname "$trace")")/$(basename "$trace"), free bits from $free"
    python3 "$HERE/compare_vcd.py" "$name" "$d/load.vcd" "$trace" --state-list "$SL" --x-bound "$X_BOUND" --free "$free" \
      --model-free "$mf" ${shf:+--shift $shf} ${flp:+--flip "$flp"} ${drp:+--plant-drop "$drp"} > "$c"
    show "$c"
    got=$(verdict "$c")
    if [ "$sim" != "$job" ]; then  # other-script control: is it one? (W7-65 (7))
      n=$(start_of "$job")
      if [ -n "$n" ] && sim_load "$job" "$job" "" "$L/sim-$job"; then
        sd=$(python3 "$HERE/script_diff.py" "$L/sim-$job/load.vcd" "$d/load.vcd" "$n"); sdrc=$?
        echo "      LOADCMP-SCRIPTDIFF $job vs $sim's script, cycles before $job's start $n: $sd"
        [ $sdrc = 1 ] && got=NOCONTROL
        if [ $sdrc -gt 1 ]; then  # an error of the check; a FAIL of the comparison wins (main ruling W7-75 (4))
          if [ "$got" = FAIL ]; then echo "      LOADCMP-SCRIPTDIFF error, the comparison FAILs: FAIL wins (main ruling W7-75 (4))"
          else got=ERROR; fi
        fi
      else
        echo "      LOADCMP-SCRIPTDIFF $job vs $sim: no start cycle or no load of $job's own script"
        [ "$got" = FAIL ] || got=ERROR
      fi
    fi
    net_gate "$job"
    if [ -z "$flp$drp" ]; then  # information: the W7-M1 full rule
      python3 "$HERE/compare_vcd.py" "$name:all" "$d/load.vcd" "$trace" ${shf:+--shift $shf} > "$c.all"
      agot=$(verdict "$c.all")
      if [ "$agot" = "$want" ]; then aok=$((aok + 1)); else abad=$((abad + 1)); fi
      echo "LOADCMP-INFO rule all (not the gate): $name required $want got $agot; $(grep -E '^LOADCMP .* steps=[0-9]' "$c.all" | grep -oE 'signals=[0-9]+ bits_compared=[0-9]+ bits_x=[0-9]+ mismatches=[0-9]+'); mismatching: $(grep -E '^LOADCMP MISMATCH' "$c.all" | awk '{print $4}' | sort | uniq -c | awk '{printf "%s(%s) ", $2, $1}' | cut -c1-400)"
    fi
  else
    echo "      missing inputs: state_list=$([ -f "$SL" ] && echo yes || echo no) model_free='$mf' trace='$trace' free=$([ -f "$free" ] && echo yes || echo no)"
  fi
  case_line "$name${force:+ (=$force)}" "$want" "$got"
  if [ "$sim" = "$job" ] && [ -z "$rel$shf$flp$drp$tronly" ]; then  # gate: the start simulation and the solver's init
    start_sim_case "$job" OK
    init_case "$job" OK
  fi
done
echo "LOADCMP-ALL SUMMARY ok=$aok bad=$abad (rule all, every common signal: information, not the gate)"
echo "LOADCMP SUMMARY ok=$ok bad=$bad"
[ $bad = 0 ]

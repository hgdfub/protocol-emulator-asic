#!/usr/bin/env bash
# W6-T1 (role 甲, 2026-12-01), hw/README.md 23.7 (b): formal equivalence of host_if variants, run INSIDE
# protoemu-hdl:w1-locked from the root of a staged tree after `dune build ./test/rtl` (gen_hostif.exe built).
#   usage: bash test/rtl/hostif_retime/run_equiv.sh OUT [--old OLDROOT] [PLANTED...]
#     OUT        working directory (Verilog, scripts, SBY jobs, logs)
#     --old D    also compare the Good host_if of an older tree D (dune-project and hw/ of another commit, e.g.
#                482bad21): gen_hostif.ml is built there (the same source; only Host_if.I/O and Host_if.create are
#                used) and the old Good is the gold of two more required-PASS jobs
#     PLANTED    planted variants of Host_if.Variant.planted (op_registered, op_early): each must make every job red
#   EQUIV_ONLY_OLD=1 (with --old): only the two jobs old Good vs new Good (the package run against 482bad21; the other
#              jobs are the runner step hostifrt)
# Gold = Host_if.Variant.Comb_ref (the OP bus and the strobes in their own cycle), gate = Good or a planted variant.
# Two means per pair:
#   induct  yosys: read both, proc, async2sync (the asynchronous reset as a synchronous mux, as SBY does), rename -hide
#           of the generated unnamed wires (_N), equiv_make gold gate (every port and every same-named register and
#           wire becomes an $equiv point), equiv_simple, equiv_induct -seq SEQ, equiv_status -assert. Proves the step for
#           every state and every input sequence (resets included): if all $equiv points agree for SEQ cycles they agree
#           in the next. Required PASS = no unproven $equiv; required FAIL = yosys stops at equiv_status -assert with at
#           least one unproven $equiv on an output of the OP bus or of a strobe.
#   bmc     SymbiYosys BMC (smtbmc yices, the engine of the M1 (b) jobs of test/rtl/m1/run_m1_formal.py) of hif_miter
#           (gen_hostif.exe miter): every input free in every step, rst_sync_n = 0 in step 0 only, every output of
#           17.2 asserted equal in every step, depth DEPTH from reset. Required PASS = SBY status PASS, rc 0; required
#           FAIL = SBY status FAIL with a trace whose every failed assertion line carries @HIFRT-EQ.
# The base of the induction (the first SEQ cycles after reset) is the BMC (DEPTH > SEQ) on the outputs; the same-named
# internal points are not asserted by the BMC (bounded; stated, not claimed).
# Prints one line "OK|WRONG <job> ..." per job and "EQUIV SUMMARY ok=N wrong=M"; exit 0 iff M = 0, 1 otherwise,
# 2 on a usage error. Every yosys / SBY run is bounded by `timeout` (JOB_TIMEOUT_S, default 3600 s; rc 124 = WRONG).
set -uo pipefail
[ $# -ge 1 ] || { echo "usage: run_equiv.sh OUT [--old OLDROOT] [PLANTED...]" >&2; exit 2; }
O=$1; shift
OLD=
if [ "${1:-}" = --old ]; then
  [ $# -ge 2 ] || { echo "usage: --old needs a directory" >&2; exit 2; }
  OLD=$2; shift 2
  [ -f "$OLD/dune-project" ] && [ -d "$OLD/hw/rtl" ] || { echo "run_equiv.sh: $OLD has no dune-project and hw/rtl" >&2; exit 2; }
fi
PLANTED=("$@")
for v in "${PLANTED[@]}"; do
  case $v in op_registered|op_early) ;; *) echo "run_equiv.sh: $v is not a planted variant of this check" >&2; exit 2 ;; esac
done
SEQ=${EQUIV_SEQ:-4}
DEPTH=${EQUIV_DEPTH:-40}
TO=${JOB_TIMEOUT_S:-3600}
GEN=./_build/default/test/rtl/hostif_retime/gen_hostif.exe
mkdir -p "$O/v" "$O/sby"
O=$(cd "$O" && pwd)
ok=0 wrong=0
good() { ok=$((ok + 1)); echo "OK    $*"; }
bad() { wrong=$((wrong + 1)); echo "WRONG $*"; }
[ -x "$GEN" ] || { bad "gen_hostif.exe not built ($GEN)"; echo "EQUIV SUMMARY ok=$ok wrong=$wrong"; exit 1; }
yosys -V
sby --version 2>&1 | head -n 1

gen() { # name variant [exe]
  local exe=${3:-$GEN}
  if "$exe" module "$O/v" "$1" "$2" > "$O/gen-$1.txt" 2>&1 && [ -s "$O/v/$1.v" ]; then return 0; fi
  bad "gen_hostif.exe module $1 $2: $(tail -n 3 "$O/gen-$1.txt" | tr '\n' ' ')"; return 1
}
gen hif_ref comb_ref || true
gen hif_good good || true
for v in "${PLANTED[@]}"; do gen "hif_$v" "$v" || true; done
"$GEN" miter "$O/v" > "$O/gen-miter.txt" 2>&1 || bad "gen_hostif.exe miter: $(tail -n 2 "$O/gen-miter.txt" | tr '\n' ' ')"
if [ -n "$OLD" ]; then
  mkdir -p "$OLD/test/rtl/hostif_retime"
  cp test/rtl/hostif_retime/gen_hostif.ml "$OLD/test/rtl/hostif_retime/"
  printf '(executable\n (name gen_hostif)\n (libraries hardcaml protoemu_rtl))\n' > "$OLD/test/rtl/hostif_retime/dune"
  if (cd "$OLD" && DUNE_CACHE=disabled dune build --root . ./test/rtl/hostif_retime/gen_hostif.exe) > "$O/old-build.txt" 2>&1; then
    gen hif_old good "$OLD/_build/default/test/rtl/hostif_retime/gen_hostif.exe" || true
  else bad "dune build of gen_hostif.exe in $OLD: $(grep -m1 -i error "$O/old-build.txt" | cut -c1-200)"; fi
fi
sha256sum "$O"/v/*.v "$O/v/hif_miter.sv" 2>/dev/null | sed "s|$O/||; s/^/      /"

OUTS='op_valid|op_type|op_addr|op_data|arm|recclose|mark|mark_tag|reccfg|hifclr|hifclr_m|reccfg_pair'
induct() { # job gold gate want
  local job=$1 gold=$2 gate=$3 want=$4 log rc unp t0 dt
  [ -s "$O/v/$gold.v" ] && [ -s "$O/v/$gate.v" ] || { bad "$job: missing Verilog ($gold, $gate)"; return; }
  log=$O/$job.log
  t0=$(date +%s)
  timeout -k 10 "$TO" yosys -q -l "$log" -p "read_verilog $O/v/$gold.v $O/v/$gate.v; proc; opt_clean; async2sync;
    rename -hide w:_*; equiv_make $gold $gate equiv; hierarchy -top equiv; equiv_simple; equiv_induct -seq $SEQ;
    tee -o $O/$job.status equiv_status; equiv_status -assert" > "$O/$job.stdout" 2>&1
  rc=$?
  dt=$(( $(date +%s) - t0 ))
  unp=$(grep -c 'Unproven' "$O/$job.status" 2>/dev/null)
  local found
  found=$(grep -m1 -E 'Found [0-9]+ \$equiv cells' "$O/$job.status" 2>/dev/null | sed 's/^ *//')
  if [ "$want" = PASS ]; then
    if [ $rc -eq 0 ] && grep -qE 'and 0 are unproven' "$O/$job.status" && grep -q 'Equivalence successfully proven' "$O/$job.status"; then
      good "$job induct gold=$gold gate=$gate seq=$SEQ: every \$equiv proven ($found; t=${dt}s)"
    else bad "$job induct gold=$gold gate=$gate: rc=$rc unproven=$unp required PASS; $(grep -m2 -E 'Unproven|ERROR' "$O/$job.status" "$log" 2>/dev/null | tr '\n' ' ' | cut -c1-300)"; fi
  else
    if [ $rc -ne 0 ] && [ $rc -ne 124 ] && grep -qE "Unproven .*($OUTS)" "$O/$job.status"; then
      good "$job induct gold=$gold gate=$gate (planted): red as required: $unp unproven, e.g. $(grep -m1 -E "Unproven .*($OUTS)" "$O/$job.status" | sed 's/^ *//' | cut -c1-200)"
    else bad "$job induct gold=$gold gate=$gate (planted): rc=$rc unproven=$unp, required FAIL with an unproven output of the OP bus or a strobe"; fi
  fi
}

bmc() { # job gold gate want
  local job=$1 gold=$2 gate=$3 want=$4 d=$O/sby rc status traces locs untagged t0 dt step
  [ -s "$O/v/$gold.v" ] && [ -s "$O/v/$gate.v" ] && [ -s "$O/v/hif_miter.sv" ] || { bad "$job: missing Verilog"; return; }
  cat > "$d/$job.sby" <<EOF
[options]
mode bmc
depth $DEPTH

[engines]
smtbmc yices

[script]
read_verilog -formal $gold.v
read_verilog -formal $gate.v
read_verilog -formal -sv -DGOLD=$gold -DGATE=$gate hif_miter.sv
prep -flatten -top hif_miter

[files]
$O/v/$gold.v
$O/v/$gate.v
$O/v/hif_miter.sv
EOF
  t0=$(date +%s)
  (cd "$d" && timeout -k 10 "$TO" sby -f "$job.sby") > "$d/$job-stdout.txt" 2>&1
  rc=$?
  dt=$(( $(date +%s) - t0 ))
  status=$( [ -f "$d/$job/status" ] && awk '{print $1; exit}' "$d/$job/status" || echo NOSTATUS)
  traces=$(ls "$d/$job"/engine_*/*.vcd 2>/dev/null | wc -l)
  step=$(grep -oE 'Checking assertions in step [0-9]+' "$d/$job-stdout.txt" | tail -n 1 | grep -oE '[0-9]+$')
  locs=$(grep -E 'Assert failed|failed assertion' "$d/$job-stdout.txt" | grep -oE 'hif_miter\.sv:[0-9]+' | sort -u)
  untagged=
  for l in $locs; do
    n=${l#*:}
    sed -n "${n}p" "$O/v/hif_miter.sv" | grep -q '@HIFRT-EQ' || untagged="$untagged $l"
  done
  if [ "$want" = PASS ]; then
    if [ $rc -eq 0 ] && [ "$status" = PASS ]; then good "$job bmc gold=$gold gate=$gate depth=$DEPTH: status PASS (last step checked ${step:-?}; t=${dt}s)"
    else bad "$job bmc gold=$gold gate=$gate depth=$DEPTH: rc=$rc status=$status required PASS (t=${dt}s)"; fi
  else
    if [ "$status" = FAIL ] && [ "$traces" -gt 0 ] && [ -n "$locs" ] && [ -z "$untagged" ]; then
      good "$job bmc gold=$gold gate=$gate (planted): red as required: FAIL at step ${step:-?}, $(for l in $locs; do n=${l#*:}; sed -n "${n}p" "$O/v/hif_miter.sv" | sed 's/.*@HIFRT-EQ //'; done | tr '\n' ' ')(t=${dt}s)"
    else bad "$job bmc gold=$gold gate=$gate (planted): rc=$rc status=$status traces=$traces failed at '${locs}' untagged '${untagged}' (required FAIL, tagged)"; fi
  fi
}

if [ "${EQUIV_ONLY_OLD:-0}" = 1 ]; then
  [ -n "$OLD" ] || { bad "EQUIV_ONLY_OLD=1 without --old"; echo "EQUIV SUMMARY ok=$ok wrong=$wrong"; exit 1; }
  induct induct_old_vs_good hif_old hif_good PASS
  bmc bmc_old_vs_good hif_old hif_good PASS
else
  induct induct_good hif_ref hif_good PASS
  for v in "${PLANTED[@]}"; do induct "induct_$v" hif_ref "hif_$v" FAIL; done
  [ -n "$OLD" ] && induct induct_old_vs_good hif_old hif_good PASS
  bmc bmc_good hif_ref hif_good PASS
  for v in "${PLANTED[@]}"; do bmc "bmc_$v" hif_ref "hif_$v" FAIL; done
  [ -n "$OLD" ] && bmc bmc_old_vs_good hif_old hif_good PASS
fi

echo "EQUIV SUMMARY ok=$ok wrong=$wrong"
[ $wrong -eq 0 ]

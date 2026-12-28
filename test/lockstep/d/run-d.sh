#!/usr/bin/env bash
# test/lockstep/d/run-d.sh: the W4-D V2 run sets D-dir and D-rnd (role 乙, 2026-11-19; contract
# docs/plans/w4-d-v2/README.md section 5). Runs inside protoemu-hdl:w1-locked from the root of a tree holding
# dune-project, model/src, tools/modelrun, tools/ditto, hw, tools/lockstep and test/lockstep/d.
#
#   usage: bash test/lockstep/d/run-d.sh [--rtl model|cyclesim|bench] [--scope D] [--sets dir1,dir3,rnd1,rnd3]
#                                        [--fault SPEC]... [--fault-on NAME] [--variant V] [--env-fault F]
#                                        [--stop-at-first]
#     --rtl       the RTL side of lockstep.exe run (default model: the model-as-RTL adapter, README H.6); bench: the
#                 core bench test/lockstep/core/bench.exe run (README section 8; needs --scope D)
#     --scope     D: every stimulus runs with --scope D (tools/lockstep/README.md H.10) and passes only with
#                 "RESULT scope=D 0 mismatches in the compared subset" and exit 5 (README 8.9)
#     --sets      which sets to run (default all four)
#     --fault     passed to lockstep.exe run (repeatable; README H.6 fault hook); with --fault-on NAME only to the
#                 stimulus NAME, the others run without it
#     --variant, --env-fault   --rtl bench only: a planted defect of the bench (README 8.6, 8.7), every stimulus
#     --stop-at-first          passed to the run of every stimulus
#
# Steps: build; case 00 (this runner's own red test); the scope-rule cases (dv2.exe bad: every planted case must
# FAIL with its rule, the good cases must PASS); generation (dv2.exe gen) and the comparison with the committed
# manifest test/lockstep/d/sets.txt (byte-identical: same stimuli, same md5); then per stimulus the scope check
# (dv2.exe check) and lockstep.exe run.
# Output: "D-V2 CHECK <name> OK|WRONG <detail>" per setup check; per stimulus one line
#   D-RUN set=<set> stim=<name> cores=<n> seed=<s> rows=<rows> md5=<md5> scope=PASS|FAIL retire=<a,b,c>
#         trap=<a,b,c> faults=<specs|none> cmp=full|D verdict=PASS|FAIL RESULT ...   (RESULT ... = the run's last line)
# followed by "  issued <name>: CLASS:k,..." (instructions issued per class, from dv2.exe check) when the scope passed
# then "D-V2 SUMMARY rtl=<side> scope=<D|none> variant=<V|none> env_fault=<F|none> faults=<..> stims=<N> pass=<P>
# fail=<F> checks_ok=<a> checks_wrong=<b>" and "D-V2 RESULT PASS|FAIL". Exit 0 iff PASS (every check OK, at least one
# stimulus, every stimulus scope PASS with exit 0 and the run exit 0 with "RESULT 0 mismatches", or with --scope D
# exit 5 with "RESULT scope=D 0 mismatches in the compared subset"); 1 on FAIL; 2 on a usage error. Logs in $W
# (default _work/d-v2).
#   D_V2_SELFTEST=1: build, then one good stimulus whose expectation is inverted on purpose (it must MISMATCH);
#   the script must then exit 1 with "D-V2 RESULT FAIL" (case 00 of a normal run checks that).
set -u
ROOT=$(pwd)
D=$ROOT/test/lockstep/d
W=${W:-$ROOT/_work/d-v2}
RTL=model SETS=dir1,dir3,rnd1,rnd3 FAULT_ON=
FAULTS=() FSTR=none
SCOPE= VARIANT= ENV_FAULT= STOP=
usage() { echo "usage: run-d.sh [--rtl model|cyclesim|bench] [--scope D] [--sets LIST] [--fault SPEC]... [--fault-on NAME] [--variant V] [--env-fault F] [--stop-at-first]"; exit 2; }
while [ $# -gt 0 ]; do
  case $1 in
    --rtl) [ $# -ge 2 ] || usage; RTL=$2; shift 2 ;;
    --scope) [ $# -ge 2 ] || usage; SCOPE=$2; shift 2 ;;
    --sets) [ $# -ge 2 ] || usage; SETS=$2; shift 2 ;;
    --fault) [ $# -ge 2 ] || usage; FAULTS+=(--fault "$2"); [ "$FSTR" = none ] && FSTR=$2 || FSTR="$FSTR,$2"; shift 2 ;;
    --fault-on) [ $# -ge 2 ] || usage; FAULT_ON=$2; shift 2 ;;
    --variant) [ $# -ge 2 ] || usage; VARIANT=$2; shift 2 ;;
    --env-fault) [ $# -ge 2 ] || usage; ENV_FAULT=$2; shift 2 ;;
    --stop-at-first) STOP=--stop-at-first; shift ;;
    *) usage ;;
  esac
done
case $RTL in model|cyclesim|bench) ;; *) usage ;; esac
case $SCOPE in ''|D) ;; *) usage ;; esac
# the bench has none of the left-out state: it runs only under --scope D (README 8.6)
[ "$RTL" != bench ] || [ "$SCOPE" = D ] || usage
[ "$RTL" = bench ] || { [ -z "$VARIANT" ] && [ -z "$ENV_FAULT" ]; } || usage
[ -n "$FAULT_ON" ] && FSTR="$FSTR@$FAULT_ON"
# the run arguments of every stimulus besides the faults (case 00 passes only --rtl and --scope on)
RUNARGS=()
[ -n "$SCOPE" ] && RUNARGS+=(--scope "$SCOPE")
[ -n "$VARIANT" ] && RUNARGS+=(--variant "$VARIANT")
[ -n "$ENV_FAULT" ] && RUNARGS+=(--env-fault "$ENV_FAULT")
[ -n "$STOP" ] && RUNARGS+=("$STOP")
CMP=full
[ -n "$SCOPE" ] && CMP=$SCOPE
mkdir -p "$W/run" || exit 2
export DUNE_CACHE=disabled
LS=$ROOT/_build/default/tools/lockstep/bin/lockstep.exe
BE=$ROOT/_build/default/test/lockstep/core/bench.exe
DV=$ROOT/_build/default/test/lockstep/d/dv2.exe
cok=0 cwrong=0 n=0 npass=0 nfail=0 fault_hit=0
ok() { cok=$((cok + 1)); local c=$1; shift; echo "D-V2 CHECK $c OK $*"; }
wrong() { cwrong=$((cwrong + 1)); local c=$1; shift; echo "D-V2 CHECK $c WRONG $*"; }
finish() {
  echo "D-V2 SUMMARY rtl=$RTL scope=${SCOPE:-none} variant=${VARIANT:-none} env_fault=${ENV_FAULT:-none} faults=$FSTR stims=$n pass=$npass fail=$nfail checks_ok=$cok checks_wrong=$cwrong"
  if [ "$cwrong" = 0 ] && [ "$nfail" = 0 ] && [ "$n" -gt 0 ]; then echo "D-V2 RESULT PASS"; exit 0; fi
  echo "D-V2 RESULT FAIL"; exit 1
}

# run_one SET NAME CORES SEED ROWS MD5 MIN_RETIRE STIM [INVERT]: one stimulus, one D-RUN line
run_one() {
  local set=$1 name=$2 cores=$3 seed=$4 rows=$5 md5=$6 minr=$7 stim=$8 inv=${9:-0}
  local base=$W/run/$name got scope=FAIL retire=- trap=- issued= src rc res good=0 fl=() fs=none
  n=$((n + 1))
  got=$(md5sum "$stim" 2>/dev/null | cut -d' ' -f1)
  "$DV" check "$stim" --cores "$cores" --min-retire "$minr" < /dev/null > "$base.scope" 2>&1
  src=$?
  if [ "$src" = 0 ] && grep -q '^DSCOPE PASS ' "$base.scope"; then scope=PASS; fi
  retire=$(sed -n 's/.* retire=\([0-9,]*\) .*/\1/p' "$base.scope" | tail -n 1)
  trap=$(sed -n 's/.* trap=\([0-9,]*\) .*/\1/p' "$base.scope" | tail -n 1)
  issued=$(sed -n 's/.* issued=\([^ ]*\)$/\1/p' "$base.scope" | tail -n 1)
  if [ ${#FAULTS[@]} -gt 0 ] && { [ -z "$FAULT_ON" ] || [ "$FAULT_ON" = "$name" ]; }; then
    fl=("${FAULTS[@]}"); fs=$FSTR; fault_hit=$((fault_hit + 1))
  fi
  if [ "$RTL" = bench ]; then
    "$BE" run "$stim" ${RUNARGS[@]+"${RUNARGS[@]}"} ${fl[@]+"${fl[@]}"} < /dev/null > "$base.log" 2>&1
  else
    "$LS" run "$stim" --rtl "$RTL" ${RUNARGS[@]+"${RUNARGS[@]}"} ${fl[@]+"${fl[@]}"} < /dev/null > "$base.log" 2>&1
  fi
  rc=$?
  res=$(tail -n 1 "$base.log")
  if [ -n "$SCOPE" ]; then
    # README 8.9: a scope run passes only with the scope pass line and exit 5 (H.10); case 00 wants MISMATCH, exit 1
    if [ "$inv" = 1 ]; then
      case $res in "RESULT scope=$SCOPE MISMATCH"*) [ "$rc" = 1 ] && good=1 ;; esac
    else
      case $res in "RESULT scope=$SCOPE 0 mismatches in the compared subset"*) [ "$rc" = 5 ] && good=1 ;; esac
    fi
  elif [ "$inv" = 1 ]; then
    case $res in "RESULT MISMATCH"*) [ "$rc" = 1 ] && good=1 ;; esac
  else
    case $res in "RESULT 0 mismatches"*) [ "$rc" = 0 ] && good=1 ;; esac
  fi
  [ "$scope" = PASS ] || good=0
  if [ "$md5" != "-" ] && [ "$got" != "$md5" ]; then good=0; res="md5 $got differs from the manifest's $md5; $res"; fi
  if [ "$good" = 1 ]; then npass=$((npass + 1)); v=PASS; else nfail=$((nfail + 1)); v=FAIL; fi
  echo "D-RUN set=$set stim=$name cores=$cores seed=$seed rows=$rows md5=${got:--} scope=$scope retire=${retire:--} trap=${trap:--} faults=$fs cmp=$CMP verdict=$v $res"
  [ -n "$issued" ] && echo "  issued $name: $issued"
  [ "$scope" = PASS ] || sed 's/^/  /' "$base.scope" | tail -n 3
  [ "$v" = PASS ] || grep -E '^(SELFCHECK FAIL|FIRST-MISMATCH|  MISMATCH|STOP-ROW)' "$base.log" | head -n 6 | sed 's/^/  /'
}

echo "== build"
BT=(./tools/lockstep/bin/lockstep.exe ./test/lockstep/d/dv2.exe)
[ "$RTL" = bench ] && BT+=(./test/lockstep/core/bench.exe)
if dune build "${BT[@]}" > "$W/build.log" 2>&1; then
  ok build "${BT[*]##*/}"
else
  wrong build "(see build.log)"; tail -n 40 "$W/build.log"; finish
fi

if [ "${D_V2_SELFTEST:-0}" = 1 ]; then
  mkdir -p "$W/bad"
  "$DV" bad "$W/bad" > "$W/bad.log" 2>&1
  # inverted on purpose: the good stimulus good-plain is expected to MISMATCH
  run_one selftest good-plain 1 - - - 2 "$W/bad/good-plain.stim" 1
  finish
fi

echo "== 00 the runner's own red test"
SELFARGS=(--rtl "$RTL")
[ -n "$SCOPE" ] && SELFARGS+=(--scope "$SCOPE")
D_V2_SELFTEST=1 W=$W/selftest bash "$0" "${SELFARGS[@]}" > "$W/selftest.log" 2>&1
s0=$?
if [ "$s0" = 1 ] && grep -q '^D-V2 RESULT FAIL$' "$W/selftest.log" && grep -Eq '^D-RUN set=selftest .*verdict=FAIL RESULT (scope=D )?0 mismatches' "$W/selftest.log"; then
  ok 00-runner-exits-nonzero-on-failure "inner exit 1, $(grep '^D-V2 SUMMARY' "$W/selftest.log")"
else
  wrong 00-runner-exits-nonzero-on-failure "inner exit $s0; $(tail -n 3 "$W/selftest.log" | tr '\n' '|')"
fi

echo "== scope rule cases (dv2.exe bad; README 5.2)"
mkdir -p "$W/bad"
if "$DV" bad "$W/bad" > "$W/bad.log" 2>&1 && grep -q '^DBAD OK' "$W/bad.log"; then ok bad-gen "$(tail -n 1 "$W/bad.log")"
else wrong bad-gen "$(tail -n 1 "$W/bad.log")"; fi
nb=0
if [ -f "$W/bad/bad.txt" ]; then
  while read -r bname bcores bmin bexp; do
    case $bname in '#'* | '') continue ;; esac
    nb=$((nb + 1))
    "$DV" check "$W/bad/$bname.stim" --cores "$bcores" --min-retire "$bmin" < /dev/null > "$W/bad/$bname.out" 2>&1
    brc=$?
    last=$(tail -n 1 "$W/bad/$bname.out")
    if [ "$bexp" = PASS ]; then
      if [ "$brc" = 0 ] && [[ $last == "DSCOPE PASS "* ]]; then ok "rule-$bname" "want PASS: $last"
      else wrong "rule-$bname" "want PASS, exit $brc: $last"; fi
    else
      if [ "$brc" = 1 ] && [[ $last == "DSCOPE FAIL "*": $bexp row "* ]]; then ok "rule-$bname" "want $bexp: $last"
      else wrong "rule-$bname" "want exit 1 and FAIL by $bexp, exit $brc: $last"; fi
    fi
  done < "$W/bad/bad.txt"
fi
[ "$nb" -gt 0 ] || wrong rule-cases "no rule case was run"

echo "== generation (dv2.exe gen) and the committed manifest"
rm -rf "$W/gen"
mkdir -p "$W/gen"
if "$DV" gen "$W/gen" > "$W/gen.log" 2> "$W/gen.err" && grep -q '^DGEN OK' "$W/gen.log"; then ok gen "$(tail -n 1 "$W/gen.log")"
else wrong gen "$(tail -n 1 "$W/gen.log")"; tail -n 5 "$W/gen.err"; fi
grep '^dv2: ' "$W/gen.err" | sed 's/^/D-V2 NOTE /'
if [ -f "$D/sets.txt" ]; then
  if [ -f "$W/gen/sets.txt" ] && cmp -s "$D/sets.txt" "$W/gen/sets.txt"; then
    ok manifest "$(grep -vc '^#' "$D/sets.txt") stimuli, generated sets.txt byte-identical to test/lockstep/d/sets.txt"
  else
    wrong manifest "the generated sets.txt differs from test/lockstep/d/sets.txt"
    diff "$D/sets.txt" "$W/gen/sets.txt" 2>&1 | head -n 20 | sed 's/^/  /'
  fi
else
  wrong manifest "test/lockstep/d/sets.txt is missing"
fi

echo "== stimuli (rtl=$RTL faults=$FSTR)"
if [ -f "$W/gen/sets.txt" ]; then
  while read -r set name cores kind seed rows md5 minr src; do
    case $set in '#'* | '') continue ;; esac
    case ",$SETS," in *",$set,"*) ;; *) continue ;; esac
    run_one "$set" "$name" "$cores" "$seed" "$rows" "$md5" "$minr" "$W/gen/$name.stim"
  done < "$W/gen/sets.txt"
  for s in ${SETS//,/ }; do
    k=$(awk -v s="$s" '$1 == s' "$W/gen/sets.txt" | wc -l)
    [ "$k" -gt 0 ] || wrong "set-$s" "no stimulus of set $s in the manifest"
  done
else
  wrong stimuli "no generated manifest"
fi
[ ${#FAULTS[@]} -eq 0 ] || [ "$fault_hit" -gt 0 ] || wrong fault-on "the fault was given to no stimulus (--fault-on $FAULT_ON)"
finish

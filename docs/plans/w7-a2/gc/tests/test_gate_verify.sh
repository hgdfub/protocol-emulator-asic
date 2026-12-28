#!/bin/bash
# W7-N2 MAIN-NOTE-20261208 item 1 (role 乙, 2026-12-08): offline test of run-gc.sh's gate step checking its own kept
# summary line and receipt (gcsum.py --verify-line logs/gate.txt --verify-receipt receipt.tsv -> CHECK verify-line).
# Runs run-gc.sh 'list:… gate' in a scratch copy of the repository root with stubs for the simulation side only:
# gc_prep.py and gc_judge.py are replaced by copies of three kept W7-A1c runs (tests/fixtures: W-04.r03.5N2.3M.p25,
# W-06.r7.8O1.3M.p25, W-02.9E1.3M.p25, all burst-only rows), make by a stub that writes the compiled source list; the
# gate itself (gcsum.py, gcburst.py, burstset.py, lists/burst.txt) is the real code.
#   usage: tools/hostguard/hostguard.sh bash docs/plans/w7-a2/gc/tests/test_gate_verify.sh [RUN_GC_SH]
#   RUN_GC_SH  the run-gc.sh under test (default docs/plans/w7-a2/gc/run-gc.sh); the red run gives the one of ee07baa8
# Stated bad inputs (each must make 'CHECK wrong verify-line' and a non-zero exit):
#   line      the gate's kept summary line edited after the gate wrote it (burst=3 -> burst=0)
#   receipt   one receipt row changed (its first finding column gets ' x')
#   swap      two receipt rows swapped (G19: the receipt is the gate's output in list order, compared byte for byte)
# Unplanted: 'CHECK ok verify-line' with 'GC VERIFY line=match receipt=match verdict=OK', 'CHECK ok gate', exit 0.
# Every run-gc.sh call is bounded (timeout 300 s; a timeout is a FAIL). Python runs through tools/hostguard when it
# exists. Last line: GATEVERIFY-OFFLINE SUMMARY pass=P fail=F; exit 1 if F > 0.
set -u
GCD=$(cd "$(dirname "$0")/.." && pwd)
REPO=$(cd "$GCD/../../../.." && pwd)
RG=${1:-$GCD/run-gc.sh}
RG=$(cd "$(dirname "$RG")" && pwd)/$(basename "$RG")
SCR=${N2_SCRATCH:-${TMPDIR:-/tmp}/w7n2}
mkdir -p "$SCR"
W=$(mktemp -d "$SCR/test_gate_verify.XXXXXX")
[ -n "${N2_KEEP:-}" ] || trap 'rm -rf "$W"' EXIT
REALPY=$(command -v python3)
HG=$REPO/tools/hostguard/hostguard.sh
pass=0 fail=0
res() { if [ "$1" = ok ]; then pass=$((pass + 1)); else fail=$((fail + 1)); fi; echo "GATEVERIFY $2 $1${3:+ - $3}"; }
ROWS="W-04.r03.5N2.3M.p25 W-06.r7.8O1.3M.p25 W-02.9E1.3M.p25"

B=$W/bin; mkdir -p "$B"
cat > "$B/python3" <<EOF
#!/bin/bash
# stub: gc_prep / gc_judge from the fixtures; every other call is the real python3 (through hostguard if present)
FX=$GCD/tests/fixtures
real() { if [ -x "$HG" ]; then "$HG" "$REALPY" -I "\$@"; else "$REALPY" -I "\$@"; fi; }
case "\$*" in
  *gc_prep.py*) while [ \$# -gt 0 ]; do case \$1 in --case) c=\$2;; --out) o=\$2;; esac; shift; done
                cp "\$FX/\$c/plan.json" "\$o/plan.json" && echo "GCPREP ok (fixture \$c)"; exit;;
  *gc_judge.py*) while [ \$# -gt 0 ]; do [ "\$1" = --dir ] && d=\$2; shift; done
                 k=\$(basename "\$d")
                 for f in verdict.json result.json plan.json; do cp "\$FX/\$k/\$f" "\$d/"; done
                 [ -f "\$FX/\$k/judge.vcd.gz" ] && gzip -dc "\$FX/\$k/judge.vcd.gz" > "\$d/judge.vcd"
                 echo "GC run=\$k key=\$k (fixture) as_wanted=\$(grep -q '"as_wanted": true' "\$d/verdict.json" && echo yes || echo NO)"; exit 0;;
  *gcsum.py*--receipt*)
    # the gate's own call (it writes the receipt): planted bad inputs are applied to its outputs here
    out=\$(real "\$@"); rc=\$?
    while [ \$# -gt 0 ]; do [ "\$1" = --receipt ] && rcp=\$2; shift; done
    case "\${T_PLANT:-}" in
      line) out=\$(printf '%s\n' "\$out" | sed '/^GC SUMMARY/s/ burst=3 / burst=0 /');;
      receipt) awk 'BEGIN{FS=OFS="\t"} !/^#/ && !d {\$NF = \$NF " x"; d = 1} {print}' "\$rcp" > "\$rcp.p" && mv "\$rcp.p" "\$rcp";;
      swap) awk '/^#/ {print; next} {r[++n] = \$0} END {t = r[1]; r[1] = r[2]; r[2] = t; for (i = 1; i <= n; i++) print r[i]}' "\$rcp" > "\$rcp.p" && mv "\$rcp.p" "\$rcp";;
    esac
    printf '%s\n' "\$out"; exit \$rc;;
esac
real "\$@"
EOF
cat > "$B/make" <<'EOF'
#!/bin/bash
for a in "$@"; do case $a in SIM_BUILD=*) sb=${a#SIM_BUILD=};; CHIP_V=*) cv=${a#CHIP_V=};; esac; done
mkdir -p "$sb" && printf ':file_names 3;\n    "N/A";\n    "<interactive>";\n    "%s";\n' "$cv" > "$sb/sim.vvp"
echo "GCSIM run=stub complete=True"
EOF
for t in dune iverilog sigrok-cli cocotb-config; do printf '#!/bin/bash\necho "%s stub"\n' "$t" > "$B/$t"; done
chmod +x "$B"/*

mkroot() {   # a scratch root: the gc directory copied (run-gc.sh under test), the rest of the repository linked
  local F=$1 q
  mkdir -p "$F/docs/plans/w7-a2"
  cp -r "$GCD" "$F/docs/plans/w7-a2/gc" && rm -rf "$F/docs/plans/w7-a2/gc/__pycache__" "$F/docs/plans/w7-a2/gc/tests/__pycache__"
  cp "$RG" "$F/docs/plans/w7-a2/gc/run-gc.sh"
  for q in test fw tools hw model probe dune-project; do ln -s "$REPO/$q" "$F/$q"; done
  mkdir -p "$F/docs/plans/w6-f3pre" && ln -s "$REPO/docs/plans/w6-f3pre/P" "$F/docs/plans/w6-f3pre/P"
  for k in $ROWS; do echo "$k $k"; done > "$F/docs/plans/w7-a2/gc/lists/t-verify.txt"
}
run() {   # run NAME [ENV...]: run-gc.sh list + gate in a fresh root -> $W/NAME.log, rc in RC
  local n=$1; shift
  mkroot "$W/$n"
  ( cd "$W/$n" && env PATH="$B:$PATH" "$@" timeout 300 bash docs/plans/w7-a2/gc/run-gc.sh T0 list:lists/t-verify.txt gate ) \
    > "$W/$n.log" 2>&1
  RC=$?
}
has() { grep -qF -- "$2" "$1"; }

run good
[ $RC = 0 ] && has "$W/good.log" "CHECK ok gate: GC SUMMARY listed=3 pass=3 fail=0 skip=0 extra=0 burst=3 verdict=OK" \
  && has "$W/good.log" "CHECK ok verify-line: GC VERIFY line=match receipt=match verdict=OK" \
  && ! grep -q "CHECK wrong" "$W/good.log" && res ok unplanted-green \
  || res FAIL unplanted-green "rc=$RC $(grep -E 'CHECK (wrong|ok gate)|GC VERIFY' "$W/good.log" | head -3 | tr '\n' ' ')"
for p in line receipt swap; do
  run "plant-$p" T_PLANT=$p
  if [ $RC != 0 ] && [ $RC != 124 ] && grep -q "^CHECK wrong verify-line: " "$W/plant-$p.log"; then
    res ok "planted-$p-red" "$(grep '^CHECK wrong verify-line' "$W/plant-$p.log" | cut -c1-160)"
  else
    res FAIL "planted-$p-red" "rc=$RC $(grep -E 'CHECK wrong|verify' "$W/plant-$p.log" | head -2 | tr '\n' ' ')"
  fi
done
# the plants hit the gate's outputs, not its verdict: the gate check itself stays ok in each planted run
for p in line receipt swap; do
  has "$W/plant-$p.log" "CHECK ok gate:" && res ok "planted-$p-gate-unchanged" || res FAIL "planted-$p-gate-unchanged"
done
echo "GATEVERIFY-OFFLINE SUMMARY pass=$pass fail=$fail run_gc=$RG"
[ $fail = 0 ]

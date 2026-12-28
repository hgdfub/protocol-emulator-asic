#!/usr/bin/env bash
# Tests of the Verilator side of the lockstep harness (W4-J, role 乙, 2026-11-22; contract tools/lockstep/README.md
# H.11 and docs/plans/w4-j/README.md sections 2-6, 12). Written before the code. Runs inside protoemu-hdl:w1-locked
# from the root of a tree holding dune-project, model/src, tools/{modelrun,ditto,lockstep,coverage}, hw, tt,
# test/models, test/lockstep/jk and docs/plans/w4-j. One line "OK <case> ..." or "WRONG <case> ..." per case; last line
# "VL-TESTS SUMMARY ok=N wrong=M"; exit 0 iff M = 0, else 1. Logs in $W (default _work/vl-tests).
#   VL_TESTS_SELFTEST=1: only the case "selftest-inverted" (expectation inverted on purpose), the script must exit 1;
#   case 00 of a normal run checks that.
#   VL_TESTS_SKIP_CHIP=1: skip the chip smoke (its own build of tt/src/protoemu_chip.v).
# Every lockstep.exe and bench run here is bounded: lockstep.exe by the stimulus length, the bench by its input; each
# command runs under "timeout 900" so that a hung bench fails its case instead of holding the container.
set -u
ROOT=$(pwd)
W=${W:-$ROOT/_work/vl-tests}
rm -rf "$W"; mkdir -p "$W" || exit 2
export DUNE_CACHE=disabled
B=$ROOT/_build/default
LS=$B/tools/lockstep/bin/lockstep.exe
VG=$B/tools/lockstep/verilator/gen/vgen.exe
GS=$B/tools/lockstep/tests/harness/gen_stims.exe
JK=$B/test/lockstep/jk/jkset.exe
VB=$ROOT/tools/lockstep/verilator/build.sh
SCAN=$ROOT/tools/lockstep/verilator/scan.sh
FA=$ROOT/tools/lockstep/verilator/faithful.sh
SMOKE=$ROOT/tools/lockstep/verilator/chip/run.sh
AG=$ROOT/docs/plans/w4-j/agree.sh
TO="timeout 900"
ok=0 wrong=0
pass() { ok=$((ok + 1)); echo "OK $*"; }
fail() { wrong=$((wrong + 1)); echo "WRONG $*"; }
summary() { echo "VL-TESTS SUMMARY ok=$ok wrong=$wrong"; [ "$wrong" = 0 ] && exit 0; exit 1; }

# case NAME EXIT LAST-PREFIX GREP -- CMD... : exit status EXIT, last line starts with LAST-PREFIX, output contains
# the fixed string GREP (unless "-"). Log $W/NAME.log.
case_() {
  local name=$1 want=$2 prefix=$3 pat=$4; shift 5
  local log=$W/$name.log
  $TO "$@" > "$log" 2>&1
  local rc=$? last
  last=$(tail -n 1 "$log")
  if [ "$rc" != "$want" ]; then fail "$name: exit $rc, want $want; last line: $last"; return; fi
  case "$last" in "$prefix"*) ;; *) fail "$name: last line '$last' does not start with '$prefix'"; return ;; esac
  if [ "$pat" != "-" ] && ! grep -qF -- "$pat" "$log"; then fail "$name: output lacks '$pat'; last line: $last"; return; fi
  pass "$name: $last"
}
# red NAME GREP -- CMD... : exit status not 0 and output contains GREP (unless "-")
red() {
  local name=$1 pat=$2; shift 3
  local log=$W/$name.log
  $TO "$@" > "$log" 2>&1
  local rc=$? last
  last=$(tail -n 1 "$log")
  if [ "$rc" = 0 ]; then fail "$name: exit 0 (want a red run); last line: $last"; return; fi
  if [ "$pat" != "-" ] && ! grep -qF -- "$pat" "$log"; then fail "$name: exit $rc but output lacks '$pat'; last line: $last"; return; fi
  pass "$name: exit $rc; $last"
}
lacks() { if grep -qF -- "$2" "$W/$1.log"; then fail "$1-lacks: output contains '$2'"; else pass "$1-lacks: no '$2'"; fi; }
# same NAME LOG-A LOG-B: the RESULT lines (last lines) of two logs are equal
same() {
  local a b
  a=$(tail -n 1 "$W/$2.log" 2>/dev/null) b=$(tail -n 1 "$W/$3.log" 2>/dev/null)
  if [ -n "$a" ] && [ "$a" = "$b" ]; then pass "$1: '$a'"; else fail "$1: '$a' vs '$b'"; fi
}

echo "== build"
if dune build ./tools/lockstep/bin/lockstep.exe ./tools/lockstep/verilator/gen/vgen.exe \
     ./tools/lockstep/tests/harness/gen_stims.exe ./test/lockstep/jk/jkset.exe ./test/lockstep/rmap/rmapset.exe > "$W/build.log" 2>&1; then
  pass "dune-build"
else
  fail "dune-build (see build.log)"; tail -n 40 "$W/build.log"
fi

if [ "${VL_TESTS_SELFTEST:-0}" = 1 ]; then
  case_ selftest-inverted 0 "VL-INVERTED" - -- sh -c 'echo nothing'
  summary
fi

echo "== 00 the runner's own red test"
VL_TESTS_SELFTEST=1 W=$W/selftest bash "$0" > "$W/selftest.log" 2>&1
src=$?
if [ "$src" = 1 ] && grep -q '^WRONG selftest-inverted' "$W/selftest.log" && grep -q 'VL-TESTS SUMMARY ok=[0-9]* wrong=[1-9]' "$W/selftest.log"; then
  pass "00-runner-exits-nonzero-on-failure: inner run exit $src"
else
  fail "00-runner-exits-nonzero-on-failure: inner run exit $src"
fi

echo "== stimuli"
"$GS" "$W" > "$W/gen.log" 2>&1 && grep -q '^GEN_STIMS OK' "$W/gen.log" && pass "gen-stims" || fail "gen-stims: $(tail -n 1 "$W/gen.log")"
mkdir -p "$W/jk"
"$JK" gen "$W/jk" > "$W/jkgen.log" 2>&1 && [ -s "$W/jk/jk-vis.stim" ] && [ -s "$W/jk/jk-vis0.stim" ] && pass "jk-gen" || fail "jk-gen: $(tail -n 1 "$W/jkgen.log")"
VIS=$W/jk/jk-vis.stim VIS0=$W/jk/jk-vis0.stim
"$LS" convert modelrun "$ROOT/tools/modelrun/test/fixtures/drive20.txt" "$W/drive20.stim" > "$W/conv-drive20.log" 2>&1 || echo "(convert drive20: $(tail -n 1 "$W/conv-drive20.log"))"
sed '/^rows /i dout_preset C701' "$W/drive20.stim" > "$W/preset.stim"

echo "== scan.sh (both Verilog styles)"
cat > "$W/scan-hc.v" <<'EOF'
module m (
    rst_sync_n,
    clock,
    a_in,
    q
);
    input rst_sync_n;
    input clock;
    input [12:0] a_in;
    output [7:0] q;
    wire [7:0] _12;
    reg [7:0] core0_pc;
    reg flag;
    reg [15:0] mem [0:7];
    wire [7:0] core0_pc_alias;
    assign core0_pc_alias = core0_pc;
    assign _12 = a_in[7:0] <= core0_pc ? 8'b0 : a_in[7:0];
    always @(posedge clock or negedge rst_sync_n) begin
        if (rst_sync_n == 0)
            core0_pc <= _12;
        else
            if (flag)
                core0_pc <= _12;
            else
                core0_pc <= _12;
    end
    always @(posedge clock) begin
        flag <= ~flag;
        if (flag) mem[a_in[2:0]] <= {8'b0, core0_pc};
    end
    assign q = core0_pc;
endmodule
EOF
cat > "$W/scan-ys.v" <<'EOF'
module m(clock, rst_sync_n, a_in, q);
  wire [7:0] _000_;
  input clock;
  wire clock;
  input rst_sync_n;
  wire rst_sync_n;
  input [12:0] a_in;
  wire [12:0] a_in;
  output [7:0] q;
  wire [7:0] q;
  reg [7:0] core0_pc;
  reg \u$odd ;
  wire \$auto$mutate.cc:1:x$1 ;
  assign _000_ = a_in[7:0] <= core0_pc;
  always @(posedge clock, negedge rst_sync_n)
    if (!rst_sync_n) core0_pc <= 8'h00;
    else core0_pc <= _000_;
  always @(posedge clock)
    \u$odd  <= ~\u$odd ;
  assign q = core0_pc;
endmodule
EOF
bash "$SCAN" "$W/scan-hc.v" > "$W/scan-hc.out" 2>&1
grep -E '^(reg|in|out|alias) ' "$W/scan-hc.out" | sort > "$W/scan-hc.got"
printf '%s\n' "alias core0_pc_alias core0_pc" "alias q core0_pc" "in a_in 13" "in clock 1" "in rst_sync_n 1" "out q 8" \
  "reg core0_pc 8" "reg flag 1" "reg mem 16" | sort > "$W/scan-hc.want"
if diff "$W/scan-hc.want" "$W/scan-hc.got" > "$W/scan-hc.diff"; then pass "scan-hardcaml"; else fail "scan-hardcaml: $(tr '\n' ' ' < "$W/scan-hc.diff" | cut -c1-300)"; fi
bash "$SCAN" "$W/scan-ys.v" > "$W/scan-ys.out" 2>&1
grep -E '^(reg|in|out) ' "$W/scan-ys.out" | sort > "$W/scan-ys.got"
printf '%s\n' "in a_in 13" "in clock 1" "in rst_sync_n 1" "out q 8" "reg core0_pc 8" 'reg u$odd 1' | sort > "$W/scan-ys.want"
if diff "$W/scan-ys.want" "$W/scan-ys.got" > "$W/scan-ys.diff"; then pass "scan-yosys"; else fail "scan-yosys: $(tr '\n' ' ' < "$W/scan-ys.diff" | cut -c1-300)"; fi
# the public list: named declarations only (no _<n>, no $...)
if grep -q '^decl core0_pc_alias$' "$W/scan-hc.out" && ! grep -q '^decl _12$' "$W/scan-hc.out" \
   && grep -q '^decl u\$odd$' "$W/scan-ys.out" && ! grep -q '^decl \$auto' "$W/scan-ys.out" && ! grep -q '^decl _000_$' "$W/scan-ys.out"; then
  pass "scan-public-names"
else fail "scan-public-names: $(grep -c '^decl ' "$W/scan-hc.out") / $(grep -c '^decl ' "$W/scan-ys.out") decl lines"; fi

echo "== the generator and the build"
case_ vgen-good 0 "VGEN OK" - -- "$VG" boundary "$W/good.v"
n_inst=$(grep -c '^ *RM_IHPSG13_1P_256x16_c2_bm_bist' "$W/good.v" 2>/dev/null)
if grep -q '^module protoemu_boundary' "$W/good.v" 2>/dev/null && [ "$n_inst" = 3 ]; then pass "vgen-good-shape: module protoemu_boundary, 3 macro instances"
else fail "vgen-good-shape: $n_inst macro instances"; fi
case_ vgen-jk 0 "VGEN OK" "core-variant=core=jk_swapped" -- "$VG" boundary "$W/jk.v" --core-variant core=jk_swapped
if [ -s "$W/jk.v" ] && ! cmp -s "$W/good.v" "$W/jk.v"; then pass "vgen-jk-differs"; else fail "vgen-jk-differs"; fi
case_ vgen-unknown 2 "vgen: unknown --core-variant core=nonsense" - -- "$VG" boundary "$W/x.v" --core-variant core=nonsense
case_ vl-build 0 "VL-BUILD OK good" - -- bash "$VB" "$W/good.v" "$W/vgood" good
D=$W/vgood
for f in sim regs.txt ports.txt aliases.txt design.txt public.vlt; do
  [ -s "$D/$f" ] || { fail "vl-build-files: no $f"; continue; }
done
grep -q '^variant good$' "$D/design.txt" 2>/dev/null && pass "vl-build-design-txt" || fail "vl-build-design-txt"
sed 's/^endmodule/  wire syntax error here;\nendmodule/' "$W/good.v" > "$W/broken.v"
case_ vl-build-broken 1 "VL-BUILD FAIL broken" - -- bash "$VB" "$W/broken.v" "$W/vbroken" broken

echo "== mapping and self-check"
"$LS" mapping > "$W/map-default.txt" 2>&1
case_ vl-mapping 0 "internal" "core0.DOUT node prog_sram_0.i_SRAM_1P_behavioral_bm_bist.dr_r" -- "$LS" mapping --rtl verilator
nd=$(diff <(grep -v '^#' "$W/map-default.txt") <(grep -v '^#' "$W/vl-mapping.log") | grep -c '^>')
grep -q '^internal prog_sram_2.i_SRAM_1P_behavioral_bm_bist.memory ' "$W/vl-mapping.log" && [ "$nd" = 6 ] \
  && pass "vl-mapping-six-rows" || fail "vl-mapping-six-rows: $nd differing lines"
case_ vl-selfcheck 0 "SELFCHECK PASS" "rtl=verilator" -- "$LS" selfcheck --rtl verilator --verilator "$D"
case_ vl-selfcheck-cs-map 1 "SELFCHECK FAIL" "SELFCHECK problem node-unresolved core0.DOUT" -- "$LS" selfcheck --rtl verilator --verilator "$D" --mapping "$W/map-default.txt"
sed 's/^input OP .*/input OP no_op_valid no_op_type no_op_addr no_op_data/' "$W/vl-mapping.log" > "$W/map-noop.txt"
case_ vl-selfcheck-noop 1 "SELFCHECK FAIL" "SELFCHECK problem input-unresolved" -- "$LS" selfcheck --rtl verilator --verilator "$D" --mapping "$W/map-noop.txt"

echo "== runs: equal to Cyclesim"
case_ cs-vis 0 "RESULT 0 mismatches" - -- "$LS" run "$VIS" --rtl cyclesim
case_ vl-vis 0 "RESULT 0 mismatches" "rtl=verilator(design good, x-initial zero)" -- "$LS" run "$VIS" --rtl verilator --verilator "$D"
same vl-vis-equals-cs cs-vis vl-vis
case_ cs-vis0 0 "RESULT 0 mismatches" - -- "$LS" run "$VIS0" --rtl cyclesim
case_ vl-vis0 0 "RESULT 0 mismatches" - -- "$LS" run "$VIS0" --rtl verilator --verilator "$D"
same vl-vis0-equals-cs cs-vis0 vl-vis0
case_ vl-preset-dout 0 "RESULT 0 mismatches" " dout_preset=C701" -- "$LS" run "$W/preset.stim" --rtl verilator --verilator "$D" --fault "model-set:core0.DOUT:50945@0"
case_ cs-no-preset-dout 1 "RESULT MISMATCH" "MISMATCH row=0 cycle=rst item=core0.DOUT model=0xC701 " -- "$LS" run "$W/drive20.stim" --rtl cyclesim --fault "model-set:core0.DOUT:50945@0"
case_ vl-no-preset-dout 1 "RESULT MISMATCH" "MISMATCH row=0 cycle=rst item=core0.DOUT model=0xC701 " -- "$LS" run "$W/drive20.stim" --rtl verilator --verilator "$D" --fault "model-set:core0.DOUT:50945@0"
same vl-no-preset-equals-cs cs-no-preset-dout vl-no-preset-dout
case_ cs-fault-pc 1 "RESULT MISMATCH" "item=pc.0" -- "$LS" run "$VIS" --rtl cyclesim --fault set:core0_pc:5
case_ vl-fault-pc 1 "RESULT MISMATCH" "item=pc.0" -- "$LS" run "$VIS" --rtl verilator --verilator "$D" --fault set:core0_pc:5
same vl-fault-pc-equals-cs cs-fault-pc vl-fault-pc
case_ vl-x-seed 0 "RESULT 0 mismatches" "x-initial seed 1)" -- "$LS" run "$VIS" --rtl verilator --verilator "$D" --vl-x-seed 1
same vl-x-seed-equals-zero vl-vis vl-x-seed

echo "== agree.sh"
mkdir -p "$W/ag/cs" "$W/ag/vl" "$W/ag/vlf" "$W/ag/csf"
cp "$W/cs-vis.log" "$W/ag/cs/jk-vis.log" 2>/dev/null; cp "$W/vl-vis.log" "$W/ag/vl/jk-vis.log" 2>/dev/null
cp "$W/cs-fault-pc.log" "$W/ag/csf/jk-vis.log" 2>/dev/null; cp "$W/vl-fault-pc.log" "$W/ag/vlf/jk-vis.log" 2>/dev/null
case_ agree-good 0 "AGREE SUMMARY logs=1 same=1 diff=0 missing=0" - -- bash "$AG" "$W/ag/cs" "$W/ag/vl"
case_ agree-fault-both 0 "AGREE SUMMARY logs=1 same=1 diff=0 missing=0" - -- bash "$AG" "$W/ag/csf" "$W/ag/vlf"
case_ agree-red-one-side 1 "AGREE SUMMARY logs=1 same=0 diff=1 missing=0" "AGREE jk-vis DIFF" -- bash "$AG" "$W/ag/cs" "$W/ag/vlf"
cp "$W/vl-vis0.log" "$W/ag/vl/jk-vis0.log" 2>/dev/null
case_ agree-red-missing 1 "AGREE SUMMARY logs=2 same=1 diff=0 missing=1" "AGREE jk-vis0 MISSING" -- bash "$AG" "$W/ag/cs" "$W/ag/vl"
# a refusal that names the side (r2 2026-11-22, boundary=rxbit_not_routed: the same self-check problem, "on the
# cyclesim side" / "on the verilator side") is the same verdict; another node in the same text is not
mkdir -p "$W/ag/sn-cs" "$W/ag/sn-vl" "$W/ag/sn-vl2"
for d in cs:cyclesim vl:verilator vl2:verilator; do
  n=core0_rxbit; [ "${d%%:*}" = vl2 ] && n=core1_rxbit
  printf 'LOCKSTEP run=x rtl=%s\nSELFCHECK FAIL 3 problems\nRESULT ERROR: self-check failed (3 problems: node-unresolved core0.RXBIT: %s does not resolve on the %s side)\n' "${d#*:}" "$n" "${d#*:}" > "$W/ag/sn-${d%%:*}/x.log"
done
case_ agree-side-name 0 "AGREE SUMMARY logs=1 same=1 diff=0 missing=0" - -- bash "$AG" "$W/ag/sn-cs" "$W/ag/sn-vl"
case_ agree-side-name-red 1 "AGREE SUMMARY logs=1 same=0 diff=1 missing=0" "AGREE x DIFF" -- bash "$AG" "$W/ag/sn-cs" "$W/ag/sn-vl2"

echo "== refusals"
case_ vl-ref-core-variant 2 "RESULT ERROR: --core-variant is for --rtl cyclesim only" - -- "$LS" run "$VIS" --rtl verilator --verilator "$D" --core-variant core=jk_swapped
case_ vl-ref-standin 2 "RESULT ERROR: --standin is for --rtl cyclesim only" - -- "$LS" run "$VIS" --rtl verilator --verilator "$D" --standin comb_read
case_ vl-ref-x-seed-cs 2 "RESULT ERROR: --verilator and --vl-x-seed are for --rtl verilator only" - -- "$LS" run "$VIS" --rtl cyclesim --vl-x-seed 1
case_ vl-ref-no-dir 2 "RESULT ERROR: --rtl verilator needs --verilator DIR" - -- "$LS" run "$VIS" --rtl verilator
mkdir -p "$W/empty"
case_ vl-ref-no-sim 2 "RESULT ERROR: --verilator $W/empty: no bench" - -- "$LS" selfcheck --rtl verilator --verilator "$W/empty"
case_ vl-ref-rtl-build 2 "RESULT ERROR: fault rtl-build:fifo_depth=6: rtl-build is for --rtl model only (README H.6); the verilator side is not rebuilt" - -- "$LS" run "$VIS" --rtl verilator --verilator "$D" --fault rtl-build:fifo_depth=6
case_ vl-ref-bogus-node 2 "RESULT ERROR: fault flip:core0_bogus_q:0: core0_bogus_q is not a node of the verilator side" - -- "$LS" run "$VIS" --rtl verilator --verilator "$D" --fault flip:core0_bogus_q:0
case_ vl-ref-cov-design 2 "RESULT ERROR: --coverage under --rtl verilator needs --cov-design ID" - -- "$LS" run "$VIS" --rtl verilator --verilator "$D" --coverage "$W/c1.cov" --cov-model x
cp -r "$D" "$W/vjkfake" && sed -i 's/^variant good$/variant core=jk_swapped/' "$W/vjkfake/design.txt"
case_ vl-ref-cov-variant 2 "RESULT ERROR: --coverage with a planted RTL defect" - -- "$LS" run "$VIS" --rtl verilator --verilator "$W/vjkfake" --coverage "$W/c2.cov" --cov-model x --cov-design d

# --boundary-variant (README H.11, cyclesim only)
case_ bv-unknown 2 "RESULT ERROR: unknown --boundary-variant nonsense" - -- "$LS" run "$VIS" --rtl cyclesim --boundary-variant nonsense
case_ bv-vl-refused 2 "RESULT ERROR: --boundary-variant is for --rtl cyclesim only" - -- "$LS" run "$VIS" --rtl verilator --verilator "$D" --boundary-variant prog_addr_swapped
case_ bv-cov-refused 2 "RESULT ERROR: --coverage with --boundary-variant" - -- "$LS" run "$VIS" --rtl cyclesim --boundary-variant prog_addr_swapped --coverage "$W/c3.cov" --cov-model x --cov-design d
red bv-cs-red ", boundary-variant prog_addr_swapped)" -- "$LS" run "$VIS" --rtl cyclesim --boundary-variant prog_addr_swapped
case_ bv-good-explicit 0 "RESULT 0 mismatches" - -- "$LS" run "$VIS" --rtl cyclesim --boundary-variant good
if cmp -s "$W/bv-good-explicit.log" "$W/cs-vis.log"; then pass "bv-good-byte-identical"; else fail "bv-good-byte-identical: the output of --boundary-variant good differs from the default"; fi
echo "== planted defects of the bench itself (each must turn a good run red)"
red vl-bad-post-early "RESULT MISMATCH" -- env VL_BENCH_BAD=post-early "$LS" run "$VIS" --rtl verilator --verilator "$D"
red vl-bad-no-reset - -- env VL_BENCH_BAD=no-reset "$LS" run "$VIS" --rtl verilator --verilator "$D" --vl-x-seed 3
red vl-bad-drop-op "RESULT MISMATCH" -- env VL_BENCH_BAD=drop-op "$LS" run "$VIS" --rtl verilator --verilator "$D"
case_ vl-bad-die 2 "RESULT ERROR: exception" - -- env VL_BENCH_BAD=die-at-5 "$LS" run "$VIS" --rtl verilator --verilator "$D"
lacks vl-bad-die "RESULT 0 mismatches"

echo "== bench ends or stops answering (VL18, ruling 61 a; docs/plans/w4-j/README.md 13.1; README H.11 reply bound)"
# case_t T NAME EXIT LAST-PREFIX GREP -- CMD...: as case_, but under "timeout -k 10 T" (T: about three to ten times the
# expected wall, so that a hang fails the case with exit 124); the wall time in seconds goes to $W/NAME.wall
case_t() {
  local t=$1; shift
  local name=$1 want=$2 prefix=$3 pat=$4; shift 5
  local log=$W/$name.log t0 rc last
  t0=$(date +%s)
  timeout -k 10 "$t" "$@" > "$log" 2>&1 < /dev/null
  rc=$?
  echo $(( $(date +%s) - t0 )) > "$W/$name.wall"
  last=$(tail -n 1 "$log")
  if [ "$rc" != "$want" ]; then fail "$name: exit $rc, want $want (wall $(cat "$W/$name.wall") s); last line: $last"; return; fi
  case "$last" in "$prefix"*) ;; *) fail "$name: last line '$last' does not start with '$prefix'"; return ;; esac
  if [ "$pat" != "-" ] && ! grep -qF -- "$pat" "$log"; then fail "$name: output lacks '$pat'; last line: $last"; return; fi
  pass "$name: wall $(cat "$W/$name.wall") s; $last"
}
# alive PIDFILE: 0 iff the process whose pid the file holds still exists and is not a zombie (a zombie has ended)
alive() { local p st; [ -s "$1" ] || return 1; p=$(cat "$1"); st=$(awk '{ print $3 }' "/proc/$p/stat" 2> /dev/null); [ -n "$st" ] && [ "$st" != Z ]; }
EXC='RESULT ERROR: exception Failure("the Verilator bench'
for d in vcut vhang vopen vmute; do mkdir -p "$W/$d" && cp "$D"/*.txt "$W/$d/" 2> /dev/null; done
# role 丁's VL18 bench (docs/plans/w4-ding4/job.sh part V): the bench's input cut after 20000 bytes by head -c
printf '#!/bin/bash\nhead -c 20000 | "%s" "$@"\n' "$D/sim" > "$W/vcut/sim"
# the planted hang behind a wrapper that leaves its pid (exec: the pid is the bench's)
printf '#!/bin/bash\necho $$ > "%s"\nexec env VL_BENCH_BAD=hang-at-5 "%s" "$@"\n' "$W/vhang.pid" "$D/sim" > "$W/vhang/sim"
# the bench ends mid-run (die-at-5) while its wrapper keeps the reply channel open (a sleep in the background, waited for)
printf '#!/bin/bash\necho $$ > "%s"\nVL_BENCH_BAD=die-at-5 "%s" "$@"\nsleep 300 &\necho $! > "%s"\nwait\n' "$W/vopen.pid" "$D/sim" "$W/vopen-sleep.pid" > "$W/vopen/sim"
# no READY at all
printf '#!/bin/bash\necho $$ > "%s"\nexec sleep 300\n' "$W/vmute.pid" > "$W/vmute/sim"
chmod +x "$W/vcut/sim" "$W/vhang/sim" "$W/vopen/sim" "$W/vmute/sim"
case_t 60 vl-cut-head 2 "$EXC" - -- env LOCKSTEP_VL_REPLY_S=5 "$LS" run "$VIS" --rtl verilator --verilator "$W/vcut"
case_t 60 vl-bad-hang 2 "$EXC" "did not answer" -- env LOCKSTEP_VL_REPLY_S=5 "$LS" run "$VIS" --rtl verilator --verilator "$W/vhang"
if alive "$W/vhang.pid"; then fail "vl-bad-hang-reaped: the bench (pid $(cat "$W/vhang.pid")) is still running after lockstep.exe ended"
elif [ -s "$W/vhang.pid" ]; then pass "vl-bad-hang-reaped: the bench (pid $(cat "$W/vhang.pid")) is gone"
else fail "vl-bad-hang-reaped: the wrapper wrote no pid"; fi
case_t 60 vl-ends-wrapper-open 2 "$EXC" - -- env LOCKSTEP_VL_REPLY_S=5 "$LS" run "$VIS" --rtl verilator --verilator "$W/vopen"
if alive "$W/vopen.pid" || alive "$W/vopen-sleep.pid"; then fail "vl-ends-wrapper-open-reaped: the wrapper or its sleep is still running"
else pass "vl-ends-wrapper-open-reaped: wrapper and sleep gone"; fi
case_t 60 vl-mute 2 "$EXC" "READY" -- env LOCKSTEP_VL_REPLY_S=5 "$LS" run "$VIS" --rtl verilator --verilator "$W/vmute"
case_t 150 vl-hang-default 2 "$EXC" "did not answer" -- env -u LOCKSTEP_VL_REPLY_S VL_BENCH_BAD=hang-at-5 "$LS" run "$VIS" --rtl verilator --verilator "$D"
hw=$(cat "$W/vl-hang-default.wall" 2> /dev/null)
if [ -n "$hw" ] && [ "$hw" -ge 55 ] && [ "$hw" -le 100 ]; then pass "vl-hang-default-wall: $hw s (default bound 60 s)"
else fail "vl-hang-default-wall: ${hw:-?} s, want 55 to 100 (default bound 60 s)"; fi
case_t 60 vl-reply-s-bad 2 "RESULT ERROR: exception" "LOCKSTEP_VL_REPLY_S=abc" -- env LOCKSTEP_VL_REPLY_S=abc "$LS" run "$VIS" --rtl verilator --verilator "$D"
# leftovers of a red run (the old code leaves the benches running): killed so that they do not outlive the tests
for f in vhang.pid vopen.pid vopen-sleep.pid vmute.pid; do alive "$W/$f" && kill -9 "$(cat "$W/$f")" 2> /dev/null; done

echo "== bit select and the read map (rmap_ill_bit3, ruling 63; docs/plans/w4-j/README.md 13.4; README H.11 bit select)"
RG=$B/test/lockstep/rmap/rmapset.exe
"$RG" gen "$W/rmap" > "$W/rmapgen.log" 2>&1
if grep -q '^RMAPGEN OK' "$W/rmapgen.log"; then pass "rmap-gen: $(grep '^RMAPSET CHECK' "$W/rmapgen.log" | cut -c1-120)"
else fail "rmap-gen: $(tail -n 1 "$W/rmapgen.log")"; fi
case_ rmap-bad 0 "RMAPBAD OK" - -- "$RG" bad
RST=$W/rmap/rmap-ill.stim MCS=$W/rmap/map-rmap-cyclesim.txt MVL=$W/rmap/map-rmap-verilator.txt
case_ cs-rmap-good 0 "RESULT 0 mismatches" - -- "$LS" run "$RST" --rtl cyclesim --mapping "$MCS"
case_ vl-rmap-good 0 "RESULT 0 mismatches" - -- "$LS" run "$RST" --rtl verilator --verilator "$D" --mapping "$MVL"
case_ cs-rmap-kill 1 "RESULT MISMATCH" "item=core0.ILL" -- "$LS" run "$RST" --rtl cyclesim --boundary-variant rmap_ill_bit3 --mapping "$MCS"
"$VG" boundary "$W/rmapv.v" --boundary-variant rmap_ill_bit3 > "$W/vgen-rmapv.log" 2>&1
VL_VARIANT=boundary=rmap_ill_bit3 VL_OPT=-O0 bash "$VB" "$W/rmapv.v" "$W/vrmap" rmapv > "$W/vl-build-rmapv.log" 2>&1
grep -q '^VL-BUILD OK' "$W/vl-build-rmapv.log" && pass "vl-build-rmapv: $(tail -n 1 "$W/vl-build-rmapv.log")" || fail "vl-build-rmapv: $(tail -n 1 "$W/vl-build-rmapv.log")"
case_ vl-rmap-kill 1 "RESULT MISMATCH" "item=core0.ILL" -- "$LS" run "$RST" --rtl verilator --verilator "$W/vrmap" --mapping "$MVL"
mkdir -p "$W/ag/rk-cs" "$W/ag/rk-vl"
cp "$W/cs-rmap-kill.log" "$W/ag/rk-cs/rmap-ill.log" 2> /dev/null; cp "$W/vl-rmap-kill.log" "$W/ag/rk-vl/rmap-ill.log" 2> /dev/null
# the same verdict, and that verdict a kill on both sides
bash "$AG" "$W/ag/rk-cs" "$W/ag/rk-vl" > "$W/agree-rmap-kill.log" 2>&1
if [ "$(tail -n 1 "$W/agree-rmap-kill.log")" = "AGREE SUMMARY logs=1 same=1 diff=0 missing=0" ] && grep -q '^RESULT MISMATCH' "$W/ag/rk-cs/rmap-ill.log" \
   && grep -q '^RESULT MISMATCH' "$W/ag/rk-vl/rmap-ill.log"; then pass "agree-rmap-kill: SAME, both RESULT MISMATCH"
else fail "agree-rmap-kill: $(tail -n 1 "$W/agree-rmap-kill.log"); cs: $(grep -m1 '^RESULT' "$W/ag/rk-cs/rmap-ill.log" | cut -c1-80); vl: $(grep -m1 '^RESULT' "$W/ag/rk-vl/rmap-ill.log" | cut -c1-80)"; fi
# the range of i, one case per side: the last bit of rmap resolves (self-check PASS) and one past it does not
# (self-check FAIL naming it)
for s in cs vl; do
  if [ $s = cs ]; then m=$MCS side=(--rtl cyclesim); else m=$MVL side=(--rtl verilator --verilator "$D"); fi
  sed 's/^core0\.ILL node rmap\[148\]$/core0.ILL node rmap[1023]/' "$m" > "$W/map-$s-1023.txt"
  sed 's/^core0\.ILL node rmap\[148\]$/core0.ILL node rmap[1024]/' "$m" > "$W/map-$s-1024.txt"
  if grep -q '^core0\.ILL node rmap\[1023\]$' "$W/map-$s-1023.txt" && grep -q '^core0\.ILL node rmap\[1024\]$' "$W/map-$s-1024.txt"; then
    "$LS" selfcheck "${side[@]}" --mapping "$W/map-$s-1023.txt" > "$W/$s-bitsel-1023.log" 2>&1; r1=$?
    "$LS" selfcheck "${side[@]}" --mapping "$W/map-$s-1024.txt" > "$W/$s-bitsel-1024.log" 2>&1; r2=$?
    if [ $r1 = 0 ] && tail -n 1 "$W/$s-bitsel-1023.log" | grep -q '^SELFCHECK PASS' && [ $r2 = 1 ] \
       && grep -qF 'node-unresolved core0.ILL: rmap[1024] does not resolve' "$W/$s-bitsel-1024.log"; then pass "$s-bitsel-range: rmap[1023] PASS, rmap[1024] unresolved"
    else fail "$s-bitsel-range: rmap[1023] exit $r1 '$(tail -n 1 "$W/$s-bitsel-1023.log")', rmap[1024] exit $r2 '$(grep -m1 'node-unresolved core0.ILL' "$W/$s-bitsel-1024.log" | cut -c1-100)'"; fi
  else fail "$s-bitsel-range: the read-map mapping has no row 'core0.ILL node rmap[148]'"; fi
done

echo "== replay"
rm -f "$W/rec.txt"
case_ vl-record 0 "RESULT 0 mismatches" - -- env LOCKSTEP_VL_RECORD="$W/rec.txt" "$LS" run "$VIS0" --rtl verilator --verilator "$D"
nrows=$(grep -c '^A ' "$W/rec.txt" 2>/dev/null)
case_ vl-replay 0 "VL-REPLAY rows=$nrows repeat=2 cycles=$((2 * ${nrows:-0}))" - -- "$D/sim" --replay "$W/rec.txt" 2

echo "== faithfulness (generated boundary vs tt/src/protoemu_chip.v)"
case_ faithful-good 0 "VL-FAITHFUL OK" - -- bash "$FA" "$W/good.v" "$ROOT/tt/src/protoemu_chip.v"
r1=$(bash "$SCAN" "$W/good.v" | awk '$1 == "reg" && $2 ~ /^core0_/ { print $2; exit }')
sed "s/\\b$r1\\b/${r1}_renamed/g" "$W/good.v" > "$W/faith-rename.v"
case_ faithful-red-rename 1 "VL-FAITHFUL DIFF" "${r1}_renamed" -- bash "$FA" "$W/faith-rename.v" "$ROOT/tt/src/protoemu_chip.v"
awk 'BEGIN { d = 0 } !d && /^ *reg \[[0-9]+:0\] u_boundary\$/ { match($0, /\[[0-9]+:/); n = substr($0, RSTART + 1, RLENGTH - 2) + 1; sub(/\[[0-9]+:/, "[" n ":"); d = 1 } { print }' \
  "$ROOT/tt/src/protoemu_chip.v" > "$W/faith-width.v"
case_ faithful-red-width 1 "VL-FAITHFUL DIFF" "width=1" -- bash "$FA" "$W/good.v" "$W/faith-width.v"

if [ "${VL_TESTS_SKIP_CHIP:-0}" != 1 ]; then
  echo "== chip smoke (tt/src/protoemu_chip.v + wrapper + models)"
  case_ chip-smoke 0 "CHIP-SMOKE PASS" - -- bash "$SMOKE" "$W/chip"
  case_ chip-smoke-red 1 "CHIP-SMOKE FAIL" "cycles off step 2" -- bash "$SMOKE" "$W/chip" --bad-step 2
fi

summary

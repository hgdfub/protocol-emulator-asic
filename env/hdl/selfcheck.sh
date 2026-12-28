#!/usr/bin/env bash
# protoemu-hdl image self-check. Runs inside the image as the unprivileged user:
#   docker run --rm protoemu-hdl:<tag> bash /opt/protoemu/selfcheck.sh
# Every judge is run on a known-good input (must be green) AND a known-bad input (must be
# red, and red for the expected reason); any deviation is a FAIL. Exit 0 only when all
# checks pass. Sources: /opt/protoemu/selfcheck (copied from env/hdl/selfcheck at build),
# or the directory given as $1. Work happens in a fresh temp directory, which is kept on
# failure (path printed) and removed on success.
set -uo pipefail

SRC=${1:-/opt/protoemu/selfcheck}
: "${PROTOEMU_OCAML_VERSION:?}" "${PROTOEMU_OCS_DATE:?}" "${PROTOEMU_COCOTB_VERSION:?}"
: "${PROTOEMU_PYTEST_VERSION:?}" "${PROTOEMU_VERILATOR_MIN:?}" "${PROTOEMU_TT_IVERILOG_BIN:?}"
: "${PROTOEMU_TT_IVERILOG_VERSION:?}" "${OSS_CAD_SUITE:?}"

# opam switch environment (the image ENTRYPOINT is `opam exec --`, but do not depend on it)
if ! command -v dune >/dev/null 2>&1 && command -v opam >/dev/null 2>&1; then
  eval "$(opam env)"
fi

W=$(mktemp -d "${TMPDIR:-/tmp}/hdl-selfcheck.XXXXXX")
LOG="$W/log"
mkdir -p "$LOG"
fails=0
pass() { echo "PASS  $*"; }
fail() { echo "FAIL  $*"; fails=$((fails + 1)); }
# run NAME CMD... : run in the current directory, output to $LOG/NAME.txt, return the rc
run() {
  local name=$1; shift
  "$@" >"$LOG/$name.txt" 2>&1
  local rc=$?
  echo "      [$name] rc=$rc ($LOG/$name.txt)"
  return $rc
}
show() { sed 's/^/      | /' "$LOG/$1.txt" | tail -n "${2:-15}"; }

echo "== protoemu-hdl selfcheck $(date -u +%Y-%m-%dT%H:%M:%SZ) work=$W"

# ---------------------------------------------------------------- 0. tool identity
echo "-- 0. tool identity"
v=$(ocamlc -version 2>/dev/null)
[ "$v" = "$PROTOEMU_OCAML_VERSION" ] && pass "ocaml $v" || fail "ocaml '$v' != $PROTOEMU_OCAML_VERSION"
for pv in hardcaml=v0.17.1 ppx_hardcaml=v0.17.1 hardcaml_waveterm=v0.17.0; do
  p=${pv%%=*} want=${pv#*=}
  got=$(opam show --field=installed-version "$p" 2>/dev/null | tr -d '" ')
  [ "$got" = "$want" ] && pass "opam $p $got" || fail "opam $p '$got' != $want"
done
got=$(opam show --field=installed-version ppx_expect 2>/dev/null | tr -d '" ')
case "$got" in v0.17.*) pass "opam ppx_expect $got" ;; *) fail "opam ppx_expect '$got' not v0.17.x" ;; esac
command -v dune >/dev/null && pass "dune $(dune --version)" || fail "dune not on PATH"
echo "      opam $(opam --version 2>&1)"

got=$(cat "$OSS_CAD_SUITE/VERSION" 2>/dev/null)
[ "$got" = "$PROTOEMU_OCS_DATE" ] && pass "oss-cad-suite VERSION $got" || fail "oss-cad-suite VERSION '$got' != $PROTOEMU_OCS_DATE"
vl=$(verilator --version 2>&1 | head -n 1)
vnum=$(echo "$vl" | awk '{print $2}')
if awk -v a="$vnum" -v b="$PROTOEMU_VERILATOR_MIN" 'BEGIN {
     split(a, x, "."); split(b, y, ".");
     if (x[1] == "" || x[2] == "") exit 1;
     exit !((x[1] + 0 > y[1] + 0) || (x[1] + 0 == y[1] + 0 && x[2] + 0 >= y[2] + 0)) }'; then
  pass "verilator $vnum >= $PROTOEMU_VERILATOR_MIN ($vl)"
else
  fail "verilator '$vl' not >= $PROTOEMU_VERILATOR_MIN"
fi
for t in yosys sby eqy yosys-smtbmc yices-smt2; do
  command -v "$t" >/dev/null && pass "$t at $(command -v "$t")" || fail "$t not on PATH"
done
echo "      $(yosys -V 2>&1 | head -n 1)"
echo "      $(sby --version 2>&1 | head -n 1) / $(eqy --version 2>&1 | head -n 1)"
# iverilog: the Tiny Tapeout 13.0 build (same as the official test jobs) must win over the
# one bundled in OSS CAD Suite
for t in iverilog vvp; do
  got=$(command -v "$t")
  [ "$got" = "$PROTOEMU_TT_IVERILOG_BIN/$t" ] && pass "$t resolves to $got" || fail "$t resolves to '$got', not $PROTOEMU_TT_IVERILOG_BIN/$t"
done
got=$(iverilog -V 2>&1 | head -n 1)
case "$got" in *"version $PROTOEMU_TT_IVERILOG_VERSION "*) pass "$got" ;; *) fail "iverilog -V '$got' is not version $PROTOEMU_TT_IVERILOG_VERSION" ;; esac
got=$(cocotb-config --version 2>/dev/null)
[ "$got" = "$PROTOEMU_COCOTB_VERSION" ] && pass "cocotb $got ($(command -v cocotb-config))" || fail "cocotb-config --version '$got' != $PROTOEMU_COCOTB_VERSION ($(command -v cocotb-config))"
got=$(pytest --version 2>&1 | head -n 1)
case "$got" in *" $PROTOEMU_PYTEST_VERSION"*) pass "$got" ;; *) fail "pytest '$got' != $PROTOEMU_PYTEST_VERSION" ;; esac

# ---------------------------------------------------------------- 1. build
echo "-- 1. dune build (Hardcaml + ppx_hardcaml + hardcaml_waveterm + ppx_expect)"
cp -r "$SRC" "$W/src"
cd "$W/src" || exit 1
if run build dune build --root .; then pass "dune build"; else fail "dune build"; show build 40; fi
EXE="$W/src/_build/default/bin/selfcheck_main.exe"

# ---------------------------------------------------------------- 2. Verilog generation
echo "-- 2. Verilog generation"
mkdir -p "$W/v/good" "$W/v/good2" "$W/v/mutant"
run gen_good "$EXE" verilog good "$W/v/good/counter4.v" \
  && run gen_good2 "$EXE" verilog good "$W/v/good2/counter4.v" \
  && run gen_mutant "$EXE" verilog mutant "$W/v/mutant/counter4.v"
if grep -q '^module counter4' "$W/v/good/counter4.v" 2>/dev/null && grep -q '^module counter4' "$W/v/mutant/counter4.v" 2>/dev/null; then
  pass "Verilog written (good $(wc -l <"$W/v/good/counter4.v") lines, sha256 $(sha256sum "$W/v/good/counter4.v" | cut -c1-16))"
else
  fail "Verilog not generated"
fi
# V0 in miniature: regenerating the same design is byte-identical; the mutant differs
cmp -s "$W/v/good/counter4.v" "$W/v/good2/counter4.v" && pass "regenerated Verilog byte-identical" || fail "regenerated Verilog differs"
cmp -s "$W/v/good/counter4.v" "$W/v/mutant/counter4.v" && fail "mutant Verilog identical to good (negative control is void)" || pass "mutant Verilog differs from good"

# ---------------------------------------------------------------- 3. Cyclesim assertion test
echo "-- 3. Cyclesim vs spec-derived model"
run sim_good "$EXE" sim good; rc=$?
if [ $rc -eq 0 ] && grep -q 'SIM good: .* mismatches=0 ' "$LOG/sim_good.txt"; then
  pass "good design: $(grep '^SIM good' "$LOG/sim_good.txt")"
else
  fail "good design rc=$rc"; show sim_good
fi
run sim_mutant "$EXE" sim mutant; rc=$?
if [ $rc -eq 1 ] && grep -Eq 'SIM mutant: .* mismatches=[1-9][0-9]* ' "$LOG/sim_mutant.txt"; then
  pass "mutant rejected by the assertion: $(grep '^SIM mutant' "$LOG/sim_mutant.txt")"
else
  fail "mutant NOT rejected by the assertion (rc=$rc, want 1 with mismatches>0)"; show sim_mutant
fi
run sim_portreset "$EXE" sim good-portreset; rc=$?
if [ $rc -eq 1 ] && grep -Eq 'SIM good-portreset: .* mismatches=[1-9][0-9]* ' "$LOG/sim_portreset.txt"; then
  pass "canary: Cyclesim ignores the async reset port (model rst_n with Cyclesim.reset): $(grep '^SIM good-portreset' "$LOG/sim_portreset.txt")"
else
  fail "canary changed: driving rst_n through the port now resets in Cyclesim (rc=$rc); revisit the reset model"; show sim_portreset
fi

# ---------------------------------------------------------------- 4. ppx_expect
echo "-- 4. ppx_expect (regression smoke; a wrong expectation must fail)"
if run expect_good dune runtest --root . expect_good; then pass "expect_good"; else fail "expect_good"; show expect_good 30; fi
run expect_neg dune runtest --root . expect_neg; rc=$?
if [ $rc -ne 0 ] && grep -q '(1 2 3 4 5)' "$LOG/expect_neg.txt"; then
  pass "wrong expectation rejected with a diff showing the actual output (rc=$rc)"
else
  fail "wrong expectation NOT rejected as expected (rc=$rc)"; show expect_neg 30
fi

# ---------------------------------------------------------------- 5. Verilator lint
echo "-- 5. verilator --lint-only (default warnings, all fatal)"
cd "$W/v/good" || exit 1
run lint_good verilator --lint-only counter4.v; rc=$?
[ $rc -eq 0 ] && pass "generated Verilog lints clean" || { fail "generated Verilog lint rc=$rc"; show lint_good; }
cd "$W/src/lint" || exit 1
run lint_bad verilator --lint-only bad_width.v; rc=$?
if [ $rc -ne 0 ] && grep -q '%Warning-WIDTH' "$LOG/lint_bad.txt"; then
  pass "width-truncation control rejected (rc=$rc, $(grep -m1 -o '%Warning-WIDTH[A-Z]*' "$LOG/lint_bad.txt"))"
else
  fail "width-truncation control NOT rejected (rc=$rc)"; show lint_bad
fi

# ---------------------------------------------------------------- 6. SymbiYosys
echo "-- 6. SymbiYosys (prove / false-claim BMC / cover)"
sby_case() { # NAME VERILOG_DIR SBYFILE WANT_STATUS
  local name=$1 vdir=$2 sbyf=$3 want=$4 d="$W/f/$1"
  mkdir -p "$d" && cp "$W/src/formal/"*.sv "$W/src/formal/$sbyf" "$d/" && cp "$vdir/counter4.v" "$d/"
  cd "$d" || return 1
  run "sby_$name" sby -f "$sbyf"
  local wd="${sbyf%.sby}" st
  st=$(awk '{print $1}' "$d/$wd/status" 2>/dev/null)
  echo "      [sby_$name] status=${st:-<none>}"
  if [ "$st" != "$want" ]; then
    fail "sby $name: status '${st:-none}', want $want"; show "sby_$name" 25; return 1
  fi
  if [ "$want" = FAIL ] && ! ls "$d/$wd"/engine_*/trace*.vcd >/dev/null 2>&1; then
    fail "sby $name: FAIL without a counterexample trace"; return 1
  fi
  pass "sby $name: $st"
}
sby_case prove_good "$W/v/good" prove.sby PASS
sby_case prove_mutant "$W/v/mutant" prove.sby FAIL
sby_case neg_reach "$W/v/good" neg.sby FAIL
sby_case cover_reach "$W/v/good" cover.sby PASS

# ---------------------------------------------------------------- 7. cocotb + iverilog
echo "-- 7. cocotb $PROTOEMU_COCOTB_VERSION + TT iverilog on the generated Verilog"
cocotb_case() { # NAME VERILOG_DIR WANT(pass|fail)
  local name=$1 vdir=$2 want=$3 d="$W/c/$1"
  mkdir -p "$d" && cp "$W/src/cocotb/"* "$d/" && cp "$vdir/counter4.v" "$d/"
  cd "$d" || return 1
  run "cocotb_$name" make; local rc=$?
  local tests failures
  tests=$(grep -c '<testcase' results.xml 2>/dev/null); tests=${tests:-0}
  failures=$(grep -c '<failure' results.xml 2>/dev/null); failures=${failures:-0}
  echo "      [cocotb_$name] testcases=$tests failures=$failures"
  if [ "$want" = pass ] && [ $rc -eq 0 ] && [ "$tests" -ge 1 ] && [ "$failures" -eq 0 ]; then
    pass "cocotb $name passes"
  elif [ "$want" = fail ] && [ $rc -ne 0 ] && [ "$tests" -ge 1 ] && [ "$failures" -ge 1 ]; then
    pass "cocotb $name rejected by the test assertion"
  else
    fail "cocotb $name: rc=$rc testcases=$tests failures=$failures, want $want"; show "cocotb_$name" 30
  fi
}
cocotb_case good "$W/v/good" pass
cocotb_case mutant "$W/v/mutant" fail

# ---------------------------------------------------------------- summary
echo "== solver/tool versions (informational)"
for t in yices-smt2 z3 boolector bitwuzla; do
  command -v "$t" >/dev/null && echo "      $t: $($t --version 2>&1 | head -n 1)"
done
cd /
if [ "$fails" -eq 0 ]; then
  echo "== SELFCHECK PASS (all good inputs green, all negative controls red)"
  rm -rf "$W"
  exit 0
fi
echo "== SELFCHECK FAIL: $fails check(s) failed; logs kept in $W"
exit 1

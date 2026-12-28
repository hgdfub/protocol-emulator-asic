#!/usr/bin/env bash
# Tests the control flow of selfcheck.sh without any real toolchain: every tool is replaced
# by a stub whose behaviour is switched by STUB_* variables. Scenario "all-correct" must
# make selfcheck.sh exit 0; every other scenario makes exactly one judge blind or one tool
# wrong, and selfcheck.sh must then exit 1 and name that check. Runs on the dev machine
# with bash + coreutils only (no docker, nothing installed).
#   usage: selfcheck-harness-test.sh [path/to/selfcheck.sh]
set -uo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
SELFCHECK=${1:-$HERE/selfcheck.sh}
T=$(mktemp -d "${TMPDIR:-/tmp}/hdl-harness.XXXXXX")
trap 'rm -rf "$T"' EXIT
STUB=$T/bin TT=$T/tt OCS=$T/ocs
mkdir -p "$STUB" "$TT" "$OCS"
printf '20260927' >"$OCS/VERSION"

stub() { cat >"$1/$2"; chmod +x "$1/$2"; }

stub "$STUB" ocamlc <<'EOF'
#!/usr/bin/env bash
echo "${STUB_OCAML:-5.3.0}"
EOF
stub "$STUB" opam <<'EOF'
#!/usr/bin/env bash
case "$*" in
  --version) echo 2.5.0 ;;
  env) : ;;
  "show --field=installed-version hardcaml") echo "${STUB_HARDCAML:-v0.17.1}" ;;
  "show --field=installed-version ppx_hardcaml") echo v0.17.1 ;;
  "show --field=installed-version hardcaml_waveterm") echo v0.17.0 ;;
  "show --field=installed-version ppx_expect") echo v0.17.3 ;;
  *) echo "opam stub: unexpected $*" >&2; exit 9 ;;
esac
EOF
# the Hardcaml driver executable that `dune build` "produces"
stub "$T" selfcheck_main.exe <<'EOF'
#!/usr/bin/env bash
case "$1 $2" in
  "verilog good") printf 'module counter4 (clock, rst_n, clear, enable, count);\n// +1 %s\nendmodule\n' "${STUB_NONDET:+$RANDOM$RANDOM}" >"$3" ;;
  "verilog mutant") printf 'module counter4 (clock, rst_n, clear, enable, count);\n// mutant +2\nendmodule\n' >"$3" ;;
  "sim good") echo "SIM good: cycles=2000 mismatches=0 first=none wraps=40 clears=30 resets=15"; exit 0 ;;
  "sim mutant")
    if [ -n "${STUB_SIM_BLIND:-}" ]; then echo "SIM mutant: cycles=2000 mismatches=0 first=none wraps=40 clears=30 resets=15"; exit 0; fi
    echo "SIM mutant: cycles=2000 mismatches=1500 first=cycle 3 got 2 expected 1 wraps=20 clears=30 resets=15"; exit 1 ;;
esac
EOF
stub "$STUB" dune <<EOF
#!/usr/bin/env bash
case "\$*" in
  --version) echo 3.24.2 ;;
  "build --root .") mkdir -p _build/default/bin && cp "$T/selfcheck_main.exe" _build/default/bin/ ;;
  "runtest --root . expect_good") exit 0 ;;
  "runtest --root . expect_neg")
    [ -n "\${STUB_EXPECT_BLIND:-}" ] && exit 0
    echo '-|  [%expect {| (1 2 3 4 6) |}]'; echo '+|  [%expect {| (1 2 3 4 5) |}]'; exit 1 ;;
  *) echo "dune stub: unexpected \$*" >&2; exit 9 ;;
esac
EOF
stub "$STUB" verilator <<'EOF'
#!/usr/bin/env bash
case "$1" in
  --version) echo "Verilator ${STUB_VERILATOR:-5.053} devel rev stub" ;;
  --lint-only)
    if [ "$2" = bad_width.v ] && [ -z "${STUB_LINT_BLIND:-}" ]; then
      echo "%Warning-WIDTHTRUNC: bad_width.v:7:12: Operator ASSIGNW expects 4 bits"; exit 1
    fi
    exit 0 ;;
esac
EOF
for t in yosys eqy yosys-smtbmc yices-smt2; do
  printf '#!/usr/bin/env bash\necho "%s stub 1.0"\n' "$t" | stub "$STUB" "$t"
done
stub "$STUB" sby <<'EOF'
#!/usr/bin/env bash
[ "$1" = --version ] && { echo "SBY stub"; exit 0; }
f=$2; wd=${f%.sby}; mkdir -p "$wd/engine_0"
mut=0; grep -q mutant counter4.v && mut=1
case "$wd" in
  prove) if [ $mut = 1 ]; then st=FAIL; [ -n "${STUB_SBY_BLIND:-}" ] && st=PASS; else st=${STUB_PROVE_GOOD_STATUS:-PASS}; fi ;;
  neg) st=${STUB_NEG_STATUS:-FAIL} ;;
  cover) st=${STUB_COVER_STATUS:-PASS} ;;
esac
if [ $st = FAIL ] && ! { [ "$wd" = neg ] && [ -n "${STUB_NEG_NOTRACE:-}" ]; }; then echo vcd >"$wd/engine_0/trace.vcd"; fi
echo "$st 0 1" >"$wd/status"
[ $st = PASS ] && exit 0 || exit 2
EOF
stub "$STUB" cocotb-config <<'EOF'
#!/usr/bin/env bash
echo "${STUB_COCOTB:-2.0.1}"
EOF
stub "$STUB" pytest <<'EOF'
#!/usr/bin/env bash
echo "pytest 8.4.2"
EOF
stub "$STUB" make <<'EOF'
#!/usr/bin/env bash
if grep -q mutant counter4.v && [ -z "${STUB_COCOTB_BLIND:-}" ]; then
  printf '<testsuites><testsuite><testcase name="t"><failure/></testcase></testsuite></testsuites>\n' >results.xml; exit 2
fi
printf '<testsuites><testsuite><testcase name="t"/></testsuite></testsuites>\n' >results.xml
EOF
for t in iverilog vvp; do
  printf '#!/usr/bin/env bash\necho "Icarus Verilog version 13.0 (stable) (stub)"\n' | stub "$TT" "$t"
done
mkdir -p "$T/ocsbin"
for t in iverilog vvp; do
  printf '#!/usr/bin/env bash\necho "Icarus Verilog version 14.0 (devel) (stub)"\n' | stub "$T/ocsbin" "$t"
done

# scenario NAME EXPECTED_RC EXPECTED_FAIL_PATTERN [VAR=VALUE ...]
failures=0
scenario() {
  local name=$1 want=$2 pat=$3; shift 3
  local path="$STUB:$TT:/usr/bin:/bin"
  local extra=() wantn=1
  for kv in "$@"; do
    case "$kv" in
      OCS_IVERILOG_FIRST=1) path="$STUB:$T/ocsbin:$TT:/usr/bin:/bin" ;;
      NFAIL=*) wantn=${kv#NFAIL=} ;;
      *) extra+=("$kv") ;;
    esac
  done
  local out rc
  out=$(env -i HOME="$T" TMPDIR="$T" PATH="$path" \
    PROTOEMU_OCAML_VERSION=5.3.0 PROTOEMU_OCS_DATE=20260927 PROTOEMU_COCOTB_VERSION=2.0.1 \
    PROTOEMU_PYTEST_VERSION=8.4.2 PROTOEMU_VERILATOR_MIN=5.036 PROTOEMU_TT_IVERILOG_BIN="$TT" \
    PROTOEMU_TT_IVERILOG_VERSION=13.0 OSS_CAD_SUITE="$OCS" "${extra[@]}" \
    bash "$SELFCHECK" "$HERE/selfcheck" 2>&1)
  rc=$?
  local nfail
  nfail=$(printf '%s\n' "$out" | grep -c '^FAIL ')
  if [ "$rc" -ne "$want" ]; then
    echo "RED   $name: selfcheck rc=$rc, want $want"; failures=$((failures + 1))
    printf '%s\n' "$out" | grep -E '^(FAIL|==)' | sed 's/^/        /'
  elif [ "$want" -ne 0 ] && ! printf '%s\n' "$out" | grep -E "^FAIL .*$pat" >/dev/null; then
    echo "RED   $name: rc=$rc but no FAIL line matching /$pat/"; failures=$((failures + 1))
    printf '%s\n' "$out" | grep -E '^(FAIL|==)' | sed 's/^/        /'
  elif [ "$want" -ne 0 ] && [ "$nfail" -ne "$wantn" ]; then
    echo "RED   $name: expected exactly $wantn FAIL line(s), got $nfail"; failures=$((failures + 1))
    printf '%s\n' "$out" | grep -E '^FAIL' | sed 's/^/        /'
  else
    echo "GREEN $name (rc=$rc${pat:+, FAIL matches /$pat/})"
  fi
}

scenario all-correct            0 ''
scenario ocaml-version          1 'ocaml'                    STUB_OCAML=5.4.0
scenario hardcaml-version       1 'opam hardcaml'            STUB_HARDCAML=v0.17.0
scenario verilator-too-old      1 'verilator'                STUB_VERILATOR=5.030
scenario cocotb-version         1 'cocotb-config'            STUB_COCOTB=2.1.0
# iverilog and vvp both resolve wrongly and -V reports 14.0: three FAIL lines
scenario ocs-iverilog-shadows   1 'iverilog resolves'        OCS_IVERILOG_FIRST=1 NFAIL=3
scenario verilog-nondeterminism 1 'regenerated Verilog'      STUB_NONDET=1
scenario cyclesim-judge-blind   1 'mutant NOT rejected'      STUB_SIM_BLIND=1
scenario expect-judge-blind     1 'wrong expectation NOT'    STUB_EXPECT_BLIND=1
scenario lint-judge-blind       1 'width-truncation control' STUB_LINT_BLIND=1
scenario sby-prove-blind        1 'sby prove_mutant'         STUB_SBY_BLIND=1
scenario sby-prove-good-fails   1 'sby prove_good'           STUB_PROVE_GOOD_STATUS=FAIL
scenario sby-prove-good-unknown 1 'sby prove_good'           STUB_PROVE_GOOD_STATUS=UNKNOWN
scenario sby-cover-unreached   1 'sby cover_reach'          STUB_COVER_STATUS=FAIL
scenario sby-neg-passes         1 'sby neg_reach'            STUB_NEG_STATUS=PASS
scenario sby-neg-error          1 'sby neg_reach'            STUB_NEG_STATUS=ERROR
scenario sby-fail-without-trace 1 'counterexample trace'     STUB_NEG_NOTRACE=1
scenario cocotb-judge-blind     1 'cocotb mutant'            STUB_COCOTB_BLIND=1

if [ "$failures" -eq 0 ]; then echo "HARNESS TEST PASS"; exit 0; fi
echo "HARNESS TEST FAIL: $failures scenario(s)"; exit 1

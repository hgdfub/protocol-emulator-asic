#!/usr/bin/env bash
# Tests of tools/lockstep/lint.sh, subsection "Sources: no inline tool directives" and the .vlt rule of its contract
# (tools/lockstep/README.md, lint.sh; W4-A fix 2026-11-19, written before the code). Bash only: a fake `verilator`
# first on PATH answers --version and records every other call, so the suite runs anywhere and shows whether
# Verilator was run. The real Verilator is exercised by tests/lint/run-tests.sh and the product lint step.
#   usage: tools/lockstep/tests/lint-meta/run-tests.sh [LINT]     (LINT defaults to ../../lint.sh)
# Prints one CASE line per case and "LINT-META-TESTS RESULT PASS|FAIL (k/n)"; exit 0 only on PASS.
set -u
here=$(cd "$(dirname "$0")" && pwd)
lint=${1:-$here/../../lint.sh}
lint=$(cd "$(dirname "$lint")" && pwd)/$(basename "$lint")
scratch=$(mktemp -d "${TMPDIR:-/tmp}/lint-meta-tests.XXXXXX") || exit 2
trap 'rm -rf "$scratch"' EXIT
n=0 k=0

# fake verilator: --version prints a line; any other call is appended to $FAKE_LOG, prints nothing, exits 0
mkdir -p "$scratch/bin" "$scratch/src"
cat > "$scratch/bin/verilator" <<'FAKE'
#!/usr/bin/env bash
if [ "${1:-}" = --version ]; then echo "Verilator 0.000 (lint-meta fake)"; exit 0; fi
{ echo "--- call"; printf '%s\n' "$@"; } >> "$FAKE_LOG"
exit 0
FAKE
chmod +x "$scratch/bin/verilator"
S=$scratch/src
mk() { printf "$2" > "$S/$1"; }   # mk NAME PRINTF-FORMAT
mk clean.v 'module clean (input wire a, output wire b);\n  assign b = a;\nendmodule\n'
mk m_block.v 'module m_block (input wire a, output wire b);\n  wire spare;\n  /* verilator lint_off UNUSEDSIGNAL */\n  assign b = a;\nendmodule\n'
mk m_line.v 'module m_line (input wire a, output wire b);\n  // verilator lint_off WIDTH\n  assign b = a;\nendmodule\n'
mk m_nospace.v 'module m_nospace (input wire a, output wire b /*verilator public*/);\n  assign b = a;\nendmodule\n'
mk m_synopsys.v '// header\n// synopsys translate_off\nmodule m_synopsys (input wire a, output wire b);\n  assign b = a;\nendmodule\n'
mk m_pragma.v 'module m_pragma (input wire a, output wire b);\n  assign b = a;\n  // pragma protect begin\nendmodule\n'
mk m_upper.v 'module m_upper (input wire a, output wire b);\n  assign b = a; /* LINT_ON */\nendmodule\n'
mk m_vconfig.v 'module m_vconfig (input wire a, output wire b);\n  assign b = a;\nendmodule\n`verilator_config\nlint_off -rule UNUSEDSIGNAL\n'
mk near.v '// checked with verilator --lint-only; do not lint_off anything here\nmodule near (input wire a, output wire b);\n  assign b = a; // a pragma would be wrong here\nendmodule\n'
mk extra.vlt '`verilator_config\nlint_off -rule UNUSEDSIGNAL -file "*" // reason: a second waivers file in disguise\n'
mk extra2.VLT '`verilator_config\n'
printf '%s\n' '# a list naming one source with an inline directive' m_line.v > "$S/meta.f"
mk okwaivers.vlt '`verilator_config\n'

# judge NAME WANT(PASS|ERROR) RE_OR_- CALLS(0|1|-) ARGS...: exit status 0/2, last line LINT RESULT PASS|ERROR, every
# line matching RE (an ERE on the output, "-" for none), and whether the fake verilator was called for linting
judge() {
  local name=$1 want=$2 re=$3 calls=$4 out rc ok=ok why='' last ncall
  shift 4
  rm -f "$scratch/fake.log"
  out=$(cd "$scratch" && FAKE_LOG=$scratch/fake.log PATH=$scratch/bin:$PATH "$lint" --waivers "$S/okwaivers.vlt" "$@" 2>&1)
  rc=$?
  last=$(printf '%s\n' "$out" | tail -n 1)
  ncall=$(grep -c '^--- call' "$scratch/fake.log" 2>/dev/null); ncall=${ncall:-0}
  case $want in
    PASS) [ $rc -eq 0 ] || why+=" rc=$rc"; [[ $last == "LINT RESULT PASS ("* ]] || why+=" last='$last'" ;;
    ERROR) [ $rc -eq 2 ] || why+=" rc=$rc"; [[ $last == "LINT RESULT ERROR: "* ]] || why+=" last='$last'" ;;
  esac
  if [ "$re" != - ]; then printf '%s\n' "$out" | grep -qE -- "$re" || why+=" no line /$re/"; fi
  if [ "$calls" != - ] && [ "$ncall" != "$calls" ]; then why+=" verilator lint calls=$ncall, required $calls"; fi
  [ -z "$why" ] || ok=WRONG
  n=$((n + 1)); [ $ok = ok ] && k=$((k + 1))
  echo "CASE $name want=$want rc=$rc calls=$ncall $ok${why:+ ($why )}"
  printf '%s\n' "$out" | grep -E '^(lint: inline|LINT RESULT)' | head -n 3 | sed 's/^/     /'
}
D='^lint: inline tool directive: '
judge clean PASS - 1 --top-module clean "$S/clean.v"
judge near-misses PASS - 1 --top-module near "$S/near.v"
judge block-lint_off ERROR "$D.*/m_block\.v:3: " 0 --top-module m_block "$S/m_block.v"
judge line-lint_off ERROR "$D.*/m_line\.v:2: " 0 --top-module m_line "$S/m_line.v"
judge verilator-public-no-blank ERROR "$D.*/m_nospace\.v:1: " 0 --top-module m_nospace "$S/m_nospace.v"
judge synopsys-translate_off ERROR "$D.*/m_synopsys\.v:2: " 0 --top-module m_synopsys "$S/m_synopsys.v"
judge pragma ERROR "$D.*/m_pragma\.v:3: " 0 --top-module m_pragma "$S/m_pragma.v"
judge upper-case-LINT_ON ERROR "$D.*/m_upper\.v:2: " 0 --top-module m_upper "$S/m_upper.v"
judge verilator_config-in-source ERROR "$D.*/m_vconfig\.v:4: " 0 --top-module m_vconfig "$S/m_vconfig.v"
judge via-f-list ERROR "$D.*/m_line\.v:2: " 0 --top-module m_line -f "$S/meta.f"
judge second-source ERROR "$D.*/m_line\.v:2: " 0 --top-module clean "$S/clean.v" "$S/m_line.v"
judge result-line-names-first ERROR '^LINT RESULT ERROR: 2 inline tool directive\(s\) in the sources \(first .*/m_block\.v:3\)' 0 \
  --top-module clean "$S/clean.v" "$S/m_block.v" "$S/m_line.v"
judge before-the-waivers-file ERROR "$D.*/m_line\.v:2: " 0 --top-module m_line "$S/m_line.v" --waivers /nonexistent.vlt
judge vlt-source ERROR '^LINT RESULT ERROR: .*extra\.vlt' 0 --top-module clean "$S/clean.v" "$S/extra.vlt"
judge vlt-source-upper ERROR '^LINT RESULT ERROR: .*extra2\.VLT' 0 --top-module clean "$S/clean.v" "$S/extra2.VLT"

if [ $k -eq $n ]; then echo "LINT-META-TESTS RESULT PASS ($k/$n)"; exit 0; fi
echo "LINT-META-TESTS RESULT FAIL ($k/$n)"; exit 1

#!/usr/bin/env bash
# Tests of tools/lockstep/lint.sh, written from its contract (tools/lockstep/README.md, section "lint.sh")
# before the script. Needs verilator on PATH (run in the HDL image through env/remote/bm-run.sh).
#   usage: tools/lockstep/tests/lint/run-tests.sh [LINT]      (LINT defaults to tools/lockstep/lint.sh)
# Prints one CASE line per case and "LINT-TESTS RESULT PASS|FAIL (k/n)"; exit 0 only on PASS.
set -u
here=$(cd "$(dirname "$0")" && pwd)
lint=${1:-$here/../../lint.sh}
n=0 k=0

# judge NAME EXPECT_RC EXPECT_WORD ARGS...   EXPECT_WORD = PASS | FAIL | ERROR (the word after "LINT RESULT")
judge() {
  local name=$1 want=$2 word=$3; shift 3
  local out rc last ok=ok
  out=$("$lint" "$@" 2>&1); rc=$?
  last=$(printf '%s\n' "$out" | tail -n 1)
  n=$((n + 1))
  [ "$rc" = "$want" ] || ok=WRONG
  case $last in "LINT RESULT $word"*) ;; *) ok=WRONG ;; esac
  [ $ok = ok ] && k=$((k + 1))
  echo "CASE $name expect_rc=$want expect=$word got_rc=$rc $ok"
  printf '%s\n' "$out" | grep -E '^%(Warning|Error)|^LINT RESULT' | head -n 4 | sed 's/^/     /'
}

empty=$here/waivers_empty.vlt
printf '// no waivers\n`verilator_config\n' > "$empty"
trap 'rm -f "$empty"' EXIT
judge clean               0 PASS  --waivers "$empty" "$here/clean.v"
judge width-WIDTHTRUNC    1 FAIL  --waivers "$empty" "$here/width.v"
judge unused-Wall         1 FAIL  --waivers "$empty" "$here/unused.v"
judge latch-LATCH         1 FAIL  --waivers "$empty" "$here/latch.v"
judge syntax-error        1 FAIL  --waivers "$empty" "$here/syntax.v"
judge waived-without      1 FAIL  --waivers "$empty" "$here/waived.v"
judge waived-with         0 PASS  --waivers "$here/waivers_ok.vlt" "$here/waived.v"
judge waiver-other-file   1 FAIL  --waivers "$here/waivers_ok.vlt" "$here/unused.v"
judge waivers-noreason    2 ERROR --waivers "$here/waivers_noreason.vlt" "$here/waived.v"
judge waivers-shortreason 2 ERROR --waivers "$here/waivers_shortreason.vlt" "$here/waived.v"
judge waivers-norule      2 ERROR --waivers "$here/waivers_norule.vlt" "$here/waived.v"
judge waivers-nofile      2 ERROR --waivers "$here/waivers_nofile.vlt" "$here/waived.v"
judge waivers-starfile    2 ERROR --waivers "$here/waivers_starfile.vlt" "$here/waived.v"
judge waivers-other-cmd   2 ERROR --waivers "$here/waivers_other.vlt" "$here/clean.v"
judge waivers-missing     2 ERROR --waivers "$here/no-such.vlt" "$here/clean.v"
judge define-off          0 PASS  --waivers "$empty" "$here/define.v"
judge define-on           1 FAIL  --waivers "$empty" -DBAD "$here/define.v"
judge filelist-clean      0 PASS  --waivers "$empty" -f "$here/list_clean.txt"
judge filelist-unused     1 FAIL  --waivers "$empty" -f "$here/list_unused.txt"
judge top-module          0 PASS  --waivers "$empty" --top-module clean "$here/clean.v"
judge no-files            2 ERROR --waivers "$empty"
judge missing-file        2 ERROR --waivers "$empty" "$here/no-such.v"
judge unknown-option      2 ERROR --waivers "$empty" -Wno-fatal "$here/width.v"
judge default-waivers     0 PASS  "$here/clean.v"

if [ $k -eq $n ]; then echo "LINT-TESTS RESULT PASS ($k/$n)"; exit 0; fi
echo "LINT-TESTS RESULT FAIL ($k/$n)"; exit 1

#!/usr/bin/env bash
# Product lint (W4 plan 定1 lint row; u09 3.12, open point 5): verilator --lint-only -Wall, every warning is an
# error, the only exceptions are waivers with a written reason. Contract: tools/lockstep/README.md, "lint.sh".
#   usage: tools/lockstep/lint.sh [--waivers FILE.vlt] [--top-module NAME] [-DNAME[=VALUE]]... [-f LIST]... [FILE]...
# Exit 0 PASS, 1 FAIL, 2 ERROR (nothing judged; also a .vlt source or an inline tool directive in a source).
# Last line: "LINT RESULT PASS|FAIL|ERROR ...".
set -u
here=$(cd "$(dirname "$0")" && pwd)
waivers=$here/lint-waivers.vlt
top=
defs=()
srcs=()
err() { echo "LINT RESULT ERROR: $*"; exit 2; }
abspath() { local d; d=$(cd "$(dirname "$1")" 2>/dev/null && pwd) || return 1; printf '%s/%s\n' "$d" "$(basename "$1")"; }
trim() { local s=$1; s=${s#"${s%%[![:space:]]*}"}; s=${s%"${s##*[![:space:]]}"}; printf '%s' "$s"; }

while [ $# -gt 0 ]; do
  case $1 in
    --waivers) [ $# -ge 2 ] || err "--waivers needs a file"; waivers=$2; shift 2 ;;
    --top-module) [ $# -ge 2 ] && [ -n "$2" ] || err "--top-module needs a name"; top=$2; shift 2 ;;
    -D?*) defs+=("$1"); shift ;;
    -f)
      [ $# -ge 2 ] || err "-f needs a list file"
      [ -f "$2" ] && [ -r "$2" ] || err "list file $2 not readable"
      ldir=$(cd "$(dirname "$2")" && pwd)
      while IFS= read -r line || [ -n "$line" ]; do
        line=$(trim "${line%$'\r'}")
        case $line in ''|'#'*) continue ;; /*) srcs+=("$line") ;; *) srcs+=("$ldir/$line") ;; esac
      done < "$2"
      shift 2 ;;
    -*) err "unknown option $1 (accepted: --waivers, --top-module, -DNAME[=VALUE], -f)" ;;
    *) srcs+=("$1"); shift ;;
  esac
done
[ ${#srcs[@]} -gt 0 ] || err "no source files"
abs=()
for s in "${srcs[@]}"; do
  [ -f "$s" ] && [ -r "$s" ] || err "source $s not readable"
  abs+=("$(abspath "$s")")
done
# sources: no .vlt, no inline tool directive (contract "Sources: no inline tool directives", W4-A fix 2026-11-19):
# an inline lint_off or `verilator_config block would silence a warning outside the waivers file, without a reason
for s in "${abs[@]}"; do
  case ${s,,} in *.vlt) err "source $s ends in .vlt: Verilator would read it as a configuration file (waivers go in the waivers file)" ;; esac
done
meta_re='(//|/\*)[[:space:]]*(verilator|synopsys|pragma|lint_(off|on)|translate_(off|on))|`verilator_config'
hits=$(grep -a -H -n -i -E -- "$meta_re" "${abs[@]}")
if [ -n "$hits" ]; then
  printf '%s\n' "$hits" | sed -E 's/^([^:]*):([0-9]+):/lint: inline tool directive: \1:\2: /'
  err "$(printf '%s\n' "$hits" | grep -c .) inline tool directive(s) in the sources (first $(printf '%s\n' "$hits" | head -n 1 | cut -d: -f1,2)); waivers go in the waivers file"
fi
[ -f "$waivers" ] && [ -r "$waivers" ] || err "waivers file $waivers not readable"
waivers=$(abspath "$waivers")
command -v verilator >/dev/null 2>&1 || err "verilator not on PATH"

# the waivers file: only comments, one `verilator_config, and well-formed waivers with a reason
re_waiver='^lint_off[[:space:]]+-rule[[:space:]]+([A-Z0-9_]+)[[:space:]]+-file[[:space:]]+"([^"]*)"([[:space:]]+(-lines[[:space:]]+[0-9]+(-[0-9]+)?|-match[[:space:]]+"[^"]*"))?[[:space:]]+//[[:space:]]+reason:[[:space:]]+(.*)$'
nw=0 cfg=0 ln=0
while IFS= read -r line || [ -n "$line" ]; do
  ln=$((ln + 1))
  t=$(trim "${line%$'\r'}")
  case $t in
    '' | //*) continue ;;
    '`verilator_config')
      [ $cfg = 0 ] && [ $nw = 0 ] || err "waivers line $ln: \`verilator_config must appear once, before any waiver"
      cfg=1; continue ;;
  esac
  [[ $t =~ $re_waiver ]] || err "waivers line $ln is not a waiver of the form: lint_off -rule RULE -file \"GLOB\" [-lines N[-M] | -match \"TEXT\"] // reason: REASON  (got: $t)"
  glob=${BASH_REMATCH[2]} reason=$(trim "${BASH_REMATCH[6]}")
  [ $cfg = 1 ] || err "waivers line $ln: waiver before \`verilator_config"
  [[ $glob =~ [^*?] ]] || err "waivers line $ln: file glob '$glob' matches every file"
  [ ${#reason} -ge 15 ] || err "waivers line $ln: reason shorter than 15 characters ('$reason')"
  nw=$((nw + 1))
done < "$waivers"
[ $cfg = 1 ] || err "waivers file has no \`verilator_config line"

cmd=(verilator --lint-only -Wall)
[ -n "$top" ] && cmd+=(--top-module "$top")
cmd+=("${defs[@]}" "$waivers" "${abs[@]}")
echo "lint: $(verilator --version 2>&1 | head -n 1)"
echo "lint: ${cmd[*]}"
out=$("${cmd[@]}" 2>&1)
rc=$?
[ -n "$out" ] && printf '%s\n' "$out"
w=$(printf '%s\n' "$out" | grep -c '^%Warning')
e=$(printf '%s\n' "$out" | grep -c '^%Error')
if [ $rc -eq 0 ] && [ "$w" -eq 0 ] && [ "$e" -eq 0 ]; then
  echo "LINT RESULT PASS (${#abs[@]} sources, $nw waivers)"
  exit 0
fi
echo "LINT RESULT FAIL ($w warnings, $e errors, verilator rc=$rc)"
exit 1

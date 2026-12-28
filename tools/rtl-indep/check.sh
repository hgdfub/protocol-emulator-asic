#!/usr/bin/env bash
# RTL independence check (W4 plan 定1, W4-A): nothing under ROOT/hw may refer to the reference model.
# Contract: tools/rtl-indep/README.md (rules L, P, M, S, C; the forbidden-library set F).
#   usage: tools/rtl-indep/check.sh [ROOT]      ROOT defaults to the repository that contains this script
# Exit 0 PASS, 1 FAIL (HIT lines), 2 setup or usage error. Last line: "RTL-INDEP RESULT PASS|FAIL|ERROR ...".
set -u
here=$(cd "$(dirname "$0")" && pwd)
if [ $# -gt 1 ]; then echo "RTL-INDEP RESULT ERROR: usage: check.sh [ROOT]"; exit 2; fi
root=${1:-$(cd "$here/../.." && pwd)}
command -v python3 >/dev/null 2>&1 || { echo "RTL-INDEP RESULT ERROR: python3 not found"; exit 2; }
exec python3 -I "$here/rtl_indep.py" "$root"

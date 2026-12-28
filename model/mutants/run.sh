#!/usr/bin/env bash
# Mutant runner (delivery 1, W3): for each mutant NAME (files NAME.target, NAME.from, NAME.to in this
# directory; all of them, or only the NAMEs given as arguments) replace the one occurrence of the text NAME.from in the target file by NAME.to, build and run
# the whole test list, print the FAIL and SUMMARY lines and a verdict, and restore the file. Run from model/.
set -u
shopt -u patsub_replacement 2>/dev/null || true
cd "$(dirname "$0")/.."
dune build 2>&1 | grep -v -i "cache" ; dune test >/dev/null 2>&1 || { echo "unmutated model is not green; stop"; exit 2; }
killed=0; survived=0; invalid=0
if [ $# -gt 0 ]; then list=(); for a in "$@"; do list+=("mutants/$a.target"); done; else list=(mutants/*.target); fi
for t in "${list[@]}"; do
  name=$(basename "$t" .target)
  target=$(head -n 1 "$t")
  orig=$(cat "$target"; printf x); orig=${orig%x}
  from=$(cat "mutants/$name.from"; printf x); from=${from%x}
  to=$(cat "mutants/$name.to"; printf x); to=${to%x}
  rest=${orig#*"$from"}
  echo "## mutant $name ($target): replace [$from] by [$to]"
  if [ "$rest" = "$orig" ]; then echo "VERDICT $name: INVALID (text not found)"; invalid=$((invalid+1)); continue; fi
  case "$rest" in *"$from"*) echo "VERDICT $name: INVALID (text not unique)"; invalid=$((invalid+1)); continue ;; esac
  printf '%s' "${orig/"$from"/"$to"}" > "$target"
  if ! out=$(dune build 2>&1); then
    echo "$out" | grep -v -i "cache" | head -8
    echo "VERDICT $name: INVALID (does not build)"; invalid=$((invalid+1))
  else
    res=$(dune test 2>&1 | grep -E '^(FAIL|SUMMARY)')
    echo "$res"
    if echo "$res" | grep -q '^FAIL'; then echo "VERDICT $name: KILLED"; killed=$((killed+1))
    else echo "VERDICT $name: SURVIVED"; survived=$((survived+1)); fi
  fi
  printf '%s' "$orig" > "$target"
done
dune build 2>&1 | grep -v -i "cache"
echo "MUTANTS: killed=$killed survived=$survived invalid=$invalid"

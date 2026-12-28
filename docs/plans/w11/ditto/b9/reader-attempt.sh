#!/bin/bash
# W11-DITTO B9, step 1, in-container driver (through b9-bm.sh): the commands a reader of the three demonstration pages
# would type, exactly as docs/plans/w11/ditto/b9/READER-NOTES.md part 1 wrote them down before the attempt, in a
# fresh clone (./clone, made by the job's command line), each from the clone's root. This script is the reader's
# hands and stopwatch: it changes nothing in the clone, passes no option the pages do not give, and after every
# command records the exit status, the seconds, the last line, and what the command wrote into the clone.
#   bash clone/docs/plans/w11/ditto/b9/reader-attempt.sh COMMIT
# Lines 'READER result [n] rc=R seconds=S ...'; last line 'B9RUN SUMMARY ...' (always exit 0: a failing typed command
# is a finding, not a failure of this job). Outputs in ./out/b9 (fetched).
set -uo pipefail
commit=$1
TOP=$(pwd)
CLONE=$TOP/clone
O=$TOP/out/b9
mkdir -p "$O"
TS() { date -u '+%Y-%m-%dT%H:%M:%SZ'; }
echo "=== B9 reader's attempt, start $(TS); commit $commit; $(nproc) CPUs; uid $(id -u); $(git --version)"
grep -E '^(MemTotal|MemAvailable)' /proc/meminfo
echo "clone: HEAD $(git -C "$CLONE" rev-parse HEAD); $(git -C "$CLONE" status --porcelain --ignored | wc -l) lines of git status --ignored; $(du -sh "$CLONE" | cut -f1) in all, .git $(du -sh "$CLONE/.git" | cut -f1); $(git -C "$CLONE" ls-files | wc -l) files"
[ "$(git -C "$CLONE" rev-parse HEAD)" = "$commit" ] || { echo "B9RUN SUMMARY the clone is not at $commit"; exit 1; }

# The image's ENTRYPOINT is `opam exec --` (kept on purpose, env/hdl/Dockerfile); this job, like every build-machine
# job, starts bash directly. What a reader's `docker run IMAGE bash ...` would see differently:
echo "=== entrypoint check $(TS)"
env | sed 's/=.*//' | sort > "$O/env-plain.txt"
if opam exec -- bash -c 'env | sed "s/=.*//" | sort' > "$O/env-opam-exec.txt" 2> "$O/env-opam-exec.err"; then
  echo "opam exec -- works; variables only under it: $(comm -13 "$O/env-plain.txt" "$O/env-opam-exec.txt" | tr '\n' ' ')"
  echo "tools under it: $(opam exec -- bash -c 'command -v dune python3 iverilog git | tr "\n" " "')"
else
  echo "opam exec -- FAILED: $(head -c 400 "$O/env-opam-exec.err")"
fi
echo "tools here: $(command -v dune python3 iverilog git | tr '\n' ' '); TMPDIR=${TMPDIR:-unset}"

n_typed=0 n_ok=0
# typed N CMD...: one command typed in the clone's root
typed() {
  local n=$1 t0 rc=0 st; shift
  n_typed=$((n_typed + 1))
  echo "=== READER typed [$n] $(TS): $*"
  t0=$(date +%s)
  ( cd "$CLONE" && "$@" ) > "$O/$n.console.txt" 2>&1 || rc=$?
  [ $rc = 0 ] && n_ok=$((n_ok + 1))
  echo "READER result [$n] rc=$rc seconds=$(( $(date +%s) - t0 )) lines=$(wc -l < "$O/$n.console.txt") last line: $(tail -n 1 "$O/$n.console.txt" | cut -c1-300)"
  st=$(git -C "$CLONE" status --porcelain --ignored)
  if [ -z "$st" ]; then echo "READER clone [$n]: nothing written into the clone (git status --porcelain --ignored is empty)"
  else echo "READER clone [$n]: WRITTEN INTO THE CLONE, $(wc -l <<< "$st") entries: $(head -n 12 <<< "$st" | tr '\n' ';' | cut -c1-600)"; fi
  # what the command left under /tmp (the pages do not say where the outputs go): keep the small files
  local d
  for d in /tmp/d1-out.* /tmp/d3-*/out /tmp/b7-*/out; do
    [ -d "$d" ] || continue
    echo "READER outputs [$n]: $d, $(du -sh "$d" | cut -f1), $(find "$d" -type f | wc -l) files"
    mkdir -p "$O/$n"
    ( cd "$d" && find . -type f -size -1024k ! -name '*.trace' ! -name '*.vcd' -print0 | tar --null -T - -cf - ) | tar -xf - -C "$O/$n"
    find "$d" -type f \( -size +1023k -o -name '*.trace' -o -name '*.vcd' \) -printf 'READER outputs ['"$n"']: not kept (large): %p %s bytes\n' | head -n 20
  done
  echo "READER scratch [$n]: $(du -sh /tmp 2>/dev/null | cut -f1) under /tmp: $(ls /tmp | tr '\n' ' ' | cut -c1-300)"
  rm -rf /tmp/d1-work.* /tmp/d1-out.* /tmp/d3-* /tmp/b7-*
}

typed 1-d1 bash docs/plans/w11/ditto/d1/run-d1.sh
typed 2-d3 bash docs/plans/w11/ditto/d3/run-d3.sh
typed 3-b7 bash docs/plans/w11/ditto/b7/run-b7.sh
typed 4-d1-plant-expect bash docs/plans/w11/ditto/d1/run-d1.sh --plant expect
# ditto.md "Try it" (and README "One hour"): the line as printed, with a bound of 15 minutes that the page does not give
typed 5-ditto-try-it timeout 900 bash -c 'dune build tools/ditto/ditto_cli.exe tools/asm/pasm.exe && python3 tools/ditto/runs.py --out OUT'
echo "after [5]: OUT $(du -sh "$CLONE/OUT" 2>/dev/null | cut -f1), _build $(du -sh "$CLONE/_build" 2>/dev/null | cut -f1); last lines of OUT: $(ls "$CLONE/OUT" 2>/dev/null | head -n 8 | tr '\n' ' ')"
echo "B9RUN SUMMARY reader's attempt: typed=$n_typed exit0=$n_ok commit=$commit end=$(TS)"
exit 0

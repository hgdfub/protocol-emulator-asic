#!/bin/sh
# tools/lockstep/bin/predsha.sh FILE... (W6-C3 round 2, role 乙, 2026-12-02; tools/coverage/README.md C.3 pred,
# tools/lockstep/README.md H.8.3): prints the OCaml module lockstep_predsha.ml, the list ("pred/<name>", sha256) of
# the given files whose name is <word>.ml or <word>.mli (word: letters, digits, _), in name order (LC_ALL=C). The
# rule in tools/lockstep/bin/dune gives it the .ml and .mli files directly in tools/coverage/pred.
set -eu
tab=$(printf '\t')
echo '(* generated at build time by tools/lockstep/bin/predsha.sh (rule in tools/lockstep/bin/dune) *)'
echo 'let files = ['
for f in "$@"; do
  b=$(basename "$f")
  case $b in *[!A-Za-z0-9_.]* | .* | *.*.*) continue ;; esac
  case $b in *.ml | *.mli) ;; *) continue ;; esac
  printf '%s\t%s\n' "$b" "$(sha256sum "$f" | cut -d' ' -f1)"
done | LC_ALL=C sort | while IFS="$tab" read -r b s; do
  printf '  ("pred/%s", "%s");\n' "$b" "$s"
done
echo ']'

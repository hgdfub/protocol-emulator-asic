#!/usr/bin/env bash
# Tests of tools/rtl-indep/check.sh, written from its contract (../README.md) before the checker.
#   usage: tools/rtl-indep/tests/run-tests.sh [CHECK]     (CHECK defaults to ../check.sh)
# Each case copies the current tree's hw/, model/, tools/ and docs/plans/w4-c3-measure/patches/ (working tree,
# without _build/_work) into a fresh scratch directory under ${TMPDIR:-/tmp}, seeds one change, runs CHECK on
# the copy and compares the exit status and, for red cases, the rule letter of the HIT lines.
# Then CHECK runs on the real tree (no argument) and must be green.
# Prints one CASE line per case and "RTL-INDEP-TESTS RESULT PASS|FAIL (k/n)"; exit 0 only on PASS.
set -u
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../../.." && pwd)
check=${1:-$here/../check.sh}
scratch=$(mktemp -d "${TMPDIR:-/tmp}/rtl-indep-tests.XXXXXX") || exit 2
trap 'rm -rf "$scratch"' EXIT
n=0 k=0

fresh() { # -> prints a new copy's root
  local d=$scratch/c$n
  mkdir -p "$d/docs/plans/w4-c3-measure"
  tar -C "$repo" --exclude=_build --exclude=_work -cf - hw model tools | tar -C "$d" -xf -
  cp -a "$repo/docs/plans/w4-c3-measure/patches" "$d/docs/plans/w4-c3-measure/"
  mkdir -p "$d/hw/zz"
  echo "$d"
}

# case NAME EXPECT_RC RULE ROOT_OR_- [ARGS...]: RULE is the letter that must appear in a HIT line (- for none)
judge() {
  local name=$1 want=$2 rule=$3; shift 3
  local out rc ok=ok
  out=$("$check" "$@" 2>&1); rc=$?
  n=$((n + 1))
  [ "$rc" = "$want" ] || ok=WRONG
  if [ "$rule" != - ] && ! printf '%s\n' "$out" | grep -q "^HIT $rule "; then ok=WRONG; fi
  if [ "$want" = 0 ] && printf '%s\n' "$out" | grep -q '^HIT '; then ok=WRONG; fi
  printf '%s\n' "$out" | tail -n 1 | grep -q '^RTL-INDEP RESULT ' || ok=WRONG
  [ $ok = ok ] && k=$((k + 1))
  echo "CASE $name expect_rc=$want rule=$rule got_rc=$rc $ok"
  printf '%s\n' "$out" | grep -E '^(HIT|RTL-INDEP)' | head -n 4 | sed 's/^/     /'
}

# --- baseline copy: green
r=$(fresh); judge baseline-copy 0 - "$r"

# --- rule L, every tier of F, every field form
r=$(fresh); printf '(library\n (name zz)\n (libraries base protoemu_model))\n' > "$r/hw/zz/dune"; judge L-F1-protoemu_model 1 L "$r"
r=$(fresh); printf '(executable\n (name zz)\n (libraries\n  hardcaml\n  modelrun_model))\n' > "$r/hw/zz/dune"; judge L-F2-modelrun_model 1 L "$r"
r=$(fresh); printf '(test (name zz) (libraries ditto))\n' > "$r/hw/zz/dune"; judge L-F3-ditto 1 L "$r"
r=$(fresh); printf '(executables (names a b) (libraries modelrun))\n' > "$r/hw/zz/dune"; judge L-F3-modelrun 1 L "$r"
r=$(fresh); printf '(library (name zz)\n (libraries (select zz.ml from (protoemu_model -> zz.real.ml) (-> zz.stub.ml))))\n' > "$r/hw/zz/dune"; judge L-select 1 L "$r"
r=$(fresh); printf '(library (name zz) (libraries base (re_export modelrun_model)))\n' > "$r/hw/zz/dune"; judge L-re_export 1 L "$r"
r=$(fresh); mkdir -p "$r/tools/zzwrap"; printf '(library (name zzwrap) (public_name zz-wrap) (libraries ditto))\n' > "$r/tools/zzwrap/dune"
printf '(library (name zz) (libraries zz-wrap))\n' > "$r/hw/zz/dune"; judge L-F3-public_name 1 L "$r"
r=$(fresh); sed -i 's/(name protoemu_model)/(name protoemu_model2)/' "$r/model/src/dune"
printf '(library (name zz) (libraries protoemu_model2))\n' > "$r/hw/zz/dune"; judge L-F1-derived 1 L "$r"
r=$(fresh); mkdir -p "$r/tools/zzcopy"; printf '(copy_files# ../../model/src/*.ml)\n(library (name zzcopy))\n' > "$r/tools/zzcopy/dune"
printf '(library (name zz) (libraries zzcopy))\n' > "$r/hw/zz/dune"; judge L-F2-derived 1 L "$r"

r=$(fresh); printf '(library (name zz)\n (libraries base)\n' > "$r/hw/zz/dune"; judge L-unparseable 1 L "$r"

# --- rule P
r=$(fresh); printf '(copy_files# ../../model/src/*.ml)\n(library (name zz))\n' > "$r/hw/zz/dune"; judge P-copy_files 1 P "$r"
r=$(fresh); printf '// spec says so, see model/src/model.ml\nmodule m; endmodule\n' > "$r/hw/zz/m.v"; judge P1-comment 1 P "$r"
r=$(fresh); printf 'files: model/*.ml\n' > "$r/hw/zz/notes.txt"; judge P1-glob 1 P "$r"
r=$(fresh); printf '(include ../../model)\n' > "$r/hw/zz/dune"; judge P2-parent 1 P "$r"
r=$(fresh); printf '(* compare with tools/modelrun/modelrun.ml *)\nlet x = 1\n' > "$r/hw/zz/a.ml"; judge P3-modelrun 1 P "$r"
r=$(fresh); printf 'apply docs/plans/w4-c3-measure/patches/a.patch\n' > "$r/hw/zz/notes.txt"; judge P4-patches 1 P "$r"
# W4-A fix (2026-11-19; README P1 full-stop clause, docs/plans/w4-a-bad/README.md note G3): a path that ends a sentence
r=$(fresh); printf 'For the details see model/src.\n' > "$r/hw/zz/notes.txt"; judge P1-full-stop 1 P "$r"
r=$(fresh); printf '(* as model/test... says *)\nlet x = 1\n' > "$r/hw/zz/a.ml"; judge P1-full-stops 1 P "$r"
r=$(fresh); printf 'relative: ../../model.\n' > "$r/hw/zz/notes.txt"; judge P2-full-stop 1 P "$r"
r=$(fresh); printf 'compare with tools/modelrun.\n' > "$r/hw/zz/notes.txt"; judge P3-full-stop 1 P "$r"

# --- rule M
r=$(fresh); printf 'let f = Protoemu_model.Model.create\n' > "$r/hw/zz/a.ml"; judge M-qualified 1 M "$r"
r=$(fresh); printf 'open Modelrun_model\nlet x = 1\n' > "$r/hw/zz/a.ml"; judge M-open 1 M "$r"
r=$(fresh); printf 'module D = Ditto\n' > "$r/hw/zz/a.ml"; judge M-alias 1 M "$r"
r=$(fresh); printf 'include module type of Modelrun\n' > "$r/hw/zz/a.mli"; judge M-mli 1 M "$r"

# --- rule S and rule C
r=$(fresh); ln -s ../../model/src/model.ml "$r/hw/zz/model.ml"; judge S-symlink-out 1 S "$r"
r=$(fresh); cp "$r/model/src/vcd.ml" "$r/hw/zz/v.ml"; judge C-model-src 1 C "$r"
r=$(fresh); cp "$r/docs/plans/w4-c3-measure/patches/a.patch" "$r/hw/zz/a.txt"; judge C-patch 1 C "$r"

# --- seeded non-violations: must stay green
r=$(fresh)
cat > "$r/hw/zz/a.ml" <<'EOF'
(* The reference model/RTL boundary; Ditto replay (tape.md); see Model.step and
   (* nested: Protoemu_model, open Modelrun_model *) in the spec. *)
let ditto_hooks = "Ditto"
let model_state = 0
let quote = '"'
let s = "Protoemu_model.Model (* not a comment *)"
let q = {|Modelrun_model|}
let r = {id|Ditto|id}
let f (type a) (x : 'a) = x
module Decode = struct let x = 1 end
EOF
printf '(library\n (name zz)\n ; links no model, though modelrun is mentioned here\n (modules ditto_hooks a)\n (libraries base hardcaml))\n' > "$r/hw/zz/dune"
printf '// refmodel/src is not a path into model; neither is a/model\nmodule m; endmodule\n' > "$r/hw/zz/m.v"
printf 'near misses with a full stop (W4-A fix): model/src.ml, model/srcs., ../models., tools/modelrun.x\n' > "$r/hw/zz/fullstop.txt"
ln -s a.ml "$r/hw/zz/link.ml"
: > "$r/hw/zz/empty.txt"
judge G-non-violations 0 - "$r"

# --- usage and setup errors
judge E-two-args 2 - "$repo" "$repo"
r=$(fresh); rm -rf "$r/hw"; judge E-no-hw 2 - "$r"
r=$(fresh); rm -f "$r/model/src/dune"; judge E-no-model-dune 2 - "$r"
r=$(fresh); printf '(rule (with-stdout-to x (echo y)))\n' > "$r/model/src/dune"; judge E-model-dune-no-library 2 - "$r"
r=$(fresh); mkdir -p "$r/tools/zzbad"; printf '(library (name zzbad)\n' > "$r/tools/zzbad/dune"; judge E-dune-elsewhere-unparseable 2 - "$r"

# --- the real tree
judge real-tree 0 -

if [ $k -eq $n ]; then echo "RTL-INDEP-TESTS RESULT PASS ($k/$n)"; exit 0; fi
echo "RTL-INDEP-TESTS RESULT FAIL ($k/$n)"; exit 1

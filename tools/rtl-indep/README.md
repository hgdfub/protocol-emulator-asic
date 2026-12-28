# tools/rtl-indep — the RTL must not use the reference model

Written 2026-11-19 (W4-A2, before the checker). This file is the contract of `check.sh`. Bad examples are to be
written from this file alone, without reading the implementation.

Why: the RTL (`hw/`, the design-ID ROOT, W4 plan 定1) is judged against the reference model (`model/`). If the RTL
linked, copied or included the model, a defect in the model would be copied into the thing it is meant to catch
(the same reasoning as `tools/model-indep/`, which checks the opposite direction for `hw/isa`). Tests of the RTL
live outside `hw/` (`test/rtl/`, `tools/lockstep/`) and may link the model; they are not scanned.

## Usage

```
tools/rtl-indep/check.sh [ROOT]
```

- `ROOT` is a repository tree (default: the repository that contains the script). The checker scans `ROOT/hw`
  and reads the rest of `ROOT` only to learn the model's names (below).
- Needs `bash` and `python3` (3.8 or newer). Reads files only; writes nothing.
- Exit 0: no hit, last line `RTL-INDEP RESULT PASS (...)`.
- Exit 1: at least one hit, one `HIT ...` line per hit, last line `RTL-INDEP RESULT FAIL (...)`.
- Exit 2: setup or usage error, nothing judged, last line `RTL-INDEP RESULT ERROR: <why>`. Cases: more than one
  argument; `ROOT/hw` is not a directory; `ROOT/model/src/dune` does not exist or defines no library; `python3`
  missing.
- Hit line format: `HIT <rule> <path relative to ROOT>[:<line>]: <why>: <excerpt>`.

## What counts as a reference (one rule per kind)

### Forbidden libraries F (computed from ROOT on every run, printed in the result line)

Libraries are read from every file named `dune` under ROOT except under `ROOT/hw`, `.git`, `_build` and `_work`.
A library is a `(library ...)` stanza; its names are its `name` and, if present, its `public_name`.

- F1: every library defined in a `dune` file under `ROOT/model/` (today `protoemu_model`, `model/src/dune`).
- F2: every library defined in a directory whose `dune` file has a `copy_files` or `copy_files#` stanza whose source
  path, resolved against that directory, lies under `ROOT/model/` (today `modelrun_model`,
  `tools/modelrun/model/dune`).
- F3, repeated until nothing changes: every library outside `hw/` whose `libraries` field names a member of F
  (today `modelrun`, which links `modelrun_model`, and `ditto`, which links both).
- F0, always in F even if the derivation above misses them: `protoemu_model`, `modelrun_model`.

Today F = {`ditto`, `modelrun`, `modelrun_model`, `protoemu_model`}.

### Rule L (library): a `dune` file under `hw/` names a member of F in a `libraries` field

- Any atom anywhere inside a `(libraries ...)` field, at any depth, including the forms `(re_export X)` and
  `(select ... from (X -> f.ml) ...)`, that equals a member of F.
- Applies to every stanza kind (`library`, `executable`, `executables`, `test`, `tests`, ...).
- dune comments (`;` to end of line, `#;` before an s-expression, `#| ... |#`) are not part of any field. Rule P
  still reads them.
- A `dune` file under `hw/` that cannot be parsed (unbalanced parentheses, unterminated string or `#|` comment) is
  itself a hit of rule L, because its libraries cannot be checked. A `dune` file elsewhere that cannot be parsed is
  a setup error (exit 2), because F might then be incomplete.

### Rule P (path): any file under `hw/` contains a path into a forbidden directory

Every file, any type and any content (comments included), is read as text. Forbidden directories: `model/`,
`tools/modelrun/` and `docs/plans/w4-c3-measure/patches/`. A hit is any of these texts:

- P1: `model/` followed by the name of an entry that exists directly in `ROOT/model/` (for example `model/src`,
  `model/test`, `model/dune-project`, `model/bins.txt`), or by a glob character (`*`, `?`, `[`). The text before
  `model/` must not be a letter, digit, `_`, `.` or `-` (so `refmodel/src` is not a hit), and the entry name must
  end there (followed by `/`, end of line, or any character other than a letter, digit, `_`, `.`, `-`; or by one
  or more full stops that are themselves followed by end of line or by such a character, so `see model/src.` at
  the end of a sentence is a hit, while `model/src.ml` is one only if `src.ml` is an entry). The full-stop clause
  is the W4-A fix (2026-11-19, `docs/plans/w4-a-bad/README.md` note G3); P2 and P3 end "as in P1" and get it too.
- P2: one or more `../` immediately followed by `model`, where `model` ends there as in P1 (for example
  `../../model`, `../model/x`).
- P3: `tools/modelrun`, ending there as in P1 (`tools/modelrun/model` is a hit; `tools/modelrunner` is not).
- P4: `w4-c3-measure/patches`.

Not a hit: the word `model` without a following `/`; `model/` followed by a name that is not an entry of
`ROOT/model/` (for example "the model/RTL boundary"); `x/model` without `../` before it.

### Rule M (module): an OCaml source under `hw/` names a model library's module

- Files ending in `.ml`, `.mli`, `.mll`, `.mly`.
- OCaml comments (`(* ... *)`, nested) and string literals (`"..."`, `{|...|}`, `{id|...|id}`) are removed first,
  and character literals are skipped, so a comment such as `(* Ditto replay *)` is not a hit.
- A hit is the module name of a member of F (the library name with its first letter in capitals: today
  `Protoemu_model`, `Modelrun_model`, `Modelrun`, `Ditto`) as a whole identifier: not preceded by a letter, digit,
  `_`, `'` or `.`, not followed by a letter, digit, `_` or `'`. This covers `Protoemu_model.Model.step`,
  `open Modelrun_model`, `open! Ditto`, `include Modelrun`, `module M = Protoemu_model`, `(module Ditto)`.
- The model's own modules (`Model`, `Decode`, `Vcd` in `model/src`) are not matched by their bare names: `hw/`
  may define its own modules with those names, and a bare name can only reach the model through a library (rule L),
  a path (rule P) or a copied file (rule C).

### Rule S (symlink): a symbolic link under `hw/` whose target resolves outside `ROOT/hw`

Links are not followed while scanning.

### Rule C (copy): a regular file under `hw/` that is byte-identical to a model file

Same sha256 as a non-empty regular file under `ROOT/model/src/` or `ROOT/docs/plans/w4-c3-measure/patches/`.

## Not detected (by design or out of reach)

- Edited copies of model code (only byte-identical copies are rule C).
- Paths built at build time from variables (`%{env:...}`, shell string concatenation) without one of the P texts.
- Anything outside `hw/` (tests may link the model on purpose), and generated files under `_build/`.
- Dependencies outside the repository.
- Waivers do not exist: every hit is red.

## Tests

`tests/run-tests.sh` (red before green; record in `docs/plans/w4-a2/`): a scratch copy of the tree per case with
one seeded violation each (every rule, every F tier, the dune `select` and `re_export` forms), and seeded
non-violations (the words "model", "ditto", "model/RTL" in comments, a module `ditto_hooks`) that must stay green;
then the current tree, which must be green.

# tools/coverage/pred — V2 bin predicates (W4-N; the interface for role 己)

Contract written 2026-11-21 by the W4-N coverage hook writer (role 乙, `docs/plans/w4-n-hook/`), before the code.
Branch `w4`. It is for role 己 (W4 plan 定2: the bin-predicate author, who reads the model's export interface and
never the RTL), who writes the predicates in batches (定19).

| Source | What it gives |
|---|---|
| W4 plan 定19, row W4-N | predicates by 己 in batches; each batch is red first on a model-only run with a planted wrong predicate, then used |
| `model/bins.txt` §1, §6 (bins:27-77, 226-286) | bin kinds, the case rule, host-error runs, R1-R7, META-001 |
| `model/bins.tsv` (frozen, sha256 `411378ec...` since 2026-12-11 (S83); `d1708467...` from 2026-12-01; `1de00421...` earlier that day; `1891ee2f...` from 2026-11-28; at A1 `b1f4903c...`; `tools/coverage/README.md` C.2) | the 939 bins; never changed here (R7) |
| `tools/lockstep/README.md` H.8 | the hook, the writer `Lockstep.Covfile`, the view, segments, the CLI `--coverage` |
| `tools/coverage/README.md` C.3, C.5 | the file format the writer produces; which hits count |
| `tools/lockstep/src/pred.mli` | the OCaml types below (`Lockstep.Pred`) |

## P.1 Where predicates live

- `tools/coverage/pred/` is the OCaml library `covpred`. Its `dune` names exactly the libraries `lockstep` and
  `modelrun_model` and nothing else. The test runner checks this (`tools/lockstep/README.md` H.9), so no predicate
  can reach `hw/`, Hardcaml or the Cyclesim side. Do not edit the `libraries` field.
- One module per batch: `b<NN>_<areas>.ml`, NN = 01, 02, ... in the order the batches are written (for example
  `b01_dec_cond.ml`). Each one defines `let batch : Lockstep.Pred.batch = ...`.
- `covpred.ml` is the registry: `let batches : Lockstep.Pred.batch list = [ B01_dec_cond.batch; ... ]`. Adding a
  batch to this list is how it registers. Nothing else registers, and nothing is registered at run time. The order
  of the list is the order of the `declare` lines in every coverage file.
- `tools/coverage/pred/check/predcheck.ml` is the batch check (P.6). It is a thin `main` around
  `Lockstep.Predcheck.run`. Do not change it.
- Nothing in `tools/coverage/pred/` reads files at run time. A batch stimulus may be read from a committed file
  (P.5).

## P.2 The types (`Lockstep.Pred`, tools/lockstep/src/pred.mli)

```ocaml
type view = {
  row : int;                                    (* K: 0-based stimulus row = the C.3 cycle number *)
  cycle : int option;                           (* the model's counter c (CYCLE) of the state before the row; None in a reset row *)
  rst : bool;                                   (* R is L or 1: the model was stepped with ~rst:true *)
  v : int;                                      (* V(c), the synchronized inputs of the row (13 bits) *)
  m : int;                                      (* M = V AND NOT (RBE2 << 5), RBE2 of the state before (README H.3) *)
  op : Model.op option;                         (* the OP of the row *)
  before : (string * Model.field) list Lazy.t;  (* Model.export of the state before the step (state c) *)
  after : (string * Model.field) list Lazy.t;   (* Model.export after the step (state c+1) *)
  outputs : Model.outputs;                      (* pads, PCs, valid, warn, ports, mons, events, accepts of the step *)
  get_before : string -> Model.field option;    (* lookup in [before] by export name (hashed) *)
  get_after : string -> Model.field option;     (* lookup in [after] *)
  dout_preset : int option;                     (* the stimulus's dout_preset line (H.2), None without it; W4 checker fixes 2 *)
}

type cases =
  | Single                   (* no case list: the single case "-"            C.3 "none"            *)
  | Labels of string list    (* explicit labels, declared order              C.3 "list:L1,L2,..."  *)
  | Dec of int * int         (* LO..HI, labels decimal                       C.3 "range:LO..HI"    *)
  | Hex of int * int * int   (* LO, HI, W: labels "0x" + W upper-case digits C.3 "range:0x..0x.."  *)

type pred = { id : string; cases : cases; make : unit -> view -> string list }

type expectation = First of int | Rows of int list | Never
type expect = { stim : string; bin : string; label : string; want : expectation }
type plant = { plant : string; target : string; wrong : unit -> view -> string list }
type batch = {
  batch : string;                          (* the batch name, e.g. "b01" *)
  preds : pred list;
  stims : (string * Stim.t Lazy.t) list;   (* the batch's own model-only stimuli, by name *)
  expects : expect list;
  plants : plant list;                     (* planted wrong predicates *)
}
```

Helpers (same module): `one` = `["-"]` (the hit of a `Single` bin); `dec n` and `hex ~width n` (canonical labels);
`value_before view name` and `value_after view name` (`Some n` iff the field is `V n`, `None` for X, NM or a
missing name); `cases_to_string`, `labels`, `mem`, `check_cases`.

`dout_preset` (added by the W4 checker fixes 2, `docs/plans/w4-checker-fixes-2/`, main-session ruling 38, for bin
RUN-032) is the same in every row of a run. It is the DOUT value the RTL side's program-SRAM read registers held at
power-up when the stimulus has a `dout_preset D` line (`tools/lockstep/README.md` H.2, H.6). The model's own DOUT is X
up to each core's first refetch whatever the preset. A batch stimulus gets a preset through
`Lockstep.Conv.Builder.create ~dout_preset:D`.

## P.3 Rules for a predicate

1. A predicate sees only its `view`: the model's exported state before and after the step, the model's outputs and
   the inputs (bins.txt L237-241). It never reads RTL state. It reads no file or clock, and uses no `Random` and no
   global mutable state. Its only state is what `make ()` creates. The writer calls `make ()` once per run and then
   calls the evaluator once per row, in row order 0, 1, ...
2. The evaluator returns the labels of the cases of bin `id` hit in this row: `[]` for none, `one` for a `Single`
   bin. Every label must be a case of `cases`, in canonical form (`dec`, `hex`, or a declared `Labels` string). A
   label that is not a case is a harness error: `RESULT ERROR: row K: hook coverage raised ...` (H.8.3). A label
   returned twice in one row counts once.
3. It is evaluated in every row of every run. That includes reset rows (`cycle = None`, `rst = true`) and the rows
   of a host-error window. In those rows the export is all X (`Model.export` of a stopped model, isa 6.2.3) and
   `outputs.valid` is false from the row after the erroneous write. Read values with `value_before` and
   `value_after`, which give `None` for X. Whether a hit counts is decided after the run, by the writer's segment
   (`cmp`, `unc`, `herr`; H.8.3) and the closure report (C.5: a passing run, the kind, the 11 error DIAG bins in
   `herr`). A predicate cannot see the segment and must not try to recompute it.
4. An exception raised by the evaluator is a harness error, like rule 2. Its message names the bin (H.8.3).
5. Only bins of kind SIM, VARIANT, DIAG and UNREACH have model-side predicates. SIM-OUT bins are the cocotb
   monitors' (bins:240-241), and FORMAL and EXCL bins have none. The batch check refuses other kinds (P.6).
6. One predicate per bin id in the whole registry.
7. The case list follows bins.txt's case rule (bins:58-66). A bin whose description lists cases ("Cases:", a range,
   "each/every ... of a stated set") declares exactly those cases. Otherwise it is `Single`. The review of the
   predicate code checks the declared list against the bin's description; this contract cannot check it.
8. META-001 ("ISR_CNT of any core holds the value 17 in some cycle") is a predicate like any other, and it belongs to
   the first batch. The writer refuses a registry without META-001 (H.8.5), because a lockstep or model-only file
   without its `declare` line makes the closure report INVALID. A batch check stimulus cannot hit it
   (expectation `Never`). The batch check enforces both (P.6 item 2).
9. VARIANT bins: the model is built with the stimulus's `build` line (H.2). A VARIANT predicate's batch stimuli use
   the variant build. Its lockstep hits come only from runs on an RTL built the same way (bins:44-50; C.5 marks).

## P.4 Labels of the case lists

- `Single`: the label is `-`.
- `Labels l`: the strings of l. Each is a word (0x21-0x7E) without `,`; at least one; no label twice.
- `Dec (lo, hi)`: `dec n` for lo <= n <= hi, where 0 <= lo <= hi.
- `Hex (lo, hi, w)`: `hex ~width:w n`, which is `0x` and exactly w upper-case hex digits, where 1 <= w <= 8 and
  0 <= lo <= hi < 16^w. For example `Hex (0, 0xFFFF, 4)` is `range:0x0000..0xFFFF` and the label of 163 is
  `0x00A3`.

## P.5 Batch stimuli and expectations

Each batch carries its own test, run on the model alone:

- `stims`: named lockstep stimuli (names `[A-Za-z0-9._-]+`, unique in the batch). Build them in code with
  `Lockstep.Conv.Builder` (h.ml-style helpers, `tools/lockstep/src/conv.mli`), or read a committed file with
  `lazy (Lockstep.Stim.read "path/from/the/tree/root.stim")`.
- `expects`: for a stimulus, a bin of this batch and one of its labels, what the model-only run must give:
  `First k` (the first row in which that case is hit is row k, in any segment), `Rows l` (exactly the rows of l,
  ascending) or `Never` (no hit). Write each expectation from the spec and the stimulus: isa or bins.tsv text, the
  OP and row you put into the stimulus. Do not copy it from a run of the predicate under test; a value copied from
  the code checks nothing. Every predicate of the batch has at least one expectation. META-001 has `Never`.
- `plants`: planted wrong predicates. Each `{ plant; target; wrong }` replaces the evaluator of bin `target` (a bin
  of this batch) by `wrong`. A plant must be a plausible misreading of the bin, for example an off-by-one cycle, the
  wrong core, `before` instead of `after`, a missed case, or a condition left out. At least one plant per batch.
- Scrub guard (main-session ruling 79, 2026-11-23; windows, vacuous and empty opt-outs: ruling 87 (d), fix 6,
  2026-11-23, on docs/plans/w4-n-pred5-review/review.md 2.2). After every reset block the chip runs the post-reset
  scrub for SCRUB_CYCLES = 256 cycles (isa 3.13.3: model counters 0-255 after that block); a host OP in those cycles
  has no effect, OP_REJ included, so a stimulus that puts its program, configuration or START there silently tests
  nothing (this happened to the first b17-ref and b1-fmt stimuli). The scrub after a reset block is a **scrub
  window**: window 0 follows the first block (the one `Pv.stim` always writes), window k the k-th block given in
  `~resets` (in index order). The model counter of a row is `Lockstep.Conv.Builder.counter`: 0 in the first row after
  a reset block. A stimulus that places host OPs in the scrub on purpose names the windows and says why with
  `~ops_in_scrub:([ w; ... ], "<reason>")`; the built stimulus's `sources` gets the line
  `ops-in-scrub (ruling 79): windows=<w>,<w>,...: <reason>` (windows ascending). `Pv.stim` refuses to build (it
  raises `Invalid_argument` with a message naming the rule, and the index, counter and window where there is one;
  the batch check reports it as an error of that stimulus) a stimulus
  1. with a host OP at a model counter below 256 in a window that no opt-out names (with no opt-out: in any
     window);
  2. whose opt-out reason is empty or only blanks, or contains a line break (a newline or a carriage return,
     anywhere in the reason, leading and trailing ones included; fix 7, 2026-11-23, main-session ruling 90 on role
     丁's INFO G33 in docs/plans/w4-ding8/STATUS.txt): the reason goes into one `source` line of the written
     stimulus file, and a newline there would end that line and start another (`Lockstep.Stim.of_string` splits the
     text at every newline);
  3. whose opt-out names no window, or one window twice;
  4. whose opt-out names a window that holds no host OP below counter 256 (a vacuous opt-out: it would only switch
     the guard off for that window).
  Opt-outs (fix 6, 2026-11-23): b03 run-c, window 0 (RUN-004: one OP of each type in counters 10-17); its second
  window, after the reset block at index 330, holds no OP and stays guarded. run-d (chip resets inside the scrub)
  and run-f (V changes inside the scrub) have no host OP in any window and carry no opt-out (fix 5 gave them
  vacuous ones, dropped in fix 6). `docs/plans/w4-n-pred7/stimguard` (fix 7; it supersedes
  `docs/plans/w4-n-pred6/stimguard`, whose source stays as the evidence of the fix-6 runs) checks the guard on
  stated cases and scans every batch stimulus: from its R column it finds each host OP below counter 256 and its
  window, and reads the opt-out line; the stimulus is WRONG if it does not build, has such an OP in a window its
  opt-out line does not name (or has no opt-out line), or has an opt-out line that is malformed, has an empty
  reason or one with a line break (the reason as written, before any trimming), names no window or a window twice,
  or names a window without such an OP; more than one opt-out line is WRONG too.

## P.6 The batch check (red first, plan 定19)

```
dune build ./tools/coverage/pred/check/predcheck.exe
./_build/default/tools/coverage/pred/check/predcheck.exe [--bins model/bins.tsv] [--out DIR] [--model COMMIT]
```

It runs inside the image (`env/remote/bm-run.sh`), from the tree root. It runs `Lockstep.Predcheck.run` on
`Covpred.batches`:

1. It reads `--bins` (default `model/bins.tsv`). Every registered id must exist there with kind SIM, VARIANT, DIAG
   or UNREACH.
2. It checks the registry: H.8.5 (ids, case lists, META-001 present), no id in two batches, every batch with at
   least one plant whose target is a bin of the batch, every predicate with at least one expectation, every
   expectation naming a stimulus of the batch, a bin of the batch and one of its labels, and stimulus names as in
   P.5. Each failure prints a `PRED-CHECK PROBLEM <batch> <text>` line.
   Added by the W4 checker fixes 2 (main-session ruling 37, role 丁's finding D5; P.3 rule 8, P.5): every expectation
   of META-001 must be `Never` (any other expectation is a PROBLEM, even one that holds), and a batch check stimulus
   that hits META-001 fails the batch. META-001's predicate is evaluated on every stimulus of every batch (in the green
   run of item 3 for the batch that owns it, in a separate model-only run of META-001 alone for the other batches),
   and a hit in any row is the PROBLEM `PRED-CHECK PROBLEM <batch> META-001 hit in stimulus <stim> at rows <rows>
   (a batch check stimulus cannot hit META-001, P.3 rule 8)`.
3. Green: for each batch, a model-only run (`Lockstep.Covfile.model_only`, H.8.4) of each of its stimuli with the
   batch's predicates. Each expectation prints `PRED-CHECK EXPECT <batch> <stim> <id>/<label> want=<...> got=<...>
   OK|WRONG`. A predicate that raises is a PROBLEM.
4. Red: for each plant, the same runs with the target's evaluator replaced by the plant. The plant is `KILLED` if
   at least one expectation of the batch that was OK in the green run (item 3) goes WRONG, `SURVIVED` if none does
   (W4 checker fixes 2, main-session ruling 37, role 丁's finding O1: an expectation already WRONG in the green run
   kills no plant; it fails the batch through `expect_wrong`), and `ERROR` if a run raises (a plant
   that crashes is not a wrong reading). This is the batch's red run on the model alone with a planted wrong
   predicate (定19). Line: `PRED-CHECK PLANT <batch> <plant> target=<id> KILLED|SURVIVED|ERROR <detail>`.
5. `PRED-CHECK SUMMARY batches=<b> preds=<p> expects=<e> expect_ok=<a> expect_wrong=<w> plants=<n> killed=<k>
   survived=<s> errors=<x> problems=<q>`, then `PRED-CHECK RESULT PASS` iff b >= 1, q = 0, w = 0, s = 0, x = 0 and
   n >= b. Otherwise `PRED-CHECK RESULT FAIL`. Exit 0 iff PASS, 1 on FAIL, 2 on a usage error. Read the RESULT
   line, not the exit status.
6. With `--out DIR` (an existing directory), after the checks it also writes, for each stimulus of each batch, a
   model-only coverage file `DIR/<batch>-<stim>.cov` with every registered predicate (C.3 `source model-only`, run
   id `predcheck-<batch>-<stim>`, model `--model`, default `-`). Run `tools/coverage/closure_report.py` on DIR to
   see that the files are valid. That is not a closure claim: the batch stimuli are not a V2 run set.

A batch is used, meaning its predicates are in `Covpred.batches` when V2 runs write coverage files, only after a
`predcheck.exe` run in which every plant of the batch was KILLED and the RESULT was PASS. Record that run in the
batch's package directory (`bm-runs.txt` and raw output). If a later change to a batch's predicates leaves a plant
SURVIVED, the batch check is red, and the fix is a better expectation, never the removal of the plant.

Not part of the batch check: whether the declared case list matches the bin's description (P.3 rule 7; review), and
whether a V2 run set closes a bin (the closure report, `tools/coverage/README.md`).

## P.7 RUN-038: the two-run check (no per-row predicate)

Added 2026-11-21 by role 乙 (`docs/plans/w4-run038/`), before the code. The predicate review names role 乙 as the
owner (`docs/plans/w4-n-pred1-review/review.md` §5 N-2; `docs/plans/w4-n-pred1/STATUS.txt` NEEDS-SIGNAL; main-session
rulings 29 and 38). The bin (`model/bins.tsv`, kind SIM): description "Paired runs: the same halted OP sequence under
two different V streams gives equal state outside the H-FREEZE exempt set in every cycle"; how reached "Two lockstep
runs, states compared by script". A predicate sees one run, so no batch declares RUN-038; the hit comes from the
script below. The property is isa §2.18.3 (H-FREEZE and the halted-OP lemma, L1446-L1490: "boundary state at t+1
outside the exempt set above depends only on boundary state at t outside that set and on OP(t), not on M").

### P.7.1 Command

```
run038.exe pair STIM_A COV_A STIM_B COV_B --model COMMIT --out FILE [--plant ITEM@ROW]
run038.exe gen --ops-seed S --v-seed T [--rows N] OUT
```

`tools/coverage/run038/` (library `lockstep_run038`, module `Pair`; executable `bin/run038.exe`; tests
`test/test_run038.exe`; libraries `lockstep` and `modelrun_model` only). Runs inside the image from the tree root.

A run is a pair (stimulus file, coverage file) of one `lockstep.exe run STIM --rtl ... --coverage COV` (README H.8.6).
Why model states suffice: in a run whose every row is compared with 0 mismatches, the RTL side equals the model in
every compared item of every row (H.5), so model A = model B outside the exempt set implies RTL A = RTL B in those
items. The script steps the model itself on both stimuli (`Model.create ~build`, `Model.step ~rst:(R <> 0) ~v:V ?op`,
as `Covfile.model_only` does) and compares `Model.export` after each row (state c+1).

### P.7.2 Decision, in this order

1. **Inputs** (any failure: `ERROR`): both stimuli parse (`Stim.read`); both coverage files start with
   `protoemu-coverage 1` and have the header keys `run`, `stimulus`, `source`, `model`, `design`, `cycles`,
   `compared`, `mismatches`, `verdict` (C.3; their full validity is the closure report's job); `source` is `lockstep`;
   `stimulus` ends in `@md5:<hex>` with hex = the MD5 (OCaml `Digest.file`, as the LOCKSTEP line) of the given
   stimulus file; `cycles` = the stimulus's row count; `model` of both = `--model`; `design` of A = of B; the two run
   ids differ; with `--plant`, ITEM is an export name and ROW a row of the stimuli. "Export name" (amended
   2026-11-22, W4-J fix round, main-session ruling 68, role 丁's case R78): a name of the V2 export list of
   tools/lockstep/MAPPING.md section 2, that is a name of the fixed list (`Lockstep.Names.fixed`) or a FIFO entry
   `core<n>.TXF.<k>` / `core<n>.RXF.<k>` (n = 0, 1, 2; `Lockstep.Names.fifo_entry`), which is in the export only
   while that FIFO holds more than k entries. (Until the amendment only the names of a model at reset were
   accepted, so every FIFO entry was refused.)
2. **Premises** (each printed; any one false: `MISS`, the pair is not a RUN-038 pair):
   - `passing`: each run has `verdict PASS`, `mismatches 0`, `compared` = `cycles` (every row compared, so no
     host-error window and no uncompared row), no `herr` line, a `declare` line for META-001 and no hit line of it;
   - `same-build`: equal build constants and equal `dout_preset` (or both none);
   - `same-ops`: equal row counts, equal R in every row, equal OP in every row ("the same OP sequence");
   - `v-differ`: V(A) ≠ V(B) in at least one row ("two different V streams");
   - `halted`: in both runs, in every row, every core is HALTED in the state before and after the step (export
     `core<n>.RUN` = 0, n = 0, 1, 2), and the model's outputs are valid and the model is not stopped ("halted OP
     sequence"; premise 1 of §2.18.3).
3. **Comparison** (only when every premise holds): in every row K, every item of the export after the step is equal
   in A and B (same `Model.field`: `V n`, `X` or `NM`), except the exempt set of §2.18.3 in export names: `CYCLE`
   (the cycle counter), `VIS_PREV`, `RBE1`, `RBE2` (self-drive OE readback stages), `RBV1`, `RBV2` (readback value
   stages), and `TP0` (`TP1`) in a row where it is not `V 0` in A or in B. A differing item: `FAIL` (the property
   does not hold for this pair; a finding to adjudicate, the bin is not hit). The rows of the reset block and of the
   scrub are compared too ("in every cycle").
4. Otherwise `HIT`.

`--plant ITEM@ROW` (the comparator's self-test, never on a V2 claim): before the comparison of row ROW, B's value of
ITEM is altered (`V n` → `V (n lxor 1)`, `X` or `NM` → `V 0`). On an item outside the exempt set the result must be
`FAIL` at exactly that row and item; on `VIS_PREV` it must stay `HIT`. A pair file is never written with `--plant`.
A FIFO entry ITEM that is not in B's export after the step of row ROW (the FIFO holds k entries or fewer there):
`ERROR` `plant item ITEM is not in B's export at row ROW` (the plant would not act; amended 2026-11-22 with the
export-name reading of step 1), decided when the comparison reaches row ROW; an earlier differing row is a `FAIL`
as without the plant.

### P.7.3 Output, exit status, the pair file

Lines: `RUN038 INPUT A|B run=<id> stim=<path> md5=<hex> rows=<n> verdict=<v> mismatches=<m> compared=<c>`, `RUN038
PREMISE <name> OK|NO <detail>` (the five, in the order above), on a FAIL up to 20 lines `RUN038 DIFF row=<K>
item=<name> a=<v> b=<v>` of the first differing row, `RUN038 COUNTS rows=<n> v_rows_differ=<d> items_compared=<i>
exempt_differ=<e>` (e = rows in which some exempt item differs: the V streams reach the state, only there), and last
`RUN038 RESULT HIT|MISS|FAIL|ERROR <reason>`. Exit 0 HIT, 1 MISS, 3 FAIL, 2 ERROR or usage.

On `HIT` (and only then; not with `--plant`) FILE is written, a C.3 `protoemu-coverage 1` file of `source lockstep`;
FILE must not exist (never overwritten) and its directory must exist (else ERROR before any work):

| line | value |
|---|---|
| `# ...` | `written by run038.exe (tools/coverage/pred/README.md P.7)`, and the run ids and stimulus fields of A and B |
| `run` | `run038.<run A>.<run B>` |
| `test` / `seed` | `run038-pair` / `-` |
| `source` | `lockstep` |
| `build` | the seven lines of H.8.3 from the stimulus |
| `model`, `design` | the inputs' (equal) values |
| `stimulus` | `<stimulus of A>+<stimulus of B>` |
| `cycles`, `compared` | N = the row count; N |
| `mismatches`, `verdict` | `0`, `PASS` |
| `declare` | `META-001 none`, `RUN-038 none` (the description lists no cases: Single) |
| `hit` | `RUN-038 - cmp 1 <N-1>` (the property is established at the last row) |
| `end` | `2 1` |

Integration (C.5, C.7): the pair file goes into the V2 run set next to the runs' own files; the closure report counts
its hit as any lockstep `cmp` hit of a passing run, so RUN-038 is CLOSED iff the run set holds a pair file. The closure
tool is not changed. No covpred batch declares RUN-038 (b03 leaves it out); if one ever did with a case list other
than `none`, the closure report would be INVALID (`declare-differs`).

### P.7.4 The generator and the tests

`run038.exe gen` writes a lockstep stimulus (H.2, the W4-W5 build): one L row and two 1 rows, then N rows (default
3000; S, T and N are decimal numbers >= 0, anything else gives the usage text, exit 2; N has no lower bound:
amended 2026-11-22, W4-J fix round, main-session ruling 68, role 丁's case G04, the earlier refusal of N < 500
had no stated reason; with N <= 420 no OP is placed, since the first OP would be at counter 400 and OPs stop
before N - 20). The OP rows come from `--ops-seed` alone: the first OP at counter 400 (after the scrub), then one every 6-25
cycles until N - 20: WCFG to the chip unit (any address, any data; weight 30 %) and to cores 0-2 (20 %), WREG (15 %),
PUSH (8 %), POP (7 %), WEVT (5 %), WPROG (5 %), CTRL STOP, per-core RESET or MODE ← DRIVE on cores 0-2 (6 %), latch
clear (4 %); never START, STEP or MODE ← SHADOW. V comes from `--v-seed` alone: 0 in the first two rows after the
reset block (S4), else a random 13-bit value per row. An OP is dropped when, on the model with V = 0 in every row or
with V = 0x1FFF in every row after the S4 rows, it makes a core leave HALTED, makes a host error, or gives a H.5 定3
condition (SHADOW with CHECK ≠ 0, a `SHD.*` or `LEARN.*` export ≠ 0) in a later row; the OP rows therefore do not depend
on `--v-seed`, and two V seeds with one ops seed give a pair (whose `halted` premise the check still tests).

Tests (`test_run038.exe`, one `PASS|FAIL <name>` line each, `RUN038-TESTS SUMMARY pass=<p> fail=<f>`, exit 1 on any
failure), written before the implementation; stimuli from `gen` and coverage files written by the test for them
(passing lockstep headers with the right MD5): good pair HIT, the pair file's lines as in P.7.3 and its exempt_differ
> 0; plant on `core1.X` FAIL at that row and item; plant on `VIS_PREV` HIT; bad pairs, each with its outcome and the
premise or input named: identical V streams (MISS `v-differ`), one OP changed (MISS `same-ops`), a START OP in both
(MISS `halted`), B with `mismatches 1` (MISS `passing`), B with `compared` = N - 1 (MISS `passing`), B's MD5 wrong
(ERROR), B's `model` different (ERROR), B one row shorter (MISS `same-ops`), the same run id twice (ERROR). Added 2026-11-22 (W4-J fix round, before the fixes): plant on a
FIFO entry `core<n>.TXF.0` in the first row where B's export holds it (FAIL at that row and item) and in row 0, where
no FIFO holds an entry (ERROR naming the row); and `tools/coverage/run038/test/cli-tests.sh` (run from the tree root
after `dune build`; lines `PASS|FAIL <name>`, `RUN038-CLI SUMMARY pass=<p> fail=<f>`, exit 1 on any failure; every
command under `timeout 120`): `gen --rows 50` exit 0 with 53 rows and 0 OPs, `gen --rows 0` exit 0 with 3 rows,
`gen` without `--rows` 3003 rows, `--rows -1` and `--rows x` the usage text with exit 2 and no file.
Red: a stated stub of `Pair` (`docs/plans/w4-run038/stub/pair.ml`: every decision `ERROR stub`, no file) makes every
test FAIL. Green: every test PASS. Then a real pair on the build machine (`docs/plans/w4-run038/job.sh`): two
lockstep runs `--rtl cyclesim --coverage` of `gen` seeds (1, 1) and (1, 2), `run038.exe pair` HIT, and the closure
report on the three files shows `BIN RUN-038 ... CLOSED`, on the two run files alone `OPEN`.

Added 2026-12-02 (W6-C3 round 2, role 乙; ruling W6-42 (2) in docs/plans/2026-11-29-w6-progress.md; review
docs/plans/w5-contract-review/review.md §3 16): change after the freeze. From the freeze of the coverage contract on,
a change of P.1-P.7 follows tools/coverage/README.md C.24: a tightening (no status or verdict can become better) is
made with a test red on the frozen text and recorded as "Tightened <date>"; every other change (loosening,
correction, re-reading, new evidence path) is an owner ruling under design v1 §13 that names the reports it voids;
earlier reports and receipts are not inherited. Since this round the H.8 writer also writes one `pred` header line
per `.ml` and `.mli` file of this directory (tools/coverage/README.md C.3, tools/lockstep/README.md H.8.3), and an
official closure report requires those lines to match the files under its `--root` (C.16 `pins`).

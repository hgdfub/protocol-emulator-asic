# tools/lockstep — the V2 lockstep harness (W4-C onward) and its tools

Started 2026-11-19 by W4-A2 (role 乙, harness side). The harness itself (stimulus format, comparator, runners,
`MAPPING.md`) comes with W4-C. What is here now:

| Path | What | Status |
|---|---|---|
| `lint.sh`, `lint-waivers.vlt` | product lint policy (u09 §3.12, open point 5; W4 plan 定1 lint row) | contract below; tests `tests/lint/` |
| `probe/vsmoke/` | Verilator C++ path smoke test (W4-A2 task 1) | probe; results `docs/plans/w4-a2/README.md` |
| `probe/sram/` | IHP SRAM behavioural model under Verilator (W4-A2 task 3) | probe |
| `probe/names/` | named internal registers in Cyclesim and Verilator (W4-A2 task 4, plan 险5) | probe |
| `src/` | library `lockstep`: stimulus format, converters, comparator (定5), model-as-RTL adapter, fault hook, coverage hook | W4-C; contract in section "The lockstep harness" below |
| `cyclesim/` | library `lockstep_cyclesim`: the Cyclesim RTL side of the product chip boundary (`hw/rtl`) | W4-C |
| `bin/` | executable `lockstep.exe` (command line below) | W4-C |
| `tests/harness/` | tests of the harness (`run-tests.sh`, `test_lockstep.exe`, fixtures) | W4-C |
| `MAPPING.md` | name-map conventions, the default mapping table, the structural self-check | W4-C |

Probes are throw-away evidence, not harness code. Build outputs go to `_work/` (not tracked).

## lint.sh (contract)

Written 2026-11-19 before the script. Bad examples are to be written from this section alone. Tightened by the
W4-A fix (2026-11-19, before the code; `docs/plans/w4-a-fix/`): subsection "Sources: no inline tool directives",
the `.vlt` rule under Usage, and the ERROR cases that follow from them.

### Usage

```
tools/lockstep/lint.sh [--waivers FILE.vlt] [--top-module NAME] [-DNAME[=VALUE]]... [-f LISTFILE]... [FILE]...
```

- `FILE`: a Verilog or SystemVerilog source. `-f LISTFILE`: a text file with one source path per line (blank lines
  and lines starting with `#` ignored; relative paths are relative to the list file's directory). At least one
  source in total. A source whose name ends in `.vlt` (any case) is an ERROR: Verilator would read it as a
  configuration file, that is a second waivers file outside the checks below (W4-A fix).
- `--top-module NAME` is passed to Verilator. Modules that are not instantiated under the top module are not
  elaborated and Verilator reports few or no warnings for them, so the top must instantiate everything that is to
  be linted. Without `--top-module`, more than one top-level module is itself a warning (MULTITOP).
- `-DNAME[=VALUE]` is passed to Verilator as a define (for example `-DFUNCTIONAL`).
- `--waivers FILE.vlt`: the waivers file; default `tools/lockstep/lint-waivers.vlt` next to the script.
- Nothing else is accepted: any other argument starting with `-` (for example `-Wno-fatal`, `-Wno-WIDTH`) is a
  usage error. The only way to silence a warning is a waiver with a reason.
- Every source path is handed to Verilator as an absolute path.

### Sources: no inline tool directives (W4-A fix, 2026-11-19)

Before Verilator runs (and before the waivers file is read), every source, those named by `-f` lists included, is
read as text, line by line. A hit is a line that contains

- `//` or `/*` followed, after optional blanks, by `verilator`, `synopsys`, `pragma`, `lint_off`, `lint_on`,
  `translate_off` or `translate_on` (case ignored), the same pattern as check 2 of the product lint step
  (`hw/README.md` section 9.1); or
- the directive `` `verilator_config `` (which opens configuration commands such as `lint_off` inside a source).

The match is on the text, so it also hits inside a string literal. Every hit is printed as one line
`lint: inline tool directive: <file>:<line>: <text>`, then the run ends with ERROR (exit 2, last line
`LINT RESULT ERROR: <k> inline tool directive(s) in the sources (first <file>:<line>); waivers go in the waivers
file`), and Verilator is not run. Reason: an inline `lint_off` (or `` `verilator_config `` block) silences a
warning outside the waivers file, without a reason (`docs/plans/w4-a-bad/README.md` note G4).

### What it runs

`verilator --lint-only -Wall [--top-module NAME] [-D...] WAIVERS.vlt SOURCES...`, with the Verilator found on
`PATH`. Its version line and the full command are printed first.

### Verdict (warnings are errors)

- PASS, exit 0, last line `LINT RESULT PASS (<n> sources, <k> waivers)`: Verilator exited 0 and printed no line
  starting with `%Warning` or `%Error`.
- FAIL, exit 1, last line `LINT RESULT FAIL (<w> warnings, <e> errors, verilator rc=<rc>)`: Verilator exited non-zero,
  or printed any `%Warning` or `%Error` line (the line check holds even if Verilator's exit status were 0).
- ERROR, exit 2, last line `LINT RESULT ERROR: <why>`, Verilator not run (or not judged): usage error, no source,
  a source or list file or the waivers file not readable, a source named `*.vlt`, a source with an inline tool
  directive, `verilator` not on `PATH`, or a malformed waivers file.

### Waivers file

A Verilator configuration file (`.vlt`), checked line by line by lint.sh before Verilator runs. Allowed lines:

- blank lines, and comment lines whose first non-blank characters are `//`;
- exactly one line `` `verilator_config `` (before any waiver);
- waiver lines of exactly this form (one or more spaces between items):

  ```
  lint_off -rule RULE -file "GLOB" [-lines N | -lines N-M | -match "TEXT"] // reason: REASON
  ```

  - `RULE`: one Verilator warning code, upper-case letters, digits and `_` (for example `UNUSEDSIGNAL`).
  - `GLOB`: Verilator matches it against the file name as passed, which is absolute (see above), so it should start
    with `*/`. It must contain at least one character other than `*` and `?`: a waiver for every file is not
    allowed.
  - `REASON`: the written reason, at least 15 characters after `// reason: `.

Any other line (another configuration command such as `public` or `lint_on`, a `lint_off` without `-rule` or without
`-file`, a waiver without a reason) is an ERROR. Waivers that match no warning are not detected (not checked).

The product waivers file `lint-waivers.vlt` started empty. Each waiver added later names the generated construct and
why it is acceptable; the receipt that adds it cites the Verilator message it waives. Waivers today (W4-A fix,
2026-11-19, receipt `docs/plans/w4-a-fix/README.md`): UNUSEDSIGNAL and UNDRIVEN for each of the two port-only macro
views `test/rtl/lint/views/RM_IHPSG13_1P_<256|512>x16_c2_bm_bist.v`, which replace the probe views' inline
`lint_off` pairs (`hw/README.md` section 9.1).

### Tests

`tests/lint/run-tests.sh [LINT]` (fixtures in `tests/lint/`): clean source PASS; a default warning (WIDTHTRUNC), a
`-Wall`-only warning (UNUSEDSIGNAL), LATCH and a syntax error FAIL; a waiver removes exactly its warning and not the
same warning in another file; malformed waivers files (no reason, short reason, no rule, no file, `*` file, another
command, missing file) ERROR; `-D` reaches Verilator; `-f` lists; `--top-module`; usage errors.

`tests/lint-meta/run-tests.sh [LINT]` (W4-A fix; fixtures in `tests/lint-meta/`): each inline directive form
(`/* verilator lint_off */`, `// verilator lint_off`, `//verilator public`, `// synopsys translate_off`,
`// pragma protect`, `/* LINT_ON */`, `` `verilator_config ``, a hit reached only through a `-f` list, a hit in the
second of two sources) is ERROR with the `lint: inline tool directive` line naming file and line, and Verilator is not
run (a fake `verilator` on `PATH` records any call); a `.vlt` source is ERROR; the near misses (the word
`verilator` later in a comment, `lint_off` not right after the comment opener) still PASS. Ends with
`LINT-META-TESTS RESULT PASS|FAIL (k/n)`, exit 0 only on PASS.

## The lockstep harness (contract, W4-C)

Written 2026-11-19 by W4-C (role 乙) **before** the harness code, so that bad cases can be written from this
section, `MAPPING.md`, the W4 plan (定3, 定5, 定10, 定19) and u08 (`docs/plans/2026-11-19-w4-understand/08-model-and-harness.md`)
alone. Spec citations are to tag `s13-w3c` (isa lines 1-300 are the same at `s13-w4a`). Everything that compiles or
runs OCaml runs on the build machine (`env/remote/bm-run.sh`, image `protoemu-hdl:w1-locked`).

Changed by the W4-C fix (2026-11-19, `docs/plans/w4-c-fix/`), after role 丁's blind cases were calibrated
(`docs/plans/w4-c-bad/calibration/README.md` sections 5-8) and the main session ruled (`docs/plans/2026-11-19-w4-progress.md`,
rulings of 2026-11-19 18:4xZ): H.5 ② (the DOUT window closes with the refetch row: X5/X7 were a harness defect),
H.5 ④ and H.7 (G6, ruling 3: the words of the model-only segment), H.6 (faults `model-add`, `model-rename`,
`model-dup`), H.7 (the row that ends a run with ERROR or INVALID prints a STOP-ROW block, not a FIRST-MISMATCH
block), H.9 (the new tests). Rulings 1 and 2 (N3, Z1) change role 丁's cases, not this contract.

Changed by the W4-C scope step (2026-11-19, `docs/plans/w4-c-scope/`; written here before the code, so that role 丁
can write bad cases from this text), after the main session's rulings 12, 13 and 15 of 2026-11-19 22:4xZ
(`docs/plans/2026-11-19-w4-progress.md`): H.10 (new: the named scope `--scope D`), H.6 (the "never fired" rule for
the `model-*` faults, ruling 13; the `--scope` option; how the sides present a register-array FIFO), H.5 ⑥ and
`MAPPING.md` §3 (the register-array form of the FIFO row, as W4-D D2 built it; ruling 15), `MAPPING.md` §3 (internal
rows `core<n>_stalling`; the `core<n>.RUN` encoding confirmed), H.7 (the never-fired RESULT text; the scope RESULT
lines refer to H.10), H.9 (the new tests). Without `--scope` and without a never-firing fault every run prints and
exits as before.

Amended in the W4-C scope step after its first green run (green1, 2026-11-19, `docs/plans/w4-c-scope/`), before
the code change: FIFO_DEPTH of the register-array form (H.5 ⑥, H.6 (b) and (d), `MAPPING.md` §3) is the RTL side's
build, i.e. the stimulus's unless an `rtl-build` fault (`--rtl model` only) changes it, not always the stimulus's.
Reason: with the stimulus's depth, a model side built with `rtl-build:fifo_depth=6` (or 8 on a depth-6 stimulus) failed
the self-check (registers `MEM_6`, `MEM_7` missing, or unnamed) instead of the PARAM mismatch that the existing test
`f-rtl-build-fifo6` and calibration cases P1, P2 require; the memory form had the same effect through the size the
side reports. A side without an `rtl-build` fault (every Cyclesim run) still needs exactly the stimulus's FIFO_DEPTH
registers.

Changed by the W4 checker fixes (2026-11-21, `docs/plans/w4-checker-fixes/`; written here before the code), after
role 丁's blind cases of the scope step (`docs/plans/w4-c-scope-bad/README.md`, findings 1 and 2) and the main
session's rulings 18 and 19 of 2026-11-21 (`docs/plans/2026-11-19-w4-progress.md`): H.6 (new paragraph "Refused
faults": `rtl-build` on the Cyclesim side is refused, ruling 18; a read fault on a node the RTL side does not have is
refused, ruling 19), H.7 (the two refusal texts and the output of a refused run), H.10 item 2 (the refusal applies to
scope runs too), H.9 (the new tests). A run without such a fault prints and exits exactly as before.

Changed by the W4-N coverage hook writer (2026-11-21, `docs/plans/w4-n-hook/`; written here before the code; W4 plan
定19, row W4-N "hook" part, role 乙): H.8 (two more `row_info` fields, `mismatched` and `stopped`; the writer
`Lockstep.Covfile` of the `protoemu-coverage 1` files of `tools/coverage/README.md` C.3; the predicate interface
`Lockstep.Pred` for role 己, whose own contract is `tools/coverage/pred/README.md`; the model-only runner and the
batch check `Lockstep.Predcheck`; the options `--coverage FILE` and `--cov-*` of `lockstep.exe run`), H.10 item 5
(what a scope run with `--coverage` does), H.9 (the new tests). A run without `--coverage` prints and exits exactly
as before; an OCaml caller that passes no hook sees no change.

Changed by the W4-D V2 core bench round 2 (2026-11-21, `docs/plans/w4-d-v2/` README 8.13; main-session ruling 25;
written here before the code): the default mapping rows `core<n>.ACC` are `signed core<n>_acc` (`MAPPING.md`
introduction; W4-E E1 built the ACC form, hw/README.md 15.11.1), no longer `acc_as_r core<n>_nco_r`. Nothing else in
H.1-H.10 changes: rule ⑤ keeps both row kinds, and the scope lists S_D and L_D of H.10 are unchanged (`core<n>.ACC`
stays in L_D). H.9: the tests that named `core1_nco_r` under the default mapping name `core1_acc` (the same check on
the default's node), and the remaining-phase cases keep their faults and expectations through a mapping in that form
(unit tests `run.fault_r_off_by_256`, new `run.acc_r_mapping_green`; command-line cases `f-acc-r-256`, new
`base-nco-acc-r`, `scope-left-out-acc-r`); new `mapping.acc_rows_signed`, `run.fault_acc_signed_off_by_256` and
`f-acc-signed-256-default`. A mapping file or a fault spec that names `core<n>_nco_r` with the default rows now names no
node of the model side and is refused (H.6 "Refused faults").

Changed by the W4 checker fixes 2 (2026-11-21, `docs/plans/w4-checker-fixes-2/`, role 乙; written here before the
code), after role 丁's blind cases of the coverage hook writer (`docs/plans/w4-n-hook-bad/STATUS.txt`, D1-D5 and O1)
and the main session's rulings 37 and 38 of 2026-11-21 (`docs/plans/2026-11-19-w4-progress.md`):

- H.7 (ruling 37, D2-D4): c and K of `RESULT MODEL-ONLY from cycle c (row K)` are the counter and row of the first
  model-only row, i.e. the row after the host-error row (H.5 ④ compares the host-error row). Until now K was the
  host-error row (for `hosterr.txt`: row 265, cycle 262; now row 266, cycle 263). N and M do not change.
- H.8.3 (ruling 37, D1): the RESULT ERROR of a raising predicate names the bin.
- `tools/coverage/pred/README.md` P.6 (ruling 37, D5 and O1): every expectation of META-001 is `Never`, a META-001 hit
  in a batch check stimulus fails the batch, and a plant is KILLED only through an expectation that was OK in the
  green run.
- H.2, H.6, H.7, H.8.2 (ruling 38, bin RUN-032): an optional stimulus line `dout_preset D`. The Cyclesim side holds D
  in every stand-in DOUT register at power-up, the LOCKSTEP line shows it, and the predicate view carries it.
- H.9: the new tests.

A run whose stimulus has no `dout_preset` line, whose predicates do not raise and that has no host error prints and
exits as before.

Changed by the engine V2 (2026-11-21, `docs/plans/w4-f-v2/` README section 1, role 乙; main-session rulings 40 and 42;
written here before the code): W4-F built the bit engine (F1 174f833, F2 5488f22), so `MAPPING.md` section 4 item 5
(`const0` for the 34 engine items of every core while the engine was a stub) is retired: `Mapping.const0_allowed`
allows none of them (`const0-not-allowed`), and the default table, unchanged, self-checks PASS on the `--rtl cyclesim`
chip at an engine pin. H.9: expectations corrected for the engine pin (each in its own commit, with the reason of
`docs/plans/w4-f-v2/` README 1.2): `mapping.const0_allowed_w4f` (none of the 34 items allowed), `cyclesim.g2_selfcheck_w4f`
(0 problems), `cyclesim.g2_selfcheck_pass_w4f_const0` (102 `const0-not-allowed` and 102 `register-unmapped`),
command-line cases `selfcheck-cyclesim-g2` (PASS), `selfcheck-cyclesim-g2-w4f` and `selfcheck-model-w4f` (FAIL,
`const0-not-allowed`), `chk-cs-pattern-selfcheck-g2` and `chk-cs-no-fault-selfcheck-g2` (the default table); new tests
`mapping.const0_engine_retired`, `cyclesim.engine_registers_mapped`. These tests describe the chip at an engine pin: on
a pin before W4-F (16ef800 .. 7185c30, 12281ae) they are red by design. Nothing else in H.1-H.10 changes.

Changed by W7-R4M (2026-12-13, `docs/plans/w7-r4m/`, role 乙; main-session ruling W7-141, option (A); written here
before the code): the RTL of 4d5de8f5 has no wires `core<n>_hold`. `MAPPING.md` gets the row kind `derive` (section 3;
"Changed 2026-12-13") and the default rows `mon.<n>.hold derive core<n>.RUN=2 core<n>.INIT_HOLD=1`. H.5 ①: every
item is still compared in every row; a derive row's RTL value is computed from its terms' rows, read with the same
read (before the edge for a pre item). H.6: the self-check resolves the nodes of a derive row's terms' rows (problem
`node-unresolved` of the derived item) and reports `derive-term` (`MAPPING.md` section 5); the `--rtl model` adapter
presents those nodes before the edge from the model's state before the step (the reset state in a reset row, as H.4
describes the Cyclesim side). H.10 item 1: in a scope run a derive term whose item the scope leaves out is not read
and counts as 0, and needs no row (item 3 (a), (b)); scope D leaves out `core<n>.INIT_HOLD`, so in its runs
`mon.<n>.hold` is 0 (rule D3 of w4-d-v2 README section 3 keeps `INIT_HOLD` 0). H.9: new unit tests `w7r4m.*`; one
corrected expectation in its own commit: `scope.selfcheck.left_out_rows_optional` now also requires, in its full
(unscoped) control self-check of a mapping without the L_D rows, exactly the 3 problems `derive-term mon.<n>.hold:
term core<n>.INIT_HOLD has no mapping row` (measured, `docs/plans/w7-r4m/raw/j2-20261213202228.txt`).
(A first version read the left-out term in a scope run; job J1 of `docs/plans/w7-r4m/` measured three scope tests
WRONG with it: `scope.left_out_nodes_not_read` read `core0_init_hold`,
and `scope.selfcheck.left_out_rows_optional`, `scope.selfcheck.run_without_left_out_rows` got `derive-term` for the
omitted `core<n>.INIT_HOLD` rows; the rule above keeps H.10 as it was.)

### H.1 What it does

Per clock cycle it drives the reference model (`Modelrun_model.Model`, the sources of `model/src` at the
checked-out commit) and one RTL side with the same inputs, and compares (W4 plan 定5):

- before the clock edge: the R1 pad set (`uo_out[6:0]`, `uio_out[7:0]`, `uio_oe[7:0]`), the three PCs, each core's
  program-SRAM port (MEN, WEN, REN, ADDR, DIN) and the P1 monitors of isa §3.14.8 (refetch, issue, stall, retire,
  trap, hold, halted) of each core, against the model's `outputs` of the cycle;
- after the clock edge: every item of `Model.export` (state c+1), against the RTL registers named in the
  mapping (`MAPPING.md`).

RTL sides (H.6): `model` (the model-as-RTL adapter: a second model instance presented under RTL names, used to
show the harness green on a good baseline and red on injected faults) and `cyclesim` (Hardcaml Cyclesim of the
product chip boundary, `hw/rtl`). The Verilator side `--rtl verilator` (W4-J): H.11.

### H.2 Stimulus format "lockstep stimulus 1"

A text file; `#` starts a comment line (only whole lines); blank lines are ignored; tokens are separated by
blanks. Lines, in this order:

```
lockstep stimulus 1                       first non-comment line, exactly
source TEXT                               0 or more: provenance (converter, input file, sha256), copied into reports
period P                                  exactly once: 20 or 25 (ns; carried, not used by the comparison)
build fifo_depth=F pkt_hw=H latch_present=L shd_present=S init_rtl=I follow_rtl=W rec_depth_log2=D
                                          exactly once, all 7 keys exactly once, any order; values decimal or 0x/0b
dout_preset D                             0 or 1 times, before `rows`: D exactly 4 hex digits (W4 checker fixes 2, ruling 38)
rows N                                    exactly once, N >= 1
K R V OP                                  exactly N row lines, K = 0, 1, ..., N-1 in order
```

- `R` (reset column): `L` = `rst_n` is low in this row (the chip is in reset; `rst_sync` is asserted at the
  boundary), `1` = `rst_n` is high but `rst_sync` is still asserted (the two synchroniser cycles s+1 and s+2 of
  isa §3.13.2), `0` = `rst_sync` deasserted.
- `V`: exactly 4 hex digits, at most `1FFF`: the synchronized inputs V(c) of isa §1.5 (bit i = external input i).
- `OP`: `-` (no OP) or `T.AAA.DDDD` (T decimal 0-7, AAA exactly 3 hex digits at most `3FF`, DDDD exactly 4 hex
  digits): an OP-bus value with valid = 1 (isa A.8), the same text as a ditto trace (`tools/ditto/trace.ml`).
- `build`: the model's build constants (`Model.build`; isa §1.10); `fifo_depth` 8 or 6, `pkt_hw` and `shd_present`
  0-7, `latch_present`, `init_rtl`, `follow_rtl` 0 or 1, `rec_depth_log2` 8 or 9, and `Model.create` must accept the
  record (`latch_present = 0` only with `shd_present = 0`). The W4-W5 build (定3) is
  `fifo_depth=8 pkt_hw=0b111 latch_present=1 shd_present=0b001 init_rtl=1 follow_rtl=0 rec_depth_log2=9`; every
  converter writes it unless told otherwise.
- `dout_preset`: the value D (0000-FFFF) that every core's program-SRAM read register (DOUT) holds at power-up
  on the RTL side (H.6), for the directed runs of bin RUN-032 ("three runs with DOUT preset in model and RTL to
  0xFFFF (illegal), 0xC701 (EVTW, stalls), 0x0500 (jump)"). The model needs no preset: its DOUT is X up to a core's
  first refetch, a core executes nothing before it, and DOUT is not compared in that window (H.5 ②). Without the
  line the stimulus has no preset, and every side powers up as before. The predicate view carries it (H.8.2).
  `lockstep.exe convert` never writes it; `Lockstep.Conv.Builder.create ~dout_preset:D` does, and `Stim.to_string`
  writes it after the `build` line when the stimulus has one.

Validity rules (a violation is a parse error naming the line; nothing is run):

- S1 the header lines as above (each once, `dout_preset` at most once, `rows` before the first row line), N >= 1, exactly N row lines, K
  consecutive from 0, every field as above.
- S2 row 0 has `R = L` (the chip starts in reset).
- S3 a *reset block* is a maximal run of rows with `R` not `0`; every reset block is one or more `L` rows followed
  by exactly two `1` rows (isa §3.13.2: R = s+3). A block that reaches the end of the file may stop early (`L` rows,
  then at most two `1` rows). So `1` never follows `0` directly and `L` never follows `1`.
- S4 `V = 0000` in every reset-block row and in the first two rows after each block (cycles R and R+1: both
  synchroniser stages are reset, isa L2270-2272; RD-74).
- S5 `OP = -` in every reset-block row (host_if is in reset; RD-64).

Terms: the row after a block is cycle R of that block; the *cycle counter* c of a row is the model's `CYCLE` of
the state before the row (0 in R); reports name both the row K and c (c is `rst` in a reset row).

### H.3 Converters

```
lockstep.exe convert modelrun SCRIPT OUT [--build KEY=VAL[,KEY=VAL...]] [--low N]
lockstep.exe convert ditto TRACE OUT [--build ...] [--low N] [--no-check-q]
```

- Every converter writes N `L` rows (`--low`, default 1), two `1` rows, then one row per cycle 0 .. n-1 of the
  input, and `source` lines naming the converter, the input path and its MD5 (OCaml `Digest`). The build is the W4-W5 build with
  the `--build` keys replaced.
- modelrun script (`tools/modelrun` format, `Modelrun.parse_file`): V(c) by modelrun's pad rule (V(c) = the level
  sampled at edge c-1; the open-drain loop of `od` pads closed over the outputs of a model run on the stimulus's
  build), except V(0) = V(1) = 0 (RD-74; modelrun takes the level at time 0); the OP of cycle c in row c. For a
  script without `od` lines and the default build the V sequence equals `Modelrun.run ~on_cycle`'s from cycle 2
  on (tested). A script with a host error converts (the model run continues; its outputs are invalid from the error).
- ditto trace (`tools/ditto/trace.ml`): V and OP of each trace line (M and Q are not copied). The trace's V(0) and
  V(1) must be 0 (ditto's driver writes them so); otherwise a conversion error. Unless `--no-check-q`, the
  converter steps a model of the stimulus's build through the converted rows and requires `Ditto.Q.form` of each
  cycle to equal the trace's Q (conversion error otherwise).
- OCaml tests: module `Lockstep.Conv.Builder` (h.ml-style helpers: `create ?period ?build ()`, `reset ?low`,
  `cycle ?v ?op`, `idle n`, `goto c` (idle until the counter is c), OP constructors `wprog wcfg ctrl push pop wevt
  wreg clear_latch` with the encodings of `model/test/h.ml`, `to_stim` (applies S1-S5)). A builder that calls
  `reset` again in the middle makes a mid-run chip reset.
- RTL inputs: the RTL boundary port is M (isa §1.5, tape §2.3). The harness derives M(c) = V(c) AND NOT (RBE2 << 5)
  with RBE2 read from the model state before the row (as `tools/ditto/drive.ml`); the model gets V.

### H.4 Per-row procedure and how reset rows are compared

For row K with inputs (R, V, OP):

1. M = V AND NOT (model RBE2 << 5) (H.3). The RTL side applies R, M and OP; it is read before the edge
   (pre items), clocked once, and read after the edge (post items).
2. The model is stepped once: `Model.step s ~rst:(R <> 0) ~v:V ?op ()`; its outputs are the pre items of the row,
   `Model.export s` afterwards the post items.
3. If the model's outputs are valid, every item of H.5 is compared.

Reset rows. The model has one input, rst_sync, and is stepped with `~rst:true` in every `L` and `1` row. RD-75
aligns the model's one reset step with the RTL's cycle R-1; stepping it in every row of the block gives the same
state at R, because a reset step sets every exported item to its reset value whatever the state before it. The
harness checks this on every reset row (the export after the step must equal the export of a fresh model of the
same build after one reset step, DOUT included as X); a difference is `RESULT ERROR`. Reset rows are compared
like any other row: pre items against the reset step's outputs (pads 0, PCs 0, ports MEN = WEN = REN = 0, monitors
of halted cores), post items against the reset state.

Cyclesim and the asynchronous reset. Hardcaml v0.17.1 Cyclesim applies an asynchronous reset only through
`Cyclesim.reset`, never per cycle (RD-64, RD-75, hw/README.md §3.2). In silicon the first row of a reset block
(the cycle in which `rst_n` falls) already shows the reset outputs, because every R+C flip-flop is cleared
asynchronously; in Cyclesim the outputs of that row would be computed from the state before the reset. The
Cyclesim side therefore calls `Cyclesim.reset` before applying the inputs of the first row of every reset block
(row 0 included; `rst_n` falls at the start of that row), and holds `rst_sync_n = 0` in every row of the block
(the synchronous clear keeps the state reset in the remaining rows). Consequence written down: the lockstep
cannot tell whether a register's asynchronous reset is wired; a register that has only the synchronous clear is
caught only if its stale value is visible in the block's first row. The netlist reset-tree check (W4-K) and the
Cyclesim reset-release test (W4-A, W4-G) cover that.

### H.5 Comparison rules (W4 plan 定5 ① - ⑬ and 定3)

Items (names as in `MAPPING.md`): pre `pad.uo_out` (7 bits), `pad.uio_out`, `pad.uio_oe`, `pc.<n>`,
`port.<n>.MEN|WEN|REN|ADDR|DIN`, `mon.<n>.refetch|issue|stall|retire|trap|hold|halted` (n = 0, 1, 2); post: every
name of `Model.export`.

1. ① Every item is compared in every row whose model outputs are valid, reset rows included.
2. ② `core<n>.DOUT` is compared only when the model gives `V d` (each counts as a DOUT compare). The model gives X
   only in the *DOUT window* of core n. The window is a set of exports (the state after a row): it opens at every
   reset row (the export after a reset row is in it) and closes **with** the first row after the block in which the
   model's `mons.(n).refetch` is true: the export after that refetch row is outside the window. Reason: isa
   L244-246, "In every cycle except those from a chip reset up to and including the core's first refetch cycle
   after it, DOUT is determined ... and compared", and u08 §0 rule 1, the export after row c is state(c+1): DOUT
   during the refetch cycle is the export after the row before it (inside the window), the export after the refetch
   row is DOUT of the next cycle (determined; the model gives `V` there, it holds the fetched word). X in DOUT
   outside the window is `RESULT ERROR` (harness error). Fixed 2026-11-19 (W4-C fix; calibration cases X5, X7): the
   harness used to close the window only after the refetch row's own X check, so one X per core per chip reset
   passed; values in that export were already compared.
3. ③ `Model.compare_field` is not used. X or NM in any item other than DOUT is `RESULT ERROR`.
4. ④ Host error: after a host error the run is MODEL-ONLY until the next chip reset, and comparison resumes after
   it. In rows: from the first row whose model outputs are invalid (`valid = false`, isa L247-257) up to the row
   before the next reset block nothing is compared (the rows are counted as MODEL-ONLY); with that chip reset the
   comparison resumes: the reset block's rows are compared again (rule ①) and so is every row after it (isa
   L257-258, "the comparison-restart test, which compares only the segment before the write and the segment after
   the following chip reset"). The plan's 定5④ 「整次运行记 MODEL-ONLY from cycle c」 is read as the label of that
   segment, and of the run when nothing mismatches (main-session ruling 3, 2026-11-19, gap G6): the run's verdict
   is then at best `MODEL-ONLY from cycle c`, never 0 mismatches; a mismatch in a compared segment (before the host
   error or after the next chip reset) outranks it (verdict precedence below).
   The row whose step stops the model (the erroneous OP) still has valid outputs but its export is all X (u08 §0
   item 6): its pre items are compared, its post items and the rule checks on the export are not (added 2026-11-19
   after run green2 hit `X in EVT` in that row of hosterr.txt).
5. ⑤ ACC: a mapping row `acc_as_r` (RTL holds the remaining phase R, isa §7.3.3) compares the RTL value with
   max(NCO_PER, 0x100) - ACC, NCO_PER = (`CFG.0x03` AND 0xFF) << 16 OR `CFG.0x02` of the same exported state; a row
   `signed` (RTL holds ACC as two's complement) compares the sign-extended RTL value with ACC.
6. ⑥ FIFO: `core<n>.TXF.COUNT` / `RXF.COUNT` against the RTL count; entry `TXF.k` (k < COUNT) against RTL storage word
   (rd + k) mod FIFO_DEPTH, rd = the RTL read pointer (mapping row `fifo`). Storage words outside the count hold
   no FIFO state and are not compared. The storage is either a memory (word s = memory word s; the modulus is the
   memory's size when the side reports one) or, in the register-array form of `MAPPING.md` §3 (W4-C scope step,
   ruling 15), the R+C registers `MEM_0` .. `MEM_<FIFO_DEPTH-1>`: entry k is register `MEM_<(rd + k) mod FIFO_DEPTH>`,
   FIFO_DEPTH of the RTL side's build: the stimulus's (H.2), changed only by an `rtl-build` fault (H.6, `--rtl model`
   only), as a memory's modulus is the size the side reports (amendment in the introduction). The default table uses
   the register-array form (W4-D D2, hw/README 15.9.2).
7. ⑦ Two's-complement fields are compared as logical (signed) values: `core<n>.ACC` (the model's value is a signed
   integer) and `LATCH.ERR` (the model exports the 9-bit pattern, read as signed 9-bit); the RTL side by its
   mapping row (`signed` sign-extends from the register's width).
8. ⑧ `SCRUB.ADDR` is compared by value in every row (9 bits; 256 after the scrub, RD-71).
9. ⑨ The export list is fixed (model delivery 7): in every row the model's export names, FIFO entries left out,
   must be exactly the fixed list of `MAPPING.md` (40 chip names, 102 per core), each once, and the FIFO entries
   exactly `TXF.0 .. TXF.<COUNT-1>` and `RXF.0 ..`; any missing or extra name is `RESULT ERROR`. Nothing is
   skipped: state that the build or the W4-W5 RTL does not have is mapped `const0` (the model's value must be 0)
   and only names on the closed list of `MAPPING.md` may be `const0`.
10. ⑩ The model's `stalling` bit is not exported; `mon.<n>.issue` and `mon.<n>.stall` are compared every row.
11. ⑪ `port.<n>.ADDR` is compared whenever the model gives `paddr = Some a`, stall cycles included (isa L1684);
    `paddr = None` is "don't care" (isa §3.3.3 table). `port.<n>.DIN` is compared when the model's WEN is 1 (isa §3.3.3:
    DIN is don't care in every row with WEN = 0).
12. ⑫ Each run prints the counts (H.7). A run with 0 compared rows is `RESULT INVALID`.
13. ⑬ Nothing else is masked. Not compared, and not items: the model's diagnostics (`warn`, `events`, `accepts`,
    `mons.tick`, `mons.tick_d`), the program SRAM array (observable through the ports and DOUT).
14. 定3, as W6-C4 left it (2026-12-01; plan W6 W定2, rulings W6-15 and W6-27 (3); docs/plans/w6-c4/README.md section 2):
    in any row, the exported state is `RESULT INVALID` if a `core1.SHD.*`, `core2.SHD.*`, `core1.LEARN.*` or
    `core2.LEARN.*` export is not 0 (no shadow unit there, isa §8.2.3). core0's `SHD.*` and `LEARN.*` (the W6-B1 and
    W6-B2 registers) and core0 in SHADOW with any CHECK and LEARN are compared like every other row. (W6-C1 to W6-C4:
    a non-zero `core0.LEARN.*`, and `core0.MODE = 1` with `core0.CFG.0x18` LEARN = 1 and CHECK not 0, were INVALID too;
    W4 plan 定3, 2026-11-19 to W6-C1: also SHADOW with CHECK not 0 and any non-zero SHD.*.)

Verdict precedence (one RESULT line per run): ERROR > INVALID > MISMATCH > MODEL-ONLY > 0 mismatches. A harness
error or an INVALID condition stops the run at that row; mismatches do not (the run continues and counts
mismatching rows) unless `--stop-at-first`.

### H.6 RTL sides, the structural self-check, the fault hook

`lockstep.exe run STIM --rtl model|cyclesim|cyclesim-g1|verilator [--mapping FILE] [--fault SPEC]... [--seed S] [--standin VARIANT] [--core-variant V]
[--stop-at-first] [--context N] [--scope D]` (`--scope`: H.10)

- `--rtl model`: the model-as-RTL adapter. A second model instance (build: the stimulus's, unless a `rtl-build`
  fault) receives M and OP and is presented under the RTL names of the mapping: each mapping row's inverse
  (e.g. an `acc_as_r` row's register holds max(NCO_PER, 0x100) - ACC; a `fifo` row's storage holds the entries from
  a read pointer that rotates with the row, the other words seeded garbage; a `cpl` row's register holds value
  XOR init; don't-care port fields and DOUT in its window hold seeded garbage). Its register list is exactly the
  RTL names the mapping uses, a register-array FIFO storage as its FIFO_DEPTH registers `MEM_<s>` (not the name
  `MEM_<k>`), plus the `internal` rows it can present: the program SRAM arrays `prog_sram_<n>_standin_mem`
  (memories) and `core<n>_stalling` (a register holding the adapter model's stalling bit; W4-C scope step).
  A stimulus's `dout_preset` line (H.2) does not change this side: its DOUT before a core's first refetch stays
  seeded garbage, which is never compared (the model's DOUT is X there).
- `--rtl cyclesim`: Cyclesim (`Config.trace_all`) of the product chip boundary as `hw/rtl` builds it now: since
  2026-11-21 (W4 chip V2 round 1, `docs/plans/w4-chip-v2/`, main-session ruling 12) the boundary of hw/README.md 16.3,
  `Protoemu_rtl.Boundary.circuit ~storage:(Standin VARIANT) ()` (W4-G G2, hw/README.md 16.9.5: inputs `clock`,
  `rst_sync_n`, `ext`, `op_valid`, `op_type`, `op_addr`, `op_data`; until then `Stubs.Boundary`, W4-A skeleton, D1/D2
  cores, G1). `--rtl cyclesim-g1`: the same side (side name `cyclesim`, the same refusals and coverage rules) on the
  deprecated G1 compatibility wrapper `Stubs.Boundary` (hw/README.md 16.9.5: every OP input an unfoldable 0, inputs
  `trace`, `frame`, no OP port), kept only for the harness's own cases that need a side without OP ports. Inputs bound by the mapping's `input` rows; nodes
  read by exact Cyclesim name or by a unique `$<name>` suffix (and a port's bit `P[i]`, H.11 "Bit select"); registers = internal signals Cyclesim can read as
  registers, memories likewise. Power-up: every stand-in memory and dout register filled with values from
  `--seed` (default 1); under a stimulus with a `dout_preset D` line (H.2; W4 checker fixes 2, ruling 38) every
  stand-in dout register (`prog_sram_<n>_standin_dout`, the node of `core<n>.DOUT`) holds D instead, while the
  memories are filled from the seed exactly as without the line (`Cs_side.of_circuit ?dout_preset`, `boundary`,
  `boundary_g1`); a chip reset later in the run does not set D again; `--standin good|comb_read|ren_no_hold|no_write_through` selects the `hw/rtl` stand-in
  variant (planted defects are hw/rtl's). With the skeleton (now `--rtl cyclesim-g1`) the run is expected red
  (self-check FAIL: no OP port); that is the state of the RTL, not a harness failure. A register-array FIFO storage `MEM_<k>`
  (`MAPPING.md` §3) is read register by register: storage word s is the register `MEM_<s>` after the edge, and
  its size is the number of registers `MEM_0`, `MEM_1`, ... that resolve.
- `--core-variant V` (since 2026-11-22, W4-REG1, `docs/plans/w4-reg1/`; main-session rulings 36 and 41; hw/README.md
  19.1; written before the code), for `run` and `selfcheck`: a planted core defect built into the `--rtl cyclesim`
  chip. V is `good` (the default: the product boundary, the circuit of `--rtl cyclesim` without the option),
  `core=<name>` with `<name>` one of the planted `Core.Variant` values of hw/README.md 15.8 and 15.9.6 under the
  names of test/rtl's runner (`wrap_ignored`, `step_no_halt`, `reset_keeps_evt`, `trap_gates_ren`,
  `stalling_on_trap`, `alu_sub_swapped`, `djnz_x_ne_0`, `jk_swapped`, `ext_off_by_one`, `setx_no_oe`,
  `evt_clear_wins`, `fw_beats_host`, `mov_osr_keeps_cnt`, `pull_ignores_txne`), or `wiring=<name>` with `<name>`
  one of `Core_units.Wiring.planted` (`dout_swapped`, `latched_swapped`, `env_swapped`, `host_evt_swapped`): the
  syntax of the core bench's variants (`test/lockstep/core/core_bench.ml` `variant_of_string`). The side is then
  `Protoemu_rtl.Boundary.circuit ~storage:(Standin VARIANT) ~core_variants:R ()` with R = `Core_units.Variants.good`
  with that one field replaced (all three cores carry it, hw/README.md 19.1); `Cs_side.boundary_circuit
  ?core_variants`, `Cs_side.boundary ?core_variants`, `Cs_side.core_variants_of_string`. With V = `good`, or without
  the option, every output is byte-identical to a run without it; with another V the LOCKSTEP line reads
  `rtl=cyclesim(standin S, core-variant V)`. Refused before the run, each `RESULT ERROR: <message>` (with the
  `scope=D` prefix under `--scope D`), exit 2, nothing else run: an unknown V
  (`unknown --core-variant V (good, core=<n1|n2|...>, wiring=<w1|w2|...>)`); V other than `good` with `--rtl model` or
  `--rtl cyclesim-g1` (`--core-variant is for --rtl cyclesim only`); V other than `good` together with `--coverage`
  (`--coverage with --core-variant: a run with a planted RTL defect is not a V2 run (README H.6)`; checked before
  the checks of H.8.6, no file written). A planted defect keeps every RTL name of the product, so the self-check of
  the default table still passes (if a defect makes Hardcaml drop a register, the self-check names it). Tests:
  `docs/plans/w4-reg1/corevar-tests.sh` (J/K stimulus `test/lockstep/jk/jkset.ml` with VIS != 0, red on the harness
  before the option and on a stated bad implementation that drops the variant).
- How a side presents FIFO storage (`Lockstep.Rtl.t`): the comparator reads storage word s of a `fifo` row through
  `read_mem MEM s` for both forms (MEM as written in the row, `..._<k>` included); a side answers it with the memory
  word, or with the register `MEM_<s>` for the register-array form. Read faults (`flip`, `add`, `set`) on NODE
  `MEM_<s>` act on these reads of word s; `fifo-tail` acts on either form.
- `--mapping FILE`: the mapping table in the text form of `lockstep.exe mapping` (`MAPPING.md` §3); default the
  built-in table.

Structural self-check (`lockstep.exe selfcheck --rtl ... [--mapping FILE] [--fault ...] [--build ...] [--scope D]`,
and the first step of every run; lines `SELFCHECK problem <kind> <name>: <detail>` then `SELFCHECK PASS ...` or
`SELFCHECK FAIL <n> problems`): (a) every item has exactly one mapping row and no row names an unknown item; (b) every
RTL node a row names resolves on the RTL side (a register-array FIFO row names its FIFO_DEPTH registers `MEM_0` ..
`MEM_<FIFO_DEPTH-1>`, FIFO_DEPTH of the RTL side's build as in H.5 ⑥, and its read pointer); every `input` binding resolves; (c) `const0`
only for names on the closed list for the build; (d) every RTL register and memory is named by some mapping row (a
register-array row names its FIFO_DEPTH registers) or listed `internal` with a reason; every `internal` entry exists.
A self-check failure makes the run's verdict `RESULT ERROR` (the run is still executed and its first mismatch
reported, for information). In a scope run (H.10) (a) and (b) are restricted as stated there.

Fault hook (`--fault SPEC`, repeatable; also `Lockstep.Fault` in OCaml). ROWS is `@K` (one row), `@K-L`, `@K-`
(K to the end); default every row. NODE is an RTL name as in the mapping.

| SPEC | effect |
|---|---|
| `flip:NODE:BIT[ROWS]` | every read of NODE (pre or post) in ROWS returns the value with bit BIT inverted |
| `add:NODE:DELTA[ROWS]` | reads of NODE return value + DELTA (DELTA may be negative) |
| `set:NODE:VALUE[ROWS]` | reads of NODE return VALUE |
| `fifo-tail:CORE:TXF\|RXF` | the RTL FIFO's storage is presented from the tail: entry k reads word (rd + COUNT - 1 - k) |
| `drop-op@K` | the RTL side does not receive the OP of row K (the model does) |
| `v-flip:BIT@K` | the RTL side receives M with bit BIT inverted in row K |
| `map-swap:ITEM:ITEM` | the two items' mapping rows exchange their RTL sources |
| `map-drop:ITEM` | the item loses its mapping row (self-check FAIL; the item compares against "no source") |
| `extra-reg:NAME` | the RTL side has one more register NAME (value 0) that no mapping row names (self-check FAIL) |
| `rtl-build:KEY=VAL` | `--rtl model` only: the RTL-side model is built with KEY changed (e.g. `fifo_depth=6`); refused on the Cyclesim side ("Refused faults", below) |
| `model-invalid[ROWS]` | the harness treats the model's outputs in ROWS as invalid (as after a host error): calibrates rules ④ and ⑫ |
| `model-x:ITEM[ROWS]` | the comparator sees X as the model's export value of ITEM after the rows in ROWS (rules ② ③) |
| `model-set:ITEM:VALUE[ROWS]` | the comparator sees VALUE as the model's export value of ITEM (e.g. a non-zero `core2.SHD.*`: rule 14, 定3) |
| `model-drop:ITEM[ROWS]` | ITEM is missing from the model's export as the comparator sees it (rule ⑨) |
| `model-add:NAME:VALUE[ROWS]` | NAME is appended to the model's export with the value VALUE (an unknown name, or a FIFO entry beyond COUNT: rule ⑨) |
| `model-rename:ITEM:NAME[ROWS]` | ITEM appears as NAME, in place, with its value (one name missing and one extra, or a duplicate if NAME exists: rule ⑨); NAME = ITEM is refused |
| `model-dup:ITEM[:VALUE][ROWS]` | ITEM appears twice, the copy right after it, with VALUE or with ITEM's own value (rule ⑨; the comparator compares the first) |

The three faults `model-add`, `model-rename`, `model-dup` were added by the W4-C fix (2026-11-19), so that rule ⑨ has
run-level evidence for an added, a renamed and a duplicated export name (calibration cases N6, N7, N9 had only the
component check of `Names.check_export`). Like the other `model-*` faults they act in compared rows only: in a
MODEL-ONLY row nothing is checked (rule ④). A `model-x`, `model-set`, `model-drop`, `model-rename` or `model-dup`
whose ITEM is in no row's export of its range is a harness error since the W4-C scope step ("never fired", below);
until then it changed nothing and passed silently.

The `model-*` faults act on the model side, as the comparator sees it (the model itself is not changed); all
others act on the RTL side or on the mapping. Faults are listed in the LOCKSTEP line of the run. A fault whose (first)
row lies beyond the stimulus would never fire: `RESULT ERROR` (added 2026-11-19 after a test case named row 300 of a
290-row stimulus).

Never fired (main-session ruling 13, 2026-11-19 22:4xZ; W4-C scope step). The faults `model-x:ITEM`,
`model-set:ITEM:VALUE`, `model-drop:ITEM`, `model-rename:ITEM:NAME` and `model-dup:ITEM[:VALUE]` name an export ITEM
(an export name or a FIFO entry name such as `core1.TXF.6`). Let lo be the first row of the fault's range and
H = min(hi, N - 1) its last row inside the stimulus (N rows; hi = the range's end, N - 1 for `@K-` and for the default
"every row"). The fault *fires* in a row of lo .. H if ITEM occurs in the export the fault receives in that row (the
model's export after the faults listed before it, in `--fault` order), whether or not the fault changes a value
there (for example `model-set` to the model's own value) and whether the row is compared or MODEL-ONLY. If the
fault fires in no row of lo .. H, the run ends at row H with

```
RESULT ERROR: row H: fault SPEC never fired: ITEM is not in the export list (rule 9) the fault sees in any of its rows lo-H
```

(exit 2; SPEC as printed in the LOCKSTEP line, H and lo decimal; if several faults never fire with the same H, the
first in `--fault` order is named and ` (+k more)` is appended). The check is made when the run reaches row H, after
that row's checks of H.4/H.5: an ERROR or INVALID found earlier in the run or in row H itself ends the run with its
own message, and a run that stops before row H (ERROR, INVALID, `--stop-at-first`) never makes it. Row H is then the
stop row of H.7 (not a compared row; its differences, if any, print as a `STOP-ROW` block). Not subject to the check:
`model-add` (NAME is appended in every row of its range: it always acts), `model-invalid` (no item), every RTL-side
and mapping fault. A fault whose first row lies beyond the stimulus keeps the message above (`... would never fire`,
checked before the first row). The rule applies to every run, with or without `--scope` (H.10).

Refused faults (main-session rulings 18 and 19, 2026-11-21; W4 checker fixes). A run (`lockstep.exe run`,
`Run.run`) and `lockstep.exe selfcheck` check the fault list against the RTL side before anything else (before the
self-check), fault by fault in `--fault` order, and refuse the list at the first fault that is one of:

1. `rtl-build:KEY=VAL` on the Cyclesim side (`--rtl cyclesim`; in OCaml a side whose `Rtl.side` is `cyclesim`).
   The Cyclesim side is the product circuit and is not rebuilt, so the fault would change nothing but the harness's
   idea of the RTL side's build (for example FIFO_DEPTH of the register-array rows, H.5 ⑥, H.6 (b) (d)) (ruling 18;
   finding CS-SC-RB6). Message: `fault rtl-build:KEY=VAL: rtl-build is for --rtl model only (README H.6); the cyclesim
   side is not rebuilt`. Other sides, such as the model-as-RTL adapter and sides that a caller built from a model with
   `Fault.rtl_build` applied, are not refused.
2. A read fault `flip:NODE:BIT`, `add:NODE:DELTA` or `set:NODE:VALUE` whose NODE is not a node of the RTL side
   (ruling 19; observation FAS-T6-MEM6): such a fault can never act, and a test that meant it would pass silently.
   NODE is a node of the side when (i) the side resolves it (`Rtl.resolves`: on the model side every name the adapter
   presents, the register-array pattern `MEM_<k>` of a fifo row and the input ports included; on Cyclesim an exact
   Cyclesim name, a unique `$<name>` suffix, or a port) and NODE is not the NAME of an `extra-reg` fault of the same
   list (that register reads 0 whatever the read faults say), or (ii) NODE is written exactly as the register-array
   storage `MEM_<k>` of a `fifo` row of the mapping the comparator uses (a read fault on it acts on every storage word
   read through that row, as on the model side). Example: `flip:core1_txf_mem_6:0` against an RTL side built with
   `rtl-build:fifo_depth=6` (registers `core1_txf_mem_0` .. `core1_txf_mem_5`). Message: `fault SPEC: NODE is not a
   node of the <side> side; it would never act (README H.6)` (SPEC as printed in the LOCKSTEP line, `<side>` the
   side's name: `model`, `cyclesim`, ...).

A refused run is not run: after its LOCKSTEP line(s) it prints no SELFCHECK line, the COUNTS line with every count 0
(in a scope run also `scope=D left_out_items=168 left_out_compares=0`) and `RESULT ERROR: <message>` (`RESULT scope=D
ERROR: <message>` in a scope run), exit 2; no coverage hook is called. `lockstep.exe selfcheck` with a refused list
prints only `RESULT ERROR: <message>` (with the scope prefix under `--scope D`), exit 2. Not refused here: `fifo-tail`,
`drop-op`, `v-flip`, `extra-reg`, `map-swap`, `map-drop` (a fifo-tail or mapping fault on a row whose nodes do not
resolve already fails the self-check), the `model-*` faults (never fired, above), and a fault beyond the stimulus,
which keeps its own message (checked after the self-check, before the first row). In OCaml `Run.refusal ~rtl ~mapping
faults` gives the message of the first refused fault or None; `Run.selfcheck_scope` does not check it (its callers
do, as `Run.run` and `lockstep.exe selfcheck` do).

### H.7 Output and exit status

```
LOCKSTEP run=<id> stim=<path> md5=<hex> rtl=<side> seed=<S> build=<...> rows=<N> faults=<specs|none>[ dout_preset=<DDDD>]
SELFCHECK ...                                        (H.6)
FIRST-MISMATCH row=<K> cycle=<c> ...                 block (u08 §4.4): every differing item of that row as
  MISMATCH row=<K> cycle=<c> item=<name> model=<v> rtl=<v> rtl-source=<row of the mapping>
  pads and PCs of both sides, per core the instruction in DOUT (Decode.class_name), monitors, the last
  N rows (--context, default 16) of R, V, M, OP, and the model warnings of those rows
STOP-ROW row=<K> cycle=<c> verdict=ERROR|INVALID items=<n>: ...   block of the row that ends the run (see below):
  DIFF row=<K> cycle=<c> item=<name> model=<v> rtl=<v> rtl-source=<row of the mapping>
  then pads, cores and context lines as in the FIRST-MISMATCH block
COUNTS compared_cycles=<n> model_only_cycles=<m> items_total=<t> items_per_cycle_min=<a> items_per_cycle_max=<b> dout_compares=<d> mismatch_cycles=<x>
RESULT ...                                           exactly one, the last line
```

The row that ends a run with `RESULT ERROR` or `RESULT INVALID` (a rule check of H.4/H.5 failed in that row: an X or
NM, the export list, the reset equivalence, 定3; or the never-fired check of H.6) is not a compared row (it is not
counted in `compared_cycles`).
Differences between the model and the RTL side in that row are printed, for information, as a `STOP-ROW` block with
`DIFF` lines (for example the `const0` core1/core2 SHD and LEARN items of a 定3 row), never as a `FIRST-MISMATCH` block, and are not
counted in `mismatch_cycles`. A `FIRST-MISMATCH` block therefore always names a mismatch in a compared row: an
earlier real mismatch of an INVALID or ERROR run is still printed as `FIRST-MISMATCH`. (W4-C fix 2026-11-19,
calibration section 8: an INVALID run used to print the stop row's differences as a `FIRST-MISMATCH` block, which
read like an RTL mismatch, and counted it.) A self-check failure (H.6) is different: the run is executed to the
end and its first mismatch is reported as a `FIRST-MISMATCH` block, for information.

| RESULT line | exit |
|---|---|
| `RESULT 0 mismatches (N cycles, F fields per cycle, D DOUT compares)` (F = min..max when it varies) | 0 |
| `RESULT MISMATCH (first at row K, cycle c; X mismatching cycles of N compared)` | 1 |
| `RESULT ERROR: <why>` (harness error, self-check failure, bad stimulus or arguments) | 2 |
| `RESULT INVALID: <why>` (定3 rule, 0 compared rows) | 3 |
| `RESULT MODEL-ONLY from cycle c (row K): <message>; N cycles compared, M model-only` | 4 |

The harness errors that a fault spec causes, spelled exactly (H.6): `RESULT ERROR: fault SPEC: row K is beyond the
stimulus (N rows); it would never fire` (before the first row) and `RESULT ERROR: row H: fault SPEC never fired:
ITEM is not in the export list (rule 9) the fault sees in any of its rows lo-H` (at row H; W4-C scope step, ruling
13); and the refusals before the self-check (H.6 "Refused faults"; W4 checker fixes, rulings 18 and 19): `RESULT
ERROR: fault rtl-build:KEY=VAL: rtl-build is for --rtl model only (README H.6); the cyclesim side is not rebuilt` and
`RESULT ERROR: fault SPEC: NODE is not a node of the <side> side; it would never act (README H.6)`, each after the
LOCKSTEP line(s) and a COUNTS line with every count 0, with no SELFCHECK line (`lockstep.exe selfcheck`: the RESULT
line only). A scope run (H.10) prints every RESULT line with `scope=D ` after `RESULT ` and has its own pass line and exit
status; the table above is the full run's.

`MODEL-ONLY`: after a host error the run is MODEL-ONLY until the next chip reset, and comparison resumes after it
(H.5 ④). c and K are the counter and row of the run's first model-only row: the first row whose model outputs are
invalid, or are treated as invalid under a `model-invalid` fault. The row of the erroneous write before it (H.5 ④:
outputs valid, pre items compared, export X) is a compared row, so it is never K; when the first model-only segment
begins after such a row H (cycle h) of the same reset block, the message ends with
` (host error in row H, cycle h: pre items compared, export X)`. Example: `hosterr.txt` converted with one L row
writes the erroneous OP in row 265 (cycle 262), so the line reads `RESULT MODEL-ONLY from cycle 263 (row 266): core0:
host error: ... (host error in row 265, cycle 262: pre items compared, export X); 266 cycles compared, 37 model-only`.
(W4 checker fixes 2, ruling 37: until then K was the host-error row, 265, which is a compared row.) M counts the
model-only rows of every such segment, N the compared rows before and after them. A host error in the last row
before a chip reset has no model-only row; it does not make the run MODEL-ONLY and is not named. The line is the
label of a run that has a model-only segment and no mismatch and no ERROR or INVALID (precedence in H.5).

`dout_preset=<DDDD>` (four upper-case hex digits) is in the LOCKSTEP line only when the stimulus has a `dout_preset`
line (H.2), after `faults=` and before the scope words of H.10.

`selfcheck` exits 0 on PASS, 1 on FAIL, 2 on errors. `convert` exits 0 and prints `CONVERT OK <rows> rows -> <out>`,
or 2 with `CONVERT ERROR: <why>`. `names` prints the fixed export list, `mapping` the default mapping table, `scope D`
the item lists of the scope (H.10).

### H.8 Coverage hook (W4-N; no predicates here)

`Lockstep.Cover.hook = { name; on_row : row_info -> unit; on_end : verdict -> unit }`, registered with
`Lockstep.Run.run ~hooks`. `on_row` is called once per row, in order, after the comparison of the row, with:
row K, the counter c (None in reset rows), R, V, M, OP, the model export before the step (state c) and after it
(state c+1) as `(string * Model.field) list` (lazy), the model's outputs (pads, PCs, ports, monitors, `warn`,
`events`, `accepts`), whether the row was compared, and whether the model was valid. `on_end` gets the run's verdict
(a hit counts only in a passing run, bins.txt R1). The hook sees only the model and the inputs, never RTL internals
(bins.txt L237-241). Exceptions raised by a hook are `RESULT ERROR`.

The sections H.8.1-H.8.7 below were added by the W4-N coverage hook writer (2026-11-21, `docs/plans/w4-n-hook/`),
before the code. The paragraph above is unchanged.

#### H.8.1 Two more row fields

`row_info` has two more fields. Neither is an RTL internal: both are the harness's own facts about the row.

- `mismatched : bool`: the row was compared (`compared = true`) and at least one compared item differed; exactly the
  rows that H.7 counts in `mismatch_cycles`.
- `stopped : bool`: after this row's step the model is stopped by a host error (`Model.t.stopped <> None`; isa 6.2.3,
  H.5 ④). This holds in the row of the erroneous write (whose outputs are valid and whose export is X) and in every
  row after it up to the next chip reset.

#### H.8.2 Predicates (`Lockstep.Pred`)

Bin predicates are written by role 己 in `tools/coverage/pred/` (library `covpred`). Their contract is
`tools/coverage/pred/README.md`; the types are `Lockstep.Pred` (`tools/lockstep/src/pred.mli`). A predicate never
gets a `row_info`. It gets a `Pred.view`: row K, the counter c (None in a reset row), `rst` (R is not `0`), V, M, OP,
the export before and after the step, and the model's outputs. The view has no `compared`, `valid`, `mismatched` or
`stopped`: which hits count is decided by the writer's segments and the closure report (C.5), never by a predicate.
A predicate is `{ id; cases; make }`. `make ()` gives a fresh evaluator for one run. The evaluator is called once
per row, in row order, and returns the labels of the cases of bin `id` hit in that row. A label returned twice in
one row counts once.

Since the W4 checker fixes 2 (ruling 38, bin RUN-032) the view has one more field, `dout_preset : int option`: the
stimulus's `dout_preset` (H.2), the same in every row of a run, `None` when the stimulus has no such line. It is a fact
of the stimulus, not RTL state: under `--rtl cyclesim` it is the value every stand-in DOUT register held at power-up
(H.6), and a model-only run (H.8.4) carries its stimulus's value too.

#### H.8.3 The writer (`Lockstep.Covfile`)

`Covfile.hook ~preds ~header ~stim ~path ()` checks the predicate list (H.8.5) and the header words, then returns a
hook named `coverage`. Its `on_row` evaluates every predicate of `preds`, in list order, on the view of every row it
is called with, model-only rows and reset rows included (bins.txt L237-241: "in every cycle of every run"). Its
`on_end` writes the file `path` in the format `protoemu-coverage 1` (`tools/coverage/README.md` C.3). It writes
`path.tmp` first and then renames it to `path`, so `path` is never a partly written file. If the write fails,
`on_end` raises, and by the paragraph above the run's RESULT is ERROR. An exception raised by a predicate, or a
returned label that is not a case of the predicate's declared list (canonical form, C.3), makes `on_row` raise:
`RESULT ERROR: row K: hook coverage raised ...`. The message names the bin, the label and the row. Spelled exactly
(W4 checker fixes 2, ruling 37: the message of a raise used to name only the row): a predicate of bin ID that raises
the exception E gives `RESULT ERROR: row K: hook coverage raised Failure("ID: predicate raised E")`, E as
`Printexc.to_string` prints it (so the quotes of a `Failure` inside are escaped); a label L that is not a case gives
`RESULT ERROR: row K: hook coverage raised Failure("ID: label L is not a declared case (CASES)")`, CASES as in the
`declare` line. A model-only run (H.8.4) stops with the error `row K: ID: predicate raised E` or `row K: ID: label L is
not a declared case (CASES)`, and the batch check prints that text in its PROBLEM and plant ERROR lines. The run stops
with that ERROR, and `on_end` is then called with it, so the file records `verdict ERROR`.

Segments of a row (C.3 `SEG`). A *host-error window* opens at the first row r, outside a window, in which
`stopped` is true or the model's outputs are invalid (`valid = false`; also under a `model-invalid` fault). Then
FROM = r. The window closes at the first later reset row whose outputs are valid and whose `stopped` is false. Then
TO = that row. That row is where the comparison resumes: the reset block's rows are compared again, H.5 ④. If no
such row is run, TO = `end`. A row inside a window is `herr`. Outside every window, a row is `cmp` if
`compared = true` and `unc` otherwise. So the row of the erroneous write is `herr` (C.3: "FROM is the cycle of the
host-error write"), and so is a `model-invalid` row.

The file. Row numbers are the stimulus's rows K (C.3 "cycle numbering": the first stimulus row is 0). Lines, in
this order:

| line | value |
|---|---|
| `protoemu-coverage 1` | line 1 |
| `# ...` | comment lines (skipped by the closure tool): the writer, the RTL side, the harness verdict as `Cover.verdict_to_string` gives it, the rows run, the predicate count. Bytes outside 0x20-0x7E become `?` |
| `run`, `test`, `seed` | from `header` (H.8.6: CLI defaults) |
| `source` | `lockstep` |
| `build` | seven lines `FIFO_DEPTH`, `PKT_HW`, `LATCH_PRESENT`, `SHD_PRESENT`, `INIT_RTL`, `FOLLOW_RTL`, `REC_DEPTH_LOG2`, values decimal, from the stimulus's build (H.2). The last name is the stimulus key, because isa 1.10 has no name for PARAM2[3:0] |
| `model`, `design`, `stimulus` | from `header`. `stimulus` is written only if given |
| `cycles` | N, the stimulus's row count, also when the run stopped early. A run that stops early is never passing (H.5) |
| `compared` | the number of rows on which `on_row` was called with `compared = true` (= H.7 `compared_cycles`) |
| `mismatches` | the number of rows with `mismatched = true` (= H.7 `mismatch_cycles`) |
| `verdict` | from `on_end`: `Pass` → `PASS`. `Model_only` → `PASS`: zero mismatches in every compared segment, bins.txt R1. Its host-error rows are in the `herr` lines, and C.5 counts in them only the 11 error DIAG bins. `Mismatch` → `FAIL`. `Invalid _` → `INVALID`. `Error _` → `ERROR` |
| `herr FROM TO` | one per window, in row order |
| `declare ID CASES` | one per predicate of `preds`, in list order (META-001 included, H.8.5) |
| `hit ID LABEL SEG COUNT FIRST` | one per (bin, case, segment) with at least one hit. COUNT = the number of rows with that hit; FIRST = the first such row. Order: declare order, then the declared case order (a range ascending), then `cmp`, `unc`, `herr` |
| `end ND NH` | the numbers of declare and hit lines |

A run that never calls `on_end` writes no file: a refused run (H.6 "Refused faults"), a scope run (H.10 item 5), or
a run whose stimulus or options `lockstep.exe` rejects before `Run.run`. In OCaml, put the writer last in `hooks`.
`Run.run` stops calling `on_end` at the first hook that raises. If another hook's `on_end` raised after the writer
had written, the file would say what the writer was told, while the RESULT line says ERROR.

Added 2026-12-02 (W6-C3 round 2; tools/coverage/README.md C.3 `pred`, C.16 round 2; review section 3 4): `hook` and
`model_only` take `?pred_shas` (default none), a list of `("pred/<name>", <sha256>)`, and write one header line
`pred pred/<name>=<sha256>` per element, in list order, right after the `stimulus` line (before `cycles`).
`lockstep.exe` (through `cli_hook ~pred_shas`) and `tools/coverage/diagrun` pass `Lockstep_covsel.pred_shas`: every
`.ml` and `.mli` file directly in `tools/coverage/pred` of the tree they were built from, in name order, hashed at
build time by `tools/lockstep/bin/predsha.sh` (a rule in `tools/lockstep/bin/dune`); a tree without
`tools/coverage/pred` has none and refuses `--coverage` as before. An official closure report requires these lines to
name the predicate files under its `--root` (C.16 `pins`).

#### H.8.4 Model-only runs and the batch check

`Covfile.model_only ~preds ?path ?header stim` steps a fresh model of the stimulus's build through every row, as
`Run.run` steps its model: `~rst:(R <> 0)`, V, OP, and M as in H.3. It evaluates the predicates on the same views,
with the same window rule (outside a window every row is `cmp`). It returns the hits, and writes a C.3 file with
`source model-only` if `path` is given. Such a file has no `compared`, `mismatches` or `design` line. Its verdict
is `PASS` iff every row was stepped and every predicate returned. Otherwise it is `ERROR`, and the run stops at
that row. `Lockstep.Predcheck` (the batch check of `tools/coverage/pred/README.md`: expectations and planted wrong
predicates on model-only runs, plan 定19) is built on it. No `lockstep.exe` subcommand runs model-only files yet.
Added 2026-12-02 (W6-C3 round 2): `tools/coverage/diagrun/diagrun.exe STIMLIST OUTDIR --cov-model COMMIT` runs it with
every registered predicate on a list of stimuli and writes, per stimulus, the file and a raw output that an official
report binds (C.16 model-only rows); contract `docs/plans/w6-c3/README.md` section 3, CLI and tests
`tools/coverage/diagrun/run-diagrun-tests.sh`.

#### H.8.5 Predicate-list checks

`Covfile.hook`, `Covfile.model_only` and the CLI refuse a predicate list unless all of these hold:

- every `id` matches `[A-Z]+-[0-9]{3}` and occurs once;
- every case list is valid C.3: `Single` (`none`); `Labels l` with l non-empty, each label a word (0x21-0x7E)
  without `,`, no label twice; `Dec (lo, hi)` with 0 <= lo <= hi; `Hex (lo, hi, w)` with 1 <= w <= 8 and
  0 <= lo <= hi < 16^w;
- an `id` META-001 is in the list. C.3: every lockstep and model-only file declares META-001, and a file without it
  makes the closure report INVALID (`meta-declared`). Its predicate is role 己's (bins.txt L281-283).

Whether each id is in `model/bins.tsv`, and of a kind the model side evaluates, is checked by the batch check (pred
README) and by the closure report (`unknown-id`). The writer reads no file.

#### H.8.6 Command line

```
lockstep.exe run STIM --rtl model|cyclesim [H.6 options] --coverage FILE --cov-model COMMIT
             [--cov-run ID] [--cov-test NAME] [--cov-seed S] [--cov-design ID] [--cov-stimulus ID]
```

The predicates are every predicate of every batch of `Covpred.batches` (`tools/coverage/pred/covpred.ml`), in
order. `lockstep.exe` links `covpred` only when the tree holds `tools/coverage/pred`, through a dune `select` in
`tools/lockstep/bin/dune` (library `lockstep_covsel`, beside the executable: a second module inside `lockstep.exe`
would make `Lockstep` in `lockstep.ml` name `lockstep.ml` itself; runs R1, R1b of docs/plans/w4-n-hook). A tree without it (for example a runner that stages only `tools/lockstep`) builds as
before, and there `--coverage` is refused (below).

Defaults: `--cov-run` and `--cov-test`: the stimulus's file name without its extension. `--cov-seed`: `-`.
`--cov-design`: `model-adapter` under `--rtl model`; required under `--rtl cyclesim` and `--rtl cyclesim-g1`. `--cov-stimulus`:
`STIM@md5:<hex>`, with STIM as given and the hex of the LOCKSTEP line. `--cov-model` has no default: the runner
names the model commit it staged.

Refused before the run, in this order. Each prints `RESULT ERROR: <message>` (with the `scope=D` prefix under
`--scope D`, H.10), exits 2 and writes no file:

1. a `--cov-*` option without `--coverage`: `--cov-<key> needs --coverage`;
2. a `lockstep.exe` built without `tools/coverage/pred`:
   `--coverage: this lockstep.exe was built without tools/coverage/pred (README H.8.6)`;
3. `--coverage` together with `--fault`: `--coverage with --fault: a run with planted faults is not a V2 run (README H.8.6)`;
3b. (added 2026-12-02, W6-C3 round 2; review section 3 1) `--coverage` under `--rtl model`:
   `--coverage under --rtl model: the model adapter is not an RTL; not a V2 run (README H.8.6)`. The `model-adapter`
   default of `--cov-design` below is therefore never written by `lockstep.exe`. A coverage file of model hits without
   an RTL is a model-only run (H.8.4: `Covfile.model_only`, `diagrun.exe`, the batch check);
4. no `--cov-model`: `--coverage needs --cov-model COMMIT`;
5. no `--cov-design` under `--rtl cyclesim` (or `cyclesim-g1`): `--coverage under --rtl cyclesim needs --cov-design ID` (`cyclesim-g1` in place of `cyclesim` for that side);
6. a header value that is not a C.3 word, or a run id outside `[A-Za-z0-9._:+-]+`:
   `--coverage: <key> <value> is not a C.3 word` (`... is not a C.3 run id`);
7. FILE exists, or its directory does not exist: `--coverage FILE exists; a coverage file is never overwritten`,
   or `--coverage FILE: directory <d> does not exist`;
8. a predicate list that fails H.8.5: `--coverage: predicates: <first problem>` (` (+k more)` appended).

`--coverage` and the `--cov-*` options belong to `run` only. `selfcheck` with any of them prints
`RESULT ERROR: --coverage is for lockstep.exe run only` and exits 2. `convert` with any of them prints
`CONVERT ERROR: --coverage is for lockstep.exe run only` and exits 2. Under `--scope D`, once checks 1-8 pass, the
run gets the hook and ends as H.10 item 5 says: `RESULT scope=D ERROR: coverage hooks are not run in a scope run
(H.10)`, exit 2, no file. Otherwise the run prints and exits as without `--coverage`, and FILE exists when `on_end`
was called. A runner still reads the RESULT line: the file's `verdict` repeats the run's verdict, but it does not
replace it.

#### H.8.7 What this section does not do

It writes no real bin predicate; those are role 己's. It writes no SIM-OUT (cocotb) or rtl-sim file. It has no
model-only subcommand. It does not choose the V2 run set (定19: stimulus ids, cycles and seeds are stated by each
package's criterion). It does not change the closure report (`tools/coverage/`).

### H.9 Tests

`tools/lockstep/tests/harness/run-tests.sh` (inside the image, from a tree root holding `dune-project`, `model/src`,
`tools/modelrun`, `tools/ditto`, `hw`, `tools/lockstep`): builds, runs `test_lockstep.exe` (unit tests of the format,
converters, conversions and rules, one `OK`/`WRONG` line each), then the command-line cases (good baselines green
on `--rtl model`, each fault red with the expected RESULT kind and first item, the Cyclesim side on a probe circuit
and on the product skeleton, `--rtl cyclesim-g1` since 2026-11-21); one `OK`/`WRONG` line per case, last line `LOCKSTEP-TESTS SUMMARY ok=N wrong=M`, exit 0
iff M = 0. With `LOCKSTEP_SELFTEST=1` one case's expectation is inverted, so the script must exit 1 (the runner's own
red test).

W4-C fix (2026-11-19; written before the fix, red run `docs/plans/w4-c-fix/raw/red1-*`): unit tests `fix.*` and
command-line cases under "W4-C fix" in the same two programs:

- X5/X7 (H.5 ②): X in DOUT in the export after a core's first refetch row is `RESULT ERROR` (after the chip's first
  reset and after a mid-run reset); X in the export after the row before it is green (the refetch cycle's DOUT, in
  the window); the window reopens at a mid-run reset; one core's refetch does not close another core's window; the
  value in the export after the refetch row is compared, and a good run counts exactly (rows - refetch row) DOUT
  compares for a core that fetches once.
- rule ⑨ at run level: `model-rename` (N6), `model-add` (N7, and a FIFO entry beyond COUNT), `model-dup` (N9, with
  and without a value), a rename onto an existing name, each `RESULT ERROR: row K: export list (rule 9): ...` at the
  stated row; the new specs print back as written, malformed ones are refused; each new fault beyond the stimulus is
  `RESULT ERROR` ("would never fire").
- M ≠ V (H.3, H.4 step 1): a stimulus (`gen_stims` `mv`, and the unit test's own) in which core0 drives uio[0]
  push-pull while V has that bit set (36 rows with M ≠ V); the good model-as-RTL adapter is green, and an RTL side
  wrapper records the M it receives, which must equal V AND NOT (RBE2 << 5) computed by the test from the model's
  export `RBE2` of the state before each row; the same for the baselines `pin_setx` and `pin_readback`. Planted
  masking faults between the harness and the recorder: V unmasked is caught by the M check in exactly the masked
  rows (the verdict stays green: the model-as-RTL adapter cannot see it, its model ignores the bits under its mask,
  isa §3.11.1 VIS = mask ? rbv2 : V, which is why the M check exists); the mask taken from RBE1 is caught by the M
  check and is `RESULT MISMATCH` at the row it changes, naming `VIS_PREV`.
- the stop row (H.7): an INVALID run and an ERROR run print `STOP-ROW` and `DIFF`, no `FIRST-MISMATCH`, and count 0
  mismatching rows; an earlier real mismatch of an INVALID run is still the `FIRST-MISMATCH`.
- G6 (H.5 ④): an RTL fault inside the model-only segment is not seen (`RESULT MODEL-ONLY`, model-only rows = the
  rows up to the next reset block); an RTL fault after the next chip reset is `RESULT MISMATCH` at its row; an RTL
  fault in the first row of that reset block is a mismatch (the block is compared).

`docs/plans/w4-c-fix/mutants.sh` (run after `run-tests.sh` in the same container) applies 15 stated bad
implementations of the fixed harness to a copy (the unfixed window, no reopening at a reset, one refetch closing every
window, DOUT not compared after the refetch row, no mask, the mask from RBE1, no restart at a chip reset, model-only
rows compared, restart only after the reset block, `model-dup` ignored, `model-rename` keeping the old name, the new
faults left out of the beyond-the-stimulus check, a lax `model-add` parser, the stop row counted, the stop row printed
as FIRST-MISMATCH) and requires the named unit tests to be `WRONG` under each; last lines `FIX-MUTANTS SUMMARY
killed=K of N` and `FIX-MUTANTS RESULT PASS|FAIL` (exit 0 only on PASS; with `FIX_MUTANTS_SELFTEST=1` a
comment-only mutant must survive and make it FAIL).

W4-C scope step (2026-11-19; tests written from this contract before the code, red run
`docs/plans/w4-c-scope/raw/red1-*` on interface stubs): unit tests `scope.*`, `nf.*`, `fifo.*`, `stalling.*`,
`cyclesim.d2_fifo_registers` and the command-line cases under "W4-C scope step" (plus `selfcheck-rtl-build-fifo6`
and `selfcheck-build6-rtl-build8` under "self-check"): the closed lists and `lockstep.exe scope D`; scope runs of the
baselines exit 5 with the scope RESULT text and never the full-run text; faults on left-out items are not seen, faults
on compared items are; the model-side checks (X, NM, 定3, rule 9, never fired) still see the whole export; the scoped
self-check; hooks refused; the never-fired rule (every kind, range ends clipped to the stimulus, compared and
model-only rows, the export the fault receives after the faults before it, precedence of the row's own ERROR or
INVALID, the message and `(+k more)`); the register-array FIFO form (parser, default rows, adapter and Cyclesim
registers, entry j in register `MEM_<(rd + j) mod FIFO_DEPTH>`, read faults on `MEM_<s>`, FIFO_DEPTH of the RTL side's
build under `rtl-build`); the stall registers. `LOCKSTEP_UNIT_ONLY=name,...` runs only the named unit tests.

W4 chip V2 round 1 (2026-11-21, role 乙, `docs/plans/w4-chip-v2/`; written before the code, red run in
`docs/plans/w4-chip-v2/raw/`): unit tests `mapping.prog_port_rows` (the 15 default port rows read `prog<n>_men` ..
`prog<n>_din`, no `input const0` row), `cyclesim.g2_boundary_ports` (the `--rtl cyclesim` side has the OP inputs and no
`trace`/`frame`), `cyclesim.g1_wrapper_kept` (`Cs_side.boundary_g1`: `trace`, `frame`, no OP port, self-check
`input-unresolved OP`); after the first run (r1: the default table's self-check on the G2 chip has exactly the 102
`node-unresolved` problems of the W4-F items, MAPPING.md section 4 item 5) `mapping.const0_allowed_w4f` (item 5: the 34
names on every core, no other name, not used by the default), `cyclesim.g2_selfcheck_w4f` (exactly those 102 problems),
`cyclesim.g2_selfcheck_pass_w4f_const0` (none with those rows `const0`); command-line cases `selfcheck-cyclesim-g2`
(SELFCHECK FAIL 102 problems), `selfcheck-cyclesim-g2-only-w4f`, `selfcheck-cyclesim-g2-w4f` and `selfcheck-model-w4f`
(the W4-F rows `const0`: SELFCHECK PASS), `chk-cs-pattern-selfcheck-g2`, `chk-cs-no-fault-selfcheck-g2` (with that
mapping: SELFCHECK PASS, exit 0), `cyclesim-g1-cov-design`, `rtl-unknown-side`; the skeleton cases `selfcheck-cyclesim-skeleton`,
`cyclesim-skeleton-run`, `chk-cs-pattern-selfcheck`, `chk-cs-no-fault-selfcheck` run on `--rtl cyclesim-g1` with their
expectations unchanged (since W4-J, ruling 39: on `--rtl cyclesim --mapping map-noop.txt`, the default table with the
input OP row on names that are no port, case `map-noop`; unit test `cyclesim.no_op_mapping`; expectations unchanged); `f-port-addr` and `scope.compared_fault_seen.ren` flip `prog0_addr` / `prog2_ren` (the renamed
nodes of the same items).
`docs/plans/w4-c-scope/mutants.sh` (run after `run-tests.sh`) applies 41 stated bad implementations: 36 for H.10,
never fired, the FIFO form and the stall rows, 5 for the FIFO_DEPTH amendment (two of them through command-line cases
with the mutated `lockstep.exe`); output `MUTANT <id> KILLED|SURVIVED|NOT-APPLIED|BUILD-FAILED`, `SCOPE-MUTANTS SUMMARY
killed=K of N`, `SCOPE-MUTANTS RESULT PASS|FAIL` (exit 0 only on PASS); with `SCOPE_MUTANTS_SELFTEST=1` a comment-only
mutant must survive and make it FAIL.

W4 checker fixes (2026-11-21; tests written from H.6 "Refused faults" before the code, red run
`docs/plans/w4-checker-fixes/raw/r1-*` on the stub `Run.refusal` = None): unit tests `chk.*` and the command-line cases
under "W4 checker fixes": rtl-build refused on the Cyclesim side (run, scope run, selfcheck) and accepted on the model,
calibration stand-in and bench sides; read faults on nodes the side does not have refused (`MEM_6` under depth 6, a
name nothing has, a flip on an extra-reg name, a pattern no fifo row has), accepted on present nodes, ports, the
pattern of a fifo row (also on Cyclesim); the first refused fault in `--fault` order; the refusal before the
beyond-the-stimulus check and before the scope hooks refusal; the output of a refused run (no SELFCHECK line, COUNTS
0, exit 2, no hook called). `docs/plans/w4-checker-fixes/mutants.sh` applies stated bad implementations of the
refusals (and of the calibration judge and `test/lockstep/d/dv2.ml` fixes of the same step), output `CHK-MUTANTS
SUMMARY killed=K of N`, `CHK-MUTANTS RESULT PASS|FAIL`; with `CHK_MUTANTS_SELFTEST=1` a comment-only mutant must
survive and make it FAIL.

W4-N coverage hook writer (2026-11-21; tests written from H.8.1-H.8.6 and `tools/coverage/pred/README.md` before the
code, red run `docs/plans/w4-n-hook/raw/r1-*` on stated stubs). `tools/lockstep/tests/cov/run-cov-tests.sh` runs
inside the image, from the root of a tree that holds the H.9 paths plus `test/lockstep/d`, `tools/coverage` and
`model/bins.tsv`. It does not touch `run-tests.sh` or `test_lockstep.ml`. Its steps:

- 00: the runner's own red test. With `COV_TESTS_SELFTEST=1` one case's expectation is inverted, and the inner run
  must exit 1 with `COV-TESTS RESULT FAIL`.
- `test_cov.exe` (unit tests, one `OK`/`WRONG` line each, `COV-UNIT SUMMARY ok=N wrong=M`). It uses fake predicate
  sets: fake semantics on real bin ids, written only to scratch. The tests cover:
  - the case lists and labels, and the H.8.5 checks;
  - the file layout of H.8.3 on a `--rtl model` run, with every hit compared to an independent computation (a
    second model stepped by the test, and the stimulus rows);
  - the verdict mapping (PASS, MODEL-ONLY, MISMATCH by a read fault, INVALID by a 定3 fault, ERROR by a self-check
    fault and by a fault that never fired), with `compared` and `mismatches` equal to the run's counts;
  - `cycles` = N on a run that stops early, and the stop row's segment;
  - the host-error window: on `hosterr.txt` with a chip reset appended, FROM is the row the test's own model stops
    in and TO is the first row of the appended reset block; `end` without that reset; a `model-invalid` window;
  - an undeclared label and a raising predicate (RESULT ERROR, file with `verdict ERROR`); the same label twice in
    one row;
  - no file from a refused run or from a scope run; a failed write (RESULT ERROR, no file);
  - the CLI checks 1-8 of H.8.6 through `Covfile.cli_hook`, and the defaults;
  - `Covfile.model_only` (on a passing run its hits equal the lockstep file's `cmp` hits);
  - `Lockstep.Predcheck`: PASS on a good fake batch; FAIL for a wrong expectation, a surviving plant, a raising plant,
    a batch without a plant, a predicate without an expectation, an id not in bins.tsv or of kind SIM-OUT, FORMAL
    or EXCL, an id in two batches, no META-001, no batch at all.
- The known stimulus: `dv2.exe gen`, then D-dir set stimulus `d1-cls-alu`. Its md5 must equal its line in
  `test/lockstep/d/sets.txt`.
- A fake tree: a copy of the tree whose `tools/coverage/pred/covpred.ml` registers the fake batch of
  `tools/lockstep/tests/cov/fake/`. Its `lockstep.exe run d1-cls-alu.stim --rtl model --coverage F --cov-model ...`
  must be green, and `tools/coverage/closure_report.py` on F must be valid (`CLOSURE INCOMPLETE`, rc 1, no INVALID
  line). The BIN lines of the fake bins must show the first hit rows that `test_cov.exe expect` computes. A failing
  run's file (written by `test_cov.exe`, the CLI refuses faults) must be UNCOUNTED and must count no hit. A file with
  a planted META-001 hit must give `CLOSURE INVALID` with `meta-hit`. A model-only file and a host-error file must
  be valid. The scope run with `--coverage` must end with the H.10 item 5 ERROR and write no file. An existing FILE
  is refused. `predcheck.exe` must PASS (exit 0) on the fake batch, and FAIL (exit 1) on a second fake registry
  with a surviving plant.
- A tree without `tools/coverage/pred`: `lockstep.exe` builds. A run without `--coverage` is green. `--coverage`
  is refused with message 2 of H.8.6.
- The real tree: `--coverage` options refused by checks 1, 3, 4, 6 and 7 with their messages. While
  `Covpred.batches` registers no META-001, check 8 refuses; once it does, the file must be valid for the closure
  tool. `predcheck.exe`'s exit status must agree with its RESULT line. `tools/coverage/pred/dune` must name exactly
  the libraries `lockstep modelrun_model`, so no predicate can reach the RTL.
- Last lines: `COV-TESTS SUMMARY ok=N wrong=M` and `COV-TESTS RESULT PASS|FAIL`. Exit 0 iff PASS.

`docs/plans/w4-n-hook/mutants.sh` (run after `run-cov-tests.sh` in the same container) applies stated bad
implementations of the writer, of the two row fields and of the batch check to a copy. Among them: a declare line
dropped, the META-001 declare dropped, a MISMATCH run written as PASS, `mismatches` always 0, `compared` counting
every row, no host-error window, the window opened one row late, closed after the reset block, FIRST of the last
hit, COUNT per label occurrence, wrong `end` counts, an undeclared label dropped silently, an existing file
overwritten, a surviving plant counted as killed, a batch without a plant accepted. Each must make the named unit
tests or the closure step red. Output: `MUTANT <id> KILLED|SURVIVED|NOT-APPLIED|BUILD-FAILED`,
`COV-MUTANTS SUMMARY killed=K of N`, `COV-MUTANTS RESULT PASS|FAIL` (exit 0 only on PASS). With
`COV_MUTANTS_SELFTEST=1`, a comment-only mutant must survive and make it FAIL.

W4 checker fixes 2 (2026-11-21, `docs/plans/w4-checker-fixes-2/`; tests written from the changed H.2, H.6, H.7,
H.8.2, H.8.3 and `tools/coverage/pred/README.md` P.6 before the code; red run in `docs/plans/w4-checker-fixes-2/raw/`
on the code before the fix, with the new interface fields present but unused):

- `test_lockstep.exe`, unit tests `chk2.*`: on `hosterr.txt` the RESULT line is `RESULT MODEL-ONLY from cycle 263
  (row 266): ` with the host-error words of row 265, cycle 262 and `266 cycles compared, 37 model-only` (the rows
  also computed by the test's own model), the same under `--scope D`, and K unchanged when a chip reset and 20 rows
  follow; a host error in the last row before a chip reset is not named by a later `model-invalid` segment, and a
  `model-invalid` segment without a host error has no host-error words; the stimulus line `dout_preset` (parsed,
  written back, round trip, `None` without it, refused when not exactly 4 hex digits, twice or after `rows`; the
  Builder's `~dout_preset`; the converters write none); the Cyclesim side's stand-in DOUT registers hold the
  preset at power-up and after the first reset row, on both `boundary` and `boundary_g1`, and its memories are the
  same as without a preset; the LOCKSTEP line's ` dout_preset=C701` (and no such word without a preset).
- `run-tests.sh`, cases under "W4 checker fixes 2": `chk2-hosterr-first-row` and `chk2-scope-hosterr-first-row`
  (the RESULT prefixes above), `chk2-preset-model` (a `--rtl model` run of a stimulus with `dout_preset C701` is green
  and its LOCKSTEP line shows the preset), `chk2-preset-bad` (`dout_preset 701` refused), `chk2-cs-preset-dout` and
  its control `chk2-cs-no-preset-dout` (a `--rtl cyclesim` run with `--fault model-set:core0.DOUT:50945@0`: no
  `core0.DOUT` mismatch in row 0 with the preset, one without it; this is how the case sees that `lockstep.exe`
  passes the stimulus's preset to the Cyclesim side).
- `test_cov.exe`, unit tests `chk2.*`: a raising predicate's RESULT ERROR names its bin (lockstep hook,
  `Covfile.model_only`, the batch check's PROBLEM line), the label message unchanged; META-001 with an expectation
  that is not `Never` (also one that holds) is a PROBLEM; a META-001 hit in a stimulus of the batch that owns META-001
  (with a matching `First` expectation) and in a stimulus of another batch is a PROBLEM naming batch, stimulus and
  rows, and the result is FAIL; a plant identical to its predicate in a batch with an expectation that is already
  WRONG in the green run is SURVIVED (O1), while a plant that a green-OK expectation catches is still KILLED; the
  view's `dout_preset` in a lockstep run and in a model-only run (with and without a preset).
- `docs/plans/w4-checker-fixes-2/mutants.sh` (after the four mutant scripts above, in the same container) applies
  stated bad implementations of these fixes and requires the named unit tests to be `WRONG`; output `MUTANT <id>
  KILLED|SURVIVED|NOT-APPLIED|BUILD-FAILED`, `CHK2-MUTANTS SUMMARY killed=K of N`, `CHK2-MUTANTS RESULT PASS|FAIL`
  (exit 0 only on PASS; with `CHK2_MUTANTS_SELFTEST=1` a comment-only mutant must survive and make it FAIL).

Expectations corrected by this step, each in its own commit with the reason: the role 丁 cases of the W4-C scope step
that asserted the old K (`docs/plans/w4-c-scope-bad/cases.tsv` F-H1, F-H3 and their generator: row 272 → 273). The
calibration (`docs/plans/w4-c-bad/calibration`, cal2) and the W4-D forgeries accept K in the stated range 272..273
and need no change; no existing test of H.9 asserted the host-error row.

### H.10 Named scope `--scope D` (W4-C scope step, 2026-11-19)

Written before the code, from the main session's ruling 12 of 2026-11-19 22:4xZ (`docs/plans/2026-11-19-w4-progress.md`)
and the item lists of `docs/plans/w4-d-v2/README.md` section 2.3, so that role 丁 can write bad cases from this
section alone. Purpose: early V2 evidence for the W4-D blocks (the core and its D2 blocks) before the chip boundary
(W4-G) exists, for example on the core bench of w4-d-v2 README 2.3, under plan 定10 (「每块落地即进 V2」), without
masking anything in a full run (定5⑬).

**Use.** `lockstep.exe run STIM --rtl ... --scope D [other options of H.6]`, `lockstep.exe selfcheck --rtl ... --scope D
[...]`, and in OCaml `Lockstep.Run.run ~scope:Lockstep.Scope.d cfg stim` (`Lockstep.Scope`, `Run.selfcheck_scope`).
`D` is the only scope. `--scope` with any other value is a usage error, `RESULT ERROR: --scope must be D (got <v>)`
(exit 2; no run). `lockstep.exe scope D` prints one line per item in item order, `compared <item>` or `left-out
<item>`, then `SCOPE D compared=226 left_out=168` (exit 0). Without `--scope` nothing changes: every line, count,
RESULT text and exit status of a run is as in H.4-H.9.

**The compared list S_D** (closed; n = 0, 1, 2; 226 items = rows of `MAPPING.md` §3):

- pre (39): `pc.<n>`; `mon.<n>.refetch`, `.issue`, `.stall`, `.retire`, `.trap`, `.hold`, `.halted`; `port.<n>.MEN`,
  `.WEN`, `.REN`, `.ADDR`, `.DIN`;
- post, chip (1): `EVT`;
- post, per core (60 + the two FIFO rows): `core<n>.PC`, `.RUN`, `.STEP`, `.RAN`, `.DOUT`, `.X`, `.Y`, `.ISR`,
  `.ISR_CNT`, `.BITC`, `.OSR`, `.OSR_CNT`, `.T`, `.PS`, `.TR`, `.TOUT`, `.OUT`, `.OE`, `.UNDERRUN`, `.OVERRUN`, `.ILL`,
  `.TXF.COUNT`, `.RXF.COUNT`; the FIFO rows `core<n>.TXF`, `core<n>.RXF` (every entry `core<n>.TXF.k`, `core<n>.RXF.k`,
  k < COUNT, H.5 ⑥); `core<n>.CFG.0x00` .. `0x06`, `0x08` .. `0x0E`, `0x10` .. `0x15`, `0x18`, `0x19` (all 22 CFG names
  of the export; the `const0` rows of core1/core2 included); `core<n>.SHD.<v>.K`, `.Y`, `.A` (v = 0-3) and
  `core<n>.LEARN.LVL`, `.VALID`, `.REQ` (the `const0` rows of core1 and core2: the model's value must be 0, as in a
  full run).

**The left-out list L_D** (closed; exactly these 168 names, no others; each is an item of `MAPPING.md` §1-2):

- pre (3): `pad.uo_out`, `pad.uio_out`, `pad.uio_oe`;
- chip (39, every chip name except `EVT`): `CYCLE`, `VIS_PREV`, `RBV1`, `RBV2`, `RBE1`, `RBE2`, `LATCH.KIND`,
  `LATCH.CYCLE`, `LATCH.CORE`, `LATCH.PC`, `LATCH.VPIN`, `LATCH.EXPECTED`, `LATCH.OBSERVED`, `LATCH.ERR`, `LATCH.CODE`,
  `DIVCNT`, `TP0`, `TP1`, `OP_REJ`, `LISTEN_EN`, `SCRUB.ACTIVE`, `SCRUB.ADDR`, `PARAM`, `PARAM2`, `OSEL_UO.0` ..
  `OSEL_UO.6`, `OSEL_UIO.0` .. `OSEL_UIO.7` (W4-G: chip boundary state);
- per core (42 × 3 = 126): `core<n>.ACC`, `.TICKP`, `.INIT_HOLD`, `.INIT_HOLD.O`, `.INIT_HOLD.P`, `.INIT_HOLD.V`,
  `.INIT_HOLD.TR0` (W4-E); `core<n>.TXHOLD.VALID`, `.TXHOLD.VALUE`, `.TXHOLD.IDLE`, `.TXHOLD.F`, `.REQ.CRC_INIT`,
  `.REQ.BE_RESET`, `.REQ.PKT_TX_START`, `.REQ.PKT_TX_END`, `.REQ.OUTCRC`, `.CRC_OK`, `.STUFF_ERR`, `.PKT_EOP`,
  `.BARE_EOP`, `.NRZI_ST`, `.STUFF_CNT`, `.CRC_R`, `.TX_PH`, `.SLOT_CNT`, `.CRC_P`, `.END_P`, `.RXBIT`, `.TXCLS`,
  `.SYNC_Z`, `.PIDREG`, `.RX_BITS`, `.HB`, `.CRC_BB`, `.STF_PEND`, `.STF_STK`, `.ACC_L`, `.SE0_CNT`, `.EOPQ`, `.RX_PH`,
  `.LAST_JK` (W4-F); `core<n>.MODE` (W4-G/W6).

S_D and L_D partition the 394 items (39 + 3 pre, 187 + 165 post). Patterns such as `OSEL_UO.0 .. OSEL_UO.6` stand
for exactly the names they list; nothing else matches.

**What a scope run does differently from a full run, and nothing else:**

1. Comparison (H.5 ①): in every row the items of L_D are not read from the RTL side and not compared (pre and post
   items). A compared `derive` row (`MAPPING.md` section 3; W7-R4M, 2026-12-13) counts a term whose item is in L_D as
   0 without reading it (`mon.<n>.hold`: `core<n>.INIT_HOLD` is in L_D). Every item of S_D is compared in every row
   exactly as in a full run (H.5 ① - ⑬, 定3), DOUT and the FIFO entries included.
2. Model-side checks are unchanged and apply to the whole export, left-out items included: the reset equivalence
   (H.4), the export list (rule ⑨: the full fixed list), X and NM (rules ② ③: X in a left-out item such as `CYCLE` is
   still `ERROR`), 定3 (rule 14: it still reads core1's and core2's `SHD.*` and `LEARN.*` from the model's export), the
   host error (④), 0 compared rows (⑫), and the fault checks of H.6 (beyond the stimulus, never fired, and the
   refused faults: a read fault on a node the RTL side does not have is refused even when that node would only feed a
   left-out item).
3. Self-check (H.6): (a) `item-unmapped` is not reported for an item of L_D (a scope run's mapping may omit those
   rows); `item-duplicate` and `item-unknown` are unchanged for every row; (b) the RTL nodes of the rows of L_D items
   are not resolved (`node-unresolved` is not reported for them; a `derive` term of an L_D item needs no row and
   resolves nothing, W7-R4M); every `input` binding is still resolved; (c) and
   (d) are unchanged (a node named by a row of an L_D item still counts as named).
4. Faults are unchanged; one that acts only on a left-out item (a read fault on its RTL node, `map-swap` or `map-drop`
   of it) changes nothing that is compared.
5. Coverage hooks (H.8) are not run: `Run.run ~scope` with a non-empty `hooks` ends with `RESULT scope=D ERROR:
   coverage hooks are not run in a scope run (H.10)` before the first row (the CLI has no hooks; amended 2026-11-21 by
   the W4-N hook writer: `lockstep.exe run ... --scope D --coverage FILE`, once the checks of H.8.6 pass, hands the run
   the writer hook and so ends with this ERROR, exit 2, and writes no file).
6. The information lines of the `FIRST-MISMATCH` and `STOP-ROW` blocks (PADS, CORE, CONTEXT) are printed as in H.7;
   an RTL node a side does not have prints as `-`.
7. The harness does not check that the stimulus stays inside scope D (rules D1-D6 of w4-d-v2 README section 3,
   `dv2.exe check`): that is the runner's job.

**Output** (every scope run; H.7 otherwise):

```
LOCKSTEP <the H.7 fields> scope=D left_out=168 left_out_names=<name>,<name>,...      (the 168 names of L_D, in item order)
COUNTS <the H.7 fields> scope=D left_out_items=168 left_out_compares=<t>
RESULT scope=D ...                                                                   exactly one, the last line
```

Item order = `MAPPING.md` §1 order: the pre items, then the post items in export order (as `lockstep.exe mapping`
lists the rows). In COUNTS, `items_total`, `items_per_cycle_min`, `items_per_cycle_max` and `dout_compares` count
the compared items only; t is the number of item comparisons the full run would have made in the compared rows and
the scope run left out (the items of L_D with a defined model value in those rows; 168 per compared row when every
L_D item has a value).

| scope RESULT line | exit |
|---|---|
| `RESULT scope=D 0 mismatches in the compared subset (N cycles, F fields per cycle, D DOUT compares; 168 items left out; not a full V2 result)` | 5 |
| `RESULT scope=D MISMATCH (first at row K, cycle c; X mismatching cycles of N compared)` | 1 |
| `RESULT scope=D ERROR: <why>` | 2 |
| `RESULT scope=D INVALID: <why>` | 3 |
| `RESULT scope=D MODEL-ONLY from cycle c (row K): <message>; N cycles compared, M model-only` | 4 |

N, F, D, K, c, X, M, `<why>`, `<message>` as in H.7 (F counts compared items only). Every RESULT line that
`lockstep.exe run ... --scope D` or `lockstep.exe selfcheck ... --scope D` prints begins with `RESULT scope=D `,
including refusals before the first row (bad stimulus, bad fault, bad mapping, an unknown option): a scope run never
prints a line beginning `RESULT 0 mismatches`, `RESULT MISMATCH`, `RESULT ERROR`, `RESULT INVALID` or `RESULT
MODEL-ONLY`, and it never exits 0. (`selfcheck --scope D` prints the SELFCHECK lines of H.6 and exits 0, 1 or 2 as
`selfcheck` does; it prints a RESULT line only for a refusal.) `Run.summary` of a scope run has `scope = Some "D"`
and the scope RESULT text and exit status.

**What a scope run may claim, and what not** (ruling 12). It may claim: "for this stimulus, the items of S_D of this
RTL side agree with the reference model in every compared row" (`RESULT scope=D 0 mismatches ...`), as early V2
evidence under 定10 for blocks that land before W4-G. It may not claim, and must never be counted as: the W4-D row's
criterion "V2 运行集「D-dir」与「D-rnd」0 不符" (plan L168), or any other V2 0-mismatch result. That criterion is
unchanged (定5⑬: everything compared) and is met only by the same stimulus files, unchanged, run without `--scope`
on the full chip after W4-E and W4-G have landed. A scope run says nothing about the items of L_D, feeds no
coverage (5. above; bins.txt R1 counts hits only in passing full runs), and is reported only with its `scope=D`
label and its left-out count. The lists S_D and L_D are closed: changing them, or adding a scope, is a contract
change (this section, a main-session ruling, role 丁's bad cases).

### H.11 The Verilator side `--rtl verilator` (W4-J, 2026-11-22)

Package contract and evidence: docs/plans/w4-j/README.md. Code: tools/lockstep/verilator/ (library
`lockstep_verilator`, `Vl_side`; the bench bench/bench.cpp; the generator gen/vgen.exe; build.sh, scan.sh,
faithful.sh; the chip smoke chip/).

```
lockstep.exe run STIM --rtl verilator --verilator DIR [--vl-x-seed N] [--mapping FILE] [--fault SPEC]... [--seed S]
                 [--stop-at-first] [--context N] [--scope D] [--coverage FILE --cov-model C --cov-design ID ...]
lockstep.exe selfcheck --rtl verilator --verilator DIR [--vl-x-seed N] [--mapping FILE] [--fault SPEC]... [--build K=V,...]
lockstep.exe mapping --rtl verilator
```

- DIR is a directory written by `tools/lockstep/verilator/build.sh DESIGN.v DIR` (docs/plans/w4-j/README.md 3):
  DIR/sim (the bench), DIR/regs.txt, DIR/ports.txt, DIR/aliases.txt, DIR/design.txt. The design is the boundary
  `protoemu_boundary` (inputs `clock`, `rst_sync_n`, `ext`, `op_valid`, `op_type`, `op_addr`, `op_data`) with the IHP
  macro models under `-DFUNCTIONAL`.
- The side name is `verilator`. Inputs are bound by the mapping's `input` rows as on cyclesim: a row naming no input
  port of the design is not driven (the self-check reports it). Nodes are read by their Verilog name below the top
  module through VPI (`TOP.protoemu_boundary.<name>`; dots descend into instances, e.g.
  `prog_sram_0.i_SRAM_1P_behavioral_bm_bist.dr_r`); a name resolves iff VPI finds it. Width: VPI's size. Values
  wider than 63 bits read as their low 63 bits (as `Bits.to_int`).
- Registers: the left sides of the non-blocking assignments of the design file (DIR/regs.txt), a register named by
  the mapping through an alias `assign A = R;` listed under A, plus the three DOUT registers and the three SRAM arrays
  of the macro models (`prog_sram_<n>.i_SRAM_1P_behavioral_bm_bist.dr_r`, `....memory`; memories). The macro models'
  other registers are not listed.
- Default mapping (`--mapping` absent): `Mapping.default` with `core<n>.DOUT node
  prog_sram_<n>.i_SRAM_1P_behavioral_bm_bist.dr_r` and the internal rows `prog_sram_<n>_standin_mem` renamed
  `prog_sram_<n>.i_SRAM_1P_behavioral_bm_bist.memory` (same reasons); every other row as the default.
- Per row (H.4): `apply` drives, with the clock low, first (on the first row of a reset block only) `rst_sync_n` 1 and
  then 0, each followed by a settle (the falling edge is the asynchronous reset, as `Cyclesim.reset` on the cyclesim
  side), then the row's inputs, and settles; the pre items are the values after that settle. `edge` raises the
  clock and settles; the post items are the values after it. A settle evaluates the model and runs its pending timed
  events (Verilator `--timing`) and advances time by one unit. Every value the run reads in a row is sent by the bench
  in one reply after `apply` and one after `edge`; `read_mem` of a memory asks the bench for that word.
- Power-up, after the model's initial blocks and before row 0: the three SRAM arrays and DOUT registers are written
  through VPI from `Random.State.make [| --seed |]` in the order of the cyclesim side (arrays 0, 1, 2, each word 0 to
  255, then DOUT 0, 1, 2), or every DOUT holds D under `dout_preset D` (H.2). Every other variable: zero
  (`+verilator+rand+reset+0`), or with `--vl-x-seed N` Verilator's randomised initial values
  (`+verilator+rand+reset+2 +verilator+seed+N`; the design is built with `--x-initial unique --x-assign unique`).
- The LOCKSTEP line's side field is `rtl=verilator(design <label of DIR/design.txt>, x-initial zero|seed N)`.
- Refusals (RESULT ERROR, exit 2, before the run): no `--verilator DIR`, or DIR without DIR/sim;
  `--core-variant` other than `good` ("--core-variant is for --rtl cyclesim only", as for every side but cyclesim;
  a variant is built into DIR); `--standin` other than `good` ("--standin is for --rtl cyclesim only"); `--vl-x-seed`
  or `--verilator` with another side ("--verilator and --vl-x-seed are for --rtl verilator only"); a fault
  `rtl-build:...` ("rtl-build is for --rtl model only (README H.6); the verilator side is not rebuilt"); read faults
  on names that do not resolve (H.6); `--coverage` without `--cov-design` ("--coverage under --rtl verilator needs
  --cov-design ID"); `--coverage` when DIR/design.txt's variant is not `good` ("--coverage with a planted RTL
  defect: DIR's design is <v>, not a V2 run").
- The bench process ends with lockstep.exe. A bench that ends or answers out of protocol during a run (a crash, a
  model's `$stop` or `$finish`, an unknown name in a reply) raises an exception: `RESULT ERROR: exception ...`
  (exit 2), never a verdict. Messages of the models (`$display`) go to lockstep.exe's standard error.
- Reply bound and the end of the bench (added 2026-11-22 before the fix, W4-J fix round, main-session ruling 61 (a);
  role 丁's case VL18, docs/plans/w4-ding4/): lockstep.exe starts DIR/sim as the leader of a new process group (its
  own session), with the request channel on the bench's standard input and the reply channel on its standard output.
  Every reply line, READY included, must be complete within B seconds of the moment its request was written (READY:
  of the start), and every request must be accepted by the channel within B seconds; B = the environment variable
  `LOCKSTEP_VL_REPLY_S`, a positive decimal number of seconds, default 60 (the slowest reply measured is a few
  milliseconds; a run makes about two requests per row). From the start of the bench to the end of the run, each
  of these is a failure of the bench: no READY as its first line; a reply out of protocol (an `E ...` line, a reply
  of another kind, an unknown name); the end of the reply channel (the bench ended, or whatever holds the channel
  closed it) or of the request channel (a write fails); no complete reply within B; a request not accepted within B.
  A failure raises `Failure` with a text that begins "the Verilator bench" and names the request, and the run ends
  `RESULT ERROR: exception Failure("the Verilator bench ...")` (exit 2; with the `scope=D` prefix under `--scope`),
  never a verdict, at most B seconds (plus the kill below) after the last request was written: also for a bench that
  hangs without ending or that ends while a process it started keeps its channels open. Before the failure is
  raised, lockstep.exe sends SIGKILL to the bench's process group and reaps the bench. An invalid
  `LOCKSTEP_VL_REPLY_S` is `RESULT ERROR: exception Failure("LOCKSTEP_VL_REPLY_S=<v>: ...")` before the bench starts.
  At the normal end of lockstep.exe the request channel is closed (the bench ends on end of input, its `X`); if the
  bench has not ended 5 s later, its process group gets SIGKILL; either way the bench is reaped. (Until this
  amendment a bench that did not start was refused as `RESULT ERROR: --verilator DIR: ...`; it is now the failure
  "no READY" above, so every failure of the bench reads `RESULT ERROR: exception ...`.)
- Bit select (added 2026-11-22 before the code, W4-J fix round, main-session ruling 63; on the cyclesim and verilator
  sides): a node name `P[i]`, with `P` an input or output port of the design and `i` a decimal number with
  0 <= i < width(P), names bit i of P (width 1; read as P is read, before or after the edge). Any other name with a
  `[` resolves as before. Corrected 2026-11-22 after run m1 (docs/plans/w4-j/raw/m1-20261122145337.txt), which
  measured that the verilator side already resolved bit selects: the bench looks names up by VPI, and Verilator's VPI
  resolves `NAME[i]` of any signal by itself (on the code before the fix: `rmap[148]` and `rmap[1023]` resolve,
  `rmap[1024]` does not; the read-map runs gave 0 mismatches on the good build and RESULT MISMATCH on rmap_ill_bit3).
  So on the verilator side the rule above is VPI's and needs no code (it also resolves bit selects of internal
  signals); on the cyclesim side only port bit selects resolve (new code). The read-map mapping uses port bits only, on
  which both sides agree. It exists for the A.9 read map: the boundary's output `rmap`
  (1024 bits, word RA at [16 RA + 15 : 16 RA], hw/README.md 16.9.5) is read by no row of the default mapping, so a
  defect that only moves a bit of a read-map word (planted `--boundary-variant rmap_ill_bit3`) is invisible to every
  run on the default mapping. The read-map mapping of `test/lockstep/rmap/` (`rmapset.exe gen`) reads `core<n>.ILL`
  and `core<n>.OVERRUN` from their FLAGS bits `rmap[16 (16 n + 9) + 4]` and `rmap[16 (16 n + 9) + 3]` and lists the
  registers `core<n>_ill`, `core<n>_overrun` as `internal`; the model has no read map, so this compares the read-map
  bits with the model's ILL and OVERRUN, which A.9 defines them to be.
- `LOCKSTEP_VL_RECORD=FILE` (throughput only, docs/plans/w4-j/README.md 9): the side also writes every `apply` and
  `edge` request to FILE; `DIR/sim --replay FILE R` replays it R times without reading any value and prints
  `VL-REPLAY rows=<n> repeat=<R> cycles=<c> wall_s=<s> cycles_per_s=<r>`.
- `--boundary-variant V` (W4-J, for docs/plans/w4-j/README.md 7): on `--rtl cyclesim` only, `V` = `good` (default,
  byte-identical output) or a name of `Protoemu_rtl.Boundary.Variant.planted` (hw/README.md 16.9.5: planted wiring
  defects of the boundary), built in as `Boundary.circuit ~variant`; the LOCKSTEP line's side note then ends
  `, boundary-variant V)`. Refused as `--core-variant` is: with another side ("--boundary-variant is for --rtl
  cyclesim only"), an unknown V ("unknown --boundary-variant V (good, ...)"), with `--coverage` ("--coverage with
  --boundary-variant: a run with a planted RTL defect is not a V2 run (README H.11)"). The Verilator side gets the
  same defect from `vgen.exe boundary OUT.v --boundary-variant V`.

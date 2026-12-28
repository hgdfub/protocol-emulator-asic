# hw/ — protoemu product RTL (W4 onward)

`hw/` is the design-ID ROOT (`docs/specs/tape.md` §7; W4 plan 定1): every regular file under it enters the
design ID, this README included. Generated Verilog and every test or checker live outside it (`tt/src/`,
`test/rtl/`, `test/models/`), so that a test change does not change the design ID.

Section 6 (the wrapper checker's accepted syntax) was written before the product checker existed
(W4-A1, 2026-11-19); the other sections describe what exists after W4-A1 (the skeleton). Every checker below
is stated as a command line plus a pass/fail contract, so that bad examples can be made from this file
alone.

Everything that compiles OCaml or runs a simulator runs only on the build machine, inside the image
`protoemu-hdl:w1-locked`, through `env/remote/bm-run.sh` (one job at a time); the commands below are given
relative to the root of a tree that holds `dune-project`, `hw/`, `test/rtl/`, `test/models/`, `tt/` and
`probe/sram/src/`.

## 1. Layout

| path | what | written by |
|---|---|---|
| `hw/rtl/` | dune library `protoemu_rtl` (Hardcaml v0.17.1) | hand |
| `hw/rtl/params.ml` | build parameter record, PARAM / PARAM2 words (section 2) | hand |
| `hw/rtl/rst.ml`, `hw/rtl/reset_sync.ml` | R+C register spec, reset synchroniser (section 3) | hand |
| `hw/rtl/sram.ml` | SRAM interface, macro instance and Cyclesim stand-in (section 3.4) | hand |
| `hw/rtl/stubs.ml`, `hw/rtl/chip.ml` | the W4-A skeleton: stub blocks and the top `protoemu_chip` (section 4; since W4-D the boundary holds the cores, section 15.6) | hand |
| `hw/rtl/core.ml`, `hw/rtl/core_stubs.ml`, `hw/rtl/evt.ml`, `hw/rtl/mux_tree.ml` | one core, the stubs of the blocks around it, the chip EVT register, mux2 trees (section 15; W4-D) | hand |
| `hw/rtl/cfg_table.ml`, `fifo.ml`, `timer.ml`, `divergence.ml`, `core_units.ml` | the D2 blocks of a core (section 15.9); the core-unit entry point: three cores with their blocks, `chip_evt`, every environment input a port (section 15.10; W4-D step D3) | hand |
| `hw/rtl/nco.ml` | the NCO of a core: ACC, TICKP, tick, anchor, restart, halt freeze, the re-phase branch (section 15.11; W4-E step E1); the INIT anchor and the FOLLOW correction (section 15.12; step E2) | hand |
| `hw/rtl/mode_init.ml` | MODE of every core, INIT_HOLD and INIT's operand registers on a core with INIT (section 15.12; W4-E step E2) | hand |
| `hw/gen/` | executable `gen.exe` that writes the Verilog (section 5) | hand |
| `hw/isa/` | instruction encoding shared with `tools/asm` (not part of W4-A1) | hand |
| `tt/src/protoemu_chip.v` | the generated core, committed; never edited by hand | `gen.exe product` |
| `tt/src/tt_um_hgdfub_protoemu.v` | thin TT wrapper `tt_um_hgdfub_protoemu`, instance `core` (section 6) | hand |
| `test/rtl/` | Cyclesim tests, V0, M1, generated-chip check, wrapper checker, runner (sections 5-9, 15.8) | hand |
| `test/models/` | unmodified IHP SRAM simulation models (see `test/models/NOTICE`) | IHP |

Generation is flat (RD-76): `tt/src/protoemu_chip.v` is one module `protoemu_chip`; the four macro instances
are named `prog_sram_0`, `prog_sram_1`, `prog_sram_2` (type `RM_IHPSG13_1P_256x16_c2_bm_bist`) and `rec_sram`
(type `RM_IHPSG13_1P_512x16_c2_bm_bist`), so that the LibreLane MACROS keys are `core.prog_sram_0` …
`core.rec_sram`. Internal signals carry their block path in the name (`u_reset_sync$rs_sync`,
`u_boundary$boundary_sink`, …). Hardcaml passes instance names through the same name mangler as signal
names, so no signal may be named like an instance; section 8 checks the names in the generated file.

## 2. Build parameters (`hw/rtl/params.ml`; isa §1.10, read map A.9; W4 plan 定3)

`Params.w4_w5` is the W4-W5 build and the only one generated into `tt/src`:

| field | W4-W5 value | values accepted by `Params.validate` |
|---|---|---|
| FIFO_DEPTH | 8 | 8, 6 |
| PKT_HW | 0b111 | 0b111, 0b001, 0b010, 0b100 |
| LATCH_PRESENT | 1 | 1, or 0 only together with SHD_PRESENT = 0b000 |
| SHD_PRESENT | 0b001 | 0b001, 0b000, 0b111 |
| INIT_RTL | 1 | 0, 1 |
| FOLLOW_RTL | 0 | 0, 1 |
| record depth log2 | 9 (record macro 512x16) | 9, 8 (record macro 256x16) |
| `clkrec_tick` (NCO case 4 re-phase tick; W4 plan 定4; since W4-E step E1, section 15.11) | `Suppress` | `Suppress`, `Frozen` |

`clkrec_tick` is a generation parameter of the plan, not an isa §1.10 build constant: no PARAM or PARAM2 bit.
`Suppress` is the rule of isa §6.11 and §7.3.1 case 4 at tag `s13-w4a` (owner ruling 2026-11-19, rule (a)): the tick
of a re-phase cycle is suppressed. `Frozen` is the earlier text (the tick of that cycle is not suppressed), kept only
as the comparison build.

Fixed: N_CORES 3, program depth 256, PCW 8, TW 8, scrub cycles 256, protocol version 1.
`Params.param_word` = FIFO_DEPTH [3:0] | PCW [7:4] | SHD_PRESENT [10:8] | INIT_RTL [11] | FOLLOW_RTL [12] |
version [15:13] = 0x2988 for W4-W5; `Params.param2_word` = record depth log2 [3:0] | (N_CORES-1) [5:4] = 0x29.
`Chip.create` raises on a record that `Params.validate` rejects. In the skeleton the parameters select the
record macro only; PARAM and PARAM2 are readable through host_if since W4-H (section 17, the read map at 0x3A, 0x3B;
isa A.9). [Corrected 2026-12-01 by the main session: this line said "not yet readable (no host_if)", which W4-H made stale;
u2s IQ-7, W6-B1 step 1.]

## 3. Reset and storage

### 3.1 Reset synchroniser (`hw/rtl/reset_sync.ml`; isa §2.17, §3.13.2)

Two flip-flops `rs_meta`, `rs_sync`, asynchronously cleared by the pad `rst_n` (active low, falling-edge
reset), D of `rs_meta` = 1, D of `rs_sync` = Q of `rs_meta`; no synchronous clear. `rst_sync_n` = Q of
`rs_sync`. With s the last cycle with `rst_n` = 0: `rst_sync_n` = 0 while `rst_n` = 0 (without a clock edge)
and in cycles s+1, s+2; it is 1 from the reset-release cycle R = s+3 on.

### 3.2 R+C register spec (`hw/rtl/rst.ml`)

Every other flip-flop of the product takes `rst_sync_n` on its asynchronous reset (RESET_B) and the same net
as a synchronous clear (`Rst.spec`). Hardcaml v0.17.1 Cyclesim applies an asynchronous reset only through
`Cyclesim.reset`, never per cycle; the synchronous clear holds every register at its reset value through
the release cycles s+1, s+2 in Cyclesim exactly as the asynchronous reset does in silicon. A free-running
counter built with `Rst.spec` is 0 in R and k in R+k (isa §2.17).

### 3.3 Non-zero reset values (RD-41)

Every flip-flop resets to 0. A register whose logical reset value `init` is not 0 is made with
`Rst.reg_init`: the flip-flop `<name>_cpl` holds `d xor init` and resets to 0; the value `<name>` is
`<name>_cpl xor init`.

### 3.4 SRAM interface (`hw/rtl/sram.ml`)

`Sram.Prog` (256x16, 8 address bits) and `Sram.Rec_512` (512x16, 9 address bits) share one signature:
inputs `clock men wen ren addr din`, output `dout`, entry point `create impl ~instance scope i`.

- `Macro ties`: an instance of the macro with the fixed instance name, the attribute `(* keep *)` and the
  tie-offs `A_BM = 16'hFFFF`, `A_DLY = 1'b1`, `A_BIST_EN = 0` and every other `A_BIST_*` input 0 (design v1
  L152, isa §3.3.3). `Ties.product` is the only tie record used for the product.
- `Standin variant`: the Cyclesim view (`Good` for the product). Contract (design v1 L153; tape
  L1625-1627): MEN & WEN writes mem[addr] <- din; MEN & REN & ~WEN gives dout <- mem[addr] at the clock edge
  (one-cycle synchronous read, no combinational path from any input to dout); MEN & WEN & REN gives
  dout <- din (write-through); REN = 0 or MEN = 0 holds dout; no reset.
- Power-up (documented choice): the macro's array and DOUT are X; the stand-in's Verilog has no reset and
  no initial, so it is X too. Cyclesim has no X: the Cyclesim tests fill every stand-in memory
  (`*_standin_mem`) and dout register (`*_standin_dout`) with seeded random values and use more than one
  seed (`test/rtl/powerup.ml`); the filled dout must then be held until the first read, as X is held in
  Verilog. The stand-in's dout register therefore has no register enable (the hold is a feedback mux built
  with `Signal.Unoptimized`): Hardcaml v0.17.1 Cyclesim keeps two copies of a register, `Cyclesim.Reg.of_int`
  sets only the visible one, and an enabled register that does not load at an edge copies the stale copy
  back (found in W4-A1: the filled value fell to 0 at the first edge).
- The stand-in variants `Comb_read`, `Ren_no_hold`, `No_write_through` and the tie records with BM = 0 or
  A_DLY = 0 are planted defects used only by the negative controls in `test/rtl`.

## 4. The W4-A skeleton (`hw/rtl/chip.ml`, `hw/rtl/stubs.ml`)

`protoemu_chip` ports: `clk`, `rst_n`, `ui_in[7:0]`, `uio_in[7:0]` in; `uo_out[7:0]`, `uio_out[7:0]`,
`uio_oe[7:0]` out (isa §9.2). Structure: `rst_n` -> `u_reset_sync` -> `rst_sync_n` -> three stub blocks.
No NCO, engine, crossbar, host_if, recorder or input-synchroniser logic exists yet. Since W4-D step D1
`u_boundary` also holds the three cores, their stubs and `chip_evt` (section 15.6): no OP reaches a core, so
the cores stay HALTED, and their outputs join the boundary sink; everything below still holds.

| block (instance) | inputs it receives | outputs and their constant in the skeleton | macro instances |
|---|---|---|---|
| `u_host_if` | `rst_sync_n`, SCK = `ui_in[7]`, CS_n = `ui_in[6]`, MOSI = `ui_in[5]` | MISO -> `uo_out[7]` = 0 | none |
| `u_recorder` | `clk`, `rst_sync_n`, record DOUT | TRACE[3:0] = 0, FRAME = 0 (internal, to `u_boundary`) | `rec_sram` |
| `u_boundary` | `clk`, `rst_sync_n`, external inputs 0-4 = `ui_in[4:0]`, 5-12 = `uio_in[7:0]` (isa §9.4), TRACE, FRAME, the three program DOUTs | `uo_out[6:0]` = 0, `uio_out[7:0]` = 0, `uio_oe[7:0]` = 0 | `prog_sram_0..2` |

Every output pin bit of `protoemu_chip` is the constant 0 in every cycle, during and after reset, in 2-state
and 4-state simulation (0 is also the reset and idle value of isa §2.17 and P7: MISO 0, `uio_oe` 0). Every
SRAM instance is idle: MEN = WEN = REN = 0, ADDR = 0, DIN = 0 (the isa §3.3.3 row "rst_sync asserted",
held permanently), clock = `clk`.

How the skeleton stays in the netlist: Hardcaml drops logic that no output reaches, rejects unused top
inputs and folds `x & 0`. Each stub XORs every bit it receives into one "sink" bit and drives its outputs
from `sink & 0` built with `Signal.Unoptimized` (not folded). In simulation `x & 0` = 0 for x in {0, 1, X, Z}.
Synthesis folds the AND away and keeps the macros through `(* keep *)`; it will remove the reset
synchroniser of the skeleton (nothing reads it), which is expected until real logic exists.

**Since W7-R4 (26.2; owner rulings Q18/Q19, Q22)** the product boundary (`hw/rtl/boundary.ml`) no longer ORs its sink into
the pads: `uo_out[6:0]`, `uio_out`, `uio_oe` are the crossbar's outputs (and the trace legs, 22.2), and no pad output
depends structurally on a sink or on an `x & 0` term (`test/rtl/netlist/check_pad_cone.py`, runner step `padcone`).
The stubs of `hw/rtl/stubs.ml` (tests only) and the core-internal ties of 15.4 keep the pattern above.

## 5. Generation and V0

```
gen.exe product DIR        # DIR/protoemu_chip.v = Chip.circuit Chip.Config.synth (the committed file)
gen.exe test DIR           # DIR/m1/*.v (M1 pairs) and DIR/neg/*.v (planted-defect chips); never committed
gen.exe                    # anything else: usage on stderr, exit 2
```

`gen.exe` (`./_build/default/hw/gen/gen.exe`) writes every file from scratch; every file of `product` mode is
named `protoemu_*.v`; no hand-written file in `tt/src` has that name.

V0 (design v1 §6.3; tape.md §7 L865):

```
bash test/rtl/v0/v0.sh SRC_ROOT
```

- SRC_ROOT holds `dune-project`, `hw/` and `tt/src/`. The script copies `dune-project` and `hw/` (without any
  `_build`) into a fresh empty directory, runs `dune build ./hw/gen/gen.exe` there with
  `DUNE_CACHE=disabled`, runs `gen.exe product` into a fresh empty directory OUT and compares.
- PASS iff the set of file names in OUT equals the set `SRC_ROOT/tt/src/protoemu_*.v` and every pair is
  byte-identical. Output `V0 PASS files=N` and one `V0 sha256 <hash> <name>` line per file, exit 0.
- Any difference (a changed byte, a generated file not committed, a committed `protoemu_*.v` no longer
  generated), a build failure or a generator failure: one or more `V0 FAIL <reason>` lines, exit 1. A
  missing `dune-project`, `hw` or `tt/src` is also `V0 FAIL`, exit 1.
- Wrong number of arguments or SRC_ROOT not a directory: usage on stderr, exit 2.

G-A calibration "change one generation parameter, V0 must be red" (design v1 §7 G-A; for W4-K): use a
parameter that reaches the Verilog. In the skeleton that is the **record depth** only (log2 9 -> 8, a value
`Params.validate` accepts; the record macro becomes 256x16), which is what the runner's V0 negative control
`param_changed` does. Until W4-D step D2 FIFO_DEPTH did not reach the Verilog: 8 -> 6 left V0 green, correctly
(note N1 of `docs/plans/w4-a-bad/README.md`, case V0-A08). Since step D2 it sizes the FIFO registers (section
15.9.2); no V0 run at depth 6 has shown that yet. Whoever runs the G-A calibration later first shows that the
parameter chosen changes the generated Verilog at that commit.

## 6. Thin wrapper checker (`test/rtl/wrapper/check_wrapper.py`)

Product copy of `probe/hardcaml-spike/tools/check_wrapper.py` (the spike file is a P0-3 receipt and is not
edited). Standard library only.

### 6.1 Command line and exit codes

```
python3 test/rtl/wrapper/check_wrapper.py WRAPPER.v [--core-v CORE.v] [--top NAME] [--core NAME]
```

- `--top` defaults to `tt_um_hgdfub_protoemu` (isa §9.2), `--core` to `protoemu_chip`.
- `--core-v` defaults to `protoemu_chip.v` in the wrapper's directory. If that file does not exist the
  checker exits 2: the core port check is never skipped.
- Exit 0 and one line `WRAPPER OK <wrapper> (core ports from <core>)` = accepted.
- Exit 1 and one line `WRAPPER FAIL <wrapper>: <reason>` per reason = rejected.
- Exit 2 = usage error (bad arguments, core file missing).

### 6.2 Accepted syntax (everything else is rejected, with the offending token and line)

Comments (`//`, `/* */`) are removed first; line numbers are kept. Every rejection under this section
names the offending token and its line (`line N: ... 'TOKEN' ...`); a second instance is rejected at its
own line, naming it.

```
file      := directive* 'module' TOP '(' port {',' port} ')' ';' item* 'endmodule' directive*
directive := '`default_nettype' ('none' | 'wire')
           | '`timescale' <rest of the line>
port      := ('input' | 'output') ['wire'] [range] ID
range     := '[' NUM ':' NUM ']'
item      := 'wire' [range] ID {',' ID} ';'                          (no initialiser)
           | 'assign' ref '=' wexpr ';'
           | CORE 'core' '(' conn {',' conn} ')' ';'                  (exactly one such instance)
conn      := '.' ID '(' [wexpr] ')'                                  (named ports only, no #(...))
wexpr     := ref | sized-const | '{' wexpr {',' wexpr} '}'           (no operator of any kind)
ref       := ID ['[' NUM [':' NUM] ']']                              (inside the declared range,
                                                                       same bit order)
sized-const := NUM? "'" [sS]? [bBoOdDhH] digits                     (the size NUM is required)
ID        := a Verilog simple identifier [A-Za-z_][A-Za-z0-9_$]* that is not a keyword of
             IEEE 1364-2005 or IEEE 1800-2017 (SystemVerilog)
```

- ID (W4-A fix, 2026-11-19): a keyword where a name is expected is rejected naming the keyword (for
  example `output reg [7:0] uo_out` names `reg`, `wire signed [7:0] s8;` names `signed`).
- The one instance is named `core` (W4-A fix, 2026-11-19): the LibreLane MACROS keys are
  `core.prog_sram_0` … `core.rec_sram` (section 1; isa §9.2 "the `MACROS` keys in `config.json` depend on
  the core instance name"); any other instance name is rejected naming it.

Not accepted, among others: `reg`, `always`, `initial`, `generate`/`genvar`, gate primitives, any operator
(`& | ^ ~ ! ? + -` …), `inout` ports, any other compiler directive (`` `define ``, `` `ifdef ``,
`` `include `` …), a second module, a second instance, an instance of any module other than CORE, an
instance not named `core`, a keyword used as a name, positional port connections, parameter overrides,
unsized constants.

### 6.3 Port contract (Tiny Tapeout; isa §9.2)

The module's ports are exactly: `clk` in 1, `ena` in 1, `rst_n` in 1, `ui_in` in 8, `uio_in` in 8,
`uo_out` out 8, `uio_out` out 8, `uio_oe` out 8; every 8-bit port is declared `[7:0]`.

### 6.4 Connectivity (bit level, following any chain of alias wires `assign w = x;`)

- Every net bit has at most one driver (a TT input port, an `assign`, or a core output port); a TT input
  port is driven by nothing inside the wrapper; an output port is never used as an input: no bit of
  `uo_out`, `uio_out`, `uio_oe` appears on the right-hand side of an `assign` or in a core input
  connection (W4-A fix, 2026-11-19: such a read is a rejection naming the bit and the line, also when it
  feeds a wire that nothing reads).
- The core's ports are exactly `clk`, `rst_n`, `ui_in[7:0]`, `uio_in[7:0]` (inputs) and `uo_out[7:0]`,
  `uio_out[7:0]`, `uio_oe[7:0]` (outputs) (isa §9.2: the core receives the full `ui_in` and `uio_in` and
  drives the full `uo_out`, `uio_out`, `uio_oe`). Every core port is connected with its full width; no
  unknown core port.
- Every core input bit resolves to the TT input bit of the same name and index. In particular `ena` and
  any constant reach no core input (`ena` reaching any core port is a rejection naming `ena`). `ena` may
  stay unused or be assigned to a wire that nothing else reads (the product wrapper uses
  `wire _unused; assign _unused = ena;`); neither is required. This is reading RD-78 of
  `docs/plans/2026-11-19-w4-readings.md`: isa §9.2 "`ena` is absorbed in the wrapper (connected to an
  `_unused` net) and reaches no core port" is checked as "reaches no core port"; the `_unused` net name is
  the Tiny Tapeout template's convention and is not checked.
- Every TT output bit resolves to the core output bit of the same name and index (not a constant, not an
  input, not undriven); no core output bit is connected to a constant.
- No undeclared net; widths agree in every `assign` and every port connection.

### 6.5 Core port check

The core Verilog (`--core-v`, Hardcaml output) must contain `module CORE (...)` whose port list and
`input`/`output` declarations are exactly the core ports of 6.4, with the same widths. An extra, missing or
re-sized core port is a rejection naming the port.

### 6.6 Tests of the checker

- `python3 test/rtl/wrapper/tests/test_check_wrapper.py` (unittest; exit 0 = all pass). It runs the checker
  (or the file named by the environment variable `CHECK_WRAPPER_IMPL`) on `tt/src/tt_um_hgdfub_protoemu.v`
  with the real generated core `tt/src/protoemu_chip.v`, on 4 accepted and 46 rejected fixtures in
  `test/rtl/wrapper/tests/fixtures/` (each rejected fixture must be rejected with the reason words listed in
  the test; for 9 of them also the offending token and its line, W4-A fix), on core-port variants of the
  fixture core, and checks the exit codes 0 / 1 / 2.
- The fixtures are generated from `tt/src/tt_um_hgdfub_protoemu.v` by
  `python3 test/rtl/wrapper/tests/make_fixtures.py` (one anchored edit each; regenerate after changing the
  wrapper).
- `python3 test/rtl/wrapper/tests/mutate_check_wrapper.py`: 28 author-chosen mutants of the checker, each
  must make the unit tests fail (sanity only, not an independent check). Ends with
  `MUTATION SUMMARY mutants=N survived_or_invalid=M`, exit 0 iff M = 0.

## 7. M1: SRAM stand-in vs the IHP model (design v1 §3.10, §6.4)

Inputs: `gen.exe test GEN` wrote `GEN/m1/standin_<prog|rec>_<good|comb_read|ren_no_hold|no_write_through>.v`
(module `m1_standin`, the stand-in) and `GEN/m1/macro_<prog|rec>_<good|bm0|dly0>.v` (module `m1_macro`, an
instance of the macro with the product ties, BM = 0, or A_DLY = 0). Both modules have the ports
`clock men wen ren addr din dout` of section 3.4. The IHP models in `test/models` are compiled unmodified with
`-DFUNCTIONAL`.

### 7.1 (a) Four-state differential simulation

```
bash test/rtl/m1/run_m1_diff.sh GEN MODELS_DIR OUT_DIR
```

`test/rtl/m1/tb_m1_diff.v` (parameter AW = 8 or 9) drives both modules with the same random MEN/WEN/REN/addr/din
every cycle (half of the addresses in 0-7, so that reads hit written words) and compares `dout` with `!==`
one time unit after every rising edge, power-up X included. Plusargs `+seed`, `+n` (default 100000, env
`M1_N`), `+min_combo` (200). It prints `M1DIFF PASS` only if there were 0 mismatches, each of the 8
MEN/WEN/REN combinations occurred at least `min_combo` times, and both X and known model values were compared;
otherwise `M1DIFF FAIL ...` (mismatches print `M1DIFF MISMATCH ...`).

Power-up (W4-A fix, 2026-11-19; DOUT has no reset and powers up X, section 3.4 and design v1 L153):
`dout` is also compared once before the first clock edge (at 1 ns), and cycle 0 always has MEN = 0 (the
cycle's random draws are still made, so the later stimulus of a seed is unchanged), so both DOUTs hold their
power-up value through the first edge and are compared again after it. A stand-in whose DOUT powers up to a
known value, or settles to one at the first edge without a read, therefore mismatches the model's X for
every seed; the mismatch line reads `M1DIFF MISMATCH power-up (before the first edge) ... standin=<v>
model=<v>` or the usual `M1DIFF MISMATCH cycle 0 ...`. Both compares count towards "X and known values were
compared".

Cases and required outcome (one line `OK|WRONG m1diff <case> ...` each):

| case | stand-in | macro | required |
|---|---|---|---|
| prog_good, rec_good (seeds 1 2 3) | good | product ties | `M1DIFF PASS`, vvp rc 0 |
| prog_pwr0, rec_pwr0 (seeds 1 2 3) | `test/rtl/m1/neg/standin_<prog\|rec>_pwr0.v`: hand-written, the section 3.4 contract plus `initial` DOUT = 16'h0000 (planted defect, W4-A fix) | product ties | `M1DIFF FAIL` with a `M1DIFF MISMATCH power-up` line |
| prog/rec_comb_read, _ren_no_hold, _no_write_through | planted | product ties | `M1DIFF FAIL` with a `M1DIFF MISMATCH` |
| prog/rec_macro_bm0 | good | A_BM = 0 | `M1DIFF FAIL` with a mismatch |
| prog/rec_macro_dly0 | good | A_DLY = 0 | vvp rc != 0 at the model's own check: the log contains one of the model's A_DLY errors (`A_DLY must be tied to 1'b1` or `A_DLY must remain 1'b1`), no `M1DIFF PASS` |

Ends with `M1DIFF SUMMARY ok=N wrong=M`; exit 0 iff M = 0, else 1; wrong arguments exit 2. With
`M1_SELFTEST=1` the case prog_ren_no_hold is required to PASS, so the script must exit 1 (harness self-test).

### 7.2 (b) Bounded equivalence (SymbiYosys)

```
python3 test/rtl/m1/run_m1_formal.py GEN MODELS_DIR OUT_DIR [JOB...]
```

`test/rtl/m1/m1_miter.sv` (parameter AW) instantiates both modules on free inputs and asserts
`dout_s == dout_m` (tagged `@M1-EQ`) whenever the contract defines DOUT (`dout_known`: the last read was of
a word written in this trace, or a write-through); the two arrays and DOUT registers start arbitrary and
independent. The models are read with `-DFUNCTIONAL -DSYNTHESIS` (the latter skips the simulation-only A_DLY
check, so the A_DLY negative control is in (a) only); `prep -flatten`; engine smtbmc yices; depth 8.
Jobs: `m1_bmc_prog_good`, `m1_bmc_rec_good` (required PASS); `m1_cover_prog`, `m1_cover_rec` (cover mode,
required PASS with at least 4 reached cover lines); `m1_neg_prog_comb_read`, `m1_neg_prog_ren_no_hold`,
`m1_neg_prog_no_write_through`, `m1_neg_prog_macro_bm0`, `m1_neg_rec_ren_no_hold`, `m1_neg_rec_macro_bm0`
(required FAIL with a counterexample trace whose every failed assertion is on a source line tagged
`@M1-EQ`). One line `OK|WRONG <job> ...` per job, then `FORMAL SUMMARY ok=N wrong=M`; exit 0 iff M = 0, else 1;
usage error or unknown job exit 2.

## 8. Generated-chip check (macro instances, ties, skeleton outputs)

```
iverilog -g2005 -DFUNCTIONAL -o chip.vvp test/rtl/netlist/tb_chip.v tt/src/tt_um_hgdfub_protoemu.v CORE.v test/rtl/netlist/spy_macros.v
vvp -N chip.vvp > spy.log
python3 test/rtl/netlist/check_chip.py --core-v CORE.v --spy-log spy.log
```

- `tb_chip.v` instantiates the wrapper `tt_um_hgdfub_protoemu` (so the core instance is `core`), holds
  `rst_n` low for 4 cycles and again for 2 cycles from cycle 80, drives random `ui_in`/`uio_in` every cycle
  with `ena` = 1, runs 150 cycles, and checks with `!==` that `uo_out`, `uio_out`, `uio_oe` are 0 before the
  first edge and after every edge. Prints `CHIPTB checks=N bad=M` then `CHIPTB PASS` (M = 0, N > 0) or
  `CHIPTB FAIL`.
- `spy_macros.v` replaces both macro modules (same names and ports as the IHP models) by spies that print at
  t = 3200 ns one line `SPY path=<%m> type=<256x16|512x16> BM=.. DLY=.. BIST_CLK=.. BIST_EN=.. BIST_MEN=..
  BIST_WEN=.. BIST_REN=.. BIST_ADDR=.. BIST_DIN=.. BIST_BM=.. MEN=.. WEN=.. REN=.. ADDR=.. DIN=..
  clk_edges=<rising edges on A_CLK> changes=<changes of any other input after t = 0>`.
- `check_chip.py` exits 0 with `CHIP OK ...` iff all of: CORE.v (comments removed) has exactly one module,
  `protoemu_chip`; it has exactly the four instances `RM_IHPSG13_1P_256x16_c2_bm_bist` `prog_sram_0`,
  `prog_sram_1`, `prog_sram_2` and `RM_IHPSG13_1P_512x16_c2_bm_bist` `rec_sram`, each directly preceded by
  `(* keep *)`; the log has exactly four SPY lines, at `tb_chip.dut.core.prog_sram_0/1/2` (type 256x16) and
  `tb_chip.dut.core.rec_sram` (type 512x16), each with BM=ffff, DLY=1, every BIST field 0, MEN=WEN=REN=0,
  ADDR=0, DIN=0, changes=0 and clk_edges >= 100; and the log has the line `CHIPTB PASS`. Otherwise one
  `CHIP FAIL <core>: <reason>` line per violation and exit 1. Missing or unreadable arguments: exit 2.
  (This bullet is the W4-A form. Since W4-G step G2 the SPY lines' MEN, WEN, REN, ADDR, DIN are not required to be 0
  and the per-edge port rows are checked instead: section 16.13, with the rules of section 19.3 since 2026-11-22.)
- The same bench also runs with the IHP models (`test/models/*.v` instead of `spy_macros.v`): required
  `CHIPTB PASS` and vvp rc 0 for the committed core, and the model's A_DLY stop (rc != 0 and one of the two
  A_DLY errors of section 7.1 in the log) for a core with A_DLY = 0.

## 9. Cyclesim tests and the runner

Each test executable prints `ASSERT FAIL: ...` lines, `cover ...` lines (a count of 0 is itself a failed
assertion: the stimulus did not reach the situation), and one line
`RESULT <name>: checks=N failures=M PASS|FAIL`; exit 0 iff M = 0, else 1; a bad argument exits 2. The optional
argument selects a planted defect, which must FAIL.

| executable (`./_build/default/test/rtl/`) | checks | planted defects (must FAIL) |
|---|---|---|
| `test_params.exe` | section 2 values, PARAM 0x2988, PARAM2 0x29, accepted / rejected records | - |
| `test_reset_sync.exe [one_stage]` | section 3.1 timing at power-on, after 1- and 7-cycle pulses, asynchronous assertion mid-cycle | `one_stage` |
| `test_rst.exe [async_only\|direct_init]` | section 3.2 / 3.3 on a counter, an enabled register and an init-0xA5 register (stored flip-flop 0 in reset); Cyclesim canary (an `Async_only` counter must reach 2 in R) | `async_only`, `direct_init` |
| `test_sram.exe prog\|rec [comb_read\|ren_no_hold\|no_write_through]` | the section 3.4 contract against a model with unknown tracking, 20000 operations, two power-up fills, all 8 MEN/WEN/REN combinations covered, unknown values differ between fills | the three variants |
| `test_chip.exe [one_stage]` | ports, four stand-ins (256, 256, 256, 512 words), outputs 0 before and after every edge over random pins and resets, `rs_sync` timing, stand-in dout survives `rst_n` = 0, invalid parameters raise | `one_stage` |
| `test_core.exe GROUP [VARIANT]` | one core against a cycle-level transcription of the isa text, 13 groups (section 15.8) | one per group (section 15.8) |
| `test_core_unit.exe GROUP [VARIANT]` | one core with its D2 blocks against the composed transcription, 9 groups (section 15.9.6) | one per group, and `stub` for every group (section 15.9.6) |
| `test_core_units.exe run\|boundary\|nco\|init\|follow [VARIANT]` | the core-unit entry point: one program per core through `Core_units.circuit` with every environment input driven; the chip builds its cores through it; the NCO in the unit (`nco`, since W4-E step E1); MODE, INIT and its hold on core 0, FOLLOW through the hook (`init`, `follow`, since step E2) (sections 15.10.3, 15.11.4, 15.12.6) | `run`: `dout_swapped`, `latched_swapped`, `env_swapped`, `host_evt_swapped`; `nco`: section 15.11.4; `init`, `follow`: section 15.12.6 |
| `test_nco.exe GROUP MODE [VARIANT]` | the NCO block alone against the closed forms and a per-cycle transcription of isa §7.3-§7.7 and §6.11 case 4, MODE `suppress` or `frozen` (section 15.11.4; W4-E step E1); groups `init` (INIT anchor) and `follow` (the FOLLOW_RTL 1 build) since step E2 (section 15.12.6) | one list per group, every E1 one also in `random`; `other_mode` (sections 15.11.4, 15.12.6) |

Runner (inside the image, from the tree root):

```
export DUNE_CACHE=disabled; OUT=out/logs bash test/rtl/in-image.sh [tools build unit core coreunit coreunits nco shadow gen v0 wrapper m1diff formal chip lint]
```

Each step prints `OK <what>` or `WRONG <what>` lines (good inputs green, every planted defect red for the
named reason, V0 negative controls: one changed byte, one changed parameter, committed file missing, stale
extra `protoemu_*.v`, broken build); `lint` is section 9.1. The run ends with `SUMMARY ok=N wrong=M`; exit 0
iff M = 0, else 1 (unknown step: 2). The staged tree also holds `tools/lockstep/lint.sh` and
`tools/lockstep/lint-waivers.vlt`. Since W4-E step E1 every test executable of a `unit_one` line runs under a
wall-clock limit of `UNIT_TIMEOUT_S` seconds (default 600): one that hits it ends with rc 124 (137 if killed) and its
line is `WRONG` whether PASS or FAIL was required (a test that loops on a planted defect is not a red result; the E1
red run looped for 25 h, `docs/plans/w4-e/MAIN-NOTE-2026-11-21.txt`). Every loop of a test that waits for an event of
the circuit (a tick, a retire) has a cycle bound and fails when it reaches it.

### 9.1 Product lint (step `lint`; W4 plan lint row; written 2026-11-19 by W4-A close part 1)

Policy: `tools/lockstep/lint.sh` (contract `tools/lockstep/README.md`, section "lint.sh"): `verilator
--lint-only -Wall`, every warning is an error, the only exceptions are waivers in
`tools/lockstep/lint-waivers.vlt`, each with a written reason. What is linted:

- PRODUCT = every `*.v` file in `tt/src` (the hand-written wrapper and every generated `protoemu_*.v`),
  top module `tt_um_hgdfub_protoemu`.
- VIEWS: the two macro modules are defined by port-only views, `test/rtl/lint/views/RM_IHPSG13_1P_256x16_c2_bm_bist.v`
  and `test/rtl/lint/views/RM_IHPSG13_1P_512x16_c2_bm_bist.v` (W4-A fix, 2026-11-19). They are the product
  lint's copies of `probe/sram/src/RM_IHPSG13_1P_*_c2_bm_bist.v` (the MACROS `nl` view that LibreLane's linter
  reads): the module text (from the line starting `module ` to the line `endmodule`) is byte-identical to the
  probe view's (check 7), and the probe's inline `/* verilator lint_off UNUSEDSIGNAL/UNDRIVEN */ ... lint_on`
  pairs are left out, because lint.sh rejects every inline tool metacomment (tools/lockstep/README.md,
  "lint.sh"). Their two warnings are waived instead in `tools/lockstep/lint-waivers.vlt`, one waiver per rule
  and file, each with its reason (UNUSEDSIGNAL: no input of a body-less view is read; UNDRIVEN: `A_DOUT` is
  driven by the hard macro, not by Verilog). The probe files are a P0 receipt and are not edited (W4 plan 定11
  precedent: spike files stay, the product gets its own copy). When the product's own views exist under `tt/`
  (W4-K, W6), they replace these copies and checks 6 and 7 are updated first. The views are not product files.
  The IHP behavioural models (`test/models`) are not linted: they are unmodified vendor simulation models, and
  mixing them in adds warnings in the vendor files and `TIMESCALEMOD` on the product modules (their
  `` `timescale ``), none of which concerns the product (`docs/plans/w4-a-lint/raw/red-lint-20261119053101.txt`,
  part B).
- The wrapper's file is named after its module, `tt_um_hgdfub_protoemu.v`: Verilator's `-Wall` rule
  DECLFILENAME rejects the template's name `project.v`, and the Tiny Tapeout tools find the top module by its
  `module` declaration, not by file name (isa §9.2), so the rename needs no waiver.

Checks of the step (one `OK`/`WRONG` line each):

1. The module `tt_um_hgdfub_protoemu` is declared exactly once in all of `tt/src`, so in exactly one file
   (isa §9.2: "The tools find the top module by its `module` declaration and require it in exactly one source
   file", however the declaration is written; W4-A fix, 2026-11-19). A declaration is found on the text with
   comments removed (`//` to the end of the line, `/* ... */`): the keyword `module` or `macromodule`, not
   preceded by an identifier character (`[A-Za-z0-9_$]`), white space (line ends included), then the name
   `tt_um_hgdfub_protoemu` not followed by an identifier character. So `module tt_um_hgdfub_protoemu (`,
   `module tt_um_hgdfub_protoemu;`, an indented declaration and one split over two lines all count; a
   declaration inside a comment does not. Tool: `python3 test/rtl/lint/top_decls.py TOP FILE...` prints one
   line `DECL <file> <count>` per file with a declaration and `TOP-DECLS <total> in <files> files`; exit 0.
2. No file of `tt/src` contains a tool metacomment: a `//` or `/*` followed (after optional blanks) by
   `verilator`, `synopsys`, `pragma`, `lint_off`, `lint_on`, `translate_off` or `translate_on`, case
   ignored. A comment-borne `lint_off` would silence a warning outside the waivers file (and the wrapper
   checker removes comments before it checks). (Since the W4-A fix lint.sh rejects these in every source it
   lints, check 3 below; this check stays as the step's own text check.)
3. `tools/lockstep/lint.sh --top-module tt_um_hgdfub_protoemu PRODUCT... VIEWS...`: exit 0 and last line
   `LINT RESULT PASS (<n> sources, <k> waivers)` with n = number of PRODUCT files + 2.
4. `verilator --lint-only --Wall --Wno-fatal --Werror-LATCH --Werror-MULTIDRIVEN` (LibreLane's Verilator.Lint
   flags) on the same files and top: rc 0 and no `%Error` line; warnings are listed (the views' UNUSEDSIGNAL
   and UNDRIVEN show here, as LibreLane does not read the waivers file).
5. Negative controls, each in `out/lint/<case>/`, each required red:
   - `neg_file_name`: the wrapper copied to `project.v`, linted with the committed core: lint.sh exit 1,
     `LINT RESULT FAIL`, a `%Warning-DECLFILENAME` line.
   - `neg_meta`: the wrapper copied to `project.v` with the line `/* verilator lint_off DECLFILENAME */`
     added after `` `default_nettype none ``: check 2 must find it, and lint.sh on that file with the committed
     core and VIEWS must exit 2 with `LINT RESULT ERROR` naming `project.v` and the metacomment's line (W4-A
     fix: formerly printed as information only).
   - `neg_unused`: the core with `wire lint_planted;` added after its `output [7:0] uio_oe;` line (a `-Wall`
     only warning): lint.sh exit 1, `LINT RESULT FAIL`, a `%Warning-UNUSEDSIGNAL` line.
   - `neg_width`: the core with `wire [3:0] lint_planted; assign lint_planted = uio_in;` added after the same
     line (a warning Verilator reports without `-Wall`): lint.sh exit 1, `LINT RESULT FAIL`, a
     `%Warning-WIDTHTRUNC` line.
   - check 1 on planted file sets (W4-A fix), each counted by the same tool: `neg_top_semicolon` (the core
     with `module tt_um_hgdfub_protoemu;` and `endmodule` appended, with the wrapper: 2 declarations
     required), `neg_top_indented` (the wrapper and a copy of it whose `module` line is indented by two blanks:
     2 required), `neg_top_split` (the wrapper and a copy of it with a line end between `module` and the
     name: 2 required); and the near-miss `top_in_comment` (the wrapper and a file holding the declaration
     only inside `//` and `/* */` comments: 1 required, green).
   - check 6 on planted copies of `tt/src`: `neg_set_extra_v` (plus a hand-written `tt_um_extra.v`),
     `neg_set_hidden` (plus `.extra.v`), `neg_set_other` (plus `notes.txt`), `neg_set_dir` (plus a
     directory `sub/`), `neg_set_no_wrapper` (the wrapper removed): each red naming the entry.
   - check 7 on a planted view copy: `neg_view_drift` (the 256x16 copy with `A_ADDR` declared `[8:0]`): red.
   A planted edit whose anchor line is missing is itself `WRONG`.
6. `tt/src` holds exactly the expected files (W4-A fix, 2026-11-19; note N7 of `docs/plans/w4-a-bad/README.md`):
   the regular file `tt_um_hgdfub_protoemu.v` and regular files named `protoemu_*.v`, nothing else (no other
   file of any kind, hidden files included, no directory, no symbolic link). V0 (section 5) requires the
   `protoemu_*.v` files to be exactly the files `gen.exe product` writes, byte-identical, so the two checks
   together fix `tt/src` = the wrapper + the generated Verilog. A package that adds a file to `tt/src` (W4-K,
   W6: `config.json`, SDC, macro views) first adds its name to this list.
7. Each file of VIEWS has the module text (from the line starting `module ` to the line `endmodule`, both
   included) byte-identical to that of the same-named file in `probe/sram/src/` (W4-A fix, 2026-11-19).

Logs: `$OUT/lint-<case>.txt`, `$OUT/lint-librelane-flags.txt`.

## 10. Instruction encoding module (`hw/isa/encoding.ml`; isa §5.2, §5.7, §5.9; W4 plan 定9; W4-B)

Sections 10-14 were written by W4-B (2026-11-19) before the code they describe. Library `protoemu_isa`
depends on the OCaml standard library only. Users: `tools/asm` (assembler), `tools/rs1`, the RTL decoder
(section 11). The reference model must not use it (isa §5.9).

### 10.1 Content

For each of the 34 rows of isa §5.2, in the order of that table: class name, kind (`Used`/`Reserved`),
pattern (16 characters, bit 15 first: `0`/`1` a fixed bit, a lowercase letter a bit of the field of that
name; every field contiguous) and the legality predicate as a value of type `pred` (10.2). Other data:
`cond_names` (the 32 condition names by index, isa §5.4) and `cfgw_fw` (the firmware-writable CFGW
addresses, isa §2.15.3). `jmp_conds` is derived: the indices i (0-31) for which the JMP predicate holds
with c = i. Unchanged signatures and behaviour: `classes`, `decode`, `encode`, `cond_names`, `jmp_conds`,
`cfgw_fw`. `decode ~tw w` returns the unique row r with `w land r.mask = r.value` and `eval r.pred` true
on the fields of w; reserved rows are returned too (they are illegal words in isa terms: callers test
`kind = Used`). TW is 7 or 8, anything else is `Invalid_argument`.

### 10.2 Predicates as data and their three interpreters

```
type lit = Dec of int | Bin of int        (* a constant; the radix only matters for text *)
type cmp = Eq | Ne | Le | Ge
type pred =
  | True | Cmp of cmp * char * lit | Bit of char * int * int | Mem of char * int list
  | Subset of char * char | Not of pred | And of pred list | Implies of pred * pred
  | Label of string * pred
```

Meaning, on the unsigned values of a word's fields (f = the value of field f):

| constructor | true iff |
|---|---|
| `True` | always |
| `Cmp (op, f, n)` | f op n, op one of =, ≠, ≤, ≥ |
| `Bit (f, i, v)` | bit i of f (bit 0 = the field's least significant bit) equals v |
| `Mem (f, l)` | f is an element of l |
| `Subset (a, b)` | a ∧ ¬b = 0 (every bit set in a is set in b) |
| `Not p`, `And l`, `Implies (p, q)` | ¬p; every element of l (`And []` is true); ¬p ∨ q |
| `Label (s, p)` | p (s is text only) |

Interpreter 1, evaluation: `eval : pred -> fields -> bool`. A field named by the predicate and missing from
the list is `Invalid_argument`. `decode` and `encode` (hence the assembler) use it.

Interpreter 2, text: `render : ?expand:bool -> width:(char -> int) -> pred -> string`.

- `True` -> `—`. `Cmp` -> `f op n` with op `=`, `≠`, `≤`, `≥` and one space on each side; `Dec n` in
  decimal, `Bin n` in binary with exactly `width f` digits. `Bit (f, i, v)` -> f, i, ` = `, v (`s4 = 1`).
  `Mem (f, l)` -> `f ∈ {a, b}` (decimal, list order, `, ` between). `Subset (a, b)` -> `a ⊆ b`.
  `Not p` -> `not (p)`. `Implies (p, q)` -> `p ⇒ q`, an operand that is an `And` or an `Implies` in
  parentheses.
- `And l`: at top level (the whole predicate, an element of a top-level `And`, the body of a top-level
  `Label` under `~expand:true`) the elements are joined with `; `, elsewhere with ` ∧ `.
- `Label (s, p)` -> s; with `~expand:true` (default false) -> p rendered in the same position.

The short form (`~expand:false`) of each row's predicate, with the row's field widths, is the Predicate
column of isa §5.2 (`True` gives `—`); section 12 checks this character by character. The predicates:
JMP, ASSERT `Cmp (Ge, 'c', Dec 5)`; INBC `And [Cmp (Ge, 'c', Dec 5); <the side-set rule below>]`; WAIT
`And [Cmp (Ne, 'm', Bin 3); Label ("operand rules", ...)]` (c = EDGE ⇒ o bit 0 = 0; c = CHG ⇒ o ≠ 0;
c ∉ {EDGE, CHG} ⇒ o = 0, isa §5.7, indices from `cond_names`); OUTB, INB, PULLPUSH
`Implies (Cmp (Eq, 'e', Dec 0), Cmp (Eq, 's', Dec 0))`; EVTW, EVTS, EVTC `Cmp (Ne, 'm', Dec 0)`; SETV,
SETD, SETX `And [Cmp (Ne, 'm', Dec 0); Subset ('v', 'm')]`; MOV `And [d ≤ 4; s ≤ 5]`; MOV.rsvSRC d ≤ 4;
CFGW `Label ("a firmware-writable", Mem ('a', cfgw_fw))`; CTL `And [s ≠ 0; Not (And [b = 1; Bit ('s', 4,
1)])]`; INITF.rsv r ≠ 0; every other row `True`.

Interpreter 3, gates: a functor over the operations it needs, which `Hardcaml.Signal` (gates) and
`Hardcaml.Bits` (constants) both provide:

```
module type Gate_ops = sig
  type t
  val width : t -> int
  val of_int : width:int -> int -> t
  val select : t -> int -> int -> t        (* select s hi lo *)
  val ( &: ) : t -> t -> t  val ( |: ) : t -> t -> t  val ( ~: ) : t -> t
  val ( ==: ) : t -> t -> t  val ( <: ) : t -> t -> t  (* unsigned, 1-bit result *)
  val vdd : t  val gnd : t
end
module Gates (G : Gate_ops) : sig
  val field : row -> char -> G.t -> G.t    (* the field's bits of the 16-bit word *)
  val fixed : row -> G.t -> G.t            (* 1 iff the word's fixed bits equal the row's *)
  val pred : row -> G.t -> G.t             (* the row's predicate on the word's fields *)
  val member : row -> G.t -> G.t           (* fixed AND pred: decode would return this row *)
end
```

The word argument must be 16 bits wide; a field missing from the row, or a `Cmp`/`Mem` constant that does
not fit the field's width, is `Invalid_argument` at elaboration. `fixed` of a row without fixed bits is
`vdd`. Contract: for TW 8 and 7, every row and every word w, `Gates (Bits)` gives `fixed` = (w land mask =
value) and `pred` = `eval row.pred` on the fields of w taken at the row's positions.

### 10.3 Exported layout

```
type row = { cls : cls; mask : int; value : int; field_pos : (char * (int * int)) list; pred : pred }
val layout : tw:int -> row list          (* the 34 rows in isa §5.2 order *)
val row : tw:int -> string -> row        (* by class name; Invalid_argument if unknown *)
val field_pos : row -> char -> int * int (* (msb, width); Invalid_argument if the row has no such field *)
val condition_index : string -> int      (* index in cond_names; Invalid_argument if unknown *)
val fields_of : row -> int -> fields     (* the word's fields at the row's positions, matching or not *)
```

Bit b of `mask` is 1 iff the pattern character at position 15 − b is `0` or `1`; `value` holds those bits.
`field_pos` lists every letter of the pattern (the `x` of reserved rows included) in pattern order with its
most significant bit and width.

## 11. RTL decoder and the isa §5.8 next-address template (`hw/rtl/decoder.ml`, `hw/rtl/next_addr.ml`)

### 11.1 Decoder (generated from the layout; no bit position written in `decoder.ml`)

`Decoder.create ?layout ~tw d` (d = DOUT, 16 bits; `layout` defaults to `Encoding.layout ~tw`) returns:

- `used`: for each row of the layout whose kind is `Used`, in layout order, (name, `Gates.member row d`);
- `illegal` = NOT (OR of every `used` signal): the illegal-word detector of isa §5.7 (reserved rows,
  predicate failures and unmatched words are all illegal);
- `field name f` = `Gates.field row f d` for a used row; `Invalid_argument` for a reserved or unknown row
  or a missing field.

`Decoder.circuit ?layout ~tw ()` is the combinational circuit `protoemu_decoder`: input `d` [15:0];
outputs `illegal`, `used_<row>` per used row and `f_<row>_<letter>` per field of a used row (<row> = the
class name in lower case, every character other than a-z and 0-9 replaced by `_`). A layout other than the default is a test input only (planted defects, 11.3).

### 11.2 Next-address template (structure written by hand, positions from the module)

`Next_addr.create ?variant ~tw i` computes the isa §5.8 equations from the inputs `d` (16), `cond` (32:
condition source k on bit k, k = index in `cond_names`; bits EDGE and CHG influence no output: since W4-D they
are read into their leaf through an unfolded AND with 0, section 15.7), `vis`, `vis_prev`
(4 each: VIS and VIS_PREV of vpins 0-3 through the current input select), `xne1`, `texp`, `outb_blk`,
`inb_blk`, `tx_empty_b`, `rx_full_b`, `init_hold`, `halt` (1 each), `evt` (8), `n1`, `n2` (TW each). Outputs
`q00 q01 edge chg c sel_t sel_s stall ren` (1 each) and `addr` (TW). Region terms use the rows at TW = 8
(where no target bit is fixed: at TW = 7 a JMP or DJNZ with t[7] = 1 still selects, isa §5.8 and §5.1);
the target slice uses the build's TW. "fixed(R)" = `Gates.fixed` of row R; "R.f" = field f of row R.

| output | equation (positions from the named rows) |
|---|---|
| q00 | fixed(JMP) |
| q01 | the bits fixed with equal values in all of WAIT, WAIT.rsvTR2, INBC, INBC.rsv, ASSERT match d |
| edge | with o = WAIT.o (4 bits; isa §5.5: vpin o[3:2], level o[1]): changed(v) ∧ vis[v] = o[1] for v = o[3:2], changed(k) = vis[k] ⊕ vis_prev[k] |
| chg | OR over k of (o[k] ∧ changed(k)) |
| c | mux32(JMP.c) of the sources (EDGE -> edge, CHG -> chg, other k -> cond[k]) XOR JMP.i (since W4-D every multiplexer is a tree of mux2, `hw/rtl/mux_tree.ml`) |
| sel_t | q00 ∧ c ∨ fixed(DJNZ) ∧ xne1 |
| sel_s | fixed(WAIT) ∧ c ∧ (WAIT.m ≠ 0) |
| stall | fixed(WAIT) ∧ ¬c ∧ (WAIT.m = 0 ∨ WAIT.m = 1 ∧ ¬texp) ∨ fixed(INBC) ∧ inb_blk ∨ G ∨ init_hold |
| G | P ∧ mux4(S) over the four rows OUTB, INB, PULLPUSH, EVTW, each at the value of its own fixed bits on S: outb_blk; inb_blk; PULLPUSH.d ? rx_full_b : tx_empty_b; (evt ∧ EVTW.m) = 0. P = the bits fixed with equal values in all four rows, S = the bits fixed in all four where they differ |
| ren | ¬stall ∧ ¬halt |
| addr | sel_t ? JMP.t : sel_s ? n2 : n1 |

Elaboration (`Invalid_argument`): `c` and `i` at the same positions in every row that has them; JMP.c
selects among exactly `Array.length cond_names` sources; WAIT.o is 4 bits; S is 2 contiguous bits and the
four rows take 4 distinct values on it; JMP.t and DJNZ.t at the same positions; `n1`, `n2` TW bits wide.
`?variant` is `Good` (default) or the planted defect `Outb_row_mask` (tests only): the OUTB entry of G is
`fixed(OUTB) ∧ outb_blk` (the OUTB row's own mask, bit 7 included, as 03s §12.4 warns against).

### 11.3 Tests (`test/rtl/decoder/`; output and exit codes as in section 9)

- `test_decoder.exe [good|mask_bit|slice|reserved_legal|cfgw07|jmp4]`: for TW 8 and 7, Cyclesim of
  `Decoder.circuit` over all 65,536 words against `Encoding.decode`: a word decoded to a used row has
  `illegal` = 0, exactly that row's `used_*` = 1 and every `f_<row>_<letter>` equal to the decoded field;
  every other word (reserved row or no row) has `illegal` = 1 and every `used_*` = 0. One check per (TW,
  kind of disagreement: illegal detection, row one-hot, fields) with the count and first word; coverage:
  every used row has words, illegal words exist. Planted defects (each must FAIL) are layouts given to
  `Decoder.circuit` by the test: `mask_bit` the CTL row's fixed bit 5 dropped from its mask; `slice` ALU's
  field p taken one bit lower; `reserved_legal` every reserved row marked `Used`; `cfgw07` CFGW predicate
  `Mem ('a', 0x07 :: cfgw_fw)`; `jmp4` JMP predicate c ≥ 4.
- `test_next_addr.exe [good|outb_row_mask]`: for TW 8 and 7, Cyclesim of the template over all 65,536 words,
  each with 6 random states of the other inputs (seeded) plus the all-zero and all-one states, against an
  independent transcription of isa §5.8 in the test (literal bit positions from the isa text); every output
  compared in every evaluation. Spot checks from the trap-cycle table of 03s §6.3 (EVTW 0xC700 stalls
  whatever evt is; OUTB.rsvWT 0xC480 stalls when outb_blk = 1; WAIT.rsvTR2 met selects n2; INBC.rsv and
  ASSERT with index 0-4 never stall). Coverage: each stall term, sel_t by JMP and by DJNZ, sel_s, edge and
  chg both values. `outb_row_mask` must FAIL.

## 12. isa §5.2 regeneration check (`test/isa/regen52.sh`; isa §5.9)

```
bash test/isa/regen52.sh SRC_ROOT OUT_DIR
```

SRC_ROOT holds `dune-project`, `hw/isa/`, `test/isa/` and `docs/specs/isa.md`. The script builds
`test/isa/render52.exe` and `test/isa/check511.exe` there (`dune build`, `DUNE_CACHE=disabled`), then:

- (a) Regeneration. `render52.exe` prints, from `Encoding.layout ~tw:8`, `decode ~tw:8` and `render`, the
  two tables of isa §5.2: the bitmap table (header line, separator line, 34 rows) and the bit grid (header,
  separator, 34 rows), with one empty line between them. Row k of the bitmap table is
  ``| k | NAME | KIND | `PATTERN` | PRED | WORDS | SHARE | LEGAL |`` with KIND `used` or `reserved`, PRED
  the short `render` of the predicate, WORDS the number of the 65,536 words that `decode ~tw:8` puts in the
  row, SHARE = `%.4f%%` of 100 × WORDS / 65536 and LEGAL = `0xLLLL–0xHHHH` (lowest and highest such
  word, upper-case hex; one word: `0xLLLL`), in parentheses for a reserved row. Bit grid row k:
  `| k | NAME |` then the 16 pattern characters, bit 15 first, each followed by ` |`. Header lines (fixed
  text): `| # | Class | Kind | Pattern (bit 15 … bit 0) | Predicate (§5.7) | Words | Share | Legal words |`
  and `| # | Class | 15 | 14 |` … `| 0 |`; separator lines `|---|` once per column. The committed tables are the first and second runs of consecutive lines beginning with `|` after
  the line `### 5.2 Bitmap table` and before the next line beginning with `### `. Required: each
  regenerated table equals the committed one line by line, byte by byte (same number of lines).
- (b) `check511.exe`: the isa §5.11 checks, run on the module (the source of the regenerated table), at
  TW 8 and 7, positions and sets written in the checker from the isa text: each pattern 16 characters of
  `0`, `1`, `a`-`z` with contiguous fields, and `mask`, `value`, `field_pos` equal to what the pattern
  string gives; §5.1 fixed positions (i [13] and c [12:8] in JMP, WAIT, WAIT.rsvTR2, INBC, INBC.rsv,
  ASSERT; t [TW−1:0] in JMP, DJNZ, DJNZ.Y, CALL; e [4], s [3:0] in OUTB, INB, INBC, PULLPUSH; m [7:4],
  v [3:0] in SETV, SETD, SETX); no word a member (fixed and predicate) of two rows; the condition indices
  of the legal words are exactly 5-31 in JMP, INBC, ASSERT and 0-31 in WAIT; 0x0000 and 0xFFFF illegal,
  0x2500 is JMP with i = 1, c = 5; the legal CFGW words are exactly a ∈ {0x00-0x06, 0x08-0x0E}, g ∈ {0, 1}
  (28); used/reserved/illegal = 36919/5515/23102 (TW 8), 29879/5259/30398 (TW 7); at TW 8 the maximal
  aligned all-illegal blocks of 2^k words with k ≥ 8 are exactly (base, k) = (0x0000, 10), (0x0400, 8),
  (0x2000, 10), (0x2400, 8), (0xD400, 10), (0xD800, 11), (0xE000, 13). Prints `CHECK511 PASS|FAIL <check>`
  per check and `CHECK511 RESULT PASS|FAIL`, exit 0 iff all pass. (The §4.22 programs are checked by
  `tools/asm/test`.)
- (c) The golden-table test `hw/isa/test/test_encoding.ml` (built and run from `hw/isa/test`): its last
  line must be `ALL PASS (0 failures)` and its exit status 0.

Output: `REGEN52 PASS` lines per part and `REGEN52 RESULT PASS`, exit 0, iff (a), (b) and (c) all pass;
otherwise a `REGEN52 FAIL <part>: <reason>` line per failing part (for (a) the first differing line number
and both lines; a missing section, table or build is a failure of (a)) and `REGEN52 RESULT FAIL`, exit 1.
Wrong arguments or SRC_ROOT not a directory: usage on stderr, exit 2. Calibration (isa §5.9): a change of
one bit in the module must make it exit 1; role 丁 makes that change independently (W4 plan 定9).

## 13. fw assembly identity (`test/isa/fw-asm.sh`)

```
bash test/isa/fw-asm.sh SRC_ROOT OUT_DIR [BASELINE]
```

Builds `tools/asm/pasm.exe` in SRC_ROOT (which holds `dune-project`, `hw/isa`, `tools/asm`, `fw`), copies
every `fw/**/*.s` (sorted by path) to OUT_DIR under the same relative path, and in OUT_DIR runs for each
`pasm --tw 8 --prog-depth 256 --r 0.8 <relative path>` (the command line of the protocol runners), stdout
to `<path>.json`, stderr to `<path>.err`. It prints one line `FWASM <sha256> <file>` for each of
`.hex .lst .cfg .json .err` of each program (a missing output prints `FWASM missing <file>`) and one line
`FWASM rc=<rc> <path>`, in path order. Without BASELINE it then prints `FWASM RECORDED programs=N` and
exits 0 iff N > 0 and every rc is 0. With BASELINE (a file of such lines): `FWASM RESULT PASS programs=N
files=M` and exit 0 iff the printed `FWASM` hash, missing and rc lines equal the baseline's line for line
and N > 0; otherwise the differing lines (`FWASM DIFF ...`) and `FWASM RESULT FAIL`, exit 1. A build failure
is exit 1. Wrong arguments: exit 2. The W4-B before-record is `docs/plans/w4-b/fw-before.txt`.

## 14. W4-B runner (`test/isa/in-image.sh`)

```
export DUNE_CACHE=disabled; OUT=out/logs bash test/isa/in-image.sh [build golden asm pred regen fw decoder nextaddr]
```

From the root of a staged tree holding `dune-project`, `hw/`, `test/isa/`, `test/rtl/decoder/`,
`tools/asm/`, `fw/`, `docs/specs/isa.md` and `docs/plans/w4-b/fw-before.txt`. Every check prints
`OK <what>` or `WRONG <what>`; the run ends with `SUMMARY ok=N wrong=M`, exit 0 iff M = 0, else 1 (2 for
an unknown step). Steps: `build` (dune build of everything listed); `golden` (`hw/isa/test`, unchanged,
`ALL PASS`); `asm` (`tools/asm/test`, `ALL PASSED`); `pred` (`test/isa/test_pred.exe`: render and eval
of every constructor, short forms of the 34 rows, `Gates (Bits)` against `eval` and the masks over every
row and word at TW 8 and 7, `jmp_conds` = 5-31); `regen` (section 12 on the staged tree must PASS; in
copies of the tree each of these must make it exit 1: one pattern bit of EXT changed, 0x07 added to
`cfgw_fw`, JMP predicate c ≥ 4, a used row `11001000mmmm0000` added after SETV, WAIT without its operand
rules, INBC's pattern changed to `01i100cccccessss` (condition off [13:8]), the label `operand rules` reworded, one
character of the committed §5.2 table changed); `fw` (section 13 against the baseline must PASS; in a copy
with SETV's fields swapped (`mmmmvvvv` -> `vvvvmmmm`) it must FAIL); `decoder` and `nextaddr` (section
11.3, good PASS and every planted defect FAIL). A planted edit whose anchor is missing is itself `WRONG`.
Each `regen` copy must fail a named part: (b) for the added row and the INBC pattern, (a) for the others;
a copy whose build fails is `WRONG` (a planted edit that does not compile proves nothing about the check).

## 15. The core (`hw/rtl/core.ml`; W4-D; written 2026-11-19 before the code, step D1)

Citations are isa.md at tag `s13-w4a` (line numbers of that tag).

Step D1 (this section): fetch and the isa §5.8 path (section 11.2), PC, run control (HALTED, FETCH, RUN;
START, STOP, STEP, per-core RESET; write-register OP), traps and the illegal-word detector (section 11.1), the
`stalling` register (RD-01, RD-80, RD-81), the P1 monitor names (isa §3.14.8, RD-07), and LDI, ALU, DJNZ, JMP
(every condition), MOV, SETV/SETD/SETX, EXT, EVTW/EVTS/EVTC with their registers. Later steps own: FIFOs,
PULL/PUSH, UNDERRUN/OVERRUN, T/PS, the timeout bookkeeping of WAIT and TOUT, CFGW and the per-core
configuration table, ASSERT/FAIL and the FW event outlet (step D2); NCO, TICKP, anchor, restart, INIT and
INIT_HOLD (W4-E); OUTB, INB, INBC, CTL, OUTCRC and packet mode (W4-F); OP decode, OP_REJ, VIS/VIS_PREV,
crossbar, pins, the program-port multiplexer (scrub, program write) and the host side of EVT (W4-G). In D1
a legal word of a class owned by a later step executes with the §5.8 next address and stall of its pattern
and no other effect.

Step D2 (2026-11-19; section 15.9): the FIFOs, PULL/PUSH (with their side-set) and
UNDERRUN/OVERRUN; T, PS, the timeout bookkeeping of WAIT and TOUT; CFGW and the per-core configuration table;
ASSERT/FAIL and the FW event outlet. It changes the D1 interfaces in two places, each an addition: `Core.I`
gets `tx_head` (PULL writes the TX FIFO head into X, Y, TR or OSR, so the core needs the word) and `Core.O`
gets `met` (the condition result c of §5.8, which TOUT and ASSERT need: TOUT ← ¬met at the retire of a WAIT
with m = 01 or 10, an ASSERT fails iff ¬met). Both were added here before the code.

### 15.1 Ports: `Core.create ?variant ~index scope (i : Signal.t Core.I.t) : Signal.t Core.O.t`

`index` (0-2) is the core number; every name below is prefixed `core<index>_`. Inputs (`Core.I`):

| port | bits | meaning | driven in D1 by (tie = reset value) | owner later |
|---|---|---|---|---|
| `clock`, `rst_sync_n` | 1, 1 | clock; synchronised reset, R+C (section 3.2) | chip | |
| `dout` | 16 | DOUT of the core's program macro (isa §3.1.3) | `prog_sram_<n>` | |
| `op_start`, `op_stop`, `op_step`, `op_reset` | 1 each | an accepted core-control OP for this core in this cycle (A.6.5 sub 1-4; at most one OP per cycle; START/STEP while running are rejected by the boundary and never reach the core) | tie 0 | W4-G OP decode |
| `op_wr`, `op_wr_idx`, `op_wr_data` | 1, 3, 16 | an accepted write-register OP (type 6) for this core: index 0 X, 1 Y, 2 TR, 3 PC, 4 FLAG_CLR (isa §2.15.5 L1310-1323) | tie 0 | W4-G |
| `evt` | 8 | the chip EVT register (15.5) | `chip_evt` | |
| `vis`, `vis_prev` | 4, 4 | VIS and VIS_PREV of vpins 0-3 through INSEL (isa §2.9.2, §3.1.3) | tie 0 | W4-G |
| `cfg_ws`, `cfg_we` | 8, 8 | WRAP_START, WRAP_END (WRAP 0x10) | 0x00, 0xFF | D2 config table |
| `cfg_osr_thr` | 4 | SHIFT_CTL[3:0] OSR_THR (0 = 16) | 0 | D2 |
| `cfg_vp_a`, `cfg_vp_b` | 2, 2 | BE_PINS[1:0] VP_A, [3:2] VP_B | 0, 0 | D2 |
| `txne`, `rxnf` | 1, 1 | conditions 1, 2: TX count ≠ 0; RX count ≠ FIFO_DEPTH (FIFOs empty) | 0, 1 | D2 FIFO |
| `tx_head` | 16 | the TX FIFO head (show-ahead, isa §2.11); added in D2 | (D2 on) `Fifo` | D2 FIFO |
| `tx_empty_b`, `rx_full_b` | 1, 1 | §5.8 block sources: TX empty ∧ ¬NOSTALL; RX full ∧ ¬NOSTALL | 1, 0 | D2 FIFO |
| `underrun`, `overrun` | 1, 1 | the sticky flags (conditions 21, 22) | 0, 0 | D2 |
| `texp`, `tout` | 1, 1 | §5.8 texp; the TOUT flag (condition 23) | 0, 0 | D2 timer |
| `div_halt` | 1 | halt on divergence for this core in this cycle (isa §3.14.5: acts like a STOP in this cycle) | 0 | D2 (ASSERT) / W6 |
| `tickp`, `init_hold` | 1, 1 | TICKP (condition 0); the registered INIT_HOLD (§5.8) | 0, 0 | W4-E (`tickp`: since step E1 the unit's `Nco`, 15.11; `init_hold`: since step E2 the unit's `Mode_init`, 15.12) |
| `outb_blk`, `inb_blk` | 1, 1 | §5.8 block sources (AUTOPULL/AUTOPUSH 0 at reset) | 0, 0 | W4-F |
| `crcok`, `stufferr`, `pkteop`, `bareeop` | 1 each | packet flags (conditions 17-20) | 0 | W4-F |
| `pidreg` | 8 | PIDREG (MOV source 5) | 0 | W4-F |

Outputs (`Core.O`), each also exported by name:

| port | bits | meaning |
|---|---|---|
| `ren`, `addr` | 1, 8 | the core's fetch request REN, ADDR (isa §3.3.2): refetch: ADDR = PC, REN = 1; execute cycle (trap included): the §5.8 equations; hold: REN = 0; halted: REN = 0, ADDR = PC. Not connected to the macro in D1 (15.6) |
| `evt_set`, `evt_clr` | 8, 8 | EVTS / EVTC mask of an instruction retiring in this cycle, else 0 (0 with `op_reset`) |
| `fw_trap` | 1 | trap in this cycle and no `op_reset`: the FW 0x40 event for D2's outlet (isa §3.14.5) |
| `pc` `run` `step` `ran` | 8, 2, 1, 1 | registers `core<n>_pc`, `_run` (0 HALTED, 1 FETCH, 2 RUN; A.9 CORE_STAT), `_step`, `_ran` |
| `x` `y` `tr` `isr` `isr_cnt` `bitc` `osr` `osr_cnt` | 16, 16, 16, 16, 5, 1, 16, 5 | registers `core<n>_<name>` (isa §2.1) |
| `vout` `voe` `ill` `stalling` | 4, 4, 1, 1 | registers `core<n>_out`, `_oe` (the vpin latches; the ports are not called `out`, `oe`), `_ill`, `_stalling` |
| `refetch` `issue` `stall` `retire` `trap` `hold` `halted` `exec` | 1 each | the cycle classes of 15.2; the first seven are the P1 monitors `core<n>_<name>` |
| `met` | 1 | added in D2: `na.c`, the §5.8 condition result cond[D[12:8]] XOR D[13] of the word in DOUT (EDGE and CHG from the operand), in every cycle; meaningful for WAIT, ASSERT and JMP words |
| `vout_mn`, `voe_mn` | 4, 4 | added in W6-B1 (`hw/README-shadow.md` section 4): the `out` and `oe` latches after this cycle's side-set, direct write (SETV, SETD, SETX, direct OUTB) and engine write, in the order of 18.4, without the per-core RESET row (the next-state value before the `op_reset` mux); mn of isa §8.6.2 (s13-w5a L7308-L7310). Combinational, no flip-flop |

Since W6-B2 `Core.O` also carries the LEARN fields of `hw/README-shadow.md` section 9, and `Core.create` takes the
LEARN inputs as the optional record `Core.Learn_i` (`?learn`, default all 0; not `Core.I` fields, so the core
benches that build `Core.I` keep their ports).

### 15.2 Cycle classes, fetch and run control

```
halted  = run == 0     refetch = run == 1     hold = run == 2 & init_hold     exec = run == 2 & ~init_hold
illegal = Decoder.illegal(dout)               na  = Next_addr(d = dout, halt = ~(run == 2), n1, n2, ...)
n1 = next(pc), n2 = next(n1), next(p) = (p == cfg_we) ? cfg_ws : p + 1 mod 256          (isa §2.2.3 L702-713)
trap    = exec & illegal                      issue  = exec & ~stalling
stall   = exec & ~trap & na.stall             retire = exec & ~trap & ~na.stall        (isa §3.1.2 L1557-1576)
ren     = refetch | na.ren                    addr   = exec ? na.addr : pc               (isa §3.3.2 L1655-1678)
```

`na.halt` is 1 in refetch, hold and halted cycles, so `na.ren` is 0 there; `addr` takes no DOUT field outside
execute cycles (isa §3.3.6 L1711-1719). The trap gates neither `ren` nor `addr` (isa §3.14.5 L2354-2366).

Next state, first matching row wins (isa §2.16 L1326-1362, §3.14 L2299-2400):

| row | condition in cycle t | run(t+1) | step(t+1) | ran(t+1) | pc(t+1) |
|---|---|---|---|---|---|
| 1 | `op_reset` | HALTED | 0 | kept | 0 |
| 2 | (`op_start` ∨ `op_step`) ∧ halted | FETCH | `op_step` | 1 | kept |
| 3 | `op_wr` ∧ idx = 3 ∧ halted | HALTED | kept (0) | kept | `op_wr_data[7:0]` |
| 4 | trap | HALTED | 0 | kept | kept |
| 5 | (`op_stop` ∨ `div_halt`) ∧ ¬halted | HALTED | 0 | kept | retire ? na.addr : pc |
| 6 | step ∧ retire | HALTED | 0 | kept | na.addr |
| 7 | refetch | RUN | kept | kept | pc |
| 8 | otherwise | kept | kept | kept | retire ? na.addr : pc |

`stalling(t+1)` = 0 on `op_reset`; `stalling(t)` when halted; else `stall(t)` (1 at the end of a stall
cycle; 0 after refetch, hold, retire and trap cycles; RD-01, RD-80, RD-81). `ill(t+1)` = 0 on `op_reset`;
1 on trap; 0 on `op_wr` ∧ idx = 4 ∧ `op_wr_data[2]`; else kept (the trap wins over FLAG_CLR, isa §2.15.5).

### 15.3 Register writes in D1 (isa §4; T-2, T-3 L1573-1574)

Every instruction effect is qualified by `retire` and killed by `op_reset`; a host write (`op_wr`) to X, Y
or TR in the same cycle stores the host value and the instruction's other effects stay (RD-02).

| register | written by (firmware, on retire) |
|---|---|
| X, Y | LDI r = 0/1: zext(n11); ALU g = 0/1: R op sext(n10) (ADD, SUB = R − sext, AND, XOR); MOV d = 0/1: src; EXT g = 0/1: zext(ISR[n:0]); DJNZ: X ← X − 1 (taken iff X ≠ 1 on the registered X, §5.8 `xne1`) |
| TR | LDI r = 2; MOV d = 4 |
| OSR, OSR_CNT | LDI r = 3: zext(n11), OSR_CNT ← THR; MOV d = 3: src, OSR_CNT ← THR; THR = `cfg_osr_thr` with 0 read as 16 |
| ISR, ISR_CNT, BITC | MOV d = 2: ISR ← src, ISR_CNT ← 0, BITC ← 0 |
| out, oe | SETV: out[i] ← v[i]; SETD: oe[i] ← v[i]; SETX: out[i] ← v[i], oe[i] ← 1; for i with m[i] = 1 |
| EVT (via `evt_set`/`evt_clr`) | EVTS: set mask m; EVTC: clear mask m; EVTW: no write, stalls through §5.8 |
| X, Y, TR, OSR (D2) | PULL r = 01, 10, 11, 00 (`11000110drressss`, d = 0) with `txne` = 1: ← `tx_head`; r = 00 also OSR_CNT ← THR. With `txne` = 0 (only reachable with NOSTALL = 1: otherwise §5.8 stalls on `tx_empty_b`) the destination and OSR_CNT keep their values (isa §4.11 L3139-3143) |
| ISR, ISR_CNT, BITC (D2) | PUSH ISR (d = 1, r = 00): all three ← 0, also when the RX FIFO is full and the word is dropped (isa §4.11 L3144-3147) |
| out, oe (D2) | side-set of PULLPUSH with e = 1: s[1] = 0: out[s[3:2]] ← s[0]; s[1] = 1: oe[s[3:2]] ← s[0] (isa §5.3 item 5 L2603-2606; only at retire, never in a stall cycle, L949-950). OUTB, INB, INBC side-set: W4-F |

MOV sources s: 0 X, 1 Y, 2 ISR, 3 OSR, 4 TR, 5 zext(PIDREG) (6, 7 are illegal words). Conditions (the
`cond` input of section 11.2, index k on bit k, isa §5.4 L3935-3976): 0 `tickp`, 1 `txne`, 2 `rxnf`, 3 and 4
not read, 5 1, 6 X = 0, 7 Y = 0, 8 X ≠ Y, 9-12 `vis[0..3]`, 13 BITC, 14 J = ¬a ∧ b, 15 K = a ∧ ¬b, 16 SE0 =
¬a ∧ ¬b with a = `vis[cfg_vp_a]`, b = `vis[cfg_vp_b]` (isa §6.10.1 L5131-5146), 17-20 `crcok`, `stufferr`,
`pkteop`, `bareeop`, 21 `underrun`, 22 `overrun`, 23 `tout`, 24-31 `evt[0..7]`.

### 15.4 Stubs of later blocks (`hw/rtl/core_stubs.ml`)

One module per block, each with `I` and `O` interfaces and `create scope i`. In D1 every output is the
constant reset value of 15.1 and the inputs are not read; the next step replaces `create` and keeps the
ports (or extends them and this table). Exception `Vis`: its outputs are 0 in every simulator but built as
(XOR of its inputs `rst_sync_n`, `ext`) AND 0 with `Signal.Unoptimized` (the pattern of section 4), because a
constant VIS lets Hardcaml fold the EDGE/CHG logic away and leave WAIT-operand bits unread (15.7). No other
stub may do this with its core-side inputs: they are core outputs, so the sink would close a combinational path
through the core. Second exception (W4-E step E1): the `Engine` outputs `rephase` and `engine_owned` are each
`rst_sync_n` AND 0 built with `Signal.Unoptimized` (0 in every simulator, from the reset only, so no path through a
core), so that the NCO's re-phase branch and the `engine_owned` gate stay in the generated Verilog and the product
lint and V0 cover them (15.11.5).

| module (owner) | inputs `I` | outputs `O` (tie) |
|---|---|---|
| `Cfg_table` (D2) | `clock`, `rst_sync_n`, `op_reset`, host write-config strobe `wcfg`, `wcfg_addr` 6, `wcfg_data` 16; firmware CFGW: `retire`, `dout`, `x`, `y` | `ws` 0x00, `we` 0xFF, `osr_thr` 0, `vp_a` 0, `vp_b` 0 |
| `Fifo` (D2) | `clock`, `rst_sync_n`, `op_reset`, host push TX `push_tx`, `push_data` 16, host pop RX `pop_rx`, FLAG_CLR (`op_wr`, `op_wr_idx`, `op_wr_data`); `retire`, `dout`, `x`, `y`, `isr`, `pidreg` | `txne` 0, `rxnf` 1, `tx_empty_b` 1, `rx_full_b` 0, `underrun` 0, `overrun` 0 |
| `Timer` (D2) | `clock`, `rst_sync_n`, `op_reset`; `issue`, `stall`, `retire`, `exec`, `dout`, `tr` | `texp` 0, `tout` 0 |
| `Divergence` (D2) | `clock`, `rst_sync_n`, `op_reset`, `fw_trap`; `retire`, `dout` | `div_halt` 0, `fw_event` 0, `fw_code` 0 (8 bits) |
| `Nco` (W4-E) | `clock`, `rst_sync_n`, `op_reset`; `halted`, `refetch`, `retire`, `dout`; `nco_restart` (D2, from `Cfg_table`) | `tickp` 0, `init_hold` 0, `tick_d` 0 (D2) |
| `Engine` (W4-F) | `clock`, `rst_sync_n`, `op_reset`; `retire`, `dout`, `osr`, `osr_cnt`, `isr`, `isr_cnt`; since E1 `tick`, `tick_u` (the unit's `Nco`, 15.11) | `outb_blk` 0, `inb_blk` 0, `crcok` 0, `stufferr` 0, `pkteop` 0, `bareeop` 0, `pidreg` 0; since E1 `rephase` 0, `engine_owned` 0 (the second exception above) |
| `Vis` (W4-G) | `clock`, `rst_sync_n`, `ext` 13 | `vis` 0, `vis_prev` 0 (each 4) |

Since step D2 the first four rows are real blocks (section 15.9, which lists the inputs and outputs D2 added); the
tie values above are their `Stub` variant, which the tests use as the state before D2. `Nco` gained the input
`nco_restart` and the output `tick_d` in D2. Since W4-E step E1 the `Nco` row is a real block in the core unit
(`hw/rtl/nco.ml`, section 15.11) and the `Nco` stub is removed; `init_hold` is an environment input (0) until step E2.

### 15.5 Chip EVT (`hw/rtl/evt.ml`)

`Evt.create scope ~clock ~rst_sync_n ~sets ~clrs`: register `chip_evt` (8 bits, R+C, reset 0) with
EVT(t+1) = (EVT(t) ∧ ¬C) ∨ S, C = OR of `clrs`, S = OR of `sets` (isa §4.12 L3176-3206: set beats clear).
In D1 the inputs are the three cores' `evt_set`/`evt_clr`; the write-events OP (W4-G) adds one pair.

### 15.6 Chip wiring in D1 (`Stubs.Boundary`; D2 additions in 15.9.5)

The boundary instantiates the three cores (index n with `prog_sram_<n>`'s DOUT), their stubs and `chip_evt`;
its ports are unchanged (section 4). No OP reaches a core yet, so every core stays HALTED. The program
macros stay idle (MEN = WEN = REN = 0, ADDR = DIN = 0, section 8): the multiplexer between a core's
`ren`/`addr`, the scrub and program writes is W4-G's, and the macro-port names `core<n>_men`, `_wen`, `_ren`,
`_addr`, `_din` of `tools/lockstep/MAPPING.md` are left to it. Every core output goes into the boundary sink
(section 4), so the core logic stays in the netlist and every output pin stays 0.

### 15.7 Lint-clean generation (section 9.1)

The product lint (`verilator -Wall`, every warning an error) sees all core logic. Rules: no Hardcaml `mux`
with more than two inputs (it is written as `always @*` with `<=`, `COMBDLY`); multiplexers are trees of
`mux2` (`hw/rtl/mux_tree.ml`). No intermediate value whose bits are only partly read (`UNUSEDSIGNAL`): no
truncated arithmetic, no select of a select (the `Bit` predicate of `Encoding.Gates` selects from the word
directly), and the two unread condition slots of `Next_addr` (EDGE, CHG) are read into their leaf through an
AND with 0 built with `Signal.Unoptimized`. No input of the core may be a Hardcaml constant where folding would leave
bits of a slice unread: the `Vis` stub drives VIS and VIS_PREV with unfoldable zeros (15.4; with constant
zeros run runA-20261119205049 found WAIT.o[1:0] of each core unread). Each name is given once, to a register or to a fresh wire, never
twice to one signal (a second name is an unused alias wire).

### 15.8 Tests (`test/rtl/test_core.exe GROUP [VARIANT]`; output and exit codes as in section 9)

A harness (test only) connects one core to a `Sram.Prog` stand-in (MEN = 1, WEN = 0, REN/ADDR from the core;
the program is written into the stand-in memory), `Evt.create` with one extra set/clear pair driven by the
test (another core or the host), and drives every other input directly (OP strobes, configuration fields,
block sources). A planted defect that stops reading an input makes Hardcaml drop that port; the
harness then skips it (and prints its name), and fails the good core if any input is missing. The test holds a cycle-level transcription of 15.2-15.3 written from the isa text and compares
every output and register of the core with it in every cycle, plus directed checks with literal values from
the isa text. Power-up: stand-in memory and DOUT filled by seed (section 3.4), two seeds per group.

| group | isa lines | planted defect (one line, must FAIL) |
|---|---|---|
| `fetch` | §3.3.2 L1655-1678, §2.2.3 L702-713, §3.3.6 L1711-1719, §3.3.7 L1721-1734 | `wrap_ignored`: n1 = pc + 1 without the WRAP_END test |
| `run` | §2.16 L1326-1362, §3.14.1-3.14.4 L2301-2353 | `step_no_halt`: row 6 of 15.2 removed |
| `reset` | §3.14.7 L2393-2400 | `reset_keeps_evt`: EVTS/EVTC of the reset cycle not discarded |
| `trap` | §2.13.1 L1096-1117, §3.14.5 L2354-2366, §4.21 L3615-3642 | `trap_gates_ren`: ren = 0 in a trap cycle |
| `monitor` | §3.1.2 L1557-1576, §3.14.8 L2402-2412, RD-01, RD-80, RD-81 | `stalling_on_trap`: stalling set at the end of a trap cycle that matches a stall term |
| `alu` | §4.6 L2915-2941, §4.7 L2943-2975, §2.3 L715-731 | `alu_sub_swapped`: SUB stores sext(n) − R |
| `djnz` | §4.8 L2977-3000 | `djnz_x_ne_0`: taken iff X ≠ 0 |
| `jmp` | §4.2 L2662-2715, §5.4 L3935-3976, §2.9.2, §6.10.1 L5131-5146 | `jk_swapped`: J and K exchanged |
| `mov` | §4.15 L3273-3314, §4.14 L3253-3271 | `ext_off_by_one`: EXT takes ISR[n-1:0] |
| `set` | §4.13 L3208-3251 | `setx_no_oe`: SETX leaves oe unchanged |
| `evt` | §4.12 L3176-3206, §2.10 L1022-1033 | `evt_clear_wins`: EVT(t+1) = (EVT ∨ S) ∧ ¬C |
| `hostwr` | §2.15.5 L1310-1323, §2.3 L729-731, RD-02 | `fw_beats_host`: a retiring write to X beats the host write |
| `random` | all of the above: seeded random D1 programs, OPs and block inputs | `mov_osr_keeps_cnt`: MOV OSR leaves OSR_CNT |

Runner step `core` of `test/rtl/in-image.sh`: every group good (PASS) and with its planted defect (FAIL);
it also reruns `test/rtl/decoder/test_next_addr.exe` good and `outb_row_mask` (section 11.3), because D1
changes `next_addr.ml` (15.7).

Since step D2 the test reference (`[ref_cycle]`, its types and the encoders) lives in `test/rtl/core_ref.ml`,
shared with `test_core_unit.exe` (15.9.6); D2 added the core side of PULL/PUSH and `met` to it, `tx_head` to the
driven sources (the random group draws it from a second generator, so the D1 stimulus is unchanged) and `met` to
the compared outputs.

### 15.9 Step D2: configuration table, FIFOs, timer, divergence outlet (written 2026-11-19 with the code; the interface additions of 15.1 first)

Citations are isa.md at tag `s13-w4a`. The four blocks are real modules in their own files; `core_stubs.ml`
keeps aliases `Core_stubs.Cfg_table` etc. Each has `create ?variant [?params] ~index scope i` (`params` defaults to
`Params.w4_w5`; `index` names the registers `core<index>_...`). Every register is R+C with reset value 0 (`Rst.spec`)
and carries its `tools/lockstep/MAPPING.md` name. [`Variant`] values other than `Good` exist for
`test/rtl/test_core_unit.ml` only: `Stub` gives the D1 tie values of 15.4 (the state before D2), the others are
the planted defects of 15.9.6.

#### 15.9.1 `Cfg_table` (`hw/rtl/cfg_table.ml`; isa §2.15.1-2.15.3 L1190-1276, §4.16 L3316-3345, RD-82, RD-41)

- Inputs as in 15.4. One register per stored address, `core<n>_cfg_0x<aa>` (lower-case hex), holding the
  logical value restricted to the stored bits of RD-82 (0x00 0x3FFF; 0x01 0x001F; 0x02 0xFFFF; 0x03 0x00FF; 0x04
  0xFFFF; 0x05 0x00FF; 0x06 0x00F1, 0x00F3 on a core with FOLLOW = FOLLOW_RTL ∧ SHD_PRESENT[n]; 0x08 0x001F;
  0x09-0x0C 0xFFFF; 0x0D 0x03FF; 0x0E 0x0001; 0x10 0xFFFF; 0x11 0xFFFF; 0x12 0x000F; 0x13 0x003F; 0x14 0x003F;
  0x15 0x0001; 0x18 0x001F and 0x19 0xFFFF only on a core with a shadow unit, SHD_PRESENT[n]). The register is
  msb(mask) + 1 bits wide (NCO_CTL: 8 bits, bits 3:1 have D = 0; checked against the isa and the netlist in 19.2). WRAP (0x10, reset 0xFF00) is stored
  complemented: flip-flop `core<n>_cfg_0x10_cpl`, logical value `core<n>_cfg_0x10` (`Rst.reg_init`).
- Next value, first row wins: host write-config (`wcfg` ∧ `wcfg_addr` = a: `wcfg_data`); CFGW retiring in this
  cycle without `op_reset`, at a firmware-writable a (0x00-0x06, 0x08-0x0E): g ? Y : X; else hold. Masked to the
  stored bits. The per-core RESET OP keeps the configuration. The OP decode of W4-G makes the rejections
  (unused address, 0x18/0x19 on a core without shadow, INSEL 13-15, VPIN_OD) and asserts `wcfg` only for an
  accepted write; `Cfg_table.stored_mask params ~index a` gives it the table above (None = no storage).
- Outputs `O`: `ws`, `we` (WRAP), `osr_thr`, `isr_thr`, `nostall` (SHIFT_CTL [3:0], [7:4], [12]), `k_t`, `t_src`
  (T_CFG), `vp_a`, `vp_b` (BE_PINS), `halt_on_div` (CORE_OPT[0]); strobes `tcfg_wr` (a write to 0x01 in this
  cycle, host or CFGW; named wire `core<n>_tcfg_wr`) and `nco_restart` (a write to 0x02 or 0x03; `core<n>_nco_restart`,
  for W4-E); and the logical value of every address by name (`shift_ctl`, `t_cfg`, `nco_per_l`, `nco_per_h`,
  `nco_h_l`, `nco_h_h`, `nco_ctl`, `be_ctl`, `crc_poly`, `crc_init`, `crc_xorout`, `crc_resid`, `be_fmt`, `pkt_ctl`,
  `wrap`, `vpin_in`, `vpin_od`, `be_pins`, `pkt_cfg`, `core_opt`, `shadow_a`, `shadow_el`; 0 where nothing is stored)
  for W4-E/F/G. Since W7-R4 (26.2) each is given at its stored width msb(mask) + 1 (`Cfg_table.field_width`: 14, 5,
  16, 8, 16, 8, 8, 5, 16, 16, 16, 16, 10, 1, 16, 16, 4, 6, 6, 1, 5, 16 in that order), the register itself; until then
  it was the register zero-extended to 16 bits, whose padding only the boundary sink read.

#### 15.9.2 `Fifo` (`hw/rtl/fifo.ml`; isa §2.11 L1034-1057, §3.7.1-3.7.3 L1932-1968, §4.11 L3115-3175, RD-09)

- Inputs: those of 15.4 plus `nostall`, `isr_thr` (from `Cfg_table`) and the W4-F hooks `flag_set` 2, `flag_clr`
  2 ([0] UNDERRUN, [1] OVERRUN: engine events into a full RX FIFO and same-cycle collisions; CTL bank-0 clears).
- Storage: FIFO_DEPTH R+C registers per FIFO, `core<n>_txf_mem_<k>`, `core<n>_rxf_mem_<k>` (k < FIFO_DEPTH), not a
  Hardcaml memory: every boundary flip-flop is a RESET_B type (T6, isa L1204), which a memory array is not. Read
  pointer `core<n>_txf_rd` (log2 FIFO_DEPTH bits), count `core<n>_txf_count` (0..FIFO_DEPTH; RX likewise). Entry k
  from the head is mem[(rd + k) mod FIFO_DEPTH]; a push writes mem[(rd + count) mod FIFO_DEPTH]; the head mem[rd] is
  show-ahead. (MAPPING.md row `fifo MEM RD` names a memory; with registers its harness reads `MEM_<k>`: a point for
  the V2 owner, see `docs/plans/w4-d/STATUS.txt`.)
- A push is accepted iff the FIFO is not full at the start of the cycle, a pop iff it is not empty (no
  fall-through); both accepted: both served. TX: host push `push_tx` (gated by not full; the boundary rejects a
  push into a full FIFO anyway, RD-09) and the core pop = a PULL retiring without `op_reset`, accepted iff TX is
  not empty, else UNDERRUN. RX: the core push = a PUSH retiring without `op_reset`, accepted iff RX is not full,
  else dropped with OVERRUN; host pop `pop_rx` (gated by not empty). Pushed word by r: 00 ISR AND (2^THR − 1) with
  THR = ISR_THR (0 = all 16 bits), 01 X, 10 Y, 11 zext(PIDREG); the values held in the cycle.
- Flags `core<n>_underrun`, `core<n>_overrun`: flag(t+1) = 0 on `op_reset`, else set(t) ∨ (flag(t) ∧ ¬clr(t))
  (the event wins); clr = write-register OP index 4 bit 0 / bit 1, or `flag_clr`. The per-core RESET OP sets both
  counts and read pointers to 0 (the entries keep their bits, unreadable) and clears both flags.
- Outputs: `txne` = TX count ≠ 0, `rxnf` = RX count ≠ FIFO_DEPTH, `tx_empty_b` = TX empty ∧ ¬NOSTALL, `rx_full_b` =
  RX full ∧ ¬NOSTALL, `underrun`, `overrun`, `tx_head` (to the core), `rx_head` (what a host pop returns, W4-G),
  `tx_count`, `rx_count` (4 bits each, A.9 FIFO_CNT).
- FIFO_DEPTH comes from `params` (8 or 6; pointer arithmetic modulo the depth). Since D2 it reaches the Verilog
  (section 5: the G-A calibration may use it).

#### 15.9.3 `Timer` (`hw/rtl/timer.ml`; isa §2.5 L825-850, §4.3 L2717-2805, §3.5.3-3.5.5, §7.8.1-7.8.3 L6667-6730, RD-12)

- Inputs: those of 15.4 plus `met` (Core.O), `k_t`, `t_src`, `tcfg_wr` (`Cfg_table`) and `tick_d` (the delivered tick,
  a new output of the `Nco` stub, 0 until W4-E; since step E1 the unit's `Nco`, 15.11). Registers `core<n>_t` (16),
  `core<n>_ps` (15), `core<n>_tout`.
- With mask = 2^k_T − 1, issue cycle: T_eff = TR, PS_eff = 0; other cycles T_eff = T, PS_eff = PS.
  `texp` (named wire `core<n>_texp`) = issue ? (TR = 0) ∨ (¬T_SRC ∧ TR = 1 ∧ k_T = 0) : T_SRC ? T = 0 : T = 0 ∨
  (T = 1 ∧ PS = mask): the §7.8.3 expire(c), and TR = 0 in the issue cycle is the POLL case of §4.3 L2756.
- Only a stall cycle of a WAIT with m = 01 writes T and PS: clock units PS_eff = mask ? (PS ← 0, T ← T_eff − 1) :
  (PS ← PS_eff + 1, T ← T_eff); tick units PS ← PS_eff, T ← `tick_d` ? T_eff − 1 : T_eff. A `tcfg_wr` cycle clears PS
  at the next edge (overriding). The STOP cycle of a stalled timeout WAIT writes them too (RD-12: `stall` is the
  core's). `op_reset` clears T, PS, TOUT.
- TOUT ← ¬met at the retire of a WAIT with m = 01 or 10; WAIT m = 00 leaves it. INIT (o = 1) also uses T, PS and
  TOUT (isa §2.5 L838-843, §8.11.3): its owner extends these ports.
- Outputs `texp`, `tout`, `t`, `ps`.

#### 15.9.4 `Divergence` (`hw/rtl/divergence.ml`; isa §4.5 L2867-2910, §8.8, §8.9.6 L7519-7530)

- Inputs: those of 15.4 plus `met`, `halt_on_div` (CORE_OPT[0]) and `latched` (the chip-wide first-divergence latch
  of W4-G takes this core's entry in this cycle; 0 until then). No state.
- `assert_fail` (named wire `core<n>_assert_fail`) = an ASSERT retiring without `op_reset` with met = 0;
  `fw_event` = `fw_trap` ∨ `assert_fail` (0 when LATCH_PRESENT = 0: ASSERT is a no-op, a trap only halts);
  `fw_code` = `fw_trap` ? 0x40 : {00, k}; `div_halt` = `halt_on_div` ∧ `latched` (the core halts from c+1 like a
  STOP in c: the ASSERT completes, PC = n1; row 5 of 15.2).

#### 15.9.5 Wiring (`Core_stubs.core_unit`, `Stubs.Boundary`)

`core_unit ?variant ?params ~index` connects the core to the four blocks: `cfg` fields to the core, `nostall`,
`isr_thr` to `Fifo`, `k_t`, `t_src`, `tcfg_wr` to `Timer`, `halt_on_div` to `Divergence`, `nco_restart` to the `Nco`
stub; `Fifo.tx_head` → `Core.I.tx_head`; `Core.O.met` → `Timer`, `Divergence`; `Nco.tick_d` → `Timer`. Still 0 (no
OP decode yet, W4-G): every OP input (core control, write-register, write-config, push TX, pop RX), `latched`, and
the FIFO flag hooks (W4-F). The extras that join the boundary sink are `fw_event`, `fw_code` and every output of
`Cfg_table`, `Fifo`, `Timer`. `Stubs.Boundary.create ?params storage scope i` and `hierarchical ?params` pass
`params` (default `Params.w4_w5`) to the cores; `Chip.create` passes `Chip.Config.params`.

Since step D3 this wiring is `Core_units.create` (15.10), unchanged, and the zeros and stub values above are the
environment inputs that `Stubs.Boundary` gives it (15.10.4); `Core_stubs.core_unit` no longer exists.

#### 15.9.6 Tests (`test/rtl/test_core_unit.exe GROUP [VARIANT]`; output and exit codes as in section 9)

Harness (test only): one core with the four real blocks, a `Sram.Prog` stand-in, `Evt` with one extra set/clear
pair, and a one-entry stand-in of the W4-G latch (`latched` = `fw_event` ∧ ¬full; full ← 0 on input `latch_clr`,
else full ∨ `fw_event`); every other input is a port (OPs: at most one per cycle; VIS, TICKP, INIT_HOLD, engine
sources, PIDREG, `tick_d`, the flag hooks). Reference: `Core_ref.ref_cycle` composed with a transcription of the
four blocks from the isa text (the stored-bit table of RD-82 written again in the test). Every cycle compares every
core output, every block output and, after the edge, every D2 register by its MAPPING.md name (FIFO entries,
pointers, counts, T, PS, TOUT, flags, `core0_cfg_0x..`, `core0_cfg_0x10_cpl`); the good circuit must have all inputs
and all names. Directed checks use literal values of the isa text. Two seeds per group.

| group | isa lines | planted defect (one line, must FAIL) |
|---|---|---|
| `fifo` | §2.11 L1034-1057, §3.7.1-3.7.2 L1932-1962, §3.14.7 L2397 | `push_full_with_pop`: an RX push into a full FIFO is accepted when the host pops in that cycle |
| `pullpush` | §4.11 L3139-3160, §5.3 item 5 L2603-2606, L949-950, RD-02 | `pull_ignores_txne` (Core): PULL writes its destination also when the TX FIFO is empty |
| `flags` | §3.7.3 L1964-1968, §2.15.5 L1310-1323 | `clear_beats_event`: flag(t+1) = (flag ∨ set) ∧ ¬clr |
| `timer` | §4.3 L2745-2770, §7.8.2-7.8.3 L6682-6730, RD-12 | `ps_not_restarted`: the issue cycle counts from PS instead of 0 |
| `tout` | §3.5.5 L1879-1881, §4.3 L2751-2770 | `tout_on_m00`: WAIT m = 00 also writes TOUT |
| `cfg` | §2.15.1-2.15.3 L1190-1276, RD-82, RD-41 | `nco_ctl_follow_bit`: NCO_CTL stores FOLLOW_EN on a core without FOLLOW |
| `cfgw` | §4.16 L3316-3345, §2.15.2 L1207-1216 | `cfgw_beats_host`: a same-address CFGW wins over the host write |
| `assert` | §4.5 L2867-2910, §8.8, §8.9.6 L7519-7530, §3.14.7 L2400 | `halt_without_latch`: HALT_ON_DIV halts on any own FW event, latched or not |
| `random` | all of the above with the D1 instructions, OPs and inputs (20000 cycles per seed, with coverage counts) | `push_isr_full_width`: PUSH ISR pushes all 16 ISR bits |

Every group must also FAIL with the variant `stub` (all four blocks as in D1). Runner step `coreunit` of
`test/rtl/in-image.sh`: every group good (PASS), with its planted defect (FAIL) and with `stub` (FAIL); usage errors
rc 2.

### 15.10 Step D3: the core-unit entry point (`hw/rtl/core_units.ml`; written 2026-11-20 before the code)

Main-session ruling 12 (`docs/plans/2026-11-19-w4-progress.md`) and `docs/plans/w4-d-v2/README.md` 2.3, 2.5 item 1:
one product-code implementation of "the three core units with their environment inputs", built by the chip
(`Stubs.Boundary`, 15.10.4) and by the V2 core bench of `--scope D` (role 乙), so that a bench result is about the
chip's own wiring. It adds no hierarchy level and renames nothing: the registers keep their names `core<n>_...` and
`chip_evt` (`tools/lockstep/MAPPING.md`, 15.1, 15.9). It moves the wiring of D2's `Core_stubs.core_unit` (15.9.5) here
unchanged; `core_unit` is removed.

#### 15.10.1 Entry point

```
Core_units.create ?variants ?params scope ~clock ~rst_sync_n ~env ~host_evt_set ~host_evt_clr : Signal.t Core_units.O.t
  env          : exactly three Signal.t Core_units.Env.t, element n = core n (Invalid_argument otherwise)
  host_evt_set, host_evt_clr : 8 bits each, the host writer pair of chip_evt
  O.t          = { units : 'a Core_units.Unit_o.t list (three, core n first at n); evt : 'a (chip_evt) }
  Unit_o.t     = { core : Core.O.t (15.1); cfg : Cfg_table.O.t (15.9.1); fifo : Fifo.O.t (15.9.2);
                   timer : Timer.O.t (15.9.3); div : Divergence.O.t (15.9.4); nco : Nco.O.t (15.11.1, since E1);
                   mi : Mode_init.O.t (15.12.1, since E2);
                   shd : Shadow_hook.From_shadow.t option (since W6-B1: Some on a core with a shadow unit,
                         Cfg_table.has_shadow; hw/README-shadow.md section 3) }
Core_units.circuit ?variants ?params () : Circuit.t   (the entry point with every input and output a port, 15.10.3)
```

A unit is the core with `Cfg_table`, `Fifo`, `Timer` and `Divergence`, connected as in 15.9.5 (configuration
fields to the core, `nostall`, `isr_thr` to `Fifo`, `k_t`, `t_src`, `tcfg_wr` to `Timer`, `halt_on_div` to
`Divergence`, `Fifo.tx_head` to the core, `Core.O.met` to `Timer` and `Divergence`), and since W4-E step E1 the
`Nco` (15.11.5: `Cfg_table` NCO fields and `nco_restart`, the core's `halted`, `retire`, `met` and `dout` in;
`tickp` to the core, `tick_d` to `Timer`). `chip_evt` is `Evt.create` (15.5)
with four writer pairs: the three cores' `evt_set`/`evt_clr` and the host pair. `params` (default `Params.w4_w5`)
reaches every block as in 15.9.5.

Environment inputs, per core n (`Core_units.Env`, `[@@deriving hardcaml]`); "chip" is what `Stubs.Boundary` drives
today (15.10.4), "owner" the package that will drive it in the chip:

| field | bits | goes to | meaning | chip today | owner |
|---|---|---|---|---|---|
| `dout` | 16 | core, all four blocks | DOUT of core n's program macro (isa §3.1.3) | `prog_sram_<n>` DOUT | |
| `op_start` `op_stop` `op_step` `op_reset` | 1 each | core; `op_reset` also all four blocks | an accepted core-control OP for core n in this cycle (15.1) | 0 | W4-G OP decode |
| `op_wr` `op_wr_idx` `op_wr_data` | 1, 3, 16 | core (X, Y, TR, PC, FLAG_CLR[2]), `Fifo` (FLAG_CLR[1:0]) | an accepted write-register OP (type 6) for core n | 0 | W4-G |
| `wcfg` `wcfg_addr` `wcfg_data` | 1, 6, 16 | `Cfg_table` | an accepted write-config OP (type 1) for core n | 0 | W4-G |
| `push_tx` `push_data` `pop_rx` | 1, 16, 1 | `Fifo` | an accepted push-TX / pop-RX OP (types 3, 4) for core n | 0 | W4-G |
| `latched` | 1 | `Divergence` | the divergence latch takes core n's FW entry in this cycle (15.9.4; ruling 16) | 0 | W4-G latch |
| `vis` `vis_prev` | 4, 4 | core | VIS and VIS_PREV of the vpins through INSEL (15.1) | `Vis` stub | W4-G |
| `op_mode` `op_mode_val` | 1, 1 | `Mode_init` | an accepted switch-MODE OP for core n (class 4; W4-G accepts it only while HALTED) and its new MODE (1 = SHADOW) (15.12.1; since step E2, which removed `init_hold`) | 0 | W4-G |
| `rephase` | 1 | `Nco` | a clock-recovery re-phase acts in this cycle (15.11.1; since step E1) | 0 (`Engine` stub, unfoldable) | W4-F |
| `engine_owned` | 1 | `Nco` | this cycle is an engine-owned slot (isa §7.3.4; since step E1) | 0 (`Engine` stub, unfoldable) | W4-F |
| `outb_blk` `inb_blk` `crcok` `stufferr` `pkteop` `bareeop` | 1 each | core | §5.8 block sources; packet flags (15.1) | `Engine` stub | W4-F |
| `pidreg` | 8 | core (MOV source 5), `Fifo` (PUSH PIDREG) | PIDREG | `Engine` stub | W4-F |
| `flag_set` `flag_clr` | 2, 2 | `Fifo` | engine hooks of UNDERRUN [0] / OVERRUN [1] (15.9.2) | 0 | W4-F |

Every core output and every block output is an output (`Unit_o`), among them the fetch request `ren`/`addr`
(15.1: the program-port multiplexer of isa §3.3.3 is not in the entry point; a bench feeds `dout` from its own
memory), `vout`/`voe`, the monitors, `met`, the FIFO heads and counts, `t`/`ps`/`tout`/`texp`, `fw_event`/`fw_code`/
`div_halt`, the configuration fields and the strobe `nco_restart` (read since step E1 by the unit's `Nco`), and since
step E1 the `Nco` outputs `tickp`, `tick`, `tick_u`, `tick_d`, `acc`. When a later package makes a stub real (W4-E NCO,
W4-F engine, W4-G VIS and OP decode), the block moves into the unit or the boundary and its env fields are replaced by
the block's own inputs; this table changes with it.

Port change of W4-E step E1 (written before the code, 2026-11-20): the D3 fields `tickp` and `tick_d` are removed and
`rephase`, `engine_owned` added; `init_hold` stays. Why: `tickp` and `tick_d` were environment inputs only because the
NCO was a stub outside the unit; the task of step E1 puts the real NCO into the unit, so they are now its outputs
(`u<n>_nco_tickp`, `u<n>_nco_tick_d`). They cannot stay as inputs: Hardcaml drops an input nothing reads, so an
ignored field would vanish as a port anyway, and reading it would mean a path that overrides the product NCO. The
`--scope D` bench (role 乙) must stop driving `env<n>_tickp`, `env<n>_tick_d` and drive `env<n>_rephase` =
`env<n>_engine_owned` = 0 (the chip's values until W4-F).

Port change of W4-E step E2 (written before the code, 2026-11-21; 15.12.5): the field `init_hold` is removed and
`op_mode`, `op_mode_val` added; `Unit_o` gains `mi` (Mode_init, ports `u<n>_mi_<field>`), `Variants.t` gains `mi`,
`create` gains `?hooks` (the ACCEPT hook, `hook<n>_accept`, `hook<n>_accept_err` ports of `circuit` on cores with
FOLLOW only), and `Timer.I`/`Nco.I` gain the inputs of 15.12.2-15.12.3. Why: INIT_HOLD is now the register of the INIT
block in core 0's unit, so as an input it would override the product logic (and an unread input vanishes). The
`--scope D` bench (role 乙) must stop driving `env<n>_init_hold` and drive `env<n>_op_mode` = `env<n>_op_mode_val` = 0
unless it switches MODE (then only while that core is HALTED, as W4-G will).

`Variants.t = { core; cfg; fifo; timer; div; nco; mi; wiring; shd }` (default `Variants.good`; `nco` since step E1, `mi`
since E2, `shd` since W6-B1: the `Shadow.Variant` of the shadow unit and its unit wiring, hw/rtl/shadow.ml) applies the
block variants of 15.8, 15.9.6 and 15.11.3 to all three units (the `Evt` variant follows `Core.Variant.evt core`), so
a bench can plant a V1 defect
(ruling 14). `Wiring` holds the planted wiring defects of the test (15.10.3), one line each, none dropping a port:
`dout_swapped` (cores 0 and 1 read each other's `dout`), `latched_swapped` (cores 0 and 2 exchange `latched`),
`env_swapped` (cores 1 and 2 exchange every env input except `dout` and `latched`), `host_evt_swapped` (the host
set and clear masks exchanged). `Core_units.elaborations` counts the calls of `create` in the process (test
instrumentation for 15.10.4; no logic).

#### 15.10.2 Port names of `Core_units.circuit`

One flattened scope, circuit name `protoemu_core_units`. Inputs: `clock`, `rst_sync_n`, `env<n>_<field>` for every
field of the table above (`env0_dout`, `env1_op_start`, `env2_latched`, ...), `host_evt_set`, `host_evt_clr`.
Outputs: `u<n>_<field>` for every `Core.O` field (`u0_ren`, `u0_addr`, `u0_pc`, `u0_vout`, `u0_retire`, `u0_met`,
...), `u<n>_cfg_<field>`, `u<n>_fifo_<field>`, `u<n>_tmr_<field>`, `u<n>_div_<field>`, `u<n>_nco_<field>` (since E1), `u<n>_mi_<field>` (since E2) for the block outputs, since W6-B1 on a core with a shadow
unit `u<n>_shd_<field>` for every `From_shadow` field (`Unit_o.named` prefixes `shd_`: the pin-event slot as
`u<n>_shd_pins_<f>` for f = `count`, `kind`, `vpin`, `expected`, `observed`, `err`, `code`, and `u<n>_shd_lrn_sample`;
hw/README-shadow.md sections 3 and 9 list the fields), the hook inputs `hook<n>_accept`, `hook<n>_accept_err` on cores with FOLLOW (since E2, 15.12.5), and
`evt_q` (= `chip_evt`). No port name starts with `core` or `chip_`, so MAPPING.md names resolve to the registers and
named wires only. Hardcaml drops an input that nothing reads: in the good circuit every input is read (15.10.3
checks it).

#### 15.10.3 Tests (`test/rtl/test_core_units.exe GROUP [VARIANT]`; output and exit codes as in section 9)

- `run`: `Core_units.circuit` with every env input driven by the test; a memory per core outside the circuit
  (DOUT(t+1) = `ren`(t) ? mem[`addr`(t)] : DOUT(t), powered up by seed, isa §3.3.2-3.3.3) feeds `env<n>_dout`. Each
  core gets its own program at its own address (0x10, 0x40, 0x70) and its own environment values: host write-config
  (SHIFT_CTL 5/6/7; T_CFG T_SRC = 1 on cores 0, 1; CORE_OPT HALT_ON_DIV on core 2), host push TX, host writes of TR
  and PC, START; the program probes VIS[0..3], CRCOK, STUFFERR, PKTEOP, BAREEOP with `JMP` (a per-core bit mask
  summed into X), waits on `WAIT TICK` for a one-cycle TICKP pulse at a per-core cycle, then PUSH X, PULL Y, LDI OSR,
  MOV X PIDREG, EVTS (1 << n), FAIL #(n+1) (`latched` = that core's `fw_event`, so only core 2 halts) and a timeout
  WAIT counted in ticks (`tick_d` = 1 on core 1 only). Then host pop RX, `flag_set`/FLAG_CLR/`flag_clr`, the host EVT
  pair, INIT_HOLD, STOP, STEP, RESET and host writes of X and Y, each on one core with the other two checked
  unchanged. Literal expected values from the isa text; the good circuit must have every input port. Two seeds.
  Since W4-E step E1 the ticks come from the unit's own NCO (15.11), with the same cycles as before: setup also
  writes NCO_PER_L = 44, 48, 37 cycles (·256) on cores 0, 1, 2, so the first tick after START in run cycle n falls in
  n + P (isa §7.3.2: t + ⌈(k+1)·P⌉ running cycles, the START cycle halted) and WAIT TICK retires in 45, 50, 40; host
  writes then restart core 0 in run cycle 45 (NCO_PER_H = 0xFF: no further tick in the run, so T in tick units holds)
  and core 1 in 50 (NCO_PER_L = 0: a tick in every running cycle from 51, the old `tick_d` = 1). Added checks: ACC of
  each core from the closed form (core 0: 256 per running cycle since its restart, also after STOP and STEP; core 1:
  0; core 2: frozen at 256·(50 − 37) after its halt), TICKP of core 1 set before and 0 after its RESET.
- `nco` (since W4-E step E1; 15.11.4): the NCO in the unit with real programs and host OPs, expected values from the
  closed forms of isa §7.3.2, §7.5.3 and the equation of §7.4.1.
- `boundary`: building `Chip.circuit Chip.Config.sim` calls `Core_units.create` exactly once, and the flattened chip
  holds exactly one register per name for `core<n>_pc`, `_x`, `_t`, `_txf_count`, `_cfg_0x00` (n = 0-2) and
  `chip_evt` (no second copy of a core built another way).
- Planted defects: `run` must FAIL with each `Wiring` variant (`dout_swapped`, `latched_swapped`, `env_swapped`,
  `host_evt_swapped`). `boundary` was red before `Stubs.Boundary` used the entry point (recorded run). `nco` must
  FAIL with each variant listed in 15.11.4.

Runner step `coreunits` of `test/rtl/in-image.sh`: `run` good PASS, each wiring variant FAIL, `boundary` PASS, `nco`
good PASS and each of its variants FAIL, usage errors rc 2.

#### 15.10.4 Chip use (`Stubs.Boundary.create`, interface unchanged)

The boundary builds the cores only through `Core_units.create`: per core, `dout` = `prog_sram_<n>`'s DOUT, the `Vis`
stub (from `rst_sync_n` and the external pins), the `Nco` stub and the `Engine` stub (their core-side inputs from the
unit's outputs through wires; the stubs read none of them) give the stub-owned fields, every OP, write-config, push,
pop, `latched` and flag-hook input is 0, and the host EVT pair is 0. Every output that joined the boundary sink in D2
joins it in the same order. Regenerated after the change (run d3r2-20261120002228, `docs/plans/w4-d/bm-runs.txt`),
`tt/src/protoemu_chip.v` is byte-identical to D2's (sha256 8c3db7f3...f721b): the chip netlist did not change.

Since W4-E step E1 the `Nco` stub is gone (the NCO is in the unit, 15.11); the `Engine` stub gives `rephase` and
`engine_owned` (unfoldable 0, 15.4) and reads the unit's `tick`, `tick_u` through wires; `init_hold` is 0. The sink
list is unchanged (the `Nco` outputs reach the sink through the core and the timer). The chip netlist changes: the
regenerated `tt/src/protoemu_chip.v` is committed with the RTL (V0).

### 15.11 W4-E step E1: the NCO (`hw/rtl/nco.ml`; written 2026-11-20 before the code)

Citations are isa.md at tag `s13-w4a`: §7.2 L6229-6252, §7.3.1 L6256-6276, §7.3.2 L6278-6311, §7.3.3 L6313-6334, §7.3.4
L6336-6347, §7.4.1 L6367-6402, §7.5.1-7.5.3 L6440-6503, §7.5.7-7.5.8 L6601-6621, §7.6 L6623-6642, §7.7 L6644-6665,
§6.11 L5178-5277, *Timing contract* §3.8.1-3.8.2 L1981-2014; rd RD-08, RD-10, RD-11, RD-13, RD-15, RD-30, RD-39,
RD-89; W4 plan 定3, 定4, 定5 ⑤. Step E1 builds the NCO, TICKP, the anchor of WAIT a = 1, the restart, the halt freeze
and the parameter `clkrec_tick` (section 2). INIT, the hold cycle, FOLLOW_EN and the FOLLOW correction are step E2
(15.11.6).

#### 15.11.1 Interface

```
Nco.create ?variant ?params ~index scope (i : Signal.t Nco.I.t) : Signal.t Nco.O.t
```

| input | bits | in the unit from | meaning |
|---|---|---|---|
| `clock`, `rst_sync_n` | 1, 1 | unit | R+C (section 3.2) |
| `op_reset` | 1 | env `op_reset` | per-core RESET OP: ACC and TICKP 0 at the next edge (isa §7.3.1 L6275) |
| `halted` | 1 | `Core.O.halted` | the core is HALTED in this cycle (run = 0; refetch, hold and the STOP cycle run) |
| `retire`, `dout`, `met` | 1, 16, 1 | `Core.O.retire`, env `dout`, `Core.O.met` | the retiring word and its condition result (15.1) |
| `nco_restart` | 1 | `Cfg_table.O.nco_restart` | a write to 0x02 or 0x03 in this cycle, host or CFGW, value-blind (isa §7.6) |
| `nco_per`, `nco_h` | 24, 24 | `Cfg_table` {`nco_per_h`[7:0], `nco_per_l`}, {`nco_h_h`[7:0], `nco_h_l`} | NCO_PER, H as held in this cycle |
| `clkrec_adv` | 4 | `Cfg_table.nco_ctl`[7:4] | CLKREC_ADV |
| `rephase` | 1 | env `rephase` (W4-F) | the engine's clock-recovery trigger of this cycle with its enables and receive mask (isa §6.11), computed from `tick_u`, never from `tick` (else a combinational loop) |
| `engine_owned` | 1 | env `engine_owned` (W4-F) | this cycle is an engine-owned slot (isa §7.3.4) |

| output | bits | meaning |
|---|---|---|
| `tickp` | 1 | register `core<n>_tickp` (TICKP; condition 0 of the core) |
| `tick` | 1 | tick(c) of isa §7.3.1 after every suppression: the tick event for the engine (B1, W4-F); named wire `core<n>_tick` |
| `tick_u` | 1 | the unsuppressed tick of isa §6.11 (case 5's tick in a cycle without restart, halt or anchor, also in a re-phase cycle): the engine's receive mask (W4-F); named wire `core<n>_tick_u` |
| `tick_d` | 1 | tick ∧ ¬`engine_owned`: sets TICKP, counts T; named wire `core<n>_tick_d` |
| `acc` | 25 | register `core<n>_acc` (ACC, two's complement) |

**Form (isa §7.3.3 "The RTL may use either form"): the ACC form.** `core<n>_acc` is 25 bits, R+C, reset 0 (no
complemented storage). The remaining-phase form would need R = 0x100 at chip reset (complemented storage, RD-41) and,
after a restart or a per-core reset, the next cycle's p (the NCO_PER value being written), which this block does not
see; the ACC form costs a p − h subtractor for the anchor instead. `tools/lockstep/MAPPING.md` rows `core<n>.ACC`
must therefore read `signed core<n>_acc` (its own note; role 乙). TICKP is `core<n>_tickp` (1 bit, R+C, reset 0).

#### 15.11.2 Equations (cycle c; first matching row wins)

```
p = max(nco_per, 0x100)        h = max(nco_h, 0x100)                         (24 bits each)
s      = sext26(ACC) + 256                     26 bits: the adder keeps its carry (§7.3.2 Interval)
t5     = s >= zext26(p)                         the sign bit of s - p
ACC*   = t5 ? s - p : s                         (bits 24:0; case 5)
WAIT(w), OUTB(w), INB(w), INBC(w): the fixed bits of the Encoding rows (legality is the core's: a trapping word does
  not retire)
anchor = retire & WAIT(dout) & a & met                    a = dout[4]; met path only, any m, a met POLL too (§7.5.1, RD-13)
cons   = retire & (WAIT(dout) & c == 0 & ~i & met | OUTB(dout) | INB(dout) | INBC(dout))     (§7.4.1, RD-13)
follow = 0                                                 FOLLOW_RTL 0 (plan 定3); the hook of step E2 (15.11.6)
rph    = rephase & ~halted & ~nco_restart & ~anchor & ~follow   (§7.5.8: a re-phase that loses has no effect)
tick_u = ~halted & ~nco_restart & ~anchor & t5
tick   = clkrec_tick = Suppress ? tick_u & ~rph : tick_u
tick_d = tick & ~engine_owned

ACC(c+1)   = 0                                       op_reset | nco_restart       (case 1, any run state, RD-11)
           = ACC                                     halted                       (case 2)
           = zext25(p) - zext25(h)                   anchor                       (case 3)
           = (FOLLOW value, step E2)                 follow                       (case 4, FOLLOW)
           = min(floor(p/2) + 256*clkrec_adv, p - 256)   rph                      (case 4, re-phase, §6.11)
           = ACC*                                    otherwise                    (case 5)
TICKP(c+1) = 0                                       op_reset | nco_restart | anchor
           = TICKP                                   halted
           = tick_d | (TICKP & ~cons)                otherwise    (m5: a consumer in c sees TICKP(c) only)
```

A tick in the cycle of a per-core RESET OP is left as the rule gives it: every state it could change (TICKP, T, the
engine) is reset at that edge (isa §3.14.7). The ACC range [p − 0xFFFFFF, p − 1] (§7.3.3) fits 25 bits; s and s − p
need 26.

#### 15.11.3 Planted defects (`Nco.Variant`, one line each, none dropping a port)

`short_adder` (s in 25 bits: the carry is lost), `no_per_clamp` (p = NCO_PER), `no_h_clamp` (h = H),
`counts_while_halted` (no case 2), `late_freeze` (case 2 from the registered `halted`: counts in the first halted cycle),
`anchor_keeps_tick` (the anchor does not suppress tick(d)), `anchor_keeps_tickp`, `restart_keeps_tickp` (the P0 spike),
`halt_beats_restart` (no restart while halted), `unmet_anchor` (a WAIT a = 1 also anchors on its timeout path),
`reset_keeps_acc` (op_reset leaves ACC), `same_cycle_consume` (TICKP(c+1) = (TICKP ∨ tick_d) ∧ ¬cons), `stalled_consumes`
(cons without retire), `inbc_keeps` (INBC does not consume), `engine_owned_delivered` (tick_d = tick),
`rephase_clears_tickp`, `rephase_beats_anchor`, `rephase_while_halted`, `rephase_no_min` (no min with p − 256),
`mask_tick_suppressed` (`tick_u` = `tick`). `Cfg_table.Variant` gains `restart_low_only` (only 0x02 restarts),
`restart_host_only` (CFGW does not restart) and `restart_on_change` (a write restarts only if it changes the value).
The parameter value other than the expected one (`clkrec_tick` Frozen for Suppress and the reverse) is the stated bad
implementation of case 4.

#### 15.11.4 Tests

`test/rtl/test_nco.exe GROUP MODE [VARIANT]` (output and exit codes as in section 9; MODE `suppress` or `frozen` is the
case-4 rule the reference uses and the `clkrec_tick` the circuit is built with; VARIANT a planted defect of 15.11.3 or
`other_mode` (built with the other `clkrec_tick`), which must FAIL). The circuit is `Nco.create` alone, every input a
port. Groups, each from the isa text with literal values:

| group | what | planted defects (each must FAIL in this group and in `random`) |
|---|---|---|
| `schedule` | restart and anchor schedules against the closed form x_k = d + ⌈H_e + k·P⌉ of §7.3.2 (NCO_PER and H 0, 0xFF, 0x100, 0x101, 0x180, fractional and integer P, H < P, H = P, H ≈ 3P with negative ACC, 0xFFFFFF with intervals 65535/65536); the count ⌊256·n/p⌋; halts shift ticks by their length | `short_adder`, `no_per_clamp`, `no_h_clamp` |
| `phase` | restart and anchor (tick(d) suppressed, TICKP cleared, ACC(d+1) = p − h), restart in a halted cycle (RD-11), anchor only on the met path, priorities restart > halt > anchor, per-core reset, the halt freeze from the first halted cycle (H-FREEZE minimal examples) | `counts_while_halted`, `late_freeze`, `anchor_keeps_tick`, `anchor_keeps_tickp`, `restart_keeps_tickp`, `halt_beats_restart`, `unmet_anchor`, `reset_keeps_acc` |
| `tickp` | the m5 table of *Timing contract* §3.8.2; consumers WAIT TICK (met, a met POLL), OUTB, INB, INBC; non-consumers (stalled, WAIT on its timeout path, WAIT !TICK, JMP and ASSERT on TICK, other words); `engine_owned` swallows the tick | `same_cycle_consume`, `stalled_consumes`, `inbc_keeps`, `engine_owned_delivered` |
| `rephase` | case 4 under MODE: ACC(d+1) = min(⌊p/2⌋ + 256·CLKREC_ADV, p − 256) for several p and CLKREC_ADV; tick(d) suppressed (Suppress) or not (Frozen); `tick_u` = case 5's tick; TICKP neither set (Suppress) nor cleared; a re-phase losing to a restart or an anchor, or in a halted cycle, has no effect | `rephase_clears_tickp`, `rephase_beats_anchor`, `rephase_while_halted`, `rephase_no_min`, `mask_tick_suppressed`, `other_mode` (both MODEs) |
| `random` | a per-cycle transcription of §7.3.1 and §7.4.1 (with §6.11 case 4 under MODE) against `tick`, `tick_u`, `tick_d`, `tickp`, `acc` in every cycle, biased random inputs (words with a consistent `met` for TICK conditions), two seeds | every variant above |

`test/rtl/test_core_units.exe nco [VARIANT]` (15.10.3): the NCO in the unit with programs and host OPs, default
parameters (Suppress). Core 0: host NCO_PER_L writes (P = 3.5) before START, then NCO_PER_H with its held value and
NCO_PER_L with its held value while running (both restart, isa §7.6), STOP (ACC, TICKP held from the first halted
cycle), an NCO_PER_L write while halted (ACC and TICKP 0), START (the refetch cycle counts). Core 1: CFGW restarts of
both halves (`LDI X; CFGW 0x02, X; LDI X; CFGW 0x03, X`). Core 2: ANCHOR with P = 4, H = 2.5 after stale ticks, then
`WAIT TICK` release cycles d + 4, 12, 20, 28, 32 with OUTB, INB and INBC consuming a pending tick in between and an
OUTB in the cycle of a tick (m5). Then `engine_owned` on core 1 (its `tick_d` 0, other cores unchanged) and `rephase`
on core 2 in a cycle of a case-5 tick (`tick` 0, `tick_u` 1, ACC(d+1) = 0x200, the next tick 2 cycles later). In every
cycle of groups `run` and `nco` each core's `tick`, `tick_u`, `tick_d`, TICKP and ACC are compared with the closed forms
(the test's `Nref`, driven by the stimulus and the core's observed halted, retire, met, DOUT, X, Y). Planted defects (must FAIL): `restart_low_only`,
`restart_host_only`, `restart_on_change`, `halt_beats_restart`, `late_freeze`, `anchor_keeps_tickp`,
`same_cycle_consume`, `inbc_keeps`, `engine_owned_delivered`, `mask_tick_suppressed`.

Runner step `nco` of `test/rtl/in-image.sh`: every group good PASS in both MODEs, every planted defect FAIL in its
group and in `random`, `other_mode` FAIL in `rephase` and `random` in both MODEs, usage errors rc 2; and `test_params`
checks that `Params.w4_w5.clkrec_tick` is `Suppress` and that both values validate.

#### 15.11.5 Unit and chip wiring

In `Core_units.unit_`: `Nco.create ~variant:v.nco ~params ~index` with `op_reset` = env, `halted`/`retire`/`met` from the
core's outputs (the existing feedback wires), `dout` = env, `nco_restart`, `nco_per`, `nco_h`, `clkrec_adv` from
`Cfg_table`, `rephase`/`engine_owned` = env; `Core.I.tickp` ← `tickp`, `Timer.I.tick_d` ← `tick_d`. The chip
(`Stubs.Boundary`) drives `rephase` = `engine_owned` = the `Engine` stub's unfoldable 0 (15.4) and `init_hold` = 0.

#### 15.11.6 Hook points for step E2 (INIT, hold cycles, FOLLOW)

- INIT anchor: the anchor term gains `init_anchor` (the INIT peer edge in cycle d, core0 only, INIT_RTL) and the anchor
  value uses h' = max((H − 0x300) mod 2^24, 0x100) when `init_anchor` (isa §7.5.6); TICKP is cleared as for a WAIT
  anchor. INIT_HOLD becomes the NCO's (or the INIT block's) output in place of env `init_hold`; hold cycles are
  running cycles.
- FOLLOW: `follow` (0 now) becomes the FOLLOW correction of *Shadow mode* §8.11.4 when FOLLOW_RTL ∧ SHD_PRESENT[n] ∧
  FOLLOW_EN and the shadow unit's ACCEPT (W6) fires: ACC(c+1) = min(max(ACC* − 256·err, min(ACC*, 0)), max(ACC*,
  p − 1)); the tick of that cycle is case 5's (not suppressed), and `rph` is already gated by `~follow` (FOLLOW wins,
  no re-phase, no suppression).

### 15.12 W4-E step E2: MODE, INIT and its hold, FOLLOW_EN and the FOLLOW correction (written 2026-11-21 before the code)

Citations are isa.md at tag `s13-w4a`: §4.19 L3446-3514 (INIT), §8.2.1-8.2.3 L6981-7040 (MODE, INIT_HOLD and the
operand registers, cores without shadow hardware), §8.11.3 L7682-7781 (INIT), §8.11.4 L7782-7804 (FOLLOW), §7.5.6
L6574-6600, §7.5.8 L6608-6622 (priority), §3.14.6 L2368 (halted core, refetch), §7.8.3 L6703 (timeout count); the E1
hooks of 15.11.6. "INIT on core n" means INIT_RTL ∧ SHD_PRESENT[n] (`Mode_init.has_init params ~index`), "FOLLOW on
core n" FOLLOW_RTL ∧ SHD_PRESENT[n] (`Cfg_table.has_follow`); both are generation-time: in the W4-W5 build INIT is on
core 0 only and FOLLOW nowhere (plan 定3).

What this step does not own: the switch-MODE OP decode (class 4, accepted only while HALTED, OP_REJ otherwise), the
shadow pin states it sets, F-PASSIVE output gating (W4-G, W6); ACCEPT and its err (the shadow unit, W6). MODE itself
is built here, on every core, because INIT reads it (§8.11.3 "In SHADOW on core0"); the unit takes an accepted switch
as an environment input. ACCEPT enters through a hook (15.12.5) that V1 drives directly.

#### 15.12.1 `Mode_init` (`hw/rtl/mode_init.ml`)

`Mode_init.create ?variant ?params ~index scope (i : Signal.t Mode_init.I.t) : Signal.t Mode_init.O.t`

- Inputs: `clock`, `rst_sync_n`, `op_reset`, `op_mode` (an accepted switch-MODE OP for core n in this cycle),
  `op_mode_val` (its new MODE, 1 = SHADOW), `halted`, `refetch`, `retire`, `tr` (Core.O), `dout`, `vis`, `vis_prev`
  (env), `texp` (Timer.O). `refetch` is read only by the planted defect `no_refetch_run`.
- Registers (R+C, reset 0): `core<n>_mode` on every core, MODE(c+1) = `op_mode` ? `op_mode_val` : MODE (the per-core
  reset keeps it: §8.2.1 "switch-MODE OP only"; chip reset gives DRIVE). On a core with INIT: `core<n>_init_hold`,
  `core<n>_init_hold_o`, `_p`, `_v` (2 bits), `_tr0` (MAPPING.md names, n = 0).
- Equations, cycle c, on a core with INIT (elsewhere every INIT output is 0 and no INIT register exists):

```
ini   = retire ∧ INIT(dout) ∧ MODE                  INIT retires in SHADOW (o, p, v = DOUT[3], [2], [1:0])
runs  = INIT_HOLD ∧ ¬halted                         hold cycles and the refetch cycle (§3.14.6, §8.11.3)
edge  = runs ∧ VIS[V] = P ∧ VIS_PREV[V] ≠ P         the peer edge (EDGE rule of WAIT)
tmo   = runs ∧ O ∧ (TR0 ∨ texp)                     the TR timeout, counted as WAIT m = 01 from c+1
fin   = edge ∨ tmo                                  the hold ends in this cycle (d)
INIT_HOLD(c+1)      = (op_reset ∨ op_mode) ? 0 : ini ? 1 : fin ? 0 : INIT_HOLD
O, P, V, TR0 (c+1)  = (op_reset ∨ op_mode) ? 0 : ini ? (o, p, v, o ∧ TR = 0) : fin ? 0 : unchanged     (V2 fix round 1)
init_anchor = edge;  t_load = ini ∧ o ∧ TR ≠ 0;  t_count = runs ∧ O ∧ ¬TR0 ∧ ¬fin;  tout_wr = fin ∧ O;  tout_val = ¬edge
```

- Outputs (`Mode_init.O`): `mode`, `init_hold` (to `Core.I.init_hold`), `init_o`, `init_p`, `init_v`, `init_tr0`,
  `init_anchor` (to the `Nco`; also W6's iend), `t_load`, `t_count`, `tout_wr`, `tout_val` (to the `Timer`).
- Readings (reported in STATUS): (1) withdrawn in the V2 fix round 1 (2026-11-21, docs/plans/w4-g/STATUS.txt): the
  operand registers are cleared with INIT_HOLD at every hold end (edge d+1), as §8.2.1 L6994 says ("INIT, at its retire
  edge; cleared with INIT_HOLD") together with §8.11.3 L7717 ("INIT_HOLD is cleared ... at edge d+1"); §8.11.3 L7696
  names three further events that clear both, not the only ones. (The E2 text read "cleared with INIT_HOLD" as "by the
  events of L7696 only" and kept them at the hold end; the W4 chip V2 round 1 found 23 INIT stimuli in mismatch on
  exactly that.) (2) An INIT retiring in a cycle with
  `op_reset` leaves no hold (the reset clears). (3) A STOP OP or a divergence halt in d does not stop INIT's end-of-hold
  effects (§8.11.3): `halted` is 0 in d, so nothing here depends on them.

#### 15.12.2 `Timer` additions (15.9.3)

`Timer.I` gains `init_load`, `init_count`, `init_tout_wr`, `init_tout` (Mode_init's `t_load`, `t_count`, `tout_wr`,
`tout_val`; 0 on a core without INIT and in the harness of 15.9.6, which has no INIT):

```
T(c+1)    = op_reset ? 0 : init_load ? TR : (book ∨ init_count) ? t_stall : T
PS(c+1)   = (op_reset ∨ tcfg_wr ∨ init_load) ? 0 : (book ∨ init_count) ? ps_stall : PS
TOUT(c+1) = op_reset ? 0 : tout_wr ? ¬met : init_tout_wr ? init_tout : TOUT
```

A hold cycle has `issue` = 0, so `t_stall`/`ps_stall` count from T_eff = T, PS_eff = PS as in a WAIT stall cycle and
`texp` is the non-issue expire(c) of §7.8.3; cycle d writes neither (¬fin in `t_count`). INIT's retire cycle c loads
T(c+1) = TR, PS(c+1) = 0 when o = 1 and TR ≥ 1, the values of a WAIT's issue cycle; with TR = 0 both are left. A T_CFG
write during the hold clears PS as in §7.8.3 (the existing override).

#### 15.12.3 `Nco` additions (15.11)

`Nco.I` gains `init_anchor` (Mode_init) and `follow_en` (`Cfg_table` `nco_ctl`[1]), `mode` (Mode_init), `accept`,
`accept_err` (9 bits two's complement; the hook). The last four are read only on a core with FOLLOW (the FOLLOW logic is
not generated elsewhere), `init_anchor` only on a core with INIT. Input contract: `init_anchor` = 1 only in a running
cycle (Mode_init's `runs`). With h_a the anchor offset:

```
anchor = (a WAIT with a = 1 retiring on its met path) ∨ init_anchor
h_a    = init_anchor ? max((H − 0x000300) mod 2^24, 0x000100) : max(H, 0x000100)     (H as held in d, §7.5.6)
follow = follow_en ∧ mode ∧ accept                                                    (0 on a core without FOLLOW)
ACC'   = 0 (op_reset | restart) / ACC (halted) / p − h_a (anchor) /
         min(max(ACC* − 256·err, min(ACC*, 0)), max(ACC*, p − 1)) (follow; 27-bit two's complement) /
         re-phase value (rph) / ACC*
```

`rph`, `tick_unsup` and `tickp_clear` keep their E1 form with the wider `anchor`: the INIT anchor clears TICKP and
suppresses tick(d); FOLLOW wins over a re-phase (`rph` has ¬follow) and its cycle's tick is case 5's, not suppressed.
Q72 reading (no rd entry; reported for the main session): an ACCEPT with err = 0 is a FOLLOW correction too, so it
wins over a re-phase in its cycle (ACC(c+1) = ACC*, the tick of c not suppressed): §8.11.4 "Every ACCEPT … with an
err" names the ACCEPT kinds, not err ≠ 0, and §7.5.8 lets the first matching rule win. MODE gates FOLLOW as §8.11.4
"FOLLOW_EN = 1 on core0 in SHADOW" says, although the shadow unit gives no ACCEPT in DRIVE anyway.

#### 15.12.4 Planted defects (one line each)

`Mode_init.Variant` (group `init` of test_core_units): `init_in_drive` (`ini` without MODE), `edge_is_level` (edge =
VIS[V] = P), `timeout_beats_edge` (both in d: TOUT ← 1, no anchor), `runs_while_halted` (runs = INIT_HOLD),
`no_refetch_run` (runs also needs ¬refetch), `tr0_live` (TR0 read as TR = 0 in every cycle), `mode_switch_keeps`
(`op_mode` does not clear), `reset_keeps` (`op_reset` does not clear INIT_HOLD and the operands), `count_in_d`
(`t_count` without ¬fin), `tout_without_o` (`tout_wr` = fin), `load_on_tr0` (`t_load` = ini ∧ o), `anchor_on_timeout`
(`init_anchor` = fin), `hold_end_keeps` (the hold end does not clear O, P, V, TR0: the E2 implementation; V2 fix
round 1).

`Nco.Variant` additions: `init_uses_h` (h_a = h), `init_saturates` (H − 0x300 floors at 0 instead of wrapping),
`init_no_clamp` (no max with 0x100), `init_clamp_first` (max(H, 0x100) − 0x300), `init_keeps_tickp`, `init_keeps_tick`
(groups `init`); `follow_beats_anchor`, `rephase_beats_follow`, `follow_while_halted` (the FOLLOW row above the halt
row), `follow_suppresses_tick`, `follow_no_lo_clamp`, `follow_no_hi_clamp`, `follow_hi_p` (upper bound max(ACC*, p)),
`follow_err_sign` (ACC* + 256·err), `follow_unsigned_err`, `follow_on_acc` (the correction from ACC, not ACC*),
`follow_ignores_en`, `follow_ignores_mode`, `follow_needs_err` (no FOLLOW when err = 0: the Q72 reading reversed),
`follow_without_rtl` (the FOLLOW logic built also when FOLLOW_RTL = 0) (group `follow`; the last in group `init`).

#### 15.12.5 Unit and chip wiring (15.10; port change of E2)

- `Core_units.Env`: `init_hold` is removed (INIT_HOLD is now Mode_init's register; a path from the environment would
  override it, and Hardcaml would drop the unread port anyway); `op_mode`, `op_mode_val` are added (owner W4-G OP
  decode; the chip drives 0).
- `Unit_o` gains `mi : Mode_init.O.t` (ports `u<n>_mi_<field>`); `Variants.t` gains `mi : Mode_init.Variant.t`.
- `Core_units.create ?hooks`: `Core_units.Hook.t = { accept; accept_err (9) }`, a list of three (default 0 each); only a
  core with FOLLOW reads its element. `Core_units.circuit` has the input ports `hook<n>_accept`, `hook<n>_accept_err`
  for the cores with FOLLOW only (none in the W4-W5 build).
- In `unit_`: `Mode_init` takes `op_reset`, `op_mode`, `op_mode_val`, `dout`, `vis`, `vis_prev` from env, `halted`,
  `refetch`, `retire`, `tr` from the core, `texp` from the Timer; its `init_hold` goes to `Core.I.init_hold`,
  `init_anchor` and `mode` to the `Nco`, the four timer strobes to the `Timer`; `Cfg_table` `nco_ctl`[1] to the Nco's
  `follow_en`; the hook to `accept`, `accept_err`.
- Chip (`Stubs.Boundary`): `op_mode` = `op_mode_val` = 0 until W4-G; on a core with FOLLOW the hook is a new
  `Core_stubs.Shadow` stub's unfoldable 0 (the 15.4 pattern), so a FOLLOW_RTL 1 build keeps its FOLLOW logic; every
  `Mode_init` output joins the boundary sink after the D2 list (MODE exists on every core, §8.2.3). The chip netlist
  changes: `tt/src/protoemu_chip.v` is regenerated and committed with the RTL (V0).
- `gen.exe test DIR` also writes `measure/protoemu_chip_follow1.v` (the synthesis configuration with FOLLOW_RTL 1):
  a measure-only build, never committed to `tt/src`; the runner's step `chip` checks it (spies and IHP models PASS).

#### 15.12.6 Tests

- `test_nco.exe init MODE [VARIANT]` (default build): INIT anchors with literal ACC(d+1) = p − h' for H = 0x700,
  0x400, 0x380 (h' clamped to 0x100), 0x300, 0x2FF, 0x50 and 0 (wrapped), P = 4.0 and 2.5; the tick schedule
  d + ⌈(h' + k·p)/256⌉; tick(d) suppressed, TICKP cleared; restart beats it, a re-phase loses to it; the default build
  reads no FOLLOW input; then random cycles with INIT anchors against the extended per-cycle transcription.
  Planted defects: the six `init_*` and `follow_without_rtl`.
- `test_nco.exe follow MODE [VARIANT]` (FOLLOW_RTL 1 build, index 0): literal corrections after a restart and after an
  anchor with H > P (negative ACC*), both clamps, err = ±1, ±4, 255, −256, err = 0 with a re-phase in the same cycle
  (Q72), FOLLOW in a cycle with a case-5 tick, anchor and restart beat FOLLOW, a halted cycle freezes, FOLLOW_EN = 0 or
  MODE = 0 leave the re-phase acting; the next tick d + ⌈(p − ACC(d+1))/256⌉; then random cycles. Planted defects:
  every `follow_*` except `follow_without_rtl`, and `other_mode`.
- `test_core_units.exe init [VARIANT]`: core 0 with programs and env OPs: INIT in DRIVE (1-cycle no-op, TOUT and T
  unchanged); a switch to SHADOW while halted (MODE of core 0 only); INIT vp1, HIGH: hold cycles (REN 0, no retire, no
  trap), a held level, an edge on another vpin and an edge to the other level do not end it, the edge does (I1 issues in
  d+1; ACC(d+1) = p − h', TICKP 0, the operands O, P, V, TR0 cleared at d+1 with INIT_HOLD: V2 fix round 1, checked
  at every hold end below); INIT vp0, LOW, TR with TR = 5 in clock units (the timeout in c + 5,
  T(c+1) = 5 counting down, TOUT 1, no anchor) and TR = 2 in tick units; TR = 0 (one hold cycle, T and PS unchanged);
  edge and timeout in one cycle (edge wins); STOP during the hold (frozen; an edge while halted does not end it), START
  and an edge in the refetch cycle (d = refetch, I1 issues in d+1); an edge in a STOP cycle (INIT's effects still
  happen, I1 abandoned, refetched without hold); INIT by STEP with TR0; per-core RESET and a MODE switch during a hold
  (cleared); core 1 in SHADOW executes INIT as a 1-cycle no-op. Every cycle compares core 0's `mi` outputs with a
  transcription of 15.12.1 driven by the stimulus and the observed core and timer outputs, and the NCOs with `Nref`
  (INIT anchor with h'). Planted defects: every `Mode_init` variant, `init_uses_h`, `init_keeps_tickp`.
- `test_core_units.exe follow [VARIANT]` (FOLLOW_RTL 1 circuit; `hook0_*` driven): FOLLOW_EN through NCO_CTL bit 1
  (NCO_CTL = 0x01 does not enable it), MODE through env; ACC after an ACCEPT from the formula with literal values; the
  default circuit has no hook ports. Planted defects: `follow_ignores_en`, `follow_ignores_mode`, `follow_err_sign`.
- Group `run`: the D3 block that drove env `init_hold` on core 1 is replaced (the port is gone; the hold-cycle checks
  move to group `init` on core 0 with a real INIT): core 1 is switched to SHADOW at setup (MODE 1, the other cores
  DRIVE), keeps it over its per-core RESET, and cores 1 and 2 never hold.
- `test_core_unit.exe`: the Timer's four INIT inputs are 0. Runner: step `nco` adds groups `init`, `follow`; step
  `coreunits` adds `init`, `follow` with their defects; step `chip` adds `follow1`.

## 16. W4-G: the chip boundary (written 2026-11-21 before the code, step G1)

W4 plan row W4-G. Citations are isa.md at tag `s13-w4a` by section (§2.15 configuration maps, §3.3.3 program port,
§3.11 readback, §3.13 reset and scrub, §9.5-9.10 crossbar, pads, open-drain, LISTEN, rejections, A.6.6 WEVT, A.7, A.8
OP bus), tape.md §2 (boundary, M, mask, OP), the rd entries RD-35, RD-36, RD-38, RD-40, RD-41, RD-71, RD-72, RD-76,
RD-83, and main-session ruling 15 (`docs/plans/2026-11-19-w4-progress.md`: the macro-side port names). This section
is the contract of the whole package: 16.1-16.5 fix what step G2 inherits, 16.6-16.8 are step G1's wiring, tests and
readings. Package directory `docs/plans/w4-g/`.

### 16.1 Split into G1 and G2

| step | content | boundary interface during the step |
|---|---|---|
| G1 | the crossbar and the pad equations (unreachable codes give 0, RD-35); the λ = 3 readback rbv1/rbv2/rbe1/rbe2 and the mask; VIS, VIS_PREV and the per-core INSEL selection; LISTEN; the chip configuration table (OSEL_UO_A/B/C, OSEL_UIO_A/B, LISTEN_CTL) and the combinational write-config judge (16.2.2); the cycle counter; the host EVT pair of a write-events OP (16.2.5); the macro-side port names `prog<n>_*` (16.2.6) | unchanged (sections 4, 15.6): in `clock`, `rst_sync_n`, `ext[13]`, `trace[4]`, `frame`; out `uo_out_lo[7]`, `uio_out[8]`, `uio_oe[8]`. The harness instantiates `Stubs.Boundary`, so every G1 commit keeps its interface |
| G2 | the OP decode (the whole A.8 table, the A.7 rejections through the judge of 16.2.2, OP_REJ, the scrub gate), driving every env input of 16.5 owned by W4-G and the chip table's write port; the scrub (9-bit address, RD-71) and the program-port multiplexer of isa §3.3.3 on `prog<n>_*`; the divergence latch, its counter, TP0/TP1, ATTN and TRIG_OUT; the W6 hooks, tied off; the recorder's read-only exports; the final boundary module replacing `Stubs.Boundary`; in `chip.ml` the M former and the TRACE/FRAME leg | final (16.3) |

What G1 leaves unchanged at the pins: no OP reaches the boundary before G2, so every select keeps its reset value
const 0, and every boundary-driven pad stays 0 in every cycle (section 4 still holds, now through the pad equations
of the crossbar and not through the sink); the program macros stay idle (section 8 unchanged).

### 16.2 Modules

#### 16.2.1 `Chip_cfg` (`hw/rtl/chip_cfg.ml`): the chip configuration table (G1)

```
Chip_cfg.create ?variant scope (i : Signal.t Chip_cfg.I.t) : Signal.t Chip_cfg.O.t
  I = { clock; rst_sync_n; wr : 1 (an accepted write-config OP to the chip unit, unit 3); a : 6; data : 16 }
  O = { osel_uo : 35 (the select of uo_out[k] in [5k+4:5k], k = 0..6);
        osel_uio : 32 (the select of uio[j] in [4j+3:4j], j = 0..7); listen_en : 1 }
Chip_cfg.circuit ?variant () : Circuit.t      (every input and output a port; for test/rtl)
```

- Registers (R+C, isa §9.10, RD-83), named as `tools/lockstep/MAPPING.md` expects: `chip_osel_uo_<k>` (5 bits,
  k = 0..6) and `chip_osel_uio_<j>` (4 bits, j = 0..7), reset 0 (const 0); LISTEN_EN, reset 1, stored complemented
  (isa §2.15.1, RD-41, `Rst.reg_init`): flip-flop `chip_listen_en_cpl`, logical value `chip_listen_en`.
- A write (wr = 1) in cycle t takes effect from t+1 (§2.15.2): a = 0x00 loads `uo_out[0]`, `[1]`, `[2]` from
  data[4:0], [9:5], [14:10]; 0x01 loads `uo_out[3..5]` the same way; 0x02 loads `uo_out[6]` from data[4:0]; 0x03
  loads `uio[j]` (j = 0..3) from data[4j+3:4j]; 0x04 loads `uio[4..7]` the same way; 0x05 loads LISTEN_EN from
  data[0]. Reserved bits have no storage (§2.15.1): data[15] of 0x00/0x01, data[15:5] of 0x02, data[15:1] of 0x05.
  Any other a stores nothing (the judge rejects it, so the OP decode never asserts wr for it).
- Each register is d = (write of its field) ? new : q, with no register enable (`Cyclesim.Reg` pokes then work,
  lessons W4 2026-11-19).

#### 16.2.2 `Chip_cfg.reject`: the write-config judge (G1 builds and tests it; G2 wires it)

```
Chip_cfg.reject ?variant (p : Params.t) ~unit ~a ~data ~osel_uo ~vpin_od : Signal.t   (1 bit, combinational)
  unit : 2 (0-2 core n, 3 chip)   a : 6   data : 16       (the OP's {unit, a} and value, A.8 type 1)
  osel_uo : 35 (as held, Chip_cfg.O)   vpin_od : 12 (bit 4n+i = OD[i] of core n as held, Cfg_table vpin_od[3:0])
```

1 iff the write is rejected by a rule of the configuration maps (isa §2.15.1, §2.15.3, §2.15.4, §9.7, §9.10, A.7);
a rejected write changes nothing (no partial writes, §9.10):

| unit, a | rejected when |
|---|---|
| chip, 0x00 or 0x01 | any of the three fields (data[4:0], [9:5], [14:10]) is 20-31, or is a vpin code s = 1..12 whose vpin (n, i) = ((s-1)/4, (s-1) mod 4) has OD = 1 (rejection 1 of §9.7) |
| chip, 0x02 | data[4:0] is 20-31 or selects a vpin with OD = 1 (data[15:5] are reserved: not judged) |
| chip, 0x03 or 0x04 | any of the four fields is 15 |
| chip, 0x05 | never |
| chip, 0x06-0x3F | always (unused address) |
| core n, any a | `Cfg_table.stored_mask p ~index:n a` = None: an unused address, or SHADOW_A/SHADOW_EL (0x18, 0x19) on a core without a shadow unit (§2.15.1, §2.15.3) |
| core n, 0x11 VPIN_IN | any INSEL field is 13-15 |
| core n, 0x12 VPIN_OD | some i has data[i] = 1 and some `uo_out` select (as held) equals 1 + 4n + i (rejection 2 of §9.7; RD-36: judged on the value written, whatever OD[i] held before) |
| core n, 0x13 BE_PINS | data[5] (PKT_MODE) = 1 on a core without packet hardware (PKT_HW bit n = 0; §2.15.3) |

Not in the judge, because they belong to the OP decode (G2): A.8 row 5 (addr[7:6] ≠ 00) and the scrub gate (every OP
ignored, OP_REJ included). G2 accepts a write-config OP iff valid ∧ type = 1 ∧ addr[7:6] = 0 ∧ ¬reject ∧ scrub not
active; it routes an accepted chip write to `Chip_cfg` (wr, a = addr[5:0], data) and a core write to env `wcfg`,
`wcfg_addr`, `wcfg_data` of core n; it sets OP_REJ iff valid ∧ type = 1 ∧ scrub not active ∧ (addr[7:6] ≠ 0 ∨ reject).

#### 16.2.3 `Crossbar` (`hw/rtl/crossbar.ml`): pads, readback, VIS, VIS_PREV, INSEL, LISTEN (G1)

```
Crossbar.create ?variant scope (i : Signal.t Crossbar.I.t) : Signal.t Crossbar.O.t
  I = { clock; rst_sync_n;
        m : 13              the boundary input: V in G1 (chip.ml passes the pins), M from G2 on (RD-40);
                            VIS is the same for both (VIS ignores m where the mask is 1, and M = V elsewhere)
        listen_en : 1; osel_uo : 35; osel_uio : 32       (Chip_cfg.O)
        vout : 12; voe : 12  (bit 4n+i: the out / oe latch of vpin i of core n, registers core<n>_out, core<n>_oe)
        od : 12              (bit 4n+i: VPIN_OD[i] of core n as held)
        shadow : 3           (bit n: MODE[n] = SHADOW, register core<n>_mode; DRV(n) = NOT shadow[n])
        insel : 48           ([16n+15:16n]: VPIN_IN of core n as held; INSEL_v of core n in [16n+4v+3:16n+4v])
        attn : 1; trig_out : 1 }
  O = { uo_out_lo : 7; uio_out : 8; uio_oe : 8;
        mask : 8             (= chip_rbe2; exported read-only from G2 on, M = V AND NOT (mask << 5) outside)
        vis : 12; vis_prev : 12  (bit 4n+v: vis[v] / vis_prev[v] of core n, to Core_units env)
        listen : 1 }         (LISTEN, for CHIP_STAT.LISTEN of A.9 in G2)
Crossbar.circuit ?variant () : Circuit.t      (every input and output a port; for test/rtl)
```

Per cycle c, all quantities of cycle c (isa §9.6, §9.8, §3.11.1):

- LISTEN = listen_en ∧ m[4] (wire `chip_listen`; RD-40: M[4] = V[4]).
- For the vpin of code s = 1 + 4n + i: out, oe, OD = od[4n+i]; eoe = OD ? oe ∧ ¬out : oe; gate = ¬shadow[n] ∧ ¬LISTEN.
- `uio[j]`, s = select j: s = 0: oe 0, out 0; vpin, OD = 0: oe = eoe ∧ gate, out = out; vpin, OD = 1: oe = eoe ∧
  gate, out = 0; 13: oe = ¬LISTEN, out = ATTN; 14: oe = ¬LISTEN, out = TRIG_OUT; 15: oe 0, out 0 (RD-35).
- `uo_out[k]`, s = select k: 0: 0; vpin, OD = 0: out ∧ oe ∧ gate; vpin, OD = 1: 0; 13: ATTN; 14: TRIG_OUT (not
  gated); 15-19: 0 (the boundary's value; the TRACE/FRAME leg is outside, §9.5 rule 1); 20-31: 0 (RD-35).
- sd_j = uio_oe[j] ∧ ¬(s_j is a vpin with OD = 1) (wire `chip_sd`); po_j = uio_out[j].
- Registers (R+C, reset 0; bit j = `uio[j]`): `chip_rbv1` ← po, `chip_rbv2` ← rbv1, `chip_rbe1` ← sd, `chip_rbe2` ←
  rbe1, every cycle.
- VIS (wire `chip_vis`, 13 bits): VIS[i] = m[i] for i < 5; VIS[5+j] = rbe2[j] ? rbv2[j] : m[5+j].
- `chip_vis_prev` (13 bits, R+C, reset 0) ← VIS every cycle, halted or not (§3.12.3).
- vis[4n+v] = VIS[INSEL_v of core n], vis_prev[4n+v] = VIS_PREV[INSEL_v of core n], both 0 for INSEL 13-15 (RD-35;
  the judge keeps those codes out of VPIN_IN).
- Cone (isa §9.9 "Readback outside the cone"): the pads read only the selects, vout, voe, od, shadow, listen_en, m[4],
  attn and trig_out; no register between the crossbar and the pads; rbv, rbe, VIS and VIS_PREV never reach a pad.

#### 16.2.4 `Cycle_counter` (`hw/rtl/cycle_counter.ml`; G1)

`Cycle_counter.create ?variant scope ~clock ~rst_sync_n : Signal.t`: register `chip_cycle`, 32 bits, R+C, reset 0;
CNT(c+1) = CNT(c) + 1 mod 2^32 in every cycle. So CNT = 0 in the reset-release cycle R and CNT(R+k) = k mod 2^32
(isa §2.17, §3.13, n = k − R of §3.1). `Cycle_counter.circuit ?variant ()` for test/rtl.

#### 16.2.5 Chip EVT: the host pair (`hw/rtl/evt.ml`; G1 closes 15.5)

`Evt.host_pair ?variant ~accepted ~data () : Signal.t * Signal.t` = (set, clr) = accepted ? (data[7:0], data[15:8]) :
(0, 0) (A.8 type 5 data = {clear[7:0], set[7:0]}; A.6.6). G2 passes them as `~host_evt_set`, `~host_evt_clr` of
`Core_units.create`; accepted = valid ∧ type = 5 ∧ addr = 0 ∧ data ≠ 0 ∧ scrub not active (A.8 row 7 rejects the rest).
Set beats clear (15.5), also inside one write-events OP: data = 0x0101 sets bit 0. Same-cycle firmware EVTS/EVTC
merge in `Evt.create` as before.

#### 16.2.6 Program-port names (G1; main-session ruling 15)

The macro side of each program SRAM's port is a set of named wires inside the boundary: `prog<n>_men`, `prog<n>_wen`,
`prog<n>_ren` (1 bit each), `prog<n>_addr` (8), `prog<n>_din` (16), n = 0..2, feeding `prog_sram_<n>`'s MEN, WEN, REN,
ADDR, DIN. `core<n>_ren` and `core<n>_addr` stay the core's request (15.1). In G1 the wires carry the idle values of
section 8 (all 0); G2 drives them from the program-port multiplexer of isa §3.3.3 (rst_sync asserted: MEN = WEN = REN
= 0; scrub cycle R+a: MEN = WEN = 1, REN = 0, ADDR = a, DIN = 0; otherwise MEN = 1, WEN = wprog, REN = the core's ren
(0 while halted), ADDR = wprog ? the write address : the core's addr, DIN = the program word). The record macro's
port is the recorder's (W4-H) and gets no such names.

### 16.3 The boundary and the chip ports after W4-G (G2 builds this)

Boundary ports (tape L388, RD-72: the input ports are only M, OP, clk and rst_sync; everything else is a read-only
output):

| direction | name | bits | meaning |
|---|---|---|---|
| in | `clock`, `rst_sync_n` | 1, 1 | clk; the synchronised reset (active low) |
| in | `ext` | 13 | M (isa §1.5, tape §2.3); the name stays so that the MAPPING row `input M ext` stays |
| in | `op_valid`, `op_type`, `op_addr`, `op_data` | 1, 3, 10, 16 | the OP bus (A.8) |
| out | `uo_out_lo`, `uio_out`, `uio_oe` | 7, 8, 8 | the pads (16.2.3); `uo_out_lo[k]` is the boundary's 0 while its select is 15-19 |
| out | `mask` | 8 | chip_rbe2, to the M former |
| out | `cnt` | 32 | chip_cycle (recorder: checkpoints, RESET and ARM records) |
| out | `osel_uo` | 35 | the `uo_out` selects (TRACE/FRAME leg, mapping interlock) |
| out | `pc` | 24 | PC0..PC2 (core<n>_pc, bits [8n+7:8n]) |
| out | `ran`, `busy` | 3, 1 | RAN[2:0] (A.9), BUSY = scrub active |
| out | read-map fields | – | the A.9 fields host_if (W4-H) reads, among them `chip_param`, `chip_param2` (16 each, the constants `Params.param_word`, `param2_word`), named so that the MAPPING rows `PARAM node chip_param`, `PARAM2 node chip_param2` resolve on the boundary circuit |

`trace` and `frame` are no longer boundary inputs. `chip.ml` (G2) forms, outside the boundary: ext = M = V ∧ ¬(mask
<< 5) with V = {uio_in[7:0], ui_in[4:0]} (W4-H inserts the input synchronisers before it); `uo_out[k]` =
`uo_out_lo[k]` ∨ leg_k, where leg_k = FRAME if osel_uo_k = 15, TRACE[s−16] if 16 ≤ s ≤ 19, else 0, reading `osel_uo`
(tape §2.1 R-d; FRAME = TRACE = 0 in W4-W5, RD-38; the recorder's outputs); `uo_out[7]` = MISO as now.

The chip's ports after W4-G are unchanged: `protoemu_chip` has `clk`, `rst_n`, `ui_in[7:0]`, `uio_in[7:0]` in and
`uo_out[7:0]`, `uio_out[7:0]`, `uio_oe[7:0]` out (isa §9.2, section 4); the wrapper is unchanged.

G2's other state, under the MAPPING names: OP_REJ `chip_op_rej` (sticky; cleared by write-register unit 3 index 0,
ERR_CLR bit 0); the scrub controller, which resets into "active, address 0" (RD-83): SCRUB.ACTIVE has reset value 1,
so its flip-flop is stored complemented (RD-41), and SCRUB.ADDR `chip_scrub_addr` is 9 bits, 0 at R, +1 per scrub
cycle, holding 256 after the scrub (RD-71); the latch `chip_latch_kind`, `_cycle`, `_core`, `_pc`, `_vpin`,
`_expected`, `_observed`, `_err`, `_code`, `chip_divcnt`, `chip_tp0`, `chip_tp1`; the W6 hooks of
`docs/plans/2026-11-19-w4-understand-spec/07s-ch8-tape-hooks.md` §5, defined and tied to "nothing".

### 16.4 Names the harness reads (`tools/lockstep/MAPPING.md`)

Rows whose RTL name W4-G creates, and when:

| MAPPING row(s) | RTL name | from |
|---|---|---|
| `OSEL_UO.k`, `OSEL_UIO.j`, `LISTEN_EN cpl chip_listen_en_cpl 0x1` | registers `chip_osel_uo_<k>`, `chip_osel_uio_<j>`, `chip_listen_en_cpl` | G1 |
| `RBV1`, `RBV2`, `RBE1`, `RBE2`, `VIS_PREV`, `CYCLE` | registers `chip_rbv1`, `chip_rbv2`, `chip_rbe1`, `chip_rbe2`, `chip_vis_prev`, `chip_cycle` | G1 |
| `EVT` | `chip_evt` (since D1; the host pair from G2) | D1 |
| `pad.uo_out`, `pad.uio_out`, `pad.uio_oe` | boundary outputs `uo_out_lo`, `uio_out`, `uio_oe` (unchanged names) | W4-A |
| `port.<n>.MEN/WEN/REN/ADDR/DIN` | wires `prog<n>_men`, `_wen`, `_ren`, `_addr`, `_din` | G1 (values from G2) |
| `input OP op_valid op_type op_addr op_data` | boundary inputs | G2 |
| `OP_REJ`, `SCRUB.ADDR`, `LATCH.*`, `DIVCNT`, `TP0`, `TP1`, `PARAM`, `PARAM2` | 16.3 | G2 |

MAPPING rows that need a new or changed RTL name (the harness owner edits MAPPING.md; W4-G does not):

1. `port.<n>.MEN` … `port.<n>.DIN` (15 rows) and the naming-convention line "program-SRAM port: `core<n>_men` …":
   `core<n>_men`, `_wen`, `_ren`, `_addr`, `_din` → `prog<n>_men`, `_wen`, `_ren`, `_addr`, `_din` (from G1; ruling
   15: `core<n>_ren`, `core<n>_addr` are the core's request ports).
2. `input const0 trace frame`: removed from G2 on (the boundary has no TRACE/FRAME input, RD-72; RD-38 holds outside).
3. `SCRUB.ACTIVE node chip_scrub_active` → `SCRUB.ACTIVE cpl chip_scrub_active_cpl 0x1` (G2: reset value 1, RD-83,
   stored complemented, RD-41), unless G2 records another reading.
4. The section-3 sentence "the OP ports `op_valid` … do not exist yet (W4-G)": they exist from G2 on.

No other row changes: `input M ext` and `input rst_sync_n rst_sync_n` keep their names (16.3); every G1 register has
its row already; G1 adds no register outside the table above (the pads, VIS, sd and LISTEN are combinational; the
named wires `chip_vis`, `chip_sd`, `chip_listen`, `core<n>_vis`, `core<n>_vis_prev` are not registers).

### 16.5 The Core_units env inputs after W4-G

| env field (15.10.1) | source after W4-G |
|---|---|
| `dout` | `prog_sram_<n>` DOUT (unchanged) |
| `vis`, `vis_prev` | the crossbar, 16.2.3 (from G1; the `Core_stubs.Vis` stub is no longer instantiated by the chip) |
| `op_start`, `op_stop`, `op_step`, `op_reset`, `op_wr`, `op_wr_idx`, `op_wr_data`, `wcfg`, `wcfg_addr`, `wcfg_data`, `push_tx`, `push_data`, `pop_rx`, `op_mode`, `op_mode_val` | the OP decode (G2) |
| `latched` | the divergence latch (G2) |
| `rephase`, `engine_owned`, `outb_blk`, `inb_blk`, `crcok`, `stufferr`, `pkteop`, `bareeop`, `pidreg`, `flag_set`, `flag_clr` | still the `Core_stubs.Engine` stub (or 0): the bit engine is W4-F's |
| hook `accept`, `accept_err` (FOLLOW cores only) | still the `Core_stubs.Shadow` stub: the shadow unit is W6's |
| `host_evt_set`, `host_evt_clr` (not env; `Core_units.create` arguments) | `Evt.host_pair` of the OP decode (G2) |

### 16.6 G1 wiring in `Stubs.Boundary` (interface unchanged)

- `Chip_cfg` with its write port (wr, a, data) driven by unfoldable zeros (`rst_sync_n AND 0` built with
  `Signal.Unoptimized`, 15.4): no write reaches it before G2, but its registers stay in the netlist.
- `Crossbar` with m = `ext`, listen_en and the selects from `Chip_cfg`, vout/voe/od/shadow/insel from the three units
  (Core.O `vout`, `voe`; Cfg_table `vpin_od[3:0]`, `vpin_in`; Mode_init `mode`), ATTN = TRIG_OUT = unfoldable zeros
  (G2: the latch). Its `vis`, `vis_prev` reach env through the named wires `core<n>_vis`, `core<n>_vis_prev` (4 bits).
- `Cycle_counter`; `chip_evt` keeps the host pair 0 (G2 drives it).
- Outputs: `uo_out_lo`, `uio_out`, `uio_oe` = the crossbar's pads OR the boundary sink's unfoldable 0 (section 4), so
  the logic no pad reads (the rest of the units, the mask, LISTEN, the cycle counter, `ext`, `trace`, `frame`, the
  DOUTs) stays in the netlist and every pad equals the crossbar's value.
- The program macros' ports through `prog<n>_*` with the idle values (16.2.6).
- In 2-state and 4-state simulation every pad is 0 after the first clock edge (the selects reset to const 0, section
  4; P7). Before the first edge a pad is 0 only if the simulator applied the asynchronous reset of `rst_n`. Checked in
  the G1 runs (`docs/plans/w4-g/bm-runs.txt`): the generated-chip bench of section 8, unchanged, passes on the G1
  chip (run rg1: `CHIPTB checks=301 bad=0`, spies and IHP models). iverilog -g2005 gives no event for the
  declaration initialiser `reg rst_n = 1'b0` to a flop in the bench module itself, but the chip's flops sit behind
  the wrapper's port, whose net goes x to 0 at t = 0, a negedge (the probe line `PROBE-INIT` of
  `docs/plans/w4-g/g1-job.sh`). The check is not vacuous: the same bench on a copy of the chip whose R+C registers
  lack the asynchronous reset is red before the first edge (the job's `benchred` part).

### 16.7 G1 tests (`test/rtl/test_boundary.exe GROUP [good|VARIANT]`; output and exit codes as in section 9)

Every loop runs a fixed number of cycles or vectors (no "until" loop). Expected values are transcriptions of the isa
text written in the test, not calls of the RTL modules.

| group | circuit | what |
|---|---|---|
| `pads` | `Crossbar.circuit` | 30000 random vectors (selects biased to the used codes, uo codes 20-31 and uio code 15 included; random latches, od, shadow, listen_en, m, attn, trig_out) and directed vectors (every code on every pad with the source 0 and 1) against the §9.6 tables, before the clock edge; uo_out_lo, uio_out, uio_oe and `chip_sd` |
| `readback` | `Crossbar.circuit` | random sequences (2 seeds × 5000 cycles) against a transcription of the four stages, the mask, VIS and VIS_PREV; directed λ = 3 (a push-pull vpin on uio[j] changes in cycle c: VIS[5+j] shows it from c+2, i.e. 3 cycles after the writing retire) and the OE-flip tables of §3.11.2; open-drain sources never masked; a mid-run R+C reset (rst_sync_n low for 2 cycles) clears every stage and VIS_PREV |
| `vis` | `Crossbar.circuit` | random INSEL (all 16 codes) per vpin of each core: vis, vis_prev against VIS / VIS_PREV of the reference, 0 for 13-15 |
| `listen` | `Crossbar.circuit` | LISTEN = LISTEN_EN ∧ M[4] for the four combinations, with each source class on uo_out and uio (vpin gated, ATTN/TRIG_OUT on uo_out not gated, ATTN/TRIG_OUT on uio driving only while LISTEN is not active); `chip_listen` |
| `chipcfg` | `Chip_cfg.circuit` | reset values (selects 0; LISTEN_EN 1 with `chip_listen_en_cpl` = 0); every address with random data (next-cycle effect, other registers hold, reserved bits not stored); wr = 0 and a = 0x06-0x3F store nothing; a mid-run reset restores the reset values |
| `judge` | a circuit of `Chip_cfg.reject` | every field code alone at every chip address; every unit and a with random data, selects and OD (50000 vectors) against a transcription of the 16.2.2 table; builds with PKT_HW 0b001 and SHD_PRESENT 0b111 and 0b000 as well as `Params.w4_w5` |
| `cycle` | `Cycle_counter.circuit` | 0 in R, +1 per cycle; wrap 0xFFFFFFFF → 0 and the 2^31 step (register poked); a mid-run reset gives 0 in the release cycle |
| `evt` | `Evt.create` with the host pair and one core pair | random writes against EVT(t+1) = (EVT ∧ ¬C) ∨ S; accepted = 0 changes nothing; 0x0101 sets bit 0; a core set beats a host clear |
| `chip` | `Chip.circuit Chip.Config.sim` | the G1 names exist exactly once (16.4 G1 rows, `prog<n>_*` with value 0 until G2, the scrub row since G2 (16.13), `core<n>_vis`); 200 cycles of random pins after release: every pad 0; with poked registers (selects, core0's latches, MODE, VPIN_OD, VPIN_IN, LISTEN_EN): the pads follow the §9.6 tables, `chip_rbe2` follows sd two cycles later, core 0's `core0_vis` follows its INSEL, LISTEN follows `ui_in[4]` |
| `reset` | `Chip.circuit Chip.Config.sim` | the reset-release test of the W4 plan row W4-G, observing several outputs: poked non-reset values in the selects, LISTEN_EN, the readback stages, VIS_PREV, the cycle counter and core 0's latches; a chip reset (rst_n low for 3 edges) returns each to its reset value, every pad 0 during the reset and after release, CNT = 0 in R and k in R+k |

Planted defects (`Chip_cfg.Variant`, `Crossbar.Variant`, `Cycle_counter.Variant`, `Evt.Host_variant`), each red in its
group: pads `uo_od_passes` (no structural backstop on uo_out), `uio_no_mode_gate` (SHADOW does not gate uio_oe),
`uio15_trig` (uio code 15 acts as TRIG_OUT); readback `sd_ignores_od` (open-drain pads masked), `readback_one` (VIS
reads rbv1/rbe1: λ = 2), `vis_prev_of_m` (VIS_PREV ← m); vis `insel_13_wraps` (INSEL 13-15 read VIS[12]),
`vis_prev_current` (vis_prev reads VIS); listen `listen_low_active` (LISTEN = LISTEN_EN ∧ ¬M[4]),
`listen_gates_instr` (LISTEN also zeroes ATTN/TRIG_OUT on uo_out); chipcfg `listen_en_reset0` (LISTEN_EN resets to
0), `uio_b_to_a` (0x04 writes uio[0..3]); judge `od_rule_new_only` (VPIN_OD rejected only on a 0 → 1 change),
`uo_od_ignored` (no rejection 1), `uo_c_checks_high` (0x02 judges data[9:5] too), `insel_15_only`, `chip_addr_6_ok`;
cycle `async_only` (no synchronous clear), `wrap_31` (31-bit count); evt `pair_swapped` (set and clear masks
exchanged), `ignores_accepted`. Runner: step `boundary` (after `nco` in the default order) runs every group PASS,
every planted defect FAIL in its group, and the usage errors (rc 2).

Red run (before the green one, same build-machine run): the stated bad implementation
`docs/plans/w4-g/g1-bad-impl/` (the four modules with their interfaces but no logic: every crossbar output 0, no
registers; the chip table's outputs the reset values, no registers, judge 0; counter 0; host pair 0) must leave every
group above WRONG for an assertion (rc 1 and a RESULT ... FAIL line), with no time-limit hit.

### 16.8 Readings used by G1 (new silent points go to `docs/plans/w4-g/STATUS.txt`)

- RD-35: uio code 15, uo codes 20-31 and INSEL 13-15 give 0 on every output that reads them.
- RD-36 (VPIN_OD): judged on the value written (OD[i] = 1 in the write), for the written core's vpins, against the
  held `uo_out` selects; an OD bit already 1 is rejected again if selected (unreachable, invariant I1 of §9.7).
- Reserved bits of the chip registers are neither stored nor judged (§2.15.1 "Reserved bits have no storage: writes
  ignore them"), including data[15:5] of OSEL_UO_C.
- PKT_MODE: "writes of 1 are rejected" is judged on data[5] of the write, whatever the held value.

### 16.9 Step G2: modules (written 2026-11-21 before the code)

G2 builds 16.1's G2 row on the contract of 16.3-16.5. New files in `hw/rtl`; every register R+C with reset 0 (no
non-zero reset is needed, 16.12), every multiplexer with more than two inputs a `Mux_tree.mux`. Planted defects
(`Variant`) are for `test/rtl/test_boundary_g2.ml` only.

#### 16.9.1 `Op_decode` (`hw/rtl/op_decode.ml`): the OP bus, A.7, A.8, OP_REJ, the scrub gate

In: `clock`, `rst_sync_n`, `op_valid`, `op_type` 3, `op_addr` 10, `op_data` 16 (A.8), `scrub` (16.9.2 active),
`halted` 3 (`core<n>_halted`, bit n), `tx_count`, `rx_count` 12 (FIFO counts held in the cycle, bits [4n+3:4n]),
`osel_uo` 35 and `vpin_od` 12 (the judge's held values, 16.2.2). Fields: u = addr[9:8] (the core for types 0, 3, 4),
pc = addr[7:0], a = addr[5:0], sub = addr[3:0], idx = addr[7:0]. ok = valid ∧ ¬scrub: an OP with scrub = 1 has no
output and does not touch OP_REJ (§3.13.3). For an OP with ok, exactly one of accepted / rejected:

| type | accepted when (otherwise rejected) | outputs when accepted (bit n = core n) |
|---|---|---|
| 0 | u ≠ 3 ∧ halted[u] ∧ pc < PROG_DEPTH (A.8 rows 3, 4, 8) | `wprog[u]`, `prog_addr` = pc, `prog_data` = data |
| 1 | addr[7:6] = 0 ∧ ¬`Chip_cfg.reject p ~unit:u ~a ~data` (row 5, A.7) | u < 3: `wcfg[u]`, `wcfg_addr` = a, `wcfg_data` = data; u = 3: `chip_wr` |
| 2 | addr[7:4] = 0 ∧ data = 0 ∧ (u, sub) in the A.6.5 table ∧ (sub ∈ {1, 3, 5, 6} ⇒ halted[u]) (row 2, A.7) | u < 3: sub 1 `start[u]`, 2 `stop[u]`, 3 `step[u]`, 4 `reset[u]`, 5/6 `mode[u]` with `mode_val` = (sub = 6); u = 3, sub 1: `clear_latch` |
| 3 | u ≠ 3 ∧ addr[7:0] = 0 ∧ tx_count[u] < FIFO_DEPTH (rows 3, 6, 9) | `push[u]`, `push_data` = data |
| 4 | u ≠ 3 ∧ addr[7:0] = 0 ∧ data = 0 ∧ rx_count[u] ≠ 0 (rows 3, 6, 10) | `pop[u]` |
| 5 | addr = 0 ∧ data ≠ 0 (row 7) | (`host_set`, `host_clr`) = `Evt.host_pair` (16.2.5) |
| 6 | u < 3: idx ≤ 4 ∧ (idx = 3 ⇒ halted[u]); u = 3: idx = 0 (A.6.7, A.7) | u < 3: `wr[u]`, `wr_idx` = idx[2:0], `wr_data` = data; u = 3: ERR_CLR, OP_REJ ← 0 if data[0] |
| 7 | never (row 1) | – |

`reject` = ok ∧ not accepted (wire `chip_op_reject`); register `chip_op_rej` (sticky): next = reject ? 1 : (ERR_CLR
accepted ∧ data[0]) ? 0 : held. STOP of a halted core and RESET are never rejected (the core: no effect / reset).
Data bits a register does not store are ignored, not rejected (§2.15.5). `Op_decode.circuit ?variant ()`: every I
field an input port, every O field an output port. Planted: `scrub_not_gated`, `mode_any_state` (switch-MODE accepted
while not HALTED), `start_no_reject`, `pc_wr_running`, `wprog_running` (row 8), `push_full_ok` (row 9), `pop_empty_ok`
(row 10), `ctrl_data_ignored` (row 2), `type7_ok` (row 1), `core3_ok` (row 3: no effect, no OP_REJ), `wreg_idx5_ok`,
`rej_not_sticky`, `err_clr_ignored`, `cfg_high_ok` (row 5: a = addr[5:0] whatever addr[7:6]), `wevt_addr_ignored`
(row 7), `stop_rejected_halted`.

#### 16.9.2 `Scrub` (`hw/rtl/scrub.ml`): the scrub controller and the program-port multiplexer

Register `chip_scrub_addr` (9 bits, reset 0): next = addr + 1 while addr < SCRUB_CYCLES (256), else held; so 0 in R,
a in R+a, 256 from R+256 on (RD-71). Wire `chip_scrub_active` = addr < 256 (= ¬addr[8]); BUSY = active. The
multiplexer of isa §3.3.3 per macro n (`Scrub.port`), on the named wires of 16.2.6:

| cycle | `prog<n>_men` | `_wen` | `_ren` | `_addr` | `_din` |
|---|---|---|---|---|---|
| rst_sync_n = 0 | 0 | 0 | 0 | as the next rows (0 during reset: the address register is 0) | as the next rows |
| active (R+a) | 1 | 1 | 0 | a[7:0] | 0 |
| `wprog[n]` | 1 | 1 | 0 | `prog_addr` | `prog_data` |
| otherwise | 1 | 0 | `core<n>_req_ren` | `core<n>_req_addr` | 0 |

The don't-care cells of §3.3.3 take the values of the last row (ADDR = the core's request, DIN = 0). The core's
request is on the named wires `core<n>_req_ren`, `core<n>_req_addr` (not the pre-G1 macro-port names `core<n>_ren`,
`core<n>_addr` of 16.4 item 1, which no longer exist). `Scrub.circuit
?variant ()` holds the controller and one port. Planted: `holds_255` (8-bit view: the scrub ends after 255 writes),
`starts_at_1` (ADDR = a + 1), `ren_on_write` (REN = 1 in a program write), `men_in_reset` (MEN = 1 under reset),
`din_in_scrub` (DIN = prog_data during the scrub).

#### 16.9.3 `Div_latch` (`hw/rtl/div_latch.ml`): latch, counter, TP0/TP1, ATTN, TRIG_OUT, `latched`

Per core n the instruction event (`Divergence.O.fw_event`, `fw_code`; already empty in a cycle with RESET of core n,
15.9) and, on a core with a shadow unit (`Cfg_table.has_shadow`), the W6 pin-event slot `Shadow_hook.Pin_events`
(16.9.4): `count` (number of pin events of the cycle, 0-12) and `head` (the core's highest-priority pin event: kind,
vpin, expected, observed, err, code), ignored in a cycle with RESET of core n (§3.14.7). Events of cycle c in the
order of §8.9.3: core 0, 1, 2; within a core its pin events, then its instruction event. Every entry has cycle =
CNT(c) (`chip_cycle`), core = n, pc = `core<n>_pc` (held in c); an instruction event has kind 3, code `fw_code`,
vpin = expected = observed = err = 0. With clear = an accepted clear-latch OP in c:

    empty = (kind = 0) ∨ clear;   written = empty ∧ (some event in c)
    latch(c+1) = written ? head(c) : clear ? 0 (every field) : latch(c)
    divcnt(c+1) = min(255, (clear ? 0 : divcnt(c)) + number of events in c)
    TP0(c+1) = written;  TP1(c+1) = TP0(c);  ATTN = kind ≠ 0;  TRIG_OUT = TP0 ∨ TP1
    latched[n] = written ∧ head core = n   (Core_units env `latched`: HALT_ON_DIV, §8.9.6)

Registers `chip_latch_kind` 2, `chip_latch_cycle` 32, `chip_latch_core` 2, `chip_latch_pc` PCW, `chip_latch_vpin` 2,
`chip_latch_expected`, `chip_latch_observed` 1, `chip_latch_err` 9 (two's complement), `chip_latch_code` 8,
`chip_divcnt` 8, `chip_tp0`, `chip_tp1`. The increment is as wide as the largest event count of the build (4 bits for
SHD_PRESENT 0b001: 12 + 3). The clear does not touch TP0/TP1, ILL or OP_REJ. With LATCH_PRESENT = 0 there are no such
registers: ATTN = TRIG_OUT = 0, latched = 0. `Div_latch.circuit ?variant ?params ()`. Planted: `high_core_first`,
`instr_before_pins`, `clear_drops_event`, `counter_wraps`, `trig_tp0_only`, `overwrite`, `clear_clears_tp`,
`latched_any` (latched[n] = written), `reset_keeps_pins`, `cycle_plus_1`, `count_one` (at most +1 per cycle).

#### 16.9.4 `Shadow_hook` (`hw/rtl/shadow_hook.ml`): the shadow unit's signals (since W6-B1)

Since W6-B1 the shadow unit (`hw/rtl/shadow.ml`) is built inside `Core_units.unit_` on every core with a shadow unit
(`Cfg_table.has_shadow`; core 0 in this build), and `Core_units.unit_` builds its input record
`Shadow_hook.To_shadow` from the unit's own signals (the env, `Cfg_table`, `Mode_init`, `Core.O`): the boundary no
longer builds `To_shadow`, and the boundary hook `?shadow` and `Shadow_hook.none` are removed. The records:
`To_shadow` (into the unit, cycle c) as `hw/README-shadow.md` section 2 lists it (`processed`, `mode`, `check`,
`learn`, `e`, `l`, `od`, the core's 4-bit `vis`/`vis_prev` through INSEL, `vout`/`voe`, `vout_mn`/`voe_mn`,
`init_anchor`/`init_v`, `mode_switch`/`mode_new`, `shadow_a_wr`/`check_new`, `core_reset`, and the LEARN fields of
section 9 there); `From_shadow` (out of the unit) = `pins : Pin_events` of 16.9.3 and `lrn_sample`, and the LEARN
fields of hw/README-shadow.md section 9. The pin-event slot leaves the unit through `Core_units.Unit_o.shd`
(15.10.1). INIT_HOLD and its operands are cleared by the MODE switch in `Mode_init` (15.12); the LEARN registers in
the shadow unit (hw/README-shadow.md section 9). ACCEPT stays the `Core_stubs.Shadow` stub (16.5).

#### 16.9.5 `Boundary` (`hw/rtl/boundary.ml`): the boundary of 16.3

Inputs exactly `clock`, `rst_sync_n`, `ext` 13, `op_valid`, `op_type` 3, `op_addr` 10, `op_data` 16 (RD-72). Outputs:
the pads `uo_out_lo` 7, `uio_out` 8, `uio_oe` 8; `mask` 8 (`chip_rbe2`); `cnt` 32 (`chip_cycle`); `osel_uo` 35;
`pc` 3·PCW (`core<n>_pc` at [PCW·n+PCW−1:PCW·n]); `ran` 3; `busy` 1 (`chip_scrub_active`); for host_if: `halted` 3,
`ill` 3, `op_rej` 1, `attn` 1, `tx_count` 12, `rx_count` 12, `rx_head` 48 (bits [16n+15:16n]); `rmap` 1024: the A.9
read map of the boundary, word RA (0x00-0x3F) at bits [16·RA+15:16·RA], every unused or reserved address 0:

| RA | word |
|---|---|
| 16n+0 … 16n+10 | CORE_STAT {MODE, RAN, STEP, run[1:0]}, PC, X, Y, TR, ISR, OSR, SR_CNT {OSR_CNT at [12:8], ISR_CNT at [4:0]}, FIFO_CNT {RX [7:4], TX [3:0]}, FLAGS {BARE_EOP, PKT_EOP, STUFF_ERR, CRC_OK, ILL, OVERRUN, UNDERRUN, BITC, TOUT}, PIDREG (core n) |
| 0x30, 0x31 | EVT; CHIP_STAT {ATTN, LISTEN (`chip_listen`), BUSY, OP_REJ} |
| 0x32-0x36 | DIV_CYC_H, DIV_CYC_L, DIV_A {kind, core, vpin, expected, observed, pc}, DIV_B (err sign-extended), DIV_C {divcnt, code} |
| 0x38, 0x39 | 0: the design ID is a build constant of host_if (W4-H; tape §7: it hashes `hw/`, so it is not written inside it) |
| 0x3A, 0x3B | wires `chip_param`, `chip_param2` (`Params.param_word`, `param2_word`) |

Wiring: `Op_decode` (scrub = active; halted, counts from the units; `osel_uo` from `Chip_cfg`; `vpin_od` bits 4n+i
= core n's VPIN_OD[i]) drives the env inputs of 16.5 (`op_start` … `op_mode_val`; per core n bit n of each strobe,
the shared data fields), `Chip_cfg`'s write port (wr = `chip_wr`, a = addr[5:0], data), the host EVT pair, the
latch clear and the program-port multiplexer; `Div_latch` drives `latched` and the crossbar's `attn`, `trig_out`; the
engine fields and ACCEPT stay the stubs of 16.5. Since W6-B1 `Div_latch ~pins` takes, per core, `Some` of the
pin-event slot `Unit_o.shd` (`From_shadow.pins`) where `Cfg_table.has_shadow` and `None` otherwise, and every
`Unit_o.shd` field joins the boundary sink. `Boundary.create ?variant ?params storage scope i`,
`Boundary.hierarchical` (module `protoemu_boundary`, instance `u_boundary`), `Boundary.circuit ?variant ?params
?storage ()` (flattened, name `protoemu_boundary`, storage default the good stand-ins: the harness's
`--rtl cyclesim` build). Planted wiring defects: `prog_addr_swapped` (macro 1 gets core 2's request address),
`mode_val_inverted` (sub 5 selects SHADOW), `rmap_ill_bit3` (FLAGS ILL at bit 3), `attn_not_routed` (crossbar ATTN
0), `latch_raw_trap` (the latch takes `core<n>_trap` without the RESET gate: OP-21). Since 2026-11-22 all three
entry points also take `?core_variants` (a `Core_units.Variants.t` passed to `Core_units.create`; section 19.1).

`Stubs.Boundary` stays, with its G1 interface, as a deprecated compatibility wrapper for the harness until it moves
to `Boundary.circuit` (16.11): it instantiates `Boundary.create` with every OP input an unfoldable 0 and sinks
`trace`, `frame` and the new outputs. The chip does not use it.

#### 16.9.6 `chip.ml` and the stubs

ext = M = V ∧ ¬(mask << 5), V = {uio_in[7:0], ui_in[4:0]} (16.3; the wire `chip_m`, outside the boundary); `uo_out[k]` = `uo_out_lo[k]` ∨ leg_k with leg_k =
FRAME (select 15), TRACE[s−16] (16 ≤ s ≤ 19), else 0, `uo_out[7]` = MISO. `Stubs.Host_if` gains the OP outputs
(`op_valid` … `op_data`), unfoldable zeros from a sink of its pins only, and reads the host_if exports and `rmap`
into its MISO sink. `Stubs.Recorder` reads M, the OP bus and the recorder exports (pads, `pc`, `mask`, `cnt`,
`osel_uo`, `ran`, `busy`) into its TRACE/FRAME sink. No loop: the OP depends on pins only.

### 16.10 Core_units env ports after G2 (the answer to the task's question)

The boundary drives, per core: `op_start`, `op_stop`, `op_step`, `op_reset`, `op_wr`, `op_wr_idx`, `op_wr_data`,
`wcfg`, `wcfg_addr`, `wcfg_data`, `push_tx`, `push_data`, `pop_rx`, `op_mode`, `op_mode_val` (from `Op_decode`),
`latched` (from `Div_latch`), `vis`, `vis_prev` (crossbar, since G1), `dout` (the macro), and `host_evt_set`,
`host_evt_clr`. Still stubs inside the boundary, and env inputs only for the harness's core bench
(`Core_units.circuit`): `rephase`, `engine_owned`, `outb_blk`, `inb_blk`, `crcok`, `stufferr`, `pkteop`,
`bareeop`, `pidreg`, `flag_set`, `flag_clr` (the `Core_stubs.Engine` stub or 0, W4-F) and the hook `accept`,
`accept_err` (`Core_stubs.Shadow`, W6). The core bench keeps driving every env port itself.

### 16.11 Names after G2 (for `tools/lockstep/MAPPING.md`; the harness owner edits it)

New since D3/G1: boundary inputs `op_valid`, `op_type`, `op_addr`, `op_data`; registers `chip_op_rej`,
`chip_scrub_addr` (9), `chip_latch_kind`, `_cycle`, `_core`, `_pc`, `_vpin`, `_expected`, `_observed`, `_err`,
`_code`, `chip_divcnt`, `chip_tp0`, `chip_tp1`; wires `chip_scrub_active` (no flip-flop: 16.12), `chip_op_reject`,
`chip_param`, `chip_param2`, `core<n>_req_ren`, `core<n>_req_addr` (the core's program-port request, 16.9.2), and
outside the boundary `chip_m` (13 bits, M = V ∧ ¬(mask << 5)); `prog<n>_*` now carry the §3.3.3 values; boundary outputs `mask`, `cnt`, `osel_uo`,
`pc`, `ran`, `busy`, `halted`, `ill`, `op_rej`, `attn`, `tx_count`, `rx_count`, `rx_head`, `rmap`. Removed: the
boundary inputs `trace`, `frame` (row `input const0 trace frame`). Row `SCRUB.ACTIVE node chip_scrub_active` stays
as it is (16.4 item 3 does not apply, 16.12).

### 16.12 Readings used by G2 (new silent points go to `docs/plans/w4-g/STATUS.txt`)

- SCRUB.ACTIVE is not a flip-flop: with the 9-bit address of RD-71 it is the function addr < 256 of SCRUB.ADDR, so
  the reset state "active, address 0" (RD-83) needs no non-zero reset and RD-41 does not apply. MAPPING row 16.4 item
  3 is dropped. (new silent point)
- A clear-latch OP sets every latch field to 0 (EMPTY = all fields 0), the reset value; §8.9.7 says only "empties".
  (new silent point)
- The don't-care cells of §3.3.3: ADDR = the core's request address, DIN = 0 outside scrub and program writes.
  (new silent point, for the harness's `port.<n>.ADDR`/`DIN` comparison)
- A pin event of a core in a cycle with a RESET OP of that core is dropped by the latch as well as by the W6 shadow
  unit (§3.14.7 "the shadow unit does not process cycle h"); tied off in W4-W5.
- The 4-bit RX/TX counts of the FIFO (15.9) are the "count at the start of cycle h" of rows 9, 10 (RD-09).
- RD-05: write-events and clear-latch OPs reject the malformed encodings of A.8; RD-72: only the inputs are M, OP,
  clk, rst_sync.

### 16.13 G2 tests (`test/rtl/test_boundary_g2.exe GROUP [good|VARIANT]`; output and exit codes as in section 9)

Expected values are transcriptions of the isa text in the test (functions `ref_...`) or literal values; every loop
has a fixed cycle or vector count.

| group | circuit | what |
|---|---|---|
| `opdec` | `Op_decode.circuit` | every Totality row and every A.7 rejection as a directed vector, accepted neighbours of each, 60000 random OPs (fields biased to the legal codes) with random halted, counts, selects and OD against `ref_decode` (a transcription of 16.9.1 from A.6.5, A.6.7, A.7, A.8, §2.15.5); OP_REJ sticky and cleared only by ERR_CLR with data[0] = 1; with scrub = 1 no output and OP_REJ unchanged |
| `scrub` | `Scrub.circuit` | addr 0 in R, a in R+a, 256 held to R+600; active and the port table of 16.9.2 in every cycle with random OPs and core requests; reset in mid-scrub restarts at 0 in the next R |
| `latch` | `Div_latch.circuit` | random event patterns (2 seeds × 20000 cycles, pin events on core 0's slot, clears, resets) against `ref_latch` (§8.9.2-8.9.7); directed: priority (core 0 over 1 over 2, pins before the instruction event), saturation at 255, TRIG_OUT in c+1, c+2 and merged writes c, c+1 (c+1 … c+3), ATTN low for one cycle after a clear followed by an event, latched only to the head's core, the clear keeping TP0/TP1 |
| `bound` | `Boundary.circuit` | through the OP ports only: the scrub (prog ports, BUSY, every OP ignored without OP_REJ), program load, START, STOP, STEP, write register, MODE switch only while HALTED with F-PASSIVE (b) on the pads, push/pop with the FIFO rows, WEVT, write config of a core and of the chip (selects on the pads), ATTN and TRIG_OUT on pads through codes 13, 14 after a failing ASSERT and a trap, the latch fields and the read map, HALT_ON_DIV, clear-latch, ERR_CLR; OP-21: a RESET of core 0 in the cycle of its EVTS, EVTC, failing ASSERT or trap drops it (alone: no latch, counter or TRIG_OUT write) while core 1's event of that cycle is kept (the CFGW drop is D2's, 15.9) |
| `chip2` | `Chip.circuit Chip.Config.sim` | the G2 names exist exactly once; M = V ∧ ¬mask (a poked self-driven uio pin reads 0 in `ext` while the mask is 1); the TRACE/FRAME leg leaves pads with selects 15-19 at 0; the prog ports follow the scrub after release |
| `reset2` | `Chip.circuit Chip.Config.sim` | the reset-release test observing several outputs: poked non-reset values in OP_REJ, SCRUB.ADDR, every latch field, DIVCNT, TP0/TP1, the selects, CNT; a chip reset of 1-3 cycles gives in R and R+k: pads 0, `prog<n>_*` = the scrub row with ADDR k, `chip_scrub_addr` k, `chip_scrub_active` 1, every latch field, DIVCNT, TP0/TP1, OP_REJ 0, CNT k |

The G1 test `chip` (16.7) is updated: from R the `prog<n>_*` wires show the scrub row (MEN = WEN = 1, REN = 0, ADDR =
k in R+k, DIN = 0) instead of the idle values (stricter: every value fixed). The generated-chip check (section 8)
changes the same way: `spy_macros.v` logs MEN, WEN, REN, ADDR, DIN at every rising edge and counts changes of the
tie inputs only; `check_chip.py` requires the §3.3.3 sequence on each program macro (reset rows, then a scrub with
consecutive addresses from 0, then MEN = 1, WEN = REN = 0, DIN = 0 after 256 writes; the three macros identical in
every edge) and keeps `rec_sram` idle (since W6-A2: the port-table rule of 22.6); `tb_chip.v` runs 450 cycles so
that one scrub completes (SPY_AT 9200 ns).
New negative controls of the runner's step `chip`: planted copies of the committed run's spy log (a skipped scrub
address, REN = 1 under reset, macro 1 differing from macro 0 in its last row only (IDLE turned into a reset row, legal
on its own), macro 2 missing its first row, `rec_sram` MEN = 1) are each red. Only the spy log file
`chip-<name>.spylog` keeps the per-edge rows; the step's text logs leave them out. Since 2026-11-22 the per-edge
rules are those of section 19.3 (identity includes ADDR in every edge; DIN = 0 also in reset rows; "at least two
scrub starts" is a separate coverage assertion of step `chip` on the real logs), and step `boundary2` also runs the
groups `corevar` and `corevar_chip` of section 19.1.

Runner: step `boundary2` (after `boundary`) runs every group PASS, every planted defect FAIL in its group, and the
usage errors (rc 2). Red run: the stated bad implementation `docs/plans/w4-g/g2-bad-impl/` (`op_decode.ml`,
`scrub.ml`, `div_latch.ml`, `boundary.ml`, `chip.ml` with their interfaces and no logic: every output 0, no
register; chip.ml without the M former and the leg) leaves every G2 group WRONG for an assertion, no time-limit hit.

## 17. W4-H: host_if, the input synchronisers, the recorder stub, the top level (written 2026-11-21 before the code)

Sources: isa.md (tag `s13-w4a`) Appendix A, §9.2-§9.4, §9.14, §2.17; tape.md §2.3, §7, §8.6, §9.3, §9.5, §9.6;
`docs/plans/2026-11-19-w4-understand-spec/06s-appA-host-if.md` (u06s); rd RD-50 … RD-69, RD-38, RD-41, RD-64, RD-73,
RD-76, RD-78. New silent points are listed in 17.13 and in `docs/plans/w4-h/STATUS.txt`.

### 17.1 Files

| file | what |
|---|---|
| `hw/rtl/host_if.ml` (new) | `Host_if.create ?variant ?params ?design_id scope i`, `hierarchical` (instance `u_host_if`, module `protoemu_host_if`), `circuit ?variant ?params ?design_id ()` (the standalone circuit `host_if_test`: every port of 17.2 is a circuit port); `Variant` (planted defects, test/rtl only) |
| `hw/rtl/design_id.ml` (new) | ID_FILE of tape §7: `let value = 0x00000000`, a placeholder that W4-K's design-ID script overwrites before synthesis; no other content, so that the script can exclude exactly this file |
| `hw/rtl/stubs.ml` | `Stubs.Recorder` with its final host_if ports (17.9); `Stubs.Host_if` stays in the file, unused since W4-H |
| `hw/rtl/chip.ml` | the 13 input synchronisers, the real host_if, the recorder stub's new ports (17.10); `Chip.circuit_with_id ~design_id cfg` (tests only; `Chip.circuit cfg` = the product with `Design_id.value`) |
| `hw/gen/gen.ml` | `gen.exe test` also writes `measure/protoemu_chip_id.v`: the synthesis view with design ID 0xA5C31E69, for the O7 walk of `tb_p7.v` on a non-trivial ID (never in tt/src) |
| `test/rtl/test_host_if.ml` (new) | V1 of host_if (17.12) |
| `test/rtl/netlist/tb_p7.v` (new) | RTL-only V1 of the P7 asynchronous clause, of `ena` and of the O7 identity walk on the generated Verilog (17.12) |

### 17.2 Host_if ports

| dir | name | bits | meaning |
|---|---|---|---|
| in | `clock`, `rst_sync_n` | 1, 1 | clk; the synchronised reset |
| in | `sck`, `cs_n`, `mosi` | 1 each | the pads `ui_in[7]`, `ui_in[6]`, `ui_in[5]`, raw (host_if owns their synchronisers, isa §9.3) |
| in | `busy`, `halted`, `ran`, `ill`, `op_rej`, `attn` | 1, 3, 3, 3, 1, 1 | boundary exports (bit n = core n) |
| in | `tx_count`, `rx_count`, `rx_head` | 12, 12, 48 | boundary FIFO exports, core n at [4n+3:4n] and [16n+15:16n] |
| in | `rmap` | 1024 | the boundary read map, word ra (0x00-0x3F) at [16ra+15:16ra] |
| in | `rec_state`, `rec_ovf`, `chain_empty`, `rec_wcnt` | 2, 1, 1, 10 | recorder status (REC_STAT.STATE, OVF, CHAIN_EMPTY; REC_WCNT 0 … 512) |
| in | `rec_dout` | 16 | the record macro's DOUT |
| out | `miso` | 1 | `uo_out[7]` |
| out | `op_valid`, `op_type`, `op_addr`, `op_data` | 1, 3, 10, 16 | the OP bus of A.8 in its issue cycle |
| out | `arm`, `recclose`, `mark`, `mark_tag`, `reccfg`, `hifclr`, `hifclr_m` | 1, 1, 1, 16, 1, 1, 8 | the host_if-local actions in their action cycle (strobes); `mark_tag` = {TH, TL} and `hifclr_m` = M, valid with their strobe and 0 otherwise |
| out | `rec_cfg0`, `rec_cfg1` | 16, 16 | REC_CFG0/1 as held ([15:12] resp. [15:9] always 0) |
| out | `err`, `crc` | 5, 16 | HIF_ERR[4:0], HIF_CRC as held |
| out | `rdb_req`, `rdb_addr` | 1, 9 | the RDBOOT read of the record macro (17.6); `rdb_addr` is 0 when `rdb_req` = 0 |

Every output is a function of the host_if registers and of the inputs of the same cycle (no register between an
action point and the OP bus or a strobe: the OP of cycle h is combinational in h, u06s §1.6). During every cycle with
`rst_sync_n` = 0 the registers hold their reset values (RD-64), so there is no OP, no strobe, MISO 0, HIF_ERR 0,
HIF_CRC 0xFFFF, REC_CFG0 0x0F14, REC_CFG1 0 (in Cyclesim from the cycle after the first reset cycle, section 3).
`op_type`, `op_addr`, `op_data` are 0 in a cycle without an OP. In the chip, `err`, `crc`, `hifclr`, `hifclr_m` are
not connected (nothing outside host_if reads them, so the flat netlist has no such wires); HIF_ERR and HIF_CRC are the
registers `u_host_if$hif_err`, `u_host_if$hif_crc` (logical value; flip-flop `hif_crc_cpl`).

### 17.3 Registers (every one R+C on `rst_sync_n`; non-zero reset values stored complemented, RD-41) and their groups

Names inside `u_host_if` (flattened: `u_host_if$<name>`). The A.11 classification is by this table; a host_if
register not in it is an error.

| group | registers (bits) |
|---|---|
| P (pin-only) | `hif_cs1`, `hif_cs_s`, `hif_cs_p` (1 each, reset 1: flip-flops `..._cpl`); `hif_sck1`, `hif_sck_s`, `hif_sck_p`, `hif_mosi1`, `hif_mosi_s`, `hif_mosi_p` (1 each, reset 0) |
| F (frame state; next value 0 after every cycle with cs_s = 1) | `hif_bitc` (3), `hif_bytec` (3, complete bytes, saturating at 7), `hif_par` (1, parity of the complete bytes), `hif_sh` (7, MOSI bits of the current byte), `hif_misosh` (8, the MISO shift register; S lives here), `hif_busyf` (1), `hif_cmd` (8), `hif_ign` (1, IGNORE), `hif_ref` (1, refused), `hif_addr` (16, RA / {AH, AL} / PC / a counter and RECCFG R0, WREG IDX), `hif_past` (1, RDBOOT past 0xFFFF), `hif_hi` (8, the high byte of a word, TH, SET, DH, R1H), `hif_hold` (8, the low byte of the word launched last: READ, RDBOOT, XFER share it, RD-68), `hif_snap` (8, the XFER count snapshot CNT), `hif_rxl`, `hif_txl` (4 each, XFER RX words still to launch, TX words still to push) |
| O (other) | `hif_pop_pend` (1), `hif_pop_cnt` (2), `hif_pop_core` (2) (the XFER pop commit); `hif_err` (5); `hif_crc` (16, reset 0xFFFF); `hif_rec_cfg0` (12 = REC_CFG0[11:0], reset 0xF14), `hif_rec_cfg1` (9 = REC_CFG1[8:0]); O7: `hif_o7_idx` (5), `hif_o7_out` (1) |

The previous ST of O7 is not a flip-flop: ST(c−1) = cs_p(c) AND sck_p(c) (both group P). The previous MOSI of O7 is
`hif_mosi_p` (RD-66). Group F registers are written only in cycles with cs_s = 0 except for the clear; group O
registers only at action points (HIF_ERR, HIF_CRC, REC_CFG, pop commit) or every cycle from the synchronised pins (O7:
`hif_o7_idx` changes only while ST; `hif_o7_out` <- ST AND ID[31 − IDX] every cycle, 0 whenever cs_s = 0).

### 17.4 Detection, frame and MISO (cycle c)

- Synchronisers: x1 <- pad, x_s <- x1, x_p <- x_s. A pad value applied during cycle e is x_s in e+2 (u06s §1.2).
- cs_fall = cs_p AND NOT cs_s; rise = NOT cs_s AND NOT sck_p AND sck_s AND NOT cs_fall; the bit of a rise is mosi_s.
- cs_s = 1: every F register <- 0 (H1). cs_fall: `hif_misosh` <- S (17.7), `hif_busyf` <- busy. A rise with bitc < 7:
  sh <- {sh[5:0], bit}, misosh <- misosh << 1, bitc + 1. A rise with bitc = 7 completes byte k = bytec (k ≥ 7 when
  bytec = 7; its parity is `hif_par`) with value B = {sh, bit}: the byte step of 17.5 runs, misosh <- MISO byte
  k+1 (combinational in that cycle, A.3.2 dependency rule), bitc <- 0, bytec <- min(k+1, 7), par <- NOT par.
- MISO(c) = misosh[7](c) OR `hif_o7_out`(c) (RD-50, RD-59, RD-65): S[7] from d+1 after the fall detected in d; bit i+1
  of the response stream from r+1 after the rise detected in r; 0 from e+1 after the first cycle e with cs_s = 1. Only
  one register lies between a stage-2 synchroniser and the pad, so the P7 MISO clause holds (CS_n pad high and SCK
  pad low in e−3 … e give MISO(e) = 0).

### 17.5 The byte step (byte k completes in cycle d with value B; the table of u06s §1.4 with these readings)

- k = 0: cmd <- B. Illegal B (not one of the 39 bytes of A.5: 0x01-0x08, 0x10-0x12, 0x20-0x23, 0x30-0x33, 0x40,
  0x50-0x53, 0b10ttrr00 except 0xBC): ign <- 1, byte 1 = 0xFF. Else ref <- the refusal of A.5 from busyf and the inputs
  of cycle d (halted[n], ran, rec_state, chain_empty): RDBOOT rec_state ≠ 3 ∨ ¬chain_empty (since W7-R2, section 25; until
  then rec_state ≠ 3); ARM busyf ∨ ran ≠ 0 ∨ rec_state ∉ {2,3} ∨
  ¬chain_empty; MARK, RECCLOSE rec_state ∉ {0,1}; WPROG n busyf ∨ ¬halted[n]; WCFG, CTRL, WEVT, WREG, XFER busyf;
  NOP, READ, HIFCLR, RECCFG never. Byte 1 = 0x00 if ref, else CNT for XFER, else NOT B. XFER: snap <- CNT (17.6).
- k ≥ 1 with ign: response 0xFF, nothing else changes.
- Legality of arguments (illegal: ign <- 1, response 0xFF from byte k+1, nothing acts, no bit): WPROG k = 1 PC ≥
  PROG_DEPTH (vacuous at 256); WCFG k = 1 a > 0x3F; CTRL k = 1 unless (u ≤ 2 ∧ B ∈ 1…6) ∨ (u = 3 ∧ B = 1) (RD-61);
  WEVT k = 2 SET = CLR = 0; HIFCLR k = 1 M = 0 ∨ M[6:5] ≠ 0; RECCFG k = 1 R0H[7:4] ≠ 0, k = 2 R0L[2:1] = 3, k = 3
  R1H[7:1] ≠ 0, k = 4 R1[0] ∧ (R1[4:1] > 12 ∨ R1[8:5] > 12 ∨ R1[4:1] = R1[8:5]) (RD-53).
- Header completion (k = header length − 1, legal so far) with ref sets one HIF_ERR bit, chosen per command as the
  table of isa A.10.1 says (BUSY_REF only for "an OP-issuing command or ARM ... refused because its frame began while
  BUSY"; W4-H reading 7, corrected 2026-11-21): WPROG: BUSY_REF if busyf, else PROG_REF; ARM: BUSY_REF if busyf, else
  ARM_REF; WCFG, CTRL, WEVT, WREG, XFER (refused only for busyf): BUSY_REF; RECCLOSE: BOOT_REF and MARK: MARK_REF,
  whatever busyf is (neither issues an OP nor is ARM; both work while BUSY, A.6.12-A.6.13); RDBOOT, the read command,
  sets nothing (A.3.3, A.6.14). MARK's refusal is decided at its action point (k = 2, the end of its header, A.6.12):
  MARK_REF if refused at byte 0 or if rec_state(d) ∉ {0,1} there. This is what `hw/rtl/host_if.ml` implements (e_k0,
  e_hdr, mark_ref). (Until 2026-11-21 this line read "HIF_ERR |= BUSY_REF if busyf, else PROG_REF (WPROG), ARM_REF
  (ARM), BOOT_REF (RECCLOSE), MARK_REF (MARK)", which disagreed with A.10.1 for MARK and RECCLOSE in a BUSY frame.)
- Responses after byte 1 (no data): 0x00 if ref, else 0x5A (RD-58 for the 1-byte headers; RD-52: a MARK refused only
  at its action point keeps 0x5A).
- Arguments and actions (only with ¬ign ∧ ¬ref, at most one per cycle):

| cmd | k = 1 | k = 2 | k = 3 | k = 4 | later |
|---|---|---|---|---|---|
| READ | addr <- RA; 0x5A | launch R[addr], addr + 1 | hold | launch | k even: launch; k odd: hold |
| RDBOOT | addr[15:8] <- AH | addr[7:0] <- AL | launch (17.6) | hold | k odd: launch; k even: hold |
| HIFCLR | action: HIF_ERR &= ¬M[4:0], M[7] ⇒ HIF_CRC <- 0xFFFF; strobe `hifclr` | | | | |
| RECCFG | addr[15:8] <- B | addr[7:0] <- B | hi <- B | action: REC_CFG0 <- addr, REC_CFG1 <- {hi, B}; strobe `reccfg` | |
| ARM, RECCLOSE | (action at k = 0: strobe `arm` / `recclose`) | | | | |
| MARK | hi <- TH | action iff rec_state(d) ∈ {0,1}: strobe `mark`, tag {hi, B}; else MARK_REF | | | |
| WPROG n | addr <- PC | hi <- WH | OP 0 {n, addr[7:0]}, {hi, B}; CRC; addr + 1 | hi | k even: hi; k odd: OP 0 |
| WCFG u | addr <- a | hi | OP 1 {u, 00, addr[5:0]}, {hi, B}; addr + 1 | hi | as WPROG |
| CTRL u | OP 2 {u, 0000, B[3:0]}, 0 | | | | |
| WEVT | hi <- SET | OP 5 0x000, {B, hi} | | | |
| WREG u | addr[7:0] <- IDX | hi <- DH | OP 6 {u, addr[7:0]}, {hi, B} | | |
| XFER | rxl, txl (17.6); launch | hold | push; launch | hold | k odd: push, launch; k even: hold |

  Address counters wrap as RD-62 says (READ mod 256, WCFG mod 64, WPROG mod PROG_DEPTH) because only their low bits
  are used; the 16-bit addr + 1 carries into `hif_past` (RDBOOT, RD-55). A refused READ/RDBOOT/XFER launch loads 0x00
  into misosh and hold.

### 17.6 XFER, RDBOOT, the read map

- XFER (A.6.8, RD-68): CNT = {rx_avail, tx_free} with rx_avail = rx_count[rr] (0 if rr = 3), tx_free = FIFO_DEPTH −
  tx_count[tt] (0 if tt = 3), from the inputs of the byte-0 cycle, 0x00 if ref. At k = 1: eff_rx = min(N[7:4],
  snap[7:4]), eff_tx = min(N[3:0], snap[3:0]) (0 if ref), txl <- eff_tx; launch of RX word 0 iff eff_rx > 0, rxl <-
  eff_rx − 1 then, else 0. A launch (k = 1, or k odd ≥ 3 with rxl > 0, then rxl − 1) loads misosh <-
  rx_head[rr][15:8], hold <- rx_head[rr][7:0] (the head of cycle L) and the pop commit: pop_pend <- 1, pop_cnt <- 3,
  pop_core <- rr; the pop OP (type 4, {rr, 0x00}, 0) is issued in L+4 from the pop-commit registers, also after CS_n
  rises (group O). A push (k odd ≥ 3 with txl > 0, then txl − 1) is OP 3 {tt, 0x00}, {hi, B} in d. rxl and txl only
  count down to 0 (they never wrap, RD-62).
- RDBOOT (A.6.14, RD-55, RD-69): with ¬ref, in the cycle of the rise of bit 0 of each MOSI byte k odd ≥ 3, if ¬past ∧
  addr < rec_wcnt: `rdb_req` = 1, `rdb_addr` = addr[8:0] (the macro read, tape §9.3 row "RDBOOT word read"); at
  byte_done(k) the launch loads {misosh, hold} <- rec_dout if ¬past ∧ addr < rec_wcnt in that cycle, else 0x0000,
  then addr + 1 with the carry into past. The first read comes ≥ 8 rises after byte 2 (tape §9.3: ≥ 128 cycles after
  byte 0 at D_spi = 8). rec_wcnt is static while rec_state = 3 (tape §9.3); the stub's test keeps it so.
- Read map R[ra] (A.9, RD-67), read in the launch cycle: ra ≤ 0x3F: rmap word ra for 0x00-0x0A, 0x10-0x1A, 0x20-0x2A,
  0x30-0x36, 0x3A, 0x3B (PARAM, PARAM2: the boundary's named constants `chip_param`, `chip_param2`), design ID[31:16]
  for 0x38, [15:0] for 0x39, else 0; 0x40 {0, HIF_ERR}, 0x41 HIF_CRC, 0x42 {0, CHAIN_EMPTY, OVF, STATE}, 0x43 {0,
  REC_WCNT}, 0x44 REC_CFG0, 0x45 REC_CFG1, every other ra 0.

### 17.7 Status byte, CRC, O7

- S = {1, busy, attn, HIF_ERR ≠ 0 ∨ op_rej ∨ ill ≠ 0, rec_state ∈ {2,3}, rx_count[2] ≠ 0, rx_count[1] ≠ 0,
  rx_count[0] ≠ 0}, inputs and HIF_ERR of the cs_fall cycle (RD-69).
- HIF_CRC: at a WPROG action the CRC-16/IBM-3740 step over {000000, n}, addr[7:0], hi, B (32 bits, MSB first) in one
  combinational step, held from d+1 (RD-56).
- O7 (§9.14 (C), RD-66): ST = cs_s ∧ sck_s; first ST cycle (ST ∧ ¬(cs_p ∧ sck_p)): IDX <- 0; other ST cycles with
  mosi_s ∧ ¬mosi_p: IDX <- IDX + 1 mod 32; `hif_o7_out` <- ST ∧ ID[31 − IDX]. ID = `design_id` (default
  `Design_id.value`), the same constant as R[0x38], R[0x39].

### 17.8 OP bus and action points

The OP of A.8 table u06s §1.6 (type: addr, data): 0 {n, pc}, word; 1 {u, 00, a}, value; 2 {u, 0000, sub}, 0; 3 {tt,
0x00}, word; 4 {rr, 0x00}, 0; 5 0x000, {CLR, SET}; 6 {u, idx}, value. Type 7 never. Issue cycles: WPROG, WCFG, push
in the detection cycle of the word's last bit; CTRL, WEVT, WREG in that of the header's last bit; pop 4 cycles after
the launch of the RX word's first bit. The local actions: HIFCLR at M's last bit, RECCFG at R1L's, ARM and RECCLOSE at
byte 0's, MARK at TL's. Structurally at most one action per cycle; two actions ≥ 4 cycles apart for any pad sequence
(a byte needs ≥ 16 cycles of pad history, a pop follows its launch by 4); ≤ 2 in any 64 cycles needs the A.2.2 host.
Since W6-T1 the OP bus and the strobes ARM, RECCLOSE, MARK, RECCFG, HIFCLR are computed one cycle ahead and held in
registers; every value and cycle of this section is unchanged (section 23).

### 17.9 The recorder stub (`Stubs.Recorder`, final host_if ports; the W6 recorder keeps them)

- New inputs (from host_if): `arm`, `recclose`, `mark`, `mark_tag` (16), `reccfg`, `rec_cfg0` (16), `rec_cfg1` (16),
  `rdb_req`, `rdb_addr` (9). New outputs (to host_if): `rec_state` (2), `rec_ovf`, `chain_empty`, `rec_wcnt` (10),
  `rec_dout` (16). The W4-G inputs and `trace`, `frame` stay.
- Stub behaviour: `rec_state` register (reset 0): `arm` -> 1, `recclose` 0 -> 2, 1 -> 3, else held; `rec_ovf`,
  `chain_empty` (reset 0) and `rec_wcnt` (10 bits, reset 0) are registers that hold their value (d = q, no enable),
  so a test sets them by poking (names `rec_stub_state`, `rec_stub_ovf`, `rec_stub_chain_empty`, `rec_stub_wcnt`);
  `rec_dout` is the macro's DOUT. The macro port: MEN = REN = `rdb_req`, WEN = 0, ADDR = `rdb_addr` (low 8 bits at
  record depth 256), DIN = 0 (the stub has no idle MEN = 1 row; the W6 recorder adds the §9.3 table). The stand-in
  memory of `rec_sram` is the test's rec_mem. TRACE = FRAME = 0 (RD-38), with every other input in their sink.

### 17.10 Input synchronisers and chip wiring

- `chip.ml`: V = 2-stage synchroniser of {uio_in, ui_in[4:0]} (13 bits, registers `chip_sync1`, `chip_sync2`, R+C,
  reset 0, tape §9.6), so pad to V is 2 cycles (P3) and V(R) = V(R+1) = 0; M = V ∧ ¬(mask << 5) (`chip_m`) as before.
  ui_in and uio_in fan out only into stage 1 and into host_if's stage 1 (R-c).
- host_if: pads ui_in[7:5], the boundary exports of 16.3, the recorder stub's outputs; its OP bus drives the boundary
  and the recorder; `uo_out[7]` = `miso`. `Chip` ports and the wrapper are unchanged (`ena` stays absorbed, RD-78).

### 17.11 Latencies (the U2 report of u06s §5.2; cycles; pad value applied during cycle e)

pad change → detection e+2 (one more with a metastable capture); detection d → OP or action effect d+1 (the OP is
in d); CS_n rise applied in e → frame idle (F = 0) from e+3, MISO 0 from e+3; CS_n fall applied in e → MISO = S[7]
from e+3; MOSI rise in ST applied in e → new O7 bit on MISO from e+4; pop at launch + 4.

### 17.12 Tests (`test/rtl/test_host_if.exe GROUP [good|VARIANT]`; output and exit codes as in section 9)

The test drives the pads like an A.2.2 host (D_spi ≥ 8, t_CSS ≥ 8, t_CSH ≥ 4, t_CSW ≥ 8, MOSI changed when SCK
falls) and compares, every cycle, `op_*`, the strobes, `miso`, `err`, `crc`, `rec_cfg0`, `rec_cfg1` with `ref_hif`,
a per-cycle transcription of Appendix A in the test (Contract P of u06s §2.3); the boundary and recorder inputs come
from the test (held, or changed at stated cycles), the record macro is modelled with DOUT held while REN = 0. Every
loop has a fixed frame or cycle count.

| group | circuit | what |
|---|---|---|
| `cmds` | `Host_if.circuit` | every command accepted, refused and illegal (all 256 command bytes, each argument legality position), with literal MISO bytes (ACK = NOT C, 0x5A, 0x00, 0xFF) and literal issue cycles (worked timeline u06s §1.2: CTRL OP in 130 after CS_n low from 0) |
| `xfer` | `Host_if.circuit` | worked frame #9 (CNT 0x53, launches 130, 258, …, pops 134, 262, …, pushes 258, 386, 514), BUSY frames, n_rx/n_tx = 15, rr = tt, rr or tt = 3, a pop committed just before CS_n rises |
| `regs` | `Host_if.circuit` | HIF_ERR bits and HIFCLR, the four CRC vectors of A.10.2, REC_CFG reset values and every RECCFG legality position, the read map for all 256 RA with random rmap, RD-69 sampling cycles, reads never clear |
| `frame` | `Host_if.circuit` | H1 (CS_n up mid-byte, mid-word, mid-header), BUSY sampled at the fall (frame begun BUSY stays refused), the status byte bits, MARK refused at its action point, reset in a frame, MISO 0 outside frames (P7) and the RD-65 cycles |
| `o7` | `Host_if.circuit` | the identity walk (32 bits of a non-trivial `design_id`), the first-ST rule, 4-cycle latency, MISO 0 when CS_n high and SCK low |
| `random` | `Host_if.circuit` | 3 seeds × 400 random frames (commands biased to legal, random arguments, random early CS_n rise, D_spi 8-12, random input changes between frames) against `ref_hif` every cycle; the spacing monitor (≥ 4 cycles, ≤ 2 actions in 64) |
| `chip3` | `Chip.circuit Chip.Config.sim` | the W4-H names exist once; pad to `chip_m` in 2 cycles; through the pads only: S during and after the scrub, READ PARAM, PARAM2, ID, WPROG + HIF_CRC, WREG X and READ back, WCFG chip unit select 13 → uio_oe, XFER push → FIFO_CNT, CTRL START → CORE_STAT, RECCLOSE/ARM/RDBOOT with the stub (poked CHAIN_EMPTY, REC_WCNT, stand-in memory) |

Planted defects (`Host_if.Variant`, each FAIL in its group; the runner lists them): ACK not inverted; OP registered
(one cycle late); pop at 3 and at 5; snapshot at byte 1; refusal bit on an illegal header; BUSY sampled at byte 0;
P5 halted check removed; bit counter not cleared at CS_n high; REC_CFG0 written at R0L; CRC byte order swapped; READ
low byte copied at its own launch (torn word); RDBOOT without the past bit; XFER counters wrapping; read of 0x40
clears HIF_ERR; MISO through a second register; O7 IDX not reset at ST entry; MARK not re-checked at its action point;
S.ERR without HIF_ERR; HIFCLR M[7] ignored; MARK refused at its action point answering 0x00; RDBOOT refused only for
rec_state ≠ 3 (`rdboot_no_chain_empty`, W7-R2, section 25, group `rdbce`).

The generated-Verilog bench `tb_p7.v` (runner step `p7ena`, IHP models; cases: the committed chip with EXPECT_ID =
the `let value = 0x........` line of `hw/rtl/design_id.ml`, and `measure/protoemu_chip_id.v` with 0xA5C31E69): two
wrapper instances, `ena` = 1 and `ena` random every 7 ns, same pins; after the scrub a WCFG to the chip unit sets every uio select to 13 (uio_oe =
0xFF required, the non-vacuity guard), a NOP and the O7 walk (32 bits = `Design_id.value`, passed by the runner)
run; every output compared between the two instances at every check (ena); then the clock stops, rst_n falls, and
uo_out, uio_out, uio_oe must be 0 1 ns later and 200 ns later with no clock edge (P7 asynchronous clause); then reset
with the clock and release. Prints `P7TB checks=N bad=M` and `P7TB PASS`/`P7TB FAIL`. Negative controls: the chip
with every `negedge u_reset_sync$rs_sync` removed from its always lists (synchronous reset only), the wrapper with
`.rst_n(rst_n & ena)`, a wrong expected ID: each P7TB FAIL with its own BAD line.

Existing tests changed by W4-H (no check removed): where they require uo_out = 0, `test_chip.ml`,
`test_boundary.exe chip`, `test_boundary_g2.exe chip2`/`reset2` hold CS_n = 1 and SCK = 0 (MOSI random), because MISO
now answers frames and O7; `test_chip.ml` keeps one run with all 8 ui_in bits random, uo_out[6:0], uio_out, uio_oe = 0
and MISO = 0 under rst_n = 0 and in every P7 window; the chip_m and LISTEN checks expect the 2-cycle synchroniser
(V(R) = V(R+1) = 0, then pad(c−2)); `tb_chip.v` keeps random pins and requires uo_out[6:0], uio_out, uio_oe = 0
everywhere, uo_out[7] = 0 under rst_n = 0 and in every P7 window and never X, with CS_n = 1, SCK = 0 in its last 50
cycles.

Runner: step `hostif` (after `boundary2`): every group PASS, every planted defect FAIL in its group, usage errors
rc 2; step `p7ena` (after `chip`). Red run: the stated bad implementation `docs/plans/w4-h/h-bad-impl/` (`host_if.ml`
with the interface of 17.2 and no logic: every output 0, no register) leaves every group WRONG for an assertion and
the committed-chip case of `p7ena` red, no time-limit hit.

### 17.13 Readings used by W4-H (new silent points go to `docs/plans/w4-h/STATUS.txt`)

- A rise detected in the cs_fall cycle is ignored (only a host that violates A.2.2 produces one). (new)
- The stub's record macro is idle with MEN = 0 except for an RDBOOT read; the §9.3 idle row MEN = 1 is the W6
  recorder's. (new)
- `hif_o7_out` is written 0 in cycles with cs_s = 0; it differs from its held value there only if CS_n fell while SCK
  was high (an A.2.2 violation). (new)
- The read map takes PARAM/PARAM2 from the boundary's constant words (equal to the build constants of RD-67). (new)
- RDBOOT's macro read is issued at the rise of bit 0 of byte 3+2j (u06s §1.4 allows any cycle strictly between
  byte_done(2+2j) and byte_done(3+2j)); the harness does not compare that cycle (u06s §2.3). (new)
- `rdb_addr` is 0 when there is no read, so the stub's record macro sees ADDR = 0 in every non-RDBOOT cycle (the
  rec_sram row rule of check_chip.py, section 16.13, stays as it was). (new, added with the code) Since W6-A2 the chip
  has the recorder of section 20 and the `rec_sram` rule is that of 22.6.

## 18. W4-F: the bit engine (written 2026-11-21 before the code, step F1)

Sources: isa.md at tag `s13-w4a`: §2.4 (ISR, OSR) L750-817, §2.7, §3.9.2-3.9.4, §3.15.4 L2467-2479, §4.9 OUTB, §4.10
INB, §4.3 INBC, §4.17 CTL, §4.18 OUTCRC, chapter 6 L4404-5277 (§6.4 slots, order, B1 set; §6.5 transmit; §6.6 receive;
§6.7 NRZI; §6.8 stuffing; §6.9 CRC; §6.10 the pair; §6.11 clock recovery), §7.3.4; the spec-only checklists 04s, 05s,
02s, 03s §7.3, §7.8-7.10, §7.17-7.18; rd RD-14, RD-15, RD-30/RD-89, RD-31, RD-32, RD-33, RD-34, RD-82, RD-84, RD-85,
RD-86; the W4 plan row W4-F, 定3, 定8, 定10. New silent points: 18.9 and `docs/plans/w4-f/STATUS.txt`.

### 18.1 Split: F1 (generic mode) and F2 (USB packet mode)

- **F1** (this step): every engine feature that packet mode does not need, and the parts of the engine both modes
  share: the core side of OUTB, INB, INBC, CTL (both banks), OUTCRC, their side-sets, autopull and autopush with
  NOSTALL (UNDERRUN, OVERRUN), the block sources `outb_blk`/`inb_blk`; TXHOLD with mark F; the five request registers
  (PKT_TX_START and PKT_TX_END are set by CTL and, with PKT_MODE = 0, discarded at their tick); BE_RESET and CRC_INIT;
  the generic slot decision (rows 1-6 of §6.5.2), hold, idle, data, stuff and CRC slots, the OUTCRC latch and the
  generic CRC phase with SLOT_CNT per RD-85; NRZI, bit stuffing, the CRC register (W 1-16), CRC_OK and generic
  STUFF_ERR; the generic receive path (sample, pair no-bit slot, NRZI decode, destuff, RXBIT); the line encoder
  (single-ended and pair, generic mode writes only `out`); LAST_JK; generic clock recovery (single-ended and pair
  trigger) feeding the NCO's `rephase`; `engine_owned`; CTL CLR_PKT; the routing of OUTB/INB between the engine and
  direct vpins.
- **F2** (the next agent): USB packet mode (PKT_MODE = 1): the packet transmit phases SYNC, DATA, PCRC, EOP, ABORT,
  RELEASE (TX_PH codes 1, 2, 4-7), END_P, TXCLS, the packet-idle slot and its TXHOLD discard, the `oe` writes, the
  underrun abort (with the engine's UNDERRUN setter), the line monitor (SE0_CNT, EOPQ, RX_PH, the EOP cycle e and
  its no-bit slot), SYNC_Z, PIDREG, RX_BITS, HB, CRC_BB, STF_PEND, STF_STK, ACC_L, the close (verdict, PKT_EOP,
  BARE_EOP, packet STUFF_ERR/CRC_OK, dribble, status word push), RX_ACCEPT, the receive mask and packet clock
  recovery (forced on, taken with `tick_u`), the ISR/RX-FIFO collisions of the §2.4 table (engine first), bus reset,
  and the removal of the packet registers on a core without packet hardware (PKT_HW, Params). In F1, PKT_MODE = 1
  is reachable (the host write-config OP to BE_PINS) but its slots are a placeholder: every tick with PKT_MODE = 1
  applies the requests of step 2 (BE_RESET, CRC_INIT without CRC_OK; PKT_TX_START, PKT_TX_END, OUTCRC discarded)
  and nothing else (no pin write, no B1 change, delivered). F1's V1 tests do not exercise PKT_MODE = 1 beyond the
  discards.

### 18.2 Where the engine sits and which stub it replaces

`hw/rtl/engine.ml` (new) `Engine.create ?variant ~index scope (i : Signal.t Engine.I.t) : Signal.t Engine.O.t`, one
per core, replaces `Core_stubs.Engine` exactly where the stub is: in `Stubs.Boundary` (`hw/rtl/boundary.ml`), after
`Core_units.create`, reading the unit's outputs and driving the unit's `env<n>_*` engine fields. The unit's
environment stays the engine's interface to the core, so `Core_units.circuit` (the harness's core bench and
`test_core_units`) keeps driving those fields itself (15.10, 16.10). `Core_stubs.Engine` stays in the file, unused
(the record of the state before W4-F). The flattened chip is the same whichever side of the unit's port list the
engine sits on; every engine register is named `core<n>_<name>` (18.6).

### 18.3 Interfaces

**Engine.I** (all from the unit's outputs or the boundary, as held in the current cycle):

| input | bits | from | meaning |
|---|---|---|---|
| `clock`, `rst_sync_n` | 1, 1 | boundary | R+C (section 3.2) |
| `op_reset` | 1 | `Op_decode` reset bit n | per-core RESET OP: clears ①-④ and B1 at the next edge |
| `halted`, `retire`, `dout` | 1, 1, 16 | `Core.O`, env `dout` | CTL, OUTCRC decode (retire and not op_reset); LAST_JK frozen while halted |
| `osr_cnt`, `isr_cnt` | 5, 5 | `Core.O` | block sources |
| `vout` | 4 | `Core.O` | the vpin `out` latches held in x (BE_RESET transmit derivation, RD-33) |
| `txh_wr`, `txh_bit`, `txh_idle` | 1, 1, 1 | `Core.O` (new) | an OUTB to the engine TX vpin retires (not killed by op_reset): TXHOLD ← (bit, valid, kind IDLE iff underrun) |
| `tick`, `tick_u` | 1, 1 | `Nco.O` | tick event (after every suppression) and the unsuppressed tick (F2's receive mask) |
| `vis`, `vis_prev` | 4, 4 | crossbar (core<n>_vis, _vis_prev) | VIS of the core's vpins in this and the previous cycle |
| `shift_ctl`, `be_ctl`, `be_fmt`, `be_pins`, `nco_ctl`, `crc_poly`, `crc_init`, `crc_xorout`, `crc_resid`, `pkt_ctl`, `pkt_cfg` | 14, 5, 10, 6, 8, 16, 16, 16, 16, 1, 6 (16 each until W7-R4, 26.2; the standalone `Engine.circuit` keeps 16-bit ports for them and reads their low bits) | `Cfg_table.O` | configuration ⑤ as held in this cycle |
| `tx_empty`, `rx_full` | 1, 1 | `Fifo.O` (¬txne, ¬rxnf) | block sources |

**Engine.O**:

| output | bits | to | meaning |
|---|---|---|---|
| `outb_blk`, `inb_blk` | 1, 1 | env → core (§5.8) | AUTOPULL ∧ OSR_CNT = 0 ∧ TX empty ∧ ¬NOSTALL; AUTOPUSH ∧ trigger(ISR_CNT, ISR_THR) ∧ RX full ∧ ¬NOSTALL |
| `crcok`, `stufferr`, `pkteop`, `bareeop` | 1 each | env → core conditions 17-20, read map word 9 | the flags ③ (F1: `pkteop` = `bareeop` = 0) |
| `pidreg` | 8 | env → core MOV source 5, `Fifo` PUSH PIDREG, read map word 10 | PIDREG (F1: 0; F2's register) |
| `rxbit` | 1 | env (new) → core INB | RXBIT (B1 register) |
| `out_we`, `out_val`, `oe_we`, `oe_val` | 4 each | env (new) → core | the engine's write of the vpin latches at the edge ending a tick cycle; F1 writes only `out` (`oe_we` = 0) |
| `rephase` | 1 | env → `Nco` | clock-recovery trigger with its enables (generic: CLKREC_EN ∧ ¬TX_EN ∧ RX_EN, PKT_MODE = 0); never read from `tick` (15.11.1) |
| `engine_owned` | 1 | env → `Nco` | a tick in this cycle would be an engine-owned slot (§6.4.1); computed from the state, never from `tick` |
| `flag_set`, `flag_clr` | 2, 2 | env → `Fifo` hooks | F1: `flag_set` = 0 (F2: abort UNDERRUN, collision OVERRUN); `flag_clr` = CTL bank 0 CLR_UNDERRUN [0], CLR_OVERRUN [1] |

**Core.I** gains `cfg_isr_thr` 4, `cfg_osr_dir`, `cfg_isr_dir`, `cfg_autopull`, `cfg_autopush`,
`cfg_tx_idle` (SHIFT_CTL fields), `cfg_tx_en`, `cfg_rx_en` (BE_CTL[0], [1]) from `Cfg_table` in the unit (no `cfg_nostall`:
NOSTALL acts only through the engine's `outb_blk`, `inb_blk`; corrected while coding F1), and `rxbit`,
`eng_out_we` 4, `eng_out_val` 4, `eng_oe_we` 4, `eng_oe_val` 4 from env. **Core.O** gains `txh_wr`, `txh_bit`,
`txh_idle` (to the engine), `apull` (an OUTB retiring with AUTOPULL ∧ OSR_CNT = 0: the FIFO pops iff not empty, else
UNDERRUN), `apush`, `apush_word` 16 (an INB/INBC retiring whose insert triggers with AUTOPUSH: the word is the ISR after
the insert; the FIFO masks it with ISR_THR as for PUSH ISR). **Fifo.I** gains `apull`, `apush`, `apush_word`.
**Env** gains `rxbit`, `eng_out_we`, `eng_out_val`, `eng_oe_we`, `eng_oe_val` (the `--scope D` bench drives them 0
unless it models the engine). Port change (written before the code): no env field is removed; the core and FIFO
tests drive the new inputs as they drive the other engine sources.

### 18.4 The core side (core.ml; isa §2.4, §4.3, §4.9, §4.10, §4.17, §4.18, §5.3)

For an instruction retiring in cycle c and not killed by the per-core RESET OP (fx):
- **OUTB v** (side-set e = d[4], s = d[3:0], as PULLPUSH): `au` = AUTOPULL ∧ OSR_CNT = 0. au ∧ txne: OSR' = TX head,
  CNT' = THR (`apull`, the FIFO pops); au ∧ ¬txne (NOSTALL = 1, else stalled): underrun: OSR, OSR_CNT unchanged,
  output = TX_IDLE, `apull` (the FIFO sets UNDERRUN); otherwise OSR' = OSR, CNT' = OSR_CNT. Not underrun: b =
  OSR'[THR−1] (OSR_DIR = 1) or OSR'[0]; OSR ← (OSR' << 1) mod 2^16 or OSR' >> 1; OSR_CNT ← max(CNT' − 1, 0). Route:
  v = VP_A ∧ TX_EN (held in c) → `txh_wr` (bit, kind IDLE iff underrun); else out[v] ← bit (TX_IDLE on underrun).
- **INB v**: b = RXBIT if v = VP_B ∧ RX_EN, else VIS[v]; **INBC**: b = the condition result (`met`). Insert: LSB-first
  ISR[ISR_CNT] ← b if ISR_CNT < 16 (else discarded); MSB-first ISR ← (ISR << 1) | b; ISR_CNT ← min(+1, 16); trigger =
  ISR_CNT < 16 ∧ ISR_CNT + 1 = THR; BITC ← trigger; trigger ∧ AUTOPUSH: `apush` with the inserted ISR, ISR, ISR_CNT ← 0
  (BITC stays 1; a full RX FIFO with NOSTALL = 1 drops the word and sets OVERRUN in the FIFO).
- **CTL bank 0**: CLR_ISR (ISR, ISR_CNT, BITC ← 0), CLR_OSR (OSR, OSR_CNT ← 0) in the core; CLR_UNDERRUN,
  CLR_OVERRUN through the engine's `flag_clr` (an event in the same cycle wins, 15.9.2); CLR_PKT in the engine.
  Bank 1 and OUTCRC: the engine (18.5).
- **Latches** `out`, `oe`, per bit, highest first: per-core RESET OP (0); the instruction's side-set; its direct write
  (SETV, SETD, SETX, direct OUTB); the engine write (`eng_*_we`); hold (§3.9.3: a direct write beats the engine's).

### 18.5 The engine (F1), per cycle x

Registers (all R+C, reset 0, every one cleared by the per-core RESET OP; names 18.6): TXHOLD (valid, value, idle, f),
REQ (crc_init, be_reset, pkt_tx_start, pkt_tx_end, outcrc 5 bits = valid·16 + (n−1)), CRC_OK, STUFF_ERR, NRZI_ST,
STUFF_CNT 4, CRC_R 16, TX_PH 3, SLOT_CNT 4, CRC_P, RXBIT, LAST_JK. W = CRC_W + 1, mask = 2^W − 1, N = STUFF_RUN + 1.

- Requests (②, RD-15): req(x+1) = op_reset ? 0 : set(x) ∨ (req(x) ∧ ¬tick(x)); OUTCRC: set(x) loads {1, n−1} (a new
  one replaces the pending n); else cleared at a tick iff TX_PH(x) = 0 (handled; latched or discarded).
- TXHOLD (①, RD-86): consumed(x) = tick ∧ transmit ∧ the slot is row 3 or 5. `txh_wr`: valid ← 1, value, idle ←
  the OUTB's, f ← f ∧ valid ∧ ¬consumed. A retiring OUTCRC with PKT_MODE = 0, or CTL PKT_TX_END with PKT_MODE = 1:
  f ← 1 iff valid ∧ ¬consumed. Else consumed: valid ← 0 (value, idle, f kept).
- Tick update (B1 changes only here; step numbers of §6.4.2), with PKT_MODE = 0:
  2. BE_RESET: STUFF_CNT ← 0; NRZI_ST ← line level (transmit derivation iff TX_EN or ¬RX_EN: pair K of out[VP_A],
     out[VP_B] → 1 else 0, single-ended out[VP_A]; receive derivation: pair K → 1 else 0, single-ended VIS[VP_B]);
     CRC_P ← 0; TX_PH = CRC → 0 (SLOT_CNT kept). CRC_INIT: CRC_R ← CRC_INIT ∧ mask, a CRC_OK event. PKT_TX_START,
     PKT_TX_END: discarded. OUTCRC with TX_PH(x) = 0: CRC_P ← 1, SLOT_CNT ← n−1.
  3. Transmit (TX_EN): row 1 STUFF_EN ∧ STUFF_CNT = N: stuff slot (emit INSVAL, STUFF_CNT ← 0; owned); row 2 TX_PH = 3
     (only code 3 is read, RD-34): CRC slot; row 3 valid ∧ f: data or idle slot; row 4 CRC_P: the first CRC slot
     (CRC_R ← (CRC_R ⊕ XOROUT) ∧ mask first; CRC_P ← 0; TX_PH ← 3 unless it is also the last slot); row 5 valid: data
     or idle slot; row 6: hold slot. CRC slot: emit R[W−1] and R ← (R << 1) ∧ mask (CRC_MSB_OUT = 1) or R[0] and R ← R
     >> 1; SLOT_CNT (as seen) = 0 → TX_PH ← 0, SLOT_CNT ← 0, else SLOT_CNT ← −1 (RD-85); a stuff slot leaves SLOT_CNT.
     Data slot bit b: STUFF_EN → STUFF_CNT ← (b = RUNVAL) ? min(+1, 15) : 0 (CRC bits likewise); CRC_EN → CRC_R ←
     crc_step(CRC_R, b), a CRC_OK event. Idle slot: level = DIFF ? J : SHIFT_CTL.TX_IDLE as held in x (R-F1,
     revised 2026-11-22), NRZI_ST ← level. Emitted level
     (data, stuff, CRC): NRZI_EN ? (bit ? NRZI_ST : ¬NRZI_ST) : bit; NRZI_ST ← level. Line: single-ended out[VP_A] ←
     level; pair out[VP_A] ← level, out[VP_B] ← ¬level (VP_A = VP_B: the VP_B value).
     Receive (¬TX_EN ∧ RX_EN): s = VIS[VP_B] (pair: J → 0, K → 1, SE0/SE1 → no-bit slot, owned, nothing else); d =
     NRZI_EN ? (s = NRZI_ST) : s; NRZI_ST ← s; STUFF_EN ∧ STUFF_CNT = N: stuff slot (owned; d ≠ INSVAL → STUFF_ERR
     event; STUFF_CNT ← 0); else data slot: stuff count, CRC (CRC_EN, CRC_OK event), RXBIT ← d.
     Neither: no-direction slot.
- CRC_OK(x+1) = event ? ((V ∧ mask) = (RESID ∧ mask)) (V = CRC_R′, except at a transmit CRC slot: CRC_R after step 2; section 24, W7-R1) : CLR_PKT ? 0 : CRC_OK; STUFF_ERR(x+1) = event ? 1 :
  CLR_PKT ? 0 : STUFF_ERR (an event beats CLR_PKT retiring in x).
- `engine_owned` = (transmit ∧ (row 1 ∨ row 2 ∨ row 4)) ∨ (receive ∧ (pair SE0/SE1 ∨ STUFF_EN ∧ STUFF_CNT' = N)), with
  the step-2 values; `out_we` = tick ∧ transmit ∧ a stuff, CRC, data or idle slot.
- LAST_JK(x+1) = halted ? LAST_JK : J ? 0 : K ? 1 : LAST_JK (VP_A, VP_B whatever DIFF; both modes).
- `rephase` = PKT_MODE = 0 ∧ CLKREC_EN ∧ ¬TX_EN ∧ RX_EN ∧ (DIFF ? (J ∨ K) ∧ state ≠ LAST_JK : VIS[VP_B] ≠
  VIS_PREV[VP_B]) (RD-31, RD-32); the NCO gates it with ¬halted, restart, anchor, FOLLOW.

### 18.6 Names the harness reads (`tools/lockstep/MAPPING.md`, 34 engine items per core)

F1 builds 19 of the 34 under the default names, one register each: `core<n>_txhold_valid`, `_txhold_value`,
`_txhold_idle`, `_txhold_f`, `_req_crc_init`, `_req_be_reset`, `_req_pkt_tx_start`, `_req_pkt_tx_end`, `_req_outcrc`
(5 bits holding the export encoding 16 + (n − 1) while pending, 0 otherwise), `_crc_ok`, `_stuff_err`, `_nrzi_st`,
`_stuff_cnt`, `_crc_r`, `_tx_ph`, `_slot_cnt`, `_crc_p`, `_rxbit`, `_last_jk`. No MAPPING row needs a new or changed
RTL name. The other 15 (`_pkt_eop`, `_bare_eop`, `_end_p`, `_txcls`, `_sync_z`, `_pidreg`, `_rx_bits`, `_hb`, `_crc_bb`,
`_stf_pend`, `_stf_stk`, `_acc_l`, `_se0_cnt`, `_eopq`, `_rx_ph`) are F2's: until F2 they have no RTL node, so MAPPING
section 4 item 5 (const0 for the 34 items while the engine is a stub) would have to narrow to these 15 for the
whole-chip V2 between F1 and F2 (the harness owner's and the main session's decision; not edited here). OUT and OE
stay `core<n>_out`, `core<n>_oe`; UNDERRUN, OVERRUN stay the FIFO's. F1 adds no other register (no `internal` row).
Named wires for debugging (not mapping items): `core<n>_eng_transmit`, `core<n>_eng_receive`, `core<n>_eng_level`.

### 18.7 The B1 set and the rule that names it (§6.4.3, §3.15.4)

Every register `Engine.create` builds is named `core<n>_<s>` with `<s>` in exactly one closed class list:
- B1: `nrzi_st`, `stuff_cnt`, `crc_r`, `tx_ph`, `slot_cnt`, `crc_p`, `end_p`, `rxbit`, `txcls`, `sync_z`, `pidreg`,
  `rx_bits`, `hb`, `crc_bb`, `stf_pend`, `stf_stk`, `acc_l` (70 bits when complete);
- ① `txhold_valid`, `txhold_value`, `txhold_idle`, `txhold_f`; ② `req_crc_init`, `req_be_reset`, `req_pkt_tx_start`,
  `req_pkt_tx_end`, `req_outcrc`; ③ `crc_ok`, `stuff_err`, `pkt_eop`, `bare_eop`; ④ `se0_cnt`, `eopq`, `rx_ph`,
  `last_jk`; ⑤ are `Cfg_table`'s `cfg_0x..` (not in the engine module); ⑥ `learn_*` (W6, not in the engine module).
The rule is checked by `Engine.classify : string -> class option` and V1 (18.8 group `b1`): every register of the
standalone engine circuit classifies, none is unassigned, and an extra unclassified register (the planted defect
`extra_reg`) makes the check red. B1 (behaviour): in every cycle without a tick event and without op_reset every
B1-class register keeps its value (checked every cycle of every group); the planted defect `b1_off_tick` (RXBIT
written in a non-tick receive cycle) is red.

### 18.8 Tests (V1; output and exit codes as in section 9)

- `test/rtl/test_engine.exe GROUP [good|VARIANT]` (new): `Engine.create` alone, every `Engine.I` field a port, against
  `Eref`, a per-cycle transcription of 18.5 from the isa text; in every cycle every output and every register by its
  MAPPING name is compared. Groups: `tx` (data, hold, idle, NRZI, line encode single-ended and pair, VP_A = VP_B,
  TXHOLD overwrite and F, TX_EN = 0 keeps TXHOLD), `stuff` (N 1..8, RUNVAL, INSVAL, saturation and a lowered N,
  receive destuff and STUFF_ERR), `crc` (crc_step, CRC_INIT, CRC_OK, OUTCRC latch, n < W, n > W, n = 1, XOROUT,
  CRC_MSB_OUT 0/1, stuffing inside the CRC phase, TX_EN = 0 suspension, the USB vectors of §6.9.3 and parity of §6.9.4),
  `req` (accumulation, a request in a tick cycle, BE_RESET derivations, OUTCRC pending through a CRC phase and at a
  BE_RESET, PKT_MODE = 1 discards, CLR_PKT against an event), `rx` (single-ended and pair, no-bit slots, NRZI decode),
  `clkrec` (`rephase` single-ended and pair, LAST_JK, enables), `owned` (`engine_owned` for every slot type), `b1`
  (18.7), `random` (biased random inputs, 2 seeds). Planted defects (`Engine.Variant`, one line each), each red in its
  group and in `random`: `nrzi_inverted`, `stuff_off_by_one`, `crc_no_mask`, `xorout_every_slot`, `crc_ok_on_shift`,
  `outcrc_in_crc_phase`, `req_same_tick`, `be_reset_rx_from_latch`, `f_not_kept`, `crc_start_consumes` (the first CRC
  slot consumes TXHOLD; replaces `hold_clears_valid`, which no stimulus could show: a hold slot only has valid = 0),
  `pair_vp_a_wins`, `rx_no_nrzi_update`, `owned_data_slot`, `rephase_while_tx`, `last_jk_se0`, `b1_off_tick`, and
  `extra_reg` (group `b1` only). Added while coding F1: `crc_init_ok_pkt` (a CRC_INIT application with PKT_MODE = 1
  recomputes CRC_OK; §6.5.5 "CRC_OK is not recomputed"), red in `req` and `random`. Added in the V2 fix round
  (2026-11-22): `idle_from_txhold` (the idle slot drives TXHOLD.value, the R-F1 reading before that round), red in
  `tx` and `random`; group `tx` checks SHIFT_CTL.TX_IDLE written between the underrunning OUTB and its tick, both
  ways, and `random` requires the coverage event "idle slot with TX_IDLE <> TXHOLD.value".
- `test_core.exe`: `Core_ref` gains OUTB, INB, INBC, CTL bank 0, side-sets of the four rows, the engine latch write
  and the new outputs; new group `shift` (directed: the §2.4 rules with literal values, autopull, NOSTALL underrun,
  autopush, routing, latch priority) with planted defects `Core.Variant.Outb_lsb_wrong_end` and
  `Core.Variant.Engine_beats_direct`; the existing groups and `random` cover the new words (random also drives the new
  inputs).
- `test_core_unit.exe`: its FIFO transcription gains autopull and autopush; new group `auto` with the planted defect
  `Fifo.Variant.Apush_unmasked`.
- `test_engine.exe chip`: the G2 boundary through its input ports (OPs, M) with programs on two cores: core 0 sends
  0xA7 through OUTB on its engine vpin after CTL CRC_INIT, then its even parity by OUTCRC 1 (the out latch over the
  tick edges, one slot per cycle with NCO_PER 0); core 1 receives a level held on M through INB of RXBIT (VP_B 0,
  RX_EN); planted wiring defect `Boundary.Variant.Rxbit_not_routed` red. As delivered in F1 the chip group does not
  yet cover CTL BE_RESET, `engine_owned` swallowing a CRC tick (TICKP) and re-phasing on an M edge at the boundary
  (unit-level in groups req, owned, clkrec; docs/plans/w4-f/STATUS.txt, not done).
- Runner: step `engine` after `nco` (every group PASS, every planted defect FAIL in its group and in `random`, usage
  errors rc 2); `core` and `coreunit` gain their new groups. Red run: the stated bad implementation
  `docs/plans/w4-f/f1-bad-impl/` (the F1 interfaces with the D1 behaviour: `engine.ml` whose outputs are the stub's
  ties, `core.ml` without the new instruction effects, `fifo.ml` without autopull/autopush) leaves every new group red
  for an assertion, no time-limit hit.

### 18.9 Readings used by F1 (new silent points go to `docs/plans/w4-f/STATUS.txt`)

- R-F1 (revised 2026-11-22 in the V2 fix round; until then it read TXHOLD.value, which the engine V2 run b2,
  f-rf1-idle, contradicted): a single-ended idle slot drives SHIFT_CTL.TX_IDLE as held in the tick's cycle x, not
  TXHOLD.value (§6.5.3 L4865-4866 "single-ended out[VP_A] ← TX_IDLE (SHIFT_CTL field); pair: J"; §6.1 L4435-4436 "The
  engine update of a tick in cycle x is computed from the state in cycle x"; §2.15.2 L1209-1210 "every consumer uses
  the new value from cycle t+1"). TXHOLD.value of an IDLE entry is still loaded with TX_IDLE at the OUTB (§6.5.1 L4815
  "TXHOLD ← (TX_IDLE, valid, kind = IDLE)") and is the MAPPING item `core<n>_txhold_value`; no slot reads it. The
  judgement with every quote: `docs/plans/w4-f/STATUS.txt`, section V2 fix round.
- R-F2: in generic mode the slot decision reads only TX_PH = 3 (CRC); every other code acts as NORMAL (RD-34); the
  OUTCRC latch condition is the literal TX_PH(x) = 0. (RD-34 made concrete)
- R-F3: with TX_EN = 0 and RX_EN = 0 BE_RESET uses the transmit derivation (§6.5.5, RD-33); with TX_EN = 1 the receive
  inputs are not read at all.
- R-F4: `rephase` is not gated by `halted` in the engine (the NCO's `rph` is); LAST_JK holds in every halted cycle and
  updates in the refetch cycle (a running cycle of 15.11). (new)
- R-F5: a stuff slot in a receive tick updates NRZI_ST (§6.6 end: "at every receive data slot and receive stuff
  slot"); a pair no-bit slot does not.
- R-F6 (found while coding F1): a retiring OUTCRC (PKT_MODE = 0) or PKT_TX_END (PKT_MODE = 1) when TXHOLD is not
  valid at edge c+1 (empty, or consumed by a tick in c) leaves F unchanged; §6.5.1 defines only the valid case. F
  with valid = 0 never reaches a pin but is the MAPPING item `core<n>_txhold_f`. (new)
- R-F7 (found while coding F1): until F2, a tick with PKT_MODE = 1 applies step 2 only: BE_RESET with the derivation
  of R-F3 (F1 has no packet slot to give a direction), CRC_INIT loading CRC_R with the CRC_W mask without a CRC_OK
  event (§6.5.5, 18.1); a pending OUTCRC is discarded at a tick with TX_PH = 0, PKT_TX_START/END at every tick. F2
  owns the packet-mode reading. (new, F1 placeholder)

### 18.10 Step F2: USB packet mode (written 2026-11-21 before the F2 code)

Sources as 18 plus isa §2.4 (the same-cycle table L776-789), §6.12 L5278-5387, §6.13 L5388-5666, §6.18.1; checklist
04s sections 5.3-5.5, 13, 14; rd RD-14, RD-33 (with its note on s0), RD-84, RD-85, RD-86, RD-87, RD-88, RD-89. F2
replaces the F1 placeholder of R-F7: with PKT_MODE = 1 every tick now has a packet slot. Generic mode is unchanged.

**18.10.1 Port changes.** `Engine.create ?variant ?params ~index` (params default `Params.w4_w5`). Engine.I gains
`isr` 16 (`Core.O.isr`, for the dribble removal). Engine.O gains `eng_ins`, `eng_ins_bit` (a packet insert into ISR),
`eng_clr` (the engine clears ISR, ISR_CNT, BITC), `eng_close` (a packet close in this cycle), `eng_push`,
`eng_push_word` 16 (the status word into the RX FIFO); `pkteop`, `bareeop`, `pidreg`, `oe_we`, `oe_val`, `flag_set[0]`
(abort UNDERRUN) are now driven (`flag_set[1]` stays 0: the collision OVERRUN comes from the core, below). Env gains
the six `eng_ins` ... `eng_push_word` fields (the `--scope D` bench drives them 0 unless it models the engine). Core.I
gains `eng_ins`, `eng_ins_bit`, `eng_clr`, `eng_close`, `eng_push`; Core.O gains `fw_lost` (a firmware ISR or RX-port
action lost to the engine). Fifo.I gains `fw_lost`, `epush`, `epush_word` 16. Boundary passes `~params` to the engine.
No field is removed.

**18.10.2 PKT_HW (§6.18.1).** On core n with bit n of `params.pkt_hw` clear the engine reads PKT_MODE as 0 whatever
BE_PINS[5] holds (the host write is rejected by `Chip_cfg`, W4-G) and builds none of the 15 packet registers of 18.6;
LAST_JK and the generic engine stay. The W4-W5 build has PKT_HW = 0b111.

**18.10.3 The line monitor (④, per cycle x, values held in x).** running = ¬halted. masked = PKT_MODE ∧ (TX_PH ≠ 0 ∨
(tick_u ∧ REQ.PKT_TX_START ∧ TX_EN ∧ TX_PH = 0)) (§6.13.7 with the unsuppressed tick, RD-89 (1)). on = running ∧
PKT_MODE ∧ RX_EN ∧ ¬masked. SE0, J: the raw pair state of VP_A, VP_B whatever DIFF. Halted: SE0_CNT, EOPQ hold
(R-F8); running and not on: both ← 0; on and SE0: SE0_CNT ← min(+1, 63), EOPQ ← EOPQ ∨ (SE0_CNT + 1 ≥ max(SE0_MIN, 1))
with SE0_MIN = PKT_CFG[5:0]; on and not SE0: both ← 0. e = on ∧ EOPQ ∧ ¬SE0 (RD-88); valid = J in e. In e: RX_PH ≠ 0:
close (18.10.6); RX_PH = 0 and valid: BARE_EOP ← 1.

**18.10.4 Step 2 with PKT_MODE = 1** (order BE_RESET, CRC_INIT, PKT_TX_START; END_P latched): start =
REQ.PKT_TX_START ∧ TX_EN ∧ TX_PH = 0 (else discarded): TX_PH ← 1 (SYNC), SLOT_CNT ← 7, NRZI_ST ← 0 (J), STUFF_CNT ←
0, RX_PH ← 0, SYNC_Z ← 0, CRC_OK, STUFF_ERR, PKT_EOP, BARE_EOP cleared (an event beats a clear). REQ.PKT_TX_END with
TX_PH = 2 (DATA) in x: END_P ← 1 (else discarded). Direction of the tick: transmit iff TX_PH ≠ 0 ∨ start; else
receive iff RX_EN; else packet idle. BE_RESET's level: the receive derivation for a receive slot, the transmit
derivation otherwise (s0 included, RD-33). CRC_INIT: CRC_R ← CRC_INIT ∧ mask(CRC_W), no CRC_OK event (F1). OUTCRC:
discarded at a tick with TX_PH = 0 (F1). A tick that is not a transmit slot discards a valid TXHOLD (valid ← 0; a
consumption for RD-86), whatever TX_EN (§6.12.5).

**18.10.5 Transmit slots** (values after step 2; N = 6, run value 1, inserted 0, NRZI always; class = TXCLS, token
01, data 11; W = 16 for data, 5 for token; mask_W = 2^W − 1). Stuffing applies in SYNC, DATA, PCRC and in EOP with
SLOT_CNT = 2 (RD-85 (c)). First matching row:
1. stuffing applies ∧ STUFF_CNT = 6: stuff slot: emits 0, STUFF_CNT ← 0, SLOT_CNT kept (owned).
2. TX_PH ∈ {SYNC 1, EOP 4, ABORT 5, RELEASE 6, PCRC 7}: the phase's slot (owned). SYNC: bit = (SLOT_CNT = 0), counted.
   PCRC: emits CRC_R[W−1], CRC_R ← (CRC_R << 1) ∧ mask_W, counted. EOP: SLOT_CNT ≠ 0 SE0 (A ← 0, B ← 0), = 0 J (A ← 0,
   B ← 1); NRZI_ST and STUFF_CNT kept (RD-84). ABORT: the line level NRZI_ST is written, NRZI_ST and STUFF_CNT kept.
   RELEASE: oe ← 0, TX_PH ← 0, SLOT_CNT ← 0. Each phase slot: SLOT_CNT = 0 ends the phase (SYNC → DATA with 0, PCRC →
   EOP with 2, ABORT → EOP with 2, EOP → RELEASE with 0), else SLOT_CNT ← −1 (RD-85 (b)).
3.-6. TX_PH = DATA (2): row 3 valid ∧ F, row 4 END_P, row 5 valid, row 6 otherwise. Rows 3 and 5 with kind DATA: data
   slot (delivered); with kind IDLE, and row 6: the underrun abort. Row 4 (owned), END_P ← 0: PID complete (SLOT_CNT =
   8) and class token or data: the first PCRC slot, CRC_R ← (CRC_R ⊕ mask_W) ∧ mask_W, then as a PCRC slot from that
   value (RD-87), SLOT_CNT ← W − 2, TX_PH ← 7; otherwise the first EOP slot (SE0), SLOT_CNT ← 1, TX_PH ← 4.
   Data slot, bit b = TXHOLD.value: counted; NRZI; TXHOLD consumed; SLOT_CNT = s < 8: s = 0 TXCLS[0] ← b, s = 1
   TXCLS[1] ← b, s = 7 CRC_R ← 0x1F (token) or 0xFFFF (data), SLOT_CNT ← s + 1; s = 8: CRC_R ← crc_step of the class
   (poly 0x05 / 0x8005, mask_W) for token and data. Abort (owned): TX_PH ← 5, SLOT_CNT ← 5, UNDERRUN set (`flag_set[0]`),
   TXHOLD consumed, END_P ← 0, NRZI_ST written as in an ABORT slot.
   TX_PH = 3 in packet mode (only after the host error of §6.2.3): a transmit slot that changes nothing (delivered).
"Counted": STUFF_CNT ← (bit = 1) ? min(+1, 15) : 0. Emitted level = bit ? NRZI_ST : ¬NRZI_ST, NRZI_ST ← level. Line:
level 1 K (A ← 1, B ← 0), 0 J; DIFF = 0 writes only VP_A (its pair value); VP_A = VP_B with DIFF: the VP_B value. oe:
OE ← 1 at s0 (the tick that applies the start), OE ← 0 at the release slot, on VP_A and with DIFF also VP_B (R-F11).

**18.10.6 Receive slots** (RX_EN, not transmit). s = pair K → 1 else 0 (DIFF), else VIS[VP_B]. No-bit slot (owned,
no B1 change): DIFF ∧ (SE0 ∨ SE1), or e (18.10.3). d = (s = NRZI_ST after step 2); NRZI_ST ← s on data and stuff
slots. Stuffing applies iff RX_PH ≠ 0: STUFF_CNT = 6 is a stuff slot (owned): d = 1 sets STF_PEND, STUFF_CNT ← 0.
Data slot: RXBIT ← d, counted while stuffing applies, then by RX_PH:
- HUNT: d = 0: SYNC_Z ← min(+1, 3); d = 1 with SYNC_Z = 3: SYNC detected: RX_PH ← 1, RX_BITS ← 0, SYNC_Z ← 0, PIDREG ←
  0, STUFF_CNT ← 1, STF_PEND, STF_STK ← 0, the four flags cleared; d = 1 otherwise: SYNC_Z ← 0.
- PID: PIDREG ← {d, PIDREG[7:1]}, RX_BITS ← +1; at the 8th bit (RX_BITS[2:0] = 7) with the new class c =
  PIDREG'[1:0]: CRC_R ← 0x1F (token) / 0xFFFF (data); data: ACC_L ← PKT_CTL[0]; token, or data with the new ACC_L
  = 1: `eng_clr`; STF_STK ← STF_STK ∨ STF_PEND, STF_PEND ← 0; RX_PH ← 2; RX_BITS ← 0.
- PAYLOAD (class c = PIDREG[1:0], bytes = RX_BITS[6:3], bit = RX_BITS[2:0] as held): token and data: CRC_R ←
  crc_step of the class; RX_BITS[2:0] ← +1; bit = 7: bytes ← min(+1, 15), CRC_BB ← (CRC_R' = 0x000C token / 0x800D
  data; 0 otherwise), STF_STK ← STF_STK ∨ STF_PEND, STF_PEND ← 0. Token: `eng_ins` of d iff ¬STF_STK ∧ (bytes = 0 ∨
  (bytes = 1 ∧ bit < 3)). Data with ACC_L = 1: HB ← {d, HB[15:1]}; `eng_ins` of HB[0] iff ¬STF_STK ∧ bytes ≥ 2.
**Close** (cycle e, RX_PH ≠ 0; `eng_close`), with the values held in e: verdict = 0 in PID; token: bytes = 2; data:
2 ≤ bytes ≤ 10; handshake, special: bytes = 0; each also ∧ CRC_BB (token, data) ∧ pid_ok ∧ ¬STF_STK ∧ valid; pid_ok =
(PIDREG[3:0] = ¬PIDREG[7:4]). CRC_OK ← verdict, STUFF_ERR ← STF_STK, PKT_EOP ← 1 (events), RX_PH ← 0. Data class with
ACC_L = 1 in PAYLOAD (R-F10): `eng_push` of {STF_STK, verdict, PIDREG[3:2], n, (verdict ∧ n odd) ? ISR'[7:0] : 0} with
n = bytes − 2 (0 if bytes < 2), ISR' = ISR with the bits at positions ≥ max(ISR_CNT − t, 0) cleared, t = RX_BITS[2:0];
and `eng_clr`. Flags: an event (close, bare EOP, generic events) beats a clear (CTL CLR_PKT, SYNC detection, start).
`rephase` = generic (F1) ∨ (PKT_MODE ∧ RX_EN ∧ ¬masked ∧ trigger) (§6.11: forced on, whatever CLKREC_EN and TX_EN).
`engine_owned` adds the packet slots marked owned above (transmit: rows 1, 2, 4 and the abort; receive: no-bit and
stuff), from the state of the cycle.

**18.10.7 The core and the FIFO (isa §2.4 table, RD-14; engine first).** eng = `eng_ins` ∨ `eng_clr` ∨ `eng_push`.
A firmware insert (INB, INBC) or RX push (PULLPUSH push of any source) retiring with eng: not performed, `fw_lost`.
MOV ISR or CTL CLR_ISR with `eng_clr` ∨ `eng_close`: not performed, `fw_lost` (R-F9); with `eng_ins` alone: the clear
first, then the engine bit inserted into src (MOV) or 0 (CLR_ISR) with ISR_CNT before = 0. Engine inserts are
ordinary inserts (ISR_DIR, ISR_THR, BITC, autopush with AUTOPUSH; `apush` of the core) and never stall. `eng_clr`:
ISR, ISR_CNT, BITC ← 0 (beats an insert of the same cycle, which cannot coincide). The FIFO: push = (firmware push ∧
¬fw_lost) ∨ apush ∨ epush; epush pushes `epush_word` unmasked; OVERRUN event = (push ∧ full) ∨ fw_lost.

**18.10.8 Names.** The 15 registers of 18.6 under their default names, one register each, widths of §6.4.3 (`rx_bits`
7 = [6:3] bytes, [2:0] bit; `txcls` 2; `sync_z` 2; `se0_cnt` 6; `rx_ph` 2; `hb` 16; `pidreg` 8; the others 1).
MAPPING section 4 item 5 (const0 for the 34 items) is no longer needed for the engine (harness owner's edit).
Debugging wires: `core<n>_eng_ptx`, `core<n>_eng_prx`, `core<n>_eng_masked`, `core<n>_eng_mon_e`.

**18.10.9 Tests (V1).** `test_engine.exe`: Eref transcribes 18.10.3-18.10.6; `step` gains `tick_u`. New groups
`ptx` (SYNC, the ACK cycle table of 04s 13.3 s0-s20, token and data with their CRC and stuffing, a stuff slot before
the EOP, PKT_TX_END before the PID is complete, packet-idle discard, DIFF = 0), `abort` (rows 3/5 IDLE and 6, END_P,
UNDERRUN, owned), `mon` (SE0_MIN 0/1/22, EOPQ after an invalid EOP, bare EOP, halted hold, RX_EN = 0), `prx` (SYNC
with 3-8 zeros, PID, token insert of 11 bits, data hold-back, stuff error in PID and payload, CRC_BB), `close` (the
verdict table, dribble t = 0..7, the status word, ACC_L = 0, close in PID), `mask` (s0 combinational with tick_u, the
release, no re-phase while masked, packet clock recovery forced on), `pkthw` (index 1 of PKT_HW 0b001: no packet
register, PKT_MODE read as 0); `random` adds packet-mode stimulus and coverage of the packet slots. Planted
(Engine.Variant), each red in its group and in `random` (pkthw: its group only): `pcrc_not_inverted`,
`eop_writes_nrzi`, `no_stuff_before_eop`, `idle_keeps_txhold`, `abort_delivered`, `abort_keeps_end_p`,
`se0_qual_late`, `eopq_kept_invalid`, `monitor_runs_halted`, `sync_two_zeros`, `pid_msb_first`, `token_12_bits`,
`no_holdback`, `stf_stk_new`, `verdict_crc_now`, `dribble_kept`, `status_byte_even`, `mask_no_s0`,
`pclk_needs_clkrec_en`, `start_keeps_rx`, `pkt_regs_everywhere`. Expectation changes (each its own commit with
the reason): `make_env`'s missing inputs [] (F2 reads tick_u, pkt_ctl, pkt_cfg); group `b1` 34 registers; group
`clkrec` PKT_MODE = 1 re-phases (forced on). `test_core.exe` group `pktisr` (the collision table with literal values)
with planted `Core.Variant.Fw_insert_beats_engine`, `Clr_drops_engine_bit`; `test_core_unit.exe` group `epush` with
planted `Fifo.Variant.Fw_push_kept`. `test_engine.exe chip` adds core 2 sending an ACK packet (pair, the out and oe
latches over the 20 ticks) and core 1 receiving one through M (PKT_EOP, CRC_OK, PIDREG 0xD2 in the read map);
planted `Boundary.Variant.Pidreg_not_routed`. Red run: `docs/plans/w4-f/f2-bad-impl/` (the F2 interfaces with the
F1 behaviour: engine.ml with PKT_MODE = 1 as the R-F7 placeholder and the new outputs 0, core.ml and fifo.ml ignoring
the new inputs) leaves every new group red for an assertion.

**18.10.10 Readings used by F2** (also in `docs/plans/w4-f/STATUS.txt` for main):
- R-F8: while the core is HALTED the monitor's SE0_CNT, EOPQ and RX_PH hold (H-FREEZE, §6.4.3 last paragraph); "held at
  0 while off" applies to running cycles. (new)
- R-F9: any packet close blocks a same-cycle MOV ISR or CTL CLR_ISR (§2.4 row "a packet close ... the close acts
  alone"), also a close that does not touch ISR; a firmware insert or push is blocked only by an engine insert, clear
  or push. (new, literal)
- R-F10: dribble removal and the status word happen only at a close in PAYLOAD of a data packet with ACC_L = 1; other
  closes leave ISR alone (§6.13.4: the dropped bits reached ISR only through HB, which runs only with ACC_L = 1). (new)
- R-F11: OE ← 1 is written only by the s0 slot and OE ← 0 only by the release slot (§6.12.2 "at the first slot"). (new)
- R-F12: TXCLS is written only by the first two PID bits; PKT_TX_START does not clear it. (new)
- R-F13: engine inserts follow ISR_DIR and ISR_THR as INB does, tokens included (§6.13.4 "Other settings are legal;
  the engine then inserts by the INB rules"). (literal)
- R-F14: with PKT_MODE = 1 and TX_PH = 3 (host error only) a transmit slot changes nothing; R-F7 is replaced by 18.10.

**18.10.11 As delivered (F2, 2026-11-21; differences from 18.10.9 as written before the code).**
- Chip group: core 1's PIDREG is checked through the firmware (WAIT PKTEOP; MOV X, PIDREG: X = 0xD2) and the node
  core1_pidreg, not through the host read map; core 2's out and oe latches are sampled after each of its 20 ticks.
- `random`: part 1 is the F1 loop with its stimulus unchanged (20000 cycles); part 2 (30000 cycles, a second
  generator) is the packet-mode stimulus. While a transmit is fed by OUTB, no tick follows a tick in the next cycle
  except rarely (the OUTB of that cycle refills TXHOLD, as firmware with WAIT TICK does); a quarter of the transmits
  send PID bits 0, 0 and 6k ones, a quarter a token whose wire ends with a run of six (the stuff slots before row 4
  and after the PCRC; both counted as coverage).
- `test_core.exe random` and `test_core_unit.exe random` also drive the engine's ISR strobes (and, in the latter, the
  status push and word) from a fourth generator; the D1, D2 and F1 stimulus is unchanged.
- Planted defects by group: `ptx` pcrc_not_inverted, eop_writes_nrzi, no_stuff_before_eop, idle_keeps_txhold;
  `abort` abort_delivered, abort_keeps_end_p; `mon` se0_qual_late, eopq_kept_invalid, monitor_runs_halted; `prx`
  sync_two_zeros, pid_msb_first, token_12_bits, no_holdback, stf_stk_new; `close` verdict_crc_now, dribble_kept,
  status_byte_even; `mask` mask_no_s0, pclk_needs_clkrec_en, start_keeps_rx; `pkthw` pkt_regs_everywhere.

## 19. Three small items of 2026-11-22 (package `docs/plans/w4-a1x/`; main-session rulings 41, 45, 49; written before the code)

Citations are isa.md at tag `s13-w4a`. Each item: this text first, then a test red on the code before the change
(recorded in `docs/plans/w4-a1x/bm-runs.txt`), then the change, then green.

### 19.1 Core-variant passthrough at the boundary and the chip (ruling 41)

Interface (optional arguments added; every existing call keeps its meaning):

```
Boundary.create       ?variant ?core_variants ?params ?shadow storage scope i
Boundary.hierarchical ?variant ?core_variants ?params ?shadow storage scope i
Boundary.circuit      ?variant ?core_variants ?params ?storage ?shadow ()
Chip.create           ?design_id ?core_variants cfg scope i
Chip.circuit_with_id  ?core_variants ~design_id cfg
Chip.circuit          ?core_variants cfg
  core_variants : Core_units.Variants.t   default Core_units.Variants.good
```

- `Boundary.create` passes `core_variants` to `Core_units.create ~variants` (15.10.1): the planted block variants of
  the core, `Cfg_table`, `Fifo`, `Timer`, `Divergence`, `Nco`, `Mode_init` (applied to all three units) and the
  `Wiring` defects of 15.10.3; the `Evt` variant follows `Core.Variant.evt core` as in 15.10.1. `Chip.create` passes
  it to `Boundary.hierarchical`, `Chip.circuit` and `circuit_with_id` to `Chip.create`. Nothing else reads it: the
  boundary's own planted defects stay `?variant` (`Boundary.Variant`); the bit engine (`Engine.create`, 18.2), the
  boundary blocks of 16.2/16.9 and host_if take no variant from it.
- Default: without the argument, or with `Core_units.Variants.good`, every circuit is the one before this change; the
  product Verilog `tt/src/protoemu_chip.v` stays byte-identical (V0, section 5).
- Use (the harness's `--rtl cyclesim`, `docs/plans/w4-chip-v2/README.md` 5.1; W4-L):
  `Boundary.circuit ~core_variants:{ Core_units.Variants.good with core = Core.Variant.Jk_swapped } ()`. The names of
  the planted values are the lists `Core.Variant.planted` (15.8) and those of 15.9.6, 15.11.3, 15.12.4 and
  `Core_units.Wiring.planted`. The same record on `Chip.circuit ~core_variants cfg` gives a chip (Cyclesim, or Verilog
  through `Rtl.output`) with that defect: a test or measure build, never written to `tt/src`.
- Tests (`test/rtl/test_boundary_g2.exe`, output and exit codes as in section 9):
  - `corevar [good|jk_swapped]`: `Boundary.circuit` through its OP ports only (as group `bound`). Four cases, each on
    a fresh boundary after the scrub: VPIN_IN = 0x0021 (INSEL0 = 1, INSEL1 = 2) and BE_PINS = 0x0004 (VP_A = vpin 0,
    VP_B = vpin 1) on every core; on every core the program `0x00 JMP J, 0x10`, `0x01 JMP K, 0x20`,
    `0x02 JMP ALWAYS, 0x30` and the parking words `JMP ALWAYS, t` at t = 0x10, 0x20, 0x30; M[1] = a, M[2] = b held from
    the boot on (so VIS[VP_A] = a, VIS[VP_B] = b); START of the three cores; within 40 cycles every core's PC reaches
    one of 0x10, 0x20, 0x30, and it must be 0x10 for (a, b) = (0, 1) (J), 0x20 for (1, 0) (K), 0x30 for (0, 0) (SE0)
    and (1, 1) (isa §6.10.1, §2.9.2 indices 14-16, §4.2); it is still there 4 cycles later. `good` builds with
    `~core_variants:Core_units.Variants.good` and must PASS; `jk_swapped` builds with
    `{ Core_units.Variants.good with core = Core.Variant.Jk_swapped }` and must FAIL (J and K exchanged on every core).
    Any other variant name is a usage error (rc 2).
  - `corevar_chip` (no variant; must PASS): the Verilog of `Chip.circuit Chip.Config.synth` generated twice in one
    process is identical (so the comparisons are meaningful), the Verilog with `~core_variants:Core_units.Variants.good`
    is identical to it, and the Verilog with Jk_swapped differs from it.
- Runner: step `boundary2` adds `corevar` PASS, `corevar jk_swapped` FAIL, `corevar_chip` PASS and the usage error.
- Red run: the stated bad implementation `docs/plans/w4-a1x/bad-impl/` (`boundary.ml`, `chip.ml` with the new
  argument accepted and dropped, the behaviour before this change) leaves `corevar jk_swapped` passing and
  `corevar_chip` failing ("did not reach").

### 19.2 NCO_CTL stored bits (ruling 49)

The check (the result is recorded below once measured): what the isa stores, what an unstored bit reads, what a write
of 0xFF leaves, against the RTL's `core<n>_cfg_0x06` (15.9.1), and whether the product netlist keeps a flip-flop for
an unstored bit. Flip-flop count: `docs/plans/w4-a1x/ncoctl-ff.sh` runs yosys (protoemu-hdl image) on
`tt/src/protoemu_chip.v` and on the FOLLOW_RTL 1 measure build (`gen.exe test`, `measure/protoemu_chip_follow1.v`),
the macros read as blackboxes, and counts the flip-flop cells that drive the wire `u_boundary$core<n>_cfg_0x06`
(n = 0-2) twice: after `proc; techmap` without optimisation (must be the declared width, 8: the counter sees the
constant bits when they exist) and after `synth -flatten -top protoemu_chip` (5 on every core of the product; 5 on
every core of the FOLLOW_RTL 1 build, corrected 2026-11-22 from the stated 6 on core 0, see below). Output `NCOCTL-FF
<build> <stage> <reg> ff=N want=W OK|WRONG`, `NCOCTL-FF SUMMARY ok=N wrong=M`, `NCOCTL-FF RESULT PASS|FAIL`; exit 0
iff M = 0.

Corrected expectation (run red1, `docs/plans/w4-a1x/bm-runs.txt`): the FOLLOW_RTL 1 build after `synth` has 5
flip-flops on `core0_cfg_0x06`, not 6. Reason: in that build the reader of NCO_CTL[1] (FOLLOW_EN) that 15.12 names is the Nco's
`follow = follow_en ∧ mode ∧ accept` (15.12), and `accept` comes from the `Core_stubs.Shadow` stub, `rst_sync_n ∧ 0`,
which Hardcaml keeps (unfoldable) but yosys folds to 0; the flip-flop then drives nothing and `synth` removes it. The
count after `synth` therefore cannot show whether the RTL stores FOLLOW_EN in that build; a stage `keep`, added after this
correction, is meant to.

Stage `keep` (added 2026-11-22, before its run): `setattr -set keep 1` on the three wires `*core<n>_cfg_0x06`, then the
same `synth`. A kept wire keeps its driving flip-flops without a load; a flip-flop whose D is the constant 0 (its reset
value) is still replaced by the constant (`opt_dff`). So the count is the number of bits the RTL stores: 5 on every
core of the product, 6 on core 0 (0x00F3: FOLLOW = FOLLOW_RTL ∧ SHD_PRESENT[0]) and 5 on cores 1, 2 of the FOLLOW_RTL 1
build.

Result (2026-11-22, runs red1 and green1 of `docs/plans/w4-a1x/bm-runs.txt`; the RTL is right, no change):

- isa, NCO_CTL row of §2.15.3 (L1238-1240): "[0] CLKREC_EN", "[1] FOLLOW_EN (reads 0 unless FOLLOW is in RTL on this
  core)", "[7:4] CLKREC_ADV"; bits [3:2] and [15:8] are not listed. L1202-1203: "Reserved bits have no storage:
  writes ignore them, and the assembler and driver write 0." §4.16 (L3337-3338): "FOLLOW_EN reads 0 and ignores
  writes where FOLLOW is not implemented. Reserved bits of a register have no storage." L1199-1200: "Firmware cannot
  read configuration (CFGR is reserved). The host cannot read configuration back". RD-82: a bit the field table does
  not list is reserved: not stored, writes ignored, reads 0; NCO_CTL 0x00F3 on a core with FOLLOW (FOLLOW_RTL = 1 ∧
  SHD_PRESENT[n]), else 0x00F1.
- So the stored bits are 0 and 7:4, and 1 on a core with FOLLOW. An unstored bit reads 0. Neither firmware nor the
  host can read configuration, so "reads" means the logical value: the model's state, which V2 and the MAPPING.md
  row `core<n>.CFG.0x06 node core<n>_cfg_0x06` compare. A write of 0xFF (or 0xFFFF) leaves 0x00F1, or 0x00F3 with
  FOLLOW.
- RTL (15.9.1): `core<n>_cfg_0x06` is 8 bits wide (msb(mask) + 1) and its next value is masked with 0x00F1 or
  0x00F3. Bits 3:1 (bits 3:2 with FOLLOW) therefore have D = 0 and reset value 0: they are 0 in every cycle. The
  16-bit logical value is the register zero-extended, so the unstored bits 15:8 also read 0. Tests already in the
  runner: `test_core_unit cfg` writes 0xFFFF to every address and requires `nco_ctl` = 0x00F1 (core 0, FOLLOW_RTL 0);
  `test_core_units follow` requires FOLLOW_EN to be stored (0x0002) on the FOLLOW_RTL 1 core 0.
- Flip-flops: 8 bits declared (stage noopt) and 5 after synthesis on every core of the product, so no flip-flop is
  spent on an unstored bit. With the wires kept (stage keep) the count is the number of bits the RTL stores: 5 on
  every product core; 6 on core 0 and 5 on cores 1 and 2 in the FOLLOW_RTL 1 build.
- Why the RTL keeps the 8-bit register: narrowing it, for example to separate registers for [0] and [7:4], would
  change the node and width that the MAPPING.md row compares. It would not change the netlist, because synthesis
  already removes the constant bits.
- Side result (stat lines of run green1): after plain `synth` the FOLLOW_RTL 1 build has the same flip-flop counts as
  the product (2374 `$_DFFE_PN0P_`, 264 `$_DFF_PN0_`, 6 `$_DFF_PN1_`) and 28302 cells against 28288. Its FOLLOW logic
  folds away together with the stub's `accept`, so that build does not measure the area of FOLLOW after yosys
  synthesis (with the three wires kept: 2375 `$_DFFE_PN0P_`, 28332 cells).

### 19.3 check_chip.py: the per-edge verdict and the coverage assertion (ruling 45)

Role 丁's blind cases (`docs/plans/w4-ding2/README.md` part B, run `raw/b-r1-20261121191700.txt`) found the checker
looser than 16.13 in one place (B16) and stricter in another (G05); I01 asked whether 16.12 is a rule. Ruling 45:

- B16 (stricter): the three program macros have the same number of SPYE rows and, row by row, the same MEN, WEN, REN,
  ADDR and DIN in every row (ADDR also in reset and IDLE rows, where §3.3.3 has don't care: the RTL drives one value to
  all three, 16.9.2, 16.12).
- I01 (stricter): 16.12 "DIN = 0 outside scrub and program writes" is the RTL's contract, so in a chip without OPs DIN
  = 0 in every program-macro row, reset rows (MEN = WEN = REN = 0) included; a reset row with DIN ≠ 0 is a failure.
- G05: the per-edge verdict requires the sequence of 16.13 (first row RESET; RESET is followed by RESET or SCRUB 0;
  SCRUB a by SCRUB a+1 (a < 255), IDLE (a = 255) or RESET; IDLE by IDLE or RESET; no x or z), at least one complete
  scrub (a SCRUB 255 row) and at least one IDLE row, and no longer "at least two scrub starts": a log with one reset
  phase, one full scrub and IDLE rows passes.
- Coverage (moved out of the verdict, not dropped): step `chip` of the runner asserts on the real spy logs of
  `tb_chip.v` (cases `committed` and `follow1`), after `check_chip.py` passed them, that every program macro shows at
  least two scrub starts (SPYE rows with MEN = WEN = 1, REN = 0, ADDR = 0; `tb_chip.v`'s second reset at cycle 80
  restarts the scrub in progress): one line `OK chip <name> coverage: scrub starts ...` or `WRONG`.
- New negative controls of step `chip`, planted copies of the committed run's spy log: `neg_log_addr_differ` (macro 1's
  last IDLE row with another ADDR) and `neg_log_din_reset` (macro 0's first reset row with DIN = 0001) must make
  `check_chip.py` exit 1 with a `CHIP FAIL` line; `cover_one_start` (the committed log without each program macro's
  first, interrupted scrub: reset rows, one full scrub, IDLE rows) must pass `check_chip.py` (exit 0) and make the
  coverage assertion red.
- `check_chip.py`'s output lines and exit codes are unchanged (section 8, 16.13).
- Red: role 丁's runner `docs/plans/w4-ding2/run-b.sh` on the checker before this change (G05 and B16 disagree; I01,
  whose expected verdict is FAIL since ruling 45, disagrees as well) and the three new controls of step `chip` on that
  checker. Green: all 48 of role 丁's cases agree; the new controls are red as required.

## 20. W6-A1: the recorder core (`hw/rtl/recorder.ml`; written 2026-12-01 before the code, package `docs/plans/w6-a1/`)

Sources: `docs/specs/tape.md` (sha256 prefix cc8eacd6c777028a, the text of 4b190356; lines below are its lines) §2.3,
§2.5, §4.3-§4.4, §5.1-§5.8, §6.1-§6.3, §7, §8.1-§8.6, §9.2-§9.4, §9.6; `docs/specs/isa.md` at w6 1081d49e (§1.8 L489-492,
§2.17 L1376-1388, A.6.10-A.6.14 L10450-10563, A.9 L10696-10697, A.10.3 L10751-10781); rd RD-51, RD-73, RD-76, RD-108,
RD-109; the brief `docs/plans/w6-understand/u2s-rtl-spec.md` item G, IQ-4, IQ-6. The trace-port serializer, the mapping
interlock (tape §10), the wiring into the chip and the structural naming are W6-A2's: in this package the chip keeps
`Stubs.Recorder` and `tt/src/protoemu_chip.v` does not change. Cycle notation isa §1.8: cycle c runs from edge c to
edge c+1; a register written in c holds the new value from c+1; "held" = the value a register shows in c.

### 20.1 Files and entry points

| file | what |
|---|---|
| `hw/rtl/recorder.ml` (new) | `Recorder.create ?variant ?params ?design_id storage scope i`; `Recorder.hierarchical` (module `protoemu_recorder`, instance `u_recorder`, as the stub); `Recorder.circuit ?variant ?params ?design_id ?storage ()` (flattened, name `protoemu_recorder`; storage default the good Cyclesim stand-in): the V1 test circuit and, with `Macro Ties.product`, the Verilog of the lint step and of the route-A synthesis; `Recorder.Variant` (planted defects, tests only, 20.7) |
| `test/rtl/recorder/` (new) | `test_recorder.exe GROUP [good\|VARIANT]` (20.8); `gen_recorder.exe DIR` writes `DIR/protoemu_recorder.v` (the macro view, never committed) |

The record macro stays inside the core, instance `rec_sram` (RD-76), type `RM_IHPSG13_1P_512x16_c2_bm_bist` at record
depth log2 9 (256x16 at 8), with the tie-offs of `Sram.Ties.product` (`A_BM = 16'hFFFF`, `A_DLY = 1`, every BIST input
0; tape L1204). S_rec = 2^(record depth log2); every width below is for any accepted depth (product: S_rec 512).

### 20.2 Ports

| dir | name | bits | meaning |
|---|---|---|---|
| in | `clock`, `rst_sync_n` | 1, 1 | clk; the synchronised reset (isa §2.17) |
| in | `m` | 13 | M(c) = V(c) AND NOT mask(c), formed outside (`chip_m`; tape L280, RD-40) |
| in | `op_valid`, `op_type`, `op_addr`, `op_data` | 1, 3, 10, 16 | OP(c), the OP bus (tape L327-341) |
| in | `uo_out_lo`, `uio_out`, `uio_oe`, `pc`, `osel_uo` | 7, 8, 8, 24, 35 | the boundary outputs folded into Q (tape L800-811): core n's PC at [8n+7:8n], pad k's `uo_out` select at [5k+4:5k] |
| in | `cnt` | 32 | CNT(c), the boundary cycle counter (tape L206, L488) |
| in | `arm`, `recclose`, `mark`, `mark_tag`, `reccfg` | 1, 1, 1, 16, 1 | host_if strobes in their action cycle, tag valid with `mark` (17.2) |
| in | `reccfg_pair` | 9 | the REC_CFG1[8:0] that the RECCFG of this cycle writes, valid with `reccfg` (not a host_if port yet: 20.6 (a)) |
| in | `p_stream`, `p_boot`, `pair_cfg` | 3, 3, 9 | REC_CFG0[8:6] (P_STREAM − 8), REC_CFG0[11:9] (P_BOOT − 8), REC_CFG1[8:0], as held (host_if `rec_cfg0`, `rec_cfg1`, 17.2; RD-51; isa L10756-10774) |
| in | `rdb_req`, `rdb_addr` | 1, 9 | the RDBOOT word read (17.6); at depth 8 the low 8 address bits are used |
| in | `may_consume` | 1 | from the trace port (W6-A2): TRACE_EN = 1 and the mapping interlock of tape §10.4 hold, from the values held in this cycle (RD-108) |
| in | `ser_ready`, `ser_idle` | 1, 1 | from the trace serializer (W6-A2): idle or in the last cycle of the last beat of its word (tape L1183-1184); idle |
| out | `rec_state`, `rec_ovf`, `chain_empty`, `rec_wcnt`, `rec_dout` | 2, 1, 1, 10, 16 | REC_STAT.STATE, OVF, CHAIN_EMPTY, REC_WCNT, the macro's DOUT (to host_if, 17.2) |
| out | `take` | 1 | the serializer takes the word in DOUT in this cycle (tape L1181-1184); it loads `rec_dout` into its shift register |

The core reads every bit of every input (lint, 9.1, 15.7); the stub's inputs `mask`, `ran`, `busy` are not inputs of the
core (M arrives masked; ARM's refusal is host_if's, tape L951-958, L1043).

### 20.3 Registers (the core's part of the T6′ set; every one R+C on `rst_sync_n` through `Rst.spec`, no register enable)

| name (flattened in the chip: `u_recorder$<name>`) | bits | reset | what (tape lines) |
|---|---|---|---|
| `rec_state_q` | 2 | 0 | REC_STAT.STATE (L874-883) |
| `rec_ovf_q` | 1 | 0 | OVF: the current or last tape contains OVERFLOW (L884; isa L10696) |
| `rec_started` | 1 | 0 | 0 only in R, the STREAM origin cycle (L890); 1 from R+1 |
| `rec_prev_m`, `rec_hist2` | 13, 13 | 0 | M(c−1) and M(c−2) (L593, L979) |
| `rec_ivl` | 16 | 0 | interval counter: c − the cycle of the previous timed record (L493-505) |
| `rec_p_sched` | 3 | 4 (P_cp 12; flip-flop `rec_p_sched_cpl` holds the value XOR 4, RD-41) | P_this − 8, the schedule exponent in effect (L758, L777-781, C5 L692) |
| `rec_arm_cnt` | 3 | 0 | cycles since ARM: 1 … 4 in b+1 … b+4, 5 after (saturating), 0 before any ARM (L758-760) |
| `rec_close_left` | 3 | 0 | closing-sequence progress: closing words not yet in the FF queue (L917; RD-109) |
| `rec_q` | 4 | 0 | FF-queue occupancy q (L1098) |
| `rec_ffq_0` … `rec_ffq_11` | 16 each | 0 | the FF queue, `rec_ffq_0` the head (L1084-1088) |
| `rec_wp`, `rec_rp` | log2 S_rec each | 0 | SRAM FIFO write and read pointers (STREAM, L1142) |
| `rec_count` | log2 S_rec + 1 | 0 | SRAM FIFO count 0 … S_rec (STREAM, L1142) |
| `rec_wcnt_q` | log2 S_rec + 1 | 0 | REC_WCNT = the BOOT write address 0 … S_rec (L1142-1143, L993) |
| `rec_nwv` | 1 | 0 | NWV (L1171-1174) |
| `rec_misr` | 32 | 0 | the MISR m (L815-826) |

322 flip-flops at depth 9. REC_CFG0/1 are host_if's (`hif_rec_cfg0`, `hif_rec_cfg1`, 17.3; RD-51); the trace-port
registers are W6-A2's. Reset (tape L1231-1236): every edge with `rst_sync_n` = 0 clears every register above (the
chain empty, NWV 0, MISR 0, previous M and history 0, state 0); `rec_started` = 0 in R makes the RESET bundle of R.

### 20.4 Cycle contract (cycle c; every input as in c, every register as held in c)

Derived: recording = state ∈ {0,1}; stream = state ∈ {0,2}; boot = state ∈ {1,3}; origin_R = recording ∧ ¬started (R
only); origin_b = `arm` (b = a, L976); origin = origin_R ∨ origin_b; end_close = recording ∧ `recclose` (e = a, L910);
bun = origin_b ∨ (recording ∧ ¬`recclose`) (a bundle is composed; none in the RECCLOSE cycle, L915).

**Bundle B(c)** (L509-516), the concatenation of, in this order:

1. origin_b: ARM {111, 001, set(pair_cfg)}, CNT[31:16], CNT[15:0], LONG_PIN(hist2, 0), LONG_PIN(prev_m, 0),
   LONG_PIN(m, 0) (9 words; L663, L674-675; M(b−2), M(b−1), M(b)). Else origin_R: RESET 0xE001 (TAPE_FORMAT 1), ID[31:16],
   ID[15:0], LONG_PIN(m, 0) (5 words; L662, L672). Else the pin record (L593-598): Δ = m XOR prev_m, I = ivl; Δ = 0: none;
   popcount(Δ) = 1 ∧ I ≤ 2047: SHORT_PIN {0, index of the set bit, I[10:0]}; else pair_cfg[0] (PEN) ∧ Δ = 2^a + 2^b
   (a = pair_cfg[4:1], b = pair_cfg[8:5]) ∧ I ≤ 2047: SHORT_PIN {0, 1101, I[10:0]}; else LONG_PIN {100, m}, I (L569-589).
   The pair is the one held in c: a RECCFG in a acts on pin records from a+1 (L615-616).
2. The host record (none with origin_b: ARM is the host action of b, L526): `op_valid`: HOST_OP {101, type, addr}, data,
   J (L625-632); else `mark`: MARK 0xE800, tag, J; else `reccfg` ∧ set(`reccfg_pair`) ≠ set(pair_cfg): PAIR
   {111, 101, set(`reccfg_pair`)}, J (L613-614, L667, C9 L696). J = 0 if B(c) has a pin record, else ivl (L630).
   set(x) = x[0] ? {1, 0, x[4:1], x[8:5]} : 0 (L610-616, L670-671). L1 (≥ 4 cycles between host actions) makes the three
   exclusive; the order is only a tie-break for inputs host_if never produces.
3. The scheduled checkpoint (L752-761): with p = p_sched + 8, sched = (CNT[p−1:0] = 0) ∧ ¬window, window = origin ∨
   arm_cnt ∈ {1, …, 4}; words {110, 0, p_sched, p_next, CNT[p+5:p]}, m'[31:16], m'[15:0] (L637-647) with p_next =
   (boot ? p_boot : p_stream) as held (L777-779; RD-108) and m' = m(c+1) (MISR below; snapshot rule L828-830).

n = |B(c)|: at most 8, 9 with origin_b (L519-526).

**Acceptance** (L1098-1110): read = stream ∧ `may_consume` ∧ ¬nwv ∧ count ≠ 0; full = (stream ? count : wcnt) = S_rec;
h = q ≠ 0 ∧ ¬full ∧ ¬read; r = read; o = q + (stream ? count : wcnt); CAP = stream ? 12 + S_rec : S_rec (L1089-1092).
accept = n = 0 ∨ origin ∨ (n ≤ 12 − q + h ∧ o − r + n ≤ CAP − 7). overflow = bun ∧ ¬origin ∧ n ≠ 0 ∧ ¬accept (c_o = c,
L933). end = end_close ∨ overflow. wbun = bun ∧ n ≠ 0 ∧ ¬overflow: B(c) enters the FF queue at edge c+1, in bundle order.

**Closing** (L908-920, RD-109): kind_ovf = end ? overflow : ovf; the closing words are, with kind_ovf, OVERFLOW 0xEC00,
ivl; CHECKPOINT 0xD000, misr[31:16], misr[15:0]; TAPE_END 0xF001, 0x0000 (7 words, L911, L665-666), else CHECKPOINT
0xD000, misr[31:16], misr[15:0]; TAPE_END 0xF000, ivl (5 words, L910). left = end ? 7 or 5 : close_left; the next word is
number (7 or 5) − left; wclose = min(left, 12 − q) words enter the queue at edge c+1 (12 − q = the free entries at the
start of c, a same-cycle pop not counting, RD-109); close_left ← left − wclose. ivl and misr hold from e on (L920), so in
every cycle ≥ e they read ivl(e) and m(e) (forced checkpoint m(e), L830; TAPE_END interval e − last timed, OVERFLOW
c_o − last timed, TAPE_END 0 after OVERFLOW, L910-911, L676-677).

**FF queue** (L1084-1088): a shift queue, head `rec_ffq_0`. With nw = n under wbun, else wclose (never both: wbun is
never in an end cycle, and closing words are pending only in states 2, 3, where no ARM comes before CHAIN_EMPTY = 1,
L1043), base = q − h: entry j gets word j − base of the write iff base ≤ j < base + nw, else entry j+1 if h, else itself;
q ← q − h + nw.

**Record SRAM port** (L1144-1167; one access per cycle): MEN = `rst_sync_n` (row 1: MEN = WEN = REN = 0 under reset).
Priority 1 read: REN = 1, ADDR = rp. Else priority 2 write (h): WEN = 1, ADDR = wp (stream) or wcnt (boot), DIN =
`rec_ffq_0`. Else an RDBOOT word read (`rdb_req`; state 3, L1151-1153, L1164): REN = 1, ADDR = `rdb_addr`. Else idle:
WEN = REN = 0. WEN = 1 never with REN = 1 (L1167). ADDR and DIN where the table has don't care: ADDR = the write address,
DIN = `rec_ffq_0`. Named wires `rec_men`, `rec_wen`, `rec_ren`, `rec_addr`, `rec_din` carry the five port values.
At edge c+1: count += (h ∧ stream) − read; wp += h ∧ stream; rp += read; wcnt ← 0 on `arm`, else += h ∧ boot; nwv ← 1
after a read, 0 after a take, else held (L1171-1174). `take` = stream ∧ `may_consume` ∧ nwv ∧ `ser_ready`
(L1181-1184); a read needs nwv = 0 and a take nwv = 1, so they never share a cycle.

**MISR** (L815-830): Q[6:0] = `uo_out_lo`[j] ∧ ¬(select of pad j ∈ 15 … 19), Q[14:7] = `uio_out`, Q[22:15] = `uio_oe`,
Q[46:23] = `pc` (L800-811); u = Q[31:0] XOR zero_extend(Q[46:32]); m' = ((x << 1) mod 2^32) XOR (x[31] ? 0x04C11DB7 : 0)
XOR u with x = 0 under `arm` (L825) and x = misr otherwise; misr ← m' under `arm` ∨ (recording ∧ ¬end), else held.

**Other registers at edge c+1**: state ← 1 under `arm`, state ∨ 2 under end, else held; ovf ← 0 under `arm`, 1 under
overflow, else held; ivl ← 1 under `arm` or wbun, ivl + 1 under recording ∧ ¬end ∧ ¬wbun, else held; p_sched ← p_boot
under `arm` (the value in effect at the origin, L779), p_next when a scheduled checkpoint enters the queue, else held;
arm_cnt ← 1 under `arm`, + 1 while 1 … 4, else held; started ← 1; prev_m ← m; hist2 ← prev_m (every cycle, L979).

**Status outputs** (from the values held in c): `rec_state` = state, `rec_ovf` = ovf, `rec_wcnt` = wcnt (zero-extended),
`chain_empty` = stream ? (close_left = 0 ∧ q = 0 ∧ count = 0 ∧ ¬nwv ∧ `ser_idle`) : (state = 3 ∧ close_left = 0 ∧ q = 0)
(L1093-1097), `rec_dout` = DOUT.

When each tape rule acts:

| rule (tape) | cycle |
|---|---|
| RESET bundle (L890, L672) | composed in R, in the queue from R+1 |
| ARM (L976-981) | strobe in b; at edge b+1: state 1, wcnt 0, misr = u(b), p_sched = P_BOOT held in b, arm_cnt 1, ovf 0, ivl 1, the 9 words in the queue |
| pin, host and checkpoint records of c; acceptance (L1098) | composed and judged in c from q, h, o, r of c; in the queue from c+1 |
| scheduled checkpoint MISR (L828) | m(c+1), computed in c |
| pair (L615-616) | pin records of c use the pair held in c; the PAIR record is in the RECCFG cycle a; the new pair from a+1 |
| P change (L777-779, RD-108) | sampled from the held value at each scheduled checkpoint as P_next; the next scheduled cycle follows it |
| checkpoint-free window (L752-760) | R; b … b+4 (origin_b in b, arm_cnt 1 … 4 in b+1 … b+4) |
| RECCLOSE in a (L910, L915) | e = a, no bundle; closing words from edge a+1 on (RD-109); state 2 or 3, ivl and misr frozen from a+1 |
| overflow in c_o (L933-937) | e = c_o, the bundle not written; OVERFLOW first; ovf 1 and state 2 or 3 from c_o+1 |
| "the state already shows its target" (L883) | from e+1, while closing words may still be entering the queue |
| read, write, take (L1144-1184) | in c; DOUT holds the read word and nwv = 1 from c+1 |
| REC_STAT, REC_WCNT, CHAIN_EMPTY (L1093-1097) | the values held in c (and `ser_idle` of c) |
| reset (L1231-1236) | every edge with `rst_sync_n` = 0; port row 1 during those cycles |

### 20.5 Design ID (u2s IQ-4)

`?design_id` (default `Design_id.value`), the constant host_if takes (17.1); RESET words 1, 2 = ID[31:16], ID[15:0]
(tape L662, L858). W6-A2 passes the chip's `design_id` to both blocks (`Chip.circuit_with_id`).

### 20.6 What the core needs from other packages (in `docs/plans/w6-a1/STATUS.txt`, for the main session)

- (a) host_if: `reccfg_pair`, the REC_CFG1[8:0] written at the RECCFG action, valid with the strobe (like `mark_tag`).
  17.2 exports REC_CFG1 only as held, which in the action cycle a is the old value; tape L612-614, L1040 put the PAIR
  record, its payload and the decision "the setting changes" into a. No change to `host_if.ml` in this package.
- (b) the trace port (W6-A2): `may_consume`, `ser_ready`, `ser_idle`; it loads its shift register from `rec_dout` when
  `take` = 1, with W and k_trace held in the take cycle (L1187, RD-108).
- (c) the chip (W6-A2): `p_stream`, `p_boot`, `pair_cfg` sliced from host_if's `rec_cfg0`, `rec_cfg1`; the generated-chip
  check's `rec_sram` rule (16.13, 19.3; u2s IQ-6) follows the port table of 20.4 instead of "idle".

### 20.7 Planted defects (`Recorder.Variant`, one line each; each must FAIL in its group of 20.8)

| variant | defect | group |
|---|---|---|
| `short_at_2048` | SHORT_PIN also for I = 2048 (I[10:0] = 0) | `records` |
| `pair_new` | the pin record of the RECCFG cycle uses the new pair | `records` |
| `pair_always` | a RECCFG writes a PAIR record even when the setting does not change | `canon` |
| `host_ivl` | a host record after a pin record of its cycle carries ivl, not 0 | `interval` |
| `cp_first` | the scheduled checkpoint before the host record in a bundle | `bundle` |
| `window_b3` | the BOOT window ends at b+3 (a checkpoint in b+4) | `sched` |
| `p_immediate` | p_sched follows the held P of the running mode in every cycle (a P write moves the schedule) | `sched` |
| `snapshot_mc` | a scheduled checkpoint carries m(c), not m(c+1) | `misr` |
| `fold_no_19` | Q[j] is not forced to 0 for select 19 (TRACE[3]) | `misr` |
| `boot_misr_kept` | ARM does not restart the MISR from 0 | `misr` |
| `state_at_drain` | the state shows its target only after the last closing word entered the queue | `states` |
| `close_counts_pop` | closing words use 12 − q + h free entries | `close` |
| `recclose_offers` | the RECCLOSE cycle's bundle is offered to the acceptance rule (a refusal ends with OVERFLOW) | `close` |
| `accept_no_h` | the FF-queue term without h: n ≤ 12 − q | `accept` |
| `reserve_6` | o − r + n ≤ CAP − 6 | `overflow` |
| `chain_empty_no_nwv` | CHAIN_EMPTY in STREAM ignores NWV | `chain` |
| `write_first` | the queue-head write has priority over the trace read | `port` |
| `ren_on_write` | REN = 1 in a write cycle | `port` |
| `boot_addr_kept` | ARM does not reset the BOOT write address (REC_WCNT continues) | `boot` |
| `hist_not_cleared` | `rec_hist2` has the asynchronous reset only (no synchronous clear) | `reset` |

### 20.8 Tests (`test/rtl/recorder/test_recorder.exe GROUP [good|VARIANT]`; output and exit codes as in section 9)

The test holds `Ref`, a per-cycle transcription of tape §4-§9 written from the text (last timed record as an absolute
cycle, the queue and the SRAM FIFO as lists, the closing sequence as a word list), a serializer environment (word time
16/W · 2^k_trace with W and k_trace held at the take; `ser_ready`, `ser_idle` from it), a host_if environment (REC_CFG0/1
held, updated the cycle after `reccfg`) and a §5.9 decoder that checks C1-C9 on the word sequence written into the
SRAM and rebuilds M, OP, MARK and the checkpoints. In every cycle it compares `rec_state`, `rec_ovf`, `chain_empty`,
`rec_wcnt`, `take`, `rec_dout` after a read, `rec_q` and the five port wires with `Ref`; after each scenario it decodes
the tape, compares the decoded M of every covered cycle, the OPs and MARKs with the stimulus and every checkpoint's MISR
with a separate MISR fold of the Q stimulus, and checks that the words taken by the serializer are, in order, the words
written. Literal values from the text are checked as well (the §5.10 words, record headers). Every loop has a fixed
cycle count; the Cyclesim stand-in memory and DOUT are filled from a seed (two seeds per group, 3.4).

| group | what (tape lines) |
|---|---|
| `records` | every record type and layout (L553-679): RESET + LONG_PIN, SHORT_PIN codes 0-12 and 13, LONG_PIN (multi-bit, I ≥ 2048, I = 2047 and 2048), HOST_OP of every type, MARK, PAIR, scheduled and forced CHECKPOINT, OVERFLOW, TAPE_END 00 and 01, ARM + 3 LONG_PIN; the §5.10 worked example with design ID 0x1234ABCD (literal words except the MISR) |
| `canon` | C1-C9 (L686-696) on random tapes, with the boundary cases: a RECCFG that leaves the pair setting unchanged (PAIR_A changed while PEN = 0) writes no PAIR |
| `bundle` | order pin, host, checkpoint (L511-514); 8 words in one edge (LONG_PIN + HOST_OP + CHECKPOINT), 9 in b (L521-526); closing records never inside a bundle |
| `interval` | intervals of pin and host records, host interval 0 after a pin record, intervals across scheduled checkpoints, TAPE_END interval from the last timed record (L493-505, L630, C4) |
| `sched` | first checkpoint at CNT = 4096 in STREAM; P_STREAM changes between checkpoints and in a checkpoint cycle (RD-108); BOOT window: CNT(b+k) ≡ 0 mod 2^P_BOOT for k = 0 … 5 (b+5 is the first allowed), the sequence field; the counter wrap 2^32 − 1 → 0 (CNT is an input) |
| `misr` | the recurrence against the separate fold; Q[j] forced to 0 for selects 15 … 19 and not for 14 or 20; snapshot m(c+1); forced checkpoint m(e); BOOT restart from 0 |
| `states` | 0 → 2 (RECCLOSE, overflow), 2 → 1 (ARM), 1 → 3 (RECCLOSE, SRAM full), 3 → 1 (re-ARM), reset → 0; the state shows its target from e+1 during a closing sequence; OVF |
| `close` | RECCLOSE in STREAM and BOOT; closing words with a full and with an empty queue (RD-109); RECCLOSE in a cycle whose bundle would be refused ends with reason 00 (L915) |
| `overflow` | the first refused bundle, its closing sequence, reason 01, nothing after it; the trace port off fills the chain; o − r + n = CAP − 7 accepted, CAP − 6 refused |
| `accept` | n ≤ 12 − q + h with and without h (host actions in consecutive cycles fill the FF queue while the SRAM has room); empty and origin bundles always accepted |
| `chain` | CAP = 12 + S_rec (STREAM), S_rec (BOOT); CHAIN_EMPTY in STREAM (closing words, q, count, NWV, serializer) and in BOOT |
| `port` | the priority read > write > RDBOOT > idle, the five rows of L1159-1165 in every cycle, no write with REN = 1, no read of an unwritten word and no overwrite of an unread one (L1194, L6) |
| `boot` | the linear buffer from address 0, REC_WCNT, RDBOOT reads below REC_WCNT, SRAM full gives the overflow closing sequence with S_rec words, re-ARM from state 3 overwrites from 0 |
| `reset` | every register of the core poked to a non-reset value (all registers found in the circuit, not a list), one cycle of `rst_sync_n` = 0: every one at its reset value; port row 1 in reset cycles; the RESET bundle in R |
| `random` | seeded random stimulus (M, OPs, MARKs, RECCFGs, RECCLOSE, ARM, RDBOOT, trace on/off, W, k_trace) against `Ref` and the decoder, 3 seeds |

Runner step `recorder` of `test/rtl/in-image.sh` (after `hostif`): every group PASS, every planted defect FAIL in its
group, usage errors rc 2; `gen_recorder.exe` writes `out/recorder/protoemu_recorder.v`; lint.sh on it with top
`protoemu_recorder` and the 512x16 port view: `LINT RESULT PASS (2 sources, ...)`; a planted copy with `wire
lint_planted;` after its `output take;` line: `LINT RESULT FAIL` with UNUSEDSIGNAL; every `always` block of the
file has its asynchronous reset on `rst_sync_n` (or a wire assigned from it; R+C, isa §2.17), with a count > 0, and a
planted copy with one block without it is found. The register names carry `_q` where the bare name is a port of 20.2.
Red run: the stated bad implementation `docs/plans/w6-a1/bad-impl/recorder.ml` (the interface of 20.2 and the variant
names of 20.7; no register of the core: every input into `Tie.tie0`, the five port wires and `rec_q` named and tied
to its 0, the macro instantiated with them and never enabled, `rec_dout` its DOUT, every other output 0), committed as
`hw/rtl/recorder.ml` with the tests (step 2) so that every commit builds, leaves every group WRONG for a behavioural
assertion, no time-limit hit; step 3 replaces it.

### 20.9 Readings used (new silent points go to `docs/plans/w6-a1/STATUS.txt`)

- RD-108: every REC_CFG value the core reads is the value held before the RECCFG cycle (`p_stream`, `p_boot`,
  `pair_cfg`, and `may_consume` from the trace port); only the PAIR decision reads the value being written (20.6 (a)).
- RD-109: the closing words enter the FF queue as 20.4 "Closing" says.
- New: STATE takes its target at edge e+1 (in e it still shows 0 or 1); a register, not a function of the end decision,
  since host_if's MARK strobe depends on it (17.5) and the end decision on the MARK.
- New: CHAIN_EMPTY is a function of the values held in c (and `ser_idle`), also in the end cycle e (state still 0 or 1,
  so ARM is refused there anyway).
- New: OVF is cleared at edge b+1 (in b it still describes the last tape).
- New: tie-breaks for inputs host_if never produces: OP before MARK before PAIR in one cycle; a queue-head write before an
  RDBOOT read in one cycle; the core does not re-check an `arm` strobe (the refusal is host_if's, L10, tape L951-958).
- New: the don't-care ADDR and DIN of the idle and read rows (20.4), so that the generated-chip check can fix them.

## 21. W6-B1: the shadow unit (pointer; added 2026-12-01 by the main session)

The shadow unit's interface, its stable register names (rd RD-107) and its build rules for SHD_PRESENT 0b001, 0b111 and
0b000 are in `hw/README-shadow.md` (package `docs/plans/w6-b1/`; written before the code while another RTL author was
editing this file, so that two authors never edited one file at the same time). That file is part of this README.
Sections 15.1 (`Core.O.vout_mn`, `voe_mn`), 15.10 (`Unit_o.shd`), 16.9.4 and 16.9.5 (`Boundary ?shadow` and
`Shadow_hook.none`, removed by W6-B1) are superseded where `hw/README-shadow.md` says so.

## 22. W6-A2: the trace port, the mapping interlock and the recorder in the chip (written 2026-12-01 before the code, package `docs/plans/w6-a2/`)

Sources: `docs/specs/tape.md` (sha256 prefix cc8eacd6c777028a, identical at tag s13-w5a and on w6; lines below are its
lines) §2.1-§2.2 (L227-257), §3.2 T3, T6, T6′ (L388-392, L415-422), §8.6 (L1046-1047), §9.3 (L1140-1194), §9.6
(L1229-1236), §9.7 (L1238-1261), §10.1-§10.4 (L1265-1306); `docs/specs/isa.md` (sha256 prefix 8a070b78710e308d,
identical at s13-w5a) §2.17 L1376-1388, L1214 (RESET_B), §8.10.4 L7706-7707, §8.15.2 L8132-8133, §9.5 L8531-8567
(codes 15-19, rule 1, P3), A.6.10 L10450-10461, A.9 L10696, A.10.3 L10749-10781; rd RD-38, RD-51, RD-72, RD-73, RD-76,
RD-77, RD-105, RD-108, RD-109, RD-111-RD-115; the brief `docs/plans/w6-understand/u2s-rtl-spec.md` items H and I; the
main-session answers F1-F3 of `docs/plans/w6-a2/DISPATCH.md`. Cycle notation as section 20 (isa §1.8). This section
replaces `Stubs.Recorder` in the chip (section 17.9; the module stays in `stubs.ml`, unused by the chip). Corrections
to section 20 are in 22.9.

### 22.1 Files and entry points

| file | what |
|---|---|
| `hw/rtl/recorder_trace.ml` (new) | the trace port: serializer, mapping interlock and the TRACE/FRAME legs of `uo_out[6:0]`. `Recorder_trace.create ?variant scope i`; `hierarchical` (module `protoemu_trace`, instance `u_trace`); `circuit ?variant ()` (flattened, every port of 22.2 a circuit port; the V1 unit circuit); `Recorder_trace.Variant` (planted defects, tests only, 22.7) |
| `hw/rtl/recorder_port.ml` (new) | the chip's recorder subsystem: `Recorder.hierarchical` (`u_recorder`, section 20) and `Recorder_trace.hierarchical` (`u_trace`) wired to each other as 22.3 says, in the caller's scope (no hierarchy level of its own, so the chip's names are `u_recorder$…`, `u_trace$…`). `Recorder_port.create ?variant ?rec_variant ?trace_variant ~params ~design_id storage scope i`; `circuit ?variant ?rec_variant ?trace_variant ?params ?design_id ?storage ()` (flattened, the ports of 22.3; storage default the good stand-in); `Recorder_port.Variant` (planted wiring defects, tests only) |
| `hw/rtl/host_if.ml` | three outputs added (22.4); no register added |
| `hw/rtl/chip.ml` | `Recorder_port.create` replaces `Stubs.Recorder.hierarchical`; the leg moves into `u_trace`; `create ?design_id ?core_variants ?rec_variant ?trace_variant ?port_variant`, `circuit_with_id` and `circuit` take the same optional arguments (tests only; the product passes none); `Chip.rec_instance = Recorder.sram_instance` (`rec_sram`) |
| `hw/gen/gen.ml` | `gen.exe test` also writes `neg/protoemu_chip_ren_on_write.v` (the chip with `Recorder.Variant.Ren_on_write`, a write row with REN = 1: the negative control of the `rec_sram` rule, 22.6) |
| `test/rtl/recorder/test_trace.ml` (new) | `test_trace.exe GROUP [good\|VARIANT]` (22.8); its tape decoder `tapedec.ml` is module `Dec` of `test_recorder.ml` (W6-A1, tape §5.9 with C1-C9) copied unchanged, so that the W6-A1 test file stays as committed |
| `test/rtl/recorder/check_t6p.py`, `plant_t6p.py` (new) | the structural check of 22.5 on generated Verilog, and its planted copies |
| `test/rtl/recorder/gen_hier.ml` (new) | `gen_hier.exe DIR` writes `DIR/protoemu_chip_hier.v`: the synthesis view (`Config.synth`) generated in an unflattened scope, one module per hierarchical block (`protoemu_recorder`, `protoemu_trace`, `protoemu_host_if`, `protoemu_boundary`, …): the route-A measure view of 22.10, never in `tt/src` (RD-111) |
| `test/rtl/netlist/check_chip.py` | the `rec_sram` rule of 22.6 replaces "idle" |
| `test/rtl/in-image.sh` | new step `recport` after `chip` (22.8) |

### 22.2 The trace port `u_trace` (tape §9.3 L1181-1189, §10.1-§10.4)

| dir | name | bits | meaning |
|---|---|---|---|
| in | `clock`, `rst_sync_n` | 1, 1 | clk; the synchronised reset |
| in | `trace_en`, `trace_w`, `k_trace` | 1, 2, 3 | REC_CFG0[0], [2:1], [5:3] as held (host_if `rec_cfg0_q`, 22.4; RD-108) |
| in | `osel_uo` | 35 | the boundary's `uo_out` selects, pad k at [5k+4:5k] (read-only, R-d) |
| in | `uo_out_lo` | 7 | the boundary's `uo_out[6:0]` (0 on a pad whose select is 15-19, isa §9.5 rule 1) |
| in | `take`, `word` | 1, 16 | from `u_recorder`: `take` and `rec_dout` (DOUT of `rec_sram`, the next-word register, tape L1166) |
| out | `may_consume` | 1 | TRACE_EN = 1 and the mapping interlock (below), from the values held in c |
| out | `ser_ready`, `ser_idle` | 1, 1 | idle or in the last cycle of the last beat; idle |
| out | `trace`, `frame` | 4, 1 | TRACE[3:0], FRAME |
| out | `uo_lo` | 7 | `uo_out[6:0]` at the pads: `uo_out_lo[k]` ∨ leg_k |

Registers (T6′ "every trace-port register"; R+C on `rst_sync_n` through `Rst.spec`, reset 0, no register enable;
flattened names `u_trace$<name>`):

| name | bits | what |
|---|---|---|
| `trc_word` | 16 | the shift register; the beat on the pins is its top W bits |
| `trc_left` | 5 | beats of the current word not yet finished, the current one included (0 = idle; 16/W in beat 0) |
| `trc_div` | 7 | cycles left in the current beat − 1 (2^k − 1 in its first cycle, 0 in its last); since W7-R3 it also runs while the port is idle, so that idle beats continue the beat grid (26.1) |
| `trc_w`, `trc_k` | 2, 3 | TRACE_W and k_trace in effect at the take of the current word (tape L1187, §8.6 L1046-1047) |

33 flip-flops (tape §9.7 L1242 estimates 26).

Cycle contract (cycle c; inputs as in c, registers as held in c). W(x) = 1, 2, 4 for x = 0, 1, 2; x = 3 is never held
(a RECCFG with TRACE_W = 3 is illegal and writes nothing, isa A.6.10 L10458-10459) and is read as 4 (a tie-break for a
value host_if never produces). nb(x) = 16 / W(x).

- busy = `trc_left` ≠ 0; `ser_idle` = ¬busy; `ser_ready` = (¬busy ∧ `trc_div` = 0) ∨ (`trc_left` = 1 ∧ `trc_div` =
  0) (since W7-R3, 26.1; up to cd8edb4b ¬busy ∨ (`trc_left` = 1 ∧ `trc_div` = 0)).
- has(s) = some pad k ∈ 0…6 has select s; `may_consume` = `trace_en` ∧ has(15) ∧ has(16) ∧ (W(`trace_w`) ≥ 2 ⇒
  has(17)) ∧ (W(`trace_w`) = 4 ⇒ has(18) ∧ has(19)) (tape §10.4: FRAME and each of TRACE[0 … W−1]; W the value
  held, which is the W a take in c uses).
- `trace`[m] = busy ∧ m < W(`trc_w`) ∧ `trc_word`[16 − W(`trc_w`) + m]: TRACE[W−1:0] = word bits [15 − jW : 16 −
  (j+1)W] in beat j (L1279-1280), TRACE[m] = 0 for m ≥ W (RD-38) and when idle (L1283).
- `frame` = busy ∧ `trc_left` = nb(`trc_w`): beat 0 only (L1281).
- leg_k = `frame` if select_k = 15, `trace`[s − 16] if 16 ≤ s ≤ 19, else 0 (the leg of section 16, moved here so that
  T3 counts it as trace port, tape L236-239); `uo_lo`[k] = `uo_out_lo`[k] ∨ leg_k. A select written in cycle h moves
  FRAME/TRACE to the new pad from h+1 (P3), also inside a word.
- At edge c+1: under `take`: `trc_word` ← `word`, `trc_w` ← `trace_w`, `trc_k` ← `k_trace`, `trc_left` ←
  nb(`trace_w`), `trc_div` ← 2^`k_trace` − 1. Else, busy ∧ `trc_div` = 0 (the last cycle of a beat): `trc_left` −= 1,
  `trc_word` ← `trc_word` << W(`trc_w`), `trc_div` ← 2^`trc_k` − 1. Else ¬busy ∧ `trc_div` = 0: `trc_div` ← 2^`trc_k`
  − 1. Else (busy or idle): `trc_div` −= 1. `trc_word`, `trc_left`, `trc_w`, `trc_k` are held when nothing above
  changes them. (Since W7-R3, 26.1; up to cd8edb4b `trc_div` was held while idle.)

So beat j of a word taken in t occupies t+1+j·2^k … t+(j+1)·2^k (L1187-1188), a take in the last cycle of the last
beat gives back-to-back words, and the port is idle from the cycle after the last beat until the next take, which
falls in the last cycle of an idle beat (26.1). The
serializer has no other input: TRACE_EN, W and k_trace act only through the take (the next word boundary, never inside
a word, §8.6), a TRACE_EN = 0 or an incomplete mapping during a word lets the word finish, ARM and the recorder state
do not touch it (L1183-1186; `take` is 0 outside STREAM, 20.4), and reset (R+C) makes it idle (§9.6).

### 22.3 The chip wiring (replaces `Stubs.Recorder`; `Recorder_port.create`)

| `u_recorder` input (20.2) | from |
|---|---|
| `m` | `chip_m` |
| `op_*`, `arm`, `recclose`, `mark`, `mark_tag`, `reccfg`, `reccfg_pair`, `rdb_req`, `rdb_addr` | `u_host_if` |
| `uo_out_lo`, `uio_out`, `uio_oe`, `pc`, `cnt`, `osel_uo` | `u_boundary` (read-only exports) |
| `p_stream`, `p_boot`, `pair_cfg` | host_if `rec_cfg0_q`[8:6], `rec_cfg0_q`[11:9], `rec_cfg1_q` (held; RD-51, RD-108) |
| `may_consume`, `ser_ready`, `ser_idle` | `u_trace` |

`u_trace` takes `trace_en`, `trace_w`, `k_trace` = `rec_cfg0_q`[0], [2:1], [5:3]; `osel_uo`, `uo_out_lo` from the
boundary; `take`, `word` = `u_recorder` `take`, `rec_dout`. `u_recorder`'s `rec_state`, `rec_ovf`, `chain_empty`,
`rec_wcnt`, `rec_dout` go to host_if (17.2). `uo_out` = {host_if `miso`, `u_trace` `uo_lo`}; `uio_out`, `uio_oe` from the
boundary as before. `Chip.create ?design_id` gives the same design ID to host_if (READ 0x38/0x39, O7) and to the
recorder (RESET words 1-2, 20.5; RD-105). `Recorder_port`'s own ports: in `clock`, `rst_sync_n`, `m` 13, `op_valid`,
`op_type` 3, `op_addr` 10, `op_data` 16, `uo_out_lo` 7, `uio_out` 8, `uio_oe` 8, `pc` 24, `cnt` 32, `osel_uo` 35,
`arm`, `recclose`, `mark`, `mark_tag` 16, `reccfg`, `reccfg_pair` 9, `rec_cfg0` 12, `rec_cfg1` 9, `rdb_req`,
`rdb_addr` 9; out `rec_state` 2, `rec_ovf`, `chain_empty`, `rec_wcnt` 10, `rec_dout` 16, `uo_lo` 7.

### 22.4 host_if additions (F1, F2)

| dir | name | bits | value |
|---|---|---|---|
| out | `reccfg_pair` | 9 | the REC_CFG1[8:0] the RECCFG of this cycle writes, valid with `reccfg`, else 0 (like `mark_tag`) |
| out | `rec_cfg0_q` | 12 | REC_CFG0[11:0] as held (`hif_rec_cfg0`, the read-back value; a RECCFG in a shows from a+1, RD-108) |
| out | `rec_cfg1_q` | 9 | REC_CFG1[8:0] as held |

`rec_cfg0`, `rec_cfg1` (16 bits, padded) stay for the read map and the host_if tests; the unpadded outputs let the chip
read every bit it takes (no partly unread wire, lint 15.7).

### 22.5 Structural names: T6′, T3, R-c, F-SELF-a (I1, I2, I3, I7, I9; RD-51, RD-72, RD-73, RD-76)

The product Verilog is one flat module (RD-76); a register is a `reg` named `<block path>$<name>` written in its own
`always @(posedge <clock> or negedge u_reset_sync$rs_sync)` block. The T6′ set, in the order of tape L415-L421 (isa
L1381-1386), and how `check_t6p.py` finds each part in that file:

| tape L415-L421 | flip-flops in the product | found by |
|---|---|---|
| both stages of the 13 input synchronizers | `chip_sync1`, `chip_sync2` (13 bits each) | name, width 13 |
| the host_if SCK, CS_n and MOSI synchronizers | `u_host_if$hif_sck1`, `hif_sck_s`, `hif_cs1_cpl`, `hif_cs_s_cpl`, `hif_mosi1`, `hif_mosi_s` (stage 1, stage 2; CS_n stored complemented, idle level 1, RD-41) | name, width 1 |
| every recorder flip-flop, enumerated from the netlist | every `reg u_recorder$…` | name prefix; at least the names of the rows below |
| previous-M register, M-history registers | `u_recorder$rec_prev_m`, `rec_hist2` | name |
| interval counter | `u_recorder$rec_ivl` | name |
| schedule exponent in effect; count of cycles since ARM | `u_recorder$rec_p_sched_cpl`; `rec_arm_cnt` | name |
| closing-sequence progress | `u_recorder$rec_close_left` | name |
| FF queue | `u_recorder$rec_q`, `rec_ffq_0` … `rec_ffq_11` | name |
| record-SRAM FIFO pointers and count | `u_recorder$rec_wp`, `rec_rp`, `rec_count` | name |
| REC_WCNT, state, OVF | `u_recorder$rec_wcnt_q`, `rec_state_q`, `rec_ovf_q` | name |
| REC_CFG0/1 | `u_host_if$hif_rec_cfg0_cpl` (12), `u_host_if$hif_rec_cfg1` (9): in host_if, not in the recorder (RD-51) | name, width |
| NWV | `u_recorder$rec_nwv` | name |
| every trace-port register | every `reg u_trace$…` (22.2: `trc_word`, `trc_left`, `trc_div`, `trc_w`, `trc_k`) | name prefix; at least those names |
| the MISR | `u_recorder$rec_misr` | name |

`u_recorder$rec_started` (20.3) is found by the enumeration. For every flip-flop of the set the check requires the R+C
form on the chip's synchronised reset: the always block's list is `posedge <clock> or negedge u_reset_sync$rs_sync`,
its first branch `if (u_reset_sync$rs_sync == 0) <reg> <= Z`, its second `if (C) <reg> <= Z` with C a wire assigned
`~ u_reset_sync$rs_sync` (the synchronous clear), and Z is 0 (RESET_B type, isa L1214; a non-zero logical reset value is
stored complemented, RD-41, so the `_cpl` flip-flops hold the idle level 1 of CS_n and the REC_CFG0 reset value 0x0F14
as 0). The same form is required of every other `always` block of the file except the two of the reset synchroniser
`u_reset_sync$…` (RD-73: every flip-flop outside the boundary in its reset domain is R+C; inside, T6). The logical reset
values themselves are behaviour: the reset groups of sections 17 and 20 and P7.

**R-c and T3 (I9, I1; tape L252, L388; isa L7706-7707; RD-72).** In the flat file the check follows the
combinational fan-out of the ports `ui_in` and `uio_in` through `assign` statements: it must reach the D input of
exactly the stage-1 registers `chip_sync1`, `u_host_if$hif_sck1`, `u_host_if$hif_cs1_cpl`, `u_host_if$hif_mosi1`, and
no other register, no macro pin and no output port. T3's boundary ports (input ports, RD-72) are those of
`Boundary.I`: `clock`, `rst_sync_n`, `ext` (M = `chip_m`), `op_valid`, `op_type`, `op_addr`, `op_data`; its read-only
exports (`Boundary.O`: pads, `mask`, `cnt`, `osel_uo`, `pc`, `ran`, `busy`, `halted`, `ill`, `op_rej`, `attn`, FIFO
counts, `rx_head`, `rmap`) are read by host_if, `u_recorder` and `u_trace`, whose logic reaches no boundary register
(R-d). The block a register belongs to is its name prefix (`u_boundary$` inside; `chip_sync*`, `u_host_if$`,
`u_recorder$`, `u_trace$`, `u_reset_sync$` outside); in the hierarchy-kept view of 22.1 (`gen_hier.exe`) the same
blocks are the modules `protoemu_boundary` (ports exactly `Boundary.I`/`O`), `protoemu_host_if`, `protoemu_recorder`,
`protoemu_trace`, the form T3's final-netlist script can use.

**F-SELF-a (I7; isa L8132-8133).** The conclusion's exceptions by name: MODE[0] = `u_boundary$core0_mode`; the
readback stages = `u_boundary$chip_rbv1`, `chip_rbv2`, `chip_rbe1`, `chip_rbe2` (8 bits each, bit j = `uio[j]`; the
pads core0 drives are a run-time set, so a two-copy check excludes the bits of those pads); the shadow unit's per-pin
state = `u_boundary$core0_shd_<v>_k`, `_y`, `_a` (v = 0…3; `hw/README-shadow.md` section 5, W6-B1). `check_t6p.py`
prints the ones it finds and fails if MODE[0] or a readback stage is missing; the shadow names are required only if
the file has a `core0_shd_` register (the shadow unit is W6-B1's and not in this package's tree).

### 22.6 The generated-chip check's `rec_sram` rule (F3; tape §9.3 L1157-1167; u2s IQ-6; replaces 16.13 "idle")

Row i of `tb_chip.dut.core.rec_sram` (the port values of the cycle edge i ends, 16.13) is a reset row iff row i of the
program macros is a RESET row (MEN = WEN = REN = 0: rst_sync asserted, isa §3.3.3). The rule:

- no field of a `rec_sram` row is x or z; the rows are matched to the program macros' rows by their time t, not by
  their count (the existing control `cover_one_start` deletes program rows and must still pass);
- a reset row has MEN = WEN = REN = 0 (tape L1161) and, as the core drives the don't-care fields (20.4), ADDR = 0 and
  DIN = 0 (the write address and the queue head, both cleared);
- every other row has MEN = 1 (L1162-1165) and never WEN = 1 with REN = 1 (L1167): (WEN, REN) ∈ {(0,0), (0,1), (1,0)};
- after each reset phase followed by non-reset rows there is a row with WEN = 1, and the first one writes ADDR = 0,
  DIN = e001: the RESET record's first word (TAPE_FORMAT 1, tape §5.7) is the first word of every STREAM tape, written
  into the empty chain (§9.6) at FIFO address 0 (`rec_wp` resets to 0, 20.3).

`tb_chip.v` (random pins, no host frame that enables the trace port) exercises reset, write and idle rows; reads and
RDBOOT reads are exercised by the Cyclesim tests (20.8, 22.8). Negative controls (step `recport`): the chip with
`Ren_on_write` (gen.exe test) is red; planted copies of the committed spy log, each red: a non-reset `rec_sram` row
with MEN = 0; a write row with REN = 1; the first write after a reset with DIN = e002. The earlier control
`neg_log_rec` (MEN = 1 in a reset row) stays in step `chip` and stays red.

### 22.7 Planted defects (tests only; each must FAIL in its group of 22.8)

| variant | defect | group |
|---|---|---|
| `Recorder_trace` `frame_every_beat` | FRAME = 1 in every beat | `framing` |
| `Recorder_trace` `lsb_first` | beats sent from the low bits | `framing` |
| `Recorder_trace` `high_lines` | TRACE[m] for m ≥ W carries word bits (RD-38 broken) | `framing` |
| `Recorder_trace` `idle_in_last_beat` | `ser_idle` = 1 already in the last cycle of the last beat | `framing` |
| `Recorder_trace` `ready_after_idle` | `ser_ready` only in the last cycle of an idle beat, never in a word's last cycle (one idle beat between words; until W7-R3: any idle cycle) | `framing` |
| `Recorder_trace` `w_live` | the shift and the lines use the held TRACE_W, not the one of the take | `change` |
| `Recorder_trace` `k_live` | the beat length uses the held k_trace, not the one of the take | `change` |
| `Recorder_trace` `no_frame_check` | the interlock does not require FRAME to be selected | `interlock` |
| `Recorder_trace` `all_four` | the interlock requires TRACE[0 … 3] at every W | `interlock` |
| `Recorder_port` `ser_idle_tied` | the recorder's `ser_idle` tied to 1 | `chain` |
| `Recorder_trace` `start_off_grid` | the start rule up to cd8edb4b: `ser_ready` in every idle cycle and `trc_div` held while idle, so a word can start 1 cycle after the port went idle (W7-R3, 26.1) | `beat`, `beatchip` |
| `Recorder_port` `id_not_passed` | the recorder gets `Design_id.value`, not the chip's design ID | `stream` |

### 22.8 Tests (`test/rtl/recorder/test_trace.exe GROUP [good|VARIANT]`; output and exit codes as section 9)

Expected values come from the tape text, not from the RTL: a per-cycle serializer model (the beat formula of 22.2),
the interlock formula, and a tape decoder written from §5 (records, intervals, M, OPs, MARK, PAIR, CHECKPOINT fields,
TAPE_END; §5.9). Every loop has a fixed cycle bound and fails when it is reached.

| group | circuit | what (tape lines) |
|---|---|---|
| `framing` | `Recorder_trace.circuit` | W = 1, 2, 4 × k_trace = 0 … 7: words taken back to back and after gaps; in every cycle TRACE/FRAME on 5 pads (FRAME and TRACE[0 … 3] all mapped, so TRACE[m ≥ W] is seen: RD-38), `trace`, `frame`, `ser_ready`, `ser_idle` against the model (L1187-1188, L1279-1283); idle pads 0 |
| `change` | `Recorder_trace.circuit` | TRACE_EN, TRACE_W and k_trace changed at random cycles, inside words and in their last cycle: each word keeps the W and k of its take, the next take uses the values held in its cycle (L1046-1047, L1187); TRACE_EN = 0 lets the current word finish and takes nothing; a take in the cycle TRACE_EN rises is allowed |
| `interlock` | `Recorder_trace.circuit` | random selects (biased to 15-19, one source on several pads, some codes missing), TRACE_EN, TRACE_W: `may_consume` = the formula of 22.2 in every cycle; `uo_lo` = `uo_out_lo` ∨ leg on every pad (L1303-1306; isa §9.5 rule 1) |
| `chain` | `Recorder_port.circuit` | trace on (W = 1, 2, 4; k = 0, 1, 2), pin activity, RECCLOSE: in every cycle `chain_empty` = (no closing word waiting ∧ q = 0 ∧ count = 0 ∧ NWV = 0, read from the `u_recorder` registers) ∧ (no word on the pins in this cycle, from FRAME and the word length); each word's FRAME starts in the cycle after NWV falls; back to back while NWV = 1 in a word's last cycle (L1093-1095, L1171-1189) |
| `stream` | `Chip.circuit_with_id` (ID 0x1234ABCD, stand-ins) | SPI frames at the pins (A.2.2 timing): RECCFG (TRACE_EN, W = 4, k = 1), WCFG of OSEL_UO_A/B (FRAME, TRACE[0-3] on 5 pads), pin activity with pair flips, a RECCFG setting a pair, a WCFG and a MARK, RECCLOSE; the words captured from the pads (FRAME alignment, beats stable) decode to one STREAM tape: RESET with the chip's ID (= READ 0x38/0x39), LONG_PIN(0, 0), M of every cycle R … e−1 equal to the pads two cycles earlier, the OPs and the MARK inside their frames, PAIR inside the RECCFG frame and code 13 only after it, canonical pin records, forced CHECKPOINT + TAPE_END reason 00; REC_STAT = 0xA after the drain |
| `boot` | as `stream` | after the drained STREAM tape: ARM accepted, pin activity, RECCLOSE; REC_STAT 0xB, REC_WCNT; RDBOOT A = 0 reads REC_WCNT words + 2 (0x0000 beyond) that decode to a BOOT tape: ARM with the pair setting and CNT(b) inside the ARM frame, M(b−2), M(b−1), M(b), M of every cycle, forced CHECKPOINT + TAPE_END; no FRAME on any pad from the ARM on |
| `full` | as `stream` | TRACE_EN = 1 with FRAME unmapped: no FRAME, the chain fills and the tape ends in OVERFLOW (REC_STAT 0x6; tape §10.4); mapping FRAME then (W = 1, k = 0, FRAME on two pads) delivers the tape, decoded with OVERFLOW, forced CHECKPOINT, TAPE_END reason 01 and interval 0; REC_STAT 0xE after the drain |
| `beat` | `Recorder_trace.circuit` | W7-R3 (26.1): W = 1, 2, 4 × k_trace = 1, 2, 3; the bench plays the recorder with the port's `ser_ready`; word B arrives d = −2 … 2·2^k + 2 cycles after the last cycle of word A, then 120 single words and bursts at random gaps: every TRACE/FRAME pad edge a multiple of 2^k after the previous edge of that pad and of the five pads together (L1268, L1283), the capture device of §10.2 gets every word in order, back to back when waiting (L1189-1190), a word arriving while idle starts at most 2^k cycles later, TRACE[m ≥ W] = 0 |
| `beatchip` | as `stream` | W7-R3 (26.1): W = 1, 2, 4 × k_trace = 1, 2, 3 through the pads, pin activity in bursts and calm phases: the edge rule of `beat` on `uo_out[4:0]` in every cycle, the captured words decode to one STREAM tape (M of every cycle, TAPE_END reason 00); coverage: NWV = 1 in an idle cycle less than one beat after a word ended, back to back, start after idle |

Runner step `recport` of `test/rtl/in-image.sh` (after `chip`): every group PASS and every planted defect of 22.7 FAIL
in its group; usage errors rc 2; `check_t6p.py tt/src/protoemu_chip.v` prints `T6P OK …`; planted copies made by
`plant_t6p.py` (a T6′ register renamed, its asynchronous reset removed, its synchronous clear removed, its reset value
non-zero, a `uio_in` path into a register that is not stage 1, the trace port's registers moved out of `u_trace$`) are
each `T6P FAIL`; `check_chip.py` on the committed chip PASS under 22.6 and the controls of 22.6 red.

### 22.9 Corrections to section 20 (only where the integration changes it)

- 20.2 `reccfg_pair`: now host_if's output of the same name (22.4), no longer "not a host_if port yet".
- 20.2 `p_stream`, `p_boot`, `pair_cfg`: sliced from host_if's `rec_cfg0_q`, `rec_cfg1_q` (22.4), not from the padded
  `rec_cfg0`, `rec_cfg1`.
- 20.3 "the trace-port registers are W6-A2's": they are 22.2's `u_trace$trc_*`.
- 20.6 (a)-(c) are answered by 22.4, 22.3 and 22.6.

### 22.10 Route-A measure (step 4 of the package)

The `gen_hier.exe` view with yosys in `protoemu-hdl:w1-locked` (`env/remote/bm-synth.sh --route A`, the IHP typical
liberty read-only): `synth -top protoemu_chip` with the hierarchy kept, the macros as black boxes, `dfflibmap` and `abc`
to the liberty, `stat -liberty`: flip-flops and cell area of `protoemu_recorder` and `protoemu_trace` against tape §9.7
(trace port 26 FF). Measure only; the numbers go to `docs/plans/w6-a2/README.md`.

## 23. W6-T1: the host_if → core timing cone cut with registers, no cycle changes (written 2026-12-01 before the code, package `docs/plans/w6-t1/`)

Sources: `docs/specs/isa.md` (tag s13-w5a content) A.3.1 L10139-L10163 (frame state, closed list; "A register added to
host_if is placed in one of these groups" L10155-L10156), A.3.3 L10195-L10215 (refusal in the byte-0 cycle L10200-L10201,
"At most one host action per cycle" L10205), A.6.12 L10520-L10533 (MARK re-checked at its action point), A.8
L10583-L10652 ("An OP issued in cycle h takes effect from cycle h+1" L10586; issue cycles L10647-L10649), A.11 H1-H3
L10785-L10800; rd RD-64 (outputs in a reset cycle); sections 17.2-17.8 of this file. Why: the first layout of the chip
(RTL 7a004fa, same OP bus as 482bad21) misses 40 MHz at the slow corner on paths from `u_host_if$hif_sck_s` through the
detection and byte step of 17.4-17.5, the combinational OP bus of 17.8 and the long wires into every core (config
decode, NCO restart, tick, engine) to the RX FIFO storage. The planted `Op_registered` (17.12) shows that a plain
pipeline register moves every OP one cycle late, which the cycle rule of A.8 forbids.

### 23.1 What changes and what does not

- **No value at any host_if port changes in any cycle**, so no value at any chip port changes either (host_if's inputs
  are the same functions of the earlier outputs). No spec change and no expectation change anywhere.
- The OP bus and the strobes `arm`, `recclose`, `mark`, `reccfg`, `hifclr` of cycle h are computed in h−1 from the values
  host_if's registers will hold in h (their D inputs, the synchronisers' stage before `*_s` included) and held in new
  registers (23.3); in h only a small term follows the register (23.4). 17.2's sentence "no register between an action
  point and the OP bus or a strobe" now describes the values of 17.5-17.8, not the structure; their cycles are unchanged.
- `rdb_req`/`rdb_addr`, `miso`, `err`, `crc`, `rec_cfg*` and every internal next-state equation of 17.4-17.7 are not
  changed (the internal equations keep using the terms of their own cycle; only outputs use the new registers).

### 23.2 The values of cycle c+1, computed in cycle c

x⁺ is the value x has in c+1. Pins (17.4: x1 <- pad, x_s <- x1, x_p <- x_s): cs_s⁺ = cs1, cs_p⁺ = cs_s, sck_s⁺ = sck1,
sck_p⁺ = sck_s, mosi_s⁺ = mosi1. So cs_fall⁺ = cs_s ∧ ¬cs1 and

- rise⁺ = ¬cs1 ∧ ¬cs_s ∧ ¬sck_s ∧ sck1 (`hif_n_rise`; 17.4's rise on the pins of c+1, ¬cs_fall⁺ reduced under ¬cs1).
- **Lemma.** rise⁺ = 1 ⇒ cs_s = 0 and rise = 0 (a rise needs sck_s = 1), so cycle c has no H1 clear, no rise and no byte
  completion. Every group-F register except `hif_misosh` and `hif_busyf` changes only under cs_s, rise, bdone or a term
  with the factor bdone (17.4: bitc, sh under rise; bytec, par, cmd, ign, ref under bdone; addr, past, hi, hold, snap,
  rxl, txl under acc, act, go, launch slots, all with the factor bdone), so each keeps its value: r⁺ = r. Hence
  b⁺ = {sh, mosi1} and bdone⁺ = rise⁺ ∧ bitc = 7 (`hif_n_bdone`).
- Let T(bdone, b) be the byte-step terms of 17.5 and 17.8 that read only group-F registers other than `hif_misosh` and
  `hif_busyf`, the byte value b and its completion bdone: act, ill_now, acc, go, the six non-pop OP terms (op_wprog …
  op_wreg) and the non-pop OP fields (valid, type, addr, data with 17.8's priority), and the strobe precursors
  hifclr = acc ∧ HIFCLR ∧ k = 1, reccfg = acc ∧ RECCFG ∧ k = 4, mark_pre = acc ∧ MARK ∧ k = 2 ∧ ¬ref, arm_pre = bdone ∧
  k = 0 ∧ b = 0x06, recclose_pre = bdone ∧ k = 0 ∧ b = 0x08. Every one of them is 0 when bdone = 0. Then T in c+1 =
  T(bdone⁺, b⁺) evaluated on the registers of c, **in every state, reachable or not**: under rise⁺ by the lemma; when
  rise⁺ = 0 both sides are 0.
- pop: pop_v⁺ = `hif_pop_pend`'s D ∧ (`hif_pop_cnt`'s D = 0) (the D inputs of 17.6's pop commit; exact in every state;
  for the planted `Pop_at_5` it is pop_issue of c).

### 23.3 New registers (R+C on `rst_sync_n` through `Rst.spec`, reset 0, no enable; 36 flip-flops)

They extend the group table of 17.3 (the A.11 classification of isa L10155-L10156 reads 17.3 and this table).

| name | bits | group | D in cycle c | value in cycle c+1 |
|---|---|---|---|---|
| `hif_op_valid`, `hif_op_type`, `hif_op_addr`, `hif_op_data` | 1, 3, 10, 16 | F (the command decode, A.3.1 L10149; next value 0 after a cycle with cs_s = 1: rise⁺ has the factor ¬cs_s, and the D goes through 17.3's clear) | the non-pop OP fields of T(bdone⁺, b⁺), all 0 when pop_v⁺ = 1 | the OP of c+1 if it is not a pop, else 0 |
| `hif_pop_now` | 1 | O (the XFER pop commit: a committed pop is issued also after CS_n rises, A.3.1 L10152-L10153) | pop_v⁺ | pop_v of c+1 |
| `hif_act_hifclr`, `hif_act_reccfg`, `hif_act_mark`, `hif_act_arm`, `hif_act_recclose` | 1 each | F (as above) | hifclr, reccfg, mark_pre, arm_pre, recclose_pre of T(bdone⁺, b⁺) | that term of c+1 |

### 23.4 Outputs in cycle c (registers of c, inputs of c)

- `op_valid` = `hif_pop_now` ∨ `hif_op_valid`; `op_type` = {`hif_pop_now` ∨ `hif_op_type`[2], `hif_op_type`[1:0]};
  `op_addr` = {(`hif_pop_now` ? `hif_pop_core` : 0) ∨ `hif_op_addr`[9:8], `hif_op_addr`[7:0]}; `op_data` =
  `hif_op_data`. The non-pop registers are 0 whenever `hif_pop_now` = 1, so this is 17.8's selection with the pop first.
- `hifclr` = `hif_act_hifclr`, `hifclr_m` = hifclr ? B : 0; `reccfg` = `hif_act_reccfg`, `reccfg_pair` = reccfg ?
  {hi[0], B} : 0; B = {sh, mosi_s} (registers of c, as before).
- **Terms that stay after the register** (inputs of cycle c, decided in that cycle by the spec): `mark` = `hif_act_mark`
  ∧ ¬rec_state[1] (A.6.12: refused if not recording at the action point), `mark_tag` = mark ? {hi, B} : 0;
  `recclose` = `hif_act_recclose` ∧ ¬rec_state[1]; `arm` = `hif_act_arm` ∧ ¬(busyf ∨ ran ≠ 0 ∨ ¬rec_state[1] ∨
  ¬chain_empty) (A.3.3 L10200: refusal conditions in the cycle byte 0 completes; A.6.11; busyf is host_if's own register
  and is kept here so that no `busy` input of c−1 enters the D path). These terms read 1 to 6 bits and are 1 to 3 gates
  deep; ran, rec_state and chain_empty are inputs of the same cycle and cannot be known in c−1.
- Every other output and every internal next-state equation as before (23.1).

### 23.5 Invariant (what the tests of 23.7 check)

For every cycle c and every input sequence (pads with any timing the synchronisers pass, every core and recorder input
free, `rst_sync_n` free): every host_if output in c equals that of the combinational host_if of 482bad21. This includes
reset cycles (RD-64: with the asynchronous reset every register, the new ones included, is 0 in a cycle with
`rst_sync_n` = 0, and the combinational outputs of the reset state are 0; in Cyclesim, which models only the synchronous
clear (section 3.2), the new registers reach 0 at the same edge as every other register, and before it they hold the
prediction of the state that is still held), CS_n rising mid-byte (rise⁺ = 0), back-to-back commands and the shortest
SCK half-period the synchronisers pass (one cycle: rise⁺ and rise are never both 1). Because 23.2 holds in every state,
the equality is also inductive: if both hold equal values in every register they share in some cycle, every output
agrees from then on.

### 23.6 Variants (`Host_if.Variant`; tests only)

- `Comb_ref`: the OP bus and the five strobes computed in their own cycle exactly as before W6-T1 (17.8): the reference
  of 23.7.
- `Op_registered` (17.12, kept): the outputs of the good host_if registered once more, one cycle late (planted defect).
- `Op_early` (new planted defect): the D inputs of the 23.3 registers used in place of the registers, one cycle early.

Each planted defect must be red in 23.7 (a) and (b).

### 23.7 Tests (`test/rtl/hostif_retime/`; output and exit codes as in section 9)

(a) `test_retime.exe GROUP [good|op_registered|op_early]`: one Cyclesim circuit with two host_if instances on the same
inputs, the variant under test and `Comb_ref`, and every output of both compared in every cycle (first mismatches
printed as `ASSERT FAIL: <group> seed <s> cycle <c>: <output> dut=… ref=…`). Group `directed` (fixed seed): every OP
type, the pop, every local action accepted and refused, READ/RDBOOT/NOP, illegal bytes, at A.2.2 timing and at the
shortest SCK half-period, back-to-back frames, CS_n rising mid-byte and mid-word, reset in the middle of a command and in
the cycle of an action point. Group `random`: 5 seeds × 240 000 cycles: random frames (commands biased to legal), random
pads in stretches, random core and recorder inputs, random resets. Every loop has a fixed cycle count; coverage lines
(each OP type, each strobe, the pop, aborts, resets inside frames, back-to-back, shortest half-period) must be non-zero.

(b) `run_equiv.sh`: formal comparison of the generated Verilog of two host_if builds (`gen_hostif.exe`): yosys
`equiv_make`/`equiv_simple`/`equiv_induct` over the matched names (ports, registers, named wires; Hardcaml's `_n` wires
hidden), `equiv_status -assert` (the induction step of 23.5), and a SymbiYosys BMC miter (reset in step 0, every input
free every step, outputs compared every step) to the depth stated in the result. Required: the good build equal to
`Comb_ref`; `Op_registered` and `Op_early` unproven and BMC-red with a trace. The package also runs the good build
against the host_if of 482bad21 (staged from that commit) with the same script.

(c) Runner step `hostifrt` of `test/rtl/in-image.sh` (after `hostif`): (a) good PASS and each planted defect FAIL in
both groups with an `ASSERT FAIL` naming an output, usage errors rc 2; (b) as stated.

### 23.8 Measure (package step 4)

Route A, `docs/plans/w6-t1/measure.sh`: the longest combinational path in cells (yosys `ltp -noff` and the equivalent
`depth.py`) of the flat product and of the hierarchy-kept view, overall and from the host_if registers, split into the
host_if part and the rest, per host_if output port; flip-flops and area of `protoemu_host_if` (stat -liberty), before
(482bad21) and after. Measure only; the numbers go to `docs/plans/w6-t1/README.md`.

## 24. W7-R1: generic CRC_OK at a tick that applies CRC_INIT in a CRC slot (written 2026-12-07 before the code, package `docs/plans/w7-r1/`)

**Spec** (isa at HEAD of w7, unchanged since 373eea05): §6.9.2 L5088 (generic CRC_OK is recomputed "at every tick that
updates CRC_R: a data bit with CRC_EN = 1, and every CRC_INIT application ... with the new value"; "the other changes
of CRC_R (the CRC_XOROUT step and the shift of every CRC slot of a CRC phase, §6.5.4) do not recompute CRC_OK"); rows
159 (L11260) and 346 (L11447); §6.5.5 L4951 (CRC_INIT: CRC_R ← CRC_INIT ∧ mask at the tick event whatever its slot);
order §6.4.2 L4681-4706 and row 148 (L11249): CRC_INIT (step 2) before the slot decision (step 3). Main-session ruling
(DISPATCH W7-R1): at a tick that applies CRC_INIT in a CRC slot the one CRC_OK event is the CRC_INIT application.

**Finding.** Up to 73915844 the engine compared the CRC_R of the next cycle (`crc_tick`, 18.5 "CRC_R′"): at a tick that
applies CRC_INIT and is a transmit CRC slot (the first slot of the phase an OUTCRC opens, row 4, or a later one, row 2)
that is the value after the XOROUT step and the shift, not CRC_INIT ∧ mask.

**Rule (replaces "CRC_R′" in the CRC_OK line of 18.5).** CRC_OK(x+1) = event ? ((V ∧ mask) = (RESID ∧ mask)) : …, with V
= CRC_R after the tick's last CRC_OK event: at a tick whose slot is a transmit CRC slot (and not engine learn) V = CRC_R
after step 2 (CRC_INIT ∧ mask when CRC_INIT is applied; the event is then the CRC_INIT application); otherwise V =
CRC_R′ (after a data step, or CRC_R after step 2 when the slot changes nothing; engine learn: the receive side's value,
RD-121). Every other CRC_OK event and the clear are unchanged. In `engine.ml`: `crc_ok_src = mux2 (ttx ∧ crc_slot ∧
¬el) crc1 crc_tick`, 16 two-input multiplexers before the comparator; no register added or renamed.

**Planted defect** `crc_ok_after_slot` (`Engine.Variant`, in `planted`): the old comparison (`crc_tick`).
`crc_ok_on_shift` keeps comparing `crc_tick` at its extra event, as before.

**Test** `test/rtl/test_crc_ok.exe [good|VARIANT]` (runner step `engine`): literal expectations from the spec lines
above (cases listed in the file header and in `docs/plans/w7-r1/README.md`); good PASS, `crc_ok_after_slot` FAIL.

## 25. W7-R2: RDBOOT accepted only when the closed BOOT tape is drained (written 2026-12-11 before the code, package `docs/plans/w7-r2/`)

**Spec** (design v1 §13 change record S82, L735, commit 80bdd340): isa A.6.14 L10555-10556: RDBOOT is accepted only
while REC_STAT.STATE = 3 and REC_STAT.CHAIN_EMPTY = 1, otherwise refused (ACK 0x00, MISO 0x00 to the end of the frame,
no error bit); restated in A.5 L10255, A.7 L10570, A.11 H3 L10843, tape §8.5 L995, §8.6 L1044, TA45 L1837. CHAIN_EMPTY
in BOOT (A.9 L10696, tape §9.2 L1093-1097): the tape is closed and every word of it, closing words included, is in the
SRAM. Where the refusal is decided is unchanged: the cycle byte 0 completes, from the inputs of that cycle (A.3.3
L10200), held for the whole frame (`hif_ref`).

**Finding.** Up to d014f5f1 `ref0` refused RDBOOT for `rec_state ≠ 3` only. STATE is 3 from the end of the tape while
the closing words (overflow 7, RECCLOSE 5; tape §8.3 L908-918) are still being written, so an RDBOOT decided in that
window was accepted while the record SRAM was still written (W7-R2 DISPATCH, failure evidence).

**Rule.** RDBOOT term of `ref0` (17.5): `bd.rdboot ∧ ¬(rec_state = 3 ∧ chain_empty)`, with `chain_empty` the
recorder's REC_STAT.CHAIN_EMPTY (20, `chain_empty` = `rec_state_q` = 3 ∧ no closing word left ∧ FF queue empty in
BOOT). One AND gate more in `hw/rtl/host_if.ml`; no register added or renamed. Since `ref0` with `chain_empty = 1`
in BOOT implies an empty FF queue and no closing word left, an accepted RDBOOT sees no record-SRAM write from its
decision cycle on (the port of 20 then has no write competing with the RDBOOT reads).

**Planted defect** `rdboot_no_chain_empty` (`Host_if.Variant`, in `planted`): the old term (`rec_state ≠ 3`); FAIL in
group `rdbce` (runner step `hostif`).

**Tests** (`test/rtl/test_host_if.exe`, runner step `hostif`): group `rdbce` (host_if alone, recorder inputs driven:
STATE × CHAIN_EMPTY at the CS_n fall, CHAIN_EMPTY or STATE changed in the byte-0 cycle and one cycle later; literal
MISO bytes, rdb_req count, HIF_ERR, and the per-cycle Ref, whose RDBOOT refusal follows S82 since 88b9c78d); group
`chiprdb` (the product chip `Chip.Config.sim` through its pads: case (c) frames in STATE 0, 2, 1; overflow by the FF
queue and by the full SRAM with RDBOOT byte 0 completing at s3 − 1, s3, s3 + 1, L − 1, L, L + 1, L + 2, where s3 is
the first cycle with STATE 3 and L the cycle the last closing word (TAPE_END word 1) is written; RECCLOSE of the BOOT
tape followed by the earliest RDBOOT an A.2.2 host can send). Cases and expected values: `docs/plans/w7-r2/README.md`.

## 26. W7-R3: trace-port beat grid; no skeleton tie on the pads (written 2026-12-13, package `docs/plans/w7-r3/`)

### 26.1 A word starts only on a beat boundary (`hw/rtl/recorder_trace.ml`)

**Spec.** tape §10.1 L1268 (one beat lasts 2^k_trace cycles; on silicon k_trace ≥ 1), §10.2 L1281-1283 (FRAME = 1 in
beat 0; idle TRACE = FRAME = 0; **each TRACE and FRAME pad changes at most once per beat**, so with k_trace ≥ 1
adjacent edges are at least 2 cycles apart); isa L485, L8934 (self-imposed toggle limit f_clk/4).

**Finding** (DISPATCH W7-R3, a product-netlist simulation at W = 4, k_trace = 1): up to cd8edb4b `ser_ready` was 1 in
every idle cycle and `trc_div` was held while idle, so a word whose NWV rose in the first idle cycle e+1 after a word
that ended in e was taken in e+1 and started in e+2: a TRACE pad went to 0 in e+1 and to the next word's value in e+2,
two edges 1 cycle apart. Tape §9.3 L1181-1183 ("takes … iff … idle or in the last cycle of the last beat") describes
that old rule; L1283 forbids its result. This section follows L1283 (the main session's dispatch); the §9.3 wording is
a point for the main session (W7-R3 for_main).

**Rule.** The beat grid runs on while the port is idle:
- `trc_div` counts down in every cycle, busy or idle; in a cycle with `trc_div` = 0 it reloads 2^`trc_k` − 1 (or
  2^`k_trace` − 1 under a take). An idle cycle with `trc_div` = 0 is the last cycle of an idle beat.
- `ser_ready` = (¬busy ∧ `trc_div` = 0) ∨ (`trc_left` = 1 ∧ `trc_div` = 0): a take only in the last cycle of a beat
  (idle or the word's last beat), so beat 0 of the next word starts on a beat boundary.
- **Anchor.** The grid is the one of the last word taken: its beats, then idle beats of 2^`trc_k` cycles (`trc_k` = the
  k_trace of that word) from the cycle after its last beat. After reset `trc_k` = 0 and `trc_div` = 0, so until the
  first take every idle cycle is a (one-cycle) beat boundary: the first word after reset starts in the cycle after the
  cycle its NWV is 1 and the port may consume, as before; from then on the grid is anchored at that first take. A
  k_trace changed while idle takes effect at the next take (which still waits for the end of an idle beat of the old
  length; §8.6 L1046-1047). TRACE_EN, the mapping interlock and ARM do not touch the grid; reset clears it.
- Consequence with k_trace unchanged: every TRACE/FRAME pad edge is a multiple of 2^k cycles after the previous edge
  of any trace pad (≥ 2^k ≥ 2 at k ≥ 1); back-to-back words are unchanged (a take in the word's last cycle).

**Timing change (queue, NWV, tape timing).** Only takes after an idle cycle move. A word whose NWV is 1 while the port is
idle is taken in the first cycle t ≥ (that cycle) with `trc_div` = 0, i.e. at most 2^`trc_k` − 1 cycles later than up to
cd8edb4b (up to 127 cycles at k = 7, 0 cycles at k = 0 and before the first take after reset); its beats are then
t+1+j·2^k … as before. While NWV waits, the next SRAM read waits too (a read needs NWV = 0, tape L1146), so the FIFO
count, the FF queue and their peaks, the cycle of a chain-full OVERFLOW (c_o), CHAIN_EMPTY (NWV = 1 keeps it 0) and
every later take can move by the same amount; the words and their order are unchanged. Tape statements that assumed
the old rule: L1119 and L1177 ("after an idle serializer: read in r, take in r + 1, read in r + 2": now take in r + 1 …
r + 2^k, the read after it one cycle after the take), L1181-1183 (above). Recorded tapes' word content is unchanged
except where a moved overflow cycle changes what the tape holds.

**Area.** No register added: `trc_div`'s next-state multiplexer changes (the idle hold becomes the decrement / reload),
`ser_ready` gains one AND with `trc_div` = 0 (already computed). The measured cell change is in
`docs/plans/w7-r3/README.md` if a run reported it.

**Planted defect** `start_off_grid` (`Recorder_trace.Variant`, in `planted`): the old rule (22.7); FAIL in `beat` and
`beatchip`.

**Tests** (`test_trace.exe beat`, `beatchip`; 22.8; runner step `recport`): written from L1268, L1281-1283 and
L1189-1190 before the fix; red on cd8edb4b (`docs/plans/w7-r3/bm-runs.txt`). The serializer model `Ser` of the
existing groups `framing`, `change`, `interlock` follows this rule for `ser_ready` since W7-R3 (its own commit, with
the measured reason).

### 26.2 No skeleton tie on the pad outputs (`hw/rtl/boundary.ml`, `cfg_table.ml`, `engine.ml`; owner rulings Q18/Q19, Q22)

**History.** W7-R3 removed the tie in 0fecff10 and reverted it in b84d0f4d: without the sink the product lint (9.1) and
the shadow step's lint of the x000 and x111 chips failed with 37 (39) `UNUSEDSIGNAL` warnings on the padded 16-bit
`Cfg_table.O` words `{zeros, core<n>_cfg_0x<aa>}` (runs `suite-20261213140157`, `lintlog-20261213151457`,
`docs/plans/w7-r3/`). Unread without the sink: `core<n>_cfg_0x00` [15:14], `0x01` [15:5], `0x03` [15:8], `0x05`
[15:8], `0x06` [15:8, 3:1], `0x08` [15:5], `0x0d` [15:10], `0x0e` [15:1], `0x12` [15:4], `0x13` [15:6], `0x14` [15:6],
`0x15` [15:1] for n = 0, 1, 2, and `core0_cfg_0x18` [15:5]. W7-R4 (package `docs/plans/w7-r4/`) fixes this at the
source (owner ruling Q22 (a); no lint waiver, `tools/lockstep/lint-waivers.vlt` unchanged) and then removes the tie.

**Rule 1: no padded configuration word (rule 15.7).** `Cfg_table.O` gives every address at its stored width
`Cfg_table.field_width a` = msb(mask) + 1 (15.9.1): the register `core<n>_cfg_0x<aa>` itself (for WRAP its logical
value), and 0 of that width where the core stores nothing (0x18, 0x19 on a core without a shadow unit). The bits above
it are not stored and read 0 (isa §2.15.1 L1211-1212: "Reserved bits have no storage: writes ignore them"; L1209:
CFGR is reserved and the host cannot read configuration back, so no reader of a whole 16-bit word exists: no CFGR, no
host readback; VIS and M read the readback stages, not configuration, §3.11). `Engine.I`'s configuration fields
take the same widths (18.3; `Engine.circuit`, the standalone test build, keeps 16-bit ports for them and takes their
low bits, so `test/rtl/test_engine.ml` and `test_crc_ok.ml` drive it unchanged). `Core_units` reads the NCO period and
H as `nco_per_h @: nco_per_l`, `nco_h_h @: nco_h_l`. Every bit a reader read before is read now (the selects are the same
bit ranges).

**NCO_CTL bits 3:1 stay as they were** (8-bit register, D = 0 on bits 3:1, or 3:2 with FOLLOW). Spec lines: isa
§2.15.3 NCO_CTL rows L1248-1250 ([0] CLKREC_EN, [1] FOLLOW_EN "reads 0 unless FOLLOW is in RTL on this core", [7:4] CLKREC_ADV;
[3:2] not named, so reserved, L1211-1212: no storage, writes ignored), §4.16 L3347-3348. The specs require no storage for
them, and they have none in silicon: they are constant-0 flip-flops that synthesis removes (measured in 19.2: 5
flip-flops per core after `synth`). Narrowing the register would change the node and width that the MAPPING row
`core<n>.CFG.0x06 node core<n>_cfg_0x06` compares and the register's name set (19.2). Without the padded word they raise
no lint warning: the register's own hold multiplexer and the store mask read all 8 bits.

**Rule 2: no tie on the pads.** `Boundary.create` returns `uo_out_lo`, `uio_out`, `uio_oe` = the crossbar's outputs;
the boundary sink and its tie are not built. The readback stages rbv1, rbv2, rbe1, rbe2 stay (isa §3.11.1, §3.11.3
L2217-2219: they feed VIS and M, which keep them). The core-internal `Signal.Unoptimized` ties of 15.4 (`Vis`, the
engine's `rephase` and `engine_owned`, `next_addr`'s unread condition bits) are unchanged; they are in no pad's cone.

**What is no longer in the netlist** (product chip `gen.exe product`: b84d0f4d's ed9557e3… → 6853e64e…):
- registers: none. The `reg` declarations (names and widths) are identical, 433 each, among them the readback stages,
  MODE, the shadow state, the latch and every `core<n>_cfg_0x<aa>`.
- named wires (5): `u_boundary$boundary_sink`, `u_boundary$boundary_tie0` (the tie; no spec function) and
  `u_boundary$core0_hold`, `core1_hold`, `core2_hold` (`Core.O.hold` = RUN ∧ INIT_HOLD, read only by the sink). They are
  not kept alive. The hold cycle itself stays (the core uses `exec` = RUN ∧ ¬INIT_HOLD; RUN and `core0_init_hold` are
  registers); only the named observation wire is gone, so the lockstep rows `mon.<n>.hold node core<n>_hold` of
  `tools/lockstep/MAPPING.md` no longer resolve (for the main session).
- unnamed logic: 22516 → 17913 `assign`s (−4603; `assign _N` 22386 → 17788, −4598): the sink's XOR tree, the
  terms only it read, and the 16-bit zero-extensions of the configuration words.
- `x & gnd` terms: 7 → 6 (the boundary tie; the six core-internal ones of 15.4 stay).
Against 0fecff10's chip f638c8ab (tie removed, padded words kept): the same registers and named wires; 56 unnamed
`assign`s fewer (the zero-extensions).

**Tests** (run `run1-20261213165900`, `docs/plans/w7-r4/`): red on the pin: `check_pad_cone.py` on b84d0f4d's chip
`PADCONE FAIL` (the sink, the tie, 7 `x & gnd` terms); b84d0f4d with only the sink removed (chip f638c8ab): product lint
`LINT RESULT FAIL (37 warnings, ...)`, 37 `UNUSEDSIGNAL`. Green on the change: product lint `LINT RESULT PASS (4
sources, 4 waivers)`; the shadow step's lint of the x000 and x111 chips PASS; `padcone`: `PADCONE PASS ... cone of
uo_out, uio_out, uio_oe 1796 nets of 17485 assigns ... 433 regs`, the five planted copies (built from the new chip)
each `PADCONE FAIL`. Runner step `padcone` is in the default list since W7-R4.

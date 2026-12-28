# check_reset_tree.py: the product reset-tree check on a synthesized netlist (W4-K step K2, 2026-11-21)

Written before the code (W4 plan row W4-K and review R21: "产品版 `check_reset_tree` 跑网表（坏例丁）"; the first
line of defence of isa 3.9 / design v1 §3.5 T6, the second being the Cyclesim reset-release test of W4-A/W4-G).
Ported from the spike's `probe/hardcaml-spike/tools/check_reset_tree.py` (frozen, not changed; W4 plan 定11). The
section **Contract** below is self-contained: role 丁 writes blind bad cases from it alone.

## Contract

**Invocation.** `python3 tools/synth/check_reset_tree.py NETLIST.json --liberty LIB [--top NAME] [--rst-port rst_n]
[--clk-port clk] [--blackbox CELLTYPE]... [--expect-flops N]`

- `NETLIST.json`: a gate netlist in yosys `write_json` form. The module `--top` (default `tt_um_hgdfub_protoemu`,
  the product's Tiny Tapeout top) is checked; it must be flat (its cells are library cells, allowed blackboxes, or
  the annotation cell below). Other modules in the file matter only as port-direction views of blackbox cells.
- `LIB`: a Liberty file. Only its top-level `cell` groups are read: each cell's top-level `pin` groups (`direction`,
  `function`) and its top-level `ff` or `latch` group (`clear`, `preset`). Groups nested deeper (for example a
  `test_cell` inside a cell) are ignored. (K3, 2026-11-22, role 丁's case RT10: a group is any `{ ... }` block,
  with or without an argument list before it: `test_cell () {` and `test_cell {` are both nested groups, and
  nothing inside them is read as the cell's own pin, ff or latch.)
- `--blackbox CELLTYPE` (repeatable): a cell type that is neither in the liberty nor a flop, allowed in the netlist
  (the product passes the two SRAM macro types). Pin directions of a blackbox cell come from the cell's
  `port_directions` in the JSON, else from the module of that name in the JSON.
- `--expect-flops N`: optional; the number of flip-flops (rule R5).

**Output and exit status.** First indented report lines (counts; the synchroniser's two stages with the names of their
Q nets; how many flops are cleared by the synchronised reset). Then exactly one verdict line, `RESET TREE OK <netlist>`
(exit 0) or `RESET TREE FAIL <netlist>: <k> problem(s)` (exit 1) followed by one line `  - <rule> <text>` per problem.
Every problem found is listed, not only the first. Unreadable input, unparsable JSON or a liberty without cells:
a line starting `check_reset_tree:` and exit 2.

**Definitions.**
- A *buffer* is a liberty cell, not sequential, with exactly one input and one output pin whose `function` is exactly
  that input (for example `buf_*`, `dlygate*`). An inverter is not a buffer.
- A *tie cell* is a liberty cell with no input and one output whose `function` is `"0"` or `"1"`; its output is that
  constant. A constant bit in the JSON (`"0"`, `"1"`, `"x"`, `"z"`) is a constant too.
- The *root* of a net bit: follow drivers backwards through buffers only; the root is the first driver that is not a
  buffer: a constant (or tie cell), a top-level input port bit, an output pin of a cell, or "undriven".
- A *flop* is a cell whose liberty type has an `ff` group. Its *clear pin* is the pin named by the group's `clear`
  attribute; `"!RESET_B"` means active-low pin `RESET_B`. Its *Q pin* is the output pin whose function is `IQ`.
- `rst_n` is the 1-bit input port `--rst-port`, `clk` the input port `--clk-port`.

**Rules.** A netlist passes iff none of these is violated.
- **R0** Every cell of the top is a liberty cell or a `--blackbox` type. An unmapped yosys cell (type starting with
  `$`) fails, except a `$scopeinfo` cell with no connections (the annotation yosys `flatten` leaves). An unknown type
  fails. A connection to a pin whose direction is neither input nor output fails.
- **R1** Every sequential cell is a flop (a latch fails) with an active-low asynchronous clear (a flop type without a
  `clear`, or with an active-high clear, fails). A flop type that also has a `preset` must have that preset pin's root
  tied to its inactive constant (1 for an active-low preset).
- **R2** The reset synchroniser exists. Among the flops whose clear pin has root `rst_n`: a *first stage* takes
  constant 1 on its `D` pin (root of `D`); if several do, the first stage is the one whose Q is the `D` root of
  another flop cleared by `rst_n`, and there must be exactly one such. The *second stage* is the flop cleared by
  `rst_n` whose `D` root is the first stage's Q pin; there must be exactly one. Both stages are clocked from the `clk`
  port (root of their `CLK` pin). A missing first or second stage, or a stage clocked otherwise, is an R2 problem.
- **R3** Every flop other than the two stages has the second stage's Q pin as the root of its clear pin: buffers
  allowed. A clear whose root is `rst_n` itself (a flop that bypasses the synchroniser, including a third flop
  cleared by `rst_n`), a constant, a tie cell, an inverter or other gate, another flop, or another port is an R3
  problem.
- **R4** `rst_n` reaches, through buffers only, nothing but the clear pins of the two stages: any other cell input pin
  or top-level output port reached from `rst_n` fails (`rst_n` must not feed logic, a `D` pin, a macro, or an output).
  The synchronised reset (the second stage's Q) may feed logic: the product's R+C synchronous clear does.
- **R5** (product, new) Not vacuous: at least one flop other than the two stages is cleared by the second stage's Q;
  and with `--expect-flops N`, the number of flops (the two stages included) is exactly N.

Not in scope: clock-tree structure other than the two stages' clock, the scan or test pins of flops, timing, the
macros' own reset behaviour (they have none; v1 3.9: scrubbed after reset), the `ena` port (`test/rtl/wrapper`
checks it).

## Tests and runs

- `tools/synth/test_check_reset_tree.py` (unit tests over hand-built netlists and a tiny liberty; the spike's cases
  ported unchanged plus the R5 and default-top cases), `CHECK_RESET_TREE_IMPL=<path>` points them at another copy;
  `tools/synth/mutate_check_reset_tree.py` (author's mutants of the checker, each must fail the unit tests).
- `tools/synth/reset_tree_mutants.py`: one-connection mutants of a real netlist that passed, each must FAIL on its
  named rule (run on the product netlists in the W4-K route-A job, `docs/plans/w4-k/route-a-job.sh`).
- Run records: `docs/plans/w4-k/STATUS.txt` (K2 section) and `docs/plans/w4-k/raw/`.

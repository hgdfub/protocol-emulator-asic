# fsg: F-SELF-a without a depth bound, by one-step induction from reset (2026-12-28)

Written after a prototype had passed and before the first formal run and
before any independent case.

## 1. Purpose

F-SELF-a (isa.md section 8.15, `test/formal/props/fself_a.md`): a SHADOW core runs exactly like the same program in DRIVE and
reports nothing. W7 reported it as FAIL (not proven): bounded runs of one program and one configuration only, 775 cycles
required and not reached. Here it is proven for every program and every configuration that meets the preconditions, for runs
of any length. This goes beyond the wording of W9-Q121 (c), which names T1 and T4; the method is the same.

## 2. What is proven

Two copies of the product chip, d and s, from chip reset (`rst_n` low in the first cycle, free afterwards; every register and
the program memories start with any content, different in the two copies). In every cycle both get the same `ui_in`, the same
`uio` pad levels (d's output where d drives the pad, else a free value; isa 8.15.2) and the same host operation. A switch-MODE operation for core 0
selects DRIVE in d and SHADOW in s; that is the only difference. Under the preconditions, in every cycle:

- the frozen checker's assertions hold (`w7f5_fsa_eq.sv`: every boundary register equal except MODE[0], the shadow unit's
  per-pin state and the readback stages of pads core 0 drives; VIS; the divergence latch and counter; program-memory writes);
- `@FSG-NODIV`: the shadow unit of core 0 reports nothing, in either copy. The frozen text sees a report only through
  the latch and the counter, so it misses one when both are full (reading F5-A2); this line does not.

Preconditions: the frozen ones of `w7f5_fsa_top.sv` (P-LEARN, P-INIT, P-RUN, P-OBS, P-R1), cut out of the frozen file by the
runner. The text is changed in two places only: P-OBS path and P-OBS LISTEN are asked for while core 0 runs (`running`) and not
from the start (`post`), which is weaker, so the statement is stronger. There is no other assumption except the reset in the first cycle.

## 3. The model, and what is not the chip

- The six registers that carry a host operation from the SPI interface to the cores (`hif_op_valid`, `_type`, `_addr`, `_data`,
  `hif_pop_now`, `hif_pop_core`) are inputs: any operation in any cycle, more than SPI can deliver. isa 8.15.2 asks for "the
  same OP sequence" in both copies; what the host reads back is not part of the property. Everything else is the chip's text.
- The SRAM macros are the M1 stand-ins, as in all frozen jobs (M1 caveat unchanged).
- `_4014` is an unnamed net of the generated Verilog: the number of reports of core 0's shadow unit in the cycle. The
  runner checks the six equations by which the divergence counter adds it. The chip text is pinned by its sha256.
- The proof: hand-written lemmas (`lemmas.svh`), all assertions, none assumed; SBY `mode prove`, k = 1. A wrong lemma makes the
  proof fail, it cannot make it pass.

## 4. Interface and gates

`python3 -I -B fsg.py --root TREE --out NEWDIR [--par N] [--table FILE] [NAME...]` in the pinned image. Table (tab-separated):
NAME, EXPECT (`proof`, `refused` or `reach`), DROP (a frozen precondition to leave out, or `-`), PLANT (a JSON file in the format of
`test/formal/plants/`, applied to both copies; a `chip_sha256` in it must be this chip's; a path starting with `test/` is relative to TREE, any other to the table; or `-`),
and optionally a lemma file (relative to the table) used in place of `lemmas.svh`. A `proof` or `reach` row has neither DROP nor PLANT nor
a lemma file of its own. Row names are unique; a DROP that is not a precondition is an error; `PROVE SUMMARY` gives the number of
`proof` rows, and the done command asks for exactly one in `table.tsv`.

| gate | passes when |
|---|---|
| (start) | both frozen files are as in the property manifest; the checker is the one the frozen generator makes from this chip; the pinned equations are there |
| LEMMA | the lemma file holds no assumption, cover, directive, system function, instance, port, hierarchical name; no attribute, escaped name, `module` or `endmodule`; it drives (also inside a concatenation or a part select) only names it declares itself, and declares no name of the frozen text, of the wiring or of an input |
| MODEL | in the prepared design the assertions of the checker, of the lemma file and of the memory wrapper (its tied-off test pins) and the assumptions are exactly the lines of the source text, none lost, none added |
| PROOF | SBY passes with "successful proof by k-induction", base case and induction; a `proof` row needs two solvers (bitwuzla, boolector) |
| REACH | (`reach` row only) a simulation of the same model reaches the cover of `reach.svh`, and no precondition and no assertion fails |
| REACH-CONTROL | (`reach` row only) the same with L = 8, where the events are too close together: the simulation says that a precondition fails |

A `refused` row with a DROP or a PLANT is OK only when the solver names a failing assertion; a row about a lemma file also when
LEMMA or MODEL refuses it. A time limit or a tool error is not a refusal. "Refused" means that the proof fails with this change; the
failing line may be a lemma. The row says whether a line of the property itself (`FSA-*`, `FSG-NODIV`) was among them.

## 5. Rows

`table.tsv`: the proof; each of the seven preconditions left out (all must be needed: `refused`); the five frozen minimum examples of
W7 that the property can see (`refused`). The sixth, `w7f5_shadow_drives` (a SHADOW core that still drives its pads), is invisible to
F-SELF-a by its statement (isa: "the pad outputs differ by design"), as W7 found; it is not a row. `cases/`: defects and
lemma files by a side that has not seen `lemmas.svh`, `fsg.py` or their history.

`reach`: a proof under preconditions says nothing if they exclude every run. This row shows one run that they allow: reset and
scrub, then the start script of the W7 jobs (`jobs_w7f5.py`: E = 1, L = 2, a loop that sets and clears pin 0) as 15 host
operations, simulated by Yosys on the model; core 0 of s is in SHADOW with pin 0 checked, and two predicted edges are accepted. It does not show that
the preconditions leave room for LEVEL and REL on an open-drain pin, for E = 0 or L = 255, or for events at the least distance.

## 6. Fault class and stopping

- Defended: honest errors in the lemmas, the wiring, the bindings; a lost or added assumption; a chip or frozen file that is not
  the frozen one; an old output directory.
- The independent side's 27 cases are not a sample of possible defects; how many are refused is reported, not a strength.
- Not defended here: a wrong statement or precondition in the frozen files (reviewed in W7), errors in Yosys or SBY, forged logs.
- Stop: one round of independent cases with no in-class miss; at most two fixes. Good case: the proof row must still pass after
  every change.

## 7. Done command

`bash docs/plans/w15/fsg/done.sh COMMIT NEWDIR` (exit code 0; it uses our own build host and is not published, the runs are
those of the command in section 4): static checks, then `fsg.py` on COMMIT's own export with
`table.tsv` and `cases/table.tsv`.

## 8. What the pages may say afterwards

"F-SELF-a is proven without a depth bound, from reset, for every program and configuration within its preconditions", with the
preconditions named in the same place (no INIT word, LEARN off, core 0 keeps running, a checked pin watches the pad it would
drive, LISTEN off, no reconfiguration while it runs, edges of one pin at least E + L + 3 cycles apart), and that this proof was
added after the freeze of the RTL with a new model, while the frozen W7 jobs did not reach their depth. Not covered: programs
with INIT (every program that waits for a real bus's start condition through INIT), learn mode, and what the pads of the
shadow core do.

# ind: T1, T4 and the recorder lemmas L5, L6, L8, L9 by short induction (W9-Q121 (c), 2026-12-28)

Written before the first formal run and before any independent case.

## 1. Purpose

W7 left T1 and T4 bounded (192 and 106 cycles) and L5, L6, L8 not proven. The solvers were asked for 40-step induction or
left to find an invariant themselves; the words waiting in the record SRAM could not be named in a lemma. Here the
invariant is written by hand and checked by induction over one or two steps. The frozen properties (`test/formal/props/`)
and the frozen tools (`run_formal.py`, `f4_pin.py`) are used as they are and not changed.

## 2. What a proof says

The model of a row is the view the frozen runner derives from the tree for the frozen job in column JOB: same chip text, same
cut registers, same properties, same assumption (reset at the start). The top `ind_top` instantiates the frozen top as `t`
and adds lemmas, each an assertion, never an assumption. SBY then proves all assertions together by k-induction from
reset. So a lemma can be wrong or badly bound without harm: the proof then fails. If it passes, every frozen assertion
of the job holds in every cycle of every run, with no depth bound, under the frozen job's own assumption and view
(the M1 caveat and the free boundary registers of `test/formal/README.md` section 14 included).

## 3. Interface

`python3 -I -B prove.py --root TREE --out NEWDIR [--par N] [--table FILE] [NAME...]`, run in the pinned image. TREE is an export of a
commit with `hw/`, `test/formal/`, `tt/src/`, `dune-project` and `.staged`.

Table (tab-separated, `#` comments): NAME, JOB (a job of `test/formal/jobs*.py`), LEMMAS (path of a .sv file, relative to
the table), K (steps), EXPECT, PLANT (`-`, or a path of a JSON file in the format of `test/formal/plants/`, applied to
every copy of the chip in the view; not allowed in a `proof` row).
EXPECT is `proof`, `refused`, or `refused:TAG`: the check must not pass, and with TAG one of the failing assertions is a
frozen one whose source line carries `@TAG...`.

Last line `PROVE SUMMARY ok rows=N` with exit code 0, or `PROVE SUMMARY bad ...` with exit code 1. Each row prints one line per
gate, `PROVE GATE <name> <gate> ok|bad ...`, and `PROVE ROW <name> expect=... got=... OK|WRONG`.

## 4. Gates of a `proof` row (all must pass)

| gate | passes when |
|---|---|
| DERIVE | the tree's frozen `f4_pin.py` accepts the job (property freeze, pinned nets, chip key) and builds its view, as in the W7 runs |
| LEMMA | the lemma file, comments removed, is one module `ind_top` with exactly one instance `t` of the job's top, all ports passed through by name; it holds no compiler directive, no system function, no `assume`, `restrict`, `cover`, `initial`, `force`, `bind`, `property`, and no hierarchical name; every binding `// @B <name>` binds a wire declared on that line to a name inside `t`; the ports of `ind_top` are exactly the frozen top's; every statement drives only a name the file itself declares, never an input, a bound wire or a memory word; no word outside a short list of Verilog keywords and the file's own names (fix 1, after case `b_reset_tied_low`) |
| MODEL | in the prepared design the assertions and assumptions with a source line in a frozen file are exactly those of the frozen job's own prepared design, each once; no other assumption exists; every other assertion comes from the lemma file, at least one; the gate's line names the frozen properties (`@TAG`) that the row covers |
| PROOF | for each of the two engines `smtbmc yices` and `smtbmc bitwuzla`: SBY, mode prove, depth K, ends with PASS, base case and induction both pass, and says "successful proof by k-induction" |

A `refused` row passes when the row's gates do not all pass but DERIVE does; with TAG, LEMMA and MODEL must also be ok.
Engine for `refused` rows: yices only. A time limit (600 s per engine) is never a pass and never a `refused:TAG`.

## 5. The rows

`table.tsv`: seven `proof` rows (T1-M, T4-P, T4-G, L5, L6, L8, L9) and for each the frozen minimum example of W7 as
`refused:TAG`, plus the three reset audits (`refused`).

Independent cases: a side that has not seen `lemmas/` or `prove.py` writes (a) defects in the recorder's Verilog, each
with the property it must break, and (b) lemma files that try to get a false or empty proof through by honest
mistakes (an assumption left in, a frozen property missing, a wrong instance). All must be refused.

## 6. Fault class and stopping

- Defended: honest errors in the lemmas, the bindings, the table, and a proof run on the wrong view. Operator slips:
  an old output directory (NEWDIR must not exist), a wrong tree (the frozen pin guard refuses another chip).
- Not defended here: a wrong statement in the frozen properties (reviewed in W7), errors in Yosys, SBY or both solvers
  at once, forged logs.
- Stop: when one round of independent cases shows no in-class miss; at most two fixes.
- Good cases: the seven proofs must still pass after every change.
- Round 1 (`run1/`, commit 6cb95547f, `prove.py` before any fix): 37 of 38 independent cases refused. Miss: `b_reset_tied_low`,
  a lemma file that ties the reset input of `ind_top` low, so every property holds for no reason. Fix 1: the LEMMA gate's
  rule on what the file may drive. The lemma files of the seven proofs did not change.
- A plain `refused` shows that the proof does not go through, not that the defect breaks the property; only `refused:TAG`
  shows a frozen assertion failing. The argument for each defect is in the case writer's notes (not published).
- What the seven properties do not see (from the case writer's notes): the values inside records other than the
  pin state itself, for example an interval counter that is wrong by a constant, or two pins exchanged in the index.

## 7. Done command

`bash docs/plans/w15/ind/done.sh COMMIT NEWDIR` (exit code 0; it uses our own build host and is not published, the runs are
those of the command in section 4): static checks, then `prove.py` on COMMIT's own export with
`table.tsv` and `cases/table.tsv`.

## 8. What the pages may say afterwards

"T1 and T4 are proven without a depth bound", "all recorder lemmas L1 to L10 are proven", and the claim "no third
input" without the 192/106-cycle limits, if T2, T3, T5, T6 stand as they are now. Not changed: N1-UART (bounded as
planned), F-SELF-a (not proven), and the limits of `docs/specs/tape.md` section 3 (STREAM only, one design).

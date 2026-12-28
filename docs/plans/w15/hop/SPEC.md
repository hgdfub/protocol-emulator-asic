# hop: the RUN-036 halted-OP lemma, the run from reset that was missing (2026-12-28)

**The lemma** (`test/formal/props/hfreeze.md`, HOP): while all cores are halted and the scrub is done, what a host operation does to the
chip depends on the state inside the boundary and on the operation only, not on the pins.

**What stood.** The proof on the chip as it is passes from every pair of states (`f2_hop_free`: one step, two copies, every
register and memory word free, no assumption), so it holds in every cycle of every run. The planted defect
`w7f2_hop_vis_gate` (a configuration write whose result depends on an input pin) turns it red from a free pair of states
(`f2_hop_me_free`). The project counts a proof only if the planted defect is also shown red in a run from reset. The bounded
search for that run needs about 330 steps and reached its time limit near step 280, twice; so the lemma stood as "not proven".
The good half of that rule was ruled covered by `f2_hop_free` in W7 (W7-171).

**What is added.** `hop.py` simulates the frozen two-copy top, unchanged and nothing cut, from reset through the scrub, and then sends one
SPI frame to both copies: a write of the output select of `uo_out[0]`. An input pin that the cores can see is 1 in one copy and 0 in the other.

| run | must show |
|---|---|
| good (the chip as it is) | no assertion of the frozen top fails; its three covers are reached: the premises hold, with an operation, with different pins |
| planted | the same covers, and exactly one failing assertion: `@HOP-REG chip_osel_uo_0`, the register whose write the defect gates |

This is a run, so it shows that the defect is reachable and seen; it proves nothing about the good chip, `f2_hop_free` does that. No
independent cases: the only new thing that decides is the frozen top's own assertion, seen red and green here.

**Command**: `python3 -I -B docs/plans/w15/hop/hop.py --root TREE --out NEWDIR` in the pinned image. **Done command**:
`bash docs/plans/w15/hop/done.sh COMMIT NEWDIR`, exit code 0 (it uses our own build host and is not published; static checks; `HOP SUMMARY ok runs=2` from COMMIT's own
export). `f2_hop_free`, `f2_hop_cover_free` and `f2_hop_me_free` ran again in the final run (`docs/plans/w15/form/logs/`, container chip-c).

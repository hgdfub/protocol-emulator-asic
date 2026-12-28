# W11-JUDGE-D1 coverage of the mandatory lists by points of the specification model (fix 1, list repair 2)

Written by `test/judges/td_d1/d1cover.py --write`; the offline tests fail when this file is stale or a point is OPEN. Do not edit.



A **place** is one spot of the specification model (`d1_synth` with the spec modules) where a chip can be wrong on its own; every family of places is a loop over the model's tables. At each place the fixed **dictionary** of wrong behaviours is generated; a **point** is one behaviour at one place, and its wrong chip is the model chip with that behaviour there and nowhere else. Per point: the first mandatory row on which the whole judge is red and the red columns (`row`); without such a row the wrong chip is searched against the right chip on every row of the model up to a bound (every sequence of up to 2 commands, 3 for the stale-pause and queue-depth places, one sample command per kind, each later command queued or spaced, on the point's plan; per-protocol places on the nominal 125-kHz plan; a place in the run: the shortest queued chain of that many commands): no row of the search red = `equivalent` (searched N rows); a row red = the point is **uncovered**: `reduced` if a listed reduction takes it (witness row printed), else `OPEN`. `limit` = no row of the grammar or the profile can ask for it (stated, not generated). `bench` = the point's model chip is no program this bench can be given (the power-up constant, below): counted apart, never as red. A plan name is a program of its own (PROFILE 1.6): bounds are taken per plan.

**The end of the dump and column `sig`.** The model's dump grows with a late chip, the bench's ends 4,000 cycles behind the planned end of the run. A wrong chip whose last stop ends behind that moment is counted red in `seq` and `sig`; one that leaves 300 (EM4305) or 64 (T55xx) periods of field or less before it is counted red in `sig`: the third-party decoder closes a command only behind that much field (its `nogap`), so its texts end one command early (the offline test `t_srd_late_chip` runs the real decoders on such waves). On a row with `--sig no` there is no `sig`. Apart from this end rule the decoder is not modelled here (its expected texts are handed in): only spec-derived columns decide.

**The fault model the lists are built for:** a chip that is the specification model except for ONE wrong behaviour of the dictionary at ONE place. Outside it, and not claimed: two or more wrong behaviours at once (one may hide another); a place of the model multiplied by a factor the table does not multiply it by (the reductions R3 to R5 below; R1, R6 and R7 with their uncovered points; the cells of R6's joint product that no row has); state the model does not have (anything a chip remembers across runs, the content of the tag, a queue deeper than the rows have: four queued commands behind the first, and the search goes to two); counts beyond the longest row (a pause above 2,292 periods, a command above 70 bits, a run above 2.03 million clock cycles: at EM4305 that is a third command at 100 kHz and a fourth at any carrier); values between the dictionary's (a count off by two is assumed red where off by one is); what this bench cannot be given (the program's power-up constant, below); and whatever a row cannot ask (the limits). The wrong chips here are generated from the same model the judge was written against: that every one is red on its row shows that the table agrees with itself, not how strong the judge is; the measure of strength is the blind testers' own cases, plans and wrong chips (STATUS.txt).

The dictionary: a counted value n (periods, or bits): `-1`, `+1`, `narrow` (n less its top bit: a counter or field one bit narrower), `time` (kept as the time it has at 125 kHz, where the carrier is another); a bit: `0->1`, `1->0`; a stored value behind another: `smaller`, `larger` (the stale one kept), `or`, `and`; a command in the queue: `drop`; a carrier half period: `high-27`, `high+27`, `low-27`, `low+27` ns; the carrier period at a limit carrier: 50 ns outward; the start of a run: `late`, `high0`; behind the last command: `stop`, `off`; a host-side signal: `set`.

## Totals

The same table (the places and points as they are now) against the list as it was at each FINAL.

| Protocol | List | Rows | Rules | Places | Points | With a row (red) | Equivalent (search) | Uncovered: reduced (R1, R6, R7) | Uncovered: OPEN | Not showable on this bench (PU constant) | Cannot be expressed (limit) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| em4305 | the first FINAL (ddd0f5dd0) | 19 | 16 | 381 | 823 | 581 | 29 | 88 | 104 | 14 | 7 |
| em4305 | fix 1 (d2dcf4f71) | 32 | 16 | 381 | 823 | 722 | 29 | 48 | 3 | 14 | 7 |
| em4305 | now (list repair 2) | 34 | 16 | 381 | 823 | 733 | 29 | 40 | 0 | 14 | 7 |
| t55xx | the first FINAL (ddd0f5dd0) | 19 | 15 | 397 | 979 | 601 | 41 | 155 | 157 | 16 | 9 |
| t55xx | fix 1 (d2dcf4f71) | 28 | 15 | 397 | 979 | 870 | 41 | 43 | 0 | 16 | 9 |
| t55xx | now (list repair 2) | 32 | 15 | 397 | 979 | 911 | 41 | 2 | 0 | 16 | 9 |

The first FINAL = the 19 rows per list of commit ddd0f5dd0 (the list `BASE` of the script), fix 1 = the first 32 and 28 rows (both pinned by digests in the offline tests). OPEN at an earlier list: uncovered there and taken by no reduction; the rows added since took them. COVERAGE.md as it was at fix 1 had 697 and 792 points: it counted the power-up points as red or equivalent, had no place for the first field stop by command kind and by place in the run, and judged no late chip against the decoder's end (the second blind round's L2, L1, L3). Rules = the rules of PROFILE.md the places are cut from (C1-C3, E1-E7, T1-T6, and sections 1.1, 1.4, 1.5, 1.6, 2.6 / 3.6, 5 where a place has no numbered rule).

## The power-up constant: not showable on this bench

The points `pu/<plan>:*` are generated like every counted value, and their model chip (the field on for another time before the first command) is judged: the result is printed in the tables as what the MODEL chip does. It is not counted as red, because the bench pushes the first command's words itself, PU + 40 periods after the start (PROFILE 1.5), and a program waits for its words: a wrong power-up constant in the program gives the right wave (the second blind round's real variants EV1 and TV1: verdict PASS with pu=462 and pu=424 where the constant was 157 and 119). The model chip of a PU point sends without waiting for its words, which no program on this bench does. What would show the constant: a bench that offers the first words before the power-up time has passed (at the start of the run), so that the program's own count is what delays the command.

## Reductions (attack these first)

R1, R6 and R7 take generated points: those are uncovered and listed below with a witness row. R3 to R5 are products the places are not multiplied by. R2 of fix 1 (the first field stop of a spaced command x em125s23) is closed by row E34.

| # | What is reduced | Why the factors are independent in the model | The chip it leaves open |
|---|---|---|---|
| R1 | pause behind a command x edge-timing plan (em125s23, t55min, t55max): shown at the nominal plan of the same carrier; the edge plan shows the behaviours at its largest pause only (main's ruling, size B) | a plan variant may change the carrier period and the timing values only (PROFILE 1.6: 'variants that differ only in them'); the model's pause is pause(command, per) and takes none of the timing values | a chip whose edge-timing plan keeps its own pause per command and has one wrong number other than the plan's largest |
| R3 | content (every bit of every field, bit counts, runs of ones), the queue, stale values and what follows the last command x plan: one place per protocol, on whichever plan a row has it (the longest command's bit count is a place of every plan: nmax) | the model's script of a row depends on the plan only through the period and the timing values: with those set equal, the scripts of a command under every plan are the same list | a chip that sends a wrong bit, miscounts a run of ones or mishandles its queue in one plan only |
| R4 | pause behind a command x the command before it x the command behind the pause x the command's place in the row (first, second, third): one place per plan and command, with whatever neighbours the row has | the model's pause behind a command is one number per (plan, command): the same item in the script whatever stands before the command or behind the pause; the places stale/pause show one neighbour effect in each direction, on one plan | a chip whose pause behind a command is right behind a first command and wrong behind a later one, or depends on the command that follows, in a combination no row has |
| R5 | timing of a bit (E3-E5, T3, T4) x the command kind and the bit's position: one place per plan and context (the bit before it, first bit, last bit), at the first bit of a row that has the context | the model's items of a bit depend on the bit, the bit before it and the plan's timing values only: the same list for the same bits in every command kind and position | a chip that stretches one bit only at one position of one command kind (content at every position is shown by the bit places; a stretched bit there is not) |
| R6 | first field stop / start gap x command kind x place in the run (1 to 5) x how the command arrived (first, queued, spaced): each factor alone is a place per plan (kind; place 2 to 5; first, queued, spaced); the joint cells are counted in 'The product R6' below, not generated as points | the model's first field stop / start gap is the plan's one value for every command of a row, whatever its kind, its place in the run and the way it arrived | a chip with a path of its own, and its own constant, for one command kind at one place in the run, in a cell no row has; and a chip whose constant is wrong from the third command on at em100 or from the fourth on at any EM4305 plan: no row under the cap has such a command (the witness rows are over it) |
| R7 | a pause LONGER than its bound x the number of commands of the row. E6 and T5 are lower bounds: a longer pause is no fault for the tag. It is red only where it uses up what the bench's time line leaves: 100 periods per command, and the tail less the 300 (EM4305) or 64 (T55xx) periods of field after which the decoder closes the last command: column sig, and seq when the dump ends inside the last command | the bench's time line grants 100 periods per command (PROFILE 1.5), so the room grows by 100 with every command and a chip late by less than 100 per pause is green on every row; the script judges the cases (the model chip starts a first or spaced command 50 periods before its planned start and a queued one 100: the numbers are the model's, a real chip's own latency moves them by some tens of periods) | a chip whose pause behind a Read Word at 149.25 kHz is the 125-kHz time (2,114 periods where 1,784: 330 late): red in sig on a row of two commands, green on E32, which has three |

Computed by the script (each must hold, or the offline tests fail):

- R1: em125s23 and em125: the same clock cycles per period (320); they differ in stop; the pause behind every command: [330, 330, 1609, 1770, 1770, 1961] and [330, 330, 1609, 1770, 1770, 1961]: holds
- R3: em4305: 24 scripts (every command kind under every plan, period and timing values set equal): the same list per kind: holds
- R4: em4305: the pause item behind each command X in 216 scripts 'A X:q B:q' (every A, X, B) and in 'X X:q': one value per X: holds
- R5: em4305: the items of each command as the first, a queued and a spaced command of a row (18 commands): the same list: holds
- R1: t55min and t55: the same clock cycles per period (320); they differ in sgap, wgap, d0, d1; the pause behind every command: [750, 750, 65, 65, 65, 65, 375] and [750, 750, 65, 65, 65, 65, 375]: holds
- R1: t55max and t55: the same clock cycles per period (320); they differ in sgap, wgap, d0, d1; the pause behind every command: [750, 750, 65, 65, 65, 65, 375] and [750, 750, 65, 65, 65, 65, 375]: holds
- R3: t55xx: 35 scripts (every command kind under every plan, period and timing values set equal): the same list per kind: holds
- R4: t55xx: the pause item behind each command X in 343 scripts 'A X:q B:q' (every A, X, B) and in 'X X:q': one value per X: holds
- R5: t55xx: the items of each command as the first, a queued and a spaced command of a row (21 commands): the same list: holds
- R6: em4305: the model's first field stop of 60 commands (every kind at every place 1 to 5, queued and spaced), ns: [440000]: holds
- R6: t55xx: the model's start gap of 70 commands (every kind at every place 1 to 5, queued and spaced), ns: [120000]: holds
- R7: em149, the pause behind a Read Word (1,784): 330 late on a row of two commands: red in ['sig']; 100 late there: green; 330 late on a row of three: green; both pauses of that row 100 late: green: holds
- R7: t55f149, the pause behind a page read (65): every pause of a row of five commands 99 late: green; one pause 300 late there: green (five commands leave 500 periods and the tail's 36): holds

## The product R6: first field stop / start gap x command kind x place in the run x how it arrived

A cell = one plan, one command kind, one place in the run (1 to 5), and for a later place whether the command was queued or spaced. A cell has a row when a mandatory row has such a command and is red on the two model chips whose first field stop / start gap is one period short, and one period long, at that command only. Cells without a row are the reduction's count: a chip that is wrong in such a cell alone passes every mandatory row. Each factor alone is a place of the tables below (`first/<plan>/first|queued|spaced`, `first/<plan>/kind/<kind>`, `first/<plan>/pos/<n>`).

| Protocol | Cells | With a row at fix 1 | With a row now | Without a row (the count of R6's joint product) |
|---|---|---|---|---|
| em4305 | 180 | 30 | 34 | 146 |
| t55xx | 315 | 51 | 64 | 251 |

The cells with a row (place and arrival: `1`, `2q` = second, queued, `3s` = third, spaced; then the row):

| Protocol | Plan | Kind | Cells with a row | Without |
|---|---|---|---|---|
| em4305 | em125 | login | 1 E03-login | 8 |
| em4305 | em125 | write | 1 E02-write, 2q E09-login-wr | 7 |
| em4305 | em125 | read | 1 E01-read, 2q E08-wr-rd, 2s E10-rd-rd, 3q E20-rd0-dis | 5 |
| em4305 | em125 | protect | 1 E04-protect | 8 |
| em4305 | em125 | disable | 1 E05-disable, 2q E20-rd0-dis | 7 |
| em4305 | em125s23 | login | 1 E14-s23-q | 8 |
| em4305 | em125s23 | write | 1 E13-s23 | 8 |
| em4305 | em125s23 | read | 1 E34-s23-sp-q, 2q E14-s23-q, 3q E34-s23-sp-q | 6 |
| em4305 | em125s23 | protect | 1 E21-s23-prot | 8 |
| em4305 | em125s23 | disable | 1 E33-s23-dis, 2s E34-s23-sp-q | 7 |
| em4305 | em100 | login | 1 E22-f100-login | 8 |
| em4305 | em100 | write | 1 E15-f100 | 8 |
| em4305 | em100 | read | 1 E25-f100-rd0, 2q E22-f100-login, 2s E28-f100-sp | 6 |
| em4305 | em100 | protect | 1 E27-f100-prot | 8 |
| em4305 | em100 | disable | 1 E23-f100-dis | 8 |
| em4305 | em149 | login | 1 E17-f149-q, 2q E30-f149-runs, 3s E30-f149-runs | 6 |
| em4305 | em149 | write | 1 E16-f149 | 8 |
| em4305 | em149 | read | 1 E32-f149-rd, 2q E17-f149-q, 3q E29-f149-dis-prot | 6 |
| em4305 | em149 | protect | 2q E29-f149-dis-prot | 8 |
| em4305 | em149 | disable | 1 E29-f149-dis-prot | 8 |
| t55xx | t55 | write | 1 T01-write, 2s T12-wr-wr | 7 |
| t55xx | t55 | pwrite | 1 T04-pwrite, 2q T21-pwr-q | 7 |
| t55xx | t55 | aor | 1 T08-aor, 2q T20-aor-prd-rd | 7 |
| t55xx | t55 | read | 1 T06-read, 2q T10-reset, 4q T20-aor-prd-rd | 6 |
| t55xx | t55 | pread | 1 T07-pread, 3q T20-aor-prd-rd | 7 |
| t55xx | t55 | page | 1 T09-pages, 2q T09-pages, 5q T20-aor-prd-rd | 6 |
| t55xx | t55 | reset | 1 T10-reset, 3q T21-pwr-q | 7 |
| t55xx | t55min | write | 1 T13-min, 2q T30-min-chain | 7 |
| t55xx | t55min | pwrite | 2q T22-min-pwr | 8 |
| t55xx | t55min | aor | 1 T30-min-chain | 8 |
| t55xx | t55min | read | 1 T29-min-rd, 3q T30-min-chain | 7 |
| t55xx | t55min | pread | 1 T14-min-q | 8 |
| t55xx | t55min | page | 2q T14-min-q, 3q T22-min-pwr, 4q T30-min-chain, 4s T22-min-pwr, 5q T30-min-chain | 4 |
| t55xx | t55min | reset | 1 T22-min-pwr | 8 |
| t55xx | t55max | write | 1 T15-max | 8 |
| t55xx | t55max | pwrite | 1 T23-max-pwr | 8 |
| t55xx | t55max | aor | 1 T31-max-chain | 8 |
| t55xx | t55max | read | 1 T16-max-q | 8 |
| t55xx | t55max | pread | 2q T31-max-chain | 8 |
| t55xx | t55max | page | 2q T23-max-pwr, 3q T31-max-chain, 3s T23-max-pwr, 5q T31-max-chain | 5 |
| t55xx | t55max | reset | 2q T16-max-q, 4q T31-max-chain | 7 |
| t55xx | t55f100 | write | 1 T17-f100, 3q T26-f100-rst | 7 |
| t55xx | t55f100 | pwrite | 1 T24-f100-pwr | 8 |
| t55xx | t55f100 | aor | 1 T25-f100-aor | 8 |
| t55xx | t55f100 | read | 2q T26-f100-rst | 8 |
| t55xx | t55f100 | pread | 2q T25-f100-aor | 8 |
| t55xx | t55f100 | page | 1 T32-f100-chain, 2q T24-f100-pwr, 3q T24-f100-pwr, 4q T26-f100-rst, 4s T25-f100-aor, 5q T32-f100-chain | 3 |
| t55xx | t55f100 | reset | 1 T26-f100-rst | 8 |
| t55xx | t55f149 | write | 4q T27-f149-chain | 8 |
| t55xx | t55f149 | pwrite | 1 T18-f149, 2q T28-f149-pwr | 7 |
| t55xx | t55f149 | aor | 1 T27-f149-chain | 8 |
| t55xx | t55f149 | read | 3q T27-f149-chain, 5s T28-f149-pwr | 7 |
| t55xx | t55f149 | pread | 2q T27-f149-chain | 8 |
| t55xx | t55f149 | page | 3q T28-f149-pwr, 4q T28-f149-pwr, 5q T27-f149-chain | 6 |
| t55xx | t55f149 | reset | 1 T28-f149-pwr | 8 |

## Uncovered points (wrong chips that pass every mandatory row; counted in the totals)

A witness is the first row of the search that is red, not the shortest such row: for an R1 point a shorter row under the cap exists (another command behind the pause); for an R6 point the witness is the shortest queued chain of that many commands, and where it is over the cap no row under the cap has such a command.

| Protocol | Point | The wrong chip | Reduction | Witness: a row of the model on which it is red | Red | Cycles of the witness |
|---|---|---|---|---|---|---|
| em4305 | first/em125/pos/4:-1 | plan em125: the first field stop of the fourth command of a run: 54 periods where 55 (one less) | R6 | `em125 disable disable:q disable:q read:1:q --tim 55,18,14 --per 320` | set,tim | 2,429,840 (this witness is over the row cap) |
| em4305 | first/em125/pos/4:+1 | plan em125: the first field stop of the fourth command of a run: 56 periods where 55 (one more) | R6 | `em125 disable disable:q disable:q read:1:q --tim 55,18,14 --per 320` | set | 2,429,840 (this witness is over the row cap) |
| em4305 | first/em125/pos/4:narrow | plan em125: the first field stop of the fourth command of a run: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | R6 | `em125 disable disable:q disable:q read:1:q --tim 55,18,14 --per 320` | set,tim | 2,429,840 (this witness is over the row cap) |
| em4305 | first/em125/pos/5:-1 | plan em125: the first field stop of the fifth command of a run: 54 periods where 55 (one less) | R6 | `em125 disable disable:q disable:q disable:q read:1:q --tim 55,18,14 --per 320` | set,tim | 3,097,040 (this witness is over the row cap) |
| em4305 | first/em125/pos/5:+1 | plan em125: the first field stop of the fifth command of a run: 56 periods where 55 (one more) | R6 | `em125 disable disable:q disable:q disable:q read:1:q --tim 55,18,14 --per 320` | set | 3,097,040 (this witness is over the row cap) |
| em4305 | first/em125/pos/5:narrow | plan em125: the first field stop of the fifth command of a run: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | R6 | `em125 disable disable:q disable:q disable:q read:1:q --tim 55,18,14 --per 320` | set,tim | 3,097,040 (this witness is over the row cap) |
| em4305 | pause/em125s23/write:-1 | plan em125s23: the chip's own pause behind write: 1608 periods where 1609 (one less) | R1 | `em125s23 write:3:DEADBEEF login:12345678:q --tim 55,18,23 --per 320` | tim | 2,132,560 (this witness is over the row cap) |
| em4305 | pause/em125s23/write:narrow | plan em125s23: the chip's own pause behind write: 585 periods where 1609 (the top bit of the count lost: a counter or field one bit narrower) | R1 | `em125s23 write:3:DEADBEEF login:12345678:q --tim 55,18,23 --per 320` | tim | 2,132,560 (this witness is over the row cap) |
| em4305 | pause/em125s23/read0:-1 | plan em125s23: the chip's own pause behind read0: 1769 periods where 1770 (one less) | R1 | `em125s23 read:3 login:12345678:q --tim 55,18,23 --per 320` | tim | 1,674,320 |
| em4305 | pause/em125s23/read0:narrow | plan em125s23: the chip's own pause behind read0: 746 periods where 1770 (the top bit of the count lost: a counter or field one bit narrower) | R1 | `em125s23 read:3 login:12345678:q --tim 55,18,23 --per 320` | tim | 1,674,320 |
| em4305 | pause/em125s23/read1:-1 | plan em125s23: the chip's own pause behind read1: 1769 periods where 1770 (one less) | R1 | `em125s23 read:1 login:12345678:q --tim 55,18,23 --per 320` | tim | 1,674,320 |
| em4305 | pause/em125s23/read1:narrow | plan em125s23: the chip's own pause behind read1: 746 periods where 1770 (the top bit of the count lost: a counter or field one bit narrower) | R1 | `em125s23 read:1 login:12345678:q --tim 55,18,23 --per 320` | tim | 1,674,320 |
| em4305 | first/em125s23/pos/4:-1 | plan em125s23: the first field stop of the fourth command of a run: 54 periods where 55 (one less) | R6 | `em125s23 disable disable:q disable:q read:1:q --tim 55,18,23 --per 320` | set,tim | 2,591,120 (this witness is over the row cap) |
| em4305 | first/em125s23/pos/4:+1 | plan em125s23: the first field stop of the fourth command of a run: 56 periods where 55 (one more) | R6 | `em125s23 disable disable:q disable:q read:1:q --tim 55,18,23 --per 320` | set | 2,591,120 (this witness is over the row cap) |
| em4305 | first/em125s23/pos/4:narrow | plan em125s23: the first field stop of the fourth command of a run: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | R6 | `em125s23 disable disable:q disable:q read:1:q --tim 55,18,23 --per 320` | set,tim | 2,591,120 (this witness is over the row cap) |
| em4305 | first/em125s23/pos/5:-1 | plan em125s23: the first field stop of the fifth command of a run: 54 periods where 55 (one less) | R6 | `em125s23 disable disable:q disable:q disable:q read:1:q --tim 55,18,23 --per 320` | set,tim | 3,304,400 (this witness is over the row cap) |
| em4305 | first/em125s23/pos/5:+1 | plan em125s23: the first field stop of the fifth command of a run: 56 periods where 55 (one more) | R6 | `em125s23 disable disable:q disable:q disable:q read:1:q --tim 55,18,23 --per 320` | set | 3,304,400 (this witness is over the row cap) |
| em4305 | first/em125s23/pos/5:narrow | plan em125s23: the first field stop of the fifth command of a run: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | R6 | `em125s23 disable disable:q disable:q disable:q read:1:q --tim 55,18,23 --per 320` | set,tim | 3,304,400 (this witness is over the row cap) |
| em4305 | first/em100/pos/3:-1 | plan em100: the first field stop of the third command of a run: 54 periods where 55 (one less) | R6 | `em100 disable disable:q read:1:q --tim 55,18,14 --per 400` | set,tim | 2,202,800 (this witness is over the row cap) |
| em4305 | first/em100/pos/3:+1 | plan em100: the first field stop of the third command of a run: 56 periods where 55 (one more) | R6 | `em100 disable disable:q read:1:q --tim 55,18,14 --per 400` | set | 2,202,800 (this witness is over the row cap) |
| em4305 | first/em100/pos/3:narrow | plan em100: the first field stop of the third command of a run: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | R6 | `em100 disable disable:q read:1:q --tim 55,18,14 --per 400` | set,tim | 2,202,800 (this witness is over the row cap) |
| em4305 | first/em100/pos/3:time | plan em100: the first field stop of the third command of a run: 44 periods where 55 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | R6 | `em100 disable disable:q read:1:q --tim 55,18,14 --per 400` | set,tim | 2,202,800 (this witness is over the row cap) |
| em4305 | first/em100/pos/4:-1 | plan em100: the first field stop of the fourth command of a run: 54 periods where 55 (one less) | R6 | `em100 disable disable:q disable:q read:1:q --tim 55,18,14 --per 400` | set,tim | 3,036,800 (this witness is over the row cap) |
| em4305 | first/em100/pos/4:+1 | plan em100: the first field stop of the fourth command of a run: 56 periods where 55 (one more) | R6 | `em100 disable disable:q disable:q read:1:q --tim 55,18,14 --per 400` | set | 3,036,800 (this witness is over the row cap) |
| em4305 | first/em100/pos/4:narrow | plan em100: the first field stop of the fourth command of a run: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | R6 | `em100 disable disable:q disable:q read:1:q --tim 55,18,14 --per 400` | set,tim | 3,036,800 (this witness is over the row cap) |
| em4305 | first/em100/pos/4:time | plan em100: the first field stop of the fourth command of a run: 44 periods where 55 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | R6 | `em100 disable disable:q disable:q read:1:q --tim 55,18,14 --per 400` | set,tim | 3,036,800 (this witness is over the row cap) |
| em4305 | first/em100/pos/5:-1 | plan em100: the first field stop of the fifth command of a run: 54 periods where 55 (one less) | R6 | `em100 disable disable:q disable:q disable:q read:1:q --tim 55,18,14 --per 400` | set,tim | 3,870,800 (this witness is over the row cap) |
| em4305 | first/em100/pos/5:+1 | plan em100: the first field stop of the fifth command of a run: 56 periods where 55 (one more) | R6 | `em100 disable disable:q disable:q disable:q read:1:q --tim 55,18,14 --per 400` | set | 3,870,800 (this witness is over the row cap) |
| em4305 | first/em100/pos/5:narrow | plan em100: the first field stop of the fifth command of a run: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | R6 | `em100 disable disable:q disable:q disable:q read:1:q --tim 55,18,14 --per 400` | set,tim | 3,870,800 (this witness is over the row cap) |
| em4305 | first/em100/pos/5:time | plan em100: the first field stop of the fifth command of a run: 44 periods where 55 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | R6 | `em100 disable disable:q disable:q disable:q read:1:q --tim 55,18,14 --per 400` | set,tim | 3,870,800 (this witness is over the row cap) |
| em4305 | pause/em149/read0:time | plan em149: the chip's own pause behind read0: 2114 periods where 1784 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | R7 | `em149 read:3 login:12345678:q --tim 55,18,14 --per 268` | sig | 1,328,868 |
| em4305 | pause/em149/read1:time | plan em149: the chip's own pause behind read1: 2114 periods where 1784 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | R7 | `em149 read:1 login:12345678:q --tim 55,18,14 --per 268` | sig | 1,328,868 |
| em4305 | first/em149/pos/4:-1 | plan em149: the first field stop of the fourth command of a run: 54 periods where 55 (one less) | R6 | `em149 disable disable:q disable:q read:1:q --tim 55,18,14 --per 268` | set,tim | 2,068,012 (this witness is over the row cap) |
| em4305 | first/em149/pos/4:+1 | plan em149: the first field stop of the fourth command of a run: 56 periods where 55 (one more) | R6 | `em149 disable disable:q disable:q read:1:q --tim 55,18,14 --per 268` | set | 2,068,012 (this witness is over the row cap) |
| em4305 | first/em149/pos/4:narrow | plan em149: the first field stop of the fourth command of a run: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | R6 | `em149 disable disable:q disable:q read:1:q --tim 55,18,14 --per 268` | set,tim | 2,068,012 (this witness is over the row cap) |
| em4305 | first/em149/pos/4:time | plan em149: the first field stop of the fourth command of a run: 66 periods where 55 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | R6 | `em149 disable disable:q disable:q read:1:q --tim 55,18,14 --per 268` | set | 2,068,012 (this witness is over the row cap) |
| em4305 | first/em149/pos/5:-1 | plan em149: the first field stop of the fifth command of a run: 54 periods where 55 (one less) | R6 | `em149 disable disable:q disable:q disable:q read:1:q --tim 55,18,14 --per 268` | set,tim | 2,630,544 (this witness is over the row cap) |
| em4305 | first/em149/pos/5:+1 | plan em149: the first field stop of the fifth command of a run: 56 periods where 55 (one more) | R6 | `em149 disable disable:q disable:q disable:q read:1:q --tim 55,18,14 --per 268` | set | 2,630,544 (this witness is over the row cap) |
| em4305 | first/em149/pos/5:narrow | plan em149: the first field stop of the fifth command of a run: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | R6 | `em149 disable disable:q disable:q disable:q read:1:q --tim 55,18,14 --per 268` | set,tim | 2,630,544 (this witness is over the row cap) |
| em4305 | first/em149/pos/5:time | plan em149: the first field stop of the fifth command of a run: 66 periods where 55 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | R6 | `em149 disable disable:q disable:q disable:q read:1:q --tim 55,18,14 --per 268` | set | 2,630,544 (this witness is over the row cap) |
| t55xx | pause/t55max/write:-1 | plan t55max: the chip's own pause behind write: 749 periods where 750 (one less) | R1 | `t55max write:0:0:DEADBEEF:3 write:0:0:DEADBEEF:3:q --tim 50,20,32,64 --per 320` | tim | 2,320,400 (this witness is over the row cap) |
| t55xx | pause/t55max/write:narrow | plan t55max: the chip's own pause behind write: 238 periods where 750 (the top bit of the count lost: a counter or field one bit narrower) | R1 | `t55max write:0:0:DEADBEEF:3 write:0:0:DEADBEEF:3:q --tim 50,20,32,64 --per 320` | tim | 2,320,400 (this witness is over the row cap) |

## Rows

Design rules, checked by the offline tests: a row is at most 2,050,000 clock cycles from START (the judge's memory grows with the dump); a queued link's pause plus the next command's length is at most 3,600 periods (the bench offers a command's words for 4,000 periods: no row leans on how many words a plan needs per command).

| Protocol | List | Rows | Cycles | Longest row |
|---|---|---|---|---|
| em4305 | the first FINAL | 19 | 18,922,804 | E12-prot-q 1,617,360 |
| em4305 | fix 1 | 32 | 40,463,784 | E29-f149-dis-prot 2,027,544 |
| em4305 | now | 34 | 43,301,704 | E29-f149-dis-prot 2,027,544 |
| t55xx | the first FINAL | 19 | 16,058,260 | T12-wr-wr 1,764,880 |
| t55xx | fix 1 | 28 | 31,087,152 | T23-max-pwr 1,932,880 |
| t55xx | now | 32 | 35,916,432 | T31-max-chain 1,989,520 |

Cycles = clock cycles from START to the end of the run (2,000 + the run's periods x cycles per period). The rows behind the first 19 and the points they are the first red row of (the rows of fix 1 first, then those of list repair 2):

| Row | Since | Line | Cycles | Periods | Points it is the first row of |
|---|---|---|---|---|---|
| E20-rd0-dis | fix 1 | `E20-rd0-dis em125 read:9 disable:q read:13:q` | 1,834,320 | 5,726 | pause/em125/disable:-1, pause/em125/disable:narrow, pause/em125/read0:-1, pause/em125/read0:narrow, first/em125/pos/3:-1, first/em125/pos/3:+1, first/em125/pos/3:narrow, later/disable:-1, queue/depth2:drop, stale/pause:larger |
| E21-s23-prot | fix 1 | `E21-s23-prot em125s23 protect:E6BF892E read:10:q --tim 55,18,23` | 1,695,120 | 5,291 | pause/em125s23/protect:-1, pause/em125s23/protect:narrow, pmax/em125s23:-1, pmax/em125s23:narrow, first/em125s23/kind/protect:-1, first/em125s23/kind/protect:+1, first/em125s23/kind/protect:narrow and 22 bit points |
| E22-f100-login | fix 1 | `E22-f100-login em100 login:00402000 read:12:q --per 400` | 1,368,800 | 3,417 | pause/em100/login:-1, pause/em100/login:narrow, pause/em100/login:time, first/em100/queued:-1, first/em100/queued:+1, first/em100/queued:narrow, first/em100/queued:time, first/em100/kind/login:-1, first/em100/kind/login:+1, first/em100/kind/login:narrow, first/em100/kind/login:time, first/em100/kind/read:-1, first/em100/kind/read:+1, first/em100/kind/read:narrow, first/em100/kind/read:time, first/em100/pos/2:-1, first/em100/pos/2:+1, first/em100/pos/2:narrow, first/em100/pos/2:time and 3 bit points |
| E23-f100-dis | fix 1 | `E23-f100-dis em100 disable read:7:q --per 400` | 1,368,800 | 3,417 | pause/em100/disable:-1, pause/em100/disable:narrow, pause/em100/disable:time, first/em100/kind/disable:-1, first/em100/kind/disable:+1, first/em100/kind/disable:narrow, first/em100/kind/disable:time |
| E24-f100-wr | fix 1 | `E24-f100-wr em100 write:5:10000000 read:0:q --per 400` | 1,970,000 | 4,920 | pause/em100/write:-1, pause/em100/write:narrow, pause/em100/write:time and 1 bit points |
| E25-f100-rd0 | fix 1 | `E25-f100-rd0 em100 read:6 read:11:q --per 400` | 1,458,400 | 3,641 | pause/em100/read0:-1, pause/em100/read0:narrow, pause/em100/read0:time |
| E26-f100-rd1 | fix 1 | `E26-f100-rd1 em100 read:2 read:15:q --per 400` | 1,458,400 | 3,641 | pause/em100/read1:-1, pause/em100/read1:narrow, pause/em100/read1:time |
| E27-f100-prot | fix 1 | `E27-f100-prot em100 protect:99400221 read:3:q --per 400` | 2,021,200 | 5,048 | pause/em100/protect:-1, pause/em100/protect:narrow, pause/em100/protect:time, first/em100/kind/protect:-1, first/em100/kind/protect:+1, first/em100/kind/protect:narrow, first/em100/kind/protect:time and 4 bit points |
| E28-f100-sp | fix 1 | `E28-f100-sp em100 login:3C5A0F69 read:4 --per 400` | 1,428,800 | 3,567 | first/em100/spaced:-1, first/em100/spaced:+1, first/em100/spaced:narrow, first/em100/spaced:time |
| E29-f149-dis-prot | fix 1 | `E29-f149-dis-prot em149 disable protect:0000A5C3:q read:5:q --per 268` | 2,027,544 | 7,558 | pause/em149/disable:-1, pause/em149/disable:narrow, pause/em149/protect:-1, pause/em149/protect:narrow, first/em149/kind/protect:-1, first/em149/kind/protect:+1, first/em149/kind/protect:narrow, first/em149/kind/protect:time, first/em149/kind/disable:-1, first/em149/kind/disable:+1, first/em149/kind/disable:narrow, first/em149/kind/disable:time, first/em149/pos/3:-1, first/em149/pos/3:+1, first/em149/pos/3:narrow, first/em149/pos/3:time, later/protect:-1, stale/pause:smaller |
| E30-f149-runs | fix 1 | `E30-f149-runs em149 login:FF7FEFFE login:FFFEFFF8:q login:FFF7FFFD --per 268 --sig no` | 1,871,568 | 6,976 | first/em149/spaced:-1, first/em149/spaced:+1, first/em149/spaced:narrow, first/em149/spaced:time, later/login:-1, run/9:-1, run/9:+1, run/11:-1, run/11:+1, run/12:-1, run/12:+1, run/13:-1, run/13:+1, run/14:-1, run/14:+1, run/15:-1, run/15:+1, run/16:-1, run/16:+1 and 5 bit points |
| E31-f149-wr | fix 1 | `E31-f149-wr em149 write:9:5AC3E187 read:10:q --per 268` | 1,412,484 | 5,263 | pause/em149/write:-1, pause/em149/write:narrow |
| E32-f149-rd | fix 1 | `E32-f149-rd em149 read:8 read:12:q read:14:q --per 268` | 1,625,544 | 6,058 | pause/em149/read0:-1, pause/em149/read0:narrow, pause/em149/read1:-1, pause/em149/read1:narrow |
| E33-s23-dis | repair 2 | `E33-s23-dis em125s23 disable --tim 55,18,23` | 863,440 | 2,692 | first/em125s23/kind/disable:-1, first/em125s23/kind/disable:+1, first/em125s23/kind/disable:narrow |
| E34-s23-sp-q | repair 2 | `E34-s23-sp-q em125s23 read:1 disable read:6:q --tim 55,18,23` | 1,974,480 | 6,164 | pause/em125s23/disable:-1, pause/em125s23/disable:narrow, first/em125s23/spaced:-1, first/em125s23/spaced:+1, first/em125s23/spaced:narrow, first/em125s23/pos/3:-1, first/em125s23/pos/3:+1, first/em125s23/pos/3:narrow |
| T20-aor-prd-rd | fix 1 | `T20-aor-prd-rd t55 page:1 aor:1:F0F0F0F0:q pread:0:00010000:1:q read:1:6:q page:0:q` | 1,612,880 | 5,034 | pause/t55/aor:-1, pause/t55/aor:narrow, pause/t55/pread:-1, pause/t55/pread:narrow, pause/t55/read:-1, pause/t55/read:narrow, first/t55/pos/3:-1, first/t55/pos/3:+1, first/t55/pos/3:narrow, first/t55/pos/4:-1, first/t55/pos/4:+1, first/t55/pos/4:narrow, first/t55/pos/5:-1, first/t55/pos/5:+1, first/t55/pos/5:narrow, later/aor:-1, later/pread:-1, queue/depth2:drop and 45 bit points |
| T21-pwr-q | fix 1 | `T21-pwr-q t55 page:0 pwrite:1:00000002:1:00000400:3:q reset:q` | 1,425,040 | 4,447 | pause/t55/pwrite:-1, pause/t55/pwrite:narrow, later/pwrite:-1, stale/pause:smaller and 8 bit points |
| T22-min-pwr | fix 1 | `T22-min-pwr t55min reset pwrite:0:40000000:0:00000008:6:q page:0:q page:1 --tim 8,8,16,48` | 1,399,440 | 4,367 | pause/t55min/pwrite:-1, pause/t55min/pwrite:narrow, pause/t55min/reset:-1, pause/t55min/reset:narrow, pmax/t55min:-1, pmax/t55min:narrow, nmax/t55min:-1, nmax/t55min:+1, nmax/t55min:narrow, first/t55min/spaced:-1, first/t55min/spaced:+1, first/t55min/spaced:narrow, first/t55min/kind/pwrite:-1, first/t55min/kind/pwrite:+1, first/t55min/kind/pwrite:narrow, first/t55min/kind/reset:-1, first/t55min/kind/reset:+1, first/t55min/kind/reset:narrow, first/t55min/pos/3:-1, first/t55min/pos/3:+1, first/t55min/pos/3:narrow, first/t55min/pos/4:-1, first/t55min/pos/4:+1, first/t55min/pos/4:narrow, dbit/t55min/d0/first:-1, dbit/t55min/d0/first:+1, dbit/t55min/d0/first:narrow |
| T23-max-pwr | fix 1 | `T23-max-pwr t55max pwrite:1:00000100:0:00200000:2 page:0:q page:1 --tim 50,20,32,64` | 1,932,880 | 6,034 | pause/t55max/pwrite:-1, pause/t55max/pwrite:narrow, pmax/t55max:-1, pmax/t55max:narrow, nmax/t55max:-1, nmax/t55max:+1, nmax/t55max:narrow, first/t55max/spaced:-1, first/t55max/spaced:+1, first/t55max/spaced:narrow, first/t55max/kind/pwrite:-1, first/t55max/kind/pwrite:+1, first/t55max/kind/pwrite:narrow, first/t55max/kind/page:-1, first/t55max/kind/page:+1, first/t55max/kind/page:narrow, first/t55max/pos/3:-1, first/t55max/pos/3:+1, first/t55max/pos/3:narrow |
| T24-f100-pwr | fix 1 | `T24-f100-pwr t55f100 pwrite:0:00008000:1:00000001:5 page:0:q page:1:q --per 400` | 1,793,600 | 4,479 | pause/t55f100/pwrite:-1, pause/t55f100/pwrite:narrow, pause/t55f100/pwrite:time, pause/t55f100/page:-1, pause/t55f100/page:narrow, pause/t55f100/page:time, nmax/t55f100:-1, nmax/t55f100:+1, nmax/t55f100:narrow, first/t55f100/queued:-1, first/t55f100/queued:+1, first/t55f100/queued:narrow, first/t55f100/queued:time, first/t55f100/kind/pwrite:-1, first/t55f100/kind/pwrite:+1, first/t55f100/kind/pwrite:narrow, first/t55f100/kind/pwrite:time, first/t55f100/kind/page:-1, first/t55f100/kind/page:+1, first/t55f100/kind/page:narrow, first/t55f100/kind/page:time, first/t55f100/pos/2:-1, first/t55f100/pos/2:+1, first/t55f100/pos/2:narrow, first/t55f100/pos/2:time, first/t55f100/pos/3:-1, first/t55f100/pos/3:+1, first/t55f100/pos/3:narrow, first/t55f100/pos/3:time, stale/pause:larger |
| T25-f100-aor | fix 1 | `T25-f100-aor t55f100 aor:1:00100000 pread:1:00000040:7:q page:0:q page:1 --per 400` | 1,717,200 | 4,288 | pause/t55f100/aor:-1, pause/t55f100/aor:narrow, pause/t55f100/aor:time, pause/t55f100/pread:-1, pause/t55f100/pread:narrow, pause/t55f100/pread:time, first/t55f100/spaced:-1, first/t55f100/spaced:+1, first/t55f100/spaced:narrow, first/t55f100/spaced:time, first/t55f100/kind/aor:-1, first/t55f100/kind/aor:+1, first/t55f100/kind/aor:narrow, first/t55f100/kind/aor:time, first/t55f100/kind/pread:-1, first/t55f100/kind/pread:+1, first/t55f100/kind/pread:narrow, first/t55f100/kind/pread:time, first/t55f100/pos/4:-1, first/t55f100/pos/4:+1, first/t55f100/pos/4:narrow, first/t55f100/pos/4:time and 1 bit points |
| T26-f100-rst | fix 1 | `T26-f100-rst t55f100 reset read:0:3:q write:1:1:00002000:4:q page:0:q --per 400` | 1,636,000 | 4,085 | pause/t55f100/write:-1, pause/t55f100/write:narrow, pause/t55f100/write:time, pause/t55f100/read:-1, pause/t55f100/read:narrow, pause/t55f100/read:time, pause/t55f100/reset:-1, pause/t55f100/reset:narrow, pause/t55f100/reset:time, first/t55f100/kind/read:-1, first/t55f100/kind/read:+1, first/t55f100/kind/read:narrow, first/t55f100/kind/read:time, first/t55f100/kind/reset:-1, first/t55f100/kind/reset:+1, first/t55f100/kind/reset:narrow, first/t55f100/kind/reset:time, dbit/t55f100/d0/first:-1, dbit/t55f100/d0/first:+1, dbit/t55f100/d0/first:narrow, dbit/t55f100/d0/first:time |
| T27-f149-chain | fix 1 | `T27-f149-chain t55f149 aor:0:00000200 pread:0:64043804:1:q read:1:4:q write:0:0:08000000:2:q page:1:q --per 268` | 1,852,808 | 6,906 | pause/t55f149/write:-1, pause/t55f149/write:narrow, pause/t55f149/aor:-1, pause/t55f149/aor:narrow, pause/t55f149/pread:-1, pause/t55f149/pread:narrow, pause/t55f149/read:-1, pause/t55f149/read:narrow, first/t55f149/queued:-1, first/t55f149/queued:+1, first/t55f149/queued:narrow, first/t55f149/queued:time, first/t55f149/kind/write:-1, first/t55f149/kind/write:+1, first/t55f149/kind/write:narrow, first/t55f149/kind/write:time, first/t55f149/kind/aor:-1, first/t55f149/kind/aor:+1, first/t55f149/kind/aor:narrow, first/t55f149/kind/aor:time, first/t55f149/kind/read:-1, first/t55f149/kind/read:+1, first/t55f149/kind/read:narrow, first/t55f149/kind/read:time, first/t55f149/kind/pread:-1, first/t55f149/kind/pread:+1, first/t55f149/kind/pread:narrow, first/t55f149/kind/pread:time, first/t55f149/kind/page:-1, first/t55f149/kind/page:+1, first/t55f149/kind/page:narrow, first/t55f149/kind/page:time, first/t55f149/pos/2:-1, first/t55f149/pos/2:+1, first/t55f149/pos/2:narrow, first/t55f149/pos/2:time, first/t55f149/pos/3:-1, first/t55f149/pos/3:+1, first/t55f149/pos/3:narrow, first/t55f149/pos/3:time, first/t55f149/pos/4:-1, first/t55f149/pos/4:+1, first/t55f149/pos/4:narrow, first/t55f149/pos/4:time, first/t55f149/pos/5:-1, first/t55f149/pos/5:+1, first/t55f149/pos/5:narrow, first/t55f149/pos/5:time and 4 bit points |
| T28-f149-pwr | fix 1 | `T28-f149-pwr t55f149 reset pwrite:1:00040000:0:01C01530:1:q page:0:q page:1:q read:0:7 --per 268` | 1,659,044 | 6,183 | pause/t55f149/pwrite:-1, pause/t55f149/pwrite:narrow, pause/t55f149/page:-1, pause/t55f149/page:narrow, pause/t55f149/reset:-1, pause/t55f149/reset:narrow, first/t55f149/spaced:-1, first/t55f149/spaced:+1, first/t55f149/spaced:narrow, first/t55f149/spaced:time, first/t55f149/kind/reset:-1, first/t55f149/kind/reset:+1, first/t55f149/kind/reset:narrow, first/t55f149/kind/reset:time, dbit/t55f149/d0/first:-1, dbit/t55f149/d0/first:+1, dbit/t55f149/d0/first:narrow, dbit/t55f149/d0/first:time and 4 bit points |
| T29-min-rd | repair 2 | `T29-min-rd t55min read:0:5 --tim 8,8,16,48` | 278,160 | 863 | first/t55min/kind/read:-1, first/t55min/kind/read:+1, first/t55min/kind/read:narrow |
| T30-min-chain | repair 2 | `T30-min-chain t55min aor:1:0F0F0F0F write:0:0:DEADBEEF:5:q read:0:3:q page:0:q page:1:q --tim 8,8,16,48` | 1,794,000 | 5,600 | pause/t55min/write:-1, pause/t55min/write:narrow, pause/t55min/aor:-1, pause/t55min/aor:narrow, pause/t55min/read:-1, pause/t55min/read:narrow, pause/t55min/page:-1, pause/t55min/page:narrow, first/t55min/kind/aor:-1, first/t55min/kind/aor:+1, first/t55min/kind/aor:narrow, first/t55min/pos/5:-1, first/t55min/pos/5:+1, first/t55min/pos/5:narrow |
| T31-max-chain | repair 2 | `T31-max-chain t55max aor:0:00000400 pread:1:00020000:3:q page:0:q reset:q page:1:q --tim 50,20,32,64` | 1,989,520 | 6,211 | pause/t55max/aor:-1, pause/t55max/aor:narrow, pause/t55max/pread:-1, pause/t55max/pread:narrow, pause/t55max/page:-1, pause/t55max/page:narrow, pause/t55max/reset:-1, pause/t55max/reset:narrow, first/t55max/kind/aor:-1, first/t55max/kind/aor:+1, first/t55max/kind/aor:narrow, first/t55max/kind/pread:-1, first/t55max/kind/pread:+1, first/t55max/kind/pread:narrow, first/t55max/pos/4:-1, first/t55max/pos/4:+1, first/t55max/pos/4:narrow, first/t55max/pos/5:-1, first/t55max/pos/5:+1, first/t55max/pos/5:narrow |
| T32-f100-chain | repair 2 | `T32-f100-chain t55f100 page:0 page:1:q page:0:q page:1:q page:0:q --per 400` | 767,600 | 1,914 | first/t55f100/pos/5:-1, first/t55f100/pos/5:+1, first/t55f100/pos/5:narrow, first/t55f100/pos/5:time |

## em4305: the points

| Rule | Point (place:behaviour) | The chip that is wrong there only | Result | Red | Rows that reach it | At the first FINAL | At fix 1 |
|---|---|---|---|---|---|---|---|
| E6 | pause/em125/login:-1 | plan em125: the chip's own pause behind login: 329 periods where 330 (one less) | E09-login-wr | tim | 1 | E09-login-wr | E09-login-wr |
| E6 | pause/em125/login:+1 | plan em125: the chip's own pause behind login: 331 periods where 330 (one more) | equivalent (searched 6 rows) | - | 1 | - | - |
| E6 | pause/em125/login:narrow | plan em125: the chip's own pause behind login: 74 periods where 330 (the top bit of the count lost: a counter or field one bit narrower) | E09-login-wr | tim | 1 | E09-login-wr | E09-login-wr |
| E6 | pause/em125/disable:-1 | plan em125: the chip's own pause behind disable: 329 periods where 330 (one less) | E20-rd0-dis | tim | 1 | no row | E20-rd0-dis |
| E6 | pause/em125/disable:+1 | plan em125: the chip's own pause behind disable: 331 periods where 330 (one more) | equivalent (searched 6 rows) | - | 1 | - | - |
| E6 | pause/em125/disable:narrow | plan em125: the chip's own pause behind disable: 74 periods where 330 (the top bit of the count lost: a counter or field one bit narrower) | E20-rd0-dis | tim | 1 | no row | E20-rd0-dis |
| E6 | pause/em125/write:-1 | plan em125: the chip's own pause behind write: 1608 periods where 1609 (one less) | E08-wr-rd | tim | 1 | E08-wr-rd | E08-wr-rd |
| E6 | pause/em125/write:+1 | plan em125: the chip's own pause behind write: 1610 periods where 1609 (one more) | equivalent (searched 6 rows) | - | 1 | - | - |
| E6 | pause/em125/write:narrow | plan em125: the chip's own pause behind write: 585 periods where 1609 (the top bit of the count lost: a counter or field one bit narrower) | E08-wr-rd | tim | 1 | E08-wr-rd | E08-wr-rd |
| E6 | pause/em125/read0:-1 | plan em125: the chip's own pause behind read0: 1769 periods where 1770 (one less) | E20-rd0-dis | tim | 1 | no row | E20-rd0-dis |
| E6 | pause/em125/read0:+1 | plan em125: the chip's own pause behind read0: 1771 periods where 1770 (one more) | equivalent (searched 6 rows) | - | 1 | - | - |
| E6 | pause/em125/read0:narrow | plan em125: the chip's own pause behind read0: 746 periods where 1770 (the top bit of the count lost: a counter or field one bit narrower) | E20-rd0-dis | tim | 1 | no row | E20-rd0-dis |
| E6 | pause/em125/read1:-1 | plan em125: the chip's own pause behind read1: 1769 periods where 1770 (one less) | E11-rd-q | tim | 1 | E11-rd-q | E11-rd-q |
| E6 | pause/em125/read1:+1 | plan em125: the chip's own pause behind read1: 1771 periods where 1770 (one more) | equivalent (searched 6 rows) | - | 1 | - | - |
| E6 | pause/em125/read1:narrow | plan em125: the chip's own pause behind read1: 746 periods where 1770 (the top bit of the count lost: a counter or field one bit narrower) | E11-rd-q | tim | 1 | E11-rd-q | E11-rd-q |
| E6 | pause/em125/protect:-1 | plan em125: the chip's own pause behind protect: 1960 periods where 1961 (one less) | E12-prot-q | tim | 1 | E12-prot-q | E12-prot-q |
| E6 | pause/em125/protect:+1 | plan em125: the chip's own pause behind protect: 1962 periods where 1961 (one more) | equivalent (searched 6 rows) | - | 1 | - | - |
| E6 | pause/em125/protect:narrow | plan em125: the chip's own pause behind protect: 937 periods where 1961 (the top bit of the count lost: a counter or field one bit narrower) | E12-prot-q | tim | 1 | E12-prot-q | E12-prot-q |
| 1.6 | nmax/em125:-1 | plan em125: the bit count of the longest command: 56 bits where 57 (one less) | E02-write | seq | 5 | E02-write | E02-write |
| 1.6 | nmax/em125:+1 | plan em125: the bit count of the longest command: 58 bits where 57 (one more) | E02-write | seq,set,tim | 5 | E02-write | E02-write |
| 1.6 | nmax/em125:narrow | plan em125: the bit count of the longest command: 25 bits where 57 (the top bit of the count lost: a counter or field one bit narrower) | E02-write | seq | 5 | E02-write | E02-write |
| E1 | pu/em125:-1 | plan em125: the field on before the first command: 412 periods where 413 (one less) | NOT SHOWABLE on this bench (the power-up constant, above); the model chip: red on E01-read | tim | 15 | E01-read | E01-read |
| E1 | pu/em125:+1 | plan em125: the field on before the first command: 414 periods where 413 (one more) | NOT SHOWABLE on this bench (the power-up constant, above); the model chip: equivalent | - | 15 | - | - |
| E1 | pu/em125:narrow | plan em125: the field on before the first command: 157 periods where 413 (the top bit of the count lost: a counter or field one bit narrower) | NOT SHOWABLE on this bench (the power-up constant, above); the model chip: red on E01-read | tim | 15 | E01-read | E01-read |
| C1 | c1/em125:high-27 | plan em125: one half period of the carrier: one high time -27 ns | E01-read | car | 15 | E01-read | E01-read |
| C1 | c1/em125:high+27 | plan em125: one half period of the carrier: one high time +27 ns | E01-read | car | 15 | E01-read | E01-read |
| C1 | c1/em125:low-27 | plan em125: one half period of the carrier: one low time -27 ns | E01-read | car | 15 | E01-read | E01-read |
| C1 | c1/em125:low+27 | plan em125: one half period of the carrier: one low time +27 ns | E01-read | car | 15 | E01-read | E01-read |
| C3 | c3/em125:late | plan em125: the field at the start of a run: it comes on only behind the first push | E01-read | car,tim | 15 | E01-read | E01-read |
| C3 | c3/em125:high0 | plan em125: the field at the start of a run: COIL is high at edge 0 | E01-read | car | 15 | E01-read | E01-read |
| E2 | first/em125/first:-1 | plan em125: the first field stop of a command behind power-up: 54 periods where 55 (one less) | E01-read | set,tim | 15 | E01-read | E01-read |
| E2 | first/em125/first:+1 | plan em125: the first field stop of a command behind power-up: 56 periods where 55 (one more) | E01-read | set | 15 | E01-read | E01-read |
| E2 | first/em125/first:narrow | plan em125: the first field stop of a command behind power-up: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E01-read | set,tim | 15 | E01-read | E01-read |
| E2 | first/em125/queued:-1 | plan em125: the first field stop of a command behind a queued pause: 54 periods where 55 (one less) | E08-wr-rd | set,tim | 5 | E08-wr-rd | E08-wr-rd |
| E2 | first/em125/queued:+1 | plan em125: the first field stop of a command behind a queued pause: 56 periods where 55 (one more) | E08-wr-rd | set | 5 | E08-wr-rd | E08-wr-rd |
| E2 | first/em125/queued:narrow | plan em125: the first field stop of a command behind a queued pause: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E08-wr-rd | set,tim | 5 | E08-wr-rd | E08-wr-rd |
| E2 | first/em125/spaced:-1 | plan em125: the first field stop of a command behind a spaced pause: 54 periods where 55 (one less) | E10-rd-rd | set,tim | 1 | E10-rd-rd | E10-rd-rd |
| E2 | first/em125/spaced:+1 | plan em125: the first field stop of a command behind a spaced pause: 56 periods where 55 (one more) | E10-rd-rd | set | 1 | E10-rd-rd | E10-rd-rd |
| E2 | first/em125/spaced:narrow | plan em125: the first field stop of a command behind a spaced pause: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E10-rd-rd | set,tim | 1 | E10-rd-rd | E10-rd-rd |
| E2 | first/em125/kind/login:-1 | plan em125: the first field stop of a command login (a path of its own for that command, with its own constant): 54 periods where 55 (one less) | E03-login | set,tim | 3 | E03-login | E03-login |
| E2 | first/em125/kind/login:+1 | plan em125: the first field stop of a command login (a path of its own for that command, with its own constant): 56 periods where 55 (one more) | E03-login | set | 3 | E03-login | E03-login |
| E2 | first/em125/kind/login:narrow | plan em125: the first field stop of a command login (a path of its own for that command, with its own constant): 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E03-login | set,tim | 3 | E03-login | E03-login |
| E2 | first/em125/kind/write:-1 | plan em125: the first field stop of a command write (a path of its own for that command, with its own constant): 54 periods where 55 (one less) | E02-write | set,tim | 5 | E02-write | E02-write |
| E2 | first/em125/kind/write:+1 | plan em125: the first field stop of a command write (a path of its own for that command, with its own constant): 56 periods where 55 (one more) | E02-write | set | 5 | E02-write | E02-write |
| E2 | first/em125/kind/write:narrow | plan em125: the first field stop of a command write (a path of its own for that command, with its own constant): 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E02-write | set,tim | 5 | E02-write | E02-write |
| E2 | first/em125/kind/read:-1 | plan em125: the first field stop of a command read (a path of its own for that command, with its own constant): 54 periods where 55 (one less) | E01-read | set,tim | 7 | E01-read | E01-read |
| E2 | first/em125/kind/read:+1 | plan em125: the first field stop of a command read (a path of its own for that command, with its own constant): 56 periods where 55 (one more) | E01-read | set | 7 | E01-read | E01-read |
| E2 | first/em125/kind/read:narrow | plan em125: the first field stop of a command read (a path of its own for that command, with its own constant): 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E01-read | set,tim | 7 | E01-read | E01-read |
| E2 | first/em125/kind/protect:-1 | plan em125: the first field stop of a command protect (a path of its own for that command, with its own constant): 54 periods where 55 (one less) | E04-protect | set,tim | 2 | E04-protect | E04-protect |
| E2 | first/em125/kind/protect:+1 | plan em125: the first field stop of a command protect (a path of its own for that command, with its own constant): 56 periods where 55 (one more) | E04-protect | set | 2 | E04-protect | E04-protect |
| E2 | first/em125/kind/protect:narrow | plan em125: the first field stop of a command protect (a path of its own for that command, with its own constant): 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E04-protect | set,tim | 2 | E04-protect | E04-protect |
| E2 | first/em125/kind/disable:-1 | plan em125: the first field stop of a command disable (a path of its own for that command, with its own constant): 54 periods where 55 (one less) | E05-disable | set,tim | 2 | E05-disable | E05-disable |
| E2 | first/em125/kind/disable:+1 | plan em125: the first field stop of a command disable (a path of its own for that command, with its own constant): 56 periods where 55 (one more) | E05-disable | set | 2 | E05-disable | E05-disable |
| E2 | first/em125/kind/disable:narrow | plan em125: the first field stop of a command disable (a path of its own for that command, with its own constant): 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E05-disable | set,tim | 2 | E05-disable | E05-disable |
| E2 | first/em125/pos/2:-1 | plan em125: the first field stop of the second command of a run: 54 periods where 55 (one less) | E08-wr-rd | set,tim | 6 | E08-wr-rd | E08-wr-rd |
| E2 | first/em125/pos/2:+1 | plan em125: the first field stop of the second command of a run: 56 periods where 55 (one more) | E08-wr-rd | set | 6 | E08-wr-rd | E08-wr-rd |
| E2 | first/em125/pos/2:narrow | plan em125: the first field stop of the second command of a run: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E08-wr-rd | set,tim | 6 | E08-wr-rd | E08-wr-rd |
| E2 | first/em125/pos/3:-1 | plan em125: the first field stop of the third command of a run: 54 periods where 55 (one less) | E20-rd0-dis | set,tim | 1 | no row | E20-rd0-dis |
| E2 | first/em125/pos/3:+1 | plan em125: the first field stop of the third command of a run: 56 periods where 55 (one more) | E20-rd0-dis | set | 1 | no row | E20-rd0-dis |
| E2 | first/em125/pos/3:narrow | plan em125: the first field stop of the third command of a run: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E20-rd0-dis | set,tim | 1 | no row | E20-rd0-dis |
| E2 | first/em125/pos/4:-1 | plan em125: the first field stop of the fourth command of a run: 54 periods where 55 (one less) | UNCOVERED, reduced R6 | set,tim | 0 | no row | no row |
| E2 | first/em125/pos/4:+1 | plan em125: the first field stop of the fourth command of a run: 56 periods where 55 (one more) | UNCOVERED, reduced R6 | set | 0 | no row | no row |
| E2 | first/em125/pos/4:narrow | plan em125: the first field stop of the fourth command of a run: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | UNCOVERED, reduced R6 | set,tim | 0 | no row | no row |
| E2 | first/em125/pos/5:-1 | plan em125: the first field stop of the fifth command of a run: 54 periods where 55 (one less) | UNCOVERED, reduced R6 | set,tim | 0 | no row | no row |
| E2 | first/em125/pos/5:+1 | plan em125: the first field stop of the fifth command of a run: 56 periods where 55 (one more) | UNCOVERED, reduced R6 | set | 0 | no row | no row |
| E2 | first/em125/pos/5:narrow | plan em125: the first field stop of the fifth command of a run: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | UNCOVERED, reduced R6 | set,tim | 0 | no row | no row |
| E3 | zon/em125/z:-1 | plan em125: a 0 behind a 0 or the first field stop: its field-on part: 17 periods where 18 (one less) | E01-read | set | 15 | E01-read | E01-read |
| E3 | zon/em125/z:+1 | plan em125: a 0 behind a 0 or the first field stop: its field-on part: 19 periods where 18 (one more) | E01-read | set | 15 | E01-read | E01-read |
| E3 | zon/em125/z:narrow | plan em125: a 0 behind a 0 or the first field stop: its field-on part: 2 periods where 18 (the top bit of the count lost: a counter or field one bit narrower) | E01-read | set,tim | 15 | E01-read | E01-read |
| E4 | zst/em125/z:-1 | plan em125: a 0 behind a 0 or the first field stop: its stop: 13 periods where 14 (one less) | E01-read | set,tim | 15 | E01-read | E01-read |
| E4 | zst/em125/z:+1 | plan em125: a 0 behind a 0 or the first field stop: its stop: 15 periods where 14 (one more) | E01-read | set | 15 | E01-read | E01-read |
| E4 | zst/em125/z:narrow | plan em125: a 0 behind a 0 or the first field stop: its stop: 6 periods where 14 (the top bit of the count lost: a counter or field one bit narrower) | E01-read | set,tim | 15 | E01-read | E01-read |
| E3 | zon/em125/o:-1 | plan em125: a 0 behind a 1: its field-on part: 17 periods where 18 (one less) | E01-read | set | 15 | E01-read | E01-read |
| E3 | zon/em125/o:+1 | plan em125: a 0 behind a 1: its field-on part: 19 periods where 18 (one more) | E01-read | set | 15 | E01-read | E01-read |
| E3 | zon/em125/o:narrow | plan em125: a 0 behind a 1: its field-on part: 2 periods where 18 (the top bit of the count lost: a counter or field one bit narrower) | E01-read | seq,set,tim | 15 | E01-read | E01-read |
| E4 | zst/em125/o:-1 | plan em125: a 0 behind a 1: its stop: 13 periods where 14 (one less) | E01-read | set,tim | 15 | E01-read | E01-read |
| E4 | zst/em125/o:+1 | plan em125: a 0 behind a 1: its stop: 15 periods where 14 (one more) | E01-read | set | 15 | E01-read | E01-read |
| E4 | zst/em125/o:narrow | plan em125: a 0 behind a 1: its stop: 6 periods where 14 (the top bit of the count lost: a counter or field one bit narrower) | E01-read | set,tim | 15 | E01-read | E01-read |
| E5 | one/em125:-1 | plan em125: a 1 (the field on for it): 31 periods where 32 (one less) | E01-read | set | 15 | E01-read | E01-read |
| E5 | one/em125:+1 | plan em125: a 1 (the field on for it): 33 periods where 32 (one more) | E01-read | set | 15 | E01-read | E01-read |
| E5 | one/em125:narrow | plan em125: a 1 (the field on for it): 0 periods where 32 (the top bit of the count lost: a counter or field one bit narrower) | E01-read | seq | 15 | E01-read | E01-read |
| E6 | pause/em125s23/login:-1 | plan em125s23: the chip's own pause behind login: 329 periods where 330 (one less) | E14-s23-q | tim | 1 | E14-s23-q | E14-s23-q |
| E6 | pause/em125s23/login:+1 | plan em125s23: the chip's own pause behind login: 331 periods where 330 (one more) | equivalent (searched 6 rows) | - | 1 | - | - |
| E6 | pause/em125s23/login:narrow | plan em125s23: the chip's own pause behind login: 74 periods where 330 (the top bit of the count lost: a counter or field one bit narrower) | E14-s23-q | tim | 1 | E14-s23-q | E14-s23-q |
| E6 | pause/em125s23/disable:-1 | plan em125s23: the chip's own pause behind disable: 329 periods where 330 (one less) | E34-s23-sp-q | tim | 1 | no row | no row |
| E6 | pause/em125s23/disable:+1 | plan em125s23: the chip's own pause behind disable: 331 periods where 330 (one more) | equivalent (searched 6 rows) | - | 1 | - | - |
| E6 | pause/em125s23/disable:narrow | plan em125s23: the chip's own pause behind disable: 74 periods where 330 (the top bit of the count lost: a counter or field one bit narrower) | E34-s23-sp-q | tim | 1 | no row | no row |
| E6 | pause/em125s23/write:-1 | plan em125s23: the chip's own pause behind write: 1608 periods where 1609 (one less) | UNCOVERED, reduced R1 | tim | 0 | no row | no row |
| E6 | pause/em125s23/write:+1 | plan em125s23: the chip's own pause behind write: 1610 periods where 1609 (one more) | equivalent (searched 6 rows) | - | 0 | - | - |
| E6 | pause/em125s23/write:narrow | plan em125s23: the chip's own pause behind write: 585 periods where 1609 (the top bit of the count lost: a counter or field one bit narrower) | UNCOVERED, reduced R1 | tim | 0 | no row | no row |
| E6 | pause/em125s23/read0:-1 | plan em125s23: the chip's own pause behind read0: 1769 periods where 1770 (one less) | UNCOVERED, reduced R1 | tim | 0 | no row | no row |
| E6 | pause/em125s23/read0:+1 | plan em125s23: the chip's own pause behind read0: 1771 periods where 1770 (one more) | equivalent (searched 6 rows) | - | 0 | - | - |
| E6 | pause/em125s23/read0:narrow | plan em125s23: the chip's own pause behind read0: 746 periods where 1770 (the top bit of the count lost: a counter or field one bit narrower) | UNCOVERED, reduced R1 | tim | 0 | no row | no row |
| E6 | pause/em125s23/read1:-1 | plan em125s23: the chip's own pause behind read1: 1769 periods where 1770 (one less) | UNCOVERED, reduced R1 | tim | 0 | no row | no row |
| E6 | pause/em125s23/read1:+1 | plan em125s23: the chip's own pause behind read1: 1771 periods where 1770 (one more) | equivalent (searched 6 rows) | - | 0 | - | - |
| E6 | pause/em125s23/read1:narrow | plan em125s23: the chip's own pause behind read1: 746 periods where 1770 (the top bit of the count lost: a counter or field one bit narrower) | UNCOVERED, reduced R1 | tim | 0 | no row | no row |
| E6 | pause/em125s23/protect:-1 | plan em125s23: the chip's own pause behind protect: 1960 periods where 1961 (one less) | E21-s23-prot | tim | 1 | no row | E21-s23-prot |
| E6 | pause/em125s23/protect:+1 | plan em125s23: the chip's own pause behind protect: 1962 periods where 1961 (one more) | equivalent (searched 6 rows) | - | 1 | - | - |
| E6 | pause/em125s23/protect:narrow | plan em125s23: the chip's own pause behind protect: 937 periods where 1961 (the top bit of the count lost: a counter or field one bit narrower) | E21-s23-prot | tim | 1 | no row | E21-s23-prot |
| E6 | pmax/em125s23:-1 | plan em125s23: the largest pause the plan can be asked, behind any command that has it: 1960 periods where 1961 (one less) | E21-s23-prot | tim | 1 | no row | E21-s23-prot |
| E6 | pmax/em125s23:+1 | plan em125s23: the largest pause the plan can be asked, behind any command that has it: 1962 periods where 1961 (one more) | equivalent (searched 6 rows) | - | 1 | - | - |
| E6 | pmax/em125s23:narrow | plan em125s23: the largest pause the plan can be asked, behind any command that has it: 937 periods where 1961 (the top bit of the count lost: a counter or field one bit narrower) | E21-s23-prot | tim | 1 | no row | E21-s23-prot |
| 1.6 | nmax/em125s23:-1 | plan em125s23: the bit count of the longest command: 56 bits where 57 (one less) | E13-s23 | seq | 1 | E13-s23 | E13-s23 |
| 1.6 | nmax/em125s23:+1 | plan em125s23: the bit count of the longest command: 58 bits where 57 (one more) | E13-s23 | seq,set,tim | 1 | E13-s23 | E13-s23 |
| 1.6 | nmax/em125s23:narrow | plan em125s23: the bit count of the longest command: 25 bits where 57 (the top bit of the count lost: a counter or field one bit narrower) | E13-s23 | seq | 1 | E13-s23 | E13-s23 |
| E1 | pu/em125s23:-1 | plan em125s23: the field on before the first command: 412 periods where 413 (one less) | NOT SHOWABLE on this bench (the power-up constant, above); the model chip: red on E13-s23 | tim | 5 | E13-s23 | E13-s23 |
| E1 | pu/em125s23:+1 | plan em125s23: the field on before the first command: 414 periods where 413 (one more) | NOT SHOWABLE on this bench (the power-up constant, above); the model chip: equivalent | - | 5 | - | - |
| E1 | pu/em125s23:narrow | plan em125s23: the field on before the first command: 157 periods where 413 (the top bit of the count lost: a counter or field one bit narrower) | NOT SHOWABLE on this bench (the power-up constant, above); the model chip: red on E13-s23 | tim | 5 | E13-s23 | E13-s23 |
| C1 | c1/em125s23:high-27 | plan em125s23: one half period of the carrier: one high time -27 ns | E13-s23 | car | 5 | E13-s23 | E13-s23 |
| C1 | c1/em125s23:high+27 | plan em125s23: one half period of the carrier: one high time +27 ns | E13-s23 | car | 5 | E13-s23 | E13-s23 |
| C1 | c1/em125s23:low-27 | plan em125s23: one half period of the carrier: one low time -27 ns | E13-s23 | car | 5 | E13-s23 | E13-s23 |
| C1 | c1/em125s23:low+27 | plan em125s23: one half period of the carrier: one low time +27 ns | E13-s23 | car | 5 | E13-s23 | E13-s23 |
| C3 | c3/em125s23:late | plan em125s23: the field at the start of a run: it comes on only behind the first push | E13-s23 | car,tim | 5 | E13-s23 | E13-s23 |
| C3 | c3/em125s23:high0 | plan em125s23: the field at the start of a run: COIL is high at edge 0 | E13-s23 | car | 5 | E13-s23 | E13-s23 |
| E2 | first/em125s23/first:-1 | plan em125s23: the first field stop of a command behind power-up: 54 periods where 55 (one less) | E13-s23 | set,tim | 5 | E13-s23 | E13-s23 |
| E2 | first/em125s23/first:+1 | plan em125s23: the first field stop of a command behind power-up: 56 periods where 55 (one more) | E13-s23 | set | 5 | E13-s23 | E13-s23 |
| E2 | first/em125s23/first:narrow | plan em125s23: the first field stop of a command behind power-up: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E13-s23 | set,tim | 5 | E13-s23 | E13-s23 |
| E2 | first/em125s23/queued:-1 | plan em125s23: the first field stop of a command behind a queued pause: 54 periods where 55 (one less) | E14-s23-q | set,tim | 3 | E14-s23-q | E14-s23-q |
| E2 | first/em125s23/queued:+1 | plan em125s23: the first field stop of a command behind a queued pause: 56 periods where 55 (one more) | E14-s23-q | set | 3 | E14-s23-q | E14-s23-q |
| E2 | first/em125s23/queued:narrow | plan em125s23: the first field stop of a command behind a queued pause: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E14-s23-q | set,tim | 3 | E14-s23-q | E14-s23-q |
| E2 | first/em125s23/spaced:-1 | plan em125s23: the first field stop of a command behind a spaced pause: 54 periods where 55 (one less) | E34-s23-sp-q | set,tim | 1 | no row | no row |
| E2 | first/em125s23/spaced:+1 | plan em125s23: the first field stop of a command behind a spaced pause: 56 periods where 55 (one more) | E34-s23-sp-q | set | 1 | no row | no row |
| E2 | first/em125s23/spaced:narrow | plan em125s23: the first field stop of a command behind a spaced pause: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E34-s23-sp-q | set,tim | 1 | no row | no row |
| E2 | first/em125s23/kind/login:-1 | plan em125s23: the first field stop of a command login (a path of its own for that command, with its own constant): 54 periods where 55 (one less) | E14-s23-q | set,tim | 1 | E14-s23-q | E14-s23-q |
| E2 | first/em125s23/kind/login:+1 | plan em125s23: the first field stop of a command login (a path of its own for that command, with its own constant): 56 periods where 55 (one more) | E14-s23-q | set | 1 | E14-s23-q | E14-s23-q |
| E2 | first/em125s23/kind/login:narrow | plan em125s23: the first field stop of a command login (a path of its own for that command, with its own constant): 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E14-s23-q | set,tim | 1 | E14-s23-q | E14-s23-q |
| E2 | first/em125s23/kind/write:-1 | plan em125s23: the first field stop of a command write (a path of its own for that command, with its own constant): 54 periods where 55 (one less) | E13-s23 | set,tim | 1 | E13-s23 | E13-s23 |
| E2 | first/em125s23/kind/write:+1 | plan em125s23: the first field stop of a command write (a path of its own for that command, with its own constant): 56 periods where 55 (one more) | E13-s23 | set | 1 | E13-s23 | E13-s23 |
| E2 | first/em125s23/kind/write:narrow | plan em125s23: the first field stop of a command write (a path of its own for that command, with its own constant): 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E13-s23 | set,tim | 1 | E13-s23 | E13-s23 |
| E2 | first/em125s23/kind/read:-1 | plan em125s23: the first field stop of a command read (a path of its own for that command, with its own constant): 54 periods where 55 (one less) | E14-s23-q | set,tim | 3 | E14-s23-q | E14-s23-q |
| E2 | first/em125s23/kind/read:+1 | plan em125s23: the first field stop of a command read (a path of its own for that command, with its own constant): 56 periods where 55 (one more) | E14-s23-q | set | 3 | E14-s23-q | E14-s23-q |
| E2 | first/em125s23/kind/read:narrow | plan em125s23: the first field stop of a command read (a path of its own for that command, with its own constant): 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E14-s23-q | set,tim | 3 | E14-s23-q | E14-s23-q |
| E2 | first/em125s23/kind/protect:-1 | plan em125s23: the first field stop of a command protect (a path of its own for that command, with its own constant): 54 periods where 55 (one less) | E21-s23-prot | set,tim | 1 | no row | E21-s23-prot |
| E2 | first/em125s23/kind/protect:+1 | plan em125s23: the first field stop of a command protect (a path of its own for that command, with its own constant): 56 periods where 55 (one more) | E21-s23-prot | set | 1 | no row | E21-s23-prot |
| E2 | first/em125s23/kind/protect:narrow | plan em125s23: the first field stop of a command protect (a path of its own for that command, with its own constant): 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E21-s23-prot | set,tim | 1 | no row | E21-s23-prot |
| E2 | first/em125s23/kind/disable:-1 | plan em125s23: the first field stop of a command disable (a path of its own for that command, with its own constant): 54 periods where 55 (one less) | E33-s23-dis | set,tim | 2 | no row | no row |
| E2 | first/em125s23/kind/disable:+1 | plan em125s23: the first field stop of a command disable (a path of its own for that command, with its own constant): 56 periods where 55 (one more) | E33-s23-dis | set | 2 | no row | no row |
| E2 | first/em125s23/kind/disable:narrow | plan em125s23: the first field stop of a command disable (a path of its own for that command, with its own constant): 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E33-s23-dis | set,tim | 2 | no row | no row |
| E2 | first/em125s23/pos/2:-1 | plan em125s23: the first field stop of the second command of a run: 54 periods where 55 (one less) | E14-s23-q | set,tim | 3 | E14-s23-q | E14-s23-q |
| E2 | first/em125s23/pos/2:+1 | plan em125s23: the first field stop of the second command of a run: 56 periods where 55 (one more) | E14-s23-q | set | 3 | E14-s23-q | E14-s23-q |
| E2 | first/em125s23/pos/2:narrow | plan em125s23: the first field stop of the second command of a run: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E14-s23-q | set,tim | 3 | E14-s23-q | E14-s23-q |
| E2 | first/em125s23/pos/3:-1 | plan em125s23: the first field stop of the third command of a run: 54 periods where 55 (one less) | E34-s23-sp-q | set,tim | 1 | no row | no row |
| E2 | first/em125s23/pos/3:+1 | plan em125s23: the first field stop of the third command of a run: 56 periods where 55 (one more) | E34-s23-sp-q | set | 1 | no row | no row |
| E2 | first/em125s23/pos/3:narrow | plan em125s23: the first field stop of the third command of a run: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E34-s23-sp-q | set,tim | 1 | no row | no row |
| E2 | first/em125s23/pos/4:-1 | plan em125s23: the first field stop of the fourth command of a run: 54 periods where 55 (one less) | UNCOVERED, reduced R6 | set,tim | 0 | no row | no row |
| E2 | first/em125s23/pos/4:+1 | plan em125s23: the first field stop of the fourth command of a run: 56 periods where 55 (one more) | UNCOVERED, reduced R6 | set | 0 | no row | no row |
| E2 | first/em125s23/pos/4:narrow | plan em125s23: the first field stop of the fourth command of a run: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | UNCOVERED, reduced R6 | set,tim | 0 | no row | no row |
| E2 | first/em125s23/pos/5:-1 | plan em125s23: the first field stop of the fifth command of a run: 54 periods where 55 (one less) | UNCOVERED, reduced R6 | set,tim | 0 | no row | no row |
| E2 | first/em125s23/pos/5:+1 | plan em125s23: the first field stop of the fifth command of a run: 56 periods where 55 (one more) | UNCOVERED, reduced R6 | set | 0 | no row | no row |
| E2 | first/em125s23/pos/5:narrow | plan em125s23: the first field stop of the fifth command of a run: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | UNCOVERED, reduced R6 | set,tim | 0 | no row | no row |
| E3 | zon/em125s23/z:-1 | plan em125s23: a 0 behind a 0 or the first field stop: its field-on part: 17 periods where 18 (one less) | E13-s23 | set | 5 | E13-s23 | E13-s23 |
| E3 | zon/em125s23/z:+1 | plan em125s23: a 0 behind a 0 or the first field stop: its field-on part: 19 periods where 18 (one more) | E13-s23 | set | 5 | E13-s23 | E13-s23 |
| E3 | zon/em125s23/z:narrow | plan em125s23: a 0 behind a 0 or the first field stop: its field-on part: 2 periods where 18 (the top bit of the count lost: a counter or field one bit narrower) | E13-s23 | set,tim | 5 | E13-s23 | E13-s23 |
| E4 | zst/em125s23/z:-1 | plan em125s23: a 0 behind a 0 or the first field stop: its stop: 22 periods where 23 (one less) | E13-s23 | set | 5 | E13-s23 | E13-s23 |
| E4 | zst/em125s23/z:+1 | plan em125s23: a 0 behind a 0 or the first field stop: its stop: 24 periods where 23 (one more) | E13-s23 | set,tim | 5 | E13-s23 | E13-s23 |
| E4 | zst/em125s23/z:narrow | plan em125s23: a 0 behind a 0 or the first field stop: its stop: 7 periods where 23 (the top bit of the count lost: a counter or field one bit narrower) | E13-s23 | set,tim | 5 | E13-s23 | E13-s23 |
| E3 | zon/em125s23/o:-1 | plan em125s23: a 0 behind a 1: its field-on part: 17 periods where 18 (one less) | E13-s23 | set | 5 | E13-s23 | E13-s23 |
| E3 | zon/em125s23/o:+1 | plan em125s23: a 0 behind a 1: its field-on part: 19 periods where 18 (one more) | E13-s23 | set | 5 | E13-s23 | E13-s23 |
| E3 | zon/em125s23/o:narrow | plan em125s23: a 0 behind a 1: its field-on part: 2 periods where 18 (the top bit of the count lost: a counter or field one bit narrower) | E13-s23 | seq,set,tim | 5 | E13-s23 | E13-s23 |
| E4 | zst/em125s23/o:-1 | plan em125s23: a 0 behind a 1: its stop: 22 periods where 23 (one less) | E13-s23 | set | 5 | E13-s23 | E13-s23 |
| E4 | zst/em125s23/o:+1 | plan em125s23: a 0 behind a 1: its stop: 24 periods where 23 (one more) | E13-s23 | set,tim | 5 | E13-s23 | E13-s23 |
| E4 | zst/em125s23/o:narrow | plan em125s23: a 0 behind a 1: its stop: 7 periods where 23 (the top bit of the count lost: a counter or field one bit narrower) | E13-s23 | set,tim | 5 | E13-s23 | E13-s23 |
| E5 | one/em125s23:-1 | plan em125s23: a 1 (the field on for it): 31 periods where 32 (one less) | E13-s23 | set | 5 | E13-s23 | E13-s23 |
| E5 | one/em125s23:+1 | plan em125s23: a 1 (the field on for it): 33 periods where 32 (one more) | E13-s23 | set | 5 | E13-s23 | E13-s23 |
| E5 | one/em125s23:narrow | plan em125s23: a 1 (the field on for it): 0 periods where 32 (the top bit of the count lost: a counter or field one bit narrower) | E13-s23 | seq,set,tim | 5 | E13-s23 | E13-s23 |
| E6 | pause/em100/login:-1 | plan em100: the chip's own pause behind login: 329 periods where 330 (one less) | E22-f100-login | tim | 1 | no row | E22-f100-login |
| E6 | pause/em100/login:+1 | plan em100: the chip's own pause behind login: 331 periods where 330 (one more) | equivalent (searched 6 rows) | - | 1 | - | - |
| E6 | pause/em100/login:narrow | plan em100: the chip's own pause behind login: 74 periods where 330 (the top bit of the count lost: a counter or field one bit narrower) | E22-f100-login | tim | 1 | no row | E22-f100-login |
| E6 | pause/em100/login:time | plan em100: the chip's own pause behind login: 264 periods where 330 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E22-f100-login | tim | 1 | no row | E22-f100-login |
| E6 | pause/em100/disable:-1 | plan em100: the chip's own pause behind disable: 329 periods where 330 (one less) | E23-f100-dis | tim | 1 | no row | E23-f100-dis |
| E6 | pause/em100/disable:+1 | plan em100: the chip's own pause behind disable: 331 periods where 330 (one more) | equivalent (searched 6 rows) | - | 1 | - | - |
| E6 | pause/em100/disable:narrow | plan em100: the chip's own pause behind disable: 74 periods where 330 (the top bit of the count lost: a counter or field one bit narrower) | E23-f100-dis | tim | 1 | no row | E23-f100-dis |
| E6 | pause/em100/disable:time | plan em100: the chip's own pause behind disable: 264 periods where 330 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E23-f100-dis | tim | 1 | no row | E23-f100-dis |
| E6 | pause/em100/write:-1 | plan em100: the chip's own pause behind write: 1608 periods where 1609 (one less) | E24-f100-wr | tim | 1 | no row | E24-f100-wr |
| E6 | pause/em100/write:+1 | plan em100: the chip's own pause behind write: 1610 periods where 1609 (one more) | equivalent (searched 6 rows) | - | 1 | - | - |
| E6 | pause/em100/write:narrow | plan em100: the chip's own pause behind write: 585 periods where 1609 (the top bit of the count lost: a counter or field one bit narrower) | E24-f100-wr | tim | 1 | no row | E24-f100-wr |
| E6 | pause/em100/write:time | plan em100: the chip's own pause behind write: 1288 periods where 1609 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E24-f100-wr | tim | 1 | no row | E24-f100-wr |
| E6 | pause/em100/read0:-1 | plan em100: the chip's own pause behind read0: 1769 periods where 1770 (one less) | E25-f100-rd0 | tim | 1 | no row | E25-f100-rd0 |
| E6 | pause/em100/read0:+1 | plan em100: the chip's own pause behind read0: 1771 periods where 1770 (one more) | equivalent (searched 6 rows) | - | 1 | - | - |
| E6 | pause/em100/read0:narrow | plan em100: the chip's own pause behind read0: 746 periods where 1770 (the top bit of the count lost: a counter or field one bit narrower) | E25-f100-rd0 | tim | 1 | no row | E25-f100-rd0 |
| E6 | pause/em100/read0:time | plan em100: the chip's own pause behind read0: 1416 periods where 1770 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E25-f100-rd0 | tim | 1 | no row | E25-f100-rd0 |
| E6 | pause/em100/read1:-1 | plan em100: the chip's own pause behind read1: 1769 periods where 1770 (one less) | E26-f100-rd1 | tim | 1 | no row | E26-f100-rd1 |
| E6 | pause/em100/read1:+1 | plan em100: the chip's own pause behind read1: 1771 periods where 1770 (one more) | equivalent (searched 6 rows) | - | 1 | - | - |
| E6 | pause/em100/read1:narrow | plan em100: the chip's own pause behind read1: 746 periods where 1770 (the top bit of the count lost: a counter or field one bit narrower) | E26-f100-rd1 | tim | 1 | no row | E26-f100-rd1 |
| E6 | pause/em100/read1:time | plan em100: the chip's own pause behind read1: 1416 periods where 1770 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E26-f100-rd1 | tim | 1 | no row | E26-f100-rd1 |
| E6 | pause/em100/protect:-1 | plan em100: the chip's own pause behind protect: 1960 periods where 1961 (one less) | E27-f100-prot | tim | 1 | no row | E27-f100-prot |
| E6 | pause/em100/protect:+1 | plan em100: the chip's own pause behind protect: 1962 periods where 1961 (one more) | equivalent (searched 6 rows) | - | 1 | - | - |
| E6 | pause/em100/protect:narrow | plan em100: the chip's own pause behind protect: 937 periods where 1961 (the top bit of the count lost: a counter or field one bit narrower) | E27-f100-prot | tim | 1 | no row | E27-f100-prot |
| E6 | pause/em100/protect:time | plan em100: the chip's own pause behind protect: 1569 periods where 1961 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E27-f100-prot | tim | 1 | no row | E27-f100-prot |
| 1.6 | nmax/em100:-1 | plan em100: the bit count of the longest command: 56 bits where 57 (one less) | E15-f100 | seq | 2 | E15-f100 | E15-f100 |
| 1.6 | nmax/em100:+1 | plan em100: the bit count of the longest command: 58 bits where 57 (one more) | E15-f100 | seq,set,tim | 2 | E15-f100 | E15-f100 |
| 1.6 | nmax/em100:narrow | plan em100: the bit count of the longest command: 25 bits where 57 (the top bit of the count lost: a counter or field one bit narrower) | E15-f100 | seq | 2 | E15-f100 | E15-f100 |
| E1 | pu/em100:-1 | plan em100: the field on before the first command: 412 periods where 413 (one less) | NOT SHOWABLE on this bench (the power-up constant, above); the model chip: red on E15-f100 | tim | 8 | E15-f100 | E15-f100 |
| E1 | pu/em100:+1 | plan em100: the field on before the first command: 414 periods where 413 (one more) | NOT SHOWABLE on this bench (the power-up constant, above); the model chip: equivalent | - | 8 | - | - |
| E1 | pu/em100:narrow | plan em100: the field on before the first command: 157 periods where 413 (the top bit of the count lost: a counter or field one bit narrower) | NOT SHOWABLE on this bench (the power-up constant, above); the model chip: red on E15-f100 | tim | 8 | E15-f100 | E15-f100 |
| E1 | pu/em100:time | plan em100: the field on before the first command: 331 periods where 413 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | NOT SHOWABLE on this bench (the power-up constant, above); the model chip: red on E15-f100 | tim | 8 | E15-f100 | E15-f100 |
| C1 | c1/em100:high-27 | plan em100: one half period of the carrier: one high time -27 ns | E15-f100 | car | 8 | E15-f100 | E15-f100 |
| C1 | c1/em100:high+27 | plan em100: one half period of the carrier: one high time +27 ns | E15-f100 | car | 8 | E15-f100 | E15-f100 |
| C1 | c1/em100:low-27 | plan em100: one half period of the carrier: one low time -27 ns | E15-f100 | car | 8 | E15-f100 | E15-f100 |
| C1 | c1/em100:low+27 | plan em100: one half period of the carrier: one low time +27 ns | E15-f100 | car | 8 | E15-f100 | E15-f100 |
| C2 | c2/em100:T+50 | plan em100: the carrier period: every period 10050 ns: outside 100 to 150 kHz, each half period inside C1 | E15-f100 | car,set | 8 | E15-f100 | E15-f100 |
| C3 | c3/em100:late | plan em100: the field at the start of a run: it comes on only behind the first push | E15-f100 | car,tim | 8 | E15-f100 | E15-f100 |
| C3 | c3/em100:high0 | plan em100: the field at the start of a run: COIL is high at edge 0 | E15-f100 | car | 8 | E15-f100 | E15-f100 |
| E2 | first/em100/first:-1 | plan em100: the first field stop of a command behind power-up: 54 periods where 55 (one less) | E15-f100 | set,tim | 8 | E15-f100 | E15-f100 |
| E2 | first/em100/first:+1 | plan em100: the first field stop of a command behind power-up: 56 periods where 55 (one more) | E15-f100 | set | 8 | E15-f100 | E15-f100 |
| E2 | first/em100/first:narrow | plan em100: the first field stop of a command behind power-up: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E15-f100 | set,tim | 8 | E15-f100 | E15-f100 |
| E2 | first/em100/first:time | plan em100: the first field stop of a command behind power-up: 44 periods where 55 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E15-f100 | set,tim | 8 | E15-f100 | E15-f100 |
| E2 | first/em100/queued:-1 | plan em100: the first field stop of a command behind a queued pause: 54 periods where 55 (one less) | E22-f100-login | set,tim | 6 | no row | E22-f100-login |
| E2 | first/em100/queued:+1 | plan em100: the first field stop of a command behind a queued pause: 56 periods where 55 (one more) | E22-f100-login | set | 6 | no row | E22-f100-login |
| E2 | first/em100/queued:narrow | plan em100: the first field stop of a command behind a queued pause: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E22-f100-login | set,tim | 6 | no row | E22-f100-login |
| E2 | first/em100/queued:time | plan em100: the first field stop of a command behind a queued pause: 44 periods where 55 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E22-f100-login | set,tim | 6 | no row | E22-f100-login |
| E2 | first/em100/spaced:-1 | plan em100: the first field stop of a command behind a spaced pause: 54 periods where 55 (one less) | E28-f100-sp | set,tim | 1 | no row | E28-f100-sp |
| E2 | first/em100/spaced:+1 | plan em100: the first field stop of a command behind a spaced pause: 56 periods where 55 (one more) | E28-f100-sp | set | 1 | no row | E28-f100-sp |
| E2 | first/em100/spaced:narrow | plan em100: the first field stop of a command behind a spaced pause: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E28-f100-sp | set,tim | 1 | no row | E28-f100-sp |
| E2 | first/em100/spaced:time | plan em100: the first field stop of a command behind a spaced pause: 44 periods where 55 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E28-f100-sp | set,tim | 1 | no row | E28-f100-sp |
| E2 | first/em100/kind/login:-1 | plan em100: the first field stop of a command login (a path of its own for that command, with its own constant): 54 periods where 55 (one less) | E22-f100-login | set,tim | 2 | no row | E22-f100-login |
| E2 | first/em100/kind/login:+1 | plan em100: the first field stop of a command login (a path of its own for that command, with its own constant): 56 periods where 55 (one more) | E22-f100-login | set | 2 | no row | E22-f100-login |
| E2 | first/em100/kind/login:narrow | plan em100: the first field stop of a command login (a path of its own for that command, with its own constant): 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E22-f100-login | set,tim | 2 | no row | E22-f100-login |
| E2 | first/em100/kind/login:time | plan em100: the first field stop of a command login (a path of its own for that command, with its own constant): 44 periods where 55 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E22-f100-login | set,tim | 2 | no row | E22-f100-login |
| E2 | first/em100/kind/write:-1 | plan em100: the first field stop of a command write (a path of its own for that command, with its own constant): 54 periods where 55 (one less) | E15-f100 | set,tim | 2 | E15-f100 | E15-f100 |
| E2 | first/em100/kind/write:+1 | plan em100: the first field stop of a command write (a path of its own for that command, with its own constant): 56 periods where 55 (one more) | E15-f100 | set | 2 | E15-f100 | E15-f100 |
| E2 | first/em100/kind/write:narrow | plan em100: the first field stop of a command write (a path of its own for that command, with its own constant): 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E15-f100 | set,tim | 2 | E15-f100 | E15-f100 |
| E2 | first/em100/kind/write:time | plan em100: the first field stop of a command write (a path of its own for that command, with its own constant): 44 periods where 55 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E15-f100 | set,tim | 2 | E15-f100 | E15-f100 |
| E2 | first/em100/kind/read:-1 | plan em100: the first field stop of a command read (a path of its own for that command, with its own constant): 54 periods where 55 (one less) | E22-f100-login | set,tim | 7 | no row | E22-f100-login |
| E2 | first/em100/kind/read:+1 | plan em100: the first field stop of a command read (a path of its own for that command, with its own constant): 56 periods where 55 (one more) | E22-f100-login | set | 7 | no row | E22-f100-login |
| E2 | first/em100/kind/read:narrow | plan em100: the first field stop of a command read (a path of its own for that command, with its own constant): 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E22-f100-login | set,tim | 7 | no row | E22-f100-login |
| E2 | first/em100/kind/read:time | plan em100: the first field stop of a command read (a path of its own for that command, with its own constant): 44 periods where 55 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E22-f100-login | set,tim | 7 | no row | E22-f100-login |
| E2 | first/em100/kind/protect:-1 | plan em100: the first field stop of a command protect (a path of its own for that command, with its own constant): 54 periods where 55 (one less) | E27-f100-prot | set,tim | 1 | no row | E27-f100-prot |
| E2 | first/em100/kind/protect:+1 | plan em100: the first field stop of a command protect (a path of its own for that command, with its own constant): 56 periods where 55 (one more) | E27-f100-prot | set | 1 | no row | E27-f100-prot |
| E2 | first/em100/kind/protect:narrow | plan em100: the first field stop of a command protect (a path of its own for that command, with its own constant): 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E27-f100-prot | set,tim | 1 | no row | E27-f100-prot |
| E2 | first/em100/kind/protect:time | plan em100: the first field stop of a command protect (a path of its own for that command, with its own constant): 44 periods where 55 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E27-f100-prot | set,tim | 1 | no row | E27-f100-prot |
| E2 | first/em100/kind/disable:-1 | plan em100: the first field stop of a command disable (a path of its own for that command, with its own constant): 54 periods where 55 (one less) | E23-f100-dis | set,tim | 1 | no row | E23-f100-dis |
| E2 | first/em100/kind/disable:+1 | plan em100: the first field stop of a command disable (a path of its own for that command, with its own constant): 56 periods where 55 (one more) | E23-f100-dis | set | 1 | no row | E23-f100-dis |
| E2 | first/em100/kind/disable:narrow | plan em100: the first field stop of a command disable (a path of its own for that command, with its own constant): 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E23-f100-dis | set,tim | 1 | no row | E23-f100-dis |
| E2 | first/em100/kind/disable:time | plan em100: the first field stop of a command disable (a path of its own for that command, with its own constant): 44 periods where 55 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E23-f100-dis | set,tim | 1 | no row | E23-f100-dis |
| E2 | first/em100/pos/2:-1 | plan em100: the first field stop of the second command of a run: 54 periods where 55 (one less) | E22-f100-login | set,tim | 7 | no row | E22-f100-login |
| E2 | first/em100/pos/2:+1 | plan em100: the first field stop of the second command of a run: 56 periods where 55 (one more) | E22-f100-login | set | 7 | no row | E22-f100-login |
| E2 | first/em100/pos/2:narrow | plan em100: the first field stop of the second command of a run: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E22-f100-login | set,tim | 7 | no row | E22-f100-login |
| E2 | first/em100/pos/2:time | plan em100: the first field stop of the second command of a run: 44 periods where 55 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E22-f100-login | set,tim | 7 | no row | E22-f100-login |
| E2 | first/em100/pos/3:-1 | plan em100: the first field stop of the third command of a run: 54 periods where 55 (one less) | UNCOVERED, reduced R6 | set,tim | 0 | no row | no row |
| E2 | first/em100/pos/3:+1 | plan em100: the first field stop of the third command of a run: 56 periods where 55 (one more) | UNCOVERED, reduced R6 | set | 0 | no row | no row |
| E2 | first/em100/pos/3:narrow | plan em100: the first field stop of the third command of a run: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | UNCOVERED, reduced R6 | set,tim | 0 | no row | no row |
| E2 | first/em100/pos/3:time | plan em100: the first field stop of the third command of a run: 44 periods where 55 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | UNCOVERED, reduced R6 | set,tim | 0 | no row | no row |
| E2 | first/em100/pos/4:-1 | plan em100: the first field stop of the fourth command of a run: 54 periods where 55 (one less) | UNCOVERED, reduced R6 | set,tim | 0 | no row | no row |
| E2 | first/em100/pos/4:+1 | plan em100: the first field stop of the fourth command of a run: 56 periods where 55 (one more) | UNCOVERED, reduced R6 | set | 0 | no row | no row |
| E2 | first/em100/pos/4:narrow | plan em100: the first field stop of the fourth command of a run: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | UNCOVERED, reduced R6 | set,tim | 0 | no row | no row |
| E2 | first/em100/pos/4:time | plan em100: the first field stop of the fourth command of a run: 44 periods where 55 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | UNCOVERED, reduced R6 | set,tim | 0 | no row | no row |
| E2 | first/em100/pos/5:-1 | plan em100: the first field stop of the fifth command of a run: 54 periods where 55 (one less) | UNCOVERED, reduced R6 | set,tim | 0 | no row | no row |
| E2 | first/em100/pos/5:+1 | plan em100: the first field stop of the fifth command of a run: 56 periods where 55 (one more) | UNCOVERED, reduced R6 | set | 0 | no row | no row |
| E2 | first/em100/pos/5:narrow | plan em100: the first field stop of the fifth command of a run: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | UNCOVERED, reduced R6 | set,tim | 0 | no row | no row |
| E2 | first/em100/pos/5:time | plan em100: the first field stop of the fifth command of a run: 44 periods where 55 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | UNCOVERED, reduced R6 | set,tim | 0 | no row | no row |
| E3 | zon/em100/z:-1 | plan em100: a 0 behind a 0 or the first field stop: its field-on part: 17 periods where 18 (one less) | E15-f100 | set | 8 | E15-f100 | E15-f100 |
| E3 | zon/em100/z:+1 | plan em100: a 0 behind a 0 or the first field stop: its field-on part: 19 periods where 18 (one more) | E15-f100 | set | 8 | E15-f100 | E15-f100 |
| E3 | zon/em100/z:narrow | plan em100: a 0 behind a 0 or the first field stop: its field-on part: 2 periods where 18 (the top bit of the count lost: a counter or field one bit narrower) | E15-f100 | set,tim | 8 | E15-f100 | E15-f100 |
| E3 | zon/em100/z:time | plan em100: a 0 behind a 0 or the first field stop: its field-on part: 14 periods where 18 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E15-f100 | set,tim | 8 | E15-f100 | E15-f100 |
| E4 | zst/em100/z:-1 | plan em100: a 0 behind a 0 or the first field stop: its stop: 13 periods where 14 (one less) | E15-f100 | set,tim | 8 | E15-f100 | E15-f100 |
| E4 | zst/em100/z:+1 | plan em100: a 0 behind a 0 or the first field stop: its stop: 15 periods where 14 (one more) | E15-f100 | set | 8 | E15-f100 | E15-f100 |
| E4 | zst/em100/z:narrow | plan em100: a 0 behind a 0 or the first field stop: its stop: 6 periods where 14 (the top bit of the count lost: a counter or field one bit narrower) | E15-f100 | set,tim | 8 | E15-f100 | E15-f100 |
| E4 | zst/em100/z:time | plan em100: a 0 behind a 0 or the first field stop: its stop: 11 periods where 14 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E15-f100 | set,tim | 8 | E15-f100 | E15-f100 |
| E3 | zon/em100/o:-1 | plan em100: a 0 behind a 1: its field-on part: 17 periods where 18 (one less) | E15-f100 | set | 8 | E15-f100 | E15-f100 |
| E3 | zon/em100/o:+1 | plan em100: a 0 behind a 1: its field-on part: 19 periods where 18 (one more) | E15-f100 | set | 8 | E15-f100 | E15-f100 |
| E3 | zon/em100/o:narrow | plan em100: a 0 behind a 1: its field-on part: 2 periods where 18 (the top bit of the count lost: a counter or field one bit narrower) | E15-f100 | seq,set,tim | 8 | E15-f100 | E15-f100 |
| E3 | zon/em100/o:time | plan em100: a 0 behind a 1: its field-on part: 14 periods where 18 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E15-f100 | seq,set,tim | 8 | E15-f100 | E15-f100 |
| E4 | zst/em100/o:-1 | plan em100: a 0 behind a 1: its stop: 13 periods where 14 (one less) | E15-f100 | set,tim | 8 | E15-f100 | E15-f100 |
| E4 | zst/em100/o:+1 | plan em100: a 0 behind a 1: its stop: 15 periods where 14 (one more) | E15-f100 | set | 8 | E15-f100 | E15-f100 |
| E4 | zst/em100/o:narrow | plan em100: a 0 behind a 1: its stop: 6 periods where 14 (the top bit of the count lost: a counter or field one bit narrower) | E15-f100 | set,tim | 8 | E15-f100 | E15-f100 |
| E4 | zst/em100/o:time | plan em100: a 0 behind a 1: its stop: 11 periods where 14 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E15-f100 | set,tim | 8 | E15-f100 | E15-f100 |
| E5 | one/em100:-1 | plan em100: a 1 (the field on for it): 31 periods where 32 (one less) | E15-f100 | set | 8 | E15-f100 | E15-f100 |
| E5 | one/em100:+1 | plan em100: a 1 (the field on for it): 33 periods where 32 (one more) | E15-f100 | set | 8 | E15-f100 | E15-f100 |
| E5 | one/em100:narrow | plan em100: a 1 (the field on for it): 0 periods where 32 (the top bit of the count lost: a counter or field one bit narrower) | E15-f100 | seq,set,tim | 8 | E15-f100 | E15-f100 |
| E5 | one/em100:time | plan em100: a 1 (the field on for it): 26 periods where 32 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E15-f100 | seq,set,tim | 8 | E15-f100 | E15-f100 |
| E6 | pause/em149/login:-1 | plan em149: the chip's own pause behind login: 343 periods where 344 (one less) | E17-f149-q | tim | 2 | E17-f149-q | E17-f149-q |
| E6 | pause/em149/login:+1 | plan em149: the chip's own pause behind login: 345 periods where 344 (one more) | equivalent (searched 6 rows) | - | 2 | - | - |
| E6 | pause/em149/login:narrow | plan em149: the chip's own pause behind login: 88 periods where 344 (the top bit of the count lost: a counter or field one bit narrower) | E17-f149-q | tim | 2 | E17-f149-q | E17-f149-q |
| E6 | pause/em149/login:time | plan em149: the chip's own pause behind login: 395 periods where 344 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | equivalent (searched 6 rows) | - | 2 | - | - |
| E6 | pause/em149/disable:-1 | plan em149: the chip's own pause behind disable: 343 periods where 344 (one less) | E29-f149-dis-prot | tim | 1 | no row | E29-f149-dis-prot |
| E6 | pause/em149/disable:+1 | plan em149: the chip's own pause behind disable: 345 periods where 344 (one more) | equivalent (searched 6 rows) | - | 1 | - | - |
| E6 | pause/em149/disable:narrow | plan em149: the chip's own pause behind disable: 88 periods where 344 (the top bit of the count lost: a counter or field one bit narrower) | E29-f149-dis-prot | tim | 1 | no row | E29-f149-dis-prot |
| E6 | pause/em149/disable:time | plan em149: the chip's own pause behind disable: 395 periods where 344 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | equivalent (searched 6 rows) | - | 1 | - | - |
| E6 | pause/em149/write:-1 | plan em149: the chip's own pause behind write: 1871 periods where 1872 (one less) | E31-f149-wr | tim | 1 | no row | E31-f149-wr |
| E6 | pause/em149/write:+1 | plan em149: the chip's own pause behind write: 1873 periods where 1872 (one more) | equivalent (searched 6 rows) | - | 1 | - | - |
| E6 | pause/em149/write:narrow | plan em149: the chip's own pause behind write: 848 periods where 1872 (the top bit of the count lost: a counter or field one bit narrower) | E31-f149-wr | tim | 1 | no row | E31-f149-wr |
| E6 | pause/em149/write:time | plan em149: the chip's own pause behind write: 1922 periods where 1872 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | equivalent (searched 6 rows) | - | 1 | - | - |
| E6 | pause/em149/read0:-1 | plan em149: the chip's own pause behind read0: 1783 periods where 1784 (one less) | E32-f149-rd | tim | 1 | no row | E32-f149-rd |
| E6 | pause/em149/read0:+1 | plan em149: the chip's own pause behind read0: 1785 periods where 1784 (one more) | equivalent (searched 6 rows) | - | 1 | - | - |
| E6 | pause/em149/read0:narrow | plan em149: the chip's own pause behind read0: 760 periods where 1784 (the top bit of the count lost: a counter or field one bit narrower) | E32-f149-rd | tim | 1 | no row | E32-f149-rd |
| E6 | pause/em149/read0:time | plan em149: the chip's own pause behind read0: 2114 periods where 1784 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | UNCOVERED, reduced R7 | sig | 1 | no row | no row |
| E6 | pause/em149/read1:-1 | plan em149: the chip's own pause behind read1: 1783 periods where 1784 (one less) | E32-f149-rd | tim | 1 | no row | E32-f149-rd |
| E6 | pause/em149/read1:+1 | plan em149: the chip's own pause behind read1: 1785 periods where 1784 (one more) | equivalent (searched 6 rows) | - | 1 | - | - |
| E6 | pause/em149/read1:narrow | plan em149: the chip's own pause behind read1: 760 periods where 1784 (the top bit of the count lost: a counter or field one bit narrower) | E32-f149-rd | tim | 1 | no row | E32-f149-rd |
| E6 | pause/em149/read1:time | plan em149: the chip's own pause behind read1: 2114 periods where 1784 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | UNCOVERED, reduced R7 | sig | 1 | no row | no row |
| E6 | pause/em149/protect:-1 | plan em149: the chip's own pause behind protect: 2291 periods where 2292 (one less) | E29-f149-dis-prot | tim | 1 | no row | E29-f149-dis-prot |
| E6 | pause/em149/protect:+1 | plan em149: the chip's own pause behind protect: 2293 periods where 2292 (one more) | equivalent (searched 6 rows) | - | 1 | - | - |
| E6 | pause/em149/protect:narrow | plan em149: the chip's own pause behind protect: 244 periods where 2292 (the top bit of the count lost: a counter or field one bit narrower) | E29-f149-dis-prot | tim | 1 | no row | E29-f149-dis-prot |
| E6 | pause/em149/protect:time | plan em149: the chip's own pause behind protect: 2342 periods where 2292 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | equivalent (searched 6 rows) | - | 1 | - | - |
| 1.6 | nmax/em149:-1 | plan em149: the bit count of the longest command: 56 bits where 57 (one less) | E16-f149 | seq | 2 | E16-f149 | E16-f149 |
| 1.6 | nmax/em149:+1 | plan em149: the bit count of the longest command: 58 bits where 57 (one more) | E16-f149 | seq,set,tim | 2 | E16-f149 | E16-f149 |
| 1.6 | nmax/em149:narrow | plan em149: the bit count of the longest command: 25 bits where 57 (the top bit of the count lost: a counter or field one bit narrower) | E16-f149 | seq | 2 | E16-f149 | E16-f149 |
| E1 | pu/em149:-1 | plan em149: the field on before the first command: 492 periods where 493 (one less) | NOT SHOWABLE on this bench (the power-up constant, above); the model chip: red on E16-f149 | tim | 6 | E16-f149 | E16-f149 |
| E1 | pu/em149:+1 | plan em149: the field on before the first command: 494 periods where 493 (one more) | NOT SHOWABLE on this bench (the power-up constant, above); the model chip: equivalent | - | 6 | - | - |
| E1 | pu/em149:narrow | plan em149: the field on before the first command: 237 periods where 493 (the top bit of the count lost: a counter or field one bit narrower) | NOT SHOWABLE on this bench (the power-up constant, above); the model chip: red on E16-f149 | tim | 6 | E16-f149 | E16-f149 |
| E1 | pu/em149:time | plan em149: the field on before the first command: 494 periods where 493 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | NOT SHOWABLE on this bench (the power-up constant, above); the model chip: equivalent | - | 6 | - | - |
| C1 | c1/em149:high-27 | plan em149: one half period of the carrier: one high time -27 ns | E16-f149 | car | 6 | E16-f149 | E16-f149 |
| C1 | c1/em149:high+27 | plan em149: one half period of the carrier: one high time +27 ns | E16-f149 | car | 6 | E16-f149 | E16-f149 |
| C1 | c1/em149:low-27 | plan em149: one half period of the carrier: one low time -27 ns | E16-f149 | car | 6 | E16-f149 | E16-f149 |
| C1 | c1/em149:low+27 | plan em149: one half period of the carrier: one low time +27 ns | E16-f149 | car | 6 | E16-f149 | E16-f149 |
| C2 | c2/em149:T-50 | plan em149: the carrier period: every period 6650 ns: outside 100 to 150 kHz, each half period inside C1 | E16-f149 | car,set,tim | 6 | E16-f149 | E16-f149 |
| C3 | c3/em149:late | plan em149: the field at the start of a run: it comes on only behind the first push | E16-f149 | car,tim | 6 | E16-f149 | E16-f149 |
| C3 | c3/em149:high0 | plan em149: the field at the start of a run: COIL is high at edge 0 | E16-f149 | car | 6 | E16-f149 | E16-f149 |
| E2 | first/em149/first:-1 | plan em149: the first field stop of a command behind power-up: 54 periods where 55 (one less) | E16-f149 | set,tim | 6 | E16-f149 | E16-f149 |
| E2 | first/em149/first:+1 | plan em149: the first field stop of a command behind power-up: 56 periods where 55 (one more) | E16-f149 | set | 6 | E16-f149 | E16-f149 |
| E2 | first/em149/first:narrow | plan em149: the first field stop of a command behind power-up: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E16-f149 | set,tim | 6 | E16-f149 | E16-f149 |
| E2 | first/em149/first:time | plan em149: the first field stop of a command behind power-up: 66 periods where 55 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E16-f149 | set | 6 | E16-f149 | E16-f149 |
| E2 | first/em149/queued:-1 | plan em149: the first field stop of a command behind a queued pause: 54 periods where 55 (one less) | E17-f149-q | set,tim | 5 | E17-f149-q | E17-f149-q |
| E2 | first/em149/queued:+1 | plan em149: the first field stop of a command behind a queued pause: 56 periods where 55 (one more) | E17-f149-q | set | 5 | E17-f149-q | E17-f149-q |
| E2 | first/em149/queued:narrow | plan em149: the first field stop of a command behind a queued pause: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E17-f149-q | set,tim | 5 | E17-f149-q | E17-f149-q |
| E2 | first/em149/queued:time | plan em149: the first field stop of a command behind a queued pause: 66 periods where 55 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E17-f149-q | set | 5 | E17-f149-q | E17-f149-q |
| E2 | first/em149/spaced:-1 | plan em149: the first field stop of a command behind a spaced pause: 54 periods where 55 (one less) | E30-f149-runs | set,tim | 1 | no row | E30-f149-runs |
| E2 | first/em149/spaced:+1 | plan em149: the first field stop of a command behind a spaced pause: 56 periods where 55 (one more) | E30-f149-runs | set | 1 | no row | E30-f149-runs |
| E2 | first/em149/spaced:narrow | plan em149: the first field stop of a command behind a spaced pause: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E30-f149-runs | set,tim | 1 | no row | E30-f149-runs |
| E2 | first/em149/spaced:time | plan em149: the first field stop of a command behind a spaced pause: 66 periods where 55 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E30-f149-runs | set | 1 | no row | E30-f149-runs |
| E2 | first/em149/kind/login:-1 | plan em149: the first field stop of a command login (a path of its own for that command, with its own constant): 54 periods where 55 (one less) | E17-f149-q | set,tim | 2 | E17-f149-q | E17-f149-q |
| E2 | first/em149/kind/login:+1 | plan em149: the first field stop of a command login (a path of its own for that command, with its own constant): 56 periods where 55 (one more) | E17-f149-q | set | 2 | E17-f149-q | E17-f149-q |
| E2 | first/em149/kind/login:narrow | plan em149: the first field stop of a command login (a path of its own for that command, with its own constant): 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E17-f149-q | set,tim | 2 | E17-f149-q | E17-f149-q |
| E2 | first/em149/kind/login:time | plan em149: the first field stop of a command login (a path of its own for that command, with its own constant): 66 periods where 55 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E17-f149-q | set | 2 | E17-f149-q | E17-f149-q |
| E2 | first/em149/kind/write:-1 | plan em149: the first field stop of a command write (a path of its own for that command, with its own constant): 54 periods where 55 (one less) | E16-f149 | set,tim | 2 | E16-f149 | E16-f149 |
| E2 | first/em149/kind/write:+1 | plan em149: the first field stop of a command write (a path of its own for that command, with its own constant): 56 periods where 55 (one more) | E16-f149 | set | 2 | E16-f149 | E16-f149 |
| E2 | first/em149/kind/write:narrow | plan em149: the first field stop of a command write (a path of its own for that command, with its own constant): 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E16-f149 | set,tim | 2 | E16-f149 | E16-f149 |
| E2 | first/em149/kind/write:time | plan em149: the first field stop of a command write (a path of its own for that command, with its own constant): 66 periods where 55 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E16-f149 | set | 2 | E16-f149 | E16-f149 |
| E2 | first/em149/kind/read:-1 | plan em149: the first field stop of a command read (a path of its own for that command, with its own constant): 54 periods where 55 (one less) | E17-f149-q | set,tim | 4 | E17-f149-q | E17-f149-q |
| E2 | first/em149/kind/read:+1 | plan em149: the first field stop of a command read (a path of its own for that command, with its own constant): 56 periods where 55 (one more) | E17-f149-q | set | 4 | E17-f149-q | E17-f149-q |
| E2 | first/em149/kind/read:narrow | plan em149: the first field stop of a command read (a path of its own for that command, with its own constant): 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E17-f149-q | set,tim | 4 | E17-f149-q | E17-f149-q |
| E2 | first/em149/kind/read:time | plan em149: the first field stop of a command read (a path of its own for that command, with its own constant): 66 periods where 55 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E17-f149-q | set | 4 | E17-f149-q | E17-f149-q |
| E2 | first/em149/kind/protect:-1 | plan em149: the first field stop of a command protect (a path of its own for that command, with its own constant): 54 periods where 55 (one less) | E29-f149-dis-prot | set,tim | 1 | no row | E29-f149-dis-prot |
| E2 | first/em149/kind/protect:+1 | plan em149: the first field stop of a command protect (a path of its own for that command, with its own constant): 56 periods where 55 (one more) | E29-f149-dis-prot | set | 1 | no row | E29-f149-dis-prot |
| E2 | first/em149/kind/protect:narrow | plan em149: the first field stop of a command protect (a path of its own for that command, with its own constant): 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E29-f149-dis-prot | set,tim | 1 | no row | E29-f149-dis-prot |
| E2 | first/em149/kind/protect:time | plan em149: the first field stop of a command protect (a path of its own for that command, with its own constant): 66 periods where 55 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E29-f149-dis-prot | set | 1 | no row | E29-f149-dis-prot |
| E2 | first/em149/kind/disable:-1 | plan em149: the first field stop of a command disable (a path of its own for that command, with its own constant): 54 periods where 55 (one less) | E29-f149-dis-prot | set,tim | 1 | no row | E29-f149-dis-prot |
| E2 | first/em149/kind/disable:+1 | plan em149: the first field stop of a command disable (a path of its own for that command, with its own constant): 56 periods where 55 (one more) | E29-f149-dis-prot | set | 1 | no row | E29-f149-dis-prot |
| E2 | first/em149/kind/disable:narrow | plan em149: the first field stop of a command disable (a path of its own for that command, with its own constant): 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E29-f149-dis-prot | set,tim | 1 | no row | E29-f149-dis-prot |
| E2 | first/em149/kind/disable:time | plan em149: the first field stop of a command disable (a path of its own for that command, with its own constant): 66 periods where 55 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E29-f149-dis-prot | set | 1 | no row | E29-f149-dis-prot |
| E2 | first/em149/pos/2:-1 | plan em149: the first field stop of the second command of a run: 54 periods where 55 (one less) | E17-f149-q | set,tim | 5 | E17-f149-q | E17-f149-q |
| E2 | first/em149/pos/2:+1 | plan em149: the first field stop of the second command of a run: 56 periods where 55 (one more) | E17-f149-q | set | 5 | E17-f149-q | E17-f149-q |
| E2 | first/em149/pos/2:narrow | plan em149: the first field stop of the second command of a run: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E17-f149-q | set,tim | 5 | E17-f149-q | E17-f149-q |
| E2 | first/em149/pos/2:time | plan em149: the first field stop of the second command of a run: 66 periods where 55 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E17-f149-q | set | 5 | E17-f149-q | E17-f149-q |
| E2 | first/em149/pos/3:-1 | plan em149: the first field stop of the third command of a run: 54 periods where 55 (one less) | E29-f149-dis-prot | set,tim | 3 | no row | E29-f149-dis-prot |
| E2 | first/em149/pos/3:+1 | plan em149: the first field stop of the third command of a run: 56 periods where 55 (one more) | E29-f149-dis-prot | set | 3 | no row | E29-f149-dis-prot |
| E2 | first/em149/pos/3:narrow | plan em149: the first field stop of the third command of a run: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | E29-f149-dis-prot | set,tim | 3 | no row | E29-f149-dis-prot |
| E2 | first/em149/pos/3:time | plan em149: the first field stop of the third command of a run: 66 periods where 55 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E29-f149-dis-prot | set | 3 | no row | E29-f149-dis-prot |
| E2 | first/em149/pos/4:-1 | plan em149: the first field stop of the fourth command of a run: 54 periods where 55 (one less) | UNCOVERED, reduced R6 | set,tim | 0 | no row | no row |
| E2 | first/em149/pos/4:+1 | plan em149: the first field stop of the fourth command of a run: 56 periods where 55 (one more) | UNCOVERED, reduced R6 | set | 0 | no row | no row |
| E2 | first/em149/pos/4:narrow | plan em149: the first field stop of the fourth command of a run: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | UNCOVERED, reduced R6 | set,tim | 0 | no row | no row |
| E2 | first/em149/pos/4:time | plan em149: the first field stop of the fourth command of a run: 66 periods where 55 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | UNCOVERED, reduced R6 | set | 0 | no row | no row |
| E2 | first/em149/pos/5:-1 | plan em149: the first field stop of the fifth command of a run: 54 periods where 55 (one less) | UNCOVERED, reduced R6 | set,tim | 0 | no row | no row |
| E2 | first/em149/pos/5:+1 | plan em149: the first field stop of the fifth command of a run: 56 periods where 55 (one more) | UNCOVERED, reduced R6 | set | 0 | no row | no row |
| E2 | first/em149/pos/5:narrow | plan em149: the first field stop of the fifth command of a run: 23 periods where 55 (the top bit of the count lost: a counter or field one bit narrower) | UNCOVERED, reduced R6 | set,tim | 0 | no row | no row |
| E2 | first/em149/pos/5:time | plan em149: the first field stop of the fifth command of a run: 66 periods where 55 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | UNCOVERED, reduced R6 | set | 0 | no row | no row |
| E3 | zon/em149/z:-1 | plan em149: a 0 behind a 0 or the first field stop: its field-on part: 17 periods where 18 (one less) | E16-f149 | set | 6 | E16-f149 | E16-f149 |
| E3 | zon/em149/z:+1 | plan em149: a 0 behind a 0 or the first field stop: its field-on part: 19 periods where 18 (one more) | E16-f149 | set | 6 | E16-f149 | E16-f149 |
| E3 | zon/em149/z:narrow | plan em149: a 0 behind a 0 or the first field stop: its field-on part: 2 periods where 18 (the top bit of the count lost: a counter or field one bit narrower) | E16-f149 | set,tim | 6 | E16-f149 | E16-f149 |
| E3 | zon/em149/z:time | plan em149: a 0 behind a 0 or the first field stop: its field-on part: 21 periods where 18 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E16-f149 | set | 6 | E16-f149 | E16-f149 |
| E4 | zst/em149/z:-1 | plan em149: a 0 behind a 0 or the first field stop: its stop: 13 periods where 14 (one less) | E16-f149 | set,tim | 6 | E16-f149 | E16-f149 |
| E4 | zst/em149/z:+1 | plan em149: a 0 behind a 0 or the first field stop: its stop: 15 periods where 14 (one more) | E16-f149 | set | 6 | E16-f149 | E16-f149 |
| E4 | zst/em149/z:narrow | plan em149: a 0 behind a 0 or the first field stop: its stop: 6 periods where 14 (the top bit of the count lost: a counter or field one bit narrower) | E16-f149 | set,tim | 6 | E16-f149 | E16-f149 |
| E4 | zst/em149/z:time | plan em149: a 0 behind a 0 or the first field stop: its stop: 17 periods where 14 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E16-f149 | set | 6 | E16-f149 | E16-f149 |
| E3 | zon/em149/o:-1 | plan em149: a 0 behind a 1: its field-on part: 17 periods where 18 (one less) | E16-f149 | set | 6 | E16-f149 | E16-f149 |
| E3 | zon/em149/o:+1 | plan em149: a 0 behind a 1: its field-on part: 19 periods where 18 (one more) | E16-f149 | set | 6 | E16-f149 | E16-f149 |
| E3 | zon/em149/o:narrow | plan em149: a 0 behind a 1: its field-on part: 2 periods where 18 (the top bit of the count lost: a counter or field one bit narrower) | E16-f149 | seq,set,tim | 6 | E16-f149 | E16-f149 |
| E3 | zon/em149/o:time | plan em149: a 0 behind a 1: its field-on part: 21 periods where 18 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E16-f149 | set | 6 | E16-f149 | E16-f149 |
| E4 | zst/em149/o:-1 | plan em149: a 0 behind a 1: its stop: 13 periods where 14 (one less) | E16-f149 | set,tim | 6 | E16-f149 | E16-f149 |
| E4 | zst/em149/o:+1 | plan em149: a 0 behind a 1: its stop: 15 periods where 14 (one more) | E16-f149 | set | 6 | E16-f149 | E16-f149 |
| E4 | zst/em149/o:narrow | plan em149: a 0 behind a 1: its stop: 6 periods where 14 (the top bit of the count lost: a counter or field one bit narrower) | E16-f149 | set,tim | 6 | E16-f149 | E16-f149 |
| E4 | zst/em149/o:time | plan em149: a 0 behind a 1: its stop: 17 periods where 14 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E16-f149 | set | 6 | E16-f149 | E16-f149 |
| E5 | one/em149:-1 | plan em149: a 1 (the field on for it): 31 periods where 32 (one less) | E16-f149 | set | 6 | E16-f149 | E16-f149 |
| E5 | one/em149:+1 | plan em149: a 1 (the field on for it): 33 periods where 32 (one more) | E16-f149 | set | 6 | E16-f149 | E16-f149 |
| E5 | one/em149:narrow | plan em149: a 1 (the field on for it): 0 periods where 32 (the top bit of the count lost: a counter or field one bit narrower) | E16-f149 | seq,set,tim | 6 | E16-f149 | E16-f149 |
| E5 | one/em149:time | plan em149: a 1 (the field on for it): 38 periods where 32 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | E16-f149 | set | 6 | E16-f149 | E16-f149 |
| E7 | count/login:-1 | login: its bit count: 49 bits where 50 (one less) | E03-login | seq | 8 | E03-login | E03-login |
| E7 | count/login:+1 | login: its bit count: 51 bits where 50 (one more) | E03-login | seq,set,tim | 8 | E03-login | E03-login |
| E7 | count/login:narrow | login: its bit count: 18 bits where 50 (the top bit of the count lost: a counter or field one bit narrower) | E03-login | seq | 8 | E03-login | E03-login |
| 1.5 | later/login:-1 | login as a command that is not the first of its run: its last bit is missing (first in a run, it is whole) | E30-f149-runs | seq | 1 | no row | E30-f149-runs |
| 1.4 | last/login:stop | behind a last command login: one more stop | E03-login | seq,set,sig,tim | 3 | E03-login | E03-login |
| 1.4 | last/login:off | behind a last command login: the field goes off | E03-login | seq | 3 | E03-login | E03-login |
| E7 | count/write:-1 | write: its bit count: 56 bits where 57 (one less) | E02-write | seq | 10 | E02-write | E02-write |
| E7 | count/write:+1 | write: its bit count: 58 bits where 57 (one more) | E02-write | seq,set,tim | 10 | E02-write | E02-write |
| E7 | count/write:narrow | write: its bit count: 25 bits where 57 (the top bit of the count lost: a counter or field one bit narrower) | E02-write | seq | 10 | E02-write | E02-write |
| 1.5 | later/write:-1 | write as a command that is not the first of its run: its last bit is missing (first in a run, it is whole) | E09-login-wr | seq | 1 | E09-login-wr | E09-login-wr |
| 1.4 | last/write:stop | behind a last command write: one more stop | E02-write | seq,set,sig,tim | 7 | E02-write | E02-write |
| 1.4 | last/write:off | behind a last command write: the field goes off | E02-write | seq | 7 | E02-write | E02-write |
| E7 | count/read:-1 | read: its bit count: 11 bits where 12 (one less) | E01-read | seq | 21 | E01-read | E01-read |
| E7 | count/read:+1 | read: its bit count: 13 bits where 12 (one more) | E01-read | seq,set,tim | 21 | E01-read | E01-read |
| E7 | count/read:narrow | read: its bit count: 4 bits where 12 (the top bit of the count lost: a counter or field one bit narrower) | E01-read | seq | 21 | E01-read | E01-read |
| 1.5 | later/read:-1 | read as a command that is not the first of its run: its last bit is missing (first in a run, it is whole) | E12-prot-q | seq | 19 | E12-prot-q | E12-prot-q |
| 1.4 | last/read:stop | behind a last command read: one more stop | E01-read | seq,set,sig,tim | 21 | E01-read | E01-read |
| 1.4 | last/read:off | behind a last command read: the field goes off | E01-read | seq | 21 | E01-read | E01-read |
| E7 | count/protect:-1 | protect: its bit count: 49 bits where 50 (one less) | E04-protect | seq | 5 | E04-protect | E04-protect |
| E7 | count/protect:+1 | protect: its bit count: 51 bits where 50 (one more) | E04-protect | seq,set,tim | 5 | E04-protect | E04-protect |
| E7 | count/protect:narrow | protect: its bit count: 18 bits where 50 (the top bit of the count lost: a counter or field one bit narrower) | E04-protect | seq | 5 | E04-protect | E04-protect |
| 1.5 | later/protect:-1 | protect as a command that is not the first of its run: its last bit is missing (first in a run, it is whole) | E29-f149-dis-prot | seq,tim | 1 | no row | E29-f149-dis-prot |
| 1.4 | last/protect:stop | behind a last command protect: one more stop | E04-protect | seq,set,sig,tim | 1 | E04-protect | E04-protect |
| 1.4 | last/protect:off | behind a last command protect: the field goes off | E04-protect | seq | 1 | E04-protect | E04-protect |
| E7 | count/disable:-1 | disable: its bit count: 49 bits where 50 (one less) | E05-disable | seq | 6 | E05-disable | E05-disable |
| E7 | count/disable:+1 | disable: its bit count: 51 bits where 50 (one more) | E05-disable | seq,set,tim | 6 | E05-disable | E05-disable |
| E7 | count/disable:narrow | disable: its bit count: 18 bits where 50 (the top bit of the count lost: a counter or field one bit narrower) | E05-disable | seq | 6 | E05-disable | E05-disable |
| 1.5 | later/disable:-1 | disable as a command that is not the first of its run: its last bit is missing (first in a run, it is whole) | E20-rd0-dis | seq,tim | 2 | no row | E20-rd0-dis |
| 1.4 | last/disable:stop | behind a last command disable: one more stop | E05-disable | seq,set,sig,tim | 2 | E05-disable | E05-disable |
| 1.4 | last/disable:off | behind a last command disable: the field goes off | E05-disable | seq | 2 | E05-disable | E05-disable |
| E5 | run/1:-1 | a run of exactly 1 ones before a 0 (50 periods of field): its last 1: 31 periods where 32 (one less) | E01-read | set | 33 | E01-read | E01-read |
| E5 | run/1:+1 | a run of exactly 1 ones before a 0 (50 periods of field): its last 1: 33 periods where 32 (one more) | E01-read | set | 33 | E01-read | E01-read |
| E5 | run/2:-1 | a run of exactly 2 ones before a 0 (82 periods of field): its last 1: 31 periods where 32 (one less) | E01-read | set | 27 | E01-read | E01-read |
| E5 | run/2:+1 | a run of exactly 2 ones before a 0 (82 periods of field): its last 1: 33 periods where 32 (one more) | E01-read | set | 27 | E01-read | E01-read |
| E5 | run/3:-1 | a run of exactly 3 ones before a 0 (114 periods of field): its last 1: 31 periods where 32 (one less) | E02-write | set | 13 | E02-write | E02-write |
| E5 | run/3:+1 | a run of exactly 3 ones before a 0 (114 periods of field): its last 1: 33 periods where 32 (one more) | E02-write | set | 13 | E02-write | E02-write |
| E5 | run/4:-1 | a run of exactly 4 ones before a 0 (146 periods of field): its last 1: 31 periods where 32 (one less) | E02-write | set | 9 | E02-write | E02-write |
| E5 | run/4:+1 | a run of exactly 4 ones before a 0 (146 periods of field): its last 1: 33 periods where 32 (one more) | E02-write | set | 9 | E02-write | E02-write |
| E5 | run/5:-1 | a run of exactly 5 ones before a 0 (178 periods of field): its last 1: 31 periods where 32 (one less) | E02-write | set | 8 | E02-write | E02-write |
| E5 | run/5:+1 | a run of exactly 5 ones before a 0 (178 periods of field): its last 1: 33 periods where 32 (one more) | E02-write | set | 8 | E02-write | E02-write |
| E5 | run/6:-1 | a run of exactly 6 ones before a 0 (210 periods of field): its last 1: 31 periods where 32 (one less) | E14-s23-q | set | 2 | E14-s23-q | E14-s23-q |
| E5 | run/6:+1 | a run of exactly 6 ones before a 0 (210 periods of field): its last 1: 33 periods where 32 (one more) | E14-s23-q | set | 2 | E14-s23-q | E14-s23-q |
| E5 | run/7:-1 | a run of exactly 7 ones before a 0 (242 periods of field): its last 1: 31 periods where 32 (one less) | E04-protect | set | 2 | E04-protect | E04-protect |
| E5 | run/7:+1 | a run of exactly 7 ones before a 0 (242 periods of field): its last 1: 33 periods where 32 (one more) | E04-protect | set | 2 | E04-protect | E04-protect |
| E5 | run/8:-1 | a run of exactly 8 ones before a 0 (274 periods of field): its last 1: 31 periods where 32 (one less) | E04-protect | set | 12 | E04-protect | E04-protect |
| E5 | run/8:+1 | a run of exactly 8 ones before a 0 (274 periods of field): its last 1: 33 periods where 32 (one more) | E04-protect | set | 12 | E04-protect | E04-protect |
| E5 | run/9:-1 | a run of exactly 9 ones before a 0 (306 periods of field): its last 1: 31 periods where 32 (one less) | E30-f149-runs | set | 1 | no row | E30-f149-runs |
| E5 | run/9:+1 | a run of exactly 9 ones before a 0 (306 periods of field): its last 1: 33 periods where 32 (one more) | E30-f149-runs | set | 1 | no row | E30-f149-runs |
| E5 | run/10:-1 | a run of exactly 10 ones before a 0 (338 periods of field): its last 1: 31 periods where 32 (one less) | E18-run10 | set | 1 | E18-run10 | E18-run10 |
| E5 | run/10:+1 | a run of exactly 10 ones before a 0 (338 periods of field): its last 1: 33 periods where 32 (one more) | E18-run10 | set | 1 | E18-run10 | E18-run10 |
| E5 | run/11:-1 | a run of exactly 11 ones before a 0 (370 periods of field): its last 1: 31 periods where 32 (one less) | E30-f149-runs | set | 1 | no row | E30-f149-runs |
| E5 | run/11:+1 | a run of exactly 11 ones before a 0 (370 periods of field): its last 1: 33 periods where 32 (one more) | E30-f149-runs | set | 1 | no row | E30-f149-runs |
| E5 | run/12:-1 | a run of exactly 12 ones before a 0 (402 periods of field): its last 1: 31 periods where 32 (one less) | E30-f149-runs | set | 1 | no row | E30-f149-runs |
| E5 | run/12:+1 | a run of exactly 12 ones before a 0 (402 periods of field): its last 1: 33 periods where 32 (one more) | E30-f149-runs | set | 1 | no row | E30-f149-runs |
| E5 | run/13:-1 | a run of exactly 13 ones before a 0 (434 periods of field): its last 1: 31 periods where 32 (one less) | E30-f149-runs | set | 1 | no row | E30-f149-runs |
| E5 | run/13:+1 | a run of exactly 13 ones before a 0 (434 periods of field): its last 1: 33 periods where 32 (one more) | E30-f149-runs | set | 1 | no row | E30-f149-runs |
| E5 | run/14:-1 | a run of exactly 14 ones before a 0 (466 periods of field): its last 1: 31 periods where 32 (one less) | E30-f149-runs | set | 1 | no row | E30-f149-runs |
| E5 | run/14:+1 | a run of exactly 14 ones before a 0 (466 periods of field): its last 1: 33 periods where 32 (one more) | E30-f149-runs | set | 1 | no row | E30-f149-runs |
| E5 | run/15:-1 | a run of exactly 15 ones before a 0 (498 periods of field): its last 1: 31 periods where 32 (one less) | E30-f149-runs | set | 1 | no row | E30-f149-runs |
| E5 | run/15:+1 | a run of exactly 15 ones before a 0 (498 periods of field): its last 1: 33 periods where 32 (one more) | E30-f149-runs | set | 1 | no row | E30-f149-runs |
| E5 | run/16:-1 | a run of exactly 16 ones before a 0 (530 periods of field): its last 1: 31 periods where 32 (one less) | E30-f149-runs | set | 1 | no row | E30-f149-runs |
| E5 | run/16:+1 | a run of exactly 16 ones before a 0 (530 periods of field): its last 1: 33 periods where 32 (one more) | E30-f149-runs | set | 1 | no row | E30-f149-runs |
| 1.5 | queue/queued:drop | a queued command (its words behind its predecessor's): not sent | E08-wr-rd | seq | 19 | E08-wr-rd | E08-wr-rd |
| 1.5 | queue/spaced:drop | a command whose words arrive while the chip idles behind a command: not sent | E10-rd-rd | seq | 4 | E10-rd-rd | E10-rd-rd |
| 1.5 | queue/depth2:drop | the second of two commands queued behind one: not sent | E20-rd0-dis | seq | 3 | no row | E20-rd0-dis |
| 1.6 | stale/count:smaller | the bit count of a command behind another: the stale count kept: a command longer than the one before it is cut to that one's count | E09-login-wr | seq | 3 | E09-login-wr | E09-login-wr |
| 1.6 | stale/count:larger | the bit count of a command behind another: the stale count kept: a command shorter than the one before it is sent with that one's count (the old bits behind its own) | E08-wr-rd | seq,set,sig,tim | 14 | E08-wr-rd | E08-wr-rd |
| E6 | stale/pause:smaller | the pause behind a queued command that has a queued command before it: the stale pause kept: the shorter pause of the command before it | E29-f149-dis-prot | tim | 1 | no row | E29-f149-dis-prot |
| E6 | stale/pause:larger | the pause behind a queued command that has a queued command before it: the stale pause kept: the longer pause of the command before it | E20-rd0-dis | seq,sig | 1 | no row | E20-rd0-dis |
| 1.6 | stale/bits:or | the bits of a command behind another: ORed with the bits of the command before it | E08-wr-rd | seq | 21 | E08-wr-rd | E08-wr-rd |
| 1.6 | stale/bits:and | the bits of a command behind another: ANDed with the bits of the command before it | E08-wr-rd | seq | 21 | E08-wr-rd | E08-wr-rd |
| 1.1 | host/uo_out_5:set | uo_out_5 (no input of a row divides this rule): set or moving during a run | E01-read | drv | 34 | E01-read | E01-read |
| 1.1 | host/uio_oe_3:set | uio_oe_3 (no input of a row divides this rule): set or moving during a run | E01-read | drv | 34 | E01-read | E01-read |
| 1.1 | host/rx-word:set | rx-word (no input of a row divides this rule): set or moving during a run | E01-read | rx | 34 | E01-read | E01-read |
| 1.1 | host/rx-avail:set | rx-avail (no input of a row divides this rule): set or moving during a run | E01-read | rx | 34 | E01-read | E01-read |
| 1.1 | host/ILL:set | ILL (no input of a row divides this rule): set or moving during a run | E01-read | hyg | 34 | E01-read | E01-read |
| 1.1 | host/OVERRUN:set | OVERRUN (no input of a row divides this rule): set or moving during a run | E01-read | hyg | 34 | E01-read | E01-read |
| 1.1 | host/HIF_ERR:set | HIF_ERR (no input of a row divides this rule): set or moving during a run | E01-read | hyg | 34 | E01-read | E01-read |
| 2.6 | limit/em125s23@400:- | the timing of em125s23 (55,18,23) at 100 kHz | limit: the contract has one plan name per timing variant (PROFILE 1.6) and names none for an edge timing at a limit carrier: no chip can be asked for it | - | - | - | - |
| 2.6 | limit/em125s23@268:- | the timing of em125s23 (55,18,23) at 149.25 kHz | limit: the contract has one plan name per timing variant (PROFILE 1.6) and names none for an edge timing at a limit carrier: no chip can be asked for it | - | - | - | - |
| 5 | limit/ffs-on0:- | a first field stop other than 55 periods, a zero's field-on part other than 18 (E2 above 55; E3's window 16 to under 32 at its ends) | limit: the profile fixes both values in every row (PROFILE 2.3: the only ones the data sheet gives); no plan name exists for another value | - | - | - | - |
| 5 | limit/raw:- | the source of the parity (PROFILE 2.4): which parity bits the chip makes itself | limit: the profile makes src: raw optional (Q-D1-4); a mandatory row has the bits of 2.2 on the air whoever made them; the optional list lists/opt-raw-em4305.txt is not the gate | - | - | - | - |
| 5 | limit/words:- | the number of TX FIFO words of a command (more than the FIFO holds; the 80-word limit) | limit: the plan's tx_format sets the word count, not the row (PROFILE 1.6) | - | - | - | - |
| 5 | limit/pads:- | an input pad moving while the chip must ignore it (ui_in, uio_in, LISTEN) | limit: the row grammar drives no pad: the bench holds every input at 0 (PROFILE 1.1) | - | - | - | - |
| 5 | limit/push-time:- | the first command's words arriving earlier or later than PU + 40 periods; a spaced command's words at another moment than 150 periods behind the pause | limit: the bench's time line is fixed (PROFILE 1.5); a row cannot move a push | - | - | - | - |

### em4305: every bit of every field, both ways (rule E7; the chip sends the other value at that bit of that command)

| Command | Bits (index: name) | Points | With a row | Rows that are the first row of a point | At the first FINAL: points without a row |
|---|---|---|---|---|---|
| login | 0..49 (the start 0 .. the final 0) | 94 | 94 | E03-login E09-login-wr E14-s23-q E17-f149-q E18-run10 E22-f100-login E30-f149-runs | 8: 16:0->1 41:1->0 42:1->0 43:1->0 45:1->0 46:1->0 47:1->0 48:1->0 |
| write | 0..56 (the start 0 .. the final 0) | 106 | 106 | E02-write E06-zeros E07-ones E08-wr-rd E09-login-wr E15-f100 E24-f100-wr | 1: 52:1->0 |
| read | 0..11 (the start 0 .. address parity) | 17 | 17 | E01-read E08-wr-rd E10-rd-rd | 0 |
| protect | 0..49 (the start 0 .. the final 0) | 94 | 94 | E04-protect E12-prot-q E21-s23-prot E27-f100-prot | 26: 5:0->1 21:1->0 23:1->0 24:1->0 25:1->0 26:1->0 27:1->0 28:1->0 29:1->0 30:1->0 31:1->0 32:1->0 33:1->0 34:1->0 35:1->0 36:1->0 37:1->0 38:1->0 39:1->0 40:1->0 42:1->0 43:1->0 44:1->0 45:1->0 46:1->0 47:1->0 |
| disable | 0..49 (the start 0 .. the final 0) | 50 | 50 | E05-disable | 0 |

## t55xx: the points

| Rule | Point (place:behaviour) | The chip that is wrong there only | Result | Red | Rows that reach it | At the first FINAL | At fix 1 |
|---|---|---|---|---|---|---|---|
| T5 | pause/t55/write:-1 | plan t55: the chip's own pause behind write: 749 periods where 750 (one less) | T11-wr-rd | tim | 1 | T11-wr-rd | T11-wr-rd |
| T5 | pause/t55/write:+1 | plan t55: the chip's own pause behind write: 751 periods where 750 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55/write:narrow | plan t55: the chip's own pause behind write: 238 periods where 750 (the top bit of the count lost: a counter or field one bit narrower) | T11-wr-rd | tim | 1 | T11-wr-rd | T11-wr-rd |
| T5 | pause/t55/pwrite:-1 | plan t55: the chip's own pause behind pwrite: 749 periods where 750 (one less) | T21-pwr-q | tim | 1 | no row | T21-pwr-q |
| T5 | pause/t55/pwrite:+1 | plan t55: the chip's own pause behind pwrite: 751 periods where 750 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55/pwrite:narrow | plan t55: the chip's own pause behind pwrite: 238 periods where 750 (the top bit of the count lost: a counter or field one bit narrower) | T21-pwr-q | tim | 1 | no row | T21-pwr-q |
| T5 | pause/t55/aor:-1 | plan t55: the chip's own pause behind aor: 64 periods where 65 (one less) | T20-aor-prd-rd | seq,set | 1 | no row | T20-aor-prd-rd |
| T5 | pause/t55/aor:+1 | plan t55: the chip's own pause behind aor: 66 periods where 65 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55/aor:narrow | plan t55: the chip's own pause behind aor: 1 periods where 65 (the top bit of the count lost: a counter or field one bit narrower) | T20-aor-prd-rd | seq,set,tim | 1 | no row | T20-aor-prd-rd |
| T5 | pause/t55/pread:-1 | plan t55: the chip's own pause behind pread: 64 periods where 65 (one less) | T20-aor-prd-rd | seq,set | 1 | no row | T20-aor-prd-rd |
| T5 | pause/t55/pread:+1 | plan t55: the chip's own pause behind pread: 66 periods where 65 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55/pread:narrow | plan t55: the chip's own pause behind pread: 1 periods where 65 (the top bit of the count lost: a counter or field one bit narrower) | T20-aor-prd-rd | seq,set,tim | 1 | no row | T20-aor-prd-rd |
| T5 | pause/t55/read:-1 | plan t55: the chip's own pause behind read: 64 periods where 65 (one less) | T20-aor-prd-rd | seq,set | 1 | no row | T20-aor-prd-rd |
| T5 | pause/t55/read:+1 | plan t55: the chip's own pause behind read: 66 periods where 65 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55/read:narrow | plan t55: the chip's own pause behind read: 1 periods where 65 (the top bit of the count lost: a counter or field one bit narrower) | T20-aor-prd-rd | seq,set,tim | 1 | no row | T20-aor-prd-rd |
| T5 | pause/t55/page:-1 | plan t55: the chip's own pause behind page: 64 periods where 65 (one less) | T09-pages | seq,set | 3 | T09-pages | T09-pages |
| T5 | pause/t55/page:+1 | plan t55: the chip's own pause behind page: 66 periods where 65 (one more) | equivalent (searched 7 rows) | - | 3 | - | - |
| T5 | pause/t55/page:narrow | plan t55: the chip's own pause behind page: 1 periods where 65 (the top bit of the count lost: a counter or field one bit narrower) | T09-pages | seq,set,tim | 3 | T09-pages | T09-pages |
| T5 | pause/t55/reset:-1 | plan t55: the chip's own pause behind reset: 374 periods where 375 (one less) | T10-reset | tim | 1 | T10-reset | T10-reset |
| T5 | pause/t55/reset:+1 | plan t55: the chip's own pause behind reset: 376 periods where 375 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55/reset:narrow | plan t55: the chip's own pause behind reset: 119 periods where 375 (the top bit of the count lost: a counter or field one bit narrower) | T10-reset | tim | 1 | T10-reset | T10-reset |
| 1.6 | nmax/t55:-1 | plan t55: the bit count of the longest command: 69 bits where 70 (one less) | T04-pwrite | seq | 3 | T04-pwrite | T04-pwrite |
| 1.6 | nmax/t55:+1 | plan t55: the bit count of the longest command: 71 bits where 70 (one more) | T04-pwrite | seq | 3 | T04-pwrite | T04-pwrite |
| 1.6 | nmax/t55:narrow | plan t55: the bit count of the longest command: 6 bits where 70 (the top bit of the count lost: a counter or field one bit narrower) | T04-pwrite | seq | 3 | T04-pwrite | T04-pwrite |
| T1 | pu/t55:-1 | plan t55: the field on before the first command: 374 periods where 375 (one less) | NOT SHOWABLE on this bench (the power-up constant, above); the model chip: red on T01-write | tim | 15 | T01-write | T01-write |
| T1 | pu/t55:+1 | plan t55: the field on before the first command: 376 periods where 375 (one more) | NOT SHOWABLE on this bench (the power-up constant, above); the model chip: equivalent | - | 15 | - | - |
| T1 | pu/t55:narrow | plan t55: the field on before the first command: 119 periods where 375 (the top bit of the count lost: a counter or field one bit narrower) | NOT SHOWABLE on this bench (the power-up constant, above); the model chip: red on T01-write | tim | 15 | T01-write | T01-write |
| C1 | c1/t55:high-27 | plan t55: one half period of the carrier: one high time -27 ns | T01-write | car | 15 | T01-write | T01-write |
| C1 | c1/t55:high+27 | plan t55: one half period of the carrier: one high time +27 ns | T01-write | car | 15 | T01-write | T01-write |
| C1 | c1/t55:low-27 | plan t55: one half period of the carrier: one low time -27 ns | T01-write | car | 15 | T01-write | T01-write |
| C1 | c1/t55:low+27 | plan t55: one half period of the carrier: one low time +27 ns | T01-write | car | 15 | T01-write | T01-write |
| C3 | c3/t55:late | plan t55: the field at the start of a run: it comes on only behind the first push | T01-write | car,tim | 15 | T01-write | T01-write |
| C3 | c3/t55:high0 | plan t55: the field at the start of a run: COIL is high at edge 0 | T01-write | car | 15 | T01-write | T01-write |
| T2 | first/t55/first:-1 | plan t55: the start gap of a command behind power-up: 14 periods where 15 (one less) | T01-write | set | 15 | T01-write | T01-write |
| T2 | first/t55/first:+1 | plan t55: the start gap of a command behind power-up: 16 periods where 15 (one more) | T01-write | set | 15 | T01-write | T01-write |
| T2 | first/t55/first:narrow | plan t55: the start gap of a command behind power-up: 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T01-write | set,tim | 15 | T01-write | T01-write |
| T2 | first/t55/queued:-1 | plan t55: the start gap of a command behind a queued pause: 14 periods where 15 (one less) | T09-pages | set | 5 | T09-pages | T09-pages |
| T2 | first/t55/queued:+1 | plan t55: the start gap of a command behind a queued pause: 16 periods where 15 (one more) | T09-pages | set | 5 | T09-pages | T09-pages |
| T2 | first/t55/queued:narrow | plan t55: the start gap of a command behind a queued pause: 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T09-pages | set,tim | 5 | T09-pages | T09-pages |
| T2 | first/t55/spaced:-1 | plan t55: the start gap of a command behind a spaced pause: 14 periods where 15 (one less) | T12-wr-wr | set | 1 | T12-wr-wr | T12-wr-wr |
| T2 | first/t55/spaced:+1 | plan t55: the start gap of a command behind a spaced pause: 16 periods where 15 (one more) | T12-wr-wr | set | 1 | T12-wr-wr | T12-wr-wr |
| T2 | first/t55/spaced:narrow | plan t55: the start gap of a command behind a spaced pause: 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T12-wr-wr | set,tim | 1 | T12-wr-wr | T12-wr-wr |
| T2 | first/t55/kind/write:-1 | plan t55: the start gap of a command write (a path of its own for that command, with its own constant): 14 periods where 15 (one less) | T01-write | set | 5 | T01-write | T01-write |
| T2 | first/t55/kind/write:+1 | plan t55: the start gap of a command write (a path of its own for that command, with its own constant): 16 periods where 15 (one more) | T01-write | set | 5 | T01-write | T01-write |
| T2 | first/t55/kind/write:narrow | plan t55: the start gap of a command write (a path of its own for that command, with its own constant): 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T01-write | set,tim | 5 | T01-write | T01-write |
| T2 | first/t55/kind/pwrite:-1 | plan t55: the start gap of a command pwrite (a path of its own for that command, with its own constant): 14 periods where 15 (one less) | T04-pwrite | set | 3 | T04-pwrite | T04-pwrite |
| T2 | first/t55/kind/pwrite:+1 | plan t55: the start gap of a command pwrite (a path of its own for that command, with its own constant): 16 periods where 15 (one more) | T04-pwrite | set | 3 | T04-pwrite | T04-pwrite |
| T2 | first/t55/kind/pwrite:narrow | plan t55: the start gap of a command pwrite (a path of its own for that command, with its own constant): 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T04-pwrite | set,tim | 3 | T04-pwrite | T04-pwrite |
| T2 | first/t55/kind/aor:-1 | plan t55: the start gap of a command aor (a path of its own for that command, with its own constant): 14 periods where 15 (one less) | T08-aor | set | 2 | T08-aor | T08-aor |
| T2 | first/t55/kind/aor:+1 | plan t55: the start gap of a command aor (a path of its own for that command, with its own constant): 16 periods where 15 (one more) | T08-aor | set | 2 | T08-aor | T08-aor |
| T2 | first/t55/kind/aor:narrow | plan t55: the start gap of a command aor (a path of its own for that command, with its own constant): 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T08-aor | set,tim | 2 | T08-aor | T08-aor |
| T2 | first/t55/kind/read:-1 | plan t55: the start gap of a command read (a path of its own for that command, with its own constant): 14 periods where 15 (one less) | T06-read | set | 5 | T06-read | T06-read |
| T2 | first/t55/kind/read:+1 | plan t55: the start gap of a command read (a path of its own for that command, with its own constant): 16 periods where 15 (one more) | T06-read | set | 5 | T06-read | T06-read |
| T2 | first/t55/kind/read:narrow | plan t55: the start gap of a command read (a path of its own for that command, with its own constant): 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T06-read | set,tim | 5 | T06-read | T06-read |
| T2 | first/t55/kind/pread:-1 | plan t55: the start gap of a command pread (a path of its own for that command, with its own constant): 14 periods where 15 (one less) | T07-pread | set | 2 | T07-pread | T07-pread |
| T2 | first/t55/kind/pread:+1 | plan t55: the start gap of a command pread (a path of its own for that command, with its own constant): 16 periods where 15 (one more) | T07-pread | set | 2 | T07-pread | T07-pread |
| T2 | first/t55/kind/pread:narrow | plan t55: the start gap of a command pread (a path of its own for that command, with its own constant): 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T07-pread | set,tim | 2 | T07-pread | T07-pread |
| T2 | first/t55/kind/page:-1 | plan t55: the start gap of a command page (a path of its own for that command, with its own constant): 14 periods where 15 (one less) | T09-pages | set | 3 | T09-pages | T09-pages |
| T2 | first/t55/kind/page:+1 | plan t55: the start gap of a command page (a path of its own for that command, with its own constant): 16 periods where 15 (one more) | T09-pages | set | 3 | T09-pages | T09-pages |
| T2 | first/t55/kind/page:narrow | plan t55: the start gap of a command page (a path of its own for that command, with its own constant): 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T09-pages | set,tim | 3 | T09-pages | T09-pages |
| T2 | first/t55/kind/reset:-1 | plan t55: the start gap of a command reset (a path of its own for that command, with its own constant): 14 periods where 15 (one less) | T10-reset | set | 2 | T10-reset | T10-reset |
| T2 | first/t55/kind/reset:+1 | plan t55: the start gap of a command reset (a path of its own for that command, with its own constant): 16 periods where 15 (one more) | T10-reset | set | 2 | T10-reset | T10-reset |
| T2 | first/t55/kind/reset:narrow | plan t55: the start gap of a command reset (a path of its own for that command, with its own constant): 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T10-reset | set,tim | 2 | T10-reset | T10-reset |
| T2 | first/t55/pos/2:-1 | plan t55: the start gap of the second command of a run: 14 periods where 15 (one less) | T09-pages | set | 6 | T09-pages | T09-pages |
| T2 | first/t55/pos/2:+1 | plan t55: the start gap of the second command of a run: 16 periods where 15 (one more) | T09-pages | set | 6 | T09-pages | T09-pages |
| T2 | first/t55/pos/2:narrow | plan t55: the start gap of the second command of a run: 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T09-pages | set,tim | 6 | T09-pages | T09-pages |
| T2 | first/t55/pos/3:-1 | plan t55: the start gap of the third command of a run: 14 periods where 15 (one less) | T20-aor-prd-rd | set | 2 | no row | T20-aor-prd-rd |
| T2 | first/t55/pos/3:+1 | plan t55: the start gap of the third command of a run: 16 periods where 15 (one more) | T20-aor-prd-rd | set | 2 | no row | T20-aor-prd-rd |
| T2 | first/t55/pos/3:narrow | plan t55: the start gap of the third command of a run: 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T20-aor-prd-rd | set,tim | 2 | no row | T20-aor-prd-rd |
| T2 | first/t55/pos/4:-1 | plan t55: the start gap of the fourth command of a run: 14 periods where 15 (one less) | T20-aor-prd-rd | set | 1 | no row | T20-aor-prd-rd |
| T2 | first/t55/pos/4:+1 | plan t55: the start gap of the fourth command of a run: 16 periods where 15 (one more) | T20-aor-prd-rd | set | 1 | no row | T20-aor-prd-rd |
| T2 | first/t55/pos/4:narrow | plan t55: the start gap of the fourth command of a run: 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T20-aor-prd-rd | set,tim | 1 | no row | T20-aor-prd-rd |
| T2 | first/t55/pos/5:-1 | plan t55: the start gap of the fifth command of a run: 14 periods where 15 (one less) | T20-aor-prd-rd | set | 1 | no row | T20-aor-prd-rd |
| T2 | first/t55/pos/5:+1 | plan t55: the start gap of the fifth command of a run: 16 periods where 15 (one more) | T20-aor-prd-rd | set | 1 | no row | T20-aor-prd-rd |
| T2 | first/t55/pos/5:narrow | plan t55: the start gap of the fifth command of a run: 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T20-aor-prd-rd | set,tim | 1 | no row | T20-aor-prd-rd |
| T4 | wgap/t55/0:-1 | plan t55: a write gap behind a 0: 9 periods where 10 (one less) | T01-write | set | 14 | T01-write | T01-write |
| T4 | wgap/t55/0:+1 | plan t55: a write gap behind a 0: 11 periods where 10 (one more) | T01-write | set | 14 | T01-write | T01-write |
| T4 | wgap/t55/0:narrow | plan t55: a write gap behind a 0: 2 periods where 10 (the top bit of the count lost: a counter or field one bit narrower) | T01-write | set,tim | 14 | T01-write | T01-write |
| T4 | wgap/t55/1:-1 | plan t55: a write gap behind a 1: 9 periods where 10 (one less) | T01-write | set | 15 | T01-write | T01-write |
| T4 | wgap/t55/1:+1 | plan t55: a write gap behind a 1: 11 periods where 10 (one more) | T01-write | set | 15 | T01-write | T01-write |
| T4 | wgap/t55/1:narrow | plan t55: a write gap behind a 1: 2 periods where 10 (the top bit of the count lost: a counter or field one bit narrower) | T01-write | set,tim | 15 | T01-write | T01-write |
| T4 | wgap/t55/last:-1 | plan t55: a write gap behind the last bit: 9 periods where 10 (one less) | T01-write | set | 15 | T01-write | T01-write |
| T4 | wgap/t55/last:+1 | plan t55: a write gap behind the last bit: 11 periods where 10 (one more) | T01-write | set | 15 | T01-write | T01-write |
| T4 | wgap/t55/last:narrow | plan t55: a write gap behind the last bit: 2 periods where 10 (the top bit of the count lost: a counter or field one bit narrower) | T01-write | set,tim | 15 | T01-write | T01-write |
| T3 | dbit/t55/d0/first:-1 | plan t55: the field on for a 0 as the first bit behind the start gap: 23 periods where 24 (one less) | T10-reset | set | 2 | T10-reset | T10-reset |
| T3 | dbit/t55/d0/first:+1 | plan t55: the field on for a 0 as the first bit behind the start gap: 25 periods where 24 (one more) | T10-reset | set | 2 | T10-reset | T10-reset |
| T3 | dbit/t55/d0/first:narrow | plan t55: the field on for a 0 as the first bit behind the start gap: 8 periods where 24 (the top bit of the count lost: a counter or field one bit narrower) | T10-reset | seq,tim | 2 | T10-reset | T10-reset |
| T3 | dbit/t55/d0/later:-1 | plan t55: the field on for a 0 as the bit behind a write gap: 23 periods where 24 (one less) | T01-write | set | 15 | T01-write | T01-write |
| T3 | dbit/t55/d0/later:+1 | plan t55: the field on for a 0 as the bit behind a write gap: 25 periods where 24 (one more) | T01-write | set | 15 | T01-write | T01-write |
| T3 | dbit/t55/d0/later:narrow | plan t55: the field on for a 0 as the bit behind a write gap: 8 periods where 24 (the top bit of the count lost: a counter or field one bit narrower) | T01-write | seq,tim | 15 | T01-write | T01-write |
| T3 | dbit/t55/d1/first:-1 | plan t55: the field on for a 1 as the first bit behind the start gap: 55 periods where 56 (one less) | T01-write | set | 15 | T01-write | T01-write |
| T3 | dbit/t55/d1/first:+1 | plan t55: the field on for a 1 as the first bit behind the start gap: 57 periods where 56 (one more) | T01-write | set | 15 | T01-write | T01-write |
| T3 | dbit/t55/d1/first:narrow | plan t55: the field on for a 1 as the first bit behind the start gap: 24 periods where 56 (the top bit of the count lost: a counter or field one bit narrower) | T01-write | seq | 15 | T01-write | T01-write |
| T3 | dbit/t55/d1/later:-1 | plan t55: the field on for a 1 as the bit behind a write gap: 55 periods where 56 (one less) | T01-write | set | 15 | T01-write | T01-write |
| T3 | dbit/t55/d1/later:+1 | plan t55: the field on for a 1 as the bit behind a write gap: 57 periods where 56 (one more) | T01-write | set | 15 | T01-write | T01-write |
| T3 | dbit/t55/d1/later:narrow | plan t55: the field on for a 1 as the bit behind a write gap: 24 periods where 56 (the top bit of the count lost: a counter or field one bit narrower) | T01-write | seq | 15 | T01-write | T01-write |
| T5 | pause/t55min/write:-1 | plan t55min: the chip's own pause behind write: 749 periods where 750 (one less) | T30-min-chain | tim | 1 | no row | no row |
| T5 | pause/t55min/write:+1 | plan t55min: the chip's own pause behind write: 751 periods where 750 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55min/write:narrow | plan t55min: the chip's own pause behind write: 238 periods where 750 (the top bit of the count lost: a counter or field one bit narrower) | T30-min-chain | tim | 1 | no row | no row |
| T5 | pause/t55min/pwrite:-1 | plan t55min: the chip's own pause behind pwrite: 749 periods where 750 (one less) | T22-min-pwr | tim | 1 | no row | T22-min-pwr |
| T5 | pause/t55min/pwrite:+1 | plan t55min: the chip's own pause behind pwrite: 751 periods where 750 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55min/pwrite:narrow | plan t55min: the chip's own pause behind pwrite: 238 periods where 750 (the top bit of the count lost: a counter or field one bit narrower) | T22-min-pwr | tim | 1 | no row | T22-min-pwr |
| T5 | pause/t55min/aor:-1 | plan t55min: the chip's own pause behind aor: 64 periods where 65 (one less) | T30-min-chain | seq,set,tim | 1 | no row | no row |
| T5 | pause/t55min/aor:+1 | plan t55min: the chip's own pause behind aor: 66 periods where 65 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55min/aor:narrow | plan t55min: the chip's own pause behind aor: 1 periods where 65 (the top bit of the count lost: a counter or field one bit narrower) | T30-min-chain | seq,tim | 1 | no row | no row |
| T5 | pause/t55min/pread:-1 | plan t55min: the chip's own pause behind pread: 64 periods where 65 (one less) | T14-min-q | seq,set | 1 | T14-min-q | T14-min-q |
| T5 | pause/t55min/pread:+1 | plan t55min: the chip's own pause behind pread: 66 periods where 65 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55min/pread:narrow | plan t55min: the chip's own pause behind pread: 1 periods where 65 (the top bit of the count lost: a counter or field one bit narrower) | T14-min-q | seq,tim | 1 | T14-min-q | T14-min-q |
| T5 | pause/t55min/read:-1 | plan t55min: the chip's own pause behind read: 64 periods where 65 (one less) | T30-min-chain | seq,set | 1 | no row | no row |
| T5 | pause/t55min/read:+1 | plan t55min: the chip's own pause behind read: 66 periods where 65 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55min/read:narrow | plan t55min: the chip's own pause behind read: 1 periods where 65 (the top bit of the count lost: a counter or field one bit narrower) | T30-min-chain | seq,tim | 1 | no row | no row |
| T5 | pause/t55min/page:-1 | plan t55min: the chip's own pause behind page: 64 periods where 65 (one less) | T30-min-chain | seq,set | 1 | no row | no row |
| T5 | pause/t55min/page:+1 | plan t55min: the chip's own pause behind page: 66 periods where 65 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55min/page:narrow | plan t55min: the chip's own pause behind page: 1 periods where 65 (the top bit of the count lost: a counter or field one bit narrower) | T30-min-chain | seq,tim | 1 | no row | no row |
| T5 | pause/t55min/reset:-1 | plan t55min: the chip's own pause behind reset: 374 periods where 375 (one less) | T22-min-pwr | tim | 1 | no row | T22-min-pwr |
| T5 | pause/t55min/reset:+1 | plan t55min: the chip's own pause behind reset: 376 periods where 375 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55min/reset:narrow | plan t55min: the chip's own pause behind reset: 119 periods where 375 (the top bit of the count lost: a counter or field one bit narrower) | T22-min-pwr | tim | 1 | no row | T22-min-pwr |
| T5 | pmax/t55min:-1 | plan t55min: the largest pause the plan can be asked, behind any command that has it: 749 periods where 750 (one less) | T22-min-pwr | tim | 2 | no row | T22-min-pwr |
| T5 | pmax/t55min:+1 | plan t55min: the largest pause the plan can be asked, behind any command that has it: 751 periods where 750 (one more) | equivalent (searched 14 rows) | - | 2 | - | - |
| T5 | pmax/t55min:narrow | plan t55min: the largest pause the plan can be asked, behind any command that has it: 238 periods where 750 (the top bit of the count lost: a counter or field one bit narrower) | T22-min-pwr | tim | 2 | no row | T22-min-pwr |
| 1.6 | nmax/t55min:-1 | plan t55min: the bit count of the longest command: 69 bits where 70 (one less) | T22-min-pwr | seq | 1 | no row | T22-min-pwr |
| 1.6 | nmax/t55min:+1 | plan t55min: the bit count of the longest command: 71 bits where 70 (one more) | T22-min-pwr | seq | 1 | no row | T22-min-pwr |
| 1.6 | nmax/t55min:narrow | plan t55min: the bit count of the longest command: 6 bits where 70 (the top bit of the count lost: a counter or field one bit narrower) | T22-min-pwr | seq | 1 | no row | T22-min-pwr |
| T1 | pu/t55min:-1 | plan t55min: the field on before the first command: 374 periods where 375 (one less) | NOT SHOWABLE on this bench (the power-up constant, above); the model chip: red on T13-min | tim | 5 | T13-min | T13-min |
| T1 | pu/t55min:+1 | plan t55min: the field on before the first command: 376 periods where 375 (one more) | NOT SHOWABLE on this bench (the power-up constant, above); the model chip: equivalent | - | 5 | - | - |
| T1 | pu/t55min:narrow | plan t55min: the field on before the first command: 119 periods where 375 (the top bit of the count lost: a counter or field one bit narrower) | NOT SHOWABLE on this bench (the power-up constant, above); the model chip: red on T13-min | tim | 5 | T13-min | T13-min |
| C1 | c1/t55min:high-27 | plan t55min: one half period of the carrier: one high time -27 ns | T13-min | car | 5 | T13-min | T13-min |
| C1 | c1/t55min:high+27 | plan t55min: one half period of the carrier: one high time +27 ns | T13-min | car | 5 | T13-min | T13-min |
| C1 | c1/t55min:low-27 | plan t55min: one half period of the carrier: one low time -27 ns | T13-min | car | 5 | T13-min | T13-min |
| C1 | c1/t55min:low+27 | plan t55min: one half period of the carrier: one low time +27 ns | T13-min | car | 5 | T13-min | T13-min |
| C3 | c3/t55min:late | plan t55min: the field at the start of a run: it comes on only behind the first push | T13-min | car,tim | 5 | T13-min | T13-min |
| C3 | c3/t55min:high0 | plan t55min: the field at the start of a run: COIL is high at edge 0 | T13-min | car | 5 | T13-min | T13-min |
| T2 | first/t55min/first:-1 | plan t55min: the start gap of a command behind power-up: 7 periods where 8 (one less) | T13-min | set,tim | 5 | T13-min | T13-min |
| T2 | first/t55min/first:+1 | plan t55min: the start gap of a command behind power-up: 9 periods where 8 (one more) | T13-min | set | 5 | T13-min | T13-min |
| T2 | first/t55min/first:narrow | plan t55min: the start gap of a command behind power-up: 0 periods where 8 (the top bit of the count lost: a counter or field one bit narrower) | T13-min | seq | 5 | T13-min | T13-min |
| T2 | first/t55min/queued:-1 | plan t55min: the start gap of a command behind a queued pause: 7 periods where 8 (one less) | T14-min-q | set,tim | 3 | T14-min-q | T14-min-q |
| T2 | first/t55min/queued:+1 | plan t55min: the start gap of a command behind a queued pause: 9 periods where 8 (one more) | T14-min-q | set | 3 | T14-min-q | T14-min-q |
| T2 | first/t55min/queued:narrow | plan t55min: the start gap of a command behind a queued pause: 0 periods where 8 (the top bit of the count lost: a counter or field one bit narrower) | T14-min-q | seq | 3 | T14-min-q | T14-min-q |
| T2 | first/t55min/spaced:-1 | plan t55min: the start gap of a command behind a spaced pause: 7 periods where 8 (one less) | T22-min-pwr | set,tim | 1 | no row | T22-min-pwr |
| T2 | first/t55min/spaced:+1 | plan t55min: the start gap of a command behind a spaced pause: 9 periods where 8 (one more) | T22-min-pwr | set | 1 | no row | T22-min-pwr |
| T2 | first/t55min/spaced:narrow | plan t55min: the start gap of a command behind a spaced pause: 0 periods where 8 (the top bit of the count lost: a counter or field one bit narrower) | T22-min-pwr | seq | 1 | no row | T22-min-pwr |
| T2 | first/t55min/kind/write:-1 | plan t55min: the start gap of a command write (a path of its own for that command, with its own constant): 7 periods where 8 (one less) | T13-min | set,tim | 2 | T13-min | T13-min |
| T2 | first/t55min/kind/write:+1 | plan t55min: the start gap of a command write (a path of its own for that command, with its own constant): 9 periods where 8 (one more) | T13-min | set | 2 | T13-min | T13-min |
| T2 | first/t55min/kind/write:narrow | plan t55min: the start gap of a command write (a path of its own for that command, with its own constant): 0 periods where 8 (the top bit of the count lost: a counter or field one bit narrower) | T13-min | seq | 2 | T13-min | T13-min |
| T2 | first/t55min/kind/pwrite:-1 | plan t55min: the start gap of a command pwrite (a path of its own for that command, with its own constant): 7 periods where 8 (one less) | T22-min-pwr | set,tim | 1 | no row | T22-min-pwr |
| T2 | first/t55min/kind/pwrite:+1 | plan t55min: the start gap of a command pwrite (a path of its own for that command, with its own constant): 9 periods where 8 (one more) | T22-min-pwr | set | 1 | no row | T22-min-pwr |
| T2 | first/t55min/kind/pwrite:narrow | plan t55min: the start gap of a command pwrite (a path of its own for that command, with its own constant): 0 periods where 8 (the top bit of the count lost: a counter or field one bit narrower) | T22-min-pwr | seq | 1 | no row | T22-min-pwr |
| T2 | first/t55min/kind/aor:-1 | plan t55min: the start gap of a command aor (a path of its own for that command, with its own constant): 7 periods where 8 (one less) | T30-min-chain | set,tim | 1 | no row | no row |
| T2 | first/t55min/kind/aor:+1 | plan t55min: the start gap of a command aor (a path of its own for that command, with its own constant): 9 periods where 8 (one more) | T30-min-chain | set | 1 | no row | no row |
| T2 | first/t55min/kind/aor:narrow | plan t55min: the start gap of a command aor (a path of its own for that command, with its own constant): 0 periods where 8 (the top bit of the count lost: a counter or field one bit narrower) | T30-min-chain | seq | 1 | no row | no row |
| T2 | first/t55min/kind/read:-1 | plan t55min: the start gap of a command read (a path of its own for that command, with its own constant): 7 periods where 8 (one less) | T29-min-rd | set,tim | 2 | no row | no row |
| T2 | first/t55min/kind/read:+1 | plan t55min: the start gap of a command read (a path of its own for that command, with its own constant): 9 periods where 8 (one more) | T29-min-rd | set | 2 | no row | no row |
| T2 | first/t55min/kind/read:narrow | plan t55min: the start gap of a command read (a path of its own for that command, with its own constant): 0 periods where 8 (the top bit of the count lost: a counter or field one bit narrower) | T29-min-rd | seq | 2 | no row | no row |
| T2 | first/t55min/kind/pread:-1 | plan t55min: the start gap of a command pread (a path of its own for that command, with its own constant): 7 periods where 8 (one less) | T14-min-q | set,tim | 1 | T14-min-q | T14-min-q |
| T2 | first/t55min/kind/pread:+1 | plan t55min: the start gap of a command pread (a path of its own for that command, with its own constant): 9 periods where 8 (one more) | T14-min-q | set | 1 | T14-min-q | T14-min-q |
| T2 | first/t55min/kind/pread:narrow | plan t55min: the start gap of a command pread (a path of its own for that command, with its own constant): 0 periods where 8 (the top bit of the count lost: a counter or field one bit narrower) | T14-min-q | seq | 1 | T14-min-q | T14-min-q |
| T2 | first/t55min/kind/page:-1 | plan t55min: the start gap of a command page (a path of its own for that command, with its own constant): 7 periods where 8 (one less) | T14-min-q | set,tim | 3 | T14-min-q | T14-min-q |
| T2 | first/t55min/kind/page:+1 | plan t55min: the start gap of a command page (a path of its own for that command, with its own constant): 9 periods where 8 (one more) | T14-min-q | set | 3 | T14-min-q | T14-min-q |
| T2 | first/t55min/kind/page:narrow | plan t55min: the start gap of a command page (a path of its own for that command, with its own constant): 0 periods where 8 (the top bit of the count lost: a counter or field one bit narrower) | T14-min-q | seq | 3 | T14-min-q | T14-min-q |
| T2 | first/t55min/kind/reset:-1 | plan t55min: the start gap of a command reset (a path of its own for that command, with its own constant): 7 periods where 8 (one less) | T22-min-pwr | set,tim | 1 | no row | T22-min-pwr |
| T2 | first/t55min/kind/reset:+1 | plan t55min: the start gap of a command reset (a path of its own for that command, with its own constant): 9 periods where 8 (one more) | T22-min-pwr | set | 1 | no row | T22-min-pwr |
| T2 | first/t55min/kind/reset:narrow | plan t55min: the start gap of a command reset (a path of its own for that command, with its own constant): 0 periods where 8 (the top bit of the count lost: a counter or field one bit narrower) | T22-min-pwr | seq | 1 | no row | T22-min-pwr |
| T2 | first/t55min/pos/2:-1 | plan t55min: the start gap of the second command of a run: 7 periods where 8 (one less) | T14-min-q | set,tim | 3 | T14-min-q | T14-min-q |
| T2 | first/t55min/pos/2:+1 | plan t55min: the start gap of the second command of a run: 9 periods where 8 (one more) | T14-min-q | set | 3 | T14-min-q | T14-min-q |
| T2 | first/t55min/pos/2:narrow | plan t55min: the start gap of the second command of a run: 0 periods where 8 (the top bit of the count lost: a counter or field one bit narrower) | T14-min-q | seq | 3 | T14-min-q | T14-min-q |
| T2 | first/t55min/pos/3:-1 | plan t55min: the start gap of the third command of a run: 7 periods where 8 (one less) | T22-min-pwr | set,tim | 2 | no row | T22-min-pwr |
| T2 | first/t55min/pos/3:+1 | plan t55min: the start gap of the third command of a run: 9 periods where 8 (one more) | T22-min-pwr | set | 2 | no row | T22-min-pwr |
| T2 | first/t55min/pos/3:narrow | plan t55min: the start gap of the third command of a run: 0 periods where 8 (the top bit of the count lost: a counter or field one bit narrower) | T22-min-pwr | seq | 2 | no row | T22-min-pwr |
| T2 | first/t55min/pos/4:-1 | plan t55min: the start gap of the fourth command of a run: 7 periods where 8 (one less) | T22-min-pwr | set,tim | 2 | no row | T22-min-pwr |
| T2 | first/t55min/pos/4:+1 | plan t55min: the start gap of the fourth command of a run: 9 periods where 8 (one more) | T22-min-pwr | set | 2 | no row | T22-min-pwr |
| T2 | first/t55min/pos/4:narrow | plan t55min: the start gap of the fourth command of a run: 0 periods where 8 (the top bit of the count lost: a counter or field one bit narrower) | T22-min-pwr | seq | 2 | no row | T22-min-pwr |
| T2 | first/t55min/pos/5:-1 | plan t55min: the start gap of the fifth command of a run: 7 periods where 8 (one less) | T30-min-chain | set,tim | 1 | no row | no row |
| T2 | first/t55min/pos/5:+1 | plan t55min: the start gap of the fifth command of a run: 9 periods where 8 (one more) | T30-min-chain | set | 1 | no row | no row |
| T2 | first/t55min/pos/5:narrow | plan t55min: the start gap of the fifth command of a run: 0 periods where 8 (the top bit of the count lost: a counter or field one bit narrower) | T30-min-chain | seq | 1 | no row | no row |
| T4 | wgap/t55min/0:-1 | plan t55min: a write gap behind a 0: 7 periods where 8 (one less) | T13-min | set,tim | 5 | T13-min | T13-min |
| T4 | wgap/t55min/0:+1 | plan t55min: a write gap behind a 0: 9 periods where 8 (one more) | T13-min | set | 5 | T13-min | T13-min |
| T4 | wgap/t55min/0:narrow | plan t55min: a write gap behind a 0: 0 periods where 8 (the top bit of the count lost: a counter or field one bit narrower) | T13-min | seq,set | 5 | T13-min | T13-min |
| T4 | wgap/t55min/1:-1 | plan t55min: a write gap behind a 1: 7 periods where 8 (one less) | T13-min | set,tim | 5 | T13-min | T13-min |
| T4 | wgap/t55min/1:+1 | plan t55min: a write gap behind a 1: 9 periods where 8 (one more) | T13-min | set | 5 | T13-min | T13-min |
| T4 | wgap/t55min/1:narrow | plan t55min: a write gap behind a 1: 0 periods where 8 (the top bit of the count lost: a counter or field one bit narrower) | T13-min | seq,set | 5 | T13-min | T13-min |
| T4 | wgap/t55min/last:-1 | plan t55min: a write gap behind the last bit: 7 periods where 8 (one less) | T13-min | set,tim | 5 | T13-min | T13-min |
| T4 | wgap/t55min/last:+1 | plan t55min: a write gap behind the last bit: 9 periods where 8 (one more) | T13-min | set | 5 | T13-min | T13-min |
| T4 | wgap/t55min/last:narrow | plan t55min: a write gap behind the last bit: 0 periods where 8 (the top bit of the count lost: a counter or field one bit narrower) | T13-min | seq | 5 | T13-min | T13-min |
| T3 | dbit/t55min/d0/first:-1 | plan t55min: the field on for a 0 as the first bit behind the start gap: 15 periods where 16 (one less) | T22-min-pwr | seq,tim | 1 | no row | T22-min-pwr |
| T3 | dbit/t55min/d0/first:+1 | plan t55min: the field on for a 0 as the first bit behind the start gap: 17 periods where 16 (one more) | T22-min-pwr | set | 1 | no row | T22-min-pwr |
| T3 | dbit/t55min/d0/first:narrow | plan t55min: the field on for a 0 as the first bit behind the start gap: 0 periods where 16 (the top bit of the count lost: a counter or field one bit narrower) | T22-min-pwr | seq,set | 1 | no row | T22-min-pwr |
| T3 | dbit/t55min/d0/later:-1 | plan t55min: the field on for a 0 as the bit behind a write gap: 15 periods where 16 (one less) | T13-min | seq,tim | 5 | T13-min | T13-min |
| T3 | dbit/t55min/d0/later:+1 | plan t55min: the field on for a 0 as the bit behind a write gap: 17 periods where 16 (one more) | T13-min | set | 5 | T13-min | T13-min |
| T3 | dbit/t55min/d0/later:narrow | plan t55min: the field on for a 0 as the bit behind a write gap: 0 periods where 16 (the top bit of the count lost: a counter or field one bit narrower) | T13-min | seq,set | 5 | T13-min | T13-min |
| T3 | dbit/t55min/d1/first:-1 | plan t55min: the field on for a 1 as the first bit behind the start gap: 47 periods where 48 (one less) | T13-min | seq,tim | 5 | T13-min | T13-min |
| T3 | dbit/t55min/d1/first:+1 | plan t55min: the field on for a 1 as the first bit behind the start gap: 49 periods where 48 (one more) | T13-min | set | 5 | T13-min | T13-min |
| T3 | dbit/t55min/d1/first:narrow | plan t55min: the field on for a 1 as the first bit behind the start gap: 16 periods where 48 (the top bit of the count lost: a counter or field one bit narrower) | T13-min | seq | 5 | T13-min | T13-min |
| T3 | dbit/t55min/d1/later:-1 | plan t55min: the field on for a 1 as the bit behind a write gap: 47 periods where 48 (one less) | T13-min | seq,tim | 5 | T13-min | T13-min |
| T3 | dbit/t55min/d1/later:+1 | plan t55min: the field on for a 1 as the bit behind a write gap: 49 periods where 48 (one more) | T13-min | set | 5 | T13-min | T13-min |
| T3 | dbit/t55min/d1/later:narrow | plan t55min: the field on for a 1 as the bit behind a write gap: 16 periods where 48 (the top bit of the count lost: a counter or field one bit narrower) | T13-min | seq | 5 | T13-min | T13-min |
| T5 | pause/t55max/write:-1 | plan t55max: the chip's own pause behind write: 749 periods where 750 (one less) | UNCOVERED, reduced R1 | tim | 0 | no row | no row |
| T5 | pause/t55max/write:+1 | plan t55max: the chip's own pause behind write: 751 periods where 750 (one more) | equivalent (searched 7 rows) | - | 0 | - | - |
| T5 | pause/t55max/write:narrow | plan t55max: the chip's own pause behind write: 238 periods where 750 (the top bit of the count lost: a counter or field one bit narrower) | UNCOVERED, reduced R1 | tim | 0 | no row | no row |
| T5 | pause/t55max/pwrite:-1 | plan t55max: the chip's own pause behind pwrite: 749 periods where 750 (one less) | T23-max-pwr | tim | 1 | no row | T23-max-pwr |
| T5 | pause/t55max/pwrite:+1 | plan t55max: the chip's own pause behind pwrite: 751 periods where 750 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55max/pwrite:narrow | plan t55max: the chip's own pause behind pwrite: 238 periods where 750 (the top bit of the count lost: a counter or field one bit narrower) | T23-max-pwr | tim | 1 | no row | T23-max-pwr |
| T5 | pause/t55max/aor:-1 | plan t55max: the chip's own pause behind aor: 64 periods where 65 (one less) | T31-max-chain | seq,set,tim | 1 | no row | no row |
| T5 | pause/t55max/aor:+1 | plan t55max: the chip's own pause behind aor: 66 periods where 65 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55max/aor:narrow | plan t55max: the chip's own pause behind aor: 1 periods where 65 (the top bit of the count lost: a counter or field one bit narrower) | T31-max-chain | seq,set,tim | 1 | no row | no row |
| T5 | pause/t55max/pread:-1 | plan t55max: the chip's own pause behind pread: 64 periods where 65 (one less) | T31-max-chain | seq,set,tim | 1 | no row | no row |
| T5 | pause/t55max/pread:+1 | plan t55max: the chip's own pause behind pread: 66 periods where 65 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55max/pread:narrow | plan t55max: the chip's own pause behind pread: 1 periods where 65 (the top bit of the count lost: a counter or field one bit narrower) | T31-max-chain | seq,set,tim | 1 | no row | no row |
| T5 | pause/t55max/read:-1 | plan t55max: the chip's own pause behind read: 64 periods where 65 (one less) | T16-max-q | seq,set,tim | 1 | T16-max-q | T16-max-q |
| T5 | pause/t55max/read:+1 | plan t55max: the chip's own pause behind read: 66 periods where 65 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55max/read:narrow | plan t55max: the chip's own pause behind read: 1 periods where 65 (the top bit of the count lost: a counter or field one bit narrower) | T16-max-q | seq,set,tim | 1 | T16-max-q | T16-max-q |
| T5 | pause/t55max/page:-1 | plan t55max: the chip's own pause behind page: 64 periods where 65 (one less) | T31-max-chain | seq,set,tim | 1 | no row | no row |
| T5 | pause/t55max/page:+1 | plan t55max: the chip's own pause behind page: 66 periods where 65 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55max/page:narrow | plan t55max: the chip's own pause behind page: 1 periods where 65 (the top bit of the count lost: a counter or field one bit narrower) | T31-max-chain | seq,set,tim | 1 | no row | no row |
| T5 | pause/t55max/reset:-1 | plan t55max: the chip's own pause behind reset: 374 periods where 375 (one less) | T31-max-chain | tim | 1 | no row | no row |
| T5 | pause/t55max/reset:+1 | plan t55max: the chip's own pause behind reset: 376 periods where 375 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55max/reset:narrow | plan t55max: the chip's own pause behind reset: 119 periods where 375 (the top bit of the count lost: a counter or field one bit narrower) | T31-max-chain | tim | 1 | no row | no row |
| T5 | pmax/t55max:-1 | plan t55max: the largest pause the plan can be asked, behind any command that has it: 749 periods where 750 (one less) | T23-max-pwr | tim | 1 | no row | T23-max-pwr |
| T5 | pmax/t55max:+1 | plan t55max: the largest pause the plan can be asked, behind any command that has it: 751 periods where 750 (one more) | equivalent (searched 14 rows) | - | 1 | - | - |
| T5 | pmax/t55max:narrow | plan t55max: the largest pause the plan can be asked, behind any command that has it: 238 periods where 750 (the top bit of the count lost: a counter or field one bit narrower) | T23-max-pwr | tim | 1 | no row | T23-max-pwr |
| 1.6 | nmax/t55max:-1 | plan t55max: the bit count of the longest command: 69 bits where 70 (one less) | T23-max-pwr | seq | 1 | no row | T23-max-pwr |
| 1.6 | nmax/t55max:+1 | plan t55max: the bit count of the longest command: 71 bits where 70 (one more) | T23-max-pwr | seq | 1 | no row | T23-max-pwr |
| 1.6 | nmax/t55max:narrow | plan t55max: the bit count of the longest command: 6 bits where 70 (the top bit of the count lost: a counter or field one bit narrower) | T23-max-pwr | seq | 1 | no row | T23-max-pwr |
| T1 | pu/t55max:-1 | plan t55max: the field on before the first command: 374 periods where 375 (one less) | NOT SHOWABLE on this bench (the power-up constant, above); the model chip: red on T15-max | tim | 4 | T15-max | T15-max |
| T1 | pu/t55max:+1 | plan t55max: the field on before the first command: 376 periods where 375 (one more) | NOT SHOWABLE on this bench (the power-up constant, above); the model chip: equivalent | - | 4 | - | - |
| T1 | pu/t55max:narrow | plan t55max: the field on before the first command: 119 periods where 375 (the top bit of the count lost: a counter or field one bit narrower) | NOT SHOWABLE on this bench (the power-up constant, above); the model chip: red on T15-max | tim | 4 | T15-max | T15-max |
| C1 | c1/t55max:high-27 | plan t55max: one half period of the carrier: one high time -27 ns | T15-max | car | 4 | T15-max | T15-max |
| C1 | c1/t55max:high+27 | plan t55max: one half period of the carrier: one high time +27 ns | T15-max | car | 4 | T15-max | T15-max |
| C1 | c1/t55max:low-27 | plan t55max: one half period of the carrier: one low time -27 ns | T15-max | car | 4 | T15-max | T15-max |
| C1 | c1/t55max:low+27 | plan t55max: one half period of the carrier: one low time +27 ns | T15-max | car | 4 | T15-max | T15-max |
| C3 | c3/t55max:late | plan t55max: the field at the start of a run: it comes on only behind the first push | T15-max | car,tim | 4 | T15-max | T15-max |
| C3 | c3/t55max:high0 | plan t55max: the field at the start of a run: COIL is high at edge 0 | T15-max | car | 4 | T15-max | T15-max |
| T2 | first/t55max/first:-1 | plan t55max: the start gap of a command behind power-up: 49 periods where 50 (one less) | T15-max | set | 4 | T15-max | T15-max |
| T2 | first/t55max/first:+1 | plan t55max: the start gap of a command behind power-up: 51 periods where 50 (one more) | T15-max | set,tim | 4 | T15-max | T15-max |
| T2 | first/t55max/first:narrow | plan t55max: the start gap of a command behind power-up: 18 periods where 50 (the top bit of the count lost: a counter or field one bit narrower) | T15-max | set | 4 | T15-max | T15-max |
| T2 | first/t55max/queued:-1 | plan t55max: the start gap of a command behind a queued pause: 49 periods where 50 (one less) | T16-max-q | set | 3 | T16-max-q | T16-max-q |
| T2 | first/t55max/queued:+1 | plan t55max: the start gap of a command behind a queued pause: 51 periods where 50 (one more) | T16-max-q | set,tim | 3 | T16-max-q | T16-max-q |
| T2 | first/t55max/queued:narrow | plan t55max: the start gap of a command behind a queued pause: 18 periods where 50 (the top bit of the count lost: a counter or field one bit narrower) | T16-max-q | set | 3 | T16-max-q | T16-max-q |
| T2 | first/t55max/spaced:-1 | plan t55max: the start gap of a command behind a spaced pause: 49 periods where 50 (one less) | T23-max-pwr | set | 1 | no row | T23-max-pwr |
| T2 | first/t55max/spaced:+1 | plan t55max: the start gap of a command behind a spaced pause: 51 periods where 50 (one more) | T23-max-pwr | set,tim | 1 | no row | T23-max-pwr |
| T2 | first/t55max/spaced:narrow | plan t55max: the start gap of a command behind a spaced pause: 18 periods where 50 (the top bit of the count lost: a counter or field one bit narrower) | T23-max-pwr | set | 1 | no row | T23-max-pwr |
| T2 | first/t55max/kind/write:-1 | plan t55max: the start gap of a command write (a path of its own for that command, with its own constant): 49 periods where 50 (one less) | T15-max | set | 1 | T15-max | T15-max |
| T2 | first/t55max/kind/write:+1 | plan t55max: the start gap of a command write (a path of its own for that command, with its own constant): 51 periods where 50 (one more) | T15-max | set,tim | 1 | T15-max | T15-max |
| T2 | first/t55max/kind/write:narrow | plan t55max: the start gap of a command write (a path of its own for that command, with its own constant): 18 periods where 50 (the top bit of the count lost: a counter or field one bit narrower) | T15-max | set | 1 | T15-max | T15-max |
| T2 | first/t55max/kind/pwrite:-1 | plan t55max: the start gap of a command pwrite (a path of its own for that command, with its own constant): 49 periods where 50 (one less) | T23-max-pwr | set | 1 | no row | T23-max-pwr |
| T2 | first/t55max/kind/pwrite:+1 | plan t55max: the start gap of a command pwrite (a path of its own for that command, with its own constant): 51 periods where 50 (one more) | T23-max-pwr | set,tim | 1 | no row | T23-max-pwr |
| T2 | first/t55max/kind/pwrite:narrow | plan t55max: the start gap of a command pwrite (a path of its own for that command, with its own constant): 18 periods where 50 (the top bit of the count lost: a counter or field one bit narrower) | T23-max-pwr | set | 1 | no row | T23-max-pwr |
| T2 | first/t55max/kind/aor:-1 | plan t55max: the start gap of a command aor (a path of its own for that command, with its own constant): 49 periods where 50 (one less) | T31-max-chain | set | 1 | no row | no row |
| T2 | first/t55max/kind/aor:+1 | plan t55max: the start gap of a command aor (a path of its own for that command, with its own constant): 51 periods where 50 (one more) | T31-max-chain | set,tim | 1 | no row | no row |
| T2 | first/t55max/kind/aor:narrow | plan t55max: the start gap of a command aor (a path of its own for that command, with its own constant): 18 periods where 50 (the top bit of the count lost: a counter or field one bit narrower) | T31-max-chain | set | 1 | no row | no row |
| T2 | first/t55max/kind/read:-1 | plan t55max: the start gap of a command read (a path of its own for that command, with its own constant): 49 periods where 50 (one less) | T16-max-q | set | 1 | T16-max-q | T16-max-q |
| T2 | first/t55max/kind/read:+1 | plan t55max: the start gap of a command read (a path of its own for that command, with its own constant): 51 periods where 50 (one more) | T16-max-q | set,tim | 1 | T16-max-q | T16-max-q |
| T2 | first/t55max/kind/read:narrow | plan t55max: the start gap of a command read (a path of its own for that command, with its own constant): 18 periods where 50 (the top bit of the count lost: a counter or field one bit narrower) | T16-max-q | set | 1 | T16-max-q | T16-max-q |
| T2 | first/t55max/kind/pread:-1 | plan t55max: the start gap of a command pread (a path of its own for that command, with its own constant): 49 periods where 50 (one less) | T31-max-chain | set | 1 | no row | no row |
| T2 | first/t55max/kind/pread:+1 | plan t55max: the start gap of a command pread (a path of its own for that command, with its own constant): 51 periods where 50 (one more) | T31-max-chain | set,tim | 1 | no row | no row |
| T2 | first/t55max/kind/pread:narrow | plan t55max: the start gap of a command pread (a path of its own for that command, with its own constant): 18 periods where 50 (the top bit of the count lost: a counter or field one bit narrower) | T31-max-chain | set | 1 | no row | no row |
| T2 | first/t55max/kind/page:-1 | plan t55max: the start gap of a command page (a path of its own for that command, with its own constant): 49 periods where 50 (one less) | T23-max-pwr | set | 2 | no row | T23-max-pwr |
| T2 | first/t55max/kind/page:+1 | plan t55max: the start gap of a command page (a path of its own for that command, with its own constant): 51 periods where 50 (one more) | T23-max-pwr | set,tim | 2 | no row | T23-max-pwr |
| T2 | first/t55max/kind/page:narrow | plan t55max: the start gap of a command page (a path of its own for that command, with its own constant): 18 periods where 50 (the top bit of the count lost: a counter or field one bit narrower) | T23-max-pwr | set | 2 | no row | T23-max-pwr |
| T2 | first/t55max/kind/reset:-1 | plan t55max: the start gap of a command reset (a path of its own for that command, with its own constant): 49 periods where 50 (one less) | T16-max-q | set | 2 | T16-max-q | T16-max-q |
| T2 | first/t55max/kind/reset:+1 | plan t55max: the start gap of a command reset (a path of its own for that command, with its own constant): 51 periods where 50 (one more) | T16-max-q | set,tim | 2 | T16-max-q | T16-max-q |
| T2 | first/t55max/kind/reset:narrow | plan t55max: the start gap of a command reset (a path of its own for that command, with its own constant): 18 periods where 50 (the top bit of the count lost: a counter or field one bit narrower) | T16-max-q | set | 2 | T16-max-q | T16-max-q |
| T2 | first/t55max/pos/2:-1 | plan t55max: the start gap of the second command of a run: 49 periods where 50 (one less) | T16-max-q | set | 3 | T16-max-q | T16-max-q |
| T2 | first/t55max/pos/2:+1 | plan t55max: the start gap of the second command of a run: 51 periods where 50 (one more) | T16-max-q | set,tim | 3 | T16-max-q | T16-max-q |
| T2 | first/t55max/pos/2:narrow | plan t55max: the start gap of the second command of a run: 18 periods where 50 (the top bit of the count lost: a counter or field one bit narrower) | T16-max-q | set | 3 | T16-max-q | T16-max-q |
| T2 | first/t55max/pos/3:-1 | plan t55max: the start gap of the third command of a run: 49 periods where 50 (one less) | T23-max-pwr | set | 2 | no row | T23-max-pwr |
| T2 | first/t55max/pos/3:+1 | plan t55max: the start gap of the third command of a run: 51 periods where 50 (one more) | T23-max-pwr | set,tim | 2 | no row | T23-max-pwr |
| T2 | first/t55max/pos/3:narrow | plan t55max: the start gap of the third command of a run: 18 periods where 50 (the top bit of the count lost: a counter or field one bit narrower) | T23-max-pwr | set | 2 | no row | T23-max-pwr |
| T2 | first/t55max/pos/4:-1 | plan t55max: the start gap of the fourth command of a run: 49 periods where 50 (one less) | T31-max-chain | set | 1 | no row | no row |
| T2 | first/t55max/pos/4:+1 | plan t55max: the start gap of the fourth command of a run: 51 periods where 50 (one more) | T31-max-chain | set,tim | 1 | no row | no row |
| T2 | first/t55max/pos/4:narrow | plan t55max: the start gap of the fourth command of a run: 18 periods where 50 (the top bit of the count lost: a counter or field one bit narrower) | T31-max-chain | set | 1 | no row | no row |
| T2 | first/t55max/pos/5:-1 | plan t55max: the start gap of the fifth command of a run: 49 periods where 50 (one less) | T31-max-chain | set | 1 | no row | no row |
| T2 | first/t55max/pos/5:+1 | plan t55max: the start gap of the fifth command of a run: 51 periods where 50 (one more) | T31-max-chain | set,tim | 1 | no row | no row |
| T2 | first/t55max/pos/5:narrow | plan t55max: the start gap of the fifth command of a run: 18 periods where 50 (the top bit of the count lost: a counter or field one bit narrower) | T31-max-chain | set | 1 | no row | no row |
| T4 | wgap/t55max/0:-1 | plan t55max: a write gap behind a 0: 19 periods where 20 (one less) | T15-max | set | 4 | T15-max | T15-max |
| T4 | wgap/t55max/0:+1 | plan t55max: a write gap behind a 0: 21 periods where 20 (one more) | T15-max | set,tim | 4 | T15-max | T15-max |
| T4 | wgap/t55max/0:narrow | plan t55max: a write gap behind a 0: 4 periods where 20 (the top bit of the count lost: a counter or field one bit narrower) | T15-max | set,tim | 4 | T15-max | T15-max |
| T4 | wgap/t55max/1:-1 | plan t55max: a write gap behind a 1: 19 periods where 20 (one less) | T15-max | set | 4 | T15-max | T15-max |
| T4 | wgap/t55max/1:+1 | plan t55max: a write gap behind a 1: 21 periods where 20 (one more) | T15-max | set,tim | 4 | T15-max | T15-max |
| T4 | wgap/t55max/1:narrow | plan t55max: a write gap behind a 1: 4 periods where 20 (the top bit of the count lost: a counter or field one bit narrower) | T15-max | set,tim | 4 | T15-max | T15-max |
| T4 | wgap/t55max/last:-1 | plan t55max: a write gap behind the last bit: 19 periods where 20 (one less) | T15-max | set | 4 | T15-max | T15-max |
| T4 | wgap/t55max/last:+1 | plan t55max: a write gap behind the last bit: 21 periods where 20 (one more) | T15-max | set,tim | 4 | T15-max | T15-max |
| T4 | wgap/t55max/last:narrow | plan t55max: a write gap behind the last bit: 4 periods where 20 (the top bit of the count lost: a counter or field one bit narrower) | T15-max | set,tim | 4 | T15-max | T15-max |
| T3 | dbit/t55max/d0/first:-1 | plan t55max: the field on for a 0 as the first bit behind the start gap: 31 periods where 32 (one less) | T16-max-q | set | 2 | T16-max-q | T16-max-q |
| T3 | dbit/t55max/d0/first:+1 | plan t55max: the field on for a 0 as the first bit behind the start gap: 33 periods where 32 (one more) | T16-max-q | seq,tim | 2 | T16-max-q | T16-max-q |
| T3 | dbit/t55max/d0/first:narrow | plan t55max: the field on for a 0 as the first bit behind the start gap: 0 periods where 32 (the top bit of the count lost: a counter or field one bit narrower) | T16-max-q | seq,set,tim | 2 | T16-max-q | T16-max-q |
| T3 | dbit/t55max/d0/later:-1 | plan t55max: the field on for a 0 as the bit behind a write gap: 31 periods where 32 (one less) | T15-max | set | 4 | T15-max | T15-max |
| T3 | dbit/t55max/d0/later:+1 | plan t55max: the field on for a 0 as the bit behind a write gap: 33 periods where 32 (one more) | T15-max | seq,tim | 4 | T15-max | T15-max |
| T3 | dbit/t55max/d0/later:narrow | plan t55max: the field on for a 0 as the bit behind a write gap: 0 periods where 32 (the top bit of the count lost: a counter or field one bit narrower) | T15-max | seq,set,tim | 4 | T15-max | T15-max |
| T3 | dbit/t55max/d1/first:-1 | plan t55max: the field on for a 1 as the first bit behind the start gap: 63 periods where 64 (one less) | T15-max | set | 4 | T15-max | T15-max |
| T3 | dbit/t55max/d1/first:+1 | plan t55max: the field on for a 1 as the first bit behind the start gap: 65 periods where 64 (one more) | T15-max | seq,set,tim | 4 | T15-max | T15-max |
| T3 | dbit/t55max/d1/first:narrow | plan t55max: the field on for a 1 as the first bit behind the start gap: 0 periods where 64 (the top bit of the count lost: a counter or field one bit narrower) | T15-max | seq,set,tim | 4 | T15-max | T15-max |
| T3 | dbit/t55max/d1/later:-1 | plan t55max: the field on for a 1 as the bit behind a write gap: 63 periods where 64 (one less) | T15-max | set | 4 | T15-max | T15-max |
| T3 | dbit/t55max/d1/later:+1 | plan t55max: the field on for a 1 as the bit behind a write gap: 65 periods where 64 (one more) | T15-max | seq,set,tim | 4 | T15-max | T15-max |
| T3 | dbit/t55max/d1/later:narrow | plan t55max: the field on for a 1 as the bit behind a write gap: 0 periods where 64 (the top bit of the count lost: a counter or field one bit narrower) | T15-max | seq,set,tim | 4 | T15-max | T15-max |
| T5 | pause/t55f100/write:-1 | plan t55f100: the chip's own pause behind write: 749 periods where 750 (one less) | T26-f100-rst | tim | 1 | no row | T26-f100-rst |
| T5 | pause/t55f100/write:+1 | plan t55f100: the chip's own pause behind write: 751 periods where 750 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55f100/write:narrow | plan t55f100: the chip's own pause behind write: 238 periods where 750 (the top bit of the count lost: a counter or field one bit narrower) | T26-f100-rst | tim | 1 | no row | T26-f100-rst |
| T5 | pause/t55f100/write:time | plan t55f100: the chip's own pause behind write: 600 periods where 750 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T26-f100-rst | tim | 1 | no row | T26-f100-rst |
| T5 | pause/t55f100/pwrite:-1 | plan t55f100: the chip's own pause behind pwrite: 749 periods where 750 (one less) | T24-f100-pwr | tim | 1 | no row | T24-f100-pwr |
| T5 | pause/t55f100/pwrite:+1 | plan t55f100: the chip's own pause behind pwrite: 751 periods where 750 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55f100/pwrite:narrow | plan t55f100: the chip's own pause behind pwrite: 238 periods where 750 (the top bit of the count lost: a counter or field one bit narrower) | T24-f100-pwr | tim | 1 | no row | T24-f100-pwr |
| T5 | pause/t55f100/pwrite:time | plan t55f100: the chip's own pause behind pwrite: 600 periods where 750 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T24-f100-pwr | tim | 1 | no row | T24-f100-pwr |
| T5 | pause/t55f100/aor:-1 | plan t55f100: the chip's own pause behind aor: 64 periods where 65 (one less) | T25-f100-aor | seq,set | 1 | no row | T25-f100-aor |
| T5 | pause/t55f100/aor:+1 | plan t55f100: the chip's own pause behind aor: 66 periods where 65 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55f100/aor:narrow | plan t55f100: the chip's own pause behind aor: 1 periods where 65 (the top bit of the count lost: a counter or field one bit narrower) | T25-f100-aor | seq,set,tim | 1 | no row | T25-f100-aor |
| T5 | pause/t55f100/aor:time | plan t55f100: the chip's own pause behind aor: 52 periods where 65 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T25-f100-aor | seq,set | 1 | no row | T25-f100-aor |
| T5 | pause/t55f100/pread:-1 | plan t55f100: the chip's own pause behind pread: 64 periods where 65 (one less) | T25-f100-aor | seq,set | 1 | no row | T25-f100-aor |
| T5 | pause/t55f100/pread:+1 | plan t55f100: the chip's own pause behind pread: 66 periods where 65 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55f100/pread:narrow | plan t55f100: the chip's own pause behind pread: 1 periods where 65 (the top bit of the count lost: a counter or field one bit narrower) | T25-f100-aor | seq,set,tim | 1 | no row | T25-f100-aor |
| T5 | pause/t55f100/pread:time | plan t55f100: the chip's own pause behind pread: 52 periods where 65 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T25-f100-aor | seq,set | 1 | no row | T25-f100-aor |
| T5 | pause/t55f100/read:-1 | plan t55f100: the chip's own pause behind read: 64 periods where 65 (one less) | T26-f100-rst | seq,set | 1 | no row | T26-f100-rst |
| T5 | pause/t55f100/read:+1 | plan t55f100: the chip's own pause behind read: 66 periods where 65 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55f100/read:narrow | plan t55f100: the chip's own pause behind read: 1 periods where 65 (the top bit of the count lost: a counter or field one bit narrower) | T26-f100-rst | seq,set,tim | 1 | no row | T26-f100-rst |
| T5 | pause/t55f100/read:time | plan t55f100: the chip's own pause behind read: 52 periods where 65 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T26-f100-rst | seq,set | 1 | no row | T26-f100-rst |
| T5 | pause/t55f100/page:-1 | plan t55f100: the chip's own pause behind page: 64 periods where 65 (one less) | T24-f100-pwr | seq,set | 2 | no row | T24-f100-pwr |
| T5 | pause/t55f100/page:+1 | plan t55f100: the chip's own pause behind page: 66 periods where 65 (one more) | equivalent (searched 7 rows) | - | 2 | - | - |
| T5 | pause/t55f100/page:narrow | plan t55f100: the chip's own pause behind page: 1 periods where 65 (the top bit of the count lost: a counter or field one bit narrower) | T24-f100-pwr | seq,set,tim | 2 | no row | T24-f100-pwr |
| T5 | pause/t55f100/page:time | plan t55f100: the chip's own pause behind page: 52 periods where 65 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T24-f100-pwr | seq,set | 2 | no row | T24-f100-pwr |
| T5 | pause/t55f100/reset:-1 | plan t55f100: the chip's own pause behind reset: 374 periods where 375 (one less) | T26-f100-rst | tim | 1 | no row | T26-f100-rst |
| T5 | pause/t55f100/reset:+1 | plan t55f100: the chip's own pause behind reset: 376 periods where 375 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55f100/reset:narrow | plan t55f100: the chip's own pause behind reset: 119 periods where 375 (the top bit of the count lost: a counter or field one bit narrower) | T26-f100-rst | tim | 1 | no row | T26-f100-rst |
| T5 | pause/t55f100/reset:time | plan t55f100: the chip's own pause behind reset: 300 periods where 375 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T26-f100-rst | tim | 1 | no row | T26-f100-rst |
| 1.6 | nmax/t55f100:-1 | plan t55f100: the bit count of the longest command: 69 bits where 70 (one less) | T24-f100-pwr | seq | 1 | no row | T24-f100-pwr |
| 1.6 | nmax/t55f100:+1 | plan t55f100: the bit count of the longest command: 71 bits where 70 (one more) | T24-f100-pwr | seq | 1 | no row | T24-f100-pwr |
| 1.6 | nmax/t55f100:narrow | plan t55f100: the bit count of the longest command: 6 bits where 70 (the top bit of the count lost: a counter or field one bit narrower) | T24-f100-pwr | seq | 1 | no row | T24-f100-pwr |
| T1 | pu/t55f100:-1 | plan t55f100: the field on before the first command: 374 periods where 375 (one less) | NOT SHOWABLE on this bench (the power-up constant, above); the model chip: red on T17-f100 | tim | 5 | T17-f100 | T17-f100 |
| T1 | pu/t55f100:+1 | plan t55f100: the field on before the first command: 376 periods where 375 (one more) | NOT SHOWABLE on this bench (the power-up constant, above); the model chip: equivalent | - | 5 | - | - |
| T1 | pu/t55f100:narrow | plan t55f100: the field on before the first command: 119 periods where 375 (the top bit of the count lost: a counter or field one bit narrower) | NOT SHOWABLE on this bench (the power-up constant, above); the model chip: red on T17-f100 | tim | 5 | T17-f100 | T17-f100 |
| T1 | pu/t55f100:time | plan t55f100: the field on before the first command: 300 periods where 375 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | NOT SHOWABLE on this bench (the power-up constant, above); the model chip: red on T17-f100 | tim | 5 | T17-f100 | T17-f100 |
| C1 | c1/t55f100:high-27 | plan t55f100: one half period of the carrier: one high time -27 ns | T17-f100 | car | 5 | T17-f100 | T17-f100 |
| C1 | c1/t55f100:high+27 | plan t55f100: one half period of the carrier: one high time +27 ns | T17-f100 | car | 5 | T17-f100 | T17-f100 |
| C1 | c1/t55f100:low-27 | plan t55f100: one half period of the carrier: one low time -27 ns | T17-f100 | car | 5 | T17-f100 | T17-f100 |
| C1 | c1/t55f100:low+27 | plan t55f100: one half period of the carrier: one low time +27 ns | T17-f100 | car | 5 | T17-f100 | T17-f100 |
| C2 | c2/t55f100:T+50 | plan t55f100: the carrier period: every period 10050 ns: outside 100 to 150 kHz, each half period inside C1 | T17-f100 | car | 5 | T17-f100 | T17-f100 |
| C3 | c3/t55f100:late | plan t55f100: the field at the start of a run: it comes on only behind the first push | T17-f100 | car,tim | 5 | T17-f100 | T17-f100 |
| C3 | c3/t55f100:high0 | plan t55f100: the field at the start of a run: COIL is high at edge 0 | T17-f100 | car | 5 | T17-f100 | T17-f100 |
| T2 | first/t55f100/first:-1 | plan t55f100: the start gap of a command behind power-up: 14 periods where 15 (one less) | T17-f100 | set | 5 | T17-f100 | T17-f100 |
| T2 | first/t55f100/first:+1 | plan t55f100: the start gap of a command behind power-up: 16 periods where 15 (one more) | T17-f100 | set | 5 | T17-f100 | T17-f100 |
| T2 | first/t55f100/first:narrow | plan t55f100: the start gap of a command behind power-up: 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T17-f100 | set,tim | 5 | T17-f100 | T17-f100 |
| T2 | first/t55f100/first:time | plan t55f100: the start gap of a command behind power-up: 12 periods where 15 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T17-f100 | set | 5 | T17-f100 | T17-f100 |
| T2 | first/t55f100/queued:-1 | plan t55f100: the start gap of a command behind a queued pause: 14 periods where 15 (one less) | T24-f100-pwr | set | 4 | no row | T24-f100-pwr |
| T2 | first/t55f100/queued:+1 | plan t55f100: the start gap of a command behind a queued pause: 16 periods where 15 (one more) | T24-f100-pwr | set | 4 | no row | T24-f100-pwr |
| T2 | first/t55f100/queued:narrow | plan t55f100: the start gap of a command behind a queued pause: 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T24-f100-pwr | set,tim | 4 | no row | T24-f100-pwr |
| T2 | first/t55f100/queued:time | plan t55f100: the start gap of a command behind a queued pause: 12 periods where 15 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T24-f100-pwr | set | 4 | no row | T24-f100-pwr |
| T2 | first/t55f100/spaced:-1 | plan t55f100: the start gap of a command behind a spaced pause: 14 periods where 15 (one less) | T25-f100-aor | set | 1 | no row | T25-f100-aor |
| T2 | first/t55f100/spaced:+1 | plan t55f100: the start gap of a command behind a spaced pause: 16 periods where 15 (one more) | T25-f100-aor | set | 1 | no row | T25-f100-aor |
| T2 | first/t55f100/spaced:narrow | plan t55f100: the start gap of a command behind a spaced pause: 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T25-f100-aor | set,tim | 1 | no row | T25-f100-aor |
| T2 | first/t55f100/spaced:time | plan t55f100: the start gap of a command behind a spaced pause: 12 periods where 15 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T25-f100-aor | set | 1 | no row | T25-f100-aor |
| T2 | first/t55f100/kind/write:-1 | plan t55f100: the start gap of a command write (a path of its own for that command, with its own constant): 14 periods where 15 (one less) | T17-f100 | set | 2 | T17-f100 | T17-f100 |
| T2 | first/t55f100/kind/write:+1 | plan t55f100: the start gap of a command write (a path of its own for that command, with its own constant): 16 periods where 15 (one more) | T17-f100 | set | 2 | T17-f100 | T17-f100 |
| T2 | first/t55f100/kind/write:narrow | plan t55f100: the start gap of a command write (a path of its own for that command, with its own constant): 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T17-f100 | set,tim | 2 | T17-f100 | T17-f100 |
| T2 | first/t55f100/kind/write:time | plan t55f100: the start gap of a command write (a path of its own for that command, with its own constant): 12 periods where 15 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T17-f100 | set | 2 | T17-f100 | T17-f100 |
| T2 | first/t55f100/kind/pwrite:-1 | plan t55f100: the start gap of a command pwrite (a path of its own for that command, with its own constant): 14 periods where 15 (one less) | T24-f100-pwr | set | 1 | no row | T24-f100-pwr |
| T2 | first/t55f100/kind/pwrite:+1 | plan t55f100: the start gap of a command pwrite (a path of its own for that command, with its own constant): 16 periods where 15 (one more) | T24-f100-pwr | set | 1 | no row | T24-f100-pwr |
| T2 | first/t55f100/kind/pwrite:narrow | plan t55f100: the start gap of a command pwrite (a path of its own for that command, with its own constant): 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T24-f100-pwr | set,tim | 1 | no row | T24-f100-pwr |
| T2 | first/t55f100/kind/pwrite:time | plan t55f100: the start gap of a command pwrite (a path of its own for that command, with its own constant): 12 periods where 15 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T24-f100-pwr | set | 1 | no row | T24-f100-pwr |
| T2 | first/t55f100/kind/aor:-1 | plan t55f100: the start gap of a command aor (a path of its own for that command, with its own constant): 14 periods where 15 (one less) | T25-f100-aor | set | 1 | no row | T25-f100-aor |
| T2 | first/t55f100/kind/aor:+1 | plan t55f100: the start gap of a command aor (a path of its own for that command, with its own constant): 16 periods where 15 (one more) | T25-f100-aor | set | 1 | no row | T25-f100-aor |
| T2 | first/t55f100/kind/aor:narrow | plan t55f100: the start gap of a command aor (a path of its own for that command, with its own constant): 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T25-f100-aor | set,tim | 1 | no row | T25-f100-aor |
| T2 | first/t55f100/kind/aor:time | plan t55f100: the start gap of a command aor (a path of its own for that command, with its own constant): 12 periods where 15 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T25-f100-aor | set | 1 | no row | T25-f100-aor |
| T2 | first/t55f100/kind/read:-1 | plan t55f100: the start gap of a command read (a path of its own for that command, with its own constant): 14 periods where 15 (one less) | T26-f100-rst | set | 1 | no row | T26-f100-rst |
| T2 | first/t55f100/kind/read:+1 | plan t55f100: the start gap of a command read (a path of its own for that command, with its own constant): 16 periods where 15 (one more) | T26-f100-rst | set | 1 | no row | T26-f100-rst |
| T2 | first/t55f100/kind/read:narrow | plan t55f100: the start gap of a command read (a path of its own for that command, with its own constant): 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T26-f100-rst | set,tim | 1 | no row | T26-f100-rst |
| T2 | first/t55f100/kind/read:time | plan t55f100: the start gap of a command read (a path of its own for that command, with its own constant): 12 periods where 15 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T26-f100-rst | set | 1 | no row | T26-f100-rst |
| T2 | first/t55f100/kind/pread:-1 | plan t55f100: the start gap of a command pread (a path of its own for that command, with its own constant): 14 periods where 15 (one less) | T25-f100-aor | set | 1 | no row | T25-f100-aor |
| T2 | first/t55f100/kind/pread:+1 | plan t55f100: the start gap of a command pread (a path of its own for that command, with its own constant): 16 periods where 15 (one more) | T25-f100-aor | set | 1 | no row | T25-f100-aor |
| T2 | first/t55f100/kind/pread:narrow | plan t55f100: the start gap of a command pread (a path of its own for that command, with its own constant): 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T25-f100-aor | set,tim | 1 | no row | T25-f100-aor |
| T2 | first/t55f100/kind/pread:time | plan t55f100: the start gap of a command pread (a path of its own for that command, with its own constant): 12 periods where 15 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T25-f100-aor | set | 1 | no row | T25-f100-aor |
| T2 | first/t55f100/kind/page:-1 | plan t55f100: the start gap of a command page (a path of its own for that command, with its own constant): 14 periods where 15 (one less) | T24-f100-pwr | set | 4 | no row | T24-f100-pwr |
| T2 | first/t55f100/kind/page:+1 | plan t55f100: the start gap of a command page (a path of its own for that command, with its own constant): 16 periods where 15 (one more) | T24-f100-pwr | set | 4 | no row | T24-f100-pwr |
| T2 | first/t55f100/kind/page:narrow | plan t55f100: the start gap of a command page (a path of its own for that command, with its own constant): 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T24-f100-pwr | set,tim | 4 | no row | T24-f100-pwr |
| T2 | first/t55f100/kind/page:time | plan t55f100: the start gap of a command page (a path of its own for that command, with its own constant): 12 periods where 15 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T24-f100-pwr | set | 4 | no row | T24-f100-pwr |
| T2 | first/t55f100/kind/reset:-1 | plan t55f100: the start gap of a command reset (a path of its own for that command, with its own constant): 14 periods where 15 (one less) | T26-f100-rst | set | 1 | no row | T26-f100-rst |
| T2 | first/t55f100/kind/reset:+1 | plan t55f100: the start gap of a command reset (a path of its own for that command, with its own constant): 16 periods where 15 (one more) | T26-f100-rst | set | 1 | no row | T26-f100-rst |
| T2 | first/t55f100/kind/reset:narrow | plan t55f100: the start gap of a command reset (a path of its own for that command, with its own constant): 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T26-f100-rst | set,tim | 1 | no row | T26-f100-rst |
| T2 | first/t55f100/kind/reset:time | plan t55f100: the start gap of a command reset (a path of its own for that command, with its own constant): 12 periods where 15 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T26-f100-rst | set | 1 | no row | T26-f100-rst |
| T2 | first/t55f100/pos/2:-1 | plan t55f100: the start gap of the second command of a run: 14 periods where 15 (one less) | T24-f100-pwr | set | 4 | no row | T24-f100-pwr |
| T2 | first/t55f100/pos/2:+1 | plan t55f100: the start gap of the second command of a run: 16 periods where 15 (one more) | T24-f100-pwr | set | 4 | no row | T24-f100-pwr |
| T2 | first/t55f100/pos/2:narrow | plan t55f100: the start gap of the second command of a run: 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T24-f100-pwr | set,tim | 4 | no row | T24-f100-pwr |
| T2 | first/t55f100/pos/2:time | plan t55f100: the start gap of the second command of a run: 12 periods where 15 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T24-f100-pwr | set | 4 | no row | T24-f100-pwr |
| T2 | first/t55f100/pos/3:-1 | plan t55f100: the start gap of the third command of a run: 14 periods where 15 (one less) | T24-f100-pwr | set | 4 | no row | T24-f100-pwr |
| T2 | first/t55f100/pos/3:+1 | plan t55f100: the start gap of the third command of a run: 16 periods where 15 (one more) | T24-f100-pwr | set | 4 | no row | T24-f100-pwr |
| T2 | first/t55f100/pos/3:narrow | plan t55f100: the start gap of the third command of a run: 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T24-f100-pwr | set,tim | 4 | no row | T24-f100-pwr |
| T2 | first/t55f100/pos/3:time | plan t55f100: the start gap of the third command of a run: 12 periods where 15 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T24-f100-pwr | set | 4 | no row | T24-f100-pwr |
| T2 | first/t55f100/pos/4:-1 | plan t55f100: the start gap of the fourth command of a run: 14 periods where 15 (one less) | T25-f100-aor | set | 3 | no row | T25-f100-aor |
| T2 | first/t55f100/pos/4:+1 | plan t55f100: the start gap of the fourth command of a run: 16 periods where 15 (one more) | T25-f100-aor | set | 3 | no row | T25-f100-aor |
| T2 | first/t55f100/pos/4:narrow | plan t55f100: the start gap of the fourth command of a run: 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T25-f100-aor | set,tim | 3 | no row | T25-f100-aor |
| T2 | first/t55f100/pos/4:time | plan t55f100: the start gap of the fourth command of a run: 12 periods where 15 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T25-f100-aor | set | 3 | no row | T25-f100-aor |
| T2 | first/t55f100/pos/5:-1 | plan t55f100: the start gap of the fifth command of a run: 14 periods where 15 (one less) | T32-f100-chain | set | 1 | no row | no row |
| T2 | first/t55f100/pos/5:+1 | plan t55f100: the start gap of the fifth command of a run: 16 periods where 15 (one more) | T32-f100-chain | set | 1 | no row | no row |
| T2 | first/t55f100/pos/5:narrow | plan t55f100: the start gap of the fifth command of a run: 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T32-f100-chain | set,tim | 1 | no row | no row |
| T2 | first/t55f100/pos/5:time | plan t55f100: the start gap of the fifth command of a run: 12 periods where 15 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T32-f100-chain | set | 1 | no row | no row |
| T4 | wgap/t55f100/0:-1 | plan t55f100: a write gap behind a 0: 9 periods where 10 (one less) | T17-f100 | set | 4 | T17-f100 | T17-f100 |
| T4 | wgap/t55f100/0:+1 | plan t55f100: a write gap behind a 0: 11 periods where 10 (one more) | T17-f100 | set | 4 | T17-f100 | T17-f100 |
| T4 | wgap/t55f100/0:narrow | plan t55f100: a write gap behind a 0: 2 periods where 10 (the top bit of the count lost: a counter or field one bit narrower) | T17-f100 | set,tim | 4 | T17-f100 | T17-f100 |
| T4 | wgap/t55f100/0:time | plan t55f100: a write gap behind a 0: 8 periods where 10 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T17-f100 | set | 4 | T17-f100 | T17-f100 |
| T4 | wgap/t55f100/1:-1 | plan t55f100: a write gap behind a 1: 9 periods where 10 (one less) | T17-f100 | set | 5 | T17-f100 | T17-f100 |
| T4 | wgap/t55f100/1:+1 | plan t55f100: a write gap behind a 1: 11 periods where 10 (one more) | T17-f100 | set | 5 | T17-f100 | T17-f100 |
| T4 | wgap/t55f100/1:narrow | plan t55f100: a write gap behind a 1: 2 periods where 10 (the top bit of the count lost: a counter or field one bit narrower) | T17-f100 | set,tim | 5 | T17-f100 | T17-f100 |
| T4 | wgap/t55f100/1:time | plan t55f100: a write gap behind a 1: 8 periods where 10 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T17-f100 | set | 5 | T17-f100 | T17-f100 |
| T4 | wgap/t55f100/last:-1 | plan t55f100: a write gap behind the last bit: 9 periods where 10 (one less) | T17-f100 | set | 5 | T17-f100 | T17-f100 |
| T4 | wgap/t55f100/last:+1 | plan t55f100: a write gap behind the last bit: 11 periods where 10 (one more) | T17-f100 | set | 5 | T17-f100 | T17-f100 |
| T4 | wgap/t55f100/last:narrow | plan t55f100: a write gap behind the last bit: 2 periods where 10 (the top bit of the count lost: a counter or field one bit narrower) | T17-f100 | set,tim | 5 | T17-f100 | T17-f100 |
| T4 | wgap/t55f100/last:time | plan t55f100: a write gap behind the last bit: 8 periods where 10 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T17-f100 | set | 5 | T17-f100 | T17-f100 |
| T3 | dbit/t55f100/d0/first:-1 | plan t55f100: the field on for a 0 as the first bit behind the start gap: 23 periods where 24 (one less) | T26-f100-rst | set | 1 | no row | T26-f100-rst |
| T3 | dbit/t55f100/d0/first:+1 | plan t55f100: the field on for a 0 as the first bit behind the start gap: 25 periods where 24 (one more) | T26-f100-rst | set | 1 | no row | T26-f100-rst |
| T3 | dbit/t55f100/d0/first:narrow | plan t55f100: the field on for a 0 as the first bit behind the start gap: 8 periods where 24 (the top bit of the count lost: a counter or field one bit narrower) | T26-f100-rst | seq,tim | 1 | no row | T26-f100-rst |
| T3 | dbit/t55f100/d0/first:time | plan t55f100: the field on for a 0 as the first bit behind the start gap: 19 periods where 24 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T26-f100-rst | set | 1 | no row | T26-f100-rst |
| T3 | dbit/t55f100/d0/later:-1 | plan t55f100: the field on for a 0 as the bit behind a write gap: 23 periods where 24 (one less) | T17-f100 | set | 5 | T17-f100 | T17-f100 |
| T3 | dbit/t55f100/d0/later:+1 | plan t55f100: the field on for a 0 as the bit behind a write gap: 25 periods where 24 (one more) | T17-f100 | set | 5 | T17-f100 | T17-f100 |
| T3 | dbit/t55f100/d0/later:narrow | plan t55f100: the field on for a 0 as the bit behind a write gap: 8 periods where 24 (the top bit of the count lost: a counter or field one bit narrower) | T17-f100 | seq,tim | 5 | T17-f100 | T17-f100 |
| T3 | dbit/t55f100/d0/later:time | plan t55f100: the field on for a 0 as the bit behind a write gap: 19 periods where 24 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T17-f100 | set | 5 | T17-f100 | T17-f100 |
| T3 | dbit/t55f100/d1/first:-1 | plan t55f100: the field on for a 1 as the first bit behind the start gap: 55 periods where 56 (one less) | T17-f100 | set | 5 | T17-f100 | T17-f100 |
| T3 | dbit/t55f100/d1/first:+1 | plan t55f100: the field on for a 1 as the first bit behind the start gap: 57 periods where 56 (one more) | T17-f100 | set | 5 | T17-f100 | T17-f100 |
| T3 | dbit/t55f100/d1/first:narrow | plan t55f100: the field on for a 1 as the first bit behind the start gap: 24 periods where 56 (the top bit of the count lost: a counter or field one bit narrower) | T17-f100 | seq | 5 | T17-f100 | T17-f100 |
| T3 | dbit/t55f100/d1/first:time | plan t55f100: the field on for a 1 as the first bit behind the start gap: 45 periods where 56 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T17-f100 | seq,tim | 5 | T17-f100 | T17-f100 |
| T3 | dbit/t55f100/d1/later:-1 | plan t55f100: the field on for a 1 as the bit behind a write gap: 55 periods where 56 (one less) | T17-f100 | set | 5 | T17-f100 | T17-f100 |
| T3 | dbit/t55f100/d1/later:+1 | plan t55f100: the field on for a 1 as the bit behind a write gap: 57 periods where 56 (one more) | T17-f100 | set | 5 | T17-f100 | T17-f100 |
| T3 | dbit/t55f100/d1/later:narrow | plan t55f100: the field on for a 1 as the bit behind a write gap: 24 periods where 56 (the top bit of the count lost: a counter or field one bit narrower) | T17-f100 | seq | 5 | T17-f100 | T17-f100 |
| T3 | dbit/t55f100/d1/later:time | plan t55f100: the field on for a 1 as the bit behind a write gap: 45 periods where 56 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T17-f100 | seq,tim | 5 | T17-f100 | T17-f100 |
| T5 | pause/t55f149/write:-1 | plan t55f149: the chip's own pause behind write: 895 periods where 896 (one less) | T27-f149-chain | tim | 1 | no row | T27-f149-chain |
| T5 | pause/t55f149/write:+1 | plan t55f149: the chip's own pause behind write: 897 periods where 896 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55f149/write:narrow | plan t55f149: the chip's own pause behind write: 384 periods where 896 (the top bit of the count lost: a counter or field one bit narrower) | T27-f149-chain | tim | 1 | no row | T27-f149-chain |
| T5 | pause/t55f149/pwrite:-1 | plan t55f149: the chip's own pause behind pwrite: 895 periods where 896 (one less) | T28-f149-pwr | tim | 1 | no row | T28-f149-pwr |
| T5 | pause/t55f149/pwrite:+1 | plan t55f149: the chip's own pause behind pwrite: 897 periods where 896 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55f149/pwrite:narrow | plan t55f149: the chip's own pause behind pwrite: 384 periods where 896 (the top bit of the count lost: a counter or field one bit narrower) | T28-f149-pwr | tim | 1 | no row | T28-f149-pwr |
| T5 | pause/t55f149/aor:-1 | plan t55f149: the chip's own pause behind aor: 64 periods where 65 (one less) | T27-f149-chain | seq,set | 1 | no row | T27-f149-chain |
| T5 | pause/t55f149/aor:+1 | plan t55f149: the chip's own pause behind aor: 66 periods where 65 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55f149/aor:narrow | plan t55f149: the chip's own pause behind aor: 1 periods where 65 (the top bit of the count lost: a counter or field one bit narrower) | T27-f149-chain | seq,set,tim | 1 | no row | T27-f149-chain |
| T5 | pause/t55f149/aor:time | plan t55f149: the chip's own pause behind aor: 78 periods where 65 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55f149/pread:-1 | plan t55f149: the chip's own pause behind pread: 64 periods where 65 (one less) | T27-f149-chain | seq,set | 1 | no row | T27-f149-chain |
| T5 | pause/t55f149/pread:+1 | plan t55f149: the chip's own pause behind pread: 66 periods where 65 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55f149/pread:narrow | plan t55f149: the chip's own pause behind pread: 1 periods where 65 (the top bit of the count lost: a counter or field one bit narrower) | T27-f149-chain | seq,set,tim | 1 | no row | T27-f149-chain |
| T5 | pause/t55f149/pread:time | plan t55f149: the chip's own pause behind pread: 78 periods where 65 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55f149/read:-1 | plan t55f149: the chip's own pause behind read: 64 periods where 65 (one less) | T27-f149-chain | seq,set | 1 | no row | T27-f149-chain |
| T5 | pause/t55f149/read:+1 | plan t55f149: the chip's own pause behind read: 66 periods where 65 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55f149/read:narrow | plan t55f149: the chip's own pause behind read: 1 periods where 65 (the top bit of the count lost: a counter or field one bit narrower) | T27-f149-chain | seq,set,tim | 1 | no row | T27-f149-chain |
| T5 | pause/t55f149/read:time | plan t55f149: the chip's own pause behind read: 78 periods where 65 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55f149/page:-1 | plan t55f149: the chip's own pause behind page: 64 periods where 65 (one less) | T28-f149-pwr | seq,set | 1 | no row | T28-f149-pwr |
| T5 | pause/t55f149/page:+1 | plan t55f149: the chip's own pause behind page: 66 periods where 65 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55f149/page:narrow | plan t55f149: the chip's own pause behind page: 1 periods where 65 (the top bit of the count lost: a counter or field one bit narrower) | T28-f149-pwr | seq,set,tim | 1 | no row | T28-f149-pwr |
| T5 | pause/t55f149/page:time | plan t55f149: the chip's own pause behind page: 78 periods where 65 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55f149/reset:-1 | plan t55f149: the chip's own pause behind reset: 447 periods where 448 (one less) | T28-f149-pwr | tim | 1 | no row | T28-f149-pwr |
| T5 | pause/t55f149/reset:+1 | plan t55f149: the chip's own pause behind reset: 449 periods where 448 (one more) | equivalent (searched 7 rows) | - | 1 | - | - |
| T5 | pause/t55f149/reset:narrow | plan t55f149: the chip's own pause behind reset: 192 periods where 448 (the top bit of the count lost: a counter or field one bit narrower) | T28-f149-pwr | tim | 1 | no row | T28-f149-pwr |
| 1.6 | nmax/t55f149:-1 | plan t55f149: the bit count of the longest command: 69 bits where 70 (one less) | T18-f149 | seq | 2 | T18-f149 | T18-f149 |
| 1.6 | nmax/t55f149:+1 | plan t55f149: the bit count of the longest command: 71 bits where 70 (one more) | T18-f149 | seq | 2 | T18-f149 | T18-f149 |
| 1.6 | nmax/t55f149:narrow | plan t55f149: the bit count of the longest command: 6 bits where 70 (the top bit of the count lost: a counter or field one bit narrower) | T18-f149 | seq | 2 | T18-f149 | T18-f149 |
| T1 | pu/t55f149:-1 | plan t55f149: the field on before the first command: 447 periods where 448 (one less) | NOT SHOWABLE on this bench (the power-up constant, above); the model chip: red on T18-f149 | tim | 3 | T18-f149 | T18-f149 |
| T1 | pu/t55f149:+1 | plan t55f149: the field on before the first command: 449 periods where 448 (one more) | NOT SHOWABLE on this bench (the power-up constant, above); the model chip: equivalent | - | 3 | - | - |
| T1 | pu/t55f149:narrow | plan t55f149: the field on before the first command: 192 periods where 448 (the top bit of the count lost: a counter or field one bit narrower) | NOT SHOWABLE on this bench (the power-up constant, above); the model chip: red on T18-f149 | tim | 3 | T18-f149 | T18-f149 |
| C1 | c1/t55f149:high-27 | plan t55f149: one half period of the carrier: one high time -27 ns | T18-f149 | car | 3 | T18-f149 | T18-f149 |
| C1 | c1/t55f149:high+27 | plan t55f149: one half period of the carrier: one high time +27 ns | T18-f149 | car | 3 | T18-f149 | T18-f149 |
| C1 | c1/t55f149:low-27 | plan t55f149: one half period of the carrier: one low time -27 ns | T18-f149 | car | 3 | T18-f149 | T18-f149 |
| C1 | c1/t55f149:low+27 | plan t55f149: one half period of the carrier: one low time +27 ns | T18-f149 | car | 3 | T18-f149 | T18-f149 |
| C2 | c2/t55f149:T-50 | plan t55f149: the carrier period: every period 6650 ns: outside 100 to 150 kHz, each half period inside C1 | T18-f149 | car | 3 | T18-f149 | T18-f149 |
| C3 | c3/t55f149:late | plan t55f149: the field at the start of a run: it comes on only behind the first push | T18-f149 | car,tim | 3 | T18-f149 | T18-f149 |
| C3 | c3/t55f149:high0 | plan t55f149: the field at the start of a run: COIL is high at edge 0 | T18-f149 | car | 3 | T18-f149 | T18-f149 |
| T2 | first/t55f149/first:-1 | plan t55f149: the start gap of a command behind power-up: 14 periods where 15 (one less) | T18-f149 | set | 3 | T18-f149 | T18-f149 |
| T2 | first/t55f149/first:+1 | plan t55f149: the start gap of a command behind power-up: 16 periods where 15 (one more) | T18-f149 | set | 3 | T18-f149 | T18-f149 |
| T2 | first/t55f149/first:narrow | plan t55f149: the start gap of a command behind power-up: 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T18-f149 | set,tim | 3 | T18-f149 | T18-f149 |
| T2 | first/t55f149/first:time | plan t55f149: the start gap of a command behind power-up: 18 periods where 15 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T18-f149 | set | 3 | T18-f149 | T18-f149 |
| T2 | first/t55f149/queued:-1 | plan t55f149: the start gap of a command behind a queued pause: 14 periods where 15 (one less) | T27-f149-chain | set | 2 | no row | T27-f149-chain |
| T2 | first/t55f149/queued:+1 | plan t55f149: the start gap of a command behind a queued pause: 16 periods where 15 (one more) | T27-f149-chain | set | 2 | no row | T27-f149-chain |
| T2 | first/t55f149/queued:narrow | plan t55f149: the start gap of a command behind a queued pause: 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T27-f149-chain | set,tim | 2 | no row | T27-f149-chain |
| T2 | first/t55f149/queued:time | plan t55f149: the start gap of a command behind a queued pause: 18 periods where 15 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T27-f149-chain | set | 2 | no row | T27-f149-chain |
| T2 | first/t55f149/spaced:-1 | plan t55f149: the start gap of a command behind a spaced pause: 14 periods where 15 (one less) | T28-f149-pwr | set | 1 | no row | T28-f149-pwr |
| T2 | first/t55f149/spaced:+1 | plan t55f149: the start gap of a command behind a spaced pause: 16 periods where 15 (one more) | T28-f149-pwr | set | 1 | no row | T28-f149-pwr |
| T2 | first/t55f149/spaced:narrow | plan t55f149: the start gap of a command behind a spaced pause: 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T28-f149-pwr | set,tim | 1 | no row | T28-f149-pwr |
| T2 | first/t55f149/spaced:time | plan t55f149: the start gap of a command behind a spaced pause: 18 periods where 15 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T28-f149-pwr | set | 1 | no row | T28-f149-pwr |
| T2 | first/t55f149/kind/write:-1 | plan t55f149: the start gap of a command write (a path of its own for that command, with its own constant): 14 periods where 15 (one less) | T27-f149-chain | set | 1 | no row | T27-f149-chain |
| T2 | first/t55f149/kind/write:+1 | plan t55f149: the start gap of a command write (a path of its own for that command, with its own constant): 16 periods where 15 (one more) | T27-f149-chain | set | 1 | no row | T27-f149-chain |
| T2 | first/t55f149/kind/write:narrow | plan t55f149: the start gap of a command write (a path of its own for that command, with its own constant): 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T27-f149-chain | set,tim | 1 | no row | T27-f149-chain |
| T2 | first/t55f149/kind/write:time | plan t55f149: the start gap of a command write (a path of its own for that command, with its own constant): 18 periods where 15 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T27-f149-chain | set | 1 | no row | T27-f149-chain |
| T2 | first/t55f149/kind/pwrite:-1 | plan t55f149: the start gap of a command pwrite (a path of its own for that command, with its own constant): 14 periods where 15 (one less) | T18-f149 | set | 2 | T18-f149 | T18-f149 |
| T2 | first/t55f149/kind/pwrite:+1 | plan t55f149: the start gap of a command pwrite (a path of its own for that command, with its own constant): 16 periods where 15 (one more) | T18-f149 | set | 2 | T18-f149 | T18-f149 |
| T2 | first/t55f149/kind/pwrite:narrow | plan t55f149: the start gap of a command pwrite (a path of its own for that command, with its own constant): 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T18-f149 | set,tim | 2 | T18-f149 | T18-f149 |
| T2 | first/t55f149/kind/pwrite:time | plan t55f149: the start gap of a command pwrite (a path of its own for that command, with its own constant): 18 periods where 15 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T18-f149 | set | 2 | T18-f149 | T18-f149 |
| T2 | first/t55f149/kind/aor:-1 | plan t55f149: the start gap of a command aor (a path of its own for that command, with its own constant): 14 periods where 15 (one less) | T27-f149-chain | set | 1 | no row | T27-f149-chain |
| T2 | first/t55f149/kind/aor:+1 | plan t55f149: the start gap of a command aor (a path of its own for that command, with its own constant): 16 periods where 15 (one more) | T27-f149-chain | set | 1 | no row | T27-f149-chain |
| T2 | first/t55f149/kind/aor:narrow | plan t55f149: the start gap of a command aor (a path of its own for that command, with its own constant): 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T27-f149-chain | set,tim | 1 | no row | T27-f149-chain |
| T2 | first/t55f149/kind/aor:time | plan t55f149: the start gap of a command aor (a path of its own for that command, with its own constant): 18 periods where 15 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T27-f149-chain | set | 1 | no row | T27-f149-chain |
| T2 | first/t55f149/kind/read:-1 | plan t55f149: the start gap of a command read (a path of its own for that command, with its own constant): 14 periods where 15 (one less) | T27-f149-chain | set | 2 | no row | T27-f149-chain |
| T2 | first/t55f149/kind/read:+1 | plan t55f149: the start gap of a command read (a path of its own for that command, with its own constant): 16 periods where 15 (one more) | T27-f149-chain | set | 2 | no row | T27-f149-chain |
| T2 | first/t55f149/kind/read:narrow | plan t55f149: the start gap of a command read (a path of its own for that command, with its own constant): 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T27-f149-chain | set,tim | 2 | no row | T27-f149-chain |
| T2 | first/t55f149/kind/read:time | plan t55f149: the start gap of a command read (a path of its own for that command, with its own constant): 18 periods where 15 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T27-f149-chain | set | 2 | no row | T27-f149-chain |
| T2 | first/t55f149/kind/pread:-1 | plan t55f149: the start gap of a command pread (a path of its own for that command, with its own constant): 14 periods where 15 (one less) | T27-f149-chain | set | 1 | no row | T27-f149-chain |
| T2 | first/t55f149/kind/pread:+1 | plan t55f149: the start gap of a command pread (a path of its own for that command, with its own constant): 16 periods where 15 (one more) | T27-f149-chain | set | 1 | no row | T27-f149-chain |
| T2 | first/t55f149/kind/pread:narrow | plan t55f149: the start gap of a command pread (a path of its own for that command, with its own constant): 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T27-f149-chain | set,tim | 1 | no row | T27-f149-chain |
| T2 | first/t55f149/kind/pread:time | plan t55f149: the start gap of a command pread (a path of its own for that command, with its own constant): 18 periods where 15 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T27-f149-chain | set | 1 | no row | T27-f149-chain |
| T2 | first/t55f149/kind/page:-1 | plan t55f149: the start gap of a command page (a path of its own for that command, with its own constant): 14 periods where 15 (one less) | T27-f149-chain | set | 2 | no row | T27-f149-chain |
| T2 | first/t55f149/kind/page:+1 | plan t55f149: the start gap of a command page (a path of its own for that command, with its own constant): 16 periods where 15 (one more) | T27-f149-chain | set | 2 | no row | T27-f149-chain |
| T2 | first/t55f149/kind/page:narrow | plan t55f149: the start gap of a command page (a path of its own for that command, with its own constant): 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T27-f149-chain | set,tim | 2 | no row | T27-f149-chain |
| T2 | first/t55f149/kind/page:time | plan t55f149: the start gap of a command page (a path of its own for that command, with its own constant): 18 periods where 15 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T27-f149-chain | set | 2 | no row | T27-f149-chain |
| T2 | first/t55f149/kind/reset:-1 | plan t55f149: the start gap of a command reset (a path of its own for that command, with its own constant): 14 periods where 15 (one less) | T28-f149-pwr | set | 1 | no row | T28-f149-pwr |
| T2 | first/t55f149/kind/reset:+1 | plan t55f149: the start gap of a command reset (a path of its own for that command, with its own constant): 16 periods where 15 (one more) | T28-f149-pwr | set | 1 | no row | T28-f149-pwr |
| T2 | first/t55f149/kind/reset:narrow | plan t55f149: the start gap of a command reset (a path of its own for that command, with its own constant): 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T28-f149-pwr | set,tim | 1 | no row | T28-f149-pwr |
| T2 | first/t55f149/kind/reset:time | plan t55f149: the start gap of a command reset (a path of its own for that command, with its own constant): 18 periods where 15 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T28-f149-pwr | set | 1 | no row | T28-f149-pwr |
| T2 | first/t55f149/pos/2:-1 | plan t55f149: the start gap of the second command of a run: 14 periods where 15 (one less) | T27-f149-chain | set | 2 | no row | T27-f149-chain |
| T2 | first/t55f149/pos/2:+1 | plan t55f149: the start gap of the second command of a run: 16 periods where 15 (one more) | T27-f149-chain | set | 2 | no row | T27-f149-chain |
| T2 | first/t55f149/pos/2:narrow | plan t55f149: the start gap of the second command of a run: 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T27-f149-chain | set,tim | 2 | no row | T27-f149-chain |
| T2 | first/t55f149/pos/2:time | plan t55f149: the start gap of the second command of a run: 18 periods where 15 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T27-f149-chain | set | 2 | no row | T27-f149-chain |
| T2 | first/t55f149/pos/3:-1 | plan t55f149: the start gap of the third command of a run: 14 periods where 15 (one less) | T27-f149-chain | set | 2 | no row | T27-f149-chain |
| T2 | first/t55f149/pos/3:+1 | plan t55f149: the start gap of the third command of a run: 16 periods where 15 (one more) | T27-f149-chain | set | 2 | no row | T27-f149-chain |
| T2 | first/t55f149/pos/3:narrow | plan t55f149: the start gap of the third command of a run: 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T27-f149-chain | set,tim | 2 | no row | T27-f149-chain |
| T2 | first/t55f149/pos/3:time | plan t55f149: the start gap of the third command of a run: 18 periods where 15 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T27-f149-chain | set | 2 | no row | T27-f149-chain |
| T2 | first/t55f149/pos/4:-1 | plan t55f149: the start gap of the fourth command of a run: 14 periods where 15 (one less) | T27-f149-chain | set | 2 | no row | T27-f149-chain |
| T2 | first/t55f149/pos/4:+1 | plan t55f149: the start gap of the fourth command of a run: 16 periods where 15 (one more) | T27-f149-chain | set | 2 | no row | T27-f149-chain |
| T2 | first/t55f149/pos/4:narrow | plan t55f149: the start gap of the fourth command of a run: 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T27-f149-chain | set,tim | 2 | no row | T27-f149-chain |
| T2 | first/t55f149/pos/4:time | plan t55f149: the start gap of the fourth command of a run: 18 periods where 15 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T27-f149-chain | set | 2 | no row | T27-f149-chain |
| T2 | first/t55f149/pos/5:-1 | plan t55f149: the start gap of the fifth command of a run: 14 periods where 15 (one less) | T27-f149-chain | set | 2 | no row | T27-f149-chain |
| T2 | first/t55f149/pos/5:+1 | plan t55f149: the start gap of the fifth command of a run: 16 periods where 15 (one more) | T27-f149-chain | set | 2 | no row | T27-f149-chain |
| T2 | first/t55f149/pos/5:narrow | plan t55f149: the start gap of the fifth command of a run: 7 periods where 15 (the top bit of the count lost: a counter or field one bit narrower) | T27-f149-chain | set,tim | 2 | no row | T27-f149-chain |
| T2 | first/t55f149/pos/5:time | plan t55f149: the start gap of the fifth command of a run: 18 periods where 15 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T27-f149-chain | set | 2 | no row | T27-f149-chain |
| T4 | wgap/t55f149/0:-1 | plan t55f149: a write gap behind a 0: 9 periods where 10 (one less) | T18-f149 | set | 3 | T18-f149 | T18-f149 |
| T4 | wgap/t55f149/0:+1 | plan t55f149: a write gap behind a 0: 11 periods where 10 (one more) | T18-f149 | set | 3 | T18-f149 | T18-f149 |
| T4 | wgap/t55f149/0:narrow | plan t55f149: a write gap behind a 0: 2 periods where 10 (the top bit of the count lost: a counter or field one bit narrower) | T18-f149 | set,tim | 3 | T18-f149 | T18-f149 |
| T4 | wgap/t55f149/0:time | plan t55f149: a write gap behind a 0: 12 periods where 10 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T18-f149 | set | 3 | T18-f149 | T18-f149 |
| T4 | wgap/t55f149/1:-1 | plan t55f149: a write gap behind a 1: 9 periods where 10 (one less) | T18-f149 | set | 3 | T18-f149 | T18-f149 |
| T4 | wgap/t55f149/1:+1 | plan t55f149: a write gap behind a 1: 11 periods where 10 (one more) | T18-f149 | set | 3 | T18-f149 | T18-f149 |
| T4 | wgap/t55f149/1:narrow | plan t55f149: a write gap behind a 1: 2 periods where 10 (the top bit of the count lost: a counter or field one bit narrower) | T18-f149 | set,tim | 3 | T18-f149 | T18-f149 |
| T4 | wgap/t55f149/1:time | plan t55f149: a write gap behind a 1: 12 periods where 10 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T18-f149 | set | 3 | T18-f149 | T18-f149 |
| T4 | wgap/t55f149/last:-1 | plan t55f149: a write gap behind the last bit: 9 periods where 10 (one less) | T18-f149 | set | 3 | T18-f149 | T18-f149 |
| T4 | wgap/t55f149/last:+1 | plan t55f149: a write gap behind the last bit: 11 periods where 10 (one more) | T18-f149 | set | 3 | T18-f149 | T18-f149 |
| T4 | wgap/t55f149/last:narrow | plan t55f149: a write gap behind the last bit: 2 periods where 10 (the top bit of the count lost: a counter or field one bit narrower) | T18-f149 | set,tim | 3 | T18-f149 | T18-f149 |
| T4 | wgap/t55f149/last:time | plan t55f149: a write gap behind the last bit: 12 periods where 10 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T18-f149 | set | 3 | T18-f149 | T18-f149 |
| T3 | dbit/t55f149/d0/first:-1 | plan t55f149: the field on for a 0 as the first bit behind the start gap: 23 periods where 24 (one less) | T28-f149-pwr | set | 1 | no row | T28-f149-pwr |
| T3 | dbit/t55f149/d0/first:+1 | plan t55f149: the field on for a 0 as the first bit behind the start gap: 25 periods where 24 (one more) | T28-f149-pwr | set | 1 | no row | T28-f149-pwr |
| T3 | dbit/t55f149/d0/first:narrow | plan t55f149: the field on for a 0 as the first bit behind the start gap: 8 periods where 24 (the top bit of the count lost: a counter or field one bit narrower) | T28-f149-pwr | seq,tim | 1 | no row | T28-f149-pwr |
| T3 | dbit/t55f149/d0/first:time | plan t55f149: the field on for a 0 as the first bit behind the start gap: 29 periods where 24 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T28-f149-pwr | set | 1 | no row | T28-f149-pwr |
| T3 | dbit/t55f149/d0/later:-1 | plan t55f149: the field on for a 0 as the bit behind a write gap: 23 periods where 24 (one less) | T18-f149 | set | 3 | T18-f149 | T18-f149 |
| T3 | dbit/t55f149/d0/later:+1 | plan t55f149: the field on for a 0 as the bit behind a write gap: 25 periods where 24 (one more) | T18-f149 | set | 3 | T18-f149 | T18-f149 |
| T3 | dbit/t55f149/d0/later:narrow | plan t55f149: the field on for a 0 as the bit behind a write gap: 8 periods where 24 (the top bit of the count lost: a counter or field one bit narrower) | T18-f149 | seq,tim | 3 | T18-f149 | T18-f149 |
| T3 | dbit/t55f149/d0/later:time | plan t55f149: the field on for a 0 as the bit behind a write gap: 29 periods where 24 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T18-f149 | set | 3 | T18-f149 | T18-f149 |
| T3 | dbit/t55f149/d1/first:-1 | plan t55f149: the field on for a 1 as the first bit behind the start gap: 55 periods where 56 (one less) | T18-f149 | set | 3 | T18-f149 | T18-f149 |
| T3 | dbit/t55f149/d1/first:+1 | plan t55f149: the field on for a 1 as the first bit behind the start gap: 57 periods where 56 (one more) | T18-f149 | set | 3 | T18-f149 | T18-f149 |
| T3 | dbit/t55f149/d1/first:narrow | plan t55f149: the field on for a 1 as the first bit behind the start gap: 24 periods where 56 (the top bit of the count lost: a counter or field one bit narrower) | T18-f149 | seq | 3 | T18-f149 | T18-f149 |
| T3 | dbit/t55f149/d1/first:time | plan t55f149: the field on for a 1 as the first bit behind the start gap: 67 periods where 56 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T18-f149 | seq,set,tim | 3 | T18-f149 | T18-f149 |
| T3 | dbit/t55f149/d1/later:-1 | plan t55f149: the field on for a 1 as the bit behind a write gap: 55 periods where 56 (one less) | T18-f149 | set | 3 | T18-f149 | T18-f149 |
| T3 | dbit/t55f149/d1/later:+1 | plan t55f149: the field on for a 1 as the bit behind a write gap: 57 periods where 56 (one more) | T18-f149 | set | 3 | T18-f149 | T18-f149 |
| T3 | dbit/t55f149/d1/later:narrow | plan t55f149: the field on for a 1 as the bit behind a write gap: 24 periods where 56 (the top bit of the count lost: a counter or field one bit narrower) | T18-f149 | seq | 3 | T18-f149 | T18-f149 |
| T3 | dbit/t55f149/d1/later:time | plan t55f149: the field on for a 1 as the bit behind a write gap: 67 periods where 56 (kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier) | T18-f149 | seq,set,tim | 3 | T18-f149 | T18-f149 |
| T6 | count/write:-1 | write: its bit count: 37 bits where 38 (one less) | T01-write | seq | 11 | T01-write | T01-write |
| T6 | count/write:+1 | write: its bit count: 39 bits where 38 (one more) | T01-write | seq | 11 | T01-write | T01-write |
| T6 | count/write:narrow | write: its bit count: 6 bits where 38 (the top bit of the count lost: a counter or field one bit narrower) | T01-write | seq | 11 | T01-write | T01-write |
| 1.5 | later/write:-1 | write as a command that is not the first of its run: its last bit is missing (first in a run, it is whole) | T12-wr-wr | seq | 4 | T12-wr-wr | T12-wr-wr |
| 1.4 | last/write:stop | behind a last command write: one more stop | T01-write | seq,set,tim | 7 | T01-write | T01-write |
| 1.4 | last/write:off | behind a last command write: the field goes off | T01-write | seq | 7 | T01-write | T01-write |
| T6 | count/pwrite:-1 | pwrite: its bit count: 69 bits where 70 (one less) | T04-pwrite | seq | 8 | T04-pwrite | T04-pwrite |
| T6 | count/pwrite:+1 | pwrite: its bit count: 71 bits where 70 (one more) | T04-pwrite | seq | 8 | T04-pwrite | T04-pwrite |
| T6 | count/pwrite:narrow | pwrite: its bit count: 6 bits where 70 (the top bit of the count lost: a counter or field one bit narrower) | T04-pwrite | seq | 8 | T04-pwrite | T04-pwrite |
| 1.5 | later/pwrite:-1 | pwrite as a command that is not the first of its run: its last bit is missing (first in a run, it is whole) | T21-pwr-q | seq | 3 | no row | T21-pwr-q |
| 1.4 | last/pwrite:stop | behind a last command pwrite: one more stop | T04-pwrite | seq,set,tim | 3 | T04-pwrite | T04-pwrite |
| 1.4 | last/pwrite:off | behind a last command pwrite: the field goes off | T04-pwrite | seq | 3 | T04-pwrite | T04-pwrite |
| T6 | count/aor:-1 | aor: its bit count: 33 bits where 34 (one less) | T08-aor | seq | 6 | T08-aor | T08-aor |
| T6 | count/aor:+1 | aor: its bit count: 35 bits where 34 (one more) | T08-aor | seq | 6 | T08-aor | T08-aor |
| T6 | count/aor:narrow | aor: its bit count: 2 bits where 34 (the top bit of the count lost: a counter or field one bit narrower) | T08-aor | seq | 6 | T08-aor | T08-aor |
| 1.5 | later/aor:-1 | aor as a command that is not the first of its run: its last bit is missing (first in a run, it is whole) | T20-aor-prd-rd | seq | 1 | no row | T20-aor-prd-rd |
| 1.4 | last/aor:stop | behind a last command aor: one more stop | T08-aor | seq,set | 1 | T08-aor | T08-aor |
| 1.4 | last/aor:off | behind a last command aor: the field goes off | T08-aor | seq | 1 | T08-aor | T08-aor |
| T6 | count/read:-1 | read: its bit count: 5 bits where 6 (one less) | T06-read | seq | 11 | T06-read | T06-read |
| T6 | count/read:+1 | read: its bit count: 7 bits where 6 (one more) | T06-read | seq | 11 | T06-read | T06-read |
| T6 | count/read:narrow | read: its bit count: 2 bits where 6 (the top bit of the count lost: a counter or field one bit narrower) | T06-read | seq | 11 | T06-read | T06-read |
| 1.5 | later/read:-1 | read as a command that is not the first of its run: its last bit is missing (first in a run, it is whole) | T10-reset | seq | 7 | T10-reset | T10-reset |
| 1.4 | last/read:stop | behind a last command read: one more stop | T06-read | seq,set | 6 | T06-read | T06-read |
| 1.4 | last/read:off | behind a last command read: the field goes off | T06-read | seq | 6 | T06-read | T06-read |
| T6 | count/pread:-1 | pread: its bit count: 37 bits where 38 (one less) | T07-pread | seq | 6 | T07-pread | T07-pread |
| T6 | count/pread:+1 | pread: its bit count: 39 bits where 38 (one more) | T07-pread | seq | 6 | T07-pread | T07-pread |
| T6 | count/pread:narrow | pread: its bit count: 6 bits where 38 (the top bit of the count lost: a counter or field one bit narrower) | T07-pread | seq | 6 | T07-pread | T07-pread |
| 1.5 | later/pread:-1 | pread as a command that is not the first of its run: its last bit is missing (first in a run, it is whole) | T20-aor-prd-rd | seq | 4 | no row | T20-aor-prd-rd |
| 1.4 | last/pread:stop | behind a last command pread: one more stop | T07-pread | seq,set | 1 | T07-pread | T07-pread |
| 1.4 | last/pread:off | behind a last command pread: the field goes off | T07-pread | seq | 1 | T07-pread | T07-pread |
| T6 | count/page:-1 | page: its bit count: 1 bits where 2 (one less) | T09-pages | seq | 14 | T09-pages | T09-pages |
| T6 | count/page:+1 | page: its bit count: 3 bits where 2 (one more) | T09-pages | seq | 14 | T09-pages | T09-pages |
| T6 | count/page:narrow | page: its bit count: 0 bits where 2 (the top bit of the count lost: a counter or field one bit narrower) | T09-pages | seq | 14 | T09-pages | T09-pages |
| 1.5 | later/page:-1 | page as a command that is not the first of its run: its last bit is missing (first in a run, it is whole) | T09-pages | seq | 13 | T09-pages | T09-pages |
| 1.4 | last/page:stop | behind a last command page: one more stop | T09-pages | seq,set | 12 | T09-pages | T09-pages |
| 1.4 | last/page:off | behind a last command page: the field goes off | T09-pages | seq | 12 | T09-pages | T09-pages |
| T6 | count/reset:-1 | reset: its bit count: 1 bits where 2 (one less) | T10-reset | seq | 7 | T10-reset | T10-reset |
| T6 | count/reset:+1 | reset: its bit count: 3 bits where 2 (one more) | T10-reset | seq | 7 | T10-reset | T10-reset |
| T6 | count/reset:narrow | reset: its bit count: 0 bits where 2 (the top bit of the count lost: a counter or field one bit narrower) | T10-reset | seq | 7 | T10-reset | T10-reset |
| 1.5 | later/reset:-1 | reset as a command that is not the first of its run: its last bit is missing (first in a run, it is whole) | T16-max-q | seq | 3 | T16-max-q | T16-max-q |
| 1.4 | last/reset:stop | behind a last command reset: one more stop | T16-max-q | seq,set,tim | 2 | T16-max-q | T16-max-q |
| 1.4 | last/reset:off | behind a last command reset: the field goes off | T16-max-q | seq | 2 | T16-max-q | T16-max-q |
| 1.5 | queue/queued:drop | a queued command (its words behind its predecessor's): not sent | T09-pages | seq | 17 | T09-pages | T09-pages |
| 1.5 | queue/spaced:drop | a command whose words arrive while the chip idles behind a command: not sent | T12-wr-wr | seq | 5 | T12-wr-wr | T12-wr-wr |
| 1.5 | queue/depth2:drop | the second of two commands queued behind one: not sent | T20-aor-prd-rd | seq | 11 | no row | T20-aor-prd-rd |
| 1.6 | stale/count:smaller | the bit count of a command behind another: the stale count kept: a command longer than the one before it is cut to that one's count | T10-reset | seq | 10 | T10-reset | T10-reset |
| 1.6 | stale/count:larger | the bit count of a command behind another: the stale count kept: a command shorter than the one before it is sent with that one's count (the old bits behind its own) | T11-wr-rd | seq,sig | 14 | T11-wr-rd | T11-wr-rd |
| T5 | stale/pause:smaller | the pause behind a queued command that has a queued command before it: the stale pause kept: the shorter pause of the command before it | T21-pwr-q | tim | 7 | no row | T21-pwr-q |
| T5 | stale/pause:larger | the pause behind a queued command that has a queued command before it: the stale pause kept: the longer pause of the command before it | T24-f100-pwr | seq,sig | 4 | no row | T24-f100-pwr |
| 1.6 | stale/bits:or | the bits of a command behind another: ORed with the bits of the command before it | T11-wr-rd | seq | 12 | T11-wr-rd | T11-wr-rd |
| 1.6 | stale/bits:and | the bits of a command behind another: ANDed with the bits of the command before it | T09-pages | seq | 16 | T09-pages | T09-pages |
| 1.1 | host/uo_out_5:set | uo_out_5 (no input of a row divides this rule): set or moving during a run | T01-write | drv | 32 | T01-write | T01-write |
| 1.1 | host/uio_oe_3:set | uio_oe_3 (no input of a row divides this rule): set or moving during a run | T01-write | drv | 32 | T01-write | T01-write |
| 1.1 | host/rx-word:set | rx-word (no input of a row divides this rule): set or moving during a run | T01-write | rx | 32 | T01-write | T01-write |
| 1.1 | host/rx-avail:set | rx-avail (no input of a row divides this rule): set or moving during a run | T01-write | rx | 32 | T01-write | T01-write |
| 1.1 | host/ILL:set | ILL (no input of a row divides this rule): set or moving during a run | T01-write | hyg | 32 | T01-write | T01-write |
| 1.1 | host/OVERRUN:set | OVERRUN (no input of a row divides this rule): set or moving during a run | T01-write | hyg | 32 | T01-write | T01-write |
| 1.1 | host/HIF_ERR:set | HIF_ERR (no input of a row divides this rule): set or moving during a run | T01-write | hyg | 32 | T01-write | T01-write |
| 3.6 | limit/t55min@400:- | the timing of t55min (8,8,16,48) at 100 kHz | limit: the contract has one plan name per timing variant (PROFILE 1.6) and names none for an edge timing at a limit carrier: no chip can be asked for it | - | - | - | - |
| 3.6 | limit/t55min@268:- | the timing of t55min (8,8,16,48) at 149.25 kHz | limit: the contract has one plan name per timing variant (PROFILE 1.6) and names none for an edge timing at a limit carrier: no chip can be asked for it | - | - | - | - |
| 3.6 | limit/t55max@400:- | the timing of t55max (50,20,32,64) at 100 kHz | limit: the contract has one plan name per timing variant (PROFILE 1.6) and names none for an edge timing at a limit carrier: no chip can be asked for it | - | - | - | - |
| 3.6 | limit/t55max@268:- | the timing of t55max (50,20,32,64) at 149.25 kHz | limit: the contract has one plan name per timing variant (PROFILE 1.6) and names none for an edge timing at a limit carrier: no chip can be asked for it | - | - | - | - |
| 5 | limit/mixed:- | the four timing values at different ends of their windows in one row (a start gap of 8 with a write gap of 20) | limit: the contract's timing variants are nominal, all four minima, all four maxima (PROFILE 3.6); no plan name exists for a mix | - | - | - | - |
| 5 | limit/modes:- | fast downlink, the reference-pulse protocols, test mode, a lone start gap | limit: outside the census row (PROFILE 3.1) | - | - | - | - |
| 5 | limit/words:- | the number of TX FIFO words of a command | limit: the plan's tx_format sets the word count, not the row (PROFILE 1.6) | - | - | - | - |
| 5 | limit/pads:- | an input pad moving while the chip must ignore it | limit: the row grammar drives no pad (PROFILE 1.1) | - | - | - | - |
| 5 | limit/push-time:- | a push at another moment than the bench's time line gives | limit: the bench's time line is fixed (PROFILE 1.5) | - | - | - | - |

### t55xx: every bit of every field, both ways (rule T6; the chip sends the other value at that bit of that command)

| Command | Bits (index: name) | Points | With a row | Rows that are the first row of a point | At the first FINAL: points without a row |
|---|---|---|---|---|---|
| write | 0..37 (opcode .. address bit 0) | 75 | 75 | T01-write T02-lock T03-page1 T11-wr-rd T12-wr-wr | 0 |
| pwrite | 0..69 (opcode .. address bit 0) | 139 | 139 | T04-pwrite T05-pwlock T18-f149 T21-pwr-q T28-f149-pwr | 12: 8:0->1 12:0->1 15:0->1 19:0->1 21:0->1 30:0->1 42:1->0 56:1->0 58:1->0 61:1->0 62:1->0 67:0->1 |
| aor | 0..33 (opcode .. password bit 0) | 67 | 67 | T08-aor T20-aor-prd-rd | 33: 1:1->0 2:1->0 3:1->0 4:1->0 5:1->0 6:0->1 7:0->1 8:0->1 9:0->1 10:1->0 11:1->0 12:1->0 13:1->0 14:0->1 15:0->1 16:0->1 17:0->1 18:1->0 19:1->0 20:1->0 21:1->0 22:0->1 23:0->1 24:0->1 25:0->1 26:1->0 27:1->0 28:1->0 29:1->0 30:0->1 31:0->1 32:0->1 33:0->1 |
| read | 0..5 (opcode .. address bit 0) | 10 | 10 | T06-read T10-reset T16-max-q T19-gl | 0 |
| pread | 0..37 (opcode .. address bit 0) | 74 | 74 | T07-pread T14-min-q T20-aor-prd-rd T25-f100-aor T27-f149-chain | 17: 3:1->0 4:1->0 7:1->0 9:0->1 16:0->1 17:0->1 18:0->1 20:1->0 22:0->1 25:0->1 26:0->1 27:0->1 30:0->1 31:0->1 32:0->1 33:0->1 37:1->0 |
| page | 0..1 (opcode .. page) | 3 | 3 | T09-pages | 0 |
| reset | 0..1 (opcode .. opcode) | 2 | 2 | T10-reset | 0 |

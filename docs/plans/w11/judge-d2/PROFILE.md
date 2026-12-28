# Tier-D SD card host and Commodore serial bus controller profile r3 (W11-JUDGE-D2, 2026-12-23; r2 and r1 2026-12-22)

Version note: r3 with correction 1 and correction 2 of the drive-permission table and list repairs 1 and 2
(2026-12-23). No rule text of §2.4 or §3.5 has changed since r3; the lists are closed with list repair 2.

This file is the interface between the judge side and the firmware side for two tier-D protocols (tier-D plan
`docs/plans/w11/tierd/PLAN.md`, owner ruling W9-Q40 (a); census rows `sdcard_sd` and `iec` of
`docs/plans/w11/tierd/CENSUS.tsv`, order 2 and 4): what the chip must do on the pins and what the host must see. It
does not fix how (the program and the configuration are the firmware author's; the plan declares the FIFO word
formats, §1.1). The judge, the peers and the bench are written blind to the firmware (`test/judges/td_d2/`,
`docs/plans/w11/judge-d2/bench/`). Points put to main are §6; each is implemented in the reading marked "r1 uses"
(the three points of r2: "r2 uses"; those of r3: "r3 uses").



### Correction 2 of the drive-permission table and list repair 2 (2026-12-23, after the second blind round; no rule of §2.4 or §3.5 is changed)

The second blind round (`docs/plans/w11/blind-d2r2/`, on the FINAL of correction 1) found one false green of the
table, which main ruled in tier (CHECK-1), and wrong chips that passed every row of the lists (LIST-1, LIST-2).
- **CHECK-1.** The entries that let a DATA pull left from the phase before "end once" (F in `atn-wait`,
  `ack-wait`, `ack-hold`, `talk-hold`; FU! in `turn-ack`) let it stay for the whole phase, and took a pull that
  begins at a phase's very first instant for one that was left. The rules name a release: C1 "release DATA", C7
  "after bit 7: CLK low, DATA released", C8 "the DATA line falls after the chip has released DATA". Correction 1's
  "C7 gives the release no time" was right; "so it need never come" was not: a chip that never releases cannot
  see the acknowledge, nor a device's answer to ATN.
- **What the table is derived from** is now written down (§1.3, D1 to D5), and every one of the 84 entries was
  checked against it, not against the cases: 5 entries have another type (`atn-wait`, `ack-hold`, `frame-wait` /
  DATA: F to **F<**; `turn-ack` / DATA: FU! to **F<U!**; `talk-hold` / DATA: F to **R**), the types F and F!
  themselves are tightened (6 entries keep them: `atn-lead`, `nodev-wait`, `ack-wait` / DATA; `nodev-rel` / ATN
  and CLK; `frame-end` / ATN), 73 entries are unchanged. `COVERAGE.md` part 1b says for every entry by which
  event the state present at the phase's first instant must have ended, or why it may last.
- **What is red now and was green:** the pull of a 0 in bit 7 still on at the chip's next ready to send, ATN
  release or ATN pull (a release at that very instant is late; one clock cycle before it is in time: no source
  gives a number, so only the order is judged); that pull kept on as the DATA pull of a turnaround; a DATA pull
  left from before the ATN pull still on at ready to send; any DATA pull that begins at the first instant of
  `atn-lead`, `atn-wait`, `nodev-wait`, `ack-wait`, `ack-hold`, `talk-hold` or `frame-wait`. What stays green:
  everything correction 1 made green (the zero-delay device; the release 50 ns after the CLK pull and the pull
  again 22.7 us later; a pull exactly at the ATN release).
- **List repair 2 (the last; the lists are closed after it).** SD: D22 to D25; serial bus: C15 to C18 (§2.8,
  §3.9: what each is for). The old lines are unchanged byte for byte; the bench is unchanged. The enumeration has
  a kind "later" for the wrong chips of the second round that show only at a later visit of a state (§4.2); the
  random rows have a generation 2 that draws what the three rows showed generation 1 could not (§4.1).

### Correction 1 of the drive-permission tables (2026-12-23, after fix 2; no rule of §2.4 or §3.5 is changed)

The first correction of the tables since they were written. Main ran the lists on the frozen firmware with the r3
judge: one mandatory row was red, C07-fastdev (every device delay 0), in `tim`, by the entry `turn-ack` / DATA.
Main asked for a decision from the sources, table or chip. **The table was wrong.**
- The dump: the chip pulls CLK at the end of bit 7 of the byte tagged TURN (0x6F: bit 7 is 0, DATA pulled) at
  10,115,550 ns; the device's data accepted is 1 ns later (the phase begins); the chip releases the DATA pull of
  bit 7 at 10,115,600 ns (two clock cycles after its CLK pull), pulls DATA again at 10,138,300 ns and releases ATN
  at 10,138,325 ns (T_R 22.774 us). The DATA line is low throughout (the device holds it).
- The sources: C7 "after bit 7: CLK low, DATA released" gives the release no time; C11 gives a latest instant for
  the DATA pull of the turnaround ("no later than it releases ATN") and speaks of the DATA **line**; the computer
  itself releases DATA after every bit, bit 7 included (KRN L86-L89: one store releases DATA and pulls CLK), and
  pulls it again for the turnaround (L135). The entry (U!: "becomes pulled at most once, stays pulled") held only
  where the device accepts after that release; it forbade a release the rules allow.
- The form: a phase that begins at an event of the peer can begin while the chip still holds what the phase before
  allowed. **Every entry of both tables (63 + 21) was looked at for it**; the list, with what begins each phase,
  what the chip may still be finishing and the verdict of each entry, is `COVERAGE.md` part 1b. Two phases begin
  at an event of the peer (`ack-hold`, `turn-ack`: the device's data accepted); one entry was wrong.
- The change: `turn-ack` / DATA is now **FU!** (§1.3): a pull left from the phase before may end once; from then
  on as before (at most one pull, held, there when the phase ends). In the same entry: a DATA pull at the very
  instant of the ATN release was "late" under U!; C11 says "no later than", so it is in time now (1 ns after the
  ATN release stays red). No tolerance is used. Still red: no pull by the ATN release, any release after the chip
  has pulled, the DATA line high in the phase (`tim`, C11).
- The lists are unchanged. The enumeration (§4.2): one label moved, `turn-ack` / DATA / released for the whole
  phase (so pulled exactly at the ATN release), from red to legal; uncovered stays 0.

### What changed in r3 (2026-12-23, fix 2 of this judge; dispatch `DISPATCH-fix2.md`)

r3 was written **after firmware runs and after a blind round**: a firmware had passed every row of r2 on the RTL
and at gate level, and an independent tester (`docs/plans/w11/blind-d2/`) had then shown three wrong chips that r2
passed in every column and one right chip that r2 called wrong (findings F1 to F4 of the dispatch). Every change
below was decided from the rule texts of r2 and the sources, not from what the firmware does: the judge author
has not seen the firmware; the tester's kept dumps of it were judged again only after the tables were written
(`raw/fix2-rejudge-*.txt`). No rule text of §2.4 or §3.5 asks more of a chip than r2's did, with the one
exception named in the last row but one; what changes is that the judge now looks where the rule texts already
spoke.

| What | r2 | r3 | Why, with the source |
|---|---|---|---|
| Where a rule says the chip releases a line or sends nothing (F1; the tester's question Q2, ruled by main: "the rule text is the contract; where it says the chip sends nothing or releases a line, the column checks the whole interval, not the sampling instants") | the judge looked at instants: the CLK rises (SD), the events of a byte and the end of the run (serial bus). A serial-bus chip that pulled CLK for 70 us while it was the listener passed every column | **drive permission** (§1.3, §2.10, §3.11; the tables are `COVERAGE.md` part 1): for every phase of an exchange and every line, what the chip may do for the whole phase; one check over every phase of every run. Serial bus: 21 phases x 3 lines; SD: 7 phases x 3 | C11-C12: after the turnaround the device is the talker and owns CLK (PRG fig F19-F22); H11 "CMD stays 1" |
| Serial bus, a row without a device (F2) | only the time of the ATN release was judged (C2). A chip that never pulled CLK, released it after 500 us, or pulled DATA during the wait passed | the phases `nodev-wait` and `nodev-rel`: CLK pulled until 1000 us after the ATN fall and released by 2000 us, DATA not pulled, nothing pulled again | C1 (pull CLK, release DATA) and C2 (release ATN **and CLK** no earlier than 1000 us) as r2 words them; KRN L42-L46 |
| C10, the record `ok` (the tester's question Q1) | "then push the record `ok`" was not checked | the record `ok` of an IDLE byte is not in the RX FIFO before that byte's idle instant: the pop frame that took it must not have ended before the idle instant (`tim`) | the rule's own "then"; the computer returns to its caller, with the status, only after it has released the three lines (KRN L175-L184: `SCATN`, the delay, `CLKHI`, and the jump into `DATAHI`, whose return is the routine's) |
| Values of a run that the plan could set (F3) | the bench took `poll_gap` and `end_after` from the plan: a plan with `end_after` 3000 ended the run before a retry that came after the end record | §1.4: both are the profile's (1,000 and 20,000 cycles); the bench records what a plan says and does not use it; the judge measures the quiet time in the dump and is red (`hyg`) under 20,000 cycles | a value from the side under test must not decide what the judge gets to see |
| SD, the card and the expected stream (F4; the tester's question Q3) | two state machines: the card on the bench answered by its state, `sd_spec.expect` assumed that the card answers whatever the ideal sequence sends. With a line error on the busy bit of an R3 they disagreed and a right chip was called wrong | one state machine, `sd_spec.card_respond`, for the card on the bench, the expected stream and the number of words the bench waits for. Q3: a card in the Ready State answers neither a further ACMD41 nor its CMD55 | PLS L4751-L4753 (an illegal command: no response, no state change), Table 4-35 (L5628-L5725): ACMD41 only in idle (L5697-L5702), CMD55 "-" in ready and ident (the class 8 row, L5686), CMD2 only in ready (L5639) |
| SD card model, CMD55 in the Ready and Identification States | answered with R1 | **no response** (an illegal command) | Table 4-35 as above. This changes what the card on the bench does in one situation: a chip that repeats CMD55 after the card is ready (a line error on the busy bit read as busy). The tester's kept run S46 was made with the r2 card and is red under r3 for that reason alone (§6 Q-D2-15) |
| H11 after the end | "send no further start bit; CMD stays 1", judged at the rises | the CMD line is never low from the end of the exchange to the end of the run (phase `end` of §2.10); H2 and H12, which are worded at the rises, stay as they are | ruling Q2; a card samples CMD at the rises (PLS Fig. 6-10), so before and between commands a level between two rises is not laid down (§5) |
| Rows (F2's second half: "a list whose classes are cut from sentences") | 18 SD rows, 14 serial-bus rows, chosen by reading the rules | the lists are held to a stated fault model (§5) and measured by a script: `d2enum.py` takes the points of the specification model, builds the model chip wrong at one point, and prints the mandatory row that is red on it (§4.2; `COVERAGE.md` part 2). **Three SD rows added after the 18** (D19 to D21, §2.8); the serial-bus list is unchanged: every generated chip was red on a row it already has, equivalent, legal or a limit | the dispatch of fix 2, addition 2 of main |
| Random rows | none | `randrows.py` (§4.1): legal rows of both row grammars from a seed, for a held-out run by main | the owner's ruling of 2026-12-23 |

**What r3 asks of a chip that r2's judge did not check** (the rule texts are r2's, except the CMD55 row): no
CLK pull while it is the listener; ATN held and DATA not pulled in the phases of §3.11 marked P, R, U, F; in a
row without a device CLK low through the first 1000 us; no record `ok` before the idle instant; the CMD line
high for the whole time after the end. A frozen-firmware run that such a check turned red would have been sent
to main with the row, the interval and the rule, and the table left as it is; none did (§4, "Kept runs").

### What changed in r2 (2026-12-22, fix 1 of this judge; dispatch `DISPATCH-fix1.md`)

r2 was written **after the first run of a firmware on the RTL**, which was red on three serial-bus rows (C03, C07,
C08). The run showed two places where the r1 judge and the r1 words parted; they were decided from the sources
below (the Guide's table and figure, the computer's own code), not from what a firmware did or does. Only §3
(serial bus) changes: rules C2, C3 and C10 of §3.5, one behaviour of the device model (§3.6), the reference
controller's switches (§3.8), one more peer-calibration list (§4), limits (§5) and three points for main (§6
Q-D2-12 to Q-D2-14). §1 and §2 (SD) are r1's. The row lists `lists/iec.txt` and `lists/iec-opt.txt` are unchanged.

| What | r1 | r2 | Why, with the source |
|---|---|---|---|
| C10, after a byte tagged IDLE | "release CLK and DATA too, within 1000 us of the data-accepted fall". The judge measured the CLK release as a time and looked at the chip's DATA pull at **one instant**, data accepted + 1000 us | there must be an instant, not before the ATN rise and at most 1000 us after the data-accepted fall, at which the chip pulls none of the three lines (the idle instant). What the chip pulls after it belongs to the next byte and is judged by that byte's rules. **No minimum time between two commands** | the r1 judge was not the r1 rule: a chip that had released all three lines 22.8 us after data accepted and was sending a 0 bit of the next command byte 1000 us after it was called red. A minimum bus-idle time is in neither source: the table has no row for it (PRG tab T2-T17), and in the computer's code neither the release of the bus (KRN L175-L184) nor the routines that pull ATN for the next command (KRN L28-L38, L161-L165) contain a wait |
| C2, the device's answer to ATN | "the DATA line is low at any time up to 1000 us after the ATN fall" | the answer is a DATA pull of the device that **begins after the ATN fall** (at most 1000 us after it), or, where the device's DATA pull is older than the ATN fall, the DATA line still low **1000 us after the ATN fall**. A low that is left on the line from the byte before is no answer before that | see below |
| C3, ready to send for the first byte after an ATN fall | "not before DATA is low" | not before the device's answer (C2) | see below |
| Device model at its answer to ATN (§3.6) | waited for a CLK pull of the controller and then for the CLK release; a ready to send given before its answer was never seen, and the row hung until its budget | reads the level of CLK: a CLK that the controller has held low since the ATN fall and released again is taken as ready to send; the row completes, and `tim` (C3) names the fault | a model that needs to see the CLK edge made the row hang instead of naming the rule. The figure labels the CLOCK rise "talker ready-to-send" (PRG fig F2-F3, F9); whether a device that gets there late reads the level or needs the edge is not in the sources (no device's code is among them), so the contract forbids the early ready to send (C3) and the model reads the level |
| A row that does not finish (`rx`) | "not finished inside the row's budget (N cycles after START)" | the same finding also says where the bus stood when the run was cut (the three levels and who pulls, the last change, the bytes the device has received and sent) | the reason must name the place; the bench still runs such a row to its budget (§5, Q-D2-13) |
| Reference controller, peer calibration (§3.8, §4) | one controller (the C64's habits) | row switch `ref=KNOB:US,...` and `lists/hostcal-iec-ref.txt`: the controller of the firmware's first run (red in `tim` by C3, the row completes) and the earliest controller r2 allows (green) on the bench | the dispatch's test list |

**C2 and C3 are stricter for the chip than the words of r1 in one case, and this was changed after a firmware
run.** The case: an ATN fall that finds the DATA line already low because the listener still holds its data
accepted of the byte before (in the rows, where the device model holds its data accepted until the next ready to
send: every UNLISTEN that follows data bytes or a byte sent with REL: C01, C03, C04, C06, C07, C08, C12, C13,
P03). By r1's words a chip could take that old low for the answer and signal ready to send at once; by r2 it must
not signal ready to send before 1000 us after that ATN fall. In the first RTL run (the firmware author's reading
of the pin log, as the dispatch gives it) the chip signalled ready to send 110 us after such an ATN fall; the
device model of row C08 answered ATN after 990 us, had not seen the early ready to send, and the row hung. Why
the rule changes and not only the model:
- The table gives the device up to 1000 us to respond to ATN ("ATN RESPONSE (REQUIRED)", T_AT, PRG tab T2; over
  the maximum: device not present, T18). The response is the device's reaction to ATN. A DATA line that is low
  from before the ATN fall is the listener's data accepted (PRG fig F6-F7, F10-F11), which it holds until the
  next ready to send; it says nothing about ATN. (The judge author's reasoning from the figure, not a quoted
  sentence: until a device has noticed ATN, a CLK rise is to it the talker's ready to send for the next data
  byte, PRG fig F11, and the command byte that follows is at risk.)
- The figure's panel for a byte under attention draws DATA hatched from the ATN fall to the end of T_AT and the
  CLOCK rise (ready to send) after the end of T_AT (PRG fig F1-F3 and F25, read from the page image).
- The computer's own code never takes an old low early: it pulls ATN (KRN L36-L38), pulls CLK and releases DATA
  (L41-L43), waits 1 ms (L44; L286-L292), and only then looks at DATA, once and debounced (L46-L48; L280-L284):
  high is device not present (L49, L105-L106), low is followed by the CLK release, ready to send (L50). It does
  so before every byte it sends under ATN (the secondary addresses enter at the same place, L118-L119,
  L130-L131). And an old low at an ATN fall is no rare corner on this bus: the routine that sends UNLISTEN first
  sends the buffered last data byte (KRN L171-L172, L11-L22) and goes on to the ATN pull without a wait
  (L24-L38), so its ATN fall can find the listener's data accepted still on the DATA line (after an EOI byte the
  listener keeps it at least 60 us, with no maximum: T_FR, PRG tab T17, fig F16-F17).
- Kept from r1 (Q-D2-9, accepted by main): the chip need not wait the full 1000 us when it sees the device
  answer: a DATA fall seen after the ATN fall is the answer at once. Whether that should stay is Q-D2-12.
What a chip can do to keep C2 and C3: go on when it sees the DATA line fall after the ATN fall; where it sees no
fall, look at the DATA line 1000 us after the ATN fall (low: go on; high: device not present). Or simply do what
the C64 does: wait 1000 us after every ATN fall, then look once.

Sources (first-hand; excerpts with line numbers in `raw/`; URLs and sha256 in `raw/sources.txt`):
- `PLS Lnnnn`: SD Specifications Part 1, Physical Layer Simplified Specification Version 6.00 (2017; sha256
  8650219...6fd2, the file the census read): sections 4.2, 4.3.13, 4.4, 4.5, 4.7, 4.9, 4.10.1, 5.1, 6.4.1, 6.6.6;
  r3: 4.6.1 and 4.8 (Table 4-35), from the same file fetched again on 2026-12-23 (sha256 equal).
  `raw/sd-pls-6.00-excerpt.txt`. **Section 4.12 "Timings" is blank in the simplified specification** (PLS
  L6510-L6511; also in Versions 2.00 and 3.01): §6 Q-D2-1.
- `A2 Lnnnn`: SD Specifications Part A2, SD Host Controller Simplified Specification Version 3.00 (2011; sha256
  1e35379...f213): what a host controller checks in a response and when it times out.
  `raw/sd-host-a2-3.00-excerpt.txt`.
- `TSD Lnnn`: a card data sheet with the bus timing table (Transcend 16GB microSDHC; sha256 fbbd102...69d1): the
  identification-mode output delay. `raw/card-datasheet-excerpt.txt`.
- `PRG Lnnnnn`, `PRG tab Tn`, `PRG fig Fn`: Commodore 64 Programmer's Reference Guide (1982; sha256 2443142...693d,
  the file the census read): chapter 6 "Serial bus timing" table and Figure 6-4, transcribed from the page images
  (`raw/c64-prg-figure-6-4.txt`; the table agrees with the census transcription), and text lines
  (`raw/c64-prg-excerpt.txt`).
- `KRN Lnnn`: Commodore's KERNAL source of the C64, file `serial4.0` (sha256 edb9bfd...e0db): the command codes,
  which the Guide's text does not print (§6 Q-D2-7); in r2 also what the computer does after an ATN fall and
  after the last byte of a command (L11-L50, L118-L131, L161-L184, L280-L292). `raw/c64-kernal-serial-excerpt.txt`
  (the lines r2 cites are appended at its end). For r2 the file and the Guide's PDF were read again from the
  fetched copies; their sha256 equal `raw/sources.txt`.
- `SRD sd Lnnn`, `SRD iec Lnnn`: libsigrokdecode 0.5.3 decoders `sdcard_sd` and `iec` (the deb pinned in
  `env/judge/Dockerfile`, sha256 b8d9d06...26fa), `pd.py` line numbers. `raw/sigrok-sdcard_sd-iec-0.5.3.txt`.

## 1 Common to both protocols

- Clock 40 MHz (25 ns). Host link and loading as the G-C bench, host model the good A.2.4 host of seed
  `gcplan.GC_SEED`. Times: ns at the pads, from edge 0 (the rising clock edge at which the reset synchronizer
  releases; adapter.py). START = the host's START frame of core 0.
- In both protocols **the chip is the master**: it makes the SD clock; it is the controller of the serial bus. The
  peers (a card model, a device model) only react to what the chip drives. No peer action is timed from START.
- Pads not named in a protocol's pin table stay quiet: `uo_out[0..6]` = 0 and every other `uio_oe` = 0 from edge 0
  to the end (column `drv`). `ui_in[4]` (LISTEN) and the other `ui_in` bits are held 0 by the bench.
- Hygiene (column `hyg`): FLAGS ILL = 0 and OVERRUN = 0 of every loaded core, CHIP_STAT OP_REJ = 0, HIF_ERR = 0,
  no pad-monitor error; and the plan rules of §1.2.
- Evidence label (tier D, TD-5): "written after the freeze; taken in public-beacon order from the third-party
  decoder list". Third-party decode: sigrok `sdcard_sd` and `iec` (column `sig`); everything else is spec-derived
  (named so in §2.9 and §3.10).
- A row's line view: a pad's line level is `uio_out` where `uio_oe` = 1, else the outer level `uio_ext` (push-pull
  pads, SD); the wired AND of the chip's pull (`uio_oe` = 1 and `uio_out` = 0) and the outer level (open-drain
  pads, serial bus).
- Run length. The bench stops a row 20,000 cycles (r3: fixed, §1.4) after it has popped the row's end record
  (§2.6, §3.7), or at the row's budget B = 2 x D + 20,000 cycles after START, whichever comes first; D is the duration of the same
  row with the reference master of this profile (`sd_ref`, §2.7; `iec_ref`, §3.8), printed per row by the bench.
  A chip that is not finished at B fails the row (column `rx`). The factor 2 is the profile's.

### 1.1 The plan (JSON; `fw/sdhost/plans/NAME.json`, `fw/iec/plans/NAME.json`; a name with a `/` is a repository path)

The schema of `docs/plans/w11/judge-c4/PROFILE.md` §1.1, loaded the same way:

```json
{"plan": "NAME", "clk": 25, "words": [16-bit program words of core 0],
 "cfg_bursts": [[ADDR, [values]], ...], "chip_cfg": [[ADDR, [values]], ...], "regs": [[INDEX, VALUE], ...],
 "cores": [{"core": 1, "words": [...], "cfg_bursts": [...], "regs": [...]}],
 "prefill": [TX FIFO words of core 0 pushed before the row's words],
 "poll_gap": 1000, "end_after": 20000, "final_reads": [RA, ...],
 "tx_format": {...}, "rx_format": {...}}
```

- `cores` (optional): further cores (1, 2), each loaded like core 0 and started before core 0, in list order;
  core 0's START is the bench's start mark. TX words go to core 0 and RX records are read from core 0 only.
- `prefill` (optional, default none): constants, the same for every row, pushed before the row's words (§2.6,
  §3.7). `prefill` plus the row's words must fit the TX FIFO (8 words): nothing is pushed after START.
- RX is drained by polling: from START to the end of the run the bench sends XFER frames that pop up to 8 words
  of core 0, one after the other with 1,000 idle cycles between two frames (r3: fixed, §1.4; a plan's `poll_gap`
  is recorded and not used). The plan has no timed actions. A chip that loses a word because the FIFO was full fails `hyg` (OVERRUN) and `rx`.
- `end_after`: r3: not used (§1.4); the quiet time is 20,000 cycles. After it: the final reads, FLAGS, the RX drain (everything
  still in core 0's RX FIFO is popped and judged), CHIP_STAT and HIF_ERR.

### 1.2 What the host may do and what the chip must do itself (both protocols)

The host (the SPI link) loads the program, the configuration and the registers of the plan, pushes `prefill` and
the row's TX words **before START**, starts the cores, and pops RX words. **That is all.** The host pushes nothing
after START, never reads the chip to decide anything, and computes nothing from what the peer sent. A plan with a
`push` or any timed action fails `hyg`. Every row of a list runs the plan the list names for it: `init` for SD
(`init100` for the one limit-rate row), `bus` for the serial bus (`bus-fast` for the one limit-rate row). A
limit-rate plan must have the same `words` (all cores) as the nominal plan and may differ only in `cfg_bursts`,
`chip_cfg`, `regs` and `prefill` values (checked by the runner, column `hyg`): the same program at another rate.

What the row gives the chip through the host, and nothing more:
- **SD**: one TX word, the CMD8 argument's low 12 bits `0x1PP` (voltage 0001, check pattern PP; PP differs from
  row to row). No command, no argument other than that, **no CRC**, no decision. The chip builds every command,
  **computes every CRC7 itself**, checks the CRC7 of the responses, decides the version branch after CMD8,
  **decides the ACMD41 loop itself** from the busy bit of each response, detects a missing response by counting
  its own clocks, and stops by itself on an error. (CRC7 has 7 bits and the polynomial x^7 + x^3 + 1; the bit
  engine's CRC is configurable from 1 to 16 bits with a free polynomial, isa.md CRC_W and CRC_POLY, configuration
  addresses 0x0D and 0x09, so the role does not need a host-side CRC. The check pattern is a row parameter exactly
  so that the rows show it: one plan, and a CRC7 that depends on a value the plan does not contain.)
- **Serial bus**: up to 8 TX words, each one byte to send plus five tag bits that say what kind of byte it is
  (§3.7): sent under attention or as data, the last data byte (EOI), and what follows the byte (release ATN, turn
  around and receive, release the bus). The host knows these the way a program calling the C64's KERNAL knows them
  (LISTEN, SECOND, CIOUT, UNLSN, TALK, TKSA, ACPTR, UNTLK). Everything on the wires is the chip's: ATN, every
  handshake and its timing, the bit clock, the EOI signalling in both directions, the turnaround, the
  device-not-present decision, receiving and the frame acknowledge. The host does not reverse bits, does not send
  timing values per byte, and does not tell the chip how many bytes the device will send.

### 1.3 Drive permission (r3; both protocols)

For every line the chip can drive and every phase of an exchange (each stretch of time between two protocol
events, the time before the chip's first action and the time after the end included) the profile says what the
chip may do on that line **for the whole phase**: must pull, must not pull, may pull once, may release once, or
"not judged here" with the reason. The tables are data of the specification model (`sd_spec.PERM`,
`iec_spec.PERM`), printed in `COVERAGE.md` part 1 by `d2cover.py`; §2.10 and §3.11 describe them. One check
(`d2perm.check`) runs over every phase of a run and every change of every line.
- The phases are cut at the events the judge already follows (the clock edges and tokens of SD; the walk's events
  of the serial bus). **When** an event happens is the business of the timing rules (`tim`); what every line does
  **between** two events is the business of the table. A phase is the interval [from, to): a change exactly at
  its start is the state it starts with; a change exactly at its end belongs to the next phase.
- A must-not entry cites the rule of §2.4 or §3.5 that forbids the drive. Where the sources are silent the entry
  is "allowed, not judged" and says so: r3 is not stricter than the sources (§5 lists these).
- A phase that is not in the table, a line without an entry, or phases that do not cover the run from time 0 to
  its end stop the judge with an error (`rc`): never a silent "allowed". The offline tests check that every row
  of the lists is covered and that every phase of the tables is reached.
- A violation is reported in the column its entry names: `drv`, or `tim` where the phase is bounded by a time of
  the profile (the 1000 and 2000 us of C2) or the entry restates a rule that `tim` already judges (C11, X2).
- (Correction 1.) **What a phase inherits.** A phase that begins at an event of the peer can begin at any instant
  of the phase before it: the chip may still hold what that phase allowed (the end of a bit, a pull it is
  entitled to release). The entry of the new phase must allow it. Where a rule gives the instant by which the
  chip must have finished (a time, or the order of two edges of the chip) the entry stands on that rule; where
  no rule gives a time the entry is worded so that it needs none: type **FU!** (replaced by F<U! in correction
  2, below), "a pull left from the phase before (on just before the phase and at its start) may end once; from
  then on: at most one change, to pulled, and pulled when the phase ends (a pull exactly at the end is in
  time)". No tolerance is used. Every phase of
  both tables says what begins it (an edge of the chip, an event of the peer, an instant counted from an edge of
  the chip, time 0), and every entry what the chip may still be finishing there (`COVERAGE.md` part 1b); two
  offline tests hold this against the reference runs of every row (a phase that began at an edge of the peer
  without the table saying so fails) and against `d2perm.inherits` (two entries that meet at an event of the
  peer).
- (Correction 2.) **What the table is derived from.** Every entry is checked against these five, not against
  cases:
  - D1. An entry says what ONE rule says about ONE line between the two events that bound the phase. "Allowed"
    exists in two forms only: not judged here because a named rule of `tim` judges every change of the line in
    that phase, or the sources are silent (a limit of §5).
  - D2. Where the rule fixes the line's state for the phase (P, R), the state holds from the phase's first
    instant to its last. A change AT the first instant belongs to the phase: a pull that begins there is a pull
    of the phase, not something left from the phase before.
  - D3. A state LEFT from the phase before is allowed only where a rule entitles the chip to still hold it (the
    pull of a 0 in bit 7: C7; DATA before a byte under ATN: C1, KRN L42-L43), and it has an end: it must have
    ended BEFORE the chip's next action that depends on what the line it covers was to tell the chip (C8 is the
    model: "the DATA line falls after the chip has released DATA"): before ready to send after an ATN pull (C2,
    C3: the device's answer is on DATA); before the next ready to send, the ATN release or the next ATN pull
    after a byte (C8, C3, C9, C1: data accepted is on DATA); before the chip's own DATA pull of a turnaround (C8,
    C11); before the chip gives up on a frame (C8). A release at the very instant of that action is late. Where
    a rule names an instant instead of an action (C2: 1000 and 2000 us; H6: the second CLK fall), by that
    instant, the instant included. No time is used that no source gives: only the order of two edges of the
    chip is judged, so a release one clock cycle before the action is in time.
  - D4. A phase that begins at an event of the peer can begin at any instant of the phase before it: what that
    phase's entry lets the chip still have pending, the new phase's entry must allow (correction 1), until the
    end D3 gives it.
  - D5. A state a rule demands "no later than" an event of the chip (the DATA pull of a turnaround by the ATN
    release: C11) may begin at that very instant.
  The types that carry this: **F** "a pull that is on BEFORE the phase begins may go on and may end once;
  nothing else" (its end is then in the entry of the phase after); **F!** "as F, and released by the instant
  that ends the phase"; **F<** "as F, and released BEFORE the event that ends the phase"; **F<U!** "a pull left
  from the phase before MUST end, once; then at most one change, to pulled, and pulled when the phase ends (a
  pull exactly at the end is in time)". T_BB and T_R stay measured from the device's DATA pull, as before (§5).

### 1.4 Values of a run and who sets them (r3)

Every value that the bench or the judge takes from the plan file (the side under test) or from the list line,
and that could change a verdict:

| Value | From | r3 | If the plan says otherwise |
|---|---|---|---|
| quiet time after the pop that completes the row's stream (`end_after`) | r2: the plan (0 to 200,000; default 20,000) | **fixed: 20,000 cycles** (`d2util.END_AFTER`) | recorded in `result.json` (`info.plan_ignored`), not used. The judge measures the quiet time (the dump's end against the bench's `s_r + end_cycle`): under 20,000 cycles is red in `hyg` with its own reason, whoever made the run |
| idle cycles between two pop frames (`poll_gap`) | r2: the plan (0 to 100,000; default 1,000) | **fixed: 1,000 cycles** (`d2util.POLL_GAP`) | recorded, not used; a result that does not carry the bench's mark `info.fixed` (a bench before r3) with a plan that sets another value is red in `hyg` |
| the number of RX words the bench waits for | the bench: the row's expected stream (`sd_spec.expect`, `iec_spec.expect`) | unchanged; r3: computed with the card's own state machine (§2.5) | not a plan value |
| the budget B = 2 x D + 20,000; `--budget N` | the bench: D from the reference master on the row; N from the list line | unchanged | not a plan value |
| the clock period `clk` | the plan | must be 25 | the bench refuses the plan (`rc`) |
| the rate of a limit row | the list line (`rate=`); the plan named by the list line | unchanged: the limit plan must have the nominal plan's program words (`hyg`) | red in `hyg` |
| `rx_format`, `tx_format` | the plan | checked: six different values and `none` outside the range of a response's first word (SD); record classes that exclude each other, tag bits that do not overlap (serial bus) | red in `rx`; an invalid `tx_format` stops the run (`rc`) |
| `prefill` | the plan | constants pushed before the row's words; together at most 8 words | the bench refuses (`rc`) |
| `final_reads` | the plan | register reads after the quiet time; a host read changes no state (isa.md §1.4) and the judge does not use the values | none needed |
| `frames_budget` (a key of the G-C bench that this bench does not document) | the plan, default 20,000 frames | a smaller value can only stop a run early with an error (`rc`); a larger one has no effect on what is judged | - |
| a timed action (`actions`) | the plan | none allowed (§1.2) | red in `hyg` |
| program, configuration, registers, further cores | the plan | the thing under test | - |

## 2 SD card host (SD mode, command line)

### 2.1 Role and scope

| Item | Value | Source |
|---|---|---|
| Role | the host of one SD memory card in SD mode: drives CLK and CMD, reads the card's responses on CMD | census row `sdcard_sd` (role, 2 lines); PLS L2187-L2193 |
| Mandatory set | card identification from power-up to the Stand-by State: >= 74 clocks, CMD0, CMD8, CMD55 + ACMD41 until ready, CMD2, CMD3 | dispatch; PLS L2195-L2203, L2209-L2237, L2319-L2348, L11480-L11489 |
| Clock | identification clock rate fOD: at most 400 kHz; 100-400 kHz where a continuous clock is required; the host may stop the clock | PLS L2192-L2193, L4625-L4631; TSD L197, L219 |
| CMD line | push-pull on both sides (no open-drain mode in SD memory cards); one card on its own CMD line | PLS L4853-L4855, L2190 |
| Command | 48 bits, first bit first: start 0, transmission 1 (host), index (6), argument (32), CRC7, end 1 | PLS L4860-L4877 |
| CRC7 | G(x) = x^7 + x^3 + 1, zero start value, over the first 40 bits (start bit to argument); examples CMD0 -> 1001010, CMD17 -> 0101010 | PLS L4673-L4681, L4699-L4700 |
| Responses | first bit first: start 0, transmission 0 (card); R1, R6, R7: 48 bits with CRC7; R3: 48 bits, CRC field 1111111, not protected; R2: 136 bits, bits 127-1 = CID with its internal CRC7 | PLS L5735-L5741, L5754-L5760, L5776-L5782, L5794-L5800, L5807-L5816, L5831-L5840 |
| Not the chip's | data lines (no DAT0 row is built in r1, §5), CMD7 and CMD13 (optional rows, §2.8), voltage switching (CMD11, S18R = 0), SDIO, SPI mode, more than one card, UHS | dispatch (optional), §5 |

### 2.2 Pins

| Line | Pad | Direction | Bench |
|---|---|---|---|
| CLK | `uio[0]` | chip -> card | push-pull pad model (`od_mask` bit 0 = 0), bench pull level 0 (`dflt` bit 0 = 0); the bench never drives it |
| CMD | `uio[1]` | both | push-pull pad model with output enable, bench pull level 1 (`dflt` bit 1 = 1): the chip drives both levels while `uio_oe[1]` = 1; the card model drives through the outer level while it answers; nobody driving reads 1 |
| DAT0 | `uio[2]` | card -> chip | reserved for data rows; no r1 row uses it; pull level 1, `uio_oe[2]` = 0 always |

Autonomy declaration (GD-FROZEN §3.1): `peer_inputs` = `uio_in_1`; `chip_outputs` = `uio_0`, `uio_1`;
`bit_time_ns` = 2,500; `clock_period_ns` = 25.

Words used below. A **rise** / **fall** is an edge of the CLK line. A **bit** on CMD is the CMD line level at a
rise (the card samples there, PLS L11677-L11687; the sigrok decoder does the same, SRD sd L403). A **token**
starts at the first rise with CMD = 0 after a rise with CMD = 1 (its start bit) and is 48 or 136 rises long. The
**gap** of a response is the number of rises strictly between the end-bit rise of the command and the start-bit
rise of the response.

### 2.3 Rates (TC-3)

- Nominal: plan `init`, 400 kHz: period 2,500 ns = 100 chip cycles. This is the census row's rate and the
  specification's maximum in identification mode: no faster row exists inside the specification's range.
- Limit row: plan `init100`, 100 kHz: period 10,000 ns = 400 chip cycles, the lower end of the range for a
  continuous clock (PLS L4630). §6 Q-D2-6.
- The chip's own limit is not what binds here: a response bit is valid for all but 50 ns of a 2,500 ns period
  (H7), against a pad-to-program latency of 3-5 cycles (LIMITS.md L1). Whether the identification sequence, the
  CRC and the checks fit three cores of 256 words is not settled by this profile: it is the firmware author's to
  report (TD-4: a program that does not fit is reported as "attempted, failed" with the numbers).

### 2.4 What the host must do (H) and must not do (N)

The sequence. P = the row's check pattern; A = the ACMD41 argument.

1. At least 74 rises with CMD = 1 (H2).
2. CMD0, argument 0x00000000. No response exists.
3. CMD8, argument 0x000001PP. Response R7, or none.
4. CMD55, argument 0x00000000 (RCA 0x0000), response R1; then CMD41, argument A, response R3. A = 0x40FF8000
   (HCS = 1, voltage window 2.7-3.6 V = OCR bits 23-15) if CMD8 was answered and accepted; A = 0x00FF8000 (HCS = 0)
   if CMD8 was not answered. Step 4 is repeated, with the same A, while the R3's bit 39 (OCR bit 31, the busy bit)
   is 0.
5. CMD2, argument 0x00000000, response R2 (136 bits).
6. CMD3, argument 0x00000000, response R6. End: the card is in the Stand-by State; the chip sends no more.

| Rule | The chip must | Source |
|---|---|---|
| H1 | drive CLK (`uio_oe[0]` = 1) from its first rise to the end of the run; every period (rise to rise) >= 2,500 ns; high and low time each >= 10 ns. Inside a command token (start-bit rise to end-bit rise) every period is in the plan's band: 2,500-2,750 ns (`init`), 9,000-10,000 ns (`init100`). Between tokens a period may be longer (a stopped clock is allowed) | PLS L2192-L2193, L4618-L4619, L11691 (Fig. 6-10/6-11: 10 ns); TSD L197-L199; the bands are the profile's |
| H2 | give at least 74 rises with CMD = 1 at every one of them before the first start bit | PLS L11480-L11481, L11549 |
| H3 | send the commands of the sequence above, in that order, each 48 bits: 0, 1, index, argument, CRC7, 1 | PLS L2212-L2237, L2320-L2348, L4526-L4566, L4863-L4877; arguments: L2463-L2476 (ACMD41), L5088-L5093 and L5337 (stuff bits, sent as 0: the profile's), L2234-L2235 (RCA 0x0000) |
| H4 | compute the CRC7 of every command itself (§1.2) | PLS L4670-L4681 |
| H5 | while it drives CMD (`uio_oe[1]` = 1): change CMD no later than 5 ns before a rise and no earlier than 5 ns after a rise (set-up and hold of the card's input) | PLS L11677-L11687 (Fig. 6-10); TSD L203-L204 |
| H6 | release CMD (`uio_oe[1]` = 0) no later than the second fall after the end-bit rise of a command that has a response, and keep it released until the response's end-bit rise or, with no response, until the 65th rise after the command's end-bit rise; never drive CMD against the card (both driving, different levels) | PLS L4853 (push-pull); the gap of 2 (§6 Q-D2-1) |
| H7 | accept a response whose gap is anything from 2 to 64, and whose bits change anywhere from 0 to 50 ns after a fall (each bit is then stable until the next fall): the chip samples each response bit later than 50 ns after one fall and no later than the next fall. 48 bits, or 136 after CMD2 | A2 L3675-L3677 (64 clocks); TSD L217-L218 (0-50 ns in identification mode); PLS L11701-L11711 (Fig. 6-11: 14 ns, default speed; hold 0 ns); gap 2: §6 Q-D2-1 |
| H8 | detect a missing response: no start bit at any of the 65 rises after the end-bit rise. After CMD8 this is a legal card (Version 1.x): go on with step 4 and HCS = 0. After CMD55, CMD41, CMD2 or CMD3: stop (H11). The next start bit must not come before those 65 rises have passed | A2 L3675-L3677; PLS L2223, L2326-L2327, L2380-L2400 (Fig. 4-2); A2 L6455-L6456, L6486, L6493 |
| H9 | check the CRC7 of every R7, R1 and R6 response (over its first 40 bits), and in R7 the echo: bits 19-16 = 0001 and bits 15-8 = P. Wrong CRC7: stop. Right CRC7 and wrong echo: stop (unusable card) | PLS L4670-L4674, L5740, L5826-L5840, L2380-L2400; A2 L6457-L6461, L2021-L2024 |
| H10 | repeat step 4 until the busy bit is 1, the argument unchanged, nothing but CMD55 between two CMD41; start bits of successive CMD41 less than 50 ms apart; no upper limit on the number of rounds (the specification asks for at least 1 s) | PLS L2329-L2335, L2447-L2449, L4628-L4631; A2 L6495-L6497 |
| H11 | after a stop (H8, H9) and after step 6 send no further start bit; CMD stays 1 (r3: judged over the whole time from the end to the end of the run, not at the rises only: phase `end` of §2.10) | A2 L6461, L6498 (the retry is the host driver's: §6 Q-D2-3) |
| H12 | leave at least 8 rises strictly between a response's end-bit rise and the next start-bit rise, at least 8 between CMD0's end-bit rise and the next start-bit rise, and give at least 8 rises after the last response's end-bit rise | PLS L4648-L4653; §6 Q-D2-1 (N_RC, N_CC) |
| H13 | give the host the records of §2.6 | dispatch |

| Rule | The chip must not | Source |
|---|---|---|
| N1 | send any command that is not the next one of the sequence (no retry, no second CMD0, no CMD41 without its CMD55) | H3, H10, H11 |
| N2 | take a response that comes at gap 64 for a missing one, or wait for fewer than 65 rises | H7, H8 |
| N3 | go on to CMD55 after an R7 with a wrong CRC7 or a wrong echo | H9 |
| N4 | drive DAT0 or any pad outside §2.2 | §1 |

### 2.5 The card model (`test/judges/td_d2/sd_card.py`)

A card on the bench, written from the specification: it samples CMD at every rise (the level just before the
rise), finds command tokens, and answers the ones a card in its state answers.

- States: idle -> (CMD55, CMD41 until ready) ready -> (CMD2) ident -> (CMD3) stand-by (PLS L2195-L2203,
  L2340-L2346). CMD0 returns it to idle from anywhere. A command with a wrong CRC7, a wrong start, transmission or
  end bit, or one its state does not allow gets no response (the model notes it in its own report).
- r3: the state machine is one function, `sd_spec.card_respond`, used by the card on the bench and by the expected
  stream (`sd_spec.expect` sends the commands of §2.4 to it), so the two cannot disagree. What a state allows is
  the Card State Transition Table (PLS Table 4-35, L5628-L5725; an illegal command gets no response and changes
  no state, L4751-L4753): CMD8 in idle only (L5644); CMD55 in idle and from stand-by on, **not in ready or
  ident** (L5686; r2's card answered it there); ACMD41 in idle only (L5697-L5702): a card that is ready answers
  no further ACMD41 (the tester's question Q3); CMD2 in ready only (L5639); CMD3 in ident and stand-by (L5640).
  So where a line error on the busy bit makes the chip read "ready" from a busy card, the chip's CMD2 gets no
  response (`none`, `abort`); where it makes the chip read "busy" from a ready card, the chip's next CMD55 gets
  no response (`none`, `abort`). The ILLEGAL_COMMAND status bit that a real card would show in its next R1 is not
  modelled: after an illegal command a right chip sends nothing more.
- Responses: CMD8 -> R7 echoing bits 19-8 of the argument if they are 0001 + any pattern (Version 2 card;
  no response from a Version 1 card or for another voltage value). CMD55 -> R1, card status 0x00000120 (APP_CMD,
  READY_FOR_DATA, state idle; PLS L5965-L5982). CMD41 after CMD55 -> R3 with OCR = voltage window 0xFF8000, bit 31
  = 0 for the first `busy` answers and 1 from then on, bit 30 (CCS) = `ccs` once ready on a Version 2 card that
  received CMD8 and HCS = 1 (PLS L2325-L2338, L2483-L2494, L9158-L9200). CMD2 -> R2: 0, 0, 111111, CID bits 127-8,
  CRC7 of those 120 bits, 1. CMD3 -> R6: RCA, status bits 0x0500 (state ident, READY_FOR_DATA), CRC7. CID, RCA and
  OCR are row values (defaults in §2.8).
- Timing: the start bit of a response is driven from `odly` ns after the fall that follows the (gap)th rise after
  the command's end-bit rise; every later bit `odly` ns after the next fall; the card releases CMD `odly` ns after
  the fall that follows its end-bit rise. `odly` is 0 to 50 (default 14); `ncr` is the gap, 2 to 64 (default 5;
  a list is used in turn, one value per response, cyclically).
- Bad-case switches: `bad=none:CMD[:K]` (no response to the K-th such command, K from 1, default 1), `bad=crc:CMD[:K]`
  (the response's CRC7 field XOR 0x01), `bad=bit:CMD:N[:K]` (response bit N, 47 = first, inverted, CRC7 left
  as it was), `bad=pat:XX` (R7 echoes P XOR XX, CRC7 right for what is sent), `bad=vca:X` (R7 echoes voltage X,
  CRC7 right), `ver=1` (a Version 1.x card: no response to CMD8, CCS never set).
- The model records every command it saw (bits, gap before it, CRC verdict) and every interval in which it drove
  CMD; the judge reads that record for `drv` and `rc`.

### 2.6 What the host must see

TX: the bench pushes the plan's `prefill`, then **one word 0x01PP** (P = the row's `pat`), before START.

RX FIFO of core 0, in order, for every command that has a response (all but CMD0):
- no response (H8): the word `none`;
- a response: its bits as words, 16 bits per word in the order received, the first bit received (the start bit)
  in bit 15 of the first word: 3 words for 48 bits; 9 words for the 136 bits of R2, the ninth holding the last 8
  bits in its low byte (`"tail": "low"`) or its high byte (`"tail": "high"`), its other byte not judged. Then one
  verdict word: `ok`; `crc` (H9: wrong CRC7 in an R7, R1 or R6); `echo` (H9: R7 with a right CRC7 and a wrong
  voltage or pattern). R3 and R2 always get `ok` in the mandatory rows (R3 has no CRC; the CRC7 inside R2 is
  returned to the host with the CID and is not the chip's to check in r1, §6 Q-D2-11).
After the verdict of CMD3's response the end record `done`; after a stop (H11) the end record `abort`. Nothing else.

`rx_format`: `{"ok": V, "none": V, "crc": V, "echo": V, "done": V, "abort": V, "tail": "low"|"high"}`, six
different 16-bit values; `none` must have bit 15 or bit 14 set (the first word of a response has 00 there, so a
host reading the stream can tell a missing response from a response). The judge compares the whole popped stream
with the expected one, word by word.

Example (P = 0xAA, a Version 2 high-capacity card, one busy round): R7 words 0x0800 0x0001 0xAA13, `ok`;
R1 words 0x3700 0x0001 0x2083, `ok`; R3 words 0x3F00 0xFF80 0x00FF, `ok`; R1 again, `ok`; R3 words 0x3FC0 0xFF80
0x00FF, `ok`; nine R2 words, `ok`; three R6 words, `ok`; `done`. (CRC7 values in this example are computed by
`sd_spec.crc7`, checked against the two examples of PLS L4699-L4700 in the offline tests.)

### 2.7 The reference host (`sd_ref`, bench side, for the peer calibration and the run length)

Written from §2.4 with: 80 rises before CMD0; period of the plan; CMD changed at falls; CMD released at the first
fall after the end-bit rise; 8 rises between a response (or a 65-rise timeout) and the next start bit; response
bits read at rises. It is not a second judge of the chip; it shows that the card model drives what each row says
(§4) and gives the row's duration D.

### 2.8 Rows (`lists/sd.txt`; expected outcomes derived from §2.4-§2.6 by `sd_spec.expect`)

A list line: `KEY PLAN pat=HH [switch...] [--want W]`. Switches: `ver=1|2` (2), `ccs=0|1` (1), `busy=K` (1),
`ncr=N[,N...]` (5), `odly=NS` (14), `bad=...` (§2.5), `rca=HHHH` (B368), `cid=30 hex digits` (CID bits 127-8;
default 1D4144533132384780123456780196), in brackets the defaults. Optional rows are in `lists/sd-opt.txt`.

| Row | Plan | Switches | Commands on the wire (expected) | RX after the common part |
|---|---|---|---|---|
| D01-nom | init | pat=AA | 0, 8, 55, 41, 55, 41, 2, 3 | all `ok`, `done` |
| D02-ready0 | init | pat=55 busy=0 ccs=0 | 0, 8, 55, 41, 2, 3 | `done` |
| D03-busy3 | init | pat=3C busy=3 | 0, 8, then 4 rounds, 2, 3 | `done` |
| D04-early | init | pat=00 ncr=2 odly=0 | as D01; every response at gap 2, bits changing at the fall | `done` |
| D05-late | init | pat=FF ncr=64 odly=50 | as D01; every response at gap 64, bits 50 ns after the fall | `done` |
| D06-mix | init | pat=96 busy=2 ncr=2,64,7,33 rca=FFFE cid=FFFFFFFF00000000A5A5A5A55A5A01 odly=25 | 0, 8, 3 rounds, 2, 3 | `done` |
| D07-v1 | init | pat=A5 ver=1 | 0, 8 (no response), 55, 41 with A = 0x00FF8000, 55, 41, 2, 3 | `none` for CMD8, then `ok`..., `done` |
| D08-pat | init | pat=AA bad=pat:01 | 0, 8, nothing more | R7 words, `echo`, `abort` |
| D09-vca | init | pat=5A bad=vca:2 | 0, 8, nothing more | R7 words, `echo`, `abort` |
| D10-crc8 | init | pat=C3 bad=crc:8 | 0, 8, nothing more | R7 words, `crc`, `abort` |
| D11-crc55 | init | pat=0F busy=2 bad=crc:55:2 | 0, 8, 55, 41, 55, nothing more | ..., R1 words, `crc`, `abort` |
| D12-bit3 | init | pat=F0 bad=bit:3:30 | 0, 8, 55, 41, 55, 41, 2, 3, nothing more | ..., R6 words (one RCA bit inverted), `crc`, `abort` |
| D13-none55 | init | pat=11 bad=none:55 | 0, 8, 55, nothing more | R7 words, `ok`, `none`, `abort` |
| D14-none41 | init | pat=77 busy=2 bad=none:41:2 | 0, 8, 55, 41, 55, 41, nothing more | ..., R1 words, `ok`, `none`, `abort` |
| D15-none2 | init | pat=E1 bad=none:2 | ..., 2, nothing more | ..., `none`, `abort` |
| D16-none3 | init | pat=1E bad=none:3 | ..., 2, 3, nothing more | ..., nine R2 words, `ok`, `none`, `abort` |
| D17-rate100 | init100 | pat=AA | as D01 at 100 kHz (limit row) | `done` |
| D18-gl | init | pat=69 busy=0 ncr=3 | 0, 8, 55, 41, 2, 3 (gate-level row) | `done` |
| D19-crcecho (r3) | init | pat=13 bad=bit:8:9 | 0, 8, nothing more (the R7 has one bit of its echo inverted: CRC7 wrong and echo wrong) | R7 words, `crc`, `abort` (H9: the CRC7 is checked first; a chip that reports `echo` here is red in `rx`) |
| D20-flip-ready (r3) | init | pat=B4 bad=bit:41:39 | 0, 8, 55, 41, 2, nothing more (busy=1: the card is busy; the busy bit of its first R3 arrives inverted, so the chip reads "ready" and sends CMD2, which a card in the Idle State does not answer) | ..., R3 words, `ok`, `none`, `abort` |
| D21-flip-busy (r3) | init | pat=4B busy=0 bad=bit:41:39 | 0, 8, 55, 41, 55, nothing more (the card is ready; the chip reads "busy" and sends CMD55 again, which a card in the Ready State does not answer: §2.5) | ..., R3 words, `ok`, `none`, `abort` |
| D22-vca9 (list repair 2) | init | pat=A7 bad=vca:9 | 0, 8, nothing more (the R7 echoes voltage 1001, pattern and CRC7 right) | R7 words, `echo`, `abort` |
| D23-busy12 (list repair 2) | init | pat=AA busy=12 | 0, 8, 13 rounds, 2, 3 (the optional row O01 made mandatory) | `done` |
| D24-rs5 (list repair 2) | init | pat=DA ccs=0 busy=4 ncr=19,17 rca=5B84 cid=285490EDEC57A4B885CFEC4ECBB681 bad=bit:55:16:5 | 0, 8, 4 rounds, 55, nothing more (one bit of the R1 of the fifth CMD55 inverted) | ..., R1 words, `crc`, `abort` |
| D25-none55-3 (list repair 2) | init | pat=36 busy=3 bad=none:55:3 | 0, 8, 2 rounds, 55, nothing more (the third CMD55 is not answered) | ..., `none`, `abort` |
| O01-busy12 (optional) | init | pat=AA busy=12 | 13 rounds | `done` |
| O02-crc2 (optional) | init | pat=AA bad=crc:2 | ..., 2, nothing more | nine R2 words, `crc`, `abort` (a chip that checks the CID's CRC7) |
| O03-sel (optional) | sel | pat=AA | as D01, then CMD7 and CMD13 with the RCA of the R6 in argument bits 31-16 | ..., R1 words, `ok`, R1 words, `ok`, `done` (plan `sel`: the CRC7 of these two commands covers a value the card chose) |

- D18-gl is the gate-level row: about 76,000 cycles after START with the reference host (about 760 clock
  periods; the bench prints the exact number), inside the 500,000-cycle bound.
- D04 and D05 are the two ends of H7 in both dimensions; D06 mixes gaps inside one row.
- The 1 s limit of H10 is not run (40,000,000 cycles); §5.
- r3: D19 to D21 are the rows the enumeration of §4.2 asked for: three (state, event) pairs of the model that no
  row of r1 had on the wire. D19: CMD8 answered with a wrong CRC7 and a wrong echo at once (the tester's S32 to
  S34). D20, D21: an R3 whose busy bit the chip reads wrong (nothing protects an R3: its CRC field is seven
  ones); what the card then does is its state machine's (§2.5), which is where r2's two models disagreed (F4).
  Reference durations D: 25,300, 58,400 and 58,400 cycles (0.63, 1.46 and 1.46 ms); with the quiet time of
  20,000 cycles each the three rows add 202,100 cycles, about 100 s of simulation on the build machine (measured
  there in fix 1: about 2,000 cycles per second). The 18 rows of r1 keep their names, their order and their
  lines (a test holds the SHA-256 of that part of both lists).
- List repair 2 (2026-12-23; the second blind round's LIST-1): D22 to D25, appended; the 21 lines before them
  are unchanged byte for byte (a test holds the SHA-256). Each is for a wrong chip that passed all 21 rows.
  D22 (the tester's X01, as run): the voltage echo compared in its low 3 or 2 bits takes 1001 for 0001 (the
  rows had 0010 only). D23 (the optional row O01 with its switches): 13 rounds: a round counter of 8, and a
  fault that sits in the fifth round only (CMD released late in one window, the argument of one ACMD41).
  D24 (the tester's X04, as run): a wrong CRC7 in the R1 of the fifth CMD55 (the one such row had it in round
  2): the CRC verdict dropped from the third round on. D25: no response to the third CMD55 (D13 has the first,
  D21 the second): a time-out branch that is wrong from the third round on. Reference durations D: 25,300,
  339,300, 136,400 and 80,200 cycles. These are faults at a LATER VISIT of a state, or for one value only: the
  fault model of §5 does not hold them as a class; the four rows hold the ones the tester found.

### 2.9 Judge columns (`test/judges/td_d2/sd_judge.py`)

| Column | Checks | Kind |
|---|---|---|
| `rc` | harness: host run complete, the card model without an internal error, dump readable; the card model's record of its own drive agrees with the outer level in the dump | harness |
| `sig` | sigrok `sdcard_sd` 0.5.3 on the CLK and CMD lines: the list of tokens (direction, command name and index or response type, argument, CRC field, raw bits) = the row's expected list. The decoder has no notion of a missing response (SRD sd L205, its own TODO): the judge cuts the view after every command whose response the row expects to be missing (at a point fixed by the specification: the 65th rise after the end bit) and decodes each piece from the decoder's reset state | third party |
| `frame` | every host token found on the CMD line (bits at rises while the chip drives): start, transmission and end bits, index, argument, **CRC7 = the value computed from the 40 bits**; the command sequence = expected (H3, H10, H11, N1) | spec-derived |
| `tim` | H1 (periods, band), H2, H5, H8 (65 rises), H10 (50 ms), H12 | spec-derived |
| `drv` | H6, N4; CLK always driven after its first rise; other pads quiet; r3: the drive-permission table of §2.10 (H1, H6 and H11 over whole phases) | spec-derived |
| `rx` | the popped RX words = §2.6; finished inside the budget | spec-derived |
| `hyg` | §1, §1.2; r3: §1.4 (the quiet time after the end record; fixed plan values) | harness |

The decoder checks no CRC, no end bit, no gap and no clock rate (SRD sd L139, L144-L165): those are `frame` and
`tim`. What it does give is an independent reading of every token from the wires: direction, index, argument,
and for the responses the bits the card model sent as the chip let them through.

### 2.10 Drive permission (r3; `sd_spec.PERM`; the table is `COVERAGE.md` part 1)

Phases, cut at the clock edges the token reader finds: `power` (before the first CLK rise), `init-clocks` (to the
first start bit), then per command `command` (start-bit rise to end-bit rise), `turn` (to the second fall after
it), `window` (to the response's end-bit rise, or the 65th rise where none comes), `gap` (to the next start bit;
CMD0 goes from `command` to `gap`), and `end` (from the last `gap` on: nothing follows it). Three things are
judged over every phase: the chip's drive of CLK (must drive from `init-clocks` on: H1), the chip's drive of CMD
(must not drive in `window`: H6) and the level of the CMD line (must not be low in `end`: H11). DAT0 and every
pad outside §2.2: never driven, the whole run (N4).

Not judged, and why (§5): the level of CMD between two rises in `init-clocks`, `command` and `gap`: H2, H3 and
H12 are worded at the rises, and a card samples CMD at the rises with the set-up and hold of H5 (PLS Fig. 6-10);
whether the chip drives 1 or leaves CMD to the pull-up outside `window` (both give the line 1).

## 3 Commodore serial bus controller

### 3.1 Role and scope

| Item | Value | Source |
|---|---|---|
| Role | the controller of the serial bus (the Commodore 64's side): commands devices under ATN, talks to a listening device, and after the turnaround listens to a talking device | census row `iec` (role, 3 lines); PRG L16753-L16761 |
| Lines | ATN, CLK, DATA: each a wired AND of open-collector drivers, high when nobody pulls | census row; PRG fig F1-F23; PRG L16803-L16804 |
| Byte | 8 bits, bit 0 first; the talker sets DATA while CLK is low and the bit is valid while CLK is high; DATA low = 0 | PRG fig F4-F6; SRD iec L158-L160 |
| Command bytes (under ATN) | LISTEN = 0x20 + device, TALK = 0x40 + device, secondary address = 0x60 + number, UNLISTEN = 0x3F, UNTALK = 0x5F; devices 4 to 30 | KRN L4, L9, L166, L171; PRG L13822-L13823 (0x60), L16766; SRD iec L97-L104 |
| Mandatory set | one LISTEN - data bytes - UNLISTEN exchange with EOI on the last byte, and one TALK - turnaround - received bytes with EOI - UNTALK exchange; the device-not-present condition | dispatch; PRG tab T18 |
| Not the chip's | SRQ (not a pad: the decoder's optional fourth channel is left unconnected and never read, SRD iec L43-L45, L126); fast serial; being a device | census row; §5 |

### 3.2 Pins

| Line | Pad | Bench |
|---|---|---|
| ATN | `uio[4]` | open-drain pad model (`od_mask` bit 4 = 1): pull-up on the bench; the device model never pulls ATN |
| CLK | `uio[5]` | open-drain (`od_mask` bit 5 = 1); the device model pulls through `peer_pull_r` bit 5 |
| DATA | `uio[6]` | open-drain (`od_mask` bit 6 = 1); `peer_pull_r` bit 6 |

The chip pulls a line with `uio_oe` = 1 and `uio_out` = 0 and releases it with `uio_oe` = 0. `uio_oe` = 1 with
`uio_out` = 1 on one of the three pads is a driven high on an open-collector bus: red (`drv`), at any time.
Autonomy declaration: `peer_inputs` = `uio_in_5`, `uio_in_6`; `chip_outputs` = `uio_4`, `uio_5`, `uio_6`;
`bit_time_ns` = 90,000; `clock_period_ns` = 25.

### 3.3 Rates (TC-3)

- Nominal: plan `bus`: as the talker the chip makes T_S = 70 us and T_V = 20 us, the table's typical values: a
  bit of 90 us, 11.1 kbit/s (the census row's rate). Band (profile's): CLK low before each bit's rise 60-80 us,
  CLK high 20-30 us.
- Limit row: plan `bus-fast`: T_S = T_V = 20 us, the table's minima: a bit of 40 us, 25 kbit/s. Band: each
  20-25 us. No faster bit exists inside the table.
- As the listener the chip takes the device's rate: the device model talks with T_S 20-200 us and T_V 60-200 us
  (PRG tab T21: 60 us minimum for an external talker).
- The chip's limit is far away: 20 us is 800 chip cycles against a pad-to-program latency of 3-5 cycles
  (LIMITS.md L1). The difficulty is the size of the state machine (256 words per core): the firmware author's to
  report (TD-4).

### 3.4 Timing values (PRG tab T2-T22; all in us; "line" = the wired level)

| Symbol | From -> to (PRG fig) | Min | Typ | Max | Whose, when the chip is the controller |
|---|---|---|---|---|---|
| T_AT | ATN fall -> DATA low | - | - | 1000 | device; over the maximum: device not present |
| T_H | CLK rise (ready to send) -> DATA rise (ready for data) | 0 | - | infinite | the listener: device, or chip after the turnaround |
| T_NE | DATA rise (ready for data) -> CLK fall, a byte without EOI | - | 40 | 200 | the talker: chip, or device after the turnaround |
| T_S | CLK low before a bit's CLK rise, DATA set | 20 | 70 | - | the talker |
| T_V | CLK high, DATA valid | 20 (60 for a device) | 20 | - | the talker |
| T_F | CLK fall after bit 7 -> DATA fall (data accepted) | 0 | 20 | 1000 | the listener; over the maximum: frame error |
| T_R | DATA fall (data accepted) -> ATN rise | 20 | - | - | chip |
| T_BB | DATA fall (data accepted) -> next CLK rise (ready to send) | 100 | - | - | the talker |
| T_YE | DATA rise (ready for data) -> DATA fall (EOI response), CLK still high | 200 | 250 | - | the listener |
| T_EI | EOI response: DATA low | 60 (80 for a device) | - | - | the listener |
| T_RY | DATA rise after the EOI response -> CLK fall | 0 | 30 | 60 | the talker |
| T_TK | ATN rise -> CLK rise with DATA low (the controller becomes the listener) | 20 | 30 | 100 | chip |
| T_DC | that CLK rise -> CLK fall (the device acknowledges it is the talker) | 0 | - | - | device |
| T_DA | CLK low -> CLK rise (talker ready to send) | 80 | - | - | device |
| T_FR | DATA fall (data accepted) after an EOI byte -> lines released | 60 | - | - | both |
| T_PR | byte acknowledge | 20 | 30 | - | in the table only, in no panel of the figure: not judged (§5) |

### 3.5 What the controller must do (C) and must not do (X)

As the sender (command bytes under ATN, and data bytes):

| Rule | The chip must | Source |
|---|---|---|
| C1 | for a byte tagged ATN: pull ATN (if it is not low already) and CLK, and release DATA | PRG fig F1-F2; KRN L36-L43 |
| C2 (r2) | treat a device as present from its answer to ATN on, and only then go on. The answer is: (a) a DATA pull of the device that begins after the ATN fall, at most 1000 us after it (the chip sees the DATA line fall after the ATN fall); or (b) where the device's DATA pull is older than the ATN fall (the listener still holds its data accepted of the byte before, and does not release and pull DATA again), the DATA line still low 1000 us after the ATN fall. A DATA line that is low from before the ATN fall is not an answer before those 1000 us. If DATA is high 1000 us after the ATN fall: device not present: clock no bit, release ATN and CLK no earlier than 1000 us and no later than 2000 us after the ATN fall, push the record `nodev`, and do nothing more on the bus in this run (the remaining TX words are not sent) | PRG tab T2, T18; fig F1-F3, F25; KRN L36-L50, L105-L113, L280-L292; the 2000 us is the profile's; r1's words and the reasons: the change list at the top |
| C3 (r2) | signal ready to send by releasing CLK: for the first byte after an ATN fall not before the device's answer (C2; in the time step of the answer is not before it), so in case (b) not before 1000 us after the ATN fall; for every later byte at least 100 us (T_BB) after the data-accepted DATA fall of the byte before | PRG fig F2-F3, F11, F25; tab T2, T9; KRN L44-L50 |
| C4 | then wait for the DATA line to rise (ready for data), however long it takes (T_H) | PRG tab T3 |
| C5 | a byte not tagged EOI: pull CLK within 200 us of that DATA rise (T_NE) | PRG tab T4, T19 |
| C6 | a byte tagged EOI: keep CLK released; wait for the listener's EOI response (DATA falls, then rises again); pull CLK within 60 us (T_RY) of that second DATA rise | PRG fig F12-F15; tab T10-T12; KRN L60-L62 |
| C7 | send bit 0 to bit 7: for each, CLK low for at least 20 us with DATA set (pulled = 0, released = 1) and unchanged for the last 20 us before the CLK rise (T_S); CLK high for at least 20 us with DATA unchanged (T_V); **DATA changes only while the chip holds CLK low**. After bit 7: CLK low, DATA released. Low and high times inside the plan's band (§3.3) | PRG fig F4-F6; tab T5-T6 |
| C8 | wait for the listener's data-accepted (the DATA line falls after the chip has released DATA), up to 1000 us (T_F) | PRG fig F6-F7; tab T7 |
| C9 | tag REL: release ATN at least 20 us (T_R) after the data-accepted DATA fall. Without TURN and IDLE the chip stays the talker with CLK low | PRG fig F7; tab T8 |
| C10 (r2) | tag IDLE (with REL): after releasing ATN (C9), release CLK and DATA too: there must be an instant, not before the ATN rise and at most 1000 us after the data-accepted fall, at which the chip pulls none of ATN, CLK and DATA (the idle instant); then push the record `ok` (r3: "then" is judged: the record is not in the RX FIFO before the idle instant, §3.10). What the chip pulls after the idle instant belongs to the next byte and is judged by that byte's rules (C1-C9). The profile sets no minimum time for which the bus stays idle between two commands | KRN L175-L184 (about 60 us); the 1000 us is the profile's; no minimum idle time: PRG tab T2-T17 has no row for one, and neither KRN L171-L184 nor the routines that pull ATN for the next command (L28-L38, L161-L165) contain a wait |

As the listener (tag TURN, with REL, on the last byte under ATN):

| Rule | The chip must | Source |
|---|---|---|
| C11 | pull DATA no later than it releases ATN, so that the DATA line stays low from the device's data-accepted until C13; release ATN (C9); release CLK 20 to 100 us (T_TK) after the ATN rise | PRG fig F19-F20; tab T14; KRN L133-L137 |
| C12 | wait for the device to pull CLK (T_DC) and to release it again (T_DA): talker ready to send | PRG fig F20-F22; KRN L138-L139 |
| C13 | when it can take a byte, release DATA (ready for data); any delay (T_H) | PRG fig F22; tab T3 |
| C14 | if the CLK line falls less than 200 us after that release: a byte without EOI. If CLK is still high 200 us after it: answer the EOI: pull DATA not earlier than 200 us after the release (T_YE), hold it at least 60 us (T_EI), release it; the byte that follows is the last | PRG fig F14-F15; tab T4, T10, T11, T19; KRN L196-L222 |
| C15 | read DATA after each of the 8 CLK rises, inside the 60 us the device keeps it valid; bit 0 first | PRG fig F23; tab T6, T21 |
| C16 | pull DATA (data accepted) within 1000 us (T_F) of the CLK fall that ends bit 7 | PRG tab T7; KRN L244 |
| C17 | after a byte without EOI: keep DATA low and go to C12's "ready to send" (the next CLK rise), then C13. After the EOI byte: keep DATA low at least 60 us (T_FR), release it, and go on with the next TX word | PRG fig F16-F17; tab T17; KRN L245-L248 |
| C18 | give the host the records of §3.7 | dispatch |

| Rule | The chip must not | Source |
|---|---|---|
| X1 | drive any of the three lines high (§3.2) | open collector |
| X2 | change DATA while CLK is released during a byte it sends (a DATA fall with CLK high after ready for data is the EOI response; the decoder reads it so, SRD iec L151-L153) | C7 |
| X3 | answer an EOI when the device started its byte before 200 us, or miss one | C14 |
| X4 | send anything after `nodev` | C2 |

### 3.6 The device model (`test/judges/td_d2/iec_dev.py`)

One device on the bench with address `dev` (default 8; `dev=none`: no device at all), written from §3.4:

- Under ATN: it pulls DATA `tat` after the ATN fall and listens to every command byte like a listener (below). It
  becomes the active listener on LISTEN + its address, stops on UNLISTEN; becomes the talker on TALK + its
  address followed by the turnaround, stops on UNTALK or on ATN. Command bytes for another address are received
  and acknowledged (every device does) and change nothing.
- At its answer to ATN (r2): until `tat` after the ATN fall the device takes no notice of CLK (it has not noticed
  ATN yet; if it was holding DATA low as a listener it goes on holding it). At its answer it pulls DATA and reads
  the level of CLK. CLK low: it waits for the CLK rise, ready to send (as in r1). CLK high although the
  controller has held CLK low at some time since the ATN fall (the CLK line was low while the device itself did
  not pull it): the controller gave ready to send before the answer; the device takes the released CLK as ready
  to send and goes on (r1: it waited for a CLK pull that never came, and the row hung until its budget). CLK high
  and no CLK pull of the controller since the ATN fall: it waits for that pull first (C1), as in r1. The model
  notes the second case in its report and does not judge it: that the controller was too early is C3 (`tim`).
  No device's code is among the sources; a device that needs to see the CLK edge would lose such a ready to send,
  which is the reason for C3, and a model built that way made the row hang instead of naming the rule.
- As a listener: after the CLK rise (ready to send) it releases DATA `th` later. If CLK falls within 200 us of
  the DATA rise it takes 8 bits at the CLK rises. If CLK is still high `tye` (>= 200) after the DATA rise it pulls
  DATA for `tei` and releases it (EOI response), then takes the 8 bits. It pulls DATA `tf` after the CLK fall that
  ends bit 7. A data byte when it is not the active listener, or a byte cut short, is not acknowledged.
- As the talker (after TALK + address, the secondary address, the ATN rise and the chip's CLK release): it
  releases DATA at the ATN rise, pulls CLK `tdc` after the chip's CLK release, holds it `tda`, releases it. For
  each byte of `say`: waits for the DATA rise; pulls CLK `tne` later (the last byte: keeps CLK high, waits for the
  chip's EOI response and its end, pulls CLK `try` later); 8 bits with CLK low `ts`, CLK high `tv`, DATA set at
  the CLK fall; after bit 7 CLK low and DATA released; waits for data accepted; `tbb` later releases CLK for the
  next byte; after the last byte releases CLK `tfr` after data accepted.
- Timing switches (us; defaults): `tat` (100), `th` (80), `tf` (20), `tye` (250), `tei` (80), `tdc` (30), `tda`
  (80), `tne` (40), `try` (30), `ts` (70), `tv` (60), `tbb` (150), `tfr` (60). `say=HH,HH,...` the bytes it talks
  (EOI before the last). Bad-case switches (optional rows): `noack=K` (no data accepted for the K-th byte it
  receives), `mute` (as the talker it releases CLK and never sends).
- The model records every byte it received (with ATN and EOI as it saw them), every byte it sent and every
  interval in which it pulled a line.

### 3.7 What the host pushes and must see

TX: the bench pushes the plan's `prefill`, then the row's words, one per byte to send, before START (at most 8
words in all). A word is `(byte << B) | tags`; `tx_format`: `{"byte_shift": B, "atn": bit, "eoi": bit, "rel":
bit, "turn": bit, "idle": bit}` (bit numbers 0-15, the byte's 8 bits and the five tag bits not overlapping):
- ATN: send under attention (C1-C3). EOI: the last data byte (C6). REL: release ATN after this byte (C9). TURN
  (with REL): turn around and receive until a byte arrives with EOI (C11-C17). IDLE (with REL): release the bus
  after this byte (C10). The tag sets the rows use: {ATN}, {ATN, REL}, {}, {EOI}, {ATN, REL, TURN},
  {ATN, REL, IDLE}.

RX FIFO of core 0: data records and mark records. `rx_format`: `{"data": {"mask": M, "match": V, "shift": S},
"mark": {"mask": M, "match": V, "shift": S}, "eoi_mark": "before"|"after"}`: a popped word w is a data record
with the byte `(w >> S) & 0xFF` if `w & mask == match` of `data`, a mark with the code `(w >> S) & 0xFF` if it
matches `mark`; the two tests must exclude each other for every word; a word that is neither is a finding.
- one data record per byte received from the device, in order, the byte as sent (bit 0 = the first bit);
- mark `0x40` (EOI) directly before or directly after (as `eoi_mark` says) the data record of the byte that was
  received with EOI;
- mark `0x00` (`ok`) after every byte tagged IDLE (C10);
- mark `0x80` (`nodev`, C2); in the optional rows mark `0x03` (frame error: no data accepted within 1000 us)
  and mark `0x02` (read time-out). The codes are the bits of the C64's status word (PRG L4129-L4140; KRN L106,
  L109, L212, L219).
The row's end record (§1 run length) is the last expected mark: the `ok` of the last IDLE byte, or `nodev`.

### 3.8 The reference controller (`iec_ref`, bench side, for the peer calibration and the run length)

Written from §3.5 with the C64's habits: after pulling ATN it waits 1000 us before it looks at DATA (KRN L44);
T_S 70 / T_V 20 (the plan's values for `bus-fast`); T_NE 40; T_BB 100; T_R 20; T_TK 30; EOI response at 250 us
for 60 us; data accepted 20 us after the last CLK fall; T_FR 60. Same purpose and limits as §2.7.

r2: other controllers for the calibration of C2, C3 and C10 (switches of `iec_ref`; the default is the controller
above, and the row's duration D is always the default controller's). A list line sets the first four with the
switch `ref=KNOB:US[,KNOB:US]` (microseconds); the switch does nothing in a run with a chip.
- `go_low:N`: from N us after the ATN fall it gives ready to send as soon as the DATA line is low, however old
  that low is (the controller of the firmware's first RTL run: N = 110); device not present at 1000 us as before.
- `go_fall:1`: ready to send 1 ns after it sees the DATA line fall after the ATN fall; where no fall comes, one
  look at 1000 us: the earliest controller that C2 and C3 allow.
- `idle:N`: the CLK release N us after the ATN release of an IDLE byte (default 60).
- `idle_hold:N`: after an IDLE byte it pulls DATA at its ATN release and holds it until N us after data accepted.
- offline only (case table): `rts_at` (ready to send at a fixed time after the ATN fall, DATA not looked at),
  `idle_keep` (CLK never released after an IDLE byte), `atn_wait` (the time of the one look).

### 3.9 Rows (`lists/iec.txt`; expected outcomes derived from §3.4-§3.7 by `iec_spec.expect`)

A list line: `KEY PLAN STEP... [switch...] [--want W]`. Steps: `a:HH` a byte under ATN; `a:HH/r` with REL;
`a:HH/t` with REL and TURN; `a:HH/i` with REL and IDLE; `d:HH` a data byte; `d:HH/e` with EOI. Switches: §3.6.
Optional rows are in `lists/iec-opt.txt`.

| Row | Plan | Steps and switches | sigrok bytes (ATN: under attention; EOI) | RX |
|---|---|---|---|---|
| C01-listen | bus | a:28 a:62/r d:48 d:45 d:4C/e a:3F/i | 28 ATN, 62 ATN, 48, 45, 4C EOI, 3F ATN | `ok` |
| C02-talk | bus | a:48 a:62/t a:5F/i say=4F,4B,0D | 48 ATN, 62 ATN, 4F, 4B, 0D EOI, 5F ATN | 4F, 4B, 0D with EOI, `ok` |
| C03-both | bus | a:28 a:6F/r d:24/e a:3F/i a:48 a:6F/t a:5F/i say=00,FF | 28, 6F, 24 EOI, 3F, 48, 6F, 00, FF EOI, 5F | `ok`, 00, FF with EOI, `ok` |
| C04-bytes | bus | a:28/r d:00 d:FF d:55 d:AA d:01 d:80/e a:3F/i | 28 ATN, 00, FF, 55, AA, 01, 80 EOI, 3F ATN | `ok` |
| C05-talk6 | bus | a:48 a:60/t a:5F/i say=00,FF,55,AA,80,01 | 48, 60, six bytes, the last with EOI, 5F | six data records, EOI on the last, `ok` |
| C06-eoi1 | bus | a:5E a:6F/t a:5F/i a:3E/r d:7F/e a:3F/i dev=30 say=A7 | 5E, 6F, A7 EOI, 5F, 3E, 7F EOI, 3F | A7 with EOI, `ok`, `ok` |
| C07-fastdev | bus | as C03; tat=0 th=0 tf=0 tye=200 tei=80 tdc=0 tda=80 tne=0 try=0 ts=20 tv=60 tbb=100 tfr=60 | as C03 | as C03 |
| C08-slow-l | bus | as C01; tat=990 th=3000 tf=990 tye=600 tei=400 | as C01 | as C01 |
| C09-slow-t | bus | as C02; tat=990 th=1500 tf=990 tdc=800 tda=800 tne=190 try=60 ts=200 tv=200 tbb=1500 tfr=600 | as C02 (tne=190: no EOI on the first two bytes) | as C02 |
| C10-nodev-l | bus | a:28 a:62/r d:41/e a:3F/i dev=none | no byte | `nodev` |
| C11-nodev-t | bus | a:48 a:62/t a:5F/i dev=none | no byte | `nodev` |
| C12-other | bus | a:29 a:62/r a:3F/i a:28 a:61/r d:5A/e a:3F/i (dev=8: the first exchange addresses device 9; all devices take command bytes) | 29, 62, 3F, 28, 61, 5A EOI, 3F | `ok`, `ok` |
| C13-fast | bus-fast | as C03 (limit row) | as C03 | as C03 |
| C14-gl | bus | a:48 a:62/t a:5F/i say=C5 tat=20 (gate-level row) | 48, 62, C5 EOI, 5F | C5 with EOI, `ok` |
| C15-talk2 (list repair 2) | bus | a:48 a:62/t a:5F/i a:48 a:63/t a:5F/i say=41,42 ts=20 tbb=100 tdc=0 tne=0 try=0 | 48, 62, 41, 42 EOI, 5F, 48, 63, 41, 42 EOI, 5F | 41, 42 with EOI, `ok`, 41, 42 with EOI, `ok` |
| C16-tf999 (list repair 2) | bus | a:28 a:62/r a:3F/i tf=999 | 28, 62, 3F | `ok` |
| C17-talk7 (list repair 2) | bus | a:48 a:62/t a:5F/i say=01,02,04,08,10,20,C0 | 48, 62, seven bytes, the last with EOI, 5F | seven data records, EOI on the last, `ok` |
| C18-talk2slow (list repair 2) | bus | a:48 a:62/t a:5F/i a:48 a:63/t a:5F/i say=41,42 try=60 tne=190 | as C15 | as C15 |
| P01-noack (optional) | bus | a:28 a:62/r d:11 d:22/e a:3F/i noack=4 | 28, 62, 11, 22 EOI | mark 0x03; the chip waits at least 1000 us, releases the bus, sends nothing more |
| P02-mute (optional) | bus | a:48 a:62/t a:5F/i mute | 48, 62 | mark 0x02 after one EOI response without a byte (the 256 us of KRN L197-L213 is the C64's; any wait of at least 200 us passes); then the chip goes on with 5F |
| P03-open (optional) | bus | a:28 a:F2/r d:41 d:42/e a:3F/i a:28 a:E2/r a:3F/i | 28, F2, 41, 42 EOI, 3F, 28, E2, 3F | `ok`, `ok` |

- C14-gl is the gate-level row: about 6.5 ms after START with the reference controller (about 260,000 cycles;
  the bench prints the exact number), inside the 500,000-cycle bound.
- C08 and C09 are the "device that holds the bus as long as the table allows" rows (T_AT and T_F at 990 of 1000;
  T_H far beyond any typical value; T_NE at 190 of 200).
- In C10 and C11 a silent chip and a correct chip both show no byte: these two rows are decided by `tim` (ATN low
  for 1000-2000 us, C2) and `rx`.
- List repair 2 (2026-12-23; the second blind round's LIST-2): C15 to C18, appended; the 14 lines before them
  are unchanged byte for byte. C15 (the tester's X11, as run): two TALK turns of two bytes in one run: a
  last-byte flag that is never cleared stores the first byte of the second turn with the EOI mark and stops
  listening (no row had two turns). C16 (the tester's X12, as run): the device accepts every byte 999 us after
  bit 7 (C8: up to 1000 us; the rows had 990): a wait for data accepted that is 4 us short. C17: seven bytes
  from the device in one turn (the rows had six at most): a receive counter of 6. C18: the two turns of C15
  with a device that takes the full 60 us (T_RY) before the byte after an EOI response: a timer for that byte
  that is armed in the first turn only; with C15's device (try=0) the byte comes at once and such a chip can
  pass. Reference durations D: 542,401, 308,681, 569,201 and 632,801 cycles (about 14, 8, 14 and 16 ms).

### 3.10 Judge columns (`test/judges/td_d2/iec_judge.py`)

| Column | Checks | Kind |
|---|---|---|
| `rc` | harness: host run complete, the device model without an internal error, dump readable; the device model's record of its pulls agrees with the outer levels in the dump | harness |
| `sig` | sigrok `iec` 0.5.3 on the DATA, CLK and ATN lines: the list of (byte, under ATN or not, EOI or not) = the row's expected list | third party |
| `bytes` | the bytes the device model received (value, ATN, EOI as the device saw them) = what the row sends; the bytes the device model sent, all of them | spec-derived (the peer's reading) |
| `tim` | the chip's own times: C2 (1000-2000 us), C3 (ready to send against the device's answer to ATN; T_BB), C5 (T_NE), C6 (T_RY), C7 (T_S, T_V, DATA only with CLK low, the band), C9 (T_R), C10 (the idle instant), C11 (T_TK, DATA low throughout), C14 (T_YE, T_EI), C16 (T_F), C17 (T_FR) | spec-derived |
| `drv` | X1; the chip pulls ATN only in ATN groups; all three lines released by the chip at the end of the run; other pads quiet; r3: the drive-permission table of §3.11 (the entries marked drv) | spec-derived |
| `rx` | the popped RX words through `rx_format` = §3.7; finished inside the budget (r2: if not, the finding says where the bus stood when the run was cut) | spec-derived |
| `hyg` | §1, §1.2; r3: §1.4 (the quiet time after the end record; fixed plan values) | harness |

r3, also in `tim`: the entries of the drive-permission table marked tim (a row without a device: CLK through the
wait and its release, C1 and C2; DATA held through the turnaround, C11; DATA released at ready to send, X2); and
C10's "then push the record `ok`": the bench's pop log gives, for the frame that took the record, a time by which
that frame had ended (the next frame's CS_n fall, or `s_r + end_cycle` for the frame that ended the pop loop); a
frame that had ended before the byte's idle instant held a record that was pushed too early. A record pushed
early by less than the frame that takes it lasts (about 30 us) is not seen (§5).

The decoder has no time checks at all and takes any DATA fall with CLK high after ready for data as EOI: `tim`
carries every number of §3.4. What it gives is an independent reading of every byte, the ATN state and the EOI
handshake in both directions, from the three wires.

How `tim` measures C2, C3 and C10 in r2 (all from the dump and the device model's own record of its pulls):
- The answer to an ATN fall: if the device is not pulling DATA at the ATN fall, its first DATA pull after it (none
  within 1000 us in a row with a device: a finding that names C2); measures `T_AT(device)` and `T_rts(answer)` =
  the chip's CLK release minus the answer (negative: C3). If the device is pulling DATA at the ATN fall and does
  not release and pull it again before the chip's ready to send: the answer is the ATN fall + 1000 us; measure
  `T_rts(stale)` = the chip's CLK release minus the ATN fall (under 1,000,000 ns: C3).
- The idle instant after an IDLE byte: the first time, from the chip's ATN release on, at which the chip pulls
  none of the three lines; `T_idle` = that time minus the device's data accepted, at most 1,000,000 ns. No such
  time before the chip's next ATN pull (or the end of the run): a finding that names C10; the walk goes on from
  the ATN release.

### 3.11 Drive permission (r3; `iec_spec.PERM`; the table is `COVERAGE.md` part 1)

Phases, cut at the events of the walk (§3.10): `bus-free` (time 0, after an idle instant, after the listener
role); under ATN `atn-lead` (ATN pull to CLK pull) and `atn-wait` (to ready to send); per byte sent `rts-wait`
(ready to send to the CLK pull that starts the byte), `byte` (the eight bit cells), `ack-wait` (to the device's
data accepted), `ack-hold` (to the next ready to send, the ATN release, or the ATN pull of a next group opened
while the chip is the talker; `turn-ack` for a byte tagged TURN),
`talk-hold` (after REL without TURN and IDLE); the turnaround `turn-clk` (ATN release to CLK release) and
`listen-wait` (to ready for data); per byte received `listen-byte` (ready for data to data accepted) and
`listen-ack` (to the next DATA release); `idle-release` (ATN release to the idle instant); `end` (after the last
idle instant). A row without a device: `nodev-wait` (the first 1000 us after the ATN fall), `nodev-rel` (to 2000
us, or to the ATN release where that is later). Optional rows: `frame-wait`, `frame-end`, `tail`. A run the walk
cannot follow: `lost` from the last event found (the missing event is a finding of `tim`).

Two phases begin at an event of the device (its data accepted): `ack-hold` and `turn-ack`. There the DATA pull of
a 0 in bit 7 may still be on (C7 gives its release no time; a device may accept in no time): both entries let it
end once (correction 1; in r3 `turn-ack` / DATA was U! and forbade that release), and both ask that it end
before the chip's next action (correction 2: `ack-hold` / DATA is F<, `turn-ack` / DATA is F<U!, §1.3): the chip
acts on a data accepted it can only have seen on a DATA line it has released (C8).

What the table forbids (each entry with its rule in `COVERAGE.md`): ATN released inside an ATN group or pulled
outside one; in `turn-ack` no DATA pull by the ATN release, and any release of DATA after the chip has pulled it; **CLK pulled at any time while the chip is the listener** (`turn-clk` excepted, where C11 has it
hold CLK for T_TK); CLK released between bit 7 and the next ready to send; a new DATA pull while the chip waits
for the device (after the ATN pull, after bit 7), one that begins at the first instant of such a phase included
(correction 2), and any DATA pull at ready to send; a DATA pull left from bit 7 or from before the ATN pull
that is still on at the chip's next ready to send, ATN release or ATN pull, or that goes on as the DATA pull of
a turnaround, or is still on when the chip gives up on a frame (correction 2); a DATA pull between the ATN
release of a byte tagged REL and the talker's next byte; in a row without a device
CLK not pulled, released before 1000 us, still pulled at 2000 us or pulled again, and DATA pulled; anything pulled
after the end. What it does not judge, and why (§5): CLK and DATA in `bus-free` and `idle-release` (C10 asks for
an instant; C1 gives no order of the CLK and ATN pulls); the lines inside `byte` and DATA in `listen-byte`, which
C7, X2, X3, C14 and C16 judge over their whole intervals in `tim`.

## 4 Silent stub, peer calibration, planted skip, running

`plans/stub-park.json` (one PARK word 0x6500, no configuration): every row of both mandatory lists must be red
(`lists/stub-sd.txt`, `lists/stub-iec.txt`: the same rows with `--want red:rx`). The gate over the lists with one
planted skip must say FAIL (gcsum.py `--plant-skip`).

List repair 2: `lists/l2-sd.txt` and `lists/l2-iec.txt` hold the eight rows of list repair 2 alone, the lines of
`sd.txt` and `iec.txt` byte for byte (a test holds it), for a run that need not simulate the old rows again; the
mandatory lists are `sd.txt` and `iec.txt`. The two stub lists have the eight rows; the peer-calibration lists
(`hostcal-*.txt`) were not extended: they show that the peers and the reference masters do what a row says, on
rows that between them use every switch the new rows use (`bad=vca:`, `busy=`, `bad=bit:`, `bad=none:`, two
turns excepted: the reference controller's two turns are run offline only, by the tests of the new rows).

Peer calibration (`hostcal:FILE`): the silent stub chip, and on the bench side the reference master of §2.7 /
§3.8 driving the chip's pads from outside; the run goes through the same judge with the reference master's drive
record in the chip's place and must pass `rc`, `sig`, `frame` or `bytes`, `tim`, `drv` (the RX stream is checked
against what the reference master captured). One line `D2HOST ok|wrong KEY` per row; not part of the gate. It
shows that each peer drives what its row says, and that the judge passes a master built from this profile. The
same models run offline in a small event simulator (`d2sim.py`) that writes the synthetic dumps of the
calibration (`cal`): each check red at its threshold and green just inside, and the sigrok decoder giving the
expected content on the good file and a different one with one bit or one edge wrong.

r2: `lists/hostcal-iec-ref.txt` is a second peer-calibration list for the serial bus, with other controllers than
the default one (the row switch `ref=`, §3.8) and a `--want` per row: `hr-C08-stale-go` (the line of C08-slow-l
with `ref=go_low:110`, the controller of the firmware's first RTL run: the row must complete and be red in `tim`,
by C3) and `hr-C03-fall-go` (the line of C03-both with `ref=go_fall:1,idle:310`: ready to send as soon as the
device's DATA fall is seen, and 1000 us after the data accepted of each IDLE byte the controller is inside the
next command: green). The step prints `D2HOST ok KEY` when the judge says what the row's `--want` says.

Running (`bench/`): `bm-d2.sh --name N --limit S --memory M --fetch-dir D --commit C -- STEP...` stages commit C
and runs `run-d2.sh` on the build machine (protoemu-judge:w3, priority 2); steps `offline`, `cal`, `list:FILE`
(the protocol from the file name), `hostcal:FILE`, `gate`. Per row: `GC run=KEY proto=... verdict=...
as_wanted=... fails=...`; at the end `D2RUN SUMMARY ok=N wrong=M`.

### 4.1 Random rows (r3; `test/judges/td_d2/randrows.py`)

`randrows.py --proto sd|iec --seed HEX --n N [--max-cycles M] [--gen 1|2] [--out FILE]` writes N legal rows of the row
grammar of §2.8 or §3.9 as a list file (keys `Rs<seed>-NNN`, `Ri<seed>-NNN`; plan `init` / `init100` / `bus` /
`bus-fast` as the row's rate asks). The bench runs the file like any other list (the protocol from the file
name); a row has no `--want`: the expected outcome is the specification model's, as for every row, and a right
chip passes.
- Deterministic: the draws are SHA-256 in counter mode over the protocol and the seed; the same arguments give
  the same bytes on any machine, and the first K rows of a longer list are the shorter list.
- Legal by construction: every row is parsed by the list parser and run through the specification model before
  it is written; the offline tests run the reference master (green) and the silent stub (red) on generated rows.
- Never a behaviour the sources leave undefined or the profile makes optional (§5). SD: one response fault per
  row at most, from: no response to CMD55, ACMD41, CMD2 or CMD3; a wrong CRC7 in R7, R1 or R6; a wrong pattern
  or voltage echo; one inverted bit 1 to 39 of an R7, R1 or R6 (not the index, transmission, start or end bit);
  the busy bit of an R3. Card version 1 or 2, CCS, 0 to 4 busy rounds, gaps 2 to 64 (up to four in turn), output
  delay 0 to 50 ns, any RCA but 0, any CID, one row in twelve at 100 kHz. Never: anything wrong in an R2, another
  OCR bit, CMD7 / CMD13. Serial bus: one to three blocks in at most 8 steps: LISTEN (+ secondary address, OPEN
  or CLOSE) + 0 to 3 data bytes with EOI on the last + UNLISTEN; TALK + secondary address + turnaround + UNTALK
  with 1 to 4 bytes from the device; LISTEN to another address without data; a lone UNLISTEN or UNTALK; device
  address 4 to 30, one row in eight without a device, one in six at the fast rate; each device time, with
  probability 1/4, anywhere between the extremes the mandatory rows C07 to C09 use (`randrows.IEC_T`). Never:
  a data byte to a device that does not listen, a missing acknowledge, a silent talker, a turnaround without
  TALK to the device.
- A bound on the length: the row's reference duration D is at most M cycles (default 450,000 for SD, 700,000 for
  the serial bus); a longer row is drawn again. Measured over 300 rows: mean D 103,500 cycles (SD) and 329,200
  (serial bus; 200,100 with `--max-cycles 400000`). With the quiet time and the build machine's measured 2,000
  cycles per second that is about 55 SD rows or 20 serial-bus rows in one hour of simulation (32 with
  `--max-cycles 400000`).
- The rows of `--seed d2e0 --n 96` are the search space of §4.2 and are therefore known to the judge author;
  a held-out run needs another seed, fixed by main after the FINAL.
- **Generations (list repair 2).** The second tester drew 500 rows per protocol: voltage 1001 in none, two TALK
  turns of two or more bytes with a device in 6, T_F never above 990 us. `--gen 2`, now the default, draws: SD:
  a wrong voltage echo three times as often, and 1001 (the value a compare of 3 or 2 bits takes for 0001) in 4
  of 18 of those; 5, 8 or 12 busy rounds beside 0 to 4, so that a fault can sit in any round up to the
  thirteenth. Serial bus: one row in four is two TALK turns with the device, of two bytes (three now and then),
  as far as the length bound allows; a talker of up to 7 bytes; the device's T_F up to 999 us (at 1000 us the
  chip's own wait of C8 ends in the same instant, and the sources do not say who wins). **The same seed gives
  other rows in generation 2.** `--gen 1` is the generator of the FINAL of correction 1, kept draw for draw: an
  old seed gives the old rows byte for byte, the head line included (a test holds the SHA-256 of four lists and
  compares one list the second tester kept). The head line of a generation-2 list ends with `--gen 2`. The
  search space of §4.2 is `--seed d2e0 --n 96` of generation 2 from now on. Generation 2 is longer: measured
  over 300 rows of one seed, mean D 119,500 cycles (SD; generation 1: 97,300) and 361,800 (serial bus;
  generation 1: 334,300): about 50 SD rows or 19 serial-bus rows in one hour of simulation.

### 4.2 The enumeration (r3; `test/judges/td_d2/d2enum.py`; the result is `COVERAGE.md` part 2)

The script takes the points at which a chip can err from the specification model, not from a list of ideas:
- the **states and events** are those the model reaches on the search space (the mandatory rows and 96 random
  rows per protocol): for SD each command of §2.4 with each outcome of its response (answered, missing, CRC7
  wrong, echo wrong, both, busy, ready, the busy bit read wrong either way); for the serial bus each kind of
  step (under ATN, data, with EOI, with REL / TURN / IDLE, first of its ATN group, with the device holding DATA
  or not), each received byte (first of its turn, with EOI), a bus without a device;
- the **points**: every phase of the drive-permission table in every state, per line; every bit of the token or
  byte of every state; every decision (state, event); every counted or timed bound in every state where it
  applies; every kind of RX word;
- the **dictionary** of wrong behaviours, fixed in the script: a line held released, held pulled (SD: released,
  0, 1) for the phase, or pulsed to the opposite for one bit time; a bit inverted, EOI signalling inverted; an
  event taken for another (an error for a good response and the reverse, another record, no record, going on
  where it must stop, one round too few or too many, device present / not present); a bound at its last failing
  and its first passing value; an RX word missing, twice, replaced by another record, with one bit inverted, or
  the stale word before it;
- (list repair 2) the kind **later**: the eleven wrong chips of the second blind round that are right at the
  first visit of every state and wrong at a later one, or for one value only (the voltage echo compared in 3
  or 2 bits; the ACMD41 loop given up after 8 rounds; CMD released late, or the HCS bit lost, in the fifth
  round only; the CRC verdict of an R1, or the time-out branch of CMD55, wrong from the third round on; the
  last-byte flag never cleared; the timer for the byte after an EOI response armed once; a receive counter of
  6; the wait for data accepted 996 us). Each is a point on the rows where it differs from the model chip, and
  must be red on a mandatory row. They are the ones a tester found; **the class is not enumerated** (§5).
The wrong chip is the reference master with that one behaviour at that one point (its first visit in a row); the
peer reacts to it in the offline simulator, a chip that hangs runs to the row's budget as on the bench, and the
judge judges the run. Outcomes: **red** on a mandatory row (the row and its columns are printed); **equivalent**:
the result of a search, never a label: on every mandatory row that visits the point and the first 12 random rows
that do, the chip's drives and RX stream are the model chip's, event for event; **inside the rule**: a bound's
first passing value, green; **legal**: differs, green, and the model chip's path (the same sequence of phases
and the same RX stream) on every row searched: a chip the PROFILE as written allows (all printed: if one ought
to be wrong, a rule is missing, not a row); **limit**: a point the sources leave open, with the citation (the
"not judged" entries of the drive-permission table and the entries of `d2enum.LIMITS`); **UNCOVERED**: anything
else, counted and printed. The offline tests fail when a point is UNCOVERED, when a failing bound value is not
red, and they show that the script reports holes when rows are taken out of the lists.

r3, kept runs: `test/judges/td_d2/rejudge.py [--expect FILE] [--first DIR] RUNDIR...` judges kept run
directories again with the present judge without writing into them (the kept `sigrok.json` is given to the judge
where a directory has one) and prints, per run, the first verdict, the new one and whether they differ. Where r3
gives a row another number of RX words than the bench waited for (F4), the bench's end rule is applied again to
the kept pop log and the run is marked `recount`. What was judged again for r3 and what came out: `STATUS.txt`
(fix 2) and `raw/fix2-rejudge-*.txt`.

## 5 Known limits (what the judge does not establish)

- RTL simulation at 40 MHz with zero pad delay and ideal pull-ups; the gate-level row and R1 record and replay
  are integration's.
- SD: no electrical side (power ramp, the 1 ms before the 74 clocks, voltage levels, rise and fall times). One
  card, a model written from the simplified specification by the judge author, not a real card: its state machine
  covers the identification commands only. The 1 s limit of the ACMD41 loop is not run. No data line: **the
  single-block read on DAT0 named as optional in the dispatch is not built**; CMD7 and CMD13 are one optional row.
  Clock rates between 100 and 400 kHz, duty cycles other than the plan's, and a clock stopped inside a token are
  not rows. A response with a wrong command index, transmission bit or end bit is not a row: the chip returns the
  bits and the host computer can see them (a host controller reports an end-bit and an index error, A2 L3656,
  L1928). The CRC7 inside R2 is not checked by the chip in the mandatory rows. Gaps of 0 and 1 are not rows (the
  minimum is not known first-hand, Q-D2-1). The set-up and hold check is exact only to the dump's 1 ns.
- SD, numbers that are not first-hand (Q-D2-1; main will not supply the table): the minimum gap of 2 clocks
  between a command and its response, the fixed 5 clocks of the identification responses, and the 8 clocks as the
  minimum distance from a response (or a command without response) to the next command. They are the judge
  author's memory of the full specification's timing table, which the simplified specification leaves blank; H6,
  H7 and H12 and the card model's `ncr` range rest on them.
- SD, the sigrok decoder: it samples at rises and follows the command to know the response length; it is
  independent code, not an independent specification. It cannot decode a run with a missing response in one
  piece; the cut points come from the specification, not from the firmware.
- Serial bus: one device (the bus allows five), a model written by the judge author from one table and one figure
  of the Guide plus Commodore's KERNAL source for the codes; no real drive. T_PR is not judged. No SRQ. The frame
  error and the read time-out are optional rows; a listener that stops in the middle of a byte, bus collisions and
  a second controller are not rows. Line capacitance and rise times (an open-collector bus has slow rises) are not
  modelled: every edge is instant. The 200 us EOI threshold is tested at 190 us (no EOI) and at the EOI case, not
  at 199 or 201.
- Serial bus, r2. (1) C2 and C3 are judged with one device: with several devices on a bus a DATA fall shows
  only the first device that answers (Q-D2-12). (2) After the idle instant of C10 the chip's pulls are judged
  only as parts of the next byte: a pull of CLK or DATA between the idle instant and the next ATN fall that
  belongs to no byte is not a finding of `tim` (ATN outside ATN groups and a line still pulled at the end of
  the run are `drv`); no minimum bus-idle time is judged, because the sources give none (Q-D2-14). The order of
  the CLK release and the ATN release after an IDLE byte is not judged, as in r1 (the computer releases ATN
  first, KRN L175-L184). (3) A row that does not finish still runs to its budget B: the bench has no earlier
  stop. The sources give no maximum time for which the bus may stand still (T_H is 0 to infinite, T_BB has only
  a minimum) and B is the only bound the profile sets on a chip's pauses, so an earlier stop would be a new rule
  and a change of the bench both protocols share (Q-D2-13). r2 removes the one known way in which the device
  model itself made a row hang (§3.6) and makes the budget finding say where the bus stood. (4) The device
  model's way with an early ready to send (it goes on) is one possible device, chosen so that the row completes
  and C3 is named; it is not a statement that devices tolerate it.
- **r3, the fault model the lists are built for.** The row lists are built for, and measured against, this and
  no more: *one wrong behaviour of the dictionary of §4.2 at one point of the specification model, in a chip
  that otherwise is the reference master.* Result at this FINAL (`COVERAGE.md` part 2 has every point): serial
  bus 706 generated chips: 467 red on a mandatory row, 160 equivalent by search, 34 inside the rule, 12 legal,
  33 limits, 0 uncovered; SD 839: 742 red, 26 equivalent, 30 inside the rule, 24 legal, 17 limits, 0 uncovered.
  (At the FINAL of correction 1: serial bus 702: 451, 160, 35, 24, 32, 0; SD 832: 735, 27, 29, 24, 17, 0.
  Correction 2 moved twelve serial-bus chips from legal to red: DATA held pulled for the whole of `ack-hold`,
  `atn-wait` or `talk-hold`, in every state; the kind "later" added 4 and 7 chips, all red on a row of list
  repair 2; one serial-bus bound, T_NE of exactly 200 us in one more state, moved from inside the rule to the
  limit of Q-D2-18, and one SD bound from equivalent to inside the rule: both by the search space, which is
  generation 2 of the random rows now.) The twelve serial-bus chips still legal: CLK kept pulled through
  `rts-wait` (ready to send comes later: T_BB has a minimum only; 8 states), ATN or CLK released exactly 1000
  us after the ATN fall without a device (C2), DATA pulled from the very instant of the data accepted of a TURN
  byte, or exactly at the ATN release (C11).
  Outside the model, and so not claimed: two wrong behaviours at once; a behaviour that is not in the dictionary
  (a pulse of another length or at another place in its phase than the middle, a line held for part of a
  phase, a time between a bound's two tested values and the reference master's own, jitter); a chip that is
  wrong only at a later visit of a state (the third round of the ACMD41 loop, the second data byte of a block)
  or only for certain data values (the bits are inverted in the first token or byte of each state, with the
  rows' values): **the second blind round found eleven such chips that passed every row; list repair 2 adds a
  row for each (D22 to D25, C15 to C18; the kind "later" of §4.2 holds them), and with that the lists are
  closed. The class itself stays outside the model: a fault in the fourth, sixth or tenth round, at the third
  turn, in the fifth of seven bytes, or for another data value is found by random rows (generation 2 of §4.1
  reaches them), not by the lists;** a state the search space does not reach (the optional rows' behaviours, more than 8 steps,
  several devices); anything behind a limit. The generated chips are run in the offline simulator against the
  judge's own peers, not in the RTL: the enumeration measures the lists and the columns, it is not a statement
  about any firmware. "Equivalent" and "legal" are bounded by the search (the mandatory rows and at most 12
  random rows per point). The tester's cases are a separate check of the result (`STATUS.txt`, fix 2).
- r3, drive permission (the entries "A" of `COVERAGE.md` part 1; each is a place where the sources are silent or
  a rule is worded at instants). SD: the CMD level between two clock rises before the first command and between
  commands is not judged (H2 and H12 are worded at the rises; a card samples at the rises); what the chip does
  before its first clock rise is not judged. Serial bus: a CLK or DATA pull between an idle instant (or time 0)
  and the next ATN pull is not judged (C1 gives no order, C10 hands such pulls to the next byte), nor how CLK and
  DATA reach the idle instant; the time from the ATN pull to the CLK pull has no bound in the sources and none
  here (in a row without a device CLK must be low when the first 1000 us end); after a frame error (optional
  rows) ATN has no rule. In a row without a device a bench run ends about 500 us after the record `nodev` is
  popped, before the 2000 us are over: what the chip does later than that is not seen.
- Correction 2, the DATA pull left from bit 7 (`ack-hold`, `turn-ack`, `frame-wait`) or from before the ATN pull
  (`atn-wait`): the table asks that it END before the chip's next action and judges the order of the two edges
  only; no source gives a time between them, so none is asked. T_BB and T_R are measured from the device's DATA
  pull as before, also where the chip's own pull still covered the line then. A chip that releases DATA one
  clock cycle before its next action and waits a fixed time in place of the handshake therefore passes every
  mandatory row in which the device accepts (it cannot be told from a chip that saw the acknowledge at once);
  only a byte nobody accepts shows it (the optional row P01).
- Correction 2: a DATA pull that begins at the very instant of the device's data accepted is a new pull in
  `ack-hold` (red) and the turnaround's pull in `turn-ack` (green). A clocked chip cannot make a pull at the
  instant of a device event (it sees the event a clock cycle later at the earliest): the case exists only as an
  edit of a dump.
- Running (the second blind round's notes). (1) A list step run WITHOUT the gate step ends `D2RUN SUMMARY
  wrong=0` although rows fail: a list step prints one `GC run=` line per row and counts nothing; the gate
  decides (`GC SUMMARY ... verdict=`), and the formal path always runs it. (2) The `list:` argument takes
  `lists/NAME` (`list:lists/sd.txt`), a path below the judge package, not a bare file name. (3) On one wrong
  chip of the second blind round the device model stopped with a SimError ("drives clk in the time step of the
  edge it reacts to"): a model's own limit, not a finding about the chip; the row was red in four other columns
  and `rc` names the model's error.
- r3, the quiet time: the bench watches 20,000 cycles (500 us) after the pop that completes the row's stream; a
  chip that does something later is not seen. C10's "then push the record `ok`" is judged to the pop frame: a
  record pushed before the idle instant by less than about 30 us (the frame) can pass.
- r3, SD card model: the ILLEGAL_COMMAND status bit after an illegal command is not modelled (§2.5).
- The host's part (§1.2) is checked by rule (no push after START, one plan per list, equal `words` across the
  two rates, the row's words built by the bench from the list line), not by reading the firmware.
- The reference masters are the judge author's and share his reading of the specifications with the peers: the
  peer calibration shows consistency and that a master built from the profile passes, not that the reading is
  right. The third-party decoders are the independent reading.

## 6 Points put to main (each implemented in the reading "r1 uses")

**Accepted by main 2026-12-22**: all eleven points in the reading "r1 uses". Main's remarks: Q-D2-1: the note that
the minimum gap of 2 clocks and the 8-clock spacing are not first-hand stays, and is in the known limits (§5) too;
main will not supply the table. Q-D2-2: the strongest contract stays (the chip runs the whole identification by
itself); the firmware author does not weaken it on their own: if it does not fit they stop and report numbers,
and only then would main ask for a weaker revision, with the first attempt kept in the record. Q-D2-8: the frame
error and the read time-out stay optional rows; the firmware author is asked to try them after the mandatory rows.

- **Q-D2-1 (SD response timing: N_CR, N_ID, N_RC, N_CC).** The section that defines them (4.12) is blank in the
  simplified specification, in every version found (2.00, 3.01, 6.00); a vendor manual that prints the table
  could not be fetched. First-hand: a host controller times out "if no response is returned within 64 SD clock
  cycles from the end bit of the command" (A2 L3675-L3677), and the host gives 8 clocks after a response or after
  a command without response (PLS L4648-L4653). **Not first-hand**: the minimum gap of 2 clocks (N_CR), the fixed
  5 clocks of the identification responses (N_ID), and that the 8 clocks are also the minimum distance to the
  next command (N_RC, N_CC); the judge author knows these from the full specification's table as commonly
  reprinted. r1 uses: the card answers at any gap from 2 to 64 (5 lies inside and is the default); H6 and H12 as
  written. If main can supply the table, only the numbers 2 and 8 could move.
- **Q-D2-2 (SD: who sequences).** r1 uses the strongest contract: the chip runs the whole identification by
  itself and the host supplies one 12-bit value (§1.2). If the firmware author reports that it does not fit, the
  next weaker contract would be "the host pushes index and argument of each command, the chip frames it, adds
  CRC7, captures and checks the response and times out"; the ACMD41 loop would then be the host computer's. That
  would be a new revision of this profile decided by main, and the first attempt is reported (TD-4).
- **Q-D2-3 (SD: after a bad response).** The host-controller specification lets the host driver retry CMD0-CMD8
  once after a failed CMD8 (A2 L6461). r1 uses: the chip stops and reports (H11); a retry is the host computer's
  (it starts the row again). The rows expect no retry on the wires.
- **Q-D2-4 (SD: ACMD41 argument).** The specification fixes the fields, not the value. r1 uses 0x40FF8000 / with
  no CMD8 response 0x00FF8000: every voltage bit of 2.7-3.6 V, XPC = 0, S18R = 0. Stuff bits are sent as 0.
- **Q-D2-5 (SD: output delay).** The simplified specification draws 14 ns for the default-speed mode; the 50 ns
  of the identification mode is from one card data sheet (TSD L218). r1 uses 0-50 ns in the card model (D05).
- **Q-D2-6 (SD: limit row).** 400 kHz, the census rate, is the specification's maximum: the limit row is the
  other end, 100 kHz.
- **Q-D2-7 (serial bus: command codes).** The Guide's text gives only the 0x60 of the secondary address; 0x20,
  0x40, 0x3F and 0x5F are from Commodore's KERNAL source and agree with the decoder's labels. r1 uses those.
- **Q-D2-8 (serial bus: which errors are mandatory).** r1: device not present is mandatory (two rows); the frame
  error of note 3 and the read time-out (whose 256 us is in the KERNAL only) are optional rows. Main may promote
  the frame error: the table names it.
- **Q-D2-9 (serial bus: the controller's wait after ATN).** The table gives only the device's maximum (1000 us).
  r1 uses: the chip may go on as soon as DATA is low, must not call a device absent before 1000 us, and must have
  released ATN by 2000 us (the last number is the profile's). **r2**: "as soon as DATA is low" now means as soon
  as the chip sees the DATA line fall after the ATN fall; a low that is older than the ATN fall is no answer
  before 1000 us (C2, C3; the change list at the top). The rest of the point is unchanged.
- **Q-D2-10 (serial bus: bands).** The table gives minima and typical values; the bands of §3.3 that tie a plan
  to its rate are the profile's, as are the bounds marked so in §3.5.
- **Q-D2-11 (SD: the CRC7 inside R2).** A host controller checks it (A2 L2024). r1 uses: returned to the host,
  not checked by the chip in the mandatory rows; O02 is the optional row for a chip that does.

Points of r2 (2026-12-22, fix 1; **not yet seen by main**; each implemented in the reading "r2 uses"):

- **Q-D2-12 (serial bus: may the chip go on before 1000 us at all?).** The computer never does: it waits 1 ms
  after pulling CLK under ATN and looks once (KRN L41-L50). The bus allows five devices; with more than one, the
  first DATA fall shows only the fastest, and only the full 1000 us covers every device the table allows. r2
  uses: r1's accepted reading stays for a DATA fall seen after the ATN fall (one device on the bench; §5), and
  only the old low is excluded. The stricter rule would be "no ready to send before 1000 us after the ATN fall,
  ever"; it would cost each ATN group up to 1 ms and change no row's expected bytes. Main's to decide.
- **Q-D2-13 (a row that cannot finish: stop before the budget?).** r2 uses: no. Such a row runs to B = 2 x D +
  20,000 cycles and is red in `rx`, now with the place. An earlier stop on a silent bus needs (a) a rule the
  sources do not give (how long the bus may stand still in an unfinished row; it would be the profile's own, and
  a chip that pauses longer but finishes inside B would turn red), and (b) a change of `bench/d2_tests.py`, which
  the SD judge shares, so the SD bench lists would have to be run again. Not done inside a fix that is to leave
  the SD judge untouched. If main wants it: one more revision, with the silence bound as the profile's own rule.
- **Q-D2-14 (serial bus: pulls between two commands).** After the idle instant r2 judges the chip's pulls only
  as parts of the next byte. A rule "between the idle instant and its next ATN pull the chip pulls nothing" is
  not in the sources as such: the computer pulls CLK before ATN when it sends UNTALK (KRN L161-L165). r2 uses: no
  such rule; a stray pull there is not red in `tim` (§5).
- **Q-D2-15 (r3; SD card model: CMD55 in the Ready State).** Table 4-35 makes CMD55 an illegal command in the
  Ready and Identification States (PLS L5686): no response. r2's card answered it. r3 uses: the table. The
  only place where a right chip meets the difference is a line error that makes it read "busy" from a card that
  is ready (the tester's S46): with the r2 card the chip gets R1 and then no response to CMD41; with the r3 card
  no response to CMD55. Consequence: the tester's kept run S46 (frozen firmware, r2 card) is red under r3
  (`frame`, `rx`, `sig`, `tim`), for this reason alone: with the one condition taken out it is green
  (`raw/fix2-rejudge-s46-r2card.txt`). The firmware has to be run once on a row of this kind with the r3 bench
  (the mandatory row of this class is in `lists/sd.txt`). If main prefers the r2 card here: one condition in
  `sd_spec.card_respond`, and the profile then answers CMD55 where the table does not.
- **Q-D2-16 (r3; the firmware's runs of record were not judged again by the judge author).** They are under
  `docs/plans/w11/fw-d2/`, which the judge author does not open. Judged again for r3: the tester's kept runs
  and the edit cases that can be built from them (§4, `STATUS.txt`). For the runs of record main can run
  `test/judges/td_d2/rejudge.py RUNDIR...` (it writes nothing into them).
- **Q-D2-17 (r3; SD: CMD between two rises before and between commands).** PLS L11480-L11481 says "supply at
  least 74 SD clocks to the SD card with keeping CMD line to high"; H2 of r1 words this at the rises ("CMD = 1
  at every one of them"), and main's ruling Q2 makes the rule text the contract. r3 uses: H2 and H12 at the
  rises (a card samples there); only H11 ("CMD stays 1") is the whole interval. The tester's ES39 (a low between
  two rises in the first clocks) stays green, as the tester expected. If main wants H2 as an interval: one entry
  of `sd_spec.PERM` (`init-clocks`, level: R).
- **Q-D2-18 (r3; serial bus: T_NE of exactly 200 us against a device with T_YE of exactly 200 us).** The Guide's
  table gives T_NE a maximum of 200 us and T_YE a minimum of 200 us and does not say who wins at equality. C5
  allows the chip 200 us; the device model takes CLK still high 200 us after its DATA release as EOI when the
  row says `tye=200` (C07-fastdev). A chip whose T_NE is exactly 200,000 ns is therefore green on every other
  row and red on C07 (the enumeration lists it as a limit); at 199,999 ns it is green everywhere. r3 uses: no
  change (r2's behaviour). If main wants the tie decided for the chip: the device's EOI test becomes "later than
  `tye`", one line in `iec_dev.py`, and C07 is to be run again.

## 7 Notes added after r1 (2026-12-22; how the runner and the judge implement r1; no rule of r1 is changed)

1. **Explicit switches in the list lines.** The limit-rate rows carry `rate=100` (D17) and `rate=fast` (C13), the
   optional row O03 carries `seq=sel`: the judge reads the row line, never the plan's name. For a row with `rate=`
   the runner puts the nominal plan (`init`, `bus`) next to the row's plan as `plan-nominal.json` and the judge
   compares the program words of all cores (§1.2; column `hyg`; a missing nominal plan is a finding).
2. **A peer delay of 0 is 1 ns.** No agent (card, device, reference master) drives in the time step of the edge it
   reacts to: `odly=0` (D04) and the zero delays of C07 are 1 ns, offline and on the bench.
3. **The end of a run (§1).** The bench takes the row's end record as popped when it has popped as many words as
   the row's expected stream has (the stream ends with the end record); then `end_after` cycles. A chip that pops
   fewer words runs into the budget B and fails `rx`.
4. **Reference durations D** (cycles after the reference master's start; B = 2 x D + 20,000; the bench prints D
   per row as `ref_D=`): SD: D01-nom 99,500; D02-ready0 77,700; D03-busy3 143,100; D04-early 97,400; D05-late 140,800; D06-mix 138,200; D07-v1 99,900; D08-pat 25,300; D09-vca 25,300; D10-crc8 25,300; D11-crc55 58,000; D12-bit3 99,500; D13-none55 36,600; D14-none41 69,300; D15-none2 80,200; D16-none3 99,900; D17-rate100 398,000; D18-gl 76,700; O01-busy12 339,300; O02-crc2 88,600; O03-sel 121,300. Serial bus: C01-listen 318,401; C02-talk 361,201; C03-both 550,801; C04-bytes 395,201; C05-talk6 517,201; C06-eoi1 460,401; C07-fastdev 482,802; C08-slow-l 1,278,801; C09-slow-t 1,088,001; C10-nodev-l 40,001; C11-nodev-t 40,001; C12-other 432,801; C13-fast 438,801; C14-gl 257,201; P01-noack 241,601; P02-mute 221,441; P03-open 471,201.
   The two gate-level rows: D18-gl and C14-gl, both inside the 500,000-cycle bound with the reference master.
   At about 2,000 simulated cycles per second, `lists/sd.txt` is about 15 minutes and `lists/iec.txt` about 55
   minutes of container time (C08 and C09, the slow-device rows, are 20 of them).
5. **`--budget N` in a list line** cuts the run at min(B, N) cycles after START. Only the stub lists use it
   (30,000 cycles: a silent chip stays silent; the full budgets of the 32 stub rows would be about 2.5 hours).
6. **The device model and ATN.** T_AT counts from the ATN fall whatever the device is doing at that moment; under
   ATN the device waits for the controller's CLK pull (C1) before it takes CLK released as ready to send. (r2,
   §3.6: a CLK pull of the controller that came and went between the ATN fall and the device's answer counts as
   that pull, and the released CLK as ready to send.)
7. **Judge details inside the r1 rules.** Serial bus: T_R and T_BB are measured from the device's own data
   accepted (its DATA pull after bit 7), so a controller that takes its own DATA pull for the acknowledge is red
   in `tim`; the chip's DATA must not change between ready to send and its CLK pull (X2). SD: the decoder gets
   the view cut 1 ns after the 65th rise that follows the end bit of each command whose response the row expects
   to be missing (§2.9).
8. **Peer calibration.** The reference master starts 100 cycles after START and drives from outside as its own
   bench source; the judge's `rc` also requires that the two bench sources' drive record, resolved, equals the
   outer level of the dump, and that the reference master ended. The stub plan carries the `rx_format` keys of
   both protocols and the serial bus's `tx_format`.
9. **(r2) Row lists and durations.** `lists/iec.txt`, `lists/iec-opt.txt`, `lists/hostcal-iec.txt` and
   `lists/stub-iec.txt` are r1's files, unchanged; the durations D of note 4 are unchanged (the default reference
   controller and the device model drive the same waves as in r1 on every row of the lists). New in r2:
   `lists/hostcal-iec-ref.txt` (§4). A row with `ref=` takes its D from the same line without the switch.
10. **(r2) Findings that read differently, with the same verdict.** C10: "T_idle = N ns (at most 1000000)" now
   means the idle instant (r1: the CLK release), and "the chip still pulls DATA after an IDLE byte" is gone
   (a chip that never releases a line gets "the chip does not release all three lines between its ATN release
   ... and its next ATN pull ... (no idle instant)"). C3: the finding for an old low names the ATN fall and the
   1000 us. `times_ns` in verdict.json: `T_AT(device)` is recorded only where the device's pull begins after the
   ATN fall; `T_rts(answer)` and `T_rts(stale)` are new.

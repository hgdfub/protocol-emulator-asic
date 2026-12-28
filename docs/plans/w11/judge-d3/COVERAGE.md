# W11-JUDGE-D3 coverage (written by test/judges/td_d3/d3cover.py --write; do not edit by hand)

Source: the specification models `d3swim_spec`, `d3am_spec`, the reference devices `d3swim_ref`, `d3am_ref` with one
knob each, the mandatory lists `lists/swim.txt` and `lists/am230x.txt`, all offline (no chip, no firmware,
sigrok not run: the red columns named are `seq`, `tim`, `drv`, `rx`). PROFILE §4.1 is the fault model,
§4.2 the method.

**The first blind round (2026-12-23) found nine wrong programs that the table before this one did not have**
(PROFILE §7: SE1-SE6, AE1-AE3; the lists of that day, S01-S27 and M01-M12, let all nine through). Why the table did
not have them: its points were the rules, each as one place, and each cell held one wrong device that was wrong
everywhere at once (one 1/0 threshold for every low, one reset detector for every bit position, a deaf time that
loses the edge altogether, one way for an exchange to end). The nine programs are each wrong at one place of a
rule only: one bit position, one end of a window, one kind of low, one context of a start signal, one ending and
one kind of step after it, or only after a long enough idle time. A cell counted as covered as soon as its coarse
device was red; the table had no place to ask the finer question, and where the row grammar could not put the
deciding input on the wire (an arbitration delay over 100 ns, a reset of 8,500 ns inside a frame, a reset in the
place of a header) the search for a difference called the device equivalent. Since then the models split those
rules by place (the points listed under "added after the first blind round"), the reference devices have a knob
per place, and two structural tables (part 3) hold every pair of consecutive steps and every context of a start
signal to a row. The counts below say how many of the wrong devices no row of the old lists turned red.

**The second blind round (2026-12-24) found nothing in the checks, and nine of its 23 wrong programs passed
the lists of that day** (S01-S37, M01-M15; PROFILE §8: sv01, sv03, sv05, sv06, av01, av02, av03, av04, av08). Why
the tables of parts 2 and 3 did not have them: after the first round the places of a rule were taken one dimension
at a time. The peer's timing ends (the shortest 0, the shortest and the longest bit period, the shortest lead, the
ends of the arbitration window) each had a row, and so had each kind of exchange (a plain frame, an arbitration, a
cancel by a header, a reset at the threshold); but the ends met only plain writes and reads. The sensor's start
lengths were the ends only (50 and 400 us, 800 us, 20 ms), and a long idle line came only before a valid start.
Each of the nine programs is wrong where two of these meet: a header of 1,200 ns that wins an arbitration or
cancels a read, a reset of 8,500 ns 300 ns after a synchronisation frame, a bit period of 3,000 ns, a start of
400 us after a long idle line, a start of 200 us or of 3.3 ms, a valid start 300 us after a start of 50 us. Part 4
crosses those dimensions pair by pair, with a wrong device in every cell and, next to it, the first row that has
the cell by its text; it counts the cells that no row of the lists of that day had, names the rows added for
them, and lists the crossings that are not taken.

## Part 1: drive permission

### SWIM (PROFILE §2.5; `d3swim_spec.PHASES`, kinds of pull from `d3swim_judge.ALLOW`)

| Phase | From, to | The chip may | Kinds of pull the judge accepts | Rule |
|---|---|---|---|---|
| `off` | edge 0 to the last rise of a complete entry sequence | N | none | W1 |
| `sync-due` | that rise, or the rise that ends a communication reset, to the chip's next pull | N | none | W2, W12 |
| `sync` | the synchronisation frame | P1: one pull of SYNC | sync | W2, W12 (tim) |
| `idle` | the end of a synchronisation frame, of an acknowledge bit or of a read's last byte, to the next fall | N; with a read pending the chip's own header may end the phase | hdr | W8, W9 |
| `host-frame` | the fall of the debug host's header to the rise of its pb bit | N, except an arbitration header: at most T1, begun no later than 250 ns after the header's fall and no earlier than W9 lets a data frame begin (tim) | hdr | W5, W9, W11 |
| `ack-due` | the rise of the pb bit to the chip's next pull | N | none | W6 |
| `ack` | the acknowledge bit | P1: one pull of T1 or T0 | ack | W5, W6 (tim) |
| `dev-frame` | the fall of the chip's header to the end of its pb pull | the ten bits of the frame only | hdr, bit | W9 |
| `host-ack` | the end of the chip's pb pull to the rise of the debug host's acknowledge bit | N | none | W9 |
| `reset` | the fall of a communication reset to its rise | N, except a header begun no later than 250 ns after the fall (W11) | hdr | W12 |
| `end` | the end of the script to the end of the run | N | none | W13 |

Kinds: `sync` a synchronisation frame; `ack` an acknowledge bit; `hdr` the header of a data frame
(in `host-frame` and `reset` only as an arbitration header: at most T1, begun no later than 250 ns after
the debug host's fall, and no earlier than W9 lets a data frame begin: `tim`); `bit` a later bit of a data
frame. Every other pull is red in `drv`.

### AM2302 (PROFILE §3.4; `d3am_spec.PHASES`)

| Phase | From, to | The chip may | Rule |
|---|---|---|---|
| `idle` | edge 0, or the end of an answer or of an unanswered start's waiting time, to the next fall of the host | N | A1 |
| `start` | the host's start signal, fall to rise | N | A1 |
| `go` | the rise of a valid start to the chip's response | N; the pull that ends the phase is the response | A4 |
| `answer` | the fall of the response to the end of the end pull | the 42 pulls of A4, A5, A7 | A4-A7 |
| `short` | the rise of a start that is too short to the next fall of the host | N | A3 |

## Part 2: points x wrong behaviours

Dictionary of wrong behaviours: omitted, done twice, value inverted, below the minimum, above the maximum, too early, done although forbidden, state kept from the exchange before. A cell with a
wrong device gives the first mandatory row that is red and its red columns; a cell without one says why
("limit:" marks a known limit of PROFILE §5). Equivalence search: 60 random rows of seed
`cover-1` per protocol (`d3randrows.py`). "(new row)" after an outcome: no row of the list as it
was before the first blind round (S01-S27, M01-M12) turns that device red; the row named is one added since.
The rows added after the second blind round (S38-S41, M16-M21) come after them in the lists, so that an
outcome of this part names one of them only where no earlier row is red.

### SWIM device

Totals: 400 cells of the cross product; 259 wrong devices built; red on a mandatory row 259; equivalent 0; limit 5; uncovered 0; cells without a wrong device 291.

Added after the first blind round: 21 points (arb-window, decode-pos, hostack-decode, rst-pos, rst-length, resend-start, idle-long, ready-own, after-entry, after-srst, after-w, after-r, after-cancel0, after-cancelK, after-arb0, after-arbK, after-rst, after-rst-read, after-brk-cmd, after-brk-hdr, after-brk-wdata), 168 cells of the cross product, 134 wrong devices. Red on no row of the old list (uncovered before any new row): 72 of these 134, and 72 of all 259 wrong devices.

| Point | Rule | Wrong behaviour | Wrong device | Outcome |
|---|---|---|---|---|
| off: OFF: nothing is pulled | W1 | omitted | - | no wrong device: nothing at this point can be left out without being another cell's fault |
| off: OFF: nothing is pulled | W1 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| off: OFF: nothing is pulled | W1 | value inverted | - | no wrong device: no value at this point |
| off: OFF: nothing is pulled | W1 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| off: OFF: nothing is pulled | W1 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| off: OFF: nothing is pulled | W1 | too early | - | no wrong device: no earliest instant at this point |
| off: OFF: nothing is pulled | W1 | done although forbidden | acknowledges a command in OFF | red S16-off: drv |
| off: OFF: nothing is pulled | W1 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| entry: the entry sequence is recognised: eight pulses, the ratio | W2 | omitted | never activates | red S01-gl: seq |
| entry: the entry sequence is recognised: eight pulses, the ratio | W2 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| entry: the entry sequence is recognised: eight pulses, the ratio | W2 | value inverted | - | no wrong device: no value at this point |
| entry: the entry sequence is recognised: eight pulses, the ratio | W2 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| entry: the entry sequence is recognised: eight pulses, the ratio | W2 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| entry: the entry sequence is recognised: eight pulses, the ratio | W2 | too early | - | no wrong device: no earliest instant at this point |
| entry: the entry sequence is recognised: eight pulses, the ratio | W2 | done although forbidden | activates after four and three pulses and 1 ms of silence | red S17-ent43: drv |
| entry: the entry sequence is recognised: eight pulses, the ratio | W2 | done although forbidden | activates on eight pulses at 1 kHz | red S18-entsame: drv |
| entry: the entry sequence is recognised: eight pulses, the ratio | W2 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| sync-entry: the synchronisation frame after the entry | W2 | omitted | no synchronisation frame | red S01-gl: seq |
| sync-entry: the synchronisation frame after the entry | W2 | done twice | two synchronisation frames | red S01-gl: drv,seq |
| sync-entry: the synchronisation frame after the entry | W2 | value inverted | - | no wrong device: no value at this point |
| sync-entry: the synchronisation frame after the entry | W2 | below the minimum | SYNC 15,199 ns | red S01-gl: tim |
| sync-entry: the synchronisation frame after the entry | W2 | above the maximum | SYNC 16,801 ns | red S01-gl: tim |
| sync-entry: the synchronisation frame after the entry | W2 | too early | begins while the debug host still pulls | red S01-gl: drv,seq |
| sync-entry: the synchronisation frame after the entry | W2 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| sync-entry: the synchronisation frame after the entry | W2 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| lead: ready 300 ns after the synchronisation frame | W3 | omitted | deaf for 600 ns after its synchronisation frame | red S24-lead: seq |
| lead: ready 300 ns after the synchronisation frame | W3 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| lead: ready 300 ns after the synchronisation frame | W3 | value inverted | - | no wrong device: no value at this point |
| lead: ready 300 ns after the synchronisation frame | W3 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| lead: ready 300 ns after the synchronisation frame | W3 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| lead: ready 300 ns after the synchronisation frame | W3 | too early | - | no wrong device: the debug host's time, not the chip's |
| lead: ready 300 ns after the synchronisation frame | W3 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| lead: ready 300 ns after the synchronisation frame | W3 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| decode: a low is read as 1 or 0 by its length | W4 | omitted | a low under 175 ns is not seen | red S19-t1min: seq |
| decode: a low is read as 1 or 0 by its length | W4 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| decode: a low is read as 1 or 0 by its length | W4 | value inverted | - | no wrong device: every frame would be refused or misread: the cells of cmd-decode, count, address and write (one received bit inverted) are the single faults |
| decode: a low is read as 1 or 0 by its length | W4 | below the minimum | threshold 900 ns: a low of 925 ns is read as 0 | red S23-dec: drv,rx,seq |
| decode: a low is read as 1 or 0 by its length | W4 | above the maximum | threshold 1,250 ns: a low of 1,200 ns is read as 1 | red S23-dec: drv,rx,seq |
| decode: a low is read as 1 or 0 by its length | W4 | too early | - | no wrong device: no earliest instant at this point |
| decode: a low is read as 1 or 0 by its length | W4 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| decode: a low is read as 1 or 0 by its length | W4 | state kept from the exchange before | not ready for the next fall until 225 ns after a rise | red S22-fast: seq |
| rst-detect: a low over 64 periods is a communication reset | W4/W12 | omitted | no low is a communication reset | red S13-rst: seq |
| rst-detect: a low over 64 periods is a communication reset | W4/W12 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| rst-detect: a low over 64 periods is a communication reset | W4/W12 | value inverted | - | no wrong device: no value at this point |
| rst-detect: a low over 64 periods is a communication reset | W4/W12 | below the minimum | threshold 2,450 ns: a 0 of 2,500 ns is taken as a reset | red S01-gl: drv,seq |
| rst-detect: a low over 64 periods is a communication reset | W4/W12 | above the maximum | threshold 9,000 ns: a low of 8,500 ns is no reset | red S13-rst: seq |
| rst-detect: a low over 64 periods is a communication reset | W4/W12 | too early | - | no wrong device: no earliest instant at this point |
| rst-detect: a low over 64 periods is a communication reset | W4/W12 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| rst-detect: a low over 64 periods is a communication reset | W4/W12 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| ack-cmd: acknowledge of a command frame | W5 | omitted | no acknowledge bit after a command frame | red S01-gl: seq |
| ack-cmd: acknowledge of a command frame | W5 | done twice | two acknowledge pulls after a command frame | red S01-gl: drv |
| ack-cmd: acknowledge of a command frame | W5 | value inverted | negative acknowledge on every good cmd frame | red S01-gl: seq |
| ack-cmd: acknowledge of a command frame | W5 | below the minimum | T1 of the acknowledge 149 ns | red S01-gl: tim |
| ack-cmd: acknowledge of a command frame | W5 | above the maximum | T1 of the acknowledge 251 ns | red S01-gl: tim |
| ack-cmd: acknowledge of a command frame | W5 | too early | - | no wrong device: no earliest instant at this point |
| ack-cmd: acknowledge of a command frame | W5 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| ack-cmd: acknowledge of a command frame | W5 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| ack-byte: acknowledge of a byte frame | W5 | omitted | no acknowledge bit after a byte frame | red S01-gl: seq |
| ack-byte: acknowledge of a byte frame | W5 | done twice | two acknowledge pulls after a byte frame | red S01-gl: drv,seq,tim |
| ack-byte: acknowledge of a byte frame | W5 | value inverted | negative acknowledge on every good byte frame | red S01-gl: seq |
| ack-byte: acknowledge of a byte frame | W5 | below the minimum | - | no wrong device: the same pull as ack-cmd (one length for every acknowledge bit) |
| ack-byte: acknowledge of a byte frame | W5 | above the maximum | - | no wrong device: the same pull as ack-cmd (one length for every acknowledge bit) |
| ack-byte: acknowledge of a byte frame | W5 | too early | - | no wrong device: no earliest instant at this point |
| ack-byte: acknowledge of a byte frame | W5 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| ack-byte: acknowledge of a byte frame | W5 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| nack-cmd: negative acknowledge on a parity error, command frame | W5 | omitted | no pull after a command frame with a parity error | red S06-pcmd: seq |
| nack-cmd: negative acknowledge on a parity error, command frame | W5 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| nack-cmd: negative acknowledge on a parity error, command frame | W5 | value inverted | acknowledge on a command frame with a parity error | red S06-pcmd: seq |
| nack-cmd: negative acknowledge on a parity error, command frame | W5 | below the minimum | T0 of the negative acknowledge 1,599 ns | red S06-pcmd: tim |
| nack-cmd: negative acknowledge on a parity error, command frame | W5 | above the maximum | T0 of the negative acknowledge 2,401 ns | red S06-pcmd: tim |
| nack-cmd: negative acknowledge on a parity error, command frame | W5 | too early | - | no wrong device: no earliest instant at this point |
| nack-cmd: negative acknowledge on a parity error, command frame | W5 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| nack-cmd: negative acknowledge on a parity error, command frame | W5 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| nack-byte: negative acknowledge on a parity error, byte frame | W5 | omitted | no pull after a byte frame with a parity error | red S07-pn: seq |
| nack-byte: negative acknowledge on a parity error, byte frame | W5 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| nack-byte: negative acknowledge on a parity error, byte frame | W5 | value inverted | acknowledge on a byte frame with a parity error | red S07-pn: seq |
| nack-byte: negative acknowledge on a parity error, byte frame | W5 | below the minimum | - | no wrong device: the same pull as nack-cmd |
| nack-byte: negative acknowledge on a parity error, byte frame | W5 | above the maximum | - | no wrong device: the same pull as nack-cmd |
| nack-byte: negative acknowledge on a parity error, byte frame | W5 | too early | - | no wrong device: no earliest instant at this point |
| nack-byte: negative acknowledge on a parity error, byte frame | W5 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| nack-byte: negative acknowledge on a parity error, byte frame | W5 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| ack-time: the acknowledge bit begins after the pb bit's rise | W6 | omitted | - | no wrong device: nothing at this point can be left out without being another cell's fault |
| ack-time: the acknowledge bit begins after the pb bit's rise | W6 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| ack-time: the acknowledge bit begins after the pb bit's rise | W6 | value inverted | - | no wrong device: no value at this point |
| ack-time: the acknowledge bit begins after the pb bit's rise | W6 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| ack-time: the acknowledge bit begins after the pb bit's rise | W6 | above the maximum | - | limit: UM0470 has no latest instant; the bench's 200 us (PROFILE §5) |
| ack-time: the acknowledge bit begins after the pb bit's rise | W6 | too early | the acknowledge begins 100 ns before the rise of a pb bit that is 0 | red S01-gl: drv,tim |
| ack-time: the acknowledge bit begins after the pb bit's rise | W6 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| ack-time: the acknowledge bit begins after the pb bit's rise | W6 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| not-taken: a refused frame is not taken | W7 | omitted | - | no wrong device: nothing at this point can be left out without being another cell's fault |
| not-taken: a refused frame is not taken | W7 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| not-taken: a refused frame is not taken | W7 | value inverted | - | no wrong device: no value at this point |
| not-taken: a refused frame is not taken | W7 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| not-taken: a refused frame is not taken | W7 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| not-taken: a refused frame is not taken | W7 | too early | - | no wrong device: no earliest instant at this point |
| not-taken: a refused frame is not taken | W7 | done although forbidden | a refused command frame is taken | red S06-pcmd: seq |
| not-taken: a refused frame is not taken | W7 | done although forbidden | a refused byte frame is taken | red S07-pn: drv,seq |
| not-taken: a refused frame is not taken | W7 | state kept from the exchange before | the parity is not cleared after a refused frame | red S06-pcmd: seq |
| cmd-decode: the command code | W8 | omitted | - | no wrong device: nothing at this point can be left out without being another cell's fault |
| cmd-decode: the command code | W8 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| cmd-decode: the command code | W8 | value inverted | command bit b0 received inverted | red S01-gl: drv,rx,seq |
| cmd-decode: the command code | W8 | value inverted | command bit b1 received inverted | red S01-gl: drv,seq |
| cmd-decode: the command code | W8 | value inverted | command bit b2 received inverted | red S01-gl: drv,rx,seq |
| cmd-decode: the command code | W8 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| cmd-decode: the command code | W8 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| cmd-decode: the command code | W8 | too early | - | no wrong device: no earliest instant at this point |
| cmd-decode: the command code | W8 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| cmd-decode: the command code | W8 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| count: N: the number of bytes | W8 | omitted | - | no wrong device: nothing at this point can be left out without being another cell's fault |
| count: N: the number of bytes | W8 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| count: N: the number of bytes | W8 | value inverted | N bit 0 received inverted | red S01-gl: drv,rx,seq |
| count: N: the number of bytes | W8 | value inverted | N bit 1 received inverted | red S01-gl: seq |
| count: N: the number of bytes | W8 | value inverted | N bit 2 received inverted | red S01-gl: seq |
| count: N: the number of bytes | W8 | value inverted | N bit 3 received inverted | red S01-gl: seq |
| count: N: the number of bytes | W8 | value inverted | N bit 4 received inverted | red S01-gl: seq |
| count: N: the number of bytes | W8 | value inverted | N bit 5 received inverted | red S01-gl: seq |
| count: N: the number of bytes | W8 | value inverted | N bit 6 received inverted | red S01-gl: seq |
| count: N: the number of bytes | W8 | value inverted | N bit 7 received inverted | red S01-gl: seq |
| count: N: the number of bytes | W8 | below the minimum | counts N - 1 bytes | red S01-gl: drv,rx,seq |
| count: N: the number of bytes | W8 | below the minimum | a byte counter of 7 bits (N modulo 128) | red S26-w255: drv,rx,seq |
| count: N: the number of bytes | W8 | above the maximum | counts N + 1 bytes | red S01-gl: seq |
| count: N: the number of bytes | W8 | too early | - | no wrong device: no earliest instant at this point |
| count: N: the number of bytes | W8 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| count: N: the number of bytes | W8 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| address: the 24-bit address and its increment | W8 | omitted | - | no wrong device: nothing at this point can be left out without being another cell's fault |
| address: the 24-bit address and its increment | W8 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| address: the 24-bit address and its increment | W8 | value inverted | @E bit 0 received inverted | red S01-gl: rx |
| address: the 24-bit address and its increment | W8 | value inverted | @E bit 1 received inverted | red S01-gl: rx |
| address: the 24-bit address and its increment | W8 | value inverted | @E bit 2 received inverted | red S01-gl: rx |
| address: the 24-bit address and its increment | W8 | value inverted | @E bit 3 received inverted | red S01-gl: rx |
| address: the 24-bit address and its increment | W8 | value inverted | @E bit 4 received inverted | red S01-gl: rx |
| address: the 24-bit address and its increment | W8 | value inverted | @E bit 5 received inverted | red S01-gl: rx |
| address: the 24-bit address and its increment | W8 | value inverted | @E bit 6 received inverted | red S01-gl: rx |
| address: the 24-bit address and its increment | W8 | value inverted | @E bit 7 received inverted | red S01-gl: rx |
| address: the 24-bit address and its increment | W8 | value inverted | @H bit 0 received inverted | red S01-gl: rx |
| address: the 24-bit address and its increment | W8 | value inverted | @H bit 1 received inverted | red S01-gl: rx |
| address: the 24-bit address and its increment | W8 | value inverted | @H bit 2 received inverted | red S01-gl: rx |
| address: the 24-bit address and its increment | W8 | value inverted | @H bit 3 received inverted | red S01-gl: rx |
| address: the 24-bit address and its increment | W8 | value inverted | @H bit 4 received inverted | red S01-gl: rx |
| address: the 24-bit address and its increment | W8 | value inverted | @H bit 5 received inverted | red S01-gl: rx |
| address: the 24-bit address and its increment | W8 | value inverted | @H bit 6 received inverted | red S01-gl: rx |
| address: the 24-bit address and its increment | W8 | value inverted | @H bit 7 received inverted | red S01-gl: rx |
| address: the 24-bit address and its increment | W8 | value inverted | @L bit 0 received inverted | red S01-gl: rx |
| address: the 24-bit address and its increment | W8 | value inverted | @L bit 1 received inverted | red S01-gl: rx |
| address: the 24-bit address and its increment | W8 | value inverted | @L bit 2 received inverted | red S01-gl: rx |
| address: the 24-bit address and its increment | W8 | value inverted | @L bit 3 received inverted | red S01-gl: rx |
| address: the 24-bit address and its increment | W8 | value inverted | @L bit 4 received inverted | red S01-gl: rx |
| address: the 24-bit address and its increment | W8 | value inverted | @L bit 5 received inverted | red S01-gl: rx |
| address: the 24-bit address and its increment | W8 | value inverted | @L bit 6 received inverted | red S01-gl: rx |
| address: the 24-bit address and its increment | W8 | value inverted | @L bit 7 received inverted | red S01-gl: rx |
| address: the 24-bit address and its increment | W8 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| address: the 24-bit address and its increment | W8 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| address: the 24-bit address and its increment | W8 | too early | - | no wrong device: no earliest instant at this point |
| address: the 24-bit address and its increment | W8 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| address: the 24-bit address and its increment | W8 | state kept from the exchange before | - | limit: the address counter (increment, wrap at 2^24) is the memory service's, not the chip's (PROFILE §1.2); row S27 shows the wrap of the bench |
| write: write bytes reach the memory | W8 | omitted | no RX word for a write byte | red S01-gl: rx,seq |
| write: write bytes reach the memory | W8 | done twice | two RX words for a write byte | red S01-gl: rx |
| write: write bytes reach the memory | W8 | value inverted | write data bit 0 received inverted | red S01-gl: rx,seq |
| write: write bytes reach the memory | W8 | value inverted | write data bit 1 received inverted | red S01-gl: rx,seq |
| write: write bytes reach the memory | W8 | value inverted | write data bit 2 received inverted | red S01-gl: rx,seq |
| write: write bytes reach the memory | W8 | value inverted | write data bit 3 received inverted | red S01-gl: rx,seq |
| write: write bytes reach the memory | W8 | value inverted | write data bit 4 received inverted | red S01-gl: rx,seq |
| write: write bytes reach the memory | W8 | value inverted | write data bit 5 received inverted | red S01-gl: rx,seq |
| write: write bytes reach the memory | W8 | value inverted | write data bit 6 received inverted | red S01-gl: rx,seq |
| write: write bytes reach the memory | W8 | value inverted | write data bit 7 received inverted | red S01-gl: rx,seq |
| write: write bytes reach the memory | W8 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| write: write bytes reach the memory | W8 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| write: write bytes reach the memory | W8 | too early | - | no wrong device: no earliest instant at this point |
| write: write bytes reach the memory | W8 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| write: write bytes reach the memory | W8 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| data-header: the header of a data frame | W9 | omitted | - | no wrong device: nothing at this point can be left out without being another cell's fault |
| data-header: the header of a data frame | W9 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| data-header: the header of a data frame | W9 | value inverted | the header of a data frame is 0 | red S01-gl: seq |
| data-header: the header of a data frame | W9 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| data-header: the header of a data frame | W9 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| data-header: the header of a data frame | W9 | too early | - | no wrong device: no earliest instant at this point |
| data-header: the header of a data frame | W9 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| data-header: the header of a data frame | W9 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| data-bits: the eight data bits | W9 | omitted | nine bits: b0 is not sent | red S01-gl: seq |
| data-bits: the eight data bits | W9 | done twice | eleven bits: b0 is sent twice | red S01-gl: drv |
| data-bits: the eight data bits | W9 | value inverted | b7 of every data frame inverted | red S01-gl: seq |
| data-bits: the eight data bits | W9 | value inverted | b6 of every data frame inverted | red S01-gl: seq |
| data-bits: the eight data bits | W9 | value inverted | b5 of every data frame inverted | red S01-gl: seq |
| data-bits: the eight data bits | W9 | value inverted | b4 of every data frame inverted | red S01-gl: seq |
| data-bits: the eight data bits | W9 | value inverted | b3 of every data frame inverted | red S01-gl: seq |
| data-bits: the eight data bits | W9 | value inverted | b2 of every data frame inverted | red S01-gl: seq |
| data-bits: the eight data bits | W9 | value inverted | b1 of every data frame inverted | red S01-gl: seq |
| data-bits: the eight data bits | W9 | value inverted | b0 of every data frame inverted | red S01-gl: seq |
| data-bits: the eight data bits | W9 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| data-bits: the eight data bits | W9 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| data-bits: the eight data bits | W9 | too early | - | no wrong device: no earliest instant at this point |
| data-bits: the eight data bits | W9 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| data-bits: the eight data bits | W9 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| data-parity: the parity bit of a data frame | W9 | omitted | - | no wrong device: nothing at this point can be left out without being another cell's fault |
| data-parity: the parity bit of a data frame | W9 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| data-parity: the parity bit of a data frame | W9 | value inverted | the parity bit inverted | red S01-gl: seq |
| data-parity: the parity bit of a data frame | W9 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| data-parity: the parity bit of a data frame | W9 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| data-parity: the parity bit of a data frame | W9 | too early | - | no wrong device: no earliest instant at this point |
| data-parity: the parity bit of a data frame | W9 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| data-parity: the parity bit of a data frame | W9 | state kept from the exchange before | the parity is not cleared between two data bytes | red S02-srst: seq |
| data-timing: T1, T0, PER of the chip's bits | W9/W13 | omitted | - | no wrong device: nothing at this point can be left out without being another cell's fault |
| data-timing: T1, T0, PER of the chip's bits | W9/W13 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| data-timing: T1, T0, PER of the chip's bits | W9/W13 | value inverted | - | no wrong device: no value at this point |
| data-timing: T1, T0, PER of the chip's bits | W9/W13 | below the minimum | T1 149 ns | red S01-gl: tim |
| data-timing: T1, T0, PER of the chip's bits | W9/W13 | below the minimum | T0 1,599 ns | red S01-gl: tim |
| data-timing: T1, T0, PER of the chip's bits | W9/W13 | below the minimum | PER 2,612 ns | red S01-gl: tim |
| data-timing: T1, T0, PER of the chip's bits | W9/W13 | above the maximum | T1 251 ns | red S01-gl: tim |
| data-timing: T1, T0, PER of the chip's bits | W9/W13 | above the maximum | T0 2,401 ns | red S01-gl: tim |
| data-timing: T1, T0, PER of the chip's bits | W9/W13 | above the maximum | PER 2,888 ns | red S01-gl: tim |
| data-timing: T1, T0, PER of the chip's bits | W9/W13 | too early | - | no wrong device: no earliest instant at this point |
| data-timing: T1, T0, PER of the chip's bits | W9/W13 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| data-timing: T1, T0, PER of the chip's bits | W9/W13 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| data-start: a data frame no earlier than one bit after the acknowledge before it | W9 | omitted | - | no wrong device: nothing at this point can be left out without being another cell's fault |
| data-start: a data frame no earlier than one bit after the acknowledge before it | W9 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| data-start: a data frame no earlier than one bit after the acknowledge before it | W9 | value inverted | - | no wrong device: no value at this point |
| data-start: a data frame no earlier than one bit after the acknowledge before it | W9 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| data-start: a data frame no earlier than one bit after the acknowledge before it | W9 | above the maximum | - | limit: UM0470 has no latest instant; the bench's 2 ms (PROFILE §5) |
| data-start: a data frame no earlier than one bit after the acknowledge before it | W9 | too early | the next data frame 2,612 ns after the acknowledge bit's fall | red S10-hnak: tim |
| data-start: a data frame no earlier than one bit after the acknowledge before it | W9 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| data-start: a data frame no earlier than one bit after the acknowledge before it | W9 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| resend: the same byte again after a negative acknowledge | W9 | omitted | the next byte after a negative acknowledge of the debug host | red S10-hnak: rx,seq |
| resend: the same byte again after a negative acknowledge | W9 | done twice | asks the memory again for the byte it repeats | red S10-hnak: rx,seq |
| resend: the same byte again after a negative acknowledge | W9 | value inverted | - | no wrong device: no value at this point |
| resend: the same byte again after a negative acknowledge | W9 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| resend: the same byte again after a negative acknowledge | W9 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| resend: the same byte again after a negative acknowledge | W9 | too early | - | no wrong device: no earliest instant at this point |
| resend: the same byte again after a negative acknowledge | W9 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| resend: the same byte again after a negative acknowledge | W9 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| cancel: a command cancels a pending read | W10 | omitted | the read goes on after the new command | red S11-cancel: drv |
| cancel: a command cancels a pending read | W10 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| cancel: a command cancels a pending read | W10 | value inverted | - | no wrong device: no value at this point |
| cancel: a command cancels a pending read | W10 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| cancel: a command cancels a pending read | W10 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| cancel: a command cancels a pending read | W10 | too early | - | no wrong device: no earliest instant at this point |
| cancel: a command cancels a pending read | W10 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| cancel: a command cancels a pending read | W10 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| arbitration: the chip gives way when both start | W11 | omitted | does not give way: sends its frame over the debug host's | red S12-arb: drv,rx,seq,tim |
| arbitration: the chip gives way when both start | W11 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| arbitration: the chip gives way when both start | W11 | value inverted | - | no wrong device: no value at this point |
| arbitration: the chip gives way when both start | W11 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| arbitration: the chip gives way when both start | W11 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| arbitration: the chip gives way when both start | W11 | too early | - | no wrong device: no earliest instant at this point |
| arbitration: the chip gives way when both start | W11 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| arbitration: the chip gives way when both start | W11 | state kept from the exchange before | the read stays pending after a lost arbitration | red S12-arb: drv |
| sync-reset: the synchronisation frame after a communication reset | W12 | omitted | no synchronisation frame | red S13-rst: seq |
| sync-reset: the synchronisation frame after a communication reset | W12 | done twice | two synchronisation frames | red S13-rst: drv,seq |
| sync-reset: the synchronisation frame after a communication reset | W12 | value inverted | - | no wrong device: no value at this point |
| sync-reset: the synchronisation frame after a communication reset | W12 | below the minimum | SYNC 15,199 ns | red S13-rst: tim |
| sync-reset: the synchronisation frame after a communication reset | W12 | above the maximum | SYNC 16,801 ns | red S13-rst: tim |
| sync-reset: the synchronisation frame after a communication reset | W12 | too early | begins while the debug host still pulls | red S13-rst: drv,seq,tim |
| sync-reset: the synchronisation frame after a communication reset | W12 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| sync-reset: the synchronisation frame after a communication reset | W12 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| reset-state: the reset ends what was in progress | W12 | omitted | - | no wrong device: nothing at this point can be left out without being another cell's fault |
| reset-state: the reset ends what was in progress | W12 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| reset-state: the reset ends what was in progress | W12 | value inverted | - | no wrong device: no value at this point |
| reset-state: the reset ends what was in progress | W12 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| reset-state: the reset ends what was in progress | W12 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| reset-state: the reset ends what was in progress | W12 | too early | - | no wrong device: no earliest instant at this point |
| reset-state: the reset ends what was in progress | W12 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| reset-state: the reset ends what was in progress | W12 | state kept from the exchange before | a pending read survives the reset | red S15-rstread: drv,seq |
| reset-state: the reset ends what was in progress | W12 | state kept from the exchange before | a write in progress survives the reset | red S14-brk: seq |
| reset-state: the reset ends what was in progress | W12 | state kept from the exchange before | the bits of a broken frame survive the reset | red S14-brk: drv,rx,seq |
| quiet: nothing else is pulled | W13 | omitted | - | no wrong device: nothing at this point can be left out without being another cell's fault |
| quiet: nothing else is pulled | W13 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| quiet: nothing else is pulled | W13 | value inverted | - | no wrong device: no value at this point |
| quiet: nothing else is pulled | W13 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| quiet: nothing else is pulled | W13 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| quiet: nothing else is pulled | W13 | too early | - | no wrong device: no earliest instant at this point |
| quiet: nothing else is pulled | W13 | done although forbidden | a pull 200 us after the last element | red S01-gl: drv |
| quiet: nothing else is pulled | W13 | done although forbidden | a pull inside a frame of the debug host | red S01-gl: drv |
| quiet: nothing else is pulled | W13 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| rx: the RX words | §2.6 | omitted | no RX word for a command | red S01-gl: rx,seq |
| rx: the RX words | §2.6 | omitted | no RX word for N and the address bytes | red S01-gl: rx,seq |
| rx: the RX words | §2.6 | done twice | two RX words for a command and for N | red S01-gl: rx,seq |
| rx: the RX words | §2.6 | value inverted | bit 0 of every RX value inverted | red S01-gl: rx,seq |
| rx: the RX words | §2.6 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| rx: the RX words | §2.6 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| rx: the RX words | §2.6 | too early | - | no wrong device: no earliest instant at this point |
| rx: the RX words | §2.6 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| rx: the RX words | §2.6 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| need: one need per byte; a cancelled need's answer is dropped | §2.6 | omitted | no need word | red S01-gl: seq |
| need: one need per byte; a cancelled need's answer is dropped | §2.6 | done twice | two need words per byte | red S01-gl: rx |
| need: one need per byte; a cancelled need's answer is dropped | §2.6 | value inverted | - | no wrong device: no value at this point |
| need: one need per byte; a cancelled need's answer is dropped | §2.6 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| need: one need per byte; a cancelled need's answer is dropped | §2.6 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| need: one need per byte; a cancelled need's answer is dropped | §2.6 | too early | - | no wrong device: no earliest instant at this point |
| need: one need per byte; a cancelled need's answer is dropped | §2.6 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| need: one need per byte; a cancelled need's answer is dropped | §2.6 | state kept from the exchange before | the answer to a cancelled need is used for the next read | red S11-cancel: rx,seq |
| arb-window: the debug host's header anywhere in the 250 ns after the chip's own header fall | W11 | omitted | looks at the line only when its own header pull ends | red S28-arb250: drv,rx,seq (new row) |
| arb-window: the debug host's header anywhere in the 250 ns after the chip's own header fall | W11 | omitted | sees the debug host's header only as a fall after its own release | red S12-arb: drv,rx,seq,tim |
| arb-window: the debug host's header anywhere in the 250 ns after the chip's own header fall | W11 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| arb-window: the debug host's header anywhere in the 250 ns after the chip's own header fall | W11 | value inverted | - | no wrong device: no value at this point |
| arb-window: the debug host's header anywhere in the 250 ns after the chip's own header fall | W11 | below the minimum | watches the line for 225 ns after its own header fall | red S28-arb250: drv,rx,seq (new row) |
| arb-window: the debug host's header anywhere in the 250 ns after the chip's own header fall | W11 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| arb-window: the debug host's header anywhere in the 250 ns after the chip's own header fall | W11 | too early | - | no wrong device: no earliest instant at this point |
| arb-window: the debug host's header anywhere in the 250 ns after the chip's own header fall | W11 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| arb-window: the debug host's header anywhere in the 250 ns after the chip's own header fall | W11 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | omitted | - | no wrong device: nothing at this point can be left out without being another cell's fault |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | value inverted | - | no wrong device: no value at this point |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | below the minimum | command frame, b1: threshold 900 ns there (a 1 of 925 ns is read as 0) | red S23-dec: seq |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | below the minimum | command frame, b0: threshold 900 ns there (a 1 of 925 ns is read as 0) | red S23-dec: seq |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | below the minimum | command frame, pb: threshold 900 ns there (a 1 of 925 ns is read as 0) | red S23-dec: seq |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | below the minimum | byte frame, b7: threshold 900 ns there (a 1 of 925 ns is read as 0) | red S23-dec: seq |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | below the minimum | byte frame, b6: threshold 900 ns there (a 1 of 925 ns is read as 0) | red S23-dec: seq |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | below the minimum | byte frame, b5: threshold 900 ns there (a 1 of 925 ns is read as 0) | red S23-dec: seq |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | below the minimum | byte frame, b4: threshold 900 ns there (a 1 of 925 ns is read as 0) | red S23-dec: seq |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | below the minimum | byte frame, b3: threshold 900 ns there (a 1 of 925 ns is read as 0) | red S23-dec: seq |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | below the minimum | byte frame, b2: threshold 900 ns there (a 1 of 925 ns is read as 0) | red S23-dec: seq |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | below the minimum | byte frame, b1: threshold 900 ns there (a 1 of 925 ns is read as 0) | red S23-dec: seq |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | below the minimum | byte frame, b0: threshold 900 ns there (a 1 of 925 ns is read as 0) | red S23-dec: seq |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | below the minimum | byte frame, pb: threshold 900 ns there (a 1 of 925 ns is read as 0) | red S30-nak1200: seq (new row) |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | above the maximum | command frame, b2: threshold 1,250 ns there (a 0 of 1,200 ns is read as 1) | red S23-dec: seq |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | above the maximum | command frame, b1: threshold 1,250 ns there (a 0 of 1,200 ns is read as 1) | red S23-dec: seq |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | above the maximum | command frame, b0: threshold 1,250 ns there (a 0 of 1,200 ns is read as 1) | red S23-dec: seq |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | above the maximum | command frame, pb: threshold 1,250 ns there (a 0 of 1,200 ns is read as 1) | red S30-nak1200: seq (new row) |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | above the maximum | byte frame, b7: threshold 1,250 ns there (a 0 of 1,200 ns is read as 1) | red S23-dec: seq |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | above the maximum | byte frame, b6: threshold 1,250 ns there (a 0 of 1,200 ns is read as 1) | red S23-dec: seq |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | above the maximum | byte frame, b5: threshold 1,250 ns there (a 0 of 1,200 ns is read as 1) | red S23-dec: seq |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | above the maximum | byte frame, b4: threshold 1,250 ns there (a 0 of 1,200 ns is read as 1) | red S23-dec: seq |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | above the maximum | byte frame, b3: threshold 1,250 ns there (a 0 of 1,200 ns is read as 1) | red S23-dec: seq |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | above the maximum | byte frame, b2: threshold 1,250 ns there (a 0 of 1,200 ns is read as 1) | red S23-dec: seq |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | above the maximum | byte frame, b1: threshold 1,250 ns there (a 0 of 1,200 ns is read as 1) | red S23-dec: seq |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | above the maximum | byte frame, b0: threshold 1,250 ns there (a 0 of 1,200 ns is read as 1) | red S23-dec: seq |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | above the maximum | byte frame, pb: threshold 1,250 ns there (a 0 of 1,200 ns is read as 1) | red S23-dec: seq |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | too early | - | no wrong device: no earliest instant at this point |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| decode-pos: 1 or 0 by the length, at every bit position of a command and of a byte frame | W4 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| hostack-decode: the debug host's acknowledge of a data frame, read by its length | W4/W9 | omitted | - | no wrong device: nothing at this point can be left out without being another cell's fault |
| hostack-decode: the debug host's acknowledge of a data frame, read by its length | W4/W9 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| hostack-decode: the debug host's acknowledge of a data frame, read by its length | W4/W9 | value inverted | - | no wrong device: no value at this point |
| hostack-decode: the debug host's acknowledge of a data frame, read by its length | W4/W9 | below the minimum | threshold 900 ns: an acknowledge of 925 ns is read as a negative one | red S23-dec: drv,rx,seq |
| hostack-decode: the debug host's acknowledge of a data frame, read by its length | W4/W9 | above the maximum | threshold 1,250 ns: a negative acknowledge of 1,200 ns is read as an acknowledge | red S30-nak1200: rx,seq (new row) |
| hostack-decode: the debug host's acknowledge of a data frame, read by its length | W4/W9 | above the maximum | threshold 1,500 ns for the debug host's acknowledge | red S30-nak1200: rx,seq (new row) |
| hostack-decode: the debug host's acknowledge of a data frame, read by its length | W4/W9 | too early | - | no wrong device: no earliest instant at this point |
| hostack-decode: the debug host's acknowledge of a data frame, read by its length | W4/W9 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| hostack-decode: the debug host's acknowledge of a data frame, read by its length | W4/W9 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | omitted | command frame, in the place of b2: no reset is seen there | red S31-brkcmd: seq (new row) |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | omitted | command frame, in the place of b1: no reset is seen there | red S14-brk: seq |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | omitted | command frame, in the place of b0: no reset is seen there | red S31-brkcmd: seq (new row) |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | omitted | command frame, in the place of pb: no reset is seen there | red S31-brkcmd: rx,tim (new row) |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | omitted | byte frame, in the place of the header: no reset is seen there | red S32-brkbyte: seq (new row) |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | omitted | byte frame, in the place of b7: no reset is seen there | red S32-brkbyte: seq (new row) |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | omitted | byte frame, in the place of b6: no reset is seen there | red S32-brkbyte: seq (new row) |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | omitted | byte frame, in the place of b5: no reset is seen there | red S32-brkbyte: seq (new row) |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | omitted | byte frame, in the place of b4: no reset is seen there | red S14-brk: seq |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | omitted | byte frame, in the place of b3: no reset is seen there | red S32-brkbyte: seq (new row) |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | omitted | byte frame, in the place of b2: no reset is seen there | red S32-brkbyte: seq (new row) |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | omitted | byte frame, in the place of b1: no reset is seen there | red S32-brkbyte: seq (new row) |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | omitted | byte frame, in the place of b0: no reset is seen there | red S32-brkbyte: seq (new row) |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | omitted | byte frame, in the place of pb: no reset is seen there | red S32-brkbyte: rx,seq,tim (new row) |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | value inverted | - | no wrong device: no value at this point |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | below the minimum | command frame, b2: threshold 2,450 ns there (a 0 of 2,500 ns is a reset) | red S01-gl: drv,seq |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | below the minimum | command frame, b1: threshold 2,450 ns there (a 0 of 2,500 ns is a reset) | red S01-gl: seq,tim |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | below the minimum | command frame, b0: threshold 2,450 ns there (a 0 of 2,500 ns is a reset) | red S01-gl: seq,tim |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | below the minimum | command frame, pb: threshold 2,450 ns there (a 0 of 2,500 ns is a reset) | red S02-srst: seq,tim |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | below the minimum | byte frame, the header: threshold 2,450 ns there (a 0 of 2,500 ns is a reset) | red S01-gl: drv,seq |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | below the minimum | byte frame, b7: threshold 2,450 ns there (a 0 of 2,500 ns is a reset) | red S01-gl: drv,seq |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | below the minimum | byte frame, b6: threshold 2,450 ns there (a 0 of 2,500 ns is a reset) | red S01-gl: drv,seq |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | below the minimum | byte frame, b5: threshold 2,450 ns there (a 0 of 2,500 ns is a reset) | red S01-gl: drv,seq |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | below the minimum | byte frame, b4: threshold 2,450 ns there (a 0 of 2,500 ns is a reset) | red S01-gl: drv,seq |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | below the minimum | byte frame, b3: threshold 2,450 ns there (a 0 of 2,500 ns is a reset) | red S01-gl: drv,seq |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | below the minimum | byte frame, b2: threshold 2,450 ns there (a 0 of 2,500 ns is a reset) | red S01-gl: drv,seq |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | below the minimum | byte frame, b1: threshold 2,450 ns there (a 0 of 2,500 ns is a reset) | red S01-gl: drv,seq,tim |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | below the minimum | byte frame, b0: threshold 2,450 ns there (a 0 of 2,500 ns is a reset) | red S01-gl: drv,seq,tim |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | below the minimum | byte frame, pb: threshold 2,450 ns there (a 0 of 2,500 ns is a reset) | red S01-gl: drv,seq,tim |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | above the maximum | command frame, in the place of b2: threshold 9,000 ns there | red S31-brkcmd: seq (new row) |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | above the maximum | command frame, in the place of b1: threshold 9,000 ns there | red S31-brkcmd: seq (new row) |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | above the maximum | command frame, in the place of b0: threshold 9,000 ns there | red S31-brkcmd: seq (new row) |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | above the maximum | command frame, in the place of pb: threshold 9,000 ns there | red S31-brkcmd: rx,tim (new row) |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | above the maximum | byte frame, in the place of the header: threshold 9,000 ns there | red S32-brkbyte: seq (new row) |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | above the maximum | byte frame, in the place of b7: threshold 9,000 ns there | red S32-brkbyte: seq (new row) |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | above the maximum | byte frame, in the place of b6: threshold 9,000 ns there | red S32-brkbyte: seq (new row) |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | above the maximum | byte frame, in the place of b5: threshold 9,000 ns there | red S32-brkbyte: seq (new row) |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | above the maximum | byte frame, in the place of b4: threshold 9,000 ns there | red S32-brkbyte: seq (new row) |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | above the maximum | byte frame, in the place of b3: threshold 9,000 ns there | red S32-brkbyte: seq (new row) |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | above the maximum | byte frame, in the place of b2: threshold 9,000 ns there | red S32-brkbyte: seq (new row) |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | above the maximum | byte frame, in the place of b1: threshold 9,000 ns there | red S32-brkbyte: seq (new row) |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | above the maximum | byte frame, in the place of b0: threshold 9,000 ns there | red S32-brkbyte: seq (new row) |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | above the maximum | byte frame, in the place of pb: threshold 9,000 ns there | red S32-brkbyte: rx,seq,tim (new row) |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | too early | - | limit: a reset in the place of the debug host's acknowledge of a data frame, or while the chip sends, is not in the grammar (PROFILE §5) |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| rst-pos: a communication reset at every bit position of a command and of a byte frame | W12 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| rst-length: a communication reset of every length the rows have: 8,500, 16,000, 30,000 ns | W12 | omitted | - | no wrong device: nothing at this point can be left out without being another cell's fault |
| rst-length: a communication reset of every length the rows have: 8,500, 16,000, 30,000 ns | W12 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| rst-length: a communication reset of every length the rows have: 8,500, 16,000, 30,000 ns | W12 | value inverted | - | no wrong device: no value at this point |
| rst-length: a communication reset of every length the rows have: 8,500, 16,000, 30,000 ns | W12 | below the minimum | - | no wrong device: the cells of rst-detect and rst-pos (threshold 2,450 ns) |
| rst-length: a communication reset of every length the rows have: 8,500, 16,000, 30,000 ns | W12 | above the maximum | a low over 12,800 ns is no reset (a counter that wraps) | red S13-rst: seq |
| rst-length: a communication reset of every length the rows have: 8,500, 16,000, 30,000 ns | W12 | above the maximum | a low over 25,600 ns is no reset (a counter that wraps) | red S33-brk16: seq (new row) |
| rst-length: a communication reset of every length the rows have: 8,500, 16,000, 30,000 ns | W12 | too early | - | no wrong device: no earliest instant at this point |
| rst-length: a communication reset of every length the rows have: 8,500, 16,000, 30,000 ns | W12 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| rst-length: a communication reset of every length the rows have: 8,500, 16,000, 30,000 ns | W12 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| resend-start: a repeated byte no earlier than one bit after the fall of the negative acknowledge | W9 | omitted | - | no wrong device: nothing at this point can be left out without being another cell's fault |
| resend-start: a repeated byte no earlier than one bit after the fall of the negative acknowledge | W9 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| resend-start: a repeated byte no earlier than one bit after the fall of the negative acknowledge | W9 | value inverted | - | no wrong device: no value at this point |
| resend-start: a repeated byte no earlier than one bit after the fall of the negative acknowledge | W9 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| resend-start: a repeated byte no earlier than one bit after the fall of the negative acknowledge | W9 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| resend-start: a repeated byte no earlier than one bit after the fall of the negative acknowledge | W9 | too early | the repeated byte begins 750 ns after the rise of the negative acknowledge | red S30-nak1200: tim (new row) |
| resend-start: a repeated byte no earlier than one bit after the fall of the negative acknowledge | W9 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| resend-start: a repeated byte no earlier than one bit after the fall of the negative acknowledge | W9 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| idle-long: nothing happens by itself, however long the line is idle (OFF and ACTIVE) | W1/W13 | omitted | - | no wrong device: nothing at this point can be left out without being another cell's fault |
| idle-long: nothing happens by itself, however long the line is idle (OFF and ACTIVE) | W1/W13 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| idle-long: nothing happens by itself, however long the line is idle (OFF and ACTIVE) | W1/W13 | value inverted | - | no wrong device: no value at this point |
| idle-long: nothing happens by itself, however long the line is idle (OFF and ACTIVE) | W1/W13 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| idle-long: nothing happens by itself, however long the line is idle (OFF and ACTIVE) | W1/W13 | above the maximum | - | limit: the longest idle line in a row is 7 ms (PROFILE §5) |
| idle-long: nothing happens by itself, however long the line is idle (OFF and ACTIVE) | W1/W13 | too early | - | no wrong device: no earliest instant at this point |
| idle-long: nothing happens by itself, however long the line is idle (OFF and ACTIVE) | W1/W13 | done although forbidden | ACTIVE: a pull after 3,300 us of idle line | red S34-idle: drv (new row) |
| idle-long: nothing happens by itself, however long the line is idle (OFF and ACTIVE) | W1/W13 | done although forbidden | OFF: a pull after 3,300 us of idle line | red S34-idle: drv (new row) |
| idle-long: nothing happens by itself, however long the line is idle (OFF and ACTIVE) | W1/W13 | done although forbidden | ACTIVE: a pull after 6,600 us of idle line | red S34-idle: drv (new row) |
| idle-long: nothing happens by itself, however long the line is idle (OFF and ACTIVE) | W1/W13 | done although forbidden | OFF: a pull after 6,600 us of idle line | red S34-idle: drv (new row) |
| idle-long: nothing happens by itself, however long the line is idle (OFF and ACTIVE) | W1/W13 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| ready-own: looking at the line again after each of its own pulls, as soon as the debug host of §2.7 may pull: a synchronisation frame, an acknowledge, a negative acknowledge, a data frame | W3/§2.7 | omitted | not looking for 1,700 ns after the synchronisation frame of the entry; a low still there is measured from then | red S30-nak1200: seq (new row) |
| ready-own: looking at the line again after each of its own pulls, as soon as the debug host of §2.7 may pull: a synchronisation frame, an acknowledge, a negative acknowledge, a data frame | W3/§2.7 | omitted | not looking for 1,700 ns after the synchronisation frame after a communication reset; a low still there is measured from then | red S30-nak1200: seq (new row) |
| ready-own: looking at the line again after each of its own pulls, as soon as the debug host of §2.7 may pull: a synchronisation frame, an acknowledge, a negative acknowledge, a data frame | W3/§2.7 | omitted | not looking for 3,300 ns after its acknowledge; a low still there is measured from then | red S11-cancel: seq |
| ready-own: looking at the line again after each of its own pulls, as soon as the debug host of §2.7 may pull: a synchronisation frame, an acknowledge, a negative acknowledge, a data frame | W3/§2.7 | omitted | not looking for 1,500 ns after its negative acknowledge; a low still there is measured from then | red S30-nak1200: seq (new row) |
| ready-own: looking at the line again after each of its own pulls, as soon as the debug host of §2.7 may pull: a synchronisation frame, an acknowledge, a negative acknowledge, a data frame | W3/§2.7 | omitted | not looking for 450 ns after its data frame; a low still there is measured from then | red S30-nak1200: rx,seq (new row) |
| ready-own: looking at the line again after each of its own pulls, as soon as the debug host of §2.7 may pull: a synchronisation frame, an acknowledge, a negative acknowledge, a data frame | W3/§2.7 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| ready-own: looking at the line again after each of its own pulls, as soon as the debug host of §2.7 may pull: a synchronisation frame, an acknowledge, a negative acknowledge, a data frame | W3/§2.7 | value inverted | - | no wrong device: no value at this point |
| ready-own: looking at the line again after each of its own pulls, as soon as the debug host of §2.7 may pull: a synchronisation frame, an acknowledge, a negative acknowledge, a data frame | W3/§2.7 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| ready-own: looking at the line again after each of its own pulls, as soon as the debug host of §2.7 may pull: a synchronisation frame, an acknowledge, a negative acknowledge, a data frame | W3/§2.7 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| ready-own: looking at the line again after each of its own pulls, as soon as the debug host of §2.7 may pull: a synchronisation frame, an acknowledge, a negative acknowledge, a data frame | W3/§2.7 | too early | - | no wrong device: no earliest instant at this point |
| ready-own: looking at the line again after each of its own pulls, as soon as the debug host of §2.7 may pull: a synchronisation frame, an acknowledge, a negative acknowledge, a data frame | W3/§2.7 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| ready-own: looking at the line again after each of its own pulls, as soon as the debug host of §2.7 may pull: a synchronisation frame, an acknowledge, a negative acknowledge, a data frame | W3/§2.7 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| after-entry: the next step after the entry's synchronisation frame | W2/W8 | omitted | a communication reset that comes next is not seen | red S13-rst: seq |
| after-entry: the next step after the entry's synchronisation frame | W2/W8 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| after-entry: the next step after the entry's synchronisation frame | W2/W8 | value inverted | - | no wrong device: no value at this point |
| after-entry: the next step after the entry's synchronisation frame | W2/W8 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| after-entry: the next step after the entry's synchronisation frame | W2/W8 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| after-entry: the next step after the entry's synchronisation frame | W2/W8 | too early | - | no wrong device: no earliest instant at this point |
| after-entry: the next step after the entry's synchronisation frame | W2/W8 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| after-entry: the next step after the entry's synchronisation frame | W2/W8 | state kept from the exchange before | - | no wrong device: no command before the entry whose kind could be kept |
| after-srst: the next step after an SRST | W8 | omitted | a communication reset that comes next is not seen | red S30-nak1200: seq (new row) |
| after-srst: the next step after an SRST | W8 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| after-srst: the next step after an SRST | W8 | value inverted | - | no wrong device: no value at this point |
| after-srst: the next step after an SRST | W8 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| after-srst: the next step after an SRST | W8 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| after-srst: the next step after an SRST | W8 | too early | - | no wrong device: no earliest instant at this point |
| after-srst: the next step after an SRST | W8 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| after-srst: the next step after an SRST | W8 | state kept from the exchange before | a read that comes next is handled as the kind of the command before it (SRST, read or write) | red S02-srst: drv,seq |
| after-srst: the next step after an SRST | W8 | state kept from the exchange before | a write that comes next is handled as the kind of the command before it (SRST, read or write) | red S35-pairs1: drv,seq (new row) |
| after-w: the next step after a complete write | W8 | omitted | a communication reset that comes next is not seen | red S35-pairs1: seq (new row) |
| after-w: the next step after a complete write | W8 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| after-w: the next step after a complete write | W8 | value inverted | - | no wrong device: no value at this point |
| after-w: the next step after a complete write | W8 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| after-w: the next step after a complete write | W8 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| after-w: the next step after a complete write | W8 | too early | - | no wrong device: no earliest instant at this point |
| after-w: the next step after a complete write | W8 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| after-w: the next step after a complete write | W8 | state kept from the exchange before | an SRST that comes next is handled as the kind of the command before it (SRST, read or write) | red S35-pairs1: seq (new row) |
| after-w: the next step after a complete write | W8 | state kept from the exchange before | a read that comes next is handled as the kind of the command before it (SRST, read or write) | red S01-gl: seq |
| after-r: the next step after a complete read | W9 | omitted | a communication reset that comes next is not seen | red S13-rst: seq |
| after-r: the next step after a complete read | W9 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| after-r: the next step after a complete read | W9 | value inverted | - | no wrong device: no value at this point |
| after-r: the next step after a complete read | W9 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| after-r: the next step after a complete read | W9 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| after-r: the next step after a complete read | W9 | too early | - | no wrong device: no earliest instant at this point |
| after-r: the next step after a complete read | W9 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| after-r: the next step after a complete read | W9 | state kept from the exchange before | an SRST that comes next is handled as the kind of the command before it (SRST, read or write) | red S36-pairs2: seq (new row) |
| after-r: the next step after a complete read | W9 | state kept from the exchange before | a write that comes next is handled as the kind of the command before it (SRST, read or write) | red S05-two: drv,rx,seq |
| after-cancel0: the next step after a read cancelled before its first byte | W10 | omitted | a communication reset that comes next is not seen | red S15-rstread: seq |
| after-cancel0: the next step after a read cancelled before its first byte | W10 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| after-cancel0: the next step after a read cancelled before its first byte | W10 | value inverted | - | no wrong device: no value at this point |
| after-cancel0: the next step after a read cancelled before its first byte | W10 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| after-cancel0: the next step after a read cancelled before its first byte | W10 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| after-cancel0: the next step after a read cancelled before its first byte | W10 | too early | - | no wrong device: no earliest instant at this point |
| after-cancel0: the next step after a read cancelled before its first byte | W10 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| after-cancel0: the next step after a read cancelled before its first byte | W10 | state kept from the exchange before | an SRST that comes next is handled as the kind of the command before it (SRST, read or write) | red S35-pairs1: seq (new row) |
| after-cancel0: the next step after a read cancelled before its first byte | W10 | state kept from the exchange before | a write that comes next is handled as the kind of the command before it (SRST, read or write) | red S35-pairs1: drv,rx,seq (new row) |
| after-cancel0: the next step after a read cancelled before its first byte | W10 | state kept from the exchange before | the read stays pending | red S11-cancel: drv |
| after-cancelK: the next step after a read cancelled after a byte | W10 | omitted | a communication reset that comes next is not seen | red S15-rstread: seq |
| after-cancelK: the next step after a read cancelled after a byte | W10 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| after-cancelK: the next step after a read cancelled after a byte | W10 | value inverted | - | no wrong device: no value at this point |
| after-cancelK: the next step after a read cancelled after a byte | W10 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| after-cancelK: the next step after a read cancelled after a byte | W10 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| after-cancelK: the next step after a read cancelled after a byte | W10 | too early | - | no wrong device: no earliest instant at this point |
| after-cancelK: the next step after a read cancelled after a byte | W10 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| after-cancelK: the next step after a read cancelled after a byte | W10 | state kept from the exchange before | an SRST that comes next is handled as the kind of the command before it (SRST, read or write) | red S11-cancel: seq |
| after-cancelK: the next step after a read cancelled after a byte | W10 | state kept from the exchange before | a write that comes next is handled as the kind of the command before it (SRST, read or write) | red S35-pairs1: drv,rx,seq (new row) |
| after-cancelK: the next step after a read cancelled after a byte | W10 | state kept from the exchange before | the read stays pending | red S11-cancel: drv |
| after-arb0: the next step after an arbitration at the first data frame | W11 | omitted | - | no wrong device: the grammar has no reset right after an arbitration (§2.9: a command follows) |
| after-arb0: the next step after an arbitration at the first data frame | W11 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| after-arb0: the next step after an arbitration at the first data frame | W11 | value inverted | - | no wrong device: no value at this point |
| after-arb0: the next step after an arbitration at the first data frame | W11 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| after-arb0: the next step after an arbitration at the first data frame | W11 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| after-arb0: the next step after an arbitration at the first data frame | W11 | too early | - | no wrong device: no earliest instant at this point |
| after-arb0: the next step after an arbitration at the first data frame | W11 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| after-arb0: the next step after an arbitration at the first data frame | W11 | state kept from the exchange before | an SRST that comes next is handled as the kind of the command before it (SRST, read or write) | red S36-pairs2: seq (new row) |
| after-arb0: the next step after an arbitration at the first data frame | W11 | state kept from the exchange before | a write that comes next is handled as the kind of the command before it (SRST, read or write) | red S36-pairs2: drv,rx,seq (new row) |
| after-arb0: the next step after an arbitration at the first data frame | W11 | state kept from the exchange before | the read stays pending | red S12-arb: drv |
| after-arb0: the next step after an arbitration at the first data frame | W11 | state kept from the exchange before | the byte it did not send stays in the TX FIFO: the next read's first byte | red S12-arb: rx,seq |
| after-arbK: the next step after an arbitration at a later data frame | W11 | omitted | - | no wrong device: the grammar has no reset right after an arbitration (§2.9: a command follows) |
| after-arbK: the next step after an arbitration at a later data frame | W11 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| after-arbK: the next step after an arbitration at a later data frame | W11 | value inverted | - | no wrong device: no value at this point |
| after-arbK: the next step after an arbitration at a later data frame | W11 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| after-arbK: the next step after an arbitration at a later data frame | W11 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| after-arbK: the next step after an arbitration at a later data frame | W11 | too early | - | no wrong device: no earliest instant at this point |
| after-arbK: the next step after an arbitration at a later data frame | W11 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| after-arbK: the next step after an arbitration at a later data frame | W11 | state kept from the exchange before | an SRST that comes next is handled as the kind of the command before it (SRST, read or write) | red S36-pairs2: seq (new row) |
| after-arbK: the next step after an arbitration at a later data frame | W11 | state kept from the exchange before | a write that comes next is handled as the kind of the command before it (SRST, read or write) | red S12-arb: drv,rx,seq |
| after-arbK: the next step after an arbitration at a later data frame | W11 | state kept from the exchange before | the read stays pending | red S12-arb: drv |
| after-arbK: the next step after an arbitration at a later data frame | W11 | state kept from the exchange before | the byte it did not send stays in the TX FIFO: the next read's first byte | red S12-arb: rx,seq |
| after-rst: the next step after a communication reset on an idle line | W12 | omitted | a communication reset that comes next is not seen | red S35-pairs1: seq (new row) |
| after-rst: the next step after a communication reset on an idle line | W12 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| after-rst: the next step after a communication reset on an idle line | W12 | value inverted | - | no wrong device: no value at this point |
| after-rst: the next step after a communication reset on an idle line | W12 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| after-rst: the next step after a communication reset on an idle line | W12 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| after-rst: the next step after a communication reset on an idle line | W12 | too early | - | no wrong device: no earliest instant at this point |
| after-rst: the next step after a communication reset on an idle line | W12 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| after-rst: the next step after a communication reset on an idle line | W12 | state kept from the exchange before | an SRST that comes next is handled as the kind of the command before it (SRST, read or write) | red S36-pairs2: seq (new row) |
| after-rst: the next step after a communication reset on an idle line | W12 | state kept from the exchange before | a read that comes next is handled as the kind of the command before it (SRST, read or write) | red S35-pairs1: seq (new row) |
| after-rst: the next step after a communication reset on an idle line | W12 | state kept from the exchange before | a write that comes next is handled as the kind of the command before it (SRST, read or write) | red S30-nak1200: drv,rx,seq (new row) |
| after-rst-read: the next step after a communication reset with a read pending | W12 | omitted | a communication reset that comes next is not seen | red S36-pairs2: seq (new row) |
| after-rst-read: the next step after a communication reset with a read pending | W12 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| after-rst-read: the next step after a communication reset with a read pending | W12 | value inverted | - | no wrong device: no value at this point |
| after-rst-read: the next step after a communication reset with a read pending | W12 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| after-rst-read: the next step after a communication reset with a read pending | W12 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| after-rst-read: the next step after a communication reset with a read pending | W12 | too early | - | no wrong device: no earliest instant at this point |
| after-rst-read: the next step after a communication reset with a read pending | W12 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| after-rst-read: the next step after a communication reset with a read pending | W12 | state kept from the exchange before | an SRST that comes next is handled as the kind of the command before it (SRST, read or write) | red S36-pairs2: seq (new row) |
| after-rst-read: the next step after a communication reset with a read pending | W12 | state kept from the exchange before | a write that comes next is handled as the kind of the command before it (SRST, read or write) | red S36-pairs2: drv,rx,seq (new row) |
| after-brk-cmd: the next step after a communication reset inside a command frame | W12 | omitted | a communication reset that comes next is not seen | red S37-pairs3: seq (new row) |
| after-brk-cmd: the next step after a communication reset inside a command frame | W12 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| after-brk-cmd: the next step after a communication reset inside a command frame | W12 | value inverted | - | no wrong device: no value at this point |
| after-brk-cmd: the next step after a communication reset inside a command frame | W12 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| after-brk-cmd: the next step after a communication reset inside a command frame | W12 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| after-brk-cmd: the next step after a communication reset inside a command frame | W12 | too early | - | no wrong device: no earliest instant at this point |
| after-brk-cmd: the next step after a communication reset inside a command frame | W12 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| after-brk-cmd: the next step after a communication reset inside a command frame | W12 | state kept from the exchange before | an SRST that comes next is handled as the kind of the command before it (SRST, read or write) | red S37-pairs3: seq (new row) |
| after-brk-cmd: the next step after a communication reset inside a command frame | W12 | state kept from the exchange before | a read that comes next is handled as the kind of the command before it (SRST, read or write) | red S37-pairs3: drv,seq (new row) |
| after-brk-cmd: the next step after a communication reset inside a command frame | W12 | state kept from the exchange before | a write that comes next is handled as the kind of the command before it (SRST, read or write) | red S37-pairs3: drv,rx,seq (new row) |
| after-brk-cmd: the next step after a communication reset inside a command frame | W12 | state kept from the exchange before | the bits of the broken frame are kept for the next frame | red S14-brk: drv,seq |
| after-brk-hdr: the next step after a communication reset inside N or an address byte, or in the place of its header | W12 | omitted | a communication reset that comes next is not seen | red S37-pairs3: seq (new row) |
| after-brk-hdr: the next step after a communication reset inside N or an address byte, or in the place of its header | W12 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| after-brk-hdr: the next step after a communication reset inside N or an address byte, or in the place of its header | W12 | value inverted | - | no wrong device: no value at this point |
| after-brk-hdr: the next step after a communication reset inside N or an address byte, or in the place of its header | W12 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| after-brk-hdr: the next step after a communication reset inside N or an address byte, or in the place of its header | W12 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| after-brk-hdr: the next step after a communication reset inside N or an address byte, or in the place of its header | W12 | too early | - | no wrong device: no earliest instant at this point |
| after-brk-hdr: the next step after a communication reset inside N or an address byte, or in the place of its header | W12 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| after-brk-hdr: the next step after a communication reset inside N or an address byte, or in the place of its header | W12 | state kept from the exchange before | an SRST that comes next is handled as the kind of the command before it (SRST, read or write) | red S37-pairs3: seq (new row) |
| after-brk-hdr: the next step after a communication reset inside N or an address byte, or in the place of its header | W12 | state kept from the exchange before | a read that comes next is handled as the kind of the command before it (SRST, read or write) | red S37-pairs3: seq (new row) |
| after-brk-hdr: the next step after a communication reset inside N or an address byte, or in the place of its header | W12 | state kept from the exchange before | a write that comes next is handled as the kind of the command before it (SRST, read or write) | red S32-brkbyte: drv,rx,seq (new row) |
| after-brk-hdr: the next step after a communication reset inside N or an address byte, or in the place of its header | W12 | state kept from the exchange before | the bits of the broken frame are kept for the next frame | red S32-brkbyte: drv,seq (new row) |
| after-brk-hdr: the next step after a communication reset inside N or an address byte, or in the place of its header | W12 | state kept from the exchange before | the broken command goes on after the reset | red S32-brkbyte: seq (new row) |
| after-brk-wdata: the next step after a communication reset inside a write byte, or in the place of its header | W12 | omitted | a communication reset that comes next is not seen | red S37-pairs3: seq (new row) |
| after-brk-wdata: the next step after a communication reset inside a write byte, or in the place of its header | W12 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| after-brk-wdata: the next step after a communication reset inside a write byte, or in the place of its header | W12 | value inverted | - | no wrong device: no value at this point |
| after-brk-wdata: the next step after a communication reset inside a write byte, or in the place of its header | W12 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| after-brk-wdata: the next step after a communication reset inside a write byte, or in the place of its header | W12 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| after-brk-wdata: the next step after a communication reset inside a write byte, or in the place of its header | W12 | too early | - | no wrong device: no earliest instant at this point |
| after-brk-wdata: the next step after a communication reset inside a write byte, or in the place of its header | W12 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| after-brk-wdata: the next step after a communication reset inside a write byte, or in the place of its header | W12 | state kept from the exchange before | an SRST that comes next is handled as the kind of the command before it (SRST, read or write) | red S37-pairs3: seq (new row) |
| after-brk-wdata: the next step after a communication reset inside a write byte, or in the place of its header | W12 | state kept from the exchange before | a read that comes next is handled as the kind of the command before it (SRST, read or write) | red S14-brk: seq |
| after-brk-wdata: the next step after a communication reset inside a write byte, or in the place of its header | W12 | state kept from the exchange before | the bits of the broken frame are kept for the next frame | red S14-brk: drv,rx,seq |
| after-brk-wdata: the next step after a communication reset inside a write byte, or in the place of its header | W12 | state kept from the exchange before | the broken command goes on after the reset | red S14-brk: seq |

### AM2302 sensor

Totals: 128 cells of the cross product; 92 wrong devices built; red on a mandatory row 92; equivalent 0; limit 3; uncovered 0; cells without a wrong device 90.

Added after the first blind round: 5 points (start-ctx, start-max, short-sum, ready-ctx, idle-long), 40 cells of the cross product, 16 wrong devices. Red on no row of the old list (uncovered before any new row): 12 of these 16, and 12 of all 92 wrong devices.

| Point | Rule | Wrong behaviour | Wrong device | Outcome |
|---|---|---|---|---|
| idle: nothing is pulled while idle and during a start signal | A1 | omitted | - | no wrong device: nothing at this point can be left out without being another cell's fault |
| idle: nothing is pulled while idle and during a start signal | A1 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| idle: nothing is pulled while idle and during a start signal | A1 | value inverted | - | no wrong device: no value at this point |
| idle: nothing is pulled while idle and during a start signal | A1 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| idle: nothing is pulled while idle and during a start signal | A1 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| idle: nothing is pulled while idle and during a start signal | A1 | too early | - | no wrong device: no earliest instant at this point |
| idle: nothing is pulled while idle and during a start signal | A1 | done although forbidden | a pull during the start signal | red M01-gl: drv |
| idle: nothing is pulled while idle and during a start signal | A1 | done although forbidden | a pull 150 us after the end of an answer | red M01-gl: drv,seq |
| idle: nothing is pulled while idle and during a start signal | A1 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| start: a start of 800 us or more is answered | A2 | omitted | no response to a valid start | red M01-gl: rx,seq |
| start: a start of 800 us or more is answered | A2 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| start: a start of 800 us or more is answered | A2 | value inverted | - | no wrong device: no value at this point |
| start: a start of 800 us or more is answered | A2 | below the minimum | a start of more than 10 ms is not answered (a timer that runs over) | red M08-s20000: rx,seq |
| start: a start of 800 us or more is answered | A2 | above the maximum | threshold 900 us: a start of 800 us is not answered | red M07-s800: rx,seq |
| start: a start of 800 us or more is answered | A2 | too early | - | no wrong device: no earliest instant at this point |
| start: a start of 800 us or more is answered | A2 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| start: a start of 800 us or more is answered | A2 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| short: a start that is too short is not answered and uses nothing up | A3 | omitted | - | no wrong device: nothing at this point can be left out without being another cell's fault |
| short: a start that is too short is not answered and uses nothing up | A3 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| short: a start that is too short is not answered and uses nothing up | A3 | value inverted | - | no wrong device: no value at this point |
| short: a start that is too short is not answered and uses nothing up | A3 | below the minimum | threshold 300 us: a start of 400 us is answered | red M09-short: drv,seq |
| short: a start that is too short is not answered and uses nothing up | A3 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| short: a start that is too short is not answered and uses nothing up | A3 | too early | - | no wrong device: no earliest instant at this point |
| short: a start that is too short is not answered and uses nothing up | A3 | done although forbidden | threshold 40 us: every short start is answered | red M09-short: drv,seq |
| short: a start that is too short is not answered and uses nothing up | A3 | state kept from the exchange before | a short start uses up two TX words | red M09-short: rx,seq |
| go: Tgo: from the rise to the response | A4 | omitted | - | no wrong device: the cell start/omitted |
| go: Tgo: from the rise to the response | A4 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| go: Tgo: from the rise to the response | A4 | value inverted | - | no wrong device: no value at this point |
| go: Tgo: from the rise to the response | A4 | below the minimum | Tgo 19,999 ns | red M01-gl: tim |
| go: Tgo: from the rise to the response | A4 | above the maximum | Tgo 200,001 ns | red M01-gl: tim |
| go: Tgo: from the rise to the response | A4 | too early | - | no wrong device: no earliest instant at this point |
| go: Tgo: from the rise to the response | A4 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| go: Tgo: from the rise to the response | A4 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| response: the response: Trel low, Treh high | A4 | omitted | - | no wrong device: the cell start/omitted |
| response: the response: Trel low, Treh high | A4 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| response: the response: Trel low, Treh high | A4 | value inverted | - | no wrong device: no value at this point |
| response: the response: Trel low, Treh high | A4 | below the minimum | Trel 74,999 ns | red M01-gl: tim |
| response: the response: Trel low, Treh high | A4 | below the minimum | Treh 74,999 ns | red M01-gl: tim |
| response: the response: Trel low, Treh high | A4 | above the maximum | Trel 85,001 ns | red M01-gl: tim |
| response: the response: Trel low, Treh high | A4 | above the maximum | Treh 85,001 ns | red M01-gl: tim |
| response: the response: Trel low, Treh high | A4 | too early | - | no wrong device: no earliest instant at this point |
| response: the response: Trel low, Treh high | A4 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| response: the response: Trel low, Treh high | A4 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | omitted | 39 bits | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | done twice | 41 bits | red M01-gl: drv,seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | humidity bit 15 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | humidity bit 14 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | humidity bit 13 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | humidity bit 12 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | humidity bit 11 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | humidity bit 10 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | humidity bit 9 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | humidity bit 8 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | humidity bit 7 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | humidity bit 6 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | humidity bit 5 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | humidity bit 4 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | humidity bit 3 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | humidity bit 2 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | humidity bit 1 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | humidity bit 0 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | temperature bit 15 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | temperature bit 14 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | temperature bit 13 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | temperature bit 12 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | temperature bit 11 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | temperature bit 10 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | temperature bit 9 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | temperature bit 8 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | temperature bit 7 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | temperature bit 6 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | temperature bit 5 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | temperature bit 4 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | temperature bit 3 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | temperature bit 2 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | temperature bit 1 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | value inverted | temperature bit 0 inverted | red M01-gl: seq |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | below the minimum | TLOW 47,999 ns | red M01-gl: tim |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | below the minimum | TH0 21,999 ns | red M01-gl: tim |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | below the minimum | TH1 67,999 ns | red M01-gl: tim |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | above the maximum | TLOW 55,001 ns | red M01-gl: tim |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | above the maximum | TH0 30,001 ns | red M01-gl: tim |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | above the maximum | TH1 75,001 ns | red M01-gl: tim |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | too early | - | no wrong device: no earliest instant at this point |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| bits: 40 bits, TLOW and TH0 / TH1, most significant first, humidity then temperature | A5 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| checksum: the checksum byte, computed by the chip | A6 | omitted | the checksum byte is 0 | red M01-gl: rx,seq |
| checksum: the checksum byte, computed by the chip | A6 | omitted | the sum of three bytes only | red M01-gl: rx,seq |
| checksum: the checksum byte, computed by the chip | A6 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| checksum: the checksum byte, computed by the chip | A6 | value inverted | checksum bit 7 inverted | red M01-gl: seq |
| checksum: the checksum byte, computed by the chip | A6 | value inverted | checksum bit 6 inverted | red M01-gl: seq |
| checksum: the checksum byte, computed by the chip | A6 | value inverted | checksum bit 5 inverted | red M01-gl: seq |
| checksum: the checksum byte, computed by the chip | A6 | value inverted | checksum bit 4 inverted | red M01-gl: seq |
| checksum: the checksum byte, computed by the chip | A6 | value inverted | checksum bit 3 inverted | red M01-gl: seq |
| checksum: the checksum byte, computed by the chip | A6 | value inverted | checksum bit 2 inverted | red M01-gl: seq |
| checksum: the checksum byte, computed by the chip | A6 | value inverted | checksum bit 1 inverted | red M01-gl: seq |
| checksum: the checksum byte, computed by the chip | A6 | value inverted | checksum bit 0 inverted | red M01-gl: seq |
| checksum: the checksum byte, computed by the chip | A6 | value inverted | the exclusive-or of the four bytes (no carries) | red M01-gl: rx,seq |
| checksum: the checksum byte, computed by the chip | A6 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| checksum: the checksum byte, computed by the chip | A6 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| checksum: the checksum byte, computed by the chip | A6 | too early | - | no wrong device: no earliest instant at this point |
| checksum: the checksum byte, computed by the chip | A6 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| checksum: the checksum byte, computed by the chip | A6 | state kept from the exchange before | the sum starts from the checksum of the read before | red M10-two: rx,seq |
| end: the end pull Ten, then nothing | A7 | omitted | no end pull | red M01-gl: seq |
| end: the end pull Ten, then nothing | A7 | done twice | two end pulls | red M01-gl: drv,seq |
| end: the end pull Ten, then nothing | A7 | value inverted | - | no wrong device: no value at this point |
| end: the end pull Ten, then nothing | A7 | below the minimum | Ten 44,999 ns | red M01-gl: tim |
| end: the end pull Ten, then nothing | A7 | above the maximum | Ten 55,001 ns | red M01-gl: tim |
| end: the end pull Ten, then nothing | A7 | too early | - | no wrong device: no earliest instant at this point |
| end: the end pull Ten, then nothing | A7 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| end: the end pull Ten, then nothing | A7 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| words: each answered start uses the next two TX words | A8 | omitted | - | no wrong device: nothing at this point can be left out without being another cell's fault |
| words: each answered start uses the next two TX words | A8 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| words: each answered start uses the next two TX words | A8 | value inverted | temperature sent before humidity | red M01-gl: seq |
| words: each answered start uses the next two TX words | A8 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| words: each answered start uses the next two TX words | A8 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| words: each answered start uses the next two TX words | A8 | too early | - | no wrong device: no earliest instant at this point |
| words: each answered start uses the next two TX words | A8 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| words: each answered start uses the next two TX words | A8 | state kept from the exchange before | the second read repeats the words of the first | red M10-two: rx,seq |
| rx: one RX word per answered start: the checksum | A8 | omitted | no RX word | red M01-gl: rx |
| rx: one RX word per answered start: the checksum | A8 | done twice | two RX words per answer | red M01-gl: rx |
| rx: one RX word per answered start: the checksum | A8 | value inverted | bit 0 of the RX word inverted | red M01-gl: rx |
| rx: one RX word per answered start: the checksum | A8 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| rx: one RX word per answered start: the checksum | A8 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| rx: one RX word per answered start: the checksum | A8 | too early | - | no wrong device: no earliest instant at this point |
| rx: one RX word per answered start: the checksum | A8 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| rx: one RX word per answered start: the checksum | A8 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| ready: ready for the next start 100 us after the end | A9 | omitted | deaf for 200 us after its end pull | red M10-two: rx,seq |
| ready: ready for the next start 100 us after the end | A9 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| ready: ready for the next start 100 us after the end | A9 | value inverted | - | no wrong device: no value at this point |
| ready: ready for the next start 100 us after the end | A9 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| ready: ready for the next start 100 us after the end | A9 | above the maximum | - | limit: the manual's 2 s between reads is not run (PROFILE §5) |
| ready: ready for the next start 100 us after the end | A9 | too early | - | no wrong device: no earliest instant at this point |
| ready: ready for the next start 100 us after the end | A9 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| ready: ready for the next start 100 us after the end | A9 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| start-ctx: the start threshold (not at 400 us, at 800 us) in every context: the first start, the start after an answer, the start after a start that was too short | A2/A3 | omitted | - | no wrong device: nothing at this point can be left out without being another cell's fault |
| start-ctx: the start threshold (not at 400 us, at 800 us) in every context: the first start, the start after an answer, the start after a start that was too short | A2/A3 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| start-ctx: the start threshold (not at 400 us, at 800 us) in every context: the first start, the start after an answer, the start after a start that was too short | A2/A3 | value inverted | - | no wrong device: no value at this point |
| start-ctx: the start threshold (not at 400 us, at 800 us) in every context: the first start, the start after an answer, the start after a start that was too short | A2/A3 | below the minimum | the first start: threshold 300 us (a start of 400 us is answered) | red M09-short: drv,seq |
| start-ctx: the start threshold (not at 400 us, at 800 us) in every context: the first start, the start after an answer, the start after a start that was too short | A2/A3 | below the minimum | a start after an answer: threshold 300 us (a start of 400 us is answered) | red M14-s800: drv,seq (new row) |
| start-ctx: the start threshold (not at 400 us, at 800 us) in every context: the first start, the start after an answer, the start after a start that was too short | A2/A3 | below the minimum | a start after a start that was too short: threshold 300 us (a start of 400 us is answered) | red M11-mix: drv,seq |
| start-ctx: the start threshold (not at 400 us, at 800 us) in every context: the first start, the start after an answer, the start after a start that was too short | A2/A3 | above the maximum | the first start: threshold 900 us (a start of 800 us is not answered) | red M07-s800: rx,seq |
| start-ctx: the start threshold (not at 400 us, at 800 us) in every context: the first start, the start after an answer, the start after a start that was too short | A2/A3 | above the maximum | a start after an answer: threshold 900 us (a start of 800 us is not answered) | red M14-s800: rx,seq (new row) |
| start-ctx: the start threshold (not at 400 us, at 800 us) in every context: the first start, the start after an answer, the start after a start that was too short | A2/A3 | above the maximum | a start after a start that was too short: threshold 900 us (a start of 800 us is not answered) | red M13-shorts: rx,seq (new row) |
| start-ctx: the start threshold (not at 400 us, at 800 us) in every context: the first start, the start after an answer, the start after a start that was too short | A2/A3 | too early | - | no wrong device: no earliest instant at this point |
| start-ctx: the start threshold (not at 400 us, at 800 us) in every context: the first start, the start after an answer, the start after a start that was too short | A2/A3 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| start-ctx: the start threshold (not at 400 us, at 800 us) in every context: the first start, the start after an answer, the start after a start that was too short | A2/A3 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| start-max: the longest start signal (20 ms) in every context | A2 | omitted | - | no wrong device: nothing at this point can be left out without being another cell's fault |
| start-max: the longest start signal (20 ms) in every context | A2 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| start-max: the longest start signal (20 ms) in every context | A2 | value inverted | - | no wrong device: no value at this point |
| start-max: the longest start signal (20 ms) in every context | A2 | below the minimum | the first start: a start of more than 10 ms is not answered | red M08-s20000: rx,seq |
| start-max: the longest start signal (20 ms) in every context | A2 | above the maximum | - | limit: a start of 20 ms only as the first start of a row (PROFILE §5) |
| start-max: the longest start signal (20 ms) in every context | A2 | too early | - | no wrong device: no earliest instant at this point |
| start-max: the longest start signal (20 ms) in every context | A2 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| start-max: the longest start signal (20 ms) in every context | A2 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| short-sum: each start signal is measured alone | A3 | omitted | - | no wrong device: nothing at this point can be left out without being another cell's fault |
| short-sum: each start signal is measured alone | A3 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| short-sum: each start signal is measured alone | A3 | value inverted | - | no wrong device: no value at this point |
| short-sum: each start signal is measured alone | A3 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| short-sum: each start signal is measured alone | A3 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| short-sum: each start signal is measured alone | A3 | too early | - | no wrong device: no earliest instant at this point |
| short-sum: each start signal is measured alone | A3 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| short-sum: each start signal is measured alone | A3 | state kept from the exchange before | the low times of two short starts add up | red M13-shorts: drv,seq (new row) |
| ready-ctx: looking at the line again 100 us after an answer and after a start that was too short | A9/A3 | omitted | not looking for 350 us after its end pull; a low still there is measured from then | red M14-s800: rx,seq (new row) |
| ready-ctx: looking at the line again 100 us after an answer and after a start that was too short | A9/A3 | omitted | not looking for 600 us after a start that was too short; a low still there is measured from then | red M13-shorts: rx,seq (new row) |
| ready-ctx: looking at the line again 100 us after an answer and after a start that was too short | A9/A3 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| ready-ctx: looking at the line again 100 us after an answer and after a start that was too short | A9/A3 | value inverted | - | no wrong device: no value at this point |
| ready-ctx: looking at the line again 100 us after an answer and after a start that was too short | A9/A3 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| ready-ctx: looking at the line again 100 us after an answer and after a start that was too short | A9/A3 | above the maximum | - | no wrong device: no quantity with a maximum at this point |
| ready-ctx: looking at the line again 100 us after an answer and after a start that was too short | A9/A3 | too early | - | no wrong device: no earliest instant at this point |
| ready-ctx: looking at the line again 100 us after an answer and after a start that was too short | A9/A3 | done although forbidden | - | no wrong device: nothing forbidden at this point that is not another cell's |
| ready-ctx: looking at the line again 100 us after an answer and after a start that was too short | A9/A3 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |
| idle-long: nothing happens by itself, however long the line is idle, in every context | A1 | omitted | - | no wrong device: nothing at this point can be left out without being another cell's fault |
| idle-long: nothing happens by itself, however long the line is idle, in every context | A1 | done twice | - | no wrong device: nothing at this point is an element that can come twice |
| idle-long: nothing happens by itself, however long the line is idle, in every context | A1 | value inverted | - | no wrong device: no value at this point |
| idle-long: nothing happens by itself, however long the line is idle, in every context | A1 | below the minimum | - | no wrong device: no quantity with a minimum at this point |
| idle-long: nothing happens by itself, however long the line is idle, in every context | A1 | above the maximum | - | limit: the longest idle line in a row is 7 ms (PROFILE §5) |
| idle-long: nothing happens by itself, however long the line is idle, in every context | A1 | too early | - | no wrong device: no earliest instant at this point |
| idle-long: nothing happens by itself, however long the line is idle, in every context | A1 | done although forbidden | the first start: falls into a response after 3,300 us of idle line | red M15-idle: drv (new row) |
| idle-long: nothing happens by itself, however long the line is idle, in every context | A1 | done although forbidden | the first start: falls into a response after 6,600 us of idle line | red M15-idle: drv (new row) |
| idle-long: nothing happens by itself, however long the line is idle, in every context | A1 | done although forbidden | a start after an answer: falls into a response after 3,300 us of idle line | red M15-idle: drv (new row) |
| idle-long: nothing happens by itself, however long the line is idle, in every context | A1 | done although forbidden | a start after an answer: falls into a response after 6,600 us of idle line | red M15-idle: drv (new row) |
| idle-long: nothing happens by itself, however long the line is idle, in every context | A1 | done although forbidden | a start after a start that was too short: falls into a response after 3,300 us of idle line | red M15-idle: drv,seq (new row) |
| idle-long: nothing happens by itself, however long the line is idle, in every context | A1 | done although forbidden | a start after a start that was too short: falls into a response after 6,600 us of idle line | red M15-idle: drv,seq (new row) |
| idle-long: nothing happens by itself, however long the line is idle, in every context | A1 | state kept from the exchange before | - | no wrong device: no state at this point that outlives an exchange |

## Part 3: structure of the rows

### SWIM: every pair (how a step left the exchange, the kind of the next step)

Endings: `d3swim_spec.ENDS` (an idle step between two steps does not break the pair). The first mandatory
row that has the pair; "-" where the grammar has no such pair (PROFILE §2.9), with the reason.

| After | `srst` | `r` | `w` | `rst` |
|---|---|---|---|---|
| entry: the entry's synchronisation frame | S02-srst | S03-read8 | S01-gl | S13-rst |
| srst: an SRST | S35-pairs1 | S02-srst | S35-pairs1 | S30-nak1200 |
| w: a complete write | S35-pairs1 | S01-gl | S35-pairs1 | S35-pairs1 |
| r: a complete read | S02-srst | S08-paddr | S05-two | S13-rst |
| cancel0: a read cancelled before its first byte | S35-pairs1 | S11-cancel | S35-pairs1 | S15-rstread |
| cancelK: a read cancelled after a byte | S11-cancel | S35-pairs1 | S35-pairs1 | S15-rstread |
| arb0: an arbitration at the first data frame | S36-pairs2 | S12-arb | S36-pairs2 | - (after an arbitration the next step is a command) |
| arbK: an arbitration at a later data frame | S36-pairs2 | S36-pairs2 | S12-arb | - (after an arbitration the next step is a command) |
| rst: a communication reset on an idle line | S33-brk16 | S13-rst | S30-nak1200 | S35-pairs1 |
| rst-read: a communication reset with a read pending | S15-rstread | S15-rstread | S36-pairs2 | S36-pairs2 |
| brk-cmd: a communication reset inside a command frame | S14-brk | S31-brkcmd | S31-brkcmd | S37-pairs3 |
| brk-hdr: a communication reset inside N or an address byte, or in the place of its header | S37-pairs3 | S32-brkbyte | S32-brkbyte | S37-pairs3 |
| brk-wdata: a communication reset inside a write byte, or in the place of its header | S37-pairs3 | S14-brk | S32-brkbyte | S37-pairs3 |

### AM2302: every context of a start signal

For each context: the row with a start of 400 us (too short) and the row with a start of 800 us (the
shortest valid one), each with the shortest idle line before it, and the longest idle line before a start.

| Context | Start of 400 us | Start of 800 us | Longest idle line before a start |
|---|---|---|---|
| the first start of a run | M09-short (0 us after what came before) | M07-s800 (0 us after what came before) | M15-idle (7,000 us of idle line) |
| a start after an answer | M14-s800 (100 us after what came before) | M14-s800 (100 us after what came before) | M15-idle (7,100 us of idle line) |
| a start after a start that was too short | M11-mix (300 us after what came before) | M13-shorts (300 us after what came before) | M15-idle (7,300 us of idle line) |

## Part 4: the crossings (added after the second blind round; PROFILE §8)

A cell gives, for each of its wrong devices, the first mandatory row that is red and its red columns, then
the first row that has the cell by its text ("in ..."). **(new)**: no row of the lists as they were
before the second blind round (S01-S37, M01-M15) does. "-": the grammar has no such cell (reasons under
the table). **not taken**: a declared limit (PROFILE §5, §8.4).

### SWIM table 1: the moment at which the debug host opens x what it opens with

Cells: 61, of them 6 that the grammar does not have; 55 wrong devices. Uncovered before any new row (no row of the lists of r4 has the cell by its text, or none turns its wrong device red): 32 of the 55 cells. Taken by the new rows (S38-S41): 32. Declared as not taken: 0. Left uncovered: 0. The counts take tables 1 and 2 together.

The moments and the earliest instant the rows put an opening at:

- `entry-sync`: after the synchronisation frame of the entry; lead=300: 300 ns after its end.
- `reset-sync`: after the synchronisation frame that answers a reset; lead=300: 300 ns after its end.
- `cmd-end`: after the chip's acknowledge that ends a command; per=2200: 2,200 ns after its fall.
- `in-cmd`: after the chip's acknowledge inside a command; per=2200: 2,200 ns after its fall.
- `nack`: after the chip's negative acknowledge (the frame again); per=2200: 250 ns after its rise.
- `read-end`: after the debug host's acknowledge of a read's last byte; per=2200: 2,200 ns after its fall.
- `cancel0`: a read pending, before its first byte (/c0); 2,900 ns after the fall of the chip's acknowledge.
- `cancelK`: a read pending, after a byte (/cK); 2,600 ns after the fall of the debug host's acknowledge.
- `arb1`: the chip's own header of a data frame, arb=1 (/aK); 1 ns after its fall.
- `arb250`: the chip's own header of a data frame, arb=250 (/aK); 250 ns after its fall.

The openings and the wrong device of each column:

- `h1200`: a header of 1,200 ns (t0=1200) at the earliest instant. Wrong device (at `cmd-end`; the times follow the moment's earliest instant): not looking for 3,250 ns after the chip's acknowledge that ends a command. At an arbitration: looks for the debug host's header once, 1,251 ns after its own header fall.
- `h2500`: a header of 2,500 ns (t0=2500). Wrong device (at `cmd-end`; the times follow the moment's earliest instant): reset threshold 2,450 ns for the low that opens there.
- `slow`: a frame with a 1 before its last bit at per=3000 t1=150. Wrong device (at `cmd-end`; the times follow the moment's earliest instant): drops the frame that opens there when a bit begins more than 2,700 ns after the rise before it.
- `r8500`: a reset of 8,500 ns at the earliest instant. Wrong device (at `cmd-end`; the times follow the moment's earliest instant): not looking for 2,600 ns after the chip's acknowledge that ends a command; reset threshold 8,000 ns.
- `r16000`: a reset of 16,000 ns. Wrong device (at `cmd-end`; the times follow the moment's earliest instant): a low over 12,800 ns that opens there is no reset (a counter that wraps).

| Moment | `h1200` | `h2500` | `slow` | `r8500` | `r16000` |
|---|---|---|---|---|---|
| `entry-sync` | S30-nak1200: seq; in S30-nak1200 | S01-gl: drv,seq; in S01-gl | S40-slow250: seq **(new)**; in S40-slow250 **(new)** | S38-fast1: seq **(new)**; in S38-fast1 **(new)** | S13-rst: seq; in S13-rst |
| `reset-sync` | S30-nak1200: seq; in S30-nak1200 | S13-rst: drv,seq; in S13-rst | S40-slow250: seq **(new)**; in S40-slow250 **(new)** | S38-fast1: seq **(new)**; in S38-fast1 **(new)** | S35-pairs1: seq; in S35-pairs1 |
| `cmd-end` | S23-dec: seq; in S23-dec | S01-gl: drv,seq; in S01-gl | S40-slow250: seq **(new)**; in S40-slow250 **(new)** | S38-fast1: seq **(new)**; in S38-fast1 **(new)** | S30-nak1200: seq; in S30-nak1200 |
| `in-cmd` | S23-dec: seq; in S23-dec | S01-gl: drv,seq; in S01-gl | S40-slow250: seq **(new)**; in S40-slow250 **(new)** | S38-fast1: seq **(new)**; in S38-fast1 **(new)** | S33-brk16: seq; in S33-brk16 |
| `nack` | S30-nak1200: seq; in S30-nak1200 | S06-pcmd: drv,seq; in S06-pcmd | S40-slow250: seq **(new)**; in S40-slow250 **(new)** | - | - |
| `read-end` | S30-nak1200: seq; in S30-nak1200 | S02-srst: drv,seq; in S02-srst | S40-slow250: seq **(new)**; in S40-slow250 **(new)** | S38-fast1: seq **(new)**; in S38-fast1 **(new)** | S33-brk16: seq; in S40-slow250 **(new)** |
| `cancel0` | S38-fast1: seq **(new)**; in S38-fast1 **(new)** | S11-cancel: drv,seq; in S11-cancel | S40-slow250: seq **(new)**; in S40-slow250 **(new)** | S15-rstread: seq; in S15-rstread | S36-pairs2: seq; in S36-pairs2 |
| `cancelK` | S38-fast1: seq **(new)**; in S38-fast1 **(new)** | S11-cancel: drv,seq; in S11-cancel | S40-slow250: seq **(new)**; in S40-slow250 **(new)** | S38-fast1: seq **(new)**; in S38-fast1 **(new)** | S15-rstread: seq; in S15-rstread |
| `arb1` | S38-fast1: drv,seq **(new)**; in S38-fast1 **(new)** | S12-arb: drv,seq; in S29-arb1 | S40-slow250: seq **(new)**; in S41-slow1 **(new)** | - | - |
| `arb250` | S38-fast1: drv,seq **(new)**; in S39-fast250 **(new)** | S12-arb: drv,seq; in S28-arb250 | S40-slow250: seq **(new)**; in S40-slow250 **(new)** | - | - |

"-": `arb1`: after /aK the next step is a command (§2.9); `arb250`: after /aK the next step is a command (§2.9); `nack`: after a negative acknowledge the debug host sends the frame again (§2.7): no reset there.

### SWIM table 2: the debug host's longest wait inside a frame (per=3000 t1=150: 2,850 ns from the rise of a 1 to the next fall) x the place where the chip waits

Wrong device of every cell: drops the frame when that element begins more than 2,700 ns after the rise
before it. The places after a 0 are not cells: the next fall comes at most 1,500 ns after its rise.

| The chip waits for | Outcome |
|---|---|
| b0 of a command, after b1 = 1 | S40-slow250: seq **(new)** |
| pb of a command, after b0 = 1 | S40-slow250: seq **(new)** |
| b6 of a byte, after b7 = 1 | S40-slow250: seq **(new)** |
| b5 of a byte, after b6 = 1 | S40-slow250: seq **(new)** |
| b4 of a byte, after b5 = 1 | S40-slow250: seq **(new)** |
| b3 of a byte, after b4 = 1 | S40-slow250: seq **(new)** |
| b2 of a byte, after b3 = 1 | S40-slow250: seq **(new)** |
| b1 of a byte, after b2 = 1 | S40-slow250: seq **(new)** |
| b0 of a byte, after b1 = 1 | S40-slow250: seq **(new)** |
| pb of a byte, after b0 = 1 | S40-slow250: seq **(new)** |
| the debug host's acknowledge of a data frame, after the chip's pb = 1 | S40-slow250: drv,seq,tim **(new)** |

### AM2302: what came before a start signal x the length of the start

Cells: 48, of them 0 that the grammar does not have; 53 wrong devices. Uncovered before any new row (no row of the lists of r4 has the cell by its text, or none turns its wrong device red): 38 of the 48 cells. Taken by the new rows (M16-M21): 21. Declared as not taken: 17. Left uncovered: 0.

Wrong device of a cell with a short start: a start of that length (0 to 100, 100 to 300, 300 to 600 us) is
answered there; of a cell with a valid start: a start of that length (600 to 900, 1,500 to 2,000, 3,000
to 3,600, 6,300 to 6,900 us, over 16 ms) is not answered there. Second device of the cells `800 us` after
a short start or an answer: not looking for 350 us (150 us after an answer) after it, start threshold
780 us. Third device of the cell 200 us after 200 us: the lows of short starts under 300 us add up.

| Before the start | 50 us (too short) | 200 us (too short) | 400 us (too short) | 800 us | 1,700 us | 3,300 us | 6,600 us | 20,000 us |
|---|---|---|---|---|---|---|---|---|
| the first start of the run | M17-short50: drv,seq **(new)**; in M17-short50 **(new)** | M16-short200: drv,seq **(new)**; in M16-short200 **(new)** | M09-short: drv,seq; in M09-short | M07-s800: rx,seq; in M07-s800 | M19-s1700: rx,seq **(new)**; in M19-s1700 **(new)** | M20-s3300: rx,seq **(new)**; in M20-s3300 **(new)** | M21-s6600: rx,seq **(new)**; in M21-s6600 **(new)** | M08-s20000: rx,seq; in M08-s20000 |
| an idle line of 7 ms | M18-idleshort: drv,seq **(new)**; in M18-idleshort **(new)** | M18-idleshort: drv,seq **(new)**; in M18-idleshort **(new)** | M18-idleshort: drv,seq **(new)**; in M18-idleshort **(new)** | M15-idle: rx,seq; in M15-idle | **not taken**; in no row | **not taken**; in no row | **not taken**; in no row | **not taken**; in no row |
| a short start of 50 us | M16-short200: drv,seq **(new)**; in M16-short200 **(new)** | M16-short200: drv,seq **(new)**; in M16-short200 **(new)** | M11-mix: drv,seq; in M11-mix | M16-short200: rx,seq **(new)**; M16-short200: rx,seq **(new)**; in M16-short200 **(new)** | **not taken**; in no row | **not taken**; in no row | **not taken**; in no row | **not taken**; in no row |
| a short start of 200 us | M16-short200: drv,seq **(new)**; in M16-short200 **(new)** | M16-short200: drv,seq **(new)**; M16-short200: drv,seq **(new)**; in M16-short200 **(new)** | M16-short200: drv,seq **(new)**; in M16-short200 **(new)** | M17-short50: rx,seq **(new)**; M17-short50: rx,seq **(new)**; in M17-short50 **(new)** | **not taken**; in no row | **not taken**; in no row | **not taken**; in no row | **not taken**; in no row |
| a short start of 400 us | M16-short200: drv,seq **(new)**; in M16-short200 **(new)** | M17-short50: drv,seq **(new)**; in M17-short50 **(new)** | M13-shorts: drv,seq; in M13-shorts | M13-shorts: rx,seq; M13-shorts: rx,seq; in M13-shorts | **not taken**; in no row | **not taken**; in no row | **not taken**; in no row | **not taken**; in no row |
| the end of an answer | M11-mix: drv,seq; in M11-mix | M21-s6600: drv,seq **(new)**; in M21-s6600 **(new)** | M14-s800: drv,seq; in M14-s800 | M14-s800: rx,seq; M14-s800: rx,seq; in M14-s800 | M20-s3300: rx,seq **(new)**; in M20-s3300 **(new)** | M21-s6600: rx,seq **(new)**; in M21-s6600 **(new)** | M19-s1700: rx,seq **(new)**; in M19-s1700 **(new)** | **not taken**; in no row |

Not taken: a start between the ends is the first start of a row or follows an answer; a start of 20 ms is the first start of a row only (0.8 M cycles each).

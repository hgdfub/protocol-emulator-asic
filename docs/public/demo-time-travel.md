# Demonstration: time travel

The chip reported a parity error on a bus that carried none. This page walks back from the flagged word, cycle
by cycle, to the cause inside the chip, using only the tape the chip recorded.

## The recording

A UART device sends 18 frames (9 data bits, odd parity, 2 stop bits, 3 Mbaud) to the chip's receive firmware;
the clock period is 25 ns. The run is an RTL simulation in which the test bench delays input edges by one extra
cycle at random, as a synchronizer does when it resolves late. Words 14 and 15 arrived as 0555 and 0401: bit 0,
the parity-error flag, is set, though every frame on the wire was valid.

The chip's recorder, Ditto, taped the run: the synchronized inputs at every change, every host operation, and
periodic checkpoints. This tape, **TA**, has 359 words for 34259 cycles. **T0** is the same test without the
extra delays; its two words are 0554 and 0400.

## Run it

In the HDL image ([how to build and start](demo-run.md)), from the repository root:

```
bash docs/plans/w11/ditto/d1/run-d1.sh
```

It builds the tools in a scratch copy, replays both tapes on the chip's Hardcaml source and prints everything
quoted below, ending with `D1 SUMMARY ... verdict=PASS` (184 seconds in the recorded run, build included). The
recorded run is `d1-j4`, its output `out/d1/d1-fresh.txt`; both are kept in the development repository.

## Walking back

A query replays the whole tape, compares every checkpoint (all 9 match) and reads any named register, wire or
memory word in any cycle.

1. **Which word, when?** The firmware pushes 0555 to the host FIFO in cycle 13513.
2. **Why bit 0?** The program counter, mapped through the assembler listing, shows `INBC !CRCOK` in cycle 13503:
   the flag is the inverse of `crc_ok`, the bit engine's parity verdict.
3. **Why that verdict?** The engine sampled the input `rx` at its tick in cycle 13496 and read 0.
4. **What did the firmware read?** Its own sample, `INB` in cycle 13498, read 1: `rx` rose in cycle 13497.

```
cycle | rx tick rxbit crc_ok | pc firmware (TA)      |  isr | T0: rx rxbit crc_ok  isr |
13496 |  0    1     0      0 | 07 WAIT TICK          | 00AA |      1     0      0 00AA | engine tick: it samples rx for the parity verdict
13497 |  1    0     0      0 | 07 WAIT TICK          | 00AA |      1     1      1 00AA | TA: rx rises here (T0: one cycle earlier)
13498 |  1    0     0      0 | 08 INB vp1            | 00AA |      1     1      1 00AA | the firmware samples the parity bit itself
13503 |  1    0     0      0 | 0D INBC !CRCOK        | 02AA |      1     1      1 02AA | flag = not crc_ok, into bit 0 of isr
13513 |  1    0     1      1 | 10 PUSH ISR           | 0555 |      1     1      0 0554 | word 0555 is pushed to the host FIFO
```

In T0 the edge is recorded in cycle 13496 and both samples read 1. The tapes hold the same 122 input values (the
starting value and 121 input records) and 68 host operations; 48 values come one cycle later in TA, and
only words 14 and 15 differ. Waveform (`ext[3]` is `rx`):

```
cycle         13488 13490          13495          13500          13505          13510          13515
ext[3]        ___________________________/--------------------------------------------------------------
core0_tick    ________________________/--\______________________________________/--\____________________
core0_rxbit   _____________________________________________________________________/--------------------
core0_crc_ok  _____________________________________________________________________/--------------------
core0_pc      |07                           |08|09|0A|0B|0C|0D|0E                     |0F|10|01
core0_isr     |00AA                            |02AA          |0555                         |0000
```

The firmware takes a frame's bits from its own samples, two cycles after each tick, but the parity verdict from
the engine's sample at the tick. An edge that resolves one cycle late lands between them: the frame is read
correctly, yet flagged. Word 15 repeats this from cycle 13673 to 13690.

## Testing the cause

The script moves that one input record from cycle 13497 to 13496 and replays: word 14 becomes 0554, the other
17 words stay as recorded. Moving the record of cycle 13674 clears word 15; moving an
unrelated one (cycle 13483) changes nothing. The remedy, a sample point with margin, is tested the same way in
[record once, decode many](demo-decode-many.md), row P2.

Last, `freeze-test` turns TA into a regression test: a dune expect test that holds the 359 tape words, replays
them and expects `all 9 checkpoints match`. It refuses a tape whose replay mismatches.

The expected values were written down from the Verilog simulation's probe log and host read-back before the
query tool existed (by commit times in the development repository; nothing was published in between); the script
compares 882 of them with the replay. It ends RED, as required, with
`--plant expect` (one expected value changed), `--plant cause` (another record moved) and `--plant tape` (one
checkpoint bit inverted).

## Limits

- The late edge is simulated: the bench adds the cycle whatever the edge's phase. On silicon only an edge inside
  the synchronizer's aperture can resolve late.
- Replay equals the chip only as far as checked: every recorded RTL and gate-level test replays with zero
  mismatches, and proofs show that only the recorded inputs influence the chip
  ([Ditto](ditto.md), [verification](verification.md)).
- Checkpoints cover pads and program counters, not the data path: the edited tapes still pass all 9.
- Only STREAM tapes without overflow are replayed; BOOT tapes are not.
- Everything is simulation; the chip has not been fabricated.

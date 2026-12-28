# Demonstration: record once, decode many

A logic analyzer records pins. Ditto records what the chip's own synchronizers made of the pins in every clock
cycle, and every host operation: the only two inputs of the chip's logic. So one recording can be decoded again
offline, on the chip's Hardcaml source, with another setting or other firmware, and the answer is what the chip
would have delivered. Each answer below is compared with a run of the chip.

## The recording

A UART device sends 18 frames (9 data bits, odd parity, 2 stop bits, 3 Mbaud) to the chip, which runs the receive
firmware at 40 MHz, in an RTL simulation of the frozen design. The bench delays each input edge by one extra clock
cycle at random, as a synchronizer that resolves late does (on silicon only an edge inside its aperture can; the
bench delays edges whatever their phase).

The chip delivered 18 words and set the parity-error flag on words 14 and 15, although every frame was valid: a
sample-point setting with too little margin ([verification](verification.md)). Its tape, **TA**, has 359 words for
34,259 clock cycles: 121 input records, 68 host operations, 9 checkpoints. **TB** is the session recorded again with
the corrected setting: the same 121 input records; one data word of one host operation differs.

## What the offline replay gives

| | Decoder, on TA's inputs | Words equal to the chip's | Parity-error flag | Predicted tape | Horizon |
|---|---|---|---|---|---|
| P1 | as recorded | 18 of 18 (TA) | words 14, 15 | equals TA: 359 of 359 words, SHA-256 equal | none |
| P2 | sample point 0x0404: 1 of 68 host operations changed | 18 of 18 (TB) | none | equals TB: 359 of 359 words, SHA-256 equal | none |
| P1f | as recorded, pops by a fast host | 18 of 18 (TA) | words 14, 15 | not predicted | none |
| A | host operations of a transmit recording | – | – | – | cycle 13076, `uo_out[4]` |

- **P2**: one host operation is changed (the sample point) and TA's inputs are replayed. TB is not an input; the
  tool predicts its words and its tape file.
- **A** borrows a transmitter's host operations; it drives a pad, so a peer could have reacted. The tool reports
  the *divergence horizon*, the first cycle in which driven pads differ, and claims nothing after it.

## Predicted first, then run on the chip

Three more decoders were predicted from TA alone and committed (`920e38837`, 15:52:44 UTC) before their chip runs
(RTL simulation, started 17:01:45 UTC):

| | Changed against TA | Predicted tape against the chip's | Host words as predicted |
|---|---|---|---|
| N1 | LISTEN high | equal, 360 of 360 words | 18 of 18 |
| N4 | LISTEN high; one wrong instruction | equal, 360 of 360 words | 18 of 18 |
| N3 | LISTEN high; pulse-capture firmware | equal, 288 of 288 words | 28 of 28 |

- LISTEN high: provably no `uio` pin drives. The tape has as many records but one word more.
- **N4**: the parity test inverted: every word arrives with the flag inverted, in the predicted cycle.
- **N3**: other firmware, timing each level of the same line. Its 8-word FIFO overruns on TA's host schedule, as
  predicted.
- The frozen bench replays TA's logged pin waveform, random delays included; unchanged, that reproduces TA byte
  for byte.

## Run it

In the HDL image, [built](demo-run.md) (once, about 20 minutes), from the repository root:

```
bash docs/plans/w11/ditto/d3/run-d3.sh
```

It builds the tool, runs it seven times and prints the first table, R1 to R3 and a line per claim, ending with
`D3 SUMMARY claims=32 ok=32 wrong=0 verdict=PASS`. The recorded run `w11d3-g1-20261222130002` took 116 seconds. The
N rows and R4 to R6 come from the job `w11b4-r1-20261222155255`. This command repeats neither.

## Why it is exact, and where that stops

- The chip's next state depends only on its state, the synchronized inputs and the host operations: checked on
  the netlist and proven by model checking, without a depth bound ([Ditto](ditto.md)).
- Replay on the Hardcaml source matched the chip cycle for cycle in 372 RTL and 311 gate-level runs
  ([verification](verification.md)).
- The inputs must not depend on the decoder: observed, not proven, for TA and TB (LISTEN off; every core output
  stayed 0, no pad enabled, identical input records); proven for N1, N4 and N3.
- Exact for a given host schedule: the recorded one (P2), one fixed before both runs (N1, N4 and N3), or the fast-host
  model (P1f).
- Checkpoints cover the driven pads and the program counters, not the data path (R1).
- All of this is RTL simulation; the chip is not fabricated.
- The order: by commit times in the development repository; nothing was published in between.

## Checks that must fail

| | Red check | Result | |
|---|---|---|---|
| R1 | TA with one input edge moved from cycle 13497 to 13496 | checkpoints 9/9 match; words equal to the chip's: 17 of 18 (word 14: 0x0554 offline, 0x0555 chip) | red, as required |
| R2 | the same tape, with P2's change | predicted tape against TB: differs, first at word 298 (the input record of cycle 13497) | red, as required |
| R3 | TA with one bit of the checkpoint of cycle 4096 flipped | that checkpoint does not match; nothing is predicted | refused, as required |
| R4 | N1's run against TA itself as prediction | tape differs at word 5 | red, as required |
| R5 | N4's run against N1's prediction | tape differs at word 53; 0 of 18 host words equal | red, as required |
| R6 | N3's run against fast-host words | 28 words read, 119 predicted | red, as required |

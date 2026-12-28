# Demonstration: someone else's defect, predicted before the run

In shadow mode a core runs its firmware beside a live bus and drives nothing: it compares each edge it would have
driven with the wire and latches the first divergence. Here the chip's I2C
master firmware shadows a master that is not ours; its report was written first.

## The defect

cocotbext-i2c is an open-source I2C test-bench library, used unchanged at a pinned commit. Its master
spends two bit times on every bit: asked for 400 kHz, it clocks SCL at 200 kHz. That is legal I2C; the defect is
against the library's own speed setting. The session: this master writes one byte to a memory. The control: the
same transfer with our firmware's timing.

## What was predicted, and when

Both sessions were recorded with the chip passive (`c35bc901a`, 2026-12-22 15:10:26 UTC). From those tapes, the
firmware and the specification, someone who had seen neither the replay tool, the chip's source nor a shadow run of
these sessions wrote down 27 fields (`8b12a7be3`, 15:38:11 UTC): 38 cycles after SCL first rises the shadow would pull it low, the wire
stays high, so the latch must say LATE on SCL in cycle 21383 at PC 0x14, in the first bit of the transfer;
for the control, nothing.

The writer had read the report of 2026-11-15: the reference model alone, shadowing the same master, with the same latch
except for the cycle. New here: the cycle, the offline replay and the chip.

The first shadow runs began at 17:06:15 UTC (`w11b7s2-a1-20261222170351`, `ec9546287`). That job compared four of
the six runs, all as predicted; a script error left the model's two unmade. The table is from repeat
`w11b7s2-a3-20261222172435` (`61672763e`) with the script corrected.

## Three ways of running it

- **Offline replay**: the passive tapes on the chip's Hardcaml source, with added host operations that load and
  start the firmware in shadow.
- **Reference model**: the model written from the specification, same tapes and operations.
- **On chip**: the sessions run again in RTL simulation, core 0 in shadow on the live bus; the host reads the
  latch afterwards. Their tapes equal the offline prediction byte for byte.

The firmware is the chip's I2C master plus one line (`INIT`: wait for the peer's START).

## Expected against observed

| Session: field | Expected | Offline replay | Reference model | On chip |
|---|---|---|---|---|
| defect: latch | LATE | LATE | LATE | LATE |
| defect: core | 0 | 0 | 0 | 0 |
| defect: vpin | 0 | 0 | 0 | 0 |
| defect: expected | 0 | 0 | 0 | 0 |
| defect: observed | 1 | 1 | 1 | 1 |
| defect: err | +2 | 2 | 2 | 2 |
| defect: code | 0x00 | 0x00 | 0x00 | 0x00 |
| defect: pc | 0x14 | 0x14 | 0x14 | 0x14 |
| defect: cycle | 21383 | 21383 | 21383 | 21383 |
| defect: latch_written_at_edge | 21384 | 21384 | 21384 | – |
| defect: predicting_pc in reference_cycle | 0x1C in 21379 | 0x1C in 21379 | 0x1C in 21379 | 0x1C in 21379 |
| control: latch | none | none | none | none |
| control: latch_fields | all 0 (kind 00 = empty) | all 0 | all 0 | all 0 |
| control: divergence_count | 0 | 0 | 0 | 0 |

Read from the shadow's own report or from the core's state (the rows above; the predicting PC and its cycle are
one observation): 15 of the 27 fields; 44 comparisons in the six runs, 44 equal, 0 different.

Restated from the passive tape or the program listing, which the writer of the expectation also had: 7 fields; 21
comparisons, 21 equal, 0 different. They show that both sides read the tape and the program alike; they are not
observations of the shadow.

Not observable: 5 fields in no way of running, and 1 comparison more in one way of running (a dash above).

## The control, and what "located" means

With our firmware's timing the shadow is silent in all three: the report comes from the peer's timing.
(The defect session's counter reached 16 in all three; only the first divergence is latched.)

The latch gives pin, levels, cycle and PC of the detection. The failed prediction (`predicting_pc in
reference_cycle`) lies 4 cycles earlier: `INB vp1, ss vp0.OUT=0` at 0x1C, the firmware's SCL pull-low. "Located"
means wire and cycle of the first detected departure from what this firmware would have driven, not which side is
wrong.

## Run it

In the HDL image ([how](demo-run.md)), from the repository root:

```
bash docs/plans/w11/ditto/b7/run-b7.sh
```

It makes six runs and compares each with the committed expectation; the recorded run ended
with `B7 SUMMARY runs=6 pass=6 fail=0 checks_ok=51 checks_wrong=0 seconds=135 verdict=PASS`. It also
checks that one changed expected field, or the control given as the defect, fails.

## Limits

- One transfer at 40 MHz, early window 20 cycles, late window 1.
- RTL simulation only: no gate-level netlist, no silicon, no bus noise.
- On chip the PC per cycle comes from a simulation probe, not from a pin.
- The order: by commit times in the development repository; nothing was published in between.

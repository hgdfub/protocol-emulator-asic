

W11-DITTO B4: the predictions of the new RTL runs, committed before those runs (2026-12-22).

Made by the build-machine job w11b4-p1-20261222153622 at commit d026be000 (raw/w11b4-p1-20261222153622/console.txt),
from the archival recording TA (docs/plans/w7-a5/r3/set/W-04.r19.9O2.3M.p25) alone: no RTL run of n1, n4 or n3
existed when these files were written. The same job made the calibration run n0 (TA's own port waveform on the
frozen bench through the table player): its tape is TA's byte for byte and every chip pin equals TA's.

Per variant V (n0 = TA unchanged; n1 = LISTEN pin high; n4 = LISTEN high and program word 0x0D planted wrong;
n3 = LISTEN high, fw/pulse_capture/pulse_capture.s and its configuration in place of the UART receiver):
  V.plan.json    the input table's description (sha256 of the table the RTL run must be driven with) and its frames
  V.ops          the operations script given to the offline replay (tools/ditto/dx whatif --ops-script)
  V.whatif.txt   the replay's report
  V.tape.words   THE PREDICTION: the tape the chip will write in the RTL run
  V.pops         THE PREDICTION: the words the host will read, with the cycles of the pops
  V.predict.txt  the predictor's line (words, sha256)
n3-fast.*        information only: the same variant with a host that pops whenever a word is there (not run on RTL)

The RTL runs are made by a later job at the commit that holds these files; b4-incont.sh step rtl refuses a run
whose input table or operations script is not the one named here, and compares tape, pins and words with these
files. A prediction is not changed after its run.

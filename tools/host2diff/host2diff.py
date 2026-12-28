#!/usr/bin/env python3
"""W7-D part 1 (role 乙), extended in W7-D part 5 (docs/plans/w7-d/DISPATCH-5.md, rulings W7-204, W7-205, W7-208,
W7-209) and tightened in W7-D part 11 (docs/plans/w7-d/DISPATCH-11.md, rulings W7-219, W7-220, W7-229; after the
blind round docs/plans/w7-d/e2/), in W7-D part 13 (docs/plans/w7-d/DISPATCH-13.md, ruling W7-239; after the blind
round docs/plans/w7-d/e3/) and in W7-D part 15 (docs/plans/w7-d/DISPATCH-15.md, ruling W7-282; after the final blind
round docs/plans/w7-d/e4/, finding F1): comparator of the two-host differential test (isa.md A.13.3; design v1 §13 S61).

    host2diff.py --scenarios SCENARIOS.md RUN_A RUN_B [--mode exact|frame] [--scenarios-min SCENARIOS-min.md]
                 [--identity HOST.py] [--two-chips] [--only ID,...] [--json OUT.json]

RUN_A and RUN_B are run directories of the bench (tools/host2diff/diff_tests.py): run.json and probe.txt, one host
each over a scenario list (host 1 = the cocotb host, host 2 = tools/host2/host2.py, host 3 = a host written from
Appendix A and docs/plans/w7-d/min/ only; for calibration also copies and planted copies). The comparison is per
scenario. A run was given either SCENARIOS.md (meta.scenario_list "full", report form of HOST-API.md section 5) or
SCENARIOS-min.md (meta.scenario_list "min", report form of HOST-API-min.md section 5); the two lists have the same
ids, order and step counts for the scenarios they share, so steps are matched by (id, index).

CONTRACT
Exit status: 0 = GREEN, 1 = RED (at least one red item, or a run that is missing, incomplete, shorter or empty),
2 = usage error (command line, or a scenario list unreadable / not valid), 3 = LISTED (frame mode only: no red item,
but at least one finding for the adjudicator). Output lines (stdout):
  H2DIFF-ITEM scenario=<id> check=<check> <detail>         a red item (the first item of each check)
  H2DIFF-LIST scenario=<id> check=<check> <detail>         frame mode: a finding (every one, not only the first;
                                                           nothing is normalized)
  H2DIFF-TIMING scenario=<id> rule=<E#> check=<check> <detail>   frame mode: a finding in a timing-dependent value
                                                           (exemption list below)
  H2DIFF-BYTES scenario=<id> step=<i> [rule=<E#>] <detail> frame mode: a byte-level difference of a step's command
                                                           frames (not a failure on its own)
  H2DIFF-SKIP scenario=<id> ...                            frame mode: a scenario that SCENARIOS-min does not hold
  H2DIFF scenario=<id> verdict=green|red|listed [first=<check>] [diff=<n>] [oracle=<n>] [listed=<n>] [timing=<n>]
                 [bytes=<n>]
  H2DIFF SUMMARY scenarios=<n> green=<g> red=<r> diff_red=<d> oracle_red=<o> listed=<l> timing=<t> bytes=<b>
                 verdict=GREEN|RED|LISTED [first=<id>/<check>]
Checks, in order (`run` names A or B):

 completeness (a run that is shorter, empty or did not start is red; "two runs equal" is not enough):
  run        run.json missing or unparseable (duplicate JSON keys count), complete != true, probe.txt missing or
             with a malformed line; the run does not hold the scenario; the scenario's sha differs from the sha of
             the list the run was given (SCENARIOS.md, or with --scenarios-min SCENARIOS-min.md), or the run's list
             file is another one; bench meta (seed, host step phase and delays, clock, dump) differs between A and B;
             exact mode: a run that was given the min list. With --identity HOST.py (the host2 mode, review F1):
             meta.chip_sha256 empty or not equal in A and B; meta.host_files equal in A and B (a copy is not a
             second host); not exactly one run whose meta.host is a file named like HOST.py with
             meta.host_files[name] = sha256 of HOST.py (the committed file the job staged). Frame mode without
             --identity (2026-12-15, W7-D part 13 item 7, blind ambiguity C7, reading a): meta.chip_sha256 empty or
             not equal in A and B is red, since A.13.3 runs two hosts on the same chip and a second chip would make
             every chip difference a host difference; --two-chips allows it, for a job that compares one host on two
             chips on purpose (the blind plant cases rtl-corestat-3, rtl-pidreg1 of docs/plans/w7-d/e3/ need it).
             Exact mode is not affected (its calibration compares host 1 on the pin chip with host 1 on a mutant)
  status     the bench status is not "done" (abort, host-error, no-host, bad-report). The bench records "abort"
             whenever the scenario's cycle budget passed, also if the host caught link.Abort and returned
  report     full form: not {"frames": [...], "steps": [...]} with one step entry per scenario step, in order, each
             {"step", "do", "class", "pos", "s", "data"} with a known class; `step` an int; `s` an int 0-255 or null;
             `pos` an int or null; `data` holding no float and no boolean at any depth; a frame entry malformed; a
             frame attributed to no step or out of order; a step that must clock a frame clocked none (every step
             except reset and idle, and except class "local"); no frame at all.
             min form: the same with {"step", "do", "result", "pos", "data"}, a result of HOST-API-min section 5,
             frames {"step", "mosi", "mosi_tail", "miso", "miso_tail"} with 8·len(mosi) + len(mosi_tail) =
             8·len(miso) + len(miso_tail) > 0; no frame at all. (A min step may clock no frame: HOST-API-min 4.)
             A tail of 8 or more bits is red (2026-12-15, W7-D part 11 item 8, blind ambiguity A9, reading b):
             HOST-API-min 5 defines the tail as "the bits of a partial last byte", and a byte of 8 bits is whole, so
             it belongs in the hex string; one spelling per frame keeps the report a record of the pads, not a choice
             of the host. The equation alone (reading a) would accept the same bits in many layouts.
  dump       the bench's final READ is missing or did not decode; dump.mosi is not the READ of RA 0x00, 0x46 words;
             dump.miso does not decode to dump.regs; the pad frame of the final READ (the first pad frame after the
             host's end) does not carry dump.mosi / dump.miso (blind case tp-dump)
 differences between A and B (pad = the chip's pins after the delay layer, from the probe):
  pad        exact: pad frames of the scenario (host frames and the bench's final READ): count, then per frame the
             CS_n fall and rise cycles relative to the reset release, the MOSI bits and the MISO bits; the rst_n
             events (cycles and levels). (frame mode: see FRAME MODE)
  host-pad   per run: the host's reported frames against the pad frames of the same run (count; per frame the MOSI
             bits clocked and the MISO bits the host says it sampled)
  frames     exact: host-reported frames A vs B (step, mosi, nbits, miso, miso_tail)
  steps      exact: step results A vs B (class, pos, s, data). (frame mode: see FRAME MODE)
  ops        exact: OP trace (probe of the RTL's OP bus): count, then per OP the cycle relative to the reset release,
             type, addr, data. (frame mode: see FRAME MODE)
  regs       exact: final register values (RA 0x00-0x45, the bench's READ after the host) A vs B
 per-run checks of the host (W7-D part 11, 2026-12-15; both modes; each run alone, from its own pads and report;
 they judge the host, not the chip, and count as differences in the summary, not as oracle items):
  pins       (item 5) A.2.2 at the chip's pins (isa:10067-10077), every host frame of the scenario (before the
             host's end): SCK period (rising edge to rising edge) >= 8 T, t_CSS (CS_n fall to the first rising SCK
             edge) >= 8 T, t_CSH (last rising SCK edge to the CS_n rise) >= 4 T, t_CSW (CS_n rise to the next host
             CS_n fall, when no rst_n event lies between them) >= 8 T. In exact mode equality with host 1's schedule
             held these; frame mode compares no cycle (blind cases hb3-fast-sck, hb3-short-csw). Not seen: the SCK
             high and low times and the MOSI setup and hold (the probe records rising SCK edges only)
  host-data  (item 2) a step's reported data against the words the MISO bytes of its own pad frames of that step
             carried, at the address the scenario names: read (min {"words"}, full list): word k = a word the
             step's READ frames carried at RA (ra + k) mod 256 (A.6.2), and n words; rdboot: at SRAM address a + k
             (A.6.14), n words; read_param / param: the word at RA 0x3A; read_boot_tape / rdboot_tape: rec_wcnt (full
             wcnt) = the word at RA 0x43 and words[k] = the word at SRAM address k, len(words) = rec_wcnt. A READ
             frame's words are bytes 3 on, an RDBOOT frame's bytes 4 on, whatever the response (a refused RDBOOT
             carries 0000: HOST-API-min 5 "the values the host read, as it read them"). Null data is not checked.
             Blind cases hb3-tape-lie-word, hb3-tape-lie-wcnt, hb3-e5-misread (a READ of another RA).
             xfer (2026-12-15, W7-D part 13 item 2, blind case hb3-xfer-rx-lie-s12): the step's XFER frame (command
             byte the step's): rx[j] = its MISO word j (bytes 2 + 2j, 3 + 2j); when its S and CNT are a valid answer
             (S bit 7 = 1, S and CNT not FF; otherwise `response` is red), eff_rx = min(n_rx, CNT[7:4]), eff_tx =
             min(n_tx, CNT[3:0]) with N = its MOSI byte 1, len(rx) = eff_rx, and a full-form cnt = CNT (A.6.8,
             isa:10391-10407); xfer data without such a frame is red
  step-frames (items 4, 6) the frames a step clocks against what its scenario step (the run's own list) names:
             a `frame` step clocks exactly one frame whose MOSI bits are the scenario's mosi (its first `cut` bits)
             (blind case hb3-frame-bytes); a step that names one command (not reset, wait/idle, the poll and goal
             steps, load) and reports a result that needs the chip's answer (min accepted, refused, rejected, stuck,
             partial; full accepted, refused, cut) clocks at least one frame with that command byte (blind case
             hb3-skip-nop-phantom); a step whose command is not a pure read (every command but NOP, READ, RDBOOT)
             clocks it at most once (blind case hb3-mark-twice). Other frames in a step stay the host's choice
             (SCENARIOS-min 1, CHANGES C3), and a pure read may be repeated (blind case hb3-nop-twice).
             (2026-12-15, W7-D part 13 item 5, blind case hb3-mark-tag-stream) every command frame of a step that is
             not a pure read carries the bytes its scenario step fixes (fixed_bytes: HIFCLR M; RECCFG R0 R1; MARK
             tag; WPROG core, PC and words; WCFG unit, a and words; CTRL unit, SUB; WEVT SET CLR; WREG unit, IDX,
             value; XFER tt, rr, N and the TX words), among the bytes it clocked that the chip consumes: the header
             always, the WPROG/WCFG words when the header was accepted (ACK = NOT C), the XFER TX words up to
             eff_tx = min(n_tx, CNT[3:0]); trailing optional bytes, words past the effective counts and the words of
             a refused frame stay the host's (CHANGES C2). An `illegal` result of such a step without a frame with its
             command byte (ambiguity C4, reading a kept: HOST-API-min 4 lets a host refuse to send an argument
             Appendix A calls illegal) is red unless the scenario's bytes are illegal at that pos (illegal_pos, A.3.2;
             blind case hb3-illegal-claim). Readings written down 2026-12-15 (W7-D part 13 item 8): B1 `load` is not
             under the at-most-once rule (reading a: it names no single command; A.13.1 lets the host poll and retry,
             and its OPs are compared in order, check ops); C3 a `frame` step needs exactly one frame carrying the
             scenario's bits, other frames of the step are the host's (reading b: SCENARIOS-min 1 "any other frame
             the host clocks during a step is its own choice"); C6 a frame cut after its command byte clocks that
             command (reading a, the stricter one: A.3.3 evaluates refusals when byte 0 completes, so the chip has
             taken the command; blind case hb3-wreg-retry is red). (2026-12-16, W7-D part 15 item 1, ambiguity D2
             reading a, blind cases hb4-cut-retry-s12, -s13 of docs/plans/w7-d/e4/) the at-most-once rule holds for a
             `frame` step too: a `frame` step whose command byte (the first byte of the scenario's mosi) is not a pure
             read clocks that byte in at most one frame, counting every frame of the step whose byte 0 is complete
             and equal to it, a cut frame included (C6 reading a). Reason: C3 makes the step's other frames the
             host's, but a second frame carrying the step's own command byte is not "another frame" of the host's
             choice: it is the step's command clocked again (a cut WPROG, WREG, CTRL, ... retried in full acts a
             second time; a retried cut XFER pops again). So C3 (reading b) covers only frames with another command
             byte; a pure read (NOP, READ, RDBOOT) may still be repeated (C3, hb3-nop-twice). A frame cut inside byte
             0 clocks no command and is not counted
 oracle checks of each run alone (A.13.3 "a bad RTL must go red" also when both hosts agree):
  expect     a step result against the scenario's expect / expect_pos / expect_s / expect_data: runs in the full
             form only (both modes); never for a min-form run (ruling W7-209 C5: those values encode host 1's
             readings, for example the BUSY XFER of s04, where Appendix A leaves room)
  op-image   the OPs of each frame against the A.6/A.8 images computed from that frame's pad bytes: the OP-issuing
             commands (WPROG, WCFG, CTRL, WEVT, WREG, XFER) with a legal header and ACK = NOT C (XFER: the CNT
             snapshot) give one OP per complete word / per header, XFER gives min(n_rx, rx_avail) pops of launched
             words and min(n_tx, tx_free) pushes of complete words, in the order pop 0, push 0, pop 1, push 1, ...;
             every other frame (read and host_if-local commands, illegal or refused frames) gives none; an OP before
             the first frame of the scenario is red
  response   per frame from the pad bytes: S has bit 7 = 1 and is not 0xFF (A.4); an illegal byte at position k
             gives 0xFF in every clocked MISO byte from k+1 (RECCFG: the illegal value is detected by byte 4, so its
             bytes 2-4 may be 5A or FF and byte 5 on must be FF); a legal header has no 0xFF in its response bytes;
             a refused header (byte 1 = 00) is followed by 00 until an illegal byte; XFER: CNT nibbles <= 8,
             rx_avail = 0 when rr = 3 and tx_free = 0 when tt = 3, MISO words from eff_rx on are 0000; an XFER whose
             S has BUSY = 1 has CNT = 00 (isa:10398)
  order      A.6.8 ordering: a pop that follows a push in one XFER frame comes exactly 4 cycles after it; OP cycles
             strictly increase (at most one host action per cycle, A.3.3)
  issue      (review F2) every OP whose frame matches its op-image: OP cycle - cycle of the pad SCK rising edge of
             its action bit = L = 2, a pop = L + 4 = 6 after the edge that launches its word. Action bits (A.8 "Issue
             cycles", isa:10647-10649; A.3.2 dependency rule isa:10189-10191): WPROG, WCFG word j and push j: bit
             31 + 16j; CTRL bit 15, WEVT bit 23, WREG bit 31 (the header's last bit); pop j: launched at bit 15 + 16j.
             L = 2 is isa 10.8.1 (a pad edge in cycle c is captured at the clock edge ending c and is detected in the
             next cycle but one) in the probe's numbering; it is the same for every host, since it is the chip's
  idle       (review F4, blind case rtl-miso-idle-1) pins outside frames: MISO at the chip's pin is 0 while CS_n is
             high, from 3 cycles after the CS_n rise (detection 2 cycles after the pad edge, H1 isa:10146, A.2.1
             isa:10056) to the next CS_n fall, and from the reset release to the first frame; every CS_n rise has a
             MISO record (the bench logs M lines); no rising SCK edge while CS_n is high (A.2.1 isa:10061: the O7
             entry); no CS_n fall or SCK edge while rst_n is low; the scenario's reset release (rst_n 0 -> 1 at
             release_cyc) is in the probe
  tape       (review F3) every BOOT tape the run reads back: an accepted ARM (06, ACK F9) opens it at b = detection
             of the ARM's bit 7; accepted MARKs (07, F8) and every OP from b until the accepted RECCLOSE (08, F7)
             are the probe's host records; accepted RDBOOT frames (03, FC 5A 5A) after the RECCLOSE give the tape's
             words (repeated reads of an address must agree, H3); decoded from address 0 (tape.md 5.3-5.9: ARM,
             LONG_PIN, SHORT_PIN, HOST_OP, CHECKPOINT with its scheduled cycle, MARK, PAIR, OVERFLOW, TAPE_END), the
             tape's HOST_OP (type, addr, data, cycle - b) and MARK (tag, cycle - b) records equal the probe's, and
             TAPE_END is at the RECCLOSE's action cycle; a tape not read back to its TAPE_END is red
--only limits the scenarios compared (each must exist in SCENARIOS.md). --json writes every item as JSON.

FRAME MODE (--mode frame; owner ruling Q29 (a), W7-205; rulings W7-209, W7-210). No cycle alignment between A and
B: a host that follows HOST-API-min chooses its own schedule, optional bytes, polls and frame split (CHANGES.md
C2-C4). The two runs are aligned by scenario step (id, index), never by frame index; the frames of a step are the
host-reported frames with that step index, matched to the pad frames of the same run (check host-pad). Three kinds
of output:
  - red (H2DIFF-ITEM, exit 1): the checks of each run alone: run, status, report, dump, host-pad, the per-run host
    checks (pins, host-data, step-frames; W7-D part 11) and every oracle check (op-image, response, order, issue,
    idle, tape; expect only for a full-form run, ruling W7-209 C5). These do not depend on the other host's timing:
    they are computed from each run's own pad bytes, edges and report.
  - findings (H2DIFF-LIST, exit 3 when there is no red item; every difference, none normalized, the verdict is the
    adjudicator's, ruling W7-210 (4)): per step, a different result, pos or data (check steps); per step, a different
    OP sequence (type, addr, data, in order; no cycles) (check ops; inside a `load` step the line says when the same
    OPs come in another order, A.13.1 does not place the WREGs of an image, C3); a different final register value
    (check regs); a different number of rst_n low pulses before the host's end, or one placed at another step (the
    step of the next host frame; fixed after the first host-3 run, which counted frames) (check pad); a min run's
    read_param fifo_depth/pcw that are not PARAM[3:0]/[7:4] of its own param word (check steps).
  - byte-level differences (H2DIFF-BYTES, attributed to a step; not a failure on their own, not counted in the
    verdict): per step that names one command (every kind except reset, idle/wait, poll_busy/wait_not_busy,
    poll_chain/wait_chain_empty, rdboot_tape/read_boot_tape, load), the command frames (the frames of the step whose
    command byte is the step's): a different number of them, or different bytes among: the MOSI header bytes, the
    MOSI words the chip consumes (WPROG/WCFG words; XFER TX words up to eff_tx), MISO byte 0 (S), byte 1 and the
    other header response bytes, the data words returned (READ/RDBOOT words; XFER RX words up to eff_rx). Bytes a
    host chooses (optional trailing bytes, turnaround and don't-care values, XFER words past the effective counts)
    are not compared (CHANGES.md C2).
  The step results of the two forms are compared after renaming only: full `class` accepted, refused, illegal, done
  are the min `result` of the same name; `cut` is `partial`; `error`, `short` and `local` have no min counterpart and
  stay as they are (so they show as a difference). Full data are rewritten to the min keys: read/rdboot words ->
  {"words"}; param -> {"param"} (the min run's fifo_depth/pcw are checked against its own param word, above); xfer
  -> {"eff_rx", "eff_tx", "rx"} (cnt dropped: the min form has none); rdboot_tape {wcnt, words} -> {"rec_wcnt",
  "words"}; load {crc, design_id, fifo_depth, pcw} -> {"hif_crc", "design_id", "fifo_depth", "pcw", "crc_log"} with
  crc_log = crc (host 1 ends a load `error` unless HIF_CRC equals its log CRC); poll steps -> null.
  Not compared at all in this mode: every cycle (CS_n, SCK, OP cycles: the per-run issue, order and pins checks
  stand for them), the number and kind of frames a multi-frame step clocks (step-frames judges each run's command
  frames against its step), the status byte field `s` (the min form has none), the bytes a host chooses (above).
  EXEMPTION LIST (timing-dependent values, CHANGES.md D.3, ruling W7-209: a finding in an exempt value is reported
  as H2DIFF-TIMING with its rule, still shown to the adjudicator, but not counted as a difference; a byte-level
  difference inside an E1 or E2 step carries the rule in its H2DIFF-BYTES line; every other difference is a finding.
  Narrowed 2026-12-15 by W7-D part 11 (DISPATCH-11 items 1, 2, 3, 7) after blind round E2: an exemption now covers
  only the value Appendix A makes timing-dependent; a LIST line of an exempt step says which part the rule does not
  cover; the OP sequence of a step is never exempt except the refusals of E1 and the pop count of E2). Narrowed
  again 2026-12-15 by W7-D part 13 (DISPATCH-13 items 1-4, 6) after blind round E3 (docs/plans/w7-d/e3/README.md):
  E1 a step with a `when` condition (SCENARIOS-min.md section 4: s01 steps 0-2, s04, s05 steps 0, 2, 6, 10, 13, 19,
     s09 step 0) in a run whose pad trace shows the condition not met. What E1 covers depends on the step's command
     (2026-12-15, W7-D part 13 item 4; e1_kind), since BUSY changes only these values (A.4, A.3.3):
     - OP-issuing commands (WPROG, WCFG, CTRL, WEVT, WREG, XFER, also as a `frame` step's command byte) and ARM:
       the refusal itself, i.e. the step's result, pos, data and OPs (BUSY refuses them for the whole frame);
     - READ: only CHIP_STAT[1] (BUSY) of word 0, when the step reads RA 0x31 (the word is copied when its first bit
       is launched, A.6.2 isa:10295-10297); its result (a READ is never refused, isa:10298), its other bits and
       words and its OPs (none) are compared;
     - NOP, MARK, RECCFG, HIFCLR: nothing (never refused: isa:10253, 10532, 10457, 10448; their only BUSY-dependent
       value is S.BUSY, which frame mode does not compare). (Before 2026-12-15 E1 exempted result, data and OPs of
       every `when` step.) Visibility only (2026-12-16, W7-D part 15 item 2, ambiguity D3, blind case hb4-late-s01):
       when such a step's condition is not met in a run, an H2DIFF-TIMING rule=E1 check=steps line names the miss
       (step, run, the sample point); it exempts nothing and changes no verdict (TIMING lines are not counted), so
       the adjudicator sees a host that did not clock the frame the step asks for.
     The condition: `busy` = the frame (the step's command frame, else its first frame) is in BUSY at its sample
     point: the CS_n fall (A.4: S is captured when host_if detects the CS_n fall; A.3.3: BUSY is sampled when CS_n
     falls), or for a READ the copy of its first data word, taken at the detection (+ 2) of the rising SCK edge of
     bit 23 counting the frame's rising edges from 0 (edges[23], the last bit of byte 2, the turnaround byte;
     ambiguity C5, reading a, test e1_read_boundary_bit23_from_0; item 7 of part 11, blind case hg3-slow-sck). In
     BUSY means (2026-12-15, W7-D part 13 item 6, ambiguity C8, blind case hg3-busy-out): that point is detected
     (+ 2) before release + 256 (SCRUB_CYCLES, isa:10240; release = the last rst_n rise at the pins before the
     frame), OR the chip's own sample in the pad bytes shows BUSY = 1 (chip_busy: the frame's S bit 6; for a READ of
     CHIP_STAT, bit 1 of word 0). Reason: A.4 counts BUSY "from the reset-release cycle", and the chip counts after
     its reset synchronizer (isa:10827, 2 cycles), so its BUSY may outlast the pin count; a frame the chip itself
     took in BUSY is the frame the step asks for, and comparing it can only list more. The fixed count stays as a
     floor, so a chip whose BUSY ends early or never shows is still compared (and listed). `busy_at_fall` = `busy`,
     and the detection of the frame's bit 7 (byte 0 complete) at or after release + 256. LIMIT: this second half
     stays on the fixed count, because the probe shows no chip sample at byte 0; a frame whose byte 0 completes
     while the chip is still BUSY then counts as met and is compared, which can only list more (both such frames
     are refused at the fall). When both runs meet the condition, the step is compared like any other.
  E2 s12 (SLOWPUSH: rx_avail and the words popped depend on when the frames fall): in steps 7-12 whose command is
     an XFER (the xfer steps 7, 8, 10, 12 and the cut XFER `frame` step 11; 2026-12-15, W7-D part 13 item 2: not the
     `wait` step 9) the RX count and words (data keys eff_rx and rx; every other key and the result are compared;
     each run's rx must be its own frame's MISO words, check host-data) and the number of pops of the one frame that
     carries the step's scenario bits (carrier: for the `frame` step 11 the first frame whose MOSI bits are the
     scenario's mosi cut at `cut`, else the first frame with the step's command byte): the OP sequences with those
     pops left out must be equal, so a pop of any other frame is compared (blind case hb3-e2-extra-pop: an extra
     XFER in the `wait` step 9; 2026-12-16, W7-D part 15 item 1, blind case hb4-cut-retry-s12: a second XFER frame
     of the same step, the retry of the cut frame of step 11, whose extra pops come from a second XFER command, not
     from when the frames fall; before, the pops of every frame with the step's command byte were left out);
     core 2's registers (RA 0x21-0x29 and CORE_STAT[1:0] of RA 0x20; its STOP of step 13 lands at a host-timed
     point) in the READ of step 14 and in the final registers; PIDREG, RA 0x2B-0x2F and CORE_STAT[4:2] are compared
     (as E6). (Before 2026-12-15 part 11: result, data and OPs of steps 7-14; blind case hb3-e2-sneak, an extra
     WREG in step 8, was hidden. Part 11: the pop count of any frame in steps 7-12.)
  E3 the BOOT tapes: s16 steps 20-23 and s17 steps 14, 16, 20 (the ARM record carries the cycle count,
     isa:10495-10496, and checkpoints follow it, isa:10497-10499): data, as follows (2026-12-15, item 2). A
     read_boot_tape step: exempt only when both runs' tape words decode (boot_fields, tape.md 5) to the same records
     once the cycle fields are left out (ARM words 1-2, every interval word, the SHORT_PIN word, the CHECKPOINT
     records); then also its rec_wcnt. An rdboot step: only words at SRAM addresses that hold a cycle field in
     either run's tape of the last read_boot_tape step. A read step (s17 step 16): only REC_WCNT (RA 0x43). The final
     REC_WCNT (RA 0x43) in s16 and s17. Each run's reported words and REC_WCNT must be the words of its own frames
     (check host-data) and each tape must match its own probe (check `tape`).
  E4 STREAM OVERFLOW (isa:10778-10780), when BOTH runs' final REC_STAT has OVF = 1 (bit 2): the result and pos of
     MARK, RECCLOSE, ARM and chain-poll steps; REC_STAT and REC_WCNT (RA 0x42, 0x43) and HIF_ERR's recorder bits
     2-4 (RA 0x40: ARM_REF, MARK_REF, BOOT_REF; A.10.1) in READ data and in the final registers. PROG_REF and
     BUSY_REF (bits 0-1) and the reserved bits are compared: no overflow sets them (2026-12-15, W7-D part 13 item 1,
     ambiguity C9, blind case hb3-ovf-progref; before, the whole HIF_ERR word). OVERFLOW changes only the recorder
     (A.1, A.8: no OP, no boundary register). An overflow of one run only is a finding (H2DIFF-LIST check regs)
     and exempts nothing: one run must not blind the comparison of a scenario (2026-12-15, item 1; blind case
     hb3-e4-flood, ambiguity A12). (Before: either run, every result, data and OP sequence of the scenario and
     RA 0x40-0x43.)
  E5 reads of a running core: s06 step 7 and s18 step 1 (READ RA 0x00, CORE_STAT): data only when the two words
     differ in bits [1:0] alone and both are 1 (FETCH) or 2 (RUN) (isa:10661); [3] RAN and [4] MODE do not change
     while the core runs. The read must be of RA 0x00 (check host-data; blind case hb3-e5-misread). (Before
     2026-12-15: the whole word.)
  E6 final registers of the blocks (RA 0x10·n to 0x10·n + 0x0F) of the cores that ran in the scenario (CTRL START,
     or `start` of a load): s06 core 0, s09 core 0, s11 core 1, s12 core 2, s16 core 0, s19 core 1, s20 cores 0-2
     (E6_BLOCKS; a test derives them from SCENARIOS-min). (Before 2026-12-15: RA 0x00-0x2F in all seven.)
     Only B+1..B+9 and CORE_STAT[1:0] (B+0): PIDREG (B+10), the reserved B+11..B+15 (A.9 "reserved (0)") and
     CORE_STAT[4:2] (STEP, RAN, MODE) of every core are compared, ran or not (2026-12-15, W7-D part 13 item 3, blind
     cases rtl-pidreg1-ran, rtl-pidreg1-s06): the scenario programs (ECHO, SLOWPUSH, PARK, NOPS, LOOP10;
     SCENARIOS-min 2) use no packet-mode receive, the only program writer of PIDREG (isa:935).
  Not exempt (compared): the ECHO transfers of s11, s19, s20 (CHANGES.md D.3 calls them probably equal for any host:
  the loopback core moves a word in a few cycles, an XFER word takes 16 SCK periods >= 128 cycles), the BUSY steps
  whose condition both runs meet, s20 RA 0x32-0x33 (DIV_CYC, VERDICTS 1.10: exempting it widens the approved list,
  the owner's call), and everything not named above.
  LIMITS, written down 2026-12-15 (item 9), not closed here:
  - The S bits other than bit 7, 0xFF and BUSY (ATTN, ERR, RECSTOP, RXNE0-2; isa:10229-10238) are checked only by
    `expect` on a full-form run. A chip that swaps the RXNE bits (blind plant rtl-rxne-swap) is GREEN when a min run
    is compared with itself (f33) and goes red only through host 1's expect. What would catch it: a per-run S oracle
    against the run's own frames (RXNE_n = 1 iff core n's RX FIFO is not empty: FIFO_CNT[7:4] of a READ of
    RA 0x10·n + 8 and XFER rx_avail in the same scenario, at the cycle S is copied), or a full-form run (host 1) in
    every comparison.
  - The BOOT tape check compares HOST_OP and MARK records and the TAPE_END position with the probe, not the
    state words of the ARM record's three LONG_PIN records (SRAM words 3-8; decode_boot checks only their kind and
    zero interval). A chip that flips bit 0 of SRAM word 5 (blind plant rtl-tape-m-bit) is GREEN even in exact
    mode, where both hosts read the same wrong word, and E3's record comparison sees it only when the two runs'
    chips differ. What would catch it: a tape oracle against the model (test/models), i.e. the tape words a
    reference recorder writes for the scenario's BOOT capture, or the ARM record's pin words checked against the
    pin state the scenario sets (A.6.11, tape.md 5.7).
  - check pins sees the rising SCK edges only (above): the SCK high and low times (isa:10072; blind case
    hb3-sck-high1), the MOSI setup and hold and "change MOSI while SCK is low" (isa:10073-10074, 10054-10058;
    hb3-mosi-hold1) and "SCK low at the CS_n edge" (isa:10061, 10076; hb3-csh-sck-high) are not judged. What would
    catch them: falling SCK edges and MOSI changes in the probe (tb_diff.v). The minimums are judged on this bench's
    one delay draw (all host pins arrive in the same cycle, HOST-API-min 2b), not with a margin for A.2.4's 10-20 ns
    per pin (isa:10126).
  - s20 RA 0x32-0x33 (DIV_CYC) is not exempt (above; the owner's call, VERDICTS 1.10).
Spec lines: isa.md A.3.2 (10164-10193), A.4 (10224-10247), A.5 (10249-10273), A.6 (10275-10563), A.8 (10583-10651),
A.13.3 (10984-10996), 10.8.1 (9601-9622); tape.md 5 (layouts), 5.9 (decoding). Pure Python (standard library);
runs with python3 -I."""
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scen  # noqa: E402

CLASSES = scen.CLASSES
DUMP_N = 0x46
NO_FRAME = ("reset", "idle")
L_DETECT = 2            # isa 10.8.1, in the probe's cycle numbering (check `issue`)
POP_DELAY = 4           # A.6.8: pop 4 cycles after the launch of its word's first bit
SCRUB_CYCLES = 256      # A.4 (isa:10240)
MISO_SETTLE = 3         # check `idle`: MISO 0 from CS_n rise + 3
SCK_PERIOD, T_CSS, T_CSH, T_CSW = 8, 8, 4, 8     # check `pins`: A.2.2 (isa:10071, 10075-10077), in T
PURE_CMDS = (0x01, 0x02, 0x03)                    # NOP, READ, RDBOOT: pure reads (A.6.1, A.6.2, A.6.14; H3)
E1_NONE = (0x01, 0x04, 0x05, 0x07)                # NOP, HIFCLR, RECCFG, MARK: E1 covers nothing (W7-D part 13 item 4)
HIF_ERR_REC = 0x001C      # HIF_ERR bits 2-4 (ARM_REF, MARK_REF, BOOT_REF): the recorder-state bits (A.10.1), E4
CORE_RUN = 0x0003         # CORE_STAT[1:0], the run state (A.9): the only CORE_STAT bits E2/E5/E6 may exempt
CHIP_STAT_RA, BUSY_BIT = 0x31, 0x0002              # CHIP_STAT[1] BUSY (A.9), E1 for a READ
S_BUSY = 0x40             # S bit 6 (A.4)
DUMP_MOSI = bytes([0x02, 0x00, 0x00] + [0x00] * (2 * DUMP_N)).hex()


class BadRun(Exception):
    pass


def _no_dupes(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise BadRun(f"duplicate JSON key {k!r}")
        d[k] = v
    return d


def load_run(d):
    """-> (run.json object, list of probe events) or raises BadRun"""
    p = os.path.join(d, "run.json")
    if not os.path.isfile(p):
        raise BadRun(f"{p} missing (the run did not start)")
    try:
        with open(p) as f:
            rec = json.load(f, object_pairs_hook=_no_dupes)
    except ValueError as e:
        raise BadRun(f"run.json does not parse: {e}") from None
    if not isinstance(rec, dict) or not isinstance(rec.get("scenarios"), list) or not isinstance(rec.get("meta"), dict):
        raise BadRun("run.json has no meta / scenarios list")
    q = os.path.join(d, "probe.txt")
    if not os.path.isfile(q):
        raise BadRun(f"{q} missing")
    ev = []
    with open(q) as f:
        for n, line in enumerate(f, 1):
            w = line.split()
            if not w:
                continue
            try:
                if w[0] in ("F", "R", "K") and len(w) == 2:
                    ev.append((w[0], int(w[1])))
                elif w[0] == "B" and len(w) == 4:
                    ev.append(("B", int(w[1]), w[2], w[3]))
                elif w[0] == "O" and len(w) == 5:
                    ev.append(("O", int(w[1]), w[2], w[3], w[4]))
                elif w[0] in ("S", "M") and len(w) == 3:
                    ev.append((w[0], int(w[1]), w[2]))
                else:
                    raise ValueError
            except ValueError:
                raise BadRun(f"probe.txt line {n} malformed: {line.strip()[:80]!r}") from None
    return rec, ev


def window(ev, c0, c1, rel):
    """the probe events of one scenario window [c0, c1], cycles relative to rel (the reset release):
    frames (CS_n fall to the next fall; OPs attributed to the last frame opened before them), the OPs before the
    first frame, structural problems, rst_n events, MISO records, SCK edges while CS_n is high"""
    W = {"frames": [], "pre": [], "probs": [], "rst": [], "miso": [], "k": [], "has_m": False}
    cur = None
    last_m = None
    for e in ev:
        c = e[1]
        if e[0] == "M":
            W["has_m"] = True
        if c < c0:
            if e[0] == "M":
                last_m = (c - rel, e[2])
            continue
        if c > c1:
            continue
        if e[0] == "F":
            if cur is not None and cur["r"] is None:
                W["probs"].append(f"frame from cycle {cur['f']} has no CS_n rise before the next fall")
            cur = {"f": c - rel, "r": None, "mosi": "", "miso": "", "edges": [], "ops": []}
            W["frames"].append(cur)
        elif e[0] == "R":
            if cur is not None and cur["r"] is None:
                cur["r"] = c - rel
        elif e[0] == "B":
            if cur is None or cur["r"] is not None:
                W["probs"].append(f"SCK edge at cycle {c - rel} outside a frame")
            else:
                cur["mosi"] += e[2]
                cur["miso"] += e[3]
                cur["edges"].append(c - rel)
        elif e[0] == "O":
            op = (c - rel, e[2], e[3].lower(), e[4].lower())
            (W["pre"] if cur is None else cur["ops"]).append(op)
        elif e[0] == "S":
            W["rst"].append((c - rel, e[2]))
        elif e[0] == "M":
            W["miso"].append((c - rel, e[2]))
        elif e[0] == "K":
            W["k"].append(c - rel)
    W["miso_before"] = last_m
    return W


def bits_bytes(bits):
    k = len(bits) - len(bits) % 8
    out = []
    for j in range(0, k, 8):
        b = bits[j:j + 8]
        out.append(int(b, 2) if set(b) <= {"0", "1"} else None)
    return out


def hexb(v):
    return "??" if v is None else f"{v:02X}"


def hexs(bs):
    return "".join(hexb(v) for v in bs)


# ---------------------------------------------------------------- spec images (A.5, A.6, A.8, A.10.3)
def xfer_form(c):
    return c & 0xC3 == 0x80 and (c >> 2) & 0xF != 0xF


def header_len(c):
    fixed = {0x01: 1, 0x02: 2, 0x03: 3, 0x04: 2, 0x05: 5, 0x06: 1, 0x07: 3, 0x08: 1, 0x40: 3}
    if c in fixed:
        return fixed[c]
    if 0x10 <= c <= 0x12 or 0x20 <= c <= 0x23 or 0x30 <= c <= 0x33 or xfer_form(c):
        return 2
    if 0x50 <= c <= 0x53:
        return 4
    return None                       # illegal command byte


def reccfg_illegal(r0, r1):
    if r0 >> 12 or (r0 >> 1) & 3 == 3 or r1 >> 9:
        return True
    if r1 & 1:
        a, b = (r1 >> 1) & 0xF, (r1 >> 5) & 0xF
        return a > 12 or b > 12 or a == b
    return False


def illegal_pos(mb, pdepth):
    """the position of the illegal byte among the complete MOSI bytes mb (None = legal so far)"""
    if not mb:
        return None
    c = mb[0]
    if header_len(c) is None:
        return 0
    if len(mb) < 2:
        return None
    a = mb[1]
    if 0x10 <= c <= 0x12 and a >= pdepth:
        return 1
    if 0x20 <= c <= 0x23 and a > 0x3F:
        return 1
    if 0x30 <= c <= 0x32 and not 1 <= a <= 6:
        return 1
    if c == 0x33 and a != 1:
        return 1
    if c == 0x04 and (a == 0 or a & 0x60):
        return 1
    if c == 0x40 and len(mb) >= 3 and mb[1] == 0 and mb[2] == 0:
        return 2
    if c == 0x05 and len(mb) >= 5 and reccfg_illegal((mb[1] << 8) | mb[2], (mb[3] << 8) | mb[4]):
        return 4
    return None


def timed_ops(mb, nbits, sb, pdepth):
    """the OP images of one frame (A.6, A.8) from its complete MOSI bytes mb and MISO bytes sb, each with its
    action bit and the delay after that bit's detection: [(type, addr, data, bit, extra)]; None = undecidable"""
    if not mb or illegal_pos(mb, pdepth) is not None or len(sb) < 2:
        return []
    c = mb[0]
    if xfer_form(c):
        tt, rr = (c >> 4) & 3, (c >> 2) & 3
        cnt = sb[1]
        if cnt is None:
            return None
        n_rx, n_tx = mb[1] >> 4, mb[1] & 0xF
        eff_rx, eff_tx = min(n_rx, cnt >> 4), min(n_tx, cnt & 0xF)
        w = max(0, (nbits - 16) // 16)
        launched = w + 1
        npop, npush = min(eff_rx, launched), min(eff_tx, w)
        out = []
        for j in range(max(npop, npush)):
            if j < npop:
                out.append((4, rr << 8, 0, 15 + 16 * j, POP_DELAY))
            if j < npush:
                out.append((3, tt << 8, (mb[2 + 2 * j] << 8) | mb[3 + 2 * j], 31 + 16 * j, 0))
        return out
    if sb[1] != (~c) & 0xFF:
        return []                     # refused (or not answered as accepted): no OP
    words = [(mb[2 + 2 * j] << 8) | mb[3 + 2 * j] for j in range((len(mb) - 2) // 2)]
    if 0x10 <= c <= 0x12:
        return [(0, ((c & 3) << 8) | ((mb[1] + j) % pdepth), w, 31 + 16 * j, 0) for j, w in enumerate(words)]
    if 0x20 <= c <= 0x23:
        return [(1, ((c & 3) << 8) | ((mb[1] + j) % 64), w, 31 + 16 * j, 0) for j, w in enumerate(words)]
    if 0x30 <= c <= 0x33:
        return [(2, ((c & 3) << 8) | mb[1], 0, 15, 0)]
    if c == 0x40:
        return [(5, 0, (mb[2] << 8) | mb[1], 23, 0)] if len(mb) >= 3 else []
    if 0x50 <= c <= 0x53:
        return [(6, ((c & 3) << 8) | mb[1], (mb[2] << 8) | mb[3], 31, 0)] if len(mb) >= 4 else []
    return []


def expected_ops(mb, nbits, sb, pdepth):
    """the OP images (type, addr, data) of one frame (A.6, A.8)"""
    t = timed_ops(mb, nbits, sb, pdepth)
    return None if t is None else [x[:3] for x in t]


def response_problem(mb, sb, pdepth):
    """the first A.3.2 / A.4 / A.6.8 response rule the frame's MISO bytes break, or None"""
    if not sb:
        return None
    s = sb[0]
    if s is None or not s & 0x80 or s == 0xFF:
        return f"status byte {hexb(s)}: bit 7 must be 1 and S never FF (A.4)"
    if not mb:
        return None
    c = mb[0]
    p = illegal_pos(mb, pdepth)
    if p is not None:
        start = p + 1
        if c == 0x05:
            for k in range(2, min(5, len(sb))):
                if sb[k] not in (0x5A, 0xFF):
                    return f"RECCFG illegal value: MISO byte {k} = {hexb(sb[k])}, want 5A or FF"
            start = 5
        seen_ff = False
        for k in range(1, len(sb)):
            if sb[k] == 0xFF:
                seen_ff = True
            elif seen_ff or k >= start:
                return f"illegal byte at position {p}: MISO byte {k} = {hexb(sb[k])}, want FF (A.3.2)"
        return None
    h = 1 if xfer_form(c) else header_len(c)        # XFER: only byte 1 (CNT) is a response byte; words are data
    for k in range(1, min(h, len(sb) - 1) + 1):
        if sb[k] == 0xFF:
            return f"legal header but MISO byte {k} = FF (A.3.2)"
    if xfer_form(c):
        if len(sb) >= 2 and len(mb) >= 2:
            cnt = sb[1]
            tt, rr = (c >> 4) & 3, (c >> 2) & 3
            if s & 0x40 and cnt:
                return f"XFER CNT {hexb(cnt)} in a BUSY frame (S {hexb(s)}): CNT must be 00 (isa:10398)"
            if cnt >> 4 > 8 or cnt & 0xF > 8:
                return f"XFER CNT {hexb(cnt)}: a nibble above 8 (A.6.8)"
            if rr == 3 and cnt >> 4:
                return f"XFER CNT {hexb(cnt)}: rx_avail must be 0 for rr = 3 (A.6.8)"
            if tt == 3 and cnt & 0xF:
                return f"XFER CNT {hexb(cnt)}: tx_free must be 0 for tt = 3 (A.6.8)"
            eff_rx = min(mb[1] >> 4, cnt >> 4)
            for j in range(eff_rx, (len(sb) - 2) // 2):
                if sb[2 + 2 * j] or sb[3 + 2 * j]:
                    return f"XFER MISO word {j} = {hexb(sb[2 + 2 * j])}{hexb(sb[3 + 2 * j])} from eff_rx = {eff_rx} on (A.6.8)"
        return None
    if len(sb) >= 2 and sb[1] == 0x00:
        for k in range(2, len(sb)):
            if sb[k] != 0x00:
                return f"refused (ACK 00) but MISO byte {k} = {hexb(sb[k])} (A.3.2)"
    return None


def match(want, got):
    """expect_data pattern: None = any; int; {"mask", "value"}; dict / list element-wise"""
    if want is None:
        return True
    if isinstance(want, dict) and set(want) == {"mask", "value"}:
        return isinstance(got, int) and not isinstance(got, bool) and got & want["mask"] == want["value"]
    if isinstance(want, dict):
        return isinstance(got, dict) and set(want) == set(got) and all(match(want[k], got[k]) for k in want)
    if isinstance(want, list):
        return isinstance(got, list) and len(want) == len(got) and all(match(a, b) for a, b in zip(want, got))
    return want == got and type(want) is type(got)


# ---------------------------------------------------------------- the BOOT tape (tape.md 5)
def decode_boot(words):
    """decode a BOOT tape from SRAM word 0 (tape.md 5.3-5.9). -> (records, problem): records ("op", c, type, addr,
    data), ("mark", c, tag), ("pair", c), ("overflow", c), ("end", e), cycles relative to the ARM cycle b."""
    recs = []

    def get(i):
        if i >= len(words) or words[i] is None:
            raise IndexError(i)
        return words[i]
    try:
        w0 = get(0)
        if w0 >> 10 != 0b111001:
            return recs, f"word 0 = {w0:04X} is not an ARM record (tape.md 5.7)"
        cnt0 = (get(1) << 16) | get(2)
        pos = 3
        for k in range(3):
            if get(pos) >> 13 != 0b100 or get(pos + 1) != 0:
                return recs, f"word {pos}: ARM's LONG_PIN {k} missing (tape.md 5.7)"
            pos += 2
        last, prev_cp = 0, False
        while True:
            w = get(pos)
            if not w >> 15:                                     # SHORT_PIN
                last, prev_cp = last + (w & 0x7FF), False
                pos += 1
            elif w >> 13 == 0b100:                              # LONG_PIN
                last, prev_cp = last + get(pos + 1), False
                pos += 2
            elif w >> 13 == 0b101:                              # HOST_OP
                last, prev_cp = last + get(pos + 2), False
                recs.append(("op", last, (w >> 10) & 7, w & 0x3FF, get(pos + 1)))
                pos += 3
            elif w >> 13 == 0b110:                              # CHECKPOINT
                get(pos + 2)
                if not (w >> 12) & 1:
                    pt = ((w >> 9) & 7) + 8
                    c = last + (1 if prev_cp else 0)
                    while (cnt0 + c) % (1 << pt) or c <= 4:
                        c += 1
                    last, prev_cp = c, True
                pos += 3
            else:                                               # CONTROL
                sub = (w >> 10) & 7
                if sub == 2:
                    last, prev_cp = last + get(pos + 2), False
                    recs.append(("mark", last, get(pos + 1)))
                    pos += 3
                elif sub in (3, 5):
                    last, prev_cp = last + get(pos + 1), False
                    recs.append(("overflow" if sub == 3 else "pair", last))
                    pos += 2
                elif sub == 4:
                    recs.append(("end", last + get(pos + 1)))
                    return recs, None
                else:
                    return recs, f"word {pos} = {w:04X}: CONTROL subtype {sub} inside a BOOT tape"
    except IndexError as e:
        return recs, f"the words read end at SRAM word {e.args[0]} before TAPE_END"


def boot_fields(words):
    """W7-D part 11 (E3): a BOOT tape from SRAM word 0 as records without their cycle fields, and the SRAM addresses
    that hold cycle fields. -> (records, cycle addresses, problem). Records: ("arm", header), ("pin", header) of a
    LONG_PIN, ("spin", bits 15-11) of a SHORT_PIN, ("op", type, addr, data), ("mark", tag), ("overflow",), ("pair",),
    ("end",). Cycle fields: ARM words 1-2 (the cycle count, isa:10495-10496), every interval word (LONG_PIN, HOST_OP,
    MARK, OVERFLOW, PAIR, TAPE_END), the whole SHORT_PIN word (its interval is bits 10-0), and the CHECKPOINT records
    (3 words each; they follow the cycle count, isa:10497-10499), which are dropped"""
    recs, cyc = [], set()

    def get(i):
        if i >= len(words) or words[i] is None:
            raise IndexError(i)
        return words[i]
    try:
        w0 = get(0)
        if w0 >> 10 != 0b111001:
            return recs, cyc, f"word 0 = {w0:04X} is not an ARM record"
        recs.append(("arm", w0))
        get(2)
        cyc |= {1, 2}
        pos = 3
        while True:
            w = get(pos)
            if not w >> 15:
                recs.append(("spin", w >> 11))
                cyc.add(pos)
                pos += 1
            elif w >> 13 == 0b100:
                get(pos + 1)
                recs.append(("pin", w))
                cyc.add(pos + 1)
                pos += 2
            elif w >> 13 == 0b101:
                recs.append(("op", (w >> 10) & 7, w & 0x3FF, get(pos + 1)))
                get(pos + 2)
                cyc.add(pos + 2)
                pos += 3
            elif w >> 13 == 0b110:
                get(pos + 2)
                cyc |= {pos, pos + 1, pos + 2}
                pos += 3
            else:
                sub = (w >> 10) & 7
                if sub == 2:
                    recs.append(("mark", get(pos + 1)))
                    get(pos + 2)
                    cyc.add(pos + 2)
                    pos += 3
                elif sub in (3, 4, 5):
                    get(pos + 1)
                    recs.append(({3: "overflow", 4: "end", 5: "pair"}[sub],))
                    cyc.add(pos + 1)
                    pos += 2
                    if sub == 4:
                        return recs, cyc, None
                else:
                    return recs, cyc, f"word {pos} = {w:04X}: CONTROL subtype {sub} inside a BOOT tape"
    except IndexError as e:
        return recs, cyc, f"the words end at SRAM word {e.args[0]} before TAPE_END"


# ---------------------------------------------------------------- one scenario
class Scen:
    def __init__(self, sc, every=False):
        self.sc = sc
        self.items = []           # (check, detail): red
        self.listed = []          # (check, detail): frame mode, for the adjudicator
        self.timing = []          # (rule, check, detail): frame mode, timing-dependent
        self.bytes = []           # (step, rule or None, detail): frame mode, byte-level
        self.every = every

    def add(self, check, detail):
        if not any(c == check for c, _ in self.items):
            self.items.append((check, detail))

    def lst(self, check, detail):
        self.listed.append((check, detail))

    def tim(self, rule, check, detail):
        self.timing.append((rule, check, detail))

    def byt(self, step, rule, detail):
        self.bytes.append((step, rule, detail))


def _no_float(v):
    if isinstance(v, (bool, float)):
        return False
    if isinstance(v, list):
        return all(_no_float(x) for x in v)
    if isinstance(v, dict):
        return all(_no_float(x) for x in v.values())
    return v is None or isinstance(v, (int, str))


def _is_int(v):
    return type(v) is int


def check_report(rep, sc):
    """full form (HOST-API.md 5) -> problem string or None"""
    if not isinstance(rep, dict) or not isinstance(rep.get("frames"), list) or not isinstance(rep.get("steps"), list):
        return "report is not {frames: [...], steps: [...]}"
    steps = sc["steps"]
    if len(rep["steps"]) != len(steps):
        return f"{len(rep['steps'])} step results for {len(steps)} steps (shorter or longer run)"
    for i, (r, st) in enumerate(zip(rep["steps"], steps)):
        if not isinstance(r, dict) or not {"step", "do", "class", "pos", "s", "data"} <= set(r):
            return f"step result {i} lacks step/do/class/pos/s/data"
        if not _is_int(r["step"]) or r["step"] != i or r["do"] != st["do"] or r["class"] not in CLASSES:
            return f"step result {i}: step={r.get('step')!r} do={r.get('do')!r} class={r.get('class')!r}"
        if not (r["s"] is None or (_is_int(r["s"]) and 0 <= r["s"] <= 0xFF)):
            return f"step result {i}: s {r['s']!r} is not a status byte (an int 0-255) or null"
        if not (r["pos"] is None or _is_int(r["pos"])):
            return f"step result {i}: pos {r['pos']!r} is not an int or null"
        if not _no_float(r["data"]):
            return f"step result {i}: data {json.dumps(r['data'])[:80]} holds a float or a boolean"
    last = -1
    per = [0] * len(steps)
    for k, f in enumerate(rep["frames"]):
        if not isinstance(f, dict) or not {"step", "mosi", "nbits", "miso", "miso_tail"} <= set(f):
            return f"frame {k} lacks mosi/nbits/miso/miso_tail"
        st = f.get("step")
        if not _is_int(st) or not 0 <= st < len(steps) or st < last:
            return f"frame {k}: step {st!r} not a step index in order"
        try:
            mo, mi = bytes.fromhex(f["mosi"]), bytes.fromhex(f["miso"])
        except (TypeError, ValueError):
            return f"frame {k}: mosi/miso not hex"
        if not _is_int(f["nbits"]) or not 0 < f["nbits"] <= 8 * len(mo) or not isinstance(f["miso_tail"], str) \
                or set(f["miso_tail"]) - {"0", "1"} or 8 * len(mi) + len(f["miso_tail"]) != f["nbits"]:
            return f"frame {k}: nbits {f['nbits']!r} does not fit mosi {len(mo)} bytes / miso {len(mi)} bytes + tail"
        last = st
        per[st] += 1
    if not rep["frames"]:
        return "no frame at all (empty run)"
    for i, (r, st) in enumerate(zip(rep["steps"], steps)):
        if st["do"] not in NO_FRAME and r["class"] != "local" and per[i] == 0:
            return f"step {i} ({st['do']}) clocked no frame"
        if st["do"] == "frame" and per[i] != 1:
            return f"step {i} (frame) clocked {per[i]} frames"
    return None


def _bitstr(f, which):
    """the bits of a reported frame: full form mosi[:nbits] / miso + miso_tail; min form hex + tail"""
    tail = f.get(which + "_tail", "")
    s = "".join(f"{v:08b}" for v in bytes.fromhex(f[which])) + tail
    if which == "mosi" and "nbits" in f:
        s = s[:f["nbits"]]
    return s


def check_report_min(rep, sc):
    """min form (HOST-API-min.md 5) -> problem string or None"""
    if not isinstance(rep, dict) or not isinstance(rep.get("frames"), list) or not isinstance(rep.get("steps"), list):
        return "report is not {frames: [...], steps: [...]}"
    steps = sc["steps"]
    if len(rep["steps"]) != len(steps):
        return f"{len(rep['steps'])} step results for {len(steps)} steps (shorter or longer run)"
    for i, (r, st) in enumerate(zip(rep["steps"], steps)):
        if not isinstance(r, dict) or not {"step", "do", "result", "pos", "data"} <= set(r):
            return f"step result {i} lacks step/do/result/pos/data"
        if not _is_int(r["step"]) or r["step"] != i or r["do"] != st["do"] or r["result"] not in scen.MIN_RESULTS:
            return f"step result {i}: step={r.get('step')!r} do={r.get('do')!r} result={r.get('result')!r}"
        if not (r["pos"] is None or _is_int(r["pos"])):
            return f"step result {i}: pos {r['pos']!r} is not an int or null"
        if r["result"] == "illegal" and not _is_int(r["pos"]):
            return f"step result {i}: illegal without an int pos"
        if not _no_float(r["data"]):
            return f"step result {i}: data {json.dumps(r['data'])[:80]} holds a float or a boolean"
    last = -1
    for k, f in enumerate(rep["frames"]):
        if not isinstance(f, dict) or not {"step", "mosi", "mosi_tail", "miso", "miso_tail"} <= set(f):
            return f"frame {k} lacks step/mosi/mosi_tail/miso/miso_tail"
        st = f.get("step")
        if not _is_int(st) or not 0 <= st < len(steps) or st < last:
            return f"frame {k}: step {st!r} not a step index in order"
        try:
            mo, mi = bytes.fromhex(f["mosi"]), bytes.fromhex(f["miso"])
            if f["mosi"] != mo.hex() or f["miso"] != mi.hex():
                raise ValueError
        except (TypeError, ValueError):
            return f"frame {k}: mosi/miso not lower-case hex"
        for t in ("mosi_tail", "miso_tail"):
            if not isinstance(f[t], str) or set(f[t]) - {"0", "1"} or len(f[t]) > 7:
                return f"frame {k}: {t} {f[t]!r} is not 0-7 bits"
        n1, n2 = 8 * len(mo) + len(f["mosi_tail"]), 8 * len(mi) + len(f["miso_tail"])
        if n1 != n2 or n1 == 0:
            return f"frame {k}: {n1} MOSI bits, {n2} MISO bits"
        last = st
    if not rep["frames"]:
        return "no frame at all (empty run)"
    return None


META_KEYS = ("seed", "params", "clk_ps", "dump", "reset_cycles", "settle_steps")


def _sha_file(p):
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def identity_problems(A, B, ident):
    """review F1: the host2 mode's identity rules -> list of problems"""
    out = []
    ma, mb = A["rec"]["meta"], B["rec"]["meta"]
    ca, cb = ma.get("chip_sha256"), mb.get("chip_sha256")
    if not ca or not cb or ca != cb:
        out.append(f"chip_sha256 A={str(ca)[:12]} B={str(cb)[:12]}: the runs are not on one named chip")
    def entry(m):
        hf = m.get("host_files") if isinstance(m.get("host_files"), dict) else {}
        return hf.get(os.path.basename(str(m.get("host", ""))))
    if ma.get("host_files") == mb.get("host_files") or entry(ma) is None or entry(ma) == entry(mb):
        out.append("meta.host_files equal in A and B, or the same host file (sha256 "
                   f"{str(entry(ma))[:12]}): the same host or a copy, not a second host")
    name = os.path.basename(ident)
    want = _sha_file(ident)
    hits = [X["name"] for X, m in ((A, ma), (B, mb)) if os.path.basename(str(m.get("host", ""))) == name
            and isinstance(m.get("host_files"), dict) and m["host_files"].get(name) == want]
    if len(hits) != 1:
        out.append(f"{len(hits)} runs (want 1) ran {name} with sha256 {want[:12]} (the committed host)")
    return out


def compare(sc, A, B, lists, mode="exact", ident=None, min_sc=None, two_chips=False):
    """A, B: dicts {name, rec, ev, err}; lists = {"full": md sha, "min": min sha or None}. -> Scen with items"""
    S = Scen(sc, every=(mode == "frame"))
    sid = sc["id"]
    R = {}
    form = {}
    for X in (A, B):
        if X["err"]:
            S.add("run", f"run {X['name']}: {X['err']}")
            continue
        m = X["rec"]["meta"]
        lst = m.get("scenario_list", "full")
        form[X["name"]] = lst
        if X["rec"].get("complete") is not True:
            S.add("run", f"run {X['name']}: complete != true (the run did not finish)")
        rs = [r for r in X["rec"]["scenarios"] if isinstance(r, dict) and r.get("id") == sid]
        if len(rs) != 1:
            S.add("run", f"run {X['name']}: holds the scenario {len(rs)} times")
            continue
        r = rs[0]
        if lst == "min":
            if mode != "frame":
                S.add("run", f"run {X['name']}: was given the min list; the exact mode needs SCENARIOS.md")
                continue
            if min_sc is None:
                S.add("run", f"run {X['name']}: was given the min list, which has no scenario {sid} (or no "
                      f"--scenarios-min)")
                continue
            want_sha, want_md = scen.sha(min_sc), lists.get("min")
        else:
            want_sha, want_md = scen.sha(sc), lists["full"]
        if r.get("sha") != want_sha:
            S.add("run", f"run {X['name']}: scenario sha {str(r.get('sha'))[:12]} != its list's {want_sha[:12]}")
        if m.get("scenarios_md_sha256") != want_md:
            S.add("run", f"run {X['name']}: ran another {lst} scenario list (sha {str(m.get('scenarios_md_sha256'))[:12]})")
        R[X["name"]] = r
    if not A["err"] and not B["err"]:
        for k in META_KEYS:
            if A["rec"]["meta"].get(k) != B["rec"]["meta"].get(k):
                S.add("run", f"bench meta {k} differs: A={A['rec']['meta'].get(k)!r} B={B['rec']['meta'].get(k)!r}")
        if ident:
            for p in identity_problems(A, B, ident):
                S.add("run", p)
        elif mode == "frame" and not two_chips:
            ca, cb = A["rec"]["meta"].get("chip_sha256"), B["rec"]["meta"].get("chip_sha256")
            if not ca or not cb or ca != cb:
                S.add("run", f"frame mode: chip_sha256 A={str(ca)[:12]} B={str(cb)[:12]}, not one named chip "
                      f"(A.13.3 runs two hosts on the same chip); --two-chips allows it, --identity checks it")
    if len(R) < 2:
        return S
    data = {}
    for name in ("A", "B"):
        r = R[name]
        if r.get("status") != "done":
            S.add("status", f"run {name}: status {r.get('status')!r} {str(r.get('why'))[:200]}")
        rep = r.get("report")
        if form[name] == "min":
            p = check_report_min(rep, min_sc)
        else:
            p = check_report(rep, sc)
        if p:
            S.add("report", f"run {name}: {p}")
            rep = None
        try:
            c0, c1, rl, hend = int(r["start_cyc"]), int(r["end_cyc"]), int(r["release_cyc"]), int(r["host_end_cyc"])
        except (KeyError, TypeError, ValueError):
            S.add("run", f"run {name}: cycle window missing")
            return S
        ev = A["ev"] if name == "A" else B["ev"]
        W = window(ev, c0, c1, rl)
        if W["probs"]:
            S.add("pad", f"run {name}: {W['probs'][0]}")
        regs = check_dump(S, name, r.get("dump") or {}, [f for f in W["frames"] if f["f"] >= hend - rl])
        data[name] = {"rep": rep, "regs": regs, "frames": W["frames"], "pre": W["pre"], "hend": hend - rl,
                      "W": W, "form": form[name], "rel_abs": rl, "start": c0 - rl,
                      "steps": (min_sc if form[name] == "min" else sc)["steps"]}
    a, b = data["A"], data["B"]
    if mode == "frame":
        frame_compare(S, sc, min_sc, a, b)
    else:
        exact_compare(S, a, b)
    for name in ("A", "B"):
        host_pad(S, name, data[name])
    for name in ("A", "B"):
        host_checks(S, name, data[name])
    for name in ("A", "B"):
        oracle(S, name, sc, data[name])
    return S


def check_dump(S, name, d, after):
    regs = d.get("regs")
    if not (isinstance(regs, list) and len(regs) == DUMP_N and all(_is_int(v) for v in regs)):
        S.add("dump", f"run {name}: final READ missing or undecoded ({str(d.get('why', d.get('miso')))[:80]})")
        return None
    if d.get("mosi") != DUMP_MOSI:
        S.add("dump", f"run {name}: dump.mosi is not READ RA 0x00 of 0x46 words ({str(d.get('mosi'))[:20]}...)")
        return None
    try:
        m = bytes.fromhex(d.get("miso"))
    except (TypeError, ValueError):
        S.add("dump", f"run {name}: dump.miso is not hex ({str(d.get('miso'))[:40]})")
        return None
    dec = [(m[3 + 2 * j] << 8) | m[4 + 2 * j] for j in range(DUMP_N)] if len(m) == len(DUMP_MOSI) // 2 \
        and m[1] == 0xFD and m[2] == 0x5A else None
    if dec != regs:
        k = next((i for i in range(DUMP_N) if dec is None or dec[i] != regs[i]), 0)
        S.add("dump", f"run {name}: dump.regs differs from the words of dump.miso (RA 0x{k:02X}: regs "
              f"0x{regs[k]:04X}, miso {'undecoded' if dec is None else f'0x{dec[k]:04X}'})")
        return None
    if not after:
        S.add("dump", f"run {name}: no pad frame of the bench's final READ after the host's end")
        return None
    pf = after[0]
    if hexs(bits_bytes(pf["mosi"])) != DUMP_MOSI.upper() or hexs(bits_bytes(pf["miso"])) != m.hex().upper():
        S.add("dump", f"run {name}: the pad frame of the final READ (from cycle {pf['f']}) is not dump.mosi/dump.miso "
              f"(pads MISO {hexs(bits_bytes(pf['miso']))[:24]}..., dump.miso {m.hex()[:24]}...)")
        return None
    return regs


def exact_compare(S, a, b):
    fa, fb = a["frames"], b["frames"]
    if len(fa) != len(fb):
        S.add("pad", f"pad frame count A={len(fa)} B={len(fb)}")
    for k, (x, y) in enumerate(zip(fa, fb)):
        if (x["f"], x["r"]) != (y["f"], y["r"]):
            S.add("pad", f"pad frame {k}: CS_n fall/rise cycles A={x['f']}/{x['r']} B={y['f']}/{y['r']}")
            break
        if x["mosi"] != y["mosi"] or x["miso"] != y["miso"]:
            for what in ("mosi", "miso"):
                u, v = x[what], y[what]
                if u != v:
                    j = next((i for i in range(min(len(u), len(v))) if u[i] != v[i]), min(len(u), len(v)))
                    ba, bb = bits_bytes(u), bits_bytes(v)
                    S.add("pad", f"pad frame {k} (from cycle {x['f']}) {what.upper()} bit {j} (byte {j // 8}): "
                          f"A={hexb(ba[j // 8]) if j // 8 < len(ba) else 'end'} B={hexb(bb[j // 8]) if j // 8 < len(bb) else 'end'}"
                          f" bits A={len(u)} B={len(v)}")
                    break
            break
    ra, rb = a["W"]["rst"], b["W"]["rst"]
    if ra != rb:
        k = next((i for i in range(min(len(ra), len(rb))) if ra[i] != rb[i]), min(len(ra), len(rb)))
        S.add("pad", f"rst_n event {k}: A={ra[k] if k < len(ra) else 'none'} B={rb[k] if k < len(rb) else 'none'} "
              f"(count A={len(ra)} B={len(rb)}; cycle, level)")
    if a["rep"] is not None and b["rep"] is not None:
        ha, hb = a["rep"]["frames"], b["rep"]["frames"]
        for k in range(max(len(ha), len(hb))):
            x = ha[k] if k < len(ha) else None
            y = hb[k] if k < len(hb) else None
            kx = None if x is None else {q: x[q] for q in ("step", "mosi", "nbits", "miso", "miso_tail")}
            ky = None if y is None else {q: y[q] for q in ("step", "mosi", "nbits", "miso", "miso_tail")}
            if kx != ky:
                S.add("frames", f"host frame {k}: A={json.dumps(kx)[:160]} B={json.dumps(ky)[:160]}")
                break
        for x, y in zip(a["rep"]["steps"], b["rep"]["steps"]):
            kx = {q: x[q] for q in ("class", "pos", "s", "data")}
            ky = {q: y[q] for q in ("class", "pos", "s", "data")}
            if kx != ky:
                S.add("steps", f"step {x['step']} ({x['do']}): A={json.dumps(kx)[:200]} B={json.dumps(ky)[:200]}")
                break
    oa = a["pre"] + [o for f in fa for o in f["ops"]]
    ob = b["pre"] + [o for f in fb for o in f["ops"]]
    if oa != ob:
        k = next((i for i in range(min(len(oa), len(ob))) if oa[i] != ob[i]), min(len(oa), len(ob)))
        S.add("ops", f"OP {k}: A={oa[k] if k < len(oa) else 'none'} B={ob[k] if k < len(ob) else 'none'} "
              f"(count A={len(oa)} B={len(ob)}; cycle, type, addr, data)")
    if a["regs"] is not None and b["regs"] is not None and a["regs"] != b["regs"]:
        k = next(i for i in range(DUMP_N) if a["regs"][i] != b["regs"][i])
        S.add("regs", f"final RA 0x{k:02X}: A=0x{a['regs'][k]:04X} B=0x{b['regs'][k]:04X}")


def host_pad(S, name, X):
    """the host's reported frames against the pad frames of the same run"""
    if X["rep"] is None:
        return
    hf = X["rep"]["frames"]
    pf = [f for f in X["frames"] if f["f"] < X["hend"]]
    if len(hf) != len(pf):
        S.add("host-pad", f"run {name}: the host reports {len(hf)} frames, the pads show {len(pf)}")
        X["aligned"] = False
        return
    X["aligned"] = True
    for k, (h, p) in enumerate(zip(hf, pf)):
        mo, mi = _bitstr(h, "mosi"), _bitstr(h, "miso")
        if mo != p["mosi"]:
            S.add("host-pad", f"run {name} frame {k} (step {h['step']}): host MOSI {h['mosi']}+{h.get('mosi_tail', '')!r}"
                  f" ({len(mo)} bits), pads {len(p['mosi'])} bits {hexs(bits_bytes(p['mosi'])[:8])}")
            return
        if mi != p["miso"]:
            j = next((i for i in range(min(len(mi), len(p['miso']))) if mi[i] != p['miso'][i]), None)
            S.add("host-pad", f"run {name} frame {k} (step {h['step']}): host sampled MISO {h['miso']}+{h['miso_tail']!r},"
                  f" pads {hexs(bits_bytes(p['miso']))} (first bit {j})")
            return


# ---------------------------------------------------------------- per-run host checks (W7-D part 11)
def per_step(X):
    """the pad frames of each step {step: [pad frames]} through the host's reported frames, or None when the report
    and the pads do not line up (check host-pad says why)"""
    if X["rep"] is None:
        return None
    pf = [f for f in X["frames"] if f["f"] < X["hend"]]
    if len(pf) != len(X["rep"]["frames"]):
        return None
    d = {}
    for f, h in zip(pf, X["rep"]["frames"]):
        d.setdefault(h["step"], []).append(f)
    return d


def pins_problems(X):
    """A.2.2 (isa:10067-10077) at the chip's pins, from the probe: SCK period (rising edge to rising edge) >= 8 T,
    t_CSS >= 8 T, t_CSH >= 4 T, t_CSW >= 8 T (between two host frames with no rst_n event between them). The
    probe holds only the rising SCK edges, so the SCK high and low times and the MOSI setup and hold are not seen"""
    fr = [f for f in X["frames"] if f["f"] < X["hend"]]
    rst = [c for c, _ in X["W"]["rst"]]
    for k, f in enumerate(fr):
        e = f["edges"]
        for a, b in zip(e, e[1:]):
            if b - a < SCK_PERIOD:
                return f"pad frame {k} (from cycle {f['f']}): SCK period {b - a} T at cycle {b} (A.2.2 isa:10071: >= {SCK_PERIOD} T)"
        if e and e[0] - f["f"] < T_CSS:
            return f"pad frame {k} (from cycle {f['f']}): t_CSS {e[0] - f['f']} T (A.2.2 isa:10075: >= {T_CSS} T)"
        if e and f["r"] is not None and f["r"] - e[-1] < T_CSH:
            return f"pad frame {k} (from cycle {f['f']}): t_CSH {f['r'] - e[-1]} T (A.2.2 isa:10076: >= {T_CSH} T)"
        if k + 1 < len(fr) and f["r"] is not None and not any(f["r"] <= c <= fr[k + 1]["f"] for c in rst):
            if fr[k + 1]["f"] - f["r"] < T_CSW:
                return (f"pad frames {k}-{k + 1}: CS_n high {fr[k + 1]['f'] - f['r']} T from cycle {f['r']} "
                        f"(A.2.2 isa:10077: t_CSW >= {T_CSW} T)")
    return None


def pad_words(fs):
    """the words the MISO bytes of the step's READ and RDBOOT frames carried, at the positions of the data words
    (READ from byte 3, RDBOOT from byte 4), whatever the response (a refused RDBOOT carries 0000, and HOST-API-min 5
    asks for the values "as it read them"): ({RA: {values}}, {SRAM address: {values}})"""
    rd, bt = {}, {}
    for f in fs:
        mb, sb = bits_bytes(f["mosi"]), bits_bytes(f["miso"])
        if len(mb) >= 2 and mb[0] == 0x02 and mb[1] is not None:
            for j in range(max(0, (len(sb) - 3) // 2)):
                hi, lo = sb[3 + 2 * j], sb[4 + 2 * j]
                if hi is not None and lo is not None:
                    rd.setdefault((mb[1] + j) % 256, set()).add((hi << 8) | lo)
        elif len(mb) >= 3 and mb[0] == 0x03 and None not in mb[1:3]:
            a0 = (mb[1] << 8) | mb[2]
            for j in range(max(0, (len(sb) - 4) // 2)):
                hi, lo = sb[4 + 2 * j], sb[5 + 2 * j]
                if hi is not None and lo is not None:
                    bt.setdefault(a0 + j, set()).add((hi << 8) | lo)
    return rd, bt


def _int_list(v):
    return isinstance(v, list) and all(_is_int(x) for x in v)


def data_problem(st, r, fs, form):
    """check host-data of one step: the data the host reports against the words of its own pad frames of that step
    (READ: the RA the scenario names, A.6.2 R[(RA + j) mod 256]; RDBOOT: the address it names; REC_WCNT and the tape
    words of read_boot_tape), or None"""
    do, d = st["do"], r["data"]
    if d is None:
        return None
    rd, bt = pad_words(fs)

    def miss(kind, m, keys, ws):
        for k, (key, w) in enumerate(zip(keys, ws)):
            if w not in m.get(key, ()):
                got = sorted(m.get(key, ()))
                return (f"reports word {k} = 0x{w:04X} at {kind} 0x{key:02X}, its pad frames of the step carry "
                        f"{'none' if not got else ', '.join(f'0x{x:04X}' for x in got)}")
        return None
    if do == "read":
        ws = d.get("words") if form == "min" and isinstance(d, dict) else (d if form != "min" else None)
        if not _int_list(ws) or len(ws) != st["n"]:
            return f"data {json.dumps(d)[:80]} is not {st['n']} words"
        return miss("RA", rd, [(st["ra"] + k) % 256 for k in range(len(ws))], ws)
    if do == "rdboot":
        ws = d.get("words") if form == "min" and isinstance(d, dict) else (d if form != "min" else None)
        if not _int_list(ws) or len(ws) != st["n"]:
            return f"data {json.dumps(d)[:80]} is not {st['n']} words"
        return miss("SRAM address", bt, [st["a"] + k for k in range(len(ws))], ws)
    if do in ("read_param", "param"):
        w = d.get("param") if isinstance(d, dict) else d
        if not _is_int(w):
            return f"data {json.dumps(d)[:80]} holds no param word"
        return miss("RA", rd, [0x3A], [w])
    if do in ("read_boot_tape", "rdboot_tape"):
        n = d.get("rec_wcnt" if form == "min" else "wcnt") if isinstance(d, dict) else None
        ws = d.get("words") if isinstance(d, dict) else None
        if not _is_int(n) or not _int_list(ws):
            return f"data {json.dumps(d)[:80]} is not {{rec_wcnt, words}}"
        p = miss("RA", rd, [0x43], [n])
        if p:
            return "REC_WCNT: " + p
        if len(ws) != n:
            return f"reports {len(ws)} tape words for REC_WCNT {n}"
        return miss("SRAM address", bt, list(range(len(ws))), ws)
    if do == "xfer":
        if not isinstance(d, dict):
            return f"data {json.dumps(d)[:80]} is not {{eff_rx, eff_tx, rx}}"
        cb = cmd_byte(st)
        cf = [f for f in fs if bits_bytes(f["mosi"])[:1] == [cb]]
        if not cf:
            return f"reports xfer data {json.dumps(d)[:80]} without an XFER frame ({cb:02X}) of the step"
        ps = [xfer_data_problem(d, f, form) for f in cf]
        return None if None in ps else ps[0]
    return None


def xfer_data_problem(d, f, form):
    """W7-D part 13 (item 2): an xfer step's reported data against its XFER frame's pad bytes (A.6.8,
    isa:10391-10407): rx[j] = MISO word j (bytes 2 + 2j, 3 + 2j); when the frame's S and CNT are a valid answer (S bit 7
    = 1 and not FF, CNT not FF; else `response` is red), eff_rx = min(n_rx, CNT[7:4]) and eff_tx = min(n_tx, CNT[3:0])
    with N = MOSI byte 1, len(rx) = eff_rx, and a full-form cnt = CNT"""
    mb, sb = bits_bytes(f["mosi"]), bits_bytes(f["miso"])
    if len(mb) < 2 or len(sb) < 2 or None in mb[:2] or sb[1] is None:
        return f"its XFER frame (from cycle {f['f']}) has no complete N / CNT byte"
    rx = d.get("rx")
    if not _int_list(rx):
        return f"rx {json.dumps(rx)[:60]} is not a list of words"
    for j, w in enumerate(rx):
        if 3 + 2 * j >= len(sb) or sb[2 + 2 * j] is None or sb[3 + 2 * j] is None:
            return f"reports rx word {j} = 0x{w:04X}, its XFER frame clocked no MISO word {j}"
        got = (sb[2 + 2 * j] << 8) | sb[3 + 2 * j]
        if w != got:
            return f"reports rx word {j} = 0x{w:04X}, its XFER frame's MISO word {j} is 0x{got:04X}"
    cnt, s = sb[1], sb[0]
    if s is not None and s & 0x80 and s != 0xFF and cnt != 0xFF:
        er, et = min(mb[1] >> 4, cnt >> 4), min(mb[1] & 0xF, cnt & 0xF)
        if (d.get("eff_rx"), d.get("eff_tx"), len(rx)) != (er, et, er):
            return (f"reports eff_rx {d.get('eff_rx')!r}, eff_tx {d.get('eff_tx')!r}, {len(rx)} rx words; its frame's "
                    f"N {mb[1]:02X} and CNT {cnt:02X} give {er}, {et}, {er} (A.6.8)")
        if form != "min" and "cnt" in d and d["cnt"] != cnt:
            return f"reports cnt {d['cnt']!r}, its frame's CNT is {cnt:02X}"
    return None


NEEDS_FRAME = {"min": ("accepted", "refused", "rejected", "stuck", "partial"), "full": ("accepted", "refused", "cut")}


def _w16(ws):
    return [x for w in ws for x in ((w >> 8) & 0xFF, w & 0xFF)]


def fixed_bytes(st):
    """W7-D part 13 (item 5): the MOSI bytes a command step's scenario fixes (A.5, A.6): the header (command byte and
    its fixed argument bytes) and, for WPROG / WCFG / XFER, the words; None for the pure reads (NOP, READ, RDBOOT and
    the param steps: their address and length are checked by host-data and step-frames above) and for the steps
    that name no command"""
    do = st["do"]
    if do == "hifclr":
        return [0x04, st["m"]]
    if do == "reccfg":
        return [0x05] + _w16([st["r0"], st["r1"]])
    if do in ("arm", "recclose"):
        return [0x06 if do == "arm" else 0x08]
    if do == "mark":
        return [0x07] + _w16([st["tag"]])
    if do == "wprog":
        return [0x10 + st["core"], st["pc"]] + _w16(st["words"])
    if do == "wcfg":
        return [0x20 + st["unit"], st["a"]] + _w16(st["words"])
    if do == "ctrl":
        return [0x30 + st["unit"], st["sub"]]
    if do == "wevt":
        return [0x40, st["set"], st["clr"]]
    if do == "wreg":
        return [0x50 + st["unit"], st["idx"]] + _w16([st["value"]])
    if do == "xfer":
        n_tx = st.get("n_tx", len(st["tx"]))
        return [cmd_byte(st), (st["n_rx"] << 4) | n_tx] + _w16(st["tx"])
    return None


def fixed_problem(want, f):
    """the first byte of a command frame that differs from the scenario's fixed bytes `want`, among the bytes the
    frame clocked and the chip consumed: the header always; WPROG / WCFG words when the header was accepted (ACK =
    NOT C); XFER TX words up to eff_tx = min(n_tx, CNT[3:0]) (CHANGES.md C2: bytes past the effective counts, optional
    trailing bytes and words of a refused frame are the host's)"""
    mb, sb = bits_bytes(f["mosi"]), bits_bytes(f["miso"])
    c = want[0]
    n = header_len(c) or 1
    if (0x10 <= c <= 0x12 or 0x20 <= c <= 0x23) and len(sb) >= 2 and sb[1] == (~c) & 0xFF:
        n = len(want)
    elif xfer_form(c) and len(sb) >= 2 and sb[1] is not None:
        n = 2 + 2 * min(want[1] & 0xF, sb[1] & 0xF)
    for k in range(min(len(mb), n, len(want))):
        if mb[k] != want[k]:
            return (f"command frame (from cycle {f['f']}) MOSI byte {k} = {hexb(mb[k])}, the scenario fixes "
                    f"{want[k]:02X} ({hexs(want[:n])[:40]})")
    return None


def frames_problem(st, r, fs, form, pdepth=256):
    """check step-frames of one step: the frames it clocked against what the scenario step names"""
    do = st["do"]
    res = r["result"] if form == "min" else r["class"]
    if do == "frame":
        b = bytes.fromhex(st["mosi"])
        want = "".join(f"{v:08b}" for v in b)[:st.get("cut", 8 * len(b))]
        n = sum(1 for f in fs if f["mosi"] == want)
        if n != 1:
            got = ", ".join(hexs(bits_bytes(f["mosi"])[:6]) + (f"+{len(f['mosi']) % 8}b" if len(f["mosi"]) % 8 else "")
                            for f in fs[:3]) or "no frame"
            cut = f" cut {st['cut']}" if "cut" in st else ""
            return f"`frame` step: {n} frames carry the scenario's MOSI {st['mosi'][:16]}{cut} (want 1; clocked {got})"
        cb = b[0] if b else None
        cf = [f for f in fs if bits_bytes(f["mosi"])[:1] == [cb]]
        if cb not in PURE_CMDS and len(cf) > 1:      # W7-D part 15 (F1, ambiguity D2): at most once, a cut frame counts
            return (f"`frame` step clocked its command byte {cb:02X} in {len(cf)} frames (want at most 1: the command "
                    f"is not a pure read; a frame cut after byte 0 clocked it, C6)")
        return None
    if do in NO_CMD:
        return None
    cb = cmd_byte(st)
    cf = [f for f in fs if bits_bytes(f["mosi"])[:1] == [cb]]
    if not cf and res in NEEDS_FRAME[form]:
        return f"result {res!r} for a {do} step that clocked no {cb:02X} frame (a result needs the chip's answer)"
    if cb not in PURE_CMDS and len(cf) > 1:
        return f"{do} step clocked its command {cb:02X} {len(cf)} times (the step asks for one; A.6)"
    want = fixed_bytes(st)
    if want is None:
        return None
    for f in cf:
        p = fixed_problem(want, f)
        if p:
            return f"{do} step: {p}"
    if not cf and res == "illegal":
        p = illegal_pos(want, pdepth)
        if p is None or p != r.get("pos"):
            return (f"`illegal` pos {r.get('pos')!r} without a {cb:02X} frame, but the scenario's bytes "
                    f"{hexs(want[:8])} are {'legal' if p is None else f'illegal at byte {p}'} (A.3.2; HOST-API-min 4 "
                    f"lets a host refuse only an argument Appendix A calls illegal)")
    return None


def host_checks(S, name, X):
    """W7-D part 11 (DISPATCH-11 items 2, 4, 5, 6): per-run checks of the host, both modes"""
    if "W" not in X:
        return
    p = pins_problems(X)
    if p:
        S.add("pins", f"run {name}: {p}")
    per = per_step(X) if X.get("aligned") else None
    if per is None:
        return
    for i, (st, r) in enumerate(zip(X["steps"], X["rep"]["steps"])):
        p = data_problem(st, r, per.get(i, []), X["form"])
        if p:
            S.add("host-data", f"run {name} step {i} ({st['do']}): {p}")
            break
    pdepth = 1 << ((X["regs"][0x3A] >> 4) & 0xF) if X.get("regs") else 256
    for i, (st, r) in enumerate(zip(X["steps"], X["rep"]["steps"])):
        p = frames_problem(st, r, per.get(i, []), X["form"], pdepth)
        if p:
            S.add("step-frames", f"run {name} step {i} ({st['do']}): {p}")
            break


# ---------------------------------------------------------------- frame mode
RENAME = {"accepted": "accepted", "refused": "refused", "illegal": "illegal", "done": "done", "cut": "partial"}
NO_CMD = {"reset", "idle", "wait", "poll_busy", "wait_not_busy", "poll_chain", "wait_chain_empty", "rdboot_tape",
          "read_boot_tape", "load"}
E2_STEPS = {"s12_xfer_snapshot": {7, 8, 9, 10, 11, 12}}      # pop count and RX data (W7-D11: was steps 7-14, all)
E2_CORE = {"s12_xfer_snapshot": (2, {14})}                    # core 2's registers: the READ of step 14, final regs
E3_STEPS = {"s16_boot_capture": {20, 21, 22, 23}, "s17_boot_rearm": {14, 16, 20}}
E4_STEPS = ("mark", "recclose", "arm", "wait_chain_empty", "poll_chain")   # results the recorder state decides
E4_RA = (0x40, 0x42, 0x43)                                    # HIF_ERR, REC_STAT, REC_WCNT
E5_STEPS = {"s06_prog_refused": {7}, "s18_reload": {1}}
E6_BLOCKS = {"s06_prog_refused": {0}, "s09_hif_err_bits": {0}, "s11_xfer_echo": {1}, "s12_xfer_snapshot": {2},
             "s16_boot_capture": {0}, "s19_ff_payload": {1}, "s20_status_bits": {0, 1, 2}}
E6_SCEN = set(E6_BLOCKS)


def common_step(r, st, form):
    """a step result in the min terms: (result, pos, data)"""
    if form == "min":
        d = r["data"]
        if st["do"] == "read_param" and isinstance(d, dict):
            d = {"param": d.get("param")}
        return r["result"], r["pos"], d
    do, d = st["do"], r["data"]
    res = RENAME.get(r["class"], r["class"])
    if d is not None:
        if do in ("read", "rdboot"):
            d = {"words": d}
        elif do == "param":
            d = {"param": d}
        elif do == "xfer" and isinstance(d, dict):
            d = {k: d.get(k) for k in ("eff_rx", "eff_tx", "rx")}
        elif do == "rdboot_tape" and isinstance(d, dict):
            d = {"rec_wcnt": d.get("wcnt"), "words": d.get("words")}
        elif do == "load" and isinstance(d, dict):
            d = {"hif_crc": d.get("crc"), "design_id": d.get("design_id"), "fifo_depth": d.get("fifo_depth"),
                 "pcw": d.get("pcw"), "crc_log": d.get("crc")}
        elif do in ("poll_busy", "poll_chain"):
            d = None
    return res, r["pos"], d


def cmd_byte(st):
    """the command byte (and READ RA for param) the step names, or None"""
    do = st["do"]
    m = {"nop": 0x01, "read": 0x02, "rdboot": 0x03, "hifclr": 0x04, "reccfg": 0x05, "arm": 0x06, "mark": 0x07,
         "recclose": 0x08, "wevt": 0x40, "param": 0x02, "read_param": 0x02}
    if do in m:
        return m[do]
    if do == "wprog":
        return 0x10 + st["core"]
    if do in ("wcfg", "ctrl", "wreg"):
        return {"wcfg": 0x20, "ctrl": 0x30, "wreg": 0x50}[do] + st["unit"]
    if do == "xfer":
        return 0x80 | (st["tt"] << 4) | (st["rr"] << 2)
    if do == "frame":
        return int(st["mosi"][:2], 16)
    return None


def cmd_view(f, pdepth):
    """the bytes of a command frame that the chip consumes or answers (CHANGES.md C2), host-chosen bytes left out"""
    mb, sb = bits_bytes(f["mosi"]), bits_bytes(f["miso"])
    if not mb:
        return {"bits": f["mosi"], "miso_bits": f["miso"]}
    c = mb[0]
    h = header_len(c) or 1
    p = illegal_pos(mb, pdepth)
    v = {"mosi_hdr": hexs(mb[:h]), "miso_hdr": hexs(sb[:max(h, 2)]),
         "nbits_cut": len(f["mosi"]) if len(f["mosi"]) % 8 else None}
    if p is not None:
        v["mosi_hdr"] = hexs(mb[:p + 1])
        v["miso_hdr"] = hexs(sb[:p + 2])
        return v
    if 0x10 <= c <= 0x12 or 0x20 <= c <= 0x23:
        v["words"] = hexs(mb[2:])
        v["miso_words"] = hexs(sb[2:])
    elif c in (0x02, 0x03):
        k = 3 if c == 0x02 else 4
        v["mosi_hdr"] = hexs(mb[:k - 1])
        v["miso_hdr"] = hexs(sb[:k])
        v["data"] = hexs(sb[k:])
    elif xfer_form(c) and len(mb) >= 2 and len(sb) >= 2 and sb[1] is not None:
        eff_rx, eff_tx = min(mb[1] >> 4, sb[1] >> 4), min(mb[1] & 0xF, sb[1] & 0xF)
        v["tx"] = hexs(mb[2:2 + 2 * eff_tx])
        v["rx"] = hexs(sb[2:2 + 2 * eff_rx])
    return v


def e1_kind(c):
    """W7-D part 13 (item 4): what E1 may exempt in a step whose command byte is c: "refusal" for the OP-issuing
    commands and ARM, which BUSY refuses for the whole frame (A.4 bit 6, A.3.3); "read" for READ, whose only
    BUSY-dependent value is CHIP_STAT[1] in the word copied at its launch (A.6.2, A.9); None for NOP, MARK, RECCFG,
    HIFCLR (never refused, A.6.1, A.6.12 isa:10532, A.6.10, A.6.9), whose only BUSY-dependent value is S.BUSY, which
    frame mode does not compare"""
    if c is None:
        return None
    if 0x10 <= c <= 0x12 or 0x20 <= c <= 0x23 or 0x30 <= c <= 0x33 or c == 0x40 or 0x50 <= c <= 0x53 \
            or xfer_form(c) or c == 0x06:
        return "refusal"
    return "read" if c == 0x02 else None


def chip_busy(f, kind):
    """the chip's own BUSY sample of a frame, from its pad bytes: S bit 6 (A.4: S is captured when host_if detects
    the CS_n fall, the sample that decides a refusal, A.3.3); for a READ of CHIP_STAT, bit 1 of word 0 (copied when
    its first bit is launched, A.6.2). None when the frame shows no sample"""
    mb, sb = bits_bytes(f["mosi"]), bits_bytes(f["miso"])
    if kind == "read":
        if len(mb) >= 2 and mb[1] == CHIP_STAT_RA and len(sb) >= 5 and None not in sb[3:5]:
            return bool(((sb[3] << 8) | sb[4]) & BUSY_BIT)
        return None
    if sb and sb[0] is not None and sb[0] & 0x80 and sb[0] != 0xFF:
        return bool(sb[0] & S_BUSY)
    return None


def when_met(cond, f, rst_rises, read=False, kind=None):
    """E1: does this frame meet the step's `when` condition? For a READ (read=True) the condition is taken when the
    first data word is copied, in the cycle its first bit is launched (isa:10295-10297): on the detection of the
    rising SCK edge of bit 23, counting the rising edges of the frame from 0 (edges[23], the last bit of byte 2, the
    turnaround byte; W7-D11 item 7, ambiguity C5 reading a). W7-D part 13 (item 6, ambiguity C8): the frame is in
    BUSY when that point is detected before release + 256 (release = the last rst_n rise at the pins) OR the chip's
    own sample (chip_busy) shows BUSY = 1: the chip's BUSY may outlast the pin count (its reset synchronizer,
    isa:10827), and a frame the chip itself took as BUSY is the frame the step asks for"""
    rel = max([c for c in rst_rises if c <= f["f"]], default=0)
    at, what = f["f"] + L_DETECT, f"CS_n fall at {f['f']} detected at {f['f'] + L_DETECT}"
    if read and len(f["edges"]) >= 24:
        at, what = f["edges"][23] + L_DETECT, f"READ word 0 copied at {f['edges'][23] + L_DETECT} (isa:10295-10297)"
    if at >= rel + SCRUB_CYCLES:
        own = chip_busy(f, kind)
        if not own:
            return False, (f"{what} >= release {rel} + {SCRUB_CYCLES}, and the chip's own sample shows "
                           f"{'BUSY = 0' if own is False else 'no BUSY'}")
    if cond == "busy_at_fall":
        if len(f["edges"]) < 8 or f["edges"][7] + L_DETECT < rel + SCRUB_CYCLES:
            return False, "byte 0 completes while BUSY"
    return True, ""


def e4_word_exempt(ra, x, y):
    """E4 (W7-D part 13 item 1, ambiguity C9): REC_STAT, REC_WCNT whole; HIF_ERR bits 2-4 only (A.10.1: PROG_REF and
    BUSY_REF are not recorder bits)"""
    if ra == 0x40:
        return not (x ^ y) & ~HIF_ERR_REC & 0xFFFF
    return ra in E4_RA


def core_word_exempt(ra, x, y):
    """E2 (core 2 of s12) and E6 (W7-D part 13 item 3): a core block word B+1..B+9, or CORE_STAT (B+0) differing in
    bits [1:0] only; PIDREG (B+10), the reserved B+11..B+15 (A.9) and CORE_STAT[4:2] are compared"""
    off = ra & 0xF
    if off == 0:
        return not (x ^ y) & ~CORE_RUN & 0xFFFF
    return 1 <= off <= 9


def carrier(st, fs):
    """W7-D part 15 (F1): the index in fs of the frame that carries the step's scenario bits, or None: a `frame` step,
    the first frame whose MOSI bits are the scenario's mosi (its first `cut` bits); any other step, the first frame
    whose command byte is the step's"""
    if st["do"] == "frame":
        want = "".join(f"{v:08b}" for v in bytes.fromhex(st["mosi"]))[:st.get("cut", 4 * len(st["mosi"]))]
        return next((k for k, f in enumerate(fs) if f["mosi"] == want), None)
    cb = cmd_byte(st)
    return next((k for k, f in enumerate(fs) if bits_bytes(f["mosi"])[:1] == [cb]), None)


def _own_ops(fs, st, drop_pops):
    """the OP sequence (type, addr, data) of a step's frames; drop_pops: without the pops (type 4) of the one frame
    that carries the step's scenario bits (E2; W7-D part 15: before, of every frame whose command byte was the step's,
    so a second XFER frame of the step, the retry of a cut `frame` step, hid its pops)"""
    k0 = carrier(st, fs) if drop_pops else None
    return [o[1:] for k, f in enumerate(fs) for o in f["ops"] if not (k == k0 and o[1] == "4")]


def _words(d):
    w = d.get("words") if isinstance(d, dict) else None
    return w if _int_list(w) else None


def _word_diffs(va, vb):
    """positions where two {"words": [...]} differ, or None when they are not two word lists of one length"""
    wa, wb = _words(va), _words(vb)
    if wa is None or wb is None or len(wa) != len(wb) or set(va) != {"words"} or set(vb) != {"words"}:
        return None
    return [j for j in range(len(wa)) if wa[j] != wb[j]]


def value_rule(sid, i, st, what, va, vb, ctx):
    """the exemption (E2-E5) that covers a difference of a step's result, pos or data, or (None, why not)"""
    if ctx["ovf_both"] and what in ("result", "pos") and st["do"] in E4_STEPS:
        return "E4", " [recorder state after STREAM OVERFLOW]"
    if what != "data":
        return None, ""
    dj = _word_diffs(va, vb)
    wa, wb = _words(va), _words(vb)
    if ctx["ovf_both"] and dj and st["do"] == "read":
        if all(e4_word_exempt((st["ra"] + j) % 256, wa[j], wb[j]) for j in dj):
            return "E4", " [recorder words after STREAM OVERFLOW]"
        if all((st["ra"] + j) % 256 in E4_RA for j in dj):
            return None, " [E4 covers HIF_ERR bits 2-4 only (A.10.1)]"
    if ctx.get("e2_step"):
        if isinstance(va, dict) and isinstance(vb, dict):
            ka = {k: v for k, v in va.items() if k not in ("eff_rx", "rx")}
            kb = {k: v for k, v in vb.items() if k not in ("eff_rx", "rx")}
            if ka == kb:
                return "E2", " [SLOWPUSH: RX count and words]"
        return None, " [E2 covers eff_rx and rx only]"
    if sid in E2_CORE and i in E2_CORE[sid][1] and dj and st["do"] == "read":
        c = E2_CORE[sid][0]
        if all(0x10 * c <= (st["ra"] + j) % 256 < 0x10 * c + 0x10 and
               core_word_exempt((st["ra"] + j) % 256, wa[j], wb[j]) for j in dj):
            return "E2", f" [SLOWPUSH: core {c}'s registers]"
        return None, f" [E2 covers core {c}'s registers B+1..B+9 and CORE_STAT[1:0] only]"
    if i in E3_STEPS.get(sid, ()):
        if isinstance(va, dict) and isinstance(vb, dict) and "rec_wcnt" in va and "rec_wcnt" in vb:
            fa, fb = boot_fields(_words(va) or []), boot_fields(_words(vb) or [])
            if fa[2] or fb[2]:
                return None, f" [E3: a tape does not decode: A {fa[2] or 'ok'}; B {fb[2] or 'ok'}]"
            if fa[0] != fb[0]:
                k = next((j for j in range(min(len(fa[0]), len(fb[0]))) if fa[0][j] != fb[0][j]),
                         min(len(fa[0]), len(fb[0])))
                return None, (f" [E3 covers cycle fields only: record {k} A={fa[0][k] if k < len(fa[0]) else 'none'} "
                              f"B={fb[0][k] if k < len(fb[0]) else 'none'}]")
            return "E3", " [BOOT tape: the records equal without their cycle fields]"
        if dj and st["do"] == "rdboot":
            cyc = ctx["cyc"]["A"] | ctx["cyc"]["B"]
            if all(st["a"] + j in cyc for j in dj):
                return "E3", " [BOOT tape cycle fields]"
            return None, " [E3 covers the tape's cycle fields only]"
        if dj and st["do"] == "read":
            if all((st["ra"] + j) % 256 == 0x43 for j in dj):
                return "E3", " [REC_WCNT]"
            return None, " [E3 covers REC_WCNT only]"
        return None, ""
    if i in E5_STEPS.get(sid, ()):
        wa, wb = _words(va), _words(vb)
        if wa and wb and len(wa) == len(wb) == 1 and wa[0] & ~3 == wb[0] & ~3 and wa[0] & 3 in (1, 2) \
                and wb[0] & 3 in (1, 2):
            return "E5", " [CORE_STAT[1:0] of a running core]"
        return None, " [E5 covers CORE_STAT[1:0] in {1, 2} only]"
    return None, ""


def frame_compare(S, sc, min_sc, a, b):
    sid = sc["id"]
    regs_ok = a["regs"] is not None and b["regs"] is not None
    ovf = {n: regs_ok and bool((X["regs"][0x42] >> 2) & 1) for n, X in (("A", a), ("B", b))}
    ovf_both = ovf["A"] and ovf["B"]
    if ovf_both:
        S.tim("E4", "run", "STREAM OVERFLOW in runs A and B (final REC_STAT.OVF = 1): the recorder values are exempt")
    elif ovf["A"] or ovf["B"]:
        S.lst("regs", f"STREAM OVERFLOW (final REC_STAT.OVF = 1) in run {'A' if ovf['A'] else 'B'} only: a one-sided "
              f"overflow exempts nothing (W7-D11)")
    # rst_n pulses before the host's end, each placed at the step of the next host frame (W7-D part 5 fix after the
    # first host-3 run: the frame count before a pulse depends on the host's frame split, the step does not)
    pulses = {}
    for name, X in (("A", a), ("B", b)):
        lows = [c for c, v in X["W"]["rst"] if v == "0" and c < X["hend"]]
        hf = X["rep"]["frames"] if X["rep"] is not None else []
        pf = [f for f in X["frames"] if f["f"] < X["hend"]]
        if len(hf) == len(pf):
            pulses[name] = [next((h["step"] for h, f in zip(hf, pf) if f["f"] > c), "end") for c in lows]
        else:
            pulses[name] = [None] * len(lows)
    if pulses["A"] != pulses["B"]:
        S.lst("pad", f"rst_n low pulses (before the host's end) at steps A={pulses['A']} B={pulses['B']} (the step of "
              f"the next host frame)")
    per = {"A": per_step(a), "B": per_step(b)}
    steps_of = {n: X["steps"] for n, X in (("A", a), ("B", b))}
    pdepth = {n: (1 << ((X["regs"][0x3A] >> 4) & 0xF)) if X["regs"] else 256 for n, X in (("A", a), ("B", b))}
    ctx = {"ovf_both": ovf_both, "cyc": {"A": set(), "B": set()}}
    for i in range(len(sc["steps"])):
        st = sc["steps"][i]
        stm = min_sc["steps"][i] if min_sc is not None and i < len(min_sc["steps"]) else st
        rule = None
        why = ""
        cond = min_sc["steps"][i].get("when") if min_sc is not None and i < len(min_sc["steps"]) else None
        scb = cmd_byte(stm)
        kind = e1_kind(scb)
        if cond and kind:              # W7-D part 13 item 4: NOP, MARK, RECCFG, HIFCLR are never exempt
            for name, X in (("A", a), ("B", b)):
                fs = (per[name] or {}).get(i, [])
                rises = [c for c, v in X["W"]["rst"] if v == "1"]
                cb = cmd_byte(steps_of[name][i])
                cf = [f for f in fs if bits_bytes(f["mosi"])[:1] == [cb]] or fs
                if cf:
                    ok, w = when_met(cond, cf[0], rises, read=bits_bytes(cf[0]["mosi"])[:1] == [0x02], kind=kind)
                    if not ok:
                        rule, why = "E1", f"run {name}: `{cond}` not met ({w})"
                        break
        elif cond and scb in E1_NONE:  # W7-D part 15 item 2 (E4 case 5, D3): name the miss; it exempts nothing
            for name, X in (("A", a), ("B", b)):
                fs = (per[name] or {}).get(i, [])
                cb = cmd_byte(steps_of[name][i])
                cf = [f for f in fs if bits_bytes(f["mosi"])[:1] == [cb]] or fs
                if cf:
                    ok, w = when_met(cond, cf[0], [c for c, v in X["W"]["rst"] if v == "1"], kind=None)
                    if not ok:
                        S.tim("E1", "steps", f"step {i} ({st['do']}): run {name}: `{cond}` not met ({w}); E1 covers "
                              f"nothing for command {scb:02X} (never refused; S.BUSY not compared): the step is compared")
        e2_step = i in E2_STEPS.get(sid, ()) and scb is not None and xfer_form(scb)
        ctx["e2_step"] = e2_step
        # step results
        ra = a["rep"]["steps"][i] if a["rep"] is not None else None
        rb = b["rep"]["steps"][i] if b["rep"] is not None else None
        for name, r in (("A", ra), ("B", rb)):
            if r is not None and steps_of[name][i]["do"] in ("read_boot_tape", "rdboot_tape") and \
                    isinstance(r["data"], dict) and _int_list(r["data"].get("words")):
                ctx["cyc"][name] = boot_fields(r["data"]["words"])[1]
        if ra is not None and rb is not None:
            xa = common_step(ra, steps_of["A"][i], a["form"])
            xb = common_step(rb, steps_of["B"][i], b["form"])
            if b["form"] == "min" and steps_of["B"][i]["do"] == "read_param" and isinstance(rb["data"], dict) \
                    and _is_int(rb["data"].get("param")):
                pw = rb["data"]["param"]
                if (rb["data"].get("fifo_depth"), rb["data"].get("pcw")) != (pw & 0xF, (pw >> 4) & 0xF):
                    S.lst("steps", f"step {i} (read_param): run B fifo_depth/pcw {rb['data'].get('fifo_depth')}/"
                          f"{rb['data'].get('pcw')} are not PARAM[3:0]/[7:4] of its param 0x{pw:04X}")
            for k, what in enumerate(("result", "pos", "data")):
                if xa[k] != xb[k]:
                    det = f"step {i} ({st['do']}) {what}: A={json.dumps(xa[k])[:160]} B={json.dumps(xb[k])[:160]}"
                    if rule and kind == "refusal":
                        r2, note = rule, f" [{why}]"
                    elif rule and what == "data" and stm["do"] == "read" and stm["ra"] % 256 == CHIP_STAT_RA \
                            and _word_diffs(xa[k], xb[k]) == [0] \
                            and not (_words(xa[k])[0] ^ _words(xb[k])[0]) & ~BUSY_BIT & 0xFFFF:
                        r2, note = rule, f" [CHIP_STAT[1] of word 0; {why}]"
                    elif rule:
                        r2, note = None, f" [E1 covers CHIP_STAT[1] of a READ's word 0 only; {why}]"
                    else:
                        r2, note = value_rule(sid, i, stm, what, xa[k], xb[k], ctx)
                    if r2:
                        S.tim(r2, "steps", det + note)
                    else:
                        S.lst("steps", det + note)
        if per["A"] is None or per["B"] is None:
            continue
        fa, fb = per["A"].get(i, []), per["B"].get(i, [])
        brule = rule or ("E2" if e2_step else None)
        # command frames
        if st["do"] not in NO_CMD:
            cb = cmd_byte(st)
            ca = [f for f in fa if bits_bytes(f["mosi"])[:1] == [cb]]
            cbf = [f for f in fb if bits_bytes(f["mosi"])[:1] == [cb]]
            if st["do"] in ("param", "read_param"):
                ca = [f for f in ca if bits_bytes(f["mosi"])[1:2] == [0x3A]]
                cbf = [f for f in cbf if bits_bytes(f["mosi"])[1:2] == [0x3A]]
            if len(ca) != len(cbf):
                det = f"step {i} ({st['do']}): {len(ca)} command frames (C {cb:02X}) in A, {len(cbf)} in B"
                S.byt(i, brule, det)
            else:
                for j, (x, y) in enumerate(zip(ca, cbf)):
                    vx, vy = cmd_view(x, pdepth["A"]), cmd_view(y, pdepth["B"])
                    if vx != vy:
                        det = f"step {i} ({st['do']}) command frame {j}: A={json.dumps(vx)[:200]} B={json.dumps(vy)[:200]}"
                        S.byt(i, brule, det)
        # OPs of the step (never exempt, W7-D11, except the refusals of E1 and, W7-D13, the pops of the step's own
        # XFER frames under E2)
        oa = [o[1:] for f in fa for o in f["ops"]]
        ob = [o[1:] for f in fb for o in f["ops"]]
        if oa != ob:
            k = next((j for j in range(min(len(oa), len(ob))) if oa[j] != ob[j]), min(len(oa), len(ob)))
            det = (f"step {i} ({st['do']}) OP {k}: A={oa[k] if k < len(oa) else 'none'} B={ob[k] if k < len(ob) else 'none'}"
                   f" (count A={len(oa)} B={len(ob)}; type, addr, data)")
            if rule and kind == "refusal":
                S.tim(rule, "ops", det)
            elif e2_step and _own_ops(fa, steps_of["A"][i], True) == _own_ops(fb, steps_of["B"][i], True):
                S.tim("E2", "ops", det + " (the pop count of the step's own XFER frame only)")
            elif st["do"] == "load" and sorted(oa) == sorted(ob):
                S.lst("ops", det + " (same OPs, another order)")
            else:
                S.lst("ops", det)
    # final registers
    if regs_ok:
        ex = {}
        for c in E6_BLOCKS.get(sid, ()):
            for k in range(0x10 * c, 0x10 * c + 0x10):
                ex[k] = "E6"
        if sid in E2_CORE:
            c = E2_CORE[sid][0]
            for k in range(0x10 * c, 0x10 * c + 0x10):
                ex.setdefault(k, "E2")
        if sid in E3_STEPS:
            ex[0x43] = "E3"
        if ovf_both:
            for k in E4_RA:
                ex.setdefault(k, "E4")
        for k in range(DUMP_N):
            x, y = a["regs"][k], b["regs"][k]
            if x != y:
                det = f"final RA 0x{k:02X}: A=0x{x:04X} B=0x{y:04X}"
                r = ex.get(k)
                if r in ("E6", "E2") and not core_word_exempt(k, x, y):
                    r, det = None, det + " [E2/E6 cover B+1..B+9 and CORE_STAT[1:0] only (A.9)]"
                elif r == "E4" and not e4_word_exempt(k, x, y):
                    r, det = None, det + " [E4 covers HIF_ERR bits 2-4 only (A.10.1)]"
                if r:
                    S.tim(r, "regs", det)
                else:
                    S.lst("regs", det)


# ---------------------------------------------------------------- oracles of one run
def idle_problems(X):
    W = X["W"]
    out = []
    rel = 0
    if not W["has_m"]:
        return ["the probe has no MISO (M) records: a bench without the W7-D5 probe"]
    if (0, "1") not in W["rst"]:
        out.append("no rst_n release event at the scenario's release cycle")
    lows, low = [], None
    for c, v in W["rst"]:
        if v == "0":
            low = c
        elif low is not None:
            lows.append((low, c))
            low = None
    if low is not None:
        lows.append((low, 10 ** 12))

    def in_reset(c):
        return any(lo <= c < hi for lo, hi in lows)
    for f in X["frames"]:
        if in_reset(f["f"]) or any(in_reset(e) for e in f["edges"]):
            out.append(f"a frame (CS_n fall at {f['f']}) while rst_n is low")
            break
    for c in W["k"]:
        out.append(f"rising SCK edge at cycle {c} while CS_n is high (A.2.1 isa:10061: O7 entry)")
        break
    ms = W["miso"]

    def level(c):
        v = W["miso_before"][1] if W["miso_before"] else None
        for mc, mv in ms:
            if mc <= c:
                v = mv
            else:
                break
        return v
    fr = X["frames"]
    spans = [(rel, fr[0]["f"] if fr else 10 ** 12, "the reset release")]
    for k, f in enumerate(fr):
        if f["r"] is None:
            continue
        if not any(mc == f["r"] for mc, _ in ms):
            out.append(f"no MISO record at the CS_n rise of cycle {f['r']}")
        nxt = fr[k + 1]["f"] if k + 1 < len(fr) else 10 ** 12
        spans.append((f["r"] + MISO_SETTLE, nxt, f"the CS_n rise at {f['r']}"))
    for s0, s1, what in spans:
        if s0 >= s1:
            continue
        v = level(s0)
        bad = s0 if v != "0" else next((mc for mc, mv in ms if s0 < mc < s1 and mv != "0"), None)
        if bad is not None:
            out.append(f"MISO {level(bad)!s} at cycle {bad} while CS_n is high ({MISO_SETTLE} cycles after {what} on; "
                       f"A.2.1 isa:10056, H1 isa:10146)")
            break
    return out


def tape_problems(X, pdepth):
    """review F3: the BOOT tapes read back against the probe"""
    out = []
    events = [("f", f["f"], f) for f in X["frames"]] + [("s", c, None) for c, v in X["W"]["rst"] if v == "0"]
    events.sort(key=lambda e: (e[1], 0 if e[0] == "s" else 1))
    all_ops = [o for f in X["frames"] for o in f["ops"]]
    armed = closed = None

    def finish(t):
        if t is None or not t["words"]:
            return
        n = 0
        words = []
        while n in t["words"]:
            words.append(t["words"][n])
            n += 1
        recs, prob = decode_boot(words)
        if prob:
            out.append(f"BOOT tape armed at cycle {t['b']}: {prob}")
            return
        got = [r for r in recs if r[0] in ("op", "mark", "end")]
        want = sorted(t["recs"], key=lambda r: r[1]) + [("end", t["end"])]
        if got != want:
            k = next((j for j in range(min(len(got), len(want))) if got[j] != want[j]), min(len(got), len(want)))
            out.append(f"BOOT tape armed at cycle {t['b']}: record {k} tape={got[k] if k < len(got) else 'none'} "
                       f"probe={want[k] if k < len(want) else 'none'} (records tape={len(got)} probe={len(want)}; "
                       f"cycles from b)")
    for kind, c, f in events:
        if kind == "s":
            finish(closed)
            armed = closed = None
            continue
        mb, sb = bits_bytes(f["mosi"]), bits_bytes(f["miso"])
        if len(mb) < 1 or len(sb) < 2:
            continue
        e = f["edges"]
        if mb[0] == 0x06 and sb[1] == 0xF9 and len(e) >= 8:
            finish(closed)
            closed = None
            b = e[7] + L_DETECT
            armed = {"b": b, "recs": [], "words": {}}
        elif armed and mb[0] == 0x07 and sb[1] == 0xF8 and len(mb) >= 3 and len(e) >= 24:
            armed["recs"].append(("mark", e[23] + L_DETECT - armed["b"], (mb[1] << 8) | mb[2]))
        elif armed and mb[0] == 0x08 and sb[1] == 0xF7 and len(e) >= 8:
            end = e[7] + L_DETECT
            for o in all_ops:
                if armed["b"] <= o[0] < end:
                    t = int(o[1]) if o[1].isdigit() else -1
                    try:
                        armed["recs"].append(("op", o[0] - armed["b"], t, int(o[2], 16), int(o[3], 16)))
                    except ValueError:
                        armed["recs"].append(("op", o[0] - armed["b"], t, o[2], o[3]))
            armed["end"] = end - armed["b"]
            closed, armed = armed, None
        elif closed and mb[0] == 0x03 and len(mb) >= 3 and sb[1:4] == [0xFC, 0x5A, 0x5A]:
            a0 = (mb[1] << 8) | mb[2]
            for j in range((len(sb) - 4) // 2):
                w = (sb[4 + 2 * j] << 8) | sb[5 + 2 * j]
                if closed["words"].get(a0 + j, w) != w:
                    out.append(f"RDBOOT reads of SRAM word {a0 + j} differ (H3: repeated reads are identical)")
                closed["words"][a0 + j] = w
    finish(closed)
    return out


def oracle(S, name, sc, X):
    if X["rep"] is not None and X.get("form", "full") == "full":
        for r, st in zip(X["rep"]["steps"], sc["steps"]):
            bad = None
            if "expect" in st and r["class"] != st["expect"]:
                bad = f"class {r['class']!r}, want {st['expect']!r}"
            elif "expect_pos" in st and r["pos"] != st["expect_pos"]:
                bad = f"pos {r['pos']!r}, want {st['expect_pos']}"
            elif "expect_s" in st and not (_is_int(r["s"]) and r["s"] & st["expect_s"]["mask"] == st["expect_s"]["value"]):
                bad = f"S {r['s']!r}, want S & {st['expect_s']['mask']:02X} = {st['expect_s']['value']:02X}"
            elif "expect_data" in st and not match(st["expect_data"], r["data"]):
                bad = f"data {json.dumps(r['data'])[:160]}, want {json.dumps(st['expect_data'])[:160]}"
            if bad:
                S.add("expect", f"run {name} step {r['step']} ({st['do']}{', ' + st['note'][:60] if st.get('note') else ''}): {bad}")
                break
    for p in idle_problems(X) if "W" in X else ():
        S.add("idle", f"run {name}: {p}")
    if X["regs"] is None:
        return
    pdepth = 1 << ((X["regs"][0x3A] >> 4) & 0xF)
    if X["pre"]:
        S.add("op-image", f"run {name}: OP {X['pre'][0]} before the first frame of the scenario")
    for k, f in enumerate(X["frames"]):
        mb, sb = bits_bytes(f["mosi"]), bits_bytes(f["miso"])
        if None in mb:
            S.add("op-image", f"run {name} pad frame {k}: MOSI not 0/1 at the pads")
            continue
        tw = timed_ops(mb, len(f["mosi"]), sb, pdepth)
        want = None if tw is None else [x[:3] for x in tw]
        got = [(int(t) if t.isdigit() else t, int(a, 16) if all(ch in "0123456789abcdef" for ch in a) else a,
                int(d, 16) if all(ch in "0123456789abcdef" for ch in d) else d) for _, t, a, d in f["ops"]]
        if want is not None and got != want:
            S.add("op-image", f"run {name} pad frame {k} (from cycle {f['f']}, MOSI {hexs(mb[:6])}..."
                  f" MISO {hexs(sb[:3])}...): OPs {got[:4]}{'...' if len(got) > 4 else ''} "
                  f"(n={len(got)}), A.6/A.8 image {want[:4]}{'...' if len(want) > 4 else ''} (n={len(want)})")
        elif want and "edges" in f:
            for o, (t, a, d, bit, extra) in zip(f["ops"], tw):
                if bit >= len(f["edges"]):
                    continue
                k_ = o[0] - f["edges"][bit]
                if k_ != L_DETECT + extra:
                    S.add("issue", f"run {name} pad frame {k} (from cycle {f['f']}, MOSI {hexs(mb[:4])}...): OP "
                          f"({t}, {a:03x}, {d:04x}) at cycle {o[0]}, {k_} cycles after the pad SCK edge of bit {bit} "
                          f"(cycle {f['edges'][bit]}); A.8 issue cycles want {L_DETECT + extra}")
                    break
        p = response_problem(mb, sb, pdepth)
        if p:
            S.add("response", f"run {name} pad frame {k} (from cycle {f['f']}, MOSI {hexs(mb[:6])}): {p}")
        prev = None
        for o in f["ops"]:
            if prev is not None and o[0] <= prev[0]:
                S.add("order", f"run {name} pad frame {k}: OP cycles not increasing ({prev[0]}, {o[0]})")
            if prev is not None and prev[1] == "3" and o[1] == "4" and o[0] - prev[0] != 4:
                S.add("order", f"run {name} pad frame {k}: pop at cycle {o[0]}, {o[0] - prev[0]} cycles after the "
                      f"push at {prev[0]}; A.6.8 wants 4")
            prev = o
    for p in tape_problems(X, pdepth) if "W" in X and all("edges" in f for f in X["frames"]) else ():
        S.add("tape", f"run {name}: {p}")


ORDER = ("run", "status", "report", "dump", "pad", "host-pad", "frames", "steps", "ops", "regs",
         "pins", "host-data", "step-frames", "expect", "op-image", "response", "order", "issue", "idle", "tape")
DIFF = {"pad", "host-pad", "frames", "steps", "ops", "regs"}
ORACLE = {"expect", "op-image", "response", "order", "issue", "idle", "tape"}


def main(argv):
    args = argv[1:]
    only = jout = md = mdmin = ident = None
    two_chips = False
    mode = "exact"
    pos = []
    usage = ("usage: host2diff.py --scenarios SCENARIOS.md RUN_A RUN_B [--mode exact|frame] "
             "[--scenarios-min SCENARIOS-min.md] [--identity HOST.py] [--two-chips] [--only ID,...] [--json OUT]")
    while args:
        a = args.pop(0)
        if a == "--scenarios" and args:
            md = args.pop(0)
        elif a == "--scenarios-min" and args:
            mdmin = args.pop(0)
        elif a == "--mode" and args:
            mode = args.pop(0)
        elif a == "--two-chips":
            two_chips = True
        elif a == "--identity" and args:
            ident = args.pop(0)
        elif a == "--only" and args:
            only = [x for x in args.pop(0).split(",") if x]
        elif a == "--json" and args:
            jout = args.pop(0)
        elif a.startswith("--"):
            print(f"{usage} (unknown {a})")
            return 2
        else:
            pos.append(a)
    if md is None or len(pos) != 2 or mode not in ("exact", "frame"):
        print(usage)
        return 2
    try:
        scens = scen.load(md)
        lists = {"full": _sha_file(md), "min": None}
        mins = {}
        if mdmin:
            mins = {s["id"]: s for s in scen.load_min(mdmin)}
            lists["min"] = _sha_file(mdmin)
        if ident and not os.path.isfile(ident):
            raise OSError(f"--identity {ident}: no such file")
    except (OSError, scen.ScenarioError) as e:
        print(f"H2DIFF usage: {e}")
        return 2
    for sid, m in mins.items():
        full = next((s for s in scens if s["id"] == sid), None)
        if full is None or len(full["steps"]) != len(m["steps"]):
            print(f"H2DIFF usage: SCENARIOS-min scenario {sid} has no counterpart with the same step count")
            return 2
    if only:
        unknown = set(only) - {s["id"] for s in scens}
        if unknown:
            print(f"H2DIFF usage: --only names unknown scenarios {sorted(unknown)}")
            return 2
        scens = [s for s in scens if s["id"] in only]
    runs = []
    for name, d in zip(("A", "B"), pos):
        X = {"name": name, "dir": d, "rec": None, "ev": None, "err": None}
        try:
            X["rec"], X["ev"] = load_run(d)
        except BadRun as e:
            X["err"] = str(e)
        except OSError as e:
            X["err"] = f"unreadable: {e}"
        runs.append(X)
    if mins and any(X["rec"] and X["rec"]["meta"].get("scenario_list") == "min" for X in runs):
        for s in scens:
            if s["id"] not in mins:
                print(f"H2DIFF-SKIP scenario={s['id']} (a run was given SCENARIOS-min, which has no such scenario)")
        scens = [s for s in scens if s["id"] in mins]
    green = red = dred = ored = nl = nt = nb = 0
    first = None
    allj = []
    for sc in scens:
        S = compare(sc, runs[0], runs[1], lists, mode, ident, mins.get(sc["id"]), two_chips)
        items = sorted(S.items, key=lambda it: ORDER.index(it[0]))
        for c, d in items:
            print(f"H2DIFF-ITEM scenario={sc['id']} check={c} {d}")
        for c, d in S.listed:
            print(f"H2DIFF-LIST scenario={sc['id']} check={c} {d}")
        for rule, c, d in S.timing:
            print(f"H2DIFF-TIMING scenario={sc['id']} rule={rule} check={c} {d}")
        for i, rule, d in S.bytes:
            print(f"H2DIFF-BYTES scenario={sc['id']} step={i}" + (f" rule={rule}" if rule else "") + f" {d}")
        nd = sum(1 for c, _ in items if c in DIFF)
        no = sum(1 for c, _ in items if c in ORACLE)
        nl += len(S.listed)
        nt += len(S.timing)
        nb += len(S.bytes)
        extra = f" listed={len(S.listed)} timing={len(S.timing)} bytes={len(S.bytes)}" if mode == "frame" else ""
        if items:
            red += 1
            dred += 1 if nd or any(c not in ORACLE for c, _ in items) else 0
            ored += 1 if no else 0
            first = first or f"{sc['id']}/{items[0][0]}"
            print(f"H2DIFF scenario={sc['id']} verdict=red first={items[0][0]} diff={nd} oracle={no}{extra}")
        elif S.listed:
            print(f"H2DIFF scenario={sc['id']} verdict=listed{extra}")
        else:
            green += 1
            print(f"H2DIFF scenario={sc['id']} verdict=green{extra}")
        allj.append({"id": sc["id"], "items": [{"check": c, "detail": d} for c, d in items],
                     "listed": [{"check": c, "detail": d} for c, d in S.listed],
                     "timing": [{"rule": r, "check": c, "detail": d} for r, c, d in S.timing],
                     "bytes": [{"step": i, "rule": r, "detail": d} for i, r, d in S.bytes]})
    v = "RED" if red else ("LISTED" if nl else "GREEN")
    print(f"H2DIFF SUMMARY scenarios={len(scens)} green={green} red={red} diff_red={dred} oracle_red={ored} "
          f"listed={nl} timing={nt} bytes={nb} verdict={v}" + (f" first={first}" if first else ""))
    if jout:
        with open(jout, "w") as f:
            json.dump(allj, f, indent=1)
    return 1 if red else (3 if nl else 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv))

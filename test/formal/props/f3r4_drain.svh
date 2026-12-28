// W7-F3 round 4 (role 壬; docs/plans/w7-f3/ROUND4.md item 1, EFFORT.txt item 21): covers of the drain starts
// F3R4_DRAIN62 and F3R4_DRAIN40 (jobs_w7f3.py; host of test/formal/f3_h3drain_tb.v, built by test/formal/f3_pinrun.py).
// No assertion and no assumption here: the property is H3 (props/h3.svh) on the monitor props/hif_mon.svh, included first.
// Start: 3 cycles before the detection of bit 24 (byte 3, bit 0) of the RDBOOT frame A = 0, the cycle in which host_if
// launches the first record-SRAM read of an accepted RDBOOT (rdb_req, hif_mon.svh hm_rdbreq). TOG 62: the BOOT tape
// overflows 4 cycles before d_0, so in d_0 REC_STAT.STATE = 3 and the closing words are still being written
// (CHAIN_EMPTY = 0): S82 refuses (run w7f3-r2d: the pin d014f5f1 accepted). TOG 40: the chain is drained before d_0.
// The start covers read the recorder state and the cores' HALTED (so the cover job's model holds recorder, host_if and
// core state for the v1:260 load comparison, as the F3_* start covers since 4bd5fccb).

`ifdef COVER_JOB
`ifdef INIT_F3R4_DRAIN62
always @(*) cover ($initstate && hm_low && hm_cmdv && hm_cmd == 8'h03 && hm_nb == 3'd3 && hm_halted == 3'b111 && \u_recorder$rec_state_q == 2'd3);  // @COVER-F3R4_DRAIN62
`ifdef F3_PIN_D014F5F1
// the old pin accepts in d_0 and issues the read request that S82 forbids (the red of ROUND4 item 1)
always @(*) cover (hm_rdbreq && hm_cmdv && hm_cmd == 8'h03 && !hm_rdacc);  // @COVER-F3R4_RQ
`else
// current pin (4d5de8f5 since round 5): refused, and no read request in the cycle the old pin issued it
always @(*) cover (hm_rise && hm_bit == 3'd0 && hm_nb == 3'd3 && hm_cmd == 8'h03 && \u_host_if$hif_ref && !hm_rdbreq);  // @COVER-F3R4_REF
`endif
`endif
`ifdef INIT_F3R4_DRAIN40
always @(*) cover ($initstate && hm_low && hm_cmdv && hm_cmd == 8'h03 && hm_nb == 3'd3 && hm_halted == 3'b111 && \u_recorder$rec_state_q == 2'd3);  // @COVER-F3R4_DRAIN40
always @(*) cover (hm_rdbreq && hm_cmdv && hm_cmd == 8'h03 && hm_rdacc);  // @COVER-F3R4_ACC
`endif
`endif

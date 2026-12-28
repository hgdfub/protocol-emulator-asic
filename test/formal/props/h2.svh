// H2 binding (W7-F3, role 壬). Statement: test/formal/props/h2.md (committed before this binding, 8eb84a22). Needs
// props/hif_mon.svh included first: the frame decoder with the illegal-byte terms of hif_terms.md (hm_ill_now,
// hm_ill), the action terms (hm_act_now: an OP issued or a local-action strobe; hm_wr_prev: a write in the previous
// cycle to a host_if register outside the frame state and the pin-only registers) and the frame monitor bit hm_m_act.
// The classification of every host_if flip-flop (part of H2) is test/formal/hif_classify.py (not a job).
// Tags: @H2-MON, @H2-AFTER; covers @COVER-<start>, @COVER-H2_<event>.

reg h2_q;  // c was one of d ... e of a frame carrying an illegal byte: the write check of c is made in c+1 (T-R7)
always @(posedge clk or negedge hm_rs) if (!hm_rs) h2_q <= 1'b0; else h2_q <= hm_ill_eff;

`ifdef FORMAL
// (MON) the monitor bit (cleared at f, set by an action in f ... d-1) is 0 when the first illegal byte completes
always @(*) if (hm_ill_now && !hm_ill) assert (!hm_m_act_eff);  // @H2-MON
// (AFTER) no action in d ... e
always @(*) if (hm_ill_eff) assert (!hm_act_now);  // @H2-AFTER
always @(*) if (h2_q) assert (!hm_wr_prev);        // @H2-AFTER

`ifdef COVER_JOB
// named after-load starts (test/formal/jobs_w7f3.py SCRIPT_H2, SCRIPT_REC) and the antecedents reached from them
`ifdef INIT_F3_H2RC
// RECCFG with PAIR_A = PAIR_B (SCRIPT_H2 frame 6) before byte 4 completes
always @(*) cover ($initstate && hm_low && hm_cmd == 8'h05 && hm_nb == 3'd4 && !hm_ill && hm_halted == 3'b111);  // @COVER-F3_H2RC
always @(*) cover (hm_ill_now && !hm_ill && hm_nb == 3'd4);                             // @COVER-H2_RC
always @(*) cover (hm_end && hm_ill);                                                   // @COVER-H2_END
`endif
`ifdef INIT_F3_H2WC
// WCFG chip a = 0x40 (SCRIPT_H2 frame 7) before byte 1 completes
always @(*) cover ($initstate && hm_low && hm_cmd == 8'h23 && hm_nb == 3'd1 && !hm_ill && hm_halted == 3'b111);  // @COVER-F3_H2WC
always @(*) cover (hm_ill_now && !hm_ill && hm_nb == 3'd1);                             // @COVER-H2_WC
`endif
`ifdef INIT_F3_H2WC3
// the same frame before byte 3 completes: the A.11-path event of h2.md (D-A11), not BUSY
always @(*) cover ($initstate && hm_low && hm_cmd == 8'h23 && hm_nb == 3'd3 && hm_ill && !hm_busy && hm_halted == 3'b111);  // @COVER-F3_H2WC3
always @(*) cover (hm_bdone && hm_nb == 3'd3 && hm_ill && hm_cmd == 8'h23 && !hm_busy);             // @COVER-H2_A11
`endif
`ifdef INIT_F3_ARM
// ARM (SCRIPT_REC frame 6) before byte 0 completes, the STREAM tape closed: D-ARM of h2.md reached from this start
always @(*) cover ($initstate && hm_low && hm_nb == 3'd0 && \u_recorder$rec_state_q == 2'd2);  // @COVER-F3_ARM
always @(*) cover (\u_recorder$rec_state_q == 2'd1);                                         // @COVER-H2_ARM
`endif
`ifdef INIT_F3_H2POP
// D-POP of h2.md reached from this start (round 2, S2): the XFER pop OP of the word core 0's firmware pushed
always @(*) cover (hm_opv && hm_opt == 3'd4);                                                // @COVER-H2_POP
`endif
`ifdef INIT_RESET
`ifdef H2_DEEP
// the required-depth covers (h2.md Method; depth 817 from RESET)
always @(*) cover (hm_opv && hm_opt == 3'd4);                                        // @COVER-H2_POP
always @(*) cover (\u_recorder$rec_state_q == 2'd1);                                 // @COVER-H2_ARM
always @(*) cover (hm_bdone && hm_nb == 3'd3 && hm_ill && hm_cmd == 8'h23 && !hm_busy);  // @COVER-H2_A11
`endif
`endif
`endif
`endif

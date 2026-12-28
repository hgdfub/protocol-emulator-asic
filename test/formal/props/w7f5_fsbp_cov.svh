// F-SELF-b on the product view, the covers (W7-F5B, role 壬; DISPATCH-B item 4): included after props/w7f5_fsbp.svh
// and props/w7f5_fsb_mon.svh (the job's props list, in that order), because they read the monitor's names. The start
// cover, the premise's pairing cover @COVER-SPACING (for this binding: a model event under the premise; the program
// fixes the spacing, so the isolation view's exact-spacing cover is off under FSBP) and the rows the minimum examples
// use, reached in the setup of the BMC (W定5 (c)).
`ifdef FORMAL
`ifdef COVER_JOB
always @(*) cover ($initstate && f5p_mode && f5p_sha == 5'b00001 && f5p_el == 16'h0104 && f5p_insel == 4'd5 && f5p_od == 4'd0);  // @COVER-POSTLOAD_F5B
always @(*) cover (ph == 2'd2 && f5p_setup);  // @COVER-FSBP_SETUP (the setup holds after u)
always @(*) cover (ph == 2'd1);  // @COVER-FSBP_U (checking starts)
always @(*) cover (ph == 2'd2 && sp_valid && ev_now);  // @COVER-SPACING (a model event under the premise)
always @(*) cover (cv_acc_edge);  // @COVER-FSBP_ACC_EDGE
always @(*) cover (cv_acc_claim);  // @COVER-FSBP_ACC_CLAIM (the claim-window plant's case)
always @(*) cover (cv_late_edge);  // @COVER-FSBP_LATE_EDGE (the W1 plant's case)
always @(*) cover (cv_claim_exp);  // @COVER-FSBP_CLAIM_EXP (the claim-expiry plant's case)
always @(*) cover (rep_now);  // @COVER-FSBP_REPORT
always @(*) cover (v_seen && vio);  // @COVER-FSBP_LATER_VIOLATION
`endif
`endif

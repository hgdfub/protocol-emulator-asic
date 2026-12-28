// P5 binding (W7-F3, role 壬). Statement: test/formal/props/p5.md (committed before this binding, 8eb84a22). Needs
// props/hif_mon.svh included first (the jobs list it first). Bound names beyond hif_mon.svh:
//   \u_host_if$hif_err [0], [1]   HIF_ERR.PROG_REF, HIF_ERR.BUSY_REF (isa A.10.1 bits 0 and 1)
// Tags: @P5-A, @P5-B1, @P5-B2, @P5-C (p5.md clauses); covers @COVER-<start> and @COVER-P5_<event>.
// Checks one or two cycles after their trigger are held by registers reset with rst_sync: a check whose cycle has
// rst_sync asserted is not made (reading T-R7 of hif_terms.md).

// (B), (C): the frame is a P5 frame from its d_0 on (the decision cycle included)
wire p5_eff = hm_frame && !hm_fall && (hm_p5f || hm_p5now);
reg  p5_cq, p5_d1q, p5_d1busy;
always @(posedge clk or negedge hm_rs)
  if (!hm_rs) begin p5_cq <= 1'b0; p5_d1q <= 1'b0; p5_d1busy <= 1'b0; end
  else begin
    p5_cq <= p5_eff;                                   // c in d_0 ... e: HIF_CRC(c+1) is checked in c+1
    p5_d1q <= hm_bdone && hm_nb == 3'd1 && hm_p5f;     // d_1 of a P5 frame: HIF_ERR is checked in d_1 + 1
    p5_d1busy <= hm_busy;
  end

`ifdef FORMAL
// (A) every write-program OP targets core 0-2, HALTED in its issue cycle (reading R3)
always @(*) if (hm_opv && hm_opt == 3'd0) assert (hm_opa[9:8] != 2'd3 && hm_hn(hm_halted, hm_opa[9:8]));  // @P5-A
// (B1) no OP in f ... d_0 - 1 (monitor bit, read in d_0) and none in d_0 ... e
always @(*) if (hm_p5now) assert (!hm_m_op);  // @P5-B1
always @(*) if (p5_eff) assert (!hm_opv);     // @P5-B1
// (B2) PROG_REF (not BUSY) or BUSY_REF (BUSY) in d_1 + 1 (reading R2)
always @(*) if (p5_d1q) assert (p5_d1busy ? \u_host_if$hif_err [1] : \u_host_if$hif_err [0]);  // @P5-B2
// (C) HIF_CRC unchanged over f ... e: changes in f ... d_0 - 1 seen in d_0; changes in d_0 ... e seen one cycle later
always @(*) if (hm_p5now) assert (!hm_m_crc_eff);  // @P5-C
always @(*) if (p5_cq) assert (!hm_crc_prev);      // @P5-C

`ifdef COVER_JOB
// named after-load starts (test/formal/jobs_w7f3.py SCRIPT_P5) and the antecedents reached from them
`ifdef INIT_F3_P5ACC
// frame 0 (WPROG core 0, accepted), before its first word completes: core 0 HALTED, header done
always @(*) cover ($initstate && hm_low && hm_cmdv && hm_cmd == 8'h10 && hm_halted[0] && !hm_p5f);  // @COVER-F3_P5ACC
always @(*) cover (hm_opv && hm_opt == 3'd0);                                                         // @COVER-P5_A
`endif
`ifdef INIT_F3_P5D0
// frame 2 (WPROG core 0 while core 0 runs), before byte 0 completes
always @(*) cover ($initstate && hm_low && !hm_cmdv && !hm_halted[0]);  // @COVER-F3_P5D0
always @(*) cover (hm_p5now);                                         // @COVER-P5_B
`endif
`ifdef INIT_F3_P5D1
always @(*) cover ($initstate && hm_low && hm_p5f && hm_nb == 3'd1 && !hm_busy);  // @COVER-F3_P5D1
always @(*) cover (p5_d1q && !p5_d1busy);                                       // @COVER-P5_B2
`endif
`ifdef INIT_F3_P5D3
always @(*) cover ($initstate && hm_low && hm_p5f && hm_nb == 3'd3);  // @COVER-F3_P5D3
// the deepest event of the approved depth (p5.md Method) reached from this start: byte 3 of a P5 frame completes
always @(*) cover (hm_bdone && hm_nb == 3'd3 && hm_p5f);              // @COVER-P5_DEEP
`endif
`ifdef INIT_RESET
`ifdef P5_DEEP
// the required-depth cover (p5.md Method; depth 941 from RESET, depths-draft §5)
always @(*) cover (hm_bdone && hm_nb == 3'd3 && hm_p5f);  // @COVER-P5_DEEP
`endif
`endif
`endif
`endif

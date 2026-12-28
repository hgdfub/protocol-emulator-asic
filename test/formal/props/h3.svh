// H3 binding (W7-F3, role 壬). Statement: test/formal/props/h3.md (8ed4573d, committed before this binding). Needs
// props/hif_mon.svh included first. Bound names beyond hif_mon.svh:
//   hm_rdbreq (_7699 of 4d5de8f5)  host_if's record-SRAM read request (reading R3; see hif_mon.svh)
//   \u_recorder$rec_wen             the record SRAM's write enable (hw/rtl/recorder.ml "rec_wen")
//   \u_recorder$rec_state_q         REC_STAT.STATE (acceptance of RDBOOT via hm_rdnow: STATE = 3 and CHAIN_EMPTY = 1 in d_0,
//                                   S82; CHAIN_EMPTY from rec_close_left and rec_q, see hif_mon.svh hm_ce3)
// Tags: @H3-NOACT, @H3-REC; covers @COVER-<start>, @COVER-H3_<event>.

// the frame is a read frame (C = 0x01, 0x02, 0x03) from its d_0 on; acceptance of an RDBOOT from d_0 on
wire h3_cread = hm_c == 8'h01 || hm_c == 8'h02 || hm_c == 8'h03;
wire h3_rd    = hm_cv && h3_cread;
wire h3_acc   = hm_d0 ? hm_rdnow : hm_rdacc;
reg  h3_q;  // c was one of d_0 ... e of a read frame: the write check of c is made in c+1 (T-R7)
always @(posedge clk or negedge hm_rs) if (!hm_rs) h3_q <= 1'b0; else h3_q <= h3_rd;

`ifdef FORMAL
// (NOACT) monitor bit 0 in d_0, no action in d_0 ... e
always @(*) if (hm_d0 && h3_cread) assert (!hm_m_act_eff);  // @H3-NOACT
always @(*) if (h3_rd) assert (!hm_act_now);                // @H3-NOACT
always @(*) if (h3_q) assert (!hm_wr_prev);                 // @H3-NOACT
// (REC) a read request in a cycle of a read frame only for an accepted RDBOOT (requests before d_0 seen in d_0), and
// no record-SRAM write in d_0 ... e of an accepted RDBOOT
always @(*) if (hm_d0 && h3_cread) assert (!hm_m_rq || (hm_byte == 8'h03 && hm_rdnow));  // @H3-REC
always @(*) if (h3_rd && hm_rdbreq) assert (hm_c == 8'h03 && h3_acc);                     // @H3-REC
always @(*) if (h3_rd && hm_c == 8'h03 && h3_acc) assert (!\u_recorder$rec_wen );         // @H3-REC

`ifdef COVER_JOB
`ifdef INIT_F3_H3RD
// READ REC_STAT (SCRIPT_REC frame 4) before byte 0 completes
always @(*) cover ($initstate && hm_low && hm_nb == 3'd0 && hm_halted == 3'b111);  // @COVER-F3_H3RD
always @(*) cover (hm_d0 && hm_byte == 8'h02);              // @COVER-H3_RD
`endif
`ifdef INIT_F3_H3RDB
// the accepted RDBOOT A = 0 (SCRIPT_REC frame 9) before its first read request
always @(*) cover ($initstate && hm_low && hm_rdacc && hm_cmd == 8'h03);  // @COVER-F3_H3RDB
always @(*) cover (hm_rdbreq && hm_rdacc);                               // @COVER-H3_DR
`endif
`ifdef INIT_RESET
`ifdef H3_DEEP
// the required-depth cover (h3.md Method; depth 1111 from RESET)
always @(*) cover (hm_rdbreq && hm_rdacc);  // @COVER-H3_DR
`endif
`endif
`endif
`endif

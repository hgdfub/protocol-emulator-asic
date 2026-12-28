// H1 binding (W7-F3, role 壬). Statement: test/formal/props/h1.md (committed before this binding, 8eb84a22). Needs
// props/hif_mon.svh included first. Bound names beyond hif_mon.svh:
//   the frame state (isa A.3.1 closed list; group F of test/formal/hif_classify.py, which goes red on a host_if
//   register it cannot place): \u_host_if$hif_bitc, _bytec, _par, _sh, _misosh, _busyf, _cmd, _ign, _ref, _addr, _past,
//   _hi, _hold, _snap, _rxl, _txl; the idle value of each is its chip-reset value (reading R1), 0 for every one of
//   them in the product Verilog (reset branch of each register, tt/src/protoemu_chip.v)
//   uo_out[7]                     MISO
// Tags: @H1-IDLE, @H1-DISCARD, @H1-MISO; covers @COVER-<start>, @COVER-H1_<event>.

// CS_n_s(c) = 1, seen in c+1 and c+2 (plain registers: the check in c+1 is made for every c, reset cycles included)
reg h1_a = 1'b0, h1_b = 1'b0, h1_m = 1'b0;
always @(posedge clk) begin h1_a <= hm_cs_s; h1_b <= h1_a; h1_m <= hm_cs_s && !hm_sck_s; end
wire h1_idle = \u_host_if$hif_bitc == 3'd0 && \u_host_if$hif_bytec == 3'd0 && !\u_host_if$hif_par &&
               \u_host_if$hif_sh == 7'd0 && \u_host_if$hif_misosh == 8'd0 && !\u_host_if$hif_busyf &&
               \u_host_if$hif_cmd == 8'd0 && !\u_host_if$hif_ign && !\u_host_if$hif_ref &&
               \u_host_if$hif_addr == 16'd0 && !\u_host_if$hif_past && \u_host_if$hif_hi == 8'd0 &&
               \u_host_if$hif_hold == 8'd0 && \u_host_if$hif_snap == 8'd0 && \u_host_if$hif_rxl == 4'd0 &&
               \u_host_if$hif_txl == 4'd0;

`ifdef FORMAL
always @(*) if (h1_a) assert (h1_idle);                     // @H1-IDLE
always @(*) if (h1_a) assert (!hm_opv || hm_opt == 3'd4);   // @H1-DISCARD (no OP but a pop in c+1)
always @(*) if (h1_a) assert (!hm_loc);                     // @H1-DISCARD (no host_if-local action in c+1)
// HIF_CRC(c+2) = HIF_CRC(c+1); not checked when rst_sync is asserted in c+2 (reading T-R7)
always @(*) if (h1_b && hm_rs) assert (!hm_crc_prev);      // @H1-DISCARD
always @(*) if (h1_m) assert (!uo_out[7]);                  // @H1-MISO

`ifdef COVER_JOB
`ifdef INIT_F3_H1MID
// a NOP frame (SCRIPT_REC frame 8) in the middle of byte 1, pins free soon after: CS_n released with a partial byte
always @(*) cover ($initstate && hm_low && hm_nb == 3'd1 && hm_bit != 3'd0 && hm_halted == 3'b111);  // @COVER-F3_H1MID
always @(*) cover (hm_end && hm_bit != 3'd0);                                // @COVER-H1_PART
`endif
`ifdef INIT_F3_H1RDB
// the accepted RDBOOT A = 0xFFFF (SCRIPT_REC frame 10) before its last bit: D-R of h1.md reached from this start
always @(*) cover ($initstate && hm_low && hm_rdacc && \u_host_if$hif_past );  // @COVER-F3_H1RDB
always @(*) cover (hm_end && hm_rdacc && \u_host_if$hif_past );               // @COVER-H1_DR
`endif
`ifdef INIT_RESET
`ifdef H1_DEEP
// the required-depth covers (h1.md Method; depth 1111 from RESET)
always @(*) cover (hm_end && hm_rdacc && \u_host_if$hif_past );  // @COVER-H1_DR
// D-A11: the end of a frame of exactly 2 complete bytes after a frame released with a partial byte
reg h1_pp = 1'b0;
always @(posedge clk) if (hm_end) h1_pp <= hm_bit != 3'd0;
always @(*) cover (hm_end && hm_nb == 3'd2 && hm_bit == 3'd0 && h1_pp);  // @COVER-H1_A11
`endif
`endif
`endif
`endif

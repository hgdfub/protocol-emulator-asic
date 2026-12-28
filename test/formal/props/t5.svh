// T5 binding (W7-F2, role 壬). Statement: test/formal/props/t5.md (committed first, 448c8fb4). Included into the
// generated flat module protoemu_chip (test/formal/README.md S2). Bound names and their spec meaning:
//   \u_boundary$prog<n>_men/_wen/_ren/_addr/_din   the port of program macro n (instance prog_sram_<n>: A_MEN, A_WEN,
//                                        A_REN, A_ADDR, A_DIN; the bit mask is tied to all ones, checked by @TIES)
//   \u_reset_sync$rs_sync               rst_sync_n: 0 while the chip reset is asserted (isa §3.13.1)
// R and W(R) are counted here (t5_cnt: 0 in R, a in R+a; 256 in R+256; 257 from R+257 on). Tags: @T5-WRITE, @T5-ALL,
// @T5-READ, @T5-PRE (t5.md); @ASSUME-<N>, @COVER-<N>.

reg  [8:0] t5_cnt = 9'd0;
reg        t5_seen = 1'b0;
always @(posedge clk) begin
  t5_cnt  <= !\u_reset_sync$rs_sync ? 9'd0 : (t5_cnt == 9'd257 ? 9'd257 : t5_cnt + 9'd1);
  t5_seen <= t5_seen | !\u_reset_sync$rs_sync ;
end
wire t5_live = \u_reset_sync$rs_sync && t5_seen;
wire t5_win  = t5_live && t5_cnt < 9'd256;          // R ... R+255

wire [2:0]  t5_men = {\u_boundary$prog2_men , \u_boundary$prog1_men , \u_boundary$prog0_men };
wire [2:0]  t5_wen = {\u_boundary$prog2_wen , \u_boundary$prog1_wen , \u_boundary$prog0_wen };
wire [2:0]  t5_ren = {\u_boundary$prog2_ren , \u_boundary$prog1_ren , \u_boundary$prog0_ren };
wire [23:0] t5_addr = {\u_boundary$prog2_addr , \u_boundary$prog1_addr , \u_boundary$prog0_addr };
wire [47:0] t5_din = {\u_boundary$prog2_din , \u_boundary$prog1_din , \u_boundary$prog0_din };
wire [2:0]  t5_read = t5_men & t5_ren;

// t5_zero[n][a]: address a of macro n has been written with 0 since the last R and not with a non-zero word after it
reg [255:0] t5_zero0 = 256'd0, t5_zero1 = 256'd0, t5_zero2 = 256'd0;
always @(posedge clk) begin
  if (!\u_reset_sync$rs_sync ) begin
    t5_zero0 <= 256'd0; t5_zero1 <= 256'd0; t5_zero2 <= 256'd0;
  end else begin
    if (t5_men[0] && t5_wen[0]) t5_zero0[t5_addr[7:0]]   <= (t5_din[15:0] == 16'd0) && t5_live;
    if (t5_men[1] && t5_wen[1]) t5_zero1[t5_addr[15:8]]  <= (t5_din[31:16] == 16'd0) && t5_live;
    if (t5_men[2] && t5_wen[2]) t5_zero2[t5_addr[23:16]] <= (t5_din[47:32] == 16'd0) && t5_live;
  end
end

`ifdef FORMAL
genvar t5_n;
generate for (t5_n = 0; t5_n < 3; t5_n = t5_n + 1) begin : t5_w_g
  wire ok = t5_men[t5_n] && t5_wen[t5_n] && !t5_ren[t5_n] && t5_addr[8 * t5_n +: 8] == t5_cnt[7:0] && t5_din[16 * t5_n +: 16] == 16'd0;
  always @(*) if (t5_win) assert (ok);  // @T5-WRITE
end endgenerate
always @(*) if (t5_live && t5_cnt == 9'd256) assert (&t5_zero0 && &t5_zero1 && &t5_zero2);  // @T5-ALL
always @(*) if (t5_live && t5_cnt <= 9'd256) assert (t5_read == 3'b000);  // @T5-READ
always @(*) if (!\u_reset_sync$rs_sync ) assert (t5_read == 3'b000);    // @T5-PRE

`ifdef INIT_RESET
always @(*) if ($initstate) assume (!rst_n);  // @ASSUME-RESET
`endif
`ifdef COVER_JOB
`ifdef INIT_RESET
always @(*) cover (!$initstate && \u_reset_sync$rs_sync );  // @COVER-RESET
`ifdef T5_DEEP
// the deepest event of the required depth (depths-draft §5): the scrub writes address 255 (cycle 258 from RESET)
always @(*) cover (t5_win && t5_cnt == 9'd255 && t5_men[0] && t5_wen[0] && t5_addr[7:0] == 8'd255);  // @COVER-T5_SCRUB255
`endif
`endif
`endif
`endif

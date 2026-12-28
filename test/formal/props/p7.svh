// P7 binding (W7-F2, role 壬). Statement: test/formal/props/p7.md (committed first, 448c8fb4). Included into the
// generated flat module protoemu_chip (test/formal/README.md S2). Bound names and their spec meaning:
//   rst_n, ui_in[6] (CS_n pad), ui_in[7] (SCK pad), uo_out[7] (MISO), uo_out[6:0], uio_out, uio_oe   chip ports (isa §9.2)
//   \u_reset_sync$rs_sync               rst_sync_n: 0 while the chip reset is asserted (hw/README.md 3.1; isa §3.13.1)
//   \u_boundary$core<n>_halted          the core's run state is HALTED (isa §3.14.8 stable name core<i>_halted)
//   \u_boundary$chip_scrub_active       the scrub controller is active (hw/README.md 16.9.2; isa:2303)
//   \u_boundary$prog0_men/_wen/_addr    the port of program macro 0 (covers only: the scrub's write of address 255)
//   \u_host_if$hif_cs_s, \u_host_if$hif_sck_s   the synchronized CS_n and SCK (isa §9.14 ST = CS_n_s AND SCK_s;
//                                        hw/README.md 17.7)
// The scrub interval W(R) = R ... R+255 is counted here (p7_cnt), not read from the chip: R is the first cycle with
// rst_sync deasserted after a cycle in which it was asserted (isa:2277). Tags: @P7-RST, @P7-PADS, @P7-HALT, @P7-SCRUB,
// @P7-MISO-A (clause MISO), @P7-MISO-B (p7.md R2), @P7-GAP (p7.md R1, informational, only under P7_GAP); @ASSUME-<N>, @COVER-<N>.

// p7_cnt: 0 in R, a in R+a, saturating at 256; p7_seen: a cycle with rst_sync asserted has been seen (so p7_cnt counts
// from a real R; in a FREE start the window is not claimed)
reg  [8:0] p7_cnt = 9'd0;
reg        p7_seen = 1'b0;
always @(posedge clk) begin
  p7_cnt  <= !\u_reset_sync$rs_sync ? 9'd0 : (p7_cnt == 9'd256 ? 9'd256 : p7_cnt + 9'd1);
  p7_seen <= p7_seen | !\u_reset_sync$rs_sync ;
end
wire p7_win = \u_reset_sync$rs_sync && p7_seen && p7_cnt < 9'd256;   // c in W(R)

// idle history of the host pads: p7_idle_h[i] = CS_n high and SCK low in cycle c-1-i
wire       p7_idle_now = ui_in[6] && !ui_in[7];
reg  [3:0] p7_idle_h = 4'd0;
always @(posedge clk) p7_idle_h <= {p7_idle_h[2:0], p7_idle_now};
wire p7_idle4  = p7_idle_now && &p7_idle_h[2:0];  // c-3 ... c (reading R2)
wire p7_idle4b = &p7_idle_h;                       // c-4 ... c-1 (the other reading)
wire p7_st = \u_host_if$hif_cs_s && \u_host_if$hif_sck_s ;

`ifdef FORMAL
always @(*) if (!rst_n) assert (uio_oe == 8'h00);  // @P7-RST
`ifndef P7_RST_ONLY
always @(*) if (p7_win) assert (uo_out[6:0] == 7'd0 && uio_out == 8'h00 && uio_oe == 8'h00);  // @P7-PADS
always @(*) if (p7_win) assert (\u_boundary$core0_halted && \u_boundary$core1_halted && \u_boundary$core2_halted );  // @P7-HALT
always @(*) if (p7_win) assert (\u_boundary$chip_scrub_active );  // @P7-SCRUB
always @(*) if (p7_win && p7_idle4 && !p7_st) assert (!uo_out[7]);  // @P7-MISO-A
always @(*) if (p7_win && p7_idle4b && !p7_st) assert (!uo_out[7]);  // @P7-MISO-B
`ifdef P7_GAP
always @(*) if (!\u_reset_sync$rs_sync && rst_n) assert (uo_out[6:0] == 7'd0 && uio_out == 8'h00 && uio_oe == 8'h00);  // @P7-GAP
`endif

`ifdef INIT_RESET
always @(*) if ($initstate) assume (!rst_n);  // @ASSUME-RESET
`endif
`ifdef COVER_JOB
`ifdef INIT_RESET
always @(*) cover (!$initstate && \u_reset_sync$rs_sync );  // @COVER-RESET
always @(*) cover (p7_win && p7_idle4 && !p7_st);           // @COVER-P7_MISO_ANTE
`ifdef P7_DEEP
// the deepest event of the required depth (depths-draft §5): the scrub writes address 255 (cycle 258 from RESET)
wire p7_w255 = p7_win && p7_cnt == 9'd255 && \u_boundary$prog0_men && \u_boundary$prog0_wen && \u_boundary$prog0_addr == 8'd255;
always @(*) cover (p7_w255);  // @COVER-P7_SCRUB255
`endif
`endif
`endif
`else
`ifdef COVER_JOB
always @(*) cover (!rst_n);  // @COVER-P7_RSTLOW
`endif
`endif
`endif

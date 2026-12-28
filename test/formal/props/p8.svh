// P8 binding (W7-F2, role 壬). Statement: test/formal/props/p8.md (committed first, 448c8fb4). Included into the
// generated flat module protoemu_chip (test/formal/README.md S2). Bound names and their spec meaning:
//   \u_boundary$chip_osel_uio_<j>  (4 b)  SEL_UIO[j] (isa §9.5)
//   \u_boundary$core<n>_out, _oe   (4 b)  the vpin output latches out, oe of core n (bit i = vpin i)
//   \u_boundary$core<n>_cfg_0x12   (4 b)  VPIN_OD of core n (isa §9.7)
//   \u_boundary$core<n>_mode              MODE[n], 1 = SHADOW (hw/README.md 15.12.1; isa §8.2)
//   \u_boundary$chip_listen_en_cpl        LISTEN_EN stored complemented (reset value 1; hw/README.md 17.3, RD-41):
//                                         LISTEN_EN = NOT chip_listen_en_cpl
//   chip_sync2[4]                         V[4], the synchronized ui_in[4] (isa §9.4 index 4; bit order {uio_in, ui_in[4:0]})
//   uio_oe                                the chip port
// LISTEN is computed here from LISTEN_EN and V[4] (isa:8672), not read from the chip's own LISTEN wire. Tags: @P8-EQ;
// @ASSUME-<N>, @COVER-<N>.

wire [11:0] p8_out = {\u_boundary$core2_out , \u_boundary$core1_out , \u_boundary$core0_out };
wire [11:0] p8_oe  = {\u_boundary$core2_oe , \u_boundary$core1_oe , \u_boundary$core0_oe };
wire [11:0] p8_od  = {\u_boundary$core2_cfg_0x12 , \u_boundary$core1_cfg_0x12 , \u_boundary$core0_cfg_0x12 };
wire [2:0]  p8_shadow = {\u_boundary$core2_mode , \u_boundary$core1_mode , \u_boundary$core0_mode };
wire [31:0] p8_sel = {\u_boundary$chip_osel_uio_7 , \u_boundary$chip_osel_uio_6 , \u_boundary$chip_osel_uio_5 ,
                      \u_boundary$chip_osel_uio_4 , \u_boundary$chip_osel_uio_3 , \u_boundary$chip_osel_uio_2 ,
                      \u_boundary$chip_osel_uio_1 , \u_boundary$chip_osel_uio_0 };
wire        p8_listen = !\u_boundary$chip_listen_en_cpl && chip_sync2[4];
// OE-active vpins (isa:8580-8581, S9) of DRIVE-mode cores, bit 4n+i
wire [11:0] p8_oea = (p8_oe & ~p8_od) | (p8_oe & p8_od & ~p8_out);
wire [11:0] p8_drv = p8_oea & ~{{4{p8_shadow[2]}}, {4{p8_shadow[1]}}, {4{p8_shadow[0]}}};
function p8_src_drive(input [3:0] s, input [11:0] drv);
  p8_src_drive = (s >= 4'd1 && s <= 4'd12 && (({4'd0, drv} >> (s - 4'd1)) & 16'd1) != 16'd0) || s == 4'd13 || s == 4'd14;
endfunction

`ifdef FORMAL
genvar p8_j;
wire [7:0] p8_rhs;
generate for (p8_j = 0; p8_j < 8; p8_j = p8_j + 1) begin : p8_g
  assign p8_rhs[p8_j] = !p8_listen && p8_src_drive(p8_sel[4 * p8_j +: 4], p8_drv);
  always @(*) assert (uio_oe[p8_j] == p8_rhs[p8_j]);  // @P8-EQ
end endgenerate

`ifdef INIT_RESET
always @(*) if ($initstate) assume (!rst_n);  // @ASSUME-RESET
`endif
`ifdef COVER_JOB
`ifdef INIT_RESET
always @(*) cover (!$initstate && \u_reset_sync$rs_sync );  // @COVER-RESET
`endif
`ifdef INIT_POSTLOAD_RUN
// after-load start POSTLOAD_RUN (jobs.py: VPIN_OD core0 = 0001, uio[0] <- vpin (0,0), uo_out[0] <- vpin (0,1), program,
// START core0): the start is the loaded state; LISTEN and a driven uio pad occur in the bug-finding BMC's setup
always @(*) cover ($initstate && \u_boundary$core0_cfg_0x12 == 4'b0001 && \u_boundary$chip_osel_uio_0 == 4'd1);  // @COVER-POSTLOAD_RUN
always @(*) cover (!\u_boundary$chip_listen_en_cpl && chip_sync2[4] && \u_boundary$core0_oe [0]);  // @COVER-RUN_LISTEN_OE
always @(*) cover (uio_oe[0]);  // @COVER-RUN_UIO0_DRIVEN
`endif
`ifdef INIT_FREE
// FREE setup only (the every-state check). the cases of the equivalence (each reachable in the job's setup): a driving vpin, an open-drain vpin pulled low, a
// released open-drain vpin, a SHADOW core's active vpin, LISTEN over a driving source, ATTN or TRIG_OUT selected
wire [7:0] p8_c_pp, p8_c_odlow, p8_c_odrel, p8_c_shd, p8_c_lst, p8_c_inst;
generate for (p8_j = 0; p8_j < 8; p8_j = p8_j + 1) begin : p8_cg
  wire [3:0] s = p8_sel[4 * p8_j +: 4];
  wire vp = s >= 4'd1 && s <= 4'd12;
  wire [3:0] b = s - 4'd1;
  wire od = vp && ((({4'd0, p8_od} >> b) & 16'd1) != 16'd0);
  wire oe = vp && ((({4'd0, p8_oe} >> b) & 16'd1) != 16'd0);
  wire ot = vp && ((({4'd0, p8_out} >> b) & 16'd1) != 16'd0);
  wire sh = vp && ((({13'd0, p8_shadow} >> (b >> 2)) & 16'd1) != 16'd0);
  assign p8_c_pp[p8_j]    = vp && !od && oe && !sh && uio_oe[p8_j];
  assign p8_c_odlow[p8_j] = vp && od && oe && !ot && !sh && uio_oe[p8_j];
  assign p8_c_odrel[p8_j] = vp && od && oe && ot && !uio_oe[p8_j];
  assign p8_c_shd[p8_j]   = vp && oe && sh && !uio_oe[p8_j];
  assign p8_c_lst[p8_j]   = p8_listen && p8_src_drive(s, p8_drv);
  assign p8_c_inst[p8_j]  = (s == 4'd13 || s == 4'd14) && uio_oe[p8_j];
end endgenerate
always @(*) cover (|p8_c_pp);     // @COVER-P8_PP
always @(*) cover (|p8_c_odlow);  // @COVER-P8_ODLOW
always @(*) cover (|p8_c_odrel);  // @COVER-P8_ODREL
always @(*) cover (|p8_c_shd);    // @COVER-P8_SHADOW
always @(*) cover (|p8_c_lst);    // @COVER-P8_LISTEN
always @(*) cover (|p8_c_inst);  // @COVER-P8_INSTR
`endif
`endif
`endif

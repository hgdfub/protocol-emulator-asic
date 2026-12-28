// F-PASSIVE binding (W7-F2, role 壬). Statement: test/formal/props/fpassive.md (committed first, 448c8fb4); PIN-034 is
// the structural script test/formal/cone_pin034.sh. Included into the generated flat module protoemu_chip
// (test/formal/README.md S2). Bound names and their spec meaning:
//   \u_boundary$chip_osel_uio_<j> (4 b), \u_boundary$chip_osel_uo_<k> (5 b)   SEL_UIO[j], SEL_UO[k] (isa §9.5)
//   \u_boundary$core<n>_mode              MODE[n], 1 = SHADOW (hw/README.md 15.12.1)
//   \u_boundary$chip_listen_en_cpl        LISTEN_EN stored complemented: LISTEN_EN = NOT chip_listen_en_cpl
//   chip_sync2[4]                         V[4] (isa §9.4)
//   \u_boundary$core<n>_out, _oe          vpin latches (covers only)
//   uio_oe, uo_out[6:0]                   the chip ports
// Tags: @FP-A, @FP-B (fpassive.md); @ASSUME-<N>, @COVER-<N>.

wire [2:0]  fp_shadow = {\u_boundary$core2_mode , \u_boundary$core1_mode , \u_boundary$core0_mode };
wire [11:0] fp_out = {\u_boundary$core2_out , \u_boundary$core1_out , \u_boundary$core0_out };
wire [11:0] fp_oe  = {\u_boundary$core2_oe , \u_boundary$core1_oe , \u_boundary$core0_oe };
wire [31:0] fp_seluio = {\u_boundary$chip_osel_uio_7 , \u_boundary$chip_osel_uio_6 , \u_boundary$chip_osel_uio_5 ,
                         \u_boundary$chip_osel_uio_4 , \u_boundary$chip_osel_uio_3 , \u_boundary$chip_osel_uio_2 ,
                         \u_boundary$chip_osel_uio_1 , \u_boundary$chip_osel_uio_0 };
wire [34:0] fp_seluo = {\u_boundary$chip_osel_uo_6 , \u_boundary$chip_osel_uo_5 , \u_boundary$chip_osel_uo_4 ,
                        \u_boundary$chip_osel_uo_3 , \u_boundary$chip_osel_uo_2 , \u_boundary$chip_osel_uo_1 ,
                        \u_boundary$chip_osel_uo_0 };
wire        fp_listen = !\u_boundary$chip_listen_en_cpl && chip_sync2[4];
// s is a vpin code (1..12) of a core in SHADOW
function fp_shd(input [4:0] s, input [2:0] sh);
  fp_shd = s >= 5'd1 && s <= 5'd12 && (({13'd0, sh} >> ((s - 5'd1) >> 2)) & 16'd1) != 16'd0;
endfunction

`ifdef FORMAL
genvar fp_i;
generate for (fp_i = 0; fp_i < 8; fp_i = fp_i + 1) begin : fp_uio_g
  always @(*) if (fp_listen) assert (!uio_oe[fp_i]);                                       // @FP-A
  always @(*) if (fp_shd({1'b0, fp_seluio[4 * fp_i +: 4]}, fp_shadow)) assert (!uio_oe[fp_i]);  // @FP-B
end endgenerate
generate for (fp_i = 0; fp_i < 7; fp_i = fp_i + 1) begin : fp_uo_g
  wire [4:0] s = fp_seluo[5 * fp_i +: 5];
  always @(*) if (fp_listen && !(s >= 5'd13 && s <= 5'd19)) assert (!uo_out[fp_i]);  // @FP-A
  always @(*) if (fp_shd(s, fp_shadow)) assert (!uo_out[fp_i]);                        // @FP-B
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
// FREE setup only (the every-state check). antecedents with a source that would drive without the gate: LISTEN with a vpin whose oe = 1 selected on uio and on
// uo_out (out = 1 there); a SHADOW core's vpin with oe = 1 selected on uio and on uo_out (out = 1 there)
wire [7:0] fp_c_lu, fp_c_su;
wire [6:0] fp_c_lo, fp_c_so;
generate for (fp_i = 0; fp_i < 8; fp_i = fp_i + 1) begin : fp_cu_g
  wire [3:0] s = fp_seluio[4 * fp_i +: 4];
  wire vp = s >= 4'd1 && s <= 4'd12;
  wire oe = vp && ((({4'd0, fp_oe} >> (s - 4'd1)) & 16'd1) != 16'd0);
  assign fp_c_lu[fp_i] = fp_listen && oe;
  assign fp_c_su[fp_i] = fp_shd({1'b0, s}, fp_shadow) && oe;
end endgenerate
generate for (fp_i = 0; fp_i < 7; fp_i = fp_i + 1) begin : fp_co_g
  wire [4:0] s = fp_seluo[5 * fp_i +: 5];
  wire vp = s >= 5'd1 && s <= 5'd12;
  wire on = vp && ((({7'd0, fp_oe & fp_out} >> (s - 5'd1)) & 19'd1) != 19'd0);
  assign fp_c_lo[fp_i] = fp_listen && on;
  assign fp_c_so[fp_i] = fp_shd(s, fp_shadow) && on;
end endgenerate
always @(*) cover (|fp_c_lu);  // @COVER-FP_A_UIO
always @(*) cover (|fp_c_lo);  // @COVER-FP_A_UO
always @(*) cover (|fp_c_su);  // @COVER-FP_B_UIO
always @(*) cover (|fp_c_so);  // @COVER-FP_B_UO
`endif
`endif
`endif

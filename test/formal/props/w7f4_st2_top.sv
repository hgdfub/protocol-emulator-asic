// W7-F4 round 2 selftest top of the f4_pin.py V-PART extensions (README section 14.5): two copies of the product chip,
// every pad shared, the u_boundary$ registers cut per copy by the runner. Each check is one define:
//   ST2_CUTW   @ST2-CUTW  host_if's rec_state wire (_673, pin 4d5de8f5) equals the recorder's STATE register: holds in
//              the product, must FAIL when the job cuts _673 (part cutw)
//   ST2_SHARE  @ST2-SHARE the two copies' self-drive masks are equal: FAILS with per-copy cuts, must hold when the job
//              shares u_boundary$chip_rbe2 (part share)
//   ST2_XCUT   @ST2-XCUT  REC_CFG1 stays at its reset value 0 within the depth (no RECCFG frame fits): holds in the
//              product, must FAIL when the job cuts u_host_if$hif_rec_cfg1 to a free value (part xcut)
//   ST2_XSAME  @ST2-XSAME the two copies' REC_CFG1 are equal: holds when xcut shares the cut value
module w7f4_st2_top (input clk, input rst_n, input [7:0] ui_in, input [7:0] uio_in);
`include "part_cut.vh"
  wire [7:0] uo_a, uio_out_a, uio_oe_a, uo_b, uio_out_b, uio_oe_b;
  protoemu_chip   a (.clk(clk), .rst_n(rst_n), .ui_in(ui_in), .uio_in(uio_in), .uo_out(uo_a), .uio_out(uio_out_a),
                     .uio_oe(uio_oe_a)
`include "part_conn_a.vh"
                     );
  protoemu_chip_b b (.clk(clk), .rst_n(rst_n), .ui_in(ui_in), .uio_in(uio_in), .uo_out(uo_b), .uio_out(uio_out_b),
                     .uio_oe(uio_oe_b)
`include "part_conn_b.vh"
                     );
  wire [1:0] a_st;    // @BIND a.u_recorder$rec_state_q
  wire [1:0] a_hst;   // @BIND a._673
  wire [7:0] a_rbe2;  // @BIND a.u_boundary$chip_rbe2
  wire [7:0] b_rbe2;  // @BIND b.u_boundary$chip_rbe2
  wire [8:0] a_cfg1;  // @BIND a.u_host_if$hif_rec_cfg1
  wire [8:0] b_cfg1;  // @BIND b.u_host_if$hif_rec_cfg1
`ifdef FORMAL
`ifdef INIT_RESET
  always @(*) if ($initstate) assume (!rst_n);  // @ASSUME-RESET
`endif
`ifdef COVER_JOB
`ifdef INIT_RESET
  always @(*) cover (!$initstate && rst_n);  // @COVER-RESET
`endif
`endif
`ifdef ST2_CUTW
  always @(*) if (!$initstate) assert (a_hst == a_st);       // @ST2-CUTW
`endif
`ifdef ST2_SHARE
  always @(*) if (!$initstate) assert (a_rbe2 == b_rbe2);    // @ST2-SHARE
`endif
`ifdef ST2_XCUT
  always @(*) if (!$initstate) assert (a_cfg1 == 9'd0);      // @ST2-XCUT
`endif
`ifdef ST2_XSAME
  always @(*) if (!$initstate) assert (a_cfg1 == b_cfg1);    // @ST2-XSAME
`endif
`endif
endmodule

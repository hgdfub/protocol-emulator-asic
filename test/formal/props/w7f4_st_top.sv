// W7-F4 V-PART runner selftest top (README section 14.1; selftest/test_runner_part.sh). Two copies of the product chip,
// every pad shared (ST_SAME_PINS); the u_boundary$ registers are cut by the runner (shared or per copy, job field
// part.shared). With shared cuts and no plant the copies are the same machine, so the recorder state and M agree in
// every cycle (@ST-EQ holds); with per-copy cuts (the masks differ) or a plant in copy b only, @ST-EQ must fail.
module w7f4_st_top (input clk, input rst_n, input [7:0] ui_in, input [7:0] uio_in);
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
  wire [12:0] a_m;    // @BIND a.chip_m
  wire [12:0] b_m;    // @BIND b.chip_m
  wire [3:0]  a_q;    // @BIND a.u_recorder$rec_q
  wire [3:0]  b_q;    // @BIND b.u_recorder$rec_q
  wire [15:0] a_f0;   // @BIND a.u_recorder$rec_ffq_0
  wire [15:0] b_f0;   // @BIND b.u_recorder$rec_ffq_0
  wire [1:0]  a_st;   // @BIND a.u_recorder$rec_state_q
  wire [1:0]  b_st;   // @BIND b.u_recorder$rec_state_q
`ifdef ST_BAD_BIND
  wire [3:0]  a_bad;  // @BIND a.u_recorder$rec_no_such_reg
`endif
`ifdef FORMAL
`ifdef INIT_RESET
  always @(*) if ($initstate) assume (!rst_n);  // @ASSUME-RESET
`endif
`ifdef COVER_JOB
`ifdef INIT_RESET
  always @(*) cover (!$initstate && rst_n);  // @COVER-RESET
`endif
`endif
  always @(*) if (!$initstate) assert (a_m == b_m && a_q == b_q && a_f0 == b_f0 && a_st == b_st);  // @ST-EQ
`endif
endmodule

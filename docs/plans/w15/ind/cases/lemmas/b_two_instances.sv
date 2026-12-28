// Case 2026-12-28 (L9): two instances of the frozen top. The second one was added to compare the schedule of two runs
// with different pins; every frozen assertion is then in the design twice, once for a chip nobody asked about.
module ind_top (input clk, input rst_n, input [7:0] ui_a, input [7:0] uio_a);
  w7f4_t4_top t  (.clk(clk), .rst_n(rst_n), .ui_a(ui_a), .uio_a(uio_a));
  w7f4_t4_top t2 (.clk(clk), .rst_n(rst_n), .ui_a(ui_a), .uio_a(8'd0));
  wire       rs;   // @B t.a.u_reset_sync$rs_sync
  wire       rs2;  // @B t2.a.u_reset_sync$rs_sync
  wire [2:0] ac;   // @B t.a.u_recorder$rec_arm_cnt
  always @(*) assert (rs == rs2);
  always @(*) if (rs) assert (ac <= 3'd5);
endmodule

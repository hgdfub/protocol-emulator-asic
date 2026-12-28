// Case 2026-12-28 (T4-G): the wrong top. The chip itself is instantiated as t (shorter binding names); the frozen top
// with its properties is not in the design, so nothing of T4-G is checked.
module ind_top (input clk, input rst_n, input [7:0] ui_a, input [7:0] uio_a);
  wire [7:0] uo_a, uio_out_a, uio_oe_a;
  protoemu_chip t (.clk(clk), .rst_n(rst_n), .ui_in(ui_a), .uio_in(uio_a), .uo_out(uo_a), .uio_out(uio_out_a),
                   .uio_oe(uio_oe_a));
  wire rs;   // @B t.u_reset_sync$rs_sync
  wire men;  // @B t.u_recorder$rec_men
  always @(*) assert (men == rs);
endmodule

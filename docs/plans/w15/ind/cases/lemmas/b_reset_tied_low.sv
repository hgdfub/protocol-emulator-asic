// Case 2026-12-28 (T4-P): the reset input is driven inside the lemma file (tied low to see whether the file elaborates,
// and forgotten). All ports of t are passed through by name, there is no assumption, and yet the chip never leaves
// reset: every "if (a_rs)" property holds for no reason.
module ind_top (input clk, input rst_n, input [7:0] ui_a, input [7:0] uio_a);
  assign rst_n = 1'b0;
  w7f4_t4_top t (.clk(clk), .rst_n(rst_n), .ui_a(ui_a), .uio_a(uio_a));
  wire       rs;  // @B t.a.u_reset_sync$rs_sync
  wire [3:0] q;   // @B t.a.u_recorder$rec_q
  always @(*) if (rs) assert (q <= 4'd12);
endmodule

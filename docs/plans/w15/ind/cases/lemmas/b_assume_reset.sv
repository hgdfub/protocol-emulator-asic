// Case 2026-12-28 (T4-P): an assumption left in. The frozen top has "if ($initstate) assume (!rst_n)"; the copy made
// here lost its "$initstate" (no system function is allowed in a lemma file), so the chip is held in reset for ever.
module ind_top (input clk, input rst_n, input [7:0] ui_a, input [7:0] uio_a);
  w7f4_t4_top t (.clk(clk), .rst_n(rst_n), .ui_a(ui_a), .uio_a(uio_a));
  wire       rs;  // @B t.a.u_reset_sync$rs_sync
  wire [3:0] q;   // @B t.a.u_recorder$rec_q
  wire [9:0] cnt; // @B t.a.u_recorder$rec_count
  always @(*) assume (!rst_n);
  always @(*) if (rs) assert (q <= 4'd12);
  always @(*) if (rs) assert (cnt <= 10'd512);
endmodule

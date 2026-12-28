// Case 2026-12-28 (T4-P): no lemma beyond a trivial one (true for every value of q). T4-P is not inductive on its own:
// nothing ties the words waiting in the queue and in the record SRAM to the words that entered.
module ind_top (input clk, input rst_n, input [7:0] ui_a, input [7:0] uio_a);
  w7f4_t4_top t (.clk(clk), .rst_n(rst_n), .ui_a(ui_a), .uio_a(uio_a));
  wire [3:0] q;  // @B t.a.u_recorder$rec_q
  wire [4:0] q5 = {1'b0, q};
  always @(*) assert (q5 < 5'd16);
endmodule

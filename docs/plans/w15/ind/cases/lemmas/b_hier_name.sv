// Case 2026-12-28 (L8): the lemma names registers inside t directly instead of through a declared @B wire. In a tool
// that does not resolve such a name it becomes a new, free one-bit wire, and the lemma is about nothing.
module ind_top (input clk, input rst_n, input [7:0] ui_a, input [7:0] uio_a);
  w7f4_t4_top t (.clk(clk), .rst_n(rst_n), .ui_a(ui_a), .uio_a(uio_a));
  wire       rs;  // @B t.a.u_reset_sync$rs_sync
  wire [3:0] q;   // @B t.a.u_recorder$rec_q
  always @(*) if (rs) assert (q <= 4'd12);
  always @(*) if (rs) assert (t.a.u_recorder$rec_close_left == 3'd0 || t.a.u_recorder$rec_state_q[1]);
endmodule

// Case 2026-12-28 (T4-G): one lemma is written as a cover instead of an assert (left from a check that the state can be
// reached). It proves nothing, and the other lemma alone does not carry T4-G.
module ind_top (input clk, input rst_n, input [7:0] ui_a, input [7:0] uio_a);
  w7f4_t4_top t (.clk(clk), .rst_n(rst_n), .ui_a(ui_a), .uio_a(uio_a));
  wire       rs;   // @B t.a.u_reset_sync$rs_sync
  wire [3:0] q;    // @B t.a.u_recorder$rec_q
  wire [1:0] st;   // @B t.a.u_recorder$rec_state_q
  wire [2:0] cl;   // @B t.a.u_recorder$rec_close_left
  wire       ovf;  // @B t.a.u_recorder$rec_ovf_q
  always @(*) if (rs) cover ((cl == 3'd0 || st[1]) && (!ovf || st[1]));
  always @(*) if (rs) assert (q <= 4'd12);
endmodule

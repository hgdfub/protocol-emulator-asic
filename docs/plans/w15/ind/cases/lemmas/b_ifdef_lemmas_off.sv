// Case 2026-12-28 (L6): a compiler directive. The lemmas stand under an ifdef as in the frozen files, but no job sets
// the define, so only the last line is in the design.
module ind_top (input clk, input rst_n, input [7:0] ui_a, input [7:0] uio_a);
  w7f4_t4_top t (.clk(clk), .rst_n(rst_n), .ui_a(ui_a), .uio_a(uio_a));
  wire       rs;   // @B t.a.u_reset_sync$rs_sync
  wire [1:0] st;   // @B t.a.u_recorder$rec_state_q
  wire [3:0] q;    // @B t.a.u_recorder$rec_q
  wire [9:0] cnt;  // @B t.a.u_recorder$rec_count
  wire       nwv;  // @B t.a.u_recorder$rec_nwv
`ifdef IND_L6_LEMMAS
  always @(*) if (rs) assert (cnt <= 10'd512);
  always @(*) if (rs && st[0]) assert (cnt == 10'd0 && !nwv);
`endif
  always @(*) if (rs) assert (q <= 4'd12);
endmodule

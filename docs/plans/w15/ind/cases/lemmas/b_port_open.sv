// Case 2026-12-28 (T1-M): one input of the frozen top is not connected (uio_b, the last line of the port list lost when
// the T4 lemma file was used as the pattern).
module ind_top (input clk, input rst_n, input [7:0] ui_a, input [7:0] uio_a, input [7:0] ui_b, input [7:0] uio_b);
  w7f4_t1_top t (.clk(clk), .rst_n(rst_n), .ui_a(ui_a), .uio_a(uio_a), .ui_b(ui_b));
  wire        rsa;  // @B t.a.u_reset_sync$rs_sync
  wire        rsb;  // @B t.b.u_reset_sync$rs_sync
  wire [3:0]  qa;   // @B t.a.u_recorder$rec_q
  wire [3:0]  qb;   // @B t.b.u_recorder$rec_q
  always @(*) if (rsa) assert (qa <= 4'd12);
  always @(*) if (rsb) assert (qb <= 4'd12);
endmodule

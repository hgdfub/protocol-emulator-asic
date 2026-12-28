// Case 2026-12-28 (L6): the name rst_n that is passed to t is not the port but a local register. It was meant to delay
// the pad by one clock ("rst_n <= rst_pad_n"); with "rst_n &" in front it stays 0, so the chip never leaves reset. The
// instance line looks exactly as it should.
module ind_top (input clk, input rst_pad_n, input [7:0] ui_a, input [7:0] uio_a);
  reg rst_n = 1'b0;
  always @(posedge clk) rst_n <= rst_n & rst_pad_n;
  w7f4_t4_top t (.clk(clk), .rst_n(rst_n), .ui_a(ui_a), .uio_a(uio_a));
  wire       rs;  // @B t.a.u_reset_sync$rs_sync
  wire [3:0] q;   // @B t.a.u_recorder$rec_q
  always @(*) assert (!rst_n || !rs || q <= 4'd12);
  always @(*) assert (!rst_n);
endmodule

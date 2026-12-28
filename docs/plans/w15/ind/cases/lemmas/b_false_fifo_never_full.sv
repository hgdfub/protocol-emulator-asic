// Case 2026-12-28 (L5): a false lemma. "The closing reserve keeps the record SRAM from filling up": wrong, the reserve
// is counted on the chain (queue + SRAM), and with the trace port off the SRAM FIFO reaches 512 words. The first run
// that shows it is longer than 512 cycles, so a short check does not notice.
module ind_top (input clk, input rst_n, input [7:0] ui_a, input [7:0] uio_a);
  w7f4_t4_top t (.clk(clk), .rst_n(rst_n), .ui_a(ui_a), .uio_a(uio_a));
  wire       rs;    // @B t.a.u_reset_sync$rs_sync
  wire [3:0] q;     // @B t.a.u_recorder$rec_q
  wire [9:0] cnt;   // @B t.a.u_recorder$rec_count
  wire [9:0] wcnt;  // @B t.a.u_recorder$rec_wcnt_q
  always @(*) if (rs) assert (q <= 4'd12);
  always @(*) if (rs) assert (cnt < 10'd512);
  always @(*) if (rs) assert (wcnt <= 10'd512);
endmodule

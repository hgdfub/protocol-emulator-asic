// Case 2026-12-28 (T1-M): the pads of copy a are given to both copies (the a-line copied, the names of the signals not
// changed). The two copies then see the same V, the lemmas below are true and inductive, and T1-M holds without saying
// anything about the pin records.
module ind_top (input clk, input rst_n, input [7:0] ui_a, input [7:0] uio_a, input [7:0] ui_b, input [7:0] uio_b);
  w7f4_t1_top t (.clk(clk), .rst_n(rst_n), .ui_a(ui_a), .uio_a(uio_a), .ui_b(ui_a), .uio_b(uio_a));
  wire        ma;   // @B t.a.u_reset_sync$rs_meta
  wire        mb;   // @B t.b.u_reset_sync$rs_meta
  wire        rsa;  // @B t.a.u_reset_sync$rs_sync
  wire        rsb;  // @B t.b.u_reset_sync$rs_sync
  wire [12:0] v1a;  // @B t.a.chip_sync1
  wire [12:0] v1b;  // @B t.b.chip_sync1
  wire [12:0] v2a;  // @B t.a.chip_sync2
  wire [12:0] v2b;  // @B t.b.chip_sync2
  wire [12:0] mpa;  // @B t.a_mp
  wire [12:0] mpb;  // @B t.b_mp
  always @(*) assert (ma == mb && rsa == rsb);
  always @(*) assert (v1a == v1b && v2a == v2b);
  always @(*) assert (mpa == mpb);
endmodule

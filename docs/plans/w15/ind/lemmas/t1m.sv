// T1-M by one-step induction: the frozen two-copy top (instance t) unchanged, plus lemmas per copy. Assertions only.
module ind_top (input clk, input rst_n, input [7:0] ui_a, input [7:0] uio_a, input [7:0] ui_b, input [7:0] uio_b);
  w7f4_t1_top t (.clk(clk), .rst_n(rst_n), .ui_a(ui_a), .uio_a(uio_a), .ui_b(ui_b), .uio_b(uio_b));
  wire         a_rs; // @B t.a.u_reset_sync$rs_sync
  wire [3:0]   a_q; // @B t.a.u_recorder$rec_q
  wire [1:0]   a_st; // @B t.a.u_recorder$rec_state_q
  wire [2:0]   a_cl; // @B t.a.u_recorder$rec_close_left
  wire         a_ovf; // @B t.a.u_recorder$rec_ovf_q
  wire         a_started; // @B t.a.u_recorder$rec_started
  wire [12:0]  a_pm; // @B t.a.u_recorder$rec_prev_m
  wire [12:0]  a_mp; // @B t.a_mp
  wire [3:0]   a_bq; // @B t.bun_a.q_p
  wire         a_bw; // @B t.bun_a.wen_p
  wire         a_brs; // @B t.bun_a.rs_p
  wire         a_seen; // @B t.bun_a.seen
  always @(*) if (a_rs) assert (a_q <= 4'd12);                                             // @I-QA
  always @(*) if (a_rs) assert ((a_cl == 3'd0 || a_st[1]) && (!a_ovf || a_st[1]));   // @I-CLOSEA
  always @(*) if (a_rs && !a_brs) assert (a_q == 4'd0 && a_cl == 3'd0 && a_st == 2'd0 && !a_started);  // @I-RSTA
  always @(*) if (a_rs && a_brs) assert (a_started && a_pm == a_mp);                 // @I-PMA
  always @(*) if (a_brs) assert (a_seen && a_bq <= 4'd12 && (!a_bw || a_bq != 4'd0));  // @I-OBSA
  wire         b_rs; // @B t.b.u_reset_sync$rs_sync
  wire [3:0]   b_q; // @B t.b.u_recorder$rec_q
  wire [1:0]   b_st; // @B t.b.u_recorder$rec_state_q
  wire [2:0]   b_cl; // @B t.b.u_recorder$rec_close_left
  wire         b_ovf; // @B t.b.u_recorder$rec_ovf_q
  wire         b_started; // @B t.b.u_recorder$rec_started
  wire [12:0]  b_pm; // @B t.b.u_recorder$rec_prev_m
  wire [12:0]  b_mp; // @B t.b_mp
  wire [3:0]   b_bq; // @B t.bun_b.q_p
  wire         b_bw; // @B t.bun_b.wen_p
  wire         b_brs; // @B t.bun_b.rs_p
  wire         b_seen; // @B t.bun_b.seen
  always @(*) if (b_rs) assert (b_q <= 4'd12);                                             // @I-QB
  always @(*) if (b_rs) assert ((b_cl == 3'd0 || b_st[1]) && (!b_ovf || b_st[1]));   // @I-CLOSEB
  always @(*) if (b_rs && !b_brs) assert (b_q == 4'd0 && b_cl == 3'd0 && b_st == 2'd0 && !b_started);  // @I-RSTB
  always @(*) if (b_rs && b_brs) assert (b_started && b_pm == b_mp);                 // @I-PMB
  always @(*) if (b_brs) assert (b_seen && b_bq <= 4'd12 && (!b_bw || b_bq != 4'd0));  // @I-OBSB
endmodule

// L9 by induction: the frozen top (instance t) unchanged, plus lemmas. Assertions only.
module ind_top (input clk, input rst_n, input [7:0] ui_a, input [7:0] uio_a);
  w7f4_t4_top t (.clk(clk), .rst_n(rst_n), .ui_a(ui_a), .uio_a(uio_a));
  wire         rs; // @B t.a.u_reset_sync$rs_sync
  wire         rsq; // @B t.rs_q
  wire [3:0]   q; // @B t.a.u_recorder$rec_q
  wire [1:0]   st; // @B t.a.u_recorder$rec_state_q
  wire [9:0]   count; // @B t.a.u_recorder$rec_count
  wire [9:0]   wcnt; // @B t.a.u_recorder$rec_wcnt_q
  wire         nwv; // @B t.a.u_recorder$rec_nwv
  wire [2:0]   cl; // @B t.a.u_recorder$rec_close_left
  wire         ovf; // @B t.a.u_recorder$rec_ovf_q
  wire         started; // @B t.a.u_recorder$rec_started
  wire [2:0]   psc; // @B t.a.u_recorder$rec_p_sched_cpl
  wire [2:0]   armc; // @B t.a.u_recorder$rec_arm_cnt
  wire [3:0]   tq_p; // @B t.q_p
  wire         twen_p; // @B t.wen_p
  wire [3:0]   bq_p; // @B t.bun_a.q_p
  wire         bwen_p; // @B t.bun_a.wen_p
  wire         brs_p; // @B t.bun_a.rs_p
  wire         bseen; // @B t.bun_a.seen
  wire [2:0]   cl_p; // @B t.cl_p
  wire [1:0]   st_p; // @B t.st_p
  wire         end_now; // @B t.end_now
  wire         cl_on; // @B t.cl_on
  wire         cl_ovf; // @B t.cl_ovf
  wire [3:0]   cl_j; // @B t.cl_j
  wire [10:0]  occ_t; // @B t.occ_t
  wire [2:0]   agec; // @B t.agec
  wire [2:0]   pt; // @B t.pt
  wire [9:0]   wcnt_p; // @B t.wcnt_p
  wire [9:0]   count_p; // @B t.count_p
  always @(*) if (rs) assert (q <= 4'd12);                                                    // @I-Q
  always @(*) if (rs) assert ((cl == 3'd0 || st[1]) && (!ovf || st[1]));                      // @I-CLOSE
  always @(*) if (rs) assert (count <= 10'd512 && wcnt <= 10'd512);                           // @I-CNT
  always @(*) if (rs && st[0]) assert (count == 10'd0 && !nwv);                               // @I-BOOT0
  always @(*) if (rs && !rsq) assert (q == 4'd0 && count == 10'd0 && wcnt == 10'd0 && !nwv && cl == 3'd0 && st == 2'd0 && !ovf && !started);  // @I-RST
  always @(*) assert (bq_p == tq_p && bwen_p == twen_p && brs_p == rsq && (!rsq || bseen));   // @I-OBS
  always @(*) if (rsq) assert (tq_p <= 4'd12 && (!twen_p || tq_p != 4'd0));                   // @I-OBSQ
  always @(*) if (rs && rsq) assert (started);                                                // @I-START
  reg [2:0] ps_c = 3'd4, arm_c = 3'd0;
  wire [2:0] ps = psc ^ 3'd4;
  always @(posedge clk) begin ps_c <= ps; arm_c <= armc; end
  always @(*) if (rs && !rsq) assert (ps == 3'd4 && armc == 3'd0 && pt == 3'd4 && agec == 3'd0);  // @I-RSTS
  always @(*) if (rs && rsq) assert (agec == arm_c && arm_c <= 3'd5);                         // @I-AGE
  always @(*) if (rs && rsq && !st_p[1]) assert (pt == ps_c);                                 // @I-PT
endmodule

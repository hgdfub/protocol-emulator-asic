// L8 by induction: the frozen top (instance t) unchanged, plus lemmas. Assertions only.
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
  reg ovf_c = 1'b0;
  always @(posedge clk) ovf_c <= ovf;
  always @(*) if (rs && !rsq) assert (!cl_on && cl_j == 4'd0);                                // @I-RSTC
  // the reserve: a tape leaves room for its closing words, a closing sequence for the words it still owes
  always @(*) if (rs && !st[1]) assert (occ_t <= (st[0] ? 11'd505 : 11'd517));                // @I-ROOM
  always @(*) if (rs && st[1]) assert (occ_t + {8'd0, cl} <= (st[0] ? 11'd512 : 11'd524));    // @I-OWED
  always @(*) if (rs && rsq && st[1] && !end_now) assert (cl_on);                             // @I-CON
  always @(*) if (rs && rsq && cl_on) assert (st_p[1] && cl_ovf == ovf_c);                    // @I-CKIND
  always @(*) if (rs && rsq && cl_on) assert ({1'b0, cl_j} + {2'd0, cl_p} == (cl_ovf ? 5'd7 : 5'd5));  // @I-CSUM
  always @(*) if (rs && rsq && !cl_on) assert (cl_p == 3'd0 && !st_p[1]);                     // @I-COFF
endmodule

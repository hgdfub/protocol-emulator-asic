// T4-G by one-step induction: the frozen top (instance t) unchanged, plus lemmas: the spec-side trackers of T4-G equal the
// recorder's registers. Assertions only.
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
  wire [12:0]  pm; // @B t.a.u_recorder$rec_prev_m
  wire [15:0]  ivl; // @B t.a.u_recorder$rec_ivl
  wire [2:0]   psc; // @B t.a.u_recorder$rec_p_sched_cpl
  wire [2:0]   armc; // @B t.a.u_recorder$rec_arm_cnt
  wire [3:0]   tq_p; // @B t.q_p
  wire         twen_p; // @B t.wen_p
  wire [3:0]   bq_p; // @B t.bun_a.q_p
  wire         bwen_p; // @B t.bun_a.wen_p
  wire         brs_p; // @B t.bun_a.rs_p
  wire         bseen; // @B t.bun_a.seen
  wire [12:0]  m_c; // @B t.m_c
  wire [2:0]   cl_p; // @B t.cl_p
  wire [1:0]   st_p; // @B t.st_p
  wire         a_in; // @B t.a_in
  wire         a_obs; // @B t.a_obs
  wire         end_now; // @B t.end_now
  wire         clg_on; // @B t.clg_on
  wire         clg_ovf; // @B t.clg_ovf
  wire [3:0]   clg_j; // @B t.clg_j
  wire         g_org; // @B t.g_org
  wire         inR_c; // @B t.inR_c
  wire [2:0]   ageg; // @B t.ageg
  wire [2:0]   ptg; // @B t.ptg
  wire [15:0]  ig; // @B t.ig
  wire         gapok; // @B t.gapok
  wire [3:0]   a_nw; // @B t.a_nw
  wire         ovk_g; // @B t.ovk_g
  wire [3:0]   j0g; // @B t.j0g
  wire         on_g; // @B t.on_g
  wire [3:0]   g_n; // @B t.g_n
  wire         g_cp; // @B t.g_cp
  // the recorder's values of cycle c, kept here one cycle longer
  reg [15:0] ivl_c = 16'd0; reg [2:0] ps_c = 3'd4, arm_c = 3'd0;
  wire [2:0] ps = psc ^ 3'd4;
  always @(posedge clk) begin ivl_c <= ivl; ps_c <= ps; arm_c <= armc; end
  always @(*) if (rs) assert (q <= 4'd12);                                                    // @I-Q
  always @(*) if (rs) assert ((cl == 3'd0 || st[1]) && (!ovf || st[1]));                      // @I-CLOSE
  always @(*) if (rs && !rsq) assert (q == 4'd0 && cl == 3'd0 && st == 2'd0 && !ovf && !started && ps == 3'd4 && armc == 3'd0);  // @I-RST
  always @(*) if (rs && !rsq) assert (!clg_on && clg_j == 4'd0 && ptg == 3'd4 && ageg == 3'd0 && gapok);  // @I-RSTG
  always @(*) assert (bq_p == tq_p && bwen_p == twen_p && brs_p == rsq && (!rsq || bseen));   // @I-OBS
  always @(*) if (rsq) assert (tq_p <= 4'd12 && (!twen_p || tq_p != 4'd0));                   // @I-OBSQ
  always @(*) if (rs && rsq) assert (started && pm == m_c);                                   // @I-PM
  reg ovf_c = 1'b0;
  always @(posedge clk) ovf_c <= ovf;
  // closing: words seen + words left = the length for the reason of the end
  always @(*) if (rs && rsq && st[1] && !end_now) assert (clg_on);                            // @I-CON
  always @(*) if (rs && rsq && clg_on) assert (st_p[1] && clg_ovf == ovf_c);                  // @I-CKIND
  always @(*) if (rs && rsq && clg_on) assert ({1'b0, clg_j} + {2'd0, cl_p} == (clg_ovf ? 5'd7 : 5'd5));  // @I-CSUM
  always @(*) if (rs && rsq && !clg_on) assert (cl_p == 3'd0 && !st_p[1]);                    // @I-COFF
  // schedule, window, interval
  always @(*) if (rs && rsq) assert (ageg == arm_c && arm_c <= 3'd5);                         // @I-AGE
  always @(*) if (rs && rsq && !st_p[1]) assert (ptg == ps_c);                                // @I-PT
  always @(*) if (rs && rsq && !st_p[1] && !inR_c && gapok) assert (ig == ivl_c);             // @I-IG
endmodule

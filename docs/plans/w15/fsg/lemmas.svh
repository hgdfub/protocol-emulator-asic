  // ---- lemmas (assertions only; the names used are the frozen block's, wiring.svh's and the ones bound here) ----
  wire d_mode;          // @B d.u_boundary$core0_mode
  wire s_mode;          // @B s.u_boundary$core0_mode
  wire [1:0] run1;      // @B d.u_boundary$core1_run
  wire [1:0] run2;      // @B d.u_boundary$core2_run
  wire scrub;           // @B d.u_boundary$chip_scrub_active
  wire [8:0] scrub_a;   // @B d.u_boundary$chip_scrub_addr
  wire ih;              // @B d.u_boundary$core0_init_hold
  wire ih_o;            // @B d.u_boundary$core0_init_hold_o
  wire ih_p;            // @B d.u_boundary$core0_init_hold_p
  wire [1:0] ih_v;      // @B d.u_boundary$core0_init_hold_v
  wire ih_tr0;          // @B d.u_boundary$core0_init_hold_tr0
  wire d_rsm;           // @B d.u_reset_sync$rs_meta
  wire s_rsm;           // @B s.u_reset_sync$rs_meta
  wire d_rss;           // @B d.u_reset_sync$rs_sync
  wire s_rss;           // @B s.u_reset_sync$rs_sync
  wire [12:0] d_sync1;  // @B d.chip_sync1
  wire [12:0] s_sync1;  // @B s.chip_sync1
  wire [12:0] d_sync2;  // @B d.chip_sync2
  wire [12:0] s_sync2;  // @B s.chip_sync2
  wire [12:0] vprev;    // @B d.u_boundary$chip_vis_prev
  wire [7:0] d_rbv1;    // @B d.u_boundary$chip_rbv1
  wire [7:0] s_rbv1;    // @B s.u_boundary$chip_rbv1
  wire [7:0] d_rbv2;    // @B d.u_boundary$chip_rbv2
  wire [7:0] s_rbv2;    // @B s.u_boundary$chip_rbv2
  wire [7:0] d_rbe1;    // @B d.u_boundary$chip_rbe1
  wire [7:0] s_rbe1;    // @B s.u_boundary$chip_rbe1
  wire [7:0] d_rbe2;    // @B d.u_boundary$chip_rbe2
  wire [7:0] s_rbe2;    // @B s.u_boundary$chip_rbe2
  wire [15:0] d_do0;    // @B d.prog_sram_0.s.m1_sram_standin_dout
  wire [15:0] s_do0;    // @B s.prog_sram_0.s.m1_sram_standin_dout
  wire [15:0] d_do1;    // @B d.prog_sram_1.s.m1_sram_standin_dout
  wire [15:0] s_do1;    // @B s.prog_sram_1.s.m1_sram_standin_dout
  wire [15:0] d_do2;    // @B d.prog_sram_2.s.m1_sram_standin_dout
  wire [15:0] s_do2;    // @B s.prog_sram_2.s.m1_sram_standin_dout
  wire [2:0] d_k0;      // @B d.u_boundary$core0_shd_0_k
  wire [2:0] d_k1;      // @B d.u_boundary$core0_shd_1_k
  wire [2:0] d_k2;      // @B d.u_boundary$core0_shd_2_k
  wire [2:0] d_k3;      // @B d.u_boundary$core0_shd_3_k
  wire [2:0] s_k0;      // @B s.u_boundary$core0_shd_0_k
  wire [2:0] s_k1;      // @B s.u_boundary$core0_shd_1_k
  wire [2:0] s_k2;      // @B s.u_boundary$core0_shd_2_k
  wire [2:0] s_k3;      // @B s.u_boundary$core0_shd_3_k
  wire s_y0;            // @B s.u_boundary$core0_shd_0_y
  wire s_y1;            // @B s.u_boundary$core0_shd_1_y
  wire s_y2;            // @B s.u_boundary$core0_shd_2_y
  wire s_y3;            // @B s.u_boundary$core0_shd_3_y
  wire [8:0] s_a0;      // @B s.u_boundary$core0_shd_0_a
  wire [8:0] s_a1;      // @B s.u_boundary$core0_shd_1_a
  wire [8:0] s_a2;      // @B s.u_boundary$core0_shd_2_a
  wire [8:0] s_a3;      // @B s.u_boundary$core0_shd_3_a
  wire [3:0] d_rep;     // @B d._4014
  wire [3:0] s_rep;     // @B s._4014

  // Nothing reported: _4014 is the number of reports of core 0's shadow unit in a cycle, before the divergence counter
  // (SPEC.md section 3). The frozen checker sees reports through the latch and the saturating counter only.
  reg d_rep_q = 1'b0, s_rep_q = 1'b0;
  always @(posedge clk) begin d_rep_q <= d_rep != 4'd0; s_rep_q <= s_rep != 4'd0; end
  always @(*) assert (!d_rep_q && !s_rep_q);  // @FSG-NODIV

  // the pads, the synchronisers and the readback stages
  wire [7:0] c1, c2;
  genvar j, v, i;
  generate for (j = 0; j < 8; j = j + 1) begin : g_c
    assign c1[j] = c0(ou_q1[4*j +: 4]);
    assign c2[j] = c0(ou_q2[4*j +: 4]);
  end endgenerate
  always @(*) assert (d_rsm == s_rsm && d_rss == s_rss);  // @I-RS
  always @(*) assert (d_sync1 == s_sync1 && d_sync2 == s_sync2);  // @I-SYNC
  always @(*) assert (d_rbv1 == s_rbv1 && d_rbv2 == s_rbv2);  // @I-RBV
  always @(*) assert ((d_rbe1 & (d_sync1[12:5] ^ d_rbv1)) == 8'd0 && (d_rbe2 & (d_sync2[12:5] ^ d_rbv2)) == 8'd0);  // @I-PADD (a pad d drives reads back d's output)
  always @(*) assert ((s_rbe1 & (s_sync1[12:5] ^ s_rbv1)) == 8'd0 && (s_rbe2 & (s_sync2[12:5] ^ s_rbv2)) == 8'd0);  // @I-PADS
  always @(*) assert (((d_rbe1 ^ s_rbe1) & ~c1) == 8'd0 && ((d_rbe2 ^ s_rbe2) & ~c2) == 8'd0);  // @I-RBE (only core 0's pads differ)

  // run states and the program memories
  always @(*) assert (d_run != 2'd3 && run1 != 2'd3 && run2 != 2'd3);  // @I-RUN3
  always @(*) if (scrub) assert (d_run == 2'd0 && run1 == 2'd0 && run2 == 2'd0);  // @I-SCRUB
  always @(*) if (!running) assert (!d_ran && d_oe == 4'd0);  // @I-HALT
  always @(*) if (running) assert (d_ran);  // @I-RAN
  always @(*) assert (!ih && !ih_o && !ih_p && !ih_tr0 && ih_v == 2'd0);  // @I-NOINIT
  always @(*) if (d_run == 2'd2) assert (d_do0 == s_do0 && d_do0[15:4] != 12'hD30);  // @I-DO0
  always @(*) if (run1 == 2'd2) assert (d_do1 == s_do1);  // @I-DO1
  always @(*) if (run2 == 2'd2) assert (d_do2 == s_do2);  // @I-DO2
  generate for (i = 0; i < 256; i = i + 1) begin : g_mem
    always @(*) if (!scrub || i < scrub_a) assert (d_mem0[16*i +: 16] == s_mem0[16*i +: 16] && d_mem0[16*i+4 +: 12] != 12'hD30);  // @I-MEM0
    always @(*) if (!scrub || i < scrub_a) assert (d_mem1[16*i +: 16] == s_mem1[16*i +: 16]);  // @I-MEM1
    always @(*) if (!scrub || i < scrub_a) assert (d_mem2[16*i +: 16] == s_mem2[16*i +: 16]);  // @I-MEM2
  end endgenerate

  // the shadow relation: s's per-pin state (K, Y, A) against d's latches and the pad 1, 2 and 3 cycles ago
  wire [11:0] sk = {s_k3, s_k2, s_k1, s_k0};
  wire [3:0] sy = {s_y3, s_y2, s_y1, s_y0};
  wire [35:0] sa = {s_a3, s_a2, s_a1, s_a0};
  wire [15:0] x1 = {3'd0, d_sync1}, x2 = {3'd0, d_sync2}, x3 = {3'd0, vprev};
  always @(*) assert (!d_mode && d_k0 == 3'd0 && d_k1 == 3'd0 && d_k2 == 3'd0 && d_k3 == 3'd0);  // @I-DRIVE
  generate for (v = 0; v < 4; v = v + 1) begin : g_pin
    wire [2:0] k = sk[3*v +: 3];
    wire [8:0] a = sa[9*v +: 9];
    wire y = sy[v];
    wire on = s_mode && chk[v];
    wire drv = d_od[v] ? (d_oe[v] & ~d_out[v]) : d_oe[v];
    wire lvl = d_od[v] ? 1'b0 : d_out[v];
    wire [3:0] pad = d_insel[4*v +: 4];
    wire p1 = x1[pad], p2 = x2[pad], p3 = x3[pad];
    wire [9:0] g = gaps[10*v +: 10];
    always @(*) if (!on) assert (k == 3'd0);  // @I-IDLE
    always @(*) if (on && !running) assert (k == 3'd1);  // @I-START
    always @(*) assert (k <= 3'd4 && (k != 3'd1 || !drv));  // @I-KSET (NONE, START, EDGE, LEVEL or REL: no learn slot, no claim)
    always @(*) if (k == 3'd2) assert (running && drv && y == lvl && a >= 9'd1 && a <= 9'd3);  // @I-EDGE
    always @(*) if (k == 3'd2) assert (p1 == (a >= 9'd2 ? y : !y) && p2 == (a >= 9'd3 ? y : !y) && p3 == !y);  // @I-EDGEP
    always @(*) if (k == 3'd3) assert (running && drv && y == lvl && a >= 9'd1 && {1'b0, a} <= {2'b00, L} + 10'd3);  // @I-LEVEL
    always @(*) if (k == 3'd3) assert ((a < 9'd2 || p1 == y) && (a < 9'd3 || p2 == y) && (a < 9'd4 || p3 == y));  // @I-LEVELP
    always @(*) if (k == 3'd4) assert (running && !drv && E <= 8'd1 && a >= 9'd1 && {1'b0, a} + {2'b00, E} <= 10'd2);  // @I-REL
    always @(*) if (k == 3'd4) assert (p2 == y && p3 == y && (a != 9'd1 || p1 == y));  // @I-RELP
    always @(*) if (on && k == 3'd0 && drv) assert (p1 == lvl && p2 == lvl && p3 == lvl);  // @I-SETTLED
    always @(*) if (k >= 3'd2) assert (ev[v] ? a == 9'd1 : g + 10'd1 == {1'b0, a});  // @I-GAP
  end endgenerate

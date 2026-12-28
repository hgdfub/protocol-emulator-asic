// T4 and lemma bindings L3-L10 (W7-F4, role 壬). Statements: props/t4.md, t4l3.md ... t4l10.md (committed first,
// 66881d15); terms props/rec_terms.md. View V-PART (README section 14.1): one copy (a) of the product chip; every
// u_boundary$ register cut to a free value, so the recorder's boundary inputs (CNT = u_boundary$chip_cycle, the MISR
// inputs, the trace-port selects, BUSY, RAN, ...) are free in every cycle: a stronger environment than the product's
// (CNT in particular is free, so L9 is checked for every counter sequence, the step 2^32-1 -> 0 included; t4l9.md
// reading L9-R2 for main). host_if, synchronisers, recorder, record-SRAM stand-in (S1) and trace port are the
// product's; every pad is free. Bundle observation props/w7f4_bun.sv; prefix checker props/w7f4_pfx.sv.
// Bound names (spec meaning; hw/rtl/recorder.ml): rec_q = q, rec_wen = h (head written to the SRAM), rec_count = the
// STREAM SRAM FIFO count, rec_wcnt_q = REC_WCNT, rec_nwv = NWV (DOUT holds an unsent word), rec_close_left = closing
// words still to enter, rec_ovf_q = REC_STAT.OVF, rec_state_q = STATE, rec_addr/rec_din/rec_ren = the record-SRAM port,
// _1427 = take (recorder.ml take = stream & may_consume & NWV & ser_ready; chip line 23886: the serializer takes DOUT),
// _7720 = the record SRAM's A_DOUT (DOUT, tape:1146; pin 4d5de8f5, f4_pin.py NETS), u_trace$trc_busy = serializer not idle (trc_left != 0),
// u_host_if$hif_rec_cfg0 = REC_CFG0 (P_STREAM = [8:6], P_BOOT = [11:9]; recorder_port.ml; the decoded value: the
// register is stored as hif_rec_cfg0_cpl = REC_CFG0 XOR 0xF14, host_if.ml regw ~init:0xF14), chip_m = M,
// u_boundary$chip_cycle = CNT (cut: free).
// Numbered nets (_1427, _7720) are of pin 4d5de8f5 (chip 6853e64e) only and are checked against the chip judged by f4_pin.py.
// Tags: @T4-P-GEN, @T4-P-WORD, @T4-P-OCC, @T4-P-ADDR, @T4-P-WCNT (CHK_T4); @T4-G-ORG, @T4-G-N, @T4-G-END (CHK_T4G); @L3-W (CHK_L3); @L4-8, @L4-9 (CHK_L4);
// @T4-P-FIT (CHK_T4); @L5-RES, @L5-FF (CHK_L5); @L6-FFQ-*, @L6-SRAM-* (CHK_L6); @L7-SEQ, @L7-STOP (CHK_L7);
// @L8-FIT, @L8-CAP, @L8-DONE (CHK_L8); @L9-SCHED, @L9-FIELDS (CHK_L9); @L10-ARM (CHK_L10); @ASSUME-RESET; @COVER-<n>.
module w7f4_t4_top (input clk, input rst_n, input [7:0] ui_a, input [7:0] uio_a);
`include "part_cut.vh"
  wire [7:0] uo_a, uio_out_a, uio_oe_a;
  protoemu_chip a (.clk(clk), .rst_n(rst_n), .ui_in(ui_a), .uio_in(uio_a), .uo_out(uo_a), .uio_out(uio_out_a),
                   .uio_oe(uio_oe_a)
`include "part_conn_a.vh"
                     );
  wire [12:0]  a_m;    // @BIND a.chip_m
  wire         a_rs;   // @BIND a.u_reset_sync$rs_sync
  wire [3:0]   a_q;    // @BIND a.u_recorder$rec_q
  wire         a_wen;  // @BIND a.u_recorder$rec_wen
  wire [1:0]   a_st;   // @BIND a.u_recorder$rec_state_q
  wire [15:0]  a_f0;   // @BIND a.u_recorder$rec_ffq_0
  wire [15:0]  a_f1;   // @BIND a.u_recorder$rec_ffq_1
  wire [15:0]  a_f2;   // @BIND a.u_recorder$rec_ffq_2
  wire [15:0]  a_f3;   // @BIND a.u_recorder$rec_ffq_3
  wire [15:0]  a_f4;   // @BIND a.u_recorder$rec_ffq_4
  wire [15:0]  a_f5;   // @BIND a.u_recorder$rec_ffq_5
  wire [15:0]  a_f6;   // @BIND a.u_recorder$rec_ffq_6
  wire [15:0]  a_f7;   // @BIND a.u_recorder$rec_ffq_7
  wire [15:0]  a_f8;   // @BIND a.u_recorder$rec_ffq_8
  wire [15:0]  a_f9;   // @BIND a.u_recorder$rec_ffq_9
  wire [15:0]  a_f10;   // @BIND a.u_recorder$rec_ffq_10
  wire [15:0]  a_f11;   // @BIND a.u_recorder$rec_ffq_11
  wire         a_obs, a_in, a_hop;
  wire [3:0]   a_nw;
  wire [2:0]   a_kind;
  wire [95:0]  a_pin;
  wire [47:0]  a_hopw;
  wire [143:0] a_words;
  wire [1:0]   a_hlen;
  wire         a_cp;
  wire [15:0]  a_cpw0;
  w7f4_bun bun_a (.clk(clk), .rs(a_rs), .q(a_q), .wen(a_wen), .st(a_st),
                 .ffq({a_f11, a_f10, a_f9, a_f8, a_f7, a_f6, a_f5, a_f4, a_f3, a_f2, a_f1, a_f0}),
                 .obs(a_obs), .intape(a_in), .nw(a_nw), .kind(a_kind), .pin(a_pin), .hop(a_hop),
                 .hopw(a_hopw), .words(a_words), .hlen(a_hlen), .cp(a_cp), .cpw0(a_cpw0));
  wire [9:0]   a_count; // @BIND a.u_recorder$rec_count
  wire [9:0]   a_wcnt;  // @BIND a.u_recorder$rec_wcnt_q
  wire         a_nwv;   // @BIND a.u_recorder$rec_nwv
  wire [2:0]   a_cl;    // @BIND a.u_recorder$rec_close_left
  wire         a_ovf;   // @BIND a.u_recorder$rec_ovf_q
  wire [8:0]   a_addr;  // @BIND a.u_recorder$rec_addr
  wire [15:0]  a_din;   // @BIND a.u_recorder$rec_din
  wire         a_ren;   // @BIND a.u_recorder$rec_ren
  wire         a_take;  // @BIND a._1427
  wire [15:0]  a_dout;  // @BIND a._7720
  wire         a_tbusy; // @BIND a.u_trace$trc_busy
  wire [11:0]  cfg0;    // @BIND a.u_host_if$hif_rec_cfg0
  wire [31:0]  a_cnt;   // @BIND a.u_boundary$chip_cycle
  // values of cycle c = t-1, read at t with the bundle of c
  reg [1:0]  st_p = 2'd0;
  reg [3:0]  q_p = 4'd0;
  reg [9:0]  count_p = 10'd0, wcnt_p = 10'd0;
  reg        wen_p = 1'b0, ren_p = 1'b0, nwv_p = 1'b0, tbusy_p = 1'b0;
  reg [2:0]  cl_p = 3'd0;
  reg [31:0] cnt_c = 32'd0;
  reg [11:0] cfg0_c = 12'd0;
  reg [12:0] m_c = 13'd0, m_cm1 = 13'd0;
  always @(posedge clk) begin
    st_p <= a_st; q_p <= a_q; count_p <= a_count; wcnt_p <= a_wcnt; wen_p <= a_wen; ren_p <= a_ren; nwv_p <= a_nwv;
    tbusy_p <= a_tbusy; cl_p <= a_cl; cnt_c <= a_cnt; cfg0_c <= cfg0; m_c <= a_m; m_cm1 <= m_c;
  end
  wire a_harm;   // @BIND a.u_host_if$hif_act_arm
  wire a_hmark;  // @BIND a.u_host_if$hif_act_mark
  wire a_hcfg;   // @BIND a.u_host_if$hif_act_reccfg
  wire a_hcls;   // @BIND a.u_host_if$hif_act_recclose
  wire a_hopv;   // @BIND a.u_host_if$hif_op_valid
  wire a_hpop;   // @BIND a.u_host_if$hif_pop_now
  wire stream_c = !st_p[0];
  wire org_arm = a_in && a_kind == 3'd4;
  wire org_r   = a_in && a_kind == 3'd3;
  wire org     = org_arm || org_r;
  wire [3:0] e = a_obs ? a_nw : 4'd0;
  wire [191:0] ew = {48'd0, a_words};
  // ---- T4-P: chain entry -> delivery (STREAM: the serializer's take of DOUT; BOOT: the record-SRAM write) ----
  wire dlv = a_rs && (a_take || (a_wen && a_st[0]));
  wire [15:0] dlv_w = a_take ? a_dout : a_din;
  wire [10:0] xp_occ, xp_del;
  wire xp_gen, xp_word, xp_occok;
  w7f4_pfx #(.W(11), .OMAX(525)) xp (.clk(clk), .rst(!a_rs), .org(org), .e(e), .ew(ew), .d(dlv), .dw(dlv_w),
                                    .occ(xp_occ), .dcount(xp_del), .ok_gen(xp_gen), .ok_word(xp_word), .ok_occ(xp_occok));
  // ---- L6: FF queue (entry -> SRAM write) and STREAM SRAM FIFO (SRAM write -> take) ----
  wire [10:0] lf_occ, lf_del, ls_occ, ls_del;
  wire lf_gen, lf_word, lf_occok, ls_gen, ls_word, ls_occok;
  w7f4_pfx #(.W(11), .OMAX(12)) lf (.clk(clk), .rst(!a_rs), .org(org), .e(e), .ew(ew), .d(a_rs && a_wen), .dw(a_din),
                                   .occ(lf_occ), .dcount(lf_del), .ok_gen(lf_gen), .ok_word(lf_word), .ok_occ(lf_occok));
  w7f4_pfx #(.W(11), .OMAX(513)) ls (.clk(clk), .rst(!a_rs), .org(1'b0), .e({3'd0, a_rs && a_wen && !a_st[0]}),
                                    .ew({176'd0, a_din}), .d(a_rs && a_take), .dw(a_dout), .occ(ls_occ), .dcount(ls_del),
                                    .ok_gen(ls_gen), .ok_word(ls_word), .ok_occ(ls_occok));
  // ---- the checkpoint-free window: age of cycle c since the BOOT start b (1 = b+1, ..., 5 = later) ----
  reg [2:0] agec = 3'd0;
  always @(posedge clk)
    if (!a_rs) agec <= 3'd0;
    else if (a_obs) agec <= org_arm ? 3'd1 : (agec >= 3'd1 && agec <= 3'd4) ? agec + 3'd1 : (agec == 3'd0 ? 3'd0 : 3'd5);
  // in cycle t, agec is the age of c = t-1 (written at edge t from the observation of c-1)
  wire win = org || (agec >= 3'd1 && agec <= 3'd4);
  // ---- L9: P_this of the next scheduled checkpoint (code P - 8) ----
  reg [2:0] pt = 3'd4;
  always @(posedge clk)
    if (!a_rs) pt <= 3'd4;
    else if (org_r) pt <= 3'd4;                 // STREAM: P_this of the first checkpoint is 12 (C5)
    else if (org_arm) pt <= cfg0_c[11:9];       // BOOT: P_BOOT held in b (C5, §13.1)
    else if (a_in && a_cp) pt <= a_cpw0[8:6];   // P_next of this checkpoint is P_this of the next one
  wire [4:0]  pexp = {2'd0, pt} + 5'd8;
  wire [31:0] pmask = (32'd1 << pexp) - 32'd1;
  wire [31:0] cshift = cnt_c >> pexp;
  wire on_grid = (cnt_c & pmask) == 32'd0;
  // ---- closing sequences (tape §8.3, §8.4; L7, L8) ----
  wire end_now = a_obs && !st_p[1] && a_st[1];
  reg  cl_on = 1'b0, cl_ovf = 1'b0;
  reg [3:0] cl_j = 4'd0;
  // closing words are observed from TAPE_END until the next origin (r5: without "!org" the ARM origin's 9 words were
  // checked as closing words 6.. after a complete closing sequence, counterexamples of L7-SEQ and L8-FIT at steps 294 and
  // 206; L8-DONE checks at that origin that the sequence was complete)
  wire on  = end_now || (cl_on && !org);
  wire ovk = end_now ? a_ovf : cl_ovf;
  wire [3:0] j0 = end_now ? 4'd0 : cl_j;
  function [32:0] cexp(input ov, input [3:0] j);  // {valid, mask, value} of closing word j
    if (ov) case (j)
      4'd0: cexp = {1'b1, 16'hFFFF, 16'hEC00}; 4'd1: cexp = {1'b1, 16'h0000, 16'h0000};
      4'd2: cexp = {1'b1, 16'hFFFF, 16'hD000}; 4'd3, 4'd4: cexp = {1'b1, 16'h0000, 16'h0000};
      4'd5: cexp = {1'b1, 16'hFFFF, 16'hF001}; 4'd6: cexp = {1'b1, 16'hFFFF, 16'h0000};
      default: cexp = {1'b0, 32'd0};
    endcase else case (j)
      4'd0: cexp = {1'b1, 16'hFFFF, 16'hD000}; 4'd1, 4'd2: cexp = {1'b1, 16'h0000, 16'h0000};
      4'd3: cexp = {1'b1, 16'hFFFF, 16'hF000}; 4'd4: cexp = {1'b1, 16'h0000, 16'h0000};
      default: cexp = {1'b0, 32'd0};
    endcase
  endfunction
  wire [8:0] cl_bad;
  genvar gi;
  generate for (gi = 0; gi < 9; gi = gi + 1) begin : clw
    wire [32:0] x = cexp(ovk, j0 + gi);
    wire [15:0] w = a_words[16*gi +: 16];
    assign cl_bad[gi] = on && a_obs && gi < a_nw && (!x[32] || (w & x[31:16]) != x[15:0]);
  end endgenerate
  always @(posedge clk)
    if (!a_rs || org) begin cl_on <= 1'b0; cl_j <= 4'd0; end
    else if (a_obs && on) begin cl_on <= 1'b1; cl_ovf <= ovk; cl_j <= j0 + a_nw; end
  wire [3:0] cl_total = cl_ovf ? 4'd7 : 4'd5;
  // occupancy (tape:1090-1092): STREAM q + SRAM FIFO count; BOOT q + REC_WCNT
  wire [10:0] occ_t = {7'd0, a_q} + (a_st[0] ? {1'b0, a_wcnt} : {1'b0, a_count});
  // every word written into the FF queue lies inside its 12 entries (tape:1084-1088): base + n <= 12 in 5 bits. rec_q
  // is 4 bits and wraps, and the bundle observation reads the 12 entries only, so a word put at position 12 or above is
  // lost without trace in the observation; the observed count a_nw = q(t) - base (mod 16) is the written count (<= 9)
  wire [3:0] base_c = q_p - {3'd0, wen_p};
  wire fitq = !a_obs || {1'b0, base_c} + {1'b0, a_nw} <= 5'd12;
  wire [10:0] o_c = {7'd0, q_p} + (stream_c ? {1'b0, count_p} : {1'b0, wcnt_p});
  wire r_c = ren_p && stream_c;
  wire ce_c = cl_p == 3'd0 && q_p == 4'd0 && (stream_c ? (count_p == 10'd0 && !nwv_p && !tbusy_p) : st_p == 2'd3);
  wire [12:0] dlt = m_c ^ m_cm1;
  wire [3:0] dpop = dlt[0] + dlt[1] + dlt[2] + dlt[3] + dlt[4] + dlt[5] + dlt[6] + dlt[7] + dlt[8] + dlt[9] + dlt[10]
                    + dlt[11] + dlt[12];
  // ---- host actions (L1, L2): the host_if action registers (hw/rtl/host_if.ml: each is held one cycle and is the
  // action strobe before refusal gating, so they are a superset of the accepted host actions of tape:452; spacing proved
  // on the superset holds for the actions) and the OP bus valid (hif_pop_now | hif_op_valid) ----
  wire a_scrub;  // @BIND a.u_boundary$chip_scrub_active
  wire opv = a_hopv || a_hpop;
  wire [2:0] nact = {2'd0, opv} + {2'd0, a_harm} + {2'd0, a_hmark} + {2'd0, a_hcfg} + {2'd0, a_hcls};
  wire act = nact != 3'd0;
  reg [6:0] since1 = 7'd64, since2 = 7'd64;   // cycles since the last / the second-last host action (saturating 64)
  always @(posedge clk)
    if (!a_rs) begin since1 <= 7'd64; since2 <= 7'd64; end
    else if (act) begin since2 <= since1 == 7'd64 ? 7'd64 : since1 + 7'd1; since1 <= 7'd1; end
    else begin since1 <= since1 == 7'd64 ? 7'd64 : since1 + 7'd1; since2 <= since2 == 7'd64 ? 7'd64 : since2 + 7'd1; end
  // cycles since R (0 in R; saturating at 300); R = the first cycle with rst_sync_n = 1
  reg [8:0] rc = 9'd0;
  reg       rs_q = 1'b0;
  always @(posedge clk) begin
    rs_q <= a_rs;
    rc <= !a_rs ? 9'd0 : (rc == 9'd300 ? 9'd300 : rc + 9'd1);
  end
  wire inR = a_rs && !rs_q;
  // cover helpers (round 2, item 5): previous CS_n, CNT of c-1, age of c-1, an overflow-ended tape since the last R
  reg        cs_p = 1'b1, ovf_end = 1'b0;
  reg [31:0] cnt_cm1 = 32'd0;
  reg [2:0]  agec_p = 3'd0;
  reg [8:0]  wp_p = 9'd0;
  wire [8:0] a_wp;   // @BIND a.u_recorder$rec_wp
  always @(posedge clk) begin
    cs_p <= ui_a[6]; cnt_cm1 <= cnt_c; agec_p <= agec; wp_p <= a_wp;
    ovf_end <= !a_rs ? 1'b0 : (end_now && a_ovf) ? 1'b1 : org_r ? 1'b0 : ovf_end;
  end
  wire ce_now = a_cl == 3'd0 && a_q == 4'd0 && (!a_st[0] ? (a_count == 10'd0 && !a_nwv && !a_tbusy) : a_st == 2'd3);
  wire rwin = a_rs && rs_q ? rc <= 9'd255 : inR;   // R ... R + 255 (rc counts from R + 1 = 1)
  // ---- T4-G (t4.md T4-G, reading T4-R2: |B(c)| from spec quantities, not from the recorder's count; tape:509-516, 534,
  // 591-598, 612-616, 629-630, 752-781, 906-920, 933-939). Values of cycle c, read at t = c+1 with the bundle of c. ----
  wire [8:0] cfg1;      // @BIND a.u_host_if$hif_rec_cfg1
  reg  [8:0] cfg1_c = 9'd0;
  reg        opv_c = 1'b0, mark_c = 1'b0, rcfg_c = 1'b0, hcls_c = 1'b0, inR_c = 1'b0;
  always @(posedge clk) begin
    cfg1_c <= cfg1; opv_c <= opv; mark_c <= a_hmark; rcfg_c <= a_hcfg; hcls_c <= a_hcls; inR_c <= inR;
  end
  // origins from the spec's state machine (tape:477-481, 886-890, 951-960): R is the first cycle out of reset; an
  // accepted ARM in c is the only way from STATE 2/3 in c to a tape cycle (STATE 0/1 at c+1)
  wire g_orr = a_in && inR_c;
  wire g_orb = a_in && st_p[1];
  wire g_org = g_orr || g_orb;
  // the pair setting held in c (REC_CFG1 [0] PAIR_EN, [4:1] PAIR_A, [8:5] PAIR_B; isa A.10.3; tape:610-616) and after c
  function [8:0] pset(input [8:0] x); pset = x[0] ? {1'b1, x[8:1]} : 9'd0; endfunction
  wire [12:0] pbits = (13'd1 << cfg1_c[4:1]) | (13'd1 << cfg1_c[8:5]);
  wire        pair_on = cfg1_c[0] && cfg1_c[4:1] != cfg1_c[8:5] && cfg1_c[4:1] <= 4'd12 && cfg1_c[8:5] <= 4'd12;
  // I = c - (cycle of the previous timed record) (tape:593; every record of a bundle is timed, tape:491-497)
  reg [15:0] ig = 16'd1;
  reg        gapok = 1'b1;   // every interval of the current tape so far within the spec's bound 2^15 + 4 (tape:499-505)
  // the checkpoint schedule from spec quantities: P_this chain (tape:777-781), window (tape:752-760)
  reg [2:0] ptg = 3'd4;
  reg [2:0] ageg = 3'd0;
  wire        g_win = g_org || (ageg >= 3'd1 && ageg <= 3'd4);
  wire [4:0]  pexg = {2'd0, ptg} + 5'd8;
  wire        g_grid = (cnt_c & ((32'd1 << pexg) - 32'd1)) == 32'd0;
  wire        g_cp = g_grid && !g_win;
  wire        g_short = ig <= 16'd2047 && (dpop == 4'd1 || (pair_on && dlt == pbits));
  wire [1:0]  g_np = dlt == 13'd0 ? 2'd0 : g_short ? 2'd1 : 2'd2;
  wire        g_pchg = rcfg_c && pset(cfg1) != pset(cfg1_c);
  wire [1:0]  g_nh = (opv_c || mark_c) ? 2'd3 : g_pchg ? 2'd2 : 2'd0;
  wire [3:0]  g_n = {2'd0, g_np} + {2'd0, g_nh} + (g_cp ? 4'd3 : 4'd0);
  wire [2:0]  g_kind = {1'b0, g_np};
  wire [2:0]  cpng = stream_c ? cfg0_c[8:6] : cfg0_c[11:9];
  always @(posedge clk)
    if (!a_rs) begin ig <= 16'd1; gapok <= 1'b1; ptg <= 3'd4; ageg <= 3'd0; end
    else if (a_obs) begin
      ig <= (a_in && (g_org || g_n != 4'd0)) ? 16'd1 : (ig == 16'hFFFF ? 16'hFFFF : ig + 16'd1);
      gapok <= g_org ? 1'b1 : gapok && ig <= 16'd32772;
      ptg <= g_orr ? 3'd4 : g_orb ? cfg0_c[11:9] : (a_in && g_cp) ? cpng : ptg;
      ageg <= g_orb ? 3'd1 : (ageg >= 3'd1 && ageg <= 3'd4) ? ageg + 3'd1 : (ageg == 3'd0 ? 3'd0 : 3'd5);
    end
  // the closing words by the spec's reason of the end (tape:906-911): RECCLOSE in e (reason 00) or overflow (01)
  reg  clg_on = 1'b0, clg_ovf = 1'b0;
  reg [3:0] clg_j = 4'd0;
  wire on_g  = end_now || (clg_on && !g_org);
  wire ovk_g = end_now ? !hcls_c : clg_ovf;
  wire [3:0] j0g = end_now ? 4'd0 : clg_j;
  wire [8:0] clg_bad;
  generate for (gi = 0; gi < 9; gi = gi + 1) begin : clwg
    wire [32:0] x = cexp(ovk_g, j0g + gi);
    wire [15:0] w = a_words[16*gi +: 16];
    assign clg_bad[gi] = on_g && a_obs && gi < a_nw && (!x[32] || (w & x[31:16]) != x[15:0]);
  end endgenerate
  always @(posedge clk)
    if (!a_rs || g_org) begin clg_on <= 1'b0; clg_j <= 4'd0; end
    else if (a_obs && on_g) begin clg_on <= 1'b1; clg_ovf <= ovk_g; clg_j <= j0g + a_nw; end
`ifdef CHK_L1
  // HOSTTIMING (hif_terms.md E1-E7 on the pads, the same text as hif_mon.svh; isa A.2.2, A.11)
  reg       hm_pcs = 1'b1, hm_psck = 1'b0, hm_pmo = 1'b0, hm_pe_sck = 1'b0, hm_pr_sck = 1'b0;
  reg [3:0] hm_t_rsck = 4'd15, hm_t_fcs = 4'd15, hm_t_rcs = 4'd15;
  wire      hm_e_sck = ui_a[7] != hm_psck;
  wire      hm_r_sck = ui_a[7] && !hm_psck;
  wire      hm_e_cs  = ui_a[6] != hm_pcs;
  wire      hm_f_cs  = !ui_a[6] && hm_pcs;
  wire      hm_r_cs  = ui_a[6] && !hm_pcs;
  always @(posedge clk) begin
    hm_pcs <= ui_a[6]; hm_psck <= ui_a[7]; hm_pmo <= ui_a[5]; hm_pe_sck <= hm_e_sck; hm_pr_sck <= hm_r_sck;
    hm_t_rsck <= hm_r_sck ? 4'd1 : (hm_t_rsck == 4'd15 ? 4'd15 : hm_t_rsck + 4'd1);
    hm_t_fcs  <= hm_f_cs  ? 4'd1 : (hm_t_fcs  == 4'd15 ? 4'd15 : hm_t_fcs  + 4'd1);
    hm_t_rcs  <= hm_r_cs  ? 4'd1 : (hm_t_rcs  == 4'd15 ? 4'd15 : hm_t_rcs  + 4'd1);
  end
`endif
`ifdef FORMAL
`ifdef INIT_RESET
  always @(*) if ($initstate) assume (!rst_n);  // @ASSUME-RESET
`endif
`ifdef CHK_L1
`ifndef NO_HOSTTIMING
  always @(*) if (hm_e_sck) assume (!hm_pe_sck);                                   // @ASSUME-HOSTTIMING E1
  always @(*) if (hm_r_sck) assume (hm_t_rsck >= 4'd8);                            // @ASSUME-HOSTTIMING E2
  always @(*) if (hm_r_sck) assume (ui_a[5] == hm_pmo);                            // @ASSUME-HOSTTIMING E3 setup
  always @(*) if (hm_pr_sck) assume (ui_a[5] == hm_pmo);                           // @ASSUME-HOSTTIMING E3 hold
  always @(*) if (hm_r_sck) assume (!hm_f_cs && hm_t_fcs >= 4'd8);                 // @ASSUME-HOSTTIMING E4
  always @(*) if (hm_r_cs) assume (!hm_r_sck && hm_t_rsck >= 4'd4);                // @ASSUME-HOSTTIMING E5
  always @(*) if (hm_f_cs) assume (hm_t_rcs >= 4'd8);                              // @ASSUME-HOSTTIMING E6
  always @(*) if (hm_e_cs) assume (!ui_a[7] && !hm_psck);                          // @ASSUME-HOSTTIMING E7
`endif
  always @(*) if (a_rs) assert (nact <= 3'd1);                                     // @L1-ONE
  always @(*) if (a_rs && act) assert (since1 >= 7'd4);                            // @L1-GAP4
  always @(*) if (a_rs && act) assert (since2 >= 7'd64);                           // @L1-W64
`endif
`ifdef CHK_L2
  always @(*) if (rwin) assert (!opv);                                             // @L2-A
  always @(*) if (rwin) assert (a_scrub);                                          // @L2-B
  always @(*) if (inR) assert (!act);                                              // @L2-C
`endif
`ifdef CHK_T4
  always @(*) if (a_rs) assert (xp_gen);                                        // @T4-P-GEN
  always @(*) if (a_rs) assert (xp_word);                                       // @T4-P-WORD
  always @(*) if (a_rs) assert (xp_occok);                                      // @T4-P-OCC
  always @(*) if (a_rs && a_wen && a_st[0]) assert (a_addr == xp_del[8:0] && xp_del < 11'd512);  // @T4-P-ADDR
  always @(*) if (a_rs && a_st[0]) assert ({1'b0, a_wcnt} == xp_del);        // @T4-P-WCNT
  always @(*) if (a_rs) assert (fitq);                                         // @T4-P-FIT
`endif
`ifdef CHK_T4G
  always @(*) if (g_orr) assert (a_nw == 4'd5 && a_kind == 3'd3);                 // @T4-G-ORG
  always @(*) if (g_orb) assert (a_nw == 4'd9 && a_kind == 3'd4);                 // @T4-G-ORG
  always @(*) if (a_in && !g_org && gapok) assert (a_nw == g_n && a_kind == g_kind && a_hlen == g_nh && a_cp == g_cp);  // @T4-G-N
  always @(*) if (a_obs && !a_in && !on_g) assert (a_nw == 4'd0);                 // @T4-G-END
  always @(*) if (a_rs) assert (clg_bad == 9'd0);                                 // @T4-G-END
`endif
`ifdef CHK_L3
  always @(*) if (a_in && win) assert (!a_cp);                                  // @L3-W
`endif
`ifdef CHK_L4
  always @(*) if (a_in && !org_arm) assert (a_nw <= 4'd8);                      // @L4-8
  always @(*) if (org_arm) assert (a_nw == 4'd9 && q_p == 4'd0 && a_wcnt == 10'd0);  // @L4-9
`endif
`ifdef CHK_L5
  always @(*) if (a_in && a_nw != 4'd0 && !org) assert (occ_t <= (stream_c ? 11'd517 : 11'd505));  // @L5-RES
  always @(*) if (a_rs) assert (a_q <= 4'd12);                                  // @L5-FF
  always @(*) if (a_rs) assert (fitq);                                         // @L5-FF
`endif
`ifdef CHK_L6
  always @(*) if (a_rs) assert (lf_gen && lf_word && lf_occok);                 // @L6-FFQ
  always @(*) if (a_rs) assert (ls_gen && ls_word && ls_occok);                 // @L6-SRAM
`endif
`ifdef CHK_L7
  always @(*) if (ovk) assert (cl_bad == 9'd0);                                 // @L7-SEQ
  always @(*) if (a_obs && !a_in && !on) assert (a_nw == 4'd0);                 // @L7-STOP
  always @(*) if (a_rs && cl_on && cl_ovf && !org) assert (a_st[1] && a_ovf);  // @L7-STOP
`endif
`ifdef CHK_L8
  always @(*) if (!ovk) assert (cl_bad == 9'd0);                                // @L8-FIT
  always @(*) if (a_rs) assert (fitq);                                         // @L8-FIT
  always @(*) if (a_rs) assert (a_q <= 4'd12 && occ_t <= (a_st[0] ? 11'd512 : 11'd524));  // @L8-CAP
  always @(*) if (org_arm) assert (!cl_on || cl_j == cl_total);                 // @L8-DONE
`endif
`ifdef CHK_L9
  always @(*) if (a_in && !org) assert (a_cp == (on_grid && !win));            // @L9-SCHED
  wire [2:0] cpn = stream_c ? cfg0_c[8:6] : cfg0_c[11:9];   // P_next of a checkpoint in c (P_STREAM or P_BOOT)
  // one line, so the tag is on the line SBY reports (r3, r4b: the audit's counterexample was reported "not tagged")
  always @(*) if (a_in && a_cp) assert (a_cpw0[11:9] == pt && a_cpw0[5:0] == cshift[5:0] && a_cpw0[8:6] == cpn);  // @L9-FIELDS
`endif
`ifdef CHK_L10
  always @(*) if (org_arm) assert (st_p[1] && ce_c);                            // @L10-ARM
`endif
`ifdef COVER_JOB
`ifdef INIT_RESET
  always @(*) cover (!$initstate && rst_n);  // @COVER-RESET
`endif
`ifdef CHK_L1
  always @(*) cover (a_rs && hm_r_sck && !ui_a[6]);                                // @COVER-HOSTTIMING
  always @(*) cover (a_rs && act && since1 == 7'd4);                               // @COVER-PAIR
  always @(*) cover (a_rs && a_hcls);                                              // @COVER-RECCLOSE
  always @(*) cover (a_rs && a_harm);                                              // @COVER-ARMSTROBE
`endif
`ifdef CHK_L2
  always @(*) cover (rwin && !ui_a[6] && rs_q && rc == 9'd255);                    // @COVER-WEND
  always @(*) cover (a_rs && opv && rc >= 9'd256);                                 // @COVER-AFTER
`endif
`ifdef CHK_L1
  always @(*) cover (a_rs && opv);                                                 // @COVER-L1-OP
  always @(*) cover (a_rs && a_hmark);                                             // @COVER-L1-MARK
  always @(*) cover (a_rs && a_hcfg);                                              // @COVER-L1-RECCFG
`endif
`ifdef CHK_L2
  always @(*) cover (rwin && !ui_a[6] && cs_p);                                    // @COVER-BUSYFRAME
`endif
`ifdef CHK_L3
  always @(*) cover (org_r && on_grid);                                            // @COVER-L3-WIN-R
  always @(*) cover (a_in && agec >= 3'd1 && agec <= 3'd4 && on_grid);             // @COVER-L3-WIN-B
  always @(*) cover (a_in && agec == 3'd5 && agec_p == 3'd4 && on_grid && a_cp);   // @COVER-AFTER-WIN
`endif
`ifdef CHK_L4
  always @(*) cover (a_in && a_nw == 4'd8);                                        // @COVER-L4-EIGHT
  always @(*) cover (org_arm);                                                     // @COVER-L4-NINE
  always @(*) cover (a_in && a_nw == 4'd7 && a_hlen == 2'd2 && a_cp);              // @COVER-SEVEN-PAIR
`endif
`ifdef CHK_L5
  always @(*) cover (a_in && !org && a_nw != 4'd0 && occ_t == (stream_c ? 11'd517 : 11'd505));  // @COVER-L5-AT-CAP7
  always @(*) cover (end_now && a_ovf && o_c - {10'd0, r_c} + {7'd0, g_n} == (stream_c ? 11'd518 : 11'd506));  // @COVER-REFUSE
`endif
`ifdef CHK_L6
  always @(*) cover (a_rs && wp_p == 9'd511 && a_wp == 9'd0);                      // @COVER-L6-WRAP
  always @(*) cover (a_rs && a_q == 4'd12);                                        // @COVER-L6-FULL12
  always @(*) cover (r_c && !wen_p && q_p != 4'd0 && a_wen);                       // @COVER-READWRITE
`endif
`ifdef CHK_L7
  always @(*) cover (end_now && a_ovf);                                            // @COVER-L7-OVF
  always @(*) cover (end_now && a_ovf && q_p == 4'd12);                            // @COVER-OVF-FULLQ
  always @(*) cover (org_arm && ovf_end);                                          // @COVER-REARM
`endif
`ifdef CHK_L8
  always @(*) cover (end_now && q_p == 4'd12);                                     // @COVER-CLOSE-FULLQ
  always @(*) cover (cl_on && occ_t == (a_st[0] ? 11'd512 : 11'd524));             // @COVER-CLOSE-ATCAP
`endif
`ifdef CHK_L9
  always @(*) cover (a_in && !org && a_cp && cnt_c == 32'd0 && cnt_cm1 == 32'hFFFFFFFF);  // @COVER-L9-WRAP
  always @(*) cover (a_in && a_cp && a_cpw0[8:6] != a_cpw0[11:9]);                 // @COVER-L9-PCHANGE
  always @(*) cover (a_in && a_cp);                                                // @COVER-L9-CP
`endif
`ifdef CHK_L10
  always @(*) cover (org_arm && st_p == 2'd2);                                     // @COVER-ARM2
  always @(*) cover (org_arm && st_p == 2'd3);                                     // @COVER-ARM3
  always @(*) cover (a_rs && a_harm && a_st == 2'd2 && !ce_now);                   // @COVER-L10-REFUSED
`endif
`ifdef COVER_BOOT
  always @(*) cover (a_rs && a_wen && a_st[0]);                                 // @COVER-BOOTW
  always @(*) cover (org_arm);                                                  // @COVER-NINE
  always @(*) cover (a_in && agec >= 3'd1 && agec <= 3'd4 && on_grid);          // @COVER-WIN-B
`endif
`ifdef COVER_T4
  always @(*) cover (a_in && (a_kind == 3'd1 || a_kind == 3'd2) && a_hop && a_cp);  // @COVER-THREE
  always @(*) cover (end_now && !a_ovf && ((dpop >= 4'd3 && q_p - {3'd0, wen_p} >= 4'd11) ||
                     (dlt != 13'd0 && (q_p - {3'd0, wen_p} >= 4'd12 || o_c - {10'd0, r_c} >= 11'd517))));  // @COVER-RECCLOSE-FULL
  always @(*) cover (a_rs && a_take);                                           // @COVER-TAKE
  always @(*) cover (end_now && a_ovf);                                         // @COVER-OVF
  always @(*) cover (a_in && a_nw == 4'd8);                                     // @COVER-EIGHT
  always @(*) cover (a_in && !org && a_cp && cnt_c == 32'd0);                   // @COVER-WRAP
  always @(*) cover (a_in && a_cp && a_cpw0[8:6] != a_cpw0[11:9]);              // @COVER-PCHANGE
  always @(*) cover (a_rs && a_q == 4'd12);                                     // @COVER-FULL12
  always @(*) cover (org_r && on_grid);                                         // @COVER-WIN-R
`endif
`ifdef COVER_CAP
  always @(*) cover (a_in && !org && a_nw != 4'd0 && occ_t == 11'd517);         // @COVER-AT-CAP7
`endif
`endif
`endif
// ---- Round 4 strengthening lemmas (W7-F4, role 壬; ROUND4.md item 2; EFFORT.txt F4 and its round-4 addendum).
// Appended after every property line (no line above moved). Each lemma is an assertion with its own tag (@T4-L-*,
// @L6-L-*, @T4G-L-*), proven in the same SBY job as the property it supports (an SBY PASS proves every assertion of
// the job); never an assume, never under a property's or an audit's tag. Monitor-internal registers of the prefix
// checkers (xp, lf, ls: K, gen, del, shw, shv) are bound by f4_pin.py @IBIND (README 14.5 item 6). One lemma define per
// job: T4P_LEMMAS (with CHK_T4), L6_LEMMAS (with CHK_L6), T4G_LEMMAS (with CHK_T4G). Spec lines: the FF queue of 12 entries, a bundle written at
// consecutive tail positions, the head to the record SRAM under h (tape:1084-1088, 1146-1148); the STREAM SRAM FIFO
// and DOUT (NWV) up to the serializer's take, nothing read in BOOT (tape:1146-1167); occupancy o = q + count (+ NWV)
// (tape:1090-1092); ARM only with CHAIN_EMPTY (tape:1093-1097, 1104).
`ifdef T4P_LEMMAS
  wire [10:0]  xp_K;   // @IBIND xp.K
  wire [10:0]  xp_g;   // @IBIND xp.gen
  wire [10:0]  xp_d;   // @IBIND xp.del
  wire [15:0]  xp_sw;  // @IBIND xp.shw
  wire         xp_sv;  // @IBIND xp.shv
  wire [191:0] lp_ffq = {a_f11, a_f10, a_f9, a_f8, a_f7, a_f6, a_f5, a_f4, a_f3, a_f2, a_f1, a_f0};
  wire [10:0]  lp_old = xp_g - xp_d;                          // words in flight before this cycle's entries
  wire [10:0]  lp_nn  = {1'b0, a_count} + {10'd0, a_nwv};     // of them: in DOUT and in the STREAM SRAM FIFO
  wire [10:0]  lp_x   = xp_K - xp_d;                          // place of word K among the words in flight
  wire [10:0]  lp_fx  = lp_x - lp_nn;                         // its FF-queue position when it is in the queue
  wire [191:0] lp_sh  = lp_ffq >> {lp_fx[3:0], 4'd0};
`endif
`ifdef L6_LEMMAS
  wire [10:0]  lf_K;   // @IBIND lf.K
  wire [10:0]  lf_g;   // @IBIND lf.gen
  wire [10:0]  lf_d;   // @IBIND lf.del
  wire [15:0]  lf_sw;  // @IBIND lf.shw
  wire         lf_sv;  // @IBIND lf.shv
  wire [10:0]  ls_K;   // @IBIND ls.K
  wire [10:0]  ls_g;   // @IBIND ls.gen
  wire [10:0]  ls_d;   // @IBIND ls.del
  wire [15:0]  ls_sw;  // @IBIND ls.shw
  wire         ls_sv;  // @IBIND ls.shv
  wire [191:0] l6_ffq = {a_f11, a_f10, a_f9, a_f8, a_f7, a_f6, a_f5, a_f4, a_f3, a_f2, a_f1, a_f0};
  wire [10:0]  l6_x   = lf_K - lf_d;                          // FF-queue position of word K while it is in the queue
  wire [191:0] l6_sh  = l6_ffq >> {l6_x[3:0], 4'd0};
`endif
// T4G_LEMMAS (with CHK_T4G): the spec-side trackers of T4-G (closing words by the reason of the end, tape:906-920;
// the interval I, tape:593, 499-505; the P_this chain, tape:777-781; the BOOT window age, tape:752-760) equal the
// recorder's registers they model (rec_close_left, rec_ovf_q, rec_ivl, rec_p_sched, rec_arm_cnt, rec_prev_m).
`ifdef T4G_LEMMAS
  wire [12:0]  g_pm;   // @BIND a.u_recorder$rec_prev_m
  wire [15:0]  g_ivl;  // @BIND a.u_recorder$rec_ivl
  wire [2:0]   g_psch; // @BIND a.u_recorder$rec_p_sched
  wire [2:0]   g_armc; // @BIND a.u_recorder$rec_arm_cnt
  reg  [15:0]  g_ivl_p = 16'd0;
  reg  [2:0]   g_psch_p = 3'd4, g_armc_p = 3'd0;
  always @(posedge clk) begin
    g_ivl_p <= g_ivl; g_psch_p <= g_psch; g_armc_p <= g_armc;
  end
`endif
`ifdef FORMAL
`ifdef T4P_LEMMAS
  always @(*) if (a_rs) assert (a_q <= 4'd12 && (a_cl == 3'd0 || a_st[1]) && (!a_ovf || a_st[1]));            // @T4-L-Q
  always @(*) if (a_rs && a_st[0]) assert (a_count == 10'd0 && !a_nwv);                         // @T4-L-BOOT0
  always @(*) if (a_rs && rs_q) assert (lp_old == {7'd0, base_c} + lp_nn);                      // @T4-L-OCC
  always @(*) if (a_rs && rs_q && a_nwv && lp_x == 11'd0) assert (xp_sv && xp_sw == a_dout);    // @T4-L-DOUT
  always @(*) if (a_rs && rs_q && lp_x >= lp_nn && lp_x < lp_old) assert (xp_sv && xp_sw == lp_sh[15:0]);  // @T4-L-FFQ
`endif
`ifdef L6_LEMMAS
  always @(*) if (a_rs) assert (a_q <= 4'd12 && (a_cl == 3'd0 || a_st[1]) && (!a_ovf || a_st[1]));            // @L6-L-Q
  always @(*) if (a_rs && a_st[0]) assert (a_count == 10'd0 && !a_nwv);                         // @L6-L-BOOT0
  always @(*) if (a_rs && rs_q) assert (lf_g - lf_d == {7'd0, base_c});                         // @L6-L-FOCC
  always @(*) if (a_rs && rs_q && l6_x < {7'd0, base_c}) assert (lf_sv && lf_sw == l6_sh[15:0]);  // @L6-L-FFQ
  always @(*) if (a_rs && rs_q) assert (ls_g - ls_d == {1'b0, a_count} + {10'd0, a_nwv});       // @L6-L-SOCC
  always @(*) if (a_rs && rs_q && a_nwv && ls_K == ls_d) assert (ls_sv && ls_sw == a_dout);     // @L6-L-DOUT
`endif
`ifdef T4G_LEMMAS
  always @(*) if (a_rs && a_ovf) assert (a_st[1]);                                              // @T4G-L-OVF
  always @(*) if (a_rs && rs_q && a_st[1] && !end_now) assert (clg_on);                         // @T4G-L-ST
  always @(*) if (a_rs && rs_q && !clg_on) assert (cl_p == 3'd0 && (end_now || a_cl == 3'd0));  // @T4G-L-CL0
  always @(*) if (a_rs && rs_q && clg_on && !g_org) assert (clg_ovf == a_ovf);                  // @T4G-L-KIND
  always @(*) if (a_rs && rs_q && clg_on && !g_org) assert ({1'b0, clg_j} + {2'd0, cl_p} == (clg_ovf ? 5'd7 : 5'd5));  // @T4G-L-J
  always @(*) if (a_rs && rs_q) assert (g_pm == m_c);                                           // @T4G-L-PM
  always @(*) if (a_rs && rs_q) assert (ageg == g_armc_p);                                      // @T4G-L-AGE
  always @(*) if (a_rs && rs_q) assert (ptg == g_psch_p);                                       // @T4G-L-PT
  always @(*) if (a_rs && rs_q && a_in && !g_org && gapok) assert (ig == g_ivl_p);              // @T4G-L-IG
`endif
`endif
// ---- Round 5 (W7-F4, role 壬; ROUND5.md item 2, ruling W7-170): the two lemmas the round-4 T4G set left out (both are
// in the T4P and L6 sets: q <= 12 in @T4-L-Q / @L6-L-Q; the observer's copy of q, read there as the top's q_p in
// base_c). Round-4 k-induction CTI (raw/r4lem.txt, t4g_lem_kind): @T4-G-END from the bundle observer's q_p = 14 > 12.
// Assertions with their own tags, proven in the same SBY job as T4-G; no assume; appended, no earlier line moved.
// q <= 12: the FF queue has 12 entries (tape:1084-1088). bun_a.q_p is the observer's register of q of c (w7f4_bun.sv),
// bound by f4_pin.py @IBIND; it equals the top's q_p (both q of the cycle before).
`ifdef T4G_LEMMAS
  wire [3:0]   g_bq;   // @IBIND bun_a.q_p
`ifdef FORMAL
  always @(*) if (a_rs) assert (a_q <= 4'd12);                                  // @T4G-L-Q
  always @(*) assert (g_bq == q_p);                                             // @T4G-L-BQ
`endif
`endif
endmodule

// F-SELF-b monitor and statement (W7-F5, role 壬; statement props/fself_b.md; W7-F5B: (NM) for every violation).
// Included by both bindings of F-SELF-b, so that both check the same text:
//   props/w7f5_fsb_top.sv  the isolation view V-SHD (the unit alone, driven as the isolated model of isa §8.14);
//   props/w7f5_fsbp.svh    the product view (the whole chip; W定5 (e) plants, DISPATCH-B item 4).
// Moved here unchanged from w7f5_fsb_top.sv at 2e3f64aa (lemma set S2) except: (NM) for every violation (@FSB-NM-EVERY,
// the earliest-deadline-first obligation queue below; fself_b.md (NM), reading F5-B7); the first-violation form
// @FSB-NM is kept as it was.
// The including scope declares, before the `include, in the timing of the isolated model (cycle c = the cycle the
// monitor judges; one evaluation per clock edge):
//   clk; E, L [7:0] (free constants); od0 (VPIN_OD of the pin, constant); ph [1:0] (0 before u, 1 in u, 2 after u);
//   s_in = s(c), s_q = s(c-1); out_q, oe_q = the pin's latches as held in c (md); mn_out, mn_oe = the latches after c's
//   writes (mn); rep_now = the unit reports a LATE or an EXTRA of the pin in cycle c; fw_now = it reports an FW of the
//   pin's core in c (read by the supporting assertion only).
// Tags: @FSB-NF, @FSB-NM, @FSB-NM-EVERY (statement); @FSB-NOFW, @FSB-PREOVL (supporting, under ifndef
// FSB_STATEMENT_ONLY); @ASSUME-SPACING with @COVER-SPACING (in w7f5_fsbp_cov.svh for the product view, define FSBP).
  localparam [1:0] NONE = 2'd0, EDGE = 2'd1, LEVEL = 2'd2, REL = 2'd3;  // monitor kinds (not the unit's K codes)

  // ---- MD (isa §8.4.1) and the model event of cycle c (isa §8.4.2) ----
  wire md_drv = od0 ? (oe_q & ~out_q) : oe_q;
  wire md_lvl = od0 ? 1'b0 : out_q;
  wire mn_drv = od0 ? (mn_oe & ~mn_out) : mn_oe;
  wire mn_lvl = od0 ? 1'b0 : mn_out;
  wire ev_l = ~md_drv & mn_drv;
  wire ev_e = md_drv & mn_drv & (md_lvl != mn_lvl);
  wire ev_r = md_drv & ~mn_drv;
  wire chg = (s_in != s_q);
  wire [9:0] W1 = 10'd3 + {2'b00, L};                     // λ + L
  wire [9:0] WC = (E > 8'd3) ? {2'b00, E} - 10'd3 : 10'd0; // max(E − λ, 0)

  // ---- the premise (PRE), fself_b.md: consecutive model events at least λ + L apart; the START LEVEL counts (F5-B1)
  wire ev_now = (ph == 2'd1) ? mn_drv : (ph == 2'd2) ? (ev_l | ev_e | ev_r) : 1'b0;
  reg sp_valid = 1'b0;
  reg [8:0] sp_cnt = 9'd0;  // cycles since the last event
  always @(posedge clk) begin
    sp_valid <= sp_valid | ev_now;
    sp_cnt <= ev_now ? 9'd1 : (sp_cnt == 9'd511 ? 9'd511 : sp_cnt + 9'd1);
  end
`ifndef FSB_NO_SPACING
  always @(*) if (ev_now && sp_valid) assume ({1'b0, sp_cnt} >= W1);  // @ASSUME-SPACING
`endif

  // ---- monitor state (isa §8.5): the pending prediction, the claim (an unexplained change held, isa §8.5.4),
  // the first violation and its deadline ----
  reg [1:0] p_k = NONE;
  reg p_y = 1'b0;
  reg [8:0] p_a = 9'd0;      // c − t
  reg c_on = 1'b0;
  reg c_lvl = 1'b0;          // the level the claimed change went to
  reg [8:0] c_a = 9'd0;      // c − e
  reg v_seen = 1'b0, v_done = 1'b0, r_seen = 1'b0;
  reg [9:0] v_left = 10'd0;  // cycles from now to the first violation's deadline

  reg [1:0] k1; reg y1; reg [8:0] a1; reg con1; reg cl1; reg [8:0] ca1;
  reg used, vio, ovl;
  reg [9:0] dl;
  reg cv_acc_edge, cv_acc_claim, cv_late_edge, cv_extra_edge, cv_lvl_ok, cv_lvl_late, cv_rel_extra, cv_rel_claim,
      cv_claim_exp, cv_second;
  always @(*) begin
    k1 = p_k; y1 = p_y; a1 = p_a; con1 = c_on; cl1 = c_lvl; ca1 = c_a;
    used = 1'b0; vio = 1'b0; ovl = 1'b0; dl = 10'h3FF;
    cv_acc_edge = 1'b0; cv_acc_claim = 1'b0; cv_late_edge = 1'b0; cv_extra_edge = 1'b0; cv_lvl_ok = 1'b0;
    cv_lvl_late = 1'b0; cv_rel_extra = 1'b0; cv_rel_claim = 1'b0; cv_claim_exp = 1'b0; cv_second = 1'b0;
    if (ph == 2'd1) begin
      // cycle u, START (isa:7433-7435): LEVEL(mn) with reference u if the model drives the pin, else nothing; changes
      // of s in cycle u are ignored
      con1 = 1'b0;
      if (mn_drv) begin k1 = LEVEL; y1 = mn_lvl; a1 = 9'd0; end
      else k1 = NONE;
    end else if (ph == 2'd2) begin
      // (A) the pending prediction takes this cycle's change (attribution, isa:7279-7292)
      case (p_k)
        EDGE: begin  // isa §8.5.1: exactly one change, to y, within [t+λ−E, t+λ+L]
          if (chg) begin
            used = 1'b1; k1 = NONE;
            if (s_in == p_y && {1'b0, p_a} + {2'b00, E} >= 10'd3) cv_acc_edge = 1'b1;
            else begin vio = 1'b1; cv_extra_edge = 1'b1; if (W1 - {1'b0, p_a} < dl) dl = W1 - {1'b0, p_a}; end
          end else if ({1'b0, p_a} >= W1) begin  // LATE: no change to y by t+λ+L
            vio = 1'b1; cv_late_edge = 1'b1; k1 = NONE; dl = 10'd0;
          end
        end
        LEVEL: begin  // isa §8.5.2: s = y in cycle t+λ+L; nothing checked before
          if (chg) used = 1'b1;
          if ({1'b0, p_a} >= W1) begin
            k1 = NONE;
            if (s_in != p_y) begin vio = 1'b1; cv_lvl_late = 1'b1; dl = 10'd0; end
            else cv_lvl_ok = 1'b1;
          end
        end
        REL: begin  // isa §8.5.3: no change before t+λ−E; released from max(t+λ−E, t+1)
          if (chg && {1'b0, p_a} + {2'b00, E} <= 10'd2) begin
            used = 1'b1; vio = 1'b1; cv_rel_extra = 1'b1; k1 = NONE;
            if (W1 - {1'b0, p_a} < dl) dl = W1 - {1'b0, p_a};
          end else if ({1'b0, p_a} + {2'b00, E} >= 10'd2) k1 = NONE;
        end
        default: ;
      endcase
      // (B) an unexplained change (isa §8.5.4): ignored on a released pin; a second one while a claim is pending is a
      // violation (deadline: the first unexplained change's e + WC); else it becomes a claim
      if (chg && !used && md_drv) begin
        if (con1) begin
          vio = 1'b1; cv_second = 1'b1; con1 = 1'b0;
          if (WC - {1'b0, ca1} < dl) dl = WC - {1'b0, ca1};
        end else begin
          con1 = 1'b1; ca1 = 9'd0; cl1 = s_in;
        end
      end
      // (C) a model event with reference t = c (isa §8.4.2); a claim lies in its window iff its age ≤ E − λ (isa:7232-7235)
      if (ev_l | ev_e | ev_r) begin
        if (k1 != NONE) ovl = 1'b1;  // excluded by (PRE) with λ + L (isa:7279-7283); asserted below
        if (ev_l) begin
          con1 = 1'b0; k1 = LEVEL; y1 = mn_lvl; a1 = 9'd0;  // a claim is absorbed (released pin: none can be pending)
        end else if (ev_e) begin
          if (con1 && cl1 == mn_lvl) begin  // the claimed change went to y (s = y): accepted if in the window
            con1 = 1'b0; k1 = NONE;
            if ({1'b0, ca1} + 10'd3 <= {2'b00, E}) cv_acc_claim = 1'b1;  // early arrival accepted
            else begin vio = 1'b1; if (WC - {1'b0, ca1} < dl) dl = WC - {1'b0, ca1}; end
          end else begin
            // a claim the other way is an unmatched change (EXTRA), and the edge is still predicted (isa:7392-7394,
            // S2: lemma set S2 of EFFORT.txt, after the k = 16 CTI of run w7f5-p1)
            if (con1) begin con1 = 1'b0; vio = 1'b1; if (WC - {1'b0, ca1} < dl) dl = WC - {1'b0, ca1}; end
            k1 = EDGE; y1 = mn_lvl; a1 = 9'd0;
          end
        end else begin  // ev_r
          if (con1) begin
            con1 = 1'b0; k1 = NONE;
            if ({1'b0, ca1} + 10'd3 <= {2'b00, E}) cv_rel_claim = 1'b1;  // early release accepted
            else begin vio = 1'b1; if (WC - {1'b0, ca1} < dl) dl = WC - {1'b0, ca1}; end
          end else if (E <= 8'd1) begin
            k1 = REL; y1 = md_lvl; a1 = 9'd0;  // changes before t+λ−E (> t) still to be checked
          end else k1 = NONE;
        end
      end
      // (D) a claim no event can match any more: violation at e + WC (isa:7236-7238)
      if (con1 && {1'b0, ca1} >= WC) begin
        con1 = 1'b0; vio = 1'b1; cv_claim_exp = 1'b1; dl = 10'd0;
      end
    end
  end

  always @(posedge clk) begin
    p_k <= k1; p_y <= y1;
    p_a <= (k1 != NONE) ? ((a1 == 9'd511) ? 9'd511 : a1 + 9'd1) : a1;
    c_on <= con1; c_lvl <= cl1;
    c_a <= con1 ? ((ca1 == 9'd511) ? 9'd511 : ca1 + 9'd1) : ca1;
    r_seen <= r_seen | rep_now;
    if (!v_seen && vio) begin
      v_seen <= 1'b1; v_done <= (dl == 10'd0); v_left <= (dl == 10'd0) ? 10'd0 : dl - 10'd1;
    end else if (v_seen && !v_done) begin
      if (v_left == 10'd0) v_done <= 1'b1; else v_left <= v_left - 10'd1;
    end
  end

  // ---- (NM) for every violation (fself_b.md (NM), reading F5-B7; W7-F5B): each cycle with a violation is one
  // obligation, dl cycles from now to its deadline; each cycle with a report discharges the pending obligation with
  // the earliest deadline (earliest-deadline-first meets every deadline whenever any assignment of reports does); an
  // obligation not discharged by the end of its deadline cycle is a miss. QN = 4 obligations are held; a fifth
  // outstanding one counts as a miss (stronger than the text, F5-B7). Slot i: q_v[i], q_l[10i+9:10i] = cycles left.
  localparam integer QN = 4;
  reg [QN-1:0] q_v = {QN{1'b0}};
  reg [10*QN-1:0] q_l = {10*QN{1'b0}};
  reg [QN:0] qc_v, qd_v;          // candidates of this cycle: the held slots and (index QN) this cycle's violation
  reg [10*QN+9:0] qc_l;
  reg [QN-1:0] qn_v;
  reg [10*QN-1:0] qn_l;
  reg q_found, q_miss, q_ovf, q_put;
  reg [9:0] q_min;
  reg [2:0] q_mi;
  integer qi;
  always @(*) begin
    qc_v = {vio, q_v};
    qc_l = {dl, q_l};
    q_found = 1'b0; q_min = 10'h3FF; q_mi = 3'd0;
    for (qi = 0; qi <= QN; qi = qi + 1)
      if (qc_v[qi] && (!q_found || qc_l[10*qi +: 10] < q_min)) begin
        q_found = 1'b1; q_min = qc_l[10*qi +: 10]; q_mi = qi;
      end
    qd_v = qc_v;
    for (qi = 0; qi <= QN; qi = qi + 1)
      if (rep_now && q_found && q_mi == qi) qd_v[qi] = 1'b0;  // the report of this cycle discharges the earliest
    q_miss = 1'b0;
    for (qi = 0; qi <= QN; qi = qi + 1)
      if (qd_v[qi] && qc_l[10*qi +: 10] == 10'd0) q_miss = 1'b1;  // deadline this cycle, not discharged
    qn_v = {QN{1'b0}}; qn_l = {10*QN{1'b0}};
    for (qi = 0; qi < QN; qi = qi + 1)
      if (qd_v[qi] && qc_l[10*qi +: 10] != 10'd0) begin
        qn_v[qi] = 1'b1; qn_l[10*qi +: 10] = qc_l[10*qi +: 10] - 10'd1;
      end
    q_put = 1'b0; q_ovf = 1'b0;
    if (qd_v[QN] && dl != 10'd0) begin
      for (qi = 0; qi < QN; qi = qi + 1)
        if (!q_put && !qn_v[qi]) begin qn_v[qi] = 1'b1; qn_l[10*qi +: 10] = dl - 10'd1; q_put = 1'b1; end
      if (!q_put) q_ovf = 1'b1;
    end
  end
  always @(posedge clk) begin q_v <= qn_v; q_l <= qn_l; end

  // ---- F-SELF-b (fself_b.md "Statement") ----
  always @(*) if (rep_now) assert (v_seen || vio);  // @FSB-NF
  always @(*) if ((!v_seen && vio && dl == 10'd0) || (v_seen && !v_done && v_left == 10'd0)) assert (r_seen || rep_now);  // @FSB-NM
  always @(*) assert (!q_miss && !q_ovf);  // @FSB-NM-EVERY (every violation by its deadline)
`ifndef FSB_STATEMENT_ONLY
  // the supporting assertions, left out of the minimum-example jobs (they test the statement (NF), (NM) alone: run
  // w7f5-d5, the w1_wide plant failed @FSB-NOFW first at step 4)
  always @(*) assert (!fw_now);  // @FSB-NOFW (supporting: (PRE) excludes overlaps, isa:7279-7283)
  always @(*) if (!v_seen) assert (!ovl);  // @FSB-PREOVL (the monitor's own reading of (PRE): no event meets a pending prediction)
`endif
`ifdef COVER_JOB
`ifndef FSBP
  always @(*) cover (ev_now && sp_valid && {1'b0, sp_cnt} == W1);  // @COVER-SPACING (isolation view; the product view's is in w7f5_fsbp_cov.svh)
`endif
`endif

// P1 binding, part 2 (W7-F1 step 3, role 壬). Statement: test/formal/props/p1.md (committed first, 1cb3426d). Included
// after props/p1.svh (it uses p1.svh's decode wires p1_*) into protoemu_core_view; @N@ = the job's core index.
// Clauses bound here: @P1-W01C (with T-011: TR and k_T free, so TR = 0xFFFF, k_T = 15 is one instance), @P1-W01T,
// @P1-TR0, @P1-POLL (T, PS untouched), @P1-STALL (OUTB autopull, INB/INBC autopush), @P1-STEPEND, @P1-TRAPSTOP,
// @P1-DIVHALT, @P1-HOLD (core 0), and since round 2 (docs/plans/w7-f1/ROUND2.md): @P1-W01W (T_CFG writes during the
// WAIT, isa §7.8.3), @P1-LEARN (core 0 learn OUTB, isa:3055-3058), @P1-PIN with every writer, the value rule and the
// OUTB routing (isa §3.9.1, §3.9.3, isa:7636-7639). Round 3 (docs/plans/w7-f1/ROUND3.md): the learned write's timing
// derived here from the learn slot (isa §8.6.3, not the shadow unit's strobe); @P1-LEARN in every execute cycle and
// with its no-OSR/TX-access part; the T_CFG write derived from the write-config input and the decoded CFGW; the S5
// strengthening lines tagged @P1-S5. @P1-ENG: bound (W7-82), below item 4.
// Bound names (besides p1.svh's):
//   u@N@_tr (16 b)              TR as held; TR(e) is its value in the issue cycle e (isa §3.5.3)
//   u@N@_cfg_k_t (4 b), u@N@_cfg_t_src   T_CFG.k_T, T_CFG.T_SRC as held (isa §2.15.3 row 0x01)
//   env@N@_wcfg, env@N@_wcfg_addr (6 b), env@N@_wcfg_data (16 b)   the write-config OP of core n (isa:417-420 row 2)
//   u@N@_tmr_t (16 b), u@N@_tmr_ps (15 b)   T and the prescaler (isa §3.5.3); u@N@_mi_t_load INIT's T load (core 0)
//   u@N@_cfg_shift_ctl (16 b)   SHIFT_CTL: [10] AUTOPULL, [11] AUTOPUSH (isa:1234-1241); u@N@_osr_cnt OSR_CNT
//   u@N@_vout, u@N@_voe (4 b)   the vpin out / oe latches of core n (isa §3.9.1)
//   e@N@_out_we, e@N@_oe_we     the engine's writes of those latches at the next edge (B1, item 5)
//   u@N@_hold                   a hold cycle (isa §3.1.2); u@N@_mi_init_hold INIT_HOLD (core 0, isa:3477-3479)
//   u@N@_cfg_shadow_a (16 b)    SHADOW_A: [3:0] CHECK, [4] LEARN (core 0; isa:1285-1286); u@N@_mi_mode MODE (1 = SHADOW)
//   u@N@_cfg_be_ctl, u@N@_cfg_be_pins   BE_CTL[0] TX_EN; BE_PINS[1:0] VP_A, [4] DIFF, [5] PKT_MODE (isa:1251, 1271-1274)
//   u@N@_osr (16 b), u@N@_fifo_tx_head (16 b)   OSR and the TX FIFO head (show-ahead), for OUTB's data bit (isa:3024-3033)
//   u@N@_fifo_underrun          UNDERRUN; e@N@_flag_set the engine's flag sets (another UNDERRUN/OVERRUN writer)
//   e@N@_out_we/_out_val, e@N@_oe_we/_oe_val   the engine's latch writes at the next edge
//   env@N@_vis (4 b)            VIS of the vpins after INSEL, s(c) of isa:7024; the sampled level ℓ
//   core 0, learn slots (isa §8.6.3): u@N@_halted (run state HALTED as held), env@N@_op_reset, env@N@_op_mode and
//   env@N@_op_mode_val (an accepted switch-MODE OP and its new MODE), u@N@_cfg_shadow_el (16 b; [15:8] L),
//   u@N@_cfg_vpin_od (16 b; [3:0] OD, isa:1270), e@N@_lrn_slot (the engine's learn-slot tick on VP_A: engine timing,
//   item 5 / B1, as for e@N@_out_we; taken only while the engine-learn condition derived here holds)
// Tags: @P1-<CLAUSE>; @COVER-P1_<N>. Assumes: props/vcore_env.svh.
`ifdef FORMAL
wire p1b_w01 = p1_wait && p1_m == 2'b01;
wire p1b_live = rst_sync_n && !env@N@_op_reset;
// a T_CFG write in c (isa:852 "every T_CFG write, by a write-config OP or a CFGW"; isa:1219; CFGW isa §4.16): derived
// from the write-config input and the decoded CFGW, not from the product's own strobe
wire p1b_tcw = (env@N@_wcfg && env@N@_wcfg_addr == 6'h01) || (p1b_live && u@N@_retire && p1_cfgw && p1_d[5:0] == 6'h01);
// ---- WAIT m = 01 with TR(e) >= 1: one tracked WAIT from its issue cycle e to its retire ----
reg p1b_act = 1'b0, p1b_tsrc_q = 1'b0, p1b_tw_q = 1'b0;
reg [31:0] p1b_cnt_q = 32'd0, p1b_d_q = 32'd0;     // cycles since e (clock units); D(e) = TR(e) * 2^k_T(e)
reg [16:0] p1b_tk_q = 17'd0;                       // delivered ticks in e .. c-1 (tick units)
reg [15:0] p1b_tr_q = 16'd0;
reg [3:0] p1b_k_q = 4'd0;
reg [15:0] p1b_iw_q = 16'd0;                       // the tracked WAIT's word, DOUT(e) (for the @P1-S5 lemma)
wire p1b_new = p1b_live && !p1b_act && u@N@_issue && !u@N@_trap && p1b_w01 && u@N@_tr != 16'd0;
wire p1b_in = p1b_new || p1b_act;                  // cycle c of the tracked WAIT (c >= e)
wire [31:0] p1b_d = p1b_act ? p1b_d_q : ({16'd0, u@N@_tr} << u@N@_cfg_k_t);
wire [31:0] p1b_cnt = p1b_act ? p1b_cnt_q : 32'd0;
wire [16:0] p1b_tk = p1b_act ? p1b_tk_q : 17'd0;
wire [15:0] p1b_tr = p1b_act ? p1b_tr_q : u@N@_tr;
wire p1b_tsrc = p1b_act ? p1b_tsrc_q : u@N@_cfg_t_src;
wire p1b_tw = p1b_act && p1b_tw_q;                 // a T_CFG write took effect in e+1 .. c (isa:1858 exception)
always @(posedge clock) begin
  p1b_act <= p1b_live && p1b_in && !u@N@_retire && !u@N@_trap && !env@N@_op_stop && !u@N@_div_div_halt;
  p1b_d_q <= p1b_d;
  p1b_cnt_q <= p1b_cnt + 32'd1;
  p1b_tk_q <= p1b_tk + {16'd0, u@N@_nco_tick_d};
  p1b_tr_q <= p1b_tr;
  p1b_k_q <= p1b_act ? p1b_k_q : u@N@_cfg_k_t;
  p1b_tsrc_q <= p1b_tsrc;
  p1b_iw_q <= p1b_act ? p1b_iw_q : p1_d;
  p1b_tw_q <= (p1b_act && p1b_tw_q) || p1b_tcw;
end
// clock units (isa:1855-1863): met -> retire (met path); not met and c < e+D-1 -> stall; not met in e+D-1 -> retire
always @(*) if (p1b_live && p1b_in && !p1b_tsrc && !p1b_tw && u@N@_met) assert (u@N@_retire);                          // @P1-W01C
always @(*) if (p1b_live && p1b_in && !p1b_tsrc && !p1b_tw && !u@N@_met && p1b_cnt < p1b_d - 32'd1) assert (u@N@_stall && !u@N@_retire);  // @P1-W01C
always @(*) if (p1b_live && p1b_in && !p1b_tsrc && !p1b_tw && !u@N@_met && p1b_cnt == p1b_d - 32'd1) assert (u@N@_retire);  // @P1-W01C
always @(*) if (p1b_live && p1b_act && !p1b_tsrc && !p1b_tw) assert (p1b_cnt_q < p1b_d_q);                              // @P1-W01C
// tick units (isa:1865-1869): x = cycle of the TR(e)-th delivered tick; timeout retire in x+1 unless met earlier;
// premise: no T_CFG write during the WAIT (isa:1858; the write case is @P1-W01W)
always @(*) if (p1b_live && p1b_in && p1b_tsrc && !p1b_tw && u@N@_met) assert (u@N@_retire);                                       // @P1-W01T
always @(*) if (p1b_live && p1b_in && p1b_tsrc && !p1b_tw && !u@N@_met && p1b_tk < {1'b0, p1b_tr}) assert (u@N@_stall && !u@N@_retire);  // @P1-W01T
always @(*) if (p1b_live && p1b_in && p1b_tsrc && !p1b_tw && !u@N@_met && p1b_tk == {1'b0, p1b_tr}) assert (u@N@_retire);          // @P1-W01T
always @(*) if (p1b_live && p1b_act && p1b_tsrc && !p1b_tw) assert (p1b_tk_q <= {1'b0, p1b_tr_q});                                  // @P1-W01T
// TOUT after a WAIT m = 01 retire: met path 0, timeout path 1 (isa:1859-1861)
reg p1b_q_ret = 1'b0, p1b_q_met = 1'b0;
always @(posedge clock) begin
  p1b_q_ret <= p1b_live && p1b_in && u@N@_retire;
  p1b_q_met <= u@N@_met;
end
always @(*) if (rst_sync_n && p1b_q_ret) assert (u@N@_tmr_tout == !p1b_q_met);                                           // @P1-W01C @P1-W01T @P1-W01W
// @P1-W01W (isa:1858, §7.8.3 isa:6758-6767 and its bookkeeping isa:6769-6787): every tracked WAIT m = 01 with TR(e) >= 1,
// with or without T_CFG writes; T, PS below are the statement's bookkeeping, k_T and T_SRC as held in each cycle
reg [15:0] p1b_wt_q = 16'd0; reg [14:0] p1b_wps_q = 15'd0;
wire [15:0] p1b_wt_eff = p1b_act ? p1b_wt_q : u@N@_tr;
wire [14:0] p1b_wps_eff = p1b_act ? p1b_wps_q : 15'd0;
wire [14:0] p1b_wmask = (15'd1 << u@N@_cfg_k_t) - 15'd1;
wire p1b_wexp = u@N@_cfg_t_src ? (p1b_act && p1b_wt_q == 16'd0)
                               : (p1b_wt_eff == 16'd0 || (p1b_wt_eff == 16'd1 && p1b_wps_eff == p1b_wmask));
wire p1b_wret = u@N@_met || p1b_wexp;
always @(posedge clock) begin
  if (!u@N@_cfg_t_src) begin
    p1b_wps_q <= p1b_tcw ? 15'd0 : (p1b_wps_eff == p1b_wmask) ? 15'd0 : p1b_wps_eff + 15'd1;
    p1b_wt_q <= (p1b_wps_eff == p1b_wmask) ? p1b_wt_eff - 16'd1 : p1b_wt_eff;
  end else begin
    p1b_wps_q <= p1b_tcw ? 15'd0 : p1b_wps_eff;
    p1b_wt_q <= u@N@_nco_tick_d ? p1b_wt_eff - 16'd1 : p1b_wt_eff;
  end
end
always @(*) if (p1b_live && p1b_in) assert (u@N@_retire == p1b_wret && u@N@_stall == !p1b_wret);                        // @P1-W01W
// TR(e) = 0 (isa:1871) and POLL (isa:1885-1887): retire in the issue cycle; TOUT = not met; T and PS not touched
wire p1b_tr0 = p1b_live && u@N@_issue && !u@N@_trap && p1b_w01 && u@N@_tr == 16'd0;
always @(*) if (p1b_tr0) assert (u@N@_retire);                                                                          // @P1-TR0
reg p1b_q_tr0 = 1'b0, p1b_q_poll = 1'b0, p1b_q_tmet = 1'b0; reg [15:0] p1b_q_t = 16'd0, p1b_q_tr = 16'd0; reg [14:0] p1b_q_ps = 15'd0;
always @(posedge clock) begin
  // another writer in the same cycle is not the WAIT: a T_CFG write clears PS (isa:852), INIT's T load, a host
  // write-register OP
  p1b_q_tr0 <= p1b_tr0 && !u@N@_mi_t_load && !p1b_tcw;
  p1b_q_poll <= p1b_live && u@N@_retire && p1_wait && p1_m == 2'b10 && !u@N@_mi_t_load && !env@N@_op_wr;
  p1b_q_tr <= u@N@_tr;
  p1b_q_tmet <= u@N@_met;
  p1b_q_t <= u@N@_tmr_t;
  p1b_q_ps <= u@N@_tmr_ps;
end
always @(*) if (rst_sync_n && p1b_q_tr0) assert (u@N@_tmr_tout == !p1b_q_tmet && u@N@_tmr_t == p1b_q_t && u@N@_tmr_ps == p1b_q_ps);  // @P1-TR0
always @(*) if (rst_sync_n && p1b_q_poll) assert (u@N@_tmr_t == p1b_q_t && u@N@_tr == p1b_q_tr);                       // @P1-POLL
`ifdef F1_STRENGTHEN
// EFFORT.txt S5: the tracked WAIT's counters tied to T and PS (hw/rtl/timer.ml header: clock units expire when T = 0
// or T = 1 and PS = 2^k_T - 1; tick units when T = 0); assertions, proved with the property, never assumed; tagged
// @P1-S5 (round 3): lemmas that tie the monitors to the product's T and PS, stronger than the normative text (the
// §7.8.3 bookkeeping is informative, isa:6769), so a red line here is not by itself a P1 failure
always @(*) if (p1b_live && p1b_act && !p1b_tsrc && !p1b_tw)
  assert (p1b_cnt_q + ({16'd0, u@N@_tmr_t} << u@N@_cfg_k_t) == p1b_d_q + {17'd0, u@N@_tmr_ps} && u@N@_cfg_k_t == p1b_k_q
          && ({17'd0, u@N@_tmr_ps} >> u@N@_cfg_k_t) == 32'd0 && u@N@_cfg_t_src == 1'b0);                                // @P1-S5
always @(*) if (p1b_live && p1b_act && p1b_tsrc && !p1b_tw) assert ({1'b0, u@N@_tmr_t} + p1b_tk_q == {1'b0, p1b_tr_q});  // @P1-S5
always @(*) if (p1b_live && p1b_act) assert (p1b_wt_q == u@N@_tmr_t && p1b_wps_q == u@N@_tmr_ps);                       // @P1-S5
// in every later cycle of the tracked WAIT the instruction is still that WAIT: in a stall cycle DOUT keeps the stalled
// instruction, there is no instruction register (isa:1716; REN = 0 holds DOUT, isa:1705); batch7 k-induction CTIs on
// both cores had the monitor active with a non-WAIT DOUT
always @(*) if (p1b_live && p1b_act) assert (p1_d == p1b_iw_q && p1b_w01);                                             // @P1-S5
// T_CFG (k_T, T_SRC) changes only by a T_CFG write (isa:852, 1219; write-config OP or CFGW, both in p1b_tcw), so with no
// write since e it is still k_T(e), T_SRC(e); batch9 core-1 CTI (p1b.svh:71) had T_SRC = 0 under a tick-unit monitor
always @(*) if (p1b_live && p1b_act && !p1b_tw) assert (u@N@_cfg_t_src == p1b_tsrc_q && u@N@_cfg_k_t == p1b_k_q);       // @P1-S5
`endif

// ---- item 3: OUTB autopull, INB/INBC autopush (isa §3.4 stall column, NOSTALL = 0) ----
wire p1b_autopull = u@N@_cfg_shift_ctl[10], p1b_autopush = u@N@_cfg_shift_ctl[11];
// learn OUTB (isa:3055-3058, §8.10.1 isa:7611-7613): core 0, SHADOW, LEARN, CHECK[v], not the engine's transmit vpin
// while PKT_MODE or DIFF
wire [1:0] p1b_ov = p1_d[6:5];
wire p1b_engtx = u@N@_cfg_be_ctl[0] && u@N@_cfg_be_pins[1:0] == p1b_ov;
wire p1b_learn = (@N@ == 0) && u@N@_mi_mode && u@N@_cfg_shadow_a[4] && u@N@_cfg_shadow_a[p1b_ov]
                 && !(p1b_engtx && (u@N@_cfg_be_pins[5] || u@N@_cfg_be_pins[4]));
always @(*) if (p1_ex && !u@N@_cfg_nostall && p1_outb && !p1b_learn)
  assert (u@N@_stall == (p1b_autopull && u@N@_osr_cnt == 5'd0 && u@N@_fifo_tx_count == 4'd0));                        // @P1-STALL
// never stalls (isa:3057, 7615-7616): in every execute cycle (issue or stall) in which DOUT holds a learn OUTB, so also
// when a SHADOW_A, BE_CTL or BE_PINS write turns a stalled OUTB into a learn OUTB (round 3)
always @(*) if (p1_ex && p1_outb && p1b_learn) assert (u@N@_retire && !u@N@_stall);                                    // @P1-LEARN
reg p1b_q_lrn = 1'b0, p1b_q_lacc = 1'b0; reg [15:0] p1b_q_losr = 16'd0; reg [4:0] p1b_q_locnt = 5'd0; reg [4:0] p1b_q_ltxc = 5'd0;
always @(posedge clock) begin
  p1b_q_lrn <= p1b_live && u@N@_retire && p1_outb && p1b_learn && !u@N@_fifo_underrun && e@N@_flag_set == 2'd0;
  // no OSR, OSR_CNT or TX FIFO access (isa:3056, 7615): OSR and OSR_CNT keep their values and the TX FIFO count
  // changes only by a host push in c (one instruction per cycle, and the write-register OP cannot reach OSR, isa §2.15.5)
  p1b_q_lacc <= p1b_live && u@N@_retire && p1_outb && p1b_learn;
  p1b_q_losr <= u@N@_osr;
  p1b_q_locnt <= u@N@_osr_cnt;
  p1b_q_ltxc <= {1'b0, u@N@_fifo_tx_count} + {4'd0, env@N@_push_tx && u@N@_fifo_tx_count != 4'd8};  // a push to a full FIFO is rejected (isa:426)
end
always @(*) if (rst_sync_n && p1b_q_lrn) assert (!u@N@_fifo_underrun);                                                  // @P1-LEARN
always @(*) if (rst_sync_n && p1b_q_lacc)
  assert (u@N@_osr == p1b_q_losr && u@N@_osr_cnt == p1b_q_locnt && {1'b0, u@N@_fifo_tx_count} == p1b_q_ltxc);          // @P1-LEARN
`ifdef F1_STRENGTHEN
// the FIFO counts never exceed the depth 8 (isa:1046 FIFO_DEPTH; @P4-COUNT, proved by P4); batch12 core-0 CTI
// (p1b.svh:160) started with TX count 15, where an accepted push wraps the 4-bit count to 0
always @(*) if (rst_sync_n) assert (u@N@_fifo_tx_count <= 4'd8 && u@N@_fifo_rx_count <= 4'd8);                         // @P1-S5
`endif
always @(*) if (p1_ex && !u@N@_cfg_nostall && (p1_inb || p1_inbc) && u@N@_stall)
  assert (p1b_autopush && u@N@_fifo_rx_count == 4'd8);                                                                 // @P1-STALL
always @(*) if (p1_ex && (p1_inb || p1_inbc) && u@N@_fifo_rx_count != 4'd8) assert (!u@N@_stall);                       // @P1-STALL

// ---- item 7: STEP end, trap with STOP or divergence halt, divergence halt ----
reg p1b_q_stepend = 1'b0, p1b_q_trapstop = 1'b0, p1b_q_div = 1'b0;
always @(posedge clock) begin
  p1b_q_stepend <= p1b_live && u@N@_step && u@N@_retire && !p1_init_hold_begins;
  p1b_q_trapstop <= p1b_live && u@N@_trap && (env@N@_op_stop || u@N@_div_div_halt);
  p1b_q_div <= p1b_live && u@N@_div_div_halt && !u@N@_halted;
end
always @(*) if (rst_sync_n && p1b_q_stepend) assert (u@N@_halted && !u@N@_step && u@N@_pc == p1_q_stoppc);              // @P1-STEPEND
always @(*) if (rst_sync_n && p1b_q_trapstop) assert (u@N@_halted && !u@N@_step && u@N@_pc == p1_q_pc && u@N@_ill);       // @P1-TRAPSTOP
always @(*) if (rst_sync_n && p1b_q_div) assert (u@N@_halted && !u@N@_step && u@N@_pc == p1_q_stoppc);                   // @P1-DIVHALT

// ---- @P1-HOLD (core 0, INIT in RTL): no issue in hold cycles; the next instruction issues in the cycle after ----
reg p1b_h_act = 1'b0; reg [7:0] p1b_h_na = 8'd0;
always @(posedge clock) begin
  if (!p1b_live || env@N@_op_stop || u@N@_div_div_halt) p1b_h_act <= 1'b0;
  else if (u@N@_retire && p1_init_hold_begins && p1_nohalt) begin
    p1b_h_act <= 1'b1; p1b_h_na <= p1_n1;
  end else if (p1b_h_act && !u@N@_hold) p1b_h_act <= 1'b0;
end
always @(*) if (rst_sync_n && u@N@_hold) assert (!u@N@_issue && !u@N@_retire && !u@N@_stall);                          // @P1-HOLD
always @(*) if (rst_sync_n && p1b_h_act && !u@N@_hold) assert (u@N@_issue && u@N@_pc == p1b_h_na);                     // @P1-HOLD
`ifdef F1_STRENGTHEN
// in a hold cycle PC and DOUT are held at I1 (isa:1574: I1 at n1 is in DOUT, PC held), and STEP is 0 (the monitor
// starts only with STEP = 0, a step OP needs HALTED, isa:421-423); batch10 core-0 CTI (p1b.svh:185) had PC != n1
always @(*) if (rst_sync_n && p1b_h_act && u@N@_hold) assert (u@N@_pc == p1b_h_na && !u@N@_step);                      // @P1-S5
`endif

// ---- @P1-PIN (round 2): the latches at edge c+1 from every writer (isa §3.9.1, §3.9.3, isa:3024-3044, 2613-2617,
// SETV/SETD/SETX isa §4.13, shadow-unit write isa:7636-7639) ----
wire p1b_ret = p1b_live && u@N@_retire;
wire [3:0] p1b_m = p1_d[7:4], p1b_v = p1_d[3:0];
wire p1b_setv = p1_op == 8'hC8, p1b_setd = p1_op == 8'hC9, p1b_setx = p1_op == 8'hCA;
wire p1b_ss = (p1_outb || p1_inb || p1_inbc || p1_pp) && p1_d[4];
wire [3:0] p1b_ss_bit = 4'd1 << p1_d[3:2];
// OUTB's data bit (isa:3024-3033): output end of the autopulled head or of OSR; TX_IDLE after an underrun
wire [3:0] p1b_thr = u@N@_cfg_shift_ctl[3:0];
wire [3:0] p1b_oend = u@N@_cfg_shift_ctl[8] ? p1b_thr - 4'd1 : 4'd0;           // THR - 1 (0 = 16 gives 15) or bit 0
wire p1b_pull = p1b_autopull && u@N@_osr_cnt == 5'd0;
wire [15:0] p1b_word = p1b_pull ? u@N@_fifo_tx_head : u@N@_osr;
wire p1b_under = p1b_pull && u@N@_fifo_tx_count == 4'd0;
wire p1b_b = p1b_under ? u@N@_cfg_shift_ctl[13] : p1b_word[p1b_oend];
wire p1b_odirect = p1_outb && !p1b_learn && !p1b_engtx;
wire [3:0] p1b_ob_bit = 4'd1 << p1b_ov;
wire [3:0] p1b_dout_we = !p1b_ret ? 4'd0 : ((p1b_setv || p1b_setx) ? p1b_m : 4'd0) | (p1b_odirect ? p1b_ob_bit : 4'd0)
                                          | ((p1b_ss && !p1_d[1]) ? p1b_ss_bit : 4'd0);
wire [3:0] p1b_dout_val = ((p1b_setv || p1b_setx) ? p1b_v : 4'd0)
                        | ((p1b_ss && !p1_d[1]) ? (p1_d[0] ? p1b_ss_bit : 4'd0)
                                                : 4'd0)
                        | ((p1b_odirect && !(p1b_ss && !p1_d[1] && p1_d[3:2] == p1b_ov)) ? (p1b_b ? p1b_ob_bit : 4'd0) : 4'd0);
wire [3:0] p1b_doe_we = !p1b_ret ? 4'd0 : ((p1b_setd || p1b_setx) ? p1b_m : 4'd0) | ((p1b_ss && p1_d[1]) ? p1b_ss_bit : 4'd0);
wire [3:0] p1b_doe_val = (p1b_setd ? p1b_v : 4'd0) | (p1b_setx ? 4'hF : 4'd0) | ((p1b_ss && p1_d[1] && p1_d[0]) ? p1b_ss_bit : 4'd0);
wire [3:0] p1b_ew = e@N@_out_we & ~p1b_dout_we;
// the latches after this cycle's instruction and engine writes, learn writes excluded (mn of isa:7308-7310)
wire [3:0] p1b_nl_out = (p1b_dout_we & p1b_dout_val) | (p1b_ew & e@N@_out_val) | (~p1b_dout_we & ~e@N@_out_we & u@N@_vout);
wire [3:0] p1b_next_oe = (p1b_doe_we & p1b_doe_val) | (e@N@_oe_we & ~p1b_doe_we & e@N@_oe_val)
                       | (~p1b_doe_we & ~e@N@_oe_we & u@N@_voe);
`ifdef VCORE0
// Round 3: the learned write's timing, derived (isa:7636 "At edge t+λ+L+1"; LEARN_SAMPLE by the normative per-cycle
// algorithm §8.6.3, isa:7294-7408, its LRN state only; λ = 3 isa:7013, W1 = λ + L isa:7026, L = SHADOW_EL[15:8]
// isa:7041 as held, "a pending window is evaluated with the current E and L" isa:7052). Not the shadow unit's strobe.
// processed cycle (isa:7019-7022): core 0 running, not the cycle of a per-core RESET OP; otherwise nothing, A frozen
wire p1b_proc = rst_sync_n && !u@N@_halted && !env@N@_op_reset;
wire [3:0] p1b_chk = u@N@_cfg_shadow_a[3:0];
// CHECK after a write-config OP to SHADOW_A in c (the write takes effect at edge c+1, isa:7038, 7051-7052)
wire [3:0] p1b_chk_n = (env@N@_wcfg && env@N@_wcfg_addr == 6'h18) ? env@N@_wcfg_data[3:0] : p1b_chk;
wire [9:0] p1b_w1 = 10'd3 + {2'd0, u@N@_cfg_shadow_el[15:8]};
// model drive state (isa:7117-7124): driven = oe and (push-pull or out = 0); level = out on push-pull, 0 on open-drain
wire [3:0] p1b_od = u@N@_cfg_vpin_od[3:0];
wire [3:0] p1b_md_drv = u@N@_voe & (~p1b_od | ~u@N@_vout), p1b_md_lvl = ~p1b_od & u@N@_vout;
wire [3:0] p1b_mn_drv = p1b_next_oe & (~p1b_od | ~p1b_nl_out), p1b_mn_lvl = ~p1b_od & p1b_nl_out;
// a latch event in c (isa:7130-7134: MD(c+1) != MD(c), learn writes excluded, VPIN_OD as held in c)
wire [3:0] p1b_lat = (p1b_md_drv ^ p1b_mn_drv) | (p1b_md_drv & p1b_mn_drv & (p1b_md_lvl ^ p1b_mn_lvl));
// a learn slot starts on v in c (ev = LRN, isa:7311-7314): a learn OUTB to a direct vpin retiring in c (reference t =
// c, isa:7618-7620), or an engine learn slot on VP_A at its tick while engine learn holds (isa:7649-7652)
wire p1b_englrn = u@N@_mi_mode && u@N@_cfg_shadow_a[4] && u@N@_cfg_be_ctl[0] && !u@N@_cfg_be_pins[5]
                  && !u@N@_cfg_be_pins[4] && p1b_chk[u@N@_cfg_be_pins[1:0]];
wire [3:0] p1b_lst = ((p1b_ret && p1_outb && p1b_learn && !p1b_engtx) ? p1b_ob_bit : 4'd0)
                   | ((e@N@_lrn_slot && p1b_englrn) ? (4'd1 << u@N@_cfg_be_pins[1:0]) : 4'd0);
wire [3:0] p1b_lsamp, p1b_lpend, p1b_lk, p1b_lsv; wire [35:0] p1b_la_all;  // the monitor's K = LRN, START, A (for @P1-S5)
genvar p1b_gv;
generate for (p1b_gv = 0; p1b_gv < 4; p1b_gv = p1b_gv + 1) begin : p1b_lt
  reg k = 1'b0, st = 1'b0;  // K = LRN; K = START
  reg [8:0] a = 9'd0;       // A, saturating at 511 (isa:7302)
  // step 1 (isa:7345-7350): LRN with A >= W1 -> LEARN_SAMPLE(v, s(c)) and K := NONE
  wire samp = p1b_proc && k && {1'b0, a} >= p1b_w1;
  wire pend = k && !samp;
  wire lat = p1b_lat[p1b_gv], lst = p1b_lst[p1b_gv];
  // OPs set START or NONE at their edge (isa:7057-7059, 7067-7071, 7428-7439): CHECK[v] 1 -> 0 -> NONE; CHECK[v]
  // 0 -> 1 while SHADOW -> START; per-core RESET OP of core 0 or switch-MODE OP -> START if (new) MODE = SHADOW and
  // CHECK[v] = 1, else NONE
  wire op_any = (p1b_chk[p1b_gv] != p1b_chk_n[p1b_gv]) || env@N@_op_reset || env@N@_op_mode;
  wire op_st = (!p1b_chk[p1b_gv] && p1b_chk_n[p1b_gv] && u@N@_mi_mode)
               || (env@N@_op_reset && u@N@_mi_mode && p1b_chk[p1b_gv])
               || (env@N@_op_mode && env@N@_op_mode_val && p1b_chk[p1b_gv]);
  always @(posedge clock) begin
    if (!rst_sync_n) begin k <= 1'b0; st <= 1'b0; a <= 9'd0; end                 // chip reset: NONE (isa:7044)
    else if (op_any) begin k <= 1'b0; st <= op_st; a <= 9'd0; end
    else if (p1b_proc) begin
      st <= 1'b0;
      if (st) k <= 1'b0;                                                         // step 0: nothing else (isa:7322-7325)
      else begin
        // step 3 (isa:7361-7366, 7382-7385): any event drops a pending slot (overlap); a learn slot with no latch
        // event on v is installed with A = 0 (ldrop otherwise, isa:7311-7314); AGE: A + 1 (isa:7390-7391)
        k <= (pend && !lat && !lst) || (lst && !lat);
        a <= (lst && !lat) ? 9'd1 : (pend && !lat && !lst) ? ((a == 9'd511) ? a : a + 9'd1) : a;
      end
    end
  end
  assign p1b_lsamp[p1b_gv] = samp;
  assign p1b_lpend[p1b_gv] = pend;
  assign p1b_lk[p1b_gv] = k;
  assign p1b_lsv[p1b_gv] = st;
  assign p1b_la_all[9*p1b_gv +: 9] = a;
end endgenerate
wire [3:0] p1b_lw = p1b_lsamp;  // the shadow unit's learned-level write of out[v] at edge c+1 (core 0 only)
`else
wire [3:0] p1b_lw = 4'd0;       // no shadow unit, no LEARN (isa:7079-7087)
`endif
// an instruction or engine write of out[v] at the same edge wins over the learned write (isa:7637)
wire [3:0] p1b_lww = p1b_lw & ~p1b_dout_we & ~e@N@_out_we;
wire [3:0] p1b_next_out = (p1b_lww & env@N@_vis) | (~p1b_lww & p1b_nl_out);
reg p1b_q_pin = 1'b0; reg [3:0] p1b_q_nout = 4'd0, p1b_q_noe = 4'd0;
always @(posedge clock) begin
  p1b_q_pin <= p1b_live;
  p1b_q_nout <= p1b_next_out;
  p1b_q_noe <= p1b_next_oe;
end
always @(*) if (rst_sync_n && p1b_q_pin) assert (u@N@_vout == p1b_q_nout && u@N@_voe == p1b_q_noe);                     // @P1-PIN

// ---- @P1-ENG (item 5, isa:2447; §3.9.2 isa:2086-2097; §6.5.1-§6.5.2 isa:4815-4873): an OUTB to the engine's TX
// vpin (VP_A with TX_EN = 1 as held in its retire cycle c) whose TXHOLD entry is of kind DATA is emitted by the first
// delivered tick x >= c+1. Monitor: the newest such entry not yet consumed; an OUTB retiring in the tick's own cycle
// is too late for that tick (isa:2095); a later OUTB overwrites (value and kind, isa:2094, 4822-4824); an IDLE-kind
// entry (NOSTALL underrun, isa:4827-4829) ends the claim; so does a per-core RESET or chip reset (TXHOLD cleared,
// isa:2407) and any tick event in the packet IDLE phase (the discard of §6.12.5 isa:5414-5416, a case isa:2447 lists
// as proved separately). At x: when x is a transmit slot (generic: PKT_MODE = 0 and TX_EN = 1 as held in x; packet:
// TX_PH in {SYNC, DATA, PCRC} as held in x, isa:2447, 4741-4760), the engine writes out[VP_A] (VP_A as held in x, the
// tick reads B1 fields as held, isa:4683-4685) at edge x+1 with the emitted level: NRZI (NRZI_EN, always in packet
// mode) gives NRZI_ST for data 1 and its complement for data 0, else the data bit (§6.7 isa:4998-5006); pair with
// VP_A = VP_B: the VP_B value (the complement) wins (isa:4536-4537). Engine learn in x (core 0): no write of out[VP_A],
// and e@N@_lrn_slot (a learn slot on VP_A with reference x; isa:7649-7656, 4672-4677). Whether the latch then takes
// the write is @P1-PIN (a direct write wins, isa:2109).
// Bound names: u@N@_nco_tick_d (delivered tick, tied to the tick event and engine_owned by @P1-TICKP), u@N@_nco_tick
// (tick event), core@N@_tx_ph (3 b), core@N@_nrzi_st (B1 registers of isa §6.4.3, as in props/b1.svh),
// u@N@_cfg_be_ctl [2] NRZI_EN.
wire p1b_eg_in = p1b_ret && p1_outb && p1b_engtx;              // an OUTB into TXHOLD (isa:4815-4818)
wire p1b_eg_data = p1b_eg_in && (p1b_learn || !p1b_under);     // kind DATA (a learn OUTB sets DATA, isa:7618-7621)
reg p1b_eg_req = 1'b0;  // a PKT_TX_START request pending (below)
wire p1b_eg_s0 = p1b_eg_req && u@N@_cfg_be_ctl[0];  // with PKT_MODE = 1: the tick applies it (s0)
reg p1b_eg_v = 1'b0, p1b_eg_b = 1'b0;  // valid DATA entry; TXHOLD.VALUE (kept by a learn OUTB, isa:7620, 4787-4788; reset 0)
wire [1:0] p1b_eg_vpa = u@N@_cfg_be_pins[1:0];
wire p1b_eg_pkt = u@N@_cfg_be_pins[5];
wire [2:0] p1b_eg_ph = core@N@_tx_ph;
wire p1b_eg_tx = p1b_eg_pkt ? (p1b_eg_ph == 3'd1 || p1b_eg_ph == 3'd2 || p1b_eg_ph == 3'd7) : u@N@_cfg_be_ctl[0];
wire p1b_eg_x = p1b_live && p1b_eg_v && u@N@_nco_tick_d;      // the first delivered tick after the entry
wire p1b_eg_nrzi = p1b_eg_pkt || u@N@_cfg_be_ctl[2];
// NRZI_ST as the slot decision sees it: step 2 of the tick update (requests) comes before the slot (§6.4.2
// isa:4688-4708); a BE_RESET applied at x sets NRZI_ST <- the current line level, transmit derivation from the vpin
// latches, a pair SE0/SE1 counting as J (§6.5.5 isa:4939-4943; pair 0 = J, 1 = K: K is VP_A = 1, VP_B = 0, isa §6.10.1).
// PKT_TX_START (NRZI_ST <- J) applies only at s0, a SYNC slot, not a data slot (isa:5310).
reg p1b_eg_rreq = 1'b0;  // a BE_RESET request pending (CTL bank 1 s1, isa:3372; held from c+1 to the next tick event)
wire [1:0] p1b_eg_vpb = u@N@_cfg_be_pins[3:2];
wire p1b_eg_line = u@N@_cfg_be_pins[4] ? (u@N@_vout[p1b_eg_vpa] && !u@N@_vout[p1b_eg_vpb]) : u@N@_vout[p1b_eg_vpa];
wire p1b_eg_nst = p1b_eg_rreq ? p1b_eg_line : core@N@_nrzi_st;
wire p1b_eg_l0 = p1b_eg_nrzi ? (p1b_eg_b ? p1b_eg_nst : !p1b_eg_nst) : p1b_eg_b;
wire p1b_eg_lvl = (u@N@_cfg_be_pins[4] && u@N@_cfg_be_pins[3:2] == p1b_eg_vpa) ? !p1b_eg_l0 : p1b_eg_l0;
`ifdef VCORE0
wire p1b_eg_lrn = p1b_englrn;
`else
wire p1b_eg_lrn = 1'b0;
`endif
always @(posedge clock) begin
  if (!p1b_live) begin p1b_eg_v <= 1'b0; p1b_eg_b <= 1'b0; end  // TXHOLD cleared by reset (isa:2407, 4809-4810)
  else if (p1b_eg_in) begin p1b_eg_v <= p1b_eg_data; if (!p1b_learn) p1b_eg_b <= p1b_b; end
  else if (u@N@_nco_tick_d || (u@N@_nco_tick && p1b_eg_pkt && p1b_eg_ph == 3'd0 && !p1b_eg_s0)) p1b_eg_v <= 1'b0;
end
// W7-83: a pending PKT_TX_START request, from the decoded CTL bank 1 with s2 retiring in c (isa:3359-3373), held as a
// request from c+1 and applied or discarded at the first tick event >= c+1 (isa:3384-3386, 4688-4700; requests
// accumulate; reset clears them, isa:4809-4810). Applied at x when PKT_MODE = 1 and TX_EN = 1 as held in x
// (isa:4700-4701, 5310): then x is s0, "the first SYNC slot", and TXHOLD holds the bit through the 8 SYNC slots
// (isa:5310-5311, 3388-3389), so x is not an IDLE-phase discard and the claim stays open.
always @(posedge clock) begin
  if (!p1b_live) p1b_eg_req <= 1'b0;
  else if (p1b_ret && p1_ctl && p1_d[7] && p1_d[2]) p1b_eg_req <= 1'b1;
  else if (u@N@_nco_tick) p1b_eg_req <= 1'b0;
  if (!p1b_live) p1b_eg_rreq <= 1'b0;
  else if (p1b_ret && p1_ctl && p1_d[7] && p1_d[1]) p1b_eg_rreq <= 1'b1;
  else if (u@N@_nco_tick) p1b_eg_rreq <= 1'b0;
end
always @(*) if (p1b_eg_x && p1b_eg_tx && !p1b_eg_lrn)
  assert (e@N@_out_we[p1b_eg_vpa] && e@N@_out_val[p1b_eg_vpa] == p1b_eg_lvl);                                          // @P1-ENG
always @(*) if (p1b_eg_x && p1b_eg_tx && p1b_eg_lrn) assert (e@N@_lrn_slot && !e@N@_out_we[p1b_eg_vpa]);              // @P1-ENG
`ifdef F1_STRENGTHEN
// @P1-S5 (lemmas for induction, stronger than P1; never assumed): the monitors tied to the product's state. ENG: the
// monitor's TXHOLD.VALUE and its valid DATA entry are the product's TXHOLD (isa §6.4.3 ①, core@N@_txhold_*).
always @(*) if (rst_sync_n) assert (core@N@_txhold_value == p1b_eg_b && (!p1b_eg_v || (core@N@_txhold_valid && !core@N@_txhold_idle)));  // @P1-S5
always @(*) if (rst_sync_n) assert (core@N@_req_pkt_tx_start == p1b_eg_req && core@N@_req_be_reset == p1b_eg_rreq);  // @P1-S5 (request registers ②, isa:4797)
`ifdef VCORE0
// learn slots: the monitor's K = LRN, K = START and A are the shadow unit's per-pin K (codes isa:7300, LRN 5, START 1)
// and A (core0_shd_<v>_k, _a)
always @(*) if (rst_sync_n) assert (p1b_lk[0] == (core@N@_shd_0_k == 3'd5) && p1b_lsv[0] == (core@N@_shd_0_k == 3'd1) && (!p1b_lk[0] || p1b_la_all[8:0] == core@N@_shd_0_a));  // @P1-S5
always @(*) if (rst_sync_n) assert (p1b_lk[1] == (core@N@_shd_1_k == 3'd5) && p1b_lsv[1] == (core@N@_shd_1_k == 3'd1) && (!p1b_lk[1] || p1b_la_all[17:9] == core@N@_shd_1_a));  // @P1-S5
always @(*) if (rst_sync_n) assert (p1b_lk[2] == (core@N@_shd_2_k == 3'd5) && p1b_lsv[2] == (core@N@_shd_2_k == 3'd1) && (!p1b_lk[2] || p1b_la_all[26:18] == core@N@_shd_2_a));  // @P1-S5
always @(*) if (rst_sync_n) assert (p1b_lk[3] == (core@N@_shd_3_k == 3'd5) && p1b_lsv[3] == (core@N@_shd_3_k == 3'd1) && (!p1b_lk[3] || p1b_la_all[35:27] == core@N@_shd_3_a));  // @P1-S5
// a pin's state is NONE unless MODE = SHADOW and CHECK[v] = 1: a CHECK 1 -> 0 write clears it at the edge it takes
// effect, START is set only with CHECK[v] = 1, DRIVE keeps every pin NONE (isa §8.2.1 isa:7057-7062, §8.2.2
// isa:7069-7070); batch9 core-0 CTI (p1b.svh:360) had K = START with CHECK[3] = 0
always @(*) if (rst_sync_n) assert ((core@N@_shd_0_k == 3'd0 || (u@N@_mi_mode && u@N@_cfg_shadow_a[0]))
                                 && (core@N@_shd_1_k == 3'd0 || (u@N@_mi_mode && u@N@_cfg_shadow_a[1]))
                                 && (core@N@_shd_2_k == 3'd0 || (u@N@_mi_mode && u@N@_cfg_shadow_a[2]))
                                 && (core@N@_shd_3_k == 3'd0 || (u@N@_mi_mode && u@N@_cfg_shadow_a[3])));  // @P1-S5
`endif
`endif

`ifdef COVER_JOB
always @(*) cover (p1b_live && p1b_in && !p1b_tsrc && !p1b_tw && !u@N@_met && p1b_cnt == p1b_d - 32'd1 && p1b_d >= 32'd3);  // @COVER-P1_W01C
always @(*) cover (p1b_live && p1b_act && !p1b_tsrc && u@N@_met && u@N@_retire);  // @COVER-P1_W01C_MET
always @(*) cover (p1b_live && p1b_in && p1b_tsrc && !p1b_tw && !u@N@_met && p1b_tk == {1'b0, p1b_tr} && u@N@_retire);  // @COVER-P1_W01T
always @(*) cover (p1b_tr0);  // @COVER-P1_TR0
always @(*) cover (p1_ex && !u@N@_cfg_nostall && p1_outb && u@N@_stall);  // @COVER-P1_STALL_OUTB
always @(*) cover (rst_sync_n && p1b_q_stepend);  // @COVER-P1_STEPEND
always @(*) cover (rst_sync_n && p1b_q_trapstop);  // @COVER-P1_TRAPSTOP
always @(*) cover (rst_sync_n && p1b_q_div);  // @COVER-P1_DIVHALT
// @P1-W01W: a write while the WAIT is stalled; a timeout-path retire after a write; clock units with none left
// (T_eff = 0, isa:6765-6766); a write in the issue cycle (isa:6764)
always @(*) cover (p1b_live && p1b_act && p1b_tcw && u@N@_stall);  // @COVER-P1_W01W
always @(*) cover (p1b_live && p1b_in && p1b_tw && p1b_wexp && !u@N@_met && u@N@_retire);  // @COVER-P1_W01W_TOUT
always @(*) cover (p1b_live && p1b_act && !u@N@_cfg_t_src && p1b_wt_q == 16'd0 && !u@N@_met);  // @COVER-P1_W01W_NONE
always @(*) cover (p1b_new && p1b_tcw && u@N@_stall);  // @COVER-P1_W01W_ISSUE
// @P1-PIN: every writer branch of the model
always @(*) cover (p1b_ret && p1_set);  // @COVER-P1_PIN
always @(*) cover (p1b_ret && p1b_setv && p1b_m != 4'd0);  // @COVER-P1_PIN_SETV
always @(*) cover (p1b_ret && p1b_setd && p1b_m != 4'd0);  // @COVER-P1_PIN_SETD
always @(*) cover (p1b_ret && p1b_setx && p1b_m != 4'd0);  // @COVER-P1_PIN_SETX
always @(*) cover (p1b_ret && p1b_ss && !p1_d[1]);  // @COVER-P1_PIN_SSOUT
always @(*) cover (p1b_ret && p1b_ss && p1_d[1]);  // @COVER-P1_PIN_SSOE
always @(*) cover (p1b_ret && p1b_odirect && p1b_pull && !p1b_under);  // @COVER-P1_PIN_OUTB
always @(*) cover (p1b_ret && p1b_odirect && !p1b_pull);  // @COVER-P1_PIN_OUTB_OSR
always @(*) cover (p1b_ret && p1b_odirect && p1b_under);  // @COVER-P1_PIN_UNDER
always @(*) cover (p1b_ret && p1b_ss && p1b_odirect && p1_d[3:2] == p1b_ov && !p1_d[1]);  // @COVER-P1_PIN_SS
always @(*) cover (p1b_live && (p1b_ew != 4'd0 || (e@N@_oe_we & ~p1b_doe_we) != 4'd0));  // @COVER-P1_PIN_ENG
always @(*) cover (p1b_live && (p1b_dout_we & e@N@_out_we) != 4'd0);  // @COVER-P1_PIN_DIRENG
// @P1-ENG: a generic emission (NRZI off and on), a packet emission, an overwrite before the tick
always @(*) cover (p1b_eg_x && p1b_eg_tx && !p1b_eg_lrn && !p1b_eg_pkt && !u@N@_cfg_be_ctl[2]);  // @COVER-P1_ENG
always @(*) cover (p1b_eg_x && p1b_eg_tx && !p1b_eg_lrn && !p1b_eg_pkt && u@N@_cfg_be_ctl[2]);  // @COVER-P1_ENG_NRZI
always @(*) cover (p1b_eg_x && p1b_eg_tx && p1b_eg_pkt);  // @COVER-P1_ENG_PKT
always @(*) cover (p1b_eg_in && p1b_eg_v && !u@N@_nco_tick_d);  // @COVER-P1_ENG_OVW
// the PID's first bit: an entry held through s0 (the PKT_TX_START tick) and emitted at the first DATA slot (W7-83)
reg p1b_eg_s0seen = 1'b0;
always @(posedge clock) p1b_eg_s0seen <= !p1b_live || p1b_eg_in ? 1'b0 : (p1b_eg_s0seen || (p1b_eg_v && u@N@_nco_tick && p1b_eg_pkt && p1b_eg_s0));
always @(*) cover (p1b_eg_x && p1b_eg_tx && p1b_eg_pkt && p1b_eg_s0seen);  // @COVER-P1_ENG_PKT_FIRST
`ifdef VCORE0
always @(*) cover (rst_sync_n && p1b_h_act && !u@N@_hold);  // @COVER-P1_HOLD
always @(*) cover (p1b_live && u@N@_issue && p1_outb && p1b_learn && p1b_pull && u@N@_fifo_tx_count == 4'd0 && u@N@_retire);  // @COVER-P1_LEARN
// a stalled (non-learn) OUTB that a SHADOW_A write turned into a learn OUTB
reg p1b_q_ostall = 1'b0;
always @(posedge clock) p1b_q_ostall <= p1_ex && p1_outb && !p1b_learn && u@N@_stall;
always @(*) cover (p1b_q_ostall && p1b_live && p1_outb && p1b_learn && u@N@_retire);  // @COVER-P1_LEARN_STALLED
// learn slots: the learned write taking effect; losing to an instruction or engine write; an engine learn slot;
// a pending slot dropped by an event (overlap); a slot dropped by a latch event in its start cycle (ldrop)
always @(*) cover (p1b_live && (p1b_lww != 4'd0));  // @COVER-P1_PIN_LEARN
always @(*) cover (p1b_live && (p1b_lw & (p1b_dout_we | e@N@_out_we)) != 4'd0);  // @COVER-P1_PIN_LEARN_LOSE
always @(*) cover (p1b_proc && e@N@_lrn_slot && p1b_englrn);  // @COVER-P1_LRN_ENG
always @(*) cover (p1b_proc && (p1b_lpend & (p1b_lat | p1b_lst)) != 4'd0);  // @COVER-P1_LRN_DROP
always @(*) cover (p1b_proc && (p1b_lst & p1b_lat) != 4'd0);  // @COVER-P1_LRN_LDROP
always @(*) cover (p1b_eg_x && p1b_eg_tx && p1b_eg_lrn);  // @COVER-P1_ENG_LRN
`endif
`endif
`endif

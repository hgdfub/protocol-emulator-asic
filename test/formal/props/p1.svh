// P1 binding, part 1 (W7-F1 step 3, role 壬). Statement: test/formal/props/p1.md (committed first, 1cb3426d). Included
// into protoemu_core_view (V-CORE, README section 1.2), @N@ = the job's core index. Clauses bound in this part:
// @P1-ONE, @P1-POLL, @P1-W00, @P1-STALLCLS, @P1-STALL (PULL, PUSH, EVTW, NOSTALL), @P1-NEXT, @P1-TICKP, @P1-START,
// @P1-STOP, @P1-TRAP, @P1-RESET. The other clauses: props/p1b.svh (part 2, included after this file); @P1-ENG is not
// bound (docs/plans/w7-f1/STATUS.txt).
// Bound names (V-CORE ports and registers; product names hw/README.md 15.1, 15.2, 15.10.2, 15.11) and spec meaning:
//   clock, rst_sync_n; env@N@_op_start/_op_step/_op_stop/_op_reset   chip reset; accepted core-control OPs (isa §3.14.1)
//   env@N@_dout          DOUT (isa §3.1.3): the class of the word is decoded here from isa §5.2
//   u@N@_issue, _retire, _stall, _trap, _refetch, _hold, _halted   the P1 monitor names (isa §3.14.8; classes §3.1.2)
//   u@N@_trap            also the legality of the word (isa §5.7 predicates not re-derived: a word of a class pattern that
//                        fails its predicate traps, so "an issued legal word of class K" = issue & ~trap & pattern K)
//   u@N@_ren, _addr, _pc, _step, _ill, _x   REN, ADDR (isa §3.3.2), PC, STEP (§2.16), ILL, X
//   u@N@_met             met(c) = cond[idx](c) XOR i of the word in DOUT (isa §3.5.1; sources not re-derived)
//   u@N@_cfg_ws/_we      WRAP; u@N@_cfg_nostall NOSTALL (SHIFT_CTL[12]); u@N@_cfg_nco_restart the NCO restart strobe
//                        (a write to NCO_PER_L/H, isa §2.15.3 "restarts NCO", acting in this cycle)
//   u@N@_fifo_tx_count, _rx_count   the FIFO counts (isa:1050); evt_q  the chip EVT register (isa §2.10)
//   u@N@_tmr_tout        TOUT (isa §3.5.5); u@N@_div_div_halt  divergence halt of core n (isa §3.14.5)
//   u@N@_nco_tickp, _nco_tick, _nco_tick_d   TICKP, tick(c) (tick event), tick_d(c) (isa §3.8.1)
//   e@N@_engine_owned    the engine-owned slot of this cycle (isa §6.4.1; Engine.O)
//   u@N@_mi_mode, u@N@_mi_init_anchor   MODE (1 = SHADOW); INIT's anchor on the peer edge (core0, isa §8.11.3)
// Tags: @P1-<CLAUSE> (p1.md); @COVER-<N>. Assumes: props/vcore_env.svh (included first).
`ifdef FORMAL
wire [15:0] p1_d = env@N@_dout;
// classes (isa §5.2)
wire p1_jmp = p1_d[15:14] == 2'b00;
wire p1_wait = p1_d[15:14] == 2'b01 && !p1_d[7];
wire [1:0] p1_m = p1_d[6:5];
wire p1_inbc = p1_d[15:14] == 2'b01 && p1_d[7:5] == 3'b100;
wire p1_assert = p1_d[15:14] == 2'b01 && p1_d[7:6] == 2'b11;
wire p1_ldi = p1_d[15:13] == 3'b100, p1_alu = p1_d[15:13] == 3'b101;
wire [7:0] p1_op = p1_d[15:8];
wire p1_djnz = p1_op == 8'hC0;
wire p1_outb = p1_op == 8'hC4 && !p1_d[7], p1_inb = p1_op == 8'hC5 && !p1_d[7];
wire p1_pp = p1_op == 8'hC6, p1_evtw = p1_op == 8'hC7;
wire p1_set = p1_op == 8'hC8 || p1_op == 8'hC9 || p1_op == 8'hCA;
wire p1_evtsc = p1_op == 8'hCC || p1_op == 8'hCD;
wire p1_extmov = p1_op == 8'hCE || p1_op == 8'hCF;
wire p1_cfgw = p1_op == 8'hD0 && !p1_d[7], p1_ctl = p1_op == 8'hD1, p1_outcrc = p1_op == 8'hD2;
wire p1_init = p1_d[15:4] == 12'hD30;
// isa §3.4: classes that take 1 cycle and never stall
wire p1_one = p1_jmp || p1_djnz || p1_ldi || p1_alu || p1_assert || p1_set || p1_evtsc || p1_extmov || p1_cfgw ||
              p1_ctl || p1_outcrc || p1_init;
wire p1_rst = !rst_sync_n || env@N@_op_reset;
wire p1_ex = rst_sync_n && !env@N@_op_reset && !u@N@_trap && (u@N@_issue || u@N@_stall);
reg p1_past = 1'b0;
always @(posedge clock) p1_past <= 1'b1;

// ---- item 1: cycle counts ----
always @(*) if (rst_sync_n && !env@N@_op_reset && u@N@_issue && !u@N@_trap && p1_one) assert (u@N@_retire);                                // @P1-ONE
always @(*) if (rst_sync_n && !env@N@_op_reset && u@N@_issue && !u@N@_trap && p1_wait && p1_m == 2'b10) assert (u@N@_retire);             // @P1-POLL
always @(*) if (p1_ex && p1_wait && p1_m == 2'b00) assert (u@N@_retire == u@N@_met && u@N@_stall == !u@N@_met);        // @P1-W00
// TOUT after a POLL (isa:1885-1887) and after a WAIT m = 00 (not written, isa:1849)
reg p1_q_poll = 1'b0, p1_q_pmet = 1'b0, p1_q_w00 = 1'b0, p1_q_tout = 1'b0;
always @(posedge clock) begin
  p1_q_poll <= rst_sync_n && !env@N@_op_reset && u@N@_retire && p1_wait && p1_m == 2'b10;
  p1_q_pmet <= u@N@_met;
  p1_q_w00 <= rst_sync_n && !env@N@_op_reset && u@N@_retire && p1_wait && p1_m == 2'b00 && !u@N@_mi_init_anchor;
  p1_q_tout <= u@N@_tmr_tout;
end
always @(*) if (rst_sync_n && p1_q_poll) assert (u@N@_tmr_tout == !p1_q_pmet);                                          // @P1-POLL
always @(*) if (rst_sync_n && p1_q_w00) assert (u@N@_tmr_tout == p1_q_tout);                                             // @P1-W00
// ---- item 1/3: stall classes and FIFO / EVT blocking (isa §3.4, §3.7.1; NOSTALL = 0) ----
always @(*) if (p1_ex && u@N@_cfg_nostall && (p1_outb || p1_inb || p1_inbc || p1_pp)) assert (u@N@_retire);            // @P1-STALLCLS
always @(*) if (p1_ex && !u@N@_cfg_nostall && p1_pp && !p1_d[7]) assert (u@N@_stall == (u@N@_fifo_tx_count == 4'd0));   // @P1-STALL
always @(*) if (p1_ex && !u@N@_cfg_nostall && p1_pp && p1_d[7]) assert (u@N@_stall == (u@N@_fifo_rx_count == 4'd8));    // @P1-STALL
always @(*) if (p1_ex && p1_evtw) assert (u@N@_stall == ((evt_q & p1_d[7:0]) == 8'd0));                                // @P1-STALL

// ---- item 2: next issue (T-1) ----
function [7:0] p1_next(input [7:0] p, input [7:0] ws, input [7:0] we);
  p1_next = (p == we) ? ws : p + 8'd1;
endfunction
wire [7:0] p1_n1 = p1_next(u@N@_pc, u@N@_cfg_ws, u@N@_cfg_we);
wire [7:0] p1_n2 = p1_next(p1_n1, u@N@_cfg_ws, u@N@_cfg_we);
wire p1_skip = p1_wait && (p1_m == 2'b01 || p1_m == 2'b10) && u@N@_met;
wire [7:0] p1_na = (p1_jmp && u@N@_met) || (p1_djnz && u@N@_x != 16'd1) ? p1_d[7:0] : p1_skip ? p1_n2 : p1_n1;
wire p1_init_hold_begins = (@N@ == 0) && p1_init && u@N@_mi_mode;   // INIT in SHADOW on core 0 (isa:3477-3479)
wire p1_nohalt = !env@N@_op_stop && !env@N@_op_reset && !u@N@_div_div_halt && !u@N@_step;
wire p1_next_ante = rst_sync_n && u@N@_retire && p1_nohalt && !p1_init_hold_begins;
reg p1_q_next = 1'b0; reg [7:0] p1_q_na = 8'd0;
always @(posedge clock) begin p1_q_next <= p1_next_ante; p1_q_na <= p1_na; end
always @(*) if (p1_next_ante) assert (u@N@_ren && u@N@_addr == p1_na);                                                 // @P1-NEXT
always @(*) if (rst_sync_n && p1_q_next) assert (u@N@_pc == p1_q_na && !u@N@_halted && !u@N@_refetch && !u@N@_hold);  // @P1-NEXT

// ---- item 6: sticky tick (isa §3.8.1) ----
wire p1_cons = u@N@_retire && ((p1_wait && p1_d[12:8] == 5'd0 && !p1_d[13] && u@N@_met) || p1_outb || p1_inb || p1_inbc);
wire p1_anchor = (u@N@_retire && p1_wait && p1_d[4] && u@N@_met) || u@N@_mi_init_anchor;   // isa §3.5.7, §8.11.3
wire p1_clr = env@N@_op_reset || p1_anchor || u@N@_cfg_nco_restart;
reg p1_q_tp = 1'b0;
always @(posedge clock) p1_q_tp <= p1_clr ? 1'b0 : (u@N@_nco_tick_d || (u@N@_nco_tickp && !p1_cons));
reg p1_q_live = 1'b0;
always @(posedge clock) p1_q_live <= rst_sync_n;
always @(*) if (rst_sync_n && p1_q_live && p1_past) assert (u@N@_nco_tickp == p1_q_tp);                                 // @P1-TICKP
always @(*) if (rst_sync_n) assert (u@N@_nco_tick_d == (u@N@_nco_tick && !e@N@_engine_owned));                         // @P1-TICKP
always @(*) if (rst_sync_n && u@N@_halted) assert (!u@N@_nco_tick);                                                     // @P1-TICKP

// ---- item 7: core control (isa §2.16, §3.14) ----
reg p1_q_start = 1'b0, p1_q_step = 1'b0, p1_q_stop = 1'b0, p1_q_trap = 1'b0, p1_q_reset = 1'b0;
reg [7:0] p1_q_pc = 8'd0, p1_q_stoppc = 8'd0;
always @(posedge clock) begin
  p1_q_start <= rst_sync_n && !env@N@_op_reset && (env@N@_op_start || env@N@_op_step) && u@N@_halted;
  p1_q_step <= env@N@_op_step;
  p1_q_stop <= rst_sync_n && !env@N@_op_reset && env@N@_op_stop && !u@N@_halted;
  p1_q_trap <= rst_sync_n && !env@N@_op_reset && u@N@_trap;
  p1_q_reset <= rst_sync_n && env@N@_op_reset;
  p1_q_pc <= u@N@_pc;
  p1_q_stoppc <= u@N@_retire ? p1_na : u@N@_pc;
end
always @(*) if (rst_sync_n && p1_q_start)
  assert (u@N@_refetch && u@N@_ren && u@N@_addr == u@N@_pc && u@N@_pc == p1_q_pc && u@N@_step == p1_q_step && !u@N@_issue && !u@N@_retire);  // @P1-START
always @(*) if (rst_sync_n && p1_q_stop) assert (u@N@_halted && !u@N@_step && u@N@_pc == p1_q_stoppc);                  // @P1-STOP
always @(*) if (rst_sync_n && p1_q_trap) assert (u@N@_halted && !u@N@_step && u@N@_pc == p1_q_pc && u@N@_ill);          // @P1-TRAP
always @(*) if (rst_sync_n && p1_q_reset) assert (u@N@_halted && !u@N@_step && u@N@_pc == 8'd0);                       // @P1-RESET

`ifdef COVER_JOB
always @(*) cover (rst_sync_n && u@N@_issue && !u@N@_trap && p1_jmp && u@N@_met);  // @COVER-P1_ONE
always @(*) cover (rst_sync_n && u@N@_retire && p1_wait && p1_m == 2'b10 && !u@N@_met);  // @COVER-P1_POLL
always @(*) cover (p1_ex && p1_wait && p1_m == 2'b00 && u@N@_stall);  // @COVER-P1_W00
always @(*) cover (p1_ex && !u@N@_cfg_nostall && p1_pp && !p1_d[7] && u@N@_stall);  // @COVER-P1_STALL
always @(*) cover (p1_ex && p1_evtw && u@N@_stall);  // @COVER-P1_STALL_EVTW
always @(*) cover (p1_next_ante && p1_skip);  // @COVER-P1_NEXT
always @(*) cover (rst_sync_n && u@N@_nco_tickp && u@N@_nco_tick_d && p1_cons);  // @COVER-P1_TICKP
always @(*) cover (rst_sync_n && p1_q_start && p1_q_step);  // @COVER-P1_START
always @(*) cover (rst_sync_n && p1_q_stop);  // @COVER-P1_STOP
always @(*) cover (rst_sync_n && p1_q_trap);  // @COVER-P1_TRAP
always @(*) cover (rst_sync_n && env@N@_op_reset && u@N@_stall);  // @COVER-P1_RESET
`endif
`endif

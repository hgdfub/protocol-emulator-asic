// P2 binding (W7-F1 step 3, role 壬). Statement: test/formal/props/p2.md (committed first, 1cb3426d). This file is
// `include`d into the generated flat module protoemu_core_view (V-CORE, test/formal/README.md section 1.2); the runner
// replaces every @N@ by the job's core index before the read, so it binds core n. Bound names (ports and registers of
// protoemu_core_view; product names, hw/README.md 15.1, 15.2, 15.10.2) and their spec meaning:
//   clock, rst_sync_n                the chip clock; rst_sync_n = 0 while the chip reset is asserted (isa §2.17)
//   env@N@_dout (16 b)                 DOUT of core n's program macro (isa §3.1.3), from the M1 stand-in under vcore_top
//   env@N@_op_stop, env@N@_op_reset    an accepted STOP / per-core RESET OP for core n in this cycle (isa §3.14.1)
//   u@N@_pc (8 b)                      PC (isa §3.3.4); u@N@_ren, u@N@_addr: REN(c), ADDR(c) of the fetch (isa §3.3.2)
//   u@N@_retire, u@N@_refetch, u@N@_hold, u@N@_halted   the P1 monitor names of isa §3.14.8 (cycle classes, isa §3.1.2)
//   u@N@_step                          the STEP flag (isa §2.16)
//   u@N@_met                           met(c) = cond[idx](c) XOR i of the word in DOUT (isa §3.5.1); the 32 condition
//                                      sources are not re-derived here (reading in p2.md binding section)
//   u@N@_x (16 b)                      X as held (DJNZ: taken iff X != 1, isa §3.4)
//   u@N@_cfg_ws, u@N@_cfg_we (8 b)     WRAP_START, WRAP_END as held (isa §3.6)
//   u@N@_div_div_halt                  a divergence halt of core n in this cycle (isa §3.14.5)
//   u@N@_mi_mode                       MODE (1 = SHADOW); with INIT in RTL on core 0 an INIT in SHADOW sets INIT_HOLD
//                                      (isa:3477-3479), T-1's one exception
// Tags: @P2-WRAP, @P2-SKIP1, @P2-SKIP2 (p2.md); @COVER-<N>. Assumes: props/vcore_env.svh (included first).
`ifdef FORMAL
// class of the word in DOUT (isa §5.2)
wire [15:0] p2_d = env@N@_dout;
wire p2_wait = p2_d[15:14] == 2'b01 && p2_d[7] == 1'b0;                   // WAIT 01iccccc0mmaoooo (m != 11 legal)
wire p2_skipcls = p2_wait && (p2_d[6:5] == 2'b01 || p2_d[6:5] == 2'b10);  // WAIT m = 01 (TR) or m = 10 (POLL)
wire p2_jmp = p2_d[15:14] == 2'b00;                                       // JMP 00iccccctttttttt
wire p2_djnz = p2_d[15:8] == 8'hC0;                                       // DJNZ 11000000tttttttt
wire p2_init = p2_d[15:4] == 12'hD30;                                     // INIT 110100110000opvv
wire p2_met = u@N@_met;
// NA(I) = next(p) for the retiring word: not a taken JMP/DJNZ, not a WAIT m = 01 / POLL on its met path (isa §3.4)
wire p2_na_n1 = !(p2_jmp && p2_met) && !(p2_djnz && u@N@_x != 16'd1) && !(p2_skipcls && p2_met);
wire p2_skip = p2_skipcls && p2_met;
// INIT that sets INIT_HOLD: core 0 (shadow hardware, INIT in RTL) in SHADOW (isa:3477-3479)
wire p2_init_hold_begins = (@N@ == 0) && p2_init && u@N@_mi_mode;
// the core does not halt at edge c+1 (T-1; isa §3.14): no STOP, RESET, divergence halt in c, not in a step
wire p2_nohalt = !env@N@_op_stop && !env@N@_op_reset && !u@N@_div_div_halt && !u@N@_step;
wire [7:0] p2_ws = u@N@_cfg_ws, p2_we = u@N@_cfg_we;
wire [7:0] p2_next_ws = (p2_ws == p2_we) ? p2_ws : p2_ws + 8'd1;          // next(WS) (isa:1940)
wire p2_ante = rst_sync_n && u@N@_retire && p2_nohalt && !p2_init_hold_begins;
// cycle c's facts, held one cycle for the check in c+1
reg p2_q_wrap = 1'b0, p2_q_skip1 = 1'b0, p2_q_skip2 = 1'b0;
reg [7:0] p2_q_ws = 8'd0, p2_q_nws = 8'd0;
always @(posedge clock) begin
  p2_q_wrap  <= p2_ante && u@N@_pc == p2_we && p2_na_n1;
  p2_q_skip1 <= p2_ante && p2_we != 8'd0 && u@N@_pc == p2_we - 8'd1 && u@N@_pc >= p2_ws && p2_skip;
  p2_q_skip2 <= p2_ante && u@N@_pc == p2_we && p2_skip;
  p2_q_ws <= p2_ws;
  p2_q_nws <= p2_next_ws;
end
// "the instruction at q issues in c+1" (p2.md Terms): REN(c) = 1, ADDR(c) = q (checked in c), and in c+1 PC = q and a
// running non-refetch non-hold cycle; a chip reset in c+1 voids the check (T-1)
wire p2_issue_ok_c = u@N@_ren;
always @(*) if (p2_ante && u@N@_pc == p2_we && p2_na_n1) assert (u@N@_ren && u@N@_addr == p2_ws);                      // @P2-WRAP
always @(*) if (p2_ante && p2_we != 8'd0 && u@N@_pc == p2_we - 8'd1 && u@N@_pc >= p2_ws && p2_skip)
  assert (u@N@_ren && u@N@_addr == p2_ws);                                                                             // @P2-SKIP1
always @(*) if (p2_ante && u@N@_pc == p2_we && p2_skip) assert (u@N@_ren && u@N@_addr == p2_next_ws);                // @P2-SKIP2
always @(*) if (rst_sync_n && p2_q_wrap)
  assert (u@N@_pc == p2_q_ws && !u@N@_halted && !u@N@_refetch && !u@N@_hold);                                          // @P2-WRAP
always @(*) if (rst_sync_n && p2_q_skip1)
  assert (u@N@_pc == p2_q_ws && !u@N@_halted && !u@N@_refetch && !u@N@_hold);                                          // @P2-SKIP1
always @(*) if (rst_sync_n && p2_q_skip2)
  assert (u@N@_pc == p2_q_nws && !u@N@_halted && !u@N@_refetch && !u@N@_hold);                                         // @P2-SKIP2

`ifdef COVER_JOB
always @(*) cover (p2_ante && u@N@_pc == p2_we && p2_na_n1 && p2_ws != p2_we + 8'd1);  // @COVER-P2_WRAP
always @(*) cover (p2_ante && p2_we != 8'd0 && u@N@_pc == p2_we - 8'd1 && u@N@_pc >= p2_ws && p2_skip);  // @COVER-P2_SKIP1
always @(*) cover (p2_ante && u@N@_pc == p2_we && p2_skip);  // @COVER-P2_SKIP2
always @(*) cover (rst_sync_n && p2_q_wrap && !u@N@_halted);  // @COVER-P2_WRAP_NEXT
`endif
`endif

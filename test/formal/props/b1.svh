// B1 binding (W7-F1 step 3, role 壬). Statement: test/formal/props/b1.md (committed first, 1cb3426d). Included into
// protoemu_core_view (V-CORE, README section 1.2), @N@ = the job's core index. Bound names and their spec meaning:
//   clock, rst_sync_n                  chip clock; rst_sync_n = 0 while the chip reset is asserted (isa §2.17)
//   env@N@_op_reset                    a per-core RESET OP for core n in this cycle (isa §3.14.7)
//   u@N@_nco_tick                      tickev(x): the NCO tick event of core n after every suppression (anchor, restart,
//                                      clock-recovery re-phase), delivered or engine-owned (hw/README.md 18.3 `tick`;
//                                      isa:1601, 2117); its schedule is not part of B1 (b1.md, reading)
//   core@N@_<r> for r in the B1 set of isa §6.4.3 (isa:4723-4740), the product's registers of those names
//                                      (hw/README.md 18.6-18.7): nrzi_st, stuff_cnt, crc_r, tx_ph, slot_cnt, crc_p,
//                                      end_p, rxbit, txcls, sync_z, pidreg, rx_bits, hb, crc_bb, stf_pend, stf_stk, acc_l
//   e@N@_out_we, e@N@_oe_we (4 b each) the engine's write enables of core n's vpin out/oe latches at the next edge
//                                      (Engine.O, wired to the core's eng_out_we/eng_oe_we as hw/rtl/boundary.ml does)
//   u@N@_retire, u@N@_halted, u@N@_cfg_be_pins (covers only)
// Tags: @B1-HOLD, @B1-PINS, @B1-RESET (b1.md); @COVER-<N>. Assumes: props/vcore_env.svh (included first).
`ifdef FORMAL
wire [69:0] b1_set = {core@N@_nrzi_st, core@N@_stuff_cnt, core@N@_crc_r, core@N@_tx_ph, core@N@_slot_cnt, core@N@_crc_p,
                       core@N@_end_p, core@N@_rxbit, core@N@_txcls, core@N@_sync_z, core@N@_pidreg, core@N@_rx_bits,
                       core@N@_hb, core@N@_crc_bb, core@N@_stf_pend, core@N@_stf_stk, core@N@_acc_l};
// widths (isa §6.4.3): 1 + 4 + 16 + 3 + 4 + 1 + 1 + 1 + 2 + 2 + 8 + 7 + 16 + 1 + 1 + 1 + 1 = 70 bits
wire b1_tick = u@N@_nco_tick;
wire b1_rst = !rst_sync_n || env@N@_op_reset;
reg [69:0] b1_q = 70'd0;
reg b1_q_hold = 1'b0, b1_q_rst = 1'b0;
always @(posedge clock) begin
  b1_q <= b1_set;
  b1_q_hold <= !b1_tick && !b1_rst;
  b1_q_rst <= b1_rst;
end
reg b1_past = 1'b0;
always @(posedge clock) b1_past <= 1'b1;
always @(*) if (b1_past && rst_sync_n && b1_q_hold) assert (b1_set == b1_q);  // @B1-HOLD
always @(*) if (!b1_tick) assert (e@N@_out_we == 4'd0 && e@N@_oe_we == 4'd0);  // @B1-PINS
always @(*) if (b1_past && b1_q_rst) assert (b1_set == 70'd0);  // @B1-RESET

`ifdef COVER_JOB
always @(*) cover (b1_past && rst_sync_n && !b1_q_rst && b1_set != b1_q);  // @COVER-B1_TICK_CHANGE
always @(*) cover (rst_sync_n && !b1_tick && !b1_rst && u@N@_retire && !u@N@_halted);  // @COVER-B1_NOTICK_RUN
always @(*) cover (b1_past && rst_sync_n && !b1_q_rst && b1_set != b1_q && u@N@_cfg_be_pins[5]);  // @COVER-B1_PKT
`endif
`endif

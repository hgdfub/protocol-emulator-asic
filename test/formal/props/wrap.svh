// LONG-010 and LAT-022 binding (W7-F2, role 壬). Statement: test/formal/props/wrap.md (committed first, 448c8fb4).
// Included into the generated flat module protoemu_chip (test/formal/README.md S2). Bound names and their spec meaning:
//   \u_boundary$chip_cycle        (32 b)  CNT, the boundary cycle counter (hw/README.md 16.2.4; isa §3.1.1)
//   \u_boundary$chip_latch_kind   (2 b)   the latch's kind field, 00 = empty (isa §8.9.2)
//   \u_boundary$chip_latch_cycle  (32 b)  the latch's cycle field (isa §8.9.2)
//   \u_boundary$chip_scrub_active         the scrub flag: an OP while it is 1 has no effect (isa:2304; the flag equals the
//                                         counted window, P6 @P6-SCRUB, proved by k-induction from RESET)
//   \u_reset_sync$rs_sync                 rst_sync_n (isa §3.13.1)
//   \u_host_if$hif_op_valid/_type/_addr, \u_host_if$hif_pop_now, \u_host_if$hif_pop_core   the OP bus of isa A.8, formed
//                                         as hw/README.md 23.4 states (the same formula as p6.svh)
// Tags: @LONG010-STEP, @LONG010-ZERO, @LAT022-TAKE, @LAT022-HOLD; @ASSUME-<N>, @COVER-<N>.

wire        wr_opv = \u_host_if$hif_pop_now | \u_host_if$hif_op_valid ;
wire [2:0]  wr_opt = {\u_host_if$hif_pop_now | \u_host_if$hif_op_type [2], \u_host_if$hif_op_type [1:0]};
wire [9:0]  wr_opa = {(\u_host_if$hif_pop_now ? \u_host_if$hif_pop_core : 2'b00) | \u_host_if$hif_op_addr [9:8],
                      \u_host_if$hif_op_addr [7:0]};
// the clear-divergence-latch OP (class 9: type 2, unit 3, sub 1, data 0x0000; isa A.8) outside the scrub (an OP in the
// scrub has no effect, isa:2304). data = 0 added after run w7f2-b4: a core-control OP with data != 0 is rejected (A.8
// totality row 2), so it is no clear; without the term the FREE check counted a rejected OP as a clear
wire        wr_clr = wr_opv && wr_opt == 3'd2 && wr_opa == 10'h301 && !\u_host_if$hif_pop_now &&
                     \u_host_if$hif_op_data == 16'h0000 && !\u_boundary$chip_scrub_active ;

// values of cycle c, seen in c+1
reg        wr_pv = 1'b0;
reg        wr_rs_q, wr_clr_q;
reg [31:0] wr_cnt_q, wr_lc_q;
reg [1:0]  wr_kind_q;
always @(posedge clk) begin
  wr_pv <= 1'b1;
  wr_rs_q <= \u_reset_sync$rs_sync ; wr_clr_q <= wr_clr;
  wr_cnt_q <= \u_boundary$chip_cycle ; wr_lc_q <= \u_boundary$chip_latch_cycle ; wr_kind_q <= \u_boundary$chip_latch_kind ;
end
wire wr_step = wr_pv && wr_rs_q && \u_reset_sync$rs_sync ;   // c and c+1 out of reset

`ifdef FORMAL
always @(*) if (wr_step) assert (\u_boundary$chip_cycle == wr_cnt_q + 32'd1);                         // @LONG010-STEP
always @(*) if (wr_pv && !wr_rs_q && \u_reset_sync$rs_sync ) assert (\u_boundary$chip_cycle == 32'd0);  // @LONG010-ZERO
wire wr_take = wr_step && \u_boundary$chip_latch_kind != 2'b00 && (wr_kind_q == 2'b00 || wr_clr_q);
always @(*) if (wr_take) assert (\u_boundary$chip_latch_cycle == wr_cnt_q);  // @LAT022-TAKE
always @(*) if (wr_step && wr_kind_q != 2'b00 && !wr_clr_q) assert (\u_boundary$chip_latch_cycle == wr_lc_q);  // @LAT022-HOLD

`ifdef INIT_RESET
always @(*) if ($initstate) assume (!rst_n);  // @ASSUME-RESET
`endif
`ifdef INIT_POSTLOAD_NCOB
// W7-F2 round 2 (run w7f2-r2a): no property here reads the recorder, so prep removes the recorder SRAM from the view
// before the start simulation and the load comparison's start-sim case finds its words missing. A keep wire on the
// macro's read data (A_DOUT of rec_sram) keeps it; no assume, no assertion. The net number is bound for one pin only
// (4d5de8f5, chip sha256 6853e64e...; W7-F2 round 4, ROUND4.md item 1): test/formal/f2_pin.py checks by structure that
// it is rec_sram's A_DOUT on the chip being judged and refuses every other chip.
(* keep *) wire [15:0] wr_rec_keep = _7720[15:0];
`endif
`ifdef COVER_JOB
`ifdef INIT_RESET
always @(*) cover (!$initstate && \u_reset_sync$rs_sync );  // @COVER-RESET
`endif
`ifdef INIT_FREE
// the wrap and a latch write at the wrap (arbitrary start: the counter can start at 2^32 - 1)
always @(*) cover (wr_step && wr_cnt_q == 32'hFFFFFFFF);                                                  // @COVER-WRAP
always @(*) cover (wr_step && wr_cnt_q == 32'hFFFFFFFF && wr_kind_q == 2'b00 && \u_boundary$chip_latch_kind != 2'b00);  // @COVER-LAT_AT_MAX
always @(*) cover (wr_step && wr_cnt_q == 32'h0 && wr_kind_q == 2'b00 && \u_boundary$chip_latch_kind != 2'b00);  // @COVER-LAT_AT_ZERO
always @(*) cover (wr_pv && !wr_rs_q && \u_reset_sync$rs_sync );                                         // @COVER-RELEASE
`endif
`ifdef INIT_POSTLOAD_NCOB
// after-load start POSTLOAD_NCOB (jobs_w7f2.py SCRIPT_NCO, start after the CTRL START of core0, whose program NOP, NOP,
// 0x0000 traps, isa §4.21): the latch empty at the start, then a latch take (the trap's FW 0x40 entry, isa §8.9.2-8.9.3)
// reachable from a load-compared start (W7-F2 round 2, ROUND2.md item 3: the reachable red of @LAT022-TAKE)
always @(*) cover ($initstate && \u_boundary$chip_latch_kind == 2'b00 && \u_reset_sync$rs_sync && !\u_boundary$chip_scrub_active );  // @COVER-POSTLOAD_NCOB
always @(*) cover (wr_take);  // @COVER-LAT_TAKE_NCOB
`endif
`endif
`endif

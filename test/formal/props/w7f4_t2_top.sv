// T2 binding (W7-F4, role 壬). Statement: props/t2.md (committed first, 66881d15); terms props/rec_terms.md. View V-PART
// (README section 14.1): copies a, b of the product chip, every pad free PER COPY (the SPI pads ui_in[7:5] included,
// tape:387), rst_n shared (both copies start from the same chip reset); every u_boundary$ register cut to a free value
// PER COPY, so host_if's read-only gating inputs from the boundary (run state, RAN, FIFO counts, BUSY, ...) are free per
// copy as A.11 says (isa:10812-10814); round 4 (t2.md T2-R3, ruling W7-168, errata docs/plans/w7-errata/isa-A11-T2.md):
// the recorder status host_if reads is wired from the copy's own recorder, as in the product (job part without cutw:
// jobs t2w_*). The T2-R2 cut of rounds 2-3 (the wires _673 rec_state, _11 rec_ovf, _96 chain_empty, _58 rec_wcnt,
// _57 rec_dout of pin 4d5de8f5 cut to a free value per copy by f4_pin.py part key cutw, README 14.5) stays a job
// parameter (jobs_w7f4.t2_part(status="free"): jobs t2s_*, t2r2_red; a finding, t2.md). Bundle observation:
// props/w7f4_bun.sv. Bound names: the OP-bus registers of host_if
// (u_host_if$hif_op_valid/_type/_addr/_data, hif_pop_now, hif_pop_core), composed as host_if.ml drives the bus; the
// recorder names of w7f4_bun.sv. Tags: @T2-OP (t2.md), @T2-L-<n> lemmas (T2_LEMMAS), @ASSUME-RESET, @COVER-<n>.
module w7f4_t2_top (input clk, input rst_n, input [7:0] ui_a, input [7:0] uio_a, input [7:0] ui_b, input [7:0] uio_b);
`include "part_cut.vh"
  wire [7:0] uo_a, uio_out_a, uio_oe_a, uo_b, uio_out_b, uio_oe_b;
  protoemu_chip   a (.clk(clk), .rst_n(rst_n), .ui_in(ui_a), .uio_in(uio_a), .uo_out(uo_a), .uio_out(uio_out_a),
                     .uio_oe(uio_oe_a)
`include "part_conn_a.vh"
                     );
  protoemu_chip_b b (.clk(clk), .rst_n(rst_n), .ui_in(ui_b), .uio_in(uio_b), .uo_out(uo_b), .uio_out(uio_out_b),
                     .uio_oe(uio_oe_b)
`include "part_conn_b.vh"
                     );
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
  w7f4_bun bun_a (.clk(clk), .rs(a_rs), .q(a_q), .wen(a_wen), .st(a_st),
                 .ffq({a_f11, a_f10, a_f9, a_f8, a_f7, a_f6, a_f5, a_f4, a_f3, a_f2, a_f1, a_f0}),
                 .obs(a_obs), .intape(a_in), .nw(a_nw), .kind(a_kind), .pin(a_pin), .hop(a_hop),
                 .hopw(a_hopw), .words(a_words));
  wire         b_rs;   // @BIND b.u_reset_sync$rs_sync
  wire [3:0]   b_q;    // @BIND b.u_recorder$rec_q
  wire         b_wen;  // @BIND b.u_recorder$rec_wen
  wire [1:0]   b_st;   // @BIND b.u_recorder$rec_state_q
  wire [15:0]  b_f0;   // @BIND b.u_recorder$rec_ffq_0
  wire [15:0]  b_f1;   // @BIND b.u_recorder$rec_ffq_1
  wire [15:0]  b_f2;   // @BIND b.u_recorder$rec_ffq_2
  wire [15:0]  b_f3;   // @BIND b.u_recorder$rec_ffq_3
  wire [15:0]  b_f4;   // @BIND b.u_recorder$rec_ffq_4
  wire [15:0]  b_f5;   // @BIND b.u_recorder$rec_ffq_5
  wire [15:0]  b_f6;   // @BIND b.u_recorder$rec_ffq_6
  wire [15:0]  b_f7;   // @BIND b.u_recorder$rec_ffq_7
  wire [15:0]  b_f8;   // @BIND b.u_recorder$rec_ffq_8
  wire [15:0]  b_f9;   // @BIND b.u_recorder$rec_ffq_9
  wire [15:0]  b_f10;   // @BIND b.u_recorder$rec_ffq_10
  wire [15:0]  b_f11;   // @BIND b.u_recorder$rec_ffq_11
  wire         b_obs, b_in, b_hop;
  wire [3:0]   b_nw;
  wire [2:0]   b_kind;
  wire [95:0]  b_pin;
  wire [47:0]  b_hopw;
  wire [143:0] b_words;
  w7f4_bun bun_b (.clk(clk), .rs(b_rs), .q(b_q), .wen(b_wen), .st(b_st),
                 .ffq({b_f11, b_f10, b_f9, b_f8, b_f7, b_f6, b_f5, b_f4, b_f3, b_f2, b_f1, b_f0}),
                 .obs(b_obs), .intape(b_in), .nw(b_nw), .kind(b_kind), .pin(b_pin), .hop(b_hop),
                 .hopw(b_hopw), .words(b_words));
  wire         a_opv0;  // @BIND a.u_host_if$hif_op_valid
  wire [2:0]   a_opt0;  // @BIND a.u_host_if$hif_op_type
  wire [9:0]   a_opa0;  // @BIND a.u_host_if$hif_op_addr
  wire [15:0]  a_opd0;  // @BIND a.u_host_if$hif_op_data
  wire         a_popn;  // @BIND a.u_host_if$hif_pop_now
  wire [1:0]   a_popc;  // @BIND a.u_host_if$hif_pop_core
  // the OP bus as host_if drives it (hw/rtl/host_if.ml, the bus of the non-pop registers and the pop strobe)
  wire         a_opv = a_popn | a_opv0;
  wire [2:0]   a_opt = {a_popn | a_opt0[2], a_opt0[1:0]};
  wire [9:0]   a_opa = {(a_popn ? a_popc : 2'b00) | a_opa0[9:8], a_opa0[7:0]};
  reg          a_opv_p = 1'b0;
  reg  [2:0]   a_opt_p = 3'd0;
  reg  [9:0]   a_opa_p = 10'd0;
  reg  [15:0]  a_opd_p = 16'd0;
  always @(posedge clk) begin
    a_opv_p <= a_opv; a_opt_p <= a_opt; a_opa_p <= a_opa; a_opd_p <= a_opd0;
  end
  wire         b_opv0;  // @BIND b.u_host_if$hif_op_valid
  wire [2:0]   b_opt0;  // @BIND b.u_host_if$hif_op_type
  wire [9:0]   b_opa0;  // @BIND b.u_host_if$hif_op_addr
  wire [15:0]  b_opd0;  // @BIND b.u_host_if$hif_op_data
  wire         b_popn;  // @BIND b.u_host_if$hif_pop_now
  wire [1:0]   b_popc;  // @BIND b.u_host_if$hif_pop_core
  // the OP bus as host_if drives it (hw/rtl/host_if.ml, the bus of the non-pop registers and the pop strobe)
  wire         b_opv = b_popn | b_opv0;
  wire [2:0]   b_opt = {b_popn | b_opt0[2], b_opt0[1:0]};
  wire [9:0]   b_opa = {(b_popn ? b_popc : 2'b00) | b_opa0[9:8], b_opa0[7:0]};
  reg          b_opv_p = 1'b0;
  reg  [2:0]   b_opt_p = 3'd0;
  reg  [9:0]   b_opa_p = 10'd0;
  reg  [15:0]  b_opd_p = 16'd0;
  always @(posedge clk) begin
    b_opv_p <= b_opv; b_opt_p <= b_opt; b_opa_p <= b_opa; b_opd_p <= b_opd0;
  end
  wire both  = a_obs && b_obs;
  wire prem  = a_hop == b_hop && a_hopw == b_hopw;   // the operation records of B(c), presence included (t2.md)
  wire opeq  = a_opv_p == b_opv_p && (!a_opv_p || (a_opt_p == b_opt_p && a_opa_p == b_opa_p && a_opd_p == b_opd_p));
`ifdef FORMAL
`ifdef INIT_RESET
  always @(*) if ($initstate) assume (!rst_n);  // @ASSUME-RESET
`endif
  always @(*) if (both && a_in && b_in && prem) assert (opeq);  // @T2-OP
`ifdef T2_LEMMAS
`endif
`ifdef COVER_JOB
`ifdef INIT_RESET
  always @(*) cover (!$initstate && rst_n);  // @COVER-RESET
`endif
  always @(*) cover (both && a_in && b_in && prem && a_opv_p && b_opv_p);                  // @COVER-OP
  always @(*) cover (both && a_in && b_in && prem && a_opv_p && b_opv_p && a_opt_p == 3'd4); // @COVER-POP
  always @(*) cover (both && a_in && b_in && a_opv_p != b_opv_p);                         // @COVER-NOOP
  always @(*) cover (both && !a_in && !b_in && a_opv_p);                                  // @COVER-OUTSIDE
`endif
`endif
endmodule

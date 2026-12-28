// T1 binding (W7-F4, role 壬). Statement: props/t1.md (committed first, 66881d15); terms props/rec_terms.md. View V-PART
// (README section 14.1) through test/formal/f4_pin.py (README 14.5): copies a, b of the product chip. Round 2 (ROUND2.md
// item 3, strict T1-R1, ruling W7-109 (4)(c)): every input is free PER COPY except (i) the self-drive mask
// u_boundary$chip_rbe2, cut to one free value shared by the copies (tape:386 "with identical self-drive masks"; part key
// share) and (ii) the pair setting REC_CFG1 (u_host_if$hif_rec_cfg1), cut to one free value shared by the copies (part
// key xcut; t1.md T1-R1: with a different pair SHORT_PIN 13 means different bits, tape:575-578). So the SPI pads
// ui_in[7:5], every other u_boundary$ register (the OP bus inputs, CNT, the MISR inputs, BUSY, RAN, ...) and every V pad
// are free and independent in a and b; rst_n is shared (t1.md: both copies start from the same chip reset). host_if,
// the reset and input synchronisers, the recorder, the record-SRAM stand-in and the trace port are the product's, one
// per copy. Bundle observation: props/w7f4_bun.sv. Bound names (spec meaning): chip_m = M (tape:280); chip_sync2 = V
// (tape:261); u_boundary$chip_rbe2 = the self-drive mask (M = V AND NOT {rbe2, 5'b0}); u_recorder$rec_q, rec_wen,
// rec_state_q, rec_ffq_k; u_reset_sync$rs_sync = rst_sync_n; numbered nets of pin 4d5de8f5 (chip 6853e64e) only (f4_pin.py NETS, checked
// against the chip judged before SBY): _6876, _6957, _5880 = the composed pin part (pin word 0, pin word 1, np).
// Tags: @T1-M, @T1-SAME-TAPE (t1.md; T1_SKIP_SAME_TAPE leaves @T1-SAME-TAPE out, for the T1-M-only jobs t1m_*),
// @T1-L-<n> strengthening lemmas (T1_LEMMAS, EFFORT.txt F4), @ASSUME-RESET, @COVER-<n>.
module w7f4_t1_top (input clk, input rst_n, input [7:0] ui_a, input [7:0] uio_a, input [7:0] ui_b, input [7:0] uio_b);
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
  wire [12:0]  a_m;    // @BIND a.chip_m
  wire [12:0]  a_v;    // @BIND a.chip_sync2
  wire [7:0]   a_rbe2; // @BIND a.u_boundary$chip_rbe2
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
  wire [12:0]  b_m;    // @BIND b.chip_m
  wire [12:0]  b_v;    // @BIND b.chip_sync2
  wire [7:0]   b_rbe2; // @BIND b.u_boundary$chip_rbe2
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
  // M, V and the mask of cycle c, read at t = c+1 with the bundle of c
  reg [12:0] a_mp = 13'd0, b_mp = 13'd0, a_vp = 13'd0, b_vp = 13'd0;
  reg [7:0]  rbe2_p = 8'd0;
  always @(posedge clk) begin
    a_mp <= a_m; b_mp <= b_m; a_vp <= a_v; b_vp <= b_v; rbe2_p <= a_rbe2;
  end
  // Premise (t1.md; ROUND2.md item 2, review F2): in a cycle c that is a tape cycle of BOTH copies the pin parts are
  // compared as they entered the chain (eqpin: the queue words, rec_terms R-4); in a cycle that is a tape cycle of
  // exactly one copy (the other refused its bundle or was not recording: the cycle where @T1-SAME-TAPE is asserted) the
  // recorder's composed pin parts are compared (np, pin word 0, pin word 1 of each copy, as recorder.ml composes them
  // before the acceptance rule), and the copy in the tape must not have an origin (a refused bundle is never an origin
  // bundle, tape:1105-1106, so an origin pin part differs from it).
  wire [15:0] a_cw0;   // @BIND a._6876
  wire [15:0] a_cw1;   // @BIND a._6957
  wire [1:0]  a_cnp;   // @BIND a._5880
  wire [15:0] b_cw0;   // @BIND b._6876
  wire [15:0] b_cw1;   // @BIND b._6957
  wire [1:0]  b_cnp;   // @BIND b._5880
  reg eqc_p = 1'b1;
  always @(posedge clk) eqc_p <= a_cnp == b_cnp && a_cw0 == b_cw0 && a_cw1 == b_cw1;
  wire both  = a_obs && b_obs;
  wire anyin = a_in || b_in;
  wire eqpin = a_kind == b_kind && a_pin == b_pin;
  wire orgin = (a_in && a_kind >= 3'd3) || (b_in && b_kind >= 3'd3);
  wire peq   = (a_in && b_in) ? eqpin : (a_in != b_in) ? (eqc_p && !orgin) : 1'b1;
  wire org   = a_in && b_in && a_kind >= 3'd3;   // both copies at an origin (equal kinds when eqpin): a new tape
  // t1_ok: the pin parts were identical in every tape cycle (of either copy) of the current tapes before c, and both
  // copies were in the tape in each of them; an origin of both copies restarts it (rec_terms R-2, t1.md T1-R2)
  reg  t1_ok = 1'b1;
  wire prem  = peq && (org || t1_ok);
  always @(posedge clk) if (both && anyin) t1_ok <= prem && a_in == b_in;
`ifdef FORMAL
`ifdef INIT_RESET
  always @(*) if ($initstate) assume (!rst_n);  // @ASSUME-RESET
`endif
`ifndef T1_SKIP_SAME_TAPE
  always @(*) if (both && anyin && prem) assert (a_in == b_in);             // @T1-SAME-TAPE
`endif
  always @(*) if (both && a_in && b_in && prem) assert (a_mp == b_mp);       // @T1-M
`ifdef T1_LEMMAS
`endif
`ifdef COVER_JOB
`ifdef INIT_RESET
  always @(*) cover (!$initstate && rst_n);  // @COVER-RESET
`endif
  wire c_eq = both && a_in && b_in && eqpin;
  always @(*) cover (c_eq && a_kind == 3'd3);                                   // @COVER-ORIGIN-R
  always @(*) cover (c_eq && a_kind == 3'd1 && a_pin[14:11] < 4'd13 && prem);  // @COVER-SHORT
  always @(*) cover (c_eq && a_kind == 3'd2 && prem);                          // @COVER-LONG
  always @(*) cover (c_eq && a_kind == 3'd1 && a_pin[14:11] == 4'd13 && prem); // @COVER-PAIR13
  always @(*) cover (both && a_in && b_in && !eqpin);                          // @COVER-DIFF
  always @(*) cover (c_eq && a_kind == 3'd4);                                  // @COVER-ARM
  always @(*) cover (c_eq && prem && ((a_vp ^ b_vp) & {rbe2_p, 5'd0}) != 13'd0 && a_mp == b_mp); // @COVER-MASKED
`endif
`endif
// ---- Round 4 strengthening lemmas (W7-F4, role 壬; ROUND4.md item 2; EFFORT.txt F4 and its round-4 addendum).
// Appended after every property and cover line (no line above moved; the T1_LEMMAS slot above stays empty). Define
// T1_LEMMAS (with T1_SKIP_SAME_TAPE: the T1-M jobs). Each lemma is an assertion with its own tag @T1-L-*, per copy,
// proven in the same SBY job as T1-M; never an assume, never under a property's or an audit's tag. Why (induction trace
// of t1m_cti, run w7f4-r4cti, raw/r4cti.txt): the induction step starts from states the product never reaches: a
// closing sequence in progress (close_left 7) while STATE = 0, so closing words (MISR halves such as 0xE4xx) are read
// as an ARM origin of both copies and restart the premise; arm_cnt = 6. Spec lines: the closing sequence follows the
// end of the tape (STATE 2/3; tape:906-920); OVF only with STATE 2/3 (tape §8.1, §8.4); the FF queue holds 12 words
// (tape:1084-1088); the BOOT window counter runs 1..5 (tape:752-760); M of c is the recorder's previous M at c+1
// (rec_prev_m, the delta of tape:569-598).
`ifdef T1_LEMMAS
  wire [2:0]  a_lcl;   // @BIND a.u_recorder$rec_close_left
  wire [2:0]  a_larm;  // @BIND a.u_recorder$rec_arm_cnt
  wire        a_lovf;  // @BIND a.u_recorder$rec_ovf_q
  wire [12:0] a_lpm;   // @BIND a.u_recorder$rec_prev_m
  wire [2:0]  b_lcl;   // @BIND b.u_recorder$rec_close_left
  wire [2:0]  b_larm;  // @BIND b.u_recorder$rec_arm_cnt
  wire        b_lovf;  // @BIND b.u_recorder$rec_ovf_q
  wire [12:0] b_lpm;   // @BIND b.u_recorder$rec_prev_m
  reg         a_lrs_p = 1'b0, b_lrs_p = 1'b0;
  always @(posedge clk) begin
    a_lrs_p <= a_rs; b_lrs_p <= b_rs;
  end
`ifdef FORMAL
  always @(*) if (a_rs) assert (a_q <= 4'd12 && (a_lcl == 3'd0 || a_st[1]) && (!a_lovf || a_st[1]) && a_larm <= 3'd5);  // @T1-L-A
  always @(*) if (b_rs) assert (b_q <= 4'd12 && (b_lcl == 3'd0 || b_st[1]) && (!b_lovf || b_st[1]) && b_larm <= 3'd5);  // @T1-L-B
  always @(*) if (a_rs && a_lrs_p) assert (a_lpm == a_mp);                                      // @T1-L-PMA
  always @(*) if (b_rs && b_lrs_p) assert (b_lpm == b_mp);                                      // @T1-L-PMB
`endif
`endif
endmodule

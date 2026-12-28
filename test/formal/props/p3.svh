// P3 binding (W7-F2, role 壬). Statement: test/formal/props/p3.md (committed first, 448c8fb4). Included into the
// generated flat module protoemu_chip (test/formal/README.md S2). Bound names and their spec meaning:
//   ui_in[4:0], uio_in, uio_out, uio_oe, uo_out[6:0]   chip ports; input index i of isa §9.4: 0-4 = ui_in[0..4], 5-12 =
//                                        uio_in[0..7]
//   chip_sync2 (13 b)                    V, the second synchronizer stage (isa §3.10; hw/README.md 16.2.3)
//   \u_boundary$chip_vis (13 b)          VIS (isa:2165)
//   \u_boundary$core<n>_vis (4 b)        the input value vpin (n, v) reads, bit v (hw/README.md 16.2.3: vis[4n+v])
//   \u_boundary$core<n>_cfg_0x11 (16 b)  VPIN_IN of core n: INSEL_v in [4v+3:4v] (isa §2.15 0x11)
//   \u_boundary$core<n>_cfg_0x12 (4 b)   VPIN_OD of core n
//   \u_boundary$core<n>_out, _oe (4 b)   vpin output latches
//   \u_boundary$core<n>_mode             MODE[n], 1 = SHADOW
//   \u_boundary$chip_osel_uo_<k> (5 b), \u_boundary$chip_osel_uio_<j> (4 b)   SEL_UO[k], SEL_UIO[j] (isa §2.15.4)
//   \u_boundary$chip_listen_en_cpl       LISTEN_EN stored complemented: LISTEN_EN = NOT chip_listen_en_cpl
//   \u_boundary$chip_latch_kind (2 b)    ATTN = kind != 0 (isa §8.9.2)
//   \u_boundary$chip_tp0, _tp1           TRIG_OUT = TP0 OR TP1 (isa §8.9.7)
//   \u_boundary$chip_scrub_active        the scrub: an OP in it has no effect (isa:2304)
//   \u_host_if$hif_*                     the OP bus of isa A.8 (formula of hw/README.md 23.4, as p6.svh)
//   \u_reset_sync$rs_sync                rst_sync_n
// Tags: @P3-A, @P3-B, @P3-COUT (select update), @P3-PADF (pads = isa §9.6 of the current registers), @P3-CIN (INSEL
// update), @P3-VIS (vpin reads VIS[INSEL]), @P3-CODES (selects hold defined codes; RESET setup); @ASSUME-PADMODEL
// (left out with P3_NO_PADMODEL, the assume-necessity audit), @ASSUME-RESET; covers @COVER-<N>.

// history: rs_sync of c-1, c-2; pads of c-1, c-2
reg        p3_pv1 = 1'b0, p3_pv2 = 1'b0;
reg        p3_rs1, p3_rs2;
reg [12:0] p3_pad1, p3_pad2;
wire [12:0] p3_pad = {uio_in, ui_in[4:0]};
always @(posedge clk) begin
  p3_pv1 <= 1'b1; p3_pv2 <= p3_pv1;
  p3_rs1 <= \u_reset_sync$rs_sync ; p3_rs2 <= p3_rs1;
  p3_pad1 <= p3_pad; p3_pad2 <= p3_pad1;
end
wire p3_k2 = p3_pv2 && p3_rs2 && p3_rs1 && \u_reset_sync$rs_sync ;   // c >= R+2: rst_sync_n high in c-2, c-1, c

// the pad equations of isa §9.6 on the registers of cycle c
wire [11:0] p3_out = {\u_boundary$core2_out , \u_boundary$core1_out , \u_boundary$core0_out };
wire [11:0] p3_oe  = {\u_boundary$core2_oe , \u_boundary$core1_oe , \u_boundary$core0_oe };
wire [11:0] p3_od  = {\u_boundary$core2_cfg_0x12 , \u_boundary$core1_cfg_0x12 , \u_boundary$core0_cfg_0x12 };
wire [2:0]  p3_shd = {\u_boundary$core2_mode , \u_boundary$core1_mode , \u_boundary$core0_mode };
wire        p3_listen = !\u_boundary$chip_listen_en_cpl && chip_sync2[4];
wire        p3_attn = \u_boundary$chip_latch_kind != 2'b00;
wire        p3_trig = \u_boundary$chip_tp0 || \u_boundary$chip_tp1 ;
wire [11:0] p3_eoe = p3_oe & ~(p3_od & p3_out);
wire [11:0] p3_gate = ~{{4{p3_shd[2]}}, {4{p3_shd[1]}}, {4{p3_shd[0]}}} & {12{!p3_listen}};
wire [31:0] p3_seluio = {\u_boundary$chip_osel_uio_7 , \u_boundary$chip_osel_uio_6 , \u_boundary$chip_osel_uio_5 ,
                         \u_boundary$chip_osel_uio_4 , \u_boundary$chip_osel_uio_3 , \u_boundary$chip_osel_uio_2 ,
                         \u_boundary$chip_osel_uio_1 , \u_boundary$chip_osel_uio_0 };
wire [34:0] p3_seluo = {\u_boundary$chip_osel_uo_6 , \u_boundary$chip_osel_uo_5 , \u_boundary$chip_osel_uo_4 ,
                        \u_boundary$chip_osel_uo_3 , \u_boundary$chip_osel_uo_2 , \u_boundary$chip_osel_uo_1 ,
                        \u_boundary$chip_osel_uo_0 };
function [1:0] p3_uio_f(input [3:0] s, input [11:0] eoe, input [11:0] gate, input [11:0] out, input [11:0] od,
                        input listen, input attn, input trig);   // {oe, out}
  begin
    if (s >= 4'd1 && s <= 4'd12) p3_uio_f = {eoe[s - 4'd1] & gate[s - 4'd1], out[s - 4'd1] & ~od[s - 4'd1]};
    else if (s == 4'd13) p3_uio_f = {~listen, attn};
    else if (s == 4'd14) p3_uio_f = {~listen, trig};
    else p3_uio_f = 2'b00;
  end
endfunction
function p3_uo_f(input [4:0] s, input [11:0] oe, input [11:0] gate, input [11:0] out, input [11:0] od,
                 input attn, input trig);
  begin
    if (s >= 5'd1 && s <= 5'd12) p3_uo_f = out[s - 5'd1] & oe[s - 5'd1] & gate[s - 5'd1] & ~od[s - 5'd1];
    else if (s == 5'd13) p3_uo_f = attn;
    else if (s == 5'd14) p3_uo_f = trig;
    else p3_uo_f = 1'b0;
  end
endfunction

// the OP bus and accepted chip-unit / VPIN_IN writes (isa A.8; §9.10 rejections; isa:2304 scrub)
wire        p3_opv = \u_host_if$hif_pop_now | \u_host_if$hif_op_valid ;
wire [2:0]  p3_opt = {\u_host_if$hif_pop_now | \u_host_if$hif_op_type [2], \u_host_if$hif_op_type [1:0]};
wire [9:0]  p3_opa = {(\u_host_if$hif_pop_now ? \u_host_if$hif_pop_core : 2'b00) | \u_host_if$hif_op_addr [9:8],
                      \u_host_if$hif_op_addr [7:0]};
wire [15:0] p3_opd = \u_host_if$hif_pop_now ? 16'h0000 : \u_host_if$hif_op_data ;
wire        p3_wcfg = p3_opv && p3_opt == 3'd1 && !\u_boundary$chip_scrub_active ;
function p3_uo_rej(input [4:0] f, input [11:0] od);
  p3_uo_rej = f >= 5'd20 || (f >= 5'd1 && f <= 5'd12 && od[f - 5'd1]);
endfunction
wire p3_rej_uoab = p3_uo_rej(p3_opd[4:0], p3_od) || p3_uo_rej(p3_opd[9:5], p3_od) || p3_uo_rej(p3_opd[14:10], p3_od);
wire p3_rej_uoc  = p3_uo_rej(p3_opd[4:0], p3_od);
wire p3_rej_uio  = p3_opd[3:0] == 4'd15 || p3_opd[7:4] == 4'd15 || p3_opd[11:8] == 4'd15 || p3_opd[15:12] == 4'd15;
wire p3_rej_in   = p3_opd[3:0] >= 4'd13 || p3_opd[7:4] >= 4'd13 || p3_opd[11:8] >= 4'd13 || p3_opd[15:12] >= 4'd13;
wire [4:0] p3_acc_chip = {p3_wcfg && p3_opa == 10'h304 && !p3_rej_uio, p3_wcfg && p3_opa == 10'h303 && !p3_rej_uio,
                          p3_wcfg && p3_opa == 10'h302 && !p3_rej_uoc, p3_wcfg && p3_opa == 10'h301 && !p3_rej_uoab,
                          p3_wcfg && p3_opa == 10'h300 && !p3_rej_uoab};
wire [2:0] p3_acc_in = {p3_wcfg && p3_opa == 10'h211 && !p3_rej_in, p3_wcfg && p3_opa == 10'h111 && !p3_rej_in,
                        p3_wcfg && p3_opa == 10'h011 && !p3_rej_in};
// the expected select / INSEL registers of c+1, kept for one cycle
wire [34:0] p3_seluo_n = {p3_acc_chip[2] ? p3_opd[4:0] : p3_seluo[34:30],
                          p3_acc_chip[1] ? p3_opd[14:0] : p3_seluo[29:15],
                          p3_acc_chip[0] ? p3_opd[14:0] : p3_seluo[14:0]};
wire [31:0] p3_seluio_n = {p3_acc_chip[4] ? p3_opd : p3_seluio[31:16], p3_acc_chip[3] ? p3_opd : p3_seluio[15:0]};
wire [47:0] p3_insel = {\u_boundary$core2_cfg_0x11 , \u_boundary$core1_cfg_0x11 , \u_boundary$core0_cfg_0x11 };
wire [47:0] p3_insel_n = {p3_acc_in[2] ? p3_opd : p3_insel[47:32], p3_acc_in[1] ? p3_opd : p3_insel[31:16],
                          p3_acc_in[0] ? p3_opd : p3_insel[15:0]};
reg [34:0] p3_seluo_q; reg [31:0] p3_seluio_q; reg [47:0] p3_insel_q;
always @(posedge clk) begin p3_seluo_q <= p3_seluo_n; p3_seluio_q <= p3_seluio_n; p3_insel_q <= p3_insel_n; end
wire p3_k1 = p3_pv1 && p3_rs1 && \u_reset_sync$rs_sync ;   // OP in h = c-1, no reset in h, h+1

`ifdef FORMAL
// P3_B_ONLY: (B) alone, for its audit (run w7f2-b3: every clause together reached TIMEOUT from FREE).
// P3_SKIP_<clause> (W7-F2 round 3, ROUND3.md item 3; switches only, no clause changed): leave one clause group out of a
// job, so that the RESET-drop audit runs each P3 clause group alone from FREE (A, B, COUT, CIN, PADF_UIO, PADF_UO, VIS).
`ifndef P3_B_ONLY
`ifndef P3_SKIP_A
always @(*) if (p3_k2) assert (chip_sync2 == p3_pad2);  // @P3-A
`endif
`endif
`ifndef P3_SKIP_B
always @(*) if (p3_k2) assert (\u_boundary$chip_vis == p3_pad2);  // @P3-B
`endif
`ifndef P3_NO_PADMODEL
genvar p3_u;
generate for (p3_u = 0; p3_u < 8; p3_u = p3_u + 1) begin : p3_pm_g
  always @(*) if (uio_oe[p3_u]) assume (uio_in[p3_u] == uio_out[p3_u]);  // @ASSUME-PADMODEL
end endgenerate
`endif
`ifndef P3_B_ONLY
`ifndef P3_SKIP_COUT
always @(*) if (p3_k1) assert (p3_seluo == p3_seluo_q && p3_seluio == p3_seluio_q);  // @P3-COUT
`endif
`ifndef P3_SKIP_CIN
always @(*) if (p3_k1) assert (p3_insel == p3_insel_q);  // @P3-CIN
`endif
genvar p3_j;
`ifndef P3_SKIP_PADF_UIO
generate for (p3_j = 0; p3_j < 8; p3_j = p3_j + 1) begin : p3_uio_g
  wire [3:0] s = p3_seluio[4 * p3_j +: 4];
  wire [1:0] f = p3_uio_f(s, p3_eoe, p3_gate, p3_out, p3_od, p3_listen, p3_attn, p3_trig);
  always @(*) if (s != 4'd15) assert (uio_oe[p3_j] == f[1] && uio_out[p3_j] == f[0]);  // @P3-PADF
end endgenerate
`endif
`ifndef P3_SKIP_PADF_UO
generate for (p3_j = 0; p3_j < 7; p3_j = p3_j + 1) begin : p3_uo_g
  wire [4:0] s = p3_seluo[5 * p3_j +: 5];
  always @(*) if (s <= 5'd14) assert (uo_out[p3_j] == p3_uo_f(s, p3_oe, p3_gate, p3_out, p3_od, p3_attn, p3_trig));  // @P3-PADF
end endgenerate
`endif
`ifndef P3_SKIP_VIS
generate for (p3_j = 0; p3_j < 12; p3_j = p3_j + 1) begin : p3_vis_g
  wire [3:0] s = p3_insel[4 * p3_j +: 4];
  wire [11:0] v = {\u_boundary$core2_vis , \u_boundary$core1_vis , \u_boundary$core0_vis };
  always @(*) if (s <= 4'd12) assert (v[p3_j] == \u_boundary$chip_vis [s]);  // @P3-VIS
end endgenerate
`endif
`endif
`ifdef INIT_RESET
reg p3_insel_bad; integer p3_i;
always @(*) begin p3_insel_bad = 1'b0; for (p3_i = 0; p3_i < 12; p3_i = p3_i + 1) p3_insel_bad = p3_insel_bad | (p3_insel[4 * p3_i +: 4] >= 4'd13); end
wire p3_codes_ok = !(p3_seluio[3:0] == 4'd15 || p3_seluio[7:4] == 4'd15 || p3_seluio[11:8] == 4'd15 ||
                     p3_seluio[15:12] == 4'd15 || p3_seluio[19:16] == 4'd15 || p3_seluio[23:20] == 4'd15 ||
                     p3_seluio[27:24] == 4'd15 || p3_seluio[31:28] == 4'd15) && !p3_insel_bad &&
                   p3_seluo[4:0] < 5'd20 && p3_seluo[9:5] < 5'd20 && p3_seluo[14:10] < 5'd20 && p3_seluo[19:15] < 5'd20 &&
                   p3_seluo[24:20] < 5'd20 && p3_seluo[29:25] < 5'd20 && p3_seluo[34:30] < 5'd20;
always @(*) assert (p3_codes_ok);  // @P3-CODES
// P3_NO_RESET_ASSUME: the RESET-drop audit (W定5 (d); W7-F2 round 2, ROUND2.md item 5): the RESET setup (every
// INIT_RESET line, @P3-CODES included) with this assume left out, i.e. an arbitrary start state
`ifndef P3_NO_RESET_ASSUME
always @(*) if ($initstate) assume (!rst_n);  // @ASSUME-RESET
`endif
`endif

`ifdef COVER_JOB
`ifdef INIT_RESET
always @(*) cover (!$initstate && \u_reset_sync$rs_sync );  // @COVER-RESET
`endif
`ifndef P3_NO_PADMODEL
always @(*) cover (|uio_oe);  // @COVER-PADMODEL
`endif
`ifdef INIT_POSTLOAD_RUN
// after-load start POSTLOAD_RUN (jobs.py SCRIPT_P6, start after core0's START; W7-F2 round 2, ROUND2.md item 5): reset
// released, scrub done, uio[0] selects vpin (0,0); from here core0's program drives uio[0], so @COVER-PADMODEL (the
// antecedent of @ASSUME-PADMODEL) is reached with the assume in force. From RESET it is not reached within depth 4:
// P7 (proven) keeps uio_oe = 0 from R for the scrub, and a pad can be driven only after an accepted OP (a select or a
// START), the first of which needs a host frame after R+256 (p3.md, W7-F2 STATUS round 2)
always @(*) cover ($initstate && \u_reset_sync$rs_sync && !\u_boundary$chip_scrub_active && \u_boundary$chip_osel_uio_0 == 4'd1);  // @COVER-POSTLOAD_RUN
`endif
`ifdef INIT_FREE
// FREE setup only (the every-state check)
reg [4:0] p3_acc_chip_q = 5'd0; reg [2:0] p3_acc_in_q = 3'd0;
always @(posedge clk) begin p3_acc_chip_q <= p3_acc_chip; p3_acc_in_q <= p3_acc_in; end
always @(*) cover (p3_k1 && |p3_acc_chip_q && p3_seluo_q != {35{1'b0}});  // @COVER-P3_SELWRITE
always @(*) cover (p3_k1 && |p3_acc_in_q && p3_insel != 48'd0);           // @COVER-P3_INSELWRITE
always @(*) cover (p3_k2 && |(uio_oe & uio_out));                          // @COVER-P3_DRIVEN
`endif
`endif
`endif

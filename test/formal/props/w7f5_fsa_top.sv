// F-SELF-a binding (W7-F5, role 壬; statement props/fself_a.md, committed before this file; README section 15).
// Top of the two-copy view V-FSA (test/formal/f5_run.py build_fsa_view): the copies d (DRIVE) and s (SHADOW) of the
// product chip view, each under its scripted host up to the named after-load start (the job's init, a two-copy start
// of jobs.SNAPSHOTS: same frames and timing, S's MODE frame selects SHADOW), wired as isa §8.15.2 (isa:8099-8109) and
// as run_formal.py's generated ftop2, except the uio inputs: both copies receive the same pins; in every cycle both
// copies' uio inputs are D's pad levels (D's output where D drives the pad, push-pull or open-drain pulling low; the
// free input where D does not drive it, 0 while the scripted host runs); S's pad outputs are left unconnected.
// START_N (chparam, the start cycle of the scripted load): `post` = the cycle is at or after the start, i.e. in the
// formal run (the simulation that writes the start runs the cycles before). Every assume and assert holds only there.
// The conclusion (EQ), (VIS), (FW) is fsa_eq (props/w7f5_fsa_eq.sv, generated from the product chip and checked by the
// runner); this file holds the preconditions as named assumes over D's registers, the F5-A1 exemption mask and covers.
// Names "d_<x>" are D's u_boundary$<x> (bound by a BIND tag "d.<name>", connected after flatten; names and widths checked against the
// chip by the runner).
`default_nettype none
module fsa_top #(parameter [15:0] START_N = 16'd0) (input wire clk, input wire rst_n_f, input wire [7:0] ui_in_f,
                                                     input wire [7:0] uio_in_f);
  wire on_d, on_s, rd, rs;
  wire [7:0] dui, duio, sui, suio;
  wire [7:0] d_uo, d_uio_out, d_uio_oe, s_uo, s_uio_out, s_uio_oe;
  fdrv_d drv_d (.clk(clk), .on(on_d), .rst_n(rd), .ui_in(dui), .uio_in(duio));
  fdrv_s drv_s (.clk(clk), .on(on_s), .rst_n(rs), .ui_in(sui), .uio_in(suio));
  // the free uio input: the scripted host's (0, no device on uio) while it runs, then free; the pad level is D's output
  // where D drives the pad, in every cycle (ftop2 gave the host's 0 to both copies in the host window, so S did not
  // see D's pad there: run w7f5-d3, @FSA-VIS at step 12, D drove uio[0] from step 4 with the host still on)
  wire [7:0] free_uio = on_d ? duio : uio_in_f;
  wire [7:0] level = (d_uio_oe & d_uio_out) | (~d_uio_oe & free_uio);
  protoemu_chip d (.clk(clk), .rst_n(on_d ? rd : rst_n_f), .ui_in(on_d ? dui : ui_in_f), .uio_in(level),
                   .uo_out(d_uo), .uio_out(d_uio_out), .uio_oe(d_uio_oe));
  protoemu_chip s (.clk(clk), .rst_n(on_s ? rs : rst_n_f), .ui_in(on_s ? sui : ui_in_f), .uio_in(level),
                   .uo_out(s_uo), .uio_out(s_uio_out), .uio_oe(s_uio_oe));

  reg [15:0] tt = 16'd0;
  always @(posedge clk) if (tt != 16'hFFFF) tt <= tt + 16'd1;
  wire post = (tt >= START_N);

  // ---- D's registers the preconditions read ----
  wire [3:0] d_out;    // @BIND d.u_boundary$core0_out
  wire [3:0] d_oe;     // @BIND d.u_boundary$core0_oe
  wire [3:0] d_od;     // @BIND d.u_boundary$core0_cfg_0x12
  wire [4:0] d_sha;    // @BIND d.u_boundary$core0_cfg_0x18
  wire [15:0] d_el;    // @BIND d.u_boundary$core0_cfg_0x19
  wire [15:0] d_insel; // @BIND d.u_boundary$core0_cfg_0x11
  wire d_listen;       // @BIND d.u_boundary$chip_listen
  wire d_listen_en;    // @BIND d.u_boundary$chip_listen_en_cpl
  wire d_ran;          // @BIND d.u_boundary$core0_ran
  wire [1:0] d_run;    // @BIND d.u_boundary$core0_run
  wire d_p0wen;        // @BIND d.u_boundary$prog0_wen
  wire [15:0] d_p0din; // @BIND d.u_boundary$prog0_din
  wire [3:0] d_ou0;    // @BIND d.u_boundary$chip_osel_uio_0
  wire [3:0] d_ou1;    // @BIND d.u_boundary$chip_osel_uio_1
  wire [3:0] d_ou2;    // @BIND d.u_boundary$chip_osel_uio_2
  wire [3:0] d_ou3;    // @BIND d.u_boundary$chip_osel_uio_3
  wire [3:0] d_ou4;    // @BIND d.u_boundary$chip_osel_uio_4
  wire [3:0] d_ou5;    // @BIND d.u_boundary$chip_osel_uio_5
  wire [3:0] d_ou6;    // @BIND d.u_boundary$chip_osel_uio_6
  wire [3:0] d_ou7;    // @BIND d.u_boundary$chip_osel_uio_7
  wire [4:0] d_oo0;    // @BIND d.u_boundary$chip_osel_uo_0
  wire [4:0] d_oo1;    // @BIND d.u_boundary$chip_osel_uo_1
  wire [4:0] d_oo2;    // @BIND d.u_boundary$chip_osel_uo_2
  wire [4:0] d_oo3;    // @BIND d.u_boundary$chip_osel_uo_3
  wire [4:0] d_oo4;    // @BIND d.u_boundary$chip_osel_uo_4
  wire [4:0] d_oo5;    // @BIND d.u_boundary$chip_osel_uo_5
  wire [4:0] d_oo6;    // @BIND d.u_boundary$chip_osel_uo_6
  wire [31:0] ou = {d_ou7, d_ou6, d_ou5, d_ou4, d_ou3, d_ou2, d_ou1, d_ou0};
  wire [34:0] oo = {d_oo6, d_oo5, d_oo4, d_oo3, d_oo2, d_oo1, d_oo0};
  wire running = (d_run == 2'd1) || (d_run == 2'd2);  // FETCH or RUN (A.9 CORE_STAT; hw/rtl/core.ml run states)
  wire [3:0] chk = d_sha[3:0];
  wire [7:0] E = d_el[7:0];
  wire [7:0] L = d_el[15:8];

  // ---- F5-A1: uio[j] driven by core0 in D, in this cycle or one of the two before (OSEL code 1-4 = vpin (0,v)) ----
  reg [31:0] ou_q1 = 32'd0, ou_q2 = 32'd0;
  always @(posedge clk) begin ou_q1 <= ou; ou_q2 <= ou_q1; end
  function automatic c0(input [3:0] code); c0 = (code >= 4'd1) && (code <= 4'd4); endfunction
  wire [7:0] ex;
  genvar gj;
  generate for (gj = 0; gj < 8; gj = gj + 1) begin : g_ex
    assign ex[gj] = c0(ou[4*gj +: 4]) | c0(ou_q1[4*gj +: 4]) | c0(ou_q2[4*gj +: 4]);
  end endgenerate
  fsa_eq eq (.post(post), .ex(ex));

  // ---- (P-R1) model events of D on core0's CHECK pins (isa §8.4.1-§8.4.2): MD from the latches and VPIN_OD as held
  // in t; the event of cycle t is MD(t+1) != MD(t) with VPIN_OD as held in t, seen here in cycle t+1 ----
  reg [3:0] out_q = 4'd0, oe_q = 4'd0, od_q = 4'd0, chk_q = 4'd0;
  reg [7:0] E_q = 8'd0, L_q = 8'd0;
  reg run_q = 1'b0;
  reg [39:0] gaps = {4{10'h3FF}};  // pin v: gaps[10v +: 10], cycles from the last event's t (saturating; initial: none)
  wire [3:0] ev;
  generate for (gj = 0; gj < 4; gj = gj + 1) begin : g_ev
    assign ev[gj] = ((od_q[gj] ? (oe_q[gj] & ~out_q[gj]) : oe_q[gj]) != (od_q[gj] ? (d_oe[gj] & ~d_out[gj]) : d_oe[gj]))
                    || (!od_q[gj] && oe_q[gj] && d_oe[gj] && out_q[gj] != d_out[gj]);
  end endgenerate
  integer gi;
  always @(posedge clk) begin
    out_q <= d_out; oe_q <= d_oe; od_q <= d_od; chk_q <= chk; E_q <= E; L_q <= L; run_q <= running;
    for (gi = 0; gi < 4; gi = gi + 1)
      gaps[10*gi +: 10] <= ev[gi] ? 10'd1 : (gaps[10*gi +: 10] == 10'h3FF ? 10'h3FF : gaps[10*gi +: 10] + 10'd1);
  end
  wire [9:0] min_gap = {2'b00, E_q} + {2'b00, L_q} + 10'd3;
  // ev seen in cycle c is the event of t = c-1 (latches of c-1 vs c, VPIN_OD as held in c-1); gaps counts from 1 in
  // the cycle after a detection, so at the next detection gaps = t' - t, the distance of the two reference cycles
  wire [9:0] gap0 = gaps[9:0];

  // ---- (P-OBS) frozen configuration while core0 runs: previous values ----
  reg [31:0] ou_p = 32'd0;
  reg [34:0] oo_p = 35'd0;
  reg [15:0] insel_p = 16'd0, el_p = 16'd0;
  reg [4:0] sha_p = 5'd0;
  reg [3:0] od_p = 4'd0;
  reg len_p = 1'b0;
  always @(posedge clk) begin
    ou_p <= ou; oo_p <= oo; insel_p <= d_insel; el_p <= d_el; sha_p <= d_sha; od_p <= d_od; len_p <= d_listen_en;
  end
  wire [3:0] hit_v;
  genvar gv, gu;
  generate for (gv = 0; gv < 4; gv = gv + 1) begin : g_path
    wire [7:0] hit_u;
    for (gu = 0; gu < 8; gu = gu + 1) begin : g_u
      assign hit_u[gu] = (d_insel[4*gv +: 4] == 4'd5 + gu) && (ou[4*gu +: 4] == 4'd1 + gv);
    end
    assign hit_v[gv] = !chk[gv] || (|hit_u);
  end endgenerate
  wire path_ok = &hit_v;

  // each assume can be dropped alone for the necessity audit (define FSA_DROP_<name>)
`ifndef FSA_DROP_P_LEARN
  always @(*) if (post) assume (!d_sha[4]);  // @ASSUME-P_LEARN (LEARN = SHADOW_A[4] = 0)
`endif
`ifndef FSA_DROP_P_INIT
  always @(*) if (post) assume (!(d_p0wen && d_p0din[15:4] == 12'hD30));  // @ASSUME-P_INIT (no INIT word written; the start's program has none)
`endif
`ifndef FSA_DROP_P_RUN
  always @(*) if (post) assume (!d_ran || running);  // @ASSUME-P_RUN (S42)
`endif
`ifndef FSA_DROP_P_OBS_PATH
  always @(*) if (post) assume (path_ok);  // @ASSUME-P_OBS_PATH (S18, R0: INSEL[v] on the uio pad whose OSEL is vpin (0,v))
`endif
`ifndef FSA_DROP_P_OBS_LISTEN
  always @(*) if (post) assume (!d_listen);  // @ASSUME-P_OBS_LISTEN (LISTEN not active)
`endif
  wire frozen = ou == ou_p && oo == oo_p && d_insel == insel_p && d_od == od_p && d_listen_en == len_p && d_sha == sha_p
                && d_el == el_p;
`ifndef FSA_DROP_P_OBS_FROZEN
  always @(*) if (post && run_q) assume (frozen);  // @ASSUME-P_OBS_FROZEN (no such OP write while core0 runs)
`endif
`ifndef FSA_DROP_P_R1
  generate for (gj = 0; gj < 4; gj = gj + 1) begin : g_r1
    always @(*) if (post && chk_q[gj] && ev[gj] && gaps[10*gj +: 10] != 10'h3FF) assume (gaps[10*gj +: 10] >= min_gap);  // @ASSUME-P_R1 (R1: E + L + 3)
  end endgenerate
`endif

`ifdef FSA_LEMMAS
  // ---- strengthening lemmas, lemma set A1 of EFFORT.txt (asserted, never assumed): the exempt state of S and the
  // pad -> VIS path, so that the equality of the copies can be inductive (k-induction E1). Pad uio[j] = bit 5+j of the
  // synchroniser {uio_in, ui_in[4:0]} (hw/rtl/chip.ml); readback bit j = uio[j] (hw/rtl/crossbar.ml).
  wire d_mode;          // @BIND d.u_boundary$core0_mode
  wire s_mode;          // @BIND s.u_boundary$core0_mode
  wire [2:0] d_k0;      // @BIND d.u_boundary$core0_shd_0_k
  wire [2:0] d_k1;      // @BIND d.u_boundary$core0_shd_1_k
  wire [2:0] d_k2;      // @BIND d.u_boundary$core0_shd_2_k
  wire [2:0] d_k3;      // @BIND d.u_boundary$core0_shd_3_k
  wire [2:0] s_k0l;     // @BIND s.u_boundary$core0_shd_0_k
  wire [2:0] s_k1;      // @BIND s.u_boundary$core0_shd_1_k
  wire [2:0] s_k2;      // @BIND s.u_boundary$core0_shd_2_k
  wire [2:0] s_k3;      // @BIND s.u_boundary$core0_shd_3_k
  wire s_y0;            // @BIND s.u_boundary$core0_shd_0_y
  wire [8:0] s_a0;      // @BIND s.u_boundary$core0_shd_0_a
  wire [7:0] d_rbv1;    // @BIND d.u_boundary$chip_rbv1
  wire [7:0] d_rbv2;    // @BIND d.u_boundary$chip_rbv2
  wire [7:0] d_rbe1;    // @BIND d.u_boundary$chip_rbe1
  wire [7:0] d_rbe2;    // @BIND d.u_boundary$chip_rbe2
  wire [7:0] s_rbv1;    // @BIND s.u_boundary$chip_rbv1
  wire [7:0] s_rbv2;    // @BIND s.u_boundary$chip_rbv2
  wire [7:0] s_rbe1;    // @BIND s.u_boundary$chip_rbe1
  wire [7:0] s_rbe2;    // @BIND s.u_boundary$chip_rbe2
  wire [12:0] d_sync1;  // @BIND d.chip_sync1
  wire [12:0] d_sync2;  // @BIND d.chip_sync2
  wire [12:0] d_vprev;  // @BIND d.u_boundary$chip_vis_prev
  wire [7:0] c0_q1, c0_q2;
  generate for (gj = 0; gj < 8; gj = gj + 1) begin : g_c0q
    assign c0_q1[gj] = c0(ou_q1[4*gj +: 4]);
    assign c0_q2[gj] = c0(ou_q2[4*gj +: 4]);
  end endgenerate
  always @(*) if (post) assert (!d_mode && s_mode);  // @FSA-L-MODE
  always @(*) if (post) assert (d_k0 == 3'd0 && d_k1 == 3'd0 && d_k2 == 3'd0 && d_k3 == 3'd0);  // @FSA-L-DK (D's unit idle in DRIVE)
  always @(*) if (post) assert (s_k1 == 3'd0 && s_k2 == 3'd0 && s_k3 == 3'd0);  // @FSA-L-SK (S's unchecked pins)
  always @(*) if (post) assert (((d_rbe1 & ~(d_sync1[12:5] ^ d_rbv1)) == d_rbe1) && ((d_rbe2 & ~(d_sync2[12:5] ^ d_rbv2)) == d_rbe2));  // @FSA-L-PADPATH (a pad D drives reaches V as its own output)
  always @(*) if (post) assert (s_rbv1 == d_rbv1 && s_rbv2 == d_rbv2);  // @FSA-L-RBV (pad values are not gated by MODE)
  always @(*) if (post) assert (s_rbe1 == (d_rbe1 & ~c0_q1) && s_rbe2 == (d_rbe2 & ~c0_q2));  // @FSA-L-RBE (S gates core0's pads)
  // S's pin 0 (the CHECK pin) against D's latch of vpin (0,0), the synchroniser bit 5 (uio[0]) and VIS_PREV
  wire y_now = d_out[0];
  always @(*) if (post && s_k0l == 3'd2) assert (s_y0 == y_now && d_oe[0] && !d_od[0] && s_a0 >= 9'd1 && s_a0 <= 9'd3
      && d_sync1[5] == (s_a0 >= 9'd2 ? s_y0 : !s_y0) && d_sync2[5] == (s_a0 >= 9'd3 ? s_y0 : !s_y0)
      && d_vprev[5] == !s_y0);  // @FSA-L-EDGE
  always @(*) if (post && s_k0l == 3'd3) assert (s_y0 == y_now && d_oe[0] && !d_od[0] && s_a0 >= 9'd1
      && {1'b0, s_a0} <= {2'b00, L} + 10'd3 && (s_a0 < 9'd2 || d_sync1[5] == s_y0)
      && (s_a0 < 9'd3 || d_sync2[5] == s_y0) && (s_a0 < 9'd4 || d_vprev[5] == s_y0));  // @FSA-L-LEVEL
  always @(*) if (post && s_k0l == 3'd0 && d_oe[0] && !d_od[0] && oe_q[0] && d_ran) assert (d_sync1[5] == y_now
      && d_sync2[5] == y_now && d_vprev[5] == y_now);  // @FSA-L-NONE (a driven pin with nothing pending is settled)
  // START (1) is still S's pin-0 state at the start step and while core0 is in FETCH (runs w7f5-d6 step 0, w7f5-d8:
  // core0_ran rises with FETCH before START becomes LEVEL); it becomes LEVEL at u
  always @(*) if (post) assert (s_k0l == 3'd0 || s_k0l == 3'd1 || s_k0l == 3'd2 || s_k0l == 3'd3);  // @FSA-L-KSET (no REL, LRN, claim)
  // in the step that shows a detection (ev) the prediction it installed has A = 1 and gap0 is still the old count
  // (run w7f5-d9: the SETX LEVEL right after START, gap0 saturated)
  always @(*) if (post && (s_k0l == 3'd2 || s_k0l == 3'd3)) assert (ev[0] ? s_a0 == 9'd1 : gap0 + 10'd1 == {1'b0, s_a0});  // @FSA-L-GAP
`endif

`ifdef COVER_JOB
  wire [2:0] s_k0;  // @BIND s.u_boundary$core0_shd_0_k
  wire [7:0] d_div; // @BIND d.u_boundary$chip_divcnt
  reg [2:0] s_k0_q = 3'd0;
  reg acc_seen = 1'b0;
  always @(posedge clk) begin s_k0_q <= s_k0; if (post && s_k0_q == 3'd2 && s_k0 == 3'd0) acc_seen <= 1'b1; end
  always @(*) cover ($initstate && post);  // @COVER-POSTLOAD_F5
  always @(*) cover ($initstate && post);  // @COVER-POSTLOAD_F5KB
  always @(*) cover ($initstate && post);  // @COVER-POSTLOAD_F5_W1
  always @(*) cover ($initstate && post);  // @COVER-POSTLOAD_F5_A_PATH @COVER-POSTLOAD_F5_A_LISTEN @COVER-POSTLOAD_F5_A_R1 @COVER-POSTLOAD_F5_A_INIT @COVER-POSTLOAD_F5_A_FROZEN
  always @(*) cover (post && d_ran && running && !d_sha[4] && chk[0]);  // @COVER-P_LEARN @COVER-P_INIT @COVER-P_RUN
  always @(*) cover (post && path_ok && !d_listen && chk[0]);  // @COVER-P_OBS_PATH @COVER-P_OBS_LISTEN
  always @(*) cover (post && run_q && running && ou == ou_p);  // @COVER-P_OBS_FROZEN
  always @(*) cover (post && chk_q[0] && ev[0] && gap0 != 10'h3FF && gap0 >= min_gap);  // @COVER-P_R1 (a second model event of CHECK pin 0, spaced as R1 asks)
  always @(*) cover (post && acc_seen && d_div == 8'd0);  // @COVER-FSA_EDGE_ACC (S's pin 0 leaves EDGE to NONE: accepted, no divergence)
`ifdef FSA_COVER_SDRIVE
  always @(*) cover (post && s_uio_oe[0]);  // @COVER-FSA_SDRIVE (S, in SHADOW, drives uio[0]: the dispatch plant is active)
`endif
`endif
endmodule
`default_nettype wire

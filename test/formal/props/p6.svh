// P6 binding (W7-P2 step 3b, role 壬). Statement: test/formal/props/p6.md (committed first, c48f00fb). This file is
// `include`d into the generated flat module protoemu_chip (test/formal/README.md S2), so it reads the generated names
// directly (escaped identifiers). Bound names and their spec meaning:
//   \u_boundary$chip_osel_uio_<j>  (4 b)  SEL_UIO[j], select of uio[j] (isa §9.5, OSEL_UIO_A/B)
//   \u_boundary$chip_osel_uo_<k>   (5 b)  SEL_UO[k], select of uo_out[k] (isa §9.5, OSEL_UO_A/B/C)
//   \u_boundary$core<n>_cfg_0x12   (4 b)  VPIN_OD of core n (per-core configuration 0x12, bits [3:0]; isa §9.7)
//   \u_boundary$core<n>_out, _oe   (4 b)  the vpin output latches out, oe of core n (covers only)
//   \u_boundary$chip_op_rej               OP_REJ (isa §9.10, A.7)
//   \u_boundary$chip_scrub_active, \u_boundary$chip_scrub_addr  the scrub flag and address (hw/README.md 16.9.2); only
//                                         compared with the window counted in p6_scnt (@P6-SCRUB), not used as the window
//   \u_reset_sync$rs_sync                 rst_sync_n: 0 while the chip reset is asserted (hw/README.md 3.1; isa §2.17)
//   \u_host_if$hif_op_valid/_type/_addr/_data, \u_host_if$hif_pop_now, \u_host_if$hif_pop_core
//       the OP bus of isa A.8 is formed from these host_if registers as hw/README.md 23.4 states:
//       valid = pop_now | op_valid; type = {pop_now | op_type[2], op_type[1:0]};
//       addr = {(pop_now ? pop_core : 0) | op_addr[9:8], op_addr[7:0]}; data = op_data
//   uio_out, uio_oe, uo_out, rst_n        the chip ports
// Tags: @P6-C1, @P6-C2A, @P6-C2B, @P6-C2S (OP_REJ from h+1), @P6-I1, @P6-I2 (p6.md), @P6-SCRUB (binding of the scrub window); @ASSUME-<N> /
// @COVER-<N> (README section 3).

wire [11:0] p6_od = {\u_boundary$core2_cfg_0x12 , \u_boundary$core1_cfg_0x12 , \u_boundary$core0_cfg_0x12 };
wire [11:0] p6_vout = {\u_boundary$core2_out , \u_boundary$core1_out , \u_boundary$core0_out };
wire [11:0] p6_voe = {\u_boundary$core2_oe , \u_boundary$core1_oe , \u_boundary$core0_oe };
wire [34:0] p6_seluo = {\u_boundary$chip_osel_uo_6 , \u_boundary$chip_osel_uo_5 , \u_boundary$chip_osel_uo_4 ,
                        \u_boundary$chip_osel_uo_3 , \u_boundary$chip_osel_uo_2 , \u_boundary$chip_osel_uo_1 ,
                        \u_boundary$chip_osel_uo_0 };
wire [31:0] p6_seluio = {\u_boundary$chip_osel_uio_7 , \u_boundary$chip_osel_uio_6 , \u_boundary$chip_osel_uio_5 ,
                         \u_boundary$chip_osel_uio_4 , \u_boundary$chip_osel_uio_3 , \u_boundary$chip_osel_uio_2 ,
                         \u_boundary$chip_osel_uio_1 , \u_boundary$chip_osel_uio_0 };

// odsel(s) of p6.md: s is a vpin code 1..12 whose vpin has OD = 1
function p6_odsel(input [4:0] s, input [11:0] od);
  p6_odsel = (s >= 5'd1) && (s <= 5'd12) && (({20'd0, od} >> (s - 5'd1)) & 32'd1) != 32'd0;  // shift, not od[s-1]: no x for s > 12 (AIG export)
endfunction

// the OP bus (isa A.8) and the write-config OP of p6.md
wire        p6_opv = \u_host_if$hif_pop_now | \u_host_if$hif_op_valid ;
wire [2:0]  p6_opt = {\u_host_if$hif_pop_now | \u_host_if$hif_op_type [2], \u_host_if$hif_op_type [1:0]};
wire [9:0]  p6_opa = {(\u_host_if$hif_pop_now ? \u_host_if$hif_pop_core : 2'b00) | \u_host_if$hif_op_addr [9:8],
                      \u_host_if$hif_op_addr [7:0]};
wire [15:0] p6_opd = \u_host_if$hif_op_data ;
wire        p6_wcfg = p6_opv && p6_opt == 3'd1 && p6_opa[7:6] == 2'b00;
wire [1:0]  p6_u = p6_opa[9:8];
wire [5:0]  p6_a = p6_opa[5:0];
// outside the scrub and not in reset (readings R1, R2 of p6.md). The scrub window is counted here, not read from the
// chip's own flag (P6 review F2): R is the first cycle with rst_sync deasserted (isa §3.13.2), the scrub runs in
// R ... R+SCRUB_CYCLES-1 (isa:2302-2304), SCRUB_CYCLES = 256 (isa D.1 row 1). p6_scnt is 0 in R, a in R+a, and saturates at
// 256 from R+256 on, the first cycle in which an OP is accepted (isa §3.13.2 table).
reg  [8:0]  p6_scnt = 9'd0;
always @(posedge clk) p6_scnt <= !\u_reset_sync$rs_sync ? 9'd0 : (p6_scnt == 9'd256 ? 9'd256 : p6_scnt + 9'd1);
wire        p6_live = \u_reset_sync$rs_sync && p6_scnt == 9'd256;

// C2A antecedent: OSEL_UO_A/B (a = 0x00, 0x01; fields [4:0], [9:5], [14:10]) or OSEL_UO_C (a = 0x02; field [4:0])
// selecting an open-drain vpin (reading R3)
wire p6_rej1 = p6_wcfg && p6_u == 2'd3 &&
               (((p6_a == 6'h00 || p6_a == 6'h01) &&
                 (p6_odsel(p6_opd[4:0], p6_od) || p6_odsel(p6_opd[9:5], p6_od) || p6_odsel(p6_opd[14:10], p6_od))) ||
                (p6_a == 6'h02 && p6_odsel(p6_opd[4:0], p6_od)));
// C2B antecedent: VPIN_OD of core u (a = 0x12) with D[i] = 1 for a vpin some uo_out pin selects (reading R4)
wire [3:0] p6_selmask;
genvar p6_i;
generate for (p6_i = 0; p6_i < 4; p6_i = p6_i + 1) begin : p6_selmask_g
  wire [4:0] code = {3'd0, p6_u} * 5'd4 + 5'd1 + p6_i;
  assign p6_selmask[p6_i] = (p6_seluo[4:0] == code) || (p6_seluo[9:5] == code) || (p6_seluo[14:10] == code) ||
                            (p6_seluo[19:15] == code) || (p6_seluo[24:20] == code) || (p6_seluo[29:25] == code) ||
                            (p6_seluo[34:30] == code);
end endgenerate
wire p6_rej2 = p6_wcfg && p6_u != 2'd3 && p6_a == 6'h12 && |(p6_opd[3:0] & p6_selmask);

// values of cycle h, seen in h+1
reg        p6_pv = 1'b0;
reg        p6_rej1_q, p6_rej2_q, p6_live_q;
reg [34:0] p6_seluo_q;
reg [11:0] p6_od_q;
always @(posedge clk) begin
  p6_pv <= 1'b1;
  p6_rej1_q <= p6_rej1; p6_rej2_q <= p6_rej2; p6_live_q <= p6_live;
  p6_seluo_q <= p6_seluo; p6_od_q <= p6_od;
end
wire p6_h1 = p6_pv && p6_live_q && \u_reset_sync$rs_sync ;   // h was live and no reset in h+1

// "OP_REJ = 1 from cycle h+1" (p6.md, OP_REJ from h+1): p6_trk is 1 in h+1 after a C2A/C2B rejection in h and stays 1
// while no ERR_CLR clears it (write register, type 6, unit 3, index 0, data[0] = 1, effect from the next cycle) and the
// chip reset is not asserted
wire p6_errclr = p6_opv && p6_opt == 3'd6 && p6_opa == 10'h300 && p6_opd[0];
reg  p6_trk_q = 1'b0;
wire p6_trk = \u_reset_sync$rs_sync && ((p6_h1 && (p6_rej1_q || p6_rej2_q)) || p6_trk_q);
always @(posedge clk) p6_trk_q <= p6_trk && !p6_errclr;

`ifdef FORMAL
`ifndef P6_I2_ONLY
always @(*) if (p6_h1 && p6_rej1_q) assert (p6_seluo == p6_seluo_q && p6_od == p6_od_q && \u_boundary$chip_op_rej );  // @P6-C2A
always @(*) if (p6_h1 && p6_rej2_q) assert (p6_seluo == p6_seluo_q && p6_od == p6_od_q && \u_boundary$chip_op_rej );  // @P6-C2B
always @(*) if (p6_trk) assert (\u_boundary$chip_op_rej );  // @P6-C2S

// the chip's scrub flag follows the counted window (isa:2303 BUSY = scrub active in R ... R+SCRUB_CYCLES-1); the scrub
// address register equals the count (isa:2302 'in cycle R+a ... writes ... address a'; register chip_scrub_addr, 9 bits,
// 0 in R, a in R+a, 256 from R+256, hw/README.md 16.9.2): also the strengthening the k-induction needs (P6 review F2)
always @(*) if (\u_reset_sync$rs_sync ) assert (\u_boundary$chip_scrub_active == (p6_scnt < 9'd256) && \u_boundary$chip_scrub_addr == p6_scnt);  // @P6-SCRUB

generate for (p6_i = 0; p6_i < 8; p6_i = p6_i + 1) begin : p6_c1_g
  always @(*) if (p6_odsel({1'b0, p6_seluio[4 * p6_i +: 4]}, p6_od) && uio_oe[p6_i]) assert (!uio_out[p6_i]);  // @P6-C1
end endgenerate
generate for (p6_i = 0; p6_i < 7; p6_i = p6_i + 1) begin : p6_uo_g
  always @(*) assert (!p6_odsel(p6_seluo[5 * p6_i +: 5], p6_od));                                     // @P6-I1
end endgenerate
`endif
// I2 in every state (p6.md; isa:8646-8648, 8659): with P6_I2_ONLY it is the only assertion of the job, which starts from
// an arbitrary state (init FREE), so no other clause is in the hypothesis (P6 review F1)
generate for (p6_i = 0; p6_i < 7; p6_i = p6_i + 1) begin : p6_i2_g
  always @(*) if (p6_odsel(p6_seluo[5 * p6_i +: 5], p6_od)) assert (!uo_out[p6_i]);                  // @P6-I2
end endgenerate
`ifdef P6_I2_ONLY
`ifdef COVER_JOB
wire [6:0] p6_i2_ante;
generate for (p6_i = 0; p6_i < 7; p6_i = p6_i + 1) begin : p6_i2c_g
  assign p6_i2_ante[p6_i] = p6_odsel(p6_seluo[5 * p6_i +: 5], p6_od);
end endgenerate
always @(*) cover (|p6_i2_ante);  // @COVER-I2_ANTE
`endif
`else

`ifdef INIT_RESET
always @(*) if ($initstate) assume (!rst_n);  // @ASSUME-RESET
`endif

`ifdef COVER_JOB
`ifdef INIT_RESET
always @(*) cover (!$initstate && \u_reset_sync$rs_sync );  // @COVER-RESET
`endif
// an after-load start: the script's configuration (test/formal/jobs.py SCRIPT_P6): VPIN_OD of core 0 = 0001 (vpin
// (0,0) open-drain), uio[0] selects code 1 (vpin (0,0)), uo_out[0] selects code 2 (vpin (0,1)), no other select set,
// scrub over, reset released
wire p6_cfg_facts = p6_od == 12'h001 && p6_seluio == 32'h1 && p6_seluo == 35'h2 && p6_live;
wire [7:0] p6_drv, p6_rel;  // per uio pad: open-drain select and pulled low / released (latches oe = out = 1)
generate for (p6_i = 0; p6_i < 8; p6_i = p6_i + 1) begin : p6_cov_g
  wire [3:0] s = p6_seluio[4 * p6_i +: 4];
  wire od_here = p6_odsel({1'b0, s}, p6_od);
  assign p6_drv[p6_i] = od_here && uio_oe[p6_i];
  assign p6_rel[p6_i] = od_here && ((({4'd0, p6_voe & p6_vout} >> (s - 4'd1)) & 16'd1) != 16'd0) && !uio_oe[p6_i];
end endgenerate
`ifdef INIT_RESET
`ifdef P6_RESET_ANTE
// the C1 and C2 antecedents reached from RESET, in the setup of the k-induction and PDR (P6 review F6); deep: the
// first OP is accepted in R+256 and each host frame takes tens of cycles more (isa §3.13.2, A.2)
always @(*) cover (p6_h1 && p6_rej1_q);  // @COVER-REJ1
always @(*) cover (p6_h1 && p6_rej2_q);  // @COVER-REJ2
always @(*) cover (|p6_drv);             // @COVER-OD_DRIVEN
`endif
`endif
`ifdef INIT_POSTLOAD_RUN
always @(*) cover ($initstate && p6_cfg_facts && \u_boundary$chip_op_rej );  // @COVER-POSTLOAD_RUN
always @(*) cover (|p6_drv);  // @COVER-OD_DRIVEN
always @(*) cover (|p6_rel);  // @COVER-OD_RELEASED
`endif
`ifdef INIT_POSTLOAD_REJ1
always @(*) cover ($initstate && p6_cfg_facts && !\u_boundary$chip_op_rej );  // @COVER-POSTLOAD_REJ1
always @(*) cover (p6_h1 && p6_rej1_q);                                          // @COVER-REJ1
`endif
`ifdef INIT_POSTLOAD_REJ2
always @(*) cover ($initstate && p6_cfg_facts && !\u_boundary$chip_op_rej );  // @COVER-POSTLOAD_REJ2
always @(*) cover (p6_h1 && p6_rej2_q);                                          // @COVER-REJ2
`endif
`ifdef INIT_SCRUB_MID
// a start inside the scrub (jobs.py SNAPSHOTS SCRUB_MID: script cycle 240, reset released in cycle 2, no frame; since
// W7-M1e the driver also drives the start step with the idle levels and every pin is free from the next step on).
// Covers: the start facts (reset released, counted window p6_scnt in 201..255, so the scrub is still running) and the end
// of the counted window (p6_scnt = 256) within the depth. What this start checks: @P6-SCRUB across the end of the scrub
// (p6_bmc_scrub_mid, 40 steps, every assertion of the P6 set; ME6 p6_me6_scrub_flag_mid is its red, from RESET it needs
// depth 262). No host frame can complete within the 40 steps (a write-config frame takes 268 cycles at D_spi = 8), so no
// OP is accepted, the selects and VPIN_OD keep their reset values 0, and @P6-C1, -C2A, -C2B, -C2S, -I1, -I2 hold without
// their antecedents here; those clauses are covered from the POSTLOAD starts.
always @(*) cover ($initstate && \u_reset_sync$rs_sync && p6_scnt < 9'd256 && p6_scnt > 9'd200);  // @COVER-SCRUB_MID
always @(*) cover (\u_reset_sync$rs_sync && p6_scnt == 9'd256);                                   // @COVER-SCRUB_END
`endif
`endif
`endif
`endif

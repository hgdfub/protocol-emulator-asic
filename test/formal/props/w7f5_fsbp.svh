// F-SELF-b on the product view (W7-F5B, role 壬; DISPATCH-B item 4; W定5 (e); review docs/plans/w7-f5rev/review.md
// section 3). Statement props/fself_b.md; the monitor and the statement are props/w7f5_fsb_mon.svh, the same text the
// isolation view's top includes. Included into the generated flat module protoemu_chip (test/formal/README.md S2) as
// this file, then w7f5_fsb_mon.svh, then w7f5_fsbp_cov.svh (the job's props list, in that order); jobs define FSBP
// (the covers of w7f5_fsbp_cov.svh in place of the isolation view's @COVER-SPACING). Used from the after-load start POSTLOAD_F5B (jobs_w7f5.py): core0 in
// SHADOW, CHECK = vpin 0 only, LEARN 0, E = 4, L = 1, VPIN_OD 0, INSEL[0] = uio[0], uio[0] <- vpin (0,0) (gated in
// SHADOW, F-PASSIVE (b): the chip does not drive the observed pad, so the pad is not self-fed), LISTEN off, core0 runs
// the program of jobs_w7f5.py (no INIT word, no ASSERT, no illegal word, HALT_ON_DIV 0). After the driver window every
// pin is a free input: s is free.
//
// Timing. The monitor judges cycle c in chip cycle c+1: mn(c) = MD(c+1) is the latches of cycle c+1 and the unit's
// reports of cycle c are counted by the divergence counter at edge c+1 (isa §8.9.3, §8.9.4), so every other input of
// the monitor is cycle c's value held one cycle (f5p_c_*). Bound names and their spec meaning:
//   \u_boundary$core0_run         run state; processed cycle = FETCH (1) or RUN (2) (isa:7019-7022; no per-core RESET OP
//                                 in this setup: every cycle after u processed is assumed, @ASSUME-FSBP_SETUP)
//   \u_boundary$core0_out, _oe    vpin latches of core0 (bit 0 = vpin 0); \u_boundary$core0_cfg_0x12 VPIN_OD
//   \u_boundary$core0_cfg_0x11    VPIN_IN (INSEL[0] = bits 3:0); \u_boundary$chip_vis VIS (13 bits, index = INSEL code)
//   \u_boundary$core0_cfg_0x18    SHADOW_A (CHECK = bits 3:0, LEARN = bit 4); \u_boundary$core0_cfg_0x19 SHADOW_EL (E 7:0,
//                                 L 15:8); \u_boundary$core0_mode MODE[0] (1 = SHADOW)
//   \u_boundary$chip_divcnt       divergence counter (isa §8.9.4: every divergence event, saturating at 255)
//   \u_boundary$chip_latch_kind, _vpin, _core   the divergence latch (isa §8.9.2: kind 00 empty, 01 LATE, 10 EXTRA, 11 FW)
// rep_now = a divergence event in cycle c that is a LATE or an EXTRA of vpin 0 of core 0: the latch's entry when it was
// empty in c; when it was full, every event is taken as one (reading F5-B9 of this binding: in this setup the only
// source of divergence events is core0's checked pin 0, and the latch keeps the first event only).
`ifdef FORMAL
// no property reads the recorder: a keep wire on its read data keeps the recorder SRAM in the model for the load
// comparison (as props/w7f5_load.svh; A_DOUT of rec_sram, net _7720 on pin 4d5de8f5, chip sha256 6853e64e...)
(* keep *) wire [15:0] f5p_rec_keep = _7720[15:0];

wire [1:0] f5p_run = \u_boundary$core0_run ;
wire f5p_proc = (f5p_run == 2'd1) || (f5p_run == 2'd2);
wire [3:0] f5p_insel = \u_boundary$core0_cfg_0x11 [3:0];
wire [12:0] f5p_vis = \u_boundary$chip_vis ;
wire f5p_s_now = f5p_vis[f5p_insel];
wire [4:0] f5p_sha = \u_boundary$core0_cfg_0x18 ;
wire [15:0] f5p_el = \u_boundary$core0_cfg_0x19 ;
wire [3:0] f5p_od = \u_boundary$core0_cfg_0x12 ;
wire [3:0] f5p_out = \u_boundary$core0_out ;
wire [3:0] f5p_oe = \u_boundary$core0_oe ;
wire f5p_mode = \u_boundary$core0_mode ;
wire [7:0] f5p_div = \u_boundary$chip_divcnt ;
wire [1:0] f5p_kind = \u_boundary$chip_latch_kind ;
wire [1:0] f5p_lvpin = \u_boundary$chip_latch_vpin ;
wire [1:0] f5p_lcore = \u_boundary$chip_latch_core ;

// cycle c's values, read in cycle c+1
reg f5p_seen = 1'b0;    // a processed cycle before this one
reg f5p_c_seen = 1'b0, f5p_c_proc = 1'b0, f5p_c_out = 1'b0, f5p_c_oe = 1'b0, f5p_c_od = 1'b0, f5p_c_s = 1'b0,
    f5p_c_sq = 1'b0, f5p_c_mode = 1'b0;
reg [7:0] f5p_c_div = 8'd0;
reg [1:0] f5p_c_kind = 2'd0;
reg [3:0] f5p_c_insel = 4'd0, f5p_c_odall = 4'd0;
reg [4:0] f5p_c_sha = 5'd0;
reg [15:0] f5p_c_el = 16'd0;
always @(posedge clk) begin
  f5p_seen <= f5p_seen | f5p_proc;
  f5p_c_seen <= f5p_seen;
  f5p_c_proc <= f5p_proc;
  f5p_c_out <= f5p_out[0];
  f5p_c_oe <= f5p_oe[0];
  f5p_c_od <= f5p_od[0];
  f5p_c_s <= f5p_s_now;
  f5p_c_sq <= f5p_c_s;
  f5p_c_mode <= f5p_mode;
  f5p_c_div <= f5p_div;
  f5p_c_kind <= f5p_kind;
  f5p_c_insel <= f5p_insel;
  f5p_c_odall <= f5p_od;
  f5p_c_sha <= f5p_sha;
  f5p_c_el <= f5p_el;
end

// the monitor's inputs (w7f5_fsb_mon.svh header), cycle c = this cycle - 1
wire [7:0] E = f5p_c_el[7:0];
wire [7:0] L = f5p_c_el[15:8];
wire od0 = f5p_c_od;
wire [1:0] ph = f5p_c_seen ? 2'd2 : (f5p_c_proc ? 2'd1 : 2'd0);  // u = the first processed cycle (START, isa §8.6.5)
wire s_in = f5p_c_s;
wire s_q = f5p_c_sq;
wire out_q = f5p_c_out;
wire oe_q = f5p_c_oe;
wire mn_out = f5p_out[0];
wire mn_oe = f5p_oe[0];
wire f5p_ev = (f5p_div != f5p_c_div);
wire rep_now = f5p_ev && (f5p_c_kind != 2'd0
                          || ((f5p_kind == 2'b01 || f5p_kind == 2'b10) && f5p_lvpin == 2'd0 && f5p_lcore == 2'd0));
wire fw_now = f5p_ev && f5p_c_kind == 2'd0 && f5p_kind == 2'b11;

// the setup is an instance of the isolated model (fself_b.md; F5-B3, F5-B4, F5-B5): from u on every cycle processed,
// MODE SHADOW, CHECK = {0}, LEARN 0, E, L, VPIN_OD, INSEL unchanged; the counter not saturated (so every event counts).
// An assume (the minimum examples' precondition, as F-SELF-a's P_* on V-FSA): after the driver window rst_n and the host
// pins are free, and a chip reset or a host write leaves the isolated model (debug run w7f5-bd4: as an assert it failed
// at step 16 of the unplanted control, a chip reset). Not a precondition of the proof on V-SHD.
wire f5p_setup = f5p_c_proc && f5p_c_mode && f5p_c_sha == 5'b00001 && f5p_sha == f5p_c_sha && f5p_el == f5p_c_el
                 && f5p_od == f5p_c_odall && f5p_insel == f5p_c_insel && f5p_c_div != 8'd255;
`ifndef FSBP_NO_SETUP
always @(*) if (ph != 2'd0) assume (f5p_setup);  // @ASSUME-FSBP_SETUP
`endif
`endif

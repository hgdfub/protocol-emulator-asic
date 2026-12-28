// host_if spec monitor shared by P5, H1, H2, H3 (W7-F3, role 壬). Terms: test/formal/props/hif_terms.md (committed
// before this binding, 8eb84a22). Included into the generated flat module protoemu_chip (test/formal/README.md S2) before
// the property files p5.svh, h1.svh, h2.svh, h3.svh, which read the hm_* names below.
//
// Everything here is computed from the pads (ui_in), rst_sync and the host_if outputs named below, as the terms define
// it; no RTL frame-state register is read except in the HIF_LEMMAS strengthening (tagged @HIF-L-*, used only by the
// unbounded attempts, EFFORT.txt) and in covers.
//
// Bound names and their spec meaning (hif_terms.md):
//   ui_in[6], ui_in[7], ui_in[5]      the pads CS_n, SCK, MOSI (isa A.2.1)
//   uo_out[7]                         MISO (isa:10052)
//   \u_reset_sync$rs_sync             rst_sync_n: 0 while rst_sync is asserted (isa §2.17)
//   \u_boundary$core<n>_halted        core n is HALTED (isa §2.16)
//   \u_recorder$rec_state_q           REC_STAT.STATE (isa A.10.3)
//   \u_recorder$rec_close_left, \u_recorder$rec_q
//                                     the closing words still to enter the FF queue and the FF-queue occupancy q of
//                                     tape.md §9.2 L1093-1097: with STATE = 3, REC_STAT.CHAIN_EMPTY = 1 iff both are 0
//                                     (hif_terms.md "REC_STAT.CHAIN_EMPTY in BOOT"; S82, round 4)
//   \u_host_if$hif_op_valid/_type/_addr/_data, \u_host_if$hif_pop_now, \u_host_if$hif_pop_core
//       the OP bus of isa A.8, formed as hw/README.md 23.4 states (as in props/p6.svh):
//       valid = pop_now | op_valid; type = {pop_now | op_type[2], op_type[1:0]};
//       addr = {(pop_now ? pop_core : 0) | op_addr[9:8], op_addr[7:0]}
//   \u_host_if$hif_act_arm/_mark/_reccfg/_recclose
//       the host_if-local action strobes of ARM, MARK, RECCFG, RECCLOSE (registered one cycle ahead, W6-T1, hw/README.md
//       23.2-23.4); HIFCLR has no strobe register in the product (its register is removed by synthesis of the RTL
//       generator); its action is a write to HIF_ERR or HIF_CRC and is seen there (reading B-R2 of the README section)
//   the "other" host_if registers (A.3.1, every host_if register outside the closed frame-state list and the pin-only
//   registers; classification: test/formal/hif_classify.py), all of them in the write watch below:
//       \u_host_if$hif_pop_pend, _pop_cnt, _pop_core   XFER pop commit
//       \u_host_if$hif_err                             HIF_ERR (A.10.1)
//       \u_host_if$hif_crc_cpl                         HIF_CRC, stored complemented (a change of the stored bits is a
//                                                      change of HIF_CRC)
//       \u_host_if$hif_rec_cfg0_cpl, _rec_cfg1         REC_CFG0 (stored complemented), REC_CFG1
//       \u_host_if$hif_o7_idx, _o7_out                 the O7 self-test registers (reading H2-R3)
//       \u_host_if$hif_op_valid, _op_type, _op_addr, _op_data, _pop_now, _act_arm, _act_mark, _act_reccfg, _act_recclose
//                                                      the OP bus output and strobe registers: an action when
//                                                      valid / high (hm_act_now) and, like every O register, a write
//                                                      when their value changes (the write watch below)
//   Round 8 (docs/plans/w7-f3/ROUND8.md, ruling W7-188): reading B-R1, which left the 9 OP bus and strobe registers out of the
//   write watch, is withdrawn (isa:10147-10156: the frame state is a closed list, every other host_if register is outside it;
//   isa:10788-10795: no such register is written from the CS_n fall to the release). So a write of one of them in the end
//   cycle e (an OP or strobe loaded in e, high in e+1) is seen by @H2-AFTER / @H3-NOACT in e+1 (h2_q, h3_q).
//
// Tags: @ASSUME-HOSTTIMING (E1-E7 of hif_terms.md; left out under HIF_NO_HOSTTIMING for the necessity audit),
// @ASSUME-RESET (rst_n low in step 0, INIT_RESET), their covers; @HIF-L-<name> strengthening lemmas (HIF_LEMMAS).

// ---------------------------------------------------------------------------------------------------------------
// rst_sync and the scrub window (isa §2.17, §3.13.2: R = the first cycle with rst_sync deasserted; BUSY in R ... R+255)
wire       hm_rs = \u_reset_sync$rs_sync ;
reg  [8:0] hm_scnt = 9'd0;  // 0 in R, a in R+a, 256 from R+256 (as p6_scnt)
always @(posedge clk) hm_scnt <= !hm_rs ? 9'd0 : (hm_scnt == 9'd256 ? 9'd256 : hm_scnt + 9'd1);
wire       hm_scrub = hm_rs && hm_scnt < 9'd256;

// ---------------------------------------------------------------------------------------------------------------
// synchronized pins (hif_terms.md: 2 stages, idle levels CS 1, SCK 0, MOSI 0, asynchronous reset with rst_sync)
reg hm_cs1, hm_cs_s, hm_cs_p, hm_sck1, hm_sck_s, hm_sck_p, hm_mo1, hm_mo_s;
always @(posedge clk or negedge hm_rs)
  if (!hm_rs) begin
    hm_cs1 <= 1'b1; hm_cs_s <= 1'b1; hm_cs_p <= 1'b1;
    hm_sck1 <= 1'b0; hm_sck_s <= 1'b0; hm_sck_p <= 1'b0;
    hm_mo1 <= 1'b0; hm_mo_s <= 1'b0;
  end else begin
    hm_cs1 <= ui_in[6]; hm_cs_s <= hm_cs1; hm_cs_p <= hm_cs_s;
    hm_sck1 <= ui_in[7]; hm_sck_s <= hm_sck1; hm_sck_p <= hm_sck_s;
    hm_mo1 <= ui_in[5]; hm_mo_s <= hm_mo1;
  end

// ---------------------------------------------------------------------------------------------------------------
// frames f ... e (hif_terms.md "Frame"): hm_low = f ... e-1, hm_end = e, hm_frame = f ... e
wire hm_fall = !hm_cs_s && hm_cs_p;
wire hm_low  = !hm_cs_s;
reg  hm_wasin = 1'b0;  // the previous cycle was one of f ... e-1 (not reset: a cycle with rst_sync asserted is an e)
always @(posedge clk) hm_wasin <= hm_low;
wire hm_end   = hm_cs_s && hm_wasin;
wire hm_frame = hm_low || hm_end;
// detected rising SCK edge: f < c < e (reading T-R2), SCK_s = 1, SCK_p = 0
wire hm_rise  = hm_low && !hm_cs_p && hm_sck_s && !hm_sck_p;

// bit and byte decoder of the current frame. The bit count, the completed-byte count (saturating at 7), the shift and
// the argument bytes are 0 at f (cleared in every cycle with CS_n_s = 1, so also at the frame's start); the command
// byte and the frame-level flags are cleared at f and kept through e (they are read in e).
reg  [2:0] hm_bit, hm_nb;
reg  [6:0] hm_sh;
reg  [7:0] hm_b1;
reg        hm_b3lsb;
reg  [7:0] hm_cmd;
reg        hm_cmdv;   // byte 0 has completed in this frame (hm_cmd valid)
reg        hm_ill;    // the frame carries an illegal byte completed before this cycle
reg        hm_busy;   // BUSY frame (f in R ... R+255)
reg        hm_p5f;    // P5 (B): WPROG 0x10+n whose byte 0 completed while core n was not HALTED
reg        hm_rdacc;  // an accepted RDBOOT (REC_STAT.STATE = 3 and REC_STAT.CHAIN_EMPTY = 1 in d_0; S82)
wire [7:0] hm_byte  = {hm_sh, hm_mo_s};        // the byte completing in this cycle (valid when hm_bdone)
wire       hm_bdone = hm_rise && hm_bit == 3'd7;
wire       hm_d0    = hm_bdone && hm_nb == 3'd0;

function hm_legal_cmd(input [7:0] b);
  hm_legal_cmd = (b >= 8'h01 && b <= 8'h08) || (b >= 8'h10 && b <= 8'h12) || (b >= 8'h20 && b <= 8'h23) ||
                 (b >= 8'h30 && b <= 8'h33) || b == 8'h40 || (b >= 8'h50 && b <= 8'h53) ||
                 (b[7:6] == 2'b10 && b[1:0] == 2'b00 && b[5:2] != 4'b1111);
endfunction
// an illegal argument byte b at position k of a frame with the legal command c (hif_terms.md "Illegal argument bytes")
function hm_ill_arg(input [7:0] c, input [2:0] k, input [7:0] b, input [7:0] b1, input b3lsb);
  hm_ill_arg =
    (c >= 8'h20 && c <= 8'h23 && k == 3'd1 && b > 8'h3F) ||                                  // WCFG a > 0x3F
    (c >= 8'h30 && c <= 8'h32 && k == 3'd1 && !(b >= 8'h01 && b <= 8'h06)) ||                // CTRL u = 0-2
    (c == 8'h33 && k == 3'd1 && b != 8'h01) ||                                               // CTRL u = 3
    (c == 8'h40 && k == 3'd2 && b1 == 8'h00 && b == 8'h00) ||                                // WEVT SET = CLR = 0
    (c == 8'h04 && k == 3'd1 && (b == 8'h00 || b[6:5] != 2'b00)) ||                          // HIFCLR M
    (c == 8'h05 && k == 3'd1 && b[7:4] != 4'h0) ||                                           // RECCFG R0H
    (c == 8'h05 && k == 3'd2 && b[2:1] == 2'b11) ||                                          // RECCFG TRACE_W = 3
    (c == 8'h05 && k == 3'd3 && b[7:1] != 7'h00) ||                                          // RECCFG R1H
    (c == 8'h05 && k == 3'd4 && b[0] &&                                                      // RECCFG pair
     (b[4:1] > 4'd12 || {b3lsb, b[7:5]} > 4'd12 || b[4:1] == {b3lsb, b[7:5]}));
endfunction
wire [2:0] hm_halted = {\u_boundary$core2_halted , \u_boundary$core1_halted , \u_boundary$core0_halted };
// HALTED of core n (n = 0, 1, 2; a mux, not an index: no x for n = 3 in the AIG export)
function hm_hn(input [2:0] h, input [1:0] n);
  hm_hn = n == 2'd0 ? h[0] : (n == 2'd1 ? h[1] : (n == 2'd2 ? h[2] : 1'b0));
endfunction
wire       hm_ill_now = hm_bdone && (hm_nb == 3'd0 ? !hm_legal_cmd(hm_byte)
                                                    : (hm_legal_cmd(hm_cmd) && hm_ill_arg(hm_cmd, hm_nb, hm_byte, hm_b1, hm_b3lsb)));
// the illegal state of this cycle: earlier byte, or this cycle's byte
wire       hm_ill_eff = hm_frame && !hm_fall && (hm_ill || hm_ill_now);
wire       hm_p5now  = hm_d0 && hm_byte >= 8'h10 && hm_byte <= 8'h12 && !hm_hn(hm_halted, hm_byte[1:0]);
// RDBOOT acceptance (hif_terms.md "Refusal", isa A.6.14 L10555-10557 as amended by design v1 §13 S82 L735, evaluated in
// d_0, A.3.3 L10200): REC_STAT.STATE = 3 and REC_STAT.CHAIN_EMPTY = 1; CHAIN_EMPTY with STATE = 3 is "every closing word
// has entered the FF queue and q = 0" (tape.md §9.2 L1093-1097), read from the values held in d_0
wire       hm_ce3    = \u_recorder$rec_state_q == 2'd3 && \u_recorder$rec_close_left == 3'd0 && \u_recorder$rec_q == 4'd0;
wire       hm_rdnow  = hm_d0 && hm_byte == 8'h03 && hm_ce3;
// the command byte of the current frame from d_0 on (the completing byte in d_0)
wire [7:0] hm_c      = hm_d0 ? hm_byte : hm_cmd;
wire       hm_cv     = hm_frame && !hm_fall && (hm_d0 || hm_cmdv);

always @(posedge clk or negedge hm_rs)
  if (!hm_rs) begin
    hm_bit <= 3'd0; hm_nb <= 3'd0; hm_sh <= 7'd0; hm_b1 <= 8'd0; hm_b3lsb <= 1'b0;
    hm_cmd <= 8'd0; hm_cmdv <= 1'b0; hm_ill <= 1'b0; hm_busy <= 1'b0; hm_p5f <= 1'b0; hm_rdacc <= 1'b0;
  end else begin
    if (hm_cs_s) begin
      hm_bit <= 3'd0; hm_nb <= 3'd0; hm_sh <= 7'd0; hm_b1 <= 8'd0; hm_b3lsb <= 1'b0;
    end else if (hm_rise) begin
      hm_bit <= hm_bit + 3'd1;
      hm_sh <= {hm_sh[5:0], hm_mo_s};
      if (hm_bdone && hm_nb != 3'd7) hm_nb <= hm_nb + 3'd1;
      if (hm_bdone && hm_nb == 3'd1) hm_b1 <= hm_byte;
      if (hm_bdone && hm_nb == 3'd3) hm_b3lsb <= hm_byte[0];
    end
    if (hm_fall) begin
      hm_cmd <= 8'd0; hm_cmdv <= 1'b0; hm_ill <= 1'b0; hm_busy <= hm_scrub; hm_p5f <= 1'b0; hm_rdacc <= 1'b0;
    end else begin
      if (hm_d0) begin hm_cmd <= hm_byte; hm_cmdv <= 1'b1; end
      if (hm_ill_now) hm_ill <= 1'b1;
      if (hm_p5now) hm_p5f <= 1'b1;
      if (hm_rdnow) hm_rdacc <= 1'b1;
    end
  end

// ---------------------------------------------------------------------------------------------------------------
// OP bus, local actions, writes (hif_terms.md "OP", "host_if-local action", "Write", "Action")
wire        hm_opv = \u_host_if$hif_pop_now | \u_host_if$hif_op_valid ;
wire [2:0]  hm_opt = {\u_host_if$hif_pop_now | \u_host_if$hif_op_type [2], \u_host_if$hif_op_type [1:0]};
wire [9:0]  hm_opa = {(\u_host_if$hif_pop_now ? \u_host_if$hif_pop_core : 2'b00) | \u_host_if$hif_op_addr [9:8],
                      \u_host_if$hif_op_addr [7:0]};
wire        hm_loc = \u_host_if$hif_act_arm | \u_host_if$hif_act_mark | \u_host_if$hif_act_reccfg |
                     \u_host_if$hif_act_recclose ;
wire        hm_act_now = hm_opv || hm_loc;
wire [87:0] hm_oth = {\u_host_if$hif_pop_pend , \u_host_if$hif_pop_cnt , \u_host_if$hif_pop_core , \u_host_if$hif_err ,
                      \u_host_if$hif_crc_cpl , \u_host_if$hif_rec_cfg0_cpl , \u_host_if$hif_rec_cfg1 ,
                      \u_host_if$hif_o7_idx , \u_host_if$hif_o7_out , \u_host_if$hif_op_valid , \u_host_if$hif_op_type ,
                      \u_host_if$hif_op_addr , \u_host_if$hif_op_data , \u_host_if$hif_pop_now , \u_host_if$hif_act_arm ,
                      \u_host_if$hif_act_mark , \u_host_if$hif_act_reccfg , \u_host_if$hif_act_recclose };
                      // 1+2+2+5+16+12+9+5+1+1+3+10+16+1+1+1+1+1 = 88 bits
// keep: in a job without H2/H3 nothing reads hm_oth_q, and prep would drop the O7 registers it reads, so the runner's
// bound-name selection of hif_o7_idx fails (run w7f3-b1r: ERROR in every P5/H1-only job)
(* keep *) reg [87:0] hm_oth_q;
reg  [15:0] hm_crc_q;
always @(posedge clk) begin hm_oth_q <= hm_oth; hm_crc_q <= \u_host_if$hif_crc_cpl ; end
// a write in the previous cycle c-1, seen in c (value(c) != value(c-1); reading T-R5)
wire        hm_wr_prev  = hm_oth != hm_oth_q;
wire        hm_crc_prev = \u_host_if$hif_crc_cpl != hm_crc_q;
// c-1 was one of f ... e-1 of the current frame (c in f+1 ... e)
wire        hm_prev_in  = hm_frame && !hm_cs_p;

// frame monitors: cleared at f, set by an event in f ... c-1 (writes: seen one cycle later, so the _eff values add
// the write of c-1)
reg hm_m_act, hm_m_op, hm_m_crc, hm_m_rq;
// pin-specific: host_if's record-SRAM read request (rdb_req of hw/rtl/recorder.ml:91, the AND of hif_rise, hif_bitc = 0,
// RDBOOT, not IGNORE, not refused, odd3, word available; it is the address select of rec_addr and a term of rec_ren);
// found and checked per pin by hif_classify.py --rdb. Pin 4d5de8f5 (chip sha256 6853e64e...3180; round 5, W定14, ruling
// W7-141): _7699 (cd8edb4b had _16421; that binding is withdrawn, its jobs are refused by f3_pinrun.py). F3_PIN_D014F5F1
// selects the old pin's wire, only for the round-4 red record on the old pin (the runner wrapper f3_pinrun.py checks the
// chip hash: a job without that define runs only on chip 6853e64e...)
`ifdef F3_PIN_D014F5F1
wire hm_rdbreq = _16420;
`else
wire hm_rdbreq = _7699;
`endif
always @(posedge clk or negedge hm_rs)
  if (!hm_rs) begin hm_m_act <= 1'b0; hm_m_op <= 1'b0; hm_m_crc <= 1'b0; hm_m_rq <= 1'b0; end
  else if (hm_fall) begin hm_m_act <= hm_act_now; hm_m_op <= hm_opv; hm_m_crc <= 1'b0; hm_m_rq <= hm_rdbreq; end
  else if (hm_frame) begin
    hm_m_act <= hm_m_act || hm_act_now || (hm_prev_in && hm_wr_prev);
    hm_m_op  <= hm_m_op || hm_opv;
    hm_m_crc <= hm_m_crc || (hm_prev_in && hm_crc_prev);
    hm_m_rq  <= hm_m_rq || hm_rdbreq;
  end
wire hm_m_act_eff = hm_m_act || (hm_prev_in && hm_wr_prev);
wire hm_m_crc_eff = hm_m_crc || (hm_prev_in && hm_crc_prev);

// ---------------------------------------------------------------------------------------------------------------
// HOSTTIMING (hif_terms.md E1-E7, on the pads). Pad history: levels of c-1 (initial: idle), cycles since the last
// edge of each kind (saturating at 15; initial 15 = no edge in the last 15 cycles)
reg       hm_pcs = 1'b1, hm_psck = 1'b0, hm_pmo = 1'b0, hm_pe_sck = 1'b0, hm_pr_sck = 1'b0;
reg [3:0] hm_t_rsck = 4'd15, hm_t_fcs = 4'd15, hm_t_rcs = 4'd15;
wire      hm_e_sck = ui_in[7] != hm_psck;
wire      hm_r_sck = ui_in[7] && !hm_psck;
wire      hm_e_cs  = ui_in[6] != hm_pcs;
wire      hm_f_cs  = !ui_in[6] && hm_pcs;
wire      hm_r_cs  = ui_in[6] && !hm_pcs;
always @(posedge clk) begin
  hm_pcs <= ui_in[6]; hm_psck <= ui_in[7]; hm_pmo <= ui_in[5]; hm_pe_sck <= hm_e_sck; hm_pr_sck <= hm_r_sck;
  hm_t_rsck <= hm_r_sck ? 4'd1 : (hm_t_rsck == 4'd15 ? 4'd15 : hm_t_rsck + 4'd1);
  hm_t_fcs  <= hm_f_cs  ? 4'd1 : (hm_t_fcs  == 4'd15 ? 4'd15 : hm_t_fcs  + 4'd1);
  hm_t_rcs  <= hm_r_cs  ? 4'd1 : (hm_t_rcs  == 4'd15 ? 4'd15 : hm_t_rcs  + 4'd1);
end

`ifdef FORMAL
`ifndef HIF_NO_HOSTTIMING
// one define per item for the necessity audit of round 2 (docs/plans/w7-f3/ROUND2.md item 3): HIF_NO_E<n> drops E<n>
`ifndef HIF_NO_E1
always @(*) if (hm_e_sck) assume (!hm_pe_sck);                                   // @ASSUME-HOSTTIMING E1
`endif
`ifndef HIF_NO_E2
always @(*) if (hm_r_sck) assume (hm_t_rsck >= 4'd8);                            // @ASSUME-HOSTTIMING E2
`endif
`ifndef HIF_NO_E3
always @(*) if (hm_r_sck) assume (ui_in[5] == hm_pmo);                           // @ASSUME-HOSTTIMING E3 setup
always @(*) if (hm_pr_sck) assume (ui_in[5] == hm_pmo);                          // @ASSUME-HOSTTIMING E3 hold
`endif
`ifndef HIF_NO_E4
always @(*) if (hm_r_sck) assume (!hm_f_cs && hm_t_fcs >= 4'd8);                 // @ASSUME-HOSTTIMING E4
`endif
`ifndef HIF_NO_E5
always @(*) if (hm_r_cs) assume (!hm_r_sck && hm_t_rsck >= 4'd4);                // @ASSUME-HOSTTIMING E5
`endif
`ifndef HIF_NO_E6
always @(*) if (hm_f_cs) assume (hm_t_rcs >= 4'd8);                              // @ASSUME-HOSTTIMING E6
`endif
`ifndef HIF_NO_E7
always @(*) if (hm_e_cs) assume (!ui_in[7] && !hm_psck);                         // @ASSUME-HOSTTIMING E7
`endif
`endif
`ifdef INIT_RESET
always @(*) if ($initstate) assume (!rst_n);  // @ASSUME-RESET
`endif

`ifdef COVER_JOB
// the assumption is not vacuous: a detected rising SCK edge in a frame (every setup that runs covers)
always @(*) cover (hm_rise);  // @COVER-HOSTTIMING
`ifdef INIT_RESET
always @(*) cover (!$initstate && hm_rs);  // @COVER-RESET
`endif
`ifdef INIT_F3_H2POP
// XFER tt = none, rr = core 0 (jobs_w7f3.py SCRIPT_POP frame 2) after core 0's firmware pushed a word, before byte 1
// completes; core 0 runs (round 2, S2: the start of the deepest H2 event, the XFER pop; shared by every property file)
always @(*) cover ($initstate && hm_low && hm_cmdv && hm_cmd == 8'hB0 && hm_nb == 3'd1 && hm_halted == 3'b110);  // @COVER-F3_H2POP
`endif
`endif

`ifdef HIF_HT_CHK
// S2 of round 2 (docs/plans/w7-f3/ROUND2.md, owner Q7 2026-12-10): the scripted host of an after-load start satisfies the
// assumptions the proofs use. The expressions of @ASSUME-HOSTTIMING E1-E7, asserted: the runner's SIM check evaluates
// every assertion in every simulated cycle of the script up to the start (a failure makes the job WRONG), and the check
// job (assumptions removed by HIF_NO_HOSTTIMING, depth = the driver window) checks the driven cycles after it by BMC.
// RESET: rst_n is low in the first cycle (@ASSUME-RESET: rst_n low in step 0 of the proofs).
// HIF_HT_CHK_RED, the stated defect of the red check: E2 asks 9 cycles instead of 8, which the script (D_spi = 8)
// violates at every rising SCK edge of a byte after the first.
`ifdef HIF_HT_CHK_RED
localparam [3:0] HM_E2MIN = 4'd9;
`else
localparam [3:0] HM_E2MIN = 4'd8;
`endif
reg hm_chk_first = 1'b1;
always @(posedge clk) hm_chk_first <= 1'b0;
always @(*) if (hm_e_sck) assert (!hm_pe_sck);                     // @HIF-HT-CHK E1
always @(*) if (hm_r_sck) assert (hm_t_rsck >= HM_E2MIN);          // @HIF-HT-CHK E2
always @(*) if (hm_r_sck) assert (ui_in[5] == hm_pmo);             // @HIF-HT-CHK E3 setup
always @(*) if (hm_pr_sck) assert (ui_in[5] == hm_pmo);            // @HIF-HT-CHK E3 hold
always @(*) if (hm_r_sck) assert (!hm_f_cs && hm_t_fcs >= 4'd8);   // @HIF-HT-CHK E4
always @(*) if (hm_r_cs) assert (!hm_r_sck && hm_t_rsck >= 4'd4);  // @HIF-HT-CHK E5
always @(*) if (hm_f_cs) assert (hm_t_rcs >= 4'd8);                // @HIF-HT-CHK E6
always @(*) if (hm_e_cs) assert (!ui_in[7] && !hm_psck);           // @HIF-HT-CHK E7
always @(*) if (hm_chk_first) assert (!rst_n);                     // @HIF-HT-CHK RESET
`endif

`ifdef HIF_LEMMAS
// strengthening for the unbounded attempts (EFFORT.txt): the spec monitor against the RTL's own registers. These are
// claims about the RTL encoding, not part of any statement; a red lemma is reported, never weakened silently.
// the CS_n stages are read from their registers, stored complemented (hif_cs1 = NOT hif_cs1_cpl, ...): the wires
// hif_cs1/_s/_p are not kept by prep when nothing else reads them (run w7f3-b1: select -assert-min failed on hif_cs1)
always @(*) if (hm_rs) assert (hm_cs1 == !\u_host_if$hif_cs1_cpl && hm_cs_s == !\u_host_if$hif_cs_s_cpl && hm_cs_p == !\u_host_if$hif_cs_p_cpl &&
                               hm_sck1 == \u_host_if$hif_sck1 && hm_sck_s == \u_host_if$hif_sck_s && hm_sck_p == \u_host_if$hif_sck_p &&
                               hm_mo1 == \u_host_if$hif_mosi1 && hm_mo_s == \u_host_if$hif_mosi_s );  // @HIF-L-SYNC
always @(*) if (hm_rs) assert (hm_bit == \u_host_if$hif_bitc && hm_nb == \u_host_if$hif_bytec && hm_sh == \u_host_if$hif_sh );  // @HIF-L-DEC
always @(*) if (hm_rs && hm_low && !hm_cs_p) assert (hm_cmd == \u_host_if$hif_cmd && hm_ill == \u_host_if$hif_ign &&
                                                   hm_busy == \u_host_if$hif_busyf && hm_cmdv == (hm_nb != 3'd0));  // @HIF-L-FRAME
always @(*) if (hm_rs) assert (\u_boundary$chip_scrub_active == (hm_scnt < 9'd256) && \u_boundary$chip_scrub_addr == hm_scnt);  // @HIF-L-SCRUB
// an accepted WPROG frame (legal, not refused, from d_0 + 1 on) targets a HALTED core; in a WPROG frame after d_0 the
// OP registers carry nothing but write-program OPs or a pop
always @(*) if (hm_rs && hm_low && !hm_cs_p && hm_cmdv && hm_cmd >= 8'h10 && hm_cmd <= 8'h12 && !\u_host_if$hif_ref )
  assert (hm_hn(hm_halted, hm_cmd[1:0]) && !hm_busy);  // @HIF-L-P5
always @(*) if (hm_rs && hm_low && !hm_cs_p && hm_cmdv && hm_cmd >= 8'h10 && hm_cmd <= 8'h12 && \u_host_if$hif_op_valid )
  assert (\u_host_if$hif_op_type == 3'd0 && \u_host_if$hif_op_addr [9:8] == hm_cmd[1:0]);  // @HIF-L-OPW
// a P5 frame is refused by the RTL (its refusal flag), an accepted RDBOOT is not; before d_0 nothing has acted and no
// pop is pending (A.6.8: a committed pop precedes the next frame under HOSTTIMING) and the O7 output is 0
always @(*) if (hm_rs && hm_low && !hm_cs_p && hm_p5f) assert (\u_host_if$hif_ref );  // @HIF-L-P5F
always @(*) if (hm_rs && hm_low && !hm_cs_p && hm_cmdv && hm_cmd == 8'h03 && !hm_ill)
  assert (hm_rdacc == !\u_host_if$hif_ref );  // @HIF-L-RD
always @(*) if (hm_rs && hm_low && !hm_cs_p && !hm_cmdv)
  assert (!hm_m_act && !hm_m_op && !hm_m_crc && !hm_m_rq && !\u_host_if$hif_pop_pend && !\u_host_if$hif_o7_out );  // @HIF-L-PRE
// strengthening round 1 (EFFORT.txt item 2; induction counterexamples of run w7f3-b2): (CMD) a frame whose command
// byte completed without IGNORE has a legal command byte (f3_kind_p5: command 0x13 with IGNORE 0 issued a write-program
// OP to core 3); (ARGS) the RTL's header argument register holds the bytes the monitor's legality terms read (RTL
// hif_hi, loaded at RECCFG k3 and WEVT k1, hw/rtl/host_if.ml hi_load) (f3_kind_h1/h2/h3: @HIF-L-FRAME, byte 3 of RECCFG
// differed between hm_b3lsb and hif_hi[0])
always @(*) if (hm_rs && hm_low && !hm_cs_p && hm_cmdv && !hm_ill) assert (hm_legal_cmd(hm_cmd));  // @HIF-L-CMD
always @(*) if (hm_rs && hm_low && !hm_cs_p && !hm_ill && hm_cmd == 8'h05 && hm_nb >= 3'd4)
  assert (\u_host_if$hif_hi [0] == hm_b3lsb);  // @HIF-L-ARGS
always @(*) if (hm_rs && hm_low && !hm_cs_p && !hm_ill && hm_cmd == 8'h40 && hm_nb >= 3'd2)
  assert (\u_host_if$hif_hi == hm_b1);  // @HIF-L-ARGS
// strengthening round 2 (ROUND2.md item 2, approved by main; EFFORT.txt round 2) after the induction counterexamples of
// run w7f3-b4, all from unreachable states of the monitor's own frame flags: (MON) the command-level flags are set only
// together with the command byte in d_0 and cleared together at f, so without a command byte they are all 0, a P5 frame
// has a WPROG command byte and an accepted RDBOOT the RDBOOT byte (f3_kind8_r1_p5: P5 flag with command 0x04;
// f3_kind8_r1_h2: illegal flag before byte 0; f3_kind8_r1_h3: command 0x41 before byte 0; f3_kind8_r1_h1: P5 flag
// before byte 0); (REF0) the RTL's refusal flag is 0 before byte 0 completes (it is cleared while CS_n_s = 1 and
// loaded only at byte 0, hw/rtl/host_if.ml rf_d; isa A.6.3, A.6.14: refusal is decided when byte 0 completes)
// (f3_kind8_r1_h1: hif_ref = 1 before byte 0)
always @(*) if (!hm_cmdv) assert (hm_cmd == 8'd0 && !hm_ill && !hm_p5f && !hm_rdacc);  // @HIF-L-MON
always @(*) if (hm_p5f) assert (hm_cmdv && hm_cmd >= 8'h10 && hm_cmd <= 8'h12);      // @HIF-L-MON
always @(*) if (hm_rdacc) assert (hm_cmdv && hm_cmd == 8'h03);                       // @HIF-L-MON
always @(*) if (hm_rs && hm_low && !hm_cs_p && !hm_cmdv) assert (!\u_host_if$hif_ref );  // @HIF-L-REF0
// strengthening round 3 for P5 (docs/plans/w7-f3/ROUND3.md item 3, EFFORT.txt item 19) after the k = 8 induction
// counterexample of run w7f3-r2a at @P5-B2 (a P5 frame with hm_ill = hif_ign = 1, so the RTL's HIF_ERR set term is 0):
// (WPI) a WPROG frame carries no illegal byte. The monitor sets hm_ill only for an illegal command byte (then hm_cmd is
// that byte, not 0x10-0x12) or an illegal argument of a command hm_ill_arg lists (WPROG is not listed; isa A.6.3, A.7)
always @(*) if (hm_cmdv && hm_cmd >= 8'h10 && hm_cmd <= 8'h12) assert (!hm_ill);  // @HIF-L-WPI
`ifdef HIF_LEMMAS_H3
// strengthening for H3 on pin cd8edb4b (round 4, docs/plans/w7-f3/EFFORT.txt item 23, written before any H3 attempt;
// only H3 jobs define HIF_LEMMAS_H3, so P5's proof with HIF_LEMMAS is unchanged): (RDB) from d_0 + 1 to the end e of an
// accepted RDBOOT frame (S82: STATE = 3 and CHAIN_EMPTY = 1 in d_0) the recorder stays in STATE = 3 with no closing word
// left and an empty FF queue. Reason: only ARM or reset leaves STATE 3 (tape.md §8.1 L881); outside a recording no
// bundle is offered (hw/rtl/recorder.ml bun = ARM or recording), so nothing enters the queue; the recorder's ARM input is
// host_if's ARM strobe (hw/rtl/host_if.ml act_arm), which H3 (NOACT) forbids in the frame; reset clears hm_rdacc
always @(*) if (hm_rs && hm_rdacc && hm_frame && !hm_fall) assert (hm_ce3);  // @HIF-L-RDB
`endif
`endif
`endif

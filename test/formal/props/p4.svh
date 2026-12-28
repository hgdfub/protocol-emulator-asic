// P4 binding (W7-F1 step 3, role 壬). Statement: test/formal/props/p4.md (committed first, 1cb3426d). Included into
// protoemu_core_view (V-CORE, README section 1.2), @N@ = the job's core index. Method: one tracked word per FIFO (chosen
// by a free input at an accepted push, data-independence argument), its position from the head counted by the
// monitor from the spec's acceptance rules; the monitor keeps its own count. Bound names and their spec meaning:
//   clock, rst_sync_n; env@N@_op_reset  chip reset (isa §2.17); per-core RESET OP (isa §3.14.7, both FIFOs empty)
//   env@N@_push_tx, env@N@_push_data   an accepted host push-TX OP for core n and its word (isa §2.11; A.8)
//   env@N@_pop_rx                      an accepted host pop-RX OP for core n
//   env@N@_dout, u@N@_retire           the word in DOUT and the retire cycle: PULLPUSH 11000110drressss retiring = a
//                                      PULL (d = 0) or PUSH (d = 1) request (isa §5.2 row 17, §2.11)
//   u@N@_apull                         an OUTB retiring with AUTOPULL and OSR_CNT = 0: a TX pop request (isa §2.11,
//                                      §2.12; Core.O.apull)
//   u@N@_apush, u@N@_apush_word        an INB/INBC retiring whose insert autopushes, and the ISR after the insert
//                                      (Core.O; the pushed word is masked with ISR_THR as PUSH ISR, isa §2.4)
//   e@N@_eng_push, e@N@_eng_push_word  the engine's status-word push (isa §6.13.5) and its word (Engine.O)
//   u@N@_fw_lost                       a firmware push lost to a same-cycle engine action (isa §2.4: OVERRUN, not
//                                      performed; Core.O.fw_lost)
//   u@N@_x, u@N@_y, u@N@_isr, e@N@_pidreg, u@N@_cfg_isr_thr   PUSH sources r = 01 X, 10 Y, 00 ISR masked to ISR_THR
//                                      (0 = 16), 11 zext(PIDREG) (isa §4.11)
//   u@N@_fifo_tx_count, u@N@_fifo_rx_count (4 b)  the registered counts (isa:1050)
//   u@N@_fifo_tx_head, u@N@_fifo_rx_head (16 b)   the show-ahead heads: the word a pop in this cycle returns (isa:1051)
//   u@N@_fifo_underrun, u@N@_fifo_overrun         UNDERRUN, OVERRUN (isa §3.7.3)
// Reading (binding, not statement): when more than one RX push request occurs in a cycle (engine push with an
// autopush or a PUSH), at most one is performed and the monitor takes the engine's word, then the autopush's, then the
// PUSH's; the cover @COVER-P4_RX_MULTI shows whether such a cycle is reachable (isa §2.4 conflict rules not re-derived).
// Tags: @P4-ORDER, @P4-COUNT, @P4-NOOVW, @P4-FULL, @P4-RESET (p4.md); @COVER-<N>. Assumes: props/vcore_env.svh (included first; @ASSUME-HOST_FIFO there).
`ifdef FORMAL
localparam P4_DEPTH = 4'd8;  // FIFO_DEPTH (isa §2.11, D.1 row 1 build value 8; Params.w4_w5)
wire [15:0] p4_d = env@N@_dout;
wire p4_pp = u@N@_retire && !env@N@_op_reset && p4_d[15:8] == 8'hC6;  // PULLPUSH retiring, not killed (isa §3.14.7)
wire p4_rst = !rst_sync_n || env@N@_op_reset;
// TX: push = host push OP; pop = PULL retiring or autopulling OUTB
wire p4_tx_push = env@N@_push_tx;
wire p4_tx_pop = (p4_pp && !p4_d[7]) || (u@N@_apull && !env@N@_op_reset);
// RX: push = PUSH retiring (not lost), autopushing INB/INBC, engine push; pop = host pop OP
wire [3:0] p4_thr = u@N@_cfg_isr_thr;
wire [15:0] p4_thrmask = (p4_thr == 4'd0) ? 16'hFFFF : ((16'd1 << p4_thr) - 16'd1);
wire [15:0] p4_pushw = (p4_d[6:5] == 2'b00) ? (u@N@_isr & p4_thrmask) : (p4_d[6:5] == 2'b01) ? u@N@_x :
                       (p4_d[6:5] == 2'b10) ? u@N@_y : {8'd0, e@N@_pidreg};
wire p4_fw_push = p4_pp && p4_d[7] && !u@N@_fw_lost;
wire p4_ap = u@N@_apush && !env@N@_op_reset;
wire p4_rx_push = p4_fw_push || p4_ap || e@N@_eng_push;
wire [15:0] p4_rx_word = e@N@_eng_push ? e@N@_eng_push_word : p4_ap ? (u@N@_apush_word & p4_thrmask) : p4_pushw;
wire p4_rx_pop = env@N@_pop_rx;
(* anyseq *) reg p4_pick_tx;
(* anyseq *) reg p4_pick_rx;

// one monitor per FIFO (written out twice, tx and rx): count, tracked word (valid, position from the head, value)
reg [3:0] p4_tx_cnt = 4'd0, p4_tx_pos = 4'd0; reg p4_tx_trk = 1'b0; reg [15:0] p4_tx_val = 16'd0;
wire p4_tx_full = p4_tx_cnt == P4_DEPTH, p4_tx_empty = p4_tx_cnt == 4'd0;
wire p4_tx_pa = p4_tx_push && !p4_tx_full, p4_tx_qa = p4_tx_pop && !p4_tx_empty;
always @(posedge clock) begin
  p4_tx_cnt <= p4_rst ? 4'd0 : p4_tx_cnt + {3'd0, p4_tx_pa} - {3'd0, p4_tx_qa};
  if (p4_rst) p4_tx_trk <= 1'b0;
  else if (p4_tx_trk) begin
    if (p4_tx_qa) begin if (p4_tx_pos == 4'd0) p4_tx_trk <= 1'b0; else p4_tx_pos <= p4_tx_pos - 4'd1; end
  end else if (p4_tx_pa && p4_pick_tx) begin
    p4_tx_trk <= 1'b1; p4_tx_pos <= p4_tx_cnt - {3'd0, p4_tx_qa}; p4_tx_val <= env@N@_push_data;
  end
end
reg [3:0] p4_rx_cnt = 4'd0, p4_rx_pos = 4'd0; reg p4_rx_trk = 1'b0; reg [15:0] p4_rx_val = 16'd0;
wire p4_rx_full = p4_rx_cnt == P4_DEPTH, p4_rx_empty = p4_rx_cnt == 4'd0;
wire p4_rx_pa = p4_rx_push && !p4_rx_full, p4_rx_qa = p4_rx_pop && !p4_rx_empty;
always @(posedge clock) begin
  p4_rx_cnt <= p4_rst ? 4'd0 : p4_rx_cnt + {3'd0, p4_rx_pa} - {3'd0, p4_rx_qa};
  if (p4_rst) p4_rx_trk <= 1'b0;
  else if (p4_rx_trk) begin
    if (p4_rx_qa) begin if (p4_rx_pos == 4'd0) p4_rx_trk <= 1'b0; else p4_rx_pos <= p4_rx_pos - 4'd1; end
  end else if (p4_rx_pa && p4_pick_rx) begin
    p4_rx_trk <= 1'b1; p4_rx_pos <= p4_rx_cnt - {3'd0, p4_rx_qa}; p4_rx_val <= p4_rx_word;
  end
end

reg p4_past = 1'b0;
always @(posedge clock) p4_past <= 1'b1;
// @P4-COUNT / @P4-RESET: the product's registered count is the spec count (isa:1050, 1052-1057, 1067)
always @(*) if (p4_past && rst_sync_n) assert (u@N@_fifo_tx_count == p4_tx_cnt && u@N@_fifo_rx_count == p4_rx_cnt);  // @P4-COUNT @P4-RESET
// @P4-ORDER / @P4-NOOVW: the tracked word is returned by the pop that reaches it, unchanged (isa:1055)
always @(*) if (rst_sync_n && !env@N@_op_reset && p4_tx_trk && p4_tx_qa && p4_tx_pos == 4'd0) assert (u@N@_fifo_tx_head == p4_tx_val);  // @P4-ORDER @P4-NOOVW
always @(*) if (rst_sync_n && !env@N@_op_reset && p4_rx_trk && p4_rx_qa && p4_rx_pos == 4'd0) assert (u@N@_fifo_rx_head == p4_rx_val);  // @P4-ORDER @P4-NOOVW
// the tracked word is inside the FIFO (no loss of position)
always @(*) if (p4_past && rst_sync_n && p4_tx_trk) assert (p4_tx_pos < p4_tx_cnt);  // @P4-ORDER
always @(*) if (p4_past && rst_sync_n && p4_rx_trk) assert (p4_rx_pos < p4_rx_cnt);  // @P4-ORDER
// @P4-FULL: an RX push request into a full FIFO is dropped with OVERRUN set from c+1; a TX pop request from an empty
// FIFO is refused with UNDERRUN set from c+1 (isa:1088-1094, 1964, 775, 5614)
reg p4_q_ovr = 1'b0, p4_q_und = 1'b0;
always @(posedge clock) begin
  p4_q_ovr <= rst_sync_n && !env@N@_op_reset && p4_rx_push && p4_rx_full;
  p4_q_und <= rst_sync_n && !env@N@_op_reset && p4_tx_pop && p4_tx_empty;
end
always @(*) if (rst_sync_n && p4_q_ovr) assert (u@N@_fifo_overrun);  // @P4-FULL
always @(*) if (rst_sync_n && p4_q_und) assert (u@N@_fifo_underrun);  // @P4-FULL

`ifdef F1_STRENGTHEN
// EFFORT.txt S2 (written after the first E1/E2 result on P4 core 0: kind UNKNOWN, pdr TIMEOUT, run w7f1 batch2): the
// tracked word sits at entry pos from the head, mem[(rd + pos) mod 8] (hw/rtl/fifo.ml header), and the read pointer
// and count stay in range; assertions, proved with the property, never assumed
function [15:0] p4_sel(input [2:0] k, input [15:0] m0, m1, m2, m3, m4, m5, m6, m7);
  case (k) 3'd0: p4_sel = m0; 3'd1: p4_sel = m1; 3'd2: p4_sel = m2; 3'd3: p4_sel = m3;
           3'd4: p4_sel = m4; 3'd5: p4_sel = m5; 3'd6: p4_sel = m6; default: p4_sel = m7; endcase
endfunction
wire [2:0] p4_tx_at = core@N@_txf_rd + p4_tx_pos[2:0], p4_rx_at = core@N@_rxf_rd + p4_rx_pos[2:0];
always @(*) if (p4_past && rst_sync_n && p4_tx_trk)
  assert (p4_sel(p4_tx_at, core@N@_txf_mem_0, core@N@_txf_mem_1, core@N@_txf_mem_2, core@N@_txf_mem_3, core@N@_txf_mem_4,
                 core@N@_txf_mem_5, core@N@_txf_mem_6, core@N@_txf_mem_7) == p4_tx_val);  // @P4-ORDER
always @(*) if (p4_past && rst_sync_n && p4_rx_trk)
  assert (p4_sel(p4_rx_at, core@N@_rxf_mem_0, core@N@_rxf_mem_1, core@N@_rxf_mem_2, core@N@_rxf_mem_3, core@N@_rxf_mem_4,
                 core@N@_rxf_mem_5, core@N@_rxf_mem_6, core@N@_rxf_mem_7) == p4_rx_val);  // @P4-ORDER
always @(*) if (p4_past && rst_sync_n) assert (core@N@_txf_count <= 4'd8 && core@N@_rxf_count <= 4'd8);  // @P4-COUNT
`endif
`ifdef COVER_JOB
always @(*) cover (rst_sync_n && p4_tx_full);  // @COVER-P4_TX_FULL
always @(*) cover (rst_sync_n && p4_rx_full);  // @COVER-P4_RX_FULL
always @(*) cover (rst_sync_n && !env@N@_op_reset && p4_tx_pa && p4_tx_qa);  // @COVER-P4_TX_BOTH
always @(*) cover (rst_sync_n && !env@N@_op_reset && p4_rx_pa && p4_rx_qa);  // @COVER-P4_RX_BOTH
always @(*) cover (rst_sync_n && p4_q_ovr);  // @COVER-P4_RX_DROP
always @(*) cover (rst_sync_n && !env@N@_op_reset && p4_rx_trk && p4_rx_qa && p4_rx_pos == 4'd0);  // @COVER-P4_TRACK
always @(*) cover (rst_sync_n && !env@N@_op_reset && p4_tx_trk && p4_tx_qa && p4_tx_pos == 4'd0);  // @COVER-P4_TRACK_TX
`ifdef P4_MULTI
always @(*) cover (rst_sync_n && ((p4_fw_push && p4_ap) || (p4_fw_push && e@N@_eng_push) || (p4_ap && e@N@_eng_push)));  // @COVER-P4_RX_MULTI
`endif
`endif
`endif

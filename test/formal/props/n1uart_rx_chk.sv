// N1-UART binding (W7-F6, role 壬), RX direction. Statement: props/n1uart.md (committed first, 12a3d1f8d). The
// checker module n1_rx_chk, instantiated as `chk` by the N1 top `ftop` that test/formal/n1_run.py generates (README
// section 15); the TX direction is props/n1uart_tx_chk.sv (one file per direction, so that a change of one
// leaves the other's frozen sha256 as it was). It contains the judge of v1:231 (alexforencich verilog-uart 1b867e53af73,
// unmodified, test/formal/n1uart/vendor/), the scoreboard and the assertions, assumptions and covers.
// Bound names (`// @BIND <inst>.<name>`; connected after flatten by n1_run.py, width checked against the declaration):
//   chip.u_boundary$core0_halted, _pc     core0 HALTED and PC (isa §3.14.8 stable names); start cover only
//   chip.u_boundary$core0_issue           core0 issues an instruction in this cycle (isa §3.14.8)
//   chip.u_boundary$core0_txf_count       TX FIFO count (isa §2.11); start cover only
//   chip.u_boundary$core0_rxf_count, _rxf_rd, _rxf_mem_0 .. _7   RX FIFO count, head index and storage: the k-th word
//                                         from the head is mem[(rd + k) mod 8] (FIFO_DEPTH 8; isa §2.11, A.6.8 the
//                                         host-visible word order); P4 proves the FIFO itself
//   chip.u_boundary$core0_overrun         OVERRUN (isa §3.7.3)
//   urx.bit_cnt, urx.prescale_reg, urx.rxd_reg   the judge uart_rx's state (uart_rx.v:69-77), covers only
//   utx.bit_cnt, utx.prescale_reg         the judge uart_tx's state (uart_tx.v:69-71), RX-LIVE timing and covers
// Tags: @N1-TXDATA @N1-TXFRAME @N1-TXLIVE @N1-RXDATA @N1-RXLIVE @N1-RXOVR (n1uart.md); @ASSUME-PEERAXI,
// @ASSUME-PEERSTART (RX); @COVER-<name>. Defines: N1_LOADCMP (the load-comparison cover job: the start cover only,
// no peer, no assumption, no assertion of the checker); N1_NO_PEERSTART, N1_NO_PEERAXI (audit: that assume removed).
`default_nettype none

// ---------------------------------------------------------------------------------------------------------------
// RX: uart_tx (prescale 1) drives ui_in[3]; core0 receives into its RX FIFO. Inputs from ftop:
//   active    the cycle is at or after the start step (ftop's script counter >= the start cycle)
//   tv_free, td_free  the peer's free tvalid and tdata (ftop: 0 before the step after the start)
// Output: txd, the peer's line (ftop drives ui_in[3] with it from the start on)
module n1_rx_chk (input wire clk, input wire active, input wire tv_free, input wire [7:0] td_free, output wire txd);
  wire        c_halted;   // @BIND chip.u_boundary$core0_halted
  wire [7:0]  c_pc;       // @BIND chip.u_boundary$core0_pc
  wire        c_issue;    // @BIND chip.u_boundary$core0_issue
  wire [3:0]  c_cnt;      // @BIND chip.u_boundary$core0_rxf_count
  wire [2:0]  c_rd;       // @BIND chip.u_boundary$core0_rxf_rd
  wire        c_ovr;      // @BIND chip.u_boundary$core0_overrun
  wire [15:0] c_m0;       // @BIND chip.u_boundary$core0_rxf_mem_0
  wire [15:0] c_m1;       // @BIND chip.u_boundary$core0_rxf_mem_1
  wire [15:0] c_m2;       // @BIND chip.u_boundary$core0_rxf_mem_2
  wire [15:0] c_m3;       // @BIND chip.u_boundary$core0_rxf_mem_3
  wire [15:0] c_m4;       // @BIND chip.u_boundary$core0_rxf_mem_4
  wire [15:0] c_m5;       // @BIND chip.u_boundary$core0_rxf_mem_5
  wire [15:0] c_m6;       // @BIND chip.u_boundary$core0_rxf_mem_6
  wire [15:0] c_m7;       // @BIND chip.u_boundary$core0_rxf_mem_7
  wire [3:0]  tb;         // @BIND utx.bit_cnt
  wire [18:0] tp;         // @BIND utx.prescale_reg

  wire tready, tbusy;
  uart_tx #(.DATA_WIDTH(8)) utx (.clk(clk), .rst(1'b0), .s_axis_tdata(td_free), .s_axis_tvalid(tv_free),
                                 .s_axis_tready(tready), .txd(txd), .busy(tbusy), .prescale(16'd1));

  // PEERSTART (R4): core0 has issued the instruction at 0x01 (WAIT !P1, ANC) since the start
  reg armed = 1'b0;
  always @(posedge clk) if (active && c_issue && c_pc == 8'h01) armed <= 1'b1;
  wire armed_now = armed || (active && c_issue && c_pc == 8'h01);
  always @(*) cover ($initstate && active && c_halted && c_pc == 8'h00 && c_cnt == 4'd0 && !c_ovr);  // @COVER-POSTLOAD_N1RX @COVER-POSTLOAD_N1RX_ME_H6 @COVER-POSTLOAD_N1RX_ME_ONE
`ifndef N1_LOADCMP
`ifndef N1_NO_PEERSTART
  always @(*) if (active && tv_free) assume (armed_now);  // @ASSUME-PEERSTART
`endif
  // PEERAXI: once tvalid is high without tready, tvalid stays high and tdata stays the same in the next cycle
  reg pwait = 1'b0;
  reg [7:0] pdata = 8'd0;
  always @(posedge clk) begin
    pwait <= active && tv_free && !tready;
    pdata <= td_free;
  end
`ifndef N1_NO_PEERAXI
  always @(*) if (active && pwait) assume (tv_free && td_free == pdata);  // @ASSUME-PEERAXI
`endif
  always @(*) cover (active && tv_free && !armed);   // @COVER-PEERSTART the first allowed cycle
  always @(*) cover (active && pwait);               // @COVER-PEERAXI tvalid held while not ready
`endif

  // scoreboard: the bytes the peer took (AXI handshake), in order; nst = frames whose stop bit began
  reg [7:0] b0 = 8'd0, b1 = 8'd0, b2 = 8'd0;
  reg [1:0] nsent = 2'd0, nst = 2'd0;
  reg [4:0] tmo = 5'd0;
  wire take = active && tv_free && tready;
  wire stopb = active && tb == 4'd1 && tp == 19'd0;   // uart_tx.v:106-109: the stop bit begins in the next cycle
  always @(posedge clk) begin
    if (take && nsent != 2'd3) begin
      nsent <= nsent + 2'd1;
      if (nsent == 2'd0) b0 <= td_free;
      if (nsent == 2'd1) b1 <= td_free;
      if (nsent == 2'd2) b2 <= td_free;
    end
    if (stopb && nst != 2'd3) nst <= nst + 2'd1;
    tmo <= stopb ? 5'd17 : (tmo != 5'd0 ? tmo - 5'd1 : 5'd0);
  end
  function [15:0] mem_at(input [2:0] i);
    case (i)
      3'd0: mem_at = c_m0; 3'd1: mem_at = c_m1; 3'd2: mem_at = c_m2; 3'd3: mem_at = c_m3;
      3'd4: mem_at = c_m4; 3'd5: mem_at = c_m5; 3'd6: mem_at = c_m6; default: mem_at = c_m7;
    endcase
  endfunction
  wire [15:0] k0 = mem_at(c_rd), k1 = mem_at(c_rd + 3'd1), k2 = mem_at(c_rd + 3'd2);
`ifndef N1_LOADCMP
  always @(*) if (active) begin
    if (c_cnt > 4'd0) assert (nsent > 2'd0 && k0 == {7'd0, b0, 1'b0});   // @N1-RXDATA
    if (c_cnt > 4'd1) assert (nsent > 2'd1 && k1 == {7'd0, b1, 1'b0});   // @N1-RXDATA
    if (c_cnt > 4'd2) assert (nsent > 2'd2 && k2 == {7'd0, b2, 1'b0});   // @N1-RXDATA
    assert (c_cnt <= 4'd3);                                               // @N1-RXDATA (at most 3 frames fit the depth)
    if (tmo == 5'd1) assert (c_cnt >= {2'd0, nst});                       // @N1-RXLIVE frame end + 8 cycles
    assert (!c_ovr);                                                      // @N1-RXOVR
  end
  // covers from the judge's source (uart_tx.v): each branch of a frame, for frames 1 and 2
  always @(*) begin
    cover (take && nsent == 2'd0);                                       // @COVER-N1_RX_UTX93_F1 uart_tx.v:89-99 frame taken
    cover (active && tb == 4'd5 && tp == 19'd0 && nsent == 2'd1);        // @COVER-N1_RX_UTX102_F1 uart_tx.v:102-105 data shift
    cover (stopb && nst == 2'd0);                                        // @COVER-N1_RX_UTX106_F1 uart_tx.v:106-109 stop bit
    cover (active && c_cnt == 4'd1 && b0 != 8'd0);                       // @COVER-N1_RX_WORD1
    cover (take && nsent == 2'd1 && td_free != b0);                      // @COVER-N1_RX_UTX93_F2
    cover (active && tb == 4'd5 && tp == 19'd0 && nsent == 2'd2);        // @COVER-N1_RX_UTX102_F2
    cover (stopb && nst == 2'd1);                                        // @COVER-N1_RX_UTX106_F2
    cover (active && c_cnt == 4'd2);                                     // @COVER-N1_RX_WORD2 word 2 in the FIFO
    cover (tmo == 5'd1 && nst == 2'd2 && c_cnt >= 4'd2);                 // @COVER-N1_RX_LIVE2 deepest event: the @N1-RXLIVE check of frame 2 (review O4)
  end
`endif
endmodule
`default_nettype wire

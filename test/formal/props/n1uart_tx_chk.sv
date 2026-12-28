// N1-UART binding (W7-F6, role 壬), TX direction. Statement: props/n1uart.md (committed first, 12a3d1f8d). The
// checker module n1_tx_chk, instantiated as `chk` by the N1 top `ftop` that test/formal/n1_run.py generates (README
// section 15); the RX direction is props/n1uart_rx_chk.sv (one file per direction, so that a change of one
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
// TX: the chip transmits on uo_out[4]; uart_rx (prescale 1) receives. Inputs from ftop:
//   active    the cycle is at or after the start step (ftop's script counter >= the start cycle)
//   line      uo_out[4]
//   hdone     hdone[k] = 1 in the cycle of the host's last rising SCK of TX word W_{k+1} (k = 0, 1)
//   w1, w2    the two TX words the host sent (stable from the step after the start; the XFER frame comes later)
module n1_tx_chk (input wire clk, input wire active, input wire line, input wire [1:0] hdone, input wire [15:0] w1,
                  input wire [15:0] w2);
  // R2 (n1uart.md): uart_rx is held in reset until the first cycle after the start in which the line is 1
  reg armed = 1'b0;
  always @(posedge clk) if (active && line) armed <= 1'b1;
  wire [7:0] rdata;
  wire rvalid, rbusy, rovr, ferr;
  uart_rx #(.DATA_WIDTH(8)) urx (.clk(clk), .rst(!armed), .m_axis_tdata(rdata), .m_axis_tvalid(rvalid),
                                 .m_axis_tready(1'b1), .rxd(line), .busy(rbusy), .overrun_error(rovr),
                                 .frame_error(ferr), .prescale(16'd1));
  wire [3:0]  rb;   // @BIND urx.bit_cnt
  wire [18:0] rp;   // @BIND urx.prescale_reg
  wire        rr;   // @BIND urx.rxd_reg
  wire        c_halted;   // @BIND chip.u_boundary$core0_halted
  wire [7:0]  c_pc;       // @BIND chip.u_boundary$core0_pc
  wire [3:0]  c_txf;      // @BIND chip.u_boundary$core0_txf_count

  // scoreboard: nsent host words complete, nrecv bytes delivered (2-bit counts; the harness sends 2 words)
  reg [1:0] nsent = 2'd0, nrecv = 2'd0;
  reg [7:0] age = 8'd0;   // cycles since the oldest outstanding word became oldest (TX-LIVE)
  wire [7:0] want = (nrecv == 2'd0) ? w1[7:0] : w2[7:0];
  wire deliv = armed && rvalid;
  wire [1:0] nsent_n = nsent + {1'b0, |hdone};
  always @(posedge clk) begin
    if (active) begin
      nsent <= nsent_n;
      if (deliv && nrecv != 2'd3) nrecv <= nrecv + 2'd1;
      // the oldest outstanding word is new when a word completes with none outstanding, or a delivery leaves one
      if ((|hdone && nsent == nrecv) || (deliv && nsent_n > nrecv + 2'd1)) age <= 8'd0;
      else if (nsent != nrecv && age != 8'hFF) age <= age + 8'd1;
    end
  end
  always @(*) cover ($initstate && active && c_halted && c_pc == 8'h0A && c_txf == 4'd0 && !armed);  // @COVER-POSTLOAD_N1TX @COVER-POSTLOAD_N1TX_ME_STOP @COVER-POSTLOAD_N1TX_ME_ONE
`ifndef N1_LOADCMP
  always @(*) if (active) begin
    if (deliv) assert (nrecv < nsent && rdata == want);   // @N1-TXDATA
    assert (!(armed && ferr));                            // @N1-TXFRAME
    assert (!(nsent != nrecv && age > 8'd100));           // @N1-TXLIVE
  end
  // covers: the start (step 0 facts), and from the judge's source (uart_rx.v) each branch a correct frame takes, for
  // frame 1 (nrecv = 0) and frame 2 (nrecv = 1); not covered: the false-start branch (uart_rx.v:112-114) and the
  // frame-error branch (uart_rx.v:126-127), which a correct frame does not reach
  always @(*) begin
    cover (active && armed && line && nsent == 2'd0);                                        // @COVER-N1_TX_ARMED
    cover (armed && rb == 4'd0 && rp == 19'd0 && !rr && nrecv == 2'd0);   // @COVER-N1_TX_URX131_F1 uart_rx.v:131-136 start seen
    cover (armed && rb == 4'd10 && rp == 19'd0 && !rr && nrecv == 2'd0);  // @COVER-N1_TX_URX108_F1 uart_rx.v:108-111 start bit kept
    cover (armed && rb == 4'd5 && rp == 19'd0 && nrecv == 2'd0);          // @COVER-N1_TX_URX116_F1 uart_rx.v:116-119 data bit 4
    cover (armed && rb == 4'd2 && rp == 19'd0 && nrecv == 2'd0);          // @COVER-N1_TX_URX116L_F1 uart_rx.v:116-119 data bit 7
    cover (armed && rb == 4'd1 && rp == 19'd0 && rr && nrecv == 2'd0);    // @COVER-N1_TX_URX120_F1 uart_rx.v:120-124 stop bit 1
    cover (deliv && nrecv == 2'd0 && w1[15:8] != 8'd0);                   // @COVER-N1_TX_BYTE1 delivery 1, high byte non-zero
    cover (armed && rb == 4'd0 && rp == 19'd0 && !rr && nrecv == 2'd1);   // @COVER-N1_TX_URX131_F2
    cover (armed && rb == 4'd10 && rp == 19'd0 && !rr && nrecv == 2'd1);  // @COVER-N1_TX_URX108_F2
    cover (armed && rb == 4'd5 && rp == 19'd0 && nrecv == 2'd1);          // @COVER-N1_TX_URX116_F2
    cover (armed && rb == 4'd2 && rp == 19'd0 && nrecv == 2'd1);          // @COVER-N1_TX_URX116L_F2
    cover (armed && rb == 4'd1 && rp == 19'd0 && rr && nrecv == 2'd1);    // @COVER-N1_TX_URX120_F2
    cover (deliv && nrecv == 2'd1 && rdata != w1[7:0]);                   // @COVER-N1_TX_BYTE2 deepest event: delivery 2
  end
`endif
endmodule
`default_nettype wire

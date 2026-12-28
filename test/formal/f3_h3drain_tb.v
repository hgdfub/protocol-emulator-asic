// W7-F3 round 2 (role 壬): simulation probe of H3 (REC), not a proof job. The round-1 and round-2 induction
// counterexamples of H3 show the record SRAM written (rec_wen) while REC_STAT.STATE = 3 in d_0 of an accepted RDBOOT.
// The RTL (hw/rtl/recorder.ml) sets STATE 1 -> 3 in the cycle a BOOT record overflows (cap_ok, 7 words reserved) and only
// then writes the closing words and the queued words (wen = h, `left` = 7 after an overflow). isa A.6.14 says of an
// accepted RDBOOT "The recorder is stopped, so the SRAM port is free"; h3.md (REC): no record-SRAM write in d_0 ... e of
// an accepted RDBOOT. This bench looks for a trace from reset, under the scripted SPI host of the formal starts
// (D_spi = 8, run_formal.py fdrv timing, so HOSTTIMING E1-E7 hold) plus toggles of ui_in[0] (a recorded pin, M[0], tape
// TA10; no assumption of the proofs constrains it), in which an RDBOOT is accepted and rec_wen = 1 in its d_0 ... e.
// Product chip Verilog with the IHP behavioural SRAM models (as test/formal/load_compare/tb_load.v).
// Plusarg +TOG=<n>: cycle offset from the RDBOOT frame's CS_n fall of the one ui_in[0] toggle that overflows the tape.
// Output: H3DRAIN lines; H3DRAIN-RESULT witness=1 when the trace shows the violation.
// Round 3 (docs/plans/w7-f3/ROUND3.md item 2, EFFORT.txt item 17): the RDBOOT frame reads the whole record SRAM (A = 0,
// 4 header bytes + 512 words); MISO is sampled in the first cycle of each rising SCK at the pad (mode 0, isa A.2.1);
// after the frame each word is compared with the record SRAM after the drain: memory[j] if j < REC_WCNT, else 0x0000
// (A.6.14); a refused RDBOOT: 0 (A.7). Lines H3DRAIN-HDR, H3DRAIN-W (every word), H3DRAIN-DATA TOG=<n> words=<k>
// wrong=<m>. Plusarg +DATA_RED (red check): bit 0 of the expected word 0 flipped in the comparison.
`timescale 1ns/1ps
`default_nettype none
module tb;
  reg clk = 1'b0;
  always #5 clk = ~clk;
  reg [31:0] t = 32'd0;
  always @(posedge clk) t <= t + 32'd1;
  wire rst_n = t >= 32'd2;
  // scripted SPI host (run_formal.py fdrv timing): CS_n low from fs for 8 + 8*nbits + 4 cycles, SCK low 4 / high 4 from
  // fs + 8, MOSI = the bit (MSB first of byte 0); fbits holds the first 8 bytes left-aligned, MOSI 0 after them
  reg        fact = 1'b0;
  reg [31:0] fs = 32'd0;
  reg [31:0] fnb = 32'd0;
  reg [63:0] fbits = 64'd0;
  reg        csn, sck, mosi;
  reg [4:0]  lo = 5'd0;
  always @(*) begin
    csn = 1'b1; sck = 1'b0; mosi = 1'b0;
    if (fact && t >= fs && t < fs + 8 + 8 * fnb + 4) begin
      csn = 1'b0;
      if (t >= fs + 8 && t < fs + 8 + 8 * fnb) begin
        sck = ((t - fs - 8) & 32'd7) >= 32'd4;
        mosi = ((t - fs - 8) >> 3) < 64 ? fbits[63 - ((t - fs - 8) >> 3)] : 1'b0;
      end
    end
  end
  wire [7:0] ui_in = {sck, csn, mosi, lo};
  wire [7:0] uo_out, uio_out, uio_oe;
  protoemu_chip chip (.clk(clk), .rst_n(rst_n), .ui_in(ui_in), .uio_in(8'd0), .uo_out(uo_out), .uio_out(uio_out),
                      .uio_oe(uio_oe));
  wire [9:0] wcnt = chip.u_recorder$rec_wcnt_q;
  wire [3:0] q = chip.u_recorder$rec_q;
  wire [1:0] st = chip.u_recorder$rec_state_q;
  wire       wen = chip.u_recorder$rec_wen;
  wire [2:0] bytec = chip.u_host_if$hif_bytec;
  wire       ref_ = chip.u_host_if$hif_ref;

  task send(input integer n, input [63:0] b);  // n bytes, byte 0 first; b right-aligned for n <= 8, else left-aligned
    begin
      @(posedge clk);
      fs <= t + 1; fnb <= 8 * n; fbits <= (n <= 8) ? (b << (64 - 8 * n)) : b; fact <= 1'b1;
      @(posedge clk);
      while (t < fs + 8 + 64 * n + 4 + 12) @(posedge clk);
      fact <= 1'b0;
    end
  endtask

  // filler: one toggle of ui_in[0] every 32 cycles (one-word short pin records, tape §2.3) while filling
  reg filling = 1'b0, tog_en = 1'b0;
  integer TOG = 60;
  initial if (!$value$plusargs("TOG=%d", TOG)) TOG = 60;
  always @(posedge clk) begin
    if (filling && t[4:0] == 5'd0) lo[0] <= ~lo[0];
    if (tog_en && t == fs + TOG) lo[0] <= ~lo[0];
  end

  // the RDBOOT frame: d_0 = the cycle before hif_bytec becomes 1; accepted = hif_ref 0 after d_0 (A.6.14)
  reg [2:0] pbytec = 3'd0;
  reg [1:0] pst = 2'd0;
  reg       pwen = 1'b0, inrd = 1'b0, d0seen = 1'b0, acc = 1'b0;
  reg [31:0] d0 = 32'd0, nwen = 32'd0, firstwen = 32'd0;
  reg [1:0] st_d0 = 2'd0;
  always @(posedge clk) begin
    pbytec <= bytec; pst <= st; pwen <= wen;
    if (inrd && !d0seen && pbytec == 3'd0 && bytec == 3'd1) begin
      d0seen <= 1'b1; d0 <= t - 1; st_d0 <= pst; acc <= !ref_;
      nwen <= pwen + wen;                                       // rec_wen in d_0 and in d_0 + 1
      firstwen <= pwen ? t - 1 : (wen ? t : 32'd0);
    end else if (inrd && d0seen && !csn && wen) begin
      if (nwen == 0) firstwen <= t;
      nwen <= nwen + 1;
    end
    if (inrd && t >= fs + 40 && t <= fs + 100)
      $display("H3DRAIN-T t=%0d rel=%0d st=%0d wen=%0d bytec=%0d ref=%0d wcnt=%0d q=%0d csn=%0d", t, t - fs, st, wen,
               bytec, ref_, wcnt, q, csn);
  end

  // MISO as the host reads it in the RDBOOT frame: one bit per rising SCK at the pad, bytes MSB first
  reg        psck_tb = 1'b0;
  reg [7:0]  rsh = 8'd0;
  reg [7:0]  rbytes [0:2047];
  integer    rbit = 0, nrb = 0;
  always @(posedge clk) begin
    psck_tb <= sck;
    if (inrd && !csn && sck && !psck_tb) begin
      rsh = {rsh[6:0], uo_out[7]};
      rbit = rbit + 1;
      if (rbit % 8 == 0) begin rbytes[nrb] = rsh; nrb = nrb + 1; end
    end
  end
  localparam integer NWORDS = 512;
  integer j, nwords, nwrong, data_red;
  reg [15:0] wexp, wgot;
  reg [9:0]  wcnt_end;
  initial data_red = $test$plusargs("DATA_RED") ? 1 : 0;

  initial begin
    while (t < 300) @(posedge clk);
    send(5, {24'd0, 40'h050F030000});   // RECCFG: trace port on (SCRIPT_REC frame 1)
    send(4, {32'd0, 32'h2300460F});     // WCFG OSEL_UO_A (frame 2)
    send(1, 64'h08);                    // RECCLOSE the STREAM tape: STATE 0 -> 2 (frame 3)
    send(5, {24'd0, 40'h0242000000});   // READ REC_STAT (frames 4, 5: CHAIN_EMPTY procedure of A.6.11)
    send(5, {24'd0, 40'h0242000000});
    send(1, 64'h06);                    // ARM: BOOT tape, STATE -> 1 (frame 6)
    $display("H3DRAIN armed t=%0d st=%0d wcnt=%0d q=%0d", t, st, wcnt, q);
    filling <= 1'b1;
    while (!(wcnt + q >= 10'd505 || st != 2'd1)) @(posedge clk);
    filling <= 1'b0;
    repeat (64) @(posedge clk);
    $display("H3DRAIN filled t=%0d st=%0d wcnt=%0d q=%0d", t, st, wcnt, q);
    if (st != 2'd1) begin
      $display("H3DRAIN-RESULT witness=0 reason=tape closed during the fill (st=%0d) TOG=%0d", st, TOG);
      $finish;
    end
    inrd <= 1'b1; tog_en <= 1'b1;
    send(4 + 2 * NWORDS, 64'h0300000000000000);  // RDBOOT A = 0, turnaround, then all 512 words (A.6.14)
    $display("H3DRAIN frame fs=%0d d0=%0d rel_d0=%0d st_at_d0=%0d accepted=%0d wen_cycles_in_d0_e=%0d first_wen=%0d",
             fs, d0, d0 - fs, st_d0, acc, nwen, firstwen);
    $display("H3DRAIN-RESULT witness=%0d TOG=%0d (accepted RDBOOT with STATE 3 at d_0 and rec_wen in d_0 ... e)",
             d0seen && acc && st_d0 == 2'd3 && nwen != 0, TOG);
    // the returned words against the record SRAM after the drain (the recorder is stopped: STATE 3, no write since)
    repeat (8) @(posedge clk);
    wcnt_end = wcnt;
    $display("H3DRAIN-HDR TOG=%0d bytes=%0d accepted=%0d S=%02h ACK=%02h b2=%02h b3=%02h st_end=%0d wcnt_end=%0d data_red=%0d",
             TOG, nrb, acc, rbytes[0], rbytes[1], rbytes[2], rbytes[3], st, wcnt_end, data_red);
    nwords = (nrb - 4) / 2; nwrong = 0;
    for (j = 0; j < nwords; j = j + 1) begin
      wgot = {rbytes[4 + 2 * j], rbytes[5 + 2 * j]};
      wexp = !acc ? 16'h0000 : (j < wcnt_end ? chip.rec_sram.i_SRAM_1P_behavioral_bm_bist.memory[j] : 16'h0000);
      if (data_red && j == 0) wexp = wexp ^ 16'h0001;
      if (wgot !== wexp) nwrong = nwrong + 1;
      $display("H3DRAIN-W TOG=%0d addr=%0d expected=%04h got=%04h %s", TOG, j, wexp, wgot, wgot !== wexp ? "WRONG" : "ok");
    end
    $display("H3DRAIN-DATA TOG=%0d words=%0d wrong=%0d", TOG, nwords, nwrong);
    $finish;
  end
  initial begin
    #(400000 * 10);
    $display("H3DRAIN-RESULT witness=0 reason=time limit TOG=%0d", TOG);
    $finish;
  end
endmodule
`default_nettype wire

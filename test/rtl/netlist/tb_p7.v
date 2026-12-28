// W4-H RTL-only V1 of the P7 asynchronous clause, of ena and of the O7 identity walk on the generated Verilog
// (hw/README.md 17.12; isa §2.17 P7, §9.2, §3.13.1, §9.14 (C)). Two instances of the TT wrapper
// tt/src/tt_um_hgdfub_protoemu.v with the generated core and the IHP models (-DFUNCTIONAL): dut_a with ena = 1, dut_b
// with ena random every 7 ns, the same pins. Every 3 ns every output of the two must be identical (ena reaches no
// core port and is not merged into reset). An A.2.2 host (D_spi = 8, t_CSS 8, t_CSH 8, t_CSW 12) after the scrub:
//   NOP (S = 0x80, ACK 0xFE); WCFG unit 3, a = 3, words 0xDDDD 0xDDDD (every uio select 13 = ATTN, OE = NOT LISTEN):
//   uio_oe = 0xFF (the non-vacuity guard of the asynchronous check); READ 0x38, 0x39 = EXPECT_ID; the O7 walk of
//   §9.14 = EXPECT_ID. Then the clock stops (low), rst_n falls, and with no clock edge uo_out, uio_out and uio_oe of
//   both instances must be 0 after 1 ns and after 200 ns (P7: while rst_n is low, uio_oe is all 0, without a clock).
//   Then the clock runs with rst_n low for 3 cycles, is released, and 20 cycles of the scrub show every output 0.
// EXPECT_ID: the design ID (hw/rtl/design_id.ml), given by the runner as -DEXPECT_ID=32'h....
// Prints "P7TB BAD <what> ..." lines, "P7TB checks=N bad=M" and "P7TB PASS" (bad = 0, checks > 0) or "P7TB FAIL".
`timescale 1ns / 1ps
`default_nettype none
module tb_p7;
`ifndef EXPECT_ID
  initial begin
    $display("P7TB BAD setup: EXPECT_ID not defined");
    $display("P7TB FAIL");
    $finish;
  end
`else
  reg clk = 1'b0, run = 1'b1, rst_n = 1'b0, ena_b = 1'b1;
  reg [7:0] ui_in = 8'h40, uio_in = 8'h00;
  wire [7:0] uo_a, uio_out_a, uio_oe_a, uo_b, uio_out_b, uio_oe_b;

  tt_um_hgdfub_protoemu dut_a (
      .ui_in(ui_in), .uo_out(uo_a), .uio_in(uio_in), .uio_out(uio_out_a), .uio_oe(uio_oe_a),
      .ena(1'b1), .clk(clk), .rst_n(rst_n));
  tt_um_hgdfub_protoemu dut_b (
      .ui_in(ui_in), .uo_out(uo_b), .uio_in(uio_in), .uio_out(uio_out_b), .uio_oe(uio_oe_b),
      .ena(ena_b), .clk(clk), .rst_n(rst_n));

  always #10 if (run) clk = ~clk;
  integer seed_e = 5, edges = 0, bad = 0, checks = 0, ena_checks = 0;
  always #7 ena_b = $random(seed_e);
  always @(posedge clk) edges = edges + 1;

  // every BAD message is a literal in its own $display (a string task argument would carry leading NULs)
  task dump;
    begin
      $display("P7TB    t=%0t rst_n=%b uo_a=%b uio_out_a=%b uio_oe_a=%b uo_b=%b uio_out_b=%b uio_oe_b=%b", $time, rst_n,
               uo_a, uio_out_a, uio_oe_a, uo_b, uio_out_b, uio_oe_b);
    end
  endtask
  function show; // count one failure; 1 = print it (the first 12)
    input dummy;
    begin
      bad = bad + 1;
      show = (bad <= 12);
    end
  endfunction

  // ena: the two instances are identical at every sample
  always #3 begin
    ena_checks = ena_checks + 1;
    if (uo_a !== uo_b || uio_out_a !== uio_out_b || uio_oe_a !== uio_oe_b)
      if (show(0)) begin $display("P7TB BAD ena: the instances differ"); dump; end
  end

  task cyc(input integer n);
    begin
      repeat (n) @(negedge clk);
    end
  endtask

  reg [7:0] tx [0:15];
  reg [7:0] rx [0:15];
  integer i, j;
  task frame(input integer n);
    begin
      ui_in[7] = 1'b0;
      ui_in[6] = 1'b0;
      cyc(4);
      for (i = 0; i < n; i = i + 1)
        for (j = 7; j >= 0; j = j - 1) begin
          ui_in[5] = tx[i][j];
          cyc(4);
          ui_in[7] = 1'b1;
          rx[i][j] = uo_a[7];
          cyc(4);
          ui_in[7] = 1'b0;
        end
      cyc(4);
      ui_in[6] = 1'b1;
      ui_in[5] = 1'b0;
      cyc(12);
    end
  endtask

  // one byte check: 1 = wrong (counted, to be printed by the caller with its own literal message)
  function wrong8;
    input [7:0] got, want;
    begin
      checks = checks + 1;
      if (got !== want) begin
        wrong8 = show(0);
        $display("P7TB    got %h, expected %h", got, want);
      end else
        wrong8 = 1'b0;
    end
  endfunction

  reg [31:0] walk;
  integer e0, n;
  initial begin
    cyc(4);
    rst_n = 1'b1;
    cyc(300);
    // NOP
    tx[0] = 8'h01; tx[1] = 8'h00;
    frame(2);
    if (wrong8(rx[0], 8'h80)) $display("P7TB BAD NOP S");
    if (wrong8(rx[1], 8'hFE)) $display("P7TB BAD NOP ACK");
    // WCFG unit 3 a = 3: uio[0..7] select 13
    tx[0] = 8'h23; tx[1] = 8'h03; tx[2] = 8'hDD; tx[3] = 8'hDD; tx[4] = 8'hDD; tx[5] = 8'hDD;
    frame(6);
    if (wrong8(rx[1], 8'hDC)) $display("P7TB BAD WCFG ACK");
    cyc(4);
    if (wrong8(uio_oe_a, 8'hFF)) $display("P7TB BAD precondition: uio_oe after WCFG");
    // READ 0x38, 0x39
    tx[0] = 8'h02; tx[1] = 8'h38; for (n = 2; n < 7; n = n + 1) tx[n] = 8'h00;
    frame(7);
    if (wrong8(rx[3], `EXPECT_ID >> 24)) $display("P7TB BAD READ ID[31:24]");
    if (wrong8(rx[4], (`EXPECT_ID >> 16) & 8'hFF)) $display("P7TB BAD READ ID[23:16]");
    if (wrong8(rx[5], (`EXPECT_ID >> 8) & 8'hFF)) $display("P7TB BAD READ ID[15:8]");
    if (wrong8(rx[6], `EXPECT_ID & 8'hFF)) $display("P7TB BAD READ ID[7:0]");
    // the O7 walk (§9.14): CS_n 1, SCK 0, MOSI 0; SCK 1; wait 8, read; 31 x (MOSI 1, wait 8, read; MOSI 0, wait 4)
    ui_in[7] = 1'b0; ui_in[6] = 1'b1; ui_in[5] = 1'b0;
    cyc(4);
    ui_in[7] = 1'b1;
    cyc(8);
    walk[31] = uo_a[7];
    for (n = 30; n >= 0; n = n - 1) begin
      ui_in[5] = 1'b1;
      cyc(8);
      walk[n] = uo_a[7];
      ui_in[5] = 1'b0;
      cyc(4);
    end
    ui_in[7] = 1'b0;
    cyc(8);
    checks = checks + 1;
    if (walk !== `EXPECT_ID)
      if (show(0)) $display("P7TB BAD O7 walk %h, expected %h", walk, `EXPECT_ID);
    if (wrong8({7'h00, uo_a[7]}, 8'h00)) $display("P7TB BAD MISO not 0 after the walk");
    if (wrong8(uio_oe_a, 8'hFF)) $display("P7TB BAD precondition: uio_oe before the reset");
    // P7 asynchronous clause: stop the clock low, then rst_n low with no clock edge
    run = 1'b0;
    #40;
    e0 = edges;
    rst_n = 1'b0;
    #1;
    checks = checks + 1;
    if (uo_a !== 8'h00 || uio_out_a !== 8'h00 || uio_oe_a !== 8'h00 || uo_b !== 8'h00 || uio_out_b !== 8'h00
        || uio_oe_b !== 8'h00)
      if (show(0)) begin $display("P7TB BAD P7 async: outputs not 0 1 ns after rst_n fell"); dump; end
    #200;
    checks = checks + 1;
    if (uo_a !== 8'h00 || uio_out_a !== 8'h00 || uio_oe_a !== 8'h00 || uo_b !== 8'h00 || uio_out_b !== 8'h00
        || uio_oe_b !== 8'h00)
      if (show(0)) begin $display("P7TB BAD P7 async: outputs not 0 200 ns after rst_n fell"); dump; end
    if (edges != e0)
      if (show(0)) $display("P7TB BAD setup: a clock edge happened while the clock was stopped");
    // reset with the clock, release, the scrub: every output 0
    run = 1'b1;
    cyc(3);
    rst_n = 1'b1;
    for (n = 0; n < 20; n = n + 1) begin
      cyc(1);
      checks = checks + 1;
      if (uo_a !== 8'h00 || uio_out_a !== 8'h00 || uio_oe_a !== 8'h00)
        if (show(0)) begin $display("P7TB BAD after the reset: outputs not 0"); dump; end
    end
    $display("P7TB checks=%0d ena_checks=%0d bad=%0d", checks, ena_checks, bad);
    if (bad == 0 && checks > 0 && ena_checks > 0) $display("P7TB PASS"); else $display("P7TB FAIL");
    $finish;
  end
  initial begin
    #2000000;
    $display("P7TB BAD watchdog: the bench did not finish in 2 ms");
    $display("P7TB FAIL");
    $finish;
  end
`endif
endmodule
`default_nettype wire
